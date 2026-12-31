"""Run the optional BoardProof file picker on loopback, using only the standard library."""
import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sys
import tempfile
from threading import Lock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import boardproof
from src import markdown_report, report, sarif
from src.loader import _unique, list_pcbs


LIMIT = 128 * 1024 * 1024
META_LIMIT = 16384
DESIGN = {".zip", ".epcb2", ".json", ".net"}
NETLIST = {".net", ".json"}
SAMPLES = {
    "compare": {"left": "base/pcb/Main.epcb2", "right": "swap/pcb/Main.epcb2", "plan": "swap-plan.csv"},
    "sync": {"left": "schematic.net", "right": "broken/pcb/Main.epcb2"},
    "lint": {"left": "spare-wired.json", "plan": "spare-nc.csv"},
}
SHIFT_SAMPLE = {"left": "base/pcb/Main.epcb2", "right": "shift/pcb/Main.epcb2"}
RENAME_SAMPLE = {"left": "schematic.net", "right": "rename/pcb/Main.epcb2"}
ORDER_SAMPLE = {"left": "order-a.epcb2", "right": "order-b.epcb2", "plan": "order-plan.csv"}

# Only the public files linked by the casebook. Never serve an arbitrary
# project path or fall back to a static server rooted in the checkout.
PUBLIC_FILES = {
    "index.html": "text/html; charset=utf-8",
    "docs/BoardProof.html": "text/html; charset=utf-8",
    "docs/guide.html": "text/html; charset=utf-8",
    "docs/sensor.png": "image/png",
    "docs/cover.jpg": "image/jpeg",
    "docs/BoardProof.mp4": "video/mp4",
    **{name: "text/plain; charset=utf-8" for name in (
        "README.md", "docs/demo.md", "docs/workbench.md", "docs/brief.md",
        "docs/editor.md", "docs/session.cast")},
}


def public_file(route):
    name = "docs/BoardProof.html" if route == "/examples" else route.removeprefix("/")
    if not route.startswith("/") or name not in PUBLIC_FILES:
        return None
    asset = ROOT / name
    if asset.is_symlink() or asset.parent.is_symlink() or not asset.is_file():
        return None
    return asset


def movie_range(request, size):
    """Return a half-open byte interval for a single local video seek."""
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", request)
    if not match or not (match[1] or match[2]):
        return None
    if match[1]:
        start = int(match[1])
        stop = min(size, int(match[2])+1) if match[2] else size
    else:
        start, stop = max(0, size-int(match[2])), size
    return (start, stop) if start < stop else None


def page(secret):
    """These public examples are compiled into the UI, never taken from a request."""
    samples = {}
    choices = SAMPLES | {"shift": SHIFT_SAMPLE, "rename": RENAME_SAMPLE, "order": ORDER_SAMPLE}
    for mode, files in choices.items():
        samples[mode] = {}
        for role, name in files.items():
            data = (ROOT / "examples" / name).read_bytes()
            title = name.replace("/pcb/Main", "") if "/" in name else name
            samples[mode][role] = [title, base64.b64encode(data).decode("ascii")]
    raw = (ROOT / "src/workbench.html").read_text(encoding="utf-8")
    for side in ("before", "after"):
        illustration = (ROOT / "src" / (side + ".png")).read_bytes()
        raw = raw.replace(f"@@{side.upper()}@@", base64.b64encode(illustration).decode("ascii"))
    js = (ROOT / "src/workbench.js").read_text(encoding="utf-8")
    return raw.replace("@@SCRIPT@@", js).replace("@@KEY@@", secret).replace(
        "@@SAMPLES@@", json.dumps(samples, separators=(",", ":"))).encode("utf-8")


