#include "scope_sim.h"

static double fraction(double x) { return x - (double)(int64_t)x; } /* x >= 0 */
static float sine(double turns) { /* own series, so that every machine gives the same picture */
    double x = fraction(turns);
    double sign = 1;
    if (x >= 0.5) { x -= 0.5; sign = -1; }
    if (x > 0.25) x = 0.5 - x;
    x *= 6.283185307179586;
    double q = x * x;
    return (float)(sign * x * (1 + q * (-1.0 / 6 + q * (1.0 / 120 + q * (-1.0 / 5040 + q / 362880)))));
}
static double decay(double x) { /* e to the power of -x */
    x = 1 + x / 1024;
    for (int i = 0; i < 10; i++) x *= x;
    return 1 / x;
}
static uint32_t mix(uint32_t x) {
    x ^= x >> 16; x *= 0x7feb352du;
    x ^= x >> 15; x *= 0x846ca68bu;
    return x ^ x >> 16;
}
static float saw(double t) { return (float)(5 * (1 - 2 * fraction(t * 110))); }
static float envelope(double t) {
    double x = fraction(t / 0.8) * 0.8;
    return (float)(x < 0.03 ? 8 * x / 0.03 : 8 * decay((x - 0.03) / 0.128));
}
float sim_volts(unsigned source, double t) {
    /* harmonics of a saw after a low-pass filter with resonance at the sixth: strength and delay in turns */
    static const float strength[13] = {1.0278f, 0.5606f, 0.4397f, 0.4351f, 0.5613f, 0.7576f, 0.3225f, 0.1504f, 0.0859f,
                                       0.0551f, 0.038f, 0.0275f, 0.0207f};
    static const float delay[13] = {0.006f, 0.0131f, 0.0232f, 0.0411f, 0.086f, 0.25f, 0.4017f, 0.4426f, 0.4589f,
                                    0.4676f, 0.4731f, 0.4768f, 0.4796f};
    float v = 0;
    switch (source) {
    case SIM_SAW: return saw(t);
    case SIM_PULSE: return fraction(t * 110) < 0.3 ? 5 : -5;
    case SIM_SINE: return 5 * sine(t * 110);
    case SIM_FILTER:
        for (int n = 1; n <= 13; n++) v += strength[n - 1] * sine(110 * n * t + 1 - (double)delay[n - 1]);
        return v * 1.5f;
    case SIM_ENVELOPE: return envelope(t);
    case SIM_NOTE: return saw(t) * envelope(t) / 8;
    case SIM_LFO: v = (float)fraction(t * 0.4) - 0.5f; return 5 * (4 * (v < 0 ? -v : v) - 1);
    case SIM_STEPS: return (float)(mix((uint32_t)(t * 6) + 77u) % 1000u) / 100 - 5;
    case SIM_CLOCK: return fraction(t * 2.5) < 0.4 ? 5 : 0;
    case SIM_NOISE:
        for (uint32_t i = 0; i < 4; i++) v += (float)(mix((uint32_t)(int64_t)(t * 40000) * 4u + i) & 0xFFFFu) / 65536 - 0.5f;
        return v * 4.5f;
    default: return 0;
    }
}

void sim_init(scope_sim *s, scope_engine *e) {
    *s = (scope_sim){.engine = e, .noise_codes = 1.5f, .random = 1};
    for (unsigned i = 0; i < SCOPE_ROWS; i++) s->source[i] = SIM_NONE;
}
void sim_set_step(scope_sim *s, unsigned knob, unsigned step) {
    unsigned steps = knob & 1u ? SCOPE_T_STEPS : SCOPE_V_STEPS;
    s->knob_code[knob] = (uint16_t)((2 * step + 1) * SCOPE_CODES / (2 * steps));
}
static uint16_t convert(scope_sim *s, unsigned row) {
    double t = (double)s->ticks++ * 2e-6;
    scope_cal c = scope_cal_nominal();
    float v = s->custom ? s->custom(s->user, row, t) : sim_volts(s->source[row], t);
    s->random = s->random * 1664525u + 1013904223u;
    float code = c.zero_code - v / c.volts_per_code + ((float)(s->random >> 16) / 32768 - 1) * s->noise_codes + 0.5f;
    return code <= 0 ? 0 : code >= SCOPE_CODES - 1 ? SCOPE_CODES - 1 : (uint16_t)code;
}
void sim_run(scope_sim *s, double seconds) {
    static uint16_t block[129 * SCOPE_ROWS], burst[SCOPE_BURST_LEN];
    uint64_t end = s->ticks + (uint64_t)(seconds * 500000);
    while (s->ticks < end) {
        for (unsigned i = 0; i < 129 * SCOPE_ROWS; i++) block[i] = convert(s, i % SCOPE_ROWS);
        s->ticks++; /* the knob */
        scope_push(s->engine, block, 129);
        scope_push_knob(s->engine, s->knob, s->knob_code[s->knob]);
        s->knob = (uint8_t)((s->knob + 1u) % SCOPE_KNOBS);
        int row = scope_burst_request(s->engine);
        if (row < 0) continue;
        s->ticks += 60; /* processing and switching over */
        for (unsigned i = 0; i < SCOPE_BURST_LEN; i++) burst[i] = convert(s, (unsigned)row);
        s->ticks += 10;
        scope_push_burst(s->engine, (unsigned)row, burst, SCOPE_BURST_LEN);
        scope_push_gap(s->engine, (SCOPE_BURST_LEN + 70u) / 4u);
    }
}
