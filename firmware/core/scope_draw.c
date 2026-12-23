#include "scope_draw.h"
#include "scope_font.h"

#ifndef SCOPE_HOT
#define SCOPE_HOT
#endif

#define RGB(r, g, b) ((uint16_t)(((r) >> 3) << 11 | ((g) >> 2) << 5 | (b) >> 3))
#define MIX(r, g, b, part) RGB((5 * (4 - (part)) + (r) * (part)) / 4, (6 * (4 - (part)) + (g) * (part)) / 4, \
                               (7 * (4 - (part)) + (b) * (part)) / 4)

uint16_t scope_ink_rgb565(unsigned row, unsigned ink) {
    static const uint16_t trace[SCOPE_ROWS] = {RGB(255, 225, 77), RGB(77, 227, 255), RGB(255, 122, 208), RGB(125, 255, 122)};
    static const uint16_t common[SCOPE_INKS] = {
        [SCOPE_INK_BACK] = RGB(5, 6, 7), [SCOPE_INK_GRID] = RGB(92, 102, 114), [SCOPE_INK_ZERO] = RGB(100, 112, 126),
        [SCOPE_INK_TEXT25] = MIX(255, 255, 255, 1), [SCOPE_INK_TEXT50] = MIX(255, 255, 255, 2),
        [SCOPE_INK_TEXT75] = MIX(255, 255, 255, 3), [SCOPE_INK_TEXT] = RGB(255, 255, 255),
        [SCOPE_INK_WARN25] = MIX(255, 90, 70, 1), [SCOPE_INK_WARN50] = MIX(255, 90, 70, 2),
        [SCOPE_INK_WARN75] = MIX(255, 90, 70, 3), [SCOPE_INK_WARN] = RGB(255, 90, 70),
        [SCOPE_INK_BAR_YELLOW] = RGB(255, 255, 0), [SCOPE_INK_BAR_CYAN] = RGB(0, 255, 255),
        [SCOPE_INK_BAR_GREEN] = RGB(0, 255, 0), [SCOPE_INK_BAR_BLUE] = RGB(0, 0, 255),
    };
    return ink == SCOPE_INK_TRACE ? trace[row % SCOPE_ROWS] : common[ink % SCOPE_INKS];
}

/* ---- frame memory ---- */

typedef uint32_t __attribute__((may_alias)) scope_two;

SCOPE_HOT static void span(scope_frame *f, unsigned row, int x, int y0, int y1, unsigned ink) { /* y1 included */
    if (x < 0 || x >= SCOPE_W) return;
    if (y0 < 0) y0 = 0;
    if (y1 >= SCOPE_H) y1 = SCOPE_H - 1;
    uint32_t keep = ~(0x000F000Fu << 4u * row), set = ink * 0x00010001u << 4u * row;
    uint16_t *d = f->dot[x] + y0;
    int n = y1 - y0 + 1;
    if (n > 0 && y0 & 1) { /* columns have an even number of dots, so an even y stands at a word */
        *d = (uint16_t)((*d & keep) | set);
        d++;
        n--;
    }
    /* two dots at a time, eight per turn: a screen full of noise has 55,000 dots to paint */
    scope_two *w = (scope_two *)(void *)d;
    for (; n >= 8; n -= 8, w += 4) {
        uint32_t a = w[0], b = w[1], c = w[2], e = w[3];
        w[0] = (a & keep) | set;
        w[1] = (b & keep) | set;
        w[2] = (c & keep) | set;
        w[3] = (e & keep) | set;
    }
    for (; n >= 2; n -= 2, w++) *w = (*w & keep) | set;
    if (n == 1) {
        d = (uint16_t *)w;
        *d = (uint16_t)((*d & keep) | set);
    }
}
static void box(scope_frame *f, unsigned row, int x, int y, int w, int h, unsigned ink) {
    for (int i = 0; i < w; i++) span(f, row, x + i, y, y + h - 1, ink);
}

