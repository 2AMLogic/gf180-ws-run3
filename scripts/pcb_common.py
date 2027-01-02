#!/usr/bin/env python3
"""Geometry helpers, the KiCad layer table and stack-up, and the JLCPCB rotation
table shared by the board generators.

Used by board_pcb.py, cal_cob_pcb.py, smu_triax_pcb.py, j1_riser_pcb.py and
bulkhead_plate.py. Only what is not specific to one board lives here; BOM and
CPL writing stays in each generator.
"""

from __future__ import annotations

import collections
import fnmatch
import math

GridPoint = tuple[int, int]
GridLoop = list[tuple[int, int]]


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


def boundary_loops(
    free: list[list[bool]], error_type: type[Exception]
) -> tuple[list[GridLoop], list[GridLoop]]:
    """Trace the boundary of a grid of copper cells as directed loops of grid vertices.

    ``free[ix][iy]`` is True where cell (ix, iy) carries copper. Every loop keeps copper on
    its interior and lists its vertices in order, in screen coordinates (+X right, +Y down):

      * top edge of True cell (ix, iy) when (ix, iy-1) is False: (ix, iy) -> (ix+1, iy)
      * right edge when (ix+1, iy) is False: (ix+1, iy) -> (ix+1, iy+1)
      * bottom edge when (ix, iy+1) is False: (ix+1, iy+1) -> (ix, iy+1)
      * left edge when (ix-1, iy) is False: (ix, iy+1) -> (ix, iy)

    Where two cells touch only at a corner the tracer takes the right turn first, which
    keeps the touching contours pinched apart. Returns ``(outer_loops, hole_loops)``: an
    outer boundary has positive doubled signed area in these coordinates and a hole has
    negative. Raises ``error_type`` if a loop ever fails to close.
    """
    nx = len(free)
    ny = len(free[0]) if free else 0
    out_edges: dict[GridPoint, list[GridPoint]] = collections.defaultdict(list)
    for ix in range(nx):
        for iy in range(ny):
            if not free[ix][iy]:
                continue
            if iy == 0 or not free[ix][iy - 1]:
                out_edges[(ix, iy)].append((ix + 1, iy))
            if ix + 1 == nx or not free[ix + 1][iy]:
                out_edges[(ix + 1, iy)].append((ix + 1, iy + 1))
            if iy + 1 == ny or not free[ix][iy + 1]:
                out_edges[(ix + 1, iy + 1)].append((ix, iy + 1))
            if ix == 0 or not free[ix - 1][iy]:
                out_edges[(ix, iy + 1)].append((ix, iy))

    dir_order = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}
    used_edges: set[tuple[GridPoint, GridPoint]] = set()
    loops: list[GridLoop] = []
    for start_v in sorted(out_edges):
        for nxt_v in out_edges[start_v]:
            if (start_v, nxt_v) in used_edges:
                continue
            loop = [start_v]
            u, v = start_v, nxt_v
            used_edges.add((u, v))
            while v != start_v:
                loop.append(v)
                in_d = dir_order[(v[0] - u[0], v[1] - u[1])]
                cands = [w for w in out_edges[v] if (v, w) not in used_edges]
                if not cands:
                    raise error_type("broken contour in In1.Cu polygon tracer")
                # Right-turn first ((in_d + 1) % 4) keeps touching corners cleanly pinched apart
                cands.sort(key=lambda w: (dir_order[(w[0] - v[0], w[1] - v[1])] - in_d - 1) % 4)
                w = cands[0]
                used_edges.add((v, w))
                u, v = v, w
            loops.append(loop)

    def signed_area2(lp: GridLoop) -> int:
        s = 0
        m = len(lp)
        for i in range(m):
            x1, y1 = lp[i]
            x2, y2 = lp[(i + 1) % m]
            s += x1 * y2 - x2 * y1
        return s

    # Outer boundary has positive signed_area2 (> 0 in +X right, +Y down), holes have negative (< 0)
    return (
        [lp for lp in loops if signed_area2(lp) > 0],
        [lp for lp in loops if signed_area2(lp) < 0],
    )


