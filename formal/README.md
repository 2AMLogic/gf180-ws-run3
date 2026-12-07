# Formal Verification of the Shared Digital Spine

Dual-layer machine-checked formal verification for the Release A.0 digital spine
([src/sel_reg.sv](../src/sel_reg.sv), [src/spi_reg_bridge.sv](../src/spi_reg_bridge.sv),
[src/cbcm_drive.sv](../src/cbcm_drive.sv), [src/freq_counter.sv](../src/freq_counter.sv),
[src/chip_core.sv](../src/chip_core.sv)) and Release A.1 peripheral digital blocks
([formal/rtl_a1/current_adc_ctrl.sv](rtl_a1/current_adc_ctrl.sv),
[formal/rtl_a1/current_adc_aux_regs.sv](rtl_a1/current_adc_aux_regs.sv),
[formal/rtl_a1/rf_sel_reg.sv](rtl_a1/rf_sel_reg.sv),
[formal/rtl_a1/efuse_spi_bridge.sv](rtl_a1/efuse_spi_bridge.sv),
[formal/rtl_a1/chip_core_a1.sv](rtl_a1/chip_core_a1.sv)).

## Running

```sh
make formal-check
# or directly:
python3 formal/verify_spine.py
```

Deliberate fault-injection negative controls (verifies the runner exits non-zero
when an RTL bug is injected into a temporary copy):

```sh
python3 formal/verify_spine.py --inject-fault cbcm_overlap
python3 formal/verify_spine.py --inject-fault cbcm_no_deadtime
python3 formal/verify_spine.py --inject-fault johnson_gray_break
python3 formal/verify_spine.py --inject-fault johnson_sync_reset_trap
python3 formal/verify_spine.py --inject-fault sel0_shadow_leak
python3 formal/verify_spine.py --inject-fault miso_oe_contention
python3 formal/verify_spine.py --inject-fault adc_overflow_off_by_one
python3 formal/verify_spine.py --inject-fault rf_abort_leak
```

## Architecture

1. **Layer A — Direct RTL Verification via Yosys + Z3 (`formal/smt/*.smt2`, 48 unbounded proofs)**:
   - [cbcm_drive_proofs.smt2](smt/cbcm_drive_proofs.smt2): Unbounded `k`-induction for `!(phi1 && phi2)`, `>= 1` `CLK` opposite-phase dead time, `>= 2` `CLK` same-phase re-entry dead time across mid-phase disable/re-enable, 16-bit divider clamping non-overflow, and exhaustive symbolic transition equivalence with the Lean 4 specification.
   - [sel_reg_proofs.smt2](smt/sel_reg_proofs.smt2): Reset all-zero output state, `bit_cnt <= 16` saturation across overlong `>16`-clock frames, `CS_N == 1 -> miso_oe == 0`, tear-free atomic commit exclusively on the 16th rising edge of `SEL1` (`0x81`), two-copy relational `shadow_sel0` non-interference miter, and symbolic equivalence with Lean 4.
   - [spi_reg_bridge_proofs.smt2](smt/spi_reg_bridge_proofs.smt2): `bit_cnt <= 16` saturation, single-`CLK` `reg_we` pulse exclusively on the 16th rising edge of write frames, `CS_N == 1 -> miso_oe == 0`, write-frame `miso_o == 0`, and 8th-edge read capture.
   - [freq_counter_proofs.smt2](smt/freq_counter_proofs.smt2): Multi-clock (`clk2fflogic`) verification of stopped-oscillator (`0 Hz`) asynchronous clear via `osc_rst_n_q`, 16-state Johnson ring closure and 1-bit Gray Hamming transitions, `johnson8_to_bin` bijectivity, `BUSY` register lockout, and idle count stability.
   - [chip_core_proofs.smt2](smt/chip_core_proofs.smt2): Full-spine pad pull/driver `IDDQ` safety, shared `SPI_MISO` (`bidir[4]`) mutual exclusion and high-Z release when `CS_N_SEL == 1 && CS_N_AUX == 1`, top-level CBCM non-overlap, and `0x20..0x23` observation / `0xA0` signature decode.
   - [current_adc_ctrl_proofs.smt2](smt/current_adc_ctrl_proofs.smt2) & [current_adc_aux_regs_proofs.smt2](smt/current_adc_aux_regs_proofs.smt2): Unbounded `k`-induction coupling emitted `f_out` pulses to the 15-bit counter (`total_pulses == count` for `1..32,767`, `total_pulses == 32,768` with `count == 32,767` and `ovf == 1` on overflow, `f_out == 0` outside integration), `rst_sw` and comparator SR-latch clear sequencing, 20-bit strict ranking-function non-deadlock across `R1`/`R2`/`R3` (`00..11`), `0xC1` peripheral ID, and symbolic equivalence with Lean 4.
   - [rf_sel_reg_proofs.smt2](smt/rf_sel_reg_proofs.smt2): Immediate `0`-cycle combinational `spi_cs_n == 1 -> miso_oe == 0` bus release, `<16`-edge abort protection, `bit_cnt <= 16` overlong-frame saturation, `0x52` (`'R'`) ID readback, and symbolic equivalence with Lean 4.
2. **Layer B — Unbounded Lean 4 Proofs ([SpineProofs.lean](SpineProofs.lean), 57 theorems)**:
   - Standalone Lean 4 (`lean formal/SpineProofs.lean`, zero external package downloads, zero `sorry`), proving 57 theorems across `JohnsonCDC`, `CbcmDrive`, `SelRegAndBus`, `CurrentAdc`, and `RfSelReg` (including gated binary-to-one-hot DUT switch decoding).
