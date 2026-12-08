#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P2b `gf180-rf-char` Slot B (`rf_char_block` 1500 x 2800 um + `src/rf_sel_reg.sv`) views.

Source repository: https://github.com/2AMLogic/gf180-rf-char
Pinned commit:     8394c2bf25ab5226e4238239707cb3c78ea8cc51 (PR #34 merged to main)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all 6 upstream `layout/rf_char_mvp/build/rf_char_block.*`
     views (`gds`, `lef`, `v`, `pnl.v`, `lib`, `spice`) and `rtl/rf_sel_reg.sv`.
  2. Prefixes all non-top GDS subcells (`rf_char_block__*`) so subcell definitions never
     collide during `chip_top` KLayout stream-out.
  3. Keeps `COMP_dummy` (`22/4`), `Poly2_dummy` (`30/4`), and `Metal1_dummy` (`34/4`) untouched
     while pruning `Metal2_dummy..Metal5_dummy` (`36/4..81/4`) within `3.5 um` of the 17 active
     West/East `Metal3` signal pin escape corridors, the West/East `VDD`/`VSS` `Metal5` PDN
     landing columns (`x = 0..30`, `x = 1370..1400`), the 3 full-width `Metal5` PDN pass-through
     corridors (`y = 440..560`, `880..1000`, `1705..1785 um`), and `2.5 um` of the macro perimeter,
     emitting a TechLEF-compatible (`VERSION 5.7`, `RECT`-only) tight-`OBS` LEF so OpenROAD
     never routes over interior dummy metal (`0` `DM.*` violations).
  4. Stages `vh/rf_char_block__pp.v` (`pnl:` view without `ifdef` guards) and emits a behavioral
     simulation model (`vh/rf_char_block_behav.v`) driving distinct toggle frequencies on
     `ro3v3_out`, `ro6v0_out`, and `rf_osc_out` (with `dut_sel[7]` gating and `dut_sel[5]` `/4`
     prescaling) for closed-loop verification in `cocotb/chip_top_tb.py`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-rf-char"
UPSTREAM_COMMIT = "8394c2bf25ab5226e4238239707cb3c78ea8cc51"
UPSTREAM_PR = 34

UPSTREAM_SHA256 = {
    "rf_char_block.gds": "c868dc2dde93650bd39dd82d41608d738256f84c92a06285c1db76d6fe7b626b",
    "rf_char_block.lef": "702cf556cab7dca73a0b20baab738a38f67b276599a3c47c9d63b256ddfec005",
    "rf_char_block.lib": "100d520a88306f391d703f119ab7f9b20aadbe211f1402a7f6dbe1b8fcaea081",
    "rf_char_block.spice": "58f7457826d2feb33acc593d04075e6ab717785a40ad5bfacb88c340d2d85204",
    "rf_char_block.v": "3eb21868888bbeaf97d8d8e9391462de00baaaaccbef75721c97c93f09a0b601",
    "rf_char_block.pnl.v": "28d3206621f4c65ecfc21c3ae41a5048cf0bfb2dd5723ba4731555311ae3672f",
    "rf_char_block.socket.json": "1554fe21273af91baae13fba28f62e421f1478c043f98fc6767468850f452dd8",
    "rf_sel_reg.sv": "a66b347f5171bbf09af3785f0a5c09a195db6fc563183233d03a9bc81ce7f421",
}

MACRO_SIZE_UM = (1500.000, 2800.000)

METAL_LAYERS = {
    "Metal1": (34, 0, 34, 4),
    "Metal2": (36, 0, 36, 4),
    "Metal3": (42, 0, 42, 4),
    "Metal4": (46, 0, 46, 4),
    "Metal5": (81, 0, 81, 4),
}

ACTIVE_EAST_PINS = {
    "ro3v3_out",
    "ro3v3_en",
    "ro6v0_out",
    "ro6v0_en",
    "rf_osc_out",
    "cbcm_phi1",
    "cbcm_phi2",
}

ACTIVE_WEST_PINS = {
    "meas_en",
    "cal_en",
    *(f"dut_sel[{i}]" for i in range(8)),
}

ACTIVE_SIGNAL_PINS = ACTIVE_EAST_PINS | ACTIVE_WEST_PINS


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_input_file(raw_dir: Path, fname: str) -> Path:
    candidates = [
        raw_dir / fname,
        raw_dir / "layout/rf_char_mvp/build_slot_b" / fname,
        raw_dir / "layout/rf_char_mvp/build" / fname,
        raw_dir / "rtl" / fname,
    ]
    for c in candidates:
        if c.is_file():
            return c
    raise FileNotFoundError(f"Missing upstream artifact {fname} under {raw_dir}")


def verify_inputs(raw_dir: Path) -> dict[str, Path]:
    resolved: dict[str, Path] = {}
    for fname, expected in UPSTREAM_SHA256.items():
        fpath = resolve_input_file(raw_dir, fname)
        actual = sha256_bytes(fpath.read_bytes())
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch on {fname}: expected {expected}, got {actual}")
        resolved[fname] = fpath
    return resolved


def extract_pin_antenna_lines(ly: db.Layout, top: db.Cell, pin_blocks: list[tuple[str, str]]) -> dict[str, list[str]]:
    """Extract foundry-rule-exact per-layer LEF 5.7 antenna attributes from GDS for active digital pins."""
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
        g_area = tgate.interacting(cur_poly).area() * (dbu ** 2)
        d_area = (n_diode.interacting(cur_con).area() + p_diode.interacting(cur_con).area()) * (dbu ** 2)
        thick = 1.19 if max_lvl == 5 else 0.54
        m_side = sum(p.perimeter() for p in cur_m[max_lvl].each()) * dbu * thick
        v_cut = (vias[max_lvl].interacting(cur_m[max_lvl]).area() * (dbu ** 2)) if max_lvl in vias else 0.0
        return g_area, d_area, m_side, v_cut

    out: dict[str, list[str]] = {}
    for block_text, pname in pin_blocks:
        if pname not in ACTIVE_SIGNAL_PINS:
            continue
        lm = re.search(r"LAYER\s+Metal(\d)", block_text)
        rm = re.search(r"RECT\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", block_text)
        if not lm or not rm:
            raise RuntimeError(f"Could not parse Metal layer/RECT for pin {pname}")
        p_lvl = int(lm.group(1))
        x0, y0, x1, y1 = (round(float(v) / dbu) for v in rm.groups())
        seed = db.Region(db.Box(x0, y0, x1, y1))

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


def dbox(x0: float, y0: float, x1: float, y1: float, dbu: float = 0.001) -> db.Box:
    return db.Box(round(x0 / dbu), round(y0 / dbu), round(x1 / dbu), round(y1 / dbu))


def region_to_lef_rects(reg: db.Region, layer_name: str, dbu: float = 0.001, indent: str = "    ") -> list[str]:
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
            lines.append(f"{indent}  RECT {x0 * dbu:.3f} {y0 * dbu:.3f} {x1 * dbu:.3f} {y1 * dbu:.3f} ;")
    return lines


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-dir", type=Path, required=True, help="Directory or repo checkout with pinned v2 artifacts")
    ap.add_argument("--upstream-commit", default=UPSTREAM_COMMIT, help="Upstream commit SHA to stamp in provenance")
    args = ap.parse_args()

    inputs = verify_inputs(args.raw_dir)

    out_dir = REPO_ROOT / "ip" / "rf_char_block"
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    # Copy companion RTL `rf_sel_reg.sv` to `src/rf_sel_reg.sv`
    rtl_dst = REPO_ROOT / "src" / "rf_sel_reg.sv"
    shutil.copy2(inputs["rf_sel_reg.sv"], rtl_dst)

    # 1. Load GDS and prefix all non-top subcells (`rf_char_block__*`)
    ly = db.Layout()
    ly.read(str(inputs["rf_char_block.gds"]))
    top = ly.cell("rf_char_block")
    if top is None:
        raise RuntimeError("Missing top cell rf_char_block in GDS")

    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith("rf_char_block__"):
            cell.name = f"rf_char_block__{cell.name}"

    macro_box = dbox(0.0, 0.0, *MACRO_SIZE_UM, dbu=ly.dbu)
    pr_li = ly.layer(0, 0)
    top.shapes(pr_li).clear()
    top.shapes(pr_li).insert(macro_box)

    # Verify West/East VDD/VSS landing columns and 5 horizontal PDN pass-through corridors
    # contain zero active Metal5 (81/0) in GDS.
    m5_pdn_open = db.Region()
    m5_pdn_open.insert(dbox(0.000, 16.000, 30.000, 2398.000, dbu=ly.dbu))
    m5_pdn_open.insert(dbox(1470.000, 16.000, 1500.000, 2784.000, dbu=ly.dbu))
    for y0, y1 in (
        (440.000, 735.000),
        (880.000, 1000.000),
        (1705.000, 1785.000),
        (2165.000, 2265.000),
        (2420.000, 2470.000),
    ):
        m5_pdn_open.insert(dbox(0.000, y0, MACRO_SIZE_UM[0], y1, dbu=ly.dbu))
    m5_pdn_open.merge()

    active_m5 = db.Region(top.begin_shapes_rec(ly.layer(81, 0)))
    if not (active_m5 & m5_pdn_open).is_empty():
        raise RuntimeError("Unexpected active Metal5 inside m5_pdn_open PDN corridors!")

    # Parse all 83 PIN blocks from upstream LEF
    raw_lef = inputs["rf_char_block.lef"].read_text(encoding="utf-8")
    pin_blocks = re.findall(r"(  PIN (\S+)\n.*?  END \2\n)", raw_lef, flags=re.DOTALL)
    if len(pin_blocks) != 83:
        raise RuntimeError(f"Expected 83 PIN blocks in rf_char_block.lef, found {len(pin_blocks)}")

    ant_by_pin = extract_pin_antenna_lines(ly, top, pin_blocks)
    if set(ant_by_pin.keys()) != ACTIVE_SIGNAL_PINS:
        raise RuntimeError(f"Expected antenna extraction for 17 active pins, got {sorted(ant_by_pin.keys())}")

    cleaned_pins: list[str] = []
    open_m3 = db.Region()
    open_m4 = db.Region()

    for block_text, pname in pin_blocks:
        lines = [l for l in block_text.rstrip("\n").splitlines() if "ANTENNA" not in l]
        if pname in ACTIVE_SIGNAL_PINS:
            idx = next(i for i, l in enumerate(lines) if "USE SIGNAL" in l)
            for offset, aline in enumerate(ant_by_pin[pname], 1):
                lines.insert(idx + offset, aline)
        cleaned_pins.append("\n".join(lines))

        cur_layer = None
        for l in lines:
            lm = re.search(r"LAYER\s+(Metal\d)", l)
            if lm:
                cur_layer = lm.group(1)
            rm = re.search(r"RECT\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", l)
            if rm:
                x0, y0, x1, y1 = (float(v) for v in rm.groups())
                if cur_layer == "Metal3":
                    if pname in ACTIVE_EAST_PINS:
                        open_m3.insert(dbox(x0 - 0.600, y0 - 0.150, MACRO_SIZE_UM[0], y1 + 0.150, dbu=ly.dbu))
                    elif pname in ACTIVE_WEST_PINS:
                        open_m3.insert(dbox(0.000, y0 - 0.150, x1 + 0.600, y1 + 0.150, dbu=ly.dbu))
                    else:
                        open_m3.insert(
                            dbox(
                                max(0.0, x0 - 0.600),
                                max(0.0, y0 - 0.100),
                                min(MACRO_SIZE_UM[0], x1 + 0.600),
                                min(MACRO_SIZE_UM[1], y1 + 0.100),
                                dbu=ly.dbu,
                            )
                        )
                elif cur_layer == "Metal4":
                    open_m4.insert(dbox(x0, y0, x1, y1, dbu=ly.dbu))

    # Prune Metal2_dummy..Metal5_dummy in rf_char_block__density_fill where routes/PDN/perimeter need DM.* clearance
    fill_cell = ly.cell("rf_char_block__density_fill")
    if fill_cell is None:
        raise RuntimeError("Missing rf_char_block__density_fill cell")
    fill_insts = [inst for inst in top.each_inst() if inst.cell_index == fill_cell.cell_index()]
    if len(fill_insts) != 1:
        raise RuntimeError(f"Expected 1 density_fill instance, found {len(fill_insts)}")
    to_fill = fill_insts[0].trans.inverted()

    perim_dbu = round(2.500 / ly.dbu)
    inner = db.Box(
        macro_box.left + perim_dbu,
        macro_box.bottom + perim_dbu,
        macro_box.right - perim_dbu,
        macro_box.top - perim_dbu,
    )
    perim_ring = db.Region(macro_box) - db.Region(inner)
    pad_dbu = round(3.5 / ly.dbu)
    keepout_by_layer = {
        "Metal2": open_m3.sized(pad_dbu),
        "Metal3": (open_m3.sized(pad_dbu) + m5_pdn_open.sized(pad_dbu)).merged(),
        "Metal4": (open_m3.sized(pad_dbu) + open_m4.sized(pad_dbu) + m5_pdn_open.sized(pad_dbu)).merged(),
        "Metal5": (open_m4.sized(pad_dbu) + m5_pdn_open.sized(pad_dbu)).merged(),
    }
    for mname in ("Metal2", "Metal3", "Metal4", "Metal5"):
        _, _, dl, dd = METAL_LAYERS[mname]
        li = ly.find_layer(dl, dd)
        if li is None or li < 0:
            continue
        keepout_local = (perim_ring + keepout_by_layer[mname]).merged().transformed(to_fill)
        existing = db.Region(fill_cell.shapes(li))
        fill_cell.shapes(li).clear()
        fill_cell.shapes(li).insert(existing.not_interacting(keepout_local))

    gds_out = out_dir / "gds" / "rf_char_block.gds"
    sv_opts = db.SaveLayoutOptions()
    sv_opts.gds2_write_timestamps = False
    ly.write(str(gds_out), sv_opts)

    # 2. Emit clean TechLEF-compatible (`VERSION 5.7`, `RECT`-only, tight-`OBS`) LEF
    full = db.Region(macro_box)
    obs_regions = {
        "Metal1": full,
        "Metal2": full,
        "Metal3": (full - open_m3).merged(),
        "Metal4": (full - open_m4).merged(),
        "Metal5": (full - m5_pdn_open).merged(),
    }
    lef_lines = [
        "VERSION 5.7 ;",
        "  NOWIREEXTENSIONATPIN ON ;",
        '  DIVIDERCHAR "/" ;',
        '  BUSBITCHARS "[]" ;',
        "MACRO rf_char_block",
        "  CLASS BLOCK ;",
        "  FOREIGN rf_char_block 0.000 0.000 ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {MACRO_SIZE_UM[0]:.3f} BY {MACRO_SIZE_UM[1]:.3f} ;",
        "  SYMMETRY X Y R90 ;",
        *cleaned_pins,
        "  OBS",
    ]
    for mname in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5"):
        lef_lines.extend(region_to_lef_rects(obs_regions[mname], mname, dbu=ly.dbu))
    lef_lines.extend(["  END", "END rf_char_block", "END LIBRARY", ""])
    lef_out = out_dir / "lef" / "rf_char_block.lef"
    lef_out.write_text("\n".join(lef_lines), encoding="utf-8")

    # 3. Copy Liberty, blackbox Verilog, powered Verilog (`__pp.v`), SPICE, and socket.json byte-for-byte
    lib_out = out_dir / "lib" / "rf_char_block.lib"
    vh_out = out_dir / "vh" / "rf_char_block.v"
    pp_out = out_dir / "vh" / "rf_char_block__pp.v"
    spice_out = out_dir / "spice" / "rf_char_block.spice"
    sock_out = out_dir / "rf_char_block.socket.json"
    shutil.copy2(inputs["rf_char_block.lib"], lib_out)
    shutil.copy2(inputs["rf_char_block.v"], vh_out)
    shutil.copy2(inputs["rf_char_block.pnl.v"], pp_out)
    shutil.copy2(inputs["rf_char_block.spice"], spice_out)
    shutil.copy2(inputs["rf_char_block.socket.json"], sock_out)

    # 4. Write behavioral RTL simulation model for cocotb (`ro3v3_out` = 50 MHz, `ro6v0_out` = 25 MHz,
    #    `rf_osc_out` = 62.5 MHz direct / 15.625 MHz `/4` when `meas_en && !dut_sel[7]`)
    behav_v = f"""// SPDX-License-Identifier: Apache-2.0
// Behavioral RTL simulation model for Slot B `rf_char_block` (`1500.000 x 2800.000 um`).
// Upstream: {UPSTREAM_REPO}@{args.upstream_commit}.
`timescale 1ns/1ps
`default_nettype none

module rf_char_block (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    inout  wire       ms_m2_fp,
    inout  wire       ms_m2_sp,
    inout  wire       ms_m2_fn,
    inout  wire       ms_m2_sn,
    inout  wire       ms_m3_fp,
    inout  wire       ms_m3_sp,
    inout  wire       ms_m3_fn,
    inout  wire       ms_m3_sn,
    inout  wire       ms_m4_fp,
    inout  wire       ms_m4_sp,
    inout  wire       ms_m4_fn,
    inout  wire       ms_m4_sn,
    inout  wire       ms_m5_fp,
    inout  wire       ms_m5_sp,
    inout  wire       ms_m5_fn,
    inout  wire       ms_m5_sn,
    inout  wire       mc_m2_af,
    inout  wire       mc_m2_as,
    inout  wire       mc_m2_bs,
    inout  wire       mc_m2_bf,
    inout  wire       mc_m3_af,
    inout  wire       mc_m3_as,
    inout  wire       mc_m3_bs,
    inout  wire       mc_m3_bf,
    inout  wire       mc_m4_af,
    inout  wire       mc_m4_as,
    inout  wire       mc_m4_bs,
    inout  wire       mc_m4_bf,
    inout  wire       mc_m5_af,
    inout  wire       mc_m5_as,
    inout  wire       mc_m5_bs,
    inout  wire       mc_m5_bf,
    inout  wire       mim10_top,
    inout  wire       mim25_top,
    inout  wire       def_mim_bot,
    inout  wire       def_mim_top,
    inout  wire       def_go3_top,
    inout  wire       def_go6_top,
    output wire       ro3v3_out,
    input  wire       ro3v3_en,
    output wire       ro6v0_out,
    input  wire       ro6v0_en,
    input  wire       meas_en,
    input  wire [7:0] dut_sel,
    inout  wire       v_bias_s,
    inout  wire       v_cbcm_dut,
    inout  wire       v_cbcm_ref,
    inout  wire       r_ppoly_a,
    inout  wire       r_ppoly_b,
    inout  wire       r_1k_a,
    inout  wire       r_1k_b,
    output wire       rf_osc_out,
    inout  wire       t3v_gm_d,
    inout  wire       t3v_gm_g,
    inout  wire       t6v_gm_d,
    inout  wire       t6v_gm_g,
    input  wire       cal_en,
    inout  wire       v_sub_bias,
    inout  wire       sub_det_out,
    inout  wire       v_ctrl,
    inout  wire       gm_rep_d,
    inout  wire       gm_rep_g,
    input  wire       cbcm_phi1,
    input  wire       cbcm_phi2,
    inout  wire       F1,
    inout  wire       S1,
    inout  wire       S2,
    inout  wire       F2,
    inout  wire       F3,
    inout  wire       S3,
    inout  wire       S4,
    inout  wire       F4,
    inout  wire       GUARD,
    inout  wire       GUARD_SENSE
);
    // Behavioral oscillators:
    //   - `ro3v3_out`:  10 ns half-period -> 50.0 MHz when `ro3v3_en === 1'b1`
    //   - `ro6v0_out`:  20 ns half-period -> 25.0 MHz when `ro6v0_en === 1'b1`
    //   - `rf_osc_out`: 8 ns half-period -> 62.5 MHz direct (`dut_sel[5]==0`) or
    //                   15.625 MHz `/4` prescaled (`dut_sel[5]==1`) when `meas_en && !dut_sel[7]`
    reg       ro3_clk = 1'b0;
    reg       ro6_clk = 1'b0;
    reg       rf_raw_clk = 1'b0;
    reg [1:0] rf_div4_q = 2'b00;

    wire osc_bank_active = (meas_en === 1'b1) && (dut_sel[7] === 1'b0);

    always #10 ro3_clk    = (ro3v3_en === 1'b1) ? ~ro3_clk : 1'b0;
    always #20 ro6_clk    = (ro6v0_en === 1'b1) ? ~ro6_clk : 1'b0;
    always #8  rf_raw_clk = osc_bank_active ? ~rf_raw_clk : 1'b0;

    always @(posedge rf_raw_clk or negedge osc_bank_active) begin
        if (!osc_bank_active) begin
            rf_div4_q <= 2'b00;
        end else begin
            rf_div4_q <= rf_div4_q + 2'd1;
        end
    end

    assign ro3v3_out  = (ro3v3_en === 1'b1) ? ro3_clk : 1'b0;
    assign ro6v0_out  = (ro6v0_en === 1'b1) ? ro6_clk : 1'b0;
    assign rf_osc_out = osc_bank_active ? ((dut_sel[5] === 1'b1) ? rf_div4_q[1] : rf_raw_clk) : 1'b0;

    wire _unused_ctrl = &{{1'b0, cal_en, dut_sel[6], dut_sel[4:0], cbcm_phi1, cbcm_phi2}};
endmodule

`default_nettype wire
"""
    behav_out = out_dir / "vh" / "rf_char_block_behav.v"
    behav_out.write_text(behav_v, encoding="utf-8")

    outputs = {
        p.relative_to(out_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (gds_out, lef_out, lib_out, vh_out, pp_out, behav_out, spice_out, sock_out)
    }
    outputs["../../src/rf_sel_reg.sv"] = sha256_bytes(rtl_dst.read_bytes())

    prov = {
        "macro": "rf_char_block",
        "variant": "slot_b",
        "companion_rtl": "src/rf_sel_reg.sv",
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": args.upstream_commit,
        "upstream_pr": UPSTREAM_PR,
        "upstream_inputs": {
            "layout/rf_char_mvp/build_slot_b/rf_char_block.gds": UPSTREAM_SHA256["rf_char_block.gds"],
            "layout/rf_char_mvp/build_slot_b/rf_char_block.lef": UPSTREAM_SHA256["rf_char_block.lef"],
            "layout/rf_char_mvp/build_slot_b/rf_char_block.lib": UPSTREAM_SHA256["rf_char_block.lib"],
            "layout/rf_char_mvp/build_slot_b/rf_char_block.spice": UPSTREAM_SHA256["rf_char_block.spice"],
            "layout/rf_char_mvp/build_slot_b/rf_char_block.v": UPSTREAM_SHA256["rf_char_block.v"],
            "layout/rf_char_mvp/build_slot_b/rf_char_block.pnl.v": UPSTREAM_SHA256["rf_char_block.pnl.v"],
            "layout/rf_char_mvp/build_slot_b/rf_char_block.socket.json": UPSTREAM_SHA256["rf_char_block.socket.json"],
            "rtl/rf_sel_reg.sv": UPSTREAM_SHA256["rf_sel_reg.sv"],
        },
        "size_um": list(MACRO_SIZE_UM),
        "origin_shift_um": [0.0, 0.0],
        "gds_subcell_prefix": "rf_char_block__",
        "generated_outputs_sha256": outputs,
    }
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    print("Staged ip/rf_char_block + src/rf_sel_reg.sv:", json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
