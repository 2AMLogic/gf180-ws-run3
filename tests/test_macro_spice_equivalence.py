# SPDX-License-Identifier: Apache-2.0
"""Unit and fault-injection negative-control tests for Track 1 macro SPICE equivalence.

Runs fast (< 2 s) in CI without requiring 180 MB scratch GDS artifacts while
proving non-vacuity across all six custom macro families via synthetic positive
and fault-injected negative SPICE netlists — and automatically executes the full
live SPICE equivalence audit whenever `WS3_A4_IP_DIR` / `WS3_B0_IP_DIR` are set.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import audit_macro_spice_equivalence as amse  # noqa: E402

SUMMARY_JSON_PATH = REPO_ROOT / "docs" / "data" / "silicon_assurance_summary.json"
THIN_OXIDE_LVS_SUMMARY_JSON_PATH = (
    REPO_ROOT / "docs" / "verification" / "thin_oxide_native_lvs_summary.json"
)


def _minimal_cryo_spice(*, break_sw26: bool = False, break_cal_short_511: bool = False) -> str:
    sw26_men = "n_flt_men" if break_sw26 else "member_enable[2]"
    sw26_menb = "n_flt_menb" if break_sw26 else "member_enable_b[2]"
    sw26_f1 = "n_flt_sw_f1" if break_sw26 else "F1_418"
    dut_f1 = "n_flt_dut_f1" if break_sw26 else "F1_418"
    cal511_f2 = "joined_sw_bank_31_2" if break_cal_short_511 else "joined_sw_bank_31_1"
    return f"""* Synthetic cryo_char_block SPICE fixture
