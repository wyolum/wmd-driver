#!/usr/bin/env python3
"""Generate the WMD row driver board (.kicad_pcb) from the schematic's netlist.

Usage, with KiCad's own Python (it provides pcbnew):
    KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
    kicad-cli sch export netlist -o NETLIST.net 2026-12-27_wmd_driver.kicad_sch
    $KPY gen_pcb.py NETLIST.net OUTPUT.kicad_pcb [--route]
Overwrites OUTPUT, so hand edits made in KiCad are lost. Without --route the board is placed only.
--route needs freerouting-cli on PATH.

Coordinates are millimetres on the page of the old adapter board (WyoDisplay.kicad_pcb), so the three
M3 holes, the right-hand edge and J3 / J4 have the same numbers as on that board.
Each part is given by the position of its pad 1 and its rotation (degrees counter-clockwise).

Plan of the board, seen from the component side:
    left   power entry at the top, then Pico 1, then Pico 2: parallel, USB at the left edge, pin 1 at lower left
    right  six identical channels round the edge, two at the top, two at the right, two at the bottom
    middle the small parts of Pico 1 and two of the three mounting holes
"""
import os
import re
import shutil
import subprocess
import sys

import pcbnew

STOCK = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"
LEFT, RIGHT, TOP, BOTTOM = 35.796, 145.796, 50.04, 155.04
HOLES = [(111.76, 83.82), (111.76, 129.54), (143.256, 103.632)]
P = 2.54
# Depths of one row channel, measured inward from its connector pads
D_EDGE, D_R2, D_R1, D_RN, D_U9, D_U1 = 1.65, 2.77, 5.31, 7.96, 11.08, 18.70
D_CAP = 3.5                         # capacitor centre line to chip pin 1 / 16

# Picos: pin 1 of each, and the distance from a pin row to its breakout holes
PX, WIDE, OUT = 39.4, 17.78, 7.4
PY = {"A1": 107.90, "A2": 145.34}


def pico_pin(a, n):
    """Position of Pico pin n (1 to 40)."""
    return (PX + (n - 1) * P, PY[a]) if n <= 20 else (PX + (40 - n) * P, PY[a] - WIDE)


# header: (Pico, its first pin, number of pins)
BREAKOUT = {"J9": ("A1", 15, 6), "J10": ("A1", 30, 11), "J11": ("A2", 1, 20), "J12": ("A2", 21, 20)}
PICO_NAMES = ("GP0 GP1 GND GP2 GP3 GP4 GP5 GND GP6 GP7 GP8 GP9 GND GP10 GP11 GP12 GP13 GND GP14 GP15 "
              "GP16 GP17 GND GP18 GP19 GP20 GP21 GND GP22 RUN GP26 GP27 AGND GP28 VREF 3V3 3V3EN GND VSYS VBUS").split()
JOBS = {                            # what the used pins do, printed under the module
    "A1": {1: "TX", 2: "RX", 4: "D0", 5: "D1", 6: "D2", 7: "D3", 9: "D4", 10: "D5", 11: "CLK", 12: "LAT", 14: "OE",
           21: "SDA", 22: "SCL", 24: "SW", 25: "A", 26: "B", 27: "BAK", 29: "CNF"},
    "A2": {1: "TX", 2: "RX"},
}
J8_NAMES = ["CNF", "SDA", "SCL", "SW", "A", "B", "BAK", "GND", "3V3"]

PLACE = {
    "A1": (*pico_pin("A1", 1), 90), "A2": (*pico_pin("A2", 1), 90),
    "J7": (48.0, TOP + 4.74, 180), "F1": (57.5, 53.4, 0), "C7": (77.0, 57.0, 0),
    "D1": (44.0, 76.6, 0), "D2": (44.0, 71.4, 0),        # pad 1 is not the origin: see place()
    "J8": (113.8, 78.3, 270), "C8": (89.6, 78.3, 90),
    "R52": (97.0, 84.6, 0), "R53": (97.0, 87.6, 0),
    "R49": (95.0, 108.6, 0), "R50": (95.0, 111.6, 0), "R51": (95.0, 114.6, 0),
}
for ref, (a, first, count) in BREAKOUT.items():
    x, y = pico_pin(a, first)
    PLACE[ref] = (x, y + OUT, 90) if first <= 20 else (x, y - OUT, 270)


