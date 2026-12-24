#!/usr/bin/env python3
"""Mechanical fit and placement of the committed board and panel files. Standard library only.

    python3 hardware/tzdm-scopes-3u/test/fit.py [--mutate] [--report]

Positions are read back from the .kicad_pcb files, not from layout.py. Every limit below is a calculation from drawings,
maximum part heights and project trial values; none of it is fit proof. test/screen.py checks the holder and the tail.
"""
from __future__ import annotations

import argparse
import copy
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CAD = HERE.parent / 'cad'
sys.path[:0] = [str(CAD), str(HERE.parents[1] / 'shared/gen')]
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402
import spec  # noqa: E402
from core import child, children, parse  # noqa: E402

JACK, POT, POWER = (G.P[k] for k in ('jack', 'pot', 'power'))
ORIGIN = 100.0          # board_tools.ORIGIN, which needs pcbnew to import
BODY_TOL = JACK['tolerance']
POT_TOL = 0.30          # trial, on the potentiometer body
AXIS_ERR = 0.10         # part or card placement error, as used for tzdm-ao
ROUTE_TOL = 0.20        # routed board edge
BORE_TOL = 0.10
CARD_MAX_H = 110.0
EDGE_COPPER = 0.30
HOLE_TO_HOLE = 0.45
SCREW_HEAD_D = 6.0      # trial M3 oval head
PLUG_D, PLUG_D_WIDE = 8.0, 10.0  # trial plug barrels; only the first is a limit
PLUG_ALLOW = 0.6        # combined barrel diameter and position allowance, as used for tzdm-ao
KNOB_ALLOW = 0.4        # trial: shaft diameter and position; the knurled shaft is the knob
WEB_MIN = 1.0           # trial panel material beside a hole
SLOT_WEB_MIN = 0.5      # trial panel material between a screw slot and the panel side
PANEL_T_TOL = 0.10      # relative
NUT_TOL = 0.10
SPARE_THREAD_MIN = 0.3  # trial: the whole nut is on the thread, with some thread left
SHAFT_TOL = 0.5         # Alpha shaft length
KNOB_GRIP = 10.0        # trial shaft length in front of the panel, turned with two fingers
SLOT = L.HP * L.HP_PITCH
SLOT_SIDE = (SLOT - L.PANEL_W) / 2  # half of the gap to the next panel
RAIL_Y = 9.0            # trial: rails and their screws stay above this line and below its mirror image
SOCKET_TOL = 0.075      # half of the +/-0.15 on the socket width and length
SOLDER_GAP = 0.25       # trial room between a courtyard and a pad that is soldered by hand; the courtyard adds 0.25 to the part
SHROUD_TOL = 0.15       # XUNPU drawing: +/-0.30 on the length, half of it here; the width has half as much
SIDE_GAP = 0.2          # trial room between a rear part and the side of the shroud
DECOUPLING_MAX = 3.0    # trial: 100 nF within 3 mm of the supply pin
TAP_MAX = 5.0           # trial: the 1 M of a row to a tip pad of its row, so that no fast signal reaches the jacks
CORE_MAX = 4.0          # trial: capacitors and coil of the core converter to their pins, pad centres
BUCK_MAX = 3.0          # trial: input capacitor of the 12 V converter to its pins
PATH_X = 11.0           # tracks of the jack signals stay left of this line, in the jack column
FINGER = 2.5            # trial room between a button and a part that is taller than it
FLUSH = 0.3             # trial: the mouth of the USB connector to the card edge
WARM = ('U4', 'U5', 'D2', 'D3', 'L2')     # they carry the power of the module
COOL = 3.0              # trial gap from them to the input amplifier and its bias divider
# Summing nodes of the input amplifiers: longest total track; test/stray.py limits their capacitance. Loud nets of the screens, the converters and USB stay away.
SUM_MAX = 60.0
LOUD = ('SCL_G', 'SCL1', 'SCL2', 'SCL3', 'SCL4', 'SDA1', 'SDA2', 'SDA3', 'SDA4', 'CS', 'RS', 'BUCK_SW', 'BUCK_BST', 'VREG_LX', 'LEDS', 'BL_G', 'BL_P', 'DP', 'DM', 'USB_P', 'USB_N', 'XIN', 'XOUT', 'XTAL')
APART_SUM, APART_JACK = 0.5, 1.0        # trial distances on the same side of the board
GLASS_TOL = 0.20        # glass 0.10 on its outline and 0.10 position against the panel holes
GLASS_LAP = 0.3         # trial: glass behind the panel on every side of the window


def _points(tree):
    """Ends of every line and arc on Edge.Cuts."""
    out = []
    for kind in ('gr_line', 'gr_arc'):
        for s in children(tree, kind):
            if child(s, 'layer')[1] == 'Edge.Cuts':
                out += [(float(p[1]) - ORIGIN, float(p[2]) - ORIGIN) for p in (child(s, k) for k in ('start', 'mid', 'end')) if p]
    return out


def _box(points):
    xs, ys = zip(*points)
    return ('rect', min(xs), min(ys), max(xs), max(ys))


def _openings(tree) -> list:
    """Bounding boxes of the four cut-outs, from top to bottom. The outline of the board itself is left out."""
    points = _points(tree)
    x0, y0, x1, y1 = _box(points)[1:]
    inner = [p for p in points if x0 + 0.1 < p[0] < x1 - 0.1 and y0 + 0.1 < p[1] < y1 - 0.1]
    return [_box(row) for y in L.GLASS_Y if (row := [p for p in inner if abs(p[1] - y) < 13])]


