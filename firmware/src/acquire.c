/* Sampling. The converter runs without a pause at 500,000 conversions per second and takes the four inputs in turn.
 * After every 128 turns it also reads one knob, and the multiplexer moves on to the next knob. No processor is in the
 * loop: a list of DMA steps moves the samples and changes the list of inputs.
 *
 *   step 1  512 samples: inputs 1 2 3 4, 128 times
 *   step 2  adds the knob input to the round
 *   step 3  5 samples: inputs 1 2 3 4 and the knob
 *   step 4  takes the knob input out again, and reports the block
 * One more step at the end of the list sends the DMA back to its start.
 *
 * Steps 2 and 4 come right after the last sample of the step before. The converter is then busy with input 1 for
 * 2 us more, so the change always takes effect in the round that follows. */
#include "acquire.h"
#include "scope_board.h"
#include "hardware/adc.h"
#include "hardware/dma.h"
#include "hardware/gpio.h"
#include "hardware/irq.h"
#include "hardware/sync.h"
#include "hardware/timer.h"
#include "pico/flash.h"
#include "pico/stdlib.h"

#define TURNS 129u
#define SAMPLES (TURNS * SCOPE_ROWS)
#define BLOCKS 8u /* 8 ms of samples may wait */
#define BLOCK_US ((SAMPLES + 1u) * 2u)
#define KNOB_BIT (1u << (ADC_CS_RROBIN_LSB + 4))
#define SIGNAL_BITS (0xFu << ADC_CS_RROBIN_LSB)

typedef struct { const volatile void *from; volatile void *to; uint32_t count, control; } step;

static uint16_t block[BLOCKS][SAMPLES + 1u]; /* the knob comes last */
static uint16_t burst[SCOPE_BURST_LEN];
static step steps[BLOCKS * 4 + 1];
static const uint32_t knob_bit = KNOB_BIT;
static const step *const first_step = steps;
static uint samples_dma, steps_dma;
static volatile uint32_t taken;            /* blocks finished by the DMA */
static volatile uint32_t taken_us[BLOCKS]; /* and when */
static volatile uint8_t knob_of[BLOCKS];
static uint32_t used;
static volatile bool slipped; /* a report was missed, so the count no longer fits the DMA */
static volatile acquire_stats stats;
static volatile uint32_t beats;

static void select_knob(unsigned k) {
    gpio_put_masked64(7ull << SCOPE_PIN_MUX_SELECT_0, (uint64_t)k << SCOPE_PIN_MUX_SELECT_0);
}
static void __not_in_flash_func(block_done)(void) {
    dma_channel_acknowledge_irq1(samples_dma);
    uint32_t n = taken;
    taken_us[n % BLOCKS] = timer_hw->timerawl;
    unsigned at = (dma_hw->ch[steps_dma].read_addr - (uintptr_t)steps) / sizeof(step) / 4u;
    if (at % BLOCKS != (n + 1u) % BLOCKS) slipped = true;
    unsigned knob = (knob_of[n % BLOCKS] + 1u) % SCOPE_KNOBS;
    knob_of[(n + 1u) % BLOCKS] = (uint8_t)knob;
    gpio_put_masked64(7ull << SCOPE_PIN_MUX_SELECT_0, (uint64_t)knob << SCOPE_PIN_MUX_SELECT_0);
    taken = n + 1u;
}

static void prepare_steps(void) {
    dma_channel_config c = dma_channel_get_default_config(samples_dma);
    channel_config_set_chain_to(&c, steps_dma);
    channel_config_set_irq_quiet(&c, true);
    channel_config_set_high_priority(&c, true);
    dma_channel_config sample = c, change = c;
    channel_config_set_transfer_data_size(&sample, DMA_SIZE_16);
    channel_config_set_read_increment(&sample, false);
    channel_config_set_write_increment(&sample, true);
    channel_config_set_dreq(&sample, DREQ_ADC);
    channel_config_set_read_increment(&change, false);
    dma_channel_config last = change;
    channel_config_set_irq_quiet(&last, false);
    for (unsigned b = 0; b < BLOCKS; b++) {
        step *list = steps + 4u * b;
        list[0] = (step){&adc_hw->fifo, block[b], SAMPLES - SCOPE_ROWS, channel_config_get_ctrl_value(&sample)};
        list[1] = (step){&knob_bit, hw_set_alias(&adc_hw->cs), 1, channel_config_get_ctrl_value(&change)};
        list[2] = (step){&adc_hw->fifo, block[b] + SAMPLES - SCOPE_ROWS, SCOPE_ROWS + 1u, channel_config_get_ctrl_value(&sample)};
        list[3] = (step){&knob_bit, hw_clear_alias(&adc_hw->cs), 1, channel_config_get_ctrl_value(&last)};
    }
    steps[BLOCKS * 4u] = (step){&first_step, &dma_hw->ch[steps_dma].read_addr, 1, channel_config_get_ctrl_value(&change)};
    dma_channel_config s = dma_channel_get_default_config(steps_dma);
    channel_config_set_read_increment(&s, true);
    channel_config_set_write_increment(&s, true);
    channel_config_set_ring(&s, true, 4); /* the four registers of the other channel */
    channel_config_set_high_priority(&s, true);
    dma_channel_configure(steps_dma, &s, &dma_hw->ch[samples_dma].read_addr, steps, 4, false);
}

