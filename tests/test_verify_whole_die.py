# SPDX-License-Identifier: Apache-2.0
"""Unit tests for ``scripts/verify_whole_die.py``.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "verify_whole_die.py"

_spec = importlib.util.spec_from_file_location("verify_whole_die", SCRIPT_PATH)
vwd = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = vwd
_spec.loader.exec_module(vwd)


SAMPLE_LIB_SPICE = """\
* Sample library subckts
.SUBCKT gf180mcu_fd_io__dvdd DVDD DVSS VDD VSS
.ENDS

.SUBCKT gf180mcu_fd_io__dvss DVDD DVSS VDD VSS
.ENDS

.SUBCKT gf180mcu_fd_io__in_s DVDD DVSS PAD PD PU VDD VSS Y
M0 Y PAD VSS VSS nfet_06v0 W=3u L=0.7u
M1 Y PAD VDD VDD pfet_06v0 W=6u L=0.7u
.ENDS

.SUBCKT gf180mcu_ws_ip__bare_hv_pad PAD DVDD DVSS VDD VSS
.ENDS

.SUBCKT gf180mcu_ws_ip__vpp_hv_pad_dw2ps PAD DVDD DVSS VDD VSS
D0 VSS PAD diode_dw2ps_06v0 m=1.0 AREA=1024e-12 PJ=128e-6
.ENDS

.SUBCKT gf180mcu_fd_sc_mcu7t5v0__inv_1 I ZN VDD VNW VPW VSS
M0 ZN I VSS VPW nfet_05v0 W=0.8u L=0.6u
M1 ZN I VDD VNW pfet_05v0 W=1.2u L=0.6u
.ENDS
"""

SAMPLE_MACRO_SPICE = """\
* Transistor-level antifuse & charge-pump macros (never blackboxed!)
.SUBCKT antifuse_macro VDD VSS VPP CLK_I OUT_O
M0 OUT_O CLK_I VSS VSS nfet_06v0 W=2u L=0.7u
M1 OUT_O CLK_I VPP VPP pfet_06v0 W=4u L=0.7u
.ENDS

.SUBCKT charge_pump_macro VDD VSS PUMP_OUT EN_I
M0 PUMP_OUT EN_I VDD VDD pfet_06v0 W=4u L=0.7u
.ENDS
"""

SAMPLE_PNL_V = r"""
module chip_core (
    VDD,
    VSS,
    clk,
    vpp_pad,
    pump_pad
);
    inout VDD;
    inout VSS;
    input clk;
    inout vpp_pad;
    inout pump_pad;

    wire clk_n;
    wire af_out;

    gf180mcu_fd_sc_mcu7t5v0__inv_1 u_inv (
        .I(clk),
        .ZN(clk_n),
        .VDD(VDD),
        .VNW(VDD),
        .VPW(VSS),
        .VSS(VSS)
    );

    antifuse_macro u_af (
        .VDD(VDD),
        .VSS(VSS),
        .VPP(vpp_pad),
        .CLK_I(clk_n),
        .OUT_O(af_out)
    );

    charge_pump_macro u_cp (
        .VDD(VDD),
        .VSS(VSS),
        .PUMP_OUT(pump_pad),
        .EN_I(af_out)
    );
endmodule

module chip_top (
    VDD,
    VSS,
    DVDD,
    DVSS,
    clk_PAD,
    hv_PAD
);
    inout VDD;
    inout VSS;
    inout DVDD;
    inout DVSS;
    inout clk_PAD;
    inout [1:0] hv_PAD;

    wire clk_PAD2CORE;

    assign VDD = DVDD;
    assign VSS = DVSS;

    gf180mcu_fd_io__dvdd \dvdd_pads[0].pad  (
        .DVDD(DVDD), .DVSS(DVSS), .VDD(VDD), .VSS(VSS)
    );
    gf180mcu_fd_io__dvss \dvss_pads[0].pad  (
        .DVDD(DVDD), .DVSS(DVSS), .VDD(VDD), .VSS(VSS)
    );
    gf180mcu_fd_io__in_s clk_pad (
        .DVDD(DVDD), .DVSS(DVSS), .VDD(VDD), .VSS(VSS),
        .PAD(clk_PAD), .Y(clk_PAD2CORE), .PU(VSS), .PD(VSS)
    );
    gf180mcu_ws_ip__vpp_hv_pad_dw2ps \bidir[14].pad  (
        .DVDD(DVDD), .DVSS(DVSS), .VDD(VDD), .VSS(VSS),
        .PAD(hv_PAD[0])
    );
    gf180mcu_ws_ip__bare_hv_pad \bidir[21].pad  (
        .DVDD(DVDD), .DVSS(DVSS), .VDD(VDD), .VSS(VSS),
        .PAD(hv_PAD[1])
    );

    chip_core i_chip_core (
        .VDD(VDD),
        .VSS(VSS),
        .clk(clk_PAD2CORE),
        .vpp_pad(hv_PAD[0]),
        .pump_pad(hv_PAD[1])
    );

    gf180mcu_ws_ip__logo wafer_space_logo ();
    gf180mcu_ws_ip__qrcode_id qrcode_id ();
