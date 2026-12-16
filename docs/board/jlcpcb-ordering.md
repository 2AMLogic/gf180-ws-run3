# JLCPCB 4-Layer Ordering, DRC Signoff & Parts Procurement Guide

This document summarizes the 4-layer `1.6 mm` ENIG fabrication settings, `kicad-tools` (`kct` v0.29.0 `--mfr jlcpcb --layers 4`) + KiCad 10 `--severity-all` DRC signoff, turnkey SMT assembly exports, and live LCSC vs. external distributor procurement tables for all four Run 3 test-fixture PCBs ([`board/board.kicad_pcb`](../../board/board.kicad_pcb), [`board/bulkhead.kicad_pcb`](../../board/bulkhead.kicad_pcb), [`board/smu_triax.kicad_pcb`](../../board/smu_triax.kicad_pcb), and [`board/cal_cob.kicad_pcb`](../../board/cal_cob.kicad_pcb)).

Quantities below are sized for **5 bare PCBs of each design** (**2 populated bench test motherboards + passive Faraday bulkheads**, **2–4 Keithley `2600B` rear triax adapters**, **3 populated calibration COBs**, and bench spares).

---

## 1. JLCPCB 4-Layer (`1.6 mm` ENIG) DRC & DFM Signoff — Zero VIPPO Required

All four PCBs use **standard tented vias (`0` via-in-pad across every SMD component lead, 2-terminal passive, and exposed thermal pad)**, eliminating the **Epoxy Filled & Capped Vias (VIPPO)** surcharge and 1–2 day extra fab lead time while preventing reflow solder-paste wicking (`bulkhead` and `smu_triax` contain **`0` SMT components** and order as bare PCBs with zero PCBA fee):

