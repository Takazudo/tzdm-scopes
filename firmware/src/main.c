/* tzdm-scopes. Core 1 samples and builds pictures (acquire.c, scope_engine.c). Core 0 draws them, feeds the screens
 * and answers on USB. */
#include "acquire.h"
#include "scope_draw.h"
#include "screens.h"
#include "store.h"
#include "hardware/clocks.h"
#include "hardware/watchdog.h"
#include "pico/bootrom.h"
#include "pico/multicore.h"
#include "pico/stdlib.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define WATCHDOG_MS 3000u /* writing the calibration may take 0.5 s */
#define LIGHT_PERCENT 100u
#define SLOWEST_BEAT_US 1500000u

static scope_engine engine;
static scope_frame frames[2];
static scope_picture shown[SCOPE_ROWS];
static scope_record settings;
static bool stored, self_test, unsaved, turn_screens;
static unsigned light = LIGHT_PERCENT;
static uint32_t frame_count, frame_us, draw_us;

static void core1_main(void) { acquire_run(&engine); }

/* ---- USB ---- */

static void banner(void) {
    printf("\ntzdm-scopes firmware %s (%s)\ncalibration: %s%s. Type help.\n", SCOPE_VERSION, SCOPE_COMMIT,
           stored ? "from flash" : "nominal values", watchdog_enable_caused_reboot() ? "; restarted by the watchdog" : "");
}
static void help(void) {
    puts("help            this list\n"
         "version         version and commit\n"
         "status          speed, load, lost samples\n"
         "raw             code and volts of the four inputs, average of 0.5 s\n"
         "knobs           code and step of the eight knobs\n"
         "test on|off     colour bars, knobs and inputs on the screens\n"
         "zero 1-4|all    nothing plugged in: this is 0 V\n"
         "gain 1-4 VOLTS  this voltage is at IN now, for example: gain 1 5.000\n"
         "cal             show the calibration\n"
         "save            keep calibration and flip over power off\n"
         "reset           back to nominal values, not saved yet\n"
         "flip            turn all pictures by half a turn\n"
         "light 0-100     brightness in percent, not kept\n"
         "boot            wait for new firmware as a USB drive");
}
static void show_calibration(void) {
    scope_cal n = scope_cal_nominal();
    for (unsigned i = 0; i < SCOPE_ROWS; i++) {
        scope_cal c = settings.cal[i];
        printf("%u: 0 V at code %.2f (nominal %.0f), %.5f mV per code (%+.2f %%)\n", i + 1, (double)c.zero_code,
               (double)n.zero_code, (double)(c.volts_per_code * 1000), (double)((c.volts_per_code / n.volts_per_code - 1) * 100));
    }
    printf("flip %s; %s\n", settings.flags & SCOPE_FLAG_FLIP ? "on" : "off", unsaved ? "NOT SAVED" : stored ? "saved" : "nominal");
}
static void show_raw(void) {
    for (unsigned i = 0; i < SCOPE_ROWS; i++) {
        scope_reading r = engine.reading[i];
        printf("%u: code %8.2f (%u to %u)  %+8.4f V\n", i + 1, (double)r.mean_code, r.low_code, r.high_code,
               (double)scope_cal_volts(settings.cal[i], r.mean_code));
    }
}
/* A reading that began after the command: the second one from now. */
static bool fresh_reading(unsigned row, float *code) {
    uint32_t from = __atomic_load_n(&engine.reading[row].updates, __ATOMIC_ACQUIRE);
    absolute_time_t end = make_timeout_time_ms(1800);
    while (__atomic_load_n(&engine.reading[row].updates, __ATOMIC_ACQUIRE) - from < 2u) {
        if (time_reached(end)) return false;
        sleep_ms(1);
    }
    *code = engine.reading[row].mean_code;
    return true;
}
static void set_zero(const char *which) {
    bool all = which && !strcmp(which, "all");
    int row = which ? atoi(which) : 0;
    if (!all && (row < 1 || row > SCOPE_ROWS)) { puts("which input? zero 1 to 4, or zero all"); return; }
    for (unsigned i = 0; i < SCOPE_ROWS; i++) {
        float code = 0;
        if (!all && i + 1 != (unsigned)row) continue;
        watchdog_update();
        if (fresh_reading(i, &code) && scope_cal_set_zero(&settings.cal[i], code)) unsaved = true;
        else printf("%u: refused, code %.1f is too far from the nominal zero. Is something plugged in?\n", i + 1, (double)code);
    }
    show_calibration();
}
static void set_gain(const char *which, const char *volts) {
    int row = which ? atoi(which) : 0;
    char *end = NULL;
    float v = volts ? strtof(volts, &end) : 0, code = 0;
    if (row < 1 || row > SCOPE_ROWS || !volts || end == volts || *end) { puts("for example: gain 1 5.000"); return; }
    if (fresh_reading((unsigned)row - 1, &code) && scope_cal_set_gain(&settings.cal[row - 1], code, v)) unsaved = true;
    else printf("refused: code %.1f does not fit %.3f V. Use 2 to 12 V of either sign, after zero.\n", (double)code, (double)v);
    show_calibration();
}
static void status(void) {
    acquire_stats a = acquire_get_stats();
    printf("%u MHz, screen clock %u kHz, %.1f pictures per second, drawing %u us\n",
           (unsigned)(clock_get_hz(clk_sys) / 1000000u), (unsigned)screens_clock_khz(),
           frame_us ? 1e6 / (double)frame_us : 0, (unsigned)draw_us);
    printf("blocks %u, load of core 1 %.1f %%, longest %u us of 1034\n", (unsigned)a.blocks,
           a.blocks ? (double)a.busy_us / a.blocks / 10.34 : 0, (unsigned)a.worst_us);
    printf("late %u, converter overflows %u, fast captures %u\n", (unsigned)a.late, (unsigned)a.overflows, (unsigned)engine.bursts);
}
static void run_command(char *text) {
    char *word = strtok(text, " "), *a = strtok(NULL, " "), *b = strtok(NULL, " ");
    if (!word) return;
    if (!strcmp(word, "help")) help();
    else if (!strcmp(word, "version")) banner();
    else if (!strcmp(word, "status")) status();
    else if (!strcmp(word, "raw")) show_raw();
    else if (!strcmp(word, "knobs"))
        for (unsigned k = 0; k < SCOPE_KNOBS; k++)
            printf("%c %u: code %4u  %s\n", k & 1u ? 'T' : 'V', k / 2 + 1, engine.knob_code[k],
                   k & 1u ? scope_t_label(scope_t_step(&engine, k / 2)) : scope_v_label(scope_v_step(&engine, k / 2)) + 1);
    else if (!strcmp(word, "test")) self_test = !a || strcmp(a, "off");
    else if (!strcmp(word, "zero")) set_zero(a);
    else if (!strcmp(word, "gain")) set_gain(a, b);
    else if (!strcmp(word, "cal")) show_calibration();
    else if (!strcmp(word, "save")) {
        watchdog_update();
        if (store_save(&settings)) { stored = true; unsaved = false; puts("saved"); }
        else puts("FAILED: not saved");
    } else if (!strcmp(word, "reset")) {
        uint32_t flags = settings.flags;
        scope_record_defaults(&settings);
        settings.flags = flags;
        unsaved = true;
        show_calibration();
    } else if (!strcmp(word, "flip")) {
        settings.flags ^= SCOPE_FLAG_FLIP;
        unsaved = turn_screens = true;
    } else if (!strcmp(word, "light") && a) {
        int percent = atoi(a);
        light = percent < 0 ? 0 : percent > 100 ? 100 : (unsigned)percent;
        screens_light(light);
    } else if (!strcmp(word, "boot")) {
        screens_light(0);
        reset_usb_boot(0, 0);
    } else puts("unknown command, type help");
}
static void poll_usb(void) {
    static char line[48];
    static unsigned n;
    static bool connected;
    bool now = stdio_usb_connected();
    if (now && !connected) banner();
    connected = now;
    for (int c; (c = getchar_timeout_us(0)) >= 0;) {
        if (c == '\r' || c == '\n') {
            line[n] = 0;
            n = 0;
            run_command(line);
        } else if (n < sizeof line - 1) {
            line[n++] = (char)c;
        }
    }
}

