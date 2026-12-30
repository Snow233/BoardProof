import unittest
from pathlib import Path

from src.loader import load
from src.watch import watch


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def part(ref, pins, uid=""):
    return {
        "ref": ref,
        "uid": uid,
        "pins": dict(pins),
        "device": "",
        "value": "",
        "footprint": "",
        "x": None,
        "y": None,
    }


def board(*parts):
    return {"name": "test", "format": "json", "parts": list(parts)}


class WatchFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load(EXAMPLES / "base")

    def test_swap_reports_membership_changes_around_j1(self):
        result = watch(self.base, load(EXAMPLES / "swap"), "J1")
        self.assertEqual(result["before_ref"], "J1")
        self.assertEqual(result["after_ref"], "J1")
        self.assertFalse(result["identity_changed"])
        self.assertEqual(result["pins"], 5)
        self.assertEqual(
            result["rows"],
            [
                {
                    "pin": "3",
                    "before": "SDA",
                    "after": "SDA",
                    "lost": 1,
                    "gained": 1,
                    "removed": ["U2.1"],
                    "added": ["U2.2"],
                    "before_source": {"file": "Main.epcb2", "lines": [14]},
                    "after_source": {"file": "Main.epcb2", "lines": [14]},
                },
                {
                    "pin": "4",
                    "before": "SCL",
                    "after": "SCL",
                    "lost": 1,
                    "gained": 1,
                    "removed": ["U2.2"],
                    "added": ["U2.1"],
                    "before_source": {"file": "Main.epcb2", "lines": [15]},
                    "after_source": {"file": "Main.epcb2", "lines": [15]},
                },
            ],
        )

    def test_net_name_only_changes_are_rows_without_peer_delta(self):
        result = watch(self.base, load(EXAMPLES / "rename"), "J1")
        self.assertEqual([row["pin"] for row in result["rows"]], ["1", "2", "3", "4", "5"])
        self.assertTrue(all(row["lost"] == row["gained"] == 0 for row in result["rows"]))
        self.assertEqual(result["rows"][2]["before"], "SDA")
        self.assertEqual(result["rows"][2]["after"], "I2C0_SDA")

    def test_trace_uses_each_revision_ref_and_only_present_pins(self):
        before = board(part("J1", {"1": "", "2": "A"}, "j"))
        after = board(part("J9", {"2": "B", "3": ""}, "j"))
        before["trace"] = {"file": "Old.epcb2", "lines": {"J1": {"1": [5], "2": [6, 9]}}}
        after["trace"] = {"file": "New.epcb2", "lines": {"J9": {"2": [14], "3": [17]}}}
        removed, moved, added = watch(before, after, "J1")["rows"]
        self.assertEqual(removed["before_source"], {"file": "Old.epcb2", "lines": [5]})
        self.assertNotIn("after_source", removed)
        self.assertEqual(moved["before_source"], {"file": "Old.epcb2", "lines": [6, 9]})
        self.assertEqual(moved["after_source"], {"file": "New.epcb2", "lines": [14]})
        self.assertNotIn("before_source", added)
        self.assertEqual(added["after_source"], {"file": "New.epcb2", "lines": [17]})
        moved["before_source"]["lines"].clear()
        self.assertEqual(before["trace"]["lines"]["J1"]["2"], [6, 9])

    def test_deleted_component_keeps_only_the_old_pcb_evidence(self):
        after = load(EXAMPLES / "swap")
        after["parts"] = [p for p in after["parts"] if p["ref"] != "J1"]
        del after["trace"]["lines"]["J1"]
        result = watch(self.base, after, "J1")
        self.assertIsNone(result["after_ref"])
        self.assertEqual([r["before_source"]["lines"] for r in result["rows"]],
                         [[12], [13], [14], [15], [16]])
        self.assertTrue(all("after_source" not in r for r in result["rows"]))

    def test_deleted_watched_part_keeps_absent_after_values(self):
        before = board(part("J1", {"1": "N", "2": ""}, "j"), part("R1", {"1": "N"}, "r"))
        after = board(part("R1", {"1": "N"}, "r"))
        result = watch(before, after, "J1")
        self.assertEqual(result["after_ref"], None)
        self.assertEqual(result["pins"], 2)
        self.assertEqual(result["rows"], [
            {"pin": "1", "before": "N", "after": None, "lost": 1, "gained": 0,
             "removed": ["R1.1"], "added": []},
            {"pin": "2", "before": "", "after": None, "lost": 0, "gained": 0,
             "removed": [], "added": []},
        ])

    def test_presence_and_explicit_unconnected_are_distinct(self):
        before = board(part("J1", {"1": "", "2": "A"}, "j"), part("R1", {"1": "A"}, "r"))
        after = board(
            part("J1", {"2": "", "3": "A"}, "j"),
            part("R1", {"1": "A"}, "r"),
            part("R2", {"1": "A"}, "r2"),
        )
        result = watch(before, after, "J1")
        self.assertEqual(result["pins"], 3)
        self.assertEqual(
            [(row["pin"], row["before"], row["after"], row["lost"], row["gained"])
             for row in result["rows"]],
            [("1", "", None, 0, 0), ("2", "A", "", 1, 0), ("3", None, "A", 0, 2)],
        )

    def test_uid_renumber_is_stable_but_replacement_is_flagged(self):
        before = board(part("J1", {"1": "A"}, "stable"), part("R1", {"1": "A"}, "r"))
        moved = board(part("J9", {"1": "A"}, "stable"), part("R1", {"1": "A"}, "r"))
        self.assertEqual(watch(before, moved, "J1")["after_ref"], "J9")
        replaced = board(part("J1", {"1": "A"}, "other"), part("R1", {"1": "A"}, "r"))
        self.assertTrue(watch(before, replaced, "J1")["identity_changed"])

    def test_peer_renumber_with_same_uid_does_not_look_like_a_delta(self):
        before = board(part("J1", {"1": "A"}, "j"), part("R1", {"1": "A"}, "r"))
        after = board(part("J1", {"1": "A"}, "j"), part("R11", {"1": "A"}, "r"))
        self.assertEqual(watch(before, after, "J1")["rows"], [])

    def test_special_endpoint_labels_are_json_escaped(self):
        before = board(
            part("J", {"1": "N"}),
            part("U.A", {"1": "N"}),
            part("U", {"A.1": "N"}),
        )
        after = board(part("J", {"1": ""}), part("U.A", {"1": "N"}), part("U", {"A.1": "N"}))
        result = watch(before, after, "J")
        self.assertEqual(result["rows"][0]["removed"], ['["U", "A.1"]', '["U.A", "1"]'])

    def test_preview_is_bounded_and_repeatable(self):
        before = board(
            part("J", {"1": "P"}),
            *(part(f"R{i:02d}", {"1": "P"}) for i in range(10)),
        )
        after = board(
            part("J", {"1": "P"}),
            *(part(f"R{i:02d}", {"1": "P"}) for i in range(5)),
            *(part(f"R{i:02d}", {"1": "P"}) for i in range(10, 20)),
        )
        first = watch(before, after, "J")
        second = watch(before, after, "J")
        self.assertEqual(first, second)
        row = first["rows"][0]
        self.assertEqual((row["lost"], row["gained"]), (5, 10))
        self.assertEqual(row["removed"], [f"R{i:02d}.1" for i in range(5, 10)])
        self.assertEqual(row["added"], [f"R{i:02d}.1" for i in range(10, 18)])

    def test_shared_net_count_does_not_expand_pair_list(self):
        before = board(
            part("J", {"1": "GND"}),
            *(part(f"R{i:04d}", {"1": "GND"}) for i in range(1000)),
        )
        after = board(
            part("J", {"1": "GND"}),
            *(part(f"R{i:04d}", {"1": "GND" if i else ""}) for i in range(1000)),
        )
        row = watch(before, after, "J")["rows"][0]
        self.assertEqual((row["lost"], row["gained"]), (1, 0))
        self.assertLessEqual(len(row["removed"]), 8)

    def test_preview_uses_new_designators_before_truncation(self):
        before = board(part("J", {"1": "P"}),
                       *(part(f"R{i:02d}", {"1": "M"}, str(i)) for i in range(12)))
        after = board(part("J", {"1": "P"}),
                      *(part(f"C{11-i:02d}", {"1": "P"}, str(i)) for i in range(12)))
        first = [f"C{i:02d}.1" for i in range(8)]
        row, = watch(before, after, "J")["rows"]
        self.assertEqual((row["gained"], row["added"]), (12, first))
        reverse, = watch(after, before, "J")["rows"]
        self.assertEqual((reverse["lost"], reverse["removed"]), (12, first))

    def test_new_components_and_pins_compete_with_previously_unconnected_peers(self):
        before = board(part("J", {"1": "P"}), part("B", {"1": "M"}),
                       *(part(f"Z{i}", {"1": ""}) for i in range(10)))
        after = board(part("J", {"1": "P"}), part("B", {"1": "M", "2": "P"}),
                      part("A", {"1": "P"}), *(part(f"Z{i}", {"1": "P"}) for i in range(10)))
        row, = watch(before, after, "J")["rows"]
        self.assertEqual(row["gained"], 12)
        self.assertEqual(row["added"], ["A.1", "B.2"] + [f"Z{i}.1" for i in range(6)])

    def test_preview_skips_self_without_losing_the_eighth_peer(self):
        before = board(part("J", {"1": ""}))
        after = board(part("J", {"1": "P"}),
                      *(part(f"Z{i}", {"1": "P"}) for i in range(9)))
        first = [f"Z{i}.1" for i in range(8)]
        self.assertEqual(watch(before, after, "J")["rows"][0]["added"], first)
        self.assertEqual(watch(after, before, "J")["rows"][0]["removed"], first)

    def test_unknown_designator_is_rejected(self):
        with self.assertRaises(ValueError):
            watch(board(part("J1", {"1": "A"})), board(part("J1", {"1": "A"})), "J9")


if __name__ == "__main__":
    unittest.main()
