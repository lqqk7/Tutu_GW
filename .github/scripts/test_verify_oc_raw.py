import gzip
import io
import unittest
import zlib
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import call, patch

import verify_oc_raw as raw


AI = "OC_Rules/rule/AI_Classical.yaml"
AD5X = "OC_Rules/rule/AD5X_Classical.yaml"
CN_HTTPDNS = "OC_Rules/rule/CN_HTTPDNS_Classical.yaml"
POLYMARKET = "OC_Rules/rule/Polymarket_Classical.yaml"
LITE = "OC_Rules/Custom_Clash_Lite.ini"
BEFORE = "a" * 40
DATA = b"payload:\n  - DOMAIN-SUFFIX,claude.ai\n"
TEMPLATES = [f"OC_Rules/Custom_Clash_{name}.ini" for name in ("Lite", "Client", "Friend")]
PROVIDERS = [AI, AD5X, CN_HTTPDNS, POLYMARKET]
RAW = "https://raw.githubusercontent.com/lqqk7/Tutu_GW/main/"


class AssetSelectionTest(unittest.TestCase):
    @patch.object(raw, "git")
    def test_invalid_base_cannot_select_unrelated_history(self, git):
        with self.assertRaises(ValueError):
            raw.changed_assets("--all")
        git.assert_not_called()

    @patch.object(raw, "git")
    def test_entire_push_only_selects_templates_and_providers(self, git):
        git.return_value = "\0".join([*PROVIDERS, *TEMPLATES, "OC_Rules/surge/AI.list",
                                      "OC_Rules/Custom_Clash_Unknown.ini", "OC_Rules/Custom_Clash_Base.yaml",
                                      "OC_Rules/rule/nested/test.yaml",
                                      "OC_Rules/rule/test?alias.yaml", ""]).encode()
        self.assertEqual(raw.changed_assets(BEFORE), [*PROVIDERS, *TEMPLATES])
        args = git.call_args.args
        self.assertIn("--diff-filter=AM", args)
        self.assertIn("--no-renames", args)
        self.assertEqual(args[-4:], (BEFORE, "HEAD", "--", raw.RULES))

    @patch.object(raw, "git")
    def test_zero_base_checks_all_published_assets(self, git):
        git.return_value = "\0".join([*PROVIDERS, *TEMPLATES, "OC_Rules/source/AI.list", ""]).encode()
        self.assertEqual(raw.changed_assets("0" * 40), PROVIDERS + TEMPLATES)
        git.assert_called_once_with("ls-tree", "-r", "-z", "--name-only", "HEAD", "--", raw.RULES)

    def test_templates_use_the_verified_provider_urls(self):
        root = Path(__file__).resolve().parents[2]
        for path in TEMPLATES:
            with self.subTest(path=path):
                rules = (root / path).read_text().splitlines()
                actual = [line.split(",")[1] for line in rules
                          if line.startswith("ruleset=") and "OC_Rules/rule/" in line]
                expected = [AI, CN_HTTPDNS] if path.endswith("_Friend.ini") else PROVIDERS
                self.assertCountEqual(actual, ["clash-classic:" + RAW + p for p in expected])

    def test_router_override_only_sets_the_four_provider_urls(self):
        root = Path(__file__).resolve().parents[2]
        module = (root / "OC_Rules/source/Tutu_GW_Raw.conf").read_text()
        lines = [line for line in module.splitlines() if line and not line.startswith("#")]
        self.assertEqual(lines[:2], ["[YAML]", "rule-providers:"])
        self.assertEqual(len(lines), 2 + 2 * len(PROVIDERS))
        self.assertCountEqual(list(zip(lines[2::2], lines[3::2])), [
            (f"  {Path(path).stem}:", f"    url: {RAW}{path}") for path in PROVIDERS
        ])

    @patch.object(raw, "git", return_value=b"")
    @patch.object(raw, "request")
    def test_no_changes_no_requests(self, request, git):
        self.assertEqual(raw.main(BEFORE), 0)
        request.assert_not_called()

    @patch.object(raw, "git")
    @patch.object(raw, "verify_asset")
    def test_superseded_provider_skipped(self, verify_asset, git):
        git.side_effect = [(AI + "\0" + AD5X + "\0").encode(), (AI + "\0").encode(), DATA]
        self.assertEqual(raw.main(BEFORE), 0)
        verify_asset.assert_called_once_with(AD5X, DATA)
        self.assertEqual(git.call_args, call("show", f"HEAD:{AD5X}"))

    @patch.object(raw, "git")
    @patch.object(raw, "verify_asset")
    def test_one_failure_does_not_skip_other_files(self, verify_asset, git):
        git.side_effect = [(AI + "\0" + AD5X + "\0").encode(), b"", DATA, DATA]
        verify_asset.side_effect = lambda path, expected: path != AI
        with patch("builtins.print") as log:
            self.assertEqual(raw.main(BEFORE), 1)
        log.assert_called_once_with(f"::error::GitHub Raw verification failed: {AI}")
        self.assertCountEqual(verify_asset.call_args_list, [call(AI, DATA), call(AD5X, DATA)])


