# SPDX-License-Identifier: Apache-2.0
"""CI-safe unit tests for Track 2 post-PnR 4-state gate-level + 3-corner SDF signoff."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import run_post_pnr_gls as gls_audit  # noqa: E402

SUMMARY_JSON = REPO_ROOT / "docs" / "verification" / "post_pnr_gls_summary.json"
SIGNOFF_MD = REPO_ROOT / "docs" / "analog-and-gls-signoff.md"


class PostPnrGlsHelperUnitTests(unittest.TestCase):
    """Tool-independent unit tests for netlist preparation, SHA-256 conditioning, and Verilog sanitization."""

    def test_verify_sha256_conditioning_matches_fips_180_4_and_rejects_bitflip(self) -> None:
        msg_bytes = bytes(range(64))
        raw512_hex = msg_bytes.hex()
        cond128_hex = hashlib.sha256(msg_bytes).hexdigest()[:32]
        self.assertTrue(gls_audit.verify_sha256_conditioning(raw512_hex, cond128_hex))
        self.assertTrue(gls_audit.verify_sha256_conditioning(raw512_hex.upper(), cond128_hex.upper()))

        flipped = ("0" if cond128_hex[0] != "0" else "1") + cond128_hex[1:]
        self.assertFalse(gls_audit.verify_sha256_conditioning(raw512_hex, flipped))
        self.assertFalse(gls_audit.verify_sha256_conditioning("deadbeef", cond128_hex))

    def test_sanitize_foundry_sc_verilog_rewrites_edge_ifnone_and_strips_timingchecks(self) -> None:
        sample = """module demo(A, S);
input A; output S;
specify
ifnone
// edge ifnone unsupported by Icarus
(posedge A => (S:A)) = (1.0, 1.0);
ifnone
(negedge A => (S:A)) = (1.0, 1.0);
$setuphold (posedge CLK, posedge D, 0, 0, NOTIFIER);
$width (posedge CLK, 1.0, 0, NOTIFIER);
endspecify
endmodule
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "raw.v"
            dst = Path(tmp) / "clean.v"
            src.write_text(sample, encoding="utf-8")
            gls_audit.sanitize_foundry_sc_verilog(src, dst)
            out = dst.read_text(encoding="utf-8")

        self.assertTrue(out.startswith("`timescale 1ns/1ps\n"))
        self.assertIn("ifnone (A => S) = (1.0, 1.0);", out)
        self.assertNotIn("posedge A =>", out)
        self.assertNotIn("negedge A =>", out)
        self.assertNotIn("$setuphold", out)
        self.assertNotIn("$width", out)

    def test_analyze_and_prepare_pnl_inventory_and_pruning(self) -> None:
        mini_pnl = """module chip_top (clk_PAD,
    rst_n_PAD,
    VSS,
    VDD,
    bidir_PAD);
 inout clk_PAD;
 inout rst_n_PAD;
 inout VSS;
 inout VDD;
 inout [12:0] bidir_PAD;
 gf180mcu_fd_io__in_c clk_pad (.PAD(clk_PAD), .Y(clk_i), .VDD(VDD), .VSS(VSS));
 gf180mcu_fd_io__dvdd vdd_pad (.VDD(VDD), .VSS(VSS));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 u_ff (.CLK(clk_i), .D(d), .Q(q), .RN(rst_n_PAD), .VDD(VDD), .VSS(VSS));
 gf180mcu_fd_sc_mcu7t5v0__fill_8 FILLER_1 (.VDD(VDD), .VSS(VSS), .VNW(VDD), .VPW(VSS));
 gf180mcu_fd_sc_mcu7t5v0__endcap DECAP_1 (.VDD(VDD), .VSS(VSS), .VNW(VDD), .VPW(VSS));
 cryo_char_block i_cryo (.RO_EN(q), .VDD(VDD), .VSS(VSS));
endmodule
"""
        inv = gls_audit.analyze_pnl_inventory(mini_pnl)
        self.assertEqual(inv["raw_pnl_cell_count"], 6)
        self.assertEqual(inv["physical_filler_decap_count"], 2)
        self.assertEqual(inv["active_sim_cell_count"], 4)
        self.assertEqual(inv["core_dff_count"], 1)
        self.assertEqual(inv["total_bondpads"], 2)
        self.assertEqual(inv["macro_modules"], ["cryo_char_block"])

        with tempfile.TemporaryDirectory() as tmp:
            nl = Path(tmp) / "nl.v"
            fast = Path(tmp) / "fast.pnl.v"
            gls_audit.prepare_nl_and_fast_pnl(mini_pnl, nl, fast)
            nl_txt = nl.read_text(encoding="utf-8")
            fast_txt = fast.read_text(encoding="utf-8")

        self.assertNotIn(".VDD(", nl_txt)
        self.assertNotIn("inout VDD;", nl_txt)
        self.assertNotIn("fill_8", fast_txt)
        self.assertNotIn("endcap", fast_txt)
        self.assertIn("dffrnq_1", fast_txt)

    def test_testbench_generator_uses_scalar_bidir_wires_for_both_slots(self) -> None:
        tb_a = gls_audit.build_gls_testbench_sv("slot_a", Path("slot_a.sdf"))
        tb_b = gls_audit.build_gls_testbench_sv("slot_b", Path("slot_b.sdf"))
        self.assertIn("wire b_pad0, b_pad1", tb_a)
        self.assertIn("METRIC_TRNG_COND128", tb_a)
        self.assertIn("8'hA0", tb_a)
        self.assertIn("METRIC_SLOTB_PDN_TRANSITIONS", tb_b)
        self.assertIn("8'hB0", tb_b)
        self.assertIn("8'hD5", tb_b)


