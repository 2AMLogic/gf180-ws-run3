# GF180MCU Run 3 — Scientific Goals & Automated Silicon Characterization Plan

> [!IMPORTANT]
> **Core Scientific Thesis:** Close the loop between **unvalidated open-source 180 nm PDK models** (`gf180mcuD` `sm141064.ngspice`, `OpenRCX` parasitic extraction, `mcu7t5v0` Liberty timing, and unstated foundry defect/reliability parameters) and **unattended, automated silicon measurement** across two pin-compatible full-slot (`1x1`, `12.92 mm²` core each = **`25.83 mm²` combined core**) chip-on-board dies (**Slot A `Release A.4`** and **Slot B `Release B.0`**) sharing one calibrated 3-board test fixture ([`board/README.md`](../board/README.md)) and host automation stack ([`host/src/wsboard/`](../host/src/wsboard/)).

```mermaid
flowchart LR
    A["Open-PDK Predictions<br/>(BSIM3v3, OpenRCX, Liberty, Lean 4)"] --> B["Two Pin-Compatible Dies<br/>Slot A (A.4) + Slot B (B.0)"]
    B --> C["Calibrated 3-Board COB Fixture<br/>(cal_cob + Guarded Kelvin + Teensy 4.1)"]
    C --> D["Unattended wsboard Sweeps<br/>(USB Counters + SCPI LIST Sweeps)"]
    D --> E["Calibrated Empirical Laws<br/>(RF/Passives, Pelgrom, D0, RCX, NIST 90B)"]
    E --> F["Open Empirical Reference<br/>(Model Correlation & Design Rules)"]
```

---

## 1. Division of Scientific Labor Across Slot A, Slot B & Calibration COB

| Asset | Silicon / Hardware Footprint | Primary Scientific Role |
| :--- | :--- | :--- |
| **Calibration Coupon (`cal_cob`)** | Passive COB coupon (`Open`, `Short`, `Through`, precision `R`/`C` standards) | Establishes the instrument + bulkhead + triaxial guard leakage floor ($F_{95}$), lead resistance, and parasitic admittance before any die claim is made |
| **Slot A (`Release A.4`)** | `3.93 × 5.12 mm` (`~88–90%` core): `cryo-char` v2 (`45/45` macros, `386` DUTs), `rf-char` v2.1 (`110` DUTs), `1,024c` `antifuse` (12 splits), `64b` `efuse`, `charge-pump`, `current-adc`, **NIST `SHA-256` `TRNG`** | **Broad device & statistical physics:** 5-flavor MOSFET $g_m/I_D$ & subthreshold curves, areal-vs-perimeter MIM/MOS $C(V)$, baseline GHz spirals/T-lines/substrate isolation, `1,024`-cell gate-oxide breakdown physics, sub-nA current digitization, and provably optimal NIST SP 800-90B physical entropy |
| **Slot B (`Release B.0`)** | `3.93 × 5.12 mm` (`~88–89%` core, **100% 74-pad pin-compatible**): expanded `rf-char` (`4.20 mm²`), mismatch/yield/PDN characterization block (`3.96 mm²`), `256b` `efuse`, `1,024c` `antifuse`, `charge-pump` + **64-step SPI load**, `current-adc` | **RF scaling, yield ($D_0$), local mismatch & PDN science:** wider `d_in = 80..200 µm` + patterned-ground-shield (`PGS`) + differential spirals, 1- vs. 2-sided gate-$R_g$ split, stacked `M4+M5` transmission lines, OpenRCX coupled-wire calibration, Pelgrom `ABBA`/`AB` matched pairs, full-area 3-site `DEF-*` yield arrays, Liberty cell-family & spatial-gradient rings, dynamic PDN droop/ripple-modulation sensors, and lateral silicon thermal $R_\theta$ |

---

## 2. The Eight Quantitative Research Questions (`Q1`–`Q8`)

