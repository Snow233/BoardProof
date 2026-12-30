from itertools import combinations
import random
import unittest

from pathlib import Path

from src.impact import summarize_impact
from src.loader import load
from src.review import compare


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
        self.assertEqual((row["removed"], row["added"]), (0, 0))
        self.assertEqual((row["moved"], row["lost"], row["gained"]), (2, 6, 6))
        self.assertEqual([m["pin"] for m in row["moves"]], ["1", "2"])
        self.assertIn(dict(net="SCL", a="J1.4", b="U2.2"), row["lost_examples"])
        self.assertIn(dict(net="SCL", a="J1.4", b="U2.1"), row["gained_examples"])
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

    def test_rename_and_graph_to_board_sync_use_consistent_alias_rules(self):
        renamed = load(EXAMPLES / "rename")
        self.assertEqual(summarize_impact(self.base, renamed)["moved_endpoints"], 0)
        old = board(part("A", {"1": "S1", "2": "S1"}))
        new = board(part("A", {"1": "S2", "2": "S2"}))
        summary = summarize_impact(old, new, by_ref=True)
        self.assertEqual((summary["moved_endpoints"], summary["lost"], summary["gained"]), (2, 0, 0))

    def test_supply_names_use_token_boundaries(self):
        for power in ("+5V", "-12V", "+3.3V", "3V3_A", "PGND", "CORE_1V8"):
            row, = summarize_impact(board(part("A", {"1": power})), board(part("A", {"1": ""})))["rows"]
            self.assertIn("power_like", row["flags"], power)
        for signal in ("SDA", "DATA5V", "5VOLT", "VCCOK", "GNDX"):
            row, = summarize_impact(board(part("A", {"1": signal})), board(part("A", {"1": ""})))["rows"]
            self.assertNotIn("power_like", row["flags"], signal)

    def test_random_regions_and_witnesses_against_explicit_pair_sets(self):
        rng = random.Random(91277)
        for _ in range(300):
            sides = []
            labels = []
            memberships = []
            for side in ("L", "R"):
                parts = []
                ids, nets = {}, {}
                for n in range(8):
                    if n and rng.random() < 0.25:
                        continue
                    ref = side + str(n)
                    pins = {str(k): rng.choice(("", "A", "B", "C", side, "GND"))
                            for k in range(4) if not k or rng.random() > 0.2}
                    parts.append(part(ref, pins, "id" + str(n)))
                    for pin, net in pins.items():
                        ids[ref + "." + pin] = (n, pin)
                        if net:
                            nets[n, pin] = net
                labels.append(ids)
                sides.append(board(*parts))
                memberships.append(nets)
            pairs = [{frozenset((a, b)) for a, b in combinations(nets, 2) if nets[a] == nets[b]}
                     for nets in memberships]
            result = summarize_impact(*sides)
            baseline = compare(*sides)
            self.assertEqual(result["moved_endpoints"],
                             sum(i["kind"] in ("reroute", "swap") for i in baseline["issues"]))
            for index, key in enumerate(("lost", "gained")):
                truth = pairs[index] - pairs[1-index]
                self.assertEqual(result[key], len(truth))
                self.assertEqual(result[key], baseline[key])
                for row in result["rows"]:
                    nets = memberships[index]
                    names = row[("before_nets", "after_nets")[index]]
                    local = {pair for pair in truth if nets[next(iter(pair))] in names}
                    self.assertEqual(row[key], len(local))
                    self.assertEqual(bool(row[key + "_examples"]), bool(local))
                    for witness in row[key + "_examples"]:
                        ids = labels[index]
                        pair = frozenset((ids[witness["a"]], ids[witness["b"]]))
                        self.assertIn(pair, local)
                        self.assertEqual(nets[ids[witness["a"]]], witness["net"])

    def test_large_plane_split_counts_pairs_without_listing_them(self):
        n = 10_000
        a = board(part("J", {str(k): "GND" for k in range(n)}))
        b = board(part("J", {str(k): "GND" if k < n//2 else "PGND" for k in range(n)}))
        row, = summarize_impact(a, b)["rows"]
        self.assertEqual(row["lost"], 25_000_000)
        self.assertEqual(row["gained"], 0)
        self.assertEqual(row["moved"], 5000)
        self.assertEqual(len(row["moves"]), 12)
        self.assertEqual(len(row["lost_examples"]), 1)


if __name__ == "__main__":
    unittest.main()
