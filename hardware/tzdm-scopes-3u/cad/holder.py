"""The printed screen holder, and the screens with their folded tails for the 3D view. Needs numpy, shapely and trimesh.

Four equal holders stand on the front of the board. Two pegs fix each one, a rim keeps the glass in place, and soft foam
presses the glass against the panel. write() makes one STL and one STEP file from the same faces.

Trial design: nothing has been printed. Heights count from the front face of the board, x as in layout.py, y from the middle of the tail.
"""
from __future__ import annotations

import math
from pathlib import Path
import struct

import numpy as np
import shapely
from shapely import set_precision
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

import layout as L

GAP = 10.0                      # board to panel: the jack body with its step
PEG_D, PEG_L = 1.9, 1.4
NOTCH_H = 2.5                   # room for solder joints of P1, P2 and J10 under the upper and lower wall
PLATE = (5.7, 7.1)              # the foam lies on the plate
RIM_TOP = 9.4                   # below the glass front at 10.0
FOAM_T = 2.0                    # uncompressed; the nominal room is 10.0 - 1.56 - 7.1 = 1.34
FOAM_W, FOAM_H = 20.0, 8.0      # small and soft, because its force bends the board away from the panel

_GY = L.GLASS_Y[0] - L.TAIL_Y[0]        # middle of the glass from the middle of the tail
GLASS = (L.GLASS_X, _GY - L.GLASS_H / 2, L.GLASS_X + L.GLASS_W, _GY + L.GLASS_H / 2)
RECESS = box(GLASS[0] - 0.2, GLASS[1] - 0.2, GLASS[2] + 0.2, GLASS[3] + 0.2)
BODY = box(10.0, GLASS[1] - 1.2, 47.5, GLASS[3] + 1.2)          # clear of the jack bodies at 9.5 and the potentiometers at 48.5
TAB = box(8.6, -0.35, 10.5, 1.65)                               # left stop of the glass, between the two jack bodies of the row
TAIL_ROOM = box(41.4, -7.2, 48.0, 7.4)
FEET = [box(10.0, 6.9, 14.5, BODY.bounds[3]), box(10.0, -6.5, 11.6, 7.0), box(36.5, BODY.bounds[1], 41.4, -5.5), box(36.5, 6.2, 41.4, BODY.bounds[3])]
WALLS = [box(10.0, BODY.bounds[1], 41.4, BODY.bounds[1] + 1.6), box(10.0, BODY.bounds[3] - 1.6, 41.4, BODY.bounds[3]), box(10.0, BODY.bounds[1], 11.6, BODY.bounds[3])]
PEGS = [Point(x, round(y - L.TAIL_Y[0], 3)).buffer(PEG_D / 2, 8) for x, y in L.PEGS[:2]]


def layers():
    """[(lower height, upper height, outline)] from the pegs up."""
    grid = lambda shape: set_precision(shape, 0.001)
    return [(-PEG_L, 0.0, grid(unary_union(PEGS))), (0.0, NOTCH_H, grid(unary_union(FEET))), (NOTCH_H, PLATE[0], grid(unary_union(FEET + WALLS))),
            (*PLATE, grid(unary_union([BODY.difference(TAIL_ROOM), TAB]))), (PLATE[1], RIM_TOP, grid(unary_union([BODY, TAB]).difference(RECESS).difference(TAIL_ROOM)))]


# --- one solid from the outlines ------------------------------------------------------------------------------

def _polygons(shape):
    return [g for g in getattr(shape, 'geoms', [shape]) if g.geom_type == 'Polygon' and g.area > 1e-6]


