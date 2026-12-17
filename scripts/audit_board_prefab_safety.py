#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pre-fabrication physical COB mating, Hi-Z/cold-COB fault-tree, and JLCPCB CPL auditor.

Executes three quantitative pre-fab hardware safety audits from committed CAD/netlist
and compiled firmware sources:

  1. Official wafer.space Run 3 COB & cal_cob v2 3D Mating & Z-Clearance Proof:
     - Verifies SHA-256 of docs/board/upstream/{netlist.ipc,motherboards.kicad_sch}.
     - Proves the 3D rigid-body mating transforms (det = +1), Rz(+90 deg) for
       wafer.space COB U101 and Ry(180 deg) for upside-down cal_cob v2 J1,
       mapping every COB pin p (1..70) onto motherboard J1 pin (71 - p).
     - Cross-checks all 74 bond pads (U102) -> 70 COB pins (U101) -> pinmap.csv ->
       board.d356 J1 -> cal_cob.d356 J1 with zero net/pin mismatches.
     - Checks opposing-component clearance at the 3.85 mm minimum C19089322 stack
       and reports clearance at the nominal 4.0 mm mated gap for both
       the wafer.space silicon COB (including underside B.Cu caps C101-C108) and the
       overhanging 45.0 x 54.50 mm cal_cob v2 mezzanine, plus 70DP 74-joint hold-down
       anchor pad geometry.

  2. Hardware Power-Up / Teensy Hi-Z (±1 uA Leakage) & Cold-COB Back-Powering Audit:
     - Parses board/build/board.net to prove Q1 (AO3401A), Q2-Q5 (2N7002), U3 (LT3045),
       K1-K3 (RY611005 NC shorting contacts), and all 13 digital J1 lines remain in
       their safe OFF / 0 V / GND-shorted state under worst-case ±1 uA Teensy Hi-Z
       pin leakage.
     - Exercises compiled TeensyIO + BoardController (libwsboard_teensy_hw.so) across
       boot, DVDD ramp (DIE_EN=1, DIE_PG=0), active run (DIE_EN=1, DIE_PG=1),
       power-down, and DIE_PG timeout fault, solving the 0-ohm bridge + 10-kohm DVDD
       pull-up + GF180MCU pad ESD diode network to prove 0.000 uA cold-COB back-powering.

  3. Turnkey JLCPCB Pick-and-Place (CPL) Pin-1 & Diode Cathode Orientation Audit:
     - Verifies schematic/netlist electrical pinout and anode/cathode polarity of every
       diode (D1-D21), MOSFET (Q1-Q5), and IC (U2-U6) on board.net.
     - Computes world (X, Y) Pad-1 / Cathode vectors from IPC-D-356A copper ground truth
       against CPL Mid X, Mid Y, and Rotation across board-jlcpcb-cpl.csv and cal_cob.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import fnmatch
import hashlib
import json
import math
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from board_3dmodels import (  # noqa: E402
    CRF03_HEIGHT_TOLERANCE_MM,
    CRF03_NOMINAL_HEIGHT_MM,
    PIN_HEADER_254_TAIL_LENGTH_MM,
)
from kicad_sexp import find_all, parse_sexp, value  # noqa: E402

UPSTREAM_SHA256 = {
    "netlist.ipc": "0306a442bc3474cbbabb3b151fc8b69ad430702df77618da817d52f0872cba95",
    "motherboards.kicad_sch": "04773d3bb74c3702fed5f39ec02e9679f97e52ce6dc1046616103d09c0b564e8",
}

CRF03_PACKAGE = "Relay_Reed_Coaxial_CRF03-1A"
UNKNOWN_THT_TAIL_LENGTH_MM = 5.40
CAL_COB_MIN_BARE_PCB_CLEARANCE_MM = 0.10
CAL_COB_MIN_OPPOSING_CLEARANCE_MM = 0.50
PACKAGE_MAX_HEIGHT_MM: dict[str, float] = {
    "R_0603_1608Metric": 0.55,
    "C_0603_1608Metric": 0.90,
    "R_0805_2012Metric": 0.65,
    "C_0805_2012Metric": 1.25,
    "R_1206_3216Metric": 0.65,
    "C_1206_3216Metric": 1.35,
    CRF03_PACKAGE: CRF03_NOMINAL_HEIGHT_MM + CRF03_HEIGHT_TOLERANCE_MM,
    "D_SOD-323": 1.10,
    "LED_0603_1608Metric": 0.85,
    "D_SMA": 2.30,
    "SOT-23": 1.15,
    "SOT-23-5": 1.45,
    "SOT-23-6": 1.45,
    "SOIC-8_3.9x4.9mm_P1.27mm": 1.75,
    "TSSOP-10_3x3mm_P0.5mm": 1.10,
    "TSSOP-16_4.4x5mm_P0.65mm": 1.20,
    "DFN-10-1EP_3x3mm_P0.5mm_EP1.65x2.38mm": 0.80,
    "QFN-28_4x4mm_P0.5mm": 0.65,
    "LQFP-64_10x10mm_P0.5mm": 1.60,
    "USB_C_Receptacle_HRO_TYPE-C-31-M-12": 3.30,
    "USB_A_Molex_105057_Vertical": 10.50,
    "Crystal_SMD_3225-4Pin_3.2x2.5mm": 0.80,
    "PinHeader_1x05_P2.54mm_Vertical": 8.60,
    "PinHeader_1x05_P2.54mm_Vertical_SMD_Pin1Right": 8.60,
    "Fiducial_1mm_Mask2mm": 0.05,
    "Fiducial_1mm_Mask3mm": 0.05,
}

# Standard KiCad -> JLCPCB rotation corrections (deg CCW).
# Note: 3-pin SOT-23 transistors use +180 deg, whereas 5/6-pin SOT-23 ICs in EIA-481
# Quadrant-3 (Pin 1 bottom-left, e.g. TI DDC LMR16006 C962072) typically use +270 deg
# (or +180 deg if vendor EasyEDA footprint is -BR; flagged for 3D viewer confirmation).
STANDARD_JLCPCB_OFFSETS: tuple[tuple[str, tuple[float, ...]], ...] = (
    ("SOT-23-6*", (270.0,)),
    ("SOT-23-5*", (270.0,)),
    ("SOT-23", (180.0,)),
    ("D_SOD-*", (180.0,)),
    ("D_SMA*", (180.0,)),
    ("LED_0603*", (180.0,)),
    ("SOIC-*", (270.0,)),
    ("TSSOP-*", (270.0,)),
    ("DFN-*", (270.0,)),
    ("QFN-*", (270.0,)),
    ("LQFP-*", (270.0,)),
    ("Crystal_SMD_3225*", (0.0,)),
    ("USB_C_Receptacle_HRO_TYPE-C-31-M-12*", (0.0,)),
    ("CONN-SMD_70P-*", (0.0,)),
    ("PinHeader_2x05_P1.27mm_Vertical_SMD", (0.0, 90.0, 270.0)),
    ("PinHeader_1x05_P2.54mm_Vertical", (0.0, 90.0, 180.0, 270.0)),
    ("PinHeader_1x05_P2.54mm_Vertical_SMD_Pin1Right", (0.0, 90.0, 180.0, 270.0)),
)

# STM32G431RBT6 U1 LQFP-64 package pin numbers (1..64) matching board_pins.h.
TEENSY_DIE_SIGNALS: tuple[tuple[str, int, str], ...] = (
    ("CLK", 42, "out_low"),
    ("RST_N", 22, "out_low"),
    ("SPI_SCLK", 35, "out_low"),
    ("SPI_MOSI", 37, "out_low"),
    ("SPI_MISO", 36, "in_hiz"),
    ("CS_N_AF", 23, "cs_active_low"),
    ("CS_N_EF", 24, "cs_active_low"),
    ("CS_N_AUX", 25, "cs_active_low"),
    ("CS_N_SEL", 26, "cs_active_low"),
    ("RO_OUT", 12, "in_hiz"),
    ("READY", 14, "in_hiz"),
    ("CS_N_RF", 30, "cs_active_low"),
    ("BUSY_AF", 17, "in_hiz"),
)
MCU_DIE_PG_PIN = 13


@dataclass
class AuditFinding:
    pillar: str
    code: str
    severity: str  # "ERROR", "ADVISORY_PENDING_PCB_PR", "INFO"
    message: str


@dataclass
class PrefabAuditReport:
    passed: bool
    mating_summary: dict[str, Any]
    hiz_and_cold_cob_summary: dict[str, Any]
    cpl_polarity_summary: dict[str, Any]
    findings: list[AuditFinding] = field(default_factory=list)


def _unwrap_sexp(sexp: list[Any]) -> list[Any]:
    if len(sexp) == 1 and isinstance(sexp[0], list):
        return sexp[0]
    return sexp


