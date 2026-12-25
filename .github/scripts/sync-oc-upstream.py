#!/usr/bin/env python3
from __future__ import annotations

import ipaddress
import os
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


UPSTREAM_URL = os.environ.get(
    "UPSTREAM_OC_LITE_URL",
    "https://raw.githubusercontent.com/Aethersailor/Custom_OpenClash_Rules/main/cfg/Custom_Clash_Lite.ini",
)
RAW_BASE = os.environ.get(
    "TUTU_GW_RAW_BASE",
    "https://raw.githubusercontent.com/lqqk7/Tutu_GW/main",
)
TARGET = Path("OC_Rules/Custom_Clash_Lite.ini")
BASE_CONFIG = Path("OC_Rules/Custom_Clash_Base.yaml")
CLIENT_TARGET = Path("OC_Rules/Custom_Clash_Client.ini")
SURGE_TARGET = Path("OC_Rules/Custom_Surge_Client.conf")
SURGE_RULE_DIR = Path("OC_Rules/surge")
SURGE_INTERVAL = 28800
FRIEND_TARGET = Path("OC_Rules/Custom_Clash_Friend.ini")
CLIENT_BASE_CONFIG = Path("OC_Rules/Custom_Clash_Client_Base.yaml")
BASE_LINE = f"clash_rule_base={RAW_BASE}/{BASE_CONFIG}"
CLIENT_BASE_LINE = f"clash_rule_base={RAW_BASE}/{CLIENT_BASE_CONFIG}"
AI_PROVIDER = Path("OC_Rules/rule/AI_Classical.yaml")
AD5X_PROVIDER = Path("OC_Rules/rule/AD5X_Classical.yaml")
CN_HTTPDNS_PROVIDER = Path("OC_Rules/rule/CN_HTTPDNS_Classical.yaml")
AI_RULES = Path("OC_Rules/source/AI.list")
# Only this reviewed logical expression is supported in the shared AI provider.
SENTRY_RULE = ("AND,((DOMAIN-KEYWORD,sentry),(NOT,((DOMAIN-SUFFIX,scsentry.cn))),"
               "(NOT,((DOMAIN,sentry.ppy.sh))))")
POLYMARKET_RULES = Path("OC_Rules/source/Polymarket.list")
POLYMARKET_PROVIDER = Path("OC_Rules/rule/Polymarket_Classical.yaml")
POLYMARKET_GROUP = "Polymarket 国际站"
POLYMARKET_RULESET = f"ruleset={POLYMARKET_GROUP},clash-classic:{RAW_BASE}/OC_Rules/rule/Polymarket_Classical.yaml,28800"
AI_RULESET = f"ruleset=🤖 AI服务,clash-classic:{RAW_BASE}/OC_Rules/rule/AI_Classical.yaml,28800"
POLYMARKET_NODE_FILTER = r"(?i)^HK-.+$"
POLYMARKET_PROXY_GROUP = f"custom_proxy_group={POLYMARKET_GROUP}`select`{POLYMARKET_NODE_FILTER}`[]REJECT"

INCLUDE_REMARKS_FILTER = r"(?i)^(?:US-RELAY|HK)-.+$"
INCLUDE_REMARKS = f"include_remarks={INCLUDE_REMARKS_FILTER}"

MANUAL_NODE_FILTER = r"(?i)^US-RELAY-.+$"
MANUAL_GROUP = f"custom_proxy_group=🚀 手动选择`select`{MANUAL_NODE_FILTER}`[]REJECT"
FRIEND_MANUAL_NODE_FILTER = r".*"
FRIEND_MANUAL_GROUP = f"custom_proxy_group=🚀 手动选择`select`{FRIEND_MANUAL_NODE_FILTER}`[]REJECT"

# api.asailor.org drops native base groups and cannot accept inline providers.
# Its converter preserves these literal rules, including the complete AND.
IPV6_BLOCK_RULESET = "ruleset=REJECT,[]IP-CIDR6,::/0,no-resolve"
QUIC_BLOCK_RULESET = "ruleset=REJECT,[]AND,((NETWORK,UDP),(DST-PORT,443))"
# Mainland IPv6 stays direct: cellular WeChat CDN uploads use IPv6 and break under the blanket block.
CN_IPV6_DIRECT_RULESET = "ruleset=🎯 全球直连,[]AND,((IP-CIDR6,::/0,no-resolve),(GEOIP,CN,no-resolve))"

AD5X_GROUP = "🖨️ AD5X切片"
AD5X_RULESET = f"ruleset={AD5X_GROUP},clash-classic:{RAW_BASE}/OC_Rules/rule/AD5X_Classical.yaml,28800"
AD5X_PROXY_GROUP = f"custom_proxy_group={AD5X_GROUP}`select`[]🎯 全球直连`[]🚀 手动选择"
CN_HTTPDNS_RULESET = f"ruleset=🎯 全球直连,clash-classic:{RAW_BASE}/OC_Rules/rule/CN_HTTPDNS_Classical.yaml,28800"

