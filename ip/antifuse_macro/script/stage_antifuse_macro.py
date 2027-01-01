#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P1a `gf180-antifuse` (`array_32x32` 1,024-cell `antifuse_macro`, `poly_res=1k`) views under `ip/antifuse_macro/`.

Source repository: https://github.com/2AMLogic/gf180-antifuse
Pinned commit:     834144289910e4c15a025be5702a7879d2e37ae3 (PR #866 merged to main)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all 5 upstream `layout/antifuse_macro/` views
     (`gds`, `lef`, `v`, `lib`, `cdl`) and the 3 `rtl/` behavioral simulation sources.
  2. Prefixes all non-top GDS subcells (`antifuse_macro__*`) in `gds/antifuse_macro.gds`
     and stamps an explicit `(0, 0)` `PR_bndry` (`0, 0 .. 896.0, 1274.0`) on top cell
     `antifuse_macro` with reproducible zero-timestamp GDS output.
  3. Builds a self-contained behavioral simulation model (`vh/antifuse_macro_behav.v`)
     wrapping the exact upstream `antifuse_digital_top` RTL + a full 32x32 (`array_32x32`,
     1,024-cell) behavioral antifuse array for `cocotb/chip_top_tb.py`.

A layout over the 5 MB per-file limit is held in the artifact store, not in Git (`ip/stored_layout.py`):
  * When the sibling holds its GDS there, pass its published release asset with `--gds-asset`
    and its manifest at the pinned commit with `--sibling-manifest`. The asset is accepted only
    when its uncompressed SHA-256 equals the pin below, which equals the sibling's manifest entry.
  * A staged GDS over the limit that is not the revision already in Git is stored with
    `klt artifact put` and recorded by manifest and summary; `--release-asset` names its public copy.
  * Outputs are staged into a scratch tree and installed only once accepted, so a refused run leaves
    the tree's layout as it was. `--check` compares them with what is recorded, and installs nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "ip"))
import stored_layout  # noqa: E402

UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-antifuse"
UPSTREAM_COMMIT = "834144289910e4c15a025be5702a7879d2e37ae3"
UPSTREAM_GDS = "layout/antifuse_macro/antifuse_macro.gds"
MACRO_SIZE_UM = (896.000, 1274.000)

UPSTREAM_MACRO_SHA256 = {
    "antifuse_macro.gds": "48d30424e1ac253d4770509fe357c9e7cfd2c1e21d76a63cfc715fc8f232612b",
    "antifuse_macro.lef": "a30d5069e43b9ad73465c8fc12e84a6abf2958ab05f8f818ef1b200c1d31d3ef",
    "antifuse_macro.v": "f2f9d367b8cb973d0dad7ba4acb63e8e499b8fc164d9bc23aed95b2b3de5d6a2",
    "antifuse_macro.lib": "394149fff91f2359f1a6ba5357b58442d54d98235b3f42efb2430dd545b754d2",
    "antifuse_macro.cdl": "544627f1cf1091da730d9dadd76a89755d0fa17450e520539314e24b6bbcc89e",
}

UPSTREAM_RTL_SHA256 = {
    "antifuse_decode.v": "614c57cdfec400f1c6e54e222d51a4887c5f399a20983fe53ee087cae8c53d39",
    "antifuse_digital_top.v": "38777ea65a795af3aa6ac37bb74f4ba9f2299c7522cf96beb26b9f8355e5884d",
    "antifuse_spi_regs.v": "debf19ea8786ae6630f7105185754d8e6022e82603bdca1fd302ead0d806c9e5",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_dir(base: Path, expected_map: dict[str, str], gds_asset: Path | None = None) -> None:
    """Hold every pinned file to its digest. `gds_asset` stands in for a GDS the sibling's tree no longer holds."""
    for fname, expected in expected_map.items():
        fpath = gds_asset if fname == "antifuse_macro.gds" and gds_asset is not None else base / fname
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
// Behavioral RTL simulation model for P1a `antifuse_macro` (`array_32x32`, 32x32 = 1,024 cells).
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

    // 32 rows x 32 columns (Region I + II + III = 1,024 cells)
    reg [31:0] blown_rows [0:31];
    integer r_idx;
    initial begin
        for (r_idx = 0; r_idx < 32; r_idx = r_idx + 1) begin
            blown_rows[r_idx] = 32'd0;
        end
    end

    always @(posedge clk) begin
        if (prog_en) begin
            blown_rows[row_sel][col_sel] <= 1'b1;
        end
    end

    always @* begin
        if (read_en) begin
            sense_in = blown_rows[row_sel][col_sel];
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
        .bd_detect  (1'b0),
        .busy       (busy),
        .pump_en    (pump_en),
        .pump_ready (1'b1)
    );

    wire _unused_af = &{{1'b0, row_onehot, col_onehot, pump_en}};
endmodule

`default_nettype wire
"""
    return wrapper


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--macro-dir", type=Path, required=True, help="Directory with pinned 8d71b901 layout/antifuse_macro files")
    ap.add_argument("--rtl-dir", type=Path, required=True, help="Directory with pinned 8d71b901 rtl/*.v files")
    stored_layout.add_stage_arguments(ap)
    args = ap.parse_args(argv)

    gds_asset = stored_layout.sibling_gds(args, UPSTREAM_GDS, UPSTREAM_MACRO_SHA256["antifuse_macro.gds"])
    verify_dir(args.macro_dir, UPSTREAM_MACRO_SHA256, gds_asset)
    verify_dir(args.rtl_dir, UPSTREAM_RTL_SHA256)

    # Everything is staged into a scratch tree and installed only once it is accepted.
    out_root = stored_layout.scratch_root(REPO_ROOT, "ip/antifuse_macro")
    out_dir = out_root / "ip" / "antifuse_macro"
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    # 1. Load GDS and prefix all non-top subcells (`antifuse_macro__*`)
    ly = db.Layout()
    ly.read(str(gds_asset or args.macro_dir / "antifuse_macro.gds"))
    top = ly.cell("antifuse_macro")
    if top is None:
        raise RuntimeError("Missing top cell antifuse_macro in GDS")
    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith("antifuse_macro__"):
            cell.name = f"antifuse_macro__{cell.name}"
    pr_box = db.Box(0, 0, round(MACRO_SIZE_UM[0] / ly.dbu), round(MACRO_SIZE_UM[1] / ly.dbu))
    pr_li = ly.layer(0, 0)
    top.shapes(pr_li).clear()
    top.shapes(pr_li).insert(pr_box)
    gds_out = out_dir / "gds" / "antifuse_macro.gds"
    sv_opts = db.SaveLayoutOptions()
    sv_opts.gds2_write_timestamps = False
    ly.write(str(gds_out), sv_opts)

    # 2. Copy LEF, Liberty, blackbox Verilog, and CDL/SPICE byte-for-byte unchanged
    lef_out = out_dir / "lef" / "antifuse_macro.lef"
    lib_out = out_dir / "lib" / "antifuse_macro.lib"
    vh_out = out_dir / "vh" / "antifuse_macro.v"
    pp_out = out_dir / "vh" / "antifuse_macro__pp.v"
    spice_out = out_dir / "spice" / "antifuse_macro.spice"

    shutil.copy2(args.macro_dir / "antifuse_macro.lef", lef_out)
    shutil.copy2(args.macro_dir / "antifuse_macro.lib", lib_out)
    shutil.copy2(args.macro_dir / "antifuse_macro.v", vh_out)
    shutil.copy2(args.macro_dir / "antifuse_macro.cdl", spice_out)
    if not pp_out.is_file():
        raise RuntimeError("Missing expected vh/antifuse_macro__pp.v")

    # 3. Write behavioral RTL simulation model for cocotb
    behav_out = out_dir / "vh" / "antifuse_macro_behav.v"
    behav_out.write_text(build_behav_verilog(args.rtl_dir), encoding="utf-8")

    outputs = {
        p.relative_to(out_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (gds_out, lef_out, lib_out, vh_out, pp_out, behav_out, spice_out)
    }
    staged = [f"ip/antifuse_macro/{rel}" for rel in outputs]
    if args.check:
        stored_layout.check_regenerated(REPO_ROOT, out_root, staged, db.__version__)
        print("Regenerated ip/antifuse_macro matches what is recorded:", json.dumps(outputs, indent=2))
        return
    upstream_inputs = {
        **{f"layout/antifuse_macro/{k}": v for k, v in UPSTREAM_MACRO_SHA256.items()},
        **{f"rtl/{k}": v for k, v in UPSTREAM_RTL_SHA256.items()},
    }
    stored_gds = stored_layout.hold_output(
        REPO_ROOT,
        out_root,
        "ip/antifuse_macro/gds/antifuse_macro.gds",
        klayout_version=db.__version__,
        design_revision={"repo": UPSTREAM_REPO, "commit": UPSTREAM_COMMIT},
        inputs=upstream_inputs,
        checks={
            "upstream_input_sha256_pins": "pass",
            "gds_subcell_prefix": "antifuse_macro__",
            "top_pr_bndry_um": [0.0, 0.0, *MACRO_SIZE_UM],
        },
        command=stored_layout.command_line(__file__, argv),
        release_asset=args.release_asset,
    )
    prov = {
        "macro": "antifuse_macro",
        "variant": "array_32x32",
        "poly_res": "1k",
        "total_measurement_cells": 1024,
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": UPSTREAM_COMMIT,
        "upstream_pr": 866,
        "upstream_inputs": {
            **{f"layout/antifuse_macro/{k}": v for k, v in UPSTREAM_MACRO_SHA256.items()},
            **{f"rtl/{k}": v for k, v in UPSTREAM_RTL_SHA256.items()},
        },
        "size_um": [896.0, 1274.0],
        "origin_shift_um": [0.0, 0.0],
        "gds_subcell_prefix": "antifuse_macro__",
        "generated_outputs_sha256": outputs,
    }
    if stored_gds is not None:
        prov["stored_outputs"] = {"gds/antifuse_macro.gds": stored_gds}
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    stored_layout.install(REPO_ROOT, out_root, [*staged, "ip/antifuse_macro/provenance.json"])
    print("Staged ip/antifuse_macro:", json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
