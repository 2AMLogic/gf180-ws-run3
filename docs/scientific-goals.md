# GF180MCU Run 3 — Scientific Goals, Bench Procurement & Automated Silicon Experiment Plan

> [!IMPORTANT]
> **Target Scientific Thesis (Experimental Plan):** Close the loop between **unvalidated open-source 180 nm PDK models** (`gf180mcuD` `sm141064.ngspice`, `OpenRCX` parasitic extraction, `mcu7t5v0` Liberty timing, and unstated foundry defect/reliability parameters) and **unattended, automated silicon measurement** across two pin-compatible full-slot (`1x1`) chip-on-board dies — **Slot A (`Release A.4` candidate)** and **Slot B (`Release B.0` candidate)** (`3,932 × 5,122 µm` die, `3,048 × 4,238 µm` = `12.92 mm²` core per die, **`25.83 mm²` combined target core area**) — sharing the committed 3-board guarded Kelvin test fixture ([`board/README.md`](../board/README.md)) and host automation stack ([`host/src/wsboard/`](../host/src/wsboard/)).

### Scope & Integration Status (Committed `main` Baseline vs. Pre-Release Candidates)

* **Committed on `main` today:**
  * **Template & digital-spine baseline:** `main` ([`layout/die.json`](../layout/die.json), [`src/chip_core.sv`](../src/chip_core.sv)) holds the precheck-verified `Release A.0` single-slot frame and `0xA0` shared digital spine: 13-bit [`src/sel_reg.sv`](../src/sel_reg.sv) (`ADDR[9:0]`, `MEAS_EN`, `RO_EN`, `RO_READ`), 8-input 250 MHz [`src/freq_counter.sv`](../src/freq_counter.sv) at `CS_N_AUX` `0x00..0x0A` (channel `0` looping back `cbcm_phi1`; channels `1..7` tied low until block integration), [`src/cbcm_drive.sv`](../src/cbcm_drive.sv) at `0x10..0x1F`, spine observation at `0x20..0x23`, and the provisional priority/pad tables ([`docs/floorplan.md`](floorplan.md), [`docs/pad-table.md`](pad-table.md), [`floorplan/regions.csv`](../floorplan/regions.csv), [`floorplan/experiments.csv`](../floorplan/experiments.csv)).
  * **3-board COB PCB fixture & JLCPCB fabrication outputs ([`board/README.md`](../board/README.md), `board/fab/`):** [`board/board.kicad_pcb`](../board/board.kicad_pcb) (`240 × 180 mm` main test motherboard), [`board/bulkhead.kicad_pcb`](../board/bulkhead.kicad_pcb) (`220 × 90 mm` modular Faraday triaxial bulkhead), and [`board/cal_cob.kicad_pcb`](../board/cal_cob.kicad_pcb) (passive `14.0 × 16.0 mm` qualification coupon committed today; overhanging active-SPI + coaxial-guarded reed-relay `cal_cob` v2 mezzanine upgrade planned below).
  * **Safety sequencer, fixture qualification & hardware `LIST`-sweep host stack ([`firmware/`](../firmware/README.md), [`host/src/wsboard/`](../host/src/wsboard/)):** [`host/src/wsboard/safety.py`](../host/src/wsboard/safety.py) (`wsboard cold-check` `<= 20 mV` / `<= 1.0 mA` power-short screen & `DVDD`-first clamp protection), [`host/src/wsboard/qualification.py`](../host/src/wsboard/qualification.py) (`wsboard qualify-fixture`), and [`host/src/wsboard/sweeps.py`](../host/src/wsboard/sweeps.py) (`wsboard sweep-list` Keithley-TSP & SCPI `:SOUR:LIST:VOLT` O(1) bulk buffer sweeps with break-before-make, thin-oxide overvoltage, and `0 Hz` quiet-substrate `CLK` interlocks; per-block register maps in [`host/src/wsboard/blocks.py`](../host/src/wsboard/blocks.py) stay empty until block integration).
* **Built as pre-release layout candidates (pending final `--cob` precheck before `main` promotion):**
  * **Slot A (`Release A.4` candidate, tag `A.4` on `feature/release-a4`)** and **Slot B (`Release B.0` candidate, tag `B.0` on `feature/release-b0`)** have both completed whole-die LibreLane place-and-route, `Netgen.LVS` (`0` errors), 9-corner post-RCX OpenSTA (`0.000 ns` setup/hold WNS), and stock-PDK KLayout deep antenna verification (`0 / 24` rules). Blocks marked `if-room` in [`floorplan/regions.csv`](../floorplan/regions.csv) (`charge-pump`, `efuse-otp`) remain governed by the priority rule (`antifuse` -> `cryo-char` / `rf-char` -> `charge-pump` -> `efuse-otp`), and `main` (`layout/die.json`) advances strictly after final whole-die `wafer-space/gf180mcu-precheck --cob` signoff.
* **Single source of truth for pads and register maps:** All 74 pad assignments are owned exclusively by the generated [`docs/pad-table.md`](pad-table.md) (never restated by number in prose here). Upstream block macro/DUT counts, internal specimen address codes, spare `freq_counter` channel hookups, and block-specific `CS_N_AUX` / `CS_N_AF` / `CS_N_EF` register addresses remain candidate specifications until pinned on `main` by their integration PRs.

