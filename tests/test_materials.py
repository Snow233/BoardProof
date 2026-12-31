"""Sourcing metadata is independent of display labels and pin assignments."""
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import boardproof
from src.bom import summarize
from src.intent import check_intent, evaluate_intent
from src.loader import load
from src.plan_csv import compile_plan
from src.review import board_digest, compare


def record(kind, identifier, **data):
    return json.dumps({"type": kind, "id": identifier}) + "||" + json.dumps(data) + "|"


def fixture(defaults, overrides=None, ref="U1", inline=None):
    return [
        record("DOCHEAD", "", docType="DEVICE", uuid="library"),
        record("META", "META", title="Sensor", attributes=defaults),
        record("DOCHEAD", "", docType="PCB", uuid="layout"),
        record("COMPONENT", "id1", attrs={"DeviceName": '{"name":"Sensor"}', "Designator": ref,
                                          "Value": "T", "Footprint": "DFN", **(inline or {})}),
        record("ATTR", "a", parentId="id1", key="Device", value="library"),
        record("PAD_NET", ["PAD_NET", "id1", "1"], padNet="GND"),
        *(record("ATTR", f"k{i}", parentId="id1", key=k, value=v)
          for i, (k, v) in enumerate((overrides or {}).items())),
    ]


class Materials(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def pcb(self, name, *args, **kwargs):
        path = self.root / (name + ".epcb2")
        path.write_text("\n".join(fixture(*args, **kwargs)) + "\n", encoding="utf-8")
        return load(path)

    def plan(self, rows):
        path = self.root / "plan.csv"
        path.write_text("kind,ref,pin,before,after\n" + rows, encoding="utf-8")
        return path

    def test_display_name_does_not_hide_sourcing_or_prevent_a_strict_failure(self):
        source = {"Manufacturer": "M", "Manufacturer Part": "OLD", "Supplier": "S",
                  "Supplier Part": "A001", "Add into BOM": "yes"}
        a = self.pcb("base", source)
        b = self.pcb("new", source, {"Manufacturer Part": "NEW"})
        self.assertEqual(a["parts"][0]["device"], b["parts"][0]["device"])
        self.assertNotEqual(board_digest(a), board_digest(b))
        result = compare(a, b)
        issue, = result["issues"]
        self.assertEqual((issue["kind"], issue["before"], issue["after"]), ("manufacturer_part", "OLD", "NEW"))
        self.assertEqual(issue["before_source"], {"file": "base.epcb2", "lines": [2, 5]})
        self.assertEqual(issue["after_source"], {"file": "new.epcb2", "lines": [7]})
        self.assertEqual((result["lost"], result["gained"], result["changed_pins"]), (0, 0, 0))
        args = boardproof._arguments([str(self.root/"base.epcb2"), str(self.root/"new.epcb2"), "--strict"])[1]
        self.assertEqual(boardproof.exit_status(args, boardproof._cases(args)[0]["result"]), 1)
        self.assertFalse(check_intent(result, dict(version=1, changes=[], lost=0, gained=0))["ok"])
        bom = summarize(a, b)
        self.assertEqual(bom["changes"][0]["changed"], ["manufacturer_part"])
        self.assertEqual({i["key"]["manufacturer_part"]: i["delta"] for i in bom["group_deltas"]},
                         {"OLD": -1, "NEW": 1})
        self.assertEqual(compare(dict(a, format="json"), b, sync=True)["issues"], [])

    def test_instance_overrides_and_explicit_clears_mask_library_defaults(self):
        a = self.pcb("before", {"Supplier Part": "001", "Add into BOM": "yes"})
        b = self.pcb("after", {"Supplier Part": "001", "Add into BOM": "yes"},
                     {"Supplier Part": ""}, inline={"Add into BOM": False})
        rows = {r["kind"]: r for r in compare(a, b)["issues"]}
        self.assertEqual(set(rows), {"supplier_part", "add_into_bom"})
        self.assertEqual(rows["supplier_part"]["after"], "")
        self.assertEqual(rows["supplier_part"]["after_source"]["lines"], [7])
        self.assertEqual(rows["add_into_bom"]["after"], "false")
        self.assertEqual(rows["add_into_bom"]["after_source"]["lines"], [4])
        self.assertNotIn("supplier_part", b["parts"][0])
        other = self.pcb("masked", {"Supplier Part": "002"}, {"Supplier Part": ""},
                         inline={"Add into BOM": False})
        self.assertEqual(compare(b, other)["issues"], [])
        self.assertEqual(len(summarize(a, b)["changes"]), 1)
        with self.assertRaisesRegex(ValueError, "冲突"):
            self.pcb("bad", {}, {"Supplier Part": "new"}, inline={"Supplier Part": "old"})

    def test_approvals_match_exact_values_follow_uid_and_show_missed_fields(self):
        a = self.pcb("before", {"Manufacturer Part": "01"})
        b = self.pcb("after", {"Manufacturer Part": "02", "Supplier Part": "EX-9"}, ref="U7")
        path = self.plan("manufacturer_part,U1,,01,02\nsupplier_part,U1,,,EX-9\n")
        result = compare(a, b)
        evaluate_intent(a, b, result, path)
        self.assertTrue(result["intent"]["ok"])
        self.assertEqual([i["plan_source"]["lines"] for i in result["issues"] if i.get("approval")],
                         [[2], [3]])
        missed = compare(a, a)
        evaluate_intent(a, a, missed, path)
        row = next(i for i in missed["intent"]["missing"] if i["kind"]=="supplier_part")
        self.assertEqual(row["observed"]["after"], {"state": "field", "ref": "U1", "value": ""})
        self.assertNotIn("after_source", row)
        clear = self.plan("manufacturer_part,U1,,01,\n")
        self.assertTrue(check_intent(compare(a, self.pcb("empty", {})), compile_plan(a, clear))["ok"])
        with self.assertRaisesRegex(ValueError, "旧板实际"):
            compile_plan(a, self.plan("manufacturer_part,U1,,1,02\n"))

    def test_normalized_and_native_inputs_and_conflicting_subparts(self):
        file = self.root / "design.json"
        props = {"Designator": "U1", "DeviceName": "Sensor", "Manufacturer": "Example",
                 "Supplier Part": "00021", "Supplier": "Distributor", "Add into BOM": True}
        parts = {"a": dict(props=props, pinInfoMap={"1": {"net": "T"}}),
                 "b": dict(props=dict(props, **{"Manufacturer Part": "A-1"}), pinInfoMap={"2":{"net":"X"}})}
        file.write_text(json.dumps({"components":parts}), encoding="utf-8")
        before = load(file)
        merged, = before["parts"]
        self.assertEqual((merged["supplier_part"],merged["manufacturer_part"],merged["add_into_bom"]),
                         ("00021","A-1","true"))
        file.write_text(json.dumps(before), encoding="utf-8")
        self.assertEqual(load(file)["parts"], before["parts"])
        parts["a"]["props"]["Manufacturer Part"] = "A-2"
        file.write_text(json.dumps({"components":parts}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "子件.*冲突"):
            load(file)
        merged["manufacturer_part"] = False
        file.write_text(json.dumps(before), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "manufacturer_part"):
            load(file)

    def test_swapped_orders_cannot_cancel_individual_changes(self):
        base = {"parts":[dict(ref="U1",uid="a",pins={"1":"GND"},supplier_part="A"),
                         dict(ref="U2",uid="b",pins={"1":"GND"},supplier_part="B")]}
        other = {"parts":[dict(base["parts"][0],supplier_part="B"),dict(base["parts"][1],supplier_part="A")]}
        bom = summarize(base, other)
        self.assertEqual(bom["group_deltas"], [])
        self.assertEqual([(i["before_ref"], i["after"]["supplier_part"]) for i in bom["changes"]],
                         [("U1","B"),("U2","A")])

    def test_orders_appear_in_all_reports_with_real_source_rows(self):
        self.pcb("a", {"Manufacturer Part":"A-1", "Supplier Part":"001"})
        self.pcb("b", {"Manufacturer Part":"A-2", "Supplier Part":"002"})
        self.plan("manufacturer_part,U1,,A-1,A-2\n")
        args = [sys.executable, "-B", "-X", "utf8", boardproof.__file__, "a.epcb2", "b.epcb2",
                "--bom","--details","--intent","plan.csv","--json","r.json","--markdown","r.md",
                "--html","r.html","--sarif","r.sarif"]
        proc = subprocess.run(args, cwd=self.root, capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(proc.returncode,1,proc.stderr)
        def read(ext):
            return (self.root / ("r."+ext)).read_text(encoding="utf-8")
        result = json.loads(read("json"))
        self.assertEqual(result["intent"]["matched"],1)
        self.assertEqual([i["kind"] for i in result["intent"]["unexpected"]],["supplier_part"])
        self.assertEqual(len(result["bom"]["changes"]), 1)
        self.assertEqual(len(result["bom"]["group_deltas"]), 2)
        for text in (proc.stdout, read("md")):
            for token in ("厂家料号变化","供应商料号变化","001","002","a.epcb2#2,5","b.epcb2#2,5","plan.csv#2"):
                self.assertIn(token,text)
        self.assertIn("供应商料号 002",proc.stdout)
        self.assertEqual(json.loads(re.search(r'id="cases">(.*?)</script>',read("html"),re.S)[1])[0]["result"], result)
        match, unexpected = json.loads(read("sarif"))["runs"][0]["results"]
        self.assertEqual((match["level"],unexpected["level"]),("note","error"))
        self.assertEqual(unexpected["ruleId"], "boardproof/supplier_part")
        self.assertEqual(unexpected["locations"][0]["properties"]["lines"], [2,5])
