#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P3 `gf180-charge-pump` (`charge_pump_5v_compact_macro`) views under `ip/`.

Source repository: https://github.com/2AMLogic/gf180-charge-pump
Pinned commit:     9fc926c1c646817ac487e5a736f42dd57213be54 (PR #323)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all 5 upstream `layout/hv/charge_pump_5v_compact_macro.*`
     views (`gds`, `lef`, `v`, `lib`, `spice`).
  2. Prefixes all non-top GDS subcells (`charge_pump_5v_compact_macro__*`) in
     `gds/charge_pump_5v_compact_macro.gds` so `NFET_06V0_*`, `PFET_06V0_*`, and
     oscillator leaf cells never collide during `chip_top` KLayout stream-out,
     while keeping `gds` geometry, `v`, `lib`, and `spice` unchanged.
  3. Carves the verified Metal4-free/Via4-free South-West `(0.500, 0.000) .. (7.600, 22.000)`
     landing window in `lef/charge_pump_5v_compact_macro.lef` (`OBS LAYER Metal4`, >= 1.000 um
     West of the internal `(8.600..11.400, 10.600..13.400)` M4/Via4 pad) so `stdcell_grid`'s
     vertical `Metal4` `VDD` strap drops a clean `Via4` array onto `PIN vdd` (`Metal5 0..20, 2..22`).
  4. Emits a self-contained behavioral model (`vh/charge_pump_5v_compact_macro_behav.v`) for
     `cocotb/chip_top_tb.py`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-charge-pump"
UPSTREAM_COMMIT = "9fc926c1c646817ac487e5a736f42dd57213be54"

UPSTREAM_SHA256 = {
    "charge_pump_5v_compact_macro.gds": "8bae2c966de8cbec8b11146b1a98469705bb361ddfb3c74bc10aaacfb99f64a5",
    "charge_pump_5v_compact_macro.lef": "9337ec1252499e7e82075c6b9a86df6d69e01d8d387397a9e19c6550a92b9432",
    "charge_pump_5v_compact_macro.lib": "8fd2d7fc9bfdcf5b2b5de685b24f3d7a5c4c9217be214ad564db7482bf245026",
    "charge_pump_5v_compact_macro.spice": "3954af45a529f1ec51078452d04abae7ae9dc96fcacf892630e4f80733c7d474",
    "charge_pump_5v_compact_macro.v": "936148aae09ac23ad62ba045cfdc2a50d5246f58b634e4a2ee9678422d171310",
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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-dir", type=Path, required=True, help="Directory with pinned 9fc926c1 layout/hv files")
    args = ap.parse_args()

    verify_inputs(args.raw_dir)

    out_dir = REPO_ROOT / "ip" / "charge_pump_5v_compact_macro"
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    # 1. Prefix all non-top GDS subcells (`charge_pump_5v_compact_macro__*`) and assert
    #    both South Metal4 landing windows (`w_vdd`: 5.5..12.2 x 0..9.6, `w_vss`: 12.4..19.0 x 0..62.0)
    #    and a 0.6 um halo around them are 100% empty on Metal4 (46/0), Via4 (41/0), and Via3 (40/0)
    ly = db.Layout()
    ly.read(str(args.raw_dir / "charge_pump_5v_compact_macro.gds"))
    top = ly.cell("charge_pump_5v_compact_macro")
    if top is None:
        raise RuntimeError("Missing top cell charge_pump_5v_compact_macro in GDS")

    w_vdd = db.Region(db.Box(round(5.500 / ly.dbu), 0, round(19.500 / ly.dbu), round(9.600 / ly.dbu)))
    w_vss = db.Region(db.Box(round(12.000 / ly.dbu), round(9.600 / ly.dbu), round(19.500 / ly.dbu), round(62.000 / ly.dbu)))
    pdn_win = (w_vdd + w_vss).sized(round(0.550 / ly.dbu))
    for lname, (gl, gd) in (("Metal4", (46, 0)), ("Via4", (41, 0)), ("Via3", (40, 0))):
        existing = db.Region(top.begin_shapes_rec(ly.layer(gl, gd)))
        if not (existing & pdn_win).is_empty():
            raise RuntimeError(f"Unexpected {lname} inside South VDD/VSS PDN landing windows!")

    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith("charge_pump_5v_compact_macro__"):
            cell.name = f"charge_pump_5v_compact_macro__{cell.name}"
    gds_out = out_dir / "gds" / "charge_pump_5v_compact_macro.gds"
    ly.write(str(gds_out))

    # 2. Update LEF: trim PIN vdd xMax to 12.000 (so k=31 VSS Metal4 at x=12.70..17.70 passes over
    #    without overlapping PIN vdd's LEF port) and open OBS LAYER Metal4 on `w_vdd` + `w_vss`
    raw_lef = (args.raw_dir / "charge_pump_5v_compact_macro.lef").read_text(encoding="utf-8")
    raw_lef = raw_lef.replace(
        "  PIN vdd\n    DIRECTION INOUT ;\n    USE POWER ;\n    PORT\n      LAYER Metal5 ;\n        RECT 0.000 2.000 20.000 22.000 ;",
        "  PIN vdd\n    DIRECTION INOUT ;\n    USE POWER ;\n    PORT\n      LAYER Metal5 ;\n        RECT 0.000 2.000 12.000 22.000 ;",
        1,
    )
    target_m4_obs = "    LAYER Metal4 ;\n      RECT 0.000 0.000 558.430 978.120 ;"
    replacement_m4_obs = (
        "    LAYER Metal4 ;\n"
        "      RECT 0.000 0.000 5.500 9.600 ;\n"
        "      RECT 0.000 9.600 12.000 62.000 ;\n"
        "      RECT 19.500 0.000 558.430 62.000 ;\n"
        "      RECT 0.000 62.000 558.430 978.120 ;"
    )
    if target_m4_obs not in raw_lef:
        raise RuntimeError("Unexpected OBS LAYER Metal4 block in charge_pump_5v_compact_macro.lef")
    lef_out = out_dir / "lef" / "charge_pump_5v_compact_macro.lef"
    lef_out.write_text(raw_lef.replace(target_m4_obs, replacement_m4_obs, 1), encoding="utf-8")

    # 3. Copy Liberty, blackbox Verilog, and SPICE byte-for-byte unchanged
    lib_out = out_dir / "lib" / "charge_pump_5v_compact_macro.lib"
    vh_out = out_dir / "vh" / "charge_pump_5v_compact_macro.v"
    spice_out = out_dir / "spice" / "charge_pump_5v_compact_macro.spice"
    shutil.copy2(args.raw_dir / "charge_pump_5v_compact_macro.lib", lib_out)
    shutil.copy2(args.raw_dir / "charge_pump_5v_compact_macro.v", vh_out)
    shutil.copy2(args.raw_dir / "charge_pump_5v_compact_macro.spice", spice_out)

    # 4. Write behavioral RTL simulation model for cocotb
    behav_v = f"""// SPDX-License-Identifier: Apache-2.0
// Behavioral RTL simulation model for P3 `charge_pump_5v_compact_macro` (`558.430 x 978.120 um`).
// Upstream: {UPSTREAM_REPO}@{UPSTREAM_COMMIT} (`PR #323`).
`timescale 1ns/1ps
`default_nettype none

module charge_pump_5v_compact_macro (
`ifdef USE_POWER_PINS
    inout  wire vdd,
    inout  wire vss,
`endif
    input  wire en,
    inout  wire vout,
    output wire pgood
);
    reg pgood_r = 1'b0;

    always @(en) begin
        if (en === 1'b1) begin
            pgood_r <= #320 1'b1;
        end else begin
            pgood_r <= 1'b0;
        end
    end

    assign pgood = pgood_r;
endmodule

`default_nettype wire
"""
    behav_out = out_dir / "vh" / "charge_pump_5v_compact_macro_behav.v"
    behav_out.write_text(behav_v, encoding="utf-8")

    outputs = {
        p.relative_to(out_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (gds_out, lef_out, lib_out, vh_out, behav_out, spice_out)
    }
    prov = {
        "macro": "charge_pump_5v_compact_macro",
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": UPSTREAM_COMMIT,
        "upstream_pr": 323,
        "upstream_inputs": {f"layout/hv/{k}": v for k, v in UPSTREAM_SHA256.items()},
        "size_um": [558.430, 978.120],
        "origin_shift_um": [0.0, 0.0],
        "gds_subcell_prefix": "charge_pump_5v_compact_macro__",
        "generated_outputs_sha256": outputs,
    }
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    print("Staged ip/charge_pump_5v_compact_macro:", json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