```mermaid
flowchart LR
    A["Open-PDK Predictions<br/>(BSIM3v3, OpenRCX, Liberty, Lean 4)"] --> B["Two Pin-Compatible Dies<br/>Slot A (A.4 Candidate) + Slot B (B.0 Candidate)"]
    B --> C["Calibrated 3-Board COB Fixture<br/>(cal_cob + Guarded Kelvin + Teensy 4.1)"]
    C --> D["Unattended wsboard Sweeps<br/>(USB Counters + TSP/SCPI LIST Sweeps)"]
    D --> E["Calibrated Empirical Laws<br/>(RF/Passives, Pelgrom, D0, RCX, NIST 90B)"]
    E --> F["Open Empirical Reference<br/>(Model Correlation & Design Rules)"]
```

---

## 1. Division of Scientific Labor Across Calibration COB, Slot A & Slot B

| Asset | Status & Target Silicon / Hardware Footprint | Primary Scientific Role |
| :--- | :--- | :--- |
| **Calibration Coupon (`cal_cob`)** | **Committed PCB fixture** ([`board/README.md`](../board/README.md)): passive COB coupon (`Open`, precision `R` standards, Kelvin-bridge and loopback through-paths); **planned `cal_cob` v2 overhanging mezzanine upgrade** adds High-$Q$ `C0G/NP0` `10.0 pF` / `100.0 pF` capacitance standards, true 4-wire Kelvin `0.000 Ω` Star Short, discrete reference NMOS, `IREF`/`VCLAMP`/`VDDH_I..III` loads, and an `STM32G031` SPI surrogate controller + `10 TΩ` coaxial-guarded reed relays | Establishes the instrument + bulkhead + triaxial guard leakage floor ($F_{95}$), lead resistance, parasitic admittance, and end-to-end `wsboard sweep-list` verification before any die claim is made |
| **Slot A (`Release A.4` candidate)** | **Pre-release layout candidate (`tag A.4`, `90.28%` core utilization within `12.92 mm²` core):** upstream `cryo-char` v2 candidate (`45/45` macros, `386` DUTs; subject to top-level floorplan reconciliation vs. [`floorplan/regions.csv`](../floorplan/regions.csv)), `rf-char` v2.1 candidate (`110` DUTs), `1,024c` `antifuse` candidate (`12` geometry/isolation splits), `current-adc` candidate, `if-room` `charge-pump` and `64b` `efuse-otp` candidates, plus a **candidate NIST `SHA-256` `TRNG`** | **Broad device & statistical physics:** 5-flavor MOSFET $g_m/I_D$ & subthreshold curves, areal-vs-perimeter MIM/MOS $C(V)$, baseline GHz spirals/T-lines/substrate isolation, `1,024`-cell gate-oxide breakdown physics, sub-nA current digitization, and candidate NIST SP 800-90B physical entropy characterization |
| **Slot B (`Release B.0` candidate)** | **Pre-release layout candidate (`tag B.0`, `91.45%` core utilization within `12.92 mm²` core, sharing the exact 74-pad ring in [`docs/pad-table.md`](pad-table.md)):** expanded `rf-char` v3 candidate (`4.20 mm²`, `146` DUTs), candidate `yield-mismatch-char` block (`3.96 mm²`), `1,024c` `antifuse`, `current-adc`, and candidate `if-room` `256b` `efuse-otp` and `charge-pump` + **64-step SPI resistive load** | **RF scaling, yield ($D_0$), local mismatch & PDN science:** wider `d_in = 80..180 µm` + patterned-ground-shield (`PGS`) + differential spirals, 1- vs. 2-sided gate-$R_g$ split, stacked `M4+M5` transmission lines, `OpenRCX` coupled-wire calibration, Pelgrom `ABBA`/`AB` matched pairs, full-area 3-site `DEF-*` yield arrays, Liberty cell-family & spatial-gradient rings, dynamic PDN droop/ripple-modulation sensors, and lateral silicon thermal $R_\theta$ |

---

## 2. The Eight Quantitative Research Questions (`Q1`–`Q8`)

### `Q1` — GHz RF Active & Passive Model Correlation Without Flying Probes (`Slot A` & `Slot B` Candidates)
* **Problem:** Public `gf180mcuD` lacks published GHz silicon correlation for `Metal5` (`11 kÅ`) spiral inductors, multi-finger MOSFET distributed gate resistance $R_g$, millimeter-scale clock/LO transmission lines, pad/ESD parasitics, and substrate crosstalk. Every RF structure planned for Slot A and Slot B is designed for on-die self-instrumentation (`freq_counter` + `1:1` per-DUT CBCM + Kelvin bus) so full RF passive and active extraction runs over the 74-pad COB interface ([`docs/pad-table.md`](pad-table.md)) without wafer probes.
* **Hypotheses Targeted for Test:**
  1. **Spiral Inductance $L$, Diameter Scaling & Patterned Ground Shield (`PGS`) Trade-off:** Across `d_in ∈ {80, 120, 140, 180 µm}`, turns/width/spacing splits, center-tapped differential geometries, and matched **PGS vs. unshielded** LC tanks (baseline variants in [`floorplan/experiments.csv`](../floorplan/experiments.csv) `rf-base`/`rf-lm`, expanded scaling matrix on `Slot B`), does planar EM / Wheeler-Mohan inductance agree within `±5%`, and does slotted orthogonal `Poly2`/`M1` PGS improve oscillation startup/frequency stability or over-damp self-resonance via added $C_{\text{ox}}$?
  2. **Distributed Poly Gate Resistance ($R_g$):** Does contacting multi-finger `03v3` and `06v0` RF gates from **both sides** (cut-5 `rf-gate2` / `Slot B` candidate) vs. **one side** (`Slot A` baseline & `Slot B` control) yield the theoretical `4×` reduction in distributed $R_g$ delay contribution ($\Delta t_d$ in `K=1` gate-loaded delay rings normalized by `1:1` CBCM $C_{gg}$)?
  3. **Long Interconnect Delay & Shielding (`1 mm` & `3 mm` `M4`, `M5`, and Stacked `M4+M5`):** How accurately do extracted RC/RLC models predict propagation delay per mm ($\Delta t_d / \Delta L$), resistance per mm (Kelvin), and capacitance per mm (`1:1` CBCM) for `1 mm` lines (cut-9 `rf-tl`), `3 mm` lines (cut-3 `rf-tl3`), and candidate parallel-strapped `M4+M5` trunks?
  4. **Substrate Crosstalk vs. Distance & Guard Rings:** How many dB of isolation does a `p+` guard ring buy as a function of separation on GF180MCU's substrate across the committed cut-10 baseline endpoint pairs (`50 µm` in `rf-base` and `500 µm` in `rf-sub` per [`floorplan/experiments.csv`](../floorplan/experiments.csv)) and the intermediate `100 µm` and `200 µm` distance splits (`rf-sub2` / `Slot B` candidate)?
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

