# Formal Verification of the Shared Digital Spine

Dual-layer machine-checked formal verification for the Release A.0, Release A.1,
full 6-block Release A.2, and Release A.4 NIST SP 800-90B TRNG digital spine:

- Shared digital spine & SPI bridges: [src/sel_reg.sv](../src/sel_reg.sv),
  [src/spi_reg_bridge.sv](../src/spi_reg_bridge.sv),
  [src/cbcm_drive.sv](../src/cbcm_drive.sv),
  [src/freq_counter.sv](../src/freq_counter.sv),
  [src/efuse_spi_bridge.sv](../src/efuse_spi_bridge.sv),
  [src/rf_sel_reg.sv](../src/rf_sel_reg.sv),
  [src/chip_core.sv](../src/chip_core.sv).
- Release A.0 / A.1 baseline & defect-audit snapshots:
  [formal/rtl_a0/chip_core_a0.sv](rtl_a0/chip_core_a0.sv),
  [formal/rtl_a1/current_adc_ctrl.sv](rtl_a1/current_adc_ctrl.sv),
  [formal/rtl_a1/current_adc_aux_regs.sv](rtl_a1/current_adc_aux_regs.sv),
  [formal/rtl_a1/rf_sel_reg.sv](rtl_a1/rf_sel_reg.sv),
  [formal/rtl_a1/a1_macro_models.sv](rtl_a1/a1_macro_models.sv).
- Release A.2 finalized 6-block targets:
  [formal/rtl_a2/current_adc_ctrl.sv](rtl_a2/current_adc_ctrl.sv) (`DR-0005`),
  [formal/rtl_a2/current_adc_aux_regs.sv](rtl_a2/current_adc_aux_regs.sv),
  [formal/rtl_a2/cryo_char_ctrl.sv](rtl_a2/cryo_char_ctrl.sv) (`1,024`-addr + `306` `CUT_PATHS` + `RO_READ`),
  [formal/rtl_a2/rf_dut_osc_decoder_v2.sv](rtl_a2/rf_dut_osc_decoder_v2.sv) (`256`-code `dut_sel` & `32`-oscillator gating),
  [formal/rtl_a2/a2_macro_models.sv](rtl_a2/a2_macro_models.sv),
  [formal/rtl_a2/chip_core_a2.sv](rtl_a2/chip_core_a2.sv).
- Release A.4 NIST SP 800-90B TRNG controller & atomic pop-on-read SPI bridge (`CS_N_AUX 0x70..0x7F`):
  [formal/rtl_a4/trng_nist_ref.sv](rtl_a4/trng_nist_ref.sv),
  [formal/lean/TrngNistProofs.lean](lean/TrngNistProofs.lean).

## Running

```sh
make formal-check
# or directly:
python3 formal/verify_spine.py
# standalone Lean 4 Lake build of the NIST SP 800-90B TRNG proofs:
cd formal/lean && lake build
```

Deliberate fault-injection negative controls (verifies the runner exits non-zero
when any of the 19 RTL bug classes is injected into an isolated temporary copy):

```sh
python3 formal/verify_spine.py --inject-fault cbcm_overlap
python3 formal/verify_spine.py --inject-fault cbcm_no_deadtime
python3 formal/verify_spine.py --inject-fault johnson_gray_break
python3 formal/verify_spine.py --inject-fault johnson_sync_reset_trap
python3 formal/verify_spine.py --inject-fault sel0_shadow_leak
python3 formal/verify_spine.py --inject-fault miso_oe_contention
python3 formal/verify_spine.py --inject-fault adc_overflow_off_by_one
python3 formal/verify_spine.py --inject-fault rf_abort_leak
python3 formal/verify_spine.py --inject-fault efuse_unarmed_blow
python3 formal/verify_spine.py --inject-fault adc_dr0005_mid_restart_broken
python3 formal/verify_spine.py --inject-fault adc_dr0005_headstart_leak
python3 formal/verify_spine.py --inject-fault cryo_cut_path_bypass
python3 formal/verify_spine.py --inject-fault rf_v2_cal_dut_short
python3 formal/verify_spine.py --inject-fault a2_aux_region_crosstalk
python3 formal/verify_spine.py --inject-fault trng_rct_off_by_one
python3 formal/verify_spine.py --inject-fault trng_apt_wrong_cutoff_325
python3 formal/verify_spine.py --inject-fault trng_missing_pop_on_0x77
python3 formal/verify_spine.py --inject-fault trng_missing_flush_on_apt_fail
python3 formal/verify_spine.py --inject-fault trng_startup_gate_short
```

## Architecture

