#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the test board's netlist against the board pin map.

``board/build/board.net`` is the export of ``board/board.kicad_sch`` made with
``kicad-cli sch export netlist``. This script reads it with the Python standard
library only, so it runs where KiCad is not installed, and checks:

Mezzanine
    Every pad the pin map puts on a mezzanine pin is on that pin's net; the
    shared ground pins from the board-side symbol are on ``GND``; all 70 pins
    are accounted for, none missing and none on two nets. The mezzanine
    carries the ``70DS`` receptacle footprint, never the ``70DP`` plug.

Guarded bus
    ``F1``-``F4``, ``S1``-``S4`` and ``GUARD`` have the mezzanine pin and the
    centre conductor of one triaxial connector, and nothing else: no ESD part,
    test point, header or controller pin.

Program paths
    ``VPP``, ``VPROG`` and ``PUMP_OUT`` each pass through a changeover relay
    whose normally-closed contact is ground and whose coil is off when the
    controller is unpowered, so the unpowered state shorts them and opens each
    source input. ``VPP`` and ``PUMP_OUT`` carry a TVS diode and each has a
    series resistor at the mezzanine connector, on the die side of the switch,
    the TVS, the test point and the monitor, so nothing else conducts onto
    its die net. ``VPROG`` has a series resistor from its source connector.

Control lines, controller and board input
    Each control line runs at 3.3 V with no translator, and has its series
    resistor and ESD part to the header, its safe-default pull resistor,
    and the controller pin the design assigns it. USB power reaches the 5 V
    rail through one diode, cathode on the rail, so the bench input has no path
    on the board back into the USB cable.

Die supply
    The 33k SET resistor and both 10u/25V output capacitors must be included in
    the SMT order. All connections count when checking for unwanted links.

Parts are found by their library part, footprint and connections, never by
reference designator, so re-annotating the schematic cannot hide a mistake.

``read_netlist`` is the one reader of this export. The PCB generator, the
pre-fabrication audit and the digital-twin HIL take their components and
connectivity from it as well, so they cannot disagree with these checks.

Usage, from the repository root::

    python3 scripts/board_netlist_check.py [--netlist PATH] [--pinmap PATH]

Exits 0 when every check passes, 1 otherwise, printing each failure.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_sexp import block, find_all, parse_sexp, value  # noqa: E402
from kicad_footprint import footprint_pad_layers  # noqa: E402
import board_pinmap  # noqa: E402
from board_pinmap import ground_pins, read_pinmap  # noqa: E402

PINMAP_FILE = REPO_ROOT / "docs/board/pinmap.csv"
NETLIST_FILE = REPO_ROOT / "board/build/board.net"
BOARD_LIB_DIR = REPO_ROOT / "board/lib"
SYMBOL_LIB_FILE = BOARD_LIB_DIR / "board.kicad_sym"

MEZZANINE_REF = "J1"
MEZZANINE_PART = "70pin_ws_default_mezzanine_motherboard"
MEZZANINE_PIN_COUNT = 70
RECEPTACLE_MARK = "70DS"
PLUG_MARK = "70DP"

GROUND_NET = "GND"
SPARE_PREFIX = "SPARE_P"
DIE_SUPPLY_IO = "DVDD"
CONTROLLER_3V3 = "3V3"
CONTROLLER_VDDA = "VDDA_MCU"
RAIL_NET = "5V_RAIL"
USB_NET = "VUSB"
USB_RAW_NET = "VUSB_RAW"
MCU_VDD_PADS = ("1", "16", "32", "48", "64")
MCU_VDDA_PADS = ("28", "29")
MCU_GND_PADS = ("15", "27", "31", "47", "63")

GUARDED_BUS = ("F1", "F2", "F3", "F4", "S1", "S2", "S3", "S4", "GUARD")
TRIAX_FOOTPRINT = "board:Triax_Trompeter_CBJ70"
GUARDED_SMA_FOOTPRINT = TRIAX_FOOTPRINT  # backward-compatible alias for guarded-bus connector footprint
SHIELD_PREFIX = "SHIELD_"

PUMP_NET = "PUMP_OUT"
PUMP_PROTECTED = "PUMP_PROT"
VPP_PROTECTED = "VPP_PROT"

ANTIFUSE_HEADER_NETS = (
    "VDDH_I",
    "VDDH_II",
    "VDDH_III",
    "VCLAMP",
    "IREF",
    "PLG_I",
    "VSS_ANALOG",
    "LEG_VDD",
    "VDDL",
    "BLG_I_MON",
    "BLG_II",
    "PLG_II",
    "BLG_III",
    "PLG_III",
    "PUMP_PGOOD",
    "ADC_VBIAS",
    "ADC_IN",
)
BARE_HV_RAIL_NETS = ("VDDH_I", "VDDH_II", "VDDH_III")
BARE_HV_BITLINE_NETS = ("BLG_I_MON", "BLG_II", "BLG_III")
BARE_HV_HEADER_NETS = BARE_HV_RAIL_NETS + BARE_HV_BITLINE_NETS
ESD_LINK_SUFFIX = "_ESD"
CONTROL_COAX_LINES = ("CLK", "RO_OUT")
ANALOG_COAX_NETS = ("IREF", "VCLAMP", "I_IN_EXT")
SMA_FOOTPRINT_MARK = "SMA_"

CONTROL_LINES = (
    ("CLK", True),
    ("RST_N", True),
    ("SPI_SCLK", True),
    ("SPI_MOSI", True),
    ("SPI_MISO", False),
    ("CS_N_AF", True),
    ("CS_N_EF", True),
    ("CS_N_AUX", True),
    ("CS_N_SEL", True),
    ("RO_OUT", False),
    ("READY", False),
    ("CS_N_RF", True),
    ("BUSY_AF", False),
)
PULL_UP_NETS = ("CS_N_AF", "CS_N_EF", "CS_N_AUX", "CS_N_SEL", "CS_N_RF")
PULL_DOWN_NETS = ("RST_N",)
JUMPER_PREFIX = "T_"
HEADER_SUFFIX = "_H"