def channel(k, side, first):
    """Place channel k: connector pin 1 at `first` along the edge; the chip's pin rows line up with rows 0 to 7."""
    lo = 8 * k
    if side == "right":
        x = RIGHT - D_EDGE - 0.001
        PLACE[f"J{k + 1}"] = (x, first, 0)
        PLACE[f"RN{k + 1}"] = (x - D_RN, first - P, 270)
        PLACE[f"U{k + 1}"] = (x - D_U1, first, 0)
        for b in range(8):
            PLACE[f"R{lo + b + 1}"] = (x - D_R1, first + b * P, 0)
        PLACE[f"C{k + 1}"] = (x - D_U9 - 1.3, first - D_CAP, 180)
    elif side == "top":
        y = TOP + D_EDGE
        PLACE[f"J{k + 1}"] = (first, y, 90)
        PLACE[f"RN{k + 1}"] = (first - P, y + D_RN, 0)
        PLACE[f"U{k + 1}"] = (first, y + D_U1, 90)
        for b in range(8):
            PLACE[f"R{lo + b + 1}"] = (first + b * P, y + D_R1, 90)
        PLACE[f"C{k + 1}"] = (first - D_CAP, y + D_U9 + 1.3, 270)
    else:
        y = BOTTOM - D_EDGE
        PLACE[f"J{k + 1}"] = (first, y, 270)
        PLACE[f"RN{k + 1}"] = (first + P, y - D_RN, 180)
        PLACE[f"U{k + 1}"] = (first, y - D_U1, 270)
        for b in range(8):
            PLACE[f"R{lo + b + 1}"] = (first - b * P, y - D_R1, 270)
        PLACE[f"C{k + 1}"] = (first + D_CAP, y - D_U9 - 1.3, 90)


channel(0, "top", 97.88)
channel(1, "top", 123.28)
channel(2, "right", 78.105)
channel(3, "right", 108.585)
channel(4, "bottom", 140.7)
channel(5, "bottom", 115.3)

WIDTHS = {                          # net class: (track, via, drill, nets)
    "Power": (1.0, 1.0, 0.5, ["+5V", "/5V_IN", "/VSYS_1", "/VSYS_2"]),
    "Ground": (0.5, 0.8, 0.4, ["GND", "+3V3"]),
}


def mm(v):
    return pcbnew.FromMM(float(v))


def pt(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def read_netlist(path):
    raw = open(path).read()
    parts = {}
    for c in re.split(r'\n\s*\(comp\b', raw.split("(libparts")[0])[1:]:
        ref = re.search(r'\(ref "([^"]+)"', c).group(1)
        parts[ref] = {
            "value": re.search(r'\(value "([^"]*)"', c).group(1),
            "fp": re.search(r'\(footprint "([^"]*)"', c).group(1),
            "uuid": re.findall(r'\(tstamps "([^"]+)"\)', c)[-1],
            "ds": (re.search(r'\(datasheet "([^"]*)"', c) or [0, ""])[1],
            "desc": (re.search(r'\(description "((?:[^"\\]|\\.)*)"', c) or [0, ""])[1],
        }
    pin_net = {}
    for name, body in re.findall(r'\(net\s+\(code "[^"]*"\)\s+\(name "([^"]*)"\)(.*?)(?=\(net\s+\(code|\Z)', raw, re.S):
        for r, p in re.findall(r'\(ref "([^"]+)"\)\s+\(pin "([^"]+)"\)', body):
            pin_net[r, p] = name
    return parts, pin_net


def label(board, s, x, y, size=1.0, rot=0, layer=pcbnew.F_SilkS):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetPosition(pt(x, y))
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(size * 0.15))
    t.SetTextAngleDegrees(rot)
    t.SetLayer(layer)
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    board.Add(t)


