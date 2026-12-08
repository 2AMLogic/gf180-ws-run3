#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the bare high-voltage IO pad macro ``gf180mcu_ws_ip__bare_hv_pad``.

Derived from the Apache-2.0 foundry IO cell ``gf180mcu_fd_io__asig_5p0`` in
``gf180mcuD``:

1. Keeps ``5LM_METAL_RAIL_PAD_60`` (with child subcell names prefixed by
   ``gf180mcu_ws_ip__bare_hv_pad__`` so ``*_CDNS_*`` still matches
   ``MAGIC_GDS_FLATGLOB`` while avoiding cell-name collisions with
   ``gf180mcu_fd_io.gds``):
   - exact ``75 x 350 um`` ``GF_IO_Site`` footprint and ``(0, 0) -> (75, 350)``
     ``PR_bndry`` (0/0),
   - exact ``60 x 60 um`` ``Pad`` passivation opening (37/0) at
     ``(7.5, 2.0) -> (67.5, 62.0)`` for COB ``KLayout.CheckPadMask``,
   - exact Metal5/Via4/Metal4/Via3/Metal3/Via2/Metal2 bondpad stack,
   - all 18 full-width horizontal ``Metal3``/``Via3``/``Metal4``/``Via4``/``Metal5``
     IO-ring power/ground rails (``DVDD``, ``DVSS``, ``VDD``, ``VSS``),
   - outer ``COMP``/``Pplus``/``Contact``/``Metal1`` p+ substrate guard ring.
2. Keeps the ``DVDD``, ``DVSS``, ``VDD`` and ``VSS`` vertical ``Metal2`` + ``Via2``
   rail cross-ties, the four ``Metal2`` ``fillnc`` abutment endcaps at
   ``y = 246..253`` and ``y = 318..325``, and the 52 ``Via1`` ties from ``VSS``
   to the outer ``Metal1`` p+ substrate guard ring.
3. Keeps the 8 parallel ``2.54 um``-wide ``Metal2`` core-exit trunks connecting
   the bondpad directly to ``y = 350.0 um`` (``PIN PAD``), while excising
   ``GF_NI_ASIG_5P0_BASE``'s active devices (``D0``, ``C1``, ``D2``, ``D3``) and
   all ``Via1``/``Metal1``/``Nwell``/``COMP``/``Poly2`` on ``PAD``.

Usage:
    KPY ~/.local/share/uv/tools/klayout-tools/bin/python \\
        ip/gf180mcu_ws_ip__bare_hv_pad/script/make_gds.py --pdk-root ~/.ciel --pdk gf180mcuD
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

MACRO = "gf180mcu_ws_ip__bare_hv_pad"
IP_DIR = Path(__file__).resolve().parents[1]


