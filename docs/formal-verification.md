# Cross-Stack Silicon-to-Host Formal Verification (`Lean 4` + `Yosys/Z3`)

This document describes the formal verification and post-LVS silicon-assurance architecture used in `gf180-ws-run3` across **Slot A (`Release A.5`, `f1d4f6b426e7...`, `534,904` whole-die LVS-matched devices + `475/475` unmodified / `488/488` patched full-macro `cryo_char_block` circuits across `21,949` unmodified / `21,962` patched devices; succeeding `Release A.4`, `1561ab983c51...`)**, **Slot B (`Release B.0`, `fdc5c2fc2627...`, `409,834` LVS-matched devices; `944,738` combined whole-die devices)**, the **4-board guarded Kelvin & triaxial chip-on-board (COB) test fixture**, and the **`wsboard` Python / `STM32G431RBT6` host stack** — and documents concrete pre-tapeout silicon defects in custom mixed-signal macros that passed whole-die foundry LVS (`535,095` devices on pre-fix Slot A `r4`; `410,315` devices on pre-fix Slot B `r3`), DRC, 24-rule antenna checks, 9-corner STA, and top-level `cocotb` simulation with zero errors before being caught and closed to **`0` defects** by GDS-to-SPICE-to-Spec equivalence checking (`Lean 4`, `Yosys/Z3`, and [`scripts/audit_macro_spice_equivalence.py`](../scripts/audit_macro_spice_equivalence.py); see [`docs/silicon-assurance-audit.md`](silicon-assurance-audit.md) and [`docs/analog-and-gls-signoff.md`](analog-and-gls-signoff.md) for the full post-fix `0`-defect quantitative signoff reports).

---

## 1. Why Standard Open-Source Tapeout Signoff Leaves Structural Blind Spots

Standard digital and mixed-signal physical signoff verifies **pairwise adjacent representations**:

1. **RTL vs. behavioral testbenches (`cocotb` / `iverilog` / `Verilator`):** Exercises top-level digital SystemVerilog (`src/*.sv`) against hand-written behavioral Verilog blackboxes (`*_behav.v`) for hard analog and characterization macros.
2. **Synthesized powered netlist (`chip_top.pnl.v`) & macro `.spice` vs. physical `GDS` (`Netgen` & Foundry `gf180mcu.lvs`):** Confirms that extracted physical polygons match the reference gate/transistor netlists supplied to LVS.
3. **Physical `GDS` vs. foundry rule decks (`DRC`, `Antenna`, `9-corner OpenSTA`):** Confirms geometric legality, charge-damage limits, and synchronous setup/hold timing.

Each pairwise check is necessary, yet two **chasm boundaries** remain unverified by the union of all three:

- **The Two LVS-Tautology Macro Blind Spots (Mode A & Mode B):** Custom mixed-signal and device-characterization macros (`cryo_char_block`, `rf_char_block`, `yield_mismatch_char_block`, `antifuse_macro`, `efuse_otp_array`) defeat traditional LVS whenever the LVS reference `.spice` netlist is not authored independently of layout, while top-level digital simulation binds against a separate hand-authored behavioral Verilog stub (`*_behav.v`):
  - *Mode A — Common-Cause Programmatic Generator (`Slot B` `yield_mismatch_char_block`):* One Python builder script emits **both** `.gds` and `.spice`. Any algebraic bug in the generator's gate predecoder (`(31 >> 2) & 3 == 3`) appears identically in layout and LVS reference SPICE (`0` LVS errors) while `*_behav.v` masks it in `cocotb`.
  - *Mode B — Layout-Extracted Reference SPICE Tautology (`Slot A` `cryo_char_block`):* A macro assembly flow (`layout/netlist.py`) extracts its LVS reference `.spice` directly from the assembled macro layout itself (`unconnected pins 288`, empty pin-only subcell headers). Unrouted floating CMOS transmission-gate enables (`sw_bank_26`) and missing 4-wire Kelvin calibration star bridges (`sw_bank_31` `ADDR = 511`) match themselves `100%` in whole-die Foundry `gf180mcu.lvs` (`535,095 / 535,095` devices) and pass `cocotb` against `cryo_char_block_behav.v`.
