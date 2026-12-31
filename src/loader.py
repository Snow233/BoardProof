"""Read a local EasyEDA Pro PCB or netlist without changing the source project."""
from __future__ import annotations

import json
import math
from pathlib import Path
import re

from src.materials import SOURCING


_SURROGATE = re.compile(r"[\ud800-\udfff]")


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"JSON 键重复 {key!r}")
        obj[key] = value
    return obj


def _object(obj, where):
    if not isinstance(obj, dict):
        raise ValueError(f"{where} 应为 JSON 对象")
    return obj


def _text(value, key="", *, required=False):
    if value is None:
        value = ""
    if type(value) not in (str, int, float) or (isinstance(value, float) and not math.isfinite(value)):
        raise ValueError(f"{key} 应为文本或有限数值")
    text = str(value).strip()
    if _SURROGATE.search(text):
        raise ValueError(f"{key} 包含无效 Unicode 字符")
    if required and not text:
        raise ValueError(f"缺少 {key}")
    return text


def _coordinate(value, label):
    if value is None:
        return None
    try:
        number = float(_text(value, label))
    except (ValueError, OverflowError):
        raise ValueError(f"{label} 坐标无效") from None
    if not math.isfinite(number):
        raise ValueError(f"{label} 坐标无效")
    return number


def _assign(mapping, key, value, context):
    if key in mapping and mapping[key] != value:
        raise ValueError(f"{context} 的 {key!r} 冲突，{mapping[key]!r} 与 {value!r}")
    mapping[key] = value


def _add_pin(pins, number, net, ref):
    pin = _text(number, f"{ref} 引脚编号", required=True)
    if net is None:
        raise ValueError(f"{ref}.{pin} 缺少网络字段，未连接请写空字符串")
    _assign(pins, pin, _text(net, f"{ref}.{pin} 网络"), f"{ref} 引脚")
    return pin


def _part(ref, uid, device, footprint, value, pins, x=None, y=None):
    ref = _text(ref, "位号 Designator/ref", required=True)
    if ref.endswith("?"):
        raise ValueError(f"位号 {ref!r} 尚未分配")
    if not _object(pins, f"{ref} pins"):
        raise ValueError(f"{ref} 缺少引脚记录")
    checked = {}
    for pin, net in pins.items():
        _add_pin(checked, pin, net, ref)
    return dict(ref=ref, uid=_text(uid, "uid"), device=_text(device, "device"),
                footprint=_text(footprint, "footprint"), value=_text(value, "value"),
                x=_coordinate(x, f"{ref}.x"), y=_coordinate(y, f"{ref}.y"), pins=checked)


def _board(name, fmt, parts):
    refs, uids = set(), set()
    if not parts:
        raise ValueError("没有可读取的元件")
    for part in parts:
        ref, uid = part["ref"], part["uid"]
        if ref in refs:
            raise ValueError(f"位号重复 {ref}")
        if uid and uid in uids:
            raise ValueError(f"元件 uid 重复 {uid}")
        refs.add(ref)
        uids.add(uid)
    return dict(name=name, format=fmt, parts=sorted(parts, key=lambda p: p["ref"]))


def _label(obj):
    """Names can be plain labels, JSON-encoded strings, or name/uuid objects."""
    if isinstance(obj, str) and obj.lstrip().startswith("{"):
        try:
            obj = json.loads(obj, object_pairs_hook=_unique)
        except json.JSONDecodeError:
            pass  # A literal label, e.g. a field expression.
    if isinstance(obj, dict):
        return _text(obj.get("name") or obj.get("title")), _text(obj.get("uuid"))
    return _text(obj), ""


def _sourcing_text(value, key):
    if key == "add_into_bom" and isinstance(value, bool):
        return "true" if value else "false"
    return _text(value, key)


