#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the test-board pin map: die pad, COB bond pad, mezzanine pin, board net.

``docs/board/pinmap.csv`` is joined from three pinned sources and is never
edited by hand.

``librelane/slots/slot_1x1.yaml``
    The template's pad ring: the instance on each of the 74 positions
    (wafer-space/gf180mcu-project-template, commit pinned below).

``floorplan/pads.csv``
    The die's pad table: template instance, owner and net, one row per pad
    position. Optional columns: ``side``, ``order``, ``template_type``,
    ``direction``, ``voltage_class``, ``note``.

``docs/board/upstream/``
    Verbatim copies (Apache-2.0) of two files from
    wafer-space/chip-on-board-wire-bonded-pcbs at the commit pinned below.
    Their SHA-256 is checked on every run.

    ``netlist.ipc``
        The copper of the 1x1 chip-on-board (COB) breakout: each of the 74
        bond pads to a net, and each net to a pin of the COB's 70-pin
        mezzanine connector.
    ``motherboards.kicad_sch``
        wafer.space's example motherboards. The mezzanine symbol in it
        aliases each pin of the mating connector on the board to a pad.

Template instances are matched to bond pads by walking the 74 ring positions
and keeping the walk on which every ground pad, every I/O supply pad and every
core supply pad of the template lands on a bond pad whose COB net is of the
same kind. The slot file lists the south and north rows left to right and the
east and west rows bottom to top (OpenROAD ``place_pads``), which fixes the
order of the walk. Of the eight walks that start at a corner, exactly one must
match.

The COB connector and the mating connector on the board number their pins in
opposite directions. For every pad the connector carries individually, the
COB netlist gives the COB pin and the motherboard symbol gives the board pin;
the script requires the two to be a fixed mirror on all of them, and requires
the pins left over on each side to map onto each other as a set.

The script fails, writing nothing, if a signal pad has no mezzanine pin, if
two pads map to one pin, or if a net in the pad table is missing from the
output. The ground bond pads share one net and are the one exception to one
pad per pin: they are reported, and the pad table must not put a signal on
them.

Usage, from the repository root::

    python3 scripts/board_pinmap.py --write [--pads PATH]
    python3 scripts/board_pinmap.py [--pads PATH]

The first form regenerates the CSV; the second only checks that it is current.
Until ``floorplan/pads.csv`` exists, pass
``--pads tests/fixtures/board_pinmap/pads.csv``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

TEMPLATE_REPO = "https://github.com/wafer-space/gf180mcu-project-template"
TEMPLATE_COMMIT = "64eb55cdb1455d970d25f417206f8b1a102a71e8"
SLOT_FILE = "librelane/slots/slot_1x1.yaml"

UPSTREAM_REPO = "https://github.com/wafer-space/chip-on-board-wire-bonded-pcbs"
UPSTREAM_COMMIT = "8572b309f1fed3c847581968b0dd383083680082"
UPSTREAM_DIR = "docs/board/upstream"
UPSTREAM_FILES = {
    "netlist.ipc": (
        "run-1/1x1-cob/production/netlist.ipc",
        "0306a442bc3474cbbabb3b151fc8b69ad430702df77618da817d52f0872cba95",
    ),
    "motherboards.kicad_sch": (
        "run-1/motherboards/motherboards.kicad_sch",
        "04773d3bb74c3702fed5f39ec02e9679f97e52ce6dc1046616103d09c0b564e8",
    ),
}

PAD_TABLE_FILE = "floorplan/pads.csv"
PINMAP_FILE = "docs/board/pinmap.csv"

BOND_PAD_COUNT = 74
MEZZANINE_PIN_COUNT = 70

RING_WALK = (
    ("PAD_SOUTH", "south", 1),
    ("PAD_EAST", "east", 1),
    ("PAD_NORTH", "north", -1),
    ("PAD_WEST", "west", -1),
)
CORNERS = {
    ("counter-clockwise", "south"): "south-west",
    ("counter-clockwise", "east"): "south-east",
    ("counter-clockwise", "north"): "north-east",
    ("counter-clockwise", "west"): "north-west",
    ("clockwise", "south"): "south-east",
    ("clockwise", "east"): "north-east",
    ("clockwise", "north"): "north-west",
    ("clockwise", "west"): "south-west",
}

