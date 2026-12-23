#!/usr/bin/env python3
"""Breaks the firmware core on purpose, one place at a time. Every broken copy must fail a host test."""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parents[1]
# (what goes wrong, file, original text, broken text)
MUTANTS = [
    ('polarity turned round', 'core/scope_scale.c', '(c.zero_code - code) * c.volts', '(code - c.zero_code) * c.volts'),
    ('no hysteresis of the knobs', 'core/scope_scale.c', 'if (code + slack >= low && code < high + slack)', 'if (0)'),
    ('checksum not looked at', 'core/scope_scale.c', 'if (r->crc != scope_crc32', 'if (0 && r->crc != scope_crc32'),
    ('older record preferred', 'core/scope_scale.c', 'slots[best]->sequence) > 0', 'slots[best]->sequence) < 0'),
    ('trigger on any crossing', 'core/scope_engine.c', 'if (now <= c->arm) c->armed = true;', 'if (now < c->level) c->armed = true;'),
    ('edge at the left border', 'core/scope_engine.c', 'crossing(c->level, before, now) + pre', 'crossing(c->level, before, now)'),
    ('holes allowed in pictures', 'core/scope_engine.c', '    e->clean = e->now;\n    e->gaps++;', '    e->gaps++;'),
    ('burst during a capture', 'core/scope_engine.c', 'if (capturing) return -1;', ''),
    ('burst beside a 500 ms row', 'core/scope_engine.c', 'widest >= 100u * SAMPLES_PER_MS', 'widest >= 1000u * SAMPLES_PER_MS'),
    ('hole shows in a rolling picture', 'core/scope_engine.c', 'i & 1u ? r.hi : r.lo)', '2048)'),
    ('peaks lost in slow windows', 'core/scope_engine.c', '    if (v > h->pending[0].hi) h->pending[0].hi = v;', '    if (h->fill[0] == 0) h->pending[0].hi = v;'),
    ('false ringing', 'core/scope_engine.c', 'out = p3 - p2, room = 0;', 'out = p3 - p2, room = 9999;'),
    ('no curve between samples', 'core/scope_engine.c', '(int32_t)((at & 0xFFFFu) >> 6)', '0'),
    ('steps not joined', 'core/scope_engine.c', 'if (r->lo > before.hi) r->lo = before.hi;', 'if (0) {}'),
    ('no picture without an edge', 'core/scope_engine.c', 'bool lost = c->flat ||', 'bool lost = false &&'),
    ('newest column not finished', 'core/scope_engine.c', '#define SETTLED 16u', '#define SETTLED 4u'),
    ('counter of 32 bits', 'core/scope_engine.c', 'uint64_t end = e->now / l.span', 'uint64_t end = (uint32_t)e->now / l.span'),
    ('knob works on another row', 'core/scope_engine.c', '&e->ch[knob / 2u]', '&e->ch[(knob / 2u) ^ 1u]'),
]


def survives(mutant: tuple[str, str, str, str]) -> str:
    name, file, old, new = mutant
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for part in ('core', 'sim', 'tests'):
            shutil.copytree(FIRMWARE / part, root / part, ignore=shutil.ignore_patterns('reference'))
        text = (root / file).read_text()
        if text.count(old) != 1:
            return f'{name}: the text to break is there {text.count(old)} times'
        (root / file).write_text(text.replace(old, new))
        for test, sources in (('scale', ['core/scope_scale.c']), ('engine', ['core/scope_scale.c', 'core/scope_engine.c', 'sim/scope_sim.c'])):
            subprocess.run(['cc', '-std=c11', '-O1', '-w', '-Icore', '-Isim', *sources, f'tests/test_{test}.c', '-lm', '-o', test],
                           cwd=root, check=True)
            try:
                if subprocess.run([f'./{test}'], cwd=root, capture_output=True, timeout=60).returncode:
                    return ''
            except subprocess.TimeoutExpired:
                return ''
    return f'{name}: no test noticed'


if __name__ == '__main__':
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        bad = [text for text in pool.map(survives, MUTANTS) if text]
    if bad:
        sys.exit('FAIL broken copies: ' + '; '.join(bad))
    print(f'PASS {len(MUTANTS)} broken copies are all rejected')