def _fields(attrs, devices, footprints, *, origins=None):
    """Resolve a value and its source together, including library fallbacks."""
    device, device_id = _label(attrs.get("DeviceName"))
    direct_id = _text(attrs.get("Device"))
    device_id = direct_id or device_id
    device_key = "Device" if direct_id else "DeviceName"
    device_meta = (device_key, ("DEVICE", device_id))
    meta = devices.get(device_id, {})
    defaults = _object(meta.get("attributes", {}), "DEVICE.attributes")
    if device:
        device_source = ("DeviceName",)
    elif attrs.get("Manufacturer Part"):
        device, device_source = attrs["Manufacturer Part"], ("Manufacturer Part",)
    elif meta.get("title") or defaults.get("Manufacturer Part"):
        device = meta.get("title") or defaults["Manufacturer Part"]
        device_source = device_meta
    else:
        device, device_source = device_id, (device_key,)
    fp, fp_id = _label(attrs.get("FootprintName"))
    direct_fp = _text(attrs.get("Footprint"))
    fp_source = ("FootprintName",)
    if not fp:
        if direct_fp:
            fp_id, fp_source = direct_fp, ("Footprint",)
        elif not fp_id:
            fp_id, fp_source = _text(defaults.get("Footprint")), device_meta
        fp = footprints.get(fp_id)
        if fp:
            fp_source += (("FOOTPRINT", fp_id),)
        elif not fp_id or fp_id == defaults.get("Footprint"):
            fp = _label(defaults.get("FootprintName"))[0]
            if fp:
                fp_source += device_meta
    value = attrs.get("Value", defaults.get("Value"))
    sourcing = {}
    for key, native in SOURCING.items():
        # Presence, not truthiness: a deliberately cleared instance value
        # must mask its library default, retaining the clearing record.
        if native in attrs:
            source, raw = (native,), attrs[native]
        elif native in defaults:
            source, raw = device_meta, defaults[native]
        else:
            continue
        if text := _sourcing_text(raw, key):
            sourcing[key] = text
        if origins is not None:
            origins[key] = source
    if origins is not None:
        origins.update(ref=("Designator",), device=device_source if device else (),
                       footprint=fp_source if fp or fp_id else (),
                       value=("Value",) if "Value" in attrs else device_meta if "Value" in defaults else ())
    return device, fp or fp_id, value, sourcing


def _native(components):
    # The editor can emit separate subparts under a single designator.
    grouped = {}
    for uid, item in _object(components, "components").items():
        comp = _object(item, uid)
        props = _object(comp.get("props"), f"{uid}.props")
        ref = _text(props.get("Designator"), f"{uid}.Designator", required=True)
        pins = {}
        for n, info in _object(comp.get("pinInfoMap"), f"{ref}.pinInfoMap").items():
            _add_pin(pins, n, _object(info, f"{ref}.{n}").get("net"), ref)
        dev, fp, value, sourcing = _fields(props, {}, {})
        part = _part(ref, _text(uid, "components uid", required=True),
                     dev or props.get("Name"), fp, value, pins)
        part.update(sourcing)
        if ref not in grouped:
            grouped[ref] = part
            continue
        prior = grouped[ref]
        # A subpart id cannot identify the whole device reliably.
        prior["uid"] = ""
        for key in ("device", "footprint", "value"):
            if prior[key] and part[key] and prior[key] != part[key]:
                raise ValueError(f"{ref} 子件 {key} 冲突")
            prior[key] = prior[key] or part[key]
        for key, text in sourcing.items():
            _assign(prior, key, text, f"{ref} 子件")
        for pin, net in part["pins"].items():
            _add_pin(prior["pins"], pin, net, ref)
    return list(grouped.values())


def _json(path):
    return _object(json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique), path.name)


def _netlist(path, fallback=None):
    data = _json(path)
    if "ok" in data and "value" in data:  # Desktop CLI invoke envelope.
        if data["ok"] is not True:
            raise ValueError("CLI 未能导出网表")
        data = data["value"]
        if isinstance(data, str):
            data = json.loads(data.removeprefix("\ufeff"), object_pairs_hook=_unique)
        data = _object(data, "CLI value")
    name = _text(data.get("name") or data.get("projectId"), "name") or fallback or path.stem
    if "components" in data and "parts" in data:
        raise ValueError("同时提供 components 和 parts，无法确定权威网表")
    if "components" in data:
        return _board(name, "jlceda", _native(data["components"]))
    if not isinstance(data.get("parts"), list):
        raise ValueError("网表需提供 components 对象或 parts 数组")
    parts = []
    for row in data["parts"]:
        p = _object(row, "parts[*]")
        part = _part(p.get("ref"), p.get("uid"), p.get("device") or p.get("name"),
                     p.get("footprint"), p.get("value"), p.get("pins"), p.get("x"), p.get("y"))
        for key in SOURCING:
            if key in p and (text := _sourcing_text(p[key], key)):
                part[key] = text
        parts.append(part)
    return _board(name, "json", parts)


