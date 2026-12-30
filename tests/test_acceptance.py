"""Run the six README examples as a reviewer, through the public CLI only."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def changes(rows):
    return sorted((r["kind"], r["ref"], r["pin"], r["before"], r["after"]) for r in rows)


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def cli(self, version, status, *flags):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", ROOT / "boardproof.py",
             EXAMPLES / "base", EXAMPLES / version, *flags,
             "--html", "review.html", "--json", "review.json"],
            cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc

    def report(self, version, status, verdict, lost, gained, *flags):
        self.cli(version, status, *flags)
        result = json.loads((self.work / "review.json").read_text(encoding="utf-8"))
        page = (self.work / "review.html").read_text(encoding="utf-8")
        embed = re.search(r'<script\b[^>]*\bid="cases"[^>]*>(.*?)</script>', page, re.S)
        self.assertIsNotNone(embed, "HTML 缺少案例数据")
        self.assertEqual([case["result"] for case in json.loads(embed[1])], [result])
        self.assertEqual((result["verdict"], result["lost"], result["gained"]),
                         (verdict, lost, gained))
        return result

    def test_01_unchanged(self):
        """01  原版对照  11 个器件匹配，无差异"""
        r = self.report("base", 0, "unchanged", 0, 0, "--strict")
        self.assertEqual(r["matched"], 11)
        self.assertEqual(r["issues"], [])

    def test_02_rename(self):
        """02  仅改名    8 个网络、R1 → R11，同网引脚对不变"""
        r = self.report("rename", 0, "renamed", 0, 0, "--strict")
        nets = [i for i in r["issues"] if i["kind"] == "net_rename"]
        self.assertEqual(len(nets), 8)
        self.assertIn(("SDA", "I2C0_SDA"), [(i["before"], i["after"]) for i in nets])
        self.assertEqual(changes(i for i in r["issues"] if i["kind"] != "net_rename"),
                         [("ref_rename", "R11", "", "R1", "R11")])

    def test_03_swap(self):
        """03  换脚换型  U2.1 与 U2.2 互换，同网引脚对减少 6、新增 6"""
        r = self.report("swap", 1, "review", 6, 6, "--strict")
        self.assertEqual(changes(r["issues"]), [
            ("device", "U2", "", "TS-06A", "TS-06B"),
            ("ref_rename", "R11", "", "R1", "R11"),
            ("swap", "U2", "1", "SDA", "SCL"),
            ("swap", "U2", "2", "SCL", "SDA")])
        self.assertEqual({i["pin"]: i["mate"] for i in r["issues"] if i["kind"] == "swap"},
                         {"1": "2", "2": "1"})

    def test_04_intent(self):
        """04  核对清单  2 项匹配，0 遗漏，计划外 U2 换型 TS-06A → TS-06B"""
        plan = self.report("swap", 1, "review", 6, 6,
                           "--intent", EXAMPLES / "swap-intent.json")["intent"]
        self.assertFalse(plan["ok"])
        self.assertTrue(plan["bound"])
        self.assertEqual((plan["matched"], plan["expected"], plan["actual"]), (2, 2, 3))
        self.assertEqual(plan["missing"], [])
        self.assertEqual(plan["mismatches"], {})
        self.assertEqual(changes(plan["unexpected"]), [("device", "U2", "", "TS-06A", "TS-06B")])

    def test_05_broken(self):
        """05  空网误接  C1.1 失去 +3V3，J1.5 从 ALERT 改接 +3V3"""
        r = self.report("broken", 1, "review", 12, 9, "--strict")
        self.assertEqual(changes(r["issues"]), [
            ("detach", "C1", "1", "+3V3", ""), ("reroute", "J1", "5", "ALERT", "+3V3")])

    def test_06_wrong_board(self):
        """06  选错板    提示可选 Main，退出码 2，未生成报告"""
        proc = self.cli("swap", 2, "--after-pcb", "Wrong")
        self.assertIn("可选 Main", proc.stderr)
        self.assertFalse(proc.stdout)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_07_watch(self):
        """07  接口追踪  J1.3/J1.4 对端互换且报告含追踪证据"""
        r = self.report("swap", 1, "review", 6, 6, "--strict", "--watch", "J1")
        self.assertEqual(r["watch"]["before_ref"], "J1")
        self.assertEqual({row["pin"] for row in r["watch"]["rows"]}, {"3", "4"})
        self.assertTrue(all("removed" in row and "added" in row for row in r["watch"]["rows"]))

    def test_08_sync_ok(self):
        """08  原理图核对  base 与网表 37 脚一致"""
        proc = subprocess.run(
            [sys.executable, "-B", ROOT / "boardproof.py", "--sync", EXAMPLES / "schematic.net", EXAMPLES / "base", "--json", "sync.json"],
            cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        result = json.loads((self.work / "sync.json").read_text(encoding="utf-8"))
        self.assertEqual(result["sync"]["same"], 37)
        self.assertEqual(result["issues"], [])

    def test_09_sync_broken(self):
        """09  原理图核对  broken 保留 35 脚且报空网与电源误接"""
        proc = subprocess.run(
            [sys.executable, "-B", ROOT / "boardproof.py", "--sync", EXAMPLES / "schematic.net", EXAMPLES / "broken", "--json", "sync.json"],
            cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        result = json.loads((self.work / "sync.json").read_text(encoding="utf-8"))
        self.assertEqual(result["sync"]["same"], 35)
        self.assertEqual({(i["ref"], i["pin"]) for i in result["issues"]}, {("C1", "1"), ("J1", "5")})

    def test_10_nc_ok(self):
        """10  预留脚正常  J1.4 与清单和 UID 一致"""
        proc = subprocess.run(
            [sys.executable, "-B", ROOT / "boardproof.py", EXAMPLES / "spare.json", "--lint", "--nc", EXAMPLES / "spare-nc.csv", "--lint-strict", "--json", "nc.json"],
            cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        result = json.loads((self.work / "nc.json").read_text(encoding="utf-8"))
        self.assertEqual(len(result["lint"]["nc"]["accepted"]), 1)
        self.assertEqual(result["lint"]["nc"]["stale"], [])

    def test_11_nc_broken(self):
        """11  预留脚失效  J1.4 被接入 +3V3"""
        proc = subprocess.run(
            [sys.executable, "-B", ROOT / "boardproof.py", EXAMPLES / "spare-wired.json", "--lint", "--nc", EXAMPLES / "spare-nc.csv", "--lint-strict", "--json", "nc.json"],
            cwd=self.work, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        result = json.loads((self.work / "nc.json").read_text(encoding="utf-8"))
        self.assertEqual(result["lint"]["nc"]["stale"][0]["ref"], "J1")
        self.assertEqual(result["lint"]["nc"]["stale"][0]["net"], "+3V3")

    def test_12_impact(self):
        """12  全板影响  网络改接证据保持方向对称"""
        r = self.report("swap", 1, "review", 6, 6, "--strict", "--impact")
        self.assertIn("impact", r)
        self.assertGreaterEqual(r["impact"]["lost"], 6)
        self.assertGreaterEqual(r["impact"]["gained"], 6)


if __name__ == "__main__":
    class ConsoleResult(unittest.TestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            print("PASS", test.shortDescription(), flush=True)

    result = unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance).run(ConsoleResult())
    for test, reason in result.failures + result.errors:
        print("FAIL", test.shortDescription(), reason, sep="\n", file=sys.stderr)
    sys.exit(0 if result.wasSuccessful() and result.testsRun == 12 else 1)