def faces():
    """Outward faces as lists of closed rings [(x, y, z)], the first ring outside, the others holes. Right-handed: y points up."""
    stack = layers()
    corners = {(round(x, 3), round(y, 3)) for *_, s in stack for x, y in shapely.get_coordinates(unary_union([t.boundary for *_, t in stack]))}

    def ring(coords, ccw):
        """The ring with every corner of the other layers that lies on it, so that neighbouring faces share their edges."""
        out = []
        for a, b in zip(coords, coords[1:]):
            on = [(math.dist(a, p), p) for p in corners if abs(math.dist(a, p) + math.dist(p, b) - math.dist(a, b)) < 1e-7]
            out += [p for _, p in sorted(on)[:-1]]
        out = [(x, -y) for x, y in out]
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(out, out[1:] + out[:1]))
        return out if (area > 0) == ccw else out[::-1]

    rings = lambda p, up: [ring([(round(x, 3), round(y, 3)) for x, y in r.coords], (i == 0) == up) for i, r in enumerate((p.exterior, *p.interiors))]
    out = []
    for z0, z1, shape in stack:
        for p in _polygons(shape):
            for r in rings(p, True):
                out += [[[(*a, z0), (*b, z0), (*b, z1), (*a, z1)]] for a, b in zip(r, r[1:] + r[:1])]
    levels = [(None, stack[0]), *zip(stack, stack[1:]), (stack[-1], None)]
    for low, high in levels:
        z = high[0] if high else low[1]
        a, b = (s[2] if s else Polygon() for s in (low, high))
        for shape, up in ((a.difference(b), True), (b.difference(a), False)):
            out += [[[(*q, z) for q in r] for r in rings(p, up)] for p in _polygons(set_precision(shape, 0.001))]
    return out


def triangles(solid) -> np.ndarray:
    out = []
    for face in solid:
        r = face[0]
        if len({p[2] for p in r}) > 1:
            out += [(r[0], r[1], r[2]), (r[0], r[2], r[3])]
            continue
        z, up = r[0][2], sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1])) > 0
        for t in shapely.constrained_delaunay_triangles(Polygon([p[:2] for p in r], [[p[:2] for p in h] for h in face[1:]])).geoms:
            q = [(round(x, 3), round(y, 3), z) for x, y in list(t.exterior.coords)[:3]]
            ccw = (q[1][0] - q[0][0]) * (q[2][1] - q[0][1]) - (q[1][1] - q[0][1]) * (q[2][0] - q[0][0]) > 0
            out.append(tuple(q if ccw == up else q[::-1]))
    return np.array(out)


def stl(tris: np.ndarray) -> bytes:
    out = [b'tzdm-scopes screen holder, millimetres'.ljust(80), struct.pack('<I', len(tris))]
    for t in tris:
        n = np.cross(t[1] - t[0], t[2] - t[0])
        out.append(struct.pack('<12fH', *(n / np.linalg.norm(n)), *t.ravel(), 0))
    return b''.join(out)


