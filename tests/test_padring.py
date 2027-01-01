# SPDX-License-Identifier: Apache-2.0
"""Tests for the Stage 1 custom 74-pad ring and bare high-voltage pad macro.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used.
"""

import hashlib
import importlib.util
import json
import re
import struct
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PINMAP_SCRIPT = REPO_ROOT / "scripts" / "board_pinmap.py"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from staged_layouts import is_stored, staged_layout, stored  # noqa: E402

_spec = importlib.util.spec_from_file_location("board_pinmap_for_padring", PINMAP_SCRIPT)
board_pinmap = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = board_pinmap
_spec.loader.exec_module(board_pinmap)

SLOT_DEFINES = REPO_ROOT / "src" / "slot_defines.svh"
CHIP_TOP = REPO_ROOT / "src" / "chip_top.sv"
CHIP_CORE = REPO_ROOT / "src" / "chip_core.sv"
LIBRELANE_CONFIG = REPO_ROOT / "librelane" / "config.yaml"
SLOT_YAML = REPO_ROOT / "librelane" / "slots" / "slot_1x1.yaml"
PADS_CSV = REPO_ROOT / "floorplan" / "pads.csv"
BARE_HV_DIR = REPO_ROOT / "ip" / "gf180mcu_ws_ip__bare_hv_pad"
VPP_DW2PS_DIR = REPO_ROOT / "ip" / "gf180mcu_ws_ip__vpp_hv_pad_dw2ps"


def parse_slot_1x1_defines(text: str) -> dict[str, int]:
    match = re.search(r"`ifdef\s+SLOT_1X1\b(.*?)`endif", text, flags=re.DOTALL)
    if not match:
        raise AssertionError("Missing `ifdef SLOT_1X1 block in src/slot_defines.svh")
    defines: dict[str, int] = {}
    for name, value in re.findall(r"`define\s+(NUM_\w+_PADS)\s+(\d+)", match.group(1)):
        defines[name] = int(value)
    return defines


def parse_gds_struct_names(gds_bytes: bytes) -> list[str]:
    """Extract all STRNAME records (record type 0x0606) from a binary GDSII stream."""
    if len(gds_bytes) < 6:
        raise AssertionError("GDS file too short")
    rec_len, rec_type = struct.unpack(">HH", gds_bytes[:4])
    if rec_len != 6 or rec_type != 0x0002:
        raise AssertionError(f"Invalid GDSII HEADER record: len={rec_len} type=0x{rec_type:04x}")
    names: list[str] = []
    pos = 0
    total = len(gds_bytes)
    while pos + 4 <= total:
        length, rtype = struct.unpack(">HH", gds_bytes[pos : pos + 4])
        if length < 4 or pos + length > total:
            raise AssertionError(f"Malformed GDSII record at byte {pos}")
        if rtype == 0x0606:
            raw = gds_bytes[pos + 4 : pos + length].rstrip(b"\x00")
            names.append(raw.decode("ascii"))
        pos += length
    return names


def _ibm_float64(raw8: bytes) -> float:
    if raw8 == b"\x00" * 8:
        return 0.0
    sign = -1.0 if (raw8[0] & 0x80) else 1.0
    exp = (raw8[0] & 0x7F) - 64
    mant = int.from_bytes(raw8[1:8], "big") / float(1 << 56)
    return sign * mant * (16.0**exp)


def parse_gds_cell_layer_bbox_um(
    gds_bytes: bytes, cell_name: str, target_layer: int = 0, target_dt: int = 0
) -> tuple[float, float, float, float] | None:
    """Pure-stdlib GDSII parser returning `(x0, y0, x1, y1)` in um for direct shapes on `(layer, dt)` in `cell_name`."""
    dbu_um = 0.001
    cur_cell: str | None = None
    in_elem = False
    elem_layer: int | None = None
    elem_dt: int | None = None
    elem_pts: list[tuple[int, int]] = []
    xs: list[int] = []
    ys: list[int] = []

    pos = 0
    total = len(gds_bytes)
    while pos + 4 <= total:
        length, rtype = struct.unpack(">HH", gds_bytes[pos : pos + 4])
        payload = gds_bytes[pos + 4 : pos + length]
        pos += length
        if rtype == 0x0305 and len(payload) == 16:
            dbu_um = _ibm_float64(payload[8:16]) * 1e6
        elif rtype == 0x0606:
            cur_cell = payload.rstrip(b"\x00").decode("ascii")
        elif rtype == 0x0700:
            cur_cell = None
        elif rtype in (0x0800, 0x2D00):
            in_elem = True
            elem_layer = None
            elem_dt = 0
            elem_pts = []
        elif in_elem and rtype == 0x0D02 and len(payload) == 2:
            (elem_layer,) = struct.unpack(">h", payload)
        elif in_elem and rtype in (0x0E02, 0x2E02) and len(payload) == 2:
            (elem_dt,) = struct.unpack(">h", payload)
        elif in_elem and rtype == 0x1003 and len(payload) >= 8:
            coords = struct.unpack(f">{len(payload) // 4}i", payload)
            elem_pts = list(zip(coords[0::2], coords[1::2]))
        elif in_elem and rtype == 0x1100:
            if cur_cell == cell_name and elem_layer == target_layer and elem_dt == target_dt and elem_pts:
                xs.extend(p[0] for p in elem_pts)
                ys.extend(p[1] for p in elem_pts)
            in_elem = False

    if not xs:
        return None
    return (min(xs) * dbu_um, min(ys) * dbu_um, max(xs) * dbu_um, max(ys) * dbu_um)


