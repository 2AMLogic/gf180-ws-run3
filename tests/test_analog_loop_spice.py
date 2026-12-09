# SPDX-License-Identifier: Apache-2.0
"""CI-safe unit tests for Track 4 mixed-signal `ngspice` analog loop verification."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import run_analog_loop_spice_audit as spice_audit  # noqa: E402

SUMMARY_JSON = REPO_ROOT / "docs" / "verification" / "analog_loop_spice_summary.json"
SIGNOFF_MD = REPO_ROOT / "docs" / "analog-and-gls-signoff.md"


class AnalogLoopHelperUnitTests(unittest.TestCase):
    """Tool-independent unit tests for analytical spiral RLC, SPICE patching, and waveform helpers."""

    def test_selftest_helper_and_cli_exit_zero(self) -> None:
        rep = spice_audit.run_selftest()
        self.assertTrue(rep["pass"])
        self.assertGreater(rep["l1_base_l_diff_nh"], 3.5)
        self.assertLess(rep["l1_base_l_diff_nh"], 4.5)

        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "run_analog_loop_spice_audit.py"), "--selftest"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["pass"])

    def test_spiral_geometries_follow_physical_inductance_ordering(self) -> None:
        l1 = spice_audit.compute_planar_spiral_rlc(spice_audit.SPIRAL_GEOMETRIES["rf_lc_l1_base"])
        l8 = spice_audit.compute_planar_spiral_rlc(spice_audit.SPIRAL_GEOMETRIES["rf_lc_l8_sym_din180"])
        l10 = spice_audit.compute_planar_spiral_rlc(spice_audit.SPIRAL_GEOMETRIES["rf_lc_l10_pgs"])
        # Larger d_in 4.5-turn spiral (l10_pgs, d_in=120 um) must exceed l1_base (d_in=80 um) and 3-turn l8
        self.assertGreater(l10["l_diff_nh"], l1["l_diff_nh"])
        self.assertGreater(l1["l_diff_nh"], l8["l_diff_nh"])
        # Patterned ground shield increases oxide capacitance vs unshielded l1_base
        self.assertGreater(l10["c_ox_half_ff"], l1["c_ox_half_ff"])

    def test_extract_and_patch_lc_subckt_asbuilt_and_remedied(self) -> None:
        synthetic_spice = """* Synthetic RF block