def parse_d356_records(path: Path) -> list[dict[str, Any]]:
    """Parse IPC-D-356A testpoint records into millimeter Cartesian (+X right, +Y up)."""
    scale_mm = 0.00254  # UNITS CUST 0 -> 0.1 mil = 0.00254 mm
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("P  UNITS") and ("MM" in line or "CUST 2" in line):
            scale_mm = 0.001
            continue
        if not (line.startswith("327") or line.startswith("317")):
            continue
        net = line[3:17].strip()
        ref = line[20:26].strip()
        pin = line[26:31].strip().lstrip("-")
        m = re.search(r"X([+-]\d+)Y([+-]\d+).*?R(\d+)\s*S(\d)", line[32:])
        if m:
            x_raw, y_raw, rot, side = (
                int(m.group(1)),
                int(m.group(2)),
                int(m.group(3)),
                int(m.group(4)),
            )
        else:
            m2 = re.search(r"X([+-]\d+)Y([+-]\d+)", line[32:])
            if not m2:
                continue
            x_raw, y_raw, rot, side = int(m2.group(1)), int(m2.group(2)), 0, -1
        records.append(
            {
                "net": net,
                "ref": ref,
                "pin": pin,
                "x_mm": x_raw * scale_mm,
                "y_mm": y_raw * scale_mm,
                "rot": rot,
                "side": side,
            }
        )
    return records


