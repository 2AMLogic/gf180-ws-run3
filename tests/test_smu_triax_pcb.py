# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/smu_triax_pcb.py, board/smu_triax.kicad_pcb, and board/fab/smu_triax/*.

Verifies the Keithley 2600/2600B Rear SMU-to-3-Lug-Triax 4-layer ENIG THT-only adapter PCB
and its 4 watertight 2-part nested 3D-printable Faraday enclosure STLs using the Python
standard library only (no KiCad binary required in CI).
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

_st_spec = importlib.util.spec_from_file_location(
    "smu_triax_pcb", SCRIPTS_DIR / "smu_triax_pcb.py"
)
st = importlib.util.module_from_spec(_st_spec)
sys.modules["smu_triax_pcb"] = st
_st_spec.loader.exec_module(st)

BOARD_DIR = REPO_ROOT / "board"
PCB_FILE = BOARD_DIR / "smu_triax.kicad_pcb"
DRU_FILE = BOARD_DIR / "smu_triax.kicad_dru"
PRO_FILE = BOARD_DIR / "smu_triax.kicad_pro"
FAB_DIR = BOARD_DIR / "fab" / "smu_triax"
SCRIPT_FILE = SCRIPTS_DIR / "smu_triax_pcb.py"


def _child(node: list, tag: str) -> list | None:
    for item in node[1:]:
        if isinstance(item, list) and item and item[0] == tag:
            return item
    return None


def _xy(node: list, tag: str) -> tuple[float, float]:
    sub = _child(node, tag)
    assert sub is not None
    return float(sub[1]), float(sub[2])


def _local_to_world(fx: float, fy: float, frot: float, lx: float, ly: float) -> tuple[float, float]:
    rad = math.radians(frot)
    c, s = math.cos(rad), math.sin(rad)
    return (fx + lx * c + ly * s, fy - lx * s + ly * c)


class ParsedSmuTriax:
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
            frot = float(at[3]) if len(at) > 3 else 0.0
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
                wx, wy = _local_to_world(fx, fy, frot, lx, ly)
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
                    "wx": wx,
                    "wy": wy,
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
                "rot": frot,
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


def _inspect_watertight_stl(stl_bytes: bytes) -> tuple[tuple[float, float, float, float, float, float], float, int]:
    ntri = struct.unpack("<I", stl_bytes[80:84])[0]
    assert len(stl_bytes) == 84 + 50 * ntri
    xs, ys, zs = [], [], []
    vol6 = 0.0
    edges: Counter = Counter()
    for i in range(ntri):
        vals = struct.unpack("<12fH", stl_bytes[84 + 50 * i : 84 + 50 * (i + 1)])
        _, _, _, x0, y0, z0, x1, y1, z1, x2, y2, z2, _ = vals
        v0 = (round(x0, 4), round(y0, 4), round(z0, 4))
        v1 = (round(x1, 4), round(y1, 4), round(z1, 4))
        v2 = (round(x2, 4), round(y2, 4), round(z2, 4))
        for a, b in ((v0, v1), (v1, v2), (v2, v0)):
            edges[a, b] += 1
        xs.extend([x0, x1, x2])
        ys.extend([y0, y1, y2])
        zs.extend([z0, z1, z2])
        vol6 += (
            x0 * (y1 * z2 - y2 * z1)
            - y0 * (x1 * z2 - x2 * z1)
            + z0 * (x1 * y2 - x2 * y1)
        )
    assert all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items()), "non-manifold STL edge"
    bbox = (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))
    return bbox, vol6 / 6.0, ntri


class SmuTriaxPcbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcb = ParsedSmuTriax(PCB_FILE)

    def test_check_mode_and_byte_for_byte_reproducibility(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_FILE), "--check"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("3 SMU triax adapter PCB files are current", proc.stdout)

        gen = st.generate()
        self.assertEqual(gen["smu_triax.kicad_pcb"], PCB_FILE.read_text(encoding="utf-8"))
        self.assertEqual(gen["smu_triax.kicad_dru"], DRU_FILE.read_text(encoding="utf-8"))
        self.assertEqual(gen["smu_triax.kicad_pro"], PRO_FILE.read_text(encoding="utf-8"))

    def test_tht_only_zero_smt_architecture_and_keithley_2600_pinout(self):
        # Zero SMD pads anywhere on smu_triax.kicad_pcb -> bare-PCB fab only (no SMT assembly)
        smd_pads = [p for p in self.pcb.pads if p["ptype"] == "smd"]
        self.assertEqual(smd_pads, [])

        j1 = self.pcb.footprints["J1"]
        self.assertEqual(j1["fp_id"], "board:Phoenix_IC_2.5_8-STF-5.08_Straight")
        j1_nets = {p["num"]: p["net"] for p in j1["pads"] if p["num"]}
        self.assertEqual(
            j1_nets,
            {
                "1": "FORCE_LO",
                "2": "SENSE_LO",
                "3": "GUARD",
                "4": "FORCE_HI",
                "5": "GUARD",
                "6": "GUARD",
                "7": "GUARD",
                "8": "SENSE_HI",
            },
        )
        npth_flange = [p for p in j1["pads"] if p["ptype"] == "np_thru_hole"]
        self.assertEqual(len(npth_flange), 2)
        self.assertAlmostEqual(
            abs(npth_flange[1]["wx"] - npth_flange[0]["wx"]),
            st.PHOENIX_FLANGE_SPAN_MM,
            places=3,
        )

        # J2 = SENSE LO, J3 = HI, J4 = SENSE HI (all Trompeter CBJ70 3-lug TRB THT jacks)
        expected_triax = (
            ("J2", st.TRIAX_SENSE_LO_X_MM, "SENSE_LO", "FORCE_LO"),
            ("J3", st.TRIAX_HI_X_MM, "FORCE_HI", "GUARD"),
            ("J4", st.TRIAX_SENSE_HI_X_MM, "SENSE_HI", "GUARD"),
        )
        for ref, exp_x, exp_sig, exp_guard in expected_triax:
            fp = self.pcb.footprints[ref]
            self.assertEqual(fp["fp_id"], "board:Triax_Trompeter_CBJ70")
            self.assertAlmostEqual(fp["x"], exp_x, places=3)
            self.assertAlmostEqual(fp["y"], st.TRIAX_Y_MM, places=3)
            p1 = [p for p in fp["pads"] if p["num"] == "1"]
            p2 = [p for p in fp["pads"] if p["num"] == "2"]
            p3 = [p for p in fp["pads"] if p["num"] == "3"]
            self.assertEqual(p1[0]["net"], exp_sig)
            self.assertEqual(p2[0]["net"], exp_guard)
            self.assertEqual(len(p3), 4)
            self.assertEqual({p["net"] for p in p3}, {"CHASSIS_GND"})

        # Guarded center signals route strictly on F.Cu with 0 vias; GUARD and FORCE_LO span all 4 layers
        for snet in ("SENSE_LO", "FORCE_HI", "SENSE_HI"):
            segs = [s for s in self.pcb.segments if s["net"] == snet]
            vias = [v for v in self.pcb.vias if v["net"] == snet]
            self.assertGreaterEqual(len(segs), 2, snet)
            self.assertEqual({s["layer"] for s in segs}, {"F.Cu"}, snet)
            self.assertEqual(vias, [], snet)

        for gnet in ("GUARD", "FORCE_LO", "CHASSIS_GND"):
            segs = [s for s in self.pcb.segments if s["net"] == gnet]
            self.assertEqual({s["layer"] for s in segs}, {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"}, gnet)

        # J5 M3 LO lug on FORCE_LO and JP1 strapping FORCE_LO <-> CHASSIS_GND
        self.assertEqual(self.pcb.footprints["J5"]["pads"][0]["net"], "FORCE_LO")
        jp1_nets = {p["num"]: p["net"] for p in self.pcb.footprints["JP1"]["pads"]}
        self.assertEqual(jp1_nets, {"1": "FORCE_LO", "2": "CHASSIS_GND"})

        silk_texts = [t[1] for t in find_all(self.pcb.tree, "gr_text") if len(t) > 1]
        self.assertTrue(any("42Vpk" in txt for txt in silk_texts))

    def test_drc_fabrication_outputs_and_four_watertight_nested_enclosure_stls(self):
        rpt = (FAB_DIR / "smu_triax-drc.rpt").read_text(encoding="utf-8")
        self.assertIn("** Found 0 DRC violations **", rpt)
        self.assertIn("** Found 0 unconnected pads **", rpt)
        self.assertIn("** Found 0 Footprint errors **", rpt)

        for name in (
            "smu_triax-F_Cu.gtl",
            "smu_triax-In1_Cu.g1",
            "smu_triax-In2_Cu.g2",
            "smu_triax-B_Cu.gbl",
            "smu_triax-F_Mask.gts",
            "smu_triax-B_Mask.gbs",
            "smu_triax-Edge_Cuts.gm1",
            "smu_triax-job.gbrjob",
        ):
            p = FAB_DIR / "gerbers" / name
            self.assertTrue(p.is_file(), name)
            self.assertGreater(p.stat().st_size, 150, name)

        with (FAB_DIR / "smu_triax-bom.csv").open(encoding="utf-8", newline="") as f:
            bom = list(csv.DictReader(f))
        self.assertEqual(len(bom), 4)
        self.assertTrue((FAB_DIR / "smu_triax-pcb.pdf").is_file())
        self.assertTrue((FAB_DIR / "smu_triax.d356").is_file())

        expected_stls = st.build_enclosure_stls()
        self.assertEqual(len(expected_stls), 4)
        volumes_mm3: dict[str, float] = {}
        bboxes: dict[str, tuple[float, float, float, float, float, float]] = {}
        for stl_name, gen_bytes in expected_stls.items():
            stl_path = FAB_DIR / stl_name
            self.assertTrue(stl_path.is_file(), stl_name)
            disk_bytes = stl_path.read_bytes()
            self.assertEqual(disk_bytes, gen_bytes, stl_name)
            bbox, vol_mm3, ntri = _inspect_watertight_stl(disk_bytes)
            self.assertGreater(ntri, 500, stl_name)
            self.assertGreater(vol_mm3, 1200.0, stl_name)
            volumes_mm3[stl_name] = vol_mm3
            bboxes[stl_name] = bbox

        # Verify thin conductive inner Faraday liner pair uses < 18 g of Multi3D Electrifi (rho ~= 2.5 g/cm^3)
        liner_cm3 = (
            volumes_mm3["smu-triax-inner-liner-base.stl"]
            + volumes_mm3["smu-triax-inner-liner-lid.stl"]
        ) / 1000.0
        electrifi_mass_g = liner_cm3 * 2.5
        self.assertGreater(electrifi_mass_g, 5.0)
        self.assertLess(electrifi_mass_g, 18.0)

        # Verify outer structural PETG/PC-Blend snap-fit shell strictly encloses the inner Faraday liner
        # with thicker 2.60 mm Y-walls and 3.60 mm X-walls (+ 0.25 mm slip-fit gap)
        lx0, lx1, ly0, ly1, _, _ = bboxes["smu-triax-inner-liner-lid.stl"]
        sx0, sx1, sy0, sy1, _, sz1 = bboxes["smu-triax-outer-shell-lid.stl"]
        self.assertAlmostEqual((lx0 - sx0), st.SHELL_WALL_X_MM + st.SHELL_LINER_CLEARANCE_MM, places=2)
        self.assertAlmostEqual((sx1 - lx1), st.SHELL_WALL_X_MM + st.SHELL_LINER_CLEARANCE_MM, places=2)
        self.assertAlmostEqual((ly0 - sy0), st.SHELL_WALL_Y_MM + st.SHELL_LINER_CLEARANCE_MM, places=2)
        self.assertAlmostEqual((sy1 - ly1), st.SHELL_WALL_Y_MM + st.SHELL_LINER_CLEARANCE_MM, places=2)
        self.assertAlmostEqual(sz1, 18.35, places=2)

    def test_five_part_3d_assembled_zero_interference_and_four_snap_latches(self):
        csg = st._enclosure_csg_definitions()
        _, _, _, _, fn_lb = csg["smu-triax-inner-liner-base.stl"]
        _, _, _, _, fn_ll = csg["smu-triax-inner-liner-lid.stl"]
        _, sxs, sys_, _, fn_sb = csg["smu-triax-outer-shell-base.stl"]
        _, _, _, _, fn_sl = csg["smu-triax-outer-shell-lid.stl"]

        # Check bending strain eps_max = 3 * t * delta / (2 * L^2) <= 2.5% for PETG / PC-Blend / ASA
        l_eff_mm = 7.80  # Z_base = 3.80 root -> 11.60 barb center
        eps_max = (3.0 * st.SNAP_BEAM_THICK_MM * st.SNAP_BARB_ENGAGE_MM) / (2.0 * l_eff_mm * l_eff_mm)
        self.assertLess(eps_max, 0.025)

        # Sample unified 3D Z_pcb world coordinates across every X/Y cell and Z_pcb in [-9.25, +13.04]:
        #   PCB:             0 <= x <= 58.0, 0 <= y <= 28.5, 0.0 <= z_pcb <= 1.60 (outside drills)
        #   liner-base:      z_lb  = z_pcb + 5.45
        #   liner-lid:       z_ll  = 7.55 - z_pcb
        #   outer-shell-base: z_sb = z_pcb + 9.25
        #   outer-shell-lid:  z_sl = 13.04 - z_pcb
        z_world_planes = sorted(
            {
                -9.25,
                -5.45,
                -5.31,
                0.0,
                0.80,
                1.35,
                1.60,
                1.75,
                2.95,
                3.55,
                4.15,
                7.55,
                10.64,
                13.04,
            }
        )
        m3_holes = [(hx, hy, 1.70) for _, hx, hy in st.CORNER_MOUNT_HOLES_MM] + [
            (hx, hy, 2.05) for _, hx, hy in st.FLANGE_ACCESS_HOLES_MM
        ]

        def in_pcb_solid(x: float, y: float, z_pcb: float) -> bool:
            if not (0.0 <= x <= st.SMU_ADAPTER_WIDTH_MM and 0.0 <= y <= st.SMU_ADAPTER_HEIGHT_MM and 0.0 <= z_pcb <= st.PCB_THICKNESS_MM):
                return False
            return not any((x - hx) ** 2 + (y - hy) ** 2 <= r * r for hx, hy, r in m3_holes)

        xs_mid = [0.5 * (sxs[i] + sxs[i + 1]) for i in range(len(sxs) - 1)]
        ys_mid = [0.5 * (sys_[j] + sys_[j + 1]) for j in range(len(sys_) - 1)]
        zs_mid = [0.5 * (z_world_planes[k] + z_world_planes[k + 1]) for k in range(len(z_world_planes) - 1)]

        collisions = []
        for x in xs_mid:
            for y in ys_mid:
                for zp in zs_mid:
                    occ = []
                    if in_pcb_solid(x, y, zp):
                        occ.append("pcb")
                    if fn_lb(x, y, zp + 5.45):
                        occ.append("liner_base")
                    if fn_ll(x, y, 7.55 - zp):
                        occ.append("liner_lid")
                    if fn_sb(x, y, zp + 9.25):
                        occ.append("shell_base")
                    if fn_sl(x, y, 13.04 - zp):
                        occ.append("shell_lid")
                    if len(occ) > 1:
                        collisions.append((round(x, 3), round(y, 3), round(zp, 3), tuple(occ)))
                        if len(collisions) >= 5:
                            break
        self.assertEqual(collisions, [], f"3D assembled voxel overlap detected: {collisions}")

        # Verify all 4 cantilever snap barbs (-X/+X at Y = 7.25, 21.25 mm) positively overlap
        # above outer-shell-lid's solid keeper bridge and remain >= 1.00 mm clear of the Faraday liner
        for side_sign in (-1.0, 1.0):
            x_barb = 0.5 * st.SMU_ADAPTER_WIDTH_MM + side_sign * 32.85  # Inside 0.70 mm undercut barb (32.40..33.10)
            x_gap = 0.5 * st.SMU_ADAPTER_WIDTH_MM + side_sign * 30.45   # Inside 1.00 mm inward release air gap (29.95..30.95)
            for cy in st.SNAP_CENTERS_Y_MM:
                # At locked barb Z_pcb = +2.35 mm (Z_base = 11.60, Z_lid = 10.69): barb is solid inside open keeper window
                self.assertTrue(fn_sb(x_barb, cy, 2.35 + 9.25), (side_sign, cy))
                self.assertFalse(fn_sl(x_barb, cy, 13.04 - 2.35), (side_sign, cy))
                # Directly below at Z_pcb = -1.00 mm (Z_lid = 14.04): lid keeper strap is solid directly beneath the barb!
                self.assertTrue(fn_sl(x_barb, cy, 13.04 - (-1.00)), (side_sign, cy))
                # Inward deflection gap behind the snap stem is completely clear of both liner and shell
                self.assertFalse(fn_sb(x_gap, cy, 2.35 + 9.25), (side_sign, cy))
                self.assertFalse(fn_lb(x_gap, cy, 2.35 + 5.45), (side_sign, cy))
                self.assertFalse(fn_ll(x_gap, cy, 7.55 - 2.35), (side_sign, cy))


if __name__ == "__main__":
    unittest.main()
