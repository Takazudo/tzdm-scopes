"""The circuit: the only maintained electrical source.

Four equal oscilloscopes share one processor. Every pin of every part is listed; None is a deliberate no-connect. Orderable
identities live here once; the evidence for them is in the component owner bundles. PINS is the pin plan of the processor:
generate.py writes it to hardware/shared/firmware-pins.json, the only pin source of the firmware.
"""
from __future__ import annotations

from core import Part, Sheet

LIB = 'tzdm-scopes'
BOARD = 'tzdm-scopes-3u'
FOLDER = {BOARD: f'hardware/{BOARD}'}
GND, P12, P5V, P3V, P3A = 'GND', '+12V', '+5V', '+3V2', '+3V2A'
ROWS = (1, 2, 3, 4)

R0402, C0402, R0603, C0603 = 'R_0402_1005Metric', 'C_0402_1005Metric', 'R_0603_1608Metric', 'C_0603_1608Metric'
C0805, R1206, C1206 = 'C_0805_2012Metric', 'R_1206_3216Metric', 'C_1206_3216Metric'
JACK_FP, POT_FP, POWER_FP = 'Jack_3.5mm_HOAUC_PJ301CM', 'Potentiometer_Alpha_RV09AF-40', 'IDC-Header_2x05_XUNPU_Vertical'
FPC_FP, USB_FP, SWD_FP = 'FPC-05FB-8PH20', 'USB_C_Receptacle_HRO_TYPE-C-31-M-12', 'PinHeader_1x03_P2.54mm_Vertical'
CHIP_FP, BUTTON_FP = 'QFN-80-1EP_10x10mm_P0.4mm_EP3.4x3.4mm', 'SW_Push_1P1T_XKB_TS-1187A'

# Parts that stand on the front of the board. Everything else stands on the rear.
FRONT_FP = {JACK_FP, POT_FP}
THROUGH_FP = FRONT_FP | {POWER_FP, SWD_FP}


def _r(value, mpn, lcsc, fp=R0603):
    return ('R', value, fp, mpn, 'YAGEO', lcsc)


