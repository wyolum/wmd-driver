#!/usr/bin/env python3
"""Generate the WMD row driver schematic (KiCad 10) from KiCad's stock symbols.

Usage: python3 gen_schematic.py OUTPUT.kicad_sch
Overwrites OUTPUT, so hand edits made in KiCad are lost.

Coordinates are in grid units of 2.54 mm (halves allowed), y down, before the sheet offset.
Ranges are zero based and half open.
"""
import os
import re
import sys
import uuid

SYMDIR = next((p for p in (os.environ.get("KICAD10_SYMBOL_DIR", ""),
                           "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols",
                           "/usr/share/kicad/symbols") if p and os.path.isdir(p)), None)
if SYMDIR is None:
    sys.exit("KiCad's symbol folder was not found. Set KICAD10_SYMBOL_DIR to it.")
G = 2.54
OX, OY = 14, 4
PROJECT = "2026-12-27_wmd_driver"
NS = uuid.uuid5(uuid.NAMESPACE_DNS, PROJECT)
ROOT = str(uuid.uuid5(NS, "root"))
_n = 0


def uid():
    global _n
    _n += 1
    return str(uuid.uuid5(NS, str(_n)))


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


# ---- s-expressions: atoms stay as raw text, quotes included -------------------------------
def parse(text):
    stack = [[]]
    for m in re.finditer(r'"(?:\\.|[^"\\])*"|\(|\)|[^\s()]+', text):
        t = m.group()
        if t == "(":
            stack.append([])
        elif t == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(t)
    return stack[0][0]


def dump(x):
    return x if isinstance(x, str) else "(" + " ".join(dump(i) for i in x) + ")"


def head(x):
    return x[0] if isinstance(x, list) else None


_libs = {}


def lib_symbol(lib, name):
    """Return the symbol as the schematic caches it: parent merged in, name 'lib:name'."""
    if lib not in _libs:
        with open(f"{SYMDIR}/{lib}.kicad_sym") as f:
            _libs[lib] = {s[1].strip('"'): s for s in parse(f.read()) if head(s) == "symbol"}
    if name not in _libs[lib]:
        sys.exit(f"symbol {lib}:{name} not found in {SYMDIR}")
    s = _libs[lib][name]
    ext = [x for x in s if head(x) == "extends"]
    if ext:
        pname = ext[0][1].strip('"')
        parent = _libs[lib][pname]
        own = {x[1]: x for x in s if head(x) == "property"}
        body = []
        for x in parent[2:]:
            if head(x) == "property":
                body.append(own.pop(x[1], x))
            elif head(x) == "symbol":
                body.append([x[0], x[1].replace(f'"{pname}_', f'"{name}_'), *x[2:]])
            else:
                body.append(x)
        at = next(i for i, x in enumerate(body) if head(x) == "symbol")
        body[at:at] = own.values()
    else:
        body = s[2:]
    return ["symbol", q(f"{lib}:{name}"), *body]


def lib_pins(sym):
    """{number: (x, y)} in mm, library axes (y up)."""
    out = {}
    for unit in sym:
        if head(unit) == "symbol":
            for p in unit:
                if head(p) == "pin":
                    d = {x[0]: x for x in p if isinstance(x, list)}
                    out[d["number"][1].strip('"')] = (float(d["at"][1]), float(d["at"][2]))
    return out


# ---- drawing state ------------------------------------------------------------------------
used, items, segs, buses, pins = {}, [], [], [], {}
npwr = {"#PWR": 0, "#FLG": 0}


def mm(v):
    return f"{v * G:.4f}".rstrip("0").rstrip(".")


def XY(x, y):
    return f"{mm(x + OX)} {mm(y + OY)}"


def eff(size=1.27, just="", bold=False):
    return f"(effects (font (size {size} {size}){' (bold yes)' if bold else ''}){f' (justify {just})' if just else ''})"


