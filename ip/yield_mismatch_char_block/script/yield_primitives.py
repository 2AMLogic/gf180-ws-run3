#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Grid-exact GF180MCU-D (5LM, 11K Metal5, Option-B 2.0 fF/um^2 MIM, 1k poly)
hierarchical layout & SPICE primitives for `yield_mismatch_char_block`.

All subcells created in the target `klayout.db.Layout` carry the mandatory
`yield_mismatch_char_block__*` prefix so whole-die GDS merge has zero cell-name
collisions across IP blocks.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import klayout.db as db

MACRO = "yield_mismatch_char_block"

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
L_FUSETOP = (75, 0)

L_RES_MK = (110, 5)
L_M1_RES = (110, 11)
L_M2_RES = (110, 12)
L_M3_RES = (110, 13)
L_M4_RES = (110, 14)

L_V5_XTOR = (112, 1)
L_DIODE_MK = (115, 5)
L_CAP_MK = (117, 5)
L_MIM_L_MK = (117, 10)
L_MOS_CAP_MK = (166, 5)
L_LVPWELL = (204, 0)

L_M2_LBL = (36, 10)
L_M3_LBL = (42, 10)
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


def spice_u(nm: int) -> str:
    s = f"{nm // 1000}.{nm % 1000:03d}".rstrip("0").rstrip(".")
    return f"{s}u"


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
    """Grid-exact integer-nm shape helper."""

    def __init__(self, layout: db.Layout, cell: db.Cell, offset: tuple[int, int] = (0, 0)):
        self.layout = layout
        self.cell = cell
        self.offset = offset

    def box(self, layer: tuple[int, int] | int, x0: int, y0: int, x1: int, y1: int) -> db.Box:
        info = layer if isinstance(layer, tuple) else (layer, 0)
        dx, dy = self.offset
        b = db.Box(min(x0, x1) + dx, min(y0, y1) + dy, max(x0, x1) + dx, max(y0, y1) + dy)
        self.cell.shapes(self.layout.layer(*info)).insert(b)
        return b

    def square(self, layer: tuple[int, int] | int, cx: int, cy: int, size: int) -> db.Box:
        h = size // 2
        return self.box(layer, cx - h, cy - h, cx + h, cy + h)

    def wire(
        self,
        layer: tuple[int, int] | int,
        p0: tuple[int, int],
        p1: tuple[int, int],
        width: int,
    ) -> db.Box:
        x0, y0 = p0
        x1, y1 = p1
        if x0 != x1 and y0 != y1:
            raise ValueError(f"Non-orthogonal wire {p0} -> {p1}")
        h = width // 2
        return self.box(layer, min(x0, x1) - h, min(y0, y1) - h, max(x0, x1) + h, max(y0, y1) + h)

    def route(self, layer: tuple[int, int] | int, pts: list[tuple[int, int]], width: int) -> None:
        for a, b in zip(pts, pts[1:]):
            self.wire(layer, a, b, width)

    def label(self, text: str, x: int, y: int, layer: tuple[int, int]) -> None:
        dx, dy = self.offset
        self.cell.shapes(self.layout.layer(*layer)).insert(db.Text(text, db.Trans(x + dx, y + dy)))

    def via_stack(self, cx: int, cy: int, lo_metal: int, hi_metal: int, pad: int = 560) -> None:
        order = [34, 36, 42, 46, 81]
        vias = [35, 38, 40, 41]
        i0, i1 = sorted((order.index(lo_metal), order.index(hi_metal)))
        for idx in range(i0, i1 + 1):
            m = order[idx]
            mpad = max(pad, 680) if m == 81 else pad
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


# ---------------------------------------------------------------------------
# Hierarchical Density Fill Helper (`DCF.*`, `DPF.*`, `DM*` compliant)
# ---------------------------------------------------------------------------


def _build_full_grid(extent: db.Box, size: int, keep: int, margin: int = 1_600) -> db.Region:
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


def add_hierarchical_fill(
    layout: db.Layout,
    target_cell: db.Cell,
    fill_cell_name: str,
    extent: db.Box,
    *,
    margin: int = 2_000,
    exclude_boxes: list[db.Box] | None = None,
    pin_boxes_by_layer: dict[int, list[db.Box]] | None = None,
    extra_metal_keepouts: dict[int, db.Region] | None = None,
    target_metal_frac: float = 0.37,
) -> dict[str, int]:
    """Insert DRC-clean dummy COMP, Poly2, and Metal1..5 fill into `fill_cell_name`
    and instantiate it in `target_cell`. Returns added dummy area (nm^2) per layer.
    `exclude_boxes` allows top-level fill to skip pre-filled hierarchical child boxes
    without flattening them!
    """
    fill = layout.create_cell(fill_cell_name)
    excl_reg = db.Region()
    for b in exclude_boxes or []:
        excl_reg.insert(b)
    if not excl_reg.is_empty():
        excl_reg = excl_reg.sized(3_000).merged()

    pin_blockers: dict[int, db.Region] = {}
    for mnum, boxes in (pin_boxes_by_layer or {}).items():
        reg = db.Region()
        for b in boxes:
            reg.insert(b)
        pin_blockers[mnum] = reg.sized(2_500).merged()

    def layer_reg_outside_excl(lyr: tuple[int, int]) -> db.Region:
        r = db.Region(target_cell.begin_shapes_rec(layout.layer(*lyr)))
        if not excl_reg.is_empty():
            r = r - excl_reg
        return r.merged()

    comp_blocker = excl_reg.dup()
    for lyr, halo in (
        (L_COMP, 3_800),
        (L_POLY2, 1_800),
        (L_NWELL, 1_600),
        (L_LVPWELL, 1_600),
        (L_DUALGATE, 1_600),
        (L_RES_MK, 3_800),
    ):
        reg = layer_reg_outside_excl(lyr)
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
        reg = layer_reg_outside_excl(lyr)
        if not reg.is_empty():
            poly_blocker += reg.sized(halo)
    poly_blocker = poly_blocker.merged()

    poly_sq, comp_sq = 4_600, 4_200
    inset = (poly_sq - comp_sq) // 2
    base_poly_grid = _build_full_grid(extent, poly_sq, 1_600, margin=margin)
    poly_reg = base_poly_grid.not_interacting(poly_blocker)
    comp_from_poly = poly_reg.sized(-inset)
    comp_only_cand = base_poly_grid.sized(-inset).not_interacting(comp_blocker).not_interacting(poly_reg.sized(400))
    comp_reg = (comp_from_poly + comp_only_cand).merged()
    fine_comp_grid = _build_full_grid(extent, 2_200, 2_000, margin=margin)
    comp_blk2 = (comp_blocker + comp_reg.sized(1_950) + poly_reg.sized(1_950)).merged()
    comp_reg = (comp_reg + fine_comp_grid.not_interacting(comp_blk2)).merged()

    insert_region_sorted(fill.shapes(layout.layer(*L_COMP_DUMMY)), comp_reg)
    insert_region_sorted(fill.shapes(layout.layer(*L_POLY2_DUMMY)), poly_reg)

    added_areas: dict[str, int] = {
        "COMP": comp_reg.area(),
        "Poly2": poly_reg.area(),
    }

    fusetop_blk = layer_reg_outside_excl(L_FUSETOP)
    if not fusetop_blk.is_empty():
        fusetop_blk = fusetop_blk.sized(6_400).merged()

    grid_6k = _build_full_grid(extent, 6_000, 1_200, margin=margin)
    grid_2p6 = _build_full_grid(extent, 2_600, 1_100, margin=margin)
    avail_area = max(1, extent.area() - excl_reg.area())

    for mname, mnum, mdummy in METAL_DUMMIES:
        drawn = layer_reg_outside_excl((mnum, 0))
        extra = (extra_metal_keepouts or {}).get(mnum, db.Region())
        pblk = pin_blockers.get(mnum, db.Region())
        blocker = (drawn.sized(2_200) + excl_reg + fusetop_blk + pblk + extra).merged()
        placed = db.Region()
        for g in (grid_6k, grid_2p6):
            if drawn.area() + placed.area() >= int(target_metal_frac * avail_area):
                break
            cur_blk = (blocker + placed.sized(1_050)).merged()
            placed = (placed + g.not_interacting(cur_blk)).merged()
        insert_region_sorted(fill.shapes(layout.layer(*mdummy)), placed)
        added_areas[mname] = placed.area()

    target_cell.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
    return added_areas


# ---------------------------------------------------------------------------
# Imported `gf180mcu_fd_sc_mcu7t5v0` Standard-Cell Library Wrapper
# ---------------------------------------------------------------------------