def _parts(tree):
    out = {}
    for fp in children(tree, 'footprint'):
        name = {p[1]: p[2] for p in children(fp, 'property')}
        at = [float(v) for v in child(fp, 'at')[1:]]
        ref = name['Reference']
        out[ref] = dict(ref=ref, x=at[0] - ORIGIN, y=at[1] - ORIGIN, rot=(at + [0.0])[2], value=name['Value'],
                        rear=child(fp, 'layer')[1] == 'B.Cu', footprint=fp[1].split(':')[-1],
                        nets={p[1]: (child(p, 'net') or [''])[-1] for p in children(fp, 'pad')},
                        drill=[float(child(p, 'drill')[1]) for p in children(fp, 'pad') if child(p, 'drill') and child(p, 'drill')[1] != 'oval'],
                        slot=[tuple(map(float, child(p, 'drill')[2:4])) for p in children(fp, 'pad') if child(p, 'drill') and child(p, 'drill')[1] == 'oval'])
    return out


def _tracks(tree) -> dict[str, list]:
    """{net without its sheet: [(start, end, width, layer)]}."""
    out: dict[str, list] = {}
    for t in children(tree, 'segment'):
        a, b = (tuple(float(v) - ORIGIN for v in child(t, k)[1:]) for k in ('start', 'end'))
        out.setdefault(child(t, 'net')[1].split('/')[-1], []).append((a, b, float(child(t, 'width')[1]), child(t, 'layer')[1]))
    return out


def read() -> dict:
    """Everything the checks need, from the two board files."""
    board, panel = (parse((CAD / f'{L.VARIANT}{s}.kicad_pcb').read_text()) for s in ('', '-panel'))
    thickness = lambda t: float(child(child(t, 'general'), 'thickness')[1])
    holes, found = _parts(panel), _parts(board)
    return dict(card=_box(_points(board)), face=_box(_points(panel)), card_t=thickness(board), panel_t=thickness(panel), tracks=_tracks(board),
                parts={r: p for r, p in found.items() if r[0] != 'H'}, pegs={r: (p['x'], p['y'], p['drill'][0]) for r, p in found.items() if r[0] == 'H'},
                slots=_openings(board), windows=_openings(panel), glass=[('rect', L.GLASS_X, y - L.GLASS_H / 2, L.GLASS_X + L.GLASS_W, y + L.GLASS_H / 2) for y in L.GLASS_Y],
                bores={p['value']: (p['x'], p['y'], p['drill'][0]) for r, p in holes.items() if r.startswith('B')},
                fix={r: (round(p['x'], 3), round(p['y'], 3), *p['slot'][0]) for r, p in holes.items() if r.startswith('H')})


def inside(shape, rect) -> float:
    """Smallest distance from a shape to the inside of a rectangle; negative when it sticks out."""
    if shape[0] == 'circle':
        r = shape[3] / 2
        shape = ('rect', shape[1] - r, shape[2] - r, shape[1] + r, shape[2] + r)
    return min(shape[1] - rect[1], shape[2] - rect[2], rect[3] - shape[3], rect[4] - shape[4])


def solids(d: dict) -> list[dict]:
    """Every body, terminal, joint, knob and cable envelope of the module in board coordinates."""
    return [f for p in d['parts'].values() for f in G.placed_features(p, d['card_t'], d['panel_t'])]


def pad(p: dict, name: str):
    return G.place(G.pad_shape(name, p['footprint']), p['x'], p['y'], p['rot'], p['rear'])


def pads(p: dict) -> list:
    return [pad(p, n) for n in G.pads(p['footprint'])]


def middle(shape) -> tuple[float, float]:
    return (shape[1], shape[2]) if shape[0] == 'circle' else ((shape[1] + shape[3]) / 2, (shape[2] + shape[4]) / 2)


def length(d: dict, net: str) -> float:
    return sum(math.dist(a, b) for a, b, *_ in d['tracks'][net])


def _segment_gap(s, t) -> float:
    """Edge to edge distance of two straight tracks."""
    (a, b, w, _), (c, e, v, _) = s, t
    side = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    if side(a, b, c) * side(a, b, e) < 0 and side(c, e, a) * side(c, e, b) < 0:
        return -(w + v) / 2

    def point(p, q, r):
        dx, dy = r[0] - q[0], r[1] - q[1]
        k = ((p[0] - q[0]) * dx + (p[1] - q[1]) * dy) / ((dx * dx + dy * dy) or 1)
        k = min(1.0, max(0.0, k))
        return math.hypot(p[0] - q[0] - k * dx, p[1] - q[1] - k * dy)
    return min(point(a, c, e), point(b, c, e), point(c, a, b), point(e, a, b)) - (w + v) / 2


def apart(d: dict, one: str, two: str) -> float:
    """Smallest gap between the tracks of two nets on the same side of the board."""
    return min((_segment_gap(s, t) for s in d['tracks'][one] for t in d['tracks'].get(two, ()) if s[3] == t[3]), default=math.inf)


def supply_pins() -> list[tuple[str, str, str, str]]:
    """(chip, pin, capacitor, pin) of every supply pin with its own 100 nF."""
    out, nets = [], spec.nets()
    for ref, p in spec.placed().items():
        role = p['Role'].split()
        rail = nets.get((ref, '1'))
        if role[1:2] == ['pin'] and ref[0] == 'C':
            out.append((role[0], role[2], ref, '1'))
        elif role[-1] == 'decoupling':
            out.append((role[0], next(n for (r, n), net in nets.items() if r == role[0] and net == rail), ref, '1'))
    return out


