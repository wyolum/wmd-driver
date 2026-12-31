// WMD row driver, small sim: one Pico 2 W, one 595, 8 rows of WS2812 LEDs.
// Channel 0 of github.com/wyolum/wmd-driver rev 0.2, same pins and same U1.
//
// At start it sends one test frame twice, records U1's outputs, and prints a
// check of the LED timing and of every pixel. First with three equal phases, the
// scheme in the schematic's note 6, then with the low phase 4 cycles longer,
// which the WS2812 datasheet needs. Then it animates.
//
// SIM ONLY: the check needs U1's 8 outputs wired back to GP11..GP18. The real
// board has no such wires. Set SELF_CHECK to 0 before running on the board.

#include <stdio.h>
#include "pico/stdlib.h"
#include "hardware/clocks.h"
#include "hardware/dma.h"
#include "hardware/pio.h"

#define SELF_CHECK 1

#define NUM_ROWS 8          // one 595
#define LEDS_PER_ROW 8      // the real display has 64
#define PIN_SER 2           // U1 pin 14
#define PIN_SRCLK 8         // U1 pin 11
#define PIN_RCLK 9          // U1 pin 12, must be PIN_SRCLK + 1
#define PIN_OE 10           // U1 pin 13, active low, pulled up on the board
#define PIN_SENSE0 11       // sim only: rows [0, 8) come back on GP[11, 19)

#define PIO_HZ 40000000     // 25 ns per cycle, 20 MHz shift clock
#define CYCLES_PER_BIT 48   // 3 phases x 8 shifts x 2 cycles, see wmd_595.pio
#define STRETCH 4           // extra cycles in the low phase, [0, 8)
#define CLK_KHZ 120000      // 3 x 40 MHz, so the PIO divider is exactly 3
#define RESET_US 300        // rows stay low this long between frames

#define FRAME_BITS (LEDS_PER_ROW * 24)

// Made from wmd_595.pio by pioasm. The commented source is in that file.
static const uint16_t wmd_595_code[] = {
    0xb00b, //  0: mov    pins, ~null     side 2   phase 0: all rows high
    0xe825, //  1: set    x, 5            side 1   STRETCH delay goes here
    0x80a0, //  2: pull   block           side 0   the only wait, rows are low
    0xa842, //  3: nop                    side 1
    0xa042, //  4: nop                    side 0
    0x0844, //  5: jmp    x--, 4          side 1
    0x7001, //  6: out    pins, 1         side 2   phase 1: data, row 7 first
    0xe826, //  7: set    x, 6            side 1
    0x6001, //  8: out    pins, 1         side 0
    0x0848, //  9: jmp    x--, 8          side 1
    0xb003, // 10: mov    pins, null      side 2   phase 2: all rows low
    0xe826, // 11: set    x, 6            side 1
    0xa042, // 12: nop                    side 0
    0x084c, // 13: jmp    x--, 12         side 1
};
static const struct pio_program wmd_595 = {
    .instructions = wmd_595_code, .length = count_of(wmd_595_code), .origin = -1,
};

static uint32_t pixels[NUM_ROWS][LEDS_PER_ROW];   // 0x00GGRRBB
static uint32_t frame[FRAME_BITS];                // one word per WS2812 bit
static uint tx_sm;
static uint tx_offset;
static int tx_dma;

// Never fail quietly: say what is wrong, over and over, and go no further.
static void die(const char *what) {
    while (true) {
        printf("STOPPED: %s\n", what);
        sleep_ms(2000);
    }
}

static uint32_t grb(uint8_t r, uint8_t g, uint8_t b) {
    return ((uint32_t)g << 16) | ((uint32_t)r << 8) | b;
}

// Turn 8 rows of pixels sideways: one word per WS2812 bit, row 7 on top.
static void pack_frame(void) {
    uint n = 0;
    for (int led = 0; led < LEDS_PER_ROW; led++) {
        for (int bit = 23; bit >= 0; bit--, n++) {
            uint32_t slice = 0;
            for (int row = 0; row < NUM_ROWS; row++)
                slice |= ((pixels[row][led] >> bit) & 1u) << row;
            frame[n] = slice << 24;
        }
    }
}

static void send_frame(void) {
    dma_channel_set_read_addr(tx_dma, frame, false);
    dma_channel_set_trans_count(tx_dma, FRAME_BITS, true);
}

