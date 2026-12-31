# WMD row driver

A driver board for the WyoManiacalDisplay, a 64 x 48 display of WS2812 LEDs. One Raspberry Pi Pico 2 W drives the 48 rows through six SN74AHCT595N shift registers. A second Pico 2 W is there for Bluetooth sound. Every Pico pin the board doesn't use is brought out to a labeled 0.1 inch hole.

**Rev 0.3, 2026-12-31. This is a draft: it has not been built, ordered or tested.** There is no firmware for the whole board yet. [`sim/`](sim) has a simulation of one row channel with its firmware.

Try the board on screen with a simulated multimeter: https://wyolum.github.io/wmd-probe/

![Board, component side](2026-12-27_wmd_driver_board_top.png)

## Files

| File | What it is |
|---|---|
| `2026-12-27_wmd_driver.kicad_pro` | KiCad 10 project: open this one |
| `2026-12-27_wmd_driver.kicad_sch` | Schematic |
| `2026-12-27_wmd_driver.kicad_pcb` | Routed board, 110 x 105 mm, two layers |
| `2026-12-27_wmd_driver.pdf` | Schematic as a PDF |
| `2026-12-27_wmd_driver_board_top.png` | Picture of the board |
| `gen_schematic.py` | Writes the schematic |
| `gen_pcb.py` | Places the parts and draws every track |
| `REVIEW.md` | What to check, and what changed since rev 0.2 |

The scripts look for KiCad 10 in its standard place on a Mac or on Linux. They overwrite the file they write, so edits made by hand in KiCad are lost: make changes in the scripts. The same script always writes the same file.

The simulated multimeter still shows rev 0.2. The connections are the same.

## License

MIT, see [LICENSE](LICENSE).