def measure(d: dict) -> list[tuple[str, float, float, str]]:
    """(check, nominal, what is left after the allowance, meaning of the allowance). Left over below 0 fails."""
    rows = []

    def row(name, nominal, allowance, why):
        rows.append((name, round(nominal, 3) + 0.0, round(nominal - allowance, 3) + 0.0, why))

    parts, card, face, every = d['parts'], d['card'], d['face'], solids(d)
    of = lambda fp: {r: p for r, p in parts.items() if p['footprint'] == fp}
    jacks, pots = of(spec.JACK_FP), of(spec.POT_FP)
    front = {**jacks, **pots}
    hand = [*front, 'P1']
    f = {(s['ref'], s['name']): s for s in every}
    shape = lambda ref, name: f[ref, name]['shape']
    gap = lambda one, two: min((G.clearance(a, b) for ra, a in one for rb, b in two if ra != rb), default=math.inf)
    named = lambda refs, *names: [(r, shape(r, n)) for r in refs for n in names]
    copper = lambda refs: [(r, c) for r in refs for c in pads(parts[r])]
    pairs = lambda shapes: min(G.clearance(a, b) for i, a in enumerate(shapes) for b in shapes[:i])
    drilled = lambda p: [(p['ref'], G.place(('circle', *q['at'], q['drill'][0]) if q['drill'][0] == q['drill'][1] else ('rect', q['at'][0] - q['drill'][0] / 2, q['at'][1] - q['drill'][1] / 2,
                          q['at'][0] + q['drill'][0] / 2, q['at'][1] + q['drill'][1] / 2), p['x'], p['y'], p['rot'], p['rear'])) for q in G.pads(p['footprint']).values() if q['drill'][0]]
    slots, windows, glass = d['slots'], d['windows'], d['glass']
    if [len(slots), len(windows), len(d['pegs'])] != [4, 4, 8]:
        raise SystemExit('FAIL the board needs four tail slots and eight peg holes, the panel four windows')

    # Parts on the front of the board
    row('jack body to the next jack body', gap(named(jacks, 'body'), named(jacks, 'body')), 2 * BODY_TOL + 2 * AXIS_ERR, 'body 0.15 and position 0.10, both jacks')
    row('jack body to the next jack pad copper', gap(named(jacks, 'body'), copper(jacks)), BODY_TOL + AXIS_ERR, 'body 0.15, position 0.10')
    row('potentiometer body to the next potentiometer body', gap(named(pots, 'body'), named(pots, 'body')), POT_TOL + 2 * AXIS_ERR, 'bodies 0.15, position 0.10, both')
    row('potentiometer body to the next terminal pad', gap(named(pots, 'body'), [(r, pad(p, n)) for r, p in pots.items() for n in '123']), POT_TOL / 2 + AXIS_ERR, 'body 0.15, position 0.10')
    row('jack or potentiometer body to another part\'s pad copper', min(gap(named(jacks, 'body'), copper([*pots, 'P1', 'P2', 'J10'])), gap(named(pots, 'body'), copper([*jacks, 'P1', 'P2', 'J10']))),
        BODY_TOL + AXIS_ERR, 'body 0.15, position 0.10')
    holes = [h for p in parts.values() for h in drilled(p)] + [(r, ('circle', *h)) for r, h in d['pegs'].items()] + [(f'slot {n}', s) for n, s in enumerate(slots, 1)]
    row('hole of one part to a hole of the next', gap(holes, holes), HOLE_TO_HOLE, 'hole to hole 0.45')
    row('pad copper to the card edge', min(inside(c, card) for _, c in copper(parts)), EDGE_COPPER, 'copper to edge 0.30')
    row('pad copper to a tail slot or peg hole', min(G.clearance(c, h) for _, c in copper(parts) for h in [*slots, *(('circle', *p) for p in d['pegs'].values())]), EDGE_COPPER, 'copper to edge 0.30')
    row('front bodies inside the card', min(inside(s, card) for _, s in named([*jacks, *pots], 'body')), BODY_TOL, 'body 0.15')

    # Card and panel outline
    sides = lambda s: min(s[1] - face[1], face[3] - s[3])
    row('card height below 110', CARD_MAX_H - (card[4] - card[2]), ROUTE_TOL, 'routed edge 0.20')
    row('card inside the 60.96 slot', sides(card) + SLOT_SIDE, ROUTE_TOL + AXIS_ERR, 'routed edge 0.20, position 0.10')
    row('card away from the rails', min(card[2] - RAIL_Y, (face[4] - RAIL_Y) - card[4]), ROUTE_TOL / 2 + AXIS_ERR, 'trial rail line 9.0 from both panel ends, edge 0.10, position 0.10')
    row('panel width inside 12HP', SLOT - (face[3] - face[1]), 0.0, 'none')

    # Panel holes
    if set(d['bores']) != set(front) or {r: h[2:] for r, h in d['fix'].items()} != dict.fromkeys(L.FIX, (L.FIX_L, L.FIX_D)):
        raise SystemExit('FAIL panel holes do not match the jacks, potentiometers and two screw slots')
    off = lambda r: max(abs(d['bores'][r][0] - parts[r]['x']), abs(d['bores'][r][1] - parts[r]['y']))
    row('panel hole centre to part axis (0.01 limit)', 0.01 - max(map(off, front)), 0.0, 'none')
    radial = lambda refs, dia: min((d['bores'][r][2] - dia) / 2 - off(r) for r in refs)
    row('jack thread in its panel hole, radial', radial(jacks, JACK['thread_d']), (BORE_TOL + BODY_TOL) / 2 + AXIS_ERR, 'hole 0.10 and thread 0.15 on diameter, position 0.10')
    row('jack step beyond the edge of its panel hole, at the corners', math.hypot(JACK['step_w'], JACK['step_l']) / 2 - max(d['bores'][r][2] for r in d['bores'] if r.startswith('J')) / 2,
        (L.JACK_BORE_D - JACK['thread_d'] + BORE_TOL) / 2 + BODY_TOL + 0.5, 'thread at the side of its hole 0.55, step 0.15, trial 0.5')
    row('potentiometer shaft in its panel hole, radial', radial(pots, POT['shaft_d']), BORE_TOL / 2 + 2 * AXIS_ERR, 'hole 0.10 on diameter, position 0.20')
    circle = lambda x, y, dia: ('circle', x, y, dia)
    bores = [circle(*h) for h in d['bores'].values()]
    screws = [('rect', x - length / 2, y - width / 2, x + length / 2, y + width / 2) for x, y, length, width in d['fix'].values()]
    row('panel material beside a hole', min(inside(h, face) for h in bores), WEB_MIN - BORE_TOL / 2, 'trial minimum 1.0')
    row('screw slots where the layout has them (0.01 limit)', 0.01 - max(math.dist(d['fix'][r][:2], at) for r, at in L.FIX.items()), 0.0, 'none')
    row('panel material beside a screw slot', min(inside(s, face) for s in screws), SLOT_WEB_MIN + BORE_TOL / 2, 'trial minimum 0.5 at the round end of the slot')
    row('panel material between holes and windows', pairs(bores + screws + windows), WEB_MIN + BORE_TOL, 'trial minimum 1.0, holes 0.10')

    # Screens
    ON_X, ON_Y = L.ACTIVE_W / 2, L.ACTIVE_H / 2
    lit = [('rect', g[1] + L.ACTIVE_EDGE, g[2] + L.ACTIVE_EDGE, g[1] + L.ACTIVE_EDGE + 2 * ON_X, g[2] + L.ACTIVE_EDGE + 2 * ON_Y) for g in glass]
    row('jack body to the glass', min(G.clearance(s, g) for _, s in named(jacks, 'body') for g in glass), GLASS_TOL, 'body, glass and position together 0.20; the holder guides the glass at its left end')
    row('potentiometer body to the glass', min(G.clearance(s, g) for _, s in named(pots, 'body') for g in glass), POT_TOL / 2 + AXIS_ERR + GLASS_TOL, 'body 0.15, position 0.10, glass 0.20')
    row('glass to the next glass', pairs(glass), 2 * GLASS_TOL, 'glass 0.20 both')
    row('window around the visible pixels', min(inside(p, w) for p, w in zip(lit, windows)), BORE_TOL / 2 + GLASS_TOL, 'hole 0.05, glass 0.20')
    row('glass covers the window from behind', min(inside(w, g) for w, g in zip(windows, glass)), BORE_TOL / 2 + GLASS_TOL + GLASS_LAP, 'hole 0.05, glass 0.20, trial 0.3 for the tape')
    row('window beside a washer', min(G.clearance(w, s) for w in windows for _, s in named(jacks, 'washer')), BODY_TOL + AXIS_ERR, 'washer 0.15, position 0.10')
    row('window beside a knob', min(G.clearance(w, s) for w in windows for _, s in named(pots, 'knob')), KNOB_ALLOW, 'trial 0.4')

    # In front of the panel
    heads = [circle(x, y, SCREW_HEAD_D) for x, y, *_ in d['fix'].values()]
    slid = [circle(x + k, y, SCREW_HEAD_D) for x, y, length, _ in d['fix'].values() for k in ((3.0 - length) / 2, 0, (length - 3.0) / 2)]  # both ends of the slot too
    nuts = [s for _, s in named(jacks, 'washer')]
    knobs = [s for _, s in named(pots, 'knob')]
    plugs = {w: [circle(p['x'], p['y'], w) for p in jacks.values()] for w in (PLUG_D, PLUG_D_WIDE)}
    row('screw head inside the panel sides', min(sides(('rect', s[1] - 3, 0, s[1] + 3, 0)) for s in heads), AXIS_ERR, 'position 0.10')
    row('screw head to a washer, knob or 8 mm plug', min(G.clearance(a, b) for a in slid for b in nuts + knobs + plugs[PLUG_D]), PLUG_ALLOW, 'trial 0.6')
    row('washer inside the panel sides', min(sides(('rect', s[1] - s[3] / 2, 0, s[1] + s[3] / 2, 0)) for s in nuts), AXIS_ERR, 'position 0.10')
    row('knob inside the panel sides', min(sides(('rect', s[1] - s[3] / 2, 0, s[1] + s[3] / 2, 0)) for s in knobs), KNOB_ALLOW, 'trial 0.4')
    row('knob to the next knob', pairs(knobs), 2 * KNOB_ALLOW, 'trial 0.4 both')
    row('8 mm plug to the next plug', pairs(plugs[PLUG_D]), PLUG_ALLOW, 'trial 0.6')
    beside = lambda w: min(p['x'] for p in jacks.values()) + SLOT - max(p['x'] for p in pots.values()) - (w + POT['knob_d']) / 2
    row('knob to an 8 mm plug of the same module next door', beside(PLUG_D), KNOB_ALLOW + PLUG_ALLOW / 2, 'trial 0.4 and 0.3')

    # Rear parts, header and cable
    package = [(s['ref'], s['shape']) for s in every if s['name'] == 'package']
    shroud, cable = shape('P1', 'insulator'), shape('P1', 'idc-socket')
    row('rear part to a pad soldered by hand', gap(package, copper([*hand, 'P2'])), SOLDER_GAP, 'trial 0.25 from the courtyard')
    row('rear part to the next rear part', gap(package, package), 0.0, 'courtyards, none')
    row('rear parts inside the card', min(inside(s, card) for r, s in package if r != 'J10'), 0.0, 'courtyards, none; the USB connector ends at the edge')
    row('rear part to a tail slot or peg hole', min(G.clearance(s, h) for _, s in package for h in [*slots, *(('circle', *p) for p in d['pegs'].values())]), SIDE_GAP, 'trial 0.2 from the courtyard')
    row('shroud inside the card', inside(shroud, card), SHROUD_TOL + AXIS_ERR, 'body 0.15, position 0.10')
    row('shroud to a pad soldered from the rear', gap([('P1', shroud)], copper(front)), SHROUD_TOL / 2 + SOLDER_GAP, 'body 0.075, trial 0.25')
    row('rear part beside the shroud', gap(package, [('P1', shroud)]), SHROUD_TOL + SIDE_GAP, 'body 0.15, trial 0.2')
    row('tallest surface-mount part below the shroud', POWER['body_depth'] - max(G.HEIGHTS[p['footprint']] + p.get('raised', 0) for p in parts.values() if p['footprint'] in G.HEIGHTS), 1.0, 'maximum part height, trial 1.0')
    hit = G.conflicts(every)
    row('colliding bodies, terminals, knobs and cable in this module' + (f' ({hit[0]})' if hit else ''), -float(len(hit)), 0.0, 'none')
    shift = lambda s: ('rect', s[1] + SLOT, s[2], s[3] + SLOT, s[4]) if s[0] == 'rect' else ('circle', s[1] + SLOT, *s[2:])
    hit = [c for c in G.conflicts(every + [dict(s, ref='next ' + s['ref'], shape=shift(s['shape'])) for s in every]) if c.count('next ') == 1]
    row('collisions with the same module next door' + (f' ({hit[0]})' if hit else ''), -float(len(hit)), 0.0, 'none')
    row('cable socket inside the panel sides', sides(cable), SOCKET_TOL + AXIS_ERR, 'socket 0.075, position 0.10')
    row('cable socket above the lower rail line', face[4] - RAIL_Y - cable[4], SOCKET_TOL + AXIS_ERR, 'socket 0.075, position 0.10')

    # Service with the module out of the rack
    usb = parts['J10']
    body = G.place(G.outline(spec.USB_FP, 'F.Fab'), usb['x'], usb['y'], usb['rot'], usb['rear'])
    row('mouth of the USB connector at the card edge', FLUSH - abs(body[2] - card[2]), AXIS_ERR, 'position 0.10, trial 0.3')
    high = [(s['ref'], s['shape']) for s in every if s['name'] in ('package', 'insulator', 'idc-socket') and s['z'][0] < -d['card_t'] - G.HEIGHTS[spec.BUTTON_FP]]
    row('taller part beside the BOOT and RUN buttons', gap(named(('SW1', 'SW2'), 'package'), high), FINGER, 'trial 2.5')
    row('debug pads away from the plugged power cable', gap(copper(['P2']), [('P1', cable)]), 5.0, 'trial 5.0')

    # Electrical placement
    centre = lambda r, pin: middle(pad(parts[r], pin))
    row('100 nF within 3 mm of its supply pin', DECOUPLING_MAX - max(G.clearance(pad(parts[a], m), pad(parts[b], n)) for a, m, b, n in supply_pins()), 0.0, 'between pad edges')
    nets = spec.nets()
    on = lambda net: [(r, n) for (r, n), v in nets.items() if spec.plain(v or '') == net]
    near = lambda net, one, two: min(math.dist(centre(*a), centre(*b)) for a in on(net) if a[0] in one for b in on(net) if b[0] in two)
    taps = {n: next(r for r, _ in on(f'SUM{n}') if spec.placed()[r]['value'].startswith('1M')) for n in spec.ROWS}
    tip = lambda r: middle(pad(parts[r], 'T'))
    row('1 M of a row beside a jack of the row', TAP_MAX - max(min(math.dist(centre(taps[n], '1'), tip(r)) for r, (_, net) in spec.JACKS.items() if net == f'CH{n}') for n in taps), 0.0, 'pad centres')
    core = [(net, r) for net in ('VREG_LX', 'VREG_A') for r in dict.fromkeys(r for r, _ in on(net)) if r != 'U1']
    row('coil and filter of the core converter at their pins', CORE_MAX - max(near(net, ('U1',), (r,)) for net, r in core), 0.0, 'pad centres')
    small = next(r for r, p in spec.placed().items() if p['Role'] == 'converter input, at its pins')
    row('input capacitor of the 12 V converter at its pins', BUCK_MAX - max(near('BUCK_IN', ('U4',), (small,)), min(math.dist(centre('U4', '1'), centre(small, '2')), 99)), 0.0, 'pad centres')
    package_of = dict(package)
    bias = [r for r, _ in on('BIAS') if r[0] == 'R']
    row('input amplifier and bias divider away from the warm parts', min(G.clearance(package_of[a], package_of[b]) for a in ['U2', *bias] for b in WARM), COOL, 'trial 3.0 between courtyards')
    last = lambda p, pin: p['nets'][pin].split('/')[-1]
    row('clockwise end of every potentiometer at the right, terminals down',
        min(middle(pad(p, '3'))[0] - middle(pad(p, '1'))[0] if middle(pad(p, '2'))[1] > p['y'] and (last(p, '1'), last(p, '2'), last(p, '3')) == (spec.GND, spec.POTS[r][1], spec.P3A) else -1.0 for r, p in pots.items()),
        0.0, 'seen from the front, clockwise moves the wiper to terminal 3, which is on the supply; terminal 1 is on GND; the white line of the shaft points up in the middle')
    row('row of the parts from top to bottom', min([parts[f'J{n + 1}']['y'] - parts[f'J{n}']['y'] for n in range(1, 8)] + [parts[f'RV{n + 1}']['y'] - parts[f'RV{n}']['y'] for n in range(1, 8)]
        + [L.GLASS_H / 2 - abs(parts[f'J{10 + n}']['y'] - L.GLASS_Y[n - 1]) for n in spec.ROWS]), 0.0, 'IN and OUT, V and T, connector n behind glass n')
    channels = [f'CH{n}' for n in spec.ROWS]
    row('jack signals stay in the jack column', PATH_X - max(max(a[0], b[0]) for net in channels for a, b, *_ in d['tracks'][net]), 0.0, 'every track of CH1 to CH4')
    row('jack signals away from loud tracks', min(apart(d, n, o) for n in channels for o in LOUD), APART_JACK, 'trial 1.0, same side of the board')
    sums = [f'SUM{n}' for n in spec.ROWS]
    row(f'summing nodes shorter than {SUM_MAX:g} mm', SUM_MAX - max(length(d, n) for n in sums), 0.0, 'all tracks of the net')
    row('summing nodes away from loud tracks', min(apart(d, n, o) for n in sums for o in LOUD), APART_SUM, 'trial 0.5, same side of the board')

    # Stack
    row('drawn panel thickness', 0.001 - abs(d['panel_t'] - L.PANEL_T), 0.0, 'none')
    row('drawn card thickness', 0.001 - abs(d['card_t'] - L.BOARD_T), 0.0, 'none')
    row('shortest terminal beyond the card face', min(p['terminal_len'] for p in (JACK, POT, POWER)) - d['card_t'], 0.25 + d['card_t'] * 0.1 + 0.5,
        'terminal 0.25, card 10 %, trial 0.5 solder length')
    row('jack bodies seat on the panel before the potentiometers', G.FRONT_Z - POT['housing_depth'] - POT['rivet_h'], BODY_TOL + POT_TOL, 'bodies 0.15 and 0.30')
    row('solder joints on the front stay behind the panel', G.FRONT_Z - max(s['z'][1] for s in every if s['name'].startswith('joint') and s['z'][0] >= 0), 2.0 + BODY_TOL, 'trial 2.0, body 0.15')
    t = L.PANEL_T
    row(f'spare thread in front of the nut, {t} panel', JACK['bushing_h'] - JACK['collar_h'] - t - JACK['washer_h'] - JACK['nut_h'],
        BODY_TOL + t * PANEL_T_TOL + NUT_TOL + SPARE_THREAD_MIN, 'thread 0.15, panel 10 %, nut 0.10, trial 0.3 left')
    row(f'shaft in front of the panel for the fingers, {t} panel', POT['shaft_l'] - G.FRONT_Z - t, KNOB_GRIP + SHAFT_TOL + t * PANEL_T_TOL, 'trial grip 10.0, shaft 0.5, panel 10 %')
    return rows