ARRAY_FAMILY = re.compile(
    r"^(dvdd_pads|dvss_pads|vdd_pads|vss_pads|bidir|inputs|analog)\[\d+\]$"
)
SINGLE_FAMILY = {"clk_pad": "clock", "rst_n_pad": "reset"}
FAMILY_DIRECTION = {
    "clock": "input",
    "reset": "input",
    "inputs": "input",
    "bidir": "bidirectional",
    "analog": "analog",
    "dvdd_pads": "power",
    "vdd_pads": "power",
    "dvss_pads": "ground",
    "vss_pads": "ground",
}
FAMILY_CLASS = {
    "clock": "digital",
    "reset": "digital",
    "inputs": "digital",
    "bidir": "digital",
    "analog": "analog",
    "dvdd_pads": "supply",
    "vdd_pads": "supply",
    "dvss_pads": "ground",
    "vss_pads": "ground",
}
SUPPLY_KIND = {"dvdd_pads": "io_supply", "vdd_pads": "core_supply"}

GROUND_NETS = ("DVSS", "VSS", "GND")
SUPPLY_NETS = ("DVDD", "VDD")

CLASS_SPELLINGS = {
    "digital": "digital",
    "io": "digital",
    "analog": "analog",
    "high voltage": "high_voltage",
    "hv": "high_voltage",
    "low current sense": "low_current_sense",
    "guarded": "low_current_sense",
    "sense": "low_current_sense",
    "supply": "supply",
    "power": "supply",
    "ground": "ground",
}
CLASS_FLAGS = {"high_voltage": "high_voltage", "low_current_sense": "low_current_sense"}

INSTANCE_COLUMNS = ("template_instance", "pad", "instance")
OWNER_COLUMNS = ("owner",)
NET_COLUMNS = ("net",)
SIDE_COLUMNS = ("side", "edge")
ORDER_COLUMNS = ("order", "index", "position")
TEMPLATE_TYPE_COLUMNS = ("template_type",)
DIRECTION_COLUMNS = ("direction",)
CLASS_COLUMNS = ("voltage_class", "pad_class", "class", "pad_type", "type")
NOTE_COLUMNS = ("note", "notes")

COLUMNS = [
    "die_pad",
    "side",
    "order",
    "template_instance",
    "template_type",
    "bond_pad",
    "cob_net",
    "cob_mezzanine_pin",
    "board_mezzanine_pin",
    "net",
    "owner",
    "direction",
    "voltage_class",
    "class_source",
    "flags",
    "note",
]


class PinmapError(Exception):
    """A pin map could not be built, or one of its checks failed."""


@dataclass(frozen=True)
class RingPad:
    side: str
    order: int
    instance: str
    family: str


@dataclass(frozen=True)
class CobMap:
    bond_refdes: str
    connector_refdes: str
    bond_net: dict
    net_pins: dict
    connector_pins: list


@dataclass(frozen=True)
class RingNumbering:
    bond_pad: dict
    description: str
    candidates: int


@dataclass(frozen=True)
class PadTable:
    path: Path
    sha256: str
    rows: list
    has_direction: bool
    has_class: bool


@dataclass(frozen=True)
class Pinmap:
    rows: list
    notes: list
    report: str
    class_source: str


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def family_of(instance):
    match = ARRAY_FAMILY.match(instance)
    if match:
        return match.group(1)
    if instance in SINGLE_FAMILY:
        return SINGLE_FAMILY[instance]
    raise PinmapError(f"{SLOT_FILE}: unknown pad instance {instance!r}")


def kind_of(family):
    if family in ("dvss_pads", "vss_pads"):
        return "ground"
    return SUPPLY_KIND.get(family, "signal")


def type_of(family):
    """Return the pad table's type for a template family."""
    return (
        "power"
        if family in SUPPLY_KIND or family in ("dvss_pads", "vss_pads")
        else family
    )


def net_kind(net):
    name = net.upper()
    if name == "GND":
        return "ground"
    if name.startswith("VDD_CORE"):
        return "core_supply"
    if name.startswith(("VDD_IO", "PWR_AUX")):
        return "io_supply"
    return "signal"


