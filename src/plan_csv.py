"""Compile an independently written approval sheet using only the old board."""
import csv
from pathlib import Path

from src.materials import FIELDS
from src.review import compare


_HEADER = ["kind", "ref", "pin", "before", "after"]
_ATTRIBUTES = set(FIELDS)
_MOVES = {"swap", "reroute", "attach", "detach"}


def _rows(path):
    # One physical line per approval. Decode per line to locate encoding errors.
    try:
        lines = Path(path).read_bytes().splitlines()
    except OSError as exc:
        raise ValueError(f"CSV 清单读取失败，{exc}") from exc
    if not lines:
        raise ValueError("CSV 第 1 行缺少表头 kind,ref,pin,before,after")
    for number, data in enumerate(lines, 1):
        where = f"CSV 第 {number} 行"
        try:
            line = data.decode("utf-8-sig" if number == 1 else "utf-8")
            row = next(csv.reader([line], strict=True))
        except (UnicodeError, csv.Error) as exc:
            raise ValueError(f"{where} 应为单行 UTF-8 CSV，{exc}") from exc
        if number == 1:
            if row != _HEADER:
                raise ValueError(f"{where} 表头必须为 kind,ref,pin,before,after")
            continue
        if len(row) != len(_HEADER):
            raise ValueError(f"{where} 应有 5 列，实际 {len(row)} 列")
        for field, value in zip(_HEADER, row):
            if value.strip() != value or not value.isprintable() or "*" in value or "?" in value:
                raise ValueError(f"{where} {field} 禁止首尾空白、不可见字符或通配符")
        yield number, row


def compile_approvals(before, path):
    """Compile the old-board approvals and retain each physical row separately."""
    target = {p["ref"]: dict(p, pins=p["pins"].copy()) for p in before["parts"]}
    pending = {}
    for number, (kind, ref, pin, old, new) in _rows(path):
        where = f"CSV 第 {number} 行"
        if kind not in _ATTRIBUTES and kind != "net":
            raise ValueError(f"{where} kind 仅支持 net、" + "、".join(FIELDS))
        if ref not in target:
            raise ValueError(f"{where} 旧板没有位号 {ref!r}")
        part = target[ref]
        if kind == "net":
            if not pin or pin not in part["pins"]:
                raise ValueError(f"{where} 旧板 {ref} 没有引脚 {pin!r}")
            fields, field = part["pins"], pin
        else:
            if pin:
                raise ValueError(f"{where} {kind} 的 pin 必须留空")
            fields, field = part, kind
        key = kind, ref, pin
        if key in pending:
            raise ValueError(f"{where} 与第 {pending[key]} 行重复指定同一项")
        if old != fields.get(field, ""):
            raise ValueError(f"{where} before 写为 {old!r}，旧板实际为 {fields.get(field, '')!r}")
        if new == old:
            raise ValueError(f"{where} before 与 after 相同")
        pending[key] = number
        fields[field] = new
    if not pending:
        raise ValueError("CSV 第 2 行缺少变更，清单至少需要一项")

    # Apply all edits together so reciprocal moves become swaps and shared
    # connections are counted only once. Never approve inferred renames.
    result = compare(before, dict(name=before["name"], format=before["format"],
                                  parts=list(target.values())))
    changes, sources = [], {}
    for issue in result["issues"]:
        kind = issue["kind"]
        if kind in ("net_rename", "net_candidate"):
            continue  # The suppressed pin rows remain in pending below.
        move = kind in _MOVES
        key = "net" if move else kind, issue["ref"], issue["pin"]
        if key not in pending:
            raise ValueError("CSV 模拟出现未指定的变更，请改用 JSON 清单")
        sources[kind, issue["ref"], issue["pin"]] = {
            "file": Path(path).name, "lines": [pending.pop(key)]}
        keys = _HEADER + ["before_ref", "after_ref"] + (["mate"] if move else [])
        changes.append({name: issue[name] for name in keys})
    if pending:
        number = next(iter(pending.values()))
        raise ValueError(f"CSV 第 {number} 行涉及网络改名或疑似改名，无法逐脚核验，请改用 JSON 清单")
    return dict(version=1, lost=result["lost"], gained=result["gained"], changes=changes), sources


def compile_plan(before, path):
    """Return an unbound version-1 plan without inspecting the revised board."""
    return compile_approvals(before, path)[0]
