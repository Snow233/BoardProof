"""End-to-end checks on the example plans and narrow comparison edge cases."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.intent import check_intent
from src.loader import load
from src.review import board_digest, compare


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PLAN = EXAMPLES / "swap-intent.json"
DEVICE = dict(kind="device", ref="U2", pin="", before_ref="U2", after_ref="U2",
              before="TS-06A", after="TS-06B")


def plan(*changes, lost=0, gained=0):
    return dict(version=1, lost=lost, gained=gained, changes=list(changes))


def part(ref, pins, **fields):
    return dict(ref=ref, pins=pins, **{"uid": "", "value": "", "device": "", "footprint": "", **fields})


def board(*parts):
    return dict(name="Main", format="json", parts=list(parts))


def move(kind, ref, pin, before, after, mate=""):
    return dict(kind=kind, ref=ref, pin=pin, before_ref=ref, after_ref=ref,
                before=before, after=after, mate=mate)


class Intent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load(EXAMPLES / "base")
        cls.swap = load(EXAMPLES / "swap")
        cls.result = compare(cls.base, cls.swap)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "plan.json"
        self.sample = json.loads(PLAN.read_text(encoding="utf-8"))

    def run_plan(self, data, result=None):
        self.path.write_text(json.dumps(data), encoding="utf-8")
        return check_intent(self.result if result is None else result, self.path)

    def test_shipped_sample_catches_only_the_unplanned_change(self):
        original = deepcopy(self.result)
        report = check_intent(self.result, str(PLAN))
        self.assertEqual(report, dict(ok=False, matched=2, expected=2, actual=3,
                                     missing=[], unexpected=[DEVICE], mismatches={}, bound=True))
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(self.result, original)

    def test_complete_plan_is_order_independent_and_requires_both_pins(self):
        self.sample["changes"].insert(0, DEVICE)
        self.sample["changes"].reverse()
        self.assertTrue(self.run_plan(self.sample)["ok"])
        unplanned = self.sample["changes"].pop(0)
        report = self.run_plan(self.sample)
        self.assertFalse(report["ok"])
        self.assertEqual(report["unexpected"], [unplanned])

    def test_mismatches_do_not_cancel(self):
        self.sample["changes"].append(DEVICE)
        self.sample.update(lost=7, gained=7)
        report = self.run_plan(self.sample)
        self.assertFalse(report["ok"])
        self.assertEqual(report["matched"], 3)
        self.assertEqual(report["mismatches"],
                         {key: dict(expected=7, actual=6) for key in ("lost", "gained")})
        for key in ("lost", "gained"):
            report = self.run_plan(self.sample | {key: 6})
            self.assertFalse(report["ok"])
            self.assertNotIn(key, report["mismatches"])

    def test_no_changes_or_only_info(self):
        for other in (self.base, load(EXAMPLES / "rename")):
            report = self.run_plan(plan(), compare(self.base, other))
            self.assertTrue(report["ok"])
            self.assertFalse(report["bound"])
            self.assertEqual(report["actual"], 0)

    def test_wrong_revision_reports_both_directions(self):
        report = check_intent(compare(self.base, load(EXAMPLES / "broken")), PLAN)
        self.assertEqual(report["missing"], self.sample["changes"])
        self.assertEqual([e["kind"] for e in report["unexpected"]], ["detach", "reroute"])
        self.assertEqual(report["mismatches"].keys(), {"lost", "gained", "after_sha256"})
        self.assertEqual(report["matched"], 0)
        self.assertFalse(report["ok"])

    def test_digest_ignores_order_name_format_but_binds_same_named_instances(self):
        self.sample["changes"].append(DEVICE)
        copy = deepcopy(self.base)
        copy.update(name="Other", format="json")
        copy["parts"].reverse()
        for p in copy["parts"]:
            p["pins"] = dict(reversed(list(p["pins"].items())))
        self.assertEqual(board_digest(copy), board_digest(self.base))
        self.assertTrue(self.run_plan(self.sample, compare(copy, self.swap))["ok"])
        for side in ("before", "after"):
            left, right = deepcopy(self.base), deepcopy(self.swap)
            altered = left if side == "before" else right
            altered["parts"][0]["x"] = 42.125
            report = self.run_plan(self.sample, compare(left, right))
            self.assertEqual(report["matched"], 3)
            self.assertEqual(report["mismatches"].keys(), {side + "_sha256"})
            self.assertFalse(report["ok"])

    def test_ref_reuse_requires_correct_source_and_destination(self):
        left = board(part("U1", {"1": "A"}, uid="a"), part("U2", {"1": "B"}, uid="b"))
        right = board(part("U2", {"1": "A"}, uid="a", device="new"),
                      part("U1", {"1": "B"}, uid="b"))
        result = compare(left, right)
        planned = DEVICE | {"before": "", "after": "new"}
        report = self.run_plan(plan(planned), result)
        self.assertEqual(report["missing"], [planned])
        self.assertEqual(report["unexpected"], [planned | {"before_ref": "U1"}])
        self.assertFalse(report["ok"])

    def test_delimiters_do_not_merge_changes(self):
        left = board(part("U.1", {"2": "N"}), part("U", {"1.2": "N"}))
        right = board(part("U.1", {"2": ""}), part("U", {"1.2": "N"}))
        wrong = move("detach", "U", "1.2", "N", "")
        report = self.run_plan(plan(wrong, lost=1), compare(left, right))
        self.assertFalse(report["ok"])
        self.assertEqual(report["matched"], 0)
        self.assertEqual(report["unexpected"], [move("detach", "U.1", "2", "N", "")])

    def test_empty_pin_differs_from_absent_pin(self):
        changes = [move("pin_added", "J", "5", None, ""),
                   move("pin_removed", "J", "1", "", None),
                   move("attach", "J", "3", "", "A"),
                   move("detach", "J", "2", "A", "")]
        before = board(part("J", {"1": "", "2": "A", "3": "", "4": "A"}))
        after = board(part("J", {"2": "", "3": "A", "4": "A", "5": ""}))
        result = compare(before, after)
        self.assertTrue(self.run_plan(plan(*changes, lost=1, gained=1), result)["ok"])
        for change in (changes[0] | {"before": ""}, changes[1] | {"after": ""},
                       changes[2] | {"before": None}, changes[3] | {"after": None}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_plan(plan(change), result)

    def test_net_candidate_counts_are_evidence(self):
        before = board(part("J", {"1": "A", "2": "A", "3": "A", "4": "B"}))
        after = board(part("J", {"1": "X", "2": "X", "3": "B", "4": "B"}))
        result = compare(before, after)
        candidate = dict(kind="net_candidate", ref="", pin="", before="A", after="X",
                         anchors=2, size_before=3, size_after=2)
        reroute = move("reroute", "J", "3", "A", "B")
        for size, ok in ((3, True), (4, False)):
            data = plan(candidate | {"size_before": size}, reroute, lost=2, gained=1)
            self.assertEqual(self.run_plan(data, result)["ok"], ok)
        for count in (True, 1.0, 3, 0):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.run_plan(plan(candidate | {"anchors": count}), result)

    def test_part_add_remove_and_identity(self):
        before = board(part("R", {"1": ""}, device="A"), part("J", {"1": ""}, uid="old"))
        after = board(part("X", {"1": ""}, device="B"), part("J", {"1": ""}, uid="new"))
        data = plan(dict(kind="part_added", ref="X", pin="", before="", after="B", after_ref="X"),
                    dict(kind="part_removed", ref="R", pin="", before="A", after="", before_ref="R"),
                    dict(kind="identity", ref="J", pin="", before="old", after="new",
                         before_ref="J", after_ref="J"))
        self.assertTrue(self.run_plan(data, compare(before, after))["ok"])

    def test_bad_headers(self):
        for data in (None, [], {}, plan() | {"extra": 42}, plan() | {"changes": {}},
                     plan() | {"version": True}, plan() | {"version": 2},
                     plan(lost=-1), plan(gained=False), plan(gained=0.0), plan(lost="0"),
                     plan() | {"before_sha256": "a" * 64},
                     plan() | {"before_sha256": "a" * 64, "after_sha256": "b"},
                     self.sample | {"before_sha256": "X" * 64}, self.sample | {"after_sha256": None}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.run_plan(data)

    def test_bad_fields_duplicates_and_wildcards(self):
        change = self.sample["changes"][0]
        for invalid in (None, [], {}, change | {"other": "x"}, change | {"kind": "ref_rename"},
                        change | {"kind": []}, change | {"before_ref": ""},
                        change | {"pin": 1}, change | {"pin": " "}, change | {"pin": "*"},
                        change | {"before": "S?A"}, change | {"after": "SCL "},
                        change | {"mate": "1"}, change | {"mate": ""},
                        change | {"after_ref": "X"}, change | {"after": None},
                        change | {"after": "SDA"}, change | {"after": "\udfff"},
                        *({k: v for k, v in change.items() if k != omit} for omit in change)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.run_plan(plan(invalid))
        for second in (change, change | {"after": "INT"}):
            with self.assertRaises(ValueError):
                self.run_plan(plan(change, second))

    def test_damaged_or_duplicate_key_json(self):
        with self.assertRaises(ValueError):
            check_intent(self.result, self.path)
        for raw in (b'\xff', b'{', b'{"version":1,"lost":1,"lost":0,"gained":0,"changes":[]}',
                    b'{"version":1,"lost":0,"gained":0,"changes":[{"kind":"x","kind":"y"}]}',
                    b'{"version":1,"lost":NaN,"gained":0,"changes":[]}', b'[' * 3000):
            self.path.write_bytes(raw)
            with self.subTest(raw=raw[:32]), self.assertRaises(ValueError):
                check_intent(self.result, self.path)

    def test_damaged_result_cannot_hide_review_items(self):
        result = deepcopy(self.result)
        result["issues"][2]["severity"] = "info"
        for damaged in (result, self.result | {"issues": self.result["issues"][:2]},
                        self.result | {"before": {}}, self.result | {"lost": True}):
            with self.assertRaises(ValueError):
                check_intent(damaged, PLAN)


if __name__ == "__main__":
    unittest.main()
