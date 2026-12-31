"""Package a review as a self-contained local document."""
import json
from pathlib import Path


def render(cases):
    if not cases:
        raise ValueError("报告需要至少一个对比结果")
    root = Path(__file__).parent
    page = (root / "report.html").read_text(encoding="utf-8")
    js = "\n".join((root / name).read_text(encoding="utf-8")
                   for name in ("catalog.js", "navigation.js", "explorer.js", "feedback.js",
                                "restore.js", "brief.js", "report.js"))
    # Never interpolate project text into script source, HTML or SVG markup.
    data = json.dumps(cases, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    data = data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    return page.replace("@@SCRIPT@@", js).replace("@@DATA@@", data)