- **The Post-LVS Physical Current-Density & IR-Drop Blind Spot:** Standard DRC and LVS treat a `0.280 µm` single-track signal wire with a single `0.26 × 0.26 µm` via cut identically to a `10 µm` power strap (`0` DRC/LVS errors), even on a `30 mA` eFuse blow supply (`VPROG`, `259–275 Ω` series resistance -> `75×` DC via EM and `~11 mA` `IR`-drop current starvation; see [`docs/silicon-assurance-audit.md`](silicon-assurance-audit.md)).
- **The Die-to-PCB-to-Host Boundary Blind Spot:** Chip-level signoff terminates at `chip_top.gds` bond-pad openings (`37/0`). It does not check whether counter-clockwise wire-bond numbering (`1..74`), the `71 - n` pin-order inversion between the COB plug (`70DP`) and carrier motherboard receptacle (`70DS`), the carrier PCB IPC-D-356A copper netlist (`board/fab/board.d356`), `STM32G431RBT6` controller GPIO tables (`firmware/src/generated/board_pins.h`), and MSB-first Python SPI frame packers (`host/src/wsboard/`) agree bit-for-bit without `[9:0]` vs. `[0:9]` bus reversals or branch-level drift.

```mermaid
flowchart LR
    L1["Layer 1: Lean 4 Specs & Proofs<br/>(144 Theorems, 0 sorry, 0 axioms)"] <--> L2["Layer 2: Yosys clk2fflogic + Z3<br/>(121 Unbounded RTL Proofs)"]
    L2 <--> L3["Layer 3: Post-PnR chip_top.pnl.v<br/>& Macro SPICE Gate Cones"]
    L3 <--> L4["Layer 4: chip_top.gds Layer 37/0<br/>(74 CCW 60x60 um Bondpads)"]
    L4 <--> L5["Layer 5: pinmap.csv & 71-n Mirror<br/>+ board.d356 IPC-D-356A Copper"]
    L5 <--> L6["Layer 6: STM32G431RB board_pins.h<br/>& wsboard SPI Frame Endianness"]
    L6 <--> L7["Layer 7: 24/24 Injected RTL<br/>Mutants Killed (Non-Vacuity)"]
```

---

## 2. The 7-Layer Silicon-to-Host Formal Verification Stack

The verification suite in [`formal/`](../formal/README.md) and [`tests/test_cross_stack_equivalence.py`](../tests/test_cross_stack_equivalence.py) closes these boundaries in **`~6.5 s`** for the full dual-layer RTL/Lean spine (and **`~9.5 s`** for full binary GDS + post-PnR powered-netlist cross-stack verification across both `Slot A` and `Slot B`):

