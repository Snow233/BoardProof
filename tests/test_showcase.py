"""Keep the downloadable walkthrough identical to a fresh public CLI run."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

from tools.showcase import DESTINATION, ROOT, generate


class Showcase(unittest.TestCase):
    def test_offline_homepage_points_to_local_content_and_all_cases(self):
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("#嘉立创EDA AI生态热身赛", page)
        self.assertIn('src="docs/BoardProof.mp4"', page)
        self.assertIn("python3 -B tests/test_acceptance.py", page)
        self.assertIn("python3 -B tools/workbench.py", page)
        scene_links = re.findall(r'class="scene" href="docs/BoardProof.html#case-(\d+)"', page)
        self.assertEqual(scene_links, [str(n) for n in range(1, 12)])
        self.assertIn(f"{len(scene_links)} 个离线案例", page)
        data = DESTINATION.read_text(encoding="utf-8")
        cases = json.loads(re.search(r'id="cases">(.*?)</script>', data, re.S)[1])
        commands = [shlex.split(case["guide"]["command"]) for case in cases]
        self.assertEqual(re.findall('class="scene".*?data-mode="([^"]+)"', page), [
            "图板核对" if "--sync" in cmd else "单板检查" if "--lint" in cmd else "两版比较"
            for cmd in commands])
        demo = (ROOT / "docs/demo.md").read_text(encoding="utf-8")
        chapters = re.findall(r'<button data-time="(\d+)"><time [^>]*>(\d\d):(\d\d)</time>', page)
        self.assertGreater(len(chapters), 0)
        for seconds, mm, ss in chapters:
            self.assertEqual(int(seconds), 60*int(mm)+int(ss))
            self.assertIn(f"| {mm}:{ss} |", demo)
        for link in re.findall(r'(?:href|src|poster)="([^"]+)"', page):
            path, _, anchor = link.partition("#")
            if path:
                dest = (ROOT / path).resolve()
                self.assertTrue(dest.is_relative_to(ROOT) and dest.is_file(), link)
            else:
                self.assertIn(f'id="{anchor}"', page)

    def test_published_demo_is_current_and_standalone(self):
        raw = DESTINATION.read_bytes()
        self.assertEqual(raw, generate(), "运行 python3 -B tools/showcase.py 更新演示")
        text = raw.decode("utf-8")
        self.assertIn("default-src 'none'", text)
        for fragment in ("@@SCRIPT@@", "@@DATA@@", str(ROOT), ".private/", "http://", "https://"):
            if fragment == "http://":
                text = text.replace("http://www.w3.org/2000/svg", "")
            self.assertNotIn(fragment, text)

    def test_every_walkthrough_uses_the_documented_command_and_result(self):
        html = DESTINATION.read_text(encoding="utf-8")
        rows = re.search(r'<script type="application/json" id="cases">(.*?)</script>',html,re.S)
        cases = json.loads(rows[1])
        self.assertEqual(len(cases), 11)
        self.assertEqual(len({c["title"] for c in cases}), len(cases))
        for case in cases:
            guide = case["guide"]
            with self.subTest(scene=case["title"]), tempfile.TemporaryDirectory() as temp:
                argv = shlex.split(guide["command"])
                self.assertEqual(argv[:3], ["python3","-B","boardproof.py"])
                self.assertEqual(argv[-2:], ["--html", "build/replay.html"])
                cmd = [sys.executable, "-B", "-X", "utf8", ROOT / "boardproof.py"]
                cmd.extend(ROOT / t if t.startswith("examples/") else t for t in argv[3:])
                proc = subprocess.run([*cmd, "--json", "out.json"], cwd=temp, capture_output=True,
                                      encoding="utf-8",timeout=20)
                self.assertEqual(proc.returncode,guide["exit"],proc.stdout + proc.stderr)
                self.assertEqual(json.loads((Path(temp)/"out.json").read_text(encoding="utf-8")),case["result"])
                self.assertTrue((Path(temp)/"build/replay.html").is_file())
