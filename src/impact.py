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
import re
from typing import Any

from src.review import _align, endpoint_label


PREVIEW_LIMIT = 12
_POWER = re.compile(
    r"(?:^|[_./-])(GND|AGND|DGND|VCC|VDD|VSS|VBUS|VIN|VOUT|AVDD|DVDD|[0-9]+V[0-9]+)(?:$|[_./-])",
    re.IGNORECASE,
)


Endpoint = tuple[int, str, str]


def _endpoint(ref: str, pin: str) -> Endpoint:
    return 0, ref, pin


def _new_endpoint(ref: str, pin: str) -> Endpoint:
    return 1, ref, pin


def _label(endpoint: Endpoint) -> str:
    _side, ref, pin = endpoint
    return endpoint_label(ref, pin)


def _preview(endpoints: set[Endpoint], *, after_refs=None) -> list[str]:
    labels = []
    for side, ref, pin in sorted(endpoints)[:PREVIEW_LIMIT]:
        if side == 0 and after_refs is not None:
            ref = after_refs.get(ref, ref)
        labels.append(endpoint_label(ref, pin))
    return labels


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

    for start in sorted(new_members):
        if start in seen_new:
            continue
        queue = deque([("new", start)])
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
    old_members: dict[str, set[tuple[str, str]]] = defaultdict(set)
    new_members: dict[str, set[tuple[str, str]]] = defaultdict(set)
    new_net_by_endpoint: dict[tuple[str, str], str] = {}

    for old_ref in sorted(old_parts):
        old_part = old_parts[old_ref]
        new_ref = matching.get(old_ref)
        new_part = new_parts.get(new_ref) if new_ref is not None else None
        old_pins = old_part.get("pins", {})
        new_pins = new_part.get("pins", {}) if new_part else {}
        for pin, net in sorted(old_pins.items()):
            if net:
                key = _endpoint(old_ref, pin)
                old_members[net].add(key)
            if new_part and pin in new_pins and new_pins[pin]:
                key = _endpoint(old_ref, pin)
                new_members[new_pins[pin]].add(key)
                new_net_by_endpoint[key] = new_pins[pin]
        if new_part:
            for pin, net in sorted(new_pins.items()):
                if net and pin not in old_pins:
                    key = _endpoint(old_ref, pin)
                    new_members[net].add(key)
                    new_net_by_endpoint[key] = net

    matched_new_refs = set(matching.values())
    for new_ref in sorted(new_parts):
        if new_ref in matched_new_refs:
            continue
        for pin, net in sorted(new_parts[new_ref].get("pins", {}).items()):
            if net:
                key = _new_endpoint(new_ref, pin)
                new_members[net].add(key)
                new_net_by_endpoint[key] = net

    edges: dict[tuple[str, str], int] = defaultdict(int)
    for old_name, endpoints in old_members.items():
        for endpoint in endpoints:
            new_name = new_net_by_endpoint.get(endpoint)
            if new_name:
                edges[old_name, new_name] += 1

    rows = []
    for old_names, new_names in _component_rows(old_members, new_members, edges):
        old_ids = set().union(*(old_members[name] for name in old_names)) if old_names else set()
        new_ids = set().union(*(new_members[name] for name in new_names)) if new_names else set()
        retained = len(old_ids & new_ids)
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
        rows.append({
            "kind": kind,
            "before_nets": old_list,
            "after_nets": new_list,
            "before_size": before_size,
            "after_size": after_size,
            "retained": retained,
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
        "removed_endpoints": sum(row["removed"] for row in rows),
        "added_endpoints": sum(row["added"] for row in rows),
        "rows": rows,
    }