| Layer | Artifact & Tooling | Scope & Machine-Checked Guarantees |
| :--- | :--- | :--- |
| **1. Unbounded Mathematical & FSM Proofs** | **Lean 4.36.0** (`0 sorry`, `0` custom or compiler-trust axioms; pure kernel `[propext, Classical.choice, Quot.sound]`)<br/>[`formal/SpineProofs.lean`](../formal/SpineProofs.lean) (`80`), [`TrngNistProofs.lean`](../formal/lean/TrngNistProofs.lean) (`28`), [`SlotBProofs.lean`](../formal/lean/SlotBProofs.lean) (`19`), [`MetrologyProofs.lean`](../formal/lean/MetrologyProofs.lean) (`17`) | **`144` theorems:** 16-state Johnson-Gray CDC ring closure, 1-bit Hamming distance & modulo-16 delta unwrapping; `cbcm_drive` non-overlap & dead-time invariants; tear-free `SEL0`/`SEL1` shadow commit & 5-way `SPI_MISO` bus safety; `current_adc_ctrl` (`DR-0005`) pulse-to-count exactness, `32,768`-pulse saturation, `R2_HEADSTART=3` latency cancellation & strict ranking termination; `cryo_char_ctrl` `1,024`-address one-hot mutex & `306` `CUT_PATHS` isolation; `rf_char_block` `256`-code DUT & `32`-oscillator one-hot gating; **NIST SP 800-90B** vetted `SHA-256` (`512 -> 128`) full-entropy threshold ($H_0 \ge 3/8$), 32-bit marginal min-entropy optimality, exact $\mathbb{Z}[\sqrt{2}]$ binomial tail proofs of `C_RCT = 41` and `C_APT = 410 / 411` ($\alpha \le 2^{-20}$), `1,024`-sample startup gate, taint-free flush & disjoint-index `0x77` pop-on-read zero-replay; Slot B `1,024`-address 1-`CLK` break-before-make, `256`-bit `{row[4:0], col[2:0]}` eFuse bijection & `0xA2`+`ARM` interlock, `PDN_STEP_CTRL` `2^div` square-wave & `x^16+x^14+x^13+x^11+1` Galois LFSR non-lockup; and closed-form 2-equation switched-cap `LC`, Cramer `PeriMIMC1/2`, `±I` Kelvin thermoelectric cancellation, and `1:1` differential CBCM identifiability. |
| **2. Multi-Clock SystemVerilog RTL SMT** | **Yosys (`clk2fflogic` / `dffunmap`) + Z3**<br/>[`formal/smt/*.smt2`](../formal/smt/) across `21` suites | **`121 / 121` unbounded `UNSAT` proofs:** synthesizes actual SystemVerilog RTL (`src/*.sv`, `chip_top.sv`, `chip_core.sv`) without single-clock simplifying assumptions — modelling asynchronous `SPI_SCLK`/`SPI_CS_N` edges against the `25 MHz` core `CLK`, dual-edge `negedge clk` `current_adc` pulse gating, stopped-oscillator (`0 Hz`) async resets, mid-cycle `MEAS_EN=0` / `RST_N=0` switch clearing, and RTL-to-Lean transition-relation equivalence miters. |
| **3. Post-PnR `chip_top.pnl.v` & Macro SPICE Gate Cones** | **OpenROAD `chip_top.pnl.v` + SPICE Evaluator + Yosys/Z3**<br/>[`tests/test_cross_stack_equivalence.py`](../tests/test_cross_stack_equivalence.py) | Parses all placed standard cells, macros, and IO pads in both `Slot A` (`96,848` `7t5v0` cells) and `Slot B` (`57,753` `7t5v0` cells): verifies **`0` `03v3` cells** in the `5.0 V` core, **`0` floating/undriven digital input pins**, and **`0` multi-driver nets**; extracts the placed-and-routed gate cones for `SPI_MISO` (`\bidir[4].pad`), `i_sel_reg -> ADDR[9:0]`, and `cbcm_phi1`/`cbcm_phi2` into Yosys/Z3 (`UNSAT`); and evaluates custom macro SPICE gate predecoders across all `1,024` codes against the behavioral spec. |
| **4. Physical GDS Bond-Pad Ring (`37/0`)** | **Binary GDSII `37/0` (`LAYER_PAD`) Parser**<br/>`chip_top.gds` (`Slot A` & `Slot B`) | Extracts all `37/0` polygons (`74` `60 × 60 µm` outer bond-pad openings + `8` outer sealring trench shapes = `82` total; `0` interior shapes), walks all `74` bond pads counter-clockwise from SW `(526.0, 58.0) µm` (`south 1 = CLK`), and verifies 100% pad-coordinate and `SREF` cell-type identity (`in_s`, `in_c`, `bi_24t`, `asig_5p0`, `dvdd`, `dvss`, `vpp_hv_pad_dw2ps`, `bare_hv_pad`) between `Slot A`, `Slot B`, `src/chip_top.sv`, and `docs/board/pinmap.csv`. |
| **5. COB Mezzanine Mirror & PCB Copper** | **`docs/board/pinmap.csv` + `board/fab/board.d356`** | Verifies `board_mezzanine_pin == 71 - cob_mezzanine_pin` across all `64` routed COB pins (+ `10` shared `GND` bond pads `{9, 19, 27, 34, 36, 46, 57, 63, 71, 73}`) and cross-checks every pin `J1 -1 .. J1 -70` in the JLCPCB IPC-D-356A copper test netlist (`50` named signal/supply nets + `14` `SPARE_P*` nets + `6` extra `GND` pins `{10, 18, 26, 46, 53, 61}`). |
| **6. Controller Firmware & Host Endianness** | **`firmware/src/generated/board_pins.h` + `host/src/wsboard/`** | Verifies all `13` `STM32G431RBT6`-driven/monitored die digital signals (`CLK`, `RST_N`, `SPI_SCLK`, `SPI_MOSI`, `SPI_MISO`, `CS_N_AF`, `CS_N_EF`, `CS_N_AUX`, `CS_N_SEL`, `CS_N_RF`, `RO_OUT`, `READY`, `BUSY_AF`) map to the exact `J1` mezzanine pin and direction, and verifies `SelectRegisterBlock.encode` -> MSB-first `0x80`/`0x81` SPI frames -> `sel_reg.sv` -> post-PnR `ADDR[9:0]` bit-0 LSB .. bit-9 MSB ordering across all `1,024` addresses with zero `[9:0]` vs. `[0:9]` bit-reversal. |
| **7. Mutation-Kill Non-Vacuity Gate** | **`24 / 24` Fault-Injected RTL Mutants**<br/>[`formal/verify_spine.py`](../formal/verify_spine.py) (`--inject-fault`) | Injects `24` distinct hardware bugs into isolated temporary RTL copies (CBCM phase overlap, missing dead time, binary-counter CDC replacement, stopped-oscillator sync-reset trap, `SEL0` shadow tear, `SPI_MISO` stuck `OE`, unarmed eFuse blow, omitted `SOFT_RST` abort, skipped `R2_HEADSTART`, bypassed `CUT_PATHS`, off-by-one `C_RCT`/`C_APT=325`, missing `0x77` FIFO pop, omitted Slot B break-before-make blanking, degenerate LFSR tap `0x3400` lockup) and verifies Z3 produces a `sat` counterexample for every single mutant (`100%` kill rate). |

