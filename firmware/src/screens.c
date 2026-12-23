#include "screens.h"
#include "scope_board.h"
#include "hardware/clocks.h"
#include "hardware/dma.h"
#include "hardware/gpio.h"
#include "hardware/pio.h"
#include "hardware/pwm.h"
#include "pico/stdlib.h"
#include "screens.pio.h"

#define PIO pio0
#define COLUMNS_AT_ONCE 4u
#define WORDS (COLUMNS_AT_ONCE * SCOPE_H * 2u)

static scope_wire wire;
static uint32_t part[2][WORDS];
static unsigned machine;
static int dma;
static const scope_frame *volatile sending;
static volatile unsigned next_column, parts_ready, parts_sent;
static uint32_t clock_khz;

static void __not_in_flash_func(prepare)(void) {
    unsigned x = next_column;
    if (x >= SCOPE_W) return;
    scope_wire_dots(&wire, sending->dot[x], COLUMNS_AT_ONCE * SCOPE_H, part[parts_ready & 1u]);
    next_column = x + COLUMNS_AT_ONCE;
    parts_ready++;
}
static void __not_in_flash_func(start_part)(void) {
    dma_channel_set_read_addr((uint)dma, part[parts_sent & 1u], true);
}
static void __not_in_flash_func(part_done)(void) {
    dma_channel_acknowledge_irq0((uint)dma);
    parts_sent++;
    if (parts_sent == parts_ready) {
        sending = NULL;
        return;
    }
    start_part();
    prepare(); /* the buffer that has just been sent is free */
}

static void wait_idle(void) {
    /* All bits have left when the program waits for data again. It must have fetched the last word before we ask. */
    while (!pio_sm_is_tx_fifo_empty(PIO, machine)) tight_loop_contents();
    PIO->fdebug = 1u << (PIO_FDEBUG_TXSTALL_LSB + machine);
    while (!(PIO->fdebug & 1u << (PIO_FDEBUG_TXSTALL_LSB + machine))) tight_loop_contents();
}
static void byte(bool data, uint8_t value) {
    gpio_put(SCOPE_PIN_SCREEN_RS, data);
    pio_sm_put_blocking(PIO, machine, scope_wire_byte(value));
    wait_idle();
}
static void command(uint8_t code, const uint8_t *data, unsigned n) {
    gpio_put(SCOPE_PIN_SCREEN_CS, 0);
    byte(false, code);
    while (n--) byte(true, *data++);
    gpio_put(SCOPE_PIN_SCREEN_CS, 1);
}
static void window(void) {
    const uint8_t columns[4] = {0, SCOPE_SCREEN_FIRST_COLUMN, 0, SCOPE_SCREEN_FIRST_COLUMN + SCOPE_H - 1};
    const uint8_t lines[4] = {0, 0, (SCOPE_W - 1) >> 8, (SCOPE_W - 1) & 0xFF};
    command(0x2A, columns, 4);
    command(0x2B, lines, 4);
}

void screens_direction(bool flip) {
    const uint8_t value = scope_screen_direction(flip);
    wait_idle(); /* the last bits of a frame are still leaving when screens_busy() ends */
    command(0x36, &value, 1);
}

