#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the VPP high-voltage IO pad macro ``gf180mcu_ws_ip__vpp_hv_pad_dw2ps``.

Derived from ``gf180mcu_ws_ip__bare_hv_pad`` (itself derived from the Apache-2.0
foundry IO cell ``gf180mcu_fd_io__asig_5p0`` in ``gf180mcuD``) for issue #14:

1. Preserves the exact ``75 x 350 um`` ``GF_IO_Site`` footprint, ``60 x 60 um``
   ``Pad`` (37/0) COB opening at ``(7.5, 2.0) -> (67.5, 62.0)``, 18 full-width
   horizontal IO-ring rails (``DVDD``, ``DVSS``, ``VDD``, ``VSS``), ``fillnc``
   ``Metal2`` abutment endcaps, outer ``VSS``-tied p+ substrate guard ring, and
   8 parallel ``2.54 um``-wide ``Metal2`` ``PAD`` core-exit trunks — with all
   child subcell names prefixed by ``gf180mcu_ws_ip__vpp_hv_pad_dw2ps__``.
2. Places one foundry-DRC/LVS-compliant ``diode_dw2ps_06v0`` deep n-well /
   p-substrate negative-polarity junction (``32.0 x 32.0 um`` ``DNWELL`` at
   ``(21.5, 150.0) -> (53.5, 182.0)``, ``AREA = 1024 um^2``, ``PJ = 128 um`` —
   the exact ``1024 um^2 / 128 um`` junction proven compatible across all 45
   corners in ``2AMLogic/gf180-antifuse#797`` PR #805):
   - Cathode (``N``): ``DNWELL`` (12/0) + ``WELL_DIODE_MK`` (153/51) enclosed by
     ``Dualgate`` (55/0) by ``1.0 um``, contacted by four vertical ``NCOMP``
     (``COMP`` 22/0 + ``Nplus`` 32/0) + ``Contact`` (33/0, 360 cuts) +
     ``Metal1`` (34/0) ladder bars tied directly into the four inner ``PAD``
     ``Metal2`` trunks through 280 ``Via1`` (35/0) cuts.
   - Anode (``P``): p-substrate enclosed by a dedicated ``2.0 um``-wide local
     ``PCOMP`` (``COMP`` 22/0 + ``Pplus`` 31/0 + ``Contact`` 33/0, 552 cuts +
     ``Metal1`` 34/0) guard ring spaced ``4.0 um`` outside ``DNWELL`` and
     strapped on ``Metal1`` directly into the outer ``VSS``-tied substrate
     guard ring.
   - Makes no positive-strike clamp or ESD protection claim (breakdown ~30.5 V;
     negative-polarity strike forward-biases substrate to ``PAD``).

Usage:
    ~/.local/share/uv/tools/klayout-tools/bin/python \\
        ip/gf180mcu_ws_ip__vpp_hv_pad_dw2ps/script/make_gds.py --pdk-root ~/.ciel --pdk gf180mcuD
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

MACRO = "gf180mcu_ws_ip__vpp_hv_pad_dw2ps"
IP_DIR = Path(__file__).resolve().parents[1]

# Exact 32 x 32 um DNWELL geometry matching gf180-antifuse#797 (sd_dw2ps_a1k:
# AREA = 1024 um^2 = 1024e-12 m^2, PJ = 128 um = 128e-6 m).
DNWELL_BOX_DBU = (21500, 150000, 53500, 182000)
DUALGATE_BOX_DBU = (20500, 149000, 54500, 183000)
DIODE_AREA_M2 = "1024e-12"
DIODE_PJ_M = "128e-6"

# Centers (in nm / dbu) of the 4 inner 2.54 um-wide PAD Metal2 trunks passing
# straight over DNWELL_BOX_DBU: [26700..29240], [32380..34920], [40080..42620],
# [45760..48300].
CATHODE_TRUNK_CENTERS_DBU = (27970, 33650, 41350, 47030)


def _insert_dw2ps_diode(out_ly: "db.Layout", top: "db.Cell") -> None:
    import klayout.db as db

    dn_box = db.Box(*DNWELL_BOX_DBU)
    dg_box = db.Box(*DUALGATE_BOX_DBU)

    # 1. DNWELL (12/0), WELL_DIODE_MK (153/51), and Dualgate (55/0)
    top.shapes(out_ly.layer(12, 0)).insert(dn_box)
    top.shapes(out_ly.layer(153, 51)).insert(dn_box)
    top.shapes(out_ly.layer(55, 0)).insert(dg_box)

    comp_reg = db.Region()
    nplus_reg = db.Region()
    pplus_reg = db.Region()
    cont_reg = db.Region()
    m1_reg = db.Region()
    via1_reg = db.Region()

    # 2. Cathode (N -> PAD): 4 vertical NCOMP + Contact + Metal1 + Via1 bars
    for xc in CATHODE_TRUNK_CENTERS_DBU:
        bar_box = db.Box(xc - 900, 152000, xc + 900, 180000)
        comp_reg.insert(bar_box)
        m1_reg.insert(bar_box)
        nplus_reg.insert(db.Box(xc - 1100, 151800, xc + 1100, 180200))

        # Contacts: 0.22 x 0.22 um, 0.60 um pitch (0.38 um space >= 0.28 um CO.2b)
        for x_ll in (xc - 410, xc + 190):
            for k in range(45):
                y_ll = 152490 + 600 * k
                cont_reg.insert(db.Box(x_ll, y_ll, x_ll + 220, y_ll + 220))

        # Via1 to PAD Metal2: 0.26 x 0.26 um, 0.70 um pitch (0.44 um space >= 0.36 um V1.2b)
        for x_ll in (xc - 480, xc + 220):
            for k in range(35):
                y_ll = 153970 + 700 * k
                via1_reg.insert(db.Box(x_ll, y_ll, x_ll + 260, y_ll + 260))

    # Equipotential Metal1 cross-bars linking the 4 cathode bars inside DNWELL
    m1_reg.insert(db.Box(27070, 152000, 47930, 153500))
    m1_reg.insert(db.Box(27070, 178500, 47930, 180000))

    # 3. Local PCOMP anode guard ring (P -> VSS substrate): 2.0 um ring spaced 4.0 um outside DNWELL
    gr_outer = db.Region(db.Box(15500, 144000, 59500, 188000))
    gr_inner = db.Region(db.Box(17500, 146000, 57500, 186000))
    gr_ring = gr_outer - gr_inner
    comp_reg.insert(gr_ring)
    m1_reg.insert(gr_ring)

    pp_outer = db.Region(db.Box(15300, 143800, 59700, 188200))
    pp_inner = db.Region(db.Box(17700, 146200, 57300, 185800))
    pplus_reg.insert(pp_outer - pp_inner)

    # Guard-ring contacts: bottom & top horizontal strips
    for y_ll in (144590, 145190, 186590, 187190):
        for k in range(72):
            x_ll = 16090 + 600 * k
            cont_reg.insert(db.Box(x_ll, y_ll, x_ll + 220, y_ll + 220))
    # Guard-ring contacts: left & right vertical strips (clear of horizontal strips by >= 0.98 um)
    for x_ll in (16090, 16690, 58090, 58690):
        for k in range(66):
            y_ll = 146390 + 600 * k
            cont_reg.insert(db.Box(x_ll, y_ll, x_ll + 220, y_ll + 220))

    # Wide 3.0 um Metal1 straps tying local PCOMP guard ring into outer VSS Metal1 guard ring
    m1_reg.insert(db.Box(0, 164500, 15500, 167500))
    m1_reg.insert(db.Box(59500, 164500, 75000, 167500))

    top.shapes(out_ly.layer(22, 0)).insert(comp_reg.merged())
    top.shapes(out_ly.layer(32, 0)).insert(nplus_reg.merged())
    top.shapes(out_ly.layer(31, 0)).insert(pplus_reg.merged())
    top.shapes(out_ly.layer(33, 0)).insert(cont_reg)
    top.shapes(out_ly.layer(34, 0)).insert(m1_reg.merged())
    top.shapes(out_ly.layer(35, 0)).insert(via1_reg)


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

    # Insert the 32 x 32 um diode_dw2ps_06v0 between VSS (substrate) and PAD (DNWELL)
    _insert_dw2ps_diode(out_ly, top)

    # Self-verify BEOL+FEOL connectivity: 5 distinct nets, PAD reaches DNWELL, VSS reaches PCOMP
    chk = db.LayoutToNetlist(db.RecursiveShapeIterator(out_ly, top, []))
    dn_r = chk.make_layer(out_ly.layer(12, 0), "dnwell")
    comp_r = chk.make_layer(out_ly.layer(22, 0), "comp")
    pplus_r = chk.make_layer(out_ly.layer(31, 0), "pplus")
    nplus_r = chk.make_layer(out_ly.layer(32, 0), "nplus")
    cont_r = chk.make_layer(out_ly.layer(33, 0), "contact")
    ncomp_r = comp_r & nplus_r
    pcomp_r = comp_r & pplus_r
    chk.register(ncomp_r, "ncomp")
    chk.register(pcomp_r, "pcomp")
    cl = {
        ld: chk.make_layer(out_ly.layer(*ld), f"C{ld[0]}")
        for ld in ((34, 0), (35, 0), (36, 0), (38, 0), (42, 0), (40, 0), (46, 0), (41, 0), (81, 0))
    }
    for reg in (dn_r, ncomp_r, pcomp_r, cont_r, *cl.values()):
        chk.connect(reg)
    chk.connect(dn_r, ncomp_r)
    chk.connect(ncomp_r, cont_r)
    chk.connect(pcomp_r, cont_r)
    chk.connect(cont_r, cl[(34, 0)])
    for lo, via, hi in (
        ((34, 0), (35, 0), (36, 0)),
        ((36, 0), (38, 0), (42, 0)),
        ((42, 0), (40, 0), (46, 0)),
        ((46, 0), (41, 0), (81, 0)),
    ):
        chk.connect(cl[lo], cl[via])
        chk.connect(cl[via], cl[hi])
    chk.extract_netlist()
    out_cir = chk.netlist().circuit_by_name(MACRO)
    out_nets = list(out_cir.each_net())
    if len(out_nets) != 5:
        raise RuntimeError(f"Expected 5 extracted nets in {MACRO}, got {len(out_nets)}")

    pad_found = False
    vss_found = False
    for net in out_nets:
        m5 = chk.shapes_of_net(net, cl[(81, 0)], True)
        dn_shapes = chk.shapes_of_net(net, dn_r, True)
        pc_shapes = chk.shapes_of_net(net, pcomp_r, True)
        if not (m5 & db.Region(db.Box(7500, 2000, 67500, 62000))).is_empty():
            pad_found = True
            if dn_shapes.area() != 32000 * 32000 or not pc_shapes.is_empty():
                raise RuntimeError(f"PAD net failed DNWELL check: area={dn_shapes.area()}, pcomp={pc_shapes.count()}")
        elif not (m5 & db.Region(db.Box(0, 246000, 1000, 253000))).is_empty():
            vss_found = True
            if pc_shapes.is_empty() or not dn_shapes.is_empty():
                raise RuntimeError("VSS net failed PCOMP guard-ring check")
    if not (pad_found and vss_found):
        raise RuntimeError("Failed to locate PAD or VSS net during self-check")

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
        "* High-voltage bond pad for VPP with continuous IO-ring rails and one\n"
        "* deep n-well / p-substrate negative-polarity diode (diode_dw2ps_06v0,\n"
        "* 32 x 32 um: AREA=1024e-12 m^2, PJ=128e-6 m). No positive-strike ESD claim.\n"
        f".SUBCKT {MACRO} PAD DVDD DVSS VDD VSS\n"
        f"D0 VSS PAD diode_dw2ps_06v0 m=1.0 AREA={DIODE_AREA_M2} PJ={DIODE_PJ_M}\n"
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