### `Q3` — Pelgrom Local Mismatch Constants ($A_{V_T}, A_\beta, A_R, A_C$) & Common-Centroid Efficacy (`Slot B` Candidate)
* **Problem:** Mixed-signal precision (converter linearity, comparator offset, current-mirror accuracy, differential balance) is bounded by local device mismatch, which schematic process-corner sweeps do not capture.
* **What We Target to Learn (`Slot B` candidate Pelgrom arrays, `80` differential pairs):**
  1. **Empirical Pelgrom Slopes:** Measure $\sigma(\Delta V_{TH}) = A_{V_T}/\sqrt{WL}$ and $\sigma(\Delta \beta/\beta) = A_\beta/\sqrt{WL}$ across 4 $(W, L)$ areas (`8×` lever arm in $1/\sqrt{WL}$) for `03v3` & `06v0` NMOS/PMOS, plus $\sigma(\Delta R/R)$ for `ppolyf_u`/`1k` poly resistors and $\sigma(\Delta C/C)$ for Option-B MIM & MOScaps.
  2. **Layout Topology Impact (`ABBA` vs. `AB` at `2, 10, 50 µm`):** Quantify how much systematic across-die gradient leaks into adjacent `AB` pairs as spacing grows from `2 µm` to `50 µm`, versus rejection by `ABBA` common-centroid interleaving.

---

### `Q4` — Foundry Shuttle Defect Density ($D_0$), Via Yield & Decap Fault Containment (`Slot A` & `Slot B` Candidates)
* **Problem:** Open GF180MCU has **no published multi-project-wafer defect-density ($D_0$) dataset**, forcing die-area yield models and redundancy budgets to rely on unverified estimates (`0.1 /cm²` vs. `0.5 /cm²`).
* **What We Target to Learn (`rf-base` single-site baseline + `Slot B` candidate / cut-4 `rf-defrep` 3-site `DEF-*` banks across `N` dies):**
  1. **Empirical Confidence Bounds on $D_0$ (`defects/cm²`):** Across `N >= 10–20` dies (1 site in `rf-base`, scaling to `× 3` West/Center/East spatial sites and `28,800` Kelvin vias in the `Slot B` candidate), measure open-circuit survival of minimum-width `M1..M4` serpentines (`DEF-MS`), bridging-short survival of minimum-space interdigitated combs (`DEF-MC`), multi-thousand-via chain yield & resistance tail (`DEF-VIA`), and dielectric pinhole leakage across sectioned large-area `03v3`/`06v0` gate oxide (`DEF-GO`) and Option-B MIM (`DEF-MIM`).
  2. **Decap Short Containment:** Test whether ballasted/sectioned decap arrays clamp simulated oxide-short current (`~mA` scale) without collapsing `VDD`.

---

### `Q5` — Non-Volatile OTP Breakdown Physics & Weibull Tail Statistics (`Slot A` + `Slot B` Candidates)
* **Problem:** Open-source GF180MCU designs lack characterized, standard-process high-density one-time-programmable (OTP) memory with measured programming yield, post-breakdown resistance distributions, and read-disturb margins.
* **What We Target to Learn (`antifuse` priority-1 candidate + `if-room` `efuse-otp` candidates):**
  1. **Gate-Oxide Antifuse (upstream `antifuse_macro` candidate: `32×32`, `1,024` cells across `12` geometry/isolation splits on both `Slot A` and `Slot B`):** Map breakdown voltage $V_{\text{BD}}$, Weibull slope $\beta$ of time-to-breakdown $t_{\text{BD}}(V_{\text{PP}})$, post-blow $R_{\text{on}}$ distribution (testing that the `ppolyf_u_1k_6p0` `> 5.7 kΩ` ballast limits filament overshoot while maintaining clean `1:0` sense margin across `IREF`/`VCLAMP`), unselected half-select disturb immunity, and Slot A <-> Slot B die-to-die repeatability.
  2. **Poly-Silicide eFuse (`if-room` priority-4 candidates: `64b` `8×8` on `Slot A` + `256b` `32×8` on `Slot B`):** Measure electromigration blow yield vs. `VPROG` (`4.5–5.5 V`) and sense-margin distribution across `320` statistical bits per A+B die pair (`80×` larger than a 4-bit demonstrator).