CUSTOM_RULESETS = [
    AD5X_RULESET,
    # WeChat picks upload servers via its HTTPDNS; resolving it abroad breaks image sends.
    CN_HTTPDNS_RULESET,
    "ruleset=🚀 手动选择,clash-domain:https://testingcf.jsdelivr.net/gh/Aethersailor/Custom_OpenClash_Rules@main/rule/Encrypted_DNS_Domain.yaml,28800",
    "ruleset=🚀 手动选择,clash-classic:https://testingcf.jsdelivr.net/gh/Aethersailor/Custom_OpenClash_Rules@main/rule/Encrypted_DNS_Classical_IP.yaml,28800",
]

CUSTOM_PROXY_GROUPS = [
    POLYMARKET_PROXY_GROUP,
    MANUAL_GROUP,
    "custom_proxy_group=🤖 AI服务`select`[]🚀 手动选择",
    AD5X_PROXY_GROUP,
    "custom_proxy_group=🚀 GitHub`select`[]🚀 手动选择`[]🎯 全球直连",
    "custom_proxy_group=📢 谷歌FCM`select`[]🚀 手动选择`[]🎯 全球直连",
    "custom_proxy_group=🇬 谷歌服务`select`[]🚀 手动选择`[]🎯 全球直连",
    "custom_proxy_group=🍎 苹果服务`select`[]🎯 全球直连`[]🚀 手动选择",
    "custom_proxy_group=Ⓜ️ 微软服务`select`[]🎯 全球直连`[]🚀 手动选择",
    "custom_proxy_group=🎮 游戏平台`select`[]🎯 全球直连`[]🚀 手动选择",
    "custom_proxy_group=🎮 Steam`select`[]🎯 全球直连`[]🚀 手动选择",
    "custom_proxy_group=🚀 测速工具`select`[]🎯 全球直连`[]🚀 手动选择",
    "custom_proxy_group=🐟 漏网之鱼`select`[]🚀 手动选择`[]🎯 全球直连",
    "custom_proxy_group=🔀 非标端口`select`[]🐟 漏网之鱼`[]🎯 全球直连",
    "custom_proxy_group=🎯 全球直连`select`[]DIRECT",
]

AD5X_RULES = [
    "DOMAIN-SUFFIX,flashforge.com",
    "DOMAIN-SUFFIX,fdmcloud.flashforge.com",
    "DOMAIN-SUFFIX,voxelshare.com",
    "DOMAIN,flashforge.oss-us-east-1.aliyuncs.com",
    "DOMAIN-SUFFIX,netease.im",
    "DOMAIN,httpdns.n.netease.com",
    "DOMAIN,nos.netease.com",
    "DOMAIN-SUFFIX,chatnos.com",
]

CN_HTTPDNS_RULES = [
    "DOMAIN-SUFFIX,dns.weixin.qq.com",
    "DOMAIN-SUFFIX,dns.weixin.qq.com.cn",
    "DOMAIN-SUFFIX,udns.weixin.qq.com",
    "DOMAIN-SUFFIX,dns.wechat.com",
    "DOMAIN-SUFFIX,paydns.weixin.qq.com",
    "DOMAIN-SUFFIX,paydns.wechatpay.cn",
    "DOMAIN-SUFFIX,dns.qq.com",
    # nameserver-policy resolvers for geosite:cn. respect-rules sends them through
    # the rules, and a proxied lookup makes CN domains resolve to overseas CDN nodes.
    "DOMAIN,dns.alidns.com",
    "DOMAIN,doh.pub",
]

def ai_dns_hosts() -> list[str]:
    """Only explicitly marked AI destinations receive resolver overrides."""
    hosts = []
    for line in AI_RULES.read_text(encoding="utf-8").splitlines():
        if not line.endswith(" # ai-dns"):
            continue
        match = re.fullmatch(r"(DOMAIN|DOMAIN-SUFFIX),([a-z0-9-]+(?:\.[a-z0-9-]+)+) # ai-dns", line)
        if not match:
            raise ValueError("Only literal domains and suffixes may be marked for AI DNS")
        hosts.append(("+." if match[1] == "DOMAIN-SUFFIX" else "") + match[2])
    if not hosts or len(hosts) != len(set(hosts)):
        raise ValueError("AI DNS scope must be nonempty and unique")
    return hosts


BASE_CONFIG_TEXT = """\
mixed-port: 7893
allow-lan: true
mode: rule
log-level: info
ipv6: false
unified-delay: true
tcp-concurrent: true

profile:
  store-selected: true
  store-fake-ip: true

sniffer:
  enable: true
  override-destination: true
  sniff:
    TLS:
      ports:
        - 443
        - 8443
    HTTP:
      ports:
        - 80
        - 8080-8880
      override-destination: true
  skip-domain:
    - "+.apple.com"
    - "+.flashforge.com"
    - "+.fdmcloud.flashforge.com"
    - "+.voxelshare.com"
    - "+.netease.im"
    - "+.chatnos.com"
  parse-pure-ip: true
  force-dns-mapping: true

dns:
  enable: true
  cache-algorithm: arc
  use-hosts: true
  use-system-hosts: false
  listen: 0.0.0.0:7874
  ipv6: false
  enhanced-mode: fake-ip
  fake-ip-range: 198.18.0.1/16
  fake-ip-filter:
    - "*.lan"
    - "*.local"
    - "localhost.ptlogin2.qq.com"
    - "+.flashforge.com"
    - "+.fdmcloud.flashforge.com"
    - "+.voxelshare.com"
    - "+.netease.im"
    - "+.chatnos.com"
    - "geosite:cn"
  fake-ip-filter-mode: blacklist
  respect-rules: true
  default-nameserver:
    - tls://1.1.1.1:853
    - tls://8.8.8.8:853
  proxy-server-nameserver:
    - tls://1.1.1.1:853
    - tls://8.8.8.8:853
  nameserver: &proxy-dns
    - https://cloudflare-dns.com/dns-query#🚀 手动选择
    - https://dns.google/dns-query#🚀 手动选择
    - https://dns.quad9.net/dns-query#🚀 手动选择
  nameserver-policy:
""" + "".join(f'    "{host}": *proxy-dns\n' for host in ai_dns_hosts()) + """\
    "geosite:cn":
      - https://dns.alidns.com/dns-query
      - https://doh.pub/dns-query
"""