def assert_staged_gds_is_prefixed(test: unittest.TestCase, macro: str) -> None:
    """The staged GDS of `macro` is the revision its provenance names, and every subcell is prefixed.

    The bytes come from the tree for a layout that stays in Git, and from the artifact
    store, after custody, for one held there (`tests/staged_layouts.py`)."""
    prov = json.loads((REPO_ROOT / "ip" / macro / "provenance.json").read_text(encoding="utf-8"))
    gds_path = staged_layout(f"ip/{macro}/gds/{macro}.gds")
    test.assertTrue(gds_path.is_file(), f"Missing staged view: {gds_path}")
    gds_bytes = gds_path.read_bytes()
    test.assertEqual(
        hashlib.sha256(gds_bytes).hexdigest(),
        prov["generated_outputs_sha256"][f"gds/{macro}.gds"],
        f"SHA-256 drift in {gds_path}",
    )
    gds_structs = parse_gds_struct_names(gds_bytes)
    test.assertIn(macro, gds_structs)
    for sname in gds_structs:
        if sname != macro:
            test.assertTrue(
                sname.startswith(f"{macro}__"),
                f"Unprefixed subcell {sname!r} in {macro}.gds risks stream-out collision",
            )


class PadringRtlAndTableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ring = board_pinmap.template_ring(SLOT_YAML.read_text(encoding="utf-8"))
        cls.table = board_pinmap.read_pad_table(PADS_CSV)
        cls.by_instance = {row["instance"]: row for row in cls.table.rows}
        cls.defines = parse_slot_1x1_defines(SLOT_DEFINES.read_text(encoding="utf-8"))
        cls.chip_top_text = CHIP_TOP.read_text(encoding="utf-8")

    def test_slot_1x1_pad_counts_sum_to_74_and_match_pads_csv(self):
        self.assertEqual(
            self.defines,
            {
                "NUM_DVDD_PADS": 6,
                "NUM_DVSS_PADS": 8,
                "NUM_VDD_PADS": 2,
                "NUM_VSS_PADS": 2,
                "NUM_INPUT_PADS": 12,
                "NUM_BIDIR_PADS": 13,
                "NUM_ANALOG_PADS": 20,
                "NUM_HV_PADS": 9,
            },
        )
        total = sum(self.defines.values()) + 2  # + clk_pad + rst_n_pad
        self.assertEqual(total, 74)

    def test_chip_top_slot_1x1_instantiates_every_ring_position_with_expected_pad_cell(self):
        bidir_insts = re.findall(r"`INST_BIDIR_PAD\(\\(\S+)\.pad\s*,\s*(\d+)\)", self.chip_top_text)
        analog_insts = re.findall(r"`INST_ANALOG_PAD\(\\(\S+)\.pad\s*,\s*(\d+)\)", self.chip_top_text)
        vpp_dw2ps_insts = re.findall(r"`INST_VPP_HV_PAD_DW2PS\(\\(\S+)\.pad\s*,\s*(\d+)\)", self.chip_top_text)
        bare_hv_insts = re.findall(r"`INST_BARE_HV_PAD\(\\(\S+)\.pad\s*,\s*(\d+)\)", self.chip_top_text)
        hv_insts = vpp_dw2ps_insts + bare_hv_insts

        self.assertEqual(len(bidir_insts), self.defines["NUM_BIDIR_PADS"])
        self.assertEqual(len(analog_insts), self.defines["NUM_ANALOG_PADS"])
        self.assertEqual(len(vpp_dw2ps_insts), 1)
        self.assertEqual(len(bare_hv_insts), self.defines["NUM_HV_PADS"] - 1)
        self.assertEqual(len(hv_insts), self.defines["NUM_HV_PADS"])

        # Only VPP (east 3, bidir[14]) uses gf180mcu_ws_ip__vpp_hv_pad_dw2ps (#14);
        # PUMP_OUT (east 12, bidir[21]) and VDDH_I..III / VPROG stay bare_hv_pad.
        self.assertEqual(
            [
                (
                    inst,
                    int(idx),
                    self.by_instance[inst]["side"],
                    self.by_instance[inst]["order"],
                    self.by_instance[inst]["net"],
                )
                for inst, idx in vpp_dw2ps_insts
            ],
            [("bidir[14]", 0, "east", 3, "VPP")],
        )
        self.assertEqual(
            [self.by_instance[inst]["net"] for inst, _ in bare_hv_insts],
            ["VDDH_I", "VDDH_II", "VDDH_III", "VPROG", "PUMP_OUT", "BLG_I_MON", "BLG_II", "BLG_III"],
        )

        self.assertEqual(
            sorted(int(idx) for _, idx in bidir_insts),
            list(range(self.defines["NUM_BIDIR_PADS"])),
        )
        self.assertEqual(
            sorted(int(idx) for _, idx in analog_insts),
            list(range(self.defines["NUM_ANALOG_PADS"])),
        )
        self.assertEqual(
            sorted(int(idx) for _, idx in hv_insts),
            list(range(self.defines["NUM_HV_PADS"])),
        )

        # Verify no duplicate positional instances across the three groups
        seen = [inst for inst, _ in bidir_insts + analog_insts + hv_insts]
        self.assertEqual(len(seen), 42)
        self.assertEqual(len(set(seen)), 42)
        expected_42 = {f"bidir[{i}]" for i in range(40)} | {"analog[0]", "analog[1]"}
        self.assertEqual(set(seen), expected_42)

        # Cross-check all 9 bare above-3.3 V pads (protected from D3 clamping at DVDD = 3.3 V)
        self.assertEqual(
            [
                (
                    self.by_instance[inst]["side"],
                    self.by_instance[inst]["order"],
                    self.by_instance[inst]["net"],
                )
                for inst, _ in hv_insts
            ],
            [
                ("east", 3, "VPP"),
                ("east", 4, "VDDH_I"),
                ("east", 5, "VDDH_II"),
                ("east", 6, "VDDH_III"),
                ("east", 11, "VPROG"),
                ("east", 12, "PUMP_OUT"),
                ("north", 13, "BLG_I_MON"),
                ("north", 15, "BLG_II"),
                ("north", 17, "BLG_III"),
            ],
        )
        for inst, _ in hv_insts:
            row = self.by_instance[inst]
            self.assertIn(row["voltage_class"], {"high_voltage", "analog"}, inst)

        # Cross-check all 20 0..3.3 V asig_5p0 pads
        self.assertEqual(
            {self.by_instance[inst]["net"] for inst, _ in analog_insts},
            {
                "F1",
                "S1",
                "VCLAMP",
                "IREF",
                "GUARD",
                "S4",
                "F4",
                "S3",
                "F3",
                "S2",
                "F2",
                "PLG_I",
                "VSS_ANALOG",
                "PUMP_PGOOD",
                "LEG_VDD",
                "VDDL",
                "PLG_II",
                "PLG_III",
                "ADC_VBIAS",
                "ADC_IN",
            },
        )
        for inst, _ in analog_insts:
            row = self.by_instance[inst]
            self.assertIn(row["voltage_class"], {"analog", "low_current_sense"}, inst)

        # Twelve A.0 spare bidir slots are retyped to analog in the shared two-slot 64-signal pad table (A.4 / B.0)
        two_slot_analog_nets = {
            "ADC_VBIAS",
            "ADC_IN",
            "PUMP_PGOOD",
            "LEG_VDD",
            "VDDL",
            "VSS_ANALOG",
            "BLG_III",
            "PLG_III",
            "BLG_II",
            "PLG_II",
            "BLG_I_MON",
            "PLG_I",
        }
        for inst, _ in bidir_insts:
            row = self.by_instance[inst]
            expected_cls = "analog" if row["net"] in two_slot_analog_nets else "digital"
            self.assertEqual(row["voltage_class"], expected_cls, inst)

    def test_chip_core_wires_a0_digital_spine_without_template_srams(self):
        core_text = CHIP_CORE.read_text(encoding="utf-8")
        for removed in ("sram_0", "sram_1", "sram512x8m8wm1"):
            self.assertNotIn(removed, core_text)
            self.assertNotIn(removed, self.chip_top_text)
            self.assertNotIn(
                removed,
                (REPO_ROOT / "librelane" / "macros" / "macros.yaml").read_text(encoding="utf-8"),
            )
            self.assertNotIn(
                removed,
                (REPO_ROOT / "librelane" / "pdn" / "pdn_cfg.tcl").read_text(encoding="utf-8"),
            )
        for inst in ("sel_reg i_sel_reg", "spi_reg_bridge i_spi_reg_bridge", "cbcm_drive i_cbcm_drive", "freq_counter #("):
            self.assertIn(inst, core_text)
        cfg = LIBRELANE_CONFIG.read_text(encoding="utf-8")
        for sv in (
            "dir::../src/chip_top.sv",
            "dir::../src/chip_core.sv",
            "dir::../src/sel_reg.sv",
            "dir::../src/spi_reg_bridge.sv",
            "dir::../src/freq_counter.sv",
            "dir::../src/cbcm_drive.sv",
        ):
            self.assertIn(sv, cfg)