| PCB | Dimensions | KiCad 10 DRC / ERC & `kct` Via-in-Pad | Min Track / Diff-Net Gap | Vias (`pad / drill`) | Mechanical / `J1` Feature | JLCPCB 4-Layer Ordering Settings |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Main Test Motherboard**<br/>[`board/board.kicad_pcb`](../../board/board.kicad_pcb) | `240.0 × 180.0 mm` | **PASS** (`0` DRC, `0` unconn, `0` ERC, **`0` `via_in_pad`**, min SMD mask dam `0.175 mm >= 0.150 mm`, min drill-to-pad `0.325 mm >= 0.250 mm`) | `0.140 mm` / `>= 0.150 mm` *(4L min `0.090 mm`)* | `0.50/0.25 mm`, `0.60/0.30 mm` *(min drill `0.15 mm`)* | **`0.200 mm`** `J1` mask dam *(2× JLCPCB `0.10 mm` ENIG min)* | **4 Layers · `1.6 mm` FR-4 · `JLC04161H-7628` (or default 4L) · Surface Finish: `ENIG (1U")` · Via Covering: `Tented` (NO VIPPO needed!)** · Upload [`board/fab/gerbers/`](../../board/fab/gerbers/) + drills + [`board-jlcpcb-bom.csv`](../../board/fab/board-jlcpcb-bom.csv) + [`board-jlcpcb-cpl.csv`](../../board/fab/board-jlcpcb-cpl.csv); `J20`–`J28` (`CBJ70` 3-lug TRB THT jacks) are hand-soldered post-clean. |
| **2. Passive Faraday Triaxial Bulkhead**<br/>[`board/bulkhead.kicad_pcb`](../../board/bulkhead.kicad_pcb) | `144.0 × 57.0 mm` *(`TOJOIN MS4345-C` `60.06.050.0075` 12-hole slot; `2` boards/box, fit-verified)* | **PASS** (`0` DRC, `0` unconn, **`0` SMT parts**, **`0` `via_in_pad`**) | Solid 4L `CHASSIS_GND` (`>= 0.60 mm` `J40` moat) | `0.70/0.35 mm` Faraday fence | `5 × D3` (`Ø12.83 mm`, `+5.54 mm` flat) `Edge.Cuts` `BJ78` cutouts | **Bare-PCB Fab Only (`4 Layers · 1.6 mm · ENIG 1U" · Tented Vias`, `5` pcs = `2` boxes × `2` slots + `1` spare, no PCBA needed)** — upload [`board/fab/bulkhead/gerbers/`](../../board/fab/bulkhead/gerbers/) + drills; [fit-check gauge STL](../../board/fab/bulkhead/bulkhead-fit-check.stl) verifies `D3` anti-rotation flats and `5/8"` rear-nut clearance. Passive female-to-female `BJ78` passthroughs, `J40` header, and `Würth 3021001` `B.Cu` EMI gasket install by hand. |
| **3. Keithley `2600B` Rear Triax Adapter**<br/>[`board/smu_triax.kicad_pcb`](../../board/smu_triax.kicad_pcb) | `58.0 × 28.5 mm` *(inline `Ch A` & `180°` `Ch B` rear Phoenix-to-3-lug-triax)* | **PASS** (`0` DRC, `0` unconn, **`0` SMT parts**, **`>= 1.50 mm` copper clearance at `42 Vpk` outside JP1**) | `0.350 mm` / `>= 0.300 mm` (`>= 1.50 mm` to `CHASSIS_GND` outside the `0.84 mm` JP1 pad gap) | `0.60/0.30 mm` `GUARD` & Faraday stitch | `2 × Ø2.40 mm` NPTH J1 flange holes (`45.72 mm` span) | **Bare-PCB Fab Only (`4 Layers · 1.6 mm · ENIG 1U" · Tented Vias`, `5` pcs = `2` `2602B` SMUs × `2` ch + `1` spare, no PCBA needed)** — upload [`board/fab/smu_triax/gerbers/`](../../board/fab/smu_triax/gerbers/) + drills; hand-solder `J1` (vertical `1825750` receptacle on `B.Cu`), `3 × CBJ70` (`J2`–`J4` on `F.Cu`), `J5` (`M3` `LO` lug), and `JP1`, then enclose in the 3D-printed nested Faraday STLs under [`board/fab/smu_triax/`](../../board/fab/smu_triax/). |
| **4. Surrogate Metrology Mezzanine (`cal_cob` v2)**<br/>[`board/cal_cob.kicad_pcb`](../../board/cal_cob.kicad_pcb) | `43.0 × 46.75 mm` | **PASS** (`0` DRC, `0` unconn, **`0` `via_in_pad`**, diff-net via drill-to-drill `>= 0.50 mm`) | `0.140 mm` / `>= 0.150 mm` | `0.45/0.25 mm` (`0` via-in-pad) | **`0.200 mm`** `J1` mask dam (`0` mask slivers) | **4 Layers · `1.6 mm` · `ENIG (1U")` · `Tented` Vias (NO VIPPO)** · Clears JLCPCB's `20 × 20 mm` single-board PCBA floor natively; upload [`board/fab/cal_cob/gerbers/`](../../board/fab/cal_cob/gerbers/) + drills + [`cal_cob-jlcpcb-bom.csv`](../../board/fab/cal_cob/cal_cob-jlcpcb-bom.csv) + [`cal_cob-jlcpcb-cpl.csv`](../../board/fab/cal_cob/cal_cob-jlcpcb-cpl.csv) (`J1` `74`-pad `70DP` on `B.Cu`, active SPI + passives on `F.Cu`; Bucket 3 guarded parts hand-installed post-clean). |

> **Mandatory JLCPCB CAM Remark (Preserve Guarded Bare-ENIG Solder-Mask Openings):**
> Include this note in the JLCPCB order remark box for all four boards:
> `"Keep all solder-mask openings exactly as drawn in Gerber F.Mask and B.Mask — do NOT cover exposed bare-ENIG guard rings, triaxial shield bays, or perimeter Faraday gasket strips with solder mask."`
> Generic DFM heuristics (`mask_to_copper`, `single_pad_net` on the `< 5 fA` `S4` open-circuit witness and `J40` interlock feedthroughs, and `silk_ref_obscured` on hidden reference text inside bare-gold guarded bays) reflect intentional low-leakage electrometer geometry.

---

## 2. Turnkey Assembly Files Committed Under `board/fab/`