endmodule
"""


class VerilogToSpiceAssemblyAndFaultTest(unittest.TestCase):
    def test_parses_vpp_hv_pad_dw2ps_lef_and_real_spice(self):
        lef_path = (
            REPO_ROOT
            / "ip"
            / "gf180mcu_ws_ip__vpp_hv_pad_dw2ps"
            / "lef"
            / "gf180mcu_ws_ip__vpp_hv_pad_dw2ps.lef"
        )
        macros = vwd.parse_lef_macros(lef_path.read_text(encoding="utf-8"))
        self.assertIn("gf180mcu_ws_ip__vpp_hv_pad_dw2ps", macros)
        m = macros["gf180mcu_ws_ip__vpp_hv_pad_dw2ps"]
        self.assertEqual(m.size_um, (75.0, 350.0))
        self.assertEqual(set(m.pins), {"PAD", "DVDD", "DVSS", "VDD", "VSS"})
        self.assertGreaterEqual(len(m.pins["PAD"]), 9)

        spice_path = (
            REPO_ROOT
            / "ip"
            / "gf180mcu_ws_ip__vpp_hv_pad_dw2ps"
            / "spice"
            / "gf180mcu_ws_ip__vpp_hv_pad_dw2ps.spice"
        )
        headers = vwd.parse_spice_subckt_headers(spice_path.read_text(encoding="utf-8"))
        self.assertEqual(
            headers["gf180mcu_ws_ip__vpp_hv_pad_dw2ps"],
            ["PAD", "DVDD", "DVSS", "VDD", "VSS"],
        )

    def test_assembles_hierarchical_padring_core_and_macro_cdls_with_vpp_dw2ps(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            lib_sp = tdir / "lib.spice"
            mac_sp = tdir / "macros.cdl"
            pnl_v = tdir / "chip_top.pnl.v"
            lib_sp.write_text(SAMPLE_LIB_SPICE, encoding="utf-8")
            mac_sp.write_text(SAMPLE_MACRO_SPICE, encoding="utf-8")
            pnl_v.write_text(SAMPLE_PNL_V, encoding="utf-8")

            out = vwd.assemble_reference_spice(
                [pnl_v],
                [lib_sp],
                [mac_sp],
                top_module="chip_top",
                inline_includes=True,
            )
            # DVDD/DVSS aliases collapse cleanly onto VDD/VSS
            self.assertIn(".SUBCKT chip_top VDD VSS clk_PAD hv_PAD[1] hv_PAD[0]", out)
            self.assertIn(
                "Xbidir[14].pad hv_PAD[0] VDD VSS VDD VSS gf180mcu_ws_ip__vpp_hv_pad_dw2ps",
                out,
            )
            self.assertIn(
                "Xbidir[21].pad hv_PAD[1] VDD VSS VDD VSS gf180mcu_ws_ip__bare_hv_pad",
                out,
            )
            self.assertIn("Xu_af VDD VSS vpp_pad clk_n af_out antifuse_macro", out)
            self.assertIn("Xu_cp VDD VSS pump_pad af_out charge_pump_macro", out)
            self.assertIn("D0 VSS PAD diode_dw2ps_06v0 m=1.0 AREA=1024e-12 PJ=128e-6", out)
            self.assertNotIn("wafer_space_logo", out)
            self.assertNotIn("qrcode_id", out)

            # Open-pin fault injection negative control
            broken = vwd.assemble_reference_spice(
                [pnl_v],
                [lib_sp],
                [mac_sp],
                top_module="chip_top",
                inline_includes=True,
                break_pin=("bidir[14].pad", "PAD"),
            )
            self.assertIn(
                "Xbidir[14].pad __open_fault_bidir[14].pad_PAD VDD VSS VDD VSS gf180mcu_ws_ip__vpp_hv_pad_dw2ps",
                broken,
            )
            # Other pad stays untouched
            self.assertIn(
                "Xbidir[21].pad hv_PAD[1] VDD VSS VDD VSS gf180mcu_ws_ip__bare_hv_pad",
                broken,
            )

            # Short-net fault injection negative control
            shorted = vwd.assemble_reference_spice(
                [pnl_v],
                [lib_sp],
                [mac_sp],
                top_module="chip_top",
                inline_includes=True,
                short_nets=("hv_PAD[0]", "VSS"),
            )
            self.assertIn(
                "Xbidir[14].pad VSS VDD VSS VDD VSS gf180mcu_ws_ip__vpp_hv_pad_dw2ps",
                shorted,
            )

            with self.assertRaises(vwd.SignoffError):
                vwd.assemble_reference_spice(
                    [pnl_v],
                    [lib_sp],
                    [mac_sp],
                    break_pin=("nonexistent_inst", "PAD"),
                )


class WholeDiePhysicalAndLvsAuditTest(unittest.TestCase):
    """End-to-end physical GDS & transistor-level LVS tests using KLayout Python."""

    @classmethod
    def setUpClass(cls):
        cls.klt_py = vwd.find_klt_python()
        if cls.klt_py is None:
            raise unittest.SkipTest("klayout Python environment not available")

    def _build_synthetic_die(self, tdir: Path, fault: str = "none") -> tuple[Path, Path]:
        """Use klt's Python to construct a synthetic die GDS + golden COB mask GDS."""
        builder = textwrap.dedent(
            f"""\
            from pathlib import Path
            import klayout.db as db

            tdir = Path({str(tdir)!r})
            fault = {fault!r}

            def make_pad_cell(ly, name, with_dw2ps=False, break_core_pin=False):
                c = ly.create_cell(name)
                c.shapes(ly.layer(0, 0)).insert(db.Box(0, 0, 75000, 350000))
                if not (fault == "missing_pad_opening" and with_dw2ps):
                    c.shapes(ly.layer(37, 0)).insert(db.Box(7500, 2000, 67500, 62000))
                # Bondpad Metal5 -> Via4..Via2 -> Metal2 trunk reaching y=350 um
                for ld in ((81, 0), (41, 0), (46, 0), (40, 0), (42, 0), (38, 0)):
                    c.shapes(ly.layer(*ld)).insert(db.Box(7500, 2000, 67500, 62000))
                y_top = 300000 if break_core_pin else 350000
                c.shapes(ly.layer(36, 0)).insert(db.Box(26700, 2000, 29240, y_top))
                if with_dw2ps:
                    c.shapes(ly.layer(12, 0)).insert(db.Box(21500, 150000, 53500, 182000))
                    c.shapes(ly.layer(153, 51)).insert(db.Box(21500, 150000, 53500, 182000))
                return c

            ly = db.Layout()
            ly.dbu = 0.001
            top = ly.create_cell("chip_top")

            c_vdd = make_pad_cell(ly, "gf180mcu_fd_io__dvdd")
            c_vss = make_pad_cell(ly, "gf180mcu_fd_io__dvss")
            c_vpp = make_pad_cell(ly, "gf180mcu_ws_ip__vpp_hv_pad_dw2ps", with_dw2ps=True, break_core_pin=(fault == "hv_open_core_pin"))
            c_hv = make_pad_cell(ly, "gf180mcu_ws_ip__bare_hv_pad")
            c_asig = make_pad_cell(ly, "gf180mcu_fd_io__asig_5p0")

            # Sealring 37/0 trench
            seal = ly.create_cell("sealring")
            seal.shapes(ly.layer(37, 0)).insert(
                db.Region(db.Box(3000, 3000, 3929000, 5119000)) - db.Region(db.Box(15000, 15000, 3917000, 5107000))
            )
            top.insert(db.CellInstArray(seal.cell_index(), db.Trans()))

            if fault == "spurious_core_pad":
                top.shapes(ly.layer(37, 0)).insert(db.Box(1000000, 1000000, 1060000, 1060000))

            # Place 9 pads total:
            # South: 2 VDD pads (x=600, x=900), 2 VSS pads (x=1200, x=1500)
            # East (r90 at x=3906 -> bbox x=3556..3906): order 1=VDD, 2=VSS, 3=VPP(dw2ps), 4=HV(bare)
            # North (r180 at y=5096 -> bbox y=4746..5096): 3 guarded pads (F1, S1, GUARD)
            placements = [
                (c_vdd, db.Trans(0, False, 600000, 26000), "VDD"),
                (c_vdd, db.Trans(0, False, 900000, 26000), "VDD"),
                (c_vss, db.Trans(0, False, 1200000, 26000), "VSS"),
                (c_vss, db.Trans(0, False, 1500000, 26000), "VSS"),
                (c_vpp, db.Trans(1, False, 3906000, 900000), "hv_PAD[0]"),
                (c_hv, db.Trans(1, False, 3906000, 1200000), "hv_PAD[1]"),
                (c_asig, db.Trans(2, False, 875000, 5096000), "F1"),
                (c_asig, db.Trans(2, False, 1175000, 5096000), "S1"),
                (c_asig, db.Trans(2, False, 1475000, 5096000), "GUARD"),
            ]
            pad_exits = {{}}
            for cell, tr, lbl in placements:
                inst = top.insert(db.CellInstArray(cell.cell_index(), tr))
                pbox = tr * db.Box(7500, 2000, 67500, 62000)
                top.shapes(ly.layer(81, 10)).insert(db.Text(lbl, db.Trans(pbox.center())))
                exit_pt = tr * db.Point(27970, 349500)
                pad_exits.setdefault(lbl, []).append(exit_pt)

            # Core VDD (Metal3/Metal4) & VSS rings inside CORE_AREA [442..3490, 442..4680]
            top.shapes(ly.layer(42, 0)).insert(db.Box(500000, 500000, 3400000, 520000))  # VDD M3 bar
            top.shapes(ly.layer(42, 0)).insert(db.Box(500000, 550000, 3400000, 570000))  # VSS M3 bar

            # Connect VDD pads to VDD M3 bar (skip second VDD pad if fault == 'vdd_open')
            for idx, pt in enumerate(pad_exits["VDD"]):
                if fault == "vdd_open" and idx == 1:
                    continue
                top.shapes(ly.layer(36, 0)).insert(db.Box(pt.x - 1000, pt.y - 1000, pt.x + 1000, 520000))
                top.shapes(ly.layer(38, 0)).insert(db.Box(pt.x - 500, 505000, pt.x + 500, 515000))

            for pt in pad_exits["VSS"]:
                top.shapes(ly.layer(36, 0)).insert(db.Box(pt.x - 1000, pt.y - 1000, pt.x + 1000, 570000))
                top.shapes(ly.layer(38, 0)).insert(db.Box(pt.x - 500, 555000, pt.x + 500, 565000))

            if fault == "vdd_vss_short":
                top.shapes(ly.layer(42, 0)).insert(db.Box(700000, 500000, 710000, 570000))

            if fault == "guarded_short":
                p1, p2 = pad_exits["F1"][0], pad_exits["GUARD"][0]
                top.shapes(ly.layer(36, 0)).insert(db.Box(min(p1.x, p2.x), p1.y - 1000, max(p1.x, p2.x), p1.y + 1000))

            if fault == "hv_vss_short":
                pv = pad_exits["hv_PAD[0]"][0]
                top.shapes(ly.layer(36, 0)).insert(db.Box(3390000, 550000, pv.x + 1000, pv.y + 1000))
                top.shapes(ly.layer(38, 0)).insert(db.Box(3392000, 555000, 3398000, 565000))

            # Place two core macros inside CORE_AREA [442, 442, 3490, 4680]
            def make_core_macro(name):
                mc = ly.create_cell(name)
                mc.shapes(ly.layer(0, 0)).insert(db.Box(0, 0, 200000, 200000))
                # Pins: VDD (y=10um), VSS (y=30um), SIG (x=200um, y=100um) on Metal3 (42/0 + 42/10)
                mc.shapes(ly.layer(42, 0)).insert(db.Box(0, 5000, 20000, 15000))
                mc.shapes(ly.layer(42, 10)).insert(db.Text("VDD", db.Trans(10000, 10000)))
                mc.shapes(ly.layer(42, 0)).insert(db.Box(0, 25000, 20000, 35000))
                mc.shapes(ly.layer(42, 10)).insert(db.Text("VSS", db.Trans(10000, 30000)))
                mc.shapes(ly.layer(42, 0)).insert(db.Box(180000, 95000, 200000, 105000))
                mc.shapes(ly.layer(42, 10)).insert(db.Text("SIG", db.Trans(190000, 100000)))
                return mc

            m_af = make_core_macro("antifuse_macro")
            m_cp = make_core_macro("charge_pump_macro")

            af_x = 300000 if fault == "macro_outside_core" else 1000000
            af_y = 800000
            cp_x = 1100000 if fault == "macro_overlap" else 1500000
            cp_y = 800000 if fault == "macro_overlap" else 1300000

            top.insert(db.CellInstArray(m_af.cell_index(), db.Trans(af_x, af_y)))
            top.insert(db.CellInstArray(m_cp.cell_index(), db.Trans(cp_x, cp_y)))

            # Route VDD, VSS, and SIG for both core macros
            for mx, my, hv_lbl in ((af_x, af_y, "hv_PAD[0]"), (cp_x, cp_y, "hv_PAD[1]")):
                # VDD strap to y=510000 on M4 + Via3
                top.shapes(ly.layer(46, 0)).insert(db.Box(mx + 5000, 505000, mx + 15000, my + 15000))
                top.shapes(ly.layer(40, 0)).insert(db.Box(mx + 8000, 508000, mx + 12000, 512000))
                top.shapes(ly.layer(40, 0)).insert(db.Box(mx + 8000, my + 8000, mx + 12000, my + 12000))
                # VSS strap to y=560000 on M4 + Via3
                top.shapes(ly.layer(46, 0)).insert(db.Box(mx + 25000, 555000, mx + 35000, my + 35000))
                top.shapes(ly.layer(42, 0)).insert(db.Box(mx + 15000, my + 25000, mx + 35000, my + 35000))
                top.shapes(ly.layer(40, 0)).insert(db.Box(mx + 28000, 558000, mx + 32000, 562000))
                top.shapes(ly.layer(40, 0)).insert(db.Box(mx + 28000, my + 28000, mx + 32000, my + 32000))
                # SIG route to HV pad exit unless fault == 'macro_unrouted_pin' on antifuse_macro
                if fault == "macro_unrouted_pin" and hv_lbl == "hv_PAD[0]":
                    continue
                hv_pt = pad_exits[hv_lbl][0]
                top.shapes(ly.layer(42, 0)).insert(db.Box(mx + 190000, my + 95000, hv_pt.x + 1000, my + 105000))
                top.shapes(ly.layer(36, 0)).insert(db.Box(hv_pt.x - 1000, min(my + 95000, hv_pt.y - 1000), hv_pt.x + 1000, max(my + 105000, hv_pt.y + 1000)))
                top.shapes(ly.layer(38, 0)).insert(db.Box(hv_pt.x - 500, my + 98000, hv_pt.x + 500, my + 102000))

            die_gds = tdir / f"die_{{fault}}.gds"
            ly.write(str(die_gds))

            # Build golden mask GDS from clean 37/0 geometry (9 pads + sealring)
            mly = db.Layout()
            mly.dbu = 0.001
            mtop = mly.create_cell("mask_top")
            mtop.shapes(mly.layer(37, 0)).insert(
                db.Region(db.Box(3000, 3000, 3929000, 5119000)) - db.Region(db.Box(15000, 15000, 3917000, 5107000))
            )
            for _, tr, _ in placements:
                mtop.shapes(mly.layer(37, 0)).insert(tr * db.Box(7500, 2000, 67500, 62000))
            mask_gds = tdir / "golden_mask.gds"
            mly.write(str(mask_gds))
            """
        )
        subprocess.run([str(self.klt_py), "-c", builder], check=True)
        return tdir / f"die_{fault}.gds", tdir / "golden_mask.gds"

    def _run_checker(self, die_gds: Path, mask_gds: Path, report_json: Path, extra_args: list[str] | None = None) -> tuple[int, dict]:
        cmd = [
            str(self.klt_py),
            str(SCRIPT_PATH),
            str(die_gds),
            "--golden-mask",
            str(mask_gds),
            "--expected-pads",
            "9",
            "--expected-power-pads",
            "4",
            "--no-run3-pad-contract",
            "--require-hv-in-core",
            "--json-out",
            str(report_json),
            *(extra_args or []),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        data = json.loads(report_json.read_text(encoding="utf-8")) if report_json.is_file() else {}
        return proc.returncode, data

    def test_clean_die_with_macros_and_transistor_lvs_negative_control_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            die_gds, mask_gds = self._build_synthetic_die(tdir, fault="none")

            # Also assemble SPICE + pre-extracted SPICE to test --run-lvs + --break-pin negative control
            lib_sp = tdir / "lib.spice"
            mac_sp = tdir / "macros.cdl"
            pnl_v = tdir / "chip_top.pnl.v"
            ext_cir = tdir / "extracted.cir"
            lib_sp.write_text(SAMPLE_LIB_SPICE, encoding="utf-8")
            mac_sp.write_text(SAMPLE_MACRO_SPICE, encoding="utf-8")
            pnl_v.write_text(SAMPLE_PNL_V, encoding="utf-8")
            ext_cir.write_text(
                vwd.assemble_reference_spice([pnl_v], [lib_sp], [mac_sp], inline_includes=True),
                encoding="utf-8",
            )

            rc, rep = self._run_checker(
                die_gds,
                mask_gds,
                tdir / "report.json",
                extra_args=[
                    "--pnl",
                    str(pnl_v),
                    "--include-spice",
                    str(lib_sp),
                    "--macro-spice",
                    str(mac_sp),
                    "--assemble-spice",
                    str(tdir / "assembled.spice"),
                    "--break-pin",
                    "bidir[14].pad.PAD",
                    "--run-lvs",
                    "--extracted-netlist",
                    str(ext_cir),
                ],
            )
            self.assertEqual(rc, 0, json.dumps(rep, indent=2))
            self.assertTrue(rep["passed"])
            self.assertEqual(rep["cob_pad_mask"]["xor_area_nm2"], 0.0)
            self.assertEqual(rep["beol_and_macros"]["core_macros"]["count"], 2)
            self.assertTrue(rep["transistor_lvs"]["passed"])
            self.assertTrue(rep["transistor_lvs"]["positive"]["matched"])
            self.assertFalse(rep["transistor_lvs"]["negative_open_control"]["matched"])

    def test_detects_every_physical_fault_class(self):
        fault_expectations = {
            "missing_pad_opening": ("cob_pad_mask", "XOR"),
            "spurious_core_pad": ("cob_pad_mask", "spurious 37/0"),
            "vdd_vss_short": ("beol_and_macros", "CRITICAL SHORT"),
            "vdd_open": ("beol_and_macros", "VDD/DVDD pads split"),
            "hv_open_core_pin": ("beol_and_macros", "disconnected from its core-facing Metal2"),
            "hv_vss_short": ("beol_and_macros", "SHORTED to VSS"),
            "guarded_short": ("beol_and_macros", "Pad-to-pad BEOL short"),
            "macro_outside_core": ("beol_and_macros", "violates CORE_AREA"),
            "macro_overlap": ("beol_and_macros", "Macro-to-macro overlap"),
            "macro_unrouted_pin": ("beol_and_macros", "unrouted/disconnected outside macro bbox"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            for fault, (section, substring) in fault_expectations.items():
                with self.subTest(fault=fault):
                    die_gds, mask_gds = self._build_synthetic_die(tdir, fault=fault)
                    rc, rep = self._run_checker(die_gds, mask_gds, tdir / f"rep_{fault}.json")
                    self.assertEqual(rc, 1, f"Fault {fault!r} did not fail checker: {rep}")
                    self.assertFalse(rep["passed"])
                    joined_errors = "\n".join(rep[section]["errors"])
                    self.assertIn(substring, joined_errors)

    def test_a1_rtl_hv_pad_count_and_macro_supply_names(self):
        self.assertEqual(vwd.load_expected_hv_pads_from_rtl(REPO_ROOT), 9)
        for vdd_pin in ("VDD", "vdd", "vdd33"):
            self.assertIn(vdd_pin, vwd.SUPPLY_VDD_NAMES)
        for vss_pin in ("VSS", "vss"):
            self.assertIn(vss_pin, vwd.SUPPLY_VSS_NAMES)


if __name__ == "__main__":
    unittest.main()
