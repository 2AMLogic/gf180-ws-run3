# Formal Verification of the Shared Digital Spine

Dual-layer machine-checked formal verification for the Release A.0 digital spine
([src/sel_reg.sv](../src/sel_reg.sv), [src/spi_reg_bridge.sv](../src/spi_reg_bridge.sv),
[src/cbcm_drive.sv](../src/cbcm_drive.sv), [src/freq_counter.sv](../src/freq_counter.sv),
and [src/chip_core.sv](../src/chip_core.sv)).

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
```

## Architecture

1. **Layer A — Direct RTL Verification via Yosys + Z3 (`formal/smt/*.smt2`)**:
   - [cbcm_drive_proofs.smt2](smt/cbcm_drive_proofs.smt2): Unbounded `k`-induction for `!(phi1 && phi2)`, `>= 1` `CLK` opposite-phase dead time, `>= 2` `CLK` same-phase re-entry dead time across mid-phase disable/re-enable, 16-bit divider clamping non-overflow, and exhaustive `2^95`-case symbolic transition equivalence with the Lean 4 specification.
   - [sel_reg_proofs.smt2](smt/sel_reg_proofs.smt2): Reset all-zero output state, `bit_cnt <= 16` saturation across overlong `>16`-clock frames, `CS_N == 1 -> miso_oe == 0`, tear-free atomic commit exclusively on the 16th rising edge of `SEL1` (`0x81`), two-copy relational `shadow_sel0` non-interference miter, and exhaustive symbolic equivalence with the Lean 4 specification.
   - [spi_reg_bridge_proofs.smt2](smt/spi_reg_bridge_proofs.smt2): `bit_cnt <= 16` saturation, single-`CLK` `reg_we` pulse exclusively on the 16th rising edge of write frames, `CS_N == 1 -> miso_oe == 0`, write-frame `miso_o == 0`, and 8th-edge read capture.
   - [freq_counter_proofs.smt2](smt/freq_counter_proofs.smt2): Multi-clock (`clk2fflogic`) verification of stopped-oscillator (`0 Hz`) asynchronous clear via `osc_rst_n_q`, 16-state Johnson ring closure and 1-bit Gray Hamming transitions, `johnson8_to_bin` bijectivity, `BUSY` register lockout, and idle count stability.
   - [chip_core_proofs.smt2](smt/chip_core_proofs.smt2): Full-spine pad pull/driver `IDDQ` safety, shared `SPI_MISO` (`bidir[4]`) mutual exclusion and high-Z release when `CS_N_SEL == 1 && CS_N_AUX == 1`, top-level CBCM non-overlap, and `0x20..0x23` observation / `0xA0` signature decode.
2. **Layer B — Unbounded Lean 4 Proofs ([SpineProofs.lean](SpineProofs.lean))**:
   - Standalone Lean 4 (`lean formal/SpineProofs.lean`, zero external package downloads, zero `sorry`), proving 42 theorems covering Johnson-Gray CDC metastability & unbounded modulo-16 delta unwrapping (`∑ Δ = N`), arbitrary-trace 16-bit CBCM non-overlap & dead-time invariants, arbitrary-trace `sel_reg` shadow non-interference, and `N`-peripheral active-low chip-select `SPI_MISO` tri-state arbitration.
