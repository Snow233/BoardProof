import json
import unittest
from html.parser import HTMLParser
from pathlib import Path

from src.loader import load
from src.report import render
from src.review import compare


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.externals = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if any(k in {"href", "src", "action", "onload"} for k, _ in attrs):
            self.externals.append((tag, attrs))
        if tag == "script":
            self.current = []
            self.scripts.append(self.current)

    def handle_endtag(self, tag):
        if tag == "script":
            self.current = None

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)


class ReportTests(unittest.TestCase):
    def test_user_data_stays_in_json(self):
        example = Path(__file__).resolve().parents[1] / "examples"
        a, b = load(example / "base"), load(example / "swap")
        text = '</script><img src="/local"><script>42</script> & @@SCRIPT@@ 中文'
        b["parts"][0]["device"] = text
        cases = [dict(title=text, before=a, after=b, result=compare(a, b))]
        report = render(cases)
        page = Page()
        page.feed(report)
        self.assertFalse(page.externals)
        self.assertEqual(len(page.scripts), 2)
        self.assertNotIn(text, report)
        self.assertEqual(json.loads("".join(page.scripts[0])), cases)
        self.assertIn("default-src 'none'", report)

    def test_empty_comparison_rejected(self):
        with self.assertRaises(ValueError):
            render([])


if __name__ == "__main__":
    unittest.main()
