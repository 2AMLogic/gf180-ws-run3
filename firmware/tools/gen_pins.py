#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Write the firmware pin header from the board pin map and the controller assignment.

The firmware holds no controller pin numbers of its own. For every line the
controller drives or reads, this script takes the die side from
``docs/board/pinmap.csv`` (net, board mezzanine pin, voltage class) and the
controller side from the tables ``scripts/board_schematic.py`` draws the
schematic from (the STM32G431RBT6 LQFP-64 pin of each net, the monitor dividers,
the shunt), checks that the two agree and writes
``firmware/src/generated/board_pins.h``.

Usage, from the repository root::

    python3 firmware/tools/gen_pins.py --write
    python3 firmware/tools/gen_pins.py

The first form (re)writes the header; the second only checks that the committed
header is current and fails when the pin map or the board changed without a
regeneration.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import re
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PINMAP_FILE = REPO_ROOT / "docs" / "board" / "pinmap.csv"
SCHEMATIC_SCRIPT = REPO_ROOT / "scripts" / "board_schematic.py"
HEADER_FILE = REPO_ROOT / "firmware" / "src" / "generated" / "board_pins.h"

OUT, IN, ADC, I2C = "out", "in", "adc", "i2c"
KIND_NAMES = {OUT: "Out", IN: "In", ADC: "Adc", I2C: "I2c"}
DIRECTIONS = {OUT: "out", IN: "in"}

MCU_PACKAGE_PIN_MIN, MCU_PACKAGE_PIN_MAX = 1, 64
DIGITAL_CLASS = "digital"
GUARDED_BUS_NETS = ("F1", "F2", "F3", "F4", "S1", "S2", "S3", "S4", "GUARD")
MULTIPLIERS = {"": 1, "k": 10**3, "M": 10**6, "G": 10**9}


@dataclass(frozen=True)
class Signal:
    """One controller line. ``name`` is the board net; ``die_side`` says the
    pin map must carry that net on a mezzanine pin."""

    name: str
    kind: str
    die_side: bool = False


SIGNALS = (
    Signal("CLK", OUT, True),
    Signal("RST_N", OUT, True),
    Signal("SPI_SCLK", OUT, True),
    Signal("SPI_MOSI", OUT, True),
    Signal("SPI_MISO", IN, True),
    Signal("CS_N_AF", OUT, True),
    Signal("CS_N_EF", OUT, True),
    Signal("CS_N_AUX", OUT, True),
    Signal("CS_N_SEL", OUT, True),
    Signal("RO_OUT", IN, True),
    Signal("READY", IN, True),
    Signal("CS_N_RF", OUT, True),
    Signal("BUSY_AF", IN, True),
    Signal("VPP_MON", ADC),
    Signal("VPROG_MON", ADC),
    Signal("PUMP_MON", ADC),
    Signal("VDIE_MON", ADC),
    Signal("DIE_PG", IN),
    Signal("LID_CLOSED_N", IN),
    Signal("VPP_EN", OUT),
    Signal("VPROG_EN", OUT),
    Signal("PUMP_SW", OUT),
    Signal("DIE_EN", OUT),
    Signal("LED_EN", OUT),
    Signal("STATUS_LED", OUT),
    Signal("LID_LED", OUT),
    Signal("CLK_LED", OUT),
    Signal("SPI_LED", OUT),
    Signal("FAULT_LED", OUT),
    Signal("SDA0", I2C),
    Signal("SCL0", I2C),
)

DIVIDERS = {
    "VPP_MON": ("R_VPP_DIV_TOP", "R_VPP_DIV_BOTTOM"),
    "VPROG_MON": ("R_VPROG_DIV_TOP", "R_VPROG_DIV_BOTTOM"),
    "PUMP_MON": ("R_PUMP_DIV_TOP", "R_PUMP_DIV_BOTTOM"),
    "VDIE_MON": ("R_VDIE_DIV_TOP", "R_VDIE_DIV_BOTTOM"),
}
SHUNT_RESISTOR = "R_SHUNT"
NET_TABLES = (
    "PROGRAM_MONITORS",
    "SWITCH_OUTPUTS",
    "SUPPLY_INPUTS",
    "I2C_NETS",
    "ENCLOSURE_INPUTS",
    "LED_OUTPUTS",
)


class PinError(Exception):
    pass


@dataclass(frozen=True)
class Resolved:
    signal: Signal
    pin: int
    pin_name: str
    mezzanine_pin: int


def load_schematic(path: Path):
    """Import the schematic generator, whose tables hold the controller assignment."""
    if not path.is_file():
        raise PinError(f"board schematic generator not found: {path}")
    spec = importlib.util.spec_from_file_location("board_schematic", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("board_schematic", module)
    spec.loader.exec_module(module)
    return module


def read_pin_map(path: Path) -> list[dict[str, str]]:
    """The rows of a written pin map that carry a net."""
    if not path.is_file():
        raise PinError(f"pin map not found: {path}")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(line for line in handle if not line.startswith("#")))
    for column in ("net", "board_mezzanine_pin", "voltage_class"):
        if not rows or column not in rows[0]:
            raise PinError(f"{path}: no {column!r} column")
    return [row for row in rows if row["net"].strip()]


