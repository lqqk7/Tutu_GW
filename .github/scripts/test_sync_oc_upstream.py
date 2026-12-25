#!/usr/bin/env python3
import importlib.util
import os
import re
import tempfile
import unittest
from fnmatch import fnmatchcase
from itertools import product
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / ".github/scripts/sync-oc-upstream.py"
SPEC = importlib.util.spec_from_file_location("sync_oc_upstream", SCRIPT_PATH)
assert SPEC and SPEC.loader
SYNC = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SYNC)


def ini_groups(text):
    groups = {}
    for line in text.splitlines():
        if line.startswith("custom_proxy_group="):
            name, kind, *members = line.removeprefix("custom_proxy_group=").split("`")
            groups[name] = {"type": kind, "members": members}
    return groups


def rulesets(text):
    return [line for line in text.splitlines() if line.startswith("ruleset=")]


def expected_guard(match):
    if match.startswith("[]"):
        return match
    return "[]RULE-SET," + Path(match.split(",")[0]).stem


class RulesetAnchorTest(unittest.TestCase):
    def test_game_priority_stays_after_general_proxy(self):
        games = "ruleset=🎮 游戏平台,[]GEOSITE,category-games"
        gfw = "ruleset=🚀 手动选择,[]GEOSITE,gfw"
        ms = "ruleset=Ⓜ️ 微软服务,[]GEOSITE,microsoft"
        ordered = [ms, gfw, games]
        self.assertEqual(SYNC.preserve_game_priority([games, ms, gfw]), ordered)
        self.assertEqual(SYNC.preserve_game_priority(ordered), ordered)
        for bad in ([games], [gfw], [games, games, gfw]):
            with self.assertRaises(RuntimeError):
                SYNC.preserve_game_priority(bad)
        for path in (SYNC.TARGET, SYNC.CLIENT_TARGET, SYNC.FRIEND_TARGET):
            rules = rulesets((ROOT / path).read_text())
            self.assertLess(rules.index(ms), rules.index(gfw))
            self.assertEqual(rules.index(games), rules.index(gfw) + 2)

    def test_cdn_host_change_preserves_custom_rules(self):
        for host in ("testingcf.jsdelivr.net", "cdn.jsdelivr.net"):
            with self.subTest(host=host):
                anchor = (
                    f"ruleset=🚀 手动选择,clash-classic:https://{host}/gh/"
                    "Aethersailor/Custom_OpenClash_Rules@main/rule/"
                    "Custom_Proxy_Classical_IP.yaml,28800"
                )
                result = SYNC.insert_custom_rulesets([anchor])
                self.assertEqual(result[0], anchor)
                for rule in SYNC.CUSTOM_RULESETS:
                    self.assertEqual(result.count(rule), 1)
                with self.assertRaises(RuntimeError):
                    SYNC.insert_custom_rulesets([anchor, anchor])

    def test_cn_httpdns_direct_precedes_encrypted_dns_proxy(self):
        config = (ROOT / SYNC.TARGET).read_text().splitlines()
        direct = next(i for i, line in enumerate(config) if "CN_HTTPDNS_Classical.yaml" in line)
        encrypted = next(i for i, line in enumerate(config) if "Encrypted_DNS_Domain.yaml" in line)
        self.assertLess(direct, encrypted)
        self.assertTrue(config[direct].startswith("ruleset=🎯 全球直连,"))
        provider = (ROOT / SYNC.CN_HTTPDNS_PROVIDER).read_text()
        self.assertIn("DOMAIN-SUFFIX,dns.weixin.qq.com", provider)

    def test_cn_policy_resolvers_are_direct(self):
        provider = (ROOT / SYNC.CN_HTTPDNS_PROVIDER).read_text().splitlines()
        for path in (SYNC.BASE_CONFIG, SYNC.CLIENT_BASE_CONFIG):
            policy = (ROOT / path).read_text().split('"geosite:cn":\n', 1)[1]
            hosts = re.match(r"(?:\s+- https://[^\n]+\n)+", policy).group()
            hosts = re.findall(r"https://([^/]+)/", hosts)
            self.assertTrue(hosts)
            for host in hosts:
                with self.subTest(path=path, host=host):
                    self.assertIn(f"  - DOMAIN,{host}", provider)

    def test_missing_anchor_fails_closed(self):
        with self.assertRaises(RuntimeError):
            SYNC.insert_custom_rulesets(["[custom]"])