### `Q1` — GHz RF Active & Passive Model Correlation Without Flying Probes
* **Problem:** Public `gf180mcuD` lacks published GHz silicon correlation for `Metal5` (`11 kÅ`) spiral inductors, multi-finger MOSFET distributed gate resistance $R_g$, millimeter-scale clock/LO transmission lines, pad/ESD parasitics, and substrate crosstalk. Every structure on Slot A and Slot B is self-instrumented on die (`freq_counter` + `1:1` per-DUT CBCM + Kelvin bus) so full RF passive and active extraction runs over the standard 74-pad COB interface without wafer probes.
* **Hypotheses Tested:**
  1. **Spiral Inductance $L$, Diameter Scaling & Patterned Ground Shield (`PGS`) Trade-off:** Across `d_in ∈ {80, 140, 200 µm}`, turns/width/spacing splits, center-tapped differential geometries, and matched **PGS vs. unshielded** LC tanks, does planar EM / Wheeler-Mohan inductance agree within `±5%`, and does slotted orthogonal `Poly2`/`M1` PGS improve oscillation startup/frequency stability or over-damp self-resonance via added $C_{\text{ox}}$?
  2. **Distributed Poly Gate Resistance ($R_g$):** Does contacting multi-finger `03v3` and `06v0` RF gates from **both sides** (`Slot B`) vs. **one side** (`Slot A` & `Slot B` control) yield the theoretical `4×` reduction in distributed $R_g$ delay contribution ($\Delta t_d$ in `K=1` gate-loaded delay rings normalized by `1:1` CBCM $C_{gg}$)?
  3. **Long Interconnect Delay & Shielding (`1 mm` & `3 mm` `M4`, `M5`, and Stacked `M4+M5`):** How accurately do extracted RC/RLC models predict propagation delay per mm ($\Delta t_d / \Delta L$), resistance per mm (Kelvin), and capacitance per mm (`1:1` CBCM) for shielded vs. unshielded lines and parallel-strapped `M4+M5` trunks?
  4. **Substrate Crosstalk vs. Distance (`50, 100, 200, 500 µm`) & Guard Rings:** How many dB of isolation does a `p+` guard ring buy as a function of separation on GF180MCU's substrate?
* **Built-In Experimental Controls:**
  * Every `1:1` CBCM branch pairs `1:1` with a co-located `no-DUT` reference branch ($\Delta C = (I_{\text{dut}} - I_{\text{ref}}) / (V_{\text{dd}} f_{\text{cbcm}})$), cancelling charge-injection and wiring offsets to `< 0.2 fF`.
  * Every `K=1` loaded delay ring pairs with an identical `DUT-omitted` / `line-omitted` reference ring in the same local bay.
  * Each of the 8 `RF-SUB` pairs measures its own `meas_en=0` dark DC baseline and `cal_en=1` local $C_{\text{cal}}$ conversion-gain reference.

---

### `Q2` — Analog Sizing Laws ($g_m/I_D$, $V_A$, Native FETs) & Areal-vs-Perimeter Capacitance (`Slot A`)
* **Problem:** Quantitative analog design requires empirical $g_m/I_D$, $g_m r_o$, body-effect, and passive parasitic tables verified across weak, moderate, and strong inversion, plus separated areal vs. fringe capacitances.
* **What We Expect to Learn (`cryo_char_block` v2, `386` active addresses):**
  1. **5-Flavor MOSFET Empirical Lookup Tables (`304` array + `24` isolated geometries):** Full $I_D(V_G, V_D, V_B)$ surfaces across `nfet_03v3`, `pfet_03v3`, `nfet_06v0`, `pfet_06v0`, and zero-$V_T$ native `nfet_06v0_nvt` — pinpointing short-channel DIBL, narrow-width $V_{TH}$ roll-off, and moderate-inversion $g_m/I_D$ error in `sm141064.ngspice`.
  2. **Areal ($C_A$) vs. Perimeter Fringe ($C_P$) MIM & MOScap Decomposition:** Restoring `PeriMIMC1` (`code 454`, `14×14` unit plates) and `PeriMIMC2` (`code 455`, `9×9` unit plates) alongside bulk MIM plates (`452`, `453`) provides distinct perimeter-to-area ($P/A$) leverage to solve $C_{\text{meas}} - C_{510} = C_A \cdot A + C_P \cdot P$ directly via `10 kHz` guarded LCR sweeps.
  3. **4-Wire Kelvin Sheet & Contact Resistances:** Exact $\Omega/\square$ and contact/via resistance across `ppolyf_u`, `ppolyf_u_1k`, `npolyf_u`, `nplus_u`, `pplus_u`, metal meanders, and via chains using `±I` current reversal and `511` Short subtraction.

