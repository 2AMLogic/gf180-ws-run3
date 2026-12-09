#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P4 `gf180-efuse-otp` (`variant-2x2`) hard macro views under `ip/`.

Source repository: https://github.com/2AMLogic/gf180-efuse-otp
Pinned commit:     5f674e02f81078c5f20fbd7d010132b0d686131c

Produces deterministic macro packages for LibreLane (`chip_top`), cocotb, and LVS:
  - `ip/efuse_otp_ctrl/{gds,lef,lib,spice,vh,provenance.json}`  (`121.430 x 121.430 um`)
  - `ip/efuse_otp_array/{gds,lef,lib,spice,vh,provenance.json}` (`290.310 x 163.840 um`,
    normalized from upstream `(-20.890, -122.000) .. (269.420, 41.840)` by `(+20.890, +122.000)`)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of every upstream `5f674e02` input file.
  2. Prefixes all non-top GDS subcells (`efuse_otp_ctrl__*`, `efuse_otp_array__*`)
     so `density_fill`, `VIA_*`, and stdcell definitions never collide during
     `chip_top` KLayout stream-out.
  3. Removes the 5 internal probe labels (`bl[0]`, `bl[1]`, `wl[0]`, `wl[1]`, `sbl`)
     from `efuse_otp_array` top `Metal1.label` (`34/10`), leaving the exact 11
     external ports matching Verilog, LEF, Liberty, and SPICE.
  4. Keeps `COMP_dummy` (`22/4`), `Poly2_dummy` (`30/4`), and `Metal1_dummy` (`34/4`)
     untouched while clearing `Metal2_dummy..Metal5_dummy` (`36/4..81/4`) within
     `3.0 um` of exposed LEF pin ports / escape corridors and `2.5 um` of the macro
     perimeter, and covers all remaining interior area with LEF `OBS` so OpenROAD
     routing never violates `DM.*` (`2.0 um` dummy-to-active metal spacing) or `EF.*`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-efuse-otp"
UPSTREAM_COMMIT = "5f674e02f81078c5f20fbd7d010132b0d686131c"

UPSTREAM_SHA256 = {
    "efuse_otp_array.gds": "cfabe285be87e47dbdb807a680875db64bf3b16b1a899412e1239555ee1eac1c",
    "efuse_otp_array.spice": "0e8ce7a253e73dd7fd6afe5c1cd83764272a4461f6d99807cf5186e84d0ba8ee",
    "efuse_otp_ctrl.gds": "a704dc6907d47cff9a7a8404b19071eebee81a0ee7431a51b1f70a06ea926b2d",
    "efuse_otp_ctrl.def": "b4b4af5120bf06cd7724f386f70b1e5af1f2bf58e2754ddd953b64d1a745ccd0",
    "efuse_otp_ctrl.asbuilt.v": "ee9c3ac5b7660b35c9c037c479b77302e8fd14ec6547c6b5c917b460b722e225",
    "efuse_otp_ctrl.v": "812f696e79b2e7585f59575ebf8dc7e771460fddbe73421f655804d67caac58e",
}

ARRAY_WEST_MARGIN_UM = 3.920  # 7 * 0.560 um M4 track pitch -> clean West VSS PDN lane (x=0..2.65)
ARRAY_SHIFT_DBU = (20890 + round(ARRAY_WEST_MARGIN_UM * 1000), 122000)  # (+24.810 um, +122.000 um) -> (0, 0) .. (294.230, 163.840)
ARRAY_SIZE_UM = (290.310 + ARRAY_WEST_MARGIN_UM, 163.840)
CTRL_SIZE_UM = (121.430, 121.430)

METAL_LAYERS = {
    "Metal1": (34, 0, 34, 4),
    "Metal2": (36, 0, 36, 4),
    "Metal3": (42, 0, 42, 4),
    "Metal4": (46, 0, 46, 4),
    "Metal5": (81, 0, 81, 4),
}

ARRAY_EXTERNAL_LABELS = {
    "row_sel[0]",
    "row_sel[1]",
    "col_sel[0]",
    "col_sel[1]",
    "prog_strobe",
    "sense_en",
    "clk",
    "sense_out",
    "vdd33",
    "vprog",
    "vss",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_inputs(raw_dir: Path) -> dict[str, bytes]:
    loaded: dict[str, bytes] = {}
    for name, expected in UPSTREAM_SHA256.items():
        path = raw_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"Missing upstream artifact: {path}")
        data = path.read_bytes()
        actual = sha256_bytes(data)
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch on {name}: expected {expected}, got {actual}")
        loaded[name] = data
    return loaded


def dbox(x0: float, y0: float, x1: float, y1: float, dbu: float = 0.001) -> db.Box:
    return db.Box(
        round(x0 / dbu),
        round(y0 / dbu),
        round(x1 / dbu),
        round(y1 / dbu),
    )


def region_to_lef_rects(reg: db.Region, layer_name: str, dbu: float = 0.001, indent: str = "      ") -> list[str]:
    if reg.is_empty():
        return []
    lines = [f"{indent}LAYER {layer_name} ;"]
    rects: list[tuple[int, int, int, int]] = []
    # Decompose arbitrary rectilinear Manhattan polygons into non-overlapping rectangles
    for poly in reg.merged().each():
        for trap in poly.decompose_trapezoids():
            b = trap.bbox()
            rects.append((b.left, b.bottom, b.right, b.top))
    for x0, y0, x1, y1 in sorted(set(rects)):
        if x1 > x0 and y1 > y0:
            lines.append(
                f"{indent}  RECT {x0 * dbu:.3f} {y0 * dbu:.3f} {x1 * dbu:.3f} {y1 * dbu:.3f} ;"
            )
    return lines


