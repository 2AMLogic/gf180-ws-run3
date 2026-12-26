#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the 66.0 x 57.0 mm Active SPI + Guarded Jumper-Selected ``cal_cob`` v2.

Emits ``board/cal_cob.kicad_pcb``, ``board/cal_cob.kicad_dru``, and
``board/cal_cob.kicad_pro`` deterministically from ``docs/board/pinmap.csv``
using the Python standard library only, and (with ``--fab``) invokes
``kicad-cli`` to verify 0-violation ``--severity-all`` DRC and emit JLCPCB-ready
Gerbers, Excellon drills, BOM, pick-and-place CPL, IPC-D-356A netlist, and PCB
PDF under ``board/fab/cal_cob/``.

Architecture ("Surrogate Silicon Metrology Mezzanine"):
  * Overhanging 66.0 x 57.0 mm 4-layer 1.6 mm ENIG mezzanine card. Every SMD part sits
    on F.Cu; the 0.1-inch THT headers J2..J6 insert from B.Cu so their pins point up
    when the card is mated upside-down onto the 4.0 mm J1.
  * ``J1`` (``HC-PBB40C-70DP-0.4V-02``, LCSC C19089236) at (34.50, 50.50) rotated 180 deg
    mates over ``board/board.kicad_pcb``'s 0-component keepout (X=84.5..150.5, Y=23.5..80.5).
  * Guarded bare-ENIG metrology bay (``GUARD_KEEPOUT_POLY``, zero ``In1.Cu`` ``GND``
    plane underneath, 4-layer stitched ``GUARD`` ring):
      - Permanent standards, with no switch or jumper in the path:
          * ``S4`` (and ``F3``, ``S3``): guarded open
          * ``F4``: ``C5 = 10.0 pF 1% C0G`` -> ``GND``
          * ``F1``: ``R1 + R31..R34 = 5 x 10 Gohm = 50 Gohm`` (then 0 ohm ``R35..R39``) -> ``GND``
          * ``F2``: ``R5 = 1.00 Gohm`` -> ``GND``
        ``R1`` and ``R5`` sit on the lines the two SMU channels already drive, so no cable
        moves are needed; both are too large to disturb the jumper-selected standards.
      - Standards on ``F1/S1/F2/S2``, selected by moving four color-coded shunts:
          * ``J3`` ``SHORT`` (red): 4-wire solid-copper ``KELVIN_STAR``
          * ``J4`` ``1K`` (yellow): ``F1 -> R2 (22R) -> S1 -> R3 (1.000k 0.05%) -> S2 -> R4 (22R) -> F2``
          * ``J5`` ``100PF`` (blue): ``F1/S1 <-> C4 (100.0 pF +/-1% C0G) <-> F2/S2``
          * ``J6`` ``NMOS`` (green): ``Q1`` (``BSS138``: ``D=F1/S1, G=F2/S2, S=GND``)
          * no shunts: only ``R1`` on ``F1`` and ``R5`` on ``F2``
        Nothing on the board senses the shunts: the operator confirms them by eye.
  * Active SPI MCU (strictly outside ``GUARD_KEEPOUT_POLY``): ``U1`` (``STM32G031G8U6``,
    LCSC C432211), SWD header ``J2`` and the software-darkenable ``SPI_ACT`` LED ``D1``.
  * Complete Analog SMA, HV & Supply Qualification Loads:
      - ``IREF`` (``R17 = 100.0k 0.1%``), ``VCLAMP`` (``R18 = 10.00k 0.1%``)
      - ``VDDH_I / II / III`` (``R14 = 10.0k / R15 = 20.0k / R16 = 49.9k 0.1%``)
      - ``VPP`` (``R6 = 100k 0805``, >= 0.50 mm HV clearance), ``VPROG`` (``R7 = 220R 1206``),
        ``PUMP_OUT`` (``R8 = 100k -> DVDD``), ``DVDD`` (``C1 = 1u`` + ``R9 = 3.30k 0.1%``),
        ``VDD`` (``C2 = 1u`` + ``R13 = 10.0k 0.1%``), and 3 asymmetric fiducials ``FID1..FID3``.
