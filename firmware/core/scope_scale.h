/* Steps, knob reading, calibration and its stored record. Portable: no chip headers. */
#ifndef SCOPE_SCALE_H
#define SCOPE_SCALE_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define SCOPE_ROWS 4
#define SCOPE_KNOBS (2 * SCOPE_ROWS)
#define SCOPE_V_STEPS 4
#define SCOPE_T_STEPS 13
#define SCOPE_CODES 4096
#define SCOPE_INPUT_LIMIT_V 12.0f

/* Half of the picture height in volts, and the whole picture width in milliseconds. */
extern const uint8_t scope_v_volts[SCOPE_V_STEPS];
extern const uint16_t scope_t_ms[SCOPE_T_STEPS];
const char *scope_v_label(unsigned step); /* '\x01' stands for the plus-minus sign */
const char *scope_t_label(unsigned step);

/* Equal parts of the knob travel. A step is left only when the knob is clearly past its border. */
unsigned scope_step_update(int previous, unsigned code, unsigned steps); /* previous < 0: no step yet */

/* The converter code falls when the jack voltage rises. */
typedef struct { float zero_code, volts_per_code; } scope_cal;
scope_cal scope_cal_nominal(void);
bool scope_cal_valid(scope_cal c);
float scope_cal_volts(scope_cal c, float code);
/* Both refuse values that no working input can give, and leave *c unchanged then. */
bool scope_cal_set_zero(scope_cal *c, float code);
bool scope_cal_set_gain(scope_cal *c, float code, float volts);

/* Record in flash. Two copies in turn, so a power cut during saving leaves the older one. */
typedef struct {
    uint32_t magic, version, sequence, flags;
    scope_cal cal[SCOPE_ROWS];
    uint32_t crc;
} scope_record;
#define SCOPE_FLAG_FLIP 1u /* screens fitted the other way round */
uint32_t scope_crc32(const void *data, size_t bytes);
void scope_record_seal(scope_record *r, uint32_t sequence);
bool scope_record_valid(const scope_record *r);
/* Index of the newest valid record, or -1. */
int scope_record_newest(const scope_record *const *slots, int count);
void scope_record_defaults(scope_record *r);
#endif