def _records(path):
    decoder = json.JSONDecoder(object_pairs_hook=_unique)
    with path.open(encoding="utf-8-sig") as stream:
        for i, line in enumerate(stream, 1):
            if not (line := line.strip()):
                continue
            try:
                head, end = decoder.raw_decode(line)
                kind = _text(_object(head, "记录头").get("type"), "记录类型", required=True)
                if line[end:end+2] != "||":
                    raise ValueError("记录缺少 || 分隔符")
                if kind not in {"DOCHEAD", "META", "ATTR", "PAD_NET", "COMPONENT"}:
                    continue
                payload = line[end+2:].removesuffix("|").strip()
                obj = _object(decoder.decode(payload), kind)
                yield kind, head.get("id"), obj, i
            except ValueError as e:
                raise ValueError(f"{path.name} 第 {i} 行，{e}") from e


def _pcb(path, *, board_id="", title="", fmt="epcb2"):
    devices, footprints, components, attrs, pins = {}, {}, {}, {}, {}
    pad_lines = {}
    component_lines, attr_lines, library_lines = {}, {}, {}
    doc, doc_id, seen_pcb = "", "", False
    pcb_id = board_id
    for kind, ident, body, i in _records(path):
        if kind == "DOCHEAD":
            doc = _text(body.get("docType"), "DOCHEAD.docType", required=True)
            doc_id = _text(body.get("uuid"))
            if doc == "PCB":
                if seen_pcb:
                    raise ValueError("文件中包含多个 PCB 文档")
                if board_id and doc_id and doc_id != board_id:
                    raise ValueError("PCB 文档 UUID 与 .eprj3 索引不一致")
                pcb_id = doc_id or board_id
                seen_pcb = True
        elif kind == "META" and doc_id:
            if doc in {"DEVICE", "FOOTPRINT"}:
                library_lines.setdefault((doc, doc_id), []).append(i)
            if doc == "DEVICE":
                _assign(devices, doc_id, body, "器件库")
            elif doc == "FOOTPRINT":
                _assign(footprints, doc_id, _text(body.get("title")), "封装库")
        elif doc == "PCB":
            if kind == "COMPONENT":
                uid = _text(ident, f"第 {i} 行 COMPONENT.id", required=True)
                if uid in components:
                    raise ValueError(f"元件 uid 重复 {uid}")
                components[uid] = body
                component_lines[uid] = i
            elif kind == "ATTR" and body.get("parentId"):
                parent = _text(body["parentId"])
                key = _text(body.get("key"), "ATTR.key", required=True)
                if key in {"Designator", "Device", "DeviceName", "Footprint", "FootprintName",
                           "Value"} or key in SOURCING.values():
                    _assign(attrs.setdefault(parent, {}), key, body.get("value"), f"{parent} 属性")
                    attr_lines.setdefault(parent, {}).setdefault(key, []).append(i)
            elif kind == "PAD_NET":
                key = json.loads(ident) if isinstance(ident, str) else ident
                if not isinstance(key, list) or len(key) not in (3, 4) or key[0] != "PAD_NET":
                    raise ValueError(f"第 {i} 行 PAD_NET.id 格式错误")
                uid = _text(key[1], "PAD_NET 元件 ID", required=True)
                pin = _add_pin(pins.setdefault(uid, {}), key[2], body.get("padNet"), uid)
                # Designators can appear later and one pin can span multiple pads.
                pad_lines.setdefault(uid, {}).setdefault(pin, []).append(i)
    if not seen_pcb:
        raise ValueError("缺少 docType 为 PCB 的 DOCHEAD")
    orphan = pins.keys() - components.keys()
    if orphan:
        raise ValueError(f"PAD_NET 引用不存在的元件 {min(orphan)}")
    parts, field_lines, orientation = [], {}, {}
    for uid, body in components.items():
        props = dict(_object(body.get("attrs", {}), f"{uid}.attrs"))
        sources = {key: [component_lines[uid]] for key in props}
        for key, val in attrs.get(uid, {}).items():
            _assign(props, key, val, f"{uid} 属性")
            sources.setdefault(key, []).extend(attr_lines[uid][key])
        origins = {}
        dev, fp, value, sourcing = _fields(props, devices, footprints, origins=origins)
        part = _part(props.get("Designator"), uid, dev, fp, value, pins.get(uid, {}),
                     body.get("x"), body.get("y"))
        part.update(sourcing)
        parts.append(part)
        # Orientation is optional for the normal electrical review. Do not
        # default missing data to top/zero, or change the v1 intent digest.
        layer, angle = body.get("layerId"), body.get("angle")
        if (type(layer) is int and layer in (1, 2) and
                (type(angle) is int or type(angle) is float and math.isfinite(angle))):
            orientation[part["ref"]] = {"layer_id": layer, "angle_deg": angle % 360}
        fields = field_lines[part["ref"]] = {"uid": [component_lines[uid]]}
        for field, keys in origins.items():
            lines = {n for key in keys for n in sources.get(key, library_lines.get(key, []))}
            if lines:
                fields[field] = sorted(lines)
    board = _board(title or path.stem, fmt, parts)
    if pcb_id:
        board["document_id"] = pcb_id
    board["orientation"] = orientation
    board["trace"] = {
        "file": path.name,
        "lines": {p["ref"]: pad_lines[p["uid"]] for p in board["parts"]},
        "fields": field_lines,
    }
    return board


