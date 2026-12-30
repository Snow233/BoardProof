"""离线比对文件夹工程与 tools/editor_pins.js 的 JLCEDA Pro CLI 原始 JSON。"""

import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.loader import load


PREVIEW = 5


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"导出 JSON 键重复 {key!r}")
        obj[key] = value
    return obj


def _invalid_number(value):
    raise ValueError(f"导出 JSON 数值无效 {value!r}")


def _text(value, field, *, empty=False):
    if (not isinstance(value, str) or (not empty and not value) or value != value.strip()
            or re.search(r"[\x00-\x1f\ud800-\udfff]", value)):
        raise ValueError(f"导出数据的 {field} 无效")
    return value


def read_export(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_unique,
                     parse_constant=_invalid_number)
    if not isinstance(raw, dict) or raw.get("ok") is not True:
        raise ValueError("需要成功执行 editor_pins.js 的原始 CLI JSON")
    if raw.keys() - {"ok", "value", "logs", "durationMs"}:
        raise ValueError("CLI JSON 含有未知字段")
    duration = raw.get("durationMs", 0)
    if (not isinstance(raw.get("logs", []), list) or type(duration) not in (int, float)
            or not 0 <= duration < float("inf")):
        raise ValueError("CLI JSON 元数据无效")
    value = raw.get("value")
    if not isinstance(value, dict) or value.keys() != {"pcb", "parts"}:
        raise ValueError("CLI value 需要且仅应包含 pcb 和 parts")
    pcb = _text(value["pcb"], "pcb")
    if not isinstance(value["parts"], list) or not value["parts"]:
        raise ValueError("导出数据没有元件数组或数组为空")

    pins = {}
    refs = set()
    for i, part in enumerate(value["parts"]):
        if not isinstance(part, dict) or part.keys() != {"ref", "pads"}:
            raise ValueError(f"parts[{i}] 需要且仅应包含 ref 和 pads")
        ref = _text(part["ref"], f"parts[{i}].ref")
        if ref.endswith("?") or ref in refs:
            raise ValueError(f"位号 {ref!r} 未分配或重复")
        refs.add(ref)
        if not isinstance(part["pads"], list) or not part["pads"]:
            raise ValueError(f"{ref!r} 缺少焊盘记录")
        for j, pair in enumerate(part["pads"]):
            field = f"{ref!r} pads[{j}]"
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError(f"{field} 应为编号与网络组成的二元数组")
            pin = _text(pair[0], field + " 编号")
            net = _text(pair[1], field + " 网络", empty=True)
            # Multiple physical pads may implement a single numbered pin.
            if pins.setdefault((ref, pin), net) != net:
                raise ValueError(f"{ref!r} 引脚 {pin!r} 的物理焊盘网络冲突")
    return pcb, pins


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
