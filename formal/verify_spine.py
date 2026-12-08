#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Dual-layer formal verification runner for Slot A (A.0..A.4), Slot B (B.0) & Metrology.

Layer A — Direct SystemVerilog RTL verification via Yosys + Z3 (`formal/smt/`):
  Synthesizes Release A.0, A.1, A.2, A.4 TRNG, Slot B (`Release B.0`), and top-level
  `chip_top` RTL (`src/*.sv`, `formal/rtl_a0/*.sv`, `formal/rtl_a1/*.sv`,
  `formal/rtl_a2/*.sv`, `formal/rtl_a4/*.sv`, `formal/rtl_b0/*.sv`) into SMT-LIB2
  transition systems and proves 121 unbounded k-induction, dual-edge glitch-free gating,
  1,024-address / 306-cut-path / Slot B 134-Kelvin + 8-RO break-before-make mutual
  exclusion, 256-bit `{row[4:0], col[2:0]}` eFuse bijectivity & 0-cycle soft-reset abort,
  PDN `2^div` square-wave & 16-bit LFSR non-lockup, 256-code RF DUT/oscillator one-hot
  gating, top-level `chip_top` `SPI_MISO` (`bidir[4]`) tri-state & contention freedom,
  NIST SP 800-90B health-test/startup-gate/taint-free flush, atomic 32-bit pop-on-read
  (`0x74..0x77`), and RTL-to-Lean symbolic equivalence properties.

Layer B — Machine-checked unbounded Lean 4 proofs (`formal/SpineProofs.lean` + `formal/lean/`):
  Verifies 144 machine-checked theorems in Lean 4 (`80` in `formal/SpineProofs.lean`,
  `28` in `formal/lean/TrngNistProofs.lean`, `19` in `formal/lean/SlotBProofs.lean`, and
  `17` in `formal/lean/MetrologyProofs.lean`) with zero `sorry` or custom axioms.

A.1 Defect Audit & Patch Closure + Negative Controls:
  1. Confirms Z3 `sat` counterexamples on unpatched A.1 RTL hazards, then verifies
     minimal RTL patches close all counterexamples to `unsat`.
  2. Injects 24 classes of deliberate hardware bugs into temporary RTL copies and
     verifies Z3 catches each (`sat`) and `--inject-fault` exits non-zero.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
FORMAL_DIR = REPO_ROOT / "formal"
RTL_A1_DIR = FORMAL_DIR / "rtl_a1"
RTL_A2_DIR = FORMAL_DIR / "rtl_a2"
RTL_A4_DIR = FORMAL_DIR / "rtl_a4"
RTL_B0_DIR = FORMAL_DIR / "rtl_b0"
SMT_DIR = FORMAL_DIR / "smt"
LEAN_FILE = FORMAL_DIR / "SpineProofs.lean"
TRNG_LEAN_DIR = FORMAL_DIR / "lean"
TRNG_LEAN_FILE = TRNG_LEAN_DIR / "TrngNistProofs.lean"
SLOT_B_LEAN_FILE = TRNG_LEAN_DIR / "SlotBProofs.lean"
METROLOGY_LEAN_FILE = TRNG_LEAN_DIR / "MetrologyProofs.lean"

EXPECTED_LEAN_THEOREMS: tuple[str, ...] = (
    # Section 1: Johnson-Gray CDC ring & modulo-16 delta unwrapper
    "johnson_reset_valid",
    "johnson_ring_closed",
    "johnson_iter_valid",
    "johnson_step_period_16",
    "johnson_iter_periodic_16",
    "johnson_step_hamming_one",
    "illegal_non_johnson_multi_bit_hazard",
    "johnson_metastability_safe",
    "johnson_reset_release_recovery_safe",
    "johnson_encode_valid",
    "johnson_decode_encode_id",
    "johnson_encode_decode_id",
    "johnson_decode_injective",
    "johnson_decode_step",
    "johnson_decode_iter",
    "bitvec4_sub_add_cancel",
    "unwrap_single_window_exact",
    "unwrapper_schedule_exact",
    # Section 2: CBCM non-overlap & dead-time state machine
    "cbcmRun_reachable",
    "cbcm_clamp_bounds",
    "cbcm_reset_inv",
    "cbcm_step_preserves_inv",
    "cbcm_reachable_inv",
    "cbcm_reachable_non_overlap",
    "cbcm_trace_non_overlap",
    "cbcm_opposite_phase_deadtime",
    "cbcm_same_phase_reentry_deadtime",
    "cbcm_disable_immediately_clears_phases",
    # Section 3: Atomic shadow-commit select register & shared MISO bus
    "selReg_reset_clears_outputs_and_tristates",
    "selReg_reachable_bit_cnt_le_16",
    "selReg_cs_high_releases_miso",
    "selReg_step_tear_free_isolation",
    "selReg_step_atomic_sel1_commit",
    "selReg_aborted_or_overlong_preserves_shadow_and_outputs",
    "selReg_unbounded_trace_tear_free",
    "selReg_shadow_noninterference_readback",
    "miso_bus_all_high_pure_tristate",
    "miso_bus_disjoint_cs_no_contention",
    "chipCore_miso_arbitration_safe",
    # Section 4: Current-ADC digital controller (pulse-to-count, saturation, liveness)
    "adc_reset_inv",
    "adc_step_preserves_inv",
    "adc_reachable_inv",
    "adc_pulse_to_count_exact",
    "adc_overflow_saturates_32767_and_stops_at_32768",
    "adc_fout_silent_outside_integrate",
    "adc_r3_encodings_identical",
    "adc_ranking_strictly_decreases_no_deadlock",
    # Section 5: RF characterization SPI selector & safe one-hot structure decoder
    "rfSel_reset_clears_all",
    "rfSel_reachable_bit_cnt_le_16",
    "rfSel_cs_high_immediate_tristate",
    "rfSel_step_preserves_regs_unless_valid_commit",
    "rfSel_unbounded_aborted_trace_preserves_regs",
    "rfSel_safe_onehot_structure_decoder",
    # Section 6: eFuse SPI bridge unlock interlock & A.1 5-way MISO arbitration
    "efuse_prog_unlock_interlock_and_mutex",
    "chipCoreA1_5way_miso_arbitration_safe",
    # Section 7: Release A.2 Current-ADC DR-0005 (mid-conversion restart, R2_HEADSTART=3, negedge gate)
    "adcDr0005_reset_inv",
    "adcDr0005_step_preserves_inv",
    "adcDr0005_reachable_inv",
    "adcDr0005_busy_exact_and_reset_closes_rst_sw",
    "adcDr0005_mid_conversion_start_rise_clean_restart",
    "adcDr0005_r2_headstart_3_latency_compensation",
    "adcDr0005_pulse_to_count_and_32768_saturation_after_restarts",
    "adcDr0005_ranking_strictly_decreases_no_deadlock",
    # Section 8: Release A.2 cryo_char_ctrl (1,024-addr mutual exclusion, 306 CUT_PATHS, RO_READ)
    "cryo_reset_inv",
    "cryo_step_preserves_inv",
    "cryo_reachable_inv",
    "cryo_1024_addr_onehot_mutual_exclusion",
    "cryo_306_cut_and_unpopulated_codes_zero_ready_and_switches",
    "cryo_addr_change_forces_break_before_make_blank_cycle",
    "cryo_decision_0005_ro_read_and_ring_enable_gating",
    # Section 9: Release A.2 rf_char_block v2 256-code DUT & 32-oscillator one-hot gating
    "rfV2_256code_dut_pairwise_mutex_and_cal_isolation",
    "rfV2_256code_osc32_onehot_and_enable_gating",
    "rfV2_osc_mux32_channel_non_interference",
    # Section 10: Full 6-block Release A.2 spine composition (5-CS MISO, 5-region AUX, RO_OUT/READY)
    "a2ChipCore_5way_miso_noninterference_and_tristate",
    "a2Aux_5region_decode_and_write_orthogonality",
    "a2ChipCore_ro_out_mux_and_ready_busy_af_isolation",
)

EXPECTED_TRNG_LEAN_THEOREMS: tuple[str, ...] = (
    # Section 1: NIST SP 800-90B §3.1.5.1.2 Vetted SHA-256 Conditioning & 32-Bit Marginal Optimality
    "sha256_512_to_128_full_entropy_iff_h0_ge_three_eighths",
    "sha256_design_point_h0_half_margin_and_lhl_bound",
    "non_vetted_conditioner_cannot_attain_nist_full_entropy",
    "natListSum_le_mul_len",
    "natListSum_lt_mul_len_of_nonempty",
    "natListSum_map_mul",
    "subblock_marginal_min_entropy_optimal",
    "subblock_marginal_tv_distance_contraction",
    "thirty_two_bit_min_entropy_theoretical_ceiling",
    # Section 2: NIST SP 800-90B §4.4.1 C_RCT = 41 & §4.4.2 C_APT = 410 / 411 over Z[sqrt(2)]
    "rct_cutoff_41_sound_and_minimal",
    "zsqrt2_mul_comm_and_sq_sqrt2",
    "zsqrt2_nonneg_and_pos_characterization",
    "zsqrt2_nonneg_pos_sound_in_squared_integers",
    "apt_w512_table2_and_unconditional_minimal_410",
    "apt_w512_conditional_bin511_minimal_411",
    "apt_w512_draft_325_catastrophic_false_positive",
    "apt_w512_h1_0_origin_of_325",
    # Section 3: Disjoint-Index 32-Bit Pop-on-Read FIFO, 1,024-Sample Startup Gate & Taint-Free Flush
    "trng_reset_inv",
    "trngPopFifo_preserves",
    "trngShaRefill_preserves",
    "trng_step_preserves_inv",
    "trng_reachable_inv",
    "trng_startup_1024_gate_and_taint_free_flush",
    "strictlyDec_all_lt_head",
    "strictlyDec_nodup",
    "trng_pop_on_0x77_strictly_monotonic_no_replay",
    "trng_partial_byte_reads_tear_free_and_raw_data_live",
    "trng_empty_pop_on_0x77_sets_underflow_sticky",
)