static void wait_frame(void) {
    // A bit takes about 1.3 us. Ten times the whole frame means it is stuck.
    absolute_time_t limit = make_timeout_time_us(1000 + 10ull * FRAME_BITS * (CYCLES_PER_BIT + 7) * 1000000 / PIO_HZ);
    while (dma_channel_is_busy(tx_dma) || !pio_sm_is_tx_fifo_empty(pio0, tx_sm))
        if (time_reached(limit)) die("the frame never finished: PIO or DMA is stuck");
    // The last bit is still going out, then comes the reset gap.
    sleep_us(10 + RESET_US);
}

// Rows run one phase behind the shifting, so the rows are low while the high
// phase shifts in. A delay on instruction 1 therefore stretches the low time.
static void set_stretch(uint cycles) {
    if (cycles > 7) die("STRETCH must be in [0, 8)");
    pio0->instr_mem[tx_offset + 1] = wmd_595_code[1] | cycles << 8;
}

static void driver_init(void) {
    // OE high first, so the rows stay off while the 595 holds random bits.
    gpio_init(PIN_OE);
    gpio_put(PIN_OE, 1);
    gpio_set_dir(PIN_OE, GPIO_OUT);

    // Shift in 8 zeros by hand and latch them.
    const uint pins[3] = {PIN_SER, PIN_SRCLK, PIN_RCLK};
    for (int i = 0; i < 3; i++) {
        gpio_init(pins[i]);
        gpio_put(pins[i], 0);
        gpio_set_dir(pins[i], GPIO_OUT);
    }
    for (int i = 0; i < 8; i++) {
        gpio_put(PIN_SRCLK, 1); sleep_us(1);
        gpio_put(PIN_SRCLK, 0); sleep_us(1);
    }
    gpio_put(PIN_RCLK, 1); sleep_us(1);
    gpio_put(PIN_RCLK, 0);
    gpio_put(PIN_OE, 0);

    if (!pio_can_add_program(pio0, &wmd_595)) die("no room in PIO 0 for wmd_595");
    uint offset = tx_offset = pio_add_program(pio0, &wmd_595);
    tx_sm = pio_claim_unused_sm(pio0, true);

    float div = (float)clock_get_hz(clk_sys) / PIO_HZ;
    if (div < 1.0f) die("the system clock is under 40 MHz, too slow for the LED timing");

    pio_sm_config c = pio_get_default_sm_config();
    sm_config_set_wrap(&c, offset, offset + count_of(wmd_595_code) - 1);
    sm_config_set_sideset(&c, 2, false, false);
    sm_config_set_sideset_pins(&c, PIN_SRCLK);
    sm_config_set_out_pins(&c, PIN_SER, 1);
    sm_config_set_out_shift(&c, false, false, 32);   // left, pulled by hand
    sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_TX);
    sm_config_set_clkdiv(&c, div);
    for (int i = 0; i < 3; i++) pio_gpio_init(pio0, pins[i]);
    // These two lines feed all six 595s through 33 ohm. In a model of the clock
    // line with breadboard capacitance, the clock fails at the default 4 mA and
    // passes at 12 mA. That is a model result, not yet measured on hardware.
    for (uint p = PIN_SRCLK; p <= PIN_RCLK; p++) {
        gpio_set_drive_strength(p, GPIO_DRIVE_STRENGTH_12MA);
        gpio_set_slew_rate(p, GPIO_SLEW_RATE_SLOW);
    }
    pio_sm_set_consecutive_pindirs(pio0, tx_sm, PIN_SER, 1, true);
    pio_sm_set_consecutive_pindirs(pio0, tx_sm, PIN_SRCLK, 2, true);
    pio_sm_init(pio0, tx_sm, offset, &c);
    pio_sm_set_enabled(pio0, tx_sm, true);

    tx_dma = dma_claim_unused_channel(true);
    dma_channel_config d = dma_channel_get_default_config(tx_dma);
    channel_config_set_dreq(&d, pio_get_dreq(pio0, tx_sm, true));
    dma_channel_configure(tx_dma, &d, &pio0->txf[tx_sm], frame, FRAME_BITS, false);

    printf("clk_sys %lu Hz, PIO divider %.5f, shift clock %.3f MHz, bit rate %.1f kHz\n",
           (unsigned long)clock_get_hz(clk_sys), div,
           clock_get_hz(clk_sys) / div / 2e6, clock_get_hz(clk_sys) / div / (CYCLES_PER_BIT + STRETCH) / 1e3);
}

#if SELF_CHECK
// ---- Self-check -----------------------------------------------------------
// A second state machine records all GPIOs, one sample per driver PIO cycle, so
// every time it measures is a whole number of 25 ns cycles.
// Faster is worse here: at 1 the simulated DMA lost 4 percent of the samples.
#define SENSE_DIV 3
#define SENSE_WORDS 11000

