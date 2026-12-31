"""Public two-layout ZIP, selector semantics and workbench index discovery."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import boardproof
from examples import generate
from src.loader import list_pcbs, load
from tools import workbench


class Multiboard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "two-boards.zip"
        self.path.write_bytes(generate.multiboard())

    def index(self, pcbs):
        path = self.root / "sample.eprj3"
        path.write_text(json.dumps({"profile": {"pcbs": pcbs}}), encoding="utf-8")
        return path

    def test_generated_example_repeatable_and_needs_a_choice(self):
        self.assertEqual(self.path.read_bytes(), generate.multiboard())
        with self.assertRaisesRegex(ValueError, "可选 原型板、试制板"):
            load(self.path)
        boards = list_pcbs(self.path)
        self.assertEqual([b["title"] for b in boards], ["原型板", "试制板"])
        for entry in boards:
            self.assertEqual(entry["selector"], entry["uuid"])
            self.assertEqual(load(self.path, entry["title"]), load(self.path, entry["selector"]))
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_both_directions_keep_titles_traces_and_correct_peers(self):
        for reverse in (False, True):
            rows = list_pcbs(self.path)
            left, right = reversed(rows) if reverse else rows
            args = boardproof._arguments([str(self.path)] * 2 + [
                "--before-pcb", left["selector"], "--after-pcb", right["selector"], "--watch", "J1"])[1]
            case, = boardproof._cases(args)
            self.assertIn(f"[{left['title']}] → two-boards.zip [{right['title']}]", case["title"])
            pin = next(i for i in case["result"]["issues"] if i["ref"] == "U2" and i["pin"] == "1")
            self.assertEqual(pin["before_source"], {"file": left["title"] + ".epcb2", "lines": [33]})
            self.assertEqual(pin["after_source"], {"file": right["title"] + ".epcb2", "lines": [33]})
            self.assertEqual((pin["before"], pin["after"]), ("SCL", "SDA") if reverse else ("SDA", "SCL"))
            peer = next(r for r in case["result"]["watch"]["rows"] if r["pin"] == "3")
            self.assertEqual(peer["removed"], ["U2.2" if reverse else "U2.1"])
            self.assertEqual(peer["added"], ["U2.1" if reverse else "U2.2"])

    def test_workbench_uses_same_index_and_cleans_temporary_copy(self):
        data = self.path.read_bytes()
        with patch("tempfile.tempdir", str(self.root)):
            result = workbench.board_options(io.BytesIO(data), len(data))
            self.assertEqual(result, {"boards": list_pcbs(self.path)})
            for raw, length in [(data, 0), (data, len(data)+1), (data, workbench.LIMIT+1), (b"bad", 3)]:
                with self.subTest(length=length), self.assertRaises(ValueError):
                    workbench.board_options(io.BytesIO(raw), length)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_index_only_does_not_treat_missing_board_as_verified(self):
        index = self.index({"x": {"title": "主板"}})
        self.assertEqual(list_pcbs(index), [{"uuid": "x", "title": "主板", "selector": "x"}])
        self.assertEqual(list_pcbs(self.root), list_pcbs(index))
        with zipfile.ZipFile(self.path, "w") as dest:
            dest.write(index, "a.eprj3")
        self.assertEqual(list_pcbs(index), list_pcbs(self.path))
        with self.assertRaisesRegex(ValueError, "缺少"):
            load(self.path, "x")

    def test_ambiguous_uuid_and_title_cannot_select_the_wrong_board(self):
        # x can be a UUID on board A and a title on B.
        index = self.index({"x": {"title": "A"}, "B": {"title": "x"}})
        self.assertEqual([b["selector"] for b in list_pcbs(index)], ["A", "B"])
        with self.assertRaisesRegex(ValueError, "唯一 PCB"):
            load(index, "x")
        index = self.index({"A": {"title": "B"}, "B": {"title": "A"}})
        self.assertEqual([b["selector"] for b in list_pcbs(index)], [None, None])

    def test_invalid_indexes_fail_consistently(self):
        for bad in ({}, {"id": {"title": "../name"}}, {"id": {"title": "x\nz"}},
                    {"bad ": {"title": "main"}}, {"x": {"title": "A", "uuid": "y"}},
                    {"1": {"title": "A"}, "2": {"title": "A"}}):
            index = self.index(bad)
            for action in (load, list_pcbs):
                with self.subTest(index=bad, action=action), self.assertRaises(ValueError):
                    action(index)

    def test_list_command_has_no_side_effects_or_combined_review_flags(self):
        with redirect_stdout(io.StringIO()) as message:
            self.assertEqual(boardproof.main(["--list-pcbs", str(self.path)]), 0)
        self.assertIn("未读取焊盘", message.getvalue())
        self.assertIn("试制板 · UUID ba01000000000003", message.getvalue())
        for extra in (["--lint"], ["--strict"], ["--after-pcb", ""], ["--eda", "untrusted"],
                      ["--html", str(self.root / "bad.html")], [str(self.path)]):
            with self.subTest(extra=extra), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
                boardproof.main(["--list-pcbs", str(self.path), *extra])
            self.assertEqual(err.exception.code, 2)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_example_generator_refuses_foreign_destination(self):
        self.path.write_bytes(b"leave this file intact")
        with patch("sys.argv", ["generate.py", "--multiboard", str(self.path)]), \
                redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
            generate.main()
        self.assertEqual(err.exception.code, 2)
        self.assertEqual(self.path.read_bytes(), b"leave this file intact")


if __name__ == "__main__":
    unittest.main()
