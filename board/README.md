# Test board: KiCad project, schematic, PCB layout and fabrication outputs

The chip-on-board (COB) test board for the wafer.space GF180MCU Run 3 shuttle.
This directory holds the schematic, the 4-layer PCB layout, the project
libraries, and the DRC and fabrication outputs. The pin map in
`docs/board/pinmap.csv` and the requirements in `docs/board/requirements.md`
are its inputs. For JLCPCB 4-layer `1.6 mm` ENIG ordering settings (`0` via-in-pad /
standard tented vias — no VIPPO needed), turnkey SMT assembly uploads, and live LCSC vs.
external distributor procurement tables, see **[`docs/board/jlcpcb-ordering.md`](../docs/board/jlcpcb-ordering.md)**.

**Both the schematic and the PCB layout are generated; do not edit the
`.kicad_sch`, `.kicad_pcb` or `.kicad_dru` files by hand.**
`scripts/board_schematic.py` writes every schematic sheet from the pin map, and
`scripts/board_pcb.py` reads the exported netlist (`build/board.net`), the pin
map and the footprint libraries under `lib/` to place and route
`board.kicad_pcb` and emit `board.kicad_dru`, so a change to the pin map cannot
leave either the schematic or the PCB on a stale pad list. Edit the generators,
or the library files under `lib/`, and regenerate.

## 4-Board Guarded Kelvin & Triaxial Test Fixture — Interactive 3D & Static Renders

