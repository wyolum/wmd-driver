#!/usr/bin/env python3
"""Generate the WMD row driver board (.kicad_pcb) from the schematic's netlist.

Usage, with KiCad's own Python (it provides pcbnew):
    KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
    kicad-cli sch export netlist -o NETLIST.net 2026-12-27_wmd_driver.kicad_sch
    $KPY gen_pcb.py NETLIST.net OUTPUT.kicad_pcb
Overwrites OUTPUT, so hand edits made in KiCad are lost: make them here. Every track is written out below
and no autorouter is needed, so the same netlist always gives the same board.

Coordinates are millimetres on the page of the old adapter board (WyoDisplay.kicad_pcb), so the three
M3 holes, the right-hand edge and J3 / J4 have the same numbers as on that board.
Each part is given by the position of its pad 1 and its rotation (degrees counter-clockwise).

Plan of the board, seen from the component side:
    left   power entry at the top, then Pico 1, then Pico 2: parallel, USB at the left edge, pin 1 at lower left
    right  six identical channels round the edge, two at the top, two at the right, two at the bottom
    middle the small parts of Pico 1 and two of the three mounting holes

Plan of the tracks:
    rows   six copies of one drawing, top copper: chip, pull-down network, 330 ohm, connector
    bus    clock, latch, output enable and data run as one group, top copper, from Pico 1 to the gap between U3
           and U4, then bottom copper under the chips: up through U3 and U2 to U1, down through U4 and U5 to U6
    +5 V   bottom copper beside the bus, under all six chips
    ground both layers, joined by vias every few millimetres
"""
import math
import os
import re
import sys

import pcbnew

STOCK = next((p for p in (os.environ.get("KICAD10_FOOTPRINT_DIR", ""),
                          "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints",
                          "/usr/share/kicad/footprints") if p and os.path.isdir(p)), None)
if STOCK is None:
    sys.exit("KiCad's footprint folder was not found. Set KICAD10_FOOTPRINT_DIR to it.")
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
    "R52": (97.0, 86.0, 0), "R53": (97.0, 88.8, 0),
    "R51": (94.0, 107.2, 0), "R50": (94.0, 109.8, 0), "R49": (94.0, 112.4, 0),     # in line with the bus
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
            ("R52 4k7", 100.8, 84.2, 0.8, 0), ("R53 4k7", 100.8, 90.6, 0.8, 0),
            ("R51 10k", 100.7, 107.2, 0.8, 0), ("R50 33", 100.4, 109.8, 0.8, 0), ("R49 33", 100.4, 112.4, 0.8, 0),
            ("WMD ROW DRIVER", 71.0, 71.0, 2.0, 0), ("WYOLUM  2026-12-31  REV 0.3", 71.0, 74.2, 1.0, 0)):
        label(board, s, x, y, size, rot)


class Draw:
    """Tracks and vias. Each one takes its net from the pad it starts at, and corners are cut at 45 degrees."""

    def __init__(self, board):
        self.board = board
        self.pad = {(fp.GetReference(), p.GetNumber()): p for fp in board.GetFootprints() for p in fp.Pads()}

    def at(self, ref, num):
        p = self.pad[ref, str(num)].GetPosition()
        return pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)

    def track(self, start, layer, width, *pts, cut=0.0):
        """Track on the net of pad `start` (ref, number) through pts. A point is (x, y) or a pad (ref, number)."""
        net = self.pad[start[0], str(start[1])].GetNet()
        pts = [self.at(*p) if isinstance(p[0], str) else p for p in pts]
        out = [pts[0]]
        for a, b, c in zip(pts, pts[1:], pts[2:]):
            la, lc = math.dist(a, b), math.dist(b, c)
            k = min(cut, la / 2, lc / 2)
            square = abs((a[0] - b[0]) * (c[0] - b[0]) + (a[1] - b[1]) * (c[1] - b[1])) < 1e-6 * la * lc
            if k > 0.01 and square:
                out += [tuple(b[i] + (a[i] - b[i]) * k / la for i in (0, 1)), tuple(b[i] + (c[i] - b[i]) * k / lc for i in (0, 1))]
            else:
                out.append(b)
        out.append(pts[-1])
        for a, b in zip(out, out[1:]):
            if math.dist(a, b) < 0.001:
                continue
            t = pcbnew.PCB_TRACK(self.board)
            t.SetStart(pt(*a))
            t.SetEnd(pt(*b))
            t.SetWidth(mm(width))
            t.SetLayer(layer)
            t.SetNet(net)
            self.board.Add(t)

    def via(self, start, x, y, size=0.7, drill=0.35):
        v = pcbnew.PCB_VIA(self.board)
        v.SetPosition(pt(x, y))
        v.SetWidth(mm(size))
        v.SetDrill(mm(drill))
        v.SetNet(self.pad[start[0], str(start[1])].GetNet())
        self.board.Add(v)


