#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate ``board/j1_riser.kicad_{pcb,dru,pro}``, a wear-saving riser for motherboard ``J1``.

The mezzanine connector is rated for 30 matings. The riser stays plugged into the
motherboard and takes the wear of every COB swap: a ``70DP`` plug on the bottom, a
``70DS`` receptacle on top, and all 70 pins straight through.

  * ``J2`` (top) copies motherboard ``J1`` exactly, so COBs and ``cal_cob`` fit unchanged.
  * ``J1`` (bottom) is the plug that mates with motherboard ``J1``: plug pin ``71 - n``
    sits under receptacle pin ``n``.
  * Each pin has one via, alternately inside and outside its pad row. ``GND``, ``DVDD`` and ``VDD``
    pins are also joined on the inner layers, and ``GUARD`` surrounds the force and sense vias.
  * Each end has a half-round notch, like an M.2 SSD. An M2 screw clamps it to a 4 mm standoff on
    motherboard hole ``H5`` or ``H6``, so the riser stays put when the top part is pulled off.
    The holes are 16 mm and 18 mm from ``J1``: a riser turned by 180 degrees does not line up.

``--fab`` also runs DRC and writes the fabrication files under ``board/fab/j1_riser/``.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cal_cob_pcb as cc  # noqa: E402
from kicad_fab_export import KicadCliRunner, export_pcb_fabrication  # noqa: E402
from pcb_common import jlcpcb_rotation  # noqa: E402

STEM = "j1_riser"
DATE = "2026-12-25"
BOARD_DIR = cc.BOARD_DIR
FAB_DIR = BOARD_DIR / "fab" / STEM

W, H = 34.0, 14.0
CX, CY = 16.0, 7.0  # connector centre; same orientation as motherboard J1
NOTCH_Y = 7.55  # notch centres lie on the two end edges
NOTCH_R = 1.55  # 1.00 mm shank radius + 0.25 axis error + 0.15 profile error + 0.15 clearance
SOCKET_FP = "Connector_Mezzanine:CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-4.0-02"
PLUG_FP = cc.PLUG_FP
FID_FP = "Fiducial:Fiducial_1mm_Mask2mm"
SOCKET_ROW, PLUG_ROW = 1.54, 1.355
VIA, DRILL, TRACK = 0.45, 0.25, 0.15
ROW_IN, ROW_OUT, ROW_FAR = 0.65, 2.35, 3.00  # via rows, distance from the connector axis
# Socket pin -> (x offset from pad, y from connector axis), in mm. Stagger the
# two programming breakouts and open passages for the supply taps on the inner layers.
BREAKOUT_VIAS = {
    # VPP (11), VPROG (19), PUMP_OUT (20) and their neighbours.
    9: (-0.12, ROW_IN), 10: (0, 2.70), 11: (0, 0.30), 12: (0, 2.70), 13: (0.12, ROW_IN),
    17: (-0.12, ROW_IN), 18: (-0.12, 2.70), 19: (0, 0.30), 20: (0, 3.40), 21: (0.22, 0.30),
    # Opposite row: leave room for the VDD and DVDD taps.
    45: (0.12, -ROW_IN), 47: (-0.12, -ROW_IN), 52: (0, -0.68),
    54: (0.12, -ROW_IN), 56: (-0.12, -ROW_IN), 60: (0, -0.68),
}
PITCH_ESCAPE_PINS = (10, 11, 12, 18, 19, 20, 21)
FIDUCIALS = (("FID1", "F.Cu", 2.0, 2.0), ("FID2", "F.Cu", 32.0, 2.0), ("FID3", "F.Cu", 2.0, 12.0),
             ("FID4", "B.Cu", 2.0, 2.0), ("FID5", "B.Cu", 32.0, 2.0), ("FID6", "B.Cu", 2.0, 12.0))


def pin_nets() -> dict[int, str]:
    """Motherboard ``J1`` pin -> net, with every spare pin kept separate."""
    cob = cc.load_cob_pin_nets()
    return {n: cob.get(71 - n, f"SPARE_P{n}") for n in range(1, 71)}


def pin_x(n: int) -> float:
    return round(-6.8 + 0.4 * ((n - 1) if n <= 35 else (70 - n)), 4)


