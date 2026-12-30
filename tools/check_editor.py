"""离线比对文件夹工程与 tools/editor_pins.js 的 JLCEDA Pro CLI 原始 JSON。"""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.loader import load
from src.editor_export import read_export


PREVIEW = 5


def _summary(name, pins):
    return dict(pcb=name, parts=len({ref for ref, _ in pins}), pins=len(pins),
                unassigned=sum(net == "" for net in pins.values()))


def check(project, export, pcb=None):
    """Compare logical pins, preserving empty networks and missing endpoints."""
    project = Path(project)
    if not project.is_dir() and project.suffix.lower() != ".eprj3":
        raise ValueError("请指定文件夹工程目录或 .eprj3 索引")
    board = load(project, pcb)
    name, editor = read_export(export)
    source = {(part["ref"], pin): net for part in board["parts"] for pin, net in part["pins"].items()}
    preview = []
    if board["name"] != name:
        preview.append(f"PCB 名称不同，工程 {board['name']!r}，编辑器 {name!r}")
    count = 0
    for key in sorted(source.keys() | editor.keys()):
        # Every net is a string. None is reserved for absent endpoints.
        if source.get(key) == editor.get(key):
            continue
        count += 1
        if len(preview) < PREVIEW:
            left = repr(source[key]) if key in source else "缺失"
            right = repr(editor[key]) if key in editor else "缺失"
            preview.append(f"位号 {key[0]!r} 引脚 {key[1]!r}，工程 {left}，编辑器 {right}")
    return dict(ok=board["name"] == name and count == 0,
                project=_summary(board["name"], source), editor=_summary(name, editor),
                pin_differences=count, preview=preview)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("project", type=Path, help="工程根目录或 .eprj3 索引")
    parser.add_argument("json", type=Path, help="已导出的 CLI JSON 文件")
    parser.add_argument("--pcb", help="工程中的 PCB 名称或 UUID")
    args = parser.parse_args(argv)
    try:
        result = check(args.project, args.json, args.pcb)
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    left, right = result["project"], result["editor"]
    verdict = "一致" if result["ok"] else "不一致"
    print(f"{verdict} · {left['pcb']!r} · 工程/编辑器 · 元件 {left['parts']}/{right['parts']}，"
          f"逻辑引脚 {left['pins']}/{right['pins']}，空网引脚 {left['unassigned']}/{right['unassigned']}，"
          f"差异引脚 {result['pin_differences']}")
    for line in result["preview"]:
        print(line)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
