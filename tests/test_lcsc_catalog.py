# SPDX-License-Identifier: Apache-2.0
"""Check every LCSC code we order against what LCSC says that code is.

``docs/board/lcsc-catalog.csv`` records the live LCSC record (part number, package,
description) of each code. A code that is absent, has the wrong package, or has the
wrong value or part number fails here, before JLCPCB fits the wrong part. To add a
code, copy its row from the LCSC product page; never write the row from the BOM.
"""

from __future__ import annotations

import csv
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import board_schematic  # noqa: E402

CATALOG = REPO_ROOT / "docs/board/lcsc-catalog.csv"
BOMS = (
    REPO_ROOT / "board/fab/board-jlcpcb-bom.csv",
    REPO_ROOT / "board/fab/cal_cob/cal_cob-jlcpcb-bom.csv",
)
# Board values that are not themselves (part of) the manufacturer part number.
MPN_BY_VALUE = {
    "70pin_mezzanine_motherboard": "HC-PBB40C-70DS-0.4V-4.0-02",
    "25MHz": "X322525MOB4SI",
    "22uH": "SRN6045TA-220M",
    "GREEN": "KT-0603G",
    "GREEN_SPI": "KT-0603G",
    "YELLOW": "KT-0603Y",
    "RED": "KT-0603R",
    "USB_A": "1050570001",
}
# KiCad footprint fragment -> LCSC package fragment.
PACKAGES = {
    "SOT-23-6": "SOT-23-6",
    "SOT-23-5": "SOT-25-5",
    "SOT-23": "SOT-23",
    "D_SOD-323": "SOD-323",
    "D_SMA": "SMA",
    "LQFP-64": "LQFP-64",
    "QFN-28": "QFPN-28",
    "TSSOP-16": "TSSOP-16",
    "TSSOP-10_3x3mm": "VSSOP-10",
    "SOIC-8": "SOIC-8",
    "DFN-10": "DFN-10",
}
SCALE = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "M": 1e6, "G": 1e9}


def board_value(text: str) -> tuple[str, float] | None:
    """Return ``(kind, SI value)`` of an R or C value such as ``0R082``, ``4.7k`` or ``10u/25V``."""
    if m := re.match(r"(\d+)R(\d*)$", text):
        return "R", float(f"{m[1]}.{m[2] or 0}")
    if m := re.match(r"([\d.]+)([kMGpnu])(?=$|[_/])", text):
        return ("R" if m[2] in "kMG" else "C"), float(m[1]) * SCALE[m[2]]
    return None


def catalog_value(description: str, kind: str) -> float | None:
    unit = "Ω" if kind == "R" else "F"
    m = re.search(rf"(?<![\d.@±])([\d.]+)([pnumkMG]?){unit}", description)
    return float(m[1]) * SCALE[m[2]] if m else None


def problem(value: str, footprint: str, code: str, catalog: dict) -> str | None:
    """Return why ``code`` is not ``value`` in ``footprint``, or ``None`` when it is."""
    row = catalog.get(code)
    if row is None:
        return f"{code} ({value}) is not in {CATALOG.name}"
    what = f"{code} is {row['MPN']} ({row['Package']}: {row['Description']}), not {value} in {footprint}"
    name = footprint.rsplit(":", 1)[-1]
    if m := re.match(r"(?:R|C|LED)_(\d{4})_", name):
        if row["Package"] != m[1]:
            return what
    elif m := re.match(r"PinHeader_(\d)x(\d\d)_.*_Vertical", name):
        rows, pins = int(m[1]), int(m[2])
        size = re.search(r"(\d)[xX*](\d+)P", row["MPN"] + "P")
        strip = size and rows == 1 and int(size[1]) == 1 and int(size[2]) == 40  # break-away
        if not size or not (strip or (int(size[1]), int(size[2])) == (rows, pins)):
            return what
        return what if re.search(r"Right Angle|Surface Mount", row["Description"]) or not row[
            "Package"
        ].startswith("Plugin") else None
    else:
        for fragment, package in PACKAGES.items():
            if fragment in name:
                if package not in row["Package"]:
                    return what
                break
    if parsed := board_value(value):
        got = catalog_value(row["Description"], parsed[0])
        if got is None or abs(got - parsed[1]) > 1e-6 * max(parsed[1], 1e-15):
            return what
        for tolerance in re.findall(r"_([\d.]+%)", value):
            if f"±{tolerance}" not in row["Description"]:
                return what
        return None
    if "SMA_" in name:
        return None if "SMA" in row["Description"] and row["MPN"] == "132134" else what
    return None if MPN_BY_VALUE.get(value, value) in row["MPN"] else what


