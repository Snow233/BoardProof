"""Security and round-trip tests for the optional loopback workbench."""
import io
import json
from pathlib import Path
import tempfile
import unittest

from tools import workbench


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def payload(mode, files, **overrides):
    meta = {
        "mode": mode,
        "files": [{"role": role, "name": path.name, "size": path.stat().st_size}
                  for role, path in files],
        "before_pcb": "",
        "after_pcb": "",
        "watch": "",
        "impact": mode != "lint",
        "bom": mode == "compare",
        "strict": mode != "sync",
    }
    meta.update(overrides)
    raw = json.dumps(meta, ensure_ascii=False).encode() + b"\n"
    raw += b"".join(path.read_bytes() for _, path in files)
    return meta, raw


class Workbench(unittest.TestCase):
    def test_validate_exact_roles_and_no_paths(self):
        left = EXAMPLES / "base/pcb/Main.epcb2"
        meta, raw = payload("compare", [("left", left), ("right", left)])
        workbench._validate(meta, len(raw) - raw.index(b"\n") - 1)
        bad = dict(meta)
        bad["files"] = [dict(meta["files"][0], name="../secret.epcb2"), meta["files"][1]]
        with self.assertRaisesRegex(ValueError, "文件名"):
            workbench._validate(bad, len(raw))
        bad = dict(meta)
        bad["files"] = meta["files"] + [{"role": "left", "name": "x.epcb2", "size": 1}]
        with self.assertRaisesRegex(ValueError, "角色"):
            workbench._validate(bad, len(raw))

    def test_read_files_uses_fixed_names_and_cleans_tempdir(self):
        left = EXAMPLES / "base/pcb/Main.epcb2"
        right = EXAMPLES / "swap/pcb/Main.epcb2"
        meta, raw = payload("compare", [("left", left), ("right", right)])
        with tempfile.TemporaryDirectory() as temp:
            got, paths = workbench._read_files(io.BytesIO(raw), len(raw), Path(temp))
            self.assertEqual(got["files"], meta["files"])
            self.assertEqual({p.name for p in paths.values()}, {"input.epcb2"})
            self.assertEqual(paths["left"].read_bytes(), left.read_bytes())
            self.assertEqual(paths["right"].read_bytes(), right.read_bytes())
        self.assertFalse(Path(temp).exists())

    def test_review_compare_has_all_download_formats_and_uses_display_names(self):
        left = EXAMPLES / "base/pcb/Main.epcb2"
        right = EXAMPLES / "swap/pcb/Main.epcb2"
        meta, raw = payload("compare", [("left", left), ("right", right)], watch="J1")
        result = workbench.review(io.BytesIO(raw), len(raw))
        self.assertEqual(result["status"], 1)
        for key in ("html", "markdown", "sarif", "json"):
            self.assertTrue(result[key])
        self.assertIn("Main.epcb2", result["html"])
        self.assertIn('"watch"', result["json"])

    def test_review_sync_and_lint(self):
        net = EXAMPLES / "schematic.net"
        pcb = EXAMPLES / "broken/pcb/Main.epcb2"
        meta, raw = payload("sync", [("left", net), ("right", pcb)])
        result = workbench.review(io.BytesIO(raw), len(raw))
        self.assertEqual(result["status"], 1)
        self.assertIn("原理图", result["html"])

        board = EXAMPLES / "spare-wired.json"
        plan = EXAMPLES / "spare-nc.csv"
        meta, raw = payload("lint", [("left", board), ("plan", plan)])
        result = workbench.review(io.BytesIO(raw), len(raw))
        self.assertEqual(result["status"], 1)
        self.assertIn("plan_source", result["json"])

    def test_rejects_truncated_and_extra_bytes(self):
        left = EXAMPLES / "base/pcb/Main.epcb2"
        right = EXAMPLES / "swap/pcb/Main.epcb2"
        meta, raw = payload("compare", [("left", left), ("right", right)])
        with self.assertRaisesRegex(ValueError, "长度|不完整"):
            workbench.review(io.BytesIO(raw[:-1]), len(raw) - 1)
        with self.assertRaisesRegex(ValueError, "长度"):
            workbench.review(io.BytesIO(raw + b"x"), len(raw) + 1)

    def test_rejects_unknown_cli_options_and_bad_origin(self):
        left = EXAMPLES / "base/pcb/Main.epcb2"
        right = EXAMPLES / "swap/pcb/Main.epcb2"
        meta, raw = payload("compare", [("left", left), ("right", right)])
        bad = dict(meta)
        bad["watch"] = "J1\n--eda=bad"
        with self.assertRaisesRegex(ValueError, "无效"):
            workbench._validate(bad, len(raw))
        headers = {"Host": "127.0.0.1:1234", "Origin": "http://evil", "Content-Type": "application/octet-stream", "X-BoardProof-Key": "k"}
        self.assertFalse(workbench.allowed_request(headers, ("127.0.0.1", 1234), "k", post=True))


if __name__ == "__main__":
    unittest.main()
