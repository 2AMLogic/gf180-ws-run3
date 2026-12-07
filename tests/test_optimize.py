"""Pin the selection rules of floorplan/optimize.py on a small fixed table."""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "floorplan"))
import optimize  # noqa: E402


def row(id, area, pads, value, requires=""):
    r = {
        "id": id,
        "area_mm2": str(area),
        "ring_pads": str(pads),
        "decides": str(value),
        "novel": "0",
        "power": "0",
        "ready": "1",
        "requires": requires,
    }
    r["area"] = float(area)
    r["pads"] = pads
    r["value"] = float(value)
    r["req"] = [x for x in requires.split(";") if x]
    return r


class SolveTest(unittest.TestCase):
    def test_prerequisite_is_enforced(self):
        rows = [row("base", 1, 0, 0), row("spec", 1, 0, 3, "base")]
        self.assertEqual(optimize.solve(rows, 2, 10)[1], {"base", "spec"})
        self.assertEqual(optimize.solve(rows, 1, 10)[1], set())

    def test_area_cap_binds(self):
        rows = [row("a", 2, 0, 5), row("b", 2, 0, 4)]
        self.assertEqual(optimize.solve(rows, 3, 10)[1], {"a"})

    def test_pad_cap_binds(self):
        rows = [row("a", 1, 3, 5), row("b", 1, 1, 4), row("c", 1, 1, 4)]
        self.assertEqual(optimize.solve(rows, 10, 3)[1], {"b", "c"})

    def test_committed_table_loads_and_fits_the_budget(self):
        rows = optimize.load(REPO_ROOT / "floorplan" / "experiments.csv")
        ids = {r["id"] for r in rows}
        for r in rows:
            self.assertTrue(set(r["req"]) <= ids, r["id"])
        _, sel, area, pads = optimize.solve(
            rows,
            optimize.CORE_MM2 * optimize.FILL,
            optimize.SIGNAL_PADS - optimize.SHARED_PADS,
        )
        self.assertLessEqual(area, optimize.CORE_MM2 * optimize.FILL)
        self.assertIn("sel-reg", sel)  # cryo-char infrastructure requires it
        self.assertIn("freq-cnt", sel)  # cryo-char RO and rf-char require it
        self.assertIn("cbcm-drv", sel)  # rf-char CBCM structures require it


if __name__ == "__main__":
    unittest.main()
