#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the 43.0 x 46.75 mm Active SPI + Coaxial-Guarded Reed-Relay ``cal_cob`` v2.

Emits ``board/cal_cob.kicad_pcb``, ``board/cal_cob.kicad_dru``, and
``board/cal_cob.kicad_pro`` deterministically from ``docs/board/pinmap.csv``
using the Python standard library only, and (with ``--fab``) invokes
``kicad-cli`` to verify 0-violation ``--severity-all`` DRC and emit JLCPCB-ready
Gerbers, Excellon drills, BOM, pick-and-place CPL, IPC-D-356A netlist, and PCB
PDF under ``board/fab/cal_cob/``.

Architecture ("Surrogate Silicon Metrology Mezzanine"):
  * Overhanging 43.0 x 46.75 mm 4-layer 1.6 mm ENIG mezzanine card with 100%
    3D Z-height clearance over ``board/board.kicad_pcb`` at >= 2.0 mm stack height.
  * Bottom (``B.Cu``): ``J1`` (``HC-PBB40C-70DP-0.4V-02`` 70-pin 0.40 mm mezzanine
    plug, LCSC C19089236) at (27.0, 30.70) rotated 90 deg is the ONLY bottom
    component; ``B.Cu`` over the motherboard's north bare-ENIG guarded corridor
    (``x < 22.5``) is completely free of components and signal routing (carrying
    only the ``GUARD``-potential outer perimeter ring).
  * Guarded Bare-ENIG Metrology Bay (``GUARD_KEEPOUT_POLY``, zero ``In1.Cu``
    ``GND`` plane underneath, 4-layer stitched bare-ENIG ``GUARD`` ring with
    ``F.Mask`` and ``B.Mask`` openings):
      - Permanent unswitched primary witnesses (zero relays attached):
          * ``S4``: Pure bare-ENIG Guarded ``Open`` (< 5 fA floor & bare C_open witness)
          * ``F4``: Pure bare-ENIG Guarded ``C5 = 10.0 pF +/-0.05 pF C0G/NP0`` -> ``GND``
      - SPI-switched coaxial-guarded 10-Tohm reed-relay matrix (``K1..K18``,
        Standex-Meder ``CRF03-1A`` 3.0V-coil straddling the ``GUARD`` wall: switch
        pads inside, coaxial ``SHIELD`` pads on ``GUARD``, coil pads strictly outside):
          * ``ADDR = 510`` (``Open``, default at reset / ``MEAS_EN=0``): all relays open
          * ``ADDR = 511`` (``Short``): 4-wire Kelvin solid-copper ``KELVIN_STAR`` short
          * ``ADDR = 1``: ``F1 -> R2 (22R) -> S1 -> R3 (1.000k 0.05% 10ppm) -> S2 -> R4 (22R) -> F2``
          * ``ADDR = 2``: ``F1/S1 -> R1 (100 Gohm 1206 Ohmite HVC1206T1009JET) -> GND``
          * ``ADDR = 3``: ``F1/S1 -> R5 (1.00 Gohm 0805 Ohmite HVC0805T1007FET) -> GND``
          * ``ADDR = 452``: ``F1/S1 <-> C3 (10.0 pF +/-0.05 pF C0G/NP0) <-> F2/S2`` (floating 4TP)
          * ``ADDR = 454``: ``F1/S1 <-> C4 (100.0 pF +/-1% C0G/NP0) <-> F2/S2`` (floating 4TP)
          * ``ADDR = 256``: ``Q1`` (``BSS138`` discrete NMOS: ``D=F1/S1, G=F2/S2, S=F3/S3``)
  * Active SPI MCU & Flyback-Clamped Coil Driver Bay (strictly outside ``GUARD_KEEPOUT_POLY``):
      - ``U1`` (``STM32G031G8U6`` UFQFN-28 on ``DVDD``, LCSC C432211) + ``J2``
        (``SWD_1x05_THT`` standard 0.1-inch / 2.54 mm 1x05 vertical through-hole SWD header;
        friction-fit or hand-solderable over open motherboard bay) + ``D1`` software-darkenable
        0603 ``SPI_ACT`` green bring-up LED (extinguished during < 20 fA analog sweeps; there is
        deliberately no relay-active LED, since any LED on a coil driver conducts whenever that
        relay is selected) wired to ``CLK``,
        ``RST_N``, ``SPI_SCLK``, ``SPI_MOSI``, tri-stated ``SPI_MISO``, ``CS_N_SEL``,
        ``CS_N_AUX``, ``CS_N_AF``, ``CS_N_EF``, ``READY``, and ``RO_OUT``.
      - ``U2``, ``U3`` (TI ``ULN2003LVPWR`` TSSOP-16 7-ch 3.3V CMOS-input low-side
        relay drivers with integrated ``COM`` flyback clamp diodes to ``VDD``,
        LCSC C2870605) powering 3.0V relay coils from ``VDD`` (3.3 V).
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
import fnmatch
import heapq
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_sexp import SexpError, block, find_all, parse_sexp  # noqa: E402
import board_netlist_check as bnc  # noqa: E402

BOARD_DIR = REPO_ROOT / "board"
LIB_DIR = BOARD_DIR / "lib"
PINMAP_FILE = REPO_ROOT / "docs/board/pinmap.csv"
UPSTREAM_SCH = REPO_ROOT / "docs/board/upstream/motherboards.kicad_sch"
FAB_DIR = BOARD_DIR / "fab" / "cal_cob"

CAL_COB_W = 45.0
CAL_COB_H = 54.50
EDGE_PULLBACK = 0.40

PLUG_FP = "Connector_Mezzanine:CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02"
PLUG_X = 25.50
PLUG_Y = 48.50
PLUG_ROT = 180.0

RELAY_FP = "Relay_SMD:Relay_Reed_Coaxial_CRF03-1A"
MCU_FP = "Package_DFN_QFN:QFN-28_4x4mm_P0.5mm"
DRV_FP = "Package_SO:TSSOP-16_4.4x5mm_P0.65mm"
SWD_FP = "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical"
LED_FP = "LED_SMD:LED_0603_1608Metric"
NMOS_FP = "Package_TO_SOT_SMD:SOT-23"

# Guarded metrology keepout polygon (zero In1.Cu GND plane underneath; bare-ENIG GUARD perimeter)
GUARD_KEEPOUT_POLY: tuple[tuple[float, float], ...] = (
    (7.70, 3.00),
    (22.30, 3.00),
    (22.30, 40.45),
    (22.10, 40.45),
    (22.10, 47.80),
    (17.10, 47.80),
    (17.10, 40.45),
    (13.40, 40.45),
    (13.40, 46.40),
    (7.70, 46.40),
)