---

### `Q6` — On-Chip HV Power Generation & Sub-Nanoamp Current Digitization (`Slot A` + `Slot B` Candidates)
* **What We Target to Learn:**
  1. **HV Charge Pump Load Regulation (`if-room` `charge_pump` candidate + `Slot B` candidate 64-Step SPI Meander Load via `CS_N_AUX`):** Characterize unloaded $V_{\text{out}}$ (`~11–13 V`), Thevenin output impedance $R_{\text{out}}$, droop knee, and `PUMP_PGOOD` hysteresis across 64 software-switched `ppolyf_u_1k_6p0` load steps (`0` to `~1.4 mA`, controlled over a candidate `CS_N_AUX` load register pinned at integration) on `10v0` devices.
  2. **On-Die Current-to-Frequency Digitizer (`current_adc_macro` candidate, pad assignments governed by [`docs/pad-table.md`](pad-table.md)):** Benchmark `f_out(I_in)` linearity, offset, and noise floor from `1 µA` down through `100 pA` (and characterize dark floor toward `10 fA`) against an external SMU current source, testing whether future characterization dies can digitize CBCM and leakage currents completely on-chip without an external fA-grade SMU.

---

### `Q7` — Physical Stochastic Jitter Entropy vs. Lean-4-Proven NIST SP 800-90B Conditioning (`Slot A` `Release A.4` Candidate)
* **Problem:** Pre-silicon `ngspice` transient-noise simulations carry `2×–4×` scaling uncertainty on starved-inverter thermal jitter energy. Only real silicon datasets can establish physical min-entropy $H_{\text{original}}$ under **NIST SP 800-90B**.
* **What We Target to Learn (candidate `trng_entropy_macro` + `trng_nist_ctrl` on `Slot A`):**
  1. **Empirical Jitter-Energy Law $H_{\text{original}}(f_{\text{sample}}, V_{\text{DD}}, T)$:** Stream `1,000,000`-bit consecutive raw datasets and `1,000 × 1,000`-bit restart matrices over a candidate `CS_N_AUX` raw-sample FIFO window across programmable divider rates (`2 kbps` -> `100 kbps` -> `1.56 Mbps`), while measuring individual `ring1` (`11`-stage) and `ring2` (`13`-stage) frequencies on dedicated spare inputs of the shared 8-channel `freq_counter` (channels `1..7` are currently tied low in [`src/chip_core.sv`](../src/chip_core.sv) pending block integration), and score every operating point with official NIST `ea_non_iid` (`MCV`, Markov, Collision, Compression, $t$-Tuple, LRS, predictors).
  2. **End-to-End Formal-to-Silicon Validation:** Test on silicon the candidate Lean-4-verified conditioning theorem (`sha256_512_to_128_full_entropy_iff_h0_ge_three_eighths` in the candidate formal TRNG specification) predicting that at every operating point where measured raw $H_{\text{original}} \ge 0.375\text{ bit/sample}$, a 2-block FIPS 180-4 `SHA-256` (`512 -> 128`) conditioned stream over `CS_N_AUX` delivers full-entropy 32-bit random words while hardware RCT (`C=41`) and APT (`C=411`) enforce false-positive rate $\alpha \le 2^{-20}$ and deterministically trip under single-ring disable (`ring2_en=0`) fault injection.

---

### `Q8` — Liberty Timing Derating, OpenRCX Parasitic Accuracy, Dynamic PDN Impedance & Thermal $R_\theta$ (`Slot B` Candidate)
* **Problem:** Digital & mixed-signal signoff relies on three unverified assumptions: (a) `mcu7t5v0` Liberty slow-corner delay & voltage scaling, (b) `OpenRCX` (`min/nom/max`) BEOL wire-capacitance extraction accuracy, and (c) COB bond-wire PDN impedance & oscillator supply-ripple sensitivity.
* **What We Target to Learn (`Slot B` candidate `yield_mismatch_char_block` & `rf_char_block` v3):**
  1. **Liberty vs. Silicon Cell-Family & Spatial Gradient Matrix:** Compare measured oscillation periods of `inv_1`, `nand2_1`, `nor2_1`, `xor2_1`, and RC-wire-loaded `buf_4` rings (+ Far-West, Center, and Far-East spatial replicas across the `3.05 mm` core width) against post-layout `min/nom/max` OpenSTA predictions across `VDD = 3.0..5.5 V`.
  2. **OpenRCX (`min/nom/max` SPEF) Calibration:** Compare `1:1` CBCM femtofarad readings on canonical `1×/2×/4×`-spaced coupled-wire pairs (`M2..M5`), overlap plates, and internal `60×60 µm` bare-pad vs. ESD-pad coupons directly against `OpenRCX`'s extracted coupling/ground capacitances — establishing whether `nom` or `max` RCX matches real GF180MCU BEOL dielectrics.
  3. **Dynamic PDN Impedance, Supply-Ripple Sensitivity & Thermal $R_\theta$:** Modulate a resistor-ballasted stepped current load (`1..15 mA` across DC, square-wave, and LFSR-PRBS stimulus) while measuring 4-wire Kelvin rail droop and co-located ring-oscillator frequency pulling ($\text{MHz/V}$), plus measure steady-state lateral silicon thermal impedance $R_\theta$ (`K/W`) proximal and `+45 µm` distal from an on-die poly micro-heater via Kelvin diode $V_F(T)$.