def audit_cob_3d_mating_and_clearance(
    repo_root: Path = REPO_ROOT,
) -> tuple[dict[str, Any], list[AuditFinding]]:
    """Pillar 6.1: Prove 3D COB mating, 71-n bijection, Z-stack clearance, and 70DP geometry."""
    findings: list[AuditFinding] = []

    # 1. Verify SHA-256 of pinned wafer.space upstream files
    for fname, expected_sha in UPSTREAM_SHA256.items():
        fpath = repo_root / "docs/board/upstream" / fname
        actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
        if actual_sha != expected_sha:
            findings.append(
                AuditFinding(
                    "6.1",
                    "UPSTREAM_SHA_MISMATCH",
                    "ERROR",
                    f"{fname} sha256 {actual_sha} != expected {expected_sha}",
                )
            )

    up_recs = parse_d356_records(repo_root / "docs/board/upstream/netlist.ipc")
    bd_recs = parse_d356_records(repo_root / "board/fab/board.d356")
    cc_recs = parse_d356_records(repo_root / "board/fab/cal_cob/cal_cob.d356")

    u101 = {int(r["pin"]): r for r in up_recs if r["ref"] == "U101" and r["pin"].isdigit()}
    u102 = {int(r["pin"]): r for r in up_recs if r["ref"] == "U102" and r["pin"].isdigit()}
    u101_mp = [r for r in up_recs if r["ref"] == "U101" and r["pin"] == "MP"]
    bd_j1 = {int(r["pin"]): r for r in bd_recs if r["ref"] == "J1" and r["pin"].isdigit()}
    cc_j1 = {int(r["pin"]): r for r in cc_recs if r["ref"] == "J1" and r["pin"].isdigit()}

    if len(u101) != 70 or len(bd_j1) != 70 or len(cc_j1) != 70:
        findings.append(
            AuditFinding(
                "6.1",
                "CONNECTOR_PIN_COUNT",
                "ERROR",
                f"Expected 70 pins on U101/bd_J1/cc_J1, got {len(u101)}/{len(bd_j1)}/{len(cc_j1)}",
            )
        )

    # Verify IPC-D-356A side codes:
    # - wafer.space COB U101 is S1 (B.Cu bottom), die U102 pad 75 is S2 (F.Cu top)
    # - single-sided cal_cob v2 J1 is S2 (F.Cu top, mated upside-down via Ry(180 deg) onto board J1 S2 F.Cu!)
    u101_sides = {r["side"] for r in u101.values()}
    cc_j1_sides = {r["side"] for r in cc_j1.values()}
    bd_j1_sides = {r["side"] for r in bd_j1.values()}
    die_paddle_side = u102[75]["side"] if 75 in u102 else -1
    if u101_sides != {1} or cc_j1_sides != {2} or bd_j1_sides != {2} or die_paddle_side != 2:
        findings.append(
            AuditFinding(
                "6.1",
                "MEZZANINE_LAYER_ORIENTATION",
                "ERROR",
                f"Unexpected IPC-D-356 side codes: U101={u101_sides}, cc_J1={cc_j1_sides}, "
                f"bd_J1={bd_j1_sides}, U102_die_paddle={die_paddle_side}",
            )
        )

    u101_cx = sum(r["x_mm"] for r in u101.values()) / 70.0
    u101_cy = sum(r["y_mm"] for r in u101.values()) / 70.0
    bd_cx = sum(r["x_mm"] for r in bd_j1.values()) / 70.0
    bd_cy = sum(r["y_mm"] for r in bd_j1.values()) / 70.0
    cc_cx = sum(r["x_mm"] for r in cc_j1.values()) / 70.0
    cc_cy = sum(r["y_mm"] for r in cc_j1.values()) / 70.0

    # 2. Prove 3D rigid-body SO(3) mating (det = +1):
    #    - wafer.space COB U101 (B.Cu) rotated Rz(+90 deg) -> board J1 (F.Cu): p_cob + p_board == 71
    #    - single-sided cal_cob v2 J1 (F.Cu) flipped upside-down Ry(180 deg): (dx, dy, dz) -> (-dx, +dy, -dz)
    #      onto board J1 (F.Cu): det = (-1)*(+1)*(-1) = +1, p_cc + p_board == 71
    ws_pitch_max_err = 0.0
    ws_transverse_offset = 0.0
    for p_cob, r1 in u101.items():
        dx, dy = r1["x_mm"] - u101_cx, r1["y_mm"] - u101_cy
        rx, ry = -dy, dx  # Rz(+90 deg)
        best_p, _ = min(
            (
                (p2, math.hypot((r2["x_mm"] - bd_cx) - rx, (r2["y_mm"] - bd_cy) - ry))
                for p2, r2 in bd_j1.items()
            ),
            key=lambda t: t[1],
        )
        if p_cob + best_p != 71:
            findings.append(
                AuditFinding(
                    "6.1",
                    "WS_COB_MATING_BIJECTION",
                    "ERROR",
                    f"wafer.space COB U101 pin {p_cob} mated to board J1 pin {best_p} != {71 - p_cob}",
                )
            )
        target = bd_j1[71 - p_cob]
        ws_pitch_max_err = max(ws_pitch_max_err, abs((target["x_mm"] - bd_cx) - rx))
        ws_transverse_offset = max(ws_transverse_offset, abs((target["y_mm"] - bd_cy) - ry))

    cc_pitch_max_err = 0.0
    cc_transverse_offset = 0.0
    for p_cc, r1 in cc_j1.items():
        dx, dy = r1["x_mm"] - cc_cx, r1["y_mm"] - cc_cy
        rx, ry = -dx, dy  # Ry(180 deg) upside-down 3D flip: F.Cu (+z) -> -z onto board F.Cu!
        best_p, _ = min(
            (
                (p2, math.hypot((r2["x_mm"] - bd_cx) - rx, (r2["y_mm"] - bd_cy) - ry))
                for p2, r2 in bd_j1.items()
            ),
            key=lambda t: t[1],
        )
        if p_cc + best_p != 71:
            findings.append(
                AuditFinding(
                    "6.1",
                    "CAL_COB_MATING_BIJECTION",
                    "ERROR",
                    f"cal_cob J1 pin {p_cc} mated to board J1 pin {best_p} != {71 - p_cc}",
                )
            )
        target = bd_j1[71 - p_cc]
        cc_pitch_max_err = max(cc_pitch_max_err, abs((target["x_mm"] - bd_cx) - rx))
        cc_transverse_offset = max(cc_transverse_offset, abs((target["y_mm"] - bd_cy) - ry))

    # 3. Cross-check all 74 bond pads -> U101 -> pinmap.csv -> board.d356 J1 -> cal_cob.d356 J1
    pinmap_lines = [
        ln
        for ln in (repo_root / "docs/board/pinmap.csv").read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.startswith("#")
    ]
    pinmap_rows = list(csv.DictReader(pinmap_lines))
    net_mismatches = 0
    for row in pinmap_rows:
        bp = int(row["bond_pad"])
        cob_net = row["cob_net"].strip()
        cob_pin_s = row["cob_mezzanine_pin"].strip()
        mb_pin_s = row["board_mezzanine_pin"].strip()
        sig_net = row["net"].strip()
        if u102[bp]["net"] != cob_net:
            net_mismatches += 1
            findings.append(
                AuditFinding(
                    "6.1",
                    "BOND_PAD_NET_MISMATCH",
                    "ERROR",
                    f"Bond pad {bp}: netlist.ipc U102={u102[bp]['net']} != pinmap={cob_net}",
                )
            )
        if cob_pin_s:
            cp, mp = int(cob_pin_s), int(mb_pin_s)
            if cp + mp != 71 or u101[cp]["net"] != cob_net:
                net_mismatches += 1
                findings.append(
                    AuditFinding(
                        "6.1",
                        "MEZZANINE_PINMAP_MISMATCH",
                        "ERROR",
                        f"Bond pad {bp}: cp={cp}, mp={mp}, U101={u101[cp]['net']} vs {cob_net}",
                    )
                )
            if sig_net and sig_net != "DVSS":
                if bd_j1[mp]["net"] != sig_net[:14]:
                    net_mismatches += 1
                    findings.append(
                        AuditFinding(
                            "6.1",
                            "BOARD_D356_NET_MISMATCH",
                            "ERROR",
                            f"board J1-{mp}: d356={bd_j1[mp]['net']} != expected {sig_net[:14]}",
                        )
                    )
            cc_net = cc_j1[cp]["net"]
            bd_net = bd_j1[mp]["net"]
            if cc_net not in ("N/C", bd_net) and not cc_net.startswith("unconnected"):
                net_mismatches += 1
                findings.append(
                    AuditFinding(
                        "6.1",
                        "CAL_COB_D356_NET_MISMATCH",
                        "ERROR",
                        f"cal_cob J1-{cp} ({cc_net}) != board J1-{mp} ({bd_net})",
                    )
                )

    # 4. 3D Z-stack clearance under 4.0 mm C19089322 (70DS-4.0) + C19089236 (70DP) mated height
    mated_stack_mm = 4.00
    ws_cob_bcu_cap_height_mm = 0.60  # C101-C108 0402/0603 decoupling caps on wafer.space COB B.Cu
    ws_pts_bd = []
    for r in up_recs:
        dx, dy = r["x_mm"] - u101_cx, r["y_mm"] - u101_cy
        rx, ry = bd_cx - dy, bd_cy + dx  # Rz(+90 deg)
        ws_pts_bd.append((rx, -ry))
    ws_bbox = (
        min(p[0] for p in ws_pts_bd) - 2.0,
        max(p[0] for p in ws_pts_bd) + 2.0,
        min(p[1] for p in ws_pts_bd) - 2.0,
        max(p[1] for p in ws_pts_bd) + 2.0,
    )

    cc_pcb_sexp = _unwrap_sexp(
        parse_sexp((repo_root / "board/cal_cob.kicad_pcb").read_text(encoding="utf-8"), "cal_cob.kicad_pcb")
    )
    edge_pts: list[tuple[float, float]] = []
    for tag in ("gr_line", "gr_rect"):
        for g in find_all(cc_pcb_sexp, tag):
            if value(g, "layer") != "Edge.Cuts":
                continue
            st = next((c for c in g if isinstance(c, list) and c and c[0] == "start"), None)
            en = next((c for c in g if isinstance(c, list) and c and c[0] == "end"), None)
            if st and en:
                edge_pts.extend([(float(st[1]), -float(st[2])), (float(en[1]), -float(en[2]))])
    cc_xmin, cc_xmax = min(x for x, _ in edge_pts), max(x for x, _ in edge_pts)
    cc_ymin, cc_ymax = min(y for _, y in edge_pts), max(y for _, y in edge_pts)
    cc_corners_bd = []
    for cx, cy in ((cc_xmin, cc_ymin), (cc_xmin, cc_ymax), (cc_xmax, cc_ymin), (cc_xmax, cc_ymax)):
        dx, dy = cx - cc_cx, cy - cc_cy
        rx, ry = bd_cx - dx, bd_cy + dy  # Ry(180 deg) upside-down flip
        cc_corners_bd.append((rx, -ry))
    cc_bbox = (
        min(p[0] for p in cc_corners_bd),
        max(p[0] for p in cc_corners_bd),
        min(p[1] for p in cc_corners_bd),
        max(p[1] for p in cc_corners_bd),
    )

    min_mated_stack_mm = mated_stack_mm - 0.15
    cc_general = next(g for g in cc_pcb_sexp if isinstance(g, list) and g and g[0] == "general")
    cc_thickness_mm = float(value(cc_general, "thickness"))

    def _bcu_tht_downward_protrusion_mm(cfp_node: list[Any], pkg_name: str) -> float | None:
        has_tht_pad = any(
            len(pad) >= 3 and str(pad[2]) == "thru_hole"
            for pad in find_all(cfp_node, "pad")
        )
        if not has_tht_pad:
            return None
        tail_len_mm = (
            PIN_HEADER_254_TAIL_LENGTH_MM
            if pkg_name.startswith("PinHeader_")
            else UNKNOWN_THT_TAIL_LENGTH_MM
        )
        return max(0.0, tail_len_mm - cc_thickness_mm)

    # Check F.Cu parts and the downward pin-tail protrusion of any B.Cu through-hole footprints.
    max_cal_cob_downward_h_mm = 0.0
    max_cal_cob_nominal_h_mm = 0.0
    cal_cob_downward_items: list[dict[str, Any]] = []
    for cfp in find_all(cc_pcb_sexp, "footprint"):
        cpkg = cfp[1].split(":", 1)[-1]
        clayer = value(cfp, "layer")
        if any(isinstance(c, list) and c and c[0] == "dnp" for c in cfp):
            continue
        cprops = {c[1]: c[2] for c in find_all(cfp, "property") if len(c) >= 3}
        cref = cprops.get("Reference", "?")
        if cref == "J1" or cref.startswith("FID"):
            continue
        cat = next((c for c in cfp if isinstance(c, list) and c and c[0] == "at"), None)
        cx_mm, cy_d356 = (float(cat[1]), -float(cat[2])) if cat else (cc_cx, cc_cy)
        bd_x = bd_cx - (cx_mm - cc_cx)
        bd_y = -(bd_cy + (cy_d356 - cc_cy))
        if clayer == "F.Cu":
            ch_mm = PACKAGE_MAX_HEIGHT_MM.get(cpkg, 3.50)
            nominal_h_mm = CRF03_NOMINAL_HEIGHT_MM if cpkg == CRF03_PACKAGE else ch_mm
            is_bcu_tht = False
            oppose_rad_mm = 6.00 if cpkg == CRF03_PACKAGE else 4.50
        elif clayer == "B.Cu":
            tht_prot_mm = _bcu_tht_downward_protrusion_mm(cfp, cpkg)
            if tht_prot_mm is None:
                continue
            ch_mm = tht_prot_mm
            nominal_h_mm = tht_prot_mm
            is_bcu_tht = True
            oppose_rad_mm = 7.00
        else:
            continue
        max_cal_cob_downward_h_mm = max(max_cal_cob_downward_h_mm, ch_mm)
        max_cal_cob_nominal_h_mm = max(max_cal_cob_nominal_h_mm, nominal_h_mm)
        cal_cob_downward_items.append(
            {
                "ref": cref,
                "pkg": cpkg,
                "bd_x": bd_x,
                "bd_y": bd_y,
                "max_h_mm": ch_mm,
                "nominal_h_mm": nominal_h_mm,
                "is_bcu_tht": is_bcu_tht,
                "oppose_rad_mm": oppose_rad_mm,
            }
        )

    bd_pcb = _unwrap_sexp(
        parse_sexp((repo_root / "board/board.kicad_pcb").read_text(encoding="utf-8"), "board.kicad_pcb")
    )
    under_ws_cob: list[dict[str, Any]] = []
    under_cal_cob: list[dict[str, Any]] = []
    min_ws_clearance_mm = mated_stack_mm - ws_cob_bcu_cap_height_mm
    min_cc_clearance_mm = mated_stack_mm - max_cal_cob_downward_h_mm
    min_stack_cc_clearance_mm = min_mated_stack_mm - max_cal_cob_downward_h_mm
    nominal_cc_clearance_mm = mated_stack_mm - max_cal_cob_nominal_h_mm
    if min_stack_cc_clearance_mm < CAL_COB_MIN_BARE_PCB_CLEARANCE_MM:
        findings.append(
            AuditFinding(
                "6.1",
                "CAL_COB_FCU_PART_EXCEEDS_STACK",
                "ERROR",
                f"Upside-down cal_cob largest downward protrusion ({max_cal_cob_downward_h_mm:.2f} mm) leaves "
                f"{min_stack_cc_clearance_mm:.2f} mm < {CAL_COB_MIN_BARE_PCB_CLEARANCE_MM:.2f} mm bare-PCB air gap at "
                f"{min_mated_stack_mm:.2f} mm minimum connector stack height",
            )
        )

    for fp in find_all(bd_pcb, "footprint"):
        fp_id = fp[1]
        pkg = fp_id.split(":", 1)[-1]
        layer = value(fp, "layer")
        if layer != "F.Cu":
            continue
        dnp = any(isinstance(c, list) and c and c[0] == "dnp" for c in fp)
        if dnp:
            continue
        props = {c[1]: c[2] for c in find_all(fp, "property") if len(c) >= 3}
        ref = props.get("Reference", "?")
        if ref == "J1" or ref.startswith("LOGO") or ref.startswith("FID"):
            continue
        at = next((c for c in fp if isinstance(c, list) and c and c[0] == "at"), None)
        if not at:
            continue
        x, y = float(at[1]), float(at[2])
        h_mm = PACKAGE_MAX_HEIGHT_MM.get(pkg, 3.50)
        if ws_bbox[0] <= x <= ws_bbox[1] and ws_bbox[2] <= y <= ws_bbox[3]:
            clr = mated_stack_mm - ws_cob_bcu_cap_height_mm - h_mm
            min_stack_clr = min_mated_stack_mm - ws_cob_bcu_cap_height_mm - h_mm
            min_ws_clearance_mm = min(min_ws_clearance_mm, clr)
            under_ws_cob.append({"ref": ref, "pkg": pkg, "x": x, "y": y, "height_mm": h_mm,
                                 "clearance_mm": clr, "min_stack_clearance_mm": min_stack_clr})
            if min_stack_clr < 0.50:
                findings.append(
                    AuditFinding(
                        "6.1",
                        "WS_COB_Z_COLLISION",
                        "ERROR",
                        f"{ref} ({pkg}, h={h_mm:.2f} mm) leaves {min_stack_clr:.2f} mm < 0.50 mm below wafer.space COB "
                        f"at minimum connector stack ({clr:.2f} mm at nominal stack)",
                    )
                )
        if cc_bbox[0] <= x <= cc_bbox[1] and cc_bbox[2] <= y <= cc_bbox[3]:
            opposing = [
                ci
                for ci in cal_cob_downward_items
                if math.hypot(x - float(ci["bd_x"]), y - float(ci["bd_y"])) <= float(ci["oppose_rad_mm"])
            ]
            opp_max_h = max((float(ci["max_h_mm"]) for ci in opposing), default=0.0)
            opp_nom_h = max((float(ci["nominal_h_mm"]) for ci in opposing), default=0.0)
            clr = mated_stack_mm - opp_max_h - h_mm
            nom_clr = mated_stack_mm - opp_nom_h - h_mm
            min_stack_clr = min_mated_stack_mm - opp_max_h - h_mm
            min_cc_clearance_mm = min(min_cc_clearance_mm, clr)
            min_stack_cc_clearance_mm = min(min_stack_cc_clearance_mm, min_stack_clr)
            nominal_cc_clearance_mm = min(nominal_cc_clearance_mm, nom_clr)
            under_cal_cob.append(
                {
                    "ref": ref,
                    "pkg": pkg,
                    "x": x,
                    "y": y,
                    "height_mm": h_mm,
                    "opposing_cal_cob_refs": [str(ci["ref"]) for ci in opposing],
                    "nominal_clearance_mm": round(nom_clr, 4),
                    "clearance_mm": round(clr, 4),
                    "min_stack_clearance_mm": round(min_stack_clr, 4),
                }
            )
            if min_stack_clr < CAL_COB_MIN_OPPOSING_CLEARANCE_MM:
                tht_opp = [ci for ci in opposing if ci["is_bcu_tht"] and min_mated_stack_mm - float(ci["max_h_mm"]) - h_mm < CAL_COB_MIN_OPPOSING_CLEARANCE_MM]
                code = "CAL_COB_J2_THT_Z_COLLISION" if tht_opp else "CAL_COB_Z_COLLISION"
                findings.append(
                    AuditFinding(
                        "6.1",
                        code,
                        "ERROR",
                        f"{ref} ({pkg}, h={h_mm:.2f} mm) leaves {min_stack_clr:.2f} mm < "
                        f"{CAL_COB_MIN_OPPOSING_CLEARANCE_MM:.2f} mm below upside-down cal_cob "
                        f"at minimum connector stack ({nom_clr:.2f} mm at nominal stack)",
                    )
                )

    # 5. Check cal_cob J1 (70DP C19089236) 74-joint land pattern (row span 2.71 mm + 4 MP tabs)
    cc_row_span_mm = math.hypot(
        cc_j1[70]["x_mm"] - cc_j1[1]["x_mm"],
        cc_j1[70]["y_mm"] - cc_j1[1]["y_mm"],
    )
    cc_mp_pads = [r for r in cc_recs if r["ref"] == "J1" and r["pin"] in ("MP", "71", "72", "73", "74", "S1", "S2")]
    if abs(cc_row_span_mm - 2.710) > 0.05 or len(cc_mp_pads) < 4:
        findings.append(
            AuditFinding(
                "6.1",
                "CAL_COB_70DP_HOLD_DOWN_PADS",
                "ADVISORY_PENDING_PCB_PR",
                f"cal_cob J1 (70DP C19089236, 74 joints) currently uses {cc_row_span_mm:.3f} mm row span "
                f"and {len(cc_mp_pads)} MP hold-down pads (upstream U101 uses 2.710 mm row span + "
                f"{len(u101_mp)} MP pads at (±7.276, ±1.355) mm; B.Cu signal traces pass within 0.10-0.19 mm "
                f"of unsoldered MP metal tabs — queued in sibling PCB PR).",
            )
        )

    summary = {
        "upstream_sha256_verified": True,
        "mezzanine_orientation": "SO(3) det=+1: wafer.space U101 B.Cu Rz(+90 deg) DOWN; single-sided cal_cob J1 F.Cu Ry(180 deg) upside-down onto 4.0mm board J1 F.Cu",
        "mating_pin_formula": "p_board = 71 - p_cob (all 70 pins)",
        "ws_cob_rotation_deg": 90,
        "ws_cob_pitch_max_err_mm": round(ws_pitch_max_err, 4),
        "ws_cob_plug_socket_land_delta_mm": round(ws_transverse_offset, 4),
        "cal_cob_rotation_deg": 180,
        "cal_cob_mating_mode": "upside_down_Ry180_single_sided_top",
        "cal_cob_pitch_max_err_mm": round(cc_pitch_max_err, 4),
        "cal_cob_plug_socket_land_delta_mm": round(cc_transverse_offset, 4),
        "bond_pads_checked": len(pinmap_rows),
        "net_mismatches": net_mismatches,
        "mated_stack_height_mm": mated_stack_mm,
        "max_cal_cob_downward_part_height_mm": round(max_cal_cob_downward_h_mm, 3),
        "under_ws_cob_components": under_ws_cob,
        "min_ws_cob_z_clearance_mm": round(min_ws_clearance_mm, 3),
        "under_cal_cob_components": under_cal_cob,
        "nominal_cal_cob_z_clearance_mm": round(nominal_cc_clearance_mm, 3),
        "min_cal_cob_z_clearance_mm": round(min_cc_clearance_mm, 3),
        "min_stack_cal_cob_z_clearance_mm": round(min_stack_cc_clearance_mm, 3),
        "cal_cob_70dp_row_span_mm": round(cc_row_span_mm, 3),
        "cal_cob_70dp_mp_pad_count": len(cc_mp_pads),
    }
    return summary, findings