MCU_PART = "STM32G431RBT6"
TEENSY_PART = MCU_PART  # backward-compatible constant alias for controller part queries
CONTROLLER_TABLE = {
    "18": "VPP_EN",
    "19": "VPROG_EN",
    "20": "PUMP_SW",
    "21": "DIE_EN",
    "42": "T_CLK",
    "22": "T_RST_N",
    "37": "T_SPI_MOSI",
    "35": "T_SPI_SCLK",
    "23": "T_CS_N_AF",
    "24": "T_CS_N_EF",
    "25": "T_CS_N_AUX",
    "26": "T_CS_N_SEL",
    "36": "SPI_MISO",
    "12": "RO_OUT",
    "14": "READY",
    "30": "T_CS_N_RF",
    "17": "BUSY_AF",
    "34": "LID_CLOSED_N",
    "39": "LED_EN",
    "38": "STATUS_LED",
    "52": "LID_LED",
    "53": "CLK_LED",
    "54": "SPI_LED",
    "55": "FAULT_LED",
    "8": "VPP_MON",
    "9": "VPROG_MON",
    "10": "PUMP_MON",
    "11": "VDIE_MON",
    "13": "DIE_PG",
    "41": "SDA0",
    "40": "SCL0",
}
CONTROLLER_LINE_COUNT = len(CONTROLLER_TABLE)

PART = {
    "r": "R",
    "c": "C",
    "l": "L",
    "d": "D",
    "d_schottky": "D_Schottky",
    "d_tvs": "D_TVS",
    "led": "LED",
    "q_nmos": "Q_NMOS_GSD",
    "q_pmos": "Q_PMOS_GSD",
    "relay": "Relay_SPDT",
    "jumper2": "Jumper_2_Open",
    "jumper3": "Jumper_3_Open",
    "testpoint": "TestPoint",
    "opamp": "TLV9062xD",
    "ina": "INA228",
    "mcu": "STM32G431RBT6",
    "teensy": "STM32G431RBT6",
    "usba": "USB_A",
    "usb_esd": "USBLC6-2SC6",
    "xtal": "Crystal_GND24",
    "ldo_mcu": "AP2112K-3.3",
    "conn_1x2": "Conn_01x02",
    "conn_1x5": "Conn_01x05",
    "conn_coax": "Conn_Coaxial",
    "conn_triax": "Conn_Triax",
    "temp": "LM75B",
    "ldo": "LT3045xDD",
}


class NetlistError(Exception):
    pass


@dataclass(frozen=True)
class AssemblyFields:
    lcsc: str = ""
    is_dnp: bool = False
    excl_bom: bool = False

    def in_smt_order(self, pad_layers: Iterable[Sequence[str]]) -> bool:
        """The JLCPCB BOM and placement file include parts with an SMT copper pad."""
        if self.is_dnp or self.excl_bom or not self.lcsc:
            return False
        return any(
            "*.Cu" not in layers and any(layer.endswith(".Cu") for layer in layers)
            for layers in pad_layers
        )


@dataclass
class Component:
    ref: str
    value: str
    footprint: str
    lib: str
    part: str
    function: str
    assembly: AssemblyFields = AssemblyFields()


@dataclass
class Netlist:
    components: dict = field(default_factory=dict)
    nets: dict = field(default_factory=dict)

    def part(self, ref):
        return self.components[ref].part

    def pins(self, net):
        return sorted(self.nets.get(net, []))

    def of_part(self, ref):
        return sorted(
            (net, pin)
            for net, nodes in self.nets.items()
            for r, pin in nodes
            if r == ref
        )

    def net_of(self, ref, pin):
        hits = [net for net, nodes in self.nets.items() if (ref, pin) in nodes]
        return hits[0] if hits else None

    def find(self, part=None, footprint=None, value=None):
        return sorted(
            ref
            for ref, c in self.components.items()
            if (part is None or c.part == part)
            and (footprint is None or footprint in c.footprint)
            and (value is None or c.value == value)
        )


def component_fields_and_properties(comp):
    """KiCad exports custom fields as well as valueless properties such as dnp."""
    fields = {
        value(f, "name"): f[2] if len(f) > 2 else ""
        for f in find_all(comp, "field")
    }
    props = {value(p, "name"): value(p, "value") or "" for p in find_all(comp, "property")}
    return fields, props


def _records(parent, keyword):
    return [
        child
        for child in parent[1:]
        if isinstance(child, list) and child and child[0] == keyword
    ]


def read_netlist(path):
    if not path.is_file():
        raise NetlistError(
            f"netlist not found: {path}; run kicad-cli sch export netlist (see board/README.md)"
        )
    root = parse_sexp(path.read_text(encoding="utf-8"), path)
    if len(root) != 1 or not isinstance(root[0], list) or root[0][:1] != ["export"]:
        raise NetlistError(f"{path}: not a KiCad s-expression netlist")
    components = _records(root[0], "components")
    nets = _records(root[0], "nets")
    if len(components) != 1 or len(nets) != 1:
        raise NetlistError(f"{path}: expected one 'components' and one 'nets' section")

    netlist = Netlist()
    for comp in _records(components[0], "comp"):
        ref = value(comp, "ref")
        sources = find_all(comp, "libsource")
        lib = value(sources[0], "lib") if sources else None
        part = value(sources[0], "part") if sources else None
        if not ref or not part:
            raise NetlistError(
                f"{path}: component without a reference or a library part"
            )
        fields, props = component_fields_and_properties(comp)
        netlist.components[ref] = Component(
            ref,
            value(comp, "value") or "",
            value(comp, "footprint") or "",
            lib or "",
            part or "",
            fields.get("Function", ""),
            AssemblyFields(
                lcsc=fields.get("LCSC", props.get("LCSC", "")),
                is_dnp="dnp" in props,
                excl_bom="exclude_from_bom" in props,
            ),
        )
    if not netlist.components:
        raise NetlistError(f"{path}: no records in 'components' section")

    codes_by_name = {}
    names_by_code = {}
    pin_nets = {}
    for net in _records(nets[0], "net"):
        name = value(net, "name")
        code = value(net, "code")
        if not (isinstance(name, str) and name and isinstance(code, str) and code):
            raise NetlistError(f"{path}: net without a name or code")
        if name in codes_by_name:
            raise NetlistError(
                f"{path}: duplicate net name {name!r} (codes {codes_by_name[name]!r} and {code!r})"
            )
        if code in names_by_code:
            raise NetlistError(
                f"{path}: duplicate net code {code!r} (names {names_by_code[code]!r} and {name!r})"
            )
        codes_by_name[name] = code
        names_by_code[code] = name

        pins = []
        for node in _records(net, "node"):
            ref, pin = value(node, "ref"), value(node, "pin")
            other = pin_nets.setdefault((ref, pin), name)
            if other != name:
                raise NetlistError(f"{path}: {ref} pin {pin} is on both {other} and {name}")
            pins.append((ref, pin))
        if pins:
            netlist.nets[name] = pins
    if not netlist.nets:
        raise NetlistError(f"{path}: no records in 'nets' section with pins")
    return netlist


