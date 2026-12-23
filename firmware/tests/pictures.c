/* Writes the frame memory of every scene: name.bin, 4 x 320 x 172 RGB565 in reading order. pictures.py makes PNG. */
#include "scope_draw.h"
#include "scope_sim.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static scope_engine engine;
static scope_sim sim;
static scope_frame frame;
static scope_picture shown[SCOPE_ROWS];

typedef struct { int source, v, t; } row_setup;
typedef struct { const char *name; row_setup row[SCOPE_ROWS]; double seconds; sim_function custom; } scene;

static float tones(void *user, unsigned row, double t) {
    (void)user;
    static const float hz[SCOPE_ROWS] = {1000, 5000, 20000, 1000};
    double turns = t * (double)hz[row];
    float s = sinf((float)((turns - floor(turns)) * 6.283185307179586));
    return row == 3 ? (s > 0 ? 5 : -5) : 5 * s;
}
static float limits(void *user, unsigned row, double t) {
    (void)user;
    double x = t * 100 - floor(t * 100);
    float saw = 1 - 2 * (float)x;
    switch (row) {
    case 0: return 0.05f * saw;           /* 100 mV from lowest to highest, near what still triggers */
    case 1: return 5 * saw;               /* leaves the picture at +-2 V */
    case 2: return 12.6f * saw;           /* leaves the measuring range */
    default: return x < 0.002 ? 8 : 0;    /* 20 us wide pulses */
    }
}
static const scene scenes[] = {
    {"patch", {{SIM_FILTER, 2, 4}, {SIM_PULSE, 2, 4}, {SIM_NOTE, 3, 8}, {SIM_ENVELOPE, 3, 10}}, 3.2, 0},
    {"zoom", {{SIM_FILTER, 3, 3}, {SIM_FILTER, 2, 6}, {SIM_FILTER, 2, 8}, {SIM_FILTER, 3, 11}}, 3, 0},
    {"slow", {{SIM_LFO, 2, 11}, {SIM_STEPS, 2, 10}, {SIM_CLOCK, 3, 9}, {SIM_NOISE, 3, 12}}, 11, 0},
    {"fast", {{0, 3, 1}, {0, 3, 0}, {0, 3, 0}, {0, 3, 0}}, 1, tones},
    {"fast-beside-slow", {{0, 3, 1}, {0, 3, 0}, {0, 3, 0}, {0, 3, 7}}, 1.5, tones},
    {"limits", {{0, 0, 4}, {0, 1, 4}, {0, 3, 4}, {0, 3, 8}}, 1.6, limits},
    {"start", {{SIM_NONE, 0, 3}, {SIM_LFO, 2, 11}, {SIM_NOISE, 0, 4}, {SIM_CLOCK, 2, 8}}, 1.2, 0},
};

static void save(const char *dir, const char *name) {
    char path[512];
    snprintf(path, sizeof path, "%s/%s.bin", dir, name);
    FILE *f = fopen(path, "wb");
    if (!f) { perror(path); exit(1); }
    for (unsigned row = 0; row < SCOPE_ROWS; row++)
        for (int y = 0; y < SCOPE_H; y++)
            for (int x = 0; x < SCOPE_W; x++) {
                uint16_t c = scope_ink_rgb565(row, frame.dot[x][y] >> (4 * row) & 15u);
                fwrite(&c, 2, 1, f);
            }
    fclose(f);
}
/* The glass has round corners of about 24 dots radius, read from the maker's drawing, which prints no figure. */
static int cut_by_corner(unsigned row) {
    int cut = 0;
    for (int x = 0; x < SCOPE_W; x++)
        for (int y = 0; y < SCOPE_H; y++) {
            int dx = x < 24 ? 24 - x : x >= SCOPE_W - 24 ? x - (SCOPE_W - 25) : 0;
            int dy = y < 24 ? 24 - y : y >= SCOPE_H - 24 ? y - (SCOPE_H - 25) : 0;
            if (dx && dy && dx * dx + dy * dy > 23 * 23 && (frame.dot[x][y] >> (4 * row) & 15u)) cut++;
        }
    return cut;
}
static bool texts_are_whole(void) {
    static const scope_picture none;
    int cut = 0;
    for (unsigned row = 0; row < SCOPE_ROWS; row++)
        for (unsigned t = 0; t < SCOPE_T_STEPS; t++) {
            memset(&frame, 0, sizeof frame);
            scope_draw_row(&frame, row, &none, t % SCOPE_V_STEPS, t, scope_cal_nominal());
            cut += cut_by_corner(row);
        }
    if (cut) fprintf(stderr, "FAIL %d dots of the texts are behind the round corners\n", cut);
    return !cut;
}
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    if (!texts_are_whole()) return 1;
    for (unsigned s = 0; s < sizeof scenes / sizeof scenes[0]; s++) {
        scope_engine_init(&engine, 0);
        sim_init(&sim, &engine);
        sim.custom = scenes[s].custom;
        for (unsigned row = 0; row < SCOPE_ROWS; row++) {
            sim.source[row] = (uint8_t)scenes[s].row[row].source;
            sim_set_step(&sim, 2 * row, (unsigned)scenes[s].row[row].v);
            sim_set_step(&sim, 2 * row + 1, (unsigned)scenes[s].row[row].t);
        }
        memset(shown, 0, sizeof shown);
        for (double t = 0; t < scenes[s].seconds; t += 0.024) {
            sim_run(&sim, 0.024);
            for (unsigned row = 0; row < SCOPE_ROWS; row++) scope_take_picture(&engine, row, &shown[row]);
        }
        scope_draw_background(&frame);
        for (unsigned row = 0; row < SCOPE_ROWS; row++)
            scope_draw_row(&frame, row, &shown[row], scope_v_step(&engine, row), scope_t_step(&engine, row), scope_cal_nominal());
        save(argv[1], scenes[s].name);
        printf("%s: kinds %d %d %d %d, fast %d %d %d %d, bursts %u\n", scenes[s].name, shown[0].kind, shown[1].kind,
               shown[2].kind, shown[3].kind, shown[0].fast, shown[1].fast, shown[2].fast, shown[3].fast, engine.bursts);
    }
    for (unsigned row = 0; row < SCOPE_ROWS; row++) {
        char title[24];
        snprintf(title, sizeof title, "Screen %u", row + 1);
        const char *line[3] = {title, "V 1023   T 4001", "in 2048   0.00 V"};
        scope_draw_test(&frame, row, line);
    }
    save(argv[1], "self-test");
    return 0;
}