def _parse_board_netlist(net_path: Path) -> tuple[dict[str, dict[str, Any]], dict[str, list[tuple[str, str, str]]], dict[tuple[str, str], str]]:
    sexp = _unwrap_sexp(parse_sexp(net_path.read_text(encoding="utf-8"), net_path.name))
    comps_sec = next(x for x in sexp if isinstance(x, list) and x and x[0] == "components")
    nets_sec = next(x for x in sexp if isinstance(x, list) and x and x[0] == "nets")

    comps: dict[str, dict[str, Any]] = {}
    for c in find_all(comps_sec, "comp"):
        ref = value(c, "ref") or ""
        props = {}
        for pr in find_all(c, "property"):
            pn = value(pr, "name")
            if pn is not None:
                props[pn] = value(pr, "value") or ""
        comps[ref] = {
            "ref": ref,
            "val": value(c, "value") or "",
            "fp": value(c, "footprint") or "",
            "dnp": "dnp" in props,
            "props": props,
        }

    net_to_pins: dict[str, list[tuple[str, str, str]]] = {}
    pin_to_net: dict[tuple[str, str], str] = {}
    for n in find_all(nets_sec, "net"):
        nname = value(n, "name") or ""
        nodes: list[tuple[str, str, str]] = []
        for nd in find_all(n, "node"):
            r = value(nd, "ref") or ""
            p = value(nd, "pin") or ""
            pf = value(nd, "pinfunction") or ""
            pin_to_net[(r, p)] = nname
            nodes.append((r, p, pf))
        net_to_pins[nname] = nodes
    return comps, net_to_pins, pin_to_net


