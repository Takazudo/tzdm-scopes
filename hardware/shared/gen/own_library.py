"""Symbols and footprints that no source repository has. Pin numbers come from the data sheets named beside them.

A symbol is a box with one pin per line. Pin types: w = supply input, o = supply output, everything else is passive.
"""
from __future__ import annotations

import spec

PITCH, STUB = 2.54, 2.54


PEG_HOLE = 'Peg_Hole_2.2mm'


def _pins(names: dict[str, str], power=(), out=(), clock=()):
    return [(number, name, 'power_in' if number in power else 'power_out' if number in out else 'passive') for number, name in names.items()]


def _unit(name: str, unit: int, pins) -> str:
    """Pins 1..n: the first half on the left side, the rest on the right side."""
    half = (len(pins) + 1) // 2
    top = round((half - 1) * PITCH / 2 / PITCH) * PITCH
    wide = 5.08 if len(pins) < 5 else 12.7
    body = [f'(rectangle (start {-wide:g} {top + PITCH:g}) (end {wide:g} {top - half * PITCH:g}) (stroke (width 0.254) (type default)) (fill (type background)))']
    for i, (number, label, kind) in enumerate(pins):
        left, row = i < half, i if i < half else len(pins) - 1 - i
        x, y = (-wide - STUB if left else wide + STUB), top - row * PITCH
        effects = '(effects (font (size 1.27 1.27)))'
        body.append(f'(pin {kind} line (at {x:g} {y:g} {0 if left else 180}) (length {STUB}) (name "{label}" {effects}) (number "{number}" {effects}))')
    return f'(symbol "{name}_{unit}_1"\n      ' + '\n      '.join(body) + '\n    )'


def _symbol(name: str, units, what: str) -> str:
    def prop(key, value, hide=True):
        return f'(property "{key}" "{value}" (at 0 0 0) (effects (font (size 1.27 1.27)){" (hide yes)" if hide else ""}))'
    lines = [f'(symbol "{name}"', '    (exclude_from_sim no) (in_bom yes) (on_board yes)', '    ' + prop('Reference', 'U', False), '    ' + prop('Value', name, False),
             '    ' + prop('Footprint', ''), '    ' + prop('Datasheet', ''), '    ' + prop('Description', what)]
    return '\n'.join(lines + ['    ' + _unit(name, n, pins) for n, pins in enumerate(units, 1)] + ['  )'])


_SUPPLY = {'IOVDD', 'DVDD', 'ADC_AVDD', 'VREG_AVDD', 'VREG_VIN', 'VREG_PGND', 'USB_OTP_VDD', 'QSPI_IOVDD', 'GND'}


