"""Match a reviewed, versioned change list against a fresh compare() result."""
from collections import Counter
import json
from pathlib import Path
import re

from src.materials import FIELDS
from src.review import INFO, PIN_KINDS, LABELS, _align, _field_sources


_HEADER = {"version", "lost", "gained", "changes"}
_DIGESTS = ("before_sha256", "after_sha256")
_COMMON = ("kind", "ref", "pin", "before", "after")
_REFS = ("before_ref", "after_ref")
_SIZES = ("anchors", "size_before", "size_after")
_EXTRA = {
    "net_candidate": _SIZES,
    "placement": _REFS,
    "part_added": ("after_ref",),
    "part_removed": ("before_ref",),
    **{k: _REFS for k in ("identity", *FIELDS)},
    **{k: _REFS + ("mate",) for k in PIN_KINDS},
}


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"清单 JSON 键重复 {key!r}")
        obj[key] = value
    return obj


def _read(path):
    try:
        if isinstance(path, dict):
            plan = path
        else:
            data = Path(path).read_text(encoding="utf-8-sig")
            plan = json.loads(data, object_pairs_hook=_unique)
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError(f"变更清单读取失败，{exc}") from exc
    if not isinstance(plan, dict) or plan.keys() not in (_HEADER, _HEADER.union(_DIGESTS)):
        raise ValueError("变更清单字段错误，必须有 version、lost、gained、changes，摘要字段须成对")
    if not isinstance(plan["changes"], list):
        raise ValueError("变更清单 changes 应为数组")
    return plan


def _check_header(obj):
    if not isinstance(obj, dict) or type(obj.get("version")) is not int or obj["version"] != 1:
        raise ValueError("仅支持 version 为整数 1 的清单或比较结果")
    for name in ("lost", "gained"):
        if type(obj.get(name)) is not int or obj[name] < 0:
            raise ValueError(f"{name} 应为非负整数")
    for name in _DIGESTS:
        if name in obj and (not isinstance(obj[name], str) or not re.fullmatch("[0-9a-f]{64}", obj[name])):
            raise ValueError(f"{name} 应为 64 位小写十六进制摘要")


def _change(item, where, *, planned):
    """Only identity and change fields are compared, never formatted labels."""
    kind = item.get("kind") if isinstance(item, dict) else None
    if not isinstance(kind, str) or kind not in _EXTRA:
        raise ValueError(f"{where} 变更类型无效")
    if planned and kind == "placement":
        raise ValueError("关键件位置须独立复核，不能在改版清单中预先批准")
    fields = _COMMON + _EXTRA[kind]
    if not item.keys() >= set(fields) or (planned and len(item) != len(fields)):
        raise ValueError(f"{where} {kind} 应且仅应包含 {', '.join(fields)}")
    for name in fields:
        value = item[name]
        if name in _SIZES:
            if type(value) is not int or value < 1:
                raise ValueError(f"{where} {name} 应为正整数")
        elif (kind, name) in {("pin_added", "before"), ("pin_removed", "after")}:
            if value is not None:
                raise ValueError(f"{where} 缺失的引脚应写 null")
        elif not isinstance(value, str) or value.strip() != value:
            raise ValueError(f"{where} {name} 应为无首尾空白的字符串")
        elif planned and re.search(r"[*?\x00-\x1f\ud800-\udfff]", value):
            raise ValueError(f"{where} {name} 不接受通配符或无效字符")

    ref, pin, old, new = (item[k] for k in ("ref", "pin", "before", "after"))
    if bool(pin) != (kind in PIN_KINDS) or bool(ref) != (kind != "net_candidate"):
        raise ValueError(f"{where} 的位号或引脚与变更类型不符")
    if kind == "net_candidate":
        if item["anchors"] > min(item["size_before"], item["size_after"]):
            raise ValueError(f"{where} 锚点数大于网络端点数")
    elif kind == "placement":
        if not item["before_ref"] or ref != (item["after_ref"] or item["before_ref"]):
            raise ValueError(f"{where} 关键件位号不一致")
    elif ref != item.get("after_ref", item.get("before_ref")) or not item.get("before_ref", ref):
        raise ValueError(f"{where} 位号与变更前后位号不一致")
    if kind in PIN_KINDS and (bool(item["mate"]) != (kind == "swap") or item["mate"] == pin):
        raise ValueError(f"{where} 配对引脚与变更类型不符")
    if kind not in ("part_added", "part_removed") and old == new:
        raise ValueError(f"{where} 变更前后值相同")
    if ((kind in ("part_added", "attach") and old) or
            (kind in ("part_removed", "detach") and new) or
            (kind in ("swap", "reroute", "net_candidate", "identity") and not (old and new))):
        raise ValueError(f"{where} 变更前后值与类型不符")
    return {k: item[k] for k in fields}


