"""Track one component while a board changes between two revisions.

The report keeps the watched component in focus.  It counts peer membership
changes from net partitions, so a large shared power net never becomes an
explicit quadratic list of pairs.
"""
from __future__ import annotations

from typing import Any

from src.peers import partitions, peer_delta
from src.review import _align, _pin_sources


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
    forward_index = partitions(old_parts, new_parts, matching)
    reverse_index = partitions(new_parts, old_parts, reverse)

    rows: list[dict[str, Any]] = []
    # A removed component has no pins on the new side to cite as evidence.
    new_side = watched_new if watched_new is not None else {"pins": {}}
    old_pin_map = watched_old["pins"]
    new_pin_map = new_side["pins"]
    watched_pins = old_pin_map.keys() | new_pin_map.keys()
    for pin in sorted(watched_pins):
        old_net = old_pin_map.get(pin)
        new_net = new_pin_map.get(pin)
        lost, removed = peer_delta(forward_index, old_net, new_net, (ref, pin))
        gained, added = peer_delta(reverse_index, new_net, old_net, (after_ref, pin))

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

