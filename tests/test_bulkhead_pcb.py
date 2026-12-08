# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/bulkhead_pcb.py, board/bulkhead.kicad_pcb, and board/fab/bulkhead/*.

Verifies the TOJOIN MS4345-C 4-layer ENIG Modular Faraday Bulkhead PCB using the
Python standard library only (no KiCad binary required in CI).
"""

from __future__ import annotations

import csv
import importlib.util
import math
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

    def test_parameterized_outline_gasket_ring_and_four_layer_enig_stackup(self):
        self.assertEqual(bh.BULKHEAD_WIDTH_MM, 220.0)
        self.assertEqual(bh.BULKHEAD_HEIGHT_MM, 90.0)
        self.assertEqual(bh.GASKET_BORDER_MM, 8.0)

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

        # Bare-ENIG Faraday gasket mask openings on BOTH F.Mask and B.Mask + stitching fence + 8 M3 holes
        for mlyr in ("F.Mask", "B.Mask"):
            gasket_openings = [
                r
                for r in find_all(self.pcb.tree, "gr_rect")
                if value(r, "layer") == mlyr
            ]
            self.assertEqual(len(gasket_openings), 4, mlyr)

        chassis_vias = [v for v in self.pcb.vias if v["net"] == "CHASSIS_GND"]
        self.assertGreaterEqual(len(chassis_vias), 180)
        m3_holes = [
            fp
            for fp in self.pcb.footprints.values()
            if fp["fp_id"] == "MountingHole:MountingHole_3.2mm_M3_Pad"
        ]
        self.assertEqual(len(m3_holes), 8)
        for fp in m3_holes:
            self.assertEqual(fp["pads"][0]["net"], "CHASSIS_GND")

    def test_nine_triax_outside_to_guarded_shell_sma_inside_channels_and_4layer_guard_cylinders(self):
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
            self.assertEqual(
                [p["net"] for p in j_out["pads"] if p["num"] == "1"], [c_net]
            )
            self.assertEqual(
                {p["net"] for p in j_out["pads"] if p["num"] == "2"}, {g_net}
            )
            self.assertEqual(
                {p["net"] for p in j_out["pads"] if p["num"] == "3"}, {"CHASSIS_GND"}
            )

            # Inside B.Cu Guarded-Shell SMT PTFE Gold SMA jack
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

            # 4-layer stitched GUARD_<net> cylinder enclosing CENTER_<net>
            g_segs = [s for s in self.pcb.segments if s["net"] == g_net]
            self.assertEqual(
                {s["layer"] for s in g_segs}, {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"}
            )
            g_vias = [v for v in self.pcb.vias if v["net"] == g_net]
            self.assertGreaterEqual(len(g_vias), 8)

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

            # Verify zero CHASSIS_GND zone vertices within 1.50 mm of GUARD_<net> cylinder
            for z in self.pcb.zones:
                if value(z, "net_name") != "CHASSIS_GND":
                    continue
                fp_nodes = find_all(z, "filled_polygon")
                self.assertEqual(len(fp_nodes), 1)
                for xy in find_all(fp_nodes[0], "pts")[0][1:]:
                    zx, zy = float(xy[1]), float(xy[2])
                    self.assertFalse(
                        gx_min - 1.50 < zx < gx_max + 1.50
                        and gy_min - 1.50 < zy < gy_max + 1.50,
                        f"CHASSIS_GND vertex ({zx},{zy}) within 1.50 mm of {g_net}",
                    )

    def test_seven_coax_passthroughs_lid_interlock_and_asymmetric_fiducials(self):
        for m, cname in enumerate(bh.COAX_CHANNELS):
            cnet = f"COAX_{cname}"
            j_out = self.pcb.footprints[f"J{20 + m}"]
            j_in = self.pcb.footprints[f"J{30 + m}"]
            self.assertEqual(j_out["side"], "F.Cu")
            self.assertEqual(j_in["side"], "B.Cu")
            self.assertEqual(
                [p["net"] for p in j_out["pads"] if p["num"] == "1"], [cnet]
            )
            self.assertEqual(
                [p["net"] for p in j_in["pads"] if p["num"] == "1"], [cnet]
            )
            self.assertEqual(
                {p["net"] for p in j_out["pads"] if p["num"] == "2"}, {"CHASSIS_GND"}
            )
            self.assertEqual(
                {p["net"] for p in j_in["pads"] if p["num"] == "2"}, {"CHASSIS_GND"}
            )

        j40 = self.pcb.footprints["J40"]
        self.assertEqual(
            {p["net"] for p in j40["pads"]}, {"ILOCK_A", "ILOCK_B"}
        )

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

    def test_bulkhead_drc_report_and_fabrication_outputs(self):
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


if __name__ == "__main__":
    unittest.main()
