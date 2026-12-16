#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the TOJOIN MS4345-C (60.06.050.0075) 144x57mm 5-Channel Guarded Bulkhead PCB + 3D Fit-Check STL.

Emits ``board/bulkhead.kicad_pcb``, ``board/bulkhead.kicad_dru``, and
``board/bulkhead.kicad_pro`` deterministically using the Python standard library
only, and (with ``--fab``) writes the 3D-printable mechanical fit-check gauge
``board/fab/bulkhead/bulkhead-fit-check.stl`` and runs ``kicad-cli`` to verify
0-violation DRC and export Gerbers, Excellon drills, BOM, pick-and-place CPL,
IPC-D-356A netlist, and PCB PDF into ``board/fab/bulkhead/``.

Electro-mechanical architecture (verified by calipering TOJOIN P/N 60.06.050.0075):
  * Universal 144.0 x 57.0 mm modular slot footprint (calipered 143.90 x 57.01 mm)
    with the 12-hole (5 x 3) M3 perimeter bolt pattern:
      - X = 5.50, 38.75, 72.00, 105.25, 138.50 mm (4 x 33.25 mm pitch; calipered 33.21 mm)
      - Y = 4.50, 28.50, 52.50 mm (2 x 24.00 mm pitch, 48.00 mm span; calipered 48.03 mm)
    Two identical boards from one 5-piece JLCPCB order populate the Left Vertical
    ("BANK F": F1-F4, GUARD) and Right Vertical ("BANK S": S1-S4, AUX) rear slots
    of each TOJOIN MS4345-C enclosure (4 boards for 2 boxes + 1 spare), while the
    7 x 50-ohm coaxial lines (CLK, RO_OUT, VPP, VPROG, PUMP_OUT, IREF, VCLAMP) and
    USB/DC power use the enclosure's pre-installed CH1-CH8 bulkhead SMAs and
    79PS-RJ45*2+USB*2+DC*2-01 EMI filter module.
  * Bare-ENIG CHASSIS_GND Faraday gasket border (9.5 mm on F.Mask Outside around
    all 12 M3 screw heads; 15.0 mm L/R x 14.0 mm T/B on B.Mask Inside matching the
    stainless-steel enclosure flange), stitched every 2.5 mm by a dual-row
    CHASSIS_GND Faraday via fence and 12 plated M3 mounting holes (H1-H12).
  * Strict 110.0 x 25.0 mm (X = 17.0..127.0, Y = 16.0..41.0 mm) interior through-wall
    aperture keep-in window (centered inside the ~115 x 30 mm enclosure cutout) so
    every BJ78 12.80 mm barrel, every B.Cu Guarded-Shell SMT PTFE SMA jack, every
    4-layer GUARD_CHk cylinder, and J40 sit inside it. The 5/8" rear hex nut
    (15.875 mm across flats, 18.33 mm across corners) is NOT inside the window by
    up to 0.54 mm (J1 left) / 0.34 mm (bottom) but clears the ~115 x 30 mm
    cutout by >= 0.73 mm and the B.Cu gasket flange by >= 0.23 mm when a nut corner
    (9.17 mm radius, any rotation) faces the edge. A rotated nut corner can reach
    GUARD, so B.Mask stays closed over the GUARD top wall within +-3.0 mm of each
    connector and the SMA shell pads sit >= 9.3 mm from every triax centre.
  * 5 x Triax-Outside (``board:Triax_Bulkhead_BJ78`` on ``F.Cu``, J1-J5) -> 4-layer
    stitched L-shaped ``GUARD_CHk`` guard cylinder (``CHASSIS_GND`` carved back
    >= 1.75 mm on all 4 layers; ``F.Mask`` & ``B.Mask`` opened over the
    ``CENTER_CHk`` to ``GUARD_CHk`` gap) -> 5 x Guarded-Shell vertical SMT
    Virgin-PTFE Gold SMA jacks (``Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1``
    on ``B.Cu`` Inside, J10-J14, shell strictly on ``GUARD_CHk``, never
    ``CHASSIS_GND``) + 2-pin 0.1" safety lid-interlock feedthrough (``J40``) +
    4 corner SMT optical fiducials (``FID1``-``FID4``, asymmetric ``FID2``).
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_sexp import SexpError, block, find_all, parse_sexp  # noqa: E402

BOARD_DIR = REPO_ROOT / "board"
LIB_DIR = BOARD_DIR / "lib"
FAB_DIR = BOARD_DIR / "fab" / "bulkhead"

# ---------------------------------------------------------------------------
# Calipered TOJOIN MS4345-C (P/N 60.06.050.0075) Modular Slot Constants
# ---------------------------------------------------------------------------
BULKHEAD_WIDTH_MM = 144.0
BULKHEAD_HEIGHT_MM = 57.0
PCB_THICKNESS_MM = 1.6
GASKET_BORDER_MM = 9.5          # F.Mask bare-ENIG gasket border around all 12 M3 heads
B_GASKET_BORDER_X_MM = 15.0     # B.Mask bare-ENIG flange contact width (Left/Right)
B_GASKET_BORDER_Y_MM = 14.0     # B.Mask bare-ENIG flange contact height (Top/Bottom)
EDGE_PULLBACK_MM = 0.35

# Interior through-wall aperture keep-in window (110.0 x 25.0 mm centered at 72.0, 28.5;
# sits >= 2.0-2.5 mm inside the ~115 x 30 mm TOJOIN MS4345-C sheet-metal cutout).
APERTURE_KEEPIN_X0_MM = 17.0
APERTURE_KEEPIN_X1_MM = 127.0
APERTURE_KEEPIN_Y0_MM = 16.0
APERTURE_KEEPIN_Y1_MM = 41.0
# 5/8" rear hex nut on the BJ78 (B.Cu side), concentric with the bore.
NUT_ACROSS_FLATS_MM = 15.875
NUT_ACROSS_CORNERS_MM = round(NUT_ACROSS_FLATS_MM / math.cos(math.radians(30)), 4)  # 18.3308
# B.Mask over the GUARD top wall is kept closed within +-this X span of each
# connector so a nut corner pointed at +Y lands on mask, not bare GUARD copper.
NUT_MASK_CLOSED_HALF_SPAN_MM = 3.0

HOLE_X_MARGIN_MM = 5.50
HOLE_X_PITCH_MM = 33.25         # 4 x 33.25 = 133.00 mm span (calipered 33.21 mm)
HOLE_Y_MARGIN_MM = 4.50
HOLE_Y_PITCH_MM = 24.00         # 2 x 24.00 = 48.00 mm span (calipered 48.03 mm)

MOUNT_HOLES_MM: tuple[tuple[str, float, float], ...] = (
    ("H1", 5.50, 4.50),
    ("H2", 38.75, 4.50),
    ("H3", 72.00, 4.50),
    ("H4", 105.25, 4.50),
    ("H5", 138.50, 4.50),
    ("H6", 5.50, 28.50),
    ("H7", 138.50, 28.50),
    ("H8", 5.50, 52.50),
    ("H9", 38.75, 52.50),
    ("H10", 72.00, 52.50),
    ("H11", 105.25, 52.50),
    ("H12", 138.50, 52.50),
)

