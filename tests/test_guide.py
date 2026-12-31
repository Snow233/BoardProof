"""Check the reader against the published files without running its command text."""
from html import unescape
from pathlib import Path
import posixpath
import re
import unittest

from tools import showcase, workbench


ROOT = Path(__file__).resolve().parents[1]


class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide = showcase.GUIDE.read_text(encoding="utf-8")
        cls.home = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")
        cls.demo = (ROOT / "docs/demo.md").read_text(encoding="utf-8")

    def test_reader_matches_public_source_and_uses_no_external_assets(self):
        self.assertEqual(showcase.GUIDE.read_bytes(), showcase.guide())
        self.assertIn("default-src 'none'", self.guide)
        for item in ("@@", ".private/", "http://", "https://", "innerHTML", "eval("):
            self.assertNotIn(item, self.guide)
        self.assertNotIn("fetch(", self.guide)

    def test_local_links_and_sections_work_for_the_service_and_offline_files(self):
        for filename, page in [("index.html", self.home), ("docs/guide.html", self.guide)]:
            for link in re.findall(r' href="([^"]+)"', page):
                path, _, anchor = link.partition("#")
                name = posixpath.normpath(posixpath.join(posixpath.dirname(filename), path)) if path else filename
                with self.subTest(filename=filename, link=link):
                    self.assertEqual(workbench.public_file("/"+name), ROOT / name)
                    if name in ("index.html", "docs/guide.html") and anchor:
                        target = self.home if name == "index.html" else self.guide
                        self.assertEqual(target.count(f'id="{anchor}"'), 1)
                    if name == "docs/BoardProof.html" and anchor:
                        self.assertRegex(anchor, r"^case-(?:[1-9]|1[01])$")
        self.assertIn('href="docs/guide.html#checks">目标验收表', self.home)
        anchors = re.findall(r'<section id="([^"]+)">', self.guide)
        self.assertEqual(anchors, ["sensor", "files", "review", "video", "editor", "checks"])
        self.assertEqual(re.findall(r'<a href="#(\w+)"><span class="number">', self.guide), anchors)

    def test_evidence_connects_the_plan_to_the_two_board_files(self):
        rows = re.findall(r'<tr class="(matched|unexpected)">(.+?)</tr>', self.guide)
        self.assertEqual([(kind, re.findall(r'>([^<>]+)</(?:th|td)>', body)) for kind, body in rows], [
            ("matched", ["33", "U2.1", "SDA", "SCL", "第 2 行"]),
            ("matched", ["34", "U2.2", "SCL", "SDA", "第 3 行"]),
            ("unexpected", ["39", "U2 型号", "TS-06A", "TS-06B", "未列出"]),
        ])
        issues = showcase.examples()[0]["result"]["issues"]
        with self.assertRaises(ValueError):
            showcase.sensor_rows([issue for issue in issues if issue["kind"] != "device"])
        next(i for i in issues if i["ref"] == "U2")["after_source"] = {"file": "Main.epcb2", "lines": [45]}
        with self.assertRaises(ValueError):
            showcase.sensor_rows(issues)

    def test_commands_and_expected_results_are_the_same_as_the_readme(self):
        rows = re.findall(r'<details id="test-(\d\d)">(.*?)</details>', self.guide, re.S)
        self.assertEqual([n for n, _ in rows], [f"{i:02d}" for i in range(1, 17)])
        for n, content in rows:
            full = re.sub(r"<[^>]+>", "|", content)
            number, title, result, exit_text, command = [unescape(t) for t in full.split("|") if t]
            self.assertEqual(number, n)
            self.assertIn(f"| {n} {title} | `{command}` | {exit_text}，{result} |", self.readme.splitlines())
        with self.assertRaises(ValueError):
            showcase.check_rows(self.readme.replace("| 06 选错板", "| 07 选错板"))

    def test_clip_links_cover_the_published_timecodes(self):
        entries = re.findall(r'<a href="BoardProof.mp4#t=(\d+)"><time datetime="PT(\d+)S">([^<]+)</time>'
                             r'<span>([^<]+)</span></a>', self.guide)
        self.assertEqual([time for _, _, time, _ in entries], re.findall(r"^\| (\d\d:\d\d) \|", self.demo, re.M))
        self.assertEqual(len(entries), 12)
        for seconds, iso, stamp, subject in entries:
            self.assertEqual(iso, seconds)
            self.assertEqual(stamp, "%02d:%02d" % divmod(int(seconds), 60))
            self.assertIn(f"| {stamp} | {unescape(subject)} |", self.demo)
        with self.assertRaises(ValueError):
            showcase.chapter_links(self.demo.replace("| 02:39 |", "| 02:48 |"))

    def test_only_escaped_text_is_inserted_into_the_page(self):
        payload = "<script>untrusted()</script>"
        for result in [showcase.check_rows(self.readme.replace("选错板", payload)),
                       showcase.chapter_links(self.demo.replace("一个 ZIP", payload))]:
            self.assertNotIn(payload, result)
            self.assertIn("&lt;script&gt;untrusted()&lt;/script&gt;", result)
