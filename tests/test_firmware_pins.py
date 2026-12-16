# SPDX-License-Identifier: Apache-2.0
"""Tests for firmware/tools/gen_pins.py, the generated firmware pin header.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used. The tests of the committed header read the real
pin map and the real board; the others change a copy of the controller tables and
check that the generator refuses it.
"""

import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "firmware" / "tools" / "gen_pins.py"

_spec = importlib.util.spec_from_file_location("gen_pins", SCRIPT)
gen_pins = importlib.util.module_from_spec(_spec)
sys.modules["gen_pins"] = gen_pins
_spec.loader.exec_module(gen_pins)

SCRATCH = Path(tempfile.mkdtemp(prefix="firmware-pins-test-"))

# The controller lines against the STM32G431RBT6 LQFP-64 pinout, board/README.md:
# physical LQFP-64 package pin numbers (1..64) in the order the firmware declares its signals.
EXPECTED_PINS = {
    "CLK": 42,
    "RST_N": 22,
    "SPI_SCLK": 35,
    "SPI_MOSI": 37,
    "SPI_MISO": 36,
    "CS_N_AF": 23,
    "CS_N_EF": 24,
    "CS_N_AUX": 25,
    "CS_N_SEL": 26,
    "RO_OUT": 12,
    "READY": 14,
    "CS_N_RF": 30,
    "BUSY_AF": 17,
    "VPP_MON": 8,
    "VPROG_MON": 9,
    "PUMP_MON": 10,
    "VDIE_MON": 11,
    "DIE_PG": 13,
    "LID_CLOSED_N": 34,
    "VPP_EN": 18,
    "VPROG_EN": 19,
    "PUMP_SW": 20,
    "DIE_EN": 21,
    "LED_EN": 39,
    "STATUS_LED": 38,
    "LID_LED": 52,
    "CLK_LED": 53,
    "SPI_LED": 54,
    "FAULT_LED": 55,
    "SDA0": 41,
    "SCL0": 40,
}
EXPECTED_PIN_NAMES = {
    "CLK": "PA8",
    "RST_N": "PC4",
    "SPI_SCLK": "PB13",
    "SPI_MOSI": "PB15",
    "SPI_MISO": "PB14",
    "CS_N_AF": "PC5",
    "CS_N_EF": "PB0",
    "CS_N_AUX": "PB1",
    "CS_N_SEL": "PB2",
    "RO_OUT": "PA0",
    "READY": "PA2",
    "CS_N_RF": "PB10",
    "BUSY_AF": "PA3",
    "VPP_MON": "PC0",
    "VPROG_MON": "PC1",
    "PUMP_MON": "PC2",
    "VDIE_MON": "PC3",
    "DIE_PG": "PA1",
    "LID_CLOSED_N": "PB12",
    "VPP_EN": "PA4",
    "VPROG_EN": "PA5",
    "PUMP_SW": "PA6",
    "DIE_EN": "PA7",
    "LED_EN": "PC7",
    "STATUS_LED": "PC6",
    "LID_LED": "PC10",
    "CLK_LED": "PC11",
    "SPI_LED": "PC12",
    "FAULT_LED": "PD2",
    "SDA0": "PC9",
    "SCL0": "PC8",
}
EXPECTED_MEZZANINE = {
    "CLK": 63,
    "RST_N": 64,
    "RO_OUT": 65,
    "READY": 66,
    "SPI_SCLK": 67,
    "SPI_MOSI": 68,
    "SPI_MISO": 69,
    "CS_N_AF": 70,
    "CS_N_EF": 1,
    "CS_N_AUX": 2,
    "CS_N_SEL": 3,
    "CS_N_RF": 4,
    "BUSY_AF": 5,
}


def tearDownModule():
    shutil.rmtree(SCRATCH, ignore_errors=True)


def array(text, name):
    match = re.search(rf"{name}\[\] = \{{(.*?)\}};", text, re.DOTALL)
    return [cell.strip() for cell in match.group(1).split(",") if cell.strip()]