def reported(d: dict) -> list[str]:
    """Values without a pass limit."""
    f = {(s['ref'], s['name']): s for s in solids(d)}
    deep = lambda name: G.FRONT_Z - f['P1', name]['z'][0]
    cable = f['P1', 'idc-socket']['shape']
    usb = d['parts']['J10']
    return [f'depth behind the panel: {deep("insulator"):.1f} to the shroud, {deep("idc-socket"):.1f} to the top of the mated cable socket, '
            f'{deep("cable-bend"):.1f} with the {POWER["bend"]:.0f} mm trial cable bend',
            f'cable socket X {cable[1]:.2f} to {cable[3]:.2f}, Y {cable[2]:.2f} to {cable[4]:.2f}: {d["face"][4] - cable[4]:.2f} above the lower panel end',
            f'USB connector: middle at X {usb["x"]:.2f}, at the upper card edge; the plug goes in from above, only with the module out of the rack',
            *(f'{n}: {length(d, n):.1f} mm of track; nearest loud track on the same side: ' + (', '.join(f'{o} {g:.2f}' for g, o in sorted((apart(d, n, o), o) for o in LOUD)[:3] if g < 99) or 'none')
              for n in [f'{k}{i}' for k in ('CH', 'SUM') for i in spec.ROWS])]