def prefix_subcells(ly: db.Layout, top: db.Cell, prefix: str) -> None:
    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith(f"{prefix}__"):
            cell.name = f"{prefix}__{cell.name}"


def prune_dummy_metal(
    ly: db.Layout,
    top: db.Cell,
    fill_cell_name: str,
    keepout_by_layer: dict[str, db.Region],
    macro_box: db.Box,
    perimeter_um: float = 2.5,
) -> None:
    fill_cell = ly.cell(fill_cell_name)
    if fill_cell is None:
        raise RuntimeError(f"Missing fill cell {fill_cell_name}")
    # Find transform of fill_cell inside top
    fill_insts = [inst for inst in top.each_inst() if inst.cell_index == fill_cell.cell_index()]
    if len(fill_insts) != 1:
        raise RuntimeError(f"Expected 1 {fill_cell_name} instance, found {len(fill_insts)}")
    to_fill = fill_insts[0].trans.inverted()

    perim_dbu = round(perimeter_um / ly.dbu)
    inner = db.Box(
        macro_box.left + perim_dbu,
        macro_box.bottom + perim_dbu,
        macro_box.right - perim_dbu,
        macro_box.top - perim_dbu,
    )
    perim_ring = db.Region(macro_box) - db.Region(inner)

    # Keep COMP_dummy (22/4), Poly2_dummy (30/4), and Metal1_dummy (34/4) untouched;
    # prune Metal2_dummy..Metal5_dummy (36/4..81/4) where routes or perimeter require DM.* clearance.
    for mname in ("Metal2", "Metal3", "Metal4", "Metal5"):
        _, _, dl, dd = METAL_LAYERS[mname]
        li = ly.find_layer(dl, dd)
        if li is None or li < 0:
            continue
        keepout = (perim_ring + keepout_by_layer.get(mname, db.Region())).merged()
        keepout_local = keepout.transformed(to_fill)
        existing = db.Region(fill_cell.shapes(li))
        retained = existing.not_interacting(keepout_local)
        fill_cell.shapes(li).clear()
        fill_cell.shapes(li).insert(retained)


def asbuilt_verilog_to_spice(asbuilt_v: str, pdk_spice_path: Path) -> str:
    """Translate Yosys/OpenROAD gate-level `efuse_otp_ctrl.asbuilt.v` into LVS SPICE."""
    pdk_text = pdk_spice_path.read_text(encoding="utf-8")
    cell_ports: dict[str, list[str]] = {}
    for m in re.finditer(r"^\.subckt\s+(gf180mcu_fd_sc_mcu7t5v0__\S+)\s+([^\n]+)", pdk_text, flags=re.MULTILINE | re.IGNORECASE):
        cell_ports[m.group(1)] = m.group(2).split()

    out = [
        "* SPDX-License-Identifier: Apache-2.0",
        f"* Derived from {UPSTREAM_REPO}@{UPSTREAM_COMMIT} layout/variant-2x2/efuse_otp_ctrl.asbuilt.v",
        ".subckt efuse_otp_ctrl VDD VSS busy clk dout prog_en prog_strobe rd_en rst sense_en sense_in addr[1] addr[0] col_sel[1] col_sel[0] row_sel[1] row_sel[0]",
    ]
    inst_re = re.compile(
        r"^\s*(gf180mcu_fd_sc_mcu7t5v0__\w+)\s+(\S+)\s*\((.*?)\)\s*;",
        flags=re.MULTILINE | re.DOTALL,
    )
    count = 0
    for m in inst_re.finditer(asbuilt_v):
        cell, inst_name, body = m.group(1), m.group(2).lstrip("\\"), m.group(3)
        if cell not in cell_ports:
            raise KeyError(f"Standard cell {cell} not found in {pdk_spice_path}")
        conns: dict[str, str] = {}
        for pm in re.finditer(r"\.(\w+)\s*\(\s*([^)]+?)\s*\)", body):
            conns[pm.group(1)] = pm.group(2).lstrip("\\")
        # Standard-cell power/well pins default to VDD / VSS
        conns.setdefault("VDD", "VDD")
        conns.setdefault("VNW", "VDD")
        conns.setdefault("VSS", "VSS")
        conns.setdefault("VPW", "VSS")
        ordered_nets = [conns.get(p, f"_nc_{count}_{p}") for p in cell_ports[cell]]
        out.append(f"X{inst_name} {' '.join(ordered_nets)} {cell}")
        count += 1
    if count == 0:
        raise RuntimeError("Parsed 0 standard-cell instances from efuse_otp_ctrl.asbuilt.v")
    out.append(".ends efuse_otp_ctrl")
    out.append("")
    return "\n".join(out)


