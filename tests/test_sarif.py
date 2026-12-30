"""SARIF output remains useful to CI without exposing project paths."""
import json
import unittest
from pathlib import Path

from src.loader import load
from src.review import compare
from src.sarif import render


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class SarifTests(unittest.TestCase):
    def test_schema_rules_results_and_line_locations(self):
        before = load(EXAMPLES / "base")
        after = load(EXAMPLES / "swap")
        text = render([{"title": "base → swap", "before": before, "after": after,
                        "result": compare(before, after)}])
        data = json.loads(text)
        self.assertEqual(data["version"], "2.1.0")
        run = data["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "BoardProof")
        self.assertGreaterEqual(len(run["results"]), 4)
        swap = next(item for item in run["results"] if item["ruleId"] == "boardproof/swap")
        self.assertEqual(swap["level"], "error")
        self.assertEqual(swap["properties"]["ref"], "U2")
        self.assertEqual(swap["locations"][0]["physicalLocation"]["region"]["startLine"], 33)
        device = next(item for item in run["results"] if item["ruleId"] == "boardproof/device")
        self.assertEqual(device["locations"][0]["physicalLocation"]["region"]["startLine"], 39)

    def test_info_is_note_and_empty_cases_are_rejected(self):
        before = load(EXAMPLES / "base")
        after = load(EXAMPLES / "rename")
        text = render([{"title": "rename", "result": compare(before, after)}])
        data = json.loads(text)
        self.assertTrue(all(item["level"] == "note" for item in data["runs"][0]["results"]))
        with self.assertRaises(ValueError):
            render([])

    def test_primary_location_is_new_and_old_and_plan_are_distinct_related_evidence(self):
        before, after = load(EXAMPLES / "base"), load(EXAMPLES / "swap")
        result = compare(before, after)
        item = result["issues"][0]
        item["before_source"] = {"file": "Main #1.epcb2", "lines": [77, 79]}
        item["after_source"] = {"file": "Main #1.epcb2", "lines": [13]}
        item["plan_source"] = {"file": "plan.csv", "lines": [5]}
        data = json.loads(render([{"title": "Review", "result": result}]))
        finding = data["runs"][0]["results"][0]
        main, = finding["locations"]
        old, plan = finding["relatedLocations"]
        self.assertEqual(main["properties"]["role"], "after_source")
        self.assertEqual(main["physicalLocation"]["region"]["startLine"], 13)
        self.assertEqual(main["physicalLocation"]["artifactLocation"]["uri"], "Main%20%231.epcb2")
        self.assertEqual(old["properties"], {"role": "before_source", "lines": [77, 79]})
        self.assertEqual(plan["properties"]["role"], "plan_source")
        self.assertNotEqual(old["id"], plan["id"])


if __name__ == "__main__":
    unittest.main()
