"""用 JLCEDA Pro 桌面 CLI 复验官方 eprj3-example 及其改动副本。"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.check_editor import check
from tools.check_reference import PINS, fingerprint, load, pin_map, read_pads, require
from src.review import compare


def run(executable, *args):
    proc = subprocess.run([str(executable), *map(str, args)], capture_output=True,
                          encoding="utf-8", timeout=120)
    if proc.returncode:
        raise ValueError(f"CLI {args[0]} 执行异常 {proc.stderr[:300]}")
    result = json.loads(proc.stdout)
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise ValueError(f"CLI {args[0]} 操作失败")
    return result


def export(executable, index, destination, schematic=None):
    response = run(executable, "open", "--path", index, "--mode", "offline", "--headless")
    data = response["value"]
    session = str(data["sessionId"])
    try:
        require(data["headless"] is True and str(data["mode"]).upper() == "OFFLINE",
                "需要离线无窗口模式")
        require(Path(data["path"]).resolve() == index.resolve(), "编辑器打开的不是本次副本")
        script = Path(__file__).with_name("editor_pins.js").resolve()
        rows = run(executable, "invoke", "--session", session, "--code-file", script)
        destination.write_text(json.dumps(rows, ensure_ascii=True), encoding="utf-8")
        if schematic:
            script = Path(__file__).with_name("editor_schematic.js").resolve()
            netlist = run(executable, "invoke", "--session", session, "--code-file", script)
            schematic.write_text(json.dumps(netlist, ensure_ascii=True), encoding="utf-8")
    finally:
        run(executable, "session", "close", "--session", session)


def modify(pcb):
    lines = pcb.read_bytes().decode("utf-8").split("\n")
    pads = read_pads(lines)
    for pin, replace in [(("C1", "1"), ""), (("R2", "2"), "GND")]:
        row, original = pads[pin]
        field = f'"padNet":"{original}"'
        require(lines[row].count(field) == 1, f"焊盘字段与预期不符 {pin}")
        lines[row] = lines[row].replace(field, f'"padNet":"{replace}"')
    pcb.write_bytes("\n".join(lines).encode("utf-8"))


def exercise(executable, root, temp, with_schematic=False):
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
        # Use a separate snapshot for comparison. The editor may reserialize its copy.
        snapshot = temp / f"snapshot-{n}"
        shutil.copytree(copy, snapshot)
        out = temp / f"pins-{n}.json"
        schematic = temp / f"schematic-{n}.json" if with_schematic else None
        export(executable, index, out, schematic)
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
    args = parser.parse_args()
    try:
        root = args.project.resolve(strict=True)
        executable = args.eda.resolve(strict=True)
        require(root.is_dir() and (root / "eprj3-example.eprj3").is_file(), "请指定官方示例目录")
        old = fingerprint(root)
        try:
            with tempfile.TemporaryDirectory(prefix="boardproof-eda-") as temp:
                exercise(executable, root, Path(temp), args.with_schematic)
        finally:
            require(old == fingerprint(root), "原始样例文件已改变")
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"FAIL  {error}\n")
    print("PASS  原始工程文件摘要未变")


if __name__ == "__main__":
    main()
