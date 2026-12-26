# JLCPCB 4-Layer Ordering, DRC Signoff & Parts Procurement Guide

This document summarizes the 4-layer `1.6 mm` ENIG fabrication settings, KiCad 10 `--severity-all` DRC and `kicad-tools` (`kct`) manufacturing checks, turnkey SMT assembly exports, CNC / laser-cut bare-metal bulkhead plate fabrication, and live LCSC vs. external distributor procurement tables for all three Run 3 test-fixture PCBs ([`board/board.kicad_pcb`](../../board/board.kicad_pcb), [`board/smu_triax.kicad_pcb`](../../board/smu_triax.kicad_pcb), and [`board/cal_cob.kicad_pcb`](../../board/cal_cob.kicad_pcb)) plus the conductive aluminum bulkhead plate ([`board/fab/bulkhead/bulkhead-plate.dxf`](../../board/fab/bulkhead/bulkhead-plate.dxf)).

> **`smu_triax` fit-check note:** `board/smu_triax.kicad_pcb` (`60.0 × 21.5 mm`, single-row `B.Cu` Phoenix `1758076`
> header, `+Y` edge `4.20 mm` past the pin row, inward `LO`-wing `J5`, `10` bare boards) is cleared to order, but
> clearances to the `2602B` plastic rear frame, mains cord, and `DIGITAL I/O` connector rest on rear-panel photographs;
> physical fit remains unproven until tried on the instrument (and enclosure redesign waits on that fit check).

One dual-channel Keithley `2602B` uses two adapters from the 10-board lot, one per channel.

The other planned quantities cover two benches: **5 bare `board` and `cal_cob` PCBs each + 4 bare-metal bulkhead plates** (**2 populated bench test motherboards + 4 metal Faraday bulkhead plates**, **2–4 Keithley `2600B` rear triax adapters**, **3 populated calibration COBs**, and bench spares).

---

## 1. JLCPCB 4-Layer (`1.6 mm` ENIG) & Sheet-Metal DRC / DFM Signoff — Zero VIPPO Required

All three PCBs use **standard tented vias (`0` via-in-pad across every SMD component lead, 2-terminal passive, and exposed thermal pad)**, eliminating the **Epoxy Filled & Capped Vias (VIPPO)** surcharge and 1–2 day extra fab lead time while preventing reflow solder-paste wicking (`smu_triax` contains **`0` SMT components** and orders as a bare PCB with zero PCBA fee, and `bulkhead` is a CNC/laser-cut conductive aluminum plate with zero PCB cost):