TOP_CU, BOT_CU = pcbnew.F_Cu, pcbnew.B_Cu
SIG, GND_W, PWR = 0.25, 0.5, 1.0

# The bus under a chip: distance inward from the connector pads. The pins of the near row are at D_U9.
V5, B1, B2, B3, B4 = 12.70, 13.90, 14.60, 15.30, 16.00
SER, OE, RCLK, SRCLK = 14, 13, 12, 11           # 74AHCT595 pins
DATA = {0: 4, 1: 5, 2: 6, 3: 7, 4: 9, 5: 10}    # channel: Pico 1 pin


def side(k, u, v):
    """Board position of a point of channel k: u along the pins from chip pin 1, v inward from the connector pads."""
    x, y, rot = PLACE[f"J{k + 1}"]
    return {90: (x + u, y + v), 0: (x - v, y + u), 270: (x - u, y - v)}[rot]


def draw_channel(d, k):
    """The rows of channel k: the same drawing six times."""
    u, rn, lo = f"U{k + 1}", f"RN{k + 1}", 8 * k
    for b in range(8):
        r, x = f"R{lo + b + 1}", b * P
        if b:       # chip pins 1 to 7 pass between the pins of the near row
            s = x - P
            d.track((u, b), TOP_CU, SIG, side(k, s, D_U1), side(k, s + P / 2, D_U1 - P / 2), side(k, s + P / 2, D_RN + 1.64),
                    side(k, x, D_RN + 0.37), side(k, x, D_R1))
        else:       # QA is pin 15, in the near row: it crosses row 1 on the bottom
            d.track((u, 15), BOT_CU, SIG, side(k, P, D_U9), side(k, P, D_RN + P), side(k, 0, D_RN))
            d.track((rn, 2), TOP_CU, SIG, side(k, 0, D_RN), side(k, 0, D_R1))
        d.track((r, 2), TOP_CU, SIG, side(k, x, D_R2), side(k, x, 0))
    for pin in (16, 10):
        d.track((u, pin), BOT_CU, PWR, (u, pin), side(k, (16 - pin) * P, V5))


def tap(d, k, pin, v, x=None):
    """Bus line at depth v to a near-row pin of chip k: a via on the line and a short track on top."""
    along = (16 - pin) * P
    ref = f"U{k + 1}"
    d.via((ref, pin), *side(k, along, v))
    d.track((ref, pin), TOP_CU, SIG, side(k, along, v), (ref, pin))


