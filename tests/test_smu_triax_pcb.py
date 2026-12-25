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
from itertools import product
import math
import os
import re
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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

    def test_fabrication_paths_are_relative_to_invoking_directory(self):
        with TemporaryDirectory() as temp_dir:
            project = Path(temp_dir).resolve()
            cwd = Path.cwd()
            try:
                os.chdir(project)
                with (
                    patch("shutil.which", return_value="/usr/bin/kicad-cli"),
                    patch.object(st, "build_enclosure_stls", return_value={}),
                    patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "")) as run,
                ):
                    result = st.main(["--write", "--fab", "--output", "board", "--fab-dir", "fab", "--quiet"])
            finally:
                os.chdir(cwd)

            self.assertEqual(result, 0)
            board_path = project / "board" / PCB_FILE.name
            self.assertTrue(board_path.is_file())
            self.assertTrue((project / "fab" / "smu_triax-bom.csv").is_file())
            self.assertTrue(run.call_args_list)
            for call in run.call_args_list:
                command = call.args[0]
                cli_cwd = project / call.kwargs["cwd"]
                self.assertEqual((cli_cwd / command[-1]).resolve(), board_path)
                output = (cli_cwd / command[command.index("-o") + 1]).resolve()
                self.assertTrue(output.is_relative_to(project / "fab"), output)

    def test_sense_hi_trace_is_exposed_in_top_mask_gerber(self):
        mask = (FAB_DIR / "gerbers" / "smu_triax-F_Mask.gts").read_text(encoding="utf-8")
        self.assertIn("%FSLAX46Y46*%", mask)
        # KiCad plots in millionths of a millimeter with Y inverted. Require
        # both strokes from the mask cutoff through the bend to J1 pin 8.
        for start, end in (
            ("X47000000Y-15350000", "X47000000Y-15800000"),
            ("X47000000Y-15800000", "X48780000Y-16510000"),
        ):
            with self.subTest(start=start, end=end):
                self.assertRegex(mask, rf"(?m)^(?:{start}D02\*\n{end}D01|{end}D02\*\n{start}D01)\*$")

    def test_tht_only_zero_smt_architecture_and_keithley_2600_pinout(self):
        # Zero SMD pads anywhere on smu_triax.kicad_pcb -> bare-PCB fab only (no SMT assembly)
        smd_pads = [p for p in self.pcb.pads if p["ptype"] == "smd"]
        self.assertEqual(smd_pads, [])

        j1 = self.pcb.footprints["J1"]
        self.assertEqual(j1["fp_id"], "board:Phoenix_ICV_2.5_8-GF-5.08_1825750")
        self.assertEqual(j1["side"], "B.Cu")
        self.assertEqual(j1["props"]["Value"], "Phoenix_1758076")
        self.assertIn("1758076", j1["props"]["Datasheet"])
        # Phoenix 1825750 drilling plan: two tails per contact, with the flange
        # hole axis halfway between the two 5.08 mm-pitch rows.
        for pin in range(1, 9):
            tails = [p for p in j1["pads"] if p["num"] == str(pin)]
            self.assertEqual(len(tails), 2)
            for pad, dy in zip(sorted(tails, key=lambda p: p["wy"]), (-2.54, 2.54), strict=True):
                self.assertAlmostEqual(pad["wx"], j1["x"] + (pin - 4.5) * 5.08, places=3)
                self.assertAlmostEqual(pad["wy"], j1["y"] + dy, places=3)
                self.assertEqual(pad["drill"], 1.40)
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
        self.assertEqual({p["drill"] for p in npth_flange}, {2.40})
        self.assertAlmostEqual(
            abs(npth_flange[1]["wx"] - npth_flange[0]["wx"]),
            45.72,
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

        # Adjacent 3-lug TRB jacks maintain >= 15.50 mm pitch (16.00 mm nominal) so mated
        # Pomona 5223 / Trompeter PL75 bayonet plug collars (14.48 mm max OD) clear by >= 1.00 mm
        max_plug_collar_od_mm = 14.48
        triax_xs = [self.pcb.footprints[r]["x"] for r in ("J2", "J3", "J4")]
        for xa, xb in zip(triax_xs, triax_xs[1:]):
            pitch = xb - xa
            self.assertAlmostEqual(pitch, 16.00, places=3)
            self.assertGreaterEqual(pitch - max_plug_collar_od_mm, 1.00)
        for snet in ("SENSE_LO", "FORCE_HI", "SENSE_HI"):
            segs = [s for s in self.pcb.segments if s["net"] == snet]
            vias = [v for v in self.pcb.vias if v["net"] == snet]
            self.assertGreaterEqual(len(segs), 2, snet)
            self.assertEqual({s["layer"] for s in segs}, {"F.Cu"}, snet)
            self.assertEqual(vias, [], snet)

        for gnet in ("GUARD", "FORCE_LO", "CHASSIS_GND"):
            segs = [s for s in self.pcb.segments if s["net"] == gnet]
            self.assertEqual({s["layer"] for s in segs}, {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"}, gnet)

        # J5 external 2-pole 5.00 mm THT screw block (1 = FORCE_LO, 2 = CHASSIS_GND), replacing old M3 lug + JP1
        self.assertNotIn("JP1", self.pcb.footprints)
        j5 = self.pcb.footprints["J5"]
        self.assertEqual(
            j5["fp_id"],
            "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal",
        )
        j5_nets = {p["num"]: p["net"] for p in j5["pads"]}
        self.assertEqual(j5_nets, {"1": "FORCE_LO", "2": "CHASSIS_GND"})
        p1, p2 = sorted(j5["pads"], key=lambda p: int(p["num"]))
        self.assertAlmostEqual(p2["wx"] - p1["wx"], 5.00, places=3)
        self.assertGreaterEqual((p2["wx"] - p1["wx"]) - 0.5 * (p1["w"] + p2["w"]), 1.50)
        self.assertNotIn("insideArea", DRU_FILE.read_text(encoding="utf-8"))

        silk_texts = [t[1] for t in find_all(self.pcb.tree, "gr_text") if len(t) > 1]
        self.assertTrue(any("42Vpk" in txt for txt in silk_texts))
        self.assertTrue(any("BRIDGE 1-2: LO=SHD" in txt for txt in silk_texts))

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
        self.assertEqual(len(bom), 3)
        j1_bom = next(row for row in bom if row["Refs"] == "J1")
        self.assertEqual(j1_bom["Value"], self.pcb.footprints["J1"]["props"]["Value"])
        self.assertEqual(j1_bom["Datasheet"], self.pcb.footprints["J1"]["props"]["Datasheet"])
        with (FAB_DIR / "smu_triax-pos.csv").open(encoding="utf-8", newline="") as f:
            j1_pos = next(row for row in csv.DictReader(f) if row["Ref"] == "J1")
        self.assertEqual(j1_pos["Side"], "bottom")
        self.assertEqual(j1_pos["Val"], j1_bom["Value"])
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
        self.assertAlmostEqual(sz1, st.SHELL_LID_FACE_Z_MM - (-5.31), places=2)
        self.assertAlmostEqual(sz1, 17.51, places=2)
        # Full 10.80 mm CBJ70 3-lug TRB barrel (+12.24..+23.04 mm) & >= 5.50 mm below bayonet lug pins (+17.82 mm)
        self.assertLessEqual(st.SHELL_LID_FACE_Z_MM, 12.24)
        self.assertGreaterEqual(17.82 - st.SHELL_LID_FACE_Z_MM, 5.50)

    def test_enclosure_parts_and_pcb_clear_each_other_and_snap_latches_engage(self):
        csg = st._enclosure_csg_definitions()
        _, _, _, _, fn_lb = csg["smu-triax-inner-liner-base.stl"]
        _, _, _, _, fn_ll = csg["smu-triax-inner-liner-lid.stl"]
        _, _, _, _, fn_sb = csg["smu-triax-outer-shell-base.stl"]
        _, _, _, _, fn_sl = csg["smu-triax-outer-shell-lid.stl"]
        lb, ll, sb, sl = (st.LINER_BASE_FLOOR_Z_MM, st.LINER_LID_FACE_Z_MM,
                          st.SHELL_BASE_FLOOR_Z_MM, st.SHELL_LID_FACE_Z_MM)

        # Check bending strain eps_max = 3 * t * delta / (2 * L^2) <= 2.5% for PETG / PC-Blend / ASA
        l_eff_mm = 8.10  # Z_base = 3.80 root -> 11.90 barb center
        eps_max = (3.0 * st.SNAP_BEAM_THICK_MM * st.SNAP_BARB_ENGAGE_MM) / (2.0 * l_eff_mm * l_eff_mm)
        self.assertLess(eps_max, 0.025)

        # The emitted STL occupies complete cells. Join the lattices so that
        # a thin occupied cell from either liner or shell is sampled as well.
        x_planes = sorted({x for _, xs, _, _, _ in csg.values() for x in xs})
        y_planes = sorted({y for _, _, ys, _, _ in csg.values() for y in ys})
        transforms = ((lb, 1), (ll, -1), (sb, 1), (sl, -1))
        z_world_planes = sorted({0.0, st.PCB_THICKNESS_MM} | {
            round(offset + sign * z, 4)
            for (_, _, _, zs, _), (offset, sign) in zip(csg.values(), transforms, strict=True)
            for z in zs
        })
        m3_holes = [(hx, hy, 1.70) for _, hx, hy in st.CORNER_MOUNT_HOLES_MM] + [
            (hx, hy, 1.20) for _, hx, hy in st.FLANGE_ACCESS_HOLES_MM
        ]

        def in_pcb_solid(x: float, y: float, z_pcb: float) -> bool:
            if not (0.0 <= x <= st.SMU_ADAPTER_WIDTH_MM and 0.0 <= y <= st.SMU_ADAPTER_HEIGHT_MM and 0.0 <= z_pcb <= st.PCB_THICKNESS_MM):
                return False
            return not any((x - hx) ** 2 + (y - hy) ** 2 <= r * r for hx, hy, r in m3_holes)

        def midpoints(planes):
            return [0.5 * (a + b) for a, b in zip(planes, planes[1:])]

        for x, y, zp in product(*(midpoints(p) for p in (x_planes, y_planes, z_world_planes))):
            occupied = (in_pcb_solid(x, y, zp), fn_lb(x, y, zp - lb), fn_ll(x, y, ll - zp),
                        fn_sb(x, y, zp - sb), fn_sl(x, y, sl - zp))
            if sum(occupied) > 1:
                self.fail(f"Enclosure/PCB overlap at {(x, y, zp)}: {occupied}")

        # Verify all 4 cantilever snap barbs (-X/+X at Y = 7.25, 21.25 mm) positively overlap
        # above outer-shell-lid's solid keeper bridge and remain >= 1.00 mm clear of the Faraday liner
        half_w = 0.5 * st.SMU_ADAPTER_WIDTH_MM
        for side_sign in (-1.0, 1.0):
            x_barb = half_w + side_sign * (half_w + 3.85)  # Inside 0.70 mm undercut barb
            x_gap = half_w + side_sign * (half_w + 1.45)   # Inside 1.00 mm inward release air gap
            for cy in st.SNAP_CENTERS_Y_MM:
                # At locked barb Z_pcb = +2.35 mm (Z_base = 11.60, Z_lid = 10.69): barb is solid inside open keeper window
                self.assertTrue(fn_sb(x_barb, cy, 2.35 - sb), (side_sign, cy))
                self.assertFalse(fn_sl(x_barb, cy, sl - 2.35), (side_sign, cy))
                # Below the barb, the keeper strap remains solid.
                self.assertTrue(fn_sl(x_barb, cy, sl - (-1.00)), (side_sign, cy))
                # Inward deflection gap behind the snap stem is completely clear of both liner and shell
                self.assertFalse(fn_sb(x_gap, cy, 2.35 - sb), (side_sign, cy))
                self.assertFalse(fn_lb(x_gap, cy, 2.35 - lb), (side_sign, cy))
                self.assertFalse(fn_ll(x_gap, cy, ll - 2.35), (side_sign, cy))

    def test_j1_pin_header_fits_the_row_nearest_j5(self) -> None:
        """The 2602B outputs are sockets, so J1 is a pin header in one of the two hole rows."""
        fps = self.pcb.footprints
        pads = [p for p in fps["J1"]["pads"] if p["num"]]
        row = max(p["wy"] for p in pads)
        pins = sorted((p for p in pads if p["wy"] == row), key=lambda p: p["wx"])
        self.assertEqual([p["num"] for p in pins], [str(n) for n in range(1, 9)])
        for a, b in zip(pins, pins[1:]):
            self.assertAlmostEqual(b["wx"] - a["wx"], 5.08, places=3)
        for p in pins:
            self.assertAlmostEqual(p["drill"], 1.40, places=2)
        # Body reaches 4.80 mm to one side of the pins and 3.80 mm to the other (KiCad MSTBV
        # outline). Take 4.80 mm both ways so either keying direction fits, and the flanged width.
        x0, x1 = pins[0]["wx"] - 7.62, pins[-1]["wx"] + 7.62
        for ref, fp in fps.items():
            if ref == "J1":
                continue
            for p in fp["pads"]:
                r = p["drill"] / 2 + 0.5
                clear = p["wx"] + r < x0 or p["wx"] - r > x1 or p["wy"] + r < row - 4.8 or p["wy"] - r > row + 4.8
                self.assertTrue(clear, f"{ref}.{p['num']} is under the J1 header body")

    def test_installed_components_clear_all_enclosure_parts(self):
        csg = st._enclosure_csg_definitions()
        transforms = ((st.LINER_BASE_FLOOR_Z_MM, 1), (st.LINER_LID_FACE_Z_MM, -1),
                      (st.SHELL_BASE_FLOOR_Z_MM, 1), (st.SHELL_LID_FACE_Z_MM, -1))
        parts = []
        for (name, (_, xs, ys, zs, solid)), (offset, sign) in zip(csg.items(), transforms, strict=True):
            world_zs = sorted(offset + sign * z for z in zs)
            parts.append((name, tuple(zip(xs, xs[1:])), tuple(zip(ys, ys[1:])),
                          tuple(zip(world_zs, world_zs[1:])), solid, offset, sign))

        def check_envelope(label, x0, x1, y0, y1, z0, z1, *, radius=None, liner_only=False):
            for name, xs, ys, zs, solid, offset, sign in parts:
                if liner_only and "liner" not in name:
                    continue
                intervals = (
                    [(a, b) for a, b in axis if min(b, hi) - max(a, lo) > 1e-7]
                    for axis, lo, hi in ((xs, x0, x1), (ys, y0, y1), (zs, z0, z1))
                )
                for (xa, xb), (ya, yb), (za, zb) in product(*intervals):
                    if radius is not None:
                        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                        dx, dy = max(xa - cx, 0, cx - xb), max(ya - cy, 0, cy - yb)
                        if dx**2 + dy**2 >= radius**2:
                            continue
                    x, y, z = (xa + xb) / 2, (ya + yb) / 2, (za + zb) / 2
                    if solid(x, y, sign * (z - offset)):
                        self.fail(f"{label} intersects {name} near {(x, y, z)} mm")

        # Conservative occupied envelopes from the two Phoenix drawings, in
        # the same coordinates as the mounted 1825750 clearance model.
        j1 = self.pcb.footprints["J1"]
        x, y = j1["x"], j1["y"]
        check_envelope("J1 receptacle", x - 21.07, x + 21.07, y - 3.90, y + 6.30, -19.00, 0)
        check_envelope("J1 mated plug", x - 21.07, x + 21.07, y - 3.90, y + 11.10, -29.90, -19.00)
        for mount in (pad for pad in j1["pads"] if pad["ptype"] == "np_thru_hole"):
            mx = mount["wx"]
            check_envelope("J1 flange", mx - 2.52, mx + 2.52, y - 2.50, y + 2.50, -10.70, 0)
        for tail in (pad for pad in j1["pads"] if pad["num"]):
            tx, ty = tail["wx"], tail["wy"]
            check_envelope("J1 solder tail", tx - .60, tx + .60, ty - .25, ty + .25, 0, 3.60)

        # CBJ70 shoulder and barrel sizes are independent of the enclosure, and mated
        # 3-lug TRB male cable plug coupling collars (Trompeter PL75 / Keithley 4200-TRX,
        # 14.48 mm OD -> R = 7.24 mm, pushing down to Z_pcb = +13.00 mm = 10.04 mm axial travel
        # past barrel tip +23.04 mm) clear the entire housing and J5 without interference.
        for ref in ("J2", "J3", "J4"):
            jack = self.pcb.footprints[ref]
            x, y = jack["x"], jack["y"]
            for label, radius, z0, z1 in (
                ("shoulder", 6.35, 1.93, 12.24), ("barrel", 4.825, 12.24, 23.04),
                ("bayonet lugs", 6.01, 17.82, 19.38),
                ("PL75 mated triax cable coupling collar", 7.24, 13.00, 28.00),
            ):
                check_envelope(f"{ref} {label}", x - radius, x + radius, y - radius, y + radius,
                               z0, z1, radius=radius)
            for pad in jack["pads"]:
                px, py = pad["wx"], pad["wy"]
                check_envelope(f"{ref} solder pin", px - .78, px + .78, py - .78, py + .78, -2.36, 1.93,
                               radius=.78)

        # KiCad exports a B.Cu part with a 180 deg X rotation, so for this
        # model pcb_y = placement_y + (VRML local y, 0.1 in units * 2.54).
        # The housing and mated plug must land on the footprint's B.Fab span.
        wrl = (REPO_ROOT / "board/lib/3dmodels/Phoenix_ICV_2.5_8-GF-5.08_1825750.wrl").read_text()
        local_y = [float(m) * 2.54 for m in re.findall(r"(?m)^\s*-?[\d.]+ (-?[\d.]+) -?[\d.]+,?\s*$", wrl)]
        self.assertTrue(local_y)
        self.assertAlmostEqual(min(local_y), -3.90, delta=0.05)
        self.assertAlmostEqual(max(local_y), 11.10, delta=0.05)

        # Installed parts must also clear each other: J1 housing and flanges
        # against the J5 2-pole MKDS solder pins and the CBJ70 jack solder legs.
        j1y = j1["y"]
        boxes = [("J1 housing", j1["x"] - 21.07, j1["x"] + 21.07, j1y - 3.90, j1y + 6.30, -19.00, 0.0)]
        boxes += [("J1 flange", m["wx"] - 2.52, m["wx"] + 2.52, j1y - 2.50, j1y + 2.50, -10.70, 0.0)
                  for m in j1["pads"] if m["ptype"] == "np_thru_hole"]
        j5 = self.pcb.footprints["J5"]
        j5_pins = [
            (p["wx"] - 0.65, p["wx"] + 0.65, p["wy"] - 0.65, p["wy"] + 0.65, -3.40, 0.0)
            for p in j5["pads"]
        ]
        legs = [(p["wx"] - .78, p["wx"] + .78, p["wy"] - .78, p["wy"] + .78, -2.36, 0.0)
                for ref in ("J2", "J3", "J4") for p in self.pcb.footprints[ref]["pads"]]
        for label, ax0, ax1, ay0, ay1, az0, az1 in boxes:
            for other in [("J5 solder pin",) + jp for jp in j5_pins] + [("jack leg",) + leg for leg in legs]:
                _, bx0, bx1, by0, by1, bz0, bz1 = other
                overlap = (min(ax1, bx1) > max(ax0, bx0) and min(ay1, by1) > max(ay0, by0)
                           and min(az1, bz1) > max(az0, bz0))
                self.assertFalse(overlap, f"{label} intersects {other[0]} at {other[1:]}")

        # Verify J5 2-pole MKDS 1,5/ 2 body, B.Cu solder tails, and external EBP 2-5 comb bridge / wire portal
        # clear all 4 enclosure STLs, maintain >= 1.50 mm clearance from the conductive Faraday liner,
        # and are walled off from the inner Faraday cavity by the solid 1.05 mm insulating PETG U-collar.
        x5, y5 = j5["x"], j5["y"]
        check_envelope("J5 MKDS body", x5 - 2.50, x5 + 7.50, y5 - 5.20, y5 + 4.50, 1.65, 15.40)
        check_envelope("J5 EBP 2-5 comb bridge & wire portal", x5 - 1.40, x5 + 6.40, y5 + 4.50, y5 + 10.20, 4.50, 8.80)
        for pin in j5["pads"]:
            px, py = pin["wx"], pin["wy"]
            check_envelope(f"J5 solder pin {pin['num']}", px - 0.55, px + 0.55, py - 0.55, py + 0.55, -3.40, 1.60)
            if pin["net"] == "FORCE_LO":
                check_envelope(
                    "J5 FORCE_LO pin >= 1.50 mm clearance to conductive liner",
                    px - 2.05,
                    px + 2.05,
                    py - 2.05,
                    py + 2.05,
                    -4.90,
                    st.LINER_LID_FACE_Z_MM,
                    liner_only=True,
                )
        # Confirm solid insulating PETG U-collar walls off J5 on -X, -Y, and +X at mid-height Z_pcb = +6.0 mm
        _, _, _, _, fn_sl = csg["smu-triax-outer-shell-lid.stl"]
        z_lid_mid = st.SHELL_LID_FACE_Z_MM - 6.00
        self.assertTrue(fn_sl(25.00, 29.80, z_lid_mid))  # -X PETG barrier wall
        self.assertTrue(fn_sl(37.00, 29.80, z_lid_mid))  # +X PETG barrier wall
        self.assertTrue(fn_sl(31.00, 23.50, z_lid_mid))  # -Y PETG barrier wall
        self.assertFalse(fn_sl(31.00, 36.50, z_lid_mid)) # +Y open wire/bridge portal


if __name__ == "__main__":
    unittest.main()