GUARDED_CHANNELS: tuple[str, ...] = ("CH1", "CH2", "CH3", "CH4", "CH5")
CHANNEL_ROLE_LABELS: dict[str, str] = {
    "CH1": "F1/S1",
    "CH2": "F2/S2",
    "CH3": "F3/S3",
    "CH4": "F4/S4",
    "CH5": "GUARD/AUX",
}
COAX_CHANNELS: tuple[str, ...] = ()  # Served natively by MS4345-C built-in CH1-CH8 bulkhead SMAs

TRIAX_X0_MM = 24.40
TRIAX_PITCH_MM = 21.20
TRIAX_Y_MM = 23.60
INSIDE_SMA_DX_MM = 10.50       # keeps every SMA shell pad > 9.27 mm (nut corner radius + margin) from the triax centre
INSIDE_SMA_Y_MM = 33.60
ILOCK_X_MM = 124.40
ILOCK_Y_MM = 21.80

CORNER_FIDUCIALS: tuple[tuple[str, float, float, str], ...] = (
    ("FID1", 13.2, 12.0, "F.Cu"),
    ("FID2", BULKHEAD_WIDTH_MM - 11.2, 12.0, "F.Cu"),  # +2.0 mm asymmetric X offset
    ("FID3", 13.2, BULKHEAD_HEIGHT_MM - 12.0, "F.Cu"),
    ("FID4", BULKHEAD_WIDTH_MM - 13.2, BULKHEAD_HEIGHT_MM - 12.0, "F.Cu"),
)
FIDUCIAL_KEEP_RAD = 1.85

ALL_CU_LAYERS = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")
UUID_NAMESPACE = uuid.UUID("c3a8d421-5f7b-49e2-a190-7b2e6d5c8f14")


class BulkheadError(Exception):
    """Raised when bulkhead PCB generation or validation fails."""


def uid(key: str) -> str:
    return str(uuid.uuid5(UUID_NAMESPACE, key))


def fmt(v: float) -> str:
    v = round(float(v), 4)
    if abs(v) < 1e-9:
        v = 0.0
    return f"{v:.4f}".rstrip("0").rstrip(".")


def regular_ngon(cx: float, cy: float, rad: float, sides: int = 16) -> tuple[tuple[float, float], ...]:
    return tuple(
        (
            round(cx + rad * math.cos(2.0 * math.pi * i / sides), 4),
            round(cy + rad * math.sin(2.0 * math.pi * i / sides), 4),
        )
        for i in range(sides)
    )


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
    side: str  # "F.Cu" or "B.Cu"
    pad_nets: dict[str, str]
    datasheet: str = ""
    description: str = ""
    excl_bom: bool = False
    excl_pos: bool = False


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
    raise BulkheadError(f"footprint not found: {fp_id}")


def format_footprint(part: PlacedPart, net_ids: dict[str, int], cache: dict[str, str]) -> str:
    if part.fp_id not in cache:
        cache[part.fp_id] = resolve_footprint_path(part.fp_id).read_text(encoding="utf-8")
    raw = cache[part.fp_id]

    raw = re.sub(r'^\(footprint\s+"[^"]+"', f'(footprint "{part.fp_id}"', raw, count=1)
    raw = re.sub(r"\n\t+\(version\s+[^\)]+\)", "", raw, count=1)
    raw = re.sub(r"\n\t+\(generator\s+[^\)]+\)", "", raw, count=1)
    raw = re.sub(r"\n\t+\(generator_version\s+[^\)]+\)", "", raw, count=1)
    uuid_seq = 0

    def _resalt_uuid(_m: re.Match[str]) -> str:
        nonlocal uuid_seq
        uuid_seq += 1
        return f'(uuid "{uid(f"fp:{part.ref}:item:{uuid_seq}")}")'

    raw = re.sub(r'\(uuid\s+"[^"]+"\)', _resalt_uuid, raw)

    if part.side == "B.Cu":
        layer_swaps = (
            ("F.Cu", "B.Cu"),
            ("F.Mask", "B.Mask"),
            ("F.Paste", "B.Paste"),
            ("F.SilkS", "B.SilkS"),
            ("F.CrtYd", "B.CrtYd"),
            ("F.Fab", "B.Fab"),
            ("F.Adhes", "B.Adhes"),
        )
        for a, b in layer_swaps:
            raw = (
                raw.replace(f'"{a}"', f'"__FLIP_{b}__"')
                .replace(f'"{b}"', f'"{a}"')
                .replace(f'"__FLIP_{b}__"', f'"{b}"')
            )

        def neg_y(m: re.Match[str]) -> str:
            tag = m.group(1)
            lx = float(m.group(2))
            ly = -float(m.group(3))
            rest = m.group(4) or ""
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

    # Hide footprint Reference on SilkS where explicit channel callouts are drawn on F.SilkS/B.SilkS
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
        raw = raw[: vm.start()] + vblk_new + raw[vm.start() + len(vblk) :]

    if part.datasheet and '"Datasheet"' in raw:
        dm = re.search(r'\(property\s+"Datasheet"', raw)
        dblk = block(raw, dm.start())
        dblk_new = re.sub(
            r'(\(property\s+"Datasheet"\s+)"[^"]*"',
            lambda _m: _m.group(1) + f'"{part.datasheet}"',
            dblk,
            count=1,
        )
        raw = raw[: dm.start()] + dblk_new + raw[dm.start() + len(dblk) :]

    if part.description and '"Description"' in raw:
        pm = re.search(r'\(property\s+"Description"', raw)
        pblk = block(raw, pm.start())
        esc_d = part.description.replace('"', '\\"')
        pblk_new = re.sub(
            r'(\(property\s+"Description"\s+)"[^"]*"',
            lambda _m: _m.group(1) + f'"{esc_d}"',
            pblk,
            count=1,
        )
        raw = raw[: pm.start()] + pblk_new + raw[pm.start() + len(pblk) :]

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
        if pnum and ".Cu" in pblk and pnum in part.pad_nets:
            nname = part.pad_nets[pnum]
            nid = net_ids[nname]
            ins += f'\n\t\t(net {nid} "{nname}")'
        puid = uid(f"pad:{part.ref}:{pnum}:{pad_idx}")
        ins += f'\n\t\t(uuid "{puid}")'
        pblk = pblk[:-1] + ins + "\n\t)"
        out.append(pblk)
    out.append(raw[pos:])
    raw = "".join(out)
    return "\n".join("\t" + line for line in raw.strip().splitlines())