def place(lib, name, ref, value, x, y, rot=0, mirror=False, fp="", ds=None, desc=None, rpos=None, vpos=None,
          alts=None, tsize=1.27):
    """rpos / vpos: (dx, dy, justify), sheet-relative to the symbol; None hides the text."""
    key = f"{lib}:{name}"
    sym = used.setdefault(key, lib_symbol(lib, name))
    props = {p[1].strip('"'): p[2].strip('"') for p in sym if head(p) == "property"}
    pl = lib_pins(sym)
    for num, (px, py) in pl.items():
        ex, ey = {0: (px, -py), 90: (-py, -px), 180: (-px, py), 270: (py, px)}[rot]
        if mirror:
            ex = -ex
        pins.setdefault(ref, {})[num] = (round(x + ex / G, 3), round(y + ey / G, 3))
    # KiCad turns field text with the symbol, and flips its justification when mirrored or turned past 90
    fang = 90 if rot in (90, 270) else 0
    flip = mirror or rot in (90, 180)

    def field(nm, val, pos, hide=False, size=1.27):
        dx, dy, j = pos or (0, 0, "")
        if flip and j in ("left", "right"):
            j = {"left": "right", "right": "left"}[j]
        return (f"(property {q(nm)} {q(val)} (at {XY(x + dx, y + dy)} {fang})"
                f"{' (hide yes)' if hide or pos is None else ''} {eff(size, j)})")

    o = [f"(symbol (lib_id {q(key)}) (at {XY(x, y)} {rot}){' (mirror y)' if mirror else ''} (unit 1)"
         f" (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid {q(uid())})",
         field("Reference", ref, rpos, size=tsize), field("Value", value, vpos, size=tsize),
         field("Footprint", fp, None), field("Datasheet", props.get("Datasheet", "") if ds is None else ds, None),
         field("Description", props.get("Description", "") if desc is None else desc, None)]
    for num in pl:
        a = f" (alternate {q(alts[num])})" if alts and num in alts else ""
        o.append(f"(pin {q(num)} (uuid {q(uid())}){a})")
    o.append(f"(instances (project {q(PROJECT)} (path {q('/' + ROOT)} (reference {q(ref)}) (unit 1)))))")
    items.append("\n    ".join(o))


def power(name, x, y, rot=0, vpos=None):
    kind = "#FLG" if name == "PWR_FLAG" else "#PWR"
    npwr[kind] += 1
    if vpos is None:
        vpos = {("GND", 0): (0, 1.5, ""), ("PWR_FLAG", 180): (0, 1.6, "")}.get((name, rot), (0, -1.4, ""))
    place("power", name, f"{kind}{npwr[kind]:02d}", name, x, y, rot, vpos=vpos, tsize=1.0)


def P(ref, num):
    return pins[ref][str(num)]


# Wire colors, one per group of nets, so a net can be followed by eye. None is KiCad's own green.
V5C, V3C, CLKC, LATC, OEC, SERC = (200, 0, 0), (215, 125, 0), (120, 50, 200), (205, 0, 130), (0, 135, 150), (135, 80, 30)
_ink = None


def ink(color=None):
    """Color of the wires drawn from here on."""
    global _ink
    _ink = color


def wire(*pts):
    for a, b in zip(pts, pts[1:]):
        if a[0] != b[0] and a[1] != b[1]:
            sys.exit(f"diagonal wire {a} -> {b}")
        if a != b:
            segs.append((a, b, _ink))


def bus(*pts):
    buses.extend(zip(pts, pts[1:]))


def entry(x, y, dx, dy):
    items.append(f"(bus_entry (at {XY(x, y)}) (size {mm(dx)} {mm(dy)}) (stroke (width 0) (type default)) (uuid {q(uid())}))")


def label(net, x, y, rot=0, just="left bottom", size=1.27):
    items.append(f"(label {q(net)} (at {XY(x, y)} {rot}) {eff(size, just)} (uuid {q(uid())}))")


