"""BOM impact checks for revision review."""
import unittest

from src.bom import summarize
from src.loader import load


ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class BomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load(EXAMPLES / "base")

    def test_unchanged_has_same_groups_and_no_delta(self):
        report = summarize(self.base, self.base)
        self.assertEqual(report["matched"], 11)
        self.assertEqual(report["matched_by_id"], 11)
        self.assertEqual(report["changes"], [])
        self.assertEqual(report["added"], [])
        self.assertEqual(report["removed"], [])
        self.assertEqual(report["group_deltas"], [])

    def test_ref_rename_is_not_a_bom_change(self):
        report = summarize(self.base, load(EXAMPLES / "rename"))
        self.assertEqual(report["changes"], [])
        self.assertEqual(report["added"], [])
        self.assertEqual(report["removed"], [])
        self.assertEqual(report["group_deltas"], [])

    def test_device_replacement_is_explicit_and_changes_quantities(self):
        report = summarize(self.base, load(EXAMPLES / "swap"))
        self.assertEqual(report["added"], [])
        self.assertEqual(report["removed"], [])
        self.assertEqual(len(report["changes"]), 1)
        change = report["changes"][0]
        self.assertEqual((change["before_ref"], change["after_ref"]), ("U2", "U2"))
        self.assertEqual(change["changed"], ["device"])
        self.assertEqual(change["before"]["device"], "TS-06A")
        self.assertEqual(change["after"]["device"], "TS-06B")
        deltas = {row["key"]["device"]: row for row in report["group_deltas"]}
        self.assertEqual(deltas["TS-06A"]["delta"], -1)
        self.assertEqual(deltas["TS-06B"]["delta"], 1)

    def test_added_and_removed_parts_are_separate_from_replacements(self):
        before = {"name": "x", "format": "json", "parts": [
            {"ref": "R1", "uid": "r1", "device": "R", "value": "1k",
             "footprint": "0603", "pins": {"1": "A"}},
            {"ref": "C1", "uid": "c1", "device": "C", "value": "1u",
             "footprint": "0603", "pins": {"1": "A"}},
        ]}
        after = {"name": "x", "format": "json", "parts": [
            {"ref": "R1", "uid": "r1", "device": "R", "value": "2k",
             "footprint": "0603", "pins": {"1": "A"}},
            {"ref": "D1", "uid": "d1", "device": "D", "value": "LED",
             "footprint": "0603", "pins": {"1": "A"}},
        ]}
        report = summarize(before, after)
        self.assertEqual(len(report["changes"]), 1)
        self.assertEqual([x["ref"] for x in report["added"]], ["D1"])
        self.assertEqual([x["ref"] for x in report["removed"]], ["C1"])

    def test_output_is_repeatable(self):
        after = load(EXAMPLES / "swap")
        self.assertEqual(summarize(self.base, after), summarize(self.base, after))


if __name__ == "__main__":
    unittest.main()
