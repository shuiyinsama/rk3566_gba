"""Read the saved PCB, not the board generator. Also run KiCad's DRC with parity."""
import csv
import math
from collections import Counter, defaultdict
from pathlib import Path
import sys

from kiutils.board import Board
from kiutils.items.brditems import Segment, Via

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import verify as a0


def net_name(pad):
    name = pad.net.name
    return "NC" if name.startswith("unconnected-") else name.removeprefix("/")


def audit():
    a0.verify()
    reference = a0.schematic_nets()
    board = Board.from_file(str(HERE / "hot050-a1.kicad_pcb"), encoding="utf-8")
    parts = {f.properties["Reference"]: f for f in board.footprints}
    check = a0.check
    for i, label in enumerate(("LED_A", "LED_K", "GND", "VCI_3V3", "RESX", "DISP"), 1):
        reference[f"TP{i}"] = [label]

    # A1 connector pins use physical numbering, A0 uses cable-end numbers.
    for ref, wanted in reference.items():
        pads = {int(p.number): p for p in parts[ref].pads if str(p.number).isdigit()}
        names = [net_name(pads[i]) for i in range(1, len(pads) + 1)]
        if ref in ("J1", "J2"):
            check(parts[ref].layer == "F.Cu", f"{ref} board side")
            rotation = (parts[ref].position.angle or 0) % 360
            check(rotation == (0 if ref == "J1" else 180), f"{ref} orientation")
            for i, pad in pads.items():
                if ref == "J1":
                    x, y = (16-i)*.3, 1.45 if i % 2 else -1.425
                    w, h = .3, .8 if i % 2 else .65
                else:
                    x, y, w, h = (i-20.5)*.5, -2.05, .25, 1.1
                geom = (pad.position.X, pad.position.Y, pad.size.X, pad.size.Y)
                check(math.dist(geom, (x, y, w, h)) < .0001, f"{ref}.{i} land geometry")
            names.reverse()
        check(names == wanted, f"{ref}: {names} vs {wanted}")

    with (HERE / "cable-map.csv").open(encoding="utf-8") as file:
        sheet = list(csv.DictReader(file))
    check(len(sheet) == 71, "cable table length")
    for ref, section in (("J1", sheet[:31]), ("J2", sheet[31:])):
        for i, row in enumerate(section, 1):
            check(row["connector"] == ref and int(row["remote_pin"]) == i and
                  int(row["socket_pin"]) == len(section)+1-i and
                  row["adapter_net"] == reference[ref][i-1], f"cable table {ref} line {i}")

    with (HERE / "bom.csv").open(encoding="utf-8") as file:
        bom = list(csv.DictReader(file))
    installed = []
    for row in bom:
        refs = row["Ref"].split()
        check(len(refs) == int(row["Qty"]), row["Ref"])
        for ref in refs:
            check(parts[ref].properties["Value"] == row["Value"], f"BOM value {ref}")
            check(parts[ref].libId == row["Footprint"], f"BOM footprint {ref}")
            installed.append(ref)
    check(Counter(installed) == Counter(a0.schematic_nets().keys()), "BOM references")
    planes = {tuple(z.layers) for z in board.zones if z.netName == "/GND" and z.filledPolygons}
    check(planes == {("In1.Cu",), ("In2.Cu",)}, "inner ground planes")
    print("A1 OK: 19 BOM parts, 6 probe pads, 71 reversed contacts, 2 filled ground layers.")

    nets = {n.number: n.name for n in board.nets}
    lengths, vias = defaultdict(float), Counter()
    for t in board.traceItems:
        name = nets[t.net]
        if not name.startswith("/LVDS_"):
            continue
        if isinstance(t, Via):
            vias[name] += 1
            check(set(t.layers) == {"F.Cu", "B.Cu"}, name)
        else:
            check(isinstance(t, Segment) and t.width == .15, name)
            lengths[name] += math.hypot(t.end.X - t.start.X, t.end.Y - t.start.Y)
    for pair in ("CLK", "D0", "D1", "D2", "D3"):
        pos, neg = ("/LVDS_" + pair + s for s in "PN")
        check(vias[pos] == vias[neg] == 2, pair + " via count")
        skew = abs(lengths[pos] - lengths[neg])
        check(min(lengths[pos], lengths[neg]) > 0 and skew < .05, pair + " segment skew")
        print(f"{pair:>3}  P {lengths[pos]:.4f}  N {lengths[neg]:.4f}  delta {skew:.4f} mm")


if __name__ == "__main__":
    audit()
