# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/board_netlist_check.py and the committed test board netlist.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used; KiCad is not needed. The netlist under
test, board/build/board.net, is the kicad-cli export of board/board.kicad_sch,
which scripts/board_schematic.py generates from docs/board/pinmap.csv.
"""

import contextlib
import csv
import importlib.util
import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "board_netlist_check.py"
GENERATOR = REPO_ROOT / "scripts" / "board_schematic.py"
NETLIST = REPO_ROOT / "board/build/board.net"
PINMAP = REPO_ROOT / "docs/board/pinmap.csv"
UPSTREAM = REPO_ROOT / "docs/board/upstream/motherboards.kicad_sch"
LIBRARY = REPO_ROOT / "board/lib/board.kicad_sym"
BOARD_DIR = REPO_ROOT / "board"

_spec = importlib.util.spec_from_file_location("board_netlist_check", SCRIPT)
check = importlib.util.module_from_spec(_spec)
sys.modules["board_netlist_check"] = check
_spec.loader.exec_module(check)

from board_pcb import export_jlcpcb_assembly_files  # noqa: E402


def node_pattern(ref, pin):
    """Regex for one pin's node record, whatever follows its pin number."""
    return (
        r'\(node\n\t\t\t\t\(ref "'
        + re.escape(ref)
        + r'"\)\n\t\t\t\t\(pin "'
        + re.escape(pin)
        + r'"\)'
    )


def load_inputs(netlist_path=NETLIST):
    netlist = check.read_netlist(Path(netlist_path))
    rows = check.read_pinmap(PINMAP)
    grounds = check.ground_pins(UPSTREAM.read_text(encoding="utf-8"))
    lib_fp = check.library_footprint(LIBRARY.read_text(encoding="utf-8"))
    return netlist, rows, grounds, lib_fp


def run_check(netlist_path=NETLIST, **kwargs):
    """Return (report, netlist) for a netlist, or (None, error) when the input is rejected."""
    try:
        netlist, rows, grounds, lib_fp = load_inputs(netlist_path)
    except (
        check.NetlistError,
        OSError,
        KeyError,
        IndexError,
        ValueError,
        check.board_pinmap.PinmapError,
    ) as error:
        return None, error
    return check.check_all(
        netlist, rows, grounds, kwargs.get("lib_fp", lib_fp)
    ), netlist


def node(ref, pin):
    """The text of a netlist node, as kicad-cli writes it."""
    return f'(node (ref "{ref}") (pin "{pin}")'


