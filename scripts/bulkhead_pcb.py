#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the TOJOIN MS4345-C 4-Layer ENIG Guarded Faraday Bulkhead PCB.

Emits ``board/bulkhead.kicad_pcb``, ``board/bulkhead.kicad_dru``, and
``board/bulkhead.kicad_pro`` deterministically using the Python standard library
only, and (with ``--fab``) runs ``kicad-cli`` to verify 0-violation DRC and
export Gerbers, Excellon drills, BOM, pick-and-place CPL, IPC-D-356A netlist,
and PCB PDF into ``board/fab/bulkhead/``.

Electro-mechanical architecture:
  * Parameterized mechanical outline (``BULKHEAD_WIDTH_MM``,
    ``BULKHEAD_HEIGHT_MM``, ``GASKET_BORDER_MM``, ``MOUNT_HOLES_MM``) so
    regenerating Gerbers after calipering the TOJOIN MS4345-C rear baffle slot
    requires editing at most three top-level constants.
  * 8.0 mm bare-ENIG Faraday gasket ring on both ``F.Cu`` (Outside) and ``B.Cu``
    (Inside) with ``F.Mask`` and ``B.Mask`` open, stitched every 2.5 mm by a
    ``CHASSIS_GND`` Faraday via fence and 8 plated M3 mounting holes.
  * 9 x Triax-Outside (``board:Triax_Bulkhead_BJ78`` on ``F.Cu``) -> 4-layer
    stitched ``GUARD_<net>`` guard cylinder (``CHASSIS_GND`` carved back >= 2.0
    mm on all 4 layers; ``F.Mask`` & ``B.Mask`` opened over the ``CENTER_<net>``
    to ``GUARD_<net>`` gap) -> 9 x Guarded-Shell vertical SMT Virgin-PTFE Gold
    SMA jacks (``Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1`` on ``B.Cu``
    Inside, shell strictly on ``GUARD_<net>``, never ``CHASSIS_GND``).
  * 7 x Back-to-back 50 ohm SMT PTFE Gold SMA pass-throughs (``CLK``, ``RO_OUT``,
    ``VPP``, ``VPROG``, ``PUMP_OUT``, ``IREF``, ``VCLAMP``; shells on
    ``CHASSIS_GND``, >= 0.80 mm HV antipad clearance) + 1 x 2-pin 0.1" safety
    lid-interlock feedthrough header (``J40``) + 4 corner SMT optical fiducials
    (``FID1``-``FID4``, asymmetric ``FID2``).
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
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_sexp import SexpError, block, find_all, parse_sexp, values  # noqa: E402

BOARD_DIR = REPO_ROOT / "board"
LIB_DIR = BOARD_DIR / "lib"
FAB_DIR = BOARD_DIR / "fab" / "bulkhead"

# ---------------------------------------------------------------------------
# Parameterized TOJOIN MS4345-C Modular Rear Bulkhead Mechanical Constants
# ---------------------------------------------------------------------------
BULKHEAD_WIDTH_MM = 220.0
BULKHEAD_HEIGHT_MM = 90.0
GASKET_BORDER_MM = 8.0
EDGE_PULLBACK_MM = 0.35

MOUNT_HOLES_MM: tuple[tuple[str, float, float], ...] = (
    ("H1", 4.35, 4.35),
    ("H2", 76.0, 4.35),
    ("H3", 144.0, 4.35),
    ("H4", BULKHEAD_WIDTH_MM - 4.35, 4.35),
    ("H5", 4.35, BULKHEAD_HEIGHT_MM - 4.35),
    ("H6", 76.0, BULKHEAD_HEIGHT_MM - 4.35),
    ("H7", 144.0, BULKHEAD_HEIGHT_MM - 4.35),
    ("H8", BULKHEAD_WIDTH_MM - 4.35, BULKHEAD_HEIGHT_MM - 4.35),
)

GUARDED_CHANNELS = ("F1", "F2", "F3", "F4", "S1", "S2", "S3", "S4", "GUARD")
COAX_CHANNELS = ("CLK", "RO_OUT", "VPP", "VPROG", "PUMP_OUT", "IREF", "VCLAMP")
HV_COAX_NETS = {"COAX_VPP", "COAX_VPROG", "COAX_PUMP_OUT"}

