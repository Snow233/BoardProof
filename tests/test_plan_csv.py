"""Tests for the independent five-column approval sheet."""
import json
from pathlib import Path
from copy import deepcopy
from tempfile import TemporaryDirectory
import unittest

from src.loader import load
from src.plan_csv import compile_plan
from src.intent import evaluate_intent
from src.review import compare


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

    def evaluate(self, after, lines="value,R1,,4.7k,10k\n"):
        self.write("kind,ref,pin,before,after\n" + lines)
        result = compare(self.base, after)
        evaluate_intent(self.base, after, result, self.path)
        return result

    def test_relabel_and_exchange_designators_follow_only_the_proposed_part(self):
        for destination in ("R11", "R2"):
            board = deepcopy(self.base)
            parts = {p["ref"]: p for p in board["parts"]}
            if destination == "R2":
                parts["R2"]["ref"] = "R1"
            parts["R1"].update(ref=destination, value="10k")
            result = self.evaluate(board)
            self.assertTrue(result["intent"]["ok"])
            issue, = (i for i in result["issues"] if i["kind"] == "value")
            self.assertEqual((issue["before_ref"], issue["after_ref"]), ("R1", destination))
            self.assertEqual(issue["approval"], "matched")
            self.assertEqual(issue["plan_source"], {"file": "plan.csv", "lines": [2]})
            parts["R1"]["value"] = "15k"
            result = self.evaluate(board)
            missed, = result["intent"]["missing"]
            self.assertEqual((missed["ref"], missed["after"]), (destination, "10k"))
            self.assertEqual(result["intent"]["unexpected"][0]["after"], "15k")
            self.assertEqual(result["intent"]["matched"], 0)
            self.assertNotIn("plan_source", result["issues"][0])

    def test_changed_or_missing_uid_cannot_inherit_approval_at_same_ref(self):
        for uid in ("replacement", ""):
            board = deepcopy(self.base)
            next(p for p in board["parts"] if p["ref"] == "R1").update(uid=uid, value="10k")
            result = self.evaluate(board)
            self.assertFalse(result["intent"]["ok"])
            self.assertEqual(result["intent"]["matched"], 0)
            self.assertTrue(result["intent"]["missing"][0]["identity_changed"])
            self.assertIn("value", {row["kind"] for row in result["intent"]["unexpected"]})

    def test_removed_part_and_survivor_at_same_destination_stay_distinct(self):
        board = deepcopy(self.base)
        board["parts"] = [p for p in board["parts"] if p["ref"] != "R1"]
        p = next(p for p in board["parts"] if p["ref"] == "R2")
        old = p["value"]
        p.update(ref="R1", value="10k")
        result = self.evaluate(board, "value,R1,,4.7k,10k\n" + f"value,R2,,{old},10k\n")
        self.assertFalse(result["intent"]["ok"])
        self.assertEqual(result["intent"]["matched"], 1)
        missed, = result["intent"]["missing"]
        self.assertEqual((missed["before_ref"], missed["plan_source"]["lines"]), ("R1", [2]))
        matched, = (i for i in result["issues"] if i.get("approval") == "matched")
        self.assertEqual((matched["before_ref"], matched["plan_source"]["lines"]), ("R2", [3]))

    def test_renamed_swap_preserves_approved_pin_pair_and_physical_row_numbers(self):
        board = deepcopy(self.base)
        part = next(p for p in board["parts"] if p["ref"] == "U2")
        part.update(ref="U99")
        part["pins"].update({"1": "SCL", "2": "SDA"})
        result = self.evaluate(board, "net,U2,2,SCL,SDA\nnet,U2,1,SDA,SCL\n")
        self.assertTrue(result["intent"]["ok"])
        self.assertEqual([(i["ref"], i["pin"], i["mate"], i["plan_source"]["lines"][0])
                          for i in result["issues"] if i["kind"] == "swap"],
                         [("U99", "1", "2", 3), ("U99", "2", "1", 2)])

    def test_missed_connection_distinguishes_unassigned_pin_absent_pin_and_removed_part(self):
        for state in ("pin", "pin_missing", "part_missing"):
            board = deepcopy(self.base)
            part = next(p for p in board["parts"] if p["ref"] == "U2")
            if state == "pin":
                part["pins"]["1"] = ""
            elif state == "pin_missing":
                del part["pins"]["1"]
            else:
                board["parts"].remove(part)
            row, = self.evaluate(board, "net,U2,1,SDA,SCL\n")["intent"]["missing"]
            observed = row["observed"]["after"]
            self.assertEqual(observed["state"], state)
            self.assertEqual(observed["value"], "" if state == "pin" else None)
            self.assertEqual("after_source" in row, state == "pin")
