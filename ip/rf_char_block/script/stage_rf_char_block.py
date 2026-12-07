#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P2b `gf180-rf-char` (`rf_char_block` + `src/rf_sel_reg.sv`) views.

Source repository: https://github.com/2AMLogic/gf180-rf-char
Pinned commit:     33eb2368ae6b0924177c1e6b1c81cc67a290a2e7

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all 5 upstream `layout/rf_char_mvp/build/rf_char_block.*`
     views (`gds`, `lef`, `v`, `lib`, `spice`) and `rtl/rf_sel_reg.sv`.
  2. Prefixes all non-top GDS subcells (`rf_char_block__*`) so subcell definitions never
     collide during `chip_top` KLayout stream-out.
  3. Keeps `COMP_dummy` (`22/4`), `Poly2_dummy` (`30/4`), and `Metal1_dummy` (`34/4`) untouched
     while pruning `Metal2_dummy..Metal5_dummy` (`36/4..81/4`) within `3.0 um` of the 6 active
     East `Metal3` pin escape corridors, the full-width `y = 491..544 um` `Metal5` PDN corridor,
     and `2.5 um` of the macro perimeter, and emits a TechLEF-compatible (`VERSION 5.7`,
     `RECT`-only, no conflicting `UNITS DATABASE MICRONS 1000`) tight-`OBS` LEF so OpenROAD
     never routes over interior dummy metal (`0` `DM.*` violations).
  4. Emits a behavioral simulation model (`vh/rf_char_block_behav.v`) driving distinct
     toggle frequencies on `ro3v3_out` and `ro6v0_out` when `ro3v3_en` / `ro6v0_en` are high,
     enabling end-to-end `CS_N_RF` -> `rf_sel_reg` -> `rf_char_block` -> `freq_counter` (`CS_N_AUX`)
     closed-loop verification in `cocotb/chip_top_tb.py`.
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
UPSTREAM_COMMIT = "33eb2368ae6b0924177c1e6b1c81cc67a290a2e7"

UPSTREAM_SHA256 = {
    "rf_char_block.gds": "032343d0bd1c964d318251d1994a2abb9525a6fc023df96a586d2b2a4ac86285",
    "rf_char_block.lef": "7d13bcdf9228cd27a6b6e7a190330418cdea4ea59725dd613d6b0638fec70280",
    "rf_char_block.lib": "c106ab80a984a4c35d019284c8a5dfe9adc1c610bac346ec2fdd0c3b2bf08758",
    "rf_char_block.spice": "ebdd066ddb1d0fd098c2b6944b0752e920dfb70c6d236689fff53446ef4325b1",
    "rf_char_block.v": "0aa12878d891409f801b7930a694092c9744f9deb57f7cc51121d80e238b03cc",
    "rf_sel_reg.sv": "7e607ed5bb33e3aa6963e25ed45a5c25a911de3c1a5e16481e298a55efe8dd96",
}

MACRO_SIZE_UM = (540.000, 560.000)

METAL_LAYERS = {
    "Metal1": (34, 0, 34, 4),
    "Metal2": (36, 0, 36, 4),
    "Metal3": (42, 0, 42, 4),
    "Metal4": (46, 0, 46, 4),
    "Metal5": (81, 0, 81, 4),
}

