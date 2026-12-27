# WMD row driver

A driver board for the WyoManiacalDisplay, a 64 x 48 display of WS2812 LEDs. One Raspberry Pi Pico 2 W drives the 48 rows through six SN74AHCT595N shift registers. A second Pico 2 W is there for Bluetooth sound. Every Pico pin the board doesn't use is brought out to a labeled 0.1 inch hole.

**Rev 0.2, 2026-12-27. This is a draft: it has not been built, ordered or tested.** There is no firmware yet.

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
| `gen_pcb.py` | Places the parts and routes the board (needs `freerouting-cli`) |

The scripts expect KiCad 10 in its standard place on a Mac. They overwrite the file they write, so edits made by hand in KiCad are lost. `gen_schematic.py` mentions a separate netlist check, which is not included here.

## License

MIT, see [LICENSE](LICENSE).
