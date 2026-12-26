#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Deterministic pure-Python VRML 2.0 (.wrl) 3D component model library generator.

Generates ``board/lib/3dmodels/*.wrl`` for every populated and DNP component
footprint across ``board/board.kicad_pcb``, ``board/cal_cob.kicad_pcb``, and
``board/smu_triax.kicad_pcb`` (plus ``Triax_Bulkhead_BJ78.wrl`` for the
bare-metal bulkhead plate and all
vendored header footprints in ``board/lib/kicad/``), using only the Python
standard library so every checkout renders 100% of components identically
without external CAD packages.

KiCad VRML coordinate convention:
  * Footprint-local coordinates ``(x_fp, y_fp)`` in ``.kicad_mod`` have ``+x_fp``
    East (right) and ``+y_fp`` South (down).
  * KiCad 3D VRML models have ``+X`` East (right), ``+Y`` North (up, i.e.
    ``Y = -y_fp``), ``+Z`` out of ``F.Cu``, and ``1 VRML unit = 2.54 mm``
    (``0.1 inch``) when footprint scale is ``(xyz 1 1 1)``.
"""

from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = REPO_ROOT / "board" / "lib" / "3dmodels"
MM_PER_WRL_UNIT = 2.54
# Standex CRF series datasheet, version 03, page 2, Non-BGA drawing.
CRF03_NOMINAL_HEIGHT_MM = 3.60
CRF03_HEIGHT_TOLERANCE_MM = 0.10
PIN_HEADER_254_TAIL_LENGTH_MM = 3.00


@dataclass(frozen=True)
class Material:
    name: str
    diffuse: tuple[float, float, float]
    specular: tuple[float, float, float] = (0.25, 0.25, 0.25)
    emissive: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ambient: float = 0.25
    shininess: float = 0.30
    transparency: float = 0.0


# Rich PBR-calibrated material palette for KiCad 10 raytracing
MAT_GOLD = Material("Gold", (0.95, 0.77, 0.20), (1.00, 0.92, 0.55), shininess=0.78, ambient=0.35)
MAT_TIN = Material("Tin", (0.80, 0.82, 0.85), (0.92, 0.94, 0.96), shininess=0.65, ambient=0.32)
MAT_NICKEL = Material("Nickel", (0.70, 0.73, 0.77), (0.90, 0.92, 0.95), shininess=0.72, ambient=0.32)
MAT_BRASS = Material("Brass", (0.82, 0.66, 0.24), (0.95, 0.85, 0.45), shininess=0.65, ambient=0.30)
MAT_IC_BODY = Material("IcEpoxy", (0.13, 0.14, 0.16), (0.24, 0.25, 0.27), shininess=0.28, ambient=0.22)
MAT_IC_MARK = Material("LaserMark", (0.86, 0.86, 0.83), (0.35, 0.35, 0.35), shininess=0.25, ambient=0.35)
MAT_PLASTIC_BLK = Material("BlackLcp", (0.11, 0.11, 0.13), (0.22, 0.22, 0.24), shininess=0.25, ambient=0.20)
MAT_LCP_CREAM = Material("CreamLcp", (0.87, 0.83, 0.74), (0.30, 0.30, 0.28), shininess=0.28, ambient=0.30)
MAT_PTFE = Material("VirginPtfe", (0.95, 0.95, 0.93), (0.35, 0.35, 0.35), shininess=0.32, ambient=0.38)
MAT_RES_GLAZE = Material("ResGlaze", (0.14, 0.16, 0.19), (0.28, 0.30, 0.32), shininess=0.35, ambient=0.22)
MAT_ALUMINA = Material("Alumina", (0.90, 0.89, 0.86), (0.25, 0.25, 0.25), shininess=0.22, ambient=0.32)
MAT_CAP_TAN = Material("CeramicTan", (0.72, 0.53, 0.33), (0.32, 0.28, 0.22), shininess=0.32, ambient=0.28)
MAT_FERRITE = Material("Ferrite", (0.19, 0.20, 0.22), (0.30, 0.31, 0.33), shininess=0.30, ambient=0.24)
MAT_COPPER = Material("Copper", (0.78, 0.44, 0.20), (0.92, 0.62, 0.36), shininess=0.68, ambient=0.30)
MAT_PHOENIX_GRN = Material("PhoenixGreen", (0.08, 0.54, 0.24), (0.26, 0.38, 0.28), shininess=0.32, ambient=0.28)
MAT_RELAY_ORG = Material("SchrackOrange", (0.89, 0.37, 0.07), (0.42, 0.32, 0.22), shininess=0.38, ambient=0.28)
MAT_TEENSY_PCB = Material("TeensyGreen", (0.06, 0.33, 0.16), (0.22, 0.35, 0.24), shininess=0.36, ambient=0.26)
MAT_HVC_BLUE = Material("HvcBlue", (0.09, 0.30, 0.68), (0.30, 0.42, 0.65), shininess=0.40, ambient=0.28)
MAT_PORCELAIN = Material("PorcelainWhite", (0.93, 0.94, 0.96), (0.45, 0.46, 0.48), shininess=0.48, ambient=0.36)
MAT_SHUNT_BLU = Material("JumperBlue", (0.12, 0.26, 0.56), (0.28, 0.34, 0.48), shininess=0.34, ambient=0.26)
MAT_LED_GRN = Material("EmeraldLens", (0.12, 0.80, 0.34), (0.60, 0.95, 0.70), emissive=(0.03, 0.18, 0.07), shininess=0.62, ambient=0.38, transparency=0.18)
MAT_LED_YLW = Material("AmberLens", (0.94, 0.72, 0.08), (0.98, 0.88, 0.45), emissive=(0.20, 0.14, 0.01), shininess=0.62, ambient=0.38, transparency=0.18)
MAT_LED_RED = Material("RubyLens", (0.86, 0.14, 0.16), (0.95, 0.55, 0.55), emissive=(0.18, 0.03, 0.03), shininess=0.62, ambient=0.38, transparency=0.18)


def _f(val: float) -> str:
    v = round(float(val), 5)
    if abs(v) < 1e-7:
        v = 0.0
    return f"{v:.5f}"


@dataclass
class _MeshBucket:
    material: Material
    verts: list[tuple[float, float, float]] = field(default_factory=list)
    vert_index: dict[tuple[int, int, int], int] = field(default_factory=dict)
    faces: list[tuple[int, ...]] = field(default_factory=list)

    def add_vert_world_mm(self, x_mm: float, y_mm: float, z_mm: float) -> int:
        wx = x_mm / MM_PER_WRL_UNIT
        wy = y_mm / MM_PER_WRL_UNIT
        wz = z_mm / MM_PER_WRL_UNIT
        key = (round(wx * 100000), round(wy * 100000), round(wz * 100000))
        idx = self.vert_index.get(key)
        if idx is None:
            idx = len(self.verts)
            self.verts.append((key[0] / 100000.0, key[1] / 100000.0, key[2] / 100000.0))
            self.vert_index[key] = idx
        return idx

    def add_quad_world(
        self,
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        p3: tuple[float, float, float],
    ) -> None:
        i0 = self.add_vert_world_mm(*p0)
        i1 = self.add_vert_world_mm(*p1)
        i2 = self.add_vert_world_mm(*p2)
        i3 = self.add_vert_world_mm(*p3)
        if len({i0, i1, i2, i3}) >= 3:
            self.faces.append((i0, i1, i2, i3))

    def add_poly_world(self, pts: list[tuple[float, float, float]]) -> None:
        idxs = [self.add_vert_world_mm(*p) for p in pts]
        dedup: list[int] = []
        for idx in idxs:
            if not dedup or dedup[-1] != idx:
                dedup.append(idx)
        if len(dedup) >= 2 and dedup[0] == dedup[-1]:
            dedup.pop()
        if len(dedup) >= 3:
            self.faces.append(tuple(dedup))


class VrmlModelBuilder:
    """Right-handed 3D VRML 2.0 builder accepting KiCad footprint-local mm coordinates.

    All public helper methods accept footprint-local ``(x_fp, y_fp, z)`` in mm
    (``+x_fp`` East, ``+y_fp`` South, ``+z`` Up off ``F.Cu``) and convert
    internally to right-handed KiCad 3D coordinates ``(X = x_fp, Y = -y_fp, Z = z)``
    with strictly outward counter-clockwise face winding.
    """

    def __init__(self, title: str) -> None:
        self.title = title
        self._buckets: dict[str, _MeshBucket] = {}
        self._order: list[str] = []

    def _bucket(self, mat: Material) -> _MeshBucket:
        b = self._buckets.get(mat.name)
        if b is None:
            b = _MeshBucket(material=mat)
            self._buckets[mat.name] = b
            self._order.append(mat.name)
        return b

    def add_box(
        self,
        mat: Material,
        x0_fp: float,
        y0_fp: float,
        z0: float,
        x1_fp: float,
        y1_fp: float,
        z1: float,
    ) -> None:
        """Add an axis-aligned box spanning ``[x0_fp..x1_fp] x [y0_fp..y1_fp] x [z0..z1]``."""
        xa, xb = min(x0_fp, x1_fp), max(x0_fp, x1_fp)
        ya, yb = min(-y0_fp, -y1_fp), max(-y0_fp, -y1_fp)
        za, zb = min(z0, z1), max(z0, z1)
        if xb - xa < 1e-6 or yb - ya < 1e-6 or zb - za < 1e-6:
            return
        b = self._bucket(mat)
        # +Z top, -Z bottom, +X east, -X west, +Y north, -Y south (all outward CCW)
        b.add_quad_world((xa, ya, zb), (xb, ya, zb), (xb, yb, zb), (xa, yb, zb))
        b.add_quad_world((xa, yb, za), (xb, yb, za), (xb, ya, za), (xa, ya, za))
        b.add_quad_world((xb, ya, za), (xb, yb, za), (xb, yb, zb), (xb, ya, zb))
        b.add_quad_world((xa, yb, za), (xa, ya, za), (xa, ya, zb), (xa, yb, zb))
        b.add_quad_world((xb, yb, za), (xa, yb, za), (xa, yb, zb), (xb, yb, zb))
        b.add_quad_world((xa, ya, za), (xb, ya, za), (xb, ya, zb), (xa, ya, zb))

    def add_chamfered_box(
        self,
        mat: Material,
        cx_fp: float,
        cy_fp: float,
        z0: float,
        w_x: float,
        h_y: float,
        z1: float,
        chamfer_xy: float = 0.20,
        bevel_top: float = 0.08,
    ) -> None:
        """Add an octagonal XY-chamfered molded IC/housing block with optional top bevel."""
        hx, hy = w_x / 2.0, h_y / 2.0
        c = min(chamfer_xy, hx * 0.45, hy * 0.45)
        bt = min(bevel_top, (z1 - z0) * 0.35, hx * 0.3, hy * 0.3)
        wx, wy = cx_fp, -cy_fp

        def ring(inset: float, z: float) -> list[tuple[float, float, float]]:
            rx, ry = hx - inset, hy - inset
            rc = max(0.01, c - inset * 0.5)
            # Counter-clockwise octagon in right-handed (X, Y)
            return [
                (wx + rx, wy - ry + rc, z),
                (wx + rx, wy + ry - rc, z),
                (wx + rx - rc, wy + ry, z),
                (wx - rx + rc, wy + ry, z),
                (wx - rx, wy + ry - rc, z),
                (wx - rx, wy - ry + rc, z),
                (wx - rx + rc, wy - ry, z),
                (wx + rx - rc, wy - ry, z),
            ]

        b = self._bucket(mat)
        r_bot = ring(0.0, z0)
        if bt > 1e-4:
            r_mid = ring(0.0, z1 - bt)
            r_top = ring(bt, z1)
            rings = [r_bot, r_mid, r_top]
        else:
            r_top = ring(0.0, z1)
            rings = [r_bot, r_top]

        b.add_poly_world(list(reversed(r_bot)))
        for k in range(len(rings) - 1):
            ra, rb = rings[k], rings[k + 1]
            n = len(ra)
            for i in range(n):
                j = (i + 1) % n
                b.add_quad_world(ra[i], ra[j], rb[j], rb[i])
        b.add_poly_world(r_top)

    def add_cylinder_z(
        self,
        mat: Material,
        cx_fp: float,
        cy_fp: float,
        z0: float,
        z1: float,
        radius: float,
        *,
        segments: int = 24,
        cap_bottom: bool = True,
        cap_top: bool = True,
    ) -> None:
        """Add a vertical Z-axis cylinder centered at ``(cx_fp, cy_fp)``."""
        za, zb = min(z0, z1), max(z0, z1)
        if zb - za < 1e-6 or radius < 1e-6:
            return
        wx, wy = cx_fp, -cy_fp
        b = self._bucket(mat)
        bot = [
            (
                wx + radius * math.cos(2.0 * math.pi * i / segments),
                wy + radius * math.sin(2.0 * math.pi * i / segments),
                za,
            )
            for i in range(segments)
        ]
        top = [(x, y, zb) for x, y, _ in bot]
        for i in range(segments):
            j = (i + 1) % segments
            b.add_quad_world(bot[i], bot[j], top[j], top[i])
        if cap_bottom:
            b.add_poly_world(list(reversed(bot)))
        if cap_top:
            b.add_poly_world(top)

    def add_tube_z(
        self,
        mat: Material,
        cx_fp: float,
        cy_fp: float,
        z0: float,
        z1: float,
        r_inner: float,
        r_outer: float,
        *,
        segments: int = 28,
    ) -> None:
        """Add a hollow cylindrical tube (inner wall, outer wall, top & bottom annular caps)."""
        za, zb = min(z0, z1), max(z0, z1)
        if zb - za < 1e-6 or r_outer <= r_inner + 1e-5:
            return
        wx, wy = cx_fp, -cy_fp
        b = self._bucket(mat)
        angles = [2.0 * math.pi * i / segments for i in range(segments)]
        ob = [(wx + r_outer * math.cos(a), wy + r_outer * math.sin(a), za) for a in angles]
        ot = [(wx + r_outer * math.cos(a), wy + r_outer * math.sin(a), zb) for a in angles]
        ib = [(wx + r_inner * math.cos(a), wy + r_inner * math.sin(a), za) for a in angles]
        it = [(wx + r_inner * math.cos(a), wy + r_inner * math.sin(a), zb) for a in angles]
        for i in range(segments):
            j = (i + 1) % segments
            # Outer wall (outward)
            b.add_quad_world(ob[i], ob[j], ot[j], ot[i])
            # Inner wall (inward toward bore axis)
            b.add_quad_world(ib[j], ib[i], it[i], it[j])
            # Top annulus (+Z)
            b.add_quad_world(it[i], ot[i], ot[j], it[j])
            # Bottom annulus (-Z)
            b.add_quad_world(ob[i], ib[i], ib[j], ob[j])

    def add_cylinder_radial_xy(
        self,
        mat: Material,
        cx_fp: float,
        cy_fp: float,
        z_center: float,
        angle_deg: float,
        r_start: float,
        r_end: float,
        lug_radius: float,
        *,
        segments: int = 12,
    ) -> None:
        """Add a horizontal radial bayonet lug pointing outward at ``angle_deg`` in world XY."""
        th = math.radians(angle_deg)
        ux, uy = math.cos(th), math.sin(th)
        vx, vy = -uy, ux
        wx, wy = cx_fp, -cy_fp
        b = self._bucket(mat)
        ring0 = []
        ring1 = []
        for i in range(segments):
            phi = 2.0 * math.pi * i / segments
            ca, sa = math.cos(phi) * lug_radius, math.sin(phi) * lug_radius
            ring0.append((wx + r_start * ux + ca * vx, wy + r_start * uy + ca * vy, z_center + sa))
            ring1.append((wx + r_end * ux + ca * vx, wy + r_end * uy + ca * vy, z_center + sa))
        for i in range(segments):
            j = (i + 1) % segments
            b.add_quad_world(ring0[i], ring0[j], ring1[j], ring1[i])
        b.add_poly_world(ring1)
        b.add_poly_world(list(reversed(ring0)))

    def add_gullwing_x(
        self,
        mat: Material,
        body_edge_x_fp: float,
        pad_x_fp: float,
        y_fp: float,
        lead_width: float,
        z_shoulder: float,
        *,
        thickness: float = 0.14,
        foot_len: float = 0.55,
    ) -> None:
        """Add a 3-segment gull-wing SMD lead along +/-X landing at ``(pad_x_fp, y_fp, z=0)``."""
        sign = 1.0 if pad_x_fp >= body_edge_x_fp else -1.0
        hw = lead_width / 2.0
        x_tip = pad_x_fp + sign * (foot_len * 0.45)
        x_heel = pad_x_fp - sign * (foot_len * 0.55)
        x_knee = body_edge_x_fp + sign * max(0.12, abs(x_heel - body_edge_x_fp) * 0.45)
        # 1. Shoulder emerging horizontally from IC body
        self.add_box(
            mat,
            body_edge_x_fp,
            y_fp - hw,
            z_shoulder - thickness,
            x_knee,
            y_fp + hw,
            z_shoulder,
        )
        # 2. Sloped leg from knee down to heel
        b = self._bucket(mat)
        wy0, wy1 = -y_fp - hw, -y_fp + hw
        if sign > 0:
            pts_lo = [
                (x_knee, wy0, z_shoulder - thickness),
                (x_heel, wy0, 0.0),
                (x_heel + thickness * 0.7, wy0, 0.0),
                (x_heel + thickness * 0.7, wy0, thickness),
                (x_knee, wy0, z_shoulder),
            ]
        else:
            pts_lo = [
                (x_knee, wy0, z_shoulder),
                (x_heel - thickness * 0.7, wy0, thickness),
                (x_heel - thickness * 0.7, wy0, 0.0),
                (x_heel, wy0, 0.0),
                (x_knee, wy0, z_shoulder - thickness),
            ]
        pts_hi = [(px, wy1, pz) for px, _, pz in pts_lo]
        b.add_poly_world(pts_lo)
        b.add_poly_world(list(reversed(pts_hi)))
        n = len(pts_lo)
        for i in range(n):
            j = (i + 1) % n
            b.add_quad_world(pts_lo[j], pts_lo[i], pts_hi[i], pts_hi[j])
        # 3. Flat foot resting on SMD pad at Z = 0..thickness
        self.add_box(mat, x_heel, y_fp - hw, 0.0, x_tip, y_fp + hw, thickness)

    def add_gullwing_y(
        self,
        mat: Material,
        x_fp: float,
        body_edge_y_fp: float,
        pad_y_fp: float,
        lead_width: float,
        z_shoulder: float,
        *,
        thickness: float = 0.14,
        foot_len: float = 0.55,
    ) -> None:
        """Add a 3-segment gull-wing SMD lead along +/-Y_fp landing at ``(x_fp, pad_y_fp, z=0)``."""
        sign_fp = 1.0 if pad_y_fp >= body_edge_y_fp else -1.0
        hw = lead_width / 2.0
        y_tip = pad_y_fp + sign_fp * (foot_len * 0.45)
        y_heel = pad_y_fp - sign_fp * (foot_len * 0.55)
        y_knee = body_edge_y_fp + sign_fp * max(0.12, abs(y_heel - body_edge_y_fp) * 0.45)
        # 1. Shoulder emerging horizontally from IC body
        self.add_box(
            mat,
            x_fp - hw,
            body_edge_y_fp,
            z_shoulder - thickness,
            x_fp + hw,
            y_knee,
            z_shoulder,
        )
        # 2. Sloped leg from knee down to heel (note world Y = -y_fp, so world sign = -sign_fp)
        b = self._bucket(mat)
        wx0, wx1 = x_fp - hw, x_fp + hw
        wy_knee, wy_heel = -y_knee, -y_heel
        w_sign = -sign_fp
        if w_sign > 0:
            pts_lo = [
                (wx0, wy_knee, z_shoulder),
                (wx0, wy_heel + thickness * 0.7, thickness),
                (wx0, wy_heel + thickness * 0.7, 0.0),
                (wx0, wy_heel, 0.0),
                (wx0, wy_knee, z_shoulder - thickness),
            ]
        else:
            pts_lo = [
                (wx0, wy_knee, z_shoulder - thickness),
                (wx0, wy_heel, 0.0),
                (wx0, wy_heel - thickness * 0.7, 0.0),
                (wx0, wy_heel - thickness * 0.7, thickness),
                (wx0, wy_knee, z_shoulder),
            ]
        pts_hi = [(wx1, py, pz) for _, py, pz in pts_lo]
        b.add_poly_world(pts_lo)
        b.add_poly_world(list(reversed(pts_hi)))
        n = len(pts_lo)
        for i in range(n):
            j = (i + 1) % n
            b.add_quad_world(pts_lo[j], pts_lo[i], pts_hi[i], pts_hi[j])
        # 3. Flat foot resting on SMD pad at Z = 0..thickness
        self.add_box(mat, x_fp - hw, y_heel, 0.0, x_fp + hw, y_tip, thickness)

    def to_wrl(self) -> str:
        lines = [
            "#VRML V2.0 utf8",
            f"# Generated by scripts/board_3dmodels.py — {self.title}",
            "# Units: 1 VRML unit = 2.54 mm (0.1 inch) for KiCad scale (1 1 1)",
        ]
        for mname in self._order:
            bucket = self._buckets[mname]
            if not bucket.faces:
                continue
            m = bucket.material
            dr, dg, db = m.diffuse
            sr, sg, sb = m.specular
            er, eg, eb = m.emissive
            lines.extend(
                [
                    "Shape {",
                    "  appearance Appearance {",
                    "    material Material {",
                    f"      diffuseColor {_f(dr)} {_f(dg)} {_f(db)}",
                    f"      specularColor {_f(sr)} {_f(sg)} {_f(sb)}",
                    f"      emissiveColor {_f(er)} {_f(eg)} {_f(eb)}",
                    f"      ambientIntensity {_f(m.ambient)}",
                    f"      shininess {_f(m.shininess)}",
                    f"      transparency {_f(m.transparency)}",
                    "    }",
                    "  }",
                    "  geometry IndexedFaceSet {",
                    "    solid FALSE",
                    "    creaseAngle 0.50",
                    "    coord Coordinate {",
                    "      point [",
                ]
            )
            for vx, vy, vz in bucket.verts:
                lines.append(f"        {_f(vx)} {_f(vy)} {_f(vz)},")
            lines.extend(
                [
                    "      ]",
                    "    }",
                    "    coordIndex [",
                ]
            )
            for face in bucket.faces:
                f_str = ", ".join(str(idx) for idx in face)
                lines.append(f"      {f_str}, -1,")
            lines.extend(
                [
                    "    ]",
                    "  }",
                    "}",
                ]
            )
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Parametric Component Family Builders
# ---------------------------------------------------------------------------


def build_chip_resistor(
    name: str,
    length_x: float,
    width_y: float,
    height_z: float,
    term_x: float,
    *,
    glaze_mat: Material = MAT_RES_GLAZE,
) -> str:
    m = VrmlModelBuilder(name)
    hx, hy = length_x / 2.0, width_y / 2.0
    # End caps (tin/silver wrap-around terminations)
    m.add_box(MAT_TIN, -hx, -hy, 0.0, -hx + term_x, hy, height_z)
    m.add_box(MAT_TIN, hx - term_x, -hy, 0.0, hx, hy, height_z)
    # Alumina ceramic core
    m.add_box(MAT_ALUMINA, -hx + term_x, -hy * 0.96, 0.03, hx - term_x, hy * 0.96, height_z * 0.88)
    # Thick-film resistive glaze overcoat on top
    m.add_box(
        glaze_mat,
        -hx + term_x * 0.92,
        -hy * 0.94,
        height_z * 0.88,
        hx - term_x * 0.92,
        hy * 0.94,
        height_z * 0.99,
    )
    return m.to_wrl()


def build_chip_capacitor(
    name: str,
    length_x: float,
    width_y: float,
    height_z: float,
    term_x: float,
    *,
    body_mat: Material = MAT_CAP_TAN,
) -> str:
    m = VrmlModelBuilder(name)
    hx, hy = length_x / 2.0, width_y / 2.0
    m.add_box(MAT_TIN, -hx, -hy, 0.0, -hx + term_x, hy, height_z)
    m.add_box(MAT_TIN, hx - term_x, -hy, 0.0, hx, hy, height_z)
    m.add_box(body_mat, -hx + term_x, -hy * 0.98, 0.02, hx - term_x, hy * 0.98, height_z * 0.98)
    return m.to_wrl()


def build_diode_sod323() -> str:
    m = VrmlModelBuilder("D_SOD-323")
    # Molded body 1.70 x 1.25 mm, Z = 0.06..1.00 mm; Pad 1 (-X = -1.05) is cathode
    m.add_chamfered_box(MAT_IC_BODY, 0.0, 0.0, 0.06, 1.70, 1.25, 1.00, chamfer_xy=0.10, bevel_top=0.08)
    # Gull-wing flat leads to x = +/-1.28 mm
    m.add_gullwing_x(MAT_TIN, -0.85, -1.05, 0.0, 0.34, 0.45, thickness=0.12, foot_len=0.42)
    m.add_gullwing_x(MAT_TIN, 0.85, 1.05, 0.0, 0.34, 0.45, thickness=0.12, foot_len=0.42)
    # Cathode laser band on -X (Pad 1) side
    m.add_box(MAT_IC_MARK, -0.72, -0.54, 1.00, -0.42, 0.54, 1.015)
    return m.to_wrl()


def build_diode_sma() -> str:
    m = VrmlModelBuilder("D_SMA (DO-214AC)")
    # Molded body 4.30 x 2.60 mm, Z = 0.12..2.22 mm; Pad 1 (-X = -2.00) is cathode
    m.add_chamfered_box(MAT_IC_BODY, 0.0, 0.0, 0.12, 4.30, 2.60, 2.22, chamfer_xy=0.22, bevel_top=0.16)
    # J-bend wraparound leads on +/-X
    for sign in (-1.0, 1.0):
        m.add_box(MAT_TIN, sign * 1.55, -0.75, 0.0, sign * 2.55, 0.75, 0.22)
        m.add_box(MAT_TIN, sign * 2.15, -0.75, 0.22, sign * 2.55, 0.75, 1.18)
    # Cathode laser band on -X (Pad 1) side
    m.add_box(MAT_IC_MARK, -1.85, -1.12, 2.22, -1.25, 1.12, 2.24)
    return m.to_wrl()


def build_inductor_srn6045ta() -> str:
    m = VrmlModelBuilder("L_Bourns_SRN6045TA (6.0 x 6.0 x 4.5 mm)")
    # Bottom silver electrodes matching pads at x = +/-2.075, size 1.9 x 4.8 mm
    m.add_box(MAT_TIN, -3.00, -2.40, 0.0, -1.15, 2.40, 0.35)
    m.add_box(MAT_TIN, 1.15, -2.40, 0.0, 3.00, 2.40, 0.35)
    # Semi-shielded octagonal ferrite outer drum + inner copper coil band + top ferrite cap
    m.add_chamfered_box(MAT_FERRITE, 0.0, 0.0, 0.12, 6.00, 6.00, 1.15, chamfer_xy=1.10, bevel_top=0.05)
    m.add_cylinder_z(MAT_COPPER, 0.0, 0.0, 1.10, 3.40, 2.45, segments=24)
    m.add_chamfered_box(MAT_FERRITE, 0.0, 0.0, 1.10, 6.00, 6.00, 4.45, chamfer_xy=1.35, bevel_top=0.14)
    m.add_cylinder_z(MAT_IC_BODY, 0.0, 0.0, 4.45, 4.50, 2.10, segments=24)
    m.add_cylinder_z(MAT_IC_MARK, -1.85, 0.0, 4.45, 4.52, 0.30, segments=14)
    return m.to_wrl()


def build_dfn_10_3x3() -> str:
    m = VrmlModelBuilder("DFN-10-1EP_3x3mm_P0.5mm_EP1.65x2.38mm (LT3045)")
    m.add_chamfered_box(MAT_IC_BODY, 0.0, 0.0, 0.04, 3.00, 3.00, 0.85, chamfer_xy=0.14, bevel_top=0.05)
    # Exposed thermal pad + 10 side-wettable leads
    m.add_box(MAT_TIN, -0.82, -1.19, 0.0, 0.82, 1.19, 0.06)
    for idx in range(5):
        y_fp = -1.00 + idx * 0.50
        m.add_box(MAT_TIN, -1.56, y_fp - 0.125, 0.0, -1.20, y_fp + 0.125, 0.24)
        m.add_box(MAT_TIN, 1.20, y_fp - 0.125, 0.0, 1.56, y_fp + 0.125, 0.24)
    # Pin-1 dot near (-1.45, -1.00)
    m.add_cylinder_z(MAT_IC_MARK, -0.98, -0.98, 0.85, 0.865, 0.20, segments=16)
    return m.to_wrl()


def build_qfn_28_4x4() -> str:
    m = VrmlModelBuilder("QFN-28_4x4mm_P0.5mm (STM32G031G8U6 UFQFN-28)")
    m.add_chamfered_box(MAT_IC_BODY, 0.0, 0.0, 0.03, 4.00, 4.00, 0.60, chamfer_xy=0.16, bevel_top=0.05)
    for idx in range(7):
        off = -1.50 + idx * 0.50
        # West (Pins 1..7) & East (Pins 15..21)
        m.add_box(MAT_TIN, -2.06, off - 0.125, 0.0, -1.65, off + 0.125, 0.20)
        m.add_box(MAT_TIN, 1.65, off - 0.125, 0.0, 2.06, off + 0.125, 0.20)
        # South (Pins 8..14) & North (Pins 22..28)
        m.add_box(MAT_TIN, off - 0.125, 1.65, 0.0, off + 0.125, 2.06, 0.20)
        m.add_box(MAT_TIN, off - 0.125, -2.06, 0.0, off + 0.125, -1.65, 0.20)
    # Pin-1 laser dot at North-West corner near Pad 1 (-1.998, -1.50)
    m.add_cylinder_z(MAT_IC_MARK, -1.35, -1.35, 0.60, 0.615, 0.24, segments=16)
    return m.to_wrl()


def build_lqfp_64_10x10() -> str:
    """JEDEC MS-026 LQFP-64 10x10 mm P0.50 mm gull-wing package (STM32G431RBT6)."""
    m = VrmlModelBuilder("LQFP-64_10x10mm_P0.5mm (STM32G431RBT6)")
    z_bot, z_top = 0.10, 1.50
    m.add_chamfered_box(MAT_IC_BODY, 0.0, 0.0, z_bot, 10.00, 10.00, z_top, chamfer_xy=0.40, bevel_top=0.12)
    z_sh = 0.78
    for i in range(16):
        off = -3.75 + i * 0.50
        m.add_gullwing_x(MAT_TIN, -5.00, -5.675, off, 0.22, z_sh, thickness=0.13, foot_len=0.60)
        m.add_gullwing_x(MAT_TIN, 5.00, 5.675, off, 0.22, z_sh, thickness=0.13, foot_len=0.60)
        m.add_gullwing_y(MAT_TIN, off, -5.00, -5.675, 0.22, z_sh, thickness=0.13, foot_len=0.60)
        m.add_gullwing_y(MAT_TIN, off, 5.00, 5.675, 0.22, z_sh, thickness=0.13, foot_len=0.60)
    # Molded Pin-1 corner dimple near Pad 1 (-5.675, -3.75) + ST laser label bar
    m.add_cylinder_z(MAT_IC_MARK, -3.75, -3.75, z_top, z_top + 0.02, 0.38, segments=18)
    m.add_box(MAT_IC_MARK, -2.50, -0.75, z_top, 2.60, 0.75, z_top + 0.015)
    return m.to_wrl()


def build_crystal_3225_4pin() -> str:
    """3.2 x 2.5 x 0.75 mm 4-pad seam-sealed SMD quartz crystal (25.000 MHz)."""
    m = VrmlModelBuilder("Crystal_SMD_3225-4Pin_3.2x2.5mm")
    for sx in (-1.10, 1.10):
        for sy in (-0.85, 0.85):
            m.add_box(MAT_GOLD, sx - 0.48, sy - 0.38, 0.0, sx + 0.48, sy + 0.38, 0.10)
    m.add_chamfered_box(MAT_IC_BODY, 0.0, 0.0, 0.04, 3.20, 2.50, 0.50, chamfer_xy=0.16, bevel_top=0.02)
    m.add_chamfered_box(MAT_NICKEL, 0.0, 0.0, 0.50, 3.04, 2.34, 0.76, chamfer_xy=0.18, bevel_top=0.04)
    # Pin-1 laser dot near Pad 1 (-1.10, +0.85)
    m.add_cylinder_z(MAT_IC_BODY, -1.05, 0.72, 0.76, 0.775, 0.18, segments=14)
    return m.to_wrl()


def build_usb_c_hro_type_c_31_m_12() -> str:
    """HRO TYPE-C-31-M-12 16-pin USB 2.0 Type-C receptacle (8.94 x 7.30 x 3.26 mm)."""
    m = VrmlModelBuilder("USB_C_Receptacle_HRO_TYPE-C-31-M-12")
    # Outer drawn stainless-steel shield shell (x = -4.47..+4.47, y = -3.65..+3.65, Z = 0.04..3.26 mm)
    # Rear molded black LCP insulator block + hollow open front mating cavity facing +y_fp (+3.65)
    m.add_chamfered_box(MAT_NICKEL, 0.0, -2.25, 0.04, 8.94, 2.80, 3.26, chamfer_xy=0.65, bevel_top=0.10)
    # Bottom, top, left, and right stainless shell walls framing the +y_fp mating opening (-0.85..+3.65)
    m.add_box(MAT_NICKEL, -4.15, -0.95, 0.04, 4.15, 3.65, 0.32)
    m.add_box(MAT_NICKEL, -4.15, -0.95, 2.98, 4.15, 3.65, 3.26)
    m.add_box(MAT_NICKEL, -4.47, -0.95, 0.32, -4.15, 3.65, 2.98)
    m.add_box(MAT_NICKEL, 4.15, -0.95, 0.32, 4.47, 3.65, 2.98)
    # Internal black LCP mid-tongue + gold contact fingers inside mouth
    m.add_box(MAT_PLASTIC_BLK, -3.35, -1.10, 1.35, 3.35, 2.95, 1.95)
    for px in (-2.75, -2.05, -1.35, -0.65, 0.0, 0.65, 1.35, 2.05, 2.75):
        m.add_box(MAT_GOLD, px - 0.14, -0.90, 1.95, px + 0.14, 2.75, 2.02)
        m.add_box(MAT_GOLD, px - 0.14, -0.90, 1.28, px + 0.14, 2.75, 1.35)
    # 4 THT stainless shield retention tabs at (+/-4.32, -3.13) and (+/-4.32, +1.05)
    for sx in (-4.32, 4.32):
        m.add_box(MAT_TIN, sx - 0.22, -3.75, -1.60, sx + 0.22, -2.50, 0.20)
        m.add_box(MAT_TIN, sx - 0.22, 0.55, -1.60, sx + 0.22, 1.55, 0.20)
    # 2 black LCP positioning pegs into Ø0.65 mm NPTH holes at (+/-2.89, -2.60)
    for sx in (-2.89, 2.89):
        m.add_cylinder_z(MAT_PLASTIC_BLK, sx, -2.60, -1.10, 0.10, 0.28, segments=12)
    # 12 rear SMD gold signal leads at y_fp = -4.045
    for px, pw in (
        (-3.25, 0.45),
        (-2.45, 0.45),
        (-1.75, 0.22),
        (-1.25, 0.22),
        (-0.75, 0.22),
        (-0.25, 0.22),
        (0.25, 0.22),
        (0.75, 0.22),
        (1.25, 0.22),
        (1.75, 0.22),
        (2.45, 0.45),
        (3.25, 0.45),
    ):
        m.add_box(MAT_GOLD, px - pw * 0.5, -4.65, 0.0, px + pw * 0.5, -3.45, 0.18)
    return m.to_wrl()


def build_usb_a_molex_105057_vertical() -> str:
    """Molex 105057-0001 vertical THT USB 2.0 Type-A receptacle (14.68 x 7.25 x 10.50 mm over the guide lips, 3-tab shield)."""
    m = VrmlModelBuilder("USB_A_Molex_105057_Vertical")
    # Molded black LCP lower insulator base inside F.Fab (-3.05..+10.05 x -4.76..+0.96, Z = 0.05..2.80 mm)
    m.add_box(MAT_PLASTIC_BLK, -2.75, -4.46, 0.05, 9.75, 0.66, 2.80)
    # Drawn nickel-plated steel vertical shroud walls (Z = 0.05..10.20 mm) framing top-entry mating opening
    m.add_box(MAT_NICKEL, -3.05, -4.76, 0.05, 10.05, -4.44, 10.20)  # North (-y_fp) shell wall
    m.add_box(MAT_NICKEL, -3.05, 0.64, 0.05, 10.05, 0.96, 10.20)    # South (+y_fp) shell wall
    m.add_box(MAT_NICKEL, -3.05, -4.44, 0.05, -2.73, 0.64, 10.20)   # West (-x_fp) shell wall
    m.add_box(MAT_NICKEL, 9.73, -4.44, 0.05, 10.05, 0.64, 10.20)    # East (+x_fp) shell wall
    # Flared top guide lips around the vertical USB Type-A entry mouth (Z = 10.20..10.50 mm)
    # Lip outer envelope from Molex SD-105057-001 sheet 1: 14.68 x 7.25 mm plan, centered on the shell
    # (x = -3.84..10.84, y = -5.525..1.725), with the lip inner edge on the shell walls.
    m.add_box(MAT_NICKEL, -3.84, -5.525, 10.20, 10.84, -4.44, 10.50)
    m.add_box(MAT_NICKEL, -3.84, 0.64, 10.20, 10.84, 1.725, 10.50)
    m.add_box(MAT_NICKEL, -3.84, -4.44, 10.20, -2.73, 0.64, 10.50)
    m.add_box(MAT_NICKEL, 9.73, -4.44, 10.20, 10.84, 0.64, 10.50)
    # Upright black LCP contact tongue along the +y_fp (pins 1..4) wall with 4 gold leaf contacts facing -y_fp cavity
    m.add_box(MAT_PLASTIC_BLK, -1.25, -1.45, 2.80, 8.25, 0.55, 9.55)
    for px in (0.0, 2.5, 4.5, 7.0):
        m.add_box(MAT_GOLD, px - 0.35, -1.56, 3.20, px + 0.35, -1.45, 9.10)
        # 4 THT solder tails protruding 2.80 mm below PCB at y_fp = 0.0
        m.add_box(MAT_TIN, px - 0.30, -0.22, -2.80, px + 0.30, 0.22, 0.15)
    # 3 THT shield retention tabs project 3.80 mm below the seating plane (Molex SD-105057-001), signal tails 2.80 mm
    # 3 beveled tripod THT shield retention tabs at (-3.07, -0.60), (3.50, -4.78), and (10.07, -0.60)
    for sx, sy, hx, hy in (
        (-3.07, -0.60, 0.25, 0.95),
        (3.50, -4.78, 0.95, 0.25),
        (10.07, -0.60, 0.25, 0.95),
    ):
        m.add_box(MAT_TIN, sx - hx, sy - hy, -3.80, sx + hx, sy + hy, 0.25)
    return m.to_wrl()


def build_gullwing_ic(
    name: str,
    body_w_x: float,
    body_h_y: float,
    z_bot: float,
    z_top: float,
    pad_x_abs: float,
    lead_ys_west: list[float],
    lead_ys_east: list[float],
    lead_w: float,
    pin1_xy_fp: tuple[float, float],
    pin1_r: float = 0.22,
) -> str:
    m = VrmlModelBuilder(name)
    m.add_chamfered_box(
        MAT_IC_BODY,
        0.0,
        0.0,
        z_bot,
        body_w_x,
        body_h_y,
        z_top,
        chamfer_xy=min(0.18, body_w_x * 0.08),
        bevel_top=min(0.10, (z_top - z_bot) * 0.12),
    )
    z_sh = z_bot + (z_top - z_bot) * 0.48
    hx = body_w_x / 2.0
    foot_l = max(0.38, (pad_x_abs - hx) * 0.85)
    for y_fp in lead_ys_west:
        m.add_gullwing_x(MAT_TIN, -hx, -pad_x_abs, y_fp, lead_w, z_sh, thickness=0.13, foot_len=foot_l)
    for y_fp in lead_ys_east:
        m.add_gullwing_x(MAT_TIN, hx, pad_x_abs, y_fp, lead_w, z_sh, thickness=0.13, foot_len=foot_l)
    m.add_cylinder_z(MAT_IC_MARK, pin1_xy_fp[0], pin1_xy_fp[1], z_top, z_top + 0.015, pin1_r, segments=16)
    return m.to_wrl()


def build_relay_crf03_1a() -> str:
    """Nominal 8.60 x 4.40 x 3.60 mm 10-terminal Non-BGA Standex CRF03-1A."""
    m = VrmlModelBuilder("Relay_Reed_Coaxial_CRF03-1A")
    # Alumina ceramic base (0..1.75 mm) recessed 0.015 mm behind gold wrap-around castellations
    m.add_box(MAT_ALUMINA, -4.285, -2.185, 0.01, 4.285, 2.185, 1.75)
    # 10 gold wrap-around castellations / bottom pads matching Standex CRF Rev 03 pp. 2-3:
    # End faces (+/-4.30 mm): corner shields (1, 4, 6, 9) and center switch contacts (10, 5)
    for sx in (-1.0, 1.0):
        x0, x1 = (sx * 3.35, sx * 4.30) if sx > 0 else (sx * 4.30, sx * 3.35)
        m.add_box(MAT_GOLD, x0, -2.20, 0.0, x1, -1.24, 1.74)
        m.add_box(MAT_GOLD, x0, -0.68, 0.0, x1, 0.68, 1.74)
        m.add_box(MAT_GOLD, x0, 1.24, 0.0, x1, 2.20, 1.74)
    # +y_fp (South) side face: non-polarized 3.0 V coil castellations (Pins 2 & 3 at x = -/+1.20 mm)
    for cx in (-1.20, 1.20):
        m.add_box(MAT_GOLD, cx - 0.44, 1.15, 0.0, cx + 0.44, 2.20, 1.74)
        # -y_fp (North) underside coaxial shield contacts (Pins 8 & 7 at x = -/+1.20, y = -1.50 mm)
        m.add_cylinder_z(MAT_GOLD, cx, -1.50, 0.0, 0.08, 0.44, segments=16)
    # Dark thermoset overmold cap (1.75..3.595 mm) + Pin-1 top laser mark at (-3.55, +1.45)
    m.add_chamfered_box(
        MAT_IC_BODY, 0.0, 0.0, 1.75, 8.60, 4.40, CRF03_NOMINAL_HEIGHT_MM - 0.004,
        chamfer_xy=0.08, bevel_top=0.06,
    )
    m.add_cylinder_z(
        MAT_IC_MARK, -3.55, 1.45, CRF03_NOMINAL_HEIGHT_MM - 0.004, CRF03_NOMINAL_HEIGHT_MM, 0.28, segments=16
    )
    return m.to_wrl()


def build_relay_schrack_ryii() -> str:
    """TE / Schrack RY612005 1-Form-C THT gold-contact relay (fab -1.9..26.6 x -8.85..1.25, H=12.3 mm)."""
    m = VrmlModelBuilder("Relay_1-Form-C_Schrack-RYII_RM3.2mm (TE RY612005)")
    # Dark base skirt + classic Schrack orange housing
    m.add_box(MAT_PLASTIC_BLK, -1.90, -8.85, 0.05, 26.60, 1.25, 1.20)
    m.add_chamfered_box(MAT_RELAY_ORG, 12.35, -3.80, 1.20, 28.40, 10.05, 12.30, chamfer_xy=0.40, bevel_top=0.25)
    # White laser datasheet label strip on top + coil end indicator bar near A1/A2 (x=0)
    m.add_box(MAT_IC_MARK, 2.20, -7.20, 12.30, 16.50, -0.40, 12.33)
    m.add_box(MAT_PLASTIC_BLK, -0.60, -7.60, 12.30, 0.80, 0.00, 12.33)
    # 5 THT pins protruding through PCB
    for px, py in ((0.0, 0.0), (0.0, -7.62), (22.10, 0.0), (18.90, -7.62), (25.30, -7.62)):
        m.add_cylinder_z(MAT_TIN, px, py, -3.20, 0.10, 0.42, segments=14)
    return m.to_wrl()


def build_sma_vertical(name: str, *, is_smt: bool) -> str:
    """Vertical gold-plated Virgin-PTFE SMA jack (Samtec SMA-J-P-H-ST-SM1 SMT or Amphenol 132134 THT)."""
    m = VrmlModelBuilder(name)
    if is_smt:
        # 4 corner gold SMT legs at (+/-2.575, +/-2.575), elevating flange to Z = 0.85..2.05 mm
        for sx in (-2.575, 2.575):
            for sy in (-2.575, 2.575):
                m.add_box(MAT_GOLD, sx - 0.80, sy - 0.80, 0.0, sx + 0.80, sy + 0.80, 0.90)
        m.add_cylinder_z(MAT_GOLD, 0.0, 0.0, 0.0, 0.95, 0.635, segments=18)
        m.add_tube_z(MAT_PTFE, 0.0, 0.0, 0.35, 0.90, 0.64, 2.05, segments=24)
        z_flange0, z_flange1, z_top = 0.90, 2.10, 9.65
    else:
        # Flush square gold flange at Z = 0..1.60 mm + 4 corner THT posts (+/-2.54, +/-2.54) + center pin
        for sx in (-2.54, 2.54):
            for sy in (-2.54, 2.54):
                m.add_box(MAT_GOLD, sx - 0.62, sy - 0.62, -3.20, sx + 0.62, sy + 0.62, 0.05)
        m.add_cylinder_z(MAT_GOLD, 0.0, 0.0, -3.20, 0.10, 0.635, segments=18)
        z_flange0, z_flange1, z_top = 0.0, 1.60, 9.50

    # Square 6.35 x 6.35 mm gold base flange
    m.add_chamfered_box(MAT_GOLD, 0.0, 0.0, z_flange0, 6.35, 6.35, z_flange1, chamfer_xy=0.45, bevel_top=0.10)
    # 1/4-36 UNS threaded gold outer barrel (hollow tube D_in = 4.15 mm, D_out = 5.90..6.28 mm)
    m.add_tube_z(MAT_GOLD, 0.0, 0.0, z_flange1, z_top, 2.08, 2.95, segments=28)
    z_th = z_flange1 + 1.10
    while z_th < z_top - 0.55:
        m.add_tube_z(MAT_GOLD, 0.0, 0.0, z_th, z_th + 0.36, 2.94, 3.16, segments=28)
        z_th += 0.72
    # Virgin-PTFE white dielectric cylinder inside barrel + hollow gold female center socket
    m.add_tube_z(MAT_PTFE, 0.0, 0.0, z_flange1, z_top - 0.35, 0.68, 2.07, segments=24)
    m.add_tube_z(MAT_GOLD, 0.0, 0.0, z_flange1, z_top - 0.25, 0.42, 0.67, segments=20)
    return m.to_wrl()


def _add_trb_female_barrel_z(
    m: VrmlModelBuilder,
    z_base: float,
    z_tip: float,
    z_lugs: float,
) -> None:
    """Add a concentric 3-lug TRB female bayonet receptacle barrel between ``z_base`` and ``z_tip``."""
    za, zb = min(z_base, z_tip), max(z_base, z_tip)
    inset = 0.45 if z_tip > z_base else -0.45
    z_ptfe = z_tip - inset * 1.3
    z_guard = z_tip - inset * 0.8
    z_center = z_tip - inset * 1.0
    # Smooth 3-bayonet nickel outer triaxial barrel (OD = 9.65 mm = 0.380 in)
    m.add_tube_z(MAT_NICKEL, 0.0, 0.0, za, zb, 3.95, 4.825, segments=32)
    # 3 radial bayonet lugs at 120 deg intervals (90, 210, 330 deg)
    for ang in (90.0, 210.0, 330.0):
        m.add_cylinder_radial_xy(MAT_NICKEL, 0.0, 0.0, z_lugs, ang, 4.65, 5.95, 0.78, segments=14)
    # Outer Virgin-PTFE dielectric sleeve (between outer shell and driven guard tube)
    m.add_tube_z(MAT_PTFE, 0.0, 0.0, min(z_base, z_ptfe), max(z_base, z_ptfe), 2.75, 3.94, segments=28)
    # Driven-Guard inner tubular gold contact (D_out = 5.48 mm, D_in = 4.30 mm)
    m.add_tube_z(MAT_GOLD, 0.0, 0.0, min(z_base, z_guard), max(z_base, z_guard), 2.15, 2.74, segments=28)
    # Inner Virgin-PTFE dielectric cylinder (between driven guard and center signal socket)
    m.add_tube_z(MAT_PTFE, 0.0, 0.0, min(z_base, z_ptfe), max(z_base, z_ptfe), 0.88, 2.14, segments=24)
    # Center signal gold female receptacle contact
    m.add_tube_z(MAT_GOLD, 0.0, 0.0, min(z_base, z_center), max(z_base, z_center), 0.45, 0.87, segments=20)


def build_triax_trompeter_cbj70(name: str = "Triax_Trompeter_CBJ70") -> str:
    """Cinch/Trompeter CBJ70 3-lug TRB vertical through-hole PCB triaxial jack."""
    m = VrmlModelBuilder(name)
    # 1. Four 0.33 mm (0.013 in) solder-rinse standoff bosses + 12.70 mm (0.500 in) cylindrical lower body
    for sx in (-3.81, 3.81):
        for sy in (-3.81, 3.81):
            m.add_cylinder_z(MAT_NICKEL, sx, sy, 0.0, 0.33, 1.15, segments=16)
            # Outer shield THT mounting legs (Pad 3, D = 1.60 mm, L = 3.96 mm below board)
            m.add_cylinder_z(MAT_NICKEL, sx, sy, -3.96, 0.33, 0.78, segments=16)
    m.add_cylinder_z(MAT_NICKEL, 0.0, 0.0, 0.33, 10.64, 6.35, segments=32)
    # Bottom Virgin-PTFE insulator disc recessed in base + gold Center (Pad 1) & Driven-Guard (Pad 2) THT pins
    m.add_cylinder_z(MAT_PTFE, 0.0, 0.0, 0.25, 0.35, 3.30, segments=24)
    m.add_cylinder_z(MAT_GOLD, 0.0, 0.0, -3.96, 0.35, 0.72, segments=18)
    m.add_cylinder_z(MAT_GOLD, 0.0, -2.54, -3.96, 0.35, 0.72, segments=18)
    # 2. Upper 9.65 mm (0.380 in) 3-lug TRB female bayonet barrel above flat 90-deg enclosure stop shoulder (Z=10.64..21.44)
    _add_trb_female_barrel_z(m, 10.64, 21.44, 17.00)
    return m.to_wrl()


def build_triax_bulkhead_bj78(name: str = "Triax_Bulkhead_BJ78") -> str:
    """Cinch/Trompeter BJ78 passive female-to-female 3-lug PTFE triaxial bulkhead feed-thru (32.77 mm OAL)."""
    m = VrmlModelBuilder(name)
    # 1. Exterior (+Z, F.Cu side): 18.54 mm (0.730 in) circular bulkhead flange + 3-lug TRB barrel (Z = 0..13.08 mm)
    m.add_cylinder_z(MAT_NICKEL, 0.0, 0.0, 0.0, 2.30, 9.27, segments=32)
    _add_trb_female_barrel_z(m, 2.30, 13.08, 8.70)

    # 2. Through-cutout 1/2-28 UNEF threaded barrel (Z = -6.20..0.05) + B.Cu lockwasher & 9/16" (14.27 mm AF) hex nut
    m.add_tube_z(MAT_NICKEL, 0.0, 0.0, -6.20, 0.05, 4.00, 6.20, segments=28)
    m.add_tube_z(MAT_NICKEL, 0.0, 0.0, -2.20, -1.60, 6.25, 7.95, segments=28)  # Internal-tooth lockwasher on B.Cu
    m.add_cylinder_z(MAT_NICKEL, 0.0, 0.0, -5.40, -2.20, 8.24, segments=6)  # 9/16" rear hex panel nut (16.48 mm AC)

    # 3. Interior (-Z, B.Cu side): symmetric 3-lug TRB female bayonet barrel (Z = -5.40..-19.69 mm; 32.77 mm total OAL)
    _add_trb_female_barrel_z(m, -5.40, -19.69, -15.30)
    return m.to_wrl()


def build_phoenix_1825750() -> str:
    """Clearance model of the vertical 1825750 and the mated 1825378 plug."""
    m = VrmlModelBuilder("Phoenix_ICV_2.5_8-GF-5.08_1825750 (mated with 1825378)")
    # Model +Z points out of the mounting face. KiCad flips a B.Cu part about X, so
    # model Y is the negative of the footprint-local Y that the board shows. The
    # housing is written mirrored so it lands on the footprint's own B.Fab outline
    # (footprint-local Y -3.90..+6.30, mated plug out to +11.10).
    # Phoenix dimensioned drawing, p. 3: 19 mm receptacle, 29.9 mm mated stack.
    m.add_box(MAT_PHOENIX_GRN, -21.07, -6.30, 0.00, 21.07, 3.90, 19.00)
    m.add_box(MAT_PHOENIX_GRN, -21.07, -11.10, 19.00, 21.07, 3.90, 29.90)
    for x in (-22.86, 22.86):
        m.add_box(MAT_PHOENIX_GRN, x - 2.52, -2.50, 0.00, x + 2.52, 2.50, 10.70)
        m.add_cylinder_z(MAT_NICKEL, x, 0.00, 10.70, 19.00, 1.45, segments=16)
    for pin in range(8):
        x = (pin - 3.5) * 5.08
        for y in (-2.54, 2.54):
            m.add_box(MAT_TIN, x - 0.60, y - 0.25, -3.60, x + 0.60, y + 0.25, 0.00)
    return m.to_wrl()


def build_phoenix_1758076() -> str:
    """Phoenix Contact 1758076 (MSTBV 2,5/ 8-G-5,08) vertical 8-pos pin header on B.Cu.

    Dimensioned drawing (ph1758076.pdf, p. 5): 40.64 mm width (a + 5.08), 8.60 mm depth
    (4.80 mm latch-lip side + 3.80 mm flat back side), 12.00 mm shroud height, 3.90 mm
    solder pins. Because VrmlModelBuilder maps y_arg -> Y_vrml = -y_arg and KiCad flips
    a B.Cu model by Rx(180 deg) (pcb_y = placement_y + Y_vrml_mm = placement_y - y_arg),
    passing y_arg in [-3.80, +4.80] lands the 4.80 mm latch wall on B.Fab Y = -4.80 mm
    (-Y_pcb, toward the CBJ70 triax jacks) and the 3.80 mm flat wall on B.Fab Y = +3.80 mm.
    """
    m = VrmlModelBuilder("Phoenix_MSTBV_2.5_8-G-5,08_1758076")
    # Solid green polyamide base (z = 0..3.80 mm) + U-shroud walls (z = 3.80..12.00 mm)
    m.add_box(MAT_PHOENIX_GRN, -20.32, -3.80, 0.00, 20.32, 4.80, 3.80)
    m.add_box(MAT_PHOENIX_GRN, -20.32, -3.80, 3.80, 20.32, -2.50, 12.00)  # +Y_pcb flat back wall
    m.add_box(MAT_PHOENIX_GRN, -20.32, 3.40, 3.80, 20.32, 4.40, 12.00)    # -Y_pcb latch shroud wall
    m.add_box(MAT_PHOENIX_GRN, -20.32, 4.40, 9.80, 20.32, 4.80, 12.00)    # -Y_pcb outer latch lip
    m.add_box(MAT_PHOENIX_GRN, -20.32, -2.50, 3.80, -19.10, 3.40, 12.00)  # West end wall
    m.add_box(MAT_PHOENIX_GRN, 19.10, -2.50, 3.80, 20.32, 3.40, 12.00)    # East end wall
    for pin in range(8):
        x = (pin - 3.5) * 5.08
        m.add_box(MAT_TIN, x - 0.50, -0.50, -3.90, x + 0.50, 0.50, 11.50)
    return m.to_wrl()


def build_lug_chassis_m3() -> str:
    """Plated M3 screw-lug terminal for Keithley CA-186-1 4 mm safety banana LO-to-Chassis ground lead."""
    m = VrmlModelBuilder("Lug_Chassis_M3_4mm")
    # Crimped gold/brass M3 ring lug on F.Cu + star washer + M3 pan-head machine screw & B.Cu hex nut
    m.add_tube_z(MAT_GOLD, 0.0, 0.0, 0.0, 0.80, 1.65, 2.80, segments=24)
    m.add_box(MAT_GOLD, -1.40, 2.20, 0.0, 1.40, 5.20, 0.80)
    m.add_cylinder_z(MAT_NICKEL, 0.0, 0.0, 0.80, 3.00, 2.75, segments=20)
    m.add_cylinder_z(MAT_NICKEL, 0.0, 0.0, -3.80, 0.80, 1.45, segments=16)
    m.add_cylinder_z(MAT_NICKEL, 0.0, 0.0, -3.40, -1.60, 3.10, segments=6)
    return m.to_wrl()


def build_mezzanine_70ds_receptacle(stack_mm: float = 3.0) -> str:
    """HCTL HC-PBB40C-70DS-0.4V-{3.0,4.0}-02 70-pin 0.40 mm-pitch mezzanine receptacle."""
    is_4mm = abs(stack_mm - 4.0) < 0.05
    stem = (
        "CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-4.0-02"
        if is_4mm
        else "CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-3.0-02"
    )
    x_half = 8.30 if is_4mm else 7.80
    x_end_in = 7.12
    z_base = 1.15 if is_4mm else 0.75
    z_top = 3.85 if is_4mm else 2.85
    z_island = 3.55 if is_4mm else 2.55
    z_mark = 3.88 if is_4mm else 2.88
    z_pin = 3.60 if is_4mm else 2.60
    m = VrmlModelBuilder(stem)
    # Outer LCP receptacle frame with recessed mating trough
    m.add_box(MAT_LCP_CREAM, -x_half, -1.44 if is_4mm else -1.62, 0.05, x_half, 1.44 if is_4mm else 1.62, z_base)
    # North & South outer walls
    y_out = 1.44 if is_4mm else 1.62
    m.add_box(MAT_LCP_CREAM, -x_half, -y_out, z_base, x_half, -1.08, z_top)
    m.add_box(MAT_LCP_CREAM, -x_half, 1.08, z_base, x_half, y_out, z_top)
    # West & East end walls
    m.add_box(MAT_LCP_CREAM, -x_half, -1.08, z_base, -x_end_in, 1.08, z_top)
    m.add_box(MAT_LCP_CREAM, x_end_in, -1.08, z_base, x_half, 1.08, z_top)
    # Center polarization island inside trough
    m.add_box(MAT_LCP_CREAM, -6.75, -0.34, z_base, 6.75, 0.34, z_island)
    # Pin-1 orientation marker on South-West corner (-6.80, +1.54)
    m.add_box(MAT_PLASTIC_BLK, -7.75, 0.85, z_top, -7.15, min(1.58, y_out), z_mark)
    # 70 gold-plated 0.40 mm-pitch contacts (35 per row at x = -6.80 .. +6.80)
    for i in range(35):
        px = -6.80 + i * 0.40
        for sy in (-1.0, 1.0):
            m.add_box(MAT_GOLD, px - 0.08, sy * 1.18, 0.0, px + 0.08, sy * 1.89 if is_4mm else sy * 1.88, 0.16)
            m.add_box(MAT_GOLD, px - 0.07, sy * 0.98, 0.16, px + 0.07, sy * 1.18, z_pin)
    return m.to_wrl()


def build_mezzanine_70dp_plug() -> str:
    """HCTL HC-PBB40C-70DP-0.4V-02 74-joint (70 signal + 4 MP) 0.40 mm-pitch COB mezzanine plug."""
    m = VrmlModelBuilder("CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02")
    # LCP plug base (15.00 x 2.36 mm) + twin mating ridges that insert into 70DS trough
    m.add_box(MAT_LCP_CREAM, -7.50, -1.18, 0.05, 7.50, 1.18, 0.65)
    m.add_box(MAT_LCP_CREAM, -7.05, -0.96, 0.65, 7.05, -0.40, 2.15)
    m.add_box(MAT_LCP_CREAM, -7.05, 0.40, 0.65, 7.05, 0.96, 2.15)
    m.add_box(MAT_LCP_CREAM, -7.05, -0.40, 0.65, -6.70, 0.40, 2.15)
    m.add_box(MAT_LCP_CREAM, 6.70, -0.40, 0.65, 7.05, 0.40, 2.15)
    m.add_box(MAT_PLASTIC_BLK, -7.45, 0.65, 0.65, -7.05, 1.14, 0.68)
    # 70 signal contacts landing on y = +/-1.355 mm (size 0.20 x 0.66 mm -> y = 1.025..1.685)
    for i in range(35):
        px = -6.80 + i * 0.40
        for sy in (-1.0, 1.0):
            m.add_box(MAT_GOLD, px - 0.08, sy * 1.03, 0.0, px + 0.08, sy * 1.68, 0.16)
            m.add_box(MAT_GOLD, px - 0.07, sy * 0.88, 0.16, px + 0.07, sy * 1.03, 2.02)
    # 4 SMT metal hold-down anchor nails (MP) at (+/-7.276, +/-1.355), size 0.35 x 0.66 mm
    for mx in (-7.276, 7.276):
        for sy in (-1.0, 1.0):
            m.add_box(MAT_GOLD, mx - 0.16, sy * 1.03, 0.0, mx + 0.16, sy * 1.68, 0.22)
            m.add_box(MAT_GOLD, mx - 0.14, sy * 0.88, 0.22, mx + 0.14, sy * 1.18, 0.95)
    return m.to_wrl()


def build_teensy_41_socketed() -> str:
    """Socketed PJRC Teensy 4.1 daughterboard on 2 x Samtec SSW-124-01-G-S female socket strips."""
    m = VrmlModelBuilder("Teensy_4.1_Socket (Socketed PJRC Teensy 4.1 Module)")
    # 1. 2 x 24-pin 2.54 mm female socket strips at x_fp = +/-7.62, y_fp = -29.21..+29.21, Z = 0..8.5 mm
    for sx in (-7.62, 7.62):
        m.add_box(MAT_PLASTIC_BLK, sx - 1.25, -30.48, 0.0, sx + 1.25, 30.48, 8.50)
        for i in range(24):
            py = -29.21 + i * 2.54
            # THT solder tail below board + gold contact entry + male header pin into Teensy PCB
            m.add_box(MAT_TIN, sx - 0.32, py - 0.32, -3.00, sx + 0.32, py + 0.32, 0.10)
            m.add_box(MAT_GOLD, sx - 0.34, py - 0.34, 8.50, sx + 0.34, py + 0.34, 13.40)
            m.add_box(MAT_PLASTIC_BLK, sx - 1.22, py - 1.22, 8.50, sx + 1.22, py + 1.22, 11.00)
    # Interior VUSB pin (pad 49 at x_fp = 5.08, y_fp = -26.67)
    m.add_box(MAT_TIN, 5.08 - 0.30, -26.67 - 0.30, -3.00, 5.08 + 0.30, -26.67 + 0.30, 0.10)

    # 2. Teensy 4.1 dark-green PCB (17.78 x 60.96 x 1.60 mm at Z = 11.00..12.60 mm)
    z_pcb0, z_pcb1 = 11.00, 12.60
    m.add_box(MAT_TEENSY_PCB, -8.89, -30.48, z_pcb0, 8.89, 30.48, z_pcb1)
    for sx in (-7.62, 7.62):
        for i in range(24):
            py = -29.21 + i * 2.54
            m.add_cylinder_z(MAT_GOLD, sx, py, z_pcb0 - 0.02, z_pcb1 + 0.02, 0.82, segments=12)

    # 3. Micro-USB stainless receptacle overhanging top edge (y_fp = -31.8..-26.0)
    m.add_chamfered_box(MAT_NICKEL, 0.0, -28.90, z_pcb1, 7.60, 5.80, z_pcb1 + 2.75, chamfer_xy=0.35, bevel_top=0.12)
    m.add_box(MAT_PLASTIC_BLK, -2.90, -31.85, z_pcb1 + 0.45, 2.90, -31.50, z_pcb1 + 2.25)

    # 4. NXP MIMXRT1062DVJ6B 10 x 10 mm BGA processor + laser marking
    m.add_chamfered_box(MAT_IC_BODY, 0.0, -4.50, z_pcb1, 10.00, 10.00, z_pcb1 + 1.15, chamfer_xy=0.30, bevel_top=0.08)
    m.add_cylinder_z(MAT_IC_MARK, -3.60, -8.10, z_pcb1 + 1.15, z_pcb1 + 1.17, 0.40, segments=16)
    m.add_box(MAT_IC_MARK, -2.60, -5.30, z_pcb1 + 1.15, 2.80, -3.70, z_pcb1 + 1.165)

    # 5. Supporting Teensy 4.1 ICs (Ethernet PHY QFN, Flash SOIC-8, crystals, tactile prog button, MicroSD slot)
    m.add_chamfered_box(MAT_IC_BODY, -2.40, -18.50, z_pcb1, 5.00, 5.00, z_pcb1 + 0.85, chamfer_xy=0.20, bevel_top=0.05)
    m.add_chamfered_box(MAT_IC_BODY, 2.20, 6.20, z_pcb1, 4.00, 5.00, z_pcb1 + 1.25, chamfer_xy=0.18, bevel_top=0.06)
    m.add_box(MAT_NICKEL, 3.20, -16.80, z_pcb1, 5.40, -14.20, z_pcb1 + 0.70)
    # Program pushbutton
    m.add_box(MAT_NICKEL, -2.10, 11.40, z_pcb1, 2.10, 14.40, z_pcb1 + 1.10)
    m.add_cylinder_z(MAT_PTFE, 0.0, 12.90, z_pcb1 + 1.10, z_pcb1 + 1.65, 1.05, segments=16)
    # MicroSD stainless card cage at bottom edge (y_fp = +16.8..+30.4)
    m.add_box(MAT_NICKEL, -5.80, 16.80, z_pcb1, 5.80, 30.45, z_pcb1 + 1.85)
    return m.to_wrl()


def build_phoenix_mkds(num_pins: int, pitch: float = 5.00, *, bridged_12: bool = False) -> str:
    """Phoenix Contact MKDS 1,5 5.00 mm horizontal screw terminal block (2P or 9P, optional EBP 2-5 bridge)."""
    span = (num_pins - 1) * pitch
    suffix = "_Bridged" if bridged_12 else ""
    m = VrmlModelBuilder(f"TerminalBlock_Phoenix_MKDS-1,5-{num_pins}_1x{num_pins:02d}_P5.00mm_Horizontal{suffix}")
    # Classic Phoenix green polyamide body (-2.5 .. span+2.5, y_fp = -4.9 .. +4.5, Z = 0..13.8 mm)
    m.add_chamfered_box(
        MAT_PHOENIX_GRN,
        span / 2.0,
        -0.20,
        0.05,
        span + 5.00,
        9.40,
        13.80,
        chamfer_xy=0.30,
        bevel_top=0.25,
    )
    for i in range(num_pins):
        px = i * pitch
        # THT solder pin
        m.add_cylinder_z(MAT_TIN, px, 0.0, -3.40, 0.10, 0.48, segments=14)
        # Top screw-well collar + flush slotted silver M3 screw head (Z = 13.55..13.80 mm)
        m.add_cylinder_z(MAT_PLASTIC_BLK, px, 0.0, 13.30, 13.60, 1.75, segments=18)
        m.add_cylinder_z(MAT_NICKEL, px, 0.0, 13.55, 13.80, 1.50, segments=18)
        m.add_box(MAT_PLASTIC_BLK, px - 1.35, -0.22, 13.74, px + 1.35, 0.22, 13.80)
        # Front wire-entry aperture + internal brass clamp cage on +y_fp face
        m.add_box(MAT_PLASTIC_BLK, px - 1.45, 4.10, 2.20, px + 1.45, 4.52, 6.20)
        m.add_box(MAT_BRASS, px - 1.25, 3.85, 2.40, px + 1.25, 4.15, 5.90)
    if bridged_12 and num_pins >= 2:
        # Phoenix EBP 2-5 (1733169) insulated 2-pole insertion comb bridge across pins 1 & 2
        for i in (0, 1):
            px = i * pitch
            m.add_box(MAT_TIN, px - 0.55, 3.90, 3.40, px + 0.55, 4.85, 4.10)
        m.add_chamfered_box(
            MAT_RELAY_ORG,
            0.5 * pitch,
            5.35,
            2.90,
            pitch + 2.80,
            1.30,
            7.20,
            chamfer_xy=0.20,
            bevel_top=0.15,
        )
    return m.to_wrl()


def build_pin_header_254(cols: int, rows: int, *, shunt_rows: tuple[int, int] | None = None) -> str:
    """2.54 mm vertical THT pin header (1xN or 2xN) with optional 2.54 mm jumper shunt."""
    suffix = f"_Shunted_{shunt_rows[0]+1}{shunt_rows[1]+1}" if shunt_rows else ""
    title = f"PinHeader_{cols}x{rows:02d}_P2.54mm_Vertical{suffix}"
    m = VrmlModelBuilder(title)
    pitch = 2.54
    for r in range(rows):
        py = r * pitch
        if cols == 1:
            m.add_chamfered_box(MAT_PLASTIC_BLK, 0.0, py, 0.0, 2.50, 2.50, 2.54, chamfer_xy=0.32, bevel_top=0.10)
        else:
            m.add_chamfered_box(MAT_PLASTIC_BLK, 1.27, py, 0.0, 5.04, 2.50, 2.54, chamfer_xy=0.35, bevel_top=0.10)
        for c in range(cols):
            px = c * pitch
            m.add_box(MAT_GOLD, px - 0.32, py - 0.32, -PIN_HEADER_254_TAIL_LENGTH_MM, px + 0.32, py + 0.32, 8.54)
            m.add_chamfered_box(MAT_GOLD, px, py, 8.54, 0.64, 0.64, 8.84, chamfer_xy=0.12, bevel_top=0.22)
    if shunt_rows is not None and cols == 1:
        y0 = shunt_rows[0] * pitch
        y1 = shunt_rows[1] * pitch
        ym = 0.5 * (y0 + y1)
        # Molded 2.54 mm jumper shunt cap seated at Z = 2.56..8.65 mm with gold test window
        m.add_chamfered_box(MAT_SHUNT_BLU, 0.0, ym, 2.56, 2.45, (y1 - y0) + 2.40, 8.65, chamfer_xy=0.22, bevel_top=0.14)
        m.add_box(MAT_GOLD, -0.55, ym - 0.85, 8.63, 0.55, ym + 0.85, 8.68)
    return m.to_wrl()


def build_led_0603(title: str = "LED_0603_1608Metric", *, lens_mat: Material = MAT_LED_GRN) -> str:
    """0603 (1608 metric) SMD indicator LED (Pad 1 = -X Cathode with green polarity bar, Pad 2 = +X Anode)."""
    m = VrmlModelBuilder(title)
    hx, hy = 0.80, 0.40
    tw = 0.28
    # Tin end-cap terminations (Pad 1 = -X Cathode, Pad 2 = +X Anode)
    m.add_box(MAT_TIN, -hx, -hy, 0.0, -hx + tw, hy, 0.28)
    m.add_box(MAT_TIN, hx - tw, -hy, 0.0, hx, hy, 0.28)
    # White FR-4/ceramic submount carrier + green cathode polarity stripe on -X (Pad 1)
    m.add_box(MAT_ALUMINA, -hx + tw, -hy + 0.01, 0.0, hx - tw, hy - 0.01, 0.25)
    m.add_box(MAT_TEENSY_PCB, -hx + tw, -hy + 0.02, 0.24, -hx + tw + 0.16, hy - 0.02, 0.27)
    # Internal gold anode/cathode die cup & molded translucent epoxy dome (Z = 0.25..0.68 mm)
    m.add_cylinder_z(MAT_GOLD, 0.04, 0.0, 0.24, 0.31, 0.16, segments=12)
    m.add_chamfered_box(lens_mat, 0.02, 0.0, 0.25, 0.96, 0.74, 0.68, chamfer_xy=0.18, bevel_top=0.14)
    return m.to_wrl()


def build_pin_header_127_2x05_smd() -> str:
    """ARM Cortex-M 10-pin 1.27 mm 2x05 vertical SMD SWD header (PZ1.27-2x5P)."""
    m = VrmlModelBuilder("PinHeader_2x05_P1.27mm_Vertical_SMD")
    pitch = 1.27
    for r in range(5):
        py = -2.54 + r * pitch
        m.add_chamfered_box(MAT_PLASTIC_BLK, 0.0, py, 0.15, 2.54, 1.25, 1.65, chamfer_xy=0.20, bevel_top=0.06)
        for sx in (-0.635, 0.635):
            # Vertical gold post
            m.add_box(MAT_GOLD, sx - 0.20, py - 0.20, 0.15, sx + 0.20, py + 0.20, 4.65)
        # Horizontal gull-wing SMD feet extending outward to x = +/-2.65 mm
        m.add_box(MAT_GOLD, -2.65, py - 0.22, 0.0, -0.45, py + 0.22, 0.18)
        m.add_box(MAT_GOLD, 0.45, py - 0.22, 0.0, 2.65, py + 0.22, 0.18)
    return m.to_wrl()


def build_pin_header_254_1x05_smd_pin1right() -> str:
    """Standard 0.1-inch (2.54 mm) 1x05 vertical staggered SMD SWD header (HX PZ2.54-1x5P TP-YQ, LCSC C41417362)."""
    m = VrmlModelBuilder("PinHeader_1x05_P2.54mm_Vertical_SMD_Pin1Right")
    pitch = 2.54
    for idx in range(5):
        py = -5.08 + idx * pitch
        m.add_chamfered_box(MAT_PLASTIC_BLK, 0.0, py, 0.15, 2.50, 2.50, 2.65, chamfer_xy=0.30, bevel_top=0.10)
        # Vertical 0.64 mm square gold post (Z = 0.15..8.90 mm; 0.00 mm B.Cu underside protrusion!)
        m.add_box(MAT_GOLD, -0.32, py - 0.32, 0.15, 0.32, py + 0.32, 8.60)
        m.add_chamfered_box(MAT_GOLD, 0.0, py, 8.60, 0.64, 0.64, 8.90, chamfer_xy=0.12, bevel_top=0.22)
        # Staggered horizontal SMD gull-wing foot: odd pins (1,3,5 -> idx 0,2,4) on +X right, even pins (2,4) on -X left
        if idx % 2 == 0:
            m.add_box(MAT_GOLD, -0.20, py - 0.32, 0.0, 2.85, py + 0.32, 0.20)
        else:
            m.add_box(MAT_GOLD, -2.85, py - 0.32, 0.0, 0.20, py + 0.32, 0.20)
    return m.to_wrl()


def generate_all_models() -> dict[str, str]:
    """Return ``{filename.wrl: vrml_text}`` for every component footprint in ``board/lib/``."""
    models: dict[str, str] = {
        # Chip resistors & capacitors (+ precision HVC royal-blue 1206 & high-Q porcelain 0603 metrology variants)
        "R_0603_1608Metric.wrl": build_chip_resistor("R_0603_1608Metric", 1.60, 0.82, 0.45, 0.32),
        "R_0805_2012Metric.wrl": build_chip_resistor("R_0805_2012Metric", 2.00, 1.25, 0.55, 0.40),
        "R_1206_3216Metric.wrl": build_chip_resistor("R_1206_3216Metric", 3.20, 1.60, 0.60, 0.50),
        "R_1206_3216Metric_HVC.wrl": build_chip_resistor(
            "R_1206_3216Metric_HVC (Ohmite HVC 100 Gohm)", 3.20, 1.60, 0.62, 0.50, glaze_mat=MAT_HVC_BLUE
        ),
        "C_0603_1608Metric.wrl": build_chip_capacitor("C_0603_1608Metric", 1.60, 0.80, 0.80, 0.32),
        "C_0603_1608Metric_Porcelain.wrl": build_chip_capacitor(
            "C_0603_1608Metric_Porcelain (Murata GJM High-Q)", 1.60, 0.80, 0.80, 0.32, body_mat=MAT_PORCELAIN
        ),
        "C_1206_3216Metric.wrl": build_chip_capacitor("C_1206_3216Metric", 3.20, 1.60, 1.15, 0.50),
        # Diodes, 0603 bring-up LEDs, & power inductor
        "D_SOD-323.wrl": build_diode_sod323(),
        "D_SMA.wrl": build_diode_sma(),
        "LED_0603_1608Metric.wrl": build_led_0603("LED_0603_1608Metric", lens_mat=MAT_LED_GRN),
        "LED_0603_1608Metric_Yellow.wrl": build_led_0603("LED_0603_1608Metric_Yellow", lens_mat=MAT_LED_YLW),
        "LED_0603_1608Metric_Red.wrl": build_led_0603("LED_0603_1608Metric_Red", lens_mat=MAT_LED_RED),
        "L_Bourns_SRN6045TA.wrl": build_inductor_srn6045ta(),
        # Leadless DFN / QFN ICs, LQFP-64 MCU, & 3225 SMD quartz crystal
        "DFN-10-1EP_3x3mm_P0.5mm_EP1.65x2.38mm.wrl": build_dfn_10_3x3(),
        "QFN-28_4x4mm_P0.5mm.wrl": build_qfn_28_4x4(),
        "LQFP-64_10x10mm_P0.5mm.wrl": build_lqfp_64_10x10(),
        "Crystal_SMD_3225-4Pin_3.2x2.5mm.wrl": build_crystal_3225_4pin(),
        # Gull-wing leaded ICs & transistors
        "SOIC-8_3.9x4.9mm_P1.27mm.wrl": build_gullwing_ic(
            "SOIC-8_3.9x4.9mm_P1.27mm",
            3.90,
            4.90,
            0.12,
            1.65,
            2.475,
            [-1.905, -0.635, 0.635, 1.905],
            [-1.905, -0.635, 0.635, 1.905],
            0.42,
            (-1.25, -1.80),
            pin1_r=0.28,
        ),
        "TSSOP-10_3x3mm_P0.5mm.wrl": build_gullwing_ic(
            "TSSOP-10_3x3mm_P0.5mm",
            3.00,
            3.00,
            0.08,
            1.05,
            2.15,
            [-1.0, -0.5, 0.0, 0.5, 1.0],
            [-1.0, -0.5, 0.0, 0.5, 1.0],
            0.22,
            (-0.95, -0.95),
            pin1_r=0.20,
        ),
        "TSSOP-16_4.4x5mm_P0.65mm.wrl": build_gullwing_ic(
            "TSSOP-16_4.4x5mm_P0.65mm",
            4.40,
            5.00,
            0.08,
            1.10,
            2.8625,
            [-2.275 + i * 0.65 for i in range(8)],
            [-2.275 + i * 0.65 for i in range(8)],
            0.26,
            (-1.55, -1.95),
            pin1_r=0.25,
        ),
        "SOT-23.wrl": build_gullwing_ic(
            "SOT-23",
            1.30,
            2.90,
            0.06,
            1.05,
            0.9375,
            [-0.95, 0.95],
            [0.0],
            0.40,
            (-0.32, -0.95),
            pin1_r=0.16,
        ),
        "SOT-23-5.wrl": build_gullwing_ic(
            "SOT-23-5",
            1.60,
            2.90,
            0.06,
            1.15,
            1.1375,
            [-0.95, 0.0, 0.95],
            [-0.95, 0.95],
            0.38,
            (-0.45, -0.95),
            pin1_r=0.17,
        ),
        "SOT-23-6.wrl": build_gullwing_ic(
            "SOT-23-6",
            1.60,
            2.90,
            0.06,
            1.15,
            1.1375,
            [-0.95, 0.0, 0.95],
            [-0.95, 0.0, 0.95],
            0.38,
            (-0.45, -0.95),
            pin1_r=0.17,
        ),
        # Relays
        "Relay_Reed_Coaxial_CRF03-1A.wrl": build_relay_crf03_1a(),
        "Relay_1-Form-C_Schrack-RYII_RM3.2mm.wrl": build_relay_schrack_ryii(),
        # Coaxial SMAs, PCB Triax Jacks (CBJ70), Bulkhead Feedthroughs (BJ78), & Keithley 2600B Rear Plug
        "SMA_Samtec_SMA-J-P-H-ST-SM1.wrl": build_sma_vertical("SMA_Samtec_SMA-J-P-H-ST-SM1", is_smt=True),
        "SMA_Amphenol_132134_Vertical.wrl": build_sma_vertical("SMA_Amphenol_132134_Vertical", is_smt=False),
        "Triax_Trompeter_CBJ70.wrl": build_triax_trompeter_cbj70("Triax_Trompeter_CBJ70"),
        "Triax_Bulkhead_BJ78.wrl": build_triax_bulkhead_bj78("Triax_Bulkhead_BJ78"),
        "Triax_PTFE.wrl": build_triax_trompeter_cbj70("Triax_PTFE"),
        "Phoenix_ICV_2.5_8-GF-5.08_1825750.wrl": build_phoenix_1825750(),
        "Phoenix_MSTBV_2.5_8-G-5.08_1758076.wrl": build_phoenix_1758076(),
        "Lug_Chassis_M3_4mm.wrl": build_lug_chassis_m3(),
        "USB_C_Receptacle_HRO_TYPE-C-31-M-12.wrl": build_usb_c_hro_type_c_31_m_12(),
        "USB_A_Molex_105057_Vertical.wrl": build_usb_a_molex_105057_vertical(),
        # Wafer.space 70-pin 0.40 mm mezzanine connectors
        "CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-3.0-02.wrl": build_mezzanine_70ds_receptacle(3.0),
        "CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-4.0-02.wrl": build_mezzanine_70ds_receptacle(4.0),
        "CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02.wrl": build_mezzanine_70dp_plug(),
        # Socketed Teensy 4.1 controller module
        "Teensy_4.1_Socket.wrl": build_teensy_41_socketed(),
        # Phoenix 5.00 mm screw terminal blocks
        "TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal.wrl": build_phoenix_mkds(2),
        "TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal_Bridged.wrl": build_phoenix_mkds(
            2, bridged_12=True
        ),
        "TerminalBlock_Phoenix_MKDS-1,5-9_1x09_P5.00mm_Horizontal.wrl": build_phoenix_mkds(9),
        # Headers (1.27 mm SMD, 2.54 mm 1x05 staggered SMD SWD, & 2.54 mm THT 1x02, 1x03, shunted jumpers, 2x04..2x20)
        "PinHeader_2x05_P1.27mm_Vertical_SMD.wrl": build_pin_header_127_2x05_smd(),
        "PinHeader_1x05_P2.54mm_Vertical_SMD_Pin1Right.wrl": build_pin_header_254_1x05_smd_pin1right(),
        "PinHeader_1x02_P2.54mm_Vertical.wrl": build_pin_header_254(1, 2),
        "PinHeader_1x02_P2.54mm_Vertical_Shunted_12.wrl": build_pin_header_254(1, 2, shunt_rows=(0, 1)),
        "PinHeader_1x03_P2.54mm_Vertical.wrl": build_pin_header_254(1, 3),
        "PinHeader_1x03_P2.54mm_Vertical_Shunted_12.wrl": build_pin_header_254(1, 3, shunt_rows=(0, 1)),
        "PinHeader_1x05_P2.54mm_Vertical.wrl": build_pin_header_254(1, 5),
    }
    for rows in range(4, 21):
        models[f"PinHeader_2x{rows:02d}_P2.54mm_Vertical.wrl"] = build_pin_header_254(2, rows)
    return models


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate or verify deterministic VRML 2.0 3D component models in board/lib/3dmodels/."
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="write all .wrl files under board/lib/3dmodels/",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify committed .wrl files match generator output byte-for-byte (default)",
    )
    parser.add_argument("--output", type=Path, default=MODELS_DIR)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    models = generate_all_models()
    if args.write:
        args.output.mkdir(parents=True, exist_ok=True)
        for fname, text in sorted(models.items()):
            (args.output / fname).write_text(text, encoding="utf-8", newline="\n")
        if not args.quiet:
            print(f"wrote {len(models)} 3D VRML models to {args.output}")
        return 0

    stale: list[str] = []
    for fname, text in sorted(models.items()):
        p = args.output / fname
        if not p.is_file() or p.read_bytes().decode("utf-8") != text:
            stale.append(fname)
    if stale:
        print(
            f"stale or missing 3D models ({len(stale)}): {', '.join(stale)}; "
            "run python3 scripts/board_3dmodels.py --write",
            file=sys.stderr,
        )
        return 1
    if not args.quiet:
        print(f"{len(models)} 3D VRML models are current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