class NodeFilterTest(unittest.TestCase):
    def test_only_relay_and_hk_prefixes_are_included(self):
        pattern = re.compile(SYNC.INCLUDE_REMARKS_FILTER)
        for suffix in ("TUTUGW", "TUTU", "xxxx", "new-node-2"):
            for prefix in ("US-RELAY", "HK"):
                node = f"{prefix}-{suffix}"
                self.assertIsNotNone(pattern.search(node), node)
        self.assertIsNotNone(pattern.search("us-relay-example"))
        for node in ("US-9929-TUTUGW", "US-4837-TUTU", "Premium-RELAY-01",
                     "XHK-TUTU", "RELAY-TUTU", "HK-", "US-RELAY-", "机场节点"):
            self.assertIsNone(pattern.search(node), node)

    def test_hk_is_exclusive_to_polymarket(self):
        groups = ini_groups((ROOT / SYNC.TARGET).read_text())
        for suffix in ("TUTUGW", "TUTU", "xxxx", "new-node-2"):
            for prefix, expected in (("HK", SYNC.POLYMARKET_GROUP),
                                     ("US-RELAY", "🚀 手动选择")):
                node = f"{prefix}-{suffix}"
                matched = []
                for name, fields in groups.items():
                    if any(re.search(member, node) for member in fields["members"] if not member.startswith("[]")):
                        matched.append(name)
                self.assertEqual(matched, [expected], node)
        self.assertNotIn(f"[]{SYNC.POLYMARKET_GROUP}", "\n".join(SYNC.CUSTOM_PROXY_GROUPS))

    def test_legacy_groups_are_removed_and_references_resolve(self):
        groups = SYNC.CUSTOM_PROXY_GROUPS
        text = "\n".join(groups)
        for legacy in ("自建优先", "9929", "🔒 RELAY", "`fallback`", "机场自动"):
            self.assertNotIn(legacy, text)
        names = ({line.split("`")[0].removeprefix("custom_proxy_group=") for line in groups}
)
        for line in groups:
            for part in line.split("`")[2:]:
                if part.startswith("[]"):
                    self.assertIn(part[2:], names | {"DIRECT", "REJECT"})

    def test_protected_groups_keep_regex_before_reject_and_never_direct(self):
        expected = {"🚀 手动选择": SYNC.MANUAL_NODE_FILTER,
                    SYNC.POLYMARKET_GROUP: SYNC.POLYMARKET_NODE_FILTER}
        for path in (SYNC.TARGET, SYNC.CLIENT_TARGET):
            groups = ini_groups((ROOT / path).read_text())
            for name, pattern in expected.items():
                fields = groups[name]
                self.assertEqual(fields["type"], "select")
                self.assertEqual(fields["members"], [pattern, "[]REJECT"])
                for nodes in ([], ["unrelated"], ["DIRECT", "COMPATIBLE", "🎯 全球直连"],
                              ["HK-test"] if name == "🚀 手动选择" else ["US-RELAY-test"]):
                    self.assertEqual([node for node in nodes if re.search(pattern, node)], [])
                # Expanded converters append matched nodes before the reject sentinel.
                node = "US-RELAY-test" if name == "🚀 手动选择" else "HK-test"
                self.assertIsNotNone(re.search(pattern, node))
        for path in (SYNC.BASE_CONFIG, SYNC.CLIENT_BASE_CONFIG):
            text = (ROOT / path).read_text()
            self.assertNotIn("\nproxy-groups:\n", text, "asailor drops native base groups")
            self.assertNotIn("\nrule-providers:\n", text, "asailor rejects native inline providers")

    def test_ai_group_cannot_reach_direct_or_hk(self):
        for path in (SYNC.TARGET, SYNC.CLIENT_TARGET):
            config = (ROOT / path).read_text()
            graph = {}
            for line in config.splitlines():
                if line.startswith("custom_proxy_group="):
                    name, _, *members = line.removeprefix("custom_proxy_group=").split("`")
                    graph[name] = [member[2:] for member in members if member.startswith("[]")]
            for name, fields in ini_groups(config).items():
                for member in fields["members"]:
                    if not member.startswith("[]"):
                        graph[name].extend(node for node in ("US-RELAY-test", "HK-test", "DIRECT", "COMPATIBLE")
                                           if re.search(member, node))
            def leaves(name, ancestors=()):
                self.assertNotIn(name, ancestors, "Proxy group cycle")
                if name not in graph:
                    return {name}
                return set().union(*(leaves(member, (*ancestors, name)) for member in graph[name]))
            self.assertEqual(leaves("🤖 AI服务"), {"US-RELAY-test", "REJECT"})
            self.assertEqual(leaves(SYNC.POLYMARKET_GROUP), {"HK-test", "REJECT"})

    def test_service_rules_precede_general_rules(self):
        anchor = "ruleset=🎯 全球直连,[]GEOIP,private,no-resolve"
        general = "ruleset=🚀 手动选择,[]GEOSITE,gfw"
        result = SYNC.insert_priority_rulesets([anchor, general])
        self.assertEqual(result, [SYNC.CN_IPV6_DIRECT_RULESET, SYNC.IPV6_BLOCK_RULESET, anchor, SYNC.QUIC_BLOCK_RULESET,
                                  SYNC.POLYMARKET_RULESET, SYNC.AI_RULESET, general])
        with self.assertRaises(RuntimeError):
            SYNC.insert_priority_rulesets([general])
        with self.assertRaises(RuntimeError):
            SYNC.insert_priority_rulesets([anchor, anchor])
        for path in (SYNC.TARGET, SYNC.CLIENT_TARGET):
            rules = rulesets((ROOT / path).read_text())
            self.assertEqual(rules[:2], [SYNC.CN_IPV6_DIRECT_RULESET, SYNC.IPV6_BLOCK_RULESET])
            self.assertLess(rules.index(anchor), rules.index(SYNC.QUIC_BLOCK_RULESET))
            self.assertLess(rules.index(SYNC.QUIC_BLOCK_RULESET), rules.index(SYNC.POLYMARKET_RULESET))
            self.assertLess(rules.index(SYNC.POLYMARKET_RULESET), rules.index(SYNC.AI_RULESET))
            self.assertLess(rules.index(SYNC.AI_RULESET), next(i for i, line in enumerate(rules)
                                                            if "Custom_Direct_Domain" in line))

    def test_polymarket_provider_matches_source(self):
        source = [line for line in SYNC.POLYMARKET_RULES.read_text().splitlines()
                  if line and not line.startswith("#")]
        provider = [line.removeprefix("  - ") for line in SYNC.POLYMARKET_PROVIDER.read_text().splitlines()[1:]]
        self.assertEqual(provider, source)
        self.assertTrue(all(rule.startswith(("DOMAIN,", "DOMAIN-SUFFIX,")) for rule in source))
        def matches(host):
            for rule in source:
                kind, domain = rule.split(",")
                if host == domain or (kind == "DOMAIN-SUFFIX" and host.endswith("." + domain)):
                    return True
            return False
        for host in ("polymarket.com", "clob.polymarket.com", "ws-live-v2.polymarket.com",
                     "bridge.polymarket.com", "new-service.polymarket.com", "poly.market",
                     "combos-rfq-api.polymarket.sh", "polymarket-upload.s3.us-east-2.amazonaws.com"):
            self.assertTrue(matches(host), host)
        for host in ("polymarket.us", "api.polymarket.us", "notpolymarket.com",
                     "polymarket.com.example.org", "accounts.google.com", "auth.magic.link",
                     "other.s3.us-east-2.amazonaws.com", "preview.polymarket.sh"):
            self.assertFalse(matches(host), host)

    def test_local_config_uses_shared_groups(self):
        config = (ROOT / SYNC.TARGET).read_text()
        self.assertIn(SYNC.INCLUDE_REMARKS, config)
        for group in SYNC.CUSTOM_PROXY_GROUPS:
            self.assertIn(group, config)
        SYNC.validate_generated(config)