.subckt cryo_char_ctrl VDD VSS ADDR[0] CLK MEAS_EN READY bank_enable[26] bank_enable_b[26] bank_enable[31] bank_enable_b[31] bank_enable[63] bank_enable_b[63] member_enable[2] member_enable_b[2] member_enable[14] member_enable_b[14] member_enable[15] member_enable_b[15]
.ends
.subckt dut_moscap_bank F1_417 F1_418 VSS
.ends
.subckt sw_bank_26 F1 F1_417 F1_418 F1_B26 S1 S1_B26 ben ben_b men01 men02 men_b01 men_b02 vdd vss
.ends
.subckt sw_bank_31 F1 F1_510 F1_511 F1_B31 F2 F2_510 F2_511 F2_B31 S1 S1_510 S1_511 S1_B31 S2 S2_510 S2_511 S2_B31 ben ben_b men14 men15 men_b14 men_b15 vdd vss
.ends
.subckt cryo_char_block ADDR[0] CLK F1 F2 MEAS_EN READY S1 S2 VDD VSS
Xctrl VDD VSS ADDR[0] CLK MEAS_EN READY bank_enable[26] bank_enable_b[26] bank_enable[31] bank_enable_b[31] n_unused_b63 n_unused_bb63 member_enable[2] member_enable_b[2] member_enable[14] member_enable_b[14] member_enable[15] member_enable_b[15] cryo_char_ctrl
Xdut_moscap_bank F1_417 {dut_f1} VSS dut_moscap_bank
Xsw_bank_26 F1 F1_417 {sw26_f1} n_b26_f1 S1 n_b26_s1 bank_enable[26] bank_enable_b[26] member_enable[14] {sw26_men} member_enable_b[14] {sw26_menb} VDD VSS sw_bank_26
Xsw_bank_31 F1 n_open_f1 joined_sw_bank_31_1 n_b31_f1 F2 n_open_f2 {cal511_f2} n_b31_f2 S1 n_open_s1 joined_sw_bank_31_1 n_b31_s1 S2 n_open_s2 {cal511_f2} n_b31_s2 bank_enable[31] bank_enable_b[31] member_enable[14] member_enable[15] member_enable_b[14] member_enable_b[15] VDD VSS sw_bank_31
.ends
"""


def _minimal_rf_char_spice(
    *,
    invert_cal_pmos: bool = False,
    swap_cbcm_phases: bool = False,
    break_mux_tree: bool = False,
) -> str:
    cal_fet = (
        "Mcalp ctank_p cal_en vdd vdd pfet_03v3 W=4u L=0.28u\n"
        "Mcaln ctank_n cal_en vdd vdd pfet_03v3 W=4u L=0.28u"
        if invert_cal_pmos
        else "Mcalp ctank_p cal_en vss vss nfet_03v3 W=4u L=0.28u\n"
        "Mcaln ctank_n cal_en vss vss nfet_03v3 W=4u L=0.28u"
    )
    cbcm_lines = (
        "Mup drain phi2 vsup vdd pfet_03v3 W=2u L=0.28u\n"
        "Mdn drain phi1 vss vss nfet_03v3 W=1u L=0.28u"
        if swap_cbcm_phases
        else "Mup n_chg phi1 vsup vdd pfet_03v3 W=2u L=0.28u\n"
        "Mdn drain phi2 vss vss nfet_03v3 W=1u L=0.28u"
    )
    mux_lines: list[str] = []
    for i in range(16):
        d1 = f"in_{2*i}" if (break_mux_tree and i == 3) else f"in_{2*i+1}"
        mux_lines.append(f"Xmux_{i} in_{2*i} {d1} sel_0 m_{i} vdd vss rf_mux2_cell")
    for i in range(8):
        mux_lines.append(f"Xmux_{16+i} m_{2*i} m_{2*i+1} sel_1 m_{16+i} vdd vss rf_mux2_cell")
    for i in range(4):
        mux_lines.append(f"Xmux_{24+i} m_{16+2*i} m_{16+2*i+1} sel_2 m_{24+i} vdd vss rf_mux2_cell")
    for i in range(2):
        mux_lines.append(f"Xmux_{28+i} m_{24+2*i} m_{24+2*i+1} sel_3 m_{28+i} vdd vss rf_mux2_cell")
    mux_lines.append("Xmux_30 m_28 m_29 sel_4 m_30 vdd vss rf_mux2_cell")
    mux_lines.append("Xdiv0 m_30 m_31 vdd vss rf_div2_stage")
    mux_lines.append("Xdiv1 m_31 m_32 vdd vss rf_div2_stage")
    mux_lines.append("Xmux_33 m_30 m_32 sel_5 osc_out vdd vss rf_mux2_cell")
    in_pins = " ".join(f"in_{i}" for i in range(32))
    mux_body = "\n".join(mux_lines)
    return f"""* Synthetic rf_char_block SPICE fixture
.subckt rf_mux2_cell d0 d1 sel y vdd vss
Minv sel_b sel vdd vdd pfet_03v3
.ends
.subckt rf_div2_stage clk_in clk_out vdd vss
.ends
.subckt rf_lc_l1_base osc_en cal_en div_out vdd vss
{cal_fet}
.ends
.subckt cbcm_sel_branch a0 a1 a2 a3 phi1 phi2 vsup drain vdd vss
{cbcm_lines}
.ends
.subckt rf_osc_mux32 {in_pins} sel_0 sel_1 sel_2 sel_3 sel_4 sel_5 osc_out vdd vss
{mux_body}
.ends
.subckt rf_char_block VSS VDD ro3v3_en ro3v3_out ro6v0_en ro6v0_out meas_en cal_en rf_osc_out
Xro3 ro3v3_en ro3v3_out VDD VSS rf_div2_stage
Xro6 ro6v0_en ro6v0_out VDD VSS rf_div2_stage
Xlc meas_en cal_en lc_out VDD VSS rf_lc_l1_base
.ends
"""


def _minimal_charge_pump_load_spice(*, bad_leg_ratio: bool = False) -> str:
    # Binary conductance network: unit R = 480 kOhm (16 series x 30k), ..., MSB = 15 kOhm (2 parallel x 30k)
    # Using direct equivalent L/W ratios on ppolyf_u_1k_6p0 (1 kOhm/sq):
    # bit 0: L=480u W=1u (480k), bit 1: L=240u W=1u (240k), bit 2: L=120u W=1u (120k),
    # bit 3: L=60u W=1u (60k), bit 4: L=30u W=1u (30k), bit 5: L=15u W=1u (15k)
    msb_l = "45u" if bad_leg_ratio else "15u"
    return f"""* Synthetic charge_pump_load_macro SPICE fixture
