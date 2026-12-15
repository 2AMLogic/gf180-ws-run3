# Post-LVS Silicon-Assurance Audit: Macro SPICE Equivalence & Whole-Die Physical ERC

This document records the quantitative post-LVS **Track 1 (Macro SPICE-to-Spec Equivalence)** and **Track 3 (Whole-Die Physical Silicon ERC, High-Current EM, 4-Wire Kelvin Purity & Well-Tap Coverage)** audits — both the pre-tapeout silicon bugs and routing bottlenecks uncovered on intermediate builds (`r4`) and their **final `0`-defect closure** on the triple-certified tapeout dies for **Slot A (`Release A.5`, succeeding `Release A.4 r6c`)** and **Slot B (`Release B.0 r5`)**.

Machine-readable golden results are committed in [`docs/data/silicon_assurance_summary.json`](data/silicon_assurance_summary.json) and continuously enforced in CI by [`tests/test_macro_spice_equivalence.py`](../tests/test_macro_spice_equivalence.py) and [`tests/test_die_erc_kelvin_em.py`](../tests/test_die_erc_kelvin_em.py). For the 7-layer formal spine and LVS-tautology case studies, see [`docs/formal-verification.md`](formal-verification.md).

---

## 1. Certified Whole-Die Baseline & Executive Summary

Both final tapeout dies completed full 9-corner post-RCX `OpenSTA`, `0` Magic/KLayout `XOR`, foundry `DRC`, `24`-rule deep `Antenna`, `74`-pad `--cob` bond-pad mask verification (`17/17` server-verified on `platform.wafer.space`), and **Stage-2 Whole-Die Transistor-Level Foundry `gf180mcu.lvs`** (`5LM`, `11 kÅ` `Metal5`, `MIM Option B`) across **`944,738` combined matched devices** with zero LVS/DRC/antenna/timing/ERC errors:

| Certified Tapeout Die | Release & Record Bundle | `chip_top.gds` SHA-256 Prefix | Whole-Die `gf180mcu.lvs` Circuits | Whole-Die `gf180mcu.lvs` Matched Devices |
| :--- | :--- | :--- | :---: | :---: |
| **Slot A (`main`)** | `Release A.5` (`20261214-175457-9ffe9e3-a5-signoff`, precheck `20261214-190806-d069837-a5-signoff`, LVS `20261214-224732-d069837-a5-signoff`) | `f1d4f6b426e7bc6a...` | `250 / 250` *(+ `475 / 475` unmodified / `488 / 488` patched full-macro `cryo_char_block`)* | `534,904 / 534,904` *(+ `21,949` unmodified / `21,962` patched in `cryo_char_block`)* |
| **Slot A (fallback tag)** | `Release A.4 (r6c)` (`20261209-060743-75081fb-a4-r6c-signoff`) | `1561ab983c514b9c...` | `250 / 250` | `534,904 / 534,904` |
| **Slot B** | `Release B.0 (r5)` (`20261209-004955-85e1b93-b0-r5-signoff`) | `fdc5c2fc2627e0e0...` | `229 / 229` | `409,834 / 409,834` |

Because foundry LVS only proves that physical `GDS` polygons match the reference `.spice` netlist supplied to LVS — and DRC/LVS do not check multi-milliampere pulse electromigration or `IR` voltage drop on signal-routed analog/HV nets — Tracks 1 and 3 audited physical silicon directly against independent behavioral specifications and physical current budgets, catching all remaining macro and HV-routing defects on `r4` and certifying **`0` findings and `0` warnings** on final `A.5` (`A.4-r6c` baseline) and `B.0-r5`:

| Audit Pillar | Tooling | Final Slot A (`Release A.5` / `A.4 r6c`) | Final Slot B (`Release B.0 r5`) | Pre-Tapeout Discovery (`r4`) -> Verified Final Closure (`A.5` / `A.4 r6c` & `B.0 r5`) |
| :--- | :--- | :---: | :---: | :--- |
| **1.1 `cryo_char_block` (`1,024` codes, `45` tiles, `2,664` `sw_tg`s)** | [`scripts/audit_macro_spice_equivalence.py`](../scripts/audit_macro_spice_equivalence.py) | **PASS (`386 / 386` active codes, `0` findings)** | *N/A (Slot A only)* | Caught `8` unrouted `sw_bank_26` gate enables (`22` floating-gate `sw_tg`s, `4` dead MOScap codes `{418, 427..429}`) + missing `511` `CAL-SHORT` bridge on `r4` -> **Fixed in `gf180-cryo-char` PR `#432` (`f3d0bee0`)**: `386/386` active codes connected, `0` floating gates, `cal_short_511_f1_f2_bridged = true`. |
| **1.2 `yield_mismatch_char_block` (`1,024` codes, `134` `kelv_sw8`s)** | [`scripts/audit_macro_spice_equivalence.py`](../scripts/audit_macro_spice_equivalence.py) | *N/A (Slot B only)* | **PASS (`1,024 / 1,024`)** | `134 / 134` 1-hot Kelvin switches, `0` floating gates, `0` multi-DUT shorts, `510 -> CAL-OPEN`, `511 -> CAL-SHORT` (`Rcal_511_12` `0.064 Ω` 4-wire star bridge intact). |
| **1.3 `rf_char_block` (`256` codes, `LC` $\Delta C_{\text{ref}}$, `CBCM`)** | [`scripts/audit_macro_spice_equivalence.py`](../scripts/audit_macro_spice_equivalence.py) | **PASS (`v2.1`, `7` LC tanks)** | **PASS (`v3`, `11` LC tanks)** | `LC` `cal_en` NMOS switch polarity (`+ΔC_ref -> ω₁ < ω₀`), `cbcm_sel_branch` non-overlapping `phi1`/`phi2`, AC-coupled `/2../32` dividers (`gf180-rf-char` PR `#34` `8394c2bf`), and 32:1 `rf_osc_mux32` tree verified (`100%` match to `MetrologyProofs.lean`). |
| **1.4 `antifuse_macro` (`32×32 = 1,024` cells, `12` splits)** | [`scripts/audit_macro_spice_equivalence.py`](../scripts/audit_macro_spice_equivalence.py) | **PASS (`1,024 / 1,024`)** | **PASS (`1,024 / 1,024`)** | `352 + 352 + 320 = 1,024` unique `(WL_r, BL_c)` bitcells; SPICE SPI simulation of `antifuse_digital_top` proves 1-hot decode, unarmed `FIRE (0x78)` rejection, armed `FIRE` acceptance, and `7.5 kΩ` `RRB` ballast + `PON & RON == 0` interlock. |
| **1.5 `efuse_otp_array` + `efuse_otp_ctrl` (`64b` / `256b`)** | [`scripts/audit_macro_spice_equivalence.py`](../scripts/audit_macro_spice_equivalence.py) | **PASS (`64 / 64`)** | **PASS (`256 / 256`)** | 2-cycle post-reset arming + rising-edge `prog_en` interlock, exact `(row_sel, col_sel) == (addr >> 3, addr & 7)` 1-hot bijection (`gf180-efuse-otp` PR `#556` `a5b59fbd`), `3×100 µm` `pfet_06v0` column driver, and `chip_top.pnl.v` `[MSB:0]` bus bit-order verified. |
| **1.6 `charge_pump_load_macro` (`64`-step HV binary load)** | [`scripts/audit_macro_spice_equivalence.py`](../scripts/audit_macro_spice_equivalence.py) | *N/A (Slot B only)* | **PASS (`64 / 64`)** | Exact $G(c) = c \cdot G_0$ (`G_0 = 2.0833 µS = 1 / 480 kΩ`, `G(0) = 0`, `R(63) = 7.619 kΩ`) across `33` `ppolyf_u_1k_6p0` segments and `24` cascode `nfet_06v0` switches; `chip_top.pnl.v` `pump_load[5:0] -> load_sel[5:0]` verified (`0` bit reversal). |
| **3.1 High-Current Pulse & Power Path EM / `IR` Audit (`9/9` HV nets)** | [`scripts/audit_die_erc_kelvin_em.py`](../scripts/audit_die_erc_kelvin_em.py) | **PASS (`0` findings, `0` warnings)** | **PASS (`0` findings, `0` warnings)** | Caught `259–275 Ω` `1`-via `VPROG` & `1,049–1,367 Ω` `BLG_*` signal-width bottlenecks on `r4` -> **Fixed in `librelane/pdn/pdn_cfg.tcl` (`v3`)**: pre-strapped `11.20 µm` `81`-cut `VPROG` (`4.55 Ω` Slot A / `8.94 Ω` Slot B), `1.80 µm` `9`-cut `VPP`/`VDDH_*`/`PUMP_OUT`, and `1.52 µm` `6`-cut `BLG_I..III` (`191–213 Ω`) with `0` Magic/KLayout XOR. |
| **3.2 Top-Level 4-Wire Kelvin Separation & Crosstalk** | [`scripts/audit_die_erc_kelvin_em.py`](../scripts/audit_die_erc_kelvin_em.py) | **PASS (`9 / 9` isolated)** | **PASS (`9 / 9` isolated)** | `0` top-level `F_k <-> S_k` shorts; 1-to-1 independent arrival at North macro LEF pins; short vertical North channel drops (`1×` Tier-0 width, `0` `OBS` overlap); `0.0 µm` parallel coupling within `500 µm`; nearest aggressor **`879.3 µm`** away (`S4` to `BLG_I_MON`). |
| **3.3 Full-Die `NWELL` / `DNWELL` / `Iso-LVPWELL` Tap Coverage** | [`scripts/audit_die_erc_kelvin_em.py`](../scripts/audit_die_erc_kelvin_em.py) | **PASS (`0` floating)** | **PASS (`0` floating)** | **Slot A:** `7,268 / 7,268` `NWELL ∪ DNWELL` n-tubs + `42 / 42` isolated `LVPWELL` pockets tapped.<br/>**Slot B:** `4,388 / 4,388` `NWELL ∪ DNWELL` n-tubs + `4 / 4` isolated `LVPWELL` pockets tapped. |

---

## 2. Track 1 Detailed Findings: Macro SPICE-to-Spec Equivalence

