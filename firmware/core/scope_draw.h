/* Draws the four rows into one frame memory and turns it into the bits for the four screens. Portable. */
#ifndef SCOPE_DRAW_H
#define SCOPE_DRAW_H
#include "scope_engine.h"

#define SCOPE_W 320 /* seen from the front; the screens receive it column by column */
#define SCOPE_H 172
#define SCOPE_ZERO_Y 86
#define SCOPE_FULL_DOTS 80 /* the voltage of the V knob lies this far from the zero line */

/* One dot of all four screens: bits 0-3 are the colour number on screen 1, bits 12-15 on screen 4. */
typedef struct { _Alignas(4) uint16_t dot[SCOPE_W][SCOPE_H]; } scope_frame;

enum {
    SCOPE_INK_BACK, SCOPE_INK_GRID, SCOPE_INK_ZERO, SCOPE_INK_TRACE,
    SCOPE_INK_TEXT25, SCOPE_INK_TEXT50, SCOPE_INK_TEXT75, SCOPE_INK_TEXT,
    SCOPE_INK_WARN25, SCOPE_INK_WARN50, SCOPE_INK_WARN75, SCOPE_INK_WARN,
    SCOPE_INK_BAR_YELLOW, SCOPE_INK_BAR_CYAN, SCOPE_INK_BAR_GREEN, SCOPE_INK_BAR_BLUE,
    SCOPE_INKS
};
uint16_t scope_ink_rgb565(unsigned row, unsigned ink);

typedef enum { SCOPE_MARK_NONE, SCOPE_MARK_CLIP, SCOPE_MARK_LIMIT } scope_mark;
/* CLIP: the signal leaves the picture. LIMIT: it leaves the +-12 V that the input can measure. */
scope_mark scope_mark_for(const scope_picture *p, unsigned v_step, scope_cal cal);

void scope_draw_background(scope_frame *f); /* all four rows; call once before the rows */
/* A picture taken with another T step than t_step is not shown: its width would be wrong. */
void scope_draw_row(scope_frame *f, unsigned row, const scope_picture *p, unsigned v_step, unsigned t_step, scope_cal cal);

typedef enum { SCOPE_LEFT, SCOPE_CENTRE, SCOPE_RIGHT } scope_align;
unsigned scope_text_width(const char *text);
void scope_draw_text(scope_frame *f, unsigned row, int x, int y, scope_align align, const char *text);
/* First bring-up: colour bars, a corner mark, and three lines of text for this row. */
void scope_draw_test(scope_frame *f, unsigned row, const char *const line[3]);

/* Two words per dot. Most significant bits first, four bits per clock: bit n of each group goes to screen n + 1. */
typedef struct { uint64_t low[256], high[256]; } scope_wire;
void scope_wire_init(scope_wire *w);
void scope_wire_dots(const scope_wire *w, const uint16_t *dot, unsigned n, uint32_t *out);
/* The same byte for all four screens, as one word. */
uint32_t scope_wire_byte(uint8_t value);

/* Start sequence of the screen, as in the maker's example: command, count, data..., 0xFF at the end. */
extern const uint8_t scope_screen_setup[];
#define SCOPE_SCREEN_FIRST_COLUMN 34
uint8_t scope_screen_direction(bool flip); /* value of command 36h */
#endif
