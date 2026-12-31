"""Produce deterministic, reduced PCB connectivity fixtures for BoardProof."""

import argparse
import io
import json
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
BOARD = "ba01000000000001"
PCB = "ba01000000000002"
# Keep component anchors in mil. Model and library identifiers are fictional.
# Stable key, designator, device, package, value, x, y, nets in pin-number order.
PARTS = (
    (1, "J1", "BUS-5", "HDR-5", "BUS", 100, 380, "+3V3 GND SDA SCL ALERT"),
    (2, "U1", "LOG-08", "SO-8", "MCU", 450, 380, "+3V3 GND SDA SCL ALERT RESET TX RX"),
    (3, "U2", "TS-06A", "DFN-6", "TEMP", 910, 380, "SDA SCL GND +3V3 ALERT GND"),
    (4, "J2", "DBG-4", "HDR-4", "UART", 1200, 380, "GND TX RX RESET"),
    (5, "R1", "PU-472", "R0603", "4.7k", 320, 690, "SDA +3V3"),
    (6, "R2", "PU-472", "R0603", "4.7k", 560, 690, "SCL +3V3"),
    (7, "R3", "PU-103", "R0603", "10k", 800, 690, "ALERT +3V3"),
    (8, "R4", "PU-103", "R0603", "10k", 1040, 690, "RESET +3V3"),
    (9, "C1", "DC-104", "C0603", "100nF", 910, 135, "+3V3 GND"),
    (10, "C2", "DC-104", "C0603", "100nF", 450, 135, "+3V3 GND"),
    (11, "C3", "DC-106", "C0805", "10uF", 140, 95, "+3V3 GND"),
)
ALIASES = {
    "+3V3": "VDD_3V3", "GND": "GND_SYS", "SDA": "I2C0_SDA", "SCL": "I2C0_SCL",
    "RESET": "SYS_RST", "ALERT": "TEMP_IRQ", "TX": "UART_TX", "RX": "UART_RX",
}
VARIANTS = ("base", "rename", "swap", "broken", "shift")
ORDER_BOARDS = ("order-a", "order-b")


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def index(name):
    data = {
        "name": name, "format": "folder", "pcb_count": 1,
        "profile": {
            "boards": {BOARD: {"uuid": BOARD, "title": "Thermal Logger", "zIndex": 1}},
            "pcbs": {PCB: {"uuid": PCB, "title": "Main", "board": BOARD}},
            "schematics": {}, "sheets": {},
        },
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def pcb(name, *, uid_board=PCB, title="Main"):
    aliases = ALIASES if name == "rename" else {}
    lines = []

    def emit(kind, identifier, body):
        header = {"type": kind}
        if identifier is not None:
            header.update(ticket=len(lines), id=identifier)
        lines.append(encode(header) + "||" + encode(body) + "|")

    emit("DOCHEAD", None, {"docType": "PCB", "uuid": uid_board})
    emit("META", "META", {
        "title": title, "board": BOARD, "parent": "", "source": "", "zIndex": None,
    })
    emit("CANVAS", "CANVAS", {
        "originX": 0, "originY": 0, "unit": "mil",
        "gridXSize": 25, "gridYSize": 25, "snapXSize": 5, "snapYSize": 5,
        "gridType": "GRID", "multiGridType": "GRID", "highlightValue": 0.5,
        "layerBrightness": "NORMAL",
    })
    for net in ALIASES:
        emit("NET", encode(["NET", aliases.get(net, net)]), {
            "retLine": True, "netType": None, "specialColor": None,
            "differentialName": None, "isPositiveNet": False, "equalLengthGroupName": None,
        })

    for key, ref, device, package, value, x, y, raw in PARTS:
        uid = f"bc{key:014x}"
        pins = raw.split()
        angle, layer = 0, 1
        if name == "shift" and ref == "J1":
            x, angle, layer = x + 100, 90, 2
        if name in ("rename", "swap") and ref == "R1":
            ref = "R11"
        if name == "swap" and ref == "U2":
            pins[0], pins[1] = pins[1], pins[0]
            device = "TS-06B"
        if name == "broken":
            if ref == "C1":
                pins[0] = ""
            if ref == "J1":
                pins[4] = "+3V3"

        # Assignments can precede the component object in a .epcb2 stream.
        for num, net in enumerate(pins, start=1):
            pad = encode(["PAD_NET", uid, str(num), f"e{num}"])
            emit("PAD_NET", pad, {"padNet": aliases.get(net, net), "padLen": None})
        attrs = {"Unique ID": f"sensor-{key}", "DeviceName": encode({"name": device}),
                 "Devices": "[]", "Footprints": "[]"}
        labels = [("Designator", ref), ("Footprint", package), ("Value", value)]
        if name in ORDER_BOARDS and ref == "U2":
            # Keep DeviceName, footprint, value and every pad assignment unchanged.
            attrs.update({"Manufacturer": "Example Fab", "Supplier": "Example Supply", "Add into BOM": "yes"})
            revision = ORDER_BOARDS.index(name) + 1
            labels.extend([("Manufacturer Part", f"TS-06A-R{revision}"),
                           ("Supplier Part", f"ORD-{revision:03d}")])
        emit("COMPONENT", uid, {
            "layerId": layer, "x": x, "y": y, "angle": angle,
            "groupId": 0, "locked": False, "zIndex": -1, "footprintPrimitives": True,
            "attrs": attrs,
        })
        for i, (label, text) in enumerate(labels, start=20):
            visible = label == "Designator"
            emit("ATTR", f"{uid}e{i}", {
                "parentId": uid, "layerId": 3, "key": label, "value": text,
                "locked": False, "zIndex": None, "keyVisible": False, "valueVisible": visible,
                "x": x if visible else None, "y": y + 65 if visible else None,
                "fontFamily": "default", "fontSize": 32, "strokeWidth": 5,
                "bold": 0, "italic": 0, "origin": "CENTER_BOTTOM",
                "angle": 0, "reverse": False, "expansion": 0, "mirror": False,
            })
    return "\n".join(lines) + "\n"


def multiboard():
    """A tiny two-layout archive for trying the real ZIP selector."""
    manifest = json.loads(index("双板选型"))
    manifest["pcb_count"] = 2
    layouts = manifest["profile"]["pcbs"] = {}
    files = {}
    for uid, name, variant in [(PCB, "原型板", "base"), ("ba01000000000003", "试制板", "swap")]:
        layouts[uid] = {"uuid": uid, "title": name, "board": BOARD}
        files[f"双板选型/pcb/{name}.epcb2"] = pcb(variant, uid_board=uid, title=name)
    files["双板选型/双板选型.eprj3"] = encode(manifest)
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w") as output:
        for name, content in sorted(files.items()):
            output.writestr(zipfile.ZipInfo(name), content.encode("utf-8"))
    return target.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="compare on disk without writing")
    group.add_argument("--multiboard", type=Path, metavar="FILE.zip", help="生成一份可选板的双板示例 ZIP")
    args = parser.parse_args()
    if args.multiboard:
        path = args.multiboard
        if path.suffix.lower() != ".zip":
            parser.error("双板示例请指定 .zip 文件")
        data = multiboard()
        try:
            if path.is_file() and not path.is_symlink() and path.stat().st_size == len(data) and path.read_bytes() == data:
                print("Verified", path)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        except OSError as exc:
            parser.error(f"无法新建 {path}，请另选路径。{exc}")
        print("Generated", path)
        return
    check = args.check
    outputs = {HERE / (name+".epcb2"): pcb(name) for name in ORDER_BOARDS}
    for name in VARIANTS:
        outputs[HERE / name / (name+".eprj3")] = index(name)
        outputs[HERE / name / "pcb/Main.epcb2"] = pcb(name)
    for target, text in outputs.items():
        data = text.encode("utf-8")
        if target.is_file() and target.read_bytes() == data:
            continue
        if check:
            raise SystemExit(f"Fixture differs or is missing: {target.relative_to(HERE)}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print("Verified" if check else "Generated", len(VARIANTS), "projects and", len(ORDER_BOARDS), "order PCBs")


if __name__ == "__main__":
    main()