def build_chassis_zone_for_layer(
    layer: str,
    chassis_nid: int,
    guarded_moat_rects: list[tuple[float, float, float, float]],
    triax_centers: list[tuple[float, float]],
    ilock_pads: list[tuple[float, float]],
) -> str:
    """Build a keyhole-connected CHASSIS_GND filled zone on ``layer`` with >= 1.75 mm guarded moats."""
    step = 0.25
    nx = int(round(BULKHEAD_WIDTH_MM / step))
    ny = int(round(BULKHEAD_HEIGHT_MM / step))
    free = [[False] * ny for _ in range(nx)]

    ix0 = int(math.ceil(EDGE_PULLBACK_MM / step))
    ix1 = int(math.floor((BULKHEAD_WIDTH_MM - EDGE_PULLBACK_MM) / step))
    iy0 = int(math.ceil(EDGE_PULLBACK_MM / step))
    iy1 = int(math.floor((BULKHEAD_HEIGHT_MM - EDGE_PULLBACK_MM) / step))
    for ix in range(ix0, ix1):
        col = free[ix]
        for iy in range(iy0, iy1):
            col[iy] = True

    def carve_box(x0: float, y0: float, x1: float, y1: float) -> None:
        bx0 = max(0, int(math.floor(x0 / step)))
        bx1 = min(nx, int(math.ceil(x1 / step)))
        by0 = max(0, int(math.floor(y0 / step)))
        by1 = min(ny, int(math.ceil(y1 / step)))
        for ix in range(bx0, bx1):
            col = free[ix]
            for iy in range(by0, by1):
                col[iy] = False

    def carve_disk(cx: float, cy: float, rad: float) -> None:
        r_eff2 = (rad + step * 0.72) ** 2
        bx0 = max(0, int(math.floor((cx - rad - step) / step)))
        bx1 = min(nx, int(math.ceil((cx + rad + step) / step)))
        by0 = max(0, int(math.floor((cy - rad - step) / step)))
        by1 = min(ny, int(math.ceil((cy + rad + step) / step)))
        for ix in range(bx0, bx1):
            wx = (ix + 0.5) * step
            col = free[ix]
            for iy in range(by0, by1):
                if col[iy]:
                    wy = (iy + 0.5) * step
                    if (wx - cx) ** 2 + (wy - cy) ** 2 <= r_eff2:
                        col[iy] = False

    # 1. Carve 4-layer L-shaped guarded-channel isolation moats (>= 1.85 mm outside GUARD_CHk rings)
    for x0, y0, x1, y1 in guarded_moat_rects:
        carve_box(x0 - 0.15, y0 - 0.15, x1 + 0.15, y1 + 0.15)

    # 2. Carve 12.80 mm NPTH triaxial mounting holes (r = 6.40 + 0.45 = 6.85 mm; Pad 3 sits at 7.90 mm)
    for tx, ty in triax_centers:
        carve_disk(tx, ty, 6.85)

    # 3. Carve 4-layer antipad around 2-pin safety lid-interlock header pads
    for px, py in ilock_pads:
        carve_disk(px, py, 1.85)

    # 4. Carve optical fiducial contrast windows on F.Cu, In1.Cu, In2.Cu (keep B.Cu gasket solid gold)
    if layer != "B.Cu":
        for _fref, fx, fy, _fside in CORNER_FIDUCIALS:
            carve_disk(fx, fy, FIDUCIAL_KEEP_RAD + 0.35)

    # Keep single main connected component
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
                        if 0 <= nx_ < nx and 0 <= ny_ < ny and free[nx_][ny_] and comp_id[nx_][ny_] == -1:
                            comp_id[nx_][ny_] = cid
                            q.append((nx_, ny_))
                comp_sizes.append(cnt)

    main_cid = max(range(len(comp_sizes)), key=lambda c: comp_sizes[c])
    for ix in range(nx):
        for iy in range(ny):
            if comp_id[ix][iy] != main_cid:
                free[ix][iy] = False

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
        raise BulkheadError(f"expected 1 outer CHASSIS_GND loop on {layer}, found {len(outers)}")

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
            raise BulkheadError(f"keyhole ray missed CHASSIS_GND boundary on {layer}")
        ins_at = v_pos[(bx, hy)]
        master = master[:ins_at] + [(bx, hy)] + rotated_hole + [(bx, hy)] + master[ins_at + 1 :]
        v_pos = {pt: idx for idx, pt in enumerate(master)}

    compressed: list[tuple[int, int]] = []
    for pt in master:
        if len(compressed) >= 2:
            p0, p1 = compressed[-2], compressed[-1]
            dx1, dy1 = p1[0] - p0[0], p1[1] - p0[1]
            dx2, dy2 = pt[0] - p1[0], pt[1] - p1[1]
            if (dx1 == 0 and dx2 == 0 and dy1 * dy2 > 0) or (dy1 == 0 and dy2 == 0 and dx1 * dx2 > 0):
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

    ep = EDGE_PULLBACK_MM
    w_ep = BULKHEAD_WIDTH_MM - ep
    h_ep = BULKHEAD_HEIGHT_MM - ep
    outline = f"(xy {fmt(ep)} {fmt(ep)}) (xy {fmt(w_ep)} {fmt(ep)}) (xy {fmt(w_ep)} {fmt(h_ep)}) (xy {fmt(ep)} {fmt(h_ep)})"
    return (
        f"\t(zone\n"
        f"\t\t(net {chassis_nid})\n"
        f'\t\t(net_name "CHASSIS_GND")\n'
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{uid("zone:chassis:" + layer)}")\n'
        f"\t\t(hatch edge 0.5)\n"
        f"\t\t(connect_pads yes (clearance 0.3))\n"
        f"\t\t(min_thickness 0.2)\n"
        f"\t\t(filled_areas_thickness no)\n"
        f"\t\t(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.4))\n"
        f"\t\t(polygon (pts {outline}))\n"
        f"\t\t(filled_polygon\n"
        f'\t\t\t(layer "{layer}")\n'
        f"\t\t\t(pts\n"
        + "\n".join(pts_lines)
        + "\n\t\t\t)\n"
        f"\t\t)\n"
        f"\t)\n"
    )


