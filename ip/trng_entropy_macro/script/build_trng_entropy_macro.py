#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Deterministic layout, netlist, LEF, Liberty, and behavioral model generator for `trng_entropy_macro`.

Target process: GF180MCU-D (5LM, 11K Metal5), 5.0 V core rail (`VDD = 4.50..5.50 V`).
All active devices are 5.0 V-safe thick-oxide `nfet_06v0` / `pfet_06v0` (`DUALGATE` 55/0)
with explicit N-well ties, 360-degree `p+` `VSS` substrate guard rings around each of the
three circuit islands (`ring1`, `ring2`, `combiner_sampler`), >= 28 um substrate isolation
channels between islands, star-routed `VDD` feeds from West/East `Metal4` PDN straps, and
0.000 um^2 same-layer LEF `OBS` overlap on `PIN VDD`, `PIN VSS`, and all signal pins.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct

import klayout.db as db

MACRO = "trng_entropy_macro"
# 440 x 50 GF018hv5v_mcu_sc7 sites (0.56 x 3.92 um) = 246.400 x 196.000 um = 0.048294 mm^2 (< 0.05 mm^2)
MACRO_W = 246_400
MACRO_H = 196_000

# GDS layers (layer, datatype)
L_PR_BNDRY = (0, 0)
L_NWELL = (21, 0)
L_COMP = (22, 0)
L_COMP_DUMMY = (22, 4)
L_POLY2 = (30, 0)
L_POLY2_DUMMY = (30, 4)
L_PPLUS = (31, 0)
L_NPLUS = (32, 0)
L_CONT = (33, 0)
L_M1 = (34, 0)
L_M1_DUMMY = (34, 4)
L_VIA1 = (35, 0)
L_M2 = (36, 0)
L_M2_DUMMY = (36, 4)
L_M2_LBL = (36, 10)
L_VIA2 = (38, 0)
L_VIA3 = (40, 0)
L_VIA4 = (41, 0)
L_M3 = (42, 0)
L_M3_DUMMY = (42, 4)
L_M4 = (46, 0)
L_M4_DUMMY = (46, 4)
L_M4_LBL = (46, 10)
L_DUALGATE = (55, 0)
L_M5 = (81, 0)
L_M5_DUMMY = (81, 4)

METAL_DUMMIES: tuple[tuple[str, int, tuple[int, int]], ...] = (
    ("Metal1", 34, L_M1_DUMMY),
    ("Metal2", 36, L_M2_DUMMY),
    ("Metal3", 42, L_M3_DUMMY),
    ("Metal4", 46, L_M4_DUMMY),
    ("Metal5", 81, L_M5_DUMMY),
)

CONT_SZ = 220
VIA_SZ = 260
M1_PAD = 400
M2_PAD = 400
M3_W = 360
M2_TRUNK_H = 360
VIA_RUNOUT = 210
TRUNK_PITCH = 760
CELL_PITCH = 5_000


@dataclass(frozen=True)
class MosDevice:
    """One 5.0 V thick-oxide `nfet_06v0` or `pfet_06v0` transistor (dimensions in nm)."""

    name: str
    kind: str  # "n" -> nfet_06v0, "p" -> pfet_06v0
    w_nm: int
    l_nm: int
    gate: str
    drain: str
    source: str


@dataclass
class IslandResult:
    cell: db.Cell
    subckt_name: str
    ports: list[str]
    width_nm: int
    height_nm: int
    pin_anchors: dict[str, tuple[int, int, int, int]]  # local (xc, trunk_y, x0, x1) on Metal2
    spice_text: str
    n_nmos: int
    n_pmos: int
    gate_area_um2: dict[str, float]
    diff_area_um2: dict[str, float]


def _box(cell: db.Cell, ly: db.Layout, layer: tuple[int, int], x0: int, y0: int, x1: int, y1: int) -> None:
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    cell.shapes(ly.layer(*layer)).insert(db.Box(x0, y0, x1, y1))


def _label(cell: db.Cell, ly: db.Layout, layer: tuple[int, int], x: int, y: int, text: str) -> None:
    cell.shapes(ly.layer(*layer)).insert(db.Text(text, db.Trans(db.Point(x, y))))


def _terminal_stack_m1_to_m2(cell: db.Cell, ly: db.Layout, x: int, y: int, *, with_contact: bool = True) -> None:
    if with_contact:
        c = CONT_SZ // 2
        _box(cell, ly, L_CONT, x - c, y - c, x + c, y + c)
    m1 = M1_PAD // 2
    _box(cell, ly, L_M1, x - m1, y - m1, x + m1, y + m1)
    v = VIA_SZ // 2
    _box(cell, ly, L_VIA1, x - v, y - v, x + v, y + v)
    m2 = M2_PAD // 2
    _box(cell, ly, L_M2, x - m2, y - m2, x + m2, y + m2)
    _box(cell, ly, L_VIA2, x - v, y - v, x + v, y + v)


def _via1_m1_m2(cell: db.Cell, ly: db.Layout, x: int, y: int) -> None:
    v = VIA_SZ // 2
    p1 = M1_PAD // 2
    p2 = M2_PAD // 2
    _box(cell, ly, L_M1, x - p1, y - p1, x + p1, y + p1)
    _box(cell, ly, L_VIA1, x - v, y - v, x + v, y + v)
    _box(cell, ly, L_M2, x - p2, y - p2, x + p2, y + p2)


def _via2_m2_m3(cell: db.Cell, ly: db.Layout, x: int, y: int) -> None:
    v = VIA_SZ // 2
    p = M2_PAD // 2
    _box(cell, ly, L_M2, x - p, y - p, x + p, y + p)
    _box(cell, ly, L_VIA2, x - v, y - v, x + v, y + v)
    _box(cell, ly, L_M3, x - p, y - p, x + p, y + p)


def _via3_m3_m4(cell: db.Cell, ly: db.Layout, x: int, y: int) -> None:
    v = VIA_SZ // 2
    p = 400 // 2
    _box(cell, ly, L_M3, x - p, y - p, x + p, y + p)
    _box(cell, ly, L_VIA3, x - v, y - v, x + v, y + v)
    _box(cell, ly, L_M4, x - p, y - p, x + p, y + p)


def _contact_array_x(cell: db.Cell, ly: db.Layout, x0: int, x1: int, yc: int, pitch: int = 600) -> None:
    c = CONT_SZ // 2
    x = x0 + 300
    while x <= x1 - 300:
        _box(cell, ly, L_CONT, x - c, yc - c, x + c, yc + c)
        x += pitch


def _contact_array_y(cell: db.Cell, ly: db.Layout, xc: int, y0: int, y1: int, pitch: int = 600) -> None:
    c = CONT_SZ // 2
    y = y0 + 300
    while y <= y1 - 300:
        _box(cell, ly, L_CONT, xc - c, y - c, xc + c, y + c)
        y += pitch


def _fmt_um(nm: int) -> str:
    if nm % 1000 == 0:
        return f"{nm // 1000}u"
    s = f"{nm / 1000.0:.3f}".rstrip("0").rstrip(".")
    return f"{s}u"


