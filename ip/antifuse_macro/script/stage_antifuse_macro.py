#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P1 `gf180-antifuse` (`region_i` 352-cell `antifuse_macro`) views under `ip/antifuse_macro/`.

Source repository: https://github.com/2AMLogic/gf180-antifuse
Pinned commit:     aed5e25e6768277c8444e80cdee6dc581ab19b84 (region_i views byte-identical to PR #856)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all 5 upstream `layout/antifuse_macro/` views
     (`gds`, `lef`, `v`, `lib`, `cdl`) and the 3 `rtl/` behavioral simulation sources.
  2. Prefixes all non-top GDS subcells (`antifuse_macro__*`) in `gds/antifuse_macro.gds`
     so `p33`, `n33`, `p60`, `n60`, `VIA_*`, and `gf180mcu_fd_sc_mcu7t5v0__*` subcells
     never collide during `chip_top` KLayout stream-out, while preserving `antifuse_macro.lef`,
     `antifuse_macro.lib`, `antifuse_macro.v`, and `antifuse_macro.cdl` byte-for-byte.
  3. Builds a self-contained behavioral simulation model (`vh/antifuse_macro_behav.v`)
     wrapping the exact upstream `antifuse_digital_top` RTL + a 32x11 (`region_i`, 352-cell)
     behavioral antifuse array for `cocotb/chip_top_tb.py`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-antifuse"
UPSTREAM_COMMIT = "aed5e25e6768277c8444e80cdee6dc581ab19b84"

UPSTREAM_MACRO_SHA256 = {
    "antifuse_macro.gds": "c636e73a7dc5c3440b7acf4ba55d6342ccce2c46535a56abf0947e180c585a8e",
    "antifuse_macro.lef": "558ef1f683c37e9673a9a749960864c1b9b934ca4b6e840dc49c6a2336f3645b",
    "antifuse_macro.v": "f2f9d367b8cb973d0dad7ba4acb63e8e499b8fc164d9bc23aed95b2b3de5d6a2",
    "antifuse_macro.lib": "394149fff91f2359f1a6ba5357b58442d54d98235b3f42efb2430dd545b754d2",
    "antifuse_macro.cdl": "b519e23b10b5a73ecc9a6380b07ccbdd6873d381d4b8992a101f7ec1bb36d062",
}

UPSTREAM_RTL_SHA256 = {
    "antifuse_decode.v": "614c57cdfec400f1c6e54e222d51a4887c5f399a20983fe53ee087cae8c53d39",
    "antifuse_digital_top.v": "0277182b953869a18f23a4abdd9ed1bcaacc420601c8cc4704e328c611cc7a75",
    "antifuse_spi_regs.v": "397b5ae9f8f43928bab0f2208f9514de70623100ab4ee88431f69a23570d837a",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_dir(base: Path, expected_map: dict[str, str]) -> None:
    for fname, expected in expected_map.items():
        fpath = base / fname
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing required upstream file: {fpath}")
        actual = sha256_bytes(fpath.read_bytes())
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch on {fname}: expected {expected}, got {actual}")


def build_behav_verilog(rtl_dir: Path) -> str:
    decode_v = (rtl_dir / "antifuse_decode.v").read_text(encoding="utf-8")
    regs_v = (rtl_dir / "antifuse_spi_regs.v").read_text(encoding="utf-8")
    dtop_v = (rtl_dir / "antifuse_digital_top.v").read_text(encoding="utf-8")

    # Namespace internal submodules so they cannot clash with any standalone bench imports
    for mod in ("antifuse_decode", "antifuse_spi_regs", "antifuse_digital_top"):
        decode_v = decode_v.replace(mod, f"af_macro_behav__{mod}")
        regs_v = regs_v.replace(mod, f"af_macro_behav__{mod}")
        dtop_v = dtop_v.replace(mod, f"af_macro_behav__{mod}")

    wrapper = f"""// SPDX-License-Identifier: Apache-2.0
// Behavioral RTL simulation model for P1 `antifuse_macro` (`region_i`, 32x11 = 352 cells).
// Derived from {UPSTREAM_REPO}@{UPSTREAM_COMMIT} (`rtl/antifuse_{{decode,spi_regs,digital_top}}.v`).

{decode_v}

{regs_v}

{dtop_v}

`default_nettype none

module antifuse_macro (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif
    input  wire clk,
    input  wire rst_n,
    input  wire sclk,
    input  wire mosi,
    output wire miso,
    output wire miso_oe,
    input  wire cs_n,
    output wire busy,
    inout  wire VPP,
    inout  wire VDDH_I,
    inout  wire VDDH_II,
    inout  wire VDDH_III,
    inout  wire VCLAMP,
    inout  wire IREF,
    inout  wire LEG_VDD,
    inout  wire VDDL,
    inout  wire VSS_ANALOG,
    inout  wire PLG_I,
    inout  wire BLG_I_MON,
    inout  wire PLG_II,
    inout  wire BLG_II,
    inout  wire PLG_III,
    inout  wire BLG_III
);
    wire [31:0] row_onehot;
    wire [31:0] col_onehot;
    wire [4:0]  row_sel;
    wire [4:0]  col_sel;
    wire        prog_en;
    wire        read_en;
    wire        pump_en;
    reg         sense_in;

    // 32 rows x 11 active Region-I columns (cols 0..10 = 352 cells)
    reg [10:0] blown_rows [0:31];
    integer r_idx;
    initial begin
        for (r_idx = 0; r_idx < 32; r_idx = r_idx + 1) begin
            blown_rows[r_idx] = 11'd0;
        end
    end

    always @(posedge clk) begin
        if (prog_en && (col_sel < 5'd11)) begin
            blown_rows[row_sel][col_sel[3:0]] <= 1'b1;
        end
    end

    always @* begin
        if (read_en && (col_sel < 5'd11)) begin
            sense_in = blown_rows[row_sel][col_sel[3:0]];
        end else begin
            sense_in = 1'b0;
        end
    end

    af_macro_behav__antifuse_digital_top #(
        .N            (32),
        .ARM_TIMEOUT  (4096),
        .READ_SETTLE  (8),
        .PUMP_WAIT_EN (0)
    ) i_digital_top (
        .clk        (clk),
        .rst_n      (rst_n),
        .sclk       (sclk),
        .mosi       (mosi),
        .cs_n       (cs_n),
        .miso       (miso),
        .miso_oe    (miso_oe),
        .row_onehot (row_onehot),
        .col_onehot (col_onehot),
        .row_sel    (row_sel),
        .col_sel    (col_sel),
        .prog_en    (prog_en),
        .read_en    (read_en),
        .sense_in   (sense_in),
        .busy       (busy),
        .pump_en    (pump_en),
        .pump_ready (1'b1)
    );

    wire _unused_af = &{{1'b0, row_onehot, col_onehot, pump_en}};
endmodule

`default_nettype wire
"""
    return wrapper


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--macro-dir", type=Path, required=True, help="Directory with pinned 8d71b901 layout/antifuse_macro files")
    ap.add_argument("--rtl-dir", type=Path, required=True, help="Directory with pinned 8d71b901 rtl/*.v files")
    args = ap.parse_args()

    verify_dir(args.macro_dir, UPSTREAM_MACRO_SHA256)
    verify_dir(args.rtl_dir, UPSTREAM_RTL_SHA256)

    out_dir = REPO_ROOT / "ip" / "antifuse_macro"
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    # 1. Load GDS and prefix all non-top subcells (`antifuse_macro__*`)
    ly = db.Layout()
    ly.read(str(args.macro_dir / "antifuse_macro.gds"))
    top = ly.cell("antifuse_macro")
    if top is None:
        raise RuntimeError("Missing top cell antifuse_macro in GDS")
    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith("antifuse_macro__"):
            cell.name = f"antifuse_macro__{cell.name}"
    gds_out = out_dir / "gds" / "antifuse_macro.gds"
    ly.write(str(gds_out))

    # 2. Copy LEF, Liberty, blackbox Verilog, and CDL/SPICE byte-for-byte unchanged
    lef_out = out_dir / "lef" / "antifuse_macro.lef"
    lib_out = out_dir / "lib" / "antifuse_macro.lib"
    vh_out = out_dir / "vh" / "antifuse_macro.v"
    spice_out = out_dir / "spice" / "antifuse_macro.spice"

    shutil.copy2(args.macro_dir / "antifuse_macro.lef", lef_out)
    shutil.copy2(args.macro_dir / "antifuse_macro.lib", lib_out)
    shutil.copy2(args.macro_dir / "antifuse_macro.v", vh_out)
    shutil.copy2(args.macro_dir / "antifuse_macro.cdl", spice_out)

    # 3. Write behavioral RTL simulation model for cocotb
    behav_out = out_dir / "vh" / "antifuse_macro_behav.v"
    behav_out.write_text(build_behav_verilog(args.rtl_dir), encoding="utf-8")

    outputs = {
        p.relative_to(out_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (gds_out, lef_out, lib_out, vh_out, behav_out, spice_out)
    }
    prov = {
        "macro": "antifuse_macro",
        "variant": "region_i",
        "total_measurement_cells": 352,
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": UPSTREAM_COMMIT,
        "upstream_pr": 856,
        "upstream_inputs": {
            **{f"layout/antifuse_macro/{k}": v for k, v in UPSTREAM_MACRO_SHA256.items()},
            **{f"rtl/{k}": v for k, v in UPSTREAM_RTL_SHA256.items()},
        },
        "size_um": [896.0, 1274.0],
        "origin_shift_um": [0.0, 0.0],
        "gds_subcell_prefix": "antifuse_macro__",
        "generated_outputs_sha256": outputs,
    }
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    print("Staged ip/antifuse_macro:", json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