static const uint16_t sense_code[] = { 0x4000 };   // in pins, 32
static const struct pio_program sense_prog = {
    .instructions = sense_code, .length = 1, .origin = -1,
};
static uint32_t sense[SENSE_WORDS];
static uint sense_sm;
static int sense_dma;
static absolute_time_t sense_t0;

static void sense_init(void) {
    for (int r = 0; r < NUM_ROWS; r++) {
        gpio_init(PIN_SENSE0 + r);
        gpio_pull_down(PIN_SENSE0 + r);
    }
    if (!pio_can_add_program(pio1, &sense_prog)) die("no room in PIO 1 for the recorder");
    uint offset = pio_add_program(pio1, &sense_prog);
    sense_sm = pio_claim_unused_sm(pio1, true);
    pio_sm_config c = pio_get_default_sm_config();
    sm_config_set_wrap(&c, offset, offset);
    sm_config_set_in_pins(&c, 0);
    sm_config_set_in_shift(&c, false, true, 32);
    sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_RX);
    sm_config_set_clkdiv_int_frac(&c, SENSE_DIV, 0);
    pio_sm_init(pio1, sense_sm, offset, &c);

    sense_dma = dma_claim_unused_channel(true);
    dma_channel_config d = dma_channel_get_default_config(sense_dma);
    channel_config_set_read_increment(&d, false);
    channel_config_set_write_increment(&d, true);
    channel_config_set_high_priority(&d, true);
    channel_config_set_dreq(&d, pio_get_dreq(pio1, sense_sm, false));
    dma_channel_configure(sense_dma, &d, sense, &pio1->rxf[sense_sm], SENSE_WORDS, false);
}

static void sense_start(void) {
    pio_sm_clear_fifos(pio1, sense_sm);
    dma_channel_set_write_addr(sense_dma, sense, true);
    sense_t0 = get_absolute_time();
    pio_sm_set_enabled(pio1, sense_sm, true);
}

// High and low times in ns from the two datasheets: 0 high, 1 high, 0 low, 1 low.
static const char *const time_name[4] = {"T0H", "T1H", "T0L", "T1L"};
static const struct { const char *led; int lo[4], hi[4]; } spec[2] = {
    {"WS2812",  {200, 550, 650, 450}, {500, 850,  950, 750}},
    {"WS2812B", {250, 650, 700, 300}, {550, 950, 1000, 600}},
};

static void print_wave(uint stretch, float ns) {
    uint first = 0;
    while (first < SENSE_WORDS && !((sense[first] >> PIN_SENSE0) & 0xff)) first++;
    if (first == SENSE_WORDS)
        die("no row ever went high. Check U1: SER to GP2, SRCLK to GP8, RCLK to GP9, OE to GP10, VCC, and the GP11..GP18 return wires");
    uint start = first > 34 ? first - 34 : 0;
    uint32_t last = ~0u;
    int col = 0;
    printf("WAVE stretch %u, %.4f ns per sample, each entry is sample:hex, bits 11..8 = SER OE RCLK SRCLK, bits 7..0 = rows\n", stretch, ns);
    for (uint i = start; i < start + 250 && i < SENSE_WORDS; i++) {
        uint32_t s = sense[i];
        uint32_t v = ((s >> PIN_SER) & 1) << 11 | ((s >> PIN_SRCLK) & 7) << 8 | ((s >> PIN_SENSE0) & 0xff);
        if (v != last) {
            printf("%u:%03lx%s", i - start, (unsigned long)v, ++col % 12 ? " " : "\n");
            last = v;
        }
    }
    printf("\nWAVE END\n");
}