FIDUCIALS: tuple[tuple[str, float, float], ...] = (
    ("FID1", 42.55, 2.40),
    ("FID2", 43.00, 52.50),
    ("FID3", 2.00, 52.50),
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
        "PORT2_STAR",
        "KB_F1",
        "KB_S1",
        "KB_S2",
        "KB_F2",
        "N_100G",
        "N_1G",
        "C3_H",
        "C4_H",
        "Q1_D",
        "Q1_G",
        "Q1_S",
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


def point_in_poly(x: float, y: float, poly: tuple[tuple[float, float], ...]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi):
            inside = not inside
        j = i
    return inside


def seg_dist_sq(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> float:
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    qx, qy = ax + t * dx, ay + t * dy
    return (px - qx) ** 2 + (py - qy) ** 2


def poly_edge_dist(x: float, y: float, poly: tuple[tuple[float, float], ...]) -> float:
    best = float("inf")
    for i in range(len(poly)):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % len(poly)]
        d2 = seg_dist_sq(ax, ay, bx, by, x, y)
        if d2 < best:
            best = d2
    return math.sqrt(best)


def regular_ngon(
    cx: float, cy: float, rad: float, sides: int = 16
) -> tuple[tuple[float, float], ...]:
    return tuple(
        (
            round(cx + rad * math.cos(2.0 * math.pi * i / sides), 4),
            round(cy + rad * math.sin(2.0 * math.pi * i / sides), 4),
        )
        for i in range(sides)
    )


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


def resolve_footprint_path(fp_id: str, lib_dir: Path = LIB_DIR) -> Path:
    lib, name = fp_id.split(":", 1)
    candidates = [
        lib_dir / f"{lib}.pretty" / f"{name}.kicad_mod",
        lib_dir / "kicad" / f"{lib}.pretty" / f"{name}.kicad_mod",
    ]
    env_dir = os.environ.get("KICAD10_FOOTPRINT_DIR") or os.environ.get("KICAD_FOOTPRINT_DIR")
    if env_dir:
        candidates.append(Path(env_dir) / f"{lib}.pretty" / f"{name}.kicad_mod")
    candidates.extend(
        [
            Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
            / f"{lib}.pretty"
            / f"{name}.kicad_mod",
            Path("/usr/share/kicad/footprints") / f"{lib}.pretty" / f"{name}.kicad_mod",
        ]
    )
    for path in candidates:
        if path.is_file():
            return path
    raise CalCobError(f"footprint not found: {fp_id}")


def extract_part_pads(
    part: PlacedPart, parsed_cache: dict[str, list[tuple[str, float, float, float, float, bool]]]
) -> list[dict[str, object]]:
    """Return world pad geometries ``(num, wx, wy, w, h, layer, net, is_tht)`` for ``part``."""
    if part.fp_id not in parsed_cache:
        tree = parse_sexp(
            resolve_footprint_path(part.fp_id).read_text(encoding="utf-8"), part.fp_id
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
        cache[part.fp_id] = resolve_footprint_path(part.fp_id).read_text(encoding="utf-8")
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
    if part.ref == "R1":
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
        if lyr == 1 and (wx - 41.15) ** 2 + (wy - 7.90) ** 2 <= 1.15 ** 2:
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
    """Build keyhole-connected In1.Cu GND reference plane excluding GUARD_KEEPOUT_POLY and fiducials."""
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
            if not point_in_poly(cx, cy, GUARD_KEEPOUT_POLY):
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

    for _fref, fx, fy in FIDUCIALS:
        carve_seg(fx, fy, fx, fy, FIDUCIAL_KEEP_RAD + 0.25)

    # Copper-free translucent FR-4 optical lightpipe aperture behind D1 (41.15, 7.90) for top-down webcam bring-up
    carve_seg(41.15, 7.90, 41.15, 7.90, 0.95)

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

    ko_pts = " ".join(f"(xy {fmt(x)} {fmt(y)})" for x, y in GUARD_KEEPOUT_POLY)
    fid_zones = []
    for fref, fx, fy in FIDUCIALS:
        f_pts = " ".join(
            f"(xy {fmt(px)} {fmt(py)})" for px, py in regular_ngon(fx, fy, FIDUCIAL_KEEP_RAD, 16)
        )
        fid_zones.append(
            f"\t(zone\n"
            f"\t\t(net 0)\n"
            f'\t\t(net_name "")\n'
            f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")\n'
            f'\t\t(uuid "{uid("zone:ko:fid:" + fref)}")\n'
            f'\t\t(name "fiducial_keepout_{fref}")\n'
            f"\t\t(hatch edge 0.5)\n"
            f"\t\t(connect_pads (clearance 0))\n"
            f"\t\t(min_thickness 0.15)\n"
            f"\t\t(filled_areas_thickness no)\n"
            f"\t\t(keepout\n"
            f"\t\t\t(tracks not_allowed)\n"
            f"\t\t\t(vias not_allowed)\n"
            f"\t\t\t(pads allowed)\n"
            f"\t\t\t(copperpour not_allowed)\n"
            f"\t\t\t(footprints allowed)\n"
            f"\t\t)\n"
            f"\t\t(fill (thermal_gap 0.25) (thermal_bridge_width 0.25))\n"
            f"\t\t(polygon (pts {f_pts}))\n"
            f"\t)\n"
        )

    ep = EDGE_PULLBACK
    w_ep = CAL_COB_W - ep
    h_ep = CAL_COB_H - ep
    gnd_outline = (
        f"(xy {fmt(ep)} {fmt(ep)}) (xy {fmt(w_ep)} {fmt(ep)}) "
        f"(xy {fmt(w_ep)} {fmt(h_ep)}) (xy {fmt(ep)} {fmt(h_ep)})"
    )

    return (
        "".join(fid_zones)
        + f"\t(zone\n"
        f"\t\t(net 0)\n"
        f'\t\t(net_name "")\n'
        f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")\n'
        f'\t\t(uuid "{uid("zone:ko:guard")}")\n'
        f'\t\t(name "guarded_cal_keepout")\n'
        f"\t\t(hatch edge 0.5)\n"
        f"\t\t(connect_pads (clearance 0))\n"
        f"\t\t(min_thickness 0.15)\n"
        f"\t\t(filled_areas_thickness no)\n"
        f"\t\t(keepout\n"
        f"\t\t\t(tracks allowed)\n"
        f"\t\t\t(vias allowed)\n"
        f"\t\t\t(pads allowed)\n"
        f"\t\t\t(copperpour not_allowed)\n"
        f"\t\t\t(footprints allowed)\n"
        f"\t\t)\n"
        f"\t\t(fill (thermal_gap 0.25) (thermal_bridge_width 0.25))\n"
        f"\t\t(polygon (pts {ko_pts}))\n"
        f"\t)\n"
        f"\t(zone\n"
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


def generate() -> dict[str, str]:
    cob_nets = load_cob_pin_nets()
    internal_nets = {
        "GND",
        "DVDD",
        "VDD",
        "GUARD",
        "KELVIN_STAR",
        "PORT2_STAR",
        "KB_F1",
        "KB_S1",
        "KB_S2",
        "KB_F2",
        "N_100G",
        "N_1G",
        "C3_H",
        "C4_H",
        "Q1_D",
        "Q1_G",
        "Q1_S",
        "SWDIO",
        "SWCLK",
        "SWD_NRST",
        "LED_ACT",
        "LED_ACT_A",
        *(f"GPIO_DRV{i}" for i in range(1, 10)),
        *(f"COIL_DRV{i}" for i in range(1, 10)),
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

    # 3. Sector A — Coaxial-Guarded 10-Tohm SMD Reed-Relay Matrix (K1..K18) straddling GUARD walls
    # West wall (x = 7.85): Coil pads face out, shield pads sit on GUARD, and switch pads face in.
    # Both rows use at least 4.85 mm pitch for the 4.40 mm relay bodies and their courtyards.
    west_relays = [
        ("K1", 5.35, "F1", "KELVIN_STAR", "COIL_DRV1", "F1 -> KELVIN_STAR force-HI reed"),
        ("K2", 10.20, "S1", "KELVIN_STAR", "COIL_DRV1", "S1 -> KELVIN_STAR sense-HI reed"),
        ("K3", 15.05, "S2", "KELVIN_STAR", "COIL_DRV2", "S2 -> KELVIN_STAR 4-wire Short sense-LO reed"),
        ("K4", 19.90, "F2", "KELVIN_STAR", "COIL_DRV2", "F2 -> KELVIN_STAR 4-wire Short force-LO reed"),
        ("K5", 24.75, "F2", "PORT2_STAR", "COIL_DRV3", "F2 -> PORT2_STAR force-LO reed"),
        ("K6", 29.60, "S2", "PORT2_STAR", "COIL_DRV3", "S2 -> PORT2_STAR sense-LO reed"),
        ("K7", 34.45, "F1", "KB_F1", "COIL_DRV4", "ADDR=1 1.000k Kelvin bridge F1 force reed"),
        ("K8", 39.30, "S1", "KB_S1", "COIL_DRV4", "ADDR=1 1.000k Kelvin bridge S1 sense reed"),
        ("K9", 44.15, "S2", "KB_S2", "COIL_DRV4", "ADDR=1 1.000k Kelvin bridge S2 sense reed"),
    ]
    for kref, ky, sw1, sw2, cdrv, desc in west_relays:
        parts.append(
            PlacedPart(
                ref=kref,
                value="CRF03-1A",
                fp_id=RELAY_FP,
                x=7.85,
                y=ky,
                rot=0.0,
                side="B.Cu",
                pad_nets={
                    "1": sw1,
                    "2": sw2,
                    "3": "GUARD",
                    "4": "GUARD",
                    "5": "VDD",
                    "6": cdrv,
                },
                datasheet="https://standexelectronics.com/products/crf-series-reed-relay/",
                description=f"Standex-Meder CRF03-1A 3.0V-coil coaxial-shielded 10-Tohm SMD reed relay ({desc})",
            )
        )

    k10_x = 15.00
    # South wall (y = 40.30, rot = 90.0): Pads 1/2 (Switch) at y=37.00 INSIDE; Pads 3/4 (Shield) at y=40.30 ON GUARD; Pads 5/6 (Coil) at y=43.60 OUTSIDE
    south_relays = [
        ("K10", k10_x, "F2", "KB_F2", "COIL_DRV4", "ADDR=1 1.000k Kelvin bridge F2 force reed"),
    ]
    for kref, kx, sw1, sw2, cdrv, desc in south_relays:
        parts.append(
            PlacedPart(
                ref=kref,
                value="CRF03-1A",
                fp_id=RELAY_FP,
                x=kx,
                y=40.30,
                rot=90.0,
                side="B.Cu",
                pad_nets={
                    "1": sw1,
                    "2": sw2,
                    "3": "GUARD",
                    "4": "GUARD",
                    "5": "VDD",
                    "6": cdrv,
                },
                datasheet="https://standexelectronics.com/products/crf-series-reed-relay/",
                description=f"Standex-Meder CRF03-1A 3.0V-coil coaxial-shielded 10-Tohm SMD reed relay ({desc})",
            )
        )

    # East wall (x = 22.15, rot = 180.0): Pads 1/2 (Switch) at x=18.85 INSIDE; Pads 3/4 (Shield) at x=22.15 ON GUARD; Pads 5/6 (Coil) at x=25.45 OUTSIDE
    east_relays = [
        ("K11", 5.10, "N_100G", "KELVIN_STAR", "COIL_DRV5", "ADDR=2 100 Gohm electrometer standard reed"),
        ("K12", 9.95, "N_1G", "KELVIN_STAR", "COIL_DRV6", "ADDR=3 1.00 Gohm high-Z standard reed"),
        ("K13", 14.80, "C3_H", "KELVIN_STAR", "COIL_DRV7", "ADDR=452 10.0 pF 4TP HI plate reed"),
        ("K14", 19.65, "C4_H", "KELVIN_STAR", "COIL_DRV8", "ADDR=454 100.0 pF 4TP HI plate reed"),
        ("K15", 24.50, "Q1_D", "KELVIN_STAR", "COIL_DRV9", "ADDR=256 BSS138 NMOS Drain reed"),
        ("K16", 29.35, "Q1_G", "PORT2_STAR", "COIL_DRV9", "ADDR=256 BSS138 NMOS Gate reed"),
        ("K17", 34.20, "Q1_S", "F3", "COIL_DRV9", "ADDR=256 BSS138 NMOS Source force reed"),
        ("K18", 39.05, "Q1_S", "S3", "COIL_DRV9", "ADDR=256 BSS138 NMOS Source sense reed"),
    ]
    for kref, ky, sw1, sw2, cdrv, desc in east_relays:
        parts.append(
            PlacedPart(
                ref=kref,
                value="CRF03-1A",
                fp_id=RELAY_FP,
                x=22.15,
                y=ky,
                rot=180.0,
                side="B.Cu",
                pad_nets={
                    "1": sw1,
                    "2": sw2,
                    "3": "GUARD",
                    "4": "GUARD",
                    "5": "VDD",
                    "6": cdrv,
                },
                datasheet="https://standexelectronics.com/products/crf-series-reed-relay/",
                description=f"Standex-Meder CRF03-1A 3.0V-coil coaxial-shielded 10-Tohm SMD reed relay ({desc})",
            )
        )

    # 4. Guarded Metrology Standards & Permanent Unswitched F4 Witness
    parts.extend(
        [
            # Straddling North bare-ENIG GUARD wall (y = 3.25, rot = 270 -> Pad 1=GND outside, Pad 2 inside)
            PlacedPart(
                ref="R1",
                value="100G",
                fp_id="Resistor_SMD:R_1206_3216Metric",
                x=13.27,
                y=3.25,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "GND", "2": "N_100G"},
                datasheet="https://www.ohmite.com/assets/docs/res_hvc.pdf",
                description="Ohmite HVC1206T1009JET 100 Gohm 1206 electrometer standard (ADDR=2, post-clean hand-install)",
            ),
            PlacedPart(
                ref="R5",
                value="1G",
                fp_id="Resistor_SMD:R_0805_2012Metric",
                x=15.39,
                y=3.25,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "GND", "2": "N_1G"},
                datasheet="https://www.ohmite.com/assets/docs/res_hvc.pdf",
                description="Ohmite HVC0805T1007FET 1.00 Gohm 1% 0805 high-Z standard (ADDR=3, post-clean hand-install)",
            ),
            # Permanent unswitched primary F4 witness straddling North bare-ENIG GUARD wall
            PlacedPart(
                ref="C5",
                value="10.0p_0.05pF_C0G",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=17.12,
                y=3.25,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "GND", "2": "F4"},
                description="Murata GJM1885C1H100WB01D 10.0 pF +/-0.05 pF Hi-Q RF porcelain C0G 0603 unswitched F4 witness",
            ),
            # Floating 4TP High-Q C0G/NP0 capacitance standards inside central guarded spine (x = 14.30)
            PlacedPart(
                ref="C3",
                value="10.0p_0.05pF_C0G",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=14.30,
                y=12.50,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "C3_H", "2": "PORT2_STAR"},
                description="Murata GJM1885C1H100WB01D 10.0 pF +/-0.05 pF Hi-Q RF porcelain C0G 0603 4TP standard (ADDR=452)",
            ),
            PlacedPart(
                ref="C4",
                value="100.0p_1%_C0G",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=14.30,
                y=16.75,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "C4_H", "2": "PORT2_STAR"},
                datasheet="https://www.lcsc.com/product-detail/C513648.html",
                description="Yageo CC0603FRNPO9BN101 100.0 pF +/-1% C0G/NP0 0603 floating 4TP standard (LCSC C513648, ADDR=454)",
                lcsc="C513648",
            ),
            # ADDR=1 4-Wire Kelvin Bridge: F1 -> R2 (22R) -> S1 -> R3 (1.000k 0.05% 10ppm) -> S2 -> R4 (22R) -> F2
            PlacedPart(
                ref="R2",
                value="22R",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=14.30,
                y=21.25,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "KB_F1", "2": "KB_S1"},
                description="22 ohm 0603 force-HI mux Ron emulator on ADDR=1 4-wire Kelvin bridge",
                lcsc="C23345",
            ),
            PlacedPart(
                ref="R3",
                value="1.000k_0.05%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=14.30,
                y=25.50,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "KB_S1", "2": "KB_S2"},
                datasheet="https://www.lcsc.com/product-detail/C1863024.html",
                description="Panasonic ERA-3VRW1001V 1.000 kohm 0.05% 10ppm/C thin-film 0603 Kelvin standard (LCSC C1863024, ADDR=1)",
                lcsc="C1863024",
            ),
            PlacedPart(
                ref="R4",
                value="22R",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=14.30,
                y=29.75,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "KB_S2", "2": "KB_F2"},
                description="22 ohm 0603 force-LO mux Ron emulator on ADDR=1 4-wire Kelvin bridge",
                lcsc="C23345",
            ),
            # ADDR=256 Discrete Reference NMOS Transistor (BSS138 SOT-23: 1=Gate, 2=Source, 3=Drain)
            PlacedPart(
                ref="Q1",
                value="BSS138",
                fp_id=NMOS_FP,
                x=14.30,
                y=33.75,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "Q1_G", "2": "Q1_S", "3": "Q1_D"},
                datasheet="https://www.lcsc.com/product-detail/C52895.html",
                description="BSS138 discrete reference N-channel MOSFET SOT-23 (LCSC C52895, ADDR=256: D=F1/S1, G=F2/S2, S=F3/S3)",
                lcsc="C52895",
            ),
        ]
    )

    # 5. Sector B — Active SPI Surrogate MCU (STM32G031G8U6), SWD Header, and Flyback-Clamped Coil Drivers
    parts.extend(
        [
            PlacedPart(
                ref="U2",
                value="ULN2003LVPWR",
                fp_id=DRV_FP,
                x=33.50,
                y=10.25,
                rot=180.0,
                side="F.Cu",
                pad_nets={
                    "1": "GPIO_DRV9",
                    "2": "GPIO_DRV8",
                    "3": "GPIO_DRV7",
                    "4": "GPIO_DRV6",
                    "5": "GND",
                    "6": "GND",
                    "7": "GND",
                    "8": "GND",
                    "9": "VDD",
                    "13": "COIL_DRV6",
                    "14": "COIL_DRV7",
                    "15": "COIL_DRV8",
                    "16": "COIL_DRV9",
                },
                datasheet="https://www.lcsc.com/product-detail/C2870605.html",
                description="TI ULN2003LVPWR TSSOP-16 7-ch 3.3V CMOS-input low-side relay driver with COM flyback clamp (LCSC C2870605)",
                lcsc="C2870605",
            ),
            PlacedPart(
                ref="U3",
                value="ULN2003LVPWR",
                fp_id=DRV_FP,
                x=33.50,
                y=4.25,
                rot=180.0,
                side="F.Cu",
                pad_nets={
                    "1": "GPIO_DRV5",
                    "2": "GPIO_DRV1",
                    "3": "GPIO_DRV2",
                    "4": "GPIO_DRV3",
                    "5": "GPIO_DRV4",
                    "6": "GND",
                    "7": "GND",
                    "8": "GND",
                    "9": "VDD",
                    "12": "COIL_DRV4",
                    "13": "COIL_DRV3",
                    "14": "COIL_DRV2",
                    "15": "COIL_DRV1",
                    "16": "COIL_DRV5",
                },
                datasheet="https://www.lcsc.com/product-detail/C2870605.html",
                description="TI ULN2003LVPWR TSSOP-16 7-ch 3.3V CMOS-input low-side relay driver with COM flyback clamp (LCSC C2870605)",
                lcsc="C2870605",
            ),
            PlacedPart(
                ref="U1",
                value="STM32G031G8U6",
                fp_id=MCU_FP,
                x=33.50,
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
                    "17": "GPIO_DRV1",
                    "18": "GPIO_DRV2",
                    "19": "GPIO_DRV3",
                    "20": "SWDIO",
                    "21": "SWCLK",
                    "22": "GPIO_DRV4",
                    "23": "GPIO_DRV5",
                    "24": "GPIO_DRV6",
                    "25": "GPIO_DRV7",
                    "26": "GPIO_DRV8",
                    "27": "GPIO_DRV9",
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
                x=42.25,
                y=48.66,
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
                x=41.15,
                y=7.90,
                rot=180.0,
                side="F.Cu",
                pad_nets={"1": "LED_ACT", "2": "LED_ACT_A"},
                datasheet="https://www.lcsc.com/product-detail/C72043.html",
                description="0603 emerald-green SPI/status bring-up LED (Everlight 19-217/GHC-YR1S2/3T, LCSC C72043; Pad 1=K sunk by U1 PB8 Pin 28, Pad 2=A; Hi-Z/high dark during <20 fA sweeps)",
                lcsc="C72043",
            ),
            PlacedPart(
                ref="R20",
                value="2.2k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=41.15,
                y=9.55,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "LED_ACT_A", "2": "VDD"},
                description="2.2 kohm 0603 series resistor from VDD to D1 SPI/status bring-up LED (U1 PB8 FT_f 5V-tolerant open-drain sink)",
                lcsc="C25879",
            ),
            PlacedPart(
                ref="C8",
                value="100n",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=41.25,
                y=15.65,
                rot=270.0,
                side="F.Cu",
                pad_nets={"1": "VDD", "2": "GND"},
                description="100 nF 0603 VDD flyback clamp decoupling for U3",
                lcsc="C14663",
            ),
            PlacedPart(
                ref="C9",
                value="100n",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=41.25,
                y=12.60,
                rot=90.0,
                side="F.Cu",
                pad_nets={"1": "VDD", "2": "GND"},
                description="100 nF 0603 VDD flyback clamp decoupling for U2",
                lcsc="C14663",
            ),
            PlacedPart(
                ref="R19",
                value="10k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=28.25,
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
                x=28.60,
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
                x=39.15,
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
                x=35.50,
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
                x=38.75,
                y=27.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDD", "2": "GND"},
                description="10.0 kohm 0.1% 0603 VDD cold-screen & quiescent reference load (330 uA @ 3.30 V)",
                lcsc="C137360",
            ),
            PlacedPart(
                ref="C1",
                value="1u",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=35.50,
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
                x=38.75,
                y=29.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "DVDD", "2": "GND"},
                description="3.30 kohm 0.1% 0603 DVDD cold-screen & INA228 signature load (1.000 mA @ 3.300 V)",
                lcsc="C137345",
            ),
            PlacedPart(
                ref="R8",
                value="100k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=36.10,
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
                x=37.75,
                y=31.40,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VPROG", "2": "GND"},
                description="220 ohm 0.25W 1206 eFuse program pulse load on VPROG (22.7 mA @ 5 V)",
                lcsc="C17959",
            ),
            PlacedPart(
                ref="R6",
                value="100k",
                fp_id="Resistor_SMD:R_0805_2012Metric",
                x=29.25,
                y=52.75,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VPP", "2": "GND"},
                description="100 kohm 0805 antifuse HV program load on VPP (160 uA @ 16 V, >= 0.50 mm HV clearance)",
                lcsc="C17407",
            ),
            PlacedPart(
                ref="R17",
                value="100.0k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=38.75,
                y=33.32,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "IREF", "2": "GND"},
                description="100.0 kohm 0.1% 0603 IREF SMA (J35) reference current load (10.00 uA @ 1.000 V)",
                lcsc="C105677",
            ),
            PlacedPart(
                ref="R18",
                value="10.00k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=38.75,
                y=34.78,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VCLAMP", "2": "GND"},
                description="10.00 kohm 0.1% 0603 VCLAMP SMA (J36) clamp bias load (100.0 uA @ 1.000 V)",
                lcsc="C137360",
            ),
            PlacedPart(
                ref="R16",
                value="49.9k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=38.75,
                y=36.24,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDDH_III", "2": "GND"},
                description="49.9 kohm 0.1% 0603 pin-unique VDDH_III cold-screen & bias signature",
                lcsc="C137388",
            ),
            PlacedPart(
                ref="R15",
                value="20.0k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=38.75,
                y=37.70,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDDH_II", "2": "GND"},
                description="20.0 kohm 0.1% 0603 pin-unique VDDH_II cold-screen & bias signature",
                lcsc="C107120",
            ),
            PlacedPart(
                ref="R14",
                value="10.0k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=38.75,
                y=39.16,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDDH_I", "2": "GND"},
                description="10.0 kohm 0.1% 0603 pin-unique VDDH_I cold-screen & bias signature",
                lcsc="C137360",
            ),
        ]
    )

    # 7. Continuous 4-Layer Bare-ENIG Driven GUARD Ring + Coaxial Relay Shield Wall
    inner_guard_pts = [
        (7.85, 3.20),
        (22.15, 3.20),
        (22.15, 40.30),
        (21.95, 40.30),
        (21.95, 47.65),
        (17.25, 47.65),
        (17.25, 40.30),
        (13.25, 40.30),
        (13.25, 46.25),
        (7.85, 46.25),
        (7.85, 3.20),
    ]
    for lyr in ("In1.Cu", "In2.Cu", "B.Cu"):
        for i in range(len(inner_guard_pts) - 1):
            ax, ay = inner_guard_pts[i]
            bx, by = inner_guard_pts[i + 1]
            segments.append(Segment(ax, ay, bx, by, 0.15, lyr, "GUARD"))

    # F.Cu GUARD ring (wraps Guarded Bay and enters J1 F.Cu Pad 36 at (18.70, 49.855) via J1 center cavity)
    gx_36, gy_36 = cob_plug_pad_world(36)
    f_guard_pts = [
        (gx_36, gy_36),
        (gx_36, 48.50),
        (17.25, 48.50),
        (17.25, 40.30),
        (13.25, 40.30),
        (13.25, 46.25),
        (7.85, 46.25),
        (7.85, 3.20),
        (22.15, 3.20),
        (22.15, 40.30),
        (21.95, 40.30),
        (21.95, 41.25),
    ]
    for i in range(len(f_guard_pts) - 1):
        ax, ay = f_guard_pts[i]
        bx, by = f_guard_pts[i + 1]
        segments.append(Segment(ax, ay, bx, by, 0.14, "F.Cu", "GUARD"))

    guard_via_coords = [
        (7.85, 3.20),
        (9.80, 3.20),
        (21.15, 3.20),
        (22.15, 5.10),
        (22.15, 14.80),
        (22.15, 24.50),
        (22.15, 29.35),
        (22.15, 34.20),
        (21.95, 41.25),
        (17.25, 40.30),
        (17.25, 46.25),
        (13.25, 41.30),
        (13.25, 46.25),
        (7.85, 46.25),
        (7.85, 39.30),
        (7.85, 29.60),
        (7.85, 19.90),
        (7.85, 10.20),
    ]
    for gvx, gvy in guard_via_coords:
        vias.append(Via(gvx, gvy, 0.45, 0.25, "GUARD"))

    # Bare-ENIG F.Mask & B.Mask guard-ring openings (notched clear of R1/R5/C5 on F.Cu and relay B.SilkS outlines on B.Cu)
    f_mask_spans = [
        (7.85, 3.20, 7.85, 46.25),
        (22.15, 3.20, 22.15, 40.30),
        (13.25, 40.30, 17.25, 40.30),
        (13.25, 40.30, 13.25, 46.25),
        (7.85, 46.25, 13.25, 46.25),
        (9.30, 3.20, 10.30, 3.20),
        (12.95, 3.20, 13.59, 3.20),   # bare-ENIG guard under R1 (100G) body!
        (15.12, 3.20, 15.66, 3.20),   # bare-ENIG guard under R5 (1G) body!
        (16.92, 3.20, 17.32, 3.20),   # bare-ENIG guard under C5 (F4 10pF) body!
    ]
    for mi, (ax, ay, bx, by) in enumerate(f_mask_spans):
        graphics.append(
            f"\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) "
            f'(stroke (width 0.16) (type solid)) (layer "F.Mask") (uuid "{uid(f"gr:gmask:F:{mi}")}"))'
        )
    b_mask_spans = [
        (11.80, 3.20, 18.20, 3.20),
        (13.25, 40.30, 13.40, 40.30),
        (16.70, 40.30, 17.25, 40.30),
        (22.15, 26.65, 22.15, 27.10),
    ]
    for mi, (ax, ay, bx, by) in enumerate(b_mask_spans):
        graphics.append(
            f"\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) "
            f'(stroke (width 0.20) (type solid)) (layer "B.Mask") (uuid "{uid(f"gr:gmask:B:{mi}")}"))'
        )
    # Translucent bare-FR4 optical glow window on B.Mask directly behind D1 (41.15, 7.90) for webcam visibility when mated upside-down
    graphics.append(
        f'\t(gr_rect (start 40.65 7.40) (end 41.65 8.40) '
        f'(stroke (width 0.05) (type solid)) (fill yes) (layer "B.Mask") (uuid "{uid("gr:d1:bmask_win")}"))'
    )

    # 8. Extract all placed pad geometries, register obstacles, escape J1 B.Cu pads, stitch GND, and route!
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
            # Also block same-net vias from overlapping B.Cu SMD pad copper (strict zero VIPPO!)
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
            router.mark_seg(0, s.x1, s.y1, s.x2, s.y2, s.net, s.width / 2.0 + 0.25)
        elif s.layer == "In2.Cu":
            router.mark_seg(1, s.x1, s.y1, s.x2, s.y2, s.net, s.width / 2.0 + 0.25)
        elif s.layer == "B.Cu":
            router.mark_via_forbid_seg(s.x1, s.y1, s.x2, s.y2, s.net, s.width / 2.0 + 0.42)
    for v in vias:
        router.mark_via(v.x, v.y, v.net, 0.48)

    # Map net -> list of (layer_idx, x, y) router terminals (with clean outward dogbone escape on fine-pitch ICs)
    net_terminals: dict[str, list[tuple[int, float, float]]] = collections.defaultdict(list)

    # Connect shared B.Cu relay coil & VDD buses directly on B.Cu on opposite sides of coil pads (zero crossings!):
    # 1) West relays K1..K9 VDD (pad 5, wx=4.55) step EAST to x = 5.75 -> VDD via (5.75, 46.00);
    #    South relay K10 VDD (pad 5, wx=16.10) steps SOUTH-EAST into VDD via (16.00, 45.50) (zero crossing of COIL_DRV4!)
    west_k_vdd = sorted(
        [pd for pd in all_pads if str(pd["ref"]) in {f"K{i}" for i in range(1, 10)} and pd["net"] == "VDD"],
        key=lambda d: float(d["wy"]),
    )
    for pd_v in west_k_vdd:
        wx_v, wy_v = float(pd_v["wx"]), float(pd_v["wy"])
        segments.append(Segment(wx_v, wy_v, 5.75, wy_v, 0.20, "B.Cu", "VDD"))
        router.mark_via_forbid_seg(wx_v, wy_v, 5.75, wy_v, "VDD", 0.46)
    segments.append(Segment(5.75, float(west_k_vdd[0]["wy"]), 5.75, 46.00, 0.20, "B.Cu", "VDD"))
    router.mark_via_forbid_seg(5.75, float(west_k_vdd[0]["wy"]), 5.75, 46.00, "VDD", 0.46)
    vias.append(Via(5.75, 46.00, 0.45, 0.25, "VDD"))
    router.mark_via(5.75, 46.00, "VDD", 0.46)
    net_terminals["VDD"].append((0, 5.75, 46.00))
    k10_vdd_pd = next(pd for pd in all_pads if pd["ref"] == "K10" and pd["net"] == "VDD")
    k10_vx, k10_vy = float(k10_vdd_pd["wx"]), float(k10_vdd_pd["wy"])
    segments.append(Segment(k10_vx, k10_vy, k10_vx, 45.50, 0.20, "B.Cu", "VDD"))
    segments.append(Segment(k10_vx, 45.50, 16.00, 45.50, 0.20, "B.Cu", "VDD"))
    router.mark_via_forbid_seg(k10_vx, k10_vy, k10_vx, 45.50, "VDD", 0.46)
    router.mark_via_forbid_seg(k10_vx, 45.50, 16.00, 45.50, "VDD", 0.46)

    # 2) East relays K11..K18 VDD (pad 5, wx=25.45) steps WEST to x = 23.75 -> single VDD via at (23.75, 39.25)
    east_k_vdd = sorted(
        [pd for pd in all_pads if str(pd["ref"]) in {f"K{i}" for i in range(11, 19)} and pd["net"] == "VDD"],
        key=lambda d: float(d["wy"]),
    )
    for pd_v in east_k_vdd:
        wx_v, wy_v = float(pd_v["wx"]), float(pd_v["wy"])
        segments.append(Segment(wx_v, wy_v, 23.75, wy_v, 0.20, "B.Cu", "VDD"))
        router.mark_via_forbid_seg(wx_v, wy_v, 23.75, wy_v, "VDD", 0.46)
    segments.append(Segment(23.75, float(east_k_vdd[0]["wy"]), 23.75, 39.25, 0.20, "B.Cu", "VDD"))
    router.mark_via_forbid_seg(23.75, float(east_k_vdd[0]["wy"]), 23.75, 39.25, "VDD", 0.46)
    vias.append(Via(23.75, 39.25, 0.45, 0.25, "VDD"))
    router.mark_via(23.75, 39.25, "VDD", 0.46)

    # 3) Shared B.Cu COIL_DRV1..4 (West/South stepping WEST to x = 3.00) & COIL_DRV9 (East K15..K18 stepping EAST to x = 26.50)
    for cnet, crefs, bx_rail, via_xy in (
        ("COIL_DRV1", ("K1", "K2"), 3.00, (3.00, 4.25)),
        ("COIL_DRV2", ("K3", "K4"), 3.00, (3.00, 12.50)),
        ("COIL_DRV3", ("K5", "K6"), 3.00, (3.00, 20.75)),
        ("COIL_DRV4", ("K7", "K8", "K9"), 3.00, (3.00, 29.00)),
        ("COIL_DRV9", ("K15", "K16", "K17", "K18"), 26.50, (26.50, 25.50)),
    ):
        cpads = sorted(
            [pd for pd in all_pads if str(pd["ref"]) in crefs and pd["net"] == cnet],
            key=lambda d: float(d["wy"]),
        )
        for pd_c in cpads:
            wx_c, wy_c = float(pd_c["wx"]), float(pd_c["wy"])
            segments.append(Segment(wx_c, wy_c, bx_rail, wy_c, 0.16, "B.Cu", cnet))
            router.mark_via_forbid_seg(wx_c, wy_c, bx_rail, wy_c, cnet, 0.46)
        y_lo = min(via_xy[1], float(cpads[0]["wy"]))
        y_hi = max(via_xy[1], float(cpads[-1]["wy"]))
        segments.append(Segment(bx_rail, y_lo, bx_rail, y_hi, 0.16, "B.Cu", cnet))
        router.mark_via_forbid_seg(bx_rail, y_lo, bx_rail, y_hi, cnet, 0.46)
        if cnet == "COIL_DRV4":
            k10_c = next(pd for pd in all_pads if pd["ref"] == "K10" and pd["net"] == "COIL_DRV4")
            kx_c, ky_c = float(k10_c["wx"]), float(k10_c["wy"])
            segments.append(Segment(bx_rail, y_hi, bx_rail, 46.75, 0.16, "B.Cu", cnet))
            segments.append(Segment(bx_rail, 46.75, kx_c, 46.75, 0.16, "B.Cu", cnet))
            segments.append(Segment(kx_c, 46.75, kx_c, ky_c, 0.16, "B.Cu", cnet))
            router.mark_via_forbid_seg(bx_rail, y_hi, bx_rail, 46.75, cnet, 0.46)
            router.mark_via_forbid_seg(bx_rail, 46.75, kx_c, 46.75, cnet, 0.46)
            router.mark_via_forbid_seg(kx_c, 46.75, kx_c, ky_c, cnet, 0.46)
        vias.append(Via(via_xy[0], via_xy[1], 0.45, 0.25, cnet))
        router.mark_via(via_xy[0], via_xy[1], cnet, 0.46)
        net_terminals[cnet].append((0, via_xy[0], via_xy[1]))

    for pd in all_pads:
        net = str(pd["net"])
        if not net or net in ("GND", "GUARD", "S4", "VPP") or pd["ref"] == "J1":
            continue
        if pd["layer"] == "B.Cu" and str(pd["ref"]).startswith("K") and not pd.get("is_tht"):
            if net in ("VDD", "COIL_DRV1", "COIL_DRV2", "COIL_DRV3", "COIL_DRV4", "COIL_DRV9"):
                continue
            wx, wy = float(pd["wx"]), float(pd["wy"])
            ref = str(pd["ref"])
            if ref == "K10":
                vx, vy = (13.25, 35.75) if wx < k10_x else (16.75, 37.00)
            elif wx < 14.00:
                # Step into the guard bay, keeping the northmost K1 fanout clear of R1.
                vx, vy = (10.00 if wy < 5.0 else 12.25), round(wy * 4.0) / 4.0
            elif ref == "K18" and net == "S3":
                vx, vy = 18.00, 39.75
            elif wx < 22.15:
                # East relay switch pads (wx = 18.85): top K11 pad steps EAST to x = 20.00 (clear of C5); others step WEST to 17.75
                vx, vy = (20.00 if wy < 4.5 else 17.75), round(wy * 4.0) / 4.0
            else:
                # Escape the four local coil pads east of the VDD bus. K12's via
                # sits north of its pad to clear the U2 output fanout on In2.Cu.
                vx = 26.50
                vy = {"K11": 6.75, "K12": 10.25}.get(ref, round(wy * 4.0) / 4.0)
            if abs(vx - wx) > 1e-4 and abs(vy - wy) > 1e-4:
                segments.append(Segment(wx, wy, vx, wy, 0.16, "B.Cu", net))
                segments.append(Segment(vx, wy, vx, vy, 0.16, "B.Cu", net))
                router.mark_via_forbid_seg(wx, wy, vx, wy, net, 0.46)
                router.mark_via_forbid_seg(vx, wy, vx, vy, net, 0.46)
            else:
                segments.append(Segment(wx, wy, vx, vy, 0.16, "B.Cu", net))
                router.mark_via_forbid_seg(wx, wy, vx, vy, net, 0.46)
            vias.append(Via(vx, vy, 0.45, 0.25, net))
            router.mark_via(vx, vy, net, 0.46)
            net_terminals[net].append((0, vx, vy))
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
                    segments.append(Segment(wx, wy, 32.00, 17.25, 0.14, "F.Cu", net))
                    net_terminals[net].append((0, 32.00, 17.25))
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
            elif ref in ("U2", "U3"):
                p_obj = part_by_ref[ref]
                p_int = int(str(pd["num"]))
                out_d = (1.25, 2.00, 2.75)[p_int % 3]
                is_odd = (p_int % 2) == 1
                out_end_d = 3.50 if is_odd else 4.00
                tx = round((wx - out_d if wx < p_obj.x else wx + out_d) * 4.0) / 4.0
                ex = round((wx - out_end_d if wx < p_obj.x else wx + out_end_d) * 4.0) / 4.0
                ty = round(wy * 4.0) / 4.0
                if abs(ty - wy) > 1e-4:
                    segments.append(Segment(wx, wy, tx, wy, 0.14, "F.Cu", net))
                    segments.append(Segment(tx, wy, tx, ty, 0.14, "F.Cu", net))
                    router.mark_seg(0, wx, wy, tx, wy, net, 0.22, via_radius=0.38)
                    router.mark_seg(0, tx, wy, tx, ty, net, 0.22, via_radius=0.38)
                else:
                    segments.append(Segment(wx, wy, tx, ty, 0.14, "F.Cu", net))
                    router.mark_seg(0, wx, wy, tx, ty, net, 0.22, via_radius=0.38)
                vias.append(Via(tx, ty, 0.45, 0.25, net))
                router.mark_via(tx, ty, net, 0.44)
                segments.append(Segment(tx, ty, ex, ty, 0.14, "In2.Cu", net))
                router.mark_seg(1, tx, ty, ex, ty, net, 0.22, via_radius=0.38)
                rx_d = ex - 1.00 if wx < p_obj.x else ex + 1.00
                if is_odd:
                    vias.append(Via(ex, ty, 0.45, 0.25, net))
                    router.mark_via(ex, ty, net, 0.44)
                    router.mark_seg(0, ex, ty, rx_d, ty, net, 0.28, via_radius=0.28)
                    net_terminals[net].append((0, ex, ty))
                else:
                    router.mark_seg(1, ex, ty, rx_d, ty, net, 0.28, via_radius=0.28)
                    net_terminals[net].append((1, ex, ty))
                continue
            elif ref == "R19" and pd["num"] == "1":
                vx_r19, vy_r19 = 27.50, 16.75
                segments.append(Segment(wx, wy, vx_r19, wy, 0.16, "F.Cu", "DVDD"))
                segments.append(Segment(vx_r19, wy, vx_r19, vy_r19, 0.16, "F.Cu", "DVDD"))
                router.mark_seg(0, wx, wy, vx_r19, wy, "DVDD", 0.24, via_radius=0.38)
                router.mark_seg(0, vx_r19, wy, vx_r19, vy_r19, "DVDD", 0.24, via_radius=0.38)
                vias.append(Via(vx_r19, vy_r19, 0.45, 0.25, "DVDD"))
                router.mark_via(vx_r19, vy_r19, "DVDD", 0.44)
                continue
            elif ref == "J2":
                tx = 40.75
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

    # Connect every F.Cu GND pad to a nearby dedicated GND via outside GUARD_KEEPOUT_POLY
    # (U2/U3 contiguous unused inputs tie directly on F.Cu to Pad 8 GND via so they don't form a via wall)
    for drv_ref, gnd_nums in (("U2", ("5", "6", "7", "8")), ("U3", ("6", "7", "8"))):
        drv_gnd_pads = [pd for pd in all_pads if pd["ref"] == drv_ref and pd["num"] in gnd_nums]
        drv_gnd_pads.sort(key=lambda d: float(d["wy"]))
        for idx_g in range(len(drv_gnd_pads) - 1):
            ax, ay = float(drv_gnd_pads[idx_g]["wx"]), float(drv_gnd_pads[idx_g]["wy"])
            bx, by = float(drv_gnd_pads[idx_g + 1]["wx"]), float(drv_gnd_pads[idx_g + 1]["wy"])
            segments.append(Segment(ax, ay, bx, by, 0.20, "F.Cu", "GND"))
            router.mark_seg(0, ax, ay, bx, by, "GND", 0.30, via_radius=0.40)

    # Tie North-wall GND pads (R1.1, R5.1, C5.1) on F.Cu to a single low-y=1.65 GND via so In2.Cu y=0.75..1.00 stays wide open!
    r1_p1 = next(pd for pd in all_pads if pd["ref"] == "R1" and pd["num"] == "1")
    r5_p1 = next(pd for pd in all_pads if pd["ref"] == "R5" and pd["num"] == "1")
    c5_p1 = next(pd for pd in all_pads if pd["ref"] == "C5" and pd["num"] == "1")
    for pa, pb in ((r1_p1, r5_p1), (r5_p1, c5_p1)):
        segments.append(
            Segment(float(pa["wx"]), float(pa["wy"]), float(pb["wx"]), float(pb["wy"]), 0.20, "F.Cu", "GND")
        )
        router.mark_seg(
            0, float(pa["wx"]), float(pa["wy"]), float(pb["wx"]), float(pb["wy"]), "GND", 0.30, via_radius=0.40
        )

    gnd_via_offsets: dict[tuple[str, str], tuple[float, float]] = {
        ("R1", "1"): (-1.25, 0.0),
        ("C8", "2"): (0.0, 0.80),
        ("C9", "2"): (0.0, -0.85),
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
        ("U2", "8"): (1.00, 0.0),
        ("U3", "8"): (1.00, 0.0),
    }
    for pd in all_pads:
        if pd["net"] != "GND" or pd["layer"] != "F.Cu" or pd.get("is_tht") or pd["ref"] == "J1":
            continue
        if pd["ref"] == "U3" and pd["num"] in ("6", "7"):
            continue
        if pd["ref"] == "U2" and pd["num"] in ("5", "6", "7"):
            continue
        if pd["ref"] in ("R5", "C5") and pd["num"] == "1":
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

    def _add_bcu_seg(x1: float, y1: float, x2: float, y2: float, width: float, net: str) -> None:
        if abs(x1 - x2) > 1e-5 or abs(y1 - y2) > 1e-5:
            segments.append(Segment(x1, y1, x2, y2, width, "B.Cu", net))
            v_clr = 0.78 if net == "VPP" else (width / 2.0 + 0.42)
            router.mark_via_forbid_seg(x1, y1, x2, y2, net, v_clr)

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

    # 1) Guarded bus pins 34..28 (F4..S1 at wy=47.145, wx=19.10..21.50) fan North inside GUARD_KEEPOUT_POLY South neck:
    guarded_fcu_escapes: list[tuple[int, str, list[tuple[float, float]], bool, int]] = [
        (34, "F4", [(19.10, 46.50), (18.25, 45.50), (18.25, 44.50)], True, 1),
        (33, "S3", [(19.50, 46.50), (18.75, 45.50), (18.75, 43.50)], False, 0),
        (32, "F3", [(19.90, 46.50), (19.25, 45.50), (19.25, 43.50)], False, 0),
        (31, "S2", [(20.30, 46.50), (19.75, 45.50), (19.75, 44.50)], True, 1),
        (30, "F2", [(20.70, 46.50), (20.25, 45.50), (20.25, 43.50)], False, 0),
        (29, "F1", [(21.10, 46.50), (20.75, 45.50), (20.75, 44.50)], True, 1),
        (28, "S1", [(21.50, 46.50), (21.50, 43.50)], False, 0),
    ]
    for cpin, net, pts, use_v, t_lyr in guarded_fcu_escapes:
        _escape_j1_fcu(cpin, net, pts, width=0.13, add_via=use_v, register_terminal=True, term_layer=t_lyr)

    # 2) J1 North/Center/South GND & supply escapes (exact 0.25mm grid vias, >= 0.53mm from VPP on pad 60):
    _escape_j1_fcu(25, "GND", [(22.70, 46.35), (22.75, 45.75)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(24, "DVDD", [(23.10, 46.35), (23.75, 45.50)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(19, "DVDD", [(25.10, 46.35), (25.00, 45.50)], width=0.15, add_via=False, register_terminal=False)
    _add_fcu_seg(25.00, 45.50, 23.75, 45.50, 0.15, "DVDD")
    # Tie North pad 18 (GND) & South pad 53 (GND) straight across J1 cavity to center GND via (25.50, 48.50)
    _escape_j1_fcu(18, "GND", [(25.50, 48.50)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(53, "GND", [(25.50, 48.50)], width=0.15, add_via=False, register_terminal=False)
    # South pad 54 (DVDD) steps East into exact 0.25mm-grid cavity via (26.25, 48.25) (>= 0.45mm clear of (25.50, 48.50) GND via)
    _escape_j1_fcu(54, "DVDD", [(25.90, 49.30), (26.25, 48.95), (26.25, 48.25)], width=0.14, add_via=True, register_terminal=False)
    # North pad 11 (VDD) to (27.50, 45.50)
    _escape_j1_fcu(11, "VDD", [(28.30, 46.35), (27.50, 45.50)], width=0.15, add_via=True, register_terminal=False)
    # Tie South pad 61 (GND, adjacent to pad 60 VPP!) starting at y_off=-0.27mm (>= 0.53mm from VPP!) North across cavity to pad 10 (GND)
    _escape_j1_fcu(61, "GND", [(28.70, 47.145), (28.70, 45.75), (28.50, 45.50)], width=0.14, add_via=True, register_terminal=False, start_y_offset=-0.27)
    # Tie South pad 62 (DVDD) & North pad 9 (DVDD) inside exact 0.25mm-grid cavity via (29.50, 48.50)
    _escape_j1_fcu(9, "DVDD", [(29.10, 48.50), (29.50, 48.50)], width=0.14, add_via=True, register_terminal=False)
    _escape_j1_fcu(62, "DVDD", [(29.10, 48.50)], width=0.14, add_via=False, register_terminal=False, start_y_offset=-0.27)

    # 3) J1 North-East digital spine pins 8..1 (wx=29.50..32.30, wy=47.145) orthogonal waterfall North-East toward U1:
    digital_north_escapes: list[tuple[int, str, list[tuple[float, float]], bool, int]] = [
        (8, "CLK", [(29.50, 43.25)], False, 0),
        (7, "RST_N", [(29.90, 44.35), (30.00, 44.25), (30.00, 43.75)], True, 1),
        (6, "RO_OUT", [(30.30, 44.70), (31.00, 44.70), (31.00, 43.25)], False, 0),
        (5, "READY", [(30.70, 45.05), (31.75, 45.05), (31.75, 44.50)], True, 1),
        (4, "SPI_SCLK", [(31.10, 45.40), (32.50, 45.40), (32.50, 43.25)], False, 0),
        (3, "SPI_MOSI", [(31.50, 45.75), (33.25, 45.75), (33.25, 44.50)], True, 1),
        (2, "SPI_MISO", [(31.90, 46.10), (34.00, 46.10), (34.00, 43.25)], False, 0),
        (1, "CS_N_AF", [(32.30, 46.45), (34.75, 46.45), (34.75, 44.50)], True, 1),
    ]
    for cpin, net, pts, use_v, t_lyr in digital_north_escapes:
        _escape_j1_fcu(cpin, net, pts, width=0.13, add_via=use_v, register_terminal=True, term_layer=t_lyr)

    # 4) J1 South row supply, HV, analog & CS_N pins (wy=49.855):
    _escape_j1_fcu(44, "DVDD", [(21.90, 50.60), (21.50, 51.50)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(45, "GND", [(22.30, 50.60), (22.25, 52.25)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(46, "VDD", [(22.70, 50.60), (23.00, 51.50)], width=0.15, add_via=True, register_terminal=False)
    _escape_j1_fcu(51, "PUMP_OUT", [(24.70, 50.60), (24.25, 51.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(52, "VPROG", [(25.10, 50.60), (25.00, 52.25)], width=0.15, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(55, "IREF", [(26.30, 50.60), (25.75, 51.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(56, "VCLAMP", [(26.70, 50.60), (26.50, 52.25)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(57, "VDDH_III", [(27.10, 50.60), (27.00, 51.25)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    # Pins 58 (VDDH_II, West at 27.50) & 59 (VDDH_I, East at 27.90 adjacent to VPP!) escape North into J1 cavity without crossing:
    _escape_j1_fcu(58, "VDDH_II", [(27.50, 48.75), (27.15, 48.75)], width=0.13, add_via=True, register_terminal=True, term_layer=1, start_y_offset=-0.27)
    _escape_j1_fcu(59, "VDDH_I", [(27.90, 48.25)], width=0.13, add_via=True, register_terminal=True, term_layer=1, start_y_offset=-0.27)
    # Pin 60 (VPP, 16V HV >= 0.50 mm clearance!) starts at y_off=+0.27mm and connects directly South to R6 Pad 1 (28.3375, 52.75):
    _escape_j1_fcu(60, "VPP", [(28.30, 52.75), (28.3375, 52.75)], width=0.18, add_via=False, register_terminal=False, start_y_offset=0.27)
    # Pins 68..70 (CS_N_SEL, CS_N_AUX, CS_N_EF) fan South-East onto In2.Cu vias:
    _escape_j1_fcu(68, "CS_N_SEL", [(31.50, 50.60), (31.50, 51.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(69, "CS_N_AUX", [(31.90, 50.60), (32.50, 51.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)
    _escape_j1_fcu(70, "CS_N_EF", [(32.30, 50.60), (33.50, 51.50)], width=0.14, add_via=True, register_terminal=True, term_layer=1)

    # Low-impedance B.Cu VDD power distribution uniting North/East VDD bank (C8 Pad 1) with South/West VDD bank & J1 VDD vias
    c1_dvdd = next(pd for pd in all_pads if pd["ref"] == "C1" and pd["num"] == "1")
    r9_dvdd = next(pd for pd in all_pads if pd["ref"] == "R9" and pd["num"] == "1")
    segments.append(Segment(float(c1_dvdd["wx"]), 29.50, float(r9_dvdd["wx"]), 29.50, 0.20, "F.Cu", "DVDD"))
    router.mark_seg(0, float(c1_dvdd["wx"]), 29.50, float(r9_dvdd["wx"]), 29.50, "DVDD", 0.34)
    vias.append(Via(37.00, 29.50, 0.45, 0.25, "DVDD"))
    router.mark_via(37.00, 29.50, "DVDD", 0.46)
    c8_vdd = next(pd for pd in all_pads if pd["ref"] == "C8" and pd["num"] == "1")
    c9_vdd = next(pd for pd in all_pads if pd["ref"] == "C9" and pd["num"] == "1")
    c2_vdd = next(pd for pd in all_pads if pd["ref"] == "C2" and pd["num"] == "1")
    r13_vdd = next(pd for pd in all_pads if pd["ref"] == "R13" and pd["num"] == "1")
    segments.append(Segment(float(c9_vdd["wx"]), float(c9_vdd["wy"]), float(c8_vdd["wx"]), float(c8_vdd["wy"]), 0.20, "F.Cu", "VDD"))
    router.mark_seg(0, float(c9_vdd["wx"]), float(c9_vdd["wy"]), float(c8_vdd["wx"]), float(c8_vdd["wy"]), "VDD", 0.36)
    for ax, ay, bx, by in (
        (float(c2_vdd["wx"]), 27.50, float(c2_vdd["wx"]), 28.50),
        (float(c2_vdd["wx"]), 28.50, float(r13_vdd["wx"]), 28.50),
        (float(r13_vdd["wx"]), 28.50, float(r13_vdd["wx"]), 27.50),
    ):
        segments.append(Segment(ax, ay, bx, by, 0.16, "F.Cu", "VDD"))
        router.mark_seg(0, ax, ay, bx, by, "VDD", 0.36, via_radius=0.40)
    vias.append(Via(41.25, 14.125, 0.45, 0.25, "VDD"))
    router.mark_via(41.25, 14.125, "VDD", 0.46)
    vias.append(Via(37.00, 28.50, 0.45, 0.25, "VDD"))
    router.mark_via(37.00, 28.50, "VDD", 0.46)
    vias.append(Via(27.50, 1.00, 0.45, 0.25, "VDD"))
    router.mark_via(27.50, 1.00, "VDD", 0.46)
    vias.append(Via(16.00, 45.50, 0.45, 0.25, "VDD"))
    router.mark_via(16.00, 45.50, "VDD", 0.46)
    k18_vy = 39.25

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
        if nname in GUARDED_ANALOG_NETS:
            g_prio = {"S3": -10, "F3": -9, "F4": -8, "N_1G": -3}
            return (1, g_prio.get(nname, -len(terms)), nname)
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
            return (2, load_order[nname], nname)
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
            return (2, 10 + fast_order[nname], nname)
        if nname.startswith("COIL_DRV"):
            coil_order = {
                "COIL_DRV5": 0,
                "COIL_DRV6": 1,
                "COIL_DRV7": 2,
                "COIL_DRV8": 3,
                "COIL_DRV9": -1,
                "COIL_DRV4": 5,
                "COIL_DRV3": 6,
                "COIL_DRV2": 7,
                "COIL_DRV1": 8,
            }
            return (3, coil_order[nname], nname)
        if nname.startswith("GPIO_DRV"):
            gpio_order = {
                "GPIO_DRV6": 0,
                "GPIO_DRV9": 1,
                "GPIO_DRV7": 2,
                "GPIO_DRV8": 3,
                "GPIO_DRV5": 4,
                "GPIO_DRV4": 5,
                "GPIO_DRV3": 6,
                "GPIO_DRV2": 7,
                "GPIO_DRV1": 8,
            }
            return (4, gpio_order[nname], nname)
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
            j1_dvdd_pts = [(23.75, 45.50), (26.25, 48.25), (29.50, 48.50), (21.50, 51.50)]
            dvdd_north = [t for t in terms if t[2] < 22.0]
            dvdd_south = [t for t in terms if t[2] >= 22.0]
            n_v0 = len(vias)
            router.route_net("DVDD", dvdd_north, width=w, segments=segments, vias=vias)
            n_v1 = len(vias)
            router.route_net("DVDD", dvdd_south, width=w, segments=segments, vias=vias)
            dvdd_inner_all_vias = [(29.75, 15.50), (28.25, 19.00)] + [(v_d.x, v_d.y) for v_d in vias[n_v0:n_v1] if v_d.net == "DVDD"]
            dvdd_j1_all_vias = list(j1_dvdd_pts)
            dvdd_main_all_vias = [(37.00, 29.50)] + [(v_d.x, v_d.y) for v_d in vias[n_v1:] if v_d.net == "DVDD"]
            continue
        if net == "VDD":
            vdd_sw = [t for t in terms if t[1] < 17.0] + [(0, 16.00, 45.50)]
            vdd_nw = [t for t in terms if 23.0 <= t[1] < 29.0 and t[2] <= 29.0] + [(0, 27.50, 1.00)]
            vdd_ne = [t for t in terms if t[1] >= 39.0 and t[2] < 14.0] + [(0, 41.25, 13.50)]
            router.route_net("VDD", vdd_sw, width=w, segments=segments, vias=vias)
            router.route_net("VDD", vdd_nw, width=w, segments=segments, vias=vias)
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
        (40.75, 48.75),
        (27.50, 16.75),
        (28.25, 19.00),
        (37.00, 29.50),
        (23.75, 45.50),
        (26.25, 48.25),
        (29.50, 48.50),
        (21.50, 51.50),
        (41.25, 14.125),
        (37.00, 28.50),
        (27.50, 1.00),
        (5.75, 46.00),
        (16.00, 45.50),
        (23.75, k18_vy),
        (27.50, 45.50),
        (23.00, 51.50),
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
            if (wx_b - 41.15) ** 2 + (wy_b - 7.90) ** 2 < 1.35 ** 2:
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
    for d_node in list(dvdd_live_j1) + [(28.25, 19.00), (27.50, 16.75), (40.75, 48.75)]:
        if any(abs(d_node[0] - v.x) < 1e-3 and abs(d_node[1] - v.y) < 1e-3 for v in vias):
            _route_bcu_bridge("DVDD", [d_node], dvdd_tree)
            dvdd_tree.append(d_node)

    vdd_bcu_nodes = [
        (41.25, 14.125),
        (37.00, 28.50),
        (27.50, 1.00),
        (23.75, k18_vy),
        (27.50, 45.50),
        (23.00, 51.50),
        (16.00, 45.50),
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
            f'\t(gr_text "CAL-COB V2" (at 9.5 49.0 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:title")}") (effects (font (size 0.85 0.85) (thickness 0.15))))',
            f'\t(gr_text "TOP SMT ONLY" (at 9.5 51.2 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:sub")}") (effects (font (size 0.80 0.80) (thickness 0.14))))',
            f'\t(gr_text "SPI" (at 41.15 6.10 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:led:d1")}") (effects (font (size 0.80 0.80) (thickness 0.14))))',
            f'\t(gr_text "SWD" (at 38.8 50.5 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:swd:lbl")}") (effects (font (size 0.80 0.80) (thickness 0.14))))',
            f'\t(gr_text "THIS SIDE UP WHEN MATED TO BOARD J1" (at 22.5 1.8 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:b:orient")}") (effects (font (size 0.85 0.85) (thickness 0.15)) (justify mirror)))',
            f'\t(gr_text "J1 PLUG BELOW (4.0mm)" (at 25.5 48.5 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:b:j1")}") (effects (font (size 0.80 0.80) (thickness 0.14)) (justify mirror)))',
            f'\t(gr_text "SPI_ACT" (at 41.15 6.10 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:b:led")}") (effects (font (size 0.80 0.80) (thickness 0.14)) (justify mirror)))',
            f'\t(gr_text "SWD 1:3V3" (at 38.5 44.0 90) (layer "B.SilkS") '
            f'(uuid "{uid("gr:b:swd")}") (effects (font (size 0.80 0.80) (thickness 0.14)) (justify mirror)))',
        ]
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

    pcb_text = f"""(kicad_pcb
\t(version 20260206)
\t(generator "pcbnew")
\t(generator_version "10.0")
\t(general
\t\t(thickness 1.6)
\t\t(legacy_teardrops no)
\t)
\t(paper "A4")
\t(title_block
\t\t(title "Surrogate Silicon Metrology Mezzanine (cal_cob v2, 45x54.5 mm single-sided)")
\t\t(date "2026-12-08")
\t\t(rev "C")
\t\t(company "wafer.space GF180MCU Run 3 shuttle")
\t\t(comment 1 "Generated by scripts/cal_cob_pcb.py from docs/board/pinmap.csv")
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
{fps_sexp}
{chr(10).join(graphics)}
{segs_sexp}
{vias_sexp}
{zones_sexp}\t(embedded_fonts no)
)
"""

    dru_text = (
        "(version 1)\n\n"
        "# IPC-2221B >= 0.50 mm HV clearance on VPP outside the fixed 0.40 mm pitch J1 mezzanine plug\n"
        '(rule "cal_cob_vpp_hv_clearance"\n'
        "\t(condition \"A.NetName == 'VPP' && !(B.Type == 'Pad' && B.Parent.Reference == 'J1')\")\n"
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
            "Datasheet": "https://www.lcsc.com/product-detail/C72043.html",
            "Description": "0603 emerald-green SPI/status bring-up LED (Everlight 19-217/GHC-YR1S2/3T, LCSC C72043; software-off during <20 fA open-floor sweeps)",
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
        {
            "Refs": "U2,U3",
            "Value": "ULN2003LVPWR",
            "Footprint": DRV_FP,
            "Qty": "2",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C2870605.html",
            "Description": "TI ULN2003LVPWR TSSOP-16 7-ch 3.3V CMOS-input low-side relay driver with COM flyback clamp (LCSC C2870605)",
        },
        {
            "Refs": ",".join(f"K{i}" for i in range(1, 19)),
            "Value": "CRF03-1A",
            "Footprint": RELAY_FP,
            "Qty": "18",
            "DNP": "",
            "Datasheet": "https://standexelectronics.com/products/crf-series-reed-relay/",
            "Description": "Standex-Meder CRF03-1A 3.0V-coil (2.25V pull-in) coaxial-shielded 10-Tohm (<0.2 pF, <50 mohm) SMD reed relay",
        },
        {
            "Refs": "Q1",
            "Value": "BSS138",
            "Footprint": NMOS_FP,
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C52895.html",
            "Description": "BSS138 discrete reference N-channel MOSFET SOT-23 (LCSC C52895, ADDR=256: D=F1/S1, G=F2/S2, S=F3/S3)",
        },
        {
            "Refs": "R1",
            "Value": "100G",
            "Footprint": "Resistor_SMD:R_1206_3216Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.ohmite.com/assets/docs/res_hvc.pdf",
            "Description": "Ohmite HVC1206T1009JET 100 Gohm electrometer standard (ADDR=2: F1/S1 -> GND, post-clean hand-install)",
        },
        {
            "Refs": "R2,R4",
            "Value": "22R",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "2",
            "DNP": "",
            "Datasheet": "",
            "Description": "22 ohm 1% 0603 force-lead CMOS mux Ron emulators on ADDR=1 4-wire Kelvin bridge",
        },
        {
            "Refs": "R3",
            "Value": "1.000k_0.05%",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C1863024.html",
            "Description": "Panasonic ERA-3VRW1001V 1.000 kohm 0.05% 10ppm/C thin-film 0603 Kelvin reference (LCSC C1863024, ADDR=1)",
        },
        {
            "Refs": "R5",
            "Value": "1G",
            "Footprint": "Resistor_SMD:R_0805_2012Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.ohmite.com/assets/docs/res_hvc.pdf",
            "Description": "Ohmite HVC0805T1007FET 1.00 Gohm 1% high-Z standard (ADDR=3: F1/S1 -> GND, post-clean hand-install)",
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
            "Datasheet": "https://www.lcsc.com/product-detail/C25879.html",
            "Description": "2.2 kohm 0603 series current-limiting resistor for the D1 (SPI_ACT) bring-up LED",
        },
        {
            "Refs": "C3,C5",
            "Value": "10.0p_0.05pF_C0G",
            "Footprint": "Capacitor_SMD:C_0603_1608Metric",
            "Qty": "2",
            "DNP": "",
            "Datasheet": "",
            "Description": "Murata GJM1885C1H100WB01D 10.0 pF +/-0.05 pF Hi-Q RF porcelain C0G 0603 (F4 witness + ADDR=452, hand-install)",
        },
        {
            "Refs": "C4",
            "Value": "100.0p_1%_C0G",
            "Footprint": "Capacitor_SMD:C_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.lcsc.com/product-detail/C513648.html",
            "Description": "Yageo CC0603FRNPO9BN101 100.0 pF +/-1% C0G/NP0 0603 floating 4TP standard (LCSC C513648, ADDR=454)",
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
            "Refs": "C6,C7,C8,C9",
            "Value": "100n",
            "Footprint": "Capacitor_SMD:C_0603_1608Metric",
            "Qty": "4",
            "DNP": "",
            "Datasheet": "",
            "Description": "100 nF 0603 local decoupling capacitors for MCU and relay driver arrays",
        },
    ]


JLCPCB_ROTATION_CORRECTIONS: tuple[tuple[str, float], ...] = (
    ("SOT-23-6*", 270.0),
    ("SOT-23*", 180.0),
    ("D_SOD-*", 180.0),
    ("D_SMA*", 180.0),
    ("LED_0603*", 180.0),
    ("SOIC-*", 270.0),
    ("TSSOP-*", 270.0),
    ("DFN-*", 270.0),
    ("QFN-*", 270.0),
    ("CONN-SMD_70P-P0.40_*", 0.0),
    ("PinHeader_2x05_P1.27mm_Vertical_SMD*", 270.0),
    ("PinHeader_1x05_P2.54mm_Vertical_SMD*", 270.0),
)


def jlcpcb_rotation(pkg: str, kicad_rot: float) -> float:
    corr = 0.0
    for pat, offset in JLCPCB_ROTATION_CORRECTIONS:
        if fnmatch.fnmatch(pkg, pat):
            corr = offset
            break
    return (kicad_rot + corr) % 360.0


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
        rot = jlcpcb_rotation(pkg, float(item["rot"]))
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
    kicad_cli = shutil.which("kicad-cli")
    if not kicad_cli:
        raise CalCobError("kicad-cli not found on PATH; cannot run --fab")

    pcb_path = board_dir / "cal_cob.kicad_pcb"
    gerber_dir = fab_dir / "gerbers"
    fab_dir.mkdir(parents=True, exist_ok=True)
    gerber_dir.mkdir(parents=True, exist_ok=True)

    def run_cli(cmd: list[str]) -> None:
        res = subprocess.run(cmd, cwd=board_dir, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise CalCobError(
                f"command failed (exit {res.returncode}): {' '.join(cmd)}\n"
                f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
            )
        if not quiet and res.stdout.strip():
            print(res.stdout.strip())

    drc_rpt = fab_dir / "cal_cob-drc.rpt"
    run_cli(
        [
            kicad_cli,
            "pcb",
            "drc",
            "--format",
            "report",
            "--severity-all",
            "--exit-code-violations",
            "-o",
            str(drc_rpt),
            str(pcb_path),
        ]
    )

    layers = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "gerbers",
            "--layers",
            layers,
            "--subtract-soldermask",
            "-o",
            str(gerber_dir) + "/",
            str(pcb_path),
        ]
    )

    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "drill",
            "--format",
            "excellon",
            "--excellon-units",
            "mm",
            "--excellon-separate-th",
            "--generate-map",
            "--map-format",
            "pdf",
            "-o",
            str(fab_dir) + "/",
            str(pcb_path),
        ]
    )

    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "pos",
            "--format",
            "csv",
            "--units",
            "mm",
            "--side",
            "both",
            "--exclude-dnp",
            "-o",
            str(fab_dir / "cal_cob-pos.csv"),
            str(pcb_path),
        ]
    )

    bom_path = fab_dir / "cal_cob-bom.csv"
    fieldnames = ["Refs", "Value", "Footprint", "Qty", "DNP", "Datasheet", "Description"]
    with bom_path.open("w", encoding="utf-8", newline="\n") as f:
        writer = csv.DictWriter(
            f, fieldnames=fieldnames, quoting=csv.QUOTE_ALL, lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(build_bom_rows())

    export_jlcpcb_assembly_files(pcb_path, fab_dir)

    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "pdf",
            "--layers",
            "F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,F.Fab,B.Fab,Edge.Cuts",
            "--mode-multipage",
            "--include-border-title",
            "-o",
            str(fab_dir / "cal_cob-pcb.pdf"),
            str(pcb_path),
        ]
    )

    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "ipcd356",
            "-o",
            str(fab_dir / "cal_cob.d356"),
            str(pcb_path),
        ]
    )

    for rpt in (
        [drc_rpt, gerber_dir / "cal_cob-job.gbrjob"]
        + sorted(gerber_dir.glob("*.g*"))
        + sorted(fab_dir.glob("*.drl"))
    ):
        if rpt.is_file():
            txt = rpt.read_text(encoding="utf-8")
            txt_norm = re.sub(
                r"\*\* Created on [0-9T:\-+.]+\s*\*\*",
                "** Created on 2026-12-08T00:00:00Z **",
                txt,
            )
            txt_norm = re.sub(
                r'"CreationDate":\s*"[^"]+"',
                '"CreationDate": "2026-12-08T00:00:00+00:00"',
                txt_norm,
            )
            txt_norm = re.sub(
                r"%TF\.CreationDate,[^*]+\*%",
                "%TF.CreationDate,2026-12-08T00:00:00+00:00*%",
                txt_norm,
            )
            txt_norm = re.sub(
                r"G04 Created by KiCad[^*]*\*",
                "G04 Created by KiCad 10.0 * ",
                txt_norm,
            )
            txt_norm = re.sub(
                r"; DRILL file [^\n]+",
                "; DRILL file KiCad 10.0 date 2026-12-08T00:00:00Z",
                txt_norm,
            )
            txt_norm = re.sub(
                r"; #@! TF\.CreationDate,[^\n]+",
                "; #@! TF.CreationDate,2026-12-08T00:00:00+00:00",
                txt_norm,
            )
            if txt_norm != txt:
                rpt.write_text(txt_norm, encoding="utf-8", newline="\n")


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
