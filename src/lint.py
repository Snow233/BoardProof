"""Static electrical-structure checks for one parsed BoardProof board.

The revision comparator answers whether two boards differ.  This module checks
whether one board has suspicious declarations before it is compared or handed
to manufacturing.  It deliberately works from the normalized loader output,
while accepting a small amount of malformed in-memory data so callers can
report duplicate and missing declarations instead of crashing.

The checks are conservative.  An empty network is reported as a warning
finding because an intentionally unconnected pin is common.  Named singleton
networks are warnings with a note that test points and connector stubs may be
valid.  Neither rule is presented as a definitive electrical error.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from .review import endpoint_label


_RULE_PREFIX = "boardproof/lint/"
_NO_CONNECT = {
    "NC", "N.C.", "NOCONNECT", "NO_CONNECT", "NO-CONNECT", "NOT_CONNECTED",
    "NOT-CONNECTED", "UNCONNECTED", "UNUSED", "DUMMY",
}

_SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


def _rule(name: str) -> str:
    return _RULE_PREFIX + name


def _source(board: Mapping[str, Any], ref: str, pin: str) -> dict[str, Any] | None:
    trace = board.get("trace")
    if not isinstance(trace, Mapping):
        return None
    file = trace.get("file")
    lines = trace.get("lines")
    if not file or not isinstance(lines, Mapping):
        return None
    ref_lines = lines.get(ref)
    if not isinstance(ref_lines, Mapping):
        return None
    values = ref_lines.get(pin)
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        return None
    clean = [line for line in values if type(line) is int and line >= 1]
    if not clean:
        return None
    return {"file": str(file), "lines": clean.copy()}


def _finding(board: Mapping[str, Any], *, severity: str, rule: str,
             ref: str = "", pin: str = "", net: str = "", message: str,
             **extra: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "severity": severity,
        "rule": _rule(rule),
        "ref": ref,
        "pin": pin,
        "net": net,
        "message": message,
    }
    source = _source(board, ref, pin) if ref and pin else None
    if source:
        item["source"] = source
    item.update(extra)
    return item


def _parts(board: Mapping[str, Any]) -> list[Any]:
    parts = board.get("parts")
    if isinstance(parts, Sequence) and not isinstance(parts, (str, bytes)):
        return list(parts)
    return []


def _pin_entries(value: Any) -> tuple[list[tuple[str, Any]], list[str], bool]:
    """Return entries, duplicate pin names, and whether a declaration exists.

    Normalized boards use a dict.  A list of ``[pin, net]`` pairs is accepted
    for diagnostics only, allowing the lint to identify duplicate declarations
    in data supplied directly by an integration test or custom importer.
    """
    if isinstance(value, Mapping):
        return [(str(pin), net) for pin, net in value.items()], [], True
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        entries: list[tuple[str, Any]] = []
        seen: set[str] = set()
        duplicates: list[str] = []
        for row in value:
            if isinstance(row, Sequence) and not isinstance(row, (str, bytes)) and len(row) == 2:
                pin = str(row[0])
                if pin in seen and pin not in duplicates:
                    duplicates.append(pin)
                seen.add(pin)
                entries.append((pin, row[1]))
        return entries, duplicates, True
    return [], [], False


def _is_no_connect(name: str) -> bool:
    normalized = name.strip().upper().replace(" ", "_")
    return normalized in _NO_CONNECT


def _network_finding(board, net, rows, *, shared_nc):
    """Keep one finding per net and include every pad row, even on one part."""
    ref = rows[0][0]
    endpoints = [dict(ref=r, pin=p) for r, p in rows]
    references = {r for r, _ in rows}
    locations = [_source(board, r, p) for r, p in rows]
    lines = sorted({n for source in locations if source for n in source["lines"]})
    preview = "、".join(endpoint_label(r, p) for r, p in rows[:6])
    if len(rows) > 6:
        preview += f" 等 {len(rows)} 脚"
    if shared_nc:
        message = f"多个引脚共用名为 {net} 的网络（{preview}），请核实是否误并网"
    else:
        message = f"网络 {net} 的端点都在同一器件上（{preview}），请核实局部连接"
    finding = _finding(
        board, severity="warning" if shared_nc else "info",
        rule="shared-nc-net" if shared_nc else "local-net", ref=ref,
        net=net, message=message, endpoints=endpoints,
        endpoint_count=len(rows), component_count=len(references))
    if len(references) == 1:
        finding["pins"] = [p for _, p in rows]
    if lines:
        finding["source"] = {"file": str(board["trace"]["file"]), "lines": lines}
    return finding


def _sort_key(item: Mapping[str, Any]) -> tuple[Any, ...]:
    return (_SEVERITY_ORDER.get(str(item.get("severity")), 99),
            str(item.get("rule", "")), str(item.get("ref", "")),
            str(item.get("pin", "")), str(item.get("net", "")),
            str(item.get("message", "")))


def findings(board: Mapping[str, Any], *, ignore_unconnected: Sequence[tuple[str, str]] = ()) -> list[dict[str, Any]]:
    """Return deterministic static-lint findings for one parsed board.

    ``ignore_unconnected`` contains ``(ref, pin)`` pairs that the project has
    explicitly documented as intentional no-connect pins.  Empty networks are
    otherwise warnings with an explicit NC note, so a caller can review them
    while distinguishing them from structural errors.
    """
    if not isinstance(board, Mapping):
        raise TypeError("board 应为对象")

    ignored = {(str(ref), str(pin)) for ref, pin in ignore_unconnected}
    issues: list[dict[str, Any]] = []
    endpoints: dict[str, list[tuple[str, str]]] = defaultdict(list)
    refs_seen: dict[str, int] = {}
    uids_seen: dict[str, int] = {}

    for index, raw in enumerate(_parts(board)):
        if not isinstance(raw, Mapping):
            issues.append(_finding(board, severity="error", rule="invalid-part",
                                   message=f"第 {index + 1} 个元件记录不是对象", index=index))
            continue
        ref = str(raw.get("ref") or "")
        uid = str(raw.get("uid") or "")
        if not ref:
            issues.append(_finding(board, severity="error", rule="missing-reference",
                                   message=f"第 {index + 1} 个元件缺少位号", index=index))
        elif ref in refs_seen:
            issues.append(_finding(board, severity="error", rule="duplicate-reference",
                                   ref=ref, message=f"位号 {ref} 重复声明", index=index,
                                   first_index=refs_seen[ref]))
        else:
            refs_seen[ref] = index
        if uid:
            if uid in uids_seen:
                issues.append(_finding(board, severity="error", rule="duplicate-uid",
                                       ref=ref, message=f"元件 uid {uid} 重复声明", index=index,
                                       uid=uid, first_index=uids_seen[uid]))
            else:
                uids_seen[uid] = index

        pin_entries, duplicate_pins, declared = _pin_entries(raw.get("pins"))
        if not declared:
            issues.append(_finding(board, severity="error", rule="missing-pin-declaration",
                                   ref=ref, message=f"{ref or f'第 {index + 1} 个元件'}缺少 pins 引脚声明",
                                   index=index))
            continue
        if not pin_entries:
            issues.append(_finding(board, severity="warning", rule="missing-pin-declaration",
                                   ref=ref, message=f"{ref or f'第 {index + 1} 个元件'}没有引脚记录",
                                   index=index))
        for pin in duplicate_pins:
            issues.append(_finding(board, severity="error", rule="duplicate-pin-declaration",
                                   ref=ref, pin=pin, message=f"{ref}.{pin} 重复声明",
                                   index=index))

        for pin, raw_net in pin_entries:
            pin = str(pin)
            if raw_net is None:
                issues.append(_finding(board, severity="error", rule="invalid-net-declaration",
                                       ref=ref, pin=pin, message=f"{ref}.{pin} 缺少网络字段",
                                       index=index))
                continue
            net = str(raw_net).strip()
            if not net:
                if (ref, pin) not in ignored:
                    issues.append(_finding(
                        board, severity="warning", rule="unassigned-pin", ref=ref, pin=pin,
                        message=f"{ref}.{pin} 未分配网络，可能是有意 NC 引脚",
                        uid=uid, index=index, intentional_unconnected_possible=True))
                continue
            endpoints[net].append((ref, pin))

    for net in sorted(endpoints):
        rows = sorted(endpoints[net])
        if _is_no_connect(net):
            if len(rows) > 1:
                issues.append(_network_finding(board, net, rows, shared_nc=True))
        elif len(rows) == 1:
            ref, pin = rows[0]
            issues.append(_finding(
                board, severity="warning", rule="singleton-net", ref=ref, pin=pin, net=net,
                message=f"网络 {net} 只有一个端点，可能是悬空或遗漏连接",
                endpoint_count=1, component_count=1,
                possible_testpoint_or_connector=True))
        elif rows[0][0] == rows[-1][0]:
            issues.append(_network_finding(board, net, rows, shared_nc=False))

    issues.sort(key=_sort_key)
    return issues


def summary(items):
    """Expose the same gate in JSON, human-readable reports and strict mode."""
    counts = Counter(item["severity"] for item in items)
    return {
        "counts": {"error": counts["error"], "warning": counts["warning"],
                   "info": counts["info"], "total": len(items)},
        "ok": not (counts["error"] or counts["warning"]),
    }


def scan(board: Mapping[str, Any], *, ignore_unconnected: Sequence[tuple[str, str]] = ()) -> dict[str, Any]:
    """Return a JSON-ready static-lint report for one board."""
    items = findings(board, ignore_unconnected=ignore_unconnected)
    return {
        "version": 1,
        "board": {
            "name": str(board.get("name", "")),
            "format": str(board.get("format", "")),
            "parts": len(_parts(board)),
        },
        "findings": items,
        **summary(items),
    }


lint = scan
lint_board = scan


__all__ = ["findings", "scan", "lint", "lint_board"]
