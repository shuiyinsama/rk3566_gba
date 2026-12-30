"""Offline A0 wiring audit. Run with Python 3.10+ and kiutils 1.4.8."""
import csv
import re
from collections import Counter
from pathlib import Path

from kiutils.schematic import Schematic


HERE = Path(__file__).resolve().parent
BOARD = HERE.parents[1] / "docs/radxa-cm3-io-board-v1360/radxa_cm3_io_board_v1360.asc"


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def board_nets():
    """Use the PADS routes, independently of the draft pin map."""
    nets = {}
    signal = None
    with BOARD.open(encoding="latin-1") as source:
        for line in source:
            if line.startswith("*SIGNAL*"):
                signal = line.split()[1].split("/")[-1].replace("LVDS_TX0_", "LVDS_")
            elif line.startswith("*"):
                signal = None
            elif signal and "LCD1." in line:
                for number in re.findall(r"\bLCD1\.(\d+)\b", line):
                    pin = int(number)
                    check(nets.setdefault(pin, signal) == signal, f"LCD1.{pin}: net conflict")
    return nets


def schematic_nets():
    # A0 uses one straight wire from each used pin to a local label.
    # Fail on topologies this small checker cannot follow.
    sch = Schematic.from_file(str(HERE / "lcd1-hot050.kicad_sch"))
    symbols = {s.libId: s for s in sch.libSymbols}
    labels = {(n.position.X, n.position.Y): n.text for n in sch.labels}
    endpoints = {(n.position.X, n.position.Y): "NC" for n in sch.noConnects}
    check(not sch.junctions and len(labels) == len(sch.labels), "unexpected junction/labels")
    for wire in sch.graphicalItems:
        check(wire.type == "wire" and len(wire.points) == 2, "unsupported wiring")
        a, b = [(p.X, p.Y) for p in wire.points]
        if a in labels:
            a, b = b, a
        check(a not in endpoints and b in labels, f"check wire at {a}")
        endpoints[a] = labels.pop(b)
    check(not labels, "unwired label")
    bom = {}
    with (HERE / "bom.csv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            refs = row["Ref"].split()
            check(len(refs) == int(row["Qty"]), f"BOM quantity for {refs}")
            for ref in refs:
                check(ref not in bom, f"duplicate BOM reference {ref}")
                bom[ref] = row["Value"]
    result = {}
    for part in sch.schematicSymbols:
        properties = {p.key: p.value for p in part.properties}
        ref = properties["Reference"]
        check(ref in bom, f"missing BOM reference {ref}")
        if ref.startswith(("R", "U")):
            check(properties["Value"] == bom[ref], f"{ref} value mismatch")
        check(not part.mirror and not part.position.angle, f"check orientation of {ref}")
        pins = {}
        for unit in symbols[part.libId].units:
            for pin in unit.pins:
                x = round(part.position.X + pin.position.X, 4)
                y = round(part.position.Y - pin.position.Y, 4)
                pins[int(pin.number)] = endpoints.pop((x, y))
        check(ref not in result and len(pins) == len(part.pins), f"check {ref}")
        result[ref] = [pins[i] for i in range(1, len(pins) + 1)]
    check(not endpoints, "unused wire or NC")
    check(bom.keys() == result.keys(), "extra BOM references")
    check(bom["R8"] == "10R 1%", "review initial backlight current")
    return result


def verify():
    with (HERE / "pin-map.csv").open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    check([int(r["screen_pin"]) for r in rows] == list(range(1, 41)), "screen pin order")
    board, sch = board_nets(), schematic_nets()
    # Hot Display Rev 0-0 pp. 6-8. Keep independent of KiCad and CSV.
    screen = """LED_A LED_A LED_K LED_K VCI_3V3 VCI_3V3 NC MODE LENS SHLR UPDN
        GND GND GND LVDS_CLKN LVDS_CLKP GND GND LVDS_D3N LVDS_D3P
        GND GND LVDS_D2N LVDS_D2P GND GND LVDS_D1N LVDS_D1P
        GND GND LVDS_D0N LVDS_D0P GND GND RESX NC NC NC DISP NC""".split()
    check(sch["J2"] == screen == [r["net"] for r in rows], "J2 pinout mismatch")
    check(len(sch["J1"]) == 31, "LCD1 pin count")
    for number, net in enumerate(sch["J1"], 1):
        signal = board.get(number, "")
        allowed = signal if signal == "GND" or signal.startswith("LVDS_") else "NC"
        check(net == allowed, f"LCD1.{number}: {net} vs {allowed}")
    for row in rows:
        actual = [int(p) for p in row["lcd1_pins"].split()]
        expected = sorted(i for i, name in board.items() if name == row["net"])
        check(actual == expected, f"J2.{row['screen_pin']}: LCD1 mismatch")
    check(sch["J3"] == "VIN_5V GND VCI_3V3 GND RESX DISP BL_CTRL GND".split(), "J3")
    check(sch["U1"] == "VIN_5V BL_CTRL SW GND COMP LED_K".split(), "DBV pinout")
    check(sch["D1"] == ["LED_A", "SW"], "D1 polarity")
    for ref, nets in {
        "R1": "MODE GND", "R2": "LENS VCI_3V3", "R3": "SHLR VCI_3V3",
        "R4": "UPDN VCI_3V3", "R5": "RESX GND", "R6": "DISP GND",
        "R7": "BL_CTRL GND", "R8": "LED_K GND", "L1": "VIN_5V SW",
        "C1": "VCI_3V3 GND", "C2": "VCI_3V3 GND", "C3": "VIN_5V GND",
        "C4": "LED_A GND", "C5": "COMP GND"
    }.items():
        check(sorted(sch[ref]) == sorted(nets.split()), ref)
    counts = Counter(net for pins in sch.values() for net in pins)
    check(all(n > 1 for n in counts.values()), "unpaired net")
    print(f"OK: {len(sch)} parts, {sum(counts.values())} pins, {counts['NC']} NC, LCD1 and HOT050 agree.")


if __name__ == "__main__":
    verify()