def _validate(meta, remaining):
    fields = {"mode", "files", "before_pcb", "after_pcb", "watch", "impact", "bom", "strict"}
    if (not isinstance(meta, dict) or meta.keys() not in (fields, fields | {"placement"})
            or meta["mode"] not in ("compare", "sync", "lint")):
        raise ValueError("请选择有效的检查方式")
    if any(type(meta[k]) is not bool for k in ("impact", "bom", "strict")):
        raise ValueError("检查选项无效")
    for k in ("before_pcb", "after_pcb", "watch"):
        s = meta[k]
        if not isinstance(s, str) or s.strip() != s or not s.isprintable() or len(s) > 512:
            raise ValueError("位号或板名无效")
    mode = meta["mode"]
    refs = meta.get("placement", [])
    if (not isinstance(refs, list) or (refs and mode != "compare") or
            any(not isinstance(r, str) or not r or r.strip() != r or not r.isprintable() or len(r) > 512
                for r in refs)):
        raise ValueError("请在两版比较中提供有效的关键件位号")
    if ((mode == "lint" and any(meta[k] for k in ("watch", "impact", "bom", "after_pcb"))) or
            (mode == "sync" and (meta["bom"] or meta["before_pcb"] or meta["strict"]))):
        raise ValueError("选项与本次检查方式不符")
    required = {"left"} if mode == "lint" else {"left", "right"}
    allowed = required | ({"plan"} if mode != "sync" else set())
    files = meta["files"]
    if not isinstance(files, list) or len(files) > len(allowed):
        raise ValueError("输入文件数量不正确")
    seen = set()
    for item in files:
        if not isinstance(item, dict) or item.keys() != {"role", "name", "size"}:
            raise ValueError("文件信息不完整")
        role, name, size = item["role"], item["name"], item["size"]
        if not isinstance(role, str) or role not in allowed or role in seen:
            raise ValueError("文件角色不明确")
        seen.add(role)
        if (not isinstance(name, str) or not name.isprintable() or name.strip() != name
                or not name or any(c in name for c in '/\\:*?"<>|') or len(name.encode()) > 255):
            raise ValueError("只接受文件名，不接受本机路径或特殊字符")
        ext = Path(name).suffix.lower()
        extensions = DESIGN
        if role == "plan":
            extensions = {".csv"} if mode == "lint" else {".csv", ".json"}
        if mode == "sync":
            extensions = NETLIST if role == "left" else DESIGN
        if ext not in extensions:
            raise ValueError(f"不支持 {name}。文件夹工程请先保留目录结构打包为 ZIP")
        selector = {"left": "before_pcb", "right": "after_pcb"}.get(role)
        if selector and meta[selector] and ext != ".zip":
            raise ValueError("工作台仅对 ZIP 工程提供选板功能")
        if type(size) is not int or size <= 0 or size > remaining:
            raise ValueError("文件为空或长度不符")
        remaining -= size
    if remaining or not required <= seen:
        raise ValueError("文件不齐或总长度不符")


def _copy_file(stream, length, path):
    with path.open("xb") as dest:
        remaining = length
        while remaining:
            chunk = stream.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise ValueError("输入不完整，请重新选择文件")
            dest.write(chunk)
            remaining -= len(chunk)


def board_options(stream, length):
    if not 0 < length <= LIMIT:
        raise ValueError("ZIP 大小需在 1 字节至 128 MiB 之间")
    with tempfile.TemporaryDirectory(prefix="boardproof-index-") as temp:
        path = Path(temp) / "input.zip"
        _copy_file(stream, length, path)
        try:
            rows = list_pcbs(path)
        except ValueError as exc:
            raise ValueError(str(exc).removeprefix("input.zip，")) from exc
        return {"boards": rows}


def _read_files(stream, length, root):
    if not 0 < length <= LIMIT + META_LIMIT:
        raise ValueError("网页每次最多处理 128 MiB，请改用命令行处理较大工程")
    header = stream.readline(min(length, META_LIMIT))
    if not header.endswith(b"\n") or length - len(header) > LIMIT:
        raise ValueError("文件描述过长或输入大小超限")
    meta = json.loads(header.decode("utf-8"), object_pairs_hook=_unique)
    _validate(meta, length - len(header))
    paths = {}
    for item in meta["files"]:
        role = item["role"]
        folder = root / role
        folder.mkdir()
        # Never use a browser-supplied filename as a filesystem path.
        path = folder / ("input" + Path(item["name"]).suffix.lower())
        _copy_file(stream, item["size"], path)
        paths[role] = path
    return meta, paths


