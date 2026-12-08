#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Deterministic KLayout generator and DRC/LVS verifier for `charge_pump_load_macro`.

Macro size: 180.320 x 180.320 um (322 x 0.56 um sites by 46 x 3.92 um standard-cell rows = 0.0325 mm^2).

Function:
  6-bit SPI-switched high-voltage binary-weighted resistor load bank on `PUMP_OUT`
  (`CS_N_AUX` register `0x42`, reset `6'h00`) for direct on-die characterization of
  charge-pump output voltage `V_out(I_load)`, output impedance `R_out`, and `PUMP_PGOOD`
  regulation threshold without an external high-voltage SMU.

Circuit topology:
  - 6 binary-weighted unsalicided high-sheet-rho poly resistor legs (`ppolyf_u_1k_6p0`,
    1,000 Ohm/sq, built from 33 matched `W = 1.000 um, L = 30.000 um` = 30 kOhm unit segments):
      * Leg 0 (`load_sel[0]`): 16 series units = 480 kOhm
      * Leg 1 (`load_sel[1]`):  8 series units = 240 kOhm
      * Leg 2 (`load_sel[2]`):  4 series units = 120 kOhm
      * Leg 3 (`load_sel[3]`):  2 series units =  60 kOhm
      * Leg 4 (`load_sel[4]`):  1 unit         =  30 kOhm
      * Leg 5 (`load_sel[5]`):  2 parallel     =  15 kOhm
  - Each leg is switched on the low side by a 16 V-SOA-safe `nfet_06v0` cascode pair
    (`W = 10 um = 2 x 5 um, L = 0.60 um`):
      * Top cascode `M_cas[k]`: drain = `leg_bot[k]`, gate = `VDD` (5.0 V), source = `cas_mid[k]`, bulk = `VSS`
      * Bottom switch `M_sw[k]`: drain = `cas_mid[k]`, gate = `load_sel[k]` (0/5 V), source = `VSS`, bulk = `VSS`
  - Every digital input `load_sel[5:0]` has an on-macro `2.0 x 2.0 um` reverse-biased `n+`
    antenna tie-down diffusion to `VSS` on `Metal1` at the pin entry plus
    `ANTENNAGATEAREA 4.000000 ;` in LEF.
  - Explicit `p+` substrate tap bars (`VSS`) and `Nwell` tie bar (`VDD`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import klayout.db as db

MACRO = "charge_pump_load_macro"
MACRO_W = 180_320  # 322 * 560 nm
MACRO_H = 180_320  # 46 * 3920 nm

# GF180MCU-D GDSII layers
L_PR_BNDRY = (0, 0)
L_NWELL = (21, 0)
L_COMP = (22, 0)
L_POLY2 = (30, 0)
L_PPLUS = (31, 0)
L_NPLUS = (32, 0)
L_CONTACT = (33, 0)
L_M1 = (34, 0)
L_VIA1 = (35, 0)
L_M2 = (36, 0)
L_VIA2 = (38, 0)
L_M3 = (42, 0)
L_VIA3 = (40, 0)
L_M4 = (46, 0)
L_VIA4 = (41, 0)
L_M5 = (81, 0)

L_SAB = (49, 0)
L_DUALGATE = (55, 0)
L_RESISTOR = (62, 0)
L_BORDER = (63, 0)
L_RES_MK = (110, 5)
L_DIODE_MK = (115, 5)

L_M2_LBL = (36, 10)
L_M4_LBL = (46, 10)
L_M5_LBL = (81, 10)

L_COMP_DUMMY = (22, 4)
L_POLY2_DUMMY = (30, 4)
METAL_DUMMIES = (
    ("Metal1", 34, (34, 4)),
    ("Metal2", 36, (36, 4)),
    ("Metal3", 42, (42, 4)),
    ("Metal4", 46, (46, 4)),
    ("Metal5", 81, (81, 4)),
)


def snap5(v: int) -> int:
    return (v // 5) * 5


def um_str(nm: int) -> str:
    return f"{nm / 1000:.3f}"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def insert_region_sorted(shapes: db.Shapes, reg: db.Region) -> None:
    items: list[tuple[tuple[int, int, int, int, int], db.Box | db.Polygon]] = []
    for poly in reg.each():
        bb = poly.bbox()
        if poly.is_box():
            items.append(((bb.bottom, bb.left, bb.top, bb.right, 4), bb))
        else:
            items.append(((bb.bottom, bb.left, bb.top, bb.right, poly.num_points()), poly))
    items.sort(key=lambda item: item[0])
    for _, geom in items:
        shapes.insert(geom)


class Pen:
    def __init__(self, layout: db.Layout, cell: db.Cell):
        self.layout = layout
        self.cell = cell

    def box(self, layer: tuple[int, int], x0: int, y0: int, x1: int, y1: int) -> db.Box:
        b = db.Box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        self.cell.shapes(self.layout.layer(*layer)).insert(b)
        return b

    def square(self, layer: tuple[int, int], cx: int, cy: int, size: int) -> db.Box:
        h = size // 2
        return self.box(layer, cx - h, cy - h, cx + h, cy + h)

    def wire(self, layer: tuple[int, int], p0: tuple[int, int], p1: tuple[int, int], width: int) -> db.Box:
        x0, y0 = p0
        x1, y1 = p1
        if x0 != x1 and y0 != y1:
            raise ValueError(f"Non-orthogonal wire {p0} -> {p1}")
        h = width // 2
        return self.box(layer, min(x0, x1) - h, min(y0, y1) - h, max(x0, x1) + h, max(y0, y1) + h)

    def route(self, layer: tuple[int, int], pts: list[tuple[int, int]], width: int) -> None:
        for a, b in zip(pts, pts[1:]):
            self.wire(layer, a, b, width)

    def label(self, text: str, x: int, y: int, layer: tuple[int, int]) -> None:
        self.cell.shapes(self.layout.layer(*layer)).insert(db.Text(text, db.Trans(x, y)))

    def via_stack(self, cx: int, cy: int, lo_metal: int, hi_metal: int, pad: int = 640) -> None:
        order = [34, 36, 42, 46, 81]
        vias = [35, 38, 40, 41]
        i0, i1 = sorted((order.index(lo_metal), order.index(hi_metal)))
        for idx in range(i0, i1 + 1):
            m = order[idx]
            mpad = max(pad, 700) if m == 81 else pad
            self.square((m, 0), cx, cy, mpad)
            if idx < i1:
                self.square((vias[idx], 0), cx, cy, 260)

    def contacts_col(self, cx: int, y0: int, y1: int, pitch: int = 500) -> None:
        span = max(0, (y1 - y0) - 220)
        n = max(1, span // pitch + 1)
        used = (n - 1) * pitch
        start = snap5((y0 + y1 - used) // 2)
        for i in range(n):
            cy = start + i * pitch
            self.box(L_CONTACT, cx - 110, cy - 110, cx + 110, cy + 110)

    def contacts_row(self, x0: int, x1: int, cy: int, pitch: int = 500) -> None:
        span = max(0, (x1 - x0) - 220)
        n = max(1, span // pitch + 1)
        used = (n - 1) * pitch
        start = snap5((x0 + x1 - used) // 2)
        for i in range(n):
            cx = start + i * pitch
            self.box(L_CONTACT, cx - 110, cy - 110, cx + 110, cy + 110)


def _build_full_grid(extent: db.Box, size: int, keep: int) -> db.Region:
    margin = 1_600
    inner = db.Box(extent.left + margin, extent.bottom + margin, extent.right - margin, extent.top - margin)
    if inner.width() < size or inner.height() < size:
        return db.Region()
    step = size + keep
    nx = max(0, (inner.width() - size) // step + 1)
    ny = max(0, (inner.height() - size) // step + 1)
    if nx == 0 or ny == 0:
        return db.Region()
    tmp = db.Layout()
    tmp.dbu = 0.001
    top_c = tmp.create_cell("g")
    u_c = tmp.create_cell("u")
    li = tmp.layer(1, 0)
    u_c.shapes(li).insert(db.Box(0, 0, size, size))
    top_c.insert(
        db.CellInstArray(
            u_c.cell_index(),
            db.Trans(inner.left, inner.bottom),
            db.Vector(step, 0),
            db.Vector(0, step),
            nx,
            ny,
        )
    )
    return db.Region(top_c.begin_shapes_rec(li)).merged()


def add_density_fill(
    layout: db.Layout,
    top: db.Cell,
    extent: db.Box,
    pin_boxes_by_layer: dict[int, list[db.Box]],
    extra_metal_keepouts: dict[int, db.Region],
) -> dict[str, float]:
    fill = layout.create_cell(f"{MACRO}__density_fill")
    pin_blockers: dict[int, db.Region] = {}
    for mnum, boxes in pin_boxes_by_layer.items():
        reg = db.Region()
        for b in boxes:
            reg.insert(b)
        pin_blockers[mnum] = reg.sized(2_500).merged()

    comp_blocker = db.Region()
    for lyr, halo in (
        (L_COMP, 3_800),
        (L_POLY2, 1_800),
        (L_NWELL, 1_600),
        (L_DUALGATE, 1_600),
        (L_RES_MK, 3_800),
    ):
        reg = db.Region(top.begin_shapes_rec(layout.layer(*lyr))).merged()
        if not reg.is_empty():
            comp_blocker += reg.sized(halo)
    comp_blocker = comp_blocker.merged()

    poly_blocker = comp_blocker.dup()
    for lyr, halo in (
        (L_POLY2, 5_300),
        (L_SAB, 3_000),
        (L_RESISTOR, 3_000),
        (L_DIODE_MK, 3_000),
        (L_RES_MK, 20_200),
    ):
        reg = db.Region(top.begin_shapes_rec(layout.layer(*lyr))).merged()
        if not reg.is_empty():
            poly_blocker += reg.sized(halo)
    poly_blocker = poly_blocker.merged()

    # DPF.1 requires every poly2_dummy to cover a comp_dummy, while DCF.2b requires >= 1.9 um between comp_dummy!
    # Use a 6.2 um pitch grid: 4.2 um comp_dummy squares (2.0 um gap >= 1.9 um DCF.2b!),
    # and 4.6 um poly2_dummy squares centered over the subset of comp_dummy squares outside poly_blocker!
    poly_sq, comp_sq = 4_600, 4_200
    inset = (poly_sq - comp_sq) // 2  # 200 nm enclosure of comp_dummy by poly2_dummy
    # Pitch = 6_200 nm -> poly_gap = 6_200 - 4_600 = 1_600 nm (>= 1.1 um DPF.2b); comp_gap = 6_200 - 4_200 = 2_000 nm (>= 1.9 um DCF.2b!)
    base_poly_grid = _build_full_grid(extent, poly_sq, 1_600)
    poly_reg = base_poly_grid.not_interacting(poly_blocker)
    comp_from_poly = poly_reg.sized(-inset)
    comp_only_cand = base_poly_grid.sized(-inset).not_interacting(comp_blocker).not_interacting(poly_reg.sized(400))
    comp_reg = (comp_from_poly + comp_only_cand).merged()
    fine_comp_grid = _build_full_grid(extent, 2_200, 2_000)
    comp_blk2 = (comp_blocker + comp_reg.sized(1_950) + poly_reg.sized(1_950)).merged()
    comp_reg = (comp_reg + fine_comp_grid.not_interacting(comp_blk2)).merged()

    insert_region_sorted(fill.shapes(layout.layer(*L_COMP_DUMMY)), comp_reg)
    insert_region_sorted(fill.shapes(layout.layer(*L_POLY2_DUMMY)), poly_reg)

    drawn_comp = db.Region(top.begin_shapes_rec(layout.layer(*L_COMP))).merged()
    drawn_poly = db.Region(top.begin_shapes_rec(layout.layer(*L_POLY2))).merged()
    densities = {
        "COMP": drawn_comp.area() + comp_reg.area(),
        "Poly2": drawn_poly.area() + poly_reg.area(),
    }

    grid_6k = _build_full_grid(extent, 6_000, 1_100)
    grid_3k = _build_full_grid(extent, 3_000, 1_050)
    grid_1p8 = _build_full_grid(extent, 1_800, 1_050)
    grid_1p1 = _build_full_grid(extent, 1_100, 1_050)
    for mname, mnum, mdummy in METAL_DUMMIES:
        drawn = db.Region(top.begin_shapes_rec(layout.layer(mnum, 0))).merged()
        extra = extra_metal_keepouts.get(mnum, db.Region())
        pblk = pin_blockers.get(mnum, db.Region())
        blocker = (drawn.sized(2_100) + pblk + extra).merged()
        placed = db.Region()
        for g in (grid_6k, grid_3k, grid_1p8, grid_1p1):
            if drawn.area() + placed.area() >= int(0.36 * extent.area()):
                break
            cur_blk = (blocker + placed.sized(1_020)).merged()
            placed = (placed + g.not_interacting(cur_blk)).merged()
        insert_region_sorted(fill.shapes(layout.layer(*mdummy)), placed)
        densities[mname] = drawn.area() + placed.area()

    top.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
    area = float(extent.area())
    return {k: round(100.0 * v / area, 3) for k, v in densities.items()}


def draw_hres_unit(p: Pen, x0: int, y0: int, l_nm: int = 30_000, w_nm: int = 1_000) -> tuple[tuple[int, int], tuple[int, int]]:
    """Draw one `ppolyf_u_1k_6p0` unit resistor (`W = 1.000 um, L = 30.000 um`, 30 kOhm).
    Obeys `HRES.1..12b` (exact 100 nm `Pplus` overlap of `SAB` per `HRES.10`).
    Returns Metal1 terminal centers `(A_xy, B_xy)`.
    """
    x1, y1 = x0 + l_nm, y0 + w_nm
    cy = snap5((y0 + y1) // 2)
    head_ext = 640
    p.box(L_POLY2, x0 - head_ext, y0, x1 + head_ext, y1)
    p.box(L_RES_MK, x0, y0, x1, y1)
    p.box(L_SAB, x0 - 100, y0 - 300, x1 + 100, y1 + 300)
    p.box(L_RESISTOR, x0 - head_ext - 420, y0 - 420, x1 + head_ext + 420, y1 + 420)
    p.box(L_DUALGATE, x0 - head_ext - 600, y0 - 600, x1 + head_ext + 600, y1 + 600)
    p.box(L_PPLUS, x0 - head_ext - 220, y0 - 220, x0, y1 + 220)
    p.box(L_PPLUS, x1, y0 - 220, x1 + head_ext + 220, y1 + 220)
    ax, bx = x0 - 430, x1 + 430
    p.contacts_col(ax, y0 + 200, y1 - 200)
    p.contacts_col(bx, y0 + 200, y1 - 200)
    p.box(L_M1, ax - 200, y0, ax + 170, y1)
    p.box(L_M1, bx - 170, y0, bx + 200, y1)
    return (ax, cy), (bx, cy)


def draw_nfet_06v0_2f(p: Pen, ox: int, oy: int, wf_nm: int = 5_000, l_nm: int = 700) -> dict[str, tuple[int, int]]:
    """Draw a 2-finger `nfet_06v0` (`W_total = 10.0 um, L = 0.70 um`, PL.2_MV >= 0.70 um):
    outer S fingers (`k=0, 2`) strapped on South M1 (`S`), center D finger (`k=1`) via-stacked to North M2 (`D`),
    top poly bridge (`G`) contacted on M1.
    """
    sd_w = 560
    pitch = sd_w + l_nm  # 1160 nm
    nf = 2
    comp_w = nf * pitch + sd_w  # 2880 nm
    cx0, cy0 = snap5(ox), snap5(oy)
    cx1, cy1 = cx0 + comp_w, cy0 + wf_nm

    poly_ext = 360
    gate_y0, gate_y1 = cy1 + 360, cy1 + 960
    g_cy = snap5((gate_y0 + gate_y1) // 2)

    p.box(L_COMP, cx0, cy0, cx1, cy1)
    p.box(L_NPLUS, cx0 - 260, cy0 - 320, cx1 + 260, gate_y1 + 260)
    for f in range(nf):
        gx0 = cx0 + sd_w + f * pitch
        p.box(L_POLY2, gx0, cy0 - poly_ext, gx0 + l_nm, gate_y1)
    tx0 = cx0 + sd_w
    tx1 = cx0 + sd_w + (nf - 1) * pitch + l_nm
    p.box(L_POLY2, tx0, gate_y0, tx1, gate_y1)
    p.contacts_row(tx0 + 140, tx1 - 140, g_cy)
    g_cx = snap5((tx0 + tx1) // 2)
    p.box(L_M1, tx0, gate_y0, tx1, gate_y1)

    s_bus_y = cy0 - 700
    mid_y = snap5((cy0 + cy1) // 2)
    s_xs = []
    d_cx = 0
    for k in range(nf + 1):
        scx = snap5(cx0 + k * pitch + sd_w // 2)
        p.contacts_col(scx, cy0 + 180, cy1 - 180)
        if k % 2 == 0:
            s_xs.append(scx)
            p.box(L_M1, scx - 190, s_bus_y - 240, scx + 190, cy1 - 100)
        else:
            d_cx = scx
            p.box(L_M1, scx - 190, cy0 + 100, scx + 190, cy1 - 100)
            p.via_stack(scx, mid_y, 34, 36, pad=540)
    p.box(L_M1, min(s_xs) - 240, s_bus_y - 240, max(s_xs) + 240, s_bus_y + 240)
    d_bus_y = gate_y1 + 900
    p.box(L_M2, d_cx - 240, mid_y - 240, d_cx + 240, d_bus_y + 240)
    return {
        "D_m2": (d_cx, d_bus_y),
        "G_m1": (g_cx, g_cy),
        "S_m1": (snap5((cx0 + cx1) // 2), s_bus_y),
    }


def region_to_lef_rects(reg: db.Region, layer_name: str, indent: str = "    ") -> list[str]:
    if reg.is_empty():
        return []
    lines = [f"{indent}LAYER {layer_name} ;"]
    rects: list[tuple[int, int, int, int]] = []
    for poly in reg.merged().each():
        for trap in poly.decompose_trapezoids():
            b = trap.bbox()
            rects.append((b.left, b.bottom, b.right, b.top))
    for x0, y0, x1, y1 in sorted(set(rects)):
        if x1 > x0 and y1 > y0:
            lines.append(f"{indent}  RECT {um_str(x0)} {um_str(y0)} {um_str(x1)} {um_str(y1)} ;")
    return lines


def build_macro(out_dir: Path) -> dict[str, str]:
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    ly = db.Layout()
    ly.dbu = 0.001
    top = ly.create_cell(MACRO)
    p = Pen(ly, top)

    p.box(L_PR_BNDRY, 0, 0, MACRO_W, MACRO_H)
    p.box(L_BORDER, 0, 0, MACRO_W, MACRO_H)

    # 1. Dual-layer (Metal4 vertical + Metal5 horizontal) PG ring inside macro
    vss_m5_boxes = [
        p.box(L_M5, 8_000, 14_000, 172_320, 19_000),
        p.box(L_M5, 8_000, 161_320, 172_320, 166_320),
    ]
    vdd_m5_boxes = [
        p.box(L_M5, 8_000, 22_000, 172_320, 27_000),
        p.box(L_M5, 8_000, 153_320, 172_320, 158_320),
    ]
    vss_m4_boxes = [
        p.box(L_M4, 8_000, 14_000, 13_000, 166_320),
        p.box(L_M4, 167_320, 14_000, 172_320, 166_320),
    ]
    vdd_m4_boxes = [
        p.box(L_M4, 15_000, 14_000, 20_000, 166_320),
        p.box(L_M4, 160_320, 14_000, 165_320, 166_320),
    ]

    def drop_via4_3x3(cx: int, cy: int) -> None:
        for dx in (-700, 0, 700):
            for dy in (-700, 0, 700):
                p.square(L_VIA4, cx + dx, cy + dy, 260)

    for vx in (10_500, 169_820):
        for vy in (16_500, 163_820):
            drop_via4_3x3(vx, vy)
    for vx in (17_500, 162_820):
        for vy in (24_500, 155_820):
            drop_via4_3x3(vx, vy)

    p.label("VSS", 10_500, 16_500, L_M5_LBL)
    p.label("VDD", 17_500, 24_500, L_M5_LBL)

    # 2. Tight per-structure 06v0 DUALGATE enclosures + dedicated NE VSS substrate tie plate
    p.box(L_DUALGATE, 24_200, 137_200, 156_120, 149_200) # north p+ tap + VDD Nwell tie bay
    p.box(L_DUALGATE, 26_200, 30_400, 154_120, 33_400)   # south p+ tap bar
    p.box(L_DUALGATE, 26_200, 74_400, 154_120, 77_400)   # mid p+ tap bar
    # Dedicated NE grounded p+ substrate tie plate (`x = 117.0..145.0, y = 108.0..131.0`, < 30 um both axes!)
    p.box(L_COMP, 117_000, 108_000, 145_000, 131_000)
    p.box(L_PPLUS, 116_600, 107_600, 145_400, 131_400)
    for cy_sub in range(109_500, 130_500, 3_000):
        p.contacts_row(118_000, 144_000, cy_sub, pitch=1_500)
    p.box(L_M1, 117_000, 108_000, 145_000, 131_000)
    p.route(L_M1, [(143_000, 131_000), (143_000, 138_900)], 1_600)

    # 3. Explicit VDD-tied Nwell tie bar at north of interior (`y = 144.0 .. 146.0`)
    p.box(L_NWELL, 25_000, 142_600, 155_320, 148_400)
    p.box(L_COMP, 27_000, 144_200, 153_320, 145_800)
    p.box(L_NPLUS, 26_600, 143_800, 153_720, 146_200)
    p.contacts_row(27_600, 152_720, 145_000, pitch=1_000)
    p.box(L_M1, 27_000, 144_100, 153_320, 145_900)
    p.via_stack(27_600, 145_000, 34, 42, pad=800)
    p.route(L_M3, [(17_500, 145_000), (27_600, 145_000)], 1_200)
    p.via_stack(17_500, 145_000, 42, 46, pad=1_000)
    p.via_stack(152_720, 145_000, 34, 42, pad=800)
    p.route(L_M3, [(152_720, 145_000), (162_820, 145_000)], 1_200)
    p.via_stack(162_820, 145_000, 42, 46, pad=1_000)

    # 4. Explicit VSS-tied p+ substrate tap bars (`y = 31.2..32.6`, `y = 75.2..76.6`, `y = 138.2..139.6`)
    for py_c in (31_900, 75_900, 138_900):
        p.box(L_COMP, 27_000, py_c - 700, 153_320, py_c + 700)
        p.box(L_PPLUS, 26_600, py_c - 1_000, 153_720, py_c + 1_000)
        p.contacts_row(27_600, 152_720, py_c, pitch=1_000)
        p.box(L_M1, 27_000, py_c - 800, 153_320, py_c + 800)
        p.via_stack(27_600, py_c, 34, 42, pad=800)
        p.route(L_M3, [(10_500, py_c), (27_600, py_c)], 1_200)
        p.via_stack(10_500, py_c, 42, 46, pad=1_000)
        p.via_stack(152_720, py_c, 34, 42, pad=800)
        p.route(L_M3, [(152_720, py_c), (169_820, py_c)], 1_200)
        p.via_stack(169_820, py_c, 42, 46, pad=1_000)

    # 5. VDD cascode-gate horizontal M3 bias rail (`y = 58_000`) tied to West & East VDD M4 trunks
    vdd_cas_y = 58_000
    p.route(L_M3, [(17_500, vdd_cas_y), (162_820, vdd_cas_y)], 1_000)
    p.via_stack(17_500, vdd_cas_y, 42, 46, pad=1_000)
    p.via_stack(162_820, vdd_cas_y, 42, 46, pad=1_000)

    # 6. South `load_sel[0..5]` Metal2 pins + on-macro `diode_nd2ps_06v0` antenna diodes + 6 cascode pairs
    pin_xs = [35_000 + k * 19_600 for k in range(6)]  # 35.0, 54.6, 74.2, 93.8, 113.4, 133.0 um (exact 0.56u grid!)
    signal_pins: list[dict] = []
    spice_lines: list[str] = []
    leg_bot_m2: list[tuple[int, int]] = []

    for k, px in enumerate(pin_xs):
        pname = f"load_sel[{k}]"
        pbox = p.box(L_M2, px - 280, 0, px + 280, 4_000)
        p.label(pname, px, 2_000, L_M2_LBL)
        signal_pins.append(
            {
                "name": pname,
                "direction": "INPUT",
                "layer": "Metal2",
                "gds_layer": 36,
                "box": pbox,
                "antenna_gate": 4.0,
                "antenna_diff": 4.0,
            }
        )

        # Route M2 from South pin up to on-macro 2.0 x 2.0 um `diode_nd2ps_06v0` at `(px, 36_200)`
        # (crosses under M5 PG bars cleanly on M2 with zero conflict!)
        # Per-column 06v0 DUALGATE around diode + M_sw + M_cas (`px - 3_800 .. px + 3_800, 34_400 .. 70_400`)
        p.box(L_DUALGATE, px - 3_800, 34_400, px + 3_800, 70_400)
        d_cy = 36_200
        p.route(L_M2, [(px, 2_000), (px, d_cy)], 560)
        p.box(L_COMP, px - 1_000, d_cy - 1_000, px + 1_000, d_cy + 1_000)
        p.box(L_NPLUS, px - 1_240, d_cy - 1_240, px + 1_240, d_cy + 1_240)
        for ddx in (-450, 450):
            for ddy in (-450, 450):
                p.square(L_CONTACT, px + ddx, d_cy + ddy, 220)
        p.box(L_M1, px - 900, d_cy - 900, px + 900, d_cy + 900)
        p.via_stack(px, d_cy, 34, 36, pad=700)

        # Bottom switch `M_sw[k]` (`nfet_06v0`, 2 x 5u / 0.7u) at `(px - 1_540, 41_200)`
        sw = draw_nfet_06v0_2f(p, px - 1_540, 41_200, wf_nm=5_000, l_nm=700)
        # Source (`S_m1` at y = 40_500) -> drop left of diode (`px - 3_200`) down to VSS tap bar (`y = 31_900`) on M1
        sx_tie = px - 3_200
        p.route(L_M1, [sw["S_m1"], (sx_tie, sw["S_m1"][1]), (sx_tie, 31_900)], 560)
        # Gate (`G_m1` at y = 46_860) -> route on M1 from diode `(px, d_cy)` around right side `(px + 2_700)` to `G_m1`
        gx_rt = px + 2_700
        p.route(L_M1, [(px, d_cy), (gx_rt, d_cy), (gx_rt, sw["G_m1"][1]), sw["G_m1"]], 440)

        # Top cascode `M_cas[k]` (`nfet_06v0`, 2 x 5u / 0.7u) at `(px - 1_540, 62_000)`
        cas = draw_nfet_06v0_2f(p, px - 1_540, 62_000, wf_nm=5_000, l_nm=700)
        # Connect `M_sw.D_m2` (`cas_mid[k]`) -> `M_cas.S_m1` via M2 -> Via1 -> M1!
        p.route(L_M2, [sw["D_m2"], (cas["S_m1"][0], cas["S_m1"][1])], 520)
        p.via_stack(cas["S_m1"][0], cas["S_m1"][1], 34, 36, pad=600)
        # Connect `M_cas.G_m1` (`y = 67_660`) -> `vdd_cas_y` (`58_000`) on M2 -> Via2 to M3 VDD rail (`px + 2_700`)
        vx_cas = px + 2_700
        p.route(L_M1, [cas["G_m1"], (vx_cas, cas["G_m1"][1])], 440)
        p.via_stack(vx_cas, cas["G_m1"][1], 34, 36, pad=580)
        p.route(L_M2, [(vx_cas, cas["G_m1"][1]), (vx_cas, vdd_cas_y)], 440)
        p.via_stack(vx_cas, vdd_cas_y, 36, 42, pad=640)

        leg_bot_m2.append(cas["D_m2"])
        spice_lines.extend(
            [
                f"Msw_{k}_f0 cas_mid_{k} load_sel[{k}] VSS VSS nfet_06v0 W=5u L=0.7u",
                f"Msw_{k}_f1 cas_mid_{k} load_sel[{k}] VSS VSS nfet_06v0 W=5u L=0.7u",
                f"Mcas_{k}_f0 leg_bot_{k} VDD cas_mid_{k} VSS nfet_06v0 W=5u L=0.7u",
                f"Mcas_{k}_f1 leg_bot_{k} VDD cas_mid_{k} VSS nfet_06v0 W=5u L=0.7u",
            ]
        )

    # 7. East HV `PUMP_OUT` Metal4 pin (`x = 176.32..180.32, y = 88.00..92.00`) + internal M3 distribution spine
    pump_box = p.box(L_M4, MACRO_W - 4_000, 88_000, MACRO_W, 92_000)
    p.label("PUMP_OUT", MACRO_W - 2_000, 90_000, L_M4_LBL)
    signal_pins.append(
        {
            "name": "PUMP_OUT",
            "direction": "INOUT",
            "layer": "Metal4",
            "gds_layer": 46,
            "box": pump_box,
            "antenna_gate": None,
            "antenna_diff": None,
        }
    )
    # Step down to Metal3 outside the East M4 PG trunk? Wait: East M4 PG trunks are at x=160.32..165.32 and 167.32..172.32
    # spanning y=14.00..166.32! To cross x=160..173 cleanly without touching M4 PG trunks or M5 PG bars (`y=14..27, 153..166`),
    # jump on Metal5 at `y = 90_000` from `x = 178_320` across to `x = 154_000` (wait: leave M5 open over M4 trunks? Only 1 narrow
    # 2 um M5 bridge at y=89..91 um leaves 120 um of clean M5-free trunk above & below, AND is 100% covered in OBS Metal5!).
    p.box(L_M5, 153_000, 88_800, MACRO_W - 1_000, 91_200)
    drop_via4_3x3(MACRO_W - 2_200, 90_000)
    p.via_stack(154_200, 90_000, 42, 81, pad=1_400)
    # Horizontal Metal3 `PUMP_OUT` spine at `y = 134_500` across `x = 26_000 .. 154_200`
    p.route(L_M3, [(154_200, 90_000), (154_200, 134_500), (26_000, 134_500)], 1_200)

    # 8. Build the 6 binary-weighted `ppolyf_u_1k_6p0` meander resistor legs (`y = 81_000 .. 131_000`):
    #    Column W (`x0 = 33_000..63_000`): Leg 0 (16 series segments = 480 kOhm, `y = 81_000 + i*3_000` -> `81_000..126_000`)
    #    Column C (`x0 = 76_000..106_000`): Leg 1 (8 series = 240 kOhm, `i=0..7`) + Leg 2 (4 series = 120 kOhm, `i=9..12`)
    #                                       + Leg 3 (2 series = 60 kOhm, `i=14..15`)
    #    Column E (`x0 = 118_000..148_000`): Leg 4 (1 unit = 30 kOhm, `i=2`) + Leg 5 (2 parallel units = 15 kOhm, `i=6..7`)
    pitch_y = 3_000  # 1.0 um poly + 2.0 um spacing (>= 1.16 um clear between RESISTOR boxes -> HRES.1 clean!)

    def build_series_meander(
        leg_idx: int,
        col_x0: int,
        row_start: int,
        n_seg: int,
    ) -> tuple[tuple[int, int], tuple[int, int]]:
        terms = [draw_hres_unit(p, col_x0, 81_000 + (row_start + s) * pitch_y) for s in range(n_seg)]
        # Connect segments in serpentine order from bottom (`s=0`) to top (`s=n_seg-1`):
        # For `s=0`: free bottom terminal is `A` (left); `B` (right) connects to `s=1`'s `B` (right), etc.
        for s in range(n_seg - 1):
            if s % 2 == 0:
                p0, p1 = terms[s][1], terms[s + 1][1]  # right turn
            else:
                p0, p1 = terms[s][0], terms[s + 1][0]  # left turn
            p.route(L_M1, [p0, p1], 440)
            n_curr = f"leg_bot_{leg_idx}" if s == 0 else f"leg{leg_idx}_m{s}"
            n_mid = f"leg{leg_idx}_m{s + 1}"
            if s % 2 == 0:
                spice_lines.append(f"Rleg{leg_idx}_s{s} {n_curr} {n_mid} VSS ppolyf_u_1k_6p0 W=1u L=30u")
            else:
                spice_lines.append(f"Rleg{leg_idx}_s{s} {n_curr} {n_mid} VSS ppolyf_u_1k_6p0 W=1u L=30u")
        last_s = n_seg - 1
        n_prev = f"leg_bot_{leg_idx}" if n_seg == 1 else f"leg{leg_idx}_m{last_s}"
        spice_lines.append(f"Rleg{leg_idx}_s{last_s} {n_prev} PUMP_OUT VSS ppolyf_u_1k_6p0 W=1u L=30u")
        bot_pt = terms[0][0]
        top_pt = terms[last_s][1] if (last_s % 2 == 0) else terms[last_s][0]
        return bot_pt, top_pt

    leg_endpoints: dict[int, tuple[tuple[int, int], tuple[int, int]]] = {}
    leg_endpoints[0] = build_series_meander(0, 33_000, 0, 16)
    leg_endpoints[1] = build_series_meander(1, 76_000, 0, 8)
    leg_endpoints[2] = build_series_meander(2, 76_000, 9, 4)
    leg_endpoints[3] = build_series_meander(3, 76_000, 14, 2)
    leg_endpoints[4] = build_series_meander(4, 118_000, 2, 1)

    # Leg 5: 2 parallel 30 kOhm units = 15 kOhm
    p5_a0, p5_b0 = draw_hres_unit(p, 118_000, 81_000 + 6 * pitch_y)
    p5_a1, p5_b1 = draw_hres_unit(p, 118_000, 81_000 + 7 * pitch_y)
    p.route(L_M1, [p5_a0, p5_a1], 440)
    p.route(L_M1, [p5_b0, p5_b1], 440)
    spice_lines.append("Rleg5_p0 leg_bot_5 PUMP_OUT VSS ppolyf_u_1k_6p0 W=1u L=30u")
    spice_lines.append("Rleg5_p1 leg_bot_5 PUMP_OUT VSS ppolyf_u_1k_6p0 W=1u L=30u")
    leg_endpoints[5] = (p5_a0, p5_b1)

    # 9. Connect each leg's `top_pt` (M1) -> horizontal M3 `PUMP_OUT` spine (`y = 134_500`) via dedicated vertical M2 track,
    #    and each leg's `bot_pt` (M1) -> `leg_bot_m2[k]` (`y ~ 68_860`) via dedicated non-overlapping M2/M3 tracks!
    #    Choose distinct X vertical M2 tracks outside resistor contact columns (`32.57, 63.43, 75.57, 106.43, 117.57, 148.43 um`)
    #    and >= 2.0 um clear of all `cas_d[0]` (`35.0, 54.6, 74.2, 93.8, 113.4, 133.0 um`):
    top_m2_xs = {
        0: 27_500,   # left of Col W
        1: 65_800,   # gap Col W..C
        2: 67_200,   # gap Col W..C
        3: 68_600,   # gap Col W..C
        4: 152_000,  # right of Col E
        5: 150_400,  # right of Col E
    }
    bot_m2_xs = {
        0: 29_500,   # left of Col W
        1: 70_000,   # gap Col W..C
        2: 71_400,   # gap Col W..C (2.8 um clear of cas_d[2]=74.2u!)
        3: 72_600,   # gap Col W..C (1.6 um clear of cas_d[2]=74.2u!)
        4: 108_600,  # gap Col C..E (4.8 um clear of cas_d[4]=113.4u!)
        5: 110_400,  # gap Col C..E (3.0 um clear of cas_d[4]=113.4u!)
    }
    bot_m3_ys = [69_200 + k * 950 for k in range(6)]

    for k in range(6):
        b_pt, t_pt = leg_endpoints[k]
        tx = top_m2_xs[k]
        # Connect `t_pt` (M1) -> `(tx, t_pt[1])` on M3? Wait: `t_pt` can step to M2 right at `t_pt`, or route horizontally on M3!
        # Stepping `t_pt` (M1) -> Via1+Via2 -> M3 at `t_pt`, then horizontally on M3 at `t_pt[1]` (unique row Y for every `t_pt`!)
        # to `(tx, t_pt[1])`, then M2 vertically from `(tx, t_pt[1])` up to `(tx, 134_500)` -> Via2 to `PUMP_OUT` M3 spine!
        # Let's verify all 6 `t_pt[1]` values are distinct:
        #   Leg 0: row 15 (`126.5u`), Leg 1: row 7 (`102.5u`), Leg 2: row 12 (`117.5u`), Leg 3: row 15 (`126.5u` in Col C -> goes left to 69.5u,
        #   while Leg 0 row 15 in Col W is `t_pt = terms[15][0]` at `32.57u` going left to `29.5u` — completely disjoint X spans!),
        #   Leg 4: row 2 (`87.5u`), Leg 5: row 7 (`102.5u` in Col E at `148.43u` going right to `150.0u`, disjoint from Leg 1 in Col C!).
        p.via_stack(t_pt[0], t_pt[1], 34, 42, pad=580)
        p.route(L_M3, [t_pt, (tx, t_pt[1])], 420)
        p.via_stack(tx, t_pt[1], 36, 42, pad=580)
        p.route(L_M2, [(tx, t_pt[1]), (tx, 134_500)], 440)
        p.via_stack(tx, 134_500, 36, 42, pad=620)

        # Connect `b_pt` (M1) -> Via1+Via2 -> M3 at `b_pt`, horizontally on M3 to `(bx, b_pt[1])`,
        # then M2 vertically down to `(bx, bot_m3_ys[k])`, horizontally on M3 to `(leg_bot_m2[k][0], bot_m3_ys[k])`,
        # then M2 down to `leg_bot_m2[k]`!
        # Check `b_pt[1]` values:
        #   Leg 0: row 0 (`81.5u` at `32.57u` -> `31.0u`), Leg 1: row 0 (`81.5u` at `75.57u` -> `71.0u`, disjoint!),
        #   Leg 2: row 9 (`108.5u` at `75.57u` -> `72.5u`), Leg 3: row 14 (`123.5u` at `75.57u` -> `74.0u`),
        #   Leg 4: row 2 (`87.5u` at `117.57u` -> `113.5u`, disjoint from Leg 4 `t_pt` at `148.43u` -> `151.5u`!),
        #   Leg 5: row 6 (`99.5u` at `117.57u` -> `115.5u`).
        bx = bot_m2_xs[k]
        my = bot_m3_ys[k]
        cas_d = leg_bot_m2[k]
        p.via_stack(b_pt[0], b_pt[1], 34, 42, pad=580)
        p.route(L_M3, [b_pt, (bx, b_pt[1])], 420)
        p.via_stack(bx, b_pt[1], 36, 42, pad=580)
        p.route(L_M2, [(bx, b_pt[1]), (bx, my)], 440)
        p.via_stack(bx, my, 36, 42, pad=580)
        p.route(L_M3, [(bx, my), (cas_d[0], my)], 420)
        p.via_stack(cas_d[0], my, 36, 42, pad=580)
        p.route(L_M2, [(cas_d[0], my), cas_d], 440)

    # 10. Density fill (keeping M4 open under horizontal M5 PG bars and M5 open over vertical M4 PG trunks!)
    m4_pg_open = db.Region(db.Box(22_000, 13_000, 158_320, 28_000)) + db.Region(db.Box(22_000, 152_320, 158_320, 167_320))
    m5_pg_open = (
        db.Region(db.Box(7_000, 29_000, 21_000, 151_320))
        + db.Region(db.Box(159_320, 29_000, 173_320, 86_000))
        + db.Region(db.Box(159_320, 94_000, 173_320, 151_320))
    )
    pin_boxes_by_layer: dict[int, list[db.Box]] = {
        46: [*vss_m4_boxes, *vdd_m4_boxes],
        81: [*vss_m5_boxes, *vdd_m5_boxes],
    }
    for sp in signal_pins:
        pin_boxes_by_layer.setdefault(sp["gds_layer"], []).append(sp["box"])
    densities = add_density_fill(
        ly,
        top,
        db.Box(0, 0, MACRO_W, MACRO_H),
        pin_boxes_by_layer,
        {46: m4_pg_open.sized(2_500), 81: m5_pg_open.sized(2_500)},
    )

    gds_path = out_dir / "gds" / f"{MACRO}.gds"
    sv_opts = db.SaveLayoutOptions()
    sv_opts.gds2_write_timestamps = False
    ly.write(str(gds_path), sv_opts)

    # 11. Write LEF with clean Metal4/Metal5 PG Via4 landing windows & ANTENNAGATEAREA on digital inputs
    full_box = db.Region(db.Box(0, 0, MACRO_W, MACRO_H))
    m2_pin_reg = db.Region()
    m4_pin_reg = db.Region()
    m5_pin_reg = db.Region()
    for b in (*vss_m4_boxes, *vdd_m4_boxes):
        m4_pin_reg.insert(b)
    for b in (*vss_m5_boxes, *vdd_m5_boxes):
        m5_pin_reg.insert(b)
    for sp in signal_pins:
        if sp["gds_layer"] == 36:
            m2_pin_reg.insert(sp["box"])
        elif sp["gds_layer"] == 46:
            m4_pin_reg.insert(sp["box"])

    lef_lines = [
        "VERSION 5.7 ;",
        "  NOWIREEXTENSIONATPIN ON ;",
        '  DIVIDERCHAR "/" ;',
        '  BUSBITCHARS "[]" ;',
        f"MACRO {MACRO}",
        "  CLASS BLOCK ;",
        f"  FOREIGN {MACRO} 0.000 0.000 ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {um_str(MACRO_W)} BY {um_str(MACRO_H)} ;",
        "  SYMMETRY X Y R90 ;",
        "  PIN VDD",
        "    DIRECTION INOUT ;",
        "    USE POWER ;",
        "    PORT",
        "      LAYER Metal5 ;",
        *(f"        RECT {um_str(b.left)} {um_str(b.bottom)} {um_str(b.right)} {um_str(b.top)} ;" for b in vdd_m5_boxes),
        "    END",
        "    PORT",
        "      LAYER Metal4 ;",
        *(f"        RECT {um_str(b.left)} {um_str(b.bottom)} {um_str(b.right)} {um_str(b.top)} ;" for b in vdd_m4_boxes),
        "    END",
        "  END VDD",
        "  PIN VSS",
        "    DIRECTION INOUT ;",
        "    USE GROUND ;",
        "    PORT",
        "      LAYER Metal5 ;",
        *(f"        RECT {um_str(b.left)} {um_str(b.bottom)} {um_str(b.right)} {um_str(b.top)} ;" for b in vss_m5_boxes),
        "    END",
        "    PORT",
        "      LAYER Metal4 ;",
        *(f"        RECT {um_str(b.left)} {um_str(b.bottom)} {um_str(b.right)} {um_str(b.top)} ;" for b in vss_m4_boxes),
        "    END",
        "  END VSS",
    ]
    for sp in signal_pins:
        b = sp["box"]
        lef_lines.extend(
            [
                f"  PIN {sp['name']}",
                f"    DIRECTION {sp['direction']} ;",
                "    USE SIGNAL ;",
            ]
        )
        if sp["antenna_gate"] is not None:
            lef_lines.append(f"    ANTENNAGATEAREA {sp['antenna_gate']:.6f} ;")
        if sp["antenna_diff"] is not None:
            lef_lines.append(f"    ANTENNADIFFAREA {sp['antenna_diff']:.6f} ;")
        lef_lines.extend(
            [
                "    PORT",
                f"      LAYER {sp['layer']} ;",
                f"        RECT {um_str(b.left)} {um_str(b.bottom)} {um_str(b.right)} {um_str(b.top)} ;",
                "    END",
                f"  END {sp['name']}",
            ]
        )

    obs_regions = {
        "Metal1": full_box,
        "Metal2": (full_box - m2_pin_reg).merged(),
        "Metal3": full_box,
        "Metal4": (full_box - (m4_pin_reg + m4_pg_open)).merged(),
        "Metal5": (full_box - (m5_pin_reg + m5_pg_open)).merged(),
    }
    lef_lines.append("  OBS")
    for mname in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5"):
        lef_lines.extend(region_to_lef_rects(obs_regions[mname], mname))
    lef_lines.extend(["  END", f"END {MACRO}", "END LIBRARY", ""])
    lef_path = out_dir / "lef" / f"{MACRO}.lef"
    lef_path.write_text("\n".join(lef_lines), encoding="utf-8")

    # 12. Write SPICE netlist (`VDD VSS PUMP_OUT load_sel[0]..load_sel[5]`)
    spice_path = out_dir / "spice" / f"{MACRO}.spice"
    spice_header = f".subckt {MACRO} VDD VSS PUMP_OUT " + " ".join(f"load_sel[{k}]" for k in range(6))
    spice_path.write_text(
        "* SPDX-License-Identifier: Apache-2.0\n"
        f"* Deep Foundry gf180mcu.lvs transistor/resistor/diode netlist for `{MACRO}`\n"
        + spice_header
        + "\n"
        + "\n".join(spice_lines)
        + "\n.ends\n",
        encoding="utf-8",
    )

    # 13. Write Liberty (`.lib`) matched to `gf180mcu_fd_sc_mcu7t5v0` 5.0 V headers
    area_um2 = (MACRO_W / 1000.0) * (MACRO_H / 1000.0)
    lib_lines = [
        "/* SPDX-License-Identifier: Apache-2.0 */",
        f"library ({MACRO}) {{",
        "    technology (cmos) ;",
        "    delay_model : table_lookup ;",
        '    time_unit : "1ns" ;',
        '    voltage_unit : "1V" ;',
        '    current_unit : "1mA" ;',
        "    capacitive_load_unit (1, pf) ;",
        '    pulling_resistance_unit : "1ohm" ;',
        '    leakage_power_unit : "1uW" ;',
        "    input_threshold_pct_fall : 50.0 ;",
        "    input_threshold_pct_rise : 50.0 ;",
        "    output_threshold_pct_fall : 50.0 ;",
        "    output_threshold_pct_rise : 50.0 ;",
        "    slew_derate_from_library : 0.5 ;",
        "    slew_lower_threshold_pct_fall : 30.0 ;",
        "    slew_lower_threshold_pct_rise : 30.0 ;",
        "    slew_upper_threshold_pct_fall : 70.0 ;",
        "    slew_upper_threshold_pct_rise : 70.0 ;",
        "    nom_process : 1.0 ;",
        "    nom_temperature : 25.0 ;",
        "    nom_voltage : 5.0 ;",
        "    voltage_map (VDD, 5.0) ;",
        "    voltage_map (VSS, 0.0) ;",
        "    type (bus_load_sel_6) {",
        "        base_type : array ;",
        "        data_type : bit ;",
        "        bit_width : 6 ;",
        "        bit_from : 5 ;",
        "        bit_to : 0 ;",
        "        downto : true ;",
        "    }",
        f"    cell ({MACRO}) {{",
        "        dont_touch : true ;",
        "        dont_use : true ;",
        "        is_macro_cell : true ;",
        f"        area : {area_um2:.3f} ;",
        "        pg_pin (VDD) {",
        "            pg_type : primary_power ;",
        '            voltage_name : "VDD" ;',
        "        }",
        "        pg_pin (VSS) {",
        "            pg_type : primary_ground ;",
        '            voltage_name : "VSS" ;',
        "        }",
        "        pin (PUMP_OUT) {",
        "            direction : inout ;",
        '            related_power_pin : "VDD" ;',
        '            related_ground_pin : "VSS" ;',
        "            capacitance : 0.020 ;",
        "        }",
        "        bus (load_sel) {",
        "            bus_type : bus_load_sel_6 ;",
        "            direction : input ;",
        '            related_power_pin : "VDD" ;',
        '            related_ground_pin : "VSS" ;',
    ]
    for k in range(5, -1, -1):
        lib_lines.extend(
            [
                f"            pin (load_sel[{k}]) {{",
                "                direction : input ;",
                "                capacitance : 0.025 ;",
                "                max_transition : 1.5 ;",
                "            }",
            ]
        )
    lib_lines.extend(["        }", "    }", "}", ""])
    lib_path = out_dir / "lib" / f"{MACRO}.lib"
    lib_path.write_text("\n".join(lib_lines), encoding="utf-8")

    # 14. Write Verilog synthesis blackbox, powered netlist stub, and cocotb behavioral model
    vh_path = out_dir / "vh" / f"{MACRO}.v"
    vh_path.write_text(
        """// SPDX-License-Identifier: Apache-2.0
`default_nettype none
(* blackbox *)
module charge_pump_load_macro (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    inout  wire       PUMP_OUT,
    input  wire [5:0] load_sel
);
endmodule
`default_nettype wire
""",
        encoding="utf-8",
    )

    pp_path = out_dir / "vh" / f"{MACRO}__pp.v"
    pp_path.write_text(
        """// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module charge_pump_load_macro (
    inout  wire       VDD,
    inout  wire       VSS,
    inout  wire       PUMP_OUT,
    input  wire [5:0] load_sel
);
endmodule
""",
        encoding="utf-8",
    )

    behav_path = out_dir / "vh" / f"{MACRO}_behav.v"
    behav_path.write_text(
        """// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module charge_pump_load_macro (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    inout  wire       PUMP_OUT,
    input  wire [5:0] load_sel
);
    wire _unused = &{1'b0, load_sel};
endmodule
`default_nettype wire
""",
        encoding="utf-8",
    )

    outputs = {
        p_out.relative_to(out_dir).as_posix(): sha256_bytes(p_out.read_bytes())
        for p_out in (gds_path, lef_path, lib_path, vh_path, pp_path, behav_path, spice_path)
    }
    prov = {
        "macro": MACRO,
        "size_um": [MACRO_W / 1000.0, MACRO_H / 1000.0],
        "legs_kohm": [480, 240, 120, 60, 30, 15],
        "unit_resistor": {"model": "ppolyf_u_1k_6p0", "w_um": 1.0, "l_um": 30.0, "count": 33},
        "cascode_switch": {"model": "nfet_06v0", "w_um": 10.0, "l_um": 0.7, "fingers": 2, "legs": 6},
        "input_antenna_ties": {"type": "nplus_reverse_diffusion", "area_um2": 4.0, "count": 6},
        "density_pct": densities,
        "generated_outputs_sha256": outputs,
    }
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    return outputs


def verify_drc_and_lvs(out_dir: Path, pdk_root: Path, docker_image: str = "klayout-drc:0.30.12") -> dict:
    pdk_gf = (pdk_root / "gf180mcuD").resolve()
    gds_path = out_dir / "gds" / f"{MACRO}.gds"
    sp_path = out_dir / "spice" / f"{MACRO}.spice"

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        shutil.copy2(gds_path, tdp / gds_path.name)
        shutil.copy2(sp_path, tdp / sp_path.name)

        # 1. Stock open_pdks KLayout DRC + Antenna + Density (`decks=all,-cup`, `run_mode=deep`)
        drc_cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{pdk_gf}:/pdk:ro",
            "-v",
            f"{tdp}:/work",
            docker_image,
            "klayout",
            "-b",
            "-r",
            "/pdk/libs.tech/klayout/tech/drc/gf180mcu.drc",
            "-rd",
            f"input=/work/{gds_path.name}",
            "-rd",
            "report=/work/drc.lyrdb",
            "-rd",
            f"topcell={MACRO}",
            "-rd",
            "variant=gf180mcuD",
            "-rd",
            "decks=all,-cup",
            "-rd",
            "run_mode=deep",
            "-rd",
            "workers=4",
            "-rd",
            "threads=2",
        ]
        drc_proc = subprocess.run(drc_cmd, capture_output=True, text=True)
        if drc_proc.returncode != 0:
            raise RuntimeError(f"DRC failed (rc={drc_proc.returncode}):\n{drc_proc.stdout[-1500:]}\n{drc_proc.stderr[-1000:]}")
        root = ET.parse(tdp / "drc.lyrdb").getroot()
        items = root.findall(".//items/item")
        if items:
            cats = sorted({(it.findtext("category") or "?").strip() for it in items})
            raise AssertionError(f"DRC/Antenna/Density reported {len(items)} violations: {cats}")

        # 2. Deep Foundry gf180mcu.lvs (+ negative open-pin fault control)
        def run_lvs(sp_name: str, tag: str) -> tuple[bool, str]:
            lvs_cmd = [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{pdk_gf}:/pdk:ro",
                "-v",
                f"{tdp}:/work",
                docker_image,
                "klayout",
                "-b",
                "-r",
                "/pdk/libs.tech/klayout/tech/lvs/gf180mcu.lvs",
                "-rd",
                f"input=/work/{gds_path.name}",
                "-rd",
                f"topcell={MACRO}",
                "-rd",
                f"schematic=/work/{sp_name}",
                "-rd",
                f"report=/work/{tag}.lvsdb",
                "-rd",
                f"target_netlist=/work/{tag}.cir",
                "-rd",
                "variant=D",
                "-rd",
                "metal_level=5LM",
                "-rd",
                "metal_top=11K",
                "-rd",
                "mim_option=B",
                "-rd",
                "poly_res=1k",
                "-rd",
                "combine=true",
                "-rd",
                "top_lvl_pins=true",
                "-rd",
                "run_mode=deep",
            ]
            proc = subprocess.run(lvs_cmd, capture_output=True, text=True)
            log = proc.stdout + proc.stderr
            return ("Netlists match" in log and proc.returncode == 0), log

        matched, pos_log = run_lvs(sp_path.name, "lvs_pos")
        if not matched:
            cir_preview = (tdp / "lvs_pos.cir").read_text()[:5000] if (tdp / "lvs_pos.cir").is_file() else "no .cir"
            raise AssertionError(f"Foundry gf180mcu.lvs FAILED:\n{pos_log[-2000:]}\n--- EXTRACTED .CIR ---\n{cir_preview}")

        bad_sp = tdp / "bad_open.spice"
        bad_sp.write_text(
            sp_path.read_text().replace(
                "Msw_3_f0 cas_mid_3 load_sel[3]",
                "Msw_3_f0 cas_mid_3 load_sel[2]",
            )
        )
        neg_matched, _ = run_lvs(bad_sp.name, "lvs_neg")
        if neg_matched:
            raise AssertionError("Negative fault control falsely matched LVS!")

    return {"drc_antenna_density_violations": 0, "foundry_lvs": "match", "negative_control": "rejected"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--pdk-root", type=Path, default=Path.home() / ".ciel")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    outputs = build_macro(args.out_dir)
    print(f"Built {MACRO}:", json.dumps(outputs, indent=2))
    if args.verify:
        ver = verify_drc_and_lvs(args.out_dir, args.pdk_root)
        print(f"Verified {MACRO}:", json.dumps(ver, indent=2))


if __name__ == "__main__":
    main()
