# GF180MCU Run 3 — Scientific Goals & Automated Silicon Characterization Plan

> [!IMPORTANT]
> **Target Scientific Thesis (Experimental Plan):** Close the loop between **unvalidated open-source 180 nm PDK models** (`gf180mcuD` `sm141064.ngspice`, `OpenRCX` parasitic extraction, `mcu7t5v0` Liberty timing, and unstated foundry defect/reliability parameters) and **unattended, automated silicon measurement** across a planned two-slot experimental architecture — **Slot A (`Release A.4` candidate)** and a proposed pin-compatible **Slot B (`Release B.0` candidate)** (`1x1` full slot each: `3,932 × 5,122 µm` die, `3,048 × 4,238 µm` = `12.92 mm²` core per die, **`25.83 mm²` combined target core area**) — sharing the committed 3-board test fixture ([`board/README.md`](../board/README.md)) and host automation stack ([`host/src/wsboard/`](../host/src/wsboard/)).

### Scope & Integration Status (Committed `main` Baseline vs. Target Candidate Plan)

* **Committed on `main` today:** This repository currently holds the **single-slot (`1x1`, 74-pad) `Release A.0` baseline** ([`README.md`](../README.md)) — the provisional single-slot priority floorplan and generated 74-pad assignment tables ([`docs/floorplan.md`](floorplan.md), [`docs/pad-table.md`](pad-table.md), [`floorplan/regions.csv`](../floorplan/regions.csv), [`floorplan/experiments.csv`](../floorplan/experiments.csv)), the `0xA0` shared digital spine ([`src/chip_core.sv`](../src/chip_core.sv): 13-bit [`src/sel_reg.sv`](../src/sel_reg.sv) driving `ADDR[9:0]`, `MEAS_EN`, `RO_EN`, `RO_READ`; 8-input 250 MHz [`src/freq_counter.sv`](../src/freq_counter.sv) at `CS_N_AUX` `0x00..0x0A` with channel `0` looping back `cbcm_phi1` and channels `1..7` currently tied low pending block integration; [`src/cbcm_drive.sv`](../src/cbcm_drive.sv) at `0x10..0x1F`; spine observation at `0x20..0x23`), the 3-board COB PCB/fixture design ([`board/README.md`](../board/README.md)), and the Python/firmware host stack ([`host/src/wsboard/`](../host/src/wsboard/), where per-block register maps intentionally stay empty until each block's integration PR lands).
* **Planned & proposed in this document:** The sections below define the **forward-looking scientific goals and experimental plan** for the planned **Slot A (`Release A.4` integration candidate)** and a proposed pin-compatible second shuttle die, **Slot B (`Release B.0` candidate)**. Blocks currently marked `if-room` in [`floorplan/regions.csv`](../floorplan/regions.csv) (`charge-pump`, `efuse-otp`) remain subject to the repository's priority order (`antifuse` -> `cryo-char` / `rf-char` -> `charge-pump` -> `efuse-otp`) where a lower-priority item is cut before a higher-priority item is shrunk; the proposed NIST SP 800-90B `TRNG` and the `Slot B` expansion blocks represent candidate scope not yet added to `floorplan/*.csv`.
* **Single source of truth for pads and register maps:** All 74 pad assignments are owned exclusively by the generated [`docs/pad-table.md`](pad-table.md) (never restated by number in prose here). Upstream block macro/DUT counts, internal specimen address codes, spare `freq_counter` channel hookups, and block-specific `CS_N_AUX` / `CS_N_AF` / `CS_N_EF` register addresses remain candidate specifications until pinned on `main` by their respective integration PRs.

```mermaid
flowchart LR
    A["Open-PDK Predictions<br/>(BSIM3v3, OpenRCX, Liberty, Lean 4)"] --> B["Target Two-Slot Plan<br/>Slot A (A.4 Candidate) + Slot B (B.0 Proposed)"]
    B --> C["Calibrated 3-Board COB Fixture<br/>(cal_cob + Guarded Kelvin + Teensy 4.1)"]
    C --> D["Unattended wsboard Sweeps<br/>(USB Counters + SCPI LIST Sweeps)"]
    D --> E["Calibrated Empirical Laws<br/>(RF/Passives, Pelgrom, D0, RCX, NIST 90B)"]
    E --> F["Open Empirical Reference<br/>(Model Correlation & Design Rules)"]
```

---

## 1. Planned Division of Scientific Labor Across Calibration COB, Slot A & Proposed Slot B

| Asset | Status & Target Silicon / Hardware Footprint | Primary Scientific Role |
| :--- | :--- | :--- |
| **Calibration Coupon (`cal_cob`)** | **Committed PCB fixture** ([`board/README.md`](../board/README.md)): passive COB coupon (`Open`, precision `R` standards, Kelvin-bridge and loopback through-paths) | Establishes the instrument + bulkhead + triaxial guard leakage floor ($F_{95}$), lead resistance, and parasitic admittance before any die claim is made |
| **Slot A (`Release A.4` candidate)** | **Planned integration candidate** on the `3.93 × 5.12 mm` die (`~88–90%` target macro/cell utilization within the `12.92 mm²` core): upstream `cryo-char` v2 candidate (`45/45` macros, `386` DUTs; subject to top-level floorplan reconciliation vs. [`floorplan/regions.csv`](../floorplan/regions.csv)), `rf-char` v2.1 candidate (`110` DUTs), `1,024c` `antifuse` candidate (`12` geometry/isolation splits), `current-adc` candidate, `if-room` `charge-pump` and `64b` `efuse-otp` candidates, plus a **proposed NIST `SHA-256` `TRNG`** | **Broad device & statistical physics:** 5-flavor MOSFET $g_m/I_D$ & subthreshold curves, areal-vs-perimeter MIM/MOS $C(V)$, baseline GHz spirals/T-lines/substrate isolation, `1,024`-cell gate-oxide breakdown physics, sub-nA current digitization, and candidate NIST SP 800-90B physical entropy characterization |
| **Slot B (`Release B.0` candidate)** | **Proposed second `1x1` slot** (`3.93 × 5.12 mm` die, `~88–89%` target macro/cell utilization within the `12.92 mm²` core, **designed to share the 74-pad ring in [`docs/pad-table.md`](pad-table.md)**): expanded `rf-char` candidate (`~4.20 mm²`), proposed mismatch/yield/PDN characterization block (`~3.96 mm²`), `1,024c` `antifuse`, `current-adc`, and candidate `if-room` `256b` `efuse-otp` and `charge-pump` + **64-step SPI resistive load** | **RF scaling, yield ($D_0$), local mismatch & PDN science:** wider `d_in = 80..200 µm` + patterned-ground-shield (`PGS`) + differential spirals, 1- vs. 2-sided gate-$R_g$ split, stacked `M4+M5` transmission lines, OpenRCX coupled-wire calibration, Pelgrom `ABBA`/`AB` matched pairs, full-area 3-site `DEF-*` yield arrays, Liberty cell-family & spatial-gradient rings, dynamic PDN droop/ripple-modulation sensors, and lateral silicon thermal $R_\theta$ |

---

## 2. The Eight Quantitative Research Questions (`Q1`–`Q8`)

### `Q1` — GHz RF Active & Passive Model Correlation Without Flying Probes (`Slot A` Candidate & Proposed `Slot B`)
* **Problem:** Public `gf180mcuD` lacks published GHz silicon correlation for `Metal5` (`11 kÅ`) spiral inductors, multi-finger MOSFET distributed gate resistance $R_g$, millimeter-scale clock/LO transmission lines, pad/ESD parasitics, and substrate crosstalk. Every RF structure planned for Slot A and proposed for Slot B is designed for on-die self-instrumentation (`freq_counter` + `1:1` per-DUT CBCM + Kelvin bus) so full RF passive and active extraction can run over the 74-pad COB interface ([`docs/pad-table.md`](pad-table.md)) without wafer probes.
* **Hypotheses Targeted for Test:**
  1. **Spiral Inductance $L$, Diameter Scaling & Patterned Ground Shield (`PGS`) Trade-off:** Across `d_in ∈ {80, 140, 200 µm}`, turns/width/spacing splits, center-tapped differential geometries, and matched **PGS vs. unshielded** LC tanks (baseline variants in [`floorplan/experiments.csv`](../floorplan/experiments.csv) `rf-base`/`rf-lm`, full scaling matrix proposed on `Slot B`), does planar EM / Wheeler-Mohan inductance agree within `±5%`, and does slotted orthogonal `Poly2`/`M1` PGS improve oscillation startup/frequency stability or over-damp self-resonance via added $C_{\text{ox}}$?
  2. **Distributed Poly Gate Resistance ($R_g$):** Does contacting multi-finger `03v3` and `06v0` RF gates from **both sides** (cut-5 `rf-gate2` / proposed `Slot B`) vs. **one side** (`Slot A` baseline & `Slot B` control) yield the theoretical `4×` reduction in distributed $R_g$ delay contribution ($\Delta t_d$ in `K=1` gate-loaded delay rings normalized by `1:1` CBCM $C_{gg}$)?
  3. **Long Interconnect Delay & Shielding (`1 mm` & `3 mm` `M4`, `M5`, and Stacked `M4+M5`):** How accurately do extracted RC/RLC models predict propagation delay per mm ($\Delta t_d / \Delta L$), resistance per mm (Kelvin), and capacitance per mm (`1:1` CBCM) for `1 mm` lines (cut-9 `rf-tl`), `3 mm` lines (cut-3 `rf-tl3`), and proposed parallel-strapped `M4+M5` trunks?
  4. **Substrate Crosstalk vs. Distance & Guard Rings:** How many dB of isolation does a `p+` guard ring buy as a function of separation on GF180MCU's substrate across the committed cut-10 baseline endpoint pairs (`50 µm` in `rf-base` and `500 µm` in `rf-sub` per [`floorplan/experiments.csv`](../floorplan/experiments.csv)) and the intermediate `100 µm` and `200 µm` distance splits (`rf-sub2` / proposed `Slot B`)?
* **Planned Built-In Experimental Controls:**
  * Every `1:1` CBCM branch is designed to pair `1:1` with a co-located `no-DUT` reference branch ($\Delta C = (I_{\text{dut}} - I_{\text{ref}}) / (V_{\text{dd}} f_{\text{cbcm}})$), cancelling charge-injection and wiring offsets to `< 0.2 fF`.
  * Every `K=1` loaded delay ring is designed to pair with an identical `DUT-omitted` / `line-omitted` reference ring in the same local bay.
  * Each `RF-SUB` pair is designed to measure its own `meas_en=0` dark DC baseline and local $C_{\text{cal}}$ conversion-gain reference.

---

### `Q2` — Analog Sizing Laws ($g_m/I_D$, $V_A$, Native FETs) & Areal-vs-Perimeter Capacitance (`Slot A` Candidate)
* **Problem:** Quantitative analog design requires empirical $g_m/I_D$, $g_m r_o$, body-effect, and passive parasitic tables verified across weak, moderate, and strong inversion, plus separated areal vs. fringe capacitances.
* **What We Target to Learn (upstream `cryo_char_block` v2 candidate, `386` active specimen addresses):**
  1. **5-Flavor MOSFET Empirical Lookup Tables (`304` array + `24` isolated candidate geometries):** Full $I_D(V_G, V_D, V_B)$ surfaces across `nfet_03v3`, `pfet_03v3`, `nfet_06v0`, `pfet_06v0`, and zero-$V_T$ native `nfet_06v0_nvt` — pinpointing short-channel DIBL, narrow-width $V_{TH}$ roll-off, and moderate-inversion $g_m/I_D$ error in `sm141064.ngspice`.
  2. **Areal ($C_A$) vs. Perimeter Fringe ($C_P$) MIM & MOScap Decomposition:** In the upstream `cryo-char` v2 candidate address map, including perimeter-intensive `PeriMIMC1` (candidate code `454`, `14×14` unit plates) and `PeriMIMC2` (candidate code `455`, `9×9` unit plates) alongside bulk MIM plates (candidate codes `452`, `453`) and an on-die Open reference (candidate code `510`) provides distinct perimeter-to-area ($P/A$) leverage to solve $C_{\text{meas}} - C_{\text{open}} = C_A \cdot A + C_P \cdot P$ via `10 kHz` guarded LCR sweeps.
  3. **4-Wire Kelvin Sheet & Contact Resistances:** Exact $\Omega/\square$ and contact/via resistance across `ppolyf_u`, `ppolyf_u_1k`, `npolyf_u`, `nplus_u`, `pplus_u`, metal meanders, and via chains using `±I` current reversal and on-die Short reference subtraction (upstream candidate code `511`).

---

### `Q3` — Pelgrom Local Mismatch Constants ($A_{V_T}, A_\beta, A_R, A_C$) & Common-Centroid Efficacy (Proposed `Slot B`)
* **Problem:** Mixed-signal precision (converter linearity, comparator offset, current-mirror accuracy, differential balance) is bounded by local device mismatch, which schematic process-corner sweeps do not capture.
* **What We Propose to Learn (proposed `Slot B` Pelgrom arrays):**
  1. **Empirical Pelgrom Slopes:** Measure $\sigma(\Delta V_{TH}) = A_{V_T}/\sqrt{WL}$ and $\sigma(\Delta \beta/\beta) = A_\beta/\sqrt{WL}$ across 4 $(W, L)$ areas (`8×` lever arm in $1/\sqrt{WL}$) for `03v3` & `06v0` NMOS/PMOS, plus $\sigma(\Delta R/R)$ for `ppolyf_u`/`1k` poly resistors and $\sigma(\Delta C/C)$ for Option-B MIM & MOScaps.
  2. **Layout Topology Impact (`ABBA` vs. `AB` at `2, 10, 50 µm`):** Quantify how much systematic across-die gradient leaks into adjacent `AB` pairs as spacing grows from `2 µm` to `50 µm`, versus rejection by `ABBA` common-centroid interleaving.

---

### `Q4` — Foundry Shuttle Defect Density ($D_0$), Via Yield & Decap Fault Containment (`Slot A` Baseline & Proposed `Slot B`)
* **Problem:** Open GF180MCU has **no published multi-project-wafer defect-density ($D_0$) dataset**, forcing die-area yield models and redundancy budgets to rely on unverified estimates (`0.1 /cm²` vs. `0.5 /cm²`).
* **What We Target to Learn (`rf-base` single-site baseline + proposed `Slot B` / cut-4 `rf-defrep` 3-site `DEF-*` banks across `N` dies):**
  1. **Empirical Confidence Bounds on $D_0$ (`defects/cm²`):** Across `N >= 10–20` dies (1 site in `rf-base`, scaling to `× 3` West/Center/East spatial sites in the proposed `Slot B` layout), measure open-circuit survival of minimum-width `M1..M4` serpentines (`DEF-MS`), bridging-short survival of minimum-space interdigitated combs (`DEF-MC`), multi-thousand-via chain yield & resistance tail (`DEF-VIA`), and dielectric pinhole leakage across sectioned large-area `03v3`/`06v0` gate oxide (`DEF-GO`) and Option-B MIM (`DEF-MIM`).
  2. **Decap Short Containment:** Test whether ballasted/sectioned decap arrays clamp simulated oxide-short current (`~mA` scale) without collapsing `VDD`.

---

### `Q5` — Non-Volatile OTP Breakdown Physics & Weibull Tail Statistics (`Slot A` Candidate + Proposed `Slot B`)
* **Problem:** Open-source GF180MCU designs lack characterized, standard-process high-density one-time-programmable (OTP) memory with measured programming yield, post-breakdown resistance distributions, and read-disturb margins.
* **What We Target to Learn (`antifuse` priority-1 candidate + `if-room` `efuse-otp` candidates):**
  1. **Gate-Oxide Antifuse (upstream `antifuse_macro` candidate: `32×32`, `1,024` cells across `12` geometry/isolation splits):** Map breakdown voltage $V_{\text{BD}}$, Weibull slope $\beta$ of time-to-breakdown $t_{\text{BD}}(V_{\text{PP}})$, post-blow $R_{\text{on}}$ distribution (testing that the `ppolyf_u_1k_6p0` `> 5.7 kΩ` ballast limits filament overshoot while maintaining clean `1:0` sense margin across `IREF`/`VCLAMP`), and unselected half-select disturb immunity.
  2. **Poly-Silicide eFuse (`if-room` priority-4 candidates: `64b` `8×8` targeted for `Slot A` + `256b` `32×8` proposed for `Slot B`):** Where floorplan margin permits placement under [`floorplan/regions.csv`](../floorplan/regions.csv), measure electromigration blow yield vs. `VPROG` (`4.5–5.5 V`) and sense-margin distribution across up to `320` statistical bits per A+B die pair (`80×` larger than a 4-bit demonstrator).

---

### `Q6` — On-Chip HV Power Generation & Sub-Nanoamp Current Digitization (`Slot A` Candidate + Proposed `Slot B`)
* **What We Target to Learn:**
  1. **HV Charge Pump Load Regulation (`if-room` `charge_pump` candidate + proposed `Slot B` 64-Step SPI Meander Load via `CS_N_AUX`):** Where `if-room` placement permits, characterize unloaded $V_{\text{out}}$ (`~11–13 V`), Thevenin output impedance $R_{\text{out}}$, droop knee, and `PUMP_PGOOD` hysteresis across 64 software-switched `ppolyf_u_1k_6p0` load steps (`0` to `~1.4 mA`, controlled over a candidate `CS_N_AUX` load register pinned at integration) on `10v0` devices.
  2. **On-Die Current-to-Frequency Digitizer (`current_adc_macro` candidate, pad assignments governed by [`docs/pad-table.md`](pad-table.md)):** Benchmark `f_out(I_in)` linearity, offset, and noise floor from `1 µA` down through `100 pA` (and characterize dark floor toward `10 fA`) against an external SMU current source, testing whether future characterization dies can digitize CBCM and leakage currents completely on-chip without an external fA-grade SMU.

---

### `Q7` — Physical Stochastic Jitter Entropy vs. Lean-4-Proven NIST SP 800-90B Conditioning (Proposed `Slot A` `Release A.4` Candidate Addition)
* **Problem:** Pre-silicon `ngspice` transient-noise simulations carry `2×–4×` scaling uncertainty on starved-inverter thermal jitter energy. Only real silicon datasets can establish physical min-entropy $H_{\text{original}}$ under **NIST SP 800-90B**.
* **What We Propose to Learn (proposed `trng_entropy_macro` + `trng_nist_ctrl` candidate addition to `Slot A`):**
  1. **Empirical Jitter-Energy Law $H_{\text{original}}(f_{\text{sample}}, V_{\text{DD}}, T)$:** Stream `1,000,000`-bit consecutive raw datasets and `1,000 × 1,000`-bit restart matrices over a candidate `CS_N_AUX` raw-sample FIFO window across programmable divider rates (`2 kbps` -> `100 kbps` -> `1.56 Mbps`), while measuring individual `ring1` (`11`-stage) and `ring2` (`13`-stage) frequencies on dedicated spare inputs of the shared 8-channel `freq_counter` (channels `1..7` are currently tied low in [`src/chip_core.sv`](../src/chip_core.sv) pending block integration), and score every operating point with official NIST `ea_non_iid` (`MCV`, Markov, Collision, Compression, $t$-Tuple, LRS, predictors).
  2. **End-to-End Formal-to-Silicon Validation:** Test on silicon the candidate Lean-4-verified conditioning theorem (`sha256_512_to_128_full_entropy_iff_h0_ge_three_eighths` in the proposed formal TRNG specification) predicting that at every operating point where measured raw $H_{\text{original}} \ge 0.375\text{ bit/sample}$, a 2-block FIPS 180-4 `SHA-256` (`512 -> 128`) conditioned stream over `CS_N_AUX` delivers full-entropy 32-bit random words while hardware RCT (`C=41`) and APT (`C=411`) enforce false-positive rate $\alpha \le 2^{-20}$ and deterministically trip under single-ring disable (`ring2_en=0`) fault injection.

---

### `Q8` — Liberty Timing Derating, OpenRCX Parasitic Accuracy, Dynamic PDN Impedance & Thermal $R_\theta$ (Proposed `Slot B`)
* **Problem:** Digital & mixed-signal signoff relies on three unverified assumptions: (a) `mcu7t5v0` Liberty slow-corner delay & voltage scaling, (b) `OpenRCX` (`min/nom/max`) BEOL wire-capacitance extraction accuracy, and (c) COB bond-wire PDN impedance & oscillator supply-ripple sensitivity.
* **What We Propose to Learn (proposed `Slot B` characterization block):**
  1. **Liberty vs. Silicon Cell-Family & Spatial Gradient Matrix:** Compare measured oscillation periods of `inv_1`, `nand2_1`, `nor2_1`, `xor2_1`, and RC-wire-loaded `buf_4` rings (+ Far-West, Center, and Far-East spatial replicas across the `3.05 mm` core width) against post-layout `min/nom/max` OpenSTA predictions across `VDD = 3.0..5.5 V`.
  2. **OpenRCX (`min/nom/max` SPEF) Calibration:** Compare `1:1` CBCM femtofarad readings on canonical `1×/2×/4×`-spaced coupled-wire pairs (`M2..M5`) and overlap plates directly against OpenRCX's extracted coupling/ground capacitances — establishing whether `nom` or `max` RCX matches real GF180MCU BEOL dielectrics.
  3. **Dynamic PDN Impedance, Supply-Ripple Sensitivity & Thermal $R_\theta$:** Modulate a resistor-ballasted stepped current load (`1..15 mA` across `CLK / 2^N` frequencies) while measuring Kelvin rail droop and co-located ring-oscillator frequency pulling ($\text{MHz/V}$), plus measure steady-state lateral silicon thermal impedance $R_\theta$ (`K/W`) at `5 µm` and `50 µm` from an on-die poly heater via Kelvin diode $V_F(T)$.

---

## 3. Pre-Freeze Scientific Blind-Spot Audit (Controls That Make the Data Publishable)

> [!TIP]
> Reviewing the planned characterization architecture against strict experimental methodology surfaces **four measurement confounders** and how the fixture + bench protocol is designed to neutralize them:

1. **Separating $L$ from $C_{\text{tank}}$ in On-Die LC Oscillators (`Q1`):**
   * *Confounder:* A single frequency reading $f_0 = 1/(2\pi\sqrt{L C_{\text{tot}}})$ measures only the product $L \cdot C_{\text{tot}}$; assuming nominal PDK $C_{\text{MIM}}$ to solve for $L$ would conflate MIM process shift with inductance error.
   * *Control:* Measure **both** `1:1` CBCM capacitance of the co-located $\Delta C_{\text{ref}}$ / MIM unit **and** the switched-capacitor frequency shift $f_0 \to f_1$ when toggling $\Delta C_{\text{ref}}$ across the tank, solving for $L$ and $C_{\text{par}}$ as two independent equations in two unknowns.
2. **CMOS Mux Off-Leakage vs. `10 fA` Subthreshold Targets (`Q2`, `Q4`):**
   * *Confounder:* Upstream `cryo-char` pre-freeze SPICE audits indicate that raw aggregate on-die off-state mux switch leakage + ESD pad background (`~60 fA` typical, `~40–190 pA` hot) exceeds an uncorrected `10 fA` floor.
   * *Control:* Never report raw uncorrected fA currents as DUT current. Every low-current sweep brackets DUT readings with `cal_cob` Open, the on-die matched Open reference (upstream `cryo-char` candidate code `510`, sharing identical bank mux loading), and driven triaxial `GUARD` potential tracking the sensed terminal, reporting resolved current strictly where $|I_{\text{corr}}| > F_{95}$ with NIST-style expanded uncertainty $U_{95}$.
3. **Eliminating Self-Heating & Digital Substrate Bounce During Analog Sweeps (`Q2`, `Q3`):**
   * *Control:* On the committed `sel_reg` spine ([`src/sel_reg.sv`](../src/sel_reg.sv)), latch the target `ADDR[9:0]` with `MEAS_EN=1`, verify `SPI_MISO` readback + `READY=1`, clear `RO_EN=0` (and, if any auxiliary oscillator/entropy block is integrated on `CS_N_AUX`, disable its auxiliary enable register), and **stop `CLK` and `SPI_SCLK` (`0 Hz` DC)** before triggering each SCPI `SOURCE:LIST` sweep.
4. **Preserving Virgin Dies vs. Destructive OTP Sweeps (`Q5`):**
   * *Lot Protocol:* Partition returned COBs into **Non-Destructive Reference Dies** (never exposed to `16 V` `VPP` or `5.5 V` `VPROG` blow pulses, preserved permanently for temperature/drift/reproducibility checks) and **OTP Weibull Dies** dedicated to full `1,024`-cell antifuse and `if-room` `64b`/`256b` eFuse destructive programming statistics.
