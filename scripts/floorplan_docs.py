#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render docs/pad-table.md and docs/floorplan.md from the floorplan tables.

``docs/pad-table.md`` and ``docs/floorplan.md`` are generated and never edited
by hand. They are the two documents the block repositories read, rendered from
three tables this repository owns:

``floorplan/pads.csv``
    The pad table: one row per template pad position, with its owner, net and
    electrical class (``voltage_class``).

``floorplan/regions.csv``
    The core regions: one rectangle per block, in µm with the origin at the
    core's lower-left corner, with the block's priority in ``floorplan/
    blocks.csv``. A rectangle that is no block's (shared infrastructure, or
    the reserve, which stays unassigned) has an empty ``block``; its note
    says what it is for. Together the rectangles cover the core.

``floorplan/blocks.csv``
    The blocks in priority order, each with what it measures.

``librelane/slots/slot_1x1.yaml``
    The template's pad ring and core area, which the tables are checked against.

The script fails, writing nothing, if a table contradicts the template ring or
the core, so a wrong document cannot be generated: CI runs the same checks.

Usage, from the repository root::

    python3 scripts/floorplan_docs.py --write
    python3 scripts/floorplan_docs.py

The first form regenerates both documents; the second only checks that they
are current.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import board_pinmap  # noqa: E402

SLOT_FILE = board_pinmap.SLOT_FILE
PADS_FILE = "floorplan/pads.csv"
REGIONS_FILE = "floorplan/regions.csv"
BLOCKS_FILE = "floorplan/blocks.csv"
PAD_TABLE_DOC = "docs/pad-table.md"
FLOORPLAN_DOC = "docs/floorplan.md"

# The electrical class of a pad: ``board_pinmap.VOLTAGE_CLASSES`` names the six
# that ``floorplan/pads.csv`` ``voltage_class`` may hold and
# ``docs/board/pinmap.csv`` repeats; here each has its meaning.
CLASS_MEANINGS = {
    "digital": "logic-level signal within the I/O supply",
    "analog": "bias or monitor node within the I/O supply rating",
    "high_voltage": "above the template pad's 5.5 V rating: a bare high-voltage bond pad at the template position",
    "low_current_sense": "guarded force or sense line of the shared measurement bus",
    "supply": "power, fixed by the template",
    "ground": "ground, fixed by the template",
}
CLASSES = {name: CLASS_MEANINGS[name] for name in board_pinmap.VOLTAGE_CLASSES}
SUPPLY_CLASS = {"dvdd_pads": "supply", "vdd_pads": "supply", "dvss_pads": "ground", "vss_pads": "ground"}
SUPPLY_NET = {"dvdd_pads": "DVDD", "vdd_pads": "VDD", "dvss_pads": "DVSS", "vss_pads": "VSS"}
FIXED_NOTE = "fixed by the template"
SPARE_OWNER = "spare"
PLACEMENTS = {"planned": "placed", "if-room": "only if room remains", "reserved": "unassigned"}
RESERVED = "reserved"
STATUSES = ("provisional", "final")
SIDES = ("south", "east", "north", "west")
BLOCK_REQUEST = (
    ("Macro outline", "Width and height of the delivered macro (GDS and LEF) in µm, and the sides its pins leave on"),
    ("Pad needs", "Count and type of pads: digital, analog, high voltage or guarded, each with its net name and direction"),
    ("Supply domains", "Every supply and ground the block needs, with its voltage and typical current"),
)


class FloorplanError(Exception):
    """A floorplan table could not be read, or one of its checks failed."""


def read_table(path):
    """Read a CSV table with a unique, non-empty header; rows as stripped strings."""
    path = Path(path)
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except OSError as error:
        raise FloorplanError(f"{path}: cannot be read: {error}") from error
    reader = csv.reader(text.splitlines())
    header = next(reader, None)
    if not header:
        raise FloorplanError(f"{path}: the table is empty")
    header = [name.strip().lower() for name in header]
    if len(set(header)) != len(header) or any(not name for name in header):
        raise FloorplanError(f"{path}: a column is unnamed or named twice")
    rows = []
    for line, values in enumerate(reader, 2):
        if not any(value.strip() for value in values):
            continue
        if len(values) != len(header):
            raise FloorplanError(f"{path}:{line}: {len(values)} fields, the header has {len(header)}")
        rows.append({"line": line, **{name: value.strip() for name, value in zip(header, values)}})
    if not rows:
        raise FloorplanError(f"{path}: no rows")
    return header, rows


