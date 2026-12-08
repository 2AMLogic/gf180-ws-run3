"""The owl art macro is pinned on the standard-cell site grid, inside the
floorplan's reserve region, at the same location in both macro configs."""

import csv
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MACRO_CONFIGS = ("macros_5v.yaml", "macros_3v3.yaml")

# Die origin of the core and of the first standard-cell row (LibreLane's
# placement of the gf180mcu 7-track site, 0.56 x 3.92 um).
CORE_ORIGIN = (442.0, 442.0)
ROW_ORIGIN = (442.4, 442.96)
SITE = (0.56, 3.92)


def owl_location(config: str) -> tuple[float, float]:
    text = (REPO_ROOT / "librelane" / "macros" / config).read_text(encoding="utf-8")
    m = re.search(
        r"^\s+owl_art:\s*\n\s+location:\s*\[([\d.]+),\s*([\d.]+)\]", text, re.M
    )
    if m is None:
        raise AssertionError(f"{config} has no owl_art instance location")
    return float(m.group(1)), float(m.group(2))


def owl_size() -> tuple[float, float]:
    lef = REPO_ROOT / "ip/gf180_chip_art__owl_200/lef/gf180_chip_art__owl_200.lef"
    m = re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", lef.read_text(encoding="utf-8"))
    assert m, "owl LEF has no SIZE"
    return float(m.group(1)), float(m.group(2))


class OwlArtPlacementTest(unittest.TestCase):
    def test_both_macro_configs_pin_the_same_location(self):
        self.assertEqual(owl_location(MACRO_CONFIGS[0]), owl_location(MACRO_CONFIGS[1]))

    def test_location_is_on_the_site_grid(self):
        x, y = owl_location(MACRO_CONFIGS[0])
        for value, origin, pitch, axis in (
            (x, ROW_ORIGIN[0], SITE[0], "x"),
            (y, ROW_ORIGIN[1], SITE[1], "y"),
        ):
            steps = (value - origin) / pitch
            self.assertAlmostEqual(
                steps, round(steps), places=6, msg=f"{axis} {value} is off the site grid"
            )

    def test_footprint_lies_inside_the_reserve_region(self):
        x, y = owl_location(MACRO_CONFIGS[0])
        w, h = owl_size()
        x0, y0 = x - CORE_ORIGIN[0], y - CORE_ORIGIN[1]
        with (REPO_ROOT / "floorplan" / "regions.csv").open(encoding="utf-8") as f:
            reserve = next(r for r in csv.DictReader(f) if r["region"] == "reserve")
        rx0, ry0, rx1, ry1 = (float(reserve[k]) for k in ("x0", "y0", "x1", "y1"))
        self.assertTrue(
            rx0 <= x0 and x0 + w <= rx1 and ry0 <= y0 and y0 + h <= ry1,
            f"owl core {x0},{y0}..{x0 + w},{y0 + h} is outside reserve "
            f"{rx0},{ry0}..{rx1},{ry1}",
        )
        self.assertIn(f"{x0:g},{y0:g} to {x0 + w:g},{y0 + h:g}", reserve["note"])


if __name__ == "__main__":
    unittest.main()
