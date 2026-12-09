# SPDX-License-Identifier: Apache-2.0
"""Verify the three padring-corner optical art macros in macros_5v.yaml and macros_3v3.yaml."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MACRO_CONFIGS = ("macros_5v.yaml", "macros_3v3.yaml")

DIE_W, DIE_H = 3932.0, 5122.0
CORE_X0, CORE_Y0, CORE_X1, CORE_Y1 = 442.40, 442.96, 3490.48, 4680.48

CORNER_ART_MACROS = {
    "wafer_space_logo": "gf180_chip_art__wafer_space_171",
    "corner_swatch": "gf180_chip_art__corner_swatch",
    "owl_logo": "gf180_chip_art__owl_166",
}


def _eval_coord(token: str) -> float:
    s = token.strip().strip('"').strip("'")
    if s.startswith("expr::"):
        expr = (
            s[len("expr::") :]
            .replace("$DIE_AREA[2]", str(DIE_W))
            .replace("$DIE_AREA[3]", str(DIE_H))
        )
        return float(eval(expr, {"__builtins__": {}}, {}))  # noqa: S307
    return float(s)


def art_location(config: str, inst_name: str) -> tuple[float, float]:
    text = (REPO_ROOT / "librelane" / "macros" / config).read_text(encoding="utf-8")
    m = re.search(
        rf"^\s+{re.escape(inst_name)}:\s*\n\s+location:\s*\[([^,]+),\s*(.+)\]\s*$",
        text,
        re.M,
    )
    if m is None:
        raise AssertionError(f"{config} has no {inst_name} instance location")
    return _eval_coord(m.group(1)), _eval_coord(m.group(2))


def macro_size(macro_name: str) -> tuple[float, float]:
    lef = REPO_ROOT / "ip" / macro_name / "lef" / f"{macro_name}.lef"
    m = re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", lef.read_text(encoding="utf-8"))
    assert m, f"{macro_name} LEF has no SIZE"
    return float(m.group(1)), float(m.group(2))


class CornerArtPlacementTest(unittest.TestCase):
    def test_both_macro_configs_pin_identical_corner_art_locations(self) -> None:
        for inst_name in CORNER_ART_MACROS:
            self.assertEqual(
                art_location(MACRO_CONFIGS[0], inst_name),
                art_location(MACRO_CONFIGS[1], inst_name),
                inst_name,
            )

    def test_corner_art_footprints_lie_inside_die_and_outside_core_area(self) -> None:
        for inst_name, macro_name in CORNER_ART_MACROS.items():
            x0, y0 = art_location(MACRO_CONFIGS[0], inst_name)
            w, h = macro_size(macro_name)
            x1, y1 = x0 + w, y0 + h
            self.assertTrue(
                0.0 <= x0 and x1 <= DIE_W and 0.0 <= y0 and y1 <= DIE_H,
                f"{inst_name} ({x0},{y0})..({x1},{y1}) exceeds die boundary",
            )
            overlaps_core = not (
                x1 <= CORE_X0 or x0 >= CORE_X1 or y1 <= CORE_Y0 or y0 >= CORE_Y1
            )
            self.assertFalse(
                overlaps_core,
                f"{inst_name} ({x0},{y0})..({x1},{y1}) intrudes into CORE_AREA",
            )


if __name__ == "__main__":
    unittest.main()
