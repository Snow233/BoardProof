"""Compare declared electrical partitions with stable part identities.

Pin keys are tuples, never user-concatenated display labels. Count changed
pairs from partition sizes instead of materializing every pair on a plane.
"""
from collections import Counter, defaultdict
import hashlib
import json
from math import comb

from src.materials import FIELDS, TITLES
from src.peers import endpoint_label
from src.sync import group_discrepancies


LABELS = {
    "reroute": "改接网络", "detach": "失去网络", "attach": "新增连接",
    "swap": "引脚互换", "part_removed": "移除元件", "part_added": "新增元件",
    "pin_added": "新增引脚", "pin_removed": "移除引脚", "device": "型号变化",
    "value": "参数变化", "footprint": "封装变化", "net_rename": "网络改名",
    "ref_rename": "位号改名", "identity": "身份待核对", "net_candidate": "疑似改名",
    "placement": "关键件位置待核",
    **{key: title + "变化" for key, title in TITLES.items()},
}
PIN_KINDS = {"reroute", "detach", "attach", "swap", "pin_added", "pin_removed"}
INFO = {"net_rename", "ref_rename"}


def _align(left, right, *, by_ref=False):
    """Match persistent IDs globally before using designators as a fallback."""
    old = {p["ref"]: p for p in left["parts"]}
    new = {p["ref"]: p for p in right["parts"]}
    if by_ref:
        # Schematic IDs and PCB IDs belong to independent namespaces.
        return old, new, {r: r for r in old if r in new}, 0
    by_id = {p["uid"]: ref for ref, p in new.items() if p["uid"]}
    mapping = {r: by_id[p["uid"]] for r, p in old.items() if p["uid"] in by_id}
    via_id = len(mapping)
    available = set(new).difference(mapping.values())
    for r in old:
        if r not in mapping and r in available:
            mapping[r] = r
    return old, new, mapping, via_id


def _index(parts, identities):
    endpoints, nets = {}, defaultdict(set)
    for ref, part in parts.items():
        for pin, net in part["pins"].items():
            key = identities[ref], pin
            endpoints[key] = net
            if net:
                nets[net].add(key)
    return endpoints, nets


def _aliases(old, new, shared):
    # Keep exact names as anchors. Only infer a new name when both names
    # disappeared on the other side. Reused names may denote real swaps.
    result = {}
    for (a, b), count in sorted(shared.items()):
        if a in new or b in old:
            continue
        exact = count == len(old[a]) == len(new[b])
        if exact or (count >= 2 and 2 * count > max(len(old[a]), len(new[b]))):
            result[a] = (b, count, exact)
    return result


def _witness(net, key, groups, parts, positions):
    if not net:
        return {"others": 0, "peers": []}
    group = groups[net]
    # Bound work per issue even if an entire power plane disappeared.
    ids = positions[net]
    return {"others": len(group) - 1,
            "peers": [endpoint_label(parts[idx]["ref"], pin) for idx, pin in ids
                      if (idx, pin) != key][:6]}