Running `python3 scripts/board_pcb.py --write --fab` and `python3 scripts/cal_cob_pcb.py --write --fab` deterministically emits both standard KiCad exports and turnkey JLCPCB SMT upload files:

- [`board/fab/board-jlcpcb-bom.csv`](../../board/fab/board-jlcpcb-bom.csv) — `33` unique `(Footprint, LCSC Part #)` SMT turnkey lines (`98` SMT components per motherboard; merges multi-value lines sharing one LCSC SKU so JLCPCB never leaves duplicate-SKU lines unticked).
- [`board/fab/board-jlcpcb-cpl.csv`](../../board/fab/board-jlcpcb-cpl.csv) — `98` 1:1 matched top-side SMT placements (`Designator,Val,Package,Mid X,Mid Y,Rotation,Layer`) with JLCPCB orientation offsets applied (`SOT-23-3 / SOD-323 / D_SMA +180°`, `SOT-23-6 / SOIC / TSSOP / DFN / QFN +270°`). Always visually confirm pin-1 dots in JLCPCB's 3D placement preview before submitting.
- [`board/fab/cal_cob/cal_cob-jlcpcb-bom.csv`](../../board/fab/cal_cob/cal_cob-jlcpcb-bom.csv) & [`board/fab/cal_cob/cal_cob-jlcpcb-cpl.csv`](../../board/fab/cal_cob/cal_cob-jlcpcb-cpl.csv) — `19` unique `(Footprint, LCSC Part #)` SMT turnkey lines covering all `27` Bucket-1 LCSC SMT parts on `cal_cob` (`J1` `70DP` on `Bottom`, `U1` `STM32G031G8U6`, `U2/U3` `ULN2003LVPWR`, `J2` `PZ1.27-2x5P`, `Q1` `BSS138`, `R3`, `C4`, and all `19` supporting passives on `Top`, excluding the `22` Bucket-3 post-clean relays and ultra-high-Z/porcelain standards).
- [`board/fab/board-bom.csv`](../../board/fab/board-bom.csv) & [`board/fab/board-pos.csv`](../../board/fab/board-pos.csv) — Full populated schematic BOM (including the `LCSC` column for LCSC-orderable THT connectors/headers alongside Bucket 3 parts) and full KiCad component position table.

---

## 3. Key Component Verifications from Live LCSC Catalog Audit

1. **True `3.0 mm` Wafer.space `70DS` Mezzanine Receptacle (`J1` = `C19089292`):**
   - `C19089292` is the exact **`3.0 mm` HCTL `HC-PBB40C-70DS-0.4V-3.0-02`** receptacle (`1,616` in stock on LCSC, `$0.81`), replacing the `2.0 mm` `C19089262` (`HC-PBB40C-70DS-0.4V-2.0-02`) citation so the mated COB clears nearby passives by an extra `+1.0 mm` on the identical 70-pad land pattern. Mates with universal COB plug **`C19089236`** (`313` in stock) / **`C55084521`** (`5,000` in stock).
2. **Active In-Stock SKUs for Power & Monitor ICs (`U2`, `U3`, `U4`, `U5`, `U6`):**
   - `U2` (`LMR16006YQ5`): **`C962072`**; `U3` (`LT3045EDD#TRPBF`): **`C514420`** (or `-40..125 °C` industrial grade **`C580013`**, `1,342` in stock); `U4` (`INA228AIDGSR`): **`C2887910`**; `U5` (`TLV9062IDR`): **`C398355`**; `U6` (`LM75BD,118`): **`C34565`**.
3. **PUMP_OUT Divider Bottom Resistor (`R56 = 400 kΩ 0.1% 0603`):**
   - Schematic keeps exact `400k` (`5:1` divider with `1.6 MΩ` `R55`, zero silent ratio drift) and leaves `R56` for post-clean hand-population with **`Yageo RT0603BRD07400KL`** (`400 kΩ ±0.1%`, Bucket 3). If turnkey-populating on JLCPCB instead, standard E96 **`402 kΩ ±0.1%` (`C218017`, `1,341` in stock)** shifts the ratio by `+0.4%` when calibrated in firmware.