---

### `Q3` — Pelgrom Local Mismatch Constants ($A_{V_T}, A_\beta, A_R, A_C$) & Common-Centroid Efficacy (`Slot B`)
* **Problem:** Mixed-signal precision (converter linearity, comparator offset, current-mirror accuracy, differential balance) is bounded by local device mismatch, which schematic process-corner sweeps do not capture.
* **What We Expect to Learn (Slot B Pelgrom arrays):**
  1. **Empirical Pelgrom Slopes:** Measure $\sigma(\Delta V_{TH}) = A_{V_T}/\sqrt{WL}$ and $\sigma(\Delta \beta/\beta) = A_\beta/\sqrt{WL}$ across 4 $(W, L)$ areas (`8×` lever arm in $1/\sqrt{WL}$) for `03v3` & `06v0` NMOS/PMOS, plus $\sigma(\Delta R/R)$ for `ppolyf_u`/`1k` poly resistors and $\sigma(\Delta C/C)$ for Option-B MIM & MOScaps.
  2. **Layout Topology Impact (`ABBA` vs. `AB` at `2, 10, 50 µm`):** Quantify how much systematic across-die gradient leaks into adjacent `AB` pairs as spacing grows from `2 µm` to `50 µm`, versus rejection by `ABBA` common-centroid interleaving.

---

### `Q4` — Foundry Shuttle Defect Density ($D_0$), Via Yield & Decap Fault Containment (`Slot B`)
* **Problem:** Open GF180MCU has **no published multi-project-wafer defect-density ($D_0$) dataset**, forcing die-area yield models and redundancy budgets to rely on unverified estimates (`0.1 /cm²` vs. `0.5 /cm²`).
* **What We Expect to Learn (Slot B 3-site `DEF-*` banks across `N` dies):**
  1. **Empirical Confidence Bounds on $D_0$ (`defects/cm²`):** Across `N >= 10–20` Slot B dies (`× 3` spatial sites: West, Center, East), measure open-circuit survival of minimum-width `M1..M4` serpentines (`DEF-MS`), bridging-short survival of minimum-space interdigitated combs (`DEF-MC`), multi-thousand-via chain yield & resistance tail (`DEF-VIA`), and dielectric pinhole leakage across sectioned large-area `03v3`/`06v0` gate oxide (`DEF-GO`) and Option-B MIM (`DEF-MIM`).
  2. **Decap Short Containment:** Confirm that ballasted/sectioned decap arrays clamp simulated oxide-short current (`~mA` scale) without collapsing `VDD`.

---

### `Q5` — Non-Volatile OTP Breakdown Physics & Weibull Tail Statistics (`Slot A` + `Slot B`)
* **Problem:** Open-source GF180MCU designs lack characterized, standard-process high-density one-time-programmable (OTP) memory with measured programming yield, post-breakdown resistance distributions, and read-disturb margins.
* **What We Expect to Learn (`2,048` antifuse bits + `320` eFuse bits per A+B die pair):**
  1. **Gate-Oxide Antifuse (`antifuse_macro` `32×32`, `1,024` cells × 12 geometry/isolation splits):** Map breakdown voltage $V_{\text{BD}}$, Weibull slope $\beta$ of time-to-breakdown $t_{\text{BD}}(V_{\text{PP}})$, post-blow $R_{\text{on}}$ distribution (verifying the `ppolyf_u_1k_6p0` `> 5.7 kΩ` ballast limits filament overshoot while maintaining clean `1:0` sense margin across `IREF`/`VCLAMP`), and unselected half-select disturb immunity.
  2. **Poly-Silicide eFuse (`64b` `8×8` on Slot A + `256b` `32×8` on Slot B):** Measure electromigration blow yield vs. `VPROG` (`4.5–5.5 V`) and sense-margin distribution across a `320`-bit per-pair statistical sample (`80×` larger than a 4-bit demonstrator).

