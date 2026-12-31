# Review: WMD row driver rev 0.2

Tick each point once it has been checked, and note any fix under it.

- [ ] Power: the 5 V input, the 3 A fuse and the diodes that feed the Picos
  - Fixes:
- [ ] The shift registers, series resistors and row connectors
  - Fixes:
- [ ] Footprints and pin orders against the real parts
  - Fixes:
- [ ] Whether the second Pico (Bluetooth sound) earns its place, or should be left off until we test
  - Fixes:

## Changes in rev 0.3 (2026-12-31)

Anool passed rev 0.2 electrically and asked for a cleaner schematic and better tracks. KiCad 10.0.9 finds 0 electrical errors, 0 layout errors, 0 open connections and 0 mismatches between schematic and board. All 169 nets join the same pins as in rev 0.2.

**One part changed since that review, please check it:**

- [ ] D1 and D2 are now SS14 instead of 1N5819. The pads were already surface-mount SMA (DO-214AC). A leaded 1N5819 does not fit them, but a 1N5819 in the SMA package does, so either part works. Both are 1 A, 40 V Schottky diodes. Each one feeds one Pico.

Schematic:

- Each part of the circuit has a titled box, and power, clock, latch, output enable and the serial link have their own wire colors.
- Connectors say "rows 8 to 15" next to "Rows [8, 16)", and note 7 explains the brackets.
- Note 6 now has the longer low phase: 400 ns high, 400 ns data, 500 ns low. Three equal phases left a 1 low for only 417 ns, and a WS2812 needs 450. This is a firmware matter. The board does not depend on it.
- Net names are larger, and the bar over OE no longer runs into note 3.

Board:

- Every track is redrawn by `gen_pcb.py`. The autorouter is gone.
- The six row channels are the same drawing six times. The longest row track went from 31 mm to 14 mm.
- Clock, latch, output enable and data run as one group from Pico 1 to the chips.
- 150 ground vias join the two ground layers. There were none.
- The 5 V input tracks are 2 mm wide instead of 1 mm.
- R49 to R53 moved a few millimetres to line up with their tracks. The board outline, the holes, all connectors and everything else are where they were.

Worth knowing:

- The clock is as long as before, about 190 mm. The data lines are longer, because they now travel with it.
- The row tracks still cross the clock under the chips. The longest stretch of a bus line with no ground opposite it is now 6 mm. It was 16 mm.
- KiCad gives 7 warnings that a footprint differs from its library. J1 to J7 have their printed outline off the board edge moved to another layer, on purpose, as in rev 0.2.