---

## 3. Pre-Freeze Scientific Blind-Spot Audit (Controls That Make the Data Publishable)

> [!TIP]
> Reviewing the characterization architecture against strict experimental methodology surfaces **four measurement confounders** and how the fixture + bench protocol neutralizes them:

1. **Separating $L$ from $C_{\text{tank}}$ in On-Die LC Oscillators (`Q1`):**
   * *Confounder:* A single frequency reading $f_0 = 1/(2\pi\sqrt{L C_{\text{tot}}})$ measures only the product $L \cdot C_{\text{tot}}$; assuming nominal PDK $C_{\text{MIM}}$ to solve for $L$ would conflate MIM process shift with inductance error.
   * *Control:* Measure **both** `1:1` CBCM capacitance of the co-located $\Delta C_{\text{ref}}$ / MIM unit **and** the switched-capacitor frequency shift $f_0 \to f_1$ when toggling $\Delta C_{\text{ref}}$ across the tank, solving for $L$ and $C_{\text{par}}$ as two independent equations in two unknowns.
2. **CMOS Mux Off-Leakage vs. `10 fA` Subthreshold Targets (`Q2`, `Q4`):**
   * *Confounder:* Upstream `cryo-char` pre-freeze SPICE audits indicate that raw aggregate on-die off-state mux switch leakage + ESD pad background (`~60 fA` typical, `~40–190 pA` hot) exceeds an uncorrected `10 fA` floor.
   * *Control:* Never report raw uncorrected fA currents as DUT current. Every low-current sweep brackets DUT readings with `cal_cob` Open, the on-die matched Open reference (upstream `cryo-char` candidate code `510`, sharing identical bank mux loading), and driven triaxial `GUARD` potential tracking the sensed terminal, reporting resolved current strictly where $|I_{\text{corr}}| > F_{95}$ with NIST-style expanded uncertainty $U_{95}$ (enforced automatically by [`host/src/wsboard/sweeps.py`](../host/src/wsboard/sweeps.py)).
3. **Eliminating Self-Heating & Digital Substrate Bounce During Analog Sweeps (`Q2`, `Q3`):**
   * *Control:* On the committed `sel_reg` spine ([`src/sel_reg.sv`](../src/sel_reg.sv)) and `GuardedDutSweepRunner` (`quiet_digital=True` default in [`host/src/wsboard/sweeps.py`](../host/src/wsboard/sweeps.py)), park all guarded SMUs at `0 V` / `OUTPUT_OFF` before switching `ADDR[9:0]`, verify `SPI_MISO` readback + `READY=1`, clear `RO_EN=0` (and disable any active `CS_N_AUX` oscillator/CBCM enables), and **stop `CLK` and `SPI_SCLK` (`0 Hz` DC)** throughout every hardware `LIST` sweep.
4. **Preserving Virgin Dies vs. Destructive OTP Sweeps (`Q5`):**
   * *Lot Protocol:* Partition returned COBs into **Non-Destructive Reference Dies** (never exposed to `16 V` `VPP` or `5.5 V` `VPROG` blow pulses, preserved permanently for temperature/drift/reproducibility checks) and **OTP Weibull Dies** dedicated to full `1,024`-cell antifuse and `if-room` `64b`/`256b` eFuse destructive programming statistics.

---

## 4. JLCPCB 3-Board Fabrication & Assembly Manifest (`board/fab/`)

All three fixture PCBs are deterministically generated from [`docs/board/pinmap.csv`](board/pinmap.csv) (`0` KiCad DRC violations, `100%` IPC-D-356A netlist parity; see [`board/README.md`](../board/README.md)) with ready-to-upload Gerbers, Excellon drills, BOM, and pick-and-place CPL files under `board/fab/`:

| Board & Generator | Dimensions & JLCPCB Spec | Recommended Qty | Key Assembly & Guard-Hygiene Notes |
| :--- | :--- | :---: | :--- |
| **1. Main Test Motherboard**<br/>[`board/board.kicad_pcb`](../board/board.kicad_pcb)<br/>(`scripts/board_pcb.py --write --fab` -> `board/fab/`) | **`240.0 × 180.0 mm`**<br/>4-layer `1.6 mm` FR-4, **ENIG (`1U"`)** surface finish, green LPI mask (`F.Mask`/`B.Mask` opened over north guarded corridor), `1 oz` outer / `0.5 oz` inner Cu | `5` PCBs<br/>(`2` populated benches + spares) | **ENIG is mandatory** (bare gold guard rings around `F1`–`F4`, `S1`–`S4`, `GUARD` must not oxidize or trap HASL flux). Confirm `HC-PBB40C-70DS-0.4V` stack height (`2.0 mm` vs. `3.0 mm`) & pin-1 corner against wafer.space COB plug before ordering ([`board/README.md`](../board/README.md)). Hand-solder or ultrasonically deflux `J20`–`J28` (`Samtec SMA-J-P-H-ST-SM1` Virgin-PTFE guarded-shell SMAs) with `99.9%` anhydrous IPA + `80 °C` bakeout so zero flux residue bridges bare-ENIG guard gaps. Fit `0.6"` (`15.2 mm`) Subble silicone feet in the `16.4 mm` bottom corner landing zones (`H1`–`H4`). |
| **2. Modular Faraday Bulkhead**<br/>[`board/bulkhead.kicad_pcb`](../board/bulkhead.kicad_pcb)<br/>(`scripts/bulkhead_pcb.py --write --fab` -> `board/fab/bulkhead/`) | **`220.0 × 90.0 mm`** *(parameterized)*<br/>4-layer `1.6 mm` FR-4, **ENIG (`1U"`)**, `8.0 mm` bare-ENIG perimeter EMI gasket ring on `F.Cu` & `B.Cu` | `5` PCBs<br/>(`2` enclosures + spares) | Caliper the physical `TOJOIN MS4345-C` rear filter-plate cutout before releasing fab (`BULKHEAD_WIDTH_MM`, `BULKHEAD_HEIGHT_MM`, `MOUNT_HOLES_MM` in [`scripts/bulkhead_pcb.py`](../scripts/bulkhead_pcb.py)). Populates `9×` exterior 3-lug PTFE triaxial bulkhead jacks (`Trompeter BJ78` / `Pomona 5218` footprint), `9×` interior guarded-shell Virgin-PTFE SMAs (`SHIELD_*` = triaxial inner guard shell, isolated from chassis `GND`), `7×` `50 Ω` coax SMA bulkhead pass-throughs, and the Faraday lid-closed microswitch header. |
| **3. Surrogate Calibration COB**<br/>[`board/cal_cob.kicad_pcb`](../board/cal_cob.kicad_pcb)<br/>(`scripts/cal_cob_pcb.py --write --fab` -> `board/fab/cal_cob/`) | **`14.0 × 16.0 mm`** committed v1 coupon *(expanding in `cal_cob` v2 to an overhanging mezzanine card)*<br/>4-layer `1.6 mm` FR-4, **ENIG (`1U"`)** | `5` PCBs<br/>(`2–3` assembled standards) | Mounts `HC-PBB40C-70DP-0.4V-02` (`LCSC C19089236`) on `B.Cu`. Committed v1 carries `S4` guarded `Open` (`< 20 fA` floor), `R1` `100 GΩ` (`Ohmite HVC1206`), `R5` `1 GΩ` (`Ohmite HVC0805`), 4-wire Kelvin `1.000 kΩ 0.1%` thin-film bridge (`R2`–`R4`), HV/supply loads (`R6`–`R9`, `C1`–`C2`), and digital loopbacks (`R10`–`R12`). Planned `cal_cob` v2 adds High-$Q$ `C0G/NP0` `10.0 pF` / `100.0 pF` capacitance standards, true 4-wire Kelvin `0.000 Ω` Star Short, discrete reference NMOS, `IREF`/`VCLAMP`/`VDDH_I..III` loads, and an `STM32G031` SPI surrogate MCU + `10 TΩ` coaxial-guarded reed relays. Clean with anhydrous IPA + bake before fA use; handle only by edges with nitrile gloves. |

---

## 5. Bench Equipment & Guarded Interconnect Procurement List

The [`ScpiTspBenchAdapter`](../host/src/wsboard/safety.py), [`qualify-fixture`](../host/src/wsboard/qualification.py), and [`GuardedDutSweepRunner`](../host/src/wsboard/sweeps.py) modules speak raw-socket `:5025` LXI/SCPI and Keithley TSP directly to the following bench stack (zero NI-VISA proprietary binary drivers required):

| Role | Recommended Instrument / Part | Why This Specific Class & How `wsboard` Drives It |
| :--- | :--- | :--- |
| **Primary Sub-pA / fA Dual-Channel Guarded SourceMeter** | **Keithley `2636B`** Dual-Channel System SourceMeter *(or `Keithley 2602B` for `pA`–`A` pre-silicon bring-up; SCPI-mode `Keysight B2902B` / `Keithley 2450` also supported)* | Native 3-lug triaxial outputs (`Force`, `Sense`, driven `Guard`) with **`0.1 fA` resolution** (`< 20 fA` verified open floor via `--smu-mode 2636b`) and **`200 V` ceiling** (also covers `16–20 V` `VPP` antifuse breakdown pulses). `wsboard sweep-list --smu-dialect tsp` pre-loads complete 1D/2D Lua voltage tables into `smua`/`smub` `nvbuffer` for `~21 ms/point` hardware-timed sweeps. |
| **3-Channel Programmable LXI DC Power Supply** | **Keysight `E36312A`** (`6 V / 5 A` Ch 1 + `2× 25 V / 1 A` Ch 2–3, LAN `:5025`) | Driven directly by `ScpiTspBenchAdapter.scpi`: Ch 1 = `DVDD` (`3.3–5.0 V`), Ch 2 = `VDD` (`3.0–5.5 V` Liberty/RO supply-corner sweeps), Ch 3 = `VDDH_I..III` / `VPROG` (`4.5–5.5 V` eFuse program rail) with programmable OVP/OCP compliance. |
| **4-Terminal-Pair (`4TP`) Precision LCR Meter (`Q2`, `Q3`)** | **Keysight `E4980AL` / `E4980A`** (`20 Hz`–`300 kHz`/`2 MHz`) or **Hioki `IM3536`** | Measures `1–25 pF` MIM (`PeriMIMC1/2` vs. bulk) and MOScap $C(V)$ curves at `10 kHz`–`1 MHz` across `(F1/S1 = HCUR/HPOT, F2/S2 = LCUR/LPOT)` with virtual-ground `4TP` guarding nulling cable shunt capacitance. |
| **External Universal Counter & Bench Oscilloscope** | **Keysight `53220A`** (`350 MHz` counter) + 4-ch `>= 200 MHz` DSO | Connects via `50 Ω` coax SMAs to `CLK_H` (`J30`), `RO_OUT_H` (`J31`), and HV pulse monitors (`J32`–`J34`) to cross-verify the Teensy 4.1 edge counter, on-die `250 MHz` `freq_counter`, and `VPP`/`VPROG` pulse shapes. |
| **Faraday Shield Enclosure & Low-Humidity Environment** | **TOJOIN `MS4345-C`** RF Shield Box + silica-gel desiccant packs (`< 30% RH`) | Eliminates `50/60 Hz` mains pickup, Wi-Fi/cellular RF rectification in high-$Z$ subthreshold nodes, and photoelectric carrier generation (dark enclosure!) while keeping surface humidity low for `< 20 fA` bare-ENIG guard stability. |
| **Guarded Triaxial & Coaxial Interconnects + Embedded Tools** | • `9×` `3-lug` low-noise triaxial cables (`Keithley 7078-TRX` or `Pomona 5223`)<br/>• `9×` interior Virgin-PTFE `SMA-to-SMA` guarded cables (`J20`–`J28` <-> bulkhead)<br/>• `7×` `50 Ω` `RG-316` PTFE `SMA-to-SMA` coax jumpers<br/>• `2×` **Teensy 4.1** (`U1`) + USB cables (`firmware/`)<br/>• `ST-LINK/V3MINI` SWD probe (`cal_cob` v2) + `99.9%` electronic-grade IPA | Preserves continuous driven-guard shielding from the `2636B` rear panel through the Faraday bulkhead right up to the `J1` COB mezzanine pads (`SHIELD_<net>` never touches `GND`). |

