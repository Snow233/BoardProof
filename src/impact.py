"""Summarize changed electrical networks across two board revisions.

``watch`` follows one component.  This module provides the complementary
whole-board view that engineers need when a connector or power rail changes.
It groups networks by the physical endpoints they share, so a rename, split,
merge, or full-net replacement is shown as one review row.  Endpoint previews
are deliberately bounded and the counting work is linear in the number of
declared pins.
"""
from __future__ import annotations

from collections import defaultdict, deque
from math import comb
import re
from typing import Any

from src.review import _aliases, _align, endpoint_label


PREVIEW_LIMIT = 12
_POWER = re.compile(
    r"(?:^|[_./-])(?:[ADP]?GND|VCC|VDD|VSS|VBUS|VIN|VOUT|AVDD|DVDD|"
    r"[0-9]+(?:\.[0-9]+)?V[0-9]*)(?:$|[_./-])",
    re.IGNORECASE,
)


Endpoint = tuple[int, str, str]


def _endpoint(ref: str, pin: str) -> Endpoint:
    return 0, ref, pin


def _new_endpoint(ref: str, pin: str) -> Endpoint:
    return 1, ref, pin


def _visible(key, after_refs=None):
    side, ref, pin = key
    if side == 0 and after_refs is not None:
        ref = after_refs.get(ref, ref)
    return ref, pin


def _preview(endpoints: set[Endpoint], *, after_refs=None) -> list[str]:
    visible = sorted(_visible(key, after_refs) for key in endpoints)
    return [endpoint_label(ref, pin) for ref, pin in visible[:PREVIEW_LIMIT]]


def _witnesses(names, members, opposite, after_refs=None):
    """Give a concrete broken pair per affected net, without expanding a plane."""
    samples = []
    for net in sorted(names):
        if len(members[net]) < 2:
            continue
        group = sorted(members[net], key=lambda key: _visible(key, after_refs))
        a = group[0]
        target = opposite.get(a)
        for b in group[1:]:
            if not target or target != opposite.get(b):
                samples.append({"net": net, "a": endpoint_label(*_visible(a, after_refs)),
                                "b": endpoint_label(*_visible(b, after_refs))})
                break
        if len(samples) == 3:
            break
    return samples


def _risk(names: list[str], before_size: int, after_size: int) -> list[str]:
    flags = []
    if max(before_size, after_size) >= 100:
        flags.append("high_fanout")
    if any(_POWER.search(name.lstrip("+-")) for name in names):
        flags.append("power_like")
    return flags


def _component_rows(old_members, new_members, edges):
    """Yield connected components of the old/new network overlap graph."""
    old_adj: dict[str, set[str]] = defaultdict(set)
    new_adj: dict[str, set[str]] = defaultdict(set)
    for (old_name, new_name), count in edges.items():
        if count:
            old_adj[old_name].add(new_name)
            new_adj[new_name].add(old_name)
    # A same-name net with no retained endpoint is still one modified net.
    for name in old_members.keys() & new_members.keys():
        old_adj[name].add(name)
        new_adj[name].add(name)

    seen_old, seen_new = set(), set()
    for start in sorted(old_members):
        if start in seen_old:
            continue
        queue = deque([("old", start)])
        before, after = set(), set()
        while queue:
            side, name = queue.popleft()
            if side == "old":
                if name in seen_old:
                    continue
                seen_old.add(name)
                before.add(name)
                queue.extend(("new", item) for item in sorted(old_adj.get(name, ())))
            else:
                if name in seen_new:
                    continue
                seen_new.add(name)
                after.add(name)
                queue.extend(("old", item) for item in sorted(new_adj.get(name, ())))
        yield before, after

    # Every new vertex reachable from an old one was visited above.
    for start in sorted(new_members.keys() - seen_new):
        yield set(), {start}