EXPECTED_SLOT_B_LEAN_THEOREMS: tuple[str, ...] = (
    # Section 1: Slot B `yield_mismatch_char_block` 1,024-addr 1-CLK break-before-make & cal alias
    "isKelvGroup_mod16_inj",
    "yield_kelv_1024_addr_pairwise_mutex",
    "yield_ro8_1024_addr_onehot_and_gate",
    "yield_1clk_break_before_make_on_addr_change",
    "yield_async_meas_en_and_rst_n_immediate_clear",
    "yield_gate_vs_behav_cal_alias_characterization",
    "yield_fixed_gate_1024_valid_equiv",
    "yield_fixed_gate_1024_dutsel_equiv",
    # Section 2: Slot B `AW=8` 256-bit `{row[4:0], col[2:0]}` bijection, one-hot & soft-reset abort
    "efuse256_row5_col3_bijection",
    "pow2_inj",
    "pow2_lt_of_lt",
    "shift1_32_inj",
    "shift1_8_inj",
    "efuse256_row32_col8_strict_onehot_and_injective",
    "efuse256_unlock_arm_oneshot_and_soft_rst_abort",
    # Section 3: Slot B `PDN_STEP_CTRL` (`0x50..0x52`), `CP_LOAD_CTRL` (`0x42`) & 16-bit LFSR
    "pdn_and_cp_load_reset_safe_zero",
    "pdn_square_wave_exact_2pow_div_half_period_and_no_wrap_lockup",
    "lfsr16_step_prev_bijection",
    "lfsr16_non_lockup_all_reachable_states",
)

EXPECTED_METROLOGY_LEAN_THEOREMS: tuple[str, ...] = (
    # Exact rational field infrastructure
    "eqv_refl",
    "eqv_symm",
    "eqv_trans",
    "pos_nonzero",
    "mul_ne_zero",
    "lt_sub_pos",
    "sq_pos_of_nonzero",
    # Section 1: 2-equation switched-capacitor LC tank estimator (Q1 Blind-Spot #1)
    "sq_strict_mono_of_pos",
    "lc_switched_cap_exact_closed_form_recovery",
    "lc_switched_cap_existence_and_pdk_independent_uniqueness",
    # Section 2: Areal-vs-perimeter MIM decomposition (`PeriMIMC1/2`) & Open cancellation
    "sub_open_cancels_baseline",
    "cramer_2x2_recover",
    "mim_areal_perimeter_exact_recovery_and_open_cancellation",
    "mim_areal_perimeter_uniqueness_and_geometry_nonsingular",
    # Section 3: 4-wire Kelvin current-reversal (`+-I`), Short de-embedding & CBCM cancellation
    "kelvin_current_reversal_cancels_thermoelectric_offset",
    "kelvin_dual_reversal_and_short_standard_deembedding",
    "cbcm_differential_cancels_parasitic_and_leakage",
)


@dataclass(frozen=True)
class SmtSuite:
    name: str
    top: str
    base_dir: Path
    sources: tuple[str, ...]
    lowering: str
    proof_file: str
    expected_checks: tuple[str, ...]
    verilog_defines: tuple[str, ...] = ()
    include_dirs: tuple[Path, ...] = ()
    flatten_top: bool = False