class AIProviderTest(unittest.TestCase):
    def test_private_dns_is_only_for_ai_hosts(self):
        hosts = SYNC.ai_dns_hosts()
        for host in ("+.anthropic.com", "+.claude.ai", "+.chatgpt.com", "+.openai.com",
                     "+.githubcopilot.com", "copilot.microsoft.com", "generativelanguage.googleapis.com",
                     "+.gemini.google.com", "+.cursor.com", "+.openrouter.ai"):
            self.assertIn(host, hosts)
        for host in ("apple.com", "googleapis.com", "microsoft.com", "github.com", "cloudflare.com",
                     "sentry.io", "ip.cn", "ip138.com", "time.apple.com", "pool.ntp.org", "hcaptcha.com"):
            self.assertNotIn(host, hosts)
            self.assertNotIn("+." + host, hosts)
        for base in (SYNC.BASE_CONFIG_TEXT, SYNC.CLIENT_BASE_CONFIG_TEXT):
            scoped = base.split("  nameserver-policy:\n")[1].split('    "geosite:cn":')[0]
            self.assertEqual(scoped.splitlines(), [f'    "{host}": *proxy-dns' for host in hosts])
            self.assertEqual(base.count("nameserver: &proxy-dns"), 1)
            self.assertEqual(base.count("/dns-query#🚀 手动选择"), 3)

    def test_no_global_time_ip_or_stun_capture(self):
        rules = SYNC.service_rules()["AI"]
        self.assertEqual(rules, (ROOT / SYNC.SURGE_RULE_DIR / "AI.list").read_text().splitlines())
        for host in ("time.apple.com", "time.windows.com", "ntp.aliyun.com", "cn.pool.ntp.org",
                     "my.ip.cn", "2026.ip138.com", "ip.taobao.com", "stun.l.google.com", "humb.apple.com"):
            for rule in rules:
                kind, value = rule.split(",", 1)
                if kind == "DOMAIN":
                    self.assertNotEqual(host, value)
                if kind == "DOMAIN-SUFFIX":
                    self.assertFalse(host == value or host.endswith("." + value))
        for path in (SYNC.TARGET, SYNC.CLIENT_TARGET, SYNC.FRIEND_TARGET, SYNC.SURGE_TARGET):
            self.assertNotIn("PORT,123)", (ROOT / path).read_text())

    def test_provider_preserves_source_rules_and_no_resolve(self):
        source = [rule for line in (ROOT / SYNC.AI_RULES).read_text().splitlines()
                  if (rule := SYNC.normalize_list_rule(line))]
        provider = (ROOT / SYNC.AI_PROVIDER).read_text().splitlines()[1:]
        self.assertEqual(provider, [f"  - {rule}" for rule in SYNC.deduplicate_rules(source)])
        for rule in ("DOMAIN-SUFFIX,claudemcpcontent.com",
                     "DOMAIN-SUFFIX,claude.ai", "DOMAIN-SUFFIX,openai.com",
                     "DOMAIN-SUFFIX,chatgpt.com", "DOMAIN-SUFFIX,cursor.com",
                     "DOMAIN-SUFFIX,githubcopilot.com", "DOMAIN,origin-tracker.githubusercontent.com",
                     "DOMAIN-KEYWORD,datadog", "DOMAIN-KEYWORD,sift", SYNC.SENTRY_RULE,
                     "DOMAIN-SUFFIX,withpersona.com", "DOMAIN-SUFFIX,frompersona.com",
                     "IP-CIDR,160.79.104.0/23,no-resolve",
                     "IP-CIDR,153.61.224.0/22,no-resolve",
                     "IP-CIDR6,2607:6bc0::/48,no-resolve"):
            self.assertIn(f"  - {rule}", provider)
        self.assertFalse(any("160.79.104.0/21" in rule or "2607:6bc0::/32" in rule for rule in source))
        self.assertNotIn("DOMAIN-KEYWORD,sentry", source)

    def test_ip_options_survive_normalization(self):
        for rule in ("IP-CIDR,160.79.104.0/23,no-resolve",
                     "IP-CIDR6,2607:6bc0::/48,no-resolve"):
            self.assertEqual(SYNC.normalize_list_rule(rule + " # note"), rule)
        self.assertIsNone(SYNC.normalize_list_rule("# comment"))


