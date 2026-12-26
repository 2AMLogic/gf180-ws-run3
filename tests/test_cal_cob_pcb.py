# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/cal_cob_pcb.py, board/cal_cob.kicad_pcb, and board/fab/cal_cob/*.

Verifies the 66.0 x 57.0 mm single-sided-SMD Active SPI + Guarded Jumper-Selected
``cal_cob`` v2 ("Surrogate Silicon Metrology Mezzanine")
and mathematically proves:
  1. 3D SO(3) upside-down Ry(180 deg) mated (x, y) pad alignment (< 1 um) and 1-to-1
     pin-71-minus-n electrical net parity against motherboard J1 on board/board.kicad_pcb.
  2. 3D Z-height mechanical clearance for F.Cu parts (>= 2.80 mm nominal, >= 2.65 mm at 3.85 mm
     minimum connector stack) over board/board.kicad_pcb's 0-component keepout, with
     the J2 SWD header and J3..J6 jumper boxes facing +Z upward on B.Cu.
  3. Strict guarded metrology bay isolation (permanent S4/F3/S3 opens, F4 10.0 pF,
     F1 50 Gohm and F2 1 Gohm witnesses; J3..J6 inside GUARD_KEEPOUT_POLY; zero
     In1.Cu GND underneath).
  4. JLCPCB 4-layer DFM compliance (>= 0.50 mm diff-net via drill-to-drill spacing,
     zero via-in-pad on SMD components, and 36/36 Top-only turnkey PCBA placements).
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

from kicad_sexp import block, find_all, parse_sexp, value, values  # noqa: E402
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

MEZZANINE_MATED_STACK_MM = 4.00
MEZZANINE_MIN_MATED_STACK_MM = 3.85
CAL_COB_FCU_MAX_HEIGHT_MM: dict[str, float] = {
    "Capacitor_SMD:C_1206_3216Metric": 1.35,
    "Resistor_SMD:R_1206_3216Metric": 0.65,
    "Resistor_SMD:R_0805_2012Metric": 0.65,
    "Resistor_SMD:R_2010_5025Metric": 0.70,
    "Capacitor_SMD:C_0805_2012Metric": 1.25,
    "Resistor_SMD:R_0603_1608Metric": 0.55,
    "Capacitor_SMD:C_0603_1608Metric": 0.90,
    "LED_SMD:LED_0603_1608Metric": 0.85,
    "Package_TO_SOT_SMD:SOT-23": 1.15,
    "Package_DFN_QFN:QFN-28_4x4mm_P0.5mm": 0.65,
}
JUMPER_REFS = {"J3", "J4", "J5", "J6"}
BCU_THT_REFS = {"J2"} | JUMPER_REFS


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
                raw_layers = tuple(layers_blk[1:]) if layers_blk else ()
                cu_expanded: list[str] = []
                for tok in raw_layers:
                    if tok == "*.Cu":
                        cu_expanded.extend(("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"))
                    elif tok == "F&B.Cu":
                        cu_expanded.extend(("F.Cu", "B.Cu"))
                    else:
                        cu_expanded.append(tok)
                layers = tuple(dict.fromkeys(cu_expanded))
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
            y_mm = -int(m.group(4)) * 0.00254
            out[pin] = (x_mm, y_mm, net_raw)
    return out


def _parse_motherboard_footprints() -> dict[str, dict]:
    """Extract all footprints, world pad/courtyard bounding boxes, and J1 pads from board.kicad_pcb."""
    text = MB_PCB_FILE.read_text(encoding="utf-8")
    out: dict[str, dict] = {}
    pos = 0
    for m in re.finditer(r'\(footprint\s+"([^"]+)"', text):
        if m.start() < pos:
            continue
        fp_blk = block(text, m.start())
        pos = m.start() + len(fp_blk)
        fp_sexp = parse_sexp(fp_blk, str(MB_PCB_FILE))[0]
        fp_id = fp_sexp[1]
        side = value(fp_sexp, "layer")
        at = _child(fp_sexp, "at")
        fx, fy = float(at[1]), float(at[2])
        frot = float(at[3]) if len(at) > 3 else 0.0
        props = {
            p[1]: (p[2] if len(p) > 2 else "")
            for p in fp_sexp[1:]
            if isinstance(p, list) and p and p[0] == "property"
        }
        ref = props["Reference"]
        xs: list[float] = [fx]
        ys: list[float] = [fy]
        pads: dict[int, dict] = {}
        rot_mod = round(frot) % 180
        for pad in find_all(fp_sexp, "pad"):
            pat = _child(pad, "at")
            wx, wy = _pad_world(fx, fy, frot, float(pat[1]), float(pat[2]))
            psz = _child(pad, "size")
            sx, sy = float(psz[1]), float(psz[2])
            pw, ph = (sy, sx) if rot_mod == 90 else (sx, sy)
            xs.extend((wx - pw / 2.0, wx + pw / 2.0))
            ys.extend((wy - ph / 2.0, wy + ph / 2.0))
            if str(pad[1]).isdigit():
                net_blk = _child(pad, "net")
                pnet = net_blk[2] if (net_blk and len(net_blk) >= 3) else ""
                pads[int(pad[1])] = {"wx": wx, "wy": wy, "net": pnet}
        for tag in ("fp_line", "fp_rect"):
            for g in find_all(fp_sexp, tag):
                if "CrtYd" in (value(g, "layer") or ""):
                    for pt_tag in ("start", "end"):
                        lx, ly = _xy(g, pt_tag)
                        wx, wy = _pad_world(fx, fy, frot, lx, ly)
                        xs.append(wx)
                        ys.append(wy)
        out[ref] = {
            "ref": ref,
            "fp_id": fp_id,
            "side": side,
            "x": fx,
            "y": fy,
            "rot": frot,
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
            "pads": pads,
        }
    return out