def build(netlist):
    parts, pin_net = read_netlist(netlist)
    if set(parts) != set(PLACE):
        sys.exit(f"PLACEMENT FAILED: only in netlist {sorted(set(parts) - set(PLACE))}, only in PLACE {sorted(set(PLACE) - set(parts))}")
    board = pcbnew.BOARD()
    nets = {}
    for name in sorted(set(pin_net.values())):
        nets[name] = pcbnew.NETINFO_ITEM(board, name)
        board.Add(nets[name])
    edge = pcbnew.PCB_SHAPE(board)
    edge.SetShape(pcbnew.SHAPE_T_RECT)
    edge.SetStart(pt(LEFT, TOP))
    edge.SetEnd(pt(RIGHT, BOTTOM))
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(mm(0.1))
    board.Add(edge)
    for i, (x, y) in enumerate(HOLES):
        fp = pcbnew.FootprintLoad(f"{STOCK}/MountingHole.pretty", "MountingHole_3.2mm_M3_ISO7380")
        fp.SetFPID(pcbnew.LIB_ID("MountingHole", "MountingHole_3.2mm_M3_ISO7380"))
        fp.SetReference(f"H{i + 1}")
        fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM)
        fp.Value().SetVisible(False)
        fp.Reference().SetVisible(False)
        fp.SetPosition(pt(x, y))
        board.Add(fp)
    for ref, p in parts.items():
        lib, name = p["fp"].split(":")
        fp = pcbnew.FootprintLoad(f"{STOCK}/{lib}.pretty", name)
        if fp is None:
            sys.exit(f"PLACEMENT FAILED: footprint {p['fp']} for {ref} not found")
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(p["value"])
        fp.SetPath(pcbnew.KIID_PATH("/" + p["uuid"]))
        for key, val in (("Datasheet", p["ds"]), ("Description", p["desc"])):
            f = fp.GetField(key)
            if f:
                f.SetText(val)
        x, y, rot = PLACE[ref]
        fp.SetPosition(pt(x, y))          # pad 1 is the origin of every footprint here except D_SMA (its centre)
        fp.SetOrientationDegrees(rot)
        for pad in fp.Pads():
            net = pin_net.get((ref, pad.GetNumber()))
            if net:
                pad.SetNet(nets[net])
        board.Add(fp)
    return board


def rules(board, clearance):
    bds = board.GetDesignSettings()
    bds.m_CopperEdgeClearance = mm(0.3)
    ns = bds.m_NetSettings
    d = ns.GetDefaultNetclass()
    d.SetClearance(mm(clearance))
    d.SetTrackWidth(mm(0.25))
    d.SetViaDiameter(mm(0.7))
    d.SetViaDrill(mm(0.35))
    for cls, (w, via, drill, names) in WIDTHS.items():
        c = pcbnew.NETCLASS(cls)
        c.SetClearance(mm(clearance))
        c.SetTrackWidth(mm(w))
        c.SetViaDiameter(mm(via))
        c.SetViaDrill(mm(drill))
        ns.SetNetclass(cls, c)
        for n in names:
            ns.SetNetclassPatternAssignment(n, cls)


def ground_zones(board):
    net = board.FindNet("GND")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(net)
        z.SetLocalClearance(mm(0.25))
        z.SetMinThickness(mm(0.25))
        z.SetThermalReliefGap(mm(0.25))
        z.SetThermalReliefSpokeWidth(mm(0.35))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        o = z.Outline()
        o.NewOutline()
        for x, y in ((LEFT, TOP), (RIGHT, TOP), (RIGHT, BOTTOM), (LEFT, BOTTOM)):
            o.Append(pt(x + (0.4 if x == LEFT else -0.4), y + (0.4 if y == TOP else -0.4)))
        board.Add(z)


