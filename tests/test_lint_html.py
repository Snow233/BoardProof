"""Check the offline single-board document as produced by the public CLI."""
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from src.loader import load


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class LintHtmlTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.html = self.work / "单板.html"
        self.data = self.work / "单板.json"

    def cli(self, *args, status):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", ROOT / "boardproof.py", *args,
             "--html", self.html, "--json", self.data],
            cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc

    def embedded_case(self):
        page = self.html.read_text(encoding="utf-8")
        blocks = re.findall(r'<script\b[^>]*\bid="cases"[^>]*>(.*?)</script>', page, re.S)
        self.assertEqual(len(blocks), 1)
        cases = json.loads(blocks[0])
        self.assertEqual(len(cases), 1)
        case = cases[0]
        self.assertTrue(case["title"])
        self.assertEqual(case["result"], json.loads(self.data.read_text(encoding="utf-8")))
        return case

    def lint(self, board, *flags, status):
        self.cli(board, "--lint", "--lint-strict", *flags, status=status)
        case = self.embedded_case()
        self.assertEqual(set(case), {"title", "board", "result"})
        self.assertEqual(case["board"], load(board))
        lint = case["result"]["lint"]
        self.assertEqual(lint["ok"], status == 0)
        return lint

    def test_refresh_warning_then_clean_board_then_comparison(self):
        broken = self.lint(EXAMPLES / "broken", status=1)
        finding, = broken["findings"]
        self.assertEqual((finding["ref"], finding["pin"]), ("C1", "1"))
        self.assertEqual(finding["source"], {"file": "Main.epcb2", "lines": [75]})

        base, swap = EXAMPLES / "base", EXAMPLES / "swap"
        self.assertEqual(self.lint(base, status=0)["findings"], [])
        self.cli(base, swap, status=0)
        case = self.embedded_case()
        self.assertEqual(set(case), {"title", "before", "after", "result"})
        self.assertEqual((case["before"], case["after"]), (load(base), load(swap)))
        self.assertEqual(case["result"]["changed_pins"], 2)

    def test_approval_and_invalidation_both_keep_the_csv_evidence(self):
        plan = EXAMPLES / "spare-nc.csv"
        original = self.lint(EXAMPLES / "spare.json", "--nc", plan, status=0)
        self.assertEqual(original["findings"], [])
        accepted, = original["nc"]["accepted"]
        self.assertEqual((accepted["ref"], accepted["pin"]), ("J1", "4"))
        wired = self.lint(EXAMPLES / "spare-wired.json", "--nc", plan, status=1)
        stale, = wired["nc"]["stale"]
        self.assertEqual(stale["net"], "+3V3")
        self.assertEqual(stale["reason"], accepted["reason"])
        self.assertEqual(stale["plan_source"], {"file": plan.name, "lines": [2]})
        self.assertEqual(wired["findings"][0]["rule"], "boardproof/lint/stale-nc")

    def test_project_and_nc_text_round_trip_as_data_only(self):
        label = '</script><img src="/local"><script>42</script> & @@SCRIPT@@ 中文'
        reason = "预留 </script><b>NC</b> & @@DATA@@"
        board = self.work / "board.json"
        board.write_text(json.dumps({"parts": [{"ref": "J1", "uid": "j", "device": label,
                                                "pins": {"1": "", "2": label}}]}), encoding="utf-8")
        plan = self.work / "plan.csv"
        plan.write_text(f"ref,pin,uid,reason\nJ1,1,j,{reason}\n", encoding="utf-8")
        lint = self.lint(board, "--nc", plan, status=1)
        self.assertEqual(lint["nc"]["accepted"][0]["reason"], reason)
        self.assertEqual(lint["findings"][0]["net"], label)
        page = self.html.read_text(encoding="utf-8")
        self.assertNotIn('<img src="/local">', page)
        self.assertNotIn("<b>NC</b>", page)
        self.assertIn("default-src 'none'", page)

    def test_unrelated_html_prevents_all_writes(self):
        original = b"<html>other report</html>"
        self.html.write_bytes(original)
        proc = self.cli(EXAMPLES / "base", "--lint", status=2)
        self.assertIn("拒绝覆盖", proc.stderr)
        self.assertEqual(self.html.read_bytes(), original)
        self.assertFalse(self.data.exists())