def library_footprint(lib_text):
    """Footprint named on the project library's board-side mezzanine symbol."""
    for match in re.finditer(r'\n\t\(symbol "([^"]+)"\n', lib_text):
        if match.group(1) != MEZZANINE_PART:
            continue
        symbol = parse_sexp(block(lib_text, match.start() + 2), SYMBOL_LIB_FILE.name)[0]
        return next(
            (p[2] for p in find_all(symbol, "property") if p[1] == "Footprint"), ""
        )
    raise NetlistError(f"{SYMBOL_LIB_FILE.name}: symbol {MEZZANINE_PART} not found")


class Report:
    def __init__(self):
        self.failures = []
        self.passes = []

    def check(self, ok, message):
        (self.passes if ok else self.failures).append(message)
        return ok

    def summary(self):
        lines = [
            f"board netlist check: {len(self.passes)} passed, {len(self.failures)} failed"
        ]
        lines += [f"  ok    {m}" for m in self.passes] + [
            f"  FAIL  {m}" for m in self.failures
        ]
        return "\n".join(lines)


def check_mezzanine(report, netlist, rows, grounds, lib_fp):
    mezz = netlist.find(part=MEZZANINE_PART)
    report.check(
        len(mezz) == 1, f"one mezzanine symbol in the netlist (found {len(mezz)})"
    )
    if len(mezz) != 1:
        return
    ref = mezz[0]
    component = netlist.components[ref]
    report.check(
        ref == MEZZANINE_REF, f"mezzanine reference is {MEZZANINE_REF} (found {ref})"
    )
    report.check(
        RECEPTACLE_MARK in component.footprint and PLUG_MARK not in component.footprint,
        f"mezzanine carries the {RECEPTACLE_MARK} receptacle footprint: {component.footprint}",
    )
    report.check(
        RECEPTACLE_MARK in lib_fp and PLUG_MARK not in lib_fp,
        f"project library symbol names the {RECEPTACLE_MARK} receptacle: {lib_fp}",
    )

    present = {int(pin) for net, pin in netlist.of_part(ref) if pin.isdigit()}
    expected = {}
    for row in rows:
        net = row["net"].strip() or f"{SPARE_PREFIX}{row['board_mezzanine_pin']}"
        expected[row["board_mezzanine_pin"]] = net
    for pin in grounds:
        if pin in expected:
            report.check(False, f"pin map puts a pad on shared ground pin {pin}")
        expected[pin] = GROUND_NET
    wrong = [
        f"pin {pin} on {netlist.net_of(ref, str(pin))}, expected {net}"
        for pin, net in sorted(expected.items())
        if netlist.net_of(ref, str(pin)) != net
    ]
    report.check(
        not wrong,
        f"all {len(rows)} pin map pins match their board net"
        + (f": {wrong}" if wrong else ""),
    )
    gnd_wrong = [
        pin for pin in sorted(grounds) if netlist.net_of(ref, str(pin)) != GROUND_NET
    ]
    report.check(
        not gnd_wrong,
        f"the {len(grounds)} shared ground pins are on {GROUND_NET}: {sorted(grounds)}"
        + (f" (wrong: {gnd_wrong})" if gnd_wrong else ""),
    )
    missing = sorted(set(range(1, MEZZANINE_PIN_COUNT + 1)) - present)
    extra = sorted(present - set(range(1, MEZZANINE_PIN_COUNT + 1)))
    overlap = sorted({row["board_mezzanine_pin"] for row in rows} & grounds)
    report.check(
        not missing
        and not extra
        and not overlap
        and len(present) == MEZZANINE_PIN_COUNT,
        f"all {MEZZANINE_PIN_COUNT} mezzanine pins accounted for: {len(rows)} pin map pins + "
        f"{len(grounds)} ground pins, none missing or double-assigned"
        + (
            f" (missing {missing}, extra {extra}, double {overlap})"
            if missing or extra or overlap
            else ""
        ),
    )


def two_pin_between(netlist, part, net_a, net_b, value=None):
    """References of ``part`` with one pin on each of the two nets."""
    found = []
    for ref in netlist.find(part=part, value=value):
        nets = {net for net, _pin in netlist.of_part(ref)}
        if nets == {net_a, net_b}:
            found.append(ref)
    return found


def check_guarded_bus(report, netlist, mezz_ref, pin_of_net):
    for net in GUARDED_BUS:
        nodes = netlist.pins(net)
        guarded_jacks = [
            ref
            for ref, pin in nodes
            if ref in netlist.components
            and netlist.components[ref].part == PART["conn_triax"]
            and netlist.components[ref].footprint == TRIAX_FOOTPRINT
            and pin == "1"
        ]
        ok = (
            nodes
            == sorted(
                [(mezz_ref, str(pin_of_net[net]))]
                + [(guarded_jacks[0], "1")] * (len(guarded_jacks) == 1)
            )
            if guarded_jacks
            else False
        )
        report.check(
            ok,
            f"guarded bus {net}: only the mezzanine pin and one CBJ70 3-lug PTFE triaxial jack, nothing else "
            f"(found {nodes})",
        )
        if len(guarded_jacks) == 1:
            shield_net = netlist.net_of(guarded_jacks[0], "2")
            shell_net = netlist.net_of(guarded_jacks[0], "3")
            report.check(
                shield_net == f"{SHIELD_PREFIX}{net}"
                and shield_net != GROUND_NET
                and shell_net == GROUND_NET
                and len(netlist.of_part(guarded_jacks[0])) == 3,
                f"triaxial jack {net}: inner guard (pin 2) strictly on isolated driven guard {shield_net} "
                f"(never {GROUND_NET}) and outer shell (pin 3) on {GROUND_NET}",
            )
            report.check(
                netlist.pins(shield_net) == [(guarded_jacks[0], "2")],
                f"shield net {shield_net} connects exclusively to its own triaxial inner guard (no cross-channel PCB strap block)",
            )


def relay_of(netlist, net, contact):
    """The SPDT relay whose ``contact`` (11 common, 12 NC, 14 NO) is on ``net``."""
    return [
        ref
        for ref in netlist.find(part=PART["relay"])
        if netlist.net_of(ref, contact) == net
    ]