---

## 6. Phased Silicon Experiment Plan & Automated Per-Die Sweep Budget

### Phase 0 — Pre-Silicon Bench Qualification on `cal_cob` (Before Wafers Return)
1. **Step-0 Cold-Check Verification:** Mate `cal_cob` inside the closed `TOJOIN MS4345-C` enclosure and run `wsboard cold-check --supply-addr <E36312A>:5025 --smu-addr <2636B>:5025`, confirming all 8 rails (`DVDD`, `VDD`, `VPP`, `VDDH_I..III`, `VPROG`, `PUMP_OUT`) pass at `<= 20 mV` / `<= 1.0 mA` (`<= 20 µW`) and validating fault abort using a sacrificial shunt plug.
2. **Full Fixture Scorecard (`wsboard qualify-fixture --smu-mode 2636b`):** Verify `< 20 fA` open-circuit leakage on `S4` (establishing fixture $F_{95}$), `100 GΩ` (`10.0 pA @ 1.0 V`, `100 fA @ 10 mV`), `1 GΩ` (`1.00 nA/V`), `1.000 kΩ` 4-wire Kelvin accuracy (confirming `22 Ω` lead resistance rejection), `INA228` `1.000 mA` signature, `VPP`/`VPROG`/`PUMP_OUT` dividers & relay interlocks, and `25 MHz` `CLK -> RO_OUT` + SPI loopbacks (plus 2-point `10 pF`/`100 pF` `4TP` LCR & 205-point discrete NMOS `sweep-list` dry-runs on `cal_cob` v2).

### Phase 1 — Incoming COB Intake, Lot Partitioning & Cold Screen (`~2 min / COB`)
1. **Serialization & Virgin Reference Partition:** Label returned wafer.space COBs (`A-01..A-N`, `B-01..B-N`). Permanently reserve `>= 25%` of each slot (`>= 3–5` COBs per slot) as **Non-Destructive Reference Dies** (never exposed to `VPP > 5 V` or `VPROG` blow pulses) and assign the remainder to the **OTP & Stress Lot** (which undergoes full Phase 2 non-destructive characterization *first* before any Phase 3 destructive OTP programming!).
2. **Automated Cold Screen & Safe Bring-Up:** Run `wsboard cold-check` on every COB before its first power-up (screening out un-tested factory wire-bond/epoxy rail-to-GND shorts without burning glob-top), sequence `DVDD` -> `VDD` -> `CLK`, read `CS_N_AUX` `SLOT_ID` (`0xA0` Slot A vs. `0xB0` Slot B), and record baseline `LM75B` temperature and `INA228` quiescent `I_DD`.

### Phase 2 — Unattended Non-Destructive Sweep Suite (`~25 min` Slot A / `~18 min` Slot B)

Because [`wsboard sweep-list`](../host/src/wsboard/sweeps.py) executes entire voltage staircases inside the SourceMeter's hardware trigger engine (`~21 ms/point` average at `0.2–1 NPLC` adaptive integration, vs. `~95+ ms/point` naive host TCP polling) while digital frequency/CBCM measurements run in milliseconds over USB, **every non-destructive experiment on an entire die completes unattended in ~18–25 minutes**:

| Die | Automated Sweep Module | Specimens & Points | Est. Runtime | Output Dataset |
| :--- | :--- | :--- | :---: | :--- |
| **Slot A (`A.4`)** | **1. RF, `LC` Tanks, T-Lines, `1:1` CBCM & Crosstalk (`Q1`)** | `110` RF DUTs (`freq_counter` + differential CBCM + `RF-SUB` dark/cal) across `3` `VDD` corners | `~2.5 min` | $L$, $C_{\text{par}}$, $\Delta t_d/\text{mm}$, fF/mm, crosstalk dB vs. distance |
| **Slot A (`A.4`)** | **2. 4-Wire Kelvin Resistors, Diodes & Guarded LCR $C(V)$ (`Q2`)** | `58` passive/diode codes (`±I` Kelvin reversal + `10 kHz` LCR $C(V)$ on bulk & `PeriMIMC1/2` + `510`/`511` brackets) | `~3.0 min` | Sheet/contact/via $\Omega$, $C_A$ ($\text{fF/\mu m}^2$) & $C_P$ ($\text{fF/\mu m}$) |
| **Slot A (`A.4`)** | **3. 5-Flavor MOSFET 2D Hardware `LIST` Sweeps (`Q2`)** | `328` FETs × `~155` `(V_G, V_D, V_B)` pts = **`~50,840` I-V pts** (`0 Hz` `CLK`, periodic `510` Open drift checks) | `~17.5 min` | Calibrated $I_D$, $g_m/I_D$, $V_{TH}$, DIBL, subthreshold slope, $g_m r_o$ |
| **Slot A (`A.4`)** | **4. `current_adc` Staircase & NIST SP 800-90B Entropy (`Q6`, `Q7`)** | `10 fA..1 µA` SMU current staircase + `1 Mbit` raw & `1,000×1,000` restart + `SHA-256` vetted streams across divider/`VDD` points | `~2.5 min` | $f_{\text{out}}(I_{\text{in}})$ linearity/noise floor; raw & conditioned NIST `90B` bitstreams |
| **Slot B (`B.0`)** | **1. Expanded `146`-DUT RF v3, PGS, Gate-$R_g$ & `OpenRCX` (`Q1`, `Q8`)** | `146` RF/RCX DUTs (`PGS` vs. unshielded, differential spiral, 1v2-side $R_g$, stacked `M4+M5` TLs, `M2..M5` `1×/2×/4×` combs, Pad/ESD coupons) | `~3.0 min` | Inductance/PGS law, `4×` $R_g$ validation, `OpenRCX` `min/nom/max` scale factors |
| **Slot B (`B.0`)** | **2. 3-Site `DEF-*` Shuttle Yield & `28,800`-Via Screen (`Q4`)** | `48` West/Center/East `DEF-MS/MC/VIA/GO/MIM` + ballasted decap codes (`4`-wire resistance + guarded pinhole leakage) | `~2.5 min` | Empirical MPW $D_0$ (`defects/cm²`) bounds & via-chain resistance tails |
| **Slot B (`B.0`)** | **3. `80` Pelgrom `ABBA`/`AB` Differential Mismatch Pairs (`Q3`)** | `64` FET pairs + `8` poly-R pairs + `8` MIM/MOScap pairs (`~20,000` matched differential `LIST` points, `0 Hz` `CLK`) | `~8.5 min` | Empirical $A_{V_T}$, $A_\beta$, $A_R$, $A_C$ & `AB` gradient leakage vs. spacing |
| **Slot B (`B.0`)** | **4. Liberty/Gradient ROs, Dynamic PDN, Thermal $R_\theta$ & 64-Step HV Pump (`Q6`, `Q8`)** | `8` ROs × `11` `VDD` steps (`3.0..5.5 V`), `1..15 mA` DC/square/PRBS PDN droop + RO pulling, poly-heater $\Delta T/P$, 64-step HV charge-pump load curve | `~4.0 min` | `mcu7t5v0` corner derates, across-die gradient, $Z_{\text{PDN}}(f)$, $R_\theta$ (`K/W`), HV pump $R_{\text{out}}$ |

> **Full-Lot Throughput:** Measuring **`10× Slot A` (`~4.2 h`) + `10× Slot B` (`~3.0 h`) = `20` bonded dies** takes **`~7.2 hours` of net sweep time** (`1` standard workday including manual `70DP` COB swaps inside the Faraday box), yielding **`> 700,000` de-embedded analog I-V/C-V points, `> 5,000` GHz/RF/Liberty counter spectra, `800` Pelgrom differential pairs, `288,000` tested Kelvin vias, and `> 10 Mbit` of NIST SP 800-90B physical entropy data**.

### Phase 3 — Destructive OTP Weibull & Reliability Campaign (Dedicated OTP Lot Only, `~12 min / die`)
1. **Gate-Oxide Antifuse Weibull Matrix (`Slot A` + `Slot B` OTP Lot, `1,024` cells × `12` splits per die):** Step/ramp `VPP` through the `10 kΩ`-protected south HV relay path while logging time-to-breakdown $t_{\text{BD}}$, critical breakdown voltage $V_{\text{BD}}$, post-blow `ppolyf_u_1k_6p0`-ballasted $R_{\text{on}}$ distributions, and unselected neighbor read-disturb leakage before and after programming.
2. **Poly-Silicide eFuse Yield Matrix (`64b` on `Slot A` + `256b` on `Slot B` = `320` bits/pair):** Sweep `VPROG` (`4.5–5.5 V`) and pulse width across rows, recording blow yield, post-blow resistance ratio, and sense-amplifier read margin across `VDD` corners.

### Phase 4 — Automated De-Embedding, Uncertainty Tagging & Open Publication
* Subtract `cal_cob` and on-die `510` Open / `511` Short baselines automatically, censor any sub-floor leakage point failing $|I_{\text{corr}}| > F_{95}$, attach expanded uncertainty $U_{95}$ and `LM75B` die-bay temperature to every record, run official NIST `ea_non_iid` (`SP 800-90B`) over the raw and conditioned `TRNG` captures, and publish the complete Parquet/CSV empirical tables and `ngspice` / `OpenRCX` / `OpenSTA` correlation plots in this repository.
