# SPDX-License-Identifier: Apache-2.0
"""Unit and synthetic GDSII fault-injection tests for Track 3 physical-silicon ERC.

Exercises all three physical-silicon ERC pillars (high-current EM & via-cut
bottleneck tracing, top-level 4-wire Kelvin separation & crosstalk spacing,
and NWELL/DNWELL/isolated-LVPWELL tap coverage) in < 1 s without requiring
180 MB scratch GDS files.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import audit_die_erc_kelvin_em as adeke  # noqa: E402

try:
    import klayout.db as db  # type: ignore[import-not-found]

    HAS_KLAYOUT_DB = True
except ImportError:
    db = None
    HAS_KLAYOUT_DB = False

SUMMARY_JSON_PATH = REPO_ROOT / "docs" / "data" / "silicon_assurance_summary.json"


def _write_synthetic_erc_gds(
    path: Path,
    *,
    single_via_vprog: bool = False,
    short_f1_s1: bool = False,
    crosstalk_clk_on_s1: bool = False,
    floating_wells: bool = False,
) -> None:
    """Create a compact 240 x 240 um synthetic GDSII layout for ERC fault-injection testing."""
    assert db is not None
    ly = db.Layout()
    ly.dbu = 0.001
    top = ly.create_cell("chip_top")

    l_dnw = ly.layer(12, 0)
    l_nw = ly.layer(21, 0)
    l_comp = ly.layer(22, 0)
    l_pp = ly.layer(31, 0)
    l_np = ly.layer(32, 0)
    l_cont = ly.layer(33, 0)
    l_lvp = ly.layer(204, 0)

    l_m3 = ly.layer(42, 0)
    l_v3 = ly.layer(40, 0)
    l_m4 = ly.layer(46, 0)
    l_v4 = ly.layer(41, 0)
    l_m5 = ly.layer(81, 0)
    l_pad = ly.layer(37, 0)
    l_m5_lbl = ly.layer(81, 10)

    def box(x0: float, y0: float, x1: float, y1: float) -> Any:
        return db.Box(int(round(x0 * 1000)), int(round(y0 * 1000)), int(round(x1 * 1000)), int(round(y1 * 1000)))

    def add_pad(name: str, x0: float, y0: float) -> None:
        pb = box(x0, y0, x0 + 16.0, y0 + 16.0)
        top.shapes(l_pad).insert(pb)
        top.shapes(l_m5).insert(pb)
        top.shapes(l_m5_lbl).insert(
            db.Text(name, db.Trans(int(round((x0 + 8.0) * 1000)), int(round((y0 + 8.0) * 1000))))
        )

    # Die boundary anchor pads (16x16 um synthetic pads)
    add_pad("CLK", 10.0, 4.0)
    add_pad("VSS", 50.0, 4.0)
    add_pad("VDD", 90.0, 4.0)
    add_pad("VPROG", 220.0, 100.0)
    add_pad("F1", 20.0, 220.0)
    add_pad("S1", 60.0, 220.0)
    add_pad("F2", 100.0, 220.0)
    add_pad("S2", 140.0, 220.0)
    add_pad("GUARD", 180.0, 220.0)

    # VPROG trunk from pad (220..236, 100..116) into core (120..220, 104..114)
    if single_via_vprog:
        # 0.28 um narrow Metal4 wire + single 0.36x0.36 um Via4 cut
        top.shapes(l_m5).insert(box(215.0, 107.5, 220.5, 108.5))
        top.shapes(l_v4).insert(box(216.0, 107.8, 216.36, 108.16))
        top.shapes(l_m4).insert(box(120.0, 107.86, 216.5, 108.14))
    else:
        # 10 um wide Metal5 -> 36-cut Via4 array -> 10 um wide Metal4 strap
        top.shapes(l_m5).insert(box(200.0, 103.0, 220.5, 113.0))
        top.shapes(l_m4).insert(box(120.0, 103.0, 206.0, 113.0))
        for ix in range(6):
            for iy in range(6):
                vx = 201.0 + ix * 0.8
                vy = 104.0 + iy * 0.8
                top.shapes(l_v4).insert(box(vx, vy, vx + 0.36, vy + 0.36))

    # 4-Wire Kelvin North trunks (vertical drops from y=220 down to y=170)
    for x_base in (27.5, 67.5, 107.5, 147.5, 187.5):
        top.shapes(l_m5).insert(box(x_base, 215.0, x_base + 1.0, 220.5))
        top.shapes(l_v4).insert(box(x_base + 0.3, 215.3, x_base + 0.66, 215.66))
        top.shapes(l_m4).insert(box(x_base, 170.0, x_base + 1.0, 216.0))

    if short_f1_s1:
        # Accidental top-level Metal4 bridge shorting F1 (27.5) and S1 (67.5)
        top.shapes(l_m4).insert(box(27.5, 190.0, 68.5, 191.0))

    if crosstalk_clk_on_s1:
        # Route CLK aggressor right next to S1 (x=69.2, only 0.7 um from S1 @ 67.5..68.5) for 40 um!
        top.shapes(l_m5).insert(box(17.5, 19.5, 18.5, 25.0))
        top.shapes(l_v4).insert(box(17.8, 22.0, 18.16, 22.36))
        top.shapes(l_m4).insert(box(17.5, 22.0, 70.0, 23.0))
        top.shapes(l_m4).insert(box(69.2, 22.0, 70.0, 212.0))
    else:
        # Keep CLK confined to South region y=20..40 (> 130 um away from S1..S4)
        top.shapes(l_m5).insert(box(17.5, 19.5, 18.5, 25.0))
        top.shapes(l_v4).insert(box(17.8, 22.0, 18.16, 22.36))
        top.shapes(l_m4).insert(box(17.5, 22.0, 40.0, 23.0))

    # Properly tapped NWELL + DNWELL/Iso-LVPWELL
    top.shapes(l_nw).insert(box(20.0, 60.0, 40.0, 80.0))
    top.shapes(l_comp).insert(box(22.0, 62.0, 25.0, 65.0))
    top.shapes(l_np).insert(box(21.5, 61.5, 25.5, 65.5))
    top.shapes(l_cont).insert(box(23.0, 63.0, 23.22, 63.22))

    top.shapes(l_dnw).insert(box(60.0, 55.0, 95.0, 90.0))
    top.shapes(l_comp).insert(box(62.0, 57.0, 65.0, 60.0))
    top.shapes(l_np).insert(box(61.5, 56.5, 65.5, 60.5))
    top.shapes(l_cont).insert(box(63.0, 58.0, 63.22, 58.22))
    top.shapes(l_lvp).insert(box(70.0, 65.0, 85.0, 80.0))
    top.shapes(l_comp).insert(box(72.0, 67.0, 75.0, 70.0))
    top.shapes(l_pp).insert(box(71.5, 66.5, 75.5, 70.5))
    top.shapes(l_cont).insert(box(73.0, 68.0, 73.22, 68.22))

    if floating_wells:
        # Floating NWELL without NTAP + floating Iso-LVPWELL inside DNWELL without PTAP
        top.shapes(l_nw).insert(box(130.0, 60.0, 145.0, 75.0))
        top.shapes(l_dnw).insert(box(160.0, 55.0, 190.0, 85.0))
        top.shapes(l_comp).insert(box(162.0, 57.0, 164.0, 59.0))
        top.shapes(l_np).insert(box(161.5, 56.5, 164.5, 59.5))
        top.shapes(l_cont).insert(box(162.5, 57.5, 162.72, 57.72))
        top.shapes(l_lvp).insert(box(170.0, 65.0, 182.0, 77.0))

    # Keep M3/V3 non-empty so layer indices exist cleanly
    top.shapes(l_m3).insert(box(52.0, 6.0, 53.0, 7.0))
    top.shapes(l_v3).insert(box(52.2, 6.2, 52.46, 6.46))

    ly.write(str(path))


class TestDieErcKelvinEm(unittest.TestCase):
    """Analytical + synthetic GDSII positive & negative controls for Track 3 ERC."""

    def test_analytical_em_and_ir_budget_catches_single_via_vprog_bottleneck(self) -> None:
        # Positive control: NDR-widened 8 um Metal4/5 + 36-cut Via2/3/4 VPROG trunk at 30 mA
        wide = adeke.evaluate_em_and_ir_budget(
            net_name="VPROG",
            metal_segments={
                "Metal4": {"min_width_um": 10.0, "min_width_loc_um": [2200.0, 2320.0], "area_um2": 3500.0},
                "Metal5": {"min_width_um": 12.5, "min_width_loc_um": [2800.0, 2320.0], "area_um2": 15000.0},
            },
            via_transitions={
                "Via3": {"min_cluster_cuts": 36, "cluster_count": 1, "min_cluster_loc_um": [3481.8, 2647.4]},
                "Via4": {"min_cluster_cuts": 36, "cluster_count": 2, "min_cluster_loc_um": [2191.6, 2318.0]},
            },
            target_current_ma=30.0,
            max_ir_drop_v=0.50,
            pulse_em_factor=3.0,
        )
        self.assertTrue(wide["ok"], wide["findings"])
        self.assertLess(wide["estimated_ir_drop_v"], 0.25)

        # Negative control: OpenROAD 0.28 um single-track + 1-via VPROG trunk at 30 mA
        narrow = adeke.evaluate_em_and_ir_budget(
            net_name="VPROG",
            metal_segments={
                "Metal2": {"min_width_um": 0.28, "min_width_loc_um": [3555.16, 2647.24], "area_um2": 2.7},
                "Metal3": {"min_width_um": 0.28, "min_width_loc_um": [3518.48, 2647.40], "area_um2": 20.6},
                "Metal4": {"min_width_um": 0.28, "min_width_loc_um": [2191.56, 2328.17], "area_um2": 98.5},
                "Metal5": {"min_width_um": 0.44, "min_width_loc_um": [2836.68, 2317.95], "area_um2": 567.9},
            },
            via_transitions={
                "Via2": {"min_cluster_cuts": 1, "cluster_count": 1, "min_cluster_loc_um": [3555.16, 2647.40]},
                "Via3": {"min_cluster_cuts": 1, "cluster_count": 1, "min_cluster_loc_um": [3481.80, 2647.40]},
                "Via4": {"min_cluster_cuts": 1, "cluster_count": 2, "min_cluster_loc_um": [2191.56, 2317.95]},
            },
            target_current_ma=30.0,
            max_ir_drop_v=0.50,
            pulse_em_factor=3.0,
        )
        self.assertFalse(narrow["ok"])
        self.assertGreater(narrow["estimated_series_r_ohm"], 250.0)
        self.assertGreater(narrow["estimated_ir_drop_v"], 7.5)
        self.assertEqual(narrow["worst_via_em"]["dc_ratio"], 75.0)

    @unittest.skipUnless(HAS_KLAYOUT_DB, "klayout.db Python bindings not installed in active interpreter")
    def test_synthetic_gds_positive_and_four_fault_injections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)

            # 1. Clean baseline GDS passes all 3 pillars
            clean_gds = tdir / "clean.gds"
            _write_synthetic_erc_gds(clean_gds)
            clean_res = adeke.audit_die_gds(clean_gds, pad_size_um=16.0, threads=2)
            self.assertTrue(clean_res["ok"], clean_res["findings"])
            self.assertTrue(clean_res["high_current_em"]["ok"])
            self.assertTrue(clean_res["kelvin_4wire_purity"]["ok"])
            self.assertTrue(clean_res["well_tap_audit"]["ok"])

            # 2. Fault: 1-via + 0.28 um VPROG bottleneck
            vprog_gds = tdir / "bad_vprog.gds"
            _write_synthetic_erc_gds(vprog_gds, single_via_vprog=True)
            vprog_res = adeke.audit_die_gds(vprog_gds, pad_size_um=16.0, threads=2)
            self.assertFalse(vprog_res["high_current_em"]["ok"])
            self.assertEqual(
                vprog_res["high_current_em"]["nets"]["VPROG"]["via_transitions"]["Via4"]["min_cluster_cuts"],
                1,
            )

            # 3. Fault: Top-level F1 <-> S1 Kelvin short outside macro
            short_gds = tdir / "bad_kelvin_short.gds"
            _write_synthetic_erc_gds(short_gds, short_f1_s1=True)
            short_res = adeke.audit_die_gds(short_gds, pad_size_um=16.0, threads=2)
            self.assertFalse(short_res["kelvin_4wire_purity"]["ok"])
            self.assertEqual(short_res["kelvin_4wire_purity"]["shorted_groups"], [["F1", "S1"]])

            # 4. Fault: Parallel CLK digital aggressor routed 0.7 um beside S1
            xtalk_gds = tdir / "bad_kelvin_xtalk.gds"
            _write_synthetic_erc_gds(xtalk_gds, crosstalk_clk_on_s1=True)
            xtalk_res = adeke.audit_die_gds(xtalk_gds, pad_size_um=16.0, threads=2)
            self.assertFalse(xtalk_res["kelvin_4wire_purity"]["ok"])
            self.assertGreater(
                xtalk_res["kelvin_4wire_purity"]["sense_crosstalk"]["S1"]["same_layer_coupling_within_5um_um"],
                30.0,
            )

            # 5. Fault: Floating/untapped NWELL and isolated LVPWELL-in-DNWELL
            well_gds = tdir / "bad_floating_wells.gds"
            _write_synthetic_erc_gds(well_gds, floating_wells=True)
            well_res = adeke.audit_die_gds(well_gds, pad_size_um=16.0, threads=2)
            self.assertFalse(well_res["well_tap_audit"]["ok"])
            self.assertEqual(well_res["well_tap_audit"]["untapped_ntub_count"], 1)
            self.assertEqual(well_res["well_tap_audit"]["untapped_isolated_lvpwell_count"], 1)

    def test_committed_track3_summary_invariants(self) -> None:
        self.assertTrue(SUMMARY_JSON_PATH.is_file(), f"Missing {SUMMARY_JSON_PATH}")
        data = json.loads(SUMMARY_JSON_PATH.read_text(encoding="utf-8"))
        t3 = data["track3_physical_die_erc"]

        for slot_key, exp_ntubs, exp_lvp, exp_vss_v4 in (
            ("slot_a", 7268, 42, 6282),
            ("slot_b", 4388, 4, 648),
        ):
            slot = t3[slot_key]
            self.assertTrue(slot["ok"], slot["findings"])
            self.assertEqual(slot["findings"], [])
            # Pillar 2 (4-wire Kelvin separation & crosstalk) passes 100% on both dies
            self.assertTrue(slot["kelvin_4wire_purity"]["ok"])
            self.assertEqual(slot["kelvin_4wire_purity"]["distinct_top_cluster_count"], 9)
            self.assertGreater(
                slot["kelvin_4wire_purity"]["sense_crosstalk"]["S4"]["min_aggressor_distance_um"],
                850.0,
            )
            # Pillar 3 (Full-die well-tap coverage) passes 100% on both dies
            self.assertTrue(slot["well_tap_audit"]["ok"])
            self.assertEqual(slot["well_tap_audit"]["merged_ntub_count"], exp_ntubs)
            self.assertEqual(slot["well_tap_audit"]["isolated_lvpwell_count"], exp_lvp)
            self.assertEqual(slot["well_tap_audit"]["untapped_ntub_count"], 0)
            self.assertEqual(slot["well_tap_audit"]["untapped_isolated_lvpwell_count"], 0)
            # Pillar 1 (All 9 HIGH_CURRENT_SPECS HV nets pre-strapped via pdn_cfg.tcl v3) passes 100%
            self.assertTrue(slot["high_current_em"]["ok"], slot["high_current_em"]["findings"])
            self.assertEqual(slot["high_current_em"]["efuse_vss_return"]["pdn_via4_cuts"], exp_vss_v4)
            vprog = slot["high_current_em"]["nets"]["VPROG"]
            self.assertTrue(vprog["ok"])
            self.assertLess(vprog["estimated_series_r_ohm"], 10.0)
            self.assertEqual(vprog["worst_via_em"]["min_cluster_cuts"], 81)
            self.assertEqual(vprog["warnings"], [])


if __name__ == "__main__":
    unittest.main()