def check_relay_short(report, netlist, net, no_net_expected=None, label=None):
    """A changeover relay shorts ``net`` to ground when its coil is off, and the coil is off unpowered.

    ``label`` names the line in the messages when ``net`` is not the die net itself.
    """
    name = label or net
    relays = relay_of(netlist, net, "11")
    if not report.check(
        len(relays) == 1,
        f"{name}: one shorting relay with its common contact on {net}",
    ):
        return None
    relay = relays[0]
    report.check(
        netlist.net_of(relay, "12") == GROUND_NET,
        f"{name}: the relay's normally-closed contact is {GROUND_NET}, "
        f"so the unpowered state shorts the net to ground",
    )
    coil_low = netlist.net_of(relay, "A2")
    drivers = [
        ref
        for ref in netlist.find(part=PART["q_nmos"])
        if netlist.net_of(ref, "3") == coil_low
    ]
    report.check(
        len(drivers) == 1, f"{name}: the relay coil's low side is on one N-FET drain"
    )
    if drivers:
        gate = netlist.net_of(drivers[0], "1")
        pulldowns = two_pin_between(netlist, PART["r"], gate, GROUND_NET)
        teensy = [
            ref
            for ref in netlist.find(part=PART["teensy"])
            if any(n == gate for n, _p in netlist.of_part(ref))
        ]
        report.check(
            netlist.net_of(drivers[0], "2") == GROUND_NET
            and len(pulldowns) == 1
            and len(teensy) == 1,
            f"{name}: coil driver source on {GROUND_NET}, gate pulled down (coil off when the controller is "
            f"unpowered) and driven from the controller on {gate}",
        )
    coil_high = netlist.net_of(relay, "A1")
    report.check(
        len(two_pin_between(netlist, PART["d_schottky"], coil_high, coil_low)) == 1,
        f"{name}: flyback diode across the relay coil",
    )
    no = netlist.net_of(relay, "14")
    if no_net_expected is not None:
        report.check(
            no == no_net_expected,
            f"{name}: the normally-open contact (source input) is on {no_net_expected}, "
            f"open in the unpowered state",
        )
    return relay


def check_pump_series(report, netlist, mezz_ref, pump_pin):
    """The PUMP_OUT series resistor at the connector: nothing else conducts onto the die net."""
    series = two_pin_between(netlist, PART["r"], PUMP_NET, PUMP_PROTECTED)
    report.check(
        len(series) == 1,
        f"{PUMP_NET}: series resistor at the connector between the die net and {PUMP_PROTECTED}",
    )
    if not series:
        return
    on_die = netlist.pins(PUMP_NET)
    others = [n for n in on_die if n[0] not in (mezz_ref, series[0])]
    report.check(
        (mezz_ref, str(pump_pin)) in on_die and len(on_die) == 2 and not others,
        f"{PUMP_NET}: the die net holds only mezzanine pin {pump_pin} and the series resistor; "
        f"the switch, the TVS, the test point and the monitor connector are behind it (found {on_die})",
    )


def check_vpp_series(report, netlist, mezz_ref, vpp_pin):
    """The VPP series resistor at the connector, on the die side of the switch, TVS, test point and divider.

    One part limits the program current and protects the die; the source connector reaches the
    relay's normally-open contact directly.
    """
    series = two_pin_between(netlist, PART["r"], "VPP", VPP_PROTECTED)
    report.check(
        len(series) == 1,
        f"VPP: series resistor at the connector between the die net and {VPP_PROTECTED}",
    )
    if not series:
        return
    on_die = netlist.pins("VPP")
    others = [n for n in on_die if n[0] not in (mezz_ref, series[0])]
    report.check(
        (mezz_ref, str(vpp_pin)) in on_die and len(on_die) == 2 and not others,
        f"VPP: the die net holds only mezzanine pin {vpp_pin} and the series resistor; "
        f"the switch, the TVS, the test point and the monitor divider are behind it (found {on_die})",
    )


