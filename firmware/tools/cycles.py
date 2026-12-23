#!/usr/bin/env python3
"""Estimates the processor time of the target code, instruction by instruction, without a board.

    python3 firmware/tools/cycles.py <build>/tzdm-scopes.elf [--check]

Runs the real machine code in Unicorn (Cortex-M33) and adds up a cost for each instruction. The costs are on the slow
side of Arm's Cortex-M33 figures. Waiting for the bus, for the flash cache and interrupts are not in the model, so
this is an estimate and no measurement. --check fails when a limit is passed. Needs: pip install unicorn capstone.
"""
import math
import random
import struct
import sys
from collections import defaultdict

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, CS_MODE_V8, Cs
from unicorn import UC_ARCH_ARM, UC_HOOK_BLOCK, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP,
                               UC_CPU_ARM_CORTEX_M33)

MHZ = 150
STOP, STACK, DATA = 0x30000000, 0x31000000, 0x32000000
T_MS = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]


def symbols_and_segments(path):
    raw = open(path, 'rb').read()
    phoff, shoff = struct.unpack_from('<II', raw, 28)
    phnum, shentsize, shnum = struct.unpack_from('<H', raw, 44)[0], *struct.unpack_from('<HH', raw, 46)
    segments = []
    for i in range(phnum):
        kind, off, vaddr, _, filesz, memsz = struct.unpack_from('<6I', raw, phoff + 32 * i)
        if kind == 1 and filesz:
            segments.append((vaddr, raw[off:off + filesz]))
    sections = [struct.unpack_from('<10I', raw, shoff + shentsize * i) for i in range(shnum)]
    symbols = {}
    for s in sections:
        if s[1] != 2:
            continue
        names = sections[s[6]][4]
        for at in range(s[4], s[4] + s[5], 16):
            name, value, _, info = struct.unpack_from('<IIIB', raw, at)
            end = raw.index(b'\0', names + name)
            if info & 15 in (1, 2):
                symbols[raw[names + name:end].decode()] = value
    return symbols, segments


def cost(op):
    name = op.mnemonic.split('.')[0]
    regs = op.op_str.count(',') + op.op_str.count('-') * 3
    if name.startswith(('ldm', 'stm', 'push', 'pop', 'vpush', 'vpop', 'vldm', 'vstm')):
        return 2 + regs + (3 if 'pc' in op.op_str else 0)
    if name.startswith(('ldrd', 'strd')):
        return 3
    if name.startswith(('ldr', 'vldr')):
        return 2 + (3 if op.op_str.startswith('pc') else 0)
    if name.startswith(('udiv', 'sdiv')):
        return 11
    if name.startswith(('vdiv', 'vsqrt')):
        return 14
    if name.startswith(('umull', 'smull', 'umlal', 'smlal', 'mla', 'mls', 'str', 'vstr')):
        return 2
    if name.startswith('v'):
        return 2
    return 1


class Machine:
    def __init__(self, path):
        self.symbols, segments = symbols_and_segments(path)
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M33)
        for base, size in ((0x10000000, 0x200000), (0x20000000, 0x82000), (STOP, 0x1000), (STACK, 0x10000), (DATA, 0x100000)):
            uc.mem_map(base, size)
        for vaddr, data in segments:
            uc.mem_write(vaddr, data)
        # code and constants that the start-up copies from flash to RAM are written there by their run address
        self.copy_ram(path)
        self.reader = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS | CS_MODE_V8)
        self.blocks, self.cycles, self.last = {}, 0, None
        uc.hook_add(UC_HOOK_BLOCK, self.block)

    def copy_ram(self, path):
        raw = open(path, 'rb').read()
        shoff, shentsize, shnum = struct.unpack_from('<I', raw, 32)[0], *struct.unpack_from('<HH', raw, 46)
        for i in range(shnum):
            s = struct.unpack_from('<10I', raw, shoff + shentsize * i)
            if s[1] == 1 and s[2] & 2 and 0x20000000 <= s[3] < 0x20082000:
                self.uc.mem_write(s[3], raw[s[4]:s[4] + s[5]])

    def block(self, uc, address, size, _):
        if address not in self.blocks:
            code = bytes(uc.mem_read(address, size))
            ops = list(self.reader.disasm(code, address))
            if sum(o.size for o in ops) != size:
                raise SystemExit(f'cannot read the instructions at 0x{address:x}')
            self.blocks[address] = (sum(map(cost, ops)), address + size)
        spent, after = self.blocks[address]
        # a jump that is taken refills the pipeline
        self.cycles += spent + (2 if address != self.last else 0)
        self.last = after

    def call(self, name, *args):
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.uc.reg_write(reg, value)
        sp = STACK + 0xF000 - 4 * max(0, len(args) - 4)
        for i, value in enumerate(args[4:]):
            self.uc.mem_write(sp + 4 * i, struct.pack('<I', value))
        self.uc.reg_write(UC_ARM_REG_SP, sp)
        self.uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        self.cycles = 0
        self.uc.emu_start(self.symbols[name] | 1, STOP)
        return self.uc.reg_read(UC_ARM_REG_R0), self.cycles / MHZ


