"""用 JLCEDA Pro 桌面 CLI 复验官方 eprj3-example 及其改动副本。"""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.check_editor import check
from tools.check_reference import PINS, REFS, fingerprint, load, pin_map, read_pads, require
from src.review import compare
from src.desktop import export


def modify(pcb):
    lines = pcb.read_bytes().decode("utf-8").split("\n")
    pads = read_pads(lines)
    for pin, replace in [(("C1", "1"), ""), (("R2", "2"), "GND")]:
        row, original = pads[pin]
        field = f'"padNet":"{original}"'
        require(lines[row].count(field) == 1, f"焊盘字段与预期不符 {pin}")
        lines[row] = lines[row].replace(field, f'"padNet":"{replace}"')
    pcb.write_bytes("\n".join(lines).encode("utf-8"))


def shift_components(pcb):
    """Only for the named reference design in the private working copy."""
    board = load(pcb)
    lines = pcb.read_bytes().decode("utf-8").split("\n")
    # Two rotations are controls. The editor may wrap them around a turn.
    changes = {"C1": (100, 0, 2, -45), "R1": (60, -80, 1, 90), "R2": (0, 0, 2, 90),
               "R3": (0, 0, 1, 270), "L1": (0, 0, 1, 450), "R4": (0, 0, 1, -270)}
    for ref, (dx, dy, layer, angle) in changes.items():
        row, = board["trace"]["fields"][ref]["uid"]
        head, raw = lines[row - 1].split("||", 1)
        body = json.loads(raw.strip().removesuffix("|"))
        require(json.loads(head)["type"] == "COMPONENT" and body["layerId"] == 1 and body["angle"] == 90,
                f"{ref} 的初始位置与官方样例不匹配")
        body.update(x=round(body["x"] + dx, 6), y=round(body["y"] + dy, 6), layerId=layer, angle=angle)
        lines[row - 1] = head + "||" + json.dumps(body, ensure_ascii=False, separators=(",", ":")) + "|"
    pcb.write_bytes("\n".join(lines).encode("utf-8"))


def check_anchors(board, value):
    """Compare every editor component, failing on duplicate, absent or invalid readings."""
    expected = {p["ref"]: p for p in board["parts"]}
    require(isinstance(value, dict) and board["name"] == value.get("pcb") and
            isinstance(value.get("rows"), list), "未取得同一块板的编辑器位置读数")
    for row in value["rows"]:
        require(isinstance(row, list) and len(row) == 5 and isinstance(row[0], str)
                and row[0] in expected, "编辑器位号重复或与磁盘不符")
        ref, x, y, layer, angle = row
        part = expected.pop(ref)
        direction = board["orientation"][ref]
        require(all(type(t) in (int, float) and math.isfinite(t) for t in [x, y, angle])
                and type(layer) is int and layer == direction["layer_id"]
                and math.hypot(x-part["x"], y-part["y"]) <= 1e-6
                and abs(math.remainder(angle-direction["angle_deg"], 360)) <= 1e-6,
                f"{ref} 锚点、角度或板面与编辑器不符")
    require(not expected, "编辑器位置读数缺少器件")


def exercise(executable, root, temp, with_schematic=False, with_placement=False):
    require(pin_map(load(root)) == PINS, "请指定官方 eprj3-example 示例目录")
    require(not any(p.is_symlink() for p in root.rglob("*")), "测试工程不能含符号链接")
    projects, exports = [], []
    for n in range(2):
        copy = temp / f"board-{n}"
        shutil.copytree(root, copy)
        index, = copy.glob("*.eprj3")
        pcb, = (copy / "pcb").glob("*.epcb2")
        if n:
            modify(pcb)
            if with_placement:
                shift_components(pcb)
        # Use a separate snapshot for comparison. The editor may reserialize its copy.
        snapshot = temp / f"snapshot-{n}"
        shutil.copytree(copy, snapshot)
        out = temp / f"pins-{n}.json"
        schematic = temp / f"schematic-{n}.json" if with_schematic else None
        anchors = temp / f"anchors-{n}.json" if with_placement else None
        export(executable, index, out, schematic, placement=anchors)
        if anchors:
            check_anchors(load(snapshot), json.loads(anchors.read_text(encoding="utf-8"))["value"])
            print(f"PASS  工程 {n} × 编辑器  12 件锚点、角度与板面一致")
        if schematic:
            sch = load(schematic)
            require(pin_map(sch) == PINS, "原理图网表与官方示例的已知端点不符")
            report = compare(sch, load(snapshot), sync=True)
            expected = [("C1", "1", "GND", ""), ("R2", "2", "VCC", "GND")] if n else []
            actual = [(i["ref"], i["pin"], i["before"], i["after"]) for i in report["issues"]]
            require(expected == actual and report["sync"]["ok"] == (n == 0)
                    and report["sync"]["same"] == 24 - len(expected), "原理图与 PCB 核对结果不符")
            print(f"PASS  原理图 × 工程 {n}  24 脚，差异 {len(expected)} 脚")
        projects.append(snapshot)
        exports.append(out)
    delta = compare(*map(load, projects))
    if with_placement:
        review = compare(*map(load, projects), placement=REFS)
        changes = {i["ref"]: i["placement"] for i in review["issues"] if i["kind"] == "placement"}
        require({r: v["flags"] for r, v in changes.items()} == {
            "C1": ["moved", "rotated", "flipped"], "R1": ["moved"], "R2": ["flipped"], "R3": ["rotated"]},
            "关键件位置变化与注入记录不符")
        require(all(changes[r]["distance_mm"] == 2.54 for r in ("C1", "R1")), "位移换算不符")
        print("PASS  关键件位置  2 件移位、2 件转角、2 件翻面，共 4 件变化，等角对照 2 件未误报")
    require([(i["ref"], i["pin"], i["before"], i["after"]) for i in delta["issues"]] ==
            [("C1", "1", "GND", ""), ("R2", "2", "VCC", "GND")], "未准确注入两处改动")
    for i, project in enumerate(projects):
        for j, out in enumerate(exports):
            result = check(project, out)
            ok = i == j
            require(result["ok"] == ok and result["pin_differences"] == (0 if ok else 2)
                    and result["editor"]["pins"] == 24 and result["editor"]["unassigned"] == j,
                    f"对照结果异常 {result}")
            print(f"PASS  工程 {i} × 编辑器 {j}  24 脚，差异 {result['pin_differences']} 脚")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="官方 eprj3-example 目录")
    parser.add_argument("--eda", required=True, type=Path, help="桌面客户端 CLI 可执行文件路径")
    parser.add_argument("--with-schematic", action="store_true", help="同时从编辑器导出原理图网表，逐脚核对 PCB")
    parser.add_argument("--with-placement", action="store_true", help="在改动副本上另测移位、角度与翻面，逐件核对编辑器读数")
    args = parser.parse_args()
    try:
        root = args.project.resolve(strict=True)
        executable = args.eda.resolve(strict=True)
        require(root.is_dir() and (root / "eprj3-example.eprj3").is_file(), "请指定官方示例目录")
        old = fingerprint(root)
        try:
            with tempfile.TemporaryDirectory(prefix="boardproof-eda-") as temp:
                exercise(executable, root, Path(temp), args.with_schematic, args.with_placement)
        finally:
            require(old == fingerprint(root), "原始样例文件已改变")
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"FAIL  {error}\n")
    print("PASS  原始工程文件摘要未变")


if __name__ == "__main__":
    main()
