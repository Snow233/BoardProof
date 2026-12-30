"""复现大地网改接，验证双向比较，计时与内存只统计 compare()。"""

import argparse
import json
from math import comb
from pathlib import Path
import sys
from time import perf_counter
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.review import compare


def snapshot(n, moved, targets, *, revised):
    """Each resistor has one return pin and one signal or supply pin."""
    parts = []
    for i in range(1, n + 1):
        pins = {"1": "VCC" if revised and i <= moved else "GND",
                "2": "VCC" if moved < i <= moved + targets else f"SIG{i}"}
        parts.append(dict(ref=f"R{i}", uid=f"resistor-{i}", pins=pins, device="R",
                          value="10k", footprint="R0603", x=None, y=None))
    if revised:
        parts.reverse()  # Record order must not affect identity or connectivity.
    return dict(name="revised" if revised else "base", format="synthetic", parts=parts)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def witness(data, group, endpoint):
    peers = data["peers"]
    others = len(group) - 1
    require(data["others"] == others and len(peers) == min(6, others),
            f"{endpoint} 同网伙伴数或展示上限错误")
    require(len(set(peers)) == len(peers) and endpoint not in peers and set(peers) <= group,
            f"{endpoint} 同网伙伴重复、包含自身或来自其他网络")


def measure(left, right, changed, groups, source, dest, lost, gained):
    # Exclude input synthesis and verification. The peak tracks Python allocations,
    # not the resident memory of the process. No performance threshold is applied.
    tracemalloc.start()
    try:
        start = perf_counter()
        report = compare(left, right)
        elapsed = perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    n = len(left["parts"])
    require(report["matched"] == report["matched_by_id"] == n, "器件匹配数错误")
    for side in ("before", "after"):
        summary = report[side]
        require(summary["parts"] == n and summary["pins"] == 2 * n and not summary["unassigned"],
                f"{side} 元件或引脚统计错误")
    require((report["lost"], report["gained"]) == (lost, gained),
            f"预期减少 {lost}、新增 {gained}，实际减少 {report['lost']}、新增 {report['gained']}")
    require(report["changed_pins"] == len(report["issues"]) == len(changed)
            and report["review"] == report["info"] == 0 and report["verdict"] == "review",
            "改接数、其他变更数或审查结论错误")
    pending = changed.copy()
    for issue in report["issues"]:
        endpoint = f"{issue['ref']}.{issue['pin']}"
        require(endpoint in pending and issue["kind"] == "reroute"
                and (issue["before"], issue["after"]) == (source, dest),
                f"{endpoint} 改接位置、类型或方向错误")
        pending.remove(endpoint)
        witness(issue["old"], groups[source], endpoint)
        witness(issue["new"], groups[dest], endpoint)
    return dict(seconds=round(elapsed, 6), peak_traced_bytes=peak, changed_pins=report["changed_pins"],
                lost=report["lost"], gained=report["gained"],
                old_peers_shown=len(report["issues"][0]["old"]["peers"]),
                new_peers_shown=len(report["issues"][0]["new"]["peers"]))


def benchmark(n, moved):
    require(n >= 2 and 1 <= moved < n, "器件数至少为 2，改接数须在 1 与器件数减 1 之间")
    targets = min(8, n - moved)
    base = snapshot(n, moved, targets, revised=False)
    revised = snapshot(n, moved, targets, revised=True)
    changed = {f"R{i}.1" for i in range(1, moved + 1)}
    groups = {
        "GND": {f"R{i}.1" for i in range(1, n + 1)},
        "VCC": changed | {f"R{i}.2" for i in range(moved + 1, moved + targets + 1)},
    }
    # Moved pins remain mutually connected. Only pairs crossing from them
    # to stationary members of either partition can disappear or appear.
    lost, gained = moved * (n - moved), moved * targets
    forward = measure(base, revised, changed, groups, "GND", "VCC", lost, gained)
    reverse = measure(revised, base, changed, groups, "VCC", "GND", gained, lost)
    return dict(parts=n, pins=2 * n, original_ground_pairs=comb(n, 2),
                original_supply_pins=targets, forward=forward, reverse=reverse)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parts", type=int, default=10_000, help="器件总数，默认 10000")
    parser.add_argument("--moved", type=int, help="由 GND 改接 VCC 的引脚数，默认取器件数的 1%%，至少 1 个")
    args = parser.parse_args()
    moved = max(1, args.parts // 100) if args.moved is None else args.moved
    try:
        result = benchmark(args.parts, moved)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
