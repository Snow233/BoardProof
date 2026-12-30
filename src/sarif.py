"""Render BoardProof findings as SARIF 2.1.0 for CI and code scanning tools."""
from __future__ import annotations

import json
from typing import Any

from .intent import observation_text
from .review import endpoint_label

_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
_URI = "https://github.com/Snow233/BoardProof"


def _message(case: dict[str, Any], issue: dict[str, Any]) -> str:
    before = issue.get("before", "")
    after = issue.get("after", "")
    ref = issue.get("ref", "")
    pin = issue.get("pin", "")
    endpoint = endpoint_label(ref, pin) if ref and pin else ref
    transition = f" {before!r} → {after!r}" if before != after else ""
    where = f" {endpoint}" if endpoint else ""
    return f"{case.get('title', 'BoardProof')}{where} {issue.get('label', issue.get('kind', 'change'))}{transition}".strip()


def _location(issue: dict[str, Any], field: str) -> dict[str, Any] | None:
    source = issue.get(field)
    if not isinstance(source, dict) or not source.get("file") or not source.get("lines"):
        return None
    line = source["lines"][0]
    if type(line) is not int or line < 1:
        return None
    return {
        "physicalLocation": {
            "artifactLocation": {"uri": str(source["file"])},
            "region": {"startLine": line},
        }
    }


def _intent_findings(case, rules):
    plan = case["result"].get("intent", {})

    def entry(name, label, text, properties):
        rule_id = "boardproof/" + name
        rules.setdefault(rule_id, {"id": rule_id, "name": name,
                                   "shortDescription": {"text": label}, "helpUri": _URI})
        return {"ruleId": rule_id, "level": "error",
                "message": {"text": f"{case.get('title', 'BoardProof')} {label} · {text}"},
                "properties": {"case": case.get("title", ""), **properties}}

    for item in plan.get("missing", []):
        actual = item.get("observed")
        text = _message({"title": ""}, item)
        if actual:
            text += "，实际 " + " → ".join(observation_text(actual[k]) for k in ("before", "after"))
        if item.get("identity_changed"):
            text += "，器件身份变化，无法沿用审批"
        result = entry("intent-missing", "未按清单执行", text, item)
        locations = [loc for field in ("after_source", "before_source", "plan_source")
                     if (loc := _location(item, field))]
        if locations:
            result["locations"] = locations
        yield result
    for field, values in plan.get("mismatches", {}).items():
        text = f"{field} 预期 {values['expected']}，实际 {values['actual']}"
        yield entry("intent-mismatch", "清单字段不符", text, {"field": field, **values})


def render(cases: list[dict[str, Any]]) -> str:
    """Return a deterministic SARIF document containing every review issue."""
    if not cases:
        raise ValueError("SARIF 报告需要至少一个对比结果")
    rules: dict[str, dict[str, Any]] = {}
    results = []
    for case in cases:
        report = case.get("result", {})
        if "intent" in report:
            results.extend(_intent_findings(case, rules))
        for issue in report.get("issues", []):
            kind = str(issue.get("kind", "change"))
            rule_id = f"boardproof/{kind}"
            rules.setdefault(rule_id, {
                "id": rule_id,
                "name": kind,
                "shortDescription": {"text": issue.get("label", kind)},
                "helpUri": _URI,
            })
            severity = issue.get("severity")
            level = "note" if severity == "info" else "error"
            locations = [loc for loc in (_location(issue, "before_source"),
                                          _location(issue, "after_source")) if loc]
            result = {
                "ruleId": rule_id,
                "level": level,
                "message": {"text": _message(case, issue)},
                "properties": {
                    "case": case.get("title", ""),
                    "kind": kind,
                    "severity": severity,
                    "ref": issue.get("ref", ""),
                    "pin": issue.get("pin", ""),
                    "before": issue.get("before", ""),
                    "after": issue.get("after", ""),
                },
            }
            if locations:
                result["locations"] = locations
            if "approval" in issue:
                matched = issue["approval"] == "matched"
                result["properties"]["approval"] = issue["approval"]
                result["message"]["text"] = ("已匹配 · " if matched else "计划外 · ") + result["message"]["text"]
                if matched and not case.get("strict"):
                    result["level"] = "note"
                if "plan_source" in issue:
                    result["properties"]["plan_source"] = issue["plan_source"]
            if "sync" in report:
                result["properties"]["mode"] = "schematic-to-pcb"
            if "unmatched_pins" in issue:
                result["properties"]["unmatched_pins"] = issue["unmatched_pins"]
            results.append(result)
        lint = report.get("lint")
        for finding in lint.get("findings", []) if isinstance(lint, dict) else []:
            rule_id = str(finding.get("rule", "boardproof/lint"))
            message = str(finding.get("message", rule_id))
            rules.setdefault(rule_id, {
                "id": rule_id,
                "name": rule_id.rsplit("/", 1)[-1],
                "shortDescription": {"text": rule_id.rsplit("/", 1)[-1]},
                "helpUri": _URI,
            })
            severity = finding.get("severity")
            level = "error" if severity == "error" else "warning" if severity == "warning" else "note"
            ref = finding.get("ref", "")
            pin = finding.get("pin", "")
            endpoint = endpoint_label(ref, pin) if ref and pin else ref
            where = f" {endpoint}" if endpoint else ""
            result = {
                "ruleId": rule_id,
                "level": level,
                "message": {"text": f"{case.get('title', 'BoardProof')}{where} {message}".strip()},
                "properties": {
                    "case": case.get("title", ""),
                    "severity": severity,
                    "ref": ref,
                    "pin": pin,
                    "net": finding.get("net", ""),
                },
            }
            if "endpoints" in finding:
                result["properties"]["endpoints"] = finding["endpoints"]
            if "plan_source" in finding:
                result["properties"]["plan_source"] = finding["plan_source"]
            location = _location(finding, "source")
            if location:
                result["locations"] = [location]
                result["properties"]["lines"] = finding["source"]["lines"]
            results.append(result)
    document = {
        "$schema": _SCHEMA,
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "BoardProof",
                "informationUri": _URI,
                "rules": [rules[key] for key in sorted(rules)],
            }},
            "results": results,
        }],
    }
    return json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
