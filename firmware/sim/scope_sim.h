/* The board without the board: test signals and a converter that follows the same schedule as src/acquire.c.
 * Used by the host tests, the reference pictures and the browser demo. Portable, needs no C library. */
#ifndef SCOPE_SIM_H
#define SCOPE_SIM_H
#include "scope_engine.h"

typedef enum {
    SIM_SAW, SIM_PULSE, SIM_SINE, SIM_FILTER, SIM_ENVELOPE, SIM_NOTE, SIM_LFO, SIM_STEPS, SIM_CLOCK, SIM_NOISE, SIM_NONE,
    SIM_SOURCES
} sim_source;
typedef float (*sim_function)(void *user, unsigned row, double seconds);

typedef struct {
    scope_engine *engine;
    uint8_t source[SCOPE_ROWS];
    sim_function custom; /* replaces the sources when set */
    void *user;
    float noise_codes;   /* highest error added to each sample */
    uint64_t ticks;      /* time in steps of 2 us, one conversion each */
    uint8_t knob;
    uint16_t knob_code[SCOPE_KNOBS];
    uint32_t random;
} scope_sim;

void sim_init(scope_sim *s, scope_engine *e);
void sim_set_step(scope_sim *s, unsigned knob, unsigned step); /* turns a knob to the middle of a step */
float sim_volts(unsigned source, double seconds);
void sim_run(scope_sim *s, double seconds);
#endif