# Desktop/mobile clients share the router rules; only the gateway-specific base differs.
CLIENT_TUN_TEXT = """\
tun:
  enable: true
  stack: mixed
  auto-route: true
  auto-detect-interface: true
  strict-route: true
  dns-mode: hijack
  inet6-address:
    - fdfe:dcba:9876::1/126
  dns-hijack:
    - any:53
    - tcp://any:53

"""


def build_client_base_config() -> str:
    replacements = [
        # Capture native IPv6 into TUN and reject it before all routing rules.
        # dns.ipv6 stays false: enabling IPv6 ingress is not enabling IPv6 egress.
        ("\nipv6: false\n", "\nipv6: true\n"),
        ("allow-lan: true\n", "allow-lan: false\n"),
        ("  listen: 0.0.0.0:7874\n", ""),
        ("\nsniffer:\n", f"\n{CLIENT_TUN_TEXT}sniffer:\n"),
    ]
    text = BASE_CONFIG_TEXT
    for old, new in replacements:
        if text.count(old) != 1:
            raise RuntimeError(f"Client base anchor not found exactly once: {old!r}")
        text = text.replace(old, new)
    return text


CLIENT_BASE_CONFIG_TEXT = build_client_base_config()

FORBIDDEN_RULE_HINTS = ("广告", "去广告", "拦截", "adblock", "reject")
FORBIDDEN_REGION_GROUPS = ("🇭🇰", "🇯🇵", "🇸🇬", "🇼🇸", "🇰🇷", "香港节点", "日本节点", "新加坡节点", "台湾节点", "韩国节点")


def fetch_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Tutu-GW-oc-sync"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def is_forbidden_line(line: str) -> bool:
    lowered = line.lower()
    return any(hint in lowered for hint in FORBIDDEN_RULE_HINTS)


def insert_custom_rulesets(lines: list[str]) -> list[str]:
    # Match the resource identity while allowing the upstream CDN host to change.
    anchors = [line for line in lines if re.fullmatch(
        r"ruleset=🚀 手动选择,clash-classic:https://[^/]+/gh/"
        r"Aethersailor/Custom_OpenClash_Rules@main/rule/"
        r"Custom_Proxy_Classical_IP\.yaml,\d+", line
    )]
    if len(anchors) != 1:
        raise RuntimeError(f"Expected one upstream proxy ruleset anchor, found {len(anchors)}")
    anchor = anchors[0]

    output: list[str] = []
    inserted = False
    for line in lines:
        if is_forbidden_line(line):
            continue
        output.append(line)
        if line == anchor and not inserted:
            output.append(";本仓库自定义规则")
            output.extend(CUSTOM_RULESETS)
            inserted = True

    return output


def insert_priority_rulesets(lines: list[str]) -> list[str]:
    # Private networks keep priority; service routing precedes every general rule.
    anchor = "ruleset=🎯 全球直连,[]GEOIP,private,no-resolve"
    if lines.count(anchor) != 1:
        raise RuntimeError("Expected one private-network ruleset anchor")
    index = lines.index(anchor) + 1
    output = [*lines[:index], QUIC_BLOCK_RULESET, POLYMARKET_RULESET, AI_RULESET, *lines[index:]]
    # IPv6 must be blocked even when its destination belongs to a private range.
    first_rule = next(i for i, line in enumerate(output) if line.startswith("ruleset="))
    output[first_rule:first_rule] = [CN_IPV6_DIRECT_RULESET, IPV6_BLOCK_RULESET]
    return output


def preserve_game_priority(lines: list[str]) -> list[str]:
    # Upstream moved category-games before Microsoft and Google. Keep the
    # deployed order (also used by Surge) when a domain belongs to both.
    games = "ruleset=🎮 游戏平台,[]GEOSITE,category-games"
    gfw = "ruleset=🚀 手动选择,[]GEOSITE,gfw"
    if lines.count(games) != 1 or lines.count(gfw) != 1:
        raise RuntimeError("Expected one category-games and one gfw rule")
    output = lines.copy()
    output.remove(games)
    output.insert(output.index(gfw) + 1, games)
    return output


