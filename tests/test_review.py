"""Pin membership tests, with an independent pair-enumeration oracle."""
import random
import unittest
from collections import Counter
from itertools import combinations
from pathlib import Path

from src.loader import load
from src.review import compare


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def part(ref, pins, uid="", **properties):
    if not isinstance(pins, dict):
        pins = {str(n): net for n, net in enumerate(pins, 1)}
    return dict(ref=ref, uid=uid, pins=pins, **{
        "device": "", "value": "", "footprint": "", "x": None, "y": None, **properties})


def board(*parts):
    return {"name": "test", "format": "json", "parts": list(parts)}


def kinds(result):
    return Counter(issue["kind"] for issue in result["issues"])


def pair_set(snapshot, identities):
    """The generator knows the true physical ids, independent of the aligner."""
    endpoints = sorted(((identities[p["ref"]], pin), net)
                       for p in snapshot["parts"] for pin, net in p["pins"].items())
    return {(a, b) for (a, x), (b, y) in combinations(endpoints, 2) if x and x == y}


class FixtureReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load(EXAMPLES / "base")

    def test_self(self):
        report = compare(self.base, self.base)
        self.assertEqual(report["verdict"], "unchanged")
        self.assertEqual(report["issues"], [])
        self.assertEqual((report["lost"], report["gained"]), (0, 0))
        self.assertEqual(report["matched_by_id"], 11)
        self.assertEqual(report["before"], report["after"])
        self.assertEqual(report["before"]["pins"], 37)
        self.assertEqual(report["before"]["networks"], 8)

    def test_renamed_nets_are_not_reroutes(self):
        report = compare(self.base, load(EXAMPLES / "rename"))
        self.assertEqual(report["verdict"], "renamed")
        self.assertEqual(kinds(report), {"net_rename": 8, "ref_rename": 1})
        self.assertEqual(report["info"], 9)
        self.assertEqual((report["changed_pins"], report["lost"], report["gained"]), (0, 0, 0))
        for issue in report["issues"]:
            if issue["kind"] == "net_rename":
                self.assertEqual(issue["anchors"], issue["size_before"])
                self.assertEqual(issue["anchors"], issue["size_after"])
            else:
                self.assertEqual((issue["before"], issue["after"]), ("R1", "R11"))

    def test_swap_with_device_and_ref_changes(self):
        report = compare(self.base, load(EXAMPLES / "swap"))
        self.assertEqual(report["verdict"], "review")
        self.assertEqual(kinds(report), {"swap": 2, "device": 1, "ref_rename": 1})
        self.assertEqual((report["lost"], report["gained"]), (6, 6))
        moves = {i["pin"]: i for i in report["issues"] if i["kind"] == "swap"}
        self.assertEqual({p: (i["ref"], i["before"], i["after"], i["mate"])
                          for p, i in moves.items()},
                         {"1": ("U2", "SDA", "SCL", "2"), "2": ("U2", "SCL", "SDA", "1")})
        self.assertEqual(set(moves["1"]["old"]["peers"]), {"J1.3", "U1.3", "R1.1"})
        self.assertEqual(set(moves["2"]["new"]["peers"]), {"J1.3", "U1.3", "R11.1"})

    def test_detach_and_reroute(self):
        report = compare(self.base, load(EXAMPLES / "broken"))
        self.assertEqual(report["verdict"], "review")
        self.assertEqual(report["after"]["unassigned"], 1)
        self.assertEqual((report["lost"], report["gained"]), (12, 9))
        changes = {(i["ref"], i["pin"]): (i["kind"], i["before"], i["after"])
                   for i in report["issues"]}
        self.assertEqual(changes, {("C1", "1"): ("detach", "+3V3", ""),
                                   ("J1", "5"): ("reroute", "ALERT", "+3V3")})