def unescape_instance(raw, quoted):
    if quoted == '"':
        raw = raw.replace("\\\\", "\\")
    raw = raw.removesuffix(".pad")
    return re.sub(r"\\+([\[\]])", r"\1", raw)


def normalize_instance(name):
    return unescape_instance(name.strip(), None)


def template_ring(slot_text):
    """Return the slot file's pad positions: south, east, north, then west, as listed."""
    ring = []
    for key, side, _sign in RING_WALK:
        match = re.search(
            rf"^{key}:[ \t]*\[(.*?)^\]", slot_text, re.DOTALL | re.MULTILINE
        )
        if not match:
            raise PinmapError(f"{SLOT_FILE}: no `{key}: [ ... ]` list")
        body = re.sub(r"#[^\n]*", "", match.group(1))
        names = re.findall(r'"([^"\n]*)"|\'([^\'\n]*)\'|([^\s,"\[\]]+)', body)
        for order, groups in enumerate(names, 1):
            raw = next(group for group in groups if group)
            quoted = '"' if groups[0] else "'" if groups[1] else None
            instance = unescape_instance(raw, quoted)
            ring.append(RingPad(side, order, instance, family_of(instance)))
    if not ring:
        raise PinmapError(f"{SLOT_FILE}: no pad positions")
    instances = [pad.instance for pad in ring]
    if len(set(instances)) != len(instances):
        raise PinmapError(f"{SLOT_FILE}: a pad instance is listed twice")
    return ring


def cob_bond_map(netlist_text):
    """Read the COB netlist: bond pads to nets, nets to mezzanine connector pins."""
    components = {}
    for line, text in enumerate(netlist_text.splitlines(), 1):
        if not text.strip() or text.startswith("P ") or text.strip() == "999":
            continue
        if text.startswith("317"):
            continue
        fields = text[3:].split() if text.startswith("327") else []
        if len(fields) < 3:
            raise PinmapError(f"netlist.ipc:{line}: unrecognised record {text[:24]!r}")
        net, refdes, pin = fields[0], fields[1], fields[2].lstrip("-")
        components.setdefault(refdes, []).append((pin, net))

    def numbered_of(pins):
        return [pin for pin, _net in pins if pin.isdigit()]

    rings = []
    for refdes, pins in components.items():
        if set(range(1, BOND_PAD_COUNT + 1)) <= {int(pin) for pin in numbered_of(pins)}:
            rings.append(refdes)
    connectors = [
        refdes
        for refdes, pins in components.items()
        if len(numbered_of(pins)) == MEZZANINE_PIN_COUNT
    ]
    if len(rings) != 1 or len(connectors) != 1:
        raise PinmapError(
            f"netlist.ipc: expected one component with bond pads 1 to {BOND_PAD_COUNT} "
            f"and one with {MEZZANINE_PIN_COUNT} numbered pins, found {len(rings)} and "
            f"{len(connectors)}"
        )
    ring_pins = components[rings[0]]
    bond_net = {
        int(pin): net
        for pin, net in ring_pins
        if pin.isdigit() and int(pin) <= BOND_PAD_COUNT
    }
    if sorted(bond_net) != list(range(1, BOND_PAD_COUNT + 1)):
        raise PinmapError(
            f"netlist.ipc: bond pads are not numbered 1 to {BOND_PAD_COUNT}"
        )
    extra = [
        net for pin, net in ring_pins if not pin.isdigit() or int(pin) > BOND_PAD_COUNT
    ]
    if any(net != "GND" for net in extra):
        raise PinmapError(
            f"netlist.ipc: {rings[0]} has pads beyond the {BOND_PAD_COUNT} bond pads that "
            "are not ground"
        )
    net_pins = {}
    connector_pins = []
    for pin, net in components[connectors[0]]:
        if pin.isdigit():
            net_pins.setdefault(net, []).append(int(pin))
            connector_pins.append(int(pin))
    if sorted(connector_pins) != list(range(1, MEZZANINE_PIN_COUNT + 1)):
        raise PinmapError(
            f"netlist.ipc: mezzanine pins are not numbered 1 to {MEZZANINE_PIN_COUNT}"
        )
    return CobMap(rings[0], connectors[0], bond_net, net_pins, sorted(connector_pins))


