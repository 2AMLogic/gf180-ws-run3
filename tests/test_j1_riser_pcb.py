# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/j1_riser_pcb.py: the riser must be electrically and mechanically transparent."""

from __future__ import annotations

import csv
import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / "scripts"), str(REPO_ROOT / "tests")]

import j1_riser_pcb as riser  # noqa: E402
from pcb_common import point_in_poly  # noqa: E402
from test_cal_cob_pcb import ParsedCouponPcb, get_cal_pcb, get_motherboard_footprints  # noqa: E402


class J1RiserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pcb = ParsedCouponPcb(REPO_ROOT / "board/j1_riser.kicad_pcb")
        cls.board = get_motherboard_footprints()
        cls.top = {int(p["num"]): p for p in cls.pcb.footprints["J2"]["pads"] if p["num"].isdigit()}
        cls.bottom = {int(p["num"]): p for p in cls.pcb.footprints["J1"]["pads"] if p["num"].isdigit()}

    def test_files_are_current(self) -> None:
        self.assertEqual(riser.main(["--check"]), 0)

    def test_top_socket_is_an_exact_copy_of_motherboard_j1(self) -> None:
        j1 = self.board["J1"]
        self.assertEqual(self.pcb.footprints["J2"]["fp_id"], j1["fp_id"])
        for n in range(1, 71):
            want, got = j1["pads"][n], self.top[n]
            self.assertAlmostEqual(got["wx"] - riser.CX, want["wx"] - j1["x"], places=4)
            self.assertAlmostEqual(got["wy"] - riser.CY, want["wy"] - j1["y"], places=4)
            if want["net"].startswith("SPARE"):
                self.assertTrue(got["net"].startswith("SPARE"), n)
            else:
                self.assertEqual(got["net"], want["net"], n)

    def test_bottom_plug_mates_straight_down_with_the_same_net(self) -> None:
        self.assertEqual(self.pcb.footprints["J1"]["side"], "B.Cu")
        plug = get_cal_pcb().footprints["J1"]["fp_id"]
        self.assertEqual(self.pcb.footprints["J1"]["fp_id"], plug)
        for n in range(1, 71):
            above, below = self.top[n], self.bottom[71 - n]
            self.assertAlmostEqual(above["wx"], below["wx"], places=4)
            self.assertGreater((above["wy"] - riser.CY) * (below["wy"] - riser.CY), 0)
            self.assertEqual(above["net"], below["net"], n)

    def test_every_pin_has_its_own_path(self) -> None:
        self.assertEqual(len(self.pcb.vias), 70)
        self.assertEqual(len({p["net"] for p in self.top.values()}), len(set(riser.pin_nets().values())))
        for n in range(1, 71):
            x, y = riser.via_at(n)
            net = self.top[n]["net"]
            self.assertTrue(
                any(math.dist((v["x"] - riser.CX, v["y"] - riser.CY), (x, y)) < 1e-3 and v["net"] == net
                    for v in self.pcb.vias), n)
            for pad, layer in ((self.top[n], "F.Cu"), (self.bottom[71 - n], "B.Cu")):
                self.assertTrue(
                    any(s["layer"] == layer and s["net"] == net
                        and math.dist((s["x1"], s["y1"]), (pad["wx"], pad["wy"])) < 1e-3
                        for s in self.pcb.segments), (n, layer))

    def test_no_foreign_via_touches_inner_copper(self) -> None:
        for net, shape in (("GND", riser.GND_FRAME), ("GUARD", riser.GUARD), (None, riser.CENTRE)):
            for v in self.pcb.vias:
                x, y = v["x"] - riser.CX, v["y"] - riser.CY
                self.assertFalse(point_in_poly(x, y, shape), (net, v))

    def test_notches_line_up_with_the_motherboard_standoff_holes(self) -> None:
        j1 = self.board["J1"]
        for ref, x in (("H5", 0.0), ("H6", riser.W)):
            hole = self.board[ref]
            self.assertAlmostEqual(hole["x"] - j1["x"], x - riser.CX)
            self.assertAlmostEqual(hole["y"] - j1["y"], riser.NOTCH_Y - riser.CY)
        # Turned by 180 degrees, the riser must miss both holes.
        self.assertGreaterEqual(abs((riser.W - riser.CX) - riser.CX), 2.0)

    def test_screws_and_board_clear_the_parts_around_them(self) -> None:
        j1 = self.board["J1"]
        x0, y0 = j1["x"] - riser.CX, j1["y"] - riser.CY
        for ref, fp in self.board.items():
            bx0, by0, bx1, by1 = fp["bbox"]
            if ref not in ("J1", "H5", "H6") and fp["side"] == "F.Cu":
                self.assertTrue(bx1 < x0 or bx0 > x0 + riser.W or by1 < y0 or by0 > y0 + riser.H, ref)
        # cal_cob mates upside down, which mirrors it left to right about J1. Nothing on its mating
        # side may sit above a screw head (up to 5 mm across).
        cal = get_cal_pcb()
        cj = cal.footprints["J1"]
        pads = [p for p in cal.pads if p["ref"] != "J1"]
        self.assertGreater(len(pads), 20)
        for screw_x in (-riser.CX, riser.W - riser.CX):
            for p in pads:
                dx, dy = -(p["wx"] - cj["x"]) - screw_x, (p["wy"] - cj["y"]) - (riser.NOTCH_Y - riser.CY)
                self.assertGreater(math.hypot(dx, dy) - math.hypot(p["w"], p["h"]) / 2, 2.5, p["ref"])

    def test_fabrication_files(self) -> None:
        report = (riser.FAB_DIR / "j1_riser-drc.rpt").read_text(encoding="utf-8")
        self.assertIn("** Found 0 DRC violations **", report)
        self.assertIn("** Found 0 unconnected pads **", report)
        with (riser.FAB_DIR / "j1_riser-jlcpcb-cpl.csv").open(encoding="utf-8", newline="") as f:
            self.assertEqual({r["Designator"]: r["Layer"] for r in csv.DictReader(f)}, {"J1": "Bottom", "J2": "Top"})
        with (riser.FAB_DIR / "j1_riser-jlcpcb-bom.csv").open(encoding="utf-8", newline="") as f:
            self.assertEqual(
                {r["Designator"]: r["LCSC Part #"] for r in csv.DictReader(f)}, {"J1": "C19089236", "J2": "C19089322"})


if __name__ == "__main__":
    unittest.main()