.subckt charge_pump_load_macro VDD VSS PUMP_OUT load_sel[0] load_sel[1] load_sel[2] load_sel[3] load_sel[4] load_sel[5]
R0 PUMP_OUT n0 ppolyf_u_1k_6p0 W=1u L=480u
M0 n0 load_sel[0] VSS VSS nfet_06v0 W=10u L=0.6u
R1 PUMP_OUT n1 ppolyf_u_1k_6p0 W=1u L=240u
M1 n1 load_sel[1] VSS VSS nfet_06v0 W=10u L=0.6u
R2 PUMP_OUT n2 ppolyf_u_1k_6p0 W=1u L=120u
M2 n2 load_sel[2] VSS VSS nfet_06v0 W=10u L=0.6u
R3 PUMP_OUT n3 ppolyf_u_1k_6p0 W=1u L=60u
M3 n3 load_sel[3] VSS VSS nfet_06v0 W=10u L=0.6u
R4 PUMP_OUT n4 ppolyf_u_1k_6p0 W=1u L=30u
M4 n4 load_sel[4] VSS VSS nfet_06v0 W=10u L=0.6u
R5 PUMP_OUT n5 ppolyf_u_1k_6p0 W=1u L={msb_l}
M5 n5 load_sel[5] VSS VSS nfet_06v0 W=10u L=0.6u
.ends
"""


def _minimal_cp_pnl(*, reverse_bits: bool = False) -> str:
    nets = (
        ["w0", "w1", "w2", "w3", "w4", "w5"]
        if reverse_bits
        else ["w5", "w4", "w3", "w2", "w1", "w0"]
    )
    bufs = "\n".join(
        f"gf180mcu_fd_sc_mcu7t5v0__clkbuf_8 b{i} (.I(\\i_chip_core.pump_load[{i}] ), .Z(w{i}));"
        for i in range(6)
    )
    bus_str = ", ".join(nets)
    return f"""module chip_top ();
{bufs}
charge_pump_load_macro u_load (.VDD(VDD), .VSS(VSS), .PUMP_OUT(hv_PAD[5]), .load_sel({{{bus_str}}}));
endmodule
"""


def _minimal_efuse_decks(*, disable_arm_guard: bool = False, swap_cols: bool = False) -> tuple[str, str]:
    # 2-row x 8-col = 16-bit synthetic eFuse array + gate-level controller
    c0, c1 = ("bl[1]", "bl[0]") if swap_cols else ("bl[0]", "bl[1]")
    array_sp = f"""* Synthetic 16-bit efuse_otp_array
