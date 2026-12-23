/* Samples in, pictures out: history, trigger, roll, and the choice of when to sample one input fast.
 * Portable: no chip headers. One caller feeds samples and builds pictures; another may read them. */
#ifndef SCOPE_ENGINE_H
#define SCOPE_ENGINE_H
#include "scope_scale.h"

#define SCOPE_COLS 320
#define SCOPE_RATE 125000u       /* samples per second of each input, four inputs in turn */
#define SCOPE_BURST_FACTOR 4u    /* one input alone is sampled this much faster */
#define SCOPE_BURST_LEN 1400u    /* 2.8 ms: a 2 ms picture and 0.8 ms to find its edge; less than one column at 1 s */
#define SCOPE_FIRST_ROLL_STEP 9u /* 1 s */
#define SCOPE_LAST_BURST_STEP 1u /* 2 ms */

/* Heights are 4095 - code, so up is up. In pictures they are counted in eighths. */
#define SCOPE_SUB 8
#define SCOPE_HEIGHT(code) ((uint16_t)(SCOPE_CODES - 1 - (code)))

typedef struct { uint16_t lo, hi; } scope_range;

typedef enum { SCOPE_PIC_NONE, SCOPE_PIC_TRIGGERED, SCOPE_PIC_FREE, SCOPE_PIC_ROLL } scope_pic_kind;
typedef struct {
    uint8_t kind, t_step;
    bool fast;           /* drawn from 500 kS/s */
    uint16_t first_col;  /* columns before this one hold no data yet */
    uint16_t lo, hi;     /* over the whole picture */
    scope_range col[SCOPE_COLS];
} scope_picture;

/* Every level keeps lowest and highest value of 5 times as many samples as the level before. */
#define SCOPE_LEVELS 4
#define SCOPE_RAW_LEN 4096u
#define SCOPE_MID_LEN 4096u
#define SCOPE_ROLL_LEN 2048u
typedef struct {
    uint16_t raw[SCOPE_RAW_LEN];
    scope_range by5[SCOPE_MID_LEN], by25[SCOPE_MID_LEN], by125[SCOPE_ROLL_LEN], by625[SCOPE_ROLL_LEN];
    scope_range pending[SCOPE_LEVELS];
    uint32_t bin[SCOPE_LEVELS]; /* number of the bin being filled, counted from sample 0 */
    uint8_t fill[SCOPE_LEVELS];
} scope_history;

#define SCOPE_TRACK 8
typedef struct {
    scope_history hist;
    /* lowest and highest value of the recent past, for the trigger level */
    scope_range track[SCOPE_TRACK];
    uint8_t track_at;
    uint32_t track_fill;
    uint16_t level, arm; /* fire at level, after having been at or below arm */
    bool flat;
    bool armed, capturing;
    uint16_t before;
    uint64_t view;          /* left end of the captured picture, in 1/65536 sample */
    uint64_t last_edge, last_burst_picture;
    uint8_t t_step;
    bool redraw;            /* the T step has changed: show what is there at once */
    uint32_t sum, sum_n;    /* for the readings of the calibration */
    scope_range sum_range;
    bool ready;
    scope_picture out;
} scope_channel;

typedef struct {
    float mean_code;
    uint16_t low_code, high_code;
    uint32_t updates;
} scope_reading;

typedef struct {
    scope_channel ch[SCOPE_ROWS];
    uint64_t now;          /* samples per input since the start, with gaps counted */
    uint64_t start, clean; /* first sample ever, first sample after the last gap */
    int8_t knob[SCOPE_KNOBS];
    uint16_t knob_code[SCOPE_KNOBS];
    uint8_t next_burst, served; /* rows that had their burst since the last rest, one bit each */
    bool burst_due;
    scope_reading reading[SCOPE_ROWS];
    uint32_t gaps, bursts;
} scope_engine;

/* start must be a multiple of 625; anything but 0 is for tests. */
void scope_engine_init(scope_engine *e, uint64_t start);
/* Codes of inputs 1, 2, 3, 4, 1, 2, ... for n samples of each. */
void scope_push(scope_engine *e, const uint16_t *codes, unsigned n);
/* n samples of each input were not taken. Rolling pictures bridge the gap, triggered ones avoid it. */
void scope_push_gap(scope_engine *e, uint32_t n);
void scope_push_knob(scope_engine *e, unsigned knob, uint16_t code);
/* Input to sample alone now, or -1. The caller then pushes the burst and the gap it made, in this order. */
int scope_burst_request(scope_engine *e);
void scope_push_burst(scope_engine *e, unsigned ch, const uint16_t *codes, unsigned n);

static inline unsigned scope_v_step(const scope_engine *e, unsigned row) {
    int s = e->knob[2 * row];
    return s < 0 ? 2u : (unsigned)s;
}
static inline unsigned scope_t_step(const scope_engine *e, unsigned row) { return e->ch[row].t_step; }
/* Reader side: copies a new picture if there is one. Safe from the other processor core. */
bool scope_take_picture(scope_engine *e, unsigned row, scope_picture *to);
#endif