CORNER_FIDUCIALS: tuple[tuple[str, float, float, str], ...] = (
    ("FID1", 12.5, 11.8, "F.Cu"),
    ("FID2", BULKHEAD_WIDTH_MM - 10.5, 11.8, "F.Cu"),  # +2.0 mm asymmetric X offset
    ("FID3", 12.5, BULKHEAD_HEIGHT_MM - 11.8, "F.Cu"),
    ("FID4", BULKHEAD_WIDTH_MM - 12.5, BULKHEAD_HEIGHT_MM - 11.8, "F.Cu"),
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


def seg_dist_sq(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> float:
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    qx, qy = ax + t * dx, ay + t * dy
    return (px - qx) ** 2 + (py - qy) ** 2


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
    guarded_moats: list[tuple[float, float, float, float]],
    triax_centers: list[tuple[float, float]],
    coax_centers: list[tuple[float, float, bool]],
    ilock_pads: list[tuple[float, float]],
) -> str:
    """Build a keyhole-connected CHASSIS_GND filled zone on ``layer`` with >= 2.0 mm guarded moats."""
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

    # 1. Carve 4-layer guarded-channel isolation moats (>= 2.0 mm outside GUARD_k rings)
    for x0, y0, x1, y1 in guarded_moats:
        carve_box(x0 - 0.35, y0 - 0.35, x1 + 0.35, y1 + 0.35)

    # 2. Carve 12.80 mm NPTH triaxial mounting holes (r = 6.40 + 0.45 = 6.85 mm; Pad 3 sits at 7.90 mm!)
    for tx, ty in triax_centers:
        carve_disk(tx, ty, 6.85)

    # 3. Carve 4-layer antipads around coax center pads (cx, cy) and signal vias (cx, cy - 1.9)
    for cx, cy, is_hv in coax_centers:
        rad = 1.65 if is_hv else 1.45  # >= 0.90 mm clearance around 1.50 mm center pad and 0.70 mm via!
        carve_box(cx - rad, cy - 1.9 - rad, cx + rad, cy + rad)

    # 4. Carve 4-layer antipad around 2-pin safety lid-interlock header pads
    for px, py in ilock_pads:
        carve_disk(px, py, 1.85)

    # 5. Carve 4-layer optical fiducial contrast windows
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
    for c in COAX_CHANNELS:
        net_names.append(f"COAX_{c}")
    net_names.extend(["ILOCK_A", "ILOCK_B"])
    net_names.sort()
    net_ids = {"": 0}
    for idx, name in enumerate(net_names, start=1):
        net_ids[name] = idx

    parts: list[PlacedPart] = []
    segments: list[Segment] = []
    vias: list[Via] = []
    graphics: list[str] = []

    # 1. 8 x Plated M3 Perimeter Faraday Mounting Holes (H1-H8) tied to CHASSIS_GND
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
                description="M3 plated Faraday perimeter mounting hole tied to CHASSIS_GND",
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

    # 3. Perimeter Faraday Gasket Stitching Via Fence (every 2.5 mm along all 4 borders!)
    hole_pts = [(hx, hy) for _, hx, hy in MOUNT_HOLES_MM]

    def add_fence_via(vx: float, vy: float) -> None:
        if any(math.hypot(vx - hx, vy - hy) < 4.2 for hx, hy in hole_pts):
            return
        vias.append(Via(round(vx, 3), round(vy, 3), 0.70, 0.35, "CHASSIS_GND"))

    x_step = 2.5
    for ring_offset in (2.2, 6.4):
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

    # Bare-ENIG 8.0 mm Perimeter Faraday Gasket Solder-Mask Opening on BOTH F.Mask (Outside) & B.Mask (Inside)
    g_in = EDGE_PULLBACK_MM + GASKET_BORDER_MM  # 8.35 mm
    ep = EDGE_PULLBACK_MM
    bw, bh = BULKHEAD_WIDTH_MM, BULKHEAD_HEIGHT_MM
    gasket_rects = (
        ("top", ep, ep, bw - ep, g_in),
        ("bot", ep, bh - g_in, bw - ep, bh - ep),
        ("left", ep, g_in, g_in, bh - g_in),
        ("right", bw - g_in, g_in, bw - ep, bh - g_in),
    )
    for mlyr in ("F.Mask", "B.Mask"):
        for tag, rx0, ry0, rx1, ry1 in gasket_rects:
            graphics.append(
                f"\t(gr_rect (start {fmt(rx0)} {fmt(ry0)}) (end {fmt(rx1)} {fmt(ry1)}) "
                f'(stroke (width 0.05) (type solid)) (fill yes) (layer "{mlyr}") '
                f'(uuid "{uid(f"gr:gasket:{mlyr}:{tag}")}"))'
            )

    # 4. 9 x Triax-Outside (BJ78 on F.Cu) -> 4-Layer Stitched GUARD_k Cylinder -> Guarded-Shell SMT SMA-Inside (B.Cu)
    guarded_moats: list[tuple[float, float, float, float]] = []
    triax_centers: list[tuple[float, float]] = []
    triax_pitch = (BULKHEAD_WIDTH_MM - 52.0) / 8.0  # 21.0 mm for 220 mm width
    triax_y = 23.5
    inside_sma_y = 48.0

    for k, gnet in enumerate(GUARDED_CHANNELS):
        xk = round(26.0 + k * triax_pitch, 4)
        c_net = f"CENTER_{gnet}"
        g_net = f"GUARD_{gnet}"
        triax_centers.append((xk, triax_y))

        # Outside 3-lug Triax bulkhead feedthrough footprint (J1..J9 on F.Cu)
        j_out = f"J{1 + k}"
        parts.append(
            PlacedPart(
                ref=j_out,
                value=f"Triax_BJ78_{gnet}",
                fp_id="board:Triax_Bulkhead_BJ78",
                x=xk,
                y=triax_y,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": c_net, "2": g_net, "3": "CHASSIS_GND"},
                datasheet="https://www.belfuse.com/resources/drawings/cinchconnectivitysolutions/ccs-drw-bj77.pdf",
                description=f"Exterior 3-lug PTFE triaxial bulkhead feedthrough for {gnet} (Trompeter BJ78/BJ77 / Pomona 5218)",
                excl_pos=True,
            )
        )
        # Tie the 3 CHASSIS_GND lockwasher pads (at xk +/- 7.9, 23.5 and xk, 15.6) directly to CHASSIS_GND vias
        for lx, ly, vx_off, vy_off in (
            (xk - 7.9, triax_y, -1.8, 0.0),
            (xk + 7.9, triax_y, 1.8, 0.0),
            (xk, triax_y - 7.9, 0.0, -1.8),
        ):
            vx, vy = round(lx + vx_off, 4), round(ly + vy_off, 4)
            segments.append(Segment(lx, ly, vx, vy, 0.40, "F.Cu", "CHASSIS_GND"))
            vias.append(Via(vx, vy, 0.70, 0.35, "CHASSIS_GND"))

        # Inside Guarded-Shell vertical SMT PTFE Gold SMA jack (J10..J18 on B.Cu!)
        j_in = f"J{10 + k}"
        parts.append(
            PlacedPart(
                ref=j_in,
                value=f"SMA_GUARD_{gnet}",
                fp_id="Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1",
                x=xk,
                y=inside_sma_y,
                rot=0.0,
                side="B.Cu",
                pad_nets={"1": c_net, "2": g_net},
                datasheet="https://suddendocs.samtec.com/catalog_english/sma.pdf",
                description=f"Interior guarded-shell SMT PTFE Gold SMA jack for {gnet} (shell = {g_net}, NEVER CHASSIS_GND)",
            )
        )

        # Center signal feedthrough inside the 4-layer guard cylinder:
        # F.Cu pad (xk, 37.0) -> signal through-via (xk, 42.5) -> B.Cu SMA center pad (xk, 48.0)
        c_top_y = round(triax_y + 13.5, 4)  # 37.0
        c_via_y = 42.5
        segments.append(Segment(xk, c_top_y, xk, c_via_y, 0.25, "F.Cu", c_net))
        vias.append(Via(xk, c_via_y, 0.70, 0.35, c_net))
        segments.append(Segment(xk, c_via_y, xk, inside_sma_y, 0.25, "B.Cu", c_net))

        # 4-layer closed GUARD_<gnet> cylinder wrapping 100% around CENTER_<gnet> on F.Cu, In1.Cu, In2.Cu, B.Cu!
        g_top_y = 34.4
        g_step_y = 43.8
        g_nw_y = round(inside_sma_y - 2.575, 4)  # 45.425
        g_sw_y = round(inside_sma_y + 2.575, 4)  # 50.575
        ring_pts = [
            (round(xk - 2.80, 4), g_top_y),
            (round(xk + 2.80, 4), g_top_y),
            (round(xk + 2.80, 4), g_step_y),
            (round(xk + 2.575, 4), g_nw_y),
            (round(xk + 2.575, 4), g_sw_y),
            (round(xk - 2.575, 4), g_sw_y),
            (round(xk - 2.575, 4), g_nw_y),
            (round(xk - 2.80, 4), g_step_y),
            (round(xk - 2.80, 4), g_top_y),
        ]
        for lyr in ALL_CU_LAYERS:
            for idx_pt in range(len(ring_pts) - 1):
                ax, ay = ring_pts[idx_pt]
                bx, by = ring_pts[idx_pt + 1]
                segments.append(Segment(ax, ay, bx, by, 0.35, lyr, g_net))
                if lyr in ("F.Cu", "B.Cu"):
                    mlyr = "F.Mask" if lyr == "F.Cu" else "B.Mask"
                    graphics.append(
                        f"\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) "
                        f'(stroke (width 0.55) (type solid)) (layer "{mlyr}") '
                        f'(uuid "{uid(f"gr:gmask:{gnet}:{lyr}:{idx_pt}")}"))'
                    )

        # Bare-ENIG mask openings over CENTER_<gnet> top/bottom traces
        graphics.append(
            f"\t(gr_line (start {fmt(xk)} {fmt(c_top_y)}) (end {fmt(xk)} {fmt(c_via_y)}) "
            f'(stroke (width 0.45) (type solid)) (layer "F.Mask") (uuid "{uid(f"gr:cmask:F:{gnet}")}"))'
        )
        graphics.append(
            f"\t(gr_line (start {fmt(xk)} {fmt(c_via_y)}) (end {fmt(xk)} {fmt(inside_sma_y)}) "
            f'(stroke (width 0.45) (type solid)) (layer "B.Mask") (uuid "{uid(f"gr:cmask:B:{gnet}")}"))'
        )

        # 8 vertical stitching vias around the GUARD_<gnet> cylinder (zero via-in-SMD-pad!)
        stitch_pts = [
            (round(xk - 2.80, 4), g_top_y),
            (xk, g_top_y),
            (round(xk + 2.80, 4), g_top_y),
            (round(xk - 2.80, 4), 40.2),
            (round(xk + 2.80, 4), 40.2),
            (round(xk - 2.80, 4), g_step_y),
            (round(xk + 2.80, 4), g_step_y),
        ]
        for svx, svy in stitch_pts:
            vias.append(Via(svx, svy, 0.60, 0.30, g_net))
        bot_via_y = 52.1
        for lyr in ALL_CU_LAYERS:
            segments.append(Segment(xk, g_sw_y, xk, bot_via_y, 0.30, lyr, g_net))
        vias.append(Via(xk, bot_via_y, 0.60, 0.30, g_net))

        # Carve CHASSIS_GND back >= 2.0 mm outside the entire GUARD_<gnet> cylinder on all 4 layers!
        guarded_moats.append((round(xk - 4.95, 4), 32.2, round(xk + 4.95, 4), 54.2))

        # Identical channel silkscreen labels on Outside (F.SilkS) and Inside (B.SilkS, mirrored)
        graphics.append(
            f'\t(gr_text "{gnet}" (at {fmt(xk)} 11.2 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:F:" + gnet)}") (effects (font (size 1.1 1.1) (thickness 0.16))))'
        )
        graphics.append(
            f'\t(gr_text "{gnet}" (at {fmt(xk)} 56.2 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:lbl:B:" + gnet)}") (effects (font (size 1.0 1.0) (thickness 0.15)) (justify mirror)))'
        )

    # 5. 7 x Back-to-Back 50 ohm Coax SMA Pass-Throughs + 2-Pin Lid-Interlock Feedthrough (Row 3, Y = 69.5 mm)
    coax_y = 69.5
    coax_pitch = (BULKHEAD_WIDTH_MM - 52.0) / 7.0  # 24.0 mm for 220 mm width
    coax_centers: list[tuple[float, float, bool]] = []

    for m, cname in enumerate(COAX_CHANNELS):
        cx = round(26.0 + m * coax_pitch, 4)
        cnet = f"COAX_{cname}"
        is_hv = cnet in HV_COAX_NETS
        coax_centers.append((cx, coax_y, is_hv))

        parts.append(
            PlacedPart(
                ref=f"J{20 + m}",
                value=f"SMA_OUT_{cname}",
                fp_id="Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1",
                x=cx,
                y=coax_y,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": cnet, "2": "CHASSIS_GND"},
                datasheet="https://suddendocs.samtec.com/catalog_english/sma.pdf",
                description=f"Exterior 50 ohm SMT PTFE Gold SMA bulkhead jack for {cname}",
            )
        )
        parts.append(
            PlacedPart(
                ref=f"J{30 + m}",
                value=f"SMA_IN_{cname}",
                fp_id="Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1",
                x=cx,
                y=coax_y,
                rot=0.0,
                side="B.Cu",
                pad_nets={"1": cnet, "2": "CHASSIS_GND"},
                datasheet="https://suddendocs.samtec.com/catalog_english/sma.pdf",
                description=f"Interior 50 ohm SMT PTFE Gold SMA bulkhead jack for {cname}",
            )
        )

        # Center signal through-via just North of center pad (zero via-in-pad)
        sig_vy = round(coax_y - 1.9, 4)
        segments.append(Segment(cx, coax_y, cx, sig_vy, 0.35, "F.Cu", cnet))
        vias.append(Via(cx, sig_vy, 0.70, 0.35, cnet))
        segments.append(Segment(cx, sig_vy, cx, coax_y, 0.35, "B.Cu", cnet))

        # 4 coax return ground vias beside the 4 corner shell pads tying F.Cu & B.Cu shells together
        for sx_sign in (-1.0, 1.0):
            for sy_sign in (-1.0, 1.0):
                px = round(cx + sx_sign * 2.575, 4)
                py = round(coax_y + sy_sign * 2.575, 4)
                gvx = round(cx + sx_sign * 4.35, 4)
                gvy = py
                segments.append(Segment(px, py, gvx, gvy, 0.40, "F.Cu", "CHASSIS_GND"))
                segments.append(Segment(px, py, gvx, gvy, 0.40, "B.Cu", "CHASSIS_GND"))
                vias.append(Via(gvx, gvy, 0.70, 0.35, "CHASSIS_GND"))

        graphics.append(
            f'\t(gr_text "{cname}" (at {fmt(cx)} {fmt(coax_y + 5.8)} 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:clbl:F:" + cname)}") (effects (font (size 0.95 0.95) (thickness 0.15))))'
        )
        graphics.append(
            f'\t(gr_text "{cname}" (at {fmt(cx)} {fmt(coax_y + 5.8)} 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:clbl:B:" + cname)}") (effects (font (size 0.95 0.95) (thickness 0.15)) (justify mirror)))'
        )

    # 2-Pin Safety Lid-Interlock Feedthrough Header (J40)
    ilock_x = round(26.0 + 7 * coax_pitch, 4)
    ilock_y = round(coax_y - 1.27, 4)
    parts.append(
        PlacedPart(
            ref="J40",
            value="LID_INTERLOCK",
            fp_id="Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
            x=ilock_x,
            y=ilock_y,
            rot=0.0,
            side="F.Cu",
            pad_nets={"1": "ILOCK_A", "2": "ILOCK_B"},
            description="2-pin 2.54mm safety lid-interlock feedthrough for Keithley 2636B/2602B enclosure switch",
        )
    )
    ilock_pads = [(ilock_x, ilock_y), (ilock_x, round(ilock_y + 2.54, 4))]
    graphics.append(
        f'\t(gr_text "INTERLOCK" (at {fmt(ilock_x)} {fmt(coax_y + 5.8)} 0) (layer "F.SilkS") '
        f'(uuid "{uid("gr:ilock:F")}") (effects (font (size 0.9 0.9) (thickness 0.14))))'
    )
    graphics.append(
        f'\t(gr_text "INTERLOCK" (at {fmt(ilock_x)} {fmt(coax_y + 5.8)} 0) (layer "B.SilkS") '
        f'(uuid "{uid("gr:ilock:B")}") (effects (font (size 0.9 0.9) (thickness 0.14)) (justify mirror)))'
    )

    # Panel banners on F.SilkS (Outside) and B.SilkS (Inside) strictly inside the 8.35 mm gasket border
    cx_mid = round(BULKHEAD_WIDTH_MM / 2.0, 2)
    graphics.extend(
        [
            f'\t(gr_rect (start 0 0) (end {fmt(BULKHEAD_WIDTH_MM)} {fmt(BULKHEAD_HEIGHT_MM)}) '
            f'(stroke (width 0.15) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{uid("gr:edge")}"))',
            f'\t(gr_text "OUTSIDE FARADAY BULKHEAD (TOJOIN MS4345-C) — J1-J9: 3-LUG PTFE TRIAX (SHELL=CHASSIS)" '
            f'(at {fmt(cx_mid)} 59.5 0) (layer "F.SilkS") (uuid "{uid("gr:banner:F")}") '
            f'(effects (font (size 0.95 0.95) (thickness 0.15))))',
            f'\t(gr_text "INSIDE FARADAY BULKHEAD — J10-J18: GUARDED-SHELL PTFE SMA (SHELL=GUARD, NOT GND)" '
            f'(at {fmt(cx_mid)} 60.0 0) (layer "B.SilkS") (uuid "{uid("gr:banner:B")}") '
            f'(effects (font (size 0.95 0.95) (thickness 0.15)) (justify mirror)))',
        ]
    )

    # Keepout zones for guarded moats and optical fiducials + 4-layer CHASSIS_GND Faraday planes
    keepout_zones = []
    for k, (mx0, my0, mx1, my1) in enumerate(guarded_moats):
        gnet = GUARDED_CHANNELS[k]
        m_pts = f"(xy {fmt(mx0)} {fmt(my0)}) (xy {fmt(mx1)} {fmt(my0)}) (xy {fmt(mx1)} {fmt(my1)}) (xy {fmt(mx0)} {fmt(my1)})"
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
            f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")\n'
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
            lyr, net_ids["CHASSIS_GND"], guarded_moats, triax_centers, coax_centers, ilock_pads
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
\t(paper "A3")
\t(title_block
\t\t(title "TOJOIN MS4345-C Modular Faraday Bulkhead: 3-Lug Triax <-> Guarded-Shell PTFE SMA")
\t\t(date "2026-12-07")
\t\t(rev "A")
\t\t(company "wafer.space GF180MCU Run 3 shuttle")
\t\t(comment 1 "Generated by scripts/bulkhead_pcb.py; edit mechanical constants at top of script")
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

    hv_cond = " || ".join(f"A.NetName == '{n}'" for n in sorted(HV_COAX_NETS))
    guard_cond = " || ".join(f"A.NetName == 'GUARD_{g}'" for g in GUARDED_CHANNELS)
    dru_text = (
        "(version 1)\n\n"
        "# >= 0.50 mm IPC-2221B HV clearance on VPP, VPROG, PUMP_OUT bulkhead pass-throughs\n"
        '(rule "hv_bulkhead_20v_clearance"\n'
        f'\t(condition "({hv_cond})")\n'
        "\t(constraint clearance (min 0.50mm))\n"
        ")\n\n"
        "# >= 1.50 mm isolation moat between CHASSIS_GND and all 9 driven GUARD_<net> cylinders\n"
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
            "Refs": "J1-J9",
            "Value": "Triax_Bulkhead_BJ78",
            "Footprint": "board:Triax_Bulkhead_BJ78",
            "Qty": "9",
            "DNP": "",
            "Datasheet": "https://www.belfuse.com/resources/drawings/cinchconnectivitysolutions/ccs-drw-bj77.pdf",
            "Description": "Panel-mount 3-lug PTFE triaxial bulkhead feedthrough (Trompeter BJ78/BJ77 / Pomona 5218 / Keithley 7078-TBC)",
        },
        {
            "Refs": "J10-J18,J20-J26,J30-J36",
            "Value": "SMA_Samtec_SMA-J-P-H-ST-SM1",
            "Footprint": "Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1",
            "Qty": "23",
            "DNP": "",
            "Datasheet": "https://suddendocs.samtec.com/catalog_english/sma.pdf",
            "Description": "Vertical gull-wing SMT Virgin-PTFE Gold 50 ohm SMA female jack (9 guarded-shell inside + 7x2 back-to-back coax)",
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


def export_fabrication_outputs(board_dir: Path, fab_dir: Path, quiet: bool = False) -> None:
    kicad_cli = shutil.which("kicad-cli")
    if not kicad_cli:
        raise BulkheadError("kicad-cli not found on PATH; cannot run --fab")

    pcb_path = board_dir / "bulkhead.kicad_pcb"
    gerber_dir = fab_dir / "gerbers"
    fab_dir.mkdir(parents=True, exist_ok=True)
    gerber_dir.mkdir(parents=True, exist_ok=True)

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
        help="with --write, run kicad-cli DRC and emit fabrication outputs under board/fab/bulkhead/",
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