def _index(items, *, planned):
    entries = {}
    locations = set()
    for i, item in enumerate(items):
        where = f"changes[{i}]" if planned else f"issues[{i}]"
        if not planned:
            kind = item.get("kind") if isinstance(item, dict) else None
            if not isinstance(kind, str):
                raise ValueError(f"{where} 缺失变更类型")
            severity = "info" if kind in INFO else "change" if kind in PIN_KINDS else "review"
            if item.get("severity") != severity:
                raise ValueError(f"{where} 类型与严重程度不一致")
            if severity == "info":
                continue
        change = _change(item, where, planned=planned)
        # Keep components separate, even when a ref or pin contains a dot.
        kind = change["kind"]
        if kind == "net_candidate":
            location = kind, change["before"]
        elif kind == "placement":
            location = kind, change["before_ref"]
        else:
            location = ("pin" if kind in PIN_KINDS else kind, change["ref"], change["pin"])
        if location in locations:
            raise ValueError(f"{where} 变更项重复或冲突")
        locations.add(location)
        entries[tuple(change.values())] = change
    return entries


def check_intent(result, path):
    """Validate the plan at path and return a JSON-ready exact-match report."""
    return _check(result, _read(path))


def _check(result, plan, *, targets=None):
    _check_header(plan)
    _check_header(result)
    if not isinstance(result.get("issues"), list):
        raise ValueError("比较结果缺少 issues 数组")
    expected = _index(plan["changes"], planned=True)
    actual = _index(result["issues"], planned=False)
    blocked = set()
    if targets is not None:
        # CSV refers to old designators. Relocate *only* the destination label,
        # after validating the independent plan. The before_ref in each key
        # still distinguishes a removed part from a survivor reusing its name.
        mapped = {}
        for row in expected.values():
            destination = targets.get(row["before_ref"])
            if destination:
                row = row | {"ref": destination, "after_ref": destination}
            key = tuple(row.values())
            mapped[key] = row
            if not destination:
                blocked.add(key)
        expected = mapped
    counts = Counter(item["severity"] for item in result["issues"])
    for field, severity in (("changed_pins", "change"), ("review", "review"), ("info", "info")):
        if type(result.get(field)) is not int or result[field] != counts[severity]:
            raise ValueError(f"比较结果 {field} 与明细数不一致")
    matched = (expected.keys() & actual.keys()) - blocked
    missing = [v for k, v in expected.items() if k not in matched]
    unexpected = [v for k, v in actual.items() if k not in matched]
    bound = "before_sha256" in plan
    observed = {k: result[k] for k in ("lost", "gained")}
    if bound:
        for side in ("before", "after"):
            summary = result.get(side)
            sha = summary.get("sha256") if isinstance(summary, dict) else None
            if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha):
                raise ValueError(f"比较结果缺少有效的 {side} 摘要")
            observed[f"{side}_sha256"] = sha
    mismatches = {k: {"expected": plan[k], "actual": v}
                  for k, v in observed.items() if plan[k] != v}
    return {
        "ok": not (missing or unexpected or mismatches),
        "matched": len(expected) - len(missing),
        "expected": len(expected),
        "actual": len(actual),
        "missing": missing,
        "unexpected": unexpected,
        "mismatches": mismatches,
        "bound": bound,
    }