def insert_fail_closed_guards(lines: list[str]) -> list[str]:
    # Mihomo skips a rule when its selected proxy cannot carry UDP. Repeat the
    # same match with REJECT so it cannot fall through to a later direct rule.
    output: list[str] = []
    providers: set[str] = set()
    for line in lines:
        output.append(line)
        if line.startswith("ruleset="):
            group, match = line.removeprefix("ruleset=").split(",", 1)
            if not match.startswith("[]"):
                # SubConverter-Extended names a provider after its filename.
                # Repeating the URL creates a second, independently cached copy.
                remote = re.fullmatch(
                    r"clash-(?:classic|domain|ipcidr):https?://[^,?#]+/([A-Za-z0-9_-]+)\.(?:yaml|mrs),\d+",
                    match,
                )
                if not remote:
                    raise RuntimeError(f"Unsupported rule provider: {match}")
                name = remote.group(1)
                if name in providers:
                    raise RuntimeError(f"Duplicate rule provider name: {name}")
                providers.add(name)
                match = f"[]RULE-SET,{name}"
            if group not in {"REJECT", "🎯 全球直连"}:
                output.append(f"ruleset=REJECT,{match}")
    return output


def insert_base_config(lines: list[str]) -> list[str]:
    base_line = BASE_LINE
    without_existing = [
        line
        for line in lines
        if not line.startswith(("clash_rule_base=", "include_remarks=", "exclude_remarks="))
    ]

    try:
        custom_index = without_existing.index("[custom]")
    except ValueError as error:
        raise RuntimeError("Upstream [custom] section not found") from error

    return [
        *without_existing[: custom_index + 1],
        base_line,
        INCLUDE_REMARKS,
        *without_existing[custom_index + 1 :],
    ]


def replace_proxy_groups(lines: list[str]) -> list[str]:
    start_marker = ";设置节点分组标志位"
    end_marker = ";设置分组标志位"
    try:
        start = lines.index(start_marker)
        end = lines.index(end_marker)
    except ValueError as error:
        raise RuntimeError("Upstream proxy group markers not found") from error

    if start >= end:
        raise RuntimeError("Invalid upstream proxy group marker order")

    replacement = [
        start_marker,
        *CUSTOM_PROXY_GROUPS,
        end_marker,
    ]
    return [*lines[:start], *replacement, *lines[end + 1 :]]


def normalize_list_rule(line: str) -> str | None:
    line = re.split(r"\s+#", line.strip(), maxsplit=1)[0].strip()
    if not line or line.startswith("#"):
        return None
    if line == SENTRY_RULE:
        return line

    parts = [part.strip() for part in line.split(",")]
    if parts[0] not in {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "IP-CIDR", "IP-CIDR6"}:
        raise ValueError(f"Unsupported service rule: {line}")
    if len(parts) != 2 and not (parts[0] in {"IP-CIDR", "IP-CIDR6"} and parts[2:] == ["no-resolve"]):
        raise ValueError(f"Unsupported service rule: {line}")
    return ",".join(parts)