# kind: (symbol, value, footprint, MPN, manufacturer, LCSC code; empty = none adopted). A kind without an MPN is only pads.
LINES = {
    'jack': ('PJ301CM', 'PJ301CM', JACK_FP, 'HYCW-PJ301CM-146B', 'HOAUC', 'C56407603'),
    'pot10k': ('RV09AF', '10k linear', POT_FP, 'RV09AF-40-25K-B10K', 'Alpha', ''),
    'power': ('Conn_02x05_Odd_Even', 'IDC2.54-01-05PZS', POWER_FP, 'IDC2.54-01-05PZS', 'XUNPU', 'C7501626'),
    'screen': ('FPC-05FB-8PH20', 'FPC-05FB-8PH20', FPC_FP, 'FPC-05FB-8PH20', 'XUNPU', 'C2856828'),
    'usb': ('TYPE-C-31-M-12', 'TYPE-C-31-M-12', USB_FP, 'TYPE-C-31-M-12', 'Korean Hroparts Elec', 'C165948'),
    'button': ('TS-1187A', 'TS-1187A', BUTTON_FP, 'TS-1187A-B-A-B', 'XKB Connection', 'C318884'),
    'swd': ('SWD', 'debug pads', SWD_FP, '', '', ''),
    'mcu': ('RP2354B', 'RP2354B', CHIP_FP, 'RP2354B', 'Raspberry Pi', 'C39843328'),
    'opamp': ('TLV9064IDR', 'TLV9064IDR', 'SOIC-14_3.9x8.7mm_P1.27mm', 'TLV9064IDR', 'Texas Instruments', 'C388176'),
    'mux': ('74HC4051PW', '74HC4051PW', 'TSSOP-16_4.4x5mm_P0.65mm', '74HC4051PW,118', 'Nexperia', 'C5645'),
    'buck': ('TPS562208DDCR', 'TPS562208', 'SOT-23-6', 'TPS562208DDCR', 'Texas Instruments', 'C91301'),
    'ldo': ('AP7365-WG-7', 'AP7365-ADJ', 'SOT-23-5', 'AP7365-WG-7', 'Diodes Incorporated', 'C264087'),
    'esd': ('USBLC6-2SC6', 'USBLC6-2SC6', 'SOT-23-6', 'USBLC6-2SC6', 'STMicroelectronics', 'C7519'),
    'pfet': ('PMOS', 'AO3401A', 'SOT-23', 'AO3401A', 'Alpha & Omega Semiconductor', 'C15127'),
    'nfet': ('NMOS', 'BSS138', 'SOT-23', 'BSS138-7-F', 'Diodes Incorporated', 'C40912'),
    'schottky': ('D_Schottky', 'SS14', 'D_SMA', 'SS14-E3/61T', 'Vishay', 'C47460'),
    'fuse': ('Polyfuse', '160mA 30V PTC', R1206, '1206L016WR', 'Littelfuse', 'C151161'),
    'crystal': ('Crystal_GND24', '12MHz 10pF', 'Crystal_SMD_Abracon_ABM8G-4Pin_3.2x2.5mm', 'ABM8-272-T3', 'Abracon', 'C20625731'),
    '3.3uH': ('L', '3.3u 2.4A', 'L_Abracon_AOTA-B201610', 'AOTA-B201610S3R3-101-T', 'Abracon', 'C42411119'),
    '4.7uH': ('L', '4.7u 2.9A', 'L_Changjiang_FNR4030S', 'FNR4030S4R7MT', 'Changjiang Microelectronics Tech', 'C167874'),
    '10uH': ('L', '10u 1.95A', 'L_Changjiang_FNR4030S', 'FNR4030S100MT', 'Changjiang Microelectronics Tech', 'C167879'),
    '10R': _r('10 1%', 'RC0603FR-0710RL', 'C109318'), '27R': _r('27 1%', 'RC0402FR-0727RL', 'C138021', R0402),
    '33R': _r('33 1%', 'RC0402FR-0733RL', 'C138002', R0402), '100R': _r('100 1%', 'RC0603FR-07100RL', 'C105588'),
    '1k': _r('1k 1%', 'RC0402FR-071KL', 'C106235', R0402), '1k-0.1': _r('1k 0.1%', 'RT0603BRD071KL', 'C110776'),
    '2.2k': _r('2.2k 1%', 'RC0603FR-072K2L', 'C114662'), '3.01k': _r('3.01k 0.1%', 'RT0603BRD073K01L', 'C705772'),
    '5.1k': _r('5.1k 1%', 'RC0603FR-075K1L', 'C105580'), '10k': _r('10k 1%', 'RC0603FR-0710KL', 'C98220'),
    '10k-0.1': _r('10k 0.1%', 'RT0603BRD0710KL', 'C95204'), '12.4k': _r('12.4k 0.1%', 'RT0603BRD0712K4L', 'C861102'),
    '22k': _r('22k 1%', 'RC0603FR-0722KL', 'C114065'), '48.7k': _r('48.7k 1%', 'RC0603FR-0748K7L', 'C165749'), '68R': _r('68 1%', 'RC0603FR-0768RL', 'C126362'),
    '100k': _r('100k 1%', 'RC0603FR-07100KL', 'C14675'), '120k': _r('120k 0.1%', 'RT0603BRD07120KL', 'C705720'),
    '1M': _r('1M 0.1%', 'RT0603BRD071ML', 'C326730'),
    '4.7p': ('C', '4.7p 50V C0G', C0603, 'CC0603CRNPO9BN4R7', 'YAGEO', 'C282071'),
    '15p': ('C', '15p 50V C0G', C0402, 'CC0402JRNPO9BN150', 'YAGEO', 'C106997'),
    '10n': ('C', '10n 50V X7R', C0603, 'CC0603KRX7R9BB103', 'YAGEO', 'C100042'),
    '100n': ('C', '100n 16V X7R', C0402, 'CC0402KRX7R7BB104', 'YAGEO', 'C60474'),
    '100n-50V': ('C', '100n 50V X7R', C0603, 'CC0603KRX7R9BB104', 'YAGEO', 'C14663'),
    '1u': ('C', '1u 50V X5R', C0603, 'CL10A105KB8NNNC', 'Samsung Electro-Mechanics', 'C15849'),
    '4.7u': ('C', '4.7u 10V X5R', C0402, 'CL05A475MP5NRNC', 'Samsung Electro-Mechanics', 'C23733'),
    '10u': ('C', '10u 50V X5R', C1206, 'CL31A106KBHNNNE', 'Samsung Electro-Mechanics', 'C13585'),
    '22u': ('C', '22u 25V X5R', C0805, 'CL21A226MAQNNNE', 'Samsung Electro-Mechanics', 'C45783'),
}

