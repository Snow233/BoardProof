import unittest

from pathlib import Path

from src.impact import summarize_impact
from src.loader import load


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def part(ref, pins, uid=""):
    return {"ref": ref, "uid": uid, "pins": dict(pins), "device": "",
            "value": "", "footprint": "", "x": None, "y": None}


def board(*parts):
    return {"name": "test", "format": "json", "parts": list(parts)}


class ImpactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load(EXAMPLES / "base")

    def test_unchanged_is_empty(self):
        result = summarize_impact(self.base, self.base)
        self.assertEqual(result["changed"], 0)
        self.assertEqual(result["rows"], [])

    def test_network_rename_keeps_endpoints(self):
        result = summarize_impact(self.base, load(EXAMPLES / "rename"))
        row = next(item for item in result["rows"] if item["before_nets"] == ["SDA"])
        self.assertEqual(row["kind"], "rename")
        self.assertEqual((row["retained"], row["removed"], row["added"]), (4, 0, 0))
        power = next(item for item in result["rows"] if item["before_nets"] == ["+3V3"])
        self.assertIn("power_like", power["flags"])

    def test_preview_uses_after_ref_for_renamed_part(self):
        result = summarize_impact(self.base, load(EXAMPLES / "rename"))
        row = next(item for item in result["rows"] if item["before_nets"] == ["SDA"])
        self.assertIn("R11.1", row["after_preview"])
        self.assertNotIn("R1.1", row["after_preview"])

    def test_swap_is_repartition_without_pair_expansion(self):
        result = summarize_impact(self.base, load(EXAMPLES / "swap"))
        row = next(item for item in result["rows"] if "SDA" in item["before_nets"])
        self.assertEqual(row["kind"], "repartition")
        self.assertEqual(row["before_size"], 8)
        self.assertEqual(row["removed"], row["added"], 0)
        self.assertLessEqual(len(row["before_preview"]), 12)

    def test_split_and_merge_are_grouped(self):
        before = board(part("J1", {"1": "BUS", "2": "BUS"}, "j"),
                       part("R1", {"1": "BUS"}, "r"), part("R2", {"1": "BUS"}, "r2"))
        split = board(part("J1", {"1": "A", "2": "B"}, "j"),
                      part("R1", {"1": "A"}, "r"), part("R2", {"1": "B"}, "r2"))
        row = summarize_impact(before, split)["rows"][0]
        self.assertEqual((row["kind"], row["before_nets"], row["after_nets"]),
                         ("split", ["BUS"], ["A", "B"]))
        merged = board(part("J1", {"1": "BUS", "2": "BUS"}, "j"),
                       part("R1", {"1": "BUS"}, "r"), part("R2", {"1": "BUS"}, "r2"))
        before_two = board(part("J1", {"1": "A", "2": "B"}, "j"),
                           part("R1", {"1": "A"}, "r"), part("R2", {"1": "B"}, "r2"))
        row = summarize_impact(before_two, merged)["rows"][0]
        self.assertEqual((row["kind"], row["before_nets"], row["after_nets"]),
                         ("merge", ["A", "B"], ["BUS"]))

    def test_same_name_without_shared_endpoint_is_modified(self):
        before = board(part("J1", {"1": "BUS"}, "j"), part("R1", {"1": "BUS"}, "r"))
        after = board(part("J1", {"1": "BUS"}, "j"), part("R1", {"1": ""}, "r"),
                      part("R2", {"1": "BUS"}, "r2"))
        row = summarize_impact(before, after)["rows"][0]
        self.assertEqual(row["kind"], "modified")
        self.assertEqual((row["removed"], row["added"]), (1, 1))

    def test_added_removed_and_flags(self):
        before = board(part("J1", {"1": "GND"}, "j"))
        after = board(part("J1", {"1": "GNDX"}, "j"), part("R1", {"1": "NEW"}, "r"))
        rows = summarize_impact(before, after)["rows"]
        row = next(item for item in rows if item["after_nets"] == ["NEW"])
        self.assertEqual(row["kind"], "added")
        self.assertIn("power_like", next(item for item in rows if item["before_nets"] == ["GND"])["flags"])

    def test_high_fanout_preview_is_bounded_and_repeatable(self):
        before = board(*(part(f"R{i:03d}", {"1": "BUS"}, str(i)) for i in range(150)))
        after = board(*(list(part(f"R{i:03d}", {"1": "BUS"}, str(i)) for i in range(149)) +
                        [part("R999", {"1": "OTHER"}, "999")]))
        first = summarize_impact(before, after)
        second = summarize_impact(before, after)
        self.assertEqual(first, second)
        row = next(item for item in first["rows"] if item["before_nets"] == ["BUS"])
        self.assertLessEqual(len(row["before_preview"]), 12)
        self.assertIn("high_fanout", row["flags"])

    def test_special_endpoint_is_escaped(self):
        before = board(part("J", {"1": "N"}), part("U.A", {"1": "N"}))
        after = board(part("J", {"1": ""}), part("U.A", {"1": "N"}))
        row = summarize_impact(before, after)["rows"][0]
        self.assertIn('["U.A", "1"]', row["before_preview"])

    def test_at_prefix_in_reference_is_not_confused_with_added_parts(self):
        before = board(part("@R", {"1": "N"}), part("J", {"1": "N"}))
        after = board(part("@R", {"1": ""}), part("J", {"1": "N"}))
        row = summarize_impact(before, after)["rows"][0]
        self.assertIn("@R.1", row["before_preview"])


if __name__ == "__main__":
    unittest.main()
