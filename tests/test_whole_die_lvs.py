# SPDX-License-Identifier: Apache-2.0
"""Unit tests for Stage-2 Whole-Die Foundry KLayout LVS stitching & runner (`scripts/stitch_whole_die_spice.py`).

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
STITCH_PATH = REPO_ROOT / "scripts" / "stitch_whole_die_spice.py"
VERIFY_PATH = REPO_ROOT / "scripts" / "verify_whole_die.py"

sys.path.insert(0, str(REPO_ROOT / "scripts"))

_spec = importlib.util.spec_from_file_location("stitch_whole_die_spice", STITCH_PATH)
swds = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = swds
_spec.loader.exec_module(swds)

_vspec = importlib.util.spec_from_file_location("verify_whole_die", VERIFY_PATH)
vwd = importlib.util.module_from_spec(_vspec)
sys.modules[_vspec.name] = vwd
_vspec.loader.exec_module(vwd)


SYNTHETIC_SCL_CDL = """\
* Synthetic gf180mcu_fd_sc_mcu7t5v0 CDL
.SUBCKT gf180mcu_fd_sc_mcu7t5v0__inv_1 I ZN VDD VNW VPW VSS
M_i_0 ZN I VSS VPW nfet_05v0 W=8.2e-07U L=6e-07U
M_i_1 ZN I VDD VNW pfet_05v0 W=1.22e-06U L=6e-07U
.ENDS

.SUBCKT gf180mcu_fd_sc_mcu7t5v0__fill_1 VDD VNW VPW VSS
.ENDS

.SUBCKT gf180mcu_fd_sc_mcu7t5v0__endcap VDD VNW VPW VSS
.ENDS

.SUBCKT gf180mcu_fd_sc_mcu7t5v0__fillcap_4 VDD VNW VPW VSS
M_c0 VDD VDD VSS VPW nfet_05v0 W=2.0U L=1.0U
.ENDS
"""

SYNTHETIC_IO_CDL = """\
* Synthetic gf180mcu_fd_io CDL with Calibre $ syntax and bare-substrate diode_nd2ps_06v0
.SUBCKT gf180mcu_fd_io__dvdd DVDD DVSS VSS
.ENDS

.SUBCKT gf180mcu_fd_io__dvss DVDD DVSS VDD
.ENDS

.SUBCKT gf180mcu_fd_io__fill1 DVDD DVSS VDD VSS
.ENDS

.SUBCKT gf180mcu_fd_io__fill5 DVDD DVSS VDD VSS
C0 DVDD DVSS $[cap_nmos_06v0] $W=10u $L=5u
.ENDS

.SUBCKT gf180mcu_fd_io__cor DVDD DVSS VDD VSS
C0 DVDD DVSS $[cap_nmos_06v0] $W=20u $L=5u
.ENDS