class PostPnrGlsSimulatorSelftest(unittest.TestCase):
    """Fast (<2s) 4-state `iverilog -gspecify` X-propagation self-test when Icarus is installed."""

    def test_synthetic_4state_gls_selftest_if_iverilog_available(self) -> None:
        try:
            iv = gls_audit.find_tool("iverilog")
            vv = gls_audit.find_tool("vvp")
        except FileNotFoundError:
            raise unittest.SkipTest("iverilog/vvp not installed on this runner")

        rep = gls_audit.run_synthetic_gls_selftest(iv, vv)
        self.assertTrue(rep["pass"])
        self.assertTrue(rep["uninit_x"])
        self.assertEqual(rep["x_leaks"], 0)

        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "run_post_pnr_gls.py"), "--selftest"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


class PostPnrGlsCommittedSummaryTests(unittest.TestCase):
    """Validate the committed 6-corner post-PnR GLS summary across Slot A (`A.4`) and Slot B (`B.0`)."""

    def test_committed_gls_summary_all_6_corners_pass_and_zero_host_paths(self) -> None:
        self.assertTrue(SUMMARY_JSON.is_file(), f"Missing {SUMMARY_JSON}")
        raw = SUMMARY_JSON.read_text(encoding="utf-8")
        gls_audit.assert_no_host_paths(raw)
        data = json.loads(raw)

        self.assertEqual(data["audit"], "post_pnr_4state_gls_and_3corner_sdf")
        self.assertTrue(data["overall_pass"])
        expected_corners = ["min_ff_n40C_5v50", "nom_tt_025C_5v00", "max_ss_125C_4v50"]
        self.assertEqual(data["corners_tested"], expected_corners)

        for slot_key, exp_slot_id, exp_ef_id in (
            ("slot_a", "0xA0", "0xE8"),
            ("slot_b", "0xB0", "0xEB"),
        ):
            slot = data["slots"][slot_key]
            self.assertTrue(slot["all_corners_pass"], f"{slot_key} failed: {slot}")
            self.assertEqual(len(slot["pnl_sha256"]), 64)
            inv = slot["inventory"]
            self.assertEqual(inv["total_bondpads"], 74)
            self.assertGreater(inv["raw_pnl_cell_count"], 50_000)
            self.assertGreater(inv["core_dff_count"], 500)

            for corner in expected_corners:
                crep = slot["corners"][corner]
                self.assertTrue(crep["pass"], f"{slot_key}/{corner} failed: {crep}")
                self.assertGreater(crep["opensta_hold_worst_slack_ns"], 0.0)
                self.assertGreater(crep["opensta_setup_worst_slack_ns"], 0.0)
                self.assertTrue(crep["uninit_ff_x_confirmed"])
                self.assertTrue(crep["pre_first_clk_async_safe"])
                self.assertTrue(crep["all_74_pad_tieoffs_ok"])
                self.assertEqual(crep["x_or_z_leak_count"], 0)
                self.assertEqual(crep["unauthorized_strobe_glitch_count"], 0)
                self.assertEqual(crep["total_error_count"], 0)
                self.assertEqual(crep["slot_id_hex"], exp_slot_id)
                self.assertEqual(crep["rf_id_hex"], "0x52")
                self.assertEqual(crep["adc_id_hex"], "0xC1")
                self.assertEqual(crep["efuse_id_hex"], exp_ef_id)
                self.assertEqual(crep["witness_w_hex"], "0x57")
                self.assertGreaterEqual(crep["ro_out_toggle_edges"], 4)
                self.assertGreaterEqual(crep["freq_counter_62p5mhz_100clk_edges"], 247)
                self.assertLessEqual(crep["freq_counter_62p5mhz_100clk_edges"], 253)

                if slot_key == "slot_a":
                    trng = crep["trng_nist_sha256"]
                    self.assertTrue(trng["fips_180_4_sha256_bit_exact"])
                    self.assertEqual(len(trng["conditioned_128b_hex"]), 32)
                else:
                    sb = crep["slot_b_pdn_and_hv"]
                    self.assertEqual(sb["hv_load_64step_readback_hex"], "0x2D")
                    self.assertGreaterEqual(sb["pdn_lfsr_transitions_in_32clk"], 12)


if __name__ == "__main__":
    unittest.main()
