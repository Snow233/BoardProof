"""Guard the published demo and its reproduction links without requiring a media player."""
import hashlib
import json
from pathlib import Path
import re
import struct
import unittest
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
TOPIC = "#嘉立创EDA AI生态热身赛"


class Delivery(unittest.TestCase):
    def test_readme_model_change_points_to_the_actual_pcb_values(self):
        body = (ROOT / "README.md").read_text(encoding="utf-8")
        rows = re.findall(r"\[改版[前后]，第 (\d+) 行\]\((examples/[^)]+)#L(\d+)\)\s*`([^`]+)`", body)
        self.assertEqual([row[-1] for row in rows], ["TS-06A", "TS-06B"])
        for shown, path, number, model in rows:
            self.assertEqual(shown, number)
            source = (ROOT / path).read_text(encoding="utf-8").splitlines()[int(number)-1]
            record = json.loads(source.split("||", 1)[1].removesuffix("|"))
            self.assertEqual(json.loads(record["attrs"]["DeviceName"])["name"], model)

    def test_required_topic_and_demo_digests(self):
        demo = (DOCS / "demo.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for text in (demo, readme):
            self.assertIn(TOPIC, text.splitlines())
            self.assertIn("https://raw.githubusercontent.com/Snow233/BoardProof/main/docs/BoardProof.mp4", text)
        for name in ("BoardProof.mp4", "session.cast"):
            value = hashlib.sha256((DOCS / name).read_bytes()).hexdigest()
            self.assertIn(f"| `{name}` | `{value}` |", demo)

    def test_footage_metadata_and_chapter_times(self):
        # Check this particular H.264 MP4 export, not arbitrary user-supplied files.
        # Its single video track uses version-0 headers and a constant frame duration.
        media = (DOCS / "BoardProof.mp4").read_bytes()
        self.assertEqual(media[4:8], b"ftyp")
        moov, mdat = media.index(b"moov"), media.index(b"mdat")
        self.assertLess(moov, mdat, "Keep the movie index before the media data for streaming")
        header = media[moov:mdat]
        mdhd = header.index(b"mdhd") + 4
        self.assertEqual(header[mdhd], 0)
        scale, duration = struct.unpack_from(">II", header, mdhd + 12)
        width, height = struct.unpack_from(">HH", header, header.index(b"avc1") + 28)
        entries, frames, delta = struct.unpack_from(">III", header, header.index(b"stts") + 8)
        self.assertEqual((width, height, entries, frames), (1920, 1080, 1, 4032))
        self.assertEqual(scale / delta, 24)
        self.assertEqual(duration, frames * delta)
        self.assertEqual(duration / scale, 168)
        demo = (DOCS / "demo.md").read_text(encoding="utf-8")
        times = [int(m)*60 + int(s) for m, s in re.findall(r"^\| (\d\d):([0-5]\d) \|", demo, re.M)]
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual(times[0], 0)
        self.assertLess(times[-1], duration / scale)
        self.assertIn("2 分 48 秒", demo)

    def test_session_is_a_timed_transcript_with_all_nine_runs(self):
        lines = (DOCS / "session.cast").read_text(encoding="utf-8").splitlines()
        header, *events = map(json.loads, lines)
        self.assertEqual(header["version"], 2)
        self.assertIn(header["title"].split()[-1], (DOCS / "demo.md").read_text(encoding="utf-8"))
        self.assertGreater(len(events), 500)
        last = 0
        for stamp, kind, value in events:
            self.assertEqual(kind, "o")
            self.assertTrue(last <= stamp <= header["duration"])
            self.assertIsInstance(value, str)
            last = stamp
        visible = "".join(v for _, _, v in events).replace("\r", "")
        self.assertNotIn("\x1b", visible)
        exits = re.findall(r"^bp \$ echo \$\?\n(\d+)\n", visible, re.M)
        self.assertEqual(exits, list("002110100"))
        self.assertEqual(re.findall(r"^PASS (\d\d) ", visible, re.M), [f"{n:02}" for n in range(1, 17)])
        for evidence in ("可选 Main", "Main.epcb2#39", "位移 2.54 mm", "PCB1.epcb2#358",
                         "PCB1.epcb2#399", "原始工程文件摘要未变"):
            self.assertIn(evidence, visible)
        for path in ("/Users/", "/private/", ".private/", "/var/folders/"):
            self.assertNotIn(path, visible)

    def test_relative_markdown_links_and_source_lines_exist(self):
        sources = [ROOT / "README.md", ROOT / "examples/README.md", *DOCS.glob("*.md"),
                   ROOT / ".agents/skills/boardproof-review/SKILL.md"]
        for source in sources:
            for link in re.findall(r"\]\(([^)]+)\)", source.read_text(encoding="utf-8")):
                if link.startswith(("https://", "http://")):
                    continue
                path, _, fragment = unquote(link).partition("#")
                target = (source.parent / path).resolve() if path else source
                with self.subTest(source=source.name, link=link):
                    self.assertTrue(target.is_relative_to(ROOT) and target.is_file())
                    if not fragment:
                        continue
                    text = target.read_text(encoding="utf-8")
                    if target.suffix == ".md":
                        headings = re.findall(r"^#+ (.+)$", text, re.M)
                        slugs = [re.sub(r"[^\w -]", "", h).lower().replace(" ", "-") for h in headings]
                        self.assertIn(fragment, slugs)
                    elif target.name == "BoardProof.html":
                        self.assertIn(f'href="docs/BoardProof.html#{fragment}"',
                                      (ROOT / "index.html").read_text(encoding="utf-8"))
                    else:
                        self.assertRegex(fragment, r"^L[1-9]\d*$")
                        self.assertLessEqual(int(fragment[1:]), len(text.splitlines()))