SMT_SUITES: tuple[SmtSuite, ...] = (
    SmtSuite(
        name="cbcm_drive",
        top="cbcm_drive",
        base_dir=SRC_DIR,
        sources=("cbcm_drive.sv",),
        lowering="dffunmap",
        proof_file="cbcm_drive_proofs.smt2",
        expected_checks=(
            "cbcm_reset_establishes_invariant",
            "cbcm_invariant_inductive",
            "cbcm_unconditional_non_overlap",
            "cbcm_opposite_phase_min_1clk_deadtime",
            "cbcm_same_phase_reentry_deadtime",
            "cbcm_clamp_no_overflow_or_underflow",
            "cbcm_immediate_disable_drives_both_low",
            "cbcm_rtl_matches_lean_spec",
        ),
    ),
    SmtSuite(
        name="sel_reg",
        top="sel_reg",
        base_dir=SRC_DIR,
        sources=("sel_reg.sv",),
        lowering="dffunmap",
        proof_file="sel_reg_proofs.smt2",
        expected_checks=(
            "sel_reset_all_zero_and_tristate",
            "sel_invariant_inductive",
            "sel_cs_high_forces_miso_tristate",
            "sel_sclk_high_on_cs_fall_no_spurious_edge",
            "sel_tear_free_atomic_commit_only_on_sel1_16th_edge",
            "sel_aborted_and_overlong_frames_preserve_shadow",
            "sel_shadow_noninterference_miter",
            "sel_rtl_matches_lean_spec",
        ),
    ),
    SmtSuite(
        name="spi_reg_bridge",
        top="spi_reg_bridge",
        base_dir=SRC_DIR,
        sources=("spi_reg_bridge.sv",),
        lowering="dffunmap",
        proof_file="spi_reg_bridge_proofs.smt2",
        expected_checks=(
            "bridge_reset_establishes_invariant",
            "bridge_invariant_inductive",
            "bridge_reg_we_exact_16th_edge_and_single_pulse",
            "bridge_cs_high_forces_miso_tristate",
            "bridge_read_captures_exact_addr_on_8th_edge",
        ),
    ),
    SmtSuite(
        name="freq_counter",
        top="freq_counter",
        base_dir=SRC_DIR,
        sources=("freq_counter.sv",),
        lowering="clk2fflogic",
        proof_file="freq_counter_proofs.smt2",
        expected_checks=(
            "fc_stopped_oscillator_async_clear",
            "fc_johnson_ring_closure_and_gray_hamming1",
            "fc_johnson8_to_bin_exact_bijection",
            "fc_busy_lockout_freezes_config_and_result",
            "fc_idle_oscillations_preserve_result",
        ),
    ),
    SmtSuite(
        name="chip_core",
        top="chip_core",
        base_dir=SRC_DIR,
        sources=(
            "sel_reg.sv",
            "spi_reg_bridge.sv",
            "cbcm_drive.sv",
            "freq_counter.sv",
            "../formal/rtl_a0/chip_core_a0.sv",
        ),
        lowering="clk2fflogic",
        proof_file="chip_core_proofs.smt2",
        expected_checks=(
            "core_pad_controls_iddq_safe",
            "core_miso_mutual_exclusion_and_bus_release",
            "core_miso_priority_mux_contention_free",
            "core_cbcm_non_overlap_top",
            "core_aux_observation_and_a0_signature",
        ),
    ),
    SmtSuite(
        name="current_adc_ctrl",
        top="current_adc_ctrl",
        base_dir=RTL_A1_DIR,
        sources=("current_adc_ctrl.sv",),
        lowering="dffunmap",
        proof_file="current_adc_ctrl_proofs.smt2",
        expected_checks=(
            "adc_reset_establishes_invariant",
            "adc_invariant_inductive",
            "adc_exact_pulse_to_count_and_32768_saturation",
            "adc_reset_switch_and_comparator_clear_timing",
            "adc_range_decode_strict_ranking_no_deadlock",
            "adc_r3_equivalence_and_idle_hold",
            "adc_rtl_matches_lean_spec",
        ),
    ),
    SmtSuite(
        name="current_adc_aux_regs",
        top="current_adc_aux_regs",
        base_dir=RTL_A1_DIR,
        sources=("current_adc_ctrl.sv", "current_adc_aux_regs.sv"),
        lowering="dffunmap",
        proof_file="current_adc_aux_regs_proofs.smt2",
        expected_checks=(
            "adc_aux_reset_defaults",
            "adc_aux_register_map_and_id_c1",
            "adc_aux_self_clearing_start_and_range_latch",
        ),
    ),
    SmtSuite(
        name="rf_sel_reg",
        top="rf_sel_reg",
        base_dir=RTL_A1_DIR,
        sources=("rf_sel_reg.sv",),
        lowering="dffunmap",
        proof_file="rf_sel_reg_proofs.smt2",
        expected_checks=(
            "rf_reset_all_zero_and_tristate",
            "rf_invariant_inductive",
            "rf_cs_high_combinational_miso_tristate",
            "rf_aborted_and_read_frames_preserve_registers",
            "rf_sclk_high_on_cs_fall_no_spurious_bit",
            "rf_read_mux_and_id_0x52",
            "rf_rtl_matches_lean_spec",
        ),
    ),
    SmtSuite(
        name="efuse_spi_bridge",
        top="efuse_spi_bridge",
        base_dir=RTL_A4_DIR,
        sources=("spi_reg_bridge_a4.sv", "efuse_spi_bridge.sv"),
        lowering="dffunmap",
        proof_file="efuse_spi_bridge_proofs.smt2",
        expected_checks=(
            "efuse_reset_no_spurious_blow_and_tristate",
            "efuse_invariant_inductive",
            "efuse_no_spurious_prog_en_interlock",
            "efuse_prog_and_rd_single_pulse_and_mutex",
            "efuse_cs_high_tristate_and_no_cs_fall_glitch",
            "efuse_sclk_high_on_cs_fall_no_spurious_edge",
            "efuse_register_readback_and_id_e8",
        ),
    ),
    SmtSuite(
        name="chip_core_a1",
        top="chip_core",
        base_dir=RTL_A4_DIR,
        sources=(
            "../../src/sel_reg.sv",
            "spi_reg_bridge_a4.sv",
            "../../src/cbcm_drive.sv",
            "../../src/freq_counter.sv",
            "efuse_spi_bridge.sv",
            "rf_sel_reg_a4.sv",
            "current_adc_ctrl_a4.sv",
            "current_adc_aux_regs_a4.sv",
            "../rtl_a1/a1_macro_models.sv",
            "../rtl_b0/chip_top_miso_models.sv",
            "chip_core_a4.sv",
        ),
        lowering="clk2fflogic",
        proof_file="chip_core_a1_proofs.smt2",
        expected_checks=(
            "a1_core_pad_controls_iddq_safe",
            "a1_core_5way_miso_priority_mux_contention_free",
            "a1_core_all_5_cs_high_releases_miso_tristate",
            "a1_core_reset_disables_efuse_blow_and_charge_pump",
            "a1_core_patched_rf_sel_reg_clean_miso",
            "a1_core_aux_pump_rf_observation_and_cbcm_gate",
        ),
        verilog_defines=("SLOT_1X1", "FORMAL_SPINE_FAST_SHA"),
    ),
    SmtSuite(
        name="current_adc_ctrl_dr0005",
        top="current_adc_ctrl",
        base_dir=RTL_A2_DIR,
        sources=("current_adc_ctrl.sv",),
        lowering="clk2fflogic",
        proof_file="current_adc_ctrl_dr0005_proofs.smt2",
        expected_checks=(
            "adc_dr0005_async_reset_forces_rst_sw_and_silence",
            "adc_dr0005_busy_exact_and_dual_edge_inductive",
            "adc_dr0005_mid_conversion_start_rise_clean_restart",
            "adc_dr0005_r2_headstart_3_and_negedge_glitch_free_fout",
            "adc_dr0005_exact_pulse_to_count_and_32768_saturation",
            "adc_dr0005_2ff_comp_sync_zero_metastability_fanout",
            "adc_dr0005_strict_ranking_and_rtl_lean_equiv",
        ),
    ),
    SmtSuite(
        name="current_adc_aux_regs_a2",
        top="current_adc_aux_regs",
        base_dir=RTL_A2_DIR,
        sources=("current_adc_ctrl.sv", "current_adc_aux_regs.sv"),
        lowering="clk2fflogic",
        proof_file="current_adc_aux_regs_a2_proofs.smt2",
        expected_checks=(
            "adc_aux_a2_async_reset_defaults",
            "adc_aux_a2_register_map_2ff_status_and_id_c1",
            "adc_aux_a2_self_clearing_start_and_range_latch",
            "adc_aux_a2_busy_write_lockout_protects_conversion",
        ),
    ),
    SmtSuite(
        name="cryo_char_ctrl",
        top="cryo_char_ctrl",
        base_dir=RTL_A2_DIR,
        sources=("cryo_char_ctrl.sv",),
        lowering="clk2fflogic",
        proof_file="cryo_char_ctrl_proofs.smt2",
        expected_checks=(
            "cryo_async_clear_and_complementary_tgates",
            "cryo_1024_addr_mutual_exclusion_and_blank_before_make",
            "cryo_306_cut_and_unpopulated_codes_zero_ready_and_switches",
            "cryo_decision_0005_ro_read_and_ring_enable_gating",
            "cryo_rtl_matches_lean_spec",
        ),
    ),
    SmtSuite(
        name="rf_dut_osc_decoder_v2",
        top="rf_sel_decoder_v2_top",
        base_dir=RTL_A2_DIR,
        sources=("../rtl_a4/rf_sel_reg_a4.sv", "rf_dut_osc_decoder_v2.sv"),
        lowering="clk2fflogic",
        proof_file="rf_dut_osc_decoder_v2_proofs.smt2",
        expected_checks=(
            "rf_v2_256code_dut_onehot_and_cal_mutex",
            "rf_v2_256code_osc32_onehot_and_enable_gating",
            "rf_v2_osc_mux32_forwards_only_enabled_channel",
            "rf_v2_integrated_spi_to_256code_decoder_safety",
        ),
    ),
    SmtSuite(
        name="chip_core_a2",
        top="chip_core",
        base_dir=RTL_A2_DIR,
        sources=(
            "../../src/sel_reg.sv",
            "../rtl_a4/spi_reg_bridge_a4.sv",
            "../../src/cbcm_drive.sv",
            "../../src/freq_counter.sv",
            "../rtl_a4/efuse_spi_bridge.sv",
            "../rtl_a4/rf_sel_reg_a4.sv",
            "current_adc_ctrl.sv",
            "current_adc_aux_regs.sv",
            "cryo_char_ctrl.sv",
            "a2_macro_models.sv",
            "chip_core_a2.sv",
        ),
        lowering="clk2fflogic",
        proof_file="chip_core_a2_proofs.smt2",
        expected_checks=(
            "a2_core_pad_controls_iddq_safe",
            "a2_core_5way_miso_arbitration_and_all_high_tristate",
            "a2_core_5select_simultaneous_spi_non_interference",
            "a2_core_aux_5region_decode_partition_and_readback",
            "a2_core_aux_5region_write_orthogonality",
            "a2_core_freq_counter_all_active_osc_channels_wired",
            "a2_core_ro_out_mux_and_ready_busy_af_isolation",
            "a2_core_reset_safety_all_6_blocks",
        ),
        verilog_defines=("SLOT_1X1", "FORMAL_SPINE_FAST_SHA"),
    ),
    SmtSuite(
        name="trng_nist_ctrl",
        top="trng_nist_ctrl_ref",
        base_dir=RTL_A4_DIR,
        sources=("trng_nist_ref.sv",),
        lowering="dffunmap",
        proof_file="trng_nist_ctrl_proofs.smt2",
        expected_checks=(
            "trng_reset_and_startup_1024_gate_blocks_conditioning",
            "trng_invariant_inductive",
            "trng_rct_41_and_apt_411_exact_cutoffs_and_sticky",
            "trng_taint_free_immediate_flush_and_raw_liveness",
            "trng_fifo_disjoint_32bit_pop_no_replay_and_tear_free",
            "trng_register_map_status_and_id_0x90",
        ),
    ),
    SmtSuite(
        name="trng_spi_pop_top",
        top="trng_spi_pop_top",
        base_dir=RTL_A4_DIR,
        sources=("trng_nist_ref.sv",),
        lowering="dffunmap",
        proof_file="trng_spi_pop_top_proofs.smt2",
        expected_checks=(
            "trng_spi_top_reset_and_invariant_inductive",
            "trng_spi_reg_re_exact_8th_edge_single_pulse",
            "trng_spi_0x77_prepop_msb_capture_and_atomic_advance",
            "trng_spi_0x74_to_0x76_reads_preserve_front_word",
            "trng_spi_cs_high_tristate_and_write_no_pop",
        ),
    ),
    SmtSuite(
        name="yield_mismatch_b0",
        top="yield_mismatch_ctrl_b0",
        base_dir=RTL_B0_DIR,
        sources=("slot_b_models.sv",),
        lowering="clk2fflogic",
        proof_file="yield_mismatch_b0_proofs.smt2",
        expected_checks=(
            "yield_b0_async_rst_and_midcycle_meas_en_clear",
            "yield_b0_1024_addr_kelv134_and_ro8_onehot_mutex",
            "yield_b0_1clk_break_before_make_on_addr_transition",
            "yield_b0_ro_read_gate_and_unpopulated_silence",
            "yield_b0_gate_vs_behav_1020_equiv_and_254_255_cal_map",
            "yield_b0_fixed_gate_1024_unconditional_behav_equiv",
        ),
    ),
    SmtSuite(
        name="efuse_256_b0",
        top="efuse_256_b0_top",
        base_dir=RTL_B0_DIR,
        sources=("../../src/spi_reg_bridge.sv", "slot_b_models.sv"),
        lowering="dffunmap",
        proof_file="efuse_256_b0_proofs.smt2",
        expected_checks=(
            "efuse_b0_reset_and_id_0xeb",
            "efuse_b0_256_row5_col3_bijection_and_strict_onehot",
            "efuse_b0_invariant_inductive",
            "efuse_b0_unlock_arm_2cycle_oneshot_program_safety",
            "efuse_b0_soft_rst_immediate_0cycle_abort",
        ),
    ),
    SmtSuite(
        name="pdn_cp_ctrl_b0",
        top="pdn_cp_ctrl_b0",
        base_dir=RTL_B0_DIR,
        sources=("slot_b_models.sv",),
        lowering="dffunmap",
        proof_file="pdn_cp_ctrl_b0_proofs.smt2",
        expected_checks=(
            "pdn_cp_b0_reset_safe_zero_and_lfsr_seed",
            "pdn_cp_b0_lfsr16_non_lockup_inductive",
            "pdn_cp_b0_exact_2pow_div_square_wave_toggle",
            "pdn_cp_b0_dynamic_div_shrink_no_wrap_deadlock",
            "pdn_cp_b0_register_orthogonality_0x40_0x42_0x50_0x52",
        ),
    ),
    SmtSuite(
        name="chip_top_miso",
        top="chip_top",
        base_dir=RTL_A4_DIR,
        sources=(
            "../../src/sel_reg.sv",
            "spi_reg_bridge_a4.sv",
            "../../src/cbcm_drive.sv",
            "../../src/freq_counter.sv",
            "efuse_spi_bridge.sv",
            "rf_sel_reg_a4.sv",
            "current_adc_ctrl_a4.sv",
            "current_adc_aux_regs_a4.sv",
            "../rtl_a1/a1_macro_models.sv",
            "../rtl_b0/chip_top_miso_models.sv",
            "chip_core_a4.sv",
            "chip_top_a4.sv",
        ),
        lowering="clk2fflogic",
        proof_file="chip_top_miso_proofs.smt2",
        expected_checks=(
            "chip_top_spi_miso_zero_multidriver_contention_and_iddq",
            "chip_top_all_cs_high_forces_bidir4_oen_tristate",
            "chip_top_each_select_exclusively_owns_spi_miso",
            "chip_top_cbcm_phi1_phi2_non_overlap_inductive",
            "chip_top_sel_reg_addr_9_0_lsb_msb_exactness",
        ),
        verilog_defines=("SLOT_1X1", "FORMAL_SPINE_FAST_SHA"),
        include_dirs=(RTL_A4_DIR, RTL_B0_DIR),
        flatten_top=True,
    ),
)

