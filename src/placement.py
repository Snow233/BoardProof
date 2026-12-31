"""Guard selected component anchors in two PCB revisions, without inferring fit."""
from __future__ import annotations

import math


MIL_MM = 0.0254
# Suppress arithmetic noise only. This is not an assembly tolerance.
EPS_MIL = EPS_DEG = 1e-6


def _pose(board, part, side):
    ref = part["ref"]
    direction = board.get("orientation", {}).get(ref)
    if not direction or part["x"] is None or part["y"] is None:
        lines = board["trace"]["fields"][ref]["uid"]
        raise ValueError(f"{side} {ref} 的位置资料不完整，请核对 "
                         f"{board['trace']['file']} 第 {lines[0]} 行的 x、y、angle 和 layerId（1 或 2）")
    return {"x_mil": part["x"], "y_mil": part["y"], **direction}


def _number(n):
    return str(int(n)) if n == int(n) else str(n)


def _describe(pose):
    surface = "顶面" if pose["layer_id"] == 1 else "底面"
    return (f"{surface} · ({_number(pose['x_mil'])}, {_number(pose['y_mil'])}) mil"
            f" · {_number(pose['angle_deg'])}°")


def _delta(a, b):
    dx = b["x_mil"] - a["x_mil"]
    dy = b["y_mil"] - a["y_mil"]
    distance = math.hypot(dx, dy)
    if not math.isfinite(distance):
        raise ValueError("关键件坐标差超出数值范围")
    flags, labels = [], []
    dx_mm, dy_mm, distance_mm = (round(v * MIL_MM, 9) for v in (dx, dy, distance))
    if distance > EPS_MIL:
        flags.append("moved")
        labels.append(f"锚点位移 {_number(distance_mm)} mm"
                      f"（ΔX {_number(dx_mm)} mm，ΔY {_number(dy_mm)} mm）")
    if abs(math.remainder(b["angle_deg"] - a["angle_deg"], 360)) > EPS_DEG:
        flags.append("rotated")
        labels.append("角度变化")
    if a["layer_id"] != b["layer_id"]:
        flags.append("flipped")
        labels.append("翻面")
    return dict(flags=flags, summary=" · ".join(labels), dx_mm=dx_mm, dy_mm=dy_mm, distance_mm=distance_mm)


def check(left, right, refs, old, new, match):
    """Use the global match. Never calculate motion between two different IDs."""
    if any(board["format"] not in ("epcb2", "eprj3") for board in (left, right)):
        raise ValueError("关键件位置需要两份 PCB 工程、工程 ZIP 或 .epcb2，网表不能核对朝向")
    if isinstance(refs, str) or any(not isinstance(r, str) or not r.strip() or r != r.strip() for r in refs):
        raise ValueError("请提供变更前的有效关键件位号")
    if len(set(refs)) != len(refs):
        raise ValueError("关键件位号重复，请每个位号只指定一次")
    rows = []
    for ref in sorted(refs):
        if ref not in old:
            raise ValueError(f"找不到变更前关键件 {ref}，请核对所选 PCB 和旧版位号")
        other = match.get(ref, "")
        a = _pose(left, old[ref], "旧版")
        b = _pose(right, new[other], "新版") if other else None
        after = _describe(b) if b else "无对应器件"
        if not other:
            delta = {"flags": ["removed"], "summary": "未找到原器件，请核对删件与结构件清单"}
        elif old[ref]["uid"] != new[other]["uid"]:
            after = "同位号新 ID · " + after
            delta = {"flags": ["identity"], "summary": "器件 ID 不同，无法对同一器件计算位移"}
        else:
            delta = _delta(a, b)
        rows.append(dict(before_ref=ref, after_ref=other, before=_describe(a), after=after,
                         placement=dict(before=a, after=b, **delta)))
    return rows