def generate() -> dict[str, str]:
    net_names = ["CHASSIS_GND"]
    for g in GUARDED_CHANNELS:
        net_names.extend([f"CENTER_{g}", f"GUARD_{g}"])
    net_names.extend(["ILOCK_A", "ILOCK_B"])
    net_names.sort()
    net_ids = {"": 0}
    for idx, name in enumerate(net_names, start=1):
        net_ids[name] = idx

    parts: list[PlacedPart] = []
    segments: list[Segment] = []
    vias: list[Via] = []
    graphics: list[str] = []

    # 1. 12 x Plated M3 Perimeter Faraday Mounting Holes (H1-H12, matching TOJOIN 60.06.050.0075)
    for href, hx, hy in MOUNT_HOLES_MM:
        parts.append(
            PlacedPart(
                ref=href,
                value="MountingHole_3.2mm_M3_Pad",
                fp_id="MountingHole:MountingHole_3.2mm_M3_Pad",
                x=hx,
                y=hy,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "CHASSIS_GND"},
                description="M3 plated Faraday perimeter mounting hole tied to CHASSIS_GND (TOJOIN 60.06.050.0075 12-hole pattern)",
                excl_bom=True,
                excl_pos=True,
            )
        )

    # 2. 4 x Corner SMT Optical Fiducials (FID1-FID4, asymmetric FID2)
    for fref, fx, fy, fside in CORNER_FIDUCIALS:
        parts.append(
            PlacedPart(
                ref=fref,
                value="Fiducial_1mm_Mask3mm",
                fp_id="Fiducial:Fiducial_1mm_Mask3mm",
                x=fx,
                y=fy,
                rot=0.0,
                side=fside,
                pad_nets={},
                description="IPC-7351 global optical fiducial, 1.0mm ENIG dot, 3.0mm mask opening",
                excl_bom=True,
                excl_pos=False,
            )
        )

    # 3. Dual-Row Perimeter Faraday Gasket Stitching Via Fence (every 2.5 mm along all 4 borders)
    hole_pts = [(hx, hy) for _, hx, hy in MOUNT_HOLES_MM]
    fid_pts = [(fx, fy) for _, fx, fy, _ in CORNER_FIDUCIALS]

    def add_fence_via(vx: float, vy: float) -> None:
        if any(math.hypot(vx - hx, vy - hy) < 4.2 for hx, hy in hole_pts):
            return
        if any(math.hypot(vx - fx, vy - fy) < 2.8 for fx, fy in fid_pts):
            return
        vias.append(Via(round(vx, 3), round(vy, 3), 0.70, 0.35, "CHASSIS_GND"))

    x_step = 2.5
    for ring_offset in (2.2, 8.2):
        x = ring_offset
        while x <= BULKHEAD_WIDTH_MM - ring_offset + 1e-6:
            add_fence_via(x, ring_offset)
            add_fence_via(x, BULKHEAD_HEIGHT_MM - ring_offset)
            x += x_step
        y = ring_offset + x_step
        while y <= BULKHEAD_HEIGHT_MM - ring_offset - x_step + 1e-6:
            add_fence_via(ring_offset, y)
            add_fence_via(BULKHEAD_WIDTH_MM - ring_offset, y)
            y += x_step

    # Bare-ENIG Perimeter Faraday Gasket Solder-Mask Openings on F.Mask (Outside) & B.Mask (Inside flange)
    ep = EDGE_PULLBACK_MM
    bw, bh = BULKHEAD_WIDTH_MM, BULKHEAD_HEIGHT_MM
    for mlyr, gx_in, gy_in in (
        ("F.Mask", ep + GASKET_BORDER_MM, ep + GASKET_BORDER_MM),
        ("B.Mask", B_GASKET_BORDER_X_MM, B_GASKET_BORDER_Y_MM),
    ):
        gasket_rects = (
            ("top", ep, ep, bw - ep, gy_in),
            ("bot", ep, bh - gy_in, bw - ep, bh - ep),
            ("left", ep, gy_in, gx_in, bh - gy_in),
            ("right", bw - gx_in, gy_in, bw - ep, bh - gy_in),
        )
        for tag, rx0, ry0, rx1, ry1 in gasket_rects:
            graphics.append(
                f"\t(gr_rect (start {fmt(rx0)} {fmt(ry0)}) (end {fmt(rx1)} {fmt(ry1)}) "
                f'(stroke (width 0.05) (type solid)) (fill yes) (layer "{mlyr}") '
                f'(uuid "{uid(f"gr:gasket:{mlyr}:{tag}")}"))'
            )

    # Reference outline of the 110.0 x 25.0 mm interior through-wall aperture keep-in on Dwgs.User / B.Fab
    for ref_lyr in ("Dwgs.User", "B.Fab"):
        graphics.append(
            f"\t(gr_rect (start {fmt(APERTURE_KEEPIN_X0_MM)} {fmt(APERTURE_KEEPIN_Y0_MM)}) "
            f"(end {fmt(APERTURE_KEEPIN_X1_MM)} {fmt(APERTURE_KEEPIN_Y1_MM)}) "
            f'(stroke (width 0.12) (type dash)) (fill no) (layer "{ref_lyr}") '
            f'(uuid "{uid("gr:aperture:" + ref_lyr)}"))'
        )

    # 4. 5 x Triax-Outside (BJ78 on F.Cu) -> 4-Layer Stitched Stepped GUARD_CHk Cylinder ->
    #    Guarded-Shell SMT PTFE Gold SMA-Inside (B.Cu), nested diagonally inside the 110 x 25 mm window.
    guarded_moat_rects: list[tuple[float, float, float, float]] = []
    guarded_keepout_polys: list[tuple[str, list[tuple[float, float]]]] = []
    triax_centers: list[tuple[float, float]] = []

    for k, gnet in enumerate(GUARDED_CHANNELS):
        xk = round(TRIAX_X0_MM + k * TRIAX_PITCH_MM, 4)
        sx = round(xk + INSIDE_SMA_DX_MM, 4)
        ty = TRIAX_Y_MM
        sy = INSIDE_SMA_Y_MM
        role_lbl = CHANNEL_ROLE_LABELS[gnet]
        c_net = f"CENTER_{gnet}"
        g_net = f"GUARD_{gnet}"
        triax_centers.append((xk, ty))

        # Outside 3-lug Triax bulkhead feedthrough footprint (J1..J5 on F.Cu)
        j_out = f"J{1 + k}"
        parts.append(
            PlacedPart(
                ref=j_out,
                value=f"Triax_BJ78_{gnet}",
                fp_id="board:Triax_Bulkhead_BJ78",
                x=xk,
                y=ty,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": c_net, "2": g_net, "3": "CHASSIS_GND"},
                datasheet="https://www.belfuse.com/resources/drawings/cinchconnectivitysolutions/ccs-drw-bj77.pdf",
                description=f"Exterior 3-lug PTFE triaxial bulkhead feedthrough for {gnet} ({role_lbl}; Trompeter BJ78/BJ77 / Pomona 5218)",
                excl_pos=True,
            )
        )
        # Tie the 3 CHASSIS_GND lockwasher pads (at xk +/- 7.9, ty and xk, ty - 7.9) directly to CHASSIS_GND vias
        for lx, ly, vx_off, vy_off in (
            (round(xk - 7.9, 4), ty, -1.5, 0.0),
            (round(xk + 7.9, 4), ty, 1.5, 0.0),
            (xk, round(ty - 7.9, 4), 0.0, -1.6),
        ):
            vx, vy = round(lx + vx_off, 4), round(ly + vy_off, 4)
            segments.append(Segment(lx, ly, vx, vy, 0.40, "F.Cu", "CHASSIS_GND"))
            vias.append(Via(vx, vy, 0.70, 0.35, "CHASSIS_GND"))

        # Inside Guarded-Shell vertical SMT PTFE Gold SMA jack (J10..J14 on B.Cu)
        j_in = f"J{10 + k}"
        parts.append(
            PlacedPart(
                ref=j_in,
                value=f"SMA_GUARD_{gnet}",
                fp_id="Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1",
                x=sx,
                y=sy,
                rot=0.0,
                side="B.Cu",
                pad_nets={"1": c_net, "2": g_net},
                datasheet="https://suddendocs.samtec.com/catalog_english/sma.pdf",
                description=f"Interior guarded-shell SMT PTFE Gold SMA jack for {gnet} ({role_lbl}; shell = {g_net}, NEVER CHASSIS_GND)",
            )
        )

        # Center signal feedthrough strictly inside the closed 4-layer GUARD_CHk cylinder:
        # F.Cu pad (xk, 37.10) -> through-via (xk, 35.20) [zero via-in-pad] ->
        # B.Cu jog (xk+4.20, 35.20) -> (xk+5.80, 33.60) -> B.Cu SMA center pad (sx, 33.60)
        c_top_y = round(ty + 13.5, 4)  # 37.10
        c_via_y = 35.20
        c_jog_x1 = round(xk + 4.20, 4)
        c_jog_x2 = round(xk + 5.80, 4)
        segments.append(Segment(xk, c_top_y, xk, c_via_y, 0.25, "F.Cu", c_net))
        vias.append(Via(xk, c_via_y, 0.60, 0.30, c_net))
        segments.append(Segment(xk, c_via_y, c_jog_x1, c_via_y, 0.25, "B.Cu", c_net))
        segments.append(Segment(c_jog_x1, c_via_y, c_jog_x2, sy, 0.25, "B.Cu", c_net))
        segments.append(Segment(c_jog_x2, sy, sx, sy, 0.25, "B.Cu", c_net))

        # Bare-ENIG mask openings over CENTER_CHk top/bottom traces
        graphics.append(
            f"\t(gr_line (start {fmt(xk)} {fmt(c_top_y)}) (end {fmt(xk)} {fmt(c_via_y)}) "
            f'(stroke (width 0.45) (type solid)) (layer "F.Mask") (uuid "{uid(f"gr:cmask:F:{gnet}")}"))'
        )
        for idx_c, (ax, ay, bx, by) in enumerate(
            (
                (xk, c_via_y, c_jog_x1, c_via_y),
                (c_jog_x1, c_via_y, c_jog_x2, sy),
                (c_jog_x2, sy, sx, sy),
            )
        ):
            graphics.append(
                f"\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) "
                f'(stroke (width 0.45) (type solid)) (layer "B.Mask") '
                f'(uuid "{uid(f"gr:cmask:B:{gnet}:{idx_c}")}"))'
            )

        # 4-layer closed L-shaped GUARD_CHk cylinder wrapping 100% around CENTER_CHk on F.Cu, In1.Cu, In2.Cu, B.Cu
        g_left_x = round(xk - 2.80, 4)
        g_step_x = round(xk + 6.40, 4)
        g_sma_wx = round(sx - 2.575, 4)
        g_right_x = round(sx + 2.575, 4)
        g_left_top_y = 32.70
        g_right_top_y = round(sy - 2.575, 4)  # 31.025
        g_bot_y = 39.30
        ring_pts = [
            (g_left_x, g_left_top_y),
            (g_step_x, g_left_top_y),
            (g_step_x, g_right_top_y),
            (g_right_x, g_right_top_y),
            (g_right_x, g_bot_y),
            (g_left_x, g_bot_y),
            (g_left_x, g_left_top_y),
        ]
        for lyr in ALL_CU_LAYERS:
            for idx_pt in range(len(ring_pts) - 1):
                ax, ay = ring_pts[idx_pt]
                bx, by = ring_pts[idx_pt + 1]
                segments.append(Segment(ax, ay, bx, by, 0.35, lyr, g_net))
                if lyr in ("F.Cu", "B.Cu"):
                    mlyr = "F.Mask" if lyr == "F.Cu" else "B.Mask"
                    mask_runs = [(ax, bx)]
                    if lyr == "B.Cu" and idx_pt == 0:
                        # Top wall: leave B.Mask closed where a rear-nut corner can land.
                        # The closed span covers the wall's whole left end (xk - 2.8).
                        c1 = round(xk + NUT_MASK_CLOSED_HALF_SPAN_MM, 4)
                        mask_runs = [(c1, bx)]
                    for idx_run, (rx0, rx1) in enumerate(mask_runs):
                        suffix = "" if len(mask_runs) == 1 else f":{idx_run}"
                        graphics.append(
                            f"\t(gr_line (start {fmt(rx0)} {fmt(ay)}) (end {fmt(rx1)} {fmt(by)}) "
                            f'(stroke (width 0.55) (type solid)) (layer "{mlyr}") '
                            f'(uuid "{uid(f"gr:gmask:{gnet}:{lyr}:{idx_pt}{suffix}")}"))'
                        )

        # Tie interior Pad 2 terminals south onto the closed bottom GUARD wall (never crossing CENTER)
        f_east_p2_x = round(xk + 2.80, 4)
        segments.append(Segment(f_east_p2_x, c_top_y, f_east_p2_x, g_bot_y, 0.35, "F.Cu", g_net))
        graphics.append(
            f"\t(gr_line (start {fmt(f_east_p2_x)} {fmt(c_top_y)}) (end {fmt(f_east_p2_x)} {fmt(g_bot_y)}) "
            f'(stroke (width 0.55) (type solid)) (layer "F.Mask") (uuid "{uid(f"gr:gmask:Feast:{gnet}")}"))'
        )
        b_sw_p2_y = round(sy + 2.575, 4)  # 36.775
        segments.append(Segment(g_sma_wx, b_sw_p2_y, g_sma_wx, g_bot_y, 0.35, "B.Cu", g_net))
        graphics.append(
            f"\t(gr_line (start {fmt(g_sma_wx)} {fmt(b_sw_p2_y)}) (end {fmt(g_sma_wx)} {fmt(g_bot_y)}) "
            f'(stroke (width 0.55) (type solid)) (layer "B.Mask") (uuid "{uid(f"gr:gmask:Bsw:{gnet}")}"))'
        )

        # 10 vertical stitching vias around the GUARD_CHk cylinder (zero via-in-SMD-pad)
        stitch_pts = [
            (g_left_x, g_left_top_y),
            (xk, g_left_top_y),
            (round(xk + 3.20, 4), g_left_top_y),
            (g_step_x, g_left_top_y),
            (sx, g_right_top_y),
            (g_right_x, sy),
            (g_right_x, g_bot_y),
            (g_sma_wx, g_bot_y),
            (round(xk + 4.80, 4), g_bot_y),
            (xk, g_bot_y),
        ]
        for svx, svy in stitch_pts:
            vias.append(Via(svx, svy, 0.60, 0.30, g_net))

        # Carve CHASSIS_GND back >= 1.80 mm outside ALL copper (tracks + Pad 2 outer edges!) on all 4 layers
        moat_m = 1.85
        lx0 = round((xk - 3.60) - moat_m, 4)
        ly0 = round((g_left_top_y - 0.175) - moat_m, 4)
        rx0 = round((g_step_x - 0.175) - moat_m, 4)
        ry0 = round((g_right_top_y - 1.05) - moat_m, 4)
        rx1 = round((g_right_x + 1.05) + moat_m, 4)
        by1 = round((g_bot_y + 0.175) + moat_m, 4)
        guarded_moat_rects.append((lx0, ly0, g_step_x + 0.5, by1))
        guarded_moat_rects.append((rx0, ry0, rx1, by1))
        guarded_keepout_polys.append(
            (
                gnet,
                [
                    (lx0, ly0),
                    (rx0, ly0),
                    (rx0, ry0),
                    (rx1, ry0),
                    (rx1, by1),
                    (lx0, by1),
                ],
            )
        )

        # Dual-bank channel silkscreen labels on Outside (F.SilkS) and Inside (B.SilkS, mirrored)
        graphics.append(
            f'\t(gr_text "{role_lbl}" (at {fmt(xk)} 12.6 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:F:" + gnet)}") (effects (font (size 0.95 0.95) (thickness 0.15))))'
        )
        graphics.append(
            f'\t(gr_text "{role_lbl}" (at {fmt(sx)} 41.3 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:lbl:B:" + gnet)}") (effects (font (size 0.85 0.85) (thickness 0.14)) (justify mirror)))'
        )

    # 5. 2-Pin Safety Lid-Interlock Feedthrough Header (J40, strictly inside 110 x 25 mm window)
    parts.append(
        PlacedPart(
            ref="J40",
            value="LID_INTERLOCK",
            fp_id="Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
            x=ILOCK_X_MM,
            y=ILOCK_Y_MM,
            rot=0.0,
            side="F.Cu",
            pad_nets={"1": "ILOCK_A", "2": "ILOCK_B"},
            description="2-pin 2.54mm safety lid-interlock feedthrough for Keithley 2636B/2602B DIGITAL I/O Pin 24",
        )
    )
    ilock_pads = [(ILOCK_X_MM, ILOCK_Y_MM), (ILOCK_X_MM, round(ILOCK_Y_MM + 2.54, 4))]
    graphics.append(
        f'\t(gr_text "ILOCK" (at {fmt(ILOCK_X_MM)} 18.2 0) (layer "F.SilkS") '
        f'(uuid "{uid("gr:ilock:F")}") (effects (font (size 0.85 0.85) (thickness 0.14))))'
    )
    graphics.append(
        f'\t(gr_text "ILOCK" (at {fmt(ILOCK_X_MM)} 18.2 0) (layer "B.SilkS") '
        f'(uuid "{uid("gr:ilock:B")}") (effects (font (size 0.85 0.85) (thickness 0.14)) (justify mirror)))'
    )

    # Panel banners + Bank F / Bank S Sharpie check-boxes on F.SilkS (Outside) and B.SilkS (Inside)
    cx_mid = round(BULKHEAD_WIDTH_MM / 2.0, 2)
    graphics.extend(
        [
            f'\t(gr_rect (start 0 0) (end {fmt(BULKHEAD_WIDTH_MM)} {fmt(BULKHEAD_HEIGHT_MM)}) '
            f'(stroke (width 0.15) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{uid("gr:edge")}"))',
            f'\t(gr_text "TOJOIN MS4345-C (60.06.050.0075 144x57)  [ ] BANK F (F1-F4,GUARD)  [ ] BANK S (S1-S4,AUX)" '
            f'(at {fmt(cx_mid)} 45.2 0) (layer "F.SilkS") (uuid "{uid("gr:banner:F")}") '
            f'(effects (font (size 0.85 0.85) (thickness 0.14))))',
            f'\t(gr_text "INSIDE FARADAY BOX — J10-J14: GUARDED-SHELL PTFE SMA (SHELL=GUARD, NEVER GND)" '
            f'(at {fmt(cx_mid)} 15.1 0) (layer "B.SilkS") (uuid "{uid("gr:banner:B")}") '
            f'(effects (font (size 0.8 0.8) (thickness 0.13)) (justify mirror)))',
        ]
    )

    # Keepout zones for L-shaped guarded moats and optical fiducials + 4-layer CHASSIS_GND Faraday planes
    keepout_zones = []
    for gnet, poly_pts in guarded_keepout_polys:
        m_pts = " ".join(f"(xy {fmt(px)} {fmt(py)})" for px, py in poly_pts)
        keepout_zones.append(
            f"\t(zone\n"
            f"\t\t(net 0)\n"
            f'\t\t(net_name "")\n'
            f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")\n'
            f'\t\t(uuid "{uid("zone:ko:guard:" + gnet)}")\n'
            f'\t\t(name "guarded_moat_keepout_{gnet}")\n'
            f"\t\t(hatch edge 0.5)\n"
            f"\t\t(connect_pads (clearance 0))\n"
            f"\t\t(min_thickness 0.2)\n"
            f"\t\t(filled_areas_thickness no)\n"
            f"\t\t(keepout\n"
            f"\t\t\t(tracks allowed)\n"
            f"\t\t\t(vias allowed)\n"
            f"\t\t\t(pads allowed)\n"
            f"\t\t\t(copperpour not_allowed)\n"
            f"\t\t\t(footprints allowed)\n"
            f"\t\t)\n"
            f"\t\t(fill (thermal_gap 0.3) (thermal_bridge_width 0.3))\n"
            f"\t\t(polygon (pts {m_pts}))\n"
            f"\t)\n"
        )
    for fref, fx, fy, _fside in CORNER_FIDUCIALS:
        f_pts = " ".join(f"(xy {fmt(px)} {fmt(py)})" for px, py in regular_ngon(fx, fy, FIDUCIAL_KEEP_RAD, 16))
        keepout_zones.append(
            f"\t(zone\n"
            f"\t\t(net 0)\n"
            f'\t\t(net_name "")\n'
            f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu")\n'
            f'\t\t(uuid "{uid("zone:ko:fid:" + fref)}")\n'
            f'\t\t(name "fiducial_keepout_{fref}")\n'
            f"\t\t(hatch edge 0.5)\n"
            f"\t\t(connect_pads (clearance 0))\n"
            f"\t\t(min_thickness 0.2)\n"
            f"\t\t(filled_areas_thickness no)\n"
            f"\t\t(keepout\n"
            f"\t\t\t(tracks not_allowed)\n"
            f"\t\t\t(vias not_allowed)\n"
            f"\t\t\t(pads allowed)\n"
            f"\t\t\t(copperpour not_allowed)\n"
            f"\t\t\t(footprints allowed)\n"
            f"\t\t)\n"
            f"\t\t(fill (thermal_gap 0.3) (thermal_bridge_width 0.3))\n"
            f"\t\t(polygon (pts {f_pts}))\n"
            f"\t)\n"
        )

    chassis_zones = [
        build_chassis_zone_for_layer(
            lyr, net_ids["CHASSIS_GND"], guarded_moat_rects, triax_centers, ilock_pads
        )
        for lyr in ALL_CU_LAYERS
    ]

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
    zones_sexp = "".join(keepout_zones) + "".join(chassis_zones)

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
\t\t(title "TOJOIN MS4345-C (60.06.050.0075 144x57mm) 5-Ch Guarded Faraday Bulkhead")
\t\t(date "2026-12-15")
\t\t(rev "B")
\t\t(company "wafer.space GF180MCU Run 3 shuttle")
\t\t(comment 1 "Generated by scripts/bulkhead_pcb.py; 2 boards/box (Bank F + Bank S), built-in CH1-CH8 SMAs carry 50R coax")
\t)
\t(layers
\t\t(0 "F.Cu" signal)
\t\t(1 "In1.Cu" power)
\t\t(2 "In2.Cu" power)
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

    guard_cond = " || ".join(f"A.NetName == 'GUARD_{g}'" for g in GUARDED_CHANNELS)
    dru_text = (
        "(version 1)\n\n"
        "# >= 1.50 mm isolation moat between CHASSIS_GND and all 5 driven GUARD_CHk cylinders\n"
        '(rule "guarded_cylinder_to_chassis_isolation"\n'
        f'\t(condition "({guard_cond}) && B.NetName == \'CHASSIS_GND\'")\n'
        "\t(constraint clearance (min 1.50mm))\n"
        ")\n"
    )

    pro_data = json.loads((BOARD_DIR / "board.kicad_pro").read_text(encoding="utf-8"))
    pro_data["meta"]["filename"] = "bulkhead.kicad_pro"
    pro_text = json.dumps(pro_data, indent=2) + "\n"

    return {
        "bulkhead.kicad_pcb": pcb_text,
        "bulkhead.kicad_dru": dru_text,
        "bulkhead.kicad_pro": pro_text,
    }


def build_bom_rows() -> list[dict[str, str]]:
    return [
        {
            "Refs": "J1-J5",
            "Value": "Triax_Bulkhead_BJ78",
            "Footprint": "board:Triax_Bulkhead_BJ78",
            "Qty": "5",
            "DNP": "",
            "Datasheet": "https://www.belfuse.com/resources/drawings/cinchconnectivitysolutions/ccs-drw-bj77.pdf",
            "Description": "Panel-mount 3-lug PTFE triaxial bulkhead feedthrough (Trompeter BJ78/BJ77 / Pomona 5218 / Keithley 7078-TBC; 2 boards/box = 10 channels)",
        },
        {
            "Refs": "J10-J14",
            "Value": "SMA_Samtec_SMA-J-P-H-ST-SM1",
            "Footprint": "Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1",
            "Qty": "5",
            "DNP": "",
            "Datasheet": "https://suddendocs.samtec.com/catalog_english/sma.pdf",
            "Description": "Interior guarded-shell vertical gull-wing SMT Virgin-PTFE Gold SMA female jack (shell = GUARD_CHk, never CHASSIS_GND)",
        },
        {
            "Refs": "J40",
            "Value": "LID_INTERLOCK",
            "Footprint": "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "2-pin 2.54mm safety lid-interlock feedthrough header for Keithley 2636B/2602B",
        },
    ]


def build_fit_check_stl_bytes() -> bytes:
    """Build a deterministic binary STL 3D-printable mock PCB & aperture fit-check gauge.

    Prints flat on the build plate (Z = 0 is the exterior F.Cu face, Z = 1.6 mm is the
    interior B.Cu face, zero overhangs / zero supports):
      * 144.0 x 57.0 x 1.6 mm base plate with all 12 x 3.4 mm M3 mounting holes,
        5 x 13.0 mm slip-fit BJ78 triaxial cutouts, and 2 x 1.1 mm J40 pin holes.
      * Raised 1.2 mm-tall x 1.0 mm-wide interior aperture witness rim (Z = 1.6..2.8 mm)
        along the 110.0 x 25.0 mm keep-in window (X = 17.0..127.0, Y = 16.0..41.0) to
        verify positive drop-in clearance inside the TOJOIN MS4345-C sheet-metal cutout.
      * 5 x 6.5 x 6.5 x 4.0 mm mock B.Cu Samtec SMA connector blocks (Z = 1.6..5.6 mm)
        to verify wrench/nut clearance next to real BJ78 5/8" rear mounting nuts.
    """
    Tris = list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]
    tris: Tris = []

    def add_quad(
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        p3: tuple[float, float, float],
    ) -> None:
        tris.append((p0, p1, p2))
        tris.append((p0, p2, p3))

    def add_box(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> None:
        add_quad((x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0))  # -Z
        add_quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))  # +Z
        add_quad((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1))  # -Y
        add_quad((x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1))  # +Y
        add_quad((x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1))  # -X
        add_quad((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1))  # +X

    # Collect circular through-holes (cx, cy, radius_mm) in the 1.6 mm PCB base plate:
    # +0.10 mm radial FDM tolerance so M3 screws (3.4 mm) and 1/2-28 BJ78 threads (13.0 mm) slip-fit cleanly.
    holes: list[tuple[float, float, float]] = []
    for _href, hx, hy in MOUNT_HOLES_MM:
        holes.append((hx, hy, 1.70))
    for k in range(len(GUARDED_CHANNELS)):
        holes.append((round(TRIAX_X0_MM + k * TRIAX_PITCH_MM, 4), TRIAX_Y_MM, 6.50))
    holes.append((ILOCK_X_MM, ILOCK_Y_MM, 0.60))
    holes.append((ILOCK_X_MM, round(ILOCK_Y_MM + 2.54, 4), 0.60))

    # Partition the 144.0 x 57.0 mm plate into non-overlapping Voronoi-clipped local cells around each hole
    # by decomposing into vertical X strips and Y sub-cells containing at most 1 hole each!
    # Simpler & 100% watertight manifold decomposition: each hole sits inside its own isolated square cell
    # [cx - s, cx + s] x [cy - s, cy + s] where s > r, and the remaining rectilinear grid cells are solid boxes!
    cell_boxes: list[tuple[float, float, float, float, float]] = []  # (x0, y0, x1, y1, hole_r)
    for cx, cy, hr in holes:
        s = round(hr + 0.55, 3) if hr < 2.0 else round(hr + 1.20, 3)
        cell_boxes.append((round(cx - s, 4), round(cy - s, 4), round(cx + s, 4), round(cy + s, 4), hr))

    # Verify zero overlap among hole square cells
    for i in range(len(cell_boxes)):
        ax0, ay0, ax1, ay1, _ = cell_boxes[i]
        if ax0 <= 0.0 or ay0 <= 0.0 or ax1 >= BULKHEAD_WIDTH_MM or ay1 >= BULKHEAD_HEIGHT_MM:
            raise BulkheadError(f"STL hole cell {i} crosses board edge")
        for j in range(i + 1, len(cell_boxes)):
            bx0, by0, bx1, by1, _ = cell_boxes[j]
            if ax0 < bx1 - 1e-6 and ax1 > bx0 + 1e-6 and ay0 < by1 - 1e-6 and ay1 > by0 + 1e-6:
                raise BulkheadError(f"STL hole cells {i} and {j} overlap")

    xs = sorted({0.0, BULKHEAD_WIDTH_MM} | {b[0] for b in cell_boxes} | {b[2] for b in cell_boxes})
    ys = sorted({0.0, BULKHEAD_HEIGHT_MM} | {b[1] for b in cell_boxes} | {b[3] for b in cell_boxes})

    def add_holed_cell(x0: float, y0: float, x1: float, y1: float, cx: float, cy: float, r: float) -> None:
        # Subdivide the square boundary into 32 perimeter vertices matched 1:1 with 32 circle vertices
        n_side = 8
        n_tot = 4 * n_side
        outer_pts: list[tuple[float, float]] = []
        # Counter-clockwise around [x0..x1] x [y0..y1] starting from +X axis angle 0 -> (x1, cy)
        # Walk angle theta_i = 2*pi * i / n_tot and ray-cast from (cx, cy) to the rectangle [x0, x1] x [y0, y1]!
        inner_pts: list[tuple[float, float]] = []
        for i in range(n_tot):
            ang = 2.0 * math.pi * i / n_tot
            dx, dy = math.cos(ang), math.sin(ang)
            inner_pts.append((cx + r * dx, cy + r * dy))
            ts = []
            if dx > 1e-9:
                ts.append((x1 - cx) / dx)
            elif dx < -1e-9:
                ts.append((x0 - cx) / dx)
            if dy > 1e-9:
                ts.append((y1 - cy) / dy)
            elif dy < -1e-9:
                ts.append((y0 - cy) / dy)
            t = min(ts)
            outer_pts.append((cx + t * dx, cy + t * dy))

        z0, z1 = 0.0, PCB_THICKNESS_MM
        for i in range(n_tot):
            j = (i + 1) % n_tot
            ox0, oy0 = outer_pts[i]
            ox1, oy1 = outer_pts[j]
            ix0, iy0 = inner_pts[i]
            ix1, iy1 = inner_pts[j]
            # Top (+Z) annulus
            add_quad((ix0, iy0, z1), (ox0, oy0, z1), (ox1, oy1, z1), (ix1, iy1, z1))
            # Bottom (-Z) annulus
            add_quad((ox0, oy0, z0), (ix0, iy0, z0), (ix1, iy1, z0), (ox1, oy1, z0))
            # Inner hole cylinder wall (normal pointing inward toward hole center)
            add_quad((ix1, iy1, z0), (ix0, iy0, z0), (ix0, iy0, z1), (ix1, iy1, z1))
            # Outer cell boundary wall
            add_quad((ox0, oy0, z0), (ox1, oy1, z0), (ox1, oy1, z1), (ox0, oy0, z1))

    # Map each hole cell to the grid tiles it covers
    covered = [[False] * (len(ys) - 1) for _ in range(len(xs) - 1)]
    for (cx0, cy0, cx1, cy1, hr), (hcx, hcy, _) in zip(cell_boxes, holes):
        add_holed_cell(cx0, cy0, cx1, cy1, hcx, hcy, hr)
        for ix in range(len(xs) - 1):
            if xs[ix] >= cx0 - 1e-6 and xs[ix + 1] <= cx1 + 1e-6:
                for iy in range(len(ys) - 1):
                    if ys[iy] >= cy0 - 1e-6 and ys[iy + 1] <= cy1 + 1e-6:
                        covered[ix][iy] = True

    for ix in range(len(xs) - 1):
        for iy in range(len(ys) - 1):
            if not covered[ix][iy]:
                add_box(xs[ix], ys[iy], 0.0, xs[ix + 1], ys[iy + 1], PCB_THICKNESS_MM)

    # Raised B.Cu features (Z >= 1.6 mm):
    # 1. 110.0 x 25.0 mm interior aperture keep-in witness rim (1.0 mm wide, 1.2 mm tall -> Z = 1.6..2.8 mm)
    rim_w = 1.0
    z_base = PCB_THICKNESS_MM
    z_rim = PCB_THICKNESS_MM + 1.2
    ax0, ax1 = APERTURE_KEEPIN_X0_MM, APERTURE_KEEPIN_X1_MM
    ay0, ay1 = APERTURE_KEEPIN_Y0_MM, APERTURE_KEEPIN_Y1_MM
    add_box(ax0, ay0, z_base, ax1, ay0 + rim_w, z_rim)              # North rim bar
    add_box(ax0, ay1 - rim_w, z_base, ax1, ay1, z_rim)              # South rim bar
    add_box(ax0, ay0 + rim_w, z_base, ax0 + rim_w, ay1 - rim_w, z_rim)  # West rim bar
    add_box(ax1 - rim_w, ay0 + rim_w, z_base, ax1, ay1 - rim_w, z_rim)  # East rim bar

    # 2. 5 x mock B.Cu Samtec SMA connector blocks (6.5 x 6.5 x 4.0 mm -> Z = 1.6..5.6 mm)
    sma_half = 3.25
    z_sma = PCB_THICKNESS_MM + 4.0
    for k in range(len(GUARDED_CHANNELS)):
        sx = round(TRIAX_X0_MM + k * TRIAX_PITCH_MM + INSIDE_SMA_DX_MM, 4)
        sy = INSIDE_SMA_Y_MM
        add_box(sx - sma_half, sy - sma_half, z_base, sx + sma_half, sy + sma_half, z_sma)

    # Pack binary STL (80-byte header + uint32 triangle count + 50 bytes/triangle)
    header = b"TOJOIN MS4345-C (60.06.050.0075) 144x57mm Bulkhead Fit-Check Gauge".ljust(80, b"\x00")
    buf = bytearray(header)
    buf.extend(struct.pack("<I", len(tris)))
    for v0, v1, v2 in tris:
        ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx_, ny_, nz_ = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = math.sqrt(nx_ * nx_ + ny_ * ny_ + nz_ * nz_) or 1.0
        buf.extend(
            struct.pack(
                "<12fH",
                nx_ / ln,
                ny_ / ln,
                nz_ / ln,
                v0[0],
                v0[1],
                v0[2],
                v1[0],
                v1[1],
                v1[2],
                v2[0],
                v2[1],
                v2[2],
                0,
            )
        )
    return bytes(buf)


