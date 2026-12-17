# SPDX-License-Identifier: Apache-2.0
"""Regression tests for Track 6 pre-fab COB mating, Hi-Z/cold-COB, and JLCPCB CPL audit."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "host/src"))

import audit_board_prefab_safety as prefab  # noqa: E402


class TestBoardPrefabSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = prefab.run_full_prefab_audit(REPO_ROOT, strict_pending_pcb=True)

    def test_overall_prefab_audit_passes_with_zero_blocking_errors(self) -> None:
        self.assertTrue(self.report.passed, msg=f"Pre-fab findings: {self.report.findings}")
        self.assertEqual(self.report.findings, [])

    def test_cob_3d_mating_bijection_and_z_stack_clearance(self) -> None:
        m = self.report.mating_summary
        self.assertTrue(m["upstream_sha256_verified"])
        self.assertEqual(m["bond_pads_checked"], 74)
        self.assertEqual(m["net_mismatches"], 0)
        self.assertEqual(m["ws_cob_rotation_deg"], 90)
        self.assertLess(m["ws_cob_pitch_max_err_mm"], 0.01)
        self.assertEqual(m["cal_cob_rotation_deg"], 180)
        self.assertEqual(m["cal_cob_mating_mode"], "upside_down_Ry180_single_sided_top")
        self.assertLess(m["cal_cob_pitch_max_err_mm"], 0.01)
        self.assertLess(
            abs(m["cal_cob_plug_socket_land_delta_mm"] - m["ws_cob_plug_socket_land_delta_mm"]),
            0.01,
        )
        self.assertEqual(m["cal_cob_70dp_mp_pad_count"], 4)
        self.assertEqual(m["mated_stack_height_mm"], 4.00)
        self.assertEqual(m["under_ws_cob_components"], [])
        self.assertGreaterEqual(m["min_ws_cob_z_clearance_mm"], 3.30)
        # 4.00 mm C19089322 stack height clears 3.40 mm CRF03-1A gull-wing reed relays by 0.60 mm nominal (>= 0.25 mm worst-case tolerance stack) over 0-component keepout
        self.assertEqual(m["under_cal_cob_components"], [])
        self.assertAlmostEqual(m["min_cal_cob_z_clearance_mm"], 0.60, places=3)
        self.assertAlmostEqual(m["min_cal_cob_z_clearance_worst_case_mm"], 0.25, places=3)

    def test_teensy_hiz_boot_passive_pull_tree(self) -> None:
        h = self.report.hiz_and_cold_cob_summary
        self.assertLessEqual(h["hiz_die_en_mv"], 60.0)
        self.assertLessEqual(h["hiz_q1_vsg_mv"], 120.0)
        for relay_ref in ("K1", "K2", "K3"):
            rinfo = h["relays"][relay_ref]
            self.assertTrue(rinfo["passively_shorted_to_gnd"], msg=f"{relay_ref}: {rinfo}")
            self.assertEqual(rinfo["nc_pin12"], "GND")

    def test_compiled_teensy_io_zero_cold_cob_backpowering(self) -> None:
        h = self.report.hiz_and_cold_cob_summary
        self.assertIn("pwr=off", h["firmware_boot_status"])
        self.assertIn("cs=HHHHH", h["firmware_boot_status"])
        self.assertTrue(h["firmware_nopg_reply"].startswith("ERR"))
        self.assertEqual(h["firmware_pwrup_reply"], "OK PWR UP")
        self.assertEqual(h["firmware_pwrdown_reply"], "OK PWR DOWN")

        for key in (
            "pure_hiz_nodal",
            "firmware_boot_cold_nodal",
            "firmware_dvdd_ramp_nodal",
            "firmware_nopg_nodal",
            "firmware_pwrdown_nodal",
        ):
            nodal = h[key]
            self.assertEqual(nodal["backpower_current_ua"], 0.0, msg=f"{key}: {nodal}")
            self.assertEqual(nodal["dvdd_backpowered_v"], 0.0, msg=f"{key}: {nodal}")
            self.assertLessEqual(nodal["max_pad_minus_dvdd_v"], 0.30, msg=f"{key}: {nodal}")

    def test_nodal_solver_detects_pre_fix_push_pull_cs_backpower_bug(self) -> None:
        """Regression guard: driving the 5 CS_N_* pins OUTPUT HIGH at DIE_EN=0 back-powers DVDD."""
        buggy_states = {sig: (0, 0) for sig, _, _ in prefab.TEENSY_DIE_SIGNALS}
        for cs in ("CS_N_AF", "CS_N_EF", "CS_N_AUX", "CS_N_SEL", "CS_N_RF"):
            buggy_states[cs] = (1, 1)  # Pre-fix push-pull 3.3V OUTPUT HIGH while DVDD=0V
        nodal = prefab.solve_cold_cob_backpower_network(buggy_states, dvdd_load_ohms=3300.0)
        self.assertGreater(nodal["backpower_current_ua"], 700.0)
        self.assertGreater(nodal["dvdd_backpowered_v"], 2.30)
        self.assertGreater(nodal["max_pad_minus_dvdd_v"], 0.55)

    def test_electrical_polarity_and_cpl_coordinates(self) -> None:
        c = self.report.cpl_polarity_summary
        self.assertEqual(c["electrical_polarities_verified"], 65)
        self.assertEqual(c["board_cpl_polarized_parts_verified"], 64)


if __name__ == "__main__":
    unittest.main()