def draw_bus(d):
    """Clock, latch, output enable and data. Numbers in brackets are pins of Pico 1."""
    # Pico 1 to the series resistors, top copper: one line every 0.6 mm between the Pico and J9
    lane = {14: 109.2, 12: 109.8, 11: 110.4, 10: 111.0, 9: 111.6, 7: 112.2, 6: 112.8, 5: 113.4, 4: 114.0}
    def down(pin):
        x, y = d.at("A1", pin)
        return [(x, y), (x, lane[pin])]
    # where each line crosses to the chips: one every 0.7 mm, top copper
    y_oe, y_rclk, y_srclk = 97.2, 97.9, 98.6
    y_d = {5: 99.3, 4: 100.0, 3: 100.7, 2: 101.4, 1: 102.1, 0: 102.8}
    right = PLACE["J3"][0]                      # U3 and U4 share this column
    x1, x2, x3, x4 = right - B1, right - B2, right - B3, right - B4

    def climb(pad, y):                          # 45 degrees up and to the right until height y
        x0, y0 = d.at(*pad)
        return [(x0, y0), (x0 + y0 - y, y)]
    d.track(("A1", 14), TOP_CU, SIG, *down(14), (90.0, lane[14]), (92.0, 107.2), ("R51", 1), cut=0.8)
    d.track(("A1", 12), TOP_CU, SIG, *down(12), ("R50", 1), cut=0.8)
    d.track(("A1", 11), TOP_CU, SIG, *down(11), (90.6, lane[11]), (92.6, 112.4), ("R49", 1), cut=0.8)
    d.track(("R51", 1), TOP_CU, SIG, *climb(("R51", 1), y_oe), (x2, y_oe))
    d.track(("R50", 2), TOP_CU, SIG, *climb(("R50", 2), y_rclk), (x3, y_rclk))
    d.track(("R49", 2), TOP_CU, SIG, *climb(("R49", 2), y_srclk), (x1, y_srclk))
    # data: under the resistors, then up beside the clock
    gap = right - D_U1 - 1.25                   # first free line left of U3 and U4
    x_d = {3: gap, 5: gap - 0.7, 2: gap - 1.4, 1: gap - 2.1, 0: gap - 2.8, 4: x1}
    for i, k in enumerate((5, 4, 3, 2, 1, 0)):
        pin, y = DATA[k], lane[DATA[k]] + 2.6
        d.track(("A1", pin), TOP_CU, SIG, *down(pin), (90.45 - 0.15 * i, lane[pin]), (93.05 - 0.15 * i, y),
                (210.5 + 0.9 * i - y, y), (210.5 + 0.9 * i - y_d[k], y_d[k]), (x_d[k], y_d[k]), cut=0.8)
        d.via(("A1", pin), x_d[k], y_d[k])
    for pad, y, xs in ((("R51", 1), y_oe, (x2, x4)), (("R50", 2), y_rclk, (x3,)), (("R49", 2), y_srclk, (x1, x4))):
        for x in xs:
            d.via(pad, x, y)

    # up: through U3, across to U2, on to U1
    top = PLACE["J1"][1]
    u2 = PLACE["J2"][0]
    ch = 71.56                                  # first line of the channel between U2 and C3, one every 0.48 mm
    for pad, x, y, col, y_ch, v, pin in ((("R49", 2), x1, y_srclk, 5.5, ch + 1.44, B1, SRCLK),
                                        (("R50", 2), x3, y_rclk, 4.5, ch + 0.96, B2, RCLK),
                                        (("R51", 1), x4, y_oe, 3.5, ch + 0.48, B3, OE)):
        up = u2 + col * P
        d.track(pad, BOT_CU, SIG, (x, y), (x, y_ch), (up, y_ch), (up, top + v), side(0, (16 - pin) * P, top + v - top), cut=0.6)
        tap(d, 2, pin, {SRCLK: B1, RCLK: B3, OE: B4}[pin])
        tap(d, 1, pin, v)
        tap(d, 0, pin, v)
    d.track(("A1", DATA[1]), BOT_CU, SIG, (x_d[1], y_d[1]), (x_d[1], ch), (u2 + 2.5 * P, ch), (u2 + 2.5 * P, top + B4),
            side(1, 2 * P, B4), cut=0.6)
    tap(d, 1, SER, B4)
    d.track(("A1", DATA[0]), BOT_CU, SIG, (x_d[0], y_d[0]), (x_d[0], top + B4), side(0, 2 * P, B4), cut=0.6)
    tap(d, 0, SER, B4)

    # down: through U4, across to U5, on to U6
    bot, u5 = PLACE["J5"][1], PLACE["J5"][0]
    for pad, x, y, col, y_turn, v, pin in ((("R51", 1), x2, y_oe, 2.5, 127.5, B1, OE), (("R50", 2), x3, y_rclk, 3.5, 127.8, B2, RCLK),
                                          (("R49", 2), x4, y_srclk, 4.5, 128.1, B3, SRCLK)):
        dn = u5 - col * P
        d.track(pad, BOT_CU, SIG, (x, y), (x, y_turn), (dn, y_turn + dn - x), (dn, bot - v), side(5, (16 - pin) * P, v), cut=0.6)
        tap(d, 3, pin, {OE: B2, RCLK: B3, SRCLK: B4}[pin])
        tap(d, 4, pin, v)
        tap(d, 5, pin, v)
    dn = u5 - 1.5 * P
    end = side(4, 2 * P, B4)
    d.track(("A1", DATA[4]), BOT_CU, SIG, (x1, y_d[4]), (x1, 127.2), (dn, 127.2 + dn - x1), (dn, end[1] - P / 2), end)
    tap(d, 4, SER, B4)
    dn = u5 - 5.5 * P
    d.track(("A1", DATA[5]), BOT_CU, SIG, (x_d[5], y_d[5]), (x_d[5], 129.5), (dn, 129.5 + dn - x_d[5]), (dn, bot - B4),
            side(5, 2 * P, B4), cut=0.6)
    tap(d, 5, SER, B4)

    # data of U3 and U4: in between two pins of the far row
    for k in (2, 3):
        gx, gy = side(k, 2.5 * P, D_U1)
        vx, vy = side(k, 2 * P, B4 + 0.745)
        d.track(("A1", DATA[k]), BOT_CU, SIG, (x_d[k], y_d[k]), (x_d[k], gy), (vx - P / 2, gy), (vx, vy), cut=0.6)
        tap(d, k, SER, B4 + 0.745)


