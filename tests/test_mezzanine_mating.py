# SPDX-License-Identifier: Apache-2.0
"""Overlay the wafer.space COB plug on the test board's J1 and check which pins meet.

The plug sits on the back of the COB. KiCad stores both sides as seen from the front,
so the COB layout, turned but never mirrored, lies on the board exactly as it mates.
This settles which physical corner is pin 1: turned a quarter, COB pin ``n`` lands on
board pin ``71 - n`` for all 70 pins. J1 is not keyed, so the other half turn fits too
and is wrong; the board's "COB 1" silkscreen mark must sit at the right corner.
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import board_pcb  # noqa: E402
from kicad_sexp import find_all, parse_sexp  # noqa: E402

COB = REPO_ROOT / "docs/board/upstream/1x1-mezzanine.kicad_pcb"
BOARD = REPO_ROOT / "board/board.kicad_pcb"
# The plug's rows are 0.185 mm nearer the centre line than the receptacle's; pitch is 0.40 mm.
MATE_TOLERANCE_MM = 0.2


def child(node: list, head: str) -> list | None:
    return next((n for n in node if isinstance(n, list) and n and n[0] == head), None)


def connector(path: Path, reference: str) -> tuple[str, tuple[float, float], dict]:
    """Return ``(layer, centre, {pin: offset from centre})`` of one 70-pin connector."""
    for fp in find_all(parse_sexp(path.read_text(encoding="utf-8"), path), "footprint"):
        if any(p[1:3] == ["Reference", reference] for p in fp if p[0] == "property"):
            break
    else:
        raise AssertionError(f"{reference} not in {path}")
    x0, y0, *rest = (float(v) for v in child(fp, "at")[1:])
    turn = math.radians(rest[0] if rest else 0.0)
    pads = {}
    for pad in fp:
        if pad[0] == "pad" and pad[1].isdigit():
            x, y = (float(v) for v in child(pad, "at")[1:3])
            pads[int(pad[1])] = (
                x0 + x * math.cos(turn) + y * math.sin(turn),
                y0 - x * math.sin(turn) + y * math.cos(turn),
            )
    cx = sum(p[0] for p in pads.values()) / len(pads)
    cy = sum(p[1] for p in pads.values()) / len(pads)
    return child(fp, "layer")[1], (cx, cy), {n: (x - cx, y - cy) for n, (x, y) in pads.items()}


def quarter_turns(point: tuple[float, float], turns: int) -> tuple[float, float]:
    x, y = point
    for _ in range(turns % 4):
        x, y = -y, x
    return x, y


class MezzanineMatingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cob_layer, self.cob_centre, self.cob = connector(COB, "U101")
        self.board_layer, self.board_centre, self.board = connector(BOARD, "J1")

    def meets(self, turns: int) -> dict[int, int] | None:
        """Return ``{COB pin: board pin}`` when all 70 contacts meet at this turn."""
        met = {}
        for pin, offset in self.cob.items():
            at = quarter_turns(offset, turns)
            near = min(self.board, key=lambda n: math.dist(at, self.board[n]))
            if math.dist(at, self.board[near]) > MATE_TOLERANCE_MM:
                return None
            met[pin] = near
        return met

    def test_every_cob_pin_meets_board_pin_71_minus_n(self) -> None:
        self.assertEqual((self.cob_layer, self.board_layer), ("B.Cu", "F.Cu"))
        self.assertEqual(sorted(self.cob), list(range(1, 71)))
        self.assertEqual(self.meets(1), {n: 71 - n for n in range(1, 71)})

    def test_only_the_half_turn_also_fits_and_it_is_wrong(self) -> None:
        self.assertIsNone(self.meets(0))
        self.assertIsNone(self.meets(2))
        self.assertTrue(all(n + m != 71 for n, m in self.meets(3).items()))

    def test_board_marks_the_corner_of_the_cob_printed_one(self) -> None:
        pcb = parse_sexp(COB.read_text(encoding="utf-8"), COB)
        ones = [t for t in find_all(pcb, "gr_text") if t[1] == "1" and child(t, "layer")[1] == "F.SilkS"]
        self.assertEqual(len(ones), 1)
        x, y = (float(v) for v in child(ones[0], "at")[1:3])
        one = quarter_turns((x - self.cob_centre[0], y - self.cob_centre[1]), 1)
        mark = tuple(m - c for m, c in zip(board_pcb.COB_ONE_MARK, self.board_centre))
        # Same quadrant as the "1", and outside the 16 x 14 mm COB so a fitted COB does not hide it.
        self.assertEqual([v > 0 for v in mark], [v > 0 for v in one])
        self.assertTrue(abs(mark[0]) > 8.0 and abs(mark[1]) > 7.0)
        dots = [
            tuple(float(v) for v in child(c, "center")[1:3])
            for c in find_all(parse_sexp(BOARD.read_text(encoding="utf-8"), BOARD), "gr_circle")
            if child(c, "layer")[1] == "F.SilkS"
        ]
        self.assertIn(board_pcb.COB_ONE_MARK, dots)


if __name__ == "__main__":
    unittest.main()