def rect(slot_text, key):
    """The slot's ``KEY`` rectangle, ``KEY: [x0, y0, x1, y1]``, in µm."""
    match = re.search(
        rf"^{key}:\s*\[\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]",
        slot_text,
        re.MULTILINE,
    )
    if not match:
        raise FloorplanError(f"{SLOT_FILE}: no `{key}: [x0, y0, x1, y1]`")
    x0, y0, x1, y1 = (float(value) for value in match.groups())
    if x1 <= x0 or y1 <= y0:
        raise FloorplanError(f"{SLOT_FILE}: {key} is empty")
    return x0, y0, x1, y1


def check_pads(table, ring):
    """Fail unless the pad table is one consistent row per template pad position."""
    by_instance = {pad.instance: pad for pad in ring}
    seen = set()
    for row in table.rows:
        pad = by_instance.get(row["instance"])
        where = f"{table.path}:{row['line']}"
        if pad is None:
            raise FloorplanError(f"{where}: unknown template pad instance {row['instance']!r}")
        if row["instance"] in seen:
            raise FloorplanError(f"{where}: duplicate template pad instance {row['instance']!r}")
        seen.add(row["instance"])
        if not row["owner"]:
            raise FloorplanError(f"{where}: {pad.instance} has no owner")
        voltage = row.get("voltage_class", "")
        if voltage not in CLASSES:
            raise FloorplanError(f"{where}: voltage_class {voltage!r} is not one of {sorted(CLASSES)}")
        if pad.family in SUPPLY_CLASS:
            expected = SUPPLY_NET[pad.family]
            if row["owner"] != "template" or row["net"] != expected or row.get("note") != FIXED_NOTE:
                raise FloorplanError(
                    f"{where}: {pad.instance} is a template power pad and stays fixed: owner "
                    f'"template", net {expected}, note "{FIXED_NOTE}"'
                )
            if voltage != SUPPLY_CLASS[pad.family]:
                raise FloorplanError(f"{where}: {pad.instance} is {SUPPLY_CLASS[pad.family]}")
        elif row["owner"] == "template":
            raise FloorplanError(f"{where}: {pad.instance} is a signal pad and cannot be owned by the template")
        elif (row["owner"] == SPARE_OWNER) != (row["net"] == ""):
            raise FloorplanError(f"{where}: only a spare pad has no net, and a spare pad has none")
    missing = sorted(set(by_instance) - seen)
    if missing:
        raise FloorplanError(f"{table.path}: no row for template pad(s) {', '.join(missing)}")


def check_blocks(header, rows):
    """Fail unless every block has a priority and says what it measures."""
    for column in ("block", "priority", "measures"):
        if column not in header:
            raise FloorplanError(f"{BLOCKS_FILE}: no {column} column")
    blocks = []
    for row in rows:
        where = f"{BLOCKS_FILE}:{row['line']}"
        if not row["block"] or not row["measures"]:
            raise FloorplanError(f"{where}: every block needs a name and what it measures")
        if not row["priority"].isdigit() or int(row["priority"]) < 1:
            raise FloorplanError(f"{where}: priority {row['priority']!r} is not a positive whole number")
        blocks.append({"block": row["block"], "priority": int(row["priority"]), "measures": row["measures"]})
    names = [block["block"] for block in blocks]
    if len(set(names)) != len(names):
        raise FloorplanError(f"{BLOCKS_FILE}: a block is listed twice")
    priorities = [block["priority"] for block in blocks]
    if priorities != sorted(priorities):
        raise FloorplanError(f"{BLOCKS_FILE}: rows are not in priority order")
    return blocks


