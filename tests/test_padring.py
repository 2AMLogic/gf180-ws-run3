# SPDX-License-Identifier: Apache-2.0
"""Tests for the Stage 1 custom 74-pad ring and bare high-voltage pad macro.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used.
"""

import importlib.util
import re
import struct
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PINMAP_SCRIPT = REPO_ROOT / "scripts" / "board_pinmap.py"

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
                "NUM_BIDIR_PADS": 25,
                "NUM_ANALOG_PADS": 11,
                "NUM_HV_PADS": 6,
            },
        )
        total = sum(self.defines.values()) + 2  # + clk_pad + rst_n_pad
        self.assertEqual(total, 74)

    def test_chip_top_slot_1x1_instantiates_every_ring_position_with_expected_pad_cell(self):
        bidir_insts = re.findall(r"`INST_BIDIR_PAD\(\\(\S+)\.pad\s*,\s*(\d+)\)", self.chip_top_text)
        analog_insts = re.findall(r"`INST_ANALOG_PAD\(\\(\S+)\.pad\s*,\s*(\d+)\)", self.chip_top_text)
        hv_insts = re.findall(r"`INST_BARE_HV_PAD\(\\(\S+)\.pad\s*,\s*(\d+)\)", self.chip_top_text)

        self.assertEqual(len(bidir_insts), self.defines["NUM_BIDIR_PADS"])
        self.assertEqual(len(analog_insts), self.defines["NUM_ANALOG_PADS"])
        self.assertEqual(len(hv_insts), self.defines["NUM_HV_PADS"])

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

        # Cross-check all 6 bare above-3.3 V pads (protected from D3 clamping at DVDD = 3.3 V)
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
            ],
        )
        for inst, _ in hv_insts:
            row = self.by_instance[inst]
            self.assertIn(row["voltage_class"], {"high_voltage", "analog"}, inst)

        # Cross-check all 11 0..3.3 V asig_5p0 pads (F1, S1, VCLAMP, IREF, GUARD, S4..F2)
        self.assertEqual(
            {self.by_instance[inst]["net"] for inst, _ in analog_insts},
            {"F1", "S1", "VCLAMP", "IREF", "GUARD", "S4", "F4", "S3", "F3", "S2", "F2"},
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
                (REPO_ROOT / "librelane" / "macros" / "macros_5v.yaml").read_text(encoding="utf-8"),
            )
            self.assertNotIn(
                removed,
                (REPO_ROOT / "librelane" / "macros" / "macros_3v3.yaml").read_text(encoding="utf-8"),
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


if __name__ == "__main__":
    unittest.main()