def _command(meta, paths):
    mode = meta["mode"]
    argv = [str(paths["left"])]
    if mode == "lint":
        argv.append("--lint")
        if meta["strict"]:
            argv.append("--lint-strict")
    else:
        argv.append(str(paths["right"]))
        if mode == "sync":
            argv.append("--sync")
        elif meta["strict"]:
            argv.append("--strict")
    if "plan" in paths:
        argv.extend(["--nc" if mode == "lint" else "--intent", str(paths["plan"])])
    for flag in ("impact", "bom"):
        if meta[flag]:
            argv.append("--" + flag)
    for field in ("before_pcb", "after_pcb", "watch"):
        if meta[field]:
            argv.append("--" + field.replace("_", "-") + "=" + meta[field])
    argv.extend("--placement=" + ref for ref in meta.get("placement", []))
    return boardproof._arguments(argv)[1]


def _status(args, result):
    """An unchecked strict flag can make a review exit 0 with open findings."""
    code = boardproof.exit_status(args, result)
    if args.sync:
        sync = result["sync"]
        attention = not sync["ok"]
        # An unmatched part is one finding even if it has hundreds of pins.
        # The report shows the separate pin totals for each side.
        summary = f"图板差异 {len(result['issues'])} 项" if attention else f"图板一致 {sync['same']} 脚"
        queue = result["sync_review"]
        if queue["groups"] and queue["priority"]:
            summary += f" · 优先核对 {queue['priority']} 项"
    elif args.lint:
        counts = result["lint"]["counts"]
        attention = not result["lint"]["ok"]
        summary = f"待核 {counts['error'] + counts['warning']} 项" if attention else "无错误或警告"
    else:
        attention = result["verdict"] == "review" or bool(code)
        summary = boardproof.VERDICTS[result["verdict"]]
        if result.get("placement", {}).get("ok") is False:
            summary = "关键件位置待核"
        if args.intent:
            summary = "清单不符" if not result["intent"]["ok"] else "清单吻合 · " + summary
    return {"status": code, "attention": attention, "summary": summary}