class BareHvPadMacroAndConfigTest(unittest.TestCase):
    def test_all_macro_views_exist_and_avoid_fd_io_subcell_collisions(self):
        gds_path = BARE_HV_DIR / "gds" / "gf180mcu_ws_ip__bare_hv_pad.gds"
        lef_path = BARE_HV_DIR / "lef" / "gf180mcu_ws_ip__bare_hv_pad.lef"
        vh_path = BARE_HV_DIR / "vh" / "gf180mcu_ws_ip__bare_hv_pad.v"
        lib_path = BARE_HV_DIR / "lib" / "gf180mcu_ws_ip__bare_hv_pad.lib"
        spice_path = BARE_HV_DIR / "spice" / "gf180mcu_ws_ip__bare_hv_pad.spice"
        gen_path = BARE_HV_DIR / "script" / "make_gds.py"

        for path in (gds_path, lef_path, vh_path, lib_path, spice_path, gen_path):
            self.assertTrue(path.is_file(), f"Missing bare HV pad file: {path}")
            self.assertGreater(path.stat().st_size, 0, f"Empty bare HV pad file: {path}")

        structs = parse_gds_struct_names(gds_path.read_bytes())
        self.assertIn("gf180mcu_ws_ip__bare_hv_pad", structs)
        for name in structs:
            if name != "gf180mcu_ws_ip__bare_hv_pad":
                self.assertTrue(
                    name.startswith("gf180mcu_ws_ip__bare_hv_pad__"),
                    f"Unprefixed subcell {name!r} would collide with gf180mcu_fd_io.gds during stream-out",
                )

        lef_text = lef_path.read_text(encoding="utf-8")
        self.assertIn("MACRO gf180mcu_ws_ip__bare_hv_pad", lef_text)
        self.assertIn("CLASS PAD INOUT ;", lef_text)
        self.assertIn("SIZE 75.000 BY 350.000 ;", lef_text)
        self.assertIn("SITE GF_IO_Site ;", lef_text)
        self.assertNotIn("ANTENNADIFFAREA", lef_text)
        for pin in ("PAD", "DVDD", "DVSS", "VDD", "VSS"):
            self.assertRegex(lef_text, rf"\bPIN\s+{pin}\b")

        vh_text = vh_path.read_text(encoding="utf-8")
        self.assertIn("`ifdef USE_POWER_PINS", vh_text)
        for pin in ("PAD", "DVDD", "DVSS", "VDD", "VSS"):
            self.assertRegex(vh_text, rf"\binout\s+{pin}\b")

        # Ensure make_gds.py's embedded Verilog blackbox template matches committed .v
        gen_text = gen_path.read_text(encoding="utf-8")
        self.assertIn("`ifdef USE_POWER_PINS", gen_text)
        for line in vh_text.splitlines():
            check_line = line.replace("gf180mcu_ws_ip__bare_hv_pad", "{MACRO}")
            self.assertIn(check_line, gen_text)

        lib_text = lib_path.read_text(encoding="utf-8")
        self.assertIn('cell ("gf180mcu_ws_ip__bare_hv_pad")', lib_text)
        self.assertIn("pad_cell : true", lib_text)

        spice_text = spice_path.read_text(encoding="utf-8")
        self.assertIn(".SUBCKT gf180mcu_ws_ip__bare_hv_pad PAD DVDD DVSS VDD VSS", spice_text)

    def test_librelane_config_wires_bare_hv_pad_via_extra_views_and_pad_terminals(self):
        cfg = LIBRELANE_CONFIG.read_text(encoding="utf-8")
        expected_refs = (
            "dir::../ip/gf180mcu_ws_ip__bare_hv_pad/lef/gf180mcu_ws_ip__bare_hv_pad.lef",
            "dir::../ip/gf180mcu_ws_ip__bare_hv_pad/gds/gf180mcu_ws_ip__bare_hv_pad.gds",
            "dir::../ip/gf180mcu_ws_ip__bare_hv_pad/vh/gf180mcu_ws_ip__bare_hv_pad.v",
            "dir::../ip/gf180mcu_ws_ip__bare_hv_pad/lib/gf180mcu_ws_ip__bare_hv_pad.lib",
            "dir::../ip/gf180mcu_ws_ip__bare_hv_pad/spice/gf180mcu_ws_ip__bare_hv_pad.spice",
            "- gf180mcu_fd_io__asig_5p0",
            "- gf180mcu_ws_ip__bare_hv_pad",
            "- gf180mcu_ws_ip__bare_hv_pad/PAD",
        )
        for ref in expected_refs:
            self.assertIn(ref, cfg)


