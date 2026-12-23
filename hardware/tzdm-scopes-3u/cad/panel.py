"""Names and signal path printed on the panel. The positions come from layout.py; panel_art.py draws the rest."""
from __future__ import annotations

import layout as L
import panel_art as A

ROWS = range(1, 5)
PANEL = A.Panel(
    'scopes', L.PANEL_W, L.PANEL_H,
    [A.Part(ref, 'link', x, y, ('IN', 'OUT')[n % 2], L.JACK_BORE_D) for n, (ref, (x, y, _)) in enumerate(L.JACKS.items())]
    # The names stand at the left of the knobs: 13.6 mm from knob to knob leaves no room below them, and a 12 mm knob must not cover them.
    + [A.Part(ref, 'knob', x, y, 'VT'[n % 2], L.POT_BORE_D, dx=-6.80, dy=0.0, size=2.1) for n, (ref, (x, y, _)) in enumerate(L.POTS.items())]
    + [A.Part(f'W{n}', 'window', L.WINDOW_X, y, window=(L.WINDOW_W, L.WINDOW_H, L.WINDOW_R)) for n, y in enumerate(L.GLASS_Y, 1)],
    [[f'J{2 * n - 1}', f'J{2 * n}'] for n in ROWS])