### 2.1 `Slot A` `cryo_char_block` (`v2`): Two Silicon Defects Masked by Mode-B LVS Tautology

In `Slot A` (`Release A.4 r4`), `cryo_char_block.spice` was auto-generated from the macro layout by `layout/netlist.py` (`* instances 45, nets 1399, terminals 0, boundary pins 28, unconnected pins 288, pins joined inside a master 4`) with empty pin-only `.subckt ... .ends` headers for all `45` subcells (`cryo_char_ctrl`, `28` `sw_bank_*` tiles, `13` `dut_*` banks, and `4` `mim_452..455` arrays). As a result, macro-level and whole-die LVS compared layout-extracted connectivity against itself.

To audit actual silicon, we extracted the complete hierarchical transistor- and gate-level netlist directly from `cryo_char_block.gds` (`488` subcircuits, `2,664` `sw_tg` CMOS transmission gates, `8,850` primitive FET/resistor/MIM/diode devices) via Foundry `gf180mcu.lvs` (`5LM`, `11 kÅ`, `MIM Option B`, metal-resistor `rm1..rm4` / `tm11k` extraction active) and simulated all `1,024` addresses (`0..1023`) plus `MEAS_EN = 0`:

1. **`cryo_char_ctrl` Digital Controller (`1,024 / 1,024` Match):** Cycle-accurate simulation of the GDS-extracted `678`-gate, `160`-DFF `cryo_char_ctrl` tile (`die (1359.53, 3020.48) µm`) matches `formal/rtl_a2/cryo_char_ctrl.sv` across all `1,024` addresses (`0` `READY` mismatches, `0` switches closed when `MEAS_EN = 0` or across all `638` unpopulated addresses).
2. **`382 / 386` Active Codes Verified End-to-End:** All `382` connected active codes reach their expected device flavors (`nfet_03v3`, `pfet_03v3`, `nfet_06v0`, `pfet_06v0`, `nfet_06v0_nvt`, `diode_nd2ps_06v0`, `diode_pd2nw_06v0`, `cap_mim_2f0fF` including `mim_454` `3,920`-unit `PeriMIMC1` and `mim_455` `1,620`-unit `PeriMIMC2`, `ppolyf_u`, `ppolyf_u_1k`, 4-wire Kelvin `rm1..rm4` / `tm11k` meanders and via daisy chains, and `8` cryo ring oscillators).
3. **Defect 1 — Unrouted `sw_bank_26 <-> dut_moscap_bank` Pins & `22` Floating-Gate Transmission Gates:**
   - **Locations in `Slot A` `chip_top.gds` (`cryo_char_block` origin `(442.40, 2980.48) µm`):**
     - `cryo_char_block__sw_bank_26`: macro-local `(38.00, 1085.00) µm`, die **`(480.40, 4065.48) µm`**
     - `cryo_char_block__dut_moscap_bank`: macro-local `(30.00, 40.00) µm`, die **`(472.40, 3020.48) µm`**
     - Unrouted MOScap specimens: `s418` `@ (485.08, 3077.84) µm`, `s427` `@ (734.16, 3114.30) µm`, `s428` `@ (734.15, 3121.90) µm`, `s429` `@ (734.15, 3159.08) µm`.
   - **Mechanism:** `8` digital gate-enable ports on `sw_bank_26` (`men02, men11, men12, men13, men_b02, men_b11, men_b12, men_b13` -> singleton nets `n247..n254`) were never routed from `cryo_char_ctrl`, and `11` specimen leads (`F1_418, F2_418, F1_427..429, F2_427..429, F3_427..429` -> `n71..n81` / `n228..n240`) were never routed between `sw_bank_26` and `dut_moscap_bank`.
   - **Consequences:**
     - Selecting **`ADDR ∈ {418, 427, 428, 429}`** asserts `READY = 1` and closes `bank_enable[26]`, reaching **`0` DUT devices** (open stub).
     - Out of `2,664` `sw_tg` switches in `cryo_char_block`, **only these `22` `sw_tg`s (`44` `05v0` FETs: `X$11..X$14` and `X$37..X$54` inside `sw_bank_26`) have floating CMOS gates**, with one terminal attached directly to `F1_B26..S3_B26`. During measurements of the `8` surviving codes in Bank 26 (`416` IsoFET and `417, 421..426` MOScaps), floating gate charge can partially turn on those `22` switches into open stubs `F1_418`, `F1_427..429`, adding voltage-dependent parasitic capacitance to Bank-26 C-V sweeps. All other `27` switch banks (`374` active codes) are isolated behind `bank_enable[26] = 0`.