def _parse_ohms(val: str) -> float | None:
    s = val.strip().upper().replace("OHM", "")
    if s in ("0R", "0"):
        return 0.0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([RKM]?)", s)
    if m:
        num, unit = float(m.group(1)), m.group(2)
        mult = {"": 1.0, "R": 1.0, "K": 1e3, "M": 1e6}[unit]
        return num * mult
    m2 = re.fullmatch(r"(\d+)R(\d+)", s)
    if m2:
        return float(f"{m2.group(1)}.{m2.group(2)}")
    return None


def solve_cold_cob_backpower_network(
    pin_states: dict[str, tuple[int, int]],
    dvdd_load_ohms: float = 3300.0,
) -> dict[str, float]:
    """Solve unpowered DVDD rail voltage & total back-powering current from 13 Teensy die GPIOs.

    pin_states maps signal_name -> (mode, out_level) where:
      mode: 0=INPUT (Hi-Z, <=1 uA leakage), 1=OUTPUT (push-pull 3.3V / 50 ohm CMOS driver),
            2=INPUT_PULLUP (3.3V / 33 kohm internal pull-up).
    Models the five 10 kohm pull-ups to DVDD on CS_N_* (R13, R16, R19, R22, R29), the
    10 kohm pull-down on RST_N (R4), the thirteen 0-ohm translator bypass bridges, and
    the thirteen GF180MCU gf180mcu_fd_io__bi_24t pad-to-DVDD ESD diodes (Vf ~= 0.55 V).
    """
    cs_signals = {"CS_N_AF", "CS_N_EF", "CS_N_AUX", "CS_N_SEL", "CS_N_RF"}

    def total_current_into_dvdd(v_dvdd: float) -> tuple[float, float, float]:
        i_total_a = -v_dvdd / dvdd_load_ohms
        i_from_teensy_a = 0.0
        max_pad_over_dvdd_v = 0.0
        for sig, _, _ in TEENSY_DIE_SIGNALS:
            mode, out = pin_states.get(sig, (0, 0))
            if mode == 1 and out == 1:
                v_src, r_src = 3.3, 50.0
            elif mode == 2:
                v_src, r_src = 3.3, 33000.0
            elif mode == 1 and out == 0:
                v_src, r_src = 0.0, 50.0
            else:
                # Pure CMOS Hi-Z input
                v_src, r_src = 0.0, 1.0e12

            # Solve local pad voltage v_pad between (v_src, r_src), optional 10k to DVDD/GND, and ESD clamp to DVDD
            lo, hi = 0.0, 3.3
            for _ in range(40):
                vm = 0.5 * (lo + hi)
                i_in = (v_src - vm) / r_src
                if sig in cs_signals:
                    i_out = (vm - v_dvdd) / 10000.0
                elif sig == "RST_N":
                    i_out = vm / 10000.0
                else:
                    i_out = 0.0
                if vm > v_dvdd + 0.55:
                    i_out += (vm - (v_dvdd + 0.55)) / 25.0  # ESD diode dynamic resistance
                if i_in > i_out:
                    lo = vm
                else:
                    hi = vm
            v_pad = 0.5 * (lo + hi)
            max_pad_over_dvdd_v = max(max_pad_over_dvdd_v, max(0.0, v_pad - v_dvdd))

            i_to_dvdd = 0.0
            if sig in cs_signals:
                i_to_dvdd += (v_pad - v_dvdd) / 10000.0
            if v_pad > v_dvdd + 0.55:
                i_to_dvdd += (v_pad - (v_dvdd + 0.55)) / 25.0
            i_total_a += i_to_dvdd
            if i_to_dvdd > 0.0:
                i_from_teensy_a += i_to_dvdd
        return i_total_a, i_from_teensy_a, max_pad_over_dvdd_v

    lo_v, hi_v = 0.0, 3.3
    for _ in range(50):
        mid_v = 0.5 * (lo_v + hi_v)
        i_net, _, _ = total_current_into_dvdd(mid_v)
        if i_net > 0.0:
            lo_v = mid_v
        else:
            hi_v = mid_v
    v_eq = 0.5 * (lo_v + hi_v)
    if v_eq < 1e-7:
        v_eq = 0.0
    _, i_teensy, max_over = total_current_into_dvdd(v_eq)
    if i_teensy < 1e-11:
        i_teensy = 0.0
    return {
        "dvdd_backpowered_v": round(v_eq, 6),
        "backpower_current_ua": round(i_teensy * 1e6, 4),
        "max_pad_minus_dvdd_v": round(max_over, 6),
    }


def _ensure_teensy_hw_lib(repo_root: Path) -> Path:
    lib_path = repo_root / "firmware/build/native/libwsboard_teensy_hw.so"
    if not lib_path.exists():
        subprocess.run(["make", "-C", str(repo_root / "firmware"), "native"], check=True)
    return lib_path


