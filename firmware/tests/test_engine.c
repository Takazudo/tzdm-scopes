#include "scope_sim.h"
#include "check.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

static scope_engine engine;
static scope_sim sim;
static scope_picture pic[SCOPE_ROWS], old;

typedef struct { double hz; int shape; float volts, offset, noise; double duty; } wave;
static wave waves[SCOPE_ROWS];
enum { SINE, SAW, SQUARE, NARROW, DC, HISS };

static float value(void *user, unsigned row, double t) {
    (void)user;
    const wave *w = &waves[row];
    double x = t * w->hz - floor(t * w->hz);
    float v = 0;
    switch (w->shape) {
    case SINE: v = sinf((float)(x * 6.283185307179586)); break;
    case SAW: v = (float)(1 - 2 * x); break;
    case SQUARE: v = x < 0.5 ? 1 : -1; break;
    case NARROW: v = x < (w->duty > 0 ? w->duty : 0.05) ? 1 : -1; break;
    case HISS: v = (float)rand() / (float)RAND_MAX * 2 - 1; break;
    default: break;
    }
    return w->volts * v + w->offset + (w->noise != 0 ? w->noise * ((float)rand() / (float)RAND_MAX * 2 - 1) : 0);
}
static void begin(uint64_t start) {
    scope_engine_init(&engine, start);
    sim_init(&sim, &engine);
    sim.custom = value;
    srand(1);
    memset(pic, 0, sizeof pic);
    memset(waves, 0, sizeof waves);
    for (unsigned r = 0; r < SCOPE_ROWS; r++) {
        waves[r].shape = DC;
        sim_set_step(&sim, 2 * r, 2);
        sim_set_step(&sim, 2 * r + 1, 4);
    }
}
static void all(unsigned t_step, wave w) {
    for (unsigned r = 0; r < SCOPE_ROWS; r++) {
        waves[r] = w;
        sim_set_step(&sim, 2 * r + 1, t_step);
    }
}
static float volts(unsigned height) { return scope_cal_volts(scope_cal_nominal(), 4095 - (float)height / SCOPE_SUB); }
/* Runs until a new picture of this row is there; seconds waited, or -1. */
static double next(unsigned row, double most) {
    double t = 0;
    while (t < most) {
        sim_run(&sim, 0.001);
        t += 0.00103;
        for (unsigned r = 0; r < SCOPE_ROWS; r++) if (r != row) scope_take_picture(&engine, r, &pic[r]);
        if (scope_take_picture(&engine, row, &pic[row])) return t;
    }
    return -1;
}
/* Lets time pass while the screens take a picture every 24 ms. */
static void run(double seconds) {
    while (seconds > 0) {
        double part = seconds < 0.024 ? seconds : 0.024;
        sim_run(&sim, part);
        seconds -= part;
        for (unsigned r = 0; r < SCOPE_ROWS; r++) scope_take_picture(&engine, r, &pic[r]);
    }
}
static double middle(const scope_range *c) { return (volts(c->lo) + volts(c->hi)) / 2; }
/* Column where the picture crosses the voltage upwards, near the trigger place. */
static double crossing_near(const scope_picture *p, double level) {
    for (int k = 20; k < 45; k++) {
        double a = middle(&p->col[k - 1]), b = middle(&p->col[k]);
        if (a < level && b >= level) return k - 1 + (level - a) / (b - a);
    }
    return -1;
}

