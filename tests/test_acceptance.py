"""Run each numbered README case through the public CLI in its own output directory."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


# Treat documentation as data. Never execute commands read from a Markdown file.
CASES = [
    (0, "examples/base examples/base --strict"),
    (0, "examples/base examples/rename --strict --details"),
    (1, "examples/base examples/swap --strict --details"),
    (1, "examples/base examples/swap --intent examples/swap-intent.json --details"),
    (1, "examples/base examples/broken --strict --details"),
    (2, "examples/base examples/swap --after-pcb Wrong"),
    (1, "examples/base examples/swap --watch J1 --strict --details"),
    (0, "--sync examples/schematic.net examples/base"),
    (1, "--sync examples/schematic.net examples/broken --details"),
    (0, "examples/spare.json --lint --nc examples/spare-nc.csv --lint-strict --details"),
    (1, "examples/spare-wired.json --lint --nc examples/spare-nc.csv --lint-strict --details"),
    (1, "examples/base examples/swap --impact --strict --details"),
    (1, "examples/base examples/base --intent examples/swap-plan.csv --details"),
    (1, "examples/base examples/swap --bom --strict --details"),
    (1, "examples/base examples/swap --after-pcb Main --intent examples/swap-plan.csv --details"),
    (1, "examples/base examples/shift --watch J1 --placement J1 --placement J2 --details"),
]


def changes(rows):
    return sorted((r["kind"], r["ref"], r["pin"], r["before"], r["after"]) for r in rows)


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def run_case(self, number):
        status, command = CASES[number - 1]
        self.assertTrue(self._testMethodName.startswith(f"test_{number:02d}_"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        row = re.findall(rf"^\| {number:02d} [^|]+\| (.+?) \| (.+?) \|$", readme, re.M)
        self.assertEqual(len(row), 1, f"README 第 {number:02d} 项缺失或重复")
        self.assertEqual(row[0][0], f"`python3 -B boardproof.py {command}`")
        self.assertRegex(row[0][1], rf"^退出 {status}(，|$)")
        argv = [ROOT / token if token.startswith("examples/") else token for token in command.split()]
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", ROOT / "boardproof.py", *argv,
             "--html", "review.html", "--json", "review.json", "--markdown", "review.md", "--sarif", "review.sarif"],
            cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.stdout = proc.stdout
        if status == 2:
            self.assertEqual(list(self.work.iterdir()), [])
            self.assertFalse(proc.stdout)
            return proc.stderr
        self.assertFalse(proc.stderr, proc.stderr)
        result = json.loads((self.work / "review.json").read_text(encoding="utf-8"))
        page = (self.work / "review.html").read_text(encoding="utf-8")
        embed = re.search(r'<script\b[^>]*\bid="cases"[^>]*>(.*?)</script>', page, re.S)
        self.assertIsNotNone(embed, "HTML 缺少案例数据")
        self.assertEqual([case["result"] for case in json.loads(embed[1])], [result])
        self.markdown = (self.work / "review.md").read_text(encoding="utf-8")
        self.assertIn("# BoardProof 审查摘要", self.markdown)
        sarif = json.loads((self.work / "review.sarif").read_text(encoding="utf-8"))
        self.assertEqual(sarif["version"], "2.1.0")
        self.scan = sarif["runs"][0]["results"]
        return result

    def report(self, number, verdict, lost, gained):
        result = self.run_case(number)
        self.assertEqual((result["verdict"], result["lost"], result["gained"]),
                         (verdict, lost, gained))
        return result

    def test_01_unchanged(self):
        """01  原版对照  11 个器件匹配，无差异"""
        r = self.report(1, "unchanged", 0, 0)
        self.assertEqual(r["matched"], 11)
        self.assertEqual(r["issues"], [])

    def test_02_rename(self):
        """02  仅改名    8 个网络、R1 → R11，同网引脚对不变"""
        r = self.report(2, "renamed", 0, 0)
        nets = [i for i in r["issues"] if i["kind"] == "net_rename"]
        self.assertEqual(len(nets), 8)
        self.assertIn(("SDA", "I2C0_SDA"), [(i["before"], i["after"]) for i in nets])
        self.assertEqual(changes(i for i in r["issues"] if i["kind"] != "net_rename"),
                         [("ref_rename", "R11", "", "R1", "R11")])

    def test_03_swap(self):
        """03  换脚换型  U2.1 与 U2.2 互换，同网引脚对减少 6、新增 6"""
        r = self.report(3, "review", 6, 6)
        self.assertEqual(changes(r["issues"]), [
            ("device", "U2", "", "TS-06A", "TS-06B"),
            ("ref_rename", "R11", "", "R1", "R11"),
            ("swap", "U2", "1", "SDA", "SCL"),
            ("swap", "U2", "2", "SCL", "SDA")])
        self.assertEqual({i["pin"]: i["mate"] for i in r["issues"] if i["kind"] == "swap"},
                         {"1": "2", "2": "1"})

    def test_04_intent(self):
        """04  核对清单  2 项匹配，0 遗漏，计划外 U2 换型 TS-06A → TS-06B"""
        plan = self.report(4, "review", 6, 6)["intent"]
        self.assertFalse(plan["ok"])
        self.assertTrue(plan["bound"])
        self.assertEqual((plan["matched"], plan["expected"], plan["actual"]), (2, 2, 3))
        self.assertEqual(plan["missing"], [])
        self.assertEqual(plan["mismatches"], {})
        self.assertEqual(changes(plan["unexpected"]), [("device", "U2", "", "TS-06A", "TS-06B")])

    def test_05_broken(self):
        """05  空网误接  C1.1 失去 +3V3，J1.5 从 ALERT 改接 +3V3"""
        r = self.report(5, "review", 12, 9)
        self.assertEqual(changes(r["issues"]), [
            ("detach", "C1", "1", "+3V3", ""), ("reroute", "J1", "5", "ALERT", "+3V3")])

    def test_06_wrong_board(self):
        """06  选错板    提示可选 Main，退出码 2，未生成报告"""
        self.assertIn("可选 Main", self.run_case(6))

    def test_07_watch(self):
        """07  接口追踪  J1.3 和 J1.4 网名不变，对端互换"""
        tracked = self.report(7, "review", 6, 6)["watch"]
        self.assertEqual((tracked["before_ref"], tracked["after_ref"]), ("J1", "J1"))
        self.assertEqual(len(tracked["rows"]), 2)
        for row, (pin, net, old, new, line) in zip(tracked["rows"], [
                ("3", "SDA", "U2.1", "U2.2", 14), ("4", "SCL", "U2.2", "U2.1", 15)]):
            self.assertEqual((row["pin"], row["before"], row["after"]), (pin, net, net))
            self.assertEqual((row["removed"], row["added"], row["lost"], row["gained"]), ([old], [new], 1, 1))
            for field in ("before_source", "after_source"):
                self.assertEqual(row[field], {"file": "Main.epcb2", "lines": [line]})
            self.assertIn(f"J1.{pin}", self.markdown)

    def test_08_sync_ok(self):
        """08  图板一致  原理图与 PCB 的 11 个位号、37 脚一致"""
        result = self.run_case(8)
        self.assertEqual((result["matched"], result["sync"]["same"]), (11, 37))
        self.assertTrue(result["sync"]["ok"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(self.scan, [])

    def test_09_sync_broken(self):
        """09  图板差异  35 脚一致，定位第 75 行空网和第 16 行误接"""
        result = self.run_case(9)
        s = result["sync"]
        self.assertEqual((s["same"], s["different"], s["only_pcb"], s["only_schematic"]), (35, 2, 0, 0))
        self.assertEqual(changes(result["issues"]), [
            ("detach", "C1", "1", "+3V3", ""), ("reroute", "J1", "5", "ALERT", "+3V3")])
        self.assertEqual({i["ref"]: i["after_source"]["lines"] for i in result["issues"]},
                         {"C1": [75], "J1": [16]})
        self.assertEqual({r["locations"][0]["physicalLocation"]["region"]["startLine"] for r in self.scan},
                         {16, 75})

    def test_10_nc_ok(self):
        """10  预留有效  J1.4 留空且 UID 与清单第 2 行一致"""
        lint = self.run_case(10)["lint"]
        self.assertTrue(lint["ok"])
        row, = lint["nc"]["accepted"]
        self.assertEqual((row["ref"], row["pin"], row["uid"], row["line"]), ("J1", "4", "connector-1", 2))
        self.assertIn(row["reason"], self.stdout)
        self.assertEqual(lint["nc"]["stale"], [])

    def test_11_nc_broken(self):
        """11  预留失效  J1.4 接入 +3V3，保留原清单行号"""
        lint = self.run_case(11)["lint"]
        self.assertFalse(lint["ok"])
        stale, = lint["nc"]["stale"]
        self.assertEqual((stale["ref"], stale["pin"], stale["net"]), ("J1", "4", "+3V3"))
        self.assertEqual(stale["plan_source"], {"file": "spare-nc.csv", "lines": [2]})
        self.assertIn("spare-nc.csv#2", self.markdown)
        self.assertEqual(lint["nc"]["accepted"], [])

    def test_12_impact(self):
        """12  全板影响  1 个网络区域改接 2 脚，同网引脚对减少和新增各 6"""
        impact = self.report(12, "review", 6, 6)["impact"]
        self.assertEqual((impact["changed"], impact["moved_endpoints"], impact["lost"], impact["gained"]),
                         (1, 2, 6, 6))
        row, = impact["rows"]
        self.assertEqual(row["kind"], "repartition")
        self.assertEqual(row["before_nets"], ["SCL", "SDA"])
        self.assertEqual({(m["before_ref"], m["pin"], m["after"]) for m in row["moves"]},
                         {("U2", "1", "SCL"), ("U2", "2", "SDA")})

    def test_13_missing(self):
        """13  计划遗漏  两版相同，审批表的两项换脚均未执行"""
        r = self.report(13, "unchanged", 0, 0)
        plan = r["intent"]
        self.assertEqual((plan["matched"], plan["unexpected"], len(plan["missing"])), (0, [], 2))
        for item, (old, new, source, approval) in zip(plan["missing"], [
                ("SDA", "SCL", 33, 2), ("SCL", "SDA", 34, 3)]):
            self.assertEqual((item["before"], item["after"]), (old, new))
            self.assertEqual(item["plan_source"], {"file": "swap-plan.csv", "lines": [approval]})
            for side in ("before", "after"):
                self.assertEqual(item["observed"][side]["value"], old)
                self.assertEqual(item[side + "_source"]["lines"], [source])
        self.assertIn("[未执行]", self.stdout)

    def test_14_bom(self):
        """14  物料影响  U2 替换 1 件，旧型号减 1、新型号加 1"""
        bom = self.report(14, "review", 6, 6)["bom"]
        item, = bom["changes"]
        self.assertEqual((item["before_ref"], item["after_ref"], item["changed"]), ("U2", "U2", ["device"]))
        self.assertEqual((bom["added"], bom["removed"]), ([], []))
        self.assertEqual({r["key"]["device"]: r["delta"] for r in bom["group_deltas"]},
                         {"TS-06A": -1, "TS-06B": 1})

    def test_15_board_retry(self):
        """15  改选 Main  清单第 2、3 行匹配，换型证据在两版第 39 行"""
        r = self.report(15, "review", 6, 6)
        self.assertFalse(r["intent"]["ok"])
        self.assertEqual(r["intent"]["matched"], 2)
        self.assertEqual([(i["pin"], i["plan_source"]["lines"]) for i in r["issues"] if i.get("approval") == "matched"],
                         [("1", [2]), ("2", [3])])
        device, = [i for i in r["issues"] if i.get("approval") == "unexpected"]
        self.assertEqual((device["kind"], device["ref"], device["before"], device["after"]),
                         ("device", "U2", "TS-06A", "TS-06B"))
        for field in ("before_source", "after_source"):
            self.assertEqual(device[field], {"file": "Main.epcb2", "lines": [39]})
        self.assertIn("Main.epcb2#39", self.stdout)

    def test_16_placement(self):
        """16  关键件位置  J1 位移 2.54 mm、旋转 90° 并翻面，37 脚声明未变"""
        r = self.report(16, "review", 0, 0)
        self.assertEqual((r["changed_pins"], r["review"], r["watch"]["rows"]), (0, 1, []))
        self.assertEqual(r["placement"], {"ok":False,"checked":["J1","J2"],"unchanged":["J2"]})
        item, = r["issues"]
        self.assertEqual((item["kind"], item["ref"]), ("placement","J1"))
        delta = item["placement"]
        self.assertEqual(delta["flags"], ["moved","rotated","flipped"])
        self.assertEqual((delta["distance_mm"], delta["dx_mm"], delta["dy_mm"]), (2.54, 2.54, 0))
        self.assertEqual(delta["after"], dict(x_mil=200,y_mil=380,layer_id=2,angle_deg=90))
        self.assertIn("锚点位移 2.54 mm", self.stdout)
        self.assertIn("锚点位移 2.54 mm", self.markdown)
        for key in ("before_source", "after_source"):
            self.assertEqual(item[key], {"file":"Main.epcb2","lines":[17]})
        issue, = self.scan
        self.assertEqual(issue["properties"]["placement"], delta)
        self.assertEqual((issue["level"],issue["ruleId"]), ("error","boardproof/placement"))
        for key in ("locations", "relatedLocations"):
            self.assertEqual(issue[key][0]["physicalLocation"]["region"]["startLine"], 17)


if __name__ == "__main__":
    class ConsoleResult(unittest.TestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            print("PASS", test.shortDescription(), flush=True)

    result = unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance).run(ConsoleResult())
    for test, reason in result.failures + result.errors:
        print("FAIL", test.shortDescription(), reason, sep="\n", file=sys.stderr)
    sys.exit(0 if result.wasSuccessful() and result.testsRun == len(CASES) else 1)