class EfuseOtp2x2MacroAndBridgeTest(unittest.TestCase):
    def test_efuse_ctrl_and_array_views_provenance_and_subcell_prefixing(self):
        for macro, expected_size in (
            ("efuse_otp_ctrl", "SIZE 139.400 BY 139.400 ;"),
            ("efuse_otp_array", "SIZE 1131.200 BY 321.440 ;"),
        ):
            mdir = REPO_ROOT / "ip" / macro
            prov_path = mdir / "provenance.json"
            self.assertTrue(prov_path.is_file(), f"Missing provenance manifest: {prov_path}")
            prov = json.loads(prov_path.read_text(encoding="utf-8"))
            self.assertEqual(prov["upstream_repo"], "https://github.com/2AMLogic/gf180-efuse-otp")
            self.assertEqual(prov["upstream_commit"], "a5b59fbdff79b74d90af125a33e0947f120a361c")
            self.assertEqual(prov["upstream_pr"], 556)

            for rel_path, expected_sha in prov["generated_outputs_sha256"].items():
                fpath = mdir / rel_path
                self.assertTrue(fpath.is_file(), f"Missing staged macro view: {fpath}")
                actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
                self.assertEqual(actual_sha, expected_sha, f"SHA-256 drift in {fpath}")

            gds_structs = parse_gds_struct_names((mdir / "gds" / f"{macro}.gds").read_bytes())
            self.assertIn(macro, gds_structs)
            for sname in gds_structs:
                if sname != macro:
                    self.assertTrue(
                        sname.startswith(f"{macro}__"),
                        f"Unprefixed subcell {sname!r} in {macro}.gds risks stream-out collision",
                    )

            lef_text = (mdir / "lef" / f"{macro}.lef").read_text(encoding="utf-8")
            self.assertIn(f"MACRO {macro}", lef_text)
            self.assertIn("ORIGIN 0.000 0.000 ;", lef_text)
            self.assertIn(expected_size, lef_text)

        macros = (REPO_ROOT / "librelane" / "macros" / "macros.yaml").read_text(encoding="utf-8")
        self.assertIn("i_chip_core.i_efuse_ctrl:", macros)
        self.assertIn("i_chip_core.i_efuse_array:", macros)
        self.assertTrue((REPO_ROOT / "src" / "efuse_spi_bridge.sv").is_file())


