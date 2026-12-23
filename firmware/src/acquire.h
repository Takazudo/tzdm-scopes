#ifndef ACQUIRE_H
#define ACQUIRE_H
#include "scope_engine.h"

/* Runs on the second processor core and never returns. */
void acquire_run(scope_engine *e);
/* From the first core: */
uint32_t acquire_beats(void); /* grows while samples arrive; for the watchdog */
typedef struct { uint32_t blocks, late, overflows, busy_us, worst_us; } acquire_stats;
acquire_stats acquire_get_stats(void);
#endif