def export_fabrication_outputs(board_dir: Path, fab_dir: Path, quiet: bool = False) -> None:
    kicad_cli = shutil.which("kicad-cli")
    if not kicad_cli:
        raise BulkheadError("kicad-cli not found on PATH; cannot run --fab")

    pcb_path = board_dir / "bulkhead.kicad_pcb"
    gerber_dir = fab_dir / "gerbers"
    fab_dir.mkdir(parents=True, exist_ok=True)
    gerber_dir.mkdir(parents=True, exist_ok=True)

    # Always write deterministic 3D-printable mock PCB & aperture fit-check STL gauge
    stl_path = fab_dir / "bulkhead-fit-check.stl"
    stl_path.write_bytes(build_fit_check_stl_bytes())

    def run_cli(cmd: list[str]) -> None:
        res = subprocess.run(cmd, cwd=board_dir, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise BulkheadError(
                f"command failed (exit {res.returncode}): {' '.join(cmd)}\n"
                f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
            )
        if not quiet and res.stdout.strip():
            print(res.stdout.strip())

    drc_rpt = fab_dir / "bulkhead-drc.rpt"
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
            str(fab_dir / "bulkhead-pos.csv"),
            str(pcb_path),
        ]
    )

    bom_path = fab_dir / "bulkhead-bom.csv"
    fieldnames = ["Refs", "Value", "Footprint", "Qty", "DNP", "Datasheet", "Description"]
    with bom_path.open("w", encoding="utf-8", newline="\n") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(build_bom_rows())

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
            str(fab_dir / "bulkhead-pcb.pdf"),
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
            str(fab_dir / "bulkhead.d356"),
            str(pcb_path),
        ]
    )

    for rpt in (
        [drc_rpt, gerber_dir / "bulkhead-job.gbrjob"]
        + sorted(gerber_dir.glob("*.g*"))
        + sorted(fab_dir.glob("*.drl"))
    ):
        if rpt.is_file():
            txt = rpt.read_text(encoding="utf-8")
            txt_norm = re.sub(
                r"\*\* Created on [0-9T:\-+.]+\s*\*\*",
                "** Created on 2026-12-07T00:00:00Z **",
                txt,
            )
            txt_norm = re.sub(
                r'"CreationDate":\s*"[^"]+"',
                '"CreationDate": "2026-12-07T00:00:00+00:00"',
                txt_norm,
            )
            txt_norm = re.sub(
                r"%TF\.CreationDate,[^*]+\*%",
                "%TF.CreationDate,2026-12-07T00:00:00+00:00*%",
                txt_norm,
            )
            txt_norm = re.sub(
                r"G04 Created by KiCad[^*]*\*",
                "G04 Created by KiCad 10.0 * ",
                txt_norm,
            )
            txt_norm = re.sub(
                r"; DRILL file [^\n]+",
                "; DRILL file KiCad 10.0 date 2026-12-07T00:00:00Z",
                txt_norm,
            )
            txt_norm = re.sub(
                r"; #@! TF\.CreationDate,[^\n]+",
                "; #@! TF.CreationDate,2026-12-07T00:00:00+00:00",
                txt_norm,
            )
            if txt_norm != txt:
                rpt.write_text(txt_norm, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate board/bulkhead.kicad_pcb or check that committed bulkhead PCB files are current."
    )
    parser.add_argument("--write", action="store_true", help="write board/bulkhead.kicad_{pcb,dru,pro}")
    parser.add_argument(
        "--fab",
        action="store_true",
        help="with --write, run kicad-cli DRC and emit fabrication outputs + fit-check STL under board/fab/bulkhead/",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="check that committed bulkhead PCB files match generator output (default when --write is omitted)",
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
                print(f"wrote {len(files)} bulkhead PCB files to {args.output}")
            if args.fab:
                export_fabrication_outputs(args.output, args.fab_dir, quiet=args.quiet)
            return 0

        if stale:
            print(
                f"stale or missing: {', '.join(stale)}; run python3 scripts/bulkhead_pcb.py --write",
                file=sys.stderr,
            )
            return 1

        if not args.quiet:
            print(f"{len(files)} bulkhead PCB files are current")
        return 0
    except (BulkheadError, SexpError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
