"""Mechanical review is opt-in, independent of the approved electrical changes."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

import boardproof
from src.intent import check_intent, evaluate_intent
from src.loader import load
from src.review import board_digest, compare


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class Placement(unittest.TestCase):
    def setUp(self):
        self.original = load(EXAMPLES / "base")
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.work = Path(self.folder.name)

    def change(self, **fields):
        lines = (EXAMPLES / "base/pcb/Main.epcb2").read_text(encoding="utf-8").splitlines()
        header, raw = lines[16].split("||")
        data = json.loads(raw[:-1])
        data.update(fields)
        lines[16] = header + "||" + json.dumps(data) + "|"
        new = self.work / "new.epcb2"
        new.write_text("\n".join(["", *lines]), encoding="utf-8")
        return load(new)

    def test_opt_in_and_subset(self):
        right = load(EXAMPLES / "shift")
        report = compare(self.original, right)
        self.assertEqual(report["verdict"], "unchanged")
        self.assertNotIn("placement", report)
        partial = compare(self.original, right, placement=["J2"])
        self.assertTrue(partial["placement"]["ok"])
        self.assertEqual(partial["issues"], [])
        reverse = compare(right, self.original, placement=["J2", "J1"])
        self.assertEqual(reverse["placement"], dict(ok=False, checked=["J1","J2"], unchanged=["J2"]))
        item, = reverse["issues"]
        self.assertEqual(item["placement"]["dx_mm"], -2.54)
        self.assertEqual(item["placement"]["distance_mm"], 2.54)
        self.assertEqual(item["placement"]["before"]["layer_id"], 2)

    def test_diagonal_motion_and_source(self):
        right = self.change(x=40, y=460)
        issue, = compare(self.original, right, placement=["J1"])["issues"]
        move = issue["placement"]
        self.assertEqual(move["flags"], ["moved"])
        self.assertEqual([move[k] for k in ("dx_mm", "dy_mm", "distance_mm")], [-1.524, 2.032, 2.54])
        self.assertEqual(issue["before_source"], {"file":"Main.epcb2","lines":[17]})
        self.assertEqual(issue["after_source"], {"file":"new.epcb2","lines":[18]})

    def test_turns_and_numeric_noise(self):
        for a, b in [(-45,315), (0,-360), (0,360-1e-8), (720,0)]:
            with self.subTest(a=a,b=b):
                report = compare(self.change(angle=a), self.change(angle=b,x=100+1e-8), placement=["J1"])
                self.assertTrue(report["placement"]["ok"])
                self.assertFalse(report["issues"])
        for fields, flag in [({"angle":.01}, "rotated"), ({"layerId":2}, "flipped"), ({"y":380.01},"moved")]:
            with self.subTest(flag=flag):
                issue, = compare(self.original,self.change(**fields),placement=["J1"])["issues"]
                self.assertEqual(issue["placement"]["flags"], [flag])

    def test_position_cannot_be_approved_by_an_electrical_plan(self):
        right = self.change(angle=90, layerId=2)
        self.assertEqual(board_digest(self.original), board_digest(right))
        plan = dict(version=1, changes=[], lost=0, gained=0, before_sha256=board_digest(self.original),
                    after_sha256=board_digest(right))
        report = compare(self.original, right, placement=["J1"])
        self.assertTrue(check_intent(compare(self.original,right), plan)["ok"])
        review = check_intent(report, plan)
        self.assertFalse(review["ok"])
        self.assertEqual(review["mismatches"], {})
        self.assertEqual(review["unexpected"][0]["kind"], "placement")
        with self.assertRaisesRegex(ValueError, "不能在改版清单"):
            check_intent(report, plan | {"changes":review["unexpected"]})

    def test_matching_csv_cannot_mask_guard(self):
        after = load(EXAMPLES / "swap")
        after["orientation"]["J1"]["layer_id"] = 2
        report = compare(self.original, after, placement=["J1"])
        evaluate_intent(self.original, after, report, EXAMPLES / "swap-plan.csv")
        self.assertEqual(report["intent"]["matched"], 2)
        self.assertEqual([x["kind"] for x in report["intent"]["unexpected"]], ["placement","device"])
        self.assertEqual(next(i["approval"] for i in report["issues"] if i["kind"]=="placement"), "unexpected")

    def test_uid_survives_renumbering_and_ref_reuse(self):
        after = self.change(angle=90)
        one, two = [next(p for p in after["parts"] if p["ref"]==r) for r in ("J1","J2")]
        one["ref"], two["ref"] = "J2", "J1"
        for mapping in (after["orientation"], after["trace"]["fields"], after["trace"]["lines"]):
            mapping["J1"],mapping["J2"] = mapping["J2"],mapping["J1"]
        report = compare(self.original, after, placement=["J1", "J2"])
        self.assertEqual(report["placement"]["unchanged"], ["J2"])
        issue, = [i for i in report["issues"] if i["kind"]=="placement"]
        self.assertEqual([issue["before_ref"],issue["after_ref"],issue["ref"]],["J1","J2","J2"])
        self.assertEqual(issue["after_source"]["lines"], [18])
        self.assertEqual(issue["placement"]["flags"],["rotated"])

    def test_missing_or_rebuilt_parts_have_no_distance(self):
        for operation in ("identity", "removed"):
            after = deepcopy(self.original)
            part = next(p for p in after["parts"] if p["ref"]=="J1")
            if operation == "identity":
                part["uid"] = "new-id"
            else:
                after["parts"].remove(part)
            report = compare(self.original, after, placement=["J1"])
            item, = [i for i in report["issues"] if i["kind"]=="placement"]
            self.assertEqual(item["placement"]["flags"], [operation])
            self.assertNotIn("distance_mm",item["placement"])
            self.assertEqual("after_source" in item, operation=="identity")
            plan = dict(version=1, changes=[], lost=report["lost"], gained=report["gained"])
            self.assertIn("placement", [r["kind"] for r in check_intent(report,plan)["unexpected"]])

    def test_absent_or_malformed_optional_fields_do_not_default_to_zero(self):
        for fields in [{"x":None},{"layerId":0},{"layerId":True},{"angle":None},
                       {"angle":"90"},{"angle":False},{"angle":float("inf")}]:
            with self.subTest(**fields):
                right = self.change(**fields)
                self.assertEqual(compare(self.original, right)["issues"], [])
                self.assertTrue(compare(self.original, right, placement=["J2"])["placement"]["ok"])
                with self.assertRaisesRegex(ValueError,"第 18 行"):
                    compare(self.original, right, placement=["J1"])

    def test_reject_netlist_invalid_refs_and_incompatible_modes(self):
        with self.assertRaisesRegex(ValueError,"网表"):
            compare(self.original, load(EXAMPLES / "spare.json"), placement=["J1"])
        with self.assertRaisesRegex(ValueError,"只支持"):
            compare(load(EXAMPLES / "schematic.net"), self.original, sync=True, placement=["J1"])
        for refs in ("J1", ["X1"], ["J1","J1"], [" J1"], [""]):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                compare(self.original,self.original,placement=refs)
        dest = self.work / "out.html"
        for args in (["--demo"], ["--sync","x","y"], ["--lint","x"], ["--list-pcbs","x"],
                     [str(EXAMPLES/"base"), str(EXAMPLES/"spare.json")]):
            with self.subTest(args=args), redirect_stderr(StringIO()) as out, self.assertRaises(SystemExit) as err:
                boardproof.main([*args,"--placement","J1","--html",str(dest)])
            self.assertEqual(err.exception.code, 2, out.getvalue())
            self.assertFalse(dest.exists())

    def test_exit_one_is_independent_of_strict_and_report_can_be_refreshed(self):
        path = self.work / "out.json"
        for target, ref, expected in (("shift","J1",1),("base","J1",0),("swap","J2",0)):
            with self.subTest(target=target), redirect_stdout(StringIO()):
                status = boardproof.main([str(EXAMPLES / "base"), str(EXAMPLES / target),
                                          "--placement",ref,"--json",str(path)])
                self.assertEqual(status, expected)
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["placement"]["ok"], not expected)
