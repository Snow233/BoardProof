"""Offline checks against local fixtures, optionally including two editor exports."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from tools.check_editor import check, main
from tools.verify_reference_editor import check_anchors


PRIVATE = Path(__file__).resolve().parents[1] / ".private" / "eda"


def record(kind, ident, **content):
    return json.dumps(dict(type=kind, id=ident)) + "||" + json.dumps(content) + "|"


def fixture(uid):
    lines = [record("DOCHEAD", "doc", docType="PCB", uuid=uid)]
    # U.A / 1 and U / A.1 would collide in a naive dotted-string key.
    for part, ref, pads in (("left", "U.A", [("1", "SDA"), ("1", "SDA"), ("01", "")]),
                            ("right", "U", [("A.1", "GND")])):
        lines.append(record("COMPONENT", part, attrs={"Designator": ref}))
        for i, (pin, net) in enumerate(pads):
            key = json.dumps(["PAD_NET", part, pin, f"physical{i}"])
            lines.append(record("PAD_NET", key, padNet=net))
    return "\n".join(lines)


class EditorTests(unittest.TestCase):
    def test_anchor_export_rejects_mixed_boards_missing_and_incorrect_readings(self):
        board = {"name":"Main", "parts":[dict(ref="J1", x=10, y=-40), dict(ref="J2", x=26.5, y=0)],
                 "orientation":{"J1":dict(layer_id=1, angle_deg=315), "J2":dict(layer_id=2, angle_deg=90)}}
        row1, row2 = ["J1",10.00000001,-40,1,-45], ["J2",26.5,0,2,450]
        check_anchors(board, {"pcb":"Main", "rows":[row2,row1]})
        for bad in ({"pcb":"Other", "rows":[row1,row2]}, {"pcb":"Main", "rows":[row1]},
                    {"pcb":"Main", "rows":[row1,row2,row1]}, {"pcb":"Main", "rows":None}, {}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_anchors(board, bad)
        for col, value in [(0,"J3"), (1,10.1), (1,None), (2,float("nan")), (3,2), (3,True), (4,315.1)]:
            row = row1.copy()
            row[col] = value
            with self.subTest(column=col, value=value), self.assertRaises(ValueError):
                check_anchors(board, {"pcb":"Main", "rows":[row,row2]})

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.index = self.root / "test.eprj3"
        self.pcb = self.root / "pcb" / "Main.epcb2"
        self.pcb.parent.mkdir()
        self.pcb.write_text(fixture("b1"), encoding="utf-8")
        self.boards = {"b1": {"title": "Main", "uuid": "b1"}}
        self.write_index()
        self.export = self.root / "editor.json"
        self.parts = [dict(ref="U", pads=[["A.1", "GND"]]),
                      dict(ref="U.A", pads=[["01", ""], ["1", "SDA"], ["1", "SDA"]])]
        self.data = dict(ok=True, value=dict(pcb="Main", parts=self.parts), logs=[], durationMs=10)
        self.write(self.data)

    def write_index(self):
        self.index.write_text(json.dumps(dict(profile=dict(pcbs=self.boards))), encoding="utf-8")

    def write(self, data):
        self.export.write_text(json.dumps(data), encoding="utf-8-sig")

    def cli(self, *options):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main([str(self.root), str(self.export), *options])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_project_index_and_directory_are_read_only(self):
        original = {f: f.read_bytes() for f in (self.index, self.pcb, self.export)}
        for project in (self.root, self.index):
            report = check(project, self.export)
            self.assertTrue(report["ok"])
            self.assertEqual(report["preview"], [])
            self.assertEqual(report["project"], report["editor"])
            self.assertEqual(report["project"], dict(pcb="Main", parts=2, pins=3, unassigned=1))
        self.assertEqual(self.cli()[0], 0)
        self.assertEqual(original, {f: f.read_bytes() for f in original})

    def test_multi_board_requires_explicit_selection_and_checks_name(self):
        self.boards["b2"] = {"title": "Second"}
        self.write_index()
        (self.pcb.parent / "Second.epcb2").write_text(fixture("b2"), encoding="utf-8")
        self.assertEqual(self.cli()[0], 2)
        self.assertEqual(self.cli("--pcb", "other")[0], 2)
        for selector in ("b1", "Main"):
            self.assertEqual(self.cli("--pcb", selector)[0], 0)
        for selector in ("b2", "Second"):
            code, out, _ = self.cli("--pcb", selector)
            self.assertEqual(code, 1)
            self.assertIn("Second", out)
            self.assertIn("Main", out)
            self.assertIn("差异引脚 0", out)

    def test_same_net_duplicates_allowed_but_disagreement_fails(self):
        self.parts[1]["pads"].pop()
        self.write(self.data)
        self.assertTrue(check(self.root, self.export)["ok"])
        self.parts[1]["pads"].append(["1", ""])
        self.write(self.data)
        with self.assertRaisesRegex(ValueError, "冲突"):
            check(self.root, self.export)
        self.assertEqual(self.cli()[0], 2)

    def test_swapped_labels_and_ambiguous_endpoints(self):
        self.parts[0]["pads"] = [["A.1", "SDA"]]
        self.parts[1]["pads"] = [["01", ""], ["1", "GND"]]
        self.write(self.data)
        report = check(self.root, self.export)
        self.assertFalse(report["ok"])
        self.assertEqual(report["pin_differences"], 2)
        self.assertIn("'U' 引脚 'A.1'", report["preview"][0])
        self.assertIn("'U.A' 引脚 '1'", report["preview"][1])

    def test_missing_and_extra_even_when_the_counts_match(self):
        first, second = self.parts
        for parts, count in (([second], 1), (self.parts + [dict(ref="Z", pads=[["1", ""]])], 1),
                             ([first | {"ref": "U0"}, second], 2),
                             ([first, second | {"pads": [["1", "SDA"]]}], 1),
                             ([first, second | {"pads": [["1", "SDA"], ["2", ""]]}], 2)):
            with self.subTest(parts=parts):
                self.write(dict(ok=True, value=dict(pcb="Main", parts=parts)))
                result = check(self.root, self.export)
                self.assertFalse(result["ok"])
                self.assertEqual(result["pin_differences"], count)
                self.assertIn("缺失", result["preview"][0])

    def test_empty_string_is_a_real_state_and_case_matters(self):
        self.parts[1]["pads"] = [["01", "GND"], ["1", "sda"]]
        self.write(self.data)
        code, out, _ = self.cli()
        self.assertEqual(code, 1)
        self.assertIn("差异引脚 2", out)
        self.assertIn("工程 ''，编辑器 'GND'", out)

    def test_only_a_short_preview_is_printed(self):
        self.data["logs"] = ["DO NOT ECHO"]
        self.parts[0]["pads"].extend([[str(i), "N"] for i in range(100)])
        self.write(self.data)
        code, out, err = self.cli()
        self.assertEqual(code, 1)
        self.assertIn("差异引脚 100", out)
        self.assertEqual(len(out.splitlines()), 6)
        self.assertNotIn("DO NOT ECHO", out + err)

    def test_incomplete_or_unexpected_envelope(self):
        value = self.data["value"]
        for invalid in (None, [], {}, value, {"value": value}, {"ok": True},
                        self.data | {"ok": 1}, self.data | {"ok": False}, self.data | {"extra": []},
                        self.data | {"logs": "ignored"}, self.data | {"durationMs": False},
                        self.data | {"durationMs": -1}, self.data | {"value": json.dumps(value)},
                        *(dict(ok=True, value=v) for v in (
                            {}, [], dict(pcb="Main"), dict(parts=self.parts), value | {"extra": {}},
                            value | {"pcb": ""}, value | {"pcb": 1}, value | {"parts": []},
                            value | {"parts": {}}, value | {"parts": [None]}))):
            with self.subTest(data=invalid), self.assertRaises(ValueError):
                self.write(invalid)
                check(self.root, self.export)

    def test_invalid_parts_and_pad_pairs(self):
        first, second = self.parts
        for part in (second, {}, {"ref": "U"}, {"pads": []}, first | {"net": "GND"},
                     first | {"ref": ""}, first | {"ref": " U"}, first | {"ref": "U?"},
                     first | {"ref": 42}, first | {"pads": {}}, first | {"pads": []},
                     *(first | {"pads": [pair]} for pair in (
                         [1, "GND"], ["A.1", None], ["A.1", 0], ["A.1", " GND"],
                         ["", "GND"], [None, "GND"], ["A.1"], ["A.1", "GND", "x"], {},
                         "x", ["A.1", "\ud800"], ["A.1", "A\nB"]))):
            with self.subTest(part=part), self.assertRaises(ValueError):
                self.write(dict(ok=True, value=dict(pcb="Main", parts=[part, second])))
                check(self.root, self.export)

    def test_bad_json_and_wrong_project_type(self):
        for project in (self.pcb, self.export):
            with self.assertRaises(ValueError):
                check(project, self.export)
        for raw in (b'{', b'\xff', b'{"ok":false,"ok":true,"value":{}}',
                    b'{"ok":true,"value":{"pcb":"Other","pcb":"Main","parts":[]}}',
                    b'{"ok":true,"value":{},"durationMs":NaN}', b'[' * 3000):
            self.export.write_bytes(raw)
            with self.subTest(raw=raw[:32]):
                code, _, err = self.cli()
                self.assertEqual(code, 2)
                self.assertNotIn("Traceback", err)
        self.export.unlink()
        self.assertEqual(self.cli()[0], 2)

    @unittest.skipUnless(all((PRIVATE / name).exists() for name in
                             ("board-trial", "board-change", "result-open-pads.json",
                              "result-change-pads.json")), "本机没有可选的 JLCEDA Pro 实测样本")
    def test_local_editor_exports_and_cross_check(self):
        for suffix in ("trial", "change"):
            for version in ("open", "change"):
                same = (suffix == "change") == (version == "change")
                result = check(PRIVATE / f"board-{suffix}", PRIVATE / f"result-{version}-pads.json")
                self.assertEqual(result["ok"], same)
                self.assertEqual(result["pin_differences"], 0 if same else 2)
                self.assertEqual(result["editor"]["parts"], 12)
                self.assertEqual(result["editor"]["pins"], 24)
                self.assertEqual(result["editor"]["unassigned"], int(version == "change"))
                if not same:
                    self.assertIn("'C1' 引脚 '1'", result["preview"][0])
                    self.assertIn("'R2' 引脚 '2'", result["preview"][1])


if __name__ == "__main__":
    unittest.main()