def deduplicate_rules(rules: list[str]) -> list[str]:
    """Only compare within one policy-free list. Keep the surviving rules in source order."""
    unique = {}
    for rule in rules:
        kind, _, value = rule.partition(",")
        unique.setdefault((kind, value.lower()), rule)
    suffixes = {value for kind, value in unique if kind == "DOMAIN-SUFFIX"}
    keywords = {value for kind, value in unique if kind == "DOMAIN-KEYWORD"}
    kept = []
    for (kind, value), rule in unique.items():
        if kind in {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-WILDCARD"}:
            # Only whole labels count. A wildcard must have a literal covered tail.
            tail = value.partition(".")[2] if kind == "DOMAIN-SUFFIX" else value
            while tail and tail not in suffixes:
                tail = tail.partition(".")[2]
            if tail:
                continue
        if kind in {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD"} and any(
                word in value and (kind != "DOMAIN-KEYWORD" or word != value) for word in keywords):
            continue
        kept.append(rule)
    return kept


def write_classical_provider(path: Path, rules: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = ["payload:"]
    payload.extend(f"  - {rule}" for rule in rules)
    path.write_text("\n".join(payload) + "\n", encoding="utf-8")


def service_rules() -> dict[str, list[str]]:
    """Read the same source files for both clients, even on Surge-only runs."""
    def read_rules(path: Path) -> list[str]:
        return [rule for line in path.read_text(encoding="utf-8").splitlines()
                if (rule := normalize_list_rule(line))]

    lists = {"Polymarket": read_rules(POLYMARKET_RULES), "AI": read_rules(AI_RULES),
             "AD5X": AD5X_RULES, "CN_HTTPDNS": CN_HTTPDNS_RULES}
    for name, rules in lists.items():
        validate_surge_list(name, "\n".join(rules))
    return {name: deduplicate_rules(rules) for name, rules in lists.items()}


def write_custom_providers() -> None:
    rules = service_rules()
    write_classical_provider(AI_PROVIDER, rules["AI"])
    write_classical_provider(AD5X_PROVIDER, rules["AD5X"])
    write_classical_provider(CN_HTTPDNS_PROVIDER, rules["CN_HTTPDNS"])
    write_classical_provider(POLYMARKET_PROVIDER, rules["Polymarket"])


def write_base_config() -> None:
    BASE_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    BASE_CONFIG.write_text(BASE_CONFIG_TEXT, encoding="utf-8")
    CLIENT_BASE_CONFIG.write_text(CLIENT_BASE_CONFIG_TEXT, encoding="utf-8")


# Surge cannot read Mihomo MRS/YAML. Keep the large lists outside the profile
# so the iOS extension can index them compactly, including on the first launch.
META_GEO = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo"
SAILOR = "https://raw.githubusercontent.com/Aethersailor/Custom_OpenClash_Rules/main/rule"
SURGE_LISTS = {
    **{name: f"{META_GEO}/geosite/classical/{name}.list" for name in (
        "private", "category-games@cn", "category-public-tracker", "github",
        "category-speedtest", "apple", "steam", "microsoft", "googlefcm",
        "google", "gfw", "category-games", "cn",
    )},
    **{f"{name}-ip": f"{META_GEO}/geoip/classical/{name}.list" for name in ("google", "private")},
    **{name: f"{SAILOR}/{name}.list" for name in (
        "Custom_Direct", "Custom_Proxy", "Encrypted_DNS", "Game_Download_CDN",
    )},
}


def surge_list(name: str, text: str) -> str:
    """Convert classical rules, rejecting changes of format instead of losing a rule."""
    result = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ";", "//")):
            continue
        kind, _, value = line.partition(",")
        if kind == "DOMAIN-REGEX":
            # Surge has no DOMAIN-REGEX. Some patterns are covered by suffixes.
            if name == "private" and value == "^[a-z]([a-z0-9-]{0,61}[a-z0-9])?$":
                result.append("HOSTNAME-TYPE,SIMPLE")
            elif name == "cn" and value == r".+\.awsdns-cn-[0-9][0-9]\.(biz|com|net|top)$":
                # Require a subdomain and keep both digits mandatory.
                result.extend(f"DOMAIN-WILDCARD,?*.awsdns-cn-[0-9][0-9].{tld}"
                              for tld in ("biz", "com", "net", "top"))
            elif name == "cn" and value == r".+\.awsdns-cn-[0-9][a-e0-9]\.cn$":
                result.extend(f"DOMAIN-WILDCARD,?*.awsdns-cn-[0-9]{last}.cn"
                              for last in ("[0-9]", "a", "b", "c", "d", "e"))
            elif any(value.endswith(suffix.replace(".", r"\.") + "$") and
                     f"DOMAIN-SUFFIX,{suffix}" in text.splitlines()
                     for suffix in ("ooklaserver.net", "googlevideo.com", "xn--ngstr-lra8j.com")):
                continue
            elif value == r"^.+-mihayo\.akamaized\.net$":
                result.append("DOMAIN-WILDCARD,?*-mihayo.akamaized.net")
            elif value == r"^epicgames-download\d\.akamaized\.net$":
                result.append("DOMAIN-WILDCARD,epicgames-download[0-9].akamaized.net")
            elif value in (r"^cdn\d-epicgames-\d+\.file\.myqcloud\.com$",
                            r"^epicgames-download\d-\d+\.file\.myqcloud\.com$"):
                prefix = value[1:].split(r"\d+")[0].replace(r"\d", "[0-9]")
                # One label is at most 63 characters. '*' would also accept other domains.
                for digits in range(1, 64 - len(prefix.replace("[0-9]", "0"))):
                    result.append(f"DOMAIN-WILDCARD,{prefix}{'[0-9]' * digits}.file.myqcloud.com")
            else:
                raise ValueError(f"Unsupported regular expression in {name}: {value}")
            continue
        if name == "Custom_Direct" and kind == "DOMAIN-KEYWORD":
            # The Clash client's Domain + Classical_IP providers omit keywords.
            continue
        if kind == "DST-PORT":
            kind = "DEST-PORT"
        if kind == "IP-CIDR" and ":" in value:
            kind = "IP-CIDR6"
        if kind not in {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "IP-CIDR",
                        "IP-CIDR6", "DEST-PORT", "SRC-PORT"} or not value:
            raise ValueError(f"Unsupported rule in {name}: {line}")
        result.append(f"{kind},{value}")
    if not result:
        raise ValueError(f"Empty Surge rule list: {name}")
    # A malformed subdomain must still fail validation even if a suffix covers it.
    validate_surge_list(name, "\n".join(result))
    return "\n".join(deduplicate_rules(result)) + "\n"


def download_surge_lists() -> dict[str, str]:
    with ThreadPoolExecutor(max_workers=5) as pool:
        return {name: surge_list(name, data) for name, data in
                zip(SURGE_LISTS, pool.map(fetch_text, SURGE_LISTS.values()))}


def validate_surge_list(name: str, data: str, previous: str = "") -> None:
    """Surge skips malformed entries. Fail the entire publication instead."""
    lines = data.splitlines()
    old_count = sum(1 for line in previous.splitlines() if not line.startswith("#"))
    if not lines or len(lines) * 4 < old_count * 3:
        raise ValueError(f"Empty rule set or more than 25% loss: {name}")
    for number, line in enumerate(lines, 1):
        kind, _, value = line.partition(",")
        if kind in ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD"):
            valid = re.fullmatch(r"[A-Za-z0-9_.-]+", value)
        elif kind == "DOMAIN-WILDCARD":
            valid = re.fullmatch(r"(?:[A-Za-z0-9_.?*-]|\[0-9\])+", value)
        elif kind in ("IP-CIDR", "IP-CIDR6"):
            network = ipaddress.ip_network(value.removesuffix(",no-resolve"), strict=False)
            valid = "/" in value and network.version == (4 if kind == "IP-CIDR" else 6)
        elif kind in ("SRC-PORT", "DEST-PORT"):
            valid = value.isdecimal() and 1 <= int(value) <= 65535
        elif kind == "AND":
            valid = name == "AI" and line == SENTRY_RULE
        else:
            valid = line == "HOSTNAME-TYPE,SIMPLE" and name == "private"
        if not valid:
            raise ValueError(f"Invalid Surge rule in {name} at line {number}")


