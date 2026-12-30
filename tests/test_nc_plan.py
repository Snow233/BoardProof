"""Pin-specific NC approvals, source evidence and invalidated exceptions."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.lint import scan
from src.loader import load
from src.nc_plan import apply_nc_plan


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
HEADER = "ref,pin,uid,reason\n"
CAPACITOR = "C1,1,bc00000000000009,测试用空脚\n"


class NCPlanTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "确认.csv"
        self.board = load(EXAMPLES / "broken")

    def apply(self, rows, board=None):
        self.path.write_bytes((HEADER + rows).encode("utf-8"))
        board = self.board if board is None else board
        return apply_nc_plan(board, scan(board), self.path)

    def test_bom_crlf_and_quoted_reason_preserve_evidence(self):
        self.path.write_bytes((HEADER + 'C1,1,bc00000000000009,"测试, 示例"\n')
                              .replace("\n", "\r\n").encode("utf-8-sig"))
        report = scan(self.board)
        original = deepcopy((self.board, report))
        result = apply_nc_plan(self.board, report, str(self.path))
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["counts"], {"warning": 0, "info": 0, "error": 0, "total": 0})
        self.assertTrue(result["ok"])
        self.assertEqual(result["nc"]["stale"], [])
        self.assertEqual(result["nc"]["accepted"], [
            {"ref": "C1", "pin": "1", "uid": "bc00000000000009", "reason": "测试, 示例",
             "line": 2, "plan_source": {"file": "确认.csv", "lines": [2]},
             "source": {"file": "Main.epcb2", "lines": [75]}}])
        self.assertEqual(json.loads(json.dumps(result)), result)
        result["nc"]["accepted"][0]["source"]["lines"].clear()
        result["board"]["parts"] = 0
        self.assertEqual((self.board, report), original)

    def test_reconnected_pin_is_stale_and_points_to_current_pcb(self):
        result = self.apply(CAPACITOR, load(EXAMPLES / "base"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["counts"]["warning"], 1)
        self.assertEqual(result["nc"]["accepted"], [])
        stale, = result["nc"]["stale"]
        self.assertEqual(stale["net"], "+3V3")
        self.assertIn("+3V3", stale["message"])
        finding, = result["findings"]
        self.assertEqual(finding["rule"], "boardproof/lint/stale-nc")
        self.assertEqual(finding["message"], stale["message"])
        self.assertEqual(finding["source"], {"file": "Main.epcb2", "lines": [75]})
        self.assertEqual(finding["plan_source"], {"file": "确认.csv", "lines": [2]})

    def test_uid_change_does_not_mask_real_warning(self):
        result = self.apply("C1,1,other,原器件空脚\n")
        self.assertEqual(result["counts"]["warning"], 2)
        self.assertFalse(result["ok"])
        self.assertEqual([i["rule"] for i in result["findings"]],
                         ["boardproof/lint/stale-nc", "boardproof/lint/unassigned-pin"])
        stale, = result["nc"]["stale"]
        self.assertEqual(stale["current_uid"], "bc00000000000009")
        self.assertIn("UID", stale["message"])
        self.assertEqual(stale["source"]["lines"], [75])

    def test_missing_reference_or_pin_uses_actual_csv_line(self):
        result = self.apply("c1,1,bc00000000000009,错误位号\nC1,01,bc00000000000009,错误脚号\n")
        self.assertFalse(result["ok"])
        self.assertEqual(result["counts"]["warning"], 3)
        first, second = result["nc"]["stale"]
        self.assertIn("位号不存在", first["message"])
        self.assertIn("引脚不存在", second["message"])
        self.assertIsNone(second["net"])
        self.assertEqual({f["pin"]: f["source"] for f in result["findings"]
                          if f["rule"].endswith("stale-nc")}, {
                              "1": {"file": "确认.csv", "lines": [2]},
                              "01": {"file": "确认.csv", "lines": [3]}})

    def test_missing_uid_on_board_cannot_be_approved(self):
        board = {"parts": [{"ref": "J1", "uid": "", "pins": {"1": ""}}]}
        result = self.apply("J1,1,J,保留\n", board)
        self.assertEqual(result["counts"]["warning"], 2)
        self.assertIn("缺少 UID", result["nc"]["stale"][0]["message"])

    def test_mixed_rows_preserve_unrelated_findings_and_no_ambiguous_keys(self):
        board = {"parts": [{"ref": "J.1", "uid": "J", "pins": {"1": "", "2": "STUB"}},
                           {"ref": "J", "uid": "j", "pins": {"1.1": "", "3": "X", "4": "X"}}]}
        rows = "J.1,1,J,备选\nJ,1.1,J,旧接口\n"
        result = self.apply(rows, board)
        self.assertEqual(result, self.apply(rows, board))
        self.assertEqual([i["line"] for i in result["nc"]["accepted"]], [2])
        self.assertEqual([i["line"] for i in result["nc"]["stale"]], [3])
        self.assertEqual(result["counts"], {"error": 0, "warning": 3, "info": 1, "total": 4})
        self.assertEqual([(f["ref"], f["pin"]) for f in result["findings"]
                          if f["rule"].endswith("unassigned-pin")], [("J", "1.1")])
        self.assertEqual({i["rule"].split("/")[-1] for i in result["findings"]},
                         {"local-net", "stale-nc", "singleton-net", "unassigned-pin"})

    def test_two_valid_pins_keep_info_only_and_allow_strict_check(self):
        board = {"parts": [{"ref": "J", "uid": "j", "pins": {
            "01": "", "1": "", "2": "X", "3": "X"}}]}
        result = self.apply("J,1,j,保留\nJ,01,j,未使用\n", board)
        self.assertTrue(result["ok"])
        self.assertEqual([i["pin"] for i in result["nc"]["accepted"]], ["1", "01"])
        self.assertEqual(result["counts"], {"error": 0, "warning": 0, "info": 1, "total": 1})

    def test_never_approves_an_absent_warning(self):
        self.path.write_text(HEADER + CAPACITOR, encoding="utf-8")
        report = scan(self.board, ignore_unconnected=[("C1", "1")])
        result = apply_nc_plan(self.board, report, self.path)
        self.assertFalse(result["ok"])
        self.assertIn("未找到", result["nc"]["stale"][0]["message"])

    def test_invalid_csv_includes_physical_line_and_keeps_input_untouched(self):
        report = scan(self.board)
        original = deepcopy((self.board, report))
        for text, line in [
            ("", 1), ("ref,uid,pin,reason\n", 1), (HEADER, 2),
            (HEADER + CAPACITOR + "C1,1,other,重复\n", 3),
            (HEADER + CAPACITOR + "\n", 3), (HEADER + 'C,1,U,"首行\n后续"\n', 2),
            (HEADER + "C,1,u\n", 2), (HEADER + "C,1,u,ok,extra\n", 2),
            (HEADER + ",1,u,ok\n", 2), (HEADER + "C,,u,ok\n", 2),
            (HEADER + "C,1,,ok\n", 2), (HEADER + "C,1,u,\n", 2),
            (HEADER + " C,1,u,ok\n", 2), (HEADER + "C,1,u,不可\t见\n", 2),
            (HEADER + "C*,1,u,ok\n", 2), (HEADER + "C,?,u,ok\n", 2),
            (HEADER + "C,1,u[1],ok\n", 2),
        ]:
            with self.subTest(text=text):
                self.path.write_bytes(text.encode("utf-8"))
                with self.assertRaisesRegex(ValueError, f"第 {line} 行"):
                    apply_nc_plan(self.board, report, self.path)
                self.assertEqual((self.board, report), original)

    def test_missing_file_and_bad_encoding(self):
        with self.assertRaisesRegex(ValueError, "读取失败"):
            apply_nc_plan(self.board, scan(self.board), self.path)
        self.path.write_bytes((HEADER + CAPACITOR).encode("utf-8") + b"\xff")
        with self.assertRaisesRegex(ValueError, "第 3 行"):
            apply_nc_plan(self.board, scan(self.board), self.path)


if __name__ == "__main__":
    unittest.main()