class AntifuseMacroIntegrationTest(unittest.TestCase):
    def test_antifuse_macro_views_provenance_and_subcell_prefixing(self):
        mdir = REPO_ROOT / "ip" / "antifuse_macro"
        prov_path = mdir / "provenance.json"
        self.assertTrue(prov_path.is_file(), f"Missing provenance manifest: {prov_path}")
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        self.assertEqual(prov["upstream_repo"], "https://github.com/2AMLogic/gf180-antifuse")
        self.assertEqual(prov["upstream_commit"], "834144289910e4c15a025be5702a7879d2e37ae3")
        self.assertEqual(
            prov["upstream_inputs"]["layout/antifuse_macro/antifuse_macro.gds"],
            "48d30424e1ac253d4770509fe357c9e7cfd2c1e21d76a63cfc715fc8f232612b",
        )

        for rel_path, expected_sha in prov["generated_outputs_sha256"].items():
            fpath = mdir / rel_path
            if is_stored(fpath):
                continue  # held by manifest entry, not in the tree: read below through staged_layout()
            self.assertTrue(fpath.is_file(), f"Missing staged antifuse view: {fpath}")
            actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
            self.assertEqual(actual_sha, expected_sha, f"SHA-256 drift in {fpath}")

        lef_text = (mdir / "lef" / "antifuse_macro.lef").read_text(encoding="utf-8")
        self.assertIn("MACRO antifuse_macro", lef_text)
        self.assertIn("ORIGIN 0.000 0.000 ;", lef_text)
        self.assertIn("SIZE 896.000 BY 1274.000 ;", lef_text)

        macros = (REPO_ROOT / "librelane" / "macros" / "macros.yaml").read_text(encoding="utf-8")
        self.assertIn("i_chip_core.i_antifuse:", macros)
        self.assertIn("i_chip_core.i_antifuse VDD VSS VDD VSS", macros)

    def test_antifuse_macro_gds_is_the_staged_revision_with_prefixed_subcells(self):
        assert_staged_gds_is_prefixed(self, "antifuse_macro")


class ChargePumpMacroIntegrationTest(unittest.TestCase):
    def test_charge_pump_macro_views_provenance_and_subcell_prefixing(self):
        mdir = REPO_ROOT / "ip" / "charge_pump_5v_compact_macro"
        prov_path = mdir / "provenance.json"
        self.assertTrue(prov_path.is_file(), f"Missing provenance manifest: {prov_path}")
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        self.assertEqual(prov["upstream_repo"], "https://github.com/2AMLogic/gf180-charge-pump")
        self.assertEqual(prov["upstream_commit"], "9fc926c1c646817ac487e5a736f42dd57213be54")
        self.assertEqual(
            prov["upstream_inputs"]["layout/hv/charge_pump_5v_compact_macro.gds"],
            "8bae2c966de8cbec8b11146b1a98469705bb361ddfb3c74bc10aaacfb99f64a5",
        )

        for rel_path, expected_sha in prov["generated_outputs_sha256"].items():
            fpath = mdir / rel_path
            self.assertTrue(fpath.is_file(), f"Missing staged charge-pump view: {fpath}")
            actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
            self.assertEqual(actual_sha, expected_sha, f"SHA-256 drift in {fpath}")

        gds_structs = parse_gds_struct_names((mdir / "gds" / "charge_pump_5v_compact_macro.gds").read_bytes())
        self.assertIn("charge_pump_5v_compact_macro", gds_structs)
        for sname in gds_structs:
            if sname != "charge_pump_5v_compact_macro":
                self.assertTrue(
                    sname.startswith("charge_pump_5v_compact_macro__"),
                    f"Unprefixed subcell {sname!r} in charge_pump_5v_compact_macro.gds risks stream-out collision",
                )

        lef_text = (mdir / "lef" / "charge_pump_5v_compact_macro.lef").read_text(encoding="utf-8")
        self.assertIn("MACRO charge_pump_5v_compact_macro", lef_text)
        self.assertIn("ORIGIN 0.000 0.000 ;", lef_text)
        self.assertIn("SIZE 558.430 BY 978.120 ;", lef_text)

        macros = (REPO_ROOT / "librelane" / "macros" / "macros.yaml").read_text(encoding="utf-8")
        self.assertIn("i_chip_core.i_charge_pump:", macros)
        self.assertIn("i_chip_core.i_charge_pump VDD VSS vdd vss", macros)