---

## 3. Pre-Tapeout Case Studies

### Case Study 1: The `ADDR 254/255` vs. `510/511` Gate-Level Calibration Decoder Alias in Slot B (`yield_mismatch_char_block`)

#### The Defect
In Slot B (`Release B.0`, pre-fix build `r3`), `yield_mismatch_char_block` integrates `134` 4-wire Kelvin transmission-gate switch banks (`80` Pelgrom differential pairs, `48` 3-site `DEF-*` yield structures, `4` thermal/PDN sensors, and `2` on-die calibration standards) plus `8` Liberty/gradient ring oscillators (`ADDR = 480..487`) behind a `10`-bit registered address decoder (`ctrl_div`).

To match Slot A's de-embedding protocol (`Q2` / `Q3` / `Q4`), the behavioral specification (`yield_mismatch_char_block_behav.v` and `provenance.json`) placed the two on-die calibration standards at the top of the lower `512`-code half-space:
- `ADDR = 510` (`10'b01_1111_1110`, group `g = 31`, member `idx = 14`): **`CAL-OPEN`** (matched mux-leakage baseline).
- `ADDR = 511` (`10'b01_1111_1111`, group `g = 31`, member `idx = 15`): **`4-Wire Kelvin Star Short`** ($R_{\text{bus}}$ lead-resistance standard).

Inside the custom standard-cell Python generator (`build_ctrl_div_subcell`), all lower Kelvin groups `g ∈ {1..8, 10}` reside in `ADDR < 256` (`addr_q[9:8] == 2'b00`), so the 2-bit upper predecoder formed:

```spice
Xg_hi89  aqn_8 aqn_9 hi89_0  VDD VDD VSS VSS yield_mismatch_char_block__sc_and2_1
Xp67_3   aq_6  aq_7  d67_3   VDD VDD VSS VSS yield_mismatch_char_block__sc_and2_1
Xp67h_3  d67_3 hi89_0 d679_3 VDD VDD VSS VSS yield_mismatch_char_block__sc_and2_1
```

When emitting group-select gates `for g in KELV_GROUPS` (`(1, 2, 3, 4, 5, 6, 7, 8, 10, 31)`), the generator indexed `d45_{g & 3}` and `d679_{(g >> 2) & 3}`:

```spice
Xgu_31   d45_3 d679_3 g_raw_31 VDD VDD VSS VSS yield_mismatch_char_block__sc_and2_1
```

Because `(31 >> 2) & 3 == 3`, `Xgu_31` was wired to `d679_3` (`hi89_0 = ~addr_q[8] & ~addr_q[9]`) instead of `addr_q[8] & ~addr_q[9]`. That 2-bit slice silently reduced `g = 31` modulo `16` to `g = 15` (`6'b00_1111`):
- Physical switches `Xsw_510` (`CAL-OPEN`) and `Xsw_511` (`CAL-SHORT`) decoded at **`ADDR = 254`** (`10'b00_1111_1110`) and **`ADDR = 255`** (`10'b00_1111_1111`).
- Dialing **`ADDR = 510` or `ADDR = 511`** (`addr_q[8] = 1`) forced `hi89_0 = 0`, `g_raw_31 = 0`, `valid_kelv = 0`, `kelv_en_q = 0`, and `READY = 0`, leaving every switch open during automated calibration brackets.