4. **Gold-Contact HV Program Relays (`K1–K3` = `TE / Schrack RY611005`):**
   - Order gold-clad **`TE RY611005`** (`5 V` coil, `1 Form C`, `RM3.2mm`) from DigiKey/Mouser (Bucket 3) for dry-switching low-current `VPP` / `PUMP_OUT` paths reliably.
5. **Active `cal_cob` v2 Surrogate Metrology Mezzanine (`U1`, `U2/U3`, `J2`, `Q1`, `R3`, `C4`, `K1–K18`):**
   - `board/cal_cob.kicad_pcb` (`43.0 × 46.75 mm`, `49` BOM components) pairs **`STM32G031G8U6` (`C432211`, `UFQFN-28`)**, **`2 × TI ULN2003LVPWR` (`C2870605`, `TSSOP-16`, `0.65 mm` pitch)**, **`PZ1.27-2x5P` SWD header (`C41376037`)**, **`BSS138` reference NMOS (`C52895`)**, **`Panasonic ERA-3VRW1001V` `1.000 kΩ ±0.05%` `10 ppm/°C` (`C1863024`)**, and **`Yageo CC0603FRNPO9BN101` `100.0 pF ±1%` `C0G` (`C513648`)** on JLCPCB/LCSC with **`18 × 3.0 V`-coil `Standex-Meder CRF03-1A`** (`2.25 V` guaranteed pull-in on `3.3 V`, `>= 10 TΩ` coaxial-shielded reed relays; Bucket 3) rather than `5 V`-coil `CRF05-1A`.

---

## 4. Bucket 1 — JLCPCB Turnkey PCBA & LCSC Cart Parts (Verified In Stock)

