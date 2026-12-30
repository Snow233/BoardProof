"""Check pure offline lookup helpers without a browser or DOM emulation."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

import boardproof
from src.loader import load
from src.review import _align


ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "可选的离线检索单测需要本机 Node.js")
class CatalogTests(unittest.TestCase):
    def check_js(self, case, checks):
        program = "\n".join((ROOT / "src" / js).read_text(encoding="utf-8")
                            for js in ("catalog.js", "brief.js"))
        # Pass board data in a quoted JSON string. Test scripts below are fixed.
        program += '\nconst assert = require("node:assert/strict");\n'
        program += 'const fixture = JSON.parse(' + json.dumps(json.dumps(case)) + ');\n'
        program += 'const c = makeCatalog(fixture);\n'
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

    def case(self, *args):
        paths = [str(ROOT / "examples" / f[1:]) if f.startswith("@") else f for f in args]
        return boardproof._cases(boardproof._arguments(paths)[1])[0]

    def test_packet_excludes_unselected_issues_board_data_and_hidden_design_fields(self):
        case = self.case("@base", "@swap", "--intent", "@swap-plan.csv")
        case["before"]["parts"][0]["device"] = "PRIVATE_DATA"
        case["title"] = "DO_NOT_INCLUDE"
        self.check_js(case, r"""
            const result = fixture.result;
            const device = result.issues.find(i=>i.kind==="device");
            const fact = briefRecord(device,c);
            const text = briefText(result,[{fact,note:"问```\n<img>\u202e"}]);
            for (const secret of ["DO_NOT_INCLUDE","PRIVATE_DATA","SDA","SCL","R11","<img>","\u202e"]) {
              assert(!text.includes(secret),secret);
            }
            assert.equal(text.split("```").length,3);
            const payload = JSON.parse(text.split("```json\n")[1].split("\n```")[0]);
            assert.equal(payload.evidence.length,1);
            const row = payload.evidence[0];
            assert.equal(row.id,"E01");
            assert.equal(row.approval,"unexpected");
            assert.equal(row.question,"问```\n<img>\u202e");
            assert.deepEqual(row.after_source.lines,[39]);
            assert.equal(payload.summary.intent.ok,false);
            assert.equal(payload.summary.intent.matched,2);
        """)

    def test_packet_distinguishes_expected_from_observed_and_retains_csv_position(self):
        self.check_js(self.case("@base", "@base", "--intent", "@swap-plan.csv"), """
            const planned = fixture.result.intent.missing[0];
            const fact = briefRecord({...planned,planned,approval:"missing"},c);
            assert.equal(fact.expected.after,"SCL");
            assert.equal(fact.observed.after.value,"SDA");
            assert.deepEqual(fact.after_source.lines,[33]);
            assert.deepEqual(fact.plan_source.lines,[2]);
        """)

    def test_packet_preserves_nc_and_sync_context_and_avoids_whole_net_exports(self):
        self.check_js(self.case("@spare-wired.json", "--lint", "--nc", "@spare-nc.csv"), """
            const lint = fixture.result.lint;
            const fact = briefRecord({...lint.findings[0],record:lint.nc.stale[0],board:"+3V3"},c);
            assert.equal(fact.net,"+3V3");
            assert.equal(fact.reason,lint.nc.stale[0].reason);
            assert.equal(briefSummary(fixture.result).stale_nc,1);
        """)
        self.check_js(self.case("--sync", "@schematic.net", "@broken"), """
            const fact = briefRecord(probeFor(c,"after",{ref:"J1",pin:"5"}),c);
            assert.equal(fact.before.net,"ALERT");
            assert.equal(fact.after.net,"+3V3");
            assert.equal(fact.after.others,9);
            assert.deepEqual(fact.after.source.lines,[16]);
            assert(!JSON.stringify(fact).includes("C1"));
            assert.equal(briefSummary(fixture.result).sync.different,2);
        """)