.subckt dummy a b
R1 a b 1k
.ends
.subckt rf_lc_l1_base en cal_en div_out vdd vss
Rl_a tank_p vdd tm11k l=15u w=15u
Rl_b tank_n vdd tm11k l=15u w=15u
Xmbuf_p osc_buf tank_p vdd vdd pfet_03v3 w=4u l=0.28u
Xmbuf_n osc_buf tank_p vss vss nfet_03v3 w=2u l=0.28u
Xdiv32 osc_buf div_out vdd vss rf_div32_cell
.ends
"""
        lc_sub = spice_audit.extract_subckt(synthetic_spice, "rf_lc_l1_base")
        rlc = spice_audit.compute_planar_spiral_rlc(spice_audit.SPIRAL_GEOMETRIES["rf_lc_l1_base"])

        asbuilt = spice_audit.patch_lc_subckt_with_spiral(lc_sub, rlc, 15, apply_ac_prescaler_fix=False)
        self.assertIn("K_ab Ll_a Ll_b", asbuilt)
        self.assertNotIn("Xc_ac", asbuilt)

        remedied = spice_audit.patch_lc_subckt_with_spiral(lc_sub, rlc, 15, apply_ac_prescaler_fix=True)
        self.assertIn("Xc_ac tank_p buf_in cap_mim_2f0_m4m5_noshield", remedied)
        self.assertIn("XR_fb osc_pre buf_in vss ppolyf_u_1k", remedied)
        self.assertIn("osc_pre buf_in", remedied)

    def test_measure_rising_freq_accuracy_and_dc_flatline_zero(self) -> None:
        ts = [i * 5e-12 for i in range(2000)]
        flat = [1.53 for _ in ts]
        self.assertEqual(spice_audit.measure_rising_freq(ts, flat, 1.65), (0.0, 0))

        sine_1p4g = [1.65 + 1.5 * math.sin(2.0 * math.pi * 1.4e9 * t) for t in ts]
        freq, crossings = spice_audit.measure_rising_freq(ts, sine_1p4g, 1.65)
        self.assertGreaterEqual(crossings, 13)
        self.assertLess(abs(freq - 1.4e9) / 1.4e9, 1e-3)

    def test_host_path_guard_rejects_leaked_paths(self) -> None:
        spice_audit.assert_no_host_paths('{"clean": true}')
        with self.assertRaises(ValueError):
            spice_audit.assert_no_host_paths('{"leaked": "/' + 'Users/someone/file"}')
        with self.assertRaises(ValueError):
            spice_audit.assert_no_host_paths('{"leaked": "/' + 'home/runner/file"}')


class AnalogLoopCommittedSummaryTests(unittest.TestCase):
    """Validate the committed path-redacted `ngspice` audit summary and signoff documentation."""

    def test_committed_spice_summary_schema_metrics_and_hygiene(self) -> None:
        self.assertTrue(SUMMARY_JSON.is_file(), f"Missing {SUMMARY_JSON}")
        raw = SUMMARY_JSON.read_text(encoding="utf-8")
        spice_audit.assert_no_host_paths(raw)
        data = json.loads(raw)

        self.assertEqual(data["audit"], "mixed_signal_ngspice_virtual_silicon_loops")
        self.assertTrue(data["asbuilt_defect_free"])
        self.assertTrue(data["audit_and_remedy_verification_pass"])

        # Check 2.1: Post-fix as-built & remedied LC VCO tank startup, negative cal shift, and /2../32 toggle
        c21 = data["check_2_1_lc_vco_and_div2"]
        self.assertTrue(c21["asbuilt_all_tanks_start_and_shift_negative"])
        self.assertTrue(c21["asbuilt_all_rated_dividers_pass"])
        defect = c21["silicon_defect_discovered"]
        self.assertEqual(defect["defect_id"], "RF-CHAR-DIV2-TSPC-001")
        self.assertFalse(defect["asbuilt_divider_0hz_confirmed"])
        self.assertTrue(defect["remedy_verified_across_all_corners"])

        for cell_name in ("rf_lc_l1_base", "rf_lc_l8_sym_din180", "rf_lc_l10_pgs"):
            cell = c21["cells"][cell_name]
            for corner in ("tt_3v3_25C", "ff_3v6_n40C", "ss_3v0_125C"):
                asb = cell["asbuilt"][corner]
                rem = cell["remedied"][corner]
                self.assertLess(asb["delta_f_cal_mhz"], -50.0)
                self.assertTrue(asb["cal0"]["div2_toggled"])
                self.assertTrue(asb["cal1"]["div2_toggled"])
                self.assertTrue(asb["cal0"]["div32_toggled"])
                self.assertTrue(asb["cal1"]["div32_toggled"])
                self.assertGreater(asb["cal0"]["f_div32_mhz"], 50.0)
                self.assertGreater(asb["cal1"]["f_div32_mhz"], 50.0)
                self.assertTrue(rem["cal0"]["div2_toggled"])
                self.assertTrue(rem["cal1"]["div2_toggled"])
                self.assertTrue(rem["cal0"]["div32_toggled"])
                self.assertTrue(rem["cal1"]["div32_toggled"])
                self.assertGreater(rem["cal0"]["f_div32_mhz"], 50.0)
                self.assertGreater(rem["cal1"]["f_div32_mhz"], 50.0)

        # Check 2.2: current_adc_macro 3-corner closed-loop transient
        c22 = data["check_2_2_current_adc_closed_loop"]
        self.assertTrue(c22["pass"])
        for corner in ("tt_3v3_25C", "ss_3v0_125C", "ff_3v6_n40C"):
            crep = c22["corners"][corner]
            self.assertTrue(crep["pass"], f"Check 2.2 failed on {corner}: {crep}")
            self.assertTrue(crep["monotonic_across_decades"])
            self.assertGreaterEqual(crep["r2_decade_ratio_100nA_vs_10nA"], 7.5)
            self.assertLessEqual(crep["r2_decade_ratio_100nA_vs_10nA"], 12.5)
            self.assertGreaterEqual(crep["r2_decade_ratio_1uA_vs_100nA"], 7.0)
            self.assertLessEqual(crep["r2_decade_ratio_1uA_vs_100nA"], 12.5)

        # Check 2.3: 4-wire Kelvin transmission gates & 133-switch CAL-OPEN cancellation
        c23 = data["check_2_3_kelvin_transmission_gates"]
        self.assertTrue(c23["rated_rail_to_rail_zero_dead_zone_pass"])
        for leak_corner in ("tt_5v0_25C", "ss_4v5_125C"):
            lrep = c23["off_leakage_133_switches"][leak_corner]
            self.assertEqual(lrep["unselected_parallel_switches"], 133)
            self.assertGreater(lrep["cal_open_cancellation_factor_x"], 50.0)
            self.assertLess(lrep["worst_cal_open_residual_pa"], 25.0)

    def test_signoff_report_documents_defect_and_has_zero_host_paths(self) -> None:
        self.assertTrue(SIGNOFF_MD.is_file(), f"Missing {SIGNOFF_MD}")
        md = SIGNOFF_MD.read_text(encoding="utf-8")
        spice_audit.assert_no_host_paths(md)
        self.assertIn("RF-CHAR-DIV2-TSPC-001", md)
        self.assertIn("rf_div2_stage", md)
        self.assertIn("create_ndr", md)
        self.assertIn("assign_ndr", md)


class OptionalLiveNgspiceSmokeTest(unittest.TestCase):
    """Sub-second device-free `ngspice` RC smoke test when `ngspice` is installed on the host."""

    def test_ngspice_batch_rc_transient_if_installed(self) -> None:
        try:
            ngspice_bin = spice_audit.find_tool("ngspice")
        except FileNotFoundError:
            raise unittest.SkipTest("ngspice binary not installed on this runner")

        with tempfile.TemporaryDirectory(prefix="ngspice_smoke_") as tmp:
            tdir = Path(tmp)
            cir = tdir / "rc.cir"
            dat = tdir / "rc.dat"
            cir.write_text(
                f"""* Fast PDK-free RC step smoke test
V1 in 0 PULSE(0 3.3 0 10p 10p 5n 10n)
R1 in out 1k
C1 out 0 1p
.control
tran 50p 6n
wrdata {dat} v(out)
quit
.endc
.end
""",
                encoding="utf-8",
            )
            proc = subprocess.run([ngspice_bin, "-b", str(cir)], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(dat.is_file())
            rows = [ [float(x) for x in ln.split()] for ln in dat.read_text(encoding="utf-8").splitlines() if ln.strip() ]
            peak_v = max(r[1] for r in rows)
            self.assertGreater(peak_v, 3.2)


if __name__ == "__main__":
    unittest.main()