SCOPE_HOT void scope_draw_background(scope_frame *f) {
    const uint16_t grid = SCOPE_INK_GRID * 0x1111u, zero = SCOPE_INK_ZERO * 0x1111u;
    for (int x = 0; x < SCOPE_W; x++) {
        uint16_t *d = f->dot[x];
        scope_two *w = (scope_two *)(void *)d;
        for (int i = 0; i < SCOPE_H / 2; i += 2) w[i] = w[i + 1] = 0;
        if (x && x % (SCOPE_W / 10) == 0) { /* tenths of the width */
            for (int y = SCOPE_ZERO_Y % 8; y < SCOPE_H; y += 8) d[y] = grid;
        }
        if (x % 8 == 4) { /* quarters of the V knob */
            for (int k = -4; k <= 4; k++) d[SCOPE_ZERO_Y + k * SCOPE_FULL_DOTS / 4] = grid;
        }
        d[SCOPE_ZERO_Y] = zero;
    }
}

/* ---- text ---- */

static unsigned glyph_of(char c) {
    unsigned char u = (unsigned char)c;
    if (u >= SCOPE_FONT_FIRST && u - SCOPE_FONT_FIRST + 1u < SCOPE_FONT_COUNT) return u - SCOPE_FONT_FIRST + 1u;
    return u == 1 ? 0u : 1u; /* unknown characters are blanks */
}
unsigned scope_text_width(const char *text) {
    unsigned w = 0;
    while (*text) w += scope_font_glyph[glyph_of(*text++)].advance;
    return w;
}
/* ink[0] to ink[4]: none, a quarter, half, three quarters, all of the dot covered. ink[0] is not drawn. */
static void letters(scope_frame *f, unsigned row, int x, int y, const char *text, const uint8_t ink[5]) {
    unsigned shift = 4u * row, keep = ~(0xFu << shift);
    for (; *text; text++) {
        unsigned g = glyph_of(*text), first = scope_font_glyph[g].column, w = scope_font_glyph[g].advance;
        for (unsigned i = 0; i < w + 2u; i++) {
            int at = x + (int)i - 1;
            if (at < 0 || at >= SCOPE_W) continue;
            uint32_t full = scope_font_full[first + i];
            uint64_t edge = scope_font_edge[first + i];
            for (int r = 0; r < SCOPE_FONT_ROWS; r++, full >>= 1, edge >>= 2) {
                unsigned part = full & 1u ? 4u : (unsigned)(edge & 3u);
                if (!part || y + r < 0 || y + r >= SCOPE_H) continue;
                uint16_t *d = &f->dot[at][y + r];
                *d = (uint16_t)((*d & keep) | (unsigned)ink[part] << shift);
            }
        }
        x += (int)w;
    }
}
static const uint8_t white[5] = {0, SCOPE_INK_TEXT25, SCOPE_INK_TEXT50, SCOPE_INK_TEXT75, SCOPE_INK_TEXT};
static const uint8_t warn[5] = {0, SCOPE_INK_WARN25, SCOPE_INK_WARN50, SCOPE_INK_WARN75, SCOPE_INK_WARN};
static const uint8_t cut_out[5] = {0, SCOPE_INK_WARN75, SCOPE_INK_WARN50, SCOPE_INK_WARN25, SCOPE_INK_BACK};

static void label(scope_frame *f, unsigned row, int x, int y, scope_align align, const char *text, const uint8_t ink[5],
                  unsigned ground) {
    int w = (int)scope_text_width(text);
    if (align == SCOPE_CENTRE) x -= w / 2;
    if (align == SCOPE_RIGHT) x -= w;
    box(f, row, x - 5, y - 1, w + 10, SCOPE_FONT_ROWS + 1, ground);
    letters(f, row, x, y, text, ink);
}
void scope_draw_text(scope_frame *f, unsigned row, int x, int y, scope_align align, const char *text) {
    label(f, row, x, y, align, text, white, SCOPE_INK_BACK);
}

/* ---- one row ---- */

