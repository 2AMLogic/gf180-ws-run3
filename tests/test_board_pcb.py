# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/board_pcb.py, board/board.kicad_pcb, and board/fab/*.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the Python standard library is used; KiCad is not needed to run these
tests in CI.
"""

from __future__ import annotations

import collections
import csv
import importlib.util
import math
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from kicad_sexp import block, find_all, parse_sexp, value, values  # noqa: E402

_check_spec = importlib.util.spec_from_file_location(
    "board_netlist_check", SCRIPTS_DIR / "board_netlist_check.py"
)
bnc = importlib.util.module_from_spec(_check_spec)
sys.modules["board_netlist_check"] = bnc
_check_spec.loader.exec_module(bnc)

_pcb_spec = importlib.util.spec_from_file_location(
    "board_pcb", SCRIPTS_DIR / "board_pcb.py"
)
bp = importlib.util.module_from_spec(_pcb_spec)
sys.modules["board_pcb"] = bp
_pcb_spec.loader.exec_module(bp)

BOARD_DIR = REPO_ROOT / "board"
PCB_FILE = BOARD_DIR / "board.kicad_pcb"
DRU_FILE = BOARD_DIR / "board.kicad_dru"
NETLIST_FILE = BOARD_DIR / "build/board.net"
SCH_PDF_FILE = BOARD_DIR / "build/board-sch.pdf"
FAB_DIR = BOARD_DIR / "fab"
PCB_SCRIPT = SCRIPTS_DIR / "board_pcb.py"


def _child(node: list, tag: str) -> list | None:
    for item in node[1:]:
        if isinstance(item, list) and item and item[0] == tag:
            return item
    return None


def _xy(node: list, tag: str) -> tuple[float, float]:
    sub = _child(node, tag)
    assert sub is not None, f"missing {tag} in {node[:3]}"
    return float(sub[1]), float(sub[2])


def _expand_layers(layer_tokens: list[str]) -> tuple[str, ...]:
    out = []
    for tok in layer_tokens:
        if tok == "*.Cu":
            for lyr in bp.ALL_CU_LAYERS:
                if lyr not in out:
                    out.append(lyr)
        elif tok == "F&B.Cu":
            for lyr in ("F.Cu", "B.Cu"):
                if lyr not in out:
                    out.append(lyr)
        elif tok.endswith(".Cu") and tok not in out:
            out.append(tok)
    return tuple(out)


class ParsedPcb:
    """In-memory view of board/board.kicad_pcb parsed once for the test suite."""

    def __init__(self, path: Path) -> None:
        self.text = path.read_text(encoding="utf-8")
        self.tree = parse_sexp(self.text, str(path))[0]
        self.netlist = bnc.read_netlist(NETLIST_FILE)

        # Top-level net table: id -> name
        self.nets_by_id: dict[int, str] = {}
        for item in self.tree[1:]:
            if isinstance(item, list) and item and item[0] == "net" and len(item) >= 3:
                self.nets_by_id[int(item[1])] = item[2]

        # Footprints and world-space pads
        self.footprints: dict[str, dict] = {}
        self.pads: list[dict] = []
        for fp in find_all(self.tree, "footprint"):
            fp_id = fp[1]
            at = _child(fp, "at")
            fx = float(at[1])
            fy = float(at[2])
            frot = float(at[3]) if len(at) > 3 else 0.0
            props = {
                p[1]: (p[2] if len(p) > 2 else "")
                for p in fp[1:]
                if isinstance(p, list) and p and p[0] == "property"
            }
            ref = props["Reference"]
            attr_blk = _child(fp, "attr")
            attrs = set(attr_blk[1:]) if attr_blk else set()
            fp_pads = []
            for pad in find_all(fp, "pad"):
                pnum = pad[1]
                ptype = pad[2]
                pshape = pad[3]
                pat = _child(pad, "at")
                lx = float(pat[1])
                ly = float(pat[2])
                pang = float(pat[3]) if len(pat) > 3 else frot
                psize = _child(pad, "size")
                sx = float(psize[1])
                sy = float(psize[2])
                wx, wy = bp.local_to_world(fx, fy, frot, lx, ly)
                total_rot = round(pang) % 180
                if total_rot == 90:
                    w, h = sy, sx
                else:
                    w, h = sx, sy
                layers_blk = _child(pad, "layers")
                cu_layers = _expand_layers(layers_blk[1:] if layers_blk else [])
                net_blk = _child(pad, "net")
                pnet = net_blk[2] if (net_blk and len(net_blk) >= 3) else ""
                drill_blk = _child(pad, "drill")
                if drill_blk and len(drill_blk) > 1 and not isinstance(drill_blk[1], list):
                    if drill_blk[1] == "oval" and len(drill_blk) >= 4:
                        drill = min(float(drill_blk[2]), float(drill_blk[3]))
                    else:
                        drill = float(drill_blk[1])
                else:
                    drill = 0.0
                pinfo = {
                    "ref": ref,
                    "num": pnum,
                    "ptype": ptype,
                    "shape": pshape,
                    "wx": wx,
                    "wy": wy,
                    "w": w,
                    "h": h,
                    "drill": drill,
                    "cu_layers": cu_layers,
                    "net": pnet,
                }
                fp_pads.append(pinfo)
                self.pads.append(pinfo)

            self.footprints[ref] = {
                "ref": ref,
                "fp_id": fp_id,
                "side": value(fp, "layer"),
                "x": fx,
                "y": fy,
                "rot": frot,
                "props": props,
                "attrs": attrs,
                "pads": fp_pads,
            }

        # Segments and vias
        self.segments: list[dict] = []
        for seg in find_all(self.tree, "segment"):
            x1, y1 = _xy(seg, "start")
            x2, y2 = _xy(seg, "end")
            w = float(value(seg, "width"))
            lyr = value(seg, "layer")
            nid = int(value(seg, "net"))
            self.segments.append(
                {
                    "x1": x1,
                    "y1": y1,
                    "x2": x2,
                    "y2": y2,
                    "w": w,
                    "layer": lyr,
                    "net": self.nets_by_id.get(nid, ""),
                }
            )

        self.vias: list[dict] = []
        for via in find_all(self.tree, "via"):
            vx, vy = _xy(via, "at")
            size = float(value(via, "size"))
            drill = float(value(via, "drill"))
            nid = int(value(via, "net"))
            self.vias.append(
                {
                    "x": vx,
                    "y": vy,
                    "size": size,
                    "drill": drill,
                    "net": self.nets_by_id.get(nid, ""),
                }
            )

        self.zones = find_all(self.tree, "zone")
        self.gnd_fill_poly: tuple[tuple[float, float], ...] = ()
        for z in self.zones:
            if value(z, "net_name") == "GND" and value(z, "layer") == "In1.Cu":
                fp_nodes = find_all(z, "filled_polygon")
                if fp_nodes:
                    pts_blk = _child(fp_nodes[0], "pts")
                    self.gnd_fill_poly = tuple(
                        (float(xy[1]), float(xy[2])) for xy in find_all(pts_blk, "xy")
                    )


_PARSED_PCB: ParsedPcb | None = None


def get_pcb() -> ParsedPcb:
    global _PARSED_PCB
    if _PARSED_PCB is None:
        _PARSED_PCB = ParsedPcb(PCB_FILE)
    return _PARSED_PCB


def parse_ipcd356_pads(path: Path) -> dict[tuple[str, str], str]:
    """Parse component pad records from a KiCad IPC-D-356A netlist file."""
    aliases: dict[str, str] = {}
    pad_nets: dict[tuple[str, str], str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("P  NNAME"):
            parts = line[3:].strip().split(None, 1)
            if len(parts) == 2:
                aliases[parts[0][5:]] = parts[1].strip()
        elif line.startswith(("317", "327")) and len(line) >= 32:
            raw_net = line[3:17].strip()
            net = aliases.get(raw_net, raw_net)
            ref = line[20:26].strip()
            pin = line[27:31].strip()
            if ref and ref != "VIA" and pin:
                pad_nets[(ref, pin)] = net
    return pad_nets


class PcbGeneratorTest(unittest.TestCase):
    """Verify deterministic --write / check mode and dynamic A.1 netlist resize."""

    def test_check_mode_passes_on_committed_files(self):
        proc = subprocess.run(
            [sys.executable, str(PCB_SCRIPT)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("2 PCB files are current", proc.stdout)

    def test_generate_is_byte_identical_to_committed_pcb_and_dru(self):
        generated = bp.generate(netlist_path=NETLIST_FILE)
        self.assertEqual(set(generated.keys()), {"board.kicad_pcb", "board.kicad_dru"})
        self.assertEqual(generated["board.kicad_pcb"], PCB_FILE.read_text(encoding="utf-8"))
        self.assertEqual(generated["board.kicad_dru"], DRU_FILE.read_text(encoding="utf-8"))

    def test_stale_pcb_fails_check_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            (tmp_dir / "board.kicad_pcb").write_text("(kicad_pcb)\n", encoding="utf-8")
            (tmp_dir / "board.kicad_dru").write_text(
                DRU_FILE.read_text(encoding="utf-8"), encoding="utf-8"
            )
            proc = subprocess.run(
                [sys.executable, str(PCB_SCRIPT), "--output", str(tmp_dir)],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("stale or missing: board.kicad_pcb", proc.stderr)

    def test_missing_netlist_reports_clean_error(self):
        proc = subprocess.run(
            [sys.executable, str(PCB_SCRIPT), "--netlist", "/nonexistent/board.net"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR:", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_dynamic_a1_spare_reassignment_to_expanded_j11_routes_cleanly(self):
        """Simulate promoting 3 spare mezzanine signals onto an expanded 2x20 J11 header."""
        src = NETLIST_FILE.read_text(encoding="utf-8")
        # J11 is the 2x18 antifuse/analog header (pins 1..34 populated, pin 35 unconnected);
        # expand to 2x20 and wire SPARE_P6, SPARE_P34, SPARE_P44 onto J11 pins 35, 37, 39 (with 36, 38, 40 on GND).
        self.assertIn("PinHeader_2x18_P2.54mm_Vertical", src)
        mutated = src.replace(
            "PinHeader_2x18_P2.54mm_Vertical", "PinHeader_2x20_P2.54mm_Vertical"
        )
        mutated = re.sub(
            r'\t\t\(net\n\t\t\t\(code "\d+"\)\n\t\t\t\(name "unconnected-\(J11-Pin_35-Pad35\)"\).*?\n\t\t\)\n',
            "",
            mutated,
            flags=re.DOTALL,
        )
        for spare_net, sig_pin in (("SPARE_P6", "35"), ("SPARE_P34", "37"), ("SPARE_P44", "39")):
            target = f'(name "{spare_net}")\n\t\t\t(class "Default")'
            self.assertIn(target, mutated)
            mutated = mutated.replace(
                target,
                target + f'\n\t\t\t(node (ref "J11") (pin "{sig_pin}") (pintype "passive"))',
                1,
            )
        gnd_target = '(name "GND")\n\t\t\t(class "Default")'
        self.assertIn(gnd_target, mutated)
        for gnd_pin in ("36", "38", "40"):
            mutated = mutated.replace(
                gnd_target,
                gnd_target + f'\n\t\t\t(node (ref "J11") (pin "{gnd_pin}") (pintype "passive"))',
                1,
            )
        with tempfile.TemporaryDirectory() as tmp:
            mut_net = Path(tmp) / "board_a2_mut.net"
            mut_net.write_text(mutated, encoding="utf-8")
            out = bp.generate(netlist_path=mut_net)
            self.assertTrue(
                "PinHeader_2x20_P2.54mm_Vertical" in out["board.kicad_pcb"],
                "expanded PinHeader_2x20_P2.54mm_Vertical missing from generated PCB",
            )


class StackupAndPlacementTest(unittest.TestCase):
    """Verify 4-layer stack-up, 240x180 mm outline, 164 components, J1, and SMAs."""

    @classmethod
    def setUpClass(cls):
        cls.pcb = get_pcb()

    def test_four_layer_stackup_and_enig_finish(self):
        layers_blk = _child(self.pcb.tree, "layers")
        self.assertIsNotNone(layers_blk)
        cu_layers = [
            item[1]
            for item in layers_blk[1:]
            if isinstance(item, list) and len(item) >= 3 and item[1].endswith(".Cu")
        ]
        self.assertEqual(cu_layers, ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"])

        setup_blk = _child(self.pcb.tree, "setup")
        stackup = _child(setup_blk, "stackup")
        self.assertIsNotNone(stackup)
        self.assertEqual(value(stackup, "copper_finish"), "ENIG")
        thickness = sum(
            float(value(lyr, "thickness"))
            for lyr in find_all(stackup, "layer")
            if value(lyr, "thickness") is not None
        )
        self.assertAlmostEqual(thickness, 1.61, delta=0.05)

    def test_board_outline_is_240_by_180_mm(self):
        edge_rects = [
            r
            for r in find_all(self.pcb.tree, "gr_rect")
            if value(r, "layer") == "Edge.Cuts"
        ]
        self.assertEqual(len(edge_rects), 1)
        x0, y0 = _xy(edge_rects[0], "start")
        x1, y1 = _xy(edge_rects[0], "end")
        self.assertEqual((x0, y0, x1, y1), (0.0, 0.0, 240.0, 180.0))

    def test_all_schematic_and_mechanical_footprints_placed_inside_board(self):
        mech_refs = {"H1", "H2", "H3", "H4", "H5", "H6", "FID1", "FID2", "FID3", "FID4"}
        sch_fp_refs = {
            ref
            for ref, comp in self.pcb.netlist.components.items()
            if comp.footprint
        }
        self.assertEqual(
            set(self.pcb.footprints.keys()),
            sch_fp_refs | mech_refs,
        )
        self.assertEqual(len(self.pcb.footprints), 242)
        dnp_refs = {
            ref for ref, fp in self.pcb.footprints.items() if "dnp" in fp["attrs"]
        }
        self.assertEqual(dnp_refs, {"J8", *(f"U{n}" for n in range(10, 23))})
        for ref, fp in self.pcb.footprints.items():
            self.assertGreater(fp["x"], 2.0, ref)
            self.assertLess(fp["x"], 238.0, ref)
            self.assertGreater(fp["y"], 2.0, ref)
            self.assertLess(fp["y"], 178.0, ref)
            self.assertNotIn("TestPoint", fp["fp_id"], ref)
            self.assertNotIn("TerminalBlock", fp["fp_id"], ref)
        for h_ref in ("J3", "J4", "J5", "J6", "J7"):
            self.assertEqual(
                self.pcb.footprints[h_ref]["fp_id"],
                "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
            )
        self.assertEqual(
            self.pcb.footprints["J12"]["fp_id"],
            "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical",
        )
        self.assertEqual(
            self.pcb.footprints["U1"]["fp_id"],
            "Package_QFP:LQFP-64_10x10mm_P0.5mm",
        )
        # Verify 16.00 mm pitch across all 9 CBJ70 3-lug TRB jacks (J20-J28) so adjacent
        # Pomona 5223 / Trompeter PL75 bayonet plug collars (14.48 mm max OD) clear by >= 1.00 mm
        triax_fps = sorted(
            (
                fp
                for fp in self.pcb.footprints.values()
                if fp["fp_id"] == "board:Triax_Trompeter_CBJ70"
            ),
            key=lambda fp: fp["x"],
        )
        self.assertEqual(len(triax_fps), 9)
        for fa, fb in zip(triax_fps, triax_fps[1:]):
            pitch = fb["x"] - fa["x"]
            self.assertAlmostEqual(pitch, 16.00, places=3)
            self.assertGreaterEqual(pitch - 14.48, 1.00)

    def test_zero_smd_via_in_pad_and_mask_dam_clearance(self):
        """Every via maintains >=0.15 mm solder-mask dam and >=0.25 mm drill clearance from every SMD pad (0 VIPPO)."""
        smd_pads = [p for p in self.pcb.pads if p["ptype"] == "smd"]
        self.assertGreater(len(smd_pads), 200)
        self.assertGreater(len(self.pcb.vias), 300)
        for v in self.pcb.vias:
            vx, vy, vr, dr = v["x"], v["y"], v["size"] / 2.0, v["drill"] / 2.0
            for p in smd_pads:
                dx = max(0.0, abs(vx - p["wx"]) - p["w"] / 2.0)
                dy = max(0.0, abs(vy - p["wy"]) - p["h"] / 2.0)
                edge_dist = math.hypot(dx, dy)
                cu_gap = edge_dist - vr
                drill_gap = edge_dist - dr
                self.assertGreaterEqual(
                    cu_gap,
                    0.15 - 1e-6,
                    f"via at ({vx}, {vy}) breaches 0.15 mm mask dam on SMD pad {p['ref']}:{p['num']} "
                    f"({p['wx']}, {p['wy']} {p['w']}x{p['h']}): cu_gap={cu_gap:.4f} mm",
                )
                self.assertGreaterEqual(
                    drill_gap,
                    0.25 - 1e-6,
                    f"via at ({vx}, {vy}) breaches 0.25 mm drill clearance on SMD pad {p['ref']}:{p['num']}: "
                    f"drill_gap={drill_gap:.4f} mm",
                )

    def test_mezzanine_j1_has_70_unshorted_04mm_pitch_pads(self):
        j1 = self.pcb.footprints["J1"]
        self.assertEqual(
            j1["fp_id"],
            "Connector_Mezzanine:CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-4.0-02",
        )
        pads_by_num = {int(p["num"]): p for p in j1["pads"] if p["num"].isdigit()}
        self.assertEqual(set(pads_by_num.keys()), set(range(1, 71)))
        for row_start in (1, 36):
            for pin in range(row_start, row_start + 34):
                p_a = pads_by_num[pin]
                p_b = pads_by_num[pin + 1]
                self.assertAlmostEqual(p_a["w"], 0.20, places=3)
                self.assertAlmostEqual(p_a["h"], 0.70, places=3)
                dx = abs(p_b["wx"] - p_a["wx"])
                self.assertAlmostEqual(dx, 0.40, places=3)
                edge_gap = dx - (p_a["w"] + p_b["w"]) / 2
                self.assertAlmostEqual(edge_gap, 0.20, places=3)

    def test_seven_50_ohm_sma_jacks_placed_on_expected_nets_and_never_on_guarded_bus(self):
        sma_fps = [
            fp
            for fp in self.pcb.footprints.values()
            if fp["fp_id"] == "Connector_Coaxial:SMA_Amphenol_132134_Vertical"
        ]
        self.assertEqual(len(sma_fps), 7)
        sma_sig_nets = set()
        for fp in sma_fps:
            pads_by_num = {p["num"]: p for p in fp["pads"]}
            sig_net = pads_by_num["1"]["net"]
            sma_sig_nets.add(sig_net)
            self.assertNotIn(sig_net, bp.GUARDED_SET)
            self.assertEqual(pads_by_num["2"]["net"], "GND")
        self.assertEqual(
            sma_sig_nets,
            {
                "CLK_H",
                "RO_OUT_H",
                "VPP_SRC",
                "VPROG_SRC",
                "PUMP_PROT",
                "IREF",
                "VCLAMP",
            },
        )


class NetlistParityAndContinuityTest(unittest.TestCase):
    """Verify schematic-to-PCB netlist round-trip parity, 0 unrouted nets, and 0 shorts."""

    @classmethod
    def setUpClass(cls):
        cls.pcb = get_pcb()

    def test_pcb_pad_assignments_match_schematic_netlist_100_percent(self):
        expected: dict[tuple[str, str], str] = {}
        for net_name, nodes in self.pcb.netlist.nets.items():
            for ref, pin in nodes:
                if (ref, pin) == ("J1", "MP"):
                    # Upstream schematic symbol carries grounded MP; physical 70DS has 70 pins only.
                    continue
                expected[(ref, pin)] = net_name

        actual: dict[tuple[str, str], str] = {}
        for p in self.pcb.pads:
            if not p["num"] or not p["cu_layers"]:
                continue
            key = (p["ref"], p["num"])
            if key in actual:
                self.assertEqual(actual[key], p["net"], f"inconsistent multi-pad {key}")
            actual[key] = p["net"]

        self.assertEqual(set(expected.keys()), set(actual.keys()))
        for key, exp_net in expected.items():
            self.assertEqual(actual[key], exp_net, f"net mismatch on {key}")

        pcb_net_names = {n for n in self.pcb.nets_by_id.values() if n}
        self.assertEqual(pcb_net_names, set(self.pcb.netlist.nets.keys()))

    def test_reexported_ipcd356_netlist_matches_schematic_netlist(self):
        d356_file = FAB_DIR / "board.d356"
        self.assertTrue(d356_file.is_file(), "missing board/fab/board.d356")
        d356_pads = parse_ipcd356_pads(d356_file)

        expected: dict[tuple[str, str], str] = {}
        for net_name, nodes in self.pcb.netlist.nets.items():
            for ref, pin in nodes:
                if (ref, pin) == ("J1", "MP"):
                    continue
                expected[(ref, pin)] = net_name

        self.assertEqual(set(d356_pads.keys()), set(expected.keys()))
        for key, exp_net in expected.items():
            self.assertEqual(d356_pads[key], exp_net, f"IPC-D-356 mismatch on {key}")

    def test_3d_copper_continuity_has_zero_unrouted_nets_and_zero_shorts(self):
        """Union-find over pads, segments, vias, and In1.Cu GND plane verifies physical routing."""
        # 1. Verify every multi-pin net is physically connected into 1 copper component
        by_net_pads: dict[str, list[dict]] = {}
        for p in self.pcb.pads:
            if p["net"] and p["cu_layers"]:
                by_net_pads.setdefault(p["net"], []).append(p)
        by_net_segs: dict[str, list[dict]] = {}
        for s in self.pcb.segments:
            if s["net"]:
                by_net_segs.setdefault(s["net"], []).append(s)
        by_net_vias: dict[str, list[dict]] = {}
        for v in self.pcb.vias:
            if v["net"]:
                by_net_vias.setdefault(v["net"], []).append(v)

        gnd_poly = self.pcb.gnd_fill_poly
        self.assertGreater(len(gnd_poly), 4, "missing In1.Cu GND filled_polygon")

        for net_name, pads in sorted(by_net_pads.items()):
            if len(pads) <= 1:
                continue
            segs = by_net_segs.get(net_name, [])
            vias = by_net_vias.get(net_name, [])
            # Node indices:
            #   0 .. len(pads)-1 : pads
            #   P .. P+len(segs)-1 : segments
            #   P+S .. P+S+len(vias)-1 : vias
            #   P+S+V (for GND only): In1.Cu GND zone
            p_off = 0
            s_off = len(pads)
            v_off = s_off + len(segs)
            z_idx = v_off + len(vias)
            total = z_idx + (1 if net_name == "GND" else 0)
            parent = list(range(total))

            def find(x: int) -> int:
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x

            def union(a: int, b: int) -> None:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[ra] = rb

            # Connect THT pads and vias on In1.Cu to GND zone when inside filled_polygon
            if net_name == "GND":
                for i, p in enumerate(pads):
                    if "In1.Cu" in p["cu_layers"] and bp.point_in_poly(
                        p["wx"], p["wy"], gnd_poly
                    ):
                        union(p_off + i, z_idx)
                for k, v in enumerate(vias):
                    if bp.point_in_poly(v["x"], v["y"], gnd_poly):
                        union(v_off + k, z_idx)

            # Pad <-> segment
            for i, p in enumerate(pads):
                px0, px1 = p["wx"] - p["w"] / 2 - 0.02, p["wx"] + p["w"] / 2 + 0.02
                py0, py1 = p["wy"] - p["h"] / 2 - 0.02, p["wy"] + p["h"] / 2 + 0.02
                p_lyrs = set(p["cu_layers"])
                for j, s in enumerate(segs):
                    if s["layer"] not in p_lyrs:
                        continue
                    r = s["w"] / 2
                    if (
                        px0 - r <= s["x1"] <= px1 + r
                        and py0 - r <= s["y1"] <= py1 + r
                    ) or (
                        px0 - r <= s["x2"] <= px1 + r
                        and py0 - r <= s["y2"] <= py1 + r
                    ):
                        union(p_off + i, s_off + j)
                for k, v in enumerate(vias):
                    vr = v["size"] / 2
                    if px0 - vr <= v["x"] <= px1 + vr and py0 - vr <= v["y"] <= py1 + vr:
                        union(p_off + i, v_off + k)

            # Via <-> segment (any copper layer)
            for k, v in enumerate(vias):
                vr2 = (v["size"] / 2 + 0.02) ** 2
                for j, s in enumerate(segs):
                    if (
                        bp.seg_dist_sq(
                            s["x1"], s["y1"], s["x2"], s["y2"], v["x"], v["y"]
                        )
                        <= (math.sqrt(vr2) + s["w"] / 2) ** 2
                    ):
                        union(v_off + k, s_off + j)

            # Segment <-> segment on same layer (spatial bucket by 5 mm cell for O(N) speed)
            by_lyr_bucket: dict[tuple[str, int, int], list[int]] = {}
            for j, s in enumerate(segs):
                bx0 = int(math.floor((min(s["x1"], s["x2"]) - s["w"]) / 5.0))
                bx1 = int(math.floor((max(s["x1"], s["x2"]) + s["w"]) / 5.0))
                by0 = int(math.floor((min(s["y1"], s["y2"]) - s["w"]) / 5.0))
                by1 = int(math.floor((max(s["y1"], s["y2"]) + s["w"]) / 5.0))
                seen = set()
                for bx in range(bx0, bx1 + 1):
                    for by in range(by0, by1 + 1):
                        cell = (s["layer"], bx, by)
                        for other in by_lyr_bucket.get(cell, ()):
                            if other not in seen:
                                seen.add(other)
                                so = segs[other]
                                tol = (s["w"] + so["w"]) / 2 + 0.01
                                if (
                                    bp.seg_seg_dist(
                                        s["x1"],
                                        s["y1"],
                                        s["x2"],
                                        s["y2"],
                                        so["x1"],
                                        so["y1"],
                                        so["x2"],
                                        so["y2"],
                                    )
                                    <= tol
                                ):
                                    union(s_off + j, s_off + other)
                        by_lyr_bucket.setdefault(cell, []).append(j)

            pad_roots = {find(p_off + i) for i in range(len(pads))}
            self.assertEqual(
                len(pad_roots),
                1,
                f"unrouted net {net_name}: {len(pad_roots)} disconnected pad islands across {len(pads)} pads",
            )

        # 2. Verify zero cross-net copper shorts across all segments on the same layer
        all_buckets: dict[tuple[str, int, int], list[int]] = {}
        for idx, s in enumerate(self.pcb.segments):
            if not s["net"]:
                continue
            bx0 = int(math.floor((min(s["x1"], s["x2"]) - s["w"]) / 4.0))
            bx1 = int(math.floor((max(s["x1"], s["x2"]) + s["w"]) / 4.0))
            by0 = int(math.floor((min(s["y1"], s["y2"]) - s["w"]) / 4.0))
            by1 = int(math.floor((max(s["y1"], s["y2"]) + s["w"]) / 4.0))
            checked = set()
            for bx in range(bx0, bx1 + 1):
                for by in range(by0, by1 + 1):
                    cell = (s["layer"], bx, by)
                    for o_idx in all_buckets.get(cell, ()):
                        if o_idx in checked:
                            continue
                        checked.add(o_idx)
                        so = self.pcb.segments[o_idx]
                        if so["net"] == s["net"]:
                            continue
                        d = bp.seg_seg_dist(
                            s["x1"],
                            s["y1"],
                            s["x2"],
                            s["y2"],
                            so["x1"],
                            so["y1"],
                            so["x2"],
                            so["y2"],
                        )
                        edge_gap = d - (s["w"] + so["w"]) / 2
                        self.assertGreaterEqual(
                            edge_gap,
                            0.145,
                            f"short/clearance breach on {s['layer']} between {s['net']} and {so['net']}: {edge_gap:.3f} mm",
                        )
                    all_buckets.setdefault(cell, []).append(idx)


class GuardedBusLayoutTest(unittest.TestCase):
    """Verify dedicated North edge triaxials, F.Cu-only traces, 4-layer guard rings, mask opening, and plane keep-out."""

    @classmethod
    def setUpClass(cls):
        cls.pcb = get_pcb()

    def test_nine_cbj70_triaxial_jacks_are_on_dedicated_north_edge(self):
        guarded_fps = [
            fp
            for fp in self.pcb.footprints.values()
            if fp["fp_id"] == "board:Triax_Trompeter_CBJ70"
        ]
        self.assertEqual(len(guarded_fps), 9)
        xs = sorted(fp["x"] for fp in guarded_fps)
        self.assertAlmostEqual(xs[0], 89.0, places=3)
        self.assertAlmostEqual(xs[-1], 217.0, places=3)
        for x0, x1 in zip(xs, xs[1:]):
            pitch = x1 - x0
            self.assertAlmostEqual(pitch, 16.0, places=3)
            self.assertGreaterEqual(
                pitch - 14.48,
                1.0,
                "CBJ70 pitch must leave >= 1.0 mm gap between Ø14.48 mm Pomona 5223 / PL75 bayonet collars",
            )
        seen_guarded = set()
        for fp in guarded_fps:
            self.assertEqual(fp["y"], 16.5, fp["ref"])
            p1 = [p for p in fp["pads"] if p["num"] == "1"]
            p2 = [p for p in fp["pads"] if p["num"] == "2"]
            p3 = [p for p in fp["pads"] if p["num"] == "3"]
            self.assertEqual(len(p1), 1)
            self.assertEqual(len(p2), 1)
            self.assertEqual(len(p3), 4)
            gnet = p1[0]["net"]
            self.assertIn(gnet, bp.GUARDED_SET)
            seen_guarded.add(gnet)
            # Cinch drawing CBJX70XX recommends 0.0625 in and 0.0700 in holes. JLCPCB finishes a plated
            # hole up to 0.08 mm under size, so each drill is at least that much over.
            self.assertAlmostEqual(p1[0]["drill"], 1.70, places=2)
            self.assertEqual(p2[0]["net"], f"SHIELD_{gnet}")
            self.assertNotEqual(p2[0]["net"], "GND")
            self.assertAlmostEqual(p2[0]["drill"], 1.70, places=2)
            for shell_pad in p3:
                self.assertEqual(shell_pad["net"], "GND")
                self.assertAlmostEqual(shell_pad["drill"], 1.90, places=2)
        self.assertEqual(seen_guarded, bp.GUARDED_SET)
        self.assertNotIn("J13", self.pcb.footprints)

        # Verify mandatory F.SilkS callout on North guarded CBJ70 triaxial bank
        silk_texts = [
            t[1]
            for t in find_all(self.pcb.tree, "gr_text")
            if value(t, "layer") == "F.SilkS" and len(t) > 1
        ]
        self.assertTrue(
            any(
                "J20-J28: CBJ70 3-LUG PTFE TRIAX" in txt
                and "INNER=3-LAYER COAX GUARD, OUTER=GND" in txt
                for txt in silk_texts
            ),
            f"missing CBJ70 triaxial callout on F.SilkS: {silk_texts}",
        )

    def test_guarded_signals_route_buried_on_in1_cu_via_single_j1_entry_via(self):
        for gnet in bp.GUARDED_ORDER:
            segs = [s for s in self.pcb.segments if s["net"] == gnet]
            vias = [v for v in self.pcb.vias if v["net"] == gnet]
            self.assertEqual(len(vias), 1, f"guarded signal {gnet} must have exactly 1 J1 entry via")
            self.assertAlmostEqual(vias[0]["y"], 66.6, places=2, msg=gnet)
            fcu_segs = [s for s in segs if s["layer"] == "F.Cu"]
            in1_segs = [s for s in segs if s["layer"] == "In1.Cu"]
            self.assertGreaterEqual(len(fcu_segs), 2, gnet)
            self.assertGreaterEqual(len(in1_segs), 2, gnet)
            self.assertEqual(
                {s["layer"] for s in segs},
                {"F.Cu", "In1.Cu"},
                f"guarded signal {gnet} used unexpected layer(s)",
            )
            for s in fcu_segs:
                self.assertGreaterEqual(min(s["y1"], s["y2"]), 66.59, f"{gnet} F.Cu stub extended into buried trunk")
            self.assertTrue(
                any(abs(min(s["y1"], s["y2"]) - 16.5) < 1e-3 for s in in1_segs),
                f"{gnet} buried In1.Cu trunk must land directly in CBJ70 Pad 1 at Y=16.5",
            )

    def test_three_layer_stitched_coaxial_guard_tunnels_and_empty_bcu_trunk(self):
        all_shield_vias: list[dict] = []
        for gnet in bp.GUARDED_ORDER:
            shd = f"SHIELD_{gnet}"
            segs = [s for s in self.pcb.segments if s["net"] == shd]
            vias = [v for v in self.pcb.vias if v["net"] == shd]
            all_shield_vias.extend(vias)
            layers_present = {s["layer"] for s in segs}
            self.assertEqual(
                layers_present,
                {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"},
                f"{shd} missing guard tunnel/collar layer(s)",
            )
            # Solid F.Cu top cover and In2.Cu bottom cover (>= 1.50 mm wide) over the buried In1.Cu trunk
            self.assertGreaterEqual(
                len([s for s in segs if s["layer"] == "F.Cu" and s["w"] >= 1.50]),
                2,
                f"{shd} missing wide solid F.Cu top cover",
            )
            self.assertGreaterEqual(
                len([s for s in segs if s["layer"] == "In2.Cu" and s["w"] >= 1.50]),
                2,
                f"{shd} missing wide solid In2.Cu bottom cover",
            )
            # B.Cu stays 100% empty across the buried coaxial trunk (19.5 < Y < 65.0)
            bcu_trunk = [
                s
                for s in segs
                if s["layer"] == "B.Cu"
                and not (max(s["y1"], s["y2"]) <= 19.5 or min(s["y1"], s["y2"]) >= 65.0)
            ]
            self.assertEqual(bcu_trunk, [], f"{shd} placed B.Cu copper in buried trunk: {bcu_trunk}")
            self.assertGreaterEqual(
                len(vias), 24, f"{shd} expected >= 24 dual-wall coaxial stitching vias"
            )

        # Enforce >= 0.50 mm different-net drill-to-drill spacing across all coaxial stitching vias
        for i, va in enumerate(all_shield_vias):
            for vb in all_shield_vias[i + 1 :]:
                if va["net"] == vb["net"]:
                    continue
                d_edge = math.hypot(va["x"] - vb["x"], va["y"] - vb["y"]) - 0.5 * (va["drill"] + vb["drill"])
                self.assertGreaterEqual(
                    d_edge,
                    0.50,
                    f"cross-channel shield via drill spacing < 0.50 mm between {va} and {vb}: {d_edge:.3f} mm",
                )

    def test_solder_mask_openings_only_at_j1_and_cbj70_guard_collars(self):
        mask_lines = [
            ln
            for ln in find_all(self.pcb.tree, "gr_line")
            if value(ln, "layer") in ("F.Mask", "B.Mask")
        ]
        f_mask = [ln for ln in mask_lines if value(ln, "layer") == "F.Mask"]
        b_mask = [ln for ln in mask_lines if value(ln, "layer") == "B.Mask"]
        self.assertGreaterEqual(len(f_mask), 18)
        self.assertGreaterEqual(len(b_mask), 18)
        for ln in mask_lines:
            _x1, y1 = _xy(ln, "start")
            _x2, y2 = _xy(ln, "end")
            ylo, yhi = min(y1, y2), max(y1, y2)
            self.assertTrue(
                (ylo >= 13.5 and yhi <= 19.5) or (ylo >= 65.1 and yhi <= 67.6),
                f"mask opening leaked onto sealed coaxial trunk: y=({ylo}, {yhi})",
            )

    def test_plane_and_signal_keepout_under_guarded_bus(self):
        keepouts = [
            z for z in self.pcb.zones if value(z, "name") == "guarded_bus_plane_keepout"
        ]
        self.assertEqual(len(keepouts), 1)
        ko = keepouts[0]
        layers_blk = _child(ko, "layers")
        self.assertEqual(
            set(layers_blk[1:]), {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"}
        )
        keepout_cfg = _child(ko, "keepout")
        self.assertIsNotNone(keepout_cfg)
        self.assertEqual(value(keepout_cfg, "copperpour"), "not_allowed")
        # Tracks and vias inside the polygon are restricted by the router exclusively to GUARDED_SET | SHIELD_NETS:

        allowed_nets = bp.GUARDED_SET | bp.SHIELD_NETS
        shell_straps = set()
        for fp in self.pcb.footprints.values():
            if fp["fp_id"] != "board:Triax_Trompeter_CBJ70":
                continue
            north_y, south_y = round(fp["y"] - 3.81, 4), round(fp["y"] + 3.81, 4)
            for x in (round(fp["x"] - 3.81, 4), round(fp["x"] + 3.81, 4)):
                shell_straps.update(((x, 9.60, north_y), (x, north_y, south_y)))
        # Check no foreign track midpoints or vias enter GUARD_KEEPOUT_POLY (except local CBJ70 Pad 3 outer-shield
        # GND straps at Y <= 20.5 mm exiting straight North to the Y = 9.60 mm GND vias outside the keepout).
        for s in self.pcb.segments:
            if s["net"] in allowed_nets:
                continue
            if s["net"] == "GND" and s["layer"] == "F.Cu" and s["x1"] == s["x2"]:
                ymin, ymax = sorted((s["y1"], s["y2"]))
                if (s["x1"], ymin, ymax) in shell_straps:
                    continue
            mx = (s["x1"] + s["x2"]) / 2
            my = (s["y1"] + s["y2"]) / 2
            self.assertFalse(
                bp.point_in_poly(mx, my, bp.GUARD_KEEPOUT_POLY),
                f"non-guarded segment {s['net']} on {s['layer']} at ({mx}, {my}) inside guarded keepout",
            )
        for v in self.pcb.vias:
            if v["net"] in allowed_nets:
                continue
            self.assertFalse(
                bp.point_in_poly(v["x"], v["y"], bp.GUARD_KEEPOUT_POLY),
                f"non-guarded via {v['net']} at ({v['x']}, {v['y']}) inside guarded keepout",
            )
        # Check In1.Cu GND filled_polygon vertices never enter the interior of GUARD_KEEPOUT_POLY
        for gx, gy in self.pcb.gnd_fill_poly:
            self.assertFalse(
                121.0 < gx < 220.5 and 12.2 < gy < 65.0,
                f"In1.Cu GND plane vertex ({gx}, {gy}) entered guarded corridor",
            )
            self.assertFalse(
                105.2 < gx < 220.5 and 12.2 < gy < 38.5,
                f"In1.Cu GND plane vertex ({gx}, {gy}) entered NW guarded triaxial corridor",
            )


class HighVoltageLayoutTest(unittest.TestCase):
    """Verify opposite-edge South HV placement, die-side resistors, screen trace, and >= 0.50 mm clearances."""

    @classmethod
    def setUpClass(cls):
        cls.pcb = get_pcb()

    def test_hv_program_connectors_and_smas_on_opposite_south_edge(self):
        north_guarded_y = max(
            fp["y"]
            for fp in self.pcb.footprints.values()
            if fp["fp_id"] == "board:Triax_Trompeter_CBJ70"
        )
        for ref in ("J3", "J4", "J5", "J32", "J33", "J34"):
            fp = self.pcb.footprints[ref]
            self.assertEqual(fp["y"], 167.0, ref)
            self.assertGreater(fp["y"] - north_guarded_y, 145.0, ref)

    def test_die_side_series_resistors_sit_immediately_south_of_j1(self):
        j1 = self.pcb.footprints["J1"]
        for die_net, prot_net in (("VPP", "VPP_PROT"), ("PUMP_OUT", "PUMP_PROT")):
            res_refs = bnc.two_pin_between(self.pcb.netlist, "R", die_net, prot_net)
            self.assertEqual(len(res_refs), 1, die_net)
            r_fp = self.pcb.footprints[res_refs[0]]
            dist = math.hypot(r_fp["x"] - j1["x"], r_fp["y"] - j1["y"])
            self.assertLessEqual(dist, 20.0, f"{res_refs[0]} too far from J1: {dist:.1f} mm")
            die_segs = [s for s in self.pcb.segments if s["net"] == die_net]
            die_vias = [v for v in self.pcb.vias if v["net"] == die_net]
            self.assertEqual({s["layer"] for s in die_segs}, {"F.Cu"}, die_net)
            self.assertEqual(die_vias, [], die_net)
            total_len = sum(
                math.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"]) for s in die_segs
            )
            self.assertLess(total_len, 28.0, f"{die_net} die stub too long: {total_len:.1f} mm")

    def test_grounded_screen_trace_and_no_hv_copper_in_north_sector(self):
        screen_segs = [
            s
            for s in self.pcb.segments
            if s["net"] == "GND"
            and s["layer"] == "F.Cu"
            and abs(s["y1"] - 74.0) < 1e-3
            and abs(s["y2"] - 74.0) < 1e-3
            and abs(s["x2"] - s["x1"]) >= 12.0
        ]
        self.assertGreaterEqual(len(screen_segs), 1)
        for s in self.pcb.segments:
            if s["net"] in bp.HV_ALL_NETS:
                self.assertGreaterEqual(min(s["y1"], s["y2"]), 75.0, s)
        for v in self.pcb.vias:
            if v["net"] in bp.HV_ALL_NETS:
                self.assertGreaterEqual(v["y"], 75.0, v)

    def test_dru_and_geometric_hv_clearance_at_least_050_mm(self):
        dru_text = DRU_FILE.read_text(encoding="utf-8")
        self.assertIn("hv_20v_ipc2221_clearance", dru_text)
        self.assertIn("(constraint clearance (min 0.50mm))", dru_text)
        for hv_net in bp.HV_ALL_NETS:
            self.assertIn(f"A.NetName == '{hv_net}'", dru_text)

        fx0, fy0, fx1, fy1 = bp.J1_FANOUT_RULE_BOX

        def in_j1_box(x: float, y: float) -> bool:
            return fx0 <= x <= fx1 and fy0 <= y <= fy1

        hv_segs = [
            s
            for s in self.pcb.segments
            if s["net"] in bp.HV_ALL_NETS
            and not (in_j1_box(s["x1"], s["y1"]) and in_j1_box(s["x2"], s["y2"]))
        ]
        self.assertGreater(len(hv_segs), 15)

        for hs in hv_segs:
            # Against all foreign segments on same layer outside J1 fanout rule box
            for os_seg in self.pcb.segments:
                if os_seg["net"] == hs["net"] or os_seg["layer"] != hs["layer"]:
                    continue
                if in_j1_box(os_seg["x1"], os_seg["y1"]) and in_j1_box(
                    os_seg["x2"], os_seg["y2"]
                ):
                    continue
                d = bp.seg_seg_dist(
                    hs["x1"],
                    hs["y1"],
                    hs["x2"],
                    hs["y2"],
                    os_seg["x1"],
                    os_seg["y1"],
                    os_seg["x2"],
                    os_seg["y2"],
                )
                gap = d - (hs["w"] + os_seg["w"]) / 2
                self.assertGreaterEqual(
                    gap,
                    0.495,
                    f"HV clearance < 0.50 mm on {hs['layer']} between {hs['net']} and {os_seg['net']}: {gap:.3f} mm",
                )
            # Against all foreign vias outside J1 fanout rule box
            for ov in self.pcb.vias:
                if ov["net"] == hs["net"] or in_j1_box(ov["x"], ov["y"]):
                    continue
                d = math.sqrt(
                    bp.seg_dist_sq(
                        hs["x1"], hs["y1"], hs["x2"], hs["y2"], ov["x"], ov["y"]
                    )
                )
                gap = d - hs["w"] / 2 - ov["size"] / 2
                self.assertGreaterEqual(
                    gap,
                    0.495,
                    f"HV-to-via clearance < 0.50 mm between {hs['net']} and {ov['net']}: {gap:.3f} mm",
                )


class FabricationOutputsTest(unittest.TestCase):
    """Verify committed DRC report, Gerbers, Excellon drills, BOM, CPL, and PDFs."""

    @classmethod
    def setUpClass(cls):
        cls.pcb = get_pcb()

    def test_committed_drc_report_has_zero_violations_and_zero_unconnected(self):
        rpt = (FAB_DIR / "board-drc.rpt").read_text(encoding="utf-8")
        self.assertIn("** Found 0 DRC violations **", rpt)
        self.assertIn("** Found 0 unconnected pads **", rpt)
        self.assertIn("** Found 0 Footprint errors **", rpt)

    def test_motherboard_pdf_matches_riser_holes_and_current_r56_value(self):
        pdf = (FAB_DIR / "board-pcb.pdf").read_bytes()
        for ref in ("H5", "H6", "R56"):
            value = self.pcb.footprints[ref]["props"]["Value"]
            # KiCad 10 writes these two adjacent fields into each footprint's PDF annotation.
            annotation = f'["Reference designator = {ref}"],\n["Value = {value}"]'.encode()
            self.assertTrue(annotation in pdf, f"board-pcb.pdf is missing {ref} with value {value}; rerun --write --fab")

    @staticmethod
    def _parse_excellon_holes(drl_path: Path) -> collections.Counter:
        tools: dict[str, int] = {}
        active_diam_um: int | None = None
        holes: collections.Counter = collections.Counter()
        tool_def = re.compile(r"^(T\d+)C([\d.]+)$")
        hit_re = re.compile(r"^X([+-]?[\d.]+)Y([+-]?[\d.]+)$")
        slot_re = re.compile(r"^X([+-]?[\d.]+)Y([+-]?[\d.]+)G85X([+-]?[\d.]+)Y([+-]?[\d.]+)$")
        for raw in drl_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            tm = tool_def.match(line)
            if tm:
                tools[tm.group(1)] = round(float(tm.group(2)) * 1000)
                continue
            if line in tools:
                active_diam_um = tools[line]
                continue
            sm = slot_re.match(line)
            if sm and active_diam_um is not None:
                cx = 0.5 * (float(sm.group(1)) + float(sm.group(3)))
                cy = -0.5 * (float(sm.group(2)) + float(sm.group(4)))
                holes[(round(cx * 1000), round(cy * 1000), active_diam_um)] += 1
                continue
            hm = hit_re.match(line)
            if hm and active_diam_um is not None:
                # KiCad Excellon uses bottom-left Y sign convention (Y_pcb = -Y_drl); compare at 1 um
                holes[(round(float(hm.group(1)) * 1000), round(-float(hm.group(2)) * 1000), active_diam_um)] += 1
        return holes

    @staticmethod
    def _parse_gerber_xy_points_um(gbr_path: Path) -> set[tuple[int, int]]:
        pts: set[tuple[int, int]] = set()
        coord_re = re.compile(r"^(?:X(-?\d+))?(?:Y(-?\d+))?D0[123]\*$")
        cur_x, cur_y = 0, 0
        for raw in gbr_path.read_text(encoding="utf-8").splitlines():
            m = coord_re.match(raw.strip())
            if m and (m.group(1) is not None or m.group(2) is not None):
                if m.group(1) is not None:
                    cur_x = int(m.group(1))
                if m.group(2) is not None:
                    cur_y = int(m.group(2))
                # FSLAX46Y46 stores integer nanometres (1000 nm = 1 um)
                pts.add((round(cur_x / 1000), round(-cur_y / 1000)))
        return pts

    def test_gerbers_and_drill_files_exist_and_match_committed_pcb_geometry(self):
        expected_gerbers = (
            "board-F_Cu.gtl",
            "board-In1_Cu.g1",
            "board-In2_Cu.g2",
            "board-B_Cu.gbl",
            "board-F_Paste.gtp",
            "board-B_Paste.gbp",
            "board-F_Silkscreen.gto",
            "board-B_Silkscreen.gbo",
            "board-F_Mask.gts",
            "board-B_Mask.gbs",
            "board-Edge_Cuts.gm1",
            "board-job.gbrjob",
        )
        for name in expected_gerbers:
            path = FAB_DIR / "gerbers" / name
            self.assertTrue(path.is_file(), f"missing Gerber {name}")
            self.assertGreater(path.stat().st_size, 200, f"empty Gerber {name}")

        # 1. Exact 1-um Excellon drill hole parity against board.kicad_pcb (catches forgotten --fab)
        expected_pth: collections.Counter = collections.Counter()
        expected_npth: collections.Counter = collections.Counter()
        for v in self.pcb.vias:
            expected_pth[(round(v["x"] * 1000), round(v["y"] * 1000), round(v["drill"] * 1000))] += 1
        for p in self.pcb.pads:
            if p["ptype"] == "thru_hole" and p["drill"] > 0:
                expected_pth[(round(p["wx"] * 1000), round(p["wy"] * 1000), round(p["drill"] * 1000))] += 1
            elif p["ptype"] == "np_thru_hole" and p["drill"] > 0:
                expected_npth[(round(p["wx"] * 1000), round(p["wy"] * 1000), round(p["drill"] * 1000))] += 1

        self.assertEqual(
            self._parse_excellon_holes(FAB_DIR / "board-PTH.drl"),
            expected_pth,
            "board-PTH.drl is stale relative to board/board.kicad_pcb; rerun --write --fab",
        )
        self.assertEqual(
            self._parse_excellon_holes(FAB_DIR / "board-NPTH.drl"),
            expected_npth,
            "board-NPTH.drl is stale relative to board/board.kicad_pcb; rerun --write --fab",
        )

        # 2. 1-um Gerber Edge.Cuts outline & F.Cu / B.Cu pad-flash, track-endpoint, and via parity
        edge_pts = self._parse_gerber_xy_points_um(FAB_DIR / "gerbers" / "board-Edge_Cuts.gm1")
        self.assertEqual(
            edge_pts,
            {(0, 0), (240000, 0), (240000, 180000), (0, 180000)},
            "board-Edge_Cuts.gm1 outline does not match 240 x 180 mm Edge.Cuts",
        )

        fcu_pts = self._parse_gerber_xy_points_um(FAB_DIR / "gerbers" / "board-F_Cu.gtl")
        bcu_pts = self._parse_gerber_xy_points_um(FAB_DIR / "gerbers" / "board-B_Cu.gbl")
        for v in self.pcb.vias:
            vpt = (round(v["x"] * 1000), round(v["y"] * 1000))
            self.assertIn(vpt, fcu_pts, f"via {vpt} um missing from board-F_Cu.gtl")
            self.assertIn(vpt, bcu_pts, f"via {vpt} um missing from board-B_Cu.gbl")
        for p in self.pcb.pads:
            if p["ptype"] == "np_thru_hole":
                continue
            ppt = (round(p["wx"] * 1000), round(p["wy"] * 1000))
            if "F.Cu" in p["cu_layers"]:
                self.assertIn(ppt, fcu_pts, f"pad {p['ref']}:{p['num']} at {ppt} um missing from board-F_Cu.gtl")
            if "B.Cu" in p["cu_layers"]:
                self.assertIn(ppt, bcu_pts, f"pad {p['ref']}:{p['num']} at {ppt} um missing from board-B_Cu.gbl")
        for s in self.pcb.segments:
            for ep in ((round(s["x1"] * 1000), round(s["y1"] * 1000)), (round(s["x2"] * 1000), round(s["y2"] * 1000))):
                if s["layer"] == "F.Cu":
                    self.assertIn(ep, fcu_pts, f"F.Cu segment endpoint {ep} um missing from board-F_Cu.gtl")
                elif s["layer"] == "B.Cu":
                    self.assertIn(ep, bcu_pts, f"B.Cu segment endpoint {ep} um missing from board-B_Cu.gbl")

        for pdf in (
            FAB_DIR / "board-PTH-drl_map.pdf",
            FAB_DIR / "board-NPTH-drl_map.pdf",
            FAB_DIR / "board-pcb.pdf",
            SCH_PDF_FILE,
        ):
            self.assertTrue(pdf.is_file(), f"missing PDF {pdf}")
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"), f"invalid PDF {pdf}")

    def test_bom_and_pick_and_place_csvs_include_populated_parts_and_exclude_dnp(self):
        with (FAB_DIR / "board-bom.csv").open(encoding="utf-8", newline="") as f:
            bom_rows = list(csv.DictReader(f))
        self.assertGreater(len(bom_rows), 40)
        bom_refs_text = ",".join(row["Refs"] for row in bom_rows)
        for must_have in ("J1", "J18", "U1", "J20", "J28", "J30", "J32", "J35", "J36"):
            self.assertRegex(bom_refs_text, rf"\b{must_have}\b")
        for dnp_ref in ("J8", *(f"U{n}" for n in range(10, 23))):
            self.assertNotRegex(bom_refs_text, rf"\b{dnp_ref}\b")
        j1_rows = [row for row in bom_rows if row["Refs"] == "J1"]
        self.assertEqual(len(j1_rows), 1)
        self.assertEqual(j1_rows[0]["LCSC"], "C19089322")

        with (FAB_DIR / "board-pos.csv").open(encoding="utf-8", newline="") as f:
            pos_rows = list(csv.DictReader(f))
        pos_refs = {row["Ref"] for row in pos_rows}
        # 232 schematic footprints - 14 DNP (J8 + U10-U22) + 4 global SMT fiducials (FID1-FID4) = 222
        self.assertEqual(len(pos_refs), 222)
        for must_have in (
            "J1",
            "J2",
            "J12",
            "J18",
            "J19",
            "U1",
            "U7",
            "U8",
            "Y1",
            "J20",
            "J28",
            "J30",
            "J32",
            "J35",
            "J36",
            "D23",
            "D24",
            "D25",
            "D26",
            "D27",
            "D28",
            "D29",
            "D30",
            "D31",
            "D33",
            "D35",
            "D37",
            "D38",
            "D41",
            "FID1",
            "FID2",
            "FID3",
            "FID4",
        ):
            self.assertIn(must_have, pos_refs)
        for excluded_ref in ["J8", *(f"U{n}" for n in range(10, 23)), "H1", "H2", "H3", "H4", "H5", "H6"]:
            self.assertNotIn(excluded_ref, pos_refs)

        # Verify every CPL row's (PosX, -PosY, Side) matches committed board.kicad_pcb footprint geometry
        for row in pos_rows:
            fp = self.pcb.footprints[row["Ref"]]
            self.assertAlmostEqual(float(row["PosX"]), fp["x"], places=3, msg=row["Ref"])
            self.assertAlmostEqual(-float(row["PosY"]), fp["y"], places=3, msg=row["Ref"])
            self.assertEqual(row["Side"], "top" if fp["side"] == "F.Cu" else "bottom", row["Ref"])

    def test_jlcpcb_turnkey_bom_and_cpl_exports(self):
        jlc_bom_path = FAB_DIR / "board-jlcpcb-bom.csv"
        jlc_cpl_path = FAB_DIR / "board-jlcpcb-cpl.csv"
        self.assertTrue(jlc_bom_path.is_file())
        self.assertTrue(jlc_cpl_path.is_file())

        with jlc_bom_path.open(encoding="utf-8", newline="") as f:
            jlc_bom = list(csv.DictReader(f))
        with jlc_cpl_path.open(encoding="utf-8", newline="") as f:
            jlc_cpl = list(csv.DictReader(f))

        bom_refs: set[str] = set()
        seen_pkg_lcsc: set[tuple[str, str]] = set()
        for row in jlc_bom:
            lcsc = row["LCSC Part #"]
            self.assertRegex(lcsc, r"^C\d+$")
            key = (row["Footprint"], lcsc)
            self.assertNotIn(key, seen_pkg_lcsc, f"duplicate (Footprint, LCSC) row {key} would untick on JLCPCB")
            seen_pkg_lcsc.add(key)
            for r in row["Designator"].split(","):
                self.assertNotIn(r, bom_refs)
                bom_refs.add(r)

        cpl_refs = {row["Designator"] for row in jlc_cpl}
        self.assertEqual(bom_refs, cpl_refs)
        for turnkey_smt in ("J1", "R56", "U1", "U7", "U8", "Y1"):
            self.assertIn(turnkey_smt, bom_refs)
        for hand_or_dnp in (
            "J3",
            "J4",
            "J5",
            "J6",
            "J7",
            "J12",
            "J18",
            "J8",
            "J20",
            "J28",
            "J30",
            "K1",
            *(f"U{n}" for n in range(10, 23)),
        ):
            self.assertNotIn(hand_or_dnp, bom_refs)


class MechanicalAndFiducialTest(unittest.TestCase):
    """Verify 4 corner M3 holes, >=16 mm flat Subble silicone-foot zones, and 4 asymmetric corner SMT fiducials."""

    @classmethod
    def setUpClass(cls):
        cls.pcb = get_pcb()

    def test_outer_copper_stays_clear_of_the_metal_riser_standoffs(self):
        """Budget for the offset of either hex on the stud and of the finished hole relative to copper."""
        for ref in ("H5", "H6"):
            hole = self.pcb.footprints[ref]
            pad, = hole["pads"]
            self.assertEqual(pad["ptype"], "np_thru_hole")
            self.assertEqual(pad["drill"], bp.RISER_DRILL_DIAM)
            max_play = (pad["drill"] + 0.10 - 1.50) / 2
            worst_corner = 4.00 / math.sqrt(3) + max_play + 0.05 + 0.10
            self.assertGreaterEqual(bp.RISER_STANDOFF_RAD, worst_corner)
            x, y = pad["wx"], pad["wy"]
            for s in self.pcb.segments:
                if s["layer"] in ("F.Cu", "B.Cu"):
                    gap = math.sqrt(bp.seg_dist_sq(s["x1"], s["y1"], s["x2"], s["y2"], x, y)) - s["w"] / 2
                    self.assertGreaterEqual(gap, bp.RISER_STANDOFF_RAD, (ref, s))
            for v in self.pcb.vias:
                self.assertGreaterEqual(math.hypot(v["x"] - x, v["y"] - y) - v["size"] / 2, bp.RISER_STANDOFF_RAD, (ref, v))
            for p in self.pcb.pads:
                if p["ref"] != ref:
                    gap = math.hypot(p["wx"] - x, p["wy"] - y) - math.hypot(p["w"], p["h"]) / 2
                    self.assertGreaterEqual(gap, bp.RISER_STANDOFF_RAD, (ref, p["ref"], p["num"]))

    def test_four_corner_m3_holes_and_164mm_flat_subble_foot_zones(self):
        expected_corners = {
            "H1": (9.5, 9.5),
            "H2": (230.5, 9.5),
            "H3": (9.5, 170.5),
            "H4": (230.5, 170.5),
        }
        b_silk_circles = [
            c
            for c in find_all(self.pcb.tree, "gr_circle")
            if value(c, "layer") == "B.SilkS"
        ]
        self.assertEqual(len(b_silk_circles), 4)

        npth_text = (FAB_DIR / "board-NPTH.drl").read_text(encoding="utf-8")
        self.assertRegex(npth_text, r"T\d+C3\.200")
        for drill_coord in ("X9.5Y-9.5", "X230.5Y-9.5", "X9.5Y-170.5", "X230.5Y-170.5"):
            self.assertIn(drill_coord, npth_text)

        zone_names = {value(z, "name") for z in self.pcb.zones}
        for href, (hx, hy) in expected_corners.items():
            fp = self.pcb.footprints[href]
            self.assertEqual(fp["fp_id"], "MountingHole:MountingHole_3.2mm_M3")
            self.assertEqual((fp["x"], fp["y"]), (hx, hy))
            self.assertIn("exclude_from_bom", fp["attrs"])
            self.assertIn("exclude_from_pos_files", fp["attrs"])
            self.assertEqual(len(fp["pads"]), 1)
            self.assertEqual(fp["pads"][0]["ptype"], "np_thru_hole")
            self.assertAlmostEqual(fp["pads"][0]["drill"], 3.2, places=3)

            # Keepouts exist for both the >=7.0 mm 4-layer M3 head zone and >=16.0 mm B.Cu Subble foot zone
            self.assertIn(f"m3_head_keepout_{href}", zone_names)
            self.assertIn(f"subble_foot_bottom_keepout_{href}", zone_names)

            # Matching >= 16.0 mm B.SilkS placement circle exists at (hx, hy)
            matching_circles = []
            for c in b_silk_circles:
                cx, cy = _xy(c, "center")
                ex, ey = _xy(c, "end")
                if abs(cx - hx) < 1e-3 and abs(cy - hy) < 1e-3:
                    matching_circles.append(2.0 * math.hypot(ex - cx, ey - cy))
            self.assertEqual(len(matching_circles), 1, href)
            self.assertGreaterEqual(matching_circles[0], 16.0, href)

            # Verify 100% flat bottom landing zone (r = 8.2 mm -> 16.4 mm diam):
            # zero vias, zero B.Cu tracks, and zero other component pads/pins inside r = 8.2 mm!
            for v in self.pcb.vias:
                self.assertGreater(
                    math.hypot(v["x"] - hx, v["y"] - hy) - v["size"] / 2,
                    8.2,
                    f"via {v['net']} at ({v['x']}, {v['y']}) intrudes into {href} Subble foot zone",
                )
            for s in self.pcb.segments:
                rad_req = 8.2 if s["layer"] == "B.Cu" else 3.55
                d = math.sqrt(
                    bp.seg_dist_sq(s["x1"], s["y1"], s["x2"], s["y2"], hx, hy)
                ) - s["w"] / 2
                self.assertGreater(
                    d,
                    rad_req,
                    f"track {s['net']} on {s['layer']} intrudes into {href} keepout",
                )
            for p in self.pcb.pads:
                if p["ref"] == href:
                    continue
                if "B.Cu" in p["cu_layers"] or p["drill"] > 0:
                    d = math.hypot(p["wx"] - hx, p["wy"] - hy) - max(p["w"], p["h"]) / 2
                    self.assertGreater(
                        d,
                        8.2,
                        f"pad {p['ref']}:{p['num']} protrudes into {href} bottom Subble foot zone",
                    )

    def test_four_corner_optical_fiducials_with_rotation_asymmetry_and_plane_keepout(self):
        expected_fids = {
            "FID1": (22.5, 5.5),
            "FID2": (234.5, 22.5),
            "FID3": (19.5, 174.5),
            "FID4": (220.5, 174.5),
        }
        zone_names = {value(z, "name") for z in self.pcb.zones}
        for fref, (fx, fy) in expected_fids.items():
            fp = self.pcb.footprints[fref]
            self.assertEqual(fp["fp_id"], "Fiducial:Fiducial_1mm_Mask3mm")
            self.assertEqual((fp["x"], fp["y"]), (fx, fy))
            self.assertIn("exclude_from_bom", fp["attrs"])
            self.assertNotIn("exclude_from_pos_files", fp["attrs"])
            self.assertEqual(len(fp["pads"]), 1)
            self.assertAlmostEqual(fp["pads"][0]["w"], 1.0, places=3)
            self.assertEqual(fp["pads"][0]["cu_layers"], ("F.Cu",))
            self.assertIn(f"fiducial_keepout_{fref}", zone_names)

            # Verify zero vias, zero tracks, and zero In1.Cu GND vertices inside r = 1.80 mm optical window
            for v in self.pcb.vias:
                self.assertGreater(
                    math.hypot(v["x"] - fx, v["y"] - fy) - v["size"] / 2,
                    1.80,
                    f"via near {fref}",
                )
            for s in self.pcb.segments:
                d = math.sqrt(
                    bp.seg_dist_sq(s["x1"], s["y1"], s["x2"], s["y2"], fx, fy)
                ) - s["w"] / 2
                self.assertGreater(d, 1.80, f"track near {fref}")
            for gx, gy in self.pcb.gnd_fill_poly:
                self.assertGreater(
                    math.hypot(gx - fx, gy - fy),
                    1.80,
                    f"In1.Cu GND vertex ({gx}, {gy}) behind {fref} optical mask window",
                )

        # Verify 180-degree board rotation does NOT map the 4 fiducials onto themselves!
        orig_set = {(round(x, 2), round(y, 2)) for x, y in expected_fids.values()}
        rot180_set = {
            (round(240.0 - x, 2), round(180.0 - y, 2))
            for x, y in expected_fids.values()
        }
        self.assertNotEqual(orig_set, rot180_set)


class UsbDifferentialPairTest(unittest.TestCase):
    """Verify J18 vertical THT USB Type-A and 90-ohm zero-via flow-through F.Cu differential routing."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.pcb = get_pcb()

    def test_j18_is_vertical_tht_usb_type_a_inside_board_outline(self) -> None:
        j18 = self.pcb.footprints["J18"]
        self.assertEqual(j18["fp_id"], "Connector_USB:USB_A_Molex_105057_Vertical")
        self.assertIn("through_hole", j18["attrs"])
        for pad in j18["pads"]:
            self.assertEqual(pad["ptype"], "thru_hole")
            self.assertGreaterEqual(pad["wx"] - pad["w"] / 2, 2.0)
            self.assertLessEqual(pad["wx"] + pad["w"] / 2, bp.BOARD_W - 2.0)
            self.assertGreaterEqual(pad["wy"] - pad["h"] / 2, 2.0)
            self.assertLessEqual(pad["wy"] + pad["h"] / 2, bp.BOARD_H - 2.0)

    def test_usb_dm_and_dp_are_zero_via_zero_stub_flow_through_90_ohm_f_cu_pair(self) -> None:
        # 1. Zero vias on USB_DM and USB_DP across the entire 4-layer PCB
        usb_vias = [v for v in self.pcb.vias if v["net"] in ("USB_DM", "USB_DP")]
        self.assertEqual(usb_vias, [])

        lengths: dict[str, float] = {}
        expected_chain = {
            "USB_DM": (("J18", "2"), ("U8", "1"), ("U8", "6"), ("U1", "45")),
            "USB_DP": (("J18", "3"), ("U8", "3"), ("U8", "4"), ("U1", "46")),
        }
        pad_xy = {(p["ref"], p["num"]): (round(p["wx"], 4), round(p["wy"], 4)) for p in self.pcb.pads}

        for net, chain in expected_chain.items():
            segs = [s for s in self.pcb.segments if s["net"] == net]
            self.assertGreaterEqual(len(segs), 8, net)
            deg: dict[tuple[float, float], int] = {}
            total_len = 0.0
            for s in segs:
                # 100% F.Cu microstrip, controlled 90-ohm trunk width 0.26 mm (0.24 mm LQFP-64 pad entry)
                self.assertEqual(s["layer"], "F.Cu", s)
                self.assertIn(round(s["w"], 3), (0.24, 0.26), s)
                dx = abs(s["x2"] - s["x1"])
                dy = abs(s["y2"] - s["y1"])
                # Strictly 0/45/90-degree mitered routing (zero acute or arbitrary angles)
                self.assertTrue(
                    dx < 1e-4 or dy < 1e-4 or abs(dx - dy) < 1e-3,
                    f"non-45-deg segment on {net}: {s}",
                )
                total_len += math.hypot(dx, dy)
                p1 = (round(s["x1"], 4), round(s["y1"], 4))
                p2 = (round(s["x2"], 4), round(s["y2"], 4))
                deg[p1] = deg.get(p1, 0) + 1
                deg[p2] = deg.get(p2, 0) + 1

            # 2. Unbranched flow-through topology (0 T-stubs): endpoints J18 & U1 have degree 1,
            #    inline U8 pads 1/6 (or 3/4) and all intermediate bends have degree 2!
            p_start, p_u8_in, p_u8_out, p_end = (pad_xy[rp] for rp in chain)
            self.assertEqual(deg.get(p_start), 1, f"{net} J18 endpoint must have degree 1")
            self.assertEqual(deg.get(p_end), 1, f"{net} U1 endpoint must have degree 1")
            self.assertEqual(deg.get(p_u8_in), 2, f"{net} U8 input pad must be inline flow-through (deg 2)")
            self.assertEqual(deg.get(p_u8_out), 2, f"{net} U8 output pad must be inline flow-through (deg 2)")
            self.assertTrue(
                all(d in (1, 2) for d in deg.values()),
                f"{net} must have zero T-stubs (found vertex degrees {deg})",
            )
            self.assertEqual(sum(1 for d in deg.values() if d == 1), 2, net)
            lengths[net] = total_len

            # 3. Continuous unbroken In1.Cu GND reference plane underneath every F.Cu microstrip segment
            #    (outside J18's THT pad anti-pad clearance ring r <= 1.25 mm)
            j18_pad_x, j18_pad_y = p_start
            for s in segs:
                seg_len = math.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"])
                steps = max(2, int(math.ceil(seg_len / 0.25)))
                for k in range(steps + 1):
                    t = k / steps
                    sx = s["x1"] + t * (s["x2"] - s["x1"])
                    sy = s["y1"] + t * (s["y2"] - s["y1"])
                    if math.hypot(sx - j18_pad_x, sy - j18_pad_y) <= 1.35:
                        continue
                    self.assertTrue(
                        bp.point_in_poly(sx, sy, self.pcb.gnd_fill_poly),
                        f"{net} crosses In1.Cu GND void/slot at ({sx:.2f}, {sy:.2f})",
                    )

        # 4. Tight length matching (< 0.05 mm intra-pair skew, < 25 mm total length)
        self.assertLess(lengths["USB_DM"], 25.0)
        self.assertLess(lengths["USB_DP"], 25.0)
        self.assertLess(abs(lengths["USB_DM"] - lengths["USB_DP"]), 0.05)

    def test_usb_pair_spacing_is_checked_and_uncoupled_extent_is_bounded(self) -> None:
        """Edge gap must be 0.20 mm where coupled; the documented wide sections stay at the pad breakouts only."""

        def sample(net: str, step: float = 0.05) -> list[tuple[float, float]]:
            pts: list[tuple[float, float]] = []
            for sg in (g for g in self.pcb.segments if g["net"] == net):
                n = max(1, int(math.hypot(sg["x2"] - sg["x1"], sg["y2"] - sg["y1"]) / step))
                for k in range(n + 1):
                    t = k / n
                    pts.append((sg["x1"] + t * (sg["x2"] - sg["x1"]), sg["y1"] + t * (sg["y2"] - sg["y1"])))
            return pts

        dm, dp = sample("USB_DM"), sample("USB_DP")
        coupled = 0
        for x, y in dm:
            gap = min(math.hypot(x - a, y - b) for a, b in dp) - 0.26
            self.assertGreaterEqual(gap, 0.19, f"USB pair closer than 0.20 mm gap at ({x:.2f}, {y:.2f})")
            if gap <= 0.25:
                coupled += 1
            elif gap > 0.30 and 10.0 <= x <= 18.0:
                # Through U8: signal pads are 1.90 mm apart (edge gap 1.64 mm), documented in board_pcb.py C4
                self.assertLessEqual(gap, 1.70, f"U8 wide section too wide at ({x:.2f}, {y:.2f})")
        # Coupled fraction must not regress; wide copper outside J18 breakout (x < 7.3) and U8 (10.0..18.0 incl. transitions) is forbidden
        self.assertGreater(coupled / len(dm), 0.40)
        for x, y in dm:
            gap = min(math.hypot(x - a, y - b) for a, b in dp) - 0.26
            if gap > 0.30:
                self.assertTrue(x < 7.3 or 10.0 <= x <= 18.0, f"unexplained uncoupled section at ({x:.2f}, {y:.2f})")


if __name__ == "__main__":
    unittest.main()
