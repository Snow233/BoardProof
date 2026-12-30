"""Check that pin evidence can be verified against physical PCB record lines."""
import json
from pathlib import Path
import tempfile
import unittest

from src.intent import check_intent
from src.loader import load
from src.review import board_digest, compare


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def pad(pin, net, element="pad"):
    key = ["PAD_NET", "chip", pin, element]
    head = {"type": "PAD_NET", "id": key}
    return json.dumps(head) + "||" + json.dumps({"padNet": net}) + "|"


class TraceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def board(self, name, ref, *pads):
        records = [
            "",
            '{"type":"DOCHEAD"}||{"docType":"FOOTPRINT"}|',
            pad("1", "LIBRARY"),
            '{"type":"DOCHEAD"}||{"docType":"PCB"}|',
            '{"type":"NET"}|||',
            *pads,
            '{"type":"COMPONENT","id":"chip"}||' + json.dumps({"attrs": {"Designator": ref}}),
        ]
        path = self.root / name
        path.write_bytes("\r\n".join(records).encode("utf-8-sig"))
        return load(path)

    def test_every_project_pad_points_to_the_original_record(self):
        project = EXAMPLES / "base"
        pcb = project / "pcb" / "Main.epcb2"
        board = load(project / "base.eprj3")
        trace = board["trace"]
        self.assertEqual(trace, load(pcb)["trace"])
        self.assertEqual(trace["file"], "Main.epcb2")
        rows = pcb.read_text(encoding="utf-8").splitlines()
        found = []
        for part in board["parts"]:
            for pin, net in part["pins"].items():
                for n in trace["lines"][part["ref"]][pin]:
                    head, data = rows[n - 1].split("||", 1)
                    key = json.loads(json.loads(head)["id"])
                    self.assertEqual(key[:3], ["PAD_NET", part["uid"], pin])
                    self.assertEqual(json.loads(data.removesuffix("|"))["padNet"], net)
                    found.append(n)
        self.assertEqual(sorted(found), [i for i, row in enumerate(rows, 1)
                                         if row.startswith('{"type":"PAD_NET"')])

    def test_physical_lines_include_blank_rows_and_repeated_pads(self):
        before = self.board("旧板.epcb2", " U1 ", pad(1, "VCC"), "", pad(" 1 ", "VCC", "b"),
                            pad("01", "GND"))
        after = self.board("新板.epcb2", "U.2", pad("01", "GND"), pad("1", ""))
        self.assertEqual(before["trace"]["lines"], {"U1": {"1": [6, 8], "01": [9]}})
        issues = compare(before, after)["issues"]
        self.assertEqual([i["kind"] for i in issues], ["detach", "ref_rename"])
        self.assertEqual(issues[0]["before_source"], {"file": "旧板.epcb2", "lines": [6, 8]})
        self.assertEqual(issues[0]["after_source"], {"file": "新板.epcb2", "lines": [7]})
        self.assertNotIn("before_source", issues[1])
        self.assertNotIn("after_source", issues[1])
        issues[0]["before_source"]["lines"].clear()
        self.assertEqual(before["trace"]["lines"]["U1"]["1"], [6, 8])
        attach = compare(after, before)["issues"][0]
        self.assertEqual(attach["kind"], "attach")
        self.assertEqual(attach["after_source"]["lines"], [6, 8])

    def test_pin_addition_and_removal_only_cite_the_existing_side(self):
        before = self.board("A.epcb2", "U1", pad("1", ""), pad("2", "GND"))
        after = self.board("B.epcb2", "U1", pad("2", "GND"), pad("3", ""))
        removed, added = compare(before, after)["issues"]
        self.assertEqual(removed["kind"], "pin_removed")
        self.assertEqual(removed["before_source"], {"file": "A.epcb2", "lines": [6]})
        self.assertNotIn("after_source", removed)
        self.assertEqual(added["kind"], "pin_added")
        self.assertNotIn("before_source", added)
        self.assertEqual(added["after_source"], {"file": "B.epcb2", "lines": [7]})

    def test_json_cannot_supply_pcb_line_numbers(self):
        before = load(EXAMPLES / "base")
        after = load(EXAMPLES / "broken")
        path = self.root / "board.json"
        path.write_text(json.dumps(after), encoding="utf-8")
        netlist = load(path)
        self.assertNotIn("trace", netlist)
        self.assertEqual(netlist["parts"], after["parts"])
        mixed = compare(before, netlist)["issues"]
        self.assertEqual([i["kind"] for i in mixed], ["detach", "reroute"])
        for issue in mixed:
            self.assertIn("before_source", issue)
            self.assertNotIn("after_source", issue)
        path.write_text(json.dumps(before), encoding="utf-8")
        for issue in compare(load(path), netlist)["issues"]:
            self.assertNotIn("before_source", issue)
            self.assertNotIn("after_source", issue)

    def test_shifted_records_keep_digest_and_intent_but_update_evidence(self):
        base = load(EXAMPLES / "base")
        swap = load(EXAMPLES / "swap")
        shifted = self.root / "shifted.epcb2"
        shifted.write_bytes(b"\n\n" + (EXAMPLES / "swap" / "pcb" / "Main.epcb2").read_bytes())
        other = load(shifted)
        self.assertEqual(other["parts"], swap["parts"])
        self.assertEqual(board_digest(other), board_digest(swap))
        self.assertEqual(compare(swap, other)["issues"], [])
        result = compare(base, other)
        for issue, line in zip(result["issues"][:2], [33, 34]):
            self.assertEqual(issue["kind"], "swap")
            self.assertEqual(issue["before_source"], {"file": "Main.epcb2", "lines": [line]})
            self.assertEqual(issue["after_source"], {"file": "shifted.epcb2", "lines": [line + 2]})
        plan = check_intent(result, EXAMPLES / "swap-intent.json")
        self.assertEqual(plan["mismatches"], {})
        self.assertEqual(plan["matched"], 2)
        self.assertEqual([i["kind"] for i in plan["unexpected"]], ["device"])


if __name__ == "__main__":
    unittest.main()
