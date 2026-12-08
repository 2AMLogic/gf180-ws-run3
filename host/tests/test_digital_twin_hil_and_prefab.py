# SPDX-License-Identifier: Apache-2.0
"""Pytest CI bridge running Digital Twin HIL (with iverilog/vvp) & Pre-Fab Safety Audit."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import audit_board_prefab_safety as prefab  # noqa: E402
import run_digital_twin_hil as hil  # noqa: E402


def test_prefab_cob_mating_cold_cob_and_cpl_safety() -> None:
    report = prefab.run_full_prefab_audit(REPO_ROOT, strict_pending_pcb=True)
    assert report.passed, report.findings
    assert report.findings == []
    m = report.mating_summary
    assert m["cal_cob_pitch_max_err_mm"] < 0.01
    assert abs(m["cal_cob_plug_socket_land_delta_mm"] - m["ws_cob_plug_socket_land_delta_mm"]) < 0.01
    assert m["cal_cob_70dp_mp_pad_count"] == 4
    assert report.hiz_and_cold_cob_summary["firmware_boot_cold_nodal"]["backpower_current_ua"] == 0.0
    assert report.hiz_and_cold_cob_summary["firmware_dvdd_ramp_nodal"]["backpower_current_ua"] == 0.0
    assert report.hiz_and_cold_cob_summary["firmware_pwrdown_nodal"]["backpower_current_ua"] == 0.0


def test_zero_mock_digital_twin_hil_all_targets() -> None:
    summary = hil.run_all_digital_twin_hil(REPO_ROOT)
    assert summary["wire_map_verified_signals"] == 13
    assert summary["cal_cob"]["slot_id_hex"] == "0xC2"
    assert summary["cal_cob"]["backpower_violations"] == 0
    if shutil.which("iverilog") and shutil.which("vvp"):
        assert summary["verilog_cosim_executed"] is True
        assert summary["slot_a"]["slot_id_hex"] == "0xA0"
        assert summary["slot_a"]["efuse_id_hex"] == "0xE8"
        assert summary["slot_a"]["antifuse_busy_transition"] == [1, 0]
        assert summary["slot_b"]["slot_id_hex"] == "0xB0"
        assert summary["slot_b"]["efuse_id_hex"] == "0xEB"
        assert summary["slot_b"]["efuse_high_row_blown"] == 217
