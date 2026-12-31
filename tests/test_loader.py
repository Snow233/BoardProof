"""Read-only ingestion tests. All mandatory cases generate their own fixtures."""
import json
import tempfile
import unittest
from pathlib import Path

from src.loader import load


def record(kind, data=None, ident=None):
    head = {"type": kind}
    if ident is not None:
        head["id"] = ident
    return json.dumps(head) + "||" + (json.dumps(data) if data is not None else "") + "|"


def attr(key, value, uid="chip"):
    return record("ATTR", {"parentId": uid, "key": key, "value": value}, uid + key)


def pad(number, net, element="p", uid="chip"):
    return record("PAD_NET", {"padNet": net}, json.dumps(["PAD_NET", uid, number, element]))


def sample(uid="board"):
    return [
        record("DOCHEAD", {"docType": "FOOTPRINT", "uuid": "fp"}),
        record("META", {"title": "SOT-23"}),
        record("COMPONENT", {"attrs": {"Designator": "SHOULD_NOT_APPEAR"}}, "libc"),
        pad(1, "GHOST", uid="libc"),
        record("DOCHEAD", {"docType": "DEVICE", "uuid": "ic"}),
        record("META", {"title": "model", "attributes": {"Value": "15 kΩ", "Footprint": "fp"}}),
        record("DOCHEAD", {"docType": "PCB", "uuid": uid}),
        record("NET", None, '["NET",""]'),
        pad(1, "D||0"), attr("Designator", "U1"), attr("Device", "ic"),
        record("COMPONENT", {"x": 12, "y": -13.5,
                            "attrs": {"DeviceName": json.dumps({"name": "IC-X"}),
                                      "Unique ID": "not-the-component-id"}}, "chip"),
        pad("2", ""), pad("1", "D||0", "another-pad"),
    ]


def component(pins):
    return {"props": {"Designator": "U1", "DeviceName": '{"name":"Timer"}',
                      "Value": "125 Hz", "FootprintName": {"name": "SO-8"}},
            "pinInfoMap": {n: {"net": net} for n, net in pins.items()}}


class LoaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "pcb").mkdir()

    def json_file(self, data, filename="sample.json"):
        file = self.root / filename
        file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8-sig")
        return file

    def board(self, records, name="Main"):
        file = self.root / "pcb" / (name + ".epcb2")
        # A UTF-8 BOM, Windows line endings, no terminator on final line.
        file.write_bytes(("\ufeff\r\n" + "\r\n".join(records).removesuffix("|")).encode())
        return file

    def index(self, **pcbs):
        return self.json_file({"profile": {"pcbs": {
            key: {"title": name, "uuid": key} for key, name in pcbs.items()
        }}}, "sample.eprj3")

    def test_folders_single_pcb_and_raw_file(self):
        src = self.board(sample())
        before = src.read_bytes()
        idx = self.index(board="Main")
        board = load(self.root)
        self.assertEqual(board["format"], "eprj3")
        self.assertEqual(board["name"], "Main")
        self.assertEqual(board, load(str(idx)))
        self.assertEqual(load(src), {**board, "format": "epcb2"})
        self.assertEqual(board["parts"], [dict(
            ref="U1", uid="chip", x=12.0, y=-13.5, device="IC-X", footprint="SOT-23",
            value="15 kΩ", pins={"1": "D||0", "2": ""})])
        self.assertEqual(before, src.read_bytes())

    def test_placed_attributes_override_library(self):
        placed = [attr("Value", "22 kΩ"), attr("Footprint", "QFN-16")]
        part = load(self.board(sample() + placed))["parts"][0]
        self.assertEqual((part["value"], part["footprint"]), ("22 kΩ", "QFN-16"))

    def test_trace_distinguishes_inherited_and_explicit_values(self):
        # The writer adds a blank first row. DeviceName is on COMPONENT.
        trace = load(self.board(sample()))["trace"]["fields"]["U1"]
        self.assertEqual(trace, dict(uid=[13], ref=[11], device=[13],
                                    footprint=[3, 7, 12], value=[7, 12]))
        placed = [attr("Value", "22 kΩ"), attr("Footprint", "QFN-16")]
        other = load(self.board(sample() + placed))["trace"]["fields"]["U1"]
        self.assertEqual(other["value"], [16])
        self.assertEqual(other["footprint"], [17])
        data = sample()
        data[11] = record("COMPONENT", {}, "chip")
        self.assertEqual(load(self.board(data))["trace"]["fields"]["U1"]["device"], [7, 12])
        data.append(attr("Manufacturer Part", "IC-2"))
        self.assertEqual(load(self.board(data))["trace"]["fields"]["U1"]["device"], [16])

    def test_select_pcb_by_title_or_uuid(self):
        self.index(board="Main", b="控制板")
        self.board(sample())
        self.board(sample("b"), "控制板")
        self.assertEqual(load(self.root, pcb="b"), load(self.root, pcb="控制板"))
        self.assertEqual(load(self.root, pcb="Main")["name"], "Main")
        for selector in (None, "unknown"):
            with self.subTest(pcb=selector), self.assertRaisesRegex(ValueError, "控制板"):
                load(self.root, pcb=selector)

    def test_invalid_index_does_not_guess_files(self):
        self.board(sample())
        with self.assertRaises(ValueError):
            load(self.root)
        for choices in ({}, {"other": "Main"}, {"board": "Main", "b": "Main"},
                        {"board": "wrong"}, {"board": "../outside"}):
            with self.subTest(pcbs=choices), self.assertRaises(ValueError):
                load(self.index(**choices))
        self.index(board="Main")
        self.json_file({}, "copy.eprj3")
        with self.assertRaises(ValueError):
            load(self.root)

    def test_conflicts_or_incomplete_pcb(self):
        variants = (
            sample() + [pad("1", "NEW")],
            sample() + [attr("Designator", "U2")],
            sample() + [record("COMPONENT", {}, "chip")],
            sample() + [pad("1", "SIG", uid="orphan")],
            sample() + [record("DOCHEAD", {"docType": "PCB"})],
            sample() + [record("PAD_NET", {}, '["PAD_NET","chip","3","e3"]')],
            sample() + [record("PAD_NET", {"padNet": ""}, "not-an-array")],
            sample() + [record("COMPONENT", {}, "c2"), attr("Designator", "U1", "c2"),
                        pad("1", "", uid="c2")],
            sample()[:6], sample()[:11], sample() + ["broken||{}|"],
            [r for r in sample() if "PAD_NET" not in r],
            [r for r in sample() if "Designator" not in r],
        )
        for i, records in enumerate(variants):
            with self.subTest(i=i), self.assertRaises(ValueError):
                load(self.board(records))

    def test_native_cli_export_and_subparts(self):
        raw = {"components": {"A": component({"1": "", "2": "S"}),
                              "B": component({"2": "S", "3": "GND"})}}
        expected = {"ref": "U1", "uid": "", "device": "Timer", "footprint": "SO-8",
                    "value": "125 Hz", "x": None, "y": None,
                    "pins": {"1": "", "2": "S", "3": "GND"}}
        for content in (raw, {"ok": True, "value": raw},
                        {"ok": True, "value": json.dumps(raw)}):
            with self.subTest(data=content):
                self.assertEqual(load(self.json_file(content, "out.net")),
                                 dict(name="out", format="jlceda", parts=[expected]))
        raw["components"]["B"] = component({"2": "VCC"})
        with self.assertRaisesRegex(ValueError, "冲突"):
            load(self.json_file(raw))
        raw["components"]["B"] = component({"3": "VCC"})
        raw["components"]["B"]["props"]["Value"] = "5 Hz"
        with self.assertRaisesRegex(ValueError, "冲突"):
            load(self.json_file(raw))

    def test_normalized_and_roundtrip(self):
        file = self.json_file({"projectId": "proto", "parts": [
            {"ref": " J1 ", "pins": {"01": "A", "2": ""}}]})
        board = load(file)
        self.assertEqual(board, {"name": "proto", "format": "json", "parts": [
            dict(ref="J1", uid="", device="", footprint="", value="", x=None, y=None,
                 pins={"01": "A", "2": ""})]})
        self.assertEqual(load(self.json_file(board)), board)
        with self.assertRaises(ValueError):
            load(file, pcb="unused")

    def test_incomplete_or_duplicate_json(self):
        part = {"ref": "Q1", "uid": "q", "pins": {"1": "A"}}
        invalid = [
            {}, [], {"parts": []}, {"parts": [None]}, {"ok": False, "value": {}},
            {"components": {}}, {"components": {"u": component({"1": None})}},
            {"components": {"u": {"props": {"Designator": "U1"}}}},
            {"parts": [part, part]}, {"parts": [part, {**part, "ref": "Q2"}]},
            {"parts": [part], "components": {}},
        ]
        invalid.extend({"parts": [{**part, **patch}]} for patch in (
            {"ref": ""}, {"ref": "U?"}, {"pins": []}, {"pins": {}},
            {"pins": {"1": 0, " 1": 1}}, {"pins": {"": ""}}, {"pins": {"1": None}},
            {"x": float("inf")}, {"y": float("nan")}, {"x": False},
        ))
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(ValueError):
                load(self.json_file(data))
        file = self.root / "duplicate.json"
        file.write_text('{"parts":[{"ref":"U1","pins":{"1":"A","1":"B"}}]}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "重复"):
            load(file)


class LocalOfficialFixture(unittest.TestCase):
    def test_official_project_if_available(self):
        root = Path(__file__).resolve().parents[1]
        fixture = root / ".private/easyeda-eprj3-format-main/example/eprj3-example"
        if not fixture.exists():
            self.skipTest("未提供可选的本机官方样例")
        board = load(fixture)
        self.assertEqual(len(board["parts"]), 12)
        self.assertEqual(sum(len(p["pins"]) for p in board["parts"]), 24)
        self.assertTrue(all(p["device"] and p["footprint"] and p["value"] for p in board["parts"]))
        from src.review import compare
        from tools.check_reference import check
        check(fixture, compare, materials=True)


if __name__ == "__main__":
    unittest.main()
