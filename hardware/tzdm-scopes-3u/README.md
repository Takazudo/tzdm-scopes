# tzdm-scopes-3u

Four small oscilloscopes for Eurorack 3U, 12HP. From top to bottom each row has its IN jack (J1, J3, J5, J7) above its OUT jack (J2, J4, J6, J8), a screen, and the small pots VOLTS (RV1, RV3, RV5, RV7) above TIME (RV2, RV4, RV6, RV8). The power header is shrouded. USB-C, BOOT and RUN are on the rear. Digital work on physical hold.

- `cad/layout.py` is the only source of the board and panel geometry, including every track and via. After a change, run `/usr/bin/python3 cad/build.py` (KiCad 10.0.9, trimesh, shapely, contourpy, fonttools, scipy), `python3 cad/width_study.py` and `node doc/viewer/build.mjs --pin` at the top of the repository, then commit every file they write. `cad/build.py --renders DIR` also writes pictures to look at.
- `cad/panel.py` holds the names on the panel and the signal path of its lines. Positions come from `layout.py`, the look from `hardware/shared/panel/`.
- `cad/holder.py` draws the printed screen holder and writes `cad/holder/screen-holder.stl` and `.step`. A module needs four. Nothing has been printed.
- The schematics and `cad/tzdm-scopes-3u.kicad_pro` come from `hardware/shared/gen/`. The firmware reads its pins from `hardware/shared/firmware-pins.json`.
- `cad/fab/` holds Gerbers, drill files, the parts list and the placement file for review only. `cad/assembly/` holds the 3D model.
- `test/check.sh` (needs KiCad) covers the rebuild, design rules, nets and copper isolation, the holder, the folded tail, the bending of the board and the place of the screens in the 3D model. `test/offline.sh` covers the mechanical fit, the placement limits and the stray capacitance. Both include failing mutations. `test/fit.py --report` and `test/screen.py --report` print every value.

## Rules for the layout

- The second inner layer is one unbroken ground plane. The first carries +3V2.
- The tail of each screen goes through its slot and folds into the connector on the rear. The connector stands on the side of the slot away from the potentiometers.
- The potentiometers are the small ones without a knob: the knurled 6 mm shaft is turned with the fingers. They stand upright, because their white line is part of the shaft: it points up in the middle position.
- The inverting inputs of U2 are the sensitive nodes. `test/fit.py` limits their length and keeps loud tracks away from them, `test/stray.py` checks what the tracks add.
- Leave 2.5 mm around BOOT and RUN for a finger or a pen.
- The parts were placed and the tracks routed by programs that are not kept. The committed coordinates are the reference; move single parts and tracks by hand and let the checks judge the result.

See the [board page](../../doc/src/content/docs/project/tzdm-scopes-3u/index.mdx) for results and holds, and [shared hardware](../shared/README.md) for the board tools.
