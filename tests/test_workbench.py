"""Security and round-trip tests for the optional loopback workbench."""
import base64
import io
import json
from email.message import Message
from pathlib import Path
import re
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
import zipfile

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
    def get_public(self, route, byte_range=None, method="GET", host="127.0.0.1:1234"):
        handler = object.__new__(workbench.Handler)
        handler.wfile = io.BytesIO()
        handler.server = SimpleNamespace(server_address=("127.0.0.1", 1234), key="sample-key")
        handler.command, handler.path = method, route
        handler.request_version = "HTTP/1.0"
        handler.requestline = f"{method} {route} HTTP/1.0"
        handler.headers = Message()
        handler.headers["Host"] = host
        if byte_range is not None:
            handler.headers["Range"] = byte_range
        getattr(handler, "do_" + method)()
        header, body = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
        return header.decode("ascii"), body

    def test_casebook_serves_only_its_public_dependencies(self):
        header, data = self.get_public("/index.html")
        self.assertIn("media-src 'self'", header)
        self.assertIn("进入工作台", data.decode())
        self.assertNotIn("sample-key", data.decode())
        for link in re.findall(r'(?:href|src|poster)="([^"]+)"', data.decode()):
            name = link.partition("#")[0]
            if name not in ("", "/"):
                self.assertEqual(workbench.public_file("/" + name), ROOT / name)
        self.assertEqual(self.get_public("/examples"), self.get_public("/docs/BoardProof.html"))
        self.assertNotIn("media-src", self.get_public("/examples")[0])
        guide_header, guide = self.get_public("/docs/guide.html")
        self.assertIn("text/html; charset=utf-8", guide_header)
        self.assertNotIn("media-src", guide_header)
        self.assertNotIn(b"sample-key", guide)
        self.assertEqual(guide, (ROOT / "docs/guide.html").read_bytes())
        for name in ("/.private/test", "/docs/../README.md", "/docs/%2e%2e/README.md",
                     "/build/review.html", "//README.md", "/tools/workbench.py", "/index.html?file=a"):
            self.assertIn("404", self.get_public(name)[0].splitlines()[0])
        self.assertIn("403", self.get_public("/docs/cover.jpg", host="other")[0].splitlines()[0])
        with tempfile.TemporaryDirectory() as directory, patch.object(workbench, "ROOT", Path(directory)):
            (Path(directory)/"docs").symlink_to(ROOT/"docs", target_is_directory=True)
            self.assertIsNone(workbench.public_file("/docs/cover.jpg"))
            (Path(directory)/"README.md").symlink_to(ROOT/"README.md")
            self.assertIsNone(workbench.public_file("/README.md"))

    def test_local_player_seeks_without_sending_an_entire_movie(self):
        route = "/docs/BoardProof.mp4"
        sample = workbench.public_file(route)
        size = sample.stat().st_size
        header, body = self.get_public(route, method="HEAD")
        self.assertIn(f"Content-Length: {size}", header)
        self.assertIn("Accept-Ranges: bytes", header)
        self.assertIn("default-src 'none'; media-src 'self';", header)
        self.assertEqual(body, b"")
        for request, start, stop in (("0-15", 0, 16), ("100-100", 100, 101),
                                     ("-37", size-37, size), (f"{size-70}-", size-70, size),
                                     (f"{size-8}-{size+50}", size-8, size)):
            header, body = self.get_public(route, "bytes=" + request)
            self.assertIn("206", header.splitlines()[0])
            self.assertIn("media-src 'self'", header)
            self.assertIn(f"Content-Range: bytes {start}-{stop-1}/{size}", header)
            with sample.open("rb") as f:
                f.seek(start)
                self.assertEqual(body, f.read(stop-start))
        for request in ("-", "-0", "10-5", f"{size}-", "0-7,9-10", "0-"+"9"*300, "x-"):
            header, body = self.get_public(route, "bytes=" + request)
            self.assertIn("416", header.splitlines()[0])
            self.assertIn(f"Content-Range: bytes */{size}", header)
            self.assertEqual(body, b"")

    def test_artwork_is_embedded_only_in_the_input_page(self):
        page = workbench.page("sample-key").decode()
        images = re.findall(r'src="data:image/png;base64,([^"]+)"', page)
        self.assertEqual(len(images), 2)
        self.assertNotIn("@@", page)
        for data, side in zip(images, ["before", "after"], strict=True):
            self.assertEqual(base64.b64decode(data, validate=True), (ROOT / f"src/{side}.png").read_bytes())
        exported = self.review("compare")["html"]
        self.assertNotIn("data:image/png", exported)
        self.assertNotIn('id="boardBefore"', exported)

    @staticmethod
    def review(mode, files=None, **options):
        if files is None:
            files = [(role, EXAMPLES / name) for role, name in workbench.SAMPLES[mode].items()]
        _, data = payload(mode, files, **options)
        return workbench.review(io.BytesIO(data), len(data))

    def test_review_status_is_distinct_from_process_success(self):
        left, right = EXAMPLES / "base/pcb/Main.epcb2", EXAMPLES / "swap/pcb/Main.epcb2"
        for mode, files, options, expected in [
                ("compare", [("left", left), ("right", right)], {"strict": False}, (0, True, "待核对")),
                ("compare", [("left", left), ("right", left)], {}, (0, False, "无差异")),
                ("compare", None, {"strict": False}, (1, True, "清单不符")),
                ("lint", None, {"strict": False}, (0, True, "待核 1 项")),
                ("lint", [("left", EXAMPLES / "spare.json"), ("plan", EXAMPLES / "spare-nc.csv")],
                 {}, (0, False, "无错误或警告")),
                ("sync", None, {}, (1, True, "图板差异 2 项")),
                ("sync", [("left", EXAMPLES / "schematic.net"), ("right", left)],
                 {}, (0, False, "图板一致 37 脚"))]:
            with self.subTest(expected=expected):
                result = self.review(mode, files, **options)
                self.assertEqual((result["status"], result["attention"], result["summary"]), expected)

    def test_sync_sample_counts_unmatched_parts_once_and_keeps_both_pin_totals(self):
        page = workbench.page("test").decode()
        samples = json.loads(re.search(r'id="samples">(.*?)</script>', page, re.S)[1])
        with tempfile.TemporaryDirectory() as temp:
            files = []
            for role, (label, body) in samples["rename"].items():
                source = Path(temp) / label
                source.write_bytes(base64.b64decode(body, validate=True))
                files.append((role, source))
            output = self.review("sync", files)
        self.assertEqual((output["status"], output["attention"], output["summary"]),
                         (1, True, "图板差异 37 项 · 优先核对 14 项"))
        result = json.loads(output["json"])
        self.assertEqual(len(result["issues"]), 37)
        self.assertEqual(result["sync"], dict(ok=False, same=0, different=35, only_schematic=2, only_pcb=2))
        self.assertEqual(result["sync_review"]["same_members"], 23)
        self.assertEqual(len(json.loads(output["sarif"])["runs"][0]["results"]), 37)
        # No identical-member groups, but still two two-pin parts on one side each.
        other = self.review("sync", [("left", EXAMPLES / "schematic.net"),
                                     ("right", EXAMPLES / "swap/pcb/Main.epcb2")])
        self.assertEqual(other["summary"], "图板差异 4 项")

    def test_supplier_approval_does_not_cover_a_manufacturer_part_change(self):
        files = [(role, EXAMPLES / name) for role, name in workbench.ORDER_SAMPLE.items()]
        output = self.review("compare", files, strict=False)
        self.assertEqual((output["status"], output["summary"]), (1, "清单不符"))
        r = json.loads(output["json"])
        self.assertEqual((r["changed_pins"], r["review"], r["intent"]["matched"]), (0,2,1))
        self.assertEqual([i["kind"] for i in r["intent"]["unexpected"]], ["manufacturer_part"])
        mpn, sku = r["issues"]
        self.assertEqual((mpn["before"],mpn["after"]), ("TS-06A-R1","TS-06A-R2"))
        self.assertEqual(sku["plan_source"], {"file":"order-plan.csv","lines":[2]})
        for side in ("before_source","after_source"):
            self.assertEqual(mpn[side]["lines"], [43])
            self.assertEqual(sku[side]["lines"], [44])
        item, = r["bom"]["changes"]
        self.assertEqual(item["before"]["device"], item["after"]["device"])
        self.assertEqual(item["changed"], ["manufacturer_part","supplier_part"])

    def test_placement_is_an_independent_gate_and_records_anchors(self):
        files = [(role, EXAMPLES / name) for role, name in workbench.SHIFT_SAMPLE.items()]
        self.assertEqual(self.review("compare", files)["status"], 0)
        output = self.review("compare", files, strict=False, watch="J1", placement=["J1","J2"])
        self.assertEqual((output["status"],output["attention"],output["summary"]), (1,True,"关键件位置待核"))
        result = json.loads(output["json"])
        self.assertFalse(result["placement"]["ok"])
        self.assertEqual(result["placement"]["unchanged"], ["J2"])
        self.assertEqual(result["watch"]["rows"], [])
        self.assertIn("锚点位移 2.54 mm", output["markdown"])
        self.assertIn("关键件位置", output["html"])
        self.assertIn("boardproof/placement", output["sarif"])
        self.assertEqual(self.review("compare", files, placement=["J2"])["status"], 0)

    def test_bad_placement_inputs_and_cross_mode_state_are_rejected(self):
        for mode, refs in [("lint", ["J1"]), ("sync", ["J1"]), ("compare", True), ("compare", [""]),
                           ("compare", [" J1"]), ("compare", "J1"), ("compare", [None]),
                           ("compare", ["J1","J1"]), ("compare", ["--strict"]), ("compare", ["J1\nJ2"])]:
            with self.subTest(mode=mode, refs=refs), self.assertRaisesRegex(ValueError, "关键件"):
                self.review(mode, placement=refs)

    def test_inline_sandbox_and_downloads_agree(self):
        page = workbench.page("sample-key").decode()
        self.assertIn('sandbox="allow-scripts"', page)
        self.assertNotIn("allow-downloads", page)
        self.assertIn('srcdoc = data.html', page)
        self.assertNotIn("allow-same-origin", page)
        for mode in workbench.SAMPLES:
            with self.subTest(mode=mode):
                output = self.review(mode)
                raw = re.search(r'id="cases">(.*?)</script>', output["html"], re.S)
                self.assertIsNotNone(raw)
                case, = json.loads(raw[1])
                self.assertEqual(case["result"], json.loads(output["json"]))
                self.assertIn("boardproof-preview-ready", output["html"])
                self.assertNotIn("boardproof-local-", str(output))
                self.assertIn(case["title"], output["markdown"])
                findings = json.loads(output["sarif"])["runs"][0]["results"]
                self.assertEqual(len(findings), {"compare": 4, "sync": 2, "lint": 1}[mode])

    def test_same_basename_two_revisions_and_csv_evidence(self):
        output = self.review("compare", watch="J1")
        swap, _, device, _ = json.loads(output["json"])["issues"]
        for field in ("before_source", "after_source"):
            self.assertEqual(swap[field], {"file": "Main.epcb2", "lines": [33]})
            self.assertEqual(device[field], {"file": "Main.epcb2", "lines": [39]})
        self.assertEqual(swap["plan_source"], {"file": "swap-plan.csv", "lines": [2]})
        first = json.loads(output["sarif"])["runs"][0]["results"][0]
        locations = first["locations"] + first["relatedLocations"]
        self.assertEqual({r["properties"]["role"]: r["physicalLocation"]["region"]["startLine"]
                          for r in locations}, {"before_source": 33, "after_source": 33, "plan_source": 2})
        self.assertIn("swap-plan.csv#2", output["markdown"])
        self.assertIn("TS-06B", output["markdown"])

    def test_zip_name_and_selector_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "板卡.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.write(next((EXAMPLES / "base").glob("*.eprj3")), "项目/a.eprj3")
                archive.write(EXAMPLES / "base/pcb/Main.epcb2", "项目/pcb/Main.epcb2")
            files = [("left", path), ("right", path)]
            with self.assertRaisesRegex(ValueError, "板卡.zip.*可选 Main"):
                self.review("compare", files, after_pcb="Wrong")
            got = self.review("compare", files, before_pcb="Main", after_pcb="ba01000000000002")
            self.assertEqual(got["summary"], "无差异")
            self.assertIn("板卡.zip", got["markdown"])

    def test_invalid_input_does_not_leave_temp_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch("tempfile.tempdir", tmp):
            with self.assertRaisesRegex(ValueError, "Missing"):
                self.review("compare", watch="Missing")
            self.assertEqual(list(Path(tmp).iterdir()), [])
            self.assertEqual(self.review("compare", watch="J1")["status"], 1)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_design_text_stays_json_in_srcdoc(self):
        label = "</script><b>&原理图</b>"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "测试.json"
            path.write_text(json.dumps({"name": label, "parts": [{"ref": "R1", "pins": {"1": label}}]}))
            output = self.review("lint", [("left", path)])
        self.assertNotIn(label, output["html"])
        embedded = re.search(r'id="cases">(.*?)</script>', output["html"], re.S)
        self.assertEqual(json.loads(embedded[1])[0]["board"]["name"], label)

    def test_reject_extra_fields_options_and_short_stream(self):
        files = [("left", EXAMPLES / "base/pcb/Main.epcb2"), ("right", EXAMPLES / "swap/pcb/Main.epcb2")]
        meta, raw = payload("compare", files)
        total = sum(f["size"] for f in meta["files"])
        for fields in ({"eda": "/tmp"}, {"impact": 1}, {"strict": "0"}, {"before_pcb": "Main"},
                       {"mode": "sync"}, {"mode": "lint"}, {"watch": " J1"}, {"watch": "x"*513}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                workbench._validate(dict(meta, **fields), total)
        with self.assertRaisesRegex(ValueError, "输入不完整"):
            workbench.review(io.BytesIO(raw[:-1]), len(raw))
        for data, length in ((b"a"*workbench.META_LIMIT+b"\n", workbench.META_LIMIT+1),
                             (b"", workbench.LIMIT + workbench.META_LIMIT+1), (b"", 0),
                             (b'{"mode":1,"mode":2}\n', 20)):
            with self.subTest(length=length), self.assertRaises(ValueError):
                workbench.review(io.BytesIO(data), length)

    def test_request_headers_are_unambiguous(self):
        address = ("127.0.0.1", 4321)
        ok = {"Host": "127.0.0.1:4321", "Origin": "http://127.0.0.1:4321",
              "Content-Type": "application/octet-stream", "Content-Length": "25", "X-BoardProof-Key": "token"}

        def accepted(headers):
            return workbench.allowed_request(headers, address, "token", post=True)

        self.assertTrue(accepted(ok))
        for key in ok:
            with self.subTest(key=key):
                self.assertFalse(accepted({k: v for k, v in ok.items() if k != key}))
                duplicated = Message()
                for k, v in ok.items():
                    duplicated[k] = v
                duplicated[key.lower()] = ok[key]
                self.assertFalse(accepted(duplicated))
        for k, value in (("Origin", "null"), ("Host", "localhost:4321"), ("X-BoardProof-Key", "密钥"),
                         ("Content-Type", "text/plain"), ("Content-Length", "2_5"), ("Content-Length", "-25"),
                         ("Transfer-Encoding", "chunked"), ("Origin", "http://127.0.0.1:1234")):
            self.assertFalse(accepted({**ok, k: value}))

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