static void __not_in_flash_func(converter_stop)(void) {
    adc_run(false);
    while (!(adc_hw->cs & ADC_CS_READY_BITS)) tight_loop_contents();
}
static void __not_in_flash_func(converter_ready)(uint32_t inputs) { /* first input is number 1 or the only one */
    adc_fifo_drain();
    hw_set_bits(&adc_hw->fcs, ADC_FCS_OVER_BITS | ADC_FCS_UNDER_BITS);
    adc_hw->cs = ADC_CS_EN_BITS | inputs;
}
static void __not_in_flash_func(turns_start)(void) {
    converter_ready(SIGNAL_BITS);
    uint32_t n = taken;
    used = n; /* what was finished but not used until now is part of the gap */
    unsigned knob = knob_of[n % BLOCKS];
    select_knob(knob);
    slipped = false;
    dma_channel_set_write_addr(steps_dma, &dma_hw->ch[samples_dma].read_addr, false);
    dma_channel_set_read_addr(steps_dma, steps + 4u * (n % BLOCKS), true);
    adc_run(true);
}
static void __not_in_flash_func(turns_stop)(void) {
    /* RP2350-E5: a channel that may still be started by another must be disabled before both are aborted */
    hw_clear_bits(&dma_hw->ch[steps_dma].al1_ctrl, DMA_CH0_CTRL_TRIG_EN_BITS);
    hw_clear_bits(&dma_hw->ch[samples_dma].al1_ctrl, DMA_CH0_CTRL_TRIG_EN_BITS);
    uint32_t both = 1u << steps_dma | 1u << samples_dma;
    dma_hw->abort = both;
    while (dma_hw->abort & both) tight_loop_contents();
    converter_stop();
    dma_channel_acknowledge_irq1(samples_dma);
    irq_clear(DMA_IRQ_1);
    hw_set_bits(&dma_hw->ch[steps_dma].al1_ctrl, DMA_CH0_CTRL_TRIG_EN_BITS);
}
static bool __not_in_flash_func(take_burst)(unsigned row) {
    converter_ready(row << ADC_CS_AINSEL_LSB);
    dma_channel_config c = dma_channel_get_default_config(samples_dma);
    channel_config_set_transfer_data_size(&c, DMA_SIZE_16);
    channel_config_set_read_increment(&c, false);
    channel_config_set_write_increment(&c, true);
    channel_config_set_dreq(&c, DREQ_ADC);
    channel_config_set_irq_quiet(&c, true);
    dma_channel_configure(samples_dma, &c, burst, &adc_hw->fifo, SCOPE_BURST_LEN, true);
    uint32_t from = timer_hw->timerawl;
    adc_run(true);
    while (dma_channel_is_busy(samples_dma) && timer_hw->timerawl - from < 2u * SCOPE_BURST_LEN + 100u) tight_loop_contents();
    bool whole = !dma_channel_is_busy(samples_dma) && !(adc_hw->fcs & ADC_FCS_OVER_BITS);
    if (!whole) dma_channel_abort(samples_dma);
    converter_stop();
    return whole;
}

/* Samples per input that were not taken since the end of the last block that was used. */
static uint32_t missing(uint32_t since_us) { return (timer_hw->timerawl - since_us + 4u) / 8u; }

void acquire_run(scope_engine *e) {
    flash_safe_execute_core_init(); /* the other core stops this one while it writes the calibration */
    for (uint i = 0; i < 3; i++) {
        gpio_init(SCOPE_PIN_MUX_SELECT_0 + i);
        gpio_set_dir(SCOPE_PIN_MUX_SELECT_0 + i, true);
    }
    adc_init();
    for (uint pin = SCOPE_PIN_SIGNAL_1; pin <= SCOPE_PIN_KNOB; pin++) adc_gpio_init(pin);
    adc_fifo_setup(true, true, 1, false, false);
    adc_set_clkdiv(0);
    samples_dma = (uint)dma_claim_unused_channel(true);
    steps_dma = (uint)dma_claim_unused_channel(true);
    prepare_steps();
    irq_set_exclusive_handler(DMA_IRQ_1, block_done);
    dma_channel_set_irq1_enabled(samples_dma, true);
    irq_set_enabled(DMA_IRQ_1, true); /* on this core */

    select_knob(0);
    sleep_us(2 * SCOPE_KNOB_SETTLE_US);
    uint32_t last_us = timer_hw->timerawl;
    turns_start();
    for (;;) {
        uint32_t waiting = taken - used, since = timer_hw->timerawl - last_us;
        bool overflow = adc_hw->fcs & ADC_FCS_OVER_BITS;
        /* Too late: the DMA may already write into the oldest block. Also after a pause for writing to flash. */
        if (waiting >= BLOCKS - 1u || overflow || slipped || since > (BLOCKS - 1u) * BLOCK_US) {
            if (overflow) stats.overflows++;
            else stats.late++;
            turns_stop();
            uint32_t lost = missing(last_us);
            turns_start();
            last_us = timer_hw->timerawl;
            scope_push_gap(e, lost);
            continue;
        }
        if (!waiting) {
            __wfe(); /* the interrupt wakes it */
            continue;
        }
        uint32_t n = used % BLOCKS, from = timer_hw->timerawl;
        last_us = taken_us[n];
        scope_push(e, block[n], TURNS);
        scope_push_knob(e, knob_of[n], block[n][SAMPLES] & (SCOPE_CODES - 1u));
        used++;
        beats++;
        stats.blocks++;
        uint32_t spent = timer_hw->timerawl - from;
        stats.busy_us += spent;
        if (spent > stats.worst_us) stats.worst_us = spent;
        if (taken != used) continue; /* first work off what waits */
        int row = scope_burst_request(e);
        if (row < 0) continue;
        turns_stop();
        bool whole = take_burst((unsigned)row);
        uint32_t lost = missing(last_us);
        turns_start();
        last_us = timer_hw->timerawl;
        if (whole) scope_push_burst(e, (unsigned)row, burst, SCOPE_BURST_LEN);
        scope_push_gap(e, lost);
    }
}
uint32_t acquire_beats(void) { return beats; }
acquire_stats acquire_get_stats(void) { return stats; }