SUITE_BY_NAME: dict[str, SmtSuite] = {s.name: s for s in SMT_SUITES}


@dataclass(frozen=True)
class FaultSpec:
    name: str
    suite: str
    base_dir: Path
    target_file: str
    original: str
    mutated: str
    expected_failing_check: str
    description: str


FAULT_SPECS: dict[str, FaultSpec] = {
    "cbcm_overlap": FaultSpec(
        name="cbcm_overlap",
        suite="cbcm_drive",
        base_dir=SRC_DIR,
        target_file="cbcm_drive.sv",
        original="phi2_q     <= (state_next == S_PHI2);",
        mutated="phi2_q     <= (state_next == S_PHI2 || state_next == S_PHI1);",
        expected_failing_check="cbcm_unconditional_non_overlap",
        description="Drive phi2 high during S_PHI1 (shoot-through overlap violation)",
    ),
    "cbcm_no_deadtime": FaultSpec(
        name="cbcm_no_deadtime",
        suite="cbcm_drive",
        base_dir=SRC_DIR,
        target_file="cbcm_drive.sv",
        original="state_next = S_DEAD1;",
        mutated="state_next = S_PHI2;",
        expected_failing_check="cbcm_opposite_phase_min_1clk_deadtime",
        description="Transition S_PHI1 -> S_PHI2 directly with zero dead-time cycles",
    ),
    "johnson_gray_break": FaultSpec(
        name="johnson_gray_break",
        suite="freq_counter",
        base_dir=SRC_DIR,
        target_file="freq_counter.sv",
        original="osc_j_ch <= {osc_j_ch[6:0], ~osc_j_ch[7]};",
        mutated="osc_j_ch <= osc_j_ch + 8'd1;",
        expected_failing_check="fc_johnson_ring_closure_and_gray_hamming1",
        description="Replace 1-bit twisted-ring Johnson Gray counter with multi-bit binary adder",
    ),
    "johnson_sync_reset_trap": FaultSpec(
        name="johnson_sync_reset_trap",
        suite="freq_counter",
        base_dir=SRC_DIR,
        target_file="freq_counter.sv",
        original="always_ff @(posedge osc_in[gi] or negedge osc_rst_n_q) begin",
        mutated="always_ff @(posedge osc_in[gi]) begin",
        expected_failing_check="fc_stopped_oscillator_async_clear",
        description="Use synchronous osc_in reset so stopped (0 Hz) oscillators fail to clear",
    ),
    "sel0_shadow_leak": FaultSpec(
        name="sel0_shadow_leak",
        suite="sel_reg",
        base_dir=SRC_DIR,
        target_file="sel_reg.sv",
        original="7'h00:   shadow_sel0 <= rx_byte;",
        mutated="7'h00:   begin shadow_sel0 <= rx_byte; sel_q[7:0] <= rx_byte; end",
        expected_failing_check="sel_tear_free_atomic_commit_only_on_sel1_16th_edge",
        description="Leak SEL0 write directly onto committed addr_o[7:0] before SEL1 commit",
    ),
    "miso_oe_contention": FaultSpec(
        name="miso_oe_contention",
        suite="sel_reg",
        base_dir=SRC_DIR,
        target_file="sel_reg.sv",
        original="assign miso_oe = ~cs_n_sync;",
        mutated="assign miso_oe = 1'b1;",
        expected_failing_check="sel_cs_high_forces_miso_tristate",
        description="Hold miso_oe asserted while CS_N is high (shared SPI_MISO bus contention)",
    ),
    "adc_overflow_off_by_one": FaultSpec(
        name="adc_overflow_off_by_one",
        suite="current_adc_ctrl",
        base_dir=RTL_A1_DIR,
        target_file="current_adc_ctrl.sv",
        original="if (count == 15'd32767) begin",
        mutated="if (count == 15'd32766) begin",
        expected_failing_check="adc_invariant_inductive",
        description="Prematurely saturate ADC counter on 32,767-th pulse instead of 32,768-th",
    ),
    "rf_abort_leak": FaultSpec(
        name="rf_abort_leak",
        suite="rf_sel_reg",
        base_dir=RTL_A1_DIR,
        target_file="rf_sel_reg.sv",
        original="end else if (csn_rise && bit_cnt == 5'd16 && shreg_in[15]) begin",
        mutated="end else if (csn_rise && shreg_in[15]) begin",
        expected_failing_check="rf_aborted_and_read_frames_preserve_registers",
        description="Commit aborted <16-bit SPI frames on CS_N_RF rise",
    ),
    "efuse_unarmed_blow": FaultSpec(
        name="efuse_unarmed_blow",
        suite="efuse_spi_bridge",
        base_dir=RTL_A4_DIR,
        target_file="efuse_spi_bridge.sv",
        original="&& arm_q && !ctrl_busy && !soft_rst_q;",
        mutated="&& !ctrl_busy && !soft_rst_q;",
        expected_failing_check="efuse_no_spurious_prog_en_interlock",
        description="Bypass CTRL.ARM gate allowing unarmed CMD write to pulse ctrl_prog_en",
    ),
    "adc_dr0005_mid_restart_broken": FaultSpec(
        name="adc_dr0005_mid_restart_broken",
        suite="current_adc_ctrl_dr0005",
        base_dir=RTL_A2_DIR,
        target_file="current_adc_ctrl.sv",
        original="if (start_rise) begin",
        mutated="if (start_rise && (state == ST_IDLE)) begin",
        expected_failing_check="adc_dr0005_mid_conversion_start_rise_clean_restart",
        description="Ignore mid-conversion start_rise while busy == 1 (violates DR-0005 restart)",
    ),
    "adc_dr0005_headstart_leak": FaultSpec(
        name="adc_dr0005_headstart_leak",
        suite="current_adc_ctrl_dr0005",
        base_dir=RTL_A2_DIR,
        target_file="current_adc_ctrl.sv",
        original="r2_active_q    <= 1'b0;  // R2 pulses start after R2_HEADSTART cycles",
        mutated="r2_active_q    <= range_r2;",
        expected_failing_check="adc_dr0005_r2_headstart_3_and_negedge_glitch_free_fout",
        description="Skip R2_HEADSTART = 3 integrator latency-cancellation window on R2",
    ),
    "cryo_cut_path_bypass": FaultSpec(
        name="cryo_cut_path_bypass",
        suite="cryo_char_ctrl",
        base_dir=RTL_A2_DIR,
        target_file="cryo_char_ctrl.sv",
        original="wire       supported   = primary && (!replica || has_replica) && !CUT_PATHS[pending_addr];",
        mutated="wire       supported   = primary && (!replica || has_replica);",
        expected_failing_check="cryo_306_cut_and_unpopulated_codes_zero_ready_and_switches",
        description="Bypass 306-code CUT_PATHS freeze mask so unpopulated paths assert READY & bank_enable",
    ),
    "rf_v2_cal_dut_short": FaultSpec(
        name="rf_v2_cal_dut_short",
        suite="rf_dut_osc_decoder_v2",
        base_dir=RTL_A2_DIR,
        target_file="rf_dut_osc_decoder_v2.sv",
        original="wire dut_gate    = rst_n && meas_en && !cal_en;",
        mutated="wire dut_gate    = rst_n && meas_en;",
        expected_failing_check="rf_v2_256code_dut_onehot_and_cal_mutex",
        description="Drive 256-code DUT switch simultaneously with cal_sw_en reference switch",
    ),
    "a2_aux_region_crosstalk": FaultSpec(
        name="a2_aux_region_crosstalk",
        suite="chip_core_a2",
        base_dir=RTL_A2_DIR,
        target_file="chip_core_a2.sv",
        original=".we        (aux_we & adc_sel),",
        mutated=".we        (aux_we),",
        expected_failing_check="a2_core_aux_5region_write_orthogonality",
        description="Omit adc_sel write-decode gate so non-0x30 CS_N_AUX writes corrupt current_adc_aux_regs",
    ),
    "trng_rct_off_by_one": FaultSpec(
        name="trng_rct_off_by_one",
        suite="trng_nist_ctrl",
        base_dir=RTL_A4_DIR,
        target_file="trng_nist_ref.sv",
        original="(raw_bit == rct_last_q) && (rct_run_cand >= C_RCT);",
        mutated="(raw_bit == rct_last_q) && (rct_run_cand > C_RCT);",
        expected_failing_check="trng_rct_41_and_apt_411_exact_cutoffs_and_sticky",
        description="Off-by-one RCT cutoff allowing 41 identical raw bits without asserting ht_fail_rct",
    ),
    "trng_apt_wrong_cutoff_325": FaultSpec(
        name="trng_apt_wrong_cutoff_325",
        suite="trng_nist_ctrl",
        base_dir=RTL_A4_DIR,
        target_file="trng_nist_ref.sv",
        original="(apt_match_cand >= C_APT);",
        mutated="(apt_match_cand >= 10'd325);",
        expected_failing_check="trng_rct_41_and_apt_411_exact_cutoffs_and_sticky",
        description="Misconfigure APT cutoff to H=1.0 value 325 instead of H_0=0.5 C_APT = 411",
    ),
    "trng_missing_pop_on_0x77": FaultSpec(
        name="trng_missing_pop_on_0x77",
        suite="trng_spi_pop_top",
        base_dir=RTL_A4_DIR,
        target_file="trng_nist_ref.sv",
        original="rd_ptr_q     <= rd_ptr_q + 2'd1;",
        mutated="rd_ptr_q     <= rd_ptr_q;",
        expected_failing_check="trng_spi_0x77_prepop_msb_capture_and_atomic_advance",
        description="Omit rd_ptr advance on CS_N_AUX 0x77 read strobe (causes 32-bit random word replay)",
    ),
    "trng_missing_flush_on_apt_fail": FaultSpec(
        name="trng_missing_flush_on_apt_fail",
        suite="trng_nist_ctrl",
        base_dir=RTL_A4_DIR,
        target_file="trng_nist_ref.sv",
        original="wire flush_now = !en_next || clear_err || mode_toggle || rct_fail_next || apt_fail_next;",
        mutated="wire flush_now = !en_next || clear_err || mode_toggle || rct_fail_next;",
        expected_failing_check="trng_taint_free_immediate_flush_and_raw_liveness",
        description="Omit immediate FIFO/SHA-256 flush on ht_fail_apt assertion (leaks tainted words)",
    ),
    "trng_startup_gate_short": FaultSpec(
        name="trng_startup_gate_short",
        suite="trng_nist_ctrl",
        base_dir=RTL_A4_DIR,
        target_file="trng_nist_ref.sv",
        original="parameter [10:0] STARTUP_SAMPLES = 11'd1024",
        mutated="parameter [10:0] STARTUP_SAMPLES = 11'd512",
        expected_failing_check="trng_reset_and_startup_1024_gate_blocks_conditioning",
        description="Shorten NIST 1,024-sample startup health-test gate to 512 samples",
    ),
    "b0_yield_no_bbm_blank": FaultSpec(
        name="b0_yield_no_bbm_blank",
        suite="yield_mismatch_b0",
        base_dir=RTL_B0_DIR,
        target_file="slot_b_models.sv",
        original="kelv_en_q <= (addr_q == ADDR) && valid_kelv_gate;",
        mutated="kelv_en_q <= valid_kelv_gate;",
        expected_failing_check="yield_b0_1clk_break_before_make_on_addr_transition",
        description="Omit (addr_q == ADDR) 1-CLK break-before-make blanking gate on Slot B Kelvin switches",
    ),
    "b0_efuse256_soft_rst_no_abort": FaultSpec(
        name="b0_efuse256_soft_rst_no_abort",
        suite="efuse_256_b0",
        base_dir=RTL_B0_DIR,
        target_file="slot_b_models.sv",
        original="assign ctrl_rst     = (~rst_n) | soft_rst_q;",
        mutated="assign ctrl_rst     = ~rst_n;",
        expected_failing_check="efuse_b0_soft_rst_immediate_0cycle_abort",
        description="Omit soft_rst_q from ctrl_rst so CTRL.SOFT_RST fails to abort active 256-bit eFuse blow",
    ),
    "b0_pdn_div_shrink_wrap_bug": FaultSpec(
        name="b0_pdn_div_shrink_wrap_bug",
        suite="pdn_cp_ctrl_b0",
        base_dir=RTL_B0_DIR,
        target_file="slot_b_models.sv",
        original="end else if (pdn_cnt_q >= pdn_half_period) begin",
        mutated="end else if (pdn_cnt_q == pdn_half_period) begin",
        expected_failing_check="pdn_cp_b0_dynamic_div_shrink_no_wrap_deadlock",
        description="Use exact equality on PDN half-period counter so dynamic divider shrink wraps 16-bit counter",
    ),
    "b0_lfsr16_zero_lockup_bug": FaultSpec(
        name="b0_lfsr16_zero_lockup_bug",
        suite="pdn_cp_ctrl_b0",
        base_dir=RTL_B0_DIR,
        target_file="slot_b_models.sv",
        original="wire  [15:0] lfsr_tap_mask = 16'hB400;",
        mutated="wire  [15:0] lfsr_tap_mask = 16'h3400;",
        expected_failing_check="pdn_cp_b0_lfsr16_non_lockup_inductive",
        description="Drop MSB x^16 Galois tap so non-zero state 16'h6801 transitions into 16'h0000 lockup",
    ),
    "chip_top_miso_stuck_oe": FaultSpec(
        name="chip_top_miso_stuck_oe",
        suite="chip_top_miso",
        base_dir=RTL_A4_DIR,
        target_file="chip_core_a4.sv",
        original="wire spi_miso_oe  = sel_miso_oe | aux_miso_oe | ef_miso_oe | af_miso_oe | rf_miso_oe;",
        mutated="wire spi_miso_oe  = sel_miso_oe | aux_miso_oe | ef_miso_oe | af_miso_oe | rf_miso_oe | cs_n_sel;",
        expected_failing_check="chip_top_all_cs_high_forces_bidir4_oen_tristate",
        description="Drive SPI_MISO pad OE high when CS_N_SEL is deasserted high (bus contention)",
    ),
}


