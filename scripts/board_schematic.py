#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the test board's KiCad schematic from ``docs/board/pinmap.csv``.

The schematic under ``board/`` is generated, never edited by hand: every
mezzanine pin's net comes from the pin map at generation time, so a change to
the pin map cannot leave the schematic on a stale pad list. The result is a
label-per-pin schematic: each symbol pin is wired to a short stub that carries
one global label, and nets join by label name across sheets.

Usage, from the repository root::

    python3 scripts/board_schematic.py --write
    python3 scripts/board_schematic.py

The first form (re)writes ``board/*.kicad_sch``; the second only checks that
the committed files are current and fails when they are not. Then, where
``kicad-cli`` is installed::

    cd board && kicad-cli sch export netlist --format kicadsexpr -o build/board.net
    cd board && kicad-cli sch erc --format report --severity-all -o build/board-erc.rpt
    cd board && kicad-cli sch export pdf -o build/board-sch.pdf

All UUIDs are derived from stable names, so the output is byte-for-byte
reproducible. Symbols come from ``board/lib/board.kicad_sym``.
"""

from __future__ import annotations

import argparse
import re
import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_sexp import SexpError, block, find_all, parse_sexp, value, values  # noqa: E402
import board_pinmap  # noqa: E402
from board_pinmap import ground_pins, read_pinmap  # noqa: E402

PINMAP_FILE = REPO_ROOT / "docs/board/pinmap.csv"
LIB_FILE = REPO_ROOT / "board/lib/board.kicad_sym"
BOARD_DIR = REPO_ROOT / "board"
UPSTREAM_SCH = REPO_ROOT / "docs/board/upstream/motherboards.kicad_sch"

MEZZANINE_SYMBOL = "board:70pin_ws_default_mezzanine_motherboard"
MEZZANINE_FOOTPRINT = (
    "Connector_Mezzanine:CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-3.0-02"
)
MEZZANINE_REF = "J1"
MEZZANINE_PIN_COUNT = 70
GROUND_NET = "GND"
SPARE_PREFIX = "SPARE_P"

PROJECT = "board"
SHEET_VERSION = "20260306"
GRID = 1.27
STUB = 2.54
UUID_NAMESPACE = uuid.UUID("3f7a1c9e-5b2d-4e8f-a6c4-1d3e9b7f2a60")

GUARDED_BUS = ("F1", "F2", "F3", "F4", "S1", "S2", "S3", "S4", "GUARD")
BUS_SHIELD_PREFIX = "SHIELD_"
PROGRAM_SHORTED = ("VPP", "PUMP_OUT")
PROGRAM_DRIVEN = ("VPP", "VPROG")
PUMP_PROTECTED = "PUMP_PROT"
VPP_PROTECTED = "VPP_PROT"

DIE_SUPPLY_IO = "DVDD"
DIE_SUPPLY_CORE = "VDD"
RAIL_NET = "5V_RAIL"
HV_COIL_SUPPLY = "HV_COIL_5V"
USB_NET = "VUSB"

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
# Six above-3.3 V pads on J11 instantiated as bare gf180mcu_ws_ip__bare_hv_pad cells on silicon
# (zero on-die ESD structures; src/chip_top.sv:281-295). Protected on-board between J1 and J11.
BARE_HV_RAIL_NETS = ("VDDH_I", "VDDH_II", "VDDH_III")
BARE_HV_BITLINE_NETS = ("BLG_I_MON", "BLG_II", "BLG_III")
BARE_HV_HEADER_NETS = BARE_HV_RAIL_NETS + BARE_HV_BITLINE_NETS
ESD_LINK_SUFFIX = "_ESD"
CONTROL_COAX_LINES = ("CLK", "RO_OUT")
ANALOG_COAX_NETS = ("IREF", "VCLAMP", "I_IN_EXT")
SMA_REF_START = 30

CONTROL_LINES = (
    ("CLK", "out", "PA8"),
    ("RST_N", "out", "PC4"),
    ("SPI_SCLK", "out", "PB13"),
    ("SPI_MOSI", "out", "PB15"),
    ("SPI_MISO", "in", "PB14"),
    ("CS_N_AF", "out", "PC5"),
    ("CS_N_EF", "out", "PB0"),
    ("CS_N_AUX", "out", "PB1"),
    ("CS_N_SEL", "out", "PB2"),
    ("RO_OUT", "in", "PA0"),
    ("READY", "in", "PA2"),
    ("CS_N_RF", "out", "PB10"),
    ("BUSY_AF", "in", "PA3"),
)
PULL_UP_NETS = ("CS_N_AF", "CS_N_EF", "CS_N_AUX", "CS_N_SEL", "CS_N_RF")
PULL_DOWN_NETS = ("RST_N",)
CONTROLLER_NET_PREFIX = "CTRL_"
JUMPER_NET_PREFIX = "T_"
HEADER_NET_SUFFIX = "_H"

PROGRAM_MONITORS = (("VPP_MON", "PC0"), ("VPROG_MON", "PC1"), ("PUMP_MON", "PC2"))
SWITCH_OUTPUTS = (("VPP_EN", "PA4"), ("VPROG_EN", "PA5"), ("PUMP_SW", "PA6"), ("DIE_EN", "PA7"))
SUPPLY_INPUTS = (("DIE_PG", "PA1"), ("VDIE_MON", "PC3"))
I2C_NETS = (("SDA0", "PC9"), ("SCL0", "PC8"))
ENCLOSURE_INPUTS = (("LID_CLOSED_N", "PB12"),)
LED_OUTPUTS = (
    ("LED_EN", "PC7"),
    ("STATUS_LED", "PC6"),
    ("LID_LED", "PC10"),
    ("CLK_LED", "PC11"),
    ("SPI_LED", "PC12"),
    ("FAULT_LED", "PD2"),
)

# Official ST STM32G431RBT6 LQFP-64 GPIO / special pin-name -> physical package pin-number map (DS12589 Table 12)
STM32_PIN_TO_PAD = {
    "PC13": "2",
    "PC14": "3",
    "PC15": "4",
    "PF0": "5",
    "PF1": "6",
    "PG10": "7",
    "PC0": "8",
    "PC1": "9",
    "PC2": "10",
    "PC3": "11",
    "PA0": "12",
    "PA1": "13",
    "PA2": "14",
    "PA3": "17",
    "PA4": "18",
    "PA5": "19",
    "PA6": "20",
    "PA7": "21",
    "PC4": "22",
    "PC5": "23",
    "PB0": "24",
    "PB1": "25",
    "PB2": "26",
    "PB10": "30",
    "PB11": "33",
    "PB12": "34",
    "PB13": "35",
    "PB14": "36",
    "PB15": "37",
    "PC6": "38",
    "PC7": "39",
    "PC8": "40",
    "PC9": "41",
    "PA8": "42",
    "PA9": "43",
    "PA10": "44",
    "PA11": "45",
    "PA12": "46",
    "PA13": "49",
    "PA14": "50",
    "PA15": "51",
    "PC10": "52",
    "PC11": "53",
    "PC12": "54",
    "PD2": "55",
    "PB3": "56",
    "PB4": "57",
    "PB5": "58",
    "PB6": "59",
    "PB7": "60",
    "PB8": "61",
    "PB9": "62",
}
STM32_DEDICATED_NETS = {
    "PF0": "XTAL_IN",
    "PF1": "XTAL_OUT",
    "PG10": "MCU_NRST",
    "PA11": "USB_DM",
    "PA12": "USB_DP",
    "PA13": "MCU_SWDIO",
    "PA14": "MCU_SWCLK",
    "PB8": "MCU_BOOT0",
}

R_PGFB_TOP = "270k"
R_PGFB_BOTTOM = "30k"
R_VPP_SERIES = "10k"
R_VPROG_SERIES = "1R"
R_PUMP_SERIES = "10k"
R_PUMP_DIV_TOP = "1.6M"
R_PUMP_DIV_BOTTOM = "400k"
R_VPP_DIV_TOP = "1.6M"
R_VPP_DIV_BOTTOM = "240k"
R_VPROG_DIV_TOP = "10k"
R_VPROG_DIV_BOTTOM = "12k"
R_VDIE_DIV_TOP = "10k"
R_VDIE_DIV_BOTTOM = "10k"
R_SHUNT = "0R082"
R_HEADER_SERIES = "100R"
R_BARE_HV_RAIL_SERIES = "100R"
R_BARE_HV_BLG_SERIES = "1k"
R_PULL = "10k"
R_GATE = "100k"
R_LED_EN_TOP = "100k"
R_LED_EN_BOTTOM = "150k"
R_I2C_PULLUP = "4.7k"
R_LED = "2.2k"
R_USB_CC = "5.1k"
R_VDDA_FILTER = "10R"

FP = {
    "r": "Resistor_SMD:R_0603_1608Metric",
    "r_big": "Resistor_SMD:R_0805_2012Metric",
    "c": "Capacitor_SMD:C_0603_1608Metric",
    "c_big": "Capacitor_SMD:C_1206_3216Metric",
    "esd": "Diode_SMD:D_SOD-323",
    "led": "LED_SMD:LED_0603_1608Metric",
    "tvs": "Diode_SMD:D_SMA",
    "schottky": "Diode_SMD:D_SMA",
    "nfet": "Package_TO_SOT_SMD:SOT-23",
    "pfet": "Package_TO_SOT_SMD:SOT-23",
    "relay": "Relay_THT:Relay_1-Form-C_Schrack-RYII_RM3.2mm",
    "hdr_2x5": "Connector_PinHeader_2.54mm:PinHeader_2x05_P2.54mm_Vertical",
    "hdr_2x10": "Connector_PinHeader_2.54mm:PinHeader_2x10_P2.54mm_Vertical",
    "hdr_2x12": "Connector_PinHeader_2.54mm:PinHeader_2x12_P2.54mm_Vertical",
    "hdr_2x16": "Connector_PinHeader_2.54mm:PinHeader_2x16_P2.54mm_Vertical",
    "hdr_2x17": "Connector_PinHeader_2.54mm:PinHeader_2x17_P2.54mm_Vertical",
    "hdr_2x18": "Connector_PinHeader_2.54mm:PinHeader_2x18_P2.54mm_Vertical",
    "hdr_1x2": "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
    "hdr_1x3": "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
    "hdr_1x5": "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical",
    "buck": "Package_TO_SOT_SMD:SOT-23-6",
    "ldo": "Package_DFN_QFN:DFN-10-1EP_3x3mm_P0.5mm_EP1.65x2.38mm",
    "ldo_sot23_5": "Package_TO_SOT_SMD:SOT-23-5",
    "ina": "Package_SO:TSSOP-10_3x3mm_P0.5mm",
    "opamp": "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
    "temp": "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
    "lvc": "Package_TO_SOT_SMD:SOT-23-6",
    "inductor": "Inductor_SMD:L_Bourns_SRN6045TA",
    "sma": "Connector_Coaxial:SMA_Amphenol_132134_Vertical",
    "guarded_sma": "Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-SM1",
    "mcu": "Package_QFP:LQFP-64_10x10mm_P0.5mm",
    "usbc": "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
    "xtal": "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
    "triax": "board:Triax_Trompeter_CBJ70",
}

# Verified live LCSC catalog map (2026-12-08) for JLCPCB SMT PCBA and LCSC cart ordering.
# Bucket 3 specialty/post-clean parts (Trompeter CBJ70 3-lug TRB triaxial jacks J20-J28,
# gold-contact relays K1-K3, and 400 kOhm 0.1% R51) intentionally carry no LCSC SKU so
# turnkey SMT BOM/CPL exports never substitute unverified parts.
LCSC_BY_VALUE_FP = {
    ("70pin_mezzanine_motherboard", MEZZANINE_FOOTPRINT): "C19089292",
    ("STM32G431RBT6", FP["mcu"]): "C529368",
    ("USB_C_16P", FP["usbc"]): "C165948",
    ("USBLC6-2SC6", FP["lvc"]): "C7519",
    ("AP2112K-3.3", FP["ldo_sot23_5"]): "C51118",
    ("25MHz", FP["xtal"]): "C9006",
    ("LMR16006YQ5", FP["buck"]): "C962072",
    ("LT3045", FP["ldo"]): "C514420",
    ("INA228", FP["ina"]): "C2887910",
    ("TLV9062", FP["opamp"]): "C398355",
    ("LM75B", FP["temp"]): "C34565",
    ("SN74LVC1T45", FP["lvc"]): "C7843",
    ("PESD5V0S1BA", FP["esd"]): "C19224",
    ("SS34", FP["schottky"]): "C8678",
    ("1N4148", FP["esd"]): "C2128",
    ("SMAJ6.0A", FP["tvs"]): "C110522",
    ("SMAJ18A", FP["tvs"]): "C134965",
    ("SD18C", FP["esd"]): "C53477726",
    ("GREEN", FP["led"]): "C72043",
    ("YELLOW", FP["led"]): "C2287",
    ("RED", FP["led"]): "C2286",
    ("22uH", FP["inductor"]): "C2044314",
    ("AO3401A", FP["pfet"]): "C15127",
    ("2N7002", FP["nfet"]): "C8545",
    ("18p", FP["c"]): "C1647",
    ("100n", FP["c"]): "C14663",
    ("1u", FP["c"]): "C15849",
    ("10u", FP["c"]): "C326057",
    ("10u/25V", FP["c_big"]): "C54157530",
    ("10u", FP["c_big"]): "C54157530",
    ("22u/10V", FP["c_big"]): "C7393980",
    ("4.7u", FP["c_big"]): "C380365",
    ("0R", FP["r"]): "C21189",
    ("1R", FP["r"]): "C22936",
    ("10R", FP["r"]): "C22859",
    ("100R", FP["r"]): "C22775",
    ("1k", FP["r"]): "C21190",
    ("2.2k", FP["r"]): "C25879",
    ("4.7k", FP["r"]): "C23162",
    ("5.1k", FP["r"]): "C23186",
    ("10k", FP["r"]): "C25804",
    ("10k", FP["r_big"]): "C17414",
    ("12k", FP["r"]): "C22790",
    ("30k", FP["r"]): "C22984",
    ("33k", FP["r"]): "C327457",
    ("50k", FP["r"]): "C861451",
    ("100k", FP["r"]): "C25803",
    ("150k", FP["r"]): "C22807",
    ("240k", FP["r"]): "C137765",
    ("270k", FP["r"]): "C22965",
    ("1.6M", FP["r"]): "C22770",
    ("0R082", FP["r_big"]): "C246744",
}

LCSC_BY_FOOTPRINT = {
    FP["sma"]: "C3174425",
    FP["hdr_1x2"]: "C32713261",
    FP["hdr_1x3"]: "C49257",
    FP["hdr_1x5"]: "C2337",
    FP["hdr_2x5"]: "C41376109",
    FP["hdr_2x10"]: "C5383109",
    FP["hdr_2x12"]: "C60563",
    FP["hdr_2x16"]: "C5383110",
    FP["hdr_2x18"]: "C25503139",
}


def resolve_lcsc(value, footprint):
    """Return verified LCSC catalog number for ``(value, footprint)``, or ``""`` for Bucket 3 / bare pads."""
    if not footprint:
        return ""
    return LCSC_BY_VALUE_FP.get((value, footprint)) or LCSC_BY_FOOTPRINT.get(footprint, "")


class SchematicError(Exception):
    pass


def uid(key):
    return str(uuid.uuid5(UUID_NAMESPACE, key))


def wrap(text, width):
    """Greedy word wrap; a schematic note is one text item per line."""
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    return lines + [line]


def num(value_):
    """Grid-snap a float to 1.27 mm and print it without trailing zeros."""
    snapped = round(float(value_) / GRID) * GRID
    return f"{snapped:.10g}"


def rotate(dx, dy, rot):
    """Rotate a display-frame offset by the symbol rotation (KiCad: CCW on screen)."""
    for _ in range((rot // 90) % 4):
        dx, dy = dy, -dx
    return dx, dy


class SymbolDef:
    def __init__(self, text):
        self.text = text
        tree = parse_sexp(text, LIB_FILE.name)[0]
        self.name = tree[1]
        self.reference = next(
            (p[2] for p in find_all(tree, "property") if p[1] == "Reference"), "U"
        )
        self.pins = {}
        self.units = set()
        for sub in tree:
            if not (isinstance(sub, list) and sub and sub[0] == "symbol"):
                continue
            unit = int(sub[1].rsplit("_", 2)[1]) or 1
            self.units.add(unit)
            for pin in find_all(sub, "pin"):
                number = value(pin, "number")
                if number is None:
                    continue
                at = values(pin, "at")
                px, py, angle = float(at[0]), float(at[1]), int(float(at[2]))
                outward = {
                    0: (-1.0, 0.0),
                    180: (1.0, 0.0),
                    90: (0.0, 1.0),
                    270: (0.0, -1.0),
                }[angle]
                self.pins.setdefault(unit, {})[number] = (
                    px,
                    -py,
                    outward,
                    pin[1],
                    value(pin, "name"),
                )
        if not self.pins:
            raise SchematicError(f"symbol {self.name} has no pins")


def load_library(path):
    text = path.read_text(encoding="utf-8")
    symbols = {}
    for match in re.finditer(r'\n\t\(symbol "([^"]+)"\n', text):
        start = match.start() + 2
        body = block(text, start)
        symbols[match.group(1)] = SymbolDef(body)
    return symbols


def mezzanine_nets(rows, grounds):
    """Mezzanine pin -> net name: the pin map's net, or the pin number for a spare."""
    pin_to_net = {}
    for row in rows:
        pin = row.get("board_mezzanine_pin")
        if not pin:
            continue
        if pin in pin_to_net:
            raise SchematicError(f"pin map: mezzanine pin {pin} on two pads")
        pin_to_net[pin] = row["net"].strip() or f"{SPARE_PREFIX}{pin}"
    for pin in sorted(grounds):
        if pin in pin_to_net:
            raise SchematicError(f"pin map puts a pad on shared ground pin {pin}")
        pin_to_net[pin] = GROUND_NET
    missing = sorted(set(range(1, MEZZANINE_PIN_COUNT + 1)) - set(pin_to_net))
    if missing or len(pin_to_net) != MEZZANINE_PIN_COUNT:
        raise SchematicError(f"mezzanine pins unaccounted for: {missing}")
    return pin_to_net


class Sheet:
    def __init__(self, name, paper, title, columns):
        self.name = name
        self.paper = paper
        self.title = title
        self.uuid = uid(f"sheet:{name}")
        self.columns = columns
        self.cursor = [30.48] * len(columns)
        self.libs = {}
        self.body = []
        self.net_pins = {}

    def use(self, lib_id):
        name = lib_id.split(":", 1)[1]
        if name not in self.libs:
            self.libs[name] = LIBRARY[name]

    def wire(self, a, b):
        self.body.append(
            f"\t(wire\n\t\t(pts\n\t\t\t(xy {num(a[0])} {num(a[1])}) (xy {num(b[0])} {num(b[1])})\n\t\t)\n"
            f"\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type default)\n\t\t)\n"
            f'\t\t(uuid "{uid(f"{self.name}:wire:{len(self.body)}")}")\n\t)'
        )

    def label(self, net, at, angle):
        self.body.append(
            f'\t(global_label "{net}"\n\t\t(shape bidirectional)\n\t\t(at {num(at[0])} {num(at[1])} {angle})\n'
            f"\t\t(fields_autoplaced yes)\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n"
            f'\t\t\t(justify left)\n\t\t)\n\t\t(uuid "{uid(f"{self.name}:label:{len(self.body)}")}")\n'
            f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}"\n\t\t\t(at 0 0 0)\n\t\t\t(effects\n'
            f"\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n\t\t\t\t(hide yes)\n\t\t\t)\n\t\t)\n\t)"
        )

    def no_connect(self, at):
        self.body.append(
            f'\t(no_connect\n\t\t(at {num(at[0])} {num(at[1])})\n\t\t(uuid "{uid(f"{self.name}:nc:{len(self.body)}")}")\n\t)'
        )

    def text(self, text, at, justify="left bottom", size=1.27):
        self.body.append(
            f'\t(text "{text}"\n\t\t(exclude_from_sim no)\n\t\t(at {num(at[0])} {num(at[1])} 0)\n'
            f"\t\t(effects\n\t\t\t(font\n\t\t\t\t(size {size:g} {size:g})\n\t\t\t)\n\t\t\t(justify {justify})\n\t\t)\n"
            f'\t\t(uuid "{uid(f"{self.name}:text:{len(self.body)}")}")\n\t)'
        )

    def ref(self, prefix):
        """Next reference for ``prefix``; counted across all sheets so references stay unique."""
        COUNTERS[prefix] = COUNTERS.get(prefix, 0) + 1
        return f"{prefix}{COUNTERS[prefix]}"

    def column(self):
        index = self.cursor.index(min(self.cursor))
        return index, self.columns[index]

    def heading(self, text):
        index, x = self.column()
        for line in wrap(text, 84):
            self.text(line, (x - 38.1, self.cursor[index]), size=1.0)
            self.cursor[index] += 1.5
        self.cursor[index] += 3.58

    def symbol(
        self,
        lib_id,
        ref,
        value,
        footprint,
        pins,
        rot=0,
        unit=1,
        dnp=False,
        datasheet="",
        description="",
        x=None,
        y=None,
        function="",
        lcsc=None,
    ):
        """Place a symbol and wire each of its pins to a global label.

        ``pins`` maps pin number to net name; None marks a pin left open. ``ref`` None
        takes the next reference of the library symbol's prefix (references must end in a
        number for KiCad's annotator); ``function`` is a user field naming the part's role.
        Returns {pin: (x, y)} of pin connection points.
        """
        self.use(lib_id)
        definition = self.libs[lib_id.split(":", 1)[1]]
        prefix = re.sub(r"[^A-Za-z#]", "", definition.reference)
        if ref is None:
            ref = self.ref(prefix)
        else:
            claim(ref)
        unit_pins = definition.pins.get(unit, {})
        unknown = set(pins) - set(unit_pins)
        if unknown:
            raise SchematicError(
                f"{ref}: {lib_id} unit {unit} has no pins {sorted(unknown)}"
            )
        placed = {}
        for number, (px, py, outward, _type, _name) in unit_pins.items():
            dx, dy = rotate(px, py, rot)
            ox, oy = rotate(*outward, rot)
            placed[number] = (dx, dy, ox, oy)
        placed = {
            number: (dx, dy, ox, oy, self._stub(number, placed, oy))
            for number, (dx, dy, ox, oy) in placed.items()
        }
        if x is None:
            index, x = self.column()
            top = min(dy + oy * stub for dx, dy, ox, oy, stub in placed.values()) - 1.5
            bottom = (
                max(dy + oy * stub for dx, dy, ox, oy, stub in placed.values()) + 1.5
            )
            y = self.cursor[index] - top
            self.cursor[index] = y + bottom + 5.08
        for number, (dx, dy, ox, oy, stub) in placed.items():
            self._connect(
                ref, number, pins.get(number, ""), x + dx, y + dy, ox, oy, stub
            )
        if lcsc is None:
            lcsc = resolve_lcsc(value, footprint)
        self._emit(
            lib_id,
            ref,
            value,
            footprint,
            unit,
            dnp,
            x,
            y,
            rot,
            unit_pins,
            datasheet,
            description,
            function,
            lcsc,
        )
        return {
            number: (x + dx, y + dy)
            for number, (dx, dy, _ox, _oy, _stub) in placed.items()
        }

    @staticmethod
    def _stub(number, placed, oy):
        """Vertical pins: stagger the stub (left to right) so neighbouring labels do not share a row."""
        if not oy:
            return STUB
        rank = sorted(
            n for n, (_dx, _dy, _ox, oy2) in placed.items() if oy2 == oy
        ).index(number)
        return STUB * (rank + 1)

    def _connect(self, ref, number, net, px, py, ox, oy, stub):
        if net is None:
            self.no_connect((px, py))
            return
        if net == "":
            raise SchematicError(
                f"{ref} pin {number} has no net and is not marked open"
            )
        end = (px + ox * stub, py + oy * stub)
        self.wire((px, py), end)
        if ox:
            self.label(net, end, 0 if ox > 0 else 180)
        else:
            corner = (end[0] - 5.08, end[1])
            self.wire(end, corner)
            self.label(net, corner, 180)
        self.net_pins.setdefault(net, []).append((ref, number))

    def _emit(
        self,
        lib_id,
        ref,
        value,
        footprint,
        unit,
        dnp,
        x,
        y,
        rot,
        unit_pins,
        datasheet,
        description,
        function,
        lcsc="",
    ):
        def prop(name, text, dy, hide=False, justify="left"):
            hidden = "\n\t\t\t(hide yes)" if hide else ""
            return (
                f'\t\t(property "{name}" "{text}"\n\t\t\t(at {num(x + 2.54)} {num(y + dy)} 0)\n'
                f"\t\t\t(show_name no)\n\t\t\t(do_not_autoplace no){hidden}\n"
                f"\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n"
                f"\t\t\t\t(justify {justify})\n\t\t\t)\n\t\t)"
            )

        pins = "".join(
            f'\t\t(pin "{number}"\n\t\t\t(uuid "{uid(f"{self.name}:{ref}:{number}")}")\n\t\t)\n'
            for number in unit_pins
        )
        self.body.append(
            f'\t(symbol\n\t\t(lib_id "{lib_id}")\n\t\t(at {num(x)} {num(y)} {rot})\n\t\t(unit {unit})\n'
            f"\t\t(exclude_from_sim no)\n\t\t(in_bom {'no' if dnp else 'yes'})\n\t\t(on_board yes)\n"
            f"\t\t(dnp {'yes' if dnp else 'no'})\n\t\t(fields_autoplaced yes)\n"
            f'\t\t(uuid "{uid(f"{self.name}:symbol:{ref}:{unit}")}")\n'
            + prop("Reference", ref, -2.54)
            + prop("Value", value, 0)
            + prop("Footprint", footprint, 2.54, hide=True)
            + prop("Datasheet", datasheet, 3.81, hide=True)
            + prop("Description", description, 5.08, hide=True)
            + (prop("Function", function, 6.35, hide=True) if function else "")
            + (prop("LCSC", lcsc, 7.62, hide=True) if lcsc else "")
            + pins
            + f'\t\t(instances\n\t\t\t(project "{PROJECT}"\n\t\t\t\t(path "/{ROOT_UUID}/{self.uuid}"\n'
            f'\t\t\t\t\t(reference "{ref}")\n\t\t\t\t\t(unit {unit})\n\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)'
        )

    def two(self, lib_id, ref, value, footprint, a, b, rot=90, **kwargs):
        return self.symbol(
            lib_id, ref, value, footprint, {"1": a, "2": b}, rot=rot, **kwargs
        )

    def resistor(self, a, b, value, function, footprint=FP["r"]):
        return self.two("board:R", None, value, footprint, a, b, function=function)

    def capacitor(self, a, b, value, function, footprint=FP["c"]):
        return self.two("board:C", None, value, footprint, a, b, function=function)

    def diode(self, lib_id, value, a, b, function, footprint=FP["esd"], description=""):
        return self.two(
            lib_id,
            None,
            value,
            footprint,
            a,
            b,
            rot=0,
            function=function,
            description=description,
        )

    def led(self, value, cathode, anode, function, description=""):
        return self.two(
            "board:LED",
            None,
            value,
            FP["led"],
            cathode,
            anode,
            rot=0,
            function=function,
            description=description,
        )

    def test_point(self, net, label=None):
        """A test point on ``net``; ``label`` names it on the board when that differs from the net."""
        label = label or net
        return self.symbol(
            "board:TestPoint",
            None,
            label,
            FP["tp"],
            {"1": net},
            function=f"Test point {label}",
        )

    def power_flag(self, net):
        return self.symbol(
            "board:PWR_FLAG",
            None,
            f"PWR_FLAG-{net}",
            "",
            {"1": net},
            function=f"Power flag {net}",
        )

    def jumper2(self, a, b, function, ref=None):
        return self.two(
            "board:Jumper_2_Open",
            ref,
            "Jumper_2.54mm",
            FP["hdr_1x2"],
            a,
            b,
            rot=0,
            function=function,
        )

    def jumper3(self, a, common, b, function):
        return self.symbol(
            "board:Jumper_3_Open",
            None,
            "Jumper_3x2.54mm",
            FP["hdr_1x3"],
            {"1": a, "2": common, "3": b},
            rot=0,
            function=function,
        )

    def connector(self, lib_id, ref, value, footprint, nets, function="", dnp=False):
        return self.symbol(
            lib_id,
            ref,
            value,
            footprint,
            {str(i + 1): net for i, net in enumerate(nets)},
            dnp=dnp,
            function=function,
        )

    def render(self, is_root):
        libs = "".join(
            "\n".join("\t" + line for line in text.split("\n")) + "\n"
            for text in (
                self.libs[k].text.replace(f'(symbol "{k}"', f'(symbol "board:{k}"', 1)
                for k in sorted(self.libs)
            )
        )
        header = (
            f'(kicad_sch\n\t(version {SHEET_VERSION})\n\t(generator "eeschema")\n'
            f'\t(generator_version "10.0")\n\t(uuid "{self.uuid}")\n\t(paper "{self.paper}")\n'
            f'\t(title_block\n\t\t(title "{self.title}")\n\t\t(date "2026-12-06")\n'
            f'\t\t(rev "A")\n\t\t(company "wafer.space GF180MCU Run 3 shuttle")\n'
            f'\t\t(comment 1 "Generated by scripts/board_schematic.py from docs/board/pinmap.csv; do not edit by hand")\n\t)\n'
        )
        sheets = ""
        if is_root:
            sheets = '\t(sheet_instances\n\t\t(path "/"\n\t\t\t(page "1")\n\t\t)\n\t)\n'
        return (
            header
            + "\t(lib_symbols\n"
            + libs
            + "\t)\n"
            + "\n".join(self.body)
            + "\n"
            + sheets
            + "\t(embedded_fonts no)\n)\n"
        )


LIBRARY = {}
ROOT_UUID = uid("sheet:root")
COUNTERS = {}


def claim(ref):
    """Reserve an explicit reference so no counter-assigned reference collides with it."""
    match = re.fullmatch(r"([^0-9]+)([0-9]+)", ref)
    if not match:
        raise SchematicError(f"reference {ref!r} must end in a number")
    prefix, number = match.group(1), int(match.group(2))
    COUNTERS[prefix] = max(COUNTERS.get(prefix, 0), number)


SPARE_HEADER_SIZES = (16, 12, 10, 5)
# J9 and J10 carry the first two spare banks; J11 (antifuse bias), J12 (Teensy
# spare GPIOs), and J13 (guard shield strap block) are fixed, so any overflow
# spare headers use J14..J17 without colliding with J11-J13 or J20+.
SPARE_HEADER_REFS = ("J9", "J10", "J14", "J15", "J16", "J17")


def split_header_positions(count, sizes):
    """Split ``count`` signals over the largest headers that leave no position nearly empty."""
    chosen = []
    remaining = count
    while remaining > 0:
        for size in sizes:
            if remaining - size == 0 or remaining - size >= 4:
                break
        else:
            size = sizes[0]
        chosen.append((size, min(size, remaining)))
        remaining -= size
    return chosen


def header_connector(sheet, ref, value, lib_id, footprint, signals, function="", dnp=False):
    """Two-row header with a ground pin opposite each signal pin."""
    nets = []
    for net in signals:
        nets.extend((net, GROUND_NET))
    return sheet.connector(lib_id, ref, value, footprint, nets, function, dnp=dnp)


def coax_jack(sheet, ref, value, signal_net, function=""):
    """50 ohm vertical SMA coaxial jack with centre on ``signal_net`` and shell on ground."""
    return sheet.symbol(
        "board:Conn_Coaxial",
        ref,
        value,
        FP["sma"],
        {"1": signal_net, "2": GROUND_NET},
        function=function,
        datasheet="https://www.amphenolrf.com/132134.html",
        description="50 ohm SMA female vertical through-hole coaxial jack",
    )


def build(rows, grounds):
    pin_to_net = mezzanine_nets(rows, grounds)
    all_nets = set(pin_to_net.values())
    for required in (
        GUARDED_BUS
        + PROGRAM_SHORTED
        + PROGRAM_DRIVEN
        + ANTIFUSE_HEADER_NETS
        + tuple(line[0] for line in CONTROL_LINES)
        + (DIE_SUPPLY_IO, DIE_SUPPLY_CORE)
    ):
        if required not in all_nets:
            raise SchematicError(f"pin map has no net {required}")
    spares = sorted(
        (int(net[len(SPARE_PREFIX) :]), net)
        for net in all_nets
        if net.startswith(SPARE_PREFIX)
    )

    root = Sheet("board", "A2", "Test board: mezzanine", [180.34])
    controller = Sheet(
        "controller",
        "A2",
        "Low-noise STM32G431RBT6 controller, 25 MHz crystal, SWD and USB-C host link",
        [86.36, 198.12, 309.88, 421.64],
    )
    control = Sheet(
        "control",
        "A3",
        "Digital control lines: translator footprints, bridges, safe defaults",
        [76.2, 170.18, 264.16],
    )
    headers = Sheet(
        "headers", "A3", "Through-hole bench headers and 50 ohm SMA jacks", [76.2, 170.18, 264.16]
    )
    power = Sheet(
        "power",
        "A3",
        "Die supply, current monitor and board input",
        [76.2, 170.18, 264.16],
    )
    program = Sheet(
        "program", "A3", "High-voltage program paths", [76.2, 170.18, 264.16]
    )
    bus = Sheet(
        "guarded_bus",
        "A3",
        "Guarded low-current bus: triaxial connectors",
        [66.04, 139.7, 213.36, 287.02],
    )
    monitor = Sheet(
        "monitor",
        "A3",
        "Monitor bus (I2C) and temperature sensor position",
        [76.2, 170.18],
    )

    root.heading(
        "J1: board side of the 70-pin 0.4 mm mezzanine (70DS receptacle). Board pin n is COB pin 71 - n."
    )
    root.symbol(
        MEZZANINE_SYMBOL,
        MEZZANINE_REF,
        "70pin_mezzanine_motherboard",
        MEZZANINE_FOOTPRINT,
        {**{str(pin): net for pin, net in pin_to_net.items()}, "MP": GROUND_NET},
        x=180.34,
        y=101.6,
        function="70-pin mezzanine to the COB assembly, board side",
        datasheet="https://www.lcsc.com/product-detail/C19089292.html",
        description="Board side of the 70-pin 0.4 mm mezzanine, 3.0 mm 70DS receptacle (HCTL HC-PBB40C-70DS-0.4V-3.0-02, LCSC C19089292); pin n is COB pin 71 - n",
    )
    root.power_flag(GROUND_NET)

    stm32_pins = {
        "1": "3V3",
        "16": "3V3",
        "32": "3V3",
        "48": "3V3",
        "64": "3V3",
        "28": "VDDA_MCU",
        "29": "VDDA_MCU",
        "15": GROUND_NET,
        "27": GROUND_NET,
        "31": GROUND_NET,
        "47": GROUND_NET,
        "63": GROUND_NET,
    }
    for pname, pad_num in STM32_PIN_TO_PAD.items():
        stm32_pins[pad_num] = STM32_DEDICATED_NETS.get(pname)
    for net, _direction, pin_name in CONTROL_LINES:
        driven = _direction == "out"
        stm32_pins[STM32_PIN_TO_PAD[pin_name]] = (
            f"{JUMPER_NET_PREFIX}{net}" if driven else f"{CONTROLLER_NET_PREFIX}{net}"
        )
    for net, pin_name in (
        PROGRAM_MONITORS
        + SWITCH_OUTPUTS
        + SUPPLY_INPUTS
        + I2C_NETS
        + ENCLOSURE_INPUTS
        + LED_OUTPUTS
    ):
        stm32_pins[STM32_PIN_TO_PAD[pin_name]] = net
    controller.heading(
        "U1: STM32G431RBT6 (LQFP-64, pure linear internal LDO regulator, zero SMPS switching noise, STOP1 clock-halt mode). "
        "PA8 drives 25.000 MHz directly from Y1 quartz HSE (MCO, zero PLL jitter) or 150 MHz / N TIM1 PWM; PA0 counts RO_OUT on 32-bit TIM2."
    )
    controller.symbol(
        "board:STM32G431RBT6",
        "U1",
        "STM32G431RBT6",
        FP["mcu"],
        stm32_pins,
        function="Low-noise STM32G431RBT6 controller: master of the die's serial bus, clock, and monitors",
        datasheet="https://www.st.com/resource/en/datasheet/stm32g431rb.pdf",
        description="STM32G431RBT6 Arm Cortex-M4F 170 MHz MCU, 128 KB Flash, pure linear LDO core, USB FS, LQFP-64 (LCSC C529368)",
    )

    control.heading(
        "Level-translator footprints rated for 5 V, bridged at 3.3 V. A = controller side (VCCA = 3.3 V), "
        "B = die side (VCCB = die I/O supply). Fit the translator and remove its 0R bridge when the die I/O supply is 5 V."
    )
    deferred_ctrl_links = []
    for index, (net, direction, pin) in enumerate(CONTROL_LINES):
        driven = direction == "out"
        if driven:
            if net == "CLK":
                control.heading(
                    "CLK: controller drives the die. JP1 opens the controller so an external clock on SMA_CLK (J30) can drive the die."
                )
                control.jumper2(
                    f"{JUMPER_NET_PREFIX}{net}",
                    f"{CONTROLLER_NET_PREFIX}{net}",
                    f"Bench-drive jumper {net}",
                )
            else:
                control.heading(
                    f"{net}: controller drives the die via a 0R SMD isolation link."
                )
                deferred_ctrl_links.append(net)
        else:
            control.heading(f"{net}: die drives the controller.")
        control.symbol(
            "board:SN74LVC1T45",
            f"U{10 + index}",
            "SN74LVC1T45",
            FP["lvc"],
            {
                "1": "3V3",
                "2": GROUND_NET,
                "3": f"{CONTROLLER_NET_PREFIX}{net}",
                "4": net,
                "5": "3V3" if driven else GROUND_NET,
                "6": DIE_SUPPLY_IO,
            },
            dnp=True,
            function=f"{net} level-translator footprint, not fitted while the die I/O supply is 3.3 V",
            datasheet="https://www.ti.com/lit/ds/symlink/sn74lvc1t45.pdf",
            description="Single-bit dual-supply bus transceiver, 1.65 V to 5.5 V ports; bridged at 3.3 V",
        )
        control.resistor(
            f"{CONTROLLER_NET_PREFIX}{net}",
            net,
            "0R",
            f"3.3 V bridge across the {net} translator footprint",
        )
        if net in PULL_UP_NETS:
            control.resistor(net, DIE_SUPPLY_IO, R_PULL, f"Safe-default pull-up {net}")
        if net in PULL_DOWN_NETS:
            control.resistor(net, GROUND_NET, R_PULL, f"Safe-default pull-down {net}")
        control.resistor(
            net,
            f"{net}{HEADER_NET_SUFFIX}",
            R_HEADER_SERIES,
            f"Series resistor {net} to header",
        )
        control.diode(
            "board:D_TVS",
            "PESD5V0S1BA",
            f"{net}{HEADER_NET_SUFFIX}",
            GROUND_NET,
            f"ESD protection {net} where the line leaves the board",
            description="Bidirectional low-capacitance ESD protection diode",
        )

    headers.heading(
        "J8 (DNP): unpopulated 2x16 logic-analyzer probe header footprint for the 13 ESD-protected control lines, "
        "each with a ground pin opposite. CLK and RO_OUT carry populated 50 ohm SMA coaxial jacks (J30, J31)."
    )
    header_connector(
        headers,
        "J8",
        "Control_header",
        "board:Conn_02x16_Odd_Even",
        FP["hdr_2x16"],
        [f"{net}{HEADER_NET_SUFFIX}" for net, _d, _p in CONTROL_LINES]
        + [None] * (16 - len(CONTROL_LINES)),
        "Unpopulated logic-analyzer probe footprint for the 13 control lines, ground opposite each",
        dnp=True,
    )
    sma_next = SMA_REF_START
    for net in CONTROL_COAX_LINES:
        coax_jack(
            headers,
            f"J{sma_next}",
            f"SMA_{net}",
            f"{net}{HEADER_NET_SUFFIX}",
            f"50 ohm SMA coaxial jack on {net}{HEADER_NET_SUFFIX} (behind series resistor and ESD protection)",
        )
        sma_next += 1
    headers.heading(
        "J11: antifuse, charge-pump and current-ADC bias, rail and monitor pads: bench-supplied, a ground pin opposite each. "
        "The six bare above-3.3 V silicon pads (VDDH_I..III, BLG_I_MON/II/III) enter through series current-limiting resistors "
        "and 18 V bidirectional ESD protection diodes (SD18C)."
    )
    j11_signals = [
        f"{net}{HEADER_NET_SUFFIX}" if net in BARE_HV_HEADER_NETS else net
        for net in ANTIFUSE_HEADER_NETS
    ]
    header_connector(
        headers,
        "J11",
        "Antifuse_header",
        "board:Conn_02x18_Odd_Even",
        FP["hdr_2x18"],
        j11_signals + [None] * (18 - len(ANTIFUSE_HEADER_NETS)),
        "Antifuse, charge-pump and current-ADC bias, rail and monitor pads, bench-supplied, ground opposite each",
    )
    analog_coax_present = [net for net in ANALOG_COAX_NETS if net in all_nets]
    if analog_coax_present:
        headers.heading(
            "50 ohm SMA coaxial jacks in parallel with analog reference and bias lines for shielded bench SMU cables."
        )
    sma_program_base = sma_next
    sma_analog_base = sma_program_base + 3
    for offset, net in enumerate(analog_coax_present):
        coax_jack(
            headers,
            f"J{sma_analog_base + offset}",
            f"SMA_{net}",
            net,
            f"50 ohm SMA coaxial jack for shielded bench SMU connection to {net}",
        )
    power.heading(
        "Board input: 5 V from USB-C through isolation link JP_USB (VUSB), or 6-12 V from a bench supply on 0.1-inch header J6."
    )
    power.connector(
        "board:Conn_01x02",
        "J6",
        "Bench_6-12V",
        FP["hdr_1x2"],
        ["BENCH_VIN", GROUND_NET],
        function="Bench input header (0.1-inch THT), 6-12 V",
    )
    power.jumper2(
        "BENCH_VIN", "BENCH_FUSED", "Bench input link: 6-12 V from a bench supply"
    )
    power.diode(
        "board:D_Schottky",
        "SS34",
        "VIN",
        "BENCH_FUSED",
        "Reverse-polarity protection, bench input",
        FP["schottky"],
        description="Reverse-polarity protection Schottky for the bench input",
    )
    power.capacitor(
        "VIN", GROUND_NET, "10u/25V", "Input capacitor, bench input", FP["c_big"]
    )
    power.heading(
        "U2: switching pre-regulator, 5 V, only used when the input is above 5 V. USB alone runs the 3.3 V setting from the rail as is."
    )
    power.symbol(
        "board:LMR16006YQ5",
        "U2",
        "LMR16006YQ5",
        FP["buck"],
        {
            "1": "BOOT",
            "2": GROUND_NET,
            "3": "5V_RAIL",
            "4": "VIN",
            "5": "VIN",
            "6": "SW",
        },
        function="Switching pre-regulator in front of the linear regulator, 5 V",
        datasheet="https://www.ti.com/lit/ds/symlink/lmr16006yq5.pdf",
        description="4 V to 40 V input (65 V transient), 600 mA non-synchronous step-down regulator, fixed 5 V output",
    )
    power.capacitor(
        "BOOT", "SW", "100n", "Bootstrap capacitor, switching pre-regulator"
    )
    power.diode(
        "board:D_Schottky",
        "SS34",
        "SW",
        GROUND_NET,
        "Catch (freewheeling) diode on the switch node: the regulator is non-synchronous",
        FP["schottky"],
        description="Schottky catch diode, cathode on SW, anode on ground",
    )
    power.two(
        "board:L",
        "L1",
        "22uH",
        FP["inductor"],
        "SW",
        "5V_RAIL",
        rot=0,
        function="Buck inductor",
    )
    power.capacitor(
        "5V_RAIL", GROUND_NET, "22u/10V", "Output capacitor, 5 V rail", FP["c_big"]
    )
    power.heading(
        "USB power comes in from USB-C VUSB_RAW through jumper JP_USB and one Schottky diode into 5V_RAIL. "
        "Open JP_USB during closed-box <20 fA bench-powered sweeps to disconnect host-PC USB 5 V ripple while keeping 12 Mbps USB data live."
    )
    power.diode(
        "board:D_Schottky",
        "SS34",
        RAIL_NET,
        USB_NET,
        "USB power into the 5 V rail; blocks the bench input from the USB-C connector",
        FP["schottky"],
        description="Schottky diode from VUSB into the 5 V rail",
    )
    power.heading(
        "U3: low-noise linear regulator making the die supply. 3.3 V by default; the SET link gives 5 V when the input allows. "
        "Enabled by the controller (DIE_EN); power-good goes back on DIE_PG."
    )
    power.symbol(
        "board:LT3045xDD",
        "U3",
        "LT3045",
        FP["ldo"],
        {
            "1": "5V_RAIL",
            "2": "5V_RAIL",
            "3": "DIE_EN",
            "4": "DIE_PG",
            "5": GROUND_NET,
            "6": "VDIE_PGFB",
            "7": "VDIE_SET",
            "8": GROUND_NET,
            "9": "VDIE_REG",
            "10": "VDIE_REG",
            "11": GROUND_NET,
        },
        function="Die supply regulator: 3.3 V by default, 5 V by link, enabled by the controller",
        datasheet="https://www.analog.com/en/products/lt3045.html",
        description="Ultralow-noise LDO, 500 mA, Vout = 100 uA x R_SET",
    )
    power.resistor(
        "DIE_EN",
        GROUND_NET,
        R_GATE,
        "Die supply enable pull-down: off when the controller is unpowered",
    )
    power.resistor("DIE_PG", "3V3", R_GATE, "Power-good pull-up")
    power.resistor(
        "VDIE_REG",
        "VDIE_PGFB",
        R_PGFB_TOP,
        "Power-good divider, top: 300 mV threshold at about 91% of 3.3 V",
    )
    power.resistor(
        "VDIE_PGFB", GROUND_NET, R_PGFB_BOTTOM, "Power-good divider, bottom"
    )
    power.capacitor(
        "VDIE_SET", GROUND_NET, "4.7u", "SET pin bypass, low-noise operation", FP["c_big"]
    )
    power.jumper3(
        "VDIE_SET_3V3", "VDIE_SET", "VDIE_SET_5V", "Die supply SET link: 3.3 V or 5 V"
    )
    power.resistor(
        "VDIE_SET_3V3", GROUND_NET, "33k", "SET resistor, 3.3 V (100 uA x 33 kOhm)"
    )
    power.resistor(
        "VDIE_SET_5V", GROUND_NET, "50k", "SET resistor, 5 V (100 uA x 50 kOhm)"
    )
    power.capacitor(
        "VDIE_REG", GROUND_NET, "10u", "Output capacitor, die supply regulator"
    )
    power.heading(
        "Die supply source: the regulator (default), a bench source through J7 (enters before the enable switch), "
        "or the 5 V rail by link JP_V5DIE for the 5 V setting."
    )
    power.connector(
        "board:Conn_01x02",
        "J7",
        "Bench_die_supply",
        FP["hdr_1x2"],
        ["VDIE_BENCH", GROUND_NET],
        function="Bench source header (0.1-inch THT) for the die supply; enters before the enable switch, a bench meter in series",
    )
    power.jumper3(
        "VDIE_REG",
        "VDIE_SRC",
        "VDIE_BENCH",
        "Die supply source link: regulator or bench source",
    )
    power.jumper2(
        "5V_RAIL",
        "VDIE_SRC",
        "Die supply 5 V link: the 5 V rail in place of the regulator",
    )
    power.heading(
        "Enable switch: a P-FET after the source select, so the controller still sequences a bench source. "
        "Unpowered controller: gate pull-up holds it off."
    )
    power.symbol(
        "board:Q_PMOS_GSD",
        "Q1",
        "AO3401A",
        FP["pfet"],
        {"1": "VDIE_SW_G", "2": "VDIE_SRC", "3": "VDIE_DIE"},
        function="Die supply enable switch",
    )
    power.symbol(
        "board:Q_NMOS_GSD",
        "Q2",
        "2N7002",
        FP["nfet"],
        {"1": "DIE_EN", "2": GROUND_NET, "3": "VDIE_SW_G"},
        function="Die supply enable switch driver",
    )
    power.resistor(
        "VDIE_SRC",
        "VDIE_SW_G",
        R_GATE,
        "Load-switch gate pull-up: off when the controller is unpowered",
    )
    power.resistor("DIE_EN", GROUND_NET, R_GATE, "Load-switch driver gate pull-down")
    power.heading(
        "Current monitor: shunt from the switched supply to the die supply net; one monitor sees the whole die. "
        "U4: 20-bit monitor on I2C, 0.95 uA per LSB in the 40.96 mV range."
    )
    power.resistor(
        "VDIE_DIE",
        DIE_SUPPLY_IO,
        R_SHUNT,
        "Current-sense shunt: 0.95 uA per LSB in the 40.96 mV range",
        FP["r_big"],
    )
    power.symbol(
        "board:INA228",
        "U4",
        "INA228",
        FP["ina"],
        {
            "1": GROUND_NET,
            "2": GROUND_NET,
            "3": None,
            "4": "SDA0",
            "5": "SCL0",
            "6": "3V3",
            "7": GROUND_NET,
            "8": "VDIE_DIE",
            "9": DIE_SUPPLY_IO,
            "10": "VDIE_DIE",
        },
        function="High-side current monitor on the die supply, I2C address 0x40",
        datasheet="https://www.ti.com/lit/ds/symlink/ina228.pdf",
        description="85 V, 20-bit power monitor with I2C; A0 and A1 low give address 0x40",
    )
    power.resistor(
        "VDIE_DIE", "VDIE_MON", R_VDIE_DIV_TOP, "Die supply monitor divider, top"
    )
    power.resistor(
        "VDIE_MON", GROUND_NET, R_VDIE_DIV_BOTTOM, "Die supply monitor divider, bottom"
    )
    power.heading(
        "Die supply pins: the COB keeps the eight supply pads apart; with the template's default pad library the "
        "board joins core and I/O supplies at the regulator through one 0R link."
    )
    power.resistor(
        DIE_SUPPLY_IO,
        DIE_SUPPLY_CORE,
        "0R",
        "Link joining core and I/O supplies at the regulator",
    )
    power.capacitor(
        DIE_SUPPLY_IO, GROUND_NET, "10u", "Bulk decoupling, die I/O supply", FP["c_big"]
    )
    power.capacitor(DIE_SUPPLY_IO, GROUND_NET, "100n", "Decoupling, die I/O supply")
    power.capacitor(DIE_SUPPLY_CORE, GROUND_NET, "100n", "Decoupling, die core supply")
    for net in ("VIN", "5V_RAIL", USB_NET, DIE_SUPPLY_IO, DIE_SUPPLY_CORE):
        power.power_flag(net)

    for index, (net, en_net, series) in enumerate(
        (("VPP", "VPP_EN", R_VPP_SERIES), ("VPROG", "VPROG_EN", R_VPROG_SERIES))
    ):
        relay = f"K{index + 1}"
        fet = f"Q{index + 3}"
        # VPP: the series resistor sits at the mezzanine connector, on the die side of the relay, TVS,
        # test point and monitor divider, and also limits the program current. VPROG keeps it on the source side.
        die_side = net == "VPP"
        common = VPP_PROTECTED if die_side else net
        program.heading(
            f"{net}: external source only through J{3 + index}, a changeover relay"
            + (
                ", and a series resistor at the connector on the die side of the relay. "
                if die_side
                else " and a series resistor. "
            )
            + "Disarmed (unpowered) is the shorted state: common to ground, source input open."
        )
        program.connector(
            "board:Conn_01x02",
            f"J{3 + index}",
            f"{net}_source",
            FP["hdr_1x2"],
            [f"{net}_SRC", GROUND_NET],
            function=f"{net} 0.1-inch THT bench header in parallel with SMA_{net}: external source with its own current limit",
        )
        coax_jack(
            program,
            f"J{sma_program_base + index}",
            f"SMA_{net}",
            f"{net}_SRC",
            f"{net} 50 ohm SMA coaxial source jack in parallel with J{3 + index}",
        )
        if die_side:
            program.resistor(
                net,
                VPP_PROTECTED,
                series,
                "VPP series resistor at the connector, die side of the relay and the TVS: "
                "program path and connector protection in one part",
                FP["r_big"],
            )
        else:
            program.resistor(
                f"{net}_SRC",
                f"{net}_R",
                series,
                f"{net} series resistor: program path and connector protection in one part",
                FP["r"],
            )
        program.symbol(
            "board:Relay_SPDT",
            relay,
            f"Relay_SPDT_5V_{net}",
            FP["relay"],
            {
                "11": common,
                "12": GROUND_NET,
                "14": f"{net}_SRC" if die_side else f"{net}_R",
                "A1": HV_COIL_SUPPLY,
                "A2": f"{net}_COIL",
            },
            description="1 Form C (SPDT) relay: common 11, normally closed 12, normally open 14",
            function=f"{net} shorting switch and source enable",
        )
        program.symbol(
            "board:Q_NMOS_GSD",
            fet,
            "2N7002",
            FP["nfet"],
            {"1": en_net, "2": GROUND_NET, "3": f"{net}_COIL"},
            function=f"{net} relay driver",
        )
        program.resistor(
            en_net,
            GROUND_NET,
            R_GATE,
            f"{net} relay driver gate pull-down: disarmed when the controller is unpowered",
        )
        program.diode(
            "board:D_Schottky",
            "1N4148",
            HV_COIL_SUPPLY,
            f"{net}_COIL",
            f"{net} relay coil flyback diode",
        )
    program.heading(
        "PUMP_OUT: monitored only, never driven. The relay shorts it to ground unless the controller is measuring; "
        "the divider takes 5 uA at 10 V, under the pump's 250 uA rated load. A series resistor at the connector keeps "
        "the switch, the TVS, the test point and the monitor connector off the die net."
    )
    program.symbol(
        "board:Relay_SPDT",
        "K3",
        "Relay_SPDT_5V_PUMP",
        FP["relay"],
        {
            "11": PUMP_PROTECTED,
            "12": GROUND_NET,
            "14": "PUMP_DIV_IN",
            "A1": "5V_RAIL",
            "A2": "PUMP_COIL",
        },
        function="PUMP_OUT shorting switch: ground unless the controller is measuring",
    )
    program.symbol(
        "board:Q_NMOS_GSD",
        "Q5",
        "2N7002",
        FP["nfet"],
        {"1": "PUMP_SW", "2": GROUND_NET, "3": "PUMP_COIL"},
        function="PUMP_OUT relay driver",
    )
    program.resistor(
        "PUMP_SW",
        GROUND_NET,
        R_GATE,
        "PUMP_OUT relay driver gate pull-down: shorted when the controller is unpowered",
    )
    program.diode(
        "board:D_Schottky",
        "1N4148",
        "5V_RAIL",
        "PUMP_COIL",
        "PUMP_OUT relay coil flyback diode",
    )
    program.connector(
        "board:Conn_01x02",
        "J5",
        "PUMP_OUT_monitor",
        FP["hdr_1x2"],
        [PUMP_PROTECTED, GROUND_NET],
        function="PUMP_OUT 0.1-inch THT monitor header in parallel with SMA_PUMP_OUT, behind the series resistor; never driven",
    )
    coax_jack(
        program,
        f"J{sma_program_base + 2}",
        "SMA_PUMP_OUT",
        PUMP_PROTECTED,
        "PUMP_OUT 50 ohm SMA coaxial monitor jack in parallel with J5, behind the series resistor; never driven",
    )
    program.heading(
        "ESD protection for the bare high-voltage pads: a low-leakage TVS from VPP and PUMP_OUT to ground, "
        "standoff just above the 16 V maximum program voltage, and on each a series resistor at the connector, "
        "on the die side of the switch and the TVS."
    )
    program.diode(
        "board:D_TVS",
        "SMAJ18A",
        VPP_PROTECTED,
        GROUND_NET,
        "Low-leakage TVS on VPP at the board connector, behind the series resistor",
        FP["tvs"],
        description="Low-leakage TVS diode, 18 V standoff",
    )
    program.diode(
        "board:D_TVS",
        "SMAJ18A",
        PUMP_PROTECTED,
        GROUND_NET,
        "Low-leakage TVS on PUMP_OUT at the board connector",
        FP["tvs"],
        description="Low-leakage TVS diode, 18 V standoff",
    )
    program.resistor(
        "PUMP_OUT",
        PUMP_PROTECTED,
        R_PUMP_SERIES,
        "PUMP_OUT series resistor at the connector: the die net holds only the mezzanine pin and this part",
    )
    program.heading(
        "Monitors: each path has a divided-down monitor into a controller analogue input and a test point."
    )
    program.resistor(
        VPP_PROTECTED, "VPP_DIV", R_VPP_DIV_TOP, "VPP monitor divider, top: 2.61 V at 20 V"
    )
    program.resistor(
        "VPP_DIV", GROUND_NET, R_VPP_DIV_BOTTOM, "VPP monitor divider, bottom"
    )
    program.resistor(
        "VPROG",
        "VPROG_MON",
        R_VPROG_DIV_TOP,
        "VPROG monitor divider, top: 3.0 V at 5.5 V",
    )
    program.resistor(
        "VPROG_MON", GROUND_NET, R_VPROG_DIV_BOTTOM, "VPROG monitor divider, bottom"
    )
    program.resistor(
        "PUMP_DIV_IN",
        "PUMP_DIV",
        R_PUMP_DIV_TOP,
        "PUMP_OUT monitor divider, top: 5 uA at 10 V",
    )
    program.resistor(
        "PUMP_DIV",
        GROUND_NET,
        R_PUMP_DIV_BOTTOM,
        "PUMP_OUT monitor divider, bottom (400k 0.1%: Yageo RT0603BRD07400KL Bucket 3; alt 402k 0.1% LCSC C218017)",
    )
    program.heading(
        "U5: unity-gain buffers for the two high-impedance dividers (pA input bias), so the ADC sees a low source impedance."
    )
    program.symbol(
        "board:TLV9062xD",
        "U5",
        "TLV9062",
        FP["opamp"],
        {"1": "VPP_MON", "2": "VPP_MON", "3": "VPP_DIV"},
        unit=1,
        function="Monitor buffer A: VPP divider",
        datasheet="https://www.ti.com/lit/ds/symlink/tlv9062.pdf",
        description="Dual rail-to-rail operational amplifier",
    )
    program.symbol(
        "board:TLV9062xD",
        "U5",
        "TLV9062",
        FP["opamp"],
        {"5": "PUMP_DIV", "6": "PUMP_MON", "7": "PUMP_MON"},
        unit=2,
        function="Monitor buffer B: PUMP_OUT divider",
    )
    program.symbol(
        "board:TLV9062xD",
        "U5",
        "TLV9062",
        FP["opamp"],
        {"4": GROUND_NET, "8": "3V3"},
        unit=3,
        function="Monitor buffers: supply",
    )

    bus.heading(
        "Nine 3-lug TRB vertical THT Virgin-PTFE triaxial jacks (J20-J28, Trompeter CBJ70), one per line, mating via "
        "0.3 m 3-lug TRB cables to the bare-metal BJ78 Faraday bulkhead plate. Pin 1 (Centre) routes on buried In1.Cu "
        "inside a per-channel 3-layer driven-guard coaxial tunnel (F.Cu + In1.Cu walls + In2.Cu) tied exclusively to "
        "Pin 2 (SHIELD_<net>, NEVER strapped across channels on the PCB and NEVER GND); Pin 3 (Shell) is on outer shield GND."
    )
    for index, net in enumerate(GUARDED_BUS):
        bus.symbol(
            "board:Conn_Triax",
            f"J{20 + index}",
            f"TRIAX_{net}",
            FP["triax"],
            {"1": net, "2": f"{BUS_SHIELD_PREFIX}{net}", "3": GROUND_NET},
            datasheet="https://www.belfuse.com/product/part-details?partn=CBJ70",
            description="3-lug TRB vertical through-hole Virgin-PTFE triaxial jack (Trompeter CBJ70); Centre=signal, Guard=SHIELD_<net>, Shell=GND",
            function=f"3-lug TRB triaxial jack {net} (Pin 1={net}, Pin 2={BUS_SHIELD_PREFIX}{net} isolated driven guard tunnel, Pin 3=GND outer shield)",
        )

    monitor.heading(
        "I2C monitor bus: the current monitor (address 0x40) and the temperature sensor position (0x48). "
        "The sensor sits next to the COB connector."
    )
    monitor.resistor("SDA0", "3V3", R_I2C_PULLUP, "I2C bus pull-up, data")
    monitor.resistor("SCL0", "3V3", R_I2C_PULLUP, "I2C bus pull-up, clock")
    monitor.symbol(
        "board:LM75B",
        "U6",
        "LM75B",
        FP["temp"],
        {
            "1": "SDA0",
            "2": "SCL0",
            "3": None,
            "4": GROUND_NET,
            "5": GROUND_NET,
            "6": GROUND_NET,
            "7": GROUND_NET,
            "8": "3V3",
        },
        function="Temperature sensor position next to the COB connector, I2C address 0x48",
        datasheet="https://www.ti.com/lit/ds/symlink/lm75b.pdf",
        description="Digital temperature sensor and thermostat, I2C, SOIC-8",
    )

    # Deferred 0R controller isolation links, Faraday lid interlock (J2), and software-darkenable bring-up LEDs
    # (appended after monitor so historical R1-R58, D1-D21, and Q1-Q5 references stay invariant).
    control.heading(
        "Controller-side 0R SMD isolation links for non-clock driven lines (desolder to isolate controller pin "
        "for manual bench override); CLK retains jumper JP1."
    )
    for net in deferred_ctrl_links:
        control.resistor(
            f"{JUMPER_NET_PREFIX}{net}",
            f"{CONTROLLER_NET_PREFIX}{net}",
            "0R",
            f"Controller-side 0R isolation link {net}",
        )

    controller.heading(
        "Y1: low-jitter 25.000 MHz +/-10 ppm SMD quartz crystal (PF0/PF1) enabling zero-PLL-jitter direct MCO 25 MHz die clock, "
        "plus filtered VDDA_MCU analog reference, 4x VDD decoupling, NRST filter, BOOT0 DFU jumper, and 0.1-inch THT SWD header J12 (matching cal_cob J2)."
    )
    controller.symbol(
        "board:Crystal_GND24",
        "Y1",
        "25MHz",
        FP["xtal"],
        {"1": "XTAL_IN", "2": GROUND_NET, "3": "XTAL_OUT", "4": GROUND_NET},
        function="25.000 MHz +/-10 ppm quartz crystal reference for STM32G431 HSE and direct PA8 MCO die clock",
        datasheet="https://www.lcsc.com/product-detail/C9006.html",
        description="25.000 MHz +/-10 ppm 12 pF 3.2x2.5mm 4-pad SMD quartz crystal (Yangxing X322525MOB4SI, LCSC C9006)",
    )
    controller.capacitor("XTAL_IN", GROUND_NET, "18p", "25 MHz crystal load capacitor, OSC_IN")
    controller.capacitor("XTAL_OUT", GROUND_NET, "18p", "25 MHz crystal load capacitor, OSC_OUT")
    controller.resistor("3V3", "VDDA_MCU", R_VDDA_FILTER, "RC low-pass filter feeding quiet STM32 VDDA/VREF+ domain")
    controller.capacitor("VDDA_MCU", GROUND_NET, "1u", "Bulk decoupling, STM32 VDDA/VREF+ analog reference")
    controller.capacitor("VDDA_MCU", GROUND_NET, "100n", "HF decoupling, STM32 VDDA/VREF+ analog reference")
    controller.power_flag("VDDA_MCU")
    for bank_idx in range(1, 5):
        controller.capacitor("3V3", GROUND_NET, "100n", f"Local VDD decoupling {bank_idx}/4 for STM32G431RBT6")
    controller.capacitor("3V3", GROUND_NET, "4.7u", "Bulk 3.3 V decoupling for STM32G431RBT6", FP["c_big"])
    controller.resistor("MCU_NRST", "3V3", R_PULL, "Pull-up resistor on STM32 NRST")
    controller.capacitor("MCU_NRST", GROUND_NET, "100n", "Filter capacitor on STM32 NRST")
    controller.resistor("MCU_BOOT0", GROUND_NET, R_PULL, "Default Flash-boot pull-down on STM32 PB8-BOOT0")
    controller.jumper2(
        "MCU_BOOT0",
        "3V3",
        "ROM USB-DFU bootloader jumper (short to 3V3 at reset to flash over USB-C without ST-Link)",
    )
    controller.connector(
        "board:Conn_01x05",
        "J12",
        "SWD_1x05_THT",
        FP["hdr_1x5"],
        ["3V3", "MCU_SWCLK", GROUND_NET, "MCU_SWDIO", "MCU_NRST"],
        function="Standard 0.1-inch (2.54 mm) 1x05 THT SWD programming header matching cal_cob J2 (1=3V3, 2=SWCLK, 3=GND, 4=SWDIO, 5=NRST)",
    )

    controller.heading(
        "J18: USB 2.0 Full-Speed (12 Mbps, no 480 Mbps HS microframe burst noise) Type-C host port with USBLC6-2SC6 ESD array (U8) "
        "and JP_USB VBUS isolation jumper so host USB 5 V ripple can be completely disconnected during bench-powered <20 fA runs."
    )
    controller.symbol(
        "board:USB_C_Receptacle_USB2.0_16P",
        "J18",
        "USB_C_16P",
        FP["usbc"],
        {
            "A1": GROUND_NET,
            "A4": "VUSB_RAW",
            "A5": "USB_CC1",
            "A6": "USB_DP",
            "A7": "USB_DM",
            "A8": None,
            "A9": "VUSB_RAW",
            "A12": GROUND_NET,
            "B1": GROUND_NET,
            "B4": "VUSB_RAW",
            "B5": "USB_CC2",
            "B6": "USB_DP",
            "B7": "USB_DM",
            "B8": None,
            "B9": "VUSB_RAW",
            "B12": GROUND_NET,
            "SH": GROUND_NET,
        },
        function="USB-C 2.0 Full-Speed host receptacle",
        datasheet="https://www.lcsc.com/product-detail/C165948.html",
        description="USB 2.0 Type-C 16-pin SMD receptacle (HRO TYPE-C-31-M-12, LCSC C165948)",
    )
    controller.resistor("USB_CC1", GROUND_NET, R_USB_CC, "USB-C CC1 5.1k Rd device pull-down")
    controller.resistor("USB_CC2", GROUND_NET, R_USB_CC, "USB-C CC2 5.1k Rd device pull-down")
    controller.symbol(
        "board:USBLC6-2SC6",
        "U8",
        "USBLC6-2SC6",
        FP["lvc"],
        {
            "1": "USB_DM",
            "2": GROUND_NET,
            "3": "USB_DP",
            "4": "USB_DP",
            "5": "VUSB_RAW",
            "6": "USB_DM",
        },
        function="Low-capacitance rail-to-rail ESD clamp on USB-C D+/D- and VBUS",
        datasheet="https://www.st.com/resource/en/datasheet/usblc6-2.pdf",
        description="USB 2.0 Full-Speed ESD protection array, SOT-23-6 (STMicroelectronics USBLC6-2SC6, LCSC C7519)",
    )
    controller.capacitor("VUSB_RAW", GROUND_NET, "100n", "USB VBUS ESD clamp bypass capacitor")
    controller.jumper2(
        "VUSB_RAW",
        USB_NET,
        "USB VBUS power link (close for USB-powered desk use; open on bench DC to block host USB 5 V ripple)",
    )

    controller.heading(
        "J2: Faraday-box lid interlock microswitch input (closed to GND when lid is shut; ESD-clamped and pulled up to 3.3 V) "
        "and software-darkenable firmware bring-up LED."
    )
    controller.connector(
        "board:Conn_01x02",
        "J2",
        "Lid_interlock",
        FP["hdr_1x2"],
        ["LID_SW_H", GROUND_NET],
        function="Faraday enclosure lid interlock switch header (Pin 1 = switch, Pin 2 = GND)",
    )
    controller.resistor(
        "LID_SW_H",
        "LID_CLOSED_N",
        R_HEADER_SERIES,
        "Series protection resistor for Faraday lid interlock switch",
    )
    controller.resistor(
        "LID_CLOSED_N",
        "3V3",
        R_PULL,
        "Pull-up on active-low Faraday lid interlock input (HIGH = lid open, LOW = lid closed)",
    )
    controller.diode(
        "board:D_TVS",
        "PESD5V0S1BA",
        "LID_SW_H",
        GROUND_NET,
        "ESD protection on Faraday lid interlock switch input",
        description="Bidirectional low-capacitance ESD protection diode",
    )
    controller.resistor(
        "STATUS_LED",
        "STATUS_LED_A",
        R_LED,
        "Current-limiting resistor for die-ready / PWR status LED (software-off during dark tests)",
    )
    controller.led(
        "GREEN",
        GROUND_NET,
        "STATUS_LED_A",
        "Webcam bring-up LED 4/11: PWR / die power-good & select-zero OK (0603 green, 0 uA when LED OFF)",
        description="0603 green SMD LED (Everlight 19-217/GHC-YR1S2/3T, LCSC C72043)",
    )
    controller.resistor(
        "LID_LED",
        "LID_LED_A",
        R_LED,
        "Current-limiting resistor for Faraday lid-closed status LED (software-off during dark tests)",
    )
    controller.led(
        "GREEN",
        GROUND_NET,
        "LID_LED_A",
        "Webcam bring-up LED 5/11: LID Faraday interlock J2 closed (0603 green, 0 uA when LED OFF)",
        description="0603 green SMD LED (Everlight 19-217/GHC-YR1S2/3T, LCSC C72043)",
    )
    controller.resistor(
        "CLK_LED",
        "CLK_LED_A",
        R_LED,
        "Current-limiting resistor for die CLK active LED (software-off during dark tests)",
    )
    controller.led(
        "YELLOW",
        GROUND_NET,
        "CLK_LED_A",
        "Webcam bring-up LED 6/11: CLK active on PA8 MCO/TIM1 (0603 yellow, 0 uA when LED OFF)",
        description="0603 yellow SMD LED (Hubei KENTO KT-0603Y, LCSC C2287)",
    )
    controller.resistor(
        "SPI_LED",
        "SPI_LED_A",
        R_LED,
        "Current-limiting resistor for 50 ms stretched SPI activity LED (software-off during dark tests)",
    )
    controller.led(
        "YELLOW",
        GROUND_NET,
        "SPI_LED_A",
        "Webcam bring-up LED 7/11: SPI XFER activity (50 ms stretch for 30 fps webcams; 0 uA immediately on LED OFF)",
        description="0603 yellow SMD LED (Hubei KENTO KT-0603Y, LCSC C2287)",
    )
    controller.resistor(
        "FAULT_LED",
        "FAULT_LED_A",
        R_LED,
        "Current-limiting resistor for latched POST / interlock fault LED (software-off during dark tests)",
    )
    controller.led(
        "RED",
        GROUND_NET,
        "FAULT_LED_A",
        "Webcam bring-up LED 11/11: FLT latched POST/I2C/DIE_PG/lid-trip fault (0603 red, 0 uA when LED OFF)",
        description="0603 red SMD LED (Hubei KENTO KT-0603R, LCSC C2286)",
    )

    power.heading(
        "U7: dedicated low-noise 3.3 V CMOS linear LDO regulator for the STM32G431 controller and digital/monitor domain, "
        "keeping the ultra-low-noise LT3045 (U3) 100% isolated and dedicated to the die supply."
    )
    power.symbol(
        "board:AP2112K-3.3",
        "U7",
        "AP2112K-3.3",
        FP["ldo_sot23_5"],
        {
            "1": RAIL_NET,
            "2": GROUND_NET,
            "3": RAIL_NET,
            "4": None,
            "5": "3V3",
        },
        function="Dedicated 3.3 V linear LDO regulator for controller and monitor ICs",
        datasheet="https://www.diodes.com/assets/Datasheets/AP2112.pdf",
        description="600mA CMOS Low-Noise 3.3V Linear LDO Regulator, SOT-23-5 (Diodes Inc AP2112K-3.3TRG1, LCSC C51118)",
    )
    power.capacitor(RAIL_NET, GROUND_NET, "1u", "Input capacitor, 3.3 V controller LDO")
    power.capacitor("3V3", GROUND_NET, "10u", "Output capacitor, 3.3 V controller LDO")

    power.heading(
        "Bring-up rail LEDs (+5V_RAIL, +3V3 controller LDO, and switched VDIE_DIE upstream of INA228 shunt R_SHUNT) "
        "with separate 2N7002 low-side dark-mode switches (Q6, Q8, Q7) gated by LED_EN (5V-tolerant STM32 PC7). "
        "The 100k/150k divider biases LED_EN to ~3.0 V from 5V_RAIL at cold power-on so the 5V LED lights even if U7 (3V3) "
        "is faulted (<3.6 V unpowered FT limit); driving LED_EN LOW (0 V) turns every rail LED 100% dark (0.000 uA)."
    )
    power.resistor(
        "LED_EN",
        RAIL_NET,
        R_LED_EN_TOP,
        "Bring-up LED enable upper bias from 5V_RAIL: lights 5V LED at power-up even if 3V3 LDO is down",
    )
    power.resistor(
        "LED_EN",
        GROUND_NET,
        R_LED_EN_BOTTOM,
        "Bring-up LED enable lower divider resistor: caps cold-MCU LED_EN Thevenin bias to 0.60 x 5V_RAIL (~3.0 V < 3.6 V FT limit)",
    )
    power.symbol(
        "board:Q_NMOS_GSD",
        "Q6",
        "2N7002",
        FP["nfet"],
        {"1": "LED_EN", "2": GROUND_NET, "3": "LED_5V_K"},
        function="5V_RAIL bring-up LED dark-mode low-side switch",
    )
    power.symbol(
        "board:Q_NMOS_GSD",
        "Q7",
        "2N7002",
        FP["nfet"],
        {"1": "LED_EN", "2": GROUND_NET, "3": "LED_VDIE_K"},
        function="VDIE_DIE bring-up LED dark-mode low-side switch (isolated from 5V_RAIL and 3V3)",
    )
    power.symbol(
        "board:Q_NMOS_GSD",
        "Q8",
        "2N7002",
        FP["nfet"],
        {"1": "LED_EN", "2": GROUND_NET, "3": "LED_3V3_K"},
        function="3V3 controller LDO bring-up LED dark-mode low-side switch",
    )
    power.resistor(
        RAIL_NET,
        "LED_5V_A",
        R_LED,
        "Current-limiting resistor for 5V_RAIL bring-up LED",
    )
    power.led(
        "GREEN",
        "LED_5V_K",
        "LED_5V_A",
        "Webcam bring-up LED 1/11: 5V_RAIL power present (lights even if 3V3 is down; dark when LED_EN=0)",
        description="0603 green SMD LED (Everlight 19-217/GHC-YR1S2/3T, LCSC C72043)",
    )
    power.resistor(
        "3V3",
        "LED_3V3_A",
        R_LED,
        "Current-limiting resistor for 3V3 controller LDO bring-up LED",
    )
    power.led(
        "GREEN",
        "LED_3V3_K",
        "LED_3V3_A",
        "Webcam bring-up LED 2/11: 3V3 controller LDO U7 healthy (dark when LED_EN=0)",
        description="0603 green SMD LED (Everlight 19-217/GHC-YR1S2/3T, LCSC C72043)",
    )
    power.resistor(
        "VDIE_DIE",
        "LED_VDIE_A",
        R_LED,
        "Current-limiting resistor for switched VDIE_DIE bring-up LED (upstream of R_SHUNT)",
    )
    power.led(
        "GREEN",
        "LED_VDIE_K",
        "LED_VDIE_A",
        "Webcam bring-up LED 3/11: VDIE switched die supply upstream of INA228 shunt (dark when PWR DOWN or LED_EN=0)",
        description="0603 green SMD LED (Everlight 19-217/GHC-YR1S2/3T, LCSC C72043)",
    )

    program.heading(
        "Separate hardware-truthful relay coil indicators (VPP on K1, VPROG on K2, PUMP on K3) with high-side "
        "AO3401A P-FET dark-mode switches (Q9 on HV_COIL_5V, Q11 on 5V_RAIL) gated by LED_EN (via Q10, Q12). "
        "When LED ON, VPP/VPROG prove both J19 lid-cutoff closure and actual K1/K2 coil energization; when LED OFF "
        "(LED_EN=0), Q9 and Q11 open completely so ALL relay LEDs emit 0 photons even during active HV/pump testing."
    )
    program.symbol(
        "board:Q_PMOS_GSD",
        "Q9",
        "AO3401A",
        FP["pfet"],
        {"1": "HV_LED_G", "2": HV_COIL_SUPPLY, "3": "HV_LED_SUP"},
        function="High-side dark-mode P-FET cutting off VPP and VPROG relay LEDs when LED_EN=0",
    )
    program.resistor(
        HV_COIL_SUPPLY,
        "HV_LED_G",
        R_GATE,
        "Pull-up holding Q9 HV LED high-side switch OFF (0 uA) whenever LED_EN=0",
    )
    program.symbol(
        "board:Q_NMOS_GSD",
        "Q10",
        "2N7002",
        FP["nfet"],
        {"1": "LED_EN", "2": GROUND_NET, "3": "HV_LED_G"},
        function="Gate driver enabling Q9 HV relay LEDs when LED_EN=1 (zero galvanic path from 5V_RAIL to HV_COIL_5V)",
    )
    program.resistor(
        "HV_LED_SUP",
        "VPP_LED_A",
        R_LED,
        "Current-limiting resistor for K1 VPP HV-armed red warning LED",
    )
    program.led(
        "RED",
        "VPP_LED_K",
        "VPP_LED_A",
        "Webcam bring-up LED 9/11: VPP relay K1 coil energized & J19 closed (0603 red, dark when disarmed or LED OFF)",
        description="0603 red SMD LED (Hubei KENTO KT-0603R, LCSC C2286)",
    )
    program.diode(
        "board:D_Schottky",
        "1N4148",
        "VPP_COIL",
        "VPP_LED_K",
        "Reverse-blocking diode protecting VPP LED from K1 flyback and cross-coil bias",
    )
    program.resistor(
        "HV_LED_SUP",
        "VPROG_LED_A",
        R_LED,
        "Current-limiting resistor for K2 VPROG HV-armed red warning LED",
    )
    program.led(
        "RED",
        "VPROG_LED_K",
        "VPROG_LED_A",
        "Webcam bring-up LED 10/11: VPROG relay K2 coil energized & J19 closed (0603 red, dark when disarmed or LED OFF)",
        description="0603 red SMD LED (Hubei KENTO KT-0603R, LCSC C2286)",
    )
    program.diode(
        "board:D_Schottky",
        "1N4148",
        "VPROG_COIL",
        "VPROG_LED_K",
        "Reverse-blocking diode protecting VPROG LED from K2 flyback and cross-coil bias",
    )
    program.symbol(
        "board:Q_PMOS_GSD",
        "Q11",
        "AO3401A",
        FP["pfet"],
        {"1": "PUMP_LED_G", "2": RAIL_NET, "3": "PUMP_LED_SUP"},
        function="High-side dark-mode P-FET cutting off PUMP_OUT relay LED when LED_EN=0",
    )
    program.resistor(
        RAIL_NET,
        "PUMP_LED_G",
        R_GATE,
        "Pull-up holding Q11 PUMP LED high-side switch OFF (0 uA) whenever LED_EN=0",
    )
    program.symbol(
        "board:Q_NMOS_GSD",
        "Q12",
        "2N7002",
        FP["nfet"],
        {"1": "LED_EN", "2": GROUND_NET, "3": "PUMP_LED_G"},
        function="Gate driver enabling Q11 PUMP_OUT relay LED when LED_EN=1",
    )
    program.resistor(
        "PUMP_LED_SUP",
        "PUMP_LED_A",
        R_LED,
        "Current-limiting resistor for K3 PUMP_OUT measure-mode yellow LED",
    )
    program.led(
        "YELLOW",
        "PUMP_LED_K",
        "PUMP_LED_A",
        "Webcam bring-up LED 8/11: PUMP relay K3 energized (PUMP MEASURE unshorted; 0603 yellow, dark on LED OFF)",
        description="0603 yellow SMD LED (Hubei KENTO KT-0603Y, LCSC C2287)",
    )
    program.diode(
        "board:D_Schottky",
        "1N4148",
        "PUMP_COIL",
        "PUMP_LED_K",
        "Reverse-blocking diode protecting PUMP LED from K3 flyback",
    )
    program.connector(
        "board:Conn_01x02",
        "J19",
        "Lid_coil_cutoff",
        FP["hdr_1x2"],
        [RAIL_NET, HV_COIL_SUPPLY],
        function="External lid interlock dry contact in series with both program relay coils; open removes coil power",
    )
    program.diode(
        "board:D_TVS",
        "SMAJ6.0A",
        "VPROG",
        GROUND_NET,
        "6.0 V unidirectional TVS on bare HV pad VPROG (off at 5.5 V eFuse blow, clamps ESD below 10.3 V)",
        FP["tvs"],
        description="400W 6.0V unidirectional TVS diode, SMA (Diodes Inc SMAJ6.0A-13-F, LCSC C110522)",
    )

    headers.heading(
        "On-board ESD & series current-limiting protection for the six bare above-3.3 V silicon pads on J11 "
        "(gf180mcu_ws_ip__bare_hv_pad: zero on-die ESD clamps). VDDH_I..III carry 100R + SD18C (18 V bidirectional "
        "SOD-323); BLG_I_MON/II/III carry 1k + 0R desolderable link + SD18C so sub-nA bit-line leakage metrology "
        "can optionally unlink diode leakage while keeping series resistance."
    )
    for net in BARE_HV_RAIL_NETS:
        hdr_net = f"{net}{HEADER_NET_SUFFIX}"
        headers.resistor(
            net,
            hdr_net,
            R_BARE_HV_RAIL_SERIES,
            f"Series current-limiting protection resistor between bare HV silicon pad {net} and J11",
        )
        headers.diode(
            "board:D_TVS",
            "SD18C",
            hdr_net,
            GROUND_NET,
            f"18 V bidirectional low-leakage ESD protection on bare HV rail {net} at J11",
            FP["esd"],
            description="18V 220W bidirectional low-leakage ESD protection diode, SOD-323 (Tech Public SD18C, LCSC C53477726)",
        )
    for net in BARE_HV_BITLINE_NETS:
        hdr_net = f"{net}{HEADER_NET_SUFFIX}"
        esd_net = f"{net}{ESD_LINK_SUFFIX}"
        headers.resistor(
            net,
            hdr_net,
            R_BARE_HV_BLG_SERIES,
            f"Series current-limiting protection resistor between bare HV bit-line pad {net} and J11",
        )
        headers.resistor(
            hdr_net,
            esd_net,
            "0R",
            f"Desolderable 0R isolation link for {net} ESD diode (open only for sub-nA direct bit-line leakage metrology)",
        )
        headers.diode(
            "board:D_TVS",
            "SD18C",
            esd_net,
            GROUND_NET,
            f"18 V bidirectional low-leakage ESD protection on bare HV bit-line monitor {net} at J11",
            FP["esd"],
            description="18V 220W bidirectional low-leakage ESD protection diode, SOD-323 (Tech Public SD18C, LCSC C53477726)",
        )

    sheets = [controller, control, headers, power, program, bus, monitor]
    for page, sheet in enumerate(sheets, start=2):
        x = 330.2 + ((page - 2) % 2) * 110
        y = 40.64 + ((page - 2) // 2) * 50.8
        root.body.append(
            f"\t(sheet\n\t\t(at {num(x)} {num(y)})\n\t\t(size 76.2 25.4)\n\t\t(fields_autoplaced yes)\n"
            f"\t\t(stroke\n\t\t\t(width 0.1524)\n\t\t\t(type solid)\n\t\t)\n"
            f'\t\t(fill\n\t\t\t(color 0 0 0 0.0000)\n\t\t)\n\t\t(uuid "{uid(f"root:sheetbox:{sheet.name}")}")\n'
            f'\t\t(property "Sheetname" "{sheet.name}"\n\t\t\t(at {num(x)} {num(y - 0.762)} 0)\n'
            f"\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n\t\t\t\t(justify left bottom)\n\t\t\t)\n\t\t)\n"
            f'\t\t(property "Sheetfile" "{sheet.name}.kicad_sch"\n\t\t\t(at {num(x)} {num(y + 25.4 + 0.762)} 0)\n'
            f"\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n\t\t\t\t(justify left top)\n\t\t\t)\n\t\t)\n"
            f'\t\t(instances\n\t\t\t(project "{PROJECT}"\n\t\t\t\t(path "/{ROOT_UUID}"\n\t\t\t\t\t(page "{page}")\n\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)'
        )
    return root, sheets


def generate():
    global LIBRARY
    LIBRARY = load_library(LIB_FILE)
    COUNTERS.clear()
    rows = read_pinmap(PINMAP_FILE)
    grounds = ground_pins(UPSTREAM_SCH.read_text(encoding="utf-8"))
    root, sheets = build(rows, grounds)
    files = {f"{root.name}.kicad_sch": root.render(True)}
    for sheet in sheets:
        files[f"{sheet.name}.kicad_sch"] = sheet.render(False)
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Generate the test board schematic from the pin map, or check it is current."
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="write board/*.kicad_sch; by default only check",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=BOARD_DIR,
        help="directory of the schematic files",
    )
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    try:
        files = generate()
    except (SchematicError, SexpError, OSError, board_pinmap.PinmapError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    stale = []
    for name, text in files.items():
        path = args.output / name
        if args.write:
            args.output.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        elif not path.is_file() or path.read_bytes().decode("utf-8") != text:
            stale.append(name)
    if args.write:
        if not args.quiet:
            print(f"wrote {len(files)} schematic files to {args.output}")
        return 0
    if stale:
        print(
            f"stale or missing: {', '.join(stale)}; run python3 scripts/board_schematic.py --write",
            file=sys.stderr,
        )
        return 1
    if not args.quiet:
        print(f"{len(files)} schematic files are current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
