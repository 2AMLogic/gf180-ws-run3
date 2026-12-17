#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the TOJOIN MS4345-C (60.06.050.0075) 144x57mm 5-Channel Bare-Metal BJ78 Bulkhead Plate.

Emits four deterministic mechanical fabrication files under ``board/fab/bulkhead/``
using the Python standard library only:
  * ``bulkhead-plate.dxf``: 1:1 millimeter R12 (``AC1009``, ``$INSUNITS = 4``) cut-only
    CAD profile for instant-quote laser / waterjet / CNC sheet-metal fabrication
    (SendCutSend, OSH Cut, JLCPCB CNC, Xometry), containing 18 closed cut loops
    (1 outer ``144.0 x 57.0 mm`` perimeter, 12 x ``Ø3.40 mm`` ISO 273 Medium M3 flange
    clearance holes, and 5 x Trompeter ``D3`` ``Ø12.85 mm`` ``+5.54 mm``-flat
    anti-rotation cutouts).
  * ``bulkhead-plate.svg``: Dimensioned 1:1 vector engineering & ASME Y14.5-2018 GD&T
    inspection drawing showing cut geometry, ``A|B|C`` datum reference frame, unilateral
    hole-size & true-position feature control frames, ``BJ78`` ``Ø18.54 mm`` flange &
    ``9/16"`` rear hex-nut clearance envelopes, ``110.0 x 25.0 mm`` interior enclosure
    aperture keep-in, solid-band part-marking keep-in (``Y = 11.20 mm``, clear of M3
    through-holes and ``Ø6.0 mm`` fastener heads), and material/finish notes
    (``1.5-2.0 mm`` bare or clear-chromate ``5052-H32`` / ``6061-T6`` aluminum,
    non-anodized for 360-deg Faraday gasket continuity).
  * ``bulkhead-fit-check.stl``: Watertight 2-manifold binary STL 3D-printable mock plate
    with ``5 x D3`` slip-fit cutouts and a ``1.2 mm`` raised interior aperture witness rim.
  * ``bulkhead-bom.csv``: Mechanical BOM per modular slot (1 metal plate + 5 passive
    ``BJ78`` female-to-female 3-lug Virgin-PTFE triaxial bulkhead passthroughs; 2 identical
    plates populate Left ``BANK F`` and Right ``BANK S`` rear slots of each Faraday box).

