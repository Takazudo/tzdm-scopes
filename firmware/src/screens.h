#ifndef SCREENS_H
#define SCREENS_H
#include "scope_draw.h"

void screens_init(bool flip);   /* takes about 0.3 s; the light stays off */
void screens_send(const scope_frame *f); /* returns at once; f must stay unchanged until screens_busy is false */
bool screens_busy(void);
void screens_light(unsigned percent);
void screens_direction(bool flip);
uint32_t screens_clock_khz(void);
#endif