def _key(row):
    return row["kind"], row.get("before_ref"), row["ref"], row["pin"], row["before"]


def _observe(board, parts, counts, ref, side, row):
    """Read actual values, never substitute an unfulfilled approval for a pin."""
    kind, pin = row["kind"], row["pin"]
    if kind == "net_candidate":
        net = row[side]
        return {"state": "network", "ref": "", "value": net, "count": counts[net]}
    if ref not in parts:
        return {"state": "part_missing", "ref": "", "value": None}
    part = parts[ref]
    if pin:
        if pin not in part["pins"]:
            return {"state": "pin_missing", "ref": ref, "value": None}
        observed = {"state": "pin", "ref": ref, "value": part["pins"][pin]}
        trace = board.get("trace", {})
        lines = trace.get("lines", {}).get(ref, {}).get(pin)
        if lines:
            observed["source"] = {"file": trace["file"], "lines": lines.copy()}
        return observed
    key = {"identity": "uid", "part_added": "device", "part_removed": "device"}.get(kind, kind)
    observed = {"state": "field", "ref": ref, "value": part.get(key, "")}
    source = _field_sources(board, board, kind, {side + "_ref": ref}).get(side + "_source")
    if source:
        observed["source"] = source
    return observed


def observation_text(observed):
    state, value = observed["state"], observed["value"]
    if state == "part_missing":
        return "无对应器件"
    if state == "pin_missing":
        return "无此脚"
    if state == "network":
        return f"{value} · {observed['count']} 个端点"
    return value or ("（空网）" if state == "pin" else "（空）")


def evaluate_intent(before, after, result, path, *, filename=None):
    """Annotate actual changes and unfulfilled approvals in a fresh comparison."""
    old, new, match, _ = _align(before, after)
    sources, targets = {}, {}
    if Path(path).suffix.lower() == ".csv":
        from src.plan_csv import compile_approvals

        plan, sources = compile_approvals(before, path)
        if filename:
            for source in sources.values():
                source["file"] = filename
        targets = {r: s for r, s in match.items() if old[r]["uid"] == new[s]["uid"]}
        intent = _check(result, plan, targets=targets)
    else:
        intent = check_intent(result, path)
    unexpected = {_key(row) for row in intent["unexpected"]}

    def attach(row):
        src = sources.get((row["kind"], row.get("before_ref"), row["pin"]))
        if src:
            row["plan_source"] = src

    for issue in result["issues"]:
        if issue["severity"] == "info":
            continue
        if _key(issue) in unexpected:
            issue["approval"] = "unexpected"
        else:
            issue["approval"] = "matched"
            attach(issue)
    networks = {}
    if any(row["kind"] == "net_candidate" for row in intent["missing"]):
        for side, parts in (("before", old), ("after", new)):
            networks[side] = Counter(net for p in parts.values() for net in p["pins"].values() if net)
    for missing in intent["missing"]:
        attach(missing)
        missing["label"] = LABELS[missing["kind"]]
        if sources and missing["before_ref"] in match and missing["before_ref"] not in targets:
            missing["identity_changed"] = True
        origin = missing.get("before_ref", missing["ref"])
        destination = missing["ref"] if missing["kind"] == "part_added" else match.get(origin)
        for side, board, parts, ref in (("before", before, old, origin), ("after", after, new, destination)):
            actual = _observe(board, parts, networks.get(side), ref, side, missing)
            missing.setdefault("observed", {})[side] = actual
            if "source" in actual:
                missing[side + "_source"] = actual.pop("source")
    result["intent"] = intent