| Board(s) | Designators (`64`-Signal `board`) | Qty/Bd (`2` Benches) | Verified LCSC ID | MPN / Specification | Feeder | Live Stock | Unit $ |
| :--- | :--- | :---: | :--- | :--- | :---: | :---: | :---: |
| `board` | `J1` | `1` (`2`) | **`C19089292`** *(3.0 mm)* | `HCTL HC-PBB40C-70DS-0.4V-3.0-02` | Ext | `1,616` | `$0.81` |
| `cal_cob` | `J1` | `1` (`3`) | **`C19089236`** *(or `C55084521`)* | `HCTL HC-PBB40C-70DP-0.4V-02` (`B.Cu` plug) | Ext | `313` *(5,000)* | `$0.62` |
| `board` | `U2` | `1` (`2`) | **`C962072`** | `TI LMR16006YQ5DDCRQ1` (`SOT-23-6`) | Ext | `86` | `$4.18` |
| `board` | `U3` | `1` (`2`) | **`C514420`** *(or `C580013`)* | `ADI LT3045EDD#TRPBF` (`DFN-10-1EP`) | Ext | `504` *(1,342)* | `$6.08` |
| `board` | `U4` | `1` (`2`) | **`C2887910`** | `TI INA228AIDGSR` (`VSSOP-10`) | Ext | `2,425` | `$4.74` |
| `board` | `U5` | `1` (`2`) | **`C398355`** | `TI TLV9062IDR` (`SOIC-8`) | Ext | `177,826` | `$0.06` |
| `board` | `U6` | `1` (`2`) | **`C34565`** | `NXP LM75BD,118` (`SOIC-8`) | Ext | `1,179` | `$0.69` |
| `board` *(5 V bag)* | `U10–U22` | `13` (`DNP` + `25` loose) | **`C7843`** | `TI SN74LVC1T45DBVR` (`SOT-23-6`, spare for `5 V` I/O) | Loose / Ext | `185,939` | `$0.04` |
| `board` | `D1–D13` | `13` (`26`) | **`C19224`** | `Nexperia PESD5V0S1BA,115` (`SOD-323`) | Ext | `43,902` | `$0.04` |
| `board` | `D14–D16` / `D17–D19` | `3` / `3` (`6` / `6`) | **`C8678`** / **`C2128`** | `SS34` (`SMA`) / `1N4148WS` (`SOD-323`) | **Basic** | `1.7M` / `4.7M` | `$0.01` |
| `board` | `D20, D21` | `2` (`4`) | **`C134965`** | `Diodes Inc. SMAJ18A-13-F` (`SMA`) | Ext | `6,254` | `$0.12` |
| `board` | `L1` | `1` (`2`) | **`C2044314`** | `Bourns SRN6045TA-220M` (`22 µH`) | Ext | `2,706` | `$0.20` |
| `board` | `Q1` / `Q2–Q5` | `1` / `4` (`2` / `8`) | **`C15127`** / **`C8545`** | `AO3401A` (`SOT-23`) / `2N7002` (`SOT-23`) | **Basic** | `849k` / `5.2M` | `$0.02` |
| `board` | `R41` | `1` (`2`) | **`C246744`** | `RALEC RTT05R082FTP` (`82 mΩ 1% 0805`) | Ext | `46,523` | `$0.01` |
| `board` | `R37` / `R38` (`LT3045` `R_SET`) | `1` / `1` (`2` / `2`) | **`C327457`** / **`C861451`** | `33 kΩ 0.1% 0603` / `50 kΩ 0.1% 0603` | Ext | `59k+` | `< $0.04` |
| `board` | `C1–C8` (`6` cap SKUs, `5` merged BOM rows) | `8` (`16`) | **`C14663`** (`100n`, **Basic**), **`C326057`** (`10u 0603`), **`C54157530`** (`10u/25V 1206`), **`C7393980`** (`22u/10V 1206`), **`C380365`** (`4.7u 1206`) | `Samsung` / `Yageo` X7R/X5R MLCCs | 1 Basic + 4 Ext | `5.7k–46M` | `< $0.04` |
| `board` | `R1–R58` excl. `R37,R38,R41,R56` (`12` resistor SKUs) | `54` (`108`) | `9` **Basic** (`C21189` `0R`, `C22936` `1R`, `C22775` `100R`, `C23162` `4.7k`, `C25804` `10k 0603`, `C17414` `10k 0805`, `C22790` `12k`, `C22984` `30k`, `C25803` `100k`) + `3` **Ext** (`C22965` `270k`, `C137765` `240k`, `C22770` `1.6M`) | `Uni-Royal` / `Yageo` `1%` SMD resistors | 9 Basic + 3 Ext | `35k–40M` | `< $0.01` |
| `cal_cob` | `U1` / `U2, U3` / `J2` / `Q1` | `1` / `2` / `1` / `1` (`3` / `6` / `3` / `3`) | **`C432211`** / **`C2870605`** / **`C41376037`** / **`C52895`** | `STM32G031G8U6` (`UFQFN-28`) / `TI ULN2003LVPWR` (`TSSOP-16`) / `PZ1.27-2x5P` (`1.27 mm` SMD SWD) / `BSS138` (`SOT-23`) | 1 Basic + 3 Ext | `3,261–1.2M` | `$0.02–$0.95` |
| `cal_cob` | `R3` (`1.000k 0.05%`), `C4` (`100p 1% C0G`), `R2,R4,R6–R9,R13–R19`, `C1,C2,C6–C9` (`21` passives) | `21` (`63`) | **`C1863024`** (`ERA-3VRW1001V` `1k 0.05%`), **`C513648`** (`CC0603FRNPO9BN101` `100p 1%`), **`C23345`** (`22R`), **`C17407`** (`100k 0805`), **`C17959`** (`220R 1206`), **`C137345`** (`3.3k 0.1%`), **`C137360`** (`10k 0.1%`), **`C107120`** (`20k 0.1%`), **`C137388`** (`49.9k 0.1%`), **`C105677`** (`100k 0.1%`), **`C25803`** (`100k`), **`C25804`** (`10k`), **`C15849`** (`1u`), **`C14663`** (`100n`) | `Panasonic` / `Yageo` / `Samsung` `0603`–`1206` | Basic + Ext | `3.1k–46M` | `$0.01–$0.32` |
| `board` *(LCSC loose THT bag)* | `J30–J36` (`7×` THT `50 Ω` SMA), `J3–J7` (`5×` `2P` `5 mm`), `2.54 mm` headers `J2, J8–J12, JP1–JP13` | `30` (`60`) | **`C3174425`** (`Amphenol 132134`, `$3.13`), **`C474881`** (`2P 5 mm`), **`C32713261`** (`1×02`), **`C49257`** (`1×03`), **`C5383109`** (`2×10`), **`C5383110`** (`2×16`), **`C25503139`** (`2×18`) *(+ `3×` **`C474882`** `3P 5 mm` interlocking if not buying `Phoenix 1729199` for `J13`)* | `Amphenol` / `KEFA` / `HX` THT connectors | Loose bag | `1,686–381k` | `$0.01–$3.13` |