def silk(board):
    """Names and labels. Chip bodies carry the names of the whole channel; there is no room beside the small parts."""
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        fp.Value().SetVisible(False)
        fp.Reference().SetVisible(False)
        # the header pins and the USB socket stick out past the edge: do not print them there
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() == pcbnew.F_SilkS and g.GetClass() == "PCB_SHAPE":
                box = g.GetBoundingBox()
                m = mm(0.15)
                if (box.GetLeft() < mm(LEFT) + m or box.GetRight() > mm(RIGHT) - m
                        or box.GetTop() < mm(TOP) + m or box.GetBottom() > mm(BOTTOM) - m):
                    g.SetLayer(pcbnew.F_Fab)
                elif ref in ("J1", "J2", "J3", "J4", "J5", "J6"):      # pin 1 corner: the printed row numbers go there
                    g.SetLayer(pcbnew.F_Fab)
    for k in range(6):
        lo = 8 * k
        ux, uy, rot = PLACE[f"U{k + 1}"]
        dx, dy = {0: (3.81, 8.89), 90: (8.89, -3.81), 270: (-8.89, 3.81)}[rot]
        t = 90 if rot == 0 else 0
        for i, s in enumerate((f"U{k + 1} 74AHCT595N", f"RN{k + 1} 8x10k  C{k + 1} 100n", f"R{lo + 1}-R{lo + 8} 330")):
            o = 1.6 * (i - 1)
            label(board, s, ux + dx + (o if t else 0), uy + dy + (0 if t else o), 0.9, t)
        # the display row beside each connector pin, and the connector's name off one end
        jx, jy, jrot = PLACE[f"J{k + 1}"]
        for b in range(9):
            t = str(lo + b) if b < 8 else "G"
            if jrot == 0:
                label(board, t, jx - 1.46, jy + b * P, 0.8, 90)
            else:
                label(board, t, jx + (b if jrot == 90 else -b) * P, jy + (1.46 if jrot == 90 else -1.46), 0.8)
        label(board, f"J{k + 1}", *{0: (jx - 0.2, jy + (-2.5 if k == 2 else 8 * P + 2.5)), 90: (jx - 2.6, jy), 270: (jx + 2.6, jy)}[jrot], 1.0)
    # Pico pins: one name between the pin and its hole, clear of the module; the job of a used pin under the module
    for a in PY:
        for n in range(1, 41):
            x, y = pico_pin(a, n)
            out = 1 if n <= 20 else -1
            label(board, PICO_NAMES[n - 1], x, y + out * 3.85, 0.8, 90)
            if n in JOBS[a]:
                label(board, JOBS[a][n], x, y - out * 2.7, 0.8, 90)
    for i, t in enumerate(J8_NAMES):
        label(board, t, PLACE["J8"][0] - i * P, PLACE["J8"][1] - 2.85, 0.8, 90)
    for s, x, y, size, rot in (
            ("PICO 1", 75.8, 82.4, 2.0, 0), ("ROWS", 84.4, 82.6, 1.2, 0), ("J10", 67.6, 82.72, 0.8, 0), ("J9", 72.4, 115.3, 0.8, 0),
            ("PICO 2", 50.0, 116.9, 2.0, 0), ("BLUETOOTH", 61.5, 117.1, 1.2, 0),
            ("J12", 90.7, 120.16, 0.8, 0), ("J11", 90.7, 152.74, 0.8, 0),
            ("1", 62.0, 99.0, 5.0, 0), ("2", 62.0, 136.4, 5.0, 0),
            ("USB", 41.5, 99.0, 1.0, 90), ("USB", 41.5, 136.4, 1.0, 90),
            ("5V IN", 45.5, 63.2, 1.2, 0), ("+", 48.0, 60.9, 1.2, 0), ("GND", 43.0, 60.9, 0.9, 0),
            ("F1 3A", 62.5, 60.2, 1.0, 0), ("C7 1000u", 79.5, 63.4, 1.0, 0),
            ("D1", 49.0, 76.6, 1.0, 0), ("D2", 49.0, 71.4, 1.0, 0),
            ("J8 OLED", 118.4, 78.3, 0.8, 0), ("C8", 87.3, 76.5, 0.8, 90),
            ("R52 4k7", 92.6, 84.6, 0.8, 0), ("R53 4k7", 92.6, 87.6, 0.8, 0),
            ("R49 33", 101.6, 108.6, 0.8, 0), ("R50 33", 101.6, 111.6, 0.8, 0), ("R51 10k", 101.9, 114.6, 0.8, 0),
            ("WMD ROW DRIVER", 71.0, 71.0, 2.0, 0), ("WYOLUM  2026-12-27  REV 0.2", 71.0, 74.2, 1.0, 0)):
        label(board, s, x, y, size, rot)