def symbols() -> dict[str, str]:
    quad = [_pins(dict(zip(spec.QUAD[n], (f'OUT{n}', f'IN{n}-', f'IN{n}+')))) for n in spec.ROWS] + [_pins({'4': 'V+', '11': 'V-'}, power=('4', '11'))]
    table = {
        # RP2350 data sheet, figure 3 (QFN-80)
        'RP2354B': ([_pins(spec.MCU_PINS, power=[p for p, name in spec.MCU_PINS.items() if name in _SUPPLY])], 'Dual-core processor with 2 MB flash, QFN-80'),
        # TI SBOS839, SOIC-14
        'TLV9064IDR': (quad, 'Quad rail-to-rail op amp, 10 MHz'),
        # Nexperia 74HC4051 data sheet, TSSOP16
        '74HC4051PW': ([_pins({'13': 'Y0', '14': 'Y1', '15': 'Y2', '12': 'Y3', '1': 'Y4', '5': 'Y5', '2': 'Y6', '4': 'Y7', '3': 'Z', '11': 'S0', '10': 'S1', '9': 'S2',
                               '6': 'E', '7': 'VEE', '8': 'GND', '16': 'VCC'}, power=('7', '8', '16'))], '8-channel analog multiplexer'),
        # TI SLVSD91, DDC package
        'TPS562208DDCR': ([_pins({'3': 'VIN', '5': 'EN', '1': 'GND', '4': 'VFB', '6': 'VBST', '2': 'SW'}, power=('1', '3'))], 'Synchronous step-down converter, forced PWM'),
        # Diodes DS32260, SOT25
        'AP7365-WG-7': ([_pins({'1': 'IN', '3': 'EN', '2': 'GND', '4': 'ADJ', '5': 'OUT'}, power=('1', '2'), out=('5',))], 'Adjustable 600 mA regulator'),
        # ST USBLC6-2 data sheet, SOT23-6L
        'USBLC6-2SC6': ([_pins({'1': 'IO1', '2': 'GND', '3': 'IO2', '4': 'IO2', '5': 'VBUS', '6': 'IO1'})], 'USB ESD protection'),
        # Alpha SP26030017: seen from the front with the terminals down, 1 is at the left and clockwise moves the wiper to 3
        'RV09AF': ([_pins({'1': 'CCW', '2': 'WIPER', '3': 'CW', '4': 'MOUNT', '5': 'MOUNT'})], '9 mm potentiometer, 25 mm shaft with a white line'),
        # AOS AO3401A, SOT23
        'PMOS': ([_pins({'1': 'G', '2': 'S', '3': 'D'})], 'P-channel MOSFET'),
        # Diodes DS30144, SOT23
        'NMOS': ([_pins({'1': 'G', '2': 'S', '3': 'D'})], 'N-channel MOSFET'),
        # Abracon drawing 456603
        'Crystal_GND24': ([_pins({'1': '1', '2': 'GND', '3': '3', '4': 'GND'})], 'Crystal with grounded case'),
        'L': ([_pins({'1': '1', '2': '2'})], 'Coil'),
        # ER-TFT1.47-2 data sheet for the names, XUNPU FPC-05FB-NPH20 drawing for the part
        'FPC-05FB-8PH20': ([_pins({'1': 'LEDA', '2': 'GND', '3': 'RESET', '4': 'RS', '5': 'SDA', '6': 'SCL', '7': 'VDD', '8': 'CS', 'M': 'MOUNT'})], 'Flat cable connector, 8 contacts, both sides'),
        # HRO TYPE-C-31-M-12 drawing
        'TYPE-C-31-M-12': ([_pins({**dict(zip(('A1', 'A4', 'A5', 'A6', 'A7', 'A8', 'A9', 'A12'), ('GND', 'VBUS', 'CC1', 'DP1', 'DN1', 'SBU1', 'VBUS', 'GND'))),
                                   **dict(zip(('B1', 'B4', 'B5', 'B6', 'B7', 'B8', 'B9', 'B12'), ('GND', 'VBUS', 'CC2', 'DP2', 'DN2', 'SBU2', 'VBUS', 'GND'))), 'SH': 'SHIELD'})],
                           'USB-C receptacle, USB 2.0'),
        # XKB TS-1187A drawing: the two pads of a side are joined
        'TS-1187A': ([_pins({'1': 'A', '2': 'B'})], 'Push button'),
        'SWD': ([_pins({'1': 'SWCLK', '2': 'GND', '3': 'SWDIO'})], 'Debug pads'),
    }
    return {name: _symbol(name, units, what) for name, (units, what) in table.items()}


def _footprint(name: str, what: str, pads, body, courtyard, dot) -> str:
    def rect(box, layer, width):
        (x0, y0), (x1, y1) = box
        return f'(fp_rect (start {x0:g} {y0:g}) (end {x1:g} {y1:g}) (stroke (width {width}) (type solid)) (fill no) (layer "{layer}"))'

    def text(key, value, y, layer):
        return f'(property "{key}" "{value}" (at 0 {y:g} 0) (layer "{layer}") (effects (font (size 1 1) (thickness 0.15))))'
    lines = [f'(footprint "{name}"', '  (version 20260206) (generator "tzdm_scopes_library") (layer "F.Cu")', f'  (descr "{what}")',
             '  ' + text('Reference', 'REF**', courtyard[0][1] - 1, 'F.SilkS'), '  ' + text('Value', name, courtyard[1][1] + 1, 'F.Fab'), '  (attr smd)',
             '  ' + rect(body, 'F.Fab', 0.1), '  ' + rect(courtyard, 'F.CrtYd', 0.05),
             f'  (fp_circle (center {dot[0]:g} {dot[1]:g}) (end {dot[0] + 0.1:g} {dot[1]:g}) (stroke (width 0.2) (type solid)) (fill no) (layer "F.SilkS"))']
    lines += [f'  (pad "{n}" smd roundrect (at {x:g} {y:g}) (size {w:g} {h:g}) (layers "F.Cu" "F.Mask" "F.Paste") (roundrect_rratio {min(0.25, 0.1 / min(w, h)):.4g}))'
              for n, x, y, w, h in pads]
    return '\n'.join(lines + ['  (embedded_fonts no)', ')']) + '\n'


