#include "scope_engine.h"
#include <string.h>

#ifndef SCOPE_HOT
#define SCOPE_HOT /* the target puts these functions into RAM */
#endif

#define FLAT 16u          /* 0.1 V: less than this from lowest to highest is noise, not a signal */
#define MIN_HYSTERESIS 6u
#define TRACK_MIN (SCOPE_RATE / 16u)
#define FAST_FALLBACK (SCOPE_RATE * 3u / 20u) /* 150 ms without a fast picture: use the normal samples */
#define MARGIN 4u         /* samples past the right end that the curve needs */
#define SETTLED 16u       /* the same for a window made of bins, which is moved by up to 13 samples to fit them */
#define ONE 65536u
#define SAMPLES_PER_MS (SCOPE_RATE / 1000u)

static const scope_range nothing = {0xFFFF, 0};

static uint32_t width_of(unsigned t_step) { return scope_t_ms[t_step] * SAMPLES_PER_MS; }
static bool is_roll(unsigned t_step) { return t_step >= SCOPE_FIRST_ROLL_STEP; }
static bool is_fast(unsigned t_step) { return t_step <= SCOPE_LAST_BURST_STEP; }
static uint32_t patience(unsigned t_step) { return SCOPE_RATE * 3u / 5u + width_of(t_step); }

static inline void widen(scope_range *a, scope_range b) {
    if (b.lo < a->lo) a->lo = b.lo;
    if (b.hi > a->hi) a->hi = b.hi;
}

/* ---- history ---- */

static void history_init(scope_history *h, uint64_t start) {
    uint32_t span = 5;
    for (unsigned i = 0; i < SCOPE_LEVELS; i++, span *= 5) {
        h->pending[i] = nothing;
        h->fill[i] = 0;
        h->bin[i] = (uint32_t)(start / span);
    }
}
SCOPE_HOT static void push_bin(scope_history *h, scope_range r) {
    h->by5[h->bin[0]++ % SCOPE_MID_LEN] = r;
    for (unsigned i = 1; i < SCOPE_LEVELS; i++) {
        widen(&h->pending[i], r);
        if (++h->fill[i] < 5) return;
        r = h->pending[i];
        h->pending[i] = nothing;
        h->fill[i] = 0;
        uint32_t at = h->bin[i]++;
        if (i == 1) h->by25[at % SCOPE_MID_LEN] = r;
        else if (i == 2) h->by125[at % SCOPE_ROLL_LEN] = r;
        else h->by625[at % SCOPE_ROLL_LEN] = r;
    }
}
static inline void push_sample(scope_history *h, uint32_t at, uint16_t v) {
    h->raw[at % SCOPE_RAW_LEN] = v;
    if (v < h->pending[0].lo) h->pending[0].lo = v;
    if (v > h->pending[0].hi) h->pending[0].hi = v;
    if (++h->fill[0] == 5) {
        scope_range r = h->pending[0];
        h->pending[0] = nothing;
        h->fill[0] = 0;
        push_bin(h, r);
    }
}

/* ---- trigger level ---- */

SCOPE_HOT static void track(scope_channel *c, scope_range r, uint32_t n) {
    widen(&c->track[c->track_at], r);
    scope_range all = nothing;
    for (unsigned i = 0; i < SCOPE_TRACK; i++) widen(&all, c->track[i]);
    uint16_t span = (uint16_t)(all.hi - all.lo);
    uint16_t slack = span / 8u > MIN_HYSTERESIS ? (uint16_t)(span / 8u) : (uint16_t)MIN_HYSTERESIS;
    c->flat = span < FLAT;
    c->level = (uint16_t)(all.lo + (span + 1u) / 2u);
    c->arm = c->level > slack ? (uint16_t)(c->level - slack) : 0;
    uint32_t bucket = width_of(c->t_step) / 2u; /* eight buckets: four pictures, or half a second */
    if (bucket < TRACK_MIN) bucket = TRACK_MIN;
    c->track_fill += n;
    if (c->track_fill >= bucket) {
        c->track_fill = 0;
        c->track_at = (uint8_t)((c->track_at + 1u) % SCOPE_TRACK);
        c->track[c->track_at] = r;
    }
}
/* How far before sample v the level was crossed, in 1/65536 sample. */
static uint32_t crossing(uint16_t level, uint16_t before, uint16_t v) {
    return v > before ? (uint32_t)(v - level) * ONE / (uint32_t)(v - before) : 0;
}

/* ---- pictures ---- */