class FailClosedGuardTest(unittest.TestCase):
    def test_guards_cover_proxy_rules_and_final_but_preserve_direct(self):
        direct = "ruleset=🎯 全球直连,[]GEOSITE,cn"
        proxy = "ruleset=🤖 AI服务,clash-classic:https://example.org/AI.yaml,28800"
        final = "ruleset=🐟 漏网之鱼,[]FINAL"
        self.assertEqual(SYNC.insert_fail_closed_guards([direct, proxy, final]), [
            direct, proxy, "ruleset=REJECT,[]RULE-SET,AI",
            final, "ruleset=REJECT,[]FINAL",
        ])

    def test_ambiguous_provider_names_fail_closed(self):
        direct = "ruleset=🎯 全球直连,clash-domain:https://example.org/AI.mrs,1800"
        for bad in ("clash-classic:https://example.org/other/AI.yaml,28800",
                    "clash-domain:https://example.org/AI%202.mrs,1800",
                    "clash-classic:https://example.org/other.yaml?v=2,28800"):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                SYNC.insert_fail_closed_guards([direct, f"ruleset=🚀 手动选择,{bad}"])

    def test_unique_downloads_and_resolved_guard_references(self):
        for path, count, guards in ((SYNC.TARGET, 13, 8), (SYNC.CLIENT_TARGET, 13, 8),
                                    (SYNC.FRIEND_TARGET, 11, 6)):
            declared = set()
            referenced = set()
            for rule in rulesets((ROOT / path).read_text()):
                group, match = rule[8:].split(",", 1)
                if match.startswith("[]RULE-SET,"):
                    name = match.split(",")[1]
                    self.assertEqual(group, "REJECT")
                    self.assertIn(name, declared)
                    self.assertNotIn(name, referenced)
                    referenced.add(name)
                elif not match.startswith("[]"):
                    self.assertNotEqual(group, "REJECT")
                    name = Path(match.split(",")[0]).stem
                    self.assertNotIn(name, declared)
                    declared.add(name)
            self.assertEqual((len(declared), len(referenced)), (count, guards))
            self.assertIn("AI_Classical", referenced)

    def test_every_generated_proxy_rule_has_an_adjacent_reject_guard(self):
        for path in (SYNC.TARGET, SYNC.CLIENT_TARGET):
            rules = rulesets((ROOT / path).read_text())
            for index, line in enumerate(rules):
                group, match = line.removeprefix("ruleset=").split(",", 1)
                if group not in {"REJECT", "🎯 全球直连"}:
                    self.assertLess(index + 1, len(rules))
                    self.assertEqual(rules[index + 1], f"ruleset=REJECT,{expected_guard(match)}")
                elif group == "REJECT" and line not in {SYNC.IPV6_BLOCK_RULESET, SYNC.QUIC_BLOCK_RULESET}:
                    self.assertGreater(index, 0)
                    previous_group, previous_match = rules[index - 1].removeprefix("ruleset=").split(",", 1)
                    self.assertNotIn(previous_group, {"REJECT", "🎯 全球直连"})
                    self.assertEqual(match, expected_guard(previous_match))
            for direct in ("[]GEOSITE,private", "[]GEOIP,private,no-resolve", "[]GEOSITE,cn",
                           "[]GEOIP,cn,no-resolve", "[]GEOSITE,category-games@cn"):
                self.assertIn(f"ruleset=🎯 全球直连,{direct}", rules)
            self.assertNotRegex("\n".join(rules), r"(?i)广告|去广告|拦截|adblock")

    def test_security_payloads_use_exact_converter_compatible_literal_rules(self):
        self.assertEqual(SYNC.IPV6_BLOCK_RULESET, "ruleset=REJECT,[]IP-CIDR6,::/0,no-resolve")
        self.assertEqual(SYNC.QUIC_BLOCK_RULESET, "ruleset=REJECT,[]AND,((NETWORK,UDP),(DST-PORT,443))")
        for path in (SYNC.TARGET, SYNC.CLIENT_TARGET):
            text = (ROOT / path).read_text()
            self.assertIn(SYNC.IPV6_BLOCK_RULESET, text)
            self.assertIn(SYNC.QUIC_BLOCK_RULESET, text)
            self.assertNotIn("[]NETWORK,UDP", text, "Non-QUIC UDP must remain available")
            self.assertNotIn("[]RULE-SET,Tutu_", text, "Native inline providers fail on the deployed converter")



class ClientConfigTest(unittest.TestCase):
    def test_client_config_differs_only_by_base(self):
        router = (ROOT / SYNC.TARGET).read_text()
        client = (ROOT / SYNC.CLIENT_TARGET).read_text()
        self.assertEqual(client, SYNC.build_client_config(router))
        self.assertIn(SYNC.CLIENT_BASE_LINE, client)
        self.assertNotIn(SYNC.BASE_LINE, client)

    def test_client_and_router_use_identical_node_filters(self):
        for path in (SYNC.TARGET, SYNC.CLIENT_TARGET):
            config = (ROOT / path).read_text().splitlines()
            include = next(line for line in config if line.startswith("include_remarks="))
            groups = [line for line in config if line.startswith("custom_proxy_group=")]
            self.assertEqual(include, SYNC.INCLUDE_REMARKS)
            self.assertEqual(groups, SYNC.CUSTOM_PROXY_GROUPS)

    def test_client_base_drops_gateway_settings(self):
        text = SYNC.CLIENT_BASE_CONFIG_TEXT
        self.assertIn("allow-lan: false", text)
        self.assertNotIn("listen: 0.0.0.0", text)
        self.assertIn("tun:\n  enable: true", text)
        self.assertIn("    - any:53", text)
        self.assertIn("    - tcp://any:53", text)
        self.assertIn("  strict-route: true\n", text)
        self.assertIn("  dns-mode: hijack\n", text)
        self.assertIn("  inet6-address:\n    - fdfe:dcba:9876::1/126\n", text)
        self.assertIn("\nipv6: true\n", text, "IPv6 must enter TUN before the reject guard can apply")
        self.assertIn("\nipv6: false\n", SYNC.BASE_CONFIG_TEXT)
        self.assertNotIn("\ntun:\n", SYNC.BASE_CONFIG_TEXT, "OpenClash owns its runtime interception mode")
        self.assertEqual((ROOT / SYNC.CLIENT_BASE_CONFIG).read_text(), text)
        self.assertEqual((ROOT / SYNC.BASE_CONFIG).read_text(), SYNC.BASE_CONFIG_TEXT)
        router_dns = SYNC.BASE_CONFIG_TEXT.split("\ndns:\n", 1)[1]
        client_dns = text.split("\ndns:\n", 1)[1]
        self.assertEqual(client_dns, router_dns.replace("  listen: 0.0.0.0:7874\n", ""))
        self.assertIn("  ipv6: false\n", client_dns)
        self.assertIn("  respect-rules: true\n", client_dns)
        self.assertIn("  enhanced-mode: fake-ip\n", client_dns)