def check_program_paths(report, netlist, mezz_ref, pump_pin, vpp_pin=None):
    check_vpp_series(report, netlist, mezz_ref, vpp_pin)
    vpp_relays = check_relay_short(
        report, netlist, VPP_PROTECTED, no_net_expected="VPP_SRC", label="VPP"
    )
    if vpp_relays:
        sources = [
            ref
            for ref in netlist.find(part=PART["conn_1x2"], footprint="PinHeader_1x02")
            if netlist.net_of(ref, "1") == "VPP_SRC"
            and netlist.net_of(ref, "2") == GROUND_NET
        ]
        report.check(
            len(sources) == 1,
            "VPP: its own dedicated 0.1 inch 1x02 through-hole source header in parallel with SMA_VPP",
        )
        vpp_sma = [
            ref
            for ref in netlist.find(part=PART["conn_coax"], footprint=SMA_FOOTPRINT_MARK)
            if netlist.net_of(ref, "1") == "VPP_SRC"
            and netlist.net_of(ref, "2") == GROUND_NET
        ]
        report.check(
            len(vpp_sma) == 1,
            "VPP: parallel 50 ohm SMA coaxial jack on VPP_SRC behind the relay and series resistor",
        )
    report.check(
        len(two_pin_between(netlist, PART["d_tvs"], VPP_PROTECTED, GROUND_NET)) == 1,
        "VPP: low-leakage TVS to ground behind the series resistor",
    )

    vprog_relays = check_relay_short(report, netlist, "VPROG")
    if vprog_relays:
        series = two_pin_between(netlist, PART["r"], "VPROG_R", "VPROG_SRC")
        report.check(
            len(series) == 1 and netlist.net_of(vprog_relays, "14") == "VPROG_R",
            "VPROG: series resistor between the source connector and the relay's normally-open contact",
        )
        sources = [
            ref
            for ref in netlist.find(part=PART["conn_1x2"], footprint="PinHeader_1x02")
            if netlist.net_of(ref, "1") == "VPROG_SRC"
            and netlist.net_of(ref, "2") == GROUND_NET
        ]
        report.check(
            len(sources) == 1,
            "VPROG: its own dedicated 0.1 inch 1x02 through-hole source header in parallel with SMA_VPROG",
        )
        vprog_sma = [
            ref
            for ref in netlist.find(part=PART["conn_coax"], footprint=SMA_FOOTPRINT_MARK)
            if netlist.net_of(ref, "1") == "VPROG_SRC"
            and netlist.net_of(ref, "2") == GROUND_NET
        ]
        report.check(
            len(vprog_sma) == 1,
            "VPROG: parallel 50 ohm SMA coaxial jack on VPROG_SRC before the series resistor",
        )
    vprog_tvs = two_pin_between(netlist, PART["d_tvs"], "VPROG", GROUND_NET, value="SMAJ6.0A")
    report.check(
        len(vprog_tvs) == 1
        and netlist.net_of(vprog_tvs[0], "1") == "VPROG"
        and netlist.net_of(vprog_tvs[0], "2") == GROUND_NET,
        "VPROG: 6.0 V unidirectional TVS (SMAJ6.0A) to ground protecting bare HV pad when K2 is armed",
    )

    check_pump_series(report, netlist, mezz_ref, pump_pin)
    check_relay_short(
        report, netlist, PUMP_PROTECTED, no_net_expected="PUMP_DIV_IN", label=PUMP_NET
    )
    report.check(
        len(two_pin_between(netlist, PART["d_tvs"], PUMP_PROTECTED, GROUND_NET)) == 1,
        f"{PUMP_NET}: low-leakage TVS to ground behind the series resistor",
    )
    meters = [
        ref
        for ref in netlist.find(part=PART["conn_1x2"], footprint="PinHeader_1x02")
        if netlist.net_of(ref, "1") == PUMP_PROTECTED
        and netlist.net_of(ref, "2") == GROUND_NET
    ]
    report.check(
        len(meters) == 1,
        f"{PUMP_NET}: its own dedicated 0.1 inch 1x02 through-hole monitor header behind the series resistor",
    )
    pump_sma = [
        ref
        for ref in netlist.find(part=PART["conn_coax"], footprint=SMA_FOOTPRINT_MARK)
        if netlist.net_of(ref, "1") == PUMP_PROTECTED
        and netlist.net_of(ref, "2") == GROUND_NET
    ]
    report.check(
        len(pump_sma) == 1,
        f"{PUMP_NET}: parallel 50 ohm SMA coaxial monitor jack on {PUMP_PROTECTED} behind the series resistor",
    )
    report.check(
        not two_pin_between(netlist, PART["r"], PUMP_PROTECTED, "PUMP_R")
        and not [
            r
            for r in netlist.find(part=PART["conn_1x2"])
            if netlist.net_of(r, "1") == "PUMP_R"
        ],
        f"{PUMP_NET}: never driven: no series resistor from a source connector",
    )
    buffers = netlist.find(part=PART["opamp"])
    for net, top, div, monitor, plus, minus, out in (
        ("VPP", VPP_PROTECTED, "VPP_DIV", "VPP_MON", "3", "2", "1"),
        ("PUMP_OUT", "PUMP_DIV_IN", "PUMP_DIV", "PUMP_MON", "5", "6", "7"),
    ):
        ok = (
            len(two_pin_between(netlist, PART["r"], top, div)) == 1
            and len(two_pin_between(netlist, PART["r"], div, GROUND_NET)) == 1
            and len(buffers) == 1
            and netlist.net_of(buffers[0], plus) == div
            and netlist.net_of(buffers[0], minus) == monitor
            and netlist.net_of(buffers[0], out) == monitor
            and netlist.net_of(buffers[0], "4") == GROUND_NET
            and netlist.net_of(buffers[0], "8") == CONTROLLER_3V3
        )
        report.check(
            ok,
            f"{net}: monitor divider into a unity-gain buffer on 3.3 V, out on {monitor}",
        )
    report.check(
        len(two_pin_between(netlist, PART["r"], "VPROG", "VPROG_MON")) == 1
        and len(two_pin_between(netlist, PART["r"], "VPROG_MON", GROUND_NET)) == 1,
        "VPROG: monitor divider into the controller's analogue input",
    )
    all_tps = [
        ref
        for ref, comp in netlist.components.items()
        if comp.footprint.startswith("TestPoint")
    ]
    report.check(not all_tps, f"zero standalone TestPoint footprints on the board (found {all_tps})")
    all_terms = [
        ref
        for ref, comp in netlist.components.items()
        if "TerminalBlock" in comp.footprint
    ]
    report.check(not all_terms, f"zero screw-terminal blocks on the board (found {all_terms})")
    for net in ("VPP_MON", "VPROG_MON", "PUMP_MON"):
        mcu = [
            ref
            for ref, pin in netlist.pins(net)
            if netlist.components[ref].part == PART["mcu"]
        ]
        report.check(len(mcu) == 1, f"{net}: into a controller analogue input")


def check_control_lines(report, netlist):
    for net, driven in CONTROL_LINES:
        hdr = f"{net}{HEADER_SUFFIX}"
        report.check(
            len(two_pin_between(netlist, PART["r"], net, hdr)) == 1
            and len(two_pin_between(netlist, PART["d_tvs"], hdr, GROUND_NET)) == 1,
            f"{net}: series resistor and ESD part where the line leaves the board",
        )
        headers = [
            (ref, int(pin))
            for ref, pin in netlist.pins(hdr)
            if "PinHeader_2x" in netlist.components[ref].footprint
        ]
        report.check(
            len(headers) == 1
            and netlist.net_of(headers[0][0], str(headers[0][1] + 1)) == GROUND_NET,
            f"{net}: a labelled header pin with ground opposite",
        )
        coax = [
            ref
            for ref in netlist.find(part=PART["conn_coax"], footprint=SMA_FOOTPRINT_MARK)
            if netlist.net_of(ref, "1") == hdr
            and netlist.net_of(ref, "2") == GROUND_NET
        ]
        if net in CONTROL_COAX_LINES:
            report.check(
                len(coax) == 1,
                f"{net}: parallel 50 ohm SMA coaxial jack on {hdr} behind series resistor and ESD protection",
            )
        else:
            report.check(not coax, f"{net}: no SMA coaxial jack on {hdr}")
        if net in PULL_UP_NETS:
            report.check(
                len(two_pin_between(netlist, PART["r"], net, DIE_SUPPLY_IO)) == 1,
                f"{net}: safe-default pull-up to the die I/O supply",
            )
        if net in PULL_DOWN_NETS:
            report.check(
                len(two_pin_between(netlist, PART["r"], net, GROUND_NET)) == 1,
                f"{net}: safe-default pull-down",
            )
        if driven:
            t_net = f"{JUMPER_PREFIX}{net}"
            if net == "CLK":
                report.check(
                    len(two_pin_between(netlist, PART["jumper2"], t_net, net)) == 1,
                    f"{net}: bench-drive jumper in series with the controller",
                )
            else:
                report.check(
                    len(two_pin_between(netlist, PART["r"], t_net, net, value="0R")) == 1,
                    f"{net}: controller-side 0R isolation link in series with the controller",
                )
        else:
            ctrl_teensy = [
                ref
                for ref, _pin in netlist.pins(net)
                if netlist.components[ref].part == PART["teensy"]
            ]
            report.check(
                len(ctrl_teensy) == 1, f"{net}: controller side on the controller pin"
            )