def main():
    m = Machine(sys.argv[1])
    engine, frame = m.symbols['engine'], m.symbols['frames']
    codes, picture, out = DATA, DATA + 0x20000, DATA + 0x30000
    random.seed(1)
    block_us = 1034.0
    rows, worst_all, load_all = [], 0, 0
    draw_worst = 0
    for t_step, t_ms in enumerate(T_MS):
        m.call('scope_engine_init', engine, 0)
        for row in range(4):
            m.call('scope_push_knob', engine, 2 * row + 1, (2 * t_step + 1) * 4096 // 26)
            m.call('scope_push_knob', engine, 2 * row, 3500)
        spent, blocks, worst, bursts = 0.0, 0, 0.0, 0
        n = 0
        for step in range(60):
            samples = []
            for i in range(129):
                x = (n + i) / 125000
                samples += [int(2048 + 700 * math.sin(6.2832 * hz * x) + random.uniform(-2, 2)) for hz in (3000, 700, 170, 9000)]
            n += 129
            m.uc.mem_write(codes, struct.pack('<516H', *samples))
            total = m.call('scope_push', engine, codes, 129)[1]
            total += m.call('scope_push_knob', engine, 1, (2 * t_step + 1) * 4096 // 26)[1]
            row, us = m.call('scope_burst_request', engine)
            total += us
            if row < 4:
                bursts += 1
                m.uc.mem_write(codes, struct.pack('<1400H', *(int(2048 + 700 * math.sin(i / 25)) for i in range(1400))))
                total += m.call('scope_push_burst', engine, row, codes, 1400)[1]
                total += m.call('scope_push_gap', engine, 370)[1]
                n += 370
            for r in range(4):
                if step % 23 == 22:        # the screens fetch a picture every 24 ms
                    m.call('scope_take_picture', engine, r, picture + 0x1000 * r)
            spent, blocks, worst = spent + total, blocks + 1, max(worst, total)
        rows.append((t_ms, spent / blocks, worst, bursts))
        worst_all, load_all = max(worst_all, worst), max(load_all, spent / (blocks * block_us + bursts * 2900))
    # the most to paint: every column from top to bottom in all rows, and the CLIP mark
    m.uc.mem_write(picture, struct.pack('<BB?xHHH', 1, 4, False, 0, 0, 32000) + struct.pack('<HH', 0, 32000) * 320)
    draw = m.call('scope_draw_background', frame)[1]
    # the calibration is a pair of floats and goes on the stack
    zero, slope = struct.unpack('<II', struct.pack('<ff', 2048, 3.16 / 0.12 / 4096))
    for row in range(4):
        draw += m.call('scope_draw_row', frame, row, picture, 0, 4, zero, slope)[1]
    m.call('scope_wire_init', m.symbols['wire'])
    same = sum(m.call('scope_wire_dots', m.symbols['wire'], frame + 2 * 172 * x, 4 * 172, out)[1] for x in range(0, 320, 4))
    # the most to convert in one piece: no two neighbours alike, more than any real picture has
    m.uc.mem_write(codes, struct.pack('<688H', *(random.randrange(65536) for _ in range(688))))
    wire = m.call('scope_wire_dots', m.symbols['wire'], codes, 4 * 172, out)[1]
    part_us = 4 * 172 * 16 / 37.5
    frame_us = 320 / 4 * part_us

    print(f'Estimate for {MHZ} MHz, not measured on a board')
    print('all T knobs at   mean per 1.03 ms block   longest   fast captures in 60 blocks')
    for t_ms, mean, worst, bursts in rows:
        print(f'{t_ms:>7} ms {mean:>18.0f} us {worst:>14.0f} us {bursts:>8}')
    core0 = (draw + same) / frame_us
    print(f'core 1 (sampling):  {load_all:.0%} busy at most, longest single piece {worst_all:.0f} us of the 7000 us that can wait')
    print(f'core 0 (pictures):  drawing at most {draw:.0f} us, bits for the wire {same:.0f} us of {frame_us:.0f} us, together {core0:.0%}')
    print(f'                    longest four columns for the wire {wire:.0f} us of {part_us:.0f} us')
    print(f'pictures per second at 37.5 MHz: {1e6 / frame_us:.1f}')
    if '--check' in sys.argv:
        bad = [text for ok, text in ((load_all < 0.6, 'core 1 load'), (worst_all < 3500, 'longest piece'), (core0 < 0.9, 'core 0 load'),
                                     (wire < part_us * 0.6, 'bits for the wire'), (draw < frame_us * 0.7, 'drawing')) if not ok]
        if bad:
            sys.exit('FAIL ' + ', '.join(bad))
        print('PASS processor time estimate')


if __name__ == '__main__':
    main()
