#!/usr/bin/env python3
"""Schematic gate, from KiCad's own ERC and netlist exports.

    python3 verify.py [--mutate]

check_nets() traces the circuit from the jacks and the header with the data sheet pin numbers below, without reading the
specification: it also runs on the pad nets of a board file. Every net it passes must hold exactly the listed terminals. The
netlist is then compared with the specification, and every part with the component inventory. --mutate breaks a copy once per
rule and requires the matching finding.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import spec  # noqa: E402

REPO = HERE.parents[2]
KICAD = '10.0.9'
INVENTORY = REPO / '.claude/skills/component-spec-audit/references/inventory.json'
FIELDS = ('MPN', 'Manufacturer', 'LCSC')
KINDS = {line[3]: kind for kind, line in spec.LINES.items()}      # the debug pads have no part number

# Data sheet pins. Two-pin resistors, capacitors, coils and fuses have no polarity and need no entry.
PINS = {
    'power': {**dict.fromkeys(('1', '2'), 'neg'), **dict.fromkeys('345678', 'gnd'), **dict.fromkeys(('9', '10'), 'pos')},  # Doepfer A-100 10-pin bus
    'opamp': {'1': 'out1', '2': 'in1-', '3': 'in1+', '7': 'out2', '6': 'in2-', '5': 'in2+', '8': 'out3', '9': 'in3-', '10': 'in3+',
              '14': 'out4', '13': 'in4-', '12': 'in4+', '4': 'v+', '11': 'v-'},                                            # TLV9064 D, TI SBOS839
    'mux': {'13': 'y0', '14': 'y1', '15': 'y2', '12': 'y3', '1': 'y4', '5': 'y5', '2': 'y6', '4': 'y7', '3': 'z', '11': 's0', '10': 's1', '9': 's2',
            '6': 'enable', '7': 'vee', '8': 'gnd', '16': 'vcc'},                                                           # 74HC4051 PW, Nexperia
    'buck': {'1': 'gnd', '2': 'sw', '3': 'vin', '4': 'fb', '5': 'en', '6': 'bst'},                                         # TPS562208 DDC, TI SLVSD91
    'ldo': {'1': 'in', '2': 'gnd', '3': 'en', '4': 'adj', '5': 'out'},                                                     # AP7365 W5 adjustable
    'esd': {'1': 'io1', '6': 'io1', '3': 'io2', '4': 'io2', '2': 'gnd', '5': 'vbus'},                                      # USBLC6-2SC6
    'pfet': {'1': 'g', '2': 's', '3': 'd'}, 'nfet': {'1': 'g', '2': 's', '3': 'd'},                                        # AO3401A, BSS138: SOT-23
    'schottky': {'1': 'k', '2': 'a'},                                                                                      # D_SMA footprint: pad 1 is the cathode band
    'pot10k': {'1': 'ccw', '2': 'wiper', '3': 'cw', '4': 'tab', '5': 'tab'},                                               # PTV09A drawing
    'jack': {'T': 'tip', 'TN': 'switch', 'S': 'sleeve'},
    'crystal': {'1': 'x', '3': 'x', '2': 'case', '4': 'case'},                                                             # ABM8-272-T3, drawing 456603
    'screen': {'1': 'leda', '2': 'gnd', '3': 'reset', '4': 'rs', '5': 'sda', '6': 'scl', '7': 'vdd', '8': 'cs', 'M': 'mount'},     # ER-TFT1.47-2, pin table
    'usb': {**dict.fromkeys(('A1', 'A12', 'B1', 'B12'), 'gnd'), **dict.fromkeys(('A4', 'A9', 'B4', 'B9'), 'vbus'), 'A5': 'cc1', 'B5': 'cc2',
            'A6': 'dp', 'B6': 'dp', 'A7': 'dn', 'B7': 'dn', 'A8': 'sbu', 'B8': 'sbu', 'SH': 'shield'},                     # USB-C receptacle
    'mcu': {  # RP2350 data sheet, figure 3: pin 1 to 80 of the QFN-80, and the pad under the chip
        **{str(p): 'iovdd' for p in (5, 15, 24, 29, 41, 50, 60, 76)}, **{str(p): 'dvdd' for p in (10, 32, 51)}, '59': 'adc_avdd', '61': 'vreg_avdd',
        '62': 'vreg_pgnd', '63': 'vreg_lx', '64': 'vreg_vin', '65': 'vreg_fb', '66': 'dm', '67': 'dp', '68': 'usb_otp_vdd', '69': 'qspi_iovdd', '75': 'qspi_ss',
        **dict.fromkeys(('70', '71', '72', '73', '74'), 'flash'), '30': 'xin', '31': 'xout', '33': 'swclk', '34': 'swdio', '35': 'run', '81': 'gnd',
        '6': 'gpio8', '7': 'gpio9', '8': 'gpio10', '9': 'gpio11', '11': 'gpio12', '12': 'gpio13', '13': 'gpio14', '14': 'gpio15', '16': 'gpio16',
        '46': 'gpio37', '47': 'gpio38', '48': 'gpio39', '49': 'gpio40', '52': 'gpio41', '53': 'gpio42', '54': 'gpio43', '55': 'gpio44'},
}
ROLES = {**{f'screen_sda_{n}': 7 + n for n in range(1, 5)}, 'screen_scl': 12, 'screen_cs': 13, 'screen_rs': 14, 'screen_reset': 15, 'backlight': 16,
         **{f'mux_select_{b}': 37 + b for b in range(3)}, **{f'signal_{n}': 39 + n for n in range(1, 5)}, 'knob': 44}      # as _rows() and _backlight() trace them
SECTIONS = '1234'
SPARE = [p for p in map(str, range(1, 81)) if p not in PINS['mcu']]


def kicad(*args) -> str:
    r = subprocess.run(['kicad-cli', *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f'kicad-cli {" ".join(map(str, args))} failed: {r.stdout}{r.stderr}')
    return r.stdout.strip()


def read_netlist(path: Path):
    """({net name: set of (ref, pin)}, {ref: (MPN, manufacturer, LCSC code, footprint)})."""
    root = ET.parse(path).getroot()
    nets = {n.get('name'): {(x.get('ref'), x.get('pin')) for x in n.iter('node')} for n in root.iter('net')}
    parts = {c.get('ref'): (*(c.findtext(f'fields/field[@name="{f}"]') or '' for f in FIELDS), c.findtext('footprint').split(':')[-1])
             for c in root.iter('comp')}
    return nets, parts


class Trace:
    """Follows nets through parts, and collects findings instead of stopping.

    A terminal is written kind.pin, such as pot.cw, or only the kind for a part without polarity. Op amp terminals
    leave out the section, because any section may do any job."""

    def __init__(self, nets, kinds):
        self.nets, self.kinds, self.errors = nets, kinds, []
        self.at = {node: name for name, nodes in nets.items() for node in nodes}

    def need(self, ok, message):
        if not ok:
            self.errors.append(message)
        return ok

    def terminal(self, node):
        ref, pin = node
        kind = self.kinds.get(ref, '?')
        name = PINS.get(kind, {}).get(pin, pin)
        return f'{kind}.{re.sub("[1-4]", "", name) if kind == "opamp" else name}' if kind in PINS else kind

    def pin(self, ref, name):
        """The net of a named pin."""
        return next((self.at.get((ref, p)) for p, n in PINS[self.kinds[ref]].items() if n == name), None)

    def holds(self, net, want, label):
        """The net has exactly these terminals, written as '2*kind.pin kind'."""
        expected = []
        for item in want.split():
            count, _, name = item.rpartition('*')
            expected += [name] * int(count or 1)
        have = sorted(map(self.terminal, self.nets.get(net, ())))
        self.need(have == sorted(expected), f'{label}: {net} holds {", ".join(have)}, expected {", ".join(sorted(expected))}')

    def across(self, net, kind, label):
        """Far net of the only unpolarized part of a kind on a net."""
        found = sorted({r for r, _ in self.nets.get(net, ()) if self.kinds.get(r) == kind})
        if not self.need(len(found) == 1, f'{label}: expected one {kind} on {net}, found {found}'):
            return None
        a, b = (self.at.get((found[0], p)) for p in '12')
        return b if a == net else a

    def between(self, a, b, kind, label):
        """At least one part of a kind joins two nets."""
        self.need(any(self.kinds.get(r) == kind and {self.at.get((r, '1')), self.at.get((r, '2'))} == {a, b} for r, _ in self.nets.get(a, ())),
                  f'{label}: no {kind} between {a} and {b}')

    def owner(self, net, terminal, label):
        """(reference, section) of the only such terminal on a net."""
        found = [(r, PINS[self.kinds[r]][p]) for r, p in self.nets.get(net, ()) if self.terminal((r, p)) == terminal]
        if not self.need(len(found) == 1, f'{label}: expected one {terminal} on {net}, found {len(found)}'):
            return None, ''
        ref, name = found[0]
        return ref, ''.join(c for c in name if c in SECTIONS)

    def amp(self, net, side, label, kind='opamp'):
        """(output net, net of the other input) of the amplifier that has one input on a net."""
        ref, n = self.owner(net, f'{kind}.in{side}', label)
        return (self.pin(ref, f'out{n}'), self.pin(ref, f'in{n}{"+" if side == "-" else "-"}')) if ref else (None, None)

    def loose(self, node):
        net = self.at.get(node)
        return net is None or (len(self.nets[net]) == 1 and net.startswith('unconnected-'))


def _count(t: Trace, supply: str, kind: str, want: int) -> None:
    near = sum(1 for r in {r for r, _ in t.nets.get(supply, ())} if t.kinds[r] == kind and {t.at.get((r, p)) for p in '12'} == {supply, spec.GND})
    t.need(near == want, f'{supply} has {near} capacitors {kind} to GND, needs {want}')


def _only(t: Trace, kind: str) -> str:
    found = [r for r, k in t.kinds.items() if k == kind]
    t.need(len(found) == 1, f'expected one {kind}, found {found}')
    return found[0]


def _power(t: Trace) -> None:
    gnd, p5, p3, p3a = spec.GND, spec.P5V, spec.P3V, spec.P3A
    header = _only(t, 'power')
    t.need(all(t.loose((header, p)) for p in '12'), 'power header: a -12 V pin is connected, this module does not use it')
    t.need({t.at.get((header, p)) for p in '345678'} == {gnd}, 'power header: a ground pin is not on GND')
    raw = t.at.get((header, '9'))
    t.holds(raw, '2*power.pos schottky.a', '+12 V entry')
    middle = t.pin(t.owner(raw, 'schottky.a', '+12 V entry')[0] or header, 'k')
    t.holds(middle, 'schottky.k fuse', '+12 V entry')
    p12 = t.across(middle, 'fuse', '+12 V entry')
    t.need(spec.plain(p12 or '') == spec.P12, f'+12 V entry: the fuse feeds {p12}')
    t.holds(p12, 'fuse 10u 10uH', '+12 V')
    _count(t, p12, '10u', 1)

    buck = _only(t, 'buck')
    source = t.across(p12, '10uH', 'input filter')
    t.need(t.pin(buck, 'vin') == source, 'converter: its input is not behind the filter coil')
    t.holds(source, 'buck.vin 10uH 10u 100n-50V 100k', 'converter input')
    _count(t, source, '10u', 1)
    _count(t, source, '100n-50V', 1)
    t.need(t.pin(buck, 'gnd') == gnd, 'converter: its ground pin is not on GND')
    enable = t.pin(buck, 'en')
    t.holds(enable, 'buck.en 100k 22k', 'converter enable')
    t.between(enable, source, '100k', 'converter enable')
    t.between(enable, gnd, '22k', 'converter enable')
    switch = t.pin(buck, 'sw')
    t.holds(switch, 'buck.sw 4.7uH 100n-50V', 'converter switch node')
    t.holds(t.pin(buck, 'bst'), 'buck.bst 100n-50V', 'converter bootstrap')
    t.between(t.pin(buck, 'bst'), switch, '100n-50V', 'converter bootstrap')
    out = t.across(switch, '4.7uH', 'converter coil')
    t.holds(out, '4.7uH 2*22u 48.7k schottky.a', 'converter output')          # exact: only a diode leads from here to the 5 V rail
    _count(t, out, '22u', 2)
    sense = t.pin(buck, 'fb')
    t.holds(sense, 'buck.fb 48.7k 10k', 'converter output voltage')
    t.between(sense, out, '48.7k', 'converter output voltage')
    t.between(sense, gnd, '10k', 'converter output voltage')

    usb = _only(t, 'usb')
    vbus = {t.at.get((usb, p)) for p in ('A4', 'A9', 'B4', 'B9')}
    t.need(len(vbus) == 1, f'USB: its supply pins are on {vbus}')
    vbus = t.at.get((usb, 'A4'))
    t.holds(vbus, '4*usb.vbus schottky.a 5.1k esd.vbus 100n-50V', 'VBUS')    # exact: only a diode leads from here to the 5 V rail
    t.between(vbus, gnd, '5.1k', 'VBUS bleed')
    for label, net in (('converter output', out), ('VBUS', vbus)):
        diode, _ = t.owner(net, 'schottky.a', label)
        t.need(diode and t.pin(diode, 'k') == p5, f'{label}: its diode does not lead to {p5}')
    t.holds(p5, '2*schottky.k 10u ldo.in ldo.en pfet.s 2.2k', '+5 V')
    _count(t, p5, '10u', 1)

    ldo = _only(t, 'ldo')
    t.need(t.pin(ldo, 'gnd') == gnd and t.pin(ldo, 'out') == p3, f'regulator: it does not feed {p3}')
    adjust = t.pin(ldo, 'adj')
    t.holds(adjust, 'ldo.adj 3.01k 1k-0.1', 'regulator voltage')
    t.between(adjust, p3, '3.01k', 'regulator voltage')
    t.between(adjust, gnd, '1k-0.1', 'regulator voltage')
    t.holds(p3, 'ldo.out 3.01k 10u 10R 8*mcu.iovdd mcu.usb_otp_vdd mcu.qspi_iovdd mcu.vreg_vin 33R 10k 14*100n 4.7u 4*screen.vdd 4*1u', '+3.2 V')
    for kind, want in (('100n', 14), ('10u', 1), ('4.7u', 1), ('1u', 4)):
        _count(t, p3, kind, want)
    t.between(p3, p3a, '10R', 'analog supply')
    t.holds(p3a, '10R 2*22u mcu.adc_avdd opamp.v+ mux.vcc 3*100n 12.4k 8*pot10k.cw', 'analog supply')
    _count(t, p3a, '22u', 2)
    _count(t, p3a, '100n', 3)


def _usb(t: Trace, mcu: str) -> None:
    usb, esd, gnd = _only(t, 'usb'), _only(t, 'esd'), spec.GND
    for name in ('cc1', 'cc2'):
        net = t.pin(usb, name)
        t.holds(net, f'usb.{name} 5.1k', f'USB {name}')
        t.between(net, gnd, '5.1k', f'USB {name}')
    t.need(all(t.loose((usb, p)) for p in ('A8', 'B8')), 'USB: a sideband pin is connected')
    t.need(all(t.at.get((usb, p)) == gnd for p in ('A1', 'A12', 'B1', 'B12', 'SH')), 'USB: a ground pin or the shell is not on GND')
    t.need(t.pin(esd, 'gnd') == gnd, 'USB protection: its ground pin is not on GND')
    for name in ('dp', 'dn'):
        net = t.pin(usb, name)
        part = next((n for r, p in t.nets.get(net, ()) if r == esd for n in [PINS['esd'][p]]), 'none')
        t.holds(net, f'2*usb.{name} 2*esd.{part} 27R', f'USB {name}')
        t.need(t.across(net, '27R', f'USB {name}') == t.pin(mcu, {'dp': 'dp', 'dn': 'dm'}[name]), f'USB {name}: the wrong data pin of the processor')
        t.holds(t.pin(mcu, {'dp': 'dp', 'dn': 'dm'}[name]), f'mcu.{ {"dp": "dp", "dn": "dm"}[name]} 27R', f'USB {name} at the processor')


def _processor(t: Trace, mcu: str) -> None:
    gnd, p3, core = spec.GND, spec.P3V, t.pin(mcu, 'vreg_fb')
    for pin, name in PINS['mcu'].items():
        want = {'iovdd': p3, 'usb_otp_vdd': p3, 'qspi_iovdd': p3, 'vreg_vin': p3, 'adc_avdd': spec.P3A, 'dvdd': core, 'vreg_pgnd': gnd, 'gnd': gnd}.get(name)
        t.need(want is None or t.at.get((mcu, pin)) == want, f'processor pin {pin} {name} is on {t.at.get((mcu, pin))}, not on {want}')
        t.need(name != 'flash' or t.loose((mcu, pin)), f'processor pin {pin}: a line of the flash inside is connected')
    t.need(all(t.loose((mcu, p)) for p in SPARE), 'processor: a spare GPIO is connected')
    t.holds(core, '3*mcu.dvdd mcu.vreg_fb 3.3uH 3*100n 2*4.7u', 'core supply')
    _count(t, core, '100n', 3)
    _count(t, core, '4.7u', 2)
    t.holds(t.pin(mcu, 'vreg_lx'), 'mcu.vreg_lx 3.3uH', 'core converter')
    t.need(t.across(t.pin(mcu, 'vreg_lx'), '3.3uH', 'core converter') == core, 'core converter: its coil does not lead to the core supply')
    coil = next((r for r, k in t.kinds.items() if k == '3.3uH'), None)
    t.need(t.at.get((coil, '1')) == core, 'core converter: the dot of the coil is not on the core supply')
    clean = t.pin(mcu, 'vreg_avdd')
    t.holds(clean, 'mcu.vreg_avdd 33R 4.7u', 'VREG_AVDD filter')
    t.between(clean, p3, '33R', 'VREG_AVDD filter')
    t.between(clean, gnd, '4.7u', 'VREG_AVDD filter')
    crystal = _only(t, 'crystal')
    t.need(t.pin(crystal, 'case') == gnd == t.at.get((crystal, '4')), 'crystal: its case is not on GND')
    xin, drive = t.pin(mcu, 'xin'), t.across(t.pin(mcu, 'xout'), '1k', 'crystal')
    t.holds(xin, 'mcu.xin crystal.x 15p', 'crystal, XIN')
    t.holds(t.pin(mcu, 'xout'), 'mcu.xout 1k', 'crystal, XOUT')
    t.holds(drive, 'crystal.x 1k 15p', 'crystal, driven side')
    for net in (xin, drive):
        t.between(net, gnd, '15p', 'crystal load')
    for pin, extra, label in (('qspi_ss', '', 'BOOT'), ('run', ' 10k', 'RUN')):
        t.holds(t.pin(mcu, pin), f'mcu.{pin} 1k{extra}', label)
        far = t.across(t.pin(mcu, pin), '1k', label)
        t.holds(far, '1k button', label)
        button = next((r for r, _ in t.nets.get(far, ()) if t.kinds.get(r) == 'button'), None)
        t.need(button and {t.at.get((button, '1')), t.at.get((button, '2'))} == {far, gnd}, f'{label}: its button does not pull to GND')
    t.between(t.pin(mcu, 'run'), p3, '10k', 'RUN pull-up')
    pads = _only(t, 'swd')
    t.need((t.at.get((pads, '1')), t.at.get((pads, '2')), t.at.get((pads, '3'))) == (t.pin(mcu, 'swclk'), gnd, t.pin(mcu, 'swdio')), 'debug pads: not SWCLK, GND, SWDIO')
    for name in ('swclk', 'swdio'):
        t.holds(t.pin(mcu, name), f'mcu.{name} swd', f'debug pad {name}')


def _rows(t: Trace, mcu: str) -> None:
    """Everything that belongs to one row: jacks, amplifier, knobs and screen of row n share the number n."""
    gnd, p3a = spec.GND, spec.P3A
    ref = {name: r for r, (name, *_) in (spec.JACKS | spec.POTS).items()}
    tips, clocks, datas, screens = set(), set(), set(), [f'J{10 + n}' for n in spec.ROWS]
    bias = None
    for n in spec.ROWS:
        label = f'row {n}'
        jin, jout = ref[f'IN {n}'], ref[f'OUT {n}']
        tip = t.at.get((jin, 'T'))
        tips.add(tip)
        t.need(tip == t.at.get((jout, 'T')), f'{label}: IN and OUT are not one net')
        t.holds(tip, '2*jack.tip 1M', f'{label} signal')
        t.need(t.at.get((jin, 'S')) == t.at.get((jout, 'S')) == gnd, f'{label}: a jack sleeve is not on GND')
        t.need(t.at.get((jin, 'TN')) == gnd, f'{label}: the switch contact of IN is not on GND')
        t.need(t.loose((jout, 'TN')), f'{label}: the switch contact of OUT is connected')
        node = t.across(tip, '1M', f'{label} tap')
        t.holds(node, '1M 120k 4.7p opamp.in-', f'{label} amplifier')
        out, plus = t.amp(node, '-', f'{label} amplifier')
        t.between(node, out, '120k', f'{label} gain')
        t.between(node, out, '4.7p', f'{label} bandwidth')
        t.holds(out, 'opamp.out 120k 4.7p 100R', f'{label} amplifier output')
        bias = bias or plus
        t.need(plus == bias, f'{label} amplifier: its non-inverting input is on {plus}, not on the bias')
        pin = t.across(out, '100R', f'{label} converter input')
        t.holds(pin, f'100R 10n mcu.gpio{39 + n}', f'{label} converter input')        # GPIO40 to 43 are converter channels 0 to 3
        t.between(pin, gnd, '10n', f'{label} converter input')

        for k, knob in enumerate('VT'):
            pot, name = ref[f'{knob} {n}'], f'knob {knob} {n}'
            t.need((t.pin(pot, 'ccw'), t.pin(pot, 'cw')) == (gnd, p3a), f'{name}: clockwise is not the supply')
            t.need(t.at.get((pot, '4')) == t.at.get((pot, '5')) == gnd, f'{name}: a mounting tab is not on GND')
            t.holds(t.pin(pot, 'wiper'), f'pot10k.wiper mux.y{2 * n - 2 + k}', name)

        s = screens[n - 1]
        t.need(t.pin(s, 'gnd') == gnd == t.pin(s, 'mount'), f'screen {n}: pin 2 or a mounting pad is not on GND')
        t.need(t.pin(s, 'vdd') == spec.P3V, f'screen {n}: pin 7 VDD is on {t.pin(s, "vdd")}')
        t.holds(t.pin(s, 'leda'), 'screen.leda 68R', f'screen {n} backlight')
        t.need(t.across(t.pin(s, 'leda'), '68R', f'screen {n} backlight') == t.pin(_only(t, 'pfet'), 'd'), f'screen {n} backlight: not behind the switch')
        for name, seen in (('sda', datas), ('scl', clocks)):
            net = t.pin(s, name)
            seen.add(net)
            t.holds(net, f'screen.{name} 33R', f'screen {n} {name}')
            gpio = 7 + n if name == 'sda' else 12
            t.need(t.across(net, '33R', f'screen {n} {name}') == t.pin(mcu, f'gpio{gpio}'), f'screen {n} {name}: not driven by GPIO{gpio}')
        t.holds(t.pin(mcu, f'gpio{7 + n}'), f'33R mcu.gpio{7 + n}', f'screen {n} sda at the processor')
    t.need(len(tips) == 4, f'the four signals are {len(tips)} nets')
    t.need(len(datas) == len(clocks) == 4, 'the screens do not have a data and a clock line each')
    t.holds(t.pin(mcu, 'gpio12'), '4*33R mcu.gpio12', 'screen clock at the processor')
    for name, gpio in (('cs', 13), ('rs', 14), ('reset', 15)):
        nets = {t.pin(s, name) for s in screens}
        t.need(len(nets) == 1, f'screen {name}: not one line for all screens')
        net = t.pin(screens[0], name)
        t.holds(net, f'4*screen.{name} 33R', f'screen {name}')
        t.need(t.across(net, '33R', f'screen {name}') == t.pin(mcu, f'gpio{gpio}'), f'screen {name}: not driven by GPIO{gpio}')
        t.holds(t.pin(mcu, f'gpio{gpio}'), f'33R mcu.gpio{gpio}', f'screen {name} at the processor')

    t.holds(bias, '4*opamp.in+ 12.4k 10k-0.1 1u', 'bias')
    t.between(bias, p3a, '12.4k', 'bias')
    t.between(bias, gnd, '10k-0.1', 'bias')
    t.between(bias, gnd, '1u', 'bias')
    t.need(t.pin(_only(t, 'opamp'), 'v-') == gnd, 'input amplifier: pin 11 is not on GND')
    mux = _only(t, 'mux')
    t.need(t.pin(mux, 'vcc') == p3a and t.pin(mux, 'vee') == t.pin(mux, 'gnd') == t.pin(mux, 'enable') == gnd, 'multiplexer: a supply or its enable pin is wrong')
    for bit in range(3):
        t.holds(t.pin(mux, f's{bit}'), f'mux.s{bit} mcu.gpio{37 + bit}', f'multiplexer select {bit}')
    t.holds(t.pin(mux, 'z'), 'mux.z 100R', 'multiplexer output')
    pin = t.across(t.pin(mux, 'z'), '100R', 'multiplexer output')
    t.holds(pin, '100R 10n mcu.gpio44', 'knob converter input')
    t.between(pin, gnd, '10n', 'knob converter input')


def _backlight(t: Trace, mcu: str) -> None:
    high, low, gnd = _only(t, 'pfet'), _only(t, 'nfet'), spec.GND
    t.need(t.pin(high, 's') == spec.P5V, 'backlight switch: its source is not on +5 V')
    t.holds(t.pin(high, 'd'), 'pfet.d 4*68R', 'backlight switch')
    gate = t.pin(high, 'g')
    t.holds(gate, 'pfet.g 2.2k nfet.d', 'backlight switch gate')
    t.between(gate, spec.P5V, '2.2k', 'backlight switch gate')
    t.need(t.pin(low, 's') == gnd, 'backlight driver: its source is not on GND')
    drive = t.pin(low, 'g')
    t.holds(drive, 'nfet.g 1k 100k', 'backlight driver gate')
    t.between(drive, gnd, '100k', 'backlight off at start')
    t.need(t.across(drive, '1k', 'backlight driver gate') == t.pin(mcu, 'gpio16'), 'backlight driver: not driven by GPIO16')
    t.holds(t.pin(mcu, 'gpio16'), 'mcu.gpio16 1k', 'backlight driver')


def check_nets(board: str, nets: dict[str, set], kinds: dict[str, str] | None = None) -> list[str]:
    """Findings of the circuit rules on {net name: {(ref, pin)}}, from a schematic or from board pads."""
    t = Trace(nets, kinds or {ref: KINDS[p['MPN']] for ref, p in spec.placed(board).items()})
    mcu = _only(t, 'mcu')
    _power(t)
    _usb(t, mcu)
    _processor(t, mcu)
    _rows(t, mcu)
    _backlight(t, mcu)
    return [f'{board}: {e}' for e in t.errors]


def check_pins(table: dict, nets: dict[str, set], mcu: str = 'U1') -> list[str]:
    """The pin table of the firmware against the netlist and against what the processor can do on a pin."""
    at, errors, pins = {node: name for name, nodes in nets.items() for node in nodes}, [], table['pins']
    if set(pins) != set(ROLES):
        errors.append(f'pin table: roles {sorted(set(pins) ^ set(ROLES))}')
    for role, p in pins.items():
        if p['gpio'] != ROLES.get(role):
            errors.append(f'pin table: {role} is GPIO{p["gpio"]}, the circuit has it on GPIO{ROLES.get(role)}')
        if PINS['mcu'].get(str(p['pin'])) != f'gpio{p["gpio"]}':
            errors.append(f'pin table: {role} says GPIO{p["gpio"]} is pin {p["pin"]}')
        if spec.plain(at.get((mcu, str(p['pin'])), '')) != p['net']:
            errors.append(f'pin table: {role} is on {at.get((mcu, str(p["pin"])))}, not on {p["net"]}')
    gpio = {role: p['gpio'] for role, p in pins.items()}
    data = [gpio[f'screen_sda_{n}'] for n in spec.ROWS]
    window = [*data, gpio['screen_scl']]
    if data != list(range(data[0], data[0] + 4)) or max(window) - min(window) > 31 or not (max(window) < 32 or min(window) >= 16):
        errors.append(f'pin table: the screen lines {window} do not fit one PIO window')
    if [gpio[f'signal_{n}'] for n in spec.ROWS] != [40, 41, 42, 43] or gpio['knob'] not in range(44, 48):
        errors.append('pin table: a converter input is not on GPIO40 to 47, or the signals are out of order')
    select = [gpio[f'mux_select_{b}'] for b in range(3)]
    if select != list(range(select[0], select[0] + 3)):
        errors.append(f'pin table: the select lines {select} are not in a row')
    if table['knobs']['order'] != [f'{k} {n}' for n in spec.ROWS for k in 'VT']:
        errors.append('pin table: the knob order is not the order of the multiplexer')
    return errors


def inventory(board: str) -> dict[str, tuple]:
    out = {}
    for line in json.loads(INVENTORY.read_text())['lines']:
        out |= {p['refdes']: (line['mpn'], line['manufacturer'], line['lcsc']) for p in line['placements'] if p['board'] == board and not p['dnp']}
    return out


def check(root: Path, board: str, erc=True) -> list[str]:
    sch = root / spec.FOLDER[board] / 'cad' / f'{board}.kicad_sch'
    errors = []
    with tempfile.TemporaryDirectory() as d:
        if erc:
            kicad('sch', 'erc', '--severity-all', '--format', 'json', '-o', f'{d}/erc.json', sch)
            report = json.loads(Path(f'{d}/erc.json').read_text())
            errors += [f'{board}: ERC {v["type"]}: {v["description"]}' for s in report['sheets'] for v in s['violations']]
        kicad('sch', 'export', 'netlist', '--format', 'kicadxml', '-o', f'{d}/net.xml', sch)
        nets, parts = read_netlist(Path(f'{d}/net.xml'))
    unknown = {r: p[0] for r, p in parts.items() if p[0] not in KINDS}
    if unknown:
        return errors + [f'{board}: unknown parts {unknown}']
    errors += check_nets(board, nets, {r: KINDS[p[0]] for r, p in parts.items()})
    errors += check_pins(json.loads((root / 'hardware/shared/firmware-pins.json').read_text()), nets)
    at = {node: name for name, nodes in nets.items() for node in nodes}
    for pin, want in spec.nets(board).items():
        have = at.pop(pin, None)
        if have != want and not (want is None and (have or '').startswith('unconnected-')):
            errors.append(f'{board}: {pin} is on {have}, the specification says {want}')
    errors += [f'{board}: unexpected pin {pin}' for pin in at]
    if (want := {r: (p['MPN'], p['Manufacturer'], p['LCSC'], p['footprint']) for r, p in spec.placed(board).items()}) != parts:
        errors.append(f'{board}: parts differ from the specification: {sorted(set(parts.items()) ^ set(want.items()))}')
    if (listed := inventory(board)) != (have := {r: p[:3] for r, p in parts.items() if p[0]}):
        errors.append(f'{board}: parts differ from the inventory: {sorted(set(have.items()) ^ set(listed.items()))}')
    return errors


def netlist(board: str) -> dict[str, set]:
    out: dict[str, set] = {}
    for pin, net in spec.nets(board).items():
        out.setdefault(net or f'unconnected-({pin[0]}-{pin[1]})', set()).add(pin)
    return out


def move(*steps):
    """Mutation: put pins on other nets. Pins are written U1.3; a target is a pin or a net name."""
    def change(nets):
        for pin, target in steps:
            node, goal = tuple(pin.split('.')), tuple(target.split('.'))
            net = next(k for k, v in nets.items() if goal in v or k == target)
            for nodes in nets.values():
                nodes.discard(node)
            nets[net].add(node)
    return change


def swap(a, b):
    """Mutation: exchange two pins."""
    def change(nets):
        one, two = tuple(a.split('.')), tuple(b.split('.'))
        x, y = (next(k for k, v in nets.items() if n in v) for n in (one, two))
        nets[x].remove(one), nets[y].remove(two), nets[x].add(two), nets[y].add(one)
    return change


def lift(*pins):
    """Mutation: open pins, each on a net of its own."""
    def change(nets):
        for pin in pins:
            node = tuple(pin.split('.'))
            for nodes in nets.values():
                nodes.discard(node)
            nets[f'OPEN {pin}'] = {node}
    return change


# rule: (expected finding, change to the netlist)
MUTATIONS = {
    'a reversed diode on +12 V': (r'\+12 V entry', swap('D1.1', 'D1.2')),
    'a header turned round': (r'power header', move(('P1.1', 'P1.9'), ('P1.2', 'P1.9'))),
    'a header ground pin on +12 V': (r'power header: a ground pin', move(('P1.3', 'P1.9'))),
    'a fuse with a bypass': (r'\+12 V', move(('L1.1', 'D1.1'))),
    'no input filter': (r'input filter|converter', move(('U4.3', 'L1.1'))),
    'swapped converter pins': (r'converter', swap('U4.2', 'U4.3')),
    'converter feedback from the 5 V rail': (r'converter output voltage', move(('R3.1', '+5V'))),
    'swapped converter feedback resistors': (r'converter output voltage', lambda n: (swap('R3.1', 'R4.2')(n))),
    'a missing converter output capacitor': (r'converter output', move(('C6.1', 'GND'))),
    'USB feeds the converter and the rack': (r'converter output', move(('D2.1', 'D2.2'), ('L2.2', '+5V'))),
    'a reversed diode at the converter': (r'converter output|\+5 V', swap('D2.1', 'D2.2')),
    'the rack feeds USB': (r'VBUS', move(('D3.2', '+5V'), ('J10.A4', '+5V'))),
    'a reversed diode at USB': (r'VBUS|\+5 V', swap('D3.1', 'D3.2')),
    'no bleed at VBUS': (r'VBUS', move(('R103.1', 'GND'))),
    'swapped 3.2 V divider': (r'regulator voltage', lambda n: (swap('R5.1', 'R6.2')(n))),
    'the screens on 5 V': (r'screen 2: pin 7 VDD', move(('J12.7', '+5V'))),
    'the converter supply without its filter': (r'analog supply', move(('U1.59', '+3V2'))),
    'pots on the digital supply': (r'knob T 3: clockwise|analog supply', move(('RV6.3', '+3V2'))),
    'one USB-C resistor for both pins': (r'USB cc2', move(('J10.B5', 'J10.A5'))),
    'swapped USB data lines': (r'wrong data pin', swap('U1.66', 'U1.67')),
    'USB data without its resistor': (r'USB dp', move(('U1.67', 'J10.A6'))),
    'one side of USB swapped': (r'USB d[pn]', swap('J10.B6', 'J10.B7')),
    'a processor supply pin left open': (r'processor pin 41 iovdd', lift('U1.41')),
    'the core supply on 3.2 V': (r'processor pin 32 dvdd', move(('U1.32', '+3V2'))),
    'the pad under the processor left open': (r'processor pin 81 gnd', lift('U1.81')),
    'a connected flash line': (r'flash inside', move(('U1.71', 'GND'))),
    'the core coil turned round': (r'dot of the coil', swap('L401.1', 'L401.2')),
    'a missing core capacitor': (r'\+1V1 has 2 capacitors 100n', move(('C406.1', 'GND'))),
    'a missing supply capacitor': (r'\+3V2 has 13 capacitors 100n', move(('C413.1', 'GND'))),
    'the filter of VREG_AVDD bypassed': (r'VREG_AVDD|vreg_avdd', move(('U1.61', '+3V2'))),
    'a crystal pin on its case': (r'crystal', swap('Y1.1', 'Y1.2')),
    'swapped crystal pins of the processor': (r'crystal', swap('U1.30', 'U1.31')),
    'BOOT and RUN exchanged': (r'BOOT|RUN', swap('U1.75', 'U1.35')),
    'a button that pulls up': (r'RUN: its button', move(('SW2.2', '+3V2'))),
    'swapped debug pads': (r'debug pads', swap('P2.1', 'P2.3')),
    'IN and OUT of a row separated': (r'row 2: IN and OUT', lift('J4.T')),
    'two rows joined': (r'row 1 signal|four signals', move(('J3.T', 'J1.T'), ('J4.T', 'J1.T'), ('R204.1', 'J1.T'))),
    'the OUT jacks of two rows exchanged': (r'IN and OUT are not one net', swap('J2.T', 'J4.T')),
    'an input switch contact left open': (r'switch contact of IN', lift('J5.TN')),
    'a grounded output switch contact': (r'switch contact of OUT', move(('J6.TN', 'GND'))),
    'a sleeve off ground': (r'sleeve', lift('J8.S')),
    'swapped op amp inputs': (r'row 3 amplifier', swap('U2.9', 'U2.10')),
    'an amplifier with its feedback behind the 100 ohm': (r'row 1', move(('R202.2', 'U1.49'))),
    'swapped op amp supplies': (r'analog supply|pin 11', swap('U2.4', 'U2.11')),
    'the bias on the digital supply': (r'bias', move(('R213.1', '+3V2'))),
    'two signals exchanged at the processor': (r'converter input', swap('U1.52', 'U1.53')),
    'the taps of two rows exchanged': (r'converter input', swap('R201.1', 'R204.1')),
    'a reversed V knob': (r'knob V 2: clockwise', swap('RV3.1', 'RV3.3')),
    'a reversed T knob': (r'knob T 4: clockwise', swap('RV8.1', 'RV8.3')),
    'a knob tab off ground': (r'knob V 1: a mounting tab', lift('RV1.4')),
    'V and T of a row exchanged': (r'knob [VT] 1', swap('RV1.2', 'RV2.2')),
    'two multiplexer inputs exchanged': (r'knob', swap('U3.5', 'U3.2')),
    'swapped select lines': (r'multiplexer select', swap('U3.11', 'U3.9')),
    'a multiplexer that is never on': (r'multiplexer: a supply', move(('U3.6', '+3V2A'))),
    'a screen connector turned round': (r'screen 1', lambda n: [swap(f'J11.{a}', f'J11.{9 - a}')(n) for a in range(1, 5)]),
    'data and clock of a screen exchanged': (r'screen 3 (sda|scl)', swap('J13.5', 'J13.6')),
    'reset and command exchanged': (r'screen (rs|reset)', swap('J14.3', 'J14.4')),
    'two screens on one data line': (r'data and a clock line each|screen 2 sda', move(('J12.5', 'J11.5'))),
    'the data lines of two screens exchanged': (r'screen 1 sda: not driven', swap('J11.5', 'J12.5')),
    'a screen with its own chip select': (r'screen cs: not one line', lift('J12.8')),
    'the clock on another pin of the processor': (r'screen clock|scl', swap('U1.11', 'U1.12')),
    'a light without its resistor': (r'backlight', move(('J11.1', 'R506.1'))),
    'a light switch turned round': (r'backlight switch', swap('Q1.2', 'Q1.3')),
    'a light that is on at the start': (r'backlight off at start', move(('R518.2', '+3V2'))),
}

# The pin table of the firmware: (expected finding, change to the table)
TABLE_FAULTS = {
    'a pin table with another GPIO': (r'pin table: signal_2 says', lambda t: t['pins']['signal_2'].update(gpio=42)),
    'a pin table with two roles exchanged': (r'pin table: screen_cs is GPIO14', lambda t: t['pins'].update(screen_cs=t['pins']['screen_rs'], screen_rs=t['pins']['screen_cs'])),
    'a data line outside the PIO window': (r'do not fit one PIO window', lambda t: t['pins']['screen_scl'].update(gpio=40)),
    'a signal on a pin without converter': (r'converter input is not on', lambda t: t['pins']['knob'].update(gpio=36)),
    'another knob order': (r'knob order', lambda t: t['knobs']['order'].reverse()),
}


def mutate() -> int:
    clean = netlist(spec.BOARD) | {'NOWHERE': set()}
    if found := check_nets(spec.BOARD, clean):
        print('FAIL the clean netlist has findings', found)
        return 1
    failed = 0
    for label, (pattern, change) in MUTATIONS.items():
        nets = {k: set(v) for k, v in clean.items()}
        change(nets)
        errors = check_nets(spec.BOARD, nets)
        found = [e for e in errors if re.search(pattern, e)]
        failed += not found
        print(f'PASS rejects {label}: {found[0][:170]}' if found else f'FAIL accepts {label}: {errors}')
    table = REPO / 'hardware/shared/firmware-pins.json'
    if found := check_pins(json.loads(table.read_text()), clean):
        print('FAIL the clean pin table has findings', found)
        return 1
    for label, (pattern, change) in TABLE_FAULTS.items():
        faulty = json.loads(table.read_text())
        change(faulty)
        errors = check_pins(faulty, clean)
        found = [e for e in errors if re.search(pattern, e)]
        failed += not found
        print(f'PASS rejects {label}: {found[0][:170]}' if found else f'FAIL accepts {label}: {errors}')
    # The same rules on edited schematic files, to prove that the KiCad export path reaches them.
    files = {
        'a schematic with an open net': (r'row 1 amplifier', 'inputs', '(label "SUM1"', '(label "OPEN"'),
        'a schematic with another resistor': (r'differ from the inventory', 'inputs', '"RT0603BRD07120KL"', '"RT0603BRD0710KL"'),
    }
    for label, (pattern, sheet, old, new) in files.items():
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(REPO / 'hardware', Path(d) / 'hardware', ignore=shutil.ignore_patterns('fab', 'assembly', 'drawings', '*.glb'))
            path = Path(d) / spec.FOLDER[spec.BOARD] / f'cad/{sheet}.kicad_sch'
            text = path.read_text()
            assert old in text, (sheet, old)
            path.write_text(text.replace(old, new, 1))
            found = [e for e in check(Path(d), spec.BOARD, erc=False) if re.search(pattern, e)]
        failed += not found
        print(f'PASS rejects {label}: {found[0][:170]}' if found else f'FAIL accepts {label}')
    return int(failed > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--mutate', action='store_true')
    options = parser.parse_args()
    if (version := kicad('version')) != KICAD:
        raise SystemExit(f'requires KiCad {KICAD}, found {version}')
    errors = [e for board in spec.BOARDS for e in check(REPO, board)]
    for e in errors:
        print('FAIL', e)
    if errors:
        return 1
    print('PASS schematics: ERC empty, circuit rules, specification and inventory agree')
    return mutate() if options.mutate else 0


if __name__ == '__main__':
    raise SystemExit(main())
