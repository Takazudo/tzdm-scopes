#!/usr/bin/env bash
# Builds the firmware file and checks what can be checked of it without a board.
#   source tools/toolchain.sh first. Result: build/tzdm-scopes.uf2
set -euo pipefail
cd "$(dirname "$0")/.."
: "${PICO_SDK_PATH:?source tools/toolchain.sh first}" "${PICO_TOOLCHAIN_PATH:?}" "${picotool_DIR:?}"
cmake -S . -B build -G Ninja -Dpicotool_DIR="$picotool_DIR" >build-setup.log || { cat build-setup.log; exit 1; }
rm build-setup.log
ninja -C build
# the wire test copies these two settings of the shift register
grep -q 'sm_config_set_out_shift(&c, false, true, 32);' src/screens.c
grep -q 'sm_config_set_clkdiv_int_frac8(&c, divider, 0);' src/screens.c
"${CC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror -Wno-unused-variable -Icore -Ibuild core/*.c tests/test_wire.c -o build/test-wire
build/test-wire
python3 tools/cycles.py build/tzdm-scopes.elf --check
"$picotool_DIR/picotool" info build/tzdm-scopes.uf2 | grep -E 'name|version'
