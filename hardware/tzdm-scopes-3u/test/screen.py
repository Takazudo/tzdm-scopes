#!/usr/bin/env python3
"""Screen holder, folded tail and bending of the board (numpy, shapely and trimesh).

    /usr/bin/python3 hardware/tzdm-scopes-3u/test/screen.py [--mutate] [--report]

The holder outlines come from cad/holder.py, everything around them from the committed board file. The fold of the tail, the
foam and the stiffness of FR-4 are trial values: a real screen and a printed holder have to confirm all of it.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import functools
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from shapely import affinity  # noqa: E402
from shapely.geometry import Point, box  # noqa: E402
import trimesh  # noqa: E402

import fit as F  # noqa: E402
import holder as H  # noqa: E402  (fit adds the cad folder to the path)

L, G, spec = F.L, F.G, F.spec
GLB = Path(__file__).resolve().parents[1] / f'cad/assembly/{L.VARIANT}-assembly.glb'
PRINT_TOL = 0.20                    # trial: printed outline and height
PEG_TOL = 0.10                      # trial: peg after a light clean-up, on diameter
GLASS_T_TOL = 0.10                  # EastRising drawing: 1.56 +/-0.1
FOAM_PRESSED = (0.05, 0.60)         # trial: the foam always touches, and is never crushed to its full density
FOAM_KPA = 12.0                     # softest common open-cell foam reaches this at about half its thickness; a purchase limit
FOAM_FORCE = 2.0                    # N on one screen
JOINT_TOP = 2.3                     # trial: highest solder joint of the header and of the USB shell on the front
LEGS_TOP = 4.0                      # trial: the potentiometer terminals leave the body below this height
TAIL_TOL = 0.30                     # EastRising drawing, on the length of the tail
TAIL_AIR = 0.10                     # trial room between the tail and anything else
TAIL_SPARE = 2.0                    # trial: a longer tail would press against the potentiometers
BEND_MIN = 0.40                     # trial: inner radius for a flat cable of about 0.12 mm
STIFFENER = 3.5 + 0.3               # EastRising drawing: must stay straight
INSERT_MIN = 1.5                    # trial: contact length of the tail inside the connector
FR4_E, FR4_NU = 18000.0, 0.14       # N/mm2, lower end of common FR-4 data
PUSH, PUSH_FREE = 5.0, 10.0         # trial forces on a knob, N: with every tolerance, and without


def around(d: dict) -> list[tuple[str, object, float, float]]:
    """(name, shape, lowest, highest point) of everything on the front of the board near a holder."""
    out, shape = [], lambda s: Point(s[1], s[2]).buffer(s[3] / 2, 16) if s[0] == 'circle' else box(*s[1:])
    for f in F.solids(d):
        if f['z'][0] >= 0 and f['z'][0] < L.BOARD_T + G.FRONT_Z and not f['name'].startswith('joint') and f['group'] != 'hardware':
            out.append((f'{f["ref"]} {f["name"]}', shape(f['shape']), *f['z']))
    for ref in ('P1', 'P2', 'J10'):
        p = d['parts'][ref]
        out += [(f'{ref} joint', shape(F.pad(p, n)), 0.0, JOINT_TOP) for n, q in G.pads(p['footprint']).items() if q['drill'][0] and n.split('#')[0] != 'hole']
    for ref in L.POTS:
        p = d['parts'][ref]
        out += [(f'{ref} legs', box(F.middle(F.pad(p, n))[0] - 0.6, p['y'], F.middle(F.pad(p, n))[0] + 0.6, F.middle(F.pad(p, n))[1] + 0.6), 0.0, LEGS_TOP) for n in '123']
    return out


def gap(solid, others, what=('',)) -> tuple[float, str]:
    """Smallest gap in the plane between layers [(z0, z1, outline)] and the things around them that share a height."""
    return min(((outline.distance(shape), name) for name, shape, z0, z1 in others if any(w in name for w in what)
                for a, b, outline in solid if min(b, z1) - max(a, z0) > 1e-6), default=(math.inf, 'nothing'))


def over(solid, others, what=('',)) -> float:
    """Smallest room in height above things that lie under the layers."""
    return min((a - z1 for name, shape, z0, z1 in others if any(w in name for w in what) for a, b, outline in solid
                if a >= z1 - 1e-6 and outline.distance(shape) < PRINT_TOL), default=math.inf)


@functools.cache
def plate():
    """Bending of the board: (solver, number of the nodes). A thin plate of rectangular elements, 2 mm wide, held where the nuts press the jacks to the panel."""
    nx, ny = 30, 55
    a, b = L.BOARD_W / nx / 2, L.BOARD_H / ny / 2

    def terms(x, y):
        value = [[1, x, y, x * x, x * y, y * y, x ** 3, x * x * y, x * y * y, y ** 3, x ** 3 * y, x * y ** 3],
                 [0, 1, 0, 2 * x, y, 0, 3 * x * x, 2 * x * y, y * y, 0, 3 * x * x * y, y ** 3], [0, 0, 1, 0, x, 2 * y, 0, x * x, 2 * x * y, 3 * y * y, x ** 3, 3 * x * y * y]]
        curve = [[0, 0, 0, 2, 0, 0, 6 * x, 2 * y, 0, 0, 6 * x * y, 0], [0, 0, 0, 0, 0, 2, 0, 0, 2 * x, 6 * y, 0, 6 * x * y], [0, 0, 0, 0, 2, 0, 0, 4 * x, 4 * y, 0, 6 * x * x, 6 * y * y]]
        return value, np.array(curve, float)

    corners = ((-a, -b), (a, -b), (a, b), (-a, b))
    back = np.linalg.inv(np.array([line for x, y in corners for line in terms(x, y)[0]], float))
    stiff = FR4_E * L.BOARD_T ** 3 / 12 / (1 - FR4_NU ** 2) * np.array([[1, FR4_NU, 0], [FR4_NU, 1, 0], [0, 0, (1 - FR4_NU) / 2]])
    one = np.zeros((12, 12))
    for g, wg in zip((-math.sqrt(0.6), 0, math.sqrt(0.6)), (5 / 9, 8 / 9, 5 / 9)):
        for h, wh in zip((-math.sqrt(0.6), 0, math.sqrt(0.6)), (5 / 9, 8 / 9, 5 / 9)):
            c = terms(a * g, b * h)[1] @ back
            one += wg * wh * a * b * c.T @ stiff @ c
    node = lambda i, j: j * (nx + 1) + i
    full = np.zeros((3 * (nx + 1) * (ny + 1),) * 2)
    for i in range(nx):
        for j in range(ny):
            at = [3 * node(*q) + k for q in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)) for k in range(3)]
            full[np.ix_(at, at)] += one
    body = lambda x, y: any(abs(x - q[0]) <= 4.5 and -4.5 <= y - q[1] <= 6.0 for q in L.JACKS.values())
    free = [3 * node(i, j) + k for j in range(ny + 1) for i in range(nx + 1) for k in range(3) if not body(L.BOARD_X[0] + 2 * a * i, L.BOARD_Y[0] + 2 * b * j)]
    inverse = np.linalg.inv(full[np.ix_(free, free)])
    place = {n: k for k, n in enumerate(free)}
    number = lambda x, y: 3 * node(round((x - L.BOARD_X[0]) / 2 / a), round((y - L.BOARD_Y[0]) / 2 / b))
    return inverse, place, number


def bend(loads) -> 'callable':
    """loads: [(x, y, N)] towards the rear. Returns f(x, y) = (mm to the rear, slope)."""
    inverse, place, number = plate()
    force = np.zeros(len(place))
    for x, y, n in loads:
        force[place[number(x, y)]] += n
    moved = inverse @ force
    return lambda x, y: (moved[place[number(x, y)]], math.hypot(*(moved[place[number(x, y) + k]] for k in (1, 2))))


def shaft(d: dict, force: float) -> tuple[float, float]:
    """(mm that the board gives way, mm that a shaft moves sideways at the panel front) for the worst knob, with the foam pressing on all four screens."""
    foam = [(L.GLASS_X + L.GLASS_W / 2 - 2 + dx, y + dy, FOAM_FORCE / 4) for y in L.GLASS_Y for dx in (-6, 6) for dy in (-3, 3)]
    out = []
    for ref in L.POTS:
        p = d['parts'][ref]
        back, slope = bend(foam + [(p['x'] + dx, p['y'] + dy, force / 4) for dx in (-4, 4) for dy in (-4, 4)])(p['x'], p['y'])
        out.append((back, slope * (G.FRONT_Z + d['panel_t'])))
    return max(b for b, _ in out), max(s for _, s in out)


def tail_solid(path):
    """The tail as thin upright layers [(z0, z1, outline)] around the middle of its row."""
    out, run = [], 0.0
    half = H.TAIL_T / 2
    for a, b in zip(path, path[1:]):
        n = max(1, math.ceil(math.dist(a, b) / 0.25))
        for k in range(n):
            p, q = ((a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n) for t in (k, k + 1))
            y0, y1 = H._tail_width(run)
            run += math.dist(p, q)
            out.append((min(p[1], q[1]) - half, max(p[1], q[1]) + half, box(min(p[0], q[0]) - half, y0, max(p[0], q[0]) + half, y1)))
    return out


def measure(d: dict) -> list[tuple[str, float, float, str]]:
    """(check, nominal, what is left after the allowance, meaning of the allowance). Left over below 0 fails."""
    rows = []

    def row(name, nominal, allowance, why):
        rows.append((name, round(float(nominal), 3) + 0.0, round(float(nominal) - allowance, 3) + 0.0, why))

    layers, near, path = H.layers(), around(d), H.tail_path()
    placed = [[(a, b, affinity.translate(s, 0, y)) for a, b, s in layers] for y in L.TAIL_Y]
    worst = lambda what: min(gap(p[1:], near, what)[0] for p in placed)
    row('holder to a jack body', worst([f'J{n} ' for n in range(1, 9)]), PRINT_TOL / 2 + F.BODY_TOL + F.AXIS_ERR, 'print 0.10, body 0.15, position 0.10')
    row('holder to a potentiometer body or its legs', worst(['RV']), PRINT_TOL / 2 + F.POT_TOL / 2 + F.AXIS_ERR, 'print 0.10, body 0.15, position 0.10')
    row('holder beside the solder joints of the header and the USB connector', worst(['joint']), PRINT_TOL + F.AXIS_ERR, 'print 0.20, position 0.10')
    row('holder above those joints and the potentiometer legs', min(over(p[1:], near, ('joint', 'legs')) for p in placed), PRINT_TOL, 'print 0.20')
    row('holder to the next holder', min(a[2].distance(b[2]) for p, q in zip(placed, placed[1:]) for a in p for b in q), 2 * PRINT_TOL, 'print 0.20 both')
    row('holder feet on the board, clear of the tail slots', min(placed[n][1][2].distance(box(*s[1:])) for n, s in enumerate(d['slots'])), F.ROUTE_TOL + F.AXIS_ERR, 'routed edge 0.20, position 0.10')
    pegs = [Point(x, y) for x, y, _ in d['pegs'].values()]
    ends = [g.centroid for p in placed for g in p[0][2].geoms]
    row('peg on its hole (0.01 limit)', 0.01 - max(min(e.distance(q) for q in pegs) for e in ends) if len(ends) == 8 else -1.0, 0.0, 'none')
    row('peg in its hole, radial', (min(h[2] for h in d['pegs'].values()) - H.PEG_D) / 2, PEG_TOL / 2 + 0.05, 'peg 0.10 on diameter, distance of the two pegs 0.05')
    row('peg shorter than the board', d['card_t'] - H.PEG_L, 0.1 * d['card_t'], 'card 10 %')
    turned = [(a, b, affinity.rotate(s, 180, origin=(sum(x for x, _ in L.PEGS[:2]) / 2, 0))) for a, b, s in layers]
    row('a holder put in the wrong way round hits the jacks', max(0.0, *(s.intersection(affinity.translate(shape, 0, -L.TAIL_Y[1])).area for name, shape, z0, z1 in near if name[:2] in ('J3', 'J4') for a, b, s in turned)), 5.0, 'at least 5 mm2 of overlap')

    # Glass, foam and height
    glass = box(*H.GLASS)
    rim = layers[-1][2]
    row('glass in its recess', rim.distance(glass), 0.10 + PRINT_TOL / 2, 'glass 0.10, print 0.10')
    row('rim holds the glass on three sides', min(rim.intersection(box(*side)).area for side in ((H.GLASS[0] - 1.5, -2, H.GLASS[0], 3), (15, H.GLASS[1] - 1.5, 35, H.GLASS[1]), (15, H.GLASS[3], 35, H.GLASS[3] + 1.5))), 1.0, 'at least 1 mm2 of wall')
    height = G.FRONT_Z
    row('rim beside the glass, in height', H.RIM_TOP - (height - L.GLASS_T), F.BODY_TOL + GLASS_T_TOL + PRINT_TOL, 'jack 0.15, glass 0.10, print 0.20')
    row('rim behind the panel', height - H.RIM_TOP, F.BODY_TOL + PRINT_TOL, 'jack 0.15, print 0.20')
    room = height - L.GLASS_T - H.PLATE[1]
    spread = F.BODY_TOL + GLASS_T_TOL + PRINT_TOL
    row('foam touches at the widest gap', 1 - (room + spread) / H.FOAM_T, FOAM_PRESSED[0], f'jack 0.15, glass 0.10, print 0.20, trial {FOAM_PRESSED[0]:.0%} pressed')
    row('foam is not crushed at the narrowest gap', (room - spread) / H.FOAM_T, 1 - FOAM_PRESSED[1], f'the same, trial {FOAM_PRESSED[1]:.0%} pressed')
    row('foam force on one screen, N', FOAM_FORCE, H.FOAM_W * H.FOAM_H * FOAM_KPA / 1000, f'{H.FOAM_W:g} x {H.FOAM_H:g} mm of foam with at most {FOAM_KPA:g} kPa')
    foam, plate_shape = affinity.translate(box(-H.FOAM_W / 2, -H.FOAM_H / 2, H.FOAM_W / 2, H.FOAM_H / 2), H.GLASS[0] + L.GLASS_W / 2 - 2, 0.135), layers[3][2]
    row('foam on the plate', foam.distance(plate_shape.boundary) if plate_shape.contains(foam) else -1.0, 0.5, 'trial 0.5')

    # Tail
    tail, long = tail_solid(path), H.tail_length()
    middle = [(name, affinity.translate(shape, 0, -L.TAIL_Y[n // 2]), z0, z1) for name, shape, z0, z1 in near if name.startswith('RV') for n in [int(name[2]) - 1]]
    row('tail to a potentiometer body', gap(tail, [m for m in middle if 'legs' not in m[0]])[0], TAIL_AIR + F.POT_TOL / 2 + F.AXIS_ERR + F.GLASS_TOL, 'air 0.10, body 0.15, position 0.10, glass 0.20')
    row('tail to a potentiometer leg', gap(tail, [m for m in middle if 'legs' in m[0]])[0], TAIL_AIR + F.AXIS_ERR, 'air 0.10, position 0.10')
    row('tail to the holder', min(outline.distance(s) for a, b, s in tail[8:] for z0, z1, outline in layers[1:] if min(b, z1) - max(a, z0) > 1e-6), TAIL_AIR + PRINT_TOL / 2, 'air 0.10, print 0.10')
    x0, y0, x1, y1 = affinity.translate(box(*d['slots'][0][1:]), 0, -L.TAIL_Y[0]).bounds
    passing = [s.bounds for a, b, s in tail if a < 0 and b > -d['card_t']]
    row('tail inside its slot in the board', min(min(s[0] - x0, x1 - s[2], s[1] - y0, y1 - s[3]) for s in passing), TAIL_AIR + F.ROUTE_TOL / 2 + F.AXIS_ERR, 'air 0.10, routed edge 0.10, position 0.10')
    row('tail long enough for the fold', H.TAIL_L - long, TAIL_TOL, 'drawing 0.30')
    row('tail not much too long', TAIL_SPARE - (H.TAIL_L - long), TAIL_TOL, 'drawing 0.30, trial 2.0')
    turns = [(math.dist(p, q) / 2) / math.sin(t / 2) for p, q, r in zip(path, path[1:], path[2:]) if (t := abs((math.atan2(r[1] - q[1], r[0] - q[0]) - math.atan2(q[1] - p[1], q[0] - p[0]) + math.pi) % (2 * math.pi) - math.pi)) > 0.1]
    row('smallest bend radius of the tail', min(turns), BEND_MIN, 'trial 0.4')
    row('stiffened end of the tail stays straight', path[-2][0] - path[-1][0], STIFFENER, 'drawing 3.5 + 0.3')
    row('tail inside the connector', H.INSERTED, TAIL_TOL / 2 + INSERT_MIN, 'position 0.15, trial 1.5')
    plugs = [d['parts'][f'J{10 + n}'] for n in spec.ROWS]
    row('connectors at the tails, opening towards the slot', -max(abs((F.pad(p, '1')[2] + F.pad(p, '1')[4] + F.pad(p, '8')[2] + F.pad(p, '8')[4]) / 4 - y) for p, y in zip(plugs, L.TAIL_Y))
        + 0.01 if all(F.pad(p, 'M')[1] > F.pad(p, '1')[1] and F.pad(p, '1')[2] > F.pad(p, '8')[2] for p in plugs) else -1.0, 0.0, 'contact 1, the backlight, is the lowest one on the drawing; 0.01 off its tail at most')

    # Bending of the board, which only the jack nuts hold
    play = min(b[2] for r, b in d['bores'].items() if r in L.POTS) / 2 - F.POT['shaft_d'] / 2
    row(f'shaft inside its hole with {PUSH:g} N on any knob', play - shaft(d, PUSH)[1], F.BORE_TOL / 2 + 2 * F.AXIS_ERR, 'hole 0.10 on diameter, position 0.20; the foam presses as well')
    row(f'the same with {PUSH_FREE:g} N, without tolerances', play - shaft(d, PUSH_FREE)[1], 0.0, 'none')

    solid = trimesh.Trimesh(**trimesh.triangles.to_kwargs(H.triangles(H.faces())))
    solid.merge_vertices()
    volume = sum((b - a) * s.area for a, b, s in layers)
    row('printed file is one closed body with the volume of its outlines', 0.0 if solid.is_watertight and solid.is_winding_consistent and solid.body_count == 1 and abs(solid.volume - volume) < 0.01 else -1.0, 0.0, 'none')
    return rows


@contextmanager
def changed(target, **values):
    old = {k: getattr(target, k) for k in values}
    try:
        for k, v in values.items():
            setattr(target, k, v)
        yield
    finally:
        for k, v in old.items():
            setattr(target, k, v)


def _path(change):
    old = H.tail_path
    return dict(tail_path=lambda: change(old()))


shifted = lambda shape, dx=0.0, dy=0.0: affinity.translate(shape, dx, dy)
FAULTS = {      # changes of cad/holder.py
    'a holder against the jacks': ('holder to a jack body', dict(BODY=box(9.8, *H.BODY.bounds[1:]))),
    'a wide tab between the jacks': ('holder to a jack body', dict(TAB=box(8.6, -0.5, 10.5, 2.4))),
    'a holder against the potentiometers': ('holder to a potentiometer', dict(BODY=box(*H.BODY.bounds[:2], 48.4, H.BODY.bounds[3]))),
    'a foot on the joints of the header': ('holder beside the solder joints', dict(FEET=[*H.FEET, box(15, 6.9, 30, 11)])),
    'a low wall over the header': ('holder above those joints', dict(NOTCH_H=2.4)),
    'holders that touch': ('holder to the next holder', dict(BODY=box(H.BODY.bounds[0], -13.6, H.BODY.bounds[2], 13.6))),
    'a foot over the tail slot': ('clear of the tail slots', dict(FEET=[*H.FEET, box(36.5, -5, 43, 0)])),
    'a moved peg': ('peg on its hole', dict(PEGS=[shifted(H.PEGS[0], 0.2), H.PEGS[1]])),
    'a thick peg': ('peg in its hole', dict(PEG_D=2.1)),
    'a long peg': ('peg shorter', dict(PEG_L=1.6)),
    'a small recess': ('glass in its recess', dict(RECESS=box(*H.GLASS))),
    'a rim without side walls': ('rim holds the glass', dict(RECESS=box(H.RECESS.bounds[0], -20, H.RECESS.bounds[2], 20))),
    'a low rim': ('rim beside the glass', dict(RIM_TOP=8.7)),
    'a high rim': ('rim behind the panel', dict(RIM_TOP=9.8)),
    'thin foam': ('foam touches', dict(FOAM_T=1.5)),
    'thick foam': ('foam is not crushed', dict(FOAM_T=3.0)),
    'a large foam pad': ('foam force', dict(FOAM_W=29.0, FOAM_H=15.0)),
    'foam past the plate': ('foam on the plate', dict(FOAM_W=36.0, FOAM_H=4.0)),
    'a wide loop of the tail': ('tail to a potentiometer body', _path(lambda p: [(x + 1.2 * (z > 5 and x > 46.7), z) for x, z in p])),
    'a wide tail at the terminals': ('tail to a potentiometer leg', _path(lambda p: [(x + 7.0, z) for x, z in p]) | dict(TAIL_NARROW=8.4)),
    'a tail through the plate': ('tail to the holder', dict(TAIL_ROOM=box(43.9, -7.2, 48.0, 7.4))),
    'a tail beside its slot': ('tail inside its slot', _path(lambda p: [(x - 0.8 * (z < 4), z) for x, z in p])),
    'a short tail': ('tail long enough', dict(TAIL_L=19.4)),
    'a long tail': ('not much too long', dict(TAIL_L=23.0)),
    'a sharp fold': ('smallest bend radius', _path(lambda p: [q for q in p if not 0.0 < q[0] - 46.75 < 0.4])),
    'a bend at the stiffener': ('stiffened end', _path(lambda p: [*p[:-1], (p[-2][0] - 3.0, p[-1][1])])),
    'a tail that barely enters': ('inside the connector', dict(INSERTED=1.4)),
}


def model_faults(shift: float = 0.0) -> list[str]:
    """Screens of the 3D assembly that do not stand at their window behind the panel face."""
    scene = trimesh.load(str(GLB), force='scene')
    metal = [scene.geometry[g].bounds * 1000 for g in scene.geometry if g.startswith('panel')]
    left, top = min(b[0][0] for b in metal), min(b[0][2] for b in metal)
    out = []
    for n, y in enumerate(L.GLASS_Y, 1):
        low, high = scene.geometry[f'SCREEN{n}~glass~screen~derived'].bounds * 1000
        want = (left + L.GLASS_X, L.BOARD_T + H.GAP, top + y)
        have = (low[0] + shift, high[1], (low[2] + high[2]) / 2)
        if max(abs(a - b) for a, b in zip(want, have)) > 0.02:
            out.append(f'screen {n} of the 3D model stands at {[round(v, 2) for v in have]}, not at {[round(v, 2) for v in want]}')
    return out


def covered_names(up: float = 0.0) -> list[str]:
    """Names that the shaft of their pot would cover, seen straight from the front."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'shared/panel'))
    import panel_art as A
    from panel import PANEL
    radius = F.POT['knob_d'] / 2
    names = [(p, A.text(x, y - up, t, size)) for p, x, y, t, size in A.labels(PANEL) if p.kind == 'trimmer']
    return [f'the name of {p.ref} is under its shaft' for p, shape in names if shape.distance(Point(p.x, p.y)) < radius]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutate', action='store_true')
    ap.add_argument('--report', action='store_true', help='print every value as a Markdown table')
    a = ap.parse_args()
    d = F.read()
    failures = lambda data: [f'{name}: {left:+.3f} left' for name, _, left, _ in measure(data) if left < -1e-6]
    rows = measure(d)
    if a.report:
        print('| Check | Nominal | Left after allowance | Allowance |\n| --- | --- | --- | --- |')
        for name, nominal, left, why in rows:
            print(f'| {name[0].upper() + name[1:]} | {nominal:.3f} | {left:.3f} | {why} |')
    for force in (PUSH, PUSH_FREE):
        back, side = shaft(d, force)
        print(f'REPORT {force:g} N on the worst knob: the board gives way by {back:.2f} mm, the shaft moves {side:.2f} mm sideways at the panel')
    print(f'REPORT the fold needs {H.tail_length():.1f} of {H.TAIL_L:g} mm of tail')
    if bad := failures(d) + model_faults() + covered_names():
        print('\n'.join(f'FAIL {b}' for b in bad))
        return 1
    print(f'PASS screens: {len(rows)} checks of holder, tail and bending')
    if not a.mutate:
        return 0

    def expect(label, want, data):
        hit = [f for f in failures(data) if want in f]
        if not hit:
            raise SystemExit(f'FAIL accepts {label}: {failures(data)}')
        print(f'PASS rejects {label}: {hit[0]}')
    if len(model_faults(0.1)) != len(L.GLASS_Y):
        raise SystemExit('FAIL accepts displaced screens in the 3D model')
    print('PASS rejects displaced screens in the 3D model')
    if len(covered_names(3.0)) < 8:
        raise SystemExit('FAIL accepts names under the shafts')
    print('PASS rejects names under the shafts')
    for label, (want, values) in FAULTS.items():
        with changed(H, **values):
            expect(label, want, d)
    turned = {r: dict(p, rot=(p['rot'] + 180) % 360) if r == 'J12' else p for r, p in d['parts'].items()}
    expect('a connector turned around', 'connectors at the tails', dict(d, parts=turned))
    expect('small shaft holes', 'shaft inside its hole', dict(d, bores={r: (x, y, 6.8 if r in L.POTS else w) for r, (x, y, w) in d['bores'].items()}))
    with changed(H, TAB=box(20, 0, 21, 1), BODY=box(14, H.BODY.bounds[1], 35.9, H.BODY.bounds[3]), WALLS=[], FEET=[box(15, 7, 18, 9)]):
        expect('a holder that fits both ways', 'wrong way round', d)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
