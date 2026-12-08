# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/cal_cob_pcb.py, board/cal_cob.kicad_pcb, and board/fab/cal_cob/*.

Verifies the 14.0 x 16.0 mm Surrogate Calibration COB ("Golden Qualification
Coupon") and mathematically proves 3D mated (x, y) pad alignment and 1-to-1
pin-71-minus-n electrical net parity against motherboard J1 on
board/board.kicad_pcb using the Python standard library only.
"""

from __future__ import annotations

import csv
import importlib.util
import math
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from kicad_sexp import find_all, parse_sexp, value  # noqa: E402
import board_netlist_check as bnc  # noqa: E402

_cc_spec = importlib.util.spec_from_file_location(
    "cal_cob_pcb", SCRIPTS_DIR / "cal_cob_pcb.py"
)
cc = importlib.util.module_from_spec(_cc_spec)
sys.modules["cal_cob_pcb"] = cc
_cc_spec.loader.exec_module(cc)

BOARD_DIR = REPO_ROOT / "board"
CAL_PCB_FILE = BOARD_DIR / "cal_cob.kicad_pcb"
CAL_DRU_FILE = BOARD_DIR / "cal_cob.kicad_dru"
CAL_PRO_FILE = BOARD_DIR / "cal_cob.kicad_pro"
CAL_FAB_DIR = BOARD_DIR / "fab" / "cal_cob"
MB_PCB_FILE = BOARD_DIR / "board.kicad_pcb"
MB_D356_FILE = BOARD_DIR / "fab" / "board.d356"
SCRIPT_FILE = SCRIPTS_DIR / "cal_cob_pcb.py"


def _child(node: list, tag: str) -> list | None:
    for item in node[1:]:
        if isinstance(item, list) and item and item[0] == tag:
            return item
    return None


def _xy(node: list, tag: str) -> tuple[float, float]:
    sub = _child(node, tag)
    assert sub is not None
    return float(sub[1]), float(sub[2])


def _pad_world(fx: float, fy: float, frot_deg: float, lx: float, ly: float) -> tuple[float, float]:
    """KiCad 10 world pad coordinate transform for a footprint at (fx, fy, frot_deg)."""
    th = math.radians(frot_deg)
    c, s = math.cos(th), math.sin(th)
    return (round(fx + lx * c + ly * s, 4), round(fy - lx * s + ly * c, 4))


class ParsedCouponPcb:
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
                wx, wy = _pad_world(fx, fy, frot, lx, ly)
                psz = _child(pad, "size")
                sx, sy = float(psz[1]), float(psz[2])
                layers_blk = _child(pad, "layers")
                layers = tuple(layers_blk[1:]) if layers_blk else ()
                net_blk = _child(pad, "net")
                pnet = net_blk[2] if (net_blk and len(net_blk) >= 3) else ""
                pinfo = {
                    "ref": ref,
                    "num": pnum,
                    "ptype": ptype,
                    "wx": wx,
                    "wy": wy,
                    "w": sx,
                    "h": sy,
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
        self.zones = find_all(self.tree, "zone")


def _parse_d356_j1_pads(d356_path: Path) -> dict[int, tuple[float, float, str]]:
    """Extract J1 pin -> (x_mm, y_mm, net) from an IPC-D-356A file (UNITS CUST 0 = 0.1 mil)."""
    pat = re.compile(
        r"^327(.{16})\s+J1\s+-(\d+)\s+.*X([+-]\d{6})Y([+-]\d{6})"
    )
    out: dict[int, tuple[float, float, str]] = {}
    for line in d356_path.read_text(encoding="utf-8").splitlines():
        m = pat.match(line)
        if m:
            net_raw = m.group(1).strip()
            pin = int(m.group(2))
            x_mm = int(m.group(3)) * 0.00254
            # KiCad IPC-D-356 negates Y in bottom-left origin convention (Y_kicad = -Y_d356)
            y_mm = -int(m.group(4)) * 0.00254
            out[pin] = (x_mm, y_mm, net_raw)
    return out


_CAL_PCB: ParsedCouponPcb | None = None
_MB_J1: dict | None = None


def get_cal_pcb() -> ParsedCouponPcb:
    global _CAL_PCB
    if _CAL_PCB is None:
        _CAL_PCB = ParsedCouponPcb(CAL_PCB_FILE)
    return _CAL_PCB


def get_motherboard_j1() -> dict:
    """Parse only J1 from board/board.kicad_pcb for fast 3D mating verification."""
    global _MB_J1
    if _MB_J1 is None:
        text = MB_PCB_FILE.read_text(encoding="utf-8")
        idx = text.index('(footprint "Connector_Mezzanine:CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-3.0-02"')
        from kicad_sexp import block

        j1_sexp = parse_sexp(block(text, idx), str(MB_PCB_FILE))[0]
        at = _child(j1_sexp, "at")
        fx, fy = float(at[1]), float(at[2])
        frot = float(at[3]) if len(at) > 3 else 0.0
        side = value(j1_sexp, "layer")
        pads: dict[int, dict] = {}
        for pad in find_all(j1_sexp, "pad"):
            pnum = int(pad[1])
            pat = _child(pad, "at")
            wx, wy = _pad_world(fx, fy, frot, float(pat[1]), float(pat[2]))
            net_blk = _child(pad, "net")
            pnet = net_blk[2] if (net_blk and len(net_blk) >= 3) else ""
            pads[pnum] = {"wx": wx, "wy": wy, "net": pnet}
        _MB_J1 = {"x": fx, "y": fy, "rot": frot, "side": side, "pads": pads}
    return _MB_J1


class CalCobPcbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcb = get_cal_pcb()
        cls.mb_j1 = get_motherboard_j1()

    def test_check_mode_and_byte_for_byte_reproducibility(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_FILE), "--check"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("3 calibration COB files are current", proc.stdout)

        gen = cc.generate()
        self.assertEqual(gen["cal_cob.kicad_pcb"], CAL_PCB_FILE.read_text(encoding="utf-8"))
        self.assertEqual(gen["cal_cob.kicad_dru"], CAL_DRU_FILE.read_text(encoding="utf-8"))
        self.assertEqual(gen["cal_cob.kicad_pro"], CAL_PRO_FILE.read_text(encoding="utf-8"))

    def test_coupon_dimensions_four_layer_enig_stackup_and_asymmetric_fiducials(self):
        edge_rects = [
            r
            for r in find_all(self.pcb.tree, "gr_rect")
            if value(r, "layer") == "Edge.Cuts"
        ]
        self.assertEqual(len(edge_rects), 1)
        self.assertEqual(_xy(edge_rects[0], "start"), (0.0, 0.0))
        self.assertEqual(_xy(edge_rects[0], "end"), (14.0, 16.0))

        general = _child(self.pcb.tree, "general")
        self.assertAlmostEqual(float(value(general, "thickness")), 1.6)
        setup_blk = _child(self.pcb.tree, "setup")
        stackup = _child(setup_blk, "stackup")
        self.assertEqual(value(stackup, "copper_finish"), "ENIG")

        layers_blk = _child(self.pcb.tree, "layers")
        cu_layers = [
            item[1]
            for item in layers_blk[1:]
            if isinstance(item, list) and len(item) >= 3 and item[1].endswith(".Cu")
        ]
        self.assertEqual(cu_layers, ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"])

        # J1 plug on B.Cu; all 14 passives + 2 asymmetric fiducials on F.Cu
        j1 = self.pcb.footprints["J1"]
        self.assertEqual(
            j1["fp_id"],
            "Connector_Mezzanine:CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02",
        )
        self.assertEqual(j1["side"], "B.Cu")
        self.assertEqual(len(j1["pads"]), 70)

        for ref, fp in self.pcb.footprints.items():
            if ref != "J1":
                self.assertEqual(fp["side"], "F.Cu", ref)

        fids = {
            ref: (fp["x"], fp["y"])
            for ref, fp in self.pcb.footprints.items()
            if fp["fp_id"] == "Fiducial:Fiducial_1mm_Mask2mm"
        }
        self.assertEqual(set(fids), {"FID1", "FID2"})
        rot180 = {(round(14.0 - x, 2), round(16.0 - y, 2)) for x, y in fids.values()}
        self.assertNotEqual({(round(x, 2), round(y, 2)) for x, y in fids.values()}, rot180)

    def test_3d_mated_pad_alignment_and_71_minus_n_pin_parity_against_motherboard_j1(self):
        """Mathematically prove 3D SO(3) mating alignment of all 70 pins with zero mirror error."""
        j1_cob = self.pcb.footprints["J1"]
        j1_mb = self.mb_j1
        self.assertEqual(j1_cob["side"], "B.Cu")  # faces -Z downward when coupon F.Cu faces +Z
        self.assertEqual(j1_mb["side"], "F.Cu")   # faces +Z upward on motherboard

        # Pure 3D rigid horizontal rotation by -90 deg (det == +1, no mirror reflection!)
        # mapping coupon center (7.0, 8.0) onto motherboard J1 center (116.0, 74.0):
        r00, r01 = 0.0, -1.0
        r10, r11 = 1.0, 0.0
        det = r00 * r11 - r01 * r10
        self.assertAlmostEqual(det, 1.0, places=9)

        cob_pads = {int(p["num"]): p for p in j1_cob["pads"]}
        mb_pads = j1_mb["pads"]
        self.assertEqual(set(cob_pads), set(range(1, 71)))
        self.assertEqual(set(mb_pads), set(range(1, 71)))

        # Also cross-check against KiCad's independent IPC-D-356A exports for both boards!
        cob_d356 = _parse_d356_j1_pads(CAL_FAB_DIR / "cal_cob.d356")
        mb_d356 = _parse_d356_j1_pads(MB_D356_FILE)
        self.assertEqual(len(cob_d356), 70)
        self.assertEqual(len(mb_d356), 70)

        for mb_pin in range(1, 71):
            cob_pin = 71 - mb_pin
            cp = cob_pads[cob_pin]
            mp = mb_pads[mb_pin]

            dx = cp["wx"] - j1_cob["x"]
            dy = cp["wy"] - j1_cob["y"]
            x_mated = j1_mb["x"] + r00 * dx + r01 * dy
            y_mated = j1_mb["y"] + r10 * dx + r11 * dy

            err_mm = math.hypot(x_mated - mp["wx"], y_mated - mp["wy"])
            self.assertLess(
                err_mm,
                1e-6,
                f"3D mating pad alignment error at MB pin {mb_pin} <-> COB pin {cob_pin}: {err_mm} mm",
            )

            # Verify independent KiCad IPC-D-356 pad coordinates match under the identical SO(3) transform
            cx_d, cy_d, _ = cob_d356[cob_pin]
            mx_d, my_d, _ = mb_d356[mb_pin]
            xm_d = j1_mb["x"] - (cy_d - j1_cob["y"])
            ym_d = j1_mb["y"] + (cx_d - j1_cob["x"])
            self.assertLess(
                math.hypot(xm_d - mx_d, ym_d - my_d),
                0.005,
                f"IPC-D-356 mating mismatch at MB pin {mb_pin} <-> COB pin {cob_pin}",
            )

            # Verify 1-to-1 electrical net agreement across every power, HV, guarded, and digital pin!
            mb_net = mp["net"]
            cob_net = cp["net"]
            if mb_net in ("F1", "S1"):
                self.assertEqual(cob_net, "F1_S1", f"MB pin {mb_pin} ({mb_net})")
            elif mb_net.startswith(bnc.SPARE_PREFIX):
                self.assertEqual(cob_net, "", f"spare MB pin {mb_pin} ({mb_net})")
            else:
                self.assertEqual(
                    cob_net,
                    mb_net,
                    f"net mirror mismatch at MB pin {mb_pin} ({mb_net}) <-> COB pin {cob_pin} ({cob_net})",
                )

    def test_passive_precision_qualification_networks_and_guarded_physics(self):
        def part_info(ref: str) -> tuple[str, str, dict[str, str]]:
            fp = self.pcb.footprints[ref]
            val = fp["props"]["Value"]
            pnets = {p["num"]: p["net"] for p in fp["pads"]}
            return fp["fp_id"], val, pnets

        # 1. Guarded fA / pA / 4-Wire Kelvin networks
        self.assertEqual(
            part_info("R1"),
            ("Resistor_SMD:R_1206_3216Metric", "100G", {"1": "GND", "2": "F1_S1"}),
        )
        self.assertEqual(
            part_info("R2"),
            ("Resistor_SMD:R_0603_1608Metric", "22R", {"1": "F2", "2": "S2"}),
        )
        self.assertEqual(
            part_info("R3"),
            ("Resistor_SMD:R_0603_1608Metric", "1.000k_0.1%", {"1": "S3", "2": "S2"}),
        )
        self.assertEqual(
            part_info("R4"),
            ("Resistor_SMD:R_0603_1608Metric", "22R", {"1": "S3", "2": "F3"}),
        )
        self.assertEqual(
            part_info("R5"),
            ("Resistor_SMD:R_0805_2012Metric", "1G", {"1": "GND", "2": "F4"}),
        )

        # S4 intentionally OPEN-CIRCUIT inside driven GUARD ring (< 20 fA leakage floor check)
        s4_pads = [p for p in self.pcb.pads if p["net"] == "S4"]
        self.assertEqual(len(s4_pads), 1)
        self.assertEqual((s4_pads[0]["ref"], s4_pads[0]["num"]), ("J1", "35"))
        self.assertEqual([s for s in self.pcb.segments if s["net"] == "S4"], [])
        self.assertEqual([v for v in self.pcb.vias if v["net"] == "S4"], [])
        self.assertTrue(
            cc.point_in_poly(s4_pads[0]["wx"], s4_pads[0]["wy"], cc.GUARD_KEEPOUT_POLY)
        )

        # 4-layer stitched GUARD ring with bare-ENIG F.Mask & B.Mask openings and zero In1.Cu GND underneath
        g_segs = [s for s in self.pcb.segments if s["net"] == "GUARD"]
        self.assertEqual(
            {s["layer"] for s in g_segs}, {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"}
        )
        self.assertGreaterEqual(len([v for v in self.pcb.vias if v["net"] == "GUARD"]), 8)
        for mlyr in ("F.Mask", "B.Mask"):
            mask_lines = [
                ln
                for ln in find_all(self.pcb.tree, "gr_line")
                if value(ln, "layer") == mlyr
            ]
            self.assertGreaterEqual(len(mask_lines), 4, mlyr)

        gnd_zones = [z for z in self.pcb.zones if value(z, "net_name") == "GND"]
        self.assertEqual(len(gnd_zones), 1)
        filled = find_all(gnd_zones[0], "filled_polygon")
        self.assertEqual(len(filled), 1)
        for xy in find_all(filled[0], "pts")[0][1:]:
            zx, zy = float(xy[1]), float(xy[2])
            self.assertFalse(
                cc.point_in_poly(zx, zy, cc.GUARD_KEEPOUT_POLY),
                f"In1.Cu GND vertex ({zx}, {zy}) encroached into GUARD_KEEPOUT_POLY",
            )

        # 2. HV & Supply Qualification Loads
        self.assertEqual(
            part_info("R6"),
            ("Resistor_SMD:R_0805_2012Metric", "100k", {"1": "VPP", "2": "GND"}),
        )
        self.assertEqual(
            part_info("R7"),
            ("Resistor_SMD:R_1206_3216Metric", "220R", {"1": "VPROG", "2": "GND"}),
        )
        self.assertEqual(
            part_info("R8"),
            ("Resistor_SMD:R_0603_1608Metric", "100k", {"1": "PUMP_OUT", "2": "DVDD"}),
        )
        self.assertEqual(
            part_info("R9"),
            ("Resistor_SMD:R_0603_1608Metric", "3.3k", {"1": "DVDD", "2": "GND"}),
        )
        self.assertEqual(
            part_info("C1"),
            ("Capacitor_SMD:C_0603_1608Metric", "1u", {"1": "DVDD", "2": "GND"}),
        )
        self.assertEqual(
            part_info("C2"),
            ("Capacitor_SMD:C_0603_1608Metric", "1u", {"1": "VDD", "2": "GND"}),
        )

        # 3. Digital Spine Self-Test Loopbacks
        self.assertEqual(
            part_info("R10"),
            ("Resistor_SMD:R_0603_1608Metric", "100R", {"1": "RO_OUT", "2": "CLK"}),
        )
        self.assertEqual(
            part_info("R11"),
            ("Resistor_SMD:R_0603_1608Metric", "100R", {"1": "SPI_MISO", "2": "SPI_MOSI"}),
        )
        self.assertEqual(
            part_info("R12"),
            ("Resistor_SMD:R_0603_1608Metric", "1k", {"1": "CS_N_AF", "2": "READY"}),
        )

    def test_3d_copper_continuity_across_all_active_coupon_nets(self):
        """Verify every multi-pad net on cal_cob is 100% connected via tracks, vias, and In1.Cu GND."""
        pads_by_net: dict[str, list[dict]] = {}
        for p in self.pcb.pads:
            if p["net"]:
                pads_by_net.setdefault(p["net"], []).append(p)

        for net, net_pads in sorted(pads_by_net.items()):
            if len(net_pads) < 2:
                continue
            nsegs = [s for s in self.pcb.segments if s["net"] == net]
            nvias = [v for v in self.pcb.vias if v["net"] == net]

            # Build union-find over pads (0..P-1), segments (P..P+S-1), vias (P+S..P+S+V-1),
            # plus an In1.Cu GND plane node when net == "GND".
            p_cnt, s_cnt, v_cnt = len(net_pads), len(nsegs), len(nvias)
            total = p_cnt + s_cnt + v_cnt + (1 if net == "GND" else 0)
            parent = list(range(total))

            def find(a: int) -> int:
                while parent[a] != a:
                    parent[a] = parent[parent[a]]
                    a = parent[a]
                return a

            def union(a: int, b: int) -> None:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[ra] = rb

            # Pad <-> Segment on matching layer
            for pi, p in enumerate(net_pads):
                px, py = p["wx"], p["wy"]
                pr = max(p["w"], p["h"]) / 2 + 0.05
                for si, s in enumerate(nsegs):
                    if s["layer"] in p["layers"]:
                        if cc.seg_dist_sq(s["x1"], s["y1"], s["x2"], s["y2"], px, py) <= pr * pr:
                            union(pi, p_cnt + si)

            # Segment <-> Segment on same layer
            for i in range(s_cnt):
                a = nsegs[i]
                for j in range(i + 1, s_cnt):
                    b = nsegs[j]
                    if a["layer"] != b["layer"]:
                        continue
                    tol2 = ((a["w"] + b["w"]) / 2 + 0.02) ** 2
                    if (
                        cc.seg_dist_sq(a["x1"], a["y1"], a["x2"], a["y2"], b["x1"], b["y1"]) <= tol2
                        or cc.seg_dist_sq(a["x1"], a["y1"], a["x2"], a["y2"], b["x2"], b["y2"]) <= tol2
                        or cc.seg_dist_sq(b["x1"], b["y1"], b["x2"], b["y2"], a["x1"], a["y1"]) <= tol2
                        or cc.seg_dist_sq(b["x1"], b["y1"], b["x2"], b["y2"], a["x2"], a["y2"]) <= tol2
                    ):
                        union(p_cnt + i, p_cnt + j)

            # Via <-> Segment (any Cu layer) and Via <-> In1.Cu GND plane
            for vi, v in enumerate(nvias):
                v_node = p_cnt + s_cnt + vi
                vr2 = (v["size"] / 2 + 0.05) ** 2
                for si, s in enumerate(nsegs):
                    if cc.seg_dist_sq(s["x1"], s["y1"], s["x2"], s["y2"], v["x"], v["y"]) <= vr2:
                        union(v_node, p_cnt + si)
                if net == "GND":
                    union(v_node, total - 1)

            roots = {find(pi) for pi in range(p_cnt)}
            self.assertEqual(
                len(roots),
                1,
                f"unrouted islands on cal_cob net {net}: {len(roots)} components across {p_cnt} pads",
            )

    def test_drc_report_and_full_jlcpcb_fabrication_outputs(self):
        rpt = (CAL_FAB_DIR / "cal_cob-drc.rpt").read_text(encoding="utf-8")
        self.assertIn("** Found 0 DRC violations **", rpt)
        self.assertIn("** Found 0 unconnected pads **", rpt)
        self.assertIn("** Found 0 Footprint errors **", rpt)

        gerber_dir = CAL_FAB_DIR / "gerbers"
        expected_gerbers = (
            "cal_cob-F_Cu.gtl",
            "cal_cob-In1_Cu.g1",
            "cal_cob-In2_Cu.g2",
            "cal_cob-B_Cu.gbl",
            "cal_cob-F_Paste.gtp",
            "cal_cob-B_Paste.gbp",
            "cal_cob-F_Silkscreen.gto",
            "cal_cob-B_Silkscreen.gbo",
            "cal_cob-F_Mask.gts",
            "cal_cob-B_Mask.gbs",
            "cal_cob-Edge_Cuts.gm1",
            "cal_cob-job.gbrjob",
        )
        for gname in expected_gerbers:
            gpath = gerber_dir / gname
            self.assertTrue(gpath.is_file(), f"missing Gerber {gpath}")
            self.assertGreater(gpath.stat().st_size, 100)

        for fname in (
            "cal_cob-PTH.drl",
            "cal_cob-NPTH.drl",
            "cal_cob-PTH-drl_map.pdf",
            "cal_cob-NPTH-drl_map.pdf",
            "cal_cob-bom.csv",
            "cal_cob-pos.csv",
            "cal_cob-pcb.pdf",
            "cal_cob.d356",
        ):
            fpath = CAL_FAB_DIR / fname
            self.assertTrue(fpath.is_file(), f"missing fab file {fpath}")
            self.assertGreater(fpath.stat().st_size, 50)

        with (CAL_FAB_DIR / "cal_cob-bom.csv").open(encoding="utf-8", newline="") as f:
            bom_rows = list(csv.DictReader(f))
        self.assertEqual(len(bom_rows), 12)
        self.assertEqual(sum(int(r["Qty"]) for r in bom_rows), 15)  # J1 + 12 R + 2 C

        with (CAL_FAB_DIR / "cal_cob-pos.csv").open(encoding="utf-8", newline="") as f:
            pos_rows = list(csv.DictReader(f))
        sides = {r["Ref"]: r["Side"] for r in pos_rows}
        self.assertEqual(sides["J1"], "bottom")
        for ref in (
            "R1",
            "R2",
            "R3",
            "R4",
            "R5",
            "R6",
            "R7",
            "R8",
            "R9",
            "R10",
            "R11",
            "R12",
            "C1",
            "C2",
        ):
            self.assertEqual(sides[ref], "top", ref)


if __name__ == "__main__":
    unittest.main()
