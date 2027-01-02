# SPDX-License-Identifier: Apache-2.0
"""Tests for the copper-contour tracer and the KiCad layer table and stack-up that the
board generators share.

Run from the repository root with:

    python3 -m unittest tests.test_pcb_common -v

Only the Python standard library is used.
"""

from __future__ import annotations

import collections
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from pcb_common import boundary_loops, keyhole_polygon, kicad_layers_setup  # noqa: E402

PLOTPARAMS = re.compile(r"\t\t\(pcbplotparams\n(?:.*\n)*?\t\t\)\n")
FIXTURE_BOARDS = (("board", "signal"), ("cal_cob", "signal"), ("j1_riser", "signal"), ("smu_triax", "power"))


class ContourError(Exception):
    """Stands in for each generator's own PcbError / CalCobError."""


def grid(rows: list[str]) -> list[list[bool]]:
    """``rows[ix][iy]`` is ``#`` where cell (ix, iy) carries copper."""
    return [[c == "#" for c in row] for row in rows]


def signed_area2(loop: list[tuple[int, int]]) -> int:
    return sum(
        loop[i][0] * loop[(i + 1) % len(loop)][1] - loop[(i + 1) % len(loop)][0] * loop[i][1]
        for i in range(len(loop))
    )


def four_connected(free: list[list[bool]]) -> bool:
    nx, ny = len(free), len(free[0])
    seen: set[tuple[int, int]] = set()
    components = 0
    for ix in range(nx):
        for iy in range(ny):
            if not free[ix][iy] or (ix, iy) in seen:
                continue
            components += 1
            seen.add((ix, iy))
            queue = collections.deque([(ix, iy)])
            while queue:
                x, y = queue.popleft()
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nxt = (x + dx, y + dy)
                    if 0 <= nxt[0] < nx and 0 <= nxt[1] < ny and free[nxt[0]][nxt[1]] and nxt not in seen:
                        seen.add(nxt)
                        queue.append(nxt)
    return components <= 1