def draw_power(d):
    d.track(("J7", 1), TOP_CU, 2.0, ("J7", 1), (d.at("F1", 1)[0], d.at("J7", 1)[1]))
    x1, x2, y1, y2 = 57.5, 67.42, 53.4, 56.8    # the holder has two legs on each side
    d.track(("F1", 1), TOP_CU, 2.0, (x1, y1), (x1, y2))
    d.track(("F1", 2), TOP_CU, 2.0, (x2, y1), (x2, y2))
    cx, cy = d.at("C7", 1)
    d.track(("F1", 2), TOP_CU, 2.0, (x2, y2), (cx, y2))
    c1 = d.at("C1", 1)
    d.track(("C7", 1), TOP_CU, 1.5, (cx, y2), (cx + c1[1] - y2, c1[1]), c1)
    d1, d2 = d.at("D1", 2), d.at("D2", 2)
    d.track(("F1", 2), TOP_CU, 1.5, (x2, y2), (x2 - (d2[1] - y2), d2[1]), d2, d1)
    # +5 V under the chips: U1, U2, round the corner to C3, U3, U4, round the corner to C5, U5, U6
    a, b = side(0, 0, V5), side(1, 6 * P, V5)
    c3, c4, c5 = d.at("C3", 1), d.at("C4", 1), d.at("C5", 1)
    d.track(("C1", 1), BOT_CU, PWR, c1, (c1[0] + a[1] - c1[1], a[1]), (142.7, a[1]), (142.7, 73.9), (c3[0] + 0.7, 73.9), c3, cut=1.0)
    col = side(2, 0, V5)[0]
    d.track(("C3", 1), BOT_CU, PWR, c3, (col, c3[1] + 0.32), (col, 127.0), (col + 1.0, 128.0), (142.5, 128.0), (142.5, c5[1] - 1.7), c5, cut=1.0)
    y = side(4, 0, V5)[1]
    d.track(("C5", 1), BOT_CU, PWR, c5, (c5[0] - 0.32, y), side(5, 6 * P, V5))
    # the diodes to the Picos
    x = d.at("J10", 10)[0]
    d.track(("D1", 1), TOP_CU, PWR, (x, d.at("D1", 1)[1]), ("J10", 10))
    y2, y12 = d.at("D2", 1)[1], d.at("J12", 19)[1]
    d.track(("D2", 1), TOP_CU, PWR, ("D2", 1), (39.6, y2), (37.4, y2 + 2.2), (37.4, y12 - (x - 37.4)), ("J12", 19))
    # 3.3 V of Pico 1 to the display module, the pull-ups and J10
    px, py = d.at("A1", 36)
    c8 = d.at("C8", 1)
    d.track(("A1", 36), TOP_CU, GND_W, (px, py), (px, 86.4), (66.4, 86.4), (73.4, 79.4), (c8[0] - 1.1, 79.4), c8, ("J8", 9), cut=1.0)
    r52, r51 = d.at("R52", 1), d.at("R51", 2)
    j = d.at("J8", 9)
    d.track(("J8", 9), BOT_CU, GND_W, j, (j[0], r52[1] - (r52[0] - j[0])), r52, (r52[0], r51[1] - (r52[0] - r51[0])), r51)


