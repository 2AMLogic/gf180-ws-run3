# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/bulkhead_pcb.py, board/bulkhead.kicad_pcb, and board/fab/bulkhead/*.

Verifies the TOJOIN MS4345-C (P/N 60.06.050.0075, 144.0 x 57.0 mm, 12-hole) 4-layer ENIG
5-channel Modular Faraday Bulkhead PCB and 3D-printable fit-check STL gauge using the
Python standard library only (no KiCad binary required in CI).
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
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from kicad_sexp import find_all, parse_sexp, value  # noqa: E402

_bh_spec = importlib.util.spec_from_file_location(
    "bulkhead_pcb", SCRIPTS_DIR / "bulkhead_pcb.py"
)
bh = importlib.util.module_from_spec(_bh_spec)
sys.modules["bulkhead_pcb"] = bh
_bh_spec.loader.exec_module(bh)

BOARD_DIR = REPO_ROOT / "board"
PCB_FILE = BOARD_DIR / "bulkhead.kicad_pcb"
DRU_FILE = BOARD_DIR / "bulkhead.kicad_dru"
PRO_FILE = BOARD_DIR / "bulkhead.kicad_pro"
FAB_DIR = BOARD_DIR / "fab" / "bulkhead"
SCRIPT_FILE = SCRIPTS_DIR / "bulkhead_pcb.py"


def _child(node: list, tag: str) -> list | None:
    for item in node[1:]:
        if isinstance(item, list) and item and item[0] == tag:
            return item
    return None


def _xy(node: list, tag: str) -> tuple[float, float]:
    sub = _child(node, tag)
    assert sub is not None
    return float(sub[1]), float(sub[2])


class ParsedBulkhead:
    def __init__(self, path: Path) -> None:
        self.text = path.read_text(encoding="utf-8")
        self.tree = parse_sexp(self.text, str(path))[0]
        self.nets_by_id = {
            int(item[1]): item[2]
            for item in self.tree[1:]
            if isinstance(item, list) and len(item) >= 3 and item[0] == "net"
        }
        self.footprints: dict[str, dict] = {}
        self.pads: list[dict] = []
        for fp in find_all(self.tree, "footprint"):
            fp_id = fp[1]
            side = value(fp, "layer")
            at = _child(fp, "at")
            fx, fy = float(at[1]), float(at[2])
            props = {
                p[1]: (p[2] if len(p) > 2 else "")
                for p in fp[1:]
                if isinstance(p, list) and p and p[0] == "property"
            }
            ref = props["Reference"]
            fp_pads = []
            for pad in find_all(fp, "pad"):
                pnum, ptype = pad[1], pad[2]
                pat = _child(pad, "at")
                lx, ly = float(pat[1]), float(pat[2])
                psz = _child(pad, "size")
                sx, sy = float(psz[1]), float(psz[2])
                layers_blk = _child(pad, "layers")
                layers = tuple(layers_blk[1:]) if layers_blk else ()
                net_blk = _child(pad, "net")
                pnet = net_blk[2] if (net_blk and len(net_blk) >= 3) else ""
                drill_blk = _child(pad, "drill")
                drill = float(drill_blk[1]) if (drill_blk and len(drill_blk) > 1) else 0.0
                pinfo = {
                    "ref": ref,
                    "num": pnum,
                    "ptype": ptype,
                    "wx": fx + lx,
                    "wy": fy + ly,
                    "w": sx,
                    "h": sy,
                    "drill": drill,
                    "layers": layers,
                    "net": pnet,
                }
                fp_pads.append(pinfo)
                self.pads.append(pinfo)
            self.footprints[ref] = {
                "ref": ref,
                "fp_id": fp_id,
                "side": side,
                "x": fx,
                "y": fy,
                "props": props,
                "pads": fp_pads,
            }

        self.segments = [
            {
                "x1": _xy(s, "start")[0],
                "y1": _xy(s, "start")[1],
                "x2": _xy(s, "end")[0],
                "y2": _xy(s, "end")[1],
                "w": float(value(s, "width")),
                "layer": value(s, "layer"),
                "net": self.nets_by_id.get(int(value(s, "net")), ""),
            }
            for s in find_all(self.tree, "segment")
        ]
        self.vias = [
            {
                "x": _xy(v, "at")[0],
                "y": _xy(v, "at")[1],
                "size": float(value(v, "size")),
                "drill": float(value(v, "drill")),
                "net": self.nets_by_id.get(int(value(v, "net")), ""),
            }
            for v in find_all(self.tree, "via")
        ]
        self.zones = find_all(self.tree, "zone")