class BoundaryLoopsTest(unittest.TestCase):
    def test_ring_keeps_copper_on_the_outer_loop_and_reverses_the_hole(self):
        outers, holes = boundary_loops(grid(["####", "#..#", "#..#", "####"]), ContourError)
        self.assertEqual(
            outers,
            [[
                (0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (4, 1), (4, 2), (4, 3),
                (4, 4), (3, 4), (2, 4), (1, 4), (0, 4), (0, 3), (0, 2), (0, 1),
            ]],
        )
        self.assertEqual(holes, [[(1, 1), (1, 2), (1, 3), (2, 3), (3, 3), (3, 2), (3, 1), (2, 1)]])
        self.assertEqual(signed_area2(outers[0]), 32)
        self.assertEqual(signed_area2(holes[0]), -8)

    def test_right_turn_pinches_touching_corners_apart(self):
        outers, holes = boundary_loops(grid(["#.", ".#"]), ContourError)
        self.assertEqual(outers, [[(0, 0), (1, 0), (1, 1), (0, 1)], [(1, 1), (2, 1), (2, 2), (1, 2)]])
        self.assertEqual(holes, [])

    def test_grid_without_copper_has_no_loops(self):
        self.assertEqual(boundary_loops(grid(["..", ".."]), ContourError), ([], []))
        self.assertEqual(boundary_loops([], ContourError), ([], []))


class KeyholePolygonTest(unittest.TestCase):
    def test_hole_joins_the_outer_loop_through_a_repeated_turnaround_vertex(self):
        outers, holes = boundary_loops(grid(["####", "#..#", "#..#", "####"]), ContourError)
        polygon = keyhole_polygon(outers[0], holes, ContourError)
        self.assertEqual(
            polygon,
            [(0, 0), (4, 0), (4, 4), (0, 4), (0, 1), (1, 1), (1, 3), (3, 3), (3, 1), (0, 1)],
        )
        self.assertEqual(polygon[4], polygon[-1])
        self.assertEqual(signed_area2(polygon), 24)

    def test_each_hole_keeps_its_own_turnaround(self):
        outers, holes = boundary_loops(grid(["#####", "#.#.#", "#####"]), ContourError)
        self.assertEqual(len(holes), 2)
        polygon = keyhole_polygon(outers[0], holes, ContourError)
        self.assertEqual(
            polygon,
            [
                (0, 0), (3, 0), (3, 5), (0, 5),
                (0, 3), (1, 3), (1, 4), (2, 4), (2, 3), (0, 3),
                (0, 1), (1, 1), (1, 2), (2, 2), (2, 1), (0, 1),
            ],
        )
        self.assertEqual(polygon.count((0, 3)), 2)
        self.assertEqual(polygon.count((0, 1)), 2)
        self.assertEqual(signed_area2(polygon), 26)

    def test_reversal_at_an_internal_pinch_is_not_compressed_away(self):
        outers, holes = boundary_loops(grid(["###", "#.#", "##."]), ContourError)
        polygon = keyhole_polygon(outers[0], holes, ContourError)
        self.assertEqual(
            polygon,
            [(0, 0), (3, 0), (3, 2), (2, 2), (2, 1), (1, 1), (1, 2), (2, 2), (2, 3), (0, 3), (0, 1)],
        )
        self.assertEqual(polygon.count((2, 2)), 2)
        self.assertEqual(signed_area2(polygon), 14)

    def test_keyhole_ray_that_misses_the_boundary_raises_the_callers_error(self):
        hole = [(2, 1), (2, 2), (1, 2), (1, 1)]
        with self.assertRaisesRegex(ContourError, r"keyhole ray from \(1,1\) missed In1\.Cu boundary"):
            keyhole_polygon([(0, 0), (3, 0), (3, 3), (0, 3)], [hole], ContourError)


class ContourInvariantTest(unittest.TestCase):
    def test_every_four_connected_4x4_mask_traces_to_a_polygon_of_its_own_area(self):
        checked = 0
        for bits in range(1 << 16):
            free = [[bool(bits >> (ix * 4 + iy) & 1) for iy in range(4)] for ix in range(4)]
            cells = sum(sum(col) for col in free)
            if not cells or not four_connected(free):
                continue
            checked += 1
            outers, holes = boundary_loops(free, ContourError)
            self.assertEqual(len(outers), 1, bits)
            for loop in outers + holes:
                self.assertNotEqual(signed_area2(loop), 0, (bits, loop))
                for i, (x, y) in enumerate(loop):
                    nxt_x, nxt_y = loop[(i + 1) % len(loop)]
                    self.assertEqual(abs(nxt_x - x) + abs(nxt_y - y), 1, (bits, loop))
            self.assertEqual(sum(signed_area2(loop) for loop in outers + holes), 2 * cells, bits)

            polygon = keyhole_polygon(outers[0], holes, ContourError)
            self.assertEqual(signed_area2(polygon), 2 * cells, bits)
            for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
                self.assertEqual((x1 == x2) != (y1 == y2), True, (bits, polygon))
        self.assertEqual(checked, 11506)


class LayerStackupTest(unittest.TestCase):
    def test_every_committed_board_carries_the_shared_block(self):
        for name, role in FIXTURE_BOARDS:
            text = (REPO_ROOT / "board" / f"{name}.kicad_pcb").read_text(encoding="utf-8")
            with self.subTest(board=name):
                self.assertEqual(bool(PLOTPARAMS.search(text)), name == "board")
                self.assertIn(kicad_layers_setup(in2_role=role), PLOTPARAMS.sub("", text))

    def test_only_the_in2_role_and_the_setup_extras_vary(self):
        signal = kicad_layers_setup(in2_role="signal")
        self.assertEqual(
            kicad_layers_setup(in2_role="power"), signal.replace('(2 "In2.Cu" signal)', '(2 "In2.Cu" power)')
        )
        self.assertEqual(
            kicad_layers_setup(in2_role="signal", plotparams="(pcbplotparams\n\t(svgprecision 4)\n)\n"),
            signal[:-2] + "\t\t(pcbplotparams\n\t\t\t(svgprecision 4)\n\t\t)\n\t)",
        )


if __name__ == "__main__":
    unittest.main()