#### Why Every Traditional Signoff Check Passed (`0` Errors)
1. **Whole-Die Foundry `gf180mcu.lvs` (`410,315` extracted devices) & `Netgen.LVS`:** **PASS (`0` mismatches).** Both `yield_mismatch_char_block.gds` and `yield_mismatch_char_block.spice` were emitted by the same `StdCellMultiRowBuilder` script, so layout and LVS reference netlist agreed `100%` on `Xp67h_3` / `Xgu_31`.
2. **Top-Level `cocotb` & `iverilog`/`Verilator` Simulation:** **PASS (`0` failures).** Digital simulation instantiated `yield_mismatch_char_block_behav.v`, whose hand-written expression `(addr_q == 10'd510 || addr_q == 10'd511)` responded at `510` and `511`.
3. **Foundry DRC, `24`-Rule Deep Antenna, and `9`-Corner Post-RCX `OpenSTA`:** **PASS (`0` violations, `0.000 ns` WNS).** `Xgu_31` was a legal, properly powered, timing-clean `gf180mcu_fd_sc_mcu7t5v0__and2_1` cell.

#### How Lean 4 + Z3 Caught It — and Proved Both Pre-Fix Safety and Post-Fix `1,024 / 1,024` Exactness
Translating the extracted SPICE gate predecoder (`grpRawGate`, `validKelvGate`) alongside the behavioral specification (`grpRawBehav`, `validKelvBehav`) into [`formal/lean/SlotBProofs.lean`](../formal/lean/SlotBProofs.lean) and [`formal/smt/yield_mismatch_b0_proofs.smt2`](../formal/smt/yield_mismatch_b0_proofs.smt2) immediately failed naive `1,024`-code equivalence with Z3 counterexample `addr_q = 10'd254` (`#b0011111110`) and isolated the exact 4-address discrepancy `{254, 255, 510, 511}`:

1. **Exact Pre-Fix Characterization & Non-Shorting Proof (`r3`):** Because group `15` (`ADDR = 240..255`) was otherwise completely unpopulated (`15 ∉ KELV_GROUPS`) and `Xvk_31` still gated `d23_3 & aq_1` (`idx ∈ {14, 15}`), `yield_kelv_1024_addr_pairwise_mutex` (`SlotBProofs.lean`) proved via `isKelvGroup_mod16_inj` that **zero multi-DUT bus shorts could occur across all `1,024` codes** even in `r3`, and `yield_gate_vs_behav_cal_alias_characterization` proved `1,020 / 1,024` agreement with `CAL-OPEN` / `CAL-SHORT` mapped cleanly to `254` / `255`.
2. **Unconditional `1,024 / 1,024` Post-Fix Equivalence Proof (`r4` / final `B.0-r5` `fdc5c2fc2627...`):** Routing `hi89_1 = addr_q[8] & ~addr_q[9]` to `Xgu_31` (`grpRawGateFixed` / `validKelvGateFixed`) upgrades the Lean 4 and Z3 theorems to unconditional universal equality across all `1,024` addresses and all `134` physical Kelvin switches (`yield_fixed_gate_1024_valid_equiv` and `yield_fixed_gate_1024_dutsel_equiv` in [`formal/lean/SlotBProofs.lean`](../formal/lean/SlotBProofs.lean), and `yield_b0_fixed_gate_1024_unconditional_behav_equiv` in [`formal/smt/yield_mismatch_b0_proofs.smt2`](../formal/smt/yield_mismatch_b0_proofs.smt2)), while `test_slot_b_yield_mismatch_spice_gate_decoder_1024_audit` in [`tests/test_cross_stack_equivalence.py`](../tests/test_cross_stack_equivalence.py) directly evaluates `.subckt yield_mismatch_char_block__ctrl_div` from `yield_mismatch_char_block.spice` across all `1,024` codes in CI (`409,834 / 409,834` whole-die Foundry LVS devices matched in `20261209-005151-85e1b93-b0-r5-signoff`) so the alias can never recur.

---

### Case Study 2: Layout-Extracted Reference SPICE Tautology (`Mode B`), `22` Floating-Gate CMOS Transmission Gates & Unbridged `CAL-SHORT` in Slot A (`cryo_char_block`)