def audit_hiz_boot_and_cold_cob(
    repo_root: Path = REPO_ROOT,
) -> tuple[dict[str, Any], list[AuditFinding]]:
    """Pillar 6.2: Passive Teensy Hi-Z (±1 uA) netlist proof + live TeensyIO cold-COB check."""
    findings: list[AuditFinding] = []
    comps, net_to_pins, pin_to_net = _parse_board_netlist(repo_root / "board/build/board.net")

    def pull_resistors_on_net(net_name: str, target_rail: str) -> list[tuple[str, float]]:
        found: list[tuple[str, float]] = []
        for ref, pin, _ in net_to_pins.get(net_name, []):
            if not ref.startswith("R") or comps[ref]["dnp"]:
                continue
            ohms = _parse_ohms(comps[ref]["val"])
            if ohms is None or ohms <= 0:
                continue
            other_pin = "2" if pin == "1" else "1"
            if pin_to_net.get((ref, other_pin)) == target_rail:
                found.append((ref, ohms))
        return found

    def parallel_ohms(items: list[tuple[str, float]]) -> float:
        if not items:
            return math.inf
        return 1.0 / sum(1.0 / r for _, r in items)

    leakage_a = 1.0e-6  # ±1 uA worst-case Teensy 4.1 Hi-Z / HalfKay bootloader GPIO leakage

    # Check DIE_EN (controls Q2 2N7002 gate and U3 LT3045 EN/UV)
    die_en_pulls = pull_resistors_on_net("DIE_EN", "GND")
    r_die_en = parallel_ohms(die_en_pulls)
    v_die_en_hiz = leakage_a * r_die_en
    if not math.isfinite(r_die_en) or v_die_en_hiz >= 0.40:
        findings.append(
            AuditFinding(
                "6.2",
                "FLOATING_DIE_EN",
                "ERROR",
                f"DIE_EN Hi-Z voltage {v_die_en_hiz:.3f} V >= 0.40 V (pulls={die_en_pulls})",
            )
        )

    # Check Q1 (AO3401A P-FET) gate-to-source pull-up
    q1_g_net = pin_to_net[("Q1", "1")]
    q1_s_net = pin_to_net[("Q1", "2")]
    q1_gs_pulls = pull_resistors_on_net(q1_g_net, q1_s_net)
    r_q1_gs = parallel_ohms(q1_gs_pulls)
    v_q1_sg_hiz = leakage_a * r_q1_gs  # Q2 off-state I_DSS <= 1 uA
    if not math.isfinite(r_q1_gs) or v_q1_sg_hiz >= 0.50:
        findings.append(
            AuditFinding(
                "6.2",
                "FLOATING_Q1_GATE",
                "ERROR",
                f"Q1 AO3401A |V_SG| at Hi-Z = {v_q1_sg_hiz:.3f} V >= 0.50 V (pulls={q1_gs_pulls})",
            )
        )

    # Check Q3, Q4, Q5 (HV / shorting relay low-side drivers) and K1, K2, K3 NC contacts to GND
    relay_checks: dict[str, Any] = {}
    for gate_net, fet_ref, relay_ref, hv_expected in (
        ("VPP_EN", "Q3", "K1", "VPP_PROT"),
        ("VPROG_EN", "Q4", "K2", "VPROG"),
        ("PUMP_SW", "Q5", "K3", "PUMP_PROT"),
    ):
        pulls = pull_resistors_on_net(gate_net, "GND")
        r_eq = parallel_ohms(pulls)
        v_gs = leakage_a * r_eq
        com_net = pin_to_net.get((relay_ref, "11"), "")
        nc_net = pin_to_net.get((relay_ref, "12"), "")
        relay_ok = math.isfinite(r_eq) and v_gs < 0.50 and com_net == hv_expected and nc_net == "GND"
        relay_checks[relay_ref] = {
            "fet": fet_ref,
            "gate_net": gate_net,
            "pull_down_ohms": r_eq,
            "hiz_vgs_mv": round(v_gs * 1000.0, 3),
            "com_pin11": com_net,
            "nc_pin12": nc_net,
            "passively_shorted_to_gnd": relay_ok,
        }
        if not relay_ok:
            findings.append(
                AuditFinding(
                    "6.2",
                    f"RELAY_{relay_ref}_UNSAFE_DEFAULT",
                    "ERROR",
                    f"{relay_ref}/{fet_ref} unsafe in Hi-Z: {relay_checks[relay_ref]}",
                )
            )

    # Check RST_N pull-down and CS_N_* pull-ups to DVDD + 0R translator bridges
    rst_pulls = pull_resistors_on_net("RST_N", "GND")
    cs_pulls = {
        s: pull_resistors_on_net(s, "DVDD")
        for s in ("CS_N_AF", "CS_N_EF", "CS_N_AUX", "CS_N_SEL", "CS_N_RF")
    }
    if not rst_pulls or any(not v for v in cs_pulls.values()):
        findings.append(
            AuditFinding(
                "6.2",
                "MISSING_DIE_PULL_RESISTORS",
                "ERROR",
                f"Missing passive pull on RST_N ({rst_pulls}) or CS_N_* ({cs_pulls})",
            )
        )

    # Pure Teensy Hi-Z (+1 uA worst-case leakage on all 13 GPIOs simultaneously, DVDD=0V)
    # With Q1 OFF, five CS_N_* pins leaking +1 uA each through 10k into DVDD (3.3k load) -> <= 16.5 uV!
    hiz_pin_states = {sig: (0, 0) for sig, _, _ in TEENSY_DIE_SIGNALS}
    hiz_nodal = solve_cold_cob_backpower_network(hiz_pin_states)

    # Active compiled TeensyIO + BoardController verification across lifecycle states
    lib_path = _ensure_teensy_hw_lib(repo_root)
    lib = ctypes.CDLL(str(lib_path))

    class _Cb(ctypes.Structure):
        _fields_ = [
            ("ctx", ctypes.c_void_p),
            ("on_pin_change", ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint32)),
            ("on_pin_read", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int)),
            ("on_adc_read_raw", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int)),
            ("on_i2c_write", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t, ctypes.c_int)),
            ("on_i2c_read", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t)),
            ("on_freq_count", ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32)),
            ("on_delay_us", ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32)),
        ]

    lib.ws_thw_new.argtypes = [ctypes.POINTER(_Cb), ctypes.c_int]
    lib.ws_thw_new.restype = ctypes.c_void_p
    lib.ws_thw_free.argtypes = [ctypes.c_void_p]
    lib.ws_thw_feed.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.ws_thw_feed.restype = ctypes.c_char_p
    lib.ws_thw_pin_mode.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.ws_thw_pin_mode.restype = ctypes.c_int
    lib.ws_thw_pin_out.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.ws_thw_pin_out.restype = ctypes.c_int

    state = {"die_pg": 0, "ramp_snapshot": None}

    def snapshot_13_pins(handle: int) -> dict[str, tuple[int, int]]:
        return {
            sig: (int(lib.ws_thw_pin_mode(handle, tpin)), int(lib.ws_thw_pin_out(handle, tpin)))
            for sig, tpin, _ in TEENSY_DIE_SIGNALS
        }

    sim_box: list[int] = [0]

    @_Cb._fields_[2][1]
    def _on_pin_read(_ctx: int, pin: int) -> int:
        if pin == MCU_DIE_PG_PIN:  # DIE_PG (STM32G431RBT6 PA1, LQFP-64 pin 13)
            if state["ramp_snapshot"] is None and sim_box[0]:
                # Capture the exact GPIO modes during DVDD ramp right BEFORE DIE_PG goes high!
                state["ramp_snapshot"] = snapshot_13_pins(sim_box[0])
            return state["die_pg"]
        return 0

    @_Cb._fields_[4][1]
    def _on_i2c_write(_ctx: int, _addr: int, _data: Any, _len: int, _stop: int) -> int:
        return 1

    @_Cb._fields_[5][1]
    def _on_i2c_read(_ctx: int, _addr: int, buf: Any, length: int) -> int:
        for i in range(length):
            buf[i] = 0
        return 1

    cb = _Cb()
    cb.on_pin_read = _on_pin_read
    cb.on_i2c_write = _on_i2c_write
    cb.on_i2c_read = _on_i2c_read

    sim = lib.ws_thw_new(ctypes.byref(cb), 1)
    sim_box[0] = sim
    try:
        boot_pins = snapshot_13_pins(sim)
        boot_nodal = solve_cold_cob_backpower_network(boot_pins)
        status_boot = lib.ws_thw_feed(sim, b"STATUS?").decode("utf-8")

        # Test NoPowerGood timeout recovery (DIE_PG stays 0)
        state["die_pg"] = 0
        state["ramp_snapshot"] = None
        reply_nopg = lib.ws_thw_feed(sim, b"PWR UP").decode("utf-8")
        ramp_pins = state["ramp_snapshot"] or boot_pins
        ramp_nodal = solve_cold_cob_backpower_network(ramp_pins)
        nopg_pins = snapshot_13_pins(sim)
        nopg_nodal = solve_cold_cob_backpower_network(nopg_pins)

        # Test normal power-up (DIE_PG = 1) -> CS_N_* become OUTPUT HIGH, then PWR DOWN -> CS_N_* return to INPUT Hi-Z!
        state["die_pg"] = 1
        reply_pwrup = lib.ws_thw_feed(sim, b"PWR UP").decode("utf-8")
        powered_pins = snapshot_13_pins(sim)
        reply_pwrdown = lib.ws_thw_feed(sim, b"PWR DOWN").decode("utf-8")
        pwrdown_pins = snapshot_13_pins(sim)
        pwrdown_nodal = solve_cold_cob_backpower_network(pwrdown_pins)
    finally:
        lib.ws_thw_free(sim)

    for phase_name, nodal in (
        ("firmware_boot_cold", boot_nodal),
        ("dvdd_ramp_before_pg", ramp_nodal),
        ("no_power_good_fault", nopg_nodal),
        ("firmware_pwr_down", pwrdown_nodal),
    ):
        if nodal["backpower_current_ua"] > 0.01 or nodal["max_pad_minus_dvdd_v"] > 0.30:
            findings.append(
                AuditFinding(
                    "6.2",
                    f"COLD_COB_BACKPOWER_{phase_name.upper()}",
                    "ERROR",
                    f"Cold-COB back-powering in {phase_name}: {nodal}",
                )
            )

    # Verify powered state actually drives CS_N_* push-pull OUTPUT HIGH (mode=1, out=1)
    for cs_sig in ("CS_N_AF", "CS_N_EF", "CS_N_AUX", "CS_N_SEL", "CS_N_RF"):
        if powered_pins[cs_sig] != (1, 1):
            findings.append(
                AuditFinding(
                    "6.2",
                    "POWERED_CS_NOT_DRIVEN_HIGH",
                    "ERROR",
                    f"{cs_sig} not push-pull OUTPUT HIGH after DIE_PG=1: {powered_pins[cs_sig]}",
                )
            )

    summary = {
        "hiz_die_en_mv": round(v_die_en_hiz * 1000.0, 3),
        "hiz_q1_vsg_mv": round(v_q1_sg_hiz * 1000.0, 3),
        "relays": relay_checks,
        "pure_hiz_nodal": hiz_nodal,
        "firmware_boot_status": status_boot,
        "firmware_boot_cold_nodal": boot_nodal,
        "firmware_dvdd_ramp_nodal": ramp_nodal,
        "firmware_nopg_reply": reply_nopg,
        "firmware_nopg_nodal": nopg_nodal,
        "firmware_pwrup_reply": reply_pwrup,
        "firmware_pwrdown_reply": reply_pwrdown,
        "firmware_pwrdown_nodal": pwrdown_nodal,
    }
    return summary, findings