def parse_sexp(text):
    token = re.compile(r'\s*(?:"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+))', re.DOTALL)
    stack = [[]]
    position = 0
    while position < len(text):
        if not text[position:].strip():
            break
        match = token.match(text, position)
        if not match:
            raise PinmapError("motherboards.kicad_sch: not a valid s-expression file")
        position = match.end()
        if match.group(1) is not None:
            stack[-1].append(match.group(1).replace('\\"', '"').replace("\\\\", "\\"))
        elif match.group(2) == "(":
            stack.append([])
        elif match.group(2) == ")":
            node = stack.pop()
            if not stack:
                raise PinmapError("motherboards.kicad_sch: unbalanced parentheses")
            stack[-1].append(node)
        else:
            stack[-1].append(match.group(3))
    if len(stack) != 1:
        raise PinmapError("motherboards.kicad_sch: unbalanced parentheses")
    return stack[0]


def find_all(node, head):
    found = []
    if isinstance(node, list):
        if node and node[0] == head:
            found.append(node)
        for child in node:
            found.extend(find_all(child, head))
    return found


def value(node, head):
    for child in node:
        if isinstance(child, list) and child and child[0] == head:
            return child[1]
    return None


def motherboard_pins(sch_text):
    """Return pin number to pin name for the example motherboards' mezzanine symbol."""
    libraries = find_all(parse_sexp(sch_text), "lib_symbols")
    if len(libraries) != 1:
        raise PinmapError("motherboards.kicad_sch: expected one lib_symbols block")
    matches = []
    for symbol in libraries[0]:
        if not (isinstance(symbol, list) and symbol and symbol[0] == "symbol"):
            continue
        pins = {}
        for pin in find_all(symbol, "pin"):
            number = value(pin, "number")
            if number is not None:
                pins[number] = value(pin, "name")
        numbered = {
            int(number): name for number, name in pins.items() if number.isdigit()
        }
        if sorted(numbered) == list(range(1, MEZZANINE_PIN_COUNT + 1)):
            matches.append(numbered)
    if len(matches) != 1:
        raise PinmapError(
            f"motherboard symbol: expected one symbol with pins 1 to {MEZZANINE_PIN_COUNT}, "
            f"found {len(matches)}"
        )
    return matches[0]


def ring_numbering(ring, bond_net):
    """Find the one walk around the ring whose ground and supply pads match the bond map."""
    counter_clockwise = []
    for _key, side, sign in RING_WALK:
        pads = [pad for pad in ring if pad.side == side]
        counter_clockwise.extend(pads if sign > 0 else pads[::-1])
    if len(counter_clockwise) != len(bond_net):
        raise PinmapError(
            f"the template ring has {len(counter_clockwise)} pad positions but the COB "
            f"bond map has {len(bond_net)} bond pads"
        )
    sides = [side for _key, side, _sign in RING_WALK]
    matches = []
    best = None
    for direction, sequence in (
        ("counter-clockwise", counter_clockwise),
        ("clockwise", counter_clockwise[::-1]),
    ):
        for side in sides:
            start = next(i for i, pad in enumerate(sequence) if pad.side == side)
            walk = sequence[start:] + sequence[:start]
            mismatches = [
                (bond_pad, pad)
                for bond_pad, pad in enumerate(walk, 1)
                if kind_of(pad.family) != net_kind(bond_net[bond_pad])
            ]
            if not mismatches:
                matches.append((direction, walk))
            if best is None or len(mismatches) < best[0]:
                best = (len(mismatches), mismatches)
    total = 2 * len(RING_WALK)
    if len(matches) != 1:
        if not matches:
            bond_pad, pad = best[1][0]
            raise PinmapError(
                f"no ring numbering of the template ring matches the COB bond map: the "
                f"best of {total} walks has {best[0]} ground or supply mismatches, the "
                f"first at bond pad {bond_pad} ({bond_net[bond_pad]}), where the walk "
                f"puts {pad.instance} ({kind_of(pad.family)})"
            )
        raise PinmapError(
            f"ring numbering is ambiguous: {len(matches)} of {total} walks match the COB "
            "bond map"
        )
    direction, walk = matches[0]
    corner = CORNERS[(direction, walk[0].side)]
    description = (
        f"{direction} from bond pad 1 at the {corner} corner "
        f"({walk[0].side} {walk[0].order} = {walk[0].instance}), the only one of {total} "
        "walks whose ground and supply pads match the COB bond map"
    )
    return RingNumbering(
        {pad.instance: bond_pad for bond_pad, pad in enumerate(walk, 1)}, description, 1
    )