def check_regions(header, rows, blocks, core):
    """Fail unless the regions lie in the core, do not overlap, cover it and
    name a block or no block."""
    for column in ("region", "block", "x0", "y0", "x1", "y1", "placement", "status"):
        if column not in header:
            raise FloorplanError(f"{REGIONS_FILE}: no {column} column")
    known = {block["block"]: block for block in blocks}
    cx0, cy0, cx1, cy1 = core
    # Region coordinates have their origin at the core's lower-left corner.
    core_width, core_height = cx1 - cx0, cy1 - cy0
    regions = []
    names = []
    for row in rows:
        where = f"{REGIONS_FILE}:{row['line']}"
        name = row["region"]
        if not name or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
            raise FloorplanError(f"{where}: region name {name!r} must be lower-case letters, digits and hyphens")
        names.append(name)
        if row["block"] and row["block"] not in known:
            raise FloorplanError(f"{where}: block {row['block']!r} is not in {BLOCKS_FILE}")
        if not row["block"] and not row.get("note"):
            raise FloorplanError(f"{where}: a region with no block needs a note saying what it is for")
        if row["placement"] not in PLACEMENTS or row["status"] not in STATUSES:
            raise FloorplanError(
                f"{where}: placement {row['placement']!r} and status {row['status']!r} must be one of "
                f"{sorted(PLACEMENTS)} and {STATUSES}"
            )
        try:
            x0, y0, x1, y1 = (int(row[axis]) for axis in ("x0", "y0", "x1", "y1"))
        except ValueError:
            raise FloorplanError(f"{where}: x0, y0, x1 and y1 must be whole µm") from None
        if x1 <= x0 or y1 <= y0:
            raise FloorplanError(f"{where}: the rectangle is empty")
        if x0 < 0 or y0 < 0 or x1 > core_width or y1 > core_height:
            raise FloorplanError(
                f"{where}: {name} spans x {x0}–{x1}, y {y0}–{y1}, outside the core of "
                f"{core_width:g} × {core_height:g} µm"
            )
        regions.append(
            {
                "region": name,
                "block": row["block"] or None,
                "priority": known[row["block"]]["priority"] if row["block"] else None,
                "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                "width": x1 - x0, "height": y1 - y0,
                "area_mm2": (x1 - x0) * (y1 - y0) / 1e6,
                "placement": row["placement"],
                "status": row["status"],
                "note": row.get("note", ""),
            }
        )
    if len(set(names)) != len(names):
        raise FloorplanError(f"{REGIONS_FILE}: a region is listed twice")
    for index, first in enumerate(regions):
        for second in regions[index + 1 :]:
            if (
                first["x0"] < second["x1"] and second["x0"] < first["x1"]
                and first["y0"] < second["y1"] and second["y0"] < first["y1"]
            ):
                raise FloorplanError(
                    f"{REGIONS_FILE}: regions {first['region']} and {second['region']} overlap"
                )
    core_area = core_width * core_height
    covered = sum(region["width"] * region["height"] for region in regions)
    if covered != core_area:
        raise FloorplanError(
            f"{REGIONS_FILE}: the regions cover {covered / 1e6:.2f} of the core's "
            f"{core_area / 1e6:.2f} mm², leaving {(core_area - covered) / 1e6:.2f} mm² in no "
            "region: give it to a region or to the reserve"
        )
    return regions


def row_of(block, region_of):
    """The region cell of a block's row: its first region, or none yet."""
    region = region_of.get(block["block"])
    return f"`{region['region']}`" if region else "none yet"


