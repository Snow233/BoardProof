"""Bind a saved discussion to parsed boards and the checks actually run."""
import hashlib
import json


def _fingerprint(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=True,
                         separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def review_scope(case, *, strict):
    """Separate from the v1 approval digest. Never reopen a path or a plan.

    Only digests and public option names go into the handoff. Keep unselected
    device identifiers, raw orientation values and plan details in the report.
    """
    result = case["result"]
    lint = result.get("lint")
    mode = "lint" if lint is not None else "sync" if "sync" in result else "compare"
    roles = ("board",) if lint is not None else ("before", "after")
    boards = {}
    for side in roles:
        board = case[side]
        summary = lint[side] if lint is not None else result[side]
        boards[side] = {
            "parts": summary["sha256"], "format": board["format"], "name": board["name"],
            "document": board.get("document_id"), "orientation": board.get("orientation"),
        }
    checks = {}
    if strict:
        checks["lint-strict" if lint is not None else "strict"] = True
    for key in ("impact", "bom"):
        if key in result:
            checks[key] = True
    if "watch" in result:
        checks["watch"] = result["watch"]["before_ref"]
    if "placement" in result:
        checks["placement"] = sorted(result["placement"]["checked"])
    if "editor" in result.get("sync", {}):
        checks["eda"] = result["sync"]["editor"]
    if "intent" in result:
        # Include even those changes that happened to have the same number
        # of matched/missing approvals. CSV references retain their line IDs.
        checks["intent"] = {
            "review": result["intent"],
            "matched": [(i["kind"], i["ref"], i["pin"], i.get("plan_source"))
                        for i in result["issues"] if i.get("approval") == "matched"],
        }
    if lint is not None and "nc" in lint:
        checks["nc"] = lint["nc"]
    return {
        "version": 1, "options": sorted(checks), "boards_sha256": _fingerprint(boards),
        "checks_sha256": _fingerprint({"mode": mode, "options": checks}),
    }