class SurgeConfigTest(unittest.TestCase):
    def test_deduplication_uses_full_label_boundaries_and_preserves_order(self):
        rules = ["DOMAIN,a.example.com", "DOMAIN,notexample.com", "DOMAIN,example.com",
                 "DOMAIN-SUFFIX,b.example.com", "DOMAIN,example.com.net",
                 "DOMAIN-SUFFIX,example.com", "DOMAIN-SUFFIX,Example.COM",
                 "DOMAIN-WILDCARD,?*.x.example.com", "DOMAIN-WILDCARD,?*.example[0-9].com",
                 "DOMAIN,abc.test", "DOMAIN-KEYWORD,abc", "DOMAIN-KEYWORD,abcde",
                 "IP-CIDR,10.0.0.0/8", "IP-CIDR,10.0.0.0/8,no-resolve",
                 "DEST-PORT,443", "SRC-PORT,443"]
        expected = [rules[i] for i in (1, 4, 5, 8, 10, 12, 13, 14, 15)]
        self.assertEqual(SYNC.deduplicate_rules(rules), expected)
        self.assertEqual(SYNC.deduplicate_rules(expected), expected)
        self.assertEqual(SYNC.deduplicate_rules(rules[:1]), rules[:1])

    def test_convert_before_deduplicating_and_reject_unknown_or_malformed_rules(self):
        aws = r"DOMAIN-REGEX,.+\.awsdns-cn-[0-9][a-e0-9]\.cn$"
        self.assertEqual(SYNC.surge_list("cn", aws + "\nDOMAIN-SUFFIX,cn"), "DOMAIN-SUFFIX,cn\n")
        for bad in (r"DOMAIN-REGEX,^unrecognized\.cn$", "DOMAIN,http://bad.cn", "NEW-TYPE,x.cn"):
            with self.assertRaises(ValueError):
                SYNC.surge_list("cn", "DOMAIN-SUFFIX,cn\n" + bad)
        for bad in ("DOMAIN,example.com,REJECT", "NEW-TYPE,example.com", "IP-CIDR,1.2.3.4/32,unknown",
                    SYNC.SENTRY_RULE.replace("sentry", "example")):
            with self.assertRaises(ValueError):
                SYNC.normalize_list_rule(bad)
        with self.assertRaises(ValueError):
            SYNC.validate_surge_list("github", SYNC.SENTRY_RULE)

    def test_ai_keeps_dedicated_endpoints_without_capturing_shared_services(self):
        rules = SYNC.service_rules()["AI"]
        self.assertCountEqual([r for r in rules if r.startswith("DOMAIN-KEYWORD,")],
                              ["DOMAIN-KEYWORD,datadog", "DOMAIN-KEYWORD,sift"])
        self.assertIn(SYNC.SENTRY_RULE, rules)

        def matches(host):
            for rule in rules:
                kind, value = rule.split(",", 1)
                if kind == "DOMAIN" and host == value:
                    return True
                if kind == "DOMAIN-SUFFIX" and ("." + host).endswith("." + value):
                    return True
                if kind == "DOMAIN-KEYWORD" and value in host:
                    return True
                if rule == SYNC.SENTRY_RULE and "sentry" in host and host != "sentry.ppy.sh" and not (
                        host == "scsentry.cn" or host.endswith(".scsentry.cn")):
                    return True
            return False

        for host in ("api.openai.com", "chatgpt.com", "api.anthropic.com", "api.githubcopilot.com",
                     "copilot-proxy.githubusercontent.com", "origin-tracker.githubusercontent.com",
                     "copilot.microsoft.com", "app.openai.azure.com", "app.services.ai.azure.com",
                     "generativelanguage.googleapis.com", "us-central1-aiplatform.googleapis.com",
                     "gateway.ai.cloudflare.com", "api.search.brave.com", "cdn.workos.com",
                     "claude.app", "claude.dev", "claudepages.dev", "claude.ai", "claudemcpclient.com",
                     "anthropic.auth0.com", "anthropic.com.cdn.cloudflare.net", "inquiry.withpersona.com",
                     "frompersona.com", "sentry.io", "o1158394.ingest.us.sentry.io", "statsigapi.net",
                     "browser-intake-us5-datadoghq.com", "http-intake.logs.us5.datadoghq.com",
                     "cdn.sift.com", "intercom.io", "js.intercomcdn.com", "cdn.usefathom.com",
                     "time.nist.gov", "time.cloudflare.com", "ntp.ubuntu.com"):
            self.assertTrue(matches(host), host)
        for host in ("github.com", "api.github.com", "raw.githubusercontent.com", "github.io",
                     "microsoft.com", "login.microsoftonline.com", "onedrive.live.com", "azure.com",
                     "office.com", "bing.com", "storage.googleapis.com", "fonts.gstatic.com",
                     "lh3.googleusercontent.com", "speed.cloudflare.com", "dns.cloudflare.com",
                     "example.workers.dev", "brave.com", "scsentry.cn", "sentry.ppy.sh", "workos.com",
                     "maps.googleapis.com", "time.apple.com", "time.windows.com", "pool.ntp.org",
                     "unrelated-claude.example", "cursor.example", "notopenai.com"):
            self.assertFalse(matches(host), host)

    def test_claude_dependencies_delegated_to_existing_groups(self):
        def entries(name):
            return set((ROOT / SYNC.SURGE_RULE_DIR / f"{name}.list").read_text().splitlines())

        # Maps and the 40 category-ntp entries already covered outside AI.
        # A leading dot requires coverage of the whole subtree.
        delegated = {
            "Custom_Direct": [".cn.pool.ntp.org", ".pool.ntp.org", "time.izatcloud.net"],
            "apple": ["time.apple.com", "time.asia.apple.com", "time.euro.apple.com"],
            "microsoft": ["time.windows.com"],
            "google": ["maps.googleapis.com", "time.google.com",
                       *(f"time{i}.google.com" for i in range(1, 5))],
            "gfw": ["time.facebook.com", *(f"time{i}.facebook.com" for i in range(1, 6))],
            "cn": [".ntp.neu.edu.cn", ".ntp.ntsc.ac.cn", ".ntp.org.cn", "izattime.qcomgeo2.com",
                   "time.amazonaws.cn", "time.hko.hk", "time.xtracloud.net", "xtratime.qcomgeo2.com",
                   "ntp.aliyun.com", "ntp.tencent.com", *(f"ntp{i}.aliyun.com" for i in range(1, 8)),
                   *(f"ntp{i}.tencent.com" for i in range(1, 6))],
        }
        for name, hosts in delegated.items():
            rules = entries(name)
            for host in hosts:
                labels = host.lstrip(".").split(".")
                covered = any("DOMAIN-SUFFIX," + ".".join(labels[i:]) in rules for i in range(len(labels)))
                self.assertTrue(covered or (not host.startswith(".") and f"DOMAIN,{host}" in rules),
                                (name, host))
        self.assertIn("IP-CIDR,160.79.106.0/24", entries("google-ip"))
        for resolver in ("1.1.1.1", "8.8.8.8"):
            self.assertIn(f"IP-CIDR,{resolver}/32,no-resolve", entries("Encrypted_DNS"))
        for network in ("160.79.104.0/23", "160.79.107.0/24", "160.79.108.0/22", "153.61.224.0/22"):
            self.assertIn(f"IP-CIDR,{network},no-resolve", entries("AI"))

    def test_ai_domain_routing_survives_missing_remote_resources(self):
        rules = SYNC.build_surge_config().split("[Rule]\n")[1].splitlines()
        for host in SYNC.ai_dns_hosts():
            required = ("DOMAIN-SUFFIX," + host[2:] if host.startswith("+.") else "DOMAIN," + host)
            self.assertIn(required, SYNC.service_rules()["AI"])
            self.assertIn(required + ",🤖 AI服务", rules)
        first = next(i for i, line in enumerate(rules) if line.endswith(",🤖 AI服务"))
        self.assertTrue(all("no-resolve" in line for line in rules[:first] if "IP-CIDR" in line or "GEOIP" in line))
        self.assertLess(rules.index("AND,((PROTOCOL,UDP),(DEST-PORT,443)),REJECT"), first)
        self.assertIn("use-local-host-item-for-proxy = false", SYNC.build_surge_config())
        processes = [line.split(",")[1] for line in rules if line.startswith("PROCESS-NAME,")]
        self.assertCountEqual(processes, ["/Applications/ChatGPT.app/", "/Applications/Claude.app/",
                                          "/Applications/Cursor.app/", "claude", "codex"])

    def test_template_is_private_data_free_and_uses_shared_policy_groups(self):
        template = (ROOT / SYNC.SURGE_TARGET).read_text()
        self.assertEqual(template, SYNC.build_surge_config())
        self.assertNotIn("policy-path=", template)
        self.assertNotIn("username=", template)
        self.assertNotRegex(template, r"(?m)^SSID:")
        for name, group in ini_groups((ROOT / SYNC.CLIENT_TARGET).read_text()).items():
            members = [m[2:] for m in group["members"] if m.startswith("[]")]
            self.assertIn(f"{name} = select, {', '.join(members)}\n", template)

    def test_only_named_networks_suspend_and_missing_nodes_reject(self):
        url = "https://example.org/sub?target=Surge"
        text = SYNC.build_surge_config(("Home_WLAN", "Home_MLO"), url)
        self.assertEqual(re.findall(r"(?m)^SSID:(.+) suspend=true$", text), ["Home_WLAN", "Home_MLO"])
        self.assertIn("auto-suspend = false", text)
        self.assertIn("include-all-networks = false", text)
        self.assertIn("udp-policy-not-supported-behaviour = REJECT", text)
        self.assertEqual(text.count("policy-path="), 2)
        for group, pattern in (("🚀 手动选择", SYNC.MANUAL_NODE_FILTER),
                               (SYNC.POLYMARKET_GROUP, SYNC.POLYMARKET_NODE_FILTER)):
            self.assertIn(f"{group} = select, REJECT, policy-path={url}, update-interval=3600, "
                          f"policy-regex-filter={pattern}\n", text)
        for bad in ("Home*", "Home?", "Home\nSSID:Another", ""):
            with self.assertRaises(ValueError):
                SYNC.build_surge_config((bad,), url)
        for bad in ("http://example.org", "https://example.org, DIRECT", "https://example.org\n[Rule]"):
            with self.assertRaises(ValueError):
                SYNC.build_surge_config((), bad)

    def test_rule_order_and_service_sources(self):
        text = SYNC.build_surge_config(local=True)
        ordered = ["AND,((IP-CIDR6,::/0,no-resolve),(GEOIP,CN,no-resolve)),🎯 全球直连",
                   "IP-CIDR6,::/0,REJECT,no-resolve", "TutuGW/private-ip.list",
                   "AND,((PROTOCOL,UDP),(DEST-PORT,443)),REJECT", "RULE-SET,Polymarket,",
                   "RULE-SET,AI,", "TutuGW/Custom_Direct.list", "RULE-SET,CN_HTTPDNS,",
                   "TutuGW/Encrypted_DNS.list", "TutuGW/gfw.list", "TutuGW/cn.list",
                   "GEOIP,CN,🎯 全球直连,no-resolve", "DEST-PORT,1-79,", "DEST-PORT,81-442,",
                   "DEST-PORT,444-65535,", "FINAL,🐟 漏网之鱼"]
        indices = [text.index(s) for s in ordered]
        self.assertEqual(indices, sorted(indices))
        for label, source in SYNC.service_rules().items():
            inline = text.split(f"[Ruleset {label}]\n")[1].split("\n\n")[0].splitlines()
            self.assertEqual(inline, source)

    def test_remote_sets_preserve_order_policy_and_no_resolve(self):
        remote = SYNC.build_surge_config().split("[Rule]\n")[1].splitlines()
        local = SYNC.build_surge_config(local=True).split("[Rule]\n")[1].split("\n\n")[0].splitlines()
        self.assertEqual(len(remote), len(local))
        names = []
        for old, new in zip(local, remote):
            if not old.startswith("RULE-SET,"):
                self.assertEqual(new, old)
                continue
            _, ref, tail = old.split(",", 2)
            name = ref.removeprefix("TutuGW/").removesuffix(".list")
            names.append(name)
            self.assertEqual(new, f"RULE-SET,{SYNC.RAW_BASE}/OC_Rules/surge/{name}.list,"
                                  f"{tail},update-interval=28800")
        self.assertCountEqual(names, [*SYNC.SURGE_LISTS, *SYNC.service_rules()])

    def test_public_generation_does_not_use_local_secrets_or_stale_providers(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                SYNC, "SURGE_TARGET", Path(tmp) / "template.conf"), patch.object(
                SYNC, "SURGE_RULE_DIR", Path(tmp) / "lists"), patch.object(
                SYNC, "fetch_text", return_value="DOMAIN,example.org"), patch.dict(
                os.environ, SURGE_SUSPEND_SSIDS="NeverPublish", SURGE_POLICY_URL="https://example.org/private"):
            ai = Path(tmp) / "AI.list"
            ai.write_text("DOMAIN,new.example # ai-dns\nDOMAIN,new.example\n")
            with patch.object(SYNC, "AI_RULES", ai):
                SYNC.publish_surge_rules()
            profile = SYNC.SURGE_TARGET.read_text()
            self.assertNotIn("NeverPublish", profile)
            self.assertNotIn("policy-path=", profile)
            self.assertNotIn("example.org/private", profile)
            self.assertEqual((SYNC.SURGE_RULE_DIR / "AI.list").read_text(), "DOMAIN,new.example\n")
            self.assertEqual(len(list(SYNC.SURGE_RULE_DIR.glob("*.list"))), 23)

    def test_bad_upstream_keeps_last_public_snapshot(self):
        old = "".join(f"DOMAIN,old{i}.example\n" for i in range(4))
        new = "".join(f"DOMAIN,new{i}.example\n" for i in range(4))
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                SYNC, "SURGE_TARGET", Path(tmp) / "template.conf"), patch.object(
                SYNC, "SURGE_RULE_DIR", Path(tmp) / "lists"), patch.object(
                SYNC, "fetch_text", return_value=old) as fetch:
            SYNC.publish_surge_rules()
            def snapshot():
                return {p: p.read_bytes() for p in Path(tmp).rglob("*") if p.is_file()}
            before = snapshot()
            for invalid in ("", "DOMAIN,only-one.example", "DOMAIN,repeated.example\n" * 4,
                            "DOMAIN,a.example,REJECT\n" * 4,
                            "IP-CIDR,192.999.0.0/16\n" * 4, "DOMAIN,https://invalid.example\n" * 4,
                            new + r"DOMAIN-REGEX,^unknown$"):
                fetch.side_effect = lambda url: invalid if url.endswith("/Game_Download_CDN.list") else new
                with self.assertRaises(ValueError):
                    SYNC.publish_surge_rules()
                self.assertEqual(before, snapshot())
            fetch.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                SYNC.publish_surge_rules()
            self.assertEqual(before, snapshot())

    def test_external_format_and_invalid_sources(self):
        self.assertEqual(SYNC.surge_list("Custom_Direct", "# comment\nDST-PORT,7844\n"
                                        "DOMAIN-KEYWORD,ignore\nIP-CIDR,2001:db8::/32,no-resolve"),
                         "DEST-PORT,7844\nIP-CIDR6,2001:db8::/32,no-resolve\n")
        for invalid in ("# empty", "DOMAIN-REGEX,^new$", "<html>error</html>", "DOMAIN,"):
            with self.assertRaises(ValueError):
                SYNC.surge_list("example", invalid)

    def test_awsdns_cn_wildcards_match_only_the_original_subdomains(self):
        for regex in (r".+\.awsdns-cn-[0-9][0-9]\.(biz|com|net|top)$",
                      r".+\.awsdns-cn-[0-9][a-e0-9]\.cn$"):
            with self.subTest(regex=regex):
                text = SYNC.surge_list("cn", "DOMAIN-REGEX," + regex)
                SYNC.validate_surge_list("cn", text)
                patterns = []
                for line in text.splitlines():
                    self.assertTrue(line.startswith("DOMAIN-WILDCARD,"))
                    patterns.append(line.split(",", 1)[1])
                for prefix, code, suffix in product(
                        ("", ".", "a.", "ns.example."),
                        ("00", "09", "99", "0a", "1b", "2c", "3d", "9e", "0f", "a0", "1", "123"),
                        ("biz", "com", "net", "top", "cn", "org", "com.example")):
                    host = f"{prefix}awsdns-cn-{code}.{suffix}"
                    self.assertEqual(any(fnmatchcase(host, p) for p in patterns),
                                     bool(re.search(regex, host)), host)
                with self.assertRaisesRegex(ValueError, "Unsupported regular expression"):
                    SYNC.surge_list("google", "DOMAIN-REGEX," + regex)

    def test_awsdns_cn_rejects_unknown_regex_variants(self):
        for rule in (r"DOMAIN-REGEX,.+\.awsdns-cn-[0-9][0-9]\.(biz|com|net|org)$",
                     r"DOMAIN-REGEX,.+\.awsdns-cn-[0-9][a-f0-9]\.cn$"):
            with self.assertRaisesRegex(ValueError, "Unsupported regular expression"):
                SYNC.surge_list("cn", "DOMAIN,existing.example\n" + rule)

    def test_regex_conversion_preserves_numeric_download_hosts(self):
        text = SYNC.surge_list("category-games@cn",
                               r"DOMAIN-REGEX,^cdn\d-epicgames-\d+\.file\.myqcloud\.com$")
        self.assertIn("DOMAIN-WILDCARD,cdn[0-9]-epicgames-[0-9][0-9].file.myqcloud.com\n", text)
        self.assertNotIn("*", text)
        self.assertNotIn("DOMAIN-REGEX", text)
        self.assertEqual(SYNC.surge_list("google", "DOMAIN-SUFFIX,googlevideo.com\n"
                                         r"DOMAIN-REGEX,^r+[0-9]+\.googlevideo\.com$"),
                         "DOMAIN-SUFFIX,googlevideo.com\n")

    def test_bundle_includes_all_local_files_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                SYNC, "fetch_text", return_value="DOMAIN,example.org"), patch.dict(
                os.environ, SURGE_SUSPEND_SSIDS="Test_WLAN,Test_MLO",
                SURGE_POLICY_URL="https://example.org/sub"):
            directory = Path(tmp) / "Surge"
            SYNC.write_surge_bundle(directory)
            profile = directory / SYNC.SURGE_TARGET.name
            self.assertEqual(profile.stat().st_mode & 0o777, 0o600)
            text = profile.read_text()
            refs = re.findall(r"^RULE-SET,(TutuGW/[^,]+),", text, re.M)
            self.assertCountEqual(refs, [f"TutuGW/{name}.list" for name in SYNC.SURGE_LISTS])
            for filename in refs:
                self.assertTrue((directory / filename).is_file())
            with self.assertRaises(FileExistsError):
                SYNC.write_surge_bundle(directory)
            with self.assertRaises(ValueError):
                SYNC.write_surge_bundle(ROOT / "private-bundle")