def resolve_tool(env_var: str, binary: str) -> str | None:
    override = os.environ.get(env_var)
    if override and Path(override).is_file() and os.access(override, os.X_OK):
        return override
    found = shutil.which(binary)
    if found:
        return found
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin"):
        candidate = Path(prefix) / binary
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def find_tools() -> dict[str, str | None]:
    return {
        "lean": resolve_tool("LEAN_BIN", "lean"),
        "yosys": resolve_tool("YOSYS_BIN", "yosys"),
        "z3": resolve_tool("Z3_BIN", "z3"),
    }


def strip_lean_comments(text: str) -> str:
    """Remove Lean nested block comments `/- ... -/` and line comments `-- ...`."""
    out: list[str] = []
    i = 0
    n = len(text)
    depth = 0
    while i < n:
        if i + 1 < n and text[i : i + 2] == "/-":
            depth += 1
            i += 2
            continue
        if depth > 0:
            if i + 1 < n and text[i : i + 2] == "-/":
                depth -= 1
                i += 2
            else:
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            continue
        if i + 1 < n and text[i : i + 2] == "--":
            while i < n and text[i] != "\n":
                i += 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def audit_lean_source(
    lean_path: Path = LEAN_FILE,
    expected_theorems: tuple[str, ...] = EXPECTED_LEAN_THEOREMS,
) -> list[str]:
    """Static proof-hygiene gate: enforce 0 sorry, 0 custom axioms, and all expected theorems."""
    raw = lean_path.read_text(encoding="utf-8")
    clean = strip_lean_comments(raw)

    if re.search(r"\b(sorry|admit)\b", clean):
        raise AssertionError(f"Forbidden `sorry`/`admit` token found in {lean_path}")
    if re.search(r"^\s*(axiom|constant)\s+", clean, flags=re.MULTILINE):
        raise AssertionError(f"Forbidden custom `axiom`/`constant` declaration in {lean_path}")

    found_theorems = re.findall(
        r"^\s*(?:private\s+)?theorem\s+([A-Za-z0-9_']+)\b",
        clean,
        flags=re.MULTILINE,
    )
    found_set = set(found_theorems)
    missing = [t for t in expected_theorems if t not in found_set]
    if missing:
        raise AssertionError(f"Missing expected Lean 4 theorems in {lean_path}: {missing}")
    return found_theorems


def parse_z3_checks(stdout: str) -> dict[str, str]:
    """Parse `(echo "CHECK:<name>")` + `(check-sat)` pairs emitted by Z3."""
    lines = [line.strip().strip('"') for line in stdout.splitlines() if line.strip()]
    results: dict[str, str] = {}
    i = 0
    while i < len(lines):
        if lines[i].startswith("CHECK:"):
            check_name = lines[i].split("CHECK:", 1)[1]
            if i + 1 >= len(lines):
                raise RuntimeError(f"Z3 output truncated after {lines[i]}")
            verdict = lines[i + 1]
            if verdict not in ("unsat", "sat", "unknown"):
                raise RuntimeError(f"Unexpected Z3 verdict for {check_name}: {verdict!r}")
            results[check_name] = verdict
            i += 2
        else:
            i += 1
    return results


def run_yosys_z3_raw(
    *,
    top: str,
    src_paths: list[str],
    lowering: str,
    smt_queries: str,
    yosys_bin: str,
    z3_bin: str,
    verilog_defines: tuple[str, ...] = (),
    include_dirs: tuple[Path, ...] = (),
    flatten_top: bool = False,
) -> dict[str, str]:
    """Synthesize `src_paths` under `top` and evaluate `smt_queries` in Z3."""
    inc_flags = " ".join(f"-I{inc}" for inc in include_dirs)
    def_flags = " ".join(f"-D{d}" for d in verilog_defines)
    flags = " ".join(part for part in (inc_flags, def_flags) if part)
    read_cmd = f"read_verilog -sv {flags} {' '.join(src_paths)}".strip()
    flatten_cmd = (
        f"hierarchy -top {top}; setattr -unset keep c:*; flatten; "
        if flatten_top
        else ""
    )
    with tempfile.NamedTemporaryFile("w+", suffix=f"_{top}.smt2") as smt_file:
        yosys_script = (
            f"{read_cmd}; "
            f"{flatten_cmd}"
            f"prep -top {top} -nordff; "
            f"{lowering}; "
            f"write_smt2 -wires {smt_file.name}"
        )
        y_res = subprocess.run(
            [yosys_bin, "-q", "-p", yosys_script],
            capture_output=True,
            text=True,
            check=False,
        )
        if y_res.returncode != 0:
            raise RuntimeError(f"Yosys failed on {top}:\n{y_res.stderr}")

        smt_file.seek(0, os.SEEK_END)
        smt_file.write("\n" + smt_queries)
        smt_file.flush()

        z_res = subprocess.run(
            [z3_bin, smt_file.name],
            capture_output=True,
            text=True,
            check=False,
        )
        if z_res.returncode != 0:
            raise RuntimeError(
                f"Z3 failed on {top}:\n{z_res.stdout}\n{z_res.stderr}"
            )
    return parse_z3_checks(z_res.stdout)