def check_controller(report, netlist):
    mcu = netlist.find(part=PART["mcu"])
    report.check(len(mcu) == 1, "one controller (STM32G431RBT6) in the netlist")
    if len(mcu) != 1:
        return
    ref = mcu[0]
    wrong = [
        f"pad {pad} on {netlist.net_of(ref, pad)}, expected {net}"
        for pad, net in sorted(CONTROLLER_TABLE.items(), key=lambda item: int(item[0]))
        if netlist.net_of(ref, pad) != net
    ]
    report.check(
        not wrong,
        f"the {CONTROLLER_LINE_COUNT} controller lines are on their STM32G431RBT6 pads"
        + (f": {wrong}" if wrong else ""),
    )
    report.check(
        all(netlist.net_of(ref, pad) == CONTROLLER_3V3 for pad in MCU_VDD_PADS),
        f"controller 3.3 V supply on pads {', '.join(MCU_VDD_PADS)}",
    )
    report.check(
        all(netlist.net_of(ref, pad) == CONTROLLER_VDDA for pad in MCU_VDDA_PADS)
        and len(two_pin_between(netlist, PART["r"], CONTROLLER_3V3, CONTROLLER_VDDA)) == 1,
        f"controller filtered VDDA/VREF+ analog domain on pads {' and '.join(MCU_VDDA_PADS)}",
    )
    report.check(
        all(netlist.net_of(ref, pad) == GROUND_NET for pad in MCU_GND_PADS),
        f"controller ground on pads {', '.join(MCU_GND_PADS)}",
    )
    xtals = netlist.find(part=PART["xtal"])
    report.check(
        len(xtals) == 1
        and netlist.net_of(ref, "5") == "XTAL_IN"
        and netlist.net_of(ref, "6") == "XTAL_OUT"
        and netlist.net_of(xtals[0], "1") == "XTAL_IN"
        and netlist.net_of(xtals[0], "3") == "XTAL_OUT",
        "controller 25.000 MHz quartz crystal wired to PF0/PF1 (OSC_IN/OSC_OUT)",
    )
    swd = [
        r
        for r in netlist.find(part=PART["conn_1x5"], footprint="PinHeader_1x05_P2.54mm_Vertical")
        if netlist.net_of(r, "1") == CONTROLLER_3V3
        and netlist.net_of(r, "2") == "MCU_SWCLK"
        and netlist.net_of(r, "3") == GROUND_NET
        and netlist.net_of(r, "4") == "MCU_SWDIO"
        and netlist.net_of(r, "5") == "MCU_NRST"
    ]
    report.check(
        len(swd) == 1
        and netlist.net_of(ref, "49") == "MCU_SWDIO"
        and netlist.net_of(ref, "50") == "MCU_SWCLK"
        and netlist.net_of(ref, "7") == "MCU_NRST",
        "controller 0.1 inch 1x05 through-hole SWD header matches cal_cob pinout (1=3V3, 2=SWCLK, 3=GND, 4=SWDIO, 5=NRST)",
    )


def check_power_stage(report, netlist):
    """The pre-regulator's catch diode, dedicated 3.3 V MCU LDO, and the die supply regulator's ILIM, PGFB and SET pins."""
    report.check(
        len(two_pin_between(netlist, PART["d_schottky"], "SW", GROUND_NET)) == 1,
        "SW: Schottky catch diode, cathode on the switch node, anode on ground "
        "(the pre-regulator is non-synchronous)",
    )
    mcu_ldo = netlist.find(part=PART["ldo_mcu"])
    report.check(
        len(mcu_ldo) == 1
        and netlist.net_of(mcu_ldo[0], "1") == RAIL_NET
        and netlist.net_of(mcu_ldo[0], "2") == GROUND_NET
        and netlist.net_of(mcu_ldo[0], "5") == CONTROLLER_3V3,
        "dedicated 3.3 V linear LDO (AP2112K-3.3) isolates controller digital rail from die LT3045",
    )
    ldo = netlist.find(part=PART["ldo"])
    if not report.check(len(ldo) == 1, "one die supply regulator (LT3045)"):
        return
    u = ldo[0]
    report.check(
        netlist.net_of(u, "5") == GROUND_NET,
        "die supply regulator: ILIM (pin 5) tied to ground, not floating",
    )
    pgfb = netlist.net_of(u, "6")
    report.check(
        pgfb != "VDIE_REG"
        and len(two_pin_between(netlist, PART["r"], "VDIE_REG", pgfb)) == 1
        and len(two_pin_between(netlist, PART["r"], pgfb, GROUND_NET)) == 1,
        "die supply regulator: PGFB (pin 6) on a divider from the output, not on the output itself",
    )
    set_net = netlist.net_of(u, "7")
    report.check(
        len(two_pin_between(netlist, PART["c"], set_net, GROUND_NET)) == 1,
        "die supply regulator: a bypass capacitor from SET (pin 7) to ground",
    )

    def check_fitted(refs, topology_ok, message):
        omitted = []
        for ref in refs:
            part = netlist.components[ref]
            pad_layers = footprint_pad_layers(part.footprint, BOARD_LIB_DIR)
            if not part.assembly.in_smt_order(pad_layers):
                omitted.append(ref)
        if omitted:
            message += f" (omitted from SMT assembly: {', '.join(omitted)})"
        report.check(topology_ok and not omitted, message)

    set_nodes = netlist.pins(set_net)
    set_resistors = [
        ref for ref, pin in set_nodes if pin in ("1", "2") and netlist.part(ref) == PART["r"]
    ]
    check_fitted(
        set_resistors,
        len(set_nodes) == 3
        and len(set_resistors) == 1
        and set_resistors == two_pin_between(netlist, PART["r"], set_net, GROUND_NET, value="33k"),
        "die supply regulator: SET fixed at 3.3 V by one 33k resistor in the SMT order, with no link on the pin",
    )
    die_supply = {"VDIE_REG", "VDIE_SRC", "VDIE_DIE", "VDIE_BENCH", *board_pinmap.SUPPLY_NETS}
    on_rail = {ref for ref, _pin in netlist.pins(RAIL_NET)}
    on_die = {ref for net in die_supply for ref, _pin in netlist.pins(net)}
    report.check(
        on_rail & on_die == {u},
        "only the die supply regulator joins the 5 V rail to the die supply"
        f" (found {sorted(on_rail & on_die)})",
    )
    output_caps = two_pin_between(netlist, PART["c"], "VDIE_REG", GROUND_NET, value="10u/25V")
    check_fitted(
        output_caps,
        len(output_caps) == 2,
        "die supply regulator: two 10u/25V output capacitors in parallel, both in the SMT order",
    )
    report.check(
        len(two_pin_between(netlist, PART["c"], RAIL_NET, GROUND_NET, value="4.7u")) == 1
        and len(two_pin_between(netlist, PART["c"], RAIL_NET, GROUND_NET, value="1u")) == 1,
        "each linear regulator has its own input capacitor (4.7u for the die supply, 1u for the controller)",
    )


