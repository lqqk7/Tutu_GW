import gzip
import io
import unittest
import zlib
from unittest.mock import call, patch

import refresh_oc_cdn as cdn


AI = "OC_Rules/rule/AI_Classical.yaml"
AD5X = "OC_Rules/rule/AD5X_Classical.yaml"
LITE = "OC_Rules/Custom_Clash_Lite.ini"
BEFORE = "a" * 40
DATA = b"payload:\n  - DOMAIN-SUFFIX,claude.ai\n"
OK = b'{"status":"ok"}'


class AssetSelectionTest(unittest.TestCase):
    @patch.object(cdn, "git")
    def test_invalid_base_cannot_select_unrelated_history(self, git):
        with self.assertRaises(ValueError):
            cdn.changed_assets("--all")
        git.assert_not_called()

    @patch.object(cdn, "git")
    def test_entire_push_only_selects_templates_and_providers(self, git):
        templates = [f"OC_Rules/Custom_Clash_{name}.ini" for name in ("Lite", "Client", "Friend")]
        git.return_value = "\0".join([AI, AD5X, *templates, "OC_Rules/surge/AI.list",
                                      "OC_Rules/Custom_Clash_Unknown.ini", "OC_Rules/Custom_Clash_Base.yaml",
                                      "OC_Rules/rule/nested/test.yaml",
                                      "OC_Rules/rule/test?alias.yaml", ""]).encode()
        self.assertEqual(cdn.changed_assets(BEFORE), [AI, AD5X, *templates])
        args = git.call_args.args
        self.assertIn("--diff-filter=AM", args)
        self.assertIn("--no-renames", args)
        self.assertEqual(args[-4:], (BEFORE, "HEAD", "--", cdn.RULES))

    @patch.object(cdn, "git", return_value=b"")
    @patch.object(cdn, "request")
    def test_no_changes_no_requests(self, request, git):
        self.assertEqual(cdn.main(BEFORE), 0)
        request.assert_not_called()

    @patch.object(cdn, "git")
    @patch.object(cdn, "refresh")
    def test_superseded_provider_skipped(self, refresh, git):
        git.side_effect = [(AI + "\0" + AD5X + "\0").encode(), (AI + "\0").encode(), DATA]
        self.assertEqual(cdn.main(BEFORE), 0)
        refresh.assert_called_once_with(AD5X, DATA)
        self.assertEqual(git.call_args, call("show", f"HEAD:{AD5X}"))

    @patch.object(cdn, "git")
    @patch.object(cdn, "refresh")
    def test_one_failure_does_not_skip_other_files(self, refresh, git):
        git.side_effect = [(AI + "\0" + AD5X + "\0").encode(), b"", DATA, DATA]
        refresh.side_effect = lambda path, expected: path != AI
        with patch("builtins.print") as log:
            self.assertEqual(cdn.main(BEFORE), 1)
        log.assert_called_once_with(f"::error::CDN refresh failed: {AI}")
        self.assertCountEqual(refresh.call_args_list, [call(AI, DATA), call(AD5X, DATA)])


class RefreshTest(unittest.TestCase):
    def setUp(self):
        quiet = patch("builtins.print")
        quiet.start()
        self.addCleanup(quiet.stop)

    @patch("urllib.request.urlopen")
    def test_purge_and_check_both_variants_on_exact_router_url(self, urlopen):
        plain = io.BytesIO(DATA)
        compressed = io.BytesIO(gzip.compress(DATA))
        reply = io.BytesIO(OK)
        reply.headers = plain.headers = {}
        compressed.headers = {"Content-Encoding": "gzip"}
        urlopen.side_effect = [reply, plain, compressed]
        self.assertTrue(cdn.refresh(AI, DATA))
        requests = [c.args[0] for c in urlopen.call_args_list]
        self.assertEqual({r.full_url for r in requests},
                         {"https://fastly.jsdelivr.net/gh/lqqk7/Tutu_GW@main/" + AI})
        self.assertEqual([r.get_method() for r in requests], ["PURGE", "GET", "GET"])
        self.assertEqual([r.get_header("Accept-encoding") for r in requests[1:]],
                         ["identity", "gzip"])

    @patch("time.sleep")
    @patch.object(cdn, "request")
    def test_stale_gzip_even_with_same_length_requires_new_purge(self, request, sleep):
        request.side_effect = [OK, DATA, DATA.replace(b"claude", b"xxxxxx"), OK, DATA, DATA]
        self.assertTrue(cdn.refresh(AI, DATA))
        self.assertEqual(request.call_args_list.count(call(cdn.CDN + AI, method="PURGE")), 2)
        sleep.assert_called_once()

    @patch("time.sleep")
    @patch.object(cdn, "request")
    def test_origin_still_old_after_edge_purge(self, request, sleep):
        request.side_effect = [OK, b"old snapshot"] * 3 + [OK, DATA, DATA]
        self.assertTrue(cdn.refresh(AI, DATA))
        self.assertEqual(sleep.call_count, 3)
        self.assertGreaterEqual(sum(c.args[0] for c in sleep.call_args_list), 30 * 60)

    @patch("time.sleep")
    @patch.object(cdn, "request")
    def test_template_retries_only_on_raw_until_both_variants_match(self, request, sleep):
        raw = "https://raw.githubusercontent.com/lqqk7/Tutu_GW/main/" + LITE
        request.side_effect = [DATA, b"stale", DATA, DATA]
        self.assertTrue(cdn.refresh(LITE, DATA))
        sleep.assert_called_once()
        self.assertEqual(request.call_args_list, [
            call(raw, encoding="identity"), call(raw, encoding="gzip"),
            call(raw, encoding="identity"), call(raw, encoding="gzip"),
        ])

    @patch("time.sleep")
    @patch.object(cdn, "request")
    def test_stale_template_fails_after_raw_retries(self, request, sleep):
        request.return_value = b"old"
        self.assertFalse(cdn.refresh(LITE, DATA))
        self.assertGreaterEqual(sum(c.args[0] for c in sleep.call_args_list), 300)
        self.assertTrue(all(c.args[0] == cdn.RAW + LITE for c in request.call_args_list))

    @patch.object(cdn, "request")
    def test_all_templates_only_read_github_raw(self, request):
        request.return_value = DATA
        for name in ("Lite", "Client", "Friend"):
            with self.subTest(name=name):
                path = f"OC_Rules/Custom_Clash_{name}.ini"
                request.reset_mock()
                self.assertTrue(cdn.refresh(path, DATA))
                self.assertEqual(request.call_args_list, [
                    call(cdn.RAW + path, encoding="identity"),
                    call(cdn.RAW + path, encoding="gzip"),
                ])

    @patch("time.sleep")
    @patch.object(cdn, "request")
    def test_exhausted_retries_fail(self, request, sleep):
        for attempt in ([OK, DATA, b"stale"], [OK, b"stale"], [b'{"status":"failed"}'],
                        [b"not JSON"], [TimeoutError()], [OK, DATA, zlib.error()]):
            with self.subTest(attempt=attempt):
                request.reset_mock()
                request.side_effect = attempt * 4
                self.assertFalse(cdn.refresh(AI, DATA))
                self.assertEqual(request.call_count, 4 * len(attempt))


if __name__ == "__main__":
    unittest.main()