def via_at(n: int) -> tuple[float, float]:
    """Via position. Vias alternate inside and outside the pad rows; GND is outside, DVDD and VDD inside."""
    if n in BREAKOUT_VIAS:
        dx, y = BREAKOUT_VIAS[n]
        return round(pin_x(n) + dx, 4), y
    column = (n - 1) if n <= 35 else (70 - n)
    outer = column % 2 == 1
    if n <= 35:
        return pin_x(n), ROW_OUT if outer else ROW_IN
    if n == 48:  # shifts the alternation so that 47 (DVDD) is inside and 46 (GND) outside
        return pin_x(n) + 0.2, -ROW_FAR
    if n < 48:
        outer = not outer
    return pin_x(n), -(ROW_OUT if outer else ROW_IN)


# Inner-layer copper, relative to the connector centre. None of the shapes contains a via.
GND_FRAME = ((-13.0, -6.4), (3.3, -6.4), (3.3, -3.4), (-7.4, -3.4), (-7.4, 4.25), (6.65, 4.25), (6.65, 6.4), (-13.0, 6.4))
POWER_RAIL_Y = -1.45
POWER_STRIP = ((-7.0, POWER_RAIL_Y - 0.25), (3.4, POWER_RAIL_Y - 0.25),
               (3.4, POWER_RAIL_Y + 0.25), (-7.0, POWER_RAIL_Y + 0.25))
GUARD = ((3.65, -6.4), (15.0, -6.4), (15.0, 6.4), (7.0, 6.4), (7.0, 2.8), (7.4, 2.8), (7.4, 0.25), (3.75, 0.25),
         (3.75, -0.25), (7.4, -0.25), (7.4, -2.8), (3.65, -2.8))
POWER_NET = {"In1.Cu": "VDD", "In2.Cu": "DVDD"}