# Panel: reference: (name, net of the tip). IN and OUT of a row are one net. The switch contact of IN is on GND, so an unplugged
# input reads 0 V; the one of OUT stays open, because it would short the signal of IN to GND.
JACKS = {f'J{2 * n - 1 + k}': (f'{side} {n}', f'CH{n}') for n in ROWS for k, side in enumerate(('IN', 'OUT'))}
# reference: (name, wiper). All pots go from GND (counter-clockwise) to the filtered supply (clockwise).
POTS = {f'RV{2 * n - 1 + k}': (f'{knob} {n}', f'{knob}{n}_W') for n in ROWS for k, knob in enumerate('VT')}

# GPIO of the processor: (net at its pin, role in firmware-pins.json, plain function).
PINS = {
    **{7 + n: (f'SDA{n}_G', f'screen_sda_{n}', f'serial data of screen {n}') for n in ROWS},
    12: ('SCL_G', 'screen_scl', 'serial clock of all screens'),
    13: ('CS_G', 'screen_cs', 'chip select of all screens, active low'),
    14: ('RS_G', 'screen_rs', 'all screens: low = command, high = data'),
    15: ('RST_G', 'screen_reset', 'reset of all screens, active low'),
    16: ('BL_G', 'backlight', 'high = light on; PWM above 20 kHz'),
    **{37 + n: (f'MUX{n}', f'mux_select_{n}', f'knob multiplexer, select bit {n}') for n in range(3)},
    **{39 + n: (f'SIG{n}', f'signal_{n}', f'input of scope {n}') for n in ROWS},
    44: ('KNOB', 'knob', 'output of the knob multiplexer'),
}

# RP2354B, QFN-80: data sheet figure 3.
_SIDES = (*range(4, 8), 'IOVDD', *range(8, 12), 'DVDD', *range(12, 16), 'IOVDD', *range(16, 24), 'IOVDD', *range(24, 28), 'IOVDD', 'XIN', 'XOUT', 'DVDD',
          'SWCLK', 'SWDIO', 'RUN', *range(28, 33), 'IOVDD', *range(33, 41), 'IOVDD', 'DVDD', *range(41, 48), 'ADC_AVDD', 'IOVDD',
          'VREG_AVDD', 'VREG_PGND', 'VREG_LX', 'VREG_VIN', 'VREG_FB', 'USB_DM', 'USB_DP', 'USB_OTP_VDD', 'QSPI_IOVDD',
          'QSPI_SD3', 'QSPI_SCLK', 'QSPI_SD0', 'QSPI_SD2', 'QSPI_SD1', 'QSPI_SS', 'IOVDD', *range(4))        # pins 1 to 80
MCU_PINS = {str(pin): f'GPIO{name}' if isinstance(name, int) else name for pin, name in enumerate(_SIDES, 1)} | {'81': 'GND'}
GPIO_PIN = {int(name[4:]): int(pin) for pin, name in MCU_PINS.items() if name.startswith('GPIO')}

# TLV9064 SOIC-14 sections: (output, inverting, non-inverting); section 5 is the supply pair 4 and 11.
QUAD = {1: ('1', '2', '3'), 2: ('7', '6', '5'), 3: ('8', '9', '10'), 4: ('14', '13', '12')}
MUX_Y = ('13', '14', '15', '12', '1', '5', '2', '4')      # 74HC4051 inputs Y0 to Y7


