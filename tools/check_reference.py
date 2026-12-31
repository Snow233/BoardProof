"""Regression on the unmodified easyeda/easyeda-eprj3-format example, supplied locally."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.loader import load

# Independent oracle for the public example. These are logical pad assignments.
REFS = [prefix + str(i) for prefix, n in (("C", 3), ("L", 3), ("R", 6)) for i in range(1, n + 1)]
PINS = {(ref, pin): net for ref in REFS for pin, net in (("1", "GND"), ("2", "VCC"))}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(root):
    return {path.relative_to(root): hashlib.sha256(path.read_bytes()).digest()
            for path in root.rglob("*") if path.is_file()}


def read_pads(lines):
    """Determine test addresses directly from the PCB records, independent of load()."""
    active = False
    refs, pads = {}, []
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        header, _, payload = line.strip().partition("||")
        head = json.loads(header)
        kind = head["type"]
        if kind == "DOCHEAD":
            active = json.loads(payload.removesuffix("|"))["docType"] == "PCB"
        elif active and kind in ("ATTR", "PAD_NET"):
            body = json.loads(payload.removesuffix("|"))
            if kind == "PAD_NET":
                _, uid, pin, _ = json.loads(head["id"])
                pads.append((i, uid, str(pin), body["padNet"]))
            elif body.get("key") == "Designator":
                refs[body["parentId"]] = body["value"]
    addresses = {(refs[uid], pin): (i, net) for i, uid, pin, net in pads}
    require(len(pads) == 24 and {p: v[1] for p, v in addresses.items()} == PINS,
            "输入与官方样例的 24 个焊盘不匹配")
    return addresses


def pin_map(board):
    require(len(board["parts"]) == 12, "应读出 12 个器件")
    return {(p["ref"], pin): net for p in board["parts"] for pin, net in p["pins"].items()}


def check_materials(target, lines, before, compare):
    """Known layout of the pinned example, independent of the loader's traces."""
    from src.bom import summarize

    library_groups = [(197, "R", 398, 6), (199, "L", 380, 3), (201, "C", 362, 3)]
    cases = [("Manufacturer", "manufacturer"), ("Manufacturer Part", "manufacturer_part"),
             ("Supplier", "supplier"), ("Supplier Part", "supplier_part"),
             ("Add into BOM", "add_into_bom")]

    def body(n):
        return json.loads(lines[n - 1].partition("||")[2].removesuffix("|"))

    for line, prefix, first, count in library_groups:
        doc = body(line - 1)
        require(doc["docType"] == "DEVICE", f"第 {line - 1} 行不是指定版本的器件库")
        expected = {}
        for index in range(count):
            n = first + 6*index
            ref = f"{prefix}{index+1}"
            designator, link = body(n - 1), body(n)
            require(designator["key"] == "Designator" and designator["value"] == ref
                    and link["parentId"] == designator["parentId"] and link["key"] == "Device"
                    and link["value"] == doc["uuid"], f"第 {n} 行未找到预期的 {ref} 库引用")
            expected[ref] = [line, n]
        for native, field in cases:
            data = body(line)
            old = data["attributes"][native]
            new = "no" if native == "Add into BOM" else "BoardProof-test"
            require(old and old != new, f"第 {line} 行 {native} 不符合预期")
            data["attributes"][native] = new
            changed = lines.copy()
            changed[line-1] = lines[line-1].partition("||")[0] + "||" + json.dumps(data, ensure_ascii=False) + "|"
            target.write_bytes("\n".join(changed).encode("utf-8"))
            after = load(target)
            result = compare(before, after)
            rows = result["issues"]
            require(pin_map(after) == PINS and len(rows) == count and {r["ref"] for r in rows} == set(expected),
                    f"第 {line} 行 {native} 的影响范围错误")
            for row in rows:
                require((row["kind"], row["before"], row["after"]) == (field, old, new)
                        and row["before_source"]["lines"] == row["after_source"]["lines"] == expected[row["ref"]],
                        f"第 {line} 行 {native} 的证据错误")
            bom = summarize(before, after)
            require(len(bom["changes"]) == count and sorted(d["delta"] for d in bom["group_deltas"]) == [-count,count],
                    f"第 {line} 行 {native} 的物料组数量错误")


