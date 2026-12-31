"""Order exact schematic/PCB discrepancies without excusing a single one."""
from collections import Counter

from src.peers import partitions, peer_delta


_REASONS = {
    "one_side": "单侧存在",
    "empty": "一侧空网",
    "members_changed": "同网端点有变",
    "reused": "网名复用",
    "singleton": "单端网络",
    "same_members": "端点相同",
}
_ORDER = {name: index for index, name in enumerate(_REASONS)}


def group_discrepancies(issues, old, new, matched, old_nets, new_nets):
    """Partition only the *issues* and leave the exact-name verdict alone.

    In this mode matched designators map to themselves in both directions.
    Peer counts include pins on unmatched components, so dropping a component
    cannot make its old network look like a mere name change.
    """
    groups = Counter()
    if issues:
        left = partitions(old, new, matched)
        right = partitions(new, old, matched)
    for item in issues:
        x, y = item["before"], item["after"]
        hint = {}
        if item["pin"]:
            key = item["ref"], item["pin"]
            lost, removed = peer_delta(left, x, y, key)
            gained, added = peer_delta(right, y, x, key)
            hint.update(lost=lost, gained=gained, removed=removed, added=added)
        if not item["pin"] or x is None or y is None:
            reason = "one_side"
        elif not x or not y:
            reason = "empty"
        elif hint["lost"] or hint["gained"]:
            reason = "members_changed"
        elif x in new_nets or y in old_nets:
            # Includes complete exchanges of two net names.
            reason = "reused"
        elif len(old_nets[x]) < 2:
            reason = "singleton"
        else:
            reason = "same_members"
            groups[x, y] += 1
        item["sync_hint"] = {"reason": reason, "label": _REASONS[reason], **hint}

    def order(item):
        reason = item["sync_hint"]["reason"]
        names = (item["before"], item["after"]) if reason == "same_members" else ()
        return _ORDER[reason], names, item["ref"], item["pin"]

    issues.sort(key=order)
    count = sum(groups.values())
    return {
        "priority": len(issues) - count,
        "same_members": count,
        "groups": [{"before": x, "after": y, "pins": n} for (x, y), n in sorted(groups.items())],
    }


def summary(review):
    if not review["same_members"]:
        return f"共 {review['priority']} 项差异，逐项核对端点、空网或单侧记录"
    prefix = f"优先核对 {review['priority']} 项，另有 " if review["priority"] else "共 "
    return (f"{prefix}{review['same_members']} 脚网名不同但端点相同"
            f"（{len(review['groups'])} 组），所有差异均须确认")


def hint_text(hint):
    """Single-line labels for text reports. Endpoint formatting is up to the caller."""
    words = [hint["label"]]
    for count, samples, label in (("lost", "removed", "减少"), ("gained", "added", "新增")):
        if hint.get(count):
            names = "、".join(hint[samples]) + ("…" if hint[count] > len(hint[samples]) else "")
            words.append(f"同网{label} {hint[count]} 个（{names}）")
    return " · ".join(words)