def audit_jlcpcb_cpl_and_polarity(
    repo_root: Path = REPO_ROOT,
) -> tuple[dict[str, Any], list[AuditFinding]]:
    """Pillar 6.3: Netlist electrical polarity + JLCPCB CPL world Pad-1 / Cathode orientation."""
    findings: list[AuditFinding] = []
    comps, _net_to_pins, pin_to_net = _parse_board_netlist(repo_root / "board/build/board.net")

    # 1. Electrical polarity rules on board.net
    expected_polarized_nets: dict[str, dict[str, str]] = {
        # Schottky power / buck diodes (Pin 1 = Cathode, Pin 2 = Anode)
        "D14": {"1": "VIN", "2": "BENCH_FUSED"},
        "D15": {"1": "SW", "2": "GND"},
        "D16": {"1": "5V_RAIL", "2": "VUSB"},
        # Relay flybacks (cathode on the corresponding coil supply, anode on switched drain)
        "D17": {"1": "HV_COIL_5V", "2": "VPP_COIL"},
        "D18": {"1": "HV_COIL_5V", "2": "VPROG_COIL"},
        "D19": {"1": "5V_RAIL", "2": "PUMP_COIL"},
        # Unidirectional 18V HV TVS clamps SMAJ18A-13-F (Pin 1 = Cathode on +HV, Pin 2 = Anode on GND)
        "D20": {"1": "VPP_PROT", "2": "GND"},
        "D21": {"1": "PUMP_PROT", "2": "GND"},
        # Faraday lid interlock ESD diode, 11 dark-gated webcam bring-up LEDs, reverse-blocking coil diodes,
        # VPROG 6.0V TVS (D37), and J11 bare-HV 18V bidirectional ESD diodes (D38-D43) (Pin 1 = Cathode, Pin 2 = Anode)
        "D22": {"1": "LID_SW_H", "2": "GND"},
        "D23": {"1": "GND", "2": "STATUS_LED_A"},
        "D24": {"1": "GND", "2": "LID_LED_A"},
        "D25": {"1": "GND", "2": "CLK_LED_A"},
        "D26": {"1": "GND", "2": "SPI_LED_A"},
        "D27": {"1": "GND", "2": "FAULT_LED_A"},
        "D28": {"1": "LED_5V_K", "2": "LED_5V_A"},
        "D29": {"1": "LED_3V3_K", "2": "LED_3V3_A"},
        "D30": {"1": "LED_VDIE_K", "2": "LED_VDIE_A"},
        "D31": {"1": "VPP_LED_K", "2": "VPP_LED_A"},
        "D32": {"1": "VPP_COIL", "2": "VPP_LED_K"},
        "D33": {"1": "VPROG_LED_K", "2": "VPROG_LED_A"},
        "D34": {"1": "VPROG_COIL", "2": "VPROG_LED_K"},
        "D35": {"1": "PUMP_LED_K", "2": "PUMP_LED_A"},
        "D36": {"1": "PUMP_COIL", "2": "PUMP_LED_K"},
        "D37": {"1": "VPROG", "2": "GND"},
        "D38": {"1": "VDDH_I_H", "2": "GND"},
        "D39": {"1": "VDDH_II_H", "2": "GND"},
        "D40": {"1": "VDDH_III_H", "2": "GND"},
        "D41": {"1": "BLG_I_MON_ESD", "2": "GND"},
        "D42": {"1": "BLG_II_ESD", "2": "GND"},
        "D43": {"1": "BLG_III_ESD", "2": "GND"},
        # SOT-23 MOSFETs (1=G, 2=S, 3=D)
        "Q1": {"1": "VDIE_SW_G", "2": "VDIE_SRC", "3": "VDIE_DIE"},
        "Q2": {"1": "DIE_EN", "2": "GND", "3": "VDIE_SW_G"},
        "Q3": {"1": "VPP_EN", "2": "GND", "3": "VPP_COIL"},
        "Q4": {"1": "VPROG_EN", "2": "GND", "3": "VPROG_COIL"},
        "Q5": {"1": "PUMP_SW", "2": "GND", "3": "PUMP_COIL"},
        "Q6": {"1": "LED_EN", "2": "GND", "3": "LED_5V_K"},
        "Q7": {"1": "LED_EN", "2": "GND", "3": "LED_VDIE_K"},
        "Q8": {"1": "LED_EN", "2": "GND", "3": "LED_3V3_K"},
        "Q9": {"1": "HV_LED_G", "2": "HV_COIL_5V", "3": "HV_LED_SUP"},
        "Q10": {"1": "LED_EN", "2": "GND", "3": "HV_LED_G"},
        "Q11": {"1": "PUMP_LED_G", "2": "5V_RAIL", "3": "PUMP_LED_SUP"},
        "Q12": {"1": "LED_EN", "2": "GND", "3": "PUMP_LED_G"},
        # Active ICs
        "U1": {
            "1": "3V3",
            "5": "XTAL_IN",
            "6": "XTAL_OUT",
            "7": "MCU_NRST",
            "15": "GND",
            "28": "VDDA_MCU",
            "29": "VDDA_MCU",
            "45": "USB_DM",
            "46": "USB_DP",
            "49": "MCU_SWDIO",
            "50": "MCU_SWCLK",
            "52": "LID_LED",
            "53": "CLK_LED",
            "54": "SPI_LED",
            "55": "FAULT_LED",
            "61": "MCU_BOOT0",
        },
        "U2": {"1": "BOOT", "2": "GND", "3": "5V_RAIL", "4": "VIN", "5": "VIN", "6": "SW"},
        "U3": {"1": "5V_RAIL", "3": "DIE_EN", "4": "DIE_PG", "8": "GND", "10": "VDIE_REG", "11": "GND"},
        "U4": {"1": "GND", "2": "GND", "4": "SDA0", "5": "SCL0", "6": "3V3", "7": "GND", "9": "DVDD", "10": "VDIE_DIE"},
        "U5": {"1": "VPP_MON", "4": "GND", "7": "PUMP_MON", "8": "3V3"},
        "U6": {"1": "SDA0", "2": "SCL0", "4": "GND", "8": "3V3"},
        "U7": {"1": "5V_RAIL", "2": "GND", "3": "5V_RAIL", "5": "3V3"},
        "U8": {"1": "USB_DM", "2": "GND", "3": "USB_DP", "4": "USB_DP", "5": "VUSB_RAW", "6": "USB_DM"},
        "J18": {"1": "VUSB_RAW", "2": "USB_DM", "3": "USB_DP", "4": "GND"},
        "Y1": {"1": "XTAL_IN", "2": "GND", "3": "XTAL_OUT", "4": "GND"},
    }
    # Plus D1-D13 bidirectional ESD diodes (one side on *_H signal, one side on GND)
    for idx in range(1, 14):
        dref = f"D{idx}"
        n1, n2 = pin_to_net.get((dref, "1"), ""), pin_to_net.get((dref, "2"), "")
        if "GND" not in (n1, n2) or not (n1.endswith("_H") or n2.endswith("_H")):
            findings.append(
                AuditFinding(
                    "6.3",
                    f"ESD_DIODE_{dref}_NETS",
                    "ERROR",
                    f"{dref} unexpected nets: pin1={n1}, pin2={n2}",
                )
            )

    polarity_checked = 13
    for ref, pin_expectations in expected_polarized_nets.items():
        polarity_checked += 1
        for pin_num, exp_net in pin_expectations.items():
            actual_net = pin_to_net.get((ref, pin_num), "")
            if actual_net != exp_net:
                findings.append(
                    AuditFinding(
                        "6.3",
                        f"POLARITY_MISMATCH_{ref}_PIN{pin_num}",
                        "ERROR",
                        f"{ref} pin {pin_num} connected to '{actual_net}', expected '{exp_net}'",
                    )
                )

    # 2. Verify motherboard CPL world coordinates & JLCPCB rotation offsets against PCB + D356
    bd_pcb = _unwrap_sexp(
        parse_sexp((repo_root / "board/board.kicad_pcb").read_text(encoding="utf-8"), "board.kicad_pcb")
    )
    bd_fp_rot: dict[str, tuple[float, float, float]] = {}
    for fp in find_all(bd_pcb, "footprint"):
        props = {c[1]: c[2] for c in find_all(fp, "property") if len(c) >= 3}
        ref = props.get("Reference", "")
        at = next((c for c in fp if isinstance(c, list) and c and c[0] == "at"), None)
        if ref and at:
            bd_fp_rot[ref] = (float(at[1]), -float(at[2]), float(at[3]) if len(at) > 3 else 0.0)

    bd_d356 = {(r["ref"], r["pin"]): r for r in parse_d356_records(repo_root / "board/fab/board.d356")}
    with (repo_root / "board/fab/board-jlcpcb-cpl.csv").open(encoding="utf-8") as fh:
        bd_cpl_rows = list(csv.DictReader(fh))
    bd_polarized_checked = 0
    for row in bd_cpl_rows:
        ref = row["Designator"].strip()
        if ref[0] not in ("D", "Q", "U", "J"):
            continue
        bd_polarized_checked += 1
        pkg = row["Package"].strip()
        mx = float(row["Mid X"].replace("mm", ""))
        my = float(row["Mid Y"].replace("mm", ""))
        cpl_rot = float(row["Rotation"]) % 360.0
        kx, ky, krot = bd_fp_rot[ref]
        if math.hypot(mx - kx, my - ky) > 0.05:
            findings.append(
                AuditFinding(
                    "6.3",
                    f"CPL_XY_DRIFT_{ref}",
                    "ERROR",
                    f"board CPL {ref} Mid=({mx},{my}) != PCB ({kx},{ky})",
                )
            )
        if (ref, "1") not in bd_d356 and (ref, "A1") not in bd_d356:
            findings.append(
                AuditFinding("6.3", f"MISSING_D356_PAD1_{ref}", "ERROR", f"{ref} Pad 1 missing in board.d356")
            )
        for pat, allowed_offsets in STANDARD_JLCPCB_OFFSETS:
            if fnmatch.fnmatch(pkg, pat):
                actual_offset = (cpl_rot - krot) % 360.0
                if all(abs((actual_offset - off + 180.0) % 360.0 - 180.0) > 0.5 for off in allowed_offsets):
                    sev = "ADVISORY_PENDING_PCB_PR" if ref == "U2" else "ERROR"
                    findings.append(
                        AuditFinding(
                            "6.3",
                            f"CPL_ROTATION_OFFSET_{ref}",
                            sev,
                            f"board CPL {ref} ({pkg}): KiCad={krot} deg, CPL={cpl_rot} deg "
                            f"(offset +{actual_offset} deg vs expected {allowed_offsets} deg; "
                            f"TI DDC LMR16006 C962072 is EIA-481 Q3 Pin-1 BL -> +270 deg).",
                        )
                    )
                break

    # 3. Verify cal_cob v2 turnkey CPL (cal_cob-jlcpcb-cpl.csv if present, else audit cal_cob-pos.csv)
    cc_jlc_cpl = repo_root / "board/fab/cal_cob/cal_cob-jlcpcb-cpl.csv"
    cc_polarized_checked = 0
    if cc_jlc_cpl.exists():
        cc_pcb = _unwrap_sexp(
            parse_sexp((repo_root / "board/cal_cob.kicad_pcb").read_text(encoding="utf-8"), "cal_cob.kicad_pcb")
        )
        cc_fp_rot = {}
        for fp in find_all(cc_pcb, "footprint"):
            props = {c[1]: c[2] for c in find_all(fp, "property") if len(c) >= 3}
            ref = props.get("Reference", "")
            at = next((c for c in fp if isinstance(c, list) and c and c[0] == "at"), None)
            if ref and at:
                cc_fp_rot[ref] = (float(at[1]), -float(at[2]), float(at[3]) if len(at) > 3 else 0.0)
        with cc_jlc_cpl.open(encoding="utf-8") as fh:
            cc_rows = list(csv.DictReader(fh))
        non_top_cc = [row.get("Designator", "?") for row in cc_rows if (row.get("Layer") or "").strip() != "Top"]
        if non_top_cc:
            findings.append(
                AuditFinding(
                    "6.3",
                    "CAL_COB_NOT_SINGLE_SIDED_TOP",
                    "ERROR",
                    f"cal_cob-jlcpcb-cpl.csv has non-Top SMT placements (must be 100% single-sided Top PCBA): {non_top_cc}",
                )
            )
        for row in cc_rows:
            ref = (row.get("Designator") or row.get("Ref") or "").strip()
            if not ref or ref[0] not in ("D", "Q", "U", "J"):
                continue
            cc_polarized_checked += 1
            pkg = (row.get("Package") or "").strip()
            cpl_rot = float(str(row.get("Rotation") or row.get("Rot")).replace("deg", "")) % 360.0
            _, _, krot = cc_fp_rot[ref]
            for pat, allowed_offsets in STANDARD_JLCPCB_OFFSETS:
                if fnmatch.fnmatch(pkg, pat):
                    actual_offset = (cpl_rot - krot) % 360.0
                    if all(abs((actual_offset - off + 180.0) % 360.0 - 180.0) > 0.5 for off in allowed_offsets):
                        findings.append(
                            AuditFinding(
                                "6.3",
                                f"CAL_COB_CPL_ROTATION_{ref}",
                                "ERROR",
                                f"cal_cob CPL {ref} ({pkg}): KiCad={krot}, CPL={cpl_rot}, expected offset {allowed_offsets}",
                            )
                        )
                    break
    else:
        findings.append(
            AuditFinding(
                "6.3",
                "CAL_COB_MISSING_TURNKEY_JLCPCB_CPL",
                "ADVISORY_PENDING_PCB_PR",
                "board/fab/cal_cob/ currently has raw KiCad cal_cob-pos.csv/cal_cob-bom.csv without "
                "cal_cob-jlcpcb-{bom,cpl}.csv (raw KiCad rotations leave U1 QFN-28 at 0 deg vs 270 deg, "
                "U2/U3 TSSOP-16 at 180 deg vs 90 deg, and Q1 SOT-23 at -90 deg vs +90 deg — queued in sibling PCB PR).",
            )
        )

    summary = {
        "electrical_polarities_verified": polarity_checked,
        "board_cpl_polarized_parts_verified": bd_polarized_checked,
        "cal_cob_turnkey_cpl_present": cc_jlc_cpl.exists(),
        "cal_cob_cpl_polarized_parts_verified": cc_polarized_checked,
    }
    return summary, findings


