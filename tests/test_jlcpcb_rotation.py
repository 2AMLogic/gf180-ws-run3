# SPDX-License-Identifier: Apache-2.0
"""Check that each part's JLCPCB rotation puts its pins on the right pads.

``docs/board/jlcpcb-pin-positions.csv`` records where JLCPCB's library footprint of each
part has some of its pins, usually the first two and the last, at rotation 0 and relative to
the part centre (EasyEDA component data). The mezzanine connectors use the ends of the first
row, because the library counts the second row from the other end. Pins are named by KiCad pad: on diodes and LEDs pad 1 is the
cathode, whatever number the library gives it. Turning those points by the rotation in the
placement file must give the pad positions on the board. This is the library's data; the
placement preview at order time is still the last check.
"""

from __future__ import annotations

import csv
import math
import re
import sys
import unittest
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from kicad_sexp import find_all, parse_sexp  # noqa: E402

PINS = REPO_ROOT / "docs/board/jlcpcb-pin-positions.csv"
BOARDS = {
    "board": (REPO_ROOT / "board/board.kicad_pcb", REPO_ROOT / "board/fab/board-jlcpcb"),
    "cal_cob": (REPO_ROOT / "board/cal_cob.kicad_pcb", REPO_ROOT / "board/fab/cal_cob/cal_cob-jlcpcb"),
}
# Land patterns differ a little between KiCad and the library; a wrong quarter turn is far more.
TOLERANCE_MM = 0.75
UNPOLARISED = re.compile(r"(R|C|L)\d+$")


def read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def pad_offsets(path: Path) -> dict[str, dict[str, tuple[float, float]]]:
    """Return ``{reference: {pad: offset from the footprint origin, as placed}}``."""
    out = {}
    for fp in find_all(parse_sexp(path.read_text(encoding="utf-8"), path), "footprint"):
        ref = next(p[2] for p in fp if p[0] == "property" and p[1] == "Reference")
        at = next(p for p in fp if p[0] == "at")
        turn = math.radians(float(at[3]) if len(at) > 3 else 0.0)
        out[ref] = {}
        for pad in fp:
            if pad[0] == "pad":
                x, y = (float(v) for v in next(p for p in pad if isinstance(p, list) and p[0] == "at")[1:3])
                out[ref].setdefault(
                    pad[1],
                    (x * math.cos(turn) + y * math.sin(turn), -x * math.sin(turn) + y * math.cos(turn)),
                )
    return out


class JlcpcbRotationTest(unittest.TestCase):
    def test_every_polarised_part_lands_on_its_pads(self) -> None:
        library = defaultdict(dict)
        for row in read(PINS):
            library[row["LCSC"]][row["KiCadPad"]] = (float(row["X_mm"]), float(row["Y_mm"]))
        for name, (pcb, fab) in BOARDS.items():
            pads = pad_offsets(pcb)
            code = {
                ref: row["LCSC Part #"]
                for row in read(Path(f"{fab}-bom.csv"))
                for ref in row["Designator"].split(",")
            }
            checked = 0
            for row in read(Path(f"{fab}-cpl.csv")):
                ref = row["Designator"]
                if UNPOLARISED.match(ref) and code[ref] not in library:
                    continue
                with self.subTest(board=name, ref=ref, lcsc=code[ref]):
                    pins = library[code[ref]]
                    self.assertGreaterEqual(len(pins), 2, "no recorded pin positions")
                    turn = math.radians(float(row["Rotation"]))
                    for pad, (x, y) in pins.items():
                        placed = (x * math.cos(turn) + y * math.sin(turn), -x * math.sin(turn) + y * math.cos(turn))
                        self.assertLess(math.dist(placed, pads[ref][pad]), TOLERANCE_MM, f"pad {pad}")
                checked += 1
            self.assertGreaterEqual(checked, 4)


if __name__ == "__main__":
    unittest.main()
