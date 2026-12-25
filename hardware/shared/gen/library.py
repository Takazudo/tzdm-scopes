#!/usr/bin/env python3
"""Project symbol, footprint and 3D model library.

    python3 library.py --sources DIR           # rebuild; DIR has a checkout tzdm-vcf and a folder kicad-footprints
    python3 library.py --check                 # offline: committed files match the receipt and the generated files
    python3 library.py --check --sources DIR   # also rebuild from the sources and compare

Shared parts are copies from tzdm-vcf with only the library name changed: pads and drills are untouched. DIR/kicad-footprints/ holds
the official footprints of KiCad 10.0.9 as <library>.pretty/<name>.kicad_mod, from
https://gitlab.com/kicad/libraries/kicad-footprints/-/raw/10.0.9/. Their package model link is replaced, nothing else.
own_library.py writes the rest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model_geometry  # noqa: E402
import own_library  # noqa: E402
import spec  # noqa: E402
from core import block  # noqa: E402

LIBDIR = HERE.parent / 'lib'
FOLDER = 'hardware/shared/lib'
SOURCES = {'tzdm-central': '70f7b1be24107650977f50a60f91b6d41b603843', 'tzdm-vcf': 'ee4cff1'}
KICAD = ('https://gitlab.com/kicad/libraries/kicad-footprints', '10.0.9')
SYM, RECEIPT = f'{spec.LIB}.kicad_sym', 'library-receipts.json'
JACK_SYMBOL = 'catalog/symbols/PJ301CM.kicad_sym'      # in tzdm-central
SYMBOLS = ('D_Schottky', 'Conn_02x05_Odd_Even', 'Polyfuse', 'R', 'C', 'PWR_FLAG')      # from tzdm-vcf
FOOTPRINTS = sorted({fp for _, _, fp, *_ in spec.LINES.values()} | {own_library.PEG_HOLE})
OFFICIAL = {'R_0402_1005Metric': 'Resistor_SMD', 'C_0402_1005Metric': 'Capacitor_SMD', 'C_0805_2012Metric': 'Capacitor_SMD', spec.CHIP_FP: 'Package_DFN_QFN',
            'SOIC-14_3.9x8.7mm_P1.27mm': 'Package_SO', 'TSSOP-16_4.4x5mm_P0.65mm': 'Package_SO', 'SOT-23-6': 'Package_TO_SOT_SMD', 'SOT-23-5': 'Package_TO_SOT_SMD',
            'Crystal_SMD_Abracon_ABM8G-4Pin_3.2x2.5mm': 'Crystal', 'L_Changjiang_FNR4030S': 'Inductor_SMD', spec.USB_FP: 'Connector_USB',
            spec.SWD_FP: 'Connector_PinHeader_2.54mm', spec.BUTTON_FP: 'Button_Switch_SMD'}
OWN = own_library.footprints()
MESHES = [fp for fp in FOOTPRINTS if fp not in spec.THROUGH_FP and fp not in OFFICIAL and fp not in OWN]
WRLS = ('IC_SOT-23',)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def footprint_file(fp: str) -> str:
    return f'{spec.LIB}.pretty/{fp}.kicad_mod'


def shape_file(fp: str) -> str:
    return f'{spec.LIB}.3dshapes/{fp}.wrl'


def show(sources: Path, repo: str, path: str) -> bytes:
    return subprocess.run(['git', '-C', str(sources / repo), 'show', f'{SOURCES[repo]}:{path}'], check=True, capture_output=True).stdout


def copied(sources: Path, name: str) -> tuple[bytes, dict]:
    """(bytes, receipt) of one library file, taken from its source."""
    fp = Path(name).stem
    if name.endswith('.kicad_mod') and fp in OWN:
        return OWN[fp].encode(), {'generated_by': 'hardware/shared/gen/own_library.py'}
    if name.endswith('.kicad_mod') and fp in OFFICIAL:
        path = f'{OFFICIAL[fp]}.pretty/{fp}.kicad_mod'
        raw = (sources / 'kicad-footprints' / path).read_bytes()
        text = raw.decode()
        data, change = text.replace(block(text, '(model '), '') if '(model ' in text else text, 'model link removed'
        if fp == spec.USB_FP:           # the mouth of the connector is flush with the board edge
            for line in re.findall(r'\t\(fp_line.*?\n\t\)\n', data, re.S):
                if '"F.SilkS"' in line and '(end 4.7 3.9)' in line and '(start -4.7 3.9)' in line:
                    data = data.replace(line, '')
                elif '"F.SilkS"' in line:
                    data = data.replace(line, line.replace('4.7 3.9)', '4.7 3.4)'))
            change += ', silkscreen ends before the board edge'
        return data.encode(), {'repository': 'kicad-footprints', 'from': path, 'source_sha256': sha(raw), 'change': change}
    repo = 'tzdm-central' if fp == spec.JACK_FP else 'tzdm-vcf'
    path = f'catalog/footprints/{fp}.kicad_mod' if repo == 'tzdm-central' else f'{FOLDER}/{name.replace(spec.LIB, repo)}'
    raw = show(sources, repo, path)
    data = raw.replace(repo.encode(), spec.LIB.encode()) if name.endswith('.kicad_mod') else raw
    return data, {'repository': repo, 'from': path, 'source_sha256': sha(raw), 'change': 'none' if raw == data else 'library name only'}


def build(sources: Path) -> dict[str, bytes]:
    text = show(sources, 'tzdm-vcf', f'{FOLDER}/tzdm-vcf.kicad_sym').decode()
    symbols = [block(text, f'(symbol "{name}"').replace('tzdm-vcf', spec.LIB) for name in SYMBOLS]
    jack = show(sources, 'tzdm-central', JACK_SYMBOL)
    symbols += [block(jack.decode(), '(symbol "PJ301CM"').replace('tzdm-central', spec.LIB)] + list(own_library.symbols().values())
    out = {SYM: ('(kicad_symbol_lib\n  (version 20241209)\n  (generator "tzdm_scopes_library")\n  (generator_version "10.0")\n  '
                 + '\n  '.join(symbols) + '\n)\n').encode()}
    origin = {SYM: {'from': f'tzdm-vcf: {", ".join(SYMBOLS)}; all others: hardware/shared/gen/own_library.py', 'source_sha256': sha(text.encode()),
                    'jack_symbol': {'from': f'tzdm-central: {JACK_SYMBOL}', 'source_sha256': sha(jack)}}}
    for name in [*map(footprint_file, FOOTPRINTS), *map(shape_file, WRLS), *(f'packages/{fp}.glb' for fp in MESHES)]:
        out[name], origin[name] = copied(sources, name)
    for fp in model_geometry.KIND:
        out[shape_file(fp)] = model_geometry.wrl(fp).encode()
        origin[shape_file(fp)] = {'generated_by': 'hardware/shared/gen/model_geometry.py'}
    receipt = {'sources': {repo: {'repository': f'https://github.com/Takazudo/{repo}', 'commit': commit} for repo, commit in SOURCES.items()}
               | {'kicad-footprints': {'repository': KICAD[0], 'tag': KICAD[1], 'licence': 'CC-BY-SA 4.0 with the KiCad library exception'}},
               'files': {k: {'sha256': sha(v)} | origin[k] for k, v in sorted(out.items())}}
    return out | {RECEIPT: (json.dumps(receipt, indent=2) + '\n').encode()}


def check() -> list[str]:
    receipt = json.loads((LIBDIR / RECEIPT).read_text())
    problems = [f'{k}: differs from the receipt' for k, v in receipt['files'].items() if sha((LIBDIR / k).read_bytes()) != v['sha256']]
    present = {str(p.relative_to(LIBDIR)) for p in LIBDIR.rglob('*') if p.is_file()}
    problems += [f'{k}: not in the receipt' for k in sorted(present - set(receipt['files']) - {RECEIPT})]
    problems += [f'{shape_file(fp)}: differs from model_geometry.py' for fp in model_geometry.KIND
                 if (LIBDIR / shape_file(fp)).read_bytes() != model_geometry.wrl(fp).encode()]
    problems += [f'{footprint_file(fp)}: differs from own_library.py' for fp, text in OWN.items() if (LIBDIR / footprint_file(fp)).read_text() != text]
    library = (LIBDIR / SYM).read_text()
    problems += [f'symbol {name}: differs from own_library.py' for name, text in own_library.symbols().items() if text not in library]
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sources', type=Path, metavar='DIR')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if not a.check and not a.sources:
        ap.error('--sources DIR is required to rebuild')
    if not a.check:                 # the part shapes read their footprints
        for name in map(footprint_file, model_geometry.KIND):
            (LIBDIR / name).parent.mkdir(parents=True, exist_ok=True)
            (LIBDIR / name).write_bytes(copied(a.sources, name)[0])
    files = build(a.sources) if a.sources else {}
    if a.check:
        problems = check() + [f'{k}: differs from a rebuild' for k, v in files.items() if (LIBDIR / k).read_bytes() != v]
        for p in problems:
            print('FAIL', p)
        if not problems:
            print('PASS library matches its receipt' + (' and a rebuild from its sources' if files else ''))
        return 1 if problems else 0
    for k, v in files.items():
        (LIBDIR / k).parent.mkdir(parents=True, exist_ok=True)
        (LIBDIR / k).write_bytes(v)
    print(f'{len(files)} files written')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