def board_digest(board):
    """Bind intent to parsed data independently of filenames and record order."""
    parts = sorted(board["parts"], key=lambda p: p["ref"])
    raw = json.dumps(parts, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def _summary(board, endpoints, nets):
    return {k: board[k] for k in ("name", "format")} | {
        "sha256": board_digest(board),
        "parts": len(board["parts"]), "pins": len(endpoints), "networks": len(nets),
        "unassigned": sum(not net for net in endpoints.values())}


def _pin_sources(left, right, p, q, pin):
    """Resolve each side using its own designator, including renumbered parts."""
    sources = {}
    for key, board, part in (("before_source", left, p), ("after_source", right, q)):
        trace = board.get("trace")
        if not trace or pin not in part["pins"]:
            continue
        lines = trace["lines"].get(part["ref"], {}).get(pin)
        if lines:
            sources[key] = {"file": trace["file"], "lines": lines.copy()}
    return sources


def _field_sources(left, right, kind, refs):
    """Attach only the lines responsible for the resolved property on each side."""
    fields = {"identity": ("uid",), "placement": ("uid",), "ref_rename": ("ref",),
              "part_added": ("uid", "ref", "device"), "part_removed": ("uid", "ref", "device")}
    sources = {}
    for side, board in (("before", left), ("after", right)):
        trace = board.get("trace", {})
        origin = trace.get("fields", {}).get(refs.get(side + "_ref"))
        if origin:
            lines = sorted({n for field in fields.get(kind, (kind,)) for n in origin.get(field, ())})
            if lines:
                sources[side + "_source"] = {"file": trace["file"], "lines": lines}
    return sources


def compare(left, right, *, sync=False, placement=()):
    """Compare revisions, or check exact schematic-to-PCB pin declarations."""
    if sync and (left["format"] not in ("jlceda", "json")
                 or right["format"] not in ("eprj3", "epcb2", "json")):
        raise ValueError("--sync 左侧须为原理图或规范化网表，右侧须为 PCB 工程、.epcb2 或规范化网表")
    old, new, match, via_id = _align(left, right, by_ref=sync)
    if placement:
        from src.placement import check

        if sync:
            raise ValueError("关键件位置只支持两版 PCB 比较")
        checks = check(left, right, placement, old, new, match)
    old_idx = {r: i for i, r in enumerate(sorted(old))}
    new_idx = {b: old_idx[a] for a, b in match.items()}
    for r in sorted(new.keys() - new_idx.keys()):
        new_idx[r] = len(old) + len(new_idx)
    old_parts = {i: old[r] for r, i in old_idx.items()}
    new_parts = {i: new[r] for r, i in new_idx.items()}
    a, an = _index(old, old_idx)
    b, bn = _index(new, new_idx)
    pairs = Counter((net, b[k]) for k, net in a.items() if net and b.get(k))
    # A label changed only on the PCB is still a synchronization discrepancy.
    alias = {} if sync else _aliases(an, bn, pairs)
    common = sum(comb(n, 2) for n in pairs.values())
    lost = sum(comb(len(ps), 2) for ps in an.values()) - common
    gained = sum(comb(len(ps), 2) for ps in bn.values()) - common
    aw = {n: sorted(ps)[:7] for n, ps in an.items()}
    bw = {n: sorted(ps)[:7] for n, ps in bn.items()}
    issues = []

    def record(kind, ref="", pin="", before="", after="", **more):
        severity = "info" if kind in INFO else "change" if kind in PIN_KINDS else "review"
        if ref and not pin:
            more.update(_field_sources(left, right, kind, more))
        label = LABELS[kind]
        if sync:
            label = {"part_added": "仅 PCB 有此器件", "part_removed": "PCB 缺件",
                     "pin_added": "仅 PCB 有此脚", "pin_removed": "PCB 缺脚",
                     "reroute": "网名不一致", "detach": "PCB 为空网",
                     "attach": "原理图为空网"}.get(kind, label)
            if kind in ("part_added", "part_removed"):
                part = new[ref] if kind == "part_added" else old[ref]
                more["unmatched_pins"] = dict(sorted(part["pins"].items()))
        issues.append(dict(kind=kind, label=label, severity=severity, ref=ref,
                           pin=pin, before=before, after=after, **more))

    for name, (renamed, count, exact) in alias.items():
        record("net_rename" if exact and count >= 2 else "net_candidate", before=name, after=renamed,
               anchors=count, size_before=len(an[name]), size_after=len(bn[renamed]))
    for idx in sorted(old_parts.keys() | new_parts.keys()):
        p, q = old_parts.get(idx), new_parts.get(idx)
        if p is None:
            record("part_added", q["ref"], after=q["device"], after_ref=q["ref"])
            continue
        if q is None:
            record("part_removed", p["ref"], before=p["device"], before_ref=p["ref"])
            continue
        ref = q["ref"]
        refs = dict(before_ref=p["ref"], after_ref=ref)
        if not sync:
            if p["ref"] != ref:
                record("ref_rename", ref, before=p["ref"], after=ref, **refs)
            if p["uid"] and q["uid"] and p["uid"] != q["uid"]:
                record("identity", ref, before=p["uid"], after=q["uid"], **refs)
            for key in FIELDS:
                if p.get(key, "") != q.get(key, ""):
                    record(key, ref, before=p.get(key, ""), after=q.get(key, ""), **refs)
        # A reciprocal move is only called a swap if each direction is unique.
        transitions = defaultdict(list)
        changed = []
        for pin in sorted(p["pins"].keys() | q["pins"].keys()):
            k = idx, pin
            x, y = a.get(k), b.get(k)
            target = alias[x][0] if x in alias else x
            if target == y:
                continue
            if x is None:
                kind = "pin_added"
            elif y is None:
                kind = "pin_removed"
            elif not x:
                kind = "attach"
            elif not y:
                kind = "detach"
            else:
                kind = "reroute"
                transitions[target, y].append(pin)
            changed.append((pin, x, y, target, kind))
        for pin, x, y, target, kind in changed:
            other = ""
            if (kind == "reroute" and len(transitions[target, y]) == 1 and
                    len(transitions[y, target]) == 1):
                kind = "swap"
                other = transitions[y, target][0]
            record(kind, ref, pin, x, y, mate=other,
                   old=_witness(x, (idx, pin), an, old_parts, aw),
                   new=_witness(y, (idx, pin), bn, new_parts, bw), **refs,
                   **_pin_sources(left, right, p, q, pin))

    if placement:
        for row in checks:
            if row["placement"]["flags"]:
                record("placement", row["after_ref"] or row["before_ref"], **row)
    if not sync:
        issues.sort(key=lambda v: (("change", "review", "info").index(v["severity"]),
                                   v["ref"], v["pin"], v["kind"], v["before"] or ""))
    counts = Counter(v["severity"] for v in issues)
    result = {
        "version": 1, "before": _summary(left, a, an), "after": _summary(right, b, bn),
        "matched": len(match), "matched_by_id": via_id, "lost": lost, "gained": gained,
        "changed_pins": counts["change"], "review": counts["review"], "info": counts["info"],
        "verdict": "review" if counts["change"] or counts["review"] or lost or gained
                   else "renamed" if counts["info"] else "unchanged",
        "issues": issues,
    }
    if placement:
        checked = [row["before_ref"] for row in checks]
        unchanged = [row["before_ref"] for row in checks if not row["placement"]["flags"]]
        result["placement"] = {"ok": checked == unchanged, "checked": checked, "unchanged": unchanged}
    if sync:
        same = sum(net == b.get(k) for k, net in a.items())
        both = sum(k in b for k in a)
        result["sync"] = {"ok": not issues, "same": same, "different": both - same,
                          "only_schematic": len(a) - both, "only_pcb": len(b) - both}
        result["sync_review"] = group_discrepancies(issues, old, new, match, an, bn)
    return result