def stage_ctrl(raw_dir: Path, pdk_root: Path, openroad_bin: Path) -> dict[str, str]:
    ctrl_dir = REPO_ROOT / "ip" / "efuse_otp_ctrl"
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (ctrl_dir / sub).mkdir(parents=True, exist_ok=True)

    # 1. Run OpenROAD on efuse_otp_ctrl.def to extract exact abstract LEF + Liberty model
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copy2(raw_dir / "efuse_otp_ctrl.def", work / "efuse_otp_ctrl.def")
        pdk_ref = pdk_root / "gf180mcuD" / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0"
        tcl = f"""
read_lef "{pdk_ref}/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef"
read_lef "{pdk_ref}/lef/gf180mcu_fd_sc_mcu7t5v0.lef"
read_liberty "{pdk_ref}/lib/gf180mcu_fd_sc_mcu7t5v0__tt_025C_5v00.lib"
read_def "{work}/efuse_otp_ctrl.def"
create_clock -name clk -period 40.0 [get_ports clk]
write_abstract_lef "{work}/raw_ctrl.lef"
write_timing_model "{work}/efuse_otp_ctrl.lib"
"""
        env = dict(**__import__("os").environ, PDK_ROOT=str(pdk_root))
        subprocess.run(
            [str(openroad_bin), "-exit"],
            input=tcl,
            text=True,
            env=env,
            check=True,
            capture_output=True,
        )
        raw_lef = (work / "raw_ctrl.lef").read_text(encoding="utf-8")
        lib_text = (work / "efuse_otp_ctrl.lib").read_text(encoding="utf-8")

    # 2. Load GDS, prefix subcells, prune dummy metal around pins & perimeter, and build tight OBS
    ly = db.Layout()
    ly.read(str(raw_dir / "efuse_otp_ctrl.gds"))
    top = ly.top_cell()
    prefix_subcells(ly, top, "efuse_otp_ctrl")
    macro_box = dbox(0.0, 0.0, *CTRL_SIZE_UM, dbu=ly.dbu)

    # Parse exact pin boxes from raw_lef
    pin_blocks = re.findall(r"(  PIN (\S+)\n.*?  END \2)", raw_lef, flags=re.DOTALL)
    m2_pins = db.Region()
    m4_pins = db.Region()
    m5_pins = db.Region()
    cleaned_pins: list[str] = []
    # Expose efuse_otp_ctrl's internal vertical Metal4 VDD/VSS stripes inside the two
    # Metal5-free horizontal bands (y=15.38..53.00 and y=60.12..97.80) so stock
    # stdcell_grid horizontal Metal5 straps drop Via4 arrays onto both VDD and VSS!
    extra_ctrl_m4_ports = {
        "VDD": [
            (35.280, 15.380, 39.760, 53.000),
            (80.080, 15.380, 84.560, 53.000),
            (35.280, 60.120, 39.760, 97.800),
            (80.080, 60.120, 84.560, 97.800),
        ],
        "VSS": [
            (30.240, 15.380, 34.720, 53.000),
            (75.040, 15.380, 79.520, 53.000),
            (30.240, 60.120, 34.720, 97.800),
            (75.040, 60.120, 79.520, 97.800),
        ],
    }
    for block_text, pname in pin_blocks:
        lines = block_text.splitlines()
        if "DIRECTION INPUT" in block_text and "USE SIGNAL" in block_text:
            idx = next(i for i, l in enumerate(lines) if "USE SIGNAL" in l)
            lines.insert(idx + 1, "    ANTENNAGATEAREA 0.600000 ;")
        elif "DIRECTION OUTPUT" in block_text and "USE SIGNAL" in block_text:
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

    # Open horizontal Metal5 PDN corridors across y=15.38..53.00 and y=60.12..97.80
    # (zero internal Metal5 exists in either band!)
    m5_pdn_bands = db.Region()
    m5_pdn_bands.insert(dbox(0.000, 15.380, CTRL_SIZE_UM[0], 53.000, dbu=ly.dbu))
    m5_pdn_bands.insert(dbox(0.000, 60.120, CTRL_SIZE_UM[0], 97.800, dbu=ly.dbu))

    keepout = {
        "Metal2": m2_pins.sized(round(3.0 / ly.dbu)),
        "Metal3": (m2_pins.sized(round(3.0 / ly.dbu)) + m4_pins.sized(round(3.0 / ly.dbu))).merged(),
        "Metal4": (m2_pins.sized(round(3.0 / ly.dbu)) + m4_pins.sized(round(3.0 / ly.dbu)) + m5_pdn_bands.sized(round(3.0 / ly.dbu))).merged(),
        "Metal5": (m5_pins.sized(round(3.0 / ly.dbu)) + m5_pdn_bands.sized(round(3.0 / ly.dbu))).merged(),
    }
    prune_dummy_metal(ly, top, "efuse_otp_ctrl__density_fill", keepout, macro_box, perimeter_um=2.5)

    # Insert PR boundary (0/0) matching (0,0)..(121.430,121.430)
    top.shapes(ly.layer(0, 0)).insert(macro_box)
    gds_out = ctrl_dir / "gds" / "efuse_otp_ctrl.gds"
    ly.write(str(gds_out))

    # Build OBS covering entire interior except pin ports & horizontal Metal5 PDN bands
    full = db.Region(macro_box)
    obs_regions = {
        "Metal1": full,
        "Metal2": (full - m2_pins).merged(),
        "Metal3": full,
        "Metal4": (full - m4_pins).merged(),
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

    lef_out = ctrl_dir / "lef" / "efuse_otp_ctrl.lef"
    lef_out.write_text("\n".join(lef_lines), encoding="utf-8")

    lib_out = ctrl_dir / "lib" / "efuse_otp_ctrl.lib"
    lib_out.write_text(lib_text, encoding="utf-8")

    vh_stub = """// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module efuse_otp_ctrl (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    input  wire       clk,
    input  wire       rst,
    input  wire [1:0] addr,
    input  wire       prog_en,
    input  wire       rd_en,
    input  wire       sense_in,
    output wire       prog_strobe,
    output wire [1:0] row_sel,
    output wire [1:0] col_sel,
    output wire       sense_en,
    output wire       dout,
    output wire       busy
);
endmodule
"""
    vh_out = ctrl_dir / "vh" / "efuse_otp_ctrl.v"
    vh_out.write_text(vh_stub, encoding="utf-8")

    # Behavioral 2x2 RTL model matching exact synthesized ROWS=2, COLS=2, AW=2 parameters
    behav_src = (raw_dir / "efuse_otp_ctrl.v").read_text(encoding="utf-8")
    behav_src = (
        "// SPDX-License-Identifier: Apache-2.0\n"
        f"// Upstream: {UPSTREAM_REPO}@{UPSTREAM_COMMIT} rtl/efuse_otp_ctrl.v (ROWS=2, COLS=2, AW=2)\n"
        + behav_src.replace("parameter ROWS          = 32,", "parameter ROWS          = 2,")
        .replace("parameter COLS          = 8,", "parameter COLS          = 2,")
        .replace("parameter AW            = 8,", "parameter AW            = 2,")
    )
    behav_out = ctrl_dir / "vh" / "efuse_otp_ctrl_behav.v"
    behav_out.write_text(behav_src, encoding="utf-8")

    pdk_spice = pdk_root / "gf180mcuD" / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0" / "spice" / "gf180mcu_fd_sc_mcu7t5v0.spice"
    spice_text = asbuilt_verilog_to_spice(
        (raw_dir / "efuse_otp_ctrl.asbuilt.v").read_text(encoding="utf-8"),
        pdk_spice,
    )
    spice_out = ctrl_dir / "spice" / "efuse_otp_ctrl.spice"
    spice_out.write_text(spice_text, encoding="utf-8")

    outputs = {
        p.relative_to(ctrl_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (gds_out, lef_out, lib_out, vh_out, behav_out, spice_out)
    }
    prov = {
        "macro": "efuse_otp_ctrl",
        "variant": "variant-2x2",
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": UPSTREAM_COMMIT,
        "upstream_inputs": {
            "layout/variant-2x2/efuse_otp_ctrl.gds": UPSTREAM_SHA256["efuse_otp_ctrl.gds"],
            "layout/variant-2x2/efuse_otp_ctrl.def": UPSTREAM_SHA256["efuse_otp_ctrl.def"],
            "layout/variant-2x2/efuse_otp_ctrl.asbuilt.v": UPSTREAM_SHA256["efuse_otp_ctrl.asbuilt.v"],
            "rtl/efuse_otp_ctrl.v": UPSTREAM_SHA256["efuse_otp_ctrl.v"],
        },
        "size_um": list(CTRL_SIZE_UM),
        "origin_shift_um": [0.0, 0.0],
        "generated_outputs_sha256": outputs,
    }
    (ctrl_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    return outputs


def stage_array(raw_dir: Path) -> dict[str, str]:
    arr_dir = REPO_ROOT / "ip" / "efuse_otp_array"
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (arr_dir / sub).mkdir(parents=True, exist_ok=True)

    ly = db.Layout()
    ly.read(str(raw_dir / "efuse_otp_array.gds"))
    top = ly.top_cell()

    # 1. Translate (-20.890, -122.000) -> (3.920, 0.000) so x=0..3.920 is a dedicated West VSS PDN lane
    dx = ARRAY_WEST_MARGIN_UM
    top.transform(db.Trans(*ARRAY_SHIFT_DBU))
    bbox = top.dbbox()
    if (round(bbox.left, 3), round(bbox.bottom, 3), round(bbox.right, 3), round(bbox.top, 3)) != (
        dx,
        0.0,
        ARRAY_SIZE_UM[0],
        ARRAY_SIZE_UM[1],
    ):
        raise RuntimeError(f"Unexpected shifted bbox for efuse_otp_array: {bbox}")

    # 2. Remove the 5 internal probe texts on 34/10 so LVS ports match the 11 external pins
    li_lbl = ly.find_layer(34, 10)
    kept_labels: set[str] = set()
    for shape in list(top.shapes(li_lbl).each()):
        if shape.is_text():
            if shape.text.string in ARRAY_EXTERNAL_LABELS:
                kept_labels.add(shape.text.string)
            else:
                top.shapes(li_lbl).erase(shape)
    if kept_labels != ARRAY_EXTERNAL_LABELS:
        raise RuntimeError(f"Expected 11 external labels, found {sorted(kept_labels)}")

    # 3. Prefix subcells so `density_fill` and leaf devices never collide during stream-out
    prefix_subcells(ly, top, "efuse_otp_array")
    macro_box = dbox(0.0, 0.0, *ARRAY_SIZE_UM, dbu=ly.dbu)

    # Helper to count flat extracted M1..M5 electrical nets before & after adding perimeter lead-outs
    def count_metal_nets() -> int:
        flat_ly = ly.dup()
        flat_top = flat_ly.cell(top.name)
        flat_top.flatten(True)
        l2n = db.LayoutToNetlist(db.RecursiveShapeIterator(flat_ly, flat_top, []))
        m1 = l2n.make_layer(flat_ly.layer(34, 0), "M1")
        v1 = l2n.make_layer(flat_ly.layer(35, 0), "V1")
        m2 = l2n.make_layer(flat_ly.layer(36, 0), "M2")
        v2 = l2n.make_layer(flat_ly.layer(38, 0), "V2")
        m3 = l2n.make_layer(flat_ly.layer(42, 0), "M3")
        v3 = l2n.make_layer(flat_ly.layer(40, 0), "V3")
        m4 = l2n.make_layer(flat_ly.layer(46, 0), "M4")
        v4 = l2n.make_layer(flat_ly.layer(41, 0), "V4")
        m5 = l2n.make_layer(flat_ly.layer(81, 0), "M5")
        for m_lyr in (m1, m2, m3, m4, m5):
            l2n.connect(m_lyr, m_lyr)
        for lo, vi, hi in ((m1, v1, m2), (m2, v2, m3), (m3, v3, m4), (m4, v4, m5)):
            l2n.connect(lo, vi)
            l2n.connect(vi, hi)
        l2n.extract_netlist()
        top_cir = l2n.netlist().circuit_by_name(flat_top.name)
        return len(list(top_cir.each_net()))

    nets_before = count_metal_nets()

    # 4. Route clean, DRC-legal perimeter lead-outs inside `efuse_otp_array` top cell so every
    #    signal pin lands directly on the macro boundary (West Metal3, North Metal4, East Metal5)
    #    and 100% of the macro interior stays protected by solid LEF OBS!
    li_m3 = ly.layer(42, 0)
    li_v3 = ly.layer(40, 0)
    li_m4 = ly.layer(46, 0)
    li_v4 = ly.layer(41, 0)
    li_m5 = ly.layer(81, 0)

    def add_rect(li: int, x0: float, y0: float, x1: float, y1: float) -> None:
        top.shapes(li).insert(dbox(x0, y0, x1, y1, dbu=ly.dbu))

    def add_via3_pad(cx: float, cy: float) -> None:
        # 0.26 x 0.26 Via3 cut (1x2 vertical pair, 0.36 spacing) matching existing 0.30 um M3 wire (>=0.02 lateral, >=0.20 end-of-line enc)
        add_rect(li_m3, cx - 0.150, cy - 0.640, cx + 0.150, cy + 0.640)
        add_rect(li_m4, cx - 0.560, cy - 0.640, cx + 0.560, cy + 0.640)
        add_rect(li_v3, cx - 0.130, cy - 0.440, cx + 0.130, cy - 0.180)
        add_rect(li_v3, cx - 0.130, cy + 0.180, cx + 0.130, cy + 0.440)

    def add_via4_pad(cx: float, cy: float) -> None:
        # 0.26 x 0.26 Via4 cut (1x2 vertical pair, 0.36 spacing) with >=0.30 um M4/M5 enclosure
        add_rect(li_m4, cx - 0.560, cy - 0.740, cx + 0.560, cy + 0.740)
        add_rect(li_m5, cx - 0.560, cy - 0.740, cx + 0.560, cy + 0.740)
        add_rect(li_v4, cx - 0.130, cy - 0.440, cx + 0.130, cy - 0.180)
        add_rect(li_v4, cx - 0.130, cy + 0.180, cx + 0.130, cy + 0.440)

    def route_north_m4_from_m3(tap_x: float, tap_y: float, north_cx: float) -> None:
        add_via3_pad(tap_x, tap_y)
        if abs(north_cx - tap_x) > 0.01:
            xlo, xhi = min(tap_x, north_cx) - 0.560, max(tap_x, north_cx) + 0.560
            add_rect(li_m4, xlo, tap_y - 0.560, xhi, tap_y + 0.560)
        add_via4_pad(north_cx, tap_y)
        # Transition from M5 back to M4 at y=151.0 so y=155.8..161.7 stays 100% clear for M5 VSS PDN strap
        add_rect(li_m5, north_cx - 0.560, tap_y - 0.740, north_cx + 0.560, 151.740)
        add_via4_pad(north_cx, 151.000)
        add_rect(li_m4, north_cx - 0.560, 150.260, north_cx + 0.560, 163.840)

    def route_north_m4_from_m4(north_cx: float, tap_y: float) -> None:
        add_via4_pad(north_cx, tap_y)
        add_rect(li_m5, north_cx - 0.560, tap_y - 0.740, north_cx + 0.560, 151.740)
        add_via4_pad(north_cx, 151.000)
        add_rect(li_m4, north_cx - 0.560, 150.260, north_cx + 0.560, 163.840)

    # West Metal3 horizontal lead-outs for row_sel[0] and row_sel[1]
    add_rect(li_m3, 0.000, 130.620, dx + 3.880, 131.460)
    add_rect(li_m3, 0.000, 151.900, dx + 3.880, 152.740)

    # North Metal4 vertical lead-outs for col_sel[1], clk, prog_strobe, sense_en, sense_out, col_sel[0]
    route_north_m4_from_m3(tap_x=dx + 57.200, tap_y=100.500, north_cx=dx + 57.120)
    route_north_m4_from_m3(tap_x=dx + 97.090, tap_y=68.500, north_cx=dx + 97.440)
    route_north_m4_from_m4(north_cx=dx + 105.280, tap_y=107.000)
    route_north_m4_from_m4(north_cx=dx + 113.120, tap_y=104.000)
    route_north_m4_from_m3(tap_x=dx + 159.100, tap_y=68.500, north_cx=dx + 147.840)
    route_north_m4_from_m3(tap_x=dx + 192.910, tap_y=100.500, north_cx=dx + 193.200)

    # East Metal5 horizontal HV lead-out for vprog (under M5 vdd33 on M4, then Via4 to M5)
    add_rect(li_m4, dx + 220.000, 16.450, ARRAY_SIZE_UM[0], 20.450)
    add_rect(li_m5, ARRAY_SIZE_UM[0] - 8.000, 16.450, ARRAY_SIZE_UM[0], 20.450)
    for vx in (283.600, 284.600, 285.600, 286.600, 287.600, 288.600):
        for vy in (17.250, 18.250, 19.250):
            add_rect(li_v4, dx + vx, vy, dx + vx + 0.260, vy + 0.260)

    # Top-left Metal5 vss bar at y=161.40..163.80 connecting x=0..3.00 clean West VSS PDN lane
    # directly into the 10 um-wide M5 vss trunk (x=dx+44.89..dx+54.89, y=32..163.80)
    add_rect(li_m5, dx + 44.890, 157.500, dx + 54.890, 163.800)
    add_rect(li_m5, 0.000, 161.400, dx + 54.890, 163.800)
    add_rect(li_m5, dx + 180.600, 157.500, dx + 190.600, 163.800)

    # Widen vdd33 M4 vertically to 5.30 um at x=dx..dx+9.10 (existing upstream Via4 cuts sit in x=dx..dx+2.00,
    # so PIN vdd33 is placed on pristine M4 x=dx+2.60..dx+9.00 with zero Via4 overlap!)
    add_rect(li_m4, dx + 0.000, 0.000, dx + 9.100, 5.300)

    nets_after = count_metal_nets()
    if nets_after != nets_before:
        raise RuntimeError(
            f"Perimeter lead-outs changed extracted net count ({nets_before} -> {nets_after})!"
        )

    # 5. Exact perimeter PIN rectangles (track-centered when placed at [2206.12, 2101.40])
    pins_spec = [
        ("vdd33", "INOUT", "POWER", None, [
            ("Metal4", (dx + 2.600, 0.050, dx + 9.000, 5.250)),
        ]),
        ("vss", "INOUT", "GROUND", None, [
            ("Metal5", (0.050, 161.450, dx + 54.800, 163.750)),
        ]),
        ("vprog", "INOUT", "SIGNAL", ("ANTENNADIFFAREA", 54.000000), [
            ("Metal5", (ARRAY_SIZE_UM[0] - 8.000, 16.450, ARRAY_SIZE_UM[0], 20.450)),
        ]),
        ("row_sel[0]", "INPUT", "SIGNAL", ("ANTENNAGATEAREA", 0.420000), [
            ("Metal3", (0.000, 130.620, dx + 3.880, 131.460)),
        ]),
        ("row_sel[1]", "INPUT", "SIGNAL", ("ANTENNAGATEAREA", 0.420000), [
            ("Metal3", (0.000, 151.900, dx + 3.880, 152.740)),
        ]),
        ("col_sel[1]", "INPUT", "SIGNAL", ("ANTENNAGATEAREA", 1.120000), [
            ("Metal4", (dx + 56.560, 162.550, dx + 57.680, 163.840)),
        ]),
        ("col_sel[0]", "INPUT", "SIGNAL", ("ANTENNAGATEAREA", 1.120000), [
            ("Metal4", (dx + 192.640, 162.550, dx + 193.760, 163.840)),
        ]),
        ("prog_strobe", "INPUT", "SIGNAL", ("ANTENNAGATEAREA", 1.120000), [
            ("Metal4", (dx + 104.720, 162.550, dx + 105.840, 163.840)),
        ]),
        ("sense_en", "INPUT", "SIGNAL", ("ANTENNAGATEAREA", 0.840000), [
            ("Metal4", (dx + 112.560, 162.550, dx + 113.680, 163.840)),
        ]),
        ("clk", "INPUT", "SIGNAL", ("ANTENNAGATEAREA", 0.840000), [
            ("Metal4", (dx + 96.880, 162.550, dx + 98.000, 163.840)),
        ]),
        ("sense_out", "OUTPUT", "SIGNAL", ("ANTENNADIFFAREA", 0.720000), [
            ("Metal4", (dx + 147.280, 162.550, dx + 148.400, 163.840)),
        ]),
    ]

    # Verify every declared PIN rectangle sits 100% inside actual active metal on that layer!
    active_metal = {
        mname: db.Region(top.begin_shapes_rec(ly.layer(al, ad))).merged()
        for mname, (al, ad, _, _) in METAL_LAYERS.items()
    }
    pin_regions = {mname: db.Region() for mname in METAL_LAYERS}
    for pname, _dir, _use, _ant, rects in pins_spec:
        for mname, coords in rects:
            bx = dbox(*coords, dbu=ly.dbu)
            if not (db.Region(bx) - active_metal[mname]).is_empty():
                raise RuntimeError(f"PIN {pname} rect {coords} on {mname} is not covered by active metal!")
            pin_regions[mname].insert(bx)

    # Full-width South Metal5 PDN window (y=0..5.80) for VDD + dedicated clean West Metal4 PDN
    # lane (x=0..3.00, y=6.50..163.84, >=0.92 um West of all upstream Metal4!) for VSS!
    m5_pdn_bands = db.Region()
    m5_pdn_bands.insert(dbox(0.000, 0.000, ARRAY_SIZE_UM[0], 5.800, dbu=ly.dbu))
    m4_pdn_windows = db.Region()
    m4_pdn_windows.insert(dbox(0.000, 6.500, 3.000, ARRAY_SIZE_UM[1], dbu=ly.dbu))
    open_m3 = pin_regions["Metal3"].merged()
    open_m4 = (pin_regions["Metal4"] + m4_pdn_windows).merged()
    open_m5 = (pin_regions["Metal5"] + m5_pdn_bands).merged()

    # Prune dummy metal within 3.0 um of all newly added active metal / open ports and 2.5 um of perimeter
    keepout = {
        "Metal2": active_metal["Metal3"].sized(round(2.5 / ly.dbu)),
        "Metal3": (active_metal["Metal3"] + active_metal["Metal4"]).sized(round(3.0 / ly.dbu)),
        "Metal4": (active_metal["Metal3"] + active_metal["Metal4"] + active_metal["Metal5"] + open_m5).sized(round(3.0 / ly.dbu)),
        "Metal5": (active_metal["Metal4"] + active_metal["Metal5"] + open_m5).sized(round(3.0 / ly.dbu)),
    }
    prune_dummy_metal(ly, top, "efuse_otp_array__density_fill", keepout, macro_box, perimeter_um=2.5)

    top.shapes(ly.layer(0, 0)).insert(macro_box)
    gds_out = arr_dir / "gds" / "efuse_otp_array.gds"
    ly.write(str(gds_out))

    # Build LEF with exact PIN blocks and tight OBS (= full bbox minus open regions)
    full = db.Region(macro_box)
    obs_regions = {
        "Metal1": full,
        "Metal2": full,
        "Metal3": (full - open_m3).merged(),
        "Metal4": (full - open_m4).merged(),
        "Metal5": (full - open_m5).merged(),
    }

    lef_lines = [
        "VERSION 5.7 ;",
        "  NOWIREEXTENSIONATPIN ON ;",
        '  DIVIDERCHAR "/" ;',
        '  BUSBITCHARS "[]" ;',
        "MACRO efuse_otp_array",
        "  CLASS BLOCK ;",
        "  FOREIGN efuse_otp_array 0.000 0.000 ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {ARRAY_SIZE_UM[0]:.3f} BY {ARRAY_SIZE_UM[1]:.3f} ;",
        "  SYMMETRY X Y R90 ;",
    ]
    for pname, direction, use, ant, rects in pins_spec:
        lef_lines.extend([
            f"  PIN {pname}",
            f"    DIRECTION {direction} ;",
            f"    USE {use} ;",
        ])
        if ant is not None:
            lef_lines.append(f"    {ant[0]} {ant[1]:.6f} ;")
        for mname, (x0, y0, x1, y1) in rects:
            lef_lines.extend([
                "    PORT",
                f"      LAYER {mname} ;",
                f"        RECT {x0:.3f} {y0:.3f} {x1:.3f} {y1:.3f} ;",
                "    END",
            ])
        lef_lines.append(f"  END {pname}")
    lef_lines.append("  OBS")
    for mname in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5"):
        lef_lines.extend(region_to_lef_rects(obs_regions[mname], mname, dbu=ly.dbu))
    lef_lines.extend(["  END", "END efuse_otp_array", "END LIBRARY", ""])

    lef_out = arr_dir / "lef" / "efuse_otp_array.lef"
    lef_out.write_text("\n".join(lef_lines), encoding="utf-8")

    # Liberty macro model for efuse_otp_array
    area_um2 = ARRAY_SIZE_UM[0] * ARRAY_SIZE_UM[1]
    lib_text = f"""/* SPDX-License-Identifier: Apache-2.0 */
library (efuse_otp_array) {{
  delay_model : table_lookup;
  time_unit : "1ns";
  voltage_unit : "1V";
  current_unit : "1mA";
  pulling_resistance_unit : "1kohm";
  capacitive_load_unit (1, pF);
  leakage_power_unit : "1pW";
  nom_process : 1.0;
  nom_temperature : 25.0;
  nom_voltage : 5.00;
  input_threshold_pct_rise : 50;
  input_threshold_pct_fall : 50;
  output_threshold_pct_rise : 50;
  output_threshold_pct_fall : 50;
  slew_lower_threshold_pct_rise : 30;
  slew_lower_threshold_pct_fall : 30;
  slew_upper_threshold_pct_rise : 70;
  slew_upper_threshold_pct_fall : 70;

  type (bus_2) {{
    base_type : array;
    data_type : bit;
    bit_width : 2;
    bit_from : 1;
    bit_to : 0;
  }}

  cell (efuse_otp_array) {{
    dont_touch : true;
    dont_use : true;
    area : {area_um2:.4f};

    pg_pin (vdd33) {{
      pg_type : primary_power;
      voltage_name : "VDD";
    }}
    pg_pin (vss) {{
      pg_type : primary_ground;
      voltage_name : "VSS";
    }}

    pin (vprog) {{
      direction : inout;
      capacitance : 0.0500;
    }}
    pin (clk) {{
      direction : input;
      clock : true;
      capacitance : 0.0100;
    }}
    pin (prog_strobe) {{
      direction : input;
      capacitance : 0.0150;
    }}
    pin (sense_en) {{
      direction : input;
      capacitance : 0.0150;
    }}
    bus (row_sel) {{
      bus_type : bus_2;
      direction : input;
      pin (row_sel[1]) {{ capacitance : 0.0080; }}
      pin (row_sel[0]) {{ capacitance : 0.0080; }}
    }}
    bus (col_sel) {{
      bus_type : bus_2;
      direction : input;
      pin (col_sel[1]) {{ capacitance : 0.0120; }}
      pin (col_sel[0]) {{ capacitance : 0.0120; }}
    }}
    pin (sense_out) {{
      direction : output;
      max_capacitance : 0.2000;
      timing () {{
        related_pin : "clk";
        timing_type : rising_edge;
        cell_rise (scalar) {{ values ("1.200"); }}
        rise_transition (scalar) {{ values ("0.350"); }}
        cell_fall (scalar) {{ values ("1.200"); }}
        fall_transition (scalar) {{ values ("0.350"); }}
      }}
    }}
  }}
}}
"""
    lib_out = arr_dir / "lib" / "efuse_otp_array.lib"
    lib_out.write_text(lib_text, encoding="utf-8")

    vh_stub = """// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module efuse_otp_array (
`ifdef USE_POWER_PINS
    inout  wire       vdd33,
    inout  wire       vss,
`endif
    inout  wire       vprog,
    input  wire       clk,
    input  wire       sense_en,
    input  wire       prog_strobe,
    input  wire [1:0] row_sel,
    input  wire [1:0] col_sel,
    output wire       sense_out
);
endmodule
"""
    vh_out = arr_dir / "vh" / "efuse_otp_array.v"
    vh_out.write_text(vh_stub, encoding="utf-8")

    behav_arr = """// SPDX-License-Identifier: Apache-2.0
// Behavioral 2x2 eFuse OTP array model for RTL simulation (`cocotb`).
// Models irreversible poly-fuse blow (`0 -> 1`) when `prog_strobe` is held high
// for >= 80 consecutive `clk` cycles with valid one-hot `row_sel` and `col_sel`,
// and clocked sense-amplifier readout (`sense_out`) when `sense_en` is high.
`default_nettype none

module efuse_otp_array (
`ifdef USE_POWER_PINS
    inout  wire       vdd33,
    inout  wire       vss,
`endif
    inout  wire       vprog,
    input  wire       clk,
    input  wire       sense_en,
    input  wire       prog_strobe,
    input  wire [1:0] row_sel,
    input  wire [1:0] col_sel,
    output reg        sense_out
);
    reg [3:0] blown = 4'b0000;
    integer   prog_cycles = 0;

    wire row_valid = (row_sel == 2'b01) || (row_sel == 2'b10);
    wire col_valid = (col_sel == 2'b01) || (col_sel == 2'b10);
    wire [1:0] bit_idx = {row_sel[1], col_sel[1]};

    always @(posedge clk) begin
        if (prog_strobe && row_valid && col_valid) begin
            prog_cycles <= prog_cycles + 1;
            if (prog_cycles + 1 >= 80) begin
                blown[bit_idx] <= 1'b1;
            end
        end else begin
            prog_cycles <= 0;
        end

        if (sense_en && row_valid && col_valid) begin
            sense_out <= blown[bit_idx];
        end else if (!sense_en) begin
            sense_out <= 1'b0;
        end
    end
endmodule

`default_nettype wire
"""
    behav_out = arr_dir / "vh" / "efuse_otp_array_behav.v"
    behav_out.write_text(behav_arr, encoding="utf-8")

    # Uncomment top-level `.subckt efuse_otp_array ... .ends` in upstream SPICE netlist
    raw_spice = (raw_dir / "efuse_otp_array.spice").read_text(encoding="utf-8")
    spice_fixed = (
        raw_spice.replace(
            "**.subckt efuse_otp_array\n*+ row_sel[1],row_sel[0] col_sel[1],col_sel[0] prog_strobe sense_en clk sense_out vdd33 vprog vss",
            ".subckt efuse_otp_array row_sel[1] row_sel[0] col_sel[1] col_sel[0] prog_strobe sense_en clk sense_out vdd33 vprog vss",
        )
        .replace("**.ends", ".ends efuse_otp_array")
    )
    if ".subckt efuse_otp_array " not in spice_fixed or ".ends efuse_otp_array" not in spice_fixed:
        raise RuntimeError("Failed to unwrap top-level .subckt efuse_otp_array in SPICE netlist")
    spice_out = arr_dir / "spice" / "efuse_otp_array.spice"
    spice_out.write_text(spice_fixed, encoding="utf-8")

    outputs = {
        p.relative_to(arr_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (gds_out, lef_out, lib_out, vh_out, behav_out, spice_out)
    }
    prov = {
        "macro": "efuse_otp_array",
        "variant": "variant-2x2",
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": UPSTREAM_COMMIT,
        "upstream_inputs": {
            "layout/variant-2x2/efuse_otp_array.gds": UPSTREAM_SHA256["efuse_otp_array.gds"],
            "design/variant-2x2/efuse_otp_array.spice": UPSTREAM_SHA256["efuse_otp_array.spice"],
        },
        "size_um": list(ARRAY_SIZE_UM),
        "origin_shift_um": [ARRAY_SHIFT_DBU[0] * 0.001, ARRAY_SHIFT_DBU[1] * 0.001],
        "removed_internal_probe_labels": ["bl[0]", "bl[1]", "wl[0]", "wl[1]", "sbl"],
        "generated_outputs_sha256": outputs,
    }
    (arr_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, required=True, help="Directory with pinned upstream 5f674e02 artifacts")
    parser.add_argument("--pdk-root", type=Path, default=Path.home() / ".ciel", help="GF180MCUD PDK root")
    parser.add_argument("--openroad", type=Path, default=Path.home() / ".local" / "bin" / "openroad", help="OpenROAD binary")
    args = parser.parse_args()

    verify_inputs(args.raw_dir)
    ctrl_hashes = stage_ctrl(args.raw_dir, args.pdk_root, args.openroad)
    arr_hashes = stage_array(args.raw_dir)
    print("Staged ip/efuse_otp_ctrl:", json.dumps(ctrl_hashes, indent=2))
    print("Staged ip/efuse_otp_array:", json.dumps(arr_hashes, indent=2))


if __name__ == "__main__":
    main()
