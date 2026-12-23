/* Two sectors near the end of the flash. The older copy is always the one that is erased and written. */
#include "store.h"
#include "hardware/flash.h"
#include "pico/flash.h"
#include "pico/stdlib.h"
#include <string.h>

#define SLOTS 2
#define OFFSET(slot) (PICO_FLASH_SIZE_BYTES - (3u - (slot)) * FLASH_SECTOR_SIZE)
_Static_assert(sizeof(scope_record) <= FLASH_PAGE_SIZE, "the record needs one page");

static const scope_record *slot_at(int slot) {
    /* past the cache, so that a check after writing sees the flash itself */
    return (const scope_record *)(XIP_NOCACHE_NOALLOC_BASE + OFFSET((unsigned)slot));
}
static int newest(void) {
    static scope_record copy[SLOTS];
    const scope_record *list[SLOTS];
    for (int i = 0; i < SLOTS; i++) {
        memcpy(&copy[i], slot_at(i), sizeof copy[i]);
        list[i] = &copy[i];
    }
    return scope_record_newest(list, SLOTS);
}
bool store_load(scope_record *r) {
    int slot = newest();
    if (slot < 0) {
        scope_record_defaults(r);
        return false;
    }
    memcpy(r, slot_at(slot), sizeof *r);
    return true;
}

static uint8_t page[FLASH_PAGE_SIZE];
static void __not_in_flash_func(write)(void *offset) {
    flash_range_erase((uint32_t)(uintptr_t)offset, FLASH_SECTOR_SIZE);
    flash_range_program((uint32_t)(uintptr_t)offset, page, FLASH_PAGE_SIZE);
}
bool store_save(scope_record *r) {
    int now = newest(), to = now < 0 ? 0 : (now + 1) % SLOTS;
    scope_record_seal(r, now < 0 ? 1u : slot_at(now)->sequence + 1u);
    if (!scope_record_valid(r)) return false;
    memset(page, 0xFF, sizeof page);
    memcpy(page, r, sizeof *r);
    if (flash_safe_execute(write, (void *)(uintptr_t)OFFSET((unsigned)to), 1000) != PICO_OK) return false;
    return !memcmp(slot_at(to), r, sizeof *r);
}