def run_smt_suite(
    suite: SmtSuite,
    *,
    yosys_bin: str,
    z3_bin: str,
    source_overrides: dict[str, Path] | None = None,
) -> tuple[dict[str, str], float]:
    """Synthesize `suite` via Yosys to SMT-LIB2 and solve all proof obligations in Z3."""
    t0 = time.perf_counter()
    src_paths: list[str] = []
    for src_name in suite.sources:
        base_name = Path(src_name).name
        if source_overrides and base_name in source_overrides:
            src_paths.append(str(source_overrides[base_name]))
        else:
            src_paths.append(str((suite.base_dir / src_name).resolve()))

    proof_text = (SMT_DIR / suite.proof_file).read_text(encoding="utf-8")
    verdicts = run_yosys_z3_raw(
        top=suite.top,
        src_paths=src_paths,
        lowering=suite.lowering,
        smt_queries=proof_text,
        yosys_bin=yosys_bin,
        z3_bin=z3_bin,
        verilog_defines=suite.verilog_defines,
        include_dirs=suite.include_dirs,
        flatten_top=suite.flatten_top,
    )
    missing = [c for c in suite.expected_checks if c not in verdicts]
    if missing:
        raise RuntimeError(f"Missing Z3 checks in {suite.name}: {missing}")
    return verdicts, time.perf_counter() - t0


def verify_a1_findings_and_patches(*, yosys_bin: str, z3_bin: str) -> tuple[int, float]:
    """Prove Z3 counterexamples on unpatched A.1 hazards and verify minimal RTL patches close them."""
    t0 = time.perf_counter()

    # 1. rf_sel_reg.sv findings:
    #    (R1) RW=1 write frame loads non-zero readback into shreg_out instead of 8'h00.
    #    (R2) Leftover miso_q=1 from prior read drives a 1-CLK stale-bit glitch when miso_oe asserts.
    rf_hazard_smt = """
(declare-const s0 |rf_sel_reg_s|)
(declare-const s1 |rf_sel_reg_s|)
(declare-const s2 |rf_sel_reg_s|)
(assert (|rf_sel_reg_t| s0 s1))
(assert (|rf_sel_reg_t| s1 s2))

(push 1)
(assert (|rf_sel_reg_n rst_n| s0))
(assert (not (|rf_sel_reg_n csn_fall| s0)))
(assert (|rf_sel_reg_n csn_active| s0))
(assert (|rf_sel_reg_n sclk_rise| s0))
(assert (= (|rf_sel_reg_n bit_cnt| s0) #b00111))
(assert (= ((_ extract 6 6) (|rf_sel_reg_n shreg_in| s0)) #b1))
(assert (not (= (|rf_sel_reg_n shreg_out| s1) #x00)))
(echo "CHECK:rf_write_frame_nonzero_miso")
(check-sat)
(pop 1)

(push 1)
(assert (|rf_sel_reg_n rst_n| s0))
(assert (|rf_sel_reg_n rst_n| s1))
(assert (|rf_sel_reg_n rst_n| s2))
(assert (= (|rf_sel_reg_n csn_sync| s0) #b111))
(assert (|rf_sel_reg_n spi_cs_n| s0))
(assert (not (|rf_sel_reg_n spi_cs_n| s1)))
(assert (not (|rf_sel_reg_n spi_cs_n| s2)))
; s0 -> s1 (csn_sync=111) -> s2 (csn_sync=110); take one more step s3 (csn_sync=100, miso_oe=1)!
(declare-const s3 |rf_sel_reg_s|)
(assert (|rf_sel_reg_t| s2 s3))
(assert (not (|rf_sel_reg_n spi_cs_n| s3)))
(assert (and (|rf_sel_reg_n miso_oe| s3) (|rf_sel_reg_n miso_o| s3)))
(echo "CHECK:rf_cs_fall_stale_miso_glitch")
(check-sat)
(pop 1)
"""
    rf_orig_path = RTL_A1_DIR / "rf_sel_reg.sv"
    unpatched_rf = run_yosys_z3_raw(
        top="rf_sel_reg",
        src_paths=[str(rf_orig_path)],
        lowering="dffunmap",
        smt_queries=rf_hazard_smt,
        yosys_bin=yosys_bin,
        z3_bin=z3_bin,
    )
    if unpatched_rf != {
        "rf_write_frame_nonzero_miso": "sat",
        "rf_cs_fall_stale_miso_glitch": "sat",
    }:
        raise AssertionError(
            f"Expected Z3 `sat` witnesses on unpatched rf_sel_reg, got {unpatched_rf}"
        )

    # Apply minimal 2-line patch to rf_sel_reg.sv in temp dir and prove both hazards turn `unsat`
    rf_patched_txt = (
        rf_orig_path.read_text(encoding="utf-8")
        .replace(
            "shreg_out <= read_mux({shreg_in[5:0], mosi_sync[1]}, ctrl_q, dut_sel_q);",
            "shreg_out <= shreg_in[6] ? 8'h00 : read_mux({shreg_in[5:0], mosi_sync[1]}, ctrl_q, dut_sel_q);",
            1,
        )
        .replace(
            "end else if (csn_rise && bit_cnt == 5'd16 && shreg_in[15]) begin",
            "end else begin\n                miso_q <= 1'b0;\n                if (csn_rise && bit_cnt == 5'd16 && shreg_in[15]) begin",
            1,
        )
        .replace(
            "                endcase\n            end",
            "                endcase\n                end\n            end",
            1,
        )
    )

    # 2. current_adc_ctrl.sv finding:
    #    (A1) Asynchronous `comp_out` directly modifies `{state, done, ovf, rst_sw, r2_active_q}`
    #         on 1 CLK edge (0-cycle path from raw input `comp_out` to all 5 registers), whereas
    #         adding a 2-FF `comp_meta_q -> comp_sync_q` synchronizer makes 0-cycle influence of
    #         raw `comp_out` on `{state, done, ovf, rst_sw, r2_active_q}` strictly `unsat`!
    adc_cdc_smt = """
(declare-const a0 |current_adc_ctrl_s|)
(declare-const a1 |current_adc_ctrl_s|)
(declare-const b0 |current_adc_ctrl_s|)
(declare-const b1 |current_adc_ctrl_s|)
(assert (|current_adc_ctrl_t| a0 a1))
(assert (|current_adc_ctrl_t| b0 b1))
; Two identical internal register states differing ONLY on raw asynchronous input `comp_out` at t=0:
(assert (= (|current_adc_ctrl_n rst_n| a0)          (|current_adc_ctrl_n rst_n| b0)))
(assert (= (|current_adc_ctrl_n start| a0)          (|current_adc_ctrl_n start| b0)))
(assert (= (|current_adc_ctrl_n range| a0)          (|current_adc_ctrl_n range| b0)))
(assert (= (|current_adc_ctrl_n state| a0)          (|current_adc_ctrl_n state| b0)))
(assert (= (|current_adc_ctrl_n start_d| a0)        (|current_adc_ctrl_n start_d| b0)))
(assert (= (|current_adc_ctrl_n done| a0)           (|current_adc_ctrl_n done| b0)))
(assert (= (|current_adc_ctrl_n ovf| a0)            (|current_adc_ctrl_n ovf| b0)))
(assert (= (|current_adc_ctrl_n count| a0)          (|current_adc_ctrl_n count| b0)))
(assert (= (|current_adc_ctrl_n rst_sw| a0)         (|current_adc_ctrl_n rst_sw| b0)))
(assert (= (|current_adc_ctrl_n range_r2| a0)       (|current_adc_ctrl_n range_r2| b0)))
(assert (= (|current_adc_ctrl_n rst_cnt| a0)        (|current_adc_ctrl_n rst_cnt| b0)))
(assert (= (|current_adc_ctrl_n div_cnt| a0)        (|current_adc_ctrl_n div_cnt| b0)))
(assert (= (|current_adc_ctrl_n r1_pulse_q| a0)     (|current_adc_ctrl_n r1_pulse_q| b0)))
(assert (= (|current_adc_ctrl_n r2_active_q| a0)    (|current_adc_ctrl_n r2_active_q| b0)))
(assert (= (|current_adc_ctrl_n rst_comp_clr_q| a0) (|current_adc_ctrl_n rst_comp_clr_q| b0)))
(assert (or
  (not (= (|current_adc_ctrl_n state| a1)       (|current_adc_ctrl_n state| b1)))
  (not (= (|current_adc_ctrl_n done| a1)        (|current_adc_ctrl_n done| b1)))
  (not (= (|current_adc_ctrl_n rst_sw| a1)      (|current_adc_ctrl_n rst_sw| b1)))
  (not (= (|current_adc_ctrl_n r2_active_q| a1) (|current_adc_ctrl_n r2_active_q| b1)))
))
(echo "CHECK:adc_unsync_comp_out_direct_fsm_fanout")
(check-sat)
"""
    adc_orig_path = RTL_A1_DIR / "current_adc_ctrl.sv"
    unpatched_adc = run_yosys_z3_raw(
        top="current_adc_ctrl",
        src_paths=[str(adc_orig_path)],
        lowering="dffunmap",
        smt_queries=adc_cdc_smt,
        yosys_bin=yosys_bin,
        z3_bin=z3_bin,
    )
    if unpatched_adc != {"adc_unsync_comp_out_direct_fsm_fanout": "sat"}:
        raise AssertionError(
            f"Expected Z3 `sat` witness for unsynchronized comp_out fanout, got {unpatched_adc}"
        )

    adc_patched_txt = (
        adc_orig_path.read_text(encoding="utf-8")
        .replace(
            "    logic        start_d;",
            '    (* ASYNC_REG = "TRUE" *) logic comp_meta_q, comp_sync_q;\n    logic        start_d;',
            1,
        )
        .replace(
            "            state          <= ST_IDLE;",
            "            comp_meta_q    <= 1'b0;\n            comp_sync_q    <= 1'b0;\n            state          <= ST_IDLE;",
            1,
        )
        .replace(
            "            start_d <= start;",
            "            comp_meta_q <= comp_out;\n            comp_sync_q <= comp_meta_q;\n            start_d <= start;",
            1,
        )
        .replace("end else if (comp_out) begin", "end else if (comp_sync_q) begin")
    )

    adc_cdc_patched_smt = adc_cdc_smt.replace(
        "(assert (or",
        "(assert (= (|current_adc_ctrl_n comp_meta_q| a0) (|current_adc_ctrl_n comp_meta_q| b0)))\n"
        "(assert (= (|current_adc_ctrl_n comp_sync_q| a0) (|current_adc_ctrl_n comp_sync_q| b0)))\n"
        "(assert (or",
        1,
    )

    with tempfile.TemporaryDirectory(prefix="a1_patch_verify_") as td:
        rf_p = Path(td) / "rf_sel_reg.sv"
        rf_p.write_text(rf_patched_txt, encoding="utf-8")
        patched_rf = run_yosys_z3_raw(
            top="rf_sel_reg",
            src_paths=[str(rf_p)],
            lowering="dffunmap",
            smt_queries=rf_hazard_smt,
            yosys_bin=yosys_bin,
            z3_bin=z3_bin,
        )
        if patched_rf != {
            "rf_write_frame_nonzero_miso": "unsat",
            "rf_cs_fall_stale_miso_glitch": "unsat",
        }:
            raise AssertionError(f"RF patch failed to close hazards: {patched_rf}")

        adc_p = Path(td) / "current_adc_ctrl.sv"
        adc_p.write_text(adc_patched_txt, encoding="utf-8")
        patched_adc = run_yosys_z3_raw(
            top="current_adc_ctrl",
            src_paths=[str(adc_p)],
            lowering="dffunmap",
            smt_queries=adc_cdc_patched_smt,
            yosys_bin=yosys_bin,
            z3_bin=z3_bin,
        )
        if patched_adc != {"adc_unsync_comp_out_direct_fsm_fanout": "unsat"}:
            raise AssertionError(f"ADC 2-FF patch failed to close CDC fanout: {patched_adc}")

        # Verify all inductive invariants (except exact 0-lag raw comp_out Lean miter) still hold!
        adc_inv_verdicts, _ = run_smt_suite(
            SUITE_BY_NAME["current_adc_ctrl"],
            yosys_bin=yosys_bin,
            z3_bin=z3_bin,
            source_overrides={"current_adc_ctrl.sv": adc_p},
        )
        for k in (
            "adc_reset_establishes_invariant",
            "adc_invariant_inductive",
            "adc_exact_pulse_to_count_and_32768_saturation",
            "adc_reset_switch_and_comparator_clear_timing",
            "adc_range_decode_strict_ranking_no_deadlock",
        ):
            if adc_inv_verdicts.get(k) != "unsat":
                raise AssertionError(f"Patched ADC broke invariant {k}: {adc_inv_verdicts}")

    return 3, time.perf_counter() - t0


