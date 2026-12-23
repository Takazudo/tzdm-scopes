#!/usr/bin/env python3
"""Simulate and calculate the gates of the circuit, and write results.json.

    python3 hardware/shared/sim/run.py            # every gate; needs ngspice 42 and numpy
    python3 hardware/shared/sim/run.py --check    # offline: the recorded results belong to the current circuit

Decks are built from gen/spec.py. No maker's model is used: the op amp, the converter and the diodes are models written from the
data sheet figures named below, so nothing here has a redistribution problem and nothing here is a measurement.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'gen')]
import spec  # noqa: E402

if '--check' not in sys.argv:       # the offline check runs in CI without numpy
    import numpy as np

RESULTS = HERE / 'results.json'
PIN_LIMITS = (0.05, 3.25)

# TLV9064, TI SBOS839N: 10 MHz, 130 dB, phase margin 55 degrees at gain 1, 6.5 V/us, open-loop output impedance 100 ohm, inputs 2 pF
# differential and 4 pF common mode, offset 2 mV over temperature, inputs clamped to both supplies by diodes, 10 mA allowed.
# The second pole at 14.3 MHz gives the 55 degrees. The supply current is 0.54 mA and half of the output current: a class AB stage
# takes only the sourced half wave from the supply, and the fundamental of that is half of the signal.
OPAMP = '''.subckt TLV9064 o n p vp vm
CD p n 2p
CP p vm 4p
CN n vm 4p
DP1 p vp ESD
DP2 vm p ESD
DN1 n vp ESD
DN2 vm n ESD
.model ESD D (IS=1e-14 N=1 RS=20)
B1 vm x I=min(max(62.83e-3*(v(p)-v(n)+{vos}), -6.5e-3), 6.5e-3)
R1 x vm 50Meg
C1 x vm 1n
D1 x hi DCL
D2 lo x DCL
BH hi vm V=max(v(vp,vm)-0.02, 0)
BL lo vm V=0.02
.model DCL D (IS=1e-9 N=0.05)
G2 vm y x vm 1e-3
R2 y vm 1k
C2 y vm 11.1p
E3 z vm y vm 1
R3 z y3 100
VS y3 o 0
B2 vp vm I=0.54e-3*max(min(v(vp,vm)/1.8, 1), 0) + 0.5*i(VS)
.ends
'''
SS14 = '.model SS14 D (IS=3.1177e-07 N=1.00 RS=0.07 EG=0.69 XTI=2 CJO=200p M=0.5 TT=10n BV=40 IBV=0.2m)\n'      # tzdm-vcf@ee4cff1 diodes.lib: Vishay typical curve

# Figures for the current budget: (typical, highest used here, source)
LOADS_3V2 = {
    'four screens': (4 * 8, 4 * 10, 'ER-TFT1.47-2 data sheet, operating current for VDD: 8 mA typical, 10 mA maximum each'),
    'processor core': (20, 32, 'RP2350 data sheet table 1693: 14.7 mA at VREG_VIN with one busy core; the second core, PIO and DMA are an allowance'),
    'processor pins': (22, 28, 'calculated: 8 lines of 30 pF, clocks at 37.5 MHz and data at half of it, 3.2 V; the higher figure is for 38 pF'),
    'analog': (6, 7, 'op amp 0.54 mA typical and 0.75 mA maximum per amplifier, eight pots of 10 k, bias divider, converter'),
}
LED_VF = (3.0, 2.8, 'ER-TFT1.47-2 data sheet: 3.0 V typical at 60 mA, 3.2 V maximum; 2.8 V is an assumed lower end at 15 to 25 mA')
BUCK_LOSS = 0.20                    # W, TPS562208 figure 5-18: 0.83 at 12 V in, 0.2 A, 5 V out
FUSE = {'hold_20C': 0.160, 'hold_50C': 0.120, 'r_min': 1.2, 'r_max': 4.5}       # 1206L016 data sheet
# Share of the capacitance left under DC, typical, from the characteristic data on Samsung's product pages (CL31A106KBHNNN, CL21A226MAQNNN).
C_BIAS = {'10u at 11 V': 0.36, '22u at 4.5 V': 0.535, '22u at 3.2 V': 0.69}
C22_LOW = 0.8                       # tolerance of the 22 uF part, -20 %


def value(text: str) -> float:
    number, unit = re.match(r'([\d.]+)([pnukM]?)', text).groups()
    return float(number) * {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'k': 1e3, 'M': 1e6, '': 1}[unit]


def part(role: str) -> float:
    """Value of the first part with this role."""
    return next(value(p['value']) for p in spec.placed().values() if p['Role'] == role)


def circuit_digest() -> str:
    """Hash of everything the results are built from: values, nets and this script."""
    parts = {r: p['value'] for r, p in spec.placed().items()}
    nets = sorted((r, p, n or '') for (r, p), n in spec.nets().items())
    return hashlib.sha256(json.dumps([parts, nets, hashlib.sha256((HERE / 'run.py').read_bytes()).hexdigest()]).encode()).hexdigest()


def ngspice(deck: str, columns: list[str], control: str) -> 'np.ndarray':
    """Runs a deck and returns the columns of its print vectors, the sweep variable first."""
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / 'deck.cir'
        path.write_text(f'* tzdm-scopes\n{deck}\n.options gmin=1e-13 reltol=1e-4\n.control\nset wr_singlescale\nset wr_vecnames\noption numdgt=9\n{control}\n'
                        f'wrdata {d}/out {" ".join(columns)}\nquit\n.endc\n.end\n')
        r = subprocess.run(['ngspice', '-b', str(path)], capture_output=True, text=True, cwd=d)
        if not (Path(d) / 'out').exists():
            raise SystemExit(f'ngspice failed:\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}')
        return np.loadtxt(Path(d) / 'out', skiprows=1)


def inputs_deck(supply: str = '3.208', source_ohm: float = 1e3, vos: float = 0, wire: float = 0, c22: float = 1) -> str:
    """The inputs sheet, the filter of the analog supply and the pots. Each IN jack is fed by VSn over source_ohm."""
    name = lambda net: 'open' if net is None else {'GND': '0'}.get(spec.plain(net), re.sub(r'\W', '_', spec.plain(net)).lower())
    nets, lines, amps = spec.nets(), [OPAMP, f'.param vos={vos}', f'VDD _3v2 0 {supply}'], {}
    for sheet, p in spec.parts(spec.BOARD):
        pin = lambda n: name(nets[p.ref, n])
        analog = sheet == 'inputs' or p.attributes['Role'] == 'filter of the analog supply'
        if analog and p.symbol in 'RC':
            aged = C_BIAS['22u at 3.2 V'] * c22 if p.symbol == 'C' and value(p.value) > 5e-6 else 1
            lines.append(f'{p.ref} {pin("1")} {pin("2")} {value(p.value) * aged:g}')
        elif p.symbol == 'PTV09A':
            lines += [f'{p.ref} {pin("3")} 0 10k']
        elif p.symbol == 'TLV9064IDR' and p.unit < 5:
            lines.append(f'XU{p.unit} {" ".join(pin(n) for n in spec.QUAD[p.unit])} _3v2a 0 TLV9064')
    for n in spec.ROWS:
        lines += [f'VS{n} s{n} 0 {{vs{n}}} AC {{ac{n}}}', f'RS{n} s{n} ch{n} {source_ohm:g}']
        if wire:
            lines.append(f'CW{n} ch{n} 0 {wire:g}')
    return '\n'.join(lines)


def params(volts=(0, 0, 0, 0), ac=(0, 0, 0, 0)) -> str:
    return '.param ' + ' '.join(f'vs{n}={v} ac{n}={a}' for n, v, a in zip(spec.ROWS, volts, ac))


def gate_model() -> dict:
    """The op amp model alone, as a follower and open loop: without this a dead amplifier passes most gates below."""
    base = OPAMP + '.param vos=0\nVDD vp 0 5\n'
    ac = ngspice(base + 'VI p 0 2.5 AC 1\nLB o n 1e6\nCB n 0 1e3\nX1 o n p vp 0 TLV9064', ['vdb(o)', 'vp(o)'], 'ac dec 200 1k 100meg')
    i = int(np.argmax(ac[:, 1] < 0))
    step = ngspice(base + 'VI p 0 PWL(0 0.5 1u 0.5 1.001u 4.5)\nX1 o o p vp 0 TLV9064', ['v(o)'], 'tran 1n 3u')
    t = [float(np.interp(v, step[:, 1], step[:, 0])) for v in (1.5, 3.5)]
    r = {'unity_gain_hz': float(ac[i, 0]), 'phase_margin_deg': float(180 + np.degrees(np.unwrap(ac[:, 2]))[i]), 'slew_v_per_us': 2e-6 / (t[1] - t[0]),
         'follower_v': float(step[-1, 1]), 'data_sheet': 'SBOS839N: 10 MHz, 55 degrees, 6.5 V/us'}
    return r | {'pass': 7e6 < r['unity_gain_hz'] < 11e6 and abs(r['phase_margin_deg'] - 55) < 8 and abs(r['slew_v_per_us'] - 6.5) < 0.7 and abs(r['follower_v'] - 4.5) < 0.01}


# --- gates --------------------------------------------------------------------------------------------------------------------------

def supply_corners() -> dict:
    """3.2 V: reference 0.8 V +/-2 %, load regulation is inside it, 0.1 % resistors."""
    ratio = 1 + part('3.2 V setting') / 1e3
    low, high = (0.8 * (1 + s * 0.02) * (1 + (ratio - 1) * (1 + s * 0.002)) for s in (-1, 1))
    return {'low_v': low, 'nominal_v': 0.8 * ratio, 'high_v': high}


def gate_supply() -> dict:
    s = supply_corners()
    return s | {'limits': 'screen VDD 2.5 to 3.3 V in operation; RP2350 USB_OTP_VDD and VREG_AVDD 3.135 to 3.63 V, ADC_AVDD 2.97 V and more',
                'pass': s['low_v'] >= 3.135 and s['high_v'] <= 3.3}


def gate_range() -> dict:
    """Voltage at the converter pins from -12 to +12 V, over supply, resistor, offset and 1 k source corners."""
    worst, analog = [9, -9], []
    s = supply_corners()
    for supply, vos in itertools.product((s['low_v'], s['nominal_v'], s['high_v']), (-2e-3, 2e-3)):
        out = ngspice(inputs_deck(f'{supply}', 0, vos) + '\n' + params(), ['v(sig1)', 'v(_3v2a)'], 'dc VS1 -12 12 1')
        # 0.1 % in each of five resistors: gain +/-0.2 %, zero +/-0.2 % of the supply
        margin = 0.002 * 1.44 + 0.002 * supply / 2
        worst = [min(worst[0], out[:, 1].min() - margin), max(worst[1], out[:, 1].max() + margin)]
        analog += list(out[:, 2])
        if supply == s['nominal_v'] and vos > 0:
            x, y, rail = out[:, 0], out[:, 1], out[0, 2]
            slope, zero = np.polyfit(x, y, 1)
    return {'pin_min_v': worst[0], 'pin_max_v': worst[1], 'analog_supply_v': [min(analog), max(analog)], 'nominal_analog_supply_v': rail, 'gain': slope,
            'zero_of_supply': (zero - 2e-3 * 1.12) / rail, 'zero_error_mv_at_jack': 1e3 * (2e-3 * 1.12 + 0.002 * rail / 2) / 0.12,
            'scale_error_percent': 100 * (s['high_v'] / s['nominal_v'] - 1 + 0.002),
            'pass': bool(abs(slope + 0.12) < 1e-3 and worst[0] >= PIN_LIMITS[0] and worst[1] <= PIN_LIMITS[1] and worst[1] <= min(analog) + 0.2)}


def gate_bandwidth() -> dict:
    out = ngspice(inputs_deck() + '\n' + params(ac=(1, 0, 0, 0)), ['vdb(sig1)'], 'ac dec 200 10 2meg')
    f, db = out[:, 0], out[:, 1] - out[0, 1]
    at = lambda hz: float(np.interp(math.log(hz), np.log(f), db))
    corner = float(np.exp(np.interp(3.0103, -db, np.log(f))))
    return {'db_at_20k': at(20e3), 'minus_3db_hz': corner, 'low_frequency_gain': 10 ** (out[0, 1] / 20),
            'attenuation_db_at_half_the_rate': {'125 kS/s': at(62.5e3), '500 kS/s': at(250e3)},
            'aliasing': 'a tone above half the sample rate folds down with only this much attenuation; the firmware has to average before it drops samples',
            'pass': abs(10 ** (out[0, 1] / 20) - 0.12) < 1e-3 and at(20e3) >= -1 and corner >= 100e3}


def gate_load() -> dict:
    """What the scope does to the signal it watches, with power, and without power."""
    result = {}
    for label, supply in (('on', '3.208'), ('off', '0')):
        out = ngspice(inputs_deck(supply, 1e3) + '\n' + params(), ['v(ch1)', 'i(VS1)', 'v(_3v2a)'], 'dc VS1 -10 10 0.5')
        volts, amps, rail = out[:, 0], -out[:, 2], out[:, 3]
        live = np.abs(volts) > 2 if label == 'off' else np.ones(len(volts), bool)
        load = 1 / np.polyfit(volts, amps, 1)[0] if label == 'on' else float(np.min(np.abs(volts[live] / amps[live])))
        zero = int(np.argmin(np.abs(volts)))
        result[label] = {'load_ohm': float(load), 'offset_mv_1k_source_at_0v': float(1e3 * (out[zero, 1])), 'current_ua_at_0v': float(1e6 * amps[zero]),
                         'analog_rail_v': float(rail.max())}
    span = ngspice(inputs_deck('3.208', 1e3) + '\n' + params(), ['v(ch1)'], 'dc VS1 0 5 5')
    result['pitch_cv_error_mv_0_to_5v'] = [float(1e3 * (v - s)) for s, v in span[:, :2]]
    result['pass'] = result['on']['load_ohm'] >= 0.99e6 and result['off']['load_ohm'] >= 0.99e6
    return result


def gate_crosstalk() -> dict:
    """Row 1 driven, all sources 1 k: level at the tips and at the converter pins of the other rows."""
    # The converter measures against the analog supply, so a pin at half supply reads (v(sig) - v(supply) / 2)
    names = [f'vdb(ch{r})' if n == 'ch' else f'db(v(sig{r})-0.5*v(_3v2a))' for r in (2, 3, 4) for n in ('ch', 'sig')] + ['vdb(sig1)', 'vdb(ch1)']
    levels = []
    for low in (1, C22_LOW):
        out = np.atleast_2d(ngspice(inputs_deck(c22=low) + '\n' + params(ac=(1, 0, 0, 0)), names, 'ac lin 1 10k 10k'))[0]
        levels.append((float(max(out[1], out[3], out[5]) - out[8]), float(max(out[2], out[4], out[6]) - out[7])))
    (tips, pins), (_, low) = levels
    return {'at_the_jacks_db': tips, 'on_the_screens_db': pins, 'on_the_screens_db_with_22uf_at_minus_20_percent': low, 'note': 'circuit only: shared bias and shared analog supply, which is the reference of the converter; tracks and the multiplexing converter add to it',
            'pass': bool(tips <= -80 and pins <= -80)}


def gate_overvoltage() -> dict:
    result, ok = {}, True
    for label, supply in (('on', '3.208'), ('off', '0')):
        for volts in (-12, 12):
            v = (volts,) * 4                        # all four rows at once: the worst case for the supply
            out = np.atleast_2d(ngspice(inputs_deck(supply, 0) + '\n' + params(v), ['i(VS1)', 'v(sum1)', 'v(_3v2a)', 'v(sig1)'], 'dc VS1 {0} {0} 1'.format(volts)))[0]
            clean = np.atleast_2d(ngspice(inputs_deck(supply, 0) + '\n' + params(), ['v(_3v2a)'], 'dc VS1 0 0 1'))[0][1]
            result[f'{volts:+d} V, power {label}'] = {'jack_current_ua': 1e6 * float(-out[1]), 'input_node_v': float(out[2]), 'rail_lift_v': float(out[3] - clean), 'converter_pin_v': float(out[4])}
            ok &= abs(out[1]) < 10e-3 and abs(out[3] - clean) < 0.1 and -0.3 <= out[4] <= 3.5
    return result | {'limit': 'op amp input clamps 10 mA; 1 M 0603 resistor 75 V, 0.1 W', 'pass': bool(ok)}


def gate_settling() -> dict:
    """RP2350 data sheet: about 1 pF across the input, 2 us per sample, effective input resistance above 100 k."""
    series, hold = part('converter input 1'), 10e-9 * 0.9
    lsb = 1 / 4096
    share = 1e-12 / hold / lsb                      # full-scale step of the sampling capacitor, in LSB
    tau = series * 10e-9
    left = {'four channels': share * math.exp(-8e-6 / tau), 'one channel': share * math.exp(-2e-6 / tau) / (1 - math.exp(-2e-6 / tau))}
    ron = 1000.0                                    # 74HC4051 at 3.15 V: the data sheet gives limits for 4.5 V (180 ohm) and none for 2 V; assumed
    knob = (10e3 / 4 * 1.2 + ron + part('converter input of the knobs')) * 10e-9 * 1.1
    need = knob * math.log(2 * 4096)
    return {'kick_lsb': share, 'left_after_the_next_sample_lsb': left, 'filter_us': 1e6 * tau, 'gain_error_from_100k_percent': 100 * series / 100e3,
            'knob_time_constant_us': 1e6 * knob, 'knob_settling_to_half_lsb_us': 1e6 * need, 'knob_wait_us': spec.firmware_pins()['knobs']['settle_us'],
            'pass': share <= 0.5 and need <= spec.firmware_pins()['knobs']['settle_us'] * 1e-6}


def gate_loop() -> dict:
    """Loop gain of an input amplifier, opened at the inverting input. Extra capacitance at the summing node stands for tracks."""
    worst = {}
    for stray in (0, 10e-12):
        deck = inputs_deck(source_ohm=0, wire=0)
        deck = re.sub(r'^XU1 (\S+) (\S+) (\S+)', r'XU1 \1 probe \3', deck, flags=re.M) + '\n' + params()
        deck += f'\nCSTRAY sum1 0 {stray:g}\nLT probe sum1 1e6\nCT probe inj 1e3\nVI inj 0 AC 1\nCIN sum1 0 6p\n'
        out = ngspice(deck, ['vdb(sum1)', 'vp(sum1)'], 'ac dec 200 10k 100meg')
        f, db, ph = out[:, 0], out[:, 1], np.degrees(np.unwrap(out[:, 2]))
        i = int(np.argmax(db < 0))
        if db[0] < 20 or i == 0:
            raise SystemExit('the loop has no gain at 10 kHz: the deck is wrong')
        margin = (ph[i] + 180) % 360 - 180          # the inversion of the amplifier is the 180 degrees
        worst[f'{stray * 1e12:.0f} pF'] = {'crossover_hz': float(f[i]), 'phase_margin_deg': float(margin)}
    return worst | {'pass': all(w['phase_margin_deg'] >= 45 for w in worst.values())}


def budget() -> dict:
    """Currents from the 3.2 V rail back to the bus."""
    out = {}
    fb = 1 + part('converter output voltage') / 10e3
    for k, (label, vfb, drop, bus) in enumerate((('typical', 0.768, 0.30, 12.0), ('highest', 0.787, 0.26, 11.4))):
        buck = vfb * (fb if k == 0 else 1 + (fb - 1) * 1.02)
        rail = buck - drop
        three = sum(v[k] for v in LOADS_3V2.values()) * 1e-3
        led = (rail - LED_VF[k] - 0.01) / (part('backlight current of screen 1') * (1 if k == 0 else 0.99))
        five = three + 4 * led + rail / 2.2e3
        power = buck * five + BUCK_LOSS
        ptc = 2.5 if k == 0 else FUSE['r_max']
        amps = power / 11
        for _ in range(30):
            amps = power / (bus - 0.35 - ptc * amps)
        out[label] = {'converter_v': buck, 'five_volt_rail_v': rail, 'load_3v2_a': three, 'led_each_a': led, 'load_5v_a': five, 'bus_v': bus, 'bus_current_a': amps}
    usb = 5.25 - 0.26
    led = (usb - LED_VF[1]) / (part('backlight current of screen 1') * 0.99)
    out['usb'] = {'led_each_a': led, 'current_a': sum(v[1] for v in LOADS_3V2.values()) * 1e-3 + 4 * led + usb / 2.2e3}
    return out


def gate_current() -> dict:
    b = budget()
    amps = b['highest']['bus_current_a']
    hold40 = FUSE['hold_20C'] + (FUSE['hold_50C'] - FUSE['hold_20C']) * 2 / 3
    return b | {'fuse_hold_a': {'20 C': FUSE['hold_20C'], '40 C': hold40, '50 C': FUSE['hold_50C']}, 'margin_at_50C_percent': 100 * (FUSE['hold_50C'] / amps - 1),
                'led_limit': '60 mA per screen; 68 ohm 0603 is rated for 100 mW', 'resistor_mw_from_usb': 1e3 * b['usb']['led_each_a'] ** 2 * 68,
                'sources': {k: v[2] for k, v in LOADS_3V2.items()} | {'light': LED_VF[2], 'converter': 'TPS562208 data sheet SLVSD91D figure 5-18: 0.2 W of loss at 12 V and 0.2 A'},
                'pass': amps < FUSE['hold_50C'] and b['usb']['current_a'] < 0.5 and b['usb']['led_each_a'] ** 2 * 68 < 0.1 and b['usb']['led_each_a'] < 0.06}


def output_capacitors() -> int:
    return sum(p['Role'] == 'converter output' and p['value'].startswith('22u') for p in spec.placed().values())


def switching_deck(load: float, start: bool) -> tuple[str, float]:
    """The converter as a switch with a fixed ratio, with real coils and capacitors at their DC bias. It has no control loop."""
    c12, c22 = 10e-6 * C_BIAS['10u at 11 V'], 22e-6 * C_BIAS['22u at 4.5 V']
    vout = budget()['typical']['converter_v']
    t, on = 1 / 580e3, (vout + 0.02) / 11.2
    return f'''{SS14}
VBUS bus0 0 {"PWL(0 0 1u 12)" if start else "12"}
LBUS bus0 bus 0.5u
RBUS bus 0 1k
DIN bus posd SS14
RF posd p12 {FUSE["r_min"] if start else 2.5}
C1 p12 p12e {c12}
RC1 p12e 0 5m
L1 p12 l1b 10u
RL1 l1b vin 0.1
C2 vin vine {c12}
RC2 vine 0 5m
C3 vin 0 90n
{"" if start else f"""S1 vin sw g 0 SW1
S2 sw 0 0 g SW2
VG g 0 PULSE(-1 1 0 5n 5n {on * t} {t})
.model SW1 SW(RON=0.14 ROFF=1e6 VT=0 VH=0.1)
.model SW2 SW(RON=0.084 ROFF=1e6 VT=0 VH=0.1)
L2 sw l2b 4.7u IC=0
RL2 l2b out 0.06
C5 out oute {output_capacitors() * c22} IC={vout}
RC5 oute 0 3m
DO out five SS14
C7 five 0 9u IC={vout - 0.3}
IL five 0 {load}"""}''', t


def gate_converter() -> dict:
    b = budget()['typical']
    deck, period = switching_deck(b['load_5v_a'], False)
    out = ngspice(deck, ['i(VBUS)', 'v(p12)', 'v(vin)', 'v(out)', 'v(five)', 'i(L2)'], f'tran 10n 600u 540u 10n uic')
    pp = lambda k: float(np.ptp(out[:, k]))
    # Input filter against the negative input resistance of the converter, at the lowest bus voltage and the highest load
    high = budget()['highest']
    c12 = 10e-6 * C_BIAS['10u at 11 V']
    impedance = math.sqrt(10e-6 / c12)              # of the coil and the capacitor behind it
    peak = impedance ** 2 / 0.1                     # at resonance, damped by the coil resistance alone
    negative = 10.4 ** 2 / (high['converter_v'] * high['load_5v_a'] + BUCK_LOSS)
    c_out = output_capacitors() * 22 * C_BIAS['22u at 4.5 V']
    return {'bus_current_ripple_ma': 1e3 * pp(1), 'ripple_mv': {'after the fuse': 1e3 * pp(2), 'converter input': 1e3 * pp(3), 'converter output': 1e3 * pp(4), '5 V rail': 1e3 * pp(5)},
            'coil_current_a': [float(out[:, 6].min()), float(out[:, 6].max())], 'coil_saturation_a': 2.9, 'output_capacitance_uf': {'nominal': output_capacitors() * 22, 'at 4.5 V': c_out, 'at 4.5 V and -20 %': c_out * C22_LOW},
            'filter_peak_ohm': peak, 'converter_negative_ohm': negative,
            'control_loop': 'NOT SIMULATED: TI gives no model of the ratio control. Coil and output capacitance are inside its table 7-2 for 3.3 to 5 V: 3.3 to 4.7 uH, 20 to 68 uF',
            'pass': pp(1) < 2e-3 and pp(4) < 0.03 and float(out[:, 6].max()) < 2.9 and peak < negative / 2 and c_out * C22_LOW >= 20 and output_capacitors() * 22 <= 68}


def gate_inrush() -> dict:
    """Bus switched on in 1 us with the coldest fuse. The converter then charges its output in its soft start of 1 ms."""
    deck, _ = switching_deck(0, True)
    out = ngspice(deck, ['i(VBUS)', 'v(vin)'], 'tran 20n 400u 0 20n uic')
    amps = -out[:, 1]
    energy = float(np.sum((amps[1:] ** 2 + amps[:-1] ** 2) / 2 * np.diff(out[:, 0])))
    vout = budget()['typical']['converter_v']
    charge = (output_capacitors() * 22e-6 + 10e-6 + 10e-6 + 22e-6 + 25e-6) * vout / 1e-3 * vout / 11 / 0.8      # all capacitors at nominal value within 1 ms
    return {'peak_a': float(amps.max()), 'i2t_a2s': energy, 'highest_input_v': float(out[:, 2].max()), 'soft_start_bus_current_a': charge,
            'limits': 'SS14 40 A for one half wave; converter input 17 V in operation, 19 V absolute; the fuse needs 0.3 s at 1 A to trip',
            'usb': 'the 5 V rail puts 10 uF behind D3 at once, the limit of USB; the 3.2 V rail charges through the current limit of the regulator, 0.8 to 1.4 A for about 0.1 ms',
            'pass': float(amps.max()) < 40 and float(out[:, 2].max()) < 17}


def gate_heat() -> dict:
    b = budget()
    high = b['highest']
    usb = 5.25 - 0.26
    ldo = {'rack': (high['five_volt_rail_v'] - 3.144) * high['load_3v2_a'], 'USB': (usb - 3.144) * high['load_3v2_a']}
    rise = {k: 169 * v for k, v in ldo.items()}
    buck = 0.2 * 90                                  # DDC package 90 K/W on the maker's test board
    return {'regulator_w': ldo, 'regulator_rise_k': rise, 'converter_rise_k': buck, 'ambient_c': 50, 'limit_c': 125,
            'sources': 'AP7365 DS32260 rev 11: SOT25 169 K/W; TPS562208 SLVSD91D thermal table',
            'pass': 50 + max(*rise.values(), buck) < 110}


GATES = {'op amp model': gate_model, '3.2 V supply': gate_supply, 'input range': gate_range, 'bandwidth': gate_bandwidth, 'load on the signal': gate_load, 'crosstalk': gate_crosstalk,
         'overvoltage': gate_overvoltage, 'converter settling': gate_settling, 'amplifier loop': gate_loop, 'current and fuse': gate_current,
         'converter and input filter': gate_converter, 'inrush': gate_inrush, 'heat': gate_heat}


def tidy(x):
    if isinstance(x, dict):
        return {k: tidy(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [tidy(v) for v in x]
    return float(f'{float(x):.4g}') if isinstance(x, float) or type(x).__module__ == 'numpy' and not isinstance(x, (bool,)) and not type(x).__name__.startswith('bool') else bool(x) if type(x).__name__ == 'bool_' else x


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if a.check:
        recorded = json.loads(RESULTS.read_text())
        ok = recorded['circuit'] == circuit_digest() and all(g['pass'] for g in recorded['gates'].values()) and set(recorded['gates']) == set(GATES)
        print('PASS the recorded simulation belongs to this circuit and every gate passed' if ok else 'FAIL the circuit or run.py changed after the recorded simulation, or a gate failed; run run.py')
        return 0 if ok else 1
    with ThreadPoolExecutor(4) as pool:
        results = dict(zip(GATES, pool.map(lambda g: tidy(g()), GATES.values())))
    for name, r in results.items():
        print('PASS' if r['pass'] else 'FAIL', name, json.dumps({k: v for k, v in r.items() if k not in ('pass', 'sources')}))
    RESULTS.write_text(json.dumps({'circuit': circuit_digest(), 'tool': 'ngspice 42 and calculation, models from data sheets', 'gates': results}, indent=2) + '\n')
    return 0 if all(r['pass'] for r in results.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