4. **Defect 2 — `sw_bank_31` `ADDR = 511` (`CAL-SHORT`) Missing `F1/S1 <-> F2/S2` Star Bridge:**
   - **Location:** `cryo_char_block__sw_bank_31` at macro-local `(1445.00, 380.00) µm`, die **`(1887.40, 3360.48) µm`**.
   - **Mechanism:** `ADDR = 511` (`men15 = 1`) closes `X$5..X$8`, shorting `F1 == S1` (`F1_511|S1_511`, `joined_sw_bank_31_1`) and shorting `F2 == S2` (`F2_511|S2_511`, `joined_sw_bank_31_2`), with **no metal or resistor bridge between `(F1, S1)` and `(F2, S2)`** (unlike `Slot B` `yield_mismatch_char_block`, which bridges `n511_a` and `n511_b` via `Rcal_511_12`, `rm3 W=1u L=2u` = `0.064 Ω`).
   - **Upstream Closure & Re-Verification (`gf180-cryo-char` PR `#432` `@ f3d0bee0`, Slot A `A.4-r6c`):** Routing all `8` `sw_bank_26` gate enables + `11` MOScap specimen leads and adding the `(F1_511, S1_511) <-> (F2_511, S2_511)` 4-wire Kelvin star bridge in upstream `gf180-cryo-char` closed both defects completely. Re-extracting the full `8,850`-primitive, `2,664`-`sw_tg` hierarchical netlist from the restaged `cryo_char_block.gds` and running `scripts/audit_macro_spice_equivalence.py --strict` verified **`386 / 386` connected active codes, `0` dead codes, `0` floating-gate transmission gates (`0` exposed codes), `cal_short_511_f1_f2_bridged = true`, and `findings = []`** (committed in [`docs/data/silicon_assurance_summary.json`](data/silicon_assurance_summary.json)).

#### 2.1.1 `Release A.5` Thin-Oxide Native-VT NMOS Subset (`codes 368–373, 387–393`): Unmodified vs. Locally Patched Foundry `gf180mcu.lvs` Proof

In `Release A.5` (`gf180-cryo-char` Decision 0007, PR `#440`), `13` of the `40` `array_nnative` specimens (`codes 368–373` at `W = 0.9 µm` and `codes 387–393` at `W = 5.3 µm`, `L = 1.80..9.38 µm`, all satisfying `gf180mcuD` `nat.drc` rule `NAT.4` `L >= 1.80 µm`) have `Dualgate (55/0)` stripped in `design/array-banks/generate.py` to form `3.3 V` thin-oxide native-VT NMOS test structures, leaving `27` thick-oxide `nfet_06v0_nvt` specimens across every corner of the `W × L` matrix (`373` SPICE-modeled PDK DUTs + `13` unmodeled thin-oxide native-VT NMOS DUTs = `386` active DUTs total).

