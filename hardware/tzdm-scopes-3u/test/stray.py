#!/usr/bin/env python3
"""Stray capacitance of the finished tracks at the four summing nodes. Standard library only.

    python3 hardware/tzdm-scopes-3u/test/stray.py [--mutate]

The estimates lean to the high side. To ground: 0.1 pF per mm of track and 0.5 pF for every pad and via. The loop gate of
hardware/shared/sim/run.py has added 10 pF to a summing node; the tracks must stay below that. Into a summing node:
0.04 pF per mm beside a 0.25 mm gap, less in proportion to a wider gap, without the shielding of the ground copper in
between. A signal that arrives this way is compared with the same signal at the jack of the row, behind its 1 M.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fit as F  # noqa: E402

spec, G = F.spec, F.G
TRACK, PAD = 0.1, 0.5                       # pF per mm, pF per pad or via
BESIDE, GAP, REACH = 0.04, 0.25, 3.0        # pF per mm at this gap in mm; mm
SIMULATED = 10.0                            # pF, gate_loop() in shared/sim/run.py
TAP, GAIN = 1e6, 0.12
SMEAR_DB = 20 * math.log10(0.5 / 172)       # half a pixel of the full screen height
FREQUENCY = 10e3


def vias() -> dict[str, int]:
    """{net without its sheet: number of vias}."""
    tree = F.parse((F.CAD / f'{F.L.VARIANT}.kicad_pcb').read_text())
    names = [F.child(v, 'net')[-1].split('/')[-1] for v in F.children(tree, 'via')]
    return {n: names.count(n) for n in set(names)}


def to_ground(d: dict, count: dict[str, int], net: str) -> float:
    pins = sum(spec.plain(n or '') == net for n in spec.nets().values())
    return TRACK * F.length(d, net) + PAD * (pins + count.get(net, 0))


def between(d: dict, node: str, net: str) -> float:
    """pF from the tracks and pads of a net into the tracks of a summing node."""
    farad = 0.0
    copper = [(F.pad(p, n), (F.L.F, F.L.B) if p['footprint'] in spec.THROUGH_FP else (F.L.B,)) for p in d['parts'].values() for n, v in p['nets'].items() if v.split('/')[-1] == net]
    for a, b, width, layer in d['tracks'][node]:
        long = math.dist(a, b)
        count = max(1, math.ceil(long / 0.25))
        at = lambda k: (a[0] + (b[0] - a[0]) * k / count, a[1] + (b[1] - a[1]) * k / count)
        for k in range(count):
            piece, dot = (at(k), at(k + 1), width, layer), ('circle', *at(k + 0.5), width)
            near = min([F._segment_gap(piece, t) for t in d['tracks'].get(net, ()) if t[3] == layer] + [G.clearance(dot, s) for s, sides in copper if layer in sides], default=math.inf)
            if near < REACH:
                farad += BESIDE * long / count * GAP / max(near, GAP)
    return farad


def measure(d: dict, count: dict[str, int]) -> tuple[dict[str, float], dict[str, float]]:
    """({summing node: pF to ground}, {row n sees row m: dB at 10 kHz})."""
    ground = {f'SUM{n}': to_ground(d, count, f'SUM{n}') for n in spec.ROWS}
    seen = {}
    for n in spec.ROWS:
        for m in spec.ROWS:
            if m != n:      # the jack signal at full size; the amplifier output and the converter input at the gain of the amplifier
                farad = between(d, f'SUM{n}', f'CH{m}') + GAIN * (between(d, f'SUM{n}', f'AMP{m}') + between(d, f'SUM{n}', f'SIG{m}')) + between(d, f'SUM{n}', f'SUM{m}') * 1e-2
                seen[f'row {n} sees row {m}'] = 20 * math.log10(max(2 * math.pi * FREQUENCY * farad * 1e-12 * TAP, 1e-9))
    return ground, seen


def failures(ground, seen) -> list[str]:
    return ([f'{n}: {v:.1f} pF to ground, more than the {SIMULATED:g} pF of the simulated loop' for n, v in ground.items() if v > SIMULATED]
            + [f'{n}: {v:.0f} dB at 10 kHz, more than half a pixel ({SMEAR_DB:.0f} dB)' for n, v in seen.items() if v > SMEAR_DB])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutate', action='store_true')
    a = ap.parse_args()
    margin = json.loads((HERE.parents[1] / 'shared/sim/results.json').read_text())['gates']
    simulated = next((g for g in margin.values() if f'{SIMULATED:.0f} pF' in g), None)
    if not simulated or not simulated['pass']:
        raise SystemExit(f'FAIL the recorded simulation has no passing loop with {SIMULATED:g} pF')
    d, count = F.read(), vias()
    ground, seen = measure(d, count)
    if bad := failures(ground, seen):
        print('\n'.join(f'FAIL {b}' for b in bad))
        return 1
    worst = max(seen, key=seen.get)
    print(f'PASS stray capacitance: {max(ground.values()):.1f} pF at the longest summing node, {SIMULATED:g} pF simulated with a phase margin of {simulated[f"{SIMULATED:.0f} pF"]["phase_margin_deg"]:.0f} degrees; '
          f'crosstalk of the tracks at most {seen[worst]:.0f} dB at 10 kHz ({worst}), half a pixel is {SMEAR_DB:.0f} dB')
    if a.mutate:
        long, close = copy.deepcopy(d), copy.deepcopy(d)
        long['tracks']['SUM1'].append(((9.0, 20.0), (9.0, 90.0), 0.15, F.L.B))
        a0, b0, w, layer = max(d['tracks']['SUM1'], key=lambda t: math.dist(*t[:2]))
        close['tracks']['CH2'].append((a0, b0, w, layer))
        for label, want, data in (('a long summing node', 'to ground', long), ('a jack track beside a summing node', 'row 1 sees row 2', close)):
            hit = [f for f in failures(*measure(data, count)) if want in f]
            if not hit:
                raise SystemExit(f'FAIL accepts {label}')
            print(f'PASS rejects {label}: {hit[0]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
