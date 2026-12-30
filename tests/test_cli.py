"""End-to-end CLI checks. All outputs and write-protection targets are disposable."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
BASE = EXAMPLES / "base"
SWAP = EXAMPLES / "swap"


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.html = self.work / "build" / "审查.html"
        self.data = self.work / "build" / "审查.json"

    def cli(self, *args, status=0):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", ROOT / "boardproof.py", *args],
                              cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        if status == 2:
            self.assertTrue(proc.stderr)
        return proc.stdout

    def result(self):
        return json.loads(self.data.read_text(encoding="utf-8"))

    def test_reports_created_and_refreshed(self):
        flags = ("--html", self.html, "--json", self.data)
        self.cli(BASE, SWAP, *flags)
        self.assertEqual(self.result()["changed_pins"], 2)
        self.assertIn("BoardProof", self.html.read_text(encoding="utf-8"))
        self.cli(BASE, EXAMPLES / "broken", "--strict", *flags, status=1)
        self.assertEqual([i["kind"] for i in self.result()["issues"]], ["detach", "reroute"])
        self.assertEqual(set(self.html.parent.iterdir()), {self.html, self.data})

    def test_demo_is_relative_to_script_and_ordered(self):
        self.cli("--demo", "--html", self.html, "--json", self.data)
        self.assertTrue(self.html.is_file())
        results = self.result()
        self.assertEqual([r["verdict"] for r in results], ["review", "review", "renamed"])
        self.assertEqual([r["issues"][0]["kind"] for r in results[:2]], ["swap", "detach"])
        self.assertEqual(results[2]["info"], 9)
        self.cli("--demo", "--strict", status=1)

    def test_strict_keeps_unchanged_and_renamed(self):
        self.assertIn("无差异", self.cli(BASE, BASE, "--strict"))
        self.assertIn("仅改名", self.cli(BASE, EXAMPLES / "rename", "--strict"))
        self.assertIn("待核对", self.cli(BASE, SWAP, "--strict", status=1))
        self.assertEqual(list(self.work.iterdir()), [])

    def test_selectors_by_name_and_uuid(self):
        old = BASE / "base.eprj3"
        flags = ("--before-pcb", "Main", "--after-pcb", "ba01000000000002")
        self.cli(old, SWAP, *flags, "--json", self.data)
        self.assertEqual(self.result()["matched"], 11)
        for flag in ("--before-pcb", "--after-pcb"):
            self.cli(old, SWAP, flag, "unknown", status=2)

    def test_intent_separately_from_strict_review(self):
        template = EXAMPLES / "swap-intent.json"
        self.cli(BASE, SWAP, "--intent", template, "--json", self.data, status=1)
        intent = self.result()["intent"]
        self.assertFalse(intent["ok"])
        self.assertEqual(intent["matched"], 2)
        self.assertEqual([i["kind"] for i in intent["unexpected"]], ["device"])

        approved = json.loads(template.read_text(encoding="utf-8"))
        approved["changes"].append(dict(kind="device", ref="U2", pin="", before_ref="U2",
                                        after_ref="U2", before="TS-06A", after="TS-06B"))
        plan = self.work / "plan.json"
        plan.write_text(json.dumps(approved), encoding="utf-8")
        self.cli(BASE, SWAP, "--intent", plan, "--json", self.data)
        self.assertTrue(self.result()["intent"]["ok"])
        self.cli(BASE, SWAP, "--intent", plan, "--strict", status=1)
        self.cli(BASE, BASE, "--intent", template, status=1)

    def test_invalid_arguments_write_nothing(self):
        for args in [(), (BASE,), ("--demo", BASE, SWAP), ("--demo", "--after-pcb", "Main"),
                     ("--demo", "--intent", EXAMPLES / "swap-intent.json"),
                     (BASE, "missing.json"), (BASE, SWAP, "--intent", "missing.json")]:
            with self.subTest(args=args):
                self.cli(*args, "--json", self.data, status=2)
        self.assertFalse(self.data.exists())

    def test_refuse_overwriting_project_and_input_netlist(self):
        project = shutil.copytree(BASE, self.work / "old")
        netlist = self.work / "new.json"
        netlist.write_text('{"parts":[{"ref":"R1","pins":{"1":"VCC"}}]}', encoding="utf-8")
        for path in (project / "base.eprj3", project / "pcb" / "Main.epcb2", netlist):
            with self.subTest(path=path):
                original = path.read_bytes()
                self.cli(project, netlist, "--html", self.html, "--json", path, status=2)
                self.assertEqual(original, path.read_bytes())
                self.assertFalse(self.html.exists())

    def test_refuse_overwriting_intent_and_unrelated_file(self):
        plan = self.work / "plan.json"
        shutil.copyfile(EXAMPLES / "swap-intent.json", plan)
        other = self.work / "user.json"
        other.write_text('{"user":"data"}', encoding="utf-8")
        for path in (plan, other):
            original = path.read_bytes()
            self.cli(BASE, SWAP, "--intent", plan, "--json", path, status=2)
            self.assertEqual(path.read_bytes(), original)
        page = self.work / "index.html"
        manual = "<!doctype html><title>BoardProof 使用说明</title>"
        page.write_text(manual, encoding="utf-8")
        self.cli(BASE, SWAP, "--html", page, status=2)
        self.assertEqual(page.read_text(encoding="utf-8"), manual)

    def test_no_colliding_output_names(self):
        alias = self.data.parent / ".." / "build" / self.data.name
        for other in (alias, self.data / "nested.html", self.data.with_suffix(".JSON")):
            self.cli(BASE, SWAP, "--html", other, "--json", self.data, status=2)
        self.assertFalse(self.data.exists())

    def test_failed_second_write_keeps_previous_report(self):
        self.cli(BASE, SWAP, "--html", self.html)
        original = self.html.read_bytes()
        blocked = self.work / "file"
        blocked.write_text("occupied", encoding="utf-8")
        self.cli(BASE, BASE, "--html", self.html, "--json", blocked / "out.json", status=2)
        self.assertEqual(self.html.read_bytes(), original)
        self.assertEqual(list(self.html.parent.iterdir()), [self.html])

    def test_output_symlink_to_input(self):
        original = self.work / "net.json"
        content = '{"parts":[{"ref":"J2","pins":{"2":""}}]}'
        original.write_text(content, encoding="utf-8")
        alias = self.work / "alias.json"
        try:
            alias.symlink_to(original)
        except OSError as err:
            self.skipTest(f"本机不支持符号链接 {err}")
        self.cli(BASE, original, "--json", alias, status=2)
        self.assertEqual(original.read_text(encoding="utf-8"), content)
        self.assertTrue(alias.is_symlink())


if __name__ == "__main__":
    unittest.main()