static float height_volts(scope_cal cal, unsigned height) {
    return scope_cal_volts(cal, (float)(SCOPE_CODES - 1) - (float)height / (float)SCOPE_SUB);
}
scope_mark scope_mark_for(const scope_picture *p, unsigned v_step, scope_cal cal) {
    if (p->kind == SCOPE_PIC_NONE || p->first_col >= SCOPE_COLS) return SCOPE_MARK_NONE;
    float low = height_volts(cal, p->lo), high = height_volts(cal, p->hi);
    if (high > SCOPE_INPUT_LIMIT_V || low < -SCOPE_INPUT_LIMIT_V) return SCOPE_MARK_LIMIT;
    float view = (float)scope_v_volts[v_step] * (float)SCOPE_ZERO_Y / (float)SCOPE_FULL_DOTS;
    return high > view || low < -view ? SCOPE_MARK_CLIP : SCOPE_MARK_NONE;
}
enum { SCOPE_TEXT_X = 11, SCOPE_TEXT_Y = 7 }; /* clear of the round corners of the glass */
SCOPE_HOT static void trace(scope_frame *f, unsigned row, const scope_picture *p, unsigned v_step, scope_cal cal) {
    /* y = top - height * dots, both in 1/65536 dot */
    float dots = (float)SCOPE_FULL_DOTS / (float)scope_v_volts[v_step] * cal.volts_per_code / (float)SCOPE_SUB;
    float zero = ((float)(SCOPE_CODES - 1) - cal.zero_code) * (float)SCOPE_SUB;
    int32_t scale = (int32_t)(dots * 16384.0f + 0.5f);
    int64_t top = (int64_t)SCOPE_ZERO_Y * 16384 + (int64_t)(zero * dots * 16384.0f) + 8192;
    for (int x = p->first_col; x < SCOPE_COLS; x++) {
        int y0 = (int)((top - (int64_t)p->col[x].hi * scale) >> 14), y1 = (int)((top - (int64_t)p->col[x].lo * scale) >> 14);
        /* three dots thick, and never quite out of sight */
        if (y1 < 1) y1 = 1;
        if (y0 > SCOPE_H - 2) y0 = SCOPE_H - 2;
        span(f, row, x, y0 - 1, y1 + 1, SCOPE_INK_TRACE);
    }
}
SCOPE_HOT void scope_draw_row(scope_frame *f, unsigned row, const scope_picture *p, unsigned v_step, unsigned t_step,
                              scope_cal cal) {
    if (v_step >= SCOPE_V_STEPS || row >= SCOPE_ROWS) return;
    bool shown = p->kind != SCOPE_PIC_NONE && p->t_step == t_step;
    if (shown) trace(f, row, p, v_step, cal);
    scope_draw_text(f, row, SCOPE_TEXT_X, SCOPE_TEXT_Y, SCOPE_LEFT, scope_v_label(v_step));
    scope_draw_text(f, row, SCOPE_W - SCOPE_TEXT_X, SCOPE_TEXT_Y, SCOPE_RIGHT, scope_t_label(t_step));
    scope_mark mark = shown ? scope_mark_for(p, v_step, cal) : SCOPE_MARK_NONE;
    if (mark == SCOPE_MARK_CLIP) label(f, row, SCOPE_W / 2, SCOPE_TEXT_Y, SCOPE_CENTRE, "CLIP", warn, SCOPE_INK_BACK);
    if (mark == SCOPE_MARK_LIMIT) label(f, row, SCOPE_W / 2, SCOPE_TEXT_Y, SCOPE_CENTRE, "OVER 12 V", cut_out, SCOPE_INK_WARN);
}