def _pcb_choices(path):
    profile = _object(_json(path).get("profile"), "profile")
    pcbs = _object(profile.get("pcbs"), "profile.pcbs")
    choices, titles = {}, set()
    for key, value in pcbs.items():
        if key != _text(key, "PCB UUID", required=True) or not key.isprintable():
            raise ValueError("PCB UUID 含空白边界或控制字符")
        entry = _object(value, key)
        title = _text(entry.get("title"), f"PCB {key} title", required=True)
        if "/" in title or "\\" in title or title in (".", "..") or not title.isprintable():
            raise ValueError(f"非法 PCB 文件名 {title!r}")
        if entry.get("uuid") and entry["uuid"] != key:
            raise ValueError(f"PCB {title} 的 UUID 与索引键不一致")
        if title in titles:
            raise ValueError(f"PCB 名称重复 {title}")
        titles.add(title)
        choices[key] = title
    if not choices:
        raise ValueError("索引没有可选的 PCB")
    return choices


def _select_pcb(path, selector):
    choices = _pcb_choices(path)
    selected = [(key, title) for key, title in choices.items()
                if selector is None or selector in (key, title)]
    if len(selected) != 1:
        raise ValueError("请指定唯一 PCB 名称或 UUID，可选 " + ("、".join(choices.values()) or "无"))
    return selected[0]


def _index_file(path):
    if path.is_dir():
        files = [p for p in path.iterdir() if p.suffix.lower() == ".eprj3" and p.is_file()]
        if len(files) != 1:
            raise ValueError("工程目录中须有且仅有一个 .eprj3 索引")
        return files[0]
    return path


def list_pcbs(path: str | Path) -> list[dict]:
    """List index entries without opening a board or selecting the first one."""
    path = Path(path)
    try:
        path = _index_file(path)
        if path.suffix.lower() == ".zip":
            from .project_zip import open_project_zip

            with open_project_zip(path) as (index, _):
                choices = _pcb_choices(index)
        elif path.suffix.lower() == ".eprj3":
            choices = _pcb_choices(path)
        else:
            raise ValueError("仅工程目录、.eprj3 或 .zip 支持列出 PCB")
        titles = set(choices.values())
        rows = []
        for uid, title in choices.items():
            # A UUID can also occur as another board's title. Keep the same
            # uniqueness rule as _select_pcb, even when both selectors collide.
            selector = uid if uid == title or uid not in titles else title if title not in choices else None
            rows.append({"uuid": uid, "title": title, "selector": selector})
        return rows
    except (OSError, ValueError, RecursionError) as err:
        raise ValueError(f"{path.name}，{err}") from err


def _project(path, selector):
    uid, name = _select_pcb(path, selector)
    file = path.parent / "pcb" / (name + ".epcb2")
    if not file.resolve().is_relative_to(path.parent.resolve()):
        raise ValueError("PCB 文件位于项目目录之外")
    return _pcb(file, board_id=uid, title=name, fmt="eprj3")


def load(path: str | Path, pcb: str | None = None, *, netlist_name: str | None = None) -> dict:
    """Read one board. For multi-board projects pass a PCB title or UUID."""
    path = Path(path)
    try:
        path = _index_file(path)
        ext = path.suffix.lower()
        if ext == ".eprj3":
            return _project(path, pcb)
        if ext == ".zip":
            from .project_zip import open_project_zip

            with open_project_zip(path) as (index, board):
                uid, name = _select_pcb(index, pcb)
                return _pcb(board(name), board_id=uid, title=name, fmt="eprj3")
        if pcb is not None:
            raise ValueError("仅工程目录、.eprj3 或 .zip 可指定 PCB")
        if ext == ".epcb2":
            return _pcb(path)
        if ext in (".json", ".net"):
            return _netlist(path, netlist_name)
        raise ValueError("不支持的输入，请提供 .eprj3 工程或其 .zip 包、.epcb2 或 JSON 网表")
    except (OSError, ValueError, RecursionError) as err:
        raise ValueError(f"{path.name}，{err}") from err
