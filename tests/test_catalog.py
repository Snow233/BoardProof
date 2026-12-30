"""Check pure offline lookup helpers without a browser or DOM emulation."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from src.loader import load
from src.review import _align


ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "可选的离线检索单测需要本机 Node.js")
class CatalogTests(unittest.TestCase):
    def check_js(self, case, checks):
        program = (ROOT / "src" / "catalog.js").read_text(encoding="utf-8")
        # Pass board data in a quoted JSON string. Test scripts below are fixed.
        program += '\nconst assert = require("node:assert/strict");\n'
        program += 'const c = makeCatalog(JSON.parse(' + json.dumps(json.dumps(case)) + '));\n'
        proc = subprocess.run([NODE, "-"], input=program + checks, capture_output=True,
                              encoding="utf-8", timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr[-1400:])

    def test_lookup_renamed_part_and_pin_record_in_both_directions(self):
        case = {"before": load(ROOT / "examples/base"), "after": load(ROOT / "examples/swap"),
                "result": {}}
        self.check_js(case, """
            const pin = findRecords(c.after,"r11.1")[0];
            assert.equal(pin.kind,"pin");
            assert.equal(probeFor(c,"after",pin).before_ref,"R1");
            assert.equal(probeFor(c,"before",{ref:"R1"}).after_ref,"R11");
            assert.deepEqual(pinLines(c.after,pin.ref,pin.pin).lines,[51]);
            assert.equal(findRecords(c.after,"sda","net")[0].hint,"4 个引脚");
            assert.equal(findRecords(c.after,"TS-06B","part")[0].ref,"U2");
            assert.equal(findRecords(c.before,"TS-06B","part").length,0);
            assert.equal(probeFor(c,"before",{ref:"U2",pin:"1"}).after,"SCL");
        """)

    def test_dotted_names_unassigned_pins_and_nonexistent_pins_are_distinct(self):
        parts = [{"ref": "U.1", "uid": "a", "pins": {"2": "A", "__proto__": "X"}},
                 {"ref": "U", "uid": "b", "pins": {"1.2": "", "3": "B"}}]
        case = {"before": {"parts": parts}, "after": {"parts": [parts[0], dict(parts[1], pins={"3": "C"})]},
                "result": {}}
        self.check_js(case, """
            const hits = findRecords(c.before,"u.1.2");
            assert.equal(hits.length,2);
            assert.notEqual(hits[0].name,hits[1].name);
            const i = probeFor(c,"before",hits[1]);
            assert.equal(i.before,"");
            assert.equal(i.after,null);
            assert.equal(probeFor(c,"before",{ref:"U.1",pin:"__proto__"}).after,"X");
            assert.equal(probeFor(c,"after",{ref:"U",pin:"toString"}).after,null);
            assert.equal(probeFor(c,"after",{net:"C"}).before,null);
        """)

    def test_ref_reuse_and_sync_agree_with_python_alignment(self):
        def make(parts):
            return {"parts": [{"ref": r, "uid": uid, "pins": {"1": "GND"}} for r, uid in parts]}
        a = make([("R1", "a"), ("R2", "b"), ("J1", ""), ("J2", "j")])
        b = make([("R1", "b"), ("R2", "a"), ("J1", ""), ("J3", "k")])
        for sync in (True, False):
            mapping = _align(a, b, by_ref=sync)[2]
            self.check_js({"before": a, "after": b, "result": {"sync": sync}}, """
                assert.deepEqual(Object.fromEntries(c.forward), %s);
                for(const [old,next] of c.forward) assert.equal(c.reverse.get(next),old);
                assert.equal(probeFor(c,"before",{ref:"J2",pin:"1"}).after,null);
            """ % json.dumps(mapping))

    def test_large_ground_plane_and_parts_without_coordinates_are_not_truncated(self):
        board = {"parts": [{"ref": f"R{n}", "pins": {"1": "GND"}} for n in range(2201)]}
        self.check_js({"board": board}, """
            assert.equal(findRecords(c.board,"","part").length,2201);
            assert.equal(findRecords(c.board,"R2200.1")[0].ref,"R2200");
            assert.equal(c.board.nets.get("GND").length,2201);
            assert.equal(probeFor(c,"board",{ref:"R2200",pin:"1"}).board,"GND");
        """)
