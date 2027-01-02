# SPDX-License-Identifier: Apache-2.0
"""End-to-end tests for Track 5 Zero-Mock Digital Twin HIL Co-Simulation."""

from __future__ import annotations

import os
import shutil
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "host/src"))

import run_digital_twin_hil as hil  # noqa: E402
from wsboard.protocol import ProtocolError  # noqa: E402
from wsboard.safety import load_cal_cob_library  # noqa: E402

NETLIST = REPO_ROOT / "board/build/board.net"


class TestDigitalTwinHil(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.wire_map = hil.PhysicalWireMap.from_repo(REPO_ROOT)

    def test_physical_wire_map_teensy_to_j1_71_minus_n_to_chip_top_and_cal_cob(self) -> None:
        self.assertEqual(len(self.wire_map.wires_by_signal), 13)
        self.assertEqual(len(self.wire_map.wires_by_teensy_pin), 13)

        # Spot-check canonical physical paths across the 71 - n COB connector mirror
        expected = {
            "CLK": (42, 63, 8, 1, "clk_pad", "clk_PAD", -1),
            "RST_N": (22, 64, 7, 2, "rst_n_pad", "rst_n_PAD", -1),
            "RO_OUT": (12, 65, 6, 3, "bidir[0]", "bidir_PAD", 0),
            "READY": (14, 66, 5, 4, "bidir[1]", "bidir_PAD", 1),
            "SPI_SCLK": (35, 67, 4, 5, "bidir[2]", "bidir_PAD", 2),
            "SPI_MOSI": (37, 68, 3, 6, "bidir[3]", "bidir_PAD", 3),
            "SPI_MISO": (36, 69, 2, 7, "bidir[4]", "bidir_PAD", 4),
            "CS_N_AF": (23, 70, 1, 8, "bidir[5]", "bidir_PAD", 5),
            "CS_N_EF": (24, 1, 70, 10, "bidir[6]", "bidir_PAD", 6),
            "CS_N_AUX": (25, 2, 69, 11, "bidir[7]", "bidir_PAD", 7),
            "CS_N_SEL": (26, 3, 68, 12, "bidir[8]", "bidir_PAD", 8),
            "CS_N_RF": (30, 4, 67, 13, "bidir[9]", "bidir_PAD", 9),
            "BUSY_AF": (17, 5, 66, 14, "bidir[10]", "bidir_PAD", 10),
        }
        for sig, (tpin, b_j1, c_j1, bpad, inst, port, bit) in expected.items():
            w = self.wire_map.wires_by_signal[sig]
            self.assertEqual(w.teensy_pin, tpin)
            self.assertEqual(w.board_j1_pin, b_j1)
            self.assertEqual(w.cob_j1_pin, c_j1)
            self.assertEqual(w.board_j1_pin + w.cob_j1_pin, 71)
            self.assertEqual(w.bond_pad, bpad)
            self.assertEqual(w.template_instance, inst)
            self.assertEqual(w.chip_port, port)
            self.assertEqual(w.chip_bit_index, bit)

    def test_cal_cob_target_shares_host_binding_and_ignores_host_override(self) -> None:
        missing = str(REPO_ROOT / "does-not-exist/libcal_cob_fw.so")
        with patch.dict(os.environ, {"WSBOARD_CAL_COB_FW_LIB": missing}):
            first = hil.CalCobPinEdgeTarget(REPO_ROOT)
            self.addCleanup(first.close)
            second = hil.CalCobPinEdgeTarget(REPO_ROOT)
            self.addCleanup(second.close)
        lib = load_cal_cob_library(
            REPO_ROOT / "firmware/cal_cob/build/native/libcal_cob_fw.so"
        )
        self.assertIs(first._lib, lib)
        self.assertIs(second._lib, lib)

        # The binding is shared; each target still owns its own firmware core.
        self.assertNotEqual(first._handle, second._handle)
        lib.cal_cob_set_clock_hz(first._handle, 1_000_000)
        lib.cal_cob_set_clock_hz(second._handle, 500_000)
        self.assertEqual(lib.cal_cob_clock_hz(first._handle), 1_000_000)
        self.assertEqual(lib.cal_cob_clock_hz(second._handle), 500_000)
        first.close()
        self.assertEqual(lib.cal_cob_clock_hz(second._handle), 500_000)

    def test_regulator_pg_cannot_release_pins_with_j7_missing(self) -> None:
        # The pin model asserts regulator PG with DIE_EN, independently of J7.
        bench = hil.SimulatedCalCobBench()
        bench.j7_selected = True
        target = hil.CalCobPinEdgeTarget(REPO_ROOT)
        with hil.TeensyPinHilTransport(target, self.wire_map, REPO_ROOT) as transport:
            transport.coupled_bench = bench
            board = hil.Board(transport)
            with self.assertRaises(ProtocolError):
                board.power_up()
            self.assertFalse(board.power_on())
            self.assertEqual(transport.sclk_rising_edges, 0)
            self.assertEqual(transport.backpower_violations, [])

            bench.set_supply_rail("VDIE_BENCH", 3.3, 0.020, True)
            board.power_up()
            board.hv_arm("VPP")
            edges = transport.sclk_rising_edges
            self.assertGreater(edges, 0)

            bench.set_supply_rail("VDIE_BENCH", 0.0, 0.020, False)
            self.assertTrue(transport.die_en)
            board.safe()
            self.assertEqual(board.monitors()["VDIE_MON"], 0)
            self.assertFalse(transport.die_en)
            self.assertFalse(transport.vpp_en)
            board.power_down()
            self.assertFalse(board.clock().on)
            self.assertEqual(transport.sclk_rising_edges, edges)
            self.assertEqual(transport.backpower_violations, [])

    def test_j7_loss_inside_long_command_clamps_before_reply(self) -> None:
        for cmd in ("RO? GATE 60000", "QUIET 60000"):
            with self.subTest(cmd=cmd):
                bench = hil.SimulatedCalCobBench()
                bench.j7_selected = True
                target = hil.CalCobPinEdgeTarget(REPO_ROOT)
                with hil.TeensyPinHilTransport(target, self.wire_map, REPO_ROOT) as transport:
                    transport.coupled_bench = bench
                    bench.set_supply_rail("VDIE_BENCH", 3.3, 0.020, True)
                    board = hil.Board(transport)
                    board.power_up()
                    if cmd.startswith("RO?"):
                        board.hv_arm("VPP")
                    edges = transport.sclk_rising_edges
                    elapsed_us = 0
                    pins = {}
                    advance = target.advance_us
                    drive = target.on_wire_drive

                    def lose_j7(us):
                        nonlocal elapsed_us
                        elapsed_us += us
                        if elapsed_us >= 5000:
                            bench.set_supply_rail("VDIE_BENCH", 0, 0.020, False)
                        advance(us)

                    def observe(wire, driven, level, pwm):
                        pins[wire.signal] = (driven, level, pwm)
                        drive(wire, driven, level, pwm)

                    with patch.object(target, "advance_us", lose_j7), patch.object(target, "on_wire_drive", observe):
                        reply = transport.query(cmd)
                    self.assertEqual(reply, "ERR 5 NOT READY")
                    self.assertGreaterEqual(elapsed_us, 5000)
                    self.assertLessEqual(elapsed_us, 6000)
                    # Inspect the pins before sending another command (which would poll).
                    self.assertFalse(transport.die_en)
                    self.assertFalse(transport.vpp_en)
                    self.assertEqual(pins["CLK"], (True, 0, 0))
                    self.assertEqual(pins["RST_N"], (True, 0, 0))
                    for select in ("AF", "EF", "AUX", "SEL", "RF"):
                        self.assertFalse(pins[f"CS_N_{select}"][0])
                    self.assertEqual(transport.sclk_rising_edges, edges)

    def test_dnp_isolation_link_does_not_carry_reset(self) -> None:
        netlist = hil.bnc.read_netlist(NETLIST)
        (ref,) = hil.bnc.two_pin_between(netlist, "R", "T_RST_N", "RST_N", value="0R")
        part = netlist.components[ref]
        part.assembly = replace(part.assembly, is_dnp=True)
        with patch.object(hil.bnc, "read_netlist", return_value=netlist):
            with self.assertRaisesRegex(RuntimeError, r"MCU pin 22 \(T_RST_N\) did not reach J1"):
                hil.PhysicalWireMap.from_repo(REPO_ROOT)

    def test_cal_cob_v2_pin_edge_hil_and_guarded_sweep(self) -> None:
        res = hil.run_cal_cob_hil_scenario(self.wire_map, REPO_ROOT)
        self.assertEqual(res["slot_tag"], "cal_cob")
        self.assertEqual(res["slot_id_hex"], "0xC2")
        self.assertEqual(res["qualification_checks_passed"], "16/16")
        self.assertGreater(res["sclk_rising_edges"], 200)
        self.assertEqual(res["sclk_rising_edges"], res["spi_bit_edges_received"])
        self.assertGreater(res["miso_high_z_observations"], 20)
        self.assertEqual(res["sweep_points"], 6)
        self.assertGreaterEqual(res["select_changes"], 3)
        self.assertEqual(res["backpower_violations"], 0)

    @unittest.skipUnless(
        shutil.which("iverilog") and shutil.which("vvp"),
        "iverilog/vvp required for live Verilog chip_top co-simulation",
    )
    def test_slot_a_live_verilog_chip_top_hil_cosim(self) -> None:
        res = hil.run_slot_a_hil_scenario(self.wire_map, REPO_ROOT)
        self.assertEqual(res["slot_tag"], "slot_a")
        self.assertEqual(res["slot_id_hex"], "0xA0")
        self.assertEqual(res["efuse_id_hex"], "0xE8")
        self.assertEqual(res["antifuse_busy_transition"], [1, 0])
        self.assertGreater(res["sclk_rising_edges"], 800)
        self.assertGreater(res["vvp_pin_packets"], 1500)
        self.assertGreater(res["miso_high_z_observations"], 50)
        self.assertEqual(len(res["trng_words_hex"]), 2)
        self.assertNotEqual(res["trng_words_hex"][0], res["trng_words_hex"][1])
        self.assertEqual(res["backpower_violations"], 0)

    @unittest.skipUnless(
        shutil.which("iverilog") and shutil.which("vvp"),
        "iverilog/vvp required for live Verilog chip_top co-simulation",
    )
    def test_slot_b_live_verilog_chip_top_hil_cosim(self) -> None:
        res = hil.run_slot_b_hil_scenario(self.wire_map, REPO_ROOT)
        self.assertEqual(res["slot_tag"], "slot_b")
        self.assertEqual(res["slot_id_hex"], "0xB0")
        self.assertEqual(res["efuse_id_hex"], "0xEB")
        self.assertEqual(res["efuse_high_row_blown"], 217)
        self.assertEqual(res["pdn_square_phases"], [0, 15])
        self.assertEqual(set(res["pdn_prbs_samples"]), {0, 10})
        self.assertEqual(res["antifuse_busy_transition"], [1, 0])
        self.assertGreater(res["sclk_rising_edges"], 800)
        self.assertGreater(res["vvp_pin_packets"], 1500)
        self.assertGreater(res["miso_high_z_observations"], 50)
        self.assertEqual(res["backpower_violations"], 0)


if __name__ == "__main__":
    unittest.main()
