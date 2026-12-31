"""Index peer changes without expanding every pair of pins on a power net."""
from collections import Counter, defaultdict
import json


def endpoint_label(ref, pin):
    if any(c in s for c in '.[]"\\' for s in (ref, pin)):
        return json.dumps([ref, pin], ensure_ascii=False)
    return f"{ref}.{pin}"


_PREVIEW_LIMIT = 8


def partitions(parts, opposite, matching):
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


def peer_delta(index, net, other_net, watched):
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