class NetlistParsingTest(unittest.TestCase):
    def setUp(self):
        self.report, self.netlist = run_check()

    def test_committed_netlist_is_readable_and_annotated(self):
        refs = set(self.netlist.components)
        self.assertTrue(
            all(re.fullmatch(r"[A-Za-z#]+\d+", ref) for ref in refs), sorted(refs)[:5]
        )
        self.assertGreater(len(refs), 100)
        self.assertGreater(len(self.netlist.nets), 100)

    def test_every_component_has_a_library_part_and_footprint(self):
        bare = [
            ref for ref, c in self.netlist.components.items() if not c.lib or not c.part
        ]
        self.assertEqual(bare, [])
        no_footprint = [
            ref
            for ref, c in self.netlist.components.items()
            if not c.footprint and c.part != "PWR_FLAG"
        ]
        self.assertEqual(no_footprint, [])

    def test_user_field_names_each_part_role(self):
        missing = [
            ref
            for ref, c in self.netlist.components.items()
            if not c.function
            and c.part not in ("PWR_FLAG", "Conn_Triax")
            and not c.footprint.startswith("TestPoint")
        ]
        self.assertEqual(missing, [])

    def test_a_pin_on_two_nets_is_rejected_in_either_net_order(self):
        text = NETLIST.read_text(encoding="utf-8")
        # Q1 pin 1 is on VDIE_SW_G; claim it for a net before and after that one.
        for other in ("CLK", "VIN"):
            with self.subTest(other=other), tempfile.TemporaryDirectory() as tmp:
                anchor = f'(name "{other}")\n\t\t\t(class "Default")'
                self.assertEqual(text.count(anchor), 1)
                path = Path(tmp) / "board.net"
                path.write_text(
                    text.replace(anchor, anchor + '\n\t\t\t(node (ref "Q1") (pin "1"))'),
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(
                    check.NetlistError, "Q1 pin 1 is on both"
                ) as raised:
                    check.read_netlist(path)
                self.assertIn(other, str(raised.exception))
                self.assertIn("VDIE_SW_G", str(raised.exception))

    def test_dnp_flag_follows_the_kicad_dnp_property(self):
        dnp = {ref for ref, c in self.netlist.components.items() if c.assembly.is_dnp}
        self.assertEqual(dnp, {"J8"})


class MezzanineTest(unittest.TestCase):
    def setUp(self):
        self.report, self.netlist = run_check()
        self.rows = check.read_pinmap(PINMAP)
        self.grounds = check.ground_pins(UPSTREAM.read_text(encoding="utf-8"))

    def test_all_checks_pass_on_the_committed_netlist(self):
        self.assertEqual(self.report.failures, [])
        self.assertGreaterEqual(len(self.report.passes), 100)

    def test_mezzanine_is_the_70ds_receptacle_in_netlist_and_library(self):
        comp = self.netlist.components[check.MEZZANINE_REF]
        self.assertIn("70DS", comp.footprint)
        self.assertNotIn("70DP", comp.footprint)
        self.assertEqual(comp.part, check.MEZZANINE_PART)
        lib_fp = check.library_footprint(LIBRARY.read_text(encoding="utf-8"))
        self.assertIn("70DS", lib_fp)
        self.assertNotIn("70DP", lib_fp)

    def test_64_pin_map_pins_match_their_board_net(self):
        expected = {
            row["board_mezzanine_pin"]: row["net"].strip()
            or f"{check.SPARE_PREFIX}{row['board_mezzanine_pin']}"
            for row in self.rows
        }
        self.assertEqual(len(expected), 64)
        for pin, net in expected.items():
            self.assertEqual(
                self.netlist.net_of(check.MEZZANINE_REF, str(pin)), net, f"pin {pin}"
            )

    def test_the_six_shared_ground_pins_are_on_ground(self):
        self.assertEqual(sorted(self.grounds), [10, 18, 26, 46, 53, 61])
        for pin in self.grounds:
            self.assertEqual(
                self.netlist.net_of(check.MEZZANINE_REF, str(pin)), "GND", f"pin {pin}"
            )

    def test_all_70_pins_accounted_for(self):
        present = {
            int(pin)
            for _net, pin in self.netlist.of_part(check.MEZZANINE_REF)
            if pin.isdigit()
        }
        self.assertEqual(present, set(range(1, 71)))
        self.assertFalse(
            {row["board_mezzanine_pin"] for row in self.rows} & self.grounds
        )

    def test_spares_are_labelled_by_mezzanine_pin_number(self):
        spares = [row for row in self.rows if not row["net"].strip()]
        self.assertEqual(len(spares), 14)
        for row in spares:
            self.assertEqual(
                self.netlist.net_of(
                    check.MEZZANINE_REF, str(row["board_mezzanine_pin"])
                ),
                f"{check.SPARE_PREFIX}{row['board_mezzanine_pin']}",
            )

    def test_die_supply_pins_keep_their_pin_map_nets(self):
        for row in self.rows:
            if row["voltage_class"] == "supply":
                self.assertIn(
                    self.netlist.net_of(
                        check.MEZZANINE_REF, str(row["board_mezzanine_pin"])
                    ),
                    ("DVDD", "VDD"),
                )
        links = check.two_pin_between(self.netlist, "R", "DVDD", "VDD", value="0R")
        self.assertEqual(len(links), 1)


class GuardedBusTest(unittest.TestCase):
    def setUp(self):
        self.report, self.netlist = run_check()

    def test_each_bus_line_is_only_mezzanine_and_one_cbj70_triaxial_jack(self):
        for net in check.GUARDED_BUS:
            nodes = self.netlist.pins(net)
            self.assertEqual(len(nodes), 2, net)
            connector = [ref for ref, _pin in nodes if ref != check.MEZZANINE_REF]
            self.assertEqual(len(connector), 1, net)
            self.assertEqual(
                self.netlist.components[connector[0]].footprint,
                check.TRIAX_FOOTPRINT,
            )
            self.assertEqual(
                [(ref, pin) for ref, pin in nodes if ref == connector[0]],
                [(connector[0], "1")],
            )
            # Inner guard pin 2 MUST be driven guard SHIELD_<net>, NEVER GND; outer shell pin 3 on GND!
            self.assertEqual(
                self.netlist.net_of(connector[0], "2"),
                f"{check.SHIELD_PREFIX}{net}",
            )
            self.assertNotEqual(self.netlist.net_of(connector[0], "2"), "GND")
            self.assertEqual(self.netlist.net_of(connector[0], "3"), "GND")

    def test_no_esd_test_point_header_or_controller_on_the_bus(self):
        forbidden = (
            "D_TVS",
            "TestPoint",
            "Teensy_4.1",
            "STM32G431RBT6",
            "Jumper_2_Open",
        )
        self.assertEqual(self.netlist.find(footprint="TestPoint"), [])
        self.assertEqual(self.netlist.find(footprint="TerminalBlock"), [])
        for net in check.GUARDED_BUS:
            parts = {
                self.netlist.components[ref].part
                for ref, _pin in self.netlist.pins(net)
            }
            self.assertFalse(parts & set(forbidden), net)
            footprints = {
                self.netlist.components[ref].footprint
                for ref, _pin in self.netlist.pins(net)
            }
            self.assertFalse(any("PinHeader" in f for f in footprints), net)

    def test_nine_shields_stay_isolated_to_their_own_triaxial_inner_guards(self):
        guarded_smas = self.netlist.find(footprint=check.GUARDED_SMA_FOOTPRINT)
        self.assertEqual(len(guarded_smas), 9)
        blocks = [
            ref
            for ref in self.netlist.find(footprint="TerminalBlock")
            if any(
                n.startswith(check.SHIELD_PREFIX) for n, _p in self.netlist.of_part(ref)
            )
        ]
        self.assertEqual(blocks, [])
        for ref in guarded_smas:
            shield = self.netlist.net_of(ref, "2")
            self.assertTrue(shield.startswith(check.SHIELD_PREFIX))
            self.assertNotEqual(shield, "GND")
            self.assertEqual(self.netlist.pins(shield), [(ref, "2")])
            self.assertEqual(self.netlist.net_of(ref, "3"), "GND")


class ProgramPathTest(unittest.TestCase):
    def setUp(self):
        self.report, self.netlist = run_check()

    def test_each_program_path_is_shorted_to_ground_when_unpowered(self):
        for net, relay_net in (
            ("VPP", "VPP_PROT"),
            ("VPROG", "VPROG"),
            ("PUMP_OUT", "PUMP_PROT"),
        ):
            relay = check.relay_of(self.netlist, relay_net, "11")
            self.assertEqual(len(relay), 1, net)
            self.assertEqual(self.netlist.net_of(relay[0], "12"), "GND", net)
            coil = self.netlist.net_of(relay[0], "A2")
            gate = next(
                self.netlist.net_of(ref, "1")
                for ref in self.netlist.find(part="Q_NMOS_GSD")
                if self.netlist.net_of(ref, "3") == coil
            )
            self.assertEqual(
                len(check.two_pin_between(self.netlist, "R", gate, "GND")), 1
            )
            self.assertEqual(
                len(
                    [
                        ref
                        for ref, _pin in self.netlist.pins(gate)
                        if self.netlist.components[ref].part == "STM32G431RBT6"
                    ]
                ),
                1,
            )

    def test_vpp_series_resistor_is_on_the_die_side_of_the_protection(self):
        series = check.two_pin_between(self.netlist, "R", "VPP", "VPP_PROT")
        self.assertEqual(len(series), 1)
        self.assertEqual(self.netlist.components[series[0]].value, "10k")
        self.assertEqual(
            sorted(ref for ref, _pin in self.netlist.pins("VPP")),
            sorted(["J1", series[0]]),
        )
        on_protected = {ref for ref, _pin in self.netlist.pins("VPP_PROT")}
        relay = check.relay_of(self.netlist, "VPP_PROT", "11")[0]
        tvs = check.two_pin_between(self.netlist, "D_TVS", "VPP_PROT", "GND")[0]
        divider = check.two_pin_between(self.netlist, "R", "VPP_PROT", "VPP_DIV")[0]
        for ref in (relay, tvs, divider):
            self.assertIn(ref, on_protected)
        testpoints = [
            ref
            for ref in on_protected
            if self.netlist.components[ref].footprint.startswith("TestPoint")
        ]
        self.assertEqual(len(testpoints), 0)
        # the source connector reaches the relay's normally-open contact directly
        self.assertEqual(self.netlist.net_of(relay, "14"), "VPP_SRC")

    def test_vprog_has_a_series_resistor_from_its_own_connector(self):
        for net in ("VPROG",):
            relay = check.relay_of(self.netlist, net, "11")[0]
            source_side = self.netlist.net_of(relay, "14")
            resistors = [
                ref
                for ref in self.netlist.find(part="R")
                if source_side in {n for n, _p in self.netlist.of_part(ref)}
            ]
            self.assertEqual(len(resistors), 1, net)
            other = next(
                n for n, _p in self.netlist.of_part(resistors[0]) if n != source_side
            )
            connectors = [
                ref
                for ref in self.netlist.find(part="Conn_01x02")
                if self.netlist.net_of(ref, "1") == other
            ]
            self.assertEqual(len(connectors), 1, net)
            self.assertEqual(
                self.netlist.components[connectors[0]].footprint,
                "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
            )

    def test_vpp_vprog_and_pump_out_carry_a_tvs(self):
        for net, protected, val in (
            ("VPP", "VPP_PROT", "SMAJ18A"),
            ("VPROG", "VPROG", "SMAJ6.0A"),
            ("PUMP_OUT", "PUMP_PROT", "SMAJ18A"),
        ):
            self.assertEqual(
                len(check.two_pin_between(self.netlist, "D_TVS", protected, "GND", value=val)),
                1,
                net,
            )

    def test_pump_out_series_resistor_at_the_connector(self):
        series = check.two_pin_between(self.netlist, "R", "PUMP_OUT", "PUMP_PROT")
        self.assertEqual(len(series), 1)
        resistor = series[0]
        self.assertEqual(self.netlist.components[resistor].value, "10k")
        self.assertEqual(
            self.netlist.pins("PUMP_OUT"),
            sorted(
                [(check.MEZZANINE_REF, "20")]
                + [n for n in self.netlist.pins("PUMP_OUT") if n[0] == resistor]
            ),
        )
        self.assertEqual(len(self.netlist.pins("PUMP_OUT")), 2)
        behind = {
            self.netlist.components[ref].part
            for ref, _pin in self.netlist.pins("PUMP_PROT")
        }
        self.assertEqual(
            sorted(behind),
            ["Conn_01x02", "Conn_Coaxial", "D_TVS", "R", "Relay_SPDT"],
        )

    def test_program_paths_and_clock_ro_carry_50_ohm_sma_jacks(self):
        smas = [
            ref
            for ref in self.netlist.find(part="Conn_Coaxial", footprint="SMA_")
            if self.netlist.components[ref].footprint != check.GUARDED_SMA_FOOTPRINT
        ]
        sma_nets = sorted(self.netlist.net_of(ref, "1") for ref in smas)
        self.assertEqual(
            sma_nets,
            ["CLK_H", "IREF", "PUMP_PROT", "RO_OUT_H", "VCLAMP", "VPP_SRC", "VPROG_SRC"],
        )
        for ref in smas:
            self.assertEqual(self.netlist.net_of(ref, "2"), "GND", ref)
            self.assertNotIn(self.netlist.net_of(ref, "1"), check.GUARDED_BUS)
            self.assertNotIn(self.netlist.net_of(ref, "1"), ("VPP", "PUMP_OUT"))

    def test_pump_out_monitor_connector_is_behind_the_series_resistor(self):
        meters = [
            ref
            for ref in self.netlist.find(part="Conn_01x02")
            if self.netlist.net_of(ref, "1") == "PUMP_PROT"
            and self.netlist.net_of(ref, "2") == "GND"
        ]
        self.assertEqual(len(meters), 1)
        self.assertEqual(
            self.netlist.components[meters[0]].footprint,
            "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
        )

    def test_pump_out_is_monitored_through_a_divider_and_never_driven(self):
        self.assertEqual(
            len(check.two_pin_between(self.netlist, "R", "PUMP_OUT", "PUMP_DIV_IN")), 0
        )
        self.assertEqual(
            len(
                [
                    r
                    for r in self.netlist.find(part="Conn_01x02")
                    if self.netlist.net_of(r, "1") == "PUMP_DIV_IN"
                ]
            ),
            0,
        )
        self.assertEqual(
            len(check.two_pin_between(self.netlist, "R", "PUMP_DIV_IN", "PUMP_DIV")), 1
        )
        self.assertEqual(
            len(check.two_pin_between(self.netlist, "R", "PUMP_DIV", "GND")), 1
        )

    def test_monitors_reach_controller_analogue_inputs(self):
        mcu = self.netlist.find(part="STM32G431RBT6")[0]
        for pad, monitor in (
            ("8", "VPP_MON"),
            ("9", "VPROG_MON"),
            ("10", "PUMP_MON"),
            ("11", "VDIE_MON"),
        ):
            self.assertEqual(self.netlist.net_of(mcu, pad), monitor)

    def test_monitor_divider_values(self):
        values = {
            ref: self.netlist.components[ref].value
            for ref in self.netlist.find(part="R")
        }
        top = check.two_pin_between(self.netlist, "R", "PUMP_DIV_IN", "PUMP_DIV")[0]
        bottom = check.two_pin_between(self.netlist, "R", "PUMP_DIV", "GND")[0]
        self.assertEqual((values[top], values[bottom]), ("1.6M", "402k_0.1%"))


class ControlLineTest(unittest.TestCase):
    def setUp(self):
        self.report, self.netlist = run_check()

    def test_every_control_line_has_series_and_esd_and_no_translator(self):
        for net, _driven in check.CONTROL_LINES:
            hdr = f"{net}{check.HEADER_SUFFIX}"
            self.assertEqual(
                len(check.two_pin_between(self.netlist, "R", net, hdr)), 1, net
            )
            self.assertEqual(
                len(check.two_pin_between(self.netlist, "D_TVS", hdr, "GND")), 1, net
            )

    def test_selects_are_pulled_up_and_reset_down(self):
        for net in check.PULL_UP_NETS:
            self.assertEqual(
                len(check.two_pin_between(self.netlist, "R", net, "DVDD")), 1, net
            )
        self.assertEqual(
            len(check.two_pin_between(self.netlist, "R", "RST_N", "GND")), 1
        )

    def test_clk_has_bench_drive_jumper_and_other_driven_lines_have_0r_links(self):
        for net, driven in check.CONTROL_LINES:
            jumpers = check.two_pin_between(
                self.netlist,
                "Jumper_2_Open",
                f"{check.JUMPER_PREFIX}{net}",
                net,
            )
            links = check.two_pin_between(
                self.netlist,
                "R",
                f"{check.JUMPER_PREFIX}{net}",
                net,
                value="0R",
            )
            if driven and net == "CLK":
                self.assertEqual(len(jumpers), 1, net)
                self.assertEqual(len(links), 0, net)
            elif driven:
                self.assertEqual(len(jumpers), 0, net)
                self.assertEqual(len(links), 1, net)
            else:
                self.assertEqual(len(jumpers), 0, net)
                self.assertEqual(len(links), 0, net)


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.report, self.netlist = run_check()
        self.mcu = self.netlist.find(part="STM32G431RBT6")[0]

    def test_31_lines_on_their_stm32_lqfp64_pads(self):
        self.assertEqual(check.CONTROLLER_LINE_COUNT, 31)
        for pad, net in check.CONTROLLER_TABLE.items():
            self.assertEqual(self.netlist.net_of(self.mcu, pad), net, f"pad {pad}")

    def test_lines_with_a_specific_function_are_on_that_function_s_pad(self):
        self.assertEqual(self.netlist.net_of(self.mcu, "42"), "T_CLK")
        self.assertEqual(self.netlist.net_of(self.mcu, "35"), "T_SPI_SCLK")
        self.assertEqual(self.netlist.net_of(self.mcu, "37"), "T_SPI_MOSI")
        self.assertEqual(self.netlist.net_of(self.mcu, "36"), "SPI_MISO")
        self.assertEqual(self.netlist.net_of(self.mcu, "12"), "RO_OUT")
        self.assertEqual(self.netlist.net_of(self.mcu, "34"), "LID_CLOSED_N")
        self.assertEqual(self.netlist.net_of(self.mcu, "39"), "LED_EN")
        self.assertEqual(self.netlist.net_of(self.mcu, "38"), "STATUS_LED")
        self.assertEqual(self.netlist.net_of(self.mcu, "52"), "LID_LED")
        self.assertEqual(self.netlist.net_of(self.mcu, "53"), "CLK_LED")
        self.assertEqual(self.netlist.net_of(self.mcu, "54"), "SPI_LED")
        self.assertEqual(self.netlist.net_of(self.mcu, "55"), "FAULT_LED")
        self.assertEqual(self.netlist.net_of(self.mcu, "41"), "SDA0")
        self.assertEqual(self.netlist.net_of(self.mcu, "40"), "SCL0")

    def test_stm32g431rbt6_has_64_lqfp_pads_dedicated_ldo_and_filtered_vdda(self):
        self.assertEqual(len([p for _n, p in self.netlist.of_part(self.mcu)]), 64)
        for pad in ("1", "16", "32", "48", "64"):
            self.assertEqual(self.netlist.net_of(self.mcu, pad), "3V3", pad)
        for pad in ("15", "27", "31", "47", "63"):
            self.assertEqual(self.netlist.net_of(self.mcu, pad), "GND", pad)
        for pad in ("28", "29"):
            self.assertEqual(self.netlist.net_of(self.mcu, pad), "VDDA_MCU", pad)
        ldos = self.netlist.find(part="AP2112K-3.3")
        self.assertEqual(len(ldos), 1)
        self.assertEqual(self.netlist.net_of(ldos[0], "1"), "5V_RAIL")
        self.assertEqual(self.netlist.net_of(ldos[0], "5"), "3V3")

    def test_stm32_usb_crystal_and_tht_swd_support_circuits(self):
        self.assertEqual(self.netlist.net_of(self.mcu, "5"), "XTAL_IN")
        self.assertEqual(self.netlist.net_of(self.mcu, "6"), "XTAL_OUT")
        self.assertEqual(self.netlist.net_of(self.mcu, "45"), "USB_DM")
        self.assertEqual(self.netlist.net_of(self.mcu, "46"), "USB_DP")
        self.assertEqual(self.netlist.net_of(self.mcu, "49"), "MCU_SWDIO")
        self.assertEqual(self.netlist.net_of(self.mcu, "50"), "MCU_SWCLK")
        self.assertEqual(self.netlist.net_of(self.mcu, "7"), "MCU_NRST")
        self.assertEqual(self.netlist.net_of(self.mcu, "61"), "MCU_BOOT0")
        swd = self.netlist.find(part="Conn_01x05")[0]
        self.assertEqual(
            self.netlist.components[swd].footprint,
            "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical",
        )


class PowerTest(unittest.TestCase):
    def setUp(self):
        self.report, self.netlist = run_check()

    def test_current_monitor_sees_the_whole_die(self):
        ina = self.netlist.find(part="INA228")
        self.assertEqual(len(ina), 1)
        self.assertEqual(self.netlist.net_of(ina[0], "10"), "VDIE_DIE")
        self.assertEqual(self.netlist.net_of(ina[0], "9"), "DVDD")
        shunt = check.two_pin_between(self.netlist, "R", "VDIE_DIE", "DVDD")[0]
        self.assertEqual(self.netlist.components[shunt].value, "0R082")

    def test_one_die_supply_regulator_enabled_by_the_controller(self):
        ldo = self.netlist.find(part="LT3045xDD")
        self.assertEqual(len(ldo), 1)
        self.assertEqual(self.netlist.net_of(ldo[0], "3"), "DIE_EN")
        self.assertEqual(self.netlist.net_of(ldo[0], "4"), "DIE_PG")
        self.assertEqual(
            len(check.two_pin_between(self.netlist, "R", "DIE_EN", "GND")), 2
        )
        source_links = [
            ref
            for ref in self.netlist.find(part="Jumper_3_Open")
            if self.netlist.net_of(ref, "1") == "VDIE_REG"
            and self.netlist.net_of(ref, "3") == "VDIE_BENCH"
        ]
        self.assertEqual(len(source_links), 1)
        self.assertEqual(self.netlist.net_of(source_links[0], "2"), "VDIE_SRC")

    def test_temperature_sensor_is_on_the_monitor_bus(self):
        temp = self.netlist.find(part="LM75B")
        self.assertEqual(len(temp), 1)
        self.assertEqual(self.netlist.net_of(temp[0], "1"), "SDA0")
        self.assertEqual(self.netlist.net_of(temp[0], "2"), "SCL0")

    def test_usb_power_enters_the_rail_through_one_diode(self):
        usb_conn = self.netlist.find(part="USB_A")[0]
        self.assertEqual(
            self.netlist.components[usb_conn].footprint,
            "Connector_USB:USB_A_Molex_105057_Vertical",
        )
        self.assertEqual(self.netlist.net_of(usb_conn, "1"), "VUSB_RAW")
        self.assertEqual(self.netlist.net_of(usb_conn, "2"), "USB_DM")
        self.assertEqual(self.netlist.net_of(usb_conn, "3"), "USB_DP")
        self.assertEqual(self.netlist.net_of(usb_conn, "4"), "GND")
        self.assertEqual(self.netlist.net_of(usb_conn, "SH"), "GND")
        jp_usb = check.two_pin_between(self.netlist, "Jumper_2_Open", "VUSB_RAW", "VUSB")
        self.assertEqual(len(jp_usb), 1)
        diode = check.two_pin_between(self.netlist, "D_Schottky", "VUSB", "5V_RAIL")
        self.assertEqual(len(diode), 1)
        self.assertEqual(self.netlist.net_of(diode[0], "1"), "5V_RAIL")
        self.assertEqual(self.netlist.net_of(diode[0], "2"), "VUSB")
        on_usb = [
            ref
            for ref, _pin in self.netlist.pins("VUSB")
            if self.netlist.components[ref].part != "PWR_FLAG"
        ]
        self.assertEqual(sorted(on_usb), sorted([jp_usb[0], diode[0]]))


class FailureTest(unittest.TestCase):
    """Each fault is injected into a copy of the netlist and must fail the named check."""

    def setUp(self):
        self.text = NETLIST.read_text(encoding="utf-8")

    def write(self, text):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        path = Path(directory) / "board.net"
        path.write_text(text, encoding="utf-8")
        return path

    def failures(self, text, **kwargs):
        report, _netlist = run_check(self.write(text), **kwargs)
        self.assertIsNotNone(report)
        return report.failures

    def assertFails(self, text, fragment, **kwargs):
        failures = self.failures(text, **kwargs)
        self.assertTrue(
            any(fragment in f for f in failures),
            f"expected a failure containing {fragment!r}, got {failures}",
        )

    def node_block(self, ref, pin):
        """A netlist node as kicad-cli writes it: one node over five lines."""
        match = re.search(
            r'\n\t\t\t\(node\n\t\t\t\t\(ref "'
            + re.escape(ref)
            + r'"\)\n\t\t\t\t\(pin "'
            + re.escape(pin)
            + r'"\)(?:.|\n)*?\n\t\t\t\)',
            self.text,
        )
        self.assertIsNotNone(match, (ref, pin))
        return match.group(0)

    def remove_node(self, text, ref, pin):
        block_ = self.node_block(ref, pin)
        self.assertIn(block_, text)
        return text.replace(block_, "", 1)

    def move_node(self, text, ref, pin, to_net):
        block_ = self.node_block(ref, pin)
        text = text.replace(block_, "", 1)
        target = re.search(
            r'\(name "' + re.escape(to_net) + r'"\)\n\t\t\t\(class "Default"\)', text
        )
        self.assertIsNotNone(target, to_net)
        return text[: target.end()] + block_ + text[target.end() :]

    def add_node(self, text, net, ref, pin, pintype="passive"):
        """Connect a pin to ``net``, taking it off any net it was on."""
        if re.search(node_pattern(ref, pin), text):
            text = self.remove_node(text, ref, pin)
        target = re.search(
            r'\(name "' + re.escape(net) + r'"\)\n\t\t\t\(class "Default"\)', text
        )
        self.assertIsNotNone(target, net)
        block_ = (
            f'\n\t\t\t(node\n\t\t\t\t(ref "{ref}")\n\t\t\t\t(pin "{pin}")'
            f'\n\t\t\t\t(pintype "{pintype}")\n\t\t\t)'
        )
        return text[: target.end()] + block_ + text[target.end() :]

    def mark_component(self, text, ref, flag):
        header = f'(comp\n\t\t\t(ref "{ref}")'
        self.assertIn(header, text)
        return text.replace(header, f'{header}\n\t\t\t(property (name "{flag}"))', 1)

    def test_rewired_mezzanine_pin_fails(self):
        self.assertFails(
            self.move_node(self.text, "J1", "4", "CLK"), "match their board net"
        )

    def test_mezzanine_footprint_back_to_the_plug_fails(self):
        text = self.text.replace("70DS-0.4V-4.0-02", "70DP-0.4V-02")
        self.assertNotEqual(text, self.text)
        self.assertFails(text, "70DS receptacle footprint")

    def test_library_symbol_with_the_plug_footprint_fails(self):
        lib = LIBRARY.read_text(encoding="utf-8").replace(
            "70DS-0.4V-4.0-02", "70DP-0.4V-02"
        )
        self.assertFails(
            self.text,
            "project library symbol names the 70DS",
            lib_fp=check.library_footprint(lib),
        )

    def test_ground_pin_off_ground_fails(self):
        self.assertFails(
            self.move_node(self.text, "J1", "10", "CLK"),
            "shared ground pins are on GND",
        )

    def test_missing_mezzanine_pin_fails(self):
        self.assertFails(
            self.remove_node(self.text, "J1", "44"), "70 mezzanine pins accounted for"
        )

    def test_esd_part_on_a_guarded_line_fails(self):
        self.assertFails(self.add_node(self.text, "F1", "D1", "2"), "guarded bus F1")

    def test_test_point_on_a_guarded_line_fails(self):
        self.assertFails(self.add_node(self.text, "S2", "TP1", "1"), "guarded bus S2")

    def test_controller_pin_on_a_guarded_line_fails(self):
        self.assertFails(
            self.add_node(self.text, "S3", "U1", "1", "bidirectional"), "guarded bus S3"
        )

    def test_tvs_removed_from_vpp_fails(self):
        _report, netlist = run_check()
        tvs = check.two_pin_between(netlist, "D_TVS", "VPP_PROT", "GND")[0]
        self.assertFails(self.remove_node(self.text, tvs, "1"), "VPP: low-leakage TVS")

    def test_vpp_series_resistor_removed_fails(self):
        _report, netlist = run_check()
        resistor = check.two_pin_between(netlist, "R", "VPP", "VPP_PROT")[0]
        self.assertFails(
            self.remove_node(self.text, resistor, "1"),
            "VPP: series resistor at the connector",
        )

    def test_vpp_tvs_moved_onto_the_die_net_fails(self):
        _report, netlist = run_check()
        tvs = check.two_pin_between(netlist, "D_TVS", "VPP_PROT", "GND")[0]
        self.assertFails(
            self.move_node(self.text, tvs, "1", "VPP"), "VPP: the die net holds only"
        )

    def test_catch_diode_removed_fails(self):
        _report, netlist = run_check()
        diode = check.two_pin_between(netlist, "D_Schottky", "SW", "GND")[0]
        self.assertFails(self.remove_node(self.text, diode, "1"), "SW: Schottky catch")

    def test_ldo_ilim_floating_fails(self):
        self.assertFails(
            self.remove_node(self.text, "U3", "5"), "ILIM (pin 5) tied to ground"
        )

    def test_ldo_pgfb_on_the_output_fails(self):
        self.assertFails(
            self.move_node(self.text, "U3", "6", "VDIE_REG"), "PGFB (pin 6) on a divider"
        )

    def test_ldo_set_bypass_removed_fails(self):
        _report, netlist = run_check()
        cap = check.two_pin_between(netlist, "C", "VDIE_SET", "GND")[0]
        self.assertFails(self.remove_node(self.text, cap, "1"), "bypass capacitor")

    def test_no_translators_or_controller_side_nets_remain(self):
        _report, netlist = run_check()
        self.assertEqual(netlist.find(part="SN74LVC1T45"), [])
        self.assertNotIn('(name "CTRL_', self.text)

    def test_part_joining_the_5v_rail_to_the_die_supply_fails(self):
        _report, netlist = run_check()
        cap = check.two_pin_between(netlist, "C", "5V_RAIL", "GND", value="1u")[0]
        for net in ("VDIE_SRC", "VDIE_REG", "DVDD"):
            with self.subTest(net=net):
                self.assertFails(
                    self.move_node(self.text, cap, "2", net), "joins the 5 V rail"
                )

    def test_extra_zero_ohm_bridge_from_5v_to_core_supply_fails(self):
        # Keep R44 and both input capacitors in place. Only the rail guard
        # should catch the extra link across the regulator and enable switch.
        start = self.text.index('(comp\n\t\t\t(ref "R44")')
        link = check.block(self.text, start)
        bridge = link.replace('(ref "R44")', '(ref "R100")')
        text = self.text.replace(link, f"{link}\n\t\t{bridge}", 1)
        text = self.add_node(text, "5V_RAIL", "R100", "1")
        text = self.add_node(text, "VDD", "R100", "2")
        self.assertFails(text, "joins the 5 V rail")

    def test_second_part_on_the_set_pin_fails(self):
        _report, netlist = run_check()
        cap = check.two_pin_between(netlist, "C", "5V_RAIL", "GND", value="1u")[0]
        extra_link = self.move_node(self.text, cap, "2", "VDIE_SET")
        self.assertFails(extra_link, "SET fixed at 3.3 V")
        self.assertFails(self.mark_component(extra_link, cap, "dnp"), "SET fixed at 3.3 V")

    def test_regulator_parts_excluded_from_assembly_fail(self):
        required = {"R37", "C5", "C23"}
        for ref in sorted(required):
            for flag in ("dnp", "exclude_from_bom"):
                with self.subTest(ref=ref, flag=flag):
                    netlist = self.write(self.mark_component(self.text, ref, flag))
                    export_jlcpcb_assembly_files(netlist, BOARD_DIR / "lib", netlist.parent)
                    for name in ("board-jlcpcb-bom.csv", "board-jlcpcb-cpl.csv"):
                        with (netlist.parent / name).open(encoding="utf-8", newline="") as f:
                            ordered = {
                                designator for row in csv.DictReader(f)
                                for designator in row["Designator"].split(",")
                            }
                        self.assertEqual(ordered & required, required - {ref}, name)
                    report, _ = run_check(netlist)
                    self.assertEqual(len(report.failures), 1, report.failures)
                    self.assertIn(f"omitted from SMT assembly: {ref}", report.failures[0])

    def test_set_resistor_requires_order_code_and_smt_footprint(self):
        part = check.read_netlist(NETLIST).components["R37"]
        start = self.text.index('(comp\n\t\t\t(ref "R37")')
        comp = check.block(self.text, start)
        tht = "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical"
        for description, excluded in (
            ("missing LCSC code", comp.replace(f'"{part.assembly.lcsc}"', '""')),
            ("missing footprint", comp.replace(f'"{part.footprint}"', '""')),
            ("through-hole footprint", comp.replace(part.footprint, tht)),
        ):
            with self.subTest(reason=description):
                self.assertFails(self.text.replace(comp, excluded, 1), "omitted from SMT assembly: R37")

    def test_pump_out_series_resistor_removed_fails(self):
        _report, netlist = run_check()
        resistor = check.two_pin_between(netlist, "R", "PUMP_OUT", "PUMP_PROT")[0]
        self.assertFails(
            self.remove_node(self.text, resistor, "1"),
            "PUMP_OUT: series resistor at the connector",
        )

    def test_monitor_connector_moved_onto_the_pump_out_die_net_fails(self):
        self.assertFails(
            self.move_node(self.text, "J5", "1", "PUMP_OUT"),
            "PUMP_OUT: the die net holds only",
        )

    def test_pump_out_tvs_moved_onto_the_die_net_fails(self):
        _report, netlist = run_check()
        tvs = check.two_pin_between(netlist, "D_TVS", "PUMP_PROT", "GND")[0]
        self.assertFails(
            self.move_node(self.text, tvs, "1", "PUMP_OUT"),
            "PUMP_OUT: the die net holds only",
        )

    def test_usb_diode_reversed_fails(self):
        _report, netlist = run_check()
        diode = check.two_pin_between(netlist, "D_Schottky", "VUSB", "5V_RAIL")[0]
        text = self.move_node(self.text, diode, "1", "VUSB")
        self.assertFails(text, "cathode on the rail")

    def test_usb_diode_removed_fails(self):
        _report, netlist = run_check()
        diode = check.two_pin_between(netlist, "D_Schottky", "VUSB", "5V_RAIL")[0]
        self.assertFails(self.remove_node(self.text, diode, "2"), "cathode on the rail")

    def test_usb_pad_back_on_the_rail_fails(self):
        self.assertFails(
            self.move_node(self.text, "JP7", "2", "5V_RAIL"), "JP_USB"
        )

    def test_relay_normally_closed_contact_off_ground_fails(self):
        self.assertFails(
            self.move_node(self.text, "K1", "12", "VPP_SRC"),
            "normally-closed contact is GND",
        )

    def test_relay_driver_without_pull_down_fails(self):
        _report, netlist = run_check()
        coil = netlist.net_of("K1", "A2")
        gate = next(
            netlist.net_of(ref, "1")
            for ref in netlist.find(part="Q_NMOS_GSD")
            if netlist.net_of(ref, "3") == coil
        )
        pulldown = check.two_pin_between(netlist, "R", gate, "GND")[0]
        self.assertFails(self.remove_node(self.text, pulldown, "1"), "gate pulled down")

    def test_series_resistor_removed_from_vprog_fails(self):
        _report, netlist = run_check()
        resistor = check.two_pin_between(netlist, "R", "VPROG_R", "VPROG_SRC")[0]
        self.assertFails(
            self.remove_node(self.text, resistor, "1"), "VPROG: series resistor"
        )

    def test_isolation_link_removed_from_a_control_line_fails(self):
        _report, netlist = run_check()
        link = check.two_pin_between(netlist, "R", "T_RST_N", "RST_N", value="0R")[0]
        self.assertFails(
            self.remove_node(self.text, link, "2"), "RST_N: controller-side 0R isolation link"
        )

    def test_isolation_link_value_not_zero_fails(self):
        _report, netlist = run_check()
        link = check.two_pin_between(netlist, "R", "T_RST_N", "RST_N", value="0R")[0]
        text = re.sub(
            rf'(\(comp\s+\(ref "{link}"\)\s+\(value ")0R("\))',
            r"\g<1>10k\g<2>",
            self.text,
            count=1,
        )
        self.assertNotEqual(text, self.text)
        self.assertFails(text, "RST_N: controller-side 0R isolation link")

    def test_die_regulator_output_capacitor_removed_fails(self):
        _report, netlist = run_check()
        cap = check.two_pin_between(netlist, "C", "VDIE_REG", "GND")[0]
        self.assertFails(
            self.remove_node(self.text, cap, "1"), "two 10u/25V output capacitors"
        )

    def test_blg_esd_jumper_value_not_zero_fails(self):
        netlist = check.read_netlist(NETLIST)
        r_jmp = check.two_pin_between(netlist, "R", "BLG_I_MON_H", "BLG_I_MON_ESD", value="0R")[0]
        text = re.sub(
            rf'(\(comp\s+\(ref "{re.escape(r_jmp)}"\)\s+\(value ")0R("\))',
            r"\g<1>10k\g<2>",
            self.text,
            count=1,
        )
        self.assertNotEqual(text, self.text)
        self.assertFails(text, "BLG_I_MON: bare above-3.3 V")

    def test_relay_led_high_side_dark_gate_removed_fails(self):
        self.assertFails(
            self.remove_node(self.text, "Q9", "3"),
            "dark-gated HV indicators",
        )
        self.assertFails(
            self.remove_node(self.text, "Q11", "3"),
            "LED_EN gates all three rail LEDs",
        )

    def test_esd_part_removed_from_a_header_branch_fails(self):
        self.assertFails(
            self.remove_node(self.text, "D1", "1"), "CLK: series resistor and ESD part"
        )

    def test_pull_up_removed_from_a_select_fails(self):
        self.assertFails(
            self.remove_node(self.text, "R13", "2"), "CS_N_AF: safe-default pull-up"
        )

    def test_bench_drive_jumper_removed_fails(self):
        self.assertFails(
            self.remove_node(self.text, "JP1", "2"), "CLK: bench-drive jumper"
        )

    def test_dangling_net_fails(self):
        self.assertFails(
            self.remove_node(self.text, "J6", "1"), "joins at least two pins"
        )

    def test_controller_line_on_the_wrong_pad_fails(self):
        self.assertFails(
            self.move_node(self.text, "U1", "35", "T_SPI_MOSI"),
            "controller lines are on their STM32G431RBT6 pads",
        )

    def test_antifuse_net_with_duplicate_test_point_fails(self):
        self.assertFails(
            self.add_node(self.text, "IREF", "TP1", "1"), "IREF: bench-supplied"
        )

    def test_bare_hv_j11_esd_removed_fails(self):
        _report, netlist = run_check()
        esd = check.two_pin_between(netlist, "D_TVS", "VDDH_I_H", "GND")[0]
        self.assertFails(
            self.remove_node(self.text, esd, "1"), "VDDH_I: bare above-3.3 V"
        )

    def test_vprog_tvs_removed_fails(self):
        _report, netlist = run_check()
        tvs = check.two_pin_between(netlist, "D_TVS", "VPROG", "GND")[0]
        self.assertFails(
            self.remove_node(self.text, tvs, "1"), "VPROG: 6.0 V unidirectional TVS"
        )

    def test_conflicting_net_declarations_with_disjoint_pins_are_rejected(self):
        clock = re.search(r'\(net\s+\(code "(\d+)"\)\s+\(name "T_CLK"\)', self.text)
        self.assertIsNotNone(clock)
        clock_code = clock.group(1)
        # Leave JP1 on T_CLK and put U1.42 in a separate record.
        text = self.remove_node(self.text, "U1", "42")
        mcu_pin = self.node_block("U1", "42")
        for code, name, error in (
            ("999", "T_CLK", "duplicate net name 'T_CLK'"),
            (clock_code, "T_CLK_COPY", f"duplicate net code '{clock_code}'"),
        ):
            with self.subTest(code=code, name=name):
                extra = f'\n\t\t(net (code "{code}") (name "{name}"){mcu_pin})'
                malformed = text.replace("\n\t(nets\n", f"\n\t(nets{extra}\n", 1)
                with self.assertRaisesRegex(check.NetlistError, error):
                    check.read_netlist(self.write(malformed))

    def test_records_outside_their_empty_section_are_rejected(self):
        for section in ("components", "nets"):
            with self.subTest(section=section):
                start = self.text.index(f"\n\t({section}\n") + 2
                original = check.block(self.text, start)
                header, records = original[:-1].split("\n", 1)
                malformed = self.text.replace(original, f"{header})\n{records}", 1)
                with self.assertRaisesRegex(check.NetlistError, f"no records in '{section}'"):
                    check.read_netlist(self.write(malformed))

    def test_unparseable_netlist_is_rejected(self):
        report, error = run_check(self.write('(export (version "E") (nets'))
        self.assertIsNone(report)
        self.assertIsInstance(error, (check.NetlistError, ValueError))

    def test_stray_parenthesis_is_rejected_by_the_reader(self):
        report, error = run_check(self.write('(export (version "E") (nets)) )'))
        self.assertIsNone(report)
        self.assertIsInstance(error, ValueError)
        self.assertIn("unbalanced parentheses", str(error))

    def test_missing_netlist_is_rejected(self):
        report, error = run_check(REPO_ROOT / "board/build/does-not-exist.net")
        self.assertIsNone(report)
        self.assertIsInstance(error, check.NetlistError)

    def test_tampered_upstream_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            upstream = Path(tmp) / "motherboards.kicad_sch"
            upstream.write_text(
                UPSTREAM.read_text(encoding="utf-8") + "\n", encoding="utf-8"
            )
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--upstream", str(upstream)],
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("sha256", result.stderr)


class CliTest(unittest.TestCase):
    def test_cli_passes_on_the_committed_netlist(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT)], capture_output=True, text=True, check=False
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("0 failed", result.stdout)

    def test_cli_fails_on_a_bad_netlist(self):
        text = NETLIST.read_text(encoding="utf-8").replace(
            "70DS-0.4V-4.0-02", "70DP-0.4V-02"
        )
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "board.net"
            bad.write_text(text, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--netlist", str(bad), "--quiet"],
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("70DS", result.stdout)

    def test_committed_netlist_is_not_a_stale_export(self):
        """The export carries the sheet names of the committed schematic files."""
        for sheet in (
            "board",
            "controller",
            "control",
            "headers",
            "power",
            "program",
            "guarded_bus",
            "monitor",
        ):
            self.assertIn(
                f'(value "{sheet}.kicad_sch")',
                NETLIST.read_text(encoding="utf-8"),
                sheet,
            )


class SchematicInputTest(unittest.TestCase):
    """A damaged input file is reported as an error, never as a traceback."""

    def test_generator_reports_a_truncated_upstream_schematic(self):
        spec = importlib.util.spec_from_file_location("board_schematic", GENERATOR)
        generator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(generator)
        text = UPSTREAM.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            cut = Path(tmp) / "motherboards.kicad_sch"
            cut.write_text(text[: text.index("\n\t(")], encoding="utf-8")
            generator.UPSTREAM_SCH = cut
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = generator.main([])
        self.assertEqual(code, 1)
        self.assertIn(
            "ERROR: motherboards.kicad_sch: unbalanced parentheses", stderr.getvalue()
        )

    def test_generator_refuses_a_motherboard_schematic_without_the_70_pin_symbol(self):
        spec = importlib.util.spec_from_file_location("board_schematic", GENERATOR)
        generator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(generator)
        text = UPSTREAM.read_text(encoding="utf-8")
        renumbered = text.replace('(number "70"\n', '(number "700"\n', 1)
        self.assertNotEqual(renumbered, text)
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / "motherboards.kicad_sch"
            edited.write_text(renumbered, encoding="utf-8")
            generator.UPSTREAM_SCH = edited
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = generator.main([])
        self.assertEqual(code, 1)
        self.assertIn(
            "ERROR: motherboard symbol: expected one symbol with pins 1 to 70, found 0",
            stderr.getvalue(),
        )


class SchematicCurrentTest(unittest.TestCase):
    """board/*.kicad_sch is generated from the pin map; the committed files must be current."""

    SHEETS = (
        "board",
        "controller",
        "control",
        "headers",
        "power",
        "program",
        "guarded_bus",
        "monitor",
    )

    def test_committed_schematic_is_current(self):
        result = subprocess.run(
            [sys.executable, str(GENERATOR)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("8 schematic files are current", result.stdout)

    def test_generator_reproduces_the_committed_schematic(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, str(GENERATOR), "--write", "--output", tmp],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            for sheet in self.SHEETS:
                generated = (Path(tmp) / f"{sheet}.kicad_sch").read_bytes()
                self.assertEqual(
                    generated, (BOARD_DIR / f"{sheet}.kicad_sch").read_bytes(), sheet
                )

    def test_generator_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            outputs = []
            for run in ("a", "b"):
                subprocess.run(
                    [
                        sys.executable,
                        str(GENERATOR),
                        "--write",
                        "--output",
                        f"{tmp}/{run}",
                        "--quiet",
                    ],
                    check=True,
                )
                outputs.append((Path(tmp) / run / "board.kicad_sch").read_bytes())
            self.assertEqual(outputs[0], outputs[1])

    def test_generated_sheets_use_project_libraries_only(self):
        libs = set()
        for sheet in self.SHEETS:
            text = (BOARD_DIR / f"{sheet}.kicad_sch").read_text(encoding="utf-8")
            self.assertEqual(text.count("("), text.count(")"), sheet)
            self.assertIn('(generator_version "10.0")', text)
            libs.update(re.findall(r'\(lib_id "([^"]+)"', text))
        self.assertTrue(libs)
        self.assertTrue(all(lib.startswith("board:") for lib in libs), libs)

    def test_library_symbols_used_are_all_in_the_project_library(self):
        library = LIBRARY.read_text(encoding="utf-8")
        names = set(re.findall(r'\n\t\(symbol "([^"]+)"\n', library))
        used = set()
        for sheet in self.SHEETS:
            used.update(
                lib.split(":", 1)[1]
                for lib in re.findall(
                    r'\(lib_id "([^"]+)"',
                    (BOARD_DIR / f"{sheet}.kicad_sch").read_text(encoding="utf-8"),
                )
            )
        self.assertTrue(used <= names, used - names)

    def test_footprint_libraries_of_the_board_are_registered(self):
        table = (BOARD_DIR / "fp-lib-table").read_text(encoding="utf-8")
        for name in ("Connector_Mezzanine", "board"):
            self.assertIn(f'(name "{name}")', table)
            self.assertTrue((BOARD_DIR / "lib" / f"{name}.pretty").is_dir())
        self.assertIn(
            '(name "board")', (BOARD_DIR / "sym-lib-table").read_text(encoding="utf-8")
        )


if __name__ == "__main__":
    unittest.main()