def generate() -> dict[str, str]:
    nets = pin_nets()
    ids = {name: i + 1 for i, name in enumerate(sorted(set(nets.values())))}
    parts = [
        cc.PlacedPart("J2", "HC-PBB40C-70DS-0.4V-4.0-02", SOCKET_FP, CX, CY, 0, "F.Cu",
                      {str(n): net for n, net in nets.items()}, lcsc="C19089322"),
        cc.PlacedPart("J1", "HC-PBB40C-70DP-0.4V-02", PLUG_FP, CX, CY, 0, "B.Cu",
                      {str(71 - n): net for n, net in nets.items()}, lcsc="C19089236"),
        *(cc.PlacedPart(ref, "Fiducial", FID_FP, x, y, 0, side, {}) for ref, side, x, y in FIDUCIALS),
    ]
    items: list[str] = []
    pitch_escapes: list[str] = []

    def track(net: str, layer: str, x1: float, y1: float, x2: float, y2: float, width: float = TRACK) -> str:
        track_id = cc.uid(f"{STEM}:s{len(items)}")
        items.append(
            f"\t(segment (start {cc.fmt(CX + x1)} {cc.fmt(CY + y1)}) (end {cc.fmt(CX + x2)} {cc.fmt(CY + y2)}) "
            f'(width {width}) (layer "{layer}") (net {ids[net]}) (uuid "{track_id}"))'
        )
        return track_id

    def via(net: str, x: float, y: float) -> None:
        items.append(
            f"\t(via (at {cc.fmt(CX + x)} {cc.fmt(CY + y)}) (size {VIA}) (drill {DRILL}) "
            f'(layers "F.Cu" "B.Cu") (net {ids[net]}) (uuid "{cc.uid(f"{STEM}:v{len(items)}")}"))'
        )

    for n, net in nets.items():
        x, (vx, vy) = pin_x(n), via_at(n)
        side = 1 if n <= 35 else -1
        via(net, vx, vy)
        for layer, row in (("F.Cu", SOCKET_ROW), ("B.Cu", PLUG_ROW)):
            if n in PITCH_ESCAPE_PINS:
                # Leave opposite tips of adjacent pads. Only this short, pad-attached
                # neck needs the connector-pitch exception against neighbouring pads.
                direction = 1 if vy > row else -1
                neck_end = row + direction * 0.90
                pitch_escapes.append(track(net, layer, x, row + direction * 0.30, x, neck_end))
                track(net, layer, x, neck_end, vx, vy)
            elif n == 48:
                track(net, layer, x, side * row, x, side * 2.05)
                track(net, layer, x, side * 2.05, vx, side * 2.4)
                track(net, layer, vx, side * 2.4, vx, vy)
            else:
                track(net, layer, x, side * row, vx, vy)
        for layer in ("In1.Cu", "In2.Cu"):
            if net == "GND":
                track(net, layer, vx, vy, vx, 4.60 if side > 0 else -3.60, 0.2)
            elif net == POWER_NET[layer]:
                # Cross between the two spare vias for pin 17. Pin 27 joins
                # the same rail through DVDD pin 47 to clear the guard copper.
                tap_x, tap_y = vx, POWER_RAIL_Y
                if n == 17:
                    tap_x = -0.98
                elif n == 27:
                    tap_x, tap_y = via_at(47)
                track(net, layer, vx, vy, tap_x, tap_y, 0.2)
            elif net == "GUARD":
                track(net, layer, vx, vy, vx, 0.1, 0.2)

    members = " ".join(f'"{track_id}"' for track_id in pitch_escapes)
    items.append(f'\t(group "pad_necks" (uuid "{cc.uid(f"{STEM}:pad_necks")}") (members {members}))')

    zones = []
    for layer in ("In1.Cu", "In2.Cu"):
        for name, net, shape in (
            ("frame", "GND", GND_FRAME),
            ("centre", POWER_NET[layer], POWER_STRIP),
            ("guard", "GUARD", GUARD),
        ):
            pts = " ".join(f"(xy {cc.fmt(CX + x)} {cc.fmt(CY + y)})" for x, y in shape)
            zones.append(
                f'\t(zone (net {ids[net]}) (net_name "{net}") (layer "{layer}") '
                f'(uuid "{cc.uid(f"{STEM}:z:{layer}:{name}")}") (hatch edge 0.5) '
                f"(connect_pads yes (clearance 0.13)) (min_thickness 0.1) (filled_areas_thickness no) "
                f"(fill yes (thermal_gap 0.2) (thermal_bridge_width 0.2)) "
                f'(polygon (pts {pts})) (filled_polygon (layer "{layer}") (pts {pts})))'
            )

    def text(key: str, words: str, x: float, y: float, layer: str, size: float = 0.9) -> str:
        mirror = " (justify mirror)" if layer.startswith("B.") else ""
        return (
            f'\t(gr_text "{words}" (at {x} {y} 0) (layer "{layer}") (uuid "{cc.uid(f"{STEM}:t:{key}")}") '
            f"(effects (font (size {size} {size}) (thickness {round(size * 0.16, 3)})){mirror}))"
        )

    top, bottom = NOTCH_Y - NOTCH_R, NOTCH_Y + NOTCH_R
    outline = [
        ("line", (0, 0), (W, 0)), ("line", (W, 0), (W, top)),
        ("arc", (W, top), (W - NOTCH_R, NOTCH_Y), (W, bottom)),
        ("line", (W, bottom), (W, H)), ("line", (W, H), (0, H)), ("line", (0, H), (0, bottom)),
        ("arc", (0, bottom), (NOTCH_R, NOTCH_Y), (0, top)), ("line", (0, top), (0, 0)),
    ]
    graphics = []
    for i, (kind, *pts) in enumerate(outline):
        names = ("start", "mid", "end") if kind == "arc" else ("start", "end")
        where = " ".join(f"({name} {cc.fmt(x)} {cc.fmt(y)})" for name, (x, y) in zip(names, pts))
        graphics.append(
            f'\t(gr_{kind} {where} (stroke (width 0.15) (type solid)) (layer "Edge.Cuts") '
            f'(uuid "{cc.uid(f"{STEM}:edge{i}")}"))'
        )
    graphics += [
        text("title", "J1 RISER - CHIP SIDE UP", 17.0, 12.2, "F.SilkS"),
        text("sn", "SN ____    30 MATES", 17.0, 1.8, "F.SilkS"),
        text("bottom", "PLUGS INTO MOTHERBOARD J1", 17.0, 12.2, "B.SilkS"),
    ]
    cache: dict[str, str] = {}
    base = cc.generate_board_text(
        title="J1 mezzanine wear riser (70DP to 70DS, straight through)",
        date=DATE,
        rev="A",
        source="scripts/j1_riser_pcb.py",
        nets_sexp="\n".join(f'\t(net {i} "{name}")' for name, i in ids.items()),
        body="\n".join([*(cc.format_footprint(p, ids, cache) for p in parts), *graphics, *items, *zones]) + "\n",
    )
    pro = json.loads((BOARD_DIR / "board.kicad_pro").read_text(encoding="utf-8"))
    pro["meta"]["filename"] = f"{STEM}.kicad_pro"
    return {
        f"{STEM}.kicad_pcb": base,
        f"{STEM}.kicad_dru": """(version 1)

(rule "programming clearance"
    (condition "A.NetName == 'VPP' || A.NetName == 'VPROG' || A.NetName == 'PUMP_OUT'")
    (constraint clearance (min 0.50mm)))

# Fixed lands on 0.40 mm pitch: 0.23 mm wide on the plug, 0.20 mm on the socket.
(rule "fixed plug lands"
    (condition "A.Type == 'Pad' && B.Type == 'Pad' && A.memberOfFootprint('J1') && B.memberOfFootprint('J1')")
    (constraint clearance (min 0.17mm)))
(rule "fixed socket lands"
    (condition "A.Type == 'Pad' && B.Type == 'Pad' && A.memberOfFootprint('J2') && B.memberOfFootprint('J2')")
    (constraint clearance (min 0.20mm)))

# A neighbouring pad can approach only the short track leaving a land.
(rule "connector pad to escape neck"
    (condition "A.Type == 'Pad' && (A.memberOfFootprint('J1') || A.memberOfFootprint('J2')) && B.Type == 'Track' && B.memberOfGroup('pad_necks')")
    (constraint clearance (min 0.20mm)))
""",
        f"{STEM}.kicad_pro": json.dumps(pro, indent=2) + "\n",
    }