def nc(ref, num):
    items.append(f"(no_connect (at {XY(*P(ref, num))}) (uuid {q(uid())}))")


def text(s, x, y, size=1.27, bold=False):
    items.append(f"(text {q(s)} (exclude_from_sim no) (at {XY(x, y)} 0) {eff(size, 'left top', bold)} (uuid {q(uid())}))")


def block(title, x0, y0, x1, y1, tint):
    """A titled box behind one part of the circuit."""
    r, g, b = tint
    items.append(f"(rectangle (start {XY(x0, y0)}) (end {XY(x1, y1)}) (stroke (width 0.2) (type solid) (color {r - 90} {g - 90} {b - 90} 1))"
                 f" (fill (type color) (color {r} {g} {b} 1)) (uuid {q(uid())}))")
    text(title, x0 + 0.5, y0 + 0.4, 1.8, True)


# ---- parts --------------------------------------------------------------------------------
FP_R = "Resistor_THT:R_Axial_DIN0204_L3.6mm_D1.6mm_P7.62mm_Horizontal"
FP_RV = "Resistor_THT:R_Axial_DIN0204_L3.6mm_D1.6mm_P2.54mm_Vertical"
FP_C = "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm"
PICO_DS = "https://datasheets.raspberrypi.com/picow/pico-2-w-datasheet.pdf"
TI = "https://www.ti.com/lit/ds/symlink/sn74ahct595.pdf"


def hres(ref, val, x, y, fp=FP_RV):
    """Horizontal resistor, pin 1 left; value inside the body, reference on the wire to its left."""
    place("Device", "R", ref, val, x, y, 90, fp=fp, rpos=(-1.2, -0.3, "right"), vpos=(0, 0, ""), tsize=1.0)


def pico(ref, title, cx, cy):
    place("MCU_Module", "RaspberryPi_Pico_W", ref, "Pico 2 W", cx, cy, mirror=True,
          fp="Module:RaspberryPi_Pico_Common_THT", ds=PICO_DS,
          desc="Raspberry Pi Pico 2 W (RP2350, CYW43439). Same 40-pin header as the Pico W.",
          alts={"3": "GND_IN", "33": "GND"}, rpos=(-7.4, -14, "left"), vpos=(-6, -14, "left"), tsize=1.0)
    for i, line in enumerate(title):
        text(line, cx - 2, cy - 4.5 + 1.2 * i + (0.3 if i else 0), 1.27 if i else 1.8, i == 0)
    gx, gy = P(ref, 3)
    ax, ay = P(ref, 33)
    wire((ax, ay), (ax, gy), (gx, gy))
    power("GND", gx, gy)


def vsys(ref, d):
    x, y = P(ref, 39)
    place("Device", "D_Schottky", d, "SS14", x + 6.5, y - 2, fp="Diode_SMD:D_SMA", rpos=(0, -1.1, ""), vpos=(0, 1.2, ""),
          tsize=1.0)
    ink(V5C)
    wire((x, y), (x, y - 2), P(d, 1))
    power("PWR_FLAG", x + 3.5, y - 2, vpos=(0, -1.5, ""))
    label("VSYS_" + ref[1], x + 0.3, y - 2)
    wire(P(d, 2), (x + 9, y - 2))
    ink()
    power("+5V", x + 9, y - 2)


GREY, BLUE, GREEN, ROSE = (236, 236, 232), (226, 236, 248), (230, 243, 230), (250, 232, 228)
block("PICO 2: Bluetooth sound", -8.5, 2.5, 40, 42, GREY)
block("PICO 1: drives the 48 rows, reads the knob and buttons", -8.5, 44.5, 40, 91.5, BLUE)

# Picos: Pico 2 above Pico 1, both mirrored so GP0 to GP15 face right
pico("A2", ["PICO 2"], 18, 24)
pico("A1", ["PICO 1"], 18, 66)
vsys("A2", "D2")
vsys("A1", "D1")
x, y = P("A1", 36)
power("+3V3", x, y)