class _Builder:
    """Collects the parts of one sheet on a grid and numbers resistors, capacitors, diodes and coils from a base."""

    def __init__(self, base: int):
        self.base, self.count, self.parts, self.spot = base, {}, [], 0

    def _place(self, wide=1):
        column, row = self.spot % 10, self.spot // 10
        self.spot += wide
        return round(38.1 + 55.88 * column, 4), round(43.18 + 50.8 * row, 4)

    def add(self, kind, pins, role, ref=None, unit=1, spot=None):
        symbol, value, fp, mpn, maker, lcsc = LINES[kind]
        if ref is None:
            prefix = {'R': 'R', 'C': 'C', 'L': 'L', 'Polyfuse': 'F'}.get(symbol, 'D')
            self.count[prefix] = self.count.get(prefix, 0) + 1
            ref = f'{prefix}{self.base + self.count[prefix]}'
        if not isinstance(pins, dict):
            pins = {str(n): net for n, net in enumerate(pins, 1)}
        fields = {'MPN': mpn, 'Manufacturer': maker, 'LCSC': lcsc, 'Role': role}
        self.parts.append(Part(symbol, ref, *(spot or self._place()), pins, value, f'{LIB}:{fp}', fields, unit, bought=bool(mpn)))
        return ref

    def flags(self, *nets):
        for net in nets:
            self.parts.append(Part('PWR_FLAG', f'#FLG{self.base + len(self.parts)}', *self._place(), {'1': net}, 'PWR_FLAG', flag=True))

    def sheet(self, name, title):
        return Sheet(name, title, tuple(self.parts))


def _power() -> Sheet:
    b = _Builder(0)
    b.add('power', (None,) * 2 + (GND,) * 6 + ('POS_RAW',) * 2, 'Eurorack 10-pin: 1-2 -12 V (red stripe, not used), 3-8 GND, 9-10 +12 V', 'P1')
    b.add('schottky', ('POS_D', 'POS_RAW'), '+12 V reverse polarity')
    b.add('fuse', ('POS_D', P12), '+12 V resettable fuse')
    b.add('10u', (P12, GND), 'input filter, bus side')
    b.add('10uH', (P12, 'BUCK_IN'), 'input filter: keeps the ripple of the converter out of the bus')
    b.add('10u', ('BUCK_IN', GND), 'input filter, converter side')
    b.add('100n-50V', ('BUCK_IN', GND), 'converter input, at its pins')
    b.add('100k', ('BUCK_IN', 'BUCK_EN'), 'converter starts at 9 V or below')
    b.add('22k', ('BUCK_EN', GND), 'converter starts at 9 V or below')
    b.add('buck', {'1': GND, '2': 'BUCK_SW', '3': 'BUCK_IN', '4': 'BUCK_FB', '5': 'BUCK_EN', '6': 'BUCK_BST'}, '12 V to 4.5 V, forced PWM', 'U4')
    b.add('100n-50V', ('BUCK_BST', 'BUCK_SW'), 'converter bootstrap')
    b.add('4.7uH', ('BUCK_SW', 'BUCK_OUT'), 'converter coil')
    b.add('22u', ('BUCK_OUT', GND), 'converter output')
    b.add('22u', ('BUCK_OUT', GND), 'converter output')
    b.add('22u', ('BUCK_OUT', GND), 'converter output')
    b.add('48.7k', ('BUCK_OUT', 'BUCK_FB'), 'converter output voltage')
    b.add('10k', ('BUCK_FB', GND), 'converter output voltage')
    b.add('schottky', (P5V, 'BUCK_OUT'), 'USB cannot feed the converter')
    b.add('schottky', (P5V, 'VBUS'), 'the rack cannot feed USB')
    b.add('10u', (P5V, GND), 'bulk after the diodes: 4.2 V from the rack, up to 5 V from USB')
    b.add('ldo', {'1': P5V, '2': GND, '3': P5V, '4': 'LDO_ADJ', '5': P3V}, 'to 3.2 V: the screens allow 3.3 V at most', 'U5')
    b.add('3.01k', (P3V, 'LDO_ADJ'), '3.2 V setting')
    b.add('1k-0.1', ('LDO_ADJ', GND), '3.2 V setting')
    b.add('10u', (P3V, GND), '3.2 V bulk')
    b.add('10R', (P3V, P3A), 'filter of the analog supply')
    b.add('22u', (P3A, GND), 'filter of the analog supply')
    b.add('22u', (P3A, GND), 'filter of the analog supply')
    b.flags(GND, 'POS_RAW', 'BUCK_IN', P5V, P3A)
    return b.sheet('power', 'Power entry, converter to 4.5 V, diode OR with USB, 3.2 V')


