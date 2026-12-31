"""Render a deterministic Markdown review summary for CI job summaries.

The report is intentionally self-contained and text-only so it can be written
to ``$GITHUB_STEP_SUMMARY`` or attached to a pull request without requiring a
browser.  It reuses the already parsed result object and never reads project
files while rendering.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from .intent import observation_text
from .review import endpoint_label
from .sync import hint_text, summary as sync_summary


def _stamp(body):
    return "<!-- BoardProof CLI " + hashlib.sha256(body.encode("utf-8")).hexdigest() + " -->\n"


def generated_by_boardproof(text):
    """A manual summary, or one edited since export, is not a refresh target."""
    body, _, stamp = text.rpartition("\n\n")
    return body.startswith("# BoardProof 审查摘要\n") and stamp == _stamp(body)


def _single_line(value):
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in str(value))


def _cell(value: Any) -> str:
    """Escape text for a Markdown table cell without changing its meaning."""
    if value is None:
        return ""
    text = _single_line(value).replace("\\", "\\\\")
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([|\[\]*_`~])", r"\\\1", text)


def _code(value: Any) -> str:
    if value is None or value == "":
        return ""
    text = _single_line(value).replace("|", r"\|")
    # Backslashes do not escape backticks inside a CommonMark code span.
    fence = "`" * (1 + max(map(len, re.findall("`+", text)), default=0))
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return fence + pad + text + pad + fence


def _evidence(issue: dict[str, Any], sync=False) -> str:
    traces = []
    for field, label in (("before_source", "原理图" if sync else "旧"), ("after_source", "PCB" if sync else "新")):
        source = issue.get(field)
        if not isinstance(source, dict) or not source.get("file") or not source.get("lines"):
            continue
        lines = ",".join(str(line) for line in source["lines"])
        traces.append(f"{label} {_code(str(source['file']) + '#' + lines)}")
    source = issue.get("source")
    if not traces and isinstance(source, dict) and source.get("file") and source.get("lines"):
        lines = ",".join(str(line) for line in source["lines"])
        traces.append(f"源 {_code(str(source['file']) + '#' + lines)}")
    plan = issue.get("plan_source")
    if plan and plan != source:
        traces.append(f"清单 {_code(plan['file'] + '#' + str(plan['lines'][0]))}")
    return "<br>".join(traces)


def _net(value):
    if value is None:
        return "（无此脚）"
    return _code(value) if value else "（空网）"


def _watch_rows(tracked, sync=False):
    old, new = tracked["before_ref"], tracked["after_ref"]
    identity = " · 身份待核" if tracked["identity_changed"] else ""
    lines = [f"### 接口追踪 · {_code(old)} → {_code(new) if new else '已移除'}{identity}", ""]
    if not tracked["rows"]:
        return lines + ["未发现该接口的引脚声明或同网端点变化。", ""]
    names = ("原理图", "PCB") if sync else ("旧版", "新版")
    lines.extend([f"| {names[0]}引脚与网络 | {names[1]}引脚与网络 | 移除同网 | 新增同网 | 引脚证据 |",
                  "| --- | --- | --- | --- | --- |"])

    def peers(count, labels):
        suffix = " …" if count > len(labels) else ""
        return str(count) + (" · " + "、".join(map(_code, labels)) + suffix if labels else "")

    for row in tracked["rows"]:
        def side(ref, net):
            label = _code(endpoint_label(ref, row["pin"])) + " " if net is not None else ""
            return label + _net(net)
        lines.append("| " + " | ".join((
            side(old, row["before"]), side(new, row["after"]), peers(row["lost"], row["removed"]),
            peers(row["gained"], row["added"]), _evidence(row, sync))) + " |")
    return lines + [""]


def _transition(issue: dict[str, Any]) -> str:
    if "placement" in issue:
        return (f"{_code(issue['before_ref'])} {_code(issue['before'])} → "
                f"{_code(issue['after_ref']) if issue['after_ref'] else ''} {_code(issue['after'])}"
                f" · {_cell(issue['placement']['summary'])}")
    if "unmatched_pins" in issue:
        return f"{len(issue['unmatched_pins'])} 个单侧引脚"
    before = issue.get("before", "")
    after = issue.get("after", "")
    if before == after:
        return ""
    if issue.get("pin"):
        return f"{_net(before)} → {_net(after)}"
    old = "无此器件" if issue.get("kind") == "part_added" else _code(before) or "（未填写）"
    new = "无此器件" if issue.get("kind") == "part_removed" else _code(after) or "（未填写）"
    return f"{old} → {new}"


def _verdict(result: dict[str, Any]) -> str:
    if result.get("intent", {}).get("ok") is False:
        return "清单不符"
    verdict = result.get("verdict")
    return {"unchanged": "无差异", "renamed": "仅改名", "review": "待核对"}.get(
        verdict, str(verdict or "未知"))


def _summary_rows(result: dict[str, Any]) -> list[tuple[str, Any]]:
    lint = result.get("lint")
    if isinstance(lint, dict) and "verdict" not in result:
        board = lint.get("board", {})
        counts = lint.get("counts", {})
        errors = counts.get("error", 0)
        warnings = counts.get("warning", 0)
        status = "通过" if lint["ok"] else "需处理"
        rows = [
            ("板名", board.get("name", "")),
            ("格式", board.get("format", "")),
            ("器件数量", board.get("parts", 0)),
            ("结论", status),
            ("静态检查", f"错误 {errors}，警告 {warnings}，提示 "
             f"{counts.get('info', 0)}"),
        ]
        if "nc" in lint:
            nc = lint["nc"]
            rows.append(("NC 清单", f"已确认 {len(nc['accepted'])}，失效 {len(nc['stale'])}"))
        return rows
    rows = [
        ("结论", _verdict(result)),
        ("器件匹配", result.get("matched", 0)),
        ("引脚变化", result.get("changed_pins", 0)),
        ("其他待核", result.get("review", 0)),
        ("网络或位号改名", result.get("info", 0)),
        ("同网引脚对", f"减少 {result.get('lost', 0)}，新增 {result.get('gained', 0)}"),
    ]
    if "sync" in result:
        sync = result["sync"]
        rows = [
            ("结论", "引脚网络一致" if sync["ok"] else "引脚网络不一致"),
            ("按位号匹配", f"{result['matched']} 件"),
            ("双方都有的引脚", f"一致 {sync['same']} 脚，网络不同 {sync['different']} 脚"),
            ("单侧引脚", f"仅原理图 {sync['only_schematic']} 脚，仅 PCB {sync['only_pcb']} 脚"),
            ("范围", "原理图 → PCB，仅核对位号、脚号和网名，未核对物料与实际布线"),
        ]
        if not sync["ok"] and "sync_review" in result:
            rows.append(("核对顺序", sync_summary(result["sync_review"])))
        if "editor" in sync:
            ed = sync["editor"]
            rows.append(("桌面交叉核对", f"原理图 {ed['pages']} 页，PCB 焊盘与文件一致 "
                         f"{ed['verified_pins']} 脚，已验证 {ed['verified_files']} 个输入文件未变"))
    intent = result.get("intent")
    if isinstance(intent, dict):
        rows.append(("改版意图", "符合" if intent.get("ok") else "不符"))
        rows.append(("清单匹配", f"{intent.get('matched', 0)}/{intent.get('expected', 0)}"))
        rows.append(("计划外 / 未执行", f"{len(intent.get('unexpected', []))} / "
                    f"{len(intent.get('missing', []))}"))
        if "bound" in intent:
            rows.append(("版本绑定", "已绑定" if intent["bound"] else "未绑定"))
    impact = result.get("impact")
    if isinstance(impact, dict):
        rows.append(("全板网络影响", f"{impact.get('changed', 0)} 个区域，移除端点 "
                    f"{impact.get('removed_endpoints', 0)}，新增端点 "
                    f"{impact.get('added_endpoints', 0)}"))
    bom = result.get("bom")
    if isinstance(bom, dict):
        rows.append(("BOM 影响", f"属性变化 {len(bom.get('changes', []))}，新增 "
                    f"{len(bom.get('added', []))}，移除 {len(bom.get('removed', []))}，"
                    f"数量变化 {len(bom.get('group_deltas', []))}"))
    if isinstance(lint, dict):
        counts = lint.get("counts", {})
        rows.append(("静态检查", f"错误 {counts.get('error', 0)}，警告 "
                    f"{counts.get('warning', 0)}，提示 {counts.get('info', 0)}"))
    return rows


def _impact_rows(impact):
    if not impact.get("rows"):
        return []
    lines = ["### 网络变化举例", "", "| 网络区域 | 改接引脚 | 减少同网引脚对 | 新增同网引脚对 |",
             "| --- | --- | --- | --- |"]
    for row in impact["rows"]:
        region = " → ".join("、".join(map(_code, row[side + "_nets"])) or "（无）"
                            for side in ("before", "after"))
        moves = []
        for m in row["moves"]:
            moves.append(" → ".join(_code(endpoint_label(m[side + "_ref"], m["pin"])) + " " + _code(m[side])
                                    for side in ("before", "after")))
        cols = [region, "<br>".join([str(row["moved"]), *moves])]
        for key in ("lost", "gained"):
            pairs = [f"{_code(p['net'])} {_code(p['a'])} ↔ {_code(p['b'])}" for p in row[key + "_examples"]]
            cols.append("<br>".join([str(row[key]), *pairs]))
        lines.append("| " + " | ".join(cols) + " |")
    return lines + [""]


def _intent_rows(plan):
    lines = []
    if plan.get("mismatches"):
        lines.extend(["### 清单字段不符", "", "| 字段 | 清单预期 | 本次实际 |", "| --- | --- | --- |"])
        for key, diff in plan["mismatches"].items():
            lines.append(f"| {_code(key)} | {_code(diff['expected'])} | {_code(diff['actual'])} |")
        lines.append("")
    if plan.get("missing"):
        lines.extend(["### 未按清单执行", "", "| 位置 | 预期改动 | 两版实际值 | 证据 |",
                      "| --- | --- | --- | --- |"])
        for item in plan["missing"]:
            ref, pin = item.get("ref", ""), item.get("pin", "")
            at = endpoint_label(ref, pin) if pin else ref
            observed = item.get("observed")
            actual = " → ".join(_code(observation_text(observed[side])) for side in ("before", "after")) \
                if observed else "请核对两版工程"
            if item.get("identity_changed"):
                actual += "（器件身份变化，无法沿用审批）"
            expected = _cell(item.get("label", item.get("kind", ""))) + " " + _transition(item)
            lines.append(f"| {_code(at)} | {expected} | {actual} | {_evidence(item)} |")
        lines.append("")
    return lines


def render(cases: list[dict[str, Any]]) -> str:
    """Return a deterministic Markdown summary for one or more review cases."""
    if not cases:
        raise ValueError("Markdown 报告需要至少一个对比结果")
    lines = ["# BoardProof 审查摘要", ""]
    for case in cases:
        title = _cell(case.get("title", "BoardProof"))
        result = case.get("result", {})
        lines.extend([f"## {title}", "", "| 项目 | 结果 |", "| --- | --- |"])
        lines.extend(f"| {_cell(label)} | {_cell(value)} |" for label, value in _summary_rows(result))
        lines.append("")

        issues = result.get("issues", [])
        lint = result.get("lint")
        lint_findings = lint.get("findings", []) if isinstance(lint, dict) else []
        if "placement" in result:
            checked = result["placement"]
            unchanged = "、".join(map(_code, checked["unchanged"])) or "无"
            lines.extend([f"关键件位置核对 {len(checked['checked'])} 件，未变化 {unchanged}。"
                          "仅核对锚点、角度和板面，需另查装配与开孔。", ""])
        if "watch" in result:
            lines.extend(_watch_rows(result["watch"], "sync" in result))
        if "intent" in result:
            lines.extend(_intent_rows(result["intent"]))
        if "impact" in result:
            lines.extend(_impact_rows(result["impact"]))
        groups = result.get("sync_review", {}).get("groups")
        if groups:
            lines.extend(["### 端点相同的异名网络", "",
                          "仍须确认网络标签和外部引用。下方逐条发现保留了每个引脚。", "",
                          "| 原理图 | PCB | 端点数 |", "| --- | --- | --- |"])
            for group in groups:
                lines.append(f"| {_code(group['before'])} | {_code(group['after'])} | {group['pins']} |")
            lines.append("")
        if lint and "nc" in lint:
            lines.extend(["### NC 核对记录", "", "| 状态 | 引脚 | 清单 UID | 留空理由 | 证据 |",
                          "| --- | --- | --- | --- | --- |"])
            for field, status in (("accepted", "已确认"), ("stale", "已失效")):
                for row in lint["nc"][field]:
                    label = endpoint_label(row["ref"], row["pin"])
                    lines.append("| " + " | ".join((status, _code(label), _code(row["uid"]),
                                                     _code(row["reason"]), _evidence(row))) + " |")
            lines.append("")
        if not issues and not lint_findings:
            if result.get("intent", {}).get("ok") is False:
                lines.extend(["两版没有实际改动，仍有清单要求未满足，请检查所选版本和审批记录。", ""])
                continue
            lines.extend(["未发现静态检查问题。" if lint else "没有发现逐条变更。", ""])
            continue
        subject = "说明" if lint else "变更"
        lines.extend([
            "### 逐条发现",
            "",
            f"| 级别 | 类型 | 位号 / 引脚 | {subject} | 证据 |",
            "| --- | --- | --- | --- | --- |",
        ])
        levels = {"change": "变更", "review": "待核", "info": "提示",
                  "error": "错误", "warning": "警告"}
        for issue in issues:
            severity = levels.get(issue.get("severity"), issue.get("severity", ""))
            if issue.get("approval"):
                severity = ("计划外" if issue["approval"] == "unexpected" else "已匹配") + " · " + severity
            ref = issue.get("ref", "")
            pin = issue.get("pin", "")
            endpoint = endpoint_label(ref, pin) if ref and pin else ref
            evidence = _evidence(issue, "sync" in result)
            if "sync_hint" in issue:
                hint = issue["sync_hint"]
                if hint["reason"] != "same_members":
                    severity = "优先核对"
                evidence = "<br>".join(filter(None, (_cell(hint_text(hint)), evidence)))
            lines.append("| " + " | ".join((
                _cell(severity),
                _cell(issue.get("label", issue.get("kind", ""))),
                _code(endpoint),
                _transition(issue),
                evidence,
            )) + " |")
        if lint_findings:
            for finding in lint_findings:
                severity = levels.get(finding.get("severity"), finding.get("severity", ""))
                ref = finding.get("ref", "")
                pin = finding.get("pin", "")
                endpoint = endpoint_label(ref, pin) if ref and pin else ref
                if finding.get("endpoints"):
                    endpoint = "、".join(endpoint_label(p["ref"], p["pin"]) for p in finding["endpoints"])
                lines.append("| " + " | ".join((
                    _cell(severity),
                    _cell(finding.get("rule", "")),
                    _code(endpoint),
                    _cell(finding.get("message", "")),
                    _evidence(finding),
                )) + " |")
        lines.append("")
    body = "\n".join(lines).rstrip()
    return body + "\n\n" + _stamp(body)


__all__ = ["render"]
