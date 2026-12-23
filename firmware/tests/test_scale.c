#include "scope_board.h"
#include "scope_scale.h"
#include "check.h"
#include <math.h>
#include <string.h>

static void sign_and_scale(void) {
    scope_cal c = scope_cal_nominal();
    /* the formula of firmware-pins.json, written out again */
    for (int code = 0; code < SCOPE_CODES; code += 5)
        CHECK_NEAR(scope_cal_volts(c, (float)code), (0.5 - code / 4096.0) * 3.16 / 0.12, 1e-4);
    CHECK(scope_cal_volts(c, 1000) > 0 && scope_cal_volts(c, 3000) < 0); /* a higher voltage gives a lower code */
    CHECK_NEAR(scope_cal_volts(c, 2048), 0, 1e-6);
    CHECK(scope_cal_volts(c, 0) > 13 && scope_cal_volts(c, 4095) < -13); /* room outside +-12 V */
}
static void steps(void) {
    unsigned counts[2] = {SCOPE_V_STEPS, SCOPE_T_STEPS};
    for (int k = 0; k < 2; k++) {
        unsigned n = counts[k], width[SCOPE_T_STEPS] = {0}, last = 0;
        for (unsigned code = 0; code < SCOPE_CODES; code++) {
            unsigned s = scope_step_update(-1, code, n);
            CHECK(s < n && (s == last || s == last + 1));
            last = s;
            width[s]++;
        }
        for (unsigned s = 0; s < n; s++) CHECK_NEAR(width[s], 4096.0 / n, 1);
        CHECK(scope_step_update(-1, 0, n) == 0 && scope_step_update(-1, 4095, n) == n - 1);
        CHECK(scope_step_update(-1, 60000, n) == n - 1);
        for (unsigned s = 1; s < n; s++) { /* a knob resting on a border, with noise */
            unsigned border = s * SCOPE_CODES / n;
            int now = (int)s - 1;
            for (int i = 0; i < 200; i++) now = (int)scope_step_update(now, border + (unsigned)(i * 7 % 21) - 10, n);
            CHECK(now == (int)s - 1);
            now = (int)s;
            for (int i = 0; i < 200; i++) now = (int)scope_step_update(now, border + (unsigned)(i * 7 % 21) - 10, n);
            CHECK(now == (int)s);
            CHECK(scope_step_update((int)s - 1, border + SCOPE_CODES / n / 2, n) == s); /* and it can be left */
            CHECK(scope_step_update((int)s, border - SCOPE_CODES / n / 2, n) == s - 1);
        }
        CHECK(scope_step_update(0, 4095, n) == n - 1); /* fast turn over many steps */
        CHECK(scope_step_update(99, 0, n) == 0);
    }
    CHECK(!strcmp(scope_t_label(0), "1 ms") && !strcmp(scope_t_label(12), "10 s") && !strcmp(scope_t_label(9), "1 s"));
    CHECK(!strcmp(scope_v_label(3), "\x01" "10 V"));
}
static void calibration(void) {
    scope_cal c = scope_cal_nominal(), before = c;
    CHECK(scope_cal_valid(c));
    CHECK(scope_cal_set_zero(&c, 2055));
    CHECK_NEAR(scope_cal_volts(c, 2055), 0, 1e-6);
    float code5 = 2055 - 5 / (before.volts_per_code * 1.02f);
    CHECK(scope_cal_set_gain(&c, code5, 5));
    CHECK_NEAR(scope_cal_volts(c, code5), 5, 1e-4);
    CHECK_NEAR(scope_cal_volts(c, 2 * 2055 - code5), -5, 1e-4);
    CHECK(scope_cal_set_gain(&c, 2 * 2055 - code5, -5)); /* a negative voltage works too */
    before = c;
    CHECK(!scope_cal_set_zero(&c, 2200)); /* something is plugged in */
    CHECK(!scope_cal_set_zero(&c, NAN));
    CHECK(!scope_cal_set_gain(&c, code5, 1));    /* too small to be useful */
    CHECK(!scope_cal_set_gain(&c, code5, -5));   /* wrong sign */
    CHECK(!scope_cal_set_gain(&c, 2055, 5));     /* nothing plugged in */
    CHECK(!scope_cal_set_gain(&c, code5, 6));    /* 20 % off: a wrong number was typed */
    CHECK(!scope_cal_set_gain(&c, code5, 13) && !scope_cal_set_gain(&c, code5, NAN) && !scope_cal_set_gain(&c, NAN, 5));
    CHECK(!memcmp(&c, &before, sizeof c));
}
static void record(void) {
    CHECK(scope_crc32("123456789", 9) == 0xCBF43926u); /* check value of CRC-32 */
    scope_record a, b, blank, c;
    scope_record_defaults(&a);
    CHECK(!scope_record_valid(&a)); /* not sealed */
    a.cal[2].zero_code = 2040;
    scope_record_seal(&a, 7);
    CHECK(scope_record_valid(&a));
    memset(&blank, 0xFF, sizeof blank); /* erased flash */
    CHECK(!scope_record_valid(&blank));
    for (size_t bit = 0; bit < 8 * sizeof a; bit++) { /* any single wrong bit is found */
        b = a;
        ((uint8_t *)&b)[bit / 8] ^= (uint8_t)(1u << bit % 8);
        CHECK(!scope_record_valid(&b));
    }
    b = a;
    scope_record_seal(&b, 8);
    const scope_record *slot[2] = {&a, &b};
    CHECK(scope_record_newest(slot, 2) == 1);
    c = b; /* power lost while the newer copy was written */
    memset((uint8_t *)&c + 20, 0xFF, 12);
    slot[1] = &c;
    CHECK(scope_record_newest(slot, 2) == 0);
    slot[0] = slot[1] = &blank;
    CHECK(scope_record_newest(slot, 2) == -1);
    scope_record_seal(&a, 0xFFFFFFFFu);
    scope_record_seal(&b, 0); /* the counter wraps */
    slot[0] = &a; slot[1] = &b;
    CHECK(scope_record_newest(slot, 2) == 1);
    b.cal[1].volts_per_code = 0; /* good checksum, impossible value */
    scope_record_seal(&b, 1);
    CHECK(!scope_record_valid(&b));
}
int main(void) {
    sign_and_scale();
    steps();
    calibration();
    record();
    return CHECK_END("scales, knobs, calibration");
}
