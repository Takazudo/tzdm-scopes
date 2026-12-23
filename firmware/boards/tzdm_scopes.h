/* RP2354B on the tzdm-scopes board. Also read by the assembler: preprocessor lines only. */
#ifndef TZDM_SCOPES_BOARD_H
#define TZDM_SCOPES_BOARD_H

pico_board_cmake_set(PICO_PLATFORM, rp2350)

#define TZDM_SCOPES
#define PICO_RP2350A 0 /* the 80-pin chip */

/* 2 MB of flash inside the chip */
#define PICO_BOOT_STAGE2_CHOOSE_W25Q080 1
#define PICO_FLASH_SPI_CLKDIV 2
pico_board_cmake_set_default(PICO_FLASH_SIZE_BYTES, (2 * 1024 * 1024))
#define PICO_FLASH_SIZE_BYTES (2 * 1024 * 1024)

/* RP2354 exists from stepping A4 on, so workarounds for A2 are left out. */
pico_board_cmake_set_default(PICO_RP2350_A2_SUPPORTED, 0)
#define PICO_RP2350_A2_SUPPORTED 0

/* No serial port on pins: GPIO 8 to 16 belong to the screens. */
#endif
