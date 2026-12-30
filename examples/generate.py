"""Produce deterministic, reduced PCB connectivity fixtures for BoardProof."""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOARD = "ba01000000000001"
PCB = "ba01000000000002"
# Keep geometric centres in mil. Model and library identifiers are fictional.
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
VARIANTS = ("base", "rename", "swap", "broken")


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


def pcb(name):
    aliases = ALIASES if name == "rename" else {}
    lines = []

    def emit(kind, identifier, body):
        header = {"type": kind}
        if identifier is not None:
            header.update(ticket=len(lines), id=identifier)
        lines.append(encode(header) + "||" + encode(body) + "|")

    emit("DOCHEAD", None, {"docType": "PCB", "uuid": PCB})
    emit("META", "META", {
        "title": "Main", "board": BOARD, "parent": "", "source": "", "zIndex": None,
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
        emit("COMPONENT", uid, {
            "layerId": 1, "x": x, "y": y, "angle": 0,
            "groupId": 0, "locked": False, "zIndex": -1, "footprintPrimitives": True,
            "attrs": {"Unique ID": f"sensor-{key}", "DeviceName": encode({"name": device}),
                      "Devices": "[]", "Footprints": "[]"},
        })
        for i, (label, text) in enumerate((
            ("Designator", ref), ("Footprint", package), ("Value", value),
        ), start=20):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare on disk without writing")
    check = parser.parse_args().check
    for name in VARIANTS:
        for relative, text in ((f"{name}.eprj3", index(name)), ("pcb/Main.epcb2", pcb(name))):
            target = HERE / name / relative
            if check:
                if not target.is_file() or target.read_bytes() != text.encode("utf-8"):
                    raise SystemExit(f"Fixture differs or is missing: {target.relative_to(HERE)}")
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(text.encode("utf-8"))
    print("Verified" if check else "Generated", len(VARIANTS), "projects")


if __name__ == "__main__":
    main()