def read_pad_table(path):
    """Read the die's pad table; instance, owner and net columns are required."""
    path = Path(path)
    raw = path.read_bytes()
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    header_row = next(reader, None)
    if header_row is None:
        raise PinmapError(f"{path}: pad table is empty")
    header = [name.strip().lower() for name in header_row]
    if len(set(header)) != len(header):
        raise PinmapError(f"{path}: a column is named twice")

    def column(aliases, what, required):
        hits = [alias for alias in aliases if alias in header]
        if len(hits) > 1:
            raise PinmapError(f"{path}: columns {hits} all name the {what}; keep one")
        if hits:
            return header.index(hits[0])
        if required:
            raise PinmapError(
                f"{path}: no {what} column, expected one of {list(aliases)}; "
                f"the columns are {header}"
            )
        return None

    index = {
        "instance": column(INSTANCE_COLUMNS, "template instance", True),
        "owner": column(OWNER_COLUMNS, "owner", True),
        "net": column(NET_COLUMNS, "net", True),
        "side": column(SIDE_COLUMNS, "side", False),
        "order": column(ORDER_COLUMNS, "order", False),
        "template_type": column(TEMPLATE_TYPE_COLUMNS, "template type", False),
        "direction": column(DIRECTION_COLUMNS, "direction", False),
        "voltage_class": column(CLASS_COLUMNS, "voltage class", False),
        "note": column(NOTE_COLUMNS, "note", False),
    }
    rows = []
    for line, values in enumerate(reader, 2):
        if len(values) > len(header):
            raise PinmapError(
                f"{path}:{line}: {len(values)} fields, the header has {len(header)}"
            )
        values = values + [""] * (len(header) - len(values))
        if not any(value.strip() for value in values):
            continue
        row = {name: values[i].strip() for name, i in index.items() if i is not None}
        row["instance"] = normalize_instance(row["instance"])
        if row.get("order"):
            if not row["order"].isdigit():
                raise PinmapError(
                    f"{path}:{line}: order {row['order']!r} is not a number"
                )
            row["order"] = int(row["order"])
        if row.get("side"):
            row["side"] = row["side"].lower()
        row["line"] = line
        rows.append(row)
    return PadTable(
        path,
        hashlib.sha256(raw).hexdigest(),
        rows,
        index["direction"] is not None,
        index["voltage_class"] is not None,
    )


def normalize_class(value, where):
    key = re.sub(r"[\s\-]+", " ", value.strip().lower().replace("_", " "))
    if key not in CLASS_SPELLINGS:
        raise PinmapError(
            f"{where}: unknown voltage_class {value!r}, expected one of "
            f"{sorted(set(CLASS_SPELLINGS.values()))}"
        )
    return CLASS_SPELLINGS[key]


def check_nets_covered(pads_rows, rows):
    """Fail if a net named in the pad table is absent from the pin map rows."""
    wanted = {row["net"] for row in pads_rows if row["net"]}
    missing = wanted - {row["net"] for row in rows}
    if missing:
        raise PinmapError(
            "pad table net(s) missing from the pin map: " + ", ".join(sorted(missing))
        )