def exercise(root, work, compare, *, materials=False):
    before = load(root)
    require(pin_map(before) == PINS, "官方样例的引脚加载结果错误")
    index, = root.glob("*.eprj3")
    pcb, = (root / "pcb").glob("*.epcb2")
    # Copy only the two input files consumed by this test.
    (work / "pcb").mkdir()
    shutil.copyfile(index, work / index.name)
    target = work / "pcb" / pcb.name
    shutil.copyfile(pcb, target)
    require(compare(before, load(work))["issues"] == [], "原样副本应无差异")
    data = target.read_bytes()
    lines = data.decode("utf-8").split("\n")  # Keep empty records ending in |||.
    pads = read_pads(lines)
    if materials:
        check_materials(target, lines, before, compare)

    # Rename both complete nets, including IDs of NET and RULE_SELECTOR records.
    aliases = {"GND": "BOARD_GROUND", "VCC": "BOARD_SUPPLY"}
    renamed = data
    for old, new in aliases.items():
        renamed = renamed.replace(old.encode(), new.encode())
    target.write_bytes(renamed)
    after = load(work)
    require(pin_map(after) == {k: aliases[v] for k, v in PINS.items()}, "网络改名不完整")
    names = sorted((r["kind"], r["before"], r["after"]) for r in compare(before, after)["issues"])
    expected_names = sorted(("net_rename", old, new) for old, new in aliases.items())
    require(names == expected_names, f"等价改名报告错误 {names}")

    for (ref, pin), (i, net) in sorted(pads.items()):
        original = lines[i]
        old_field = f'"padNet":"{net}"'
        require(original.count(old_field) == 1, f"无法定位 {ref}.{pin} 的网络字段")
        opposite = "VCC" if net == "GND" else "GND"
        for kind, replacement in (("detach", ""), ("reroute", opposite)):
            lines[i] = original.replace(old_field, f'"padNet":"{replacement}"')
            target.write_bytes("\n".join(lines).encode("utf-8"))
            lines[i] = original
            after = load(work)
            expected = {**PINS, (ref, pin): replacement}
            require(pin_map(after) == expected, f"{kind} {ref}.{pin} 未准确注入单处故障")
            actual = [(r["kind"], r["ref"], r["pin"], r["before"], r["after"])
                      for r in compare(before, after)["issues"]]
            require(actual == [(kind, ref, pin, net, replacement)],
                    f"预期 {kind} {ref}.{pin} {net!r} → {replacement!r}，实际 {actual}")


def check(project, compare, *, materials=False):
    root = project.resolve(strict=True)
    if root.is_file() and root.suffix == ".eprj3":
        root = root.parent
    require(root.is_dir() and len(list(root.glob("*.eprj3"))) == 1
            and len(list((root / "pcb").glob("*.epcb2"))) == 1, "请指定官方 eprj3-example 工程")
    baseline = fingerprint(root)
    try:
        with tempfile.TemporaryDirectory(prefix="boardproof-") as tmp:
            exercise(root, Path(tmp), compare, materials=materials)
    finally:
        require(fingerprint(root) == baseline, "源工程文件清单或内容已改变")


if __name__ == "__main__":
    from src.review import compare

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="path to example/eprj3-example")
    parser.add_argument("--with-materials", action="store_true", help="另查 3 个器件库各 5 种选料字段变化")
    args = parser.parse_args()
    try:
        check(args.project, compare, materials=args.with_materials)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"FAIL  {error}\n")
    print("PASS  12 parts / 24 pins / 24 detach / 24 reroute / 1 rename / 1 control")
    if args.with_materials:
        print("PASS  3 libraries × 5 attributes / 60 affected component records / 24 pins unchanged")
    print(f"PASS  {65 if args.with_materials else 50} cases, original project SHA-256 digests unchanged")
