# gf180-ws-run3

The die 2AM Logic submits to the wafer.space GF180MCU Run 3 shuttle: one full
`1x1` slot (die 3932 × 5122 µm, core 3048 × 4238 µm, 74 pads), shared by
several test structures that are each designed in their own repository and
assembled here.

This repository was created from the
[wafer.space project template](https://github.com/wafer-space/gf180mcu-project-template)
(Apache-2.0, upstream commit `64eb55cdb145`). The template's own instructions
are kept in [`docs/TEMPLATE-README.md`](docs/TEMPLATE-README.md).

## Status

```
Area (measured, post-layout): pending A.0 Spot record
Design stage: Release A.0 assembled (custom 74-pad frame + shared SPI digital spine)
```

Release `A.0` assembles the modified 74-pad frame (`6` bare above-`3.3 V` pads,
`11` `asig_5p0` analog/guarded pads, `25` digital `bi_24t` pads, `14` clock/reset/input
pads, and `18` supply pads) and the shared on-die SPI digital spine (`sel_reg`,
`spi_reg_bridge`, `freq_counter`, and `cbcm_drive`). The pad table and the
floorplan are specified in [`docs/pad-table.md`](docs/pad-table.md) and
[`docs/floorplan.md`](docs/floorplan.md). Die builds and wafer.space COB
prechecks run on Spot through [`layout/`](layout/README.md). GDS is due
**2026-12-16**.

## Shippable versions

Every precheck-clean shippable die (`A.0`, `A.1`, … for Slot 1; `B.0`, … if a
second slot is used) is recorded in [`docs/versions.json`](docs/versions.json)
with its top-level layout render under `docs/renders/` via
`scripts/record_version.py`.

<!-- BEGIN SHIPPABLE VERSIONS -->
No versioned shippable GDS has been recorded yet (`A.0` Spot build and COB precheck are recorded via `python3 scripts/record_version.py record --version A.0 ...`).
<!-- END SHIPPABLE VERSIONS -->

## Pads

The `1x1` slot's pad ring has 74 pads: 56 signal and 18 power and ground, 17
south, 20 east, 17 north and 20 west, as `librelane/slots/slot_1x1.yaml` lists
them. The chip-on-board bond map has the same 74 (`docs/board/pinmap.csv`).
The `NUM_*_PADS` defines in `src/slot_defines.svh` sum to 72 because they
leave out the clock and reset pads, which `src/chip_top.sv` instantiates
separately, so 72 is not the pad count.

## What goes on the die, in priority order

Space and pads are given out in this order. A lower item is cut before a higher
one is reduced.

| Priority | Content | Designed in |
|---|---|---|
| 1 | Antifuse characterization array, its digital control and measurement paths | [gf180-antifuse](https://github.com/2AMLogic/gf180-antifuse) (with [gf180-current-adc](https://github.com/2AMLogic/gf180-current-adc) if ready) |
| 2 | Device characterization structures, a gf180mcuD port of a published SKY130 test tile | [gf180-cryo-char](https://github.com/2AMLogic/gf180-cryo-char) |
| 2 | RF device and passive structures with de-embedding, and defect-density arrays | [gf180-rf-char](https://github.com/2AMLogic/gf180-rf-char) |
| 3 | Charge pump, only if space and pads remain | [gf180-charge-pump](https://github.com/2AMLogic/gf180-charge-pump) |
| 4 | eFuse array, lowest priority | [gf180-efuse-otp](https://github.com/2AMLogic/gf180-efuse-otp) |

## How assembly works

Each block arrives as a DRC- and LVS-clean macro (GDS, LEF and netlist) from its
own repository at a pinned commit. This repository places the macros in the
template's core, assigns pads, routes the top level, and runs the wafer.space
precheck on the whole die. It does not design blocks.

## Test board

A test board drives the die from one USB cable. The controller firmware
([`firmware/`](firmware/README.md)) speaks the
[controller protocol](docs/board/protocol.md); the Python host library and
command line ([`host/`](host/README.md)) wrap it. Both are tested against the
firmware model and the die's own RTL, with no hardware.

## License

Apache License 2.0, as inherited from the template. See [LICENSE](LICENSE) and
[AUTHORS.md](AUTHORS.md).
