"""Follow a reserved connector pin from initial review to accidental rewiring."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPARE = ROOT / "examples" / "spare.json"
WIRED = ROOT / "examples" / "spare-wired.json"
PLAN = ROOT / "examples" / "spare-nc.csv"


class NCCliTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.data = self.work / "检查.json"
        self.sarif = self.work / "检查.sarif"
        self.markdown = self.work / "检查.md"
        self.outputs = ("--json", self.data, "--sarif", self.sarif, "--markdown", self.markdown)

    def cli(self, *args, status):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", ROOT / "boardproof.py", *args],
            cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def inspect(self, path, *plan, status):
        self.cli(path, "--lint", *plan, "--lint-strict", "--details", *self.outputs, status=status)
        report = json.loads(self.data.read_text(encoding="utf-8"))["lint"]
        results = json.loads(self.sarif.read_text(encoding="utf-8"))["runs"][0]["results"]
        self.assertEqual(report["ok"], status == 0)
        self.assertEqual(report["counts"]["total"], len(report["findings"]))
        self.assertEqual([item["ruleId"] for item in results],
                         [item["rule"] for item in report["findings"]])
        if plan:
            markdown = self.markdown.read_text(encoding="utf-8")
            self.assertIn("NC", markdown)
            self.assertIn("J1.4", markdown)
        return report, results

    def test_reservation_clears_only_the_reviewed_empty_pin(self):
        report, results = self.inspect(SPARE, status=1)
        finding, = report["findings"]
        self.assertEqual((finding["rule"], finding["ref"], finding["pin"]),
                         ("boardproof/lint/unassigned-pin", "J1", "4"))
        self.assertEqual(results[0]["level"], "warning")

        report, results = self.inspect(SPARE, "--nc", PLAN, status=0)
        self.assertEqual(results, [])
        self.assertEqual(report["nc"]["stale"], [])
        row, = report["nc"]["accepted"]
        self.assertEqual((row["ref"], row["pin"], row["uid"], row["line"]),
                         ("J1", "4", "connector-1", 2))

    def test_accidental_power_connection_fails_only_with_plan(self):
        report, _ = self.inspect(WIRED, status=0)
        self.assertEqual(report["findings"], [])

        report, results = self.inspect(WIRED, "--nc", PLAN, status=1)
        self.assertEqual(report["nc"]["accepted"], [])
        row, = report["nc"]["stale"]
        self.assertEqual((row["ref"], row["pin"], row["net"]), ("J1", "4", "+3V3"))
        finding, = results
        self.assertEqual(finding["ruleId"], "boardproof/lint/stale-nc")
        self.assertEqual(finding["level"], "warning")
        self.assertEqual(finding["properties"]["net"], "+3V3")
        location = finding["locations"][0]["physicalLocation"]
        self.assertEqual(location["artifactLocation"]["uri"], PLAN.name)
        self.assertEqual(location["region"]["startLine"], 2)

    def test_plan_requires_lint_and_one_board(self):
        for args in ((SPARE, WIRED), ("--demo",), (SPARE, WIRED, "--lint"), ("--lint",)):
            with self.subTest(args=args):
                result = self.cli(*args, "--nc", PLAN, *self.outputs, status=2)
                self.assertTrue(result.stderr)
                self.assertEqual(list(self.work.iterdir()), [])

    def test_bad_plan_does_not_replace_existing_reports(self):
        self.inspect(SPARE, "--nc", PLAN, status=0)
        previous = {p: p.read_bytes() for p in self.work.iterdir()}
        bad = self.work / "错误清单.csv"
        bad.write_bytes(PLAN.read_bytes() + b"J1,*,connector-1,invalid\n")
        result = self.cli(WIRED, "--lint", "--nc", bad, *self.outputs, status=2)
        self.assertIn("第 3 行", result.stderr)
        self.assertEqual({p: p.read_bytes() for p in previous}, previous)

    def test_plan_cannot_be_overwritten_by_a_report(self):
        target = self.work / PLAN.name
        target.write_bytes(PLAN.read_bytes())
        self.cli(SPARE, "--lint", "--nc", target, "--json", target, status=2)
        self.assertEqual(target.read_bytes(), PLAN.read_bytes())


if __name__ == "__main__":
    unittest.main()