def expected_reference_vectors() -> dict[str, str]:
    """Compute independent Python bit-accurate reference vectors matching RTL semantics."""
    # 1. Johnson 8-bit twisted-ring & decoder over 0..16 edges
    j = 0
    j_parts: list[str] = []
    for k in range(17):
        j7 = (j >> 7) & 1
        low_cnt = sum((((j >> bit) & 1) ^ j7) for bit in range(7))
        dec = (j7 << 3) | low_cnt
        j_parts.append(f"{k}:{j}:{dec}")
        j = ((j & 0x7F) << 1) | (1 - j7)

    # 2. CBCM waveform script over DIV=0, DEAD=0, EN=1, 3 steps, EN=0 mid-PHI2, immediate EN=1
    en_q, div_q, dead_q = 0, 2, 1
    state_q, cnt_q, act_high_q, act_dead_q = 0, 0, 1, 1
    phi1_q, phi2_q = 0, 0
    script = [
        (1, 1, 0x01, 0x00),
        (1, 1, 0x03, 0x00),
        (1, 1, 0x00, 0x01),
        (1, 0, 0x00, 0x00),
        (1, 0, 0x00, 0x00),
        (1, 0, 0x00, 0x00),
        (1, 1, 0x00, 0x00),
        (1, 1, 0x00, 0x01),
    ]
    c_parts: list[str] = []
    for rst_n, we, addr, wdata in script:
        if not rst_n:
            en_q, div_q, dead_q = 0, 2, 1
            state_q, cnt_q, act_high_q, act_dead_q = 0, 0, 1, 1
            phi1_q, phi2_q = 0, 0
        else:
            en_n = (wdata & 1) if (we and addr == 0x00) else en_q
            d0_n = wdata if (we and addr == 0x01) else (div_q & 0xFF)
            d1_n = wdata if (we and addr == 0x02) else ((div_q >> 8) & 0xFF)
            dd_n = wdata if (we and addr == 0x03) else dead_q
            div_n = (d1_n << 8) | d0_n
            eff_dead = 1 if dd_n == 0 else dd_n
            eff_div = (eff_dead + 1) if div_n <= eff_dead else div_n
            eff_high = eff_div - eff_dead
            if not en_n:
                st_n, cnt_n, ah_n, ad_n = 0, 0, act_high_q, act_dead_q
            elif state_q == 0:
                st_n, cnt_n, ah_n, ad_n = 4, eff_dead - 1, eff_high, eff_dead
            elif state_q == 1:
                st_n = 2 if cnt_q == 0 else 1
                cnt_n = (act_dead_q - 1) if cnt_q == 0 else (cnt_q - 1)
                ah_n, ad_n = act_high_q, act_dead_q
            elif state_q == 2:
                st_n = 3 if cnt_q == 0 else 2
                cnt_n = (act_high_q - 1) if cnt_q == 0 else (cnt_q - 1)
                ah_n, ad_n = act_high_q, act_dead_q
            elif state_q == 3:
                st_n = 4 if cnt_q == 0 else 3
                cnt_n = (act_dead_q - 1) if cnt_q == 0 else (cnt_q - 1)
                ah_n, ad_n = act_high_q, act_dead_q
            else:
                if cnt_q == 0:
                    st_n, cnt_n, ah_n, ad_n = 1, eff_high - 1, eff_high, eff_dead
                else:
                    st_n, cnt_n, ah_n, ad_n = 4, cnt_q - 1, act_high_q, act_dead_q
            en_q, div_q, dead_q = en_n, div_n, dd_n
            state_q, cnt_q, act_high_q, act_dead_q = st_n, cnt_n, ah_n, ad_n
            phi1_q = 1 if st_n == 1 else 0
            phi2_q = 1 if st_n == 3 else 0
        c_parts.append(f"{state_q}:{phi1_q}:{phi2_q}:{cnt_q}")

    return {
        "JOHNSON": ",".join(j_parts),
        "CBCM": ",".join(c_parts),
        "SELREG": f"{0xA5}:0,{0xA5}:0,{0xA5}:{(0x1D << 8) | 0xA5}",
        "ADC": "0:1:0:5:5",
        "RFSEL": f"7:0,7:0,7:{0xA5}",
        "ADC_DR0005": "2:0:0:1:4:4",
        "CRYO": "0:1:1:0:0",
    }


