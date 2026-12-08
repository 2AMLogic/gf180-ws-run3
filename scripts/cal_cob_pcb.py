#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the 14.0 x 16.0 mm Surrogate Calibration COB ("Golden Qualification Coupon").

Emits ``board/cal_cob.kicad_pcb``, ``board/cal_cob.kicad_dru``, and
``board/cal_cob.kicad_pro`` deterministically from ``docs/board/pinmap.csv``
using the Python standard library only, and (with ``--fab``) invokes
``kicad-cli`` to verify 0-violation DRC and emit JLCPCB-ready Gerbers, Excellon
drills, BOM, pick-and-place CPL, IPC-D-356A netlist, and PCB PDF under
``board/fab/cal_cob/``.

Architecture:
  * Exact wafer.space 1x1-cob 14.0 x 16.0 mm 4-layer 1.6 mm ENIG outline.
  * Bottom (``B.Cu``): ``Connector_Mezzanine:CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02``
    70-pin 0.40 mm mezzanine plug (LCSC C19089236) at (7.0, 8.0) rotated 90 deg,
    wired directly from ``docs/board/pinmap.csv`` (COB pin ``71 - n`` mates 1-to-1
    with motherboard ``J1`` pin ``n``).
  * Top (``F.Cu``): Passive precision qualification networks + 2 asymmetric SMT
    optical fiducials (``FID1``, ``FID2``):
      - Guarded fA/pA/Kelvin networks inside a 4-layer stitched bare-ENIG
        ``GUARD`` ring (no ``GND`` plane underneath, ``F.Mask`` & ``B.Mask`` open):
          * ``F1``/``S1`` (locally tied) -> ``R1`` (100 Gohm 1206 Ohmite HVC1206) -> ``GND``
            (10.0 pA @ 1.0 V, 100 fA @ 10 mV; ``GUARD`` trace under resistor body)
          * True 4-wire Kelvin bridge: ``F2`` -> ``R2`` (22 ohm) -> ``S2`` ->
            ``R3`` (1.000 kohm 0.1%) -> ``S3`` -> ``R4`` (22 ohm) -> ``F3``
          * ``F4`` -> ``R5`` (1 Gohm 0805) -> ``GND`` (1.0 nA/V antifuse signature)
          * ``S4`` intentionally OPEN inside driven ``GUARD`` ring (< 20 fA system
            open-circuit leakage floor verification)
      - HV & Supply qualification loads:
          * ``VPP`` -> ``R6`` (100 kohm 0805) -> ``GND`` (160 uA @ 16 V, >= 0.50 mm HV clearance)
          * ``VPROG`` -> ``R7`` (220 ohm 1206) -> ``GND`` (22.7 mA @ 5 V, 0.11 W)
          * ``PUMP_OUT`` -> ``R8`` (100 kohm 0603) -> ``DVDD`` (K3 relay & PUMP_MON check)
          * ``DVDD`` -> ``C1`` (1 uF 0603) + ``R9`` (3.3 kohm 0603, 1.000 mA @ 3.3 V INA228 signature)
          * ``VDD`` -> ``C2`` (1 uF 0603) decoupling
      - Digital spine self-test loopbacks:
          * ``CLK`` <-> ``R10`` (100 ohm 0603) <-> ``RO_OUT`` (25 MHz frequency counter loopback)
          * ``SPI_MOSI`` <-> ``R11`` (100 ohm 0603) <-> ``SPI_MISO`` (SPI loopback)
          * ``CS_N_AF`` <-> ``R12`` (1 kohm 0603) <-> ``READY`` (chip-select -> ready loopback)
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
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_sexp import SexpError, block  # noqa: E402
import board_netlist_check as bnc  # noqa: E402

BOARD_DIR = REPO_ROOT / "board"
LIB_DIR = BOARD_DIR / "lib"
PINMAP_FILE = REPO_ROOT / "docs/board/pinmap.csv"
UPSTREAM_SCH = REPO_ROOT / "docs/board/upstream/motherboards.kicad_sch"
FAB_DIR = BOARD_DIR / "fab" / "cal_cob"

CAL_COB_W = 14.0
CAL_COB_H = 16.0
EDGE_PULLBACK = 0.35

PLUG_FP = "Connector_Mezzanine:CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02"
PLUG_X = 7.0
PLUG_Y = 8.0
PLUG_ROT = 90.0

# Guarded keepout polygon (no GND plane on In1.Cu; bare-ENIG F.Mask/B.Mask inside)
GUARD_KEEPOUT_POLY: tuple[tuple[float, float], ...] = (
    (0.70, 0.42),
    (6.40, 0.42),
    (6.40, 4.25),
    (5.32, 4.25),
    (5.32, 10.45),
    (2.15, 10.45),
    (2.15, 7.80),
    (0.70, 7.80),
    (0.70, 2.45),
    (2.05, 2.45),
)

FIDUCIALS: tuple[tuple[str, float, float], ...] = (
    ("FID1", 12.35, 1.55),
    ("FID2", 7.30, 14.70),
)
FIDUCIAL_KEEP_RAD = 1.25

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
    side: str
    pad_nets: dict[str, str]
    datasheet: str = ""
    description: str = ""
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

    # Hide dense SMD reference texts on SilkS so compact 14x16 mm coupon has zero silk-over-pad clipping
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
    return "\n".join("\t" + line for line in raw.strip().splitlines())