def draw_pico(d):
    """Breakout holes, the link between the Picos, and the display module."""
    for ref, (a, first, count) in BREAKOUT.items():
        for i in range(count):
            net = d.pad[a, str(first + i)].GetNetname()
            if net != "GND":
                w = PWR if "VSYS" in net else GND_W if net == "+3V3" else SIG
                d.track((a, first + i), BOT_CU, w, (a, first + i), (ref, i + 1))
    # serial link, crossed: one on each layer, between the pins of J12 and Pico 2
    (xa, ya), (xb, yb) = d.at("A1", 1), d.at("A2", 1)
    d.track(("A1", 1), BOT_CU, SIG, (xa, ya), (xa + P / 2, ya + P / 2), (xa + P / 2, yb - P / 2), (xa + P, yb))
    d.track(("A1", 2), TOP_CU, SIG, (xa + P, ya), (xa + 1.5 * P, ya + P / 2), (xa + 1.5 * P, yb - P / 2 - 1.5 * P), (xb, yb - P / 2), (xb, yb))
    # display module: six lines side by side on top, the seventh round the back on the bottom
    for i, (pin, j) in enumerate(((27, 7), (26, 6), (25, 5), (24, 4), (22, 3), (21, 2))):
        (x, y), (jx, jy) = d.at("A1", pin), d.at("J8", j)
        lane = 81.0 + 0.6 * i
        d.track(("A1", pin), TOP_CU, SIG, (x, y), (x, lane), (jx - (lane - jy), lane), (jx, jy), cut=2.0)
    (x, y), (jx, jy) = d.at("A1", 29), d.at("J8", 1)
    back = 76.6
    d.track(("A1", 29), BOT_CU, SIG, (x, y), (x + y - back, back), (jx - (jy - back), back), (jx, jy))
    # I2C pull-ups
    x52, y52 = d.at("R52", 2)
    d.track(("R52", 2), TOP_CU, SIG, (x52, y52), (x52, 84.0))
    x53, y53 = d.at("R53", 2)
    jx, jy = d.at("J8", 3)
    d.track(("R53", 2), BOT_CU, SIG, (x53, y53), (x53 + 1.8, y53 - 1.8), (x53 + 1.8, jy + jx - x53 - 1.8), (jx, jy))