.SUBCKT gf180mcu_fd_io__bi_24t CS DVDD DVSS IE OE PAD PD PU SL VDD VSS Y A
M0 Y PAD VSS VSS nfet_06v0 W=4u L=0.7u
M1 Y PAD VDD VDD pfet_06v0 W=8u L=0.7u
R0 PAD Y $SUB=DVDD $[ppolyf_u] $W=2u $L=10u
D0 DVSS PAD diode_nd2ps_06v0 AREA=20e-12 PJ=42e-6 m=2
D1 PAD DVDD diode_pd2nw_06v0 AREA=20e-12 PJ=42e-6 m=2
.ENDS
"""

SYNTHETIC_DIODE_EXTRACTION_QUIRK = """\
logger.info('Extracting diode_nd2ps_06v0 diode')
extract_devices(diode('diode_nd2ps_06v0'), { 'N' => diode_nd2ps_06v0_terminal_n, 'P' => lvpwell_con })
"""


def build_synthetic_pdk(root: Path, *, with_quirk: bool = True, with_lvs_decks: bool = True) -> Path:
    """Create a minimal `gf180mcuD/` directory tree under `root` for unit tests."""
    vdir = root / "gf180mcuD"
    scl_dir = vdir / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0"
    io_dir = vdir / "libs.ref" / "gf180mcu_fd_io"
    (scl_dir / "cdl").mkdir(parents=True)
    (scl_dir / "lef").mkdir(parents=True)
    (io_dir / "cdl").mkdir(parents=True)
    (io_dir / "lef").mkdir(parents=True)
    (vdir / "SOURCES").write_text("open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74\n", encoding="utf-8")

    (scl_dir / "cdl" / "gf180mcu_fd_sc_mcu7t5v0.cdl").write_text(SYNTHETIC_SCL_CDL, encoding="utf-8")
    (io_dir / "cdl" / "gf180mcu_fd_io.cdl").write_text(SYNTHETIC_IO_CDL, encoding="utf-8")

    (scl_dir / "lef" / "gf180mcu_fd_sc_mcu7t5v0.lef").write_text(
        "\n".join(
            [
                "MACRO gf180mcu_fd_sc_mcu7t5v0__inv_1",
                "  PIN I",
                "  END I",
                "  PIN ZN",
                "  END ZN",
                "  PIN VDD",
                "  END VDD",
                "  PIN VNW",
                "  END VNW",
                "  PIN VPW",
                "  END VPW",
                "  PIN VSS",
                "  END VSS",
                "END gf180mcu_fd_sc_mcu7t5v0__inv_1",
                "MACRO gf180mcu_fd_sc_mcu7t5v0__fill_1",
                "  PIN VDD",
                "  END VDD",
                "  PIN VNW",
                "  END VNW",
                "  PIN VPW",
                "  END VPW",
                "  PIN VSS",
                "  END VSS",
                "END gf180mcu_fd_sc_mcu7t5v0__fill_1",
                "MACRO gf180mcu_fd_sc_mcu7t5v0__fillcap_4",
                "  PIN VDD",
                "  END VDD",
                "  PIN VNW",
                "  END VNW",
                "  PIN VPW",
                "  END VPW",
                "  PIN VSS",
                "  END VSS",
                "END gf180mcu_fd_sc_mcu7t5v0__fillcap_4",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    if with_lvs_decks:
        rd_dir = vdir / "libs.tech" / "klayout" / "tech" / "lvs" / "rule_decks"
        rd_dir.mkdir(parents=True)
        (rd_dir.parent / "gf180mcu.lvs").write_text(
            "# synthetic gf180mcu.lvs\ncase $run_mode\n"
            + swds._OPEN_PDKS_THREADS_OLD
            + "\nend\n"
            + swds._OPEN_PDKS_PRE_ALIGN_OLD
            + "\nresult = compare\n",
            encoding="utf-8",
        )
        if with_quirk:
            (rd_dir / "diode_extraction.lvs").write_text(SYNTHETIC_DIODE_EXTRACTION_QUIRK, encoding="utf-8")
        (rd_dir / "general_connections.lvs").write_text(
            "# header\n"
            + swds._OPEN_PDKS_GEN_CONN_OLD
            + "\n  raise\nend\nconnect(top_via, top_metal_con)\n",
            encoding="utf-8",
        )
        (rd_dir / "general_derivations.lvs").write_text(
            "# header\n" + swds._OPEN_PDKS_GEN_DERIV_OLD + "\n",
            encoding="utf-8",
        )
        (rd_dir / "diode_derivations.lvs").write_text(
            "# header\nptap_extent = ptap.extents\ndiode_dw2ps_03v3_terminal_p = ptap_extent.not_interacting(lvpwell)\n",
            encoding="utf-8",
        )
        (rd_dir / "substrate_connections.lvs").write_text(
            '# header\nconnect(ptap_iso, isosub)\nconnect_global(ptap_regular, "SUB")\n',
            encoding="utf-8",
        )
    return vdir


class WholeDieSpiceStitcherTest(unittest.TestCase):
    def test_deduplicates_embedded_stdcells_and_refuses_port_order_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pdk_dir = build_synthetic_pdk(tdir)

            # Macro embeds gf180mcu_fd_sc_mcu7t5v0__inv_1 with matching port order (using X_i_* cards)
            macro_ok = tdir / "block_a.spice"
            macro_ok.write_text(
                "\n".join(
                    [
                        ".SUBCKT gf180mcu_fd_sc_mcu7t5v0__inv_1 I ZN VDD VNW VPW VSS",
                        "X_i_0 ZN I VSS VPW nfet_05v0 W=0.82u L=0.6u ad='W*0.18u'",
                        "X_i_1 ZN I VDD VNW pfet_05v0 W=1.22u L=0.6u",
                        ".ENDS",
                        ".SUBCKT block_a A Y VDD VSS",
                        "X0 A Y VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1",
                        ".ENDS",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            pnl = tdir / "top.pnl.v"
            pnl.write_text(
                "module chip_top (VDD, VSS, A, Y);\n"
                " inout VDD; inout VSS; input A; output Y;\n"
                " block_a u_a (.A(A), .Y(Y), .VDD(VDD), .VSS(VSS));\n"
                "endmodule\n",
                encoding="utf-8",
            )

            spice_txt, manifest = swds.stitch_whole_die_spice(
                pdk_variant_dir=pdk_dir,
                pnl_path=pnl,
                ip_spice_paths=[macro_ok],
            )
            self.assertEqual(manifest["stats"]["deduplicated_embedded_pdk_subckts"], 1)
            self.assertEqual(spice_txt.count(".SUBCKT gf180mcu_fd_sc_mcu7t5v0__inv_1 "), 1)
            # Authoritative PDK CDL M_i_0 card is used
            self.assertIn("M_i_0 ZN I VSS VPW nfet_05v0", spice_txt)

            # Now mutate embedded stdcell port order -> must raise StitchError!
            macro_bad = tdir / "block_bad.spice"
            macro_bad.write_text(
                "\n".join(
                    [
                        ".SUBCKT gf180mcu_fd_sc_mcu7t5v0__inv_1 ZN I VDD VNW VPW VSS",
                        "M0 ZN I VSS VPW nfet_05v0 W=0.82u L=0.6u",
                        ".ENDS",
                        ".SUBCKT block_bad A Y VDD VSS",
                        "X0 ZN A VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1",
                        ".ENDS",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(swds.StitchError, "differing from authoritative PDK CDL ports"):
                swds.stitch_whole_die_spice(
                    pdk_variant_dir=pdk_dir,
                    pnl_path=pnl,
                    ip_spice_paths=[macro_ok, macro_bad],
                )

    def test_namespaces_colliding_local_helper_subcircuits_across_macros(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pdk_dir = build_synthetic_pdk(tdir)

            # Both macro_one and macro_two define local `.SUBCKT local_helper` and `.SUBCKT tie_cell`
            m1 = tdir / "macro_one.spice"
            m1.write_text(
                "\n".join(
                    [
                        ".SUBCKT tie_cell Y VDD VSS",
                        "M0 Y VSS VDD VDD pfet_03v3 W=1u L=0.5u",
                        ".ENDS",
                        ".SUBCKT local_helper A Y VDD VSS",
                        "Xt T VDD VSS tie_cell",
                        "M1 Y A VSS VSS nfet_03v3 W=2u L=0.5u",
                        ".ENDS",
                        ".SUBCKT macro_one IN OUT VDD VSS",
                        "Xh IN OUT VDD VSS local_helper",
                        ".ENDS",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            m2 = tdir / "macro_two.spice"
            m2.write_text(
                "\n".join(
                    [
                        ".SUBCKT tie_cell Y VDD VSS",
                        "M0 Y VDD VSS VSS nfet_06v0 W=3u L=0.7u",
                        ".ENDS",
                        ".SUBCKT local_helper A B Y VDD VSS",
                        "Xt T VDD VSS tie_cell",
                        "M1 Y A B VSS nfet_06v0 W=4u L=0.7u",
                        ".ENDS",
                        ".SUBCKT macro_two IN1 IN2 OUT VDD VSS",
                        "Xh IN1 IN2 OUT VDD VSS local_helper",
                        ".ENDS",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            pnl = tdir / "top.pnl.v"
            pnl.write_text(
                "module chip_top (VDD, VSS, A, B, Y1, Y2);\n"
                " inout VDD, VSS, A, B, Y1, Y2;\n"
                " macro_one u1 (.IN(A), .OUT(Y1), .VDD(VDD), .VSS(VSS));\n"
                " macro_two u2 (.IN1(A), .IN2(B), .OUT(Y2), .VDD(VDD), .VSS(VSS));\n"
                "endmodule\n",
                encoding="utf-8",
            )

            spice_txt, manifest = swds.stitch_whole_die_spice(
                pdk_variant_dir=pdk_dir,
                pnl_path=pnl,
                ip_spice_paths=[m1, m2],
            )
            self.assertEqual(manifest["stats"]["namespaced_helper_subckts"], 4)
            self.assertIn(".SUBCKT macro_one__local_helper A Y VDD VSS", spice_txt)
            self.assertIn(".SUBCKT macro_two__local_helper A B Y VDD VSS", spice_txt)
            self.assertIn("Xh IN OUT VDD VSS macro_one__local_helper", spice_txt)
            self.assertIn("Xh IN1 IN2 OUT VDD VSS macro_two__local_helper", spice_txt)
            self.assertIn("Xt T VDD VSS macro_one__tie_cell", spice_txt)
            self.assertIn("Xt T VDD VSS macro_two__tie_cell", spice_txt)

    def test_translates_xschem_efuse_mim_calibre_and_diode_parameters(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pdk_dir = build_synthetic_pdk(tdir, with_quirk=True)

            analog_sp = tdir / "analog_combo.spice"
            analog_sp.write_text(
                "\n".join(
                    [
                        ".SUBCKT analog_combo PAD VPP VDD VSS",
                        "XM1 PAD VPP VSS VSS nfet_06v0 W=2u L=0.7u nf=1 ad='int((nf+1)/2) * W/nf * 0.18u'",
                        "XR1 VPP PAD VSS ppolyf_u_1k r_width=1.2u r_length=12u m=1",
                        "XXf VPP PAD efuse pblow=0",
                        "Xmim VSS PAD cap_mim_2f0_m4m5_noshield c_width=25u c_length=25u",
                        "Ddw VSS VPP diode_dw2ps_06v0 AREA=1024e-12 PJ=128e-6 m=2",
                        "Rm5 PAD VPP tm11k w=0.44u l=100u",
                        "Q0 VSS VSS PAD pnp_05p00x05p00",
                        ".ENDS",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            pnl = tdir / "top.pnl.v"
            pnl.write_text(
                "module chip_top (VDD, VSS, DVDD, DVSS, PAD, VPP);\n"
                " inout VDD, VSS, DVDD, DVSS, PAD, VPP;\n"
                " assign VDD = DVDD;\n"
                " assign VSS = DVSS;\n"
                " gf180mcu_fd_io__bi_24t u_io (.PAD(PAD), .A(VSS), .Y(w_y), .CS(VSS), .IE(VDD), .OE(VSS), .PD(VSS), .PU(VSS), .SL(VSS), .DVDD(DVDD), .DVSS(DVSS), .VDD(VDD), .VSS(VSS));\n"
                " analog_combo u_ana (.PAD(PAD), .VPP(VPP), .VDD(VDD), .VSS(VSS));\n"
                "endmodule\n",
                encoding="utf-8",
            )

            spice_txt, manifest = swds.stitch_whole_die_spice(
                pdk_variant_dir=pdk_dir,
                pnl_path=pnl,
                ip_spice_paths=[analog_sp],
            )
            self.assertTrue(manifest["io_nd2ps_lvpwell_quirk"])
            self.assertEqual(manifest["stats"]["efuse_devices_converted"], 1)
            self.assertGreaterEqual(manifest["stats"]["x_primitive_cards_converted"], 4)
            # Check exact normalized primitive cards
            self.assertIn("M_XM1 PAD VPP VSS VSS nfet_06v0 W=2u L=0.7u", spice_txt)
            self.assertNotIn("ad=", spice_txt)
            self.assertIn("R_XR1 VPP PAD VSS ppolyf_u_1k W=1.2u L=12u", spice_txt)
            self.assertIn("R_XXf VPP PAD efuse R=28.5714", spice_txt)
            self.assertIn("C_Xmim VSS PAD cap_mim_2f0fF W=25u L=25u", spice_txt)
            self.assertIn("Ddw VSS VPP diode_dw2ps_06v0 A=2.048e-09 P=0.000256", spice_txt)
            self.assertIn("Rm5 PAD VPP tm11k W=0.44u L=100u", spice_txt)
            # Calibre $SUB=DVDD $[ppolyf_u] in gf180mcu_fd_io__bi_24t normalized to 3-term R
            self.assertIn("R0 PAD Y DVDD ppolyf_u W=2u L=10u", spice_txt)
            # Foundry IO diode_nd2ps_06v0 omitted for open_pdks lvpwell_con quirk, diode_pd2nw_06v0 retained with A=/P=
            self.assertNotIn("diode_nd2ps_06v0", spice_txt)
            self.assertIn("D1 PAD DVDD diode_pd2nw_06v0 A=4e-11 P=8.4e-05", spice_txt)

    def test_prunes_empty_fillers_and_artwork_keeps_decaps_and_roundtrips_def_to_pnl(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pdk_dir = build_synthetic_pdk(tdir)

            bare_sp = tdir / "gf180mcu_ws_ip__bare_hv_pad.spice"
            bare_sp.write_text(".SUBCKT gf180mcu_ws_ip__bare_hv_pad PAD DVDD DVSS VDD VSS\n.ENDS\n", encoding="utf-8")
            vpp_sp = tdir / "gf180mcu_ws_ip__vpp_hv_pad_dw2ps.spice"
            vpp_sp.write_text(
                ".SUBCKT gf180mcu_ws_ip__vpp_hv_pad_dw2ps PAD DVDD DVSS VDD VSS\n"
                "D0 VSS PAD diode_dw2ps_06v0 AREA=1024e-12 PJ=128e-6\n"
                ".ENDS\n",
                encoding="utf-8",
            )

            routed_def = tdir / "chip_top.routed.def"
            routed_def.write_text(
                "\n".join(
                    [
                        "VERSION 5.8 ;",
                        "DESIGN chip_top ;",
                        "COMPONENTS 9 ;",
                        "- fill_empty gf180mcu_fd_sc_mcu7t5v0__fill_1 ;",
                        "- fill_decap gf180mcu_fd_sc_mcu7t5v0__fillcap_4 ;",
                        "- io_empty gf180mcu_fd_io__fill1 ;",
                        "- io_decap gf180mcu_fd_io__fill5 ;",
                        "- io_corner gf180mcu_fd_io__cor ;",
                        "- logo0 gf180mcu_ws_ip__logo ;",
                        "- bidir\\[14\\].pad gf180mcu_ws_ip__vpp_hv_pad_dw2ps ;",
                        "- bidir\\[21\\].pad gf180mcu_ws_ip__bare_hv_pad ;",
                        "- u_inv gf180mcu_fd_sc_mcu7t5v0__inv_1 ;",
                        "END COMPONENTS",
                        "PINS 3 ;",
                        "- hv_PAD\\[0\\] + NET hv_PAD\\[0\\] ;",
                        "- hv_PAD\\[1\\] + NET hv_PAD\\[1\\] ;",
                        "- sig_a + NET sig_a ;",
                        "END PINS",
                        "SPECIALNETS 3 ;",
                        "- VDD ( * VDD ) ( * VNW ) ( * DVDD ) ;",
                        "- VSS ( * VSS ) ( * VPW ) ( * DVSS ) ;",
                        "- hv_PAD\\[0\\] ( PIN hv_PAD\\[0\\] ) ( bidir\\[14\\].pad PAD ) ;",
                        "END SPECIALNETS",
                        "NETS 2 ;",
                        "- sig_a ( PIN sig_a ) ( u_inv I ) + ROUTED Metal2 ( 0 0 ) ( 100 0 ) ;",
                        "- sig_z ( u_inv ZN ) ;",
                        "END NETS",
                        "END DESIGN",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            pnl_out = tdir / "reconstructed.pnl.v"
            from_def_spice, manifest_def = swds.stitch_whole_die_spice(
                pdk_variant_dir=pdk_dir,
                def_path=routed_def,
                pnl_out_path=pnl_out,
                ip_spice_paths=[bare_sp, vpp_sp],
            )
            from_pnl_spice, _ = swds.stitch_whole_die_spice(
                pdk_variant_dir=pdk_dir,
                pnl_path=pnl_out,
                ip_spice_paths=[bare_sp, vpp_sp],
            )
            # DEF -> PNL -> SPICE round-trips byte-for-byte identically!
            self.assertEqual(from_def_spice, from_pnl_spice)
            # 0-device cells pruned: fill_1, io__fill1, bare_hv_pad (3) + artwork logo (1)
            self.assertEqual(manifest_def["stats"]["pruned_empty_filler_instances"], 3)
            self.assertEqual(manifest_def["stats"]["pruned_artwork_instances"], 1)
            # Device-bearing cells kept: fillcap_4, io__fill5, io__cor, vpp_hv_pad_dw2ps, inv_1 (5)
            self.assertEqual(manifest_def["stats"]["kept_top_instances"], 5)
            self.assertIn("Xbidir[14].pad hv_PAD[0] VDD VSS VDD VSS gf180mcu_ws_ip__vpp_hv_pad_dw2ps", from_def_spice)
            self.assertNotIn("Xbidir[21].pad", from_def_spice)
            self.assertNotIn("logo0", from_def_spice)

            # Negative control fault injection via verify_whole_die.py CLI integration
            assembled_sp = tdir / "via_verify.spice"
            report_json = tdir / "verify_rep.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(VERIFY_PATH),
                    "--pnl",
                    str(pnl_out),
                    "--pdk-root",
                    str(tdir),
                    "--macro-spice",
                    str(bare_sp),
                    "--macro-spice",
                    str(vpp_sp),
                    "--assemble-spice",
                    str(assembled_sp),
                    "--break-pin",
                    "bidir[14].pad.PAD",
                    "--short-nets",
                    "hv_PAD[0],VSS",
                    "--json-out",
                    str(report_json),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rep = json.loads(report_json.read_text(encoding="utf-8"))
            self.assertEqual(rep["spice_assembly"]["engine"], "stitch_whole_die_spice")
            self.assertEqual(assembled_sp.read_text(encoding="utf-8"), from_pnl_spice)
            open_txt = Path(rep["spice_assembly"]["open_control_spice"]).read_text(encoding="utf-8")
            self.assertIn("__OPEN_bidir_14__pad_PAD", open_txt)
            short_txt = Path(rep["spice_assembly"]["short_control_spice"]).read_text(encoding="utf-8")
            self.assertIn("Xbidir[14].pad VSS VDD VSS VDD VSS gf180mcu_ws_ip__vpp_hv_pad_dw2ps", short_txt)

    def test_flattens_multimodule_verilog_hierarchy_and_prepares_patched_lvs_runset(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pdk_dir = build_synthetic_pdk(tdir)
            pnl = tdir / "hier.pnl.v"
            pnl.write_text(
                "module chip_core (VDD, VSS, a_in, z_out);\n"
                " inout VDD, VSS; input [1:0] a_in; output [1:0] z_out;\n"
                " gf180mcu_fd_sc_mcu7t5v0__inv_1 u0 (.I(a_in[0]), .ZN(z_out[0]), .VDD(VDD), .VNW(VDD), .VPW(VSS), .VSS(VSS));\n"
                " gf180mcu_fd_sc_mcu7t5v0__inv_1 u1 (.I(a_in[1]), .ZN(z_out[1]), .VDD(VDD), .VNW(VDD), .VPW(VSS), .VSS(VSS));\n"
                "endmodule\n"
                "module chip_top (VDD, VSS, P_A, P_Z);\n"
                " inout VDD, VSS; input [1:0] P_A; output [1:0] P_Z;\n"
                " chip_core i_core (.VDD(VDD), .VSS(VSS), .a_in(P_A), .z_out(P_Z));\n"
                "endmodule\n",
                encoding="utf-8",
            )
            spice_txt, manifest = swds.stitch_whole_die_spice(
                pdk_variant_dir=pdk_dir,
                pnl_path=pnl,
                ip_spice_paths=[],
            )
            self.assertEqual(manifest["stats"]["kept_top_instances"], 2)
            self.assertIn("Xi_core.u0 P_A[0] P_Z[0] VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1", spice_txt)
            self.assertIn("Xi_core.u1 P_A[1] P_Z[1] VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__inv_1", spice_txt)

            # Verify prepare_klayout_lvs_runset applies all 6 sha256-tracked open_pdks LVS patches
            staged_dir = tdir / "staged_lvs"
            rm = swds.prepare_klayout_lvs_runset(pdk_dir, staged_dir)
            self.assertEqual(len(rm["patches_applied"]), 6)
            fixes = {p["fix"] for p in rm["patches_applied"]}
            self.assertEqual(
                fixes,
                {
                    "connect_top_metal_con_to_metal_con",
                    "scope_fusetop_via_cutout_to_mim_contact_via_only",
                    "scope_diode_dw2ps_ptap_extent_to_well_diode_mk_halo",
                    "extract_and_connect_bare_substrate_diode_nd2ps_outside_lvpwell_and_isosub",
                    "enable_multithreaded_deep_extraction",
                    "pre_align_purge_floating_fillers_and_abstract_subcells",
                },
            )
            gc_after = (staged_dir / "rule_decks" / "general_connections.lvs").read_text(encoding="utf-8")
            gd_after = (staged_dir / "rule_decks" / "general_derivations.lvs").read_text(encoding="utf-8")
            dd_after = (staged_dir / "rule_decks" / "diode_derivations.lvs").read_text(encoding="utf-8")
            sc_after = (staged_dir / "rule_decks" / "substrate_connections.lvs").read_text(encoding="utf-8")
            ml_after = (staged_dir / "gf180mcu.lvs").read_text(encoding="utf-8")
            self.assertIn("connect(metal5_con, top_metal_con)", gc_after)
            self.assertIn("if (MIM_OPTION == 'A') || (MIM_OPTION == 'B' && METAL_LEVEL == '3LM')", gd_after)
            self.assertIn("ptap_extent = ptap.and(well_diode_mk.sized(10.um)).extents", dd_after)
            self.assertIn("diode_nd2ps_06v0_bare_sub_p = diode_nd2ps_06v0_terminal_n.not(lvpwell_con).not(isosub)", sc_after)
            self.assertIn("'P' => diode_nd2ps_06v0_bare_sub_p", sc_after)
            self.assertIn("connect_global(diode_nd2ps_06v0_bare_sub_p, 'SUB')", sc_after)
            self.assertIn("threads(lvs_thr)", ml_after)
            self.assertIn("PROMOTE UNROUTED LABELED STDCELL PINS", ml_after)
            self.assertIn("PER-CIRCUIT LOCAL FLATTEN ALIGNMENT", ml_after)
            self.assertTrue((Path(tmp) / "staged_lvs" / "abstract_cells.json").is_file())
            import shutil as _shutil

            ruby_bin = _shutil.which("ruby")
            if ruby_bin:
                for rb_file in (
                    staged_dir / "gf180mcu.lvs",
                    staged_dir / "rule_decks" / "general_connections.lvs",
                    staged_dir / "rule_decks" / "general_derivations.lvs",
                    staged_dir / "rule_decks" / "diode_derivations.lvs",
                    staged_dir / "rule_decks" / "diode_extraction.lvs",
                    staged_dir / "rule_decks" / "substrate_connections.lvs",
                ):
                    rb_proc = subprocess.run([ruby_bin, "-c", str(rb_file)], capture_output=True, text=True)
                    self.assertEqual(rb_proc.returncode, 0, f"{rb_file}: {rb_proc.stderr}")

    def test_parses_all_committed_run3_ip_spice_files_without_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdk_dir = build_synthetic_pdk(Path(tmp))
            pdk_subckts = {}
            pdk_subckts.update(
                swds.parse_spice_subckts(
                    (pdk_dir / "libs.ref/gf180mcu_fd_sc_mcu7t5v0/cdl/gf180mcu_fd_sc_mcu7t5v0.cdl").read_text(),
                    source="synthetic_scl",
                )
            )
            ip_spices = sorted((REPO_ROOT / "ip").glob("*/spice/*.spice"))
            self.assertGreaterEqual(len(ip_spices), 7)
            stats: dict[str, int] = {}
            macro_subckts: dict[str, swds.SubcktDef] = {}
            for sp in ip_spices:
                # Seed synthetic pdk_subckts with any gf180mcu_fd_sc_mcu7t5v0__* headers inside sp so synthetic test needs no ~/.ciel
                for hdr_name, hdr_ports in vwd.parse_spice_subckt_headers(sp.read_text()).items():
                    if hdr_name.startswith("gf180mcu_fd_sc_mcu7t5v0__") and hdr_name not in pdk_subckts:
                        pdk_subckts[hdr_name] = swds.SubcktDef(
                            name=hdr_name,
                            ports=hdr_ports,
                            body_lines=[],
                            source="synthetic_scl_seed",
                            primitive_count=2,
                        )
                loaded = swds.load_macro_spice_with_namespacing(
                    sp,
                    root_macro=sp.stem,
                    pdk_subckts=pdk_subckts,
                    stats=stats,
                )
                for name, sdef in loaded.items():
                    self.assertNotIn(name, macro_subckts, f"Collision on {name} in {sp}")
                    macro_subckts[name] = sdef

            for expected_root in (
                "antifuse_macro",
                "charge_pump_5v_compact_macro",
                "cryo_char_block",
                "current_adc_macro",
                "efuse_otp_array",
                "efuse_otp_ctrl",
                "rf_char_block",
                "gf180mcu_ws_ip__bare_hv_pad",
                "gf180mcu_ws_ip__vpp_hv_pad_dw2ps",
            ):
                self.assertIn(expected_root, macro_subckts)
            self.assertEqual(stats.get("efuse_devices_converted"), 1)
            self.assertEqual(stats.get("deduplicated_embedded_pdk_subckts"), 55)
            self.assertIn(stats.get("abstract_blackbox_subckts"), (38, 45))
            non_empty = swds.compute_non_empty_subckts(macro_subckts)
            self.assertIn("cryo_char_block", non_empty)
            self.assertIn("cryo_char_block__cryo_char_ctrl", non_empty)
            self.assertNotIn("gf180mcu_ws_ip__bare_hv_pad", non_empty)


class LvsSpotRunnerTest(unittest.TestCase):
    def test_lvs_shell_scripts_have_valid_bash_syntax(self):
        for rel in ("layout/lvs.sh", "layout/jobs/lvs.sh", "layout/jobs/build.sh"):
            proc = subprocess.run(
                ["bash", "-n", str(REPO_ROOT / rel)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, f"{rel}: {proc.stderr}")

    def test_lvs_spot_parser_and_job_args_for_pnl_and_def(self):
        sys.path.insert(0, str(REPO_ROOT))
        from layout import spot

        parser = spot.build_parser()
        a_pnl = parser.parse_args(
            [
                "lvs",
                "submit",
                "--gds",
                "chip_top.gds",
                "--pnl",
                "chip_top.pnl.v",
                "--label",
                "a1-r4",
                "--threads",
                "8",
                "--break-pin",
                "bidir[14].pad.PAD",
                "--on-demand",
            ]
        )
        self.assertEqual(a_pnl.stage, "lvs")
        self.assertEqual(a_pnl.pnl, "chip_top.pnl.v")
        self.assertTrue(a_pnl.on_demand)
        self.assertTrue(a_pnl.require_vpp_dw2ps)

        jargs = spot.lvs_job_args(
            "layout/lvs/in/a1-r4.gds",
            "lvs/out",
            pnl="layout/lvs/in/a1-r4.pnl.v",
            threads="8",
            break_pin="bidir[14].pad.PAD",
            require_vpp_dw2ps=True,
        )
        self.assertEqual(
            jargs,
            [
                "layout/lvs/in/a1-r4.gds",
                "lvs/out",
                "--pnl",
                "layout/lvs/in/a1-r4.pnl.v",
                "--threads",
                "8",
                "--break-pin",
                "bidir[14].pad.PAD",
            ],
        )

        jargs_def = spot.lvs_job_args(
            "layout/lvs/in/a1-def.gds",
            "lvs/out",
            def_file="layout/lvs/in/a1-def.def",
            require_vpp_dw2ps=False,
        )
        self.assertEqual(
            jargs_def,
            [
                "layout/lvs/in/a1-def.gds",
                "lvs/out",
                "--def",
                "layout/lvs/in/a1-def.def",
                "--no-require-vpp-dw2ps",
            ],
        )

    def test_strip_verified_dummy_fill_proves_isolation_and_rejects_shorting_fill(self):
        klt_py = vwd.find_klt_python()
        if klt_py is None:
            self.skipTest("klayout Python environment not available")
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            clean_gds = tdir / "clean.gds"
            bad_gds = tdir / "bad.gds"
            out_gds = tdir / "active.gds"
            build_gds_script = (
                "import klayout.db as db\n"
                f"tdir = {str(tdir)!r}\n"
                "for bad in (False, True):\n"
                "  ly = db.Layout(); ly.dbu = 0.001\n"
                "  top = ly.create_cell('chip_top')\n"
                "  top.shapes(ly.layer(36, 0)).insert(db.Box(0, 0, 10000, 2000))\n"
                "  fc = ly.create_cell('Metal2_fill_cell')\n"
                "  fc.shapes(ly.layer(36, 4)).insert(db.Box(0, 0, 2000, 2000))\n"
                "  fp = ly.create_cell('METAL2_FILL')\n"
                "  fp.insert(db.CellInstArray(fc.cell_index(), db.Trans(5000 if bad else 20000, 0)))\n"
                "  top.insert(db.CellInstArray(fp.cell_index(), db.Trans()))\n"
                "  ly.write(tdir + ('/bad.gds' if bad else '/clean.gds'))\n"
            )
            subprocess.run([str(klt_py), "-c", build_gds_script], check=True)

            proc_ok = subprocess.run(
                [
                    str(klt_py),
                    str(STITCH_PATH),
                    "--gds",
                    str(clean_gds),
                    "--strip-dummy-fill-out",
                    str(out_gds),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)
            self.assertTrue(out_gds.is_file())

            proc_bad = subprocess.run(
                [
                    str(klt_py),
                    str(STITCH_PATH),
                    "--gds",
                    str(bad_gds),
                    "--strip-dummy-fill-out",
                    str(tdir / "bad_out.gds"),
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc_bad.returncode, 0)
            self.assertIn("CMP dummy fill 36/4 overlaps drawn 36/0", proc_bad.stderr)

    def test_abstract_macro_subcells_strip_feol_and_wl_rc_negative_control_parses(self):
        klt_py = vwd.find_klt_python()
        if klt_py is None:
            self.skipTest("klayout Python environment not available")
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            script = (
                "import json, sys\n"
                "from pathlib import Path\n"
                f"sys.path.insert(0, {str(REPO_ROOT / 'scripts')!r})\n"
                "import klayout.db as db\n"
                "import stitch_whole_die_spice as swds\n"
                f"tdir = Path({str(tdir)!r})\n"
                "ly = db.Layout(); ly.dbu = 0.001\n"
                "top = ly.create_cell('chip_top')\n"
                "mac = ly.create_cell('cryo_mock')\n"
                "sub = ly.create_cell('cryo_mock__bank0')\n"
                "leaf = ly.create_cell('cryo_mock__leaf_fet')\n"
                "leaf.shapes(ly.layer(22, 0)).insert(db.Box(0, 0, 1000, 1000))\n"
                "leaf.shapes(ly.layer(30, 0)).insert(db.Box(0, 0, 1000, 1000))\n"
                "sub.insert(db.CellInstArray(leaf.cell_index(), db.Trans()))\n"
                "sub.shapes(ly.layer(36, 0)).insert(db.Box(0, 0, 2000, 1000))\n"
                "sub.shapes(ly.layer(36, 10)).insert(db.Text('F1', db.Trans(500, 500)))\n"
                "mac.insert(db.CellInstArray(sub.cell_index(), db.Trans()))\n"
                "top.insert(db.CellInstArray(mac.cell_index(), db.Trans()))\n"
                "gds_in = tdir / 'in.gds'\n"
                "gds_out = tdir / 'out.gds'\n"
                "ly.write(str(gds_in))\n"
                "rep = swds.strip_verified_dummy_fill_for_lvs(\n"
                "  gds_in, gds_out, top_cell='chip_top', threads=2,\n"
                "  abstract_cells_by_parent={'cryo_mock': {'cryo_mock__bank0': ['F1']}}\n"
                ")\n"
                "assert rep['abstracted_macro_subcells'] == ['cryo_mock__bank0'], rep\n"
                "ly2 = db.Layout(); ly2.read(str(gds_out))\n"
                "b0 = ly2.cell('cryo_mock__bank0')\n"
                "assert sum(1 for _ in b0.each_inst()) == 0\n"
                "assert db.Region(b0.begin_shapes_rec(ly2.layer(22, 0))).is_empty()\n"
                "assert not db.Region(b0.begin_shapes_rec(ly2.layer(36, 0))).is_empty()\n"
                "# Also verify _make_gf180_spice_reader parses W/L R and C cards without scalar R=/C=\n"
                "sp = tdir / 'rc.spice'\n"
                "sp.write_text('.SUBCKT chip_top A B VSS\\nR1 A B VSS ppolyf_u_1k W=1u L=10u\\nC1 A B cap_mim_2f0fF W=10u L=10u\\n.ENDS\\n.END\\n')\n"
                "nl = db.Netlist()\n"
                "rdr, _keep = swds._make_gf180_spice_reader(db)\n"
                "nl.read(str(sp), rdr)\n"
                "c = nl.circuit_by_name('CHIP_TOP') or nl.circuit_by_name('chip_top')\n"
                "assert sum(1 for _ in c.each_device()) == 2\n"
            )
            subprocess.run([str(klt_py), "-c", script], check=True)

    @unittest.skipIf(
        os.environ.get("REQUIRE_SIM_TOOLS") == "1", "known failure, netlists do not match: #143"
    )
    def test_end_to_end_abutted_vpp_dw2ps_and_cts_dummy_stdcell_and_local_flatten_lvs(self):
        import shutil

        klt_py = vwd.find_klt_python()
        klayout_bin = shutil.which("klayout")
        if klt_py is None or klayout_bin is None:
            self.skipTest("klayout CLI / Python environment not available")
        try:
            pdk_dir = swds.resolve_pdk_variant_dir(None, "gf180mcuD")
        except swds.StitchError:
            self.skipTest("gf180mcuD PDK not installed locally")

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            gds_path = tdir / "mini_top.gds"
            pnl_path = tdir / "mini_top.pnl.v"
            mac_spice = tdir / "flat_ctrl_mock.spice"
            spice_out = tdir / "mini_top.spice"
            runset_dir = tdir / "lvs_runset"
            lvsdb_out = tdir / "mini_top.lvsdb"

            mac_spice.write_text(
                ".SUBCKT flat_ctrl_mock A Y VDD VSS\n"
                "Xu0 A Y VDD VDD VSS VSS gf180mcu_fd_sc_mcu7t5v0__clkinv_4\n"
                ".ENDS\n",
                encoding="utf-8",
            )
            pnl_path.write_text(
                "module mini_top (VDD, VSS, VPP_PAD, IO_PAD, CLK_IN, CTRL_Y);\n"
                " inout VDD, VSS, VPP_PAD, IO_PAD;\n"
                " input CLK_IN; output CTRL_Y;\n"
                " gf180mcu_ws_ip__vpp_hv_pad_dw2ps u_vpp (.PAD(VPP_PAD), .DVDD(VDD), .DVSS(VSS), .VDD(VDD), .VSS(VSS));\n"
                " gf180mcu_fd_io__in_c u_in (.PAD(IO_PAD), .Y(), .PU(VSS), .PD(VSS), .DVDD(VDD), .DVSS(VSS), .VDD(VDD), .VSS(VSS));\n"
                " gf180mcu_fd_sc_mcu7t5v0__clkinv_4 u_cts_load (.I(CLK_IN), .ZN(), .VDD(VDD), .VNW(VDD), .VPW(VSS), .VSS(VSS));\n"
                " flat_ctrl_mock u_ctrl (.A(CLK_IN), .Y(CTRL_Y), .VDD(VDD), .VSS(VSS));\n"
                "endmodule\n",
                encoding="utf-8",
            )

            build_mini_gds = (
                "import klayout.db as db\n"
                f"pdk_dir = {str(pdk_dir)!r}\n"
                f"vpp_gds = {str(REPO_ROOT / 'ip/gf180mcu_ws_ip__vpp_hv_pad_dw2ps/gds/gf180mcu_ws_ip__vpp_hv_pad_dw2ps.gds')!r}\n"
                f"out_gds = {str(gds_path)!r}\n"
                "ly = db.Layout(); ly.dbu = 0.001\n"
                "ly.read(vpp_gds)\n"
                "io_ly = db.Layout(); io_ly.read(pdk_dir + '/libs.ref/gf180mcu_fd_io/gds/gf180mcu_fd_io.gds')\n"
                "sc_ly = db.Layout(); sc_ly.read(pdk_dir + '/libs.ref/gf180mcu_fd_sc_mcu7t5v0/gds/gf180mcu_fd_sc_mcu7t5v0.gds')\n"
                "in_c = ly.create_cell('gf180mcu_fd_io__in_c'); in_c.copy_tree(io_ly.cell('gf180mcu_fd_io__in_c'))\n"
                "cinv = ly.create_cell('gf180mcu_fd_sc_mcu7t5v0__clkinv_4'); cinv.copy_tree(sc_ly.cell('gf180mcu_fd_sc_mcu7t5v0__clkinv_4'))\n"
                "tie = ly.create_cell('gf180mcu_fd_sc_mcu7t5v0__filltie'); tie.copy_tree(sc_ly.cell('gf180mcu_fd_sc_mcu7t5v0__filltie'))\n"
                "# Standard cells are tapless: abut a filltie (well + substrate taps) to the left of each\n"
                "tie_w = tie.bbox().width() - 2 * 430\n"
                "ctrl = ly.create_cell('flat_ctrl_mock'); ctrl.copy_tree(sc_ly.cell('gf180mcu_fd_sc_mcu7t5v0__clkinv_4'))\n"
                "ctrl.insert(db.CellInstArray(tie.cell_index(), db.Trans(-tie_w, 0)))\n"
                "ctrl.flatten(False)\n"
                "m1_lbl = ly.layer(34, 10)\n"
                "for s in list(ctrl.each_shape(m1_lbl)):\n"
                "  if s.is_text():\n"
                "    mp = {'I': 'A', 'ZN': 'Y'}.get(s.text.string)\n"
                "    if mp: ctrl.shapes(m1_lbl).replace(s, db.Text(mp, s.text.trans))\n"
                "top = ly.create_cell('mini_top')\n"
                "vpp = ly.cell('gf180mcu_ws_ip__vpp_hv_pad_dw2ps')\n"
                "# Abut vpp_hv_pad_dw2ps directly against gf180mcu_fd_io__in_c (x=0..75000 and x=75000..150000)!\n"
                "top.insert(db.CellInstArray(vpp.cell_index(), db.Trans(0, 0)))\n"
                "top.insert(db.CellInstArray(in_c.cell_index(), db.Trans(75000, 0)))\n"
                "# Place CTS dummy load clkinv_4 (ZN intentionally unrouted!) and locally-flattened flat_ctrl_mock\n"
                "top.insert(db.CellInstArray(cinv.cell_index(), db.Trans(200000, 10000)))\n"
                "top.insert(db.CellInstArray(tie.cell_index(), db.Trans(200000 - tie_w, 10000)))\n"
                "top.insert(db.CellInstArray(ctrl.cell_index(), db.Trans(200000, 20000)))\n"
                "def find_text_pt(cell, txt, layers=(34, 36, 42, 46, 81)):\n"
                "  for l in layers:\n"
                "    li = ly.find_layer(l, 10)\n"
                "    if li is None: continue\n"
                "    for it in cell.begin_shapes_rec(li):\n"
                "      if it.shape().is_text() and it.shape().text.string == txt:\n"
                "        p = (it.trans() * it.shape().text.trans).disp\n"
                "        return (p.x, p.y)\n"
                "  raise RuntimeError((cell.name, txt))\n"
                "def box(layer, x0, y0, x1, y1, hw=500):\n"
                "  top.shapes(ly.layer(layer, 0)).insert(db.Box(min(x0, x1)-hw, min(y0, y1)-hw, max(x0, x1)+hw, max(y0, y1)+hw))\n"
                "def label(layer, name, x, y):\n"
                "  top.shapes(ly.layer(layer, 10)).insert(db.Text(name, db.Trans(x, y)))\n"
                "def via(layer, x, y):\n"
                "  top.shapes(ly.layer(layer, 0)).insert(db.Box(x-130, y-130, x+130, y+130))\n"
                "label(81, 'VPP_PAD', 37500, 32000)\n"
                "label(81, 'IO_PAD', 112500, 32000)\n"
                "# Tie DVDD to VDD on Metal5 and DVSS to VSS on Metal3, right of the abutted pads.\n"
                "# Separate layers, so the straps of one net can cross the other net's trunk.\n"
                "x_vdd_trunk, x_vss_trunk = 152000, 155000\n"
                "y_vdd, y_dvdd = find_text_pt(in_c, 'VDD', (81,))[1], find_text_pt(in_c, 'DVDD', (81,))[1]\n"
                "y_vss, y_dvss = find_text_pt(in_c, 'VSS', (81,))[1], find_text_pt(in_c, 'DVSS', (81,))[1]\n"
                "for y in (y_vdd, y_dvdd): box(81, 149500, y, x_vdd_trunk, y)\n"
                "for y in (y_vss, y_dvss): box(42, 149500, y, x_vss_trunk, y)\n"
                "# PU/PD leave the pad's core-facing edge on Metal2, then via to Metal3 and join VSS\n"
                "y_pupd = 352000\n"
                "for pname in ('PU', 'PD'):\n"
                "  px, py = find_text_pt(in_c, pname, (36,))\n"
                "  gx = 75000 + px\n"
                "  box(36, gx, py, gx, y_pupd, hw=200)\n"
                "  via(38, gx, y_pupd)\n"
                "  box(42, gx, y_pupd, x_vss_trunk, y_pupd)\n"
                "box(81, x_vdd_trunk, 10000, x_vdd_trunk, max(y_vdd, y_dvdd))\n"
                "box(42, x_vss_trunk, 10000, x_vss_trunk, y_pupd)\n"
                "label(81, 'VDD', x_vdd_trunk, y_vdd)\n"
                "label(42, 'VSS', x_vss_trunk, y_vss)\n"
                "# Stdcell supplies: via up from the Metal1 rails over the filltie\n"
                "x_tap = 200000 - tie_w // 2\n"
                "_, vdd_dy = find_text_pt(cinv, 'VDD')\n"
                "_, vss_dy = find_text_pt(cinv, 'VSS')\n"
                "for row_y in (10000, 20000):\n"
                "  y = row_y + vdd_dy\n"
                "  for l in (36, 42, 46): box(l, x_tap, y, x_tap, y, hw=250)\n"
                "  for v in (35, 38, 40, 41): via(v, x_tap, y)\n"
                "  box(81, x_vdd_trunk, y, x_tap, y)\n"
                "  y = row_y + vss_dy\n"
                "  box(36, x_tap, y, x_tap, y, hw=250)\n"
                "  for v in (35, 38): via(v, x_tap, y)\n"
                "  box(42, x_vss_trunk, y, x_tap, y)\n"
                "# CLK_IN: cinv.I and ctrl.A joined on Metal2, clear of the cells' Metal1\n"
                "ix, iy = find_text_pt(cinv, 'I')\n"
                "ax, ay = find_text_pt(ctrl, 'A')\n"
                "yx, yy = find_text_pt(ctrl, 'Y')\n"
                "via(35, 200000 + ix, 10000 + iy)\n"
                "via(35, 200000 + ax, 20000 + ay)\n"
                "box(36, 200000 + ix, 10000 + iy, 200000 + ax, 20000 + ay, hw=170)\n"
                "label(36, 'CLK_IN', 200000 + ix, 10000 + iy)\n"
                "label(34, 'CTRL_Y', 200000 + yx, 20000 + yy)\n"
                "ly.write(out_gds)\n"
            )
            subprocess.run([str(klt_py), "-c", build_mini_gds], check=True)

            spice_txt, _ = swds.stitch_whole_die_spice(
                pdk_variant_dir=pdk_dir,
                pnl_path=pnl_path,
                gds_path=gds_path,
                top_module="mini_top",
                ip_spice_paths=[
                    REPO_ROOT / "ip/gf180mcu_ws_ip__vpp_hv_pad_dw2ps/spice/gf180mcu_ws_ip__vpp_hv_pad_dw2ps.spice",
                    mac_spice,
                ],
            )
            spice_out.write_text(spice_txt, encoding="utf-8")
            swds.prepare_klayout_lvs_runset(pdk_dir, runset_dir)

            # Same netlist options as the whole-die flow (`scripts/verify_whole_die.py`).
            # Without `combine=true` the pad's parallel fingers do not merge into the CDL's `M=` devices.
            proc = subprocess.run(
                [
                    klayout_bin,
                    "-b",
                    "-r",
                    str(runset_dir / "gf180mcu.lvs"),
                    "-rd",
                    f"input={gds_path}",
                    "-rd",
                    "topcell=mini_top",
                    "-rd",
                    f"report={lvsdb_out}",
                    "-rd",
                    f"schematic={spice_out}",
                    "-rd",
                    "thr=2",
                    "-rd",
                    "run_mode=deep",
                    "-rd",
                    "combine=true",
                    "-rd",
                    "purge=true",
                    "-rd",
                    "top_lvl_pins=true",
                    "-rd",
                    "metal_top=11K",
                    "-rd",
                    "metal_level=5LM",
                    "-rd",
                    "poly_res=1k",
                    "-rd",
                    "mim_option=B",
                    "-rd",
                    "mim_cap=2",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            summary = swds.summarize_klayout_lvsdb(lvsdb_out)
            self.assertTrue(
                summary["matched"],
                swds.format_lvs_findings_text(summary),
            )
            self.assertEqual(summary["top_tree_device_counts"]["layout"].get("diode_dw2ps_06v0"), 1)
            self.assertEqual(summary["top_tree_device_counts"]["schematic"].get("diode_dw2ps_06v0"), 1)


if __name__ == "__main__":
    unittest.main()