class FriendConfigTest(unittest.TestCase):
    def test_friend_config_is_derived_from_client_and_drops_personal_rules(self):
        client = (ROOT / SYNC.CLIENT_TARGET).read_text()
        friend = (ROOT / SYNC.FRIEND_TARGET).read_text()
        self.assertEqual(friend, SYNC.build_friend_config(client))
        SYNC.validate_friend_generated(friend)
        self.assertIn(SYNC.CLIENT_BASE_LINE, friend)
        self.assertNotIn("include_remarks=", friend)
        self.assertNotIn("Polymarket", friend)
        self.assertNotIn("AD5X", friend)

    def test_friend_manual_group_accepts_arbitrary_nodes_with_reject_fallback(self):
        friend = (ROOT / SYNC.FRIEND_TARGET).read_text()
        groups = ini_groups(friend)
        manual = groups["🚀 手动选择"]
        self.assertEqual(manual["type"], "select")
        self.assertEqual(manual["members"], [SYNC.FRIEND_MANUAL_NODE_FILTER, "[]REJECT"])
        pattern = re.compile(manual["members"][0])
        for node in ("US-9929-YS", "US-4837-YS", "US-CN2GIA-YS", "JP-01", "HK-01"):
            self.assertIsNotNone(pattern.search(node), node)
        for line in friend.splitlines():
            if line.startswith("custom_proxy_group="):
                for part in line.split("`")[2:]:
                    if part.startswith("[]"):
                        self.assertIn(part[2:], set(groups) | {"DIRECT", "REJECT"})

    def test_friend_ai_group_is_fail_closed_and_guards_hold(self):
        friend = (ROOT / SYNC.FRIEND_TARGET).read_text()
        groups = ini_groups(friend)
        graph = {name: [m[2:] for m in fields["members"] if m.startswith("[]")]
                 for name, fields in groups.items()}
        for name, fields in groups.items():
            for member in fields["members"]:
                if not member.startswith("[]"):
                    graph[name].extend(node for node in ("US-9929-YS", "US-4837-YS", "US-CN2GIA-YS")
                                       if re.search(member, node))

        def leaves(name, ancestors=()):
            self.assertNotIn(name, ancestors, "Proxy group cycle")
            if name not in graph:
                return {name}
            return set().union(*(leaves(member, (*ancestors, name)) for member in graph[name]))

        self.assertEqual(leaves("🤖 AI服务"), {"US-9929-YS", "US-4837-YS", "US-CN2GIA-YS", "REJECT"})

        rules = rulesets(friend)
        self.assertEqual(rules[:2], [SYNC.CN_IPV6_DIRECT_RULESET, SYNC.IPV6_BLOCK_RULESET])
        direct_dns = next(i for i, line in enumerate(rules) if "CN_HTTPDNS_Classical.yaml" in line)
        enc_dns = next(i for i, line in enumerate(rules) if "Encrypted_DNS_Domain.yaml" in line)
        self.assertLess(direct_dns, enc_dns)
        for index, line in enumerate(rules):
            group, match = line.removeprefix("ruleset=").split(",", 1)
            if group not in {"REJECT", "🎯 全球直连"}:
                self.assertLess(index + 1, len(rules))
                self.assertEqual(rules[index + 1], f"ruleset=REJECT,{expected_guard(match)}")


if __name__ == "__main__":
    unittest.main()