class CommittedHeaderTest(unittest.TestCase):
    def test_the_committed_header_is_what_the_generator_writes(self):
        self.assertEqual(gen_pins.main([]), 0)

    def test_the_header_names_every_signal_with_its_teensy_pin(self):
        text = gen_pins.HEADER_FILE.read_text(encoding="utf-8")
        names = [name.strip('"') for name in array(text, "WS_SIG_NAMES")]
        self.assertEqual(names, list(EXPECTED_PINS))
        self.assertEqual(
            [int(pin) for pin in array(text, "WS_PINS")], list(EXPECTED_PINS.values())
        )
        self.assertEqual(
            [p.strip('"') for p in array(text, "WS_PIN_NAMES")],
            list(EXPECTED_PIN_NAMES.values()),
        )
        mezzanine = dict(zip(names, (int(pin) for pin in array(text, "WS_MEZZ_PINS"))))
        self.assertEqual(
            {name: pin for name, pin in mezzanine.items() if pin}, EXPECTED_MEZZANINE
        )
        self.assertIn("do not edit by hand", text)
        self.assertIn("// pin map: sha256 ", text)

    def test_the_header_carries_the_monitor_dividers_and_the_shunt(self):
        text = gen_pins.HEADER_FILE.read_text(encoding="utf-8")
        for line in (
            "WS_DIV_VPP_MON_NUM = 1840000;",
            "WS_DIV_VPP_MON_DEN = 240000;",
            "WS_DIV_VPROG_MON_NUM = 22000;",
            "WS_DIV_VPROG_MON_DEN = 12000;",
            "WS_DIV_PUMP_MON_NUM = 2000000;",
            "WS_DIV_PUMP_MON_DEN = 400000;",
            "WS_DIV_VDIE_MON_NUM = 20000;",
            "WS_DIV_VDIE_MON_DEN = 10000;",
            "WS_SHUNT_MILLIOHMS = 82;",
        ):
            self.assertIn(line, text)

    def test_check_mode_refuses_a_missing_or_edited_header(self):
        missing = SCRATCH / "missing" / "board_pins.h"
        self.assertEqual(gen_pins.main(["--out", str(missing)]), 1)
        edited = SCRATCH / "edited.h"
        edited.write_text(
            gen_pins.HEADER_FILE.read_text(encoding="utf-8") + "\n", encoding="utf-8"
        )
        self.assertEqual(gen_pins.main(["--out", str(edited)]), 1)

    def test_write_mode_round_trips(self):
        out = SCRATCH / "written.h"
        self.assertEqual(gen_pins.main(["--out", str(out), "--write"]), 0)
        self.assertEqual(
            out.read_text(encoding="utf-8"),
            gen_pins.HEADER_FILE.read_text(encoding="utf-8"),
        )
        self.assertEqual(gen_pins.main(["--out", str(out)]), 0)

    def test_a_missing_pin_map_is_an_error(self):
        self.assertEqual(gen_pins.main(["--pinmap", str(SCRATCH / "nope.csv")]), 1)

    def test_the_command_line_check_runs_from_any_directory(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=str(SCRATCH),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class GeneratorTest(unittest.TestCase):
    def setUp(self):
        self.schematic = gen_pins.load_schematic(gen_pins.SCHEMATIC_SCRIPT)
        self.rows = gen_pins.read_pin_map(gen_pins.PINMAP_FILE)

    def resolve(self):
        return gen_pins.resolve(gen_pins.SIGNALS, self.rows, self.schematic)

    def drop_net(self, net):
        self.rows = [row for row in self.rows if row["net"] != net]

    def test_every_signal_resolves(self):
        resolved = self.resolve()
        self.assertEqual(
            {item.signal.name: item.pin for item in resolved}, EXPECTED_PINS
        )
        self.assertEqual(
            {
                item.signal.name: item.mezzanine_pin
                for item in resolved
                if item.mezzanine_pin
            },
            EXPECTED_MEZZANINE,
        )

    def test_a_control_line_the_pin_map_does_not_carry_is_refused(self):
        self.drop_net("CS_N_EF")
        with self.assertRaisesRegex(gen_pins.PinError, "net CS_N_EF is on 0 rows"):
            self.resolve()

    def test_a_control_line_on_a_non_digital_pad_is_refused(self):
        for row in self.rows:
            if row["net"] == "RO_OUT":
                row["voltage_class"] = "low_current_sense"
        with self.assertRaisesRegex(
            gen_pins.PinError, "RO_OUT is a low_current_sense pad"
        ):
            self.resolve()

    def test_a_control_line_without_a_mezzanine_pin_is_refused(self):
        for row in self.rows:
            if row["net"] == "READY":
                row["board_mezzanine_pin"] = ""
        with self.assertRaisesRegex(
            gen_pins.PinError, "net READY is not on a board mezzanine pin"
        ):
            self.resolve()

    def test_the_firmware_must_know_every_control_line_of_the_board(self):
        self.schematic.CONTROL_LINES = self.schematic.CONTROL_LINES + (
            ("SPARE_P1", "out", "PB9"),
        )
        with self.assertRaisesRegex(gen_pins.PinError, "only on the board: SPARE_P1"):
            self.resolve()

    def test_a_die_side_signal_without_a_board_line_is_refused(self):
        signals = gen_pins.SIGNALS + (gen_pins.Signal("SPARE_P1", gen_pins.OUT, True),)
        with self.assertRaisesRegex(
            gen_pins.PinError, "only in the firmware: SPARE_P1"
        ):
            gen_pins.resolve(signals, self.rows, self.schematic)

    def test_a_signal_without_a_controller_pin_is_refused(self):
        signals = gen_pins.SIGNALS + (gen_pins.Signal("UART_TX1", gen_pins.OUT),)
        with self.assertRaisesRegex(
            gen_pins.PinError, "no controller pin for UART_TX1"
        ):
            gen_pins.resolve(signals, self.rows, self.schematic)

    def test_two_signals_on_one_teensy_pin_are_refused(self):
        self.schematic.SWITCH_OUTPUTS = (
            ("VPP_EN", "PA4"),
            ("VPROG_EN", "PA8"),
            ("PUMP_SW", "PA6"),
            ("DIE_EN", "PA7"),
        )
        with self.assertRaisesRegex(
            gen_pins.PinError, r"VPROG_EN and CLK share STM32G431RBT6 pin PA8 \(pad 42\)"
        ):
            self.resolve()

    def test_a_direction_that_disagrees_with_the_board_is_refused(self):
        self.schematic.CONTROL_LINES = tuple(
            (net, "in" if net == "CLK" else direction, pin)
            for net, direction, pin in self.schematic.CONTROL_LINES
        )
        with self.assertRaisesRegex(
            gen_pins.PinError, "CLK is an in on the board and out in the firmware"
        ):
            self.resolve()

    def test_a_guarded_bus_line_never_gets_a_controller_pin(self):
        self.schematic.SUPPLY_INPUTS = self.schematic.SUPPLY_INPUTS + (("F1", "PB9"),)
        with self.assertRaisesRegex(gen_pins.PinError, "F1 is on the guarded bus"):
            self.resolve()

    def test_a_net_on_two_controller_tables_is_refused(self):
        self.schematic.I2C_NETS = self.schematic.I2C_NETS + (("SDA0", "PC9"),)
        with self.assertRaisesRegex(
            gen_pins.PinError, "SDA0 is on two controller tables"
        ):
            self.resolve()

    def test_a_pin_the_teensy_does_not_have_is_refused(self):
        self.schematic.I2C_NETS = (("SDA0", "42"), ("SCL0", "PC8"))
        with self.assertRaisesRegex(gen_pins.PinError, "'42' is not an STM32G431RBT6 GPIO pin"):
            self.resolve()

    def test_resistor_values(self):
        for text, value in (
            ("1.6M", 1600000),
            ("240k", 240000),
            ("10k", 10000),
            ("12k", 12000),
            ("400k", 400000),
        ):
            self.assertEqual(gen_pins.ohms(text, text), Decimal(value))
        self.assertEqual(gen_pins.ohms("0R082", "shunt"), Decimal("0.082"))
        self.assertEqual(gen_pins.ohms("4R7", "r"), Decimal("4.7"))
        for text in ("abc", "", "10x", "0"):
            with self.assertRaises(gen_pins.PinError):
                gen_pins.ohms(text, text)
        with self.assertRaisesRegex(gen_pins.PinError, "not a whole number"):
            gen_pins.whole_ohms("0R082", "shunt")

    def test_dividers_and_shunt_come_from_the_board(self):
        self.assertEqual(
            gen_pins.dividers(self.schematic),
            {
                "VPP_MON": (1840000, 240000),
                "VPROG_MON": (22000, 12000),
                "PUMP_MON": (2000000, 400000),
                "VDIE_MON": (20000, 10000),
            },
        )
        self.assertEqual(gen_pins.shunt_milliohms(self.schematic), 82)
        self.schematic.R_SHUNT = "0R1"
        self.assertEqual(gen_pins.shunt_milliohms(self.schematic), 100)

    def test_render(self):
        text = gen_pins.build(gen_pins.PINMAP_FILE, gen_pins.SCHEMATIC_SCRIPT)
        self.assertTrue(
            text.startswith(
                "// SPDX-License-Identifier: Apache-2.0\n//\n// Generated by"
            )
        )
        self.assertIn("enum class Sig : uint8_t {\n    CLK,", text)
        self.assertEqual(array(text, "WS_SIG_KINDS").count("SigKind::Out"), 19)
        self.assertEqual(array(text, "WS_SIG_KINDS").count("SigKind::In"), 6)
        self.assertEqual(array(text, "WS_SIG_KINDS").count("SigKind::Adc"), 4)
        self.assertEqual(array(text, "WS_SIG_KINDS").count("SigKind::I2c"), 2)


if __name__ == "__main__":
    unittest.main()