def cob_plug_pad_world(cob_pin: int) -> tuple[float, float]:
    """Return exact (wx, wy) on cal_cob B.Cu for 70DP plug pin ``cob_pin`` (1..70)."""
    if 1 <= cob_pin <= 35:
        lx = -6.8 + (cob_pin - 1) * 0.4
        ly_b = -1.54
    elif 36 <= cob_pin <= 70:
        lx = 6.8 - (cob_pin - 36) * 0.4
        ly_b = 1.54
    else:
        raise CalCobError(f"invalid COB pin {cob_pin}")
    # Placed at (PLUG_X, PLUG_Y) with PLUG_ROT = 90 deg:
    # wx = cx + lx*cos(90) + ly_b*sin(90) = cx + ly_b
    # wy = cy - lx*sin(90) + ly_b*cos(90) = cy - lx
    return (round(PLUG_X + ly_b, 4), round(PLUG_Y - lx, 4))


def load_cob_pin_nets() -> dict[int, str]:
    """Map COB mezzanine pin (1..70) -> calibration coupon net name from pinmap.csv."""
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
        if net in ("F1", "S1"):
            # Local F1<->S1 Kelvin tie at the 100 Gohm standard on cal_cob
            cob_nets[cob_pin] = "F1_S1"
        elif net:
            cob_nets[cob_pin] = net
    return cob_nets


