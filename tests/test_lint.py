"""Static electrical-structure lint checks for one parsed board."""
import json
import unittest
from pathlib import Path

from src.lint import findings, lint_board, scan
from src.loader import load


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def part(ref, pins, uid="", device="R"):
    return {"ref": ref, "uid": uid, "device": device, "value": "",
            "footprint": "", "pins": pins}


def board(*parts):
    return {"name": "lint-test", "format": "json", "parts": list(parts)}


class LintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load(EXAMPLES / "base")

    def test_clean_board_has_no_findings(self):
        report = scan(self.base)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["counts"], {"error": 0, "warning": 0, "info": 0, "total": 0})
        self.assertTrue(report["ok"])

    def test_empty_net_is_a_warning_and_has_pcb_source(self):
        broken = load(EXAMPLES / "broken")
        report = scan(broken)
        item = next(item for item in report["findings"] if item["rule"].endswith("unassigned-pin"))
        self.assertEqual((item["severity"], item["ref"], item["pin"], item["net"]),
                         ("warning", "C1", "1", ""))
        self.assertEqual(item["source"], {"file": "Main.epcb2", "lines": [75]})
        self.assertFalse(report["ok"])

    def test_documented_no_connect_can_be_ignored(self):
        custom = board(part("J1", {"1": "", "2": "NC"}, "j"))
        all_items = findings(custom)
        self.assertEqual([item["rule"] for item in all_items], ["boardproof/lint/unassigned-pin"])
        ignored = findings(custom, ignore_unconnected=[("J1", "1")])
        self.assertEqual(ignored, [])

    def test_singleton_net_warns_but_no_connect_names_are_skipped(self):
        custom = board(part("J1", {"1": "TEST_POINT", "2": "N.C."}, "j"),
                       part("R1", {"1": "GND", "2": "GND"}, "r"))
        items = findings(custom)
        singleton = next(item for item in items if item["rule"].endswith("singleton-net"))
        self.assertEqual((singleton["severity"], singleton["net"]), ("warning", "TEST_POINT"))
        self.assertTrue(singleton["possible_testpoint_or_connector"])
        self.assertFalse(any(item.get("net") == "N.C." for item in items))

    def test_local_net_is_info_and_lists_pins(self):
        custom = board(part("R1", {"1": "LOCAL", "2": "LOCAL"}, "r"))
        item = next(item for item in findings(custom) if item["rule"].endswith("local-net"))
        self.assertEqual(item["severity"], "info")
        self.assertEqual(item["pins"], ["1", "2"])
        self.assertTrue(scan(custom)["ok"])

    def test_only_shared_exact_nc_names_warn_even_if_empty_pins_are_ignored(self):
        for name in ["NC", "N.C.", "NO_CONNECT", "no connect"]:
            with self.subTest(name=name):
                custom = board(part("U2", {"1": name, "2": "nc"}),
                               part("U1", {"2": name, "3": ""}))
                result = scan(custom, ignore_unconnected=[("U1", "3"), ("U2", "1")])
                self.assertFalse(result["ok"])
                item, = result["findings"]
                self.assertEqual(item["rule"], "boardproof/lint/shared-nc-net")
                self.assertEqual(item["endpoints"], [{"ref": "U1", "pin": "2"},
                                                     {"ref": "U2", "pin": "1"}])
                self.assertEqual(item["component_count"], 2)
                self.assertNotIn("source", item)

    def test_network_finding_retains_all_pad_lines(self):
        for name in ["NC", "LOCAL"]:
            custom = board(part("U1", {"1": name, "2": name}))
            custom["trace"] = {"file": "Main.epcb2", "lines": {"U1": {"1": [9, 24], "2": [10]}}}
            item, = findings(custom)
            self.assertEqual(item["source"], {"file": "Main.epcb2", "lines": [9, 10, 24]})
            self.assertEqual(item["pins"], ["1", "2"])

    def test_missing_and_duplicate_declarations_are_reported(self):
        custom = board(
            {"ref": "U1", "uid": "u1"},
            {"ref": "U2", "uid": "u2", "pins": []},
            {"ref": "U3", "uid": "u3", "pins": [["1", "A"], ["1", "B"]]},
        )
        items = findings(custom)
        rules = [item["rule"] for item in items]
        self.assertIn("boardproof/lint/missing-pin-declaration", rules)
        duplicate = next(item for item in items if item["rule"].endswith("duplicate-pin-declaration"))
        self.assertEqual((duplicate["ref"], duplicate["pin"], duplicate["severity"]),
                         ("U3", "1", "error"))

    def test_duplicate_refs_and_uids_are_reported(self):
        custom = board(part("R1", {"1": "A", "2": "B"}, "same"),
                       part("R1", {"1": "A", "2": "B"}, "same"))
        rules = {item["rule"] for item in findings(custom)}
        self.assertIn("boardproof/lint/duplicate-reference", rules)
        self.assertIn("boardproof/lint/duplicate-uid", rules)

    def test_invalid_part_and_net_are_errors(self):
        custom = board(None, {"ref": "U1", "uid": "u1", "pins": [["1", None]]})
        items = findings(custom)
        self.assertEqual(sum(item["severity"] == "error" for item in items), 2)
        self.assertTrue(any(item["rule"].endswith("invalid-part") for item in items))
        self.assertTrue(any(item["rule"].endswith("invalid-net-declaration") for item in items))

    def test_output_is_stable_and_json_ready(self):
        custom = board(part("R1", {"1": "SINGLE"}, "r"), part("R2", {"1": ""}, "r2"))
        first = scan(custom)
        self.assertEqual(first, scan(custom))
        encoded = json.dumps(first, ensure_ascii=False, allow_nan=False)
        self.assertIn("SINGLE", encoded)
        self.assertFalse(lint_board(custom)["ok"])

    def test_non_board_is_rejected(self):
        with self.assertRaises(TypeError):
            findings([])


if __name__ == "__main__":
    unittest.main()
