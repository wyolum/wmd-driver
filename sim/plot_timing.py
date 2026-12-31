"""Draw the LED timing from the Wokwi serial log. Usage: plot_timing.py log.txt out.png"""
import re, sys
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
log = open(sys.argv[1]).read()
INK, INK2, GRID, BLUE, ORANGE = '#191919', '#666666', '#e7e7e7', '#257de0', '#d9622b'
m = re.search(r'WAVE stretch (\d+), ([\d.]+) ns.*?\n(.*?)\nWAVE END', log, re.S)
if not m: sys.exit('no WAVE block in the log')
ns = float(m[2])
ev = [(int(a), int(b, 16)) for a, b in (e.split(':') for e in m[3].split())]
t0 = 39                                         # sample where the first bit starts to show data
N = 250
wave, k = [], 0
for i in range(N):
    while k + 1 < len(ev) and ev[k + 1][0] <= i: k += 1
    wave.append(ev[k][1])
names = [('SER', 11), ('SRCLK', 8), ('RCLK', 9)] + [(f'row {r}', r) for r in range(8)]
runs = {}
for part in log.split('CHECK stretch ')[1:]:
    s = int(part.split(':')[0])
    runs[s] = {n: (int(a), int(b)) for n, a, b in re.findall(r'TIME (\w+) .*?readings (\d+)\.\.(\d+)', part)}
spec = {l: {n: (int(a), int(b)) for n, a, b in re.findall(r'(T\d[HL]) \w+ \((\d+)\.\.(\d+)\)', s)}
        for l, s in re.findall(r'SPEC (\w+): (.*)', log)}
if set(runs) != {0, 4}: sys.exit(f'expected runs 0 and 4, found {sorted(runs)}')

plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11, 'text.color': INK})
fig, (a, b) = plt.subplots(2, 1, figsize=(11, 11.6), height_ratios=[1.35, 1], facecolor='white')
first = next(i for i, v in enumerate(wave) if v & 0xff)
us = [(i - first) * ns for i in range(N + 1)]
for j, (n, bit) in enumerate(names):
    y = -j * 1.35 - (0.5 if j > 2 else 0)
    v = [(w >> bit) & 1 for w in wave]; v.append(v[-1])
    a.step(us, [y + 0.9 * x for x in v], where='post', color=INK2 if j < 3 else BLUE, lw=1 if j < 3 else 2)
    a.text(us[0] - 40, y + 0.45, n, ha='right', va='center', color=INK if j > 2 else INK2)
bits = [0, 1300, 2600, 3900]
for x in bits: a.axvline(x, color=GRID, lw=1, zorder=0)
for i in range(4): a.text(bits[i] + (650 if i < 3 else 500), 1.5, f'LED 0, bit {i}', ha='center', color=INK2, fontsize=10)
def dim(x0, x1, y, s):
    a.annotate('', (x0, y), (x1, y), arrowprops=dict(arrowstyle='<->', color=INK, lw=1, shrinkA=0, shrinkB=0))
    a.text((x0 + x1) / 2, y - .13, s, ha='center', va='top', fontsize=9.5)
yb = -10 * 1.35 - 0.5 - 0.35                      # under row 7
dim(0, 800, yb, '800'); dim(800, 1300, yb, '500')
r7 = [(w >> 7) & 1 for w in wave]
dim(1300, 1700, yb, '400'); dim(1700, 2600, yb, '900')
a.text(650, yb - .75, 'a 1 on row 7', ha='center', va='top', fontsize=9.5, color=INK2); a.text(1950, yb - .75, 'a 0 on row 7', ha='center', va='top', fontsize=9.5, color=INK2)
assert r7[first + 31] and not r7[first + 32] and r7[first + 52] and not r7[first + 52 + 16], 'labels do not match the data'
a.set_xlim(us[0] - 20, us[-1]); a.set_ylim(yb - 1.6, 2.2); a.set_yticks([])
a.set_xlabel('time (ns)', color=INK2); a.tick_params(colors=INK2)
for s in ('top', 'left', 'right'): a.spines[s].set_visible(False)
a.spines['bottom'].set_color(GRID)
a.set_title('What came out of the 595 in Wokwi, with the stretched low phase', loc='left', fontweight='bold', pad=8)

labels = {'T0H': '0, high time', 'T1H': '1, high time', 'T0L': '0, low time', 'T1L': '1, low time'}
for j, n in enumerate(labels):
    for led, dy, ls in (('WS2812', .17, '-'), ('WS2812B', -.17, (0, (4, 2)))):
        lo, hi = spec[led][n]; y = -j + dy
        b.plot([lo, hi], [y, y], color=INK2, lw=1.4, ls=ls, zorder=1)
        b.plot([lo, hi], [y, y], '|', color=INK2, ms=12, mew=1.4, zorder=1)
        for s, c, mk in ((0, ORANGE, 'D'), (4, BLUE, 'o')):
            lo2, hi2 = runs[s][n]
            if lo2 != hi2: b.plot([lo2, hi2], [y, y], color=c, lw=4, zorder=2)
            same = runs[0][n] == runs[4][n]
            b.plot((lo2 + hi2) / 2, y, mk, color=c, ms=(13 if s == 0 else 7) if same else 10, mec='white', mew=1.2, zorder=3 + (s > 0))
b.annotate('50 ns too short for a WS2812', (400, -3 + .17), (388, -3 + .17), ha='right', va='center', fontsize=10)
b.set_yticks([-j for j in range(4)], labels.values(), color=INK, fontsize=11); b.tick_params(length=0, colors=INK2)
b.set_ylim(-3.55, .55); b.set_xlim(150, 1050); b.grid(axis='x', color=GRID, lw=.8); b.set_axisbelow(True)
b.set_xlabel('nanoseconds, all pulses of all 8 rows (every pulse read the same)', color=INK2)
for s in b.spines.values(): s.set_visible(False)
b.set_title('Measured times against the datasheet limits', loc='left', fontweight='bold', pad=44)
b.legend(handles=[Line2D([], [], ls='', marker='D', color=ORANGE, ms=9, label='three equal phases (note 6)'),
                  Line2D([], [], ls='', marker='o', color=BLUE, ms=9, label='low phase 100 ns longer'),
                  Line2D([], [], color=INK2, marker='|', ms=11, label='WS2812 limits'),
                  Line2D([], [], color=INK2, ls=(0, (4, 2)), marker='|', ms=11, label='WS2812B limits')],
         loc='lower left', bbox_to_anchor=(-.01, 1.0), ncols=4, frameon=False, fontsize=10, handletextpad=.5, columnspacing=1.6)
fig.tight_layout(h_pad=2.5); fig.savefig(sys.argv[2], dpi=130)