---

## 5. Bucket 3 — External Parts to Order Separately (DigiKey / Mouser / Trompeter / PJRC)

These specialty electrometer, 3-lug triaxial, and post-deflux components are **not placed by JLCPCB PCBA**. Hand-install guarded-zone connectors after ultrasonic/immersion cleaning with `99.9%` anhydrous electronic/HPLC-grade IPA and an `80 °C` bakeout (handling only by board edges with powder-free nitrile gloves so zero flux residue bridges the `< 20 fA` bare-ENIG guard rings):

| Part Category | Exact MPN | Fitted (`2` Benches + `2` `smu_triax` + `3` `cal_cob`) | Recommended Buy Qty | Vendor / Catalog |
| :--- | :--- | :---: | :---: | :--- |
| **3-Lug TRB Vertical THT Virgin-PTFE PCB Jacks (`board J20–J28`, `smu_triax J2–J4`)** | **`Cinch / Trompeter CBJ70`** *(or pin-compatible Virgin-PTFE 3-lug TRB vertical THT PCB jack)* | `24` (`2 × 9` motherboards + `2 × 3` `smu_triax` adapters) | **`30–100`** | DigiKey / Mouser / OEM Virgin-PTFE 3-lug TRB supply *(eliminates `45×` guarded SMT SMAs)* |
| **Passive Female-to-Female 3-Lug TRB Bulkhead Feedthroughs (`bulkhead J1–J5`, `2` boards/box)** | **`Cinch / Trompeter BJ78`** *(or pin-compatible Virgin-PTFE 3-lug TRB female-to-female `D3` passthrough)* | `18–20` (`2 × [9 active + 1 spare]`) | **`22–25`** | DigiKey / Mouser / OEM Virgin-PTFE 3-lug TRB supply (`D3` `Ø12.83 mm`, `+5.54 mm` flat cutout) |
| **Keithley `2600B` Rear Triax Adapter Hardware & Faraday Liner (`smu_triax J1, J5, JP1`)** | **`Phoenix Contact 1825750`** (`ICV 2,5/ 8-GF-5,08` vertical PCB receptacle for `1825378`) + `M3` ring lug + optional `4 mm` J5 banana lead for chassis-bonded LO + **Multi3D Electrifi** (`0.75 mm` inner liner STLs, `~12 g`/pair) + **PETG / PC Blend / ASA** (`2.6/3.6 mm` 4-latch snap-fit outer shell STLs) | `2` sets per `2602B` SMU | **`4` sets + `100 g` Electrifi** | DigiKey / Mouser / Multi3D. Check the instrument's mating plug and pin-1 orientation before ordering. [Phoenix Contact 1825750 drawing](https://www.datasheetarchive.com/datasheet/1825750/Phoenix-Contact?term=1825750&version=1) |
| **Interior (`0.3 m`) & Exterior (`1.0 m`) 3-Lug TRB Male-to-Male Low-Noise Triax Cables** | **`0.3 m` (`bulkhead <-> board J20–J28`)** + **`1.0 m` (`SMU / smu_triax <-> bulkhead`)** 3-lug TRB `TRX-316` / `Keithley 7078-TRX` / `Pomona 5223` | `18 × 0.3 m` (`2 × 9`) + `8–10 × 1.0 m` | **`20 × 0.3 m` + `10 × 1.0 m`** | DigiKey / Mouser / OEM 3-lug TRB cable assembly *(end-to-end 3-lug triax; eliminates guarded SMA jumpers)* |
| **Gold-Contact SPDT HV Program Relays (`board K1–K3`)** | **`TE / Schrack RY611005`** (`5 V` coil, Au contacts, `RM3.2mm`) | `6` (`2 × 3`) | **`10`** | DigiKey `PB1093-ND` / Mouser `655-RY611005` |
| **`400 kΩ ±0.1%` `0603` PUMP_OUT Divider (`board R56`)** | **`Yageo RT0603BRD07400KL`** *(exact `5:1` ratio with `1.6 MΩ` `R55`)* | `2` (`2 × 1`) | **`25`** | DigiKey / Mouser *(or `402 kΩ 0.1%` LCSC `C218017` + cal)* |
| **9-Position `5.00 mm` Guard Shield Strap Terminal (`board J13`)** | **`Phoenix Contact 1729199`** (`MKDS 1,5/ 9-5,08` / `5,00`) | `2` (`2 × 1`) | **`4`** | DigiKey / Mouser *(or interlock `3×` LCSC `C474882`)* |
| **`100 GΩ` `1206` Electrometer Reference (`cal_cob R1`, `ADDR=2`)** | **`Ohmite HVC1206T1009JET`** (`100 GΩ ±5%`) | `3` (`3 × 1`) | **`10`** | DigiKey / Mouser `588-HVC1206T1009JET` |
| **`1.00 GΩ` `0805` Antifuse Reference (`cal_cob R5`, `ADDR=3`)** | **`Ohmite HVC0805T1007FET`** (`1.00 GΩ ±1%`) | `3` (`3 × 1`) | **`10`** | DigiKey / Mouser `588-HVC0805T1007FET` |
| **Coaxial `10 TΩ` `3.0 V` Reed Relays (`cal_cob K1–K18`)** | **`Standex-Meder CRF03-1A`** (`3.0 V` coil, `2.25 V` pull-in, `< 0.2 pF`, `< 50 mΩ`) | `54` (`3 × 18`) | **`65`** | DigiKey `374-CRF03-1A` / Mouser `876-CRF03-1A` |
| **`10.0 pF ±0.05 pF` Hi-Q Porcelain `C0G` Standards (`cal_cob C3, C5`)** | **`Murata GJM1885C1H100WB01D`** (`10.0 pF ±0.05 pF` `0603`, `F4` witness + `ADDR=452`) | `6` (`3 × 2`) | **`20`** | DigiKey `490-6076-1-ND` / Mouser `81-GJM1885C1H100WB1D` |
| **Controller MCU + Socket Strips (`board U1`)** | **`PJRC TEENSY41`** + `2× Samtec SSW-124-01-G-S` per board | `2` sets | **`3` sets** | PJRC / DigiKey `DEV-16771` *(cut `VIN–VUSB` pad)* |
| **Interior `50 Ω` Coax SMA-M to SMA-M Jumpers (`150–250 mm`, `J30–J36 <-> CH1–CH7`)** | `RG316` or `RG405` PTFE `50 Ω` `SMA-M` to `SMA-M` *(non-guarded RF/program/bias ports `J30–J36` to box `CH1–CH7` SMAs)* | `14` (`2 × 7` coax) | **`16`** | DigiKey / Mouser |
| **Conductive Fabric-Over-Foam Bulkhead EMI Gasket (`bulkhead B.Cu` flange)** | **`Würth Elektronik 3021001`** (`WE-LT` `10 × 1 × 1000 mm` Ni/Cu fabric-over-foam, conductive PSA) | `~1.44 m` (`4` boards × `0.36 m`) | **`2` strips** (`2 m`) | DigiKey `732-3137-ND` / Mouser `710-3021001` *(matches factory `60.06.050.0075` inner EMI gasket)* |
| **Faraday Enclosure, `0.6"` Silicone Feet & M3 Hardware** | **`TOJOIN MS4345-C`** (`2×`, includes `CH1–CH8` SMAs + `79PS` USB/DC filter), `0.6"` (`15.2 mm`) Subble / `3M SJ5012` feet (`1` pack), `M3×6` screws | `2` boxes + `8` feet + `48` M3 | **`2` boxes + `1` pack** | TOJOIN / DigiKey / McMaster *(use factory `60.06.050.0075` screws on `2` vertical slots/box)* |
