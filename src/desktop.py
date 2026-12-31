"""Read a trusted JLCEDA project through a disposable offline CLI session."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from src.editor_export import read_export
from src.loader import _json, _object, _select_pcb, _text, _unique, load


SCRIPTS = Path(__file__).resolve().parents[1] / "tools"


def _run(executable, *args):
    operation = args[0]
    try:
        proc = subprocess.run([str(executable), *map(str, args)], capture_output=True,
                              encoding="utf-8", timeout=120)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"嘉立创 EDA {operation} 超时，请检查客户端与会话状态") from exc
    if proc.returncode:
        raise ValueError(f"嘉立创 EDA {operation} 失败，{proc.stderr.strip()[:240]}")
    try:
        result = json.loads(proc.stdout, object_pairs_hook=_unique)
    except ValueError as exc:
        raise ValueError(f"嘉立创 EDA {operation} 未返回有效 JSON") from exc
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise ValueError(f"嘉立创 EDA {operation} 操作失败，请检查客户端版本、工程和图纸")
    return result


def export(executable, index, destination, schematic=None, *, selection=None, placement=None):
    """Export from an already disposable copy. Close only its confirmed session."""
    opened = _run(executable, "open", "--path", index, "--mode", "offline", "--headless")
    data = _object(opened.get("value"), "EDA open.value")
    session = _text(data.get("sessionId"), "会话 ID", required=True)
    if not isinstance(data.get("path"), str) or Path(data["path"]).resolve() != index.resolve():
        raise ValueError("编辑器没有打开指定副本，未操作未确认归属的会话")

    def invoke(script, path, args):
        flags = ["--args", json.dumps(args, ensure_ascii=True)] if args else []
        result = _run(executable, "invoke", "--session", session, "--code-file", SCRIPTS / script, *flags)
        path.write_text(json.dumps(result, ensure_ascii=True), encoding="utf-8")

    try:
        if data.get("headless") is not True or str(data.get("mode")).upper() != "OFFLINE":
            raise ValueError("编辑器未使用离线无窗口模式")
        pcb, sch = {}, {}
        if selection:
            pcb = {"pcb": selection["pcb_id"], "expectedUuid": selection["pcb_id"]}
            sch = {"schematic": selection["schematic_id"], "expectedUuid": selection["schematic_id"],
                   "expectedPages": list(selection["pages"])}
        invoke("editor_pins.js", destination, pcb)
        if placement:
            invoke("editor_pins.js", placement, {**pcb, "placementOnly": True})
        if schematic:
            invoke("editor_schematic.js", schematic, sch)
    finally:
        _run(executable, "session", "close", "--session", session)


def _filename(value, field):
    name = _text(value, field, required=True)
    if name in (".", "..") or not name.isprintable() or any(c in name for c in "/\\:"):
        raise ValueError(f"{field} 含非法路径字符")
    return name


def _index(project):
    if project.is_symlink():
        raise ValueError("桌面核对请直接选择工程目录或索引，不能使用符号链接")
    if project.is_dir():
        indexes = [p for p in project.iterdir() if p.suffix.lower() == ".eprj3"]
        if len(indexes) != 1:
            raise ValueError("工程目录中须有且仅有一个 .eprj3 索引")
        project = indexes[0]
    if project.is_symlink() or project.suffix.lower() != ".eprj3" or not project.is_file():
        raise ValueError("--eda 仅支持受信任的本地文件夹工程或 .eprj3 索引")
    return project.resolve()


def select_documents(index, pcb=None, schematic=None):
    """Pair by the board group, never by tree order or simulation names."""
    pcb_id, title = _select_pcb(index, pcb)
    _filename(title, "PCB 名称")
    profile = _object(_json(index).get("profile"), "profile")
    group = profile["pcbs"][pcb_id].get("board")
    boards = _object(profile.get("boards"), "profile.boards")
    if not isinstance(group, str) or not group or group not in boards:
        raise ValueError("所选 PCB 缺少有效板组，无法自动核对，请导出原理图网表使用 --sync")
    board = _object(boards[group], "板组")
    if board.get("uuid", group) != group:
        raise ValueError("板组 UUID 与索引不一致")
    choices = {}
    for key, entry in _object(profile.get("schematics"), "profile.schematics").items():
        if _object(entry, "原理图").get("board") != group:
            continue
        if not key or entry.get("uuid", key) != key:
            raise ValueError("原理图 UUID 与索引不一致")
        choices[key] = _filename(entry.get("name"), "原理图名称")
    matches = [(k, v) for k, v in choices.items() if schematic is None or schematic in (k, v)]
    if len(matches) != 1:
        options = "、".join(choices.values()) or "无"
        raise ValueError(f"请用 --schematic 指定所选 PCB 同板组的唯一原理图，可选 {options}")
    sch_id, name = matches[0]
    pages = {}
    for key, page in _object(profile.get("sheets"), "profile.sheets").items():
        if _object(page, "图页").get("schematic_uuid") != sch_id:
            continue
        if not key or page.get("uuid", key) != key:
            raise ValueError("图页 UUID 与索引不一致")
        pages[key] = _filename(page.get("title"), "图页名称")
    if not pages or len({v.casefold() for v in pages.values()}) != len(pages):
        raise ValueError("原理图没有图页或图页名称重复")
    return dict(pcb_id=pcb_id, pcb=title, schematic_id=sch_id, schematic=name, pages=pages)


def _sources(index, choice):
    sch = Path("sch") / choice["schematic"]
    files = [Path(index.name), Path("pcb") / (choice["pcb"] + ".epcb2")]
    files.extend(sch / (title + ".esch2") for title in choice["pages"].values())
    for ext in (".evar", ".ecfg"):
        file = sch / (choice["schematic"] + ext)
        if (index.parent / file).exists():
            files.append(file)
    for relative in files:
        path = index.parent
        for piece in relative.parts:
            path = path / piece
            if path.is_symlink():
                raise ValueError(f"副本输入不能使用符号链接 {relative}")
        if not path.is_file() or not path.resolve().is_relative_to(index.parent):
            raise ValueError(f"缺少受信任的工程文件 {relative}")
    return files


def _digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.digest()


def check_project(project, executable, pcb=None, schematic=None):
    """Read only selected design files. Reject inconsistent editor snapshots."""
    index = _index(project)
    executable = executable.resolve(strict=True)
    if not executable.is_file():
        raise ValueError("--eda 需要客户端 CLI 可执行文件路径")
    choice = select_documents(index, pcb, schematic)
    files = _sources(index, choice)
    with tempfile.TemporaryDirectory(prefix="boardproof-sync-") as tmp:
        work = Path(tmp)
        copy = work / "project"
        hashes = {}
        for relative in files:
            target = copy / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(index.parent / relative, target)
            hashes[relative] = _digest(target)
        snapshot = copy / index.name
        if select_documents(snapshot, pcb, schematic) != choice:
            raise ValueError("复制期间工程索引发生变化，请保存后重试")
        # Parse before the editor can reserialize its own copy.
        right = load(snapshot, choice["pcb_id"])
        pins, netlist = work / "pads.json", work / "schematic.json"
        try:
            export(executable, snapshot, pins, netlist, selection=choice)
            name, actual = read_export(pins)
            expected = {(p["ref"], pin): net for p in right["parts"] for pin, net in p["pins"].items()}
            if name != right["name"] or actual != expected:
                raise ValueError("编辑器 PCB 焊盘与源文件记录不一致，停止核对，请检查版本与选板")
            left = load(netlist)
            if left["format"] != "jlceda":
                raise ValueError("未取得 JLCEDA 格式原理图网表")
            left["name"] = choice["schematic"]
            left["document_id"] = choice["schematic_id"]
        finally:
            if (_sources(index, choice) != files or
                    any(_digest(index.parent / file) != value for file, value in hashes.items())):
                raise ValueError("核对期间原工程文件发生变化，未写入报告，请保存后重新运行")
    evidence = {"pcb": name, "schematic": left["name"], "pages": len(choice["pages"]),
                "verified_pins": len(actual), "verified_files": len(files)}
    return left, right, evidence
