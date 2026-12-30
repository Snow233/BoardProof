"""Apply pin-specific, UID-bound no-connect approvals to a single-board scan."""
import csv
from copy import deepcopy
from pathlib import Path

from src.lint import _finding, _sort_key, summary
from src.review import endpoint_label


_HEADER = ["ref", "pin", "uid", "reason"]


def _rows(path):
    """Keep CSV line numbers physical and preserve identifiers verbatim."""
    try:
        lines = path.read_bytes().splitlines()
    except OSError as exc:
        raise ValueError(f"NC 清单读取失败，{exc}") from exc
    if not lines:
        raise ValueError("NC 清单第 1 行缺少表头 ref,pin,uid,reason")
    seen = {}
    for number, raw in enumerate(lines, 1):
        where = f"NC 清单第 {number} 行"
        try:
            text = raw.decode("utf-8-sig" if number == 1 else "utf-8")
            row = next(csv.reader([text], strict=True))
        except (UnicodeError, csv.Error) as exc:
            raise ValueError(f"{where} 应为单行 UTF-8 CSV，{exc}") from exc
        if number == 1:
            if row != _HEADER:
                raise ValueError(f"{where} 表头必须为 ref,pin,uid,reason")
            continue
        if len(row) != len(_HEADER):
            raise ValueError(f"{where} 应有 4 列，实际 {len(row)} 列")
        for field, value in zip(_HEADER, row):
            if not value or value.strip() != value or not value.isprintable():
                raise ValueError(f"{where} {field} 禁止空值、首尾空白或不可见字符")
            if field != "reason" and any(c in value for c in "*?[]"):
                raise ValueError(f"{where} {field} 禁止通配符")
        key = row[0], row[1]
        if key in seen:
            raise ValueError(f"{where} 与第 {seen[key]} 行重复指定同一引脚")
        seen[key] = number
        yield dict(zip(_HEADER, row), line=number,
                   plan_source={"file": path.name, "lines": [number]})
    if not seen:
        raise ValueError("NC 清单第 2 行缺少记录，至少需要一项")


def apply_nc_plan(board, report, path, *, filename=None):
    """Return a separate lint report, approving only actual empty-pin warnings."""
    result = deepcopy(report)
    parts = {p["ref"]: p for p in board["parts"]}
    items = result["findings"]
    pending = {(f["ref"], f["pin"]): i for i, f in enumerate(items)
               if f["rule"] == "boardproof/lint/unassigned-pin" and f["severity"] == "warning"}
    approved = set()
    accepted, stale = [], []
    result["nc"] = {"accepted": accepted, "stale": stale}
    for row in _rows(Path(path)):
        if filename:
            row["plan_source"]["file"] = filename
        ref, pin = row["ref"], row["pin"]
        part = parts.get(ref)
        net = part["pins"].get(pin) if part else None
        if not part:
            cause = "位号不存在"
        elif not part["uid"]:
            cause = "当前器件缺少 UID"
        elif part["uid"] != row["uid"]:
            cause = "器件 UID 不匹配"
        elif net is None:
            cause = "引脚不存在"
        elif net:
            cause = f"已接入网络 {net}"
        elif (ref, pin) not in pending:
            cause = "未找到对应的空网警告"
        else:
            index = pending[ref, pin]
            approved.add(index)
            if "source" in items[index]:
                row["source"] = items[index]["source"]
            accepted.append(row)
            continue

        message = f"NC 清单第 {row['line']} 行失效，{endpoint_label(ref, pin)} {cause}"
        warning = _finding(board, severity="warning", rule="stale-nc", ref=ref, pin=pin,
                           net=net or "", message=message, plan_source=row["plan_source"])
        if "source" in warning:
            row["source"] = warning["source"]
        else:
            warning["source"] = row["plan_source"]
        row.update(message=message, net=net, current_uid=part["uid"] if part else None)
        stale.append(row)
        items.append(warning)

    result["findings"] = sorted((f for i, f in enumerate(items) if i not in approved),
                                key=_sort_key)
    result.update(summary(result["findings"]))
    return result
