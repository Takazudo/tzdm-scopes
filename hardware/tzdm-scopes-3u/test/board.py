#!/usr/bin/env python3
"""Board checks with KiCad: rebuild, design rules, nets, copper isolation and failing mutations.

    /usr/bin/python3 hardware/tzdm-scopes-3u/test/board.py
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import filecmp
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[3]
VARIANT = 'tzdm-scopes-3u'
SOURCES = {'layout.py', 'panel.py', 'holder.py', 'build.py', 'width_study.py', 'width-study.md', 'fp-lib-table', 'sym-lib-table',
           f'{VARIANT}.kicad_pro', f'{VARIANT}.kicad_sch', *(f'{s}.kicad_sch' for s in ('power', 'usb', 'inputs', 'knobs', 'processor', 'screens'))}


def tree(cad: Path) -> set[str]:
    return {f.relative_to(cad).as_posix() for f in cad.rglob('*') if f.is_file() and f.suffix not in ('.pyc', '.kicad_prl', '.lck')}


def faults(B, nets) -> dict:
    """{label: (change of the finished board, text that the copper check must report)}."""
    T, L, placed = B.T, B.L, B.X.parts(B.PCB)
    front, rear = B.LAYERS[L.F], B.LAYERS[L.B]
    pin = lambda ref, name: B.G.xform(*B.G.pads(placed[ref]['footprint'])[name]['at'], *L.positions()[ref], placed[ref]['rear'])

    def bridge(net, *points, layer=front):  # drawn on one net, so only its copper tells
        return lambda pcb: T.track(pcb, net, points, layer)

    def cut(net, layer):
        def change(pcb):
            for t in list(pcb.GetTracks()):
                if t.GetNetname() == net and t.GetClass() == 'PCB_TRACK' and t.GetLayer() == layer:
                    pcb.Delete(t)
        return change

    def no_plane(layer):
        def change(pcb):
            for z in list(pcb.Zones()):
                if z.IsOnLayer(layer):
                    pcb.Delete(z)
        return change

    def track_of(net):
        return next(n for n in set(nets.values()) if n and T.spec.plain(n) == net)

    inner = B.LAYERS[L.IN2]
    x, tip = L.JACK_X, lambda ref: pin(ref, 'T')
    return {'a bridge from row 1 to row 2': (bridge(track_of('CH1'), tip('J2'), tip('J3')), track_of('CH2')),
              'a cut summing node': (cut(track_of('SUM3'), rear), 'SUM3'), 'a cut clock of the screens': (cut(track_of('SCL4'), rear), 'SCL4'),
              'exchanged neighbours at a screen connector': (bridge(track_of('SDA1'), pin('J11', '5'), pin('J11', '6'), layer=rear), 'SCL1'),
              'a missing ground plane': (no_plane(inner), 'ground plane'), 'a missing 3.2 V plane': (no_plane(B.LAYERS[L.IN1]), '+3V2'),
              'a track on the ground plane': (bridge(track_of('SCL_G'), (20.0, 100.0), (30.0, 100.0), layer=inner), 'a track runs on the ground plane'),
              'a connected switch pad at OUT 1': (bridge(track_of('CH1'), pin('J2', 'TN'), (x + 3, pin('J2', 'TN')[1] + 2), (x + 3, tip('J2')[1] - 2), tip('J2')), 'J2.TN')}


def reject(number: int) -> int:
    """One fault, on a copy of the committed project. Runs in its own process, because pcbnew keeps one board per process."""
    with tempfile.TemporaryDirectory() as d:
        cad = Path(d) / 'hardware' / VARIANT / 'cad'
        shutil.copytree(REPO / 'hardware' / VARIANT / 'cad', cad, ignore=shutil.ignore_patterns('fab', 'drawings', 'assembly', 'holder'))
        shutil.copytree(REPO / 'hardware/shared', Path(d) / 'hardware/shared')
        sys.path[:0] = [str(cad), str(Path(__file__).parent)]
        import build as B
        import copper
        nets = B.T.spec.nets()
        label, (change, want) = list(faults(B, nets).items())[number]
        pcb = B.draw_board()
        change(pcb)
        B.write(pcb)
        seen, rules = [f for f in copper.check(B.PCB, nets) if want in f], B.T.drc(B.PCB)
    if not seen or not rules:
        print(f'FAIL accepts {label}: copper {seen}, design rules {rules}')
        return 1
    print(f'PASS rejects {label}: {seen[0]}; design rules report {len(rules)}')
    return 0


def main() -> int:
    committed = REPO / 'hardware' / VARIANT / 'cad'
    with tempfile.TemporaryDirectory() as d:
        shutil.copytree(REPO / 'hardware', Path(d) / 'hardware')
        cad = Path(d) / 'hardware' / VARIANT / 'cad'
        for name in tree(cad) - SOURCES:
            (cad / name).unlink()
        sys.path[:0] = [str(cad), str(cad.parent / 'test')]
        import build as B
        import copper
        T, L = B.T, B.L

        B.build()
        B.export()
        if tree(cad) != tree(committed):
            raise SystemExit(f'FAIL generated files differ: {sorted(tree(cad) ^ tree(committed))}')
        _, changed, errors = filecmp.cmpfiles(cad, committed, sorted(tree(cad)), shallow=False)
        if changed or errors:
            raise SystemExit(f'FAIL rebuild differs from the committed files: {changed + errors}')
        print(f'PASS rebuild: {len(tree(cad) - SOURCES)} generated files are identical, with the assembly model and part lists')

        placed = B.X.parts(B.PCB)
        listed = {row.split(',')[0] for row in (cad / f'fab/{VARIANT}-placement.csv').read_text().splitlines()[1:]}
        if listed != {r for r, p in placed.items() if p['footprint'] not in T.spec.THROUGH_FP}:
            raise SystemExit('FAIL the placement file does not list exactly the surface-mount parts')

        import verify
        nets = T.spec.nets()
        findings = (T.drc(B.PCB) + T.drc(B.PANEL, parity=False) + verify.check_nets(VARIANT, T.pad_nets(B.PCB))
                    + copper.check(B.PCB, nets))
        if findings:
            raise SystemExit('FAIL\n  ' + '\n  '.join(findings))
        print('PASS design rules with schematic parity: 0 violations, 0 unconnected; pad nets pass the circuit rules')
        print(f'PASS copper traced without net names: {len(set(nets.values()) - {None})} separate nets, every open pin alone, both inner planes in one piece and without tracks')

        with ThreadPoolExecutor(4) as pool:
            runs = list(pool.map(lambda n: subprocess.run([sys.executable, __file__, str(n)], capture_output=True, text=True), range(len(faults(B, nets)))))
        for run in runs:
            print((run.stdout + (run.stderr if run.returncode else '')).strip())
        if any(run.returncode for run in runs):
            return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(reject(int(sys.argv[1])) if len(sys.argv) > 1 else main())
