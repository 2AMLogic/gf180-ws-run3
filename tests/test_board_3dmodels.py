# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the self-contained 3D VRML component model library across all 3 Run 3 PCBs."""

from __future__ import annotations

import csv
import math
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import board_3dmodels as b3d  # noqa: E402
from kicad_sexp import find_all, parse_sexp, value, values  # noqa: E402

BOARD_DIR = REPO_ROOT / "board"
LIB_DIR = BOARD_DIR / "lib"
MODELS_DIR = LIB_DIR / "3dmodels"

NON_BODY_FOOTPRINT_STEMS = frozenset(
    {
        "Fiducial_1mm_Mask2mm",
        "Fiducial_1mm_Mask3mm",
        "MountingHole_2.2mm_M2",
        "MountingHole_3.2mm_M3",
        "MountingHole_3.2mm_M3_Pad",
        "TestPoint_THTPad_D1.5mm_Drill0.7mm",
    }
)


def _parse_wrl_bbox_and_faces(wrl_path: Path) -> tuple[tuple[float, float, float, float, float, float], int, int]:
    """Validate VRML 2.0 syntax, vertex indices, and return (xmin, xmax, ymin, ymax, zmin, zmax) in mm."""
    text = wrl_path.read_text(encoding="utf-8")
    if not text.startswith("#VRML V2.0 utf8\n"):
        raise AssertionError(f"{wrl_path.name} missing '#VRML V2.0 utf8' header")

    point_blocks = re.findall(r"point\s*\[\s*(.*?)\s*\]", text, re.S)
    index_blocks = re.findall(r"coordIndex\s*\[\s*(.*?)\s*\]", text, re.S)
    if not point_blocks or len(point_blocks) != len(index_blocks):
        raise AssertionError(f"{wrl_path.name}: mismatched point/coordIndex blocks")

    all_x: list[float] = []
    all_y: list[float] = []
    all_z: list[float] = []
    total_verts = 0
    total_faces = 0

    for p_blk, idx_blk in zip(point_blocks, index_blocks):
        verts: list[tuple[float, float, float]] = []
        for raw_pt in p_blk.split(","):
            tok = raw_pt.strip()
            if not tok:
                continue
            parts = tok.split()
            if len(parts) != 3:
                raise AssertionError(f"{wrl_path.name}: malformed vertex {tok!r}")
            vx, vy, vz = (float(parts[0]), float(parts[1]), float(parts[2]))
            if not (math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz)):
                raise AssertionError(f"{wrl_path.name}: non-finite vertex {(vx, vy, vz)}")
            verts.append((vx, vy, vz))
            all_x.append(vx * b3d.MM_PER_WRL_UNIT)
            all_y.append(vy * b3d.MM_PER_WRL_UNIT)
            all_z.append(vz * b3d.MM_PER_WRL_UNIT)

        if not verts:
            raise AssertionError(f"{wrl_path.name}: empty Coordinate.point block")
        total_verts += len(verts)

        raw_indices = [int(tok.strip()) for tok in idx_blk.replace("\n", ",").split(",") if tok.strip()]
        if not raw_indices or raw_indices[-1] != -1:
            raise AssertionError(f"{wrl_path.name}: coordIndex must end with -1")
        cur_face: list[int] = []
        for idx in raw_indices:
            if idx == -1:
                if len(cur_face) < 3:
                    raise AssertionError(f"{wrl_path.name}: degenerate face {cur_face}")
                total_faces += 1
                cur_face = []
            else:
                if not (0 <= idx < len(verts)):
                    raise AssertionError(
                        f"{wrl_path.name}: out-of-range vertex index {idx} (n={len(verts)})"
                    )
                cur_face.append(idx)

    bbox_mm = (min(all_x), max(all_x), min(all_y), max(all_y), min(all_z), max(all_z))
    return bbox_mm, total_verts, total_faces