def footprints() -> dict[str, str]:
    """The cable enters the connector at its lower edge (+y). Pad 1 is on the right, seen from above with the cable below."""
    contacts = [(str(n), round(1.75 - 0.5 * (n - 1), 3), 0, 0.3, 1.2) for n in range(1, 9)]
    return {
        spec.FPC_FP: _footprint(spec.FPC_FP, 'XUNPU FPC-05FB-8PH20, land of the maker drawing: FPC 0.5PH H2.0 rev A. The open lock reaches 3.0 mm.',
                                contacts + [('M', -3.3, 3.25, 2, 1.8), ('M', 3.3, 3.25, 2, 1.8)], ((-3.75, 0.2), (3.75, 5.1)), ((-4.55, -0.85), (4.55, 5.35)), (2.4, -0.4)),
        'L_Abracon_AOTA-B201610': _footprint('L_Abracon_AOTA-B201610', 'Abracon AOTA-B201610S3R3-101-T, land of the Raspberry Pi RP2350 minimal board R4. The dot of the part goes to pad 1.',
                                             [('1', -0.7, 0, 0.7, 1.7), ('2', 0.7, 0, 0.7, 1.7)], ((-1, -0.8), (1, 0.8)), ((-1.15, -0.95), (1.15, 0.95)), (-1.4, 0.7)),
        spec.POT_FP: '\n'.join([
            f'(footprint "{spec.POT_FP}"', '  (version 20260206) (generator "tzdm_scopes_library") (layer "F.Cu")',
            '  (descr "Alpha RV09AF-40, P.C.B. mounting hole detail of SP26030017. 10.6 is over the outer edges of the slots, which have their upper limit, 2.0 x 2.4 with the round ends of a cutter. Origin at the shaft, terminals down.")', '  (attr through_hole)',
            '  (property "Reference" "REF**" (at 0 -12 0) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))',
            f'  (property "Value" "{spec.POT_FP}" (at 0 12 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))',
            *(f'  (fp_rect (start {a} {b}) (end {c} {d}) (stroke (width {w}) (type solid)) (fill no) (layer "{layer}"))' for a, b, c, d, w, layer in
              ((-4.9, -5.5, 4.9, 5.5, 0.1, 'F.Fab'), (-4.5, 5.5, 4.5, 6.4, 0.1, 'F.Fab'), (-5.95, -5.6, 5.95, 7.95, 0.05, 'F.CrtYd'))),
            '  (fp_circle (center 0 0) (end 3 0) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Fab"))',
            *(f'  (pad "{n}" thru_hole circle (at {x} 7) (size 1.7 1.7) (drill 1.0) (layers "*.Cu" "*.Mask"))' for n, x in (('1', -2.5), ('2', 0), ('3', 2.5))),
            *(f'  (pad "{n}" thru_hole oval (at {x} 0) (size 2.6 3.0) (drill oval 2.0 2.4) (layers "*.Cu" "*.Mask"))' for n, x in (('4', -4.4), ('5', 4.4))),
            f'  (model "${{KIPRJMOD}}/../../shared/lib/{spec.LIB}.3dshapes/{spec.POT_FP}.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))',
            '  (embedded_fonts no)', ')', '']),
        PEG_HOLE: '\n'.join([
            f'(footprint "{PEG_HOLE}"', '  (version 20260206) (generator "tzdm_scopes_library") (layer "F.Cu")', '  (descr "Hole for a peg of the printed screen holder, not plated")',
            '  (property "Reference" "REF**" (at 0 -2.2 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))',
            f'  (property "Value" "{PEG_HOLE}" (at 0 2.2 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))',
            '  (attr board_only exclude_from_pos_files exclude_from_bom)', '  (pad "" np_thru_hole circle (at 0 0) (size 2.2 2.2) (drill 2.2) (layers "*.Cu" "*.Mask"))',
            '  (embedded_fonts no)', ')', '']),
    }
