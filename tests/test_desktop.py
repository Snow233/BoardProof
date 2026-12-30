"""Desktop bridge contract tests. No EDA install, network or live editor required."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import boardproof
from src.desktop import _run, check_project, select_documents
from src.loader import load


EX = Path(__file__).resolve().parents[1] / "examples"


class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "project"
        shutil.copytree(EX / "base", self.project)
        self.index = self.project / "base.eprj3"
        self.data = json.loads(self.index.read_text(encoding="utf-8"))
        self.profile = self.data["profile"]
        self.group = next(iter(self.profile["boards"]))
        self.profile["schematics"]["s1"] = dict(name="Logic", uuid="s1", board=self.group)
        self.profile["schematics"]["s2"] = dict(name="Other", uuid="s2", board="Elsewhere")
        self.profile["sheets"]["p1"] = dict(schematic_uuid="s1", title="P1")
        self.sheet = self.project / "sch/Logic/P1.esch2"
        self.sheet.parent.mkdir(parents=True)
        self.sheet.write_bytes(b"test page")
        (self.project / "notes.md").write_text("do not copy", encoding="utf-8")
        self.save()
        self.executable = Path(sys.executable)
        self.closed = []
        self.got_args = []
        self.destination = self.root / "r.json"
        self.fail = None

    def save(self):
        self.index.write_text(json.dumps(self.data), encoding="utf-8")

    def editor(self, executable, operation, *args):
        self.assertEqual(executable, self.executable.resolve())
        if operation == "open":
            index = Path(args[1])
            self.assertEqual(args[2:], ("--mode", "offline", "--headless"))
            self.assertNotEqual(index.parent, self.project)
            self.assertFalse((index.parent / "notes.md").exists())
            self.assertEqual((index.parent / "sch/Logic/P1.esch2").read_bytes(), b"test page")
            self.snapshot = index
            return {"ok": True, "value": {
                "path": str(index if self.fail != "foreign" else self.index),
                "sessionId": "tmp", "headless": self.fail != "mode", "mode": "OFFLINE"}}
        if operation == "session":
            self.closed.append(args)
            return {"ok": True}
        self.assertEqual(args[:3], ("--session", "tmp", "--code-file"))
        self.got_args.append(json.loads(args[-1]))
        if args[3].name == "editor_pins.js":
            board = load(self.snapshot)
            parts = [dict(ref=p["ref"], pads=list(p["pins"].items())) for p in board["parts"]]
            if self.fail == "pads":
                parts.pop()
            return {"ok": True, "value": dict(pcb="Main", parts=parts)}
        self.assertEqual(args[3].name, "editor_schematic.js")
        if self.fail == "invoke":
            raise ValueError("导出失败")
        if self.fail == "source":
            self.sheet.write_bytes(b"independent edit")
        if self.fail == "empty":
            return {"ok": True, "value": "{}"}
        data = json.loads((EX / "schematic.net").read_text(encoding="utf-8"))
        if self.fail == "mismatch":
            data["components"]["sch-j1"]["pinInfoMap"]["5"]["net"] = "GND"
        return {"ok": True, "value": json.dumps(data)}

    def cli(self, *args):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            try:
                code = boardproof.main(list(map(str, args)))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue() + err.getvalue()

    def test_live_cli_contract_on_clean_and_different_boards(self):
        for mode in (None, "mismatch"):
            self.fail = mode
            args = ("--sync", self.project if not mode else self.index, "--eda", self.executable,
                    "--after-pcb", "Main", "--schematic", "Logic", "--json", self.destination,
                    "--watch", "J1", "--impact", "--html", self.root / "r.html", "--markdown", self.root / "r.md")
            with patch("src.desktop._run", side_effect=self.editor):
                code, text = self.cli(*args)
            self.assertEqual(code, int(bool(mode)), text)
            self.assertIn("PCB 焊盘与文件一致 37 脚", text)
            self.assertFalse(self.snapshot.exists())
            self.assertEqual(self.got_args[-1], dict(expectedUuid="s1", schematic="s1", expectedPages=["p1"]))
            self.assertEqual(self.got_args[-2]["pcb"], next(iter(self.profile["pcbs"])))
            self.assertEqual(self.closed[-1], ("close", "--session", "tmp"))
            raw = self.destination.read_text(encoding="utf-8")
            self.assertNotIn(str(self.root), raw)
            sync = json.loads(raw)["sync"]
            self.assertEqual(sync["different"], int(bool(mode)))
            self.assertEqual(sync["editor"], dict(pcb="Main", schematic="Logic", pages=1,
                                                   verified_pins=37, verified_files=3))
            self.assertIn("桌面交叉核对", (self.root / "r.md").read_text(encoding="utf-8"))

    def test_failures_do_not_replace_reports_or_touch_foreign_sessions(self):
        for why in ("mode", "invoke", "pads", "empty", "source", "foreign"):
            self.fail = why
            self.closed.clear()
            with self.subTest(why=why), patch("src.desktop._run", side_effect=self.editor):
                code, text = self.cli("--sync", self.project, "--eda", self.executable, "--json", self.destination)
                self.assertEqual(code, 2, text)
                self.assertEqual(self.closed, [] if why == "foreign" else [("close", "--session", "tmp")])
                self.assertFalse(self.destination.exists())
                self.assertFalse(self.snapshot.exists())
            self.sheet.write_bytes(b"test page")

    def test_pairing_uses_common_group_and_never_picks_first_of_many(self):
        self.assertEqual(select_documents(self.index)["schematic"], "Logic")
        with self.assertRaisesRegex(ValueError, "同板组"):
            select_documents(self.index, schematic="Other")
        self.profile["schematics"]["s2"]["board"] = self.group
        self.save()
        with self.assertRaisesRegex(ValueError, "Logic、Other"):
            select_documents(self.index)
        self.assertEqual(select_documents(self.index, schematic="s1")["pages"], {"p1": "P1"})
        self.profile["sheets"]["p1"]["title"] = "../file"
        self.save()
        with self.assertRaisesRegex(ValueError, "非法路径"):
            select_documents(self.index, schematic="s1")

    def test_reject_missing_sheets_bad_options_and_source_outputs_before_launch(self):
        args = ("--sync", self.index, "--eda", self.executable)
        self.sheet.unlink()
        with patch("src.desktop._run") as run:
            for call in (args, (*args, "--json", self.project / "out.json"), (*args, "--schematic", "Other"),
                         (*args, self.index), (self.index, "--eda", self.executable),
                         ("--schematic", "Logic", self.index, self.index)):
                self.assertEqual(self.cli(*call)[0], 2)
            run.assert_not_called()
        self.assertFalse((self.project / "out.json").exists())

    def test_refuses_project_links(self):
        self.sheet.unlink()
        try:
            self.sheet.symlink_to(self.index)
        except OSError:
            self.skipTest("不支持符号链接")
        with patch("src.desktop._run") as run:
            with self.assertRaisesRegex(ValueError, "符号链接"):
                check_project(self.project, self.executable)
            run.assert_not_called()

    def test_timeout_and_bad_cli_envelopes_are_input_failures(self):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("invoke", 120)):
            with self.assertRaisesRegex(ValueError, "超时"):
                _run(self.executable, "invoke")
        for stdout in ("not-json", "[]", '{"ok":false}', '{"ok":false,"ok":true}'):
            proc = subprocess.CompletedProcess([], 0, stdout, "")
            with patch("subprocess.run", return_value=proc), self.assertRaises(ValueError):
                _run(self.executable, "open")