def keyhole_polygon(
    outer: GridLoop, holes: list[GridLoop], error_type: type[Exception]
) -> GridLoop:
    """Splice ``holes`` into ``outer`` through keyhole turnarounds and drop collinear vertices.

    ``outer`` must come uncompressed from :func:`boundary_loops`, so that it has a vertex on
    every grid row along each vertical run: a horizontal ray left from a hole's leftmost
    (then topmost) vertex (hx, hy) then lands exactly on an existing vertex (bx, hy) of the
    outer loop. The splice enters at (bx, hy), runs around the hole back to (hx, hy) and
    returns to (bx, hy), keeping the repeated turnaround vertices. Consecutive steps that
    continue straight in the same direction are merged; a reversal is never collapsed. The
    result is one vertex list with the winding of ``outer``. Raises ``error_type`` if a ray
    finds no boundary.
    """
    master = list(outer)
    v_pos: dict[GridPoint, int] = {pt: idx for idx, pt in enumerate(master)}
    for hloop in sorted(holes, key=lambda lp: min(pt[0] for pt in lp)):
        # Pick topmost among leftmost vertices of this hole: at (hx, hy), (hx-1, hy) is guaranteed True!
        hx, hy = min(hloop, key=lambda pt: (pt[0], pt[1]))
        h_idx = hloop.index((hx, hy))
        rotated_hole = hloop[h_idx:] + hloop[:h_idx] + [(hx, hy)]
        # Walk left through True copper until hitting the first boundary vertex (bx, hy) in master
        bx = hx - 1
        while bx >= 0 and (bx, hy) not in v_pos:
            bx -= 1
        if bx < 0:
            raise error_type(f"keyhole ray from ({hx},{hy}) missed In1.Cu boundary")
        ins_at = v_pos[(bx, hy)]
        master = master[:ins_at] + [(bx, hy)] + rotated_hole + [(bx, hy)] + master[ins_at + 1 :]
        v_pos = {pt: idx for idx, pt in enumerate(master)}

    compressed: GridLoop = []
    for pt in master:
        if len(compressed) >= 2:
            p0, p1 = compressed[-2], compressed[-1]
            dx1, dy1 = p1[0] - p0[0], p1[1] - p0[1]
            dx2, dy2 = pt[0] - p1[0], pt[1] - p1[1]
            # Only merge when strictly continuing in the SAME non-zero direction
            # (never collapse a 180-deg keyhole reversal!)
            if (dx1 == 0 and dx2 == 0 and dy1 * dy2 > 0) or (dy1 == 0 and dy2 == 0 and dx1 * dx2 > 0):
                compressed[-1] = pt
                continue
        if not compressed or compressed[-1] != pt:
            compressed.append(pt)
    return compressed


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


def kicad_layers_setup(*, in2_role: str, plotparams: str = "") -> str:
    """Return the ``(layers ...)`` and ``(setup ...)`` blocks of a fixture board's ``.kicad_pcb``.

    Every board shares the KiCad layer table, the 4-layer 1.6 mm FR-4 ENIG stack-up and
    the two solder-mask settings. ``in2_role`` is the role of ``In2.Cu``: ``"power"`` on the
    SMU adapter, ``"signal"`` on the other boards. ``plotparams`` holds further
    ``(setup ...)`` entries written as at top level and is indented to sit inside ``setup``;
    only the motherboard passes its ``pcbplotparams``. The block ends at the closing
    parenthesis, so a template follows it with a newline of its own.
    """
    extra = "".join(f"\t\t{line}\n" for line in plotparams.rstrip("\n").splitlines())
    return f"""\t(layers
\t\t(0 "F.Cu" signal)
\t\t(1 "In1.Cu" power)
\t\t(2 "In2.Cu" {in2_role})
\t\t(31 "B.Cu" signal)
\t\t(32 "B.Adhes" user "B.Adhesive")
\t\t(33 "F.Adhes" user "F.Adhesive")
\t\t(34 "B.Paste" user)
\t\t(35 "F.Paste" user)
\t\t(36 "B.SilkS" user "B.Silkscreen")
\t\t(37 "F.SilkS" user "F.Silkscreen")
\t\t(38 "B.Mask" user)
\t\t(39 "F.Mask" user)
\t\t(40 "Dwgs.User" user "User.Drawings")
\t\t(41 "Cmts.User" user "User.Comments")
\t\t(42 "Eco1.User" user "User.Eco1")
\t\t(43 "Eco2.User" user "User.Eco2")
\t\t(44 "Edge.Cuts" user)
\t\t(45 "Margin" user)
\t\t(46 "B.CrtYd" user "B.Courtyard")
\t\t(47 "F.CrtYd" user "F.Courtyard")
\t\t(48 "B.Fab" user)
\t\t(49 "F.Fab" user)
\t)
\t(setup
\t\t(stackup
\t\t\t(layer "F.SilkS" (type "Top Silk Screen"))
\t\t\t(layer "F.Paste" (type "Top Solder Paste"))
\t\t\t(layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))
\t\t\t(layer "F.Cu" (type "copper") (thickness 0.035))
\t\t\t(layer "dielectric 1" (type "prepreg") (thickness 0.2) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
\t\t\t(layer "In1.Cu" (type "copper") (thickness 0.0175))
\t\t\t(layer "dielectric 2" (type "core") (thickness 1.065) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
\t\t\t(layer "In2.Cu" (type "copper") (thickness 0.0175))
\t\t\t(layer "dielectric 3" (type "prepreg") (thickness 0.2) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
\t\t\t(layer "B.Cu" (type "copper") (thickness 0.035))
\t\t\t(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))
\t\t\t(layer "B.Paste" (type "Bottom Solder Paste"))
\t\t\t(layer "B.SilkS" (type "Bottom Silk Screen"))
\t\t\t(copper_finish "ENIG")
\t\t\t(dielectric_constraints no)
\t\t)
\t\t(pad_to_mask_clearance 0)
\t\t(allow_soldermask_bridges_in_footprints no)
{extra}\t)"""
