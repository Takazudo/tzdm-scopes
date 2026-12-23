#!/usr/bin/env bash
# The browser demo on the site is a committed build of the firmware's drawing code and the present panel drawing.
# Without an argument: fail when a source is newer than the build. --update builds it again (needs clang and lld).
set -euo pipefail
cd "$(dirname "$0")/.."
page=doc/public/demo/index.html
panel=hardware/tzdm-scopes-3u/cad/drawings/panel-front.svg
sum=$(git ls-files -z -- firmware/core firmware/sim firmware/web/web.c firmware/web/include firmware/web/page.html firmware/web/build.sh "$panel" |
  LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-64)
if [[ ${1:-} == --update ]]; then
  drawing=$(mktemp)
  trap 'rm "$drawing"' EXIT
  # On a narrow page the drawing keeps its own size, so its size in millimetres would be too small to turn the knobs.
  sed -E '1,/viewBox/ s/(<svg[^>]*) width="[0-9.]+mm" height="[0-9.]+mm"/\1 width="460" height="975.4"/' "$panel" > "$drawing"
  grep -q 'width="460"' "$drawing"
  bash firmware/web/build.sh "$drawing" "$page"
  sed -i '0,/<\/title>/ s|</title>|</title><link rel="canonical" href="https://tzdm-scopes.zudolab.dev/demo/">|' "$page"
  [[ $(grep -o 'rel="canonical"' "$page" | wc -l) == 1 ]] || { echo 'FAIL the link of the page must be there once'; exit 1; }
  printf '<!-- sources %s -->\n' "$sum" >> "$page"
fi
[[ $(tail -n 1 "$page") == "<!-- sources $sum -->" ]] || { echo "FAIL $page is older than its sources. Run: bash verification/demo.sh --update"; exit 1; }
echo 'PASS the browser demo matches its sources'
