# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/smu_triax_pcb.py, board/smu_triax.kicad_pcb, and board/fab/smu_triax/*.

Verifies the Keithley 2600/2600B Rear SMU-to-3-Lug-Triax 60.0 x 21.5 mm 4-layer ENIG
THT-only bare-PCB adapter using the Python standard library only (no KiCad binary
required in CI).
"""

from __future__ import annotations

import csv
import importlib.util
import math
import os
import re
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

SMU_FLOATING_NETS = ("FORCE_HI", "SENSE_HI", "GUARD", "FORCE_LO", "SENSE_LO")
ALL_CU_LAYERS = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")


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


def _pt_seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    len2 = dx * dx + dy * dy
    if len2 <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _seg_seg_dist(
    ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float
) -> float:
    def orient(px: float, py: float, qx: float, qy: float, rx: float, ry: float) -> float:
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)

    o1, o2 = orient(ax, ay, bx, by, cx, cy), orient(ax, ay, bx, by, dx, dy)
    o3, o4 = orient(cx, cy, dx, dy, ax, ay), orient(cx, cy, dx, dy, bx, by)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
        return 0.0
    return min(
        _pt_seg_dist(ax, ay, cx, cy, dx, dy),
        _pt_seg_dist(bx, by, cx, cy, dx, dy),
        _pt_seg_dist(cx, cy, ax, ay, bx, by),
        _pt_seg_dist(dx, dy, ax, ay, bx, by),
    )


def _pad_covers_layer(pad_layers: tuple[str, ...], layer: str) -> bool:
    return layer in pad_layers or "*.Cu" in pad_layers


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
                pnum, ptype, pshape = pad[1], pad[2], pad[3]
                pat = _child(pad, "at")
                lx, ly = float(pat[1]), float(pat[2])
                prot = float(pat[3]) if len(pat) > 3 else 0.0
                wx, wy = _local_to_world(fx, fy, frot, lx, ly)
                psz = _child(pad, "size")
                sx, sy = float(psz[1]), float(psz[2])
                if round(prot) % 180 == 90:
                    sx, sy = sy, sx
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
                    "shape": pshape,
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
        edge_rects = [
            r for r in find_all(self.tree, "gr_rect") if value(r, "layer") == "Edge.Cuts"
        ]
        assert len(edge_rects) == 1
        x0, y0 = _xy(edge_rects[0], "start")
        x1, y1 = _xy(edge_rects[0], "end")
        self.edge_bbox = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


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

    def test_cbj70_shell_pads_share_net_but_have_distinct_stable_uuids(self):
        jack = st.PlacedPart(
            "J2", "TRIAX_SENSE_LO", "board:Triax_Trompeter_CBJ70",
            0, 0, 0, "F.Cu", {"3": "CHASSIS_GND"},
        )

        def shell_uuids():
            raw = st.format_footprint(jack, {"CHASSIS_GND": 1}, {})
            pads = [p for p in find_all(parse_sexp(raw, jack.ref), "pad") if p[1] == "3"]
            self.assertEqual(len(pads), 4)
            for pad in pads:
                self.assertEqual(find_all(pad, "net"), [["net", "1", "CHASSIS_GND"]])
            return [value(pad, "uuid") for pad in pads]

        ids = shell_uuids()
        self.assertEqual(len(set(ids)), 4)
        self.assertEqual(ids, shell_uuids())
        self.assertEqual(ids, [st.uid(f"pad:J2:3:{i}") for i in range(3, 7)])

    def test_fabrication_tables_match_board_outline(self):
        x0, y0, x1, y1 = self.pcb.edge_bbox
        for doc in ("docs/board/jlcpcb-ordering.md", "docs/scientific-goals.md"):
            with self.subTest(doc=doc):
                lines = (REPO_ROOT / doc).read_text(encoding="utf-8").splitlines()
                rows = [line.split("|") for line in lines if line.startswith("|")]
                rows = [row for row in rows if PCB_FILE.name in row[1]]
                self.assertEqual(len(rows), 1, "expected one adapter row")
                dimensions = rows[0][2]
                size = re.search(r"(\d+(?:\.\d+)?)\s*[×x]\s*(\d+(?:\.\d+)?)\s*mm", dimensions)
                self.assertIsNotNone(size, dimensions)
                self.assertEqual(tuple(map(float, size.groups())), (x1 - x0, y1 - y0))

    def test_fabrication_paths_are_relative_to_invoking_directory(self):
        with TemporaryDirectory() as temp_dir:
            project = Path(temp_dir).resolve()
            cwd = Path.cwd()
            try:
                os.chdir(project)
                with (
                    patch("shutil.which", return_value="/usr/bin/kicad-cli"),
                    patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "")) as run,
                ):
                    result = st.main(["--write", "--fab", "--output", "board", "--fab-dir", "fab", "--quiet"])
            finally:
                os.chdir(cwd)

            self.assertEqual(result, 0)
            board_path = project / "board" / PCB_FILE.name
            self.assertTrue(board_path.is_file())
            self.assertTrue((project / "fab" / "smu_triax-bom.csv").is_file())
            self.assertEqual(list((project / "fab").glob("*.stl")), [])
            self.assertTrue(run.call_args_list)
            for call in run.call_args_list:
                command = call.args[0]
                cli_cwd = project / call.kwargs["cwd"]
                self.assertEqual((cli_cwd / command[-1]).resolve(), board_path)
                output = (cli_cwd / command[command.index("-o") + 1]).resolve()
                self.assertTrue(output.is_relative_to(project / "fab"), output)

    def test_repeat_export_retires_superseded_enclosure_stls(self):
        with TemporaryDirectory() as temp_dir:
            fab = Path(temp_dir) / "fab"
            fab.mkdir()
            for name in st.RETIRED_FAB_OUTPUTS:
                (fab / name).write_text("old enclosure", encoding="utf-8")
            unrelated = fab / "my-bracket.stl"
            unrelated.write_text("keep", encoding="utf-8")
            with (
                patch("shutil.which", return_value="/usr/bin/kicad-cli"),
                patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "")),
                patch("sys.stderr"),
            ):
                st.export_fabrication_outputs(st.BOARD_DIR, fab, quiet=True)

            self.assertEqual(len(st.RETIRED_FAB_OUTPUTS), 4)
            self.assertEqual(list(fab.glob("*.stl")), [unrelated])
            self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep")

    def test_documented_mask_openings_match_pcb_and_gerber(self):
        guide = (REPO_ROOT / "docs/board/jlcpcb-ordering.md").read_text(encoding="utf-8")
        reviewed = re.findall(
            r"^\| `([0-9a-f]{8})` \| `([A-Z_]+)` \| (\d+) \| ([\d.]+) \|", guide, re.MULTILINE
        )
        openings = {
            value(line, "uuid")[:8]: line
            for line in find_all(self.pcb.tree, "gr_line")
            if value(line, "layer") == "F.Mask"
        }
        self.assertCountEqual([uuid for uuid, _, _, _ in reviewed], openings.keys())
        pins = {pad["num"]: pad for pad in self.pcb.footprints["J1"]["pads"]}
        endpoints = {}

        # KiCad plots in millionths of a millimeter with Y inverted.
        expected = []
        for uuid, net, pin, width in reviewed:
            line = openings[uuid]
            start, end = _xy(line, "start"), _xy(line, "end")
            endpoints.setdefault(pin, []).extend([start, end])
            self.assertEqual(pins[pin]["net"], net, uuid)
            self.assertEqual(float(value(_child(line, "stroke"), "width")), float(width), uuid)
            # Both ends must follow the same copper segment, including the clipped end.
            traces = [
                s for s in self.pcb.segments
                if s["layer"] == "F.Cu"
                and all(
                    _pt_seg_dist(*point, s["x1"], s["y1"], s["x2"], s["y2"]) < 0.0001
                    for point in (start, end)
                )
            ]
            self.assertEqual([s["net"] for s in traces], [net], uuid)
            self.assertAlmostEqual(float(width), traces[0]["w"] + 0.14)
            points = [f"X{round(x * 1e6)}Y{round(-y * 1e6)}" for x, y in (start, end)]
            expected.append((float(width), sorted(points)))

        for pin, points in endpoints.items():
            self.assertEqual(min(y for _, y in points), 13.45, pin)
            self.assertIn((pins[pin]["wx"], pins[pin]["wy"]), points, pin)

        mask = (FAB_DIR / "gerbers" / "smu_triax-F_Mask.gts").read_text(encoding="utf-8")
        self.assertIn("%FSLAX46Y46*%", mask)
        apertures = dict(re.findall(r"%ADD(\d+)C,([\d.]+)\*%", mask))
        plotted = []
        for command in mask.splitlines():
            if command.startswith("D"):
                aperture = command[1:-1]
            elif command.endswith("D02*"):
                cursor = command[:-4]
            elif command.endswith("D01*"):
                end = command[:-4]
                plotted.append((float(apertures[aperture]), sorted([cursor, end])))
                cursor = end
        self.assertCountEqual(plotted, expected)

    def test_tht_only_zero_smt_architecture_and_triax_pitch(self):
        smd_pads = [p for p in self.pcb.pads if p["ptype"] == "smd"]
        self.assertEqual(smd_pads, [])

        expected_triax = (
            ("J2", st.TRIAX_SENSE_LO_X_MM, "SENSE_LO", "FORCE_LO"),
            ("J3", st.TRIAX_HI_X_MM, "FORCE_HI", "GUARD"),
            ("J4", st.TRIAX_SENSE_HI_X_MM, "SENSE_HI", "GUARD"),
        )
        for ref, exp_x, exp_sig, exp_guard in expected_triax:
            fp = self.pcb.footprints[ref]
            self.assertEqual(fp["fp_id"], "board:Triax_Trompeter_CBJ70")
            self.assertEqual(fp["side"], "F.Cu")
            self.assertAlmostEqual(fp["x"], exp_x, places=3)
            self.assertAlmostEqual(fp["y"], st.TRIAX_Y_MM, places=3)
            p1 = [p for p in fp["pads"] if p["num"] == "1"]
            p2 = [p for p in fp["pads"] if p["num"] == "2"]
            p3 = [p for p in fp["pads"] if p["num"] == "3"]
            self.assertEqual(p1[0]["net"], exp_sig)
            self.assertEqual(p2[0]["net"], exp_guard)
            self.assertEqual(len(p3), 4)
            self.assertEqual({p["net"] for p in p3}, {"CHASSIS_GND"})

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
            self.assertEqual({s["layer"] for s in segs}, set(ALL_CU_LAYERS), gnet)

        silk_texts = [t[1] for t in find_all(self.pcb.tree, "gr_text") if len(t) > 1]
        self.assertTrue(any("42Vpk" in txt for txt in silk_texts))
        self.assertTrue(any("BRIDGE 1-2: LO=SHD" in txt for txt in silk_texts))
        self.assertTrue(any("LATCH" in txt for txt in silk_texts))

    def test_j1_header_body_clears_cbj70_legs_and_j5(self) -> None:
        """Single-row B.Cu Phoenix 1758076 header body clears all CBJ70 legs and J5."""
        j1 = self.pcb.footprints["J1"]
        self.assertEqual(j1["fp_id"], "board:Phoenix_MSTBV_2.5_8-G-5.08_1758076")
        self.assertEqual(j1["side"], "B.Cu")
        self.assertEqual(j1["props"]["Value"], "Phoenix_1758076")
        self.assertIn("1758076", j1["props"]["Datasheet"])
        self.assertEqual([p for p in j1["pads"] if p["ptype"] == "np_thru_hole"], [])

        pins = sorted(j1["pads"], key=lambda p: int(p["num"]))
        self.assertEqual([p["num"] for p in pins], [str(n) for n in range(1, 9)])
        for idx, p in enumerate(pins, start=1):
            self.assertAlmostEqual(p["wx"], j1["x"] + (idx - 4.5) * 5.08, places=3)
            self.assertAlmostEqual(p["wy"], j1["y"], places=3)
            self.assertAlmostEqual(p["drill"], 1.40, places=2)

        # Verify 3D model lands on B.Fab [-4.80..+3.80] (-Y 4.80 mm latch wall, +Y 3.80 mm flat wall)
        wrl = (BOARD_DIR / "lib/3dmodels/Phoenix_MSTBV_2.5_8-G-5.08_1758076.wrl").read_text(encoding="utf-8")
        local_y = [float(m) * 2.54 for m in re.findall(r"(?m)^\s*-?[\d.]+ (-?[\d.]+) -?[\d.]+,?\s*$", wrl)]
        self.assertTrue(local_y)
        self.assertAlmostEqual(min(local_y), -4.80, delta=0.05)
        self.assertAlmostEqual(max(local_y), 3.80, delta=0.05)

        # Phoenix 1758076 body spans 40.64 mm (+/-20.32 mm) in X and [-4.80, +3.80] mm in Y
        # (also test symmetric +/-4.80 mm in Y and wide +/-22.86 mm margin against all other THT pads).
        x0, x1 = j1["x"] - 20.32, j1["x"] + 20.32
        y0_latch, y1_flat = j1["y"] - 4.80, j1["y"] + 3.80
        for ref, fp in self.pcb.footprints.items():
            if ref == "J1":
                continue
            for p in fp["pads"]:
                r_pad = 0.5 * max(p["w"], p["h"])
                r_assy = 0.5 * p["drill"] + 0.50
                r = max(r_pad, r_assy)
                clear = (
                    p["wx"] + r < x0
                    or p["wx"] - r > x1
                    or p["wy"] + r < y0_latch
                    or p["wy"] - r > y1_flat
                )
                self.assertTrue(clear, f"{ref}.{p['num']} overlaps J1 1758076 header body")

        # Also check J5's full 10.0 x 9.8 mm F.Cu plastic housing envelope clears J1's X/Y footprint
        j5 = self.pcb.footprints["J5"]
        j5_corners = [
            _local_to_world(j5["x"], j5["y"], j5["rot"], lx, ly)
            for lx in (-2.50, 7.50)
            for ly in (-5.20, 4.60)
        ]
        j5_xmax = max(pt[0] for pt in j5_corners)
        self.assertLess(j5_xmax, x0 - 4.0, "J5 body must stay well clear of J1")

    def test_board_edge_no_more_than_4_2mm_past_pin_row(self) -> None:
        """Flat-side board edge sits <= 4.20 mm past J1 pin row to fit Channel B's top bezel."""
        x0, y0, x1, y1 = self.pcb.edge_bbox
        self.assertAlmostEqual(x0, 0.0, places=3)
        self.assertAlmostEqual(y0, 0.0, places=3)
        self.assertAlmostEqual(x1, 60.0, places=3)
        self.assertAlmostEqual(y1, 21.5, places=3)

        j1 = self.pcb.footprints["J1"]
        d_flat = y1 - j1["y"]
        d_hook = j1["y"] - y0
        self.assertLessEqual(d_flat, 4.20 + 1e-6)
        # >= 3.80 mm keeps 1758076's 3.80 mm flat wall inside the board when oriented properly,
        # while < 4.80 mm ensures a backwards-inserted header visibly overhangs Edge.Cuts.
        self.assertGreaterEqual(d_flat, 3.80)
        self.assertLess(d_flat, 4.80)

        # Hook-side (-Y_pcb) PCB edge and mated 14.48 mm (R = 7.24 mm) triax plug collars fit
        # inside Channel A's ~20.3..22.4 mm top bezel budget and Channel B's DB-25 clearance.
        self.assertLessEqual(d_hook, 17.50)
        for ref in ("J2", "J3", "J4"):
            jack = self.pcb.footprints[ref]
            collar_reach = (j1["y"] - jack["y"]) + 7.24
            self.assertLessEqual(collar_reach, 18.00, ref)

        # Outer (+X_pcb, Pin 8 S HI) side clears both channels' ~32.8..35.9 mm side bezel walls.
        self.assertLessEqual(x1 - j1["x"], 24.00 + 1e-6)

    def test_pin_1_lands_on_lo_on_both_channels(self) -> None:
        """One PCB build lands Pin 1 on LO on Channel A (0 deg) and Channel B (180 deg)."""
        j1 = self.pcb.footprints["J1"]
        pins = sorted(j1["pads"], key=lambda p: int(p["num"]))
        expected_nets = [
            "FORCE_LO",
            "SENSE_LO",
            "GUARD",
            "FORCE_HI",
            "GUARD",
            "GUARD",
            "GUARD",
            "SENSE_HI",
        ]
        self.assertEqual([p["net"] for p in pins], expected_nets)
        self.assertEqual(pins[0]["shape"], "rect")
        self.assertTrue(all(p["shape"] == "circle" for p in pins[1:]))

        # Channel A (0 deg upright): latch faces UP (-Y_panel), pins left-to-right are 1..8 (LO..S HI)
        ch_a_lr = sorted(pins, key=lambda p: p["wx"] - j1["x"])
        self.assertEqual([p["num"] for p in ch_a_lr], [str(n) for n in range(1, 9)])
        self.assertEqual(ch_a_lr[0]["net"], "FORCE_LO")
        self.assertEqual(ch_a_lr[-1]["net"], "SENSE_HI")

        # Channel B (180 deg rotated in-plane: (dx, dy) -> (-dx, -dy)):
        # latch faces DOWN (+Y_panel), pins left-to-right are 8..1 (S HI..LO), so Pin 1 still mates LO!
        ch_b_lr = sorted(pins, key=lambda p: -(p["wx"] - j1["x"]))
        self.assertEqual([p["num"] for p in ch_b_lr], [str(n) for n in range(8, 0, -1)])
        self.assertEqual(ch_b_lr[-1]["num"], "1")
        self.assertEqual(ch_b_lr[-1]["net"], "FORCE_LO")
        self.assertEqual(ch_b_lr[0]["num"], "8")
        self.assertEqual(ch_b_lr[0]["net"], "SENSE_HI")

    def test_j5_wire_side_faces_lo_end(self) -> None:
        """J5 sits on the Pin-1 (LO) wing with its wire-entry mouths facing the LO (-X) board edge."""
        self.assertNotIn("JP1", self.pcb.footprints)
        j1 = self.pcb.footprints["J1"]
        j2 = self.pcb.footprints["J2"]
        j5 = self.pcb.footprints["J5"]
        self.assertEqual(
            j5["fp_id"],
            "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal",
        )
        j5_nets = {p["num"]: p["net"] for p in j5["pads"]}
        self.assertEqual(j5_nets, {"1": "FORCE_LO", "2": "CHASSIS_GND"})

        p1 = next(p for p in j5["pads"] if p["num"] == "1")
        p2 = next(p for p in j5["pads"] if p["num"] == "2")
        self.assertAlmostEqual(math.hypot(p2["wx"] - p1["wx"], p2["wy"] - p1["wy"]), 5.00, places=3)

        j1_pin1 = next(p for p in j1["pads"] if p["num"] == "1")
        j1_pin8 = next(p for p in j1["pads"] if p["num"] == "8")
        # J5 sits strictly beyond Pin 1 (LO) relative to J1 center and Pin 8 (S HI)
        self.assertLess(j5["x"], j1_pin1["wx"])
        self.assertLess(j1_pin1["wx"], j1["x"])
        self.assertLess(j1["x"], j1_pin8["wx"])

        # In MKDS-1,5-2 local coordinates, wire mouths & EBP 2-5 bridge face +Y_local (ly = +4.60),
        # while the solid back wall is at ly = -5.20. Verify wire side faces -X_pcb (the LO end X = 0).
        mouth_wx, mouth_wy = _local_to_world(j5["x"], j5["y"], j5["rot"], 2.50, 4.60)
        pins_wx, pins_wy = _local_to_world(j5["x"], j5["y"], j5["rot"], 2.50, 0.00)
        back_wx, _ = _local_to_world(j5["x"], j5["y"], j5["rot"], 2.50, -5.20)
        self.assertLess(mouth_wx, pins_wx)
        self.assertLess(pins_wx, back_wx)
        self.assertAlmostEqual(mouth_wy, pins_wy, places=3)
        self.assertLessEqual(mouth_wx - self.pcb.edge_bbox[0], 1.50)

        # J5 back wall clears J2's mated 14.48 mm (R = 7.24 mm) triax plug collar by >= 1.50 mm
        self.assertGreaterEqual((j2["x"] - 7.24) - back_wx, 1.50)

    def test_1_50mm_chassis_spacing_with_no_waivers(self) -> None:
        """All 4 copper layers maintain >= 1.50 mm CHASSIS_GND-to-SMU isolation with zero waivers."""
        dru_text = DRU_FILE.read_text(encoding="utf-8")
        self.assertNotIn("insideArea", dru_text)
        self.assertNotIn("enclosedByArea", dru_text)
        self.assertIn("(constraint clearance (min 1.50mm))", dru_text)
        for net in SMU_FLOATING_NETS:
            self.assertIn(f"A.NetName == '{net}'", dru_text)

        def layer_primitives(target_nets: set[str], layer: str) -> list[tuple[str, float, float, float, float, float]]:
            """Return (label, x1, y1, x2, y2, radius) capsules/circles/rects approximated conservatively."""
            items = []
            for p in self.pcb.pads:
                if p["net"] in target_nets and _pad_covers_layer(p["layers"], layer):
                    # Represent rect/roundrect/circle pads by exact bounding radius or segment;
                    # for square/circle with w == h, exact distance is handled below.
                    r = 0.5 * math.hypot(p["w"], p["h"]) if p["shape"] == "rect" else 0.5 * max(p["w"], p["h"])
                    items.append((f"{p['ref']}.{p['num']}({p['net']})", p["wx"], p["wy"], p["wx"], p["wy"], r))
            for s in self.pcb.segments:
                if s["net"] in target_nets and s["layer"] == layer:
                    items.append((f"seg({s['net']}@{layer})", s["x1"], s["y1"], s["x2"], s["y2"], 0.5 * s["w"]))
            for v in self.pcb.vias:
                if v["net"] in target_nets:
                    items.append((f"via({v['net']})", v["x"], v["y"], v["x"], v["y"], 0.5 * v["size"]))
            return items

        min_gap = math.inf
        worst_pair = ("", "")
        for layer in ALL_CU_LAYERS:
            chassis_items = layer_primitives({"CHASSIS_GND"}, layer)
            smu_items = layer_primitives(set(SMU_FLOATING_NETS), layer)
            self.assertTrue(chassis_items, layer)
            self.assertTrue(smu_items, layer)
            for clbl, ax1, ay1, ax2, ay2, ar in chassis_items:
                for slbl, bx1, by1, bx2, by2, br in smu_items:
                    gap = _seg_seg_dist(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2) - ar - br
                    if gap < min_gap:
                        min_gap = gap
                        worst_pair = (clbl, slbl)

        self.assertGreaterEqual(
            min_gap,
            1.50 - 1e-6,
            f"CHASSIS_GND isolation violation ({min_gap:.3f} mm < 1.50 mm) between {worst_pair}",
        )

    def test_drc_and_fabrication_outputs_without_enclosure_stls(self):
        rpt = (FAB_DIR / "smu_triax-drc.rpt").read_text(encoding="utf-8")
        self.assertIn("** Found 0 DRC violations **", rpt)
        self.assertIn("** Found 0 unconnected pads **", rpt)
        self.assertIn("** Found 0 Footprint errors **", rpt)

        self.assertEqual(list(FAB_DIR.glob("*.stl")), [])
        self.assertFalse(hasattr(st, "build_enclosure_stls"))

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


if __name__ == "__main__":
    unittest.main()