/* Smooth curve through the samples. It leaves the span of its two neighbours only where the signal turns, and by
 * no more than the slope on both sides allows, so a square wave gets no false ringing. t: 0 to 1024 between p[1] and p[2]. */
SCOPE_HOT static int32_t curve(int32_t p0, int32_t p1, int32_t p2, int32_t p3, int32_t t) {
    int32_t a = p2 - p0, b = 2 * p0 - 5 * p1 + 4 * p2 - p3, c = 3 * (p1 - p2) + p3 - p0;
    int32_t v = p1 + (((((c * t / 1024) + b) * t / 1024 + a) * t / 1024) / 2);
    int32_t in = p1 - p0, out = p3 - p2, room = 0;
    if ((in > 0 && out < 0) || (in < 0 && out > 0)) {
        in = in < 0 ? -in : in;
        out = out < 0 ? -out : out;
        room = (in < out ? in : out) / 4;
    }
    int32_t lo = (p1 < p2 ? p1 : p2) - room, hi = (p1 < p2 ? p2 : p1) + room;
    if (v < lo) v = lo;
    if (v > hi) v = hi;
    if (v < 0) v = 0;
    if (v > (SCOPE_CODES - 1) * SCOPE_SUB) v = (SCOPE_CODES - 1) * SCOPE_SUB;
    return v;
}
SCOPE_HOT static uint16_t curve_at(const uint16_t *s, uint32_t mask, uint32_t base, uint32_t at) {
    uint32_t i = base + (at >> 16);
    return (uint16_t)curve(s[(i - 1u) & mask] * SCOPE_SUB, s[i & mask] * SCOPE_SUB, s[(i + 1u) & mask] * SCOPE_SUB,
                           s[(i + 2u) & mask] * SCOPE_SUB, (int32_t)((at & 0xFFFFu) >> 6));
}
/* Few samples per column: from is the left end in 1/65536 sample. */
SCOPE_HOT static void build_curve(scope_picture *p, const uint16_t *s, uint32_t mask, uint64_t from, uint32_t width) {
    uint32_t base = (uint32_t)(from >> 16), at = (uint32_t)(from & 0xFFFFu);
    uint32_t step = width * (ONE / 64u) / (SCOPE_COLS / 64u); /* exact: every width is a multiple of 5 */
    uint16_t left = curve_at(s, mask, base, at);
    for (unsigned k = 0; k < SCOPE_COLS; k++) {
        uint32_t end = at + step;
        uint16_t mid = curve_at(s, mask, base, at + step / 2u), right = curve_at(s, mask, base, end);
        scope_range r = {left, left};
        widen(&r, (scope_range){mid, mid});
        widen(&r, (scope_range){right, right});
        for (uint32_t i = (at >> 16) + 1u; i <= end >> 16; i++) {
            uint16_t v = (uint16_t)(s[(base + i) & mask] * SCOPE_SUB);
            widen(&r, (scope_range){v, v});
        }
        p->col[k] = r;
        left = right;
        at = end;
    }
}