# Breakouts: every Pico pin that has no job on this board goes to a hole, in the Pico's own pin order.
# Pico 1: J9 = pins 15 to 20, J10 = pins 30 to 40. Pico 2: J11 = pins 1 to 20, J12 = pins 21 to 40.
def breakout(ref, a, first, count, x, y, side, what):
    """Header whose pin i + 1 is Pico pin first + i. side: +1 right of the Pico, -1 left of it."""
    j = "right" if side > 0 else "left"
    place("Connector_Generic", f"Conn_01x{count:02d}", ref, what, x, y, mirror=side < 0,
          fp=f"Connector_PinHeader_2.54mm:PinHeader_1x{count:02d}_P2.54mm_Vertical",
          desc=f"Breakout holes for {what}; pin 1 is Pico pin {first}", rpos=(0.5 * side, count // 2 + 1.2, j), vpos=(0.5 * side, count // 2 + 2.1, j), tsize=1.0)
    for i in range(count):
        if first + i in (3, 8, 13, 18, 23, 28, 33, 38):
            power("GND", *P(ref, i + 1), 270 if side > 0 else 90, vpos=(-1.2 * side, 0, "right" if side > 0 else "left"))


def jog(a, n, ref, i, x):
    """Pico pin to header pin with one vertical step at x."""
    p, h = P(a, n), P(ref, i)
    wire(p, (x, p[1]), (x, h[1]), h)


def stub(a, n, net, dx, dy):
    x, y = P(a, n)
    ink(V5C if net.startswith("VBUS") else V3C if net.startswith("3V3_2") else None)
    wire((x, y), (x + dx, y + dy))
    ink()
    label(net, x + dx, y + dy, 270 if dy else 180, "right bottom")


def tag(ref, i, net):
    x, y = P(ref, i)
    ink(V5C if net.startswith(("VSYS", "VBUS")) else V3C if net.startswith("3V3_2") else None)
    wire((x, y), (x + 5.5, y))
    ink()
    label(net, x + 5.5, y, 180, "right bottom")


breakout("J11", "A2", 1, 20, 37, 26, 1, "Pico 2 pins 1 to 20")
for n, x in ((1, 28), (2, 28.5), (9, 32), (10, 31.5), (11, 31), (12, 30.5), (14, 30), (15, 29.5), (16, 29), (17, 28.5), (19, 28), (20, 27.5)):
    jog("A2", n, "J11", n, x)
for n in (4, 5, 6, 7):
    wire(P("A2", n), P("J11", n))
breakout("J12", "A2", 21, 20, -5, 28, -1, "Pico 2 pins 21 to 40")
for n, x in ((21, 8), (22, 8), (24, 6), (25, 6.5), (26, 7), (27, 7.5), (29, 8), (31, 8), (32, 8), (34, 8), (35, 8.5)):
    jog("A2", n, "J12", n - 20, x)
breakout("J9", "A1", 15, 6, 37, 73, 1, "Pico 1 pins 15 to 20")
for n, x in ((15, 30), (16, 30), (17, 30), (19, 31), (20, 30)):
    jog("A1", n, "J9", n - 14, x)
breakout("J10", "A1", 30, 11, -5, 82, -1, "Pico 1 pins 30 to 40")
for n, x in ((31, 7), (32, 7.5), (34, 8), (35, 8.5)):
    jog("A1", n, "J10", n - 29, x)
for a, ref, first in (("A2", "J12", 21), ("A1", "J10", 30)):         # pins on the far side of the symbol join by name
    k = a[1]
    stub(a, 30, "RUN_" + k, 4, 0)
    stub(a, 37, "3V3_EN_" + k, 4, 0)
    stub(a, 40, "VBUS_" + k, 0, -4)
    for n, net in ((30, "RUN_"), (37, "3V3_EN_"), (39, "VSYS_"), (40, "VBUS_")):
        tag(ref, n - first + 1, net + k)
for ref, i in (("J12", 15), ("J10", 6)):          # ADC_VREF is driven on the Pico, which the symbol does not say
    x, y = P(ref, i)
    power("PWR_FLAG", x + 7.5, y, 180, vpos=(0.6, 0.6, "left"))
stub("A2", 36, "3V3_2", 0, -4)
tag("J12", 16, "3V3_2")
x, y = P("J10", 7)
ink(V3C)
wire((x, y), (x + 3, y))
ink()
power("+3V3", x + 3, y, 270, vpos=(1.2, 0, "left"))

# UART, crossed: GP0 is TX and GP1 is RX on both
(ax, a0), (_, a1), (_, b0), (_, b1) = P("A1", 1), P("A1", 2), P("J11", 1), P("J11", 2)
ink(SERC)
wire((ax, a0), (32, a0), (32, 55), (38, 55), (38, 14), (32.5, 14), (32.5, b1))
wire((ax, a1), (33.5, a1), (33.5, 56), (39, 56), (39, 13), (32, 13), (32, b0))
ink()
label("UART_1TO2", 38, 54.5, 90, "left bottom")
label("UART_2TO1", 39, 54.5, 90, "left bottom")

# OLED_Encoder module, a legacy part: same header pins 1 to 9 as the legacy board.
# GP16 to GP21 run straight across to pins 2 to 7; GP22 goes round to pin 1.
YP = P("A1", 21)[1]
place("Connector_Generic", "Conn_01x09", "J8", "OLED_Encoder", -5, YP + 3, mirror=True,
      fp="Connector_PinSocket_2.54mm:PinSocket_1x09_P2.54mm_Vertical", ds="https://manuals.plus/ae/1005010706499745",
      desc="SH1106 128x64 OLED at 0x3C with knob and two buttons. Same module and pin order as the legacy board.",
      rpos=(0, -6.2, ""), vpos=(0, -5.3, ""))
for num, gp, net in ((2, 21, "I2C0_SDA"), (3, 22, "I2C0_SCL"), (4, 24, "ENC_SW"), (5, 25, "ENC_A"), (6, 26, "ENC_B"),
                     (7, 27, "BTN_BAK")):
    wire(P("A1", gp), P("J8", num))
    label(net, -2.6, P("J8", num)[1])
x, y = P("A1", 29)
wire((x, y), (2, y), (2, YP - 1), P("J8", 1))
label("BTN_CNF", -2.6, YP - 1)
for ref, rx, ry in (("R52", 4.5, YP), ("R53", 7, YP + 1)):
    place("Device", "R", ref, "4.7k", rx, YP - 3.5, fp=FP_R, rpos=(0.7, -0.4, "left"), vpos=(0.7, 0.5, "left"), tsize=1.0)
    wire((rx, ry), P(ref, 2))
    power("+3V3", *P(ref, 1))
x, y = P("J8", 9)
place("Device", "C", "C8", "100 nF", 1, y + 2.5, fp=FP_C, rpos=(1.2, -0.4, "left"), vpos=(1.2, 0.6, "left"), tsize=1.0)
ink(V3C)
wire((x, y), (4, y))
wire((1, y), P("C8", 1))
ink()
power("+3V3", 4, y, 270, vpos=(1.2, 0, "left"))
wire(P("J8", 8), (-1.5, y - 1), (-1.5, y + 5), (1, y + 5), P("C8", 2))
power("GND", -1.5, y + 5)

# Data bus. GP2 to GP7 enter at x = 35; the bus rises to column 1 and goes over the top to column 2.
B1, C1, L1, O1 = 40.5, 42, 44, 46             # trunk x, column 1: bus, shift clock, latch, output enable
O2, L2, C2, B2 = 91, 93, 95, 97.5          # column 2, mirrored order so the top runs do not cross
TB, TC, TL, TO = 5, 6.5, 8, 9.5             # y of the four runs over the top
ROWY, COLX = [21.5, 43.5, 65.5], [57, 108]

dpins = [4, 5, 6, 7, 9, 10]
for i, n in enumerate(dpins):
    x, y = P("A1", n)
    wire((x, y), (34, y))
    label(f"D{i}", 28, y)
    entry(34, y, 1, -1)
ytop, ybot = P("A1", 4)[1] - 1, P("A1", 10)[1] - 1
bus((35, ybot), (35, ytop))
bus((35, ytop), (B1, ytop))
bus((B1, ytop), (B1, ROWY[0] - 3))
bus((B1, ytop), (B1, ROWY[2] - 3))
bus((B1, ROWY[0] - 3), (B1, TB))
bus((B1, TB), (B2, TB))
bus((B2, TB), (B2, ROWY[2] - 5))
label("D[0..5]", 65, TB, size=1.27)

# Shift clock and latch through 33 ohm at the Pico; output enable direct with its pull-up
for ref, n, net, tx, ty, tx2 in (("R49", 11, "SRCLK", C1, TC, C2), ("R50", 12, "RCLK", L1, TL, L2)):
    x, y = P("A1", n)
    ink(CLKC if n == 11 else LATC)
    hres(ref, "33", 32, y)
    wire((x, y), P(ref, 1))
    wire(P(ref, 2), (tx, y), (tx, ty), (tx2, ty), (tx2, ROWY[2] + (-2 if n == 11 else 1)))
    label(net, 35, y)
    label(net, 65, ty)
x, y = P("A1", 14)
ink(OEC)
wire((x, y), (O1, y), (O1, TO), (O2, TO), (O2, ROWY[2] + 2))
label("~{OE}", 35, y, size=1.0)
label("~{OE}", 65, TO)
hres("R51", "10k", 43, y + 3)
wire((40.5, y), (40.5, y + 3), P("R51", 1))
ink(V3C)
wire(P("R51", 2), (46, y + 3))
ink()
power("+3V3", 46, y + 3)

# Six channels
for k in range(6):
    col, row = divmod(k, 3)
    cx, cy = COLX[col], ROWY[row]
    block(f"ROWS {8 * k} to {8 * k + 7}", cx - 9.8, cy - 10.4, cx + 33.2, cy + 11, GREEN)
    u, j, c = f"U{k + 1}", f"J{k + 1}", f"C{k + 1}"
    place("74xx", "74AHCT595", u, "SN74AHCT595N", cx, cy, fp="Package_DIP:DIP-16_W7.62mm_Socket", ds=TI,
          rpos=(-3, -5.5, "left"), vpos=(-1, 6.6, "right"))
    tb, tc, tl, to = [(B1, C1, L1, O1), (B2, C2, L2, O2)][col]
    # serial data from the bus
    sx, sy = P(u, 14)
    entry(tb, sy + 1 if col == 0 else sy - 1, 1, -1 if col == 0 else 1)
    wire((tb + 1, sy), (sx, sy))
    label(f"D{k}", sx - 3, sy)
    for color, trunk, pin in ((CLKC, tc, 11), (LATC, tl, 12), (OEC, to, 13)):
        ink(color)
        wire((trunk, P(u, pin)[1]), P(u, pin))
    ink(V5C)
    x, y = P(u, 10)
    wire((x, y), (x - 0.5, y))
    power("+5V", x - 0.5, y, 90, vpos=(-1.2, 0, "right"))
    # supply and decoupling
    x, y = P(u, 16)
    wire((x, y), (x, y - 2))
    power("+5V", x, y - 2)
    place("Device", "C", c, "100 nF", x + 4, y - 1, 90, fp=FP_C, rpos=(-1, -1, "right"), vpos=(1, -1, "left"), tsize=1.0)
    wire((x, y - 1), P(c, 1))
    ink()
    wire(P(c, 2), (x + 6.5, y - 1))
    power("GND", x + 6.5, y - 1)
    power("GND", *P(u, 8))
    nc(u, 9)
    # rows
    lo = 8 * k
    place("Connector_Generic", "Conn_01x09", j, f"Rows [{lo}, {lo + 8})", cx + 29, cy,
          fp="Connector_PinHeader_2.54mm:PinHeader_1x09_P2.54mm_Horizontal", rpos=(0, -6.2, ""), vpos=(0, -5.3, ""),
          desc=f"Matches P{k % 2 + 1} on adapter board {k // 2} of 3: pins 1 to 8 rows, pin 9 ground")
    rn = f"RN{k + 1}"
    place("Device", "R_Network08", rn, "8 x 10k", cx + 10, cy + 7, 180, fp="Resistor_THT:R_Array_SIP9", ds="",
          desc="Bussed network, 8 x 10k, SIP-9, pin 1 common. Holds the rows low while ~{OE} is high.",
          rpos=(5.7, -0.6, "left"), vpos=(5.7, 0.5, "left"), tsize=1.0)
    power("GND", *P(rn, 1))
    for b, qn in enumerate((15, 1, 2, 3, 4, 5, 6, 7)):
        r = f"R{lo + b + 1}"
        y = P(u, qn)[1]
        hres(r, "330", cx + 18, y)
        wire(P(u, qn), P(r, 1))
        wire(P(r, 2), P(j, b + 1))
        label(f"ROW{lo + b}", cx + 21, y)
        # pull-down tap on the 595 side of the 330, dropping to the network below
        tx, ty = P(rn, b + 2)
        wire((tx, y), (tx, ty))
    x, y = P(j, 9)
    wire((x, y), (x - 2, y), (x - 2, y + 1))
    power("GND", x - 2, y + 1)
    text(f"rows {lo} to {lo + 7}", cx + 27.9, cy + 5.3, 1.0, True)
    text(f"old board {k // 2}, P{k % 2 + 1}", cx + 27.9, cy + 6.4, 1.0)

# Power input
PY = 83.5
PX = 47
block("POWER IN: one display supply only", PX - 5.7, 77.5, PX + 29.5, 91.5, ROSE)
place("Connector", "Screw_Terminal_01x02", "J7", "5 V in", PX, PY, mirror=True,
      fp="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal", rpos=(0, -2, ""), vpos=(0, 3, ""))
place("Device", "Fuse", "F1", "3 A mini blade", PX + 8, PY, 90, fp="Fuse:Fuseholder_Blade_Mini_Keystone_3568",
      rpos=(0, -1, ""), vpos=(0, 1.2, ""), tsize=1.27)
ink(V5C)
wire(P("J7", 1), P("F1", 1))
label("5V_IN", PX + 2.2, PY)
place("Device", "C_Polarized", "C7", "1000 uF 10 V", PX + 15, PY + 3.5, fp="Capacitor_THT:CP_Radial_D10.0mm_P5.00mm",
      rpos=(1.2, -0.4, "left"), vpos=(1.2, 0.8, "left"), tsize=1.27)
wire(P("F1", 2), (PX + 25, PY))
wire((PX + 15, PY), P("C7", 1))
ink()
power("PWR_FLAG", PX + 20, PY)
power("+5V", PX + 25, PY)
gy = PY + 5
wire(P("J7", 2), (PX + 3, PY + 1), (PX + 3, gy), (PX + 15, gy))
power("GND", PX + 7, gy)
power("PWR_FLAG", PX + 11.5, gy)

# Notes
block("NOTES", 78.5, 77.5, 141.2, 94.5, GREY)
NOTES = """\
1. +5V is the fused rail for U1 to U6. D1 and D2 feed VSYS, so USB on either Pico cannot reach +5V.
2. J1 to J6 carry no 5 V. The three supplies must share ground: 8-hole cable sockets leave pin 9 bare, so the supply wiring has to carry it.
3. J1 to J6 match P1 and P2 on the three old adapter boards: pins 1 to 8 are rows in order, pin 9 is ground.
4. OE is active low: while it is high the 595 outputs are off, and RN1 to RN6 hold the rows low.
5. QA is the last bit shifted in: send the highest row of each eight first.
6. Each WS2812 bit is 3 output phases of 8 shifts, with a 20 MHz shift clock: 400 ns high, 400 ns data, 500 ns low.
    The low phase is longer because a WS2812 needs at least 450 ns low after a 1. Simulated in sim/. The 595 limit is 95 MHz at 50 pF.
7. Rows count from 0. [8, 16) means 8 up to but not including 16: rows 8 to 15.
    U1 to U6, their resistors, networks and capacitors are numbered together: U(k+1) drives rows [8k, 8k+8).
8. J8 takes the legacy display module (SH1106 OLED at 0x3C, knob, two buttons), same pin order. It runs from the 3.3 V of Pico 1.
9. J9 to J12 are plain breakout holes. Every Pico pin not used on this board has one, in Pico pin order, with the grounds between.
10. The 3.3 V outputs of the two Picos are separate nets (+3V3 is Pico 1, 3V3_2 is Pico 2): do not join them."""
for i, line in enumerate(NOTES.split("\n")):
    text(line, 79.2, 79.7 + 1.02 * i, 1.4)
text("Wire colors: red 5 V, orange 3.3 V, purple shift clock, pink latch, teal output enable, brown serial link between the Picos",
     79.2, 79.9 + 1.02 * 12.6, 1.4)


# ---- emit ---------------------------------------------------------------------------------
def split_segments():
    """Split wires where another wire or a pin ends on them, and return the junction points."""
    ends = {p for s in segs for p in s[:2]} | {p for d in pins.values() for p in d.values()}
    out = {}
    for a, b, color in segs:
        lo, hi = min(a, b), max(a, b)
        on = [p for p in ends if lo <= p <= hi and (p[0] == a[0] == b[0] or p[1] == a[1] == b[1])]
        on.sort()
        for p, r in zip(on, on[1:]):
            out.setdefault((p, r), color)
    count = {}
    for s in out:
        for p in s:
            count[p] = count.get(p, 0) + 1
    for d in pins.values():
        for p in set(d.values()):
            if p in count:
                count[p] += 1
    return out, [p for p, c in count.items() if c >= 3]


def build():
    wires, junctions = split_segments()
    o = [f"(kicad_sch (version 20260306) (generator \"eeschema\") (generator_version \"10.0\") (uuid {q(ROOT)}) (paper \"A3\")",
         '(title_block (title "WyoManiacalDisplay row driver") (date "2026-12-31") (rev "0.3 DRAFT")'
         ' (company "WyoLum") (comment 1 "48 rows of 64 WS2812 from one Pico 2 W through six 74AHCT595")'
         ' (comment 2 "Replaces the three Teensy 3.2 adapter boards. Not built or tested."))',
         "(lib_symbols", *(dump(s) for s in used.values()), ")"]
    o += [f"(junction (at {XY(*p)}) (diameter 0) (color 0 0 0 0) (uuid {q(uid())}))" for p in junctions]
    for (a, b), c in wires.items():
        tint = f" (color {c[0]} {c[1]} {c[2]} 1)" if c else ""
        o.append(f"(wire (pts (xy {XY(*a)}) (xy {XY(*b)})) (stroke (width {0.2 if c else 0}) (type default){tint}) (uuid {q(uid())}))")
    o += [f"(bus (pts (xy {XY(*a)}) (xy {XY(*b)})) (stroke (width 0) (type default)) (uuid {q(uid())}))" for a, b in buses]
    o += items
    o.append('(sheet_instances (path "/" (page "1"))) (embedded_fonts no))')
    return "\n  ".join(o) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: gen_schematic.py OUTPUT.kicad_sch")
    out = build()
    with open(sys.argv[1], "w") as f:
        f.write(out)
    print(f"wrote {sys.argv[1]}: {sum(not r.startswith('#') for r in pins)} parts")