def step(solid) -> str:
    """AP214 boundary representation with plane faces."""
    lines, points, corners, edges = [], {}, {}, {}

    def add(text):
        lines.append(f'#{len(lines) + 1}={text};')
        return f'#{len(lines)}'

    real = lambda v: f'{v:.6f}'.rstrip('0') if v else '0.'
    vec = lambda kind, v: add(f"{kind}('',({','.join(real(round(float(c), 9) + 0.0) for c in v)}))")

    def corner(p):
        if p not in corners:
            points[p] = vec('CARTESIAN_POINT', p)
            corners[p] = add(f"VERTEX_POINT('',{points[p]})")
        return corners[p]

    def edge(a, b):
        if (b, a) in edges:
            return add(f"ORIENTED_EDGE('',*,*,{edges[b, a]},.F.)")
        if (a, b) not in edges:
            va, vb, d = corner(a), corner(b), np.subtract(b, a) / math.dist(a, b)
            line = add(f"LINE('',{points[a]},{add(f'''VECTOR('',{vec('DIRECTION', d)},1.)''')})")
            edges[a, b] = add(f"EDGE_CURVE('',{va},{vb},{line},.T.)")
        return add(f"ORIENTED_EDGE('',*,*,{edges[a, b]},.T.)")

    shells = []
    for face in solid:
        r = face[0]
        normal = np.sum([np.cross(a, b) for a, b in zip(r, r[1:] + r[:1])], axis=0)
        along = np.subtract(r[1], r[0]) / math.dist(r[1], r[0])
        bounds = []
        for i, q in enumerate(face):
            loop = add(f"EDGE_LOOP('',({','.join([edge(a, b) for a, b in zip(q, q[1:] + q[:1])])}))")
            bounds.append(add(f"{'FACE_BOUND' if i else 'FACE_OUTER_BOUND'}('',{loop},.T.)"))
        frame = add(f"AXIS2_PLACEMENT_3D('',{points[r[0]]},{vec('DIRECTION', normal / np.linalg.norm(normal))},{vec('DIRECTION', along)})")
        shells.append(add(f"ADVANCED_FACE('',({','.join(bounds)}),{add(f'''PLANE('',{frame})''')},.T.)"))
    brep = add(f"MANIFOLD_SOLID_BREP('screen holder',{add(f'''CLOSED_SHELL('',({','.join(shells)}))''')})")
    origin = add(f"AXIS2_PLACEMENT_3D('',{vec('CARTESIAN_POINT', (0, 0, 0))},{vec('DIRECTION', (0, 0, 1))},{vec('DIRECTION', (1, 0, 0))})")
    units = [add('(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))'), add('(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))'),
             add('(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())')]
    fuzz = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(0.0001),{units[0]},'distance_accuracy_value','')")
    context = add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({fuzz}))GLOBAL_UNIT_ASSIGNED_CONTEXT(({','.join(units)}))REPRESENTATION_CONTEXT('',''))")
    shape = add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('',({origin},{brep}),{context})")
    app = add("APPLICATION_CONTEXT('automotive design')")
    add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,{app})")
    product = add(f"PRODUCT('tzdm-scopes-screen-holder','tzdm-scopes screen holder','',({add(f'''PRODUCT_CONTEXT('',{app},'mechanical')''')}))")
    formation = add(f"PRODUCT_DEFINITION_FORMATION('','',{product})")
    definition = add(f"PRODUCT_DEFINITION('design','',{formation},{add(f'''PRODUCT_DEFINITION_CONTEXT('part definition',{app},'design')''')})")
    add(f"SHAPE_DEFINITION_REPRESENTATION({add(f'''PRODUCT_DEFINITION_SHAPE('','',{definition})''')},{shape})")
    head = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('tzdm-scopes screen holder, trial'),'2;1');\nFILE_NAME('screen-holder.step','','','','','','');\n"
            "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n")
    return head + '\n'.join(lines) + '\nENDSEC;\nEND-ISO-10303-21;\n'


def write(folder: Path) -> None:
    folder.mkdir(exist_ok=True)
    solid = faces()
    (folder / 'screen-holder.stl').write_bytes(stl(triangles(solid)))
    (folder / 'screen-holder.step').write_text(step(solid))


# --- the folded tail ------------------------------------------------------------------------------------------

TAIL_L, TAIL_T = 21.0, 0.15             # +/-0.3; thickness without the stiffener is a trial value
TAIL_WIDE = (7.3, -6.4, 4.4)            # length, upper and lower edge of the wide part, measured from the line work of the drawing
TAIL_NARROW = 4.5
TAIL_Z = GAP - 0.4                      # the tail leaves the glass near its front, measured from the side view
ENTRY = 5.10                            # connector: contact pads to the front of the body
INSERTED = 2.10
ENTRY_Z = -L.BOARD_T - 0.9              # height of the opening behind the board, from the side view of the connector


def tail_path():
    """[(x, height)] of the tail from the glass to its end in the connector, bends as short straight pieces."""
    edge, slot = L.GLASS_X + L.GLASS_W, sum(L.TAIL_SLOT_X) / 2
    out = [(edge, TAIL_Z)]

    def bend(cx, cz, r, start, end, n=8):
        out.extend((cx + r * math.cos(math.radians(start + (end - start) * i / n)), cz + r * math.sin(math.radians(start + (end - start) * i / n))) for i in range(n + 1))

    bend(edge + 0.05, TAIL_Z - 0.45, 0.45, 90, 0)               # down in the gap before the potentiometers
    bend(edge - 0.1, 6.8, 0.6, 0, -90)                          # back under the glass
    bend(slot + 1.0, 5.2, 1.0, 90, 180)                         # down through the slot
    bend(slot - 1.0, ENTRY_Z + 1.0, 1.0, 0, -90)                # left into the connector
    out.append((L.CONNECTOR_X + ENTRY - INSERTED, ENTRY_Z))
    return out


