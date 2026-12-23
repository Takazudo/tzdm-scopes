#!/usr/bin/env bash
# Browser demo in one file: firmware core as WebAssembly, panel drawing and page. Needs clang and lld, no network.
#   web/build.sh [panel.svg] [output.html]     defaults: web/panel.svg, web/dist/index.html
set -euo pipefail
panel=$(realpath "${1:-$(dirname "$0")/panel.svg}")
out=$(realpath -m "${2:-$(dirname "$0")/dist/index.html}")
cd "$(dirname "$0")"
mkdir -p "$(dirname "$out")"
wasm=$(mktemp)
trap 'rm "$wasm"' EXIT
"${CLANG:-clang}" --target=wasm32 -std=c11 -O2 -Wall -Wextra -Werror -ffp-contract=off -ffreestanding -fno-builtin -nostdlib \
  -Iinclude -I../core -I../sim -Wl,--no-entry -Wl,--strip-all -Wl,-z,stack-size=65536 \
  web.c ../core/*.c ../sim/*.c -o "$wasm"
python3 - "$wasm" "$panel" page.html "$out" <<'PY'
import base64, sys
wasm, panel, page, out = sys.argv[1:]
text = open(page).read()
for mark, value in (('@@WASM@@', base64.b64encode(open(wasm, 'rb').read()).decode()), ('@@PANEL@@', open(panel).read().strip())):
    if text.count(mark) != 1:
        sys.exit(f'FAIL {page}: {mark} must be there once')
    text = text.replace(mark, value)
if 'http://' in text.replace('http://www.w3.org/', '') or 'https://' in text:
    sys.exit('FAIL the demo must not load anything from elsewhere')
open(out, 'w').write(text)
print(f'PASS browser demo: {len(text) // 1024} KB')
PY