---

### `Q6` — On-Chip HV Power Generation & Sub-Nanoamp Current Digitization (`Slot A` + `Slot B`)
* **What We Expect to Learn:**
  1. **HV Charge Pump Load Regulation (`charge_pump` + Slot B 64-Step SPI Meander Load `0x42`):** Characterize unloaded $V_{\text{out}}$ (`~11–13 V`), Thevenin output impedance $R_{\text{out}}$, droop knee, and `PUMP_PGOOD` hysteresis across 64 software-switched `ppolyf_u_1k_6p0` load steps (`0` to `~1.4 mA`) on `10v0` devices.
  2. **On-Die Current-to-Frequency Digitizer (`current_adc_macro` on `south 16..17`):** Benchmark `f_out(I_in)` linearity, offset, and noise floor from `1 µA` down through `100 pA` (and characterize dark floor toward `10 fA`) against an external SMU current source, testing whether future characterization dies can digitize CBCM and leakage currents completely on-chip without an external fA-grade SMU.

---

### `Q7` — Physical Stochastic Jitter Entropy vs. Lean-4-Proven NIST SP 800-90B Conditioning (`Slot A A.4`)
* **Problem:** Pre-silicon `ngspice` transient-noise simulations carry `2×–4×` scaling uncertainty on starved-inverter thermal jitter energy. Only real silicon datasets can establish physical min-entropy $H_{\text{original}}$ under **NIST SP 800-90B**.
* **What We Expect to Learn (`trng_entropy_macro` + `trng_nist_ctrl.sv`):**
  1. **Empirical Jitter-Energy Law $H_{\text{original}}(f_{\text{sample}}, V_{\text{DD}}, T)$:** Stream `1,000,000`-bit consecutive raw datasets (`0x78..0x7B`) + `1,000 × 1,000`-bit restart matrices across programmable `TRNG_DIV` rates (`2 kbps` -> `100 kbps` -> `1.56 Mbps`), plus individual `ring1` (`11`-stage) and `ring2` (`13`-stage) frequencies on `freq_counter` channels `6` & `7`, and score every operating point with official NIST `ea_non_iid` (`MCV`, Markov, Collision, Compression, $t$-Tuple, LRS, predictors).
  2. **End-to-End Formal-to-Silicon Validation:** Confirm on silicon our Lean-4-proven theorem (`sha256_512_to_128_full_entropy_iff_h0_ge_three_eighths`) that at every operating point where measured raw $H_{\text{original}} \ge 0.375\text{ bit/sample}$, the 2-block FIPS 180-4 `SHA-256` (`512 -> 128`) pop-on-read stream (`0x74..0x77`) delivers full-entropy 32-bit random words while hardware RCT (`C=41`) and APT (`C=411`) enforce false-positive rate $\alpha \le 2^{-20}$ and deterministically trip under single-ring disable (`ring2_en=0`) fault injection.

---

