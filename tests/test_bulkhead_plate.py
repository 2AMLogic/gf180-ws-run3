# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/bulkhead_plate.py and board/fab/bulkhead/*.

Verifies the TOJOIN MS4345-C (P/N 60.06.050.0075, 144.0 x 57.0 mm, 12-hole) CNC / laser-cut
bare-metal 5-channel Passive BJ78 3-Lug Triax Faraday Bulkhead Plate (DXF, SVG, BOM, and
watertight 2-manifold 3D-printable D3 fit-check STL gauge) using the Python standard library.
"""

from __future__ import annotations

from collections import Counter
import csv
import importlib.util
import math
import struct
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

_bp_spec = importlib.util.spec_from_file_location(
    "bulkhead_plate", SCRIPTS_DIR / "bulkhead_plate.py"
)
bp = importlib.util.module_from_spec(_bp_spec)
sys.modules["bulkhead_plate"] = bp
_bp_spec.loader.exec_module(bp)

BOARD_DIR = REPO_ROOT / "board"
FAB_DIR = BOARD_DIR / "fab" / "bulkhead"
SCRIPT_FILE = SCRIPTS_DIR / "bulkhead_plate.py"


def _parse_dxf_entities(dxf_text: str) -> tuple[dict[str, list[tuple[int, str]]], list[tuple[str, dict[int, str]]]]:
    raw_lines = [ln.strip() for ln in dxf_text.splitlines()]
    if len(raw_lines) % 2 != 0:
        raise AssertionError("DXF must have even number of code/value lines")
    pairs = [(int(raw_lines[i]), raw_lines[i + 1]) for i in range(0, len(raw_lines), 2)]

    header_vars: dict[str, list[tuple[int, str]]] = {}
    entities: list[tuple[str, dict[int, str]]] = []
    section = ""
    idx = 0
    while idx < len(pairs):
        code, val = pairs[idx]
        if code == 0 and val == "SECTION":
            _, section = pairs[idx + 1]
            idx += 2
            continue
        if code == 0 and val == "ENDSEC":
            section = ""
            idx += 1
            continue
        if section == "HEADER" and code == 9:
            vname = val
            header_vars[vname] = []
            idx += 1
            while idx < len(pairs) and pairs[idx][0] not in (0, 9):
                header_vars[vname].append(pairs[idx])
                idx += 1
            continue
        if section == "ENTITIES" and code == 0:
            etype = val
            props: dict[int, str] = {}
            idx += 1
            while idx < len(pairs) and pairs[idx][0] != 0:
                props[pairs[idx][0]] = pairs[idx][1]
                idx += 1
            entities.append((etype, props))
            continue
        idx += 1
    return header_vars, entities


class BulkheadPlateTest(unittest.TestCase):
    def test_retired_bulkhead_pcb_artifacts_are_absent(self):
        for retired in (
            BOARD_DIR / "bulkhead.kicad_pcb",
            BOARD_DIR / "bulkhead.kicad_dru",
            BOARD_DIR / "bulkhead.kicad_pro",
            FAB_DIR / "bulkhead-drc.rpt",
            FAB_DIR / "bulkhead-pcb.pdf",
            FAB_DIR / "bulkhead.d356",
            FAB_DIR / "gerbers",
        ):
            self.assertFalse(retired.exists(), f"retired PCB artifact still present: {retired}")

    def test_check_mode_and_byte_for_byte_reproducibility(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_FILE), "--check"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("4 bulkhead metal-plate files are current", proc.stdout)

        gen = bp.generate()
        for fname, expected_bytes in gen.items():
            path = FAB_DIR / fname
            self.assertTrue(path.is_file(), fname)
            self.assertEqual(path.read_bytes(), expected_bytes, fname)

    def test_dxf_metric_r12_closed_loops_12_m3_holes_and_5_d3_cutouts(self):
        dxf_text = (FAB_DIR / "bulkhead-plate.dxf").read_text(encoding="utf-8")
        headers, entities = _parse_dxf_entities(dxf_text)

        self.assertEqual(headers["$ACADVER"], [(1, "AC1009")])
        self.assertEqual(headers["$INSUNITS"], [(70, "4")])  # 4 = millimeters
        self.assertEqual(headers["$MEASUREMENT"], [(70, "1")])  # 1 = metric

        # Strictly cut-only entities on layer "0": 4 perimeter lines + 5 D3 flat lines = 9 LINEs,
        # 12 M3 CIRCLEs, and 5 D3 ARCs (zero TEXT/DIMENSION clutter for instant CNC/laser quoting).
        type_counts = Counter(etype for etype, _ in entities)
        self.assertEqual(type_counts, {"LINE": 9, "CIRCLE": 12, "ARC": 5})
        for _etype, props in entities:
            self.assertEqual(props[8], "0")

        # Verify 12 M3 mounting circles (Ø3.40 mm ISO 273 Medium -> R = 1.70 mm)
        circles = [
            (round(float(p[10]), 3), round(float(p[20]), 3), round(float(p[40]), 3))
            for etype, p in entities
            if etype == "CIRCLE"
        ]
        expected_circles = [
            (round(hx, 3), round(hy, 3), 1.70) for _, hx, hy in bp.MOUNT_HOLES_MM
        ]
        self.assertEqual(sorted(circles), sorted(expected_circles))

        # Verify 4 outer rectangle lines form a closed 144.0 x 57.0 mm loop
        lines = [
            (
                float(p[10]),
                float(p[20]),
                float(p[11]),
                float(p[21]),
            )
            for etype, p in entities
            if etype == "LINE"
        ]
        outer_lines = [ln for ln in lines if ln[0] in (0.0, 144.0) and ln[2] in (0.0, 144.0) and (ln[1] in (0.0, 57.0)) and (ln[3] in (0.0, 57.0))]
        self.assertEqual(len(outer_lines), 4)

        # Verify 5 D3 cutouts: each ARC + vertical chord LINE forms an exact closed loop (< 1e-6 mm gap)
        d3_lines = [ln for ln in lines if ln not in outer_lines]
        self.assertEqual(len(d3_lines), 5)
        arcs = [p for etype, p in entities if etype == "ARC"]
        self.assertEqual(len(arcs), 5)

        r_flange = bp.BJ78_FLANGE_OD_MM / 2.0  # 9.27 mm
        r_nut_official = bp.NUT_ACROSS_CORNERS_MM / 2.0  # 8.2415 mm (9/16" hex nut)
        r_nut_oversized = (15.875 / math.cos(math.radians(30))) / 2.0  # 9.1654 mm (5/8" nut)

        for idx, ((_ch, exp_x, exp_y), arc_p, chord) in enumerate(
            zip(bp.TRIAX_CENTERS_MM, arcs, d3_lines)
        ):
            cx, cy, rad = float(arc_p[10]), float(arc_p[20]), float(arc_p[40])
            a0, a1 = math.radians(float(arc_p[50])), math.radians(float(arc_p[51]))
            self.assertAlmostEqual(cx, exp_x, places=5)
            self.assertAlmostEqual(cy, exp_y, places=5)
            self.assertAlmostEqual(rad, 6.425, places=5)

            # Flange & rear nut strictly clear the 110.0 x 25.0 mm MS4345-C interior aperture keep-in
            for check_r in (r_flange, r_nut_official, r_nut_oversized):
                self.assertGreaterEqual(cx - check_r, bp.APERTURE_KEEPIN_X0_MM, idx)
                self.assertLessEqual(cx + check_r, bp.APERTURE_KEEPIN_X1_MM, idx)
                self.assertGreaterEqual(cy - check_r, bp.APERTURE_KEEPIN_Y0_MM, idx)
                self.assertLessEqual(cy + check_r, bp.APERTURE_KEEPIN_Y1_MM, idx)

            # CCW arc sweeps 299.45 deg around -X (passing through cx - 6.415) and meets vertical chord at cx + 5.540
            arc_start = (cx + rad * math.cos(a0), cy + rad * math.sin(a0))
            arc_end = (cx + rad * math.cos(a1), cy + rad * math.sin(a1))
            lx0, ly0, lx1, ly1 = chord
            self.assertAlmostEqual(lx0, cx + 5.540, places=5)
            self.assertAlmostEqual(lx1, cx + 5.540, places=5)
            self.assertLess(math.hypot(arc_end[0] - lx0, arc_end[1] - ly0), 1e-6)
            self.assertLess(math.hypot(arc_start[0] - lx1, arc_start[1] - ly1), 1e-6)

    def test_svg_engineering_drawing_and_bom_csv(self):
        svg_text = (FAB_DIR / "bulkhead-plate.svg").read_text(encoding="utf-8")
        root = ET.fromstring(svg_text)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("DO NOT ANODIZE", svg_text)
        self.assertIn("144.00 ±0.20 mm", svg_text)
        self.assertIn("57.00 ±0.20 mm", svg_text)
        self.assertIn("Ø3.40 +0.10/-0.05 THRU | POS Ø0.15(M) | A | B | C", svg_text)
        self.assertIn("Ø12.85 +0.13/-0.05 THRU, 5.54 +0.10/-0.03 FLAT (+X) | POS Ø0.20(M) | A | B | C", svg_text)
        paths = [el for el in root.iter() if el.tag.endswith("path")]
        self.assertEqual(len(paths), 5)

        # Verify ASME Y14.5 GD&T fit math & etched label clearance off all M3 holes / screw heads / BJ78 flanges:
        # 1) M3 fixed-fastener MMC allowance: Ø3.35 MMC - Ø3.00 M3 = 0.35 mm >= 0.15 mm plate POS + 0.20 mm enclosure float
        m3_mmc = bp.MOUNT_HOLE_DIA_MM - bp.MOUNT_HOLE_TOL_MINUS_MM
        m3_lmc = bp.MOUNT_HOLE_DIA_MM + bp.MOUNT_HOLE_TOL_PLUS_MM
        self.assertGreaterEqual(m3_mmc - 3.00 - bp.MOUNT_HOLE_POS_TOL_DIA_MM, 0.20 - 1e-9)
        self.assertGreaterEqual(0.5 * (bp.M3_FASTENER_HEAD_OD_MM - m3_lmc), 1.05 - 1e-9)
        # 2) BJ78 1/2-28 UNEF-2A max major thread OD (12.672 mm) clears D3 MMC (Ø12.80 mm) by >= +0.12 mm
        d3_mmc = bp.D3_CUTOUT_DIA_MM - bp.D3_CUTOUT_TOL_MINUS_MM
        d3_lmc = bp.D3_CUTOUT_DIA_MM + bp.D3_CUTOUT_TOL_PLUS_MM
        self.assertGreaterEqual(d3_mmc - 12.672, 0.12)
        self.assertGreaterEqual(0.5 * (bp.BJ78_FLANGE_OD_MM - d3_lmc), 2.75)
        # 3) Etched title band (Y = 11.20 mm, half-height <= 0.80 mm) clears top M3 screw heads (R = 3.00 mm @ Y = 4.50)
        #    and BJ78 flanges (R = 9.27 mm @ Y = 28.50) by >= 2.90 mm
        etch_half_h = 0.75
        for _href, _hx, hy in bp.MOUNT_HOLES_MM:
            if hy < bp.ETCH_TITLE_Y_MM:
                self.assertGreaterEqual((bp.ETCH_TITLE_Y_MM - etch_half_h) - (hy + 0.5 * bp.M3_FASTENER_HEAD_OD_MM), 2.90)
        for _ch, _tx, ty in bp.TRIAX_CENTERS_MM:
            self.assertGreaterEqual((ty - 0.5 * bp.BJ78_FLANGE_OD_MM) - (bp.ETCH_TITLE_Y_MM + etch_half_h), 7.00)

        with (FAB_DIR / "bulkhead-bom.csv").open(encoding="utf-8", newline="") as f:
            bom = list(csv.DictReader(f))
        self.assertEqual([r["Refs"] for r in bom], ["MP1", "J1-J5"])
        self.assertEqual(bom[1]["Qty"], "5")

    def test_watertight_d3_fit_check_stl_without_j40(self):
        stl_bytes = (FAB_DIR / "bulkhead-fit-check.stl").read_bytes()
        ntri = struct.unpack("<I", stl_bytes[80:84])[0]
        self.assertEqual(len(stl_bytes), 84 + 50 * ntri)
        self.assertGreater(ntri, 1000)

        xs, ys, zs = [], [], []
        vol6 = 0.0
        edges = Counter()
        witness_edges = set()
        d3_flat_hits = set()
        expected_d3_flats = {round(bp.TRIAX_X0_MM + k * bp.TRIAX_PITCH_MM + 5.58, 2) for k in range(5)}

        for i in range(ntri):
            vals = struct.unpack("<12fH", stl_bytes[84 + 50 * i : 84 + 50 * (i + 1)])
            _, _, _, x0, y0, z0, x1, y1, z1, x2, y2, z2, _ = vals
            vertices = [(x0, y0, z0), (x1, y1, z1), (x2, y2, z2)]
            for a, b in zip(vertices, vertices[1:] + vertices[:1]):
                edges[a, b] += 1
            if x0 == x1 == x2 and round(x0, 2) in expected_d3_flats:
                d3_flat_hits.add(round(x0, 2))
            # Ensure old J40 holes at X = 123.00 mm are completely gone
            self.assertFalse(
                all(abs(vx - 123.0) < 0.8 and 26.0 < vy < 31.0 for vx, vy, _ in vertices)
                and min(z0, z1, z2) == 0.0
                and max(z0, z1, z2) == bp.PLATE_THICKNESS_MM
            )
            if max(z0, z1, z2) > bp.PLATE_THICKNESS_MM + 0.001:
                if math.isclose(max(z0, z1, z2), 2.8, abs_tol=1e-5):
                    if x0 == x1 == x2:
                        witness_edges.add(("x", x0))
                    if y0 == y1 == y2:
                        witness_edges.add(("y", y0))
            xs.extend([x0, x1, x2])
            ys.extend([y0, y1, y2])
            zs.extend([z0, z1, z2])
            vol6 += (
                x0 * (y1 * z2 - y2 * z1)
                - y0 * (x1 * z2 - x2 * z1)
                + z0 * (x1 * y2 - x2 * y1)
            )
        self.assertEqual(d3_flat_hits, expected_d3_flats)
        self.assertTrue({("x", 17), ("x", 127), ("y", 16), ("y", 41)} <= witness_edges)
        self.assertTrue(all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items()))
        self.assertAlmostEqual(min(xs), 0.0, places=3)
        self.assertAlmostEqual(max(xs), bp.BULKHEAD_WIDTH_MM, places=3)
        self.assertAlmostEqual(min(ys), 0.0, places=3)
        self.assertAlmostEqual(max(ys), bp.BULKHEAD_HEIGHT_MM, places=3)
        self.assertAlmostEqual(min(zs), 0.0, places=3)
        self.assertAlmostEqual(max(zs), bp.PLATE_THICKNESS_MM + 1.2, places=3)
        self.assertGreater(vol6 / 6.0, 10000.0)


if __name__ == "__main__":
    unittest.main()
