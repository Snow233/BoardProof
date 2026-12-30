"""Track one component while a board changes between two revisions.

The report keeps the watched component in focus.  It counts peer membership
changes from net partitions, so a large shared power net never becomes an
explicit quadratic list of pairs.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from src.review import _align, endpoint_label


_PREVIEW_LIMIT = 8


def _sort_key(value: str | None) -> tuple[bool, str]:
    """Put the missing or unconnected transition before named nets."""
    return value is not None, value or ""


def _ordered_groups() -> defaultdict[str | None, list[tuple[str, str]]]:
    return defaultdict(list)


def _append_preview(groups, key, endpoint) -> None:
    """Keep enough records to survive excluding the watched endpoint."""
    if len(groups[key]) < _PREVIEW_LIMIT + 1:
        groups[key].append(endpoint)


def _part_pins(part: dict[str, Any] | None) -> set[str]:
    if not part:
        return set()
    pins = part.get("pins", {})
    return set(pins) if isinstance(pins, dict) else set()


def _label_old(old_parts, endpoint: tuple[str, str]) -> str:
    ref, pin = endpoint
    return endpoint_label(old_parts[ref]["ref"], pin)


def _label_new(new_parts, endpoint: tuple[str, str]) -> str:
    ref, pin = endpoint
    return endpoint_label(new_parts[ref]["ref"], pin)


def _preview_removed(
    forward_preview,
    old_parts,
    old_net: str | None,
    new_net: str | None,
    watched: tuple[str, str],
) -> list[str]:
    if not old_net:
        return []
    candidates: list[tuple[tuple[str, str], str]] = []
    for target in sorted(forward_preview.get(old_net, {}), key=_sort_key):
        if new_net and target == new_net:
            continue
        for endpoint in forward_preview[old_net][target]:
            if endpoint == watched:
                continue
            candidates.append((endpoint, _label_old(old_parts, endpoint)))
    candidates.sort(key=lambda item: item[0])
    return [label for _endpoint, label in candidates[:_PREVIEW_LIMIT]]


def _preview_added(
    reverse_preview,
    new_parts,
    old_net: str | None,
    new_net: str | None,
    watched: tuple[str, str],
) -> list[str]:
    if not new_net:
        return []
    candidates: list[tuple[tuple[str, str], str]] = []
    for source in sorted(reverse_preview.get(new_net, {}), key=_sort_key):
        if old_net and source == old_net:
            continue
        for endpoint in reverse_preview[new_net][source]:
            if endpoint == watched:
                continue
            candidates.append((endpoint, _label_new(new_parts, endpoint)))
    candidates.sort(key=lambda item: item[0])
    return [label for _endpoint, label in candidates[:_PREVIEW_LIMIT]]


def watch(before: dict[str, Any], after: dict[str, Any], ref: str) -> dict[str, Any]:
    """Report electrical changes around the old designator ``ref``.

    ``None`` in a row means that the pin was absent from that revision.  An
    empty string means the pin existed and was explicitly left unconnected.
    Unknown old designators raise ``ValueError``.
    """
    old_parts, new_parts, matching, _via_id = _align(before, after)
    if ref not in old_parts:
        raise ValueError(f"找不到变更前元件 {ref}")

    watched_old = old_parts[ref]
    after_ref = matching.get(ref)
    watched_new = new_parts.get(after_ref) if after_ref is not None else None

    # A replacement under the same visible designator deserves an explicit
    # warning even when UID matching moved the original part to another ref.
    same_ref = new_parts.get(ref)
    old_uid = watched_old.get("uid", "")
    identity_changed = bool(
        old_uid
        and same_ref
        and same_ref.get("uid", "")
        and old_uid != same_ref.get("uid", "")
    )
    if not identity_changed and watched_new is not None:
        new_uid = watched_new.get("uid", "")
        identity_changed = bool(old_uid and new_uid and old_uid != new_uid)

    old_to_new = matching
    new_to_old = {new_ref: old_ref for old_ref, new_ref in old_to_new.items()}

    # Net sizes are enough for exact pair counts.  Endpoint previews are
    # bounded independently, and are populated in sorted board order.
    old_sizes: defaultdict[str, int] = defaultdict(int)
    new_sizes: defaultdict[str, int] = defaultdict(int)
    forward_counts: defaultdict[str, defaultdict[str | None, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    reverse_counts: defaultdict[str, defaultdict[str | None, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    forward_preview = defaultdict(_ordered_groups)
    reverse_preview = defaultdict(_ordered_groups)

    for old_ref in sorted(old_parts):
        old_part = old_parts[old_ref]
        new_ref = old_to_new.get(old_ref)
        new_part = new_parts.get(new_ref) if new_ref is not None else None
        old_pins = old_part.get("pins", {})
        new_pins = new_part.get("pins", {}) if new_part else {}
        for pin in sorted(old_pins):
            old_net = old_pins[pin]
            new_net = new_pins.get(pin) if new_part else None
            endpoint = (old_ref, pin)
            if old_net:
                old_sizes[old_net] += 1
                forward_counts[old_net][new_net if new_net else None] += 1
                _append_preview(forward_preview[old_net], new_net if new_net else None, endpoint)
            if new_net:
                new_sizes[new_net] += 1
                reverse_counts[new_net][old_net if old_net else None] += 1
                new_endpoint = (new_ref, pin)
                _append_preview(reverse_preview[new_net], old_net if old_net else None, new_endpoint)

    # Include endpoints introduced with a new part or a new pin.  They have no
    # old counterpart, so they belong to the unconnected source bucket.
    for new_ref in sorted(new_parts):
        if new_ref in new_to_old:
            continue
        new_part = new_parts[new_ref]
        for pin in sorted(new_part.get("pins", {})):
            new_net = new_part["pins"][pin]
            if not new_net:
                continue
            new_sizes[new_net] += 1
            reverse_counts[new_net][None] += 1
            _append_preview(reverse_preview[new_net], None, (new_ref, pin))

    # Added pins on an already matched part were absent from the old loop.
    for old_ref in sorted(old_parts):
        new_ref = old_to_new.get(old_ref)
        if new_ref is None or new_ref not in new_parts:
            continue
        old_pins = old_parts[old_ref].get("pins", {})
        new_pins = new_parts[new_ref].get("pins", {})
        for pin in sorted(set(new_pins) - set(old_pins)):
            new_net = new_pins[pin]
            if not new_net:
                continue
            new_sizes[new_net] += 1
            reverse_counts[new_net][None] += 1
            _append_preview(reverse_preview[new_net], None, (new_ref, pin))

    watched_pins = _part_pins(watched_old) | _part_pins(watched_new)
    rows: list[dict[str, Any]] = []
    old_pin_map = watched_old.get("pins", {})
    new_pin_map = watched_new.get("pins", {}) if watched_new else {}

    for pin in sorted(watched_pins):
        old_present = pin in old_pin_map
        new_present = pin in new_pin_map
        old_net = old_pin_map.get(pin) if old_present else None
        new_net = new_pin_map.get(pin) if new_present else None

        lost = gained = 0
        if old_net:
            preserved = forward_counts[old_net].get(new_net if new_net else None, 0) if new_net else 0
            if new_net and old_net:
                # The transition bucket contains the watched endpoint itself.
                preserved -= 1
            lost = old_sizes[old_net] - 1 - preserved
        if new_net:
            if old_net:
                # Peers that were already on the watched old net and remain
                # on the watched new net stay connected.  An unconnected old
                # pin has no preserved peers, even if other pins were also
                # unconnected before joining this net.
                preserved = reverse_counts[new_net].get(old_net, 0) - 1
            else:
                preserved = 0
            gained = new_sizes[new_net] - 1 - preserved

        removed = _preview_removed(
            forward_preview,
            old_parts,
            old_net if old_net else None,
            new_net if new_net else None,
            (ref, pin),
        )
        added = _preview_added(
            reverse_preview,
            new_parts,
            old_net if old_net else None,
            new_net if new_net else None,
            (after_ref, pin),
        ) if after_ref is not None else []

        if old_net != new_net or lost or gained:
            rows.append(
                {
                    "pin": pin,
                    "before": old_net,
                    "after": new_net,
                    "lost": lost,
                    "gained": gained,
                    "removed": removed,
                    "added": added,
                }
            )

    return {
        "before_ref": ref,
        "after_ref": after_ref,
        "identity_changed": identity_changed,
        "pins": len(watched_pins),
        "rows": rows,
    }