def keep_clear(board):
    """Keep tracks away from both sides of the module, chip and header ground pins, so each has room for two spokes to the pour."""
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref[0] not in "AU" and ref not in ("J8", *BREAKOUT):
            continue
        for pad in fp.Pads():
            if pad.GetNetname() != "GND":
                continue
            c, across = pad.GetPosition(), fp.GetOrientationDegrees() % 180 == 90
            w, h = (0.6, 1.85) if across else (1.85, 0.6)
            z = pcbnew.ZONE(board)
            z.SetIsRuleArea(True)
            z.SetDoNotAllowTracks(True)
            z.SetDoNotAllowVias(True)
            z.SetDoNotAllowPads(False)
            z.SetDoNotAllowFootprints(False)
            z.SetDoNotAllowZoneFills(False)
            z.SetLayerSet(pcbnew.LSET.AllCuMask(2))
            z.SetZoneName("keep_clear")
            o = z.Outline()
            o.NewOutline()
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                o.Append(pcbnew.VECTOR2I(c.x + mm(sx * w), c.y + mm(sy * h)))
            board.Add(z)


def route(board, out, passes):
    cli = shutil.which("freerouting-cli")
    if not cli:
        sys.exit("ROUTING FAILED: freerouting-cli is not on PATH")
    stem = os.path.splitext(out)[0]
    dsn, ses, log = stem + ".dsn", stem + ".ses", stem + ".freerouting.log"
    keep_clear(board)
    rules(board, 0.21)                     # a little more than the 0.2 mm that DRC checks
    pcbnew.SaveBoard(out, board)
    for pad in board.GetPads():             # the pours on both layers carry ground, so the router does not see that net
        if pad.GetNetname() == "GND":
            pad.SetNetCode(0)
    if not pcbnew.ExportSpecctraDSN(board, dsn):
        sys.exit("ROUTING FAILED: could not export the DSN file")
    if os.path.exists(ses):
        os.remove(ses)
    with open(log, "w") as f:
        try:
            subprocess.run([cli, "-de", dsn, "-do", ses, "-mp", str(passes)], stdout=f, stderr=subprocess.STDOUT, timeout=90)
        except subprocess.TimeoutExpired:
            sys.exit(f"ROUTING FAILED: the router did not finish in 90 s, see {log}")
    if not os.path.isfile(ses):
        sys.exit(f"ROUTING FAILED: no session file, see {log}")
    board = pcbnew.LoadBoard(out)
    if not pcbnew.ImportSpecctraSES(board, ses):
        sys.exit("ROUTING FAILED: could not import the session file")
    for z in list(board.Zones()):
        if z.GetZoneName() == "keep_clear":
            board.Remove(z)
    return board


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.exit("usage: gen_pcb.py NETLIST.net OUTPUT.kicad_pcb [--route]")
    board = build(args[0])
    silk(board)
    if "--route" in sys.argv:
        board = route(board, args[1], 60)
        ground_zones(board)
    rules(board, 0.2)
    pcbnew.SaveBoard(args[1], board)
    tracks = [t for t in board.GetTracks()]
    vias = sum(t.GetClass() == "PCB_VIA" for t in tracks)
    print(f"wrote {args[1]}: {RIGHT - LEFT:.1f} x {BOTTOM - TOP:.1f} mm, {len(PLACE)} parts, {len(tracks) - vias} track segments, {vias} vias")
