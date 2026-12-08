#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P4 `gf180-efuse-otp` (`variant-8x8`, 64-bit) views under `ip/efuse_otp_{array,ctrl}/`.

Source repository: https://github.com/2AMLogic/gf180-efuse-otp
Pinned commit:     a5b59fbdff79b74d90af125a33e0947f120a361c (PR #556 merged to main)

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
UPSTREAM_COMMIT = "a5b59fbdff79b74d90af125a33e0947f120a361c"
UPSTREAM_PR = 556

ARRAY_SIZE_UM = (1131.200, 321.440)
CTRL_SIZE_UM = (139.400, 139.400)

METAL_LAYERS = {
    "Metal1": (34, 0, 34, 4),
    "Metal2": (36, 0, 36, 4),
    "Metal3": (42, 0, 42, 4),
    "Metal4": (46, 0, 46, 4),
    "Metal5": (81, 0, 81, 4),
}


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


def stage_ctrl_gds_and_lef(src_gds: Path, raw_lef: str, dst_gds: Path, dst_lef: Path) -> None:
    """Stage `efuse_otp_ctrl` (8x8, 139.400 x 139.400 um) with pruned dummy fill and PG-clean tight OBS."""
    ly = db.Layout()
    ly.read(str(src_gds))
    top = ly.cell("efuse_otp_ctrl")
    if top is None:
        raise RuntimeError(f"Missing top cell efuse_otp_ctrl in {src_gds}")
    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith("efuse_otp_ctrl__"):
            cell.name = f"efuse_otp_ctrl__{cell.name}"

    macro_box = dbox(0.0, 0.0, *CTRL_SIZE_UM, dbu=ly.dbu)
    pre_obs = raw_lef.split("  OBS\n", 1)[0]
    pin_blocks = re.findall(r"(  PIN (\S+)\n.*?  END \2)", pre_obs, flags=re.DOTALL)

    m2_pins = db.Region()
    m4_pins = db.Region()
    m5_pins = db.Region()
    cleaned_pins: list[str] = []

    # Expose efuse_otp_ctrl's 6 internal vertical Metal4 VDD/VSS stripes inside the two
    # Metal5-free horizontal bands (`y = 15.38..53.00` and `y = 60.12..97.80`, total 82.42 um > 75 um HPITCH)
    # AND clear OBS LAYER Metal5 over `PIN VDD` (`10.08..129.36, 99.12..103.60`) and `PIN VSS`
    # (`10.08..129.36, 54.32..58.80`) so BOTH horizontal Metal5 and vertical Metal4 stdcell_grid straps
    # drop Via4 arrays onto VDD and VSS (`0` PSM-0038/PSM-0039 warnings in OpenROAD.IRDropReport).
    extra_ctrl_m4_ports = {
        "VDD": [
            (35.280, 15.380, 39.760, 53.000),
            (80.080, 15.380, 84.560, 53.000),
            (124.880, 15.380, 129.360, 53.000),
            (35.280, 60.120, 39.760, 97.800),
            (80.080, 60.120, 84.560, 97.800),
            (124.880, 60.120, 129.360, 97.800),
        ],
        "VSS": [
            (30.240, 15.380, 34.720, 53.000),
            (75.040, 15.380, 79.520, 53.000),
            (119.840, 15.380, 124.320, 53.000),
            (30.240, 60.120, 34.720, 97.800),
            (75.040, 60.120, 79.520, 97.800),
            (119.840, 60.120, 124.320, 97.800),
        ],
    }

    for block_text, pname in pin_blocks:
        lines = block_text.splitlines()
        if "DIRECTION INPUT" in block_text and "USE SIGNAL" in block_text and "ANTENNA" not in block_text:
            idx = next(i for i, l in enumerate(lines) if "USE SIGNAL" in l)
            lines.insert(idx + 1, "    ANTENNAGATEAREA 0.600000 ;")
        elif "DIRECTION OUTPUT" in block_text and "USE SIGNAL" in block_text and "ANTENNA" not in block_text:
            idx = next(i for i, l in enumerate(lines) if "USE SIGNAL" in l)
            lines.insert(idx + 1, "    ANTENNADIFFAREA 0.720000 ;")
        if pname in extra_ctrl_m4_ports:
            end_idx = len(lines) - 1
            extra_lines = ["    PORT", "      LAYER Metal4 ;"]
            for x0, y0, x1, y1 in extra_ctrl_m4_ports[pname]:
                extra_lines.append(f"        RECT {x0:.3f} {y0:.3f} {x1:.3f} {y1:.3f} ;")
                m4_pins.insert(dbox(x0, y0, x1, y1, dbu=ly.dbu))
            extra_lines.append("    END")
            lines[end_idx:end_idx] = extra_lines
        cleaned_pins.append("\n".join(lines))
        cur_layer = None
        for l in lines:
            lm = re.search(r"LAYER\s+(Metal\d)", l)
            if lm:
                cur_layer = lm.group(1)
            rm = re.search(r"RECT\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", l)
            if rm and cur_layer in ("Metal2", "Metal5"):
                bx = dbox(*(float(v) for v in rm.groups()), dbu=ly.dbu)
                if cur_layer == "Metal2":
                    m2_pins.insert(bx)
                else:
                    m5_pins.insert(bx)

    m5_pdn_bands = db.Region()
    m5_pdn_bands.insert(dbox(0.000, 15.380, CTRL_SIZE_UM[0], 53.000, dbu=ly.dbu))
    m5_pdn_bands.insert(dbox(0.000, 60.120, CTRL_SIZE_UM[0], 97.800, dbu=ly.dbu))

    # Also leave Metal4-free segments underneath Metal5 PIN VDD / PIN VSS open in OBS Metal4
    # so vertical stdcell_grid Metal4 straps can drop Via4 directly onto PIN VDD / PIN VSS too
    m4_open_under_m5_pg = db.Region()
    for y0, y1 in ((54.320, 58.800), (99.120, 103.600)):
        for x0, x1 in ((10.080, 28.500), (41.500, 54.000), (58.000, 73.300), (93.800, 118.000)):
            m4_open_under_m5_pg.insert(dbox(x0, y0, x1, y1, dbu=ly.dbu))

    keepout_by_layer = {
        "Metal2": m2_pins.sized(round(3.0 / ly.dbu)),
        "Metal3": (m2_pins.sized(round(3.0 / ly.dbu)) + m4_pins.sized(round(3.0 / ly.dbu))).merged(),
        "Metal4": (
            m2_pins.sized(round(3.0 / ly.dbu))
            + m4_pins.sized(round(3.0 / ly.dbu))
            + m4_open_under_m5_pg.sized(round(3.0 / ly.dbu))
            + m5_pdn_bands.sized(round(3.0 / ly.dbu))
        ).merged(),
        "Metal5": (m5_pins.sized(round(3.0 / ly.dbu)) + m5_pdn_bands.sized(round(3.0 / ly.dbu))).merged(),
    }

    fill_cell = ly.cell("efuse_otp_ctrl__density_fill")
    if fill_cell is None:
        raise RuntimeError("Missing efuse_otp_ctrl__density_fill cell")
    fill_insts = [inst for inst in top.each_inst() if inst.cell_index == fill_cell.cell_index()]
    if len(fill_insts) != 1:
        raise RuntimeError(f"Expected 1 density_fill instance, found {len(fill_insts)}")
    to_fill = fill_insts[0].trans.inverted()
    perim_dbu = round(2.5 / ly.dbu)
    inner = db.Box(
        macro_box.left + perim_dbu,
        macro_box.bottom + perim_dbu,
        macro_box.right - perim_dbu,
        macro_box.top - perim_dbu,
    )
    perim_ring = db.Region(macro_box) - db.Region(inner)
    for mname in ("Metal2", "Metal3", "Metal4", "Metal5"):
        _, _, dl, dd = METAL_LAYERS[mname]
        li = ly.find_layer(dl, dd)
        if li is None or li < 0:
            continue
        keepout_local = (perim_ring + keepout_by_layer[mname]).merged().transformed(to_fill)
        existing = db.Region(fill_cell.shapes(li))
        fill_cell.shapes(li).clear()
        fill_cell.shapes(li).insert(existing.not_interacting(keepout_local))

    pr_li = ly.layer(0, 0)
    top.shapes(pr_li).clear()
    top.shapes(pr_li).insert(macro_box)
    sv_opts = db.SaveLayoutOptions()
    sv_opts.gds2_write_timestamps = False
    ly.write(str(dst_gds), sv_opts)

    full = db.Region(macro_box)
    obs_regions = {
        "Metal1": full,
        "Metal2": (full - m2_pins).merged(),
        "Metal3": full,
        "Metal4": (full - (m4_pins + m4_open_under_m5_pg)).merged(),
        "Metal5": (full - (m5_pins + m5_pdn_bands)).merged(),
    }
    lef_lines = [
        "VERSION 5.7 ;",
        "  NOWIREEXTENSIONATPIN ON ;",
        '  DIVIDERCHAR "/" ;',
        '  BUSBITCHARS "[]" ;',
        "MACRO efuse_otp_ctrl",
        "  CLASS BLOCK ;",
        "  FOREIGN efuse_otp_ctrl 0.000 0.000 ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {CTRL_SIZE_UM[0]:.3f} BY {CTRL_SIZE_UM[1]:.3f} ;",
        "  SYMMETRY X Y R90 ;",
        *cleaned_pins,
        "  OBS",
    ]
    for mname in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5"):
        lef_lines.extend(region_to_lef_rects(obs_regions[mname], mname, dbu=ly.dbu))
    lef_lines.extend(["  END", "END efuse_otp_ctrl", "END LIBRARY", ""])
    dst_lef.write_text("\n".join(lef_lines), encoding="utf-8")

UPSTREAM_SHA256 = {
    "layout/variant-8x8/macro/efuse_otp_array.gds": "0ae58ba5b0ba6cafe5417aaf40be7fcb130d791d4a69053e76adc02c64b40bd0",
    "layout/variant-8x8/macro/efuse_otp_array.lef": "1692d31851c6831e06ca0b6b59f3ee7706ba3a32564b5d56fb8548b467dfc56d",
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
                # Open the empty North Metal5 PDN landing band `x = 0..1110.0, y = 305.50..321.44`
                # over 1.600 um horizontal Metal4 `PIN VDD` (`y=309.64..311.24`) and `PIN VSS` (`y=316.64..318.24`)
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
        "upstream_pr": UPSTREAM_PR,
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
    ctrl_lef = ctrl_dir / "lef" / "efuse_otp_ctrl.lef"
    stage_ctrl_gds_and_lef(
        args.upstream_dir / "layout/variant-8x8/efuse_otp_ctrl.gds",
        (args.upstream_dir / "layout/variant-8x8/macro/efuse_otp_ctrl.lef").read_text(encoding="utf-8"),
        ctrl_gds,
        ctrl_lef,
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
        "upstream_pr": UPSTREAM_PR,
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