def _usb() -> Sheet:
    b = _Builder(100)
    pins = {**dict.fromkeys(('A1', 'A12', 'B1', 'B12', 'SH'), GND), **dict.fromkeys(('A4', 'A9', 'B4', 'B9'), 'VBUS'),
            'A5': 'CC1', 'B5': 'CC2', 'A6': 'USB_P', 'B6': 'USB_P', 'A7': 'USB_N', 'B7': 'USB_N', 'A8': None, 'B8': None}
    b.add('usb', pins, 'USB: power on the bench and firmware', 'J10')
    b.add('5.1k', ('CC1', GND), 'USB-C sink')
    b.add('5.1k', ('CC2', GND), 'USB-C sink')
    b.add('5.1k', ('VBUS', GND), 'keeps VBUS at 0 V without a cable, against the leakage of D3')
    b.add('esd', {'1': 'USB_P', '6': 'USB_P', '3': 'USB_N', '4': 'USB_N', '2': GND, '5': 'VBUS'}, 'USB ESD protection', 'U6')
    b.add('100n-50V', ('VBUS', GND), 'USB ESD protection')
    b.add('27R', ('USB_P', 'DP'), 'USB series resistor')
    b.add('27R', ('USB_N', 'DM'), 'USB series resistor')
    b.flags('VBUS')
    return b.sheet('usb', 'USB-C')


def _inputs() -> Sheet:
    """out = 0.5 supply - 0.12 x: the bias of 0.4464 supply is multiplied by 1.12 on its way to the output."""
    b = _Builder(200)
    for n in ROWS:
        for ref, (name, net) in JACKS.items():
            if name.endswith(str(n)):
                b.add('jack', {'T': net, 'S': GND, 'TN': GND if name.startswith('IN') else None}, name, ref)
        b.add('1M', (f'CH{n}', f'SUM{n}'), f'tap of row {n}, stands at the jack')
        b.add('120k', (f'SUM{n}', f'AMP{n}'), f'gain of row {n}')
        b.add('4.7p', (f'SUM{n}', f'AMP{n}'), f'bandwidth of row {n}')
        b.add('opamp', dict(zip(QUAD[n], (f'AMP{n}', f'SUM{n}', 'BIAS'))), f'input amplifier of row {n}', 'U2', n)
        b.add('100R', (f'AMP{n}', f'SIG{n}'), f'converter input {n}')
        b.add('10n', (f'SIG{n}', GND), f'converter input {n}')
    b.add('opamp', {'4': P3A, '11': GND}, 'supply pins', 'U2', 5)
    b.add('100n', (P3A, GND), 'U2 decoupling')
    b.add('12.4k', (P3A, 'BIAS'), 'bias of the input amplifiers')
    b.add('10k-0.1', ('BIAS', GND), 'bias of the input amplifiers')
    b.add('1u', ('BIAS', GND), 'bias filter')
    return b.sheet('inputs', 'IN and OUT jacks, high-impedance tap and input amplifiers')


