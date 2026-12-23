#!/usr/bin/env python3
"""Reference pictures of the real drawing code, four screens one above the other.

    pictures.py <program> [--update]    compare with tests/reference/*.png, or write them
"""
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

REFERENCE = Path(__file__).resolve().parent / 'reference'
W, H, ROWS, GAP = 320, 172, 4, 8


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


def png(raw: bytes) -> tuple[bytes, bytes]:
    """The file, and its rows of palette numbers with the palette for a comparison that ignores the compression."""
    dots = struct.unpack(f'<{W * H * ROWS}H', raw)
    colours = sorted({0, *dots})
    number = {c: i for i, c in enumerate(colours)}
    rows = bytearray()
    for row in range(ROWS):
        for y in range(H):
            at = (row * H + y) * W
            rows += b'\0' + bytes(number[c] for c in dots[at:at + W])
        if row < ROWS - 1:
            rows += (b'\0' + bytes(W)) * GAP
    palette = b''.join(bytes(((c >> 11) * 255 // 31, (c >> 5 & 63) * 255 // 63, (c & 31) * 255 // 31)) for c in colours)
    height = ROWS * H + (ROWS - 1) * GAP
    file = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W, height, 8, 3, 0, 0, 0))
            + chunk(b'PLTE', palette) + chunk(b'IDAT', zlib.compress(bytes(rows), 9)) + chunk(b'IEND', b''))
    return file, palette + bytes(rows)


def content(file: bytes) -> bytes:
    at, found = 8, {}
    while at < len(file):
        size, kind = struct.unpack('>I4s', file[at:at + 8])
        found[kind] = file[at + 8:at + 8 + size]
        at += 12 + size
    return found[b'PLTE'] + zlib.decompress(found[b'IDAT'])


def main() -> None:
    update = '--update' in sys.argv
    with tempfile.TemporaryDirectory() as folder:
        print(subprocess.run([sys.argv[1], folder], check=True, capture_output=True, text=True).stdout, end='')
        made = {p.stem: png(p.read_bytes()) for p in sorted(Path(folder).glob('*.bin'))}
    bad = []
    if update:
        REFERENCE.mkdir(exist_ok=True)
        for name, (file, _) in made.items():
            (REFERENCE / f'{name}.png').write_bytes(file)
    names = {p.stem for p in REFERENCE.glob('*.png')}
    bad += [f'{n}: only on one side' for n in names ^ set(made)]
    bad += [f'{n}: differs' for n in names & set(made) if content((REFERENCE / f'{n}.png').read_bytes()) != made[n][1]]
    if bad:
        sys.exit('FAIL reference pictures: ' + ', '.join(sorted(bad)))
    print(f'PASS {len(made)} reference pictures')


if __name__ == '__main__':
    main()
