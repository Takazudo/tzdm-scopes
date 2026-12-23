/* The firmware core in the browser: sample signals in, dots of four screens out. */
#include "scope_draw.h"
#include "scope_sim.h"

#define EXPORT(name) __attribute__((export_name(#name))) name

void *memset(void *to, int value, size_t n) {
    for (uint8_t *p = to; n--;) *p++ = (uint8_t)value;
    return to;
}
void *memcpy(void *restrict to, const void *restrict from, size_t n) {
    uint8_t *p = to;
    for (const uint8_t *q = from; n--;) *p++ = *q++;
    return to;
}

static scope_engine engine;
static scope_sim sim;
static scope_frame frame;
static scope_picture shown[SCOPE_ROWS];
static uint32_t dots_of[SCOPE_ROWS][SCOPE_W * SCOPE_H];
static uint32_t ink[SCOPE_ROWS][SCOPE_INKS];

void EXPORT(start)(void) {
    scope_engine_init(&engine, 0);
    sim_init(&sim, &engine);
    for (unsigned r = 0; r < SCOPE_ROWS; r++)
        for (unsigned i = 0; i < SCOPE_INKS; i++) {
            uint32_t c = scope_ink_rgb565(r, i);
            ink[r][i] = 0xFF000000u | (c & 31u) * 255u / 31u << 16 | (c >> 5 & 63u) * 255u / 63u << 8 | (c >> 11) * 255u / 31u;
        }
}
void EXPORT(setup)(unsigned row, unsigned source, unsigned v_step, unsigned t_step) {
    if (row >= SCOPE_ROWS || v_step >= SCOPE_V_STEPS || t_step >= SCOPE_T_STEPS) return;
    sim.source[row] = (uint8_t)source;
    sim_set_step(&sim, 2 * row, v_step);
    sim_set_step(&sim, 2 * row + 1, t_step);
}
void EXPORT(run)(double seconds) { sim_run(&sim, seconds); }
uint32_t *EXPORT(dots)(unsigned row) { return dots_of[row % SCOPE_ROWS]; }
void EXPORT(draw)(void) {
    scope_draw_background(&frame);
    for (unsigned r = 0; r < SCOPE_ROWS; r++) {
        scope_take_picture(&engine, r, &shown[r]);
        scope_draw_row(&frame, r, &shown[r], scope_v_step(&engine, r), scope_t_step(&engine, r), scope_cal_nominal());
        for (unsigned y = 0; y < SCOPE_H; y++)
            for (unsigned x = 0; x < SCOPE_W; x++) dots_of[r][y * SCOPE_W + x] = ink[r][frame.dot[x][y] >> 4 * r & 15u];
    }
}