Why bare conductive sheet metal replaces the earlier 4-layer FR-4 bulkhead PCB:
  * ``BJ78`` female-to-female 3-lug TRB bulkhead feedthroughs carry center signal and
    driven inner guard straight through continuous Virgin-PTFE inside the metal barrel,
    requiring zero PCB traces or SMT parts on the bulkhead panel.
  * The Faraday-box safety lid interlock now routes directly into a spare Teensy 4.1 GPIO
    on ``board/board.kicad_pcb`` (``J2`` ``Lid_interlock``) over the enclosure's built-in ``79PS`` filtered
    USB feedthrough, eliminating the isolated ``J40`` bulkhead header.
  * A solid ``1.6 mm`` (``0.063"``) bare or clear-chromate conductive aluminum plate makes
    continuous solid-metal RF contact with the ``TOJOIN MS4345-C`` stainless-steel flange
    and all five ``BJ78`` toothed lockwashers without FR-4 board cost or via stitching.
"""

from __future__ import annotations

import argparse
import csv
import io
import math
import struct
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FAB_DIR = REPO_ROOT / "board" / "fab" / "bulkhead"

# ---------------------------------------------------------------------------
# Calipered & Fit-Verified TOJOIN MS4345-C (P/N 60.06.050.0075) Slot Constants
# ---------------------------------------------------------------------------
BULKHEAD_WIDTH_MM = 144.0
BULKHEAD_HEIGHT_MM = 57.0
PLATE_THICKNESS_MM = 1.6        # Nominal 1.6 mm (0.063" 5052-H32/6061-T6 Al; 1.5-2.0 mm ±0.15 mm)

# ASME Y14.5-2018 / ISO 273 Medium M3 clearance hole GD&T across 12-bolt 133 x 48 mm pattern:
#   Ø3.40 +0.10 / -0.05 mm THRU (MMC = Ø3.35 mm, LMC = Ø3.50 mm) | ⌖ Ø0.15(M) | A | B | C
#   Fixed-fastener allowance at MMC: 3.35 - 3.00 = 0.35 mm (0.15 mm plate + >= 0.20 mm enclosure float,
#   absorbing the 0.16 mm calipered span drift while retaining >= 1.05 mm M3 head bearing shoulder).
MOUNT_HOLE_DIA_MM = 3.40
MOUNT_HOLE_RADIUS_MM = MOUNT_HOLE_DIA_MM / 2.0
MOUNT_HOLE_TOL_PLUS_MM = 0.10
MOUNT_HOLE_TOL_MINUS_MM = 0.05
MOUNT_HOLE_POS_TOL_DIA_MM = 0.15
M3_FASTENER_HEAD_OD_MM = 6.00

# Solid metal band for optional laser/chemical part-identification etching (Y = 11.20 mm):
#   Clears top M3 holes (Y = 4.50 mm, Ø6.00 mm screw heads to Y = 7.50 mm) by >= 2.95 mm
#   and clears J1..J5 channel legends (Y = 16.42 mm) & BJ78 flanges (Y = 19.23 mm) by >= 4.45 mm.
ETCH_TITLE_Y_MM = 11.20
ETCH_TITLE_TEXT = "TOJOIN MS4345-C 5-CH PASSIVE BJ78 TRIAX BULKHEAD (1.6mm Al 6061-T6)"

# Interior through-wall aperture keep-in window (110.0 x 25.0 mm centered at 72.0, 28.5;
# sits >= 2.5 mm inside the ~115 x 30 mm TOJOIN MS4345-C sheet-metal cutout).
APERTURE_KEEPIN_X0_MM = 17.0
APERTURE_KEEPIN_X1_MM = 127.0
APERTURE_KEEPIN_Y0_MM = 16.0
APERTURE_KEEPIN_Y1_MM = 41.0

# Official Trompeter BJ78 mechanical & GD&T constants (T21 catalog pp. 10, 54; 1/2-28 UNEF-2A max major OD = 12.672 mm):
#   * Front flange OD: 0.730" = 18.54 mm (R = 9.27 mm)
#   * Rear hex nut:    0.562" (9/16") = 14.27 mm across flats (16.48 mm across corners)
#   * D3 mounting hole: Ø12.85 +0.13 / -0.05 mm THRU (MMC = Ø12.80 mm -> >= +0.128 mm slip clearance
#     over 1/2-28 UNEF-2A max thread even with laser kerf taper; LMC = Ø12.98 mm -> 2.78 mm 360-deg flange seal),
#     center-to-flat B = 5.54 +0.10 / -0.03 mm (MMC = 5.51 mm > 5.46 mm max thread flat; >= 0.70 mm anti-rotation flat),
#     true position ⌖ Ø0.20(M) | A | B | C.
BJ78_FLANGE_OD_MM = 18.54
D3_CUTOUT_DIA_MM = 12.85
D3_CUTOUT_RADIUS_MM = D3_CUTOUT_DIA_MM / 2.0
D3_CUTOUT_TOL_PLUS_MM = 0.13
D3_CUTOUT_TOL_MINUS_MM = 0.05
D3_CUTOUT_FLAT_X_MM = 5.540
D3_FLAT_TOL_PLUS_MM = 0.10
D3_FLAT_TOL_MINUS_MM = 0.03
D3_POS_TOL_DIA_MM = 0.20
D3_HALF_CHORD_Y_MM = math.sqrt(D3_CUTOUT_RADIUS_MM**2 - D3_CUTOUT_FLAT_X_MM**2)
D3_THETA_DEG = math.degrees(math.acos(D3_CUTOUT_FLAT_X_MM / D3_CUTOUT_RADIUS_MM))
NUT_ACROSS_FLATS_MM = 14.2748
NUT_ACROSS_CORNERS_MM = round(NUT_ACROSS_FLATS_MM / math.cos(math.radians(30)), 4)  # 16.4831

HOLE_X_MARGIN_MM = 5.50
HOLE_X_PITCH_MM = 33.25         # 4 x 33.25 = 133.00 mm span (calipered 33.21 mm)
HOLE_Y_MARGIN_MM = 4.50
HOLE_Y_PITCH_MM = 24.00         # 2 x 24.00 = 48.00 mm span (calipered 48.03 mm)

MOUNT_HOLES_MM: tuple[tuple[str, float, float], ...] = (
    ("H1", 5.50, 4.50),
    ("H2", 38.75, 4.50),
    ("H3", 72.00, 4.50),
    ("H4", 105.25, 4.50),
    ("H5", 138.50, 4.50),
    ("H6", 5.50, 28.50),
    ("H7", 138.50, 28.50),
    ("H8", 5.50, 52.50),
    ("H9", 38.75, 52.50),
    ("H10", 72.00, 52.50),
    ("H11", 105.25, 52.50),
    ("H12", 138.50, 52.50),
)

GUARDED_CHANNELS: tuple[str, ...] = ("CH1", "CH2", "CH3", "CH4", "CH5")
CHANNEL_ROLE_LABELS: dict[str, str] = {
    "CH1": "F1 / S1",
    "CH2": "F2 / S2",
    "CH3": "F3 / S3",
    "CH4": "F4 / S4",
    "CH5": "GUARD / AUX",
}

TRIAX_X0_MM = 31.00
TRIAX_PITCH_MM = 20.50          # X = 31.0, 51.5, 72.0, 92.5, 113.0 mm (centered on X=72.0, > 18.54 mm BJ78 flange OD)
TRIAX_Y_MM = 28.50              # Exact vertical midline of 144 x 57 mm plate & 110 x 25 mm aperture
TRIAX_CENTERS_MM: tuple[tuple[str, float, float], ...] = tuple(
    (ch, round(TRIAX_X0_MM + idx * TRIAX_PITCH_MM, 4), TRIAX_Y_MM)
    for idx, ch in enumerate(GUARDED_CHANNELS)
)


class BulkheadPlateError(Exception):
    """Raised when bulkhead metal-plate generation or validation fails."""


def _dxf_num(val: float) -> str:
    v = round(float(val), 8)
    if abs(v) < 1e-10:
        v = 0.0
    return f"{v:.8f}".rstrip("0").rstrip(".") if "." in f"{v:.8f}" else f"{v:.1f}"


def regular_ngon(cx: float, cy: float, rad: float, sides: int = 16) -> tuple[tuple[float, float], ...]:
    return tuple(
        (
            round(cx + rad * math.cos(2.0 * math.pi * i / sides), 4),
            round(cy + rad * math.sin(2.0 * math.pi * i / sides), 4),
        )
        for i in range(sides)
    )


def build_dxf_text() -> str:
    """Emit a 1:1 millimeter R12 (AC1009) cut-only ASCII DXF for CNC/laser sheet-metal fab."""
    lines: list[str] = []

    def pair(code: int, value: str | int | float) -> None:
        lines.append(f"{code:3d}")
        if isinstance(value, float):
            lines.append(_dxf_num(value))
        else:
            lines.append(str(value))

    # HEADER section (R12 AC1009, metric millimeters)
    pair(0, "SECTION")
    pair(2, "HEADER")
    pair(9, "$ACADVER")
    pair(1, "AC1009")
    pair(9, "$INSUNITS")
    pair(70, 4)
    pair(9, "$MEASUREMENT")
    pair(70, 1)
    pair(9, "$EXTMIN")
    pair(10, 0.0)
    pair(20, 0.0)
    pair(30, 0.0)
    pair(9, "$EXTMAX")
    pair(10, BULKHEAD_WIDTH_MM)
    pair(20, BULKHEAD_HEIGHT_MM)
    pair(30, 0.0)
    pair(0, "ENDSEC")

    # TABLES section (CONTINUOUS linetype + single cut layer "0")
    pair(0, "SECTION")
    pair(2, "TABLES")
    pair(0, "TABLE")
    pair(2, "LTYPE")
    pair(70, 1)
    pair(0, "LTYPE")
    pair(2, "CONTINUOUS")
    pair(70, 0)
    pair(3, "Solid line")
    pair(72, 65)
    pair(73, 0)
    pair(40, 0.0)
    pair(0, "ENDTAB")
    pair(0, "TABLE")
    pair(2, "LAYER")
    pair(70, 1)
    pair(0, "LAYER")
    pair(2, "0")
    pair(70, 0)
    pair(62, 7)
    pair(6, "CONTINUOUS")
    pair(0, "ENDTAB")
    pair(0, "ENDSEC")

    # ENTITIES section — strictly cut geometry on layer "0"
    pair(0, "SECTION")
    pair(2, "ENTITIES")

    def add_line(x0: float, y0: float, x1: float, y1: float) -> None:
        pair(0, "LINE")
        pair(8, "0")
        pair(10, x0)
        pair(20, y0)
        pair(30, 0.0)
        pair(11, x1)
        pair(21, y1)
        pair(31, 0.0)

    def add_circle(cx: float, cy: float, r: float) -> None:
        pair(0, "CIRCLE")
        pair(8, "0")
        pair(10, cx)
        pair(20, cy)
        pair(30, 0.0)
        pair(40, r)

    def add_arc(cx: float, cy: float, r: float, start_deg: float, end_deg: float) -> None:
        pair(0, "ARC")
        pair(8, "0")
        pair(10, cx)
        pair(20, cy)
        pair(30, 0.0)
        pair(40, r)
        pair(50, start_deg)
        pair(51, end_deg)

    # 1. Closed outer 144.0 x 57.0 mm plate boundary (CCW loop)
    w, h = BULKHEAD_WIDTH_MM, BULKHEAD_HEIGHT_MM
    add_line(0.0, 0.0, w, 0.0)
    add_line(w, 0.0, w, h)
    add_line(w, h, 0.0, h)
    add_line(0.0, h, 0.0, 0.0)

    # 2. 12 x Ø3.20 mm M3 perimeter flange mounting holes (H1-H12)
    for _href, hx, hy in MOUNT_HOLES_MM:
        add_circle(hx, hy, MOUNT_HOLE_RADIUS_MM)

    # 3. 5 x Trompeter BJ78 D3 anti-rotation cutouts (Ø12.83 mm, +5.540 mm flat on +X)
    #    DXF ARC always sweeps CCW from start_deg (+30.276489 deg) to end_deg (329.723511 deg);
    #    the vertical chord closes from (cx + 5.540, cy - y_half) back to (cx + 5.540, cy + y_half).
    start_deg = D3_THETA_DEG
    end_deg = 360.0 - D3_THETA_DEG
    x_flat_off = D3_CUTOUT_RADIUS_MM * math.cos(math.radians(start_deg))
    y_flat_off = D3_CUTOUT_RADIUS_MM * math.sin(math.radians(start_deg))
    for _ch, cx, cy in TRIAX_CENTERS_MM:
        add_arc(cx, cy, D3_CUTOUT_RADIUS_MM, start_deg, end_deg)
        add_line(cx + x_flat_off, cy - y_flat_off, cx + x_flat_off, cy + y_flat_off)

    pair(0, "ENDSEC")
    pair(0, "EOF")
    return "\n".join(lines) + "\n"


def build_svg_text() -> str:
    """Emit a dimensioned 1:1 millimeter vector mechanical fabrication drawing SVG."""
    margin_left = 22.0
    margin_top = 22.0
    svg_w = 192.0
    svg_h = 126.0
    ox = margin_left
    oy = margin_top

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w:.1f}mm" height="{svg_h:.1f}mm" '
        f'viewBox="0 0 {svg_w:.2f} {svg_h:.2f}">',
        "  <title>TOJOIN MS4345-C (60.06.050.0075) 144x57mm 5-Ch BJ78 Metal Bulkhead Plate</title>",
        "  <defs>",
        '    <linearGradient id="alPlate" x1="0%" y1="0%" x2="100%" y2="100%">',
        '      <stop offset="0%" stop-color="#e4e8ee"/>',
        '      <stop offset="50%" stop-color="#cfd6df"/>',
        '      <stop offset="100%" stop-color="#dce2ea"/>',
        "    </linearGradient>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{svg_w:.2f}" height="{svg_h:.2f}" fill="#ffffff"/>',
        # Outer aluminum plate body
        f'  <rect x="{ox:.2f}" y="{oy:.2f}" width="{BULKHEAD_WIDTH_MM:.2f}" '
        f'height="{BULKHEAD_HEIGHT_MM:.2f}" fill="url(#alPlate)" stroke="#1b2430" stroke-width="0.35"/>',
        # Dashed 110.0 x 25.0 mm interior MS4345-C aperture keep-in reference
        f'  <rect x="{ox + APERTURE_KEEPIN_X0_MM:.2f}" y="{oy + APERTURE_KEEPIN_Y0_MM:.2f}" '
        f'width="{APERTURE_KEEPIN_X1_MM - APERTURE_KEEPIN_X0_MM:.2f}" '
        f'height="{APERTURE_KEEPIN_Y1_MM - APERTURE_KEEPIN_Y0_MM:.2f}" '
        'fill="none" stroke="#2563eb" stroke-width="0.22" stroke-dasharray="1.6,1.0"/>',
    ]

    # 12 x M3 mounting holes (cut through to white background + centerhair)
    for href, hx, hy in MOUNT_HOLES_MM:
        sx = ox + hx
        sy = oy + hy
        parts.append(
            f'  <circle cx="{sx:.3f}" cy="{sy:.3f}" r="{MOUNT_HOLE_RADIUS_MM:.3f}" '
            'fill="#ffffff" stroke="#1b2430" stroke-width="0.28"/>'
        )
        parts.append(
            f'  <line x1="{sx - 2.3:.2f}" y1="{sy:.2f}" x2="{sx + 2.3:.2f}" y2="{sy:.2f}" '
            'stroke="#64748b" stroke-width="0.12"/>'
        )
        parts.append(
            f'  <line x1="{sx:.2f}" y1="{sy - 2.3:.2f}" x2="{sx:.2f}" y2="{sy + 2.3:.2f}" '
            'stroke="#64748b" stroke-width="0.12"/>'
        )
        lbl_dy = -2.3 if hy < 28.5 else (3.3 if hy > 28.5 else -2.3)
        parts.append(
            f'  <text x="{sx:.2f}" y="{sy + lbl_dy:.2f}" font-family="monospace" font-size="1.8" '
            f'fill="#475569" text-anchor="middle">{href}</text>'
        )

    # 5 x BJ78 D3 anti-rotation cutouts + dashed flange OD (18.54 mm) & rear 9/16" hex nut envelope
    r_flange = BJ78_FLANGE_OD_MM / 2.0
    for idx, (ch, cx, cy) in enumerate(TRIAX_CENTERS_MM, start=1):
        sx = ox + cx
        sy = oy + cy
        xf = sx + D3_CUTOUT_FLAT_X_MM
        yt = sy - D3_HALF_CHORD_Y_MM
        yb = sy + D3_HALF_CHORD_Y_MM
        # In SVG screen coords (+Y down), large-arc-flag=1, sweep-flag=0 sweeps CCW around the -X major arc
        d_path = (
            f"M {xf:.4f} {yt:.4f} "
            f"A {D3_CUTOUT_RADIUS_MM:.4f} {D3_CUTOUT_RADIUS_MM:.4f} 0 1 0 {xf:.4f} {yb:.4f} "
            f"L {xf:.4f} {yt:.4f} Z"
        )
        parts.append(
            f'  <circle cx="{sx:.3f}" cy="{sy:.3f}" r="{r_flange:.3f}" '
            'fill="none" stroke="#94a3b8" stroke-width="0.18" stroke-dasharray="1.0,0.8"/>'
        )
        parts.append(
            f'  <path d="{d_path}" fill="#ffffff" stroke="#0f172a" stroke-width="0.32"/>'
        )
        parts.append(
            f'  <line x1="{sx - 7.4:.2f}" y1="{sy:.2f}" x2="{sx + 7.0:.2f}" y2="{sy:.2f}" '
            'stroke="#64748b" stroke-width="0.12"/>'
        )
        parts.append(
            f'  <line x1="{sx:.2f}" y1="{sy - 7.4:.2f}" x2="{sx:.2f}" y2="{sy + 7.4:.2f}" '
            'stroke="#64748b" stroke-width="0.12"/>'
        )
        role = CHANNEL_ROLE_LABELS[ch]
        parts.append(
            f'  <text x="{sx:.2f}" y="{sy - 10.1:.2f}" font-family="monospace" font-size="2.1" '
            f'font-weight="bold" fill="#0f172a" text-anchor="middle">J{idx} ({ch})</text>'
        )
        parts.append(
            f'  <text x="{sx:.2f}" y="{sy + 11.4:.2f}" font-family="monospace" font-size="1.9" '
            f'fill="#1e293b" text-anchor="middle">{role}</text>'
        )

    # Optional exterior part-identification etch band at Y = 11.20 mm (strictly clear of H1..H5 & BJ78 flanges)
    parts.append(
        f'  <text x="{ox + BULKHEAD_WIDTH_MM / 2.0:.2f}" y="{oy + ETCH_TITLE_Y_MM + 0.55:.2f}" '
        'font-family="monospace" font-size="1.65" fill="#475569" text-anchor="middle">'
        f"{ETCH_TITLE_TEXT}</text>"
    )

    # Top overall width dimension (144.00 mm), ASME Y14.5-2018 Datum B/C markers, and GD&T notes block
    y_dim_top = oy - 9.0
    parts.extend(
        [
            f'  <line x1="{ox:.2f}" y1="{oy - 1.5:.2f}" x2="{ox:.2f}" y2="{y_dim_top - 2.0:.2f}" stroke="#334155" stroke-width="0.18"/>',
            f'  <line x1="{ox + BULKHEAD_WIDTH_MM:.2f}" y1="{oy - 1.5:.2f}" x2="{ox + BULKHEAD_WIDTH_MM:.2f}" y2="{y_dim_top - 2.0:.2f}" stroke="#334155" stroke-width="0.18"/>',
            f'  <line x1="{ox:.2f}" y1="{y_dim_top:.2f}" x2="{ox + BULKHEAD_WIDTH_MM:.2f}" y2="{y_dim_top:.2f}" stroke="#334155" stroke-width="0.22"/>',
            f'  <text x="{ox + BULKHEAD_WIDTH_MM / 2.0:.2f}" y="{y_dim_top - 1.6:.2f}" font-family="monospace" font-size="2.4" fill="#0f172a" text-anchor="middle">144.00 ±0.20 mm (12x Ø3.40 +0.10/-0.05 M3 @ X = [5.50] + 4x[33.25])</text>',
            # Right overall height dimension (57.00 mm)
            f'  <line x1="{ox + BULKHEAD_WIDTH_MM + 1.5:.2f}" y1="{oy:.2f}" x2="{ox + BULKHEAD_WIDTH_MM + 10.0:.2f}" y2="{oy:.2f}" stroke="#334155" stroke-width="0.18"/>',
            f'  <line x1="{ox + BULKHEAD_WIDTH_MM + 1.5:.2f}" y1="{oy + BULKHEAD_HEIGHT_MM:.2f}" x2="{ox + BULKHEAD_WIDTH_MM + 10.0:.2f}" y2="{oy + BULKHEAD_HEIGHT_MM:.2f}" stroke="#334155" stroke-width="0.18"/>',
            f'  <line x1="{ox + BULKHEAD_WIDTH_MM + 8.0:.2f}" y1="{oy:.2f}" x2="{ox + BULKHEAD_WIDTH_MM + 8.0:.2f}" y2="{oy + BULKHEAD_HEIGHT_MM:.2f}" stroke="#334155" stroke-width="0.22"/>',
            f'  <text x="{ox + BULKHEAD_WIDTH_MM + 11.2:.2f}" y="{oy + BULKHEAD_HEIGHT_MM / 2.0:.2f}" font-family="monospace" font-size="2.25" fill="#0f172a" transform="rotate(90 {ox + BULKHEAD_WIDTH_MM + 11.2:.2f} {oy + BULKHEAD_HEIGHT_MM / 2.0:.2f})" text-anchor="middle">57.00 ±0.20 mm (Y = [4.50], [28.50], [52.50])</text>',
            # Datum C (-X left edge) and Datum B (+Y bottom edge) callouts
            f'  <text x="{ox - 3.2:.2f}" y="{oy + BULKHEAD_HEIGHT_MM / 2.0:.2f}" font-family="monospace" font-size="2.1" font-weight="bold" fill="#0f172a" text-anchor="end">[C]</text>',
            f'  <text x="{ox + 16.0:.2f}" y="{oy + BULKHEAD_HEIGHT_MM + 3.8:.2f}" font-family="monospace" font-size="2.1" font-weight="bold" fill="#0f172a">[B] (DATUM A = REAR FLANGE CONTACT FACE, FLATNESS 0.15)</text>',
            # Specification title & ASME Y14.5-2018 GD&T fabrication notes block
            f'  <text x="{ox:.2f}" y="{oy + BULKHEAD_HEIGHT_MM + 8.8:.2f}" font-family="monospace" font-size="2.65" font-weight="bold" fill="#0f172a">TOJOIN MS4345-C (P/N 60.06.050.0075) 5-CH PASSIVE BJ78 TRIAX METAL BULKHEAD PLATE</text>',
            f'  <text x="{ox:.2f}" y="{oy + BULKHEAD_HEIGHT_MM + 13.0:.2f}" font-family="monospace" font-size="2.10" fill="#1e293b">MATERIAL: 1.60 ±0.15 mm (0.063", 1.5-2.0 mm ok) 5052-H32 or 6061-T6 Aluminum, deburr all edges</text>',
            f'  <text x="{ox:.2f}" y="{oy + BULKHEAD_HEIGHT_MM + 17.0:.2f}" font-family="monospace" font-size="2.10" fill="#b91c1c" font-weight="bold">FINISH: Bare aluminum or clear conductive chromate (MIL-DTL-5541 Type II Class 3) — DO NOT ANODIZE</text>',
            f'  <text x="{ox:.2f}" y="{oy + BULKHEAD_HEIGHT_MM + 21.0:.2f}" font-family="monospace" font-size="2.00" fill="#0f172a">GD&amp;T M3 HOLES (12x H1-H12): Ø3.40 +0.10/-0.05 THRU | POS Ø0.15(M) | A | B | C (ISO 273 Medium)</text>',
            f'  <text x="{ox:.2f}" y="{oy + BULKHEAD_HEIGHT_MM + 25.0:.2f}" font-family="monospace" font-size="2.00" fill="#0f172a">GD&amp;T BJ78 D3 (5x J1-J5): Ø12.85 +0.13/-0.05 THRU, 5.54 +0.10/-0.03 FLAT (+X) | POS Ø0.20(M) | A | B | C</text>',
            f'  <text x="{ox:.2f}" y="{oy + BULKHEAD_HEIGHT_MM + 29.0:.2f}" font-family="monospace" font-size="2.00" fill="#334155">MARKING &amp; QTY: Optional front etch @ Y=11.20 mm (clear of M3 holes); 2 identical plates/box (BANK F &amp; BANK S)</text>',
            "</svg>",
        ]
    )
    return "\n".join(parts) + "\n"


def build_bom_rows() -> list[dict[str, str]]:
    return [
        {
            "Refs": "MP1",
            "Value": "Bulkhead_Plate_144x57x1.6mm_Al5052",
            "PartNumber": "CUSTOM-MS4345C-BJ78-5P",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "board/fab/bulkhead/bulkhead-plate.dxf",
            "Description": (
                "CNC / laser-cut 144.0 x 57.0 x 1.6 mm (0.063 in) 5052-H32 or 6061-T6 aluminum plate, "
                "bare or MIL-DTL-5541 Type II Class 3 clear conductive chromate (non-anodized), "
                "12x Ø3.40 +0.10/-0.05 mm M3 holes (POS Ø0.15M) + 5x Ø12.85 +0.13/-0.05 mm D3 BJ78 cutouts (2 plates/box)"
            ),
        },
        {
            "Refs": "J1-J5",
            "Value": "Triax_Bulkhead_BJ78",
            "PartNumber": "BJ78",
            "Qty": "5",
            "DNP": "",
            "Datasheet": "https://www.belfuse.com/product/part-details?partn=BJ78",
            "Description": (
                "Passive female-to-female 3-lug Virgin-PTFE triaxial bulkhead passthrough "
                "(Cinch/Trompeter BJ78 or pin-compatible Virgin-PTFE cost-down equivalent; "
                "D3 Ø12.85 +0.13/-0.05 mm anti-rotation D-hole; 2 plates/box = 10 channels)"
            ),
        },
    ]


def build_bom_csv_text() -> str:
    buf = io.StringIO()
    fieldnames = ["Refs", "Value", "PartNumber", "Qty", "DNP", "Datasheet", "Description"]
    writer = csv.DictWriter(buf, fieldnames=fieldnames, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writeheader()
    writer.writerows(build_bom_rows())
    return buf.getvalue()


def build_fit_check_stl_bytes() -> bytes:
    """Build a deterministic binary STL 3D-printable mock bulkhead plate & D3 fit-check gauge.

    Prints flat on the build plate (Z = 0 is the exterior face, Z = 1.6 mm is the
    interior flange face, zero overhangs / zero supports):
      * 144.0 x 57.0 x 1.6 mm base plate with all 12 x 3.4 mm M3 slip-fit holes and
        5 x official D3 anti-rotation slip-fit BJ78 cutouts (R = 6.48 mm with +5.58 mm flat).
      * Continuous raised 1.2 mm-tall x 1.0 mm-wide interior aperture witness rim
        (Z = 1.6..2.8 mm) along all four edges of the 110.0 x 25.0 mm keep-in window
        (X = 17.0..127.0, Y = 16.0..41.0 mm), clearing all five BJ78 9/16" rear nuts.
    """
    Tris = list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]
    tris: Tris = []

    def add_quad(
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        p3: tuple[float, float, float],
    ) -> None:
        tris.append((p0, p1, p2))
        tris.append((p0, p2, p3))

    # (cx, cy, radius, flat_dx_or_none) — 12 M3 holes + 5 BJ78 D3 cutouts (no J40!)
    holes: list[tuple[float, float, float, float | None]] = [
        (x, y, 1.70, None) for _, x, y in MOUNT_HOLES_MM
    ]
    holes.extend((x, y, 6.48, 5.58) for _, x, y in TRIAX_CENTERS_MM)

    ax0, ax1 = APERTURE_KEEPIN_X0_MM, APERTURE_KEEPIN_X1_MM
    ay0, ay1 = APERTURE_KEEPIN_Y0_MM, APERTURE_KEEPIN_Y1_MM
    base = PLATE_THICKNESS_MM
    rim = base + 1.2
    features = [
        (ax0, ay0, ax1, ay0 + 1.0, rim),
        (ax0, ay1 - 1.0, ax1, ay1, rim),
        (ax0, ay0 + 1.0, ax0 + 1.0, ay1 - 1.0, rim),
        (ax1 - 1.0, ay0 + 1.0, ax1, ay1 - 1.0, rim),
    ]

    cells = [
        (round(x - r - 0.1, 4), round(y - r - 0.1, 4), round(x + r + 0.1, 4), round(y + r + 0.1, 4))
        for x, y, r, _ in holes
    ]
    rects = cells + [feature[:4] for feature in features]
    xs = sorted({0.0, BULKHEAD_WIDTH_MM} | {x for x0, _, x1, _ in rects for x in (x0, x1)})
    ys = sorted({0.0, BULKHEAD_HEIGHT_MM} | {y for _, y0, _, y1 in rects for y in (y0, y1)})
    heights = {(i, j): base for i in range(len(xs) - 1) for j in range(len(ys) - 1)}

    def tiles(x0: float, y0: float, x1: float, y1: float):
        if not (0 < x0 < x1 < BULKHEAD_WIDTH_MM and 0 < y0 < y1 < BULKHEAD_HEIGHT_MM):
            raise BulkheadPlateError(f"Invalid STL feature bounds: {(x0, y0, x1, y1)}")
        for i in range(xs.index(x0), xs.index(x1)):
            for j in range(ys.index(y0), ys.index(y1)):
                yield i, j

    bore_tiles = set()
    for cell in cells:
        for tile in tiles(*cell):
            if tile in bore_tiles:
                raise BulkheadPlateError("Overlapping STL bore cells")
            bore_tiles.add(tile)
    for x0, y0, x1, y1, height in features:
        for tile in tiles(x0, y0, x1, y1):
            if tile in bore_tiles or heights[tile] != base:
                raise BulkheadPlateError("STL raised feature overlaps a bore or another feature")
            heights[tile] = height

    for (i, j), z in heights.items():
        if (i, j) in bore_tiles:
            continue
        x0, x1, y0, y1 = xs[i], xs[i + 1], ys[j], ys[j + 1]
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        add_quad(*[(*pt, z) for pt in corners])
        add_quad(*[(*pt, 0.0) for pt in reversed(corners)])
        neighbors = [(i, j - 1), (i + 1, j), (i, j + 1), (i - 1, j)]
        for a, b, neighbor in zip(corners, corners[1:] + corners[:1], neighbors):
            lower = heights.get(neighbor, 0.0)
            if lower < z:
                add_quad((*a, lower), (*b, lower), (*b, z), (*a, z))

    for (cx, cy, radius, flat_dx), (x0, y0, x1, y1) in zip(holes, cells):
        x_edge = [x for x in xs if x0 <= x <= x1]
        y_edge = [y for y in ys if y0 <= y <= y1]
        sides = (
            [(x, y0) for x in x_edge],
            [(x1, y) for y in y_edge],
            [(x, y1) for x in reversed(x_edge)],
            [(x0, y) for y in reversed(y_edge)],
        )
        bore = list(regular_ngon(cx, cy, radius, sides=32))
        if flat_dx is not None:
            x_flat = round(cx + flat_dx, 4)
            bore = [(min(bx, x_flat), by) for bx, by in bore]
        for side, outer in enumerate(sides):
            arc = [bore[(20 + 8 * side + step) % 32] for step in range(9)]
            faces = [(a, b, arc[4]) for a, b in zip(outer, outer[1:])]
            for step, (a, b) in enumerate(zip(arc, arc[1:])):
                faces.append((outer[0] if step < 4 else outer[-1], b, a))
                add_quad((*b, 0.0), (*a, 0.0), (*a, base), (*b, base))
            for a, b, c in faces:
                tris.append(((*a, base), (*b, base), (*c, base)))
                tris.append(((*c, 0.0), (*b, 0.0), (*a, 0.0)))

    header = b"TOJOIN MS4345-C (60.06.050.0075) 144x57mm BJ78 Metal Plate Fit-Check".ljust(80, b"\x00")
    buf = bytearray(header)
    buf.extend(struct.pack("<I", len(tris)))
    for v0, v1, v2 in tris:
        ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx_, ny_, nz_ = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = math.sqrt(nx_ * nx_ + ny_ * ny_ + nz_ * nz_) or 1.0
        buf.extend(
            struct.pack(
                "<12fH",
                nx_ / ln,
                ny_ / ln,
                nz_ / ln,
                v0[0],
                v0[1],
                v0[2],
                v1[0],
                v1[1],
                v1[2],
                v2[0],
                v2[1],
                v2[2],
                0,
            )
        )
    return bytes(buf)


def generate() -> dict[str, bytes]:
    return {
        "bulkhead-plate.dxf": build_dxf_text().encode("utf-8"),
        "bulkhead-plate.svg": build_svg_text().encode("utf-8"),
        "bulkhead-fit-check.stl": build_fit_check_stl_bytes(),
        "bulkhead-bom.csv": build_bom_csv_text().encode("utf-8"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate or verify TOJOIN MS4345-C 144x57mm 5-ch BJ78 metal bulkhead plate files."
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="write bulkhead-plate.{dxf,svg}, bulkhead-fit-check.stl, and bulkhead-bom.csv",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="check that committed bulkhead plate files match generator output (default)",
    )
    parser.add_argument("--fab-dir", type=Path, default=FAB_DIR)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    try:
        files = generate()
        stale: list[str] = []
        for name, data in files.items():
            path = args.fab_dir / name
            if args.write:
                args.fab_dir.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            elif not path.is_file() or path.read_bytes() != data:
                stale.append(name)

        if args.write:
            if not args.quiet:
                print(f"wrote {len(files)} bulkhead metal-plate files to {args.fab_dir}")
            return 0

        if stale:
            print(
                f"stale or missing: {', '.join(stale)}; run python3 scripts/bulkhead_plate.py --write",
                file=sys.stderr,
            )
            return 1

        if not args.quiet:
            print(f"{len(files)} bulkhead metal-plate files are current")
        return 0
    except (BulkheadPlateError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
