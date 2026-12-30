"""Schematic-to-PCB synchronization has different matching rules than revision review."""
from copy import deepcopy
import json
from pathlib import Path
import random
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from src.impact import summarize_impact
from src.loader import load
from src.review import compare
from src.watch import watch

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


def part(ref, uid, pins):
    return dict(ref=ref, uid=uid, pins=pins, device="A", value="1", footprint="F")


def board(*parts):
    return dict(name="test", format="json", parts=list(parts))


def pins(data):
    return {(p["ref"], k): net for p in data["parts"] for k, net in p["pins"].items()}


class SyncTests(unittest.TestCase):
    def test_schematic_ids_are_independent_even_if_reused_on_opposite_parts(self):
        a = board(part("J1", "a", {"01": "DATA"}), part("U1", "b", {"1": "DATA"}))
        b = board(part("J1", "b", {"01": "DATA"}), part("U1", "a", {"1": "DATA"}))
        b["parts"][0].update(device="B", value="2", footprint="G")
        original = deepcopy((a, b))
        self.assertEqual(compare(a, b)["verdict"], "review")
        result = compare(a, b, sync=True)
        self.assertEqual(result["matched_by_id"], 0)
        self.assertEqual(result["matched"], 2)
        self.assertEqual(result["issues"], [])
        self.assertTrue(result["sync"]["ok"])
        self.assertEqual(summarize_impact(a, b, by_ref=True)["changed"], 0)
        self.assertEqual(watch(a, b, "J1", by_ref=True)["rows"], [])
        self.assertFalse(watch(a, b, "J1", by_ref=True)["identity_changed"])
        self.assertEqual((a, b), original)
        b["parts"][1]["pins"]["1"] = ""
        row, = watch(a, b, "J1", by_ref=True)["rows"]
        self.assertEqual(row["removed"], ["U1.1"])

    def test_whole_net_rename_is_an_exact_name_discrepancy(self):
        a = board(part("U1", "1", {"1": "SIG", "2": "SIG"}))
        b = board(part("U1", "1", {"1": "Sig", "2": "Sig"}))
        self.assertEqual(compare(a, b)["verdict"], "renamed")
        r = compare(a, b, sync=True)
        self.assertEqual((r["lost"], r["gained"], r["sync"]["different"]), (0, 0, 2))
        self.assertEqual([i["kind"] for i in r["issues"]], ["reroute", "reroute"])
        self.assertFalse(r["sync"]["ok"])

    def test_missing_parts_pins_and_empty_nets_count_once(self):
        a = board(part("U1", "a", {"01": "", "2": "", "3": ""}), part("C1", "c", {"1": "A"}))
        b = board(part("U1", "u", {"1": "", "2": "", "3": "A"}), part("R1", "c", {"1": "A", "2": ""}))
        r = compare(a, b, sync=True)
        self.assertEqual(r["sync"], dict(ok=False, same=1, different=1, only_schematic=2, only_pcb=3))
        by_kind = {i["kind"]: i for i in r["issues"]}
        self.assertEqual(set(by_kind), {"pin_removed", "pin_added", "part_removed", "part_added", "attach"})
        self.assertEqual(by_kind["part_added"]["unmatched_pins"], {"1": "A", "2": ""})
        self.assertEqual(by_kind["pin_removed"]["pin"], "01")
        self.assertEqual(by_kind["pin_removed"]["before"], "")
        self.assertIsNone(by_kind["pin_removed"]["after"])

    def test_random_boards_match_direct_tuple_comparison(self):
        rng = random.Random(126)
        def sample():
            refs = rng.sample(["J1", "X", "U.A", "U", "R1", "C2"], rng.randint(1, 6))
            return board(*(part(ref, str(n), {k: rng.choice(["", "VCC", "n", "GND"])
                           for k in rng.sample(["1", "01", "2", "A.1"], rng.randint(1, 4))})
                           for n, ref in enumerate(refs)))
        for _ in range(250):
            a, b = sample(), sample()
            left, right = pins(a), pins(b)
            same = {k for k in left.keys() & right.keys() if left[k] == right[k]}
            diff = (left.keys() | right.keys()) - same
            result = compare(a, b, sync=True)
            self.assertEqual(result["sync"], dict(
                ok=not diff, same=len(same), different=len(left.keys() & right.keys()) - len(same),
                only_schematic=len(left.keys() - right.keys()), only_pcb=len(right.keys() - left.keys())))
            seen = [(i["ref"], p) for i in result["issues"]
                    for p in (i["unmatched_pins"] if "unmatched_pins" in i else [i["pin"]])]
            self.assertEqual(sorted(seen), sorted(diff))

    def test_cli_uses_consistent_json_html_markdown_and_sarif(self):
        with TemporaryDirectory() as d:
            def run(name, code):
                proc = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", ROOT / "boardproof.py", "--sync",
                     EX / "schematic.net", EX / name, "--after-pcb", "Main", "--watch", "J1",
                     "--impact", "--details", "--json", "r.json", "--html", "r.html",
                     "--markdown", "r.md", "--sarif", "r.sarif"], cwd=d, capture_output=True,
                    encoding="utf-8", timeout=20)
                self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
                def read(ext):
                    return (Path(d) / ("r." + ext)).read_text(encoding="utf-8")
                result = json.loads(read("json"))
                case, = json.loads(re.search(r'id="cases">(.*?)</script>', read("html"), re.S)[1])
                self.assertEqual(result, case["result"])
                self.assertEqual(result["sync"]["ok"], code == 0)
                self.assertEqual(result["watch"]["identity_changed"], False)
                self.assertIn("未核对物料", proc.stdout)
                self.assertIn("未核对物料", read("md"))
                items = json.loads(read("sarif"))["runs"][0]["results"]
                self.assertTrue(all(i["properties"]["mode"] == "schematic-to-pcb" for i in items))
                self.assertEqual(len(items), len(result["issues"]))
                return result, proc.stdout, read("md")
            self.assertEqual(run("base", 0)[0]["sync"]["same"], 37)
            result, output, md = run("broken", 1)
            self.assertEqual(result["sync"]["different"], 2)
            self.assertIn("PCB Main.epcb2#75", output)
            self.assertIn("PCB `Main.epcb2#16`", md)
            self.assertIn("J1.5  ALERT → +3V3", output)
            self.assertEqual(run("swap", 1)[0]["sync"]["only_schematic"], 2)

    def test_wrong_inputs_or_ambiguous_options_do_not_write_reports(self):
        with TemporaryDirectory() as d:
            for args in [(EX / "base", EX / "schematic.net"), (EX / "base", EX / "base"),
                         (EX / "schematic.net", EX / "base", "--bom"),
                         (EX / "schematic.net", EX / "base", "--intent", EX / "swap-plan.csv"),
                         ("--demo",), (EX / "base", "--lint")]:
                proc = subprocess.run([sys.executable, "-B", ROOT / "boardproof.py", "--sync", *args,
                                       "--html", "r.html"], cwd=d, capture_output=True, timeout=20)
                self.assertEqual(proc.returncode, 2)
                self.assertNotIn(b"Traceback", proc.stderr)
                self.assertEqual(list(Path(d).iterdir()), [])

    def test_desktop_cli_envelope_with_embedded_bom(self):
        with TemporaryDirectory() as d:
            raw = (EX / "schematic.net").read_text(encoding="utf-8")
            path = Path(d) / "cli.json"
            path.write_text(json.dumps({"ok": True, "value": "\ufeff" + raw}), encoding="utf-8")
            self.assertEqual(load(path), load(EX / "schematic.net"))


if __name__ == "__main__":
    unittest.main()