1. **Layer A — Direct RTL Verification via Yosys + Z3 (`formal/smt/*.smt2`, 100 unbounded proofs across 17 suites)**:
   - [cbcm_drive_proofs.smt2](smt/cbcm_drive_proofs.smt2): Unbounded `k`-induction for `!(phi1 && phi2)`, `>= 1` `CLK` opposite-phase dead time, `>= 2` `CLK` same-phase re-entry dead time, divider clamping, and Lean 4 symbolic equivalence.
   - [sel_reg_proofs.smt2](smt/sel_reg_proofs.smt2): Reset all-zero outputs, `bit_cnt <= 16` saturation, `CS_N == 1 -> miso_oe == 0`, tear-free `SEL1` (`0x81`) atomic commit, `shadow_sel0` non-interference miter, and Lean 4 equivalence.
   - [spi_reg_bridge_proofs.smt2](smt/spi_reg_bridge_proofs.smt2): `bit_cnt <= 16` saturation, single-`CLK` `reg_we` pulse, `CS_N == 1 -> miso_oe == 0`, and 8th-edge read capture.
   - [freq_counter_proofs.smt2](smt/freq_counter_proofs.smt2): Multi-clock (`clk2fflogic`) stopped-oscillator (`0 Hz`) async clear, 16-state Johnson ring closure & 1-bit Gray Hamming transitions, `johnson8_to_bin` bijectivity, `BUSY` lockout, and idle stability.
   - [efuse_spi_bridge_proofs.smt2](smt/efuse_spi_bridge_proofs.smt2): Multi-factor `0xA2` + `CTRL.ARM` eFuse blow interlock, single-cycle `prog_en`/`rd_en` mutual exclusion, and glitch-free `CS_N_EF` MISO release.
   - [current_adc_ctrl_dr0005_proofs.smt2](smt/current_adc_ctrl_dr0005_proofs.smt2) & [current_adc_aux_regs_a2_proofs.smt2](smt/current_adc_aux_regs_a2_proofs.smt2): Dual-edge (`posedge clk` + `negedge clk` + async `!rst_n`) `k`-induction for `DR-0005` mid-conversion `start_rise` clean restart from `ST_RESET`/`ST_INTEGRATE`, `busy == (state != ST_IDLE)`, `R2_HEADSTART = 3` latency compensation, negedge-registered `r2_gate_neg_q` glitch-free `f_out`, 2-FF `comp_sync_q` CDC isolation, `busy` write lockout, and Lean 4 equivalence.
   - [cryo_char_ctrl_proofs.smt2](smt/cryo_char_ctrl_proofs.smt2): Stopped-clock async clear, `1,024`-address one-hot `(bank_enable, member_enable)` mutual exclusion, mandatory 1-`CLK` break-before-make blank cycle on `addr` change, `306`-code `CUT_PATHS` + unpopulated code blocking (`ready == 0`, all switches `0`), Decision 0005 complementary `ro_read` / `ro_read_b`, and Lean 4 equivalence.
   - [rf_dut_osc_decoder_v2_proofs.smt2](smt/rf_dut_osc_decoder_v2_proofs.smt2) & [rf_sel_reg_proofs.smt2](smt/rf_sel_reg_proofs.smt2): Expanded `256`-code (`dut_sel[7:0]`) one-hot DUT switch & calibration mutual exclusion, `32`-channel RF oscillator one-hot enable gating, 32:1 post-divider mux channel isolation, and `CS_N_RF` SPI framing safety.
   - [chip_core_a2_proofs.smt2](smt/chip_core_a2_proofs.smt2), [chip_core_a1_proofs.smt2](smt/chip_core_a1_proofs.smt2), & [chip_core_proofs.smt2](smt/chip_core_proofs.smt2): Full 6-block pad `IDDQ` safety, 5-way `SPI_MISO` (`CS_N_SEL`, `CS_N_AUX`, `CS_N_EF`, `CS_N_AF`, `CS_N_RF`) non-interference and high-Z tri-state, complete 5-region `CS_N_AUX` decode/write orthogonality (`0x00..0x0F` active-channel `freq_counter`, `0x10..0x1F` `cbcm_drive`, `0x20..0x2F` observation & `0xA0` `DIE_ID`, `0x30..0x34` `current_adc_aux_regs`, `0x40..0x41` `charge_pump`), `RO_OUT` monitor muxing, `READY` vs `BUSY_AF` pad isolation, and full-die reset safety.
   - [trng_nist_ctrl_proofs.smt2](smt/trng_nist_ctrl_proofs.smt2) & [trng_spi_pop_top_proofs.smt2](smt/trng_spi_pop_top_proofs.smt2): Unbounded `k`-induction for NIST SP 800-90B `C_RCT = 41` & `C_APT = 411` (`W = 512, H_0 = 0.5, alpha <= 2^-20`) continuous health tests, `1,024`-sample startup gate, taint-free immediate flush (`ht_fail_rct || ht_fail_apt || clear_err || mode_toggle`), `RAW_DATA` (`0x72`) diagnostic liveness, 1-cycle 8th-edge `spi_reg_bridge` `reg_re` pre-pop MSB capture on `0x77`, tear-free partial reads `0x74..0x76`, and strictly monotonic disjoint-index 32-bit FIFO zero-replay.
2. **Layer B — Unbounded Lean 4 Proofs (108 theorems total, `0 sorry`, `0` custom axioms)**:
   - [SpineProofs.lean](SpineProofs.lean) (`80` theorems across 10 namespaces: `JohnsonCDC`, `CbcmDrive`, `SelRegAndBus`, `CurrentAdc`, `RfSelReg`, `EfuseAndA1Spine`, `CurrentAdcDR0005`, `CryoCharCtrl`, `RfCharV2Decoder`, and `A2SixBlockSpine`).
   - [lean/TrngNistProofs.lean](lean/TrngNistProofs.lean) (`28` theorems via `lake build` across `Nist90BConditioning`, `Nist90BHealthTests`, and `TrngFifoPopAndFlush`): NIST SP 800-90B §3.1.5.1.2 vetted SHA-256 (`512 -> 128` bits, `nw = 256`) full-entropy threshold `H_0 >= 3/8` vs §3.1.5.2 non-vetted cap, 32-bit marginal min-entropy/TV optimality and pigeonhole ceiling, exact `Z[sqrt(2)]` binomial tail proofs of `C_RCT = 41` and `C_APT = 410` (Footnote 10 / unconditional) & `C_APT = 411` (worst-case conditional `1 + Bin(511, 2^-0.5)`, plus `> 70%` false-positive proof for `325`), and unbounded state-machine proofs of `1,024`-sample startup gating, taint-free flush, and disjoint-index `0x77` pop-on-read zero-replay.