def build_pinmap(ring, numbering, cob, mb_pins, table):
    """Join the ring, its numbering, the COB map, the board symbol and the pad table."""
    position = {pad.instance: pad for pad in ring}
    entries = {}
    for row in table.rows:
        pad = position.get(row["instance"])
        where = f"{table.path}:{row['line']}"
        if pad is None:
            raise PinmapError(
                f"{where}: unknown template pad instance {row['instance']!r}"
            )
        if row["instance"] in entries:
            raise PinmapError(
                f"{where}: duplicate template pad instance {row['instance']!r}"
            )
        if row.get("side") and row["side"] != pad.side:
            raise PinmapError(
                f"{where}: {pad.instance} is listed on the {row['side']} side but the "
                f"template ring places it on the {pad.side} side: the pad table "
                "contradicts the template ring"
            )
        if row.get("order") and row["order"] != pad.order:
            raise PinmapError(
                f"{where}: {pad.instance} is listed at {pad.side} {row['order']} but the "
                f"template ring places it at {pad.side} {pad.order}: the pad table "
                "contradicts the template ring"
            )
        if row.get("template_type") and row["template_type"].lower() != type_of(
            pad.family
        ):
            raise PinmapError(
                f"{where}: template_type {row['template_type']!r} on {pad.instance} "
                f"contradicts the template ring, where it is a {type_of(pad.family)} pad"
            )
        entries[row["instance"]] = row

    by_bond_pad = {numbering.bond_pad[pad.instance]: pad for pad in ring}
    pin_pads = {}
    for bond_pad, net in sorted(cob.bond_net.items()):
        for pin in cob.net_pins.get(net, []):
            pin_pads.setdefault(pin, []).append(bond_pad)
    for pin, pads in sorted(pin_pads.items()):
        if len(pads) > 1 and any(cob.bond_net[pad] != "GND" for pad in pads):
            detail = ", ".join(f"{pad} ({cob.bond_net[pad]})" for pad in pads)
            raise PinmapError(
                f"mezzanine pin {pin} carries {len(pads)} bond pads: {detail}"
            )
    pad_pins = {}
    for bond_pad, net in sorted(cob.bond_net.items()):
        pins = cob.net_pins.get(net, [])
        if net != "GND" and len(pins) != 1:
            instance = by_bond_pad[bond_pad].instance
            if not pins:
                raise PinmapError(
                    f"bond pad {bond_pad} ({instance}, {net}) has no mezzanine pin"
                )
            raise PinmapError(
                f"bond pad {bond_pad} ({instance}, {net}) is on {len(pins)} mezzanine pins"
            )
        pad_pins[bond_pad] = pins

    cob_by_pad = {}
    for bond_pad, net in cob.bond_net.items():
        match = re.fullmatch(r"/PAD_(\d+)", net)
        if match:
            cob_by_pad[int(match.group(1))] = pad_pins[bond_pad][0]
    board_by_pad = {}
    for pin, name in mb_pins.items():
        match = re.fullmatch(r"pad_(\d+)", name)
        if match:
            board_by_pad[int(match.group(1))] = pin
    if set(cob_by_pad) != set(board_by_pad):
        only_cob = sorted(set(cob_by_pad) - set(board_by_pad))
        only_board = sorted(set(board_by_pad) - set(cob_by_pad))
        raise PinmapError(
            f"motherboard symbol: the pads the COB carries individually ({len(cob_by_pad)}) "
            f"and the pads the motherboard symbol aliases ({len(board_by_pad)}) differ; "
            f"only in the COB netlist: {only_cob[:8]}; only in the symbol: {only_board[:8]}"
        )
    mirror = {board_by_pad[pad] + cob_by_pad[pad] for pad in cob_by_pad}
    if len(mirror) != 1:
        raise PinmapError(
            "motherboard symbol: over the individually carried pads the board pin is "
            "not a fixed mirror of the COB pin"
        )
    mirror = mirror.pop()
    rest_cob = set(cob.connector_pins) - set(cob_by_pad.values())
    rest_board = set(mb_pins) - set(board_by_pad.values())
    if {mirror - pin for pin in rest_cob} != rest_board:
        raise PinmapError(
            "motherboard symbol: the ground and supply pins left on the COB connector "
            "do not map one to one onto those left on the board connector"
        )
    cob_gnd = sorted(cob.net_pins.get("GND", []))
    board_gnd = sorted(pin for pin, name in mb_pins.items() if name == "GND")
    if len(cob_gnd) != len(board_gnd):
        raise PinmapError(
            f"motherboard symbol: the COB connector has {len(cob_gnd)} GND pins and the "
            f"board connector {len(board_gnd)}"
        )

    rows = []
    for pad in sorted(ring, key=lambda pad: numbering.bond_pad[pad.instance]):
        bond_pad = numbering.bond_pad[pad.instance]
        cob_net = cob.bond_net[bond_pad]
        entry = entries.get(pad.instance)
        net = entry["net"] if entry else ""
        kind = kind_of(pad.family)
        if net:
            where = f"{table.path}:{entry['line']}"
            if kind == "ground" and net.upper() not in GROUND_NETS:
                raise PinmapError(
                    f"{where}: shared ground bond pad {bond_pad} ({pad.instance}) carries "
                    f"a signal: pad table net {net}"
                )
            if kind in SUPPLY_KIND.values() and net.upper() not in SUPPLY_NETS:
                raise PinmapError(
                    f"{where}: supply bond pad {bond_pad} ({pad.instance}) carries a "
                    f"signal: pad table net {net}"
                )
        shared = cob_net == "GND"
        direction = (
            entry["direction"]
            if entry and entry.get("direction")
            else FAMILY_DIRECTION[pad.family]
        )
        if entry and entry.get("voltage_class"):
            voltage_class = normalize_class(entry["voltage_class"], where)
            class_source = "pad_table"
        else:
            voltage_class = FAMILY_CLASS[pad.family]
            class_source = "template"
        flags = []
        if shared:
            flags.append("shared_ground")
        if voltage_class in CLASS_FLAGS:
            flags.append(CLASS_FLAGS[voltage_class])
        rows.append(
            {
                "die_pad": f"{pad.side} {pad.order}",
                "side": pad.side,
                "order": pad.order,
                "template_instance": pad.instance,
                "template_type": type_of(pad.family),
                "bond_pad": bond_pad,
                "cob_net": cob_net,
                "cob_mezzanine_pin": "" if shared else pad_pins[bond_pad][0],
                "board_mezzanine_pin": "" if shared else mirror - pad_pins[bond_pad][0],
                "net": net,
                "owner": entry["owner"] if entry else "",
                "direction": direction,
                "voltage_class": voltage_class,
                "class_source": class_source,
                "flags": ";".join(flags),
                "note": entry.get("note", "") if entry else "",
            }
        )
    check_nets_covered(table.rows, rows)

    shared_rows = [row for row in rows if row["cob_net"] == "GND"]
    shared_list = ", ".join(str(row["bond_pad"]) for row in shared_rows)
    from_table = sum(1 for row in rows if row["class_source"] == "pad_table")
    if from_table == len(rows):
        class_source = "pad_table"
        class_note = "voltage_class: from the pad table"
    elif from_table == 0:
        class_source = "template"
        empty = (
            "the pad table has no voltage_class column"
            if not table.has_class
            else "every voltage_class cell is empty"
        )
        class_note = f"voltage_class: derived from the template pad families ({empty})"
    else:
        class_source = "mixed"
        class_note = (
            f"voltage_class: {from_table} from the pad table, {len(rows) - from_table} "
            "derived from the template pad families (pad table rows missing or "
            "voltage_class cells empty)"
        )
    per_side = ", ".join(
        f"{side} {sum(1 for pad in ring if pad.side == side)}"
        for _key, side, _sign in RING_WALK
    )
    mirror_note = (
        f"board_mezzanine_pin = {mirror} - cob_mezzanine_pin: the mating connector on the "
        "board numbers its pins the other way round"
    )
    ring_note = (
        f"{len(cob.bond_net)} bond pads, {len(cob.connector_pins)} mezzanine pins; "
        f"{len(shared_rows)} ground bond pads ({shared_list}) share GND and have no "
        "mezzanine pin of their own; none carries a signal"
    )
    notes = [
        "Generated by scripts/board_pinmap.py --write; do not edit by hand.",
        f"pad table: sha256 {table.sha256}, {len(table.rows)} rows",
        f"template ring: {SLOT_FILE} from {TEMPLATE_REPO} {TEMPLATE_COMMIT}",
        f"COB bond map: {UPSTREAM_REPO} {UPSTREAM_COMMIT}",
        f"ring numbering: {numbering.description}",
        mirror_note,
        ring_note,
        class_note,
    ]
    board_map_line = (
        f"board pin map: {len(cob.bond_net)} bond pads on the COB ring, "
        f"{len(cob.connector_pins)} mezzanine pins"
    )
    carried_line = (
        f"individually carried: {len(rows) - len(shared_rows)} bond pads, each on one "
        "COB pin and one board pin"
    )
    shared_line = (
        f"shared grounds: {len(shared_rows)} bond pads share GND and have no mezzanine "
        f"pin of their own: {shared_list}"
    )
    shared_detail = [
        f"  {row['bond_pad']} {row['template_instance']} {row['net'] or 'unassigned'} "
        f"({row['die_pad']})"
        for row in shared_rows
    ]
    gnd_line = (
        f"  GND pins: COB connector {', '.join(map(str, cob_gnd))}; board connector "
        f"{', '.join(map(str, board_gnd))}"
    )
    signal_line = (
        "  none carries a signal: every shared pad is a template ground pad with a "
        "ground or unassigned net"
    )
    report = "\n".join(
        [
            f"pad table: {table.path} ({len(table.rows)} rows)",
            f"template ring: {len(ring)} pad positions ({per_side}) from {SLOT_FILE}",
            f"ring numbering: {numbering.description}",
            board_map_line,
            carried_line,
            shared_line,
            *shared_detail,
            gnd_line,
            signal_line,
            class_note,
        ]
    )
    return Pinmap(rows, notes, report, class_source)