_BULKHEAD: ParsedBulkhead | None = None


def get_bulkhead() -> ParsedBulkhead:
    global _BULKHEAD
    if _BULKHEAD is None:
        _BULKHEAD = ParsedBulkhead(PCB_FILE)
    return _BULKHEAD


class BulkheadPcbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcb = get_bulkhead()

    def test_check_mode_and_byte_for_byte_reproducibility(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_FILE), "--check"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("3 bulkhead PCB files are current", proc.stdout)

        gen = bh.generate()
        self.assertEqual(gen["bulkhead.kicad_pcb"], PCB_FILE.read_text(encoding="utf-8"))
        self.assertEqual(gen["bulkhead.kicad_dru"], DRU_FILE.read_text(encoding="utf-8"))
        self.assertEqual(gen["bulkhead.kicad_pro"], PRO_FILE.read_text(encoding="utf-8"))

    def test_calipered_60_06_050_0075_outline_12hole_pattern_and_four_layer_enig_stackup(self):
        self.assertEqual(bh.BULKHEAD_WIDTH_MM, 144.0)
        self.assertEqual(bh.BULKHEAD_HEIGHT_MM, 57.0)
        self.assertEqual(bh.GASKET_BORDER_MM, 9.5)
        self.assertEqual(bh.B_GASKET_BORDER_X_MM, 15.0)
        self.assertEqual(bh.B_GASKET_BORDER_Y_MM, 14.0)

        edge_rects = [
            r
            for r in find_all(self.pcb.tree, "gr_rect")
            if value(r, "layer") == "Edge.Cuts"
        ]
        self.assertEqual(len(edge_rects), 1)
        self.assertEqual(_xy(edge_rects[0], "start"), (0.0, 0.0))
        self.assertEqual(
            _xy(edge_rects[0], "end"), (bh.BULKHEAD_WIDTH_MM, bh.BULKHEAD_HEIGHT_MM)
        )

        setup_blk = _child(self.pcb.tree, "setup")
        stackup = _child(setup_blk, "stackup")
        self.assertEqual(value(stackup, "copper_finish"), "ENIG")

        # Bare-ENIG Faraday gasket mask openings on BOTH F.Mask and B.Mask + stitching fence + 12 M3 holes
        for mlyr in ("F.Mask", "B.Mask"):
            gasket_openings = [
                r
                for r in find_all(self.pcb.tree, "gr_rect")
                if value(r, "layer") == mlyr
            ]
            self.assertEqual(len(gasket_openings), 4, mlyr)

        chassis_vias = [v for v in self.pcb.vias if v["net"] == "CHASSIS_GND"]
        self.assertGreaterEqual(len(chassis_vias), 130)
        m3_holes = [
            fp
            for fp in self.pcb.footprints.values()
            if fp["fp_id"] == "MountingHole:MountingHole_3.2mm_M3_Pad"
        ]
        self.assertEqual(len(m3_holes), 12)
        expected_x = {5.5, 38.75, 72.0, 105.25, 138.5}
        expected_y = {4.5, 28.5, 52.5}
        for fp in m3_holes:
            self.assertEqual(fp["pads"][0]["net"], "CHASSIS_GND")
            self.assertIn(round(fp["x"], 2), expected_x)
            self.assertIn(round(fp["y"], 2), expected_y)

    def test_rear_nut_envelope(self):
        # A rotated nut can put a corner (not the flats) toward any edge: use the
        # across-corners radius everywhere. Gaps are nominal-geometry minimums.
        rc = bh.NUT_ACROSS_CORNERS_MM / 2.0
        cx = (bh.APERTURE_KEEPIN_X0_MM + bh.APERTURE_KEEPIN_X1_MM) / 2
        cy = (bh.APERTURE_KEEPIN_Y0_MM + bh.APERTURE_KEEPIN_Y1_MM) / 2
        half_w, half_h = 57.5, 15.0  # ~115 x 30 mm enclosure cutout

        def seg_dist(px, py, x0, y0, x1, y1):
            vx, vy = x1 - x0, y1 - y0
            t = ((px - x0) * vx + (py - y0) * vy) / (vx * vx + vy * vy)
            t = max(0.0, min(1.0, t))
            return math.hypot(px - (x0 + t * vx), py - (y0 + t * vy))

        for k in range(5):
            j = self.pcb.footprints[f"J{1 + k}"]
            # Enclosure cutout: all four edges.
            self.assertGreaterEqual(half_w - abs(j["x"] - cx) - rc, 0.73)
            self.assertGreaterEqual(half_h - abs(j["y"] - cy) - rc, 0.73)
            # B.Cu gasket flange: all four edges (15.0 mm L/R, 14.0 mm T/B).
            self.assertGreaterEqual(j["x"] - rc - 15.0, 0.23)
            self.assertGreaterEqual((144.0 - 15.0) - (j["x"] + rc), 0.23)
            self.assertGreaterEqual(j["y"] - rc - 14.0, 0.23)
            self.assertGreaterEqual((57.0 - 14.0) - (j["y"] + rc), 0.23)

            # Check the entire B.Cu guard geometry, including masked copper and
            # neighbouring channels. A through-via can be exposed through any
            # overlapping mask opening even when the via itself is tented.
            nut = (j["x"], j["y"])
            for v in self.pcb.vias:
                if v["net"].startswith("GUARD_"):
                    distance = math.dist(nut, (v["x"], v["y"])) - v["size"] / 2
                    self.assertGreaterEqual(distance - rc, 0.100, (nut, v))
            for s in self.pcb.segments:
                if s["net"].startswith("GUARD_") and s["layer"] == "B.Cu":
                    distance = seg_dist(*nut, s["x1"], s["y1"], s["x2"], s["y2"]) - s["w"] / 2
                    self.assertGreaterEqual(distance - rc, 0.100, (nut, s))
            for p in self.pcb.pads:
                if p["net"].startswith("GUARD_") and {"B.Cu", "*.Cu"}.intersection(p["layers"]):
                    dx = max(abs(j["x"] - p["wx"]) - p["w"] / 2, 0.0)
                    dy = max(abs(j["y"] - p["wy"]) - p["h"] / 2, 0.0)
                    self.assertGreaterEqual(math.hypot(dx, dy) - rc, 0.100, (nut, p))

    def test_five_triax_outside_to_guarded_shell_sma_inside_channels_and_aperture_keepin(self):
        self.assertEqual(len(bh.GUARDED_CHANNELS), 5)
        for k, gnet in enumerate(bh.GUARDED_CHANNELS):
            c_net = f"CENTER_{gnet}"
            g_net = f"GUARD_{gnet}"
            j_out = self.pcb.footprints[f"J{1 + k}"]
            j_in = self.pcb.footprints[f"J{10 + k}"]

            # Outside F.Cu 3-lug Triax BJ78 feedthrough
            self.assertEqual(j_out["fp_id"], "board:Triax_Bulkhead_BJ78")
            self.assertEqual(j_out["side"], "F.Cu")
            npth = [p for p in j_out["pads"] if p["ptype"] == "np_thru_hole"]
            self.assertEqual(len(npth), 1)
            self.assertAlmostEqual(npth[0]["drill"], 12.8, places=2)
            # 12.80 mm barrel must clear the 110 x 25 mm interior aperture window
            # (the 5/8" rear nut is checked separately in test_rear_nut_envelope).
            self.assertGreaterEqual(j_out["x"] - 6.4, bh.APERTURE_KEEPIN_X0_MM)
            self.assertLessEqual(j_out["x"] + 6.4, bh.APERTURE_KEEPIN_X1_MM)
            self.assertGreaterEqual(j_out["y"] - 6.4, bh.APERTURE_KEEPIN_Y0_MM)
            self.assertLessEqual(j_out["y"] + 6.4, bh.APERTURE_KEEPIN_Y1_MM)

            self.assertEqual(
                [p["net"] for p in j_out["pads"] if p["num"] == "1"], [c_net]
            )
            self.assertEqual(
                {p["net"] for p in j_out["pads"] if p["num"] == "2"}, {g_net}
            )
            self.assertEqual(
                {p["net"] for p in j_out["pads"] if p["num"] == "3"}, {"CHASSIS_GND"}
            )

            # Inside B.Cu Guarded-Shell SMT PTFE Gold SMA jack strictly inside 110 x 25 mm aperture
            self.assertEqual(
                j_in["fp_id"], "Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1"
            )
            self.assertEqual(j_in["side"], "B.Cu")
            in_p1 = [p for p in j_in["pads"] if p["num"] == "1"]
            in_p2 = [p for p in j_in["pads"] if p["num"] == "2"]
            self.assertEqual(len(in_p1), 1)
            self.assertEqual(len(in_p2), 4)
            self.assertEqual(in_p1[0]["net"], c_net)
            for sp in in_p2:
                self.assertEqual(sp["net"], g_net)
                self.assertNotEqual(sp["net"], "CHASSIS_GND")
                self.assertGreaterEqual(sp["wx"] - sp["w"] / 2.0, bh.APERTURE_KEEPIN_X0_MM)
                self.assertLessEqual(sp["wx"] + sp["w"] / 2.0, bh.APERTURE_KEEPIN_X1_MM)
                self.assertGreaterEqual(sp["wy"] - sp["h"] / 2.0, bh.APERTURE_KEEPIN_Y0_MM)
                self.assertLessEqual(sp["wy"] + sp["h"] / 2.0, bh.APERTURE_KEEPIN_Y1_MM)

            # 4-layer stitched GUARD_<net> cylinder enclosing CENTER_<net>
            g_segs = [s for s in self.pcb.segments if s["net"] == g_net]
            self.assertEqual(
                {s["layer"] for s in g_segs}, {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"}
            )
            g_vias = [v for v in self.pcb.vias if v["net"] == g_net]
            self.assertGreaterEqual(len(g_vias), 8)

            # Verify every B.Cu GUARD/CENTER segment sits strictly inside the B.Mask steel-flange opening
            for s in self.pcb.segments:
                if s["layer"] == "B.Cu" and s["net"] in (c_net, g_net):
                    self.assertGreater(min(s["x1"], s["x2"]), bh.B_GASKET_BORDER_X_MM + 1.0)
                    self.assertLess(max(s["x1"], s["x2"]), bh.BULKHEAD_WIDTH_MM - bh.B_GASKET_BORDER_X_MM - 1.0)
                    self.assertGreater(min(s["y1"], s["y2"]), bh.B_GASKET_BORDER_Y_MM + 1.0)
                    self.assertLess(max(s["y1"], s["y2"]), bh.BULKHEAD_HEIGHT_MM - bh.B_GASKET_BORDER_Y_MM - 1.0)

            # Verify CENTER_<net> via sits strictly inside the closed GUARD_<net> ring bounding box
            c_vias = [v for v in self.pcb.vias if v["net"] == c_net]
            self.assertEqual(len(c_vias), 1)
            gx_min = min(min(s["x1"], s["x2"]) for s in g_segs)
            gx_max = max(max(s["x1"], s["x2"]) for s in g_segs)
            gy_min = min(min(s["y1"], s["y2"]) for s in g_segs)
            gy_max = max(max(s["y1"], s["y2"]) for s in g_segs)
            self.assertGreater(c_vias[0]["x"], gx_min + 1.5)
            self.assertLess(c_vias[0]["x"], gx_max - 1.5)
            self.assertGreater(c_vias[0]["y"], gy_min + 1.5)
            self.assertLess(c_vias[0]["y"], gy_max - 1.5)

            # Verify zero CHASSIS_GND zone vertices within 1.50 mm of any GUARD_<net> segment
            for z in self.pcb.zones:
                if value(z, "net_name") != "CHASSIS_GND":
                    continue
                fp_nodes = find_all(z, "filled_polygon")
                self.assertEqual(len(fp_nodes), 1)
                for xy in find_all(fp_nodes[0], "pts")[0][1:]:
                    zx, zy = float(xy[1]), float(xy[2])
                    for s in g_segs:
                        if s["layer"] != value(z, "layer"):
                            continue
                        sx0, sx1 = min(s["x1"], s["x2"]), max(s["x1"], s["x2"])
                        sy0, sy1 = min(s["y1"], s["y2"]), max(s["y1"], s["y2"])
                        dx = max(sx0 - zx, 0.0, zx - sx1)
                        dy = max(sy0 - zy, 0.0, zy - sy1)
                        dist = math.hypot(dx, dy) - s["w"] / 2.0
                        self.assertGreaterEqual(
                            dist,
                            1.50,
                            f"CHASSIS_GND vertex ({zx},{zy}) within {dist:.3f} mm < 1.50 mm of {g_net}",
                        )

        # Verify zero via-in-pad across all SMD pads on bulkhead.kicad_pcb
        smd_pads = [p for p in self.pcb.pads if p["ptype"] == "smd"]
        for v in self.pcb.vias:
            vr = v["size"] / 2.0
            for p in smd_pads:
                dx = max(abs(v["x"] - p["wx"]) - p["w"] / 2.0, 0.0)
                dy = max(abs(v["y"] - p["wy"]) - p["h"] / 2.0, 0.0)
                self.assertGreater(
                    math.hypot(dx, dy),
                    vr + 0.10,
                    f"via ({v['x']},{v['y']}) overlaps SMD pad {p['ref']}:{p['num']}",
                )

    def test_lid_interlock_and_asymmetric_fiducials(self):
        j40 = self.pcb.footprints["J40"]
        self.assertEqual(
            {p["net"] for p in j40["pads"]}, {"ILOCK_A", "ILOCK_B"}
        )
        for p in j40["pads"]:
            self.assertGreaterEqual(p["wx"], bh.APERTURE_KEEPIN_X0_MM)
            self.assertLessEqual(p["wx"], bh.APERTURE_KEEPIN_X1_MM)
            self.assertGreaterEqual(p["wy"], bh.APERTURE_KEEPIN_Y0_MM)
            self.assertLessEqual(p["wy"], bh.APERTURE_KEEPIN_Y1_MM)

        fids = {
            ref: (fp["x"], fp["y"])
            for ref, fp in self.pcb.footprints.items()
            if fp["fp_id"] == "Fiducial:Fiducial_1mm_Mask3mm"
        }
        self.assertEqual(len(fids), 4)
        rot180 = {
            (round(bh.BULKHEAD_WIDTH_MM - x, 2), round(bh.BULKHEAD_HEIGHT_MM - y, 2))
            for x, y in fids.values()
        }
        self.assertNotEqual(
            {(round(x, 2), round(y, 2)) for x, y in fids.values()}, rot180
        )

    def test_bulkhead_drc_report_stl_gauge_and_fabrication_outputs(self):
        rpt = (FAB_DIR / "bulkhead-drc.rpt").read_text(encoding="utf-8")
        self.assertIn("** Found 0 DRC violations **", rpt)
        self.assertIn("** Found 0 unconnected pads **", rpt)
        self.assertIn("** Found 0 Footprint errors **", rpt)

        npth = (FAB_DIR / "bulkhead-NPTH.drl").read_text(encoding="utf-8")
        self.assertIn("T1C12.800", npth)

        for name in (
            "bulkhead-F_Cu.gtl",
            "bulkhead-In1_Cu.g1",
            "bulkhead-In2_Cu.g2",
            "bulkhead-B_Cu.gbl",
            "bulkhead-F_Mask.gts",
            "bulkhead-B_Mask.gbs",
            "bulkhead-Edge_Cuts.gm1",
            "bulkhead-job.gbrjob",
        ):
            p = FAB_DIR / "gerbers" / name
            self.assertTrue(p.is_file(), name)
            self.assertGreater(p.stat().st_size, 150, name)

        with (FAB_DIR / "bulkhead-bom.csv").open(encoding="utf-8", newline="") as f:
            bom = list(csv.DictReader(f))
        self.assertEqual(len(bom), 3)
        self.assertTrue((FAB_DIR / "bulkhead-pos.csv").is_file())
        self.assertTrue((FAB_DIR / "bulkhead-pcb.pdf").is_file())
        self.assertTrue((FAB_DIR / "bulkhead.d356").is_file())

        # Deterministic 3D-printable mock PCB & aperture fit-check STL gauge verification
        stl_path = FAB_DIR / "bulkhead-fit-check.stl"
        self.assertTrue(stl_path.is_file())
        stl_bytes = stl_path.read_bytes()
        self.assertEqual(stl_bytes, bh.build_fit_check_stl_bytes())
        ntri = struct.unpack("<I", stl_bytes[80:84])[0]
        self.assertEqual(len(stl_bytes), 84 + 50 * ntri)
        self.assertGreater(ntri, 1000)
        xs, ys, zs = [], [], []
        vol6 = 0.0
        edges = Counter()
        witness_edges = set()
        nuts = [self.pcb.footprints[f"J{k}"] for k in range(1, 6)]
        for i in range(ntri):
            vals = struct.unpack("<12fH", stl_bytes[84 + 50 * i : 84 + 50 * (i + 1)])
            _, _, _, x0, y0, z0, x1, y1, z1, x2, y2, z2, _ = vals
            vertices = [(x0, y0, z0), (x1, y1, z1), (x2, y2, z2)]
            for a, b in zip(vertices, vertices[1:] + vertices[:1]):
                edges[a, b] += 1
            if max(z0, z1, z2) > bh.PCB_THICKNESS_MM + 0.001:
                # The projected bounding rectangle contains the entire triangle.
                for nut in nuts:
                    dx = max(min(x0, x1, x2) - nut["x"], nut["x"] - max(x0, x1, x2), 0)
                    dy = max(min(y0, y1, y2) - nut["y"], nut["y"] - max(y0, y1, y2), 0)
                    self.assertGreater(math.hypot(dx, dy), bh.NUT_ACROSS_CORNERS_MM / 2)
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
        self.assertTrue({("x", 17), ("x", 127), ("y", 16), ("y", 41)} <= witness_edges)
        # Each exterior edge joins exactly two triangles of opposite winding.
        self.assertTrue(all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items()))
        self.assertAlmostEqual(min(xs), 0.0, places=3)
        self.assertAlmostEqual(max(xs), bh.BULKHEAD_WIDTH_MM, places=3)
        self.assertAlmostEqual(min(ys), 0.0, places=3)
        self.assertAlmostEqual(max(ys), bh.BULKHEAD_HEIGHT_MM, places=3)
        self.assertAlmostEqual(min(zs), 0.0, places=3)
        self.assertAlmostEqual(max(zs), bh.PCB_THICKNESS_MM + 4.0, places=3)
        self.assertGreater(vol6 / 6.0, 10000.0)


if __name__ == "__main__":
    unittest.main()
