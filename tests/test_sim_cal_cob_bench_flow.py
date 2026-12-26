# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the independent ``ngspice`` + Keithley 2602B ``cal_cob`` bench simulator."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import sim_cal_cob_bench_flow as sim  # noqa: E402


class TestSimCalCobBenchFlow(unittest.TestCase):
    """End-to-end verification of the independent ngspice + 2602B bench flow simulation."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.results = sim.run_all_simulations()

    def test_keithley_2602b_range_specs(self) -> None:
        r_low_i = sim.pick_i_range(10.0e-12)
        self.assertEqual(r_low_i.name, "100 nA")
        self.assertAlmostEqual(r_low_i.measure_offset, 100.0e-12)
        self.assertAlmostEqual(r_low_i.noise_pp_1nplc, 5.0e-12)
        self.assertLess(r_low_i.noise_rms(5.0), r_low_i.noise_rms(1.0))

        r_low_v = sim.pick_v_range(0.0002)
        self.assertEqual(r_low_v.name, "100 mV")
        self.assertAlmostEqual(r_low_v.source_offset, 250.0e-6)
        self.assertAlmostEqual(r_low_v.measure_offset, 150.0e-6)

    def test_q1_step_accuracy_and_recommended_protocols(self) -> None:
        q1 = self.results["q1_accuracy_and_limits"]
        ng = q1["ngspice_baselines"]
        mc = q1["monte_carlo_pass_rates_pct"]

        # 100G @ 1 V without zeroing fails >90% of 2602B units; +/-10 V @ 5 NPLC passes >=99.5%
        self.assertAlmostEqual(ng["100g_1v_current_pa"], 10.0, delta=0.15)
        self.assertLess(mc["100g_1v_no_zero_tol_3p5pa"], 15.0)
        self.assertGreaterEqual(mc["100g_pm10v_5nplc_tol_15pct_recommended"], 99.5)
        self.assertGreaterEqual(mc["1g_pm5v_5nplc_tol_5pct_recommended"], 99.5)

        # True 2-wire short resistance exceeds 1.0 ohm (motherboard + cables + J1 + shunts)
        self.assertGreater(ng["short_2w_true_ohm"], 1.20)
        self.assertAlmostEqual(ng["short_4w_true_mohm"], 3.55, delta=0.25)
        self.assertEqual(mc["short_planned_200uv_5ma_2w250mohm"], 0.0)
        self.assertEqual(mc["short_recommended_pm50ma_pedestal_5nplc"], 100.0)

        # DAC offset clash at +/-200 uV clamps both polarities to -5 mA
        self.assertAlmostEqual(ng["short_plan_dac_clash_i_pos_ma"], -5.0, delta=0.20)
        self.assertAlmostEqual(ng["short_plan_dac_clash_i_neg_ma"], -5.0, delta=0.20)

        # Real BSS138 clamps at 5.0 mA at Vds=1V, Vgs=2.5V, whereas Vds=50mV stays linear
        self.assertGreater(ng["nmos_on_plan_vds1_5ma_clamp_ma"], 4.95)
        self.assertGreater(ng["nmos_on_rec_rdson_ohm"], 1.5)
        self.assertLess(ng["nmos_on_rec_rdson_ohm"], 8.0)

    def test_q2_kelvin_1k_dual_gnd_sense_error_under_half_percent(self) -> None:
        q2 = self.results["q2_kelvin_1k_dual_gnd"]
        star = q2["star_gnd"]
        local_tx = q2["local_smu_triax"]
        eb = q2["error_budget_star_gnd_pct"]

        self.assertLess(abs(star["r_1k_systematic_err_pct"]), 0.01)
        self.assertTrue(eb["within_0p5_pct_limit"])
        self.assertLess(eb["worst_case_linear_sum_pct"], 0.20)

        # Tying SENSE_LO locally at each smu_triax adds ~1.87 ohm FORCE_LO return drop:
        # < 0.5% on 1K, but > 1800 mohm on SHORT!
        self.assertLess(abs(local_tx["r_1k_systematic_err_pct"]), 0.30)
        self.assertGreater(local_tx["r_short_4w_measured_mohm"], 1500.0)

    def test_q3_operator_fault_matrix_detection_and_safety(self) -> None:
        faults = {c["scenario"]: c for c in self.results["q3_operator_faults"]}
        self.assertGreaterEqual(len(faults), 28)

        for name, case in faults.items():
            self.assertTrue(case["safe_current_and_voltage"], msg=f"unsafe fault case: {name}: {case}")

        # Missing S1 on SHORT is caught (and pedestal closes 0V-leak edge case); missing S1/S2 on 2-wire NMOS passes unless V_remote is checked
        self.assertTrue(faults["Missing S1 shunt in J3 SHORT"]["caught_by_recommended"])
        self.assertFalse(faults["Missing S1 shunt in J6 NMOS"]["caught_by_planned"])
        self.assertTrue(faults["Missing S1 shunt in J6 NMOS"]["caught_by_recommended"])
        self.assertFalse(faults["Missing S2 shunt in J6 NMOS"]["caught_by_planned"])
        self.assertTrue(faults["Missing S2 shunt in J6 NMOS"]["caught_by_recommended"])

        # Sideways F1-S1 shorts R2 (22 ohm): R_2w=1025.6 squeaks inside +/-2%, caught by R_2w - R_4w >= 40 ohm!
        self.assertFalse(faults["Sideways shunt shorting F1-S1 alongside J4 1K"]["caught_by_planned"])
        self.assertTrue(faults["Sideways shunt shorting F1-S1 alongside J4 1K"]["caught_by_recommended"])
        # Cable swap F1<->F2 caught on 100G+1G and NMOS, symmetric on 1K alone
        self.assertTrue(faults["F1/S1 <-> F2/S2 cables swapped (during 100G+1G)"]["caught_by_recommended"])
        self.assertFalse(faults["F1/S1 <-> F2/S2 cables swapped (during 1K alone)"]["caught_by_recommended"])
        self.assertTrue(faults["F1/S1 <-> F2/S2 cables swapped (during NMOS)"]["caught_by_recommended"])

    def test_q4_header_leakage_and_lid_settling(self) -> None:
        leak = self.results["q4_header_leakage"]
        self.assertLess(abs(float(leak[0]["err_f2_0v_pct"])), 1.0)
        # Contaminated header still leaks F1 -> J6 Pin 4 (Q1_D -> Q1 -> GND) even when F2 tracks F1!
        self.assertLess(float(leak[-1]["err_f2_tracking_pct"]), -10.0)

        tran = self.results["q4_lid_settling_tran"]
        by_t = {row["time_s"]: row for row in tran}
        self.assertGreater(abs(by_t[0.05]["rel_error_pct"]), abs(by_t[0.50]["rel_error_pct"]))
        self.assertLess(abs(by_t[1.00]["rel_error_pct"]), 2.0)
        self.assertLess(abs(by_t[2.00]["rel_error_pct"]), 1.0)

    def test_q5_time_budget_and_markdown_report(self) -> None:
        q5 = self.results["q5_time_budget"]
        self.assertLess(q5["machine_total_s"], 25.0)
        self.assertGreater(q5["operator_total_s"], 150.0)
        self.assertTrue(2.5 <= q5["total_per_board_dc_flow_min"] <= 5.0)

        md = sim.render_markdown_report(self.results)
        self.assertIn("Executive Summary", md)
        self.assertIn("100 GΩ", md)
        self.assertIn("Adaptive Surrogate Interval", md)
        self.assertFalse(math.isnan(q5["total_per_board_dc_flow_min"]))

    def test_q6_parallel_r1_r5_and_j1_riser(self) -> None:
        q6 = self.results["q6_parallel_r1_r5_and_riser"]
        par = q6["parallel_r1_r5_loading"]
        ris = q6["j1_riser_90mohm_and_leakage"]

        # R1 (100G) and R5 (1G) shift 1K by < 0.1 ppm and add +10 pA to NMOS I_off & +2.5 nA to NMOS I_G
        self.assertLess(abs(par["r_1k_shift_ppm"]), 0.2)
        self.assertAlmostEqual(par["nmos_ioff_r1_contribution_pa"], 10.0, delta=0.2)
        self.assertAlmostEqual(par["nmos_ig_at_2v5_with_r5_na"], 2.5, delta=0.05)

        # J1 riser (+90 mohm/pin) adds ~0 mohm to 4-wire SHORT & 4-wire 1K, +90 mohm to 2-wire NMOS
        self.assertLess(abs(ris["short_4w_shift_mohm"]), 0.02)
        self.assertLess(abs(ris["kelvin_1k_4w_shift_ppm"]), 0.5)
        self.assertAlmostEqual(ris["nmos_2w_rdson_shift_mohm"], 90.0, delta=5.0)
        self.assertLess(abs(ris["nmos_4w_s1_rdson_shift_mohm"]), 0.5)

    def test_q7_and_q8_campaign_averaging_drift_and_adaptive_wear(self) -> None:
        q7 = self.results["q7_campaign_10min_averaging"]
        self.assertLess(q7["optimal_total_min"], 10.0)
        curve = {row["integration_s"]: row for row in q7["allan_drift_vs_reversal"]}
        # Single-zero without reversal degrades at 60 s vs 5 s due to drift; ABBA reversal keeps improving!
        self.assertGreater(curve[60.0]["rms_single_zero_no_rev_pa"], curve[5.0]["rms_single_zero_no_rev_pa"])
        self.assertLess(curve[60.0]["rms_abba_reversal_pa"], curve[5.0]["rms_abba_reversal_pa"])
        self.assertLess(curve[60.0]["rms_abba_reversal_pa"], 0.05)

        q8 = self.results["q8_adaptive_campaign_and_wear"]
        for key in ("30_chips", "60_chips"):
            c = q8[key]
            self.assertTrue(c["exceeds_30_mate_rating_without_riser"])
            self.assertLessEqual(c["motherboard_j1_mates_with_riser_plus_2_direct"], 10)
            self.assertLess(c["cal_cob_share_of_campaign_pct"], 8.0)


if __name__ == "__main__":
    unittest.main()