def review(stream, length):
    with tempfile.TemporaryDirectory(prefix="boardproof-local-") as temp:
        meta, paths = _read_files(stream, length, Path(temp))
        args = _command(meta, paths)
        # Safe fixed local names make user-controlled file paths impossible.
        # Restore display labels in traces before evaluation using the loader hook.
        labels = {paths[f["role"]]: f["name"] for f in meta["files"]}
        cases = boardproof._cases(args, labels=labels)
        case, = cases
        result = case["result"]
        return {**_status(args, result),
                "html": report.render(cases) + "\n" + boardproof.HTML_MARK,
                "markdown": markdown_report.render(cases), "sarif": sarif.render(cases),
                "json": json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"}


def allowed_request(headers, address, key, *, post):
    host = f"127.0.0.1:{address[1]}"
    critical = ["Host", "Origin", "Content-Type", "Content-Length", "X-BoardProof-Key"]
    if hasattr(headers, "get_all") and any(len(headers.get_all(k, [])) > 1 for k in critical):
        return False
    if headers.get("Host") != host:
        return False
    if not post:
        return True
    supplied = headers.get("X-BoardProof-Key", "")
    length = headers.get("Content-Length", "")
    return (headers.get("Origin") == "http://" + host
            and headers.get("Content-Type") == "application/octet-stream"
            and "Transfer-Encoding" not in headers
            and 0 < len(length) <= 10 and length.isascii() and length.isdecimal()
            and supplied.isascii() and secrets.compare_digest(supplied, key))


class LocalServer(ThreadingHTTPServer):
    # Finish active temporary directory cleanup even when Ctrl+C stops serving.
    daemon_threads = False


class Handler(BaseHTTPRequestHandler):
    timeout = 60

    def log_message(self, *args):
        pass  # Do not log engineering filenames, headers, or submitted data.

    def begin_response(self, code, content, length, *, media_range=None):
        self.send_response(code)
        self.send_header("Content-Type", content)
        self.send_header("Content-Length", str(length))
        if content == "video/mp4":
            self.send_header("Accept-Ranges", "bytes")
            if media_range:
                self.send_header("Content-Range", media_range)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        media = "img-src data:"
        if self.path == "/index.html":
            media = "img-src 'self'; media-src 'self'"
        elif content == "video/mp4":
            # The browser's standalone media document reloads its own URL as a video.
            media = "media-src 'self'"
        self.send_header("Content-Security-Policy", f"default-src 'none'; {media}; script-src 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; connect-src 'self'; frame-src 'self'; "
                         "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()

    def send(self, code, data, content="application/json; charset=utf-8"):
        self.begin_response(code, content, len(data))
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_movie(self, asset):
        size = asset.stat().st_size
        requested = self.headers.get("Range")
        bounds = movie_range(requested, size) if requested is not None else (0, size)
        if bounds is None:
            return self.begin_response(416, "video/mp4", 0, media_range=f"bytes */{size}")
        start, stop = bounds
        partial = requested is not None
        marker = f"bytes {start}-{stop-1}/{size}" if partial else None
        self.begin_response(206 if partial else 200, "video/mp4", stop-start, media_range=marker)
        if self.command == "HEAD":
            return
        try:
            with asset.open("rb") as stream:
                stream.seek(start)
                while start < stop:
                    chunk = stream.read(min(65536, stop-start))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    start += len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass  # Seeking and closing the player can interrupt an earlier range.

    def reply(self, code, obj):
        self.send(code, json.dumps(obj, ensure_ascii=True).encode("ascii"))

    def do_GET(self):
        if not allowed_request(self.headers, self.server.server_address, self.server.key, post=False):
            return self.reply(403, {"error": "仅限本机访问"})
        if self.path == "/":
            return self.send(200, self.server.page, "text/html; charset=utf-8")
        asset = public_file(self.path)
        if asset is None:
            return self.reply(404, {"error": "没有此页面"})
        content = PUBLIC_FILES[asset.relative_to(ROOT).as_posix()]
        if content == "video/mp4":
            return self.send_movie(asset)
        data = asset.read_bytes()
        if self.path == "/index.html":
            data = data.replace('<a href="#run">本机运行</a>'.encode(),
                                '<a class="workbench" href="/">进入工作台</a>'.encode(), 1)
        self.send(200, data, content)

    do_HEAD = do_GET

    def do_POST(self):
        if self.path not in ("/review", "/boards") or not allowed_request(
                self.headers, self.server.server_address, self.server.key, post=True):
            return self.reply(403, {"error": "请从终端提供的本机地址重新打开工作台"})
        if not self.server.busy.acquire(blocking=False):
            return self.reply(409, {"error": "正在处理另一份工程，请稍后重试"})
        try:
            try:
                action = board_options if self.path == "/boards" else review
                result = action(self.rfile, int(self.headers["Content-Length"]))
            except (ValueError, RuntimeError, OverflowError) as exc:
                return self.reply(400, {"status": 2, "error": str(exc)[:800]})
            except OSError:
                return self.reply(500, {"error": "临时文件读写失败，请检查本机可用空间并重试。"})
            self.reply(200, result)
        finally:
            self.server.busy.release()


def main():
    argparse.ArgumentParser(description="启动本机 BoardProof 工作台。只监听 127.0.0.1，按 Ctrl+C 结束。").parse_args()
    with LocalServer(("127.0.0.1", 0), Handler) as server:
        server.key = secrets.token_urlsafe(32)
        server.busy = Lock()
        server.page = page(server.key)
        print(f"在本机浏览器打开 http://127.0.0.1:{server.server_port}/", flush=True)
        print(f"示例与实录 http://127.0.0.1:{server.server_port}/index.html", flush=True)
        print("按 Ctrl+C 结束本次工作台。仅处理本机选择的文件。", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