static void triggered_shapes(void) {
    static const struct { int shape; double periods; } shapes[] = {{SINE, 2.3}, {SAW, 3.1}, {SQUARE, 1.7}, {NARROW, 2.9}};
    for (unsigned t_step = 0; t_step < SCOPE_FIRST_ROLL_STEP; t_step++) {
        for (unsigned i = 0; i < 4; i++) {
            begin(0);
            double width = scope_t_ms[t_step] / 1000.0;
            all(t_step, (wave){.hz = shapes[i].periods / width, .shape = shapes[i].shape, .volts = 4, .offset = 1, .noise = 0.02f});
            run(0.7 + 3 * width);
            for (unsigned r = 0; r < SCOPE_ROWS; r++) scope_take_picture(&engine, r, &pic[r]);
            for (int n = 0; n < 3; n++) {
                CHECK(next(0, 1 + 3 * width) > 0);
                CHECK(pic[0].kind == SCOPE_PIC_TRIGGERED && pic[0].t_step == t_step);
                CHECK_NEAR(crossing_near(&pic[0], 1), 31.5, 0.6); /* 10 % of the width, in every picture */
                CHECK_NEAR(volts(pic[0].hi), 5, 0.2);
                CHECK_NEAR(volts(pic[0].lo), -3, 0.2);
                CHECK(pic[0].first_col == 0);
            }
        }
    }
}
/* The shape itself: a sine must lie where the formula says, also between the samples. */
static void curve_accuracy(void) {
    static const struct { unsigned t_step; double hz, by; } cases[] = {
        {0, 1000, .06}, {0, 10000, .12}, {0, 20000, .3}, {1, 5000, .12}, {2, 2000, .2}, {3, 1000, .2}, {4, 300, .15}, {5, 50, .15}};
    for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        for (int slow_partner = 0; slow_partner < 2; slow_partner++) { /* with a 200 ms row, there is no fast sampling */
            begin(0);
            waves[0] = (wave){.hz = cases[i].hz, .shape = SINE, .volts = 5};
            waves[1] = (wave){.hz = 11, .shape = SAW, .volts = 5};
            sim.noise_codes = 0;
            sim_set_step(&sim, 1, cases[i].t_step);
            sim_set_step(&sim, 3, slow_partner ? 7 : 4);
            run(0.8);
            scope_take_picture(&engine, 0, &pic[0]);
            CHECK(next(0, 2) > 0);
            CHECK(pic[0].fast == (cases[i].t_step <= 1 && !slow_partner));
            double worst = 0, by = pic[0].fast || cases[i].hz < 5000 ? cases[i].by : cases[i].by * 5;
            for (int k = 0; k < SCOPE_COLS; k++) {
                double t = (k + 0.5 - 32) / 320 * scope_t_ms[cases[i].t_step] / 1000;
                if (!pic[0].fast) t *= 1034.0 / 1032; /* reading a knob takes 2 us from every millisecond */
                double error = fabs(middle(&pic[0].col[k]) - 5 * sin(t * cases[i].hz * 6.283185307179586));
                if (error > worst) worst = error;
            }
            CHECK_NEAR(worst, 0, by);
        }
    }
}
static void no_false_ringing(void) {
    for (unsigned t_step = 0; t_step < 3; t_step++) {
        begin(0);
        all(t_step, (wave){.hz = 1500.0 / scope_t_ms[t_step], .shape = SQUARE, .volts = 5});
        sim.noise_codes = 0;
        run(1);
        CHECK(next(0, 1) > 0);
        CHECK_NEAR(volts(pic[0].hi), 5, 0.02);
        CHECK_NEAR(volts(pic[0].lo), -5, 0.02);
    }
}
static void without_an_edge(void) {
    for (unsigned t_step = 0; t_step < SCOPE_FIRST_ROLL_STEP; t_step++) {
        begin(0);
        all(t_step, (wave){.shape = DC, .offset = 3});
        CHECK(next(0, 1.2) > 0);
        CHECK(pic[0].kind == SCOPE_PIC_FREE);
        CHECK_NEAR(volts(pic[0].hi), 3, 0.05);
        CHECK(next(0, 0.05) > 0); /* it keeps running, without a wait */
    }
    /* a signal that stops: the last level stays in the memory of the trigger for a moment, then the picture runs on */
    begin(0);
    all(4, (wave){.hz = 0.2, .shape = SQUARE, .volts = 5});
    run(1);
    CHECK(next(0, 0.05) > 0 && pic[0].kind == SCOPE_PIC_FREE);
    /* noise finds edges */
    begin(0);
    all(4, (wave){.shape = HISS, .volts = 4});
    run(1);
    CHECK(next(0, 0.1) > 0 && pic[0].kind == SCOPE_PIC_TRIGGERED);
    /* 40 mV from lowest to highest counts as no signal, 200 mV as a signal */
    begin(0);
    all(4, (wave){.hz = 100, .shape = SINE, .volts = 0.02f});
    waves[1].volts = 0.1f;
    run(1);
    CHECK(next(1, 0.1) > 0 && pic[1].kind == SCOPE_PIC_TRIGGERED);
    CHECK(pic[0].kind == SCOPE_PIC_FREE);
}
/* Noise on a slow slope crosses the level many times. Only a real return below it may arm the trigger again. */
static void hysteresis(void) {
    begin(0);
    all(4, (wave){.hz = 60, .shape = SINE, .volts = 5, .noise = 0.4f});
    run(1);
    int falling = 0;
    for (int n = 0; n < 40; n++) {
        CHECK(next(0, 0.2) > 0);
        falling += middle(&pic[0].col[20]) > middle(&pic[0].col[44]); /* the sine falls here: triggered on the wrong slope */
    }
    CHECK(falling == 0);
}
static void rolling(void) {
    for (unsigned t_step = SCOPE_FIRST_ROLL_STEP; t_step < SCOPE_T_STEPS; t_step++) {
        begin(0);
        double width = scope_t_ms[t_step] / 1000.0;
        all(t_step, (wave){.hz = 1.3 / width, .shape = SAW, .volts = 5});
        run(width / 2);
        CHECK(next(0, 0.1) > 0);
        CHECK(pic[0].kind == SCOPE_PIC_ROLL);
        CHECK(pic[0].first_col >= 150 && pic[0].first_col <= 160); /* half full: the older half is empty */
        run(width * 0.7);
        CHECK(next(0, 0.1) > 0);
        CHECK(pic[0].first_col == 0);
        /* the next picture is the same one, moved left by whole columns */
        old = pic[0];
        run(width / 40);
        CHECK(next(0, 0.1) > 0);
        int moved = -1;
        for (int by = 0; by < 40 && moved < 0; by++) {
            bool same = true;
            for (int k = 1; k + by < SCOPE_COLS - 1 && same; k++) same = !memcmp(&old.col[k + by], &pic[0].col[k], sizeof(scope_range));
            if (same) moved = by;
        }
        CHECK(moved >= 7 && moved <= 40);
        /* and its newest end is now */
        double t = (double)sim.ticks * 2e-6 - width / 640, x = t * waves[0].hz - floor(t * waves[0].hz);
        CHECK_NEAR(middle(&pic[0].col[319]), 5 * (1 - 2 * x), 0.25);
    }
}
/* One pulse of 8 us, a single sample, must stay visible in every slow window. */
static float one_pulse(void *user, unsigned row, double t) {
    (void)row;
    double at = *(const double *)user;
    return t >= at && t < at + 8.1e-6 ? 5 : 0;
}
static void peaks(void) {
    for (unsigned t_step = 9; t_step < SCOPE_T_STEPS; t_step++) {
        begin(0);
        all(t_step, (wave){.shape = DC});
        double width = scope_t_ms[t_step] / 1000.0, at = width * 0.6;
        sim.custom = one_pulse;
        sim.user = &at;
        run(width);
        CHECK(next(0, 0.1) > 0);
        int seen = 0;
        for (int k = pic[0].first_col; k < SCOPE_COLS; k++) seen += volts(pic[0].col[k].hi) > 4.9f;
        CHECK(seen == 1);
        CHECK_NEAR(volts(pic[0].hi), 5, 0.05);
    }
    begin(0); /* the same in triggered windows: pulses of 20 us */
    all(8, (wave){.hz = 50, .shape = NARROW, .volts = 2.5f, .offset = 2.5f, .duty = 0.001});
    run(1.8);
    CHECK(next(0, 2) > 0 && pic[0].kind == SCOPE_PIC_TRIGGERED);
    int seen = 0;
    for (int k = 1; k < SCOPE_COLS; k++) seen += volts(pic[0].col[k].hi) > 4.9f && volts(pic[0].col[k - 1].hi) < 4.9f;
    CHECK(seen >= 24 && seen <= 26);
}
static void joined(void) { /* no holes between neighbouring columns */
    for (unsigned t_step = 0; t_step < SCOPE_T_STEPS; t_step++) {
        begin(0);
        all(t_step, (wave){.hz = 2000.0 / scope_t_ms[t_step], .shape = SQUARE, .volts = 5});
        run(1.2);
        CHECK(next(2, 1.5) > 0);
        int holes = 0;
        for (int k = pic[2].first_col + 1; k < SCOPE_COLS; k++)
            holes += pic[2].col[k].lo > pic[2].col[k - 1].hi || pic[2].col[k].hi < pic[2].col[k - 1].lo;
        CHECK(holes == 0);
    }
}
/* Fast rows beside others: who gets the converter, how often, and what the others see of it. */
static void sharing(void) {
    static const struct { unsigned partner; bool fast; double hz, partner_hz; } cases[] = {
        {0, true, 38, 38}, {4, true, 25, 25}, {5, true, 12, 15}, {6, false, 38, 9}, {8, false, 38, 1.9}, {9, true, 14, 38}, {12, true, 14, 38}};
    for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        begin(0);
        all(cases[i].partner, (wave){.hz = 3000.0 / scope_t_ms[cases[i].partner], .shape = SINE, .volts = 5});
        for (unsigned r = 0; r < 2; r++) {
            waves[r] = (wave){.hz = 3000 + 700 * r, .shape = SINE, .volts = 5};
            sim_set_step(&sim, 2 * r + 1, r);
        }
        run(1);
        int pictures[SCOPE_ROWS] = {0}, fast = 0, wrong = 0, dents = 0;
        for (int n = 0; n < 3000 / 24; n++) { /* three seconds at the pace of the screens */
            sim_run(&sim, 0.024);
            for (unsigned r = 0; r < SCOPE_ROWS; r++) {
                if (!scope_take_picture(&engine, r, &pic[r])) continue;
                pictures[r]++;
                if (r < 2) fast += pic[r].fast;
                if (r < 2 && pic[r].kind != SCOPE_PIC_TRIGGERED) wrong++;
                if (r >= 2 && pic[r].kind == SCOPE_PIC_TRIGGERED) { /* a hole would bend the sine */
                    for (int k = 0; k < SCOPE_COLS; k++) {
                        double s = 5 * sin((k + 0.5 - 32) / 320 * 3 * 6.283185307179586);
                        dents += fabs(middle(&pic[r].col[k]) - s) > 0.4;
                    }
                }
            }
        }
        CHECK(wrong == 0);
        CHECK(dents == 0);
        CHECK((fast > 0) == cases[i].fast);
        CHECK(pictures[0] / 3.0 >= cases[i].hz && pictures[1] / 3.0 >= cases[i].hz);
        CHECK(pictures[2] / 3.0 >= cases[i].partner_hz && pictures[3] / 3.0 >= cases[i].partner_hz);
    }
}
/* A band of 5 kHz in a rolling picture must not show where the converter was busy with another row. */
static void gaps_stay_hidden(void) {
    begin(0);
    all(9, (wave){.hz = 5000, .shape = SINE, .volts = 5});
    sim_set_step(&sim, 1, 0);
    run(1.5);
    CHECK(engine.gaps > 10);
    CHECK(next(1, 0.1) > 0);
    CHECK(pic[1].first_col == 0);
    int narrow = 0;
    for (int k = 0; k < SCOPE_COLS; k++) narrow += volts(pic[1].col[k].hi) < 4.8f || volts(pic[1].col[k].lo) > -4.8f;
    CHECK(narrow == 0);
}
/* The processor was too late and lost samples: no triggered picture may contain the hole. */
static void overrun(void) {
    begin(0);
    all(6, (wave){.hz = 25, .shape = SINE, .volts = 5});
    run(1);
    int taken = 0;
    for (int n = 0; n < 60; n++) {
        sim.ticks += 4 * 1000; /* 8 ms lost */
        scope_push_gap(&engine, 1000);
        sim_run(&sim, n % 2 ? 0.05 : 0.18);
        while (scope_take_picture(&engine, 0, &pic[0])) {
            if (pic[0].kind != SCOPE_PIC_TRIGGERED) continue;
            taken++;
            for (int k = 0; k < SCOPE_COLS; k++)
                CHECK_NEAR(middle(&pic[0].col[k]), 5 * sin((k + 0.5 - 32) / 320 * 2.5 * 6.283185307179586), 0.4);
        }
    }
    CHECK(taken >= 20);
}
static void turning_t(void) {
    begin(0);
    all(12, (wave){.hz = 200, .shape = SINE, .volts = 5});
    run(1);
    for (int step = 11; step >= 0; step--) { /* an earlier picture may still wait in the mailbox */
        for (unsigned r = 0; r < SCOPE_ROWS; r++) sim_set_step(&sim, 2 * r + 1, (unsigned)step);
        double t = 0;
        do { double w = next(0, 0.2); t = w < 0 ? 99 : t + w; } while (pic[0].t_step != step && t < 0.2);
        CHECK(t < 0.06);
    }
}
/* Counters go on for months. 32 bits are full after 9.5 hours. */
static void long_run(void) {
    static scope_picture early[SCOPE_ROWS];
    for (int round = 0; round < 2; round++) {
        begin(round ? (0x100000000ull / 625 - 100) * 625 : 0); /* 0.5 s before the overflow */
        waves[0] = (wave){.hz = 7, .shape = SINE, .volts = 5};
        waves[1] = waves[2] = waves[3] = waves[0];
        sim_set_step(&sim, 1, 9);
        sim_set_step(&sim, 3, 8);
        sim_set_step(&sim, 5, 6);
        sim_set_step(&sim, 7, 3);
        for (int n = 0; n < 60; n++) {
            sim_run(&sim, 0.024);
            for (unsigned r = 0; r < SCOPE_ROWS; r++) scope_take_picture(&engine, r, &pic[r]);
            if (n > 40) CHECK(pic[0].kind == SCOPE_PIC_ROLL && volts(pic[0].hi) > 4.9f && volts(pic[0].lo) < -4.9f);
        }
        if (!round) memcpy(early, pic, sizeof pic);
        for (unsigned r = 1; r < SCOPE_ROWS; r++) CHECK(!memcmp(&early[r], &pic[r], sizeof pic[r]));
    }
}
/* The newest column must be finished, also just after the start, where memory is still empty. */
static void newest_column(void) {
    for (unsigned t = 5; t <= 8; t++) {
        for (int shape = 0; shape < 2; shape++) {
            begin(0);
            all(t, shape ? (wave){.hz = 3.7, .shape = SINE, .volts = 5} : (wave){.shape = DC});
            scope_push_gap(&engine, 25 * 40 + t); /* off the raster of the history */
            int bad = 0, seen = 0;
            for (int n = 0; n < 6000; n++) {
                sim_run(&sim, 0.001);
                for (unsigned r = 0; r < SCOPE_ROWS; r++) {
                    if (!scope_take_picture(&engine, r, &pic[r]) || pic[r].kind == SCOPE_PIC_NONE) continue;
                    seen++;
                    float most = shape ? 5.1f : 0.1f;
                    if (volts(pic[r].hi) > most || volts(pic[r].lo) < -most) bad++;
                }
            }
            CHECK(seen > 3 && bad == 0);
        }
    }
}
static void readings(void) {
    begin(0);
    all(4, (wave){.shape = DC, .offset = 3});
    waves[1].offset = -7;
    run(0.6);
    CHECK(engine.reading[0].updates == 1);
    CHECK_NEAR(scope_cal_volts(scope_cal_nominal(), engine.reading[0].mean_code), 3, 0.004);
    CHECK_NEAR(scope_cal_volts(scope_cal_nominal(), engine.reading[1].mean_code), -7, 0.004);
    CHECK(engine.reading[0].high_code - engine.reading[0].low_code <= 4);
}
/* Any codes in any order: nothing may read or write outside its memory (the sanitizers watch). */
static void any_input(void) {
    static uint16_t junk[SCOPE_BURST_LEN];
    begin(0);
    for (int n = 0; n < 6000; n++) {
        for (unsigned i = 0; i < SCOPE_BURST_LEN; i++) junk[i] = (uint16_t)rand();
        scope_push(&engine, junk, 1 + (unsigned)rand() % 350);
        scope_push_knob(&engine, (unsigned)rand() % 9, (uint16_t)rand());
        if (rand() % 9 == 0) scope_push_gap(&engine, (uint32_t)rand() % 5000);
        int row = scope_burst_request(&engine);
        if (row >= 0) scope_push_burst(&engine, (unsigned)row, junk, (unsigned)rand() % (SCOPE_BURST_LEN + 1));
        if (rand() % 3 == 0) scope_take_picture(&engine, (unsigned)rand() % 4, &pic[0]);
    }
    CHECK(pic[0].kind != SCOPE_PIC_NONE);
}

int main(int argc, char **argv) {
    static void (*const tests[])(void) = {triggered_shapes, curve_accuracy, no_false_ringing, without_an_edge, hysteresis,
                                          rolling, peaks, joined, sharing, gaps_stay_hidden, overrun, turning_t, long_run,
                                          readings, any_input, newest_column};
    int count = (int)(sizeof tests / sizeof tests[0]), part = argc > 1 ? atoi(argv[1]) : 0, parts = argc > 2 ? atoi(argv[2]) : 1;
    for (int i = part; i < count; i += parts) {
        int failed = check_failed;
        tests[i]();
        if (check_failed != failed) printf("     in test %d\n", i);
    }
    return CHECK_END("history, trigger, roll, scheduling");
}