def ohms(text: str, what: str) -> Decimal:
    """A resistor value as the schematic writes it: ``1.6M``, ``240k``, ``10k`` or ``0R082``."""
    try:
        if "R" in text:
            whole, _, fraction = text.partition("R")
            value, suffix = Decimal(f"{whole}.{fraction}"), ""
        else:
            match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([kMG]?)", text)
            if match is None:
                raise InvalidOperation
            value, suffix = Decimal(match.group(1)), match.group(2)
        result = value * MULTIPLIERS[suffix]
    except (InvalidOperation, KeyError):
        raise PinError(f"board: {what} is not a resistor value: {text!r}") from None
    if result <= 0:
        raise PinError(f"board: {what} is not positive: {text!r}")
    return result


def whole_ohms(text: str, what: str) -> int:
    value = ohms(text, what)
    if value != value.to_integral_value():
        raise PinError(f"board: {what} is not a whole number of ohms: {text!r}")
    return int(value)


def controller_nets(schematic) -> dict[str, tuple[str, str | None]]:
    """Every board net on a controller pin: the Teensy pin, and the direction
    where the board states one."""
    nets: dict[str, tuple[str, str | None]] = {}
    for net, direction, pin in schematic.CONTROL_LINES:
        nets[net] = (pin, direction)
    for table in NET_TABLES:
        for net, pin in getattr(schematic, table):
            if net in nets:
                raise PinError(f"board: net {net} is on two controller tables")
            nets[net] = (pin, None)
    return nets


def resolve(signals, rows, schematic) -> list[Resolved]:
    """Match every signal to its STM32G431RBT6 LQFP-64 pin and, on the die side, its pin map row."""
    nets = controller_nets(schematic)
    pin_to_pad: dict[str, str] = dict(getattr(schematic, "STM32_PIN_TO_PAD", {}))
    dedicated: dict[str, str] = dict(getattr(schematic, "STM32_DEDICATED_NETS", {}))
    if not pin_to_pad:
        raise PinError("board: schematic defines no STM32_PIN_TO_PAD table")
    for net in nets:
        if net in GUARDED_BUS_NETS:
            raise PinError(
                f"board: {net} is on the guarded bus and has no controller pin"
            )

    die_rows: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        die_rows.setdefault(row["net"].strip(), []).append(row)

    die_side = {signal.name for signal in signals if signal.die_side}
    control = {net for net, _direction, _pin in schematic.CONTROL_LINES}
    if die_side != control:
        raise PinError(
            "the board's control lines and the firmware's die-side signals differ: "
            f"only on the board: {', '.join(sorted(control - die_side)) or 'none'}; "
            f"only in the firmware: {', '.join(sorted(die_side - control)) or 'none'}"
        )

    owner: dict[int, str] = {}
    for ded_pin, ded_net in dedicated.items():
        if ded_pin in pin_to_pad:
            owner[int(pin_to_pad[ded_pin])] = ded_net

    resolved: list[Resolved] = []
    for signal in signals:
        if signal.name not in nets:
            raise PinError(f"board: no controller pin for {signal.name}")
        pin_text, direction = nets[signal.name]
        if not isinstance(pin_text, str) or pin_text not in pin_to_pad:
            raise PinError(
                f"board: {signal.name}: {pin_text!r} is not an STM32G431RBT6 GPIO pin"
            )
        pad_str = pin_to_pad[pin_text]
        if (
            not pad_str.isdigit()
            or not MCU_PACKAGE_PIN_MIN <= int(pad_str) <= MCU_PACKAGE_PIN_MAX
        ):
            raise PinError(
                f"board: {signal.name}: LQFP-64 package pin {pad_str!r} out of range"
            )
        pin = int(pad_str)
        if direction is not None and direction != DIRECTIONS.get(signal.kind):
            raise PinError(
                f"board: {signal.name} is an {direction} on the board and {signal.kind} in the firmware"
            )
        if pin in owner:
            raise PinError(
                f"board: {signal.name} and {owner[pin]} share STM32G431RBT6 pin {pin_text} (pad {pin})"
            )
        owner[pin] = signal.name

        mezzanine = 0
        if signal.die_side:
            matches = die_rows.get(signal.name, [])
            if len(matches) != 1:
                raise PinError(
                    f"pin map: net {signal.name} is on {len(matches)} rows, expected one"
                )
            row = matches[0]
            voltage_class = row["voltage_class"].strip()
            if voltage_class != DIGITAL_CLASS:
                raise PinError(
                    f"pin map: {signal.name} is a {voltage_class} pad; a control line needs a digital pad"
                )
            mezz_text = row["board_mezzanine_pin"].strip()
            if not mezz_text.isdigit() or int(mezz_text) == 0:
                raise PinError(
                    f"pin map: net {signal.name} is not on a board mezzanine pin"
                )
            mezzanine = int(mezz_text)
        resolved.append(Resolved(signal, pin, pin_text, mezzanine))
    return resolved