def check_board_input(report, netlist):
    """Vertical USB Type-A power enters through JP_USB and one Schottky diode into 5V_RAIL; the rail has no path back into USB."""
    usba = netlist.find(part=PART["usba"])
    usb_esd = netlist.find(part=PART["usb_esd"])
    usb_jmp = two_pin_between(netlist, PART["jumper2"], USB_RAW_NET, USB_NET)
    usb_diodes = [
        ref
        for ref in netlist.find(part=PART["d_schottky"])
        if netlist.net_of(ref, "2") == USB_NET and netlist.net_of(ref, "1") == RAIL_NET
    ]
    usba_ok = (
        len(usba) == 1
        and netlist.components[usba[0]].footprint == "Connector_USB:USB_A_Molex_105057_Vertical"
        and netlist.net_of(usba[0], "1") == USB_RAW_NET
        and netlist.net_of(usba[0], "2") == "USB_DM"
        and netlist.net_of(usba[0], "3") == "USB_DP"
        and all(netlist.net_of(usba[0], p) == GROUND_NET for p in ("4", "SH"))
        and len(usb_esd) == 1
        and netlist.net_of(usb_esd[0], "1") == "USB_DM"
        and netlist.net_of(usb_esd[0], "6") == "USB_DM"
        and netlist.net_of(usb_esd[0], "3") == "USB_DP"
        and netlist.net_of(usb_esd[0], "4") == "USB_DP"
        and netlist.net_of(usb_esd[0], "2") == GROUND_NET
        and netlist.net_of(usb_esd[0], "5") == USB_RAW_NET
        and len(usb_jmp) == 1
    )
    report.check(
        len(usb_diodes) == 1 and usba_ok,
        f"{USB_NET}: vertical USB Type-A VBUS reaches {RAIL_NET} through isolation jumper JP_USB and one Schottky diode, "
        f"cathode on the rail, so bench power has no path back into the USB cable and VBUS ripple can be unlinked",
    )
    if not (usb_diodes and usb_jmp):
        return
    expected = {(usb_jmp[0], "1"), (usb_jmp[0], "2"), (usb_diodes[0], "2")}
    others = [
        n
        for n in netlist.pins(USB_NET)
        if netlist.components[n[0]].part != "PWR_FLAG" and n not in expected
    ]
    report.check(
        not others,
        f"{USB_NET}: nothing but JP_USB and the Schottky diode is on {USB_NET} (found {others})",
    )


def check_antifuse_nets(report, netlist, mezz_ref, pin_of_net):
    for net in ANTIFUSE_HEADER_NETS:
        if net in BARE_HV_HEADER_NETS:
            hdr_net = f"{net}{HEADER_SUFFIX}"
            exp_r = "100R" if net in BARE_HV_RAIL_NETS else "1k"
            series = two_pin_between(netlist, PART["r"], net, hdr_net, value=exp_r)
            die_nodes = netlist.pins(net)
            hdr_nodes = netlist.pins(hdr_net)
            headers = [
                (ref, int(pin))
                for ref, pin in hdr_nodes
                if ref in netlist.components
                and "PinHeader_2x" in netlist.components[ref].footprint
            ]
            if net in BARE_HV_RAIL_NETS:
                esd = two_pin_between(netlist, PART["d_tvs"], hdr_net, GROUND_NET, value="SD18C")
                esd_ok = len(esd) == 1 and len(hdr_nodes) == 3
            else:
                esd_net = f"{net}{ESD_LINK_SUFFIX}"
                link = two_pin_between(netlist, PART["r"], hdr_net, esd_net, value="0R")
                esd = two_pin_between(netlist, PART["d_tvs"], esd_net, GROUND_NET, value="SD18C")
                esd_ok = (
                    len(link) == 1
                    and len(esd) == 1
                    and len(hdr_nodes) == 3
                    and len(netlist.pins(esd_net)) == 2
                )
            ok = (
                len(series) == 1
                and len(die_nodes) == 2
                and (mezz_ref, str(pin_of_net[net])) in die_nodes
                and len(headers) == 1
                and netlist.net_of(headers[0][0], str(headers[0][1] + 1)) == GROUND_NET
                and esd_ok
            )
            report.check(
                ok,
                f"{net}: bare above-3.3 V silicon pad protected by {exp_r} series resistor and 18 V SD18C ESD diode "
                f"before J11 header pin with ground opposite (found die={die_nodes}, hdr={hdr_nodes})",
            )
            continue

        nodes = netlist.pins(net)
        headers = [
            (ref, int(pin))
            for ref, pin in nodes
            if ref in netlist.components
            and "PinHeader_2x" in netlist.components[ref].footprint
        ]
        tps = [
            ref
            for ref, _pin in nodes
            if ref in netlist.components
            and netlist.components[ref].footprint.startswith("TestPoint")
        ]
        coax = [
            ref
            for ref, pin in nodes
            if ref in netlist.components
            and netlist.components[ref].part == PART["conn_coax"]
            and SMA_FOOTPRINT_MARK in netlist.components[ref].footprint
            and pin == "1"
            and netlist.net_of(ref, "2") == GROUND_NET
        ]
        expect_coax = 1 if net in ANALOG_COAX_NETS else 0
        others = [
            n
            for n in nodes
            if n[0] != mezz_ref
            and (n[0], int(n[1])) not in headers
            and n[0] not in tps
            and n[0] not in coax
            and not (
                n[0] in netlist.components
                and "PinHeader_2x" in netlist.components[n[0]].footprint
            )
        ]
        ok = (
            len(nodes) == 2 + expect_coax
            and (mezz_ref, str(pin_of_net[net])) in nodes
            and len(headers) == 1
            and len(tps) == 0
            and len(coax) == expect_coax
            and netlist.net_of(headers[0][0], str(headers[0][1] + 1)) == GROUND_NET
            and not others
        )
        report.check(
            ok,
            f"{net}: bench-supplied on its own header pin with ground opposite (no duplicate THT test point), "
            f"no regulator, not on a program path or the guarded bus (found {nodes})",
        )