class StdCellLibrary5V:
    """Imports selected `gf180mcu_fd_sc_mcu7t5v0` cells into `target_layout` with
    `yield_mismatch_char_block__sc_*` cell names, pre-validated bare-Via1 pin centers,
    and renamed CDL `.SUBCKT` netlists for 100% deep Foundry `gf180mcu.lvs` match.
    """

    CELLS = (
        "inv_1",
        "inv_2",
        "inv_4",
        "buf_2",
        "buf_4",
        "nand2_1",
        "nor2_1",
        "and2_1",
        "or2_1",
        "xor2_1",
        "xnor2_1",
        "mux2_1",
        "dffrnq_1",
        "antenna",
        "filltie",
    )

    # Exact V1.3-clean bare-Via1 landing coordinates (nm) chosen so all pins within any
    # multi-input cell have >= 835 nm X separation (zero adjacent Metal2 M2.2a conflicts!),
    # and `inv_1` places `I` at y=1900 (north exit) and `ZN` at y=900 (south exit).
    PIN_LANDINGS_NM: dict[str, dict[str, tuple[int, int]]] = {
        "inv_1": {"I": (870, 1_900), "ZN": (1_430, 900)},
        "inv_2": {"I": (850, 1_910), "ZN": (2_530, 1_900)},
        "inv_4": {"I": (1_160, 1_945), "ZN": (2_520, 1_915)},
        "buf_2": {"I": (1_175, 1_885), "Z": (3_640, 1_800)},
        "buf_4": {"I": (1_385, 1_930), "Z": (4_760, 1_890)},
        "nand2_1": {"A2": (815, 1_625), "A1": (1_650, 1_630), "ZN": (2_485, 1_300)},
        "nor2_1": {"A2": (855, 2_600), "ZN": (1_415, 950), "A1": (2_600, 1_960)},
        "and2_1": {"A1": (840, 2_175), "A2": (1_960, 2_455), "Z": (3_660, 1_965)},
        "or2_1": {"A1": (870, 1_975), "A2": (1_960, 2_540), "Z": (3_965, 1_800)},
        "xor2_1": {"A2": (1_220, 2_010), "A1": (2_945, 1_960), "Z": (5_880, 1_900)},
        "xnor2_1": {"A1": (2_015, 1_640), "A2": (3_380, 2_520), "ZN": (6_435, 1_600)},
        "mux2_1": {"Z": (350, 1_960), "I1": (2_520, 1_960), "S": (3_600, 2_570), "I0": (5_040, 1_945)},
        "dffrnq_1": {"CLK": (925, 1_960), "D": (3_405, 1_960), "RN": (15_475, 840), "Q": (18_690, 1_965)},
        "antenna": {"I": (305, 1_760)},
        "filltie": {},
    }

    def __init__(self, target_layout: db.Layout, pdk_root: Path):
        self.layout = target_layout
        sc_root = (pdk_root / "gf180mcuD" / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0").resolve()
        src_gds = sc_root / "gds" / "gf180mcu_fd_sc_mcu7t5v0.gds"
        src_lef = (sc_root / "lef" / "gf180mcu_fd_sc_mcu7t5v0.lef").read_text(encoding="utf-8")
        src_cdl = (sc_root / "cdl" / "gf180mcu_fd_sc_mcu7t5v0.cdl").read_text(encoding="utf-8")

        src_ly = db.Layout()
        src_ly.read(str(src_gds))

        self.cells: dict[str, db.Cell] = {}
        self.width_nm: dict[str, int] = {}
        self.pins_nm: dict[str, dict[str, tuple[int, int]]] = {}
        self.cdl_ports: dict[str, list[str]] = {}
        self.spice_subckts: list[str] = []

        for short in self.CELLS:
            orig_name = f"gf180mcu_fd_sc_mcu7t5v0__{short}"
            new_name = f"{MACRO}__sc_{short}"

            # Copy shapes (excluding PR_bndry (0,0) and (63,63) so only top macro has PR_bndry)
            sc_src = src_ly.cell(orig_name)
            if sc_src is None:
                raise RuntimeError(f"Missing {orig_name} in {src_gds}")
            dst = target_layout.create_cell(new_name)
            for li in src_ly.layer_indices():
                info = src_ly.get_info(li)
                if (info.layer, info.datatype) in ((0, 0), (63, 63)):
                    continue
                if short == "antenna" and (info.layer, info.datatype) == (115, 5):
                    # Omit DIODE_MK (115, 5) so `antenna.rb` still counts the physical `n+`/`p+`
                    # reverse diffusions (`0` ANT violations) without `gf180mcu.lvs` promoting
                    # row-merged well diodes into parent cells!
                    continue
                dst_li = target_layout.layer(info.layer, info.datatype)
                for sh in sc_src.shapes(li).each():
                    dst.shapes(dst_li).insert(sh)
            self.cells[short] = dst

            # Parse LEF size & V1.3-valid bare-Via1 pin centers
            m_lef = re.search(rf"MACRO {orig_name}\b.*?END {orig_name}", src_lef, re.S)
            if not m_lef:
                raise RuntimeError(f"Missing {orig_name} in LEF")
            blk = m_lef.group(0)
            sz = re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", blk)
            assert sz is not None
            self.width_nm[short] = int(round(float(sz.group(1)) * 1000))
            self.pins_nm[short] = dict(self.PIN_LANDINGS_NM[short])

            # Parse CDL subcircuit
            m_cdl = re.search(rf"^\.SUBCKT\s+{orig_name}\b.*?(?=^\.ENDS)", src_cdl, re.M | re.S | re.I)
            if not m_cdl:
                raise RuntimeError(f"Missing {orig_name} in CDL")
            raw_lines = [ln.strip() for ln in m_cdl.group(0).strip().splitlines() if ln.strip()]
            hdr_tokens = raw_lines[0].split()
            ports = hdr_tokens[2:]
            self.cdl_ports[short] = ports
            sub_lines = [f".subckt {new_name} " + " ".join(ports)]
            if short != "antenna":
                # Note: `gf180mcu.lvs` excludes `v5_xtor` cells from `diode_nd2ps_06v0` / `diode_pd2nw_06v0`
                # extraction, so `gf180mcu_fd_sc_mcu7t5v0__antenna` extracts as an empty subckt (just like `filltie`).
                sub_lines.extend(raw_lines[1:])
            sub_lines.append(".ends")
            self.spice_subckts.append("\n".join(sub_lines))

    def lift_pin_to_m2(self, p: Pen, cell_x: int, cell_y: int, short: str, pin_name: str) -> tuple[int, int]:
        """Drop a bare 260 nm Via1 inside the standard cell's Metal1 pin rect and
        place a 460 nm Metal2 pad on top (never touching adjacent Metal1 OBS).
        """
        rx, ry = self.pins_nm[short][pin_name]
        px, py = cell_x + rx, cell_y + ry
        p.square(L_VIA1, px, py, 260)
        p.square(L_M2, px, py, 460)
        return px, py


# ---------------------------------------------------------------------------
# Subcell 1: `yield_mismatch_char_block__kelv_sw8` (`42.0 x 26.0 um` 8-Wire 06v0 Switch)
# ---------------------------------------------------------------------------

KELV_NAMES = ("F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4")
KELV_SW_W = 42_000
KELV_SW_H = 26_000
KELV_SW_YS = {
    "VSS": 1_800,
    "grp_in": 3_100,
    "F1": 6_300,
    "S1": 8_100,
    "F2": 9_900,
    "S2": 11_700,
    "F3": 14_300,
    "S3": 16_100,
    "F4": 17_900,
    "S4": 19_700,
    "idx_in": 22_900,
    "VDD": 24_200,
}


def build_kelv_sw8_cell(ly: db.Layout) -> tuple[db.Cell, list[str]]:
    """Build 8-channel 6.0 V CMOS transmission-gate Kelvin switch + local 2-input AND
    (`en = grp_in & idx_in`, `en_b = ~en`).
    Ports: `VDD VSS grp_in idx_in F1 S1 F2 S2 F3 S3 F4 S4 d_f1 d_s1 d_f2 d_s2 d_f3 d_s3 d_f4 d_s4`
    West M3 pins at `x = 1_000`; East M3 pins at `x = 41_000`.
    """
    cname = f"{MACRO}__kelv_sw8"
    existing = ly.cell(cname)
    spice = [
        f".subckt {cname} VDD VSS grp_in idx_in F1 S1 F2 S2 F3 S3 F4 S4 d_f1 d_s1 d_f2 d_s2 d_f3 d_s3 d_f4 d_s4",
        # Local 06v0 NAND2(grp_in, idx_in) -> en_b
        "Mp_nd0 en_b grp_in VDD VDD pfet_06v0 W=4u L=0.6u",
        "Mp_nd1 en_b idx_in VDD VDD pfet_06v0 W=4u L=0.6u",
        "Mn_nd0 n_mid grp_in VSS VSS nfet_06v0 W=3.6u L=0.7u",
        "Mn_nd1 en_b idx_in n_mid VSS nfet_06v0 W=3.6u L=0.7u",
        # Local 06v0 INV(en_b) -> en
        "Mp_inv en en_b VDD VDD pfet_06v0 W=4u L=0.6u",
        "Mn_inv en en_b VSS VSS nfet_06v0 W=3.6u L=0.7u",
    ]
    for kn in KELV_NAMES:
        dn = f"d_{kn.lower()}"
        spice.append(f"Mtg_p_{kn} {dn} en_b {kn} VDD pfet_06v0 W=5u L=0.6u")
        spice.append(f"Mtg_n_{kn} {dn} en {kn} VSS nfet_06v0 W=5u L=0.7u")
    spice.append(".ends")
    if existing is not None:
        return existing, spice

    c = ly.create_cell(cname)
    p = Pen(ly, c)

    # Full-cell 06v0 DUALGATE + upper Nwell
    p.box(L_DUALGATE, 400, 400, KELV_SW_W - 400, KELV_SW_H - 400)
    p.box(L_NWELL, 800, 13_400, KELV_SW_W - 800, KELV_SW_H - 800)

    # VDD Nwell tap bar (`y = 24_200`) & VSS p+ substrate tap bar (`y = 1_800`)
    p.box(L_COMP, 1_200, 23_850, KELV_SW_W - 1_200, 24_550)
    p.box(L_NPLUS, 960, 23_610, KELV_SW_W - 960, 24_790)
    p.contacts_row(1_500, KELV_SW_W - 1_500, 24_200, pitch=1_200)
    p.box(L_M1, 1_000, 23_800, KELV_SW_W - 1_000, 24_600)
    p.box(L_M3, 1_000, 23_800, KELV_SW_W - 1_000, 24_600)
    p.via_stack(1_000, 24_200, 34, 42, pad=620)
    p.via_stack(KELV_SW_W - 1_000, 24_200, 34, 42, pad=620)

    p.box(L_COMP, 1_200, 1_450, KELV_SW_W - 1_200, 2_150)
    p.box(L_PPLUS, 960, 1_210, KELV_SW_W - 960, 2_390)
    p.contacts_row(1_500, KELV_SW_W - 1_500, 1_800, pitch=1_200)
    p.box(L_M1, 1_000, 1_400, KELV_SW_W - 1_000, 2_200)
    p.box(L_M3, 1_000, 1_400, KELV_SW_W - 1_000, 2_200)
    p.via_stack(1_000, 1_800, 34, 42, pad=620)
    p.via_stack(KELV_SW_W - 1_000, 1_800, 34, 42, pad=620)

    # 1. Local NAND2(grp_in, idx_in) at `xl = 2_200`
    #    PMOS (`y = 16_000..20_000`, W=4u, 2 gates L=0.6u, sd=700): c0=VDD, c1=en_b, c2=VDD
    xl_nd = 2_200
    sd_l = 700
    gl_p, gl_n = 600, 700
    w2_p = 3 * sd_l + 2 * gl_p  # 3300
    p.box(L_COMP, xl_nd, 16_000, xl_nd + w2_p, 20_000)
    p.box(L_PPLUS, xl_nd - 240, 15_760, xl_nd + w2_p + 240, 20_240)
    pg1_x0 = xl_nd + sd_l
    pg2_x0 = xl_nd + 2 * sd_l + gl_p
    p.box(L_POLY2, pg1_x0, 14_700, pg1_x0 + gl_p, 20_360)
    p.box(L_POLY2, pg2_x0, 14_700, pg2_x0 + gl_p, 20_360)
    pc0 = xl_nd + sd_l // 2
    pc1 = xl_nd + sd_l + gl_p + sd_l // 2
    pc2 = xl_nd + 2 * sd_l + 2 * gl_p + sd_l // 2
    for cx in (pc0, pc1, pc2):
        p.contacts_col(cx, 16_200, 19_800)
        p.box(L_M1, cx - 180, 16_000, cx + 180, 20_000)
    p.box(L_M1, pc0 - 180, 20_000, pc0 + 180, 24_200)
    p.box(L_M1, pc2 - 180, 20_000, pc2 + 180, 24_200)

    #    NMOS (`y = 5_600..9_200`, W=3.6u, 2 gates L=0.7u, aligned gate centers? Let's align gate centers!)
    pg1_cx = pg1_x0 + gl_p // 2  # 2200 + 700 + 300 = 3200
    pg2_cx = pg2_x0 + gl_p // 2  # 2200 + 1400 + 600 + 300 = 4500 (gap between gates = 1300 - 700 = 600 nm!)
    ng1_x0 = pg1_cx - gl_n // 2  # 2850
    ng2_x0 = pg2_cx - gl_n // 2  # 4150 (sd_mid = 4150 - 3550 = 600 nm!)
    nx0 = ng1_x0 - 700           # 2150
    nx1 = ng2_x0 + gl_n + 700    # 5550
    p.box(L_COMP, nx0, 5_600, nx1, 9_200)
    p.box(L_NPLUS, nx0 - 240, 5_360, nx1 + 240, 9_440)
    # Continuous vertical Poly2 bridges across NMOS & PMOS (`y = 5_240 .. 20_360`) for grp_in (`pg1_cx`) & idx_in (`pg2_cx`)!
    p.box(L_POLY2, ng1_x0, 5_240, ng1_x0 + gl_n, 15_000)
    p.box(L_POLY2, ng2_x0, 5_240, ng2_x0 + gl_n, 15_000)
    for gcx in (pg1_cx, pg2_cx):
        p.box(L_POLY2, gcx - 260, 12_500, gcx + 260, 13_100)
        p.square(L_CONTACT, gcx, 12_800, 220)
        p.box(L_M1, gcx - 240, 12_560, gcx + 240, 13_040)
    nc0 = nx0 + 350
    nc_mid = snap5((ng1_x0 + gl_n + ng2_x0) // 2)
    nc2 = nx1 - 350
    for cx in (nc0, nc_mid, nc2):
        p.contacts_col(cx, 5_800, 9_000)
        p.box(L_M1, cx - 180, 5_600, cx + 180, 9_200)
    p.box(L_M1, nc0 - 180, 1_800, nc0 + 180, 5_600)

    # Wire `grp_in` West M3 `(1_000, 3_100)` -> `(pg1_cx, 3_100)` -> M2 up to `(pg1_cx, 12_800)` -> M1 gate!
    p.route(L_M3, [(1_000, 3_100), (pg1_cx, 3_100)], 440)
    p.via_stack(pg1_cx, 3_100, 36, 42, pad=540)
    p.route(L_M2, [(pg1_cx, 3_100), (pg1_cx, 12_800)], 380)
    p.via_stack(pg1_cx, 12_800, 34, 36, pad=500)

    # Wire `idx_in` West M3 `(1_000, 22_900)` -> `(pg2_cx, 22_900)` -> M2 down to `(pg2_cx, 12_800)` -> M1 gate!
    p.route(L_M3, [(1_000, 22_900), (pg2_cx, 22_900)], 440)
    p.via_stack(pg2_cx, 22_900, 36, 42, pad=540)
    p.route(L_M2, [(pg2_cx, 22_900), (pg2_cx, 12_800)], 380)
    p.via_stack(pg2_cx, 12_800, 34, 36, pad=500)

    # Connect NAND2 output `en_b` (`pc1` on M1 dropped to `y=14_000` below `pc2` + `nc2` on M1 at `y=7_400`)
    # via dedicated M2 column `x_enb = 6_600` up to horizontal M1 `en_b` rail at `y = 22_000` (`x = 6_600 .. 39_600`)!
    x_enb = 6_600
    p.box(L_M1, pc1 - 180, 14_000, pc1 + 180, 16_200)
    p.route(L_M1, [(pc1, 14_000), (x_enb, 14_000)], 380)
    p.via_stack(x_enb, 14_000, 34, 36, pad=500)
    p.route(L_M1, [(nc2, 7_400), (x_enb, 7_400)], 380)
    p.via_stack(x_enb, 7_400, 34, 36, pad=500)
    p.route(L_M2, [(x_enb, 7_400), (x_enb, 22_000)], 400)
    p.via_stack(x_enb, 22_000, 34, 36, pad=500)
    p.route(L_M1, [(x_enb, 22_000), (39_600, 22_000)], 460)

    # 2. Local INV(en_b) -> `en` at `xl_inv = 8_200`
    xl_inv = 8_200
    inv_gcx = xl_inv + 700 + 350  # 9250
    p.box(L_COMP, xl_inv, 16_000, xl_inv + 2_000, 20_000)
    p.box(L_PPLUS, xl_inv - 240, 15_760, xl_inv + 2_240, 20_240)
    p.box(L_POLY2, inv_gcx - 300, 14_700, inv_gcx + 300, 22_300)
    p.box(L_POLY2, inv_gcx - 260, 21_700, inv_gcx + 260, 22_300)
    p.square(L_CONTACT, inv_gcx, 22_000, 220)  # directly contacts M1 `en_b` rail at y=22_000!

    p.box(L_COMP, xl_inv - 50, 5_600, xl_inv + 2_050, 9_200)
    p.box(L_NPLUS, xl_inv - 290, 5_360, xl_inv + 2_290, 9_440)
    p.box(L_POLY2, inv_gcx - 350, 5_240, inv_gcx + 350, 15_000)

    inv_sx = xl_inv + 300
    inv_dx = xl_inv + 1_700
    p.contacts_col(inv_sx, 16_200, 19_800)
    # Hop `inv_sx` (`PMOS.S`) over `en_b` (`Metal1` at `y = 22_000`) on `Metal2` to `VDD` (`y = 24_200`)!
    p.box(L_M1, inv_sx - 180, 16_000, inv_sx + 180, 20_000)
    p.via_stack(inv_sx, 19_600, 34, 36, pad=500)
    p.route(L_M2, [(inv_sx, 19_600), (inv_sx, 24_200)], 400)
    p.via_stack(inv_sx, 24_200, 34, 36, pad=500)
    p.contacts_col(inv_sx, 5_800, 9_000)
    p.box(L_M1, inv_sx - 180, 1_800, inv_sx + 180, 9_200)    # NMOS.S -> VSS

    p.contacts_col(inv_dx, 16_200, 19_800)
    p.contacts_col(inv_dx, 5_800, 9_000)
    # Continuous vertical M1 drain bar (`inv_dx`) down to horizontal M1 `en` rail at `y = 3_900` (`x = inv_dx .. 39_600`)!
    p.box(L_M1, inv_dx - 180, 3_900, inv_dx + 180, 20_000)
    p.route(L_M1, [(inv_dx, 3_900), (39_600, 3_900)], 460)

    # 3. 8 CMOS Transmission Gates (`k = 0..7` at `xl = 13_400 + k * 3_400` -> `13.4 .. 37.2 um`)
    for k, kn in enumerate(KELV_NAMES):
        xl = 13_400 + k * 3_400
        sx = xl + 300
        dx = xl + 1_600
        gcx = xl + 950
        yk = KELV_SW_YS[kn]

        # NMOS (`y = 5_200..10_200`, W=5u, L=0.7u, gate tied to `en` M1 bar at `y = 3_900`)
        p.box(L_COMP, xl, 5_200, xl + 1_900, 10_200)
        p.box(L_NPLUS, xl - 240, 4_960, xl + 2_140, 10_440)
        p.box(L_POLY2, gcx - 350, 3_600, gcx + 350, 10_560)
        p.square(L_CONTACT, gcx, 3_900, 220)
        p.contacts_col(sx, 5_400, 10_000)
        p.contacts_col(dx, 5_400, 10_000)

        # PMOS (`y = 15_800..20_800`, W=5u, L=0.6u, gate tied to `en_b` M1 bar at `y = 22_000`)
        p.box(L_COMP, xl - 50, 15_800, xl + 1_950, 20_800)
        p.box(L_PPLUS, xl - 290, 15_560, xl + 2_190, 21_040)
        p.box(L_POLY2, gcx - 300, 15_440, gcx + 300, 22_300)
        p.square(L_CONTACT, gcx, 22_000, 220)
        p.contacts_col(sx, 16_000, 20_600)
        p.contacts_col(dx, 16_000, 20_600)

        # Vertical M1 S/D straps (`bus[k]` at `sx`, `dut[k]` at `dx`) across `y = 5_200..20_800`
        p.box(L_M1, sx - 180, 5_200, sx + 180, 20_800)
        p.box(L_M1, dx - 180, 5_200, dx + 180, 20_800)

        # Lift `bus[k]` at `(sx, yk)` -> West M3 `(1_000, yk)`, and `dut[k]` at `(dx, yk)` -> East M3 `(41_000, yk)`!
        p.via_stack(sx, yk, 34, 42, pad=540)
        p.route(L_M3, [(1_000, yk), (sx, yk)], 440)
        p.label(kn, 1_000, yk, (42, 10))
        p.via_stack(dx, yk, 34, 42, pad=540)
        p.route(L_M3, [(dx, yk), (KELV_SW_W - 1_000, yk)], 440)
        p.label(f"d_{kn.lower()}", KELV_SW_W - 1_000, yk, (42, 10))

    p.label("VDD", 1_000, 24_200, (42, 10))
    p.label("VSS", 1_000, 1_800, (42, 10))
    p.label("grp_in", 1_000, 3_100, (42, 10))
    p.label("idx_in", 1_000, 22_900, (42, 10))

    return c, spice


# ---------------------------------------------------------------------------
# Reusable Resistor, MIM, MOScap, and Diode Device Primitives
# ---------------------------------------------------------------------------


def draw_ppolyf_u(
    p: Pen,
    x0: int,
    y0: int,
    w_nm: int,
    l_nm: int,
    *,
    dualgate: bool = False,
) -> tuple[tuple[int, int], tuple[int, int]]:
    """Draw `ppolyf_u` (350 Ohm/sq, no `RESISTOR (62,0)`). Returns M1 `(A_xy, B_xy)`."""
    x1, y1 = x0 + l_nm, y0 + w_nm
    cy = snap5((y0 + y1) // 2)
    head_ext = 600
    p.box(L_POLY2, x0 - head_ext, y0, x1 + head_ext, y1)
    p.box(L_RES_MK, x0, y0, x1, y1)
    p.box(L_SAB, x0, y0 - 300, x1, y1 + 300)
    p.box(L_PPLUS, x0 - head_ext - 320, y0 - 320, x1 + head_ext + 320, y1 + 320)
    if dualgate:
        p.box(L_DUALGATE, x0 - head_ext - 500, y0 - 500, x1 + head_ext + 500, y1 + 500)
    ax, bx = x0 - 360, x1 + 360
    p.contacts_col(ax, y0 + 150, y1 - 150)
    p.contacts_col(bx, y0 + 150, y1 - 150)
    p.box(L_M1, ax - 200, y0, ax + 140, y1)
    p.box(L_M1, bx - 140, y0, bx + 200, y1)
    return (ax, cy), (bx, cy)


def draw_ppolyf_u_1k_6p0(
    p: Pen,
    x0: int,
    y0: int,
    w_nm: int,
    l_nm: int,
) -> tuple[tuple[int, int], tuple[int, int]]:
    """Draw `ppolyf_u_1k_6p0` (1,000 Ohm/sq, exact 100 nm `Pplus` overlap of `SAB` per `HRES.10`)."""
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


def draw_option_b_mim(
    p: Pen,
    x0: int,
    y0: int,
    w_nm: int,
    l_nm: int,
    *,
    add_top_m3_tab: bool = True,
) -> dict[str, tuple[int, int]]:
    """Draw Option-B 2.0 fF/um^2 `cap_mim_2f0fF` (`w_nm, l_nm <= 25_000` for `MSLOT5.1`).
    `P1` = bottom plate (`Metal4` -> `bot_m3` outside `FuseTop` so `MIMTM.10` is clean),
    `P2` = top plate (`FuseTop` -> `Via4` -> `Metal5` -> `top_m3` north of `Metal4`).
    """
    m4_enc = 800
    p.box(L_M4, x0 - m4_enc, y0 - m4_enc, x0 + w_nm + m4_enc, y0 + l_nm + m4_enc)
    p.box(L_FUSETOP, x0, y0, x0 + w_nm, y0 + l_nm)
    p.box(L_M5, x0, y0, x0 + w_nm, y0 + l_nm)
    p.box(L_CAP_MK, x0 - m4_enc, y0 - m4_enc, x0 + w_nm + m4_enc, y0 + l_nm + m4_enc)
    p.box(L_MIM_L_MK, x0, y0, x0 + 200, y0 + l_nm)

    margin = 1_000
    pitch = 1_500
    nx = max(2, (w_nm - 2 * margin) // pitch + 1)
    ny = max(2, (l_nm - 2 * margin) // pitch + 1)
    sx = snap5((w_nm - (nx - 1) * pitch) // 2)
    sy = snap5((l_nm - (ny - 1) * pitch) // 2)
    for ix in range(nx):
        for iy in range(ny):
            p.square(L_VIA4, x0 + sx + ix * pitch, y0 + sy + iy * pitch, 260)

    top_x = snap5(x0 + w_nm // 2 - 900)
    top_y = y0 + l_nm - 500
    bot_x = snap5(x0 + w_nm // 2 + 900)
    bot_y = y0 - m4_enc - 1_100
    p.box(L_M4, bot_x - 600, bot_y - 500, bot_x + 600, y0 - m4_enc + 200)
    p.via_stack(bot_x, bot_y, 42, 46, pad=800)

    top_m3 = (top_x, y0 + l_nm + m4_enc + 2_200)
    if add_top_m3_tab:
        p.box(L_M5, top_x - 600, y0 + l_nm - 400, top_x + 600, top_m3[1] + 600)
        p.via_stack(top_m3[0], top_m3[1], 42, 81, pad=800)
    return {"top_m5": (top_x, top_y), "top_m3": top_m3, "bot_m3": (bot_x, bot_y)}


def draw_moscap_nwell_unit(
    p: Pen,
    ox: int,
    oy: int,
    *,
    thick_06v0: bool,
    finger_w: int,
    finger_l: int,
    nf: int,
    include_ant_tie: bool = True,
) -> dict[str, tuple[int, int]]:
    """Draw floating 2-terminal accumulation MOS capacitor (`cap_nmos_03v3_b` or `cap_nmos_06v0_b`)
    in an isolated `Nwell`:
      - `gate_m2` (`P1`): `Poly2` gate plate (+ optional `2x2 um` reverse `n+` diffusion tie to `p-sub`
        so large-area `DEF-GO` gate plates pass `ANT.*` with zero leakage impact for `V_gate >= 0`!)
      - `well_m2` (`P2`): isolated `Nwell` + `n+` S/D fingers (100% isolated from global `VSS`!)
      - `vss_m1`: outer grounded `p+` substrate guard bar.
    """
    sd_w = 560
    pitch = sd_w + finger_l
    comp_w = nf * pitch + sd_w
    cx0, cy0 = snap5(ox), snap5(oy)
    cx1, cy1 = cx0 + comp_w, cy0 + finger_w

    nw_x0, nw_y0 = cx0 - 1_400, cy0 - 1_600
    nw_x1, nw_y1 = cx1 + 1_400, cy1 + 2_000
    p.box(L_NWELL, nw_x0, nw_y0, nw_x1, nw_y1)
    if thick_06v0:
        p.box(L_DUALGATE, nw_x0 - 800, nw_y0 - 3_200, nw_x1 + (4_600 if include_ant_tie else 800), nw_y1 + 800)

    p.box(L_COMP, cx0, cy0, cx1, cy1)
    p.box(L_NPLUS, cx0 - 300, cy0 - 700, cx1 + 300, cy1 + 700)
    p.box(L_MOS_CAP_MK, cx0 - 400, cy0 - 800, cx1 + 400, cy1 + 800)

    gt_y0, gt_y1 = cy1 + 440, cy1 + 1_040
    g_cy = snap5((gt_y0 + gt_y1) // 2)
    for f in range(nf):
        gx0 = cx0 + sd_w + f * pitch
        p.box(L_POLY2, gx0, cy0 - 380, gx0 + finger_l, gt_y1)
    tx0 = cx0 + sd_w
    tx1 = cx0 + sd_w + (nf - 1) * pitch + finger_l
    p.box(L_POLY2, tx0, gt_y0, tx1, gt_y1)
    p.contacts_row(tx0 + 160, tx1 - 160, g_cy)
    p.box(L_M1, tx0, gt_y0, tx1, gt_y1)
    gate_x = snap5(tx1 - 600)
    p.via_stack(gate_x, g_cy, 34, 36, pad=540)

    if include_ant_tie:
        # 2.0 x 2.0 um n+ reverse-biased antenna tie outside Nwell (`>= 2.0 um` east of Nwell)
        ax_c = nw_x1 + 2_600
        ay_c = g_cy
        p.box(L_COMP, ax_c - 1_000, ay_c - 1_000, ax_c + 1_000, ay_c + 1_000)
        p.box(L_NPLUS, ax_c - 1_240, ay_c - 1_240, ax_c + 1_240, ay_c + 1_240)
        for ddx in (-450, 450):
            for ddy in (-450, 450):
                p.square(L_CONTACT, ax_c + ddx, ay_c + ddy, 220)
        p.box(L_M1, ax_c - 900, ay_c - 900, ax_c + 900, ay_c + 900)
        p.route(L_M1, [(tx1, g_cy), (ax_c, ay_c)], 440)

    b_y = cy0 - 650
    for k in range(nf + 1):
        sx = snap5(cx0 + k * pitch + sd_w // 2)
        p.contacts_col(sx, cy0 + 180, cy1 - 180)
        p.box(L_M1, sx - 180, b_y - 240, sx + 180, cy1 - 120)
    p.box(L_M1, cx0, b_y - 240, cx1, b_y + 240)
    well_x = snap5(cx0 + 600)
    p.via_stack(well_x, b_y, 34, 36, pad=540)

    # Grounded p+ substrate guard bar south of Nwell (`>= 1.8 um` clear of Nwell)
    pt_y0, pt_y1 = nw_y0 - 2_400, nw_y0 - 1_800
    pt_cy = snap5((pt_y0 + pt_y1) // 2)
    p.box(L_COMP, cx0, pt_y0, cx1, pt_y1)
    p.box(L_PPLUS, cx0 - 220, pt_y0 - 220, cx1 + 220, pt_y1 + 220)
    p.contacts_row(cx0 + 200, cx1 - 200, pt_cy, pitch=800)
    p.box(L_M1, cx0, pt_y0, cx1, pt_y1)

    return {"gate_m2": (gate_x, g_cy), "well_m2": (well_x, b_y), "vss_m1": (cx0 + 4_200, pt_cy)}


# ---------------------------------------------------------------------------
# Subcell 2: Family A Spatial Defect-Density Site (`yield_mismatch_char_block__def_site`)
#            Size: 940.0 x 836.0 um (instantiated 3x at West, Center, East = 2.358 mm^2!)
# ---------------------------------------------------------------------------

DEF_SITE_W = 940_000
DEF_SITE_H = 776_000


def _draw_def_serpentine_tile(
    p: Pen,
    ox: int,
    oy: int,
    m_layer: int,
    res_mk_layer: tuple[int, int],
    w_nm: int,
    s_nm: int,
    tile_w: int = 368_000,
    tile_h: int = 78_000,
) -> tuple[tuple[int, int], tuple[int, int], int, int]:
    """Draw large-area min-pitch BEOL serpentine (`DEF-MS-M1..M4`) inside `[ox..ox+tile_w, oy..oy+tile_h]`.
    Places a 2.0 um `METALn_RES` marker at the middle rung so LVS extracts `rm1..rm4` between the two
    Kelvin-split ends! Returns `(endA_xy, endB_xy, res_w_nm, res_l_nm)` on `m_layer`.
    """
    pitch = w_nm + s_nm
    n_runs = min(130, (tile_h - 4_000) // pitch)
    if n_runs % 2 == 1:
        n_runs -= 1  # even number of horizontal runs so start & end both exit on West side!
    x_lo = ox + 3_000
    x_hi = ox + tile_w - 2_000
    mid_r = n_runs // 2
    res_l = 2_000
    mid_x0 = snap5((x_lo + x_hi - res_l) // 2)

    for r in range(n_runs):
        ry = oy + 2_000 + r * pitch + w_nm // 2
        p.box((m_layer, 0), x_lo - w_nm // 2, ry - w_nm // 2, x_hi + w_nm // 2, ry + w_nm // 2)
        if r == mid_r:
            p.box(res_mk_layer, mid_x0, ry - w_nm // 2, mid_x0 + res_l, ry + w_nm // 2)
        if r < n_runs - 1:
            ry_next = oy + 2_000 + (r + 1) * pitch + w_nm // 2
            tx = x_hi if (r % 2 == 0) else x_lo
            p.box((m_layer, 0), tx - w_nm // 2, ry - w_nm // 2, tx + w_nm // 2, ry_next + w_nm // 2)

    y_start = oy + 2_000 + w_nm // 2
    y_end = oy + 2_000 + (n_runs - 1) * pitch + w_nm // 2
    # West landing pads (`0.80 x 0.80 um` at `ox + 1_200`, `1.26 um` west of `x_lo` rungs!)
    ax, ay = ox + 1_200, y_start
    bx, by = ox + 1_200, y_end
    p.box((m_layer, 0), ax - 400, ay - 400, ax + 400, ay + 400)
    p.box((m_layer, 0), ax, ay - w_nm // 2, x_lo + w_nm // 2, ay + w_nm // 2)
    p.box((m_layer, 0), bx - 400, by - 400, bx + 400, by + 400)
    p.box((m_layer, 0), bx, by - w_nm // 2, x_lo + w_nm // 2, by + w_nm // 2)
    return (ax, ay), (bx, by), w_nm, res_l


def _draw_def_comb_tile(
    p: Pen,
    ox: int,
    oy: int,
    m_layer: int,
    res_mk_layer: tuple[int, int],
    w_nm: int,
    s_nm: int,
    tile_w: int = 368_000,
    tile_h: int = 78_000,
) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int], tuple[int, int], int, int]:
    """Draw large-area min-spacing interdigitated comb (`DEF-MC-M1..M4`) with end-to-end
    self-continuity paths on BOTH Comb A (`endA1 -- rm -- endA2`) and Comb B (`endB1 -- rm -- endB2`)!
    """
    pitch = w_nm + s_nm
    n_fingers = min(120, (tile_h - 9_600) // pitch)
    if n_fingers % 2 == 1:
        n_fingers -= 1
    spine_w = 1_000
    res_l = 2_000
    xa_spine = ox + 2_400
    xb_spine = ox + tile_w - 2_400
    tip_gap = 1_200

    y_bot = oy + 6_200
    y_top = y_bot + (n_fingers - 1) * pitch

    # Comb A West vertical spine (`xa_spine`) + clean finger-free `rm` continuity lead below `y_bot`
    p.box((m_layer, 0), xa_spine - spine_w // 2, y_bot - 3_600, xa_spine + spine_w // 2, y_top + 600)
    p.box(res_mk_layer, xa_spine - spine_w // 2, y_bot - 2_800, xa_spine + spine_w // 2, y_bot - 800)

    # Comb B East vertical spine (`xb_spine`) + clean finger-free `rm` continuity lead below `y_bot`
    p.box((m_layer, 0), xb_spine - spine_w // 2, y_bot - 3_600, xb_spine + spine_w // 2, y_top + 600)
    p.box(res_mk_layer, xb_spine - spine_w // 2, y_bot - 2_800, xb_spine + spine_w // 2, y_bot - 800)

    for f in range(n_fingers):
        fy = y_bot + f * pitch
        if f % 2 == 0:
            # Comb A finger extending East almost to Comb B spine
            p.box((m_layer, 0), xa_spine, fy - w_nm // 2, xb_spine - spine_w // 2 - tip_gap, fy + w_nm // 2)
        else:
            # Comb B finger extending West almost to Comb A spine
            p.box((m_layer, 0), xa_spine + spine_w // 2 + tip_gap, fy - w_nm // 2, xb_spine, fy + w_nm // 2)

    a1 = (xa_spine, y_bot - 3_300)
    a2 = (xa_spine, y_top + 300)
    b1 = (xb_spine, y_bot - 3_300)
    b2 = (xb_spine, y_top + 300)
    return a1, a2, b1, b2, spine_w, res_l


def _draw_def_via_chain_tile(
    p: Pen,
    ox: int,
    oy: int,
    lo_m: int,
    hi_m: int,
    via_l: int,
    res_mk_layer: tuple[int, int],
    *,
    vias_per_row: int = 320,
    n_rows: int = 10,
) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int], int, int]:
    """Draw `3,200`-via (`vias_per_row * n_rows`, both even) serpentine Kelvin daisy chain
    (`DEF-VIA1`, `DEF-VIA2`, `DEF-VIA3` -> `9,600` vias/layer across 3 sites = `28,800` vias total!).
    Places `rm` markers before midpoint (`mid_xy` = after 1,600 vias) and before end (`end_xy` = after 3,200 vias)
    so LVS verifies continuity of EVERY single via in the 3,200-via chain!
    """
    vpitch_x = 1_000  # generous 1.0 um via pitch -> 320 um wide, 0.74 um via-to-via clear space
    row_pitch_y = 6_400
    strap_w = 560
    res_l = 1_600

    x0 = ox + 12_000
    mid_row = n_rows // 2  # row 5 (even/odd boundary)

    row_left_pts: list[tuple[int, int]] = []
    row_right_pts: list[tuple[int, int]] = []

    for r in range(n_rows):
        ry = oy + 10_000 + r * row_pitch_y
        # `vias_per_row` vias at `vx[j] = x0 + j * vpitch_x` (`j = 0 .. vias_per_row - 1`):
        # Pair `(0,1), (2,3), ...` on `hi_m`; pair `(1,2), (3,4), ...` on `lo_m`;
        # Left end (`j=0`) enters on `lo_m`, right end (`j=vias_per_row-1`) exits on `lo_m`!
        for j in range(vias_per_row):
            vx = x0 + j * vpitch_x
            p.square((via_l, 0), vx, ry, 260)
        for j in range(0, vias_per_row, 2):
            vx_a = x0 + j * vpitch_x
            vx_b = x0 + (j + 1) * vpitch_x
            p.box((hi_m, 0), vx_a - 280, ry - strap_w // 2, vx_b + 280, ry + strap_w // 2)
        for j in range(1, vias_per_row - 1, 2):
            vx_a = x0 + j * vpitch_x
            vx_b = x0 + (j + 1) * vpitch_x
            p.box((lo_m, 0), vx_a - 280, ry - strap_w // 2, vx_b + 280, ry + strap_w // 2)

        lx = x0 - 2_600
        rx = x0 + (vias_per_row - 1) * vpitch_x + 2_600
        p.box((lo_m, 0), lx - 300, ry - strap_w // 2, x0 + 280, ry + strap_w // 2)
        p.box((lo_m, 0), x0 + (vias_per_row - 1) * vpitch_x - 280, ry - strap_w // 2, rx + 300, ry + strap_w // 2)
        row_left_pts.append((lx, ry))
        row_right_pts.append((rx, ry))

    # Serpentine row turnarounds on `lo_m`, inserting `rm` marker on row `mid_row - 1 -> mid_row` turnaround
    # AND at the final exit lead of row `n_rows - 1`!
    mid_tap_pt = (0, 0)
    for r in range(n_rows - 1):
        p_curr = row_right_pts[r] if (r % 2 == 0) else row_left_pts[r]
        p_next = row_right_pts[r + 1] if (r % 2 == 0) else row_left_pts[r + 1]
        p.route(lo_m, [p_curr, p_next], strap_w)
        if r == mid_row - 1:
            ym = snap5((p_curr[1] + p_next[1] - res_l) // 2)
            p.box(res_mk_layer, p_curr[0] - strap_w // 2, ym, p_curr[0] + strap_w // 2, ym + res_l)
            mid_tap_pt = p_next

    raw_start = row_left_pts[0]
    start_pt = (raw_start[0], oy + 3_200)
    p.route(lo_m, [start_pt, raw_start], strap_w)
    raw_end = row_left_pts[n_rows - 1]  # since n_rows=10 is even, row 9 goes right->left!
    end_pt = (raw_end[0] - 3_200, raw_end[1])
    p.route(lo_m, [end_pt, raw_end], strap_w)
    rm_x0 = snap5((end_pt[0] + raw_end[0] - res_l) // 2)
    p.box(res_mk_layer, rm_x0, raw_end[1] - strap_w // 2, rm_x0 + res_l, raw_end[1] + strap_w // 2)
    return start_pt, mid_tap_pt, end_pt, strap_w, res_l


def build_def_site_cell(ly: db.Layout) -> tuple[db.Cell, dict[str, tuple[int, int]], list[str], dict[str, int]]:
    """Build reusable `940.0 x 836.0 um` Family A spatial defect-density site (`16` addressable `DEF-*` structures):
      - `idx 0..3`: `DEF-MS-M1..M4` min-pitch serpentines
      - `idx 4..7`: `DEF-MC-M1..M4` min-spacing interdigitated combs with 4-wire self-continuity paths
      - `idx 8..10`: `DEF-VIA1..VIA3` `3,200`-via Kelvin chains with half-chain taps
      - `idx 11..12`: `DEF-GO-3V3-A/B` (`2,560 um^2` floating `cap_nmos_03v3_b` pinhole sections)
      - `idx 13`: `DEF-GO-6V0` (`2,560 um^2` floating `cap_nmos_06v0_b` pinhole section)
      - `idx 14`: `DEF-MIM` (`15 x 25x25 um = 9,375 um^2` `Option-B` `cap_mim_2f0fF` pinhole bank)
      - `idx 15`: `DEF-DECAP-BALLAST` (`30 kOhm` `ppolyf_u_1k_6p0`-ballasted `8 x 25x25 um` MIM + `1,280 um^2` MOS decap short-tie cell)
    """
    sw_cell, _ = build_kelv_sw8_cell(ly)
    cname = f"{MACRO}__def_site"
    c = ly.create_cell(cname)
    p = Pen(ly, c)

    # Vertical Metal4 trunk spines:
    #   Col 0 spine (`dx = 6_000 .. 38_000`): VDD, VSS, grp_in, F1..S4, idx_sel[0..7]
    #   Col 1 spine (`dx = 472_000 .. 504_000`): VDD, VSS, grp_in, F1..S4, idx_sel[8..15]
    # Bottom M4 pin landing y = `4_000` (for `grp_in`, `idx_sel[0..15]`), top M4 pin landing y = `832_000` (for `F1..S4`, `VDD`, `VSS`).
    col_spine_x0 = (6_000, 472_000)
    col_sw_x = (42_000, 508_000)
    col_dut_x = (88_000, 554_000)
    row_ys = [10_000 + r * 93_000 for r in range(8)]  # 10..661 um, top tile ~ 745 um

    def spine_x(col: int, slot: int) -> int:
        return col_spine_x0[col] + slot * 1_600

    pins: dict[str, tuple[int, int]] = {}
    top_bridge_ys = {
        "VSS": 770_000,
        "VDD": 768_200,
        "F1": 766_400,
        "S1": 764_600,
        "F2": 762_800,
        "S2": 761_000,
        "F3": 759_200,
        "S3": 757_400,
        "F4": 755_600,
        "S4": 753_800,
    }
    slot_map = {"VSS": 0, "VDD": 1, "grp_in": 2, **{kn: 3 + i for i, kn in enumerate(KELV_NAMES)}}

    for net, sl in slot_map.items():
        for col in (0, 1):
            sx = spine_x(col, sl)
            y_lo = 4_000 if net == "grp_in" else 10_000
            y_hi = 750_000 if net == "grp_in" else 772_000
            p.route(L_M4, [(sx, y_lo), (sx, y_hi)], 700 if sl < 2 else 520)
        if net == "grp_in":
            by = 5_200
            p.route(L_M3, [(spine_x(0, sl), by), (spine_x(1, sl), by)], 520)
            p.via_stack(spine_x(0, sl), by, 42, 46, pad=620)
            p.via_stack(spine_x(1, sl), by, 42, 46, pad=620)
            pins["grp_in"] = (spine_x(0, sl), 4_000)
        else:
            by = top_bridge_ys[net]
            p.route(L_M3, [(spine_x(0, sl), by), (spine_x(1, sl), by)], 700 if sl < 2 else 520)
            p.via_stack(spine_x(0, sl), by, 42, 46, pad=640)
            p.via_stack(spine_x(1, sl), by, 42, 46, pad=640)
            pins[net] = (spine_x(0, sl), 772_000)

    for idx in range(16):
        col = idx // 8
        loc = idx % 8
        sx = spine_x(col, 11 + loc)
        p.route(L_M4, [(sx, 4_000), (sx, 750_000)], 500)
        pins[f"idx_{idx}"] = (sx, 4_000)

    for pn_lbl, (plx, ply) in pins.items():
        p.label(pn_lbl, plx, ply, L_M4_LBL)

    sp_ports = "VDD VSS grp_in " + " ".join(f"idx_{i}" for i in range(16)) + " " + " ".join(KELV_NAMES)
    sp_lines = [f".subckt {cname} {sp_ports}"]

    def place_sw_and_get_dut_ports(idx: int) -> dict[str, tuple[int, int]]:
        col = idx // 8
        r = idx % 8
        loc = idx % 8
        sw_x = col_sw_x[col]
        sw_y = row_ys[r]
        c.insert(db.CellInstArray(sw_cell.cell_index(), db.Trans(sw_x, sw_y)))

        # Connect West M3 pins of `kelv_sw8` (`sw_x + 1_000, sw_y + KELV_SW_YS[net]`) to spine M4 tracks!
        for net, rel_y in KELV_SW_YS.items():
            py = sw_y + rel_y
            if net == "idx_in":
                tx = spine_x(col, 11 + loc)
            else:
                tx = spine_x(col, slot_map[net])
            p.route(L_M3, [(tx, py), (sw_x + 1_000, py)], 500 if net in ("VDD", "VSS") else 420)
            p.via_stack(tx, py, 42, 46, pad=580)

        dut_terms = " ".join(f"n{idx}_{kn.lower()}" for kn in KELV_NAMES)
        sp_lines.append(
            f"Xsw_{idx} VDD VSS grp_in idx_{idx} "
            + " ".join(KELV_NAMES)
            + f" {dut_terms} {MACRO}__kelv_sw8"
        )
        return {kn: (sw_x + KELV_SW_W - 1_000, sw_y + KELV_SW_YS[kn]) for kn in KELV_NAMES}

    def tie_kelvin_pair_to_point(
        f_pin: tuple[int, int],
        s_pin: tuple[int, int],
        target_xy: tuple[int, int],
        target_layer: int,
        jog_x: int,
    ) -> None:
        """Connect `f_pin` (M3) and `s_pin` (M3) cleanly at a 4-wire Kelvin split `jog_x` right at the DUT,
        then land on `target_xy` (`target_layer` in `{34, 36, 42, 46}`)!
        """
        p.route(L_M3, [f_pin, (jog_x, f_pin[1])], 440)
        p.route(L_M3, [s_pin, (jog_x, s_pin[1])], 440)
        p.via_stack(jog_x, f_pin[1], 36, 42, pad=540)
        p.via_stack(jog_x, s_pin[1], 36, 42, pad=540)
        y_lo = min(f_pin[1], s_pin[1], target_xy[1])
        y_hi = max(f_pin[1], s_pin[1], target_xy[1])
        p.route(L_M2, [(jog_x, y_lo), (jog_x, y_hi)], 440)
        if target_layer == 36:
            p.route(L_M2, [(jog_x, target_xy[1]), target_xy], 440)
        elif target_layer == 34:
            p.via_stack(jog_x, target_xy[1], 34, 36, pad=540)
            p.route(L_M1, [(jog_x, target_xy[1]), target_xy], 440)
        elif target_layer == 42:
            p.via_stack(jog_x, target_xy[1], 36, 42, pad=540)
            p.route(L_M3, [(jog_x, target_xy[1]), target_xy], 440)
        elif target_layer == 46:
            p.via_stack(jog_x, target_xy[1], 36, 46, pad=560)
            p.route(L_M4, [(jog_x, target_xy[1]), target_xy], 440)

    # --- Populate Col 0 (`idx = 0..7`): `DEF-MS-M1..M4` + `DEF-MC-M1..M4` ---
    ms_specs = (
        (0, 34, L_M1_RES, "rm1", 240, 240),
        (1, 36, L_M2_RES, "rm2", 280, 280),
        (2, 42, L_M3_RES, "rm3", 280, 280),
        (3, 46, L_M4_RES, "rm4", 280, 280),
    )
    for idx, ml, rmk, rmod, w_nm, s_nm in ms_specs:
        dp = place_sw_and_get_dut_ports(idx)
        ox, oy = col_dut_x[0] + 6_000, row_ys[idx]
        end_a, end_b, rw, rl = _draw_def_serpentine_tile(p, ox, oy, ml, rmk, w_nm, s_nm)
        tie_kelvin_pair_to_point(dp["F1"], dp["S1"], end_a, ml, col_dut_x[0] + 1_600)
        tie_kelvin_pair_to_point(dp["F2"], dp["S2"], end_b, ml, col_dut_x[0] + 3_400)
        # Tie S1==F1 and S2==F2 in SPICE (connected at Kelvin split `jog_x`) + `rm` resistor!
        # Wait: in SPICE subckt call `Xsw_idx`, passing the SAME net name `n{idx}_a n{idx}_a n{idx}_b n{idx}_b`
        # directly reflects the physical short at `jog_x`! Let's update `Xsw_{idx}` line cleanly!
        sp_lines[-1] = (
            f"Xsw_{idx} VDD VSS grp_in idx_{idx} "
            + " ".join(KELV_NAMES)
            + f" n{idx}_a n{idx}_a n{idx}_b n{idx}_b n{idx}_nc3f n{idx}_nc3s n{idx}_nc4f n{idx}_nc4s {MACRO}__kelv_sw8"
        )
        sp_lines.append(f"Rms_{idx} n{idx}_a n{idx}_b {rmod} W={spice_u(rw)} L={spice_u(rl)}")

    mc_specs = (
        (4, 34, L_M1_RES, "rm1", 240, 240),
        (5, 36, L_M2_RES, "rm2", 280, 280),
        (6, 42, L_M3_RES, "rm3", 280, 280),
        (7, 46, L_M4_RES, "rm4", 280, 280),
    )
    for idx, ml, rmk, rmod, w_nm, s_nm in mc_specs:
        dp = place_sw_and_get_dut_ports(idx)
        ox, oy = col_dut_x[0] + 10_000, row_ys[idx]
        a1, a2, b1, b2, rw, rl = _draw_def_comb_tile(p, ox, oy, ml, rmk, w_nm, s_nm, tile_w=360_000)
        b1_west = (col_dut_x[0] + 8_400, oy - 1_600)
        b2_west = (col_dut_x[0] + 8_400, oy + 79_600)
        p.via_stack(b1[0], b1[1], min(ml, 42), max(ml, 42), pad=580)
        p.route(L_M3, [b1, (b1[0], b1_west[1]), b1_west], 440)
        p.via_stack(b2[0], b2[1], min(ml, 42), max(ml, 42), pad=580)
        p.route(L_M3, [b2, (b2[0], b2_west[1]), b2_west], 440)
        # Non-crossing monotonic `jog_x` columns (`+1_600, +3_400, +5_200, +7_000`)!
        tie_kelvin_pair_to_point(dp["F2"], dp["S2"], b1_west, 42, col_dut_x[0] + 1_600)
        tie_kelvin_pair_to_point(dp["F1"], dp["S1"], a1, ml, col_dut_x[0] + 3_400)
        tie_kelvin_pair_to_point(dp["F4"], dp["S4"], b2_west, 42, col_dut_x[0] + 5_200)
        tie_kelvin_pair_to_point(dp["F3"], dp["S3"], a2, ml, col_dut_x[0] + 7_000)
        sp_lines[-1] = (
            f"Xsw_{idx} VDD VSS grp_in idx_{idx} "
            + " ".join(KELV_NAMES)
            + f" n{idx}_a1 n{idx}_a1 n{idx}_b1 n{idx}_b1 n{idx}_a2 n{idx}_a2 n{idx}_b2 n{idx}_b2 {MACRO}__kelv_sw8"
        )
        sp_lines.append(f"Rmca_{idx} n{idx}_a1 n{idx}_a2 {rmod} W={spice_u(rw)} L={spice_u(rl)}")
        sp_lines.append(f"Rmcb_{idx} n{idx}_b1 n{idx}_b2 {rmod} W={spice_u(rw)} L={spice_u(rl)}")

    # --- Populate Col 1 (`idx = 8..10`): `DEF-VIA1`, `DEF-VIA2`, `DEF-VIA3` (`3,200` vias each!) ---
    via_specs = (
        (8, 34, 36, 35, L_M1_RES, "rm1"),
        (9, 36, 42, 38, L_M2_RES, "rm2"),
        (10, 42, 46, 40, L_M3_RES, "rm3"),
    )
    for idx, lo_m, hi_m, vl, rmk, rmod in via_specs:
        dp = place_sw_and_get_dut_ports(idx)
        r = idx % 8
        ox, oy = col_dut_x[1] + 8_000, row_ys[r]
        st_pt, mid_pt, en_pt, rw, rl = _draw_def_via_chain_tile(p, ox, oy, lo_m, hi_m, vl, rmk)
        mid_west = (col_dut_x[1] + 6_800, oy + 76_000)
        p.via_stack(mid_pt[0], mid_pt[1], lo_m, 46, pad=580)
        p.route(L_M4, [mid_pt, (mid_pt[0], mid_west[1]), mid_west], 440)
        # Non-crossing monotonic `jog_x` columns (`+1_600` down to `oy+3.2u`, `+3_400` up to `oy+76u`, `+5_400` up to `oy+67.6u`)!
        tie_kelvin_pair_to_point(dp["F1"], dp["S1"], st_pt, lo_m, col_dut_x[1] + 1_600)
        tie_kelvin_pair_to_point(dp["F3"], dp["S3"], mid_west, 46, col_dut_x[1] + 3_400)
        tie_kelvin_pair_to_point(dp["F2"], dp["S2"], en_pt, lo_m, col_dut_x[1] + 5_400)
        sp_lines[-1] = (
            f"Xsw_{idx} VDD VSS grp_in idx_{idx} "
            + " ".join(KELV_NAMES)
            + f" n{idx}_st n{idx}_st n{idx}_en n{idx}_en n{idx}_mid n{idx}_mid n{idx}_nc4f n{idx}_nc4s {MACRO}__kelv_sw8"
        )
        sp_lines.append(f"Rvia_a_{idx} n{idx}_st n{idx}_mid {rmod} W={spice_u(rw)} L={spice_u(rl)}")
        sp_lines.append(f"Rvia_b_{idx} n{idx}_mid n{idx}_en {rmod} W={spice_u(rw)} L={spice_u(rl)}")

    # --- Populate Col 1 (`idx = 11..13`): `DEF-GO-3V3-A`, `DEF-GO-3V3-B`, `DEF-GO-6V0` (`2,560 um^2` each!) ---
    for idx, is_6v in ((11, False), (12, False), (13, True)):
        dp = place_sw_and_get_dut_ports(idx)
        r = idx % 8
        ox, oy = col_dut_x[1] + 10_000, row_ys[r]
        cmod = "cap_nmos_06v0_b" if is_6v else "cap_nmos_03v3_b"
        # 4 parallel 16-finger (`W=10u, L=4u` = 640 um^2) isolated-Nwell MOScap sub-arrays (`4 x 640 = 2,560 um^2`!)
        # arranged in 2x2 (`dx = 92 um, dy = 38 um`)
        gate_bus_y = oy + 74_000
        well_bus_y = oy + 3_400
        vss_sw = (col_sw_x[1] + KELV_SW_W - 1_000, oy + KELV_SW_YS["VSS"])
        for u_i in range(4):
            ux = ox + (u_i % 2) * 110_000
            uy = oy + 10_000 + (u_i // 2) * 35_000
            mp = draw_moscap_nwell_unit(
                p, ux, uy, thick_06v0=is_6v, finger_w=10_000, finger_l=4_000, nf=16, include_ant_tie=(u_i == 0)
            )
            # Connect `gate_m2` -> vertical M2 -> horizontal M3 `gate_bus_y`
            gx, gy = mp["gate_m2"]
            p.route(L_M2, [(gx, gy), (gx, gate_bus_y)], 440)
            p.via_stack(gx, gate_bus_y, 36, 42, pad=560)
            # Connect `well_m2` -> vertical M2 -> horizontal M3 `well_bus_y`
            wx, wy = mp["well_m2"]
            p.route(L_M2, [(wx, wy), (wx, well_bus_y)], 440)
            p.via_stack(wx, well_bus_y, 36, 42, pad=560)
            # Connect grounded p+ guard bar `vss_m1` -> M3 `oy + KELV_SW_YS["VSS"]`!
            vx, vy = mp["vss_m1"]
            p.via_stack(vx, vy, 34, 42, pad=560)
            if u_i // 2 == 0:
                p.route(L_M3, [(vss_sw[0], vss_sw[1]), (vx, vss_sw[1])], 560)
                p.via_stack(vx, vss_sw[1], 36, 42, pad=560)
                p.route(L_M2, [(vx, vy), (vx, vss_sw[1])], 560)
            else:
                vss_hi_y = oy + 44_000
                p.route(L_M2, [(vx, vy), (vx, vss_hi_y)], 560)
                p.via_stack(vx, vss_hi_y, 36, 42, pad=560)
                p.route(L_M3, [(col_dut_x[1] + 7_200, vss_hi_y), (vx, vss_hi_y)], 560)
                p.via_stack(col_dut_x[1] + 7_200, vss_hi_y, 36, 42, pad=560)
                p.route(L_M2, [(col_dut_x[1] + 7_200, vss_sw[1]), (col_dut_x[1] + 7_200, vss_hi_y)], 560)
                p.via_stack(col_dut_x[1] + 7_200, vss_sw[1], 36, 42, pad=560)

        g_west = (col_dut_x[1] + 8_600, gate_bus_y)
        w_west = (col_dut_x[1] + 8_600, well_bus_y)
        p.route(L_M3, [g_west, (ox + 195_000, gate_bus_y)], 560)
        p.route(L_M3, [w_west, (ox + 195_000, well_bus_y)], 560)
        tie_kelvin_pair_to_point(dp["F1"], dp["S1"], g_west, 42, col_dut_x[1] + 1_800)
        tie_kelvin_pair_to_point(dp["F2"], dp["S2"], w_west, 42, col_dut_x[1] + 3_800)
        sp_lines[-1] = (
            f"Xsw_{idx} VDD VSS grp_in idx_{idx} "
            + " ".join(KELV_NAMES)
            + f" n{idx}_g n{idx}_g n{idx}_w n{idx}_w n{idx}_nc3f n{idx}_nc3s n{idx}_nc4f n{idx}_nc4s {MACRO}__kelv_sw8"
        )
        for f_i in range(64):
            sp_lines.append(f"Cgo_{idx}_{f_i} n{idx}_g n{idx}_w {cmod} W=10u L=4u")

    # --- Populate Col 1 (`idx = 14`): `DEF-MIM` (`10 x 2 = 20` -> let's use `8 x 2 = 16` units of `22x22 um = 7,744 um^2` fitting in `360 x 88 um`!) ---
    dp14 = place_sw_and_get_dut_ports(14)
    ox14, oy14 = col_dut_x[1] + 12_000, row_ys[6]
    # 2 rows x 9 cols = 18 units of `22.0 x 22.0 um` (`8,712 um^2 = 17.424 pF` per site -> `26,136 um^2 = 52.3 pF` across 3 sites!)
    mim_u = 22_000
    mim_px, mim_py = 36_000, 34_000
    top_spine_x = ox14 - 3_600
    bot_spine_x = ox14 + 9 * mim_px - 4_000
    for mr in range(2):
        for mc in range(9):
            ux = ox14 + mc * mim_px
            uy = oy14 + 6_000 + mr * mim_py
            mt = draw_option_b_mim(p, ux, uy, mim_u, mim_u, add_top_m3_tab=False)
            if mc == 0:
                p.route(L_M5, [(top_spine_x, mt["top_m5"][1]), (ux + 9 * mim_px - 10_000, mt["top_m5"][1])], 1_200)
                p.route(L_M3, [(ux + 6_000, mt["bot_m3"][1]), (bot_spine_x, mt["bot_m3"][1])], 1_200)
    r0_ty = oy14 + 6_000 + mim_u - 500
    r1_ty = r0_ty + mim_py
    p.route(L_M5, [(top_spine_x, r0_ty), (top_spine_x, r1_ty)], 1_200)
    p.via_stack(top_spine_x, r0_ty, 42, 81, pad=1_000)
    r0_by = oy14 + 6_000 - 800 - 1_100
    r1_by = r0_by + mim_py
    p.route(L_M2, [(bot_spine_x, r0_by), (bot_spine_x, r1_by)], 1_000)
    p.via_stack(bot_spine_x, r0_by, 36, 42, pad=800)
    p.via_stack(bot_spine_x, r1_by, 36, 42, pad=800)
    bot_west14 = (col_dut_x[1] + 7_000, oy14 + 2_000)
    p.route(L_M2, [(bot_spine_x, r0_by), (bot_spine_x, bot_west14[1])], 1_000)
    p.via_stack(bot_spine_x, bot_west14[1], 36, 42, pad=800)
    p.route(L_M3, [bot_west14, (bot_spine_x, bot_west14[1])], 800)
    tie_kelvin_pair_to_point(dp14["F1"], dp14["S1"], (top_spine_x, r0_ty), 42, col_dut_x[1] + 1_800)
    tie_kelvin_pair_to_point(dp14["F2"], dp14["S2"], bot_west14, 42, col_dut_x[1] + 3_800)
    sp_lines[-1] = (
        f"Xsw_14 VDD VSS grp_in idx_14 "
        + " ".join(KELV_NAMES)
        + f" n14_top n14_top n14_bot n14_bot n14_nc3f n14_nc3s n14_nc4f n14_nc4s {MACRO}__kelv_sw8"
    )
    for m_i in range(18):
        sp_lines.append(f"Cmim_14_{m_i} n14_bot n14_top cap_mim_2f0fF W=22u L=22u")

    # --- Populate Col 1 (`idx = 15`): `DEF-DECAP-BALLAST` (`30 kOhm` `ppolyf_u_1k_6p0` ballasted MIM+MOS decap to VDD!) ---
    dp15 = place_sw_and_get_dut_ports(15)
    ox15, oy15 = col_dut_x[1] + 12_000, row_ys[7]
    vdd_sw15 = (col_sw_x[1] + KELV_SW_W - 1_000, oy15 + KELV_SW_YS["VDD"])
    vss_sw15 = (col_sw_x[1] + KELV_SW_W - 1_000, oy15 + KELV_SW_YS["VSS"])
    # 1) 30 kOhm `ppolyf_u_1k_6p0` (`W=1u, L=30u`) between `VDD` (`r_a`) and `n15_bal` (`r_b`)
    r15_a, r15_b = draw_ppolyf_u_1k_6p0(p, ox15 + 4_000, oy15 + 64_000, 1_000, 30_000)
    p.via_stack(r15_a[0], r15_a[1], 34, 36, pad=540)
    p.route(L_M2, [r15_a, (r15_a[0], vdd_sw15[1])], 520)
    p.via_stack(r15_a[0], vdd_sw15[1], 36, 42, pad=580)
    p.route(L_M3, [vdd_sw15, (r15_a[0], vdd_sw15[1])], 560)
    bal_bus_y = oy15 + 56_000
    p.via_stack(r15_b[0], r15_b[1], 34, 36, pad=540)
    p.route(L_M2, [r15_b, (r15_b[0], bal_bus_y)], 520)
    p.via_stack(r15_b[0], bal_bus_y, 36, 42, pad=580)

    # 2 x 16-finger `cap_nmos_06v0_b` (`gate = n15_bal`, `well = VSS`) at `oy15 + 14_000`
    for u_i in range(2):
        ux = ox15 + u_i * 95_000
        mp = draw_moscap_nwell_unit(
            p, ux, oy15 + 14_000, thick_06v0=True, finger_w=10_000, finger_l=4_000, nf=16, include_ant_tie=(u_i == 0)
        )
        gx, gy = mp["gate_m2"]
        p.route(L_M2, [(gx, gy), (gx, bal_bus_y)], 440)
        p.via_stack(gx, bal_bus_y, 36, 42, pad=560)
        wx, wy = mp["well_m2"]
        p.route(L_M2, [(wx, wy), (wx, vss_sw15[1])], 520)
        p.via_stack(wx, vss_sw15[1], 36, 42, pad=560)
        vx, vy = mp["vss_m1"]
        p.via_stack(vx, vy, 34, 36, pad=540)
        p.route(L_M2, [(vx, vy), (vx, vss_sw15[1])], 520)
        p.via_stack(vx, vss_sw15[1], 36, 42, pad=560)

    # 4 x `22x22 um` Option-B MIM caps (`top = n15_bal`, `bot = VSS`) at `ox15 + 195_000`
    mim15_x0 = ox15 + 195_000
    for mc in range(4):
        ux = mim15_x0 + mc * 36_000
        mt = draw_option_b_mim(p, ux, oy15 + 18_000, 22_000, 22_000, add_top_m3_tab=False)
        if mc == 0:
            p.route(L_M5, [(ux - 3_600, mt["top_m5"][1]), (ux + 3 * 36_000 + 22_000, mt["top_m5"][1])], 1_200)
            p.via_stack(ux - 3_600, mt["top_m5"][1], 36, 81, pad=900)
            p.route(L_M2, [(ux - 3_600, mt["top_m5"][1]), (ux - 3_600, bal_bus_y)], 560)
            p.via_stack(ux - 3_600, bal_bus_y, 36, 42, pad=580)
            p.route(L_M3, [(ux, mt["bot_m3"][1]), (ux + 3 * 36_000 + 20_000, mt["bot_m3"][1])], 1_000)
            p.via_stack(ux, mt["bot_m3"][1], 36, 42, pad=700)
            p.route(L_M2, [(ux, mt["bot_m3"][1]), (ux, vss_sw15[1])], 600)
            p.via_stack(ux, vss_sw15[1], 36, 42, pad=700)

    p.route(L_M3, [vss_sw15, (mim15_x0 + 2_000, vss_sw15[1])], 700)
    bal_west15 = (col_dut_x[1] + 6_000, bal_bus_y)
    p.route(L_M3, [bal_west15, (mim15_x0, bal_bus_y)], 560)
    tie_kelvin_pair_to_point(dp15["F1"], dp15["S1"], bal_west15, 42, col_dut_x[1] + 1_800)
    tie_kelvin_pair_to_point(dp15["F2"], dp15["S2"], (r15_a[0], vdd_sw15[1]), 42, col_dut_x[1] + 3_800)
    sp_lines[-1] = (
        f"Xsw_15 VDD VSS grp_in idx_15 "
        + " ".join(KELV_NAMES)
        + f" n15_bal n15_bal VDD VDD n15_nc3f n15_nc3s n15_nc4f n15_nc4s {MACRO}__kelv_sw8"
    )
    sp_lines.append("Rbal_15 VDD n15_bal VSS ppolyf_u_1k_6p0 W=1u L=30u")
    for f_i in range(32):
        sp_lines.append(f"Cmos_15_{f_i} n15_bal VSS cap_nmos_06v0_b W=10u L=4u")
    for m_i in range(4):
        sp_lines.append(f"Cmim_15_{m_i} VSS n15_bal cap_mim_2f0fF W=22u L=22u")

    sp_lines.append(".ends")

    # Add internal hierarchical dummy fill inside `def_site` (`4.5 um` inset margin so external routes never collide!)
    fill_areas = add_hierarchical_fill(
        ly,
        c,
        f"{MACRO}__def_site_fill",
        db.Box(0, 0, DEF_SITE_W, DEF_SITE_H),
        margin=4_500,
    )
    return c, pins, sp_lines, fill_areas


# ---------------------------------------------------------------------------
# Family B: Pelgrom Local-Mismatch Differential Pair Builders (`ADDR = 64..143`)
# ---------------------------------------------------------------------------


def draw_pelgrom_mos_pair(
    p: Pen,
    ox: int,
    oy: int,
    *,
    flavor: str,
    wu_nm: int,
    l_nm: int,
    topology: str,
    spacing_nm: int,
) -> tuple[dict[str, tuple[int, int]], list[tuple[str, int, int]]]:
    """Draw a matched differential MOSFET pair (`A` = `D1`, `B` = `D2`, common `G`, common `S`),
    each side consisting of 2 matched unit fingers `(wu_nm, l_nm)`:
      - `topology == "ABBA"`: 1D common-centroid `[DummyL - A1 - B1 - B2 - A2 - DummyR]` in shared active environment
      - `topology == "AB"`: `[A1, A2]` and `[B1, B2]` separated by `spacing_nm` (`2_000, 10_000, 50_000`)!
    Returns `{"D1_m2", "D2_m2", "G_m2", "S_m2", "B_m1"}` + SPICE finger descriptors.
    """
    is_pmos = flavor.startswith("pfet")
    is_thick = "06v0" in flavor
    imp = L_PPLUS if is_pmos else L_NPLUS
    tap_imp = L_NPLUS if is_pmos else L_PPLUS
    poly_ext = 360 if is_thick else 280
    sd_w = 600

    # Place 4 unit single-finger islands `[u0, u1, u2, u3]` with exact deterministic X offsets
    # so `ABBA` (`A, B, B, A`) and `AB` (`A, A ... spacing ... B, B`) share identical unit finger stress/contacts!
    unit_w = 2 * sd_w + l_nm
    unit_step = unit_w + 1_000  # 1.0 um between unit islands
    if topology == "ABBA":
        sides = ("D1", "D2", "D2", "D1")
        xs = [ox + 2_400 + k * unit_step for k in range(4)]
    else:
        sides = ("D1", "D1", "D2", "D2")
        x_b0 = ox + 2_400 + unit_step + unit_w + spacing_nm
        xs = [ox + 2_400, ox + 2_400 + unit_step, x_b0, x_b0 + unit_step]

    x_min = xs[0] - 1_600
    x_max = xs[-1] + unit_w + 1_600
    cy0 = oy + 5_800
    cy1 = cy0 + wu_nm

    # Tap bar along south (`oy + 1_600 .. oy + 2_300`)
    tap_y0, tap_y1 = oy + 1_600, oy + 2_300
    tap_cy = snap5((tap_y0 + tap_y1) // 2)

    if is_pmos:
        p.box(L_NWELL, x_min - 800, oy + 600, x_max + 800, cy1 + 6_200)
    if is_thick:
        p.box(L_DUALGATE, x_min - 1_200, oy + 200, x_max + 1_200, cy1 + 6_600)

    p.box(L_COMP, x_min, tap_y0, x_max, tap_y1)
    p.box(tap_imp, x_min - 240, tap_y0 - 240, x_max + 240, tap_y1 + 240)
    p.contacts_row(x_min + 300, x_max - 300, tap_cy, pitch=1_000)
    p.box(L_M1, x_min, tap_y0, x_max, tap_y1)

    # Horizontal buses:
    #   S (`Metal1`): `s_y = oy + 3_700`
    #   G (`Metal1`): `g_y = cy1 + 1_000`
    #   D1 (`Metal1` bridge): `d1_y = cy1 + 2_800`
    #   D2 (`Metal1` bridge): `d2_y = cy1 + 4_400`
    s_y = oy + 3_700
    g_y = cy1 + 1_000
    d1_y = cy1 + 2_800
    d2_y = cy1 + 4_400

    p.route(L_M1, [(xs[0], s_y), (xs[-1] + unit_w, s_y)], 460)
    p.route(L_M1, [(xs[0], g_y), (xs[-1] + unit_w, g_y)], 460)

    d1_xs: list[int] = []
    d2_xs: list[int] = []

    for ux, side in zip(xs, sides):
        p.box(L_COMP, ux, cy0, ux + unit_w, cy1)
        p.box(imp, ux - 240, cy0 - 260, ux + unit_w + 240, g_y + 420)
        gx0 = ux + sd_w
        gcx = gx0 + l_nm // 2
        p.box(L_POLY2, gx0, cy0 - poly_ext, gx0 + l_nm, g_y + 300)
        p.box(L_POLY2, gcx - 260, g_y - 300, gcx + 260, g_y + 300)
        p.square(L_CONTACT, gcx, g_y, 220)

        sx = ux + sd_w // 2
        dx = ux + sd_w + l_nm + sd_w // 2
        p.contacts_col(sx, cy0 + 140, cy1 - 140)
        p.contacts_col(dx, cy0 + 140, cy1 - 140)
        p.box(L_M1, sx - 180, s_y, sx + 180, cy1)
        p.box(L_M1, dx - 180, cy0, dx + 180, cy1)

        mid_y = snap5((cy0 + cy1) // 2)
        p.via_stack(dx, mid_y, 34, 36, pad=500)
        ty = d1_y if side == "D1" else d2_y
        p.route(L_M2, [(dx, mid_y), (dx, ty)], 380)
        if side == "D1":
            d1_xs.append(dx)
        else:
            d2_xs.append(dx)

    # Bridge `d1_xs` on `Metal1` at `d1_y` (`>= 1.8 um` above `g_y` — completely clear of all `Poly2`/`COMP`!)
    # and `d2_xs` on `Metal1` at `d2_y` (`>= 1.6 um` above `d1_y`!)!
    for dxs, dy in ((d1_xs, d1_y), (d2_xs, d2_y)):
        for dx in dxs:
            p.via_stack(dx, dy, 34, 36, pad=500)
        p.route(L_M1, [(min(dxs) - 600, dy), (max(dxs), dy)], 440)

    # Lift West M2 endpoints at 4 distinct X tracks (`1.0 um` pitch!) left of `xs[0]`,
    # and place `B_m1` on the East end of the tap bar (`x_max - 400`) well clear of West M2 drops!
    d1_pt = (xs[0] - 400, d1_y)
    d2_pt = (xs[0] - 1_400, d2_y)
    g_pt = (xs[0] - 2_400, g_y)
    s_pt = (xs[0] - 3_400, s_y)
    p.route(L_M1, [(d1_pt[0], d1_y), (min(d1_xs), d1_y)], 440)
    p.via_stack(d1_pt[0], d1_pt[1], 34, 36, pad=520)
    p.route(L_M1, [(d2_pt[0], d2_y), (min(d2_xs), d2_y)], 440)
    p.via_stack(d2_pt[0], d2_pt[1], 34, 36, pad=520)
    p.route(L_M1, [(g_pt[0], g_y), (xs[0], g_y)], 440)
    p.via_stack(g_pt[0], g_pt[1], 34, 36, pad=520)
    p.route(L_M1, [(s_pt[0], s_y), (xs[0], s_y)], 440)
    p.via_stack(s_pt[0], s_pt[1], 34, 36, pad=520)

    fingers = [(side, wu_nm, l_nm) for side in sides]
    return {
        "D1_m2": d1_pt,
        "D2_m2": d2_pt,
        "G_m2": g_pt,
        "S_m2": s_pt,
        "B_m1": (x_max - 400, tap_cy),
    }, fingers


def draw_pelgrom_res_pair(
    p: Pen,
    ox: int,
    oy: int,
    *,
    kind: str,
    w_nm: int,
    l_nm: int,
    topology: str,
    spacing_nm: int = 2_400,
) -> dict[str, tuple[int, int]]:
    """Draw matched differential resistor pair (`A` = `a_m2`, `B` = `b_m2`, common `com_m2`),
    each side composed of 2 parallel unit segments `(w_nm, l_nm)`:
      - `topology == "ABBA"`: 4 rows `[A, B, B, A]` stacked on `3.2 um` vertical pitch!
      - `topology == "AB"`: `[A, A]` and `[B, B]` separated horizontally by `spacing_nm`!
    """
    draw_fn = draw_ppolyf_u_1k_6p0 if kind == "ppolyf_u_1k_6p0" else draw_ppolyf_u
    a_terms: list[tuple[int, int]] = []
    b_terms: list[tuple[int, int]] = []
    c_terms: list[tuple[int, int]] = []

    if topology == "ABBA":
        sides = ("A", "B", "B", "A")
        row_step = w_nm + 1_800
        for r_i, side in enumerate(sides):
            ry = oy + 3_400 + r_i * row_step
            pa, pb = draw_fn(p, ox + 6_000, ry, w_nm, l_nm)
            if side == "A":
                a_terms.append(pa)
            else:
                b_terms.append(pa)
            c_terms.append(pb)
        p.route(L_M1, [c_terms[0], c_terms[-1]], 460)
        com_pt = (ox + 1_200, oy + 1_800)
        p.route(L_M1, [com_pt, (c_terms[0][0], oy + 1_800), c_terms[0]], 460)
        p.via_stack(com_pt[0], com_pt[1], 34, 36, pad=520)

        a_x = ox + 3_600
        p.route(L_M1, [a_terms[0], (a_x, a_terms[0][1]), (a_x, a_terms[1][1]), a_terms[1]], 440)
        a_pt = (ox + 2_000, a_terms[0][1])
        p.route(L_M1, [a_pt, (a_x, a_terms[0][1])], 440)
        p.via_stack(a_pt[0], a_pt[1], 34, 36, pad=520)

        p.route(L_M1, [b_terms[0], b_terms[1]], 440)
        b_top_y = oy + 3_400 + 3 * row_step + w_nm + 1_800
        b_pt = (ox + 2_800, b_top_y)
        bx_drop = b_terms[1][0]
        p.via_stack(bx_drop, b_terms[1][1], 34, 36, pad=520)
        p.route(L_M2, [(bx_drop, b_terms[1][1]), (bx_drop, b_pt[1])], 420)
        p.via_stack(bx_drop, b_pt[1], 34, 36, pad=520)
        p.route(L_M1, [b_pt, (bx_drop, b_pt[1])], 440)
        p.via_stack(b_pt[0], b_pt[1], 34, 36, pad=520)
        vss_y = b_top_y + 2_200
    else:
        xa0 = ox + 5_000
        xb0 = xa0 + l_nm + 3_000 + spacing_nm
        row_step = w_nm + 2_000
        for r_i in range(2):
            ry = oy + 6_000 + r_i * row_step
            pa_l, pa_r = draw_fn(p, xa0, ry, w_nm, l_nm)
            pb_l, pb_r = draw_fn(p, xb0, ry, w_nm, l_nm)
            a_terms.append(pa_l)
            c_terms.append(pa_r)
            b_terms.append(pb_l)
            c_terms.append(pb_r)
        p.route(L_M1, [a_terms[0], a_terms[1]], 440)
        a_pt = (ox + 2_000, a_terms[0][1])
        p.route(L_M1, [a_pt, a_terms[0]], 440)
        p.via_stack(a_pt[0], a_pt[1], 34, 36, pad=520)

        p.route(L_M1, [b_terms[0], b_terms[1]], 440)
        b_top_y = oy + 6_000 + row_step + w_nm + 2_200
        b_pt = (ox + 2_800, b_top_y)
        p.route(L_M1, [b_terms[1], (b_terms[1][0], b_pt[1]), b_pt], 440)
        p.via_stack(b_pt[0], b_pt[1], 34, 36, pad=520)

        p.route(L_M1, [c_terms[0], c_terms[2]], 440)
        p.route(L_M1, [c_terms[1], c_terms[3]], 440)
        com_pt = (ox + 1_200, oy + 2_400)
        p.route(L_M1, [com_pt, (c_terms[1][0], com_pt[1]), c_terms[1]], 460)
        p.route(L_M1, [(c_terms[0][0], com_pt[1]), c_terms[0]], 460)
        p.via_stack(com_pt[0], com_pt[1], 34, 36, pad=520)
        vss_y = b_top_y + 2_600

    p.box(L_COMP, ox + 4_000, vss_y - 350, ox + 20_000, vss_y + 350)
    p.box(L_PPLUS, ox + 3_760, vss_y - 590, ox + 20_240, vss_y + 590)
    p.contacts_row(ox + 4_400, ox + 19_600, vss_y, pitch=1_000)
    p.box(L_M1, ox + 4_000, vss_y - 400, ox + 20_000, vss_y + 400)

    return {"A_m2": a_pt, "B_m2": b_pt, "COM_m2": com_pt, "VSS_m1": (ox + 4_400, vss_y)}


def draw_thermal_diode_06v0(
    p: Pen,
    ox: int,
    oy: int,
) -> dict[str, tuple[int, int]]:
    """Draw Kelvin-sensed `10.0 x 10.0 um` `diode_pd2nw_06v0` (`A=100p P=40u`):
      - `p+` anode (`[ox, oy .. ox+10_000, oy+10_000]`) with exact `DIODE_MK`
      - `n+` cathode bar in same `Nwell` (`[ox, oy+12_200 .. ox+10_000, oy+13_200]`)
      - Outer grounded `p+` substrate guard bar (`[ox-4_000, oy-6_800 .. ox+14_000, oy-6_000]`).
    """
    p.box(L_NWELL, ox - 4_000, oy - 4_000, ox + 14_000, oy + 16_800)
    p.box(L_DUALGATE, ox - 5_000, oy - 7_800, ox + 15_000, oy + 17_800)

    # Anode (`P`): 10 x 10 um
    p.box(L_COMP, ox, oy, ox + 10_000, oy + 10_000)
    p.box(L_DIODE_MK, ox, oy, ox + 10_000, oy + 10_000)
    p.box(L_PPLUS, ox - 300, oy - 300, ox + 10_300, oy + 10_300)
    for ry in range(oy + 1_000, oy + 9_500, 1_500):
        p.contacts_row(ox + 800, ox + 9_200, ry, pitch=1_500)
    p.box(L_M1, ox + 200, oy + 200, ox + 9_800, oy + 9_800)
    an_pt = (ox + 1_600, oy + 5_000)
    p.via_stack(an_pt[0], an_pt[1], 34, 36, pad=600)

    # Cathode (`N`): 10 x 1.0 um n+ tap inside Nwell
    p.box(L_COMP, ox, oy + 12_200, ox + 10_000, oy + 13_200)
    p.box(L_NPLUS, ox - 300, oy + 11_900, ox + 10_300, oy + 13_500)
    p.contacts_row(ox + 600, ox + 9_400, oy + 12_700, pitch=1_000)
    p.box(L_M1, ox, oy + 12_200, ox + 10_000, oy + 13_200)
    ca_pt = (ox + 8_400, oy + 12_700)
    p.via_stack(ca_pt[0], ca_pt[1], 34, 36, pad=600)

    # Outer VSS p+ guard bar
    p.box(L_COMP, ox - 3_600, oy - 6_800, ox + 13_600, oy - 6_000)
    p.box(L_PPLUS, ox - 3_840, oy - 7_040, ox + 13_840, oy - 5_760)
    p.contacts_row(ox - 3_200, ox + 13_200, oy - 6_400, pitch=1_200)
    p.box(L_M1, ox - 3_600, oy - 6_800, ox + 13_600, oy - 6_000)

    return {"P_m2": an_pt, "N_m2": ca_pt, "VSS_m1": (ox - 3_000, oy - 6_400)}


def extract_pin_antenna_lines(
    ly: db.Layout,
    top: db.Cell,
    pin_specs: list[dict],
    active_pins: set[str],
) -> dict[str, list[str]]:
    """Extract foundry-rule-exact per-layer LEF 5.7 antenna attributes from GDS for digital pins."""
    dbu = ly.dbu

    def reg(layer: int, dt: int) -> db.Region:
        li = ly.find_layer(layer, dt)
        return db.Region() if (li is None or li < 0) else db.Region(top.begin_shapes_rec(li)).merged()

    comp, nwell = reg(22, 0), reg(21, 0)
    poly2, nplus, pplus, res_mk, contact = reg(30, 0), reg(32, 0), reg(31, 0), reg(110, 5), reg(33, 0)
    metals = {1: reg(34, 0), 2: reg(36, 0), 3: reg(42, 0), 4: reg(46, 0), 5: reg(81, 0)}
    vias = {1: reg(35, 0), 2: reg(38, 0), 3: reg(40, 0), 4: reg(41, 0)}

    tgate = (poly2 & comp) - res_mk
    n_diode = ((comp & nplus) - poly2) - nwell
    p_diode = ((comp & pplus) - poly2) & nwell

    def trace_level(seed_reg: db.Region, seed_lvl: int, max_lvl: int) -> tuple[float, float, float, float]:
        cur_m = {lvl: db.Region() for lvl in range(1, 6)}
        cur_v = {lvl: db.Region() for lvl in range(1, 5)}
        cur_con = db.Region()
        cur_poly = db.Region()
        cur_m[seed_lvl] = metals[seed_lvl].interacting(seed_reg)
        changed = True
        while changed:
            changed = False
            for lo in range(1, max_lvl):
                hi = lo + 1
                if not cur_m[lo].is_empty():
                    vh = vias[lo].interacting(cur_m[lo])
                    if vh.count() > cur_v[lo].count():
                        cur_v[lo] = vh
                        changed = True
                    mh = metals[hi].interacting(cur_v[lo])
                    if mh.count() > cur_m[hi].count():
                        cur_m[hi] = (cur_m[hi] + mh).merged()
                        changed = True
                if not cur_m[hi].is_empty():
                    vh = vias[lo].interacting(cur_m[hi])
                    if vh.count() > cur_v[lo].count():
                        cur_v[lo] = vh
                        changed = True
                    ml = metals[lo].interacting(cur_v[lo])
                    if ml.count() > cur_m[lo].count():
                        cur_m[lo] = (cur_m[lo] + ml).merged()
                        changed = True
            if not cur_m[1].is_empty():
                ch = contact.interacting(cur_m[1])
                if ch.count() > cur_con.count():
                    cur_con = ch
                    changed = True
                ph = poly2.interacting(cur_con)
                if ph.count() > cur_poly.count():
                    cur_poly = (cur_poly + ph).merged()
                    changed = True
                ch2 = contact.interacting(cur_poly)
                if ch2.count() > cur_con.count():
                    cur_con = ch2
                    m1h = metals[1].interacting(cur_con)
                    if m1h.count() > cur_m[1].count():
                        cur_m[1] = (cur_m[1] + m1h).merged()
                    changed = True
        g_area = tgate.interacting(cur_poly).area() * (dbu**2)
        d_area = (n_diode.interacting(cur_con).area() + p_diode.interacting(cur_con).area()) * (dbu**2)
        thick = 1.19 if max_lvl == 5 else 0.54
        m_side = sum(poly.perimeter() for poly in cur_m[max_lvl].each()) * dbu * thick
        v_cut = (vias[max_lvl].interacting(cur_m[max_lvl]).area() * (dbu**2)) if max_lvl in vias else 0.0
        return g_area, d_area, m_side, v_cut

    out: dict[str, list[str]] = {}
    layer_to_lvl = {"Metal1": 1, "Metal2": 2, "Metal3": 3, "Metal4": 4, "Metal5": 5}
    for sp in pin_specs:
        pname = sp["name"]
        if pname not in active_pins:
            continue
        p_lvl = layer_to_lvl[sp["layer"]]
        seed = db.Region(sp["box"])
        lines: list[str] = []
        prev_g = 0.0
        prev_d = 0.0
        for lvl in range(p_lvl, 6):
            ga, da, m_side, v_cut = trace_level(seed, p_lvl, lvl)
            if m_side > 1e-6:
                lines.append(f"    ANTENNAPARTIALMETALSIDEAREA {m_side:.6f} LAYER Metal{lvl} ;")
            if v_cut > 1e-6:
                lines.append(f"    ANTENNAPARTIALCUTAREA {v_cut:.6f} LAYER Via{lvl} ;")
            if ga > 1e-6 and abs(ga - prev_g) > 1e-6:
                lines.append(f"    ANTENNAGATEAREA {ga:.6f} LAYER Metal{lvl} ;")
                prev_g = ga
            if da > 1e-6 and abs(da - prev_d) > 1e-6:
                lines.append(f"    ANTENNADIFFAREA {da:.6f} LAYER Metal{lvl} ;")
                prev_d = da
        out[pname] = lines
    return out