"""

from __future__ import annotations

import argparse
import collections
import csv
import heapq
import io
import json
import math
import re
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_fab_export import KicadCliRunner, export_pcb_fabrication  # noqa: E402
from kicad_footprint import resolve_footprint_path  # noqa: E402
from kicad_sexp import SexpError, block, find_all, parse_sexp  # noqa: E402
from pcb_common import jlcpcb_rotation, point_in_poly, regular_ngon, seg_dist_sq  # noqa: E402
import board_netlist_check as bnc  # noqa: E402

BOARD_DIR = REPO_ROOT / "board"
LIB_DIR = BOARD_DIR / "lib"
PINMAP_FILE = REPO_ROOT / "docs/board/pinmap.csv"
UPSTREAM_SCH = REPO_ROOT / "docs/board/upstream/motherboards.kicad_sch"
FAB_DIR = BOARD_DIR / "fab" / "cal_cob"

CAL_COB_W = 66.0
CAL_COB_H = 57.00
EDGE_PULLBACK = 0.40

PLUG_FP = "Connector_Mezzanine:CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02"
PLUG_X = 34.50
PLUG_Y = 50.50
PLUG_ROT = 180.0

D1_X, D1_Y = 62.15, 7.90
D1_PLANE_CLEAR_RADIUS = 0.95

JUMPER_FP = "Connector_PinHeader_2.54mm:PinHeader_2x04_P2.54mm_Vertical"
MCU_FP = "Package_DFN_QFN:QFN-28_4x4mm_P0.5mm"
SWD_FP = "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical"
LED_FP = "LED_SMD:LED_0603_1608Metric"
NMOS_FP = "Package_TO_SOT_SMD:SOT-23"

# Guarded metrology keepout polygon (zero In1.Cu GND plane underneath; bare-ENIG GUARD perimeter)
GUARD_KEEPOUT_POLY: tuple[tuple[float, float], ...] = (
    (17.92, 2.25),
    (41.58, 2.25),
    (41.58, 43.70),
    (36.00, 43.70),
    (36.00, 46.85),
    (31.50, 46.85),
    (31.50, 49.80),
    (17.92, 49.80),
)

# The 50 Gohm standard on F1 is five 10 Gohm resistors in series, followed by five 1206 positions fitted with 0 ohm
# links. Ten 10 Gohm parts in the same positions make 100 Gohm, so the layout keeps the clearances that needs.
# (ref, x, y, rotation, pad 1 net, pad 2 net)
# R1 straddles the GUARD wall; the rest run north, west and south through the empty west side to GND at R39.
# GUARD (at the F1 potential) stays at the F1 end only: beside a middle node it would feed current into the chain.
R1_CHAIN: tuple[tuple[str, float, float, float, str, str], ...] = (
    ("R1", 18.00, 38.00, 0.0, "R1_N1", "F1"),
    ("R31", 12.50, 36.5375, 90.0, "R1_N1", "R1_N2"),
    ("R32", 12.50, 31.5375, 90.0, "R1_N2", "R1_N3"),
    ("R33", 12.50, 26.5375, 90.0, "R1_N3", "R1_N4"),
    ("R34", 12.50, 21.5375, 90.0, "R1_N4", "R1_N5"),
    ("R35", 9.00, 17.00, 180.0, "R1_N5", "R1_N6"),
    ("R36", 5.50, 21.5375, 270.0, "R1_N6", "R1_N7"),
    ("R37", 5.50, 26.5375, 270.0, "R1_N7", "R1_N8"),
    ("R38", 5.50, 31.5375, 270.0, "R1_N8", "R1_N9"),
    ("R39", 5.50, 36.5375, 270.0, "R1_N9", "GND"),
)
# Positions fitted with 10 Gohm; the others get 0 ohm links.
R1_CHAIN_10G = frozenset(("R1", "R31", "R32", "R33", "R34"))
# F.Cu corner of the two nodes whose pads are not in line with each other.
R1_CHAIN_CORNERS = {"R1_N5": (12.50, 17.00), "R1_N6": (5.50, 17.00)}
# No pour on any layer, and no routing on the inner and bottom layers, around the middle nodes.
R1_CHAIN_KEEPOUT_POLY: tuple[tuple[float, float], ...] = (
    (2.10, 13.50),
    (15.40, 13.50),
    (15.40, 35.50),
    (17.55, 35.50),
    (17.55, 40.60),
    (8.20, 40.60),
    (8.20, 38.30),
    (2.10, 38.30),
)

# Jumper boxes, south to north. Pins stand on B.Cu, which faces up once mated.
# Each box is a 2x4 header: odd pins (south row) carry S1, F1, F2, S2 from east to west and
# even pins (north row) carry the standard. Four shunts in ONE box select that standard.
JUMPER_COLUMNS_X = {"S2": 24.50, "F2": 27.04, "F1": 29.58, "S1": 32.12}
JUMPER_PITCH = 2.54
JUMPER_BOXES: tuple[tuple[str, str, str, float, dict[str, str]], ...] = (
    ("J3", "SHORT", "RED", 42.00, {"S1": "KELVIN_STAR", "F1": "KELVIN_STAR", "F2": "KELVIN_STAR", "S2": "KELVIN_STAR"}),
    ("J4", "1K", "YELLOW", 33.00, {"S1": "KB_S1", "F1": "KB_F1", "F2": "KB_F2", "S2": "KB_S2"}),
    ("J5", "100PF", "BLUE", 22.50, {"S1": "C4_H", "F1": "C4_H", "F2": "C4_L", "S2": "C4_L"}),
    ("J6", "NMOS", "GREEN", 12.00, {"S1": "Q1_D", "F1": "Q1_D", "F2": "Q1_G", "S2": "Q1_G"}),
)

FIDUCIALS: tuple[tuple[str, float, float], ...] = (
    ("FID1", 63.55, 2.40),
    ("FID2", 64.00, 54.50),
    ("FID3", 1.75, 55.00),
)
FIDUCIAL_KEEP_RAD = 1.25

GUARDED_ANALOG_NETS: frozenset[str] = frozenset(
    {
        "F1",
        "S1",
        "F2",
        "S2",
        "F3",
        "S3",
        "F4",
        "S4",
        "KELVIN_STAR",
        "KB_F1",
        "KB_S1",
        "KB_S2",
        "KB_F2",
        "C4_H",
        "C4_L",
        "Q1_D",
        "Q1_G",
    }
)

ALL_CU_LAYERS = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")
UUID_NAMESPACE = uuid.UUID("e419c7b2-3d8a-4e51-9a64-2f0b8c7d1e35")


class CalCobError(Exception):
    """Raised when calibration COB generation or validation fails."""


def uid(key: str) -> str:
    return str(uuid.uuid5(UUID_NAMESPACE, key))


def fmt(v: float) -> str:
    v = round(float(v), 4)
    if abs(v) < 1e-9:
        v = 0.0
    return f"{v:.4f}".rstrip("0").rstrip(".")


def poly_edge_dist(x: float, y: float, poly: tuple[tuple[float, float], ...]) -> float:
    best = float("inf")
    for i in range(len(poly)):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % len(poly)]
        d2 = seg_dist_sq(ax, ay, bx, by, x, y)
        if d2 < best:
            best = d2
    return math.sqrt(best)


def pad_world(fx: float, fy: float, frot_deg: float, lx: float, ly: float) -> tuple[float, float]:
    th = math.radians(frot_deg)
    c, s = math.cos(th), math.sin(th)
    return (round(fx + lx * c + ly * s, 4), round(fy - lx * s + ly * c, 4))


@dataclass
class Segment:
    x1: float
    y1: float
    x2: float
    y2: float
    width: float
    layer: str
    net: str


@dataclass
class Via:
    x: float
    y: float
    size: float
    drill: float
    net: str


@dataclass
class PlacedPart:
    ref: str
    value: str
    fp_id: str
    x: float
    y: float
    rot: float
    side: str
    pad_nets: dict[str, str]
    datasheet: str = ""
    description: str = ""
    lcsc: str = ""
    excl_bom: bool = False


def footprint_path(fp_id: str, lib_dir: Path = LIB_DIR) -> Path:
    try:
        return resolve_footprint_path(fp_id, lib_dir)
    except FileNotFoundError as error:
        raise CalCobError(f"footprint not found: {fp_id}") from error


def extract_part_pads(
    part: PlacedPart, parsed_cache: dict[str, list[tuple[str, float, float, float, float, bool]]]
) -> list[dict[str, object]]:
    """Return world pad geometries ``(num, wx, wy, w, h, layer, net, is_tht)`` for ``part``."""
    if part.fp_id not in parsed_cache:
        tree = parse_sexp(
            footprint_path(part.fp_id).read_text(encoding="utf-8"), part.fp_id
        )[0]
        raw_pads: list[tuple[str, float, float, float, float, bool]] = []
        for pad in find_all(tree, "pad"):
            pnum = pad[1]
            layers_blk = next(
                (x for x in pad[1:] if isinstance(x, list) and x and x[0] == "layers"), None
            )
            if not layers_blk or not any(".Cu" in str(t) for t in layers_blk[1:]):
                continue
            is_tht = "*.Cu" in {str(t) for t in layers_blk[1:]}
            pat = next(x for x in pad[1:] if isinstance(x, list) and x and x[0] == "at")
            psz = next(x for x in pad[1:] if isinstance(x, list) and x and x[0] == "size")
            raw_pads.append(
                (pnum, float(pat[1]), float(pat[2]), float(psz[1]), float(psz[2]), is_tht)
            )
        parsed_cache[part.fp_id] = raw_pads

    out: list[dict[str, object]] = []
    rot_rad = round(part.rot) % 180
    for pnum, lx, ly, sx, sy, is_tht in parsed_cache[part.fp_id]:
        eff_ly = -ly if part.side == "B.Cu" else ly
        wx, wy = pad_world(part.x, part.y, part.rot, lx, eff_ly)
        w, h = (sy, sx) if rot_rad == 90 else (sx, sy)
        out.append(
            {
                "ref": part.ref,
                "num": pnum,
                "wx": wx,
                "wy": wy,
                "w": w,
                "h": h,
                "layer": part.side,
                "net": part.pad_nets.get(pnum, ""),
                "is_tht": is_tht,
            }
        )
    return out


def format_footprint(part: PlacedPart, net_ids: dict[str, int], cache: dict[str, str]) -> str:
    if part.fp_id not in cache:
        cache[part.fp_id] = footprint_path(part.fp_id).read_text(encoding="utf-8")
    raw = cache[part.fp_id]

    raw = re.sub(r'^\(footprint\s+"[^"]+"', f'(footprint "{part.fp_id}"', raw, count=1)
    raw = re.sub(r"\n\t+\(version\s+[^\)]+\)", "", raw, count=1)
    raw = re.sub(r"\n\t+\(generator\s+[^\)]+\)", "", raw, count=1)
    raw = re.sub(r"\n\t+\(generator_version\s+[^\)]+\)", "", raw, count=1)

    uuid_seq = 0

    def _resalt(_m: re.Match[str]) -> str:
        nonlocal uuid_seq
        uuid_seq += 1
        return f'(uuid "{uid(f"fp:{part.ref}:u:{uuid_seq}")}")'

    raw = re.sub(r'\(uuid\s+"[^"]+"\)', _resalt, raw)

    if part.side == "B.Cu":
        for a, b in (
            ("F.Cu", "B.Cu"),
            ("F.Mask", "B.Mask"),
            ("F.Paste", "B.Paste"),
            ("F.SilkS", "B.SilkS"),
            ("F.CrtYd", "B.CrtYd"),
            ("F.Fab", "B.Fab"),
            ("F.Adhes", "B.Adhes"),
        ):
            raw = (
                raw.replace(f'"{a}"', f'"__FLIP_{b}__"')
                .replace(f'"{b}"', f'"{a}"')
                .replace(f'"__FLIP_{b}__"', f'"{b}"')
            )

        def neg_y(m: re.Match[str]) -> str:
            tag, lx, ly, rest = m.group(1), float(m.group(2)), -float(m.group(3)), m.group(4) or ""
            return f"({tag} {fmt(lx)} {fmt(ly)}{rest})"

        raw = re.sub(
            r"\((at|start|end|center|mid|xy)\s+([-\d.]+)\s+([-\d.]+)(\s+[-\d.]+)?\)",
            neg_y,
            raw,
        )
        raw = raw.replace("(effects", "(effects\n\t\t\t(justify mirror)")

    at_str = (
        f"(at {fmt(part.x)} {fmt(part.y)})"
        if part.rot == 0
        else f"(at {fmt(part.x)} {fmt(part.y)} {fmt(part.rot)})"
    )
    fp_uid = uid(f"fp:{part.ref}")
    meta = (
        f'\n\t(layer "{part.side}")'
        f'\n\t(uuid "{fp_uid}")'
        f"\n\t{at_str}"
        f'\n\t(path "/{fp_uid}")'
    )
    raw = re.sub(rf'\n\t+\(layer\s+"{re.escape(part.side)}"\)', meta, raw, count=1)

    rm = re.search(r'\(property\s+"Reference"', raw)
    if rm:
        rblk = block(raw, rm.start())
        rblk_new = re.sub(
            r'(\(property\s+"Reference"\s+)"[^"]*"', f'\\1"{part.ref}"', rblk, count=1
        )
        silk_lyr = "B.SilkS" if part.side == "B.Cu" else "F.SilkS"
        if "(hide yes)" not in rblk_new:
            rblk_new = rblk_new.replace(
                f'(layer "{silk_lyr}")', f'(layer "{silk_lyr}")\n\t\t(hide yes)', 1
            )
        ruid = uid(f"fp:{part.ref}:ref")
        if "(uuid " in rblk_new:
            rblk_new = re.sub(r'\(uuid\s+"[^"]+"\)', f'(uuid "{ruid}")', rblk_new, count=1)
        else:
            rblk_new = rblk_new.replace(
                f'(layer "{silk_lyr}")', f'(layer "{silk_lyr}")\n\t\t(uuid "{ruid}")', 1
            )
        raw = raw[: rm.start()] + rblk_new + raw[rm.start() + len(rblk) :]

    vm = re.search(r'\(property\s+"Value"', raw)
    if vm:
        vblk = block(raw, vm.start())
        esc_val = part.value.replace('"', '\\"')
        vblk_new = re.sub(
            r'(\(property\s+"Value"\s+)"[^"]*"',
            lambda _m: _m.group(1) + f'"{esc_val}"',
            vblk,
            count=1,
        )
        vuid = uid(f"fp:{part.ref}:val")
        if "(uuid " in vblk_new:
            vblk_new = re.sub(r'\(uuid\s+"[^"]+"\)', f'(uuid "{vuid}")', vblk_new, count=1)
        else:
            vblk_new = vblk_new[:-1] + f'\n\t\t(uuid "{vuid}")\n\t)'
        if part.lcsc:
            fab_lyr = "B.Fab" if part.side == "B.Cu" else "F.Fab"
            mir = "\n\t\t\t(justify mirror)" if part.side == "B.Cu" else ""
            luid = uid(f"fp:{part.ref}:lcsc")
            vblk_new += (
                f'\n\t(property "LCSC" "{part.lcsc}"'
                "\n\t\t(at 0 0 0)"
                f'\n\t\t(layer "{fab_lyr}")'
                "\n\t\t(hide yes)"
                f'\n\t\t(uuid "{luid}")'
                f"\n\t\t(effects (font (size 1 1) (thickness 0.15)){mir})"
                "\n\t)"
            )
        raw = raw[: vm.start()] + vblk_new + raw[vm.start() + len(vblk) :]

    out = []
    pos = 0
    pad_idx = 0
    for pm in re.finditer(r'\(pad\s+"([^"]*)"', raw):
        if pm.start() < pos:
            continue
        out.append(raw[pos : pm.start()])
        pblk = block(raw, pm.start())
        pos = pm.start() + len(pblk)
        pnum = pm.group(1)
        pad_idx += 1

        def fix_at(am: re.Match[str]) -> str:
            px, py = am.group(1), am.group(2)
            pa = float(am.group(3)) if am.group(3) else 0.0
            na = (pa + part.rot) % 360
            return f"(at {px} {py})" if na == 0 else f"(at {px} {py} {fmt(na)})"

        pblk = re.sub(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)", fix_at, pblk, count=1)
        pblk = re.sub(r'\s*\(uuid\s+"[^"]+"\)', "", pblk)
        ins = ""
        if pnum and ".Cu" in pblk and pnum in part.pad_nets and part.pad_nets[pnum]:
            nname = part.pad_nets[pnum]
            nid = net_ids[nname]
            ins += f'\n\t\t(net {nid} "{nname}")'
        puid = uid(f"pad:{part.ref}:{pnum}:{pad_idx}")
        ins += f'\n\t\t(uuid "{puid}")'
        pblk = pblk[:-1] + ins + "\n\t)"
        out.append(pblk)
    out.append(raw[pos:])
    raw = "".join(out)
    if part.ref in R1_CHAIN_10G:
        raw = raw.replace("R_1206_3216Metric.wrl", "R_1206_3216Metric_HVC.wrl")
    elif part.ref in {"C3", "C5"}:
        raw = raw.replace("C_0603_1608Metric.wrl", "C_0603_1608Metric_Porcelain.wrl")
    return "\n".join("\t" + line for line in raw.strip().splitlines())


def cob_plug_pad_world(cob_pin: int) -> tuple[float, float]:
    """Return exact (wx, wy) on cal_cob F.Cu for 70DP plug pin ``cob_pin`` (1..70)."""
    if 1 <= cob_pin <= 35:
        lx = -6.8 + (cob_pin - 1) * 0.4
        ly = 1.355
    elif 36 <= cob_pin <= 70:
        lx = 6.8 - (cob_pin - 36) * 0.4
        ly = -1.355
    else:
        raise CalCobError(f"invalid COB pin {cob_pin}")
    return pad_world(PLUG_X, PLUG_Y, PLUG_ROT, lx, ly)


def load_cob_pin_nets() -> dict[int, str]:
    """Map COB mezzanine pin (1..70) -> calibration mezzanine net name from pinmap.csv."""
    rows = bnc.read_pinmap(PINMAP_FILE)
    grounds = bnc.ground_pins(UPSTREAM_SCH.read_text(encoding="utf-8"))
    cob_nets: dict[int, str] = {}
    for g_mb in grounds:
        cob_nets[71 - g_mb] = "GND"
    for row in rows:
        mb_pin = row["board_mezzanine_pin"]
        cob_pin = 71 - mb_pin
        if int(row["cob_mezzanine_pin"]) != cob_pin:
            raise CalCobError(f"pinmap mirror mismatch at board pin {mb_pin}")
        net = row["net"].strip()
        if net:
            cob_nets[cob_pin] = net
    return cob_nets


class _GridRouter:
    """Deterministic 2-layer (``F.Cu``, ``In2.Cu``) Manhattan obstacle-aware router."""

    STEP = 0.25

    def __init__(self, width_mm: float, height_mm: float) -> None:
        self.nx = int(round(width_mm / self.STEP)) + 1
        self.ny = int(round(height_mm / self.STEP)) + 1
        # Map (layer_idx, gx, gy) -> set of owner net names occupying cell + track clearance
        self.occ: list[list[list[set[str]]]] = [
            [[set() for _ in range(self.ny)] for _ in range(self.nx)] for _ in range(2)
        ]
        # Exact via-center exclusion grid (radius = via_rad 0.225 + 0.20 clearance = 0.425 mm)
        self.via_forbid: list[list[set[str]]] = [
            [set() for _ in range(self.ny)] for _ in range(self.nx)
        ]

    def _to_grid(self, x: float, y: float) -> tuple[int, int]:
        gx = max(0, min(self.nx - 1, int(round(x / self.STEP))))
        gy = max(0, min(self.ny - 1, int(round(y / self.STEP))))
        return gx, gy

    def mark_box(
        self, layer_idx: int, x0: float, y0: float, x1: float, y1: float, owner: str, margin: float
    ) -> None:
        ix0 = max(0, int(math.floor((min(x0, x1) - margin) / self.STEP)))
        ix1 = min(self.nx - 1, int(math.ceil((max(x0, x1) + margin) / self.STEP)))
        iy0 = max(0, int(math.floor((min(y0, y1) - margin) / self.STEP)))
        iy1 = min(self.ny - 1, int(math.ceil((max(y0, y1) + margin) / self.STEP)))
        grid = self.occ[layer_idx]
        for ix in range(ix0, ix1 + 1):
            col = grid[ix]
            for iy in range(iy0, iy1 + 1):
                col[iy].add(owner)
        # Forbid ALL via centers within 0.35 mm of any SMD pad (strict zero-VIPPO dogbone DFM!)
        no_vippo = 0.35
        nx0 = max(0, int(math.floor((min(x0, x1) - no_vippo) / self.STEP)))
        nx1 = min(self.nx - 1, int(math.ceil((max(x0, x1) + no_vippo) / self.STEP)))
        ny0 = max(0, int(math.floor((min(y0, y1) - no_vippo) / self.STEP)))
        ny1 = min(self.ny - 1, int(math.ceil((max(y0, y1) + no_vippo) / self.STEP)))
        for ix in range(nx0, nx1 + 1):
            vcol = self.via_forbid[ix]
            for iy in range(ny0, ny1 + 1):
                vcol[iy].add("__PAD_NO_VIPPO__")
        # Also forbid different-net via centers within 0.225 + 0.215 = 0.44 mm of this pad box
        v_m = 0.44
        vx0 = max(0, int(math.floor((min(x0, x1) - v_m) / self.STEP)))
        vx1 = min(self.nx - 1, int(math.ceil((max(x0, x1) + v_m) / self.STEP)))
        vy0 = max(0, int(math.floor((min(y0, y1) - v_m) / self.STEP)))
        vy1 = min(self.ny - 1, int(math.ceil((max(y0, y1) + v_m) / self.STEP)))
        for ix in range(vx0, vx1 + 1):
            vcol = self.via_forbid[ix]
            for iy in range(vy0, vy1 + 1):
                vcol[iy].add(owner)

    def mark_seg(
        self,
        layer_idx: int,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        owner: str,
        radius: float,
        *,
        via_radius: float | None = None,
    ) -> None:
        v_rad = (radius + 0.16) if via_radius is None else via_radius
        max_r = max(radius, v_rad)
        r2 = radius * radius
        vr2 = v_rad * v_rad
        ix0 = max(0, int(math.floor((min(x1, x2) - max_r) / self.STEP)))
        ix1 = min(self.nx - 1, int(math.ceil((max(x1, x2) + max_r) / self.STEP)))
        iy0 = max(0, int(math.floor((min(y1, y2) - max_r) / self.STEP)))
        iy1 = min(self.ny - 1, int(math.ceil((max(y1, y2) + max_r) / self.STEP)))
        grid = self.occ[layer_idx]
        for ix in range(ix0, ix1 + 1):
            wx = ix * self.STEP
            col = grid[ix]
            vcol = self.via_forbid[ix]
            for iy in range(iy0, iy1 + 1):
                wy = iy * self.STEP
                d2 = seg_dist_sq(x1, y1, x2, y2, wx, wy)
                if d2 <= r2:
                    col[iy].add(owner)
                if d2 <= vr2:
                    vcol[iy].add(owner)

    def mark_via(self, x: float, y: float, owner: str, radius: float) -> None:
        v_rad = max(radius + 0.22, 0.72)
        for lyr in (0, 1):
            self.mark_seg(lyr, x, y, x, y, owner, radius, via_radius=v_rad)

    def mark_via_forbid_seg(
        self, x1: float, y1: float, x2: float, y2: float, owner: str, v_rad: float = 0.48
    ) -> None:
        vr2 = v_rad * v_rad
        ix0 = max(0, int(math.floor((min(x1, x2) - v_rad) / self.STEP)))
        ix1 = min(self.nx - 1, int(math.ceil((max(x1, x2) + v_rad) / self.STEP)))
        iy0 = max(0, int(math.floor((min(y1, y2) - v_rad) / self.STEP)))
        iy1 = min(self.ny - 1, int(math.ceil((max(y1, y2) + v_rad) / self.STEP)))
        for ix in range(ix0, ix1 + 1):
            wx = ix * self.STEP
            vcol = self.via_forbid[ix]
            for iy in range(iy0, iy1 + 1):
                wy = iy * self.STEP
                if seg_dist_sq(x1, y1, x2, y2, wx, wy) <= vr2:
                    vcol[iy].add(owner)

    def _cell_allowed(
        self,
        lyr: int,
        gx: int,
        gy: int,
        net: str,
        is_guarded: bool,
        is_hv: bool,
    ) -> bool:
        wx, wy = gx * self.STEP, gy * self.STEP
        margin_edge = 0.75 if is_hv else 0.55
        if not (margin_edge <= wx <= CAL_COB_W - margin_edge and margin_edge <= wy <= CAL_COB_H - margin_edge):
            return False
        in_guard = point_in_poly(wx, wy, GUARD_KEEPOUT_POLY)
        if is_guarded != in_guard:
            return False
        if poly_edge_dist(wx, wy, GUARD_KEEPOUT_POLY) < 0.42:
            return False
        for _fref, fx, fy in FIDUCIALS:
            if (wx - fx) ** 2 + (wy - fy) ** 2 <= (FIDUCIAL_KEEP_RAD + 0.35) ** 2:
                return False
        if lyr == 1 and (wx - D1_X) ** 2 + (wy - D1_Y) ** 2 <= 1.15 ** 2:
            return False
        owners = self.occ[lyr][gx][gy]
        if owners and any(o != net for o in owners):
            return False
        if is_hv:
            # Extra HV halo check (0.55 mm around cell)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nx_, ny_ = gx + dx, gy + dy
                    if 0 <= nx_ < self.nx and 0 <= ny_ < self.ny:
                        ow2 = self.occ[lyr][nx_][ny_]
                        if ow2 and any(o != net for o in ow2):
                            return False
        return True

    def _via_allowed(
        self,
        gx: int,
        gy: int,
        net: str,
        is_guarded: bool,
        is_hv: bool,
        existing_vias: list[Via],
    ) -> bool:
        if not (
            self._cell_allowed(0, gx, gy, net, is_guarded, is_hv)
            and self._cell_allowed(1, gx, gy, net, is_guarded, is_hv)
        ):
            return False
        wx, wy = gx * self.STEP, gy * self.STEP
        # Enforce JLCPCB 4-layer drill-to-drill spacing: >= 0.50 mm edge-to-edge (>= 0.75 mm c-c for 0.25 mm drills)
        # between different nets, and >= 0.25 mm edge-to-edge (>= 0.50 mm c-c) on same net.
        if any(
            (v.x - wx) ** 2 + (v.y - wy) ** 2 < (0.76**2 if v.net != net else 0.50**2)
            and (abs(v.x - wx) > 1e-4 or abs(v.y - wy) > 1e-4)
            for v in existing_vias
        ):
            return False
        vow = self.via_forbid[gx][gy]
        if vow and any(o != net for o in vow):
            return False
        if is_hv:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nx_, ny_ = gx + dx, gy + dy
                    if 0 <= nx_ < self.nx and 0 <= ny_ < self.ny:
                        vow2 = self.via_forbid[nx_][ny_]
                        if vow2 and any(o != net for o in vow2):
                            return False
        return True

    def route_net(
        self,
        net: str,
        terminals: list[tuple[int, float, float]],
        *,
        width: float,
        segments: list[Segment],
        vias: list[Via],
    ) -> None:
        if len(terminals) < 2:
            return
        is_guarded = net in GUARDED_ANALOG_NETS
        is_hv = net == "VPP"
        halo = 0.62 if is_hv else (width / 2.0 + 0.24)
        via_halo = 0.72 if is_hv else 0.48
        layer_names = ("F.Cu", "In2.Cu")

        # Snap each terminal to nearest valid grid node and add short exact stub if off-grid
        tree_nodes: set[tuple[int, int, int]] = set()
        snapped_terms: list[tuple[int, int, int]] = []
        for lyr, tx, ty in terminals:
            gx0, gy0 = self._to_grid(tx, ty)
            chosen: tuple[int, int] | None = None
            best_d2 = float("inf")
            for rad in range(0, 5):
                for dx in range(-rad, rad + 1):
                    for dy in range(-rad, rad + 1):
                        gx, gy = gx0 + dx, gy0 + dy
                        if 0 <= gx < self.nx and 0 <= gy < self.ny:
                            # Allow exact terminal cell if only owned by same net
                            owners = self.occ[lyr][gx][gy]
                            in_g = point_in_poly(gx * self.STEP, gy * self.STEP, GUARD_KEEPOUT_POLY)
                            if is_guarded == in_g and not any(o != net for o in owners):
                                d2 = (gx * self.STEP - tx) ** 2 + (gy * self.STEP - ty) ** 2
                                if d2 < best_d2:
                                    best_d2 = d2
                                    chosen = (gx, gy)
                if chosen is not None:
                    break
            if chosen is None:
                raise CalCobError(f"cannot snap terminal ({tx}, {ty}) on {layer_names[lyr]} for net {net}")
            gx, gy = chosen
            sx, sy = round(gx * self.STEP, 4), round(gy * self.STEP, 4)
            if abs(sx - tx) > 1e-4 or abs(sy - ty) > 1e-4:
                segments.append(Segment(tx, ty, sx, sy, width, layer_names[lyr], net))
                self.mark_seg(lyr, tx, ty, sx, sy, net, halo)
            snapped_terms.append((lyr, gx, gy))

        tree_nodes.add(snapped_terms[0])
        remaining = list(snapped_terms[1:])

        while remaining:
            # Multi-source A* from current tree_nodes to closest remaining terminal
            target_set = set(remaining)
            g_cost: dict[tuple[int, int, int], float] = {}
            parent: dict[tuple[int, int, int], tuple[int, int, int] | None] = {}
            pq: list[tuple[float, float, int, int, int]] = []

            def h_est(gx: int, gy: int) -> float:
                return min(abs(gx - tx_) + abs(gy - ty_) for _, tx_, ty_ in target_set)

            for node in sorted(tree_nodes):
                g_cost[node] = 0.0
                parent[node] = None
                heapq.heappush(pq, (h_est(node[1], node[2]), 0.0, node[0], node[1], node[2]))

            hit: tuple[int, int, int] | None = None
            while pq:
                _f, gc, lyr, gx, gy = heapq.heappop(pq)
                cur = (lyr, gx, gy)
                if gc > g_cost.get(cur, float("inf")) + 1e-9:
                    continue
                if cur in target_set:
                    hit = cur
                    break

                # Planar orthogonal moves (prefer F.Cu horizontal / In2.Cu vertical slightly for clean channels)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx_, ny_ = gx + dx, gy + dy
                    if not (0 <= nx_ < self.nx and 0 <= ny_ < self.ny):
                        continue
                    nxt = (lyr, nx_, ny_)
                    if nxt not in target_set and not self._cell_allowed(
                        lyr, nx_, ny_, net, is_guarded, is_hv
                    ):
                        continue
                    pref_pen = 1.6 if ((lyr == 0 and dx == 0) or (lyr == 1 and dy == 0)) else 0.0
                    # Bend penalty
                    p_prev = parent.get(cur)
                    bend_pen = 0.0
                    if p_prev is not None and p_prev[0] == lyr:
                        if (gx - p_prev[1], gy - p_prev[2]) != (dx, dy):
                            bend_pen = 0.35
                    ng = gc + 1.0 + pref_pen + bend_pen
                    if ng + 1e-9 < g_cost.get(nxt, float("inf")):
                        g_cost[nxt] = ng
                        parent[nxt] = cur
                        heapq.heappush(pq, (ng + h_est(nx_, ny_), ng, lyr, nx_, ny_))

                # Layer transition via (free layer hop if a same-net via already exists at (gx, gy))
                other = 1 - lyr
                nxt_v = (other, gx, gy)
                wx_c, wy_c = gx * self.STEP, gy * self.STEP
                has_own_via = any(
                    v.net == net and abs(v.x - wx_c) < 0.05 and abs(v.y - wy_c) < 0.05
                    for v in vias
                )
                if has_own_via or self._via_allowed(gx, gy, net, is_guarded, is_hv, vias):
                    ng_v = gc + (0.5 if has_own_via else 2.5)
                    if ng_v + 1e-9 < g_cost.get(nxt_v, float("inf")):
                        g_cost[nxt_v] = ng_v
                        parent[nxt_v] = cur
                        heapq.heappush(pq, (ng_v + h_est(gx, gy), ng_v, other, gx, gy))

            if hit is None:
                raise CalCobError(
                    f"router failed on net {net!r} from {len(tree_nodes)} nodes to {remaining}"
                )

            # Reconstruct path, emit collinear compressed segments and vias, and mark occupancy
            path: list[tuple[int, int, int]] = []
            node_p: tuple[int, int, int] | None = hit
            while node_p is not None:
                path.append(node_p)
                node_p = parent[node_p]
            path.reverse()

            run_start = path[0]
            for idx in range(1, len(path)):
                prv = path[idx - 1]
                cur = path[idx]
                tree_nodes.add(cur)
                if cur[0] != prv[0]:
                    # Flush current planar run before via
                    if run_start != prv:
                        x1, y1 = round(run_start[1] * self.STEP, 4), round(run_start[2] * self.STEP, 4)
                        x2, y2 = round(prv[1] * self.STEP, 4), round(prv[2] * self.STEP, 4)
                        segments.append(Segment(x1, y1, x2, y2, width, layer_names[prv[0]], net))
                        self.mark_seg(prv[0], x1, y1, x2, y2, net, halo)
                    vx, vy = round(cur[1] * self.STEP, 4), round(cur[2] * self.STEP, 4)
                    if not any(
                        v.net == net and abs(v.x - vx) < 1e-4 and abs(v.y - vy) < 1e-4
                        for v in vias
                    ):
                        vias.append(Via(vx, vy, 0.45, 0.25, net))
                        self.mark_via(vx, vy, net, via_halo)
                    run_start = cur
                elif idx + 1 < len(path) and path[idx + 1][0] == cur[0]:
                    # Check collinearity
                    dx1, dy1 = cur[1] - run_start[1], cur[2] - run_start[2]
                    dx2, dy2 = path[idx + 1][1] - cur[1], path[idx + 1][2] - cur[2]
                    if dx1 * dy2 != dy1 * dx2:
                        x1, y1 = round(run_start[1] * self.STEP, 4), round(run_start[2] * self.STEP, 4)
                        x2, y2 = round(cur[1] * self.STEP, 4), round(cur[2] * self.STEP, 4)
                        segments.append(Segment(x1, y1, x2, y2, width, layer_names[cur[0]], net))
                        self.mark_seg(cur[0], x1, y1, x2, y2, net, halo)
                        run_start = cur
            if run_start != path[-1] and run_start[0] == path[-1][0]:
                x1, y1 = round(run_start[1] * self.STEP, 4), round(run_start[2] * self.STEP, 4)
                x2, y2 = round(path[-1][1] * self.STEP, 4), round(path[-1][2] * self.STEP, 4)
                segments.append(Segment(x1, y1, x2, y2, width, layer_names[path[-1][0]], net))
                self.mark_seg(path[-1][0], x1, y1, x2, y2, net, halo)

            remaining = [r for r in remaining if r not in tree_nodes]


def build_in1_gnd_zone(
    vias: list[Via], segments: list[Segment], all_pads: list[dict[str, object]], gnd_nid: int
) -> str:
    """Build keyhole-connected In1.Cu GND plane with keepouts for the guarded bay, fiducials and D1 window."""
    step = 0.15
    nx = int(round(CAL_COB_W / step))
    ny = int(round(CAL_COB_H / step))
    free = [[False] * ny for _ in range(nx)]

    ix0 = int(math.ceil(EDGE_PULLBACK / step))
    ix1 = int(math.floor((CAL_COB_W - EDGE_PULLBACK) / step))
    iy0 = int(math.ceil(EDGE_PULLBACK / step))
    iy1 = int(math.floor((CAL_COB_H - EDGE_PULLBACK) / step))
    for ix in range(ix0, ix1):
        cx = (ix + 0.5) * step
        col = free[ix]
        for iy in range(iy0, iy1):
            cy = (iy + 0.5) * step
            if not point_in_poly(cx, cy, GUARD_KEEPOUT_POLY) and not point_in_poly(cx, cy, R1_CHAIN_KEEPOUT_POLY):
                col[iy] = True

    def carve_seg(x1: float, y1: float, x2: float, y2: float, rad: float) -> None:
        r_eff2 = (rad + step * 0.75) ** 2
        bx0 = max(0, int(math.floor((min(x1, x2) - rad - step) / step)))
        bx1 = min(nx, int(math.ceil((max(x1, x2) + rad + step) / step)))
        by0 = max(0, int(math.floor((min(y1, y2) - rad - step) / step)))
        by1 = min(ny, int(math.ceil((max(y1, y2) + rad + step) / step)))
        for ix in range(bx0, bx1):
            wx = (ix + 0.5) * step
            col = free[ix]
            for iy in range(by0, by1):
                if col[iy] and seg_dist_sq(x1, y1, x2, y2, wx, (iy + 0.5) * step) <= r_eff2:
                    col[iy] = False

    for i in range(len(GUARD_KEEPOUT_POLY)):
        ax, ay = GUARD_KEEPOUT_POLY[i]
        bx, by = GUARD_KEEPOUT_POLY[(i + 1) % len(GUARD_KEEPOUT_POLY)]
        carve_seg(ax, ay, bx, by, 0.16)
    for i in range(len(R1_CHAIN_KEEPOUT_POLY)):
        carve_seg(*R1_CHAIN_KEEPOUT_POLY[i], *R1_CHAIN_KEEPOUT_POLY[(i + 1) % len(R1_CHAIN_KEEPOUT_POLY)], 0.16)

    for _fref, fx, fy in FIDUCIALS:
        carve_seg(fx, fy, fx, fy, FIDUCIAL_KEEP_RAD + 0.25)

    # Keep the saved fill clear behind D1 as well as the KiCad-refilled plane.
    carve_seg(D1_X, D1_Y, D1_X, D1_Y, D1_PLANE_CLEAR_RADIUS)

    for v in vias:
        if v.net == "GND":
            continue
        clr = 0.58 if v.net == "VPP" else 0.24
        carve_seg(v.x, v.y, v.x, v.y, v.size / 2 + clr)

    for pd in all_pads:
        if not pd.get("is_tht") or pd["net"] == "GND":
            continue
        px, py = float(pd["wx"]), float(pd["wy"])
        rad_p = math.hypot(float(pd["w"]) / 2.0, float(pd["h"]) / 2.0) + 0.26
        carve_seg(px, py, px, py, rad_p)

    for s in segments:
        if s.layer != "In1.Cu" or s.net == "GND":
            continue
        clr = 0.62 if s.net == "VPP" else 0.30
        carve_seg(s.x1, s.y1, s.x2, s.y2, s.width / 2 + clr)

    comp_id = [[-1] * ny for _ in range(nx)]
    comp_sizes: list[int] = []
    for ix in range(nx):
        for iy in range(ny):
            if free[ix][iy] and comp_id[ix][iy] == -1:
                cid = len(comp_sizes)
                q = collections.deque([(ix, iy)])
                comp_id[ix][iy] = cid
                cnt = 0
                while q:
                    cx_, cy_ = q.popleft()
                    cnt += 1
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx_, ny_ = cx_ + dx, cy_ + dy
                        if (
                            0 <= nx_ < nx
                            and 0 <= ny_ < ny
                            and free[nx_][ny_]
                            and comp_id[nx_][ny_] == -1
                        ):
                            comp_id[nx_][ny_] = cid
                            q.append((nx_, ny_))
                comp_sizes.append(cnt)

    main_cid = max(range(len(comp_sizes)), key=lambda c: comp_sizes[c])
    for ix in range(nx):
        for iy in range(ny):
            if comp_id[ix][iy] != main_cid:
                free[ix][iy] = False

    for v in vias:
        if v.net == "GND":
            ix, iy = int(v.x / step), int(v.y / step)
            if not (0 <= ix < nx and 0 <= iy < ny and free[ix][iy]):
                raise CalCobError(f"GND via at ({v.x}, {v.y}) disconnected from In1.Cu plane")

    out_edges: dict[tuple[int, int], list[tuple[int, int]]] = collections.defaultdict(list)
    for ix in range(nx):
        for iy in range(ny):
            if not free[ix][iy]:
                continue
            if iy == 0 or not free[ix][iy - 1]:
                out_edges[(ix, iy)].append((ix + 1, iy))
            if ix + 1 == nx or not free[ix + 1][iy]:
                out_edges[(ix + 1, iy)].append((ix + 1, iy + 1))
            if iy + 1 == ny or not free[ix][iy + 1]:
                out_edges[(ix + 1, iy + 1)].append((ix, iy + 1))
            if ix == 0 or not free[ix - 1][iy]:
                out_edges[(ix, iy + 1)].append((ix, iy))

    dir_order = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}
    used_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    loops: list[list[tuple[int, int]]] = []
    for start_v in sorted(out_edges):
        for nxt_v in out_edges[start_v]:
            if (start_v, nxt_v) in used_edges:
                continue
            loop = [start_v]
            u, v = start_v, nxt_v
            used_edges.add((u, v))
            while v != start_v:
                loop.append(v)
                in_d = dir_order[(v[0] - u[0], v[1] - u[1])]
                cands = [w for w in out_edges[v] if (v, w) not in used_edges]
                cands.sort(key=lambda w: (dir_order[(w[0] - v[0], w[1] - v[1])] - in_d - 1) % 4)
                w = cands[0]
                used_edges.add((v, w))
                u, v = v, w
            loops.append(loop)

    def signed_area2(lp: list[tuple[int, int]]) -> int:
        return sum(
            lp[i][0] * lp[(i + 1) % len(lp)][1] - lp[(i + 1) % len(lp)][0] * lp[i][1]
            for i in range(len(lp))
        )

    outers = [lp for lp in loops if signed_area2(lp) > 0]
    holes = [lp for lp in loops if signed_area2(lp) < 0]
    if len(outers) != 1:
        raise CalCobError(f"expected 1 outer In1.Cu GND loop, found {len(outers)}")

    master = list(outers[0])
    holes.sort(key=lambda lp: min(pt[0] for pt in lp))
    v_pos: dict[tuple[int, int], int] = {pt: idx for idx, pt in enumerate(master)}
    for hloop in holes:
        hx, hy = min(hloop, key=lambda pt: (pt[0], pt[1]))
        h_idx = hloop.index((hx, hy))
        rotated_hole = hloop[h_idx:] + hloop[:h_idx] + [(hx, hy)]
        bx = hx - 1
        while bx >= 0 and (bx, hy) not in v_pos:
            bx -= 1
        if bx < 0:
            raise CalCobError(f"keyhole ray from ({hx},{hy}) missed In1.Cu boundary")
        ins_at = v_pos[(bx, hy)]
        master = master[:ins_at] + [(bx, hy)] + rotated_hole + [(bx, hy)] + master[ins_at + 1 :]
        v_pos = {pt: idx for idx, pt in enumerate(master)}

    compressed: list[tuple[int, int]] = []
    for pt in master:
        if len(compressed) >= 2:
            p0, p1 = compressed[-2], compressed[-1]
            dx1, dy1 = p1[0] - p0[0], p1[1] - p0[1]
            dx2, dy2 = pt[0] - p1[0], pt[1] - p1[1]
            if (dx1 == 0 and dx2 == 0 and dy1 * dy2 > 0) or (
                dy1 == 0 and dy2 == 0 and dx1 * dx2 > 0
            ):
                compressed[-1] = pt
                continue
        if not compressed or compressed[-1] != pt:
            compressed.append(pt)

    pts_lines = []
    chunk = []
    for gx, gy in compressed:
        chunk.append(f"(xy {fmt(gx * step)} {fmt(gy * step)})")
        if len(chunk) == 6:
            pts_lines.append("\t\t\t\t" + " ".join(chunk))
            chunk = []
    if chunk:
        pts_lines.append("\t\t\t\t" + " ".join(chunk))

    def pour_keepout(
        name: str, uuid_key: str, layers: str, polygon: tuple[tuple[float, float], ...], *, allow_routing: bool
    ) -> str:
        pts = " ".join(f"(xy {fmt(x)} {fmt(y)})" for x, y in polygon)
        routing = "allowed" if allow_routing else "not_allowed"
        return (
            f"\t(zone\n"
            f"\t\t(net 0)\n"
            f'\t\t(net_name "")\n'
            f"\t\t{layers}\n"
            f'\t\t(uuid "{uid(uuid_key)}")\n'
            f'\t\t(name "{name}")\n'
            f"\t\t(hatch edge 0.5)\n"
            f"\t\t(connect_pads (clearance 0))\n"
            f"\t\t(min_thickness 0.15)\n"
            f"\t\t(filled_areas_thickness no)\n"
            f"\t\t(keepout\n"
            f"\t\t\t(tracks {routing})\n"
            f"\t\t\t(vias {routing})\n"
            f"\t\t\t(pads allowed)\n"
            f"\t\t\t(copperpour not_allowed)\n"
            f"\t\t\t(footprints allowed)\n"
            f"\t\t)\n"
            f"\t\t(fill (thermal_gap 0.25) (thermal_bridge_width 0.25))\n"
            f"\t\t(polygon (pts {pts}))\n"
            f"\t)\n"
        )

    all_copper = '(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")'
    keepouts = [
        pour_keepout(f"fiducial_keepout_{ref}", f"zone:ko:fid:{ref}", all_copper,
                     regular_ngon(x, y, FIDUCIAL_KEEP_RAD), allow_routing=False)
        for ref, x, y in FIDUCIALS
    ]
    keepouts.append(pour_keepout("guarded_cal_keepout", "zone:ko:guard", all_copper,
                                 GUARD_KEEPOUT_POLY, allow_routing=True))
    keepouts.append(pour_keepout("r1_chain_top_keepout", "zone:ko:r1:top", '(layer "F.Cu")',
                                 R1_CHAIN_KEEPOUT_POLY, allow_routing=True))
    keepouts.append(pour_keepout("r1_chain_keepout", "zone:ko:r1:inner", '(layers "In1.Cu" "In2.Cu" "B.Cu")',
                                 R1_CHAIN_KEEPOUT_POLY, allow_routing=False))
    keepouts.append(pour_keepout("d1_optical_window", "zone:ko:d1", '(layer "In1.Cu")',
                                 regular_ngon(D1_X, D1_Y, D1_PLANE_CLEAR_RADIUS), allow_routing=True))

    ep = EDGE_PULLBACK
    w_ep = CAL_COB_W - ep
    h_ep = CAL_COB_H - ep
    gnd_outline = (
        f"(xy {fmt(ep)} {fmt(ep)}) (xy {fmt(w_ep)} {fmt(ep)}) "
        f"(xy {fmt(w_ep)} {fmt(h_ep)}) (xy {fmt(ep)} {fmt(h_ep)})"
    )

    return (
        "".join(keepouts)
        + f"\t(zone\n"
        f"\t\t(net {gnd_nid})\n"
        f'\t\t(net_name "GND")\n'
        f'\t\t(layer "In1.Cu")\n'
        f'\t\t(uuid "{uid("zone:in1:gnd")}")\n'
        f"\t\t(hatch edge 0.5)\n"
        f"\t\t(connect_pads yes (clearance 0.2))\n"
        f"\t\t(min_thickness 0.15)\n"
        f"\t\t(filled_areas_thickness no)\n"
        f"\t\t(fill yes (thermal_gap 0.25) (thermal_bridge_width 0.25))\n"
        f"\t\t(polygon (pts {gnd_outline}))\n"
        f"\t\t(filled_polygon\n"
        f'\t\t\t(layer "In1.Cu")\n'
        f"\t\t\t(pts\n"
        + "\n".join(pts_lines)
        + "\n\t\t\t)\n"
        f"\t\t)\n"
        f"\t)\n"
    )


def generate_board_text(*, title: str, date: str, rev: str, source: str, nets_sexp: str, body: str) -> str:
    """Wrap nets and board items in the shared 4-layer 1.6 mm ENIG KiCad file header."""
    return f"""(kicad_pcb
\t(version 20260206)
\t(generator "pcbnew")
\t(generator_version "10.0")
\t(general
\t\t(thickness 1.6)
\t\t(legacy_teardrops no)
\t)
\t(paper "A4")
\t(title_block
\t\t(title "{title}")
\t\t(date "{date}")
\t\t(rev "{rev}")
\t\t(company "wafer.space GF180MCU Run 3 shuttle")
\t\t(comment 1 "Generated by {source} from docs/board/pinmap.csv")
\t)
\t(layers
\t\t(0 "F.Cu" signal)
\t\t(1 "In1.Cu" power)
\t\t(2 "In2.Cu" signal)
\t\t(31 "B.Cu" signal)
\t\t(32 "B.Adhes" user "B.Adhesive")
\t\t(33 "F.Adhes" user "F.Adhesive")
\t\t(34 "B.Paste" user)
\t\t(35 "F.Paste" user)
\t\t(36 "B.SilkS" user "B.Silkscreen")
\t\t(37 "F.SilkS" user "F.Silkscreen")
\t\t(38 "B.Mask" user)
\t\t(39 "F.Mask" user)
\t\t(40 "Dwgs.User" user "User.Drawings")
\t\t(41 "Cmts.User" user "User.Comments")
\t\t(42 "Eco1.User" user "User.Eco1")
\t\t(43 "Eco2.User" user "User.Eco2")
\t\t(44 "Edge.Cuts" user)
\t\t(45 "Margin" user)
\t\t(46 "B.CrtYd" user "B.Courtyard")
\t\t(47 "F.CrtYd" user "F.Courtyard")
\t\t(48 "B.Fab" user)
\t\t(49 "F.Fab" user)
\t)
\t(setup
\t\t(stackup
\t\t\t(layer "F.SilkS" (type "Top Silk Screen"))
\t\t\t(layer "F.Paste" (type "Top Solder Paste"))
\t\t\t(layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))
\t\t\t(layer "F.Cu" (type "copper") (thickness 0.035))
\t\t\t(layer "dielectric 1" (type "prepreg") (thickness 0.2) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
\t\t\t(layer "In1.Cu" (type "copper") (thickness 0.0175))
\t\t\t(layer "dielectric 2" (type "core") (thickness 1.065) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
\t\t\t(layer "In2.Cu" (type "copper") (thickness 0.0175))
\t\t\t(layer "dielectric 3" (type "prepreg") (thickness 0.2) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
\t\t\t(layer "B.Cu" (type "copper") (thickness 0.035))
\t\t\t(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))
\t\t\t(layer "B.Paste" (type "Bottom Solder Paste"))
\t\t\t(layer "B.SilkS" (type "Bottom Silk Screen"))
\t\t\t(copper_finish "ENIG")
\t\t\t(dielectric_constraints no)
\t\t)
\t\t(pad_to_mask_clearance 0)
\t\t(allow_soldermask_bridges_in_footprints no)
\t)
{nets_sexp}
{body}\t(embedded_fonts no)
)
"""


def generate() -> dict[str, str]:
    cob_nets = load_cob_pin_nets()
    internal_nets = {
        "GND",
        "DVDD",
        "VDD",
        "GUARD",
        "KELVIN_STAR",
        "KB_F1",
        "KB_S1",
        "KB_S2",
        "KB_F2",
        "C4_H",
        "C4_L",
        "Q1_D",
        "Q1_G",
        "SWDIO",
        "SWCLK",
        "SWD_NRST",
        "LED_ACT",
        "LED_ACT_A",
        *(f"R1_N{i}" for i in range(1, len(R1_CHAIN))),
    }
    all_net_names = sorted(set(cob_nets.values()) | internal_nets)
    net_ids = {"": 0}
    for idx, n in enumerate(all_net_names, start=1):
        net_ids[n] = idx

    parts: list[PlacedPart] = []
    segments: list[Segment] = []
    vias: list[Via] = []
    graphics: list[str] = []

    # 1. Top F.Cu 70-pin 0.40 mm mezzanine plug J1 (100% single-sided F.Cu SMT assembly; cal_cob plugs upside-down onto board J1!)
    j1_pad_nets = {str(pin): net for pin, net in sorted(cob_nets.items())}
    parts.append(
        PlacedPart(
            ref="J1",
            value="HC-PBB40C-70DP-0.4V-02",
            fp_id=PLUG_FP,
            x=PLUG_X,
            y=PLUG_Y,
            rot=PLUG_ROT,
            side="F.Cu",
            pad_nets=j1_pad_nets,
            datasheet="https://www.lcsc.com/product-detail/C19089236.html",
            description="wafer.space COB-side 70-pin 0.40mm mezzanine plug on F.Cu (single-sided PCBA, plugged upside-down onto 4.0mm board J1); pin 71-n mates with motherboard J1 pin n",
            lcsc="C19089236",
        )
    )

    # 2. Top F.Cu Asymmetric Corner Optical Fiducials (FID1, FID2, FID3)
    for fref, fx, fy in FIDUCIALS:
        parts.append(
            PlacedPart(
                ref=fref,
                value="Fiducial_1mm_Mask2mm",
                fp_id="Fiducial:Fiducial_1mm_Mask2mm",
                x=fx,
                y=fy,
                rot=0.0,
                side="F.Cu",
                pad_nets={},
                description="IPC-7351 optical fiducial, 1.0mm ENIG dot, 2.0mm mask opening",
                excl_bom=True,
            )
        )

    # 3. Sector A: four color-coded 0.1-inch jumper boxes (J3..J6), hand-soldered THT headers on B.Cu
    for jref, jname, jcolor, jy, jstd in JUMPER_BOXES:
        jpads: dict[str, str] = {}
        for j_idx, line in enumerate(("S1", "F1", "F2", "S2")):
            jpads[str(2 * j_idx + 1)] = line
            jpads[str(2 * j_idx + 2)] = jstd[line]
        parts.append(
            PlacedPart(
                ref=jref,
                value=f"{jname}_{jcolor}_2x04_THT",
                fp_id=JUMPER_FP,
                x=JUMPER_COLUMNS_X["S1"],
                y=jy,
                rot=90.0,
                side="B.Cu",
                pad_nets=jpads,
                description=f"0.1-inch 2x04 THT jumper box {jname}; fit all four {jcolor.lower()} 2.54 mm shunts here and none elsewhere",
            )
        )

    # 4. Guarded metrology standards (all on F.Cu)
    parts.extend(
        [
            # Permanent standards straddle the West GUARD wall (Pad 1 = GND outside, Pad 2 inside).
            PlacedPart(
                ref="R5",
                value="1G",
                fp_id="Resistor_SMD:R_2010_5025Metric",
                x=18.50,
                y=33.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "GND", "2": "F2"},
                datasheet="https://www.lcsc.com/product-detail/C3933508.html",
                description="Vishay CRHV2010AF1G00FKE1 1.00 Gohm 1% 2010 high-Z standard, permanently on F2",
                lcsc="C3933508",
            ),
            *(
                PlacedPart(
                    ref=ref,
                    value="10G" if ref in R1_CHAIN_10G else "0R",
                    fp_id="Resistor_SMD:R_1206_3216Metric",
                    x=x,
                    y=y,
                    rot=rot,
                    side="F.Cu",
                    pad_nets={"1": net_1, "2": net_2},
                    datasheet=f"https://www.lcsc.com/product-detail/{'C4168972' if ref in R1_CHAIN_10G else 'C17888'}.html",
                    description=(
                        "TE RH73X2B10GKTN 10 Gohm 10% 1206, one of five in series: 50 Gohm on F1"
                        if ref in R1_CHAIN_10G
                        else "UNI-ROYAL 1206W4F0000T5E 0 ohm 1206 link from the F1 standard to GND"
                    ),
                    lcsc="C4168972" if ref in R1_CHAIN_10G else "C17888",
                )
                for ref, x, y, rot, net_1, net_2 in R1_CHAIN
            ),
            PlacedPart(
                ref="C5",
                value="10.0p_1%_C0G",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=18.00,
                y=47.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "GND", "2": "F4"},
                description="KEMET CBR06C100F5GAC 10.0 pF 1% Hi-Q C0G 0603, permanently on F4",
                lcsc="C2171203",
            ),
            # Jumper-selected standards, each beside its own box.
            PlacedPart(
                ref="C4",
                value="100.0p_1%_C0G",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=28.31,
                y=17.80,
                rot=180.0,
                side="F.Cu",
                pad_nets={"1": "C4_H", "2": "C4_L"},
                datasheet="https://www.lcsc.com/product-detail/C513648.html",
                description="Yageo CC0603FRNPO9BN101 100.0 pF +/-1% C0G/NP0 0603 floating 4TP standard (LCSC C513648, box J5)",
                lcsc="C513648",
            ),
            # 4-wire Kelvin bridge: F1 -> R2 -> S1 -> R3 -> S2 -> R4 -> F2
            PlacedPart(
                ref="R2",
                value="22R",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=30.85,
                y=28.30,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "KB_F1", "2": "KB_S1"},
                description="22 ohm 0603 force-HI mux Ron emulator on the box J4 4-wire Kelvin bridge",
                lcsc="C23345",
            ),
            PlacedPart(
                ref="R3",
                value="1.000k_0.05%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=28.31,
                y=25.60,
                rot=180.0,
                side="F.Cu",
                pad_nets={"1": "KB_S1", "2": "KB_S2"},
                datasheet="https://www.lcsc.com/product-detail/C1863024.html",
                description="Panasonic ERA-3VRW1001V 1.000 kohm 0.05% 10ppm/C thin-film 0603 Kelvin standard (LCSC C1863024, box J4)",
                lcsc="C1863024",
            ),
            PlacedPart(
                ref="R4",
                value="22R",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=25.77,
                y=28.30,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "KB_S2", "2": "KB_F2"},
                description="22 ohm 0603 force-LO mux Ron emulator on the box J4 4-wire Kelvin bridge",
                lcsc="C23345",
            ),
            # Reference NMOS (SOT-23: 1=Gate, 2=Source, 3=Drain); source is tied to GND.
            PlacedPart(
                ref="Q1",
                value="BSS138",
                fp_id=NMOS_FP,
                x=28.30,
                y=6.60,
                rot=90.0,
                side="F.Cu",
                pad_nets={"1": "Q1_G", "2": "GND", "3": "Q1_D"},
                datasheet="https://www.lcsc.com/product-detail/C52895.html",
                description="BSS138 reference N-channel MOSFET SOT-23 (LCSC C52895, box J6: D=F1/S1, G=F2/S2, S=GND)",
                lcsc="C52895",
            ),
        ]
    )

    # 5. Sector B — Active SPI Surrogate MCU (STM32G031G8U6), and SWD Header
    parts.extend(
        [
            PlacedPart(
                ref="U1",
                value="STM32G031G8U6",
                fp_id=MCU_FP,
                x=54.50,
                y=19.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={
                    "3": "DVDD",
                    "4": "GND",
                    "5": "SWD_NRST",
                    "6": "CLK",
                    "7": "SPI_SCLK",
                    "8": "SPI_MOSI",
                    "9": "READY",
                    "10": "CS_N_SEL",
                    "11": "CS_N_AUX",
                    "12": "SPI_MISO",
                    "13": "CS_N_AF",
                    "14": "CS_N_EF",
                    "15": "RST_N",
                    "16": "RO_OUT",
                    "20": "SWDIO",
                    "21": "SWCLK",
                    "28": "LED_ACT",
                },
                datasheet="https://www.lcsc.com/product-detail/C432211.html",
                description="STM32G031G8U6 Arm Cortex-M0+ 64 MHz 3.3V UFQFN-28 surrogate die controller (LCSC C432211)",
                lcsc="C432211",
            ),
            PlacedPart(
                ref="J2",
                value="SWD_1x05_THT",
                fp_id=SWD_FP,
                x=63.25,
                y=50.66,
                rot=0.0,
                side="B.Cu",
                pad_nets={
                    "1": "DVDD",
                    "2": "SWCLK",
                    "3": "GND",
                    "4": "SWDIO",
                    "5": "SWD_NRST",
                },
                datasheet="https://www.lcsc.com/product-detail/C2337.html",
                description="Standard 0.1-inch (2.54mm) 1x05 vertical through-hole SWD header inserted from B.Cu so pins point +Z UP when cal_cob mates upside-down (1=3V3, 2=SWCLK, 3=GND, 4=SWDIO, 5=NRST; LCSC C2337)",
                lcsc="",
            ),
            PlacedPart(
                ref="D1",
                value="GREEN_SPI",
                fp_id=LED_FP,
                x=D1_X,
                y=D1_Y,
                rot=180.0,
                side="F.Cu",
                pad_nets={"1": "LED_ACT", "2": "LED_ACT_A"},
                datasheet="https://www.lcsc.com/product-detail/C12624.html",
                description="0603 emerald-green SPI/status bring-up LED (KENTO KT-0603G, LCSC C12624; Pad 1=K sunk by U1 PB8 Pin 28, Pad 2=A; Hi-Z/high dark during <20 fA sweeps)",
                lcsc="C12624",
            ),
            PlacedPart(
                ref="R20",
                value="2.2k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=62.15,
                y=9.55,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "LED_ACT_A", "2": "VDD"},
                description="2.2 kohm 0603 series resistor from VDD to D1 SPI/status bring-up LED (U1 PB8 FT_f 5V-tolerant open-drain sink)",
                lcsc="C4190",
            ),
            PlacedPart(
                ref="R19",
                value="10k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=49.25,
                y=15.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "DVDD", "2": "SWD_NRST"},
                description="10 kohm 0603 pull-up resistor on MCU SWD_NRST",
                lcsc="C25804",
            ),
            PlacedPart(
                ref="C7",
                value="100n",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=49.60,
                y=13.80,
                rot=180.0,
                side="F.Cu",
                pad_nets={"1": "SWD_NRST", "2": "GND"},
                description="100 nF 0603 filter capacitor on MCU SWD_NRST",
                lcsc="C14663",
            ),
            PlacedPart(
                ref="C6",
                value="100n",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=60.15,
                y=25.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "DVDD", "2": "GND"},
                description="100 nF 0603 local DVDD decoupling capacitor for U1 MCU",
                lcsc="C14663",
            ),
        ]
    )

    # 6. Sector C — Complete Analog SMA, HV & Supply Qualification Loads
    parts.extend(
        [
            PlacedPart(
                ref="C2",
                value="1u",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=56.50,
                y=27.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDD", "2": "GND"},
                description="1 uF 0603 core/coil supply decoupling capacitor (VDD <-> GND)",
                lcsc="C15849",
            ),
            PlacedPart(
                ref="R13",
                value="10.0k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=59.75,
                y=27.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDD", "2": "GND"},
                description="10.0 kohm 0.1% 0603 VDD cold-screen & quiescent reference load (330 uA @ 3.30 V)",
                lcsc="C95204",
            ),
            PlacedPart(
                ref="C1",
                value="1u",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=56.50,
                y=29.50,
                rot=180.0,
                side="F.Cu",
                pad_nets={"1": "DVDD", "2": "GND"},
                description="1 uF 0603 I/O supply decoupling capacitor (DVDD <-> GND)",
                lcsc="C15849",
            ),
            PlacedPart(
                ref="R9",
                value="3.3k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=59.75,
                y=29.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "DVDD", "2": "GND"},
                description="3.30 kohm 0.1% 0603 DVDD cold-screen & INA228 signature load (1.000 mA @ 3.300 V)",
                lcsc="C309653",
            ),
            PlacedPart(
                ref="R8",
                value="100k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=57.10,
                y=25.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "PUMP_OUT", "2": "DVDD"},
                description="100 kohm 0603 PUMP_OUT pull-up to DVDD for K3 relay and PUMP_MON verification",
                lcsc="C25803",
            ),
            PlacedPart(
                ref="R7",
                value="220R",
                fp_id="Resistor_SMD:R_1206_3216Metric",
                x=58.75,
                y=31.40,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VPROG", "2": "GND"},
                description="220 ohm 0.25W 1206 eFuse program pulse load on VPROG (22.7 mA @ 5 V)",
                lcsc="C17957",
            ),
            PlacedPart(
                ref="R6",
                value="100k",
                fp_id="Resistor_SMD:R_0805_2012Metric",
                x=38.25,
                y=54.65,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VPP", "2": "GND"},
                description="100 kohm 0805 antifuse HV program load on VPP (160 uA @ 16 V, >= 0.50 mm HV clearance)",
                lcsc="C149504",
            ),
            PlacedPart(
                ref="R17",
                value="100.0k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=59.75,
                y=33.32,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "IREF", "2": "GND"},
                description="100.0 kohm 0.1% 0603 IREF SMA (J35) reference current load (10.00 uA @ 1.000 V)",
                lcsc="C122538",
            ),
            PlacedPart(
                ref="R18",
                value="10.00k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=59.75,
                y=34.78,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VCLAMP", "2": "GND"},
                description="10.00 kohm 0.1% 0603 VCLAMP SMA (J36) clamp bias load (100.0 uA @ 1.000 V)",
                lcsc="C95204",
            ),
            PlacedPart(
                ref="R16",
                value="49.9k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=59.75,
                y=36.24,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDDH_III", "2": "GND"},
                description="49.9 kohm 0.1% 0603 pin-unique VDDH_III cold-screen & bias signature",
                lcsc="C705780",
            ),
            PlacedPart(
                ref="R15",
                value="20.0k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=59.75,
                y=37.70,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDDH_II", "2": "GND"},
                description="20.0 kohm 0.1% 0603 pin-unique VDDH_II cold-screen & bias signature",
                lcsc="C723637",
            ),
            PlacedPart(
                ref="R14",
                value="10.0k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=59.75,
                y=39.16,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDDH_I", "2": "GND"},
                description="10.0 kohm 0.1% 0603 pin-unique VDDH_I cold-screen & bias signature",
                lcsc="C95204",
            ),
        ]
    )

    # 7. Continuous 4-layer bare-ENIG driven GUARD ring
    inner_guard_pts = [
        (18.00, 2.35),
        (41.50, 2.35),
        (41.50, 43.60),
        (35.85, 43.60),
        (35.85, 46.75),
        (31.35, 46.75),
        (31.35, 49.65),
        (18.00, 49.65),
        (18.00, 2.35),
    ]
    for lyr in ("In1.Cu", "In2.Cu", "B.Cu"):
        for i in range(len(inner_guard_pts) - 1):
            ax, ay = inner_guard_pts[i]
            bx, by = inner_guard_pts[i + 1]
            segments.append(Segment(ax, ay, bx, by, 0.15, lyr, "GUARD"))

    # F.Cu GUARD ring. It is open only where Q1 source leaves for GND (x = 31.00) and beside the J1 pads.
    gx_36, gy_36 = cob_plug_pad_world(36)
    for f_chain in (
        [(31.80, 2.35), (41.50, 2.35), (41.50, 43.60), (35.85, 43.60), (35.85, 46.75), (31.35, 46.75)],
        [(30.20, 2.35), (18.00, 2.35), (18.00, 49.65), (26.25, 49.65)],
        [(gx_36, gy_36), (gx_36, 50.50), (26.25, 50.50), (26.25, 49.65)],
    ):
        for i in range(len(f_chain) - 1):
            ax, ay = f_chain[i]
            bx, by = f_chain[i + 1]
            segments.append(Segment(ax, ay, bx, by, 0.14, "F.Cu", "GUARD"))
    f_mask_spans: list[tuple[float, float, float, float]] = [
        (18.00, 33.10, 18.00, 33.90),  # bare-ENIG guard under R5 (1G) body
        (18.00, 37.40, 18.00, 38.60),  # bare-ENIG guard under R1 (10G) body
        (18.00, 47.30, 18.00, 47.70),  # bare-ENIG guard under C5 (F4 10pF) body
        (18.00, 4.00, 18.00, 31.75),
        (41.50, 4.00, 41.50, 42.00),
    ]
    guard_via_coords: list[tuple[float, float]] = [
        *((18.00, gy) for gy in (4.00, 11.00, 18.00, 25.00, 31.50, 42.00, 49.65)),
        *((41.50, gy) for gy in (4.00, 11.00, 18.00, 25.00, 32.00, 39.00, 43.60)),
        (22.50, 2.35),
        (30.20, 2.35),
        (31.80, 2.35),
        (36.50, 2.35),
        (35.85, 43.60),
        (31.35, 46.75),
        (26.25, 49.65),
        (22.00, 49.65),
    ]

    # Hand-routed guarded nets: no crossings on F.Cu and one via (Q1 drain).
    x_s2, x_f2, x_f1, x_s1 = (JUMPER_COLUMNS_X[k] for k in ("S2", "F2", "F1", "S1"))
    y_short, y_1k, y_cap, y_nmos = (box[3] for box in JUMPER_BOXES)
    top_1k, top_cap, top_nmos = y_1k - JUMPER_PITCH, y_cap - JUMPER_PITCH, y_nmos - JUMPER_PITCH
    j1_y = cob_plug_pad_world(35)[1]
    guarded_fcu: list[tuple[str, list[tuple[float, float]]]] = [
        ("F4", [(28.10, j1_y), (28.10, 48.60), (27.00, 47.50), (18.775, 47.50)]),
        ("S2", [(29.30, j1_y), (29.30, 44.70), (28.80, 44.20), (25.30, 44.20), (x_s2, 43.40), (x_s2, y_short)]),
        ("F2", [(29.70, j1_y), (29.70, 43.90), (29.30, 43.50), (27.44, 43.50), (x_f2, 43.10), (x_f2, y_short)]),
        ("F1", [(30.10, j1_y), (30.10, 42.52), (x_f1, y_short)]),
        ("S1", [(30.50, j1_y), (30.50, 43.62), (x_s1, y_short)]),
        # Off the box J4 line pins to the permanent standards; the S2 bus passes below on In2.Cu.
        ("F1", [(x_f1, y_1k), (x_f1, 37.00), (20.46, 37.00), (19.46, 38.00)]),
        ("F2", [(x_f2, y_1k), (x_f2, 35.20), (22.5125, 35.20), (20.8125, 33.50)]),
        ("KELVIN_STAR", [(x_s2, y_short - JUMPER_PITCH), (x_s1, y_short - JUMPER_PITCH)]),
        # Force and sense copper meet only at the R3 pads.
        ("KB_F1", [(x_f1, top_1k), (x_f1, 28.80), (30.075, 28.30)]),
        ("KB_F2", [(x_f2, top_1k), (x_f2, 28.80), (26.545, 28.30)]),
        ("KB_S1", [(31.625, 28.30), (31.625, 27.00), (29.085, 27.00), (29.085, 25.60)]),
        ("KB_S2", [(24.995, 28.30), (24.995, 27.00), (27.535, 27.00), (27.535, 25.60)]),
        ("KB_S1", [(x_s1, top_1k), (33.20, 29.38), (33.20, 25.60), (29.085, 25.60)]),
        ("KB_S2", [(x_s2, top_1k), (23.42, 29.38), (23.42, 25.60), (27.535, 25.60)]),
        ("C4_L", [(x_s2, top_cap), (x_f2, top_cap), (x_f2, 17.80), (27.535, 17.80)]),
        ("C4_H", [(x_s1, top_cap), (x_f1, top_cap), (x_f1, 17.80), (29.085, 17.80)]),
        ("Q1_G", [(x_s2, top_nmos), (x_f2, top_nmos), (x_f2, 8.00), (27.35, 7.70)]),
        ("Q1_D", [(x_s1, top_nmos), (x_f1, top_nmos)]),
        ("Q1_D", [(28.30, 5.60), (28.30, 4.25)]),
        ("GND", [(29.25, 7.54), (31.00, 7.54), (31.00, 1.30)]),
    ]
    for g_net, g_pts in guarded_fcu:
        for (ax, ay), (bx, by) in zip(g_pts, g_pts[1:]):
            segments.append(Segment(ax, ay, bx, by, 0.13 if ay > 42.0 else 0.20, "F.Cu", g_net))
    vias.append(Via(31.00, 1.30, 0.45, 0.25, "GND"))
    vias.append(Via(28.30, 4.25, 0.45, 0.25, "Q1_D"))
    for (ax, ay), (bx, by) in (((x_f1, top_nmos), (x_f1, 4.25)), ((x_f1, 4.25), (28.30, 4.25))):
        segments.append(Segment(ax, ay, bx, by, 0.20, "In2.Cu", "Q1_D"))
    # In2.Cu buses climb from box to box, passing midway between the pins of each standard row.
    half = JUMPER_PITCH / 2.0
    for line, bx_l in JUMPER_COLUMNS_X.items():
        for y_from, y_to in ((y_short, y_1k), (y_1k, y_cap), (y_cap, y_nmos)):
            bus = [
                (bx_l, y_from),
                (bx_l + half, y_from - half),
                (bx_l + half, y_from - 3 * half),
                (bx_l, y_from - 4 * half),
                (bx_l, y_to),
            ]
            for (ax, ay), (bx, by) in zip(bus, bus[1:]):
                segments.append(Segment(round(ax, 4), round(ay, 4), round(bx, 4), round(by, 4), 0.15, "In2.Cu", line))

    for gvx, gvy in guard_via_coords:
        vias.append(Via(gvx, gvy, 0.45, 0.25, "GUARD"))

    for mi, (ax, ay, bx, by) in enumerate(f_mask_spans):
        graphics.append(
            f"\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) "
            f'(stroke (width 0.15) (type solid)) (layer "F.Mask") (uuid "{uid(f"gr:gmask:F:{mi}")}"))'
        )
    b_mask_spans = [
        (18.00, 4.00, 18.00, 48.00),
        (41.50, 4.00, 41.50, 42.00),
        (19.50, 2.35, 29.00, 2.35),
        (33.00, 2.35, 40.00, 2.35),
    ]
    for mi, (ax, ay, bx, by) in enumerate(b_mask_spans):
        graphics.append(
            f"\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) "
            f'(stroke (width 0.20) (type solid)) (layer "B.Mask") (uuid "{uid(f"gr:gmask:B:{mi}")}"))'
        )
    # Expose a 1 mm square on B.Mask behind D1 so its light is visible when mated.
    graphics.append(
        f'\t(gr_rect (start {D1_X - 0.5:.2f} {D1_Y - 0.5:.2f}) (end {D1_X + 0.5:.2f} {D1_Y + 0.5:.2f}) '
        f'(stroke (width 0.05) (type solid)) (fill yes) (layer "B.Mask") (uuid "{uid("gr:d1:bmask_win")}"))'
    )

    # 8. Extract all placed pad geometries, register obstacles, escape J1 F.Cu pads, stitch GND, and route!
    router = _GridRouter(CAL_COB_W, CAL_COB_H)
    parsed_pad_cache: dict[str, list[tuple[str, float, float, float, float, bool]]] = {}
    all_pads: list[dict[str, object]] = []
    for p in parts:
        all_pads.extend(extract_part_pads(p, parsed_pad_cache))

    # Register every F.Cu pad on layer 0, every THT pad on layers 0 & 1 + via_forbid, and every B.Cu pad in via_forbid
    part_by_ref = {p.ref: p for p in parts}
    for pd in all_pads:
        owner = str(pd["net"]) or f"__NC_{pd['ref']}_{pd['num']}"
        w_half = float(pd["w"]) / 2.0
        h_half = float(pd["h"]) / 2.0
        wx, wy = float(pd["wx"]), float(pd["wy"])
        if pd.get("is_tht"):
            router.mark_box(0, wx - w_half, wy - h_half, wx + w_half, wy + h_half, owner, 0.22)
            router.mark_box(1, wx - w_half, wy - h_half, wx + w_half, wy + h_half, owner, 0.22)
            v_m = 0.46
            vx0 = max(0, int(math.floor((wx - w_half - v_m) / router.STEP)))
            vx1 = min(router.nx - 1, int(math.ceil((wx + w_half + v_m) / router.STEP)))
            vy0 = max(0, int(math.floor((wy - h_half - v_m) / router.STEP)))
            vy1 = min(router.ny - 1, int(math.ceil((wy + h_half + v_m) / router.STEP)))
            for ix_b in range(vx0, vx1 + 1):
                for iy_b in range(vy0, vy1 + 1):
                    router.via_forbid[ix_b][iy_b].add(owner)
        elif pd["layer"] == "F.Cu":
            router.mark_box(0, wx - w_half, wy - h_half, wx + w_half, wy + h_half, owner, 0.17)
        elif pd["layer"] == "B.Cu":
            v_m = 0.46
            vx0 = max(0, int(math.floor((wx - w_half - v_m) / router.STEP)))
            vx1 = min(router.nx - 1, int(math.ceil((wx + w_half + v_m) / router.STEP)))
            vy0 = max(0, int(math.floor((wy - h_half - v_m) / router.STEP)))
            vy1 = min(router.ny - 1, int(math.ceil((wy + h_half + v_m) / router.STEP)))
            for ix_b in range(vx0, vx1 + 1):
                for iy_b in range(vy0, vy1 + 1):
                    router.via_forbid[ix_b][iy_b].add(owner)
            vp_m = 0.25
            px0 = max(0, int(math.floor((wx - w_half - vp_m) / router.STEP)))
            px1 = min(router.nx - 1, int(math.ceil((wx + w_half + vp_m) / router.STEP)))
            py0 = max(0, int(math.floor((wy - h_half - vp_m) / router.STEP)))
            py1 = min(router.ny - 1, int(math.ceil((wy + h_half + vp_m) / router.STEP)))
            for ix_p in range(px0, px1 + 1):
                for iy_p in range(py0, py1 + 1):
                    router.via_forbid[ix_p][iy_p].add("__BCU_SMD_NO_VIPPO__")

    # Register GUARD ring segments and vias on router
    for s in segments:
        if s.layer == "F.Cu":
            router.mark_seg(0, s.x1, s.y1, s.x2, s.y2, s.net, s.width / 2.0 + 0.22)
        elif s.layer == "In2.Cu":
            router.mark_seg(1, s.x1, s.y1, s.x2, s.y2, s.net, s.width / 2.0 + 0.25)
        elif s.layer == "B.Cu":
            router.mark_via_forbid_seg(s.x1, s.y1, s.x2, s.y2, s.net, s.width / 2.0 + 0.42)
    for v in vias:
        router.mark_via(v.x, v.y, v.net, 0.48)

    # Map net -> list of (layer_idx, x, y) router terminals (with clean outward dogbone escape on fine-pitch ICs)
    net_terminals: dict[str, list[tuple[int, float, float]]] = collections.defaultdict(list)

    for pd in all_pads:
        net = str(pd["net"])
        if net.startswith("R1_N"):  # hand-routed R1 chain
            continue
        if not net or net in ("GND", "GUARD", "VPP") or net in GUARDED_ANALOG_NETS or pd["ref"] == "J1":
            continue
        if pd["layer"] == "F.Cu" or pd.get("is_tht"):
            wx, wy = float(pd["wx"]), float(pd["wy"])
            ref = str(pd["ref"])
            tx, ty = wx, wy
            add_fanout_via = False
            if ref == "U1":
                p_obj = part_by_ref[ref]
                p_int = int(str(pd["num"]))
                if p_int == 28:
                    segments.append(Segment(wx, wy, 53.00, 17.25, 0.14, "F.Cu", net))
                    net_terminals[net].append((0, 53.00, 17.25))
                    continue
                out_u1 = (1.00, 1.75, 2.50)[p_int % 3]
                is_odd = (p_int % 2) == 1
                out_end = 3.25 if is_odd else 4.00
                ex, ey = wx, wy
                rx, ry = wx, wy
                if wx < p_obj.x - 1.5:
                    tx = round((wx - out_u1) * 4.0) / 4.0
                    ty = round(wy * 4.0) / 4.0
                    ex, ey = round((wx - out_end) * 4.0) / 4.0, ty
                    rx, ry = ex - 1.00, ey
                elif wx > p_obj.x + 1.5:
                    tx = round((wx + out_u1) * 4.0) / 4.0
                    ty = round(wy * 4.0) / 4.0
                    ex, ey = round((wx + out_end) * 4.0) / 4.0, ty
                    rx, ry = ex + 1.00, ey
                elif wy < p_obj.y - 1.5:
                    tx = round(wx * 4.0) / 4.0
                    ty = round((wy - out_u1) * 4.0) / 4.0
                    ex, ey = tx, round((wy - out_end) * 4.0) / 4.0
                    rx, ry = ex, ey - 0.75
                elif wy > p_obj.y + 1.5:
                    tx = round(wx * 4.0) / 4.0
                    ty = round((wy + out_u1) * 4.0) / 4.0
                    ex, ey = tx, round((wy + out_end) * 4.0) / 4.0
                    rx, ry = ex, ey + 1.25
                segments.append(Segment(wx, wy, tx, ty, 0.14, "F.Cu", net))
                router.mark_seg(0, wx, wy, tx, ty, net, 0.22, via_radius=0.38)
                vias.append(Via(tx, ty, 0.45, 0.25, net))
                router.mark_via(tx, ty, net, 0.44)
                segments.append(Segment(tx, ty, ex, ey, 0.14, "In2.Cu", net))
                router.mark_seg(1, tx, ty, ex, ey, net, 0.22, via_radius=0.38)
                if is_odd:
                    vias.append(Via(ex, ey, 0.45, 0.25, net))
                    router.mark_via(ex, ey, net, 0.44)
                    if wy >= p_obj.y - 1.5:
                        router.mark_seg(0, ex, ey, rx, ry, net, 0.28, via_radius=0.28)
                    net_terminals[net].append((0, ex, ey))
                else:
                    if wy >= p_obj.y - 1.5:
                        router.mark_seg(1, ex, ey, rx, ry, net, 0.28, via_radius=0.28)
                    net_terminals[net].append((1, ex, ey))
                continue
            elif ref == "R19" and pd["num"] == "1":
                vx_r19, vy_r19 = 48.50, 16.75
                segments.append(Segment(wx, wy, vx_r19, wy, 0.16, "F.Cu", "DVDD"))
                segments.append(Segment(vx_r19, wy, vx_r19, vy_r19, 0.16, "F.Cu", "DVDD"))
                router.mark_seg(0, wx, wy, vx_r19, wy, "DVDD", 0.24, via_radius=0.38)
                router.mark_seg(0, vx_r19, wy, vx_r19, vy_r19, "DVDD", 0.24, via_radius=0.38)
                vias.append(Via(vx_r19, vy_r19, 0.45, 0.25, "DVDD"))
                router.mark_via(vx_r19, vy_r19, "DVDD", 0.44)
                continue
            elif ref == "J2":
                tx = 61.75
                ty = round(wy * 4.0) / 4.0
                segments.append(Segment(wx, wy, tx, wy, 0.18, "F.Cu", net))
                if abs(ty - wy) > 1e-4:
                    segments.append(Segment(tx, wy, tx, ty, 0.18, "F.Cu", net))
                router.mark_seg(0, wx, wy, tx, wy, net, 0.25, via_radius=0.38)
                router.mark_seg(0, tx, wy, tx, ty, net, 0.25, via_radius=0.38)
                if pd["num"] == "1":
                    vias.append(Via(tx, ty, 0.45, 0.25, net))
                    router.mark_via(tx, ty, net, 0.44)
                else:
                    net_terminals[net].append((0, tx, ty))
                continue
            if abs(tx - wx) > 1e-4 or abs(ty - wy) > 1e-4:
                if abs(tx - wx) > 1e-4 and abs(ty - wy) > 1e-4:
                    segments.append(Segment(wx, wy, tx, wy, 0.15, "F.Cu", net))
                    segments.append(Segment(tx, wy, tx, ty, 0.15, "F.Cu", net))
                    router.mark_seg(0, wx, wy, tx, wy, net, 0.22, via_radius=0.38)
                    router.mark_seg(0, tx, wy, tx, ty, net, 0.22, via_radius=0.38)
                else:
                    segments.append(Segment(wx, wy, tx, ty, 0.15, "F.Cu", net))
                    router.mark_seg(0, wx, wy, tx, ty, net, 0.22, via_radius=0.38)
            if add_fanout_via:
                vias.append(Via(tx, ty, 0.45, 0.25, net))
                router.mark_via(tx, ty, net, 0.44)
                net_terminals[net].append((1, tx, ty))
            else:
                net_terminals[net].append((0, tx, ty))

    # Join the ten positions of the R1 chain on F.Cu.
    chain_pads: dict[str, list[tuple[float, float]]] = collections.defaultdict(list)
    for pd in all_pads:
        if str(pd["net"]).startswith("R1_N"):
            chain_pads[str(pd["net"])].append((float(pd["wx"]), float(pd["wy"])))
    for net, ends in sorted(chain_pads.items()):
        (ax, ay), (bx, by) = ends
        for x, y in (*((R1_CHAIN_CORNERS[net],) if net in R1_CHAIN_CORNERS else ()), (bx, by)):
            segments.append(Segment(ax, ay, x, y, 0.20, "F.Cu", net))
            ax, ay = x, y

    # Connect every F.Cu GND pad to a nearby dedicated GND via outside GUARD_KEEPOUT_POLY
    gnd_via_offsets: dict[tuple[str, str], tuple[float, float]] = {
        ("C5", "1"): (-0.90, 0.0),
        ("R39", "2"): (0.0, 1.40),
        ("R5", "1"): (1.20, 0.0),
        ("C7", "2"): (0.0, -0.85),
        ("C6", "2"): (0.0, -0.85),
        ("C2", "2"): (0.0, -0.85),
        ("R13", "2"): (0.0, -0.85),
        ("C1", "2"): (0.0, 0.78),
        ("R9", "2"): (0.85, 0.0),
        ("R7", "2"): (1.05, 0.0),
        ("R17", "2"): (0.85, 0.0),
        ("R18", "2"): (0.85, 0.0),
        ("R16", "2"): (0.85, 0.0),
        ("R15", "2"): (0.85, 0.0),
        ("R14", "2"): (0.85, 0.0),
        ("R6", "2"): (0.85, 0.0),
        ("U1", "4"): (1.20, 0.0),
    }
    for pd in all_pads:
        if pd["net"] != "GND" or pd["layer"] != "F.Cu" or pd.get("is_tht") or pd["ref"] == "J1":
            continue
        if pd["ref"] == "Q1":  # source is hand-routed to its GND via
            continue
        wx, wy = float(pd["wx"]), float(pd["wy"])
        dx, dy = gnd_via_offsets.get((str(pd["ref"]), str(pd["num"])), (0.95, 0.0))
        vx, vy = round(wx + dx, 4), round(wy + dy, 4)
        segments.append(Segment(wx, wy, vx, vy, 0.20, "F.Cu", "GND"))
        vias.append(Via(vx, vy, 0.45, 0.25, "GND"))
        router.mark_seg(0, wx, wy, vx, vy, "GND", 0.34)
        router.mark_via(vx, vy, "GND", 0.48)

    # Deterministic non-crossing vertical-tip -> oblique -> 0.50mm-column fanout of J1 F.Cu pads (single-sided PCBA!):
    def _add_fcu_seg(x1: float, y1: float, x2: float, y2: float, width: float, net: str) -> None:
        if abs(x1 - x2) > 1e-5 or abs(y1 - y2) > 1e-5:
            segments.append(Segment(x1, y1, x2, y2, width, "F.Cu", net))
            halo = 0.60 if net == "VPP" else (width / 2.0 + 0.20)
            v_clr = 0.78 if net == "VPP" else (width / 2.0 + 0.38)
            router.mark_seg(0, x1, y1, x2, y2, net, halo, via_radius=v_clr)

    def _escape_j1_fcu(
        cpin: int,
        net: str,
        pts: list[tuple[float, float]],
        *,
        width: float = 0.13,
        add_via: bool = False,
        register_terminal: bool = True,
        term_layer: int = 0,
        start_y_offset: float = 0.0,
    ) -> None:
        px, py = cob_plug_pad_world(cpin)
        cur_x, cur_y = px, round(py + start_y_offset, 4)
        for nx_, ny_ in pts:
            _add_fcu_seg(cur_x, cur_y, nx_, ny_, width, net)
            cur_x, cur_y = nx_, ny_
        if add_via:
            vias.append(Via(cur_x, cur_y, 0.45, 0.25, net))
            router.mark_via(cur_x, cur_y, net, 0.68 if net == "VPP" else 0.46)
        if register_terminal:
            net_terminals[net].append((term_layer, cur_x, cur_y))

    # 2) J1 North/Center/South GND & supply escapes (exact 0.25mm grid vias, >= 0.53mm from VPP on pad 60):
    _escape_j1_fcu(25, "GND", [(31.70, 48.10), (32.00, 47.50)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(24, "DVDD", [(32.10, 48.35), (33.00, 47.50)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(19, "DVDD", [(34.10, 48.35), (34.00, 47.50)], width=0.15, add_via=False, register_terminal=False)
    _add_fcu_seg(34.00, 47.50, 33.00, 47.50, 0.15, "DVDD")
    # Tie North pad 18 (GND) & South pad 53 (GND) straight across J1 cavity to center GND via (34.50, 50.50)
    _escape_j1_fcu(18, "GND", [(34.50, 50.50)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(53, "GND", [(34.50, 50.50)], width=0.15, add_via=False, register_terminal=False)
    # South pad 54 (DVDD) steps East into exact 0.25mm-grid cavity via (35.25, 50.25)
    _escape_j1_fcu(54, "DVDD", [(34.90, 51.30), (35.25, 50.95), (35.25, 50.25)], width=0.14, add_via=True, register_terminal=False)
    # North pad 11 (VDD) to (36.50, 47.50)
    _escape_j1_fcu(11, "VDD", [(37.30, 48.35), (36.50, 47.50)], width=0.15, add_via=True, register_terminal=False)
    # Tie South pad 61 (GND, adjacent to pad 60 VPP!) starting at y_off=-0.27mm North across cavity to pad 10 (GND)
    _escape_j1_fcu(61, "GND", [(37.70, 49.145), (37.70, 47.75), (37.50, 47.50)], width=0.14, add_via=True, register_terminal=False, start_y_offset=-0.27)
    # Tie South pad 62 (DVDD) & North pad 9 (DVDD) inside exact 0.25mm-grid cavity via (38.50, 50.50)
    _escape_j1_fcu(9, "DVDD", [(38.10, 50.50), (38.50, 50.50)], width=0.14, add_via=True, register_terminal=False)
    _escape_j1_fcu(62, "DVDD", [(38.10, 50.50)], width=0.14, add_via=False, register_terminal=False, start_y_offset=-0.27)

    # 3) J1 North-East digital spine pins 8..1 (wx=38.50..41.30, wy=49.145) orthogonal waterfall East-North toward U1:
    digital_north_escapes: list[tuple[int, str, list[tuple[float, float]], bool, int]] = [
        (8, "CLK", [(38.50, 45.25)], False, 0),
        (7, "RST_N", [(38.90, 46.35), (39.00, 46.25), (39.00, 45.75)], True, 1),
        (6, "RO_OUT", [(39.30, 46.70), (40.00, 46.70), (40.00, 45.25)], False, 0),
        (5, "READY", [(39.70, 47.05), (40.75, 47.05), (40.75, 46.50)], True, 1),
        (4, "SPI_SCLK", [(40.10, 47.40), (41.50, 47.40), (41.50, 45.25)], False, 0),
        (3, "SPI_MOSI", [(40.50, 47.75), (42.25, 47.75), (42.25, 46.50)], True, 1),
        (2, "SPI_MISO", [(40.90, 48.10), (43.00, 48.10), (43.00, 45.25)], False, 0),
        (1, "CS_N_AF", [(41.30, 48.45), (43.75, 48.45), (43.75, 46.50)], True, 1),
    ]
    for cpin, net, pts, use_v, t_lyr in digital_north_escapes:
        _escape_j1_fcu(cpin, net, pts, width=0.13, add_via=use_v, register_terminal=True, term_layer=t_lyr)

    # 4) J1 South row supply, HV, analog & CS_N pins (wy=51.855):
    _escape_j1_fcu(44, "DVDD", [(30.90, 52.60), (30.50, 53.50)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(45, "GND", [(31.30, 52.60), (31.25, 54.25)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(46, "VDD", [(31.70, 52.60), (32.00, 53.50)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(51, "PUMP_OUT", [(33.70, 52.60), (33.25, 53.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(52, "VPROG", [(34.10, 52.60), (34.00, 54.25)], width=0.15, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(55, "IREF", [(35.30, 52.60), (34.75, 53.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(56, "VCLAMP", [(35.70, 52.60), (35.50, 54.25)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(57, "VDDH_III", [(36.10, 52.60), (36.25, 53.25)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    # Pins 58 (VDDH_II, West at 36.50) & 59 (VDDH_I, East at 36.90 adjacent to VPP!) escape North into J1 cavity without crossing:
    _escape_j1_fcu(58, "VDDH_II", [(36.50, 50.75), (36.15, 50.75)], width=0.13, add_via=True, register_terminal=True, term_layer=1, start_y_offset=-0.27)
    _escape_j1_fcu(59, "VDDH_I", [(36.90, 50.25)], width=0.13, add_via=True, register_terminal=True, term_layer=1, start_y_offset=-0.27)
    # Pin 60 (VPP, 16V HV >= 0.50 mm clearance!) starts at y_off=+0.27mm and connects directly South to R6 Pad 1 (37.3375, 54.65):
    _escape_j1_fcu(60, "VPP", [(37.30, 54.65), (37.3375, 54.65)], width=0.18, add_via=False, register_terminal=False, start_y_offset=0.27)
    # Pins 68..70 (CS_N_SEL, CS_N_AUX, CS_N_EF) fan South-East onto In2.Cu vias:
    _escape_j1_fcu(68, "CS_N_SEL", [(40.50, 52.60), (40.50, 53.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(69, "CS_N_AUX", [(40.90, 52.60), (41.50, 53.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(70, "CS_N_EF", [(41.30, 52.60), (42.50, 53.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)

    # Low-impedance B.Cu VDD & DVDD power distribution uniting local F.Cu clusters with J1 power vias
    c1_dvdd = next(pd for pd in all_pads if pd["ref"] == "C1" and pd["num"] == "1")
    r9_dvdd = next(pd for pd in all_pads if pd["ref"] == "R9" and pd["num"] == "1")
    segments.append(Segment(float(c1_dvdd["wx"]), 29.50, float(r9_dvdd["wx"]), 29.50, 0.20, "F.Cu", "DVDD"))
    router.mark_seg(0, float(c1_dvdd["wx"]), 29.50, float(r9_dvdd["wx"]), 29.50, "DVDD", 0.34)
    vias.append(Via(58.00, 29.50, 0.45, 0.25, "DVDD"))
    router.mark_via(58.00, 29.50, "DVDD", 0.46)
    c2_vdd = next(pd for pd in all_pads if pd["ref"] == "C2" and pd["num"] == "1")
    r13_vdd = next(pd for pd in all_pads if pd["ref"] == "R13" and pd["num"] == "1")
    for ax, ay, bx, by in (
        (float(c2_vdd["wx"]), 27.50, float(c2_vdd["wx"]), 28.50),
        (float(c2_vdd["wx"]), 28.50, float(r13_vdd["wx"]), 28.50),
        (float(r13_vdd["wx"]), 28.50, float(r13_vdd["wx"]), 27.50),
    ):
        segments.append(Segment(ax, ay, bx, by, 0.16, "F.Cu", "VDD"))
        router.mark_seg(0, ax, ay, bx, by, "VDD", 0.36, via_radius=0.40)
    vias.append(Via(63.25, 14.25, 0.45, 0.25, "VDD"))
    router.mark_via(63.25, 14.25, "VDD", 0.46)
    vias.append(Via(58.00, 28.50, 0.45, 0.25, "VDD"))
    router.mark_via(58.00, 28.50, "VDD", 0.46)

    # Pre-reserve every terminal's landing zone on BOTH layers so earlier nets never moat an unrouted via/pad!
    for r_net, r_terms in net_terminals.items():
        if r_net == "LED_ACT":
            continue
        for t_lyr, tx, ty in r_terms:
            router.mark_seg(t_lyr, tx, ty, tx, ty, r_net, 0.36, via_radius=0.36)
            if t_lyr == 1:
                router.mark_seg(0, tx, ty, tx, ty, r_net, 0.36, via_radius=0.36)

    # Deterministic routing order: HV VPP first, guarded bay second, MCU local signals third, long coil/power trunks last
    def _route_priority(item: tuple[str, list[tuple[int, float, float]]]) -> tuple[int, int, str]:
        nname, terms = item
        if nname == "VPP":
            return (0, len(terms), nname)
        if nname in (
            "PUMP_OUT",
            "VPROG",
            "IREF",
            "VCLAMP",
            "VDDH_I",
            "VDDH_II",
            "VDDH_III",
        ):
            load_order = {
                "PUMP_OUT": 0,
                "VPROG": 1,
                "VDDH_I": 2,
                "VDDH_II": 3,
                "VDDH_III": 4,
                "VCLAMP": 5,
                "IREF": 6,
            }
            return (2, 20 + load_order[nname], nname)
        if nname in (
            "CLK",
            "RST_N",
            "RO_OUT",
            "READY",
            "SPI_SCLK",
            "SPI_MOSI",
            "SPI_MISO",
            "CS_N_AF",
            "CS_N_AUX",
            "CS_N_SEL",
            "CS_N_EF",
        ):
            fast_order = {
                "CLK": 0,
                "READY": 1,
                "RO_OUT": 2,
                "SPI_SCLK": 3,
                "SPI_MOSI": 4,
                "CS_N_SEL": 5,
                "CS_N_AUX": 6,
                "SPI_MISO": 7,
                "CS_N_EF": 8,
                "CS_N_AF": 9,
                "RST_N": 14,
            }
            return (2, fast_order[nname], nname)
        if nname in ("LED_ACT_A", "LED_ACT"):
            led_order = {
                "LED_ACT_A": 0,
                "LED_ACT": 1,
            }
            return (6, led_order[nname], nname)
        if nname == "DVDD":
            return (7, len(terms), nname)
        if nname == "VDD":
            return (9, len(terms), nname)
        if nname in ("SWDIO", "SWCLK", "SWD_NRST"):
            swd_order = {"SWD_NRST": 0, "SWCLK": 1, "SWDIO": 2}
            return (3, 20 + swd_order[nname], nname)
        u1_tier = {
            "READY": -12,
            "RO_OUT": -11,
            "RST_N": -10,
            "CLK": -9,
            "CS_N_AUX": -8,
            "CS_N_SEL": -7,
            "CS_N_EF": -6,
            "SPI_SCLK": -5,
            "SPI_MOSI": -4,
            "SPI_MISO": -3,
            "CS_N_AF": -2,
        }
        return (5, u1_tier.get(nname, 14), nname)

    dvdd_inner_all_vias: list[tuple[float, float]] = []
    dvdd_main_all_vias: list[tuple[float, float]] = []
    for net, terms in sorted(net_terminals.items(), key=_route_priority):
        w = 0.20 if net in ("DVDD", "VDD", "VPP", "VPROG") else 0.15
        if net == "DVDD":
            j1_dvdd_pts = [(33.00, 47.50), (35.25, 50.25), (38.50, 50.50), (30.50, 53.50)]
            dvdd_north = [t for t in terms if t[2] < 22.0]
            dvdd_south = [t for t in terms if t[2] >= 22.0]
            n_v0 = len(vias)
            router.route_net("DVDD", dvdd_north, width=w, segments=segments, vias=vias)
            n_v1 = len(vias)
            router.route_net("DVDD", dvdd_south, width=w, segments=segments, vias=vias)
            dvdd_inner_all_vias = [(50.75, 15.50), (49.25, 19.00)] + [(v_d.x, v_d.y) for v_d in vias[n_v0:n_v1] if v_d.net == "DVDD"]
            dvdd_j1_all_vias = list(j1_dvdd_pts)
            dvdd_main_all_vias = [(58.00, 29.50)] + [(v_d.x, v_d.y) for v_d in vias[n_v1:] if v_d.net == "DVDD"]
            continue
        if net == "VDD":
            vdd_ne = [t for t in terms if t[1] > 58.0 and t[2] < 20.0] + [(0, 63.25, 14.25)]
            router.route_net("VDD", vdd_ne, width=w, segments=segments, vias=vias)
        else:
            router.route_net(net, terms, width=w, segments=segments, vias=vias)

    # Deduplicate/merge overlapping collinear orthogonal segments per (layer, net) and trim backtracked ray tips
    merged_segments: list[Segment] = []
    ortho_groups: dict[tuple[str, str, str, float], list[tuple[float, float, float]]] = collections.defaultdict(list)
    for s in segments:
        if s.net not in ("GND", "GUARD") and s.layer in ("F.Cu", "In2.Cu"):
            if abs(s.x1 - s.x2) <= 1e-5 and abs(s.y1 - s.y2) > 1e-5:
                ortho_groups[(s.layer, s.net, "V", round(s.x1, 4))].append((min(s.y1, s.y2), max(s.y1, s.y2), s.width))
                continue
            if abs(s.y1 - s.y2) <= 1e-5 and abs(s.x1 - s.x2) > 1e-5:
                ortho_groups[(s.layer, s.net, "H", round(s.y1, 4))].append((min(s.x1, s.x2), max(s.x1, s.x2), s.width))
                continue
        merged_segments.append(s)
    for (m_lyr, m_net, orient, fixed_c), spans in ortho_groups.items():
        spans.sort()
        cur_a, cur_b, cur_w = spans[0]
        for nxt_a, nxt_b, nxt_w in spans[1:]:
            if nxt_a <= cur_b + 1e-4:
                cur_b = max(cur_b, nxt_b)
                cur_w = max(cur_w, nxt_w)
            else:
                if orient == "V":
                    merged_segments.append(Segment(fixed_c, cur_a, fixed_c, cur_b, cur_w, m_lyr, m_net))
                else:
                    merged_segments.append(Segment(cur_a, fixed_c, cur_b, fixed_c, cur_w, m_lyr, m_net))
                cur_a, cur_b, cur_w = nxt_a, nxt_b, nxt_w
        if orient == "V":
            merged_segments.append(Segment(fixed_c, cur_a, fixed_c, cur_b, cur_w, m_lyr, m_net))
        else:
            merged_segments.append(Segment(cur_a, fixed_c, cur_b, fixed_c, cur_w, m_lyr, m_net))
    segments = merged_segments

    # Prune any pre-placed dogbone fanout via where the router routed purely on F.Cu (connected on <2 layers)
    keep_pwr_vias = (
        (61.75, 50.75),
        (48.50, 16.75),
        (49.25, 19.00),
        (58.00, 29.50),
        (33.00, 47.50),
        (35.25, 50.25),
        (38.50, 50.50),
        (30.50, 53.50),
        (63.25, 14.25),
        (58.00, 28.50),
        (36.50, 47.50),
        (32.00, 53.50),
    )
    pruned_vias: list[Via] = []
    for v in vias:
        if v.net in ("GND", "GUARD") or (
            v.net in ("DVDD", "VDD")
            and any(abs(v.x - bx) < 1e-3 and abs(v.y - by) < 1e-3 for bx, by in keep_pwr_vias)
        ):
            pruned_vias.append(v)
            continue
        touched_layers = {
            s.layer
            for s in segments
            if s.net == v.net
            and (abs(s.x1 - v.x) > 1e-6 or abs(s.y1 - v.y) > 1e-6 or abs(s.x2 - v.x) > 1e-6 or abs(s.y2 - v.y) > 1e-6)
            and seg_dist_sq(s.x1, s.y1, s2_x := s.x2, s2_y := s.y2, v.x, v.y) <= 1e-4
        }
        if len(touched_layers) >= 2:
            pruned_vias.append(v)
    vias = pruned_vias

    # Trim any backtracked collinear escape-ray tip on In2.Cu/F.Cu so zero [track_dangling] stubs remain
    for idx_s, s in enumerate(list(segments)):
        if s.net in ("GND", "GUARD") or s.layer not in ("F.Cu", "In2.Cu"):
            continue
        if abs(s.x1 - s.x2) > 1e-5 and abs(s.y1 - s.y2) > 1e-5:
            continue
        for end_is_2 in (True, False):
            ex_p, ey_p = (s.x2, s.y2) if end_is_2 else (s.x1, s.y1)
            ox_p, oy_p = (s.x1, s.y1) if end_is_2 else (s.x2, s.y2)
            on_via = any(v.net == s.net and (v.x - ex_p) ** 2 + (v.y - ey_p) ** 2 <= 0.04 for v in vias)
            on_pad = any(
                pd["net"] == s.net
                and (pd["layer"] == s.layer or pd.get("is_tht"))
                and abs(float(pd["wx"]) - ex_p) <= float(pd["w"]) / 2.0 + 0.05
                and abs(float(pd["wy"]) - ey_p) <= float(pd["h"]) / 2.0 + 0.05
                for pd in all_pads
            )
            on_other_seg = any(
                j != idx_s
                and s2.net == s.net
                and s2.layer == s.layer
                and seg_dist_sq(s2.x1, s2.y1, s2.x2, s2.y2, ex_p, ey_p) <= 1e-4
                for j, s2 in enumerate(segments)
            )
            if not (on_via or on_pad or on_other_seg):
                best_t = 0.0
                dx_s, dy_s = ex_p - ox_p, ey_p - oy_p
                l2_s = dx_s * dx_s + dy_s * dy_s
                if l2_s > 1e-9:
                    cand_pts: list[tuple[float, float]] = []
                    for j, s2 in enumerate(segments):
                        if j == idx_s or s2.net != s.net or s2.layer != s.layer:
                            continue
                        cand_pts.extend(((s2.x1, s2.y1), (s2.x2, s2.y2)))
                    for v_c in vias:
                        if v_c.net == s.net:
                            cand_pts.append((v_c.x, v_c.y))
                    for pd_c in all_pads:
                        if pd_c["net"] == s.net and (pd_c["layer"] == s.layer or pd_c.get("is_tht")):
                            cand_pts.append((float(pd_c["wx"]), float(pd_c["wy"])))
                    for px_t, py_t in cand_pts:
                        if seg_dist_sq(ox_p, oy_p, ex_p, ey_p, px_t, py_t) <= 4e-4:
                            t_val = ((px_t - ox_p) * dx_s + (py_t - oy_p) * dy_s) / l2_s
                            if 0.0 < t_val < 1.0 and t_val > best_t:
                                best_t = t_val
                    if best_t > 0.0:
                        nx_p = round(ox_p + best_t * dx_s, 4)
                        ny_p = round(oy_p + best_t * dy_s, 4)
                        if end_is_2:
                            s = Segment(s.x1, s.y1, nx_p, ny_p, s.width, s.layer, s.net)
                        else:
                            s = Segment(nx_p, ny_p, s.x2, s.y2, s.width, s.layer, s.net)
                        segments[idx_s] = s
                    else:
                        # Entire segment from (ox_p, oy_p) to (ex_p, ey_p) is a dead-end stub; drop it
                        segments[idx_s] = Segment(ox_p, oy_p, ox_p, oy_p, s.width, s.layer, "__DROP__")
    segments = [s for s in segments if s.net != "__DROP__"]

    # Route B.Cu power bridges around all final vias & B.Cu tracks
    b_step = 0.125
    bnx = int(round(CAL_COB_W / b_step)) + 1
    bny = int(round(CAL_COB_H / b_step)) + 1

    def _route_bcu_bridge(
        b_net: str, starts_mm: list[tuple[float, float]], goals_mm: list[tuple[float, float]]
    ) -> None:
        b_starts = {(int(round(px_s / b_step)), int(round(py_s / b_step))) for px_s, py_s in starts_mm}
        b_goals = {(int(round(px_g / b_step)), int(round(py_g / b_step))) for px_g, py_g in goals_mm}

        def _bcu_ok(gx_b: int, gy_b: int) -> bool:
            if (gx_b, gy_b) in b_starts or (gx_b, gy_b) in b_goals:
                return True
            wx_b, wy_b = gx_b * b_step, gy_b * b_step
            if not (0.60 <= wx_b <= CAL_COB_W - 0.60 and 0.60 <= wy_b <= CAL_COB_H - 0.60):
                return False
            if point_in_poly(wx_b, wy_b, GUARD_KEEPOUT_POLY) or poly_edge_dist(wx_b, wy_b, GUARD_KEEPOUT_POLY) < 0.45:
                return False
            for _fref, fx_f, fy_f in FIDUCIALS:
                if (wx_b - fx_f) ** 2 + (wy_b - fy_f) ** 2 < (FIDUCIAL_KEEP_RAD + 0.30) ** 2:
                    return False
            if (wx_b - D1_X) ** 2 + (wy_b - D1_Y) ** 2 < 1.35 ** 2:
                return False
            for v_b in vias:
                if v_b.net != b_net:
                    clr_v = 0.78 if v_b.net == "VPP" else 0.47
                    if (v_b.x - wx_b) ** 2 + (v_b.y - wy_b) ** 2 < clr_v * clr_v:
                        return False
            for s_b in segments:
                if s_b.layer == "B.Cu" and s_b.net != b_net:
                    clr_s = 0.75 if s_b.net == "VPP" else (s_b.width / 2.0 + 0.25)
                    if seg_dist_sq(s_b.x1, s_b.y1, s_b.x2, s_b.y2, wx_b, wy_b) < clr_s * clr_s:
                        return False
            for pd_b in all_pads:
                if (pd_b["layer"] == "B.Cu" or pd_b.get("is_tht")) and pd_b["net"] != b_net:
                    if (
                        abs(float(pd_b["wx"]) - wx_b) < float(pd_b["w"]) / 2.0 + 0.26
                        and abs(float(pd_b["wy"]) - wy_b) < float(pd_b["h"]) / 2.0 + 0.26
                    ):
                        return False
            return True

        b_q = collections.deque(sorted(b_starts))
        b_par: dict[tuple[int, int], tuple[int, int] | None] = {st: None for st in b_starts}
        b_hit: tuple[int, int] | None = None
        while b_q:
            cx_b, cy_b = b_q.popleft()
            if (cx_b, cy_b) in b_goals:
                b_hit = (cx_b, cy_b)
                break
            for dx_b, dy_b in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                nx_b, ny_b = cx_b + dx_b, cy_b + dy_b
                if 0 <= nx_b < bnx and 0 <= ny_b < bny and (nx_b, ny_b) not in b_par and _bcu_ok(nx_b, ny_b):
                    b_par[(nx_b, ny_b)] = (cx_b, cy_b)
                    b_q.append((nx_b, ny_b))
        if b_hit is None:
            raise CalCobError(f"failed to route B.Cu {b_net} bridge between {starts_mm} and {goals_mm}")
        b_pts: list[tuple[int, int]] = []
        b_cur: tuple[int, int] | None = b_hit
        while b_cur is not None:
            b_pts.append(b_cur)
            b_cur = b_par[b_cur]
        b_pts.reverse()
        # Compress collinear runs
        comp_b = [b_pts[0]]
        for pt_b in b_pts[1:]:
            if len(comp_b) >= 2:
                dx1_b, dy1_b = comp_b[-1][0] - comp_b[-2][0], comp_b[-1][1] - comp_b[-2][1]
                dx2_b, dy2_b = pt_b[0] - comp_b[-1][0], pt_b[1] - comp_b[-1][1]
                if dx1_b * dy2_b == dy1_b * dx2_b:
                    comp_b[-1] = pt_b
                    continue
            comp_b.append(pt_b)
        for bi in range(len(comp_b) - 1):
            segments.append(
                Segment(
                    round(comp_b[bi][0] * b_step, 4),
                    round(comp_b[bi][1] * b_step, 4),
                    round(comp_b[bi + 1][0] * b_step, 4),
                    round(comp_b[bi + 1][1] * b_step, 4),
                    0.16,
                    "B.Cu",
                    b_net,
                )
            )

    dvdd_live_main = [pt for pt in dvdd_main_all_vias if any(abs(pt[0] - v.x) < 1e-3 and abs(pt[1] - v.y) < 1e-3 for v in vias)]
    dvdd_live_j1 = [pt for pt in dvdd_j1_all_vias if any(abs(pt[0] - v.x) < 1e-3 and abs(pt[1] - v.y) < 1e-3 for v in vias)]
    dvdd_tree = list(dvdd_live_main)
    for d_node in list(dvdd_live_j1) + [(49.25, 19.00), (48.50, 16.75), (61.75, 50.75)]:
        if any(abs(d_node[0] - v.x) < 1e-3 and abs(d_node[1] - v.y) < 1e-3 for v in vias):
            _route_bcu_bridge("DVDD", [d_node], dvdd_tree)
            dvdd_tree.append(d_node)

    vdd_bcu_nodes = [
        (63.25, 14.25),
        (58.00, 28.50),
        (36.50, 47.50),
        (32.00, 53.50),
    ]
    vdd_tree = [vdd_bcu_nodes[0]]
    for v_goal in vdd_bcu_nodes[1:]:
        _route_bcu_bridge("VDD", [v_goal], vdd_tree)
        vdd_tree.append(v_goal)

    # Final via-prune pass after stub removal and B.Cu power bridging so zero [via_dangling] warnings remain
    final_vias: list[Via] = []
    for v in vias:
        if v.net in ("GND", "GUARD"):
            final_vias.append(v)
            continue
        touched_layers = {
            s.layer
            for s in segments
            if s.net == v.net
            and (abs(s.x1 - v.x) > 1e-6 or abs(s.y1 - v.y) > 1e-6 or abs(s.x2 - v.x) > 1e-6 or abs(s.y2 - v.y) > 1e-6)
            and seg_dist_sq(s.x1, s.y1, s.x2, s.y2, v.x, v.y) <= 1e-4
        }
        if len(touched_layers) >= 2:
            final_vias.append(v)
    vias = final_vias

    # Board outline & silkscreen labels in open mask areas (F.SilkS + upward-facing B.SilkS Poka-Yoke mating guide!)
    graphics.extend(
        [
            f'\t(gr_rect (start 0 0) (end {fmt(CAL_COB_W)} {fmt(CAL_COB_H)}) '
            f'(stroke (width 0.15) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{uid("gr:edge")}"))',
            f'\t(gr_text "CAL-COB V2" (at 51.5 47.0 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:title")}") (effects (font (size 0.85 0.85) (thickness 0.15))))',
            f'\t(gr_text "100% TOP SMD" (at 51.5 49.2 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:sub")}") (effects (font (size 0.80 0.80) (thickness 0.14))))',
            f'\t(gr_text "SPI" (at 62.15 6.10 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:led:d1")}") (effects (font (size 0.80 0.80) (thickness 0.14))))',
            f'\t(gr_text "SWD" (at 59.8 50.5 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:swd:lbl")}") (effects (font (size 0.80 0.80) (thickness 0.14))))',
            f'\t(gr_text "THIS SIDE UP" (at 52.0 2.0 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:b:orient")}") (effects (font (size 0.80 0.80) (thickness 0.14)) (justify mirror)))',
            f'\t(gr_text "J1 PLUG BELOW (4.0mm)" (at 34.5 50.5 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:b:j1")}") (effects (font (size 0.80 0.80) (thickness 0.14)) (justify mirror)))',
            f'\t(gr_text "SPI_ACT" (at 62.15 6.10 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:b:led")}") (effects (font (size 0.80 0.80) (thickness 0.14)) (justify mirror)))',
            f'\t(gr_text "SWD 1:3V3" (at 59.5 46.0 90) (layer "B.SilkS") '
            f'(uuid "{uid("gr:b:swd")}") (effects (font (size 0.80 0.80) (thickness 0.14)) (justify mirror)))',
        ]
    )

    for jref, jname, jcolor, jy, _jstd in JUMPER_BOXES:
        for t_idx, (txt, tx_, ty_, size) in enumerate(
            (
                (jname, 37.4, jy - 2.1, 1.2),
                (jcolor, 37.4, jy - 0.3, 1.0),
                *((line, lx_, jy + 2.15, 0.8) for line, lx_ in JUMPER_COLUMNS_X.items() if jref != "J3"),
            )
        ):
            graphics.append(
                f'\t(gr_text "{txt}" (at {fmt(tx_)} {fmt(ty_)} 0) (layer "B.SilkS") '
                f'(uuid "{uid(f"gr:b:{jref}:{t_idx}")}") (effects (font (size {size} {size}) '
                f"(thickness {fmt(size * 0.16)})) (justify mirror)))"
            )
    graphics.append(
        f'\t(gr_text "4 SHUNTS, ONE COLOR, ONE BOX" (at 21.0 24.0 90) (layer "B.SilkS") '
        f'(uuid "{uid("gr:b:jumper-rule")}") (effects (font (size 0.8 0.8) (thickness 0.14)) (justify mirror)))'
    )

    zones_sexp = build_in1_gnd_zone(vias, segments, all_pads, net_ids["GND"])

    fp_cache: dict[str, str] = {}
    fps_sexp = "\n".join(format_footprint(p, net_ids, fp_cache) for p in parts)
    nets_sexp = "\n".join(
        f'\t(net {nid} "{nname}")' for nname, nid in sorted(net_ids.items(), key=lambda kv: kv[1])
    )
    segs_sexp = "\n".join(
        f"\t(segment (start {fmt(s.x1)} {fmt(s.y1)}) (end {fmt(s.x2)} {fmt(s.y2)}) "
        f'(width {fmt(s.width)}) (layer "{s.layer}") (net {net_ids[s.net]}) '
        f'(uuid "{uid(f"seg:{i}:{s.net}:{s.layer}")}"))'
        for i, s in enumerate(segments)
        if abs(s.x1 - s.x2) > 1e-6 or abs(s.y1 - s.y2) > 1e-6
    )
    vias_sexp = "\n".join(
        f"\t(via (at {fmt(v.x)} {fmt(v.y)}) (size {fmt(v.size)}) (drill {fmt(v.drill)}) "
        f'(layers "F.Cu" "B.Cu") (net {net_ids[v.net]}) (uuid "{uid(f"via:{i}:{v.net}")}"))'
        for i, v in enumerate(vias)
    )

    pcb_text = generate_board_text(
        title="Surrogate Silicon Metrology Mezzanine (cal_cob v2, 66x57 mm single-sided SMT)",
        date="2026-12-25",
        rev="D",
        source="scripts/cal_cob_pcb.py",
        nets_sexp=nets_sexp,
        body="\n".join((fps_sexp, *graphics, segs_sexp, vias_sexp, zones_sexp)),
    )

    dru_text = (
        "(version 1)\n\n"
        "# IPC-2221B >= 0.50 mm HV clearance on VPP outside the fixed 0.40 mm pitch J1 mezzanine plug\n"
        '(rule "cal_cob_vpp_hv_clearance"\n'
        "\t(condition \"(A.NetName == 'VPP' || B.NetName == 'VPP') && !(A.memberOfFootprint('J1') || B.memberOfFootprint('J1'))\")\n"
        "\t(constraint clearance (min 0.50mm))\n"
        ")\n"
    )

    pro_data = json.loads((BOARD_DIR / "board.kicad_pro").read_text(encoding="utf-8"))
    pro_data["meta"]["filename"] = "cal_cob.kicad_pro"
    pro_text = json.dumps(pro_data, indent=2) + "\n"

    return {
        "cal_cob.kicad_pcb": pcb_text,
        "cal_cob.kicad_dru": dru_text,
        "cal_cob.kicad_pro": pro_text,
    }


def build_bom_rows() -> list[dict[str, str]]:
    return [
        {
            "Refs": "J1",
            "Value": "HC-PBB40C-70DP-0.4V-02",
            "Footprint": PLUG_FP,
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C19089236.html",
            "Description": "HCTL 70-pin 0.40mm COB-side mezzanine plug on F.Cu (single-sided PCBA, mated upside-down onto 4.0mm board J1; LCSC C19089236 / -40..125C C55084521)",
        },
        {
            "Refs": "J2",
            "Value": "SWD_1x05_THT",
            "Footprint": SWD_FP,
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C2337.html",
            "Description": "Standard 0.1-inch (2.54mm) 1x05 vertical through-hole SWD programming header (1=3V3, 2=SWCLK, 3=GND, 4=SWDIO, 5=NRST; friction-fit or hand-solder, LCSC C2337)",
        },
        {
            "Refs": "D1",
            "Value": "GREEN_SPI",
            "Footprint": LED_FP,
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C12624.html",
            "Description": "0603 emerald-green SPI/status bring-up LED (KENTO KT-0603G, LCSC C12624; software-off during <20 fA open-floor sweeps)",
        },
        {
            "Refs": "U1",
            "Value": "STM32G031G8U6",
            "Footprint": MCU_FP,
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C432211.html",
            "Description": "STM32G031G8U6 Arm Cortex-M0+ 64 MHz 3.3V UFQFN-28 surrogate silicon SPI controller (LCSC C432211)",
        },
        *(
            {
                "Refs": jref,
                "Value": f"{jname}_{jcolor}_2x04_THT",
                "Footprint": JUMPER_FP,
                "Qty": "1",
                "DNP": "",
                "Datasheet": "",
                "Description": f"0.1-inch 2x04 THT jumper box {jname}, hand-soldered from B.Cu; takes four {jcolor.lower()} 2.54 mm shunts",
            }
            for jref, jname, jcolor, _jy, _jstd in JUMPER_BOXES
        ),
        {
            "Refs": "Q1",
            "Value": "BSS138",
            "Footprint": NMOS_FP,
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C52895.html",
            "Description": "BSS138 discrete reference N-channel MOSFET SOT-23 (LCSC C52895, box J6: D=F1/S1, G=F2/S2, S=GND)",
        },
        {
            "Refs": ",".join(row[0] for row in R1_CHAIN if row[0] in R1_CHAIN_10G),
            "Value": "10G",
            "Footprint": "Resistor_SMD:R_1206_3216Metric",
            "Qty": str(len(R1_CHAIN_10G)),
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C4168972.html",
            "Description": "TE RH73X2B10GKTN 10 Gohm 10%, five in series = 50 Gohm standard (F1 -> GND, unswitched, LCSC C4168972)",
        },
        {
            "Refs": ",".join(row[0] for row in R1_CHAIN if row[0] not in R1_CHAIN_10G),
            "Value": "0R",
            "Footprint": "Resistor_SMD:R_1206_3216Metric",
            "Qty": str(len(R1_CHAIN) - len(R1_CHAIN_10G)),
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C17888.html",
            "Description": "UNI-ROYAL 1206W4F0000T5E 0 ohm links from the F1 standard to GND (LCSC C17888)",
        },
        {
            "Refs": "R2,R4",
            "Value": "22R",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "2",
            "DNP": "",
            "Datasheet": "",
            "Description": "22 ohm 1% 0603 force-lead CMOS mux Ron emulators on the box J4 4-wire Kelvin bridge",
        },
        {
            "Refs": "R3",
            "Value": "1.000k_0.05%",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C1863024.html",
            "Description": "Panasonic ERA-3VRW1001V 1.000 kohm 0.05% 10ppm/C thin-film 0603 Kelvin reference (LCSC C1863024, box J4)",
        },
        {
            "Refs": "R5",
            "Value": "1G",
            "Footprint": "Resistor_SMD:R_2010_5025Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C3933508.html",
            "Description": "Vishay CRHV2010AF1G00FKE1 1.00 Gohm 1% high-Z standard (F2 -> GND, unswitched, LCSC C3933508)",
        },
        {
            "Refs": "R6",
            "Value": "100k",
            "Footprint": "Resistor_SMD:R_0805_2012Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "100 kohm 0805 HV program load on VPP (160 uA @ 16 V, >= 0.50 mm HV clearance)",
        },
        {
            "Refs": "R7",
            "Value": "220R",
            "Footprint": "Resistor_SMD:R_1206_3216Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "220 ohm 0.25W 1206 eFuse program pulse load on VPROG (22.7 mA @ 5 V)",
        },
        {
            "Refs": "R8",
            "Value": "100k",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "100 kohm 0603 pull-up from DVDD to PUMP_OUT for K3 relay and PUMP_MON verification",
        },
        {
            "Refs": "R9",
            "Value": "3.3k",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "3.30 kohm 0.1% 0603 DVDD cold-screen & quiescent signature load (1.000 mA @ 3.300 V)",
        },
        {
            "Refs": "R13,R14",
            "Value": "10.0k_0.1%",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "2",
            "DNP": "",
            "Datasheet": "",
            "Description": "10.0 kohm 0.1% 0603 precision cold-screen & bias loads on VDD and VDDH_I",
        },
        {
            "Refs": "R15",
            "Value": "20.0k_0.1%",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "20.0 kohm 0.1% 0603 pin-unique cold-screen & bias load on VDDH_II",
        },
        {
            "Refs": "R16",
            "Value": "49.9k_0.1%",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "49.9 kohm 0.1% 0603 pin-unique cold-screen & bias load on VDDH_III",
        },
        {
            "Refs": "R17",
            "Value": "100.0k_0.1%",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "100.0 kohm 0.1% 0603 IREF SMA (J35) reference current load (10.00 uA @ 1.000 V)",
        },
        {
            "Refs": "R18",
            "Value": "10.00k_0.1%",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "10.00 kohm 0.1% 0603 VCLAMP SMA (J36) clamp bias load (100.0 uA @ 1.000 V)",
        },
        {
            "Refs": "R19",
            "Value": "10k",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "10 kohm 0603 pull-up resistor on MCU SWD_NRST",
        },
        {
            "Refs": "R20",
            "Value": "2.2k",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C4190.html",
            "Description": "2.2 kohm 0603 series current-limiting resistor for the D1 (SPI_ACT) bring-up LED",
        },
        {
            "Refs": "C5",
            "Value": "10.0p_1%_C0G",
            "Footprint": "Capacitor_SMD:C_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "KEMET CBR06C100F5GAC 10.0 pF 1% Hi-Q C0G 0603 permanent F4 witness (LCSC C2171203)",
        },
        {
            "Refs": "C4",
            "Value": "100.0p_1%_C0G",
            "Footprint": "Capacitor_SMD:C_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C513648.html",
            "Description": "Yageo CC0603FRNPO9BN101 100.0 pF +/-1% C0G/NP0 0603 floating 4TP standard (LCSC C513648, box J5)",
        },
        {
            "Refs": "C1,C2",
            "Value": "1u",
            "Footprint": "Capacitor_SMD:C_0603_1608Metric",
            "Qty": "2",
            "DNP": "",
            "Datasheet": "",
            "Description": "1 uF 0603 supply decoupling capacitors on DVDD and VDD",
        },
        {
            "Refs": "C6,C7",
            "Value": "100n",
            "Footprint": "Capacitor_SMD:C_0603_1608Metric",
            "Qty": "2",
            "DNP": "",
            "Datasheet": "",
            "Description": "100 nF 0603 MCU supply decoupling and SWD_NRST filter capacitors",
        },
    ]


def _ref_sort_key(ref: str) -> tuple[str, int]:
    m = re.match(r"^([A-Za-z]+)(\d+)$", ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)


def export_jlcpcb_assembly_files(pcb_path: Path, fab_dir: Path) -> None:
    """Emit turnkey JLCPCB SMT BOM (cal_cob-jlcpcb-bom.csv) and CPL (cal_cob-jlcpcb-cpl.csv)."""
    tree = parse_sexp(pcb_path.read_text(encoding="utf-8"), str(pcb_path))[0]
    smt_items: list[dict[str, object]] = []
    for fp in find_all(tree, "footprint"):
        fp_id = str(fp[1])
        pkg = fp_id.split(":", 1)[-1]
        props: dict[str, str] = {}
        side = "F.Cu"
        fx, fy, frot = 0.0, 0.0, 0.0
        for child in fp[2:]:
            if not isinstance(child, list) or not child:
                continue
            tag = child[0]
            if tag == "layer" and len(child) >= 2:
                side = str(child[1])
            elif tag == "at" and len(child) >= 3:
                fx = float(child[1])
                fy = float(child[2])
                frot = float(child[3]) if len(child) >= 4 else 0.0
            elif tag == "property" and len(child) >= 3:
                props[str(child[1])] = str(child[2])
        lcsc = props.get("LCSC", "").strip()
        ref = props.get("Reference", "").strip()
        val = props.get("Value", "").strip()
        if not lcsc or not ref:
            continue
        smt_items.append(
            {
                "ref": ref,
                "val": val,
                "pkg": pkg,
                "lcsc": lcsc,
                "x": fx,
                "y": fy,
                "rot": frot,
                "side": side,
            }
        )

    smt_items.sort(key=lambda d: _ref_sort_key(str(d["ref"])))
    groups: dict[tuple[str, str], list[dict[str, object]]] = collections.defaultdict(list)
    for item in smt_items:
        groups[(str(item["pkg"]), str(item["lcsc"]))].append(item)

    bom_buf = io.StringIO()
    bom_writer = csv.writer(bom_buf, lineterminator="\n")
    bom_writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    bom_rows = []
    for (pkg, lcsc), items in groups.items():
        vals = "; ".join(sorted({str(it["val"]) for it in items if str(it["val"]).strip()}))
        refs = ",".join(str(it["ref"]) for it in sorted(items, key=lambda it: _ref_sort_key(str(it["ref"]))))
        bom_rows.append((vals, pkg, lcsc, refs))
    bom_rows.sort()
    for vals, pkg, lcsc, refs in bom_rows:
        bom_writer.writerow([vals, refs, pkg, lcsc])
    (fab_dir / "cal_cob-jlcpcb-bom.csv").write_text(bom_buf.getvalue(), encoding="utf-8", newline="\n")

    cpl_buf = io.StringIO()
    cpl_writer = csv.writer(cpl_buf, lineterminator="\n")
    cpl_writer.writerow(["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"])
    for item in smt_items:
        pkg = str(item["pkg"])
        rot = jlcpcb_rotation(pkg, float(item["rot"]), str(item["lcsc"]))
        layer = "Top" if item["side"] == "F.Cu" else "Bottom"
        cpl_writer.writerow(
            [
                str(item["ref"]),
                str(item["val"]),
                pkg,
                f"{float(item['x']):.4f}mm",
                f"{-float(item['y']):.4f}mm",
                f"{rot:.1f}",
                layer,
            ]
        )
    (fab_dir / "cal_cob-jlcpcb-cpl.csv").write_text(cpl_buf.getvalue(), encoding="utf-8", newline="\n")


def export_fabrication_outputs(board_dir: Path, fab_dir: Path, quiet: bool = False) -> None:
    def bill_of_materials(cli: KicadCliRunner) -> None:
        bom_path = fab_dir / "cal_cob-bom.csv"
        fieldnames = ["Refs", "Value", "Footprint", "Qty", "DNP", "Datasheet", "Description"]
        with bom_path.open("w", encoding="utf-8", newline="\n") as f:
            writer = csv.DictWriter(
                f, fieldnames=fieldnames, quoting=csv.QUOTE_ALL, lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(build_bom_rows())

        export_jlcpcb_assembly_files(board_dir / "cal_cob.kicad_pcb", fab_dir)

    export_pcb_fabrication(
        KicadCliRunner(board_dir, quiet=quiet, error_type=CalCobError),
        fab_dir,
        stem="cal_cob",
        pdf_layers="F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,F.Fab,B.Fab,Edge.Cuts",
        date="2026-12-25",
        assembly_step=bill_of_materials,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate board/cal_cob.kicad_pcb or check that committed calibration COB files are current."
    )
    parser.add_argument(
        "--write", action="store_true", help="write board/cal_cob.kicad_{pcb,dru,pro}"
    )
    parser.add_argument(
        "--fab",
        action="store_true",
        help="with --write, run kicad-cli DRC and emit fabrication outputs under board/fab/cal_cob/",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="check that committed calibration COB files match generator output (default when --write is omitted)",
    )
    parser.add_argument("--output", type=Path, default=BOARD_DIR)
    parser.add_argument("--fab-dir", type=Path, default=FAB_DIR)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    try:
        files = generate()
        stale = []
        for name, text in files.items():
            path = args.output / name
            if args.write:
                args.output.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8", newline="\n")
            elif not path.is_file() or path.read_bytes().decode("utf-8") != text:
                stale.append(name)

        if args.write:
            if not args.quiet:
                print(f"wrote {len(files)} calibration COB files to {args.output}")
            if args.fab:
                export_fabrication_outputs(args.output, args.fab_dir, quiet=args.quiet)
            return 0

        if stale:
            print(
                f"stale or missing: {', '.join(stale)}; run python3 scripts/cal_cob_pcb.py --write",
                file=sys.stderr,
            )
            return 1

        if not args.quiet:
            print(f"{len(files)} calibration COB files are current")
        return 0
    except (CalCobError, SexpError, bnc.NetlistError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