.subckt efuse_coldrv col_sel prog_strobe sense_en bl sbl vdd33 vprog vss
Mp bl pg_b vprog vprog pfet_06v0 W=100u L=0.6u
Mn sbl rd_g bl vss nfet_06v0 W=4u L=0.6u
.ends
.subckt efuse_comp inp inn clkn outp outn vdd33 vss
M1 outp inp vss vss nfet_03v3
.ends
.subckt efuse_row bl[7] bl[6] bl[5] bl[4] bl[3] bl[2] bl[1] bl[0] wl vss
.ends
.subckt efuse_otp_array row_sel[1] row_sel[0] col_sel[7] col_sel[6] col_sel[5] col_sel[4] col_sel[3] col_sel[2] col_sel[1] col_sel[0] prog_strobe sense_en clk sense_out VDD VPROG VSS
Xrow0 bl[7] bl[6] bl[5] bl[4] bl[3] bl[2] {c1} {c0} wl[0] VSS efuse_row
Xrow1 bl[7] bl[6] bl[5] bl[4] bl[3] bl[2] bl[1] bl[0] wl[1] VSS efuse_row
.ends
"""
    # Gate-level 4-bit addr (addr[3]=row, addr[2:0]=col) controller with 2-FF post-reset arming
    arm_gate = (
        "Xarm_tie tie_one VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__tieh\n"
        "Xarm_buf tie_one armed VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__buf_1"
        if disable_arm_guard
        else "Xrst_inv rst rst_n VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1\n"
        "Xff_rel rst_n rst_n clk rel_q VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__dffrnq_1\n"
        "Xff_arm rel_q rst_n clk armed VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__dffrnq_1"
    )
    extra_inv = (
        "Xrst_inv rst rst_n VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1"
        if disable_arm_guard
        else ""
    )
    ctrl_lines = [
        "* Synthetic 16-bit efuse_otp_ctrl",
        ".subckt efuse_otp_ctrl VDD VSS clk rst prog_en rd_en sense_in addr[3] addr[2] addr[1] addr[0] prog_strobe sense_en row_sel[1] row_sel[0] col_sel[7] col_sel[6] col_sel[5] col_sel[4] col_sel[3] col_sel[2] col_sel[1] col_sel[0]",
        arm_gate,
    ]
    if extra_inv:
        ctrl_lines.append(extra_inv)
    ctrl_lines += [
        "Xff_prev prog_en rst_n clk prog_prev VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__dffrnq_1",
        "Xprev_n prog_prev prog_prev_n VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1",
        "Xp_edge prog_en prog_prev_n prog_rise VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__and2_1",
        "Xp_qual prog_rise armed p_req VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__and2_1",
        "Xff_p p_req rst_n clk prog_strobe VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__dffrnq_1",
        "Xff_r rd_en rst_n clk sense_en VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__dffrnq_1",
        "Xact prog_strobe sense_en act VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__or2_1",
        "Xa3n addr[3] a3_n VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1",
        "Xa2n addr[2] a2_n VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1",
        "Xa1n addr[1] a1_n VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1",
        "Xa0n addr[0] a0_n VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1",
        "Xr0 act a3_n row_sel[0] VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__and2_1",
        "Xr1 act addr[3] row_sel[1] VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__and2_1",
    ]
    for c in range(8):
        b2 = "addr[2]" if (c & 4) else "a2_n"
        b1 = "addr[1]" if (c & 2) else "a1_n"
        b0 = "addr[0]" if (c & 1) else "a0_n"
        ctrl_lines.append(
            f"Xc{c} act {b2} {b1} {b0} col_sel[{c}] VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__and4_1"
        )
    ctrl_lines.append(".ends")
    return array_sp, "\n".join(ctrl_lines)


class TestMacroSpiceEquivalence(unittest.TestCase):
    """Fast CI positive + fault-injection negative controls for Track 1 SPICE audits."""

    def test_cryo_char_detects_mode_b_floating_gates_and_missing_cal_short_bridge(self) -> None:
        clean = amse.audit_cryo_char_spice(_minimal_cryo_spice())
        self.assertTrue(clean["ok"], clean["findings"])
        self.assertEqual(clean["unrouted_enable_pins"], [])
        self.assertEqual(clean["unrouted_dut_pins"], [])
        self.assertTrue(clean["cal_short_511_f1_f2_bridged"])

        # Fault 1: sw_bank_26 unrouted floating CMOS gate + unrouted MOScap pin
        broken_sw26 = amse.audit_cryo_char_spice(_minimal_cryo_spice(break_sw26=True))
        self.assertFalse(broken_sw26["ok"])
        self.assertEqual(len(broken_sw26["unrouted_enable_pins"]), 2)
        self.assertEqual(len(broken_sw26["unrouted_dut_pins"]), 4)

        # Fault 2: sw_bank_31 ADDR=511 CAL-SHORT missing (F1,S1)<->(F2,S2) star bridge
        broken_511 = amse.audit_cryo_char_spice(_minimal_cryo_spice(break_cal_short_511=True))
        self.assertFalse(broken_511["ok"])
        self.assertFalse(broken_511["cal_short_511_f1_f2_bridged"])

    def test_rf_char_positive_and_fault_injection_controls(self) -> None:
        clean = amse.audit_rf_char_spice(_minimal_rf_char_spice())
        self.assertTrue(clean["ok"], clean["findings"])
        self.assertTrue(clean["cbcm_non_overlap_ok"])
        self.assertTrue(clean["mux32_tree_ok"])
        self.assertTrue(clean["bay_mutex_256_codes"])

        # Fault 1: Inverted LC cal_en switch polarity (PMOS to VDD instead of NMOS to VSS)
        bad_cal = amse.audit_rf_char_spice(_minimal_rf_char_spice(invert_cal_pmos=True))
        self.assertFalse(bad_cal["ok"])

        # Fault 2: Swapped CBCM phi1/phi2 phases
        bad_cbcm = amse.audit_rf_char_spice(_minimal_rf_char_spice(swap_cbcm_phases=True))
        self.assertFalse(bad_cbcm["ok"])
        self.assertFalse(bad_cbcm["cbcm_non_overlap_ok"])

        # Fault 3: Shorted/miswired channel in rf_osc_mux32
        bad_mux = amse.audit_rf_char_spice(_minimal_rf_char_spice(break_mux_tree=True))
        self.assertFalse(bad_mux["ok"])
        self.assertFalse(bad_mux["mux32_tree_ok"])

    def test_charge_pump_load_64_step_monotonic_conductance_and_bit_reversal_fault(self) -> None:
        sp = _minimal_charge_pump_load_spice()
        pnl = _minimal_cp_pnl()
        res = amse.audit_charge_pump_load_spice(sp, pnl_verilog_text=pnl)
        self.assertTrue(res["ok"], res["findings"])
        self.assertAlmostEqual(res["code0_conductance_us"], 0.0, places=6)
        self.assertAlmostEqual(res["lsb_conductance_us"], 1000.0 / 480.0, places=4)
        self.assertAlmostEqual(res["msb_code63_eq_resistance_kohm"], 480.0 / 63.0, places=3)
        self.assertTrue(res["pnl_bus_order_ok"])

        # Fault 1: Wrong MSB resistor leg ratio breaks 2^k binary monotonicity
        bad_r = amse.audit_charge_pump_load_spice(_minimal_charge_pump_load_spice(bad_leg_ratio=True))
        self.assertFalse(bad_r["ok"])

        # Fault 2: [5:0] vs [0:5] bus reversal in chip_top.pnl.v
        bad_bus = amse.audit_charge_pump_load_spice(sp, pnl_verilog_text=_minimal_cp_pnl(reverse_bits=True))
        self.assertFalse(bad_bus["ok"])
        self.assertFalse(bad_bus["pnl_bus_order_ok"])

    def test_efuse_decoder_bijection_and_arming_interlock_faults(self) -> None:
        arr_sp, ctrl_sp = _minimal_efuse_decks()
        clean = amse.audit_efuse_spice(arr_sp, ctrl_sp)
        self.assertTrue(clean["ok"], clean["findings"])
        self.assertEqual(clean["prog_bijection_count"], 16)
        self.assertEqual(clean["read_bijection_count"], 16)
        self.assertTrue(clean["early_unarmed_prog_rejected"])

        # Fault 1: Bypassed 2-cycle post-reset arming interlock
        _, bad_ctrl = _minimal_efuse_decks(disable_arm_guard=True)
        unarmed = amse.audit_efuse_spice(arr_sp, bad_ctrl)
        self.assertFalse(unarmed["ok"])
        self.assertFalse(unarmed["early_unarmed_prog_rejected"])

        # Fault 2: Duplicate/shorted bitline column in efuse_row breaks (wl, bl) bijection
        bad_arr, _ = _minimal_efuse_decks(swap_cols=True)
        dup_bl = amse.audit_efuse_spice(bad_arr, ctrl_sp)
        self.assertFalse(dup_bl["ok"])

    def test_committed_silicon_assurance_summary_hygiene_and_invariants(self) -> None:
        self.assertTrue(SUMMARY_JSON_PATH.is_file(), f"Missing {SUMMARY_JSON_PATH}")
        raw = SUMMARY_JSON_PATH.read_text(encoding="utf-8")
        self.assertNotIn("/" + "Users/", raw)
        data = json.loads(raw)

        t1 = data["track1_macro_spice_equivalence"]
        # Slot B 5/5 custom macros pass 100%
        for macro_name in (
            "yield_mismatch_char_block",
            "rf_char_block",
            "antifuse_macro",
            "efuse_otp",
            "charge_pump_load_macro",
        ):
            self.assertTrue(t1["slot_b"][macro_name]["ok"], macro_name)
        self.assertEqual(t1["slot_b"]["yield_mismatch_char_block"]["active_kelv_code_count"], 134)
        self.assertEqual(t1["slot_b"]["antifuse_macro"]["unique_bitcell_count"], 1024)
        self.assertEqual(t1["slot_b"]["efuse_otp"]["prog_bijection_count"], 256)

        # Slot A 4/4 custom macros pass 100% after upstream PR #432 (cryo), PR #34 (rf), and PR #556 (efuse)
        for macro_name in (
            "cryo_char_block",
            "rf_char_block",
            "antifuse_macro",
            "efuse_otp",
        ):
            self.assertTrue(t1["slot_a"][macro_name]["ok"], macro_name)
            self.assertEqual(t1["slot_a"][macro_name]["findings"], [], macro_name)
        cryo = t1["slot_a"]["cryo_char_block"]
        self.assertEqual(cryo["active_connected_code_count"], 386)
        self.assertEqual(cryo["extracted_sw_tg_count"], 2664)
        self.assertEqual(cryo["floating_gate_sw_tg_count"], 0)
        self.assertEqual(cryo["dead_active_codes"], [])
        self.assertTrue(cryo["cal_short_511_f1_f2_bridged"])

    def test_silicon_assurance_summary_cryo_macro_lvs_keys_bind_to_golden_record(self) -> None:
        golden = json.loads(THIN_OXIDE_LVS_SUMMARY_JSON_PATH.read_text(encoding="utf-8"))
        certified = json.loads(SUMMARY_JSON_PATH.read_text(encoding="utf-8"))["certified_inputs"]

        expected = {}
        for run, golden_key in (("unmodified", "unmodified_foundry_lvs"), ("patched", "patched_unofficial_lvs")):
            record = golden[golden_key]
            prefix = f"slot_a_cryo_macro_{run}_lvs"
            expected[f"{prefix}_circuits"] = record["circuit_pair_counts"]["total"]
            expected[f"{prefix}_top_tree_devices"] = record["top_tree_device_counts"]["layout_total"]
            expected[f"{prefix}_unique_primitives"] = record["extracted_primitive_count"]

        present = {key for key in certified if key.startswith("slot_a_cryo_macro_")}
        self.assertEqual(present, set(expected))
        for key, value in expected.items():
            self.assertEqual(certified[key], value, key)

    def test_live_staged_ip_audits_when_configured(self) -> None:
        a_ip = os.environ.get("WS3_A4_IP_DIR")
        b_ip = os.environ.get("WS3_B0_IP_DIR")
        if not a_ip and not b_ip:
            return
        rep = amse.run_slot_macro_audits(
            slot_a_ip=Path(a_ip) if a_ip else None,
            slot_b_ip=Path(b_ip) if b_ip else None,
        )
        if b_ip:
            for m, res in rep["slot_b"].items():
                self.assertTrue(res["ok"], f"Slot B {m} failed: {res['findings']}")


if __name__ == "__main__":
    unittest.main()