class RfCharBlockIntegrationTest(unittest.TestCase):
    def test_rf_char_block_views_provenance_and_subcell_prefixing(self):
        mdir = REPO_ROOT / "ip" / "rf_char_block"
        prov_path = mdir / "provenance.json"
        self.assertTrue(prov_path.is_file(), f"Missing provenance manifest: {prov_path}")
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        self.assertEqual(prov["upstream_repo"], "https://github.com/2AMLogic/gf180-rf-char")
        self.assertEqual(prov["upstream_commit"], "8394c2bf25ab5226e4238239707cb3c78ea8cc51")
        self.assertEqual(
            prov["upstream_inputs"]["layout/rf_char_mvp/build/rf_char_block.gds"],
            "07153ac1178b92f6aeb3fe3736a4afdc76fe871d4990dcb490c68074c6734e37",
        )

        for rel_path, expected_sha in prov["generated_outputs_sha256"].items():
            fpath = (mdir / rel_path).resolve()
            if is_stored(fpath):
                continue  # held by manifest entry, not in the tree: read below through staged_layout()
            self.assertTrue(fpath.is_file(), f"Missing staged rf-char view: {fpath}")
            actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
            self.assertEqual(actual_sha, expected_sha, f"SHA-256 drift in {fpath}")

        lef_text = (mdir / "lef" / "rf_char_block.lef").read_text(encoding="utf-8")
        self.assertIn("MACRO rf_char_block", lef_text)
        self.assertIn("ORIGIN 0.000 0.000 ;", lef_text)
        self.assertIn("SIZE 1400.000 BY 2200.000 ;", lef_text)
        self.assertNotIn("POLYGON", lef_text)
        for pin in ("meas_en", "cal_en", "rf_osc_out", "dut_sel[0]", "dut_sel[7]", "ro3v3_out", "ro6v0_out"):
            self.assertIn(f"  PIN {pin}\n", lef_text)

        macros = (REPO_ROOT / "librelane" / "macros" / "macros.yaml").read_text(encoding="utf-8")
        self.assertIn("i_chip_core.i_rf_char:", macros)
        self.assertIn("i_chip_core.i_rf_char VDD VSS VDD VSS", macros)
        self.assertTrue((REPO_ROOT / "src" / "rf_sel_reg.sv").is_file())

    def test_rf_char_block_gds_is_the_staged_revision_with_prefixed_subcells(self):
        assert_staged_gds_is_prefixed(self, "rf_char_block")


class VppHvPadDw2psMacroAndConfigTest(unittest.TestCase):
    def test_all_macro_views_exist_and_declare_dw2ps_diode_without_subcell_collisions(self):
        macro = "gf180mcu_ws_ip__vpp_hv_pad_dw2ps"
        gds_path = VPP_DW2PS_DIR / "gds" / f"{macro}.gds"
        lef_path = VPP_DW2PS_DIR / "lef" / f"{macro}.lef"
        vh_path = VPP_DW2PS_DIR / "vh" / f"{macro}.v"
        lib_path = VPP_DW2PS_DIR / "lib" / f"{macro}.lib"
        spice_path = VPP_DW2PS_DIR / "spice" / f"{macro}.spice"
        gen_path = VPP_DW2PS_DIR / "script" / "make_gds.py"

        for path in (gds_path, lef_path, vh_path, lib_path, spice_path, gen_path):
            self.assertTrue(path.is_file(), f"Missing VPP dw2ps pad file: {path}")
            self.assertGreater(path.stat().st_size, 0, f"Empty VPP dw2ps pad file: {path}")

        structs = parse_gds_struct_names(gds_path.read_bytes())
        self.assertIn(macro, structs)
        for name in structs:
            if name != macro:
                self.assertTrue(
                    name.startswith(f"{macro}__"),
                    f"Unprefixed subcell {name!r} would collide with gf180mcu_fd_io.gds during stream-out",
                )

        lef_text = lef_path.read_text(encoding="utf-8")
        self.assertIn(f"MACRO {macro}", lef_text)
        self.assertIn("CLASS PAD INOUT ;", lef_text)
        self.assertIn("SIZE 75.000 BY 350.000 ;", lef_text)
        self.assertIn("SITE GF_IO_Site ;", lef_text)
        self.assertNotIn("ANTENNADIFFAREA", lef_text)
        for pin in ("PAD", "DVDD", "DVSS", "VDD", "VSS"):
            self.assertRegex(lef_text, rf"\bPIN\s+{pin}\b")

        vh_text = vh_path.read_text(encoding="utf-8")
        self.assertIn("`ifdef USE_POWER_PINS", vh_text)
        for pin in ("PAD", "DVDD", "DVSS", "VDD", "VSS"):
            self.assertRegex(vh_text, rf"\binout\s+{pin}\b")

        lib_text = lib_path.read_text(encoding="utf-8")
        self.assertIn(f'cell ("{macro}")', lib_text)
        self.assertIn("pad_cell : true", lib_text)

        spice_text = spice_path.read_text(encoding="utf-8")
        self.assertIn(f".SUBCKT {macro} PAD DVDD DVSS VDD VSS", spice_text)
        self.assertRegex(
            spice_text,
            re.compile(r"^D\w+\s+VSS\s+PAD\s+diode_dw2ps_06v0\s+.*AREA=1024e-12\s+PJ=128e-6\b", re.MULTILINE),
        )
        # Must not claim ESD protection per issue #14
        self.assertIn("No positive-strike ESD claim", spice_text)

    def test_librelane_config_and_cocotb_wire_vpp_hv_pad_dw2ps(self):
        cfg = LIBRELANE_CONFIG.read_text(encoding="utf-8")
        expected_refs = (
            "dir::../ip/gf180mcu_ws_ip__vpp_hv_pad_dw2ps/lef/gf180mcu_ws_ip__vpp_hv_pad_dw2ps.lef",
            "dir::../ip/gf180mcu_ws_ip__vpp_hv_pad_dw2ps/gds/gf180mcu_ws_ip__vpp_hv_pad_dw2ps.gds",
            "dir::../ip/gf180mcu_ws_ip__vpp_hv_pad_dw2ps/vh/gf180mcu_ws_ip__vpp_hv_pad_dw2ps.v",
            "dir::../ip/gf180mcu_ws_ip__vpp_hv_pad_dw2ps/lib/gf180mcu_ws_ip__vpp_hv_pad_dw2ps.lib",
            "dir::../ip/gf180mcu_ws_ip__vpp_hv_pad_dw2ps/spice/gf180mcu_ws_ip__vpp_hv_pad_dw2ps.spice",
            "- gf180mcu_ws_ip__vpp_hv_pad_dw2ps",
            "- gf180mcu_ws_ip__vpp_hv_pad_dw2ps/PAD",
        )
        for ref in expected_refs:
            self.assertIn(ref, cfg)
        cocotb_tb = (REPO_ROOT / "cocotb" / "chip_top_tb.py").read_text(encoding="utf-8")
        self.assertIn("gf180mcu_ws_ip__vpp_hv_pad_dw2ps.v", cocotb_tb)


