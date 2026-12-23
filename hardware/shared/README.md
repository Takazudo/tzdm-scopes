# Shared hardware

| Path | Purpose |
| --- | --- |
| `gen/spec.py` | Parts, sheets, nets and processor pins: the only circuit source |
| `gen/generate.py` | Writes the schematics, the project file and `firmware-pins.json` (`--check` compares) |
| `gen/library.py`, `gen/own_library.py` | Symbols, footprints and package models (`--check` compares with the receipt; `--sources DIR` rebuilds, see its first lines) |
| `gen/verify.py` | ERC and circuit rules (`--mutate` proves that faults are rejected) |
| `gen/board_tools.py`, `gen/exports.py`, `gen/model_geometry.py` | Tools for the board, the review exports and the 3D model |
| `panel/` | Copy of the panel generator of [tzdm-central](https://github.com/Takazudo/tzdm-central/tree/main/panels) (`panel/sync.py --check` compares). Do not edit it here |
| `firmware-pins.json` | Pins, signal scale, knob order and screens for the firmware. Generated: do not edit it |
| `sim/run.py` | Simulated and calculated gates of the whole circuit; writes `sim/results.json` (`--check` runs offline) |
| `sim/plots.py` | The simulated curve of the architecture page |

Run with KiCad 10.0.9, `/usr/bin/python3` (for `pcbnew`), numpy 2.5.3, trimesh 5.2.6, contourpy 1.4.0, shapely 2.2.0, fonttools 4.69.1 and scipy 1.18.1. The simulation needs ngspice 42.

## Frame and sides

Front view, millimetres, X right, Y down, origin at the top left corner of the panel. Board files are shifted by
`board_tools.ORIGIN` (100, 100). Jacks, pots and screens are on the front, every other part is on the rear.

## Holds

The contact side and the pin order of the screen tail are read from its drawing. Compare a bought screen with J11 to J14 before a board is ordered.

The jack pad drills are held until jacks are measured on the
[tzdm-ao fit coupon](https://github.com/Takazudo/tzdm-ao/tree/ba6106f16a77505a587bb8daa672a2745f8407d5/hardware/coupons/wqp518ma-fit).
Do not change them here.