def compose(slot_text, netlist_text, sch_text, table):
    """Build the pin map from the texts of the three sources and a pad table."""
    ring = template_ring(slot_text)
    cob = cob_bond_map(netlist_text)
    numbering = ring_numbering(ring, cob.bond_net)
    return build_pinmap(ring, numbering, cob, motherboard_pins(sch_text), table)


def generate(pads_path, upstream_dir=None, slot_path=None):
    """Build the pin map from the vendored upstream copies, the slot file and a pad table."""
    upstream_dir = Path(upstream_dir) if upstream_dir else REPO_ROOT / UPSTREAM_DIR
    slot_path = Path(slot_path) if slot_path else REPO_ROOT / SLOT_FILE
    copies = {}
    for name, (upstream_path, expected) in UPSTREAM_FILES.items():
        local = upstream_dir / name
        if not local.is_file():
            raise PinmapError(
                f"upstream copy missing: {local}, a copy of {UPSTREAM_REPO} "
                f"{UPSTREAM_COMMIT} {upstream_path}"
            )
        found = sha256_file(local)
        if found != expected:
            raise PinmapError(
                f"sha256 mismatch: {local} is not a verbatim copy of {UPSTREAM_REPO} "
                f"{UPSTREAM_COMMIT} {upstream_path}: expected {expected}, found {found}"
            )
        copies[name] = local.read_bytes().decode("utf-8")
    if not slot_path.is_file():
        raise PinmapError(f"slot file missing: {slot_path}")
    return compose(
        slot_path.read_bytes().decode("utf-8"),
        copies["netlist.ipc"],
        copies["motherboards.kicad_sch"],
        read_pad_table(pads_path),
    )