// Sends the frame, records it, checks it. True if every row and time is right.
static bool self_check(uint stretch) {
    set_stretch(stretch);
    pack_frame();
    sense_start();
    send_frame();
    absolute_time_t limit = make_timeout_time_ms(500);
    while (dma_channel_is_busy(sense_dma))
        if (time_reached(limit)) die("the recorder never finished: PIO 1 or its DMA is stuck");
    int64_t took = absolute_time_diff_us(sense_t0, get_absolute_time());
    pio_sm_set_enabled(pio1, sense_sm, false);
    wait_frame();

    float ns = 1e9f * SENSE_DIV / clock_get_hz(clk_sys);
    float want = SENSE_WORDS * ns / 1000;
    printf("\nCHECK stretch %u: recorded %.1f us of samples in %lld us by the timer\n", stretch, want, took);
    if (took < want * 0.99f - 3 || took > want * 1.01f + 3)
        die("the recorder and the timer disagree: samples were lost, so any times would be wrong");
    if (stretch) print_wave(stretch, ns);

    bool rows_ok = true;
    int tmin[4] = {99999, 99999, 99999, 99999}, tmax[4] = {0}, count[4] = {0}, total[4] = {0};
    for (int r = 0; r < NUM_ROWS; r++) {
        uint32_t got[LEDS_PER_ROW] = {0};
        uint bits = 0, edge = 0;
        bool was = false, one = false;
        for (uint i = 0; i < SENSE_WORDS; i++) {
            bool now = (sense[i] >> (PIN_SENSE0 + r)) & 1;
            if (now == was) continue;
            int t = (int)((i - edge) * ns + 0.5f);
            int k = -1;
            if (now) {                       // a low time just ended
                if (bits) k = 2 + one;
            } else {                         // a high time just ended
                one = t > 625;
                k = one;
                if (bits < FRAME_BITS) got[bits / 24] = got[bits / 24] << 1 | one;
                bits++;
            }
            if (k >= 0) {
                if (t < tmin[k]) tmin[k] = t;
                if (t > tmax[k]) tmax[k] = t;
                count[k]++; total[k] += t;
            }
            edge = i;
            was = now;
        }
        uint wrong = 0;
        for (int l = 0; l < LEDS_PER_ROW; l++) wrong += got[l] != pixels[r][l];
        bool ok = bits == FRAME_BITS && !wrong;
        rows_ok &= ok;
        printf("ROW %d %s: %u of %u bits, %u of %u LEDs wrong\n", r, ok ? "ok" : "BAD", bits, FRAME_BITS, wrong, LEDS_PER_ROW);
        if (!bits) printf("  row %d is dead: check U1 Q%d and its wire to GP%d\n", r, r, PIN_SENSE0 + r);
    }
    for (int k = 0; k < 4; k++)
        printf("TIME %s average %d ns, readings %d..%d, %d pulses\n", time_name[k], count[k] ? total[k] / count[k] : 0, tmin[k], tmax[k], count[k]);
    // Strict on purpose: every single reading must be inside the datasheet range.
    bool times_ok = true;
    for (int s = 0; s < 2; s++) {
        printf("SPEC %s:", spec[s].led);
        for (int k = 0; k < 4; k++) {
            bool ok = count[k] && tmin[k] >= spec[s].lo[k] && tmax[k] <= spec[s].hi[k];
            times_ok &= ok;
            printf(" %s %s (%d..%d)", time_name[k], ok ? "ok" : "OUT", spec[s].lo[k], spec[s].hi[k]);
        }
        printf("\n");
    }
    printf("RESULT stretch %u: pixels %s, timing %s\n", stretch, rows_ok ? "PASS" : "FAIL", times_ok ? "PASS" : "FAIL");
    return rows_ok && times_ok;
}
#endif

static const uint8_t row_rgb[NUM_ROWS][3] = {
    {200, 0, 0}, {200, 80, 0}, {170, 150, 0}, {0, 200, 0},
    {0, 160, 160}, {0, 60, 220}, {110, 0, 200}, {180, 180, 180},
};

// Test frame: row r lights LEDs [0, r + 1) in its own color, so a swapped row
// or a backwards row shows at a glance.
static void draw_staircase(int phase) {
    for (int r = 0; r < NUM_ROWS; r++)
        for (int l = 0; l < LEDS_PER_ROW; l++) {
            const uint8_t *c = row_rgb[r];
            bool on = ((l - phase) % LEDS_PER_ROW + LEDS_PER_ROW) % LEDS_PER_ROW <= r;
            pixels[r][l] = on ? grb(c[0], c[1], c[2]) : 0;
        }
}

int main(void) {
    bool clk_ok = set_sys_clock_khz(CLK_KHZ, false);
    stdio_init_all();
    printf("\nWMD small sim: 1 x 595, %d rows x %d LEDs\n", NUM_ROWS, LEDS_PER_ROW);
    if (!clk_ok) die("the Pico can't make a 120 MHz system clock");
    driver_init();
    draw_staircase(0);
#if SELF_CHECK
    sense_init();
    self_check(0);                // three equal phases, note 6
    if (self_check(STRETCH)) printf("SELF-CHECK PASS\n");
    else printf("SELF-CHECK FAIL, see BAD and OUT above\n");
#else
    pack_frame();
    send_frame();
    wait_frame();
#endif
    set_stretch(STRETCH);
    sleep_ms(5000);               // hold the staircase so it can be seen
    for (int phase = 1;; phase++) {
        draw_staircase(phase);
        pack_frame();
        send_frame();
        wait_frame();
        sleep_ms(200);
    }
}
