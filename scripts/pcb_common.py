#!/usr/bin/env python3
"""Geometry helpers and the JLCPCB rotation table shared by the board generators.

Used by board_pcb.py, cal_cob_pcb.py and bulkhead_plate.py. Only what is not
specific to one board lives here; BOM and CPL writing stays in each generator.
"""

from __future__ import annotations

import fnmatch
import math


def regular_ngon(cx: float, cy: float, rad: float, sides: int = 16) -> tuple[tuple[float, float], ...]:
    return tuple(
        (
            round(cx + rad * math.cos(2.0 * math.pi * i / sides), 4),
            round(cy + rad * math.sin(2.0 * math.pi * i / sides), 4),
        )
        for i in range(sides)
    )


def point_in_poly(x: float, y: float, poly: tuple[tuple[float, float], ...]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi):
            inside = not inside
        j = i
    return inside


def seg_dist_sq(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> float:
    """Squared distance from point P to segment AB."""
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    qx, qy = ax + t * dx, ay + t * dy
    return (px - qx) ** 2 + (py - qy) ** 2


# Degrees added to the KiCad rotation, by package name. The first match wins; no match means 0.
# tests/test_jlcpcb_rotation.py checks the result against the pin positions of JLCPCB's own parts.
JLCPCB_ROTATION_CORRECTIONS: tuple[tuple[str, float], ...] = (
    ("SOT-23-6*", 270.0),
    ("SOT-23-5*", 270.0),
    ("SOT-23*", 180.0),
    ("D_SOD-*", 0.0),
    ("D_SMA*", 0.0),
    ("LED_0603*", 0.0),
    ("SOIC-*", 270.0),
    ("TSSOP-*", 270.0),
    ("DFN-*", 270.0),
    ("QFN-*", 270.0),
    ("LQFP-*", 270.0),
    ("USB_C_Receptacle_HRO_TYPE-C-31-M-12*", 0.0),
    ("Crystal_SMD_3225*", 0.0),
    ("CONN-SMD_70P-P0.40_*", 0.0),
    ("PinHeader_2x05_P1.27mm_Vertical_SMD*", 270.0),
    ("PinHeader_1x05_P2.54mm_Vertical_SMD*", 270.0),
)


# Parts whose JLCPCB library footprint is drawn differently from others in the same package.
JLCPCB_ROTATION_BY_LCSC: dict[str, float] = {
    "C962072": 180.0,  # LMR16006YQ5, SOT-23-6
}


def jlcpcb_rotation(pkg: str, kicad_rot: float, lcsc: str = "") -> float:
    corr = JLCPCB_ROTATION_BY_LCSC.get(lcsc)
    if corr is None:
        corr = next((offset for pat, offset in JLCPCB_ROTATION_CORRECTIONS if fnmatch.fnmatch(pkg, pat)), 0.0)
    return (kicad_rot + corr) % 360.0
