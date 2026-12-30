"""Tests for the independent five-column approval sheet."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.loader import load
from src.plan_csv import compile_plan


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class PlanCsv(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load(EXAMPLES / "base")

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "plan.csv"

    def write(self, text, encoding="utf-8"):
        with self.path.open("w", encoding=encoding, newline="") as stream:
            stream.write(text)

    def test_swap_matches_json_without_digests(self):
        plan = compile_plan(self.base, EXAMPLES / "swap-plan.csv")
        expected = json.loads((EXAMPLES / "swap-intent.json").read_text())
        expected.pop("before_sha256")
        expected.pop("after_sha256")
        self.assertEqual(plan, expected)

    def test_attributes_and_detach(self):
        self.write(
            "kind,ref,pin,before,after\n"
            "device,U2,,TS-06A,TS-06B\n"
            "footprint,C1,,C0603,C0805\n"
            "net,C1,1,+3V3,\n"
        )
        plan = compile_plan(self.base, self.path)
        self.assertEqual(plan["lost"], 9)
        self.assertEqual(plan["gained"], 0)
        self.assertEqual(
            [(x["kind"], x["ref"], x["pin"], x["before"], x["after"]) for x in plan["changes"]],
            [("detach", "C1", "1", "+3V3", ""),
             ("footprint", "C1", "", "C0603", "C0805"),
             ("device", "U2", "", "TS-06A", "TS-06B")],
        )

    def test_csv_bom_crlf_and_quoted_commas(self):
        self.write(
            "\ufeffkind,ref,pin,before,after\r\n"
            'value,R1,,"4.7k","10k, precision"\r\n',
        )
        plan = compile_plan(self.base, self.path)
        self.assertEqual(plan["changes"][0]["after"], "10k, precision")

    def test_old_board_is_not_mutated(self):
        original = json.dumps(self.base, sort_keys=True)
        self.write("kind,ref,pin,before,after\nnet,U2,1,SDA,SCL\n")
        compile_plan(self.base, self.path)
        self.assertEqual(json.dumps(self.base, sort_keys=True), original)

    def test_line_numbers_and_rejected_forms(self):
        cases = {
            "kind,ref,pin,before,after\nnet,U2,9,SDA,SCL\n": "第 2 行",
            "kind,ref,pin,before,after\nvalue,U2,1,TS-06A,TS-06B\n": "第 2 行",
            "kind,ref,pin,before,after\nwat,U2,,x,y\n": "第 2 行",
            "kind,ref,pin,before,after\nnet,U2,1,WRONG,SCL\n": "第 2 行",
            "kind,ref,pin,before,after\nnet,U2,1,SDA,SDA\n": "第 2 行",
            "kind,ref,pin,before,after\nnet,U2,1,SDA,SCL\nnet,U2,1,SDA,GND\n": "第 3 行",
            "kind,ref,pin,before,after,extra\n": "第 1 行",
            "kind,ref,pin,before,after\nnet,U2,1,\"SDA\nSCL\",GND\n": "第 2 行",
        }
        for text, marker in cases.items():
            with self.subTest(text=text):
                self.write(text)
                with self.assertRaisesRegex(ValueError, marker):
                    compile_plan(self.base, self.path)

    def test_missing_header_and_empty_plan(self):
        for text in ("", "kind,ref,pin,before,after\n"):
            with self.subTest(text=text):
                self.write(text)
                with self.assertRaises(ValueError):
                    compile_plan(self.base, self.path)

    def test_attribute_after_empty_is_allowed_and_unknown_ref_rejected(self):
        self.write(
            "kind,ref,pin,before,after\n"
            "value,R1,,4.7k,\n"
        )
        plan = compile_plan(self.base, self.path)
        self.assertEqual(plan["changes"][0]["after"], "")
        self.write(
            "kind,ref,pin,before,after\n"
            "device,U9,,A,B\n"
        )
        with self.assertRaisesRegex(ValueError, "U9"):
            compile_plan(self.base, self.path)

    def test_rename_ambiguity_requires_json(self):
        before = {"name": "Main", "format": "json", "parts": [
            {"ref": "J", "uid": "j", "device": "", "value": "", "footprint": "",
             "pins": {"1": "A", "2": "A"}},
            {"ref": "K", "uid": "k", "device": "", "value": "", "footprint": "",
             "pins": {"1": "B", "2": "B"}},
        ]}
        self.write(
            "kind,ref,pin,before,after\n"
            "net,J,1,A,X\n"
            "net,J,2,A,X\n"
        )
        with self.assertRaisesRegex(ValueError, "JSON"):
            compile_plan(before, self.path)

    def test_failure_does_not_change_board(self):
        original = json.dumps(self.base, sort_keys=True)
        self.write("kind,ref,pin,before,after\nnet,U2,1,WRONG,SCL\n")
        with self.assertRaises(ValueError):
            compile_plan(self.base, self.path)
        self.assertEqual(json.dumps(self.base, sort_keys=True), original)