def failures(d: dict) -> list[str]:
    return [f'{name}: {left:+.3f} left' for name, _, left, _ in measure(d) if left < -1e-6]


def _part(d, ref, dx=0.0, dy=0.0, bore=True, **fields):
    p = d['parts'][ref]
    d['parts'][ref] = dict(p, x=p['x'] + dx, y=p['y'] + dy, **fields)
    if bore and ref in d['bores']:
        x, y, dia = d['bores'][ref]
        d['bores'][ref] = (x + dx, y + dy, dia)


def _all(d, prefix, **kw):
    for r in [r for r in d['bores'] if r.startswith(prefix)]:
        _part(d, r, **kw)


def _set(d, key, **fields):
    names = ('_', 'x0', 'y0', 'x1', 'y1')
    d[key] = tuple(fields.get(n, v) for n, v in zip(names, d[key]))


def _hole(d, ref, dia):
    d['bores'][ref] = (*d['bores'][ref][:2], dia)


def _track(d, net, *points, layer=L.F):
    d['tracks'][net] = [*d['tracks'][net], *((a, b, 0.25, layer) for a, b in zip(points, points[1:]))]


def _swap_ends(d):
    nets = d['parts']['RV2']['nets']
    _part(d, 'RV2', nets={**nets, '1': nets['3'], '3': nets['1']})