typedef struct { const scope_range *bin; uint32_t mask, span; } scope_level;
static scope_level level_for(const scope_history *h, unsigned t_step) {
    if (t_step <= 4) return (scope_level){0, SCOPE_RAW_LEN - 1u, 1};
    if (t_step <= 6) return (scope_level){h->by5, SCOPE_MID_LEN - 1u, 5};
    if (t_step <= 8) return (scope_level){h->by25, SCOPE_MID_LEN - 1u, 25};
    if (t_step <= 10) return (scope_level){h->by125, SCOPE_ROLL_LEN - 1u, 125};
    return (scope_level){h->by625, SCOPE_ROLL_LEN - 1u, 625};
}
/* Many samples per column. Column k takes the bins from first + (rest + k * bins) / 320 on. */
SCOPE_HOT static void build_bins(scope_picture *p, const scope_history *h, scope_level l, uint32_t first, uint32_t rest,
                                 uint32_t bins) {
    uint32_t a = first + (rest + p->first_col * bins) / SCOPE_COLS;
    for (unsigned k = p->first_col; k < SCOPE_COLS; k++) {
        uint32_t b = first + (rest + (k + 1u) * bins) / SCOPE_COLS;
        scope_range r = nothing;
        if (l.bin) {
            for (; a != b; a++) widen(&r, l.bin[a & l.mask]);
        } else {
            for (; a != b; a++) {
                uint16_t v = h->raw[a & l.mask];
                widen(&r, (scope_range){v, v});
            }
        }
        p->col[k] = (scope_range){(uint16_t)(r.lo * SCOPE_SUB), (uint16_t)(r.hi * SCOPE_SUB)};
    }
}
SCOPE_HOT static void publish(scope_channel *c, scope_pic_kind kind, bool fast) {
    scope_picture *p = &c->out;
    p->kind = (uint8_t)kind;
    p->t_step = c->t_step;
    p->fast = fast;
    scope_range all = nothing;
    for (unsigned k = p->first_col; k < SCOPE_COLS; k++) widen(&all, p->col[k]);
    /* join neighbours, so that a steep edge is a line and not two dots */
    for (unsigned k = p->first_col + 1u; k < SCOPE_COLS; k++) {
        scope_range before = p->col[k - 1u], *r = &p->col[k];
        if (r->lo > before.hi) r->lo = before.hi;
        else if (r->hi < before.lo) r->hi = before.lo;
    }
    p->lo = all.lo;
    p->hi = all.hi;
    c->redraw = false;
    __atomic_store_n(&c->ready, true, __ATOMIC_RELEASE);
}
SCOPE_HOT static void build_window(scope_channel *c, scope_pic_kind kind, uint64_t from) {
    uint32_t width = width_of(c->t_step);
    c->out.first_col = 0;
    if (width < 4u * SCOPE_COLS) {
        build_curve(&c->out, c->hist.raw, SCOPE_RAW_LEN - 1u, from, width);
    } else {
        scope_level l = level_for(&c->hist, c->t_step);
        uint64_t bin = ((from >> 16) + (l.span + 1u) / 2u) / l.span;
        build_bins(&c->out, &c->hist, l, (uint32_t)bin, 0, width / l.span);
    }
    publish(c, kind, false);
}
/* Columns stand at fixed places in time, so a rolling picture moves by whole columns and does not flicker. */
SCOPE_HOT static void build_roll(const scope_engine *e, scope_channel *c) {
    scope_level l = level_for(&c->hist, c->t_step);
    uint32_t bins = width_of(c->t_step) / l.span;
    uint64_t end = e->now / l.span * SCOPE_COLS / bins;
    uint64_t oldest = (e->start / l.span * SCOPE_COLS + bins - 1u) / bins + SCOPE_COLS;
    c->out.first_col = end >= oldest ? 0 : oldest - end > SCOPE_COLS ? SCOPE_COLS : (uint16_t)(oldest - end);
    uint64_t scaled = end * bins;
    build_bins(&c->out, &c->hist, l, (uint32_t)(scaled / SCOPE_COLS) - bins, (uint32_t)(scaled % SCOPE_COLS), bins);
    publish(c, SCOPE_PIC_ROLL, false);
}

/* ---- one input ---- */

SCOPE_HOT static void hunt(const scope_engine *e, scope_channel *c, const uint16_t *v, unsigned n) {
    uint16_t before = c->before;
    uint32_t pre = width_of(c->t_step) * (ONE / 2u) / 5u;
    for (unsigned i = 0; i < n; i++) {
        uint16_t now = v[i];
        if (!c->armed) {
            if (now <= c->arm) c->armed = true;
        } else if (now >= c->level) {
            c->armed = false;
            uint64_t back = (uint64_t)crossing(c->level, before, now) + pre, at = (e->now + i) << 16;
            if (at >= ((e->clean + SETTLED) << 16) + back) {
                c->view = at - back;
                c->last_edge = e->now + i;
                c->capturing = true;
                return;
            }
        }
        before = now;
    }
}
SCOPE_HOT static void serve(scope_engine *e, unsigned row, const uint16_t *v, unsigned n) {
    scope_channel *c = &e->ch[row];
    uint64_t now = e->now + n;
    uint32_t width = width_of(c->t_step);
    bool busy = __atomic_load_n(&c->ready, __ATOMIC_ACQUIRE);
    if (is_roll(c->t_step)) return; /* built after the time has advanced */
    bool wanted = !is_fast(c->t_step) || now - c->last_burst_picture > FAST_FALLBACK;
    if (!c->capturing && !busy && wanted && !c->flat && !e->burst_due) hunt(e, c, v, n);
    else if (!c->capturing) c->armed = false;
    if (c->capturing) {
        if (!busy && now >= (c->view >> 16) + width + SETTLED) {
            c->capturing = false;
            build_window(c, SCOPE_PIC_TRIGGERED, c->view);
        } else if (!(c->redraw && !busy)) {
            return;
        }
    }
    if (__atomic_load_n(&c->ready, __ATOMIC_ACQUIRE)) return;
    bool lost = c->flat || now - c->last_edge > patience(c->t_step);
    if (!c->redraw && !(lost && wanted)) return;
    if (now < e->clean + width + 2u * SETTLED) return;
    /* the inputs are read one after the other: input n is a quarter sample later than input n - 1 */
    build_window(c, SCOPE_PIC_FREE, ((now - width - SETTLED) << 16) - row * (ONE / 4u));
}

