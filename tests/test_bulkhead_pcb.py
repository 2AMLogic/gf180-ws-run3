# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/bulkhead_pcb.py, board/bulkhead.kicad_pcb, and board/fab/bulkhead/*.

Verifies the TOJOIN MS4345-C (P/N 60.06.050.0075, 144.0 x 57.0 mm, 12-hole) 4-layer ENIG
5-channel Passive BJ78 3-Lug Triax Faraday Bulkhead PCB and 3D-printable D3 fit-check STL
gauge using the Python standard library only (no KiCad binary required in CI).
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
                "raw_node": fp,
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

        for mlyr in ("F.Mask", "B.Mask"):
            gasket_openings = [
                r
                for r in find_all(self.pcb.tree, "gr_rect")
                if value(r, "layer") == mlyr
            ]
            self.assertEqual(len(gasket_openings), 4, mlyr)

        chassis_vias = [v for v in self.pcb.vias if v["net"] == "CHASSIS_GND"]
        self.assertGreaterEqual(len(chassis_vias), 150)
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

    def test_five_passive_bj78_d3_bulkhead_passthrough_channels_and_aperture_keepin(self):
        self.assertEqual(len(bh.GUARDED_CHANNELS), 5)
        # Zero SMT SMA breakouts remain on the passive BJ78 bulkhead PCB
        sma_fps = [
            fp for fp in self.pcb.footprints.values() if "SMA_" in fp["fp_id"]
        ]
        self.assertEqual(sma_fps, [])

        r_flange = bh.BJ78_FLANGE_OD_MM / 2.0  # 9.27 mm
        r_nut_official = bh.NUT_ACROSS_CORNERS_MM / 2.0  # 8.2415 mm (9/16" hex nut)
        r_nut_oversized = (15.875 / math.cos(math.radians(30))) / 2.0  # 9.1654 mm (5/8" nut)

        for k in range(5):
            j = self.pcb.footprints[f"J{1 + k}"]
            self.assertEqual(j["fp_id"], "board:Triax_Bulkhead_BJ78")
            self.assertAlmostEqual(j["y"], 28.50, places=3)
            self.assertAlmostEqual(j["x"], 26.50 + k * 20.50, places=3)

            # Front flange, official 9/16" rear nut, AND even an oversized 5/8" rear nut
            # all sit 100% strictly inside the 110.0 x 25.0 mm interior aperture keep-in!
            for rad in (r_flange, r_nut_official, r_nut_oversized):
                self.assertGreaterEqual(j["x"] - rad, bh.APERTURE_KEEPIN_X0_MM)
                self.assertLessEqual(j["x"] + rad, bh.APERTURE_KEEPIN_X1_MM)
                self.assertGreaterEqual(j["y"] - rad, bh.APERTURE_KEEPIN_Y0_MM)
                self.assertLessEqual(j["y"] + rad, bh.APERTURE_KEEPIN_Y1_MM)

            # Closed D3 anti-rotation cutout (fp_arc + fp_line on Edge.Cuts: R = 6.415 mm, flat = +5.54 mm)
            fp_node = j["raw_node"]
            d3_arcs = [a for a in find_all(fp_node, "fp_arc") if value(a, "layer") == "Edge.Cuts"]
            d3_lines = [ln for ln in find_all(fp_node, "fp_line") if value(ln, "layer") == "Edge.Cuts"]
            self.assertEqual(len(d3_arcs), 1)
            self.assertEqual(len(d3_lines), 1)
            self.assertAlmostEqual(_xy(d3_arcs[0], "mid")[0], -bh.D3_CUTOUT_RADIUS_MM, places=3)
            self.assertAlmostEqual(_xy(d3_lines[0], "start")[0], bh.D3_CUTOUT_FLAT_X_MM, places=3)
            self.assertEqual(_xy(d3_arcs[0], "end"), _xy(d3_lines[0], "start"))
            self.assertEqual(_xy(d3_arcs[0], "start"), _xy(d3_lines[0], "end"))

            # 8 bare-ENIG Pad 1 lockwasher pads (4 on F.Cu/F.Mask, 4 on B.Cu/B.Mask), all on CHASSIS_GND
            self.assertEqual(len(j["pads"]), 8)
            self.assertEqual({p["net"] for p in j["pads"]}, {"CHASSIS_GND"})
            f_pads = [p for p in j["pads"] if "F.Cu" in p["layers"]]
            b_pads = [p for p in j["pads"] if "B.Cu" in p["layers"]]
            self.assertEqual(len(f_pads), 4)
            self.assertEqual(len(b_pads), 4)

    def test_lid_interlock_isolation_and_asymmetric_fiducials(self):
        j40 = self.pcb.footprints["J40"]
        self.assertEqual({p["net"] for p in j40["pads"]}, {"ILOCK_A", "ILOCK_B"})
        for p in j40["pads"]:
            self.assertGreaterEqual(p["wx"], bh.APERTURE_KEEPIN_X0_MM)
            self.assertLessEqual(p["wx"], bh.APERTURE_KEEPIN_X1_MM)
            self.assertGreaterEqual(p["wy"], bh.APERTURE_KEEPIN_Y0_MM)
            self.assertLessEqual(p["wy"], bh.APERTURE_KEEPIN_Y1_MM)

            # Verify >= 1.50 mm isolation moat between J40 pads and all 4 CHASSIS_GND planes
            for z in self.pcb.zones:
                if value(z, "net_name") != "CHASSIS_GND":
                    continue
                fp_nodes = find_all(z, "filled_polygon")
                self.assertEqual(len(fp_nodes), 1)
                for xy in find_all(fp_nodes[0], "pts")[0][1:]:
                    zx, zy = float(xy[1]), float(xy[2])
                    dist = math.hypot(zx - p["wx"], zy - p["wy"]) - max(p["w"], p["h"]) / 2.0
                    self.assertGreaterEqual(dist, 1.50)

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

    def test_bulkhead_drc_report_d3_stl_gauge_and_fabrication_outputs(self):
        rpt = (FAB_DIR / "bulkhead-drc.rpt").read_text(encoding="utf-8")
        self.assertIn("** Found 0 DRC violations **", rpt)
        self.assertIn("** Found 0 unconnected pads **", rpt)
        self.assertIn("** Found 0 Footprint errors **", rpt)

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
        self.assertEqual(len(bom), 2)
        self.assertEqual([r["Refs"] for r in bom], ["J1-J5", "J40"])
        self.assertTrue((FAB_DIR / "bulkhead-pos.csv").is_file())
        self.assertTrue((FAB_DIR / "bulkhead-pcb.pdf").is_file())
        self.assertTrue((FAB_DIR / "bulkhead.d356").is_file())

        # Watertight 2-manifold STL gauge with 5 x D3 anti-rotation D-flats & 4-edge witness rim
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
        d3_flat_hits = set()
        expected_d3_flats = {round(26.50 + k * 20.50 + 5.58, 2) for k in range(5)}

        for i in range(ntri):
            vals = struct.unpack("<12fH", stl_bytes[84 + 50 * i : 84 + 50 * (i + 1)])
            _, _, _, x0, y0, z0, x1, y1, z1, x2, y2, z2, _ = vals
            vertices = [(x0, y0, z0), (x1, y1, z1), (x2, y2, z2)]
            for a, b in zip(vertices, vertices[1:] + vertices[:1]):
                edges[a, b] += 1
            if x0 == x1 == x2 and round(x0, 2) in expected_d3_flats:
                d3_flat_hits.add(round(x0, 2))
            if max(z0, z1, z2) > bh.PCB_THICKNESS_MM + 0.001:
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
        self.assertAlmostEqual(max(xs), bh.BULKHEAD_WIDTH_MM, places=3)
        self.assertAlmostEqual(min(ys), 0.0, places=3)
        self.assertAlmostEqual(max(ys), bh.BULKHEAD_HEIGHT_MM, places=3)
        self.assertAlmostEqual(min(zs), 0.0, places=3)
        self.assertAlmostEqual(max(zs), bh.PCB_THICKNESS_MM + 1.2, places=3)
        self.assertGreater(vol6 / 6.0, 10000.0)


if __name__ == "__main__":
    unittest.main()