class ReviewEdges(unittest.TestCase):
    def test_unconfirmed_single_terminal_rename(self):
        a = board(part("J", ["A"]))
        b = board(part("J", ["X"]))
        report = compare(a, b)
        self.assertEqual(report["verdict"], "review")
        self.assertEqual(kinds(report), {"net_candidate": 1})
        self.assertNotEqual(report["before"]["sha256"], report["after"]["sha256"])

    def test_ambiguous_labels_are_escaped(self):
        a = board(part("U.A", ["N"]), part("U", {"A.1": "N"}), part("J", ["N"]))
        b = board(part("U.A", ["N"]), part("U", {"A.1": "N"}), part("J", [""]))
        self.assertEqual(compare(a, b)["issues"][0]["old"]["peers"],
                         ['["U", "A.1"]', '["U.A", "1"]'])


    def test_changed_uid_needs_review_even_if_connectivity_matches(self):
        left = board(part("R1", ["A", "A"], "old"))
        right = board(part("R1", ["A", "A"], "new", value="2k", footprint="R0603"))
        report = compare(left, right)
        self.assertEqual((report["matched"], report["matched_by_id"]), (1, 0))
        self.assertEqual(kinds(report), {"identity": 1, "value": 1, "footprint": 1})
        self.assertEqual((report["changed_pins"], report["review"]), (0, 3))
        self.assertEqual(report["verdict"], "review")
        self.assertEqual((report["lost"], report["gained"]), (0, 0))

    def test_uid_match_takes_priority_over_ref(self):
        left = board(part("U1", ["A"], "one"), part("U2", ["B"], "two"), part("J1", ["A", "B"]))
        right = board(part("U2", ["A"], "one"), part("U1", ["B"], "two"), part("J1", ["A", "B"]))
        report = compare(left, right)
        self.assertEqual((report["matched"], report["matched_by_id"]), (3, 2))
        self.assertEqual(kinds(report), {"ref_rename": 2})
        self.assertEqual((report["lost"], report["gained"]), (0, 0))
        self.assertEqual(report, compare(board(*left["parts"][::-1]), board(*right["parts"][::-1])))

    def test_reused_ref_cannot_match_an_already_used_part(self):
        left = board(part("R1", ["A"], "u"), part("R2", ["A"], "v"))
        right = board(part("R1", ["A"], "v"), part("R2", ["A"], "w"))
        report = compare(left, right)
        self.assertEqual(report["matched"], 1)
        self.assertEqual(kinds(report), {"ref_rename": 1, "part_removed": 1, "part_added": 1})
        self.assertEqual((report["lost"], report["gained"]), (1, 1))

    def test_missing_pins_and_unassigned_pins_are_distinct(self):
        left = board(part("J1", {"1": "", "2": "A", "3": "", "4": "A"}))
        right = board(part("J1", {"2": "", "3": "A", "4": "A", "5": ""}))
        report = compare(left, right)
        self.assertEqual((report["lost"], report["gained"]), (1, 1))
        self.assertEqual(report["changed_pins"], 4)
        self.assertEqual({i["pin"]: (i["kind"], i["before"], i["after"]) for i in report["issues"]},
                         {"1": ("pin_removed", "", None), "2": ("detach", "A", ""),
                          "3": ("attach", "", "A"), "5": ("pin_added", None, "")})
        only_empty = board(part("U", ["", "", "", ""]))
        result = compare(only_empty, board(part("U", ["", ""])))
        self.assertEqual(result["before"]["networks"], 0)
        self.assertEqual((result["lost"], result["gained"]), (0, 0))
        self.assertEqual(kinds(result), {"pin_removed": 2})

    def test_net_rename_with_one_member_rerouted(self):
        left = board(part("J", ["A", "A", "A", "A", "B"]))
        right = board(part("J", ["AA", "AA", "B", "AA", "B"]))
        result = compare(left, right)
        self.assertEqual(kinds(result), {"net_candidate": 1, "reroute": 1})
        self.assertEqual((result["lost"], result["gained"]), (3, 1))
        by_kind = {i["kind"]: i for i in result["issues"]}
        candidate = by_kind["net_candidate"]
        self.assertEqual((candidate["anchors"], candidate["size_before"], candidate["size_after"]),
                         (3, 4, 3))
        self.assertEqual(candidate["severity"], "review")
        self.assertEqual(by_kind["reroute"]["pin"], "3")

    def test_half_of_a_net_is_not_evidence_of_renaming(self):
        result = compare(board(part("J", ["A"] * 4)), board(part("J", ["X", "X", "Y", "Y"])))
        self.assertEqual(kinds(result), {"reroute": 4})
        self.assertEqual((result["lost"], result["gained"]), (4, 0))

    def test_reciprocal_moves_must_be_unique_and_on_one_part(self):
        result = compare(board(part("U", ["A", "A", "B"])), board(part("U", ["B", "B", "A"])))
        self.assertEqual(kinds(result), {"reroute": 3})
        self.assertEqual((result["lost"], result["gained"]), (0, 0))
        self.assertEqual(result["verdict"], "review")
        two_parts = compare(board(part("U", ["A"]), part("V", ["B"])),
                            board(part("U", ["B"]), part("V", ["A"])))
        self.assertEqual(kinds(two_parts), {"reroute": 2})

    def test_witnesses_are_bounded_and_do_not_include_self(self):
        result = compare(board(part("U", ["P"] * 50)), board(part("U", [""] + ["P"] * 49)))
        [issue] = result["issues"]
        self.assertEqual(issue["old"]["others"], 49)
        self.assertEqual(len(issue["old"]["peers"]), 6)
        self.assertNotIn("U.1", issue["old"]["peers"])
        self.assertEqual(issue["new"], {"others": 0, "peers": []})
        self.assertEqual((result["lost"], result["gained"]), (49, 0))

    def test_periods_do_not_collapse_distinct_endpoints(self):
        left = board(part("U.A", {"1": "N"}), part("U", {"A.1": "N"}))
        right = board(part("U.A", {"1": ""}), part("U", {"A.1": "N"}))
        report = compare(left, right)
        self.assertEqual((report["lost"], report["gained"]), (1, 0))
        self.assertEqual(kinds(report), {"detach": 1})