def check_lid_and_leds(report, netlist):
    """Verify the lid sense, independent coil cutoff and 11 dark-mode-gated webcam bring-up LEDs."""
    hv_pfets = [
        ref
        for ref in netlist.find(part=PART["q_pmos"])
        if netlist.net_of(ref, "1") == "HV_LED_G"
        and netlist.net_of(ref, "2") == "HV_COIL_5V"
        and netlist.net_of(ref, "3") == "HV_LED_SUP"
    ]
    hv_gate_r = two_pin_between(netlist, PART["r"], "HV_COIL_5V", "HV_LED_G", value="100k")
    hv_gate_pin = None
    if hv_gate_r:
        hv_gate_pin = "1" if netlist.net_of(hv_gate_r[0], "1") == "HV_COIL_5V" else "2"
    report.check(
        len(hv_pfets) == 1
        and len(hv_gate_r) == 1
        and netlist.net_of("J19", "1") == RAIL_NET
        and set(netlist.pins("HV_COIL_5V"))
        == {
            ("J19", "2"),
            ("K1", "A1"),
            ("K2", "A1"),
            ("D17", "1"),
            ("D18", "1"),
            (hv_pfets[0], "2"),
            (hv_gate_r[0], hv_gate_pin),
        },
        "J19 is the only supply connection for both program relay coils, their flybacks and the dark-gated HV indicators",
    )
    lid_hdrs = [
        ref
        for ref in netlist.find(part=PART["conn_1x2"], footprint="PinHeader_1x02")
        if netlist.net_of(ref, "1") == "LID_SW_H"
        and netlist.net_of(ref, "2") == GROUND_NET
    ]
    report.check(
        len(lid_hdrs) == 1
        and len(two_pin_between(netlist, PART["r"], "LID_SW_H", "LID_CLOSED_N")) == 1
        and len(two_pin_between(netlist, PART["r"], "LID_CLOSED_N", CONTROLLER_3V3)) == 1
        and len(two_pin_between(netlist, PART["d_tvs"], "LID_SW_H", GROUND_NET)) == 1,
        "Faraday lid interlock header J2 carries ESD protection, 100R series resistor, and 3.3 V pull-up into LID_CLOSED_N",
    )
    leds = netlist.find(part=PART["led"])
    report.check(len(leds) == 11, f"eleven dark-gated webcam bring-up LEDs on the board (found {len(leds)})")
    # Verify LED_EN drives 5 low-side N-FETs (3 rail switches Q6/Q7/Q8 + 2 high-side P-FET gate drivers Q10/Q12)
    # with a 100k/150k cold-5V Thevenin divider (~3.0 V < 3.6 V FT limit, so 5V LED lights even if 3V3 is down)
    led_fets = [
        ref
        for ref in netlist.find(part=PART["q_nmos"])
        if netlist.net_of(ref, "1") == "LED_EN"
        and netlist.net_of(ref, "2") == GROUND_NET
    ]
    pump_pfets = [
        ref
        for ref in netlist.find(part=PART["q_pmos"])
        if netlist.net_of(ref, "1") == "PUMP_LED_G"
        and netlist.net_of(ref, "2") == RAIL_NET
        and netlist.net_of(ref, "3") == "PUMP_LED_SUP"
    ]
    report.check(
        len(led_fets) == 5
        and len(pump_pfets) == 1
        and len(two_pin_between(netlist, PART["r"], "LED_EN", RAIL_NET, value="100k")) == 1
        and len(two_pin_between(netlist, PART["r"], "LED_EN", GROUND_NET, value="150k")) == 1,
        "LED_EN gates all three rail LEDs (5V, 3V3, VDIE) and all three relay coil LEDs (VPP, VPROG, PUMP) "
        "with 0 uA dark-mode shutoff and 100k/150k cold-5V bias",
    )


def check_no_dangling(report, netlist):
    dangling = sorted(
        net
        for net, nodes in netlist.nets.items()
        if len(nodes) < 2
        and not net.startswith("unconnected-(")
        and not net.startswith(SHIELD_PREFIX)
        and not net.startswith(SPARE_PREFIX)
    )
    report.check(
        not dangling,
        f"every non-spare/non-shield net joins at least two pins ({len(netlist.nets)} nets)"
        + (f": dangling {dangling}" if dangling else ""),
    )


def check_all(netlist, rows, grounds, lib_fp):
    report = Report()
    mezz = netlist.find(part=MEZZANINE_PART)
    mezz_ref = mezz[0] if mezz else None
    pin_of_net = {}
    if mezz_ref:
        pin_of_net = {
            net: int(pin) for net, pin in netlist.of_part(mezz_ref) if pin.isdigit()
        }
    check_mezzanine(report, netlist, rows, grounds, lib_fp)
    if mezz_ref:
        check_guarded_bus(report, netlist, mezz_ref, pin_of_net)
        check_antifuse_nets(report, netlist, mezz_ref, pin_of_net)
    check_program_paths(
        report, netlist, mezz_ref, pin_of_net.get(PUMP_NET), pin_of_net.get("VPP")
    )
    check_power_stage(report, netlist)
    check_control_lines(report, netlist)
    check_controller(report, netlist)
    check_board_input(report, netlist)
    check_lid_and_leds(report, netlist)
    check_no_dangling(report, netlist)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check board/build/board.net against docs/board/pinmap.csv."
    )
    parser.add_argument("--netlist", type=Path, default=NETLIST_FILE)
    parser.add_argument("--pinmap", type=Path, default=PINMAP_FILE)
    parser.add_argument(
        "--upstream",
        type=Path,
        default=REPO_ROOT / "docs/board/upstream/motherboards.kicad_sch",
    )
    parser.add_argument("--library", type=Path, default=SYMBOL_LIB_FILE)
    parser.add_argument("--quiet", action="store_true", help="print failures only")
    args = parser.parse_args(argv)
    try:
        expected = board_pinmap.UPSTREAM_FILES["motherboards.kicad_sch"][1]
        actual = board_pinmap.sha256_file(args.upstream)
        if actual != expected:
            raise NetlistError(
                f"{args.upstream}: sha256 {actual} is not the pinned {expected}"
            )
        netlist = read_netlist(args.netlist)
        rows = read_pinmap(args.pinmap)
        grounds = ground_pins(args.upstream.read_text(encoding="utf-8"))
        lib_fp = library_footprint(args.library.read_text(encoding="utf-8"))
        report = check_all(netlist, rows, grounds, lib_fp)
    except (
        NetlistError,
        OSError,
        KeyError,
        IndexError,
        ValueError,
        board_pinmap.PinmapError,
    ) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if not args.quiet or report.failures:
        print(
            report.summary()
            if not args.quiet
            else "\n".join(f"  FAIL  {m}" for m in report.failures)
        )
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main())
