# gf180-ws-run3 — Two-Slot GF180MCU Automated Silicon Characterization Campaign

![Two-Slot Layout Overview — Slot A (A.4) & Slot B (B.0)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/overview.png)

2AM Logic's open-silicon characterization campaign on the **wafer.space GF180MCU Run 3** shuttle (`180 nm` CMOS, `gf180mcuD`, 5-metal `11 kÅ` `Metal5`, Option-B MIM, 3.3 V / 5 V / 10 V devices; GDS due **2026-12-16**).

Instead of treating an open-source shuttle tapeout as an isolated demonstrator, this repository pairs **two 100%-pin-compatible full `1x1` dies** (**`25.83 mm²` combined core area**) with a **calibrated 3-board guarded Kelvin chip-on-board (COB) test fixture** and an **unattended Python/SCPI/TSP measurement stack (`wsboard`)** — closing the quantitative loop between unvalidated open-PDK models (`sm141064.ngspice`, `OpenRCX`, `mcu7t5v0` Liberty, and unstated MPW defect/reliability parameters) and automated silicon data with **zero flying wafer probes**.

- **Full Scientific Program, Procurement & Experiment Plan:** [`docs/scientific-goals.md`](docs/scientific-goals.md)
- **Cross-Stack Silicon-to-Host Formal Verification (`Lean 4` + `Yosys/Z3`):** [`docs/formal-verification.md`](docs/formal-verification.md) and [`formal/README.md`](formal/README.md)
- **Post-LVS Silicon-Assurance, Physical ERC & Mixed-Signal GLS/`ngspice` Signoff:** [`docs/silicon-assurance-audit.md`](docs/silicon-assurance-audit.md) and [`docs/analog-and-gls-signoff.md`](docs/analog-and-gls-signoff.md)
- **Live Die Layout Releases (`Slot A (A.4)`, `Slot B (B.0)`, and Rolling 2-Up Showcase):** [GitHub Releases](https://github.com/2AMLogic/gf180-ws-run3/releases)
- **3-Board Guarded Kelvin Test Fixture (`board`, `bulkhead`, `cal_cob`):** [`board/README.md`](board/README.md) · **JLCPCB Ordering & LCSC/Distributor BOM Guide:** [`docs/board/jlcpcb-ordering.md`](docs/board/jlcpcb-ordering.md)
- **Automated Host Library, Safety Sequencer & Hardware `LIST`-Sweep CLI (`wsboard`):** [`host/README.md`](host/README.md) and [`firmware/README.md`](firmware/README.md)

This repository was created from the [wafer.space project template](https://github.com/wafer-space/gf180mcu-project-template) (Apache-2.0, upstream commit `64eb55cdb145`). The template's own instructions are preserved in [`docs/TEMPLATE-README.md`](docs/TEMPLATE-README.md), and the LibreLane + precheck build harness lives under [`layout/`](layout/README.md) (adapted from `gf180-cryo-char`).

---

## 1. The Two-Die Concept (`Slot A` + `Slot B` on One Shared 74-Pad Ring)

Each `1x1` slot measures **`3,932 × 5,122 µm`** (`20.14 mm²` die) with a **`3,048 × 4,238 µm`** (`12.92 mm²`) core inside a **74-pad** COB frame (`56` signal + `18` power/ground: `17` south, `20` east, `17` north, `20` west in `librelane/slots/slot_1x1.yaml`; `NUM_*_PADS` in `src/slot_defines.svh` sums to `72` only because `src/chip_top.sv` instantiates clock and reset separately).

Both **Slot A** and **Slot B** use the **exact same 74-pad assignment** ([`docs/pad-table.md`](docs/pad-table.md) / `docs/board/pinmap.csv`), so **one** physical test motherboard, **one** Faraday triaxial bulkhead, **one** Teensy 4.1 firmware image, and **one** `wsboard` host driver characterize both chips automatically (identifying the mated COB via `CS_N_AUX` `SLOT_ID`):

| Asset | Current Status | Core Footprint & Blocks | Primary Scientific Role |
| :--- | :--- | :--- | :--- |
| **3-Board COB Fixture + `wsboard`** | **Committed on `main`** ([`board/`](board/README.md), [`firmware/`](firmware/README.md), [`host/`](host/README.md)) | `board.kicad_pcb` (`240 × 180 mm`), `bulkhead.kicad_pcb` (`220 × 90 mm`), `cal_cob.kicad_pcb` (`43.0 × 46.75 mm` 4-layer `1.6 mm` ENIG Active SPI + `18 × CRF03-1A` `10 TΩ` coaxial-guarded reed-relay Surrogate Metrology Mezzanine; `0` DRC, `0` via-in-pad / `0` VIPPO across all 3 PCBs), `Teensy 4.1` USB bridge, `wsboard` Keithley-TSP & SCPI `LIST` sweep engine | Establishes the `< 20 fA` guarded open leakage floor ($F_{95}$), switched `510/511/1/2/3/452/454/256` Kelvin/fA/pA/C0G/MOSFET calibration standards, `<= 20 µW` cold-COB short protection, and `~21 ms/point` unattended hardware-timed sweeps |
| **Slot A (`Release A.4`)** | **Triple-certified on `main` & `17/17` verified on `platform.wafer.space`** ([`tag A.4`](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/A.4), `layout/die.json` -> `20261209-060743-75081fb-a4-r6c-signoff`: `chip_top.gds` `sha256: 1561ab983c51...`, `176,755,904` B, `90.31%` core util, `0` XOR, `0` DRC, `0` Overlap, `0` Netgen LVS, `0 / 0 / 0 / 0 / 0` `wafer-space/gf180mcu-precheck --cob` `20261209-060940-75081fb-a4-r6c-signoff`, `250/250` circuits & `534,904/534,904` devices Foundry `gf180mcu.lvs` `20261209-060941-75081fb-a4-r6c-signoff`, `0/9` corner STA violations: `+4.023 ns` setup / `+0.076 ns` hold, `0` ERC/Kelvin/EM findings, `3/3` SDF GLS & `ngspice` `PASS`) | `10.42 mm²` across 8 hard macros + `38,669` stdcells: `cryo-char` v2 (`45/45` macros, `386/386` SPICE-verified DUTs + `511` 4-wire star bridge), `rf-char` v2.1 (`3.08 mm²`, AC-coupled `/2../32` dividers), `1,024c` `antifuse` (`12` splits), `64b` `efuse-otp`, `charge-pump`, `current-adc`, and **NIST SP 800-90B `SHA-256` `TRNG`** | **Broad device & statistical physics (`Q1`, `Q2`, `Q5`–`Q7`):** 5-flavor MOSFET $g_m/I_D$ & subthreshold surfaces, areal-vs-perimeter MIM/MOS $C(V)$, baseline GHz spirals/T-lines/substrate crosstalk, `1,024`-cell gate-oxide breakdown, sub-nA current digitization, and physical jitter min-entropy |
| **Slot B (`Release B.0`)** | **Triple-certified & `17/17` verified on `platform.wafer.space`** ([`tag B.0`](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/B.0) on `feature/release-b0` -> `20261209-004955-85e1b93-b0-r5-signoff`: `chip_top.gds` `sha256: fdc5c2fc2627...`, `170,182,570` B, `91.50%` core util, `0` XOR, `0` DRC, `0` Overlap, `0` Netgen LVS, `0 / 0 / 0 / 0 / 0` `wafer-space/gf180mcu-precheck --cob` `20261209-005150-85e1b93-b0-r5-signoff`, `229/229` circuits & `409,834/409,834` devices Foundry `gf180mcu.lvs` `20261209-005151-85e1b93-b0-r5-signoff`, `0/9` corner STA violations: `+11.951 ns` setup / `+0.289 ns` hold, `0` ERC/Kelvin/EM findings, `3/3` SDF GLS & `ngspice` `PASS`) | `10.92 mm²` across 8 hard macros + `22,008` stdcells: expanded `rf-char` v3 (`4.20 mm²`, `146` DUTs, AC-coupled `/2../32` dividers), `yield-mismatch-char` (`3.96 mm²`: `1,024/1,024`-verified `510/511` Kelvin decoder, 3-site `DEF-*` yield & `28,800` vias, `80` Pelgrom pairs, Liberty/PDN/$R_\theta$), `256b` `efuse-otp`, `1,024c` `antifuse`, `charge-pump` + **64-step SPI HV load**, `current-adc` | **RF scaling, MPW yield ($D_0$), Pelgrom mismatch & PDN science (`Q1`, `Q3`–`Q6`, `Q8`):** `d_in = 80..180 µm` + PGS + differential spirals, 1- vs. 2-sided gate-$R_g$, stacked `M4+M5` T-lines, `OpenRCX` coupled-wire benchmarks, Pelgrom `ABBA`/`AB` slopes, shuttle $D_0$ bounds, Liberty derating, dynamic PDN droop, and lateral thermal $R_\theta$ |

> **Two-slot baseline & triple-signoff parity:** `main` (`layout/die.json`, `src/`, `ip/`, `librelane/pdn/pdn_cfg.tcl`) tracks the final triple-certified **Slot A ([`Release A.4`](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/A.4), `1561ab983c51...`)** silicon stream, paired with **Slot B ([`Release B.0`](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/B.0), `fdc5c2fc2627...`)** on `feature/release-b0`. Both dies are `17/17` server-verified on `platform.wafer.space` with `0` Magic/KLayout XOR, `0 / 0 / 0 / 0 / 0` `wafer-space/gf180mcu-precheck --cob` (`CheckPadMask=pass`), `100%` circuit & device match in whole-die Foundry `gf180mcu.lvs` across **`944,738` combined devices** (`534,904` Slot A + `409,834` Slot B, verified against `--break-pin` open-pin negative controls), `0` post-LVS SPICE/ERC/Kelvin/EM findings (`11.20 µm` `81`-cut `VPROG` + `9`-cut/`6`-cut HV straps), and `6/6` passing 3-corner 4-state SDF GLS + 3-corner `ngspice` BSIM3v3 loop audits ([`docs/silicon-assurance-audit.md`](docs/silicon-assurance-audit.md), [`docs/analog-and-gls-signoff.md`](docs/analog-and-gls-signoff.md)).

<details>
<summary>In-tree version manifest status (<code>docs/versions.json</code>; release archives and renders are published on GitHub Releases <code>A.4</code>, <code>B.0</code>, and <code>layout-latest</code>)</summary>

<!-- BEGIN SHIPPABLE VERSIONS -->
No versioned shippable GDS has been recorded yet (`A.0` Spot build and COB precheck are recorded via `python3 scripts/record_version.py record --version A.0 ...`).
<!-- END SHIPPABLE VERSIONS -->

</details>

### Upstream Block Repositories & Priority Order

Each silicon macro is designed and DRC/LVS-verified in its own repository and arrives here at a pinned commit (`Assemble, don't design`). Space and pads follow a strict priority order so a lower-priority block is cut before a higher-priority block is reduced:

| Priority | Measurement Domain | Upstream Repository |
| :---: | :--- | :--- |
| **1** | Gate-oxide antifuse breakdown array (`32×32`, `1,024` cells across `12` splits) + sub-nA current-to-frequency converter | [gf180-antifuse](https://github.com/2AMLogic/gf180-antifuse) & [gf180-current-adc](https://github.com/2AMLogic/gf180-current-adc) |
| **2** | 5-flavor DC/CV device characterization catalog (`386` specimens, `gf180mcuD` port of a published SKY130 test tile) | [gf180-cryo-char](https://github.com/2AMLogic/gf180-cryo-char) |
| **2** | Self-instrumented GHz RF passives/actives (`LC` spirals, gate-$R_g$, `1–3 mm` T-lines, `OpenRCX` combs, substrate isolation) | [gf180-rf-char](https://github.com/2AMLogic/gf180-rf-char) |
| **2 (Slot B)** | 3-site BEOL/oxide defect-density arrays (`DEF-*`), `80` Pelgrom `ABBA`/`AB` matched pairs, Liberty/gradient ROs, dynamic PDN & thermal-$R_\theta$ sensors *(candidate on `feature/release-b0`)* | Assembled in Slot B candidate branch |
| **3** | `10v0` high-voltage Dickson charge pump (+ candidate 64-step SPI resistive load on Slot B, `if-room`) | [gf180-charge-pump](https://github.com/2AMLogic/gf180-charge-pump) |
| **4** | Poly-silicide statistical eFuse OTP arrays (`64`-bit `8×8` on Slot A, `256`-bit `32×8` on Slot B, `if-room`) | [gf180-efuse-otp](https://github.com/2AMLogic/gf180-efuse-otp) |
| **5 (Slot A)** | Coprime starved-ring stochastic entropy macro + 2-block FIPS 180-4 `SHA-256` NIST SP 800-90B conditioner *(candidate on `feature/release-a4`)* | Assembled in Slot A candidate branch |
| **Padring** | Three bevel-safe padring-corner optical artworks (`0.00 mm²` core area consumed) | [gf180-chip-art](https://github.com/2AMLogic/gf180-chip-art) |

---

## 2. What Data We Expect to Collect (`Q1`–`Q8`)

Every structure across both dies is electronically addressed over SPI (`CS_N_SEL`, `CS_N_AUX`, `CS_N_AF`, `CS_N_EF`) and read out through either the on-die `250 MHz` frequency counter / `RO_OUT` or the 9-wire triaxial guarded Kelvin bus (`F1`–`F4`, `S1`–`S4`, driven `GUARD`):

1. **`Q1` — Probe-Free GHz RF Passive & Active Correlation:** Spiral inductance $L$ and tank startup across `d_in = 80..180 µm`, turns/width splits, center-tapped differential, and **Patterned Ground Shield (`PGS`) vs. unshielded** `Metal5` inductors (separating $L$ from $C_{\text{tank}}$ via co-located `1:1` CBCM + $\Delta C_{\text{ref}}$ frequency shift); `1`-sided vs. `2`-sided poly gate-contact resistance $R_g$ (`4×` theoretical reduction); `1 mm` & `3 mm` `M4`, `M5`, and stacked `M4+M5` transmission-line delay/R/C per mm; and `p+` guard-ring substrate crosstalk attenuation across `50..500 µm`.
2. **`Q2` — Empirical Analog Sizing Laws & Areal-vs-Perimeter Capacitance:** Full $I_D(V_G, V_D, V_B)$ and $g_m/I_D$ lookup tables across `328` geometries of `nfet_03v3`, `pfet_03v3`, `nfet_06v0`, `pfet_06v0`, and zero-$V_T$ native `nfet_06v0_nvt`; exact $C_A$ (areal) vs. $C_P$ (fringe) MIM/MOScap decomposition; and 4-wire Kelvin sheet/contact resistances across every unsalicided/salicided poly, diffusion, metal, and via flavor.
3. **`Q3` — Pelgrom Local Mismatch Slopes & Common-Centroid Efficacy:** $\sigma(\Delta V_{TH}) = A_{V_T}/\sqrt{WL}$ and $\sigma(\Delta \beta/\beta) = A_\beta/\sqrt{WL}$ across 4 device areas (`8×` $1/\sqrt{WL}$ lever arm) and 4 layout topologies (`ABBA` common-centroid vs. `AB` at `2, 10, 50 µm` spacing), plus matched poly-resistor $\sigma(\Delta R/R)$ and MIM/MOScap $\sigma(\Delta C/C)$.
4. **`Q4` — Shuttle Defect Density ($D_0$), Via Yield & Decap Fault Containment:** Empirical confidence bounds on MPW $D_0$ (`defects/cm²`) across `3` spatial sites per Slot B die (`M1..M4` min-width opens, min-space bridging combs, `28,800` Kelvin vias, `03v3`/`06v0` gate-oxide and Option-B MIM dielectric pinholes) plus ballasted decap oxide-short current containment.
5. **`Q5` — Non-Volatile OTP Breakdown & Weibull Reliability:** `2,048` gate-oxide antifuse bits (`V_BD`, Weibull slope $\beta$ of $t_{\text{BD}}(V_{\text{PP}})$, ballasted post-blow $R_{\text{on}}$ distribution, half-select disturb immunity) plus `320` poly-silicide eFuse bits (`64b` + `256b` `VPROG` blow yield & sense margin) per Slot A + Slot B pair.
6. **`Q6` — On-Chip HV Power Regulation & Sub-Nanoamp Current Digitization:** `10v0` charge-pump unloaded $V_{\text{out}}$, Thevenin $R_{\text{out}}$, and droop knee across 64 SPI-switched `ppolyf_u_1k_6p0` load steps (`0` to `~1.4 mA`), plus `current_adc` $f_{\text{out}}(I_{\text{in}})$ linearity and noise floor from `1 µA` down toward `10 fA`.
7. **`Q7` — Physical Stochastic Jitter Entropy vs. Proven NIST SP 800-90B Conditioning:** `1 Mbit` consecutive raw + `1,000 × 1,000` restart datasets scored with official NIST `ea_non_iid` across sample rate, $V_{\text{DD}}$, and temperature — testing on silicon the Lean-4-proven full-entropy boundary ($H_{\text{original}} \ge 0.375\text{ bit/sample}$ for `SHA-256` `512 -> 128`) and hardware RCT (`C=41`) / APT (`C=411`) health tests.
8. **`Q8` — Liberty Timing Derating, `OpenRCX` Accuracy, Dynamic PDN & Silicon Thermal $R_\theta$:** Post-layout `OpenSTA` (`min/nom/max`) vs. silicon ring periods across `inv_1`, `nand2_1`, `nor2_1`, `xor2_1`, RC-wire-loaded `buf_4`, and West/Center/East spatial gradient rings (`VDD = 3.0..5.5 V`); `1:1` CBCM fF measurements on `1×/2×/4×` coupled `M2..M5` combs vs. `OpenRCX` SPEF; stepped `1..15 mA` dynamic PDN droop & oscillator pulling; and lateral silicon thermal impedance $R_\theta$ (`K/W`) at `5 µm` & `50 µm` from an on-die poly heater.

---

## 3. Experimental Bench, JLCPCB Boards & Unattended Automation

The complete hardware and software measurement system is committed in this repository and tested in CI against firmware and RTL models before hardware assembly:

![3-Board Guarded Kelvin Test Fixture](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/fixture-overview.png)

| 1. Main Test Motherboard (`240 × 180 mm`) | 2. Faraday Triaxial Bulkhead (`220 × 90 mm`) | 3. Surrogate Metrology Mezzanine (`43.0 × 46.75 mm`) |
| :---: | :---: | :---: |
| [![Motherboard Top Render (F.Cu)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-top.png)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-top.png) | [![Bulkhead Exterior Render (BJ78 3-Lug Triax)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-outside.png)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-outside.png) | [![Surrogate Metrology Mezzanine Top Render (F.Cu)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-top.png)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-top.png) |
| [![Motherboard Bottom Render (B.Cu)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-bottom.png)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-bottom.png) | [![Bulkhead Interior Render (Guarded PTFE SMAs)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-inside.png)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-inside.png) | [![Surrogate Metrology Mezzanine Bottom Render (B.Cu 70DP Plug)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-bottom.png)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-bottom.png) |
| [Top Render (`F.Cu`)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-top.png) · [Bottom Render (`B.Cu`)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-bottom.png)<br/>[`board/fab/`](board/fab/) · [`BOM`](board/fab/board-bom.csv) · [`JLC BOM`](board/fab/board-jlcpcb-bom.csv) · [`JLC CPL`](board/fab/board-jlcpcb-cpl.csv) · [`PCB PDF`](board/fab/board-pcb.pdf) · [`Sch PDF`](board/build/board-sch.pdf) | [Exterior (`BJ78` 3-Lug Triax)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-outside.png) · [Interior (Guarded PTFE SMAs)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-inside.png)<br/>[`board/fab/bulkhead/`](board/fab/bulkhead/) · [`BOM`](board/fab/bulkhead/bulkhead-bom.csv) · [`PCB PDF`](board/fab/bulkhead/bulkhead-pcb.pdf) | [Top Render (`F.Cu` Active SPI & Guarded Relays)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-top.png) · [Bottom Render (`B.Cu` `70DP` Plug)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-bottom.png)<br/>[`board/fab/cal_cob/`](board/fab/cal_cob/) · [`BOM`](board/fab/cal_cob/cal_cob-bom.csv) · [`CPL`](board/fab/cal_cob/cal_cob-pos.csv) · [`PCB PDF`](board/fab/cal_cob/cal_cob-pcb.pdf) |

- **Three 4-Layer `1.6 mm` ENIG PCBs Ready for JLCPCB with Standard Tented Vias (`0` VIPPO Required; [`docs/board/jlcpcb-ordering.md`](docs/board/jlcpcb-ordering.md), [`board/fab/`](board/fab/)):**
  1. **Main Test Motherboard ([`board/board.kicad_pcb`](board/board.kicad_pcb), `240 × 180 mm`):** `70DS` COB mezzanine receptacle `J1`, socketed `Teensy 4.1`, `LT3045` low-noise supply + `INA228` I/V monitor + `LM75B` thermal sensor, 9 zero-via bare-ENIG guarded-shell Virgin-PTFE Gold SMAs (`J20`–`J28`), isolated south HV relay/protection bay, and `50 Ω` SMAs on `CLK_H`, `RO_OUT_H`, `IREF`, and `VCLAMP` ([Top](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-top.png) · [Bottom](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/test-pcb-bottom.png)).
  2. **Modular Faraday Bulkhead ([`board/bulkhead.kicad_pcb`](board/bulkhead.kicad_pcb), `220 × 90 mm`):** mounts to a `TOJOIN MS4345-C` RF shield box, transitioning 9 exterior 3-lug triaxial connectors (`BJ78`) to 9 interior guarded-shell PTFE SMAs + 7 `50 Ω` coax SMA pass-throughs + lid safety interlock ([Exterior](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-outside.png) · [Interior](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/bulkhead-inside.png)).
  3. **Surrogate Silicon Metrology Mezzanine ([`board/cal_cob.kicad_pcb`](board/cal_cob.kicad_pcb), `43.0 × 46.75 mm`):** 4-layer `1.6 mm` ENIG overhanging `70DP` active SPI mezzanine (`STM32G031G8U6` + `2 × ULN2003LVPWR` + `18 × CRF03-1A` `10 TΩ` coaxial-guarded reed relays; `0` DRC, `0` via-in-pad / `0` VIPPO) establishing the mated fixture's `< 20 fA` open floor (`S4`), `10.0 pF` witness (`F4`), switched `ADDR` `510/511/1/2/3/452/454/256` 4-wire Kelvin / `100 GΩ` / `1 GΩ` / `C0G` / `BSS138` MOSFET standards, HV/supply loads, and 4-CS SPI + FIPS 180-4 `SHA-256` KAT before energizing silicon (`wsboard qualify-fixture`, `firmware/cal_cob/`; [Top](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-top.png) · [Bottom](https://github.com/2AMLogic/gf180-ws-run3/releases/download/layout-latest/cal-cob-bottom.png)).
- **Safety-First Host Automation (`host/src/wsboard/`):**
  - `wsboard cold-check`: probes all 8 supply/HV rails at `<= 20 mV` / `<= 1.0 mA` (`<= 20 µW`, below PN junction turn-on) to catch factory wire-bond/epoxy rail shorts and enforces `DVDD`-first sequencing so `gf180mcu_fd_io` clamp diodes are never back-powered.
  - `wsboard sweep-list`: pre-loads complete 1D Kelvin and 2D `(V_G × V_D)` voltage lists into a `Keithley 2636B`/`2602B` (TSP) or SCPI SourceMeter (`:SOUR:LIST:VOLT`), enforces break-before-make zero-hot-switching, thin-oxide (`03v3`/`06v0`) overvoltage limits, and `0 Hz` `CLK` freeze during analog sweeps, and fetches each curve in **one O(1) bulk buffer read** (`~21 ms/point` -> **`~18–25 min` for an entire Slot B or Slot A die**, characterizing a 20-die statistical lot in one workday).

See **[`docs/board/jlcpcb-ordering.md`](docs/board/jlcpcb-ordering.md)** for the complete JLCPCB 4-layer `1.6 mm` ENIG ordering checklist (`0` via-in-pad / standard tented vias, turnkey SMT BOM/CPL uploads, live LCSC catalog SKUs, and DigiKey/Mouser/Samtec/PJRC Bucket 3 procurement table), and **[`docs/scientific-goals.md` §§4–6](docs/scientific-goals.md)** for bench equipment and the phased experiment execution schedule.

> **7-Layer Silicon-to-Host Formal & Post-LVS Verification ([`docs/formal-verification.md`](docs/formal-verification.md), [`docs/silicon-assurance-audit.md`](docs/silicon-assurance-audit.md), [`docs/analog-and-gls-signoff.md`](docs/analog-and-gls-signoff.md)):** Shared and slot-specific digital controllers, closed-form metrology estimators (`LC` switched-capacitor tank, Cramer `PeriMIMC1/2`, `±I` Kelvin thermoelectric cancellation, `1:1` differential CBCM), NIST SP 800-90B `SHA-256` conditioning and $\mathbb{Z}[\sqrt{2}]$ health-test cutoffs (`C_RCT=41`, `C_APT=411`), and the `74`-pad die-to-`70DP/70DS`-to-`board.d356`-to-`wsboard` chain are machine-checked by **`144` zero-`sorry` Lean 4 theorems**, **`121` unbounded Yosys `clk2fflogic` + Z3 SMT proofs**, post-PnR `chip_top.pnl.v` and macro SPICE gate-cone audits, and **`24/24` fault-injected mutant kills** ([`formal/`](formal/README.md), [`tests/test_cross_stack_equivalence.py`](tests/test_cross_stack_equivalence.py)). Pre-tapeout SPICE-to-Spec equivalence, transient `ngspice`, and physical ERC audits caught and permanently closed four LVS/DRC-invisible silicon defects before freeze — (1) Slot B `yield_mismatch_char_block` `ADDR 254/255` vs. `510/511` predecoder truncation, (2) Slot A `cryo_char_block` `sw_bank_26` unrouted floating CMOS gates + unbridged `511` `CAL-SHORT`, (3) `rf_char_block` `RF-CHAR-DIV2-TSPC-001` `0 Hz` TSPC divider + `SS 125 °C` DC prescaler starvation, and (4) `259–275 Ω` `1`-via `VPROG`/HV trace bottlenecks — all now fixed, re-verified to **`0` defects**, and certified in [`Release A.4`](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/A.4) (`1561ab983c51...`, `534,904/534,904` LVS devices) and [`Release B.0`](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/B.0) (`fdc5c2fc2627...`, `409,834/409,834` LVS devices).

---

## 4. Quick Verification Commands

```bash
# Dual-layer Lean 4 (144 theorems, 0 sorry) + Yosys/Z3 (121 proofs + 24/24 mutant kills)
python3 formal/verify_spine.py

# Board generator parity, netlist invariants, pinmap, cross-stack & layout flow checks
python3 -m unittest discover -s tests -p "test_*.py" -v

# Native controller + cal_cob v2 firmware core builds + 171 wsboard host tests
make -C firmware native
python3 -m pip install -e "./host[dev]"
python3 -m pytest host/tests -q

# Offline Day-1 fixture qualification & 2D MOSFET hardware LIST-sweep simulation
PYTHONPATH=host/src python3 -m wsboard qualify-fixture --smu-mode 2636b
PYTHONPATH=host/src python3 -m wsboard sweep-list --simulate --sim-slot slot_a --mux-addr 1 --channel F1 --gate-channel F2 --voltages 0.0,0.5,1.0,1.8,3.3 --gate-voltages 0.0,0.6,1.2,1.8 --voltage-domain 03v3
```

## License

Apache License 2.0, as inherited from the template. See [LICENSE](LICENSE) and [AUTHORS.md](AUTHORS.md).