def surge_attribution(name: str) -> str:
    if name not in SURGE_LISTS:
        return ""
    url = SURGE_LISTS[name]
    license_note = ("MetaCubeX/meta-rules-dat (GPL-3.0, see COPYING.MetaCubeX)"
                    if url.startswith(META_GEO) else
                    "Aethersailor/Custom_OpenClash_Rules (CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/)")
    return f"# Converted for Surge by Tutu_GW from {license_note}\n# Source: {url}\n"


def publish_surge_rules() -> None:
    """Generate a public, policy-free snapshot. No subscription inputs here."""
    lists = download_surge_lists()
    lists.update({name: "\n".join(rules) + "\n" for name, rules in service_rules().items()})
    profile = build_surge_config()
    names = re.findall(r"(?m)^RULE-SET,https://[^,\n]+/([^/,]+)\.list,", profile)
    if sorted(names) != sorted(lists):
        raise ValueError("Surge rule set references and generated files disagree")
    for name, data in lists.items():
        path = SURGE_RULE_DIR / f"{name}.list"
        validate_surge_list(name, data, path.read_text(encoding="utf-8") if path.exists() else "")
    # Only after all sources have passed validation. CI publishes one Git commit.
    SURGE_RULE_DIR.mkdir(parents=True, exist_ok=True)
    for name, data in lists.items():
        (SURGE_RULE_DIR / f"{name}.list").write_text(surge_attribution(name) + data, encoding="utf-8")
    SURGE_TARGET.write_text(profile, encoding="utf-8")
    print(f"Generated {len(lists)} Surge rule sets and {SURGE_TARGET}")


def build_surge_config(ssids: tuple[str, ...] = (), policy_path: str = "", *, local: bool = False) -> str:
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", ssid) for ssid in ssids):
        raise ValueError("Expected literal Wi-Fi names, without wildcards or delimiters")
    if policy_path and not re.fullmatch(r'https://[^\s,"]+', policy_path):
        raise ValueError("Expected an HTTPS Surge policy URL")
    networks = "\n".join(f"SSID:{ssid} suspend=true" for ssid in ssids)
    groups = []
    for definition in CUSTOM_PROXY_GROUPS:
        name, kind, *members = definition.removeprefix("custom_proxy_group=").split("`")
        if members[0] in (MANUAL_NODE_FILTER, POLYMARKET_NODE_FILTER):
            # An empty Surge group defaults to DIRECT. Keep an explicit REJECT
            # even if the subscription fails or no node matches after a refresh.
            choices = ["REJECT"]
            if policy_path:
                choices.extend([f"policy-path={policy_path}", "update-interval=3600",
                                f"policy-regex-filter={members[0]}"])
        else:
            choices = [m.removeprefix("[]") for m in members]
        groups.append(f"{name} = {kind}, {', '.join(choices)}")

    # Credentials and home SSIDs belong only in the user's private copy.
    source = ("Keep TutuGW/ beside this profile." if local else
              "Remote rule sets refresh every 8 hours. Add a private Surge policy URL to both node groups.")
    # Match core names without a lookup, even on a device's first start before
    # external resources load. Send the hostname to the proxy for resolution.
    ai_domains = "\n".join(
        f"DOMAIN-SUFFIX,{host[2:]},🤖 AI服务" if host.startswith("+.") else f"DOMAIN,{host},🤖 AI服务"
        for host in ai_dns_hosts()
    )
    profile = f"""\
# Tutu_GW · Surge Mac 6.13+ / iOS 6.1+
# {source}
# Select a US-RELAY and an HK node once per device.
[General]
loglevel = notify
allow-wifi-access = false
allow-hotspot-access = false
auto-suspend = false
include-all-networks = false
udp-policy-not-supported-behaviour = REJECT
ipv6 = false
ipv6-vif = auto
dns-server = system
encrypted-dns-server = https://dns.alidns.com/dns-query, https://doh.pub/dns-query
use-local-host-item-for-proxy = false

[SSID Setting]
{networks or "# SSID:HomeWiFi suspend=true"}

[Proxy Group]
""" + "\n".join(groups) + """

[Rule]
AND,((IP-CIDR6,::/0,no-resolve),(GEOIP,CN,no-resolve)),🎯 全球直连
IP-CIDR6,::/0,REJECT,no-resolve
RULE-SET,TutuGW/private.list,🎯 全球直连,no-resolve
RULE-SET,TutuGW/private-ip.list,🎯 全球直连,no-resolve
AND,((PROTOCOL,UDP),(DEST-PORT,443)),REJECT
RULE-SET,Polymarket,Polymarket 国际站
# AI-only DNS: no local address lookup before the proxy receives the hostname.
""" + ai_domains + """
# Surge iOS ignores process rules. Never match general browsers or runtimes.
PROCESS-NAME,/Applications/ChatGPT.app/,🤖 AI服务
PROCESS-NAME,/Applications/Claude.app/,🤖 AI服务
PROCESS-NAME,/Applications/Cursor.app/,🤖 AI服务
PROCESS-NAME,claude,🤖 AI服务
PROCESS-NAME,codex,🤖 AI服务
RULE-SET,AI,🤖 AI服务,no-resolve
RULE-SET,TutuGW/Custom_Direct.list,🎯 全球直连,no-resolve
RULE-SET,TutuGW/Custom_Proxy.list,🚀 手动选择,no-resolve
RULE-SET,AD5X,🖨️ AD5X切片
RULE-SET,CN_HTTPDNS,🎯 全球直连
RULE-SET,TutuGW/Encrypted_DNS.list,🚀 手动选择,no-resolve
RULE-SET,TutuGW/category-games@cn.list,🎯 全球直连
RULE-SET,TutuGW/Game_Download_CDN.list,🎯 全球直连,no-resolve
RULE-SET,TutuGW/category-public-tracker.list,🎯 全球直连
RULE-SET,TutuGW/github.list,🚀 GitHub
RULE-SET,TutuGW/category-speedtest.list,🚀 测速工具
RULE-SET,TutuGW/apple.list,🍎 苹果服务
RULE-SET,TutuGW/steam.list,🎮 Steam
RULE-SET,TutuGW/microsoft.list,Ⓜ️ 微软服务
RULE-SET,TutuGW/googlefcm.list,📢 谷歌FCM
RULE-SET,TutuGW/google.list,🇬 谷歌服务
RULE-SET,TutuGW/gfw.list,🚀 手动选择
RULE-SET,TutuGW/category-games.list,🎮 游戏平台
RULE-SET,TutuGW/google-ip.list,🇬 谷歌服务,no-resolve
RULE-SET,TutuGW/cn.list,🎯 全球直连
GEOIP,CN,🎯 全球直连,no-resolve
DEST-PORT,1-79,🔀 非标端口
DEST-PORT,81-442,🔀 非标端口
DEST-PORT,444-65535,🔀 非标端口
FINAL,🐟 漏网之鱼
"""
    if local:
        for label, rules in service_rules().items():
            profile += f"\n[Ruleset {label}]\n" + "\n".join(rules) + "\n"
        return profile

    def remote_rule(match: re.Match) -> str:
        name = match[1].removeprefix("TutuGW/").removesuffix(".list")
        return (f"RULE-SET,{RAW_BASE}/{SURGE_RULE_DIR}/{name}.list,{match[2]},"
                f"update-interval={SURGE_INTERVAL}")

    return re.sub(r"(?m)^RULE-SET,([^,\n]+),(.+)$", remote_rule, profile)