def stitch(d, step=7.62, size=0.8, drill=0.4, clear=0.3):
    """Ground vias on a grid, wherever one clears every pad, track, hole, keepout, printed word and the board edge."""
    r = size / 2 + clear
    pads = [(pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y), pcbnew.ToMM(max(p.GetSizeX(), p.GetSizeY())) / 2 * (1 if p.GetShape(TOP_CU) == pcbnew.PAD_SHAPE_CIRCLE else 1.25))
            for p in d.board.GetPads()]
    lines = []
    for t in d.board.GetTracks():
        a, b = t.GetStart(), t.GetEnd()
        w = t.GetWidth(TOP_CU) if t.GetClass() == "PCB_VIA" else t.GetWidth()
        lines.append((pcbnew.ToMM(a.x), pcbnew.ToMM(a.y), pcbnew.ToMM(b.x), pcbnew.ToMM(b.y), pcbnew.ToMM(w) / 2))
    keep = [z.GetBoundingBox() for fp in d.board.GetFootprints() for z in fp.Zones() if z.GetDoNotAllowVias()]
    words = [t.GetBoundingBox() for t in d.board.GetDrawings() if t.GetClass() == "PCB_TEXT"]

    def clear_of_text(x, y):
        return not any(b.GetInflated(mm(size / 2)).Contains(pt(x, y)) for b in words)

    def free(x, y):
        if any(math.dist((x, y), (px, py)) < r + pr for px, py, pr in pads):
            return False
        for x0, y0, x1, y1, w in lines:
            dx, dy = x1 - x0, y1 - y0
            n = dx * dx + dy * dy
            f = max(0, min(1, ((x - x0) * dx + (y - y0) * dy) / n)) if n else 0
            if math.dist((x, y), (x0 + f * dx, y0 + f * dy)) < r + w:
                return False
        return not any(b.GetInflated(mm(r)).Contains(pt(x, y)) for b in keep)
    n = 0
    ux, uy = PLACE["U5"][0], PLACE["U5"][1]     # ground between the bus lines above U5, which nothing else reaches
    for x, y in ((ux - 1.7, uy - 4.2), (ux - 2.54, uy + 2.9), (ux - 7.62, uy + 1.9), (ux - 10.16, uy + 1.7)):
        if not free(x, y):
            sys.exit(f"ROUTING FAILED: no room for the ground via at {x:.2f}, {y:.2f}")
        d.via(("J1", 9), x, y, size, drill)
        n += 1
    for i in range(int((RIGHT - LEFT) / step) + 1):
        for j in range(int((BOTTOM - TOP) / step) + 1):
            cx, cy = LEFT + 1.27 + i * step, TOP + 1.27 + j * step
            for ox, oy in ((0, 0), (1.27, 0), (0, 1.27), (-1.27, 0), (0, -1.27), (1.27, 1.27), (-1.27, -1.27), (2.54, 0), (0, 2.54), (-2.54, 0), (0, -2.54)):
                x, y = cx + ox, cy + oy
                if LEFT + 1 < x < RIGHT - 1 and TOP + 1 < y < BOTTOM - 1 and free(x, y) and clear_of_text(x, y):
                    d.via(("J1", 9), x, y, size, drill)
                    n += 1
                    break
    return n


def draw(board):
    d = Draw(board)
    for k in range(6):
        draw_channel(d, k)
    draw_bus(d)
    draw_power(d)
    draw_pico(d)
    return stitch(d)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: gen_pcb.py NETLIST.net OUTPUT.kicad_pcb")
    pcbnew.KIID.SeedGenerator(20261231)         # same input, same file
    board = build(sys.argv[1])
    silk(board)
    rules(board, 0.2)
    stitches = draw(board)
    ground_zones(board)
    board.BuildConnectivity()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()
    open_nets = board.GetConnectivity().GetUnconnectedCount(True)
    pcbnew.SaveBoard(sys.argv[2], board)
    tracks = list(board.GetTracks())
    vias = sum(t.GetClass() == "PCB_VIA" for t in tracks)
    print(f"wrote {sys.argv[2]}: {RIGHT - LEFT:.1f} x {BOTTOM - TOP:.1f} mm, {len(PLACE)} parts, {len(tracks) - vias} track segments, "
          f"{vias} vias ({stitches} of them ground)")
    if open_nets:
        sys.exit(f"ROUTING FAILED: {open_nets} connections are still open. Run the DRC on the file to see which.")
