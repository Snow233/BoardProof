"""Check pure offline lookup helpers without a browser or DOM emulation."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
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
                            for js in ("catalog.js", "navigation.js", "feedback.js", "restore.js", "brief.js"))
        # Pass board data in a quoted JSON string. Test scripts below are fixed.
        program += '\nconst assert = require("node:assert/strict");\n'
        program += 'const fixture = JSON.parse(' + json.dumps(json.dumps(case)) + ');\n'
        program += 'const c = makeCatalog(fixture);\n'
        proc = subprocess.run([NODE, "-"], input=program + checks, capture_output=True,
                              encoding="utf-8", timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr[-1400:])

    def test_filtered_navigation_caps_the_list_and_can_reach_every_entry(self):
        self.check_js({"board": {"parts": []}}, """
            assert.deepEqual(reviewPage(0,0),{start:0,end:0,previous:null,next:null});
            for (const n of [1,99,100,101,118,200,201,10045]) {
              const found = [];
              for(let at=0; at!==null;) {
                const page = reviewPage(n,at);
                assert.equal(page.start,at);
                assert(page.end-page.start<=100 && page.end>page.start);
                for(let k=page.start;k<page.end;k++) {
                  found.push(k);
                  assert.deepEqual(reviewPage(n,k),page);
                }
                if (page.previous!==null) assert.equal(reviewPage(n,page.previous).next,at);
                at=page.next;
              }
              assert.deepEqual(found,Array.from({length:n},(_,k)=>k));
              assert.equal(reviewPage(n,n+1).end,n);
              assert.equal(reviewPage(n,-1).start,0);
            }
        """)

    def test_review_direction_prefers_the_selected_side_only_when_comparable(self):
        self.check_js({"board": {"parts": []}}, """
            for (const previous of ["before","after"]) {
              assert.equal(chooseSide({kind:"swap"},false,previous),previous);
              assert.equal(chooseSide({kind:"approved"},true,previous),"board");
              assert.equal(chooseSide({kind:"part_added"},false,previous),"after");
              assert.equal(chooseSide({kind:"pin_added"},false,previous),"after");
              assert.equal(chooseSide({kind:"pin_removed"},false,previous),"before");
              assert.equal(chooseSide({kind:"part_removed"},false,previous),"before");
              assert.equal(chooseSide({kind:"watch",after:null},false,previous),"before");
              assert.equal(chooseSide({placement:{},after_ref:""},false,previous),"before");
              assert.equal(chooseSide({planned:{}},false,previous),"after");
            }
            assert.equal(chooseSide(null,false),"after");
        """)

    def test_short_screen_reveals_both_switch_and_source_when_they_fit(self):
        self.check_js({"board": {"parts": []}}, """
            assert.equal(fitEvidence(40,610,720),0);
            assert.equal(fitEvidence(332,902,720),192);
            assert.equal(fitEvidence(-110,540,720),-120);
            assert.equal(fitEvidence(10,710,720),0);
            assert.equal(fitEvidence(0,710,720),null);
        """)

    def test_evidence_scroll_handles_stacked_columns_and_mobile_reading_order(self):
        self.check_js({"board": {"parts": []}}, """
            const moves = [];
            const window = {innerHeight:720, scrollBy:(x,y)=>moves.push(y)};
            let map, evidence;
            const detail = {getBoundingClientRect:()=>evidence, scrollIntoView:opts=>moves.push(opts.block)};
            const title = {closest:()=>({getBoundingClientRect:()=>map})};
            const byId = id=>({detail,mapTitle:title})[id];
            map={top:220,bottom:580};
            evidence={top:164,bottom:699,height:535};
            revealEvidence();
            assert.deepEqual(moves,[]);
            evidence={top:164,bottom:765,height:601};
            revealEvidence();
            assert.deepEqual(moves,[55]);
            map={top:843,bottom:1190};
            revealEvidence(true);
            assert.deepEqual(moves,[55]);
            revealEvidence();
            assert.equal(moves.pop(),"nearest");
            evidence={top:-90,bottom:749,height:839};
            revealEvidence();
            assert.equal(moves.pop(),"start");
            evidence={top:25,bottom:420,height:395};
            revealEvidence();
            assert.deepEqual(moves,[55]);
        """)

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

    def test_sync_filters_peer_deltas_and_limited_handoff_are_consistent(self):
        self.check_js(self.case("--sync", "@schematic.net", "@rename"), """
            const r = fixture.result, q = r.sync_review;
            const rows = (group,pair=null)=>r.issues.filter(i=>inReviewGroup(i,group,pair));
            assert.equal(rows("all").length,37);
            assert.equal(rows("priority").length,14);
            assert.equal(rows("change").length,35);
            assert.equal(rows("review").length,2);
            assert.equal(rows("same_members").length,23);
            assert.deepEqual(rows("priority").concat(rows("same_members")),r.issues);
            for(const pair of q.groups) assert.equal(rows("same_members",pair).length,pair.pins);
            assert.deepEqual(rows("same_members",{before:"GND",after:"GND"}),[]);
            const j = rows("priority").find(i=>i.ref==="J1" && i.pin==="3");
            const entry = selectionFor(j,c,"对端位号变了吗？");
            const packet = reviewPacket(r,[entry]);
            assert.deepEqual(packet.summary.sync_review,{priority:14,same_members:23,groups:6});
            assert.deepEqual(packet.evidence[0].sync_hint.removed,["R1.1"]);
            assert.deepEqual(packet.evidence[0].sync_hint.added,["R11.1"]);
            assert(packet.reply_template[0][1].includes("同网减少 1，新增 1"));
            assert(!JSON.stringify(packet).includes("GND_SYS"));
            const text = briefText(r,[entry]);
            assert.equal(restoreReview(text,r,c,r.issues).rows.size,1);
            assert.throws(()=>restoreReview(text.replaceAll("R11.1","R12.1"),r,c,r.issues),/E01/);
        """)

    def test_shown_peer_changes_match_full_pin_memberships_in_both_directions(self):
        for example in ("broken", "swap", "rename"):
            self.check_js(self.case("--sync", "@schematic.net", "@"+example), """
                for (const item of fixture.result.issues.filter(i=>i.pin)) {
                  for (const [side,count,sample] of [["before","lost","removed"],["after","gained","added"]]) {
                    const peers = (c[side].nets.get(item[side]) || [])
                      .filter(p=>p.ref!==item.ref || p.pin!==item.pin);
                    const changed = syncPeerChanges(c,item,side,peers).map(p=>endpoint(p.ref,p.pin));
                    assert.equal(changed.length,item.sync_hint[count]);
                    assert(item.sync_hint[sample].every(label=>changed.includes(label)));
                  }
                }
            """)

    def test_placement_review_includes_delta_but_no_unselected_positions(self):
        case = self.case("@base", "@shift", "--placement", "J1", "--placement", "J2")
        self.check_js(case, """
            const r = fixture.result, item = r.issues[0];
            const row = selectionFor(item,c,"复查外壳开孔");
            const md = briefText(r,[row]);
            const quote = reviewPacket(r,[row]).reply_template[0][1];
            assert.deepEqual(row.fact.placement.flags,["moved","rotated","flipped"]);
            assert.deepEqual(briefSummary(r).placement,{checked:2,unchanged:1});
            for(const text of ["2.54 mm","顶面","底面"]) assert(quote.includes(text));
            assert(quote.includes("Main.epcb2#17"));
            assert(!md.includes("J2"));
            assert.equal(restoreReview(md,r,c,r.issues).rows.size,1);
            item.placement.after.angle_deg = 180;
            assert.throws(()=>restoreReview(md,r,c,r.issues),/E01/);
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

    def test_quotes_distinguish_absent_part_blank_model_and_missing_network(self):
        self.check_js(self.case("--sync", "@schematic.net", "@rename"), """
            const r = fixture.result;
            const rows = [r.issues[0], r.issues[1], probeFor(c,"before",{net:"SDA"}),
              probeFor(c,"after",{net:"GND_SYS"})].map(i=>selectionFor(i,c));
            const packet = reviewPacket(r,rows);
            const quotes = packet.reply_template.map(([,quote])=>quote);
            assert(quotes[0].includes('→ 无此器件'),quotes[0]);
            assert(quotes[1].includes('无此器件 → "PU-472"'),quotes[1]);
            assert(quotes[1].includes("PCB Main.epcb2#53,54"),quotes[1]);
            assert(quotes[2].includes('"SDA" · 4 个端点 → 无同名网络'),quotes[2]);
            assert(quotes[3].includes('无同名网络 → "GND_SYS" · 8 个端点'),quotes[3]);
            const blank = {...r.issues[1], after:"", unmatched_pins:undefined};
            assert(reviewPacket(r,[selectionFor(blank,c)]).reply_template[0][1].includes("无此器件 → 未填写"));
            assert.equal(restoreReview(briefText(r,rows),r,c,r.issues).rows.size,4);
            const previous = priorQuestions(packet);
            assert(previous.reply_template[1][1].includes('未填写 → "PU-472"'));
            assert(previous.reply_template[2][1].includes('"SDA" → "SDA"'));
            const old = data=>"```json\\n"+briefJSON(data)+"\\n```";
            const migrated = restoreReview(old(previous),r,c,r.issues);
            assert(migrated.updated);
            assert.equal(briefText(r,migrated.rows.values()),briefText(r,rows));
            const priorReplies = previous.reply_template.map(([id,quote])=>
              ({id,quote,task:"回查图纸",step:"复核位号与引脚"}));
            const feedback = old({summary:packet.summary,evidence:packet.evidence,replies:priorReplies});
            assert.throws(()=>restoreReview(feedback,r,c,r.issues),/原始 HTML/);
            previous.reply_template[0] = packet.reply_template[0];
            assert.throws(()=>restoreReview(old(previous),r,c,r.issues),/Markdown/);
            previous.reply_template[1][1] += "修改";
            assert.throws(()=>restoreReview(old(previous),r,c,r.issues),/Markdown/);
            const reply = packet.reply_template.map(([id,q])=>[id,q,"回查图纸","核对位号"]);
            assert(checkReply(packet,JSON.stringify(reply)).ok);
            reply[1][1] = reply[1][1].replace("无此器件","未填写");
            assert(!checkReply(packet,JSON.stringify(reply)).ok);
        """)

    def test_nc_handoff_distinguishes_missing_parts_pins_and_unassigned_pins(self):
        with tempfile.TemporaryDirectory() as directory:
            nc = Path(directory) / "pins.csv"
            nc.write_text("ref,pin,uid,reason\nJ1,4,connector-1,未接线\n"
                          "J1,5,connector-1,不存在的引脚\nJ2,4,connector-2,不存在的器件\n", encoding="utf-8")
            case = self.case("@spare.json","--lint","--nc",str(nc))
        self.check_js(case, """
            const r = fixture.result, nc = r.lint.nc;
            const items = r.lint.findings.filter(i=>i.rule.endsWith("/stale-nc")).map(i=>({
              ...i,kind:"stale-nc",label:"NC 清单失效",record:nc.stale.find(a=>a.ref===i.ref),board:i.net
            }));
            items.push({...nc.accepted[0],kind:"approved",record:nc.accepted[0],label:"已确认 NC",board:""});
            const rows = items.map(i=>selectionFor(i,c)), packet = reviewPacket(r,rows);
            const quote = ref=>packet.reply_template.find(([,q])=>q.includes(ref))[1];
            assert(quote("J1.4").includes("空网"));
            assert(quote("J1.5").includes("无此脚"),quote("J1.5"));
            assert(quote("J2.4").includes("无此器件"),quote("J2.4"));
            assert(!quote("J1.5").includes("空网"));
            assert(!quote("J2.4").includes("空网"));
            assert.equal(restoreReview(briefText(r,rows),r,c,items).rows.size,3);
            const previous = priorQuestions(packet);
            assert(previous.evidence.every(row=>row.net==="" && !row.missing_part));
            const old = "```json\\n"+briefJSON(previous)+"\\n```";
            const migrated = restoreReview(old,r,c,items);
            assert(migrated.updated);
            assert.equal(briefText(r,migrated.rows.values()),briefText(r,rows));
            for (const [key,selection] of migrated.rows) assert.equal(key,JSON.stringify(selection.fact));
        """)

    def test_checked_feedback_requires_exact_id_quote_action_and_step(self):
        self.check_js(self.case("@base", "@swap", "--intent", "@swap-plan.csv"), r"""
            const result = fixture.result;
            const entries = result.issues.slice(0,3).map(i=>({fact:briefRecord(i,c),note:"核实脚序"}));
            const packet = reviewPacket(result,entries);
            const correct = packet.reply_template.map(([id,quote])=>[id,quote,"核对手册","对照引脚表"]);
            const check = rows=>checkReply(packet,JSON.stringify(rows));
            assert(check(correct).ok);
            assert(check([...correct].reverse()).ok);
            assert(checkReply(packet,"```json\n"+JSON.stringify(correct)+"\n```").ok);
            assert(!check(packet.reply_template).ok);
            const [a,b,d] = correct;
            assert(d[1].includes('"TS-06A" → "TS-06B"'));
            assert(d[1].includes("Main.epcb2#39"));
            for (const bad of [
              [], [a,b], [a,b,b], [a,b,d,d], [a,b,["E99",...d.slice(1)]],
              [a,b,[d[0],d[1].replace("06A","06X"),...d.slice(2)]],
              [a,b,[d[0],a[1],...d.slice(2)]], [a,b,[d[0],d[1],"批准","放行"]],
              [a,b,[...d,"extra"]], [a,b,[...d.slice(0,3),"\u202e检查"]],
              [a,b,[...d.slice(0,3),"x".repeat(501)]], [a,b,null], [a,b,42], {}, null
            ]) {
              const response = check(bad);
              assert(!response.ok && response.errors.length>0);
              assert.deepEqual(response.items,[]);
            }
            assert(!checkReply(packet,"给出回复 "+JSON.stringify(correct)).ok);
            assert(!checkReply(packet," ".repeat(1048577)).ok);
            entries[0].note = "问题变了";
            assert(!checkReply(reviewPacket(result,entries), JSON.stringify(correct)).ok);
            const markdown = briefJSON({step:"</script> \u202e ```"});
            assert(!markdown.includes("<") && !markdown.includes("`") && !markdown.includes("\u202e"));
        """)

    def test_ordering_codes_are_searchable_but_handoff_is_selective(self):
        case = self.case("@base", "@swap")
        for part in case["after"]["parts"]:
            if part["ref"] == "U2":
                part.update(manufacturer="Example Maker", manufacturer_part="Example-X2",
                            supplier="Private Channel", supplier_part="Code007", add_into_bom="yes")
        self.check_js(case, """
            for(const name of ["Code007","example-x2","Example Maker","Private Channel"]) {
              assert.equal(findRecords(c.after,name,"part")[0].name,"U2");
            }
            const r = fixture.result;
            const items = [r.issues[0],probeFor(c,"after",{ref:"U2",pin:"2"}),probeFor(c,"after",{ref:"U2"})];
            const text = briefText(r,items.map(i=>selectionFor(i,c)));
            for(const token of ["Code007","Example-X2","Example Maker","Private Channel"]) assert(!text.includes(token));
            const change = {kind:"supplier_part",ref:"U2",label:"供应商料号变化",before:"Code006",after:"Code007"};
            const selected = briefText(r,[selectionFor(change,c)]);
            assert(selected.includes("Code007"));
            assert(!selected.includes("Private Channel"));
        """)

    def test_reply_quote_binds_actual_plan_and_board_identity(self):
        self.check_js(self.case("@base", "@base", "--intent", "@swap-plan.csv"), """
            const result = fixture.result;
            const planned = result.intent.missing[0];
            const fact = briefRecord({...planned,planned,approval:"missing"},c);
            const q = reviewPacket(result,[{fact}]).reply_template[0][1];
            assert(q.includes('计划 "SDA" → "SCL"'));
            assert(q.includes('实测 "SDA" → "SDA"'));
            assert(q.includes("swap-plan.csv#2"));
        """)
        self.check_js(self.case("@spare-wired.json", "--lint", "--nc", "@spare-nc.csv"), """
            const result = fixture.result;
            const fact = briefRecord({...result.lint.findings[0],board:"+3V3"},c);
            const packet = reviewPacket(result,[{fact}]);
            assert.equal(packet.summary.board.length,12);
            const [id,q] = packet.reply_template[0];
            assert(q.includes("J1.4") && q.includes("+3V3"));
            result.lint.board.sha256 = "a".repeat(64);
            assert.notEqual(q,reviewPacket(result,[{fact}]).reply_template[0][1]);
        """)

    def test_feedback_exposes_only_selected_fact_and_short_marker(self):
        self.check_js(self.case("@base", "@swap", "--watch", "J1"), """
            const result = fixture.result;
            const record = {...result.watch.rows[0],ref:"J1",kind:"watch",label:"接口追踪"};
            const packet = reviewPacket(result,[{fact:briefRecord(record,c)}]);
            const quote = packet.reply_template[0][1];
            assert(quote.includes("J1.3") && quote.includes("U2.1") && quote.includes("U2.2"));
            for (const token of ["TS-06A", "TS-06B", "J1.4", "SCL", "R11",result.before.sha256]) {
              assert(!JSON.stringify(packet).includes(token),token);
            }
        """)

    def test_restore_selected_issues_trackers_probes_and_feedback(self):
        self.check_js(self.case("@base", "@swap", "--watch", "J1", "--intent", "@swap-plan.csv"), r"""
            const r = fixture.result, s = r.watch;
            const items = [r.issues[2],r.issues[0],watchIssue(s,s.rows[0]),
              probeFor(c,"after",{ref:"R11",pin:"1"}),probeFor(c,"before",{ref:"U2"}),
              probeFor(c,"after",{net:"SDA"}),null];
            const rows = items.map((item,n)=>selectionFor(item,c,"检查 "+n+" <script> ```"));
            const md = briefText(r,rows), restored = restoreReview(md.replaceAll("\n","\r\n"), r,c,r.issues);
            assert.equal(restored.rows.size,items.length);
            assert.equal(briefText(r,restored.rows.values()),md);
            assert.equal(Array.from(restored.rows.values())[0].item,r.issues[2]);
            const packet = reviewPacket(r,rows);
            const responses = packet.reply_template.map(([id,quote])=>({id,quote,task:"核对手册",step:"核对型号和原图"}));
            const saved = data=>"```json\n"+briefJSON({summary:packet.summary,evidence:packet.evidence,replies:data})+"\n```";
            const feedback = restoreReview(saved(responses),r,c,r.issues);
            assert(checkReply(packet,feedback.reply).ok);
            assert.throws(()=>restoreReview(saved(responses.slice(1)),r,c,r.issues),/回复/);
            assert.throws(()=>restoreReview(saved(responses).replace("核对手册","同意放行"),r,c,r.issues),/回复/);
        """)

    def test_export_limits_use_bytes_and_escaped_markdown_replies_can_reopen(self):
        self.check_js(self.case("@base", "@shift", "--placement", "J1"), r"""
            const r = fixture.result;
            assert.equal(reviewBytes("查"),3);
            assert.equal(reviewBytes("a".repeat(maxReviewBytes-3)+"查"),maxReviewBytes);
            const tooBig = briefText(r,[selectionFor(r.issues[0],c,"问".repeat(1400000))]);
            assert(tooBig.length<maxReviewBytes);
            assert(reviewBytes(tooBig)>maxReviewBytes);
            // No DOM is provided. An oversized download must stop before a
            // browser element could be created or the workbench port used.
            saveDocument("BoardProof-Review.md",tooBig);
            const issues = Array.from({length:400},(_,n)=>({...r.issues[0],ref:"P"+n}));
            const rows = issues.map(i=>selectionFor(i,c));
            const packet = reviewPacket(r,rows);
            const longAnswers = packet.reply_template.map(([id,q])=>[id,q,"核实实物","<".repeat(490)]);
            assert(briefJSON(longAnswers).length>maxReplyLength);
            const checked = checkReply(packet,JSON.stringify(longAnswers));
            assert(checked.ok);
            const saved = feedbackText({summary:packet.summary,evidence:packet.evidence,replies:checked.items});
            assert(reviewBytes(saved)<maxReviewBytes);
            const reopened = restoreReview(saved,r,c,issues);
            assert.equal(reopened.rows.size,400);
            assert(checkReply(packet,reopened.reply).ok);
            assert.deepEqual(JSON.parse(reopened.reply),longAnswers);
            assert(!saved.includes("<".repeat(10)));
        """)

    def test_restore_rejects_wrong_board_missing_item_changed_lines_and_bad_templates(self):
        self.check_js(self.case("@base", "@swap", "--intent", "@swap-plan.csv"), r"""
            const r = fixture.result;
            const rows = r.issues.map(i=>selectionFor(i,c));
            const md = briefText(r,rows);
            const restored = (text,issues=r.issues)=>restoreReview(text,r,c,issues);
            assert.throws(()=>restored(""),/Markdown/);
            assert.throws(()=>restored(md.replace('"E02"','"E01"')),/Markdown/);
            assert.throws(()=>restored(md.replace("TS-06A","TS-06X")),/E03/);
            assert.throws(()=>restored(md.replace("Main.epcb2","Other.epcb2")),/E01/);
            assert.throws(()=>restored(md.replace('"reply_template"','"anything_else"')),/Markdown/);
            assert.throws(()=>restored(md,r.issues.slice(0,3)),/E04/);
            assert.throws(()=>restored(briefText(r,[rows[0],rows[0]])),/重复/);
            assert.throws(()=>restored(md.replace('"summary": {','"summary": {}, "summary": {')),/Markdown/);
            assert.throws(()=>restored(md.replace('"summary": {','"__proto__": {}, "summary": {')),/Markdown/);
            const copy = JSON.parse(JSON.stringify(r));
            copy.after.sha256 = copy.before.sha256;
            assert.throws(()=>restoreReview(md,copy,c,r.issues),/板数据/);
            assert.equal(briefText(r,restored(md).rows.values()),md);
        """)

    def test_restore_rejects_equal_counts_after_changing_checked_parts_or_watch(self):
        def build(watch, second, *options):
            return self.case("@base", "@shift", "--placement", "J1", "--placement", second,
                             "--watch", watch, *options)
        case = build("J1", "J2")
        case["other"] = [build("J2","J2"), build("J1","C1"), build("J1","J2","--impact")]
        self.check_js(case, """
            const r = fixture.result, rows = [selectionFor(r.issues[0],c,"检查开孔")];
            const md = briefText(r,rows), packet = reviewPacket(r,rows);
            const reply = JSON.stringify(packet.reply_template.map(([id,q])=>[id,q,"核实实物","核查安装孔"]));
            assert(checkReply(packet,reply).ok);
            assert(!md.includes("J2"));
            assert.equal(restoreReview(md,r,c,r.issues).rows.size,1);
            for (const [j,alt] of fixture.other.entries()) {
              const other = alt.result;
              assert.deepEqual(r.issues,other.issues);
              assert.throws(()=>restoreReview(md,other,makeCatalog(alt),other.issues),
                            j<2 ? /检查范围不同/ : /检查选项不同.*网络影响/);
              assert(!checkReply(reviewPacket(other,rows),reply).ok);
            }
            const legacy = briefText({...r,review_scope:undefined},rows);
            assert.throws(()=>restoreReview(legacy,r,c,r.issues),/原始 HTML/);
            const wrong = {...r,review_scope:{...r.review_scope,boards_sha256:"0".repeat(64)}};
            assert.throws(()=>restoreReview(md,wrong,c,r.issues),/板数据不符/);
        """)

    def test_restore_lint_and_missing_plan_record(self):
        self.check_js(self.case("@spare-wired.json", "--lint", "--nc", "@spare-nc.csv"), """
            const r = fixture.result;
            const warning = {...r.lint.findings[0],record:r.lint.nc.stale[0],board:"+3V3",kind:"stale-nc",label:"NC 清单失效"};
            const md = briefText(r,[selectionFor(warning,c),selectionFor(probeFor(c,"board",{ref:"J1",pin:"4"}),c)]);
            assert.equal(restoreReview(md,r,c,[warning]).rows.size,2);
            assert.throws(()=>restoreReview(md,r,c,[{...warning,board:""}]),/E01/);
        """)
        self.check_js(self.case("@base", "@base", "--intent", "@swap-plan.csv"), """
            const r = fixture.result, planned = r.intent.missing[0];
            const missing = {...planned,planned,approval:"missing"};
            const md = briefText(r,[selectionFor(missing,c)]);
            assert.equal(restoreReview(md,r,c,[missing]).rows.size,1);
            assert.throws(()=>restoreReview(md,r,c,[]),/E01/);
        """)