void scope_draw_test(scope_frame *f, unsigned row, const char *const line[3]) {
    static const uint8_t bar[8] = {SCOPE_INK_TEXT, SCOPE_INK_BAR_YELLOW, SCOPE_INK_BAR_CYAN, SCOPE_INK_BAR_GREEN,
                                   SCOPE_INK_TRACE, SCOPE_INK_WARN, SCOPE_INK_BAR_BLUE, SCOPE_INK_BACK};
    box(f, row, 0, 0, SCOPE_W, SCOPE_H, SCOPE_INK_BACK);
    for (int i = 0; i < 8; i++) box(f, row, i * SCOPE_W / 8, 92, SCOPE_W / 8, SCOPE_H - 92, bar[i]);
    /* a frame on the outermost dots, and a square that must stand at the top left */
    box(f, row, 0, 0, SCOPE_W, 1, SCOPE_INK_TEXT);
    box(f, row, 0, SCOPE_H - 1, SCOPE_W, 1, SCOPE_INK_TEXT);
    box(f, row, 0, 0, 1, SCOPE_H, SCOPE_INK_TEXT);
    box(f, row, SCOPE_W - 1, 0, 1, SCOPE_H, SCOPE_INK_TEXT);
    box(f, row, 10, 10, 16, 16, SCOPE_INK_TRACE);
    for (int i = 0; i < 3; i++) if (line[i]) letters(f, row, 34, 4 + 28 * i, line[i], white);
}

/* ---- wire ---- */

static uint64_t spread(uint16_t colour, unsigned screen) {
    uint64_t v = 0;
    for (unsigned b = 0; b < 16; b++) if (colour >> (15u - b) & 1u) v |= 1ull << (60u - 4u * b + screen);
    return v << 32 | v >> 32; /* the word sent first lies first in memory */
}
void scope_wire_init(scope_wire *w) {
    for (unsigned i = 0; i < 256; i++) {
        w->low[i] = spread(scope_ink_rgb565(0, i & 15u), 0) | spread(scope_ink_rgb565(1, i >> 4), 1);
        w->high[i] = spread(scope_ink_rgb565(2, i & 15u), 2) | spread(scope_ink_rgb565(3, i >> 4), 3);
    }
}
SCOPE_HOT void scope_wire_dots(const scope_wire *w, const uint16_t *dot, unsigned n, uint32_t *out) {
    unsigned last = ~*dot; /* dots above each other are mostly alike */
    uint32_t first = 0, second = 0;
    for (const uint16_t *end = dot + n; dot != end; dot++) {
        unsigned now = *dot;
        if (now != last) {
            uint64_t v = w->low[now & 255u] | w->high[now >> 8];
            first = (uint32_t)v;
            second = (uint32_t)(v >> 32);
            last = now;
        }
        *out++ = first;
        *out++ = second;
    }
}
uint32_t scope_wire_byte(uint8_t value) {
    uint32_t v = 0;
    for (unsigned b = 0; b < 8; b++) if (value >> (7u - b) & 1u) v |= 0xFu << (28u - 4u * b);
    return v;
}

/* ER-TFT1.47-2 with ST7789P3. Voltages and curves are the values of EastRising's example program. */
const uint8_t scope_screen_setup[] = {
    0x3A, 1, 0x05, /* 16 bits per dot */
    0xB2, 5, 0x0C, 0x0C, 0x00, 0x33, 0x33,
    0xB7, 1, 0x35,
    0xBB, 1, 0x35,
    0xC0, 1, 0x2C,
    0xC2, 1, 0x01,
    0xC3, 1, 0x13,
    0xC4, 1, 0x20,
    0xC6, 1, 0x0F, /* 60 pictures per second on the glass */
    0xD0, 2, 0xA4, 0xA1,
    0xD6, 1, 0xA1,
    0xE0, 14, 0xF0, 0x00, 0x04, 0x04, 0x04, 0x05, 0x29, 0x33, 0x3E, 0x38, 0x12, 0x12, 0x28, 0x30,
    0xE1, 14, 0xF0, 0x07, 0x0A, 0x0D, 0x0B, 0x07, 0x28, 0x33, 0x3E, 0x36, 0x14, 0x14, 0x29, 0x32,
    0x21, 0,
    0xFF,
};
uint8_t scope_screen_direction(bool flip) {
    /* The screen lies on its side, its tail to the right. We send column after column from the left, each from the top.
     * That runs along the long side of the glass, and across it from its right edge: MX. Flipped: MY. */
    return flip ? 0x80 : 0x40;
}