void screens_init(bool flip) {
    /* light off before anything else */
    uint slice = pwm_gpio_to_slice_num(SCOPE_PIN_BACKLIGHT);
    pwm_config p = pwm_get_default_config();
    pwm_config_set_wrap(&p, clock_get_hz(clk_sys) / 25000u - 1u); /* 25 kHz, above hearing */
    pwm_init(slice, &p, true);
    pwm_set_gpio_level(SCOPE_PIN_BACKLIGHT, 0);
    gpio_set_function(SCOPE_PIN_BACKLIGHT, GPIO_FUNC_PWM);

    gpio_init(SCOPE_PIN_SCREEN_CS);
    gpio_init(SCOPE_PIN_SCREEN_RS);
    gpio_init(SCOPE_PIN_SCREEN_RESET);
    gpio_put(SCOPE_PIN_SCREEN_CS, 1);
    gpio_put(SCOPE_PIN_SCREEN_RESET, 0);
    gpio_set_dir(SCOPE_PIN_SCREEN_CS, true);
    gpio_set_dir(SCOPE_PIN_SCREEN_RS, true);
    gpio_set_dir(SCOPE_PIN_SCREEN_RESET, true);

    machine = (unsigned)pio_claim_unused_sm(PIO, true);
    uint offset = pio_add_program(PIO, &screens_program);
    pio_sm_config c = screens_program_get_default_config(offset);
    sm_config_set_out_pins(&c, SCOPE_PIN_SCREEN_SDA_1, 4);
    sm_config_set_sideset_pins(&c, SCOPE_PIN_SCREEN_SCL);
    sm_config_set_out_shift(&c, false, true, 32);
    sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_TX);
    uint32_t sys_khz = clock_get_hz(clk_sys) / 1000u;
    uint32_t divider = (sys_khz + 2u * SCOPE_SCREEN_KHZ - 1u) / (2u * SCOPE_SCREEN_KHZ); /* rounded to the slow side */
    clock_khz = sys_khz / (2u * divider);
    hard_assert(clock_khz <= SCOPE_SCREEN_MAX_KHZ);
    sm_config_set_clkdiv_int_frac8(&c, divider, 0);
    for (uint i = 0; i < 4; i++) pio_gpio_init(PIO, SCOPE_PIN_SCREEN_SDA_1 + i);
    pio_gpio_init(PIO, SCOPE_PIN_SCREEN_SCL);
    pio_sm_set_consecutive_pindirs(PIO, machine, SCOPE_PIN_SCREEN_SDA_1, 4, true);
    pio_sm_set_consecutive_pindirs(PIO, machine, SCOPE_PIN_SCREEN_SCL, 1, true);
    pio_sm_init(PIO, machine, offset, &c);
    pio_sm_set_enabled(PIO, machine, true);

    dma = dma_claim_unused_channel(true);
    dma_channel_config d = dma_channel_get_default_config((uint)dma);
    channel_config_set_dreq(&d, pio_get_dreq(PIO, machine, true));
    dma_channel_configure((uint)dma, &d, &PIO->txf[machine], NULL, WORDS, false);
    dma_channel_set_irq0_enabled((uint)dma, true);
    irq_set_exclusive_handler(DMA_IRQ_0, part_done);
    irq_set_enabled(DMA_IRQ_0, true);

    scope_wire_init(&wire);
    sleep_ms(10);
    gpio_put(SCOPE_PIN_SCREEN_RESET, 1);
    sleep_ms(120);
    command(0x11, NULL, 0); /* sleep out */
    sleep_ms(120);
    for (const uint8_t *s = scope_screen_setup; *s != 0xFF; s += 2 + s[1]) command(s[0], s + 2, s[1]);
    screens_direction(flip);
    window();
    command(0x29, NULL, 0); /* display on; its memory holds random dots until the first frame, so the light stays off */
}

void screens_send(const scope_frame *f) {
    while (screens_busy()) tight_loop_contents();
    wait_idle(); /* the last bits of the frame before */
    gpio_put(SCOPE_PIN_SCREEN_CS, 1);
    gpio_put(SCOPE_PIN_SCREEN_CS, 0);
    byte(false, 0x2C);
    gpio_put(SCOPE_PIN_SCREEN_RS, 1);
    next_column = parts_ready = parts_sent = 0;
    sending = f;
    prepare();
    prepare();
    start_part();
}
bool screens_busy(void) { return sending != NULL; }

void screens_light(unsigned percent) {
    if (percent > 100) percent = 100;
    pwm_set_gpio_level(SCOPE_PIN_BACKLIGHT, (uint16_t)(clock_get_hz(clk_sys) / 25000u * percent / 100u));
}
uint32_t screens_clock_khz(void) { return clock_khz; }