| Assembly | Dimensions | KiCad 10 DRC / ERC & `kct` findings | Min Track / Diff-Net Gap | Vias (`pad / drill`) | Mechanical / `J1` Feature | Fabrication & Ordering Settings |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Main Test Motherboard**<br/>[`board/board.kicad_pcb`](../../board/board.kicad_pcb) | `240.0 × 180.0 mm` | **PASS** (`0` DRC, `0` unconn, `0` ERC, **`0` `via_in_pad`**, min SMD mask dam `0.175 mm >= 0.150 mm`, min drill-to-pad `0.325 mm >= 0.250 mm`) | `0.140 mm` / `>= 0.150 mm` *(4L min `0.090 mm`)* | `0.48/0.25 mm`, `0.50/0.25 mm`, `0.60/0.30 mm` *(min drill `0.15 mm`)* | **`4.0 mm`** `J1` (`C19089322`) + `0`-component upside-down `cal_cob` keepout; **`0.200 mm`** `J1` mask dam; 3-layer buried `In1.Cu` coaxial guard tunnels | **4 Layers · `1.6 mm` FR-4 · [Confirm USB stackup](#motherboard-usb-impedance) · Surface Finish: `ENIG (1U")` · Via Covering: `Tented` (NO VIPPO needed!)** · **Hold the motherboard PCB and BOM order until the [Run 3 COB orientation check](../../board/README.md#high-voltage-clearances-and-pending-items) is recorded.** After release, upload [`board/fab/gerbers/`](../../board/fab/gerbers/) + drills + [`board-jlcpcb-bom.csv`](../../board/fab/board-jlcpcb-bom.csv) + [`board-jlcpcb-cpl.csv`](../../board/fab/board-jlcpcb-cpl.csv); `J20`–`J28` (`CBJ70` 3-lug TRB THT jacks) are hand-soldered post-clean. |
| **2. Bare-Metal Faraday Triaxial Bulkhead Plate**<br/>[`board/fab/bulkhead/bulkhead-plate.dxf`](../../board/fab/bulkhead/bulkhead-plate.dxf) | `144.0 × 57.0 × 1.6 mm` *(`TOJOIN MS4345-C` `60.06.050.0075` 12-hole slot; `2` plates/box, fit-verified)* | **PASS** (`18` closed metric R12 DXF cut loops, ASME Y14.5-2018 GD&T: `12 × Ø3.40 +0.10/-0.05 mm` M3 holes `⌖ Ø0.15(M) | A | B | C`, `5 × D3` cutouts `⌖ Ø0.20(M) | A | B | C`, `Y = 11.20 mm` etched label clear of holes, watertight STL) | Solid `1.6 mm` `5052-H32` / `6061-T6` Al | — | `5 ×` centered `D3` (`Ø12.85 +0.13/-0.05 mm`, `+5.54 +0.10/-0.03 mm` flat) `BJ78` cutouts | **Sheet-Metal Laser / Waterjet / CNC (`1.5–2.0 mm` / `0.063"` `5052-H32` or `6061-T6` Aluminum · Bare Mill Finish or Clear Chromate `MIL-DTL-5541 Type II Class 3` — DO NOT ANODIZE, `4–5` pcs)** via SendCutSend / OSH Cut / JLCPCB CNC / Xometry — upload [`bulkhead-plate.dxf`](../../board/fab/bulkhead/bulkhead-plate.dxf) ([`bulkhead-plate.svg`](../../board/fab/bulkhead/bulkhead-plate.svg) ASME Y14.5 GD&T inspection drawing; [`bulkhead-fit-check.stl`](../../board/fab/bulkhead/bulkhead-fit-check.stl) gauge). Passive female-to-female `BJ78` passthroughs bolt in directly. |
| **3. Keithley `2600B` Rear Triax Adapter**<br/>[`board/smu_triax.kicad_pcb`](../../board/smu_triax.kicad_pcb) | `60.0 × 21.5 mm` *(single-row `B.Cu` `1758076` header + inward `LO`-wing `J5`, `16.0 mm` `CBJ70` pitch; `Ch A` at `0°`, `Ch B` at `180°`)* | **KiCad DRC** (`0` violations, `0` unconnected, `0` footprint errors). **`kct` 0.37.0** (`12` manufacturing errors, `0` manufacturing warnings, [intentional front-mask openings](#smu_triax-mask-review)). **`0` SMT parts**, **`>= 1.50 mm` copper clearance at `42 Vpk` across 100% of PCB, `0` waiver zones** | `0.200 mm` / `>= 0.250 mm` (`>= 1.50 mm` to `CHASSIS_GND` everywhere; `2.40 mm` gap across `J5` `5.00 mm` screw terminals) | `0.60/0.30 mm` `GUARD` & shield stitch | Single-row `B.Cu` `1758076` footprint (`-Y` `4.80 mm` latch wall marked on `B.SilkS`, `+Y` edge `4.20 mm` past pins); `-X` `LO`-wing `J5` | **Bare-PCB Fab Only (`4 Layers · 1.6 mm · ENIG 1U" · Tented Vias`, `10` pcs; one `2602B` uses `2`, one per channel, no PCBA needed)** — upload [`board/fab/smu_triax/gerbers/`](../../board/fab/smu_triax/gerbers/) + drills; hand-solder `J1` (vertical `1758076` pin header on `B.Cu` with latch wall toward `J2`–`J4`), `3 × CBJ70` (`J2`–`J4` at `16.0 mm` pitch on `F.Cu`), and `J5` (`Phoenix MKDS 1,5/ 2` 2-pole `5.00 mm` screw block on the `LO` end, bridged across `1=LO` & `2=SHD` by default via `Phoenix EBP 2-5` `1733169` or U-wire). Rear-panel clearances rest on photographs, so physical fit is unproven until tried on the instrument; enclosure STLs were removed pending that fit check. |
| **4. Single-Sided Upside-Down Surrogate (`cal_cob` v2)**<br/>[`board/cal_cob.kicad_pcb`](../../board/cal_cob.kicad_pcb) | `66.0 × 57.0 mm` *(true `100%` single-sided `F.Cu` SMD: `50/50` SMD on `Top`, `0` SMD on `Bottom`)* | **PASS** (`0` DRC, `0` unconn, **`0` `via_in_pad`**, diff-net via drill-to-drill `>= 0.50 mm`, **`28/28` `Top` PCBA rows**, **`+0.40 mm` nominal / `+0.15 mm` min-stack relay air gap**) | `0.140 mm` / `>= 0.150 mm` | `0.45/0.25 mm` (`0` via-in-pad) | **`0.200 mm`** `J1` mask dam on `F.Cu`; `18 ×` 10-pad Non-BGA `CRF03-1A` (`3.60 ± 0.10 mm`) on `F.Cu`; upward `B.Cu` `0.1"` `1×05` THT SWD `J2`; `D1` `B.Mask` optical window | **4 Layers · `1.6 mm` · `ENIG (1U")` · `Tented` Vias (NO VIPPO) · Assembly Side: `Top Only` (Single-Sided PCBA!)** · Upload [`board/fab/cal_cob/gerbers/`](../../board/fab/cal_cob/gerbers/) + drills + [`cal_cob-jlcpcb-bom.csv`](../../board/fab/cal_cob/cal_cob-jlcpcb-bom.csv) + [`cal_cob-jlcpcb-cpl.csv`](../../board/fab/cal_cob/cal_cob-jlcpcb-cpl.csv) (**all `28/28` turnkey SMT placements — including `J1` `70DP` — are on `Top`**, eliminating double-sided PCBA surcharge, and all `22` post-clean Bucket-3 SMD parts — `18 ×` Non-BGA `Standex CRF03-1A` relays + `R1, R5, C3, C5` standards — also install on **`F.Cu` (`Top`)**, giving `+0.40 mm` nominal / `+0.15 mm` min-stack downward relay clearance over the `0`-component `[84.5..150.5] × [23.5..80.5] mm` motherboard keepout when plugged upside down onto `board` `J1`; only `0.1"` `1×05` THT SWD `J2` inserts from `B.Cu` facing straight up `+Z` into open air). |

### Recheck on 2026-12-25

KiCad 10.0.9 DRC (`--severity-all`) finds `0` violations and `0` unconnected items on
all three boards. `kct` 0.37.0 `check --mfr jlcpcb --layers 4` has more rules than the
earlier 0.29.0 check. The motherboard and `cal_cob` findings include the following.

- Most are silkscreen: line width, text size, hidden reference text, silk-to-pad gaps.
- Every `physical_copper_gap` error is between two items on the same net.
- `min_pad_size` includes the `0.20 mm` pads of the `0.40 mm` pitch `J1`.
- `single_pad_net` is the `J1` spares, the `S4` witness, and the nine `SHIELD_*` guards,
  each driven from its own jack through copper rather than a second pad.
- To look at in JLCPCB's own DFM result: the three `J18` shell slots (`2.3 x 1.3 mm`,
  under the 2:1 length-to-width rule), three same-net via pairs on `cal_cob` with
  `0.25 mm` between holes, and `J2.5` to `R14` on `cal_cob` (`1.64 mm`).

Every LCSC code is recorded in [`lcsc-catalog.csv`](lcsc-catalog.csv) with the part
LCSC lists under it, and `tests/test_lcsc_catalog.py` compares that with the BOMs.
Stock counts below predate this recheck unless the code changed; JLCPCB's BOM page
shows the live figure.

### `smu_triax` mask review

For the `60.0 × 21.5 mm` adapter, run
`kct check --mfr jlcpcb --layers 4 board/smu_triax.kicad_pcb` with `kct` 0.37.0.
The 2026-12-26 recheck gave these results.

- With **KiCad 10.0.9**, `kct` counted zero manufacturing errors and warnings
  but marked `mask_to_copper` **BLOCKING UNKNOWN**. This version lacks a
  qualified native plot profile for mask attribution in `kct` 0.37.0.
- With **KiCad CLI 10.0.8** and matching `pcbnew` `10.0.8-10.0.8~ubuntu24.04.1`,
  `kct` completed the mask assessment and reported **12 manufacturing errors**
  (all `mask_to_copper`) and **0 manufacturing warnings**. It also reported
  26 advisory errors and 20 advisory warnings. The full check failed and
  paired the standalone adapter with the motherboard schematic
  (`board/board.kicad_sch`) for LVS. Use `--drc-only --format json` to inspect
  the adapter's mask measurements independently of that comparison.

The [generator](../../scripts/smu_triax_pcb.py) deliberately exposes the guarded
center traces as bare ENIG from `Y = 13.45 mm` toward `J1`. The five `F.Mask`
strokes merge with the openings at `J1` pins 2, 4 and 8. These three merged
regions left **3 of 28 front component openings unresolved**. `kct` matched
the other 25 front openings and all 28 back openings.

The table lists each error by opening UUID prefix. Each area in mm² measures
the overlap with one copper feature, rounded to six decimal places. Adding
the areas would double-count copper at the bends and pads.

| `F.Mask` stroke | Signal | `J1` pin | Width (mm) | Pad area (mm²) | Trace areas (mm²) |
| :--- | :--- | :--- | ---: | ---: | :--- |
| `09f5d535` | `SENSE_LO` | 2 | 0.39 | 0.493771 | 1.269998, 0.072412 |
| `dc53c1e8` | `SENSE_LO` | 2 | 0.39 | — | 0.072412, 0.132211 |
| `92f8c7f5` | `FORCE_HI` | 4 | 0.44 | 0.562214 | 1.422084 |
| `9187961c` | `SENSE_HI` | 8 | 0.39 | 0.493772 | 1.053089, 0.072412 |
| `b22430c3` | `SENSE_HI` | 8 | 0.39 | — | 0.072412, 0.132211 |

**Disposition for this revision.** Accept only the listed overlaps with the
corresponding signal traces and pads. Preserve them in the
[front-mask Gerber](../../board/fab/smu_triax/gerbers/smu_triax-F_Mask.gts).
Review any new or changed overlap, including exposure of another net, before
ordering a revised board.

### Motherboard USB impedance

The coupled `F.Cu` sections of
`USB_DM`/`USB_DP` target a nominal `90 Ω` differential with `0.26 mm` traces
and a `0.20 mm` edge gap over the `In1.Cu` ground plane. The PCB model assumes
`0.200 mm` of cured prepreg between `F.Cu` and `In1.Cu`, `εr = 4.5`, and
`35 µm` finished outer copper. Before ordering, confirm the actual prepreg
thickness and dielectric constant, finished copper thickness, and solder-mask
thickness and dielectric constant with the fab. Ask for the expected
differential impedance and tolerance at the drawn width and gap on that
stackup. If the fab proposes changes to the width or gap, review them before
releasing the Gerbers. The pad breakouts at `J18` and `U8` use wider spacing.
See the [board layout notes](../../board/README.md#floorplan-guarded-low-current-bus-and-opposite-edge-hv-separation).

> **Mandatory JLCPCB CAM Remark (Preserve Guarded Bare-ENIG Solder-Mask Openings):**
> Include this note in the JLCPCB order remark box for all three PCBs:
> `"Keep all solder-mask openings exactly as drawn in Gerber F.Mask and B.Mask — do NOT cover exposed bare-ENIG guard collars, triaxial shield bays, or perimeter Faraday gasket strips with solder mask."`
> Generic DFM heuristics (`mask_to_copper`, `single_pad_net` on the `< 5 fA` `S4` open-circuit witness and unrouted `J1` spares, and `silk_ref_obscured` on hidden reference text inside bare-gold guarded bays) reflect intentional low-leakage electrometer geometry.

---

## 2. Turnkey Assembly Files Committed Under `board/fab/`

Running `python3 scripts/board_pcb.py --write --fab` and `python3 scripts/cal_cob_pcb.py --write --fab` deterministically emits both standard KiCad exports and turnkey JLCPCB SMT upload files:

- [`board/fab/board-jlcpcb-bom.csv`](../../board/fab/board-jlcpcb-bom.csv) — `49` unique `(Footprint, LCSC Part #)` SMT turnkey lines (`182` SMT components per motherboard, including the on-board `STM32G431RBT6` `U1`, `AP2112K-3.3` `U7`, flow-through `USBLC6-2SC6` `U8`, `25.000 MHz` crystal `Y1`, the 11-LED dark-gated webcam bring-up bar `D23`–`D31, D33, D35` + `Q6`–`Q12`, and the bare-HV ESD bank `D37`–`D43`; merges multi-value lines sharing one LCSC SKU so JLCPCB never leaves duplicate-SKU lines unticked).
- [`board/fab/board-jlcpcb-cpl.csv`](../../board/fab/board-jlcpcb-cpl.csv) — `182` 1:1 matched top-side SMT placements (`Designator,Val,Package,Mid X,Mid Y,Rotation,Layer`) with JLCPCB orientation offsets applied (`SOT-23-3` and `U2` `+180°`, `SOD-323 / D_SMA / LED_0603` `0°`, `SOT-23-5 / SOT-23-6 / SOIC / TSSOP / DFN / QFN / LQFP +270°`). Always visually confirm pin-1 / cathode dots in JLCPCB's 3D placement preview before submitting.
- [`board/fab/cal_cob/cal_cob-jlcpcb-bom.csv`](../../board/fab/cal_cob/cal_cob-jlcpcb-bom.csv) & [`board/fab/cal_cob/cal_cob-jlcpcb-cpl.csv`](../../board/fab/cal_cob/cal_cob-jlcpcb-cpl.csv) — `20` unique `(Footprint, LCSC Part #)` SMT turnkey lines covering all `28/28` **100% `Top`-only (single-sided PCBA)** Bucket-1 LCSC SMT parts on `cal_cob` (`J1` `70DP` on `Top` at `(34.50, 50.50, 180°)`, `U1` `STM32G031G8U6`, `U2/U3` `ULN2003LVPWR`, `D1` `0603` SPI-activity bring-up LED over `B.Mask` optical window, `Q1` `BSS138`, `R3`, `C4`, and all `20` supporting passives on `Top`, while all `22` post-clean Bucket-3 SMD parts — `18 ×` 10-pad Non-BGA `Standex CRF03-1A` relays + `4` ultra-high-Z/porcelain standards `R1, R5, C3, C5` — also populate on `F.Cu` (`Top`) and only the `0.1"` `1×05` THT SWD header `J2` inserts from `B.Cu`).
- [`board/fab/board-bom.csv`](../../board/fab/board-bom.csv) & [`board/fab/board-pos.csv`](../../board/fab/board-pos.csv) — Full populated schematic BOM (including the `LCSC` column for LCSC-orderable THT connectors/headers alongside Bucket 3 parts) and full KiCad component position table.

---

## 3. Key Component Verifications from Live LCSC Catalog Audit

1. **`4.0 mm` Wafer.space `70DS` Mezzanine Receptacle (`J1` = `C19089322`, Second-Source `Hirose DF40HC(4.0)-70DS-0.4V(51)`):**
   - `C19089322` is the **`4.0 mm` HCTL `HC-PBB40C-70DS-0.4V-4.0-02`** receptacle on the wafer.space 70-pad land pattern. It gives `3.40 mm` nominal Z-clearance under standard wafer.space COBs and mates with plugs **`C19089236`** / **`C55084521`**. [HCTL receptacle drawing](https://datasheet.lcsc.com/datasheet/pdf/f2ef933153da158dccaefb106ab7c3d4.pdf?productCode=C19089322)
   - **Upside-down `cal_cob` mated clearance (`66.0 × 57.0 mm`, `50/50` `F.Cu` SMD).** All 50 SMD components — both the 28 turnkey SMT placements (tallest `1.20 mm` `U2/U3`) and the 22 post-clean Bucket-3 SMD parts (`18 ×` Non-BGA `Standex CRF03-1A` relays at **`3.60 ± 0.10 mm`** height + `R1, R5, C3, C5` standards) — sit on **`F.Cu` (`Top`)**, with **`0` SMD parts on `B.Cu`**. Over `board.kicad_pcb`'s `[84.5..150.5] × [23.5..80.5] mm` **`0`-component keepout**, the Non-BGA `CRF03-1A` relays clear the bare motherboard surface by **`+0.40 mm` at nominal `4.00 mm` stack** (`+0.30 mm` max-part @ `4.00 mm`, `+0.22 mm` 3σ RSS, **`+0.15 mm` worst-case arithmetic extreme** at `3.85 mm` minimum connector stack & `3.70 mm` max relay; order Non-BGA **`CRF03-1A`**, never `"S"`-suffix BGA `CRF03-1AS` `4.10 mm` max). Only the `0.1"` `1×05` SWD header `J2` inserts from `B.Cu`; its `3.00 mm` solder tail through the `1.60 mm` PCB protrudes `<= 1.40 mm` toward the motherboard (`+2.60 mm` nominal / `+2.45 mm` min-stack clearance; check/trim installed tails to `<= 1.40 mm` before mating).
   - **Official 10-terminal Non-BGA `Standex CRF03-1A` land pattern verified.** `board/lib/kicad/Relay_SMD.pretty/Relay_Reed_Coaxial_CRF03-1A.kicad_mod` and `Relay_Reed_Coaxial_CRF03-1A.wrl` implement Standex's official 10-terminal `CRF00-1A` (`CRF03-1A`) Non-BGA land pattern (`8.60 ± 0.10 × 4.40 ± 0.10 × 3.60 ± 0.10 mm`, fully sealed washable & JEDEC J-STD-020D.1 lead-free reflow rated): `Pads 1, 4, 6, 7, 8, 9` tie the coaxial & magnetic shield to a 360° `F.Cu` + 4-layer stitched bare-ENIG `GUARD` cage, `Pads 2 & 3` connect the non-polarized `3.0 V` (`70 Ω ± 10%`, `2.25 V` pull-in) coil strictly outside `GUARD`, and `Pads 10 & 5` switch the `< 0.2 pF`, `>= 10 TΩ` guarded contacts with `>= 0.50 mm` courtyard clearance between adjacent relays. [Standex CRF series datasheet, Rev 03, pp. 2–3](https://standexdetect.com/wp-content/uploads/sites/2/2025/09/datasheet-reed-relay-series-crf.pdf)
2. **On-Board Low-Noise `STM32G431RBT6` Controller & Support SKUs (`U1`, `U7`, `U8`, `Y1`, `J18`) + Power & Monitor ICs (`U2`–`U6`):**
   - `U1` (`STM32G431RBT6`, `LQFP-64`): **`C431633`**; `U7` (`AP2112K-3.3TRG1` dedicated `3.3 V` MCU LDO): **`C51118`**; `U8` (`USBLC6-2SC6` inline flow-through USB ESD): **`C7519`** (**Basic**); `Y1` (`X322525MOB4SI` `25.000 MHz` `3225` crystal): **`C9006`** (**Basic**); `J18` (`Molex 105057-0001` 3-tab vertical THT USB 2.0 Type-A receptacle, mating the `TOJOIN MS4345-C` `79PS` interior USB-A feedthrough without side-wall bend strain): **`C586225`** *(LCSC loose THT bag / DigiKey `WM17118-ND`)*; `U2` (`LMR16006YQ5`): **`C962072`**; `U3` (`LT3045EDD#TRPBF`): **`C514420`** (or **`C580013`**); `U4` (`INA228AIDGSR`): **`C2887910`**; `U5` (`TLV9062IDR`): **`C398355`**; `U6` (`LM75BD,118`): **`C34565`**. Eliminating the socketed Teensy 4.1 removes the Teensy's `600 MHz` core buck switcher and `480 Mbps` USB-HS microframe noise while unifying both `board` (`J12`) and `cal_cob` (`J2`) on identical `0.1"` (`2.54 mm`) `1×05` vertical through-hole SWD headers (`C2337`).
3. **PUMP_OUT Divider Bottom Resistor (`R56 = 402 kΩ 0.1% 0603`):**
   - `R56` is **`Yageo RT0603BRD07402KL`** (`402 kΩ ±0.1%`, **`C705774`**), placed by JLCPCB so no SMT part on `board` is soldered by hand. With `1.6 MΩ` `R55` the divider ratio is `2.002 M / 402 k = 4.980`; `firmware/tools/gen_pins.py` derives the firmware ratio from the schematic values, and `R55`'s `±1%` tolerance sets the uncalibrated accuracy. `C218017` is also `402 kΩ` but only `±1%`; do not substitute it.
4. **Gold-Contact HV Program Relays (`K1–K3` = `TE / Schrack RY612005`):**
   - Order gold-clad **`TE RY612005`** (`5 V` coil, `1 Form C`, `RM3.2mm`) from DigiKey/Mouser (Bucket 3) for dry-switching low-current `VPP` / `PUMP_OUT` paths reliably.
5. **Single-Sided Upside-Down Active `cal_cob` v2 Surrogate Metrology Mezzanine (`U1`, `U2/U3`, `J1`, `J2`, `D1`, `Q1`, `R3`, `C4`, `K1–K18`):**
   - `board/cal_cob.kicad_pcb` (`66.0 × 57.0 mm`, `51` BOM components, **true `100%` single-sided `F.Cu` SMD layout: `50/50` SMD parts on `F.Cu`, `0` SMD on `B.Cu`**) places **`J1` (`HC-PBB40C-70DP-0.4V-02`, `C19089236`)**, **`STM32G031G8U6` (`C432211`, `UFQFN-28`)**, **`2 × TI ULN2003LVPWR` (`C2870605`, `TSSOP-16`, `0.65 mm` pitch)**, **`KT-0603G` (`C12624`) `0603` SPI-activity bring-up LED** (shining upward when mated through a `1.0 × 1.0 mm` translucent FR-4 `B.Mask` optical window), **`BSS138` reference NMOS (`C52895`)**, **`Panasonic ERA-3VRW1001V` `1.000 kΩ ±0.05%` `10 ppm/°C` (`C1863024`)**, **`Yageo CC0603FRNPO9BN101` `100.0 pF ±1%` `C0G` (`C513648`)**, and all **`18 × 3.0 V`-coil Non-BGA `Standex-Meder CRF03-1A`** (`8.60 × 4.40 × 3.60 ± 0.10 mm`, `2.25 V` guaranteed pull-in on `3.3 V`, `>= 10 TΩ` 10-terminal coaxial-shielded reed relays; Bucket 3) + **`R1, R5, C3, C5`** standards on **`F.Cu` (`Top`)**, paired with **`0.1"` (`2.54 mm`) `1×05` vertical through-hole SWD header `J2` (`C2337`)** inserted from **`B.Cu`** so `J2`'s pins point straight up (`+Z`) into open air when `cal_cob` plugs upside down onto `board` `J1`.

---

## 4. Bucket 1 — JLCPCB Turnkey PCBA & LCSC Cart Parts (Verified In Stock)

| Board(s) | Designators (`64`-Signal `board`) | Qty/Bd (`2` Benches) | Verified LCSC ID | MPN / Specification | Feeder | Live Stock | Unit $ |
| :--- | :--- | :---: | :--- | :--- | :---: | :---: | :---: |
| `board` | `J1` | `1` (`2`) | **`C19089322`** *(4.0 mm; or Hirose `DF40HC(4.0)-70DS-0.4V(51)`)* | `HCTL HC-PBB40C-70DS-0.4V-4.0-02` | Ext | In stock / 2nd-src | `$0.85` |
| `cal_cob` | `J1` | `1` (`3`) | **`C19089236`** *(or `C55084521`)* | `HCTL HC-PBB40C-70DP-0.4V-02` (`F.Cu` top-side plug, mated upside down) | Ext | `313` *(5,000)* | `$0.62` |
| `board` | `U1` / `U7` / `U8` / `Y1` | `1` each (`2` each) | **`C431633`** / **`C51118`** / **`C7519`** / **`C9006`** | `STM32G431RBT6` (`LQFP-64`) / `AP2112K-3.3TRG1` (`SOT-23-5`) / `USBLC6-2SC6` (`SOT-23-6`) / `25.000 MHz` `3225` | 2 Basic + 2 Ext | `15k–1.8M` | `$0.04–$2.15` |
| `board` | `U2` | `1` (`2`) | **`C962072`** | `TI LMR16006YQ5DDCRQ1` (`SOT-23-6`) | Ext | `86` | `$4.18` |
| `board` | `U3` | `1` (`2`) | **`C514420`** *(or `C580013`)* | `ADI LT3045EDD#TRPBF` (`DFN-10-1EP`) | Ext | `504` *(1,342)* | `$6.08` |
| `board` | `U4` | `1` (`2`) | **`C2887910`** | `TI INA228AIDGSR` (`VSSOP-10`) | Ext | `2,425` | `$4.74` |
| `board` | `U5` | `1` (`2`) | **`C398355`** | `TI TLV9062IDR` (`SOIC-8`) | Ext | `177,826` | `$0.06` |
| `board` | `U6` | `1` (`2`) | **`C34565`** | `NXP LM75BD,118` (`SOIC-8`) | Ext | `1,179` | `$0.69` |
| `board` *(5 V bag)* | `U10–U22` | `13` (`DNP` + `25` loose) | **`C7843`** | `TI SN74LVC1T45DBVR` (`SOT-23-6`, spare for `5 V` I/O) | Loose / Ext | `185,939` | `$0.04` |
| `board` | `D1–D13, D22` / `D38–D43` | `14` / `6` (`28` / `12`) | **`C19224`** / **`C53477726`** | `Nexperia PESD5V0S1BA,115` (`5 V` `SOD-323`) / `Tech Public SD18C` (`18 V` bidirectional `SOD-323` bare-HV ESD on `J11`) | Ext | `43k+` | `$0.04` |
| `board` | `D14–D16` / `D17–D19, D32, D34, D36` | `3` / `6` (`6` / `12`) | **`C8678`** / **`C2128`** | `SS34` (`SMA`) / `1N4148WS` (`SOD-323`) | **Basic** | `1.7M` / `4.7M` | `$0.01` |
| `board`, `cal_cob` | `D23, D24, D28–D30`, `cal D1` / `D25, D26, D35` / `D27, D31, D33` | `6` / `3` / `3` | **`C12624`** / **`C2287`** / **`C2286`** | `KT-0603G` Green / `KT-0603Y` Yellow / `KT-0603R` Red `0603` SMD LEDs (11-LED dark-gated webcam bar + `cal_cob D1`) | **Basic** | `3.5M+` | `$0.01` |
| `board` | `D20, D21` / `D37` | `2` / `1` (`4` / `2`) | **`C134965`** / **`C110522`** | `Diodes Inc. SMAJ18A-13-F` (`18 V` `SMA`) / `SMAJ6.0A-13-F` (`6.0 V` `SMA` on `VPROG`) | Ext | `6,254+` | `$0.12` |
| `board` | `L1` | `1` (`2`) | **`C2044314`** | `Bourns SRN6045TA-220M` (`22 µH`) | Ext | `2,706` | `$0.20` |
| `board` | `Q1, Q9, Q11` / `Q2–Q8, Q10, Q12` | `3` / `9` (`6` / `18`) | **`C15127`** / **`C8545`** | `AO3401A` (`SOT-23` die switch + high-side relay-LED dark gates) / `2N7002` (`SOT-23`) | **Basic** | `849k` / `5.2M` | `$0.02` |
| `board` | `R41` | `1` (`2`) | **`C246744`** | `RALEC RTT05R082FTP` (`82 mΩ 1% 0805`) | Ext | `46,523` | `$0.01` |
| `board` | `R37` / `R38` (`LT3045` `R_SET`) | `1` / `1` (`2` / `2`) | **`C327457`** / **`C861451`** | `33 kΩ 0.1% 0603` / `50 kΩ 0.1% 0603` | Ext | `59k+` | `< $0.04` |
| `board` | `R56` | `1` (`2`) | **`C705774`** | `Yageo RT0603BRD07402KL` (`402 kΩ 0.1% 0603`) | Ext | `8,341` | `$0.03` |
| `board` | `C1–C8` (`6` cap SKUs, `5` merged BOM rows) | `8` (`16`) | **`C14663`** (`100n`, **Basic**), **`C326057`** (`10u 0603`), **`C9807`** (`10u/25V 1206`), **`C7393980`** (`22u/10V 1206`), **`C380365`** (`4.7u 1206`) | `Samsung` / `Yageo` X7R/X5R MLCCs | 1 Basic + 4 Ext | `5.7k–46M` | `< $0.04` |
| `board` | `R1–R95` excl. `R37,R38,R41,R56` (`15` resistor SKUs) | `91` (`182`) | `12` **Basic** (`C21189` `0R`, `C22936` `1R`, `C22775` `100R`, `C21190` `1k`, `C4190` `2.2k`, `C23162` `4.7k`, `C25804` `10k 0603`, `C17414` `10k 0805`, `C22790` `12k`, `C22984` `30k`, `C25803` `100k`, `C22807` `150k`) + `3` **Ext** (`C22965` `270k`, `C137765` `240k`, `C22770` `1.6M`) | `Uni-Royal` / `Yageo` `1%` SMD resistors | 12 Basic + 3 Ext | `35k–40M` | `< $0.01` |
| `cal_cob` | `U1` / `U2, U3` / `Q1` | `1` / `2` / `1` (`3` / `6` / `3`) | **`C432211`** / **`C2870605`** / **`C52895`** | `STM32G031G8U6` (`UFQFN-28`) / `TI ULN2003LVPWR` (`TSSOP-16`) / `BSS138` (`SOT-23`) | 1 Basic + 2 Ext | `3,261–1.2M` | `$0.02–$0.95` |
| `cal_cob` | `R3` (`1.000k 0.05%`), `C4` (`100p 1% C0G`), `R2,R4,R6–R9,R13–R20`, `C1,C2,C6–C9` (`22` passives) | `22` (`66`) | **`C1863024`** (`ERA-3VRW1001V` `1k 0.05%`), **`C513648`** (`CC0603FRNPO9BN101` `100p 1%`), **`C23345`** (`22R`), **`C149504`** (`100k 0805`), **`C17957`** (`220R 1206`), **`C309653`** (`3.3k 0.1%`), **`C95204`** (`10k 0.1%`), **`C723637`** (`20k 0.1%`), **`C705780`** (`49.9k 0.1%`), **`C122538`** (`100k 0.1%`), **`C4190`** (`2.2k`), **`C25803`** (`100k`), **`C25804`** (`10k`), **`C15849`** (`1u`), **`C14663`** (`100n`) | `Panasonic` / `Yageo` / `Samsung` `0603`–`1206` | Basic + Ext | `3.1k–46M` | `$0.01–$0.32` |
| `board`, `cal_cob` *(LCSC loose THT bag)* | `J18` (vertical THT USB Type-A), `J30–J36` (`7×` THT `50 Ω` SMA), `0.1"` (`2.54 mm`) THT headers `J2–J7, J11, J12, J19, JP1–JP7`, `cal_cob J2` *(+ optional DNP `J8`)* | `24` (`49`) | **`C586225`** (`Molex 105057-0001` vertical USB-A), **`C3174425`** (`Amphenol 132134`, `$3.13`), **`C32713268`** (`1×02`), **`C49257`** (`1×03`), **`C2337`** (`1×05` SWD), **`C41376109`** (`2×18`) *(+ optional **`C25503139`** `2×16` for DNP `J8`)* | `Molex` / `Amphenol` / `HX` THT USB-A, headers & SMAs | Loose bag | `1,686–381k` | `$0.01–$3.13` |

---

## 5. Bucket 3 — External Parts to Order Separately (DigiKey / Mouser / Trompeter / PJRC)

These specialty electrometer, 3-lug triaxial, and post-deflux components are **not placed by JLCPCB PCBA**. Hand-install guarded-zone connectors after ultrasonic/immersion cleaning with `99.9%` anhydrous electronic/HPLC-grade IPA and an `80 °C` bakeout (handling only by board edges with powder-free nitrile gloves so zero flux residue bridges the `< 20 fA` bare-ENIG guard rings):

| Part Category | Exact MPN | Fitted (`2` Benches + `2` `smu_triax` + `3` `cal_cob`) | Recommended Buy Qty | Vendor / Catalog |
| :--- | :--- | :---: | :---: | :--- |
| **3-Lug TRB Vertical THT Virgin-PTFE PCB Jacks (`board J20–J28`, `smu_triax J2–J4`)** | **`Cinch / Trompeter CBJ70`** *(or pin-compatible Virgin-PTFE 3-lug TRB vertical THT PCB jack)* | `24` (`2 × 9` motherboards + `2 × 3` `smu_triax` adapters) | **`30–100`** | DigiKey / Mouser / OEM Virgin-PTFE 3-lug TRB supply *(eliminates `45×` guarded SMT SMAs)* |
| **CNC / Laser-Cut Bare-Metal Faraday Bulkhead Plates (`bulkhead MP1`, `2` plates/box)** | **`144.0 × 57.0 × 1.6 mm` `5052-H32` / `6061-T6` Aluminum** (`bulkhead-plate.dxf`, bare or clear chromate `MIL-DTL-5541 Type II Class 3`, **non-anodized**) | `4` (`2` boxes × `2` slots) | **`4–5`** | SendCutSend / OSH Cut / JLCPCB CNC / Xometry |
| **Passive Female-to-Female 3-Lug TRB Bulkhead Feedthroughs (`bulkhead J1–J5`, `2` plates/box)** | **`Cinch / Trompeter BJ78`** *(or pin-compatible Virgin-PTFE 3-lug TRB female-to-female `D3` passthrough)* | `18–20` (`2 × [9 active + 1 spare]`) | **`22–25`** | DigiKey / Mouser / OEM Virgin-PTFE 3-lug TRB supply (`D3` `Ø12.85 +0.13/-0.05 mm`, `+5.54 +0.10/-0.03 mm` flat cutout) |
| **Keithley `2600B` Rear Triax Adapter Hardware (`smu_triax J1, J5`)** | **`Phoenix Contact 1758076`** (`MSTBV 2,5/ 8-G-5,08` vertical pin header) + **`Phoenix Contact 1729018`** (`MKDS 1,5/ 2` 2-pole `5.00 mm` THT screw block, or LCSC `C8465`) + **`Phoenix Contact 1733169`** (`EBP 2-5` 2-pole insertion comb bridge, or short `18–22 AWG` U-wire bridging `1=LO` ↔ `2=SHD` by default) | `2` sets per `2602B` SMU | **`4` sets** | DigiKey / Mouser / LCSC. Physical fit rests on rear-panel photographs and is unproven until tried on the instrument; enclosure redesign follows that fit check. [Phoenix Contact 1758076 datasheet](https://media.digikey.com/pdf/Data%20Sheets/Phoenix%20Contact%20PDFs/1758076.pdf) |
| **Interior (`0.3 m`) & Exterior (`1.0 m`) 3-Lug TRB Male-to-Male Low-Noise Triax Cables** | **`0.3 m` (`bulkhead <-> board J20–J28`)** + **`1.0 m` (`SMU / smu_triax <-> bulkhead`)** 3-lug TRB `TRX-316` / `Keithley 7078-TRX` / `Pomona 5223` | `18 × 0.3 m` (`2 × 9`) + `8–10 × 1.0 m` | **`20 × 0.3 m` + `10 × 1.0 m`** | DigiKey / Mouser / OEM 3-lug TRB cable assembly *(end-to-end 3-lug triax; eliminates guarded SMA jumpers)* |
| **Gold-Contact SPDT HV Program Relays (`board K1–K3`)** | **`TE / Schrack RY612005`** (`5 V` coil, Au contacts, `RM3.2mm`) | `6` (`2 × 3`) | **`10`** | DigiKey / Mouser (TE `2-1393225-3`; `RY611005` is the same relay without gold) |
| **`100 GΩ` `1206` Electrometer Reference (`cal_cob R1`, `ADDR=2`)** | **`Ohmite HVC1206T1009JET`** (`100 GΩ ±5%`) | `3` (`3 × 1`) | **`10`** | DigiKey / Mouser `588-HVC1206T1009JET` |
| **`1.00 GΩ` `0805` Antifuse Reference (`cal_cob R5`, `ADDR=3`)** | **`Ohmite HVC0805T1007FET`** (`1.00 GΩ ±1%`) | `3` (`3 × 1`) | **`10`** | DigiKey / Mouser `588-HVC0805T1007FET` |
| **Coaxial `10 TΩ` `3.0 V` Non-BGA Reed Relays (`cal_cob K1–K18`, `F.Cu`)** | **`Standex-Meder CRF03-1A`** *(Non-BGA `3.60 ± 0.10 mm` height, 10-terminal; do NOT order `"S"`-suffix BGA `CRF03-1AS` `4.10 mm`)* | `54` (`3 × 18`) | **`65`** | DigiKey `374-CRF03-1A` / Mouser `876-CRF03-1A` |
| **`10.0 pF ±0.05 pF` Hi-Q Porcelain `C0G` Standards (`cal_cob C3, C5`)** | **`Murata GJM1885C1H100WB01D`** (`10.0 pF ±0.05 pF` `0603`, `F4` witness + `ADDR=452`) | `6` (`3 × 2`) | **`20`** | DigiKey `490-6076-1-ND` / Mouser `81-GJM1885C1H100WB1D` |
| **ST-LINK-V3MINIE SWD Programmer (shared across `board J12` & `cal_cob J2`)** | **`STMicroelectronics STLINK-V3MINIE`** + `0.1"` (`2.54 mm`) 5-conductor flying-lead SWD jumper (`1=3V3/DVDD, 2=SWCLK, 3=GND, 4=SWDIO, 5=NRST`) | `1` programmer | **`1–2`** | DigiKey `497-STLINK-V3MINIE-ND` / Mouser *(programs both `board` `STM32G431RBT6` & `cal_cob` `STM32G031G8U6`)* |
| **Interior `50 Ω` Coax SMA-M to SMA-M Jumpers (`150–250 mm`, `J30–J36 <-> CH1–CH7`)** | `RG316` or `RG405` PTFE `50 Ω` `SMA-M` to `SMA-M` *(non-guarded RF/program/bias ports `J30–J36` to box `CH1–CH7` SMAs)* | `14` (`2 × 7` coax) | **`16`** | DigiKey / Mouser |
| **Conductive Fabric-Over-Foam Bulkhead EMI Gasket (optional, interior bulkhead flange)** | **`Würth Elektronik 3021001`** (`WE-LT` `10 × 1 × 1000 mm` Ni/Cu fabric-over-foam, conductive PSA) | `~1.44 m` (`4` plates × `0.36 m`) | **`2` strips** (`2 m`) | DigiKey `732-3137-ND` / Mouser `710-3021001` *(optional over bare/chromate aluminum flange)* |
| **Faraday Enclosure, `0.6"` Silicone Feet & M3 Hardware** | **`TOJOIN MS4345-C`** (`2×`, includes `CH1–CH8` SMAs + `79PS` USB/DC filter), `0.6"` (`15.2 mm`) Subble / `3M SJ5012` feet (`1` pack), `M3×6` screws | `2` boxes + `8` feet + `48` M3 | **`2` boxes + `1` pack** | TOJOIN / DigiKey / McMaster *(use factory `60.06.050.0075` screws on `2` vertical slots/box)* |
