# tzdm-scopes

**Look at [tzdm-central](https://github.com/Takazudo/tzdm-central#readme) first.** It has the index of all tzdm modules, the shared parts and circuits, the common dimensions and rules, and the combined holds. This repository holds only what belongs to tzdm-scopes.

Four small oscilloscopes in one module, each with its own screen, IN, OUT, voltage scale and time scale. For Takazudo Modular (tzdm): Eurorack 3U, 12HP, one board.

The circuit is designed and passes its simulated checks. The board, the panel and the firmware are in work. **Physical hold:** nothing is ordered, built or measured.

- [Documentation site with a demo and a 3D viewer](https://tzdm-scopes.zudolab.dev/) ([source](doc/src/content/docs/project/index.mdx), [deployment](circuit/WORKFLOW.md#deployment))
- [Shared hardware and tools](hardware/shared/README.md)
- [Pins for the firmware](hardware/shared/firmware-pins.json), generated from the circuit
- [Workflow](circuit/WORKFLOW.md)

```sh
pnpm install
pnpm dev                            # documentation site
bash verification/validate.sh       # offline checks
bash verification/kicad.sh          # KiCad 10.0.9 checks
python3 hardware/shared/sim/run.py  # simulation: ngspice 42 and numpy
```