/* ---- all inputs ---- */

void scope_engine_init(scope_engine *e, uint64_t start) {
    memset(e, 0, sizeof *e);
    e->now = e->start = e->clean = start;
    for (unsigned k = 0; k < SCOPE_KNOBS; k++) e->knob[k] = -1;
    for (unsigned row = 0; row < SCOPE_ROWS; row++) {
        scope_channel *c = &e->ch[row];
        history_init(&c->hist, start);
        for (unsigned i = 0; i < SCOPE_TRACK; i++) c->track[i] = nothing;
        c->sum_range = nothing;
        c->t_step = 4;
        c->flat = c->redraw = true;
        c->last_edge = c->last_burst_picture = start;
    }
}

#define BLOCK 160u
SCOPE_HOT static void push_part(scope_engine *e, const uint16_t *codes, unsigned n) {
    for (unsigned row = 0; row < SCOPE_ROWS; row++) {
        scope_channel *c = &e->ch[row];
        uint16_t v[BLOCK];
        scope_range r = nothing;
        uint32_t sum = 0, at = (uint32_t)e->now;
        for (unsigned i = 0; i < n; i++) {
            uint16_t code = codes[i * SCOPE_ROWS + row] & (SCOPE_CODES - 1u);
            uint16_t h = SCOPE_HEIGHT(code);
            sum += code;
            v[i] = h;
            if (h < r.lo) r.lo = h;
            if (h > r.hi) r.hi = h;
            push_sample(&c->hist, at + i, h);
        }
        track(c, r, n);
        serve(e, row, v, n);
        c->before = v[n - 1u];
        c->sum += sum;
        c->sum_n += n;
        widen(&c->sum_range, r);
        if (c->sum_n >= SCOPE_RATE / 2u) {
            scope_reading *m = &e->reading[row];
            m->mean_code = (float)c->sum / (float)c->sum_n;
            m->low_code = (uint16_t)(SCOPE_CODES - 1u - c->sum_range.hi);
            m->high_code = (uint16_t)(SCOPE_CODES - 1u - c->sum_range.lo);
            __atomic_store_n(&m->updates, m->updates + 1u, __ATOMIC_RELEASE);
            c->sum = c->sum_n = 0;
            c->sum_range = nothing;
        }
    }
    e->now += n;
    for (unsigned row = 0; row < SCOPE_ROWS; row++) {
        scope_channel *c = &e->ch[row];
        if (is_roll(c->t_step) && !__atomic_load_n(&c->ready, __ATOMIC_ACQUIRE)) build_roll(e, c);
    }
}
SCOPE_HOT void scope_push(scope_engine *e, const uint16_t *codes, unsigned n) {
    while (n) {
        unsigned part = n < BLOCK ? n : BLOCK;
        push_part(e, codes, part);
        codes += part * SCOPE_ROWS;
        n -= part;
    }
}

SCOPE_HOT void scope_push_gap(scope_engine *e, uint32_t n) {
    for (unsigned row = 0; row < SCOPE_ROWS; row++) {
        scope_channel *c = &e->ch[row];
        /* repeat what the last millisecond looked like, so that no hole shows in a rolling picture */
        scope_range r = c->hist.by125[(c->hist.bin[2] - 1u) % SCOPE_ROLL_LEN];
        if (e->now < e->start + 125u) r = (scope_range){c->before, c->before};
        for (uint32_t i = 0; i < n; i++) push_sample(&c->hist, (uint32_t)e->now + i, i & 1u ? r.hi : r.lo);
        c->armed = c->capturing = false;
    }
    e->now += n;
    e->clean = e->now;
    e->gaps++;
}

void scope_push_knob(scope_engine *e, unsigned knob, uint16_t code) {
    if (knob >= SCOPE_KNOBS) return;
    bool time = knob & 1u;
    unsigned step = scope_step_update(e->knob[knob], code, time ? SCOPE_T_STEPS : SCOPE_V_STEPS);
    e->knob[knob] = (int8_t)step;
    e->knob_code[knob] = code;
    scope_channel *c = &e->ch[knob / 2u];
    if (!time || step == c->t_step) return;
    c->t_step = (uint8_t)step;
    c->armed = c->capturing = false;
    c->redraw = true;
    c->last_edge = c->last_burst_picture = e->now;
}