### `Q8` — Liberty Timing Derating, OpenRCX Parasitic Accuracy, Dynamic PDN Impedance & Thermal $R_\theta$ (`Slot B`)
* **Problem:** Digital & mixed-signal signoff relies on three unverified assumptions: (a) `mcu7t5v0` Liberty slow-corner delay & voltage scaling, (b) `OpenRCX` (`min/nom/max`) BEOL wire-capacitance extraction accuracy, and (c) COB bond-wire PDN impedance & oscillator supply-ripple sensitivity.
* **What We Expect to Learn:**
  1. **Liberty vs. Silicon Cell-Family & Spatial Gradient Matrix:** Compare measured oscillation periods of `inv_1`, `nand2_1`, `nor2_1`, `xor2_1`, and RC-wire-loaded `buf_4` rings (+ Far-West, Center, and Far-East spatial replicas across the `3.05 mm` core) against post-layout `min/nom/max` OpenSTA predictions across `VDD = 3.0..5.5 V`.
  2. **OpenRCX (`min/nom/max` SPEF) Calibration:** Compare `1:1` CBCM femtofarad readings on canonical `1×/2×/4×`-spaced coupled-wire pairs (`M2..M5`) and overlap plates directly against OpenRCX's extracted coupling/ground capacitances — establishing whether `nom` or `max` RCX matches real GF180MCU BEOL dielectrics.
  3. **Dynamic PDN Impedance, Supply-Ripple Sensitivity & Thermal $R_\theta$:** Modulate Slot B's resistor-ballasted stepped current load (`1..15 mA` across `CLK / 2^N` frequencies) while measuring Kelvin rail droop and co-located ring-oscillator frequency pulling ($\text{MHz/V}$), plus measure steady-state lateral silicon thermal impedance $R_\theta$ (`K/W`) at `5 µm` and `50 µm` from an on-die poly heater via Kelvin diode $V_F(T)$.

---

## 3. Pre-Freeze Scientific Blind-Spot Audit (Controls That Make the Data Publishable)

> [!TIP]
> Reviewing the two-slot architecture against strict experimental methodology surfaces **four measurement confounders** and how the chip + bench protocol neutralizes them:

1. **Separating $L$ from $C_{\text{tank}}$ in On-Die LC Oscillators (`Q1`):**
   * *Confounder:* A single frequency reading $f_0 = 1/(2\pi\sqrt{L C_{\text{tot}}})$ measures only the product $L \cdot C_{\text{tot}}$; assuming nominal PDK $C_{\text{MIM}}$ to solve for $L$ would conflate MIM process shift with inductance error.
   * *Control:* Measure **both** `1:1` CBCM capacitance of the co-located $\Delta C_{\text{ref}}$ / MIM unit **and** the switched-capacitor frequency shift $f_0 \to f_1$ when toggling $\Delta C_{\text{ref}}$ across the tank, solving for $L$ and $C_{\text{par}}$ as two independent equations in two unknowns.
2. **CMOS Mux Off-Leakage vs. `10 fA` Subthreshold Targets (`Q2`, `Q4`):**
   * *Confounder:* Pre-freeze SPICE audits show that raw aggregate off-state switch leakage + ESD pad background (`~60 fA` typical, `~40–190 pA` hot) exceeds an uncorrected `10 fA` floor.
   * *Control:* Never report raw uncorrected fA currents as DUT current. Every low-current sweep brackets DUT readings with `cal_cob` Open, on-die matched `510` Open (identical bank mux loading), and driven triaxial `GUARD` potential tracking the sensed terminal, reporting resolved current strictly where $|I_{\text{corr}}| > F_{95}$ with NIST-style expanded uncertainty $U_{95}$.
3. **Eliminating Self-Heating & Digital Substrate Bounce During Analog Sweeps (`Q2`, `Q3`):**
   * *Control:* `sel_reg` latches the target DUT, verifies `SPI_MISO` readback + `READY=1`, disables all unselected ring oscillators (`RO_EN=0`, `TRNG_CTRL.en=0`), and **stops `CLK` and `SPI_SCLK` (`0 Hz` DC)** before triggering each SCPI `SOURCE:LIST` sweep.
4. **Preserving Virgin Dies vs. Destructive OTP Sweeps (`Q5`):**
   * *Lot Protocol:* Partition returned COBs into **Non-Destructive Reference Dies** (never exposed to `16 V` `VPP` or `5.5 V` `VPROG` blow pulses, preserved permanently for temperature/drift/reproducibility checks) and **OTP Weibull Dies** dedicated to full `1,024`-cell antifuse and `256`-bit eFuse destructive programming statistics.