[![4-Board Guarded Kelvin & Triaxial Test Fixture — Click to Launch Interactive 3D Browser](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/fixture-overview.png)](https://2amlogic.github.io/gf180-ws-run3/?model=mated)

> **Interactive Three.js WebGL 3D Hardware Browser (`scripts/build_3d_viewer.py`):** **[Launch Live 3D CAD Browser ↗](https://2amlogic.github.io/gf180-ws-run3/)** — orbit, zoom down to sub-`0.1 mm` pad geometry, adjust FR-4 X-Ray opacity to inspect buried `In1.Cu` coaxial guard tunnels, swap live on `4.0 mm` `J1` between the upside-down `cal_cob` (`66.0 × 57.0 mm`) and the **predicted Run 3 `1x1` Silicon COB** (`14.0 × 16.0 mm`, learned from wafer.space's Run 2 `1x1` mezzanine with our `Release A.5` silicon die, all `74` `Ø25 µm` gold wirebonds, `8 × 0201` `1 µF` decoupling caps, and a variable-opacity black epoxy glob-top dome: **[Run 3 Silicon COB 3D ↗](https://2amlogic.github.io/gf180-ws-run3/?model=silicon_cob)** · **[Mated Silicon COB 3D ↗](https://2amlogic.github.io/gf180-ws-run3/?model=mated&preset=silicon-cob)** · [Offline `.html`](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/silicon-cob-3d-viewer.html) · [Top PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/silicon-cob-top.png) · [Bot PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/silicon-cob-bottom.png)), click any component or die macro to inspect its BOM & LCSC SKU, or download self-contained offline `.html` / `.glb` 3D viewers from [`layout-latest`](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/layout-latest).

| 1. Main Test Motherboard (`240 × 180 mm`) | 2. Bare-Metal Faraday Bulkhead Plate (`144 × 57 mm`, `2×/box`) | 3. Keithley `2600B` Rear Triax Adapter (`60.0 × 21.5 mm`) | 4. Single-Sided Upside-Down `cal_cob` (`66.0 × 57.0 mm`) |
| :---: | :---: | :---: | :---: |
| [![Motherboard 3D Browser](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-top.png)](https://2amlogic.github.io/gf180-ws-run3/?model=board) | [![Bulkhead 3D Browser](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-outside.png)](https://2amlogic.github.io/gf180-ws-run3/?model=bulkhead) | [![SMU Triax Adapter 3D Browser](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/smu-triax-top.png)](https://2amlogic.github.io/gf180-ws-run3/?model=smu_triax) | [![Single-Sided cal_cob 3D Browser](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-top.png)](https://2amlogic.github.io/gf180-ws-run3/?model=cal_cob) |
| [![Motherboard Bottom Render (B.Cu)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-bottom.png)](https://2amlogic.github.io/gf180-ws-run3/?model=board) | [![Bulkhead Interior Render (BJ78 3-Lug Passthrough)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-inside.png)](https://2amlogic.github.io/gf180-ws-run3/?model=bulkhead) | [![SMU Triax Adapter Bottom Render (B.Cu)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/smu-triax-bottom.png)](https://2amlogic.github.io/gf180-ws-run3/?model=smu_triax) | [![Calibration COB Upward Mated Face (B.Cu J2 SWD & D1 Glow)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-bottom.png)](https://2amlogic.github.io/gf180-ws-run3/?model=cal_cob) |
| **[Interactive 3D ↗](https://2amlogic.github.io/gf180-ws-run3/?model=board)** · **[Mated 3D ↗](https://2amlogic.github.io/gf180-ws-run3/?model=mated)** · [Offline `.html`](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-3d-viewer.html)<br/>[Top PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-top.png) · [Bot PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-bottom.png) · [Iso PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-iso.png)<br/>[`board.kicad_pcb`](board.kicad_pcb) · [`fab/`](fab/) · [`BOM`](fab/board-bom.csv) · [`JLC BOM`](fab/board-jlcpcb-bom.csv) · [`JLC CPL`](fab/board-jlcpcb-cpl.csv) · [`PCB PDF`](fab/board-pcb.pdf) · [`Sch PDF`](build/board-sch.pdf) | **[Interactive 3D ↗](https://2amlogic.github.io/gf180-ws-run3/?model=bulkhead)** · [Offline `.html`](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-plate-3d-viewer.html)<br/>[Ext PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-outside.png) · [Int PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-inside.png) · [Iso PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-iso.png)<br/>[`fab/bulkhead/`](fab/bulkhead/) · [`BOM`](fab/bulkhead/bulkhead-bom.csv) · [`DXF`](fab/bulkhead/bulkhead-plate.dxf) · [`SVG`](fab/bulkhead/bulkhead-plate.svg) · [`Fit STL`](fab/bulkhead/bulkhead-fit-check.stl) | **[Interactive 3D ↗](https://2amlogic.github.io/gf180-ws-run3/?model=smu_triax)** · [Offline `.html`](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/smu-triax-3d-viewer.html)<br/>[Top PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/smu-triax-top.png) · [Bot PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/smu-triax-bottom.png) · [Iso PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/smu-triax-iso.png)<br/>[`smu_triax.kicad_pcb`](smu_triax.kicad_pcb) · [`fab/smu_triax/`](fab/smu_triax/) · [`BOM`](fab/smu_triax/smu_triax-bom.csv) · [`PCB PDF`](fab/smu_triax/smu_triax-pcb.pdf) | **[Interactive 3D ↗](https://2amlogic.github.io/gf180-ws-run3/?model=cal_cob)** · **[Mated 3D ↗](https://2amlogic.github.io/gf180-ws-run3/?model=mated&preset=j1-clearance)** · [Offline `.html`](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-3d-viewer.html)<br/>[Top PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-top.png) · [Bot PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-bottom.png) · [Iso PNG](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-iso.png)<br/>[`cal_cob.kicad_pcb`](cal_cob.kicad_pcb) · [`fab/cal_cob/`](fab/cal_cob/) · [`BOM`](fab/cal_cob/cal_cob-bom.csv) · [`JLC BOM`](fab/cal_cob/cal_cob-jlcpcb-bom.csv) · [`JLC CPL`](fab/cal_cob/cal_cob-jlcpcb-cpl.csv) · [`PCB PDF`](fab/cal_cob/cal_cob-pcb.pdf) |

## Contents

| Path | What |
|---|---|
| `board.kicad_pro`, `board.kicad_sch` | Project and root sheet: the mezzanine and the sheet instances |
| `board.kicad_pcb`, `board.kicad_dru` | Generated 4-layer main test PCB (`240 × 180 mm`) and custom design rules (`0.50 mm` HV clearance, `0.20 mm` guarded-bus clearance) |
| `fab/bulkhead/bulkhead-plate.{dxf,svg}`, `bulkhead-fit-check.stl`, `bulkhead-bom.csv` | Generated TOJOIN `MS4345-C` (`P/N: 60.06.050.0075`) CNC / laser-cut `144.0 × 57.0 × 1.6 mm` bare or clear-chromate (`MIL-DTL-5541 Type II Class 3`, non-anodized) `5052-H32`/`6061-T6` aluminum Faraday Bulkhead Plate (`12 × Ø3.40 +0.10/-0.05 mm` M3 clearance holes `⌖ Ø0.15(M) | A | B | C`, `5 ×` symmetrically centered official Trompeter `D3` `Ø12.85 +0.13/-0.05 mm` `+5.54 +0.10/-0.03 mm` flat anti-rotation cutouts `⌖ Ø0.20(M) | A | B | C` for passive `BJ78` female-to-female 3-lug TRB passthroughs, and `Y = 11.20 mm` etched header label clear of M3 fastener heads; `2` identical plates/box = `10` guarded channels while built-in `CH1`–`CH8` SMAs and `79PS` EMI filter serve the 7 `50 Ω` coax lines, USB/DC power, and motherboard `J2` lid interlock) |
| `smu_triax.kicad_pcb`, `smu_triax.kicad_dru`, `smu_triax.kicad_pro` | Generated 4-layer ENIG `60.0 × 21.5 mm` THT-only Keithley 2600/2600B (`2602B`) rear Phoenix-to-3-lug-triax bare-PCB adapter (`J1` single-row 8-pin `5.08 mm` `1758076` vertical pin header on `B.Cu` at `(36.0, 17.3)` -> `3 × CBJ70` `SENSE LO`, `HI`, `SENSE HI` at `16.0 mm` pitch on `F.Cu` + inward `LO`-wing 2-pole `5.00 mm` `MKDS 1,5/ 2` screw terminal `J5` `1=FORCE_LO, 2=CHASSIS_GND` facing `-X` and bridged externally by default, unconditional `>= 1.50 mm` `42 Vpk` isolation moat across 100% of the board with zero waivers, `0` SMT parts) |
| `cal_cob.kicad_pcb`, `cal_cob.kicad_dru`, `cal_cob.kicad_pro` | Generated 4-layer ENIG `66.0 × 57.0 mm` true `100%` single-sided (`31/31` SMD parts on `F.Cu`, `0` SMD on `B.Cu`, `31/31` `Top`-only JLCPCB SMT PCBA) upside-down Surrogate Silicon Metrology Mezzanine (`cal_cob` v2) with `F.Cu` `70DP` mezzanine plug (`pin 71 − n`, mating upside down onto motherboard `4.0 mm` `J1` with `+2.60 mm` nominal / `+2.45 mm` min-stack air gap over the `0`-component motherboard keepout), `STM32G031G8U6` 4-CS SPI surrogate, 1 zero-quiescent `0603` SPI-activity bring-up LED (`D1`) with `1.0 × 1.0 mm` `B.Mask` translucent FR-4 optical glow window, and upward-facing `B.Cu` `0.1"` (`2.54 mm`) through-hole SWD header `J2` and color-coded `2×04` jumper boxes `J3`–`J6` that select the Kelvin short, `1.000 kΩ`, `100 pF` and MOSFET standards by hand |
| `j1_riser.kicad_pcb`, `j1_riser.kicad_dru`, `j1_riser.kicad_pro` | Generated 4-layer `34.0 × 14.0 mm` wear riser for `J1`: `70DP` plug below, `70DS` receptacle on top, all 70 pins straight through. The connector series is rated for 30 matings; a riser stays on the motherboard and takes the wear of COB swaps. `scripts/j1_riser_pcb.py --write --fab` also writes `fab/j1_riser/` |
| `controller.kicad_sch` | On-board low-noise `STM32G431RBT6` (`U1`, `LQFP-64`), `25.000 MHz` quartz crystal `Y1`, vertical THT USB 2.0 Type-A `J18` (`Molex 105057-0001`, mating the `MS4345-C` `79PS` interior USB-A feedthrough) + inline flow-through `USBLC6-2SC6` `U8` + `JP_USB` VBUS isolation jumper, `0.1"` `1×05` THT SWD header `J12` + `JP_BOOT`, RC-filtered `VDDA_MCU`, `J2` (`1 × 2`) Faraday lid interlock (`LID_CLOSED_N`), and 5 MCU/bus/fault LEDs (`D23` `PWR`, `D24` `LID`, `D25` `CLK`, `D26` `50 ms`-stretched `SPI`, `D27` `FLT`) |
| `control.kicad_sch` | The 13 control lines: translator footprints with bridges, `JP1` (`CLK`) jumper + `R59`–`R66` `0 Ω` links, safe defaults, series resistors and ESD parts |
| `headers.kicad_sch` | Bench headers (`J8` DNP probe footprint, `J11` `2 × 18` analog/antifuse through-hole header with `R87`–`R89` `100 Ω` + `D38`–`D40` `SD18C` ESD clamps on bare above-`3.3 V` `VDDH_I`–`VDDH_III` and `R90/R92/R94` `1 kΩ` + desolderable `0 Ω` `R91/R93/R95` + `D41`–`D43` `SD18C` ESD clamps on `BLG_I_MON`/`BLG_II`/`BLG_III`) and 50 Ω SMA jacks on `CLK_H`, `RO_OUT_H`, `IREF`, and `VCLAMP` (no standalone test-point rings; probing uses the `0.1"` through-hole headers) |
| `power.kicad_sch` | Board input (`0.1"` `1×02` THT headers `J6`/`J7`), `LMR16006YQ5` pre-regulator `U2`, dedicated `AP2112K-3.3` MCU LDO `U7` (`3V3`), separate `LT3045` ultra-low-noise die supply `U3`, enable switch, `INA228` current monitor `U4`, supply links (`JP2`–`JP5`), and 3 dark-gated rail LEDs (`D28` `5V_RAIL`, `D29` `3V3`, `D30` `VDIE_DIE` via `Q6`/`Q8`/`Q7` on `LED_EN` with `100 kΩ`/`150 kΩ` cold-`5 V` bias) |
| `program.kicad_sch` | The three high-voltage program paths (`0.1"` `1×02` THT convenience headers `J3`–`J5` alongside parallel 50 Ω SMA jacks `J32`–`J34` for real tests), `D20`/`D21` `SMAJ18A` on `VPP_PROT`/`PUMP_PROT`, `D37` `SMAJ6.0A` on `VPROG`, monitors, and 3 separate dark-gated hardware relay coil LEDs (`D31` `VPP`, `D33` `VPRG`, `D35` `PUMP` high-side gated by `Q9`/`Q10` on `HV_COIL_5V` and `Q11`/`Q12` on `5V_RAIL` from `LED_EN`) |
| `guarded_bus.kicad_sch` | The nine 3-lug TRB vertical THT PCB triaxial jacks (`J20`–`J28`, `board:Triax_Trompeter_CBJ70`: `Pad 1 = <net>`, `Pad 2 = SHIELD_<net>`, `Pad 3 = GND`) |
| `monitor.kicad_sch` | The I²C monitor bus and the temperature-sensor position |
| `lib/board.kicad_sym` | Project symbols: the mezzanine, `STM32G431RBT6`, `USB_A`, `USBLC6-2SC6`, `AP2112K-3.3`, `Crystal_GND24`, triaxial/coaxial connectors, the translator, and the KiCad standard symbols the board uses |
| `lib/Connector_Mezzanine.pretty/` | The `70DS` 70-pad receptacle footprint (`y = ±1.54 mm`) and `70DP` 74-pad COB plug footprint (`y = ±1.355 mm` + 4 `MP` hold-down anchor tabs, matching `docs/board/upstream/netlist.ipc` `U101`) |
| `lib/board.pretty/` | Project footprints: `Triax_Trompeter_CBJ70` (3-lug TRB vertical THT PCB jack), `Triax_Bulkhead_BJ78` (`D3`-cutout passive 3-lug TRB bulkhead passthrough), `Phoenix_MSTBV_2.5_8-G-5.08_1758076` (single-row 8-position vertical `B.Cu` pin header with `-Y` latch-wall keying), and `Phoenix_ICV_2.5_8-GF-5.08_1825750` / `Lug_Chassis_M3_4mm` / `Teensy_4_1_Socket` (retained for library archival) |
| `lib/kicad/` | Vendored copies of the KiCad 10.0.8 + coaxial SMA footprints used by the boards so generators run offline in CI without KiCad installed |
| `lib/3dmodels/` | Self-contained deterministic VRML 2.0 (`.wrl`) 3D component model library (`66` models generated by `scripts/board_3dmodels.py --write`) giving 100% 3D render & glTF 2.0 (`scripts/build_3d_viewer.py`) coverage across all three PCBs and the bulkhead assembly via `${KIPRJMOD}/lib/3dmodels/*.wrl` |
| `build/board.net` | Netlist exported from the schematic with `kicad-cli` |
| `build/board-erc.rpt` | The ERC report |
| `build/board-sch.pdf` | The schematic as PDF |
| `fab/board-drc.rpt` | The PCB DRC report (`0` violations, `0` warnings, `0` unconnected items, `0` footprint errors) |
| `fab/gerbers/` | 11 Gerber layers (`F.Cu`, `In1.Cu`, `In2.Cu`, `B.Cu`, paste, silk, mask, `Edge.Cuts`) and `board-job.gbrjob` |
| `fab/board-PTH.drl`, `fab/board-NPTH.drl` | Excellon plated and non-plated drill files plus `*-drl_map.pdf` drill maps |
| `fab/board-bom.csv`, `fab/board-pos.csv` | Grouped BOM (with verified `LCSC` column) and pick-and-place component position (CPL) CSVs (`--exclude-dnp`) |
| `fab/board-jlcpcb-bom.csv`, `fab/board-jlcpcb-cpl.csv` | Turnkey JLCPCB SMT PCBA upload BOM (`49` unique `(Footprint, LCSC)` lines) and 1:1 matched CPL (`182` top-side SMT placements with JLCPCB rotation offsets) |
| `fab/board-pcb.pdf` | Multi-page PCB layer plot as PDF |
| `fab/board.d356` | IPC-D-356A netlist re-exported from `board.kicad_pcb` for schematic-to-PCB connectivity parity verification |
| `fab/bulkhead/` | 1:1 metric R12 CNC/laser DXF (`bulkhead-plate.dxf`, 18 closed cut loops: perimeter + `12 × Ø3.40 mm` M3 clearance holes + `5 × D3` `Ø12.85 mm` `BJ78` cutouts), ASME Y14.5-2018 GD&T dimensioned vector drawing (`bulkhead-plate.svg`), BOM (`bulkhead-bom.csv`), and watertight 3D-printable mock fit-check gauge (`bulkhead-fit-check.stl`) generated by `scripts/bulkhead_plate.py --write` |
| `fab/smu_triax/` | Full DRC report (`0` violations, `0` unconnected), 11 Gerbers + `.gbrjob`, PTH/NPTH drills, BOM, CPL, PDF, and IPC-D-356 netlist for `smu_triax.kicad_pcb` (the legacy enclosure STLs drawn for the superseded `62.0 × 35.6 mm` `1825750` outline have been removed; a new enclosure is deferred until after a physical fit check) |
| `fab/cal_cob/` | Full DRC report (`0` violations, `0` unconnected), 11 Gerbers + `.gbrjob`, PTH/NPTH drills, BOM, CPL (`31/31` SMD parts + `3` fiducials on `Top`, `0` SMD on `Bottom`, only the THT headers `J2`–`J6` on upward-facing `Bottom`), turnkey `cal_cob-jlcpcb-{bom,cpl}.csv` (`31/31` `Top`-only single-sided LCSC SMT placements across `22` BOM lines), PDF, and IPC-D-356 netlist for `cal_cob.kicad_pcb` |

The schematic netlist has 234 electrical components (`220` fitted plus `14` DNP:
the `13` unpopulated `SN74LVC1T45` translators `U10`–`U22` and `J8` `2 × 16`
logic-analyzer probe footprint) on 215 nets; `board.kicad_pcb` adds 8
board-only mechanical/assembly footprints (`H1`–`H4` corner M3 mounting holes
centered inside `16.4 mm` bottom Subble silicone-foot landing zones, plus
`FID1`–`FID4` corner global SMT optical fiducials) for 242 total footprints. Every via
on `board.kicad_pcb` is dogboned outside SMD pad copper (`>= 0.175 mm` solder-mask dam,
`>= 0.325 mm` drill-to-pad clearance, `0` via-in-pad), so standard tented vias are used
with zero VIPPO surcharge. It
is a label-per-pin schematic:
every symbol pin carries a short wire to one global label, and nets join by
label name across sheets. That is deliberate. It makes the generated result
exactly checkable against the pin map, which a hand-drawn schematic is not.

## Pinned sources

| Source | Commit or version | What was taken |
|---|---|---|
| wafer.space COB repository, `run-1/motherboards/motherboards.kicad_sch` | `8572b309f1fe` | The board-side symbol `70pin_ws_default_mezzanine_motherboard`; the six shared `GND` pins. The verbatim copy is `docs/board/upstream/motherboards.kicad_sch` |
| Same repository, `run-1/motherboards/motherboards.kicad_pcb` | `8572b309f1fe` | The `70DS` receptacle footprint, embedded in that board file |
| Same repository, `run-2/1x1-cob/1x1-mezzanine.kicad_pcb` | `8572b309f1fe` | The `14.0 × 16.0 mm` 4-layer Run 2 `1x1` COB layout (`U102` 74-pad ENIG wirebond cavity & `Cmts.User` `Ø25 µm` bond vectors, `C101`–`C108` `0201` `1 µF` decoupling caps, and `U101` `70DP` plug, verified `74/74` net-matched to `docs/board/pinmap.csv`), used by `scripts/build_3d_viewer.py` for the predicted Run 3 `Release A.5` Silicon COB 3D assembly. The verbatim copy is `docs/board/upstream/1x1-mezzanine.kicad_pcb` |
| HCTL data sheet for the receptacle family, `HC-PBB40C-NDS-0.4V-XX-02` (4.0 mm variant `HC-PBB40C-70DS-0.4V-4.0-02`, LCSC C19089322; second-source Hirose `DF40HC(4.0)-70DS-0.4V(51)`) | read 2026-12-16 | The recommended PCB layout and 4.0 mm mated stack height verification |
| KiCad standard symbol and footprint libraries | 10.0.8 | The resistor, capacitor, diode, connector, coaxial SMA, jumper, regulator, relay, transistor and monitor symbols and footprints the board uses |
| STMicroelectronics `STM32G431RBT6` datasheet (`DS12589`) & `RM0440` | read 2026-12-16 | `LQFP-64` pinout, pure linear internal regulator, `PA8` `RCC_MCO` + `TIM1_CH1`, `PA0` `TIM2_ETR`, `SPI2`, `I2C3`, `ADC1`, USB Full-Speed |
| INA228 data sheet, Texas Instruments | read 2026-12-06 | The VSSOP-10 pinout |
| Antifuse block record | `c233ea42c477` | `VPP` series resistor, program levels, pad protection |
| Charge-pump block README | `6edfe05a43ca` | `PUMP_OUT` voltage and load |
| eFuse block measurements README | `00571531f1aa` | `VPROG` supply and current |

The three block records are proposals or simulations. They were re-read on
2026-12-06 at the commits above, which are the ones `requirements.md` names.

## The mezzanine

- **Footprint.** `requirements.md` names the `70DS` receptacle. It is not in
  the upstream `WaferSpace.pretty` library, which holds only the `70DP` plug
  the COB carries; the example motherboards attach that plug to the board-side
  symbol. The example **motherboard PCB** embeds the receptacle footprint, so
  it was taken from there, at the same commit, and cross-checked against the
  HCTL data sheet: 70 pads of 0.2 × 0.70 mm at 0.4 mm pitch, 35 to a row, the
  rows 2.38 mm apart edge to edge (3.78 mm outside to outside), first-to-last
  pad 13.60 mm. All agree.
- **What was changed in the copy.** The footprint was stripped of what the
  example board left in it: the placement, a residual `270°` pad rotation from
  the upstream board's rotated instance (without removing which the `0.20 ×
  0.70 mm` pads sit sideways across the `0.40 mm` pitch), the board path and
  sheet name, the per-pad net names, a stale unit list naming an `MP` pad that
  the footprint does not have, and a do-not-populate flag the example had set.
  The pad geometry and the silkscreen are as upstream, and its 3D model points
  to `${KIPRJMOD}/lib/3dmodels/CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-4.0-02.wrl`.
- **Symbol.** Pins typed `unspecified` upstream are `passive` here, and the
  symbol's footprint property names the `70DS` instead of the `70DP`. The
  mounting-pad pin (`MP`) of the symbol is on `GND`; the footprint has no such
  pad.
- **Pad numbering.** Pin 1 is the outermost pad of one row, pins 1–35 run along
  it and 36–70 back along the other. Board pin *n* is COB pin 71 − *n*, as the
  upstream symbol defines. `board.kicad_pcb` marks pin 1 on `F.SilkS`, and
  places `J1` horizontally at `(116.0, 74.0)` (`0°`) so pins 36–43 (`S4`–`S1`,
  `F4`–`F1`) sit at the north-east end of the north row (`Y = 72.46 mm`) and pin
  35 (`GUARD`) at the eastmost tip (`X = 122.80 mm`), facing the north triaxial
  bank, while pins 11 (`VPP`), 19 (`VPROG`) and 20 (`PUMP_OUT`) sit on the south
  row (`Y = 75.54 mm`) escaping south.
- **Run 2 orientation reference.** In `tests/test_mezzanine_mating.py`, a quarter
  turn of the [pinned Run 2 layout](#pinned-sources) places COB pin *n* on
  board pin 71 − *n* for all 70 contacts. The Run 2 printed `1` then aligns
  with the north-west `COB 1` silkscreen mark. The south-west dot marks
  motherboard `J1` pin 1. A half-turn also seats the unkeyed connector and
  routes the programming supply to a different die pad. The same quarter turn
  on the Run 1 layout aligns all 70 contacts but places COB pin 1 on `J1` pin
  35. [Run 1 layout](https://github.com/wafer-space/chip-on-board-wire-bonded-pcbs/blob/8572b309f1fed3c847581968b0dd383083680082/run-1/1x1-cob/1x1-mezzanine.kicad_pcb)
- **Run 3 assembly.** Use the printed corner only after the
  [Run 3 orientation check](#high-voltage-clearances-and-pending-items)
  establishes how it maps to the motherboard.
- **Stack height (`4.0 mm`, LCSC `C19089322`).** `C19089322` is the `4.0 mm`
  `HC-PBB40C-70DS-0.4V-4.0-02` HCTL receptacle (second-source `Hirose DF40HC(4.0)-70DS-0.4V(51)`;
  `C19089292` `3.0 mm` and `C19089262` `2.0 mm` share the identical 70-pad land
  pattern) and mates with wafer.space COBs (`C19089236` / `C55084521`, `3.40 mm` nominal Z-clearance).
  The upside-down `cal_cob` (`66.0 × 57.0 mm`, `31/31` SMD parts on `F.Cu`, `31/31` single-sided `Top` JLCPCB PCBA rows, `0` SMD on `B.Cu`, and only THT headers `J2`–`J6` on upward-facing `B.Cu`) keeps `+2.60 mm` nominal / `+2.45 mm` min-stack clearance to the board inside its
  `[84.5..150.5] × [23.5..80.5] mm` `0`-component keepout, set by the header solder tails (`<= 1.40 mm` protrusion).

### `J1` mating wear and the riser

The `HC-PBB40C` drawing gives a durability of **30 matings**, and every COB or `cal_cob` swap uses one. Fit a
`j1_riser` and swap parts on top of it; replace the riser after 30 swaps, which costs the motherboard one mating.

- Log each mating against the riser serial number and the motherboard.
- Clamp both notched ends with M2 screws, like an M.2 SSD. The standoffs are brass M2 male-female, `4.0 mm` body with a
  `3 mm` stud (sold as `M2*4+3mm`), in motherboard holes `H5` and `H6`. Specify **4.00 mm maximum
  across flats** for both the hex body and the nut. The stud section inside the PCB must be at least
  `1.50 mm` in diameter, including thread roots and any undercut. Allow at most `0.05 mm` radial offset
  of either hex centre from the stud axis, including nut play.
- For fabrication, specify `2.20 mm` nominal NPTHs at `H5` and `H6`, `2.30 mm` maximum finished diameter,
  and at most `0.10 mm` radial drill-to-finished-copper registration error, including copper edge tolerance.
  The maximum reach from the nominal centre is `4.00/√3 + (2.30 − 1.50)/2 + 0.05 + 0.10 = 2.86 mm`
  rounded up. Both outer copper layers reserve `2.90 mm` around each hole.
- Align the two standoffs **before locking the nuts**. Insert the studs from above and finger-tighten the M2 nuts
  underneath, with both standoff faces seated flat. The studs project about `1.4 mm` below the board. Omit washers.
  Thread an M2 locating pin with a concentric cylindrical tip into each standoff. Register a calibrated XY measuring
  microscope to the centre and long axis of the **fitted motherboard J1 mating interface**. In PCB top view
  (+X toward H6, +Y toward the offset row), the pin targets are `H5 (−16.00, +0.55)` and `H6 (+18.00, +0.55) mm`.
  Adjust each pin to within **0.20 mm radial** of its target, including measurement uncertainty. Check over the
  thickness occupied by the riser (nominally `4.0–5.6 mm` above the motherboard) to include tilt. Hold the bodies
  while tightening the nuts and repeat both measurements. Recenter any pin outside the limit before applying
  wicking threadlocker to the nuts only. Keep it off the connectors.
- Use M2 × 3 mm clamp screws with shanks at most `2.00 mm` across. Allow at most `0.05 mm` from locating-pin
  axis to fitted screw axis over the riser thickness, including thread play and runout. This bounds each
  installed screw axis to `0.25 mm` radial. About that axis, the screw head must fit inside `Ø5.00 mm`.
  Its flat bearing face must reach at least `2.20 mm` radially all around, and the standoff's flat top face
  at least `1.90 mm`, excluding chamfers. Leave these screws free of threadlocker so a worn riser comes off from above.
- Each end notch has a **1.55 mm radius**. Inspect each assembled riser fully seated on a reference J1. At both
  ends, the finished profile must lie within `0.15 mm` of the drawing in the mating frame, including routing,
  plug placement, seating play, rotation and measurement uncertainty. At the two inward screw extremes, the
  shanks leave `31.50 mm` between them and the laminate spans at most `34.00 − 2 × (1.55 − 0.15) = 31.20 mm`. Each shank clears
  by at least `0.15 mm` in any direction. Even at the outward limit, the head overlaps the inboard rim by
  at least `2.20 − 1.55 − 0.15 − 0.25 = 0.25 mm`. Turned 180° about J1, the longer end puts solid laminate
  over the H5 screw axis. For each installation, fully seat J1 by hand with the screws out. Both screws must
  start freely and clamp the supported laminate at the notch shoulders with J1 still fully seated.
- With the standoffs fitted, a COB can still plug straight into `J1`, but `cal_cob` cannot: they fill the gap beneath
  it. Always measure `cal_cob` through a riser, or do its direct comparison before fitting the standoffs.
- On the riser, `VPP`, `VPROG` and `PUMP_OUT` use `0.50 mm` clearance on all four copper layers.
  Adjacent lands on the fixed `0.40 mm` pitch have `0.17 mm` clearance on the plug and
  `0.20 mm` on the socket. A neighbouring pad can approach within `0.20 mm` of the first `0.60 mm` of
  a breakout track. Vias, pours and track-to-track gaps use the full clearance.
- The riser raises the COB by `5.6 mm` (`4.0 mm` stack + `1.6 mm` board). Check the lid clearance.
- It adds one more contact, at most `90 mΩ` per pin by the series drawing, and one more leakage path. Measure
  `cal_cob`, and one or two COBs, with and without it before relying on it.

## Regenerate and check

From the repository root:

```
python3 scripts/board_schematic.py --write          # rewrite board/*.kicad_sch from the pin map
python3 scripts/board_schematic.py                  # fail if the committed sheets are stale
python3 scripts/board_netlist_check.py              # check build/board.net against the pin map
python3 scripts/board_pcb.py --write                # rewrite board/board.kicad_pcb and board.kicad_dru
python3 scripts/board_pcb.py --write --fab          # also run kicad-cli DRC and refresh board/fab/*
python3 scripts/board_pcb.py                        # fail if the committed PCB or DRU file is stale
python3 scripts/bulkhead_plate.py --write           # rewrite board/fab/bulkhead/bulkhead-plate.{dxf,svg}, fit STL & BOM
python3 scripts/bulkhead_plate.py --check           # fail if the committed bulkhead metal-plate files are stale
python3 scripts/smu_triax_pcb.py --write --fab      # rewrite board/smu_triax.kicad_{pcb,dru,pro} and board/fab/smu_triax/*
python3 scripts/smu_triax_pcb.py                    # fail if the committed SMU triax adapter PCB files are stale
python3 scripts/cal_cob_pcb.py --write --fab        # rewrite board/cal_cob.kicad_{pcb,dru,pro} and board/fab/cal_cob/*
python3 scripts/cal_cob_pcb.py                      # fail if the committed calibration COB files are stale
python3 scripts/build_3d_viewer.py --output _site   # generate glTF 2.0 (.glb) & Three.js 3D hardware browsers
python3 -m unittest discover -s tests -p "test_*.py" -v
```

The tests and both generators' check modes need only the Python standard
library, so CI runs them without KiCad. They check the committed netlist, that
the committed schematic sheets and PCB/DRU files match the generators
byte-for-byte, and that PCB copper connectivity, guarded-bus isolation, HV
clearances, and committed fabrication outputs satisfy every invariant.

Where KiCad 10 is installed, the schematic outputs under `build/` are refreshed
with, from this directory:

```
kicad-cli sch export netlist --format kicadsexpr -o build/board.net board.kicad_sch
kicad-cli sch erc --format report --severity-all --exit-code-violations -o build/board-erc.rpt board.kicad_sch
kicad-cli sch export pdf -o build/board-sch.pdf board.kicad_sch
```

And `python3 scripts/board_pcb.py --write --fab` runs the full `kicad-cli` PCB
pipeline (`pcb drc --severity-all --exit-code-violations`, `pcb export gerbers`,
`pcb export drill`, `pcb export pos`, `sch export bom`, `pcb export pdf`, and
`pcb export ipcd356`) into `fab/` while normalizing wall-clock timestamps so
regenerating is git-clean.

`kicad-cli` reads the global library tables from the KiCad configuration
directory; on a host that has never run the KiCad editor, copy the two tables
from KiCad's `template` directory into `$KICAD_CONFIG_HOME/10.0/` first.
Without them ERC reports every standard footprint library as missing. KiCad
writes a machine-local `board.kicad_prl` next to the project; it is gitignored.
Delete it before exporting if the editor has saved a different annotation.

## What the netlist check verifies

`scripts/board_netlist_check.py` finds parts by their library symbol, footprint
and connections, never by reference designator. On the committed netlist it
passes 195 assertions:

- All 64 pads the pin map puts on a mezzanine pin are on that pin's net; an
  unassigned pad is on `SPARE_P<n>`, *n* its mezzanine pin number.
- The six shared ground pins, 10, 18, 26, 46, 53 and 61, taken from the
  board-side symbol, are on `GND`.
- All 70 pins are accounted for, none missing and none on two nets.
- The mezzanine carries the `70DS` footprint, in the netlist and on the project
  library symbol.
- `F1`–`F4`, `S1`–`S4` and `GUARD` have exactly two pins each: the mezzanine
  pin and Center Pad 1 of one 3-lug TRB vertical THT Virgin-PTFE triaxial PCB
  jack (`board:Conn_Triax`, `board:Triax_Trompeter_CBJ70`, whose inner guard lug
  Pad 2 is strictly on `SHIELD_<net>` and outer bayonet shell Pad 3 is strictly
  on `GND`; never a 2-conductor bench SMA jack, header, ESD diode or test point).
- Each program path passes through a changeover relay whose normally-closed
  contact is ground, with its coil off when the controller is unpowered;
  `VPP` and `PUMP_OUT` carry a TVS diode and each has a series resistor at the
  mezzanine connector: its die net holds only the mezzanine pin and that
  resistor, with the switch, the TVS and the monitor behind it. `VPROG` has a
  `1 Ω` series resistor from its own source connector plus a `SMAJ6.0A` (`6.0 V`
  standoff unidirectional TVS, `D37`) to `GND` protecting the bare silicon
  `hv_PAD[4]` pad. `VPP_SRC`, `VPROG_SRC` and
  `PUMP_PROT` each carry a parallel 50 Ω SMA coaxial jack (used for real bench
  measurements) alongside a `0.1"` (`2.54 mm`) `1×02` vertical through-hole
  convenience header (`J3`–`J5`), with zero standalone test-point footprints.
- Each control line has its translator footprint with a 0 Ω bridge, its series
  resistor and ESD part to a header pin with ground opposite (on `J8`, DNP), its
  safe-default pull resistor, and, where the controller drives it, `JP1` on
  `CLK` or a `0603` `0 Ω` controller isolation link (`R59`–`R66`) on the other
  eight driven lines.
  `CLK_H` and `RO_OUT_H` (and none of the other eleven control header nets) carry
  a parallel 50 Ω SMA coaxial jack behind the series resistor and ESD diode.
  On the analog bias header `J11`, the six bare above-`3.3 V` silicon pads
  (`VDDH_I`–`VDDH_III` via `100 Ω` `R87`–`R89` + `18 V` `SD18C` `D38`–`D40`, and
  `BLG_I_MON`, `BLG_II`, `BLG_III` via `1 kΩ` `R90/R92/R94` + desolderable `0 Ω`
  `R91/R93/R95` + `18 V` `SD18C` `D41`–`D43`) carry on-board series resistors and
  ESD clamps between the mezzanine pad and the `J11` header pin, and nets listed
  in `ANALOG_COAX_NETS` (`IREF`, `VCLAMP`, and `I_IN_EXT` once assigned) carry a
  parallel 50 Ω SMA coaxial jack, with zero duplicate test-point footprints on
  `J11` nets.
- The 31 controller lines are on their `STM32G431RBT6` `LQFP-64` pads (`24`
  die/supply/HV/I²C lines plus `LID_CLOSED_N`, `LED_EN`, `STATUS_LED`,
  `LID_LED`, `CLK_LED`, `SPI_LED`, and `FAULT_LED`),
  digital `3V3` (from dedicated LDO `U7`, `AP2112K-3.3`) feeds pins `1, 16, 32,
  48, 64` while RC-filtered `VDDA_MCU` feeds pins `28, 29` and ground feeds pins
  `15, 27, 31, 47, 63`, and the controller-driven translators have `DIR` on
  `3V3` (`VCCA`), the die-driven ones on ground.
- The pre-regulator has a Schottky catch diode on its switch node `SW`. The
  die supply regulator has `ILIM` tied to ground, `PGFB` on a divider from its
  output and a capacitor from `SET` to ground.
- Vertical USB Type-A `VBUS` (`VUSB_RAW` on `J18`, `Molex 105057-0001`) passes
  through `JP_USB` (`VUSB` isolation jumper) into `5V_RAIL` through one Schottky
  diode (`D16`) with its cathode on the rail. `USB_DM`/`USB_DP` form a zero-via
  `F.Cu` differential microstrip pair over unbroken `In1.Cu` `GND`, routed inline
  through `USBLC6-2SC6` (`U8`). The coupled sections target nominal `90 Ω`.
  The `25.000 MHz` crystal `Y1` sits on `PF0`/`PF1`, and `J12` provides a `0.1"` (`2.54 mm`) `1×05`
  through-hole SWD header matching `cal_cob` `J2`.
- Every net joins at least two pins: no label that connects to nothing.

## Controller lines against the on-board `STM32G431RBT6` (`LQFP-64`) pinout

Replacing the socketed Teensy 4.1 (`i.MX RT1062` `600 MHz` internal core buck
switcher, `480 Mbps` USB-HS `125 µs` microframe bursts, Ethernet PHY, companion
`MKL02`, and un-gated module LED) with an on-board **`STM32G431RBT6` (`U1`,
`LQFP-64`, LCSC `C431633`)** gives a pure linear internal core regulator (`0`
on-MCU SMPS switching nodes), a dedicated `3.3 V` linear LDO (`U7` `AP2112K-3.3`,
separate from the die's `LT3045` `U3`), an RC-filtered `VDDA_MCU` analog reference,
a `25.000 MHz` quartz crystal (`Y1`) routed directly onto `PA8` (`RCC_MCO`, zero
PLL jitter at `25 MHz`) or divided via `TIM1_CH1` (`150 MHz / N`), a 32-bit
asynchronous `TIM2_ETR` hardware `RO_OUT` counter on `PA0`, `12 Mbps` USB Full-Speed
on `J18` + `JP_USB` VBUS isolation jumper, a `QUIET <ms>` zero-clock dark sleep
mode, and identical `0.1"` `1×05` through-hole SWD programming headers on both
`board` (`J12`) and `cal_cob` (`J2`). Backup-domain `3 mA` pins `PC13`–`PC15` are
left unused so every LED and switch sits on a full `±20 mA` CMOS GPIO.

| Group | Line | `STM32G431RBT6` GPIO (`LQFP-64` pin) | Why that pin |
|---|---|---|---|
| Die control (13) | `CLK` | `PA8` (pin `42`) | **both** `RCC_MCO` (`AF0`, direct zero-PLL-jitter `25.000 MHz` `HSE` output) and `TIM1_CH1` (`AF6`, `150 MHz / N` 50 % PWM) |
| | `RST_N` | `PC4` (pin `22`) | die active-low reset |
| | `SPI_SCLK` | `PB13` (pin `35`) | hardware `SPI2_SCK` (`AF5`) |
| | `SPI_MOSI` | `PB15` (pin `37`) | hardware `SPI2_MOSI` (`AF5`) |
| | `SPI_MISO` | `PB14` (pin `36`) | hardware `SPI2_MISO` (`AF5`) |
| | `CS_N_AF`, `CS_N_EF`, `CS_N_AUX`, `CS_N_SEL`, `CS_N_RF` | `PC5`, `PB0`, `PB1`, `PB2`, `PB10` (pins `23, 24, 25, 26, 30`) | five active-low block selects (true `Hi-Z` `INPUT` whenever `DIE_EN = 0`) |
| | `RO_OUT` | `PA0` (pin `12`) | 32-bit asynchronous hardware external clock counter (`TIM2_ETR` `AF14`) |
| | `READY`, `BUSY_AF` | `PA2`, `PA3` (pins `14, 17`) | die status inputs |
| Program monitors (3) | `VPP_MON`, `VPROG_MON`, `PUMP_MON` | `PC0`, `PC1`, `PC2` (pins `8, 9, 10`) | 12-bit `ADC1_IN6`..`IN8` referenced to filtered `VDDA_MCU` |
| Switch and enable outputs (4) | `VPP_EN`, `VPROG_EN`, `PUMP_SW`, `DIE_EN` | `PA4`, `PA5`, `PA6`, `PA7` (pins `18, 19, 20, 21`) | relay / load-switch gate drives (`100 kΩ` pull-downs) |
| Supply control (2) | `VDIE_MON` | `PC3` (pin `11`) | 12-bit `ADC1_IN9` on the switched die supply |
| | `DIE_PG` | `PA1` (pin `13`) | `LT3045` (`U3`) power-good input |
| Monitor bus (2) | `SCL0`, `SDA0` | `PC8`, `PC9` (pins `40, 41`) | hardware `I2C3_SCL` / `I2C3_SDA` (`AF8`) |
| Enclosure & 11-LED bring-up (7) | `LID_CLOSED_N` | `PB12` (pin `34`) | active-low Faraday lid interlock input from `J2` (`R70` `100 Ω`, `R71` `10 kΩ` to `3V3`, `D22` `PESD5V0S1BA`) |
| | `LED_EN` | `PC7` (pin `39`, 5 V-tolerant `FT`) | master dark-mode enable (`R77` `100 kΩ` to `5V_RAIL` / `R78` `150 kΩ` to `GND` cold-`5 V` bias `~3.0 V < 3.6 V`) driving `Q6`–`Q8` (`5V`, `3V3`, `VDIE`) and `Q10`/`Q12` high-side P-FET gates `Q9` (`HV_COIL_5V` -> `VPP`/`VPRG` LEDs) & `Q11` (`5V_RAIL` -> `PUMP` LED); `PC7 = LOW` turns all 6 hardware LEDs 100% off (`0.0 µA`) |
| | `STATUS_LED` | `PC6` (pin `38`) | die power-good green LED `D23` (`PWR`) |
| | `LID_LED` | `PC10` (pin `52`) | live Faraday lid-closed green LED `D24` (`LID`) |
| | `CLK_LED` | `PC11` (pin `53`) | live die-clock-active yellow LED `D25` (`CLK`) |
| | `SPI_LED` | `PC12` (pin `54`) | `50 ms`-stretched SPI frame yellow LED `D26` (`SPI`, guaranteed visible at `30 fps`, quenched immediately on `LED OFF`) |
| | `FAULT_LED` | `PD2` (pin `55`) | sticky safety/power-good/interlock fault red LED `D27` (`FLT`, cleared on `SAFE`/`PWR DOWN` and quenched on `LED OFF`) |
| Dedicated MCU support | `XTAL_IN`/`OUT`, `USB_DM`/`DP`, `MCU_SWDIO`/`SWCLK`/`NRST`/`BOOT0` | `PF0`/`PF1` (`5, 6`), `PA11`/`PA12` (`45, 46`), `PA13`/`PA14`/`PG10`/`PB8` (`49, 50, 7, 61`) | `25.000 MHz` crystal `Y1`, vertical THT USB Type-A `J18` + inline `U8` (`0`-via `F.Cu`, nominal `90 Ω` where coupled), `0.1"` `1×05` THT SWD `J12`, `JP_BOOT` USB-DFU |

All controller I/Os operate at `3.3 V`; the `SN74LVC1T45` level-translator footprints (`U10`–`U22`) remain in series with `0 Ω` bridges for `5 V` die-I/O compatibility.

## Part choices and the values used

Values are quoted as the block records state them at the commits above. Three
of the records are proposals or simulations and may change.

| Part | Choice | Where the value comes from |
|---|---|---|
| Mezzanine `J1` | `4.0 mm` `70DS` receptacle (`HC-PBB40C-70DS-0.4V-4.0-02`, LCSC `C19089322`; second-source `Hirose DF40HC(4.0)-70DS-0.4V(51)`) | upstream 70-pad land pattern; `4.0 mm` height variant mates both wafer.space COBs and upside-down single-sided `cal_cob` |
| Controller `U1`, LDO `U7`, Vertical USB-A `J18` + `U8`, Crystal `Y1`, SWD `J12` | `STM32G431RBT6` (`LQFP-64`, `C431633`), `AP2112K-3.3` (`SOT-23-5`, `C51118`), `Molex 105057-0001` (`C586225`, vertical THT USB-A) + `USBLC6-2SC6` (`C7519`), `25.000 MHz` `3225` (`C9006`), `0.1"` `1×05` THT SWD (`C2337`) | on-board low-noise linear-regulated controller replacing Teensy 4.1; vertical Type-A mates `TOJOIN 79PS` USB-A feedthrough without side-wall bend strain |
| Level translators `U10`–`U22` | `SN74LVC1T45` footprint, SOT-23-6, **not fitted** | rated to 5.5 V on both ports; at 3.3 V a 0 Ω 0603 bridge across it is fitted instead; `DIR` is on `3V3` (`VCCA`) for the nine controller-driven lines and on ground for the four die-driven ones |
| Bench-drive jumper `JP1` + `0 Ω` links `R59`–`R66` | `JP1` (`1 × 2` `0.1"` header + shunt) on `CLK`; `0603` `0 Ω` (`R59`–`R66`) on the other 8 driven lines | `CLK` swaps frequently between `STM32` `MCO`/`TIM1` and external coax `J30`; the remaining 8 lines stay zero-clutter SMT links |
| ESD on control/lid/J11 bare-HV headers `D1`–`D13`, `D22`, `D38`–`D43` | `PESD5V0S1BA` (`D1`–`D13`, `D22`, `C19224`) & `SD18C` `18 V` bidirectional `SOD-323` (`D38`–`D43`, `C53477726`) | `100 Ω` + `5 V` ESD on `3.3 V` control/lid branches; `100 Ω` + `18 V` `SD18C` on bare `VDDH_I`–`VDDH_III` and `1 kΩ` + desolderable `0 Ω` + `18 V` `SD18C` on bare `BLG_I_MON`/`BLG_II`/`BLG_III` |
| Safe defaults | 10 kΩ: five selects to `DVDD`, `RST_N` to ground | `requirements.md` "Safe defaults without firmware" |
| Pre-regulator `U2` | `LMR16006YQ5`, 5 V, SOT-23-6, 22 µH | "a switcher in front when the input is above 5 V"; 4 V to 40 V input (65 V transient) covers 6–12 V (`JP2` + `D14` `SS34`). Non-synchronous: `D15`, `SS34` is its catch diode on `SW` |
| USB input diode `D16` | `SS34`, SMA | USB power into the 5 V rail with its cathode on the rail; see "Die supply" |
| Die supply `U3` | `LT3045`, DFN-10 | low-noise linear, 500 mA; 3.3 V with a 33 kΩ SET resistor, 5 V with 50 kΩ, by link `JP3`; `ILIM` tied to ground, `PGFB` on a 270 kΩ / 30 kΩ divider (300 mV threshold, about 91 % of 3.3 V), 4.7 µF on `SET` |
| 11-LED dark-gated webcam bring-up bar `D23`–`D31`, `D33`, `D35` | `0603` green (`C12624`), yellow (`KT-0603Y`, `C2287`), & red (`KT-0603R`, `C2286`) with `2.2 kΩ` limiters | South-West `STATUS LEDS (OFF=DARK)` column (`5V`, `3V3`, `VDIE`, `PWR`, `LID`, `CLK`, `50 ms`-stretched `SPI`, `PUMP`, `VPP`, `VPRG`, `FLT`); `Q6`–`Q8` + high-side `AO3401A` P-FETs `Q9`/`Q11` (`Q10`/`Q12` on `LED_EN`) ensure **`LED OFF` and `QUIET <ms>` turn all 11 LEDs 100% off (`0.0 µA`) even while relays are energized** |
| Enable switch `Q1`, `Q2` | `AO3401A` P-FET and `2N7002` | after the source select, so the controller still sequences a bench source; gate pull-up holds it off unpowered |
| Current monitor `U4` | `INA228`, VSSOP-10, shunt 0.082 Ω | 20-bit: in the ±40.96 mV range one LSB is 78 nV, so 0.95 µA per LSB and ±499 mA full scale, against the 1 µA target and the 500 mA provisional rating. Address 0x40 |
| Monitor buffers `U5` | `TLV9062`, SOIC-8 | unity-gain followers for the two high-impedance dividers; pA input bias |
| Temperature sensor `U6` | `LM75B`, SOIC-8, position next to the mezzanine | I²C, address 0x48; **pending open item 5** |
| Program relays `K1`–`K3` | 1 Form C plug-in relay, 5 V coil, driven by a `2N7002` (`D17`–`D19` `1N4148` flyback) | the shorting switch and the source enable in one changeover contact |
| TVS on `VPP`, `PUMP_OUT`, and `VPROG` (`D20`, `D21`, `D37`) | `SMAJ18A` (`D20`, `D21`, `18 V` standoff, `C134965`) & `SMAJ6.0A` (`D37`, `6.0 V` standoff, `C110522`), SMA | protects the bare above-`3.3 V` `VPP`, `PUMP_OUT`, and `4.5–5.5 V` `VPROG` silicon pads (`hv_PAD[0,4,5]`) against ESD and bench overshoot |
| `VPP` series resistor `R45` | 10 kΩ, 0805 | same requirement; on the die side of the relay, the TVS, the test point and the divider, and also the program-path resistor |
| `PUMP_OUT` series resistor `R50` | 10 kΩ, 0603 | `requirements.md` "ESD protection", item 2: at the connector, on the die side of the switch and the TVS (see "Program paths") |
| Coaxial SMA jacks `J30`–`J36` | Vertical 50 Ω SMA jack (`SMA_Amphenol_132134_Vertical`) | `requirements.md` "Coaxial bench ports (50 Ω SMA)": parallel coax access on `CLK_H`, `RO_OUT_H`, `VPP_SRC`, `VPROG_SRC`, `PUMP_PROT`, `IREF`, and `VCLAMP` (rated ≥ 335 Vrms, never on the guarded bus) |

### Program paths

```
VPP:    mezz pin 11 ── VPP ── 10 kΩ (R45) ── VPP_PROT ── K1 common (11)    J3 (0.1" 1×2) / J32 (SMA) ── K1 NO (14)
                                                                K1 NC (12) ── GND
                        VPP_PROT ├── D20 TVS to GND
                                 └── 1.6 MΩ / 240 kΩ ── U5A ── VPP_MON
VPROG:  J4 (0.1" 1×2) / J33 (SMA) ── 1 Ω ── K2 NO   K2 common ── VPROG ── mezz pin 19
                                    K2 NC ── GND       ├── D37 SMAJ6.0A TVS to GND
                                                       └── 10 kΩ / 12 kΩ ── VPROG_MON
PUMP_OUT:  mezz pin 20 ── 10 kΩ (R50) ── PUMP_PROT ── K3 common (11)    K3 NC (12) ── GND
                                                            K3 NO (14) ── 1.6 MΩ / 402 kΩ ── U5B ── PUMP_MON
                        PUMP_PROT ├── D21 TVS to GND, J5 (0.1" 1×2) / J34 (SMA) (monitor connectors)
```

- **Unpowered state.** Each relay coil hangs from the 5 V rail through a
  `2N7002` whose gate has a 100 kΩ pull-down. With the board off, the
  controller in reset or unpowered, or its output tri-stated, the coil is off,
  the common contact rests on the normally-closed one, and `VPP`, `VPROG` and
  `PUMP_OUT` are shorted to ground while each source input is open. This is the
  netlist check's "shorting relay" assertion, run in CI.
- **`VPP` series resistor: 10 kΩ.** The antifuse record's bench-side value. It
  is a placeholder there (its OPEN-B1), so it is one here. One part serves as
  the program-path resistor and the connector resistor, as `requirements.md`
  allows; it is an 0805 for the voltage. It sits at the mezzanine connector, on
  the die side of the relay, the TVS, the test point and the divider, as
  `requirements.md` "ESD protection", item 2 requires: the die net `VPP` holds
  only the mezzanine pin and this resistor, which the netlist check enforces.
  The source connector `J3` goes straight to the relay's normally-open contact,
  so every path current into the pad still passes through the 10 kΩ. The
  divider, the TVS and the test point sit on `VPP_PROT`, behind the resistor:
  with the relay at rest they are grounded, and while programming the source
  reaches them directly and the die only through the 10 kΩ. The monitor
  therefore reads the source side of the resistor, not the pad; at the divider's
  11 µA that is 0.11 V at 20 V. The test point is the one conductor there that a
  bench lead can touch, and it too is behind the resistor.
- **`PUMP_OUT` series resistor: 10 kΩ.** `requirements.md` "ESD protection",
  item 2 asks for a series resistor at the connector on each of the two bare
  pads, on the die side of the protection. `PUMP_OUT` has no source, so the
  only way current can reach the die from outside is through what is connected
  to it: the monitor connector `J5`, the test point, the switch and the TVS.
  The 10 kΩ part puts all of them behind it. The die net holds only the
  mezzanine pin and the resistor, which the netlist check enforces. The
  divider's 5 µA at 10 V drops 50 mV across it, a 0.5 % gain factor on the
  monitor (2 MΩ against 10 kΩ) that #12 can divide out; with the relay at rest
  the pin sits at ground through the resistor with no current flowing. The
  value is the `VPP` resistor's, so both bare pads see the same order of
  current limit: 0.9 mA into a junction breaking down at 11 V with 20 V on
  the connector.
- **`VPP` levels.** About 8–16 V today, 17.6 V (16 V plus 10 % bench
  overshoot) in the record's worst corner, under the 20 V provisional maximum.
  The record's third program candidate drives the plate **negative**, to about
  −8 V and −17.6 V in its corners. This board's `VPP` path is single-sided with
  a TVS to ground and does not support a negative program voltage.
- **`VPROG`: 1 Ω.** The eFuse record simulates 10.9 mA to 26.2 mA through the
  full path at 4.5 to 5.5 V, so the resistor is small: 26 mV at the top of the
  range. The source's current limit belongs above 30 mA. The record notes that
  these currents are assumptions, not a documented PDK condition.
- **`PUMP_OUT` divider: 1.6 MΩ and 402 kΩ, 5 µA at 10 V.** The pump record
  rates its output at 250 µA, at 7.97–8.49 V over five routed simulations. The
  divider is 2 % of that. The record also notes that with 10 V applied to the
  pump's output while the pump is disabled, the pump sinks about 35 mA; that is
  one more reason `PUMP_OUT` is never driven from this board.
- **`VPP` divider: 1.6 MΩ and 240 kΩ.** 2.61 V at 20 V at the buffer, within the
  3.3 V analogue range. Its 8.7 µA at 16 V drops 87 mV across the 10 kΩ series
  resistor, 0.5 %; firmware can allow for it. The buffer keeps the ADC's source
  impedance low on both dividers.
- **TVS diodes.** `SMAJ18A` is the part named in the schematic for the two bare
  pads. It has not been bought or measured; #20 should confirm the part from
  its data sheet before the BOM is released.

### Die supply

```
J6 bench 6–12 V (0.1" 1×2) ── JP2 ── SS34 (D14) ── VIN ── U2 buck ───┐
J18 USB-A VBUS ── JP_USB (JP7) ── VUSB ── SS34 (D16) ────────────────┴── 5V_RAIL ─┬── U7 AP2112K-3.3 ── 3V3 (MCU)
                                                                                   └── U3 LT3045 ── VDIE_REG
                                                                                                      │
         J7 bench die supply (0.1" 1×2) ── VDIE_BENCH ── JP4 ─── VDIE_SRC ── Q1 load switch ── VDIE_DIE ── 0.082 Ω ── DVDD ── 0 Ω (R44) ── VDD
                                    (regulator or bench)          (DIE_EN)
```

- `DVDD` is the six I/O and auxiliary supply pins of the mezzanine, `VDD` the
  two core pins, each named as the pin map names them. With the template's
  default pad library the die shorts the two domains inside each pad, so the
  board joins them at the regulator through one 0 Ω link, `R44`. If the die is
  built with separate domains, that link opens and `VDD` gets its own
  regulator; nothing else in the schematic changes.
- **3.3 V by default.** Set `JP3` to `3.3 V`, shunt `JP4` pins 1–2 to
  select the onboard regulator, and leave `JP5` open. The regulator runs from
  the 5 V rail and is enabled by `DIE_EN`. Its power-good comes back on `DIE_PG`.
  `ILIM` is tied to ground (no current-limit programming), `PGFB` is divided
  down from the output so power-good asserts at about 91 % of 3.3 V (it is not
  meaningful in the 5 V setting, where the regulator is bypassed), and `SET` has
  a 4.7 µF bypass.
- **5 V by link, with a limit.** The linear regulator cannot make 5 V from a
  5 V rail. The 5 V setting therefore takes the rail directly, through `JP5`
  with `JP4` open. It is not low-noise and it needs the bench input, since
  USB alone gives about 4.3 V on the rail. `requirements.md` says "3.3 V by
  default, 5 V by link, low noise and linear"; the 5 V setting as drawn is
  linear only in the sense that the rail is the switcher's output. **If a
  low-noise 5 V die supply is needed, replace the fixed-5 V `LMR16006YQ5` with
  the adjustable `LMR16006YQ` and a feedback divider for 5.5 V, and use the
  `JP3` SET link instead.** The fixed-5 V part has no feedback resistor to change. That is left for
  #20 and for the die's I/O decision, open item 2.
- **Bench source.** Shunt `JP4` pins 2–3 to select `J7` and leave `JP5` open.
  For nominal Slot A bring-up, verify that the `J7` source is set to `3.3 V`
  before selecting it. The bench source enters before the enable switch, so
  the controller still sequences the die, and a bench meter goes in series
  with it outside the board. Use `VDIE_MON` to read the switched bench supply.
  `DIE_PG` still reflects the onboard regulator.
  Follow the [bring-up procedure](../docs/scientific-goals.md#6-phased-silicon-experiment-plan--automated-per-die-sweep-budget)
  before mating a Slot A COB.
- **USB alone** runs the controller and the 3.3 V setting: vertical USB Type-A `J18` `VBUS`
  passes through `JP_USB` (`JP7`) and feeds `5V_RAIL` through Schottky `D16`,
  powering both the dedicated MCU `3.3 V` LDO `U7` (`AP2112K-3.3`) and the
  ultra-low-noise die `LT3045` LDO `U3`.
- **Clean bench-only power & USB-VBUS isolation (`JP_USB`).** `D16` has its
  cathode on `5V_RAIL`, preventing bench `5V_RAIL` from back-feeding the USB Type-A
  cable even with `JP_USB` installed — no PCB trace cutting required (unlike the
  retired Teensy 4.1 `VIN–VUSB` pad). For ultra-quiet `< 20 fA` closed-box sweeps
  powered from a clean `6–12 V` DC supply on `J6`, pulling `JP_USB` (`JP7`)
  additionally isolates PC USB `VBUS` switching ripple from `D16` while USB data
  (`D+`/`D-` with common ground) remains active.
- **Monitor.** One high-side shunt (`R41`, `0.082 Ω`) after the enable switch sees the whole die,
  not one block. The blocks have not published supply currents; the 500 mA
  rating and the shunt value are provisional until they do. Above 499 mA the
  monitor's wider 163.84 mV range applies, at 3.8 µA per LSB.

### Digital control lines

For each line `X`, with `A` the controller side of the translator and `B` the
die side:

```
controller-driven:  STM32 pin ── T_X ── JP ── CTRL_X ── A ┃ B ── X ── mezzanine pin, and X ── 100 Ω ── X_H ── header pin
                                            └── 0 Ω bridge ──┘        └── 10 kΩ pull-up or pull-down
die-driven:         STM32 pin ── CTRL_X ── A ┃ B ── X ── mezzanine pin
                                    └── 0 Ω ──┘
```

- The five selects (`CS_N_AF`, `CS_N_EF`, `CS_N_AUX`, `CS_N_SEL`, `CS_N_RF`) are
  pulled up to `DVDD`, the die's own I/O supply, and `RST_N` is pulled down, so
  the die sees every select high and reset asserted whenever the controller is
  unpowered or held in reset.
- At 3.3 V the translators (`U10`–`U22`) are not fitted and the 0 Ω bridges are.
  At 5 V the bridges come out and the translators go in; their A port is on
  3.3 V and their B port on `DVDD`, and their direction is strapped per line.
- A series jumper `JP1` on `CLK` (and `0603` `0 Ω` controller isolation links
  `R59`–`R66` on the other eight controller-driven lines) lets the bench drive
  `CLK` from its parallel 50 Ω SMA jack `J30` (`CLK_H`) by pulling `JP1` (or
  drive any other line from `J8` by desoldering its `0 Ω` link). Likewise
  `RO_OUT_H` carries a parallel 50 Ω SMA jack `J31` so a frequency counter or
  oscilloscope can measure the ring oscillator over coax without flying leads.
- The four die-driven lines (`SPI_MISO`, `RO_OUT`, `READY`, `BUSY_AF`) have no
  jumper; the controller's pads are inputs.
- **Back-feed to note.** While the bridges are fitted and the die supply is
  up, a controller that is unpowered sees the five select pull-ups through its
  pins: about 1.3 mA in total into its 3.3 V rail through 10 kΩ. With
  the translators fitted this path is gone. If it matters at a bench, pull the
  jumpers.

### Guarded low-current bus, bare-metal `BJ78` Faraday bulkhead plate, and `2600B` rear triax adapter

Nine 3-lug TRB vertical through-hole Virgin-PTFE triaxial PCB jacks, `J20`–`J28`
(`board:Triax_Trompeter_CBJ70`, `Cinch / Trompeter CBJ70` or pin-compatible 3-lug
TRB equivalent), one per line (`F1`–`F4`, `S1`–`S4`, `GUARD`): Pad 1 (center THT
pin at `(0, 0)`) on the guarded signal line, Pad 2 (inner guard THT lug at
`(0, −2.54 mm)` north) **strictly on that line's isolated `SHIELD_<net>` 3-layer
driven coaxial guard tunnel (never `GND`)**, and Pad 3 (four outer bayonet-shell legs on a
`7.62 × 7.62 mm` square) tied via north perimeter straps to `In1.Cu` `GND`
strictly outside `GUARD_KEEPOUT_POLY`. Short `0.3 m` 3-lug TRB male-to-male
low-noise triaxial cables (`TRX-316` / `7078-TRX`) connect `J20`–`J28` inside
the grounded Faraday dark box (TOJOIN `MS4345-C`) directly to the passive
female-to-female `BJ78` bulkhead feedthroughs on the bare-metal bulkhead plate,
preserving continuous 3-conductor triaxial shielding (`center + driven inner
guard + outer ground shell`) end-to-end with zero PCB dielectric transitions on
the bulkhead. Between the mezzanine pin and `J20`–`J28` there is nothing else on
any of the nine nets: no grounded bench SMA, no ESD device, no test point, no
header, and no controller pin. Each `SHIELD_<net>` is driven independently from
its SMU channel's triaxial inner guard (`J20`–`J28` Pad 2) with no shared
terminal block (`J13` removed), eliminating inter-channel guard cross-coupling
and floating copper stubs on unused channels.

On the **Bare-Metal 5-Channel Modular Faraday Bulkhead Plate**
(`board/fab/bulkhead/bulkhead-plate.{dxf,svg}`, generated by
`scripts/bulkhead_plate.py --write` and calipered to the TOJOIN `MS4345-C`
`P/N: 60.06.050.0075` modular blanking plate at `144.0 × 57.0 × 1.6 mm` —
measured `143.90 × 57.01 mm`; **2 identical CNC / laser-cut conductive aluminum
plates** mount in the enclosure's Left Vertical `BANK F` (`F1`–`F4`, `GUARD`) and
Right Vertical `BANK S` (`S1`–`S4`, `AUX` spare) slots):

- **Solid conductive aluminum (`5052-H32` / `6061-T6`, bare or clear-chromate
  `MIL-DTL-5541 Type II Class 3`, non-anodized), ASME Y14.5-2018 GD&T, & 12-hole M3 Faraday seal.**
  Clamps directly against the TOJOIN `MS4345-C` bare stainless-steel flange
  across 12 `Ø3.40 +0.10/-0.05 mm THRU` M3 clearance holes (`H1`–`H12`: `5 × 3` at `33.25 × 24.00 mm`
  basic pitch, `⌖ Ø0.15(M) | A | B | C` per ASME Y14.5 fixed-fastener MMC formula with `M3 × 0.5` taps)
  without FR-4 board cost, solder mask openings, or via stitching. The exterior etched header title is positioned
  at `Y = 11.20 mm` inside the solid metal band between the top `Y = 4.50 mm` M3 fastener heads/washers and the
  `Y = 16.00 mm` aperture rim so it remains clear of all through holes. All
  five through-wall `BJ78` barrels (`Y = 28.50 mm`, `X = 31.0, 51.5, 72.0,
  92.5, 113.0 mm` at `20.50 mm` basic pitch, bilaterally symmetric around `X = 72.0 mm`)
  sit strictly centered inside the `110.0 × 25.0 mm` (`X = 17..127 mm`,
  `Y = 16..41 mm`) window inside the `~115 × 30 mm` enclosure cutout. The
  printable gauge (`fab/bulkhead/bulkhead-fit-check.stl`) includes the 5 `D3`
  slip-fit cutouts and raised `1.2 mm` interior aperture witness rim.
- **5 × Passive Female-to-Female 3-Lug Triaxial Feedthroughs (`BJ78`, `J1`–`J5`).**
  Each `Cinch / Trompeter BJ78` (or pin-compatible Virgin-PTFE 3-lug TRB
  female-to-female bulkhead passthrough, `32.77 mm` OAL, `1/2-28 UNEF-2A` barrel `Ø12.70 mm` max) mounts through an
  official Trompeter **`D3` anti-rotation D-hole cutout** (`Ø12.85 +0.13/-0.05 mm`
  bore with a `+5.54 +0.10/-0.03 mm` chord flat on `+X`, `⌖ Ø0.20(M) | A | B | C`) with `360°` metal-to-metal
  toothed-lockwasher contact against the conductive aluminum plate. Exterior
  `1.0 m` 3-lug TRB SMU cables mate directly on the outside (`+Z`) and interior
  `0.3 m` 3-lug TRB cables mate directly on the inside (`−Z`) to motherboard
  `J20`–`J28`.
- **Built-in enclosure `50 Ω` coax (`CH1`–`CH8`) and filtered USB/DC (`79PS`).**
  All seven `50 Ω` coaxial channels (`CLK`,
  `RO_OUT`, `VPP`, `VPROG`, `PUMP_OUT`, `IREF`, `VCLAMP`) route through the
  `MS4345-C`'s pre-installed **`CH1`–`CH7` rear bulkhead SMAs** (`CH8` spare),
  USB Type-A + `6–12 V` DC power + isolated interlock pairs route through the built-in
  **`79PS-RJ45*2+USB*2+DC*2-01`** filter module (mating directly via a short
  interior `USB-A-to-USB-A` patch cable to vertical Type-A `J18`).

#### Enclosure lid interlock wiring

The enclosure harness uses isolated dry contacts that close only when the lid
is latched and the interlock has been manually reset. An open lid, loss of
interlock power or unplugged harness opens the enable circuits. Use a
manual-reset interlock with independent contacts and select the contacts for
the DC load and minimum switching current of each circuit.

| Circuit | Connection | On opening the lid |
|---|---|---|
| Program relay supply | One contact between `J19.1` (`5V_RAIL`) and `J19.2` (`HV_COIL_5V`). | K1 and K2 lose coil power even with both `STM32G431RBT6` enables stuck high. Their normally closed contacts ground the protected nodes and their normally open contacts disconnect both bench sources. `D31` (`VPP`) and `D33` (`VPRG`) derive their high-side supply (`Q9` `AO3401A`, gated by `LED_EN` via `Q10`) from `HV_COIL_5V`, so opening `J19` extinguishes both immediately when `LED ON`, while `LED OFF` extinguishes them to `0.0 µA` even while `K1`/`K2` are energized. |
| Controller readback | A separate low-current contact between `J2.1` (`LID_SW_H`) and `J2.2` (GND). | `LID?` reports open (`STM32G431RBT6` `PB12` / pin `34` `LID_CLOSED_N`). Firmware refuses new arm requests and clears both enables when it next polls. |
| Keithley enclosure input | Route its own isolated pair through an insulated enclosure feedthrough. On a 2636B, the separate dry contact connects rear DIGITAL I/O pins 22 (+5 V) and 24 (INT), as shown in Appendix F of the instrument reference manual. | The instrument sees its own interlock open independently of the motherboard and USB. Configure and verify `smuX.source.outputenableaction = smuX.OE_OUTPUT_OFF` on each used channel for the fixture's low-voltage ranges. |

On a 2602B, the rear input is Output Enable. Use the manufacturer's Output
Enable wiring and settings for source shutdown and a separate safety circuit
where operator protection is required. Use each instrument's documented
interlock or source-disable input and keep the instrument pairs isolated from
`J2`, `J19` and the aluminum plates. [Keithley 2600B Reference Manual](https://download.tek.com/manual/2600BS-901-01F_2600B_Reference_Aug2021.pdf)

Before enabling programming voltages, commission the wired fixture with
current-limited low-energy test sources. Arm both paths, halt the `STM32G431RBT6`
with both enables asserted, and open the lid. Check that K1/K2 release, the
protected nodes return to ground and instrument outputs turn off on every
used range. Repeat with the host disconnected and with each enable loop
unplugged. Verify that closing the lid leaves the inhibit latched until manual
reset. Restore controller operation and disarm both paths before resetting.

#### Keithley 2600/2600B Rear SMU-to-3-Lug-Triax Adapter PCB (`smu_triax.kicad_pcb`, `60.0 × 21.5 mm`)

The [ordering guide](../docs/board/jlcpcb-ordering.md) clears 10 bare boards
of this revision for fabrication. Rear-panel clearances are photo estimates.
Check the assembled adapter on both channels before designing the enclosure.

For `Keithley 2601B / 2602B / 2611B / 2612B` SourceMeters that expose 8-pin
`5.08 mm`-pitch rear female sockets rather than native rear 3-lug triaxial
jacks, `scripts/smu_triax_pcb.py --write --fab` deterministically generates a
**4-layer `1.6 mm` ENIG through-hole-only (`0` SMT parts) rear triaxial adapter
PCB** (`board/smu_triax.kicad_pcb`, equivalent to `Keithley 2600-TRIAX` per
`2600BS-901-01` Rev. F Figure 86 and `PA-916`):

- **Compact `60.0 × 21.5 mm` single-row `1758076` profile for both `2602B` channels.**
  `J1` is the single-row Phoenix Contact `1758076` vertical pin header
  (`MSTBV 2,5/ 8-G-5,08`, `board:Phoenix_MSTBV_2.5_8-G-5.08_1758076`) on `B.Cu` at
  `(36.00, 17.30)`, opposite three `CBJ70` jacks at `16.00 mm` pitch on `F.Cu`
  (`(20.00, 6.70)`, `(36.00, 6.70)`, `(52.00, 6.70)`, leaving `1.52 mm` air gap
  between adjacent `Ø14.48 mm` `Pomona 5223` / `PL75` bayonet plug collars and
  `0.69 mm` `B.Cu` clearance between the `CBJ70` outer shield pads and `J1`'s
  `-4.80 mm` latch wall). Because Channel B on a `2602B` is rotated `180°`
  in-plane relative to Channel A (`LO..S HI` with latch cutouts up on Channel A;
  `S HI..LO` with latch cutouts down on Channel B), one identical build lands
  square Pad 1 on `FORCE_LO` on both channels:
  - The `+Y_pcb` board edge stops **`4.20 mm` past the pin row** (`0.40 mm` past
    `1758076`'s `3.80 mm` flat back wall), clearing Channel B's top rear-panel
    cutout and overhanging plastic bezel ceiling when flipped `180°` and stopping
    an estimated `7.3–11.3 mm` (photo-derived, `±1.5 mm`; unproven until the
    fit check) above Channel A's IEC mains power cord when upright. If `1758076` is accidentally inserted backwards on `B.Cu`, its
    `4.80 mm` latch wall visibly overhangs the `+Y_pcb` edge by `0.60 mm` (in
    addition to the double-line `B.SilkS` latch marker and `"LATCH->TRIAX"` legend).
  - The `-Y_pcb` hook-side reach (`17.30 mm` PCB edge; `17.84 mm` to the outer
    radius of a mated `Ø14.48 mm` triax plug collar) clears Channel A's top
    rear-frame overhang and Channel B's `DIGITAL I/O` DB-25 connector below.
  - The `+X_pcb` (`Pin 8` / `SENSE_HI`) edge stays at `+24.00 mm` from `J1`
    center to clear the outer rear-frame walls on both channels, while the
    `-X_pcb` (`Pin 1` / `FORCE_LO`) wing extends `-36.00 mm` inward over the
    open center vent grille on both channels.
- **4-layer concentric `GUARD` shielding, inward `LO`-wing 2-pole `LO`/`SHD` screw
  terminal (`J5`), & unconditional `>= 1.50 mm` `42 Vpk` CAT I `CHASSIS_GND` moat.**
  `FORCE_HI` (`J1-4 -> J3-1`) and `SENSE_HI` (`J1-8 -> J4-1`) route on `F.Cu`
  only (`0` vias) enclosed by 4-layer stitched `GUARD` (`J1-3, 5, 6, 7 -> J3-2,
  J4-2`) with bare-ENIG `F.Mask` openings over the guarded center traces.
  `SENSE_LO` (`J1-2 -> J2-1`) is guarded by 4-layer stitched `FORCE_LO`
  (`J1-1 -> J2-2`). On the `-X_pcb` (`LO`) wing at `(5.60, 8.50)` (`270°`),
  **`J5`** (`Phoenix Contact MKDS 1,5/ 2` `1729018` / LCSC `C8465`, `5.00 mm`
  pitch rising-cage THT terminal block) places **`Pin 1 = FORCE_LO`** and
  **`Pin 2 = CHASSIS_GND`** (`J2-3, J3-3, J4-3` outer bayonet shells) with its
  wire-entry mouths facing **`-X_pcb`** (inward toward the `2602B`'s center
  Low-Noise Chassis Ground banana jack on both channels) and `>= 1.50 mm`
  `42 Vpk` copper isolation across **100% of all four layers with zero DRC
  rule-area waivers**:
  - **Default bridged `LO = SHD` mode.** Bridge `J5` `1` (`LO`) ↔ `2` (`SHD`)
    using a **Phoenix `EBP 2-5` (`1733169`)** 2-pole insertion comb bridge or a
    short `18–22 AWG` U-jumper wire (with optional chassis lead to the rear
    Low-Noise Chassis Ground jack clamped alongside).
  - **Floating LO (up to `42 Vpk` LO-to-chassis).** Loosen both top-accessible
    `J5` screws and remove the `-X` bridge, bonding `CHASSIS_GND` via outer triax
    braid to the grounded Faraday bulkhead or via a dedicated chassis lead on
    `J5` pin 2 (`SHD`). Verify `LO`-to-chassis isolation with power off before use.
- **Enclosure status.** The earlier 4-piece 3D-printable clamshell STLs were
  drawn around the superseded `62.0 × 35.6 mm` `1825750` outline and no longer
  fit either the `60.0 × 21.5 mm` PCB or the `2602B` rear bezel; they have been
  removed from `scripts/smu_triax_pcb.py` and `board/fab/smu_triax/`. Designing a
  replacement case is deferred as separate work after a physical fit check on
  the instrument.

### Antifuse, charge-pump, and current-ADC bias/monitor header (`J11`)

Seventeen assigned analog, bias, and status nets (`VDDH_I`–`VDDH_III`, `VCLAMP`,
`IREF`, `PLG_I`, `VSS_ANALOG`, `LEG_VDD`, `VDDL`, `BLG_I_MON`, `BLG_II`,
`PLG_II`, `BLG_III`, `PLG_III`, `PUMP_PGOOD`, `ADC_VBIAS`, `ADC_IN`) route to
their own 0.1" header pins on `J11` (`2 × 18`, pins `1 to 33 odd`, `35` open)
with a ground pin opposite (and zero duplicate test-point rings alongside `J11`),
with no on-board regulator, not on a program relay path, and not on the guarded
bus. Because `src/chip_top.sv` instantiates `VDDH_I`–`VDDH_III` (`hv_PAD[1..3]`)
and `BLG_I_MON`, `BLG_II`, `BLG_III` (`hv_PAD[6..8]`) on un-clamped
`gf180mcu_ws_ip__bare_hv_pad` bond pads (zero positive-strike on-die ESD clamp),
the board inserts **`100 Ω` series protection resistors (`R87`–`R89`) + `18 V`
bidirectional `SD18C` ESD clamps (`D38`–`D40`)** on `VDDH_I_H`–`VDDH_III_H` and
**`1 kΩ` series protection resistors (`R90, R92, R94`) + desolderable `0603` `0 Ω`
links (`R91, R93, R95`) + `18 V` `SD18C` ESD clamps (`D41`–`D43`)** on
`BLG_I_MON_H`, `BLG_II_H`, `BLG_III_H` (unlinkable if sub-nA direct bit-line
leakage metrology is desired). Together with `VPP`, `PUMP_OUT`, and `VPROG`, all
9 bare above-`3.3 V` silicon pads carry dedicated PCB ESD protection. `IREF` and
`VCLAMP` (which already carry standard on-die `asig_5p0` ESD clamps) also carry
parallel 50 Ω SMA jacks `J35` and `J36` (parameterized by `ANALOG_COAX_NETS` in
`scripts/board_schematic.py`, which also covers `I_IN_EXT` if reassigned).

The antifuse records describe three program candidates (near 8 V, near 15–16 V,
and a negative-plate option). None exceeds the 20 V provisional maximum, so
these bias rails sit on `J11` with standard `0.20 mm` clearances; if any rail is
operated above 5 V or negative on the bench, keep 3.3 V digital jumper wiring
separate from `J11`.

### Headers

Two-row 0.1" headers with a ground pin opposite each signal pin.

| Header | Signals | Pins |
|---|---|---|
| `J8` (`2 × 16`, **DNP**) | unpopulated logic-analyzer probe footprint for the 13 control lines after their 100 Ω series resistors | 1 to 25 odd; 27, 29, 31 open |
| `J11` (`2 × 18`) | the 17 antifuse, charge-pump status, and current-ADC nets | 1 to 33 odd; 35 open |
| `J2` (`1 × 2` THT) | Faraday enclosure lid sense (`Pin 1 = LID_SW_H`, `Pin 2 = GND`) | 1 × 2 |
| `J19` (`1 × 2` THT) | Enclosure interlock contact in series with the K1/K2 coil supply (`Pin 1 = 5V_RAIL`, `Pin 2 = HV_COIL_5V`) | 1 × 2 |
| `J3`–`J7` (`1 × 2` THT) | `0.1"` (`2.54 mm`) convenience through-hole headers for `VPP`, `VPROG`, `PUMP_OUT` (parallel with `50 Ω` SMAs `J32`–`J34`), `Bench_6-12V`, and `Bench_die_supply` | 1 × 2 each |
| `J12` (`1 × 5` THT) | `0.1"` (`2.54 mm`) STM32 SWD programming header (`1=3V3, 2=SWCLK, 3=GND, 4=SWDIO, 5=NRST`, matching `cal_cob` `J2`) | 1 × 5 |

**Spares: 14 unassigned pads (`13 + 17 + 14 = 44`).** Out of the 44 non-guarded,
non-program signal pins on `J1`, the pin map assigns 13 digital control lines
(`J8`) and 17 analog/antifuse/ADC lines (`J11`), leaving 14 unassigned pads
(`6, 34, 44, 45, 48–51, 54–59`) labelled `SPARE_P<n>` by mezzanine pin number
and left unrouted at `J1` (`0` extra stub capacitance or unused header clutter).
All standalone single-pin test points (`TP1`–`TP12`) have been eliminated; bench
probing uses the `0.1"` through-hole headers (`J3`–`J7`, `J11`, `JP1`–`JP7`) and
the parallel `50 Ω` SMA jacks (`J30`–`J36`).

## Leakage budget

The board path is the mezzanine receptacle, the board surface and the triaxial
connector. The COB's plug and PCB are in series with it and are not ours to
change.

| Contribution | Owner | Value |
|---|---|---|
| Board surface and triaxial connector | this board | **Not yet measured.** Target: at most a tenth of the smallest current to resolve, which the blocks have not published. Measure per line with the COB unplugged; a source-measure unit on each triaxial connector then reads the board's own floor |
| Mezzanine plug and receptacle | wafer.space parts | not characterised by us; part of the floor measured with the COB fitted |
| COB PCB | wafer.space | same |
| TVS diode on `VPP` and on `PUMP_OUT` | this board | **Not stated.** The data sheet of the bought part gives its leakage at 18 V; the part named (`SMAJ18A`) has not been confirmed. Constraint: it loads `VPP` through the 10 kΩ series resistor, and `PUMP_OUT`, whose pump is rated for 250 µA, through its own 10 kΩ series resistor; it must be small against both. Neither diode is on the guarded bus |

The die pads behind these nets have their own leakage, measured picoamps to
nanoamps in the antifuse record's unpowered simulation; that is the die, not
this budget.

## Open items and the assumption used

`requirements.md` open items 1, 2 and 5 and questions Q1–Q4 are unanswered; the
outreach is marked not sent. Nothing below states an answer wafer.space has not
given.

| Item | Assumption in this schematic | What depends on it |
|---|---|---|
| 1 / Q1: bonding of the bare `VPP` and `PUMP_OUT` pads | The pads are bonded like any other; the board protects them with the TVS, the shorting relays and the 10 kΩ resistor. If they are not bonded, `VPP` and `PUMP_OUT` are dead nets | die, before the GDS submission |
| 2: I/O voltage | **3.3 V.** The die supply is 3.3 V by default, the translators are bridged, the pull-ups go to `DVDD` | every control line; the SET link and the bridge or translator per line |
| 5 / Q4: temperature range | A temperature-sensor position only, `LM75B`, whose own range is −55 to 125 °C; connectors and board material are the standard ones | part choice for #20 once the range is known |
| Q2: connector voltage rating | 20 V provisional, set by the 16 V `VPP` maximum plus margin | the `VPP` path and the layout clearances |
| Q3: COB trace spacing at the program voltage | Not the board's to set; noted for the layout | program-pin neighbours, reported by the pin map |
| Maximum program voltage, series resistor, current limit for `VPP` | 16 V, 10 kΩ and the source's compliance: the antifuse record's placeholders | `VPP` path |
| Smallest current to resolve | Not published; the leakage target is therefore open | guarded bus floor |
| Supply currents | Not published; 500 mA and the 0.082 Ω shunt are provisional | die supply, current monitor |

## ERC

`kicad-cli sch erc` reports 0 errors and 0 warnings on the committed
schematic; `build/board-erc.rpt` is that report. KiCad lists five checks it is
configured not to run. One is this project's setting, in `board.kicad_pro`:

- **Label connected to only one pin** is set to ignore. By construction every
  label in a label-per-pin schematic sits on a wire with exactly one pin. The
  netlist check covers what the ERC check would have found: it fails if any net
  joins fewer than two pins.

The other four are KiCad 10's defaults and are not changed: a global label
that appears once, four wires meeting at a point, SPICE models, and footprint
filters. The first is again covered by the netlist check's no-dangling-net
rule.

## Handling: mating and unmating the COB

`requirements.md` "ESD protection", item 4. Once a die is on its COB assembly
the only exposed contacts are the mezzanine pins, and `VPP` and `PUMP_OUT` are
bare pads with no clamp on the die. Before mating a Run 3 COB, check its
printed corner against the recorded [Run 3 orientation check](#high-voltage-clearances-and-pending-items).
The `COB 1` mark follows the Run 2 artwork.

1. Disconnect every bench source from `J3`–`J5` and their parallel SMA jacks
   `J32`–`J34` first. The relays open the source inputs when off, but a cable
   left plugged in carries its charge to the connector.
2. Mate and unmate the COB only with the board **unpowered**. Check that the
   5 V rail is down; with the board off the three relays are at rest, which
   shorts `VPP`, `VPROG` and `PUMP_OUT` to ground.
3. Work on a grounded mat with a wrist strap.
4. Power the board only after the COB is seated; power it down before
   unmating it.
5. The same discipline applies to bare dies on a probe station.

## Libraries

- `lib/Connector_Mezzanine.pretty` and the mezzanine symbol are wafer.space's,
  Apache-2.0, taken at `8572b309f1fe` with the changes listed under "The
  mezzanine".
- The standard symbols in `lib/board.kicad_sym` are copies from the KiCad 10.0.8
  libraries, CC BY-SA 4.0, so the project generates without a KiCad
  installation. `INA228`, `LM75B`, `LMR16006YQ5` and `TLV9062xD` are copies of
  the base symbols KiCad derives them from, renamed; the INA228 pinout was
  checked against its data sheet.
- `lib/board.pretty`: `Triax_Trompeter_CBJ70`, `Triax_Bulkhead_BJ78`, and
  `Phoenix_MSTBV_2.5_8-G-5.08_1758076` follow official Cinch/Trompeter
  `CBJ70`/`BJ78` (`D3` cutout) and Phoenix Contact `1758076` mechanical
  dimensions (with `Phoenix_ICV_2.5_8-GF-5.08_1825750`, `Lug_Chassis_M3_4mm`,
  and `Teensy_4_1_Socket` retained in the library for archival compatibility).
- `lib/3dmodels/*.wrl`: deterministic multi-material VRML 2.0 3D models (`66`
  models) for every populated and DNP component footprint across
  `board.kicad_pcb`, `smu_triax.kicad_pcb`, `cal_cob.kicad_pcb`, and the `BJ78`
  bulkhead assembly
  (including the `STM32G431RBT6` `LQFP-64` MCU, vertical THT `USB Type-A` receptacle, `3225` quartz
  crystal, `70DS`/`70DP` mezzanine connectors, `CBJ70` 3-lug TRB vertical THT PCB
  jacks, `BJ78` passive female-to-female 3-lug triaxial bulkhead passthroughs,
  Phoenix `1758076` vertical rear pin header and archived `1825750`/`1825378` pair, `Amphenol` THT Virgin-PTFE Gold SMAs,
  `RY612005` SPDT relays, `0.1"` through-hole
  headers and shunted `2.54 mm` jumpers, and leaded/leadless ICs and passives), generated by
  `python3 scripts/board_3dmodels.py --write` (and verified in CI via
  `python3 scripts/board_3dmodels.py --check`).

## PCB layout, stack-up, DRC and fabrication outputs

### 4-layer stack-up (`240.0 × 180.0 mm`, `1.6 mm` nominal, ENIG)

`board.kicad_pcb` encodes a standard 4-layer FR-4 stack-up (`εr = 4.5`,
`tan δ = 0.02`) with Electroless Nickel Immersion Gold (ENIG) surface finish so
the exposed guard copper around the low-current bus does not oxidize:

| Layer | Material | Thickness | Role |
|---|---|---|---|
| `F.SilkS` | White legend | — | Reference designators and pin-1 markers (omitted over the guarded bus corridor) |
| `F.Mask` | Green LPI solder mask | `0.010 mm` | Covers the solid `F.Cu` `SHIELD_*` tunnel roofs across the trunk, opening **only** at the 9 `J1` entry guard collars (`Y = 65.1..67.6 mm`) and the 9 `CBJ70` `Pad 1`/`Pad 2` bare-ENIG guard collars (`Y = 13.5..19.5 mm`), plus `3.0 mm` circular openings around `FID1`–`FID4` |
| `F.Cu` | Copper (1 oz) | `0.035 mm` | All components, `0.40 mm`-pitch mezzanine (`J1`) fan-out, solid `1.56 / 1.96 mm` `SHIELD_*` top tunnel roofs + bare-ENIG entry/CBJ70 guard collars, grounded HV/guard screen trace, local escapes |
| Dielectric 1 | FR-4 prepreg | `0.200 mm` | Outer prepreg (`0.20 mm`) between `F.Cu` roof and buried `In1.Cu` guarded signals |
| `In1.Cu` | Copper (0.5 oz) | `0.0175 mm` | Continuous `GND` reference plane everywhere **except** inside `GUARD_KEEPOUT_POLY`, where the 9 buried guarded signals (`F1`–`F4`, `S1`–`S4`, `GUARD`) run flanked on both left and right by `SHIELD_*` coaxial sidewalls |
| Dielectric 2 | FR-4 core | `1.065 mm` | Central core between `In1.Cu` and `In2.Cu` |
| `In2.Cu` | Copper (0.5 oz) | `0.0175 mm` | Inner orthogonal routing and power distribution outside `GUARD_KEEPOUT_POLY`, plus solid `1.56 / 1.96 mm` `SHIELD_*` bottom tunnel floors inside `GUARD_KEEPOUT_POLY` |
| Dielectric 3 | FR-4 prepreg | `0.200 mm` | Outer prepreg between `In2.Cu` and `B.Cu` |
| `B.Cu` | Copper (1 oz) | `0.035 mm` | Bottom orthogonal routing outside `GUARD_KEEPOUT_POLY`; **completely empty across the guarded trunk (`Y = 19.35..65.25 mm`)**, with local bare-ENIG `SHIELD_*` guard collars only around the 9 `J1` entry via barrels and `CBJ70` `Pad 1`/`Pad 2` |
| `B.Mask` | Green LPI solder mask | `0.010 mm` | Opened only at the 9 bottom `J1` entry via guard collars and `CBJ70` `Pad 1`/`Pad 2` guard collars |

Total thickness over copper and dielectrics is `1.590 mm` (`1.6 mm` nominal).
Manufacturing minimums in `board.kicad_pro` are within standard 4-layer pool
capabilities: `0.127 mm` minimum track width (`0.16 mm` used solely on the
`0.40 mm`-pitch `J1` escape stubs; `0.20–0.40 mm` elsewhere), `0.15 mm` minimum
clearance (`0.20 mm` on guarded `F.Cu`, `0.50 mm` on all HV nets), and
`0.60 / 0.30 mm` standard vias (`0.45 / 0.25 mm` minimum).

### Floorplan, guarded low-current bus, and opposite-edge HV separation

- **Mezzanine `J1` (`(116.0, 74.0)`, `0°`).** Centered slightly north of board
  mid-height, with the `LM75B` temperature-sensor footprint `U6` adjacent on the
  west (`(74.0, 77.5)`). In this orientation, pins 36–43 (`S4`–`S1`, `F4`–`F1`)
  occupy the east end of the north pad row (`Y = 72.46 mm`) with pin 35
  (`GUARD`) at the eastmost tip (`X = 122.80 mm`), and the high-voltage /
  program pins 11 (`VPP`), 19 (`VPROG`), and 20 (`PUMP_OUT`) sit on the south
  pad row (`Y = 75.54 mm`).
- **North edge — 3-layer buried stitched coaxial guarded bus (`J20`–`J28`).** The nine
  3-lug TRB vertical THT Virgin-PTFE triaxial PCB jacks `J20`–`J28`
  (`board:Triax_Trompeter_CBJ70`) occupy the north board edge at `Y = 16.5 mm`,
  `X = 89.0..217.0 mm` (`16.0 mm` pitch — giving `1.52 mm` clearance between adjacent
  `Ø14.48 mm` `Pomona 5223` / `PL75` bayonet plug collars — labeled on `F.SilkS`
  `J20-J28: CBJ70 3-LUG PTFE TRIAX (CENTER=BURIED IN1 SIG, INNER=3-LAYER COAX GUARD, OUTER=GND)`).
  Each of the nine low-current nets (`S1`, `F1`, `F2`, `S2`, `F3`, `S3`, `F4`,
  `S4`, `GUARD`) steps down from its `J1` SMD pad through a single dogboned entry
  via at `(121.2 + k * 2.20, 66.6)` (`0` VIPPO) onto **`In1.Cu`** and runs 100%
  buried straight into the plated THT barrel of `CBJ70` Center `Pad 1` (`0` via at
  `CBJ70`). Across the entire trunk (`Y = 19.35..65.25 mm`), each buried `In1.Cu`
  trace is enclosed on all four sides (`360°`) inside its own isolated
  `SHIELD_<net>` rectangular coaxial tunnel — solid `F.Cu` top roof (`0.20 mm`
  prepreg above), left & right `In1.Cu` sidewalls (`0.46 / 0.67 mm` lateral gap),
  solid `In2.Cu` bottom floor (`1.065 mm` core below), and dual-wall
  `0.48 / 0.25 mm` `SHIELD_<net>` stitching via fences every `~2.2 mm` along both
  sidewalls — while `B.Cu` stays completely empty across the trunk and local
  bare-ENIG open-mask guard collars (`F.Mask` + `B.Mask`) intercept surface
  leakage at the `J1` entry via and around `CBJ70` `Pad 1` → `Pad 2`. The four
  outer bayonet-shell legs (Pad 3 on `7.62 × 7.62 mm`) tie via north perimeter
  straps to `Y = 9.60 mm` `GND` vias inside `In1.Cu` `GND` outside
  `GUARD_KEEPOUT_POLY`.
- **South edge (opposite edge, `> 145 mm` away) — high-voltage program paths.**
  `0.1"` (`2.54 mm`) `1×02` vertical through-hole convenience headers `J3`
  (`VPP_SRC`), `J4` (`VPROG_SRC`), and `J5` (`PUMP_PROT`) sit along the south
  board edge at `Y = 167.0 mm` (`X = 74.0, 108.0, 142.0 mm`) with their parallel
  50 Ω SMA jacks `J32`–`J34` beside them at `Y = 167.0 mm` (`X = 89.0, 123.0,
  157.0 mm`) for real coaxial tests, and relays `K1`–`K3`, TVS diodes `D20`–`D21`,
  coil drivers `Q3`–`Q5`, and buffer `U5` grouped in the south program bay
  (`Y = 104..155 mm`). In compliance with `requirements.md` ("ESD protection",
  item 2), the two `10 kΩ` series protection resistors `R45` (`VPP`, 0805,
  `(102.5, 84.5)`) and `R50` (`PUMP_OUT`, 0603, `(124.5, 85.5)`) are placed
  directly south of `J1` so the unprotected die nets `VPP` and `PUMP_OUT` are
  short stubs on `F.Cu`, while every relay contact, TVS diode, divider, `0.1"`
  header, and SMA jack sits behind the `10 kΩ` limit. A continuous grounded `GND`
  screen trace on `F.Cu` at `Y = 74.0 mm` (`X = 106.0..119.0 mm`), stitched at
  both ends to `In1.Cu` `GND`, separates `J1`'s south HV row from its north row,
  and no HV copper exists north of `Y = 75.0 mm`.
- **West and East sectors — low-noise `STM32G431RBT6` controller, lid interlock, bring-up LEDs, digital control, power, and headers.**
  On-board `STM32G431RBT6` `U1` (`(27.0, 62.0)`), vertical THT USB Type-A receptacle `J18`
  (`(5.0, 55.5)`, the fixture's upstream connection to the host), and a
  zero-via `F.Cu` differential pair over unbroken `In1.Cu` `GND`, routed from
  `J18` through `USBLC6-2SC6` `U8` (`(14.0, 64.5)`) into `U1` pins `45`/`46`
  with `< 0.01 mm` skew and no T-stubs. The coupled sections target nominal
  `90 Ω` with `0.26 mm` traces and `0.20 mm` edge gap, assuming `0.200 mm`
  prepreg, `εr = 4.5`, and `35 µm` finished outer copper. The pair widens at the
  `J18` pad breakout and across `U8` (`X ≈ 10.3..17.8 mm` including the spacing
  transitions). At `U8` the `1.64 mm` edge gap extends over `5.83 mm`
  (`X = 11.27..17.10 mm`), with uncoupled differential impedance estimated at
  `~114 Ω` and propagation delay at `~36 ps`. Confirm the actual stackup
  before ordering using the [JLCPCB guide](../docs/board/jlcpcb-ordering.md#motherboard-usb-impedance).
  The sector also contains the `25.000 MHz` crystal `Y1` (`(27.0, 35.0)`),
  `0.1"` `1×05` THT SWD header `J12` (`(10.0, 89.0)`), Faraday lid interlock header
  `J2` plus the framed 11-LED `STATUS LEDS (OFF=DARK)` webcam bring-up column
  `D28`–`D30`, `D23`–`D26`, `D35`, `D31`, `D33`, `D27` (`X = 12.0 mm, Y = 128.0..158.0 mm`,
  `3.0 mm` vertical pitch with `5V, 3V3, VDIE, PWR, LID, CLK, SPI, PUMP, VPP, VPRG, FLT`
  `F.SilkS` labels and staggered dark-gate FETs `Q6`–`Q12`), 13-channel
  translator/bridge/`JP1`+`0 Ω`/ESD bank (`X = 43.5..59.5 mm`), DNP control probe
  header `J8` plus `CLK_H`/`RO_OUT_H` SMAs `J30`–`J31` (`South-West`), `0.1"` `1×02`
  THT bench power headers (`J6`–`J7`) and `LMR16006` + `AP2112K-3.3` (`U7`) +
  `LT3045` (`U3`) + `INA228` (`U4`) power chain (`East`, strictly south of
  `GUARD_KEEPOUT_POLY`), and analog bias header `J11` + `R87`–`R95`/`D38`–`D43`
  bare-HV ESD bank + `IREF`/`VCLAMP` SMAs `J35`–`J36` (`South-East`).
- **Four-corner M3 mounting holes (`H1`–`H4`), `16.4 mm` Subble silicone-foot
  landing zones, and global SMT optical fiducials (`FID1`–`FID4`).**
  - `H1` (`(9.5, 9.5)`), `H2` (`(230.5, 9.5)`), `H3` (`(9.5, 170.5)`), and `H4`
    (`(230.5, 170.5)`) place standard M3 non-plated `3.2 mm` mounting holes
    (`MountingHole:MountingHole_3.2mm_M3`, `221.0 × 161.0 mm` bolt rectangle)
    with `7.1 mm` diameter 4-layer screw-head copper keepouts. Each corner is
    surrounded by a **`16.4 mm` (`0.65"`, ≥ `16.0 mm`) circular flat bottom
    landing zone** marked on `B.SilkS` and protected by a `16.4 mm` `B.Cu`/via
    keepout (`0` vias, `0` protruding through-hole pins, `0` bottom SMD parts,
    and `0` `B.Cu` tracks inside the circle) so **`0.6"` (`15.2 mm`) Subble
    adhesive silicone hemisphere feet** bond completely flat without rocking.
  - `FID1` (`(22.5, 5.5)`), `FID2` (`(234.5, 22.5)`), `FID3` (`(19.5, 174.5)`),
    and `FID4` (`(220.5, 174.5)`) place IPC-7351 global SMT optical fiducials
    (`Fiducial:Fiducial_1mm_Mask3mm`: `1.0 mm` bare ENIG `F.Cu` dot, `3.0 mm`
    `F.Mask` opening, no paste, `3.7 mm` 4-layer copper/plane keepout so
    pick-and-place cameras see high-contrast gold on translucent FR-4). `FID1`
    is intentionally offset `+3.0 mm` in `X` (`22.5 mm` vs `19.5 mm`) so
    automated vision immediately detects `180°` board rotation; `FID1`–`FID4`
    are emitted in `fab/board-pos.csv` and excluded from `fab/board-bom.csv`.

### High-voltage clearances and pending items

IPC-2221B Table 6-1 minimum conductor spacings for `16–30 V` peak (`20 V`
provisional maximum):

| IPC-2221B category | Minimum at `16–30 V` | Enforced on `board.kicad_pcb` (`board.kicad_dru`) |
|---|---|---|
| B1 — Internal conductors | `0.05 mm` | **`0.50 mm`** (`10×` margin) |
| B2 — External conductors, uncoated (`< 3050 m`) | `0.10 mm` | **`0.50 mm`** (`5×` margin) |
| B4 — External conductors, polymer coated (solder mask) | `0.05 mm` | **`0.50 mm`** (`10×` margin) |
| A6 — External component leads / terminations, uncoated | `0.25 mm` | **`0.50 mm`** (`2×` margin) everywhere outside `J1`'s fixed `0.40 mm`-pitch pad row |

`board.kicad_dru` enforces `(constraint clearance (min 0.50mm))` across all nine
program-path nets (`VPP`, `VPP_PROT`, `VPP_SRC`, `PUMP_OUT`, `PUMP_PROT`,
`PUMP_DIV_IN`, `VPROG`, `VPROG_SRC`, `VPROG_R`) everywhere outside the
`J1_FANOUT_RULE_BOX` (`105.5..126.0 × 69.0..89.2 mm`) immediately surrounding
the `0.40 mm`-pitch mezzanine receptacle `J1`.

Items that remain **pending** external answers or block records before hardware
release:

1. **Fixed `0.20 mm` pad-to-pad gap at `J1` (`0.40 mm` pitch, `0.20 mm` pad
   width) — pending wafer.space Q2 and Q3.** At `J1` itself, the geometry of the
   `HC-PBB40C-70DS-0.4V` receptacle fixes adjacent pad edge-to-edge spacing at
   `0.20 mm` (which satisfies IPC-2221B B2 `0.10 mm` and B4 `0.05 mm` for
   `20 V`, and lies `0.05 mm` below uncoated-lead category A6 `0.25 mm`).
   Whether `20 V` is permissible on the mated connector and COB traces remains
   gated on **Q2** (mezzanine voltage rating) and **Q3** (COB trace spacing).
   Immediately upon exiting `J1`'s south row, `VPP`, `VPROG`, and `PUMP_OUT`
   widen to `≥ 0.50 mm` clearance.
2. **Run 3 mezzanine orientation — hold the motherboard PCB and BOM order.**
   Before ordering, record a Run 3 production drawing, wafer.space confirmation,
   or an unpowered check of a production COB that identifies its printed corner
   and shows which orientation connects COB pin *n* to `J1` pin 71 − *n*
   (COB pin 1 to `J1` pin 70). If the `COB 1` silkscreen disagrees, correct
   the mark and fabrication files before release.
3. **TOJOIN `MS4345-C` (`P/N: 60.06.050.0075`) rear baffle dimensions —
   RESOLVED & fit-checked via 3D-printed gauge.** `scripts/bulkhead_plate.py`
   emits the calipered `144.0 × 57.0 × 1.6 mm` (`143.90 × 57.01 mm`) 12-hole
   bare/clear-chromate conductive aluminum bulkhead plate (`33.25 × 24.00 mm`
   pitch, `110.0 × 25.0 mm` interior aperture keep-in). The gauge print verified
   the outline, interior raised rim, and screw alignment against the enclosure
   slot and factory plate. Optional `10 × 1 mm` Ni/Cu fabric-over-foam EMI gasket
   tape (`Würth 3021001`) can be applied along the interior perimeter flange.
4. **Antifuse `VDDH_I`–`VDDH_III`, `VCLAMP`, `IREF` voltage levels and `VPP`
   polarity/max — pending antifuse block record.** Currently routed to `J11`
   with standard `0.20 mm` clearances; if any of `VDDH_I`–`VDDH_III` exceeds
   `5 V` or goes negative, add it to `HV_ALL_NETS` in `scripts/board_pcb.py` and
   separate it from `3.3 V` bench headers.
5. **TVS diode (`SMAJ18A`) reverse leakage and bare HV pad bonding — pending
   bench measurement and wafer.space Q1.** Confirm reverse leakage of the
   purchased `D20`/`D21` lot at `16–18 V` against the `PUMP_OUT` (`250 µA`)
   budget before populating, and confirm **Q1** (bonding of bare `VPP` and
   `PUMP_OUT` pads on the COB).
6. **Operating temperature range (`requirements.md` open item 5 / Q4).** The
   4-layer stack-up specifies standard Tg FR-4 and standard connectors for room-
   temperature bench bring-up, with `U6` (`LM75B`) placed adjacent to `J1`; if
   chamber testing beyond standard FR-4 / relay ratings is required, substitute
   high-Tg FR-4 (`Tg ≥ 170 °C`) and temperature-rated connectors before fab.

### DRC and schematic-to-PCB netlist round-trip parity

- **`kicad-cli pcb drc --format report --severity-all --exit-code-violations`**
  writes `fab/board-drc.rpt` with **`0` DRC violations, `0` warnings, `0`
  unconnected items, and `0` footprint errors** (both on the committed zones and
  under `--refill-zones`).
- **Netlist round-trip parity (`build/board.net` ↔ `board.kicad_pcb` ↔
  `fab/board.d356`).** Re-exporting the routed PCB's physical copper netlist via
  `kicad-cli pcb export ipcd356` (`fab/board.d356`) and checking 3D copper
  continuity in `tests/test_board_pcb.py` confirms `100 %` pad-for-pad parity
  with `build/board.net`: `0` unrouted nets, `0` shorted/merged nets, and `0`
  added or lost nets across all 234 electrical components (`220` fitted + `14`
  DNP; `242` total PCB footprints) and 215 nets.
- **Expected `--schematic-parity` findings.** KiCad reports the eight
  board-only footprints (`FID1`–`FID4` and `H1`–`H4`) and the `J1`
  `net_conflict` for pin `MP`. As documented under "The mezzanine" above,
  wafer.space's upstream symbol defines a grounded `MP` pin absent from the
  physical HCTL `70DS` receptacle footprint.

## Single-Sided Upside-Down Surrogate Silicon Metrology Mezzanine (`cal_cob.kicad_pcb`, `66.0 × 57.0 mm`)

`scripts/cal_cob_pcb.py` deterministically generates the 4-layer `1.6 mm` ENIG
`66.0 × 57.0 mm` **True `100%` Single-Sided (`31/31` `F.Cu` SMD, `Top`-Only JLCPCB PCBA) Upside-Down Surrogate Silicon Metrology Mezzanine (`cal_cob` v2)** so
the entire mated bench chain (`SMU / LCR / Pulser / Counter` →
bare-metal `BJ78` bulkhead plate → `board.kicad_pcb` → `4.0 mm` `70DS/70DP` mezzanine → active 4-CS
SPI protocol + zero-hot-switching DUT sweeps) can be assembled on a single SMD board side and qualified
end-to-end before silicon arrives:

- **True `100%` single-sided `F.Cu` SMD layout (`31/31` SMD parts on `F.Cu`, `0` SMD on `B.Cu`) + upside-down `Ry(180°)` `SO(3)` mating & mechanical
  Z-clearance proof.** Mounts
  `Connector_Mezzanine:CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02` (LCSC
  `C19089236`) on **`F.Cu` (`Top`)** at `(34.50, 50.50, 180°)` alongside the other SMT parts
  (`31/31` turnkey rows in `cal_cob-jlcpcb-cpl.csv` on `Top`, `0` `Bottom` PCBA parts, including the standards `R1, R31–R34, R5, C5`). When flipped upside down
  (`Ry(180°)` so `cal_cob` `F.Cu` faces `-Z` onto `board` `F.Cu` at the `4.00 mm` `C19089322` `J1` stack height),
  `cal_cob` spans `X = [84.50 .. 150.50] mm, Y = [23.50 .. 80.50] mm` directly inside `board.kicad_pcb`'s
  `cal_cob_mating_keepout` zone (`0` motherboard components inside the footprint shadow, framed by 4 `F.SilkS`
  Poka-Yoke corner alignment brackets). All `F.Cu` packages (`<= 1.35 mm`) clear the motherboard by `>= 2.65 mm` nominal, and the solder tails of the `B.Cu`-inserted THT headers `J2`–`J6` (`<= 1.40 mm` protrusion) by `+2.60 mm` nominal (`+2.45 mm` min-stack). Those headers face straight up (`+Z`) into open air.
  `tests/test_cal_cob_pcb.py` and `scripts/audit_board_prefab_safety.py` prove under the exact 3D `SO(3)` upside-down mating
  rotation (`det = +1`, zero reflection) against `board.kicad_pcb` and KiCad's
  exported `cal_cob.d356` / `board.d356` netlists that every COB pin `71 − n`
  aligns to `< 1 µm` with motherboard `J1` pin `n`, matches its exact net, and
  satisfies `≥ 0.50 mm` different-net via drill-to-drill spacing with zero
  via-in-pad on SMD pads.
- **Active 4-CS SPI surrogate MCU (`U1`, `STM32G031G8U6`, LCSC `C432211`) &
  portable C++17 firmware (`firmware/cal_cob/`):**
  - Powered from `DVDD` (`3.3 V`) with standard `0.1"` (`2.54 mm`) `1×05` vertical
    through-hole SWD programming header `J2` (`PinHeader_1x05_P2.54mm_Vertical`,
    `SWD_1x05_THT`, inserted from `B.Cu` at `(63.25, 50.66)` so when `cal_cob` is mated upside down its `8.6 mm` SWD pins point **straight up (`+Z`)** for live ST-Link debugging; identical pinout to `board` `J12`) and one `0603` SPI-activity bring-up
    LED (`D1` `GREEN_SPI` on `F.Cu` at `(62.15, 7.90)` over a copper-free translucent FR-4 optical aperture and `1.0 × 1.0 mm` `B.Mask` glow window so flashes remain visible from above while mated; cathode on `PB8`: firmware drives `PB8` low for 20 ms
    after each SPI frame and holds it high, 0 V across the LED, whenever `MEAS_EN`
    is set, so it is dark during every `< 20 fA` measurement). A committed
    selection asserts `READY = 1` after `2.5 ms`; it has no effect on the analog standards.
  - Implements the four digital-spine chip-selects on `U1` (`SPI_MISO` tri-stated
    whenever all `CS_N_*` lines are high): `CS_N_SEL` (`SEL0`/`SEL1` `ADDR[9:0]`,
    `MEAS_EN`, `RO_EN`, `RO_READ`), `CS_N_AUX` (`0x22 = 'W'`, `0x23 = 0xC2`
    `SLOT_ID`, `0x20`/`0x21` `SEL` readback, `0x00`–`0x08` gated `freq_counter`,
    `0x30` programmable `CLK / 2^N` `RO_OUT` divider, and `0x6F`/`0x70`–`0x7F`
    live FIPS 180-4 `SHA-256("abc")` KAT), plus `CS_N_AF` (`0x00 = 0xAF`) and
    `CS_N_EF` (`0x00 = 0xEF`) non-destructive shadow banks. The RF select ends at J1 pin 67.
    Qualification exercises SEL, AUX, AF and EF.
  - `make -C firmware native` builds `firmware/cal_cob/build/native/libcal_cob_fw.so`,
    which `wsboard.safety.CalCobCouponDieInterface` loads directly via `ctypes`.
- **Guarded metrology bay with hand-fitted jumpers (`J3`–`J6`, `F1`–`F4`, `S1`–`S4`, `GUARD`):** a 4-layer
  stitched bare-ENIG `GUARD` ring surrounds every standard, with no `In1.Cu` ground plane underneath.
  - **Permanent standards, no switch or jumper in the path:** `S4`, `F3` and `S3` are open pads (`S4` is the
    `< 20 fA` system leakage floor), `F4 → C5` (`10.0 pF ±1%` KEMET `CBR06C100F5GAC`) `→ GND`,
    `F1 → R1, R31…R34` (five `10 GΩ ±10%` TE `RH73X2B10GKTN` in series, `50 GΩ`) `→ GND` (`20 pA @ 1.0 V`, `1 pA @ 50 mV`), and
    `F2 → R5` (`1.00 GΩ ±1%` Vishay `CRHV2010AF1G00FKE1`) `→ GND` (`1.00 nA @ 1.0 V`). JLCPCB fits all of them.
    The `50 GΩ` is wide-tolerance, so measure each board once and compare it with its own value. Other copper is
    at least `2.2 mm` from the middle nodes on every layer, except the first, which is `0.83 mm` from `GUARD`.
  - **Jumper boxes on `F1`/`S1`/`F2`/`S2`:** each box is a `2×04` `0.1"` header on the face that points up when
    mated. **Four shunts of one color in one box select one standard; never fit two boxes at once.**

    | Box | Shunts | Standard |
    | :--- | :--- | :--- |
    | none | none | only `R1` on `F1` and `R5` on `F2` |
    | `J3` `SHORT` | red | 4-wire solid-copper `KELVIN_STAR` short |
    | `J4` `1K` | yellow | `F1 → R2 (22 Ω) → S1 → R3 (1.000 kΩ ±0.05 %, C1863024) → S2 → R4 (22 Ω) → F2` |
    | `J5` `100PF` | blue | `F1`/`S1 → C4` (`100.0 pF ±1 %`, `C513648`) `→ F2`/`S2` |
    | `J6` `NMOS` | green | `Q1` (`BSS138`, `C52895`): drain `F1`/`S1`, gate `F2`/`S2`, source `GND` |

  - **Nothing on the board senses the shunts.** The operator checks them by eye at each step; see the
    [test plan](../host/README.md#cal_cob-jumper-test-plan). The SMU cables stay put: `smua` drives
    `F1`/`S1` and `smub` drives `F2`/`S2` in every step except the `2636B`-only `S4`/`F4` leakage step.
  - Shunts must be `0.1"` (`2.54 mm`) pitch. Four each of red, yellow, blue and green cover one board.
- **HV, supply & analog-SMA qualification loads:** `R6` (`100 kΩ` 0805 on
  `VPP → GND`), `R7` (`220 Ω` 1206 on `VPROG → GND`), `R8` (`100 kΩ` `DVDD →
  PUMP_OUT`), `R9` (`3.3 kΩ` `0.1 %` on `DVDD → GND`), `R13` (`10.0 kΩ` `0.1 %`
  on `VDD → GND`), `R14`/`R15`/`R16` (`10.0 kΩ` / `20.0 kΩ` / `49.9 kΩ` `0.1 %`
  pin-unique cold-screen signatures on `VDDH_I`–`VDDH_III`), `R17` (`100.0 kΩ`
  `0.1 %` on `IREF`), `R18` (`10.00 kΩ` `0.1 %` on `VCLAMP`), plus three
  asymmetric `F.Cu` optical fiducials `FID1`–`FID3`.