class RawVerificationTest(unittest.TestCase):
    def setUp(self):
        quiet = patch("builtins.print")
        quiet.start()
        self.addCleanup(quiet.stop)

    @patch("urllib.request.urlopen")
    def test_all_templates_and_providers_only_get_exact_raw_urls(self, urlopen):
        for path in TEMPLATES + PROVIDERS:
            with self.subTest(path=path):
                plain = io.BytesIO(DATA)
                compressed = io.BytesIO(gzip.compress(DATA))
                plain.headers = {}
                compressed.headers = {"Content-Encoding": "gzip"}
                urlopen.reset_mock()
                urlopen.side_effect = [plain, compressed]
                self.assertTrue(raw.verify_asset(path, DATA))
                requests = [c.args[0] for c in urlopen.call_args_list]
                self.assertEqual([r.full_url for r in requests], [RAW + path] * 2)
                self.assertEqual([r.get_method() for r in requests], ["GET", "GET"])
                self.assertEqual([r.get_header("Accept-encoding") for r in requests],
                                 ["identity", "gzip"])

    @patch("time.sleep")
    @patch.object(raw, "request")
    def test_stale_gzip_of_same_length_rechecks_both_encodings(self, request, sleep):
        for path in (AI, LITE):
            with self.subTest(path=path):
                request.reset_mock()
                sleep.reset_mock()
                request.side_effect = [DATA, DATA.replace(b"claude", b"xxxxxx"), DATA, DATA]
                self.assertTrue(raw.verify_asset(path, DATA))
                sleep.assert_called_once()
                self.assertEqual(request.call_args_list, [
                    call(RAW + path, encoding="identity"), call(RAW + path, encoding="gzip"),
                ] * 2)

    @patch("time.sleep")
    @patch.object(raw, "request")
    def test_retry_window_covers_raw_cache(self, request, sleep):
        request.side_effect = [b"old snapshot"] * 3 + [DATA, DATA]
        self.assertTrue(raw.verify_asset(AI, DATA))
        self.assertEqual(sleep.call_count, 3)
        self.assertGreaterEqual(sum(c.args[0] for c in sleep.call_args_list), 300)

    @patch("time.sleep")
    @patch.object(raw, "request")
    def test_transient_raw_503_retries_without_changing_url(self, request, sleep):
        url = RAW + AD5X
        request.side_effect = [HTTPError(url, 503, "Unavailable", {}, None), DATA, DATA]
        self.assertTrue(raw.verify_asset(AD5X, DATA))
        sleep.assert_called_once()
        self.assertEqual(request.call_args_list, [
            call(url, encoding="identity"),
            call(url, encoding="identity"), call(url, encoding="gzip"),
        ])

    @patch("time.sleep")
    @patch.object(raw, "request")
    def test_exhausted_retries_fail(self, request, sleep):
        for path in (AI, LITE):
            for attempt in ([DATA, b"stale"], [b"stale"], [TimeoutError()], [DATA, zlib.error()]):
                with self.subTest(path=path, attempt=attempt):
                    request.reset_mock()
                    request.side_effect = attempt * 4
                    self.assertFalse(raw.verify_asset(path, DATA))
                    self.assertEqual(request.call_count, 4 * len(attempt))
                    self.assertTrue(all(c.args[0] == RAW + path for c in request.call_args_list))


if __name__ == "__main__":
    unittest.main()
