"""Track one component while a board changes between two revisions.

The report keeps the watched component in focus.  It counts peer membership
changes from net partitions, so a large shared power net never becomes an
explicit quadratic list of pairs.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from src.review import _align, _pin_sources, endpoint_label


_PREVIEW_LIMIT = 8


def _partitions(parts, opposite, matching):
    """Count peer transitions and sample endpoints in this revision's order."""
    sizes = Counter()
    transitions = Counter()
    previews = defaultdict(list)
    for ref in sorted(parts):
        pins = parts[ref]["pins"]
        other = opposite.get(matching.get(ref))
        other_pins = other["pins"] if other else {}
        for pin in sorted(pins):
            net = pins[pin]
            if not net:
                continue
            target = other_pins.get(pin) or None
            sizes[net] += 1
            transitions[net, target] += 1
            # Keep one extra for the watched pin when it has no opposite net.
            # Interleave groups in endpoint order, before any truncation.
            if transitions[net, target] <= _PREVIEW_LIMIT + 1:
                previews[net].append((target, ref, pin))
    return sizes, transitions, previews


def _peer_delta(index, net, other_net, watched):
    """Count peers lost in this direction and return the first few examples."""
    if not net:
        return 0, []
    sizes, transitions, previews = index
    # The preserved group includes the watched pin. When it has no opposite
    # net, exclude only itself: two empty net declarations are not connected.
    count = sizes[net] - (transitions[net, other_net] if other_net else 1)
    labels = []
    if count:
        # Only one transition group can be excluded, so at most two bounded
        # samples are scanned even when a power net splits into many groups.
        for target, ref, pin in previews[net]:
            if (other_net and target == other_net) or (ref, pin) == watched:
                continue
            labels.append(endpoint_label(ref, pin))
            if len(labels) == _PREVIEW_LIMIT:
                break
    return count, labels


def watch(before: dict[str, Any], after: dict[str, Any], ref: str, *, by_ref=False) -> dict[str, Any]:
    """Report electrical changes around the old designator ``ref``.

    ``None`` in a row means that the pin was absent from that revision.  An
    empty string means the pin existed and was explicitly left unconnected.
    Unknown old designators raise ``ValueError``.
    """
    old_parts, new_parts, matching, _via_id = _align(before, after, by_ref=by_ref)
    if ref not in old_parts:
        raise ValueError(f"找不到变更前元件 {ref}")

    watched_old = old_parts[ref]
    after_ref = matching.get(ref)
    watched_new = new_parts.get(after_ref) if after_ref is not None else None

    # A replacement under the same visible designator deserves an explicit
    # warning even when UID matching moved the original part to another ref.
    same_ref = new_parts.get(ref)
    old_uid = "" if by_ref else watched_old.get("uid", "")
    identity_changed = bool(
        old_uid
        and same_ref
        and same_ref.get("uid", "")
        and old_uid != same_ref.get("uid", "")
    )
    if not identity_changed and watched_new is not None:
        new_uid = watched_new.get("uid", "")
        identity_changed = bool(old_uid and new_uid and old_uid != new_uid)

    reverse = {new_ref: old_ref for old_ref, new_ref in matching.items()}
    # A UID may change designator, and new parts and pins may sort before
    # existing peers. Traverse each revision independently for its previews.
    forward_index = _partitions(old_parts, new_parts, matching)
    reverse_index = _partitions(new_parts, old_parts, reverse)

    rows: list[dict[str, Any]] = []
    # A removed component has no pins on the new side to cite as evidence.
    new_side = watched_new if watched_new is not None else {"pins": {}}
    old_pin_map = watched_old["pins"]
    new_pin_map = new_side["pins"]
    watched_pins = old_pin_map.keys() | new_pin_map.keys()
    for pin in sorted(watched_pins):
        old_net = old_pin_map.get(pin)
        new_net = new_pin_map.get(pin)
        lost, removed = _peer_delta(forward_index, old_net, new_net, (ref, pin))
        gained, added = _peer_delta(reverse_index, new_net, old_net, (after_ref, pin))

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
                    **_pin_sources(before, after, watched_old, new_side, pin),
                }
            )

    return {
        "before_ref": ref,
        "after_ref": after_ref,
        "identity_changed": identity_changed,
        "pins": len(watched_pins),
        "rows": rows,
    }