def tail_length() -> float:
    p = tail_path()
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def _tail_width(s: float):
    return TAIL_WIDE[1:] if s < TAIL_WIDE[0] else (-TAIL_NARROW / 2, TAIL_NARROW / 2)


# --- 3D view --------------------------------------------------------------------------------------------------

def assembly() -> dict:
    """{node name: mesh} of holders, foam, screens and tails in the frame of model_geometry.write_glb()."""
    import trimesh
    from board_tools import ORIGIN
    out = {}

    def mesh(v, f, colour):
        m = trimesh.Trimesh((np.asarray(v, float) + (ORIGIN[0], 0, ORIGIN[1])) / 1000, np.asarray(f), process=False)
        m.visual.vertex_colors = np.tile((*colour, 255), (len(v), 1))
        return m

    def block(x0, y0, x1, y1, z0, z1, colour):
        m = trimesh.creation.box(bounds=[(x0, z0, y0), (x1, z1, y1)])
        return mesh(m.vertices, m.faces, colour)

    tris, path, up = triangles(faces()), tail_path(), L.BOARD_T
    holder = np.column_stack([tris.reshape(-1, 3)[:, 0], tris.reshape(-1, 3)[:, 2] + up, -tris.reshape(-1, 3)[:, 1]])
    for n, (tail, glass) in enumerate(zip(L.TAIL_Y, L.GLASS_Y), 1):
        name = lambda what: f'SCREEN{n}~{what}~screen~derived'
        out[f'HOLDER{n}~holder~holder~derived'] = mesh(holder + [0, 0, tail], np.arange(len(holder)).reshape(-1, 3), (92, 98, 108))
        x, y, front = L.GLASS_X, glass - L.GLASS_H / 2, up + GAP
        mid = x + L.GLASS_W / 2 - 2
        out[name('foam')] = block(mid - FOAM_W / 2, glass - FOAM_H / 2, mid + FOAM_W / 2, glass + FOAM_H / 2, up + PLATE[1], front - L.GLASS_T, (62, 64, 70))
        out[name('glass')] = block(x, y, x + L.GLASS_W, y + L.GLASS_H, front - L.GLASS_T, front, (18, 20, 26))
        r = L.WINDOW_R
        active = box(x + 1.0 + r, y + 1.0 + r, x + 1.0 + L.ACTIVE_W - r, y + 1.0 + L.ACTIVE_H - r).buffer(r, 6)
        trace = [(x + 1.0 + L.ACTIVE_W * k / 160, glass - 0.33 * L.ACTIVE_H * _wave(n, k / 160 * 3)) for k in range(161)]
        for what, shape, lift, colour in (('pixels', active, 0.02, (10, 26, 24)), ('trace', shapely.LineString(trace).buffer(0.17, 2).intersection(active), 0.05, (110, 255, 190))):
            t = [np.array(g.exterior.coords)[:3] for p in _polygons(shape) for g in shapely.constrained_delaunay_triangles(p).geoms]
            t = [q if (q[1] - q[0])[0] * (q[2] - q[0])[1] < (q[1] - q[0])[1] * (q[2] - q[0])[0] else q[::-1] for q in t]       # seen from the front
            v = np.array([(a, front + lift, b) for q in t for a, b in q])
            out[name(what)] = mesh(v, np.arange(len(v)).reshape(-1, 3), colour)
        v, f, s = [], [], 0.0
        for a, b in zip(path, path[1:]):
            y0, y1 = _tail_width(s + math.dist(a, b) / 2)
            s += math.dist(a, b)
            k = len(v)
            v += [(p[0], p[1] + up, tail + q) for p in (a, b) for q in (y0, y1)]
            f += [(k, k + 1, k + 3), (k, k + 3, k + 2), (k, k + 3, k + 1), (k, k + 2, k + 3)]
        out[name('tail')] = mesh(v, f, (196, 120, 40))
    return out


def _wave(n: int, t: float) -> float:
    """Sine, triangle, saw and a decaying burst, so that the four screens can be told apart."""
    u = t % 1.0
    return (math.sin(2 * math.pi * t), 1 - 4 * abs(u - 0.5), 2 * u - 1, math.exp(-1.2 * t) * math.sin(6 * math.pi * t))[n - 1]