class RandomPairOracle(unittest.TestCase):
    def test_pairs_match_brute_force_with_renames_reorders_and_missing_items(self):
        rng = random.Random(20261230)
        for case in range(300):
            size = rng.randint(2, 12)
            labels = ["", "", "GND", "VDD", "0", "SDA", "SCL", "N.1"]
            # Generate physical endpoint identities before inventing display names.
            names = list(range(size))
            rng.shuffle(names)
            sides, expected = [], []
            for side in (0, 1):
                components, identities = [], {}
                for idx in range(size):
                    if idx and rng.random() < .2:
                        continue
                    # Some parts have no stable UID and keep the same ref.
                    # Deleted parts cannot be accidentally re-paired by name.
                    stable = idx % 3 != 0
                    uid = f"id-{idx}" if stable else ""
                    ref = f"R{names[idx]}" if stable and side else f"Q{idx}"
                    pins = {str(n): rng.choice(labels) for n in range(1, rng.randint(2, 8))}
                    components.append(part(ref, pins, uid))
                    identities[ref] = idx
                rng.shuffle(components)
                snapshot = board(*components)
                sides.append(snapshot)
                expected.append(pair_set(snapshot, identities))
            lost = len(expected[0] - expected[1])
            gained = len(expected[1] - expected[0])
            with self.subTest(case=case):
                forward = compare(*sides)
                reverse = compare(*reversed(sides))
                self.assertEqual((forward["lost"], forward["gained"]), (lost, gained))
                self.assertEqual((reverse["lost"], reverse["gained"]), (gained, lost))
                if lost or gained:
                    self.assertEqual(forward["verdict"], "review")
                self.assertEqual(forward["changed_pins"], reverse["changed_pins"])


if __name__ == "__main__":
    unittest.main()
