"""Summarize the assembly BOM impact between two parsed boards.

The comparison follows the same UID-first identity matching as the electrical
review.  A reference designator rename therefore does not look like a removed
and added purchase item. Include available part numbers, supply identities
and BOM flags in the grouping key. Each matched component is counted once
even when multiple fields change. Counts describe design instances only.
"""
from collections import defaultdict

from src.materials import BASE_FIELDS, FIELDS
from src.review import _align


def _key(part):
    return tuple(part.get(field, "") for field in FIELDS)


def _key_object(key):
    return {field: value for field, value in zip(FIELDS, key) if value or field in BASE_FIELDS}


def _groups(parts):
    groups = defaultdict(list)
    for ref in sorted(parts):
        groups[_key(parts[ref])].append(ref)
    return groups


def _group_rows(groups):
    return [dict(key=_key_object(key), count=len(refs), refs=refs.copy())
            for key, refs in sorted(groups.items())]


def _part_snapshot(part, ref=None):
    return dict(ref=ref or part["ref"], uid=part.get("uid", ""),
                key=_key_object(_key(part)))


def summarize(before, after):
    """Return a deterministic, JSON-ready BOM impact report.

    ``changes`` contains matched physical parts whose BOM fields changed.
    ``added`` and ``removed`` contain unmatched physical parts.  ``groups``
    exposes quantity changes after all three fields are used as a group key.
    """
    old, new, matching, matched_by_id = _align(before, after)
    matched_new = set(matching.values())
    old_groups = _groups(old)
    new_groups = _groups(new)
    changes = []
    for old_ref in sorted(matching):
        new_ref = matching[old_ref]
        left, right = old[old_ref], new[new_ref]
        before_key, after_key = _key(left), _key(right)
        if before_key == after_key:
            continue
        changed_fields = [field for field in FIELDS
                          if left.get(field, "") != right.get(field, "")]
        changes.append(dict(before_ref=old_ref, after_ref=new_ref,
                            uid=right.get("uid") or left.get("uid", ""),
                            changed=changed_fields,
                            before=_key_object(before_key),
                            after=_key_object(after_key)))

    removed = [_part_snapshot(old[ref]) for ref in sorted(set(old) - set(matching))]
    added = [_part_snapshot(new[ref]) for ref in sorted(set(new) - matched_new)]

    all_keys = sorted(set(old_groups) | set(new_groups))
    group_deltas = []
    for key in all_keys:
        before_refs = old_groups.get(key, [])
        after_refs = new_groups.get(key, [])
        if len(before_refs) == len(after_refs):
            continue
        group_deltas.append(dict(key=_key_object(key),
                                 before_count=len(before_refs),
                                 after_count=len(after_refs),
                                 delta=len(after_refs) - len(before_refs),
                                 before_refs=before_refs.copy(),
                                 after_refs=after_refs.copy()))

    return dict(version=1,
                matched=len(matching), matched_by_id=matched_by_id,
                before_groups=_group_rows(old_groups),
                after_groups=_group_rows(new_groups),
                changes=changes, added=added, removed=removed,
                group_deltas=group_deltas)