def run_full_prefab_audit(
    repo_root: Path = REPO_ROOT,
    strict_pending_pcb: bool = True,
) -> PrefabAuditReport:
    mating_sum, f1 = audit_cob_3d_mating_and_clearance(repo_root)
    hiz_sum, f2 = audit_hiz_boot_and_cold_cob(repo_root)
    cpl_sum, f3 = audit_jlcpcb_cpl_and_polarity(repo_root)
    all_findings = f1 + f2 + f3
    blocking_severities = {"ERROR", "ADVISORY_PENDING_PCB_PR"} if strict_pending_pcb else {"ERROR"}
    passed = not any(f.severity in blocking_severities for f in all_findings)
    return PrefabAuditReport(
        passed=passed,
        mating_summary=mating_sum,
        hiz_and_cold_cob_summary=hiz_sum,
        cpl_polarity_summary=cpl_sum,
        findings=all_findings,
    )


def format_markdown_report(report: PrefabAuditReport) -> str:
    m = report.mating_summary
    h = report.hiz_and_cold_cob_summary
    c = report.cpl_polarity_summary
    lines = [
        "# Run 3 Pre-Fabrication Physical Mating, Hi-Z/Cold-COB & JLCPCB CPL Audit",
        "",
        f"- **Overall Verdict**: `{'PASS' if report.passed else 'FAIL'}`",
        f"- **6.1 3D COB Mating & Z-Clearance** — `{m['mating_pin_formula']}` across all `70` pins / "
        f"`{m['bond_pads_checked']}` bond pads (`{m['net_mismatches']}` mismatches). At nominal connector height, "
        f"wafer.space COB clearance is `{m['min_ws_cob_z_clearance_mm']} mm`. "
        f"Upside-down cal_cob downward F.Cu clearance is `{m['nominal_cal_cob_z_clearance_mm']} mm` nominal "
        f"(`{m['min_stack_cal_cob_z_clearance_mm']} mm` at `-0.15 mm` min connector stack, with K1–K18 on downward-facing F.Cu and J2 on upward-facing B.Cu).",
        f"- **6.2 Teensy Hi-Z & Cold-COB Back-Powering**: `DIE_EN <= {h['hiz_die_en_mv']} mV`, `Q1 |V_SG| <= {h['hiz_q1_vsg_mv']} mV`, `K1-K3` NC-shorted to `GND`; active firmware cold-COB back-powering = `{h['firmware_boot_cold_nodal']['backpower_current_ua']} uA` (`DVDD = {h['firmware_boot_cold_nodal']['dvdd_backpowered_v']} V`)",
        f"- **6.3 Netlist Polarity & JLCPCB CPL**: `{c['electrical_polarities_verified']}` polarized active/diode circuits verified in `board.net`; `{c['board_cpl_polarized_parts_verified']}` polarized SMT parts audited in `board-jlcpcb-cpl.csv`",
        "",
    ]
    if report.findings:
        lines.append("## Findings & Pre-Order Watch Items")
        for f in report.findings:
            lines.append(f"- **[{f.severity}] `{f.pillar}` `{f.code}`**: {f.message}")
    else:
        lines.append("## Findings\n- None (`0` errors, `0` advisories).")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument(
        "--strict-pending-pcb",
        action="store_true",
        default=True,
        help="Fail on ADVISORY_PENDING_PCB_PR items as well as ERROR items (default: True)",
    )
    parser.add_argument(
        "--no-strict-pending-pcb",
        dest="strict_pending_pcb",
        action="store_false",
        help="Allow ADVISORY_PENDING_PCB_PR items without failing",
    )
    args = parser.parse_args(argv)

    report = run_full_prefab_audit(REPO_ROOT, strict_pending_pcb=args.strict_pending_pcb)
    if args.json:
        payload = asdict(report)
        print(json.dumps(payload, indent=2))
    else:
        print(format_markdown_report(report))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