Because unmodified `gf180mcuD` `mos_derivations.lvs` requires `Dualgate` (`ngate_06v0_nvt = tgate & nplus & lvpwell & dg & nat`) for `nfet_06v0_nvt` and excludes `NAT` from `nfet_03v3`, the unmodified foundry LVS deck extracts **no transistor** on those `13` cells. [`scripts/verify_thin_oxide_native_lvs.py`](../scripts/verify_thin_oxide_native_lvs.py) (golden record committed in [`docs/verification/thin_oxide_native_lvs_summary.json`](verification/thin_oxide_native_lvs_summary.json) and enforced in CI by [`tests/test_thin_oxide_native_lvs.py`](../tests/test_thin_oxide_native_lvs.py)) closes the transistor-level LVS gap across the full `cryo_char_block.gds` (`sha256: 60ccf85a5afc...`) alongside unmodified whole-die `layout/lvs.sh` (`250 / 250` circuits, `534,904 / 534,904` devices outside `cryo_char_block`'s `45` pin-abstracted sub-blocks in `20261214-224732-d069837-a5-signoff`):

1. **Unmodified Foundry `gf180mcu.lvs` (`13` thin-oxide native instances omitted from reference SPICE):** **`475 / 475` circuits matched (`100%`)**, **`21,949 / 21,949` flattened top-tree devices (`8,837` unique hierarchical PDK primitives)**, `62` `nfet_06v0_nvt` (`27` in `array_nnative` + `35` in `moscap_bank` codes `423, 442–444`), and `0` devices extracted on `codes 368–373, 387–393` while proving terminal routing to all `121` `dut_array_nnative` pins.
2. **Locally Patched Foundry `gf180mcu.lvs` (`ngate_03v3_nvt_unofficial = tgate.and(nplus).and(lvpwell).not_interacting(dualgate).and(nat)`):** **`488 / 488` circuits matched (`100%`)**, **`21,962 / 21,962` flattened top-tree devices (`8,850` unique hierarchical primitives = `8,837` PDK + `13` `nfet_03v3_nvt_unofficial`)**, extracting **`13` `nfet_03v3_nvt_unofficial`** at exact target `(W, L)` (`0` geometry mismatches across all `40/40` `array_nnative` cells) and **`27` `nfet_06v0_nvt`** in `array_nnative` (`62` block-wide), with **`386 / 386` connected active codes** and **`0` floating-gate `sw_tg`s** in `audit_cryo_char_spice`. (**Note:** `nfet_03v3_nvt_unofficial` is an obviously unofficial verification-only extraction class — **it is not a GF180MCU PDK device and has no foundry SPICE model**.)
3. **Negative Control (`all 40 array_nnative cells specified as nfet_06v0_nvt` under patched deck):** Deterministically rejected (`overall_xref_status = NoMatch`, `fault_detected = true`).

**Method note:** the `475 / 475` and `488 / 488` compares are layout-versus-netlist-extracted-from-the-same-layout — [`scripts/verify_thin_oxide_native_lvs.py`](../scripts/verify_thin_oxide_native_lvs.py) builds each compare reference from that deck's own layout-extracted `.cir` (`cir_to_klayout_schematic`), so they show that each deck round-trips its own extraction (the `13` cells omitted, or extracted as `nfet_03v3_nvt_unofficial`), not layout-versus-independent-schematic — and the independent evidence is the per-code `EXPECTED_ARRAY_NNATIVE` geometry table against the upstream spec, `audit_cryo_char_spice` against the pinned upstream stub, the all-40-as-`nfet_06v0_nvt` negative control, and the whole-die `layout/lvs.sh` record (`20261214-224732-d069837-a5-signoff`).

### 2.2 `rf_char_block` (`Slot A` `v2.1` & `Slot B` `v3`): Metrology Polarity & Bay-Level Oscillator Enable Characterization

- **Switched-Capacitor `LC` Calibration (`cal_en`) & `CBCM` (`phi1`/`phi2`):** Across all `7` LC tanks in `Slot A` (`rf_lc_l1..l6` + `rf_v_lc_vco`) and all `11` LC tanks in `Slot B` (`+ rf_lc_l7..l10`), `cal_en` directly gates symmetrical `nfet_03v3` bottom-plate switches to `VSS` (`cal_en = 0 ->` open $\omega_0$; `cal_en = 1 -> +\Delta C_{\text{ref}}$, $\omega_1 < \omega_0$), matching [`formal/lean/MetrologyProofs.lean`](../formal/lean/MetrologyProofs.lean) `100%`. Every `cbcm_sel_branch` gates `vsup` charging strictly on `NAND(sel, phi1)` (`pfet_03v3`) and `drain` discharging strictly on `AND(sel, phi2)` (`nfet_03v3`), and functional simulation of `rf_osc_mux32` across all `32` channels (`1,024` input/select vectors) confirms zero contention on `rf_osc_out` (`RO_OUT`).
- **Bay-Level Oscillator Power Granularity (Bench `I_DD` Note):** While `RO_OUT` multiplexing is strictly 1-hot per oscillator and `meas_en = 0` powers down `100%` of RF bays (`0` static oscillator current), active oscillator power (`meas_en = 1`) is decoded into **mutually exclusive bay enables**:
  - `en_lc = meas_en & ~dut_sel[7] & ~dut_sel[6]`: powers all `7` Page-0 LC tanks simultaneously;
  - `en_tl = meas_en & ~dut_sel[7] & dut_sel[6]`: powers all `9` transmission-line rings in `rf_tl_bay`;
  - `en_t = meas_en & dut_sel[7] & ~dut_sel[6]`: powers all `15` gate-resistance rings in `rf_t_bay`;
  - `ro_en (rf_sub_bay) = meas_en & dut_sel[7] & dut_sel[6] & ~page_ext`: powers `1` substrate-noise aggressor ring;
  - `en_ext_b` (`Slot B` Page 1, `dut_sel[7:6]==2'b11 & (dut_sel[4] | dut_sel[3])`): powers `4` extended LC spirals (`l7..l10`) + `13` extended $R_g$/TL rings (`17` oscillators).
  - Standalone reference rings `Xro3v3` and `Xro6v0` are gated exclusively by `ro3v3_en` and `ro6v0_en`. Bench `INA228` `VDD` current telemetry during an active `RO_OUT` frequency read therefore reflects the active bay's total current rather than a single isolated oscillator.

### 2.3 `Slot B` Custom Macros (`5 / 5` `100%` Clean)

- **`yield_mismatch_char_block` (`r4`):** `1,024`-code SPICE gate + switch simulation confirms `134 / 134` 1-hot `kelv_sw8` switch banks, `0` floating gates, `0` multi-DUT shorts, `ADDR = 510 -> CAL-OPEN`, `ADDR = 511 -> CAL-SHORT` (with `Rcal_511_12` and `Rcal_511_34` star bridges present), and `ADDR = 254/255 -> OPEN`.
- **`antifuse_macro` (`Slot A` & `Slot B`):** `352` (`array_region_i`) + `352` (`array_region_ii`) + `320` (`array_region_iii`) = `1,024` unique `(WL_r, BL_c)` bitcells across `12` geometry/oxide splits; cycle-accurate SPICE SPI simulation of `antifuse_digital_top` confirms `1`-hot `(row_onehot, col_onehot)` selection, idle `0`-hot state, rejection of unarmed `A_FIRE (0x78)`, acceptance of armed `A_FIRE (0x78)`, and `program_leg` `7.5 kΩ` `ppolyf_u_1k_6p0` ballast + `PON & RON == 0` transistor interlock.
- **`efuse_otp_array` + `efuse_otp_ctrl` (`64b` Slot A & `256b` Slot B):** Exact positional bitline order `bl[7:0]`, `64 / 64` and `256 / 256` `(row_sel, col_sel)` 1-hot blow/read bijection, rejection of premature `prog_en` prior to the 2nd post-reset clock edge, and exact `[MSB:0]` `row_sel`/`col_sel` buffer routing in `chip_top.pnl.v`.
- **`charge_pump_load_macro` (`Slot B`):** Exact nodal conductance solver across `33` `ppolyf_u_1k_6p0` (`1 kΩ/sq`) resistor segments and `24` cascode `nfet_06v0` switches confirms `G(0) = 0.000 µS`, `G(1) = 2.0833 µS` (`480 kΩ`), `G(c) = c · G(1)` across all `64` codes `0..63` (`G(63) = 131.25 µS`, `R_eq(63) = 7.619 kΩ`), and `0` `[5:0]` vs `[0:5]` bit reversal in `chip_top.pnl.v`.

---

## 3. Track 3 Detailed Findings: Whole-Die Physical Silicon ERC

### 3.1 High-Current Pulse & Power Path Bottleneck Audit (`Metal1..5`, `Via1..4`)

Using GF180MCU `5LM` (`11 kÅ` `Metal5`) nominal parasitic parameters (`0.090 Ω/sq` `Metal1..4`, `0.040 Ω/sq` `Metal5`, `4.5 Ω/via`, `110 °C` DC EM limits `1.0 mA/µm` `Metal1..4`, `2.4 mA/µm` `Metal5`, `0.40 mA/cut` `Via1..3`, `0.60 mA/cut` `Via4`), [`scripts/audit_die_erc_kelvin_em.py`](../scripts/audit_die_erc_kelvin_em.py) traced every high-current and HV bond-pad net from outside its `6,464`-via pad cell across top-level OpenROAD routing to its target macro boundary:

| Die | Net (`Pad`) | Target Macro & Role | Min Metal Width (`µm`) & `(x, y)` | Min Via Cluster Cuts & `(x, y)` | Est. Series $R_{\text{trace}}$ (`Ω`) | Target Current (`mA`) | Peak Via Ratio (`×` DC EM) | Est. `IR` Drop (`V`) | Verdict |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Slot A** | **`VPROG`** (`east 11`) | `efuse_otp_array.VPROG` (`30 mA` blow) | `0.280` (`M2..M4` `@ 2191.6, 2328.2`), `0.440` (`M5`) | **`1` cut** (`Via2 @ 3555.2, 2647.4`; `Via3 @ 3481.8, 2647.4`; `Via4 @ 2191.6, 2318.0`) | **`275.3 Ω`** | `30.0` | **`75.0×`** | **`8.26 V`** | **FAIL (IR-clamps blow `< 11.5 mA`)** |
| **Slot B** | **`VPROG`** (`east 11`) | `efuse_otp_array.VPROG` (`30 mA` blow) | `0.280` (`M3..M4` `@ 2648.0, 3183.0`), `0.440` (`M5`) | **`1` cut** (`Via3 @ 3549.6, 2688.3`; `Via4 @ 2648.0, 3184.7`) | **`259.3 Ω`** | `30.0` | **`75.0×`** | **`7.78 V`** | **FAIL (IR-clamps blow `< 11.5 mA`)** |
| **Slot A** | `efuse.VSS` (`PDN`) | `efuse_otp_array.VSS` ground return | Wide `M4/M5` core PDN mesh (`1,742.5 µm²` overlap) | **`6,282` `Via4` cuts** | `< 0.1 Ω` | `30.0` | `0.01×` | `< 0.003 V` | **PASS** |
| **Slot B** | `efuse.VSS` (`PDN`) | `efuse_otp_array.VSS` ground return | Wide `M4/M5` core PDN mesh (`192.0 µm²` overlap) | **`648` `Via4` cuts** | `< 0.1 Ω` | `30.0` | `0.08×` | `< 0.003 V` | **PASS** |
| **Slot A** | **`VPP`** (`east 3`) | `antifuse_macro.VPP` (`7.5 kΩ` ballasted) | `0.280` (`M2..M4` `@ 3492.4, 792.9`) | **`1` cut** (`Via2 @ 3555.2, 959.0`; `Via3/4 @ 3492.4`) | `149.4 Ω` | `1.13` (`10 µs` pulse) | `2.82×` (`< 3×` pulse) | `0.169 V` | **WARN (`4.04 mA/µm` `M2..4`; safe @ `≤ 0.85 mA`)** |
| **Slot B** | **`VPP`** (`east 3`) | `antifuse_macro.VPP` (`7.5 kΩ` ballasted) | `0.280` (`M2..M4` `@ 3491.9, 792.9`) | **`1` cut** (`Via2 @ 3555.2, 959.0`; `Via3/4 @ 3491.9`) | `149.4 Ω` | `1.13` (`10 µs` pulse) | `2.82×` (`< 3×` pulse) | `0.169 V` | **WARN (`4.04 mA/µm` `M2..4`; safe @ `≤ 0.85 mA`)** |
| **Slot A** | **`BLG_I..III`** (`north 13/15/17`) | `antifuse_macro` bitline external SMU | `0.280` (`M2..M4` ~`3.5–4.0 mm` N-to-SE run) | **`1` cut** per transition cluster | `1,092–1,342 Ω` | `1.13` (`10.0` unballasted!) | `2.82×` (`25×` @ `10 mA`) | `1.23–1.52 V` | **SMU compliance `≤ 1.0–1.2 mA` mandatory** |
| **Slot B** | **`BLG_I..III`** (`north 13/15/17`) | `antifuse_macro` bitline external SMU | `0.280` (`M2..M4` ~`3.5–4.0 mm` N-to-SE run) | **`1` cut** per transition cluster | `1,049–1,367 Ω` | `1.13` (`10.0` unballasted!) | `2.82×` (`25×` @ `10 mA`) | `1.19–1.54 V` | **SMU compliance `≤ 1.0–1.2 mA` mandatory** |
| **Slot A** | **`PUMP_OUT`** (`east 12`) | `charge_pump_5v_compact.vout` | `0.280` (`M2..M4`), `0.440` (`M5`) | **`1` cut** (`Via2/3/4 @ 1914.9`) | `1,265.6 Ω` | `< 0.10` (monitor only) | `< 0.25×` (@ `0.1 mA`) | `< 0.13 V` | **PASS for Hi-Z Vout sense (`R_trace = 1.27 kΩ`)** |
| **Slot B** | **`PUMP_OUT`** (`east 12`) | `charge_pump` + `charge_pump_load` | `0.280` (`M2..M4`), `0.440` (`M5`) | **`1` cut** (`Via2/3/4 @ 2023.6`) | `796.0 Ω` | `0.66` (DC @ code `63`) | `1.65×` (@ code `63`) | `0.525 V` | **WARN (codes `0..38` `≤ 0.40 mA` `1.0×` DC EM)** |

#### Post-Fix Closure (`librelane/pdn/pdn_cfg.tcl` `v3`) & Final Certified Signoff Metrics (`A.4-r6c` & `B.0-r5`)

Rather than relying on OpenROAD `NONDEFAULTRULE` (`TritonRoute` `FlexPA` still emits `0.280 µm` `TAPER` pin-access stubs and disables NDRs via `GRT-0273` under `GRT_ADJUSTMENT = 0.3`), `librelane/pdn/pdn_cfg.tcl` (`v3`) deterministically pre-straps all **9** `hv_PAD[0..8]` nets immediately after `pdngen` as OpenDB-obstacle-verified `SPECIAL` + `DoNotTouch` `dbSWire` trunks with `10 nm`-snapped (`20 DBU`) **1-cut TechLEF via grids** (`0` custom `+ RECT` `DEF VIAS` -> **`0` Magic-vs-KLayout XOR**, **`0` DRC**, **`0` Magic Illegal Overlaps**), while keeping Tier-0 `analog_PAD[*]` (`F1..F4, S1..S4, GUARD`) at `1×` default width. Re-running `scripts/audit_die_erc_kelvin_em.py --strict` on the final certified `Slot A` (`1561ab983c51...`) and `Slot B` (`fdc5c2fc2627...`) `chip_top.gds` files passed with **`0` findings and `0` warnings across all `74` pads**:

| Net (`hv_PAD`) | Target Current | Final Slot A (`A.4-r6c`) $R_{\text{trace}}$ / `IR` (Budget) | Final Slot B (`B.0-r5`) $R_{\text{trace}}$ / `IR` (Budget) | Min Metal Width | Min Via Cluster Cuts | Final Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`VPROG`** (`hv_PAD[4]`) | `30.0 mA` | **`4.55 Ω` / `0.136 V`** (`0.50 V`) | **`8.94 Ω` / `0.268 V`** (`0.50 V`) | **`11.20 µm`** (`M2..M5`) | **`81` cuts** (`9×9` `@ 1.00 µm`) | **PASS (`0` findings, `0` warnings)** |
| **`efuse.VSS`** (`PDN`) | `30.0 mA` | `< 0.1 Ω` / `< 0.003 V` | `< 0.1 Ω` / `< 0.003 V` | Core PDN mesh | **`6,282` / `648` `Via4` cuts** | **PASS** |
| **`VPP`** (`hv_PAD[0]`) | `1.13 mA` | **`25.63 Ω` / `0.029 V`** (`0.50 V`) | **`25.63 Ω` / `0.029 V`** (`0.50 V`) | **`1.80 µm`** (`M2..M5`) | **`9` cuts** (`3×3` `@ 0.60 µm`) | **PASS (`0` findings, `0` warnings)** |
| **`VDDH_I..III`** (`hv_PAD[1..3]`) | `1.13 mA` | **`34.38 .. 51.88 Ω` / `0.039 .. 0.059 V`** (`0.50 V`) | **`34.38 .. 51.88 Ω` / `0.039 .. 0.059 V`** (`0.50 V`) | **`1.80 µm`** (`M2..M5`) | **`9` cuts** (`3×3` `@ 0.60 µm`) | **PASS (`0` findings, `0` warnings)** |
| **`PUMP_OUT`** (`hv_PAD[5]`) | `0.66 mA` | **`172.95 Ω` / `0.114 V`** (`0.25 V`) | **`134.03 Ω` / `0.088 V`** (`0.25 V`) | **`1.80 µm`** (`M2..M5`) | **`9` cuts** (`3×3` `@ 0.60 µm`) | **PASS (`0` findings, `0` warnings)** |
| **`BLG_I_MON / II / III`** (`hv_PAD[6..8]`) | `1.13 mA` | **`213.41 / 202.34 / 191.28 Ω` / `0.216 .. 0.241 V`** (`0.50 V`) | **`213.41 / 202.34 / 191.28 Ω` / `0.216 .. 0.241 V`** (`0.50 V`) | **`1.52 µm`** (`M2..M5`) | **`6` cuts** (`2×3` `@ 0.56×0.54 µm`) | **PASS (`0` findings, `0` warnings)** |

---

### 3.2 Top-Level 4-Wire Kelvin Separation & Crosstalk Coupling Audit (`100%` PASS)

Both `Slot A` (`cryo_char_block`) and `Slot B` (`yield_mismatch_char_block`) place their guarded 4-wire Kelvin characterization macro flush against the North edge of `CORE_AREA` (`y = 4680.0 µm`), directly beneath North guarded pads `1..8, 10` (`S1, F1, F2, S2, F3, S3, F4, S4, GUARD` at `y = 4746.0 µm`):

| Metric | Slot A (`Release A.4 r6c`) | Slot B (`Release B.0 r5`) | Requirement |
| :--- | :---: | :---: | :---: |
| **Distinct Top-Level Guarded BEOL Clusters** | **`9 / 9`** (`0` `F_k <-> S_k` shorts) | **`9 / 9`** (`0` `F_k <-> S_k` shorts) | `9 / 9` isolated |
| **1-to-1 Macro LEF Boundary Pin Arrival** | `F1..F4, S1..S4, GUARD` -> `cryo_char_block` (`9 / 9`) | `F1..F4, S1..S4, GUARD` -> `yield_mismatch_char_block` (`9 / 9`) | Exact 1-to-1 |
| **`S1..S4` Top-Level Trunk Length (`M2 / M3 / M4`)** | `24.5–79.3 µm` `M2`, `1.8–21.4 µm` `M3`, `3.2–62.0 µm` `M4` | `24.5–79.3 µm` `M2`, `1.8–21.4 µm` `M3`, `3.2–62.0 µm` `M4` | Minimal North drop |
| **Parallel Run Within `5 µm` / `10 µm` of Any Aggressor** | **`0.000 µm`** | **`0.000 µm`** | `<= 5.0 µm` |
| **Minimum Distance from `S1..S4` to Nearest Aggressor** | **`879.3 µm`** (`S4` to `BLG_I_MON`) | **`879.3 µm`** (`S4` to `BLG_I_MON`) | `>= 2.0 µm` |

---

### 3.3 Full-Die `NWELL` / `DNWELL` / Isolated-`LVPWELL` Well-Tap Audit (`100%` PASS)

Hierarchical `DeepShapeStore` boolean interaction checks across `DNWELL (12/0)`, `Nwell (21/0)`, `LVPWELL (204/0)`, `COMP (22/0)`, `Pplus (31/0)`, `Nplus (32/0)`, and `Contact (33/0)` confirm **`100%` active well-tap coverage** across both dies:

| Well-Tap Metric | Slot A (`Release A.4 r6c`) | Slot B (`Release B.0 r5`) |
| :--- | :---: | :---: |
| `NWELL (21/0)` Merged Polygons | `5,815` | `3,544` |
| `DNWELL (12/0)` Merged Polygons | `43` | `5` |
| Combined `NWELL ∪ DNWELL` N-Tubs | `7,268` | `4,388` |
| **Untapped / Floating `NWELL ∪ DNWELL` N-Tubs** | **`0`** | **`0`** |
| Isolated `LVPWELL (204/0)` Pockets Inside `DNWELL` | `42` | `4` |
| **Untapped / Floating Isolated `LVPWELL` Pockets** | **`0`** | **`0`** |

---

## 4. Reproducibility Commands

```bash
# 1. Run fast CI unit + fault-injection negative-control tests (< 0.05 s stdlib; ~6 s with klayout.db + staged ip/)
python3 -m unittest tests/test_macro_spice_equivalence.py tests/test_die_erc_kelvin_em.py -v

# 2. Run full Track 1 Macro SPICE-to-Spec Equivalence Audit against staged Slot A & Slot B ip/ trees
python3 scripts/audit_macro_spice_equivalence.py \
  --slot-a-ip "$WS3_A4_IP_DIR" \
  --slot-b-ip "$WS3_B0_IP_DIR" \
  --cryo-extracted-cir "$WS3_CRYO_EXTRACTED_CIR" \
  --slot-a-pnl "$WS3_A4_PNL" \
  --slot-b-pnl "$WS3_B0_PNL"

# 3. Run full Track 3 Physical Silicon ERC Audit on certified Slot A & Slot B chip_top.gds (~40 s total)
python3 scripts/audit_die_erc_kelvin_em.py \
  --slot-a-gds "$WS3_A4_GDS" --slot-a-ip "$WS3_A4_IP_DIR" \
  --slot-b-gds "$WS3_B0_GDS" --slot-b-ip "$WS3_B0_IP_DIR"
```
