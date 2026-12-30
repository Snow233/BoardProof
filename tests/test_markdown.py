"""Markdown output for CI summaries and pull-request review."""
import unittest
from pathlib import Path

from src.loader import load
from src.lint import scan
from src.markdown_report import render
from src.review import compare


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class MarkdownReportTests(unittest.TestCase):
    def case(self, name):
        before = load(EXAMPLES / "base")
        after = load(EXAMPLES / name)
        return {"title": f"base → {name}", "result": compare(before, after)}

    def test_summary_is_deterministic_and_contains_findings(self):
        case = self.case("swap")
        text = render([case])
        self.assertEqual(text, render([case]))
        self.assertTrue(text.startswith("# BoardProof 审查摘要\n"))
        self.assertIn("待核对", text)
        self.assertIn("引脚互换", text)
        self.assertIn("`U2.1`", text)
        self.assertIn("旧 `Main.epcb2#33`", text)
        self.assertIn("旧 `Main.epcb2#39`<br>新 `Main.epcb2#39`", text)
        self.assertIn("`SDA` → `SCL`", text)

    def test_multiple_cases_and_optional_sections(self):
        before = load(EXAMPLES / "base")
        after = load(EXAMPLES / "swap")
        result = compare(before, after)
        result["intent"] = {"ok": False, "matched": 2, "expected": 3,
                             "unexpected": [{}], "missing": [{}, {}]}
        result["impact"] = {"changed": 1, "removed_endpoints": 2, "added_endpoints": 3}
        result["bom"] = {"changes": [{}], "added": [{}, {}], "removed": [],
                          "group_deltas": [{}]}
        text = render([{"title": "one | two", "result": result},
                       {"title": "empty", "result": compare(before, before)}])
        self.assertIn("one \\| two", text)
        self.assertIn("计划外 / 未执行", text)
        self.assertIn("不符", text)
        self.assertIn("全板网络影响", text)
        self.assertIn("BOM 影响", text)
        self.assertIn("没有发现逐条变更。", text)

    def test_empty_cases_are_rejected(self):
        with self.assertRaises(ValueError):
            render([])

    def test_table_text_is_safe_and_stays_on_one_row(self):
        result = compare(load(EXAMPLES / "base"), load(EXAMPLES / "base"))
        text = render([{"title": "<script>| &", "result": result}])
        self.assertIn("&lt;script&gt;\\| &amp;", text)
        self.assertNotIn("<script>", text)

    def test_lint_summary_uses_single_board_fields(self):
        board = load(EXAMPLES / "broken")
        text = render([{"title": "broken 静态检查", "result": {"version": 1,
                       "lint": scan(board)}}])
        self.assertIn("| 板名 | Main |", text)
        self.assertIn("| 器件数量 | 11 |", text)
        self.assertIn("| 结论 | 需处理 |", text)
        self.assertIn("| 静态检查 | 错误 0，警告 1，提示 0 |", text)
        self.assertNotIn("结论 | 未知", text)
        self.assertNotIn("器件匹配", text)

    def test_markdown_delimiters_and_control_sequences_are_text(self):
        case = self.case("swap")
        case["title"] = "![preview](example)\n## Section"
        case["result"]["issues"][0]["after"] = "``A|B`\x1bC"
        text = render([case])
        self.assertNotIn("![preview]", text)
        self.assertNotIn("\n## Section", text)
        self.assertIn(r"``` ``A\|B`\x1bC ```", text)


if __name__ == "__main__":
    unittest.main()