def write_surge_bundle(directory: Path) -> None:
    """Build a standalone local snapshot with --surge-dir NEW_DIRECTORY.

    Set SURGE_POLICY_URL to the private Surge-format subscription, and
    SURGE_SUSPEND_SSIDS to comma-separated literal Wi-Fi names. Never put
    either value in the repository. The default sync always emits a blank
    template, even if those environment variables are set.
    """
    # Never overwrite an installed profile or send local credentials to a converter.
    if directory.exists():
        raise FileExistsError("Please supply a new Surge staging directory")
    ssids = tuple(filter(None, os.environ.get("SURGE_SUSPEND_SSIDS", "").split(",")))
    policy_url = os.environ.get("SURGE_POLICY_URL", "")
    if (ssids or policy_url) and directory.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("Please keep private Surge profiles outside the repository")
    profile = build_surge_config(ssids, policy_url, local=True)
    converted = download_surge_lists()
    directory.mkdir(mode=0o700)
    (directory / "TutuGW").mkdir()
    for name, data in converted.items():
        (directory / "TutuGW" / f"{name}.list").write_text(data, encoding="utf-8")
    with (directory / SURGE_TARGET.name).open("x", encoding="utf-8") as profile_file:
        os.fchmod(profile_file.fileno(), 0o600)
        profile_file.write(profile)


# Node filters use the shared US-RELAY-/HK- prefixes on both platforms.
CLIENT_REPLACEMENTS = [
    (BASE_LINE, CLIENT_BASE_LINE),
]


def build_client_config(text: str) -> str:
    for old, new in CLIENT_REPLACEMENTS:
        if text.count(old) != 1:
            raise RuntimeError(f"Client config anchor not found exactly once: {old}")
        text = text.replace(old, new)
    return text


def build_friend_config(client_text: str) -> str:
    drop_lines = [
        INCLUDE_REMARKS,
        POLYMARKET_RULESET,
        f"ruleset=REJECT,[]RULE-SET,{POLYMARKET_PROVIDER.stem}",
        AD5X_RULESET,
        f"ruleset=REJECT,[]RULE-SET,{AD5X_PROVIDER.stem}",
        POLYMARKET_PROXY_GROUP,
        AD5X_PROXY_GROUP,
    ]
    lines = client_text.splitlines()
    for target in drop_lines:
        if lines.count(target) != 1:
            raise RuntimeError(f"Friend config removal anchor not found exactly once: {target}")
    drop_set = set(drop_lines)
    filtered = [line for line in lines if line not in drop_set]
    if filtered.count(MANUAL_GROUP) != 1:
        raise RuntimeError(f"Friend config manual group not found exactly once: {MANUAL_GROUP}")
    filtered = [FRIEND_MANUAL_GROUP if line == MANUAL_GROUP else line for line in filtered]
    return "\n".join(filtered).rstrip() + "\n"