/* ---- pictures ---- */

static void draw(scope_frame *f) {
    uint32_t from = time_us_32();
    for (unsigned row = 0; row < SCOPE_ROWS; row++) scope_take_picture(&engine, row, &shown[row]);
    if (self_test) {
        for (unsigned row = 0; row < SCOPE_ROWS; row++) {
            char text[3][24];
            float code = engine.reading[row].mean_code;
            snprintf(text[0], sizeof text[0], "Screen %u", row + 1);
            snprintf(text[1], sizeof text[1], "V %u   T %u", engine.knob_code[2 * row], engine.knob_code[2 * row + 1]);
            snprintf(text[2], sizeof text[2], "in %.0f   %.2f V", (double)code, (double)scope_cal_volts(settings.cal[row], code));
            const char *const lines[3] = {text[0], text[1], text[2]};
            scope_draw_test(f, row, lines);
        }
    } else {
        scope_draw_background(f);
        for (unsigned row = 0; row < SCOPE_ROWS; row++)
            scope_draw_row(f, row, &shown[row], scope_v_step(&engine, row), scope_t_step(&engine, row), settings.cal[row]);
    }
    draw_us = time_us_32() - from;
}

int main(void) {
    stored = store_load(&settings);
    screens_init(settings.flags & SCOPE_FLAG_FLIP); /* first the light: off */
    stdio_init_all();
    scope_engine_init(&engine, 0);
    multicore_launch_core1(core1_main);
    watchdog_enable(WATCHDOG_MS, true);

    uint32_t beats = 0, beat_us = time_us_32(), sent_us = 0;
    for (unsigned back = 0;; back ^= 1u) {
        draw(&frames[back]);
        while (screens_busy()) poll_usb(); /* the other frame is still on its way */
        poll_usb();
        if (frame_count == 1) screens_light(light); /* the first picture has replaced the random dots */
        if (turn_screens) {
            turn_screens = false;
            screens_direction(settings.flags & SCOPE_FLAG_FLIP);
        }
        screens_send(&frames[back]);
        uint32_t now = time_us_32();
        frame_us = now - sent_us;
        sent_us = now;
        frame_count++;
        /* fed only while both cores do their work */
        if (acquire_beats() != beats) {
            beats = acquire_beats();
            beat_us = now;
        }
        if (now - beat_us < SLOWEST_BEAT_US) watchdog_update();
    }
}