class Board3DModelsTests(unittest.TestCase):
    def test_generator_check_is_byte_for_byte_current(self):
        rc = b3d.main(["--check", "--quiet"])
        self.assertEqual(rc, 0, "board/lib/3dmodels/*.wrl out of date; run scripts/board_3dmodels.py --write")

    def test_every_library_footprint_links_self_contained_project_3d_model(self):
        mod_files = sorted(LIB_DIR.rglob("*.kicad_mod"))
        self.assertGreaterEqual(len(mod_files), 51)

        for mod_path in mod_files:
            raw = mod_path.read_text(encoding="utf-8")
            self.assertNotIn("KICAD9_3DMODEL_DIR", raw, mod_path.name)
            self.assertNotIn("KICAD10_3DMODEL_DIR", raw, mod_path.name)
            tree = parse_sexp(raw, str(mod_path))[0]
            models = find_all(tree, "model")
            if mod_path.stem in NON_BODY_FOOTPRINT_STEMS:
                self.assertEqual(models, [], f"{mod_path.name} should not carry a 3D body")
                continue
            self.assertEqual(len(models), 1, f"{mod_path.name} must carry exactly 1 (model ...) block")
            rel_ref = str(models[0][1])
            self.assertEqual(
                rel_ref,
                f"${{KIPRJMOD}}/lib/3dmodels/{mod_path.stem}.wrl",
                f"unexpected 3D model path in {mod_path.name}",
            )
            resolved = BOARD_DIR / rel_ref.replace("${KIPRJMOD}/", "")
            self.assertTrue(resolved.is_file(), f"missing 3D model file {resolved}")
            self.assertGreater(resolved.stat().st_size, 400)

    def test_all_three_pcbs_have_100_percent_placed_component_3d_coverage_and_dnp_hiding(self):
        pcb_expectations = (
            ("board.kicad_pcb", 150),
            ("cal_cob.kicad_pcb", 32),
            ("smu_triax.kicad_pcb", 5),
        )
        for pcb_name, min_modeled in pcb_expectations:
            pcb_path = BOARD_DIR / pcb_name
            raw = pcb_path.read_text(encoding="utf-8")
            self.assertNotIn("KICAD9_3DMODEL_DIR", raw, pcb_name)
            self.assertNotIn("KICAD10_3DMODEL_DIR", raw, pcb_name)
            tree = parse_sexp(raw, str(pcb_path))[0]

            modeled_count = 0
            dnp_hidden_refs: set[str] = set()
            visible_sot23_6_refs: set[str] = set()

            for fp in find_all(tree, "footprint"):
                fp_id = str(fp[1])
                stem = fp_id.split(":", 1)[-1]
                ref = ""
                attr_tokens: set[str] = set()
                models = []
                for child in fp[2:]:
                    if not isinstance(child, list) or not child:
                        continue
                    if child[0] == "property" and len(child) >= 3 and child[1] == "Reference":
                        ref = str(child[2])
                    elif child[0] == "attr":
                        attr_tokens.update(str(t) for t in child[1:])
                    elif child[0] == "model":
                        models.append(child)

                if stem in NON_BODY_FOOTPRINT_STEMS:
                    continue

                self.assertEqual(
                    len(models),
                    1,
                    f"{pcb_name} {ref} ({fp_id}) missing 3D (model ...) entry",
                )
                model_ref = str(models[0][1])
                self.assertTrue(
                    model_ref.startswith("${KIPRJMOD}/lib/3dmodels/") and model_ref.endswith(".wrl"),
                    f"{pcb_name} {ref}: non-portable model path {model_ref}",
                )
                resolved = BOARD_DIR / model_ref.replace("${KIPRJMOD}/", "")
                self.assertTrue(resolved.is_file(), f"{pcb_name} {ref}: missing {resolved}")
                modeled_count += 1

                has_hide = any(
                    isinstance(c, list) and len(c) >= 2 and c[0] == "hide" and c[1] == "yes"
                    for c in models[0][2:]
                )
                if "dnp" in attr_tokens:
                    self.assertTrue(has_hide, f"{pcb_name} DNP part {ref} should carry (hide yes) on model")
                    dnp_hidden_refs.add(ref)
                else:
                    self.assertFalse(has_hide, f"{pcb_name} fitted part {ref} must not hide its 3D model")
                    if stem == "SOT-23-6":
                        visible_sot23_6_refs.add(ref)

            self.assertGreaterEqual(modeled_count, min_modeled, pcb_name)
            if pcb_name == "board.kicad_pcb":
                self.assertEqual(dnp_hidden_refs, {"J8", *(f"U{i}" for i in range(10, 23))})
                self.assertEqual(visible_sot23_6_refs, {"U2", "U8"})

    def test_vrml_meshes_and_physical_package_dimensions_mm(self):
        wrl_files = sorted(MODELS_DIR.glob("*.wrl"))
        self.assertEqual(len(wrl_files), 66)

        bboxes: dict[str, tuple[float, float, float, float, float, float]] = {}
        for wrl_path in wrl_files:
            bbox, n_verts, n_faces = _parse_wrl_bbox_and_faces(wrl_path)
            self.assertGreaterEqual(n_verts, 16, wrl_path.name)
            self.assertGreaterEqual(n_faces, 12, wrl_path.name)
            bboxes[wrl_path.name] = bbox

        # Verify physical package dimensions (dx, dy, zmin..zmax in mm)
        expected_spans = {
            "R_0603_1608Metric.wrl": (1.60, 0.82, 0.0, 0.45, 0.10),
            "R_0805_2012Metric.wrl": (2.00, 1.25, 0.0, 0.55, 0.10),
            "R_1206_3216Metric.wrl": (3.20, 1.60, 0.0, 0.60, 0.10),
            "R_2010_5025Metric.wrl": (5.00, 2.50, 0.0, 0.64, 0.10),
            "C_0603_1608Metric.wrl": (1.60, 0.80, 0.0, 0.80, 0.10),
            "C_1206_3216Metric.wrl": (3.20, 1.60, 0.0, 1.15, 0.10),
            "L_Bourns_SRN6045TA.wrl": (6.00, 6.00, 0.0, 4.52, 0.15),
            "QFN-28_4x4mm_P0.5mm.wrl": (4.12, 4.12, 0.0, 0.62, 0.15),
            "SMA_Samtec_SMA-J-P-H-ST-SM1.wrl": (6.75, 6.75, 0.0, 9.65, 0.45),
            "Triax_Trompeter_CBJ70.wrl": (12.70, 12.70, -3.96, 21.44, 0.45),
            "Triax_Bulkhead_BJ78.wrl": (18.54, 18.54, -19.69, 13.08, 0.45),
            "Phoenix_ICV_2.5_8-GF-5.08_1825750.wrl": (50.76, 15.0, -3.60, 29.90, 0.10),
            "Phoenix_MSTBV_2.5_8-G-5.08_1758076.wrl": (40.64, 8.60, -3.90, 12.00, 0.10),
            "Lug_Chassis_M3_4mm.wrl": (6.20, 8.00, -3.80, 3.00, 0.45),
            "CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-3.0-02.wrl": (15.60, 3.76, 0.0, 2.88, 0.15),
            "CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-4.0-02.wrl": (16.60, 3.78, 0.0, 3.88, 0.10),
            "CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02.wrl": (15.00, 3.36, 0.0, 2.15, 0.15),
            "Teensy_4.1_Socket.wrl": (17.78, 62.33, -3.00, 15.35, 0.40),
            "LQFP-64_10x10mm_P0.5mm.wrl": (11.89, 11.89, 0.0, 1.52, 0.20),
            "USB_C_Receptacle_HRO_TYPE-C-31-M-12.wrl": (9.08, 8.30, -1.60, 3.26, 0.25),
            "USB_A_Molex_105057_Vertical.wrl": (14.68, 7.25, -3.80, 10.50, 0.10),
            "Crystal_SMD_3225-4Pin_3.2x2.5mm.wrl": (3.20, 2.50, 0.0, 0.78, 0.15),
            "SOT-23-5.wrl": (2.62, 2.90, 0.0, 1.16, 0.15),
            "PinHeader_1x05_P2.54mm_Vertical.wrl": (2.50, 12.66, -3.00, 8.84, 0.20),
            "LED_0603_1608Metric.wrl": (1.60, 0.80, 0.0, 0.68, 0.10),
            "LED_0603_1608Metric_Yellow.wrl": (1.60, 0.80, 0.0, 0.68, 0.10),
            "LED_0603_1608Metric_Red.wrl": (1.60, 0.80, 0.0, 0.68, 0.10),
            "TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal_Bridged.wrl": (
                10.00,
                10.90,
                -3.40,
                13.82,
                0.20,
            ),
        }
        for fname, (exp_dx, exp_dy, exp_z0, exp_z1, tol) in expected_spans.items():
            x0, x1, y0, y1, z0, z1 = bboxes[fname]
            self.assertAlmostEqual(x1 - x0, exp_dx, delta=tol, msg=f"{fname} X span")
            self.assertAlmostEqual(y1 - y0, exp_dy, delta=tol, msg=f"{fname} Y span")
            self.assertAlmostEqual(z0, exp_z0, delta=tol, msg=f"{fname} Z min")
            self.assertAlmostEqual(z1, exp_z1, delta=tol, msg=f"{fname} Z max")

    def test_usb_a_courtyard_covers_the_guide_lips(self):
        stem = "USB_A_Molex_105057_Vertical"
        model_bounds, _, _ = _parse_wrl_bbox_and_faces(MODELS_DIR / f"{stem}.wrl")
        footprint_file = LIB_DIR / "kicad" / "Connector_USB.pretty" / f"{stem}.kicad_mod"
        footprint = parse_sexp(footprint_file.read_text(encoding="utf-8"), footprint_file)
        courtyard_points = [
            tuple(map(float, values(line, endpoint)))
            for line in find_all(footprint, "fp_line")
            if value(line, "layer") == "F.CrtYd"
            for endpoint in ("start", "end")
        ]
        x_positions, y_positions = zip(*courtyard_points)
        model_xmin, model_xmax, model_ymin, model_ymax, _, _ = model_bounds
        # VRML Y coordinates have the opposite sign from footprint Y coordinates.
        self.assertGreaterEqual(model_xmin - min(x_positions), 0.5)
        self.assertGreaterEqual(max(x_positions) - model_xmax, 0.5)
        self.assertGreaterEqual(-model_ymax - min(y_positions), 0.5)
        self.assertGreaterEqual(max(y_positions) + model_ymin, 0.5)

    def test_turnkey_cpl_packages_and_rotations(self):
        with (BOARD_DIR / "fab" / "board-jlcpcb-cpl.csv").open(encoding="utf-8", newline="") as f:
            rows = {r["Designator"]: r for r in csv.DictReader(f)}
        self.assertEqual(rows["U1"]["Package"], "LQFP-64_10x10mm_P0.5mm")
        self.assertEqual(rows["U1"]["Rotation"], "90.0")
        self.assertEqual(rows["U2"]["Package"], "SOT-23-6")
        self.assertEqual(rows["U2"]["Rotation"], "180.0")
        self.assertEqual(rows["U7"]["Package"], "SOT-23-5")
        self.assertEqual(rows["U7"]["Rotation"], "270.0")
        self.assertEqual(rows["U8"]["Package"], "SOT-23-6")
        self.assertEqual(rows["U8"]["Rotation"], "270.0")
        self.assertNotIn("J18", rows)  # J18 is THT vertical USB Type-A (Molex 105057-0001)
        for q_ref in (f"Q{n}" for n in range(1, 13)):
            self.assertEqual(rows[q_ref]["Package"], "SOT-23")
            self.assertEqual(rows[q_ref]["Rotation"], "180.0")
        for led_ref in ("D23", "D24", "D25", "D26", "D27", "D28", "D29", "D30", "D31", "D33", "D35"):
            self.assertEqual(rows[led_ref]["Package"], "LED_0603_1608Metric")
            self.assertEqual(rows[led_ref]["Rotation"], "0.0")


if __name__ == "__main__":
    unittest.main()