def build_in1_gnd_zone(vias: list[Via], segments: list[Segment], gnd_nid: int) -> str:
    """Build keyhole-connected In1.Cu GND reference plane excluding GUARD_KEEPOUT_POLY and fiducials."""
    step = 0.10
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
        carve_seg(ax, ay, bx, by, 0.25)

    for _fref, fx, fy in FIDUCIALS:
        carve_seg(fx, fy, fx, fy, FIDUCIAL_KEEP_RAD + 0.22)

    for v in vias:
        if v.net == "GND":
            continue
        clr = 0.58 if v.net == "VPP" else 0.28
        carve_seg(v.x, v.y, v.x, v.y, v.size / 2 + clr)

    for s in segments:
        if s.layer != "In1.Cu" or s.net == "GND":
            continue
        clr = 0.58 if s.net == "VPP" else 0.28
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
                        if 0 <= nx_ < nx and 0 <= ny_ < ny and free[nx_][ny_] and comp_id[nx_][ny_] == -1:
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

    ko_pts = " ".join(f"(xy {fmt(x)} {fmt(y)})" for x, y in GUARD_KEEPOUT_POLY)
    fid_zones = []
    for fref, fx, fy in FIDUCIALS:
        f_pts = " ".join(f"(xy {fmt(px)} {fmt(py)})" for px, py in regular_ngon(fx, fy, FIDUCIAL_KEEP_RAD, 16))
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
        f"(xy {fmt(w_ep)} {fmt(ep)}) (xy {fmt(w_ep)} {fmt(h_ep)}) "
        f"(xy {fmt(ep)} {fmt(h_ep)}) (xy {fmt(ep)} 7.95) (xy 2.00 7.95) "
        f"(xy 2.00 10.60) (xy 5.45 10.60) (xy 5.45 4.40) (xy 6.55 4.40) "
        f"(xy 6.55 {fmt(ep)})"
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
    active_qualified_nets = {
        "GND",
        "DVDD",
        "VDD",
        "GUARD",
        "F1_S1",
        "F2",
        "S2",
        "F3",
        "S3",
        "F4",
        "S4",
        "VPP",
        "VPROG",
        "PUMP_OUT",
        "CLK",
        "RO_OUT",
        "SPI_MOSI",
        "SPI_MISO",
        "CS_N_AF",
        "READY",
    }
    all_net_names = sorted(set(cob_nets.values()) | active_qualified_nets)
    net_ids = {"": 0}
    for idx, n in enumerate(all_net_names, start=1):
        net_ids[n] = idx

    parts: list[PlacedPart] = []
    segments: list[Segment] = []
    vias: list[Via] = []
    graphics: list[str] = []

    # 1. Bottom B.Cu 70-pin 0.40 mm mezzanine plug J1 (COB pin 71 - n mates with motherboard J1 pin n)
    j1_pad_nets = {str(pin): net for pin, net in sorted(cob_nets.items())}
    parts.append(
        PlacedPart(
            ref="J1",
            value="HC-PBB40C-70DP-0.4V-02",
            fp_id=PLUG_FP,
            x=PLUG_X,
            y=PLUG_Y,
            rot=PLUG_ROT,
            side="B.Cu",
            pad_nets=j1_pad_nets,
            datasheet="https://www.lcsc.com/product-detail/C19089236.html",
            description="wafer.space COB-side 70-pin 0.40mm mezzanine plug (B.Cu); pin 71-n mates with motherboard J1 pin n",
        )
    )

    # 2. Top F.Cu Asymmetric Corner Optical Fiducials (FID1, FID2)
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
                description="IPC-7351 coupon optical fiducial, 1.0mm ENIG dot, 2.0mm mask opening",
                excl_bom=True,
            )
        )

    # 3. Sector A — Guarded fA / pA / 4-Wire Kelvin Qualification Networks on F.Cu
    parts.extend(
        [
            PlacedPart(
                ref="R5",
                value="1G",
                fp_id="Resistor_SMD:R_0805_2012Metric",
                x=2.20,
                y=1.50,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "GND", "2": "F4"},
                datasheet="https://www.ohmite.com/assets/docs/res_hvc.pdf",
                description="1 Gohm 1% high-value 0805 SMD resistor (Ohmite HVC0805), 1.0 nA/V antifuse signature",
            ),
            PlacedPart(
                ref="R4",
                value="22R",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=2.65,
                y=3.55,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "S3", "2": "F3"},
                description="22 ohm 0603 series force-lead mux Ron emulator (F3 <-> S3)",
            ),
            PlacedPart(
                ref="R3",
                value="1.000k_0.1%",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=2.65,
                y=5.12,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "S3", "2": "S2"},
                description="1.000 kohm 0.1% 25ppm thin-film 0603 4-wire Kelvin reference resistor (S2 <-> S3)",
            ),
            PlacedPart(
                ref="R2",
                value="22R",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=2.65,
                y=6.68,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "F2", "2": "S2"},
                description="22 ohm 0603 series force-lead mux Ron emulator (F2 <-> S2)",
            ),
            PlacedPart(
                ref="R1",
                value="100G",
                fp_id="Resistor_SMD:R_1206_3216Metric",
                x=2.40,
                y=9.15,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "GND", "2": "F1_S1"},
                datasheet="https://www.ohmite.com/assets/docs/res_hvc.pdf",
                description="100 Gohm high-value 1206 SMD resistor (Ohmite HVC1206), 10.0 pA @ 1.0 V / 100 fA @ 10 mV",
            ),
        ]
    )

    # Low-side GND return for R5 Pad 1 (1.2875, 1.50) and R1 Pad 1 (0.9375, 9.15), strictly OUTSIDE GUARD_KEEPOUT_POLY
    segments.append(Segment(1.2875, 1.50, 0.45, 1.50, 0.16, "F.Cu", "GND"))
    segments.append(Segment(0.45, 1.50, 0.45, 9.15, 0.16, "F.Cu", "GND"))
    segments.append(Segment(0.45, 9.15, 0.9375, 9.15, 0.16, "F.Cu", "GND"))
    segments.append(Segment(0.9375, 9.15, 0.9375, 10.55, 0.20, "F.Cu", "GND"))
    vias.append(Via(0.9375, 10.55, 0.45, 0.25, "GND"))

    # Planar non-crossing guarded escapes from J1 West row (wx = 5.46) with >= 0.55 mm lane/via clearance:
    # S4 (cob 35, (5.46, 1.20)): intentionally left OPEN inside the 4-layer driven GUARD ring
    # (x = 0.95..6.25, y = 0.55..4.15, no GND plane underneath) for < 20 fA open-circuit leakage floor check.

    # F4 (cob 34, y=1.60) -> Via (4.05, 1.48) -> R5 Pad 2 (3.1125, 1.50)
    segments.append(Segment(5.46, 1.60, 4.17, 1.60, 0.14, "B.Cu", "F4"))
    segments.append(Segment(4.17, 1.60, 4.05, 1.48, 0.14, "B.Cu", "F4"))
    vias.append(Via(4.05, 1.48, 0.45, 0.25, "F4"))
    segments.append(Segment(4.05, 1.48, 3.1125, 1.50, 0.16, "F.Cu", "F4"))

    # S3 (cob 33, y=2.00) -> B.Cu (1.875, 4.335) -> F.Cu R4 Pad 1 (1.875, 3.55) & R3 Pad 1 (1.875, 5.12)
    segments.append(Segment(5.46, 2.00, 3.45, 2.00, 0.14, "B.Cu", "S3"))
    segments.append(Segment(3.45, 2.00, 3.30, 1.85, 0.14, "B.Cu", "S3"))
    segments.append(Segment(3.30, 1.85, 1.875, 1.85, 0.14, "B.Cu", "S3"))
    segments.append(Segment(1.875, 1.85, 1.875, 4.335, 0.14, "B.Cu", "S3"))
    vias.append(Via(1.875, 4.335, 0.45, 0.25, "S3"))
    segments.append(Segment(1.875, 3.55, 1.875, 5.12, 0.18, "F.Cu", "S3"))

    # F3 (cob 32, y=2.40) -> Via (2.80, 2.68) -> F.Cu R4 Pad 2 (3.425, 3.55)
    segments.append(Segment(5.46, 2.40, 3.08, 2.40, 0.14, "B.Cu", "F3"))
    segments.append(Segment(3.08, 2.40, 2.80, 2.68, 0.14, "B.Cu", "F3"))
    vias.append(Via(2.80, 2.68, 0.45, 0.25, "F3"))
    segments.append(Segment(2.80, 2.68, 3.425, 2.68, 0.16, "F.Cu", "F3"))
    segments.append(Segment(3.425, 2.68, 3.425, 3.55, 0.16, "F.Cu", "F3"))

    # S2 (cob 31, y=2.80) -> B.Cu (3.425, 5.90) -> F.Cu R3 Pad 2 (3.425, 5.12) & R2 Pad 2 (3.425, 6.68)
    segments.append(Segment(5.46, 2.80, 3.425, 2.80, 0.14, "B.Cu", "S2"))
    segments.append(Segment(3.425, 2.80, 3.425, 5.90, 0.14, "B.Cu", "S2"))
    vias.append(Via(3.425, 5.90, 0.45, 0.25, "S2"))
    segments.append(Segment(3.425, 5.12, 3.425, 6.68, 0.18, "F.Cu", "S2"))

    # F2 (cob 30, y=3.20) -> B.Cu x=4.08 -> Via (1.875, 7.45) -> F.Cu R2 Pad 1 (1.875, 6.68)
    segments.append(Segment(5.46, 3.20, 4.08, 3.20, 0.14, "B.Cu", "F2"))
    segments.append(Segment(4.08, 3.20, 4.08, 7.45, 0.14, "B.Cu", "F2"))
    segments.append(Segment(4.08, 7.45, 1.875, 7.45, 0.14, "B.Cu", "F2"))
    vias.append(Via(1.875, 7.45, 0.45, 0.25, "F2"))
    segments.append(Segment(1.875, 7.45, 1.875, 6.68, 0.16, "F.Cu", "F2"))

    # F1 (cob 29, y=3.60) + S1 (cob 28, y=4.00) tied locally -> B.Cu x=4.68 -> Via (4.68, 9.15) -> F.Cu R1 Pad 2 (3.8625, 9.15)
    segments.append(Segment(5.46, 3.60, 5.46, 4.00, 0.15, "B.Cu", "F1_S1"))
    segments.append(Segment(5.46, 4.00, 4.68, 4.00, 0.14, "B.Cu", "F1_S1"))
    segments.append(Segment(4.68, 4.00, 4.68, 9.15, 0.14, "B.Cu", "F1_S1"))
    vias.append(Via(4.68, 9.15, 0.45, 0.25, "F1_S1"))
    segments.append(Segment(4.68, 9.15, 3.8625, 9.15, 0.16, "F.Cu", "F1_S1"))

    # Continuous 4-Layer Driven GUARD Ring tied to J1 GUARD pad (cob 36, (8.54, 1.20) on B.Cu),
    # passing right between the pads of R5 (1G at X=2.20) and R1 (100G at X=2.40) on F.Cu!
    guard_f_in_ring = [
        (2.20, 0.55),
        (6.25, 0.55),
        (6.25, 4.15),
        (5.24, 4.15),
        (5.24, 10.30),
        (4.68, 10.30),
        (2.40, 10.30),
        (2.40, 7.95),
        (0.95, 7.95),
        (0.95, 2.58),
        (2.20, 2.58),
        (2.20, 0.55),
    ]
    for lyr in ("F.Cu", "In1.Cu", "In2.Cu"):
        for i in range(len(guard_f_in_ring) - 1):
            ax, ay = guard_f_in_ring[i]
            bx, by = guard_f_in_ring[i + 1]
            segments.append(Segment(ax, ay, bx, by, 0.16, lyr, "GUARD"))

    # Bare-ENIG F.Mask openings along the F.Cu GUARD ring, notched cleanly across the thin F.SilkS
    # body bars of R5 (y = 1.50 +/- 0.735) and R1 (y = 9.15 +/- 0.91) so 0 silk is clipped by mask.
    f_mask_spans = [
        (2.20, 0.55, 6.25, 0.55),
        (6.25, 0.55, 6.25, 4.15),
        (6.25, 4.15, 5.24, 4.15),
        (5.24, 4.15, 5.24, 10.30),
        (5.24, 10.30, 2.65, 10.30),
        (2.40, 8.50, 2.40, 9.80),   # bare-ENIG guard channel right between R1 (100G) pads!
        (2.10, 7.95, 0.95, 7.95),
        (0.95, 7.95, 0.95, 2.58),
        (0.95, 2.58, 1.95, 2.58),
        (2.20, 1.05, 2.20, 1.95),   # bare-ENIG guard channel right between R5 (1G) pads!
    ]
    for mi, (ax, ay, bx, by) in enumerate(f_mask_spans):
        graphics.append(
            f"\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) "
            f'(stroke (width 0.22) (type solid)) (layer "F.Mask") (uuid "{uid(f"gr:gmask:F:{mi}")}"))'
        )

    # B.Cu GUARD perimeter (runs outside S3 at (0.95, 0.55) so 0 B.Cu crossing; avoids J1 B.Cu pads at X=5.11..5.81)
    guard_b_chains = [
        [(8.54, 1.20), (8.54, 0.55), (6.25, 0.55), (2.20, 0.55), (0.95, 0.55), (0.95, 7.95), (2.40, 7.95), (2.40, 10.30), (4.68, 10.30)],
        [(6.25, 0.55), (6.25, 4.15)],
    ]
    b_idx = 0
    for chain in guard_b_chains:
        for i in range(len(chain) - 1):
            ax, ay = chain[i]
            bx, by = chain[i + 1]
            b_idx += 1
            segments.append(Segment(ax, ay, bx, by, 0.16, "B.Cu", "GUARD"))
            if max(ax, bx) <= 5.20:
                graphics.append(
                    f"\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) "
                    f'(stroke (width 0.22) (type solid)) (layer "B.Mask") (uuid "{uid(f"gr:gmask:B:{b_idx}")}"))'
                )

    for gvx, gvy in (
        (2.20, 0.55),
        (6.25, 0.55),
        (6.25, 4.15),
        (0.95, 2.58),
        (0.95, 4.335),
        (2.40, 7.95),
        (2.40, 10.30),
        (4.68, 10.30),
    ):
        vias.append(Via(gvx, gvy, 0.45, 0.25, "GUARD"))

    # 4. Sector B — South-West Digital Spine Self-Test Loopbacks on F.Cu (>= 1.62 mm courtyard pitch)
    parts.extend(
        [
            PlacedPart(
                ref="R10",
                value="100R",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=2.60,
                y=11.65,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "RO_OUT", "2": "CLK"},
                description="100 ohm 0603 clock-to-ring-oscillator loopback (CLK <-> RO_OUT)",
            ),
            PlacedPart(
                ref="R11",
                value="100R",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=2.60,
                y=13.27,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "SPI_MISO", "2": "SPI_MOSI"},
                description="100 ohm 0603 SPI full-duplex loopback (SPI_MOSI <-> SPI_MISO)",
            ),
            PlacedPart(
                ref="R12",
                value="1k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=2.60,
                y=14.89,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "CS_N_AF", "2": "READY"},
                description="1 kohm 0603 chip-select to ready loopback (CS_N_AF <-> READY)",
            ),
        ]
    )

    # CLK (cob 8, (5.46, 12.00)) -> Via (4.65, 12.05) -> R10 Pad 2 (3.375, 11.65)
    segments.append(Segment(5.46, 12.00, 4.65, 12.05, 0.15, "B.Cu", "CLK"))
    vias.append(Via(4.65, 12.05, 0.45, 0.25, "CLK"))
    segments.append(Segment(4.65, 12.05, 3.70, 12.05, 0.16, "F.Cu", "CLK"))
    segments.append(Segment(3.70, 12.05, 3.375, 11.65, 0.16, "F.Cu", "CLK"))

    # RO_OUT (cob 6, (5.46, 12.80)) -> B.Cu x=4.05 -> Via (4.05, 10.90) -> R10 Pad 1 (1.825, 11.65)
    segments.append(Segment(5.46, 12.80, 4.05, 12.80, 0.15, "B.Cu", "RO_OUT"))
    segments.append(Segment(4.05, 12.80, 4.05, 10.90, 0.15, "B.Cu", "RO_OUT"))
    vias.append(Via(4.05, 10.90, 0.45, 0.25, "RO_OUT"))
    segments.append(Segment(4.05, 10.90, 1.825, 10.90, 0.16, "F.Cu", "RO_OUT"))
    segments.append(Segment(1.825, 10.90, 1.825, 11.65, 0.16, "F.Cu", "RO_OUT"))

    # READY (cob 5, (5.46, 13.20)) -> Via (4.65, 13.42) -> In2.Cu -> Via (4.15, 14.95) -> R12 Pad 2 (3.375, 14.89)
    segments.append(Segment(5.46, 13.20, 4.87, 13.20, 0.15, "B.Cu", "READY"))
    segments.append(Segment(4.87, 13.20, 4.65, 13.42, 0.15, "B.Cu", "READY"))
    vias.append(Via(4.65, 13.42, 0.45, 0.25, "READY"))
    segments.append(Segment(4.65, 13.42, 4.65, 14.95, 0.16, "In2.Cu", "READY"))
    segments.append(Segment(4.65, 14.95, 4.15, 14.95, 0.16, "In2.Cu", "READY"))
    vias.append(Via(4.15, 14.95, 0.45, 0.25, "READY"))
    segments.append(Segment(4.15, 14.95, 3.375, 14.89, 0.16, "F.Cu", "READY"))

    # SPI_MOSI (cob 3, (5.46, 14.00)) -> Via (4.05, 13.85) -> R11 Pad 2 (3.375, 13.27)
    segments.append(Segment(5.46, 14.00, 4.30, 14.00, 0.15, "B.Cu", "SPI_MOSI"))
    segments.append(Segment(4.30, 14.00, 4.05, 13.85, 0.15, "B.Cu", "SPI_MOSI"))
    vias.append(Via(4.05, 13.85, 0.45, 0.25, "SPI_MOSI"))
    segments.append(Segment(4.05, 13.85, 4.05, 13.27, 0.16, "F.Cu", "SPI_MOSI"))
    segments.append(Segment(4.05, 13.27, 3.375, 13.27, 0.16, "F.Cu", "SPI_MOSI"))

    # SPI_MISO (cob 2, (5.46, 14.40)) -> B.Cu y=14.10 -> Via (0.95, 14.10) -> R11 Pad 1 (1.825, 13.27)
    segments.append(Segment(5.46, 14.40, 3.35, 14.40, 0.15, "B.Cu", "SPI_MISO"))
    segments.append(Segment(3.35, 14.40, 3.05, 14.10, 0.15, "B.Cu", "SPI_MISO"))
    segments.append(Segment(3.05, 14.10, 0.95, 14.10, 0.15, "B.Cu", "SPI_MISO"))
    vias.append(Via(0.95, 14.10, 0.45, 0.25, "SPI_MISO"))
    segments.append(Segment(0.95, 14.10, 0.95, 13.27, 0.16, "F.Cu", "SPI_MISO"))
    segments.append(Segment(0.95, 13.27, 1.825, 13.27, 0.16, "F.Cu", "SPI_MISO"))

    # CS_N_AF (cob 1, (5.46, 14.80)) -> B.Cu y=15.42 -> Via (0.95, 15.42) -> R12 Pad 1 (1.825, 14.89)
    segments.append(Segment(5.46, 14.80, 4.95, 14.80, 0.15, "B.Cu", "CS_N_AF"))
    segments.append(Segment(4.95, 14.80, 4.65, 15.42, 0.15, "B.Cu", "CS_N_AF"))
    segments.append(Segment(4.65, 15.42, 0.95, 15.42, 0.15, "B.Cu", "CS_N_AF"))
    vias.append(Via(0.95, 15.42, 0.45, 0.25, "CS_N_AF"))
    segments.append(Segment(0.95, 15.42, 0.95, 14.89, 0.16, "F.Cu", "CS_N_AF"))
    segments.append(Segment(0.95, 14.89, 1.825, 14.89, 0.16, "F.Cu", "CS_N_AF"))

    # 5. Sector C — East HV & Supply Qualification Loads on F.Cu (non-overlapping courtyards)
    parts.extend(
        [
            PlacedPart(
                ref="C2",
                value="1u",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=11.30,
                y=3.90,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VDD", "2": "GND"},
                description="1 uF 0603 core supply decoupling capacitor (VDD <-> GND)",
            ),
            PlacedPart(
                ref="C1",
                value="1u",
                fp_id="Capacitor_SMD:C_0603_1608Metric",
                x=11.30,
                y=5.55,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "DVDD", "2": "GND"},
                description="1 uF 0603 I/O supply decoupling capacitor (DVDD <-> GND)",
            ),
            PlacedPart(
                ref="R8",
                value="100k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=11.30,
                y=7.20,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "PUMP_OUT", "2": "DVDD"},
                description="100 kohm 0603 PUMP_OUT pull-up to DVDD for K3 relay and PUMP_MON verification",
            ),
            PlacedPart(
                ref="R7",
                value="220R",
                fp_id="Resistor_SMD:R_1206_3216Metric",
                x=11.05,
                y=9.25,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VPROG", "2": "GND"},
                description="220 ohm 0.25W 1206 eFuse program pulse load (22.7 mA @ 5 V, 0.11 W)",
            ),
            PlacedPart(
                ref="R6",
                value="100k",
                fp_id="Resistor_SMD:R_0805_2012Metric",
                x=11.30,
                y=11.55,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "VPP", "2": "GND"},
                description="100 kohm 0805 antifuse HV program load (160 uA @ 16 V, 2.56 mW)",
            ),
            PlacedPart(
                ref="R9",
                value="3.3k",
                fp_id="Resistor_SMD:R_0603_1608Metric",
                x=11.30,
                y=13.40,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "DVDD", "2": "GND"},
                description="3.3 kohm 0.1% 0603 quiescent supply signature load (1.000 mA @ 3.300 V for INA228)",
            ),
        ]
    )

    # GND vias for all 6 J1 shared GND pads (cob 25, 18, 10, 45, 53, 61) with >= 0.70 mm clearance from DVDD/VDD vias
    segments.append(Segment(5.46, 5.20, 5.95, 5.20, 0.18, "B.Cu", "GND"))
    segments.append(Segment(5.95, 5.20, 6.30, 5.05, 0.18, "B.Cu", "GND"))
    vias.append(Via(6.30, 5.05, 0.45, 0.25, "GND"))
    segments.append(Segment(8.54, 4.80, 8.05, 4.80, 0.18, "B.Cu", "GND"))
    segments.append(Segment(8.05, 4.80, 7.75, 4.95, 0.18, "B.Cu", "GND"))
    vias.append(Via(7.75, 4.95, 0.45, 0.25, "GND"))
    segments.append(Segment(5.46, 8.00, 5.95, 8.00, 0.18, "B.Cu", "GND"))
    segments.append(Segment(5.95, 8.00, 6.30, 8.12, 0.18, "B.Cu", "GND"))
    segments.append(Segment(6.30, 8.12, 7.80, 8.00, 0.18, "B.Cu", "GND"))
    segments.append(Segment(7.80, 8.00, 8.54, 8.00, 0.18, "B.Cu", "GND"))
    vias.append(Via(6.30, 8.12, 0.45, 0.25, "GND"))
    segments.append(Segment(5.46, 11.20, 6.45, 11.10, 0.18, "B.Cu", "GND"))
    segments.append(Segment(6.45, 11.10, 7.70, 11.10, 0.18, "B.Cu", "GND"))
    segments.append(Segment(7.70, 11.10, 8.05, 11.20, 0.18, "B.Cu", "GND"))
    segments.append(Segment(8.05, 11.20, 8.54, 11.20, 0.18, "B.Cu", "GND"))
    vias.append(Via(7.70, 11.10, 0.45, 0.25, "GND"))

    # East F.Cu component GND pads -> East GND vias at X = 13.38 (outside R7 1206 Pad 2 edge 13.075, edge clearance >= 0.395)
    for pad_x, pad_y in (
        (12.075, 3.90),   # C2:2
        (12.075, 5.55),   # C1:2
        (12.5125, 9.25),  # R7:2
        (12.2125, 11.55), # R6:2
        (12.075, 13.40),  # R9:2
    ):
        segments.append(Segment(pad_x, pad_y, 13.38, pad_y, 0.22, "F.Cu", "GND"))
        vias.append(Via(13.38, pad_y, 0.45, 0.25, "GND"))

    # VDD: J1 cob 11 (5.46, 10.80) & cob 46 (8.54, 5.20) -> In2.Cu U-loop South of DVDD spine -> C2 Pad 1 (10.525, 3.90)
    segments.append(Segment(5.46, 10.80, 5.95, 10.80, 0.18, "B.Cu", "VDD"))
    segments.append(Segment(5.95, 10.80, 6.32, 10.42, 0.18, "B.Cu", "VDD"))
    vias.append(Via(6.32, 10.42, 0.45, 0.25, "VDD"))
    segments.append(Segment(8.54, 5.20, 9.40, 5.20, 0.18, "B.Cu", "VDD"))
    vias.append(Via(9.40, 5.20, 0.45, 0.25, "VDD"))
    segments.append(Segment(6.32, 10.42, 6.32, 13.00, 0.20, "In2.Cu", "VDD"))
    segments.append(Segment(6.32, 13.00, 8.85, 13.00, 0.20, "In2.Cu", "VDD"))
    segments.append(Segment(8.85, 13.00, 8.85, 5.20, 0.20, "In2.Cu", "VDD"))
    segments.append(Segment(8.85, 5.20, 9.40, 5.20, 0.20, "In2.Cu", "VDD"))
    segments.append(Segment(9.40, 5.20, 9.40, 3.90, 0.22, "F.Cu", "VDD"))
    segments.append(Segment(9.40, 3.90, 10.525, 3.90, 0.22, "F.Cu", "VDD"))

    # DVDD: all 6 J1 DVDD pins (cob 24, 19, 9 on West; cob 44, 54, 62 on East) + C1:1 + R8:2 + R9:1
    segments.append(Segment(8.54, 4.40, 7.95, 4.40, 0.18, "B.Cu", "DVDD"))
    segments.append(Segment(7.95, 4.40, 7.05, 4.28, 0.18, "B.Cu", "DVDD"))
    vias.append(Via(7.05, 4.28, 0.45, 0.25, "DVDD"))
    segments.append(Segment(5.46, 5.60, 5.95, 5.60, 0.18, "B.Cu", "DVDD"))
    segments.append(Segment(5.95, 5.60, 7.05, 5.80, 0.18, "B.Cu", "DVDD"))
    vias.append(Via(7.05, 5.80, 0.45, 0.25, "DVDD"))
    segments.append(Segment(5.46, 7.60, 5.95, 7.60, 0.18, "B.Cu", "DVDD"))
    segments.append(Segment(5.95, 7.60, 7.05, 7.38, 0.18, "B.Cu", "DVDD"))
    vias.append(Via(7.05, 7.38, 0.45, 0.25, "DVDD"))
    segments.append(Segment(8.54, 8.40, 8.05, 8.40, 0.18, "B.Cu", "DVDD"))
    segments.append(Segment(8.05, 8.40, 7.25, 8.70, 0.18, "B.Cu", "DVDD"))
    vias.append(Via(7.25, 8.70, 0.45, 0.25, "DVDD"))
    segments.append(Segment(5.46, 11.60, 5.95, 11.60, 0.18, "B.Cu", "DVDD"))
    segments.append(Segment(5.95, 11.60, 6.45, 11.88, 0.18, "B.Cu", "DVDD"))
    segments.append(Segment(6.45, 11.88, 7.65, 11.88, 0.18, "B.Cu", "DVDD"))
    segments.append(Segment(7.65, 11.88, 8.05, 11.60, 0.18, "B.Cu", "DVDD"))
    segments.append(Segment(8.05, 11.60, 8.54, 11.60, 0.18, "B.Cu", "DVDD"))
    vias.append(Via(7.05, 11.88, 0.45, 0.25, "DVDD"))

    # Connect DVDD spine on In2.Cu down X = 7.05..7.25 (stopping at Y = 12.45, strictly inside VDD U-loop!)
    segments.append(Segment(7.05, 4.28, 7.05, 7.38, 0.22, "In2.Cu", "DVDD"))
    segments.append(Segment(7.05, 7.38, 7.25, 8.70, 0.22, "In2.Cu", "DVDD"))
    segments.append(Segment(7.25, 8.70, 7.05, 10.40, 0.22, "In2.Cu", "DVDD"))
    segments.append(Segment(7.05, 10.40, 7.05, 12.45, 0.22, "In2.Cu", "DVDD"))
    # Tie R8 Pad 2 (12.075, 7.20) -> C1 Pad 1 (10.525, 5.55) -> Via DVDD (7.05, 5.80) cleanly on F.Cu!
    segments.append(Segment(12.075, 7.20, 12.075, 6.38, 0.20, "F.Cu", "DVDD"))
    segments.append(Segment(12.075, 6.38, 10.525, 6.38, 0.20, "F.Cu", "DVDD"))
    segments.append(Segment(10.525, 6.38, 10.525, 5.55, 0.20, "F.Cu", "DVDD"))
    segments.append(Segment(10.525, 5.55, 9.95, 5.80, 0.22, "F.Cu", "DVDD"))
    segments.append(Segment(9.95, 5.80, 7.05, 5.80, 0.22, "F.Cu", "DVDD"))
    # Tie R9 Pad 1 (10.525, 13.40) on F.Cu across to Via DVDD (7.05, 12.45) (zero In2.Cu crossing with VDD!)
    vias.append(Via(7.05, 12.45, 0.45, 0.25, "DVDD"))
    segments.append(Segment(10.525, 13.40, 9.55, 13.40, 0.22, "F.Cu", "DVDD"))
    segments.append(Segment(9.55, 13.40, 9.10, 12.45, 0.22, "F.Cu", "DVDD"))
    segments.append(Segment(9.10, 12.45, 7.05, 12.45, 0.22, "F.Cu", "DVDD"))

    # PUMP_OUT: J1 cob 51 (8.54, 7.20) -> Via (9.55, 7.05) -> F.Cu R8 Pad 1 (10.525, 7.20)
    segments.append(Segment(8.54, 7.20, 9.10, 7.20, 0.16, "B.Cu", "PUMP_OUT"))
    segments.append(Segment(9.10, 7.20, 9.55, 7.05, 0.16, "B.Cu", "PUMP_OUT"))
    vias.append(Via(9.55, 7.05, 0.45, 0.25, "PUMP_OUT"))
    segments.append(Segment(9.55, 7.05, 10.525, 7.20, 0.18, "F.Cu", "PUMP_OUT"))

    # VPROG: J1 cob 52 (8.54, 7.60) -> Via (9.55, 7.95) -> F.Cu R7 Pad 1 (9.5875, 9.25)
    segments.append(Segment(8.54, 7.60, 9.10, 7.60, 0.16, "B.Cu", "VPROG"))
    segments.append(Segment(9.10, 7.60, 9.55, 7.95, 0.18, "B.Cu", "VPROG"))
    vias.append(Via(9.55, 7.95, 0.45, 0.25, "VPROG"))
    segments.append(Segment(9.55, 7.95, 9.5875, 9.25, 0.25, "F.Cu", "VPROG"))

    # VPP (HV >= 0.45 mm clearance outside J1!): J1 cob 60 (8.54, 10.80) -> Via (9.75, 10.80) -> F.Cu R6 Pad 1 (10.3875, 11.55)
    segments.append(Segment(8.54, 10.80, 9.75, 10.80, 0.16, "B.Cu", "VPP"))
    vias.append(Via(9.75, 10.80, 0.45, 0.25, "VPP"))
    segments.append(Segment(9.75, 10.80, 10.3875, 10.80, 0.22, "F.Cu", "VPP"))
    segments.append(Segment(10.3875, 10.80, 10.3875, 11.55, 0.22, "F.Cu", "VPP"))

    # Board outline & clean silkscreen identification on solid center F.Mask spine
    graphics.extend(
        [
            f'\t(gr_rect (start 0 0) (end {fmt(CAL_COB_W)} {fmt(CAL_COB_H)}) '
            f'(stroke (width 0.15) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{uid("gr:edge")}"))',
            f'\t(gr_text "CAL-COB RUN3" (at 7.55 8.8 90) (layer "F.SilkS") '
            f'(uuid "{uid("gr:title")}") (effects (font (size 0.85 0.85) (thickness 0.15))))',
        ]
    )

    zones_sexp = build_in1_gnd_zone(vias, segments, net_ids["GND"])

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
\t\t(title "Surrogate Calibration COB (Golden Qualification Coupon, 14x16 mm)")
\t\t(date "2026-12-07")
\t\t(rev "A")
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
        "# IPC-2221B >= 20 V clearance on VPP outside the fixed 0.40 mm pitch J1 mezzanine plug\n"
        '(rule "cal_cob_vpp_hv_clearance"\n'
        "\t(condition \"A.NetName == 'VPP' && !(B.Type == 'Pad' && B.Parent.Reference == 'J1')\")\n"
        "\t(constraint clearance (min 0.45mm))\n"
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
            "Description": "HCTL 70-pin 0.40mm pitch COB-side mezzanine plug (mounted on B.Cu)",
        },
        {
            "Refs": "R1",
            "Value": "100G",
            "Footprint": "Resistor_SMD:R_1206_3216Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.ohmite.com/assets/docs/res_hvc.pdf",
            "Description": "Ohmite HVC1206 100 Gohm high-value precision resistor (F1/S1 -> GND: 10 pA @ 1 V, 100 fA @ 10 mV)",
        },
        {
            "Refs": "R2,R4",
            "Value": "22R",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "2",
            "DNP": "",
            "Datasheet": "",
            "Description": "22 ohm 1% 0603 force-lead CMOS mux Ron emulators on 4-wire Kelvin bridge",
        },
        {
            "Refs": "R3",
            "Value": "1.000k_0.1%",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "1.000 kohm 0.1% 25ppm thin-film 0603 4-wire Kelvin reference resistor (S2 <-> S3)",
        },
        {
            "Refs": "R5",
            "Value": "1G",
            "Footprint": "Resistor_SMD:R_0805_2012Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.ohmite.com/assets/docs/res_hvc.pdf",
            "Description": "Ohmite HVC0805 1 Gohm high-value precision resistor (F4 -> GND: 1.0 nA/V antifuse signature)",
        },
        {
            "Refs": "R6",
            "Value": "100k",
            "Footprint": "Resistor_SMD:R_0805_2012Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "100 kohm 0805 HV program load on VPP (160 uA @ 16 V)",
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
            "Description": "3.3 kohm 0.1% 0603 quiescent die-supply signature load (1.000 mA @ 3.300 V)",
        },
        {
            "Refs": "R10,R11",
            "Value": "100R",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "2",
            "DNP": "",
            "Datasheet": "",
            "Description": "100 ohm 0603 digital loopbacks (CLK <-> RO_OUT, SPI_MOSI <-> SPI_MISO)",
        },
        {
            "Refs": "R12",
            "Value": "1k",
            "Footprint": "Resistor_SMD:R_0603_1608Metric",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "1 kohm 0603 digital loopback (CS_N_AF <-> READY)",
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
    ]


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
        description="Generate board/cal_cob.kicad_pcb or check that committed calibration COB files are current."
    )
    parser.add_argument("--write", action="store_true", help="write board/cal_cob.kicad_{pcb,dru,pro}")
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