def run_lean_proofs(lean_bin: str) -> tuple[list[str], float]:
    """Check all Lean 4 theorems and verify differential execution vectors."""
    t0 = time.perf_counter()
    theorems = audit_lean_source(LEAN_FILE)

    res = subprocess.run(
        [lean_bin, "--run", str(LEAN_FILE)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"Lean 4 proof verification failed (rc={res.returncode}):\n"
            f"{res.stdout}\n{res.stderr}"
        )

    emitted: dict[str, str] = {}
    for line in res.stdout.splitlines():
        parts = line.strip().split(" ", 1)
        if len(parts) == 2:
            emitted[parts[0]] = parts[1]

    expected = expected_reference_vectors()
    for key, exp_val in expected.items():
        got_val = emitted.get(key)
        if got_val != exp_val:
            raise AssertionError(
                f"Lean-vs-RTL differential vector mismatch on {key}:\n"
                f"  Lean 4  : {got_val!r}\n"
                f"  Expected: {exp_val!r}"
            )

    return theorems, time.perf_counter() - t0


def run_trng_lean_proofs(lean_bin: str) -> tuple[list[str], float]:
    """Audit and verify the Release A.4 NIST SP 800-90B TRNG Lean 4 proofs (`0 sorry`)."""
    t0 = time.perf_counter()
    theorems = audit_lean_source(TRNG_LEAN_FILE, EXPECTED_TRNG_LEAN_THEOREMS)
    res = subprocess.run(
        [lean_bin, str(TRNG_LEAN_FILE)],
        cwd=str(TRNG_LEAN_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"TRNG Lean 4 proof verification failed (rc={res.returncode}):\n"
            f"{res.stdout}\n{res.stderr}"
        )
    return theorems, time.perf_counter() - t0


def run_slot_b_lean_proofs(lean_bin: str) -> tuple[list[str], float]:
    """Audit and verify the Slot B (`Release B.0`) Lean 4 proofs (`0 sorry`, `0` axioms)."""
    t0 = time.perf_counter()
    theorems = audit_lean_source(SLOT_B_LEAN_FILE, EXPECTED_SLOT_B_LEAN_THEOREMS)
    res = subprocess.run(
        [lean_bin, str(SLOT_B_LEAN_FILE)],
        cwd=str(TRNG_LEAN_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"Slot B Lean 4 proof verification failed (rc={res.returncode}):\n"
            f"{res.stdout}\n{res.stderr}"
        )
    return theorems, time.perf_counter() - t0


def run_metrology_lean_proofs(lean_bin: str) -> tuple[list[str], float]:
    """Audit and verify the Metrology Estimator & Cancellation Lean 4 proofs (`0 sorry`)."""
    t0 = time.perf_counter()
    theorems = audit_lean_source(METROLOGY_LEAN_FILE, EXPECTED_METROLOGY_LEAN_THEOREMS)
    res = subprocess.run(
        [lean_bin, str(METROLOGY_LEAN_FILE)],
        cwd=str(TRNG_LEAN_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"Metrology Lean 4 proof verification failed (rc={res.returncode}):\n"
            f"{res.stdout}\n{res.stderr}"
        )
    return theorems, time.perf_counter() - t0


def run_injected_fault(
    fault: FaultSpec,
    *,
    yosys_bin: str,
    z3_bin: str,
) -> tuple[list[str], float]:
    """Mutate an isolated temporary copy of `fault.target_file` and return failing checks."""
    orig_path = fault.base_dir / fault.target_file
    src_text = orig_path.read_text(encoding="utf-8")
    if fault.original not in src_text:
        raise RuntimeError(
            f"Fault anchor {fault.original!r} not found in {orig_path}"
        )
    mutated_text = src_text.replace(fault.original, fault.mutated, 1)

    with tempfile.TemporaryDirectory(prefix=f"fault_{fault.name}_") as tmp_dir:
        mut_path = Path(tmp_dir) / fault.target_file
        mut_path.write_text(mutated_text, encoding="utf-8")
        verdicts, elapsed = run_smt_suite(
            SUITE_BY_NAME[fault.suite],
            yosys_bin=yosys_bin,
            z3_bin=z3_bin,
            source_overrides={fault.target_file: mut_path},
        )

    failing = [name for name, v in verdicts.items() if v != "unsat"]
    return failing, elapsed


def verify_all(
    *,
    inject_fault: str | None = None,
    run_negative_controls: bool = True,
    quiet: bool = False,
) -> int:
    t_start = time.perf_counter()
    tools = find_tools()
    missing_tools = [k for k, v in tools.items() if v is None]
    if missing_tools:
        print(
            f"ERROR: Missing required formal verification binaries: {', '.join(missing_tools)}",
            file=sys.stderr,
        )
        return 2

    lean_bin = tools["lean"]
    yosys_bin = tools["yosys"]
    z3_bin = tools["z3"]
    assert lean_bin and yosys_bin and z3_bin

    if inject_fault is not None:
        fault = FAULT_SPECS[inject_fault]
        failing, elapsed = run_injected_fault(fault, yosys_bin=yosys_bin, z3_bin=z3_bin)
        if failing:
            if not quiet:
                print(
                    f"[FAULT CAUGHT] {fault.name} ({fault.description}) -> "
                    f"Z3 counterexample (`sat`) on: {', '.join(failing)} ({elapsed:.3f}s)"
                )
            return 1
        print(
            f"ERROR: Injected fault {fault.name} escaped formal verification!",
            file=sys.stderr,
        )
        return 0

    with ThreadPoolExecutor(max_workers=8) as pool:
        lean_future = pool.submit(run_lean_proofs, lean_bin)
        trng_lean_future = pool.submit(run_trng_lean_proofs, lean_bin)
        slot_b_lean_future = pool.submit(run_slot_b_lean_proofs, lean_bin)
        metrology_lean_future = pool.submit(run_metrology_lean_proofs, lean_bin)
        smt_futures = {
            suite.name: pool.submit(
                run_smt_suite, suite, yosys_bin=yosys_bin, z3_bin=z3_bin
            )
            for suite in SMT_SUITES
        }
        patch_future = pool.submit(
            verify_a1_findings_and_patches, yosys_bin=yosys_bin, z3_bin=z3_bin
        )

        theorems, lean_dt = lean_future.result()
        trng_theorems, trng_lean_dt = trng_lean_future.result()
        slot_b_theorems, slot_b_lean_dt = slot_b_lean_future.result()
        metrology_theorems, metrology_lean_dt = metrology_lean_future.result()
        smt_results: list[tuple[SmtSuite, dict[str, str], float]] = []
        for suite in SMT_SUITES:
            verdicts, dt = smt_futures[suite.name].result()
            smt_results.append((suite, verdicts, dt))
        closed_hazards, patch_dt = patch_future.result()

    failed_checks: list[str] = []
    total_smt_checks = 0
    for suite, verdicts, dt in smt_results:
        total_smt_checks += len(verdicts)
        bad = [f"{suite.name}.{chk}={v}" for chk, v in verdicts.items() if v != "unsat"]
        failed_checks.extend(bad)
        if not quiet:
            print(
                f"[LAYER A | Yosys+Z3] {suite.name:24s}: "
                f"{len(verdicts):2d}/{len(suite.expected_checks):2d} unbounded proofs UNSAT ({dt:.3f}s)"
            )

    if failed_checks:
        print(f"FORMAL FAILURE: {', '.join(failed_checks)}", file=sys.stderr)
        return 1

    if not quiet:
        print(
            f"[LAYER B | Lean 4  ] SpineProofs.lean        : "
            f"{len(theorems)} theorems checked (0 sorry, 0 custom axioms) + "
            f"7-block vector cross-check OK ({lean_dt:.3f}s)"
        )
        print(
            f"[LAYER B | Lean 4  ] formal/lean (TRNG 90B)  : "
            f"{len(trng_theorems)} theorems checked (0 sorry, 0 custom axioms) "
            f"({trng_lean_dt:.3f}s)"
        )
        print(
            f"[LAYER B | Lean 4  ] formal/lean (Slot B B.0): "
            f"{len(slot_b_theorems)} theorems checked (0 sorry, 0 custom axioms) "
            f"({slot_b_lean_dt:.3f}s)"
        )
        print(
            f"[LAYER B | Lean 4  ] formal/lean (Metrology) : "
            f"{len(metrology_theorems)} theorems checked (0 sorry, 0 custom axioms) "
            f"({metrology_lean_dt:.3f}s)"
        )
        print(
            f"[A.1 FIX | PatchChk] {closed_hazards}/{closed_hazards} A.1 silicon hazards "
            f"reproduced (`sat`) & verified closed (`unsat`) under minimal RTL patches ({patch_dt:.3f}s)"
        )

    if run_negative_controls:
        t_neg = time.perf_counter()
        with ThreadPoolExecutor(max_workers=8) as pool:
            neg_futures = {
                name: pool.submit(
                    run_injected_fault, spec, yosys_bin=yosys_bin, z3_bin=z3_bin
                )
                for name, spec in FAULT_SPECS.items()
            }
            for name, spec in FAULT_SPECS.items():
                failing, _ = neg_futures[name].result()
                if spec.expected_failing_check not in failing:
                    print(
                        f"NEGATIVE CONTROL FAILURE: fault {name!r} did not trip "
                        f"{spec.expected_failing_check!r} (got {failing})",
                        file=sys.stderr,
                    )
                    return 1
        if not quiet:
            print(
                f"[NEG CTRL| Mutants ] {len(FAULT_SPECS)}/{len(FAULT_SPECS)} deliberate RTL "
                f"bugs caught by Z3 (`sat` counterexamples) ({time.perf_counter() - t_neg:.3f}s)"
            )

    total_dt = time.perf_counter() - t_start
    total_lean_theorems = (
        len(theorems)
        + len(trng_theorems)
        + len(slot_b_theorems)
        + len(metrology_theorems)
    )
    if not quiet:
        print(
            f"PASS: {total_smt_checks} Yosys+Z3 RTL proofs, {total_lean_theorems} Lean 4 theorems "
            f"({len(theorems)} spine + {len(trng_theorems)} TRNG 90B + "
            f"{len(slot_b_theorems)} Slot B + {len(metrology_theorems)} Metrology), "
            f"{closed_hazards} A.1 patch-closure proofs, and "
            f"{len(FAULT_SPECS) if run_negative_controls else 0} fault-injection controls "
            f"verified in {total_dt:.3f}s."
        )
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Lean 4 and Yosys+Z3 formal verification on the digital spine."
    )
    parser.add_argument(
        "--inject-fault",
        choices=tuple(FAULT_SPECS.keys()),
        default=None,
        help="Inject a deliberate RTL bug into a temporary copy and exit non-zero when caught.",
    )
    parser.add_argument(
        "--no-negative-controls",
        action="store_true",
        help="Skip the built-in fault-injection negative-control self-checks.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress per-layer summary lines on success.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    return verify_all(
        inject_fault=args.inject_fault,
        run_negative_controls=not args.no_negative_controls,
        quiet=args.quiet,
    )


if __name__ == "__main__":
    sys.exit(main())
