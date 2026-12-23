# Firmware of tzdm-scopes

One RP2354B samples four inputs, reads eight knobs and draws four screens. **It has never run on a board:** no board exists yet. Everything below is tested on a computer or calculated.

![Four screens drawn by this code](tests/reference/patch.png)

## Build and test

```sh
bash firmware/tests/host.sh                 # core, reference pictures, broken copies; needs a C compiler and Python
source firmware/tools/toolchain.sh          # compiler, Pico SDK and picotool at fixed versions, about 1.1 GB
pip install unicorn==2.1.4 capstone==5.0.9
bash firmware/tests/target.sh               # firmware/build/tzdm-scopes.uf2, wire test, processor time
bash firmware/web/build.sh                  # firmware/web/dist/index.html; needs clang and lld
node firmware/web/test.mjs                  # needs playwright
```

CI runs all of this in the job `firmware` and keeps the UF2 file and the demo as an artifact for 30 days.

After a wanted change of the look, run `tests/host.sh --update` and look at `tests/reference/` yourself.

## Load

1. Connect USB-C at the rear. The module also runs from USB alone.
2. Hold BOOT, press RUN, let go of BOOT. A drive appears. Or type `boot` on the serial port.
3. Copy `tzdm-scopes.uf2` to it. The module restarts by itself. The calibration stays.

## First start of a new board

1. Open the USB serial port with any terminal. Version and commit appear.
2. `test on`: each screen shows its number, colour bars, its knobs and its input. **The coloured square must stand at the top left** and the white frame must reach all four edges. Its four corners are missing, because the glass is round there. If all is upside down, type `flip`.
3. `knobs` while turning: clockwise must count up, and row and letter must match the panel.
4. `status`: `late` and `overflows` must stay the same while the knobs are turned.

## Calibrate

1. Nothing plugged in: `zero all`
2. A known voltage of 2 to 12 V at IN 1: `gain 1 5.000`, with the voltage of your meter. The same for 2 to 4.
3. `cal` to look, `save` to keep.

Without a calibration the nominal values count: up to 45 mV and 2.4 % of error by simulation. A value that no working input can give is refused. The module never sets zero by itself.

Two copies are kept in flash with a checksum, so a power cut while saving leaves the older one.

## Serial commands

| Command | Does |
| --- | --- |
| `help`, `version`, `status` | list; version and commit; speed, load and lost samples |
| `raw`, `knobs` | what the converter reads |
| `test on`, `test off` | colour bars and readings on the screens |
| `zero 1`..`4`, `zero all` | this is 0 V |
| `gain 1 5.000` | this voltage is at the input now |
| `cal`, `save`, `reset` | show, keep, back to nominal |
| `flip` | all pictures by half a turn; keep it with `save` |
| `light 60` | brightness in percent, until power off |
| `boot` | wait for new firmware |

## How it behaves

- **Up to 500 ms** the picture starts at a rising edge. The edge is searched in the middle between the lowest and highest value of the last half second, or of four pictures if that is longer. It stands at 10 % of the width.
- **No edge** for 0.6 s plus one picture, or less than 0.1 V of signal: the picture runs on.
- **From 1 s** it rolls. Turning T shows what is already in memory at once.
- **CLIP**: the signal leaves the picture. **OVER 12 V**: it leaves the range that the input can measure.
- **Slow windows keep peaks.** Every column goes from the lowest to the highest sample. Neighbours are joined.
- **Up to 10 ms there are fewer than four samples per column**, and a smooth curve joins them. It does not invent ringing at the corners of a square wave.

## How the converter is shared

| T of the rows | Samples |
| --- | --- |
| normally | 125,000 per second and input, all four in turn |
| rows at 1 and 2 ms | also single captures of 2.8 ms at 500,000 per second, between the pictures of the other rows |
| the same, beside a triggered row of 100 ms or more | 125,000 per second only. Such a row needs long stretches without a gap, and the fast rows would stand still meanwhile |

A capture leaves a gap for the other inputs. Triggered pictures never contain one. Rolling pictures repeat the last millisecond there.

## Limits

- **Beside a row at 1 or 2 ms, a rolling row misses about one in ten** of the pulses that are shorter than 3 ms.
- **Tones above 62.5 kHz** appear as lower ones, and the input weakens them only a little. At 1 and 2 ms with fast captures the border is 250 kHz.
- **Time is 0.2 % long** in the normal rate, because reading a knob takes 2 µs of every millisecond. That is half a dot.
- **A 1 or 2 ms row gets fewer new pictures** beside other rows: about 28 per second beside 20 ms, 13 beside 50 ms, 15 beside a rolling row.
- **A line of light may run through moving pictures.** The screens give no signal of their own when they draw, so the module cannot wait for it.

## Calculated and not measured

| | Value | Basis |
| --- | --- | --- |
| Pictures per second | 42.6 at 37.5 MHz | calculated |
| Load of core 1, sampling | 38 % at most | `tools/cycles.py`, instruction by instruction |
| Load of core 0, drawing | 80 % with four completely filled screens | the same |
| Waiting samples | 2.7 ms at most, 7 ms are allowed | the same |
| RAM | 97 % of 512 KB, fixed at build time | linker |
| Flash | 4 % of 2 MB | linker |

**NOT MEASURED, needs the board:** colours, direction and place of the picture on the glass; the screens at 37.5 MHz (the data sheet of the ST7789P3 leaves its times open); the converter and the knob input that is taken into its round; noise and accuracy; real processor load; USB, saving to flash and the watchdog; brightness control without a tone in the signal.

## Files

| Path | Content |
| --- | --- |
| `core/` | history, trigger, schedule, drawing. Portable C, no chip headers |
| `core/scope_board.h` | generated by `tools/pins.py` from `hardware/shared/firmware-pins.json`. A stale copy fails the build |
| `src/` | sampling, screens, flash, USB |
| `sim/` | test signals, and a converter with the same schedule as `src/acquire.c` |
| `web/` | browser demo. `web/build.sh <panel.svg> <output.html>` takes another panel drawing |
| [`LICENSES.md`](LICENSES.md) | parts that are not ours |