def render_pad_table(table, ring, blocks, regions):
    rows = sorted(table.rows, key=lambda row: (SIDES.index(row["side"]), row["order"]))
    class_count = {}
    owner_count = {}
    for row in rows:
        class_count[row["voltage_class"]] = class_count.get(row["voltage_class"], 0) + 1
        owner_count[row["owner"]] = owner_count.get(row["owner"], 0) + 1
    fixed = sum(1 for pad in ring if pad.family in SUPPLY_CLASS)
    signal = len(ring) - fixed
    spares = owner_count.get(SPARE_OWNER, 0)

    def pads_of(block):
        return sum(count for owner, count in owner_count.items() if block in owner and owner != SPARE_OWNER)

    region_of = {region["block"]: region for region in regions}
    lines = [
        "# Pad table",
        "",
        f"Generated by `scripts/floorplan_docs.py` from `{PADS_FILE}`; do not edit by hand.",
        "",
        f"The template's `1x1` slot has {len(ring)} pad positions: {fixed} power and ground pads, "
        f"fixed by the template, and {signal} signal positions. Every position has one owner. "
        f"{signal - spares} signal positions are assigned and {spares} are spare.",
        "Changing the pad count, a power or ground pad, or a pad's position means changing the "
        "template, which this repository does not do; a signal pad may be retyped.",
        "",
        "## What each block repository supplies",
        "",
        "Before its block is placed, each block repository gives this repository three things. "
        "A block's rows in the pad table are its current pad request.",
        "",
        "| Input | Content |",
        "|---|---|",
        *(f"| {name} | {content} |" for name, content in BLOCK_REQUEST),
        "",
        "| Priority | Block | What it measures | Pads assigned | Region |",
        "|---|---|---|---|---|",
    ]
    for block in blocks:
        lines.append(
            f"| {block['priority']} | `{block['block']}` | {block['measures']} | "
            f"{pads_of(block['block'])} | {row_of(block, region_of)} |"
        )
    lines += [
        "",
        "## Pad classes",
        "",
        "`voltage_class` is the electrical class of the pad on this die. It is `digital`, "
        "`analog`, `high_voltage` or `guarded` for a signal pad (the table writes `low_current_sense` "
        "for guarded), and `supply` or `ground` for a power pad.",
        "",
        "| Class | Meaning | Pads |",
        "|---|---|---|",
        *(f"| `{name}` | {meaning} | {class_count.get(name, 0)} |" for name, meaning in CLASSES.items()),
        "",
        "## Pad budget by owner",
        "",
        "| Owner | Pads |",
        "|---|---|",
        *(f"| `{owner}` | {count} |" for owner, count in sorted(owner_count.items(), key=lambda item: (-item[1], item[0]))),
        "",
        "## The pad table",
        "",
        "Positions run along each side as the template's slot file lists them: south and north "
        "left to right, east and west bottom to top. A power or ground pad is marked fixed.",
        "",
        "| Position | Template instance | Template type | Class | Owner | Net | Note |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        fixed_row = row["owner"] == "template"
        owner = f"{row['owner']} (fixed)" if fixed_row else f"`{row['owner']}`"
        note = row.get("note", "")
        lines.append(
            f"| {row['side']} {row['order']} | `{row['instance']}` | {row['template_type']} | "
            f"`{row['voltage_class']}` | {owner} | {row['net'] or '—'} | {note or ''} |"
        )
    return "\n".join(lines) + "\n"


def region_order(region):
    """Sort key: blocks by priority, then shared sites, then the reserve."""
    return (
        region["priority"] is None,
        region["priority"] or 0,
        region["placement"] == RESERVED,
        region["region"],
    )


def render_floorplan(core, die, blocks, regions):
    cx0, cy0, cx1, cy1 = core
    width, height = cx1 - cx0, cy1 - cy0
    die_width, die_height = die[2] - die[0], die[3] - die[1]
    ordered = sorted(regions, key=region_order)
    core_mm2 = width * height / 1e6
    assigned = sum(r["area_mm2"] for r in regions if r["placement"] != RESERVED)
    held = sum(r["area_mm2"] for r in regions if r["placement"] == RESERVED)
    provisional = sorted({region["region"] for region in regions if region["status"] == "provisional"})
    region_of = {}
    for region in ordered:
        if region["block"]:
            region_of.setdefault(region["block"], region)
    table = []
    for region in ordered:
        block = f"`{region['block']}`" if region["block"] else "—"
        priority = region["priority"] if region["priority"] is not None else "—"
        table.append(
            f"| `{region['region']}` | {block} | {priority} | {region['x0']}–{region['x1']} | "
            f"{region['y0']}–{region['y1']} | {region['width']} × {region['height']} | "
            f"{region['area_mm2']:.2f} | {PLACEMENTS[region['placement']]} | {region['status']} | "
            f"{region['note']} |"
        )
    lines = [
        "# Floorplan",
        "",
        f"Generated by `scripts/floorplan_docs.py` from `{BLOCKS_FILE}` and `{REGIONS_FILE}`; do not edit by hand.",
        "",
        "## Die and core",
        "",
        f"The template's `1x1` slot: die {die_width:g} × {die_height:g} µm. `CORE_AREA` in "
        f"`{SLOT_FILE}` is [{cx0:g}, {cy0:g}, {cx1:g}, {cy1:g}] µm, a core of {width:g} × "
        f"{height:g} µm. Region coordinates are µm with the origin at the core's lower-left corner.",
        "",
        "## Priority order",
        "",
        "Space and pads are given out in this order. A lower-priority block is cut before a "
        "higher-priority one is reduced.",
        "",
        "| Priority | Block | What it measures | Region |",
        "|---|---|---|---|",
        *(
            f"| {block['priority']} | `{block['block']}` | {block['measures']} | "
            f"{row_of(block, region_of)} |"
            for block in blocks
        ),
        "",
        "## Core regions",
        "",
    ]
    if provisional:
        lines += [
            "**Provisional.** The regions below are placeholders until the RF structure list "
            f"exists; {', '.join(f'`{name}`' for name in provisional)} are not final.",
            "",
        ]
    total = f"The regions tile the core without overlapping: {assigned:.2f} mm² assigned"
    if held:
        total += f" and {held:.2f} mm² in reserve ({held / core_mm2:.1%})"
    lines += [
        "A region with no block is shared infrastructure or the reserve; its note says which.",
        "",
        "| Region | Block | Priority | x (µm) | y (µm) | Size (µm) | Area (mm²) | Placed | Status | Note |",
        "|---|---|---|---|---|---|---|---|---|---|",
        *table,
        "",
        total + ".",
        "",
        "## What each block repository supplies",
        "",
        "Macro outline, pad count and type, and supply domains: see the pad table, "
        "[pad-table.md](pad-table.md). The block's rows there are its pad request.",
        "",
    ]
    return "\n".join(lines)


def generate():
    slot_path = REPO_ROOT / SLOT_FILE
    if not slot_path.is_file():
        raise FloorplanError(f"slot file missing: {slot_path}")
    slot_text = slot_path.read_bytes().decode("utf-8")
    pads_path = REPO_ROOT / PADS_FILE
    if not pads_path.is_file():
        raise FloorplanError(f"pad table not found: {pads_path}")
    table = board_pinmap.read_pad_table(pads_path)
    blocks_header, blocks_rows = read_table(REPO_ROOT / BLOCKS_FILE)
    regions_header, regions_rows = read_table(REPO_ROOT / REGIONS_FILE)
    core = rect(slot_text, "CORE_AREA")
    die = rect(slot_text, "DIE_AREA")
    ring = board_pinmap.template_ring(slot_text)
    check_pads(table, ring)
    blocks = check_blocks(blocks_header, blocks_rows)
    regions = check_regions(regions_header, regions_rows, blocks, core)
    return {
        PAD_TABLE_DOC: render_pad_table(table, ring, blocks, regions),
        FLOORPLAN_DOC: render_floorplan(core, die, blocks, regions),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Generate docs/pad-table.md and docs/floorplan.md, or check that they are current."
    )
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "docs", help="the directory both documents are written to")
    parser.add_argument("--write", action="store_true", help="write the documents; by default only check them")
    parser.add_argument("--quiet", action="store_true", help="print errors only")
    args = parser.parse_args(argv)
    try:
        docs = generate()
    except (FloorplanError, board_pinmap.PinmapError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    stale = []
    for name, text in docs.items():
        path = args.output / Path(name).name
        if not args.quiet:
            print(f"{name}: {len(text.splitlines())} lines")
        if args.write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        elif not path.is_file() or path.read_bytes().decode("utf-8") != text:
            stale.append(name)
    if args.write:
        return 0
    if stale:
        print(f"stale: {', '.join(stale)}; run python3 scripts/floorplan_docs.py --write", file=sys.stderr)
        return 1
    if not args.quiet:
        print(f"{PAD_TABLE_DOC} and {FLOORPLAN_DOC} are current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