def _many(d, refs, **kw):
    for r in refs.split():
        _part(d, r, **kw)


CVS, DEPTHS = 'J2 J3 J4', 'RV4 RV5 RV6'
def _slot(d, ref, dx=0.0, dy=0.0):
    x, y, *size = d['fix'][ref]
    d['fix'][ref] = (x + dx, y + dy, *size)


def _slot(d, ref, dx=0.0, dy=0.0):
    x, y, *size = d['fix'][ref]
    d['fix'][ref] = (x + dx, y + dy, *size)


def _move(d, key, n, dx=0.0, dy=0.0):
    _, x0, y0, x1, y1 = d[key][n]
    d[key][n] = ('rect', x0 + dx, y0 + dy, x1 + dx, y1 + dy)


def _peg(d, ref, dx=0.0, dy=0.0):
    x, y, dia = d['pegs'][ref]
    d['pegs'][ref] = (x + dx, y + dy, dia)


JACKS, KNOBS = ' '.join(L.JACKS), ' '.join(L.POTS)
MUTATIONS = {
    'overlapping jacks': ('jack body to the next jack body', lambda d: _part(d, 'J2', dy=-3.0)),
    'jacks too close to each other\'s pads': ('next jack pad copper', lambda d: _part(d, 'J2', dy=-0.4)),
    'potentiometers that stand together': ('next potentiometer body', lambda d: _part(d, 'RV2', dy=-3.5)),
    'potentiometer terminals under the next body': ('next terminal pad', lambda d: _part(d, 'RV2', dx=6.0, dy=-6.0)),
    'a header under a jack': ('another part\'s pad copper', lambda d: _part(d, 'P1', dx=-10.0)),
    'holes that meet': ('hole of one part', lambda d: _peg(d, 'H1', d['parts']['RV1']['x'] - 6.6 - d['pegs']['H1'][0], d['parts']['RV1']['y'] - d['pegs']['H1'][1])),
    'a jack column moved left': ('pad copper to the card edge', lambda d: _many(d, JACKS, dx=-3.8)),
    'a pad at a tail slot': ('pad copper to a tail slot', lambda d: _part(d, 'RV1', dx=-2.8, dy=5.0)),
    'a jack past the card side': ('front bodies inside the card', lambda d: _many(d, JACKS, dx=-0.6)),
    'a card that is too tall': ('card height', lambda d: _set(d, 'card', y1=d['card'][4] + 0.2)),
    'a card that is too wide': ('card inside the 60.96 slot', lambda d: _set(d, 'card', x1=d['card'][3] + 0.3)),
    'a card at the rail': ('card away from the rails', lambda d: _set(d, 'card', y0=9.1)),
    'a panel wider than 12HP': ('panel width', lambda d: _set(d, 'face', x1=61.0)),
    'a shifted panel hole': ('panel hole centre', lambda d: _part(d, 'J3', dx=0.1, bore=False)),
    'a small jack hole': ('jack thread', lambda d: _hole(d, 'J3', 6.2)),
    'a wide jack hole': ('jack step', lambda d: _hole(d, 'J3', 9.0)),
    'a small shaft hole': ('potentiometer shaft', lambda d: _hole(d, 'RV3', 6.4)),
    'a large shaft hole': ('panel material beside a hole', lambda d: _hole(d, 'RV4', 13.0)),
    'a window beside a jack hole': ('panel material between', lambda d: _move(d, 'windows', 0, dx=-1.5)),
    'a shifted screw slot': ('screw slots where', lambda d: _slot(d, 'H1', dx=-0.1)),
    'a screw slot at the side': ('beside a screw slot', lambda d: _slot(d, 'H2', dx=-0.4)),
    'a glass against the jacks': ('jack body to the glass', lambda d: _move(d, 'glass', 1, dx=-0.3)),
    'a glass against the potentiometers': ('potentiometer body to the glass', lambda d: _move(d, 'glass', 1, dx=1.6)),
    'two glasses on each other': ('glass to the next glass', lambda d: _move(d, 'glass', 1, dy=-7.5)),
    'a window that hides pixels': ('window around the visible pixels', lambda d: _move(d, 'windows', 2, dx=0.1)),
    'a window past the glass': ('glass covers the window', lambda d: _move(d, 'windows', 2, dx=-0.4)),
    'a washer over the window': ('window beside a washer', lambda d: _part(d, 'J4', dx=1.5)),
    'a knob over the window': ('window beside a knob', lambda d: _part(d, 'RV4', dx=-7.0)),
    'a screw slot near a front part': ('screw head to a washer', lambda d: _slot(d, 'H1', dy=10.0)),
    'a screw at the panel side': ('screw head inside', lambda d: _slot(d, 'H1', dx=3.0)),
    'a washer past the panel side': ('washer inside', lambda d: _many(d, JACKS, dx=-1.0)),
    'a knob past the panel side': ('knob inside', lambda d: _many(d, KNOBS, dx=5.0)),
    'knobs that touch': ('knob to the next knob', lambda d: _part(d, 'RV2', dy=-7.5)),
    'plugs that touch in a column': ('8 mm plug to the next plug', lambda d: _part(d, 'J5', dy=-5.2)),
    'a knob against the module next door': ('plug of the same module next door', lambda d: _many(d, KNOBS, dx=5.0)),
    'a part on a potentiometer joint': ('rear part to a pad soldered by hand', lambda d: _part(d, 'C301', dx=2.2, dy=-6.0)),
    'two rear parts on each other': ('next rear part', lambda d: _part(d, 'C410', dx=d['parts']['C411']['x'] - d['parts']['C410']['x'], dy=d['parts']['C411']['y'] - d['parts']['C410']['y'])),
    'a part past the card side': ('rear parts inside', lambda d: _part(d, 'U3', dx=30.0)),
    'a part over a tail slot': ('rear part to a tail slot', lambda d: _part(d, 'J12', dx=4.0)),
    'a shroud past the card end': ('shroud inside the card', lambda d: _part(d, 'P1', dy=0.4)),
    'a shroud at the jacks': ('shroud to a pad', lambda d: _part(d, 'P1', dx=-7.0)),
    'a part against the shroud': ('beside the shroud', lambda d: _part(d, 'P1', dy=-0.7)),
    'a tall rear part': ('tallest surface-mount part', lambda d: _part(d, 'C2', raised=7.0)),
    'a header behind the jack joints': ('colliding bodies', lambda d: _part(d, 'P1', dx=-12.0)),
    'a module that reaches next door': ('collisions with the same module next door', lambda d: _many(d, KNOBS, dx=5.0)),
    'a cable past the panel side': ('cable socket inside', lambda d: _part(d, 'P1', dx=30.0)),
    'a cable at the rail': ('lower rail line', lambda d: _part(d, 'P1', dy=2.3)),
    'a USB connector inside the card': ('mouth of the USB', lambda d: _part(d, 'J10', dy=0.6)),
    'a button beside a tall part': ('BOOT and RUN', lambda d: _part(d, 'SW1', dx=d['parts']['L1']['x'] - d['parts']['SW1']['x'], dy=d['parts']['L1']['y'] - d['parts']['SW1']['y'] - 5.0)),
    'debug pads under the power cable': ('debug pads', lambda d: _part(d, 'P2', dy=40.0)),
    'a distant 100 nF capacitor': ('100 nF within', lambda d: _part(d, 'C410', dx=6.0)),
    'a distant tap': ('1 M of a row', lambda d: _part(d, 'R204', dx=6.0)),
    'a distant core coil': ('core converter', lambda d: _part(d, 'L401', dy=-4.0)),
    'a distant converter capacitor': ('12 V converter', lambda d: _part(d, next(r for r, p in spec.placed().items() if p['Role'] == 'converter input, at its pins'), dx=4.0)),
    'a warm part at the input amplifier': ('away from the warm parts', lambda d: _part(d, 'D3', dx=d['parts']['U2']['x'] - d['parts']['D3']['x'], dy=d['parts']['U2']['y'] - d['parts']['D3']['y'] + 6.0)),
    'a potentiometer with swapped ends': ('clockwise end', _swap_ends),
    'a potentiometer turned around': ('clockwise end', lambda d: _part(d, 'RV2', rot=90.0)),
    'knobs of a row exchanged': ('clockwise end', lambda d: _part(d, 'RV1', nets=d['parts']['RV2']['nets'])),
    'screen connectors exchanged': ('row of the parts', lambda d: (_part(d, 'J11', dy=27.36), _part(d, 'J12', dy=-27.36))),
    'a jack track across the board': ('stay in the jack column', lambda d: _track(d, 'CH2', (5.0, 40.0), (20.0, 40.0))),
    'a clock beside a jack track': ('jack signals away', lambda d: d['tracks'].update(SCL1=[*d['tracks']['SCL1'], ((a := d['tracks']['CH3'][0])[0], a[1], 0.15, a[3])])),
    'a long summing node': ('summing nodes shorter', lambda d: _track(d, 'SUM1', (8.0, 20.0), (8.0, 90.0))),
    'a clock beside a summing node': ('summing nodes away', lambda d: d['tracks'].update(SCL1=[*d['tracks']['SCL1'], ((a := d['tracks']['SUM3'][0])[0], a[1], 0.15, a[3])])),
    'a thick panel': ('drawn panel thickness', lambda d: d.update(panel_t=3.0)),
    'a thick card': ('beyond the card face', lambda d: d.update(card_t=3.0)),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutate', action='store_true')
    ap.add_argument('--report', action='store_true', help='print every value as a Markdown table')
    a = ap.parse_args()
    good = read()
    rows = measure(good)
    if a.report:
        print('| Check | Nominal | Left after allowance | Allowance |\n| --- | --- | --- | --- |')
        for name, nominal, left, why in rows:
            print(f'| {name[0].upper() + name[1:]} | {nominal:.3f} | {left:.3f} | {why} |')
    for line in reported(good):
        print('REPORT', line)
    if bad := failures(good):
        print('\n'.join(f'FAIL {b}' for b in bad))
        return 1
    print(f'PASS fit: {len(rows)} checks on the committed board and panel')
    for label, (want, change) in MUTATIONS.items() if a.mutate else ():
        d = copy.deepcopy(good)
        change(d)
        hit = [f for f in failures(d) if want in f]
        if not hit:
            print(f'FAIL accepts {label}: {failures(d)}')
            return 1
        print(f'PASS rejects {label}: {hit[0]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
