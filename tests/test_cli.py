"""End-to-end CLI checks. All outputs and write-protection targets are disposable."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
BASE = EXAMPLES / "base"
SWAP = EXAMPLES / "swap"


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.html = self.work / "build" / "审查.html"
        self.data = self.work / "build" / "审查.json"
        self.markdown = self.work / "build" / "审查.md"
        self.sarif = self.work / "build" / "审查.sarif"

    def cli(self, *args, status=0):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", ROOT / "boardproof.py", *args],
                              cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        if status == 2:
            self.assertTrue(proc.stderr)
        return proc.stdout

    def result(self):
        return json.loads(self.data.read_text(encoding="utf-8"))

    def test_reports_created_and_refreshed(self):
        flags = ("--html", self.html, "--json", self.data)
        self.cli(BASE, SWAP, *flags)
        self.assertEqual(self.result()["changed_pins"], 2)
        self.assertIn("BoardProof", self.html.read_text(encoding="utf-8"))
        self.cli(BASE, EXAMPLES / "broken", "--strict", *flags, status=1)
        self.assertEqual([i["kind"] for i in self.result()["issues"]], ["detach", "reroute"])
        self.assertEqual(set(self.html.parent.iterdir()), {self.html, self.data})

    def test_sarif_output_is_refreshable_and_contains_findings(self):
        sarif = self.work / "build" / "review.sarif"
        self.cli(BASE, SWAP, "--sarif", sarif)
        report = json.loads(sarif.read_text(encoding="utf-8"))
        self.assertEqual(report["version"], "2.1.0")
        self.assertTrue(any(item["ruleId"] == "boardproof/swap"
                            for item in report["runs"][0]["results"]))
        self.cli(BASE, EXAMPLES / "broken", "--sarif", sarif)
        self.assertTrue(sarif.is_file())

    def test_sarif_collision_is_rejected(self):
        sarif = self.work / "build" / "report.sarif"
        self.cli(BASE, SWAP, "--json", sarif, "--sarif", sarif, status=2)

    def test_markdown_summary_is_refreshable_and_contains_evidence(self):
        self.cli(BASE, SWAP, "--markdown", self.markdown)
        text = self.markdown.read_text(encoding="utf-8")
        self.assertIn("# BoardProof 审查摘要", text)
        self.assertIn("引脚互换", text)
        self.assertIn("旧 `Main.epcb2#33`", text)
        self.cli(BASE, EXAMPLES / "broken", "--impact", "--markdown", self.markdown)
        self.assertIn("全板网络影响", self.markdown.read_text(encoding="utf-8"))

    def test_markdown_collision_is_rejected(self):
        markdown = self.work / "build" / "report.md"
        self.cli(BASE, SWAP, "--json", markdown, "--markdown", markdown, status=2)

    def test_single_board_lint_and_strict_outputs(self):
        self.cli(BASE, "--lint", "--json", self.data)
        report = self.result()
        self.assertEqual(report["lint"]["version"], 1)
        self.assertEqual(report["lint"]["findings"], [])

        output = self.cli(EXAMPLES / "broken", "--lint", "--details", "--json", self.data)
        report = self.result()
        self.assertTrue(report["lint"]["findings"])
        self.assertIn("静态检查", output)
        self.assertIn("unassigned-pin", output)
        self.cli(EXAMPLES / "broken", "--lint", "--sarif", self.sarif)
        broken_sarif = json.loads(self.sarif.read_text(encoding="utf-8"))
        broken_result = next(item for item in broken_sarif["runs"][0]["results"]
                             if item["ruleId"] == "boardproof/lint/unassigned-pin")
        self.assertEqual(broken_result["locations"][0]["physicalLocation"]["region"]["startLine"], 75)

        singleton = self.work / "singleton.json"
        singleton.write_text(json.dumps({"name": "singleton", "parts": [
            {"ref": "J1", "uid": "j1", "pins": {"1": "TEST_POINT"}}
        ]}), encoding="utf-8")
        output = self.cli(singleton, "--lint", "--lint-strict", "--details",
                          "--json", self.data, "--sarif", self.sarif,
                          "--markdown", self.markdown, status=1)
        report = self.result()
        self.assertTrue(report["lint"]["findings"])
        self.assertIn("singleton-net", output)
        sarif = json.loads(self.sarif.read_text(encoding="utf-8"))
        rules = {item["ruleId"] for item in sarif["runs"][0]["results"]}
        self.assertIn("boardproof/lint/singleton-net", rules)
        self.assertIn("静态检查", self.markdown.read_text(encoding="utf-8"))
        self.assertIn("singleton-net", self.markdown.read_text(encoding="utf-8"))

    def test_network_level_diagnostics_retain_pcb_evidence_and_strict_status(self):
        lines = (BASE / "pcb" / "Main.epcb2").read_text(encoding="utf-8").splitlines(True)
        pcb = self.work / "Main.epcb2"
        for net, rule, status in [("NC", "shared-nc-net", 1), ("LOCAL", "local-net", 0)]:
            with self.subTest(net=net):
                modified = lines.copy()
                modified[74] = lines[74].replace("+3V3", net)
                modified[75] = lines[75].replace("GND", net)
                pcb.write_text("".join(modified), encoding="utf-8")
                out = self.cli(pcb, "--lint", "--lint-strict", "--details", "--json", self.data,
                               "--markdown", self.markdown, "--sarif", self.sarif, status=status)
                self.assertEqual(out.count("静态检查"), 1)
                self.assertIn("C1.1、C1.2", out)
                self.assertIn("Main.epcb2#75,76", out)
                lint = self.result()["lint"]
                self.assertEqual(lint["ok"], status == 0)
                self.assertEqual(lint["findings"][0]["rule"], "boardproof/lint/" + rule)
                md = self.markdown.read_text(encoding="utf-8")
                self.assertIn("| 结论 | 需处理 |" if status else "| 结论 | 通过 |", md)
                self.assertIn("Main.epcb2#75,76", md)
                item, = json.loads(self.sarif.read_text(encoding="utf-8"))["runs"][0]["results"]
                self.assertEqual(item["properties"]["lines"], [75, 76])
                self.assertEqual(item["properties"]["endpoints"], lint["findings"][0]["endpoints"])

    def test_lint_requires_single_board(self):
        self.cli("--lint", "--html", self.html, status=2)
        self.cli(BASE, SWAP, "--lint", status=2)
        self.cli(BASE, "--lint", "--strict", status=2)
        self.cli("--lint-strict", status=2)

    def test_demo_is_relative_to_script_and_ordered(self):
        self.cli("--demo", "--html", self.html, "--json", self.data)
        self.assertTrue(self.html.is_file())
        results = self.result()
        self.assertEqual([r["verdict"] for r in results], ["review", "review", "renamed"])
        self.assertEqual([r["issues"][0]["kind"] for r in results[:2]], ["swap", "detach"])
        self.assertEqual(results[2]["info"], 9)
        self.cli("--demo", "--strict", status=1)

    def test_strict_keeps_unchanged_and_renamed(self):
        self.assertIn("无差异", self.cli(BASE, BASE, "--strict"))
        self.assertIn("仅改名", self.cli(BASE, EXAMPLES / "rename", "--strict"))
        self.assertIn("待核对", self.cli(BASE, SWAP, "--strict", status=1))
        self.assertEqual(list(self.work.iterdir()), [])

    def test_selectors_by_name_and_uuid(self):
        old = BASE / "base.eprj3"
        flags = ("--before-pcb", "Main", "--after-pcb", "ba01000000000002")
        self.cli(old, SWAP, *flags, "--json", self.data)
        self.assertEqual(self.result()["matched"], 11)
        for flag in ("--before-pcb", "--after-pcb"):
            self.cli(old, SWAP, flag, "unknown", status=2)

    def test_intent_separately_from_strict_review(self):
        template = EXAMPLES / "swap-intent.json"
        self.cli(BASE, SWAP, "--intent", template, "--json", self.data, status=1)
        intent = self.result()["intent"]
        self.assertFalse(intent["ok"])
        self.assertEqual(intent["matched"], 2)
        self.assertEqual([i["kind"] for i in intent["unexpected"]], ["device"])

        approved = json.loads(template.read_text(encoding="utf-8"))
        approved["changes"].append(dict(kind="device", ref="U2", pin="", before_ref="U2",
                                        after_ref="U2", before="TS-06A", after="TS-06B"))
        plan = self.work / "plan.json"
        plan.write_text(json.dumps(approved), encoding="utf-8")
        self.cli(BASE, SWAP, "--intent", plan, "--json", self.data)
        self.assertTrue(self.result()["intent"]["ok"])
        self.cli(BASE, SWAP, "--intent", plan, "--strict", status=1)
        self.cli(BASE, BASE, "--intent", template, status=1)

    def test_unchanged_board_does_not_hide_unfulfilled_approvals(self):
        out = self.cli(BASE, BASE, "--intent", EXAMPLES / "swap-plan.csv", "--details",
                       "--json", self.data, "--sarif", self.sarif, "--markdown", self.markdown,
                       "--html", self.html, status=1)
        self.assertNotIn("无差异", out)
        self.assertIn("实际 SDA → SDA", out)
        result = self.result()
        self.assertEqual(result["verdict"], "unchanged")
        self.assertFalse(result["intent"]["ok"])
        self.assertFalse(result["issues"])
        first, second = result["intent"]["missing"]
        for i, item in enumerate([first, second]):
            self.assertEqual(item["observed"]["after"]["value"], item["before"])
            self.assertEqual(item["after_source"]["lines"], [33 + i])
            self.assertEqual(item["plan_source"], {"file": "swap-plan.csv", "lines": [2 + i]})
        md = self.markdown.read_text(encoding="utf-8")
        for text in ("清单不符", "未按清单执行", "`SDA` → `SDA`", "`swap-plan.csv#2`", "`lost` | `6` | `0`"):
            self.assertIn(text, md)
        self.assertNotIn("没有发现逐条变更", md)
        run = json.loads(self.sarif.read_text(encoding="utf-8"))["runs"][0]
        self.assertEqual([i["ruleId"] for i in run["results"]],
                         ["boardproof/intent-missing"] * 2 + ["boardproof/intent-mismatch"] * 2)
        self.assertTrue(all(i["level"] == "error" for i in run["results"]))
        self.assertIn("实际 SDA → SDA", run["results"][0]["message"]["text"])
        self.assertIn("reviewEntries()", self.html.read_text(encoding="utf-8"))

    def test_only_a_bound_digest_can_fail_the_review(self):
        digest = "0" * 64
        plan = self.work / "binding.json"
        base_hash = json.loads((EXAMPLES / "swap-intent.json").read_text())["before_sha256"]
        plan.write_text(json.dumps(dict(version=1, lost=0, gained=0, changes=[],
                                        before_sha256=base_hash, after_sha256=digest)), encoding="utf-8")
        self.cli(BASE, BASE, "--intent", plan, "--sarif", self.sarif, "--markdown", self.markdown, status=1)
        record, = json.loads(self.sarif.read_text(encoding="utf-8"))["runs"][0]["results"]
        self.assertEqual(record["properties"]["field"], "after_sha256")
        self.assertEqual(record["properties"]["actual"], base_hash)
        self.assertNotIn("locations", record)
        md = self.markdown.read_text(encoding="utf-8")
        for text in ("清单不符", "after_sha256", base_hash, digest):
            self.assertIn(text, md)

    def test_sarif_approval_level_respects_strict_mode(self):
        for strict in ([], ["--strict"]):
            self.cli(BASE, SWAP, "--intent", EXAMPLES / "swap-plan.csv", *strict, "--sarif",
                     self.sarif, "--markdown", self.markdown, status=1)
            items = json.loads(self.sarif.read_text(encoding="utf-8"))["runs"][0]["results"]
            swap, _, device, rename = items
            self.assertEqual(swap["level"], "error" if strict else "note")
            self.assertEqual(swap["properties"]["plan_source"]["lines"], [2])
            self.assertEqual(device["properties"]["approval"], "unexpected")
            self.assertEqual(device["level"], "error")
            self.assertEqual(rename["level"], "note")
            self.assertIn("计划外 · 待核", self.markdown.read_text(encoding="utf-8"))

    def test_csv_intent_and_interface_watch(self):
        output = self.cli(BASE, SWAP, "--intent", EXAMPLES / "swap-plan.csv",
                          "--watch", "U2", "--details", "--json", self.data, status=1)
        result = self.result()
        self.assertFalse(result["intent"]["ok"])
        self.assertEqual(result["intent"]["matched"], 2)
        self.assertEqual(result["watch"]["before_ref"], "U2")
        self.assertEqual([row["pin"] for row in result["watch"]["rows"]], ["1", "2"])
        self.assertIn("接口追踪 U2 → U2", output)
        self.assertIn("移除同网", output)

    def test_global_network_impact_summary(self):
        output = self.cli(BASE, EXAMPLES / "broken", "--impact", "--details",
                          "--html", self.html, "--json", self.data)
        result = self.result()
        self.assertIn("impact", result)
        self.assertEqual(result["impact"]["changed"], 1)
        row = result["impact"]["rows"][0]
        self.assertEqual(row["kind"], "repartition")
        self.assertIn("全板网络影响", output)
        self.assertIn("网络重分配", output)
        self.assertIn("全板网络影响", self.html.read_text(encoding="utf-8"))

    def test_watch_unchanged_net_has_peer_delta_and_connector_location(self):
        out = self.cli(BASE, SWAP, "--watch", "J1", "--details", "--markdown", self.markdown,
                       "--html", self.html, "--json", self.data)
        self.assertIn("J1.3  SDA → SDA  同网端点减少 1，新增 1    旧 Main.epcb2#14  新 Main.epcb2#14", out)
        text = self.markdown.read_text(encoding="utf-8")
        self.assertIn("接口追踪 · `J1` → `J1`", text)
        self.assertIn("`J1.3` `SDA` | `J1.3` `SDA` | 1 · `U2.1` | 1 · `U2.2`", text)
        self.assertIn("旧 `Main.epcb2#14`<br>新 `Main.epcb2#14`", text)
        self.assertEqual(self.result()["watch"]["rows"][1]["after_source"]["lines"], [15])

    def test_watch_empty_and_missing_pins_in_review_outputs(self):
        old, new = self.work / "old.json", self.work / "new.json"
        for path, ref, pin in ((old, "J1", "1"), (new, "J9", "2")):
            path.write_text(json.dumps({"parts": [{"ref": ref, "uid": "j", "pins": {pin: ""}}]}))
        out = self.cli(old, new, "--watch", "J1", "--details", "--markdown", self.markdown)
        self.assertIn("[接口] J1.1  （空网） → （无此脚）", out)
        self.assertIn("[接口] J9.2  （无此脚） → （空网）", out)
        text = self.markdown.read_text(encoding="utf-8")
        self.assertIn("| `J1.1` （空网） | （无此脚） |", text)
        self.assertIn("| （无此脚） | `J9.2` （空网） |", text)

    def test_demo_can_include_global_network_impact(self):
        self.cli("--demo", "--impact", "--json", self.data)
        results = self.result()
        self.assertEqual(len(results), 3)
        self.assertTrue(all("impact" in item for item in results))

    def test_demo_can_include_bom_summary(self):
        self.cli("--demo", "--bom", "--json", self.data)
        results = self.result()
        self.assertEqual(len(results), 3)
        self.assertTrue(all("bom" in item for item in results))
        self.assertEqual(len(results[0]["bom"]["changes"]), 1)

    def test_bom_summary_and_details(self):
        output = self.cli(BASE, SWAP, "--bom", "--details", "--json", self.data,
                          "--html", self.html)
        report = self.result()
        self.assertEqual(len(report["bom"]["changes"]), 1)
        self.assertEqual(report["bom"]["changes"][0]["before_ref"], "U2")
        self.assertEqual(report["bom"]["changes"][0]["changed"], ["device"])
        self.assertIn("BOM 影响", output)
        self.assertIn("[BOM替换] U2 → U2", output)
        self.assertIn("[BOM数量] TS-06A", output)
        self.assertIn("BOM 影响", self.html.read_text(encoding="utf-8"))

        self.cli(BASE, EXAMPLES / "rename", "--bom", "--json", self.data)
        self.assertEqual(self.result()["bom"]["changes"], [])
        self.assertEqual(self.result()["bom"]["group_deltas"], [])

    def test_details_show_evidence_without_altering_verdict(self):
        args = (BASE, SWAP, "--intent", EXAMPLES / "swap-intent.json", "--json", self.data)
        compact = self.cli(*args, status=1)
        report = self.result()
        output = self.cli(*args, "--details", status=1)
        self.assertEqual(report, self.result())
        self.assertNotIn("TS-06B", compact)
        self.assertIn("[已匹配] 引脚互换 U2.1  SDA → SCL", output)
        self.assertIn("旧 Main.epcb2#33  新 Main.epcb2#33", output)
        self.assertIn("[计划外] 型号变化 U2  TS-06A → TS-06B", output)
        self.assertIn("TS-06A → TS-06B    旧 Main.epcb2#39  新 Main.epcb2#39", output)
        self.assertIn("位号改名  R1 → R11", output)
        self.assertNotIn("[已匹配] 位号", output)

        missed = self.cli(BASE, BASE, "--details", "--intent", EXAMPLES / "swap-intent.json",
                          status=1)
        self.assertIn("[未执行] 引脚互换 U2.2  SCL → SDA", missed)
        self.assertIn("[不符] lost  预计 6  实际 0", missed)
        self.assertIn("[不符] after_sha256", missed)

    def test_details_distinguish_unassigned_and_removed_pins(self):
        old, new = self.work / "old.json", self.work / "new.json"
        for path, pins in [(old, {"1": "SDA", "2": "GND", "3": "X"}), (new, {"1": "", "3": "A\nB"})]:
            part = {"ref": "U.A", "pins": pins}
            path.write_text(json.dumps({"parts": [part]}), encoding="utf-8")
        output = self.cli(old, new, "--details", "--strict", status=1)
        self.assertIn('["U.A", "1"]  SDA → （空网）', output)
        self.assertIn('["U.A", "2"]  GND → （无此脚）', output)
        self.assertIn(r"A\nB", output)
        self.assertEqual(len(output.splitlines()), 4)

    def test_invalid_arguments_write_nothing(self):
        for args in [(), (BASE,), ("--demo", BASE, SWAP), ("--demo", "--after-pcb", "Main"),
                     ("--demo", "--intent", EXAMPLES / "swap-intent.json"),
                     (BASE, "missing.json"), (BASE, SWAP, "--intent", "missing.json")]:
            with self.subTest(args=args):
                self.cli(*args, "--json", self.data, status=2)
        self.assertFalse(self.data.exists())

    def test_refuse_overwriting_project_and_input_netlist(self):
        project = shutil.copytree(BASE, self.work / "old")
        netlist = self.work / "new.json"
        netlist.write_text('{"parts":[{"ref":"R1","pins":{"1":"VCC"}}]}', encoding="utf-8")
        for path in (project / "base.eprj3", project / "pcb" / "Main.epcb2", netlist):
            with self.subTest(path=path):
                original = path.read_bytes()
                self.cli(project, netlist, "--html", self.html, "--json", path, status=2)
                self.assertEqual(original, path.read_bytes())
                self.assertFalse(self.html.exists())

    def test_refuse_overwriting_intent_and_unrelated_file(self):
        plan = self.work / "plan.json"
        shutil.copyfile(EXAMPLES / "swap-intent.json", plan)
        other = self.work / "user.json"
        other.write_text('{"user":"data"}', encoding="utf-8")
        for path in (plan, other):
            original = path.read_bytes()
            self.cli(BASE, SWAP, "--intent", plan, "--json", path, status=2)
            self.assertEqual(path.read_bytes(), original)
        page = self.work / "index.html"
        manual = "<!doctype html><title>BoardProof 使用说明</title>"
        page.write_text(manual, encoding="utf-8")
        self.cli(BASE, SWAP, "--html", page, status=2)
        self.assertEqual(page.read_text(encoding="utf-8"), manual)

    def test_no_colliding_output_names(self):
        alias = self.data.parent / ".." / "build" / self.data.name
        for other in (alias, self.data / "nested.html", self.data.with_suffix(".JSON")):
            self.cli(BASE, SWAP, "--html", other, "--json", self.data, status=2)
        self.assertFalse(self.data.exists())

    def test_equivalent_unicode_paths_and_casefolded_ancestors_are_rejected(self):
        for a, b in (("é", "e\u0301"), ("Result", "result/child")):
            self.cli(BASE, SWAP, "--html", self.work / a, "--json", self.work / b, status=2)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_foreign_and_manually_edited_reports_survive_reruns(self):
        self.cli(BASE, SWAP, "--markdown", self.markdown, "--sarif", self.sarif)
        document = json.loads(self.sarif.read_text(encoding="utf-8"))
        edited = self.markdown.read_text(encoding="utf-8").replace("待核对", "手工记录")
        document["runs"][0]["tool"]["driver"]["name"] = "SomeOtherTool"
        for flag, dest, body in (
                ("--markdown", self.markdown, "# BoardProof 审查摘要\n\n个人记录\n"),
                ("--markdown", self.markdown, edited),
                ("--sarif", self.sarif, json.dumps(document)),
                ("--sarif", self.sarif, '{"version":"2.1.0","runs":[{}]}'),
                ("--json", self.data, '{"lint":{"version":1,"findings":[]},"notes":["keep"]}'),
                ("--json", self.data, "[" * 3000)):
            dest.write_text(body, encoding="utf-8")
            self.cli(BASE, BASE, flag, dest, "--html", self.html, status=2)
            self.assertEqual(dest.read_text(encoding="utf-8"), body)
            self.assertFalse(self.html.exists())

    def test_reject_lone_surrogates_and_escape_control_characters_in_details(self):
        board = self.work / "new.json"
        part = {"ref": "U2", "device": "A\x1b[2JEND", "pins": {"1": "SDA\nNEW"}}
        board.write_text(json.dumps({"parts": [part]}), encoding="utf-8")
        out = self.cli(BASE, board, "--details", "--bom", "--impact")
        self.assertNotIn("\x1b", out)
        self.assertNotIn("SDA\nNEW", out)
        self.assertIn(r"SDA\nNEW", out)
        part["pins"]["1"] = "invalid\udfff"
        board.write_text(json.dumps({"parts": [part]}), encoding="utf-8")
        self.cli(BASE, board, "--details", "--html", self.html, "--json", self.data, status=2)
        self.assertFalse(self.html.exists())
        self.assertFalse(self.data.exists())

    def test_failed_second_write_keeps_previous_report(self):
        self.cli(BASE, SWAP, "--html", self.html)
        original = self.html.read_bytes()
        blocked = self.work / "file"
        blocked.write_text("occupied", encoding="utf-8")
        self.cli(BASE, BASE, "--html", self.html, "--json", blocked / "out.json", status=2)
        self.assertEqual(self.html.read_bytes(), original)
        self.assertEqual(list(self.html.parent.iterdir()), [self.html])

    def test_output_symlink_to_input(self):
        original = self.work / "net.json"
        content = '{"parts":[{"ref":"J2","pins":{"2":""}}]}'
        original.write_text(content, encoding="utf-8")
        alias = self.work / "alias.json"
        try:
            alias.symlink_to(original)
        except OSError as err:
            self.skipTest(f"本机不支持符号链接 {err}")
        self.cli(BASE, original, "--json", alias, status=2)
        self.assertEqual(original.read_text(encoding="utf-8"), content)
        self.assertTrue(alias.is_symlink())


if __name__ == "__main__":
    unittest.main()