def _knobs() -> Sheet:
    b = _Builder(300)
    for ref, (name, wiper) in POTS.items():
        b.add('pot10k', {'1': GND, '2': wiper, '3': P3A, '4': GND, '5': GND}, name, ref)
    b.add('mux', {**dict(zip(MUX_Y, (w for _, w in POTS.values()))), '3': 'KNOB_Z', '6': GND, '7': GND, '8': GND, '11': 'MUX0', '10': 'MUX1', '9': 'MUX2', '16': P3A},
          'knob multiplexer: address = knob from top to bottom', 'U3')
    b.add('100n', (P3A, GND), 'U3 decoupling')
    b.add('100R', ('KNOB_Z', 'KNOB'), 'converter input of the knobs')
    b.add('10n', ('KNOB', GND), 'converter input of the knobs')
    return b.sheet('knobs', 'Knobs and their multiplexer')


def _processor() -> Sheet:
    b = _Builder(400)
    supply = {'IOVDD': P3V, 'USB_OTP_VDD': P3V, 'QSPI_IOVDD': P3V, 'VREG_VIN': P3V, 'ADC_AVDD': P3A, 'VREG_AVDD': 'VREG_A', 'DVDD': '+1V1',
              'VREG_FB': '+1V1', 'VREG_LX': 'VREG_LX', 'VREG_PGND': GND, 'GND': GND, 'USB_DM': 'DM', 'USB_DP': 'DP', 'QSPI_SS': 'BOOT',
              **{name: name for name in ('XIN', 'XOUT', 'SWCLK', 'SWDIO', 'RUN')}, **{f'GPIO{gpio}': net for gpio, (net, *_) in PINS.items()}}
    pins = {pin: supply.get(name) for pin, name in MCU_PINS.items()}       # the rest of QSPI goes to the flash inside, spare GPIOs stay open
    b.add('mcu', pins, 'processor with 2 MB flash', 'U1', spot=(269.24, 330.2))
    for pin, name in MCU_PINS.items():
        if name in ('IOVDD', 'USB_OTP_VDD', 'QSPI_IOVDD', 'DVDD', 'ADC_AVDD'):
            b.add('100n', (supply[name], GND), f'U1 pin {pin} {name}')
    b.add('4.7u', (P3V, GND), 'core converter input, at pins 62 and 64')
    b.add('3.3uH', ('+1V1', 'VREG_LX'), 'core converter coil; the dot follows the layout of Raspberry Pi')
    b.add('4.7u', ('+1V1', GND), 'core converter output')
    b.add('4.7u', ('+1V1', GND), 'core supply, far side')
    b.add('33R', (P3V, 'VREG_A'), 'filter of VREG_AVDD')
    b.add('4.7u', ('VREG_A', GND), 'filter of VREG_AVDD')
    b.add('crystal', ('XIN', GND, 'XTAL', GND), '12 MHz clock', 'Y1')
    b.add('1k', ('XOUT', 'XTAL'), 'crystal drive')
    b.add('15p', ('XIN', GND), 'crystal load')
    b.add('15p', ('XTAL', GND), 'crystal load')
    b.add('1k', ('BOOT', 'BOOT_SW'), 'BOOT button')
    b.add('button', ('BOOT_SW', GND), 'BOOT: hold it while the module starts to load firmware over USB', 'SW1')
    b.add('10k', (P3V, 'RUN'), 'RUN pull-up')
    b.add('1k', ('RUN', 'RUN_SW'), 'RUN button')
    b.add('button', ('RUN_SW', GND), 'RUN: restarts the processor', 'SW2')
    b.add('swd', ('SWCLK', GND, 'SWDIO'), 'debug pads: SWCLK, GND, SWDIO', 'P2')
    b.flags('+1V1', 'VREG_A')
    return b.sheet('processor', 'RP2354B, its supplies, clock, buttons and debug pads')


