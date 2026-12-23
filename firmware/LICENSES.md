# Licences of the parts that are not ours

| Part | Where | Licence |
| --- | --- | --- |
| [Jost](https://github.com/indestructible-type/Jost) 600, as small pictures of its letters | `core/scope_font.h`, so also in the firmware file and the browser demo | [SIL Open Font License 1.1](https://openfontlicense.org/). Copyright 2020 The Jost Project Authors. Full text: [`OFL.txt`](OFL.txt) |
| [Pico SDK](https://github.com/raspberrypi/pico-sdk) 2.3.1 | linked into the firmware file, not copied here | BSD 3-Clause. Copyright Raspberry Pi (Trading) Ltd. |
| [TinyUSB](https://github.com/hathach/tinyusb) | linked into the firmware file, not copied here | MIT. Copyright Ha Thach |
| newlib and libgcc from the Arm GNU Toolchain 14.2 | linked into the firmware file, not copied here | several permissive licences; GPL 3 with the runtime library exception |

- The start values of the screen are read from EastRising's example program for ER-TFT1.47-2. No code of it is used.
- The history that keeps peaks and the calibration follow the ideas of Takazudo's [zudo-scope10](https://github.com/Takazudo/zudo-scope10) (MIT). The code is new.