def export_fab(board_dir: Path, fab_dir: Path, quiet: bool) -> None:
    connectors = (
        ("J1", "HC-PBB40C-70DP-0.4V-02", PLUG_FP, "C19089236", "Bottom"),
        ("J2", "HC-PBB40C-70DS-0.4V-4.0-02", SOCKET_FP, "C19089322", "Top"),
    )

    def assembly(_cli: KicadCliRunner) -> None:
        def write(name: str, rows: list[list[str]]) -> None:
            with (fab_dir / name).open("w", encoding="utf-8", newline="") as f:
                csv.writer(f, lineterminator="\n").writerows(rows)

        write(f"{STEM}-jlcpcb-bom.csv", [["Comment", "Designator", "Footprint", "LCSC Part #"]]
              + [[value, ref, fp.split(":")[1], code] for ref, value, fp, code, _ in connectors])
        write(f"{STEM}-jlcpcb-cpl.csv", [["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"]]
              + [[ref, value, fp.split(":")[1], f"{CX:.4f}mm", f"{-CY:.4f}mm",
                  f"{jlcpcb_rotation(fp.split(':')[1], 0.0, code):.1f}", side]
                 for ref, value, fp, code, side in connectors])

    export_pcb_fabrication(
        KicadCliRunner(board_dir, quiet=quiet, error_type=cc.CalCobError), fab_dir, stem=STEM,
        pdf_layers="F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,F.Fab,B.Fab,Edge.Cuts",
        date=DATE, assembly_step=assembly,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or check the J1 wear riser board files.")
    parser.add_argument("--write", action="store_true", help="write the board files instead of checking them")
    parser.add_argument("--fab", action="store_true", help="with --write, run DRC and export fabrication files")
    parser.add_argument("--check", action="store_true", help="check the committed files (the default)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    try:
        files = generate()
        if args.write:
            for name, content in files.items():
                (BOARD_DIR / name).write_text(content, encoding="utf-8", newline="\n")
            if args.fab:
                export_fab(BOARD_DIR, FAB_DIR, args.quiet)
            return 0
        stale = [n for n, c in files.items()
                 if not (BOARD_DIR / n).is_file() or (BOARD_DIR / n).read_text(encoding="utf-8") != c]
    except (cc.CalCobError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if stale:
        print(f"stale or missing: {', '.join(stale)}; run python3 scripts/j1_riser_pcb.py --write", file=sys.stderr)
        return 1
    print(f"{len(files)} J1 riser files are current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