def load_catalog() -> dict:
    with CATALOG.open(encoding="utf-8", newline="") as handle:
        return {row["LCSC"]: row for row in csv.DictReader(handle)}


class LcscCatalogTest(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = load_catalog()

    def test_schematic_codes_are_the_parts_they_claim(self) -> None:
        pairs = [(v, fp, c) for (v, fp), c in board_schematic.LCSC_BY_VALUE_FP.items()]
        pairs += [("", fp, c) for fp, c in board_schematic.LCSC_BY_FOOTPRINT.items()]
        for value, footprint, code in pairs:
            with self.subTest(code=code, value=value):
                self.assertIsNone(problem(value, footprint, code, self.catalog))

    def test_jlcpcb_bom_codes_are_the_parts_they_claim(self) -> None:
        for path in BOMS:
            with path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertTrue(rows)
            for row in rows:
                for value in row["Comment"].split("; "):
                    with self.subTest(bom=path.name, value=value):
                        self.assertIsNone(
                            problem(value, row["Footprint"], row["LCSC Part #"], self.catalog)
                        )

    def test_r56_rejects_the_one_percent_substitute(self) -> None:
        with BOMS[0].open(encoding="utf-8", newline="") as handle:
            (r56,) = (row for row in csv.DictReader(handle) if "R56" in row["Designator"].split(","))
        # Same nominal resistance and package: https://jlcpcb.com/partdetail/C218017
        substitute = {
            "C218017": {"MPN": "ARG03FTC4023", "Package": "0603", "Description": "402kΩ ±1%"}
        }
        self.assertIsNotNone(problem(r56["Comment"], r56["Footprint"], "C218017", substitute))

    def test_the_codes_that_were_once_wrong_are_rejected(self) -> None:
        def part(mpn: str, package: str, description: str) -> dict:
            return {"X": {"MPN": mpn, "Package": package, "Description": description}}

        r0603 = "R_0603_1608Metric"
        header = "PinHeader_1x02_P2.54mm_Vertical"
        cases = [
            ("STM32G431RBT6", "LQFP-64_10x10mm_P0.5mm", part("OR-357B-S-TP-G", "SMD-4P", "Optocoupler")),
            ("2.2k", r0603, part("0402WGF2201TCE", "0402", "2.2kΩ ±1%")),
            ("220R", "R_1206_3216Metric", part("1206W4F2490T5E", "1206", "249Ω ±1%")),
            ("100.0k_0.1%", r0603, part("PRS6020-470MT", "SMD,6x6mm", "47uH 559mΩ")),
            ("20.0k_0.1%", r0603, part("X", "0603", "20kΩ ±1%")),
            ("", header, part("HX PZ2.54-1x2P WZ", "Push-Pull,P=2.54mm", "Right Angle")),
            ("", "PinHeader_2x18_P2.54mm_Vertical", part("2541WV-2x16P", "Plugin,P=2.54mm", "2x16P")),
        ]
        for value, footprint, catalog in cases:
            with self.subTest(value=value, footprint=footprint):
                self.assertIsNotNone(problem(value, footprint, "X", catalog))


if __name__ == "__main__":
    unittest.main()