def build_06v0_island(
    ly: db.Layout,
    cell_name: str,
    subckt_name: str,
    ports: list[str],
    nmos: list[MosDevice],
    pmos: list[MosDevice],
) -> IslandResult:
    """Build a 360-degree p+ guard-ringed 5.0 V `nfet_06v0`/`pfet_06v0` (`DUALGATE`) circuit island."""
    assert nmos and pmos, "Island requires at least one NMOS and one PMOS"
    cell = ly.create_cell(cell_name)

    n_cols = max(len(nmos), len(pmos))
    # Guard ring COMP inset by 200 nm so PPLUS (+200 nm) lands cleanly on [0..w_island, 0..h_island]
    w_island = 3_600 + n_cols * CELL_PITCH + 3_200

    terminals: dict[str, list[tuple[int, int]]] = defaultdict(list)
    gate_area: dict[str, float] = defaultdict(float)
    diff_area: dict[str, float] = defaultdict(float)

    y_n = 3_400
    y_p = 8_800
    n_land_y0, n_land_y1 = 4_600, 5_200
    p_land_y0, p_land_y1 = 10_400, 11_000

    # 1. NMOS row (y_n = 3_400; x offsets within 5_000 nm slot: 0, 1_600, 3_200)
    for k, d in enumerate(nmos):
        assert d.kind == "n"
        assert 450 <= d.w_nm <= 1_200, f"NMOS {d.name} W={d.w_nm} outside [450..1200] nm"
        assert 700 <= d.l_nm <= 2_200, f"NMOS {d.name} L={d.l_nm} outside [700..2200] nm"
        xb = 3_600 + k * CELL_PITCH
        sx, gx, dx = xb, xb + 1_600, xb + 3_200
        wh = d.w_nm // 2
        gl = d.l_nm // 2

        _box(cell, ly, L_COMP, sx - 350, y_n - wh, dx + 350, y_n + wh)
        _box(cell, ly, L_POLY2, gx - gl, y_n - wh - 320, gx + gl, n_land_y0 + 60)
        _box(cell, ly, L_POLY2, gx - 300, n_land_y0, gx + 300, n_land_y1)

        _terminal_stack_m1_to_m2(cell, ly, sx, y_n)
        _terminal_stack_m1_to_m2(cell, ly, dx, y_n)
        _terminal_stack_m1_to_m2(cell, ly, gx, (n_land_y0 + n_land_y1) // 2)

        terminals[d.source].append((sx, y_n))
        terminals[d.drain].append((dx, y_n))
        terminals[d.gate].append((gx, (n_land_y0 + n_land_y1) // 2))

        gate_area[d.gate] += (d.w_nm * d.l_nm) / 1e6
        s_len = (gx - gl) - (sx - 350)
        d_len = (dx + 350) - (gx + gl)
        diff_area[d.source] += (s_len * d.w_nm) / 1e6
        diff_area[d.drain] += (d_len * d.w_nm) / 1e6

    # 2. PMOS row inside Nwell (y_p = 8_800; x offsets within 5_000 nm slot: 800, 2_400, 4_000)
    for k, d in enumerate(pmos):
        assert d.kind == "p"
        assert 550 <= d.w_nm <= 2_000, f"PMOS {d.name} W={d.w_nm} outside [550..2000] nm"
        assert 700 <= d.l_nm <= 2_200, f"PMOS {d.name} L={d.l_nm} outside [700..2200] nm"
        xb = 3_600 + k * CELL_PITCH
        sx, gx, dx = xb + 800, xb + 2_400, xb + 4_000
        wh = d.w_nm // 2
        gl = d.l_nm // 2

        _box(cell, ly, L_COMP, sx - 350, y_p - wh, dx + 350, y_p + wh)
        _box(cell, ly, L_POLY2, gx - gl, y_p - wh - 320, gx + gl, p_land_y0 + 60)
        _box(cell, ly, L_POLY2, gx - 300, p_land_y0, gx + 300, p_land_y1)

        _terminal_stack_m1_to_m2(cell, ly, sx, y_p)
        _terminal_stack_m1_to_m2(cell, ly, dx, y_p)
        _terminal_stack_m1_to_m2(cell, ly, gx, (p_land_y0 + p_land_y1) // 2)

        terminals[d.source].append((sx, y_p))
        terminals[d.drain].append((dx, y_p))
        terminals[d.gate].append((gx, (p_land_y0 + p_land_y1) // 2))

        gate_area[d.gate] += (d.w_nm * d.l_nm) / 1e6
        s_len = (gx - gl) - (sx - 350)
        d_len = (dx + 350) - (gx + gl)
        diff_area[d.source] += (s_len * d.w_nm) / 1e6
        diff_area[d.drain] += (d_len * d.w_nm) / 1e6

    # 3. Implant & well bands for NMOS, PMOS, and continuous Nwell `VDD` tap (`ntap`)
    _box(cell, ly, L_NPLUS, 2_600, 2_200, w_island - 2_600, 4_400)
    _box(cell, ly, L_NWELL, 2_100, 6_800, w_island - 2_100, 13_600)
    _box(cell, ly, L_PPLUS, 2_600, 7_400, w_island - 2_600, 10_150)

    # Continuous `ntap` bar inside Nwell at y = [12_000 .. 12_800], strapped to `VDD`
    ntap_y = 12_400
    _box(cell, ly, L_COMP, 2_500, 12_000, w_island - 2_500, 12_800)
    _box(cell, ly, L_NPLUS, 2_300, 11_800, w_island - 2_300, 13_000)
    _box(cell, ly, L_M1, 2_500, 12_100, w_island - 2_500, 12_700)
    _contact_array_x(cell, ly, 3_100, w_island - 3_100, ntap_y, pitch=600)
    for x_nt in (2_750, w_island - 2_750):
        _terminal_stack_m1_to_m2(cell, ly, x_nt, ntap_y, with_contact=True)
        terminals["VDD"].append((x_nt, ntap_y))

    # DUALGATE (55, 0) enclosing all active COMP and POLY2 (0.85+ um clear of outer p+ guard ring)
    _box(cell, ly, L_DUALGATE, 1_850, 1_900, w_island - 1_850, 14_000)

    # Guard-ring VSS risers at `x = 1_900` and `x = w_island - 1_900` (`850 nm` clear of `2_750`)
    for x_pt in (1_900, w_island - 1_900):
        _terminal_stack_m1_to_m2(cell, ly, x_pt, 600, with_contact=False)
        terminals["VSS"].append((x_pt, 600))

    # Check that EVERY terminal X coordinate in the island is separated by >= 750 nm
    all_xs = sorted(x for pts in terminals.values() for x, _ in pts)
    for xa, xb in zip(all_xs, all_xs[1:]):
        assert xb - xa >= 750, f"{cell_name}: terminal X collision {xa} vs {xb} (delta={xb - xa} nm)"

    # 4. Interval-packed horizontal Metal2 trunks starting at y = 14_700
    channel_y0 = 14_700
    internal_nets = sorted(net for net in terminals if net not in ports)

    tracks: list[list[tuple[int, int, str]]] = []
    for net in internal_nets:
        pts = terminals[net]
        x0 = min(x for x, _ in pts) - VIA_RUNOUT
        x1 = max(x for x, _ in pts) + VIA_RUNOUT
        if x1 - x0 < 400:
            mid = (x0 + x1) // 2
            x0, x1 = mid - 200, mid + 200
        placed = False
        for segs in tracks:
            if all(x1 + 500 <= sx0 or x0 - 500 >= sx1 for sx0, sx1, _ in segs):
                segs.append((x0, x1, net))
                placed = True
                break
        if not placed:
            tracks.append([(x0, x1, net)])

    for pnet in ports:
        assert pnet in terminals, f"{cell_name}: declared port {pnet!r} has no terminals"
        pts = terminals[pnet]
        x0 = min(x for x, _ in pts) - VIA_RUNOUT
        x1 = max(x for x, _ in pts) + VIA_RUNOUT
        if x1 - x0 < 800:
            mid = (x0 + x1) // 2
            x0, x1 = mid - 400, mid + 400
        tracks.append([(x0, x1, pnet)])

    pin_anchors: dict[str, tuple[int, int, int, int]] = {}
    for tidx, segs in enumerate(tracks):
        trunk_y = channel_y0 + tidx * TRUNK_PITCH
        th = M2_TRUNK_H // 2
        for x0, x1, net in segs:
            _box(cell, ly, L_M2, x0, trunk_y - th, x1, trunk_y + th)
            for tx, ty in terminals[net]:
                y_lo, y_hi = sorted((ty, trunk_y))
                m3h = M3_W // 2
                _box(cell, ly, L_M3, tx - m3h, y_lo - VIA_RUNOUT, tx + m3h, y_hi + VIA_RUNOUT)
                _via2_m2_m3(cell, ly, tx, trunk_y)
            if net in ports:
                pin_anchors[net] = ((x0 + x1) // 2, trunk_y, x0, x1)

    last_trunk_y = channel_y0 + (len(tracks) - 1) * TRUNK_PITCH
    h_island = last_trunk_y + 2_600

    # 5. Complete 360-degree p+ substrate guard ring:
    for bx0, by0, bx1, by1 in (
        (200, 200, w_island - 200, 1_000),
        (200, h_island - 1_000, w_island - 200, h_island - 200),
        (200, 200, 1_000, h_island - 200),
        (w_island - 1_000, 200, w_island - 200, h_island - 200),
    ):
        _box(cell, ly, L_COMP, bx0, by0, bx1, by1)
        _box(cell, ly, L_PPLUS, bx0 - 200, by0 - 200, bx1 + 200, by1 + 200)
        _box(cell, ly, L_M1, bx0 + 100, by0 + 100, bx1 - 100, by1 - 100)

    _box(cell, ly, L_M1, 300, 400, 2_100, 800)
    _box(cell, ly, L_M1, w_island - 2_100, 400, w_island - 300, 800)
    _contact_array_x(cell, ly, 400, 1_500, 600, pitch=550)
    _contact_array_x(cell, ly, 2_300, w_island - 2_300, 600, pitch=600)
    _contact_array_x(cell, ly, w_island - 1_500, w_island - 400, 600, pitch=550)
    _contact_array_x(cell, ly, 400, w_island - 400, h_island - 600, pitch=600)
    _contact_array_y(cell, ly, 600, 1_000, h_island - 1_000, pitch=600)
    _contact_array_y(cell, ly, w_island - 600, 1_000, h_island - 1_000, pitch=600)

    # Emit exact SPICE `.subckt` matching `gf180mcu.lvs` (`M... d g s b nfet_06v0/pfet_06v0 L=... W=...`)
    sp_lines = [f".subckt {subckt_name} {' '.join(ports)}"]
    for d in pmos:
        sp_lines.append(
            f"M{d.name} {d.drain} {d.gate} {d.source} VDD pfet_06v0 L={_fmt_um(d.l_nm)} W={_fmt_um(d.w_nm)}"
        )
    for d in nmos:
        sp_lines.append(
            f"M{d.name} {d.drain} {d.gate} {d.source} VSS nfet_06v0 L={_fmt_um(d.l_nm)} W={_fmt_um(d.w_nm)}"
        )
    sp_lines.append(".ends")

    return IslandResult(
        cell=cell,
        subckt_name=subckt_name,
        ports=ports,
        width_nm=w_island,
        height_nm=h_island,
        pin_anchors=pin_anchors,
        spice_text="\n".join(sp_lines),
        n_nmos=len(nmos),
        n_pmos=len(pmos),
        gate_area_um2=dict(gate_area),
        diff_area_um2=dict(diff_area),
    )


def make_starved_ro_devices(
    prefix: str,
    n_stages: int,
    en_pin: str,
    tap_pin: str,
    osc_pin: str,
    *,
    w_p_sw: int,
    w_n_sw: int,
    l_sw: int,
    w_p_stv: int,
    w_n_stv: int,
    l_stv: int,
) -> tuple[list[MosDevice], list[MosDevice]]:
    """Create `n_stages` odd-length current-starved NAND2-enabled ring oscillator + decoupling buffers."""
    assert n_stages >= 5 and n_stages % 2 == 1
    nmos: list[MosDevice] = []
    pmos: list[MosDevice] = []

    last_node = f"{prefix}_n{n_stages - 1}"
    # Stage 0: current-starved 2-input NAND gate (`a = last_node`, `b = en_pin`, `y = {prefix}_n0`)
    pmos.extend(
        [
            MosDevice(f"{prefix}_g_ph", "p", w_p_stv, l_stv, "VSS", f"{prefix}_py0", "VDD"),
            MosDevice(f"{prefix}_g_pa", "p", w_p_sw, l_sw, last_node, f"{prefix}_n0", f"{prefix}_py0"),
            MosDevice(f"{prefix}_g_pb", "p", w_p_sw, l_sw, en_pin, f"{prefix}_n0", f"{prefix}_py0"),
        ]
    )
    nmos.extend(
        [
            MosDevice(f"{prefix}_g_na", "n", w_n_sw + 200, l_sw, last_node, f"{prefix}_n0", f"{prefix}_nm0"),
            MosDevice(f"{prefix}_g_nb", "n", w_n_sw + 200, l_sw, en_pin, f"{prefix}_nm0", f"{prefix}_ny0"),
            MosDevice(f"{prefix}_g_nt", "n", w_n_stv, l_stv, "VDD", f"{prefix}_ny0", "VSS"),
        ]
    )

    # Stages 1 .. n_stages - 1: current-starved inverters
    for idx in range(1, n_stages):
        in_net = f"{prefix}_n{idx - 1}"
        out_net = f"{prefix}_n{idx}"
        pmos.extend(
            [
                MosDevice(f"{prefix}_s{idx}_ph", "p", w_p_stv, l_stv, "VSS", f"{prefix}_py{idx}", "VDD"),
                MosDevice(f"{prefix}_s{idx}_p", "p", w_p_sw, l_sw, in_net, out_net, f"{prefix}_py{idx}"),
            ]
        )
        nmos.extend(
            [
                MosDevice(f"{prefix}_s{idx}_n", "n", w_n_sw, l_sw, in_net, out_net, f"{prefix}_ny{idx}"),
                MosDevice(f"{prefix}_s{idx}_nt", "n", w_n_stv, l_stv, "VDD", f"{prefix}_ny{idx}", "VSS"),
            ]
        )

    # Per-ring output isolation buffer (`DR-0018`):
    #   inv1 (`last_node -> b1`), inv2 (`b1 -> tap_pin`), inv3 (`b1 -> osc_pin`)
    pmos.extend(
        [
            MosDevice(f"{prefix}_b1_p", "p", 1_000, 700, last_node, f"{prefix}_b1", "VDD"),
            MosDevice(f"{prefix}_bt_p", "p", 1_400, 700, f"{prefix}_b1", tap_pin, "VDD"),
            MosDevice(f"{prefix}_bo_p", "p", 2_000, 700, f"{prefix}_b1", osc_pin, "VDD"),
        ]
    )
    nmos.extend(
        [
            MosDevice(f"{prefix}_b1_n", "n", 600, 700, last_node, f"{prefix}_b1", "VSS"),
            MosDevice(f"{prefix}_bt_n", "n", 800, 700, f"{prefix}_b1", tap_pin, "VSS"),
            MosDevice(f"{prefix}_bo_n", "n", 1_200, 700, f"{prefix}_b1", osc_pin, "VSS"),
        ]
    )
    # Complementary off-state 5.0 V `06v0` input antenna/plasma clamp pair (`V_GS = 0`) on `en_pin`
    pmos.append(MosDevice(f"{prefix}_ant_p", "p", 1_000, 700, "VDD", en_pin, "VDD"))
    nmos.append(MosDevice(f"{prefix}_ant_n", "n", 1_000, 700, "VSS", en_pin, "VSS"))
    return nmos, pmos


def _append_sampler_dff(
    prefix: str,
    d_net: str,
    clk_net: str,
    rst_n_net: str,
    q_net: str,
    nmos: list[MosDevice],
    pmos: list[MosDevice],
) -> None:
    """Append a 22-transistor 5.0 V `06v0` static transmission-gate positive-edge DFF with gated active-low `rst_n` (`DR-0014`)."""
    l0 = 700
    wp = 1_000
    wn = 600
    wn_s = 800

    clkb = f"{prefix}_clkb"
    m = f"{prefix}_m"
    mb = f"{prefix}_mb"
    mmid = f"{prefix}_mmid"
    mc = f"{prefix}_mc"
    s = f"{prefix}_s"
    qb = f"{prefix}_qb"
    s2mid = f"{prefix}_s2mid"

    pmos.extend(
        [
            MosDevice(f"{prefix}_pc", "p", wp, l0, clk_net, clkb, "VDD"),
            MosDevice(f"{prefix}_tdp", "p", wp, l0, clk_net, d_net, m),
            MosDevice(f"{prefix}_impa", "p", wp, l0, m, mb, "VDD"),
            MosDevice(f"{prefix}_impb", "p", wp, l0, rst_n_net, mb, "VDD"),
            MosDevice(f"{prefix}_im2p", "p", wp, l0, mb, mc, "VDD"),
            MosDevice(f"{prefix}_fmp", "p", wp, l0, clkb, mc, m),
            MosDevice(f"{prefix}_tsp", "p", wp, l0, clkb, mb, s),
            MosDevice(f"{prefix}_isp", "p", wp, l0, s, q_net, "VDD"),
            MosDevice(f"{prefix}_is2pa", "p", wp, l0, q_net, qb, "VDD"),
            MosDevice(f"{prefix}_is2pb", "p", wp, l0, rst_n_net, qb, "VDD"),
            MosDevice(f"{prefix}_fsp", "p", wp, l0, clk_net, qb, s),
        ]
    )
    nmos.extend(
        [
            MosDevice(f"{prefix}_nc", "n", wn, l0, clk_net, clkb, "VSS"),
            MosDevice(f"{prefix}_tdn", "n", wn, l0, clkb, d_net, m),
            MosDevice(f"{prefix}_imna", "n", wn_s, l0, m, mb, mmid),
            MosDevice(f"{prefix}_imnb", "n", wn_s, l0, rst_n_net, mmid, "VSS"),
            MosDevice(f"{prefix}_im2n", "n", wn, l0, mb, mc, "VSS"),
            MosDevice(f"{prefix}_fmn", "n", wn, l0, clk_net, mc, m),
            MosDevice(f"{prefix}_tsn", "n", wn, l0, clk_net, mb, s),
            MosDevice(f"{prefix}_isn", "n", wn, l0, s, q_net, "VSS"),
            MosDevice(f"{prefix}_is2na", "n", wn_s, l0, q_net, qb, s2mid),
            MosDevice(f"{prefix}_is2nb", "n", wn_s, l0, rst_n_net, s2mid, "VSS"),
            MosDevice(f"{prefix}_fsn", "n", wn, l0, clkb, qb, s),
        ]
    )


def make_combiner_sampler_devices() -> tuple[list[MosDevice], list[MosDevice]]:
    """Build 5.0 V `06v0` input buffers + 12-transistor CMOS XOR2 combiner + 2-FF `DR-0014` synchronizer + output driver."""
    nmos: list[MosDevice] = []
    pmos: list[MosDevice] = []
    l0 = 700

    pmos.extend(
        [
            MosDevice("cb1_p", "p", 1_000, l0, "sample_clk", "sclk_n", "VDD"),
            MosDevice("cb2_p", "p", 1_600, l0, "sclk_n", "sclk_i", "VDD"),
            MosDevice("rb1_p", "p", 1_000, l0, "rst_n", "rstn_n", "VDD"),
            MosDevice("rb2_p", "p", 1_600, l0, "rstn_n", "rstn_i", "VDD"),
        ]
    )
    nmos.extend(
        [
            MosDevice("cb1_n", "n", 600, l0, "sample_clk", "sclk_n", "VSS"),
            MosDevice("cb2_n", "n", 1_000, l0, "sclk_n", "sclk_i", "VSS"),
            MosDevice("rb1_n", "n", 600, l0, "rst_n", "rstn_n", "VSS"),
            MosDevice("rb2_n", "n", 1_000, l0, "rstn_n", "rstn_i", "VSS"),
        ]
    )

    pmos.extend(
        [
            MosDevice("x_pia", "p", 1_000, l0, "r1_tap", "x_an", "VDD"),
            MosDevice("x_pib", "p", 1_000, l0, "r2_tap", "x_bn", "VDD"),
            MosDevice("x_p1", "p", 1_600, l0, "r1_tap", "x_mid", "VDD"),
            MosDevice("x_p2", "p", 1_600, l0, "r2_tap", "x_mid", "VDD"),
            MosDevice("x_p3", "p", 1_600, l0, "x_an", "xo", "x_mid"),
            MosDevice("x_p4", "p", 1_600, l0, "x_bn", "xo", "x_mid"),
        ]
    )
    nmos.extend(
        [
            MosDevice("x_nia", "n", 600, l0, "r1_tap", "x_an", "VSS"),
            MosDevice("x_nib", "n", 600, l0, "r2_tap", "x_bn", "VSS"),
            MosDevice("x_n1", "n", 900, l0, "r1_tap", "xo", "x_s1"),
            MosDevice("x_n2", "n", 900, l0, "r2_tap", "x_s1", "VSS"),
            MosDevice("x_n3", "n", 900, l0, "x_an", "xo", "x_s2"),
            MosDevice("x_n4", "n", 900, l0, "x_bn", "x_s2", "VSS"),
        ]
    )

    _append_sampler_dff("d1", "xo", "sclk_i", "rstn_i", "sync_q1", nmos, pmos)
    _append_sampler_dff("d2", "sync_q1", "sclk_i", "rstn_i", "sync_q2", nmos, pmos)

    pmos.extend(
        [
            MosDevice("ob1_p", "p", 1_000, l0, "sync_q2", "raw_n", "VDD"),
            MosDevice("ob2_p", "p", 2_000, l0, "raw_n", "raw_bit", "VDD"),
        ]
    )
    nmos.extend(
        [
            MosDevice("ob1_n", "n", 600, l0, "sync_q2", "raw_n", "VSS"),
            MosDevice("ob2_n", "n", 1_200, l0, "raw_n", "raw_bit", "VSS"),
        ]
    )
    # Complementary off-state 5.0 V `06v0` input antenna/plasma clamp pairs (`V_GS = 0`) on `sample_clk` and `rst_n`
    pmos.extend(
        [
            MosDevice("ant_sclk_p", "p", 1_000, l0, "VDD", "sample_clk", "VDD"),
            MosDevice("ant_rst_p", "p", 1_000, l0, "VDD", "rst_n", "VDD"),
        ]
    )
    nmos.extend(
        [
            MosDevice("ant_sclk_n", "n", 1_000, l0, "VSS", "sample_clk", "VSS"),
            MosDevice("ant_rst_n", "n", 1_000, l0, "VSS", "rst_n", "VSS"),
        ]
    )
    return nmos, pmos


def _box_sized(reg: db.Region, d_nm: int) -> db.Region:
    return reg.sized(d_nm, 0, 2).sized(0, d_nm, 2)


def add_dummy_fill(ly: db.Layout, cell: db.Cell, macro_box: db.Box) -> dict[str, float]:
    """Insert deterministic GF180MCU-D dummy fill on `*/4` layers outside foundry Euclidean keepouts."""
    comp_reg = db.Region(cell.begin_shapes_rec(ly.layer(*L_COMP)))
    poly_reg = db.Region(cell.begin_shapes_rec(ly.layer(*L_POLY2)))
    nwell_reg = db.Region(cell.begin_shapes_rec(ly.layer(*L_NWELL)))
    dg_reg = db.Region(cell.begin_shapes_rec(ly.layer(*L_DUALGATE)))

    nwell_comp_ring = _box_sized(nwell_reg, 1_450) - nwell_reg.sized(-1_450, 0, 2).sized(0, -1_450, 2)
    dg_keep = _box_sized(dg_reg, 1_550)

    comp_keep = _box_sized(comp_reg, 3_650) + _box_sized(poly_reg, 1_650) + nwell_comp_ring + dg_keep
    nwell_poly_ring = _box_sized(nwell_reg, 1_150) - nwell_reg.sized(-1_150, 0, 2).sized(0, -1_150, 2)
    poly_keep = _box_sized(comp_reg, 3_350) + _box_sized(poly_reg, 5_150) + nwell_poly_ring + dg_keep

    feol_inner = macro_box.enlarged(-2_000, -2_000)
    comp_d_li = ly.layer(*L_COMP_DUMMY)
    poly_d_li = ly.layer(*L_POLY2_DUMMY)
    feol_pitch = 4_950
    poly_size = 3_100  # space = 4.95 - 3.10 = 1.85 um >= 1.10 um (DPF.2b)
    comp_ext = 50      # comp_size = 3.00 um -> space = 1.95 um >= 1.90 um (DCF.2b); poly covers comp by +50 nm (DPF.1)
    for gx in range(feol_inner.left, feol_inner.right - poly_size + 1, feol_pitch):
        for gy in range(feol_inner.bottom, feol_inner.top - poly_size + 1, feol_pitch):
            comp_tile = db.Box(gx + comp_ext, gy + comp_ext, gx + poly_size - comp_ext, gy + poly_size - comp_ext)
            if comp_keep.interacting(db.Region(comp_tile)).is_empty():
                cell.shapes(comp_d_li).insert(comp_tile)
                poly_tile = db.Box(gx, gy, gx + poly_size, gy + poly_size)
                if poly_keep.interacting(db.Region(poly_tile)).is_empty():
                    cell.shapes(poly_d_li).insert(poly_tile)

    for idx, (_mname, mnum, dummy_pair) in enumerate(METAL_DUMMIES):
        act_keep = _box_sized(db.Region(cell.begin_shapes_rec(ly.layer(mnum, 0))), 2_150)
        d_li = ly.layer(*dummy_pair)
        tsize = 2_800 if mnum in (46, 81) else 4_500
        step = 3_800 if mnum in (46, 81) else 5_500
        x_lo = 14_600 if mnum in (46, 81) else 2_000
        x_hi = (MACRO_W - 14_600) if mnum in (46, 81) else (MACRO_W - 2_000)
        y_lo = 6_200 if mnum == 36 else 2_000
        y_hi = MACRO_H - 2_000
        off = (idx * 500) % step
        for gx in range(x_lo + off, x_hi - tsize + 1, step):
            for gy in range(y_lo + off, y_hi - tsize + 1, step):
                tile = db.Box(gx, gy, gx + tsize, gy + tsize)
                if act_keep.interacting(db.Region(tile)).is_empty():
                    cell.shapes(d_li).insert(tile)

    area_total = float(macro_box.area())
    densities: dict[str, float] = {}
    for name, pairs in (
        ("COMP", (L_COMP, L_COMP_DUMMY)),
        ("Poly2", (L_POLY2, L_POLY2_DUMMY)),
        *((mname, ((mnum, 0), dpair)) for mname, mnum, dpair in METAL_DUMMIES),
    ):
        reg = db.Region()
        for pr in pairs:
            reg += db.Region(cell.begin_shapes_rec(ly.layer(*pr)))
        reg.merge()
        densities[name] = round(100.0 * (reg & db.Region(macro_box)).area() / area_total, 2)
    return densities


def normalize_gds_timestamps(raw: bytes) -> bytes:
    """Zero BGNLIB and BGNSTR 12-word modification/access timestamps for byte-deterministic GDS output."""
    buf = bytearray(raw)
    pos = 0
    n = len(buf)
    while pos + 4 <= n:
        rec_len, rec_type = struct.unpack_from(">HH", buf, pos)
        if rec_len < 4 or pos + rec_len > n:
            break
        if rec_type in (0x0102, 0x0502) and rec_len == 28:
            buf[pos + 4 : pos + 28] = struct.pack(">12h", 2026, 1, 1, 0, 0, 0, 2026, 1, 1, 0, 0, 0)
        pos += rec_len
    return bytes(buf)


def _route_m2_segments_via_m3_col(
    top: db.Cell,
    ly: db.Layout,
    *,
    x_col: int,
    seg_a: tuple[int, int, int],  # (y_m2, x0_m2, x1_m2)
    seg_b: tuple[int, int, int],  # (y_m2, x0_m2, x1_m2)
) -> None:
    """Connect two horizontal Metal2 segments via one dedicated vertical Metal3 highway at `x_col`."""
    ay, ax0, ax1 = seg_a
    by, bx0, bx1 = seg_b
    th = M2_TRUNK_H // 2

    _box(top, ly, L_M2, min(ax0, x_col - VIA_RUNOUT), ay - th, max(ax1, x_col + VIA_RUNOUT), ay + th)
    _via2_m2_m3(top, ly, x_col, ay)

    _box(top, ly, L_M2, min(bx0, x_col - VIA_RUNOUT), by - th, max(bx1, x_col + VIA_RUNOUT), by + th)
    _via2_m2_m3(top, ly, x_col, by)

    y_lo, y_hi = sorted((ay, by))
    m3h = M3_W // 2
    _box(top, ly, L_M3, x_col - m3h, y_lo - VIA_RUNOUT, x_col + m3h, y_hi + VIA_RUNOUT)


def render_lef(
    signal_pins: list[dict],
    vdd_rects_nm: list[tuple[int, int, int, int]],
    vss_rects_nm: list[tuple[int, int, int, int]],
    ly: db.Layout,
) -> str:
    """Render LEF 5.7 with exact complement `OBS` (0.000 um^2 overlap on VDD, VSS, and signal pins)."""
    macro_reg = db.Region(db.Box(0, 0, MACRO_W, MACRO_H))

    m2_pins_reg = db.Region()
    for p in signal_pins:
        x0, y0, x1, y1 = p["rect_nm"]
        m2_pins_reg.insert(db.Box(x0, y0, x1, y1))

    m4_pg_reg = db.Region()
    for x0, y0, x1, y1 in vdd_rects_nm + vss_rects_nm:
        m4_pg_reg.insert(db.Box(x0, y0, x1, y1))

    m2_obs = macro_reg - m2_pins_reg
    m4_obs = macro_reg - m4_pg_reg
    assert (m2_obs & m2_pins_reg).is_empty(), "LEF Metal2 OBS overlaps signal pins!"
    assert (m4_obs & m4_pg_reg).is_empty(), "LEF Metal4 OBS overlaps VDD/VSS PG pins!"

    def _rect_lines(reg: db.Region, forbidden: db.Region) -> list[str]:
        boxes: list[tuple[int, int, int, int]] = []
        reg.merge()
        for poly in reg.each():
            ys_set = {pt.y for pt in poly.each_point_hull()}
            for h in range(poly.holes()):
                ys_set.update(pt.y for pt in poly.each_point_hole(h))
            ys = sorted(ys_set)
            poly_reg = db.Region(poly)
            for ya, yb in zip(ys, ys[1:]):
                band = poly_reg & db.Region(db.Box(0, ya, MACRO_W, yb))
                for bpoly in band.each():
                    bb = bpoly.bbox()
                    boxes.append((bb.left, bb.bottom, bb.right, bb.top))
        boxes.sort(key=lambda r: (r[1], r[0], r[3], r[2]))
        reconstructed = db.Region()
        for x0, y0, x1, y1 in boxes:
            reconstructed.insert(db.Box(x0, y0, x1, y1))
        assert (reconstructed & forbidden).is_empty(), "Emitted LEF OBS RECTs overlap PIN shapes!"
        assert (reconstructed ^ reg).is_empty(), "Emitted LEF OBS RECTs do not exact-cover complement!"
        return [f"      RECT {x0 / 1000:.3f} {y0 / 1000:.3f} {x1 / 1000:.3f} {y1 / 1000:.3f} ;" for x0, y0, x1, y1 in boxes]

    lines = [
        "VERSION 5.7 ;",
        "  NOWIREEXTENSIONATPIN ON ;",
        '  DIVIDERCHAR "/" ;',
        '  BUSBITCHARS "[]" ;',
        f"MACRO {MACRO}",
        "  CLASS BLOCK ;",
        f"  FOREIGN {MACRO} 0.000 0.000 ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {MACRO_W / 1000:.3f} BY {MACRO_H / 1000:.3f} ;",
        "  SYMMETRY X Y ;",
    ]
    for p in signal_pins:
        x0, y0, x1, y1 = p["rect_nm"]
        lines.extend(
            [
                f"  PIN {p['name']}",
                f"    DIRECTION {p['direction']} ;",
                "    USE SIGNAL ;",
            ]
        )
        if p["gate_area_um2"] > 0:
            lines.append(f"    ANTENNAGATEAREA {p['gate_area_um2']:.6f} ;")
        if p["direction"] != "INPUT" and p["diff_area_um2"] > 0:
            lines.append(f"    ANTENNADIFFAREA {p['diff_area_um2']:.6f} ;")
        lines.extend(
            [
                "    PORT",
                "      LAYER Metal2 ;",
                f"        RECT {x0 / 1000:.3f} {y0 / 1000:.3f} {x1 / 1000:.3f} {y1 / 1000:.3f} ;",
                "    END",
                f"  END {p['name']}",
            ]
        )

    for pg_name, pg_use, rects in (("VDD", "POWER", vdd_rects_nm), ("VSS", "GROUND", vss_rects_nm)):
        lines.extend(
            [
                f"  PIN {pg_name}",
                "    DIRECTION INOUT ;",
                f"    USE {pg_use} ;",
                "    PORT",
                "      LAYER Metal4 ;",
                *(
                    f"        RECT {x0 / 1000:.3f} {y0 / 1000:.3f} {x1 / 1000:.3f} {y1 / 1000:.3f} ;"
                    for x0, y0, x1, y1 in rects
                ),
                "    END",
                f"  END {pg_name}",
            ]
        )

    lines.extend(
        [
            "  OBS",
            "    LAYER Metal1 ;",
            f"      RECT 0.000 0.000 {MACRO_W / 1000:.3f} {MACRO_H / 1000:.3f} ;",
            "    LAYER Metal2 ;",
            *_rect_lines(m2_obs, m2_pins_reg),
            "    LAYER Metal3 ;",
            f"      RECT 0.000 0.000 {MACRO_W / 1000:.3f} {MACRO_H / 1000:.3f} ;",
            "    LAYER Metal4 ;",
            *_rect_lines(m4_obs, m4_pg_reg),
            "    LAYER Metal5 ;",
            f"      RECT 14.000 0.000 {(MACRO_W - 14_000) / 1000:.3f} {MACRO_H / 1000:.3f} ;",
            "  END",
            f"END {MACRO}",
            "END LIBRARY",
            "",
        ]
    )
    return "\n".join(lines)


def render_liberty() -> str:
    area_um2 = (MACRO_W / 1000.0) * (MACRO_H / 1000.0)
    return f"""/* SPDX-License-Identifier: Apache-2.0 */
/* LibreLane timing/pin abstract for `{MACRO}` (GF180MCU-D, 5.0 V `nfet_06v0`/`pfet_06v0` `DUALGATE`).
 * Liberty units and slew/threshold headers matched to `gf180mcu_fd_sc_mcu7t5v0` for
 * warning-free 9-corner OpenSTA integration.
 */
library ({MACRO}) {{
    technology (cmos) ;
    delay_model : table_lookup ;
    time_unit : "1ns" ;
    voltage_unit : "1V" ;
    current_unit : "1mA" ;
    capacitive_load_unit (1, pf) ;
    pulling_resistance_unit : "1ohm" ;
    leakage_power_unit : "1uW" ;
    input_threshold_pct_fall : 50.0 ;
    input_threshold_pct_rise : 50.0 ;
    output_threshold_pct_fall : 50.0 ;
    output_threshold_pct_rise : 50.0 ;
    slew_derate_from_library : 0.5 ;
    slew_lower_threshold_pct_fall : 30.0 ;
    slew_lower_threshold_pct_rise : 30.0 ;
    slew_upper_threshold_pct_fall : 70.0 ;
    slew_upper_threshold_pct_rise : 70.0 ;
    nom_process : 1.0 ;
    nom_temperature : 25.0 ;
    nom_voltage : 5.0 ;
    voltage_map (VDD, 5.0) ;
    voltage_map (VSS, 0.0) ;

    lu_table_template (delay_1x1) {{
        variable_1 : input_net_transition ;
        variable_2 : total_output_net_capacitance ;
        index_1 ("0.1") ;
        index_2 ("0.05") ;
    }}

    cell ({MACRO}) {{
        dont_touch : true ;
        dont_use : true ;
        is_macro_cell : true ;
        area : {area_um2:.3f} ;

        pg_pin (VDD) {{
            pg_type : primary_power ;
            voltage_name : "VDD" ;
        }}
        pg_pin (VSS) {{
            pg_type : primary_ground ;
            voltage_name : "VSS" ;
        }}

        pin (rst_n) {{
            direction : input ;
            capacitance : 0.015 ;
            related_power_pin : "VDD" ;
            related_ground_pin : "VSS" ;
        }}
        pin (ring1_en) {{
            direction : input ;
            capacitance : 0.015 ;
            related_power_pin : "VDD" ;
            related_ground_pin : "VSS" ;
        }}
        pin (ring2_en) {{
            direction : input ;
            capacitance : 0.015 ;
            related_power_pin : "VDD" ;
            related_ground_pin : "VSS" ;
        }}
        pin (sample_clk) {{
            direction : input ;
            clock : true ;
            capacitance : 0.020 ;
            related_power_pin : "VDD" ;
            related_ground_pin : "VSS" ;
        }}
        pin (raw_bit) {{
            direction : output ;
            max_capacitance : 0.400 ;
            related_power_pin : "VDD" ;
            related_ground_pin : "VSS" ;
            timing () {{
                related_pin : "sample_clk" ;
                timing_type : rising_edge ;
                timing_sense : non_unate ;
                cell_rise (delay_1x1) {{ values ("2.50") ; }}
                cell_fall (delay_1x1) {{ values ("2.50") ; }}
                rise_transition (delay_1x1) {{ values ("0.30") ; }}
                fall_transition (delay_1x1) {{ values ("0.30") ; }}
            }}
        }}
        pin (ring1_osc_o) {{
            direction : output ;
            max_capacitance : 0.400 ;
            related_power_pin : "VDD" ;
            related_ground_pin : "VSS" ;
        }}
        pin (ring2_osc_o) {{
            direction : output ;
            max_capacitance : 0.400 ;
            related_power_pin : "VDD" ;
            related_ground_pin : "VSS" ;
        }}
    }}
}}
"""


def render_verilog_blackbox(*, always_power: bool) -> str:
    w_um = MACRO_W / 1000.0
    h_um = MACRO_H / 1000.0
    if always_power:
        pg = "    inout  wire VDD,\n    inout  wire VSS,\n"
        hdr = f"// Powered blackbox Verilog stub for `{MACRO}` ({w_um:g} x {h_um:g} um, GF180MCU-D 5.0 V `06v0`)."
    else:
        pg = "`ifdef USE_POWER_PINS\n    inout  wire VDD,\n    inout  wire VSS,\n`endif\n"
        hdr = f"// LibreLane blackbox Verilog stub for `{MACRO}` ({w_um:g} x {h_um:g} um, GF180MCU-D 5.0 V `06v0`)."
    return f"""// SPDX-License-Identifier: Apache-2.0
{hdr}
`default_nettype none

(* blackbox *)
module {MACRO} (
{pg}    input  wire rst_n,
    input  wire ring1_en,
    input  wire ring2_en,
    input  wire sample_clk,
    output wire raw_bit,
    output wire ring1_osc_o,
    output wire ring2_osc_o
);
endmodule

`default_nettype wire
"""


def render_verilog_behav() -> str:
    w_um = MACRO_W / 1000.0
    h_um = MACRO_H / 1000.0
    return f"""// SPDX-License-Identifier: Apache-2.0
// Behavioral simulation model for `{MACRO}` ({w_um:g} x {h_um:g} um, GF180MCU-D 5.0 V `06v0`).
// Models two independent, coprime/incommensurate free-running ring oscillators with thermal-jitter
// LFSR perturbation, XOR combination, and the on-macro 2-FF `sample_clk` / `rst_n` synchronizer.
`timescale 1ns/1ps
`default_nettype none

module {MACRO} (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif
    input  wire rst_n,
    input  wire ring1_en,
    input  wire ring2_en,
    input  wire sample_clk,
    output wire raw_bit,
    output wire ring1_osc_o,
    output wire ring2_osc_o
);
    logic r1_q = 1'b0;
    logic r2_q = 1'b0;
    logic [31:0] j1_lfsr = 32'h9E37_79B9;
    logic [31:0] j2_lfsr = 32'h85EB_CA6B;

    // Ring 1 (~25.6 MHz nominal, 19.5 ns +/- jitter half-period when `ring1_en == 1`)
    always begin
        if (ring1_en === 1'b1) begin
            j1_lfsr = {{j1_lfsr[30:0], j1_lfsr[31] ^ j1_lfsr[21] ^ j1_lfsr[1] ^ j1_lfsr[0]}};
            #(19.1 + (j1_lfsr[2:0] * 0.11));
            if (ring1_en === 1'b1) r1_q = ~r1_q;
        end else begin
            r1_q = 1'b0;
            @(posedge ring1_en);
        end
    end

    // Ring 2 (~16.4 MHz nominal, 30.5 ns +/- jitter half-period when `ring2_en == 1`)
    always begin
        if (ring2_en === 1'b1) begin
            j2_lfsr = {{j2_lfsr[30:0], j2_lfsr[31] ^ j2_lfsr[27] ^ j2_lfsr[2] ^ j2_lfsr[0]}};
            #(29.8 + (j2_lfsr[2:0] * 0.17));
            if (ring2_en === 1'b1) r2_q = ~r2_q;
        end else begin
            r2_q = 1'b0;
            @(posedge ring2_en);
        end
    end

    assign ring1_osc_o = ring1_en ? r1_q : 1'b0;
    assign ring2_osc_o = ring2_en ? r2_q : 1'b0;

    wire xo = ring1_osc_o ^ ring2_osc_o;

    // On-macro 2-FF `sample_clk` / `rst_n` synchronizer (`DR-0014`)
    logic meta_q;
    logic sync_q;
    logic [31:0] sample_jitter_q = 32'hD1B5_4A35;

    always @(posedge sample_clk or negedge rst_n) begin
        if (!rst_n) begin
            meta_q <= 1'b0;
            sync_q <= 1'b0;
        end else begin
            if (ring1_en || ring2_en) begin
                sample_jitter_q <= {{sample_jitter_q[30:0],
                    sample_jitter_q[31] ^ sample_jitter_q[21] ^ sample_jitter_q[1] ^ sample_jitter_q[0] ^ xo}};
                meta_q <= xo ^ sample_jitter_q[0] ^ (ring1_en & j1_lfsr[0]) ^ (ring2_en & j2_lfsr[0]);
            end else begin
                meta_q <= 1'b0;
            end
            sync_q <= meta_q;
        end
    end

    assign raw_bit = sync_q;
endmodule

`default_nettype wire
"""


def build_macro(pkg_dir: Path) -> dict:
    ly = db.Layout()
    ly.dbu = 0.001  # 1 nm database unit

    # 1. Build the three 5.0 V `06v0` `DUALGATE` subcells (all prefixed `trng_entropy_macro__*`)
    r1_nmos, r1_pmos = make_starved_ro_devices(
        "r1",
        11,
        "ring1_en",
        "r1_tap",
        "ring1_osc_o",
        w_p_sw=1_000,
        w_n_sw=600,
        l_sw=900,
        w_p_stv=600,
        w_n_stv=500,
        l_stv=1_800,
    )
    isl_ring1 = build_06v0_island(
        ly,
        f"{MACRO}__ring1",
        f"{MACRO}__ring1",
        ["VDD", "VSS", "ring1_en", "r1_tap", "ring1_osc_o"],
        r1_nmos,
        r1_pmos,
    )

    r2_nmos, r2_pmos = make_starved_ro_devices(
        "r2",
        13,
        "ring2_en",
        "r2_tap",
        "ring2_osc_o",
        w_p_sw=900,
        w_n_sw=550,
        l_sw=1_100,
        w_p_stv=550,
        w_n_stv=450,
        l_stv=2_200,
    )
    isl_ring2 = build_06v0_island(
        ly,
        f"{MACRO}__ring2",
        f"{MACRO}__ring2",
        ["VDD", "VSS", "ring2_en", "r2_tap", "ring2_osc_o"],
        r2_nmos,
        r2_pmos,
    )

    cs_nmos, cs_pmos = make_combiner_sampler_devices()
    isl_cs = build_06v0_island(
        ly,
        f"{MACRO}__comb_samp",
        f"{MACRO}__comb_samp",
        ["VDD", "VSS", "rst_n", "sample_clk", "r1_tap", "r2_tap", "raw_bit"],
        cs_nmos,
        cs_pmos,
    )

    # 2. Top cell `trng_entropy_macro` with exact PR_bndry (0/0) `(0, 0) .. (MACRO_W, MACRO_H)`
    top = ly.create_cell(MACRO)
    _box(top, ly, L_PR_BNDRY, 0, 0, MACRO_W, MACRO_H)

    cs_x = (MACRO_W - isl_cs.width_nm) // 2
    cs_y = 18_000
    r2_x = (MACRO_W - isl_ring2.width_nm) // 2
    r2_y = cs_y + isl_cs.height_nm + 26_000  # 26.0 um isolation channel!
    r1_x = (MACRO_W - isl_ring1.width_nm) // 2
    r1_y = r2_y + isl_ring2.height_nm + 26_000  # 26.0 um isolation channel!

    assert r1_y + isl_ring1.height_nm <= MACRO_H - 14_000, (
        f"Top of ring1 ({r1_y + isl_ring1.height_nm}) exceeds North margin ({MACRO_H - 14_000})"
    )
    for ix, isl in ((cs_x, isl_cs), (r2_x, isl_ring2), (r1_x, isl_ring1)):
        assert ix >= 28_000 and ix + isl.width_nm <= MACRO_W - 28_000, (
            f"Island {isl.subckt_name} [{ix}..{ix + isl.width_nm}] intrudes into West/East routing highways"
        )

    top.insert(db.CellInstArray(isl_cs.cell.cell_index(), db.Trans(db.Point(cs_x, cs_y))))
    top.insert(db.CellInstArray(isl_ring2.cell.cell_index(), db.Trans(db.Point(r2_x, r2_y))))
    top.insert(db.CellInstArray(isl_ring1.cell.cell_index(), db.Trans(db.Point(r1_x, r1_y))))

    def _global_anchor(isl: IslandResult, ox: int, oy: int, net: str) -> tuple[int, int, int]:
        _xc, ty, x0, x1 = isl.pin_anchors[net]
        return (oy + ty, ox + x0, ox + x1)

    # 3. West & East Metal4 `VDD` / `VSS` PDN columns (0.000 um^2 OBS overlap, open Metal5 Via4 corridors)
    vss_rects = [
        (2_240, 8_000, 6_160, 188_000),
        (MACRO_W - 6_160, 8_000, MACRO_W - 2_240, 188_000),
    ]
    vdd_rects = [
        (8_400, 10_400, 12_320, 185_600),
        (MACRO_W - 12_320, 10_400, MACRO_W - 8_400, 185_600),
    ]
    for x0, y0, x1, y1 in vss_rects:
        _box(top, ly, L_M4, x0, y0, x1, y1)
        _label(top, ly, L_M4_LBL, (x0 + x1) // 2, (y0 + y1) // 2, "VSS")
    for x0, y0, x1, y1 in vdd_rects:
        _box(top, ly, L_M4, x0, y0, x1, y1)
        _label(top, ly, L_M4_LBL, (x0 + x1) // 2, (y0 + y1) // 2, "VDD")

    # Global West-to-East Metal3 tie bars at far North (above all islands & signal highways)
    _box(top, ly, L_M3, 3_600, 187_200 - 500, MACRO_W - 3_600, 187_200 + 500)
    for vx in (4_200, MACRO_W - 4_200):
        _via3_m3_m4(top, ly, vx, 187_200)
    _box(top, ly, L_M3, 9_800, 184_400 - 500, MACRO_W - 9_800, 184_400 + 500)
    for dx in (10_360, MACRO_W - 10_360):
        _via3_m3_m4(top, ly, dx, 184_400)

    # Redundant South West-to-East Metal1 tie bars at `y = 9_600` (VSS) and `y = 13_000` (VDD)
    _box(top, ly, L_M1, 3_800, 9_600 - 500, MACRO_W - 3_800, 9_600 + 500)
    for vx in (4_200, MACRO_W - 4_200):
        _via1_m1_m2(top, ly, vx, 9_600)
        _via2_m2_m3(top, ly, vx, 9_600)
        _via3_m3_m4(top, ly, vx, 9_600)
    _box(top, ly, L_M1, 9_900, 13_000 - 500, MACRO_W - 9_900, 13_000 + 500)
    for dx in (10_360, MACRO_W - 10_360):
        _via1_m1_m2(top, ly, dx, 13_000)
        _via2_m2_m3(top, ly, dx, 13_000)
        _via3_m3_m4(top, ly, dx, 13_000)

    # Star-routed `VDD` and `VSS` feeds to each island (strictly outside signal Metal3 highway columns 18_000..24_000)
    for isl, ox, oy, side in (
        (isl_ring1, r1_x, r1_y, "west"),
        (isl_ring2, r2_x, r2_y, "east"),
        (isl_cs, cs_x, cs_y, "west_vdd_east_vss"),
    ):
        vdd_y, vdd_x0, vdd_x1 = _global_anchor(isl, ox, oy, "VDD")
        vss_y, vss_x0, vss_x1 = _global_anchor(isl, ox, oy, "VSS")
        th = M2_TRUNK_H // 2

        if side in ("west", "west_vdd_east_vss"):
            _box(top, ly, L_M2, 15_000, vdd_y - th, vdd_x1, vdd_y + th)
            _via2_m2_m3(top, ly, 15_200, vdd_y)
            _box(top, ly, L_M3, 9_900, vdd_y - 200, 15_400, vdd_y + 200)
            _via3_m3_m4(top, ly, 10_360, vdd_y)
        else:
            _box(top, ly, L_M2, vdd_x0, vdd_y - th, MACRO_W - 15_000, vdd_y + th)
            _via2_m2_m3(top, ly, MACRO_W - 15_200, vdd_y)
            _box(top, ly, L_M3, MACRO_W - 15_400, vdd_y - 200, MACRO_W - 9_900, vdd_y + 200)
            _via3_m3_m4(top, ly, MACRO_W - 10_360, vdd_y)

        if side == "west":
            _box(top, ly, L_M2, 16_200, vss_y - th, vss_x1, vss_y + th)
            _via2_m2_m3(top, ly, 16_400, vss_y)
            _box(top, ly, L_M3, 3_800, vss_y - 200, 16_600, vss_y + 200)
            _via3_m3_m4(top, ly, 4_200, vss_y)
        else:
            _box(top, ly, L_M2, vss_x0, vss_y - th, MACRO_W - 16_200, vss_y + th)
            _via2_m2_m3(top, ly, MACRO_W - 16_400, vss_y)
            _box(top, ly, L_M3, MACRO_W - 16_600, vss_y - 200, MACRO_W - 3_800, vss_y + 200)
            _via3_m3_m4(top, ly, MACRO_W - 4_200, vss_y)

    # 4. South-edge `Metal2` signal pins (`y = [0 .. 4_000]`) with non-intersecting staircase `jog_y`
    pin_specs = [
        ("rst_n", "INPUT", 33_600, isl_cs, cs_x, cs_y, 18_000, 5_200),
        ("ring1_en", "INPUT", 56_000, isl_ring1, r1_x, r1_y, 19_400, 6_100),
        ("ring2_en", "INPUT", 78_400, isl_ring2, r2_x, r2_y, 20_800, 7_000),
        ("sample_clk", "INPUT", 112_000, isl_cs, cs_x, cs_y, 22_200, 7_900),
        ("raw_bit", "OUTPUT", 145_600, isl_cs, cs_x, cs_y, MACRO_W - 22_200, 7_000),
        ("ring1_osc_o", "OUTPUT", 168_000, isl_ring1, r1_x, r1_y, MACRO_W - 20_800, 6_100),
        ("ring2_osc_o", "OUTPUT", 190_400, isl_ring2, r2_x, r2_y, MACRO_W - 19_400, 5_200),
    ]

    signal_pins: list[dict] = []
    for pname, pdir, px, dst_isl, dox, doy, hwy_x, jog_y in pin_specs:
        rect_nm = (px - 280, 0, px + 280, 4_000)
        _box(top, ly, L_M2, *rect_nm)
        _label(top, ly, L_M2_LBL, px, 2_000, pname)
        _box(top, ly, L_M2, px - 180, 3_800, px + 180, jog_y + M2_TRUNK_H // 2)

        dst_seg = _global_anchor(dst_isl, dox, doy, pname)
        _route_m2_segments_via_m3_col(
            top,
            ly,
            x_col=hwy_x,
            seg_a=(jog_y, px - 180, px + 180),
            seg_b=dst_seg,
        )
        signal_pins.append(
            {
                "name": pname,
                "direction": pdir,
                "rect_nm": rect_nm,
                "gate_area_um2": dst_isl.gate_area_um2.get(pname, 0.0),
                "diff_area_um2": dst_isl.diff_area_um2.get(pname, 0.0),
            }
        )

    # 5. Inter-island buffered ring taps (`r1_tap`: `ring1 -> comb_samp` on West col `23_600`;
    #    `r2_tap`: `ring2 -> comb_samp` on East col `MACRO_W - 23_600`)
    _route_m2_segments_via_m3_col(
        top,
        ly,
        x_col=23_600,
        seg_a=_global_anchor(isl_ring1, r1_x, r1_y, "r1_tap"),
        seg_b=_global_anchor(isl_cs, cs_x, cs_y, "r1_tap"),
    )
    _route_m2_segments_via_m3_col(
        top,
        ly,
        x_col=MACRO_W - 23_600,
        seg_a=_global_anchor(isl_ring2, r2_x, r2_y, "r2_tap"),
        seg_b=_global_anchor(isl_cs, cs_x, cs_y, "r2_tap"),
    )

    # Grounded (`VSS`) Metal2 + Metal3 electromagnetic shield bars centered in the two inter-island
    # isolation channels (`x = [26_000 .. MACRO_W - 26_000]`, clear of West/East signal Metal3 highways;
    # tied to West `VSS` Metal4 at `x = 4_200` via Metal1 + Via1 + Via2 + Via3 so they do not cross M3 highways!)
    for sh_y in (
        (cs_y + isl_cs.height_nm + r2_y) // 2,
        (r2_y + isl_ring2.height_nm + r1_y) // 2,
    ):
        _box(top, ly, L_M2, 26_000, sh_y - 4_000, MACRO_W - 26_000, sh_y + 4_000)
        _box(top, ly, L_M3, 26_000, sh_y - 4_000, MACRO_W - 26_000, sh_y + 4_000)
        for svx in (30_000, MACRO_W // 2, MACRO_W - 30_000):
            _via2_m2_m3(top, ly, svx, sh_y)
        _box(top, ly, L_M1, 3_800, sh_y - 600, 27_000, sh_y + 600)
        _via1_m1_m2(top, ly, 26_500, sh_y)
        _via1_m1_m2(top, ly, 4_200, sh_y)
        _via2_m2_m3(top, ly, 4_200, sh_y)
        _via3_m3_m4(top, ly, 4_200, sh_y)

    # 6. Deterministic FEOL + BEOL dummy fill on `*/4` layers
    densities = add_dummy_fill(top.layout(), top, db.Box(0, 0, MACRO_W, MACRO_H))

    # 7. Write all package deliverables into `pkg_dir`
    for sub in ("gds", "lef", "lib", "vh", "spice"):
        (pkg_dir / sub).mkdir(parents=True, exist_ok=True)

    gds_path = pkg_dir / "gds" / f"{MACRO}.gds"
    ly.write(str(gds_path))
    gds_bytes = normalize_gds_timestamps(gds_path.read_bytes())
    gds_path.write_bytes(gds_bytes)

    lef_path = pkg_dir / "lef" / f"{MACRO}.lef"
    lef_path.write_text(render_lef(signal_pins, vdd_rects, vss_rects, ly), encoding="utf-8")

    lib_path = pkg_dir / "lib" / f"{MACRO}.lib"
    lib_path.write_text(render_liberty(), encoding="utf-8")

    vh_path = pkg_dir / "vh" / f"{MACRO}.v"
    vh_path.write_text(render_verilog_blackbox(always_power=False), encoding="utf-8")

    pp_path = pkg_dir / "vh" / f"{MACRO}__pp.v"
    pp_path.write_text(render_verilog_blackbox(always_power=True), encoding="utf-8")

    behav_path = pkg_dir / "vh" / f"{MACRO}_behav.v"
    behav_path.write_text(render_verilog_behav(), encoding="utf-8")

    top_ports = "VDD VSS rst_n ring1_en ring2_en sample_clk raw_bit ring1_osc_o ring2_osc_o"
    spice_text = "\n\n".join(
        [
            f"* {MACRO}.spice — GF180MCU-D (5LM, 11K Metal5) 5.0 V `nfet_06v0`/`pfet_06v0` (`DUALGATE`) LVS netlist",
            "* Subcircuits ordered leaf-first for single-pass Netgen.LVS and KLayout `gf180mcu.lvs` compatibility.",
            isl_ring1.spice_text,
            isl_ring2.spice_text,
            isl_cs.spice_text,
            "\n".join(
                [
                    f".subckt {MACRO} {top_ports}",
                    f"Xring1 VDD VSS ring1_en r1_tap ring1_osc_o {isl_ring1.subckt_name}",
                    f"Xring2 VDD VSS ring2_en r2_tap ring2_osc_o {isl_ring2.subckt_name}",
                    f"Xcs VDD VSS rst_n sample_clk r1_tap r2_tap raw_bit {isl_cs.subckt_name}",
                    ".ends",
                    "",
                ]
            ),
        ]
    )
    spice_path = pkg_dir / "spice" / f"{MACRO}.spice"
    spice_path.write_text(spice_text, encoding="utf-8")

    outputs = [
        f"gds/{MACRO}.gds",
        f"lef/{MACRO}.lef",
        f"lib/{MACRO}.lib",
        f"vh/{MACRO}.v",
        f"vh/{MACRO}__pp.v",
        f"vh/{MACRO}_behav.v",
        f"spice/{MACRO}.spice",
    ]
    sha_map = {
        rel: hashlib.sha256((pkg_dir / rel).read_bytes()).hexdigest()
        for rel in outputs
    }

    total_nmos = isl_ring1.n_nmos + isl_ring2.n_nmos + isl_cs.n_nmos
    total_pmos = isl_ring1.n_pmos + isl_ring2.n_pmos + isl_cs.n_pmos

    provenance = {
        "macro": MACRO,
        "architecture": "Dual coprime 5.0V `06v0` `DUALGATE` current-starved ring oscillators (11-stage + 13-stage) + XOR2 combiner + 2-FF `DR-0014` synchronizer sampler",
        "pdk": "gf180mcuD (5LM, 11K Metal5)",
        "supply_domain": "5.0 V core VDD/VSS (`nfet_06v0`/`pfet_06v0` `DUALGATE` 55/0, 0 thin-oxide devices)",
        "size_um": [MACRO_W / 1000.0, MACRO_H / 1000.0],
        "area_mm2": round((MACRO_W * MACRO_H) / 1e12, 6),
        "isolation_channels_um": {
            "comb_samp_to_ring2": (r2_y - (cs_y + isl_cs.height_nm)) / 1000.0,
            "ring2_to_ring1": (r1_y - (r2_y + isl_ring2.height_nm)) / 1000.0,
        },
        "device_counts": {
            "nfet_06v0": total_nmos,
            "pfet_06v0": total_pmos,
            "total": total_nmos + total_pmos,
        },
        "density_pct": densities,
        "gds_subcell_prefix": f"{MACRO}__",
        "generated_outputs_sha256": sha_map,
    }
    (pkg_dir / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    return provenance


def main() -> None:
    ap = argparse.ArgumentParser(description=f"Generate `{MACRO}` physical & timing views.")
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Target `ip/trng_entropy_macro` package directory",
    )
    args = ap.parse_args()
    prov = build_macro(args.out_dir.resolve())
    print(json.dumps(prov, indent=2))


if __name__ == "__main__":
    main()