def validate_friend_generated(text: str) -> None:
    required = [
        "[custom]",
        CLIENT_BASE_LINE,
        CN_IPV6_DIRECT_RULESET,
        IPV6_BLOCK_RULESET,
        QUIC_BLOCK_RULESET,
        AI_RULESET,
        CN_HTTPDNS_RULESET,
        FRIEND_MANUAL_GROUP,
        "enable_rule_generator=true",
        "overwrite_original_rules=true",
    ]
    missing = [item for item in required if item not in text]
    if missing:
        raise RuntimeError(f"Generated friend config missing required content: {missing}")

    for unwanted in ("include_remarks=", "Polymarket", AD5X_GROUP, "AD5X_Classical.yaml"):
        if unwanted in text:
            raise RuntimeError(f"Unexpected personal content in friend config: {unwanted}")

    custom_group_lines = [line for line in text.splitlines() if line.startswith("custom_proxy_group=")]
    forbidden = [
        line
        for line in custom_group_lines
        if any(region in line for region in FORBIDDEN_REGION_GROUPS)
    ]
    if forbidden:
        raise RuntimeError(f"Forbidden region groups remain in friend config: {forbidden}")

    if any(is_forbidden_line(line) for line in text.splitlines()
           if not line.startswith("ruleset=REJECT,")
           and line != FRIEND_MANUAL_GROUP):
        raise RuntimeError("Forbidden ad-block/reject content remains in friend config")

    if "全部节点" in text or "机场自动" in text:
        raise RuntimeError("Unexpected legacy group remains in friend config")

    if any(legacy in text for legacy in ("自建优先", "🔒 RELAY", "9929", "`fallback`")):
        raise RuntimeError("Retired proxy groups remain in friend config")


def validate_generated(text: str, replacements: list[tuple[str, str]] = []) -> None:
    required = [
        "[custom]",
        BASE_LINE,
        INCLUDE_REMARKS,
        *CUSTOM_RULESETS,
        POLYMARKET_RULESET,
        AI_RULESET,
        POLYMARKET_PROXY_GROUP,
        MANUAL_GROUP,
        IPV6_BLOCK_RULESET,
        QUIC_BLOCK_RULESET,
        "ruleset=🤖 AI服务,clash-classic:",
        "ruleset=🖨️ AD5X切片,clash-classic:",
        "enable_rule_generator=true",
        "overwrite_original_rules=true",
    ]
    replaced = dict(replacements)
    required = [replaced.get(item, item) for item in required]
    missing = [item for item in required if item not in text]
    if missing:
        raise RuntimeError(f"Generated config missing required content: {missing}")

    custom_group_lines = [line for line in text.splitlines() if line.startswith("custom_proxy_group=")]
    forbidden = [
        line
        for line in custom_group_lines
        if any(region in line for region in FORBIDDEN_REGION_GROUPS)
    ]
    if forbidden:
        raise RuntimeError(f"Forbidden non-US proxy groups remain: {forbidden}")

    # Only our explicit security guards may reject. Upstream ad filtering is
    # still removed before guards are inserted.
    if any(is_forbidden_line(line) for line in text.splitlines()
           if not line.startswith("ruleset=REJECT,")
           and line not in {MANUAL_GROUP, POLYMARKET_PROXY_GROUP}):
        raise RuntimeError("Forbidden ad-block/reject content remains")

    if "全部节点" in text:
        raise RuntimeError("Redundant all-nodes group remains")

    if "机场自动" in text:
        raise RuntimeError("Airport proxy group remains")

    if any(legacy in text for legacy in ("自建优先", "🔒 RELAY", "9929", "`fallback`")):
        raise RuntimeError("Retired proxy groups remain")


def main() -> int:
    if sys.argv[1:] == ["--surge-rules"]:
        publish_surge_rules()
        return 0
    if len(sys.argv) == 3 and sys.argv[1] == "--surge-dir":
        write_surge_bundle(Path(sys.argv[2]))
        return 0
    if len(sys.argv) != 1:
        raise ValueError("Expected no arguments, --surge-rules or --surge-dir NEW_DIRECTORY")
    upstream = fetch_text(UPSTREAM_URL)
    lines = [line.rstrip() for line in upstream.replace("\r\n", "\n").splitlines()]
    lines = insert_base_config(lines)
    lines = insert_custom_rulesets(lines)
    lines = insert_priority_rulesets(lines)
    lines = preserve_game_priority(lines)
    lines = insert_fail_closed_guards(lines)
    lines = replace_proxy_groups(lines)
    output = "\n".join(lines).rstrip() + "\n"
    validate_generated(output)
    client_output = build_client_config(output)
    validate_generated(client_output, CLIENT_REPLACEMENTS)
    friend_output = build_friend_config(client_output)
    validate_friend_generated(friend_output)

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(output, encoding="utf-8")
    CLIENT_TARGET.write_text(client_output, encoding="utf-8")
    FRIEND_TARGET.write_text(friend_output, encoding="utf-8")
    write_base_config()
    write_custom_providers()
    SURGE_TARGET.write_text(build_surge_config(), encoding="utf-8")
    print(f"Synced {TARGET}, {CLIENT_TARGET}, {FRIEND_TARGET}, and {SURGE_TARGET}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