class CornerSwatchAndCurrentAdcMainPinTest(unittest.TestCase):
    def test_corner_swatch_staircase_obs_and_marker_isolation(self):
        mdir = REPO_ROOT / "ip" / "gf180_chip_art__corner_swatch"
        prov = json.loads((mdir / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(prov["macro"], "gf180_chip_art__corner_swatch")
        self.assertEqual(prov["core_area_consumed_mm2"], 0.0)
        for rel_path, expected_sha in prov["generated_outputs_sha256"].items():
            actual = hashlib.sha256((mdir / rel_path).read_bytes()).hexdigest()
            self.assertEqual(actual, expected_sha, f"Digest mismatch for {rel_path}")

        lef_text = (mdir / "lef" / "gf180_chip_art__corner_swatch.lef").read_text(encoding="utf-8")
        self.assertIn("SIZE 176.000 BY 176.000 ;", lef_text)
        rects = re.findall(r"RECT\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*;", lef_text)
        self.assertEqual(len(rects), 15 * 5)
        for x0, y0, x1, y1 in rects:
            fx0, fy0, fx1, fy1 = float(x0), float(y0), float(x1), float(y1)
            self.assertLess(fx0, fx1)
            self.assertLess(fy0, fy1)
            self.assertGreaterEqual(
                fx0 + fy0,
                180.8 - 1e-6,
                f"OBS RECT ({fx0}, {fy0}) intrudes into lower-left NE corner pad triangle",
            )

        chip_top = (REPO_ROOT / "src" / "chip_top.sv").read_text(encoding="utf-8")
        self.assertIn("gf180mcu_ws_ip__marker marker ();", chip_top)
        self.assertIn("gf180_chip_art__corner_swatch corner_swatch ();", chip_top)
        self.assertIn("gf180_chip_art__owl_166 owl_logo ();", chip_top)
        self.assertIn("gf180_chip_art__wafer_space_171 wafer_space_logo ();", chip_top)

        for art_macro in ("gf180_chip_art__corner_swatch", "gf180_chip_art__owl_166", "gf180_chip_art__wafer_space_171"):
            adir = REPO_ROOT / "ip" / art_macro
            aprov = json.loads((adir / "provenance.json").read_text(encoding="utf-8"))
            self.assertEqual(aprov["macro"], art_macro)
            self.assertEqual(aprov["upstream_commit"], "c6e230eeeeae4eec0047db351e9397af64eb98c5")
            self.assertEqual(aprov["core_area_consumed_mm2"], 0.0)
            for rel_path, expected_sha in aprov["generated_outputs_sha256"].items():
                actual = hashlib.sha256((adir / rel_path).read_bytes()).hexdigest()
                self.assertEqual(actual, expected_sha, f"Digest mismatch for {art_macro}/{rel_path}")

    def test_current_adc_pinned_to_merged_main_and_pdn_stdcell_guard(self):
        mdir = REPO_ROOT / "ip" / "current_adc_macro"
        prov = json.loads((mdir / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(prov["upstream_commit"], "259803d4d1499b5e0a42b4628ae8e363137f7c7c")
        for rel_path, expected_sha in prov["generated_outputs_sha256"].items():
            actual = hashlib.sha256((mdir / rel_path).read_bytes()).hexdigest()
            self.assertEqual(actual, expected_sha, f"Digest mismatch for {rel_path}")

        pdn_tcl = (REPO_ROOT / "librelane" / "pdn" / "pdn_cfg.tcl").read_text(encoding="utf-8")
        self.assertIn("if { !$_ws_has_stdcell } {", pdn_tcl)

    def test_cryo_char_pinned_to_merged_main_and_all_ip_gds_have_top_pr_bndry(self):
        cryo_dir = REPO_ROOT / "ip" / "cryo_char_block"
        cryo_prov = json.loads((cryo_dir / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(cryo_prov["upstream_commit"], "e1da1b4cdc6bb19ebc96f4bbb734d8672e587768")
        for rel_path, expected_sha in cryo_prov["generated_outputs_sha256"].items():
            if is_stored(cryo_dir / rel_path):
                continue  # held by manifest entry, not in the tree: read below through staged_layout()
            actual = hashlib.sha256((cryo_dir / rel_path).read_bytes()).hexdigest()
            self.assertEqual(actual, expected_sha, f"Digest mismatch for cryo_char_block/{rel_path}")

        # A file at a store-held path is not the tree's to vouch for: it may be a stale revision.
        gds_files = sorted(p for p in (REPO_ROOT / "ip").glob("*/gds/*.gds") if not is_stored(p))
        held_gds = [rel for rel in stored() if rel.endswith(".gds")]
        self.assertGreaterEqual(len(gds_files) + len(held_gds), 17)
        for gds_path in gds_files:
            self.assert_top_pr_bndry_matches_lef(gds_path)

    def test_ip_gds_held_in_the_artifact_store_have_top_pr_bndry(self):
        for rel in sorted(rel for rel in stored() if rel.endswith(".gds")):
            self.assert_top_pr_bndry_matches_lef(staged_layout(rel))

    def assert_top_pr_bndry_matches_lef(self, gds_path):
        macro = gds_path.stem
        lef_path = gds_path.parents[1] / "lef" / f"{macro}.lef"
        self.assertTrue(lef_path.is_file(), f"Missing companion LEF for {gds_path}")
        m = re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)\s*;", lef_path.read_text(encoding="utf-8"))
        self.assertIsNotNone(m, f"Missing SIZE in {lef_path}")
        ew, eh = float(m.group(1)), float(m.group(2))
        bbox = parse_gds_cell_layer_bbox_um(gds_path.read_bytes(), macro, 0, 0)
        self.assertIsNotNone(
            bbox,
            f"Macro {macro} top cell is missing PR_bndry (0/0) required by 56-magic-streamout",
        )
        self.assertAlmostEqual(bbox[0], 0.0, places=3, msg=macro)
        self.assertAlmostEqual(bbox[1], 0.0, places=3, msg=macro)
        self.assertAlmostEqual(bbox[2], ew, places=3, msg=macro)
        self.assertAlmostEqual(bbox[3], eh, places=3, msg=macro)

    def test_trng_entropy_macro_views_5v_06v0_lef_obs_and_antenna_gate_areas(self):
        mdir = REPO_ROOT / "ip" / "trng_entropy_macro"
        prov = json.loads((mdir / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(prov["macro"], "trng_entropy_macro")
        self.assertLess(prov["area_mm2"], 0.05)
        for rel_path, expected_sha in prov["generated_outputs_sha256"].items():
            actual = hashlib.sha256((mdir / rel_path).read_bytes()).hexdigest()
            self.assertEqual(actual, expected_sha, f"Digest mismatch for trng_entropy_macro/{rel_path}")

        gds_structs = parse_gds_struct_names((mdir / "gds" / "trng_entropy_macro.gds").read_bytes())
        self.assertIn("trng_entropy_macro", gds_structs)
        for sname in gds_structs:
            if sname != "trng_entropy_macro":
                self.assertTrue(
                    sname.startswith("trng_entropy_macro__"),
                    f"Unprefixed subcell {sname!r} in trng_entropy_macro.gds risks stream-out collision",
                )

        lef_text = (mdir / "lef" / "trng_entropy_macro.lef").read_text(encoding="utf-8")
        self.assertIn("SIZE 246.400 BY 196.000 ;", lef_text)
        for in_pin in ("rst_n", "ring1_en", "ring2_en", "sample_clk"):
            m_pin = re.search(rf"PIN {in_pin}\b(.*?)END {in_pin}", lef_text, flags=re.S)
            self.assertIsNotNone(m_pin, f"Missing PIN {in_pin} in trng_entropy_macro.lef")
            self.assertIn("ANTENNAGATEAREA", m_pin.group(1), f"Missing ANTENNAGATEAREA on INPUT {in_pin}")

        sp_text = (mdir / "spice" / "trng_entropy_macro.spice").read_text(encoding="utf-8")
        self.assertNotIn("nfet_03v3", sp_text)
        self.assertNotIn("pfet_03v3", sp_text)
        self.assertIn("nfet_06v0", sp_text)
        self.assertIn("pfet_06v0", sp_text)

        macros = (REPO_ROOT / "librelane" / "macros" / "macros.yaml").read_text(encoding="utf-8")
        self.assertIn("i_chip_core.i_trng_entropy_macro:", macros)
        self.assertIn("i_chip_core.i_trng_entropy_macro VDD VSS VDD VSS", macros)
        self.assertTrue((REPO_ROOT / "src" / "trng_nist_ctrl.sv").is_file())


if __name__ == "__main__":
    unittest.main()
