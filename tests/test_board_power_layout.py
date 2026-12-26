# SPDX-License-Identifier: Apache-2.0
"""Check the routed motherboard, including geometry invisible to netlist comparison."""

from __future__ import annotations

import heapq
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_board_pcb import bp, get_pcb  # noqa: E402


class PowerLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcb = get_pcb()
        cls.pads = {f"{p['ref']}.{p['num']}": p for p in cls.pcb.pads}

    def front_path(self, start, end):
        """Find a continuous F.Cu track from pad center to pad center."""
        a, b = self.pads[start], self.pads[end]
        self.assertEqual(a["net"], b["net"])
        graph = {}
        for s in self.pcb.segments:
            if s["layer"] == "F.Cu" and s["net"] == a["net"]:
                u, v = (s["x1"], s["y1"]), (s["x2"], s["y2"])
                graph.setdefault(u, []).append(v)
                graph.setdefault(v, []).append(u)
        queue = [(0.0, (round(a["wx"], 4), round(a["wy"], 4)))]
        seen = set()
        while queue:
            length, here = heapq.heappop(queue)
            if math.dist(here, (b["wx"], b["wy"])) < 1e-5:
                return length
            if here not in seen:
                seen.add(here)
                for there in graph.get(here, []):
                    heapq.heappush(queue, (length + math.dist(here, there), there))
        self.fail(f"No direct top-layer path from {start} to {end}")

    def test_power_loops_stay_local(self):
        # Bound actual trace lengths (mm), including turns, on the released board.
        for start, end, limit in (
            ("U2.4", "C1.1", 2.5), ("U2.1", "C2.1", 2), ("U2.6", "C2.2", 2),
            ("U2.6", "D15.1", 5.5), ("U2.6", "L1.1", 4), ("L1.2", "C3.1", 3.5),
            ("U3.1", "C20.1", 3), ("U3.2", "C20.1", 3.5), ("U3.7", "C4.1", 3.2),
            ("U3.10", "C5.1", 3), ("U3.9", "C5.1", 3), ("C5.1", "C23.1", 3),
            ("C5.2", "C23.2", 3), ("C4.2", "C5.2", 3), ("R37.2", "C5.2", 6.5),
            ("U4.6", "C24.1", 3), ("U4.10", "R41.1", 4), ("U4.9", "R41.2", 4),
            ("U5.8", "C25.1", 3), ("U6.8", "C26.1", 3),
            ("U7.1", "C22.1", 3), ("U7.5", "C21.1", 3),
            ("U1.28", "C12.1", 2.5), ("U1.29", "C12.1", 2.5),
            ("U1.16", "C13.1", 3), ("U1.32", "C14.1", 3), ("U1.48", "C15.1", 3),
            ("U1.64", "C16.1", 3), ("U1.1", "C17.1", 3),
            ("J1.17", "C7.1", 17), ("J1.25", "C8.1", 27), ("C7.1", "C6.1", 3.5),
        ):
            with self.subTest(start=start, end=end):
                self.assertLessEqual(self.front_path(start, end), limit)

    def test_outs_is_separate_until_c5(self):
        # LT3045 Fig. 3. DRC would accept a bridge between OUT and OUTS.
        sense, cap = self.pads["U3.9"], self.pads["C5.1"]
        y, left = sense["wy"], sense["wx"]
        right = cap["wx"] - cap["w"] / 2
        self.assertGreater(right, left)
        # The straight trace must enter the pad before turning towards its center.
        tracks = [s for s in self.pcb.segments if s["layer"] == "F.Cu" and s["net"] == sense["net"]]
        lead, = (s for s in tracks if (s["x1"], s["y1"]) == (left, y) and s["x2"] >= right and s["y2"] == y)
        # Ignore the last trace radius inside the junction at the capacitor.
        x_end = right - lead["w"]
        for s in tracks:
            if s is not lead:
                d = bp.seg_seg_dist(left, y, x_end, y, s["x1"], s["y1"], s["x2"], s["y2"])
                self.assertGreater(d, (s["w"] + lead["w"]) / 2, s)
        for v in self.pcb.vias:
            if v["net"] == sense["net"]:
                d = math.sqrt(bp.seg_dist_sq(left, y, right, y, v["x"], v["y"]))
                self.assertGreater(d, (v["size"] + lead["w"]) / 2, v)

    def test_source_labels_match_pads(self):
        for ref, pin_nets in (
            ("JP4", ["VDIE_REG", "VDIE_SRC", "VDIE_BENCH"]),
            ("J6", ["BENCH_VIN", "GND"]),
            ("J7", ["VDIE_BENCH", "GND"]),
        ):
            pads = [self.pads[f"{ref}.{i}"] for i in range(1, len(pin_nets) + 1)]
            self.assertEqual([p["net"] for p in pads], pin_nets)
            xs = [p["wx"] for p in pads]
            self.assertEqual(xs, sorted(xs, reverse=ref != "JP4"))
        for legend in ("1-2 3V3     2-3 J7", "DIE 3V3 / 3V6 MAX", "VIN 6-12V"):
            self.assertIn(f'(gr_text "{legend}"', self.pcb.text)

    def test_no_obsolete_options(self):
        self.assertTrue({"JP3", "JP5", "R38", *(f"U{i}" for i in range(10, 23))}.isdisjoint(self.pcb.footprints))
        self.assertFalse(any(n.startswith("CTRL_") for n in self.pcb.nets_by_id.values()))