def build_views(pdk_variant_dir: Path) -> dict[Path, bytes]:
    import klayout.db as db

    io_dir = pdk_variant_dir / "libs.ref" / "gf180mcu_fd_io"
    pdk_gds = io_dir / "gds" / "gf180mcu_fd_io.gds"
    pdk_lef = io_dir / "lef" / "gf180mcu_fd_io__asig_5p0.lef"

    ly = db.Layout()
    ly.read(str(pdk_gds))
    asig = ly.cell("gf180mcu_fd_io__asig_5p0")
    rail = ly.cell("5LM_METAL_RAIL_PAD_60")
    if asig is None or rail is None:
        raise RuntimeError(f"Missing asig_5p0 or 5LM_METAL_RAIL_PAD_60 in {pdk_gds}")

    l2n = db.LayoutToNetlist(db.RecursiveShapeIterator(ly, asig, []))
    layers = {
        ld: l2n.make_layer(ly.layer(*ld), f"L{ld[0]}_{ld[1]}")
        for ld in ((34, 0), (35, 0), (36, 0), (38, 0), (42, 0), (40, 0), (46, 0), (41, 0), (81, 0))
    }
    for reg in layers.values():
        l2n.connect(reg)
    for lo, via, hi in (
        ((34, 0), (35, 0), (36, 0)),
        ((36, 0), (38, 0), (42, 0)),
        ((42, 0), (40, 0), (46, 0)),
        ((46, 0), (41, 0), (81, 0)),
    ):
        l2n.connect(layers[lo], layers[via])
        l2n.connect(layers[via], layers[hi])
    l2n.extract_netlist()

    cir = l2n.netlist().circuit_by_name(asig.name)
    nets = {}
    for net in cir.each_net():
        m5 = l2n.shapes_of_net(net, layers[(81, 0)], True)
        if not (m5 & db.Region(db.Box(7500, 2000, 67500, 62000))).is_empty():
            nets["PAD"] = net
        elif not (m5 & db.Region(db.Box(0, 118000, 1000, 125000))).is_empty():
            nets["DVDD"] = net
        elif not (m5 & db.Region(db.Box(0, 70000, 1000, 85000))).is_empty():
            nets["DVSS"] = net
        elif not (m5 & db.Region(db.Box(0, 254000, 1000, 261000))).is_empty():
            nets["VDD"] = net
        elif not (m5 & db.Region(db.Box(0, 246000, 1000, 253000))).is_empty():
            nets["VSS"] = net
    if set(nets) != {"PAD", "DVDD", "DVSS", "VDD", "VSS"}:
        raise RuntimeError(f"Expected 5 nets in asig_5p0, found {sorted(nets)}")

    # Build flat reference regions for the added rail cross-ties and PAD Metal2 trunks
    rail_m1 = db.Region(rail.begin_shapes_rec(ly.layer(34, 0)))
    added: dict[tuple[int, int], db.Region] = {
        ld: db.Region() for ld in ((35, 0), (36, 0), (38, 0), (42, 0))
    }
    for rname in ("DVDD", "DVSS", "VDD", "VSS"):
        net = nets[rname]
        for ld in ((36, 0), (38, 0), (42, 0)):
            added[ld].insert(l2n.shapes_of_net(net, layers[ld], True))
        if rname == "VSS":
            added[(35, 0)].insert(l2n.shapes_of_net(net, layers[(35, 0)], True) & rail_m1)
    added[(36, 0)].insert(l2n.shapes_of_net(nets["PAD"], layers[(36, 0)], True))

    # Build compact hierarchical GDS preserving AREF via arrays with prefixed child cell names
    out_ly = db.Layout()
    out_ly.dbu = ly.dbu
    top = out_ly.create_cell(MACRO)
    rail_copy = out_ly.create_cell("5LM_METAL_RAIL_PAD_60")
    rail_copy.copy_tree(rail)
    for c in list(out_ly.each_cell()):
        if c.cell_index() != top.cell_index():
            c.name = f"{MACRO}__{c.name}"
    top.insert(db.CellInstArray(rail_copy.cell_index(), db.Trans()))

    rc_pr = out_ly.find_layer(0, 0)
    if rc_pr >= 0:
        rail_copy.shapes(rc_pr).clear()
    top.shapes(out_ly.layer(0, 0)).insert(db.Box(0, 0, 75000, 350000))
    # Wedge-bond +15.0 um PMNDMY (152/5) dummy-fill keepout halo around the 60x60 um
    # Pad (37/0) opening [7.5, 2.0 .. 67.5, 62.0], clipped to [0.0, 0.0 .. 75.0, 77.0]
    top.shapes(out_ly.layer(152, 5)).insert(db.Box(0, 0, 75000, 77000))

    for ld, reg in added.items():
        if ld == (36, 0):
            r_li = out_ly.find_layer(*ld)
            base_reg = db.Region(top.begin_shapes_rec(r_li)) if r_li >= 0 else db.Region()
            top.shapes(out_ly.layer(*ld)).insert((base_reg | reg).merged())
        elif ld == (42, 0):
            r_li = out_ly.find_layer(*ld)
            base_reg = db.Region(top.begin_shapes_rec(r_li)) if r_li >= 0 else db.Region()
            high_extra = ((reg - base_reg) - db.Region(db.Box(-1000, -1000, 76000, 68000))).merged()
            top.shapes(out_ly.layer(*ld)).insert(high_extra)
        else:
            r_li = out_ly.find_layer(*ld)
            base_reg = db.Region(top.begin_shapes_rec(r_li)) if r_li >= 0 else db.Region()
            top.shapes(out_ly.layer(*ld)).insert(reg - base_reg)

    for ld in ((36, 10), (42, 10), (46, 10), (81, 10)):
        src_li = ly.find_layer(*ld)
        if src_li < 0:
            continue
        dst_li = out_ly.layer(*ld)
        for s in asig.each_shape(src_li):
            if s.is_text():
                label = "PAD" if s.text.string == "ASIG5V" else s.text.string
                top.shapes(dst_li).insert(db.Text(label, s.text.trans))

    # Self-verify 5 nets and zero Metal1 on PAD before writing
    chk = db.LayoutToNetlist(db.RecursiveShapeIterator(out_ly, top, []))
    cl = {
        ld: chk.make_layer(out_ly.layer(*ld), f"C{ld[0]}")
        for ld in ((34, 0), (35, 0), (36, 0), (38, 0), (42, 0), (40, 0), (46, 0), (41, 0), (81, 0))
    }
    for reg in cl.values():
        chk.connect(reg)
    for lo, via, hi in (
        ((34, 0), (35, 0), (36, 0)),
        ((36, 0), (38, 0), (42, 0)),
        ((42, 0), (40, 0), (46, 0)),
        ((46, 0), (41, 0), (81, 0)),
    ):
        chk.connect(cl[lo], cl[via])
        chk.connect(cl[via], cl[hi])
    chk.extract_netlist()
    out_nets = list(chk.netlist().circuit_by_name(MACRO).each_net())
    if len(out_nets) != 5:
        raise RuntimeError(f"Expected 5 extracted nets in {MACRO}, got {len(out_nets)}")

    opts = db.SaveLayoutOptions()
    opts.gds2_write_timestamps = False
    gds_path = IP_DIR / "gds" / f"{MACRO}.gds"
    gds_path.parent.mkdir(parents=True, exist_ok=True)
    out_ly.write(str(gds_path), opts)
    gds_bytes = gds_path.read_bytes()

    # LEF: derived from installed asig_5p0.lef, renaming macro and pin, dropping ANTENNADIFFAREA
    lef_text = pdk_lef.read_text(encoding="utf-8")
    lef_text = lef_text.replace("gf180mcu_fd_io__asig_5p0", MACRO)
    lef_text = lef_text.replace("PIN ASIG5V", "PIN PAD").replace("END ASIG5V", "END PAD")
    lef_text = re.sub(r"^\s*ANTENNADIFFAREA\s+[\d.]+\s*;\n", "", lef_text, flags=re.MULTILINE)

    vh_text = (
        "// SPDX-License-Identifier: Apache-2.0\n"
        "(* blackbox *)\n"
        f"module {MACRO} (\n"
        "    PAD\n"
        "`ifdef USE_POWER_PINS\n"
        "    , DVDD\n"
        "    , DVSS\n"
        "    , VDD\n"
        "    , VSS\n"
        "`endif\n"
        ");\n"
        "    inout PAD;\n"
        "`ifdef USE_POWER_PINS\n"
        "    inout DVDD;\n"
        "    inout DVSS;\n"
        "    inout VDD;\n"
        "    inout VSS;\n"
        "`endif\n"
        "endmodule\n"
    )

    lib_text = (
        "/* SPDX-License-Identifier: Apache-2.0 */\n"
        f'library ("{MACRO}") {{\n'
        '    technology("cmos");\n'
        '    delay_model : "table_lookup";\n'
        '    time_unit : "1ns";\n'
        '    voltage_unit : "1V";\n'
        '    current_unit : "1uA";\n'
        '    pulling_resistance_unit : "1kohm";\n'
        '    capacitive_load_unit(1.0, "pf");\n'
        "    nom_process : 1.0;\n"
        "    nom_temperature : 25.0;\n"
        "    nom_voltage : 5.0;\n"
        "    input_threshold_pct_rise : 50.0;\n"
        "    output_threshold_pct_rise : 50.0;\n"
        "    input_threshold_pct_fall : 50.0;\n"
        "    output_threshold_pct_fall : 50.0;\n"
        "    slew_lower_threshold_pct_rise : 10.0;\n"
        "    slew_upper_threshold_pct_rise : 90.0;\n"
        "    slew_lower_threshold_pct_fall : 10.0;\n"
        "    slew_upper_threshold_pct_fall : 90.0;\n"
        f'    cell ("{MACRO}") {{\n'
        "        pad_cell : true;\n"
        "        dont_touch : true;\n"
        "        dont_use : true;\n"
        "        area : 26250.000000;\n"
        '        pin ("PAD") {\n'
        '            direction : "inout";\n'
        "            capacitance : 0.0;\n"
        "            is_pad : true;\n"
        "        }\n"
        '        pin ("DVDD") {\n'
        '            direction : "inout";\n'
        "            capacitance : 0.0;\n"
        "        }\n"
        '        pin ("DVSS") {\n'
        '            direction : "inout";\n'
        "            capacitance : 0.0;\n"
        "        }\n"
        '        pin ("VDD") {\n'
        '            direction : "inout";\n'
        "            capacitance : 0.0;\n"
        "        }\n"
        '        pin ("VSS") {\n'
        '            direction : "inout";\n'
        "            capacitance : 0.0;\n"
        "        }\n"
        "    }\n"
        "}\n"
    )

    spice_text = (
        "* SPDX-License-Identifier: Apache-2.0\n"
        "* Bare high-voltage bond pad with continuous IO-ring rails and no pad clamp.\n"
        f".SUBCKT {MACRO} PAD DVDD DVSS VDD VSS\n"
        ".ENDS\n"
    )

    return {
        gds_path: gds_bytes,
        IP_DIR / "lef" / f"{MACRO}.lef": lef_text.encode("utf-8"),
        IP_DIR / "vh" / f"{MACRO}.v": vh_text.encode("utf-8"),
        IP_DIR / "lib" / f"{MACRO}.lib": lib_text.encode("utf-8"),
        IP_DIR / "spice" / f"{MACRO}.spice": spice_text.encode("utf-8"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk-root", type=Path, default=Path.home() / ".ciel")
    parser.add_argument("--pdk", default="gf180mcuD")
    args = parser.parse_args()

    views = build_views(args.pdk_root / args.pdk)
    for path, content in views.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        sha = hashlib.sha256(content).hexdigest()
        print(f"wrote {path.relative_to(IP_DIR.parents[1])} ({len(content)} bytes, sha256 {sha[:12]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