def summarize_impact(before: dict[str, Any], after: dict[str, Any], *, by_ref=False) -> dict[str, Any]:
    """Return a bounded whole-board network impact summary.

    Rows contain ``before_nets`` and ``after_nets`` arrays because a single
    logical region may split or merge. ``removed`` and ``added`` count physical
    endpoints, while ``retained`` counts endpoints present on both sides.
    Network names are treated as hints. A same-name net with no shared endpoint
    is therefore reported as ``modified`` instead of being mistaken for a
    completely unrelated removal and addition.
    """
    old_parts, new_parts, matching, _via_id = _align(before, after, by_ref=by_ref)
    old_members: dict[str, set[Endpoint]] = defaultdict(set)
    new_members: dict[str, set[Endpoint]] = defaultdict(set)
    old_net_by_endpoint, new_net_by_endpoint = {}, {}
    original = {new_ref: old_ref for old_ref, new_ref in matching.items()}
    for ref, part in old_parts.items():
        for pin, net in part["pins"].items():
            if net:
                key = _endpoint(ref, pin)
                old_members[net].add(key)
                old_net_by_endpoint[key] = net
    for ref, part in new_parts.items():
        for pin, net in part["pins"].items():
            if net:
                key = _endpoint(original[ref], pin) if ref in original else _new_endpoint(ref, pin)
                new_members[net].add(key)
                new_net_by_endpoint[key] = net

    edges: dict[tuple[str, str], int] = defaultdict(int)
    for old_name, endpoints in old_members.items():
        for endpoint in endpoints:
            new_name = new_net_by_endpoint.get(endpoint)
            if new_name:
                edges[old_name, new_name] += 1

    common_by_old = defaultdict(int)
    for (old, _), count in edges.items():
        common_by_old[old] += comb(count, 2)
    aliases = {} if by_ref else _aliases(old_members, new_members, edges)
    rows = []
    for old_names, new_names in _component_rows(old_members, new_members, edges):
        old_ids = set().union(*(old_members[name] for name in old_names)) if old_names else set()
        new_ids = set().union(*(new_members[name] for name in new_names)) if new_names else set()
        shared = old_ids & new_ids
        retained = len(shared)
        before_size, after_size = len(old_ids), len(new_ids)
        removed, added = before_size - retained, after_size - retained
        old_list, new_list = sorted(old_names), sorted(new_names)
        if not old_list:
            kind = "added"
        elif not new_list:
            kind = "removed"
        elif len(old_list) > 1 and len(new_list) == 1:
            kind = "merge"
        elif len(old_list) == 1 and len(new_list) > 1:
            kind = "split"
        elif len(old_list) > 1 or len(new_list) > 1:
            kind = "repartition"
        elif old_list == new_list:
            kind = "modified" if removed or added else "unchanged"
        elif removed == 0 and added == 0:
            kind = "rename"
        else:
            kind = "reroute"
        if kind == "unchanged":
            continue
        names = old_list + [item for item in new_list if item not in old_names]
        common = sum(common_by_old[name] for name in old_names)
        lost = sum(comb(len(old_members[n]), 2) for n in old_names) - common
        gained = sum(comb(len(new_members[n]), 2) for n in new_names) - common
        moved = 0
        moves = []
        for key in sorted(shared):
            a, b = old_net_by_endpoint[key], new_net_by_endpoint[key]
            if a == b or (a in aliases and aliases[a][0] == b):
                continue
            moved += 1
            if len(moves) < PREVIEW_LIMIT:
                _, ref, pin = key
                moves.append({"before_ref": ref, "after_ref": matching[ref], "pin": pin,
                              "before": a, "after": b})
        rows.append({
            "kind": kind,
            "before_nets": old_list,
            "after_nets": new_list,
            "before_size": before_size,
            "after_size": after_size,
            "retained": retained,
            "moved": moved,
            "moves": moves,
            "lost": lost,
            "gained": gained,
            "lost_examples": _witnesses(old_names, old_members, new_net_by_endpoint) if lost else [],
            "gained_examples": _witnesses(new_names, new_members, old_net_by_endpoint, matching) if gained else [],
            "removed": removed,
            "added": added,
            "before_preview": _preview(old_ids),
            "after_preview": _preview(new_ids, after_refs=matching),
            "flags": _risk(names, before_size, after_size),
        })

    order = {"removed": 0, "added": 1, "split": 2, "merge": 3,
             "repartition": 4, "reroute": 5, "rename": 6, "modified": 7}
    rows.sort(key=lambda row: (order.get(row["kind"], 99),
                               tuple(row["before_nets"]), tuple(row["after_nets"])))
    return {
        "version": 1,
        "changed": len(rows),
        "moved_endpoints": sum(row["moved"] for row in rows),
        "lost": sum(row["lost"] for row in rows),
        "gained": sum(row["gained"] for row in rows),
        "removed_endpoints": sum(row["removed"] for row in rows),
        "added_endpoints": sum(row["added"] for row in rows),
        "rows": rows,
    }