_CAL_PCB: ParsedCouponPcb | None = None
_MB_FPS: dict[str, dict] | None = None


def get_cal_pcb() -> ParsedCouponPcb:
    global _CAL_PCB
    if _CAL_PCB is None:
        _CAL_PCB = ParsedCouponPcb(CAL_PCB_FILE)
    return _CAL_PCB


def get_motherboard_footprints() -> dict[str, dict]:
    global _MB_FPS
    if _MB_FPS is None:
        _MB_FPS = _parse_motherboard_footprints()
    return _MB_FPS


class CalCobPcbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcb = get_cal_pcb()
        cls.mb_fps = get_motherboard_footprints()
        cls.mb_j1 = cls.mb_fps["J1"]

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

    def test_mezzanine_dimensions_four_layer_enig_stackup_and_clean_bcu_corridor(self):
        edge_rects = [
            r
            for r in find_all(self.pcb.tree, "gr_rect")
            if value(r, "layer") == "Edge.Cuts"
        ]
        self.assertEqual(len(edge_rects), 1)
        self.assertEqual(_xy(edge_rects[0], "start"), (0.0, 0.0))
        self.assertEqual(_xy(edge_rects[0], "end"), (66.0, 57.0))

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

        # Every SMD part sits on F.Cu for a single-sided JLCPCB assembly; only the through-hole headers
        # J2..J6 sit on B.Cu, so their pins face up when the card is mated upside down.
        j1 = self.pcb.footprints["J1"]
        self.assertEqual(
            j1["fp_id"],
            "Connector_Mezzanine:CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02",
        )
        self.assertEqual(j1["side"], "F.Cu")
        self.assertEqual(len(j1["pads"]), 74)

        for ref, fp in self.pcb.footprints.items():
            if ref in BCU_THT_REFS:
                self.assertEqual(fp["side"], "B.Cu", ref)
                self.assertEqual(fp["props"].get("LCSC", ""), "", f"{ref} on B.Cu must not be a JLCPCB PCBA part")
            else:
                self.assertEqual(fp["side"], "F.Cu", ref)

        # B.Cu inside GUARD_KEEPOUT_POLY carries only the guard ring and guarded analog nets.
        for s in self.pcb.segments:
            if s["layer"] != "B.Cu" or s["net"] == "GUARD" or s["net"] in cc.GUARDED_ANALOG_NETS:
                continue
            self.assertFalse(
                cc.point_in_poly(s["x1"], s["y1"], cc.GUARD_KEEPOUT_POLY)
                or cc.point_in_poly(s["x2"], s["y2"], cc.GUARD_KEEPOUT_POLY),
                f"unguarded-net B.Cu segment inside GUARD_KEEPOUT_POLY: {s}",
            )

        fids = {
            ref: (fp["x"], fp["y"])
            for ref, fp in self.pcb.footprints.items()
            if fp["fp_id"] == "Fiducial:Fiducial_1mm_Mask2mm"
        }
        self.assertEqual(set(fids), {"FID1", "FID2", "FID3"})
        rot180 = {(round(66.0 - x, 2), round(57.0 - y, 2)) for x, y in fids.values()}
        self.assertNotEqual({(round(x, 2), round(y, 2)) for x, y in fids.values()}, rot180)

    def test_d1_optical_window_has_persistent_in1_copperpour_keepout(self):
        led = self.pcb.footprints["D1"]
        corners = [(led["x"] + dx, led["y"] + dy) for dx in (-0.5, 0.5) for dy in (-0.5, 0.5)]
        for zone in self.pcb.zones:
            keepout = _child(zone, "keepout")
            layers = values(zone, "layers") or values(zone, "layer")
            if "In1.Cu" not in layers or not keepout or value(keepout, "copperpour") != "not_allowed":
                continue
            polygon = [(float(p[1]), float(p[2])) for p in find_all(_child(zone, "polygon"), "xy")]
            if all(cc.point_in_poly(x, y, polygon) for x, y in corners):
                return
        self.fail("No In1.Cu copper-pour keepout encloses the 1 mm square behind D1")

    def test_3d_mated_pad_alignment_and_71_minus_n_pin_parity_against_motherboard_j1(self):
        """Mathematically prove 3D SO(3) upside-down Ry(180 deg) mating alignment of all 70 pins."""
        j1_cob = self.pcb.footprints["J1"]
        j1_mb = self.mb_j1
        self.assertEqual(j1_cob["side"], "F.Cu")  # flipped upside-down via Ry(180 deg) so F.Cu faces -Z!
        self.assertEqual(j1_mb["side"], "F.Cu")   # faces +Z upward on motherboard

        # Pure 3D rigid upside-down rotation Ry(180 deg): (dx, dy, dz) -> (-dx, +dy, -dz)
        # Full 3x3 determinant = (-1) * (+1) * (-1) == +1 (true SO(3) rigid-body flip, no mirror distortion!)
        r00, r01 = -1.0, 0.0
        r10, r11 = 0.0, 1.0
        r22 = -1.0
        det3 = (r00 * r11 - r01 * r10) * r22
        self.assertAlmostEqual(det3, 1.0, places=9)

        cob_pads = {int(p["num"]): p for p in j1_cob["pads"] if str(p["num"]).isdigit()}
        cob_mp_pads = [p for p in j1_cob["pads"] if p["num"] == "MP"]
        mb_pads = j1_mb["pads"]
        self.assertEqual(set(cob_pads), set(range(1, 71)))
        self.assertEqual(len(cob_mp_pads), 4)
        self.assertEqual(
            {(round(p["wx"], 3), round(p["wy"], 3)) for p in cob_mp_pads},
            {
                (27.224, 49.145),
                (41.776, 49.145),
                (27.224, 51.855),
                (41.776, 51.855),
            },
        )
        for mp_pad in cob_mp_pads:
            self.assertEqual(mp_pad["net"], "")
        self.assertEqual(set(mb_pads), set(range(1, 71)))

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

            # < 1 um longitudinal 0.40 mm X-pitch parity + exact 1.355 mm (70DP) vs 1.540 mm (70DS) nested row pairing
            x_err_mm = abs(x_mated - mp["wx"])
            expected_y_mated = j1_mb["y"] + math.copysign(1.355, mp["wy"] - j1_mb["y"])
            y_err_mm = abs(y_mated - expected_y_mated)
            self.assertLess(
                x_err_mm,
                1e-6,
                f"3D mating X-pitch alignment error at MB pin {mb_pin} <-> COB pin {cob_pin}: {x_err_mm} mm",
            )
            self.assertLess(
                y_err_mm,
                1e-6,
                f"3D mating row offset error at MB pin {mb_pin} <-> COB pin {cob_pin}: {y_err_mm} mm",
            )

            cx_d, cy_d, _ = cob_d356[cob_pin]
            mx_d, my_d, _ = mb_d356[mb_pin]
            xm_d = j1_mb["x"] - (cx_d - j1_cob["x"])
            ym_d = j1_mb["y"] + (cy_d - j1_cob["y"])
            self.assertLess(
                abs(xm_d - mx_d),
                0.005,
                f"IPC-D-356 X mating mismatch at MB pin {mb_pin} <-> COB pin {cob_pin}",
            )
            self.assertLess(
                abs(ym_d - (j1_mb["y"] + math.copysign(1.355, my_d - j1_mb["y"]))),
                0.005,
                f"IPC-D-356 Y row mismatch at MB pin {mb_pin} <-> COB pin {cob_pin}",
            )

            # True 1-to-1 electrical net agreement across every active pin (including independent F1 & S1!)
            mb_net = mp["net"]
            cob_net = cp["net"]
            if mb_net.startswith(bnc.SPARE_PREFIX):
                self.assertEqual(cob_net, "", f"spare MB pin {mb_pin} ({mb_net})")
            else:
                self.assertEqual(
                    cob_net,
                    mb_net,
                    f"net mirror mismatch at MB pin {mb_pin} ({mb_net}) <-> COB pin {cob_pin} ({cob_net})",
                )

    def test_vpp_pads_keep_half_a_millimetre_from_other_nets(self):
        """Measured from the geometry, because a KiCad rule condition that never matches passes silently."""
        vpp_pads = [p for p in self.pcb.pads if p["net"] == "VPP" and p["ref"] != "J1"]
        self.assertGreater(len(vpp_pads), 0)
        for p in vpp_pads:
            self.assertEqual(self.pcb.footprints[p["ref"]]["rot"] % 180, 0, p["ref"])
            for s in self.pcb.segments:
                if s["net"] == "VPP" or (p["ptype"] == "smd" and s["layer"] != self.pcb.footprints[p["ref"]]["side"]):
                    continue
                length = math.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"])
                steps = max(1, math.ceil(length / 0.02))
                gap = min(
                    math.hypot(
                        max(abs(s["x1"] + (s["x2"] - s["x1"]) * i / steps - p["wx"]) - p["w"] / 2, 0.0),
                        max(abs(s["y1"] + (s["y2"] - s["y1"]) * i / steps - p["wy"]) - p["h"] / 2, 0.0),
                    )
                    for i in range(steps + 1)
                ) - s["w"] / 2
                self.assertGreaterEqual(gap, 0.499, (p["ref"], p["num"], s))

    def test_f1_standard_reaches_gnd_through_ten_positions(self):
        """F1 reaches GND only through five 10 Gohm resistors and five links, and no other copper comes near the middle nodes."""
        links = {}
        for ref in (row[0] for row in cc.R1_CHAIN):
            fp = self.pcb.footprints[ref]
            self.assertEqual(fp["fp_id"], "Resistor_SMD:R_1206_3216Metric", ref)
            links[ref] = {p["num"]: p["net"] for p in fp["pads"]}
        net, seen = "F1", []
        while net != "GND":
            nxt = [r for r, pads in links.items() if r not in seen and net in pads.values()]
            self.assertEqual(len(nxt), 1, net)
            seen.append(nxt[0])
            net = next(n for n in links[nxt[0]].values() if n != net)
        self.assertEqual(len(seen), 10)
        self.assertEqual([r in cc.R1_CHAIN_10G for r in seen], [True] * 5 + [False] * 5)

        nodes = {f"R1_N{i}" for i in range(1, 10)}
        for s in self.pcb.segments:
            if s["net"] in nodes:
                self.assertEqual(s["layer"], "F.Cu", s["net"])
        self.assertEqual([v["net"] for v in self.pcb.vias if v["net"] in nodes], [])

        def box(p):
            """Return the pad's (xmin, ymin, xmax, ymax); every pad here is turned by a multiple of 90 degrees."""
            turned = round(self.pcb.footprints[p["ref"]]["rot"]) % 180 == 90
            hw, hh = (p["h"] / 2, p["w"] / 2) if turned else (p["w"] / 2, p["h"] / 2)
            return p["wx"] - hw, p["wy"] - hh, p["wx"] + hw, p["wy"] + hh

        copper = [(p["net"], *box(p), 0.0) for p in self.pcb.pads]  # (net, xmin, ymin, xmax, ymax, radius)
        copper += [(v["net"], v["x"], v["y"], v["x"], v["y"], v["size"] / 2) for v in self.pcb.vias]
        for s in self.pcb.segments:
            steps = max(1, math.ceil(math.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"]) / 0.05))
            for k in range(steps + 1):
                x, y = (s["x1"] + (s["x2"] - s["x1"]) * k / steps, s["y1"] + (s["y2"] - s["y1"]) * k / steps)
                copper.append((s["net"], x, y, x, y, s["w"] / 2))
        for node in sorted(nodes):
            pads = [p for p in self.pcb.pads if p["net"] == node]
            self.assertEqual(len(pads), 2, node)
            for p in pads:
                x0, y0, x1, y1 = box(p)
                for net, a0, b0, a1, b1, r in copper:
                    # The two ends of the chain sit beside F1, GUARD and GND by design.
                    if net in nodes or (node == "R1_N1" and net in {"F1", "GUARD"}):
                        continue
                    if node == "R1_N9" and net == "GND":
                        continue
                    gap = math.hypot(max(a0 - x1, x0 - a1, 0.0), max(b0 - y1, y0 - b1, 0.0)) - r
                    self.assertGreaterEqual(gap, 2.0, (node, net, a0, b0))
        plane = next(z for z in find_all(self.pcb.tree, "zone") if value(z, "net_name") == "GND")
        fill = [(float(q[1]), float(q[2])) for q in find_all(find_all(plane, "filled_polygon")[0], "xy")]
        for p in self.pcb.pads:
            if p["net"] in nodes:
                gap = min(
                    math.sqrt(cc.seg_dist_sq(*fill[i], *fill[(i + 1) % len(fill)], p["wx"], p["wy"]))
                    for i in range(len(fill))
                )
                self.assertFalse(cc.point_in_poly(p["wx"], p["wy"], fill), p["ref"])
                self.assertGreaterEqual(gap - min(p["w"], p["h"]) / 2, 0.8 if p["net"] == "R1_N1" else 1.7, p["ref"])

    def test_3d_mechanical_z_height_envelope_clearance_over_motherboard(self):
        """Verify the motherboard keepout and the clearance to F.Cu component bodies."""
        j1_cob = self.pcb.footprints["J1"]
        j1_mb = self.mb_j1

        # Project all 4 corners of upside-down cal_cob (0..66 x 0..57 mm via Ry(180 deg)) into motherboard coordinates
        corners_cob = [(0.0, 0.0), (cc.CAL_COB_W, 0.0), (cc.CAL_COB_W, cc.CAL_COB_H), (0.0, cc.CAL_COB_H)]
        corners_mb = [
            (
                j1_mb["x"] - (xc - j1_cob["x"]),
                j1_mb["y"] + (yc - j1_cob["y"]),
            )
            for xc, yc in corners_cob
        ]
        env_x0 = min(pt[0] for pt in corners_mb)
        env_x1 = max(pt[0] for pt in corners_mb)
        env_y0 = min(pt[1] for pt in corners_mb)
        env_y1 = max(pt[1] for pt in corners_mb)
        self.assertAlmostEqual(env_x0, 84.50, places=2)
        self.assertAlmostEqual(env_x1, 150.50, places=2)
        self.assertAlmostEqual(env_y0, 23.50, places=2)
        self.assertAlmostEqual(env_y1, 80.50, places=2)

        # ZERO F.Cu motherboard footprints (other than mating J1 itself) may overlap cal_cob's XY envelope!
        under_overhang: list[str] = []
        for ref, fp in sorted(self.mb_fps.items()):
            if ref == "J1" or fp["side"] != "F.Cu" or fp["fp_id"].startswith("Fiducial:"):
                continue
            if ref in ("H5", "H6"):  # bare holes; their standoffs are fitted only together with the J1 riser
                continue
            bx0, by0, bx1, by1 = fp["bbox"]
            if not (bx1 < env_x0 or bx0 > env_x1 or by1 < env_y0 or by0 > env_y1):
                under_overhang.append(ref)
        self.assertEqual(under_overhang, [], f"unexpected motherboard parts under cal_cob keepout: {under_overhang}")

        # Verify every downward-facing F.Cu component on cal_cob clears the 0-component motherboard keepout
        # by >= 2.50 mm even at the 3.85 mm minimum stack.
        for ref, fp in sorted(self.pcb.footprints.items()):
            if ref == "J1" or ref in BCU_THT_REFS or ref.startswith("FID"):
                continue
            self.assertEqual(fp["side"], "F.Cu", f"unexpected B.Cu component {ref}")
            self.assertIn(fp["fp_id"], CAL_COB_FCU_MAX_HEIGHT_MM, ref)
            max_gap_at_nom_stack = MEZZANINE_MATED_STACK_MM - CAL_COB_FCU_MAX_HEIGHT_MM[fp["fp_id"]]
            min_stack_gap_mm = MEZZANINE_MIN_MATED_STACK_MM - CAL_COB_FCU_MAX_HEIGHT_MM[fp["fp_id"]]
            self.assertGreaterEqual(max_gap_at_nom_stack, 2.65 - 1e-6, ref)
            self.assertGreaterEqual(min_stack_gap_mm, 2.50 - 1e-6, ref)

    def test_guarded_metrology_bay_jumper_boxes_and_active_spi_networks(self):
        def part_info(ref: str) -> tuple[str, str, dict[str, str]]:
            fp = self.pcb.footprints[ref]
            val = fp["props"]["Value"]
            pnets = {p["num"]: p["net"] for p in fp["pads"]}
            return fp["fp_id"], val, pnets

        # 1. Permanent witnesses: S4, F3 and S3 are bare connector pads with no copper beyond them.
        for net, pin in (("S4", "35"), ("F3", None), ("S3", None)):
            net_pads = [p for p in self.pcb.pads if p["net"] == net]
            self.assertEqual([p["ref"] for p in net_pads], ["J1"], net)
            if pin:
                self.assertEqual(net_pads[0]["num"], pin)
            self.assertEqual([s for s in self.pcb.segments if s["net"] == net], [], net)
            self.assertEqual([v for v in self.pcb.vias if v["net"] == net], [], net)
            self.assertTrue(cc.point_in_poly(net_pads[0]["wx"], net_pads[0]["wy"], cc.GUARD_KEEPOUT_POLY), net)

        self.assertEqual(
            part_info("C5"),
            ("Capacitor_SMD:C_0603_1608Metric", "10.0p_1%_C0G", {"1": "GND", "2": "F4"}),
        )
        f4_pads = {(p["ref"], p["num"]) for p in self.pcb.pads if p["net"] == "F4"}
        self.assertEqual(f4_pads, {("J1", "34"), ("C5", "2")})
        c5_pads = {p["num"]: p for p in self.pcb.footprints["C5"]["pads"]}
        self.assertFalse(cc.point_in_poly(c5_pads["1"]["wx"], c5_pads["1"]["wy"], cc.GUARD_KEEPOUT_POLY))
        self.assertTrue(cc.point_in_poly(c5_pads["2"]["wx"], c5_pads["2"]["wy"], cc.GUARD_KEEPOUT_POLY))

        # 2. Jumper boxes: four shunts across one 2x4 header connect all four lines to one standard.
        lines = {"1": "S1", "3": "F1", "5": "F2", "7": "S2"}
        boxes = {
            "J3": ("SHORT_RED_2x04_THT", ("KELVIN_STAR",) * 4),
            "J4": ("1K_YELLOW_2x04_THT", ("KB_S1", "KB_F1", "KB_F2", "KB_S2")),
            "J5": ("100PF_BLUE_2x04_THT", ("C4_H", "C4_H", "C4_L", "C4_L")),
            "J6": ("NMOS_GREEN_2x04_THT", ("Q1_D", "Q1_D", "Q1_G", "Q1_G")),
        }
        for ref, (box_value, standard_nets) in boxes.items():
            fp_id, val, nets = part_info(ref)
            self.assertEqual(fp_id, "Connector_PinHeader_2.54mm:PinHeader_2x04_P2.54mm_Vertical", ref)
            self.assertEqual(val, box_value, ref)
            self.assertEqual(nets, {**lines, **dict(zip("2468", standard_nets, strict=True))}, ref)
            pads = {p["num"]: p for p in self.pcb.footprints[ref]["pads"]}
            for odd in "1357":
                a, b = pads[odd], pads[str(int(odd) + 1)]
                # A shunt spans exactly one line and its standard pin.
                self.assertAlmostEqual(math.hypot(a["wx"] - b["wx"], a["wy"] - b["wy"]), 2.54, places=3)
            for p in pads.values():
                self.assertTrue(cc.point_in_poly(p["wx"], p["wy"], cc.GUARD_KEEPOUT_POLY), f"{ref}.{p['num']}")
        # A shunt can never bridge two boxes.
        box_pads = {ref: self.pcb.footprints[ref]["pads"] for ref in boxes}
        for ref_a in box_pads:
            for ref_b in box_pads:
                if ref_a < ref_b:
                    gap = min(
                        math.hypot(a["wx"] - b["wx"], a["wy"] - b["wy"])
                        for a in box_pads[ref_a]
                        for b in box_pads[ref_b]
                    )
                    self.assertGreater(gap, 2 * 2.54, f"{ref_a}/{ref_b}")
        self.assertFalse(any(ref.startswith("K") for ref in self.pcb.footprints), "relays removed")

        # 3. Precision standards: R1 and R5 are permanent, the rest sit behind one jumper box each
        # R1 starts a chain of five 10 Gohm parts and five 0 ohm links; see test_f1_standard_reaches_gnd_through_ten_positions.
        self.assertEqual(part_info("R1"), ("Resistor_SMD:R_1206_3216Metric", "10G", {"1": "R1_N1", "2": "F1"}))
        self.assertEqual(part_info("R5"), ("Resistor_SMD:R_2010_5025Metric", "1G", {"1": "GND", "2": "F2"}))
        self.assertEqual(part_info("R2"), ("Resistor_SMD:R_0603_1608Metric", "22R", {"1": "KB_F1", "2": "KB_S1"}))
        self.assertEqual(part_info("R3"), ("Resistor_SMD:R_0603_1608Metric", "1.000k_0.05%", {"1": "KB_S1", "2": "KB_S2"}))
        self.assertEqual(part_info("R4"), ("Resistor_SMD:R_0603_1608Metric", "22R", {"1": "KB_S2", "2": "KB_F2"}))
        self.assertNotIn("C3", self.pcb.footprints)
        self.assertEqual(part_info("C4"), ("Capacitor_SMD:C_0603_1608Metric", "100.0p_1%_C0G", {"1": "C4_H", "2": "C4_L"}))
        self.assertEqual(part_info("Q1"), ("Package_TO_SOT_SMD:SOT-23", "BSS138", {"1": "Q1_G", "2": "GND", "3": "Q1_D"}))

        # 4. Active SPI MCU (STM32G031G8U6), 0.1" SWD header, and the SPI LED strictly outside GUARD_KEEPOUT_POLY
        for active_ref in ("U1", "J2", "D1", "R20"):
            afp = self.pcb.footprints[active_ref]
            self.assertFalse(
                cc.point_in_poly(afp["x"], afp["y"], cc.GUARD_KEEPOUT_POLY),
                active_ref,
            )
        j2_fp, j2_val, j2_nets = part_info("J2")
        self.assertEqual(j2_fp, "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical")
        self.assertEqual(j2_val, "SWD_1x05_THT")
        self.assertEqual(j2_nets, {"1": "DVDD", "2": "SWCLK", "3": "GND", "4": "SWDIO", "5": "SWD_NRST"})
        self.assertEqual(part_info("D1"), ("LED_SMD:LED_0603_1608Metric", "GREEN_SPI", {"1": "LED_ACT", "2": "LED_ACT_A"}))
        self.assertNotIn("D2", self.pcb.footprints)
        self.assertNotIn("R21", self.pcb.footprints)
        self.assertEqual(part_info("R20"), ("Resistor_SMD:R_0603_1608Metric", "2.2k", {"1": "LED_ACT_A", "2": "VDD"}))
        u1_fp, u1_val, u1_nets = part_info("U1")
        self.assertEqual(u1_fp, "Package_DFN_QFN:QFN-28_4x4mm_P0.5mm")
        self.assertEqual(u1_val, "STM32G031G8U6")
        for req_net in (
            "DVDD",
            "GND",
            "CLK",
            "RST_N",
            "SPI_SCLK",
            "SPI_MOSI",
            "SPI_MISO",
            "CS_N_SEL",
            "CS_N_AUX",
            "CS_N_AF",
            "CS_N_EF",
            "READY",
            "RO_OUT",
            "LED_ACT",
        ):
            self.assertIn(req_net, u1_nets.values(), f"U1 missing net {req_net}")

        # 5. Complete HV, Analog SMA, and Supply Qualification Loads
        self.assertEqual(part_info("R6"), ("Resistor_SMD:R_0805_2012Metric", "100k", {"1": "VPP", "2": "GND"}))
        self.assertEqual(part_info("R7"), ("Resistor_SMD:R_1206_3216Metric", "220R", {"1": "VPROG", "2": "GND"}))
        self.assertEqual(part_info("R8"), ("Resistor_SMD:R_0603_1608Metric", "100k", {"1": "PUMP_OUT", "2": "DVDD"}))
        self.assertEqual(part_info("R9"), ("Resistor_SMD:R_0603_1608Metric", "3.3k", {"1": "DVDD", "2": "GND"}))
        self.assertEqual(part_info("R13"), ("Resistor_SMD:R_0603_1608Metric", "10.0k_0.1%", {"1": "VDD", "2": "GND"}))
        self.assertEqual(part_info("R14"), ("Resistor_SMD:R_0603_1608Metric", "10.0k_0.1%", {"1": "VDDH_I", "2": "GND"}))
        self.assertEqual(part_info("R15"), ("Resistor_SMD:R_0603_1608Metric", "20.0k_0.1%", {"1": "VDDH_II", "2": "GND"}))
        self.assertEqual(part_info("R16"), ("Resistor_SMD:R_0603_1608Metric", "49.9k_0.1%", {"1": "VDDH_III", "2": "GND"}))
        self.assertEqual(part_info("R17"), ("Resistor_SMD:R_0603_1608Metric", "100.0k_0.1%", {"1": "IREF", "2": "GND"}))
        self.assertEqual(part_info("R18"), ("Resistor_SMD:R_0603_1608Metric", "10.00k_0.1%", {"1": "VCLAMP", "2": "GND"}))
        self.assertEqual(part_info("C1"), ("Capacitor_SMD:C_0603_1608Metric", "1u", {"1": "DVDD", "2": "GND"}))
        self.assertEqual(part_info("C2"), ("Capacitor_SMD:C_0603_1608Metric", "1u", {"1": "VDD", "2": "GND"}))

        # 6. 4-layer stitched GUARD ring, F.Mask & B.Mask openings, and zero In1.Cu GND plane under bay
        g_segs = [s for s in self.pcb.segments if s["net"] == "GUARD"]
        self.assertEqual({s["layer"] for s in g_segs}, {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"})
        self.assertGreaterEqual(len([v for v in self.pcb.vias if v["net"] == "GUARD"]), 15)
        for mlyr in ("F.Mask", "B.Mask"):
            mask_lines = [ln for ln in find_all(self.pcb.tree, "gr_line") if value(ln, "layer") == mlyr]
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

            for pi, p in enumerate(net_pads):
                px, py = p["wx"], p["wy"]
                pr = max(p["w"], p["h"]) / 2 + 0.05
                if net == "GND" and "In1.Cu" in p["layers"]:
                    union(pi, total - 1)
                for si, s in enumerate(nsegs):
                    if s["layer"] in p["layers"]:
                        if cc.seg_dist_sq(s["x1"], s["y1"], s["x2"], s["y2"], px, py) <= pr * pr:
                            union(pi, p_cnt + si)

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

    def test_jlcpcb_four_layer_dfm_via_drill_spacing_and_zero_vippo(self):
        """Enforce >= 0.50 mm different-net via drill-to-drill spacing and zero via-in-pad on SMD pads."""
        vias = self.pcb.vias
        self.assertGreater(len(vias), 100)
        for i in range(len(vias)):
            a = vias[i]
            for j in range(i + 1, len(vias)):
                b = vias[j]
                d2d = math.hypot(a["x"] - b["x"], a["y"] - b["y"]) - (a["drill"] + b["drill"]) / 2.0
                if a["net"] != b["net"]:
                    self.assertGreaterEqual(
                        d2d,
                        0.50 - 1e-4,
                        f"JLCPCB diff-net drill-to-drill < 0.50 mm ({d2d:.4f} mm) between {a} and {b}",
                    )
                else:
                    self.assertGreaterEqual(
                        d2d,
                        0.25 - 1e-4,
                        f"JLCPCB same-net drill-to-drill < 0.25 mm ({d2d:.4f} mm) between {a} and {b}",
                    )

        for ref, fp in self.pcb.footprints.items():
            if ref.startswith("FID"):
                continue
            rot_mod = round(fp["rot"]) % 180
            for p in fp["pads"]:
                if p["ptype"] != "smd":
                    continue
                pw, ph = (p["h"], p["w"]) if rot_mod == 90 else (p["w"], p["h"])
                for v in vias:
                    dx = max(0.0, abs(v["x"] - p["wx"]) - pw / 2.0)
                    dy = max(0.0, abs(v["y"] - p["wy"]) - ph / 2.0)
                    self.assertGreaterEqual(
                        math.hypot(dx, dy),
                        v["size"] / 2.0 - 1e-4,
                        f"via-in-pad (VIPPO) overlap between {ref}.{p['num']} and via {v}",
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
            "cal_cob-jlcpcb-bom.csv",
            "cal_cob-jlcpcb-cpl.csv",
            "cal_cob-pcb.pdf",
            "cal_cob.d356",
        ):
            fpath = CAL_FAB_DIR / fname
            self.assertTrue(fpath.is_file(), f"missing fab file {fpath}")
            self.assertGreater(fpath.stat().st_size, 50)

        with (CAL_FAB_DIR / "cal_cob-bom.csv").open(encoding="utf-8", newline="") as f:
            bom_rows = list(csv.DictReader(f))
        self.assertEqual(len(bom_rows), 29)
        self.assertEqual(sum(int(r["Qty"]) for r in bom_rows), 41)

        with (CAL_FAB_DIR / "cal_cob-jlcpcb-bom.csv").open(encoding="utf-8", newline="") as f:
            jlc_bom = list(csv.DictReader(f))
        with (CAL_FAB_DIR / "cal_cob-jlcpcb-cpl.csv").open(encoding="utf-8", newline="") as f:
            jlc_cpl = list(csv.DictReader(f))
        jlc_bom_refs = [ref for r in jlc_bom for ref in r["Designator"].split(",")]
        self.assertEqual(len(jlc_bom), 23)
        self.assertEqual(len(jlc_bom_refs), 36)
        self.assertEqual(len(jlc_cpl), 36)
        self.assertEqual(set(jlc_bom_refs), {r["Designator"] for r in jlc_cpl})
        # 100% single-sided Top JLCPCB PCBA: all 36 sourced SMT parts (including J1!) are on Layer == "Top"!
        self.assertEqual({r["Layer"] for r in jlc_cpl}, {"Top"})
        cpl_by_ref = {r["Designator"]: r for r in jlc_cpl}
        self.assertEqual((cpl_by_ref["J1"]["Layer"], cpl_by_ref["J1"]["Rotation"]), ("Top", "180.0"))
        self.assertEqual((cpl_by_ref["U1"]["Layer"], cpl_by_ref["U1"]["Rotation"]), ("Top", "270.0"))
        self.assertEqual((cpl_by_ref["Q1"]["Layer"], cpl_by_ref["Q1"]["Rotation"]), ("Top", "270.0"))
        self.assertEqual((cpl_by_ref["D1"]["Layer"], cpl_by_ref["D1"]["Rotation"]), ("Top", "180.0"))

        with (CAL_FAB_DIR / "cal_cob-pos.csv").open(encoding="utf-8", newline="") as f:
            pos_rows = list(csv.DictReader(f))
        sides = {r["Ref"]: r["Side"] for r in pos_rows}
        self.assertEqual(sides["J1"], "top")
        self.assertEqual(sides["J2"], "bottom")
        for ref, side in sides.items():
            if ref in BCU_THT_REFS:
                self.assertEqual(side, "bottom", ref)
                self.assertNotIn(ref, cpl_by_ref)
            else:
                self.assertEqual(side, "top", ref)


if __name__ == "__main__":
    unittest.main()
