#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P4 `gf180-efuse-otp` (`variant-8x8`, 64-bit) views under `ip/efuse_otp_{array,ctrl}/`.

Source repository: https://github.com/2AMLogic/gf180-efuse-otp
Pinned commit:     10b0102477f95e43ea81eb2a7f7223b81879d627 (PR #554 merged to main)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all upstream `variant-8x8` macro & RTL files.
  2. Prefixes all non-top GDS subcells (`efuse_otp_array__*` and `efuse_otp_ctrl__*`) so
     internal subcells never collide during `chip_top` KLayout/Magic stream-out.
  3. Writes an explicit `(0, 0)` `PR_bndry` rectangle matching LEF `SIZE` (`1131.200 x 321.440`
     and `139.400 x 139.400`) on each top cell for `56-magic-streamout`.
  4. Normalizes LEF headers (`ORIGIN 0.000 0.000 ;`, 3-decimal `SIZE`, no duplicate `UNITS`).
  5. Generates `vh` (synthesis blackbox with `VPROG` exposed as a signal port), `__pp.v` (`pnl:`
     powered blackbox), `_behav.v` (`cocotb` simulation models), and transistor-level `.spice`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import verify_whole_die as vwd  # noqa: E402

UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-efuse-otp"
UPSTREAM_COMMIT = "10b0102477f95e43ea81eb2a7f7223b81879d627"

ARRAY_SIZE_UM = (1131.200, 321.440)
CTRL_SIZE_UM = (139.400, 139.400)

UPSTREAM_SHA256 = {
    "layout/variant-8x8/macro/efuse_otp_array.gds": "7320af2e82bed7704a396fecfd37689ae58bb1c49b4be1e9f48e3dfa1a686303",
    "layout/variant-8x8/macro/efuse_otp_array.lef": "d1c96ccfdb4843a1434fe8cfafbda2ada1df5f31a992bcec98d130949d64d5d5",
    "layout/variant-8x8/macro/efuse_otp_array.lib": "31f955aeff8d7b10fda82df8336cd354fd96f9b62a24cb139fde7ab376e4d016",
    "layout/variant-8x8/macro/efuse_otp_array.v": "8d4dbceb9445cfc35da2fc91404ed16719df3477c32a392c79770adf3fe53913",
    "layout/variant-8x8/macro/efuse_otp_array.spice": "6eaa5f6fcd81cfa066dbdc6d2ce1dab92e0b2f52a6d5cb9ab1027b9ca2ea2b85",
    "layout/variant-8x8/efuse_otp_ctrl.gds": "67630dfd4605157602678e7577eadd4f46d76fa195cc5efb7e350b8c1973bdaf",
    "layout/variant-8x8/efuse_otp_ctrl.asbuilt.v": "657407bbc3a148a381973f96f33b3ce33a460357dc4e40f27f2e9250e5bca467",
    "layout/variant-8x8/macro/efuse_otp_ctrl.lef": "1ab2e8a07b20d1b26e7c0d7b18f84403601678558d87cbc90ff8a4bceed68d46",
    "layout/variant-8x8/macro/efuse_otp_ctrl.lib": "03829920e8e189a8eaa9ef14da35a8d69091f2a1241fdef2bfce9b3fb3ac365f",
    "layout/variant-8x8/macro/efuse_otp_ctrl.v": "89b6a86042f5b50804a934b02c4f9600534284600066e3c134b018e47361ce22",
    "rtl/efuse_otp_ctrl.v": "812f696e79b2e7585f59575ebf8dc7e771460fddbe73421f655804d67caac58e",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stage_gds_with_prefix_and_bndry(src_gds: Path, dst_gds: Path, top_name: str, size_um: tuple[float, float]) -> None:
    ly = db.Layout()
    ly.read(str(src_gds))
    top = ly.cell(top_name)
    if top is None:
        raise RuntimeError(f"Missing top cell {top_name} in {src_gds}")
    prefix = f"{top_name}__"
    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith(prefix):
            cell.name = f"{prefix}{cell.name}"
    pr_box = db.Box(0, 0, round(size_um[0] / ly.dbu), round(size_um[1] / ly.dbu))
    pr_li = ly.layer(0, 0)
    top.shapes(pr_li).clear()
    top.shapes(pr_li).insert(pr_box)
    sv_opts = db.SaveLayoutOptions()
    sv_opts.gds2_write_timestamps = False
    ly.write(str(dst_gds), sv_opts)


def normalize_lef(raw_lef: str, macro_name: str, size_um: tuple[float, float]) -> str:
    idx = raw_lef.index(f"MACRO {macro_name}")
    body = raw_lef[idx:]
    body = re.sub(
        r"SIZE\s+[\d.]+\s+BY\s+[\d.]+\s*;",
        f"SIZE {size_um[0]:.3f} BY {size_um[1]:.3f} ;",
        body,
        count=1,
    )
    body = re.sub(
        rf"FOREIGN\s+{re.escape(macro_name)}\s+[\d.]+\s+[\d.]+\s*;",
        f"FOREIGN {macro_name} 0.000 0.000 ;",
        body,
        count=1,
    )
    if "ORIGIN " not in body.split("PIN ", 1)[0]:
        body = body.replace(
            "  CLASS BLOCK ;\n",
            "  CLASS BLOCK ;\n  ORIGIN 0.000 0.000 ;\n",
            1,
        )
    # Strip `LAYER Via1..Via4` blocks from `OBS` so OpenROAD `pdngen` can place `Via4` onto `PIN VDD`/`VSS`
    if "\n  OBS\n" in body:
        pre_obs, obs_and_tail = body.split("\n  OBS\n", 1)
        obs_body, post_obs = obs_and_tail.split("\n  END\n", 1)
        obs_lines = obs_body.splitlines()
        cleaned_obs: list[str] = []
        skip_via = False
        in_m5 = False
        for line in obs_lines:
            m = re.match(r"\s*LAYER\s+(\S+)\s*;", line)
            if m:
                lname = m.group(1)
                skip_via = lname.startswith("Via")
                in_m5 = lname == "Metal5"
            if skip_via:
                continue
            if in_m5 and macro_name == "efuse_otp_array":
                # Open the empty North Metal5 PDN landing band `x = 0..1110.0, y = 307.50..321.44`
                # over horizontal Metal4 `PIN VDD` (`y=308.44..312.44`) and `PIN VSS` (`y=315.44..319.44`)
                rm = re.match(r"(\s*)RECT\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*;", line)
                if rm:
                    indent, sx0, sy0, sx1, sy1 = rm.groups()
                    x0, y0, x1, y1 = float(sx0), float(sy0), float(sx1), float(sy1)
                    cx0, cy0, cx1, cy1 = 0.0, 305.500, 1110.000, size_um[1]
                    if x0 < cx1 and x1 > cx0 and y0 < cy1 and y1 > cy0:
                        if y0 < cy0:
                            cleaned_obs.append(f"{indent}RECT {x0:.3f} {y0:.3f} {x1:.3f} {cy0:.3f} ;")
                        if x1 > cx1:
                            cleaned_obs.append(f"{indent}RECT { max(x0, cx1):.3f} {max(y0, cy0):.3f} {x1:.3f} {y1:.3f} ;")
                        continue
            cleaned_obs.append(line)
        body = pre_obs + "\n  OBS\n" + "\n".join(cleaned_obs) + "\n  END\n" + post_obs
    header = 'VERSION 5.7 ;\n  NOWIREEXTENSIONATPIN ON ;\n  DIVIDERCHAR "/" ;\n  BUSBITCHARS "[]" ;\n'
    return header + body


def build_ctrl_spice(asbuilt_v: str, pdk_scl_spice: Path) -> str:
    subckt_pins = vwd.parse_spice_subckt_headers(pdk_scl_spice.read_text(encoding="utf-8", errors="replace"))
    mods = vwd.parse_structural_verilog(asbuilt_v)
    mod = mods["efuse_otp_ctrl"]
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    for lhs, rhs in mod.assigns:
        ra, rb = find(lhs), find(rhs)
        if ra != rb:
            parent[rb] = ra

    header_ports = ["VDD", "VSS", *mod.ports]
    lines = [
        "* SPDX-License-Identifier: Apache-2.0",
        f"* Derived from {UPSTREAM_REPO}@{UPSTREAM_COMMIT} layout/variant-8x8/efuse_otp_ctrl.asbuilt.v",
        f".subckt efuse_otp_ctrl {' '.join(header_ports)}",
    ]
    pg_map = {"VDD": "VDD", "VNW": "VDD", "VPWR": "VDD", "VPB": "VDD", "VSS": "VSS", "VPW": "VSS", "VGND": "VSS", "VNB": "VSS"}
    unconn_idx = 0
    for inst in mod.instances:
        if inst.master in vwd.PHYSICAL_ONLY_VERILOG_MASTERS or inst.master.startswith("gf180mcu_fd_sc_mcu7t5v0__fill") or inst.master.endswith("__endcap"):
            continue
        if inst.master not in subckt_pins:
            raise RuntimeError(f"Standard cell {inst.master} missing from {pdk_scl_spice}")
        pins = subckt_pins[inst.master]
        iname = vwd._sanitize_spice_token(inst.name)
        nets: list[str] = []
        for p in pins:
            if p in inst.conns and inst.conns[p]:
                nets.append(find(inst.conns[p][0]))
            elif p in pg_map:
                nets.append(pg_map[p])
            else:
                unconn_idx += 1
                nets.append(f"__unconn_{iname}_{p}_{unconn_idx}")
        lines.append(f"X{iname} {' '.join(nets)} {inst.master}")
    lines.append(".ends")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--upstream-dir", type=Path, required=True)
    ap.add_argument(
        "--pdk-scl-spice",
        type=Path,
        default=Path.home() / ".ciel/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/spice/gf180mcu_fd_sc_mcu7t5v0.spice",
    )
    args = ap.parse_args()

    for rel, expected in UPSTREAM_SHA256.items():
        fp = args.upstream_dir / rel
        if not fp.is_file():
            raise FileNotFoundError(f"Missing upstream file: {fp}")
        actual = sha256_bytes(fp.read_bytes())
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch on {rel}: expected {expected}, got {actual}")

    arr_dir = REPO_ROOT / "ip" / "efuse_otp_array"
    ctrl_dir = REPO_ROOT / "ip" / "efuse_otp_ctrl"
    for d in (arr_dir, ctrl_dir):
        for sub in ("gds", "lef", "lib", "spice", "vh"):
            (d / sub).mkdir(parents=True, exist_ok=True)

    # --- 1. Stage efuse_otp_array (8x8 = 64 bits, 1131.200 x 321.440 um) ---
    arr_gds = arr_dir / "gds" / "efuse_otp_array.gds"
    stage_gds_with_prefix_and_bndry(
        args.upstream_dir / "layout/variant-8x8/macro/efuse_otp_array.gds",
        arr_gds,
        "efuse_otp_array",
        ARRAY_SIZE_UM,
    )
    arr_lef = arr_dir / "lef" / "efuse_otp_array.lef"
    arr_lef.write_text(
        normalize_lef(
            (args.upstream_dir / "layout/variant-8x8/macro/efuse_otp_array.lef").read_text(encoding="utf-8"),
            "efuse_otp_array",
            ARRAY_SIZE_UM,
        ),
        encoding="utf-8",
    )
    arr_lib = arr_dir / "lib" / "efuse_otp_array.lib"
    arr_lib.write_bytes((args.upstream_dir / "layout/variant-8x8/macro/efuse_otp_array.lib").read_bytes())
    arr_spice = arr_dir / "spice" / "efuse_otp_array.spice"
    arr_spice.write_bytes((args.upstream_dir / "layout/variant-8x8/macro/efuse_otp_array.spice").read_bytes())

    arr_vh = arr_dir / "vh" / "efuse_otp_array.v"
    arr_vh.write_text(
        """// SPDX-License-Identifier: Apache-2.0
// Blackbox Verilog macro model for `efuse_otp_array` (8 rows x 8 cols = 64 bits).
`default_nettype none
(* blackbox *)
module efuse_otp_array (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    inout  wire       VPROG,
    input  wire [7:0] row_sel,
    input  wire [7:0] col_sel,
    input  wire       prog_strobe,
    input  wire       sense_en,
    input  wire       clk,
    output wire       sense_out
);
endmodule
`default_nettype wire
""",
        encoding="utf-8",
    )

    arr_pp = arr_dir / "vh" / "efuse_otp_array__pp.v"
    arr_pp.write_text(
        """// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module efuse_otp_array (
    inout  wire       VDD,
    inout  wire       VPROG,
    inout  wire       VSS,
    input  wire [7:0] row_sel,
    input  wire [7:0] col_sel,
    input  wire       prog_strobe,
    input  wire       sense_en,
    input  wire       clk,
    output wire       sense_out
);
endmodule
""",
        encoding="utf-8",
    )

    arr_behav = arr_dir / "vh" / "efuse_otp_array_behav.v"
    arr_behav.write_text(
        """// SPDX-License-Identifier: Apache-2.0
// Behavioral 8x8 (64-bit) eFuse OTP array model for RTL simulation (`cocotb`).
// Models irreversible poly-fuse blow (`0 -> 1`) when `prog_strobe` is held high
// for >= 80 consecutive `clk` cycles with valid one-hot `row_sel[7:0]` and `col_sel[7:0]`,
// and clocked sense-amplifier readout (`sense_out`) when `sense_en` is high.
`default_nettype none

module efuse_otp_array (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    inout  wire       VPROG,
    input  wire [7:0] row_sel,
    input  wire [7:0] col_sel,
    input  wire       prog_strobe,
    input  wire       sense_en,
    input  wire       clk,
    output reg        sense_out
);
    reg [63:0] blown = 64'd0;
    integer    prog_cycles = 0;

    function automatic [3:0] onehot8_idx(input [7:0] v);
        begin
            case (v)
                8'b0000_0001: onehot8_idx = 4'd0;
                8'b0000_0010: onehot8_idx = 4'd1;
                8'b0000_0100: onehot8_idx = 4'd2;
                8'b0000_1000: onehot8_idx = 4'd3;
                8'b0001_0000: onehot8_idx = 4'd4;
                8'b0010_0000: onehot8_idx = 4'd5;
                8'b0100_0000: onehot8_idx = 4'd6;
                8'b1000_0000: onehot8_idx = 4'd7;
                default:      onehot8_idx = 4'hF;
            endcase
        end
    endfunction

    wire [3:0] r_idx = onehot8_idx(row_sel);
    wire [3:0] c_idx = onehot8_idx(col_sel);
    wire       sel_valid = (r_idx < 4'd8) && (c_idx < 4'd8);
    wire [5:0] bit_idx = {r_idx[2:0], c_idx[2:0]};

    always @(posedge clk) begin
        if (prog_strobe && sel_valid) begin
            prog_cycles <= prog_cycles + 1;
            if (prog_cycles + 1 >= 80) begin
                blown[bit_idx] <= 1'b1;
            end
        end else begin
            prog_cycles <= 0;
        end

        if (sense_en && sel_valid) begin
            sense_out <= blown[bit_idx];
        end else if (!sense_en) begin
            sense_out <= 1'b0;
        end
    end
endmodule

`default_nettype wire
""",
        encoding="utf-8",
    )

    arr_outputs = {
        p.relative_to(arr_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (arr_gds, arr_lef, arr_lib, arr_vh, arr_pp, arr_behav, arr_spice)
    }
    arr_prov = {
        "macro": "efuse_otp_array",
        "variant": "variant-8x8",
        "rows": 8,
        "cols": 8,
        "bits": 64,
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": UPSTREAM_COMMIT,
        "upstream_pr": 554,
        "upstream_inputs": {
            k: UPSTREAM_SHA256[k]
            for k in (
                "layout/variant-8x8/macro/efuse_otp_array.gds",
                "layout/variant-8x8/macro/efuse_otp_array.lef",
                "layout/variant-8x8/macro/efuse_otp_array.lib",
                "layout/variant-8x8/macro/efuse_otp_array.v",
                "layout/variant-8x8/macro/efuse_otp_array.spice",
            )
        },
        "size_um": list(ARRAY_SIZE_UM),
        "origin_shift_um": [0.0, 0.0],
        "gds_subcell_prefix": "efuse_otp_array__",
        "generated_outputs_sha256": arr_outputs,
    }
    (arr_dir / "provenance.json").write_text(json.dumps(arr_prov, indent=2) + "\n", encoding="utf-8")

    # --- 2. Stage efuse_otp_ctrl (ROWS=8, COLS=8, AW=6, 139.400 x 139.400 um) ---
    ctrl_gds = ctrl_dir / "gds" / "efuse_otp_ctrl.gds"
    stage_gds_with_prefix_and_bndry(
        args.upstream_dir / "layout/variant-8x8/efuse_otp_ctrl.gds",
        ctrl_gds,
        "efuse_otp_ctrl",
        CTRL_SIZE_UM,
    )
    ctrl_lef = ctrl_dir / "lef" / "efuse_otp_ctrl.lef"
    ctrl_lef.write_text(
        normalize_lef(
            (args.upstream_dir / "layout/variant-8x8/macro/efuse_otp_ctrl.lef").read_text(encoding="utf-8"),
            "efuse_otp_ctrl",
            CTRL_SIZE_UM,
        ),
        encoding="utf-8",
    )
    ctrl_lib = ctrl_dir / "lib" / "efuse_otp_ctrl.lib"
    ctrl_lib.write_bytes((args.upstream_dir / "layout/variant-8x8/macro/efuse_otp_ctrl.lib").read_bytes())

    ctrl_vh = ctrl_dir / "vh" / "efuse_otp_ctrl.v"
    ctrl_vh.write_bytes((args.upstream_dir / "layout/variant-8x8/macro/efuse_otp_ctrl.v").read_bytes())

    ctrl_pp = ctrl_dir / "vh" / "efuse_otp_ctrl__pp.v"
    ctrl_pp.write_text(
        """// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module efuse_otp_ctrl (
    inout  wire       VDD,
    inout  wire       VSS,
    input  wire       clk,
    input  wire       rst,
    input  wire [5:0] addr,
    input  wire       prog_en,
    input  wire       rd_en,
    input  wire       sense_in,
    output wire       prog_strobe,
    output wire [7:0] row_sel,
    output wire [7:0] col_sel,
    output wire       sense_en,
    output wire       dout,
    output wire       busy
);
endmodule
""",
        encoding="utf-8",
    )

    raw_ctrl_rtl = (args.upstream_dir / "rtl/efuse_otp_ctrl.v").read_text(encoding="utf-8")
    ctrl_rtl_8x8 = (
        raw_ctrl_rtl.replace("parameter ROWS          = 32,", "parameter ROWS          = 8,")
        .replace("parameter AW            = 8,", "parameter AW            = 6,")
    )
    ctrl_behav = ctrl_dir / "vh" / "efuse_otp_ctrl_behav.v"
    ctrl_behav.write_text(
        f"// SPDX-License-Identifier: Apache-2.0\n"
        f"// Upstream: {UPSTREAM_REPO}@{UPSTREAM_COMMIT} rtl/efuse_otp_ctrl.v (ROWS=8, COLS=8, AW=6)\n"
        + ctrl_rtl_8x8,
        encoding="utf-8",
    )

    ctrl_spice = ctrl_dir / "spice" / "efuse_otp_ctrl.spice"
    ctrl_spice.write_text(
        build_ctrl_spice(
            (args.upstream_dir / "layout/variant-8x8/efuse_otp_ctrl.asbuilt.v").read_text(encoding="utf-8"),
            args.pdk_scl_spice,
        ),
        encoding="utf-8",
    )

    ctrl_outputs = {
        p.relative_to(ctrl_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (ctrl_gds, ctrl_lef, ctrl_lib, ctrl_vh, ctrl_pp, ctrl_behav, ctrl_spice)
    }
    ctrl_prov = {
        "macro": "efuse_otp_ctrl",
        "variant": "variant-8x8",
        "rows": 8,
        "cols": 8,
        "address_width": 6,
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": UPSTREAM_COMMIT,
        "upstream_pr": 554,
        "upstream_inputs": {
            k: UPSTREAM_SHA256[k]
            for k in (
                "layout/variant-8x8/efuse_otp_ctrl.gds",
                "layout/variant-8x8/efuse_otp_ctrl.asbuilt.v",
                "layout/variant-8x8/macro/efuse_otp_ctrl.lef",
                "layout/variant-8x8/macro/efuse_otp_ctrl.lib",
                "layout/variant-8x8/macro/efuse_otp_ctrl.v",
                "rtl/efuse_otp_ctrl.v",
            )
        },
        "size_um": list(CTRL_SIZE_UM),
        "origin_shift_um": [0.0, 0.0],
        "gds_subcell_prefix": "efuse_otp_ctrl__",
        "generated_outputs_sha256": ctrl_outputs,
    }
    (ctrl_dir / "provenance.json").write_text(json.dumps(ctrl_prov, indent=2) + "\n", encoding="utf-8")
    print("Staged efuse_otp_array:", json.dumps(arr_outputs, indent=2))
    print("Staged efuse_otp_ctrl:", json.dumps(ctrl_outputs, indent=2))


if __name__ == "__main__":
    main()
