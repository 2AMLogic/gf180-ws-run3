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
from board_pcb import seg_seg_dist  # noqa: E402
from kicad_sexp import find_all, value, values  # noqa: E402
from pcb_common import point_in_poly, seg_dist_sq  # noqa: E402
from test_cal_cob_pcb import ParsedCouponPcb, get_cal_pcb, get_motherboard_footprints  # noqa: E402


PROGRAMMING_NETS = {"VPP", "VPROG", "PUMP_OUT"}
# Radial acceptance limits in board/README.md, measured in the seated J1 mating frame (mm).
SCREW_AXIS_ERROR = 0.20 + 0.05  # measured locating pin position + pin-to-screw variation
PROFILE_ERROR = 0.15  # finished outline, including placement and mating play at either end
CLAMP_TARGETS = {"H5": (-16.0, 0.55), "H6": (18.0, 0.55)}


class J1RiserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pcb = ParsedCouponPcb(REPO_ROOT / "board/j1_riser.kicad_pcb")
        cls.board = get_motherboard_footprints()
        cls.top = {int(p["num"]): p for p in cls.pcb.footprints["J2"]["pads"] if p["num"].isdigit()}
        cls.bottom = {int(p["num"]): p for p in cls.pcb.footprints["J1"]["pads"] if p["num"].isdigit()}
        cls.notches = sorted(
            (arc for arc in find_all(cls.pcb.tree, "gr_arc") if value(arc, "layer") == "Edge.Cuts"),
            key=lambda arc: float(values(arc, "start")[0]),
        )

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
                        and abs(s["x1"] - pad["wx"]) <= pad["w"] / 2
                        and abs(s["y1"] - pad["wy"]) <= pad["h"] / 2
                        for s in self.pcb.segments), (n, layer))

    def test_vias_clear_committed_inner_fills(self) -> None:
        # Measure to the copper boundary, including annular rings on both inner layers.
        fills = find_all(self.pcb.tree, "filled_polygon")
        self.assertEqual({value(fill, "layer") for fill in fills}, {"In1.Cu", "In2.Cu"})
        for fill in fills:
            poly = [(float(p[1]), float(p[2])) for p in find_all(fill, "xy")]
            for v in self.pcb.vias:
                x, y = v["x"], v["y"]
                self.assertFalse(point_in_poly(x, y, poly), v)
                if v["net"] in PROGRAMMING_NETS:
                    distance = min(seg_dist_sq(*a, *b, x, y) for a, b in zip(poly, poly[1:] + poly[:1]))
                    self.assertGreaterEqual(math.sqrt(distance) - v["size"] / 2, 0.50, (v, value(fill, "layer")))

    def test_programming_clearance_between_routed_copper(self) -> None:
        dru = (riser.BOARD_DIR / "j1_riser.kicad_dru").read_text()
        self.assertIn("(constraint clearance (min 0.50mm))", dru)
        for net in PROGRAMMING_NETS:
            self.assertIn(f"A.NetName == '{net}'", dru)
        # A via is a zero-length segment with the radius of its annular ring.
        vias = [(v["net"], (v["x"], v["y"], v["x"], v["y"]), v["size"] / 2) for v in self.pcb.vias]
        for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
            copper = vias + [
                (s["net"], (s["x1"], s["y1"], s["x2"], s["y2"]), s["w"] / 2)
                for s in self.pcb.segments if s["layer"] == layer
            ]
            for net, segment, radius in copper:
                if net not in PROGRAMMING_NETS:
                    continue
                for other, path, other_radius in copper:
                    if other != net:
                        gap = seg_seg_dist(*segment, *path) - radius - other_radius
                        self.assertGreaterEqual(gap, 0.50 - 1e-6, (layer, net, other, segment, path))

    def test_programming_via_to_pad_clearance_includes_both_connectors(self) -> None:
        for v in self.pcb.vias:
            for p in self.pcb.pads:
                if v["net"] == p["net"] or PROGRAMMING_NETS.isdisjoint((v["net"], p["net"])):
                    continue
                dx = max(0, abs(v["x"] - p["wx"]) - p["w"] / 2)
                dy = max(0, abs(v["y"] - p["wy"]) - p["h"] / 2)
                self.assertGreaterEqual(math.hypot(dx, dy) - v["size"] / 2, 0.50 - 1e-6, (v, p))

    def test_pitch_exception_covers_only_short_pad_attached_tracks(self) -> None:
        group, = [g for g in find_all(self.pcb.tree, "group") if g[1] == "pad_necks"]
        tracks = {value(s, "uuid"): s for s in find_all(self.pcb.tree, "segment")}
        expected = []
        for row in (self.top, self.bottom):
            hv_pins = [n for n, p in row.items() if p["net"] in PROGRAMMING_NETS]
            expected.extend((p["ref"], p["num"]) for n, p in row.items() if any(abs(n - hv) <= 1 for hv in hv_pins))
        attached = []
        for uid in values(group, "members"):
            track = tracks[uid]
            start = tuple(map(float, values(track, "start")))
            end = tuple(map(float, values(track, "end")))
            self.assertLessEqual(math.dist(start, end), 0.60 + 1e-6)
            net = self.pcb.nets_by_id[int(value(track, "net"))]
            pad, = [p for p in self.pcb.pads if p["net"] == net and value(track, "layer") in p["layers"]
                    and abs(start[0] - p["wx"]) <= p["w"] / 2 and abs(start[1] - p["wy"]) <= p["h"] / 2]
            attached.append((pad["ref"], pad["num"]))
        self.assertCountEqual(attached, expected)

    def test_clamp_fit_and_capture_at_both_ends(self) -> None:
        plug = self.pcb.footprints["J1"]
        socket = self.board["J1"]
        self.assertEqual(len(self.notches), 2)
        for (ref, (x, y)), arc in zip(CLAMP_TARGETS.items(), self.notches):
            with self.subTest(ref=ref):
                self.assertAlmostEqual(self.board[ref]["x"] - socket["x"], x)
                self.assertAlmostEqual(self.board[ref]["y"] - socket["y"], y)
                x1, y1 = map(float, values(arc, "start"))
                xm, ym = map(float, values(arc, "mid"))
                x2, y2 = map(float, values(arc, "end"))
                radius = abs(y2 - y1) / 2
                self.assertAlmostEqual(x1, x2)
                self.assertAlmostEqual(x1 - plug["x"], x)
                self.assertAlmostEqual(ym, (y1 + y2) / 2)
                self.assertAlmostEqual(ym - plug["y"], y)
                self.assertAlmostEqual(xm - x1, radius if ref == "H5" else -radius)

                # Any direction of installed screw offset and finished profile error.
                error = SCREW_AXIS_ERROR + PROFILE_ERROR
                self.assertGreaterEqual(radius - error - 1.00, 0.15 - 1e-9)
                self.assertGreaterEqual(2.20 - (radius + error), 0.25 - 1e-9)
                # A 0.10 mm square of laminate at the nearer notch shoulder lies on
                # the flat standoff face even when the axis moves towards the open end.
                shoulder = math.hypot(PROFILE_ERROR + 0.10 + SCREW_AXIS_ERROR,
                                      radius + PROFILE_ERROR + 0.10)
                self.assertLess(shoulder, 1.90)

    def test_two_inward_screws_clear_the_laminate_between_the_notches(self) -> None:
        west_tip, east_tip = (float(values(arc, "mid")[0]) for arc in self.notches)
        max_laminate = east_tip - west_tip + 2 * PROFILE_ERROR
        hole_pitch = self.board["H6"]["x"] - self.board["H5"]["x"]
        min_gap_between_shanks = hole_pitch - 2 * SCREW_AXIS_ERROR - 2.00
        self.assertGreaterEqual(min_gap_between_shanks - max_laminate, 0.30 - 1e-9)

    def test_reversed_riser_blocks_the_h5_screw(self) -> None:
        # Rotate the deepest point of the east notch 180° about the mating plug.
        # Even the westernmost H5 axis then lands in solid laminate beyond that cut.
        plug = self.pcb.footprints["J1"]
        east_tip = float(values(self.notches[1], "mid")[0])
        reversed_tip_x = plug["x"] - east_tip
        h5_x = self.board["H5"]["x"] - self.board["J1"]["x"]
        self.assertGreater(h5_x - SCREW_AXIS_ERROR, reversed_tip_x + PROFILE_ERROR)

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
        for screw_x, screw_y in CLAMP_TARGETS.values():
            for p in pads:
                dx, dy = -(p["wx"] - cj["x"]) - screw_x, (p["wy"] - cj["y"]) - screw_y
                self.assertGreater(math.hypot(dx, dy) - math.hypot(p["w"], p["h"]) / 2,
                                   2.5 + SCREW_AXIS_ERROR, p["ref"])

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