int scope_burst_request(scope_engine *e) {
    uint32_t widest = 0;
    unsigned waiting = 0; /* fast rows whose last picture is on the screen already */
    bool rolling = false, capturing = false;
    for (unsigned row = 0; row < SCOPE_ROWS; row++) {
        const scope_channel *c = &e->ch[row];
        capturing |= c->capturing;
        if (is_fast(c->t_step)) waiting |= !__atomic_load_n(&c->ready, __ATOMIC_ACQUIRE) << row;
        else if (is_roll(c->t_step)) rolling = true;
        else if (width_of(c->t_step) > widest) widest = width_of(c->t_step);
    }
    e->burst_due = false;
    /* A picture of 100 ms or more would have to wait for too few undisturbed stretches, and the fast rows with it. */
    if (!waiting || widest >= 100u * SAMPLES_PER_MS) return -1;
    /* The other rows get an undisturbed stretch first, then every fast row has its turn. A rolling row bridges only
     * one burst well, and with longer stretches it loses fewer short peaks. */
    uint32_t rest = (rolling ? 30u : 2u) * SAMPLES_PER_MS;
    if (rest < widest + widest / 4u) rest = widest + widest / 4u;
    if (e->now - e->clean >= rest) e->served = 0;
    else if (rolling || !e->served || !(waiting & ~(unsigned)e->served)) return -1;
    e->burst_due = true; /* start no new picture until the burst is over */
    if (capturing) return -1;
    waiting &= ~(unsigned)e->served;
    for (unsigned i = 0; i < SCOPE_ROWS; i++) {
        unsigned row = (e->next_burst + i) % SCOPE_ROWS;
        if (!(waiting >> row & 1u)) continue;
        e->next_burst = (uint8_t)((row + 1u) % SCOPE_ROWS);
        e->served |= (uint8_t)(1u << row);
        return (int)row;
    }
    return -1;
}

SCOPE_HOT void scope_push_burst(scope_engine *e, unsigned row, const uint16_t *codes, unsigned n) {
    static uint16_t v[SCOPE_BURST_LEN];
    scope_channel *c = &e->ch[row];
    e->bursts++;
    e->burst_due = false;
    if (n > SCOPE_BURST_LEN) n = SCOPE_BURST_LEN;
    uint32_t width = width_of(c->t_step) * SCOPE_BURST_FACTOR;
    if (!is_fast(c->t_step) || n < width + 2u * MARGIN || __atomic_load_n(&c->ready, __ATOMIC_ACQUIRE)) return;
    scope_range r = nothing;
    for (unsigned i = 0; i < n; i++) {
        v[i] = SCOPE_HEIGHT(codes[i] & (SCOPE_CODES - 1u));
        widen(&r, (scope_range){v[i], v[i]});
    }
    track(c, r, n / SCOPE_BURST_FACTOR);
    uint64_t from = ONE;
    scope_pic_kind kind = SCOPE_PIC_FREE;
    if (!c->flat) {
        uint32_t pre = width * (ONE / 2u) / 5u;
        bool armed = false;
        for (unsigned i = 0; i < n && kind == SCOPE_PIC_FREE; i++) {
            if (!armed) {
                armed = v[i] <= c->arm;
            } else if (v[i] >= c->level) {
                armed = false;
                uint64_t back = (uint64_t)crossing(c->level, v[i - 1u], v[i]) + pre, at = (uint64_t)i << 16;
                if (at < back + ONE) continue;
                if (((at - back) >> 16) + width + MARGIN > n) break;
                from = at - back;
                kind = SCOPE_PIC_TRIGGERED;
            }
        }
        if (kind == SCOPE_PIC_FREE) return; /* no edge in 2.8 ms: the normal samples will find a rarer one */
    }
    c->last_burst_picture = c->last_edge = e->now;
    c->out.first_col = 0;
    build_curve(&c->out, v, 0xFFFFFFFFu, from, width);
    publish(c, kind, true);
}

bool scope_take_picture(scope_engine *e, unsigned row, scope_picture *to) {
    scope_channel *c = &e->ch[row];
    if (!__atomic_load_n(&c->ready, __ATOMIC_ACQUIRE)) return false;
    memcpy(to, &c->out, sizeof *to);
    __atomic_store_n(&c->ready, false, __ATOMIC_RELEASE);
    return true;
}