def dividers(schematic) -> dict[str, tuple[int, int]]:
    """Each monitor's divider as (top + bottom, bottom) in ohms: net = pin * num / den."""
    result = {}
    for name, (top_attr, bottom_attr) in DIVIDERS.items():
        top = whole_ohms(getattr(schematic, top_attr), top_attr)
        bottom = whole_ohms(getattr(schematic, bottom_attr), bottom_attr)
        result[name] = (top + bottom, bottom)
    return result


def shunt_milliohms(schematic) -> int:
    value = ohms(getattr(schematic, SHUNT_RESISTOR), SHUNT_RESISTOR) * 1000
    if value != value.to_integral_value():
        raise PinError(f"board: {SHUNT_RESISTOR} is not a whole number of milliohms")
    return int(value)


def render(
    resolved: list[Resolved],
    divs: dict[str, tuple[int, int]],
    shunt: int,
    pinmap_sha: str,
) -> str:
    names = [item.signal.name for item in resolved]
    out = [
        "// SPDX-License-Identifier: Apache-2.0",
        "//",
        "// Generated by firmware/tools/gen_pins.py from docs/board/pinmap.csv and the",
        "// controller assignment in scripts/board_schematic.py; do not edit by hand.",
        f"// pin map: sha256 {pinmap_sha}",
        "",
        "#pragma once",
        "",
        "#include <stdint.h>",
        "",
        "namespace ws {",
        "",
        "enum class Sig : uint8_t {",
    ]
    out.extend(f"    {name}," for name in names)
    out.extend(("    SigCount,", "};", ""))
    out.append("enum class SigKind : uint8_t { Out = 0, In = 1, Adc = 2, I2c = 3 };")
    for title, cells in (
        (
            "inline constexpr const char *const WS_SIG_NAMES[]",
            (f'"{n}"' for n in names),
        ),
        (
            "inline constexpr SigKind WS_SIG_KINDS[]",
            (f"SigKind::{KIND_NAMES[item.signal.kind]}" for item in resolved),
        ),
        ("inline constexpr int WS_PINS[]", (str(item.pin) for item in resolved)),
        (
            "inline constexpr const char *const WS_PIN_NAMES[]",
            (f'"{item.pin_name}"' for item in resolved),
        ),
        (
            "inline constexpr int WS_MEZZ_PINS[]",
            (str(item.mezzanine_pin) for item in resolved),
        ),
    ):
        out.extend(("", title + " = {"))
        out.extend(f"    {cell}," for cell in cells)
        out.append("};")
    out.append("")
    for name, (num, den) in divs.items():
        out.append(f"inline constexpr int32_t WS_DIV_{name}_NUM = {num};")
        out.append(f"inline constexpr int32_t WS_DIV_{name}_DEN = {den};")
    out.extend(
        (
            f"inline constexpr int32_t WS_SHUNT_MILLIOHMS = {shunt};",
            "",
            "}",
            "",
        )
    )
    return "\n".join(out)


def build(pinmap: Path, schematic_path: Path, signals=SIGNALS) -> str:
    schematic = load_schematic(schematic_path)
    resolved = resolve(signals, read_pin_map(pinmap), schematic)
    sha = hashlib.sha256(pinmap.read_bytes()).hexdigest()
    return render(resolved, dividers(schematic), shunt_milliohms(schematic), sha)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the firmware pin header, or check it is current."
    )
    parser.add_argument(
        "--write", action="store_true", help="write the header; by default only check"
    )
    parser.add_argument(
        "--pinmap", type=Path, default=PINMAP_FILE, help="the board pin map CSV"
    )
    parser.add_argument(
        "--schematic",
        type=Path,
        default=SCHEMATIC_SCRIPT,
        help="the schematic generator",
    )
    parser.add_argument(
        "--out", type=Path, default=HEADER_FILE, help="the header to write or check"
    )
    args = parser.parse_args(argv)
    try:
        text = build(args.pinmap, args.schematic)
    except (PinError, OSError) as error:
        print(f"gen_pins.py: error: {error}", file=sys.stderr)
        return 1
    if args.write:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"gen_pins.py: wrote {args.out}")
        return 0
    if not args.out.is_file():
        print(f"gen_pins.py: {args.out} is missing; run with --write", file=sys.stderr)
        return 1
    if args.out.read_text(encoding="utf-8") != text:
        print(f"gen_pins.py: {args.out} is stale; run with --write", file=sys.stderr)
        return 1
    print(f"gen_pins.py: {args.out} is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