def _screens() -> Sheet:
    b = _Builder(500)
    for name in ('CS', 'RS', 'RST'):
        b.add('33R', (f'{name}_G', name), f'{name} at the processor')
    for n in ROWS:
        b.add('33R', (f'SDA{n}_G', f'SDA{n}'), f'data of screen {n}, at the processor')
        b.add('33R', ('SCL_G', f'SCL{n}'), f'clock of screen {n}, at the processor')
        b.add('68R', ('LEDS', f'LED{n}'), f'backlight current of screen {n}')
        b.add('screen', {'1': f'LED{n}', '2': GND, '3': 'RST', '4': 'RS', '5': f'SDA{n}', '6': f'SCL{n}', '7': P3V, '8': 'CS', 'M': GND},
              f'screen {n}: 1 LEDA, 2 GND, 3 RESET, 4 RS, 5 SDA, 6 SCL, 7 VDD, 8 CS', f'J{10 + n}')
        b.add('100n', (P3V, GND), f'screen {n} supply')
        b.add('1u', (P3V, GND), f'screen {n} supply')
    b.add('pfet', {'1': 'BL_P', '2': P5V, '3': 'LEDS'}, 'backlight switch', 'Q1')
    b.add('2.2k', (P5V, 'BL_P'), 'backlight off by default')
    b.add('nfet', {'1': 'BL_N', '2': GND, '3': 'BL_P'}, 'backlight switch driver', 'Q2')
    b.add('1k', ('BL_G', 'BL_N'), 'backlight switch driver')
    b.add('100k', ('BL_N', GND), 'backlight off while the processor starts')
    return b.sheet('screens', 'Screen connectors and backlight')


BOARDS = {BOARD: ('tzdm-scopes-3u: four oscilloscopes', (_power(), _usb(), _inputs(), _knobs(), _processor(), _screens()))}


def firmware_pins() -> dict:
    """The contract with the firmware, written to hardware/shared/firmware-pins.json."""
    knobs = [name for name, _ in POTS.values()]
    return {
        'schema_version': 1,
        'generated_by': 'hardware/shared/gen/generate.py from spec.py; do not edit',
        'processor': LINES['mcu'][3],
        'pins': {role: {'gpio': gpio, 'pin': GPIO_PIN[gpio], 'net': net, 'function': text, **({'adc': gpio - 40} if gpio >= 40 else {})}
                 for gpio, (net, role, text) in sorted(PINS.items())},
        'signal': {'supply_v': 3.16, 'gain': -0.12, 'zero': 0.5,
                   'formula': 'jack volts = (zero - code / 4096) * supply_v / -gain; the zero does not depend on the supply'},
        'knobs': {'order': knobs, 'address': 'mux_select_2..0 = place in this list, from 0', 'clockwise': 'highest code', 'settle_us': 500},
        'screens': {'count': 4, 'controller': 'ST7789P3', 'pixels': [172, 320], 'max_clock_mhz': 62.5, 'plan_clock_mhz': 37.5, 'shared': ['SCL', 'CS', 'RS', 'RESET'],
                    'row': 'screen n, signal n and knobs V n and T n are row n from the top'},
    }


def parts(board: str) -> list[tuple[str, Part]]:
    """(sheet name, part) of every real part; a multi-unit part appears once per unit."""
    return [(s.name, p) for s in BOARDS[board][1] for p in s.parts if not p.flag]


def global_nets(board: str) -> set[str]:
    """Nets that more than one sheet uses."""
    where: dict[str, set[str]] = {}
    for sheet, p in parts(board):
        for net in p.pins.values():
            where.setdefault(net, set()).add(sheet)
    return {net for net, sheets in where.items() if net and len(sheets) > 1}


def placed(board: str = BOARD) -> dict[str, dict]:
    """{reference: {kind fields}} of every real part, for boards, parts lists and checks."""
    out: dict[str, dict] = {}
    for _, p in parts(board):
        out.setdefault(p.ref, dict(value=p.value, footprint=p.footprint.split(':')[1], **p.attributes))
    return out


def nets(board: str = BOARD) -> dict[tuple[str, str], str | None]:
    """(reference, pin) to KiCad net name; None is unconnected."""
    shared = global_nets(board)
    return {(p.ref, pin): net if net is None or net in shared else f'/{sheet}/{net}' for sheet, p in parts(board) for pin, net in p.pins.items()}


def plain(net: str) -> str:
    """Net name without its sheet path. The specification never uses one name for two nets."""
    return net.rsplit('/', 1)[-1]
