#include "scope_scale.h"
#include "scope_board.h"

const uint8_t scope_v_volts[SCOPE_V_STEPS] = {1, 2, 5, 10};
const uint16_t scope_t_ms[SCOPE_T_STEPS] = {1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000};

const char *scope_v_label(unsigned step) {
    static const char *const label[SCOPE_V_STEPS] = {"\x01" "1 V", "\x01" "2 V", "\x01" "5 V", "\x01" "10 V"};
    return label[step < SCOPE_V_STEPS ? step : 0];
}
const char *scope_t_label(unsigned step) {
    static const char *const label[SCOPE_T_STEPS] = {"1 ms", "2 ms", "5 ms", "10 ms", "20 ms", "50 ms", "100 ms",
                                                     "200 ms", "500 ms", "1 s", "2 s", "5 s", "10 s"};
    return label[step < SCOPE_T_STEPS ? step : 0];
}

unsigned scope_step_update(int previous, unsigned code, unsigned steps) {
    if (code >= SCOPE_CODES) code = SCOPE_CODES - 1;
    unsigned now = code * steps / SCOPE_CODES;
    if (previous < 0 || (unsigned)previous >= steps || now == (unsigned)previous) return now;
    unsigned slack = SCOPE_CODES / steps / 8;
    unsigned low = (unsigned)previous * SCOPE_CODES / steps, high = ((unsigned)previous + 1) * SCOPE_CODES / steps;
    if (code + slack >= low && code < high + slack) return (unsigned)previous;
    return now;
}

scope_cal scope_cal_nominal(void) {
    return (scope_cal){SCOPE_BOARD_ZERO * SCOPE_CODES, SCOPE_BOARD_SUPPLY_V / (-SCOPE_BOARD_GAIN) / SCOPE_CODES};
}

/* The simulated tolerances are 45 mV and 2.4 %. Twice and four times that still counts as a working input. */
#define ZERO_SLACK_CODES 30.0f
#define GAIN_SLACK 0.10f

static bool zero_ok(float code) {
    float d = code - scope_cal_nominal().zero_code;
    return d >= -ZERO_SLACK_CODES && d <= ZERO_SLACK_CODES; /* false for not-a-number */
}
static bool gain_ok(float volts_per_code) {
    float r = volts_per_code / scope_cal_nominal().volts_per_code;
    return r >= 1.0f - GAIN_SLACK && r <= 1.0f + GAIN_SLACK;
}
bool scope_cal_valid(scope_cal c) { return zero_ok(c.zero_code) && gain_ok(c.volts_per_code); }
float scope_cal_volts(scope_cal c, float code) { return (c.zero_code - code) * c.volts_per_code; }

bool scope_cal_set_zero(scope_cal *c, float code) {
    if (!zero_ok(code)) return false;
    c->zero_code = code;
    return true;
}
bool scope_cal_set_gain(scope_cal *c, float code, float volts) {
    /* Below 2 V the error of the zero would spoil the gain. */
    if (!(volts >= 2.0f || volts <= -2.0f) || volts > SCOPE_INPUT_LIMIT_V || volts < -SCOPE_INPUT_LIMIT_V) return false;
    float span = c->zero_code - code;
    if (!(span > 100.0f || span < -100.0f)) return false;
    float slope = volts / span;
    if (!gain_ok(slope)) return false;
    c->volts_per_code = slope;
    return true;
}

#define RECORD_MAGIC 0x50435354u /* "TSCP" */
#define RECORD_VERSION 1u

uint32_t scope_crc32(const void *data, size_t bytes) {
    const uint8_t *p = data;
    uint32_t crc = 0xFFFFFFFFu;
    while (bytes--) {
        crc ^= *p++;
        for (int k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}
void scope_record_defaults(scope_record *r) {
    r->magic = RECORD_MAGIC;
    r->version = RECORD_VERSION;
    r->sequence = 0;
    r->flags = 0;
    for (int i = 0; i < SCOPE_ROWS; i++) r->cal[i] = scope_cal_nominal();
    r->crc = 0;
}
void scope_record_seal(scope_record *r, uint32_t sequence) {
    r->magic = RECORD_MAGIC;
    r->version = RECORD_VERSION;
    r->sequence = sequence;
    r->crc = scope_crc32(r, offsetof(scope_record, crc));
}
bool scope_record_valid(const scope_record *r) {
    if (r->magic != RECORD_MAGIC || r->version != RECORD_VERSION) return false;
    if (r->crc != scope_crc32(r, offsetof(scope_record, crc))) return false;
    for (int i = 0; i < SCOPE_ROWS; i++) if (!scope_cal_valid(r->cal[i])) return false;
    return true;
}
int scope_record_newest(const scope_record *const *slots, int count) {
    int best = -1;
    for (int i = 0; i < count; i++) {
        if (!scope_record_valid(slots[i])) continue;
        if (best < 0 || (int32_t)(slots[i]->sequence - slots[best]->sequence) > 0) best = i;
    }
    return best;
}