#### The Two Silicon Defects
Whereas Case Study 1 (`Mode A`) arose from a shared Python generator emitting both `.gds` and `.spice`, **Slot A (`Release A.4`, `cryo_char_block` v2)** exhibited the complementary **Mode B LVS-tautology failure**: `cryo_char_block.spice` was auto-generated from the assembled `45`-tile layout itself (`* cryo_char_block reference netlist: generated by layout/netlist.py; instances 45, nets 1399, boundary pins 28, unconnected pins 288, pins joined inside a master 4`) with empty pin-only `.subckt ... .ends` headers for all `45` subcells (`cryo_char_ctrl`, `28` `sw_bank_*` tiles, `13` `dut_*` tiles, and `4` `mim_452..455` arrays).

Extracting the full `488`-subcircuit, `2,664`-transmission-gate, `8,850`-primitive-device hierarchical SPICE netlist directly from `cryo_char_block.gds` via Foundry `gf180mcu.lvs` (`5LM`, `11 kÅ`, `MIM Option B`, `rm1..rm4` / `tm11k` metal resistors) and simulating all `1,024` codes in [`scripts/audit_macro_spice_equivalence.py`](../scripts/audit_macro_spice_equivalence.py) proved `1,024 / 1,024` agreement on the `678`-gate `cryo_char_ctrl` controller (`382 / 386` active codes wired cleanly, `638 / 638` unpopulated codes + `MEAS_EN = 0` completely open) while isolating **two physical layout defects**:

1. **`sw_bank_26 <-> dut_moscap_bank` Unrouted Specimen Leads & `22` Floating-Gate CMOS Transmission Gates (`die (480.40, 4065.48) µm` & `(472.40, 3020.48) µm`):**
   - At top level of `cryo_char_block.gds`, **`8` digital CMOS switch-enable pins on `sw_bank_26`** (`men02, men11, men12, men13` and `men_b02, men_b11, men_b12, men_b13`, singleton nets `n247..n254`) were never routed from `cryo_char_ctrl`, and **`11` MOScap specimen terminals** (`F1_418, F2_418, F1_427..429, F2_427..429, F3_427..429`, singleton nets `n71..n81` and `n228..n240`) were never routed between `sw_bank_26` and `dut_moscap_bank` (`s418 @ (485.08, 3077.84) µm`, `s427 @ (734.16, 3114.30) µm`, `s428 @ (734.15, 3121.90) µm`, `s429 @ (734.15, 3159.08) µm`).
   - Dialing **`ADDR ∈ {418, 427, 428, 429}`** asserts `READY = 1` and closes `bank_enable[26]`, connecting `F1..S4` to `F1_B26..S4_B26` while reaching **`0` physical devices**.
   - More critically, out of all `2,664` `sw_tg` switches in `cryo_char_block`, **these `22` CMOS transmission gates (`44` `05v0` FETs: `X$11..X$14` and `X$37..X$54` inside `sw_bank_26`) have electrically floating NMOS and PMOS gates** while one side of each switch sits directly on the live `F1_B26..S3_B26` Kelvin bus — exposing all `8` surviving Bank-26 C-V/IsoFET measurements (`ADDR ∈ {416, 417, 421..426}`) to charge-dependent partial conduction into floating stubs `F1_418`, `F1_427..429`. (All other `27` switch banks — `374` active codes — remain isolated behind `bank_enable[26] = 0`.)
2. **`sw_bank_31` `ADDR = 511` (`CAL-SHORT`) Missing `F1/S1 <-> F2/S2` 4-Wire Kelvin Star Bridge (`die (1887.40, 3360.48) µm`):**
   - Inside `sw_bank_31` (`X$5..X$8`), `ADDR = 511` (`men15 = 1`) shorts `F1 == S1` (`F1_511|S1_511`, `joined_sw_bank_31_1`) and shorts `F2 == S2` (`F2_511|S2_511`, `joined_sw_bank_31_2`), **with zero electrical bridge between `(F1, S1)` and `(F2, S2)`** (in contrast to `Slot B` `yield_mismatch_char_block`, which bridges `n511_a` to `n511_b` via `Rcal_511_12`, `rm3 W=1u L=2u` = `0.064 Ω`). Forcing current `F1 -> F2` at `ADDR = 511` sees an open circuit (`R_{F1,F2} = \infty`) instead of a 4-wire Kelvin through-short.

