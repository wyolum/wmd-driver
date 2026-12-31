# WMD small sim

One Pico 2 W, one 74HC595 and 8 rows of 8 WS2812 LEDs. It is channel 0 of
wyolum/wmd-driver rev 0.2, on the same pins.

## Run it

1. Open https://wokwi.com/projects/new/pi-pico-2w-sdk (runs without signing in).
2. Paste `main.c` over the `main.c` tab.
3. Paste `diagram.json` over the `diagram.json` tab.
4. Press the green play button. Wokwi builds it, so there are no build files.

Each row lights one more LED than the row above it, in its own color. After 5
seconds it starts to move. The text under the picture must end in
`SELF-CHECK PASS`. If something is wrong, it says what.

Saving or sharing the project in Wokwi needs an account. Without one, keep the files.

## What it found

Note 6 on the schematic cuts each LED bit into three equal phases. That leaves a 1
low for 400 ns (417 at exactly 800 kHz). A WS2812 asks for at least 450. A
WS2812B asks for 300 to 600, so it is fine either way.

The firmware now holds the low phase 4 PIO cycles (100 ns) longer. Every time then
lands at least 50 ns inside both datasheets. The board does not change.

| ns | equal phases | longer low | WS2812 | WS2812B |
|---|---|---|---|---|
| 0, high | 400 | 400 | 200 to 500 | 250 to 550 |
| 1, high | 800 | 800 | 550 to 850 | 650 to 950 |
| 0, low | 800 | 900 | 650 to 950 | 700 to 1000 |
| 1, low | 400 | 500 | 450 to 750 | 300 to 600 |

A bit takes 1.3 us, so 64 LEDs per row take 2.0 ms per frame, plus the reset gap.

## What was tested where

- **In Wokwi:** the firmware, the 595 and the 8 rows. All 192 bits on all 8 rows
  were right, and every pulse was measured. Log: `2026-12-31_wokwi_serial_log.txt`.
- **In my own model** (`model.py`): the same PIO program, cycle by cycle. The 8 row
  outputs match Wokwi in all 227 samples that were compared.
- **Not tested:** real parts. Wokwi has no chip delays, 5 V levels, cable or noise.
  Also not tested: 64 LEDs per row, all six channels, and the second Pico.

## Before it goes on the board

- Set `SELF_CHECK` to 0. The eight wires from U1 back to GP11..GP18 exist only here.
- Set `LEDS_PER_ROW` to 64.

## Files

- `main.c`, `diagram.json`: the Wokwi project
- `wmd_595.pio`: the PIO program with comments. `main.c` already holds the built words
- `model.py`, `plot_timing.py`: `python3 model.py main.c` and `python3 plot_timing.py log.txt out.png`
