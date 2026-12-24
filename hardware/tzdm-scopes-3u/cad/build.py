#!/usr/bin/env python3
"""Write every generated file from layout.py (KiCad's python + trimesh).

    /usr/bin/python3 hardware/tzdm-scopes-3u/cad/build.py [--renders DIR]

--renders also writes KiCad pictures to DIR. They are for looking at and are not committed.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
CAD = Path(__file__).resolve().parent
sys.path[:0] = [str(CAD), str(CAD.parents[1] / 'shared/gen'), str(CAD.parents[1] / 'shared/panel')]
import pcbnew  # noqa: E402

import board_tools as T  # noqa: E402
import exports as X  # noqa: E402
import holder as H  # noqa: E402
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402
import panel_art as A  # noqa: E402
from own_library import PEG_HOLE  # noqa: E402
from panel import PANEL as FACE  # noqa: E402

PCB, PANEL = CAD / f'{L.VARIANT}.kicad_pcb', CAD / f'{L.VARIANT}-panel.kicad_pcb'
LAYERS = {L.F: pcbnew.F_Cu, L.IN1: pcbnew.In1_Cu, L.IN2: pcbnew.In2_Cu, L.B: pcbnew.B_Cu}
# The planes carry the current; a pad in a pour of F.Cu or B.Cu also has its own track and via.
ONE_SPOKE = '(rule "one spoke is enough beside the planes" (condition "A.Type == \'Zone\' || B.Type == \'Zone\'") (constraint min_resolved_spokes 1))\n'


def draw_board():
    board = T.new_board(L.BOARD_T, L.VARIANT, L.REVISION, len(L.LAYERS))
    T.place_parts(board, L.VARIANT, L.positions())
    (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
    T.outline(board, x0, y0, x1, y1)
    for y in L.TAIL_Y:
        T.slot(board, L.TAIL_SLOT_X[0], y - L.TAIL_SLOT_H / 2, L.TAIL_SLOT_X[1], y + L.TAIL_SLOT_H / 2)
    for n, (x, y) in enumerate(L.PEGS, 1):
        T.peg_hole(board, f'H{n}', x, y, PEG_HOLE)
    tracks, vias = L.copper()
    for net, layer, width, points in tracks:
        T.track(board, net, points, LAYERS[layer], width)
    for net, x, y in vias:
        T.via(board, net, x, y)
    i = L.POUR_INSET
    T.pour(board, x0 + i, y0 + i, x1 - i, y1 - i, {LAYERS[k]: net for k, net in L.POURS.items()})
    silk(board)
    return board


# Names of the panel parts and of what the hand needs, each beside or behind its part: (text, x, y, angle)
LABELS = [
    ('IN 1', 6, 19.07, 0),
    ('OUT 1', 6, 32.75, 0),
    ('IN 2', 6, 46.43, 0),
    ('OUT 2', 5.8, 60.11, 0),
    ('IN 3', 6, 73.79, 0),
    ('OUT 3', 6, 87.47, 0),
    ('IN 4', 6, 101.15, 0),
    ('OUT 4', 6, 114.83, 0),
    ('V 1', 53.4, 15.64, 0),
    ('T 1', 53.4, 29.26, 0),
    ('V 2', 53.4, 42.88, 0),
    ('T 2', 53.4, 56.5, 0),
    ('V 3', 53.4, 70.12, 0),
    ('T 3', 53.4, 83.74, 0),
    ('V 4', 53.4, 97.36, 0),
    ('T 4', 53.4, 110.98, 0),
    ('SCREEN 1', 36.1, 30.27, 0),
    ('SCREEN 2', 36.1, 57.03, 0),
    ('SCREEN 3', 38.7, 85, 0),
    ('SCREEN 4', 37.6, 112.36, 0),
    ('BOOT', 28.7, 43.35, 0),
    ('RUN', 11.9, 68.5, 0),
    ('USB', 17, 13, 0),
    ('C', 23.6, 76.95, 0),
    ('G', 21.06, 76.95, 0),
    ('D', 18.52, 76.95, 0),
    ('RED STRIPE', 13.02, 108.7, 0),
    ('tzdm-scopes 3U r1', 37.4, 18.4, 0),
]
# Test points are existing pads. A short line leads from the name to its pad: (x, y, angle, line start, line end)
TEST_POINTS = {
    '+12V': (21.9, 104.8, 0, (19.57, 105), (19.72, 105)),  # C1.1
    '4V5': (30.3, 90.85, 0, (30.1, 91.68), (30.1, 91.66)),  # C5.1
    '5V': (23.98, 78.25, 0, (22.8, 78.65), (22.82, 78.65)),  # C8.1
    '3V2': (32.72, 73.6, 0, (32.72, 74.42), (32.72, 74.45)),  # C506.1
    '3V2A': (47.27, 63.85, 0, (46.27, 63.2), (46.27, 63.08)),  # C301.1
    'VBUS': (23.82, 28.6, 0, (23.82, 27.78), (23.82, 27.75)),  # C101.1
    'GND': (32.9, 99.42, 0, (32.91, 100.25), (32.91, 100.11)),  # C508.2
}


def silk(board):
    rear = pcbnew.B_SilkS
    for text, x, y, angle in LABELS:
        T.text(board, text, x, y, angle=angle)
    for name, (x, y, angle, start, end) in TEST_POINTS.items():
        T.text(board, name, x, y, angle=angle)
        T.line(board, rear, start, end)


def draw_panel():
    if faults := A.check(FACE):
        raise SystemExit('FAIL panel print: ' + '; '.join(faults))
    panel = T.new_board(L.PANEL_T, f'{L.VARIANT} panel', L.REVISION)
    T.outline(panel, 0, 0, L.PANEL_W, L.PANEL_H)
    for ref, (x, y, _) in L.FRONT.items():
        T.npth(panel, f'B{ref}', x, y, L.BORES[T.spec.placed()[ref]['footprint']], ref)
    A.screws_on(panel, FACE)
    for part in FACE.parts:
        if part.window:
            A.window_on(panel, part)
    A.print_on(panel, FACE)
    return panel


def write(board, path: Path = PCB) -> None:
    T.save(board, path, T.INTERLOCKED_JACKS + ONE_SPOKE)


def build() -> None:
    write(draw_board())
    T.panel_project(PANEL.with_suffix('.kicad_pro'))
    T.save(draw_panel(), PANEL, None)


def export() -> None:
    drawings, fab = CAD / 'drawings', CAD / 'fab'
    drawings.mkdir(exist_ok=True)
    fab.mkdir(exist_ok=True)
    X.gerbers(PCB, fab / 'gerber')
    X.gerbers(PANEL, fab / 'panel-gerber')
    X.bom(PCB, fab / f'{L.VARIANT}-bom.csv')
    X.placement(PCB, fab / f'{L.VARIANT}-placement.csv')
    X.check_placement(PCB, fab / f'{L.VARIANT}-bom.csv', fab / f'{L.VARIANT}-placement.csv')
    X.assembly_drawing(PCB, drawings / f'{L.VARIANT}-assembly.svg', L.VARIANT,
                       ['Rear parts are seen from the back. The screens plug into J11 to J14 through the slots.'])
    for name, layer in (('front', 'F.Cu'), ('in1', 'In1.Cu'), ('in2', 'In2.Cu'), ('rear', 'B.Cu')):
        X.layer_svg(PCB, drawings / f'board-{name}-copper.svg', f'{layer},Edge.Cuts', mirror=name == 'rear')
    (drawings / 'panel-front.svg').write_text(A.svg(FACE))
    H.write(CAD / 'holder')
    G.write_glb(PCB, A.meshes(FACE, L.BOARD_T + G.FRONT_Z), CAD / f'assembly/{L.VARIANT}-assembly.glb', X.parts(PCB), L.BOARD_T, L.PANEL_T,
                nuts=A.nut_colours(FACE), extra=H.assembly())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--renders', type=Path)
    a = ap.parse_args()
    build()
    export()
    if a.renders:
        a.renders.mkdir(parents=True, exist_ok=True)
        for pcb, name in ((PCB, 'board'), (PANEL, 'panel')):
            for side, view in (('top', 'front'), ('bottom', 'rear')):
                X.render(pcb, a.renders / f'{name}-{view}.png', side, 900, 1800)


if __name__ == '__main__':
    main()