#### Why Every Traditional Signoff Check Passed (`0` Errors)
1. **Whole-Die Foundry `gf180mcu.lvs` (`535,095 / 535,095` devices, `249 / 249` circuits) & `Netgen.LVS`:** **PASS (`0` mismatches).** Because `cryo_char_block.spice` was extracted from layout by `layout/netlist.py`, singleton nets `n71..n81`, `n228..n254`, and unbridged `joined_sw_bank_31_{1,2}` matched the layout tautologically.
2. **Whole-Die `--cob` Precheck (`DRC`, `MagicDRC`, `24`-Rule `Antenna`, `Density`, `PadMask`) & `9`-Corner `OpenSTA`:** **PASS (`0/0/0/0/0`, `+11.4 ns` setup / `+0.33 ns` hold slack).** Floating internal CMOS gate islands with small metal area do not violate antenna ratios or geometric DRC rules.
3. **Top-Level `cocotb` Simulation:** **PASS (`0` failures).** Digital simulation bound against `cryo_char_block_behav.v`, which models `READY` and `RO_OUT` behaviorally without modeling analog `F1..S4` switch matrices.

#### Permanent Closure Across Upstream, Certified Silicon (`A.4-r6c` -> `A.5`) & CI
Fixing top-level routing for `sw_bank_26` (`men02/11/12/13`, `men_b02/11/12/13`, and `F1..F3_{418,427..429}`) plus adding the `(F1_511, S1_511) <-> (F2_511, S2_511)` 4-wire Kelvin star bridge in upstream `gf180-cryo-char` (`PR #432`, commit `f3d0bee0`) and carrying that identical macro wiring forward through `Release A.4 r6c` (`1561ab983c51...`) and final **Slot A (`Release A.5`, `f1d4f6b426e7...`, adding Decision 0007's `13` `Dualgate`-removed thin-oxide native-VT NMOS cells in `array_nnative`)** achieved **`386 / 386` connected active codes, `0 / 2,664` floating-gate transmission gates, `cal_short_511_f1_f2_bridged = true`, `0` `--cob` precheck errors (`20261214-190806-d069837-a5-signoff`), and `534,904 / 534,904` matched devices across `250 / 250` circuits in whole-die Foundry `gf180mcu.lvs` (`20261214-224732-d069837-a5-signoff`, plus `475/475` unmodified / `488/488` patched full-macro `cryo_char_block` circuits in [`docs/verification/thin_oxide_native_lvs_summary.json`](verification/thin_oxide_native_lvs_summary.json))** — while enforcing [`scripts/audit_macro_spice_equivalence.py`](../scripts/audit_macro_spice_equivalence.py), [`tests/test_macro_spice_equivalence.py`](../tests/test_macro_spice_equivalence.py), and [`tests/test_thin_oxide_native_lvs.py`](../tests/test_thin_oxide_native_lvs.py) in CI permanently eliminates **Mode B** layout-extracted SPICE tautologies across all `2,664` transmission gates and `1,024` codes.

---

### Case Study 3: Die-to-Carrier-PCB Branch Drift Caught Before PCB Fabrication

Cross-checking Layers 4–6 (`chip_top.gds` layer `37/0` <-> `docs/board/pinmap.csv` <-> `board/fab/board.d356` <-> `firmware/src/generated/board_pins.h`) surfaced a critical release-sequencing dependency prior to ordering carrier PCBs:

- Both `Slot A` (`Release A.5` / `Release A.4`) and `Slot B` (`Release B.0`) `chip_top.gds` and `chip_top.pnl.v` share **100% identical** 74-pad physical coordinates and pad cell types, matching the `64`-routed-pin `pinmap.csv` (`sha256 9c3ecdc4...`), `70`-pin `J1` IPC-D-356A copper netlist (`board/fab/board.d356`), and `13`-signal `STM32G431RBT6` controller pin header (`board_pins.h`).
- Meanwhile, while `main` remained parked at the `Release A.0` frame baseline pending final whole-die `--cob` precheck signoff, `main`'s `board/fab/board.d356` and `board_pins.h` still reflected the `A.0` `50`-signal pad table — leaving `14` `A.1+` macro/SPI/analog pads (`CS_N_RF`, `BUSY_AF`, `ADC_VBIAS`, `ADC_IN`, `PUMP_PGOOD`, `LEG_VDD`, `VDDL`, `VSS_ANALOG`, `PLG_I..III`, `BLG_I_MON..III`) unrouted (`SPARE_*`) on `J1` and omitting `CS_N_RF` (Teensy pin `24` -> `J1-4`) and `BUSY_AF` (Teensy pin `25` -> `J1-5`) from firmware.
- Codifying `test_pinmap_matches_chip_top_rtl_board_d356_copper_and_teensy_firmware` in [`tests/test_cross_stack_equivalence.py`](../tests/test_cross_stack_equivalence.py) and syncing `main` directly to certified `Slot A` (`Release A.5` `f1d4f6b426e7...`, succeeding `A.4-r6c` `1561ab983c51...`) alongside the `64`-signal `board/fab/` archives guarantees `100%` die-to-PCB-to-firmware parity at tapeout.

---

### Case Study 4: Pre-PnR SPI Framing, CDC & NIST SP 800-90B Cutoff Bugs Closed by Z3 & Lean 4

Three earlier digital-spine defects were caught and closed before macro freeze (and remain continuously regression-tested in [`formal/verify_spine.py`](../formal/verify_spine.py)):

1. **`rf_sel_reg` Write-Frame MISO Leak & Stale-Bit Glitch (`CS_N_RF`):** Z3 found (`sat`) that `RW=1` write frames loaded live register data onto `shreg_out` instead of `8'h00` and that a leftover `miso_q = 1` from a prior read emitted a 1-`CLK` glitch on `SPI_MISO` when `CS_N_RF` fell (`verify_a1_findings_and_patches`). Gating `shreg_out` on `!shreg_in[6]` and clearing `miso_q <= 1'b0` when idle closed both proofs to `unsat`.
2. **`current_adc_ctrl` Unsynchronized Comparator Fanout (`DR-0005`):** Z3 demonstrated a 0-cycle path from raw asynchronous `comp_out` into `{state, done, ovf, rst_sw, r2_active_q}`, risking partial-state corruption under metastability; adding the 2-FF `comp_meta_q -> comp_sync_q` synchronizer closed the 0-cycle fanout miter to `unsat`.
3. **NIST SP 800-90B Adaptive Proportion Test Cutoff (`C_APT = 411` vs. `325`):** Exact binomial tail formalization over $\mathbb{Z}[\sqrt{2}]$ in [`formal/lean/TrngNistProofs.lean`](../formal/lean/TrngNistProofs.lean) (`apt_w512_conditional_bin511_minimal_411` and `apt_w512_draft_325_catastrophic_false_positive`) proved that using `C = 325` (the $H = 1.0$ i.i.d. cutoff) on an $H_0 = 0.5\text{ bit/sample}$ worst-case source causes a **`> 70%` false-positive failure rate per 512-bit window**, whereas `C_APT = 411` (`C_RCT = 41`) is the exact minimal cutoff achieving NIST's $\alpha \le 2^{-20}$ bound.

---

## 4. Reproducibility Commands

All proofs and cross-stack checks run locally with standard open-source tools (`lean` `4.36.0`, `yosys`, `z3`, `python3`) and zero network access or external Lean package downloads:

```bash
# 1. Machine-check the standalone Lean 4 Lake package (TrngNistProofs, SlotBProofs, MetrologyProofs — 0 sorry, 0 custom axioms)
cd formal/lean && lake build

# 2. Run the full dual-layer formal spine suite (121 Yosys+Z3 proofs + 144 Lean 4 theorems + 3 A.1 patch checks + 24/24 mutant kills in ~6.5 s)
python3 formal/verify_spine.py

# 3. Run the 7-layer cross-stack & post-PnR equivalence audit (GDS 37/0, chip_top.pnl.v, SPICE ctrl_div, pinmap.csv, board.d356, board_pins.h, wsboard)
python3 -m unittest tests/test_formal_spine.py tests/test_cross_stack_equivalence.py -v

# 4. Run the post-LVS Macro SPICE Equivalence (Track 1) & Whole-Die Physical ERC (Track 3) CI gate
python3 -m unittest tests/test_macro_spice_equivalence.py tests/test_die_erc_kelvin_em.py -v

# 5. Verify non-vacuity manually by injecting any of the 24 hardware fault classes (must print `[FAULT CAUGHT]` and exit non-zero)
python3 formal/verify_spine.py --inject-fault b0_yield_no_bbm_blank
python3 formal/verify_spine.py --inject-fault chip_top_miso_stuck_oe
python3 formal/verify_spine.py --inject-fault trng_apt_wrong_cutoff_325
```
