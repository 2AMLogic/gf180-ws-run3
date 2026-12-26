# SPDX-License-Identifier: Apache-2.0
"""Regression tests for Track 6 pre-fab COB mating, Hi-Z/cold-COB, and JLCPCB CPL audit."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "host/src"))

import audit_board_prefab_safety as prefab  # noqa: E402

NETLIST = REPO_ROOT / "board/build/board.net"


def mark_dnp(text: str, *refs: str) -> str:
    """The netlist text with the KiCad ``dnp`` property added to each named component."""
    for ref in refs:
        anchor = f'\n\t\t\t(ref "{ref}")\n'
        assert text.count(anchor) == 1, ref
        text = text.replace(anchor, anchor + '\t\t\t(property (name "dnp"))\n', 1)
    return text


class TestBoardPrefabSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = prefab.run_full_prefab_audit(REPO_ROOT, strict_pending_pcb=True)

    def test_prefab_audit_passes_with_zero_findings(self) -> None:
        self.assertTrue(self.report.passed, msg=f"Findings: {self.report.findings}")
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
        self.assertEqual(m["under_cal_cob_components"], [])
        self.assertEqual(m["max_cal_cob_downward_part_height_mm"], 1.40)
        self.assertEqual(m["nominal_cal_cob_z_clearance_mm"], 2.60)
        self.assertEqual(m["min_cal_cob_z_clearance_mm"], 2.60)
        self.assertEqual(m["min_stack_cal_cob_z_clearance_mm"], 2.45)
        self.assertIn("before installing the H5/H6 riser standoffs", m["cal_cob_clearance_configuration"])
        self.assertIn(m["cal_cob_clearance_configuration"], prefab.format_markdown_report(self.report))

    def test_opposing_components_must_clear_at_minimum_connector_stack(self) -> None:
        cases = (
            # cal_cob package, motherboard package, nominal gap, minimum-stack gap
            ("Diode_SMD:D_SMA", "Package_SO:TSSOP-16_4.4x5mm_P0.65mm", 0.50, 0.35),
            ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "Package_QFP:LQFP-64_10x10mm_P0.5mm", 0.65, 0.50),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").symlink_to(REPO_ROOT / "docs", target_is_directory=True)
            board_dir = root / "board"
            board_dir.mkdir()
            (board_dir / "fab").symlink_to(REPO_ROOT / "board/fab", target_is_directory=True)

            def add_footprints(filename: str, footprints: str) -> None:
                pcb = (REPO_ROOT / "board" / filename).read_text().rstrip()
                (board_dir / filename).write_text(pcb.removesuffix(")") + footprints + ")\n")

            for cal_pkg, mb_pkg, nominal_gap, min_gap in cases:
                with self.subTest(cal_pkg=cal_pkg):
                    add_footprints("cal_cob.kicad_pcb", f"""
                        (footprint "{cal_pkg}" (layer "F.Cu") (at 30.5 54.5) (property "Reference" "CAL_TEST"))
                    """)
                    # MB_TEST at (120, 78) directly opposes CAL_TEST at Ry(180) of (30.5, 54.5).
                    # WS_TEST at (120, 81) lies beneath wafer.space COB (outside cal_cob's Y<=80.5 keepout).
                    add_footprints("board.kicad_pcb", f"""
                        (footprint "{mb_pkg}" (layer "F.Cu") (at 120 78) (property "Reference" "MB_TEST"))
                        (footprint "Test:WS_Package" (layer "F.Cu") (at 120 81) (property "Reference" "WS_TEST"))
                    """)
                    with patch.dict(prefab.PACKAGE_MAX_HEIGHT_MM, {"WS_Package": 2.80}):
                        summary, findings = prefab.audit_cob_3d_mating_and_clearance(root)
                    opp_item = summary["under_cal_cob_components"][0]
                    self.assertIn("CAL_TEST", opp_item["opposing_cal_cob_refs"])
                    self.assertAlmostEqual(opp_item["nominal_clearance_mm"], nominal_gap)
                    self.assertAlmostEqual(opp_item["min_stack_clearance_mm"], min_gap)
                    expected_codes = ["WS_COB_Z_COLLISION"]
                    if min_gap < 0.50:
                        expected_codes.append("CAL_COB_Z_COLLISION")
                    self.assertCountEqual([f.code for f in findings], expected_codes)

    def test_cal_cob_thru_hole_tail_is_selected_by_pad_type_not_refdes(self) -> None:
        cases = (
            # added B.Cu thru_hole package, pin-header tail override (None keeps the committed value),
            # downward protrusion (mm), minimum-stack gap (mm)
            # The test tail leaves less than 0.10 mm of air gap.
            ("Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical", 5.37, 3.77, 0.08),
            ("Test:Unknown_THT_Package", None, 3.80, 0.05),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").symlink_to(REPO_ROOT / "docs", target_is_directory=True)
            board_dir = root / "board"
            board_dir.mkdir()
            (board_dir / "fab").symlink_to(REPO_ROOT / "board/fab", target_is_directory=True)
            (board_dir / "board.kicad_pcb").symlink_to(REPO_ROOT / "board" / "board.kicad_pcb")
            pcb = (REPO_ROOT / "board" / "cal_cob.kicad_pcb").read_text().rstrip()
            # No J2 refdes remains: J98 and the added J99 are recognisable only through their thru_hole pads.
            pcb = pcb.replace('(property "Reference" "J2"', '(property "Reference" "J98"')
            for cal_pkg, pin_header_tail_mm, protrusion_mm, min_gap in cases:
                with self.subTest(cal_pkg=cal_pkg):
                    (board_dir / "cal_cob.kicad_pcb").write_text(
                        pcb.removesuffix(")")
                        + f"""
                        (footprint "{cal_pkg}" (layer "B.Cu") (at 21.5 52.5)
                            (property "Reference" "J99")
                            (pad "1" thru_hole rect (at 0 0) (size 1.7 1.7) (drill 1.0) (layers "*.Cu" "*.Mask"))
                        )
                        """
                        + ")\n"
                    )
                    if pin_header_tail_mm is None:
                        summary, findings = prefab.audit_cob_3d_mating_and_clearance(root)
                    else:
                        with patch.object(prefab, "PIN_HEADER_254_TAIL_LENGTH_MM", pin_header_tail_mm):
                            summary, findings = prefab.audit_cob_3d_mating_and_clearance(root)
                    self.assertAlmostEqual(summary["max_cal_cob_downward_part_height_mm"], protrusion_mm)
                    self.assertAlmostEqual(summary["min_stack_cal_cob_z_clearance_mm"], min_gap)
                    self.assertAlmostEqual(summary["nominal_cal_cob_z_clearance_mm"], 4.00 - protrusion_mm)
                    self.assertCountEqual([f.code for f in findings], ["CAL_COB_FCU_PART_EXCEEDS_STACK"])

    def test_teensy_hiz_boot_passive_pull_tree(self) -> None:
        h = self.report.hiz_and_cold_cob_summary
        self.assertLessEqual(h["hiz_die_en_mv"], 60.0)
        self.assertLessEqual(h["hiz_q1_vsg_mv"], 120.0)
        for relay_ref in ("K1", "K2", "K3"):
            rinfo = h["relays"][relay_ref]
            self.assertTrue(rinfo["passively_shorted_to_gnd"], msg=f"{relay_ref}: {rinfo}")
            self.assertEqual(rinfo["nc_pin12"], "GND")

    def hiz_findings(self, netlist_text: str) -> list[tuple[str, str]]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "firmware").symlink_to(REPO_ROOT / "firmware", target_is_directory=True)
            build_dir = root / "board" / "build"
            build_dir.mkdir(parents=True)
            build_dir.joinpath("board.net").write_text(netlist_text, encoding="utf-8")
            _summary, findings = prefab.audit_hiz_boot_and_cold_cob(root)
        return [(f.code, f.severity) for f in findings]

    def test_dnp_pull_resistors_do_not_hold_die_en(self) -> None:
        text = mark_dnp(NETLIST.read_text(encoding="utf-8"), "R33", "R40")
        self.assertEqual(self.hiz_findings(text), [("FLOATING_DIE_EN", "ERROR")])

    def test_missing_q1_source_net_does_not_count_as_a_gate_pull_up(self) -> None:
        text = NETLIST.read_text(encoding="utf-8")
        record = re.compile(r'\n\t\t\(net\s+\(code "\d+"\)\s+\(name "VDIE_SRC"\).*?(?=\n\t\t\(net\s|\Z)', re.S)
        match = record.search(text)
        assert match is not None
        # The last net record also carries the closers of (nets and (export.
        tail = "))" if match.end() == len(text) else ""
        text = text[: match.start()] + tail + text[match.end() :]
        self.assertEqual(self.hiz_findings(text), [("FLOATING_Q1_GATE", "ERROR")])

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