ACTIVE_EAST_PINS = {
    "ro6v0_out",
    "ro6v0_en",
    "ro3v3_out",
    "ro3v3_en",
    "cbcm_phi1",
    "cbcm_phi2",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_inputs(raw_dir: Path) -> None:
    for fname, expected in UPSTREAM_SHA256.items():
        fpath = raw_dir / fname
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing upstream artifact: {fpath}")
        actual = sha256_bytes(fpath.read_bytes())
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch on {fname}: expected {expected}, got {actual}")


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
    ap.add_argument("--raw-dir", type=Path, required=True, help="Directory with pinned 33eb2368 artifacts")
    args = ap.parse_args()

    verify_inputs(args.raw_dir)

    out_dir = REPO_ROOT / "ip" / "rf_char_block"
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    # Copy companion RTL `rf_sel_reg.sv` to `src/rf_sel_reg.sv`
    rtl_dst = REPO_ROOT / "src" / "rf_sel_reg.sv"
    shutil.copy2(args.raw_dir / "rf_sel_reg.sv", rtl_dst)

    # 1. Load GDS, prefix non-top subcells (`rf_char_block__*`), and prune dummy metal
    #    around active pin corridors, the full-width `y = 491..544 um` Metal5 PDN corridor,
    #    and a 2.5 um macro perimeter ring
    ly = db.Layout()
    ly.read(str(args.raw_dir / "rf_char_block.gds"))
    top = ly.cell("rf_char_block")
    if top is None:
        raise RuntimeError("Missing top cell rf_char_block in GDS")

    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith("rf_char_block__"):
            cell.name = f"rf_char_block__{cell.name}"

    macro_box = dbox(0.0, 0.0, *MACRO_SIZE_UM, dbu=ly.dbu)

    # Verify `y = 491..544 um` is 100% empty of active Metal5 in GDS
    m5_pdn_band = db.Region(dbox(0.000, 491.000, MACRO_SIZE_UM[0], 544.000, dbu=ly.dbu))
    active_m5 = db.Region(top.begin_shapes_rec(ly.layer(81, 0)))
    if not (active_m5 & m5_pdn_band).is_empty():
        raise RuntimeError("Unexpected active Metal5 inside y=491..544 PDN corridor!")

    # Parse all 54 PIN blocks from upstream LEF
    raw_lef = (args.raw_dir / "rf_char_block.lef").read_text(encoding="utf-8")
    pin_blocks = re.findall(r"(  PIN (\S+)\n.*?  END \2)", raw_lef, flags=re.DOTALL)
    if len(pin_blocks) != 54:
        raise RuntimeError(f"Expected 54 PIN blocks in rf_char_block.lef, found {len(pin_blocks)}")

    cleaned_pins: list[str] = []
    open_m3 = db.Region()
    open_m4 = db.Region()

    for block_text, pname in pin_blocks:
        lines = block_text.splitlines()
        if pname in ACTIVE_EAST_PINS:
            idx = next(i for i, l in enumerate(lines) if "USE SIGNAL" in l)
            if "DIRECTION INPUT" in block_text:
                lines.insert(idx + 1, "    ANTENNAGATEAREA 0.600000 ;")
            elif "DIRECTION OUTPUT" in block_text:
                lines.insert(idx + 1, "    ANTENNADIFFAREA 0.800000 ;")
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
                    # Extend active East signal pins (`536.4..537.6`) out to `x = 540.0` in open_m3
                    # and give unconnected Metal3 pins a +-0.600 um horizontal access window for DRT
                    if pname in ACTIVE_EAST_PINS:
                        open_m3.insert(dbox(x0 - 0.600, y0 - 0.150, MACRO_SIZE_UM[0], y1 + 0.150, dbu=ly.dbu))
                    else:
                        open_m3.insert(dbox(max(0.0, x0 - 0.600), y0 - 0.100, min(MACRO_SIZE_UM[0], x1 + 0.600), y1 + 0.100, dbu=ly.dbu))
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
    keepout_by_layer = {
        "Metal2": open_m3.sized(round(3.0 / ly.dbu)),
        "Metal3": (open_m3.sized(round(3.0 / ly.dbu)) + m5_pdn_band.sized(round(3.0 / ly.dbu))).merged(),
        "Metal4": (open_m3.sized(round(3.0 / ly.dbu)) + open_m4.sized(round(3.0 / ly.dbu)) + m5_pdn_band.sized(round(3.0 / ly.dbu))).merged(),
        "Metal5": (open_m4.sized(round(3.0 / ly.dbu)) + m5_pdn_band.sized(round(3.0 / ly.dbu))).merged(),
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
        "Metal5": (full - m5_pdn_band).merged(),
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

    # 3. Copy Liberty, blackbox Verilog, and SPICE byte-for-byte unchanged
    lib_out = out_dir / "lib" / "rf_char_block.lib"
    vh_out = out_dir / "vh" / "rf_char_block.v"
    spice_out = out_dir / "spice" / "rf_char_block.spice"
    shutil.copy2(args.raw_dir / "rf_char_block.lib", lib_out)
    shutil.copy2(args.raw_dir / "rf_char_block.v", vh_out)
    shutil.copy2(args.raw_dir / "rf_char_block.spice", spice_out)

    # 4. Write behavioral RTL simulation model for cocotb (`ro3v3_out` = 50 MHz, `ro6v0_out` = 25 MHz)
    behav_v = f"""// SPDX-License-Identifier: Apache-2.0
// Behavioral RTL simulation model for P2b `rf_char_block` (`540.000 x 560.000 um`).
// Upstream: {UPSTREAM_REPO}@{UPSTREAM_COMMIT}.
`timescale 1ns/1ps
`default_nettype none

module rf_char_block (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif
    inout  wire ms_m2_fp,
    inout  wire ms_m2_sp,
    inout  wire ms_m2_fn,
    inout  wire ms_m2_sn,
    inout  wire ms_m3_fp,
    inout  wire ms_m3_sp,
    inout  wire ms_m3_fn,
    inout  wire ms_m3_sn,
    inout  wire ms_m4_fp,
    inout  wire ms_m4_sp,
    inout  wire ms_m4_fn,
    inout  wire ms_m4_sn,
    inout  wire ms_m5_fp,
    inout  wire ms_m5_sp,
    inout  wire ms_m5_fn,
    inout  wire ms_m5_sn,
    inout  wire mc_m2_af,
    inout  wire mc_m2_as,
    inout  wire mc_m2_bs,
    inout  wire mc_m2_bf,
    inout  wire mc_m3_af,
    inout  wire mc_m3_as,
    inout  wire mc_m3_bs,
    inout  wire mc_m3_bf,
    inout  wire mc_m4_af,
    inout  wire mc_m4_as,
    inout  wire mc_m4_bs,
    inout  wire mc_m4_bf,
    inout  wire mc_m5_af,
    inout  wire mc_m5_as,
    inout  wire mc_m5_bs,
    inout  wire mc_m5_bf,
    inout  wire mim10_top,
    inout  wire mim25_top,
    inout  wire def_mim_bot,
    inout  wire def_mim_top,
    output wire ro6v0_out,
    input  wire ro6v0_en,
    output wire ro3v3_out,
    input  wire ro3v3_en,
    input  wire cbcm_phi1,
    input  wire cbcm_phi2,
    inout  wire F1,
    inout  wire S1,
    inout  wire S2,
    inout  wire F2,
    inout  wire F3,
    inout  wire S3,
    inout  wire S4,
    inout  wire F4,
    inout  wire GUARD,
    inout  wire GUARD_SENSE
);
    // Behavioral 21-stage ring oscillators:
    //   - `ro3v3_out`: 10 ns half-period -> 50.0 MHz when `ro3v3_en === 1'b1`
    //   - `ro6v0_out`: 20 ns half-period -> 25.0 MHz when `ro6v0_en === 1'b1`
    reg ro3_clk = 1'b0;
    reg ro6_clk = 1'b0;

    always #10 ro3_clk = (ro3v3_en === 1'b1) ? ~ro3_clk : 1'b0;
    always #20 ro6_clk = (ro6v0_en === 1'b1) ? ~ro6_clk : 1'b0;

    assign ro3v3_out = (ro3v3_en === 1'b1) ? ro3_clk : 1'b0;
    assign ro6v0_out = (ro6v0_en === 1'b1) ? ro6_clk : 1'b0;

    wire _unused_cbcm = &{{1'b0, cbcm_phi1, cbcm_phi2}};
endmodule

`default_nettype wire
"""
    behav_out = out_dir / "vh" / "rf_char_block_behav.v"
    behav_out.write_text(behav_v, encoding="utf-8")

    outputs = {
        p.relative_to(out_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (gds_out, lef_out, lib_out, vh_out, behav_out, spice_out)
    }
    outputs["../../src/rf_sel_reg.sv"] = sha256_bytes(rtl_dst.read_bytes())

    prov = {
        "macro": "rf_char_block",
        "companion_rtl": "src/rf_sel_reg.sv",
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": UPSTREAM_COMMIT,
        "upstream_inputs": {
            "layout/rf_char_mvp/build/rf_char_block.gds": UPSTREAM_SHA256["rf_char_block.gds"],
            "layout/rf_char_mvp/build/rf_char_block.lef": UPSTREAM_SHA256["rf_char_block.lef"],
            "layout/rf_char_mvp/build/rf_char_block.lib": UPSTREAM_SHA256["rf_char_block.lib"],
            "layout/rf_char_mvp/build/rf_char_block.spice": UPSTREAM_SHA256["rf_char_block.spice"],
            "layout/rf_char_mvp/build/rf_char_block.v": UPSTREAM_SHA256["rf_char_block.v"],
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