def render_csv(pinmap):
    """Return the CSV text: the generation note, then the header and the rows."""
    out = io.StringIO()
    for note in pinmap.notes:
        out.write(f"# {note}\n")
    writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(pinmap.rows)
    return out.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Generate docs/board/pinmap.csv, or check that it is current."
    )
    parser.add_argument(
        "--pads",
        type=Path,
        default=REPO_ROOT / PAD_TABLE_FILE,
        help="the die's pad table",
    )
    parser.add_argument("--output", type=Path, default=REPO_ROOT / PINMAP_FILE)
    parser.add_argument("--upstream", type=Path, default=REPO_ROOT / UPSTREAM_DIR)
    parser.add_argument("--slot", type=Path, default=REPO_ROOT / SLOT_FILE)
    parser.add_argument(
        "--write", action="store_true", help="write the CSV; by default only check it"
    )
    parser.add_argument("--quiet", action="store_true", help="print errors only")
    args = parser.parse_args(argv)
    try:
        if not args.pads.is_file():
            raise PinmapError(f"pad table not found: {args.pads}; pass --pads PATH")
        pinmap = generate(args.pads, args.upstream, args.slot)
    except PinmapError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if not args.quiet:
        print(pinmap.report)
    text = render_csv(pinmap)
    if args.write:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        if not args.quiet:
            print(f"wrote {args.output}")
        return 0
    state = "missing" if not args.output.is_file() else "stale"
    if not args.output.is_file() or args.output.read_bytes().decode("utf-8") != text:
        print(
            f"{args.output} is {state}: run python3 scripts/board_pinmap.py --write",
            file=sys.stderr,
        )
        return 1
    if not args.quiet:
        print(f"{args.output} is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
