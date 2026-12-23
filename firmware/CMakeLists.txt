# Target build. PICO_SDK_PATH and PICO_TOOLCHAIN_PATH come from tools/toolchain.sh; see README.md.
cmake_minimum_required(VERSION 3.25)
set(CMAKE_C_STANDARD 11)
set(PICO_BOARD tzdm_scopes)
set(PICO_BOARD_HEADER_DIRS ${CMAKE_CURRENT_LIST_DIR}/boards)
include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)
project(tzdm-scopes C CXX ASM)
if(PICO_SDK_VERSION_STRING VERSION_LESS "2.2.0")
  message(FATAL_ERROR "Pico SDK 2.2.0 or later is needed for stepping A4 of the chip")
endif()

find_package(Python3 REQUIRED COMPONENTS Interpreter)
execute_process(COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_LIST_DIR}/tools/pins.py --check COMMAND_ERROR_IS_FATAL ANY)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ../hardware/shared/firmware-pins.json core/scope_board.h)

file(READ VERSION SCOPE_VERSION)
string(STRIP "${SCOPE_VERSION}" SCOPE_VERSION)
# --dirty: a file with this commit in its name must not hold anything else
execute_process(COMMAND git -C ${CMAKE_CURRENT_LIST_DIR} describe --always --dirty --abbrev=10 --exclude=*
  OUTPUT_VARIABLE SCOPE_COMMIT OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
if(NOT SCOPE_COMMIT)
  set(SCOPE_COMMIT unknown)
endif()

pico_sdk_init()

add_executable(tzdm-scopes src/main.c src/acquire.c src/screens.c src/store.c
  core/scope_scale.c core/scope_engine.c core/scope_draw.c)
pico_generate_pio_header(tzdm-scopes ${CMAKE_CURRENT_LIST_DIR}/src/screens.pio)
target_include_directories(tzdm-scopes PRIVATE core src)
target_compile_options(tzdm-scopes PRIVATE -O2 -Wall -Wextra -Werror)
target_compile_definitions(tzdm-scopes PRIVATE SCOPE_VERSION="${SCOPE_VERSION}" SCOPE_COMMIT="${SCOPE_COMMIT}"
  "SCOPE_HOT=__attribute__((section(\".time_critical.scope\")))"
  PICO_CORE1_STACK_SIZE=0x1000 PICO_STACK_SIZE=0x1000 PICO_HEAP_SIZE=0x1000
  PICO_STDIO_USB_CONNECT_WAIT_TIMEOUT_MS=0)
target_link_options(tzdm-scopes PRIVATE -Wl,--print-memory-usage -Wl,--fatal-warnings)
pico_set_program_name(tzdm-scopes "tzdm-scopes")
pico_set_program_version(tzdm-scopes "${SCOPE_VERSION} ${SCOPE_COMMIT}")
pico_enable_stdio_usb(tzdm-scopes 1)
pico_enable_stdio_uart(tzdm-scopes 0)
target_link_libraries(tzdm-scopes pico_stdlib pico_multicore pico_flash hardware_adc hardware_dma hardware_flash
  hardware_pio hardware_pwm hardware_watchdog)
pico_add_extra_outputs(tzdm-scopes)
