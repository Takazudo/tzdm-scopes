#!/usr/bin/env bash
# Tests on the computer: no board, no Pico SDK. --update writes the reference pictures anew.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 tools/pins.py --check
out=$(mktemp -d)
trap 'rm -r "$out"' EXIT
common=(-std=c11 -O2 -Wall -Wextra -Werror -ffp-contract=off -Icore -Isim -fsanitize=address,undefined -fno-sanitize-recover=all)
strict=(-Wconversion -Wno-sign-conversion -Wdouble-promotion)
core=(core/scope_scale.c core/scope_engine.c sim/scope_sim.c)
"${CC:-cc}" "${common[@]}" core/scope_scale.c tests/test_scale.c -lm -o "$out/scale" &
"${CC:-cc}" "${common[@]}" "${core[@]}" tests/test_engine.c -lm -o "$out/engine" &
"${CC:-cc}" "${common[@]}" "${strict[@]}" "${core[@]}" core/scope_draw.c tests/pictures.c -lm -o "$out/pictures" &
for _ in 1 2 3; do wait -n; done
"$out/scale"
running=()
for part in 0 1 2 3; do "$out/engine" $part 4 & running+=($!); done
for id in "${running[@]}"; do wait "$id"; done
python3 tests/pictures.py "$out/pictures" "$@"
python3 tests/mutants.py
