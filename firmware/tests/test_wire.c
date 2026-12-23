/* The bits on the wires. Runs the assembled program of src/screens.pio step by step, with four model screens that
 * read their line at the rising clock edge, and compares what arrives with what was meant. */
#define PICO_NO_HARDWARE 1
#include "scope_draw.h"
#include "screens.pio.h"
#include "check.h"
#include <stdlib.h>
#include <string.h>

static uint8_t arrived[SCOPE_ROWS][400000];
static size_t bits;
static const uint32_t *queue;
static size_t waiting;
static unsigned pc = screens_wrap_target, clock_level, lines, since_change, since_rise;
static uint32_t shift;
static unsigned left; /* bits still in the shift register */

/* One program step takes two processor clocks. */
static bool step(void) {
    uint16_t op = screens_program_instructions[pc];
    unsigned side = op >> 12 & 1u, delay = op >> 8 & 15u;
    CHECK(delay == 0);
    if (side && !clock_level) { /* rising edge */
        CHECK(since_change >= 1); /* the data has been there for half a clock */
        for (unsigned s = 0; s < SCOPE_ROWS; s++)
            if (lines >> s & 1u) arrived[s][bits / 8] |= (uint8_t)(0x80u >> bits % 8);
        bits++;
        since_rise = 0;
    }
    clock_level = side;
    if (op >> 13 == 3) { /* out */
        CHECK((op >> 5 & 7u) == 0 && (op & 31u) == 4); /* pins, 4 */
        if (!left) {
            if (!waiting) return false; /* waits here, with the clock low */
            shift = *queue++;
            waiting--;
            left = 32;
        }
        CHECK(!bits || since_rise >= 1); /* and stays for half a clock */
        lines = shift >> 28;
        shift <<= 4;
        left -= 4;
        since_change = 0;
    } else {
        CHECK((op & 0xE0FFu) == 0xA042u); /* mov y, y: nop */
    }
    since_change++;
    since_rise++;
    pc = pc == screens_wrap ? screens_wrap_target : pc + 1;
    return true;
}
static void send(const uint32_t *words, size_t n) {
    queue = words;
    waiting = n;
    memset(arrived, 0, sizeof arrived);
    bits = 0;
    while (step()) {}
    CHECK(clock_level == 0);
    CHECK(bits == n * 8);
}

int main(void) {
    static scope_wire wire;
    static scope_frame frame;
    static uint32_t words[SCOPE_W * SCOPE_H * 2];
    CHECK(sizeof screens_program_instructions / sizeof screens_program_instructions[0] == 2);
    scope_wire_init(&wire);
    for (unsigned value = 0; value < 256; value++) { /* commands reach all screens alike */
        uint32_t w = scope_wire_byte((uint8_t)value);
        send(&w, 1);
        for (unsigned s = 0; s < SCOPE_ROWS; s++) CHECK(arrived[s][0] == value);
    }
    srand(1);
    for (int pattern = 0; pattern < 2; pattern++) { /* a drawn picture, then random dots */
        if (pattern) {
            for (int x = 0; x < SCOPE_W; x++) for (int y = 0; y < SCOPE_H; y++) frame.dot[x][y] = (uint16_t)(rand() >> 8);
        } else {
            const char *const text[3] = {"one", "two", "three"};
            for (unsigned r = 0; r < SCOPE_ROWS; r++) scope_draw_test(&frame, r, text);
        }
        for (unsigned x = 0; x < SCOPE_W; x += 4) scope_wire_dots(&wire, frame.dot[x], 4 * SCOPE_H, words + x * SCOPE_H * 2);
        send(words, SCOPE_W * SCOPE_H * 2);
        int wrong = 0;
        for (unsigned s = 0; s < SCOPE_ROWS; s++)
            for (int x = 0; x < SCOPE_W; x++)
                for (int y = 0; y < SCOPE_H; y++) {
                    size_t at = 2 * (size_t)(x * SCOPE_H + y);
                    unsigned colour = (unsigned)arrived[s][at] << 8 | arrived[s][at + 1];
                    wrong += colour != scope_ink_rgb565(s, frame.dot[x][y] >> (4 * s) & 15u);
                }
        CHECK(wrong == 0);
    }
    /* the start sequence is a well-formed list, and the picture fits the memory of the screen */
    const uint8_t *s = scope_screen_setup;
    int commands = 0;
    while (*s != 0xFF) { CHECK(s[1] <= 14); s += 2 + s[1]; commands++; }
    CHECK(commands == 14);
    CHECK(SCOPE_SCREEN_FIRST_COLUMN * 2 + SCOPE_H == 240);
    CHECK((scope_screen_direction(false) ^ scope_screen_direction(true)) == 0xC0); /* half a turn */
    return CHECK_END("bits for the four screens");
}
