#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the test board's 4-layer KiCad PCB layout and fabrication outputs.

``board/board.kicad_pcb`` and ``board/board.kicad_dru`` are generated
deterministically from ``board/build/board.net``, ``docs/board/pinmap.csv``,
and the project footprint libraries under ``board/lib/`` using the Python
standard library only, so CI can verify byte-for-byte reproducibility without a
KiCad installation.

Architecture highlights:
  * 4-layer 1.6 mm FR-4 stack-up:
      - ``F.Cu`` (35 um): components, 0.4 mm mezzanine fan-out, guarded bus
        signal traces (zero vias) and top guard rings, local routing
      - ``In1.Cu`` (17.5 um): continuous ``GND`` reference plane with a full
        keep-out cutout underneath the guarded low-current bus, where inner
        per-line ``SHIELD_*`` guard rings run instead
      - ``In2.Cu`` (17.5 um): inner routing and power distribution, strictly
        kept out underneath the guarded low-current bus (inner guard rings only)
      - ``B.Cu`` (35 um): orthogonal routing and bottom ``SHIELD_*`` guard rings
  * North board edge dedicated exclusively to the nine PTFE triaxial connectors
    (``F1``-``F4``, ``S1``-``S4``, ``GUARD``) with continuous 4-layer driven
    guard rings, top/bottom solder-mask openings over the guarded corridor, and
    plane/signal keep-outs.
  * South board edge (opposite edge) dedicated to the high-voltage program and
    charge-pump monitor paths (``VPP``, ``VPROG``, ``PUMP_OUT``) with screw
    terminals, parallel 50 ohm SMA jacks, shorting relays, die-side series
    protection resistors at ``J1``, a grounded screen trace separating them
    from the north sector, and >= 0.50 mm copper clearances (> 2x IPC-2221B A6
    0.25 mm for the 20 V provisional maximum).

Usage, from the repository root::

    python3 scripts/board_pcb.py --write [--fab]
    python3 scripts/board_pcb.py

The first form writes ``board/board.kicad_pcb`` and ``board/board.kicad_dru``
(and, with ``--fab``, invokes ``kicad-cli`` to emit DRC, Gerbers, Excellon
drills, BOM, pick-and-place CPL, IPC-D-356 netlist, and PCB PDF into
``board/fab/``). The second form checks that the committed PCB files match the
generator output byte-for-byte.
"""

from __future__ import annotations

import argparse
import collections
import csv
import heapq
import io
import math
import re
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_fab_export import KicadCliRunner, export_pcb_fabrication  # noqa: E402
from kicad_footprint import resolve_footprint_path  # noqa: E402
from kicad_sexp import SexpError, block, find_all, parse_sexp, value, values  # noqa: E402
from pcb_common import jlcpcb_rotation, point_in_poly, regular_ngon, seg_dist_sq  # noqa: E402
import board_netlist_check as bnc  # noqa: E402

BOARD_DIR = REPO_ROOT / "board"
NETLIST_FILE = BOARD_DIR / "build/board.net"
PINMAP_FILE = REPO_ROOT / "docs/board/pinmap.csv"
FAB_DIR = BOARD_DIR / "fab"

BOARD_W = 240.0
BOARD_H = 180.0
GRID = 0.5
GW = int(round(BOARD_W / GRID)) + 1  # 481
GH = int(round(BOARD_H / GRID)) + 1  # 361

UUID_NAMESPACE = uuid.UUID("7a4e2b19-8c3d-4f61-9e52-0c1d8b4f3a91")

GUARDED_ORDER = ("S1", "F1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD")
GUARDED_SET = set(GUARDED_ORDER)
SHIELD_NETS = {f"SHIELD_{n}" for n in GUARDED_ORDER}

HV_DIE_NETS = {"VPP", "PUMP_OUT"}
HV_ALL_NETS = {
    "VPP",
    "VPP_PROT",
    "VPP_SRC",
    "PUMP_OUT",
    "PUMP_PROT",
    "PUMP_DIV_IN",
    "VPROG",
    "VPROG_SRC",
    "VPROG_R",
}
ANTIFUSE_NETS = {"VDDH_I", "VDDH_II", "VDDH_III", "VCLAMP", "IREF"}
POWER_NETS = {
    "VIN",
    "BENCH_VIN",
    "BENCH_FUSED",
    "SW",
    "5V_RAIL",
    "HV_COIL_5V",
    "VUSB_RAW",
    "VUSB",
    "3V3",
    "VDDA_MCU",
    "VDIE_REG",
    "VDIE_BENCH",
    "VDIE_SRC",
    "VDIE_DIE",
    "DVDD",
    "VDD",
}

ROUTE_LAYERS = ("F.Cu", "In2.Cu", "B.Cu")
ALL_CU_LAYERS = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")

# Guarded low-current corridor polygon: no ground/power planes, no non-guarded signals.
# CBJ70 3-lug TRB jacks (J20-J28) sit at X = 89.0 + k * 16.0 (89.0 .. 217.0, 16.0 mm pitch clearing 14.48 mm plug collars) at Y = 16.5.
GUARD_KEEPOUT_POLY = (
    (83.0, 11.0),
    (221.8, 11.0),
    (221.8, 65.0),
    (142.0, 65.0),
    (142.0, 73.2),
    (126.0, 76.0),
    (122.6, 76.0),
    (122.6, 73.2),
    (119.85, 73.2),
    (119.85, 60.5),
    (119.5, 60.5),
    (119.5, 39.5),
    (83.0, 39.5),
)
J1_FANOUT_RULE_BOX = (105.5, 69.0, 126.0, 89.2)

# Component-free F.Cu keepout under the 66.0 x 57.0 mm single-sided cal_cob mated upside-down onto 4.0 mm J1 (116.0, 74.0).
# The polygon leaves openings for J1 itself and for the two riser standoff holes.
CAL_COB_MATING_BOX = (84.5, 23.5, 150.5, 80.5)
# Silkscreen dot just outside the silicon COB corner brackets, at the corner of the pinned Run 2 COB's printed "1". The brackets
# clear both the 14 x 16 mm COB (108..124, 67..81) and a 15 x 16 mm one (108..124, 66.5..81.5).
COB_ONE_MARK = (106.8, 65.4)
CAL_COB_MATING_KEEPOUT_POLY = (
    (84.5, 23.5),
    (150.5, 23.5),
    (150.5, 80.5),
    (125.5, 80.5),
    (125.5, 77.1),
    (136.6, 77.1),
    (136.6, 71.9),
    (125.5, 71.9),
    (125.5, 71.0),
    (106.5, 71.0),
    (106.5, 71.9),
    (97.4, 71.9),
    (97.4, 77.1),
    (106.5, 77.1),
    (106.5, 80.5),
    (84.5, 80.5),
)

# Mechanical corner mounting holes / 0.6" (15.2 mm) Subble silicone adhesive foot zones & global SMT fiducials
SUBBLE_FOOT_DIAM = 16.4  # >= 16.0 mm (0.63") flat bottom zone for 0.6" (15.2 mm) Subble adhesive hemisphere feet
SUBBLE_FOOT_RAD = SUBBLE_FOOT_DIAM / 2.0  # 8.20 mm
M3_HEAD_KEEP_RAD = 3.55  # 7.10 mm (>= 7.0 mm) 4-layer copper keepout for M3 screw heads / standoffs
FIDUCIAL_KEEP_RAD = 1.85  # 3.70 mm (> 3.0 mm F.Mask opening) 4-layer copper/plane keepout for optical contrast

CORNER_MOUNTING_HOLES = (
    ("H1", 9.5, 9.5, "M3 corner mounting hole & 16.4 mm Subble silicone foot center (NW)"),
    ("H2", 230.5, 9.5, "M3 corner mounting hole & 16.4 mm Subble silicone foot center (NE)"),
    ("H3", 9.5, 170.5, "M3 corner mounting hole & 16.4 mm Subble silicone foot center (SW)"),
    ("H4", 230.5, 170.5, "M3 corner mounting hole & 16.4 mm Subble silicone foot center (SE)"),
)
# M2 standoff holes for the ends of the J1 wear riser (scripts/j1_riser_pcb.py), clamped like an M.2 SSD.
# They are 16 mm and 18 mm from J1, so a riser turned by 180 degrees cannot be screwed down.
# Design radius about the nominal hole centre. The hardware and fabrication limits
# in board/README.md bound the installed 4 mm AF hex corners to 2.86 mm.
RISER_STANDOFF_RAD = 2.9
RISER_DRILL_DIAM = 2.2
RISER_HOLES = (
    ("H5", 100.0, 74.55, "M2 standoff hole for the J1 riser (W)"),
    ("H6", 134.0, 74.55, "M2 standoff hole for the J1 riser (E)"),
)
CORNER_FIDUCIALS = (
    ("FID1", 22.5, 5.5, "Global SMT optical fiducial (NW, +3.0 mm asymmetric X offset for rotation detection)"),
    ("FID2", 234.5, 22.5, "Global SMT optical fiducial (NE)"),
    ("FID3", 19.5, 174.5, "Global SMT optical fiducial (SW)"),
    ("FID4", 220.5, 174.5, "Global SMT optical fiducial (SE)"),
)


class PcbError(Exception):
    """Raised when PCB placement, routing, or input parsing fails."""


def uid(key: str) -> str:
    return str(uuid.uuid5(UUID_NAMESPACE, key))


def fmt(v: float) -> str:
    v = round(float(v), 4)
    if abs(v) < 1e-9:
        v = 0.0
    return f"{v:.4f}".rstrip("0").rstrip(".")


def local_to_world(fp_x: float, fp_y: float, fp_rot: float, lx: float, ly: float) -> tuple[float, float]:
    """KiCad .kicad_pcb transform: +Y is down, +rot is CCW on screen."""
    rad = math.radians(fp_rot)
    c, s = math.cos(rad), math.sin(rad)
    return (fp_x + lx * c + ly * s, fp_y - lx * s + ly * c)


def seg_seg_dist(
    ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float
) -> float:
    """Exact minimum Euclidean distance between 2D segments AB and CD."""
    def orient(px, py, qx, qy, rx, ry):
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)

    def on_seg(px, py, qx, qy, rx, ry):
        return min(px, rx) - 1e-9 <= qx <= max(px, rx) + 1e-9 and min(py, ry) - 1e-9 <= qy <= max(py, ry) + 1e-9

    o1 = orient(ax, ay, bx, by, cx, cy)
    o2 = orient(ax, ay, bx, by, dx, dy)
    o3 = orient(cx, cy, dx, dy, ax, ay)
    o4 = orient(cx, cy, dx, dy, bx, by)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
        return 0.0
    if abs(o1) < 1e-9 and on_seg(ax, ay, cx, cy, bx, by):
        return 0.0
    if abs(o2) < 1e-9 and on_seg(ax, ay, dx, dy, bx, by):
        return 0.0
    if abs(o3) < 1e-9 and on_seg(cx, cy, ax, ay, dx, dy):
        return 0.0
    if abs(o4) < 1e-9 and on_seg(cx, cy, bx, by, dx, dy):
        return 0.0
    return math.sqrt(
        min(
            seg_dist_sq(ax, ay, bx, by, cx, cy),
            seg_dist_sq(ax, ay, bx, by, dx, dy),
            seg_dist_sq(cx, cy, dx, dy, ax, ay),
            seg_dist_sq(cx, cy, dx, dy, bx, by),
        )
    )


@dataclass
class PadDef:
    num: str
    ptype: str
    shape: str
    lx: float
    ly: float
    ang: float
    sx: float
    sy: float
    drill: float
    layers: tuple[str, ...]

    @property
    def is_tht(self) -> bool:
        return "*.Cu" in self.layers

    @property
    def has_cu(self) -> bool:
        return any(l.endswith(".Cu") for l in self.layers)


@dataclass
class FootprintTemplate:
    fp_id: str
    raw: str
    pads: list[PadDef]
    local_bbox: tuple[float, float, float, float]


@dataclass
class PlacedPad:
    ref: str
    num: str
    net: str
    wx: float
    wy: float
    w: float
    h: float
    drill: float
    is_tht: bool


@dataclass
class CompMeta:
    ref: str
    value: str
    fp_id: str
    part: str
    sheetname: str
    sheetfile: str
    full_path: str
    datasheet: str
    description: str
    function: str
    lcsc: str
    is_dnp: bool
    excl_bom: bool


@dataclass
class PlacedComp:
    meta: CompMeta
    template: FootprintTemplate
    x: float
    y: float
    rot: float
    pads: list[PlacedPad] = field(default_factory=list)

    def world_bbox(self) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = self.template.local_bbox
        corners = [
            local_to_world(self.x, self.y, self.rot, cx, cy)
            for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        ]
        return (
            min(p[0] for p in corners),
            min(p[1] for p in corners),
            max(p[0] for p in corners),
            max(p[1] for p in corners),
        )


@dataclass
class Segment:
    x1: float
    y1: float
    x2: float
    y2: float
    width: float
    layer: str
    net: str


@dataclass
class Via:
    x: float
    y: float
    size: float
    drill: float
    net: str


def footprint_path(fp_id: str, lib_dir: Path) -> Path:
    try:
        return resolve_footprint_path(fp_id, lib_dir)
    except FileNotFoundError as error:
        raise PcbError(f"footprint not found in project or KiCad libraries: {fp_id}") from error


def load_footprint_template(fp_id: str, lib_dir: Path, cache: dict[str, FootprintTemplate]) -> FootprintTemplate:
    if fp_id in cache:
        return cache[fp_id]
    path = footprint_path(fp_id, lib_dir)
    raw = path.read_text(encoding="utf-8")
    tree = parse_sexp(raw, str(path))[0]
    pads: list[PadDef] = []
    xs: list[float] = [-0.5, 0.5]
    ys: list[float] = [-0.5, 0.5]
    crtyd_xs: list[float] = []
    crtyd_ys: list[float] = []

    for item in tree:
        if not (isinstance(item, list) and item):
            continue
        head = item[0]
        if head == "pad":
            num = item[1]
            ptype = item[2]
            shape = item[3]
            at = values(item, "at")
            sz = values(item, "size")
            lx, ly = float(at[0]), float(at[1])
            ang = float(at[2]) if len(at) > 2 else 0.0
            sx, sy = float(sz[0]), float(sz[1])
            if int(round(ang)) % 180 == 90:
                eff_x, eff_y = sy, sx
            else:
                eff_x, eff_y = sx, sy
            dr_vals = values(item, "drill")
            drill = 0.0
            for dv in dr_vals:
                if isinstance(dv, str) and re.fullmatch(r"[-\d.]+", dv):
                    drill = float(dv)
                    break
            lyrs = tuple(v for v in values(item, "layers") if isinstance(v, str))
            pads.append(PadDef(num, ptype, shape, lx, ly, ang, eff_x, eff_y, drill, lyrs))
            xs.extend([lx - eff_x / 2, lx + eff_x / 2])
            ys.extend([ly - eff_y / 2, ly + eff_y / 2])
        elif head.startswith("fp_"):
            lyr = value(item, "layer") or ""
            target_x = crtyd_xs if "CrtYd" in lyr else (xs if lyr in ("F.SilkS", "F.Fab") else None)
            target_y = crtyd_ys if "CrtYd" in lyr else (ys if lyr in ("F.SilkS", "F.Fab") else None)
            if target_x is not None and target_y is not None:
                if head == "fp_circle":
                    c = values(item, "center")
                    e = values(item, "end")
                    r = math.hypot(float(e[0]) - float(c[0]), float(e[1]) - float(c[1]))
                    target_x.extend([float(c[0]) - r, float(c[0]) + r])
                    target_y.extend([float(c[1]) - r, float(c[1]) + r])
                else:
                    for tag in ("start", "end", "xy"):
                        for pt in find_all(item, tag):
                            if len(pt) >= 3:
                                target_x.append(float(pt[1]))
                                target_y.append(float(pt[2]))

    if crtyd_xs and crtyd_ys:
        bbox = (min(crtyd_xs), min(crtyd_ys), max(crtyd_xs), max(crtyd_ys))
    else:
        bbox = (min(xs) - 0.25, min(ys) - 0.25, max(xs) + 0.25, max(ys) + 0.25)

    tmpl = FootprintTemplate(fp_id=fp_id, raw=raw, pads=pads, local_bbox=bbox)
    cache[fp_id] = tmpl
    return tmpl


def load_netlist_metadata(netlist_path: Path) -> tuple[bnc.Netlist, dict[str, CompMeta], dict[str, int]]:
    if not netlist_path.is_file():
        raise PcbError(f"netlist not found: {netlist_path}")
    nl = bnc.read_netlist(netlist_path)
    root = parse_sexp(netlist_path.read_text(encoding="utf-8"), str(netlist_path))[0]
    metas: dict[str, CompMeta] = {}
    for comp in find_all(root, "comp"):
        ref = value(comp, "ref") or ""
        fp_id = value(comp, "footprint") or ""
        if not fp_id:
            continue
        sources = find_all(comp, "libsource")
        part = value(sources[0], "part") if sources else ""
        sp_nodes = find_all(comp, "sheetpath")
        sp_ts = value(sp_nodes[0], "tstamps") if sp_nodes else "/"
        ts_nodes = [c for c in comp if isinstance(c, list) and c and c[0] == "tstamps"]
        sym_ts = ts_nodes[0][1] if ts_nodes and len(ts_nodes[0]) > 1 else ""
        props = {value(p, "name"): (value(p, "value") or "") for p in find_all(comp, "property")}
        fields = {
            f[1][1]: (f[2] if len(f) > 2 else "")
            for f in find_all(comp, "field")
            if len(f) > 1 and isinstance(f[1], list) and len(f[1]) > 1
        }
        metas[ref] = CompMeta(
            ref=ref,
            value=value(comp, "value") or "",
            fp_id=fp_id,
            part=part or "",
            sheetname=props.get("Sheetname", ""),
            sheetfile=props.get("Sheetfile", ""),
            full_path=f"{sp_ts}{sym_ts}",
            datasheet=value(comp, "datasheet") or fields.get("Datasheet", ""),
            description=value(comp, "description") or fields.get("Description", ""),
            function=fields.get("Function", props.get("Function", "")),
            lcsc=fields.get("LCSC", props.get("LCSC", "")),
            is_dnp="dnp" in props,
            excl_bom="exclude_from_bom" in props,
        )

    net_names = sorted(nl.nets.keys())
    net_ids = {"": 0}
    for idx, nname in enumerate(net_names, start=1):
        net_ids[nname] = idx
    return nl, metas, net_ids


def ref_sort_key(ref: str) -> tuple[str, int]:
    m = re.fullmatch(r"([A-Za-z#]+)(\d+)", ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)


def place_components(
    nl: bnc.Netlist, metas: dict[str, CompMeta], lib_dir: Path
) -> dict[str, PlacedComp]:
    """Place all components deterministically by circuit role and net connectivity."""
    cache: dict[str, FootprintTemplate] = {}
    placements: dict[str, tuple[float, float, float]] = {}

    def assign(ref: str, x: float, y: float, rot: float = 0.0) -> None:
        if ref in metas and ref not in placements:
            placements[ref] = (round(x, 3), round(y, 3), float(rot % 360))

    def comp_nets(ref: str) -> set[str]:
        return {n for n, _p in nl.of_part(ref)}

    # 1. Mezzanine J1 at board center-north
    mezz_refs = nl.find(part=bnc.MEZZANINE_PART)
    if len(mezz_refs) != 1:
        raise PcbError(f"expected 1 mezzanine component, found {mezz_refs}")
    assign(mezz_refs[0], 116.0, 74.0, 0.0)

    # 2. Guarded low-current bus: 9 x CBJ70 3-lug TRB THT triaxial jacks along the dedicated NORTH edge
    #    at 16.00 mm pitch (X = 89.0 .. 217.0, giving 1.52 mm clearance between 14.48 mm-OD Pomona 5223 plug collars)
    for idx, gnet in enumerate(GUARDED_ORDER):
        guarded_jacks = [
            r
            for r, p in nl.pins(gnet)
            if r in metas and metas[r].fp_id == bnc.TRIAX_FOOTPRINT and p == "1"
        ]
        if len(guarded_jacks) != 1:
            raise PcbError(f"expected 1 CBJ70 triaxial jack on {gnet}, found {guarded_jacks}")
        assign(guarded_jacks[0], 89.0 + idx * 16.0, 16.5, 0.0)

    # 3. West sector: STM32G431RBT6 low-noise controller, vertical THT USB Type-A (J18) + inline flow-through
    #    USBLC6-2SC6 ESD array (U8), 25 MHz crystal, 0.1" THT SWD, lid interlock, and 11-LED dark-gated status bar
    for ref in nl.find(part="STM32G431RBT6"):
        assign(ref, 27.0, 62.0, 180.0)
    for ref in nl.find(part="USB_A"):
        assign(ref, 5.0, 55.5, 270.0)
    for ref in nl.find(part="USBLC6-2SC6"):
        assign(ref, 14.0, 64.5, 0.0)
    # Bypass each supply at the edge of its own pin bank, clear of the USB pair.
    # The crystal straddles PF0/PF1 on the east, between the two power escapes.
    for ref, x, y, angle in (
        ("Y1", 38.75, 63.5, 0),
        ("C9", 37.65, 66.95, 270),
        ("C10", 39.85, 60.05, 90),
        ("C11", 25.0, 50.25, 90),
        ("C12", 25.0, 53.55, 90),
        ("C13", 35.25, 57.475, 90),
        ("C14", 22.475, 53.5, 180),
        ("C15", 19.0, 66.525, 270),
        ("C16", 31.525, 70.0, 0),
        ("C17", 35.5, 67.225, 270),
        ("C18", 35.0, 76.5, 0),
        ("R67", 22.5, 50.0, 0),
        ("R68", 27.0, 81.5, 0),
        ("R69", 35.0, 81.5, 0),
        ("J12", 10.0, 89.0, 0),
    ):
        assign(ref, x, y, angle)

    # Dedicated 11-LED Webcam Bring-Up Status Bar in SW sector (X = 12.0..24.5, Y = 128.0..158.0 at 3.0 mm pitch;
    # all 11 LEDs turn 100% OFF / 0 photons under LED OFF and QUIET <ms>)
    webcam_led_rows = (
        ("LED_5V_A", "LED_5V_K", 128.0),
        ("LED_3V3_A", "LED_3V3_K", 131.0),
        ("LED_VDIE_A", "LED_VDIE_K", 134.0),
        ("STATUS_LED_A", None, 137.0),
        ("LID_LED_A", None, 140.0),
        ("CLK_LED_A", None, 143.0),
        ("SPI_LED_A", None, 146.0),
        ("PUMP_LED_A", "PUMP_LED_K", 149.0),
        ("VPP_LED_A", "VPP_LED_K", 152.0),
        ("VPROG_LED_A", "VPROG_LED_K", 155.0),
        ("FAULT_LED_A", None, 158.0),
    )
    for row_idx, (anode_net, cathode_net, ly) in enumerate(webcam_led_rows):
        for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0])):
            if ref in placements:
                continue
            nets = comp_nets(ref)
            if m.part == "LED" and anode_net in nets:
                assign(ref, 12.0, ly, 0.0)
            elif m.part == "R" and anode_net in nets:
                assign(ref, 18.0, ly, 0.0)
            elif cathode_net and m.part in ("Q_NMOS_GSD", "D_Schottky") and cathode_net in nets:
                assign(ref, 24.0 if row_idx % 2 == 0 else 29.5, ly, 0.0)

    for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0])):
        if ref in placements or m.sheetname != "controller":
            continue
        nets = comp_nets(ref)
        if m.part == "Conn_01x02" and "LID_SW_H" in nets:
            assign(ref, 10.0, 116.5, 0.0)
        elif m.part == "D_TVS" and "LID_SW_H" in nets:
            assign(ref, 18.0, 115.0, 0.0)
        elif m.part == "R" and nets == {"LID_SW_H", "LID_CLOSED_N"}:
            assign(ref, 18.0, 119.0, 0.0)
        elif m.part == "R" and nets == {"LID_CLOSED_N", "3V3"}:
            assign(ref, 25.0, 119.0, 0.0)
        elif m.part == "Jumper_2_Open" and "VUSB_RAW" in nets:
            assign(ref, 10.0, 45.0, 0.0)
        elif m.part == "C" and m.value == "100n" and nets == {"VUSB_RAW", "GND"}:
            assign(ref, 14.5, 68.5, 0.0)
        elif m.part == "Jumper_2_Open" and "MCU_BOOT0" in nets:
            assign(ref, 10.0, 106.5, 0.0)

    # 4. Direct 3.3 V control lines with removable bench isolation and header protection.
    ctrl_names = [name for name, _driven in bnc.CONTROL_LINES]
    for idx, net in enumerate(ctrl_names):
        y = 16.0 + idx * 8.5  # 16.0 .. 118.0, X <= 59.5 stays west of J1 North fanout (X=66.0) & north of ctrl_smas (Y=134.0)
        t_net = f"T_{net}"
        hdr_net = f"{net}_H"
        for ref in bnc.two_pin_between(nl, "Jumper_2_Open", t_net, net):
            assign(ref, 43.5, y - 1.27, 0.0)
        for ref in bnc.two_pin_between(nl, "R", t_net, net, value="0R"):
            assign(ref, 43.5, y, 0.0)
        for ref in bnc.two_pin_between(nl, "R", net, "DVDD") + bnc.two_pin_between(nl, "R", net, "GND"):
            if metas[ref].sheetname == "control":
                assign(ref, 55.0, y + 3.6, 0.0)
        for ref in bnc.two_pin_between(nl, "R", net, hdr_net):
            assign(ref, 55.5, y, 0.0)
        for ref in bnc.two_pin_between(nl, "D_TVS", hdr_net, "GND"):
            assign(ref, 59.5, y + 1.8 if y < 56.0 else y, 90.0 if y < 56.0 else 0.0)

    # Control 2xN header (J8, rotated 180 so signal row faces East toward control bank!) and control 50 ohm SMAs
    ctrl_hdr_nets = {f"{cnet}_H" for cnet in ctrl_names}
    for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0])):
        nets = comp_nets(ref)
        if "PinHeader_2x" in m.fp_id and (nets & ctrl_hdr_nets):
            assign(ref, 40.0, 162.0, 180.0)
    ctrl_smas = [
        ref
        for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0]))
        if m.part == "Conn_Coaxial" and any(n.endswith("_H") for n in comp_nets(ref))
    ]
    for idx, ref in enumerate(ctrl_smas):
        assign(ref, 54.0, 134.0 + idx * 16.0, 0.0)

    # 5. Monitor bus & temperature sensor next to J1 (strictly below North fanout y=71.5 and West of South fanout x=83.0!)
    for ref in nl.find(part="LM75B"):
        assign(ref, 74.0, 77.5, 0.0)
    assign("C26", 79.8, 75.595)
    mon_Idx = 0
    for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0])):
        if m.sheetname == "monitor" and ref not in placements:
            assign(ref, 74.0, 84.0 + mon_Idx * 4.5, 0.0)
            mon_Idx += 1

    # 6. High-Voltage Program Paths — dedicated SOUTH edge (opposite from North Triax!)
    # Die-side protection series resistors placed right at J1 South
    for ref in bnc.two_pin_between(nl, "R", "VPP", "VPP_PROT"):
        assign(ref, 102.5, 84.5, 270.0)
    for ref in bnc.two_pin_between(nl, "R", "PUMP_OUT", "PUMP_PROT"):
        assign(ref, 124.5, 85.5, 270.0)

    # Three HV channels along South edge: VPP (col 0), VPROG (col 1), PUMP_OUT (col 2)
    hv_cols = [
        ("VPP", "VPP_PROT", "VPP_SRC", "VPP_EN", "VPP_COIL", "VPP_DIV", 78.0),
        ("VPROG", "VPROG", "VPROG_SRC", "VPROG_EN", "VPROG_COIL", "VPROG_MON", 112.0),
        ("PUMP_OUT", "PUMP_PROT", "PUMP_PROT", "PUMP_SW", "PUMP_COIL", "PUMP_DIV", 146.0),
    ]
    assign("J19", 96.0, 153.0, 0.0)
    for label, relay_common, jack_net, en_net, coil_net, div_net, cx in hv_cols:
        # 0.1-inch THT header on South edge + parallel 50 ohm SMA jack right beside it
        for ref in nl.find(part="Conn_01x02", footprint="PinHeader_1x02"):
            if nl.net_of(ref, "1") == jack_net and metas[ref].sheetname == "program":
                assign(ref, cx - 4.0, 167.0, 0.0)
        for ref in nl.find(part="Conn_Coaxial"):
            if nl.net_of(ref, "1") == jack_net:
                assign(ref, cx + 11.0, 167.0, 0.0)
        # Changeover shorting relay above terminal block
        for ref in bnc.relay_of(nl, relay_common, "11"):
            assign(ref, cx - 8.0, 146.0, 0.0)
        # Relay driver N-FET, gate pull-down, flyback diode
        for ref in nl.find(part="Q_NMOS_GSD"):
            if nl.net_of(ref, "3") == coil_net:
                assign(ref, cx - 10.0, 126.0, 0.0)
        for ref in bnc.two_pin_between(nl, "R", en_net, "GND"):
            assign(ref, cx - 10.0, 120.0, 0.0)
        coil_supply = "5V_RAIL" if label == "PUMP_OUT" else "HV_COIL_5V"
        for ref in bnc.two_pin_between(nl, "D_Schottky", coil_supply, coil_net):
            assign(ref, cx - 3.0, 126.0, 0.0)
        # TVS diode (VPP_PROT, PUMP_PROT)
        for ref in bnc.two_pin_between(nl, "D_TVS", relay_common, "GND"):
            assign(ref, cx + 8.0, 125.0, 0.0)
        # Test point on protected HV net
        for ref, _pin in nl.pins(relay_common):
            if ref in metas and metas[ref].fp_id.startswith("TestPoint"):
                assign(ref, cx + 17.0, 125.0, 0.0)
        # Divider resistors
        for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0])):
            if m.sheetname == "program" and m.part == "R" and div_net in comp_nets(ref):
                if "GND" in comp_nets(ref):
                    assign(ref, cx + 8.0, 114.0, 0.0)
                else:
                    assign(ref, cx + 1.0, 114.0, 0.0)

    # VPROG 1R series resistor & TLV9062 dual op-amp buffer U5
    for ref in bnc.two_pin_between(nl, "R", "VPROG_SRC", "VPROG_R"):
        assign(ref, 116.0, 155.0, 0.0)
    for ref in nl.find(part="TLV9062xD"):
        assign(ref, 114.0, 104.0, 0.0)

    assign("C25", 119.8, 102.095)

    # Any remaining program-sheet components (e.g. hardware HV-armed warning LED + steering diodes, West of U5 at X=114)
    prog_rem = [
        ref for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0]))
        if m.sheetname == "program" and ref not in placements
    ]
    prog_xs = (78.0, 86.0, 94.0, 102.0, 126.0, 134.0)
    for idx, ref in enumerate(prog_rem):
        assign(ref, prog_xs[idx], 104.0, 0.0)

    # 7. East sector: Die supply decoupling near J1 + Power stage
    # Align the die capacitors with the south fanout of J1 pins 17, 25 and 27.
    assign("C6", 117.975, 93.5)
    assign("C7", 117.275, 90.5)
    assign("C8", 133.225, 85.25, 180)
    assign("R44", 134.825, 87.5, 180)

    # Bench power 0.1-inch THT headers on East edge
    for ref in nl.find(part="Conn_01x02", footprint="PinHeader_1x02"):
        if nl.net_of(ref, "1") == "BENCH_VIN":
            assign(ref, 226.0, 72.0, 270.0)
        elif nl.net_of(ref, "1") == "VDIE_BENCH":
            assign(ref, 226.0, 90.0, 270.0)

    # Keep the buck switching loop together, away from the die regulator.
    # C20 bypasses U3. C22 and C21 belong to U7, not the die supply.
    for ref, x, y, angle in (
        ("U2", 198, 75, 0),
        ("C1", 197.675, 78.1, 180),
        ("C2", 198.0, 72.25, 0),
        ("D15", 198, 69.5, 180),
        ("L1", 205, 74.0, 0),
        ("C3", 210, 75.475, 270),
        ("D14", 214, 81, 0),
        ("D16", 174, 77, 0),
        ("U3", 172, 90, 0),
        ("C20", 167, 88.35, 180),
        ("C23", 177.475, 86.45, 0),
        ("C5", 177.475, 89.0, 0),
        ("C4", 177.475, 91.55, 0),
        ("R37", 176.825, 93.7, 0),
        ("R35", 170.5, 95, 270),
        ("R36", 173.5, 95, 270),
        ("R33", 163, 87, 0),
        ("R34", 163, 91, 0),
        ("U7", 186, 90, 0),
        ("C22", 182.5, 89.825, 270),
        ("C21", 189.5, 89.825, 270),
        ("Q1", 162, 100, 0),
        ("Q2", 162, 95, 0),
        ("U4", 150, 90, 0),
        ("C24", 155.05, 92.15, 0),
        ("R39", 167, 100, 0),
        ("R40", 157, 100, 0),
        ("R41", 155.4, 89.25, 270),
        ("R42", 164, 81, 0),
        ("R43", 170, 81, 0),
        ("R77", 214, 91, 0),
        ("R78", 206, 91, 0),
        ("JP2", 216, 72, 90),
        ("JP4", 181, 105, 90),
    ):
        assign(ref, x, y, angle)

    # 8. South-East Bench Headers (Antifuse/Analog J11 + Analog SMAs + Spare headers J9, J10, ...)
    antifuse_hdrs = []
    spare_hdrs = []
    for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0])):
        if ref in placements:
            continue
        if "PinHeader_2x" in m.fp_id:
            if comp_nets(ref) & ANTIFUSE_NETS or "Antifuse" in m.value:
                antifuse_hdrs.append(ref)
            else:
                spare_hdrs.append(ref)

    for idx, ref in enumerate(antifuse_hdrs):
        assign(ref, 176.0 + idx * 14.0, 125.0, 0.0)

    analog_smas = [
        ref
        for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0]))
        if ref not in placements and m.part == "Conn_Coaxial"
    ]
    for idx, ref in enumerate(analog_smas):
        assign(ref, 190.0, 128.0 + idx * 15.0, 0.0)

    # On-board ESD & series protection bank for the 6 bare above-3.3 V silicon pads on J11
    # (placed in spacious SE grid East of J35/J36 at X = 204..218, Y = 122..152)
    for idx, bnet in enumerate(bnc.BARE_HV_HEADER_NETS):
        by = 122.0 + idx * 6.0
        hdr_net = f"{bnet}_H"
        esd_net = f"{bnet}_ESD"
        for ref in bnc.two_pin_between(nl, "R", bnet, hdr_net):
            assign(ref, 204.0, by, 0.0)
        if bnet in bnc.BARE_HV_RAIL_NETS:
            for ref in bnc.two_pin_between(nl, "D_TVS", hdr_net, "GND"):
                assign(ref, 212.0, by, 0.0)
        else:
            for ref in bnc.two_pin_between(nl, "R", hdr_net, esd_net, value="0R"):
                assign(ref, 211.0, by, 0.0)
            for ref in bnc.two_pin_between(nl, "D_TVS", esd_net, "GND"):
                assign(ref, 218.0, by, 0.0)

    for idx, ref in enumerate(spare_hdrs):
        assign(ref, 206.0 + idx * 16.0, 125.0, 0.0)

    # Supply & Antifuse TestPoints placed cleanly with >= 9 mm silk clearance from power jumpers
    rem_tps = [
        ref
        for ref, m in sorted(metas.items(), key=lambda kv: ref_sort_key(kv[0]))
        if ref not in placements and m.fp_id.startswith("TestPoint")
    ]
    for idx, ref in enumerate(rem_tps):
        col = idx % 15
        row = idx // 15
        assign(ref, 168.0 + col * 4.4, 113.5 + row * 4.8, 0.0)

    # 9. Generic fallback for any future schematic component not matched above
    fallback_idx = 0
    for ref in sorted(metas, key=ref_sort_key):
        if ref not in placements:
            assign(ref, 64.0 + (fallback_idx % 4) * 8.0, 84.0 + (fallback_idx // 4) * 8.0, 0.0)
            fallback_idx += 1

    # 10. Board-only mechanical M3 corner mounting holes (H1-H4) & global SMT optical fiducials (FID1-FID4)
    all_metas = dict(metas)
    for href, hx, hy, hfunc in CORNER_MOUNTING_HOLES:
        all_metas[href] = CompMeta(
            ref=href,
            value="MountingHole_3.2mm_M3",
            fp_id="MountingHole:MountingHole_3.2mm_M3",
            part="MountingHole",
            sheetname="",
            sheetfile="",
            full_path=f"/{uid('mech:' + href)}",
            datasheet="",
            description="Mounting Hole 3.2mm, M3, non-plated, center of 16.4mm Subble silicone foot landing zone",
            function=hfunc,
            lcsc="",
            is_dnp=False,
            excl_bom=True,
        )
        placements[href] = (round(hx, 3), round(hy, 3), 0.0)
    for href, hx, hy, hfunc in RISER_HOLES:
        all_metas[href] = CompMeta(
            ref=href,
            value="MountingHole_2.2mm_M2",
            fp_id="MountingHole:MountingHole_2.2mm_M2",
            part="MountingHole",
            sheetname="",
            sheetfile="",
            full_path=f"/{uid('mech:' + href)}",
            datasheet="",
            description="Mounting Hole 2.2mm, M2, non-plated, J1 riser standoff",
            function=hfunc,
            lcsc="",
            is_dnp=False,
            excl_bom=True,
        )
        placements[href] = (hx, hy, 0.0)
    for fref, fx, fy, ffunc in CORNER_FIDUCIALS:
        all_metas[fref] = CompMeta(
            ref=fref,
            value="Fiducial_1mm_Mask3mm",
            fp_id="Fiducial:Fiducial_1mm_Mask3mm",
            part="Fiducial",
            sheetname="",
            sheetfile="",
            full_path=f"/{uid('fid:' + fref)}",
            datasheet="",
            description="IPC-7351 global optical fiducial, 1.0mm bare ENIG F.Cu circle, 3.0mm F.Mask opening",
            function=ffunc,
            lcsc="",
            is_dnp=False,
            excl_bom=True,
        )
        placements[fref] = (round(fx, 3), round(fy, 3), 0.0)

    # Instantiate PlacedComp objects with exact world pad coordinates
    placed: dict[str, PlacedComp] = {}
    for ref, meta in sorted(all_metas.items(), key=lambda kv: ref_sort_key(kv[0])):
        tmpl = load_footprint_template(meta.fp_id, lib_dir, cache)
        x, y, rot = placements[ref]
        pcomp = PlacedComp(meta=meta, template=tmpl, x=x, y=y, rot=rot)
        for pdef in tmpl.pads:
            if not pdef.has_cu:
                continue
            wx, wy = local_to_world(x, y, rot, pdef.lx, pdef.ly)
            if int(round(rot)) % 180 == 90:
                pw, ph = pdef.sy, pdef.sx
            else:
                pw, ph = pdef.sx, pdef.sy
            net = nl.net_of(ref, pdef.num) or "" if pdef.num else ""
            pcomp.pads.append(
                PlacedPad(
                    ref=ref,
                    num=pdef.num,
                    net=net,
                    wx=round(wx, 4),
                    wy=round(wy, 4),
                    w=round(pw, 4),
                    h=round(ph, 4),
                    drill=pdef.drill,
                    is_tht=pdef.is_tht,
                )
            )
        placed[ref] = pcomp

    # Verify zero courtyard overlaps and all footprints inside board outline
    items = list(placed.values())
    for i, a in enumerate(items):
        ax0, ay0, ax1, ay1 = a.world_bbox()
        if ax0 < 1.0 or ay0 < 1.0 or ax1 > BOARD_W - 1.0 or ay1 > BOARD_H - 1.0:
            raise PcbError(
                f"footprint {a.meta.ref} bbox {(ax0, ay0, ax1, ay1)} outside board {BOARD_W}x{BOARD_H}"
            )
        for b in items[i + 1 :]:
            bx0, by0, bx1, by1 = b.world_bbox()
            if ax0 < bx1 - 0.05 and ax1 > bx0 + 0.05 and ay0 < by1 - 0.05 and ay1 > by0 + 0.05:
                raise PcbError(
                    f"courtyard overlap between {a.meta.ref} {(ax0, ay0, ax1, ay1)} "
                    f"and {b.meta.ref} {(bx0, by0, bx1, by1)}"
                )
    return placed


def route_guarded_bus(
    nl: bnc.Netlist,
    placed: dict[str, PlacedComp],
    segments: list[Segment],
    vias: list[Via],
) -> None:
    """Route the 9 guarded low-current lines on buried In1.Cu inside per-channel 3-layer stitched coaxial boxes."""
    mezz_ref = nl.find(part=bnc.MEZZANINE_PART)[0]
    j1 = placed[mezz_ref]
    j1_pads = {p.num: p for p in j1.pads}

    for k, gnet in enumerate(GUARDED_ORDER):
        shield_net = f"SHIELD_{gnet}"
        j1_pin = next(pin for net, pin in nl.of_part(mezz_ref) if net == gnet and pin != "MP")
        p_j1 = j1_pads[j1_pin]

        triax_ref = next(
            r for r, pin in nl.pins(gnet) if r != mezz_ref and pin == "1"
        )
        triax = placed[triax_ref]
        p_sig = next(p for p in triax.pads if p.num == "1")
        tx = p_sig.wx
        ty = p_sig.wy  # 16.5

        # 2.20 mm X-pitch vertical stems and planar V-shaped Y-pitch horizontal turns
        # (westbound k=0..2 turn at 35.6, 31.8, 28.0; eastbound k=3..8 turn at 29.9..48.9 -> zero crossings):
        stem_x = round(121.2 + k * 2.20, 4)  # 121.20 .. 138.80
        ry_k = round(68.2 + k * 0.42, 4)     # 68.20 .. 71.56 (F.Cu exit river just North of J1)
        entry_vy = 66.6                      # Single dogboned F.Cu -> In1.Cu entry via (>=4.5 mm clear of J1 SMD pads)
        cover_start_y = 65.25                # F.Cu & In2.Cu solid tunnel roofs start 1.35 mm North of entry via
        cover_end_y = 19.35                  # F.Cu & In2.Cu solid tunnel roofs end 2.85 mm South of CBJ70 Pad 1
        turn_y = (35.6, 31.8, 28.0, 29.9, 33.7, 37.5, 41.3, 45.1, 48.9)[k]

        # 1. Short F.Cu stub from J1 SMD pad to single entry via at (stem_x, entry_vy), then 100% buried on In1.Cu
        #    all the way into CBJ70 Pad 1's THT barrel (0 via at CBJ70).
        if gnet == "GUARD":
            east_x = 125.0
            segments.append(Segment(p_j1.wx, p_j1.wy, east_x, p_j1.wy, 0.14, "F.Cu", gnet))
            segments.append(Segment(east_x, p_j1.wy, east_x, ry_k, 0.14, "F.Cu", gnet))
            segments.append(Segment(east_x, ry_k, stem_x, ry_k, 0.14, "F.Cu", gnet))
        else:
            segments.append(Segment(p_j1.wx, p_j1.wy, p_j1.wx, ry_k, 0.14, "F.Cu", gnet))
            segments.append(Segment(p_j1.wx, ry_k, stem_x, ry_k, 0.14, "F.Cu", gnet))
        segments.append(Segment(stem_x, ry_k, stem_x, entry_vy, 0.14, "F.Cu", gnet))
        vias.append(Via(stem_x, entry_vy, 0.50, 0.25, gnet))

        segments.append(Segment(stem_x, entry_vy, stem_x, turn_y, 0.16, "In1.Cu", gnet))
        if abs(tx - stem_x) > 1e-4:
            segments.append(Segment(stem_x, turn_y, tx, turn_y, 0.18, "In1.Cu", gnet))
        segments.append(Segment(tx, turn_y, tx, ty, 0.18, "In1.Cu", gnet))

        # 2. Per-channel 3-layer rectangular coaxial tunnel on isolated SHIELD_<gnet>:
        #    - In1.Cu left & right sidewalls flanking the buried In1.Cu center signal
        #    - F.Cu solid top cover & In2.Cu solid bottom cover across the entire trunk
        #    - Dual-wall stitching via fences along BOTH sidewalls (~2.2 mm spacing)
        #    - Local bare-ENIG open-mask guard collars at (stem_x, entry_vy) and around CBJ70 Pad 1 -> Pad 2
        d_stem = 0.62
        d_turn = 0.85
        p2_x, p2_y = tx, round(ty - 2.54, 4)  # (tx, 13.96)
        gw_x, ge_x = round(tx - 2.35, 4), round(tx + 2.35, 4)
        gn_y, gs_y = round(ty - 1.15, 4), round(ty + 1.15, 4)
        neck_y = round(ty + 2.54, 4)  # 19.04
        collar_s_y = 67.35

        sw_x = round(stem_x - d_stem, 4)
        se_x = round(stem_x + d_stem, 4)
        nw_x = round(tx - d_turn, 4)
        ne_x = round(tx + d_turn, 4)

        if abs(tx - stem_x) <= 1e-4:
            west_wall = [
                (sw_x, entry_vy),
                (sw_x, cover_start_y),
                (sw_x, turn_y),
                (nw_x, turn_y),
                (nw_x, cover_end_y),
            ]
            east_wall = [
                (se_x, entry_vy),
                (se_x, cover_start_y),
                (se_x, turn_y),
                (ne_x, turn_y),
                (ne_x, cover_end_y),
            ]
        elif tx > stem_x:
            west_wall = [
                (sw_x, entry_vy),
                (sw_x, cover_start_y),
                (sw_x, round(turn_y - d_turn, 4)),
                (nw_x, round(turn_y - d_turn, 4)),
                (nw_x, cover_end_y),
            ]
            east_wall = [
                (se_x, entry_vy),
                (se_x, cover_start_y),
                (se_x, round(turn_y + d_turn, 4)),
                (ne_x, round(turn_y + d_turn, 4)),
                (ne_x, cover_end_y),
            ]
        else:
            west_wall = [
                (sw_x, entry_vy),
                (sw_x, cover_start_y),
                (sw_x, round(turn_y + d_turn, 4)),
                (nw_x, round(turn_y + d_turn, 4)),
                (nw_x, cover_end_y),
            ]
            east_wall = [
                (se_x, entry_vy),
                (se_x, cover_start_y),
                (se_x, round(turn_y - d_turn, 4)),
                (ne_x, round(turn_y - d_turn, 4)),
                (ne_x, cover_end_y),
            ]

        cbj_west = [(nw_x, cover_end_y), (nw_x, neck_y), (gw_x, gs_y), (gw_x, gn_y), (p2_x, p2_y)]
        cbj_east = [(ne_x, cover_end_y), (ne_x, neck_y), (ge_x, gs_y), (ge_x, gn_y), (p2_x, p2_y)]

        # Emit sidewalls + CBJ70 octagon on F.Cu, In1.Cu, In2.Cu
        for lyr in ("F.Cu", "In1.Cu", "In2.Cu"):
            for chain in (west_wall, east_wall, cbj_west, cbj_east):
                for i in range(len(chain) - 1):
                    ax, ay = chain[i]
                    bx, by = chain[i + 1]
                    w = 0.16 if (ay > 62.0 or by > 62.0) else 0.20
                    segments.append(Segment(ax, ay, bx, by, w, lyr, shield_net))
            # Extend both sidewall arms down to the southern collar vias at collar_s_y on F.Cu, In1.Cu, In2.Cu;
            # close the horizontal bottom bar only on In1.Cu & In2.Cu (F.Cu stays open in the center for the J1 entry stub).
            segments.append(Segment(sw_x, entry_vy, sw_x, collar_s_y, 0.16, lyr, shield_net))
            segments.append(Segment(se_x, entry_vy, se_x, collar_s_y, 0.16, lyr, shield_net))
            if lyr != "F.Cu":
                segments.append(Segment(sw_x, collar_s_y, se_x, collar_s_y, 0.16, lyr, shield_net))
            if lyr == "In2.Cu":
                segments.append(Segment(nw_x, neck_y, ne_x, neck_y, 0.20, lyr, shield_net))

        # Emit solid F.Cu top cover and In2.Cu bottom cover over the buried In1.Cu trunk, tied at exact vertices
        for cover_lyr in ("F.Cu", "In2.Cu"):
            segments.append(Segment(sw_x, cover_start_y, stem_x, cover_start_y, 0.20, cover_lyr, shield_net))
            segments.append(Segment(stem_x, cover_start_y, se_x, cover_start_y, 0.20, cover_lyr, shield_net))
            segments.append(Segment(stem_x, cover_start_y, stem_x, turn_y, 1.56, cover_lyr, shield_net))
            if abs(tx - stem_x) > 1e-4:
                segments.append(Segment(stem_x, turn_y, tx, turn_y, 1.96, cover_lyr, shield_net))
            segments.append(Segment(tx, turn_y, tx, cover_end_y, 1.96, cover_lyr, shield_net))
            segments.append(Segment(nw_x, cover_end_y, tx, cover_end_y, 0.20, cover_lyr, shield_net))
            segments.append(Segment(tx, cover_end_y, ne_x, cover_end_y, 0.20, cover_lyr, shield_net))

        # Emit local B.Cu guard collars ONLY at the J1 entry via barrel and around CBJ70 Pad 1 (B.Cu trunk stays empty!)
        segments.append(Segment(sw_x, cover_start_y, sw_x, entry_vy, 0.16, "B.Cu", shield_net))
        segments.append(Segment(sw_x, entry_vy, sw_x, collar_s_y, 0.16, "B.Cu", shield_net))
        segments.append(Segment(sw_x, collar_s_y, se_x, collar_s_y, 0.16, "B.Cu", shield_net))
        segments.append(Segment(se_x, collar_s_y, se_x, entry_vy, 0.16, "B.Cu", shield_net))
        segments.append(Segment(se_x, entry_vy, se_x, cover_start_y, 0.16, "B.Cu", shield_net))
        for chain in (cbj_west, cbj_east):
            for i in range(len(chain) - 1):
                ax, ay = chain[i]
                bx, by = chain[i + 1]
                segments.append(Segment(ax, ay, bx, by, 0.20, "B.Cu", shield_net))
        segments.append(Segment(nw_x, neck_y, ne_x, neck_y, 0.20, "B.Cu", shield_net))

        # Dual-wall SHIELD_<gnet> stitching via fence along BOTH west_wall and east_wall from cover_start_y Northward
        # (skipping chain[0] at y = entry_vy so shield vias keep >= 0.48 mm clearance from the (stem_x, entry_vy) signal via!)
        channel_vias: list[tuple[float, float]] = []

        def add_stitch_via(vx: float, vy: float) -> None:
            vx_r, vy_r = round(vx, 3), round(vy, 3)
            if all(math.hypot(vx_r - ox, vy_r - oy) >= 0.65 for ox, oy in channel_vias):
                channel_vias.append((vx_r, vy_r))
                vias.append(Via(vx_r, vy_r, 0.48, 0.25, shield_net))

        add_stitch_via(sw_x, collar_s_y)
        add_stitch_via(se_x, collar_s_y)
        for chain in (west_wall[1:], east_wall[1:]):
            for i in range(len(chain) - 1):
                ax, ay = chain[i]
                bx, by = chain[i + 1]
                seg_len = math.hypot(bx - ax, by - ay)
                steps = max(1, int(round(seg_len / 2.2)))
                for s_i in range(steps + 1):
                    t = s_i / steps
                    add_stitch_via(ax + (bx - ax) * t, ay + (by - ay) * t)

        # 3. Tie CBJ70's 4 outer shield legs (Pad 3 = GND at tx +/- 3.81, ty +/- 3.81) cleanly North to In1.Cu GND plane
        #    outside GUARD_KEEPOUT_POLY (y = 9.60 mm), staying completely outside the inner R=2.35 mm SHIELD_<gnet> ring!
        for sx_off in (-3.81, 3.81):
            gx = round(tx + sx_off, 4)
            gy_s = round(ty + 3.81, 4)
            gy_n = round(ty - 3.81, 4)
            gy_via = 9.60
            segments.append(Segment(gx, gy_s, gx, gy_n, 0.35, "F.Cu", "GND"))
            segments.append(Segment(gx, gy_n, gx, gy_via, 0.35, "F.Cu", "GND"))
            vias.append(Via(gx, gy_via, 0.60, 0.30, "GND"))


# A pin with a None anchor already reaches another terminal on F.Cu. A
# coordinate identifies a fanout via that the grid router still needs to join.
Anchors = dict[tuple[str, str], tuple[float, float] | None]


def route_local_circuits(
    placed: dict[str, PlacedComp],
    segments: list[Segment],
    vias: list[Via],
    anchors: Anchors,
    mezz_ref: str,
) -> None:
    """Keep power loops, Kelvin sense leads and oscillator traces on the component side."""
    pads = {(r, p.num): p for r, pc in placed.items() for p in pc.pads}

    def trace(pad: PlacedPad, points: tuple[tuple[float, float], ...], width: float) -> None:
        x, y = pad.wx, pad.wy
        for nx, ny in points:
            if (x, y) != (nx, ny):
                segments.append(Segment(x, y, nx, ny, width, "F.Cu", pad.net))
            x, y = nx, ny

    def join(start: str, end: str, *bends: tuple[float, float], width: float = 0.25) -> None:
        """Connect start to end. Only the latter remains a possible routing terminal."""
        a, b = (pads[tuple(key.split("."))] for key in (start, end))
        if not a.net or a.net != b.net:
            raise PcbError(f"local routing mismatch: {start} ({a.net}) to {end} ({b.net})")
        trace(a, (*bends, (b.wx, b.wy)), width)
        anchors[a.ref, a.num] = None

    def escape(pin: str, x: float, y: float, width: float = 0.2) -> None:
        pad = pads[tuple(pin.split("."))]
        # Exit the LQFP horizontally before splaying to internal signal vias.
        if pad.ref == "U1" and pad.num in ("7", "8", "9", "10", "11"):
            trace(pad, ((31.65, pad.wy), (x, y)), width)
        else:
            trace(pad, ((x, y),), width)
        vias.append(Via(x, y, 0.60, 0.30, pad.net))
        anchors[pad.ref, pad.num] = (x, y)

    # U2 buck: C1 supplies the switch, D15 returns to the same ground plane.
    # Take the fixed-output feedback from C3, clear of the switch node and L1.
    escape("C1.2", 197.5, 78, 0.5)
    escape("D15.2", 196, 71, 0.5)
    escape("C3.2", 210, 78.25, 0.5)
    join("U2.5", "U2.4", width=0.5)
    join("U2.4", "C1.1", width=0.55)
    join("U2.1", "C2.1")
    join("C2.2", "U2.6", width=0.4)
    join("D15.1", "C2.2", (200, 71.025), width=0.65)
    join("U2.6", "L1.1", width=0.55)
    join("L1.2", "C3.1", width=0.8)
    join("U2.3", "C3.1", (195, 75.95), (194.5, 76.45), (194.5, 79.5),
         (195.25, 80.25), (207.75, 80.25), (208.5, 79.5), (208.5, 75.5), width=0.2)

    # U3: OUT and OUTS must meet AT the output capacitor, even though
    # KiCad assigns them the same net. Keep SET local and away from SW.
    escape("C20.2", 166.75, 88.25, 0.5)
    join("U3.2", "U3.1")
    join("U3.1", "C20.1", (169.125, 89))
    join("U3.10", "C5.1", (174.35, 89), (174.7, 88.65), (175.65, 88.65))
    join("U3.9", "C5.1", (175.5, 89.5), width=0.16)
    join("C23.1", "C5.1", width=0.6)
    escape("C5.1", 177.5, 89, 0.5)
    join("C23.2", "C5.2", width=0.6)
    join("C4.2", "C5.2", width=0.5)
    escape("C23.2", 180.25, 86.45, 0.5)
    escape("C5.2", 180.25, 89, 0.5)
    # Return the SET resistor and CSET directly to the COUT ground pad.
    join("R37.2", "C4.2", (178.95, 93.7), width=0.35)
    join("U3.7", "C4.1", (174.95, 90.5), width=0.2)
    join("R37.1", "C4.1")
    join("U3.6", "R36.1", (174.25, 91), (174.25, 93.425), width=0.2)
    join("R35.2", "R36.1", (171.85, 95.825), width=0.2)

    # U7 supplies the MCU. U4 measures current at R41, using separate sense
    # traces to the two shunt pads. U5 and U6 also have local 100 nF bypasses.
    join("U7.3", "U7.1", (183.625, 90.95), (183.625, 89.05))
    join("U7.1", "C22.1", width=0.45)
    join("U7.5", "C21.1", width=0.45)
    join("U4.10", "R41.1", (153.4, 89), (154.0625, 88.3375), width=0.18)
    join("U4.9", "R41.2", (153.4, 89.5), (154.0625, 90.1625), width=0.18)
    join("U4.8", "U4.10", (150.95, 90), (150.95, 89), width=0.18)
    join("U4.6", "C24.1", (153.125, 91))
    join("U5.8", "C25.1", width=0.35)
    join("U6.8", "C26.1", width=0.35)

    # One bypass and return per U1 supply pair. Fan signals inwards where
    # necessary to leave room for the capacitors and HSE crystal.
    for pin, cap in ((16, 13), (32, 14), (48, 15), (64, 16), (1, 17)):
        join(f"U1.{pin}", f"C{cap}.1")
    for pin, x, y in ((15, 31, 58.75), (27, 25.75, 58), (31, 23.75, 58),
                      (47, 23, 65.25), (63, 30.25, 66)):
        escape(f"U1.{pin}", x, y, 0.25)
    for pin, x, y in ((7, 31, 63), (8, 29.5, 62.5), (9, 29.5, 61.5), (10, 31, 61), (11, 30, 59.75), (26, 26.5, 59.5), (30, 24.5, 59.5)):
        escape(f"U1.{pin}", x, y, 0.15)
    join("U1.28", "C12.1", (25.25, 54.575))
    join("U1.29", "C12.1", (24.75, 54.575))
    join("C12.1", "C11.1", (24.075, 53.4), (24.075, 51.95), width=0.2)
    join("R67.2", "C11.1", (23.975, 50))
    join("U1.5", "Y1.1", (34.4, 63.75), (35, 64.35), width=0.18)
    join("Y1.1", "C9.1", width=0.18)
    join("U1.6", "C10.1", (34.5, 63.25), (36.925, 60.825), width=0.18)
    join("C10.1", "Y1.3", width=0.18)

    # Use the existing mezzanine vias to avoid a second stub on either
    # supply. Each capacitor's power pad remains directly on its J1 route.
    join("C6.1", "C7.1", width=0.5)
    join("R44.2", "C8.1", width=0.4)
    for ref, pin in (("C7", "17"), ("C8", "25"), ("R44", "27")):
        p = pads[ref, "1"]
        via = anchors[mezz_ref, pin]
        if via is None or p.net != pads[mezz_ref, pin].net:
            raise PcbError(f"unexpected J1.{pin} power connection to {ref}")
        trace(p, (via,), 0.35)
        anchors[ref, "1"] = None


def fanout_mezzanine_and_gnd(
    nl: bnc.Netlist,
    placed: dict[str, PlacedComp],
    segments: list[Segment],
    vias: list[Via],
) -> Anchors:
    """Fan out J1's remaining 61 0.4 mm pads to >=0.85 mm grid endpoints and drop GND vias for SMD GND pads.

    Returns fanout via coordinates and marks terminals already wired locally.
    """
    mezz_ref = nl.find(part=bnc.MEZZANINE_PART)[0]
    j1 = placed[mezz_ref]
    j1_pads = {int(p.num): p for p in j1.pads if p.num.isdigit()}
    anchors: Anchors = {}

    # A. J1 North non-guarded pins: 70 down to 44 (27 pins, left-to-right x = 109.2 .. 119.6, y = 72.46)
    #    100% planar orthogonal river fan-out to exact 1.50 mm (3 grid cell!) pitch vias at y = 59.5!
    north_pins = list(range(70, 43, -1))
    for idx, pin in enumerate(north_pins):
        pad = j1_pads[pin]
        if len(nl.nets.get(pad.net, ())) <= 1 and pad.net.startswith(bnc.SPARE_PREFIX):
            continue
        yi = round(71.5 - 0.40 * idx, 4)  # 71.50 .. 61.10
        vx = round(66.0 + 1.50 * idx, 4)  # 66.00 .. 105.00 (< px and strictly West of GUARD_KEEPOUT_POLY!)
        vy = 59.5
        segments.append(Segment(pad.wx, pad.wy, pad.wx, yi, 0.15, "F.Cu", pad.net))
        segments.append(Segment(pad.wx, yi, vx, yi, 0.15, "F.Cu", pad.net))
        segments.append(Segment(vx, yi, vx, vy, 0.18, "F.Cu", pad.net))
        vias.append(Via(vx, vy, 0.60, 0.30, pad.net))
        anchors[(mezz_ref, str(pin))] = (vx, vy)

    # B. J1 South non-guarded pins: 1 to 34 (left-to-right x = 109.2 .. 122.4, y = 75.54)
    #    Planar orthogonal river fan-out split into West (1..10), VPP (11), Mid (12..19), PUMP_OUT (20), East (21..34)!
    vpp_r = bnc.two_pin_between(nl, "R", "VPP", "VPP_PROT")[0]
    pump_r = bnc.two_pin_between(nl, "R", "PUMP_OUT", "PUMP_PROT")[0]
    p_vpp_r = next(p for p in placed[vpp_r].pads if p.net == "VPP")
    p_pump_r = next(p for p in placed[pump_r].pads if p.net == "PUMP_OUT")

    # Pins 1..10 -> river West to vx = 83.0 + 1.50 * i (83.0 .. 96.5) at vy = 81.5
    for idx, pin in enumerate(range(1, 11)):
        pad = j1_pads[pin]
        if len(nl.nets.get(pad.net, ())) <= 1 and pad.net.startswith(bnc.SPARE_PREFIX):
            continue
        yi = round(77.53 + 0.32 * idx, 4)  # 77.53 .. 80.41, south of the riser standoff at H5
        vx = round(83.0 + 1.50 * idx, 4)  # 83.00 .. 96.50
        vy = 81.5
        segments.append(Segment(pad.wx, pad.wy, pad.wx, yi, 0.15, "F.Cu", pad.net))
        segments.append(Segment(pad.wx, yi, vx, yi, 0.15, "F.Cu", pad.net))
        segments.append(Segment(vx, yi, vx, vy, 0.18, "F.Cu", pad.net))
        vias.append(Via(vx, vy, 0.60, 0.30, pad.net))
        anchors[(mezz_ref, str(pin))] = (vx, vy)

    # Pin 11 (VPP) -> South below y=80.10, West to R40 (102.5, 84.5)
    p11 = j1_pads[11]
    segments.append(Segment(p11.wx, p11.wy, p11.wx, 81.2, 0.18, "F.Cu", "VPP"))
    segments.append(Segment(p11.wx, 81.2, p_vpp_r.wx, 81.2, 0.30, "F.Cu", "VPP"))
    segments.append(Segment(p_vpp_r.wx, 81.2, p_vpp_r.wx, p_vpp_r.wy, 0.35, "F.Cu", "VPP"))
    anchors[(mezz_ref, "11")] = (p_vpp_r.wx, p_vpp_r.wy)

    # Pins 21..34 (from pin 34 inward to pin 21: m = 0..13) -> river East to vx = 147.5 - 1.50 * m (147.5 .. 128.0) at vy = 83.0
    for m, pin in enumerate(range(34, 20, -1)):
        pad = j1_pads[pin]
        if len(nl.nets.get(pad.net, ())) <= 1 and pad.net.startswith(bnc.SPARE_PREFIX):
            continue
        ym = round(77.53 + 0.332 * m, 4)  # 77.53 .. 81.846, south of the riser standoff at H6
        vx = round(147.5 - 1.50 * m, 4)  # 147.50 .. 128.00
        vy = 83.0
        segments.append(Segment(pad.wx, pad.wy, pad.wx, ym, 0.15, "F.Cu", pad.net))
        segments.append(Segment(pad.wx, ym, vx, ym, 0.15, "F.Cu", pad.net))
        segments.append(Segment(vx, ym, vx, vy, 0.18, "F.Cu", pad.net))
        vias.append(Via(vx, vy, 0.60, 0.30, pad.net))
        anchors[(mezz_ref, str(pin))] = (vx, vy)

    # Pin 20 (PUMP_OUT) -> South below y=81.70, East to R45 (124.5, 85.5)
    p20 = j1_pads[20]
    segments.append(Segment(p20.wx, p20.wy, p20.wx, 82.6, 0.18, "F.Cu", "PUMP_OUT"))
    segments.append(Segment(p20.wx, 82.6, p_pump_r.wx, 82.6, 0.30, "F.Cu", "PUMP_OUT"))
    segments.append(Segment(p_pump_r.wx, 82.6, p_pump_r.wx, p_pump_r.wy, 0.35, "F.Cu", "PUMP_OUT"))
    anchors[(mezz_ref, "20")] = (p_pump_r.wx, p_pump_r.wy)

    # Pins 12..16 (left 5 of middle 8) -> river West to vx = 107.0 + 1.50 * k (107.0 .. 113.0) at vy = 88.5
    for k, pin in enumerate(range(12, 17)):
        pad = j1_pads[pin]
        if len(nl.nets.get(pad.net, ())) <= 1 and pad.net.startswith(bnc.SPARE_PREFIX):
            continue
        yk = round(83.6 + 0.45 * k, 4)  # 83.60 .. 85.40
        vx = round(107.0 + 1.50 * k, 4)  # 107.0 .. 113.0 (< px!)
        vy = 88.5
        segments.append(Segment(pad.wx, pad.wy, pad.wx, yk, 0.15, "F.Cu", pad.net))
        segments.append(Segment(pad.wx, yk, vx, yk, 0.15, "F.Cu", pad.net))
        segments.append(Segment(vx, yk, vx, vy, 0.18, "F.Cu", pad.net))
        vias.append(Via(vx, vy, 0.60, 0.30, pad.net))
        anchors[(mezz_ref, str(pin))] = (vx, vy)

    # Pins 19, 18, 17 (right 3 of middle 8) -> river East to vx = 119.5 - 1.50 * m (119.5, 118.0, 116.5) at vy = 88.5
    for m, pin in enumerate((19, 18, 17)):
        pad = j1_pads[pin]
        if len(nl.nets.get(pad.net, ())) <= 1 and pad.net.startswith(bnc.SPARE_PREFIX):
            continue
        ym = round(83.6 + 0.45 * m, 4)  # 83.60 .. 84.50
        vx = round(119.5 - 1.50 * m, 4)  # 119.5, 118.0, 116.5 (> px!)
        vy = 88.5
        w = 0.25 if pad.net == "VPROG" else 0.18
        segments.append(Segment(pad.wx, pad.wy, pad.wx, ym, 0.15, "F.Cu", pad.net))
        segments.append(Segment(pad.wx, ym, vx, ym, 0.15, "F.Cu", pad.net))
        segments.append(Segment(vx, ym, vx, vy, w, "F.Cu", pad.net))
        vias.append(Via(vx, vy, 0.60, 0.30, pad.net))
        anchors[(mezz_ref, str(pin))] = (vx, vy)

    route_local_circuits(placed, segments, vias, anchors, mezz_ref)

    # C2. Splay fan-out for 0.50 mm pitch 10-pin SMD ICs (LT3045 DFN-10, INA228 TSSOP-10):
    #     First exit straight horizontally past pad tip, THEN splay to 1.0 mm vertical spacing!
    for ref, pc in sorted(placed.items(), key=lambda kv: ref_sort_key(kv[0])):
        if pc.meta.fp_id not in (
            "Package_DFN_QFN:DFN-10-1EP_3x3mm_P0.5mm_EP1.65x2.38mm",
            "Package_SO:TSSOP-10_3x3mm_P0.5mm",
        ):
            continue
        for pad in pc.pads:
            if (ref, pad.num) in anchors:
                continue
            if not pad.num or not pad.net or pad.net == "GND" or pad.net.startswith("unconnected-("):
                continue
            ly = round(pad.wy - pc.y, 3)  # -1.0, -0.5, 0.0, +0.5, +1.0
            side = -1.0 if pad.wx < pc.x else 1.0
            row_idx = int(round((ly + 1.0) / 0.5))  # 0..4
            tip_x = round(pad.wx + side * (pad.w / 2 + 0.45), 4)
            vx = pc.x + side * (4.0 if (row_idx % 2 == 0) else 5.0)
            vy = pc.y + round(ly * 2.0, 2)
            segments.append(Segment(pad.wx, pad.wy, tip_x, pad.wy, 0.15, "F.Cu", pad.net))
            segments.append(Segment(tip_x, pad.wy, vx, vy, 0.15, "F.Cu", pad.net))
            vias.append(Via(vx, vy, 0.60, 0.30, pad.net))
            anchors[(ref, pad.num)] = (vx, vy)
    # C3. Disjoint 4-sided planar river fan-out for 0.50 mm pitch LQFP-64 (STM32G431RBT6):
    #     West/East rivers stay strictly in |dx| in [5.675..10.0], |dy| <= 8.0;
    #     North/South rivers stay in |dx| <= 3.75 out to |dy| >= 9.20, then splay to |dx| <= 8.0 at |dy| = 12.5!
    for ref, pc in sorted(placed.items(), key=lambda kv: ref_sort_key(kv[0])):
        if pc.meta.fp_id != "Package_QFP:LQFP-64_10x10mm_P0.5mm":
            continue
        for pad in pc.pads:
            if (
                not pad.num
                or not pad.net
                or (ref, pad.num) in anchors
                or pad.net in ("GND", "USB_DM", "USB_DP")
                or pad.net.startswith("unconnected-(")
            ):
                continue
            dx_p = round(pad.wx - pc.x, 3)
            dy_p = round(pad.wy - pc.y, 3)
            if abs(dx_p) > abs(dy_p):
                sx = -1.0 if dx_p < 0 else 1.0
                sy = -1.0 if dy_p < 0 else 1.0
                # k = 0 (outermost |dy|=3.75) .. 7 (innermost |dy|=0.25)
                k = int(round((3.75 - abs(dy_p)) / 0.5))
                if sx > 0 and sy < 0:
                    turn_x, vx, vy = 35.6 + 0.4 * k, 38.5, 54.0 + k
                elif sx < 0 and sy > 0 and k in (6, 7):
                    # Keep lower-west inner signals (pin 41 SDA0 wy=62.25, pin 42 T_CLK wy=62.75) >=0.84 mm north
                    # of USB_DM (y=64.27) while maintaining >=0.35 mm clearance to pin 40 SCL0 (wy=61.75)!
                    if k == 7:
                        turn_x, vx, vy = 17.0, 17.0, 62.0
                    else:
                        turn_x, vx, vy = 18.5, 18.5, 63.0
                else:
                    turn_x = round(pc.x + sx * (6.80 + 0.38 * k), 4)
                    vy = round(pc.y + sy * (8.0 - 1.0 * k), 4)
                    vx = round(pc.x + sx * 10.0, 4)
                segments.append(Segment(pad.wx, pad.wy, turn_x, pad.wy, 0.15, "F.Cu", pad.net))
                segments.append(Segment(turn_x, pad.wy, turn_x, vy, 0.15, "F.Cu", pad.net))
                segments.append(Segment(turn_x, vy, vx, vy, 0.15, "F.Cu", pad.net))
                vias.append(Via(vx, vy, 0.60, 0.30, pad.net))
                anchors[(ref, pad.num)] = (vx, vy)
            else:
                sy = -1.0 if dy_p < 0 else 1.0
                sx = -1.0 if dx_p < 0 else 1.0
                k = int(round((3.75 - abs(dx_p)) / 0.5))
                turn_y = round(pc.y + sy * (9.20 + 0.38 * k), 4)
                vx = round(pc.x + sx * (8.0 - 1.0 * k), 4)
                vy = round(pc.y + sy * 12.5, 4)
                segments.append(Segment(pad.wx, pad.wy, pad.wx, turn_y, 0.15, "F.Cu", pad.net))
                segments.append(Segment(pad.wx, turn_y, vx, turn_y, 0.15, "F.Cu", pad.net))
                segments.append(Segment(vx, turn_y, vx, vy, 0.15, "F.Cu", pad.net))
                vias.append(Via(vx, vy, 0.60, 0.30, pad.net))
                anchors[(ref, pad.num)] = (vx, vy)

    # C4. Zero-via F.Cu differential flow-through routing for USB_DM / USB_DP:
    #     J18 (Molex 105057-0001 vertical USB-A at (5.0, 55.5, 270.0), Pad 2 DM=(5.0, 58.0), Pad 3 DP=(5.0, 60.0))
    #     -> inline flow-through U8 (USBLC6-2SC6 at (14.0, 64.5, 0.0): DM 1->6 at y=63.55, DP 3->4 at y=65.45, 0 stubs)
    #     -> U1 (STM32G431RBT6 at (27.0, 62.0, 180.0): Pad 45 PA11/USB_DM=(21.325, 64.25), Pad 46 PA12/USB_DP=(21.325, 64.75)).
    #     Microstrip geometry over continuous unbroken In1.Cu GND (h = 0.200 mm FR-4 prepreg, er = 4.5, 1 oz 35 um F.Cu):
    #     w = 0.26 mm, edge-to-edge gap s = 0.20 mm (0.46 mm center pitch, nominal 90-ohm differential target), 45-deg bends,
    #     length-matched to < 0.01 mm skew (L_DM = 20.342 mm, L_DP = 20.342 mm), 0 signal vias!
    #     Coupled vs. uncoupled extent (measured by tests.test_board_pcb.UsbDifferentialPairTest): the pair is edge-coupled
    #     at s = 0.20 mm only where the geometry allows (~44 % of the length: J18 -> U8 mid-run and U8 -> U1). It is NOT
    #     coupled (a) at the J18 pad breakout (pads 2/3 are 2.0 mm apart) and (b) through U8, whose signal pads
    #     1/3 (and 6/4) sit 1.90 mm apart (1.64 mm edge gap) with GND pin 2 and VUSB_RAW pin 5 (stub + via at x = 16.50)
    #     between them, so the pair cannot converge between x = 11.27 and x = 17.10 mm. Evidence for the wide section:
    #     uncoupled each trace is a 0.26 mm microstrip, Z0 ~ 57 ohm (IPC-2141, h = 0.200, er = 4.5, t = 35 um), so the
    #     uncoupled differential impedance is ~ 2*Z0 = 114 ohm (rho ~ +0.12 vs 90 ohm). The 5.83 mm section is ~ 36 ps
    #     long against a >= 4 ns full-speed (12 Mbps) edge. These are analytic estimates.
    #     Confirm the actual dielectric, copper and solder mask parameters with the fab before release.
    dm_pts = (
        (5.00, 58.00),
        (5.98, 58.00),
        (7.16, 59.18),
        (7.16, 61.59),
        (7.85, 62.28),
        (10.00, 62.28),
        (11.27, 63.55),
        (12.8625, 63.55),
        (15.1375, 63.55),
        (17.10, 63.55),
        (17.82, 64.27),
        (20.65, 64.27),
        (20.67, 64.25),
        (21.325, 64.25),
    )
    dp_pts = (
        (5.00, 60.00),
        (6.10, 60.00),
        (6.70, 60.60),
        (6.70, 61.78),
        (7.66, 62.74),
        (9.81, 62.74),
        (10.30, 63.23),
        (10.30, 64.53),
        (11.22, 65.45),
        (12.8625, 65.45),
        (15.1375, 65.45),
        (17.10, 65.45),
        (17.82, 64.73),
        (20.65, 64.73),
        (20.67, 64.75),
        (21.325, 64.75),
    )
    for net_usb, pts_usb in (("USB_DM", dm_pts), ("USB_DP", dp_pts)):
        for idx_pt in range(len(pts_usb) - 1):
            x1_u, y1_u = pts_usb[idx_pt]
            x2_u, y2_u = pts_usb[idx_pt + 1]
            # Taper from w=0.26 mm (coupled trunk) to w=0.24 mm for the final 0.675 mm entry into 0.50 mm LQFP-64 pads
            w_u = 0.24 if idx_pt >= len(pts_usb) - 2 else 0.26
            segments.append(Segment(x1_u, y1_u, x2_u, y2_u, w_u, "F.Cu", net_usb))

    # U8 (USBLC6-2SC6 at (14.0, 64.5, 0.0)) symmetric center-pin breakouts:
    #   Pin 2 (GND at (12.8625, 64.50)) -> dedicated GND stitch via at (11.55, 64.50) into solid In1.Cu GND
    #   Pin 5 (VUSB_RAW at (15.1375, 64.50)) -> 0.50 mm grid via at (16.50, 64.50) to local 100 nF bypass cap & JP_USB
    u8_pre_gnd_pads: set[tuple[str, str]] = set()
    for ref, pc in sorted(placed.items(), key=lambda kv: ref_sort_key(kv[0])):
        if pc.meta.part != "USBLC6-2SC6":
            continue
        p_map = {p.num: p for p in pc.pads if p.num}
        p2, p5 = p_map["2"], p_map["5"]
        gvx = round(pc.x - 2.45, 4)  # 11.55
        segments.append(Segment(p2.wx, p2.wy, gvx, p2.wy, 0.25, "F.Cu", "GND"))
        vias.append(Via(gvx, p2.wy, 0.60, 0.30, "GND"))
        u8_pre_gnd_pads.add((ref, "2"))
        vvx = round((pc.x + 2.50) / 0.5) * 0.5  # 16.50 (exact 0.5 mm router grid)
        segments.append(Segment(p5.wx, p5.wy, vvx, p5.wy, 0.25, "F.Cu", "VUSB_RAW"))
        vias.append(Via(vvx, p5.wy, 0.60, 0.30, "VUSB_RAW"))
        anchors[(ref, "5")] = (vvx, p5.wy)

    # C. Explicit grounded screen trace between J1's North/East guarded sector and South HV program paths!
    segments.append(Segment(106.0, 74.0, 119.0, 74.0, 0.30, "F.Cu", "GND"))
    vias.append(Via(106.0, 74.0, 0.60, 0.30, "GND"))
    vias.append(Via(119.0, 74.0, 0.60, 0.30, "GND"))

    # D. Drop conflict-free GND escape vias to In1.Cu for every SMD GND pad on the board!
    all_pads: list[PlacedPad] = [p for pc in placed.values() for p in pc.pads]

    def gnd_via_ok(vx: float, vy: float, src_pad: PlacedPad) -> bool:
        if vx < 2.5 or vy < 2.5 or vx > BOARD_W - 2.5 or vy > BOARD_H - 2.5:
            return False
        if any(
            point_in_poly(vx + px_off, vy + py_off, GUARD_KEEPOUT_POLY)
            for px_off, py_off in ((0.0, 0.0), (-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0))
        ):
            return False
        if any(math.hypot(vx - hx, vy - hy) < SUBBLE_FOOT_RAD + 0.8 for _, hx, hy, _ in CORNER_MOUNTING_HOLES):
            return False
        if any(math.hypot(vx - fx, vy - fy) < FIDUCIAL_KEEP_RAD + 0.8 for _, fx, fy, _ in CORNER_FIDUCIALS):
            return False
        # Stay clear of ALL SMD pads (including src_pad: >=0.165 mm mask dam & >=0.315 mm drill clearance -> 0 VIPPO!),
        # non-GND pads, existing vias, and existing non-GND segments.
        stub_w = 0.18
        stub_r = stub_w / 2
        for op in all_pads:
            if not op.is_tht:
                dx_smd = max(0.0, abs(vx - op.wx) - op.w / 2.0)
                dy_smd = max(0.0, abs(vy - op.wy) - op.h / 2.0)
                if math.hypot(dx_smd, dy_smd) < (0.30 + 0.165):
                    return False
            if op is src_pad:
                continue
            clr = 0.56 if op.net in HV_ALL_NETS else 0.22
            if op.net == "GND":
                if abs(vx - op.wx) < (0.30 + op.w / 2) and abs(vy - op.wy) < (0.30 + op.h / 2):
                    return False
            else:
                if abs(vx - op.wx) < (0.30 + op.w / 2 + clr) and abs(vy - op.wy) < (0.30 + op.h / 2 + clr):
                    return False
                if GridRouter._seg_hits_box(
                    src_pad.wx,
                    src_pad.wy,
                    vx,
                    vy,
                    op.wx - op.w / 2 - stub_r - clr,
                    op.wy - op.h / 2 - stub_r - clr,
                    op.wx + op.w / 2 + stub_r + clr,
                    op.wy + op.h / 2 + stub_r + clr,
                ):
                    return False
        for ev in vias:
            if ev.net == "GND" and math.hypot(vx - ev.x, vy - ev.y) < 0.65:
                return False
            if ev.net != "GND":
                clr = 0.60 if ev.net in HV_ALL_NETS else 0.28
                if math.hypot(vx - ev.x, vy - ev.y) < (0.30 + ev.size / 2 + clr):
                    return False
        for seg in segments:
            if seg.net == "GND":
                continue
            clr = 0.60 if seg.net in HV_ALL_NETS else 0.28
            if math.sqrt(seg_dist_sq(seg.x1, seg.y1, seg.x2, seg.y2, vx, vy)) < (0.30 + seg.width / 2 + clr):
                return False
            if seg.layer == "F.Cu":
                if seg_seg_dist(src_pad.wx, src_pad.wy, vx, vy, seg.x1, seg.y1, seg.x2, seg.y2) < (
                    0.125 + seg.width / 2 + clr
                ):
                    return False
        return True

    candidate_offsets = [
        (dx, dy)
        for dist in (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.2)
        for dx, dy in (
            (0.0, dist),
            (0.0, -dist),
            (dist, 0.0),
            (-dist, 0.0),
            (dist, dist),
            (-dist, dist),
            (dist, -dist),
            (-dist, -dist),
        )
    ]

    for ref, pc in sorted(placed.items(), key=lambda kv: ref_sort_key(kv[0])):
        if ref in (mezz_ref, "U1"):
            continue  # Dedicated ground vias above.
        # If component has a central exposed thermal GND pad (e.g. LT3045 DFN-10-1EP pad 11), dogbone two GND vias
        # cleanly North and South outside the exposed pad (>=0.26 mm solder-mask dam, 0 VIPPO / 0 paste wicking!)
        # and tie outer SMD GND pins inward to the exposed pad on F.Cu so outer routing channels stay wide open!
        ep_pads = [
            p
            for p in pc.pads
            if len(pc.pads) >= 8
            and p.net == "GND"
            and not p.is_tht
            and p.w >= 1.4
            and p.h >= 1.4
            and abs(p.wx - pc.x) < 0.1
            and abs(p.wy - pc.y) < 0.1
        ]
        smd_gnds = [p for p in pc.pads if p.net == "GND" and not p.is_tht]
        if ep_pads:
            ep = ep_pads[0]
            ep_off = math.ceil(((ep.h / 2.0) + 0.70) * 2.0) / 2.0  # 2.00 mm (exact 0.5 mm grid) -> 0.51 mm mask dam!
            for sign in (-1.0, 1.0):
                vy_ep = round(pc.y + sign * ep_off, 4)
                vias.append(Via(pc.x, vy_ep, 0.60, 0.30, "GND"))
                segments.append(Segment(pc.x, pc.y, pc.x, vy_ep, 0.45, "F.Cu", "GND"))
            for pad in smd_gnds:
                if pad is ep:
                    continue
                segments.append(Segment(pad.wx, pad.wy, pc.x, pad.wy, 0.16, "F.Cu", "GND"))
                segments.append(Segment(pc.x, pad.wy, pc.x, pc.y, 0.20, "F.Cu", "GND"))
            continue

        # Multi-pin ICs (SOIC, TSSOP without conflicting center pad): route their SMD GND pins inward
        # to a single GND via at the package center (pc.x, pc.y) when unobstructed, keeping exterior escape lanes clear!
        center_blocked = any(
            abs(pc.x - p.wx) < (p.w / 2 + 0.55) and abs(pc.y - p.wy) < (p.h / 2 + 0.55)
            for p in pc.pads
        )
        if (
            smd_gnds
            and len(pc.pads) >= 6
            and not center_blocked
            and not pc.meta.fp_id.startswith("Connector_USB:")
        ):
            vias.append(Via(pc.x, pc.y, 0.60, 0.30, "GND"))
            for pad in smd_gnds:
                if abs(pad.wy - pc.y) > abs(pad.wx - pc.x):
                    segments.append(Segment(pad.wx, pad.wy, pad.wx, pc.y, 0.16, "F.Cu", "GND"))
                    segments.append(Segment(pad.wx, pc.y, pc.x, pc.y, 0.20, "F.Cu", "GND"))
                else:
                    segments.append(Segment(pad.wx, pad.wy, pc.x, pad.wy, 0.16, "F.Cu", "GND"))
                    segments.append(Segment(pc.x, pad.wy, pc.x, pc.y, 0.20, "F.Cu", "GND"))
            continue

        for pad in pc.pads:
            if pad.net != "GND" or pad.is_tht or (ref, pad.num) in u8_pre_gnd_pads:
                continue
            if (ref, pad.num) in anchors:
                continue
            placed_via = False
            for ox, oy in candidate_offsets:
                vx = round((pad.wx + ox) / 0.25) * 0.25
                vy = round((pad.wy + oy) / 0.25) * 0.25
                if gnd_via_ok(vx, vy, pad):
                    segments.append(Segment(pad.wx, pad.wy, vx, vy, 0.18, "F.Cu", "GND"))
                    vias.append(Via(vx, vy, 0.60, 0.30, "GND"))
                    placed_via = True
                    break
            if not placed_via:
                raise PcbError(f"could not place GND escape via for {ref} pad {pad.num} at ({pad.wx}, {pad.wy})")

    return anchors


class GridRouter:
    """3-layer (F.Cu=0, In2.Cu=1, B.Cu=2) 0.5 mm A* router with exact net-aware clearances."""

    def __init__(
        self,
        placed: dict[str, PlacedComp],
        segments: list[Segment],
        vias: list[Via],
    ) -> None:
        self.placed = placed
        self.segments = segments
        self.vias = vias
        # occ[layer][gx * GH + gy] stores net string of occupying copper (or "__KEEP__" for hard keepout)
        # To support variable clearances cleanly, we store exact obstacle primitives AND a fast spatial grid!
        self.size = GW * GH
        # Fast grid occupancy: for standard radius (r_clear + r_track <= 0.45 mm -> 1 grid cell margin)
        # We store `owner[l][idx]`: "" = free, net_name = owned by single net, "__MULTI__" = blocked for all nets!
        # Wait: when blocking a neighborhood around copper of `net_a`, cells inside `net_a`'s clearance halo are FREE for `net_a` itself,
        # and BLOCKED for any `net_b != net_a`!
        # Storing `halo[l][idx]` as:
        #   0 = completely free
        #   >0 = net_id (only that net_id may use this cell!)
        #   -1 = blocked for ALL nets (overlap of >=2 distinct nets' halos, or board edge / guarded keepout!)
        # IS O(1) PER A* NEIGHBOR CHECK AND HANDLES SAME-NET SELF-APPROACH WITH ZERO FALSE BLOCKS!!
        self.halo = [[0] * self.size for _ in range(3)]
        self.via_halo = [0] * self.size  # union across all 4 layers (including In1.Cu guard rings & THT drills!)
        self.hv_halo = [[0] * self.size for _ in range(3)]  # wider halo (0.85 mm) queried ONLY when routing HV nets!
        self.hv_via_halo = [0] * self.size
        self.net_to_id: dict[str, int] = {}
        self.tht_grid_xy: set[tuple[int, int, int]] = set()

    def _nid(self, net: str) -> int:
        if not net:
            return -1
        nid = self.net_to_id.get(net)
        if nid is None:
            nid = len(self.net_to_id) + 1
            self.net_to_id[net] = nid
        return nid

    def _mark_box(self, arr: list[int], x0: float, y0: float, x1: float, y1: float, nid: int) -> None:
        gx0 = max(0, int(math.ceil((x0 - 1e-6) / GRID)))
        gx1 = min(GW - 1, int(math.floor((x1 + 1e-6) / GRID)))
        gy0 = max(0, int(math.ceil((y0 - 1e-6) / GRID)))
        gy1 = min(GH - 1, int(math.floor((y1 + 1e-6) / GRID)))
        for gx in range(gx0, gx1 + 1):
            base = gx * GH
            for gy in range(gy0, gy1 + 1):
                cur = arr[base + gy]
                if cur == 0:
                    arr[base + gy] = nid
                elif cur != nid:
                    arr[base + gy] = -1

    def _mark_seg(
        self, arr: list[int], x1: float, y1: float, x2: float, y2: float, rad: float, nid: int
    ) -> None:
        gx0 = max(0, int(math.floor((min(x1, x2) - rad) / GRID)))
        gx1 = min(GW - 1, int(math.ceil((max(x1, x2) + rad) / GRID)))
        gy0 = max(0, int(math.floor((min(y1, y2) - rad) / GRID)))
        gy1 = min(GH - 1, int(math.ceil((max(y1, y2) + rad) / GRID)))
        r2 = rad * rad
        for gx in range(gx0, gx1 + 1):
            wx = gx * GRID
            base = gx * GH
            for gy in range(gy0, gy1 + 1):
                wy = gy * GRID
                if seg_dist_sq(x1, y1, x2, y2, wx, wy) <= r2:
                    cur = arr[base + gy]
                    if cur == 0:
                        arr[base + gy] = nid
                    elif cur != nid:
                        arr[base + gy] = -1

    def _mark_rect_keepout(
        self, arr: list[int], cx: float, cy: float, w: float, h: float, margin: float
    ) -> None:
        """Hard-block (-1, even same-net) every grid point within Euclidean ``margin`` of rectangle (cx, cy, w, h)."""
        gx0 = max(0, int(math.floor((cx - w / 2 - margin) / GRID)))
        gx1 = min(GW - 1, int(math.ceil((cx + w / 2 + margin) / GRID)))
        gy0 = max(0, int(math.floor((cy - h / 2 - margin) / GRID)))
        gy1 = min(GH - 1, int(math.ceil((cy + h / 2 + margin) / GRID)))
        for gx in range(gx0, gx1 + 1):
            wx = gx * GRID
            dx = max(0.0, abs(wx - cx) - w / 2.0)
            base = gx * GH
            for gy in range(gy0, gy1 + 1):
                wy = gy * GRID
                dy = max(0.0, abs(wy - cy) - h / 2.0)
                if math.hypot(dx, dy) < margin:
                    arr[base + gy] = -1

    def initialize_obstacles(self) -> None:
        # 1. Board edge margin (2.0 mm)
        for gx in range(GW):
            wx = gx * GRID
            base = gx * GH
            for gy in range(GH):
                wy = gy * GRID
                if wx < 2.0 or wy < 2.0 or wx > BOARD_W - 2.0 or wy > BOARD_H - 2.0:
                    for l in range(3):
                        self.halo[l][base + gy] = -1
                        self.hv_halo[l][base + gy] = -1
                    self.via_halo[base + gy] = -1
                    self.hv_via_halo[base + gy] = -1

        # 2. Guarded low-current corridor + 1.5 mm margin blocked on ALL layers!
        for gx in range(int(80.0 / GRID), int(225.0 / GRID) + 1):
            wx = gx * GRID
            base = gx * GH
            for gy in range(int(11.0 / GRID), int(78.0 / GRID) + 1):
                wy = gy * GRID
                if any(
                    point_in_poly(wx + ox, wy + oy, GUARD_KEEPOUT_POLY)
                    for ox, oy in ((0, 0), (-1.2, 0), (1.2, 0), (0, -1.2), (0, 1.2))
                ):
                    for l in range(3):
                        self.halo[l][base + gy] = -1
                        self.hv_halo[l][base + gy] = -1
                    self.via_halo[base + gy] = -1
                    self.hv_via_halo[base + gy] = -1

        # 2b. Block corner M3 screw-head keepouts (all layers), 16.4 mm Subble bottom foot zones (vias + B.Cu),
        #     and 4-layer optical fiducial keepouts so future A.1 routes never enter them!
        for _href, hx, hy, _hfunc in CORNER_MOUNTING_HOLES:
            self._mark_seg(self.via_halo, hx, hy, hx, hy, SUBBLE_FOOT_RAD + 0.45, -1)
            self._mark_seg(self.hv_via_halo, hx, hy, hx, hy, SUBBLE_FOOT_RAD + 0.65, -1)
            self._mark_seg(self.halo[2], hx, hy, hx, hy, SUBBLE_FOOT_RAD + 0.35, -1)
            self._mark_seg(self.hv_halo[2], hx, hy, hx, hy, SUBBLE_FOOT_RAD + 0.65, -1)
            for l in (0, 1):
                self._mark_seg(self.halo[l], hx, hy, hx, hy, M3_HEAD_KEEP_RAD + 0.35, -1)
                self._mark_seg(self.hv_halo[l], hx, hy, hx, hy, M3_HEAD_KEEP_RAD + 0.65, -1)
        for _href, hx, hy, _hfunc in RISER_HOLES:
            self._mark_seg(self.via_halo, hx, hy, hx, hy, RISER_STANDOFF_RAD + 0.45, -1)
            self._mark_seg(self.hv_via_halo, hx, hy, hx, hy, RISER_STANDOFF_RAD + 0.65, -1)
            for l in (0, 2):  # In2.Cu is buried, so only the hole itself matters there
                self._mark_seg(self.halo[l], hx, hy, hx, hy, RISER_STANDOFF_RAD + 0.25, -1)
                self._mark_seg(self.hv_halo[l], hx, hy, hx, hy, RISER_STANDOFF_RAD + 0.65, -1)
        for _fref, fx, fy, _ffunc in CORNER_FIDUCIALS:
            self._mark_seg(self.via_halo, fx, fy, fx, fy, FIDUCIAL_KEEP_RAD + 0.45, -1)
            self._mark_seg(self.hv_via_halo, fx, fy, fx, fy, FIDUCIAL_KEEP_RAD + 0.65, -1)
            for l in range(3):
                self._mark_seg(self.halo[l], fx, fy, fx, fy, FIDUCIAL_KEEP_RAD + 0.35, -1)
                self._mark_seg(self.hv_halo[l], fx, fy, fx, fy, FIDUCIAL_KEEP_RAD + 0.65, -1)

        # 3. Block J1 SMD pad apron on F.Cu / vias (In2.Cu and B.Cu remain open beneath non-guarded J1!)
        self._mark_box(self.via_halo, 108.0, 71.0, 124.5, 77.0, -1)
        self._mark_box(self.hv_via_halo, 108.0, 71.0, 124.5, 77.0, -1)
        self._mark_box(self.halo[0], 108.0, 71.0, 124.5, 77.0, -1)
        self._mark_box(self.hv_halo[0], 108.0, 71.0, 124.5, 77.0, -1)

        # 4. Register all placed pads (plus any non-plated positioning drill holes such as USB-C pegs)
        for pc in self.placed.values():
            for pdef in pc.template.pads:
                if not pdef.has_cu and pdef.drill > 0:
                    hx, hy = local_to_world(pc.x, pc.y, pc.rot, pdef.lx, pdef.ly)
                    hr = pdef.drill / 2.0
                    for l in range(3):
                        self._mark_seg(self.halo[l], hx, hy, hx, hy, hr + 0.38, -1)
                        self._mark_seg(self.hv_halo[l], hx, hy, hx, hy, hr + 0.68, -1)
                    self._mark_seg(self.via_halo, hx, hy, hx, hy, hr + 0.56, -1)
                    self._mark_seg(self.hv_via_halo, hx, hy, hx, hy, hr + 0.86, -1)
            for p in pc.pads:
                nid = self._nid(p.net)
                is_hv = p.net in HV_ALL_NETS
                # Standard/power routing track width <= 0.25 (r <= 0.125), via r = 0.30; clearance = 0.235 (0.60 for HV)
                std_pad_m = (0.60 + 0.13) if is_hv else (0.235 + 0.125)
                std_via_m = (0.60 + 0.31) if is_hv else (0.235 + 0.305)
                hv_pad_m = 0.60 + 0.20
                hv_via_m = 0.60 + 0.31
                layers = (0, 1, 2) if p.is_tht else (0,)
                for l in layers:
                    self._mark_box(
                        self.halo[l],
                        p.wx - p.w / 2 - std_pad_m,
                        p.wy - p.h / 2 - std_pad_m,
                        p.wx + p.w / 2 + std_pad_m,
                        p.wy + p.h / 2 + std_pad_m,
                        nid,
                    )
                    self._mark_box(
                        self.hv_halo[l],
                        p.wx - p.w / 2 - hv_pad_m,
                        p.wy - p.h / 2 - hv_pad_m,
                        p.wx + p.w / 2 + hv_pad_m,
                        p.wy + p.h / 2 + hv_pad_m,
                        nid,
                    )
                self._mark_box(
                    self.via_halo,
                    p.wx - p.w / 2 - std_via_m,
                    p.wy - p.h / 2 - std_via_m,
                    p.wx + p.w / 2 + std_via_m,
                    p.wy + p.h / 2 + std_via_m,
                    nid,
                )
                self._mark_box(
                    self.hv_via_halo,
                    p.wx - p.w / 2 - hv_via_m,
                    p.wy - p.h / 2 - hv_via_m,
                    p.wx + p.w / 2 + hv_via_m,
                    p.wy + p.h / 2 + hv_via_m,
                    nid,
                )
                # Enforce >=0.165 mm solder-mask dam & >=0.315 mm drill clearance around ALL SMD pads (even same-net -> 0 VIPPO!)
                if not p.is_tht:
                    self._mark_rect_keepout(self.via_halo, p.wx, p.wy, p.w, p.h, 0.30 + 0.165)
                    self._mark_rect_keepout(self.hv_via_halo, p.wx, p.wy, p.w, p.h, 0.30 + 0.165)

        # 5. Register pre-routed segments (guarded bus, shield bus, J1 fanout, GND stubs) and vias
        for seg in self.segments:
            self.register_segment(seg)
        for v in self.vias:
            self.register_via(v)

    def register_segment(self, seg: Segment) -> None:
        nid = self._nid(seg.net)
        is_hv = seg.net in HV_ALL_NETS
        is_usb_diff = seg.net in ("USB_DM", "USB_DP")
        # Enforce >=0.60 mm (3x prepreg height h=0.20 mm) lateral copper space and >=0.50 mm via anti-pad keepout
        # around the USB_DM/USB_DP pair so In1.Cu GND remains 100% solid and unbroken underneath!
        clr = 0.60 if (is_hv or is_usb_diff) else 0.235
        v_clr = 0.50 if is_usb_diff else (0.60 if is_hv else 0.235)
        std_r = seg.width / 2 + clr + 0.125
        std_vr = seg.width / 2 + v_clr + 0.305
        hv_r = seg.width / 2 + 0.60 + 0.20
        hv_vr = seg.width / 2 + max(0.60, v_clr) + 0.31
        if seg.layer in ROUTE_LAYERS:
            l = ROUTE_LAYERS.index(seg.layer)
            self._mark_seg(self.halo[l], seg.x1, seg.y1, seg.x2, seg.y2, std_r, nid)
            self._mark_seg(self.hv_halo[l], seg.x1, seg.y1, seg.x2, seg.y2, hv_r, nid)
        self._mark_seg(self.via_halo, seg.x1, seg.y1, seg.x2, seg.y2, std_vr, nid)
        self._mark_seg(self.hv_via_halo, seg.x1, seg.y1, seg.x2, seg.y2, hv_vr, nid)

    def register_via(self, v: Via) -> None:
        nid = self._nid(v.net)
        is_hv = v.net in HV_ALL_NETS
        is_gnd = v.net == "GND"
        std_r = v.size / 2 + (0.60 if is_hv else 0.235) + 0.125
        std_vr = v.size / 2 + (0.60 if is_hv else (0.38 if is_gnd else 0.235)) + 0.305
        hv_r = v.size / 2 + 0.60 + 0.20
        hv_vr = v.size / 2 + 0.60 + 0.31
        for l in range(3):
            self._mark_seg(self.halo[l], v.x, v.y, v.x, v.y, std_r, nid)
            self._mark_seg(self.hv_halo[l], v.x, v.y, v.x, v.y, hv_r, nid)
        self._mark_seg(self.via_halo, v.x, v.y, v.x, v.y, std_vr, nid)
        self._mark_seg(self.hv_via_halo, v.x, v.y, v.x, v.y, hv_vr, nid)

    def _stub_clear_on_layer(
        self, x1: float, y1: float, x2: float, y2: float, layer: str, width: float, net: str
    ) -> bool:
        clr_req = 0.54 if net in HV_ALL_NETS else 0.21
        for pc in self.placed.values():
            for op in pc.pads:
                if op.net == net:
                    continue
                if not op.is_tht and layer != "F.Cu":
                    continue
                oc = max(clr_req, 0.54 if op.net in HV_ALL_NETS else 0.21)
                rx0, ry0 = op.wx - op.w / 2 - width / 2 - oc, op.wy - op.h / 2 - width / 2 - oc
                rx1, ry1 = op.wx + op.w / 2 + width / 2 + oc, op.wy + op.h / 2 + width / 2 + oc
                if self._seg_hits_box(x1, y1, x2, y2, rx0, ry0, rx1, ry1):
                    return False
        for v in self.vias:
            if v.net == net:
                continue
            oc = max(clr_req, 0.54 if v.net in HV_ALL_NETS else 0.21)
            rad = v.size / 2 + width / 2 + oc
            if seg_dist_sq(x1, y1, x2, y2, v.x, v.y) < rad * rad:
                return False
        for seg in self.segments:
            if seg.net == net or seg.layer != layer:
                continue
            oc = max(clr_req, 0.54 if seg.net in HV_ALL_NETS else 0.21)
            if seg_seg_dist(x1, y1, x2, y2, seg.x1, seg.y1, seg.x2, seg.y2) < (seg.width / 2 + width / 2 + oc):
                return False
        return True

    @staticmethod
    def _seg_hits_box(x1: float, y1: float, x2: float, y2: float, bx0: float, by0: float, bx1: float, by1: float) -> bool:
        if max(x1, x2) < bx0 or min(x1, x2) > bx1 or max(y1, y2) < by0 or min(y1, y2) > by1:
            return False
        if (bx0 <= x1 <= bx1 and by0 <= y1 <= by1) or (bx0 <= x2 <= bx1 and by0 <= y2 <= by1):
            return True
        edges = ((bx0, by0, bx1, by0), (bx1, by0, bx1, by1), (bx1, by1, bx0, by1), (bx0, by1, bx0, by0))
        return any(seg_seg_dist(x1, y1, x2, y2, ex0, ey0, ex1, ey1) < 1e-6 for ex0, ey0, ex1, ey1 in edges)

    def acquire_grid_terminal(
        self, wx: float, wy: float, is_tht: bool, net: str, width: float
    ) -> tuple[int, int, int]:
        """Connect terminal (wx, wy) cleanly to an accessible 0.5 mm grid node (layer_idx, gx, gy)
        that can ALSO drop a via if SMD, reserving that elevator shaft for ``net``!"""
        nid = self._nid(net)
        is_hv = net in HV_ALL_NETS
        h_arr = self.hv_halo if is_hv else self.halo
        vh_arr = self.hv_via_halo if is_hv else self.via_halo
        cand_layers = (0, 1, 2) if is_tht else (0,)
        cgx = int(round(wx / GRID))
        cgy = int(round(wy / GRID))

        def reserve_shaft(gx: int, gy: int) -> None:
            vx, vy = gx * GRID, gy * GRID
            v_dummy = Via(vx, vy, 0.60, 0.30, net)
            self.register_via(v_dummy)

        # Fast path: exact on-grid terminal (such as J1 fanout vias or THT pads on grid)
        if abs(cgx * GRID - wx) < 1e-4 and abs(cgy * GRID - wy) < 1e-4:
            for l in cand_layers:
                idx = cgx * GH + cgy
                v = h_arr[l][idx]
                vv = vh_arr[idx]
                if (v == 0 or v == nid) and (is_tht or vv == 0 or vv == nid):
                    if is_tht:
                        self.tht_grid_xy.add((nid, cgx, cgy))
                    else:
                        reserve_shaft(cgx, cgy)
                    return (l, cgx, cgy)

        # Search expanding ring of grid points up to 6.0 mm away for a conflict-free pad-entry stub + via shaft
        stub_w = 0.15 if not is_tht else min(width, 0.20)
        for require_via in (True, False):
            candidates: list[tuple[float, int, int, int]] = []
            for r in range(0, 13):
                for dx in range(-r, r + 1):
                    for dy in range(-r, r + 1):
                        if max(abs(dx), abs(dy)) != r:
                            continue
                        gx, gy = cgx + dx, cgy + dy
                        if not (3 <= gx < GW - 3 and 3 <= gy < GH - 3):
                            continue
                        tx, ty = gx * GRID, gy * GRID
                        if is_hv and ty < 73.0:
                            continue
                        idx = gx * GH + gy
                        vv = vh_arr[idx]
                        if require_via and not is_tht and not (vv == 0 or vv == nid):
                            continue
                        dist = math.hypot(tx - wx, ty - wy)
                        if is_tht and require_via:
                            if all(h_arr[l][idx] in (0, nid) for l in (0, 1, 2)):
                                candidates.append((dist, 0, gx, gy))
                        else:
                            for l in cand_layers:
                                v = h_arr[l][idx]
                                if v == 0 or v == nid:
                                    candidates.append((dist + l * 0.05, l, gx, gy))
                if candidates:
                    candidates.sort()
                    for _cost, l, gx, gy in candidates:
                        tx, ty = gx * GRID, gy * GRID
                        d = math.hypot(tx - wx, ty - wy)
                        if is_tht and require_via:
                            if d < 1e-4 or all(
                                self._stub_clear_on_layer(wx, wy, tx, ty, ROUTE_LAYERS[ll], stub_w, net)
                                for ll in (0, 1, 2)
                            ):
                                if d >= 1e-4:
                                    for ll in (0, 1, 2):
                                        seg = Segment(wx, wy, tx, ty, stub_w, ROUTE_LAYERS[ll], net)
                                        self.segments.append(seg)
                                        self.register_segment(seg)
                                self.tht_grid_xy.add((nid, gx, gy))
                                return (0, gx, gy)
                        else:
                            lyr_name = ROUTE_LAYERS[l]
                            if d < 1e-4 or self._stub_clear_on_layer(wx, wy, tx, ty, lyr_name, stub_w, net):
                                if d >= 1e-4:
                                    seg = Segment(wx, wy, tx, ty, stub_w, lyr_name, net)
                                    self.segments.append(seg)
                                    self.register_segment(seg)
                                if not is_tht and require_via:
                                    reserve_shaft(gx, gy)
                                return (l, gx, gy)
                    candidates.clear()
        raise PcbError(f"cannot escape terminal ({wx}, {wy}) on net {net} (tht={is_tht})")

    def route_net_nodes(
        self,
        net: str,
        uniq_terms: list[tuple[float, float, bool]],
        grid_nodes: list[tuple[int, int, int]],
    ) -> None:
        if len(grid_nodes) < 2:
            return
        nid = self._nid(net)
        is_hv = net in HV_ALL_NETS
        is_pwr = net in POWER_NETS
        width = 0.38 if is_hv else (0.25 if is_pwr else 0.20)
        h_arr = self.hv_halo if is_hv else self.halo
        vh_arr = self.hv_via_halo if is_hv else self.via_halo
        min_gy = int(math.ceil(73.0 / GRID)) if is_hv else 4

        # Order terminals by proximity so tree grows locally
        tree_set: set[tuple[int, int, int]] = {grid_nodes[0]}
        # If first terminal is a THT/via, all 3 layers at (gx, gy) are already electrically joined!
        self._expand_tht_equiv(grid_nodes[0], uniq_terms, tree_set, h_arr, nid)
        remaining = list(grid_nodes[1:])

        while remaining:
            # Pick remaining terminal closest in Manhattan distance to current tree_set
            best_idx = 0
            best_d = 10**9
            for idx, (_tl, tgx, tgy) in enumerate(remaining):
                d = min(abs(tgx - sgx) + abs(tgy - sgy) for _sl, sgx, sgy in tree_set)
                if d < best_d:
                    best_d = d
                    best_idx = idx
            target = remaining.pop(best_idx)
            target_equiv: set[tuple[int, int, int]] = {target}
            self._expand_tht_equiv(target, uniq_terms, target_equiv, h_arr, nid)
            if tree_set & target_equiv:
                tree_set |= target_equiv
                continue
            path = self._astar(tree_set, target_equiv, nid, h_arr, vh_arr, min_gy)
            if path is None:
                raise PcbError(
                    f"A* failed to route net {net} from tree ({len(tree_set)} nodes) to {target} "
                    f"({target[1]*GRID}, {target[2]*GRID})"
                )
            self._commit_path(path, net, width, tree_set)
            tree_set |= target_equiv

    def _expand_tht_equiv(
        self,
        node: tuple[int, int, int],
        uniq_terms: list[tuple[float, float, bool]],
        equiv: set[tuple[int, int, int]],
        h_arr: list[list[int]],
        nid: int,
    ) -> None:
        _l, gx, gy = node
        wx, wy = gx * GRID, gy * GRID
        is_tht_here = (
            (nid, gx, gy) in self.tht_grid_xy
            or any(tht and math.hypot(wx - tx, wy - ty) < 0.05 for tx, ty, tht in uniq_terms)
            or any(v.net and self._nid(v.net) == nid and math.hypot(wx - v.x, wy - v.y) < 0.05 for v in self.vias)
        )
        if is_tht_here:
            for l in range(3):
                v = h_arr[l][gx * GH + gy]
                if v == 0 or v == nid:
                    equiv.add((l, gx, gy))

    def _astar(
        self,
        sources: set[tuple[int, int, int]],
        targets: set[tuple[int, int, int]],
        nid: int,
        h_arr: list[list[int]],
        vh_arr: list[int],
        min_gy: int,
    ) -> list[tuple[int, int, int]] | None:
        # Target centroid/list for fast admissible heuristic
        tgt_xy = list({(gx, gy) for _l, gx, gy in targets})

        def heur(gx: int, gy: int) -> int:
            return min((abs(gx - tx) + abs(gy - ty)) * 10 for tx, ty in tgt_xy)

        g_score: dict[int, int] = {}
        parent: dict[int, int] = {}
        heap: list[tuple[int, int, int]] = []
        target_keys = {l * self.size + gx * GH + gy for l, gx, gy in targets}

        for l, gx, gy in sources:
            key = l * self.size + gx * GH + gy
            g_score[key] = 0
            heapq.heappush(heap, (heur(gx, gy), 0, key))

        sz = self.size
        gh = GH
        gw = GW

        while heap:
            _f, g, cur = heapq.heappop(heap)
            if cur in target_keys:
                # Reconstruct path from source to target
                rev: list[tuple[int, int, int]] = []
                k = cur
                while True:
                    l, rem = divmod(k, sz)
                    gx, gy = divmod(rem, gh)
                    rev.append((l, gx, gy))
                    if k not in parent:
                        break
                    k = parent[k]
                rev.reverse()
                return rev
            if g > g_score.get(cur, 10**9):
                continue

            l, rem = divmod(cur, sz)
            gx, gy = divmod(rem, gh)
            hl = h_arr[l]

            # 4 orthogonal neighbors on layer l (preferred direction slight bias keeps layers orderly!)
            # F.Cu (0): horizontal preferred (10 vs 13); In2.Cu (1): vertical preferred (13 vs 10); B.Cu (2): horizontal (10 vs 12)
            cx_step = 10 if l != 1 else 13
            cy_step = 10 if l == 1 else 13

            if gx + 1 < gw - 3:
                nrem = rem + gh
                v = hl[nrem]
                if v == 0 or v == nid:
                    nk = l * sz + nrem
                    ng = g + cx_step
                    if ng < g_score.get(nk, 10**9):
                        g_score[nk] = ng
                        parent[nk] = cur
                        heapq.heappush(heap, (ng + heur(gx + 1, gy), ng, nk))
            if gx - 1 >= 3:
                nrem = rem - gh
                v = hl[nrem]
                if v == 0 or v == nid:
                    nk = l * sz + nrem
                    ng = g + cx_step
                    if ng < g_score.get(nk, 10**9):
                        g_score[nk] = ng
                        parent[nk] = cur
                        heapq.heappush(heap, (ng + heur(gx - 1, gy), ng, nk))
            if gy + 1 < gh - 3:
                nrem = rem + 1
                v = hl[nrem]
                if v == 0 or v == nid:
                    nk = l * sz + nrem
                    ng = g + cy_step
                    if ng < g_score.get(nk, 10**9):
                        g_score[nk] = ng
                        parent[nk] = cur
                        heapq.heappush(heap, (ng + heur(gx, gy + 1), ng, nk))
            if gy - 1 >= min_gy:
                nrem = rem - 1
                v = hl[nrem]
                if v == 0 or v == nid:
                    nk = l * sz + nrem
                    ng = g + cy_step
                    if ng < g_score.get(nk, 10**9):
                        g_score[nk] = ng
                        parent[nk] = cur
                        heapq.heappush(heap, (ng + heur(gx, gy - 1), ng, nk))

            # Via transition at (gx, gy) across all 3 routing layers if via_halo permits
            vv = vh_arr[rem]
            if vv == 0 or vv == nid:
                for nl in (0, 1, 2):
                    if nl == l:
                        continue
                    ov = h_arr[nl][rem]
                    if ov == 0 or ov == nid:
                        nk = nl * sz + rem
                        ng = g + 45  # ~4.5 grid steps via cost
                        if ng < g_score.get(nk, 10**9):
                            g_score[nk] = ng
                            parent[nk] = cur
                            heapq.heappush(heap, (ng + heur(gx, gy), ng, nk))

        return None

    def _commit_path(
        self,
        path: list[tuple[int, int, int]],
        net: str,
        width: float,
        tree_set: set[tuple[int, int, int]],
    ) -> None:
        for node in path:
            tree_set.add(node)
        i = 0
        n = len(path)
        while i < n - 1:
            l1, gx1, gy1 = path[i]
            l2, gx2, gy2 = path[i + 1]
            if l1 != l2:
                # Via at (gx1, gy1)
                vx, vy = gx1 * GRID, gy1 * GRID
                if not any(math.hypot(v.x - vx, v.y - vy) < 0.05 for v in self.vias):
                    v = Via(vx, vy, 0.60, 0.30, net)
                    self.vias.append(v)
                    self.register_via(v)
                for l in (0, 1, 2):
                    tree_set.add((l, gx1, gy1))
                i += 1
            else:
                # Merge collinear steps on layer l1
                dx, dy = gx2 - gx1, gy2 - gy1
                j = i + 1
                while j + 1 < n:
                    l3, gx3, gy3 = path[j + 1]
                    if l3 == l1 and (gx3 - path[j][1]) == dx and (gy3 - path[j][2]) == dy:
                        j += 1
                    else:
                        break
                seg = Segment(
                    gx1 * GRID,
                    gy1 * GRID,
                    path[j][1] * GRID,
                    path[j][2] * GRID,
                    width,
                    ROUTE_LAYERS[l1],
                    net,
                )
                self.segments.append(seg)
                self.register_segment(seg)
                i = j


def build_in1_gnd_zone(
    placed: dict[str, PlacedComp],
    segments: list[Segment],
    vias: list[Via],
    gnd_net_id: int,
) -> str:
    """Compute an exact, single-polygon keyhole-connected In1.Cu GND plane in pure Python."""
    step = 0.25
    nx = int(round(BOARD_W / step))
    ny = int(round(BOARD_H / step))
    free = [[False] * ny for _ in range(nx)]

    # 1. Enable board interior [2.0 .. BOARD_W-2.0, 2.0 .. BOARD_H-2.0] minus GUARD_KEEPOUT_POLY
    ix0, ix1 = int(round(2.0 / step)), int(round((BOARD_W - 2.0) / step))
    iy0, iy1 = int(round(2.0 / step)), int(round((BOARD_H - 2.0) / step))
    for ix in range(ix0, ix1):
        cx = (ix + 0.5) * step
        col = free[ix]
        for iy in range(iy0, iy1):
            cy = (iy + 0.5) * step
            if not point_in_poly(cx, cy, GUARD_KEEPOUT_POLY):
                col[iy] = True

    def carve_box(x0: float, y0: float, x1: float, y1: float) -> None:
        bx0 = max(0, int(math.floor(x0 / step)))
        bx1 = min(nx, int(math.ceil(x1 / step)))
        by0 = max(0, int(math.floor(y0 / step)))
        by1 = min(ny, int(math.ceil(y1 / step)))
        for ix in range(bx0, bx1):
            col = free[ix]
            for iy in range(by0, by1):
                col[iy] = False

    def carve_seg(x1: float, y1: float, x2: float, y2: float, rad: float) -> None:
        bx0 = max(0, int(math.floor((min(x1, x2) - rad) / step)))
        bx1 = min(nx, int(math.ceil((max(x1, x2) + rad) / step)))
        by0 = max(0, int(math.floor((min(y1, y2) - rad) / step)))
        by1 = min(ny, int(math.ceil((max(y1, y2) + rad) / step)))
        # Cell diagonal half-length = step * sqrt(2)/2 = 0.177 mm
        r_eff2 = (rad + step * 0.72) ** 2
        for ix in range(bx0, bx1):
            cx = (ix + 0.5) * step
            col = free[ix]
            for iy in range(by0, by1):
                if col[iy] and seg_dist_sq(x1, y1, x2, y2, cx, (iy + 0.5) * step) <= r_eff2:
                    col[iy] = False

    # 2. Carve margin around GUARD_KEEPOUT_POLY boundary so no 0.25 mm grid cell corner touches the keepout polygon!
    for idx_kp in range(len(GUARD_KEEPOUT_POLY)):
        ax_k, ay_k = GUARD_KEEPOUT_POLY[idx_kp]
        bx_k, by_k = GUARD_KEEPOUT_POLY[(idx_kp + 1) % len(GUARD_KEEPOUT_POLY)]
        carve_seg(ax_k, ay_k, bx_k, by_k, 0.45)

    # Carve In1.Cu GND plane around M3 screw-head keepouts (r = 3.55 + 0.35) and optical fiducial windows (r = 1.85 + 0.35)
    for _href, hx, hy, _hfunc in CORNER_MOUNTING_HOLES:
        carve_seg(hx, hy, hx, hy, M3_HEAD_KEEP_RAD + 0.35)
    for _fref, fx, fy, _ffunc in CORNER_FIDUCIALS:
        carve_seg(fx, fy, fx, fy, FIDUCIAL_KEEP_RAD + 0.35)

    # Carve clearance around every non-plated positioning hole, non-GND through-hole pad, non-GND via, and In1.Cu segment
    for pc in placed.values():
        for pdef in pc.template.pads:
            if not pdef.has_cu and pdef.drill > 0:
                hx, hy = local_to_world(pc.x, pc.y, pc.rot, pdef.lx, pdef.ly)
                carve_seg(hx, hy, hx, hy, pdef.drill / 2.0 + 0.35)
        for p in pc.pads:
            if not p.is_tht or p.net == "GND":
                continue
            clr = 0.65 if p.net in HV_ALL_NETS else 0.35
            carve_box(p.wx - p.w / 2 - clr, p.wy - p.h / 2 - clr, p.wx + p.w / 2 + clr, p.wy + p.h / 2 + clr)

    for v in vias:
        if v.net == "GND":
            continue
        clr = 0.65 if v.net in HV_ALL_NETS else 0.35
        carve_seg(v.x, v.y, v.x, v.y, v.size / 2 + clr)

    for seg in segments:
        if seg.layer != "In1.Cu" or seg.net == "GND":
            continue
        clr = 0.65 if seg.net in HV_ALL_NETS else 0.35
        carve_seg(seg.x1, seg.y1, seg.x2, seg.y2, seg.width / 2 + clr)

    # 3. Eroded-open filter to remove thin (<0.5 mm) necks, then keep ONLY the single main connected component!
    comp_id = [[-1] * ny for _ in range(nx)]
    comp_sizes: list[int] = []
    for ix in range(nx):
        for iy in range(ny):
            if free[ix][iy] and comp_id[ix][iy] == -1:
                cid = len(comp_sizes)
                q = collections.deque([(ix, iy)])
                comp_id[ix][iy] = cid
                cnt = 0
                while q:
                    cx, cy = q.popleft()
                    cnt += 1
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx_, ny_ = cx + dx, cy + dy
                        if 0 <= nx_ < nx and 0 <= ny_ < ny and free[nx_][ny_] and comp_id[nx_][ny_] == -1:
                            comp_id[nx_][ny_] = cid
                            q.append((nx_, ny_))
                comp_sizes.append(cnt)

    if not comp_sizes:
        raise PcbError("In1.Cu GND plane has no free area")
    main_cid = max(range(len(comp_sizes)), key=lambda c: comp_sizes[c])
    for ix in range(nx):
        for iy in range(ny):
            if comp_id[ix][iy] != main_cid:
                free[ix][iy] = False

    # Also fill any isolated 4-connected False cavities that contain NO actual non-GND item? Not needed,
    # keyhole splicing handles all holes cleanly!
    # Verify every GND THT pad and GND via touches the main In1.Cu GND component!
    for pc in placed.values():
        for p in pc.pads:
            if p.is_tht and p.net == "GND":
                if pc.meta.fp_id == bnc.TRIAX_FOOTPRINT:
                    # CBJ70 outer-shell legs sit inside GUARD_KEEPOUT_POLY (no In1.Cu pour under guarded jacks)
                    # and tie via explicit F.Cu straps to the Y = 9.60 mm GND vias verified immediately below.
                    continue
                ix, iy = int(p.wx / step), int(p.wy / step)
                if not (0 <= ix < nx and 0 <= iy < ny and free[ix][iy]):
                    raise PcbError(f"GND THT pad {pc.meta.ref}:{p.num} at ({p.wx},{p.wy}) disconnected from In1.Cu")
    for v in vias:
        if v.net == "GND":
            ix, iy = int(v.x / step), int(v.y / step)
            if not (0 <= ix < nx and 0 <= iy < ny and free[ix][iy]):
                raise PcbError(f"GND via at ({v.x},{v.y}) disconnected from In1.Cu")

    # 4. Trace directed rectilinear boundary loops keeping True cell on the interior:
    #    Screen/KiCad coords (+X right, +Y down):
    #      Top edge of True cell (ix, iy) when (ix, iy-1) is False: (ix, iy) -> (ix+1, iy)
    #      Right edge when (ix+1, iy) is False: (ix+1, iy) -> (ix+1, iy+1)
    #      Bottom edge when (ix, iy+1) is False: (ix+1, iy+1) -> (ix, iy+1)
    #      Left edge when (ix-1, iy) is False: (ix, iy+1) -> (ix, iy)
    out_edges: dict[tuple[int, int], list[tuple[int, int]]] = collections.defaultdict(list)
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

    # Resolve degree-2 pinch vertices deterministically using right-turn priority (keeps holes simple & separate!)
    dir_order = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}
    used_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    loops: list[list[tuple[int, int]]] = []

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
                    raise PcbError("broken contour in In1.Cu polygon tracer")
                # Right-turn first ((in_d + 1) % 4) keeps touching corners cleanly pinched apart
                cands.sort(key=lambda w: (dir_order[(w[0] - v[0], w[1] - v[1])] - in_d - 1) % 4)
                w = cands[0]
                used_edges.add((v, w))
                u, v = v, w
            loops.append(loop)

    def signed_area2(lp: list[tuple[int, int]]) -> int:
        s = 0
        m = len(lp)
        for i in range(m):
            x1, y1 = lp[i]
            x2, y2 = lp[(i + 1) % m]
            s += x1 * y2 - x2 * y1
        return s

    # Outer boundary has positive signed_area2 (> 0 in +X right, +Y down), holes have negative signed_area2 (< 0)
    outers = [lp for lp in loops if signed_area2(lp) > 0]
    holes = [lp for lp in loops if signed_area2(lp) < 0]
    if len(outers) != 1:
        raise PcbError(f"expected 1 outer In1.Cu loop, found {len(outers)}")

    # Keep un-compressed unit-step vertices while splicing horizontal keyholes so every grid row y is a vertex!
    master = list(outers[0])
    # Index vertical down-up/up-down vertices? Even simpler: since master has unit-grid vertices on EVERY y along
    # every vertical segment, any horizontal ray left from hole's leftmost vertex (hx, hy) hits an exact vertex (bx, hy)
    # already present in master!
    holes.sort(key=lambda lp: min(pt[0] for pt in lp))

    # Maintain fast lookup: for each grid vertex (vx, vy), its last index in master
    v_pos: dict[tuple[int, int], int] = {pt: idx for idx, pt in enumerate(master)}

    for hloop in holes:
        # Pick topmost among leftmost vertices of this hole: at (hx, hy), (hx-1, hy) is guaranteed True!
        hx, hy = min(hloop, key=lambda pt: (pt[0], pt[1]))
        h_idx = hloop.index((hx, hy))
        rotated_hole = hloop[h_idx:] + hloop[:h_idx] + [(hx, hy)]
        # Walk left through True copper until hitting the first boundary vertex (bx, hy) in master
        bx = hx - 1
        while bx >= 0 and (bx, hy) not in v_pos:
            bx -= 1
        if bx < 0:
            raise PcbError(f"keyhole ray from ({hx},{hy}) missed In1.Cu boundary")
        ins_at = v_pos[(bx, hy)]
        splice = [(bx, hy)] + rotated_hole + [(bx, hy)]
        master = master[:ins_at] + splice + master[ins_at + 1 :]
        v_pos = {pt: idx for idx, pt in enumerate(master)}

    # Compress collinear consecutive segments (keeping keyhole turnarounds intact!)
    compressed: list[tuple[int, int]] = []
    for pt in master:
        if len(compressed) >= 2:
            p0, p1 = compressed[-2], compressed[-1]
            dx1, dy1 = p1[0] - p0[0], p1[1] - p0[1]
            dx2, dy2 = pt[0] - p1[0], pt[1] - p1[1]
            # Only merge when strictly continuing in the SAME non-zero direction (never collapse a 180-deg keyhole reversal!)
            if (dx1 == 0 and dx2 == 0 and dy1 * dy2 > 0) or (dy1 == 0 and dy2 == 0 and dx1 * dx2 > 0):
                compressed[-1] = pt
                continue
        if not compressed or compressed[-1] != pt:
            compressed.append(pt)

    pts_lines = []
    chunk = []
    for gx, gy in compressed:
        chunk.append(f"(xy {fmt(gx * step)} {fmt(gy * step)})")
        if len(chunk) == 6:
            pts_lines.append("\t\t\t\t" + " ".join(chunk))
            chunk = []
    if chunk:
        pts_lines.append("\t\t\t\t" + " ".join(chunk))

    # Zone outline polygon explicitly excludes GUARD_KEEPOUT_POLY via top-edge detour?
    # Wait: GUARD_KEEPOUT_POLY starts at y=12.6, while North GND frame is y=2.0..12.6, so we also emit a
    # dedicated KiCad (keepout (copperpour not_allowed)) zone over GUARD_KEEPOUT_POLY so --refill-zones carves it automatically!
    z_uid = uid("zone:in1:gnd")
    ko_uid = uid("zone:keepout:guarded_bus")
    rule_uid = uid("zone:rule:j1_fanout")

    ko_pts = " ".join(f"(xy {fmt(x)} {fmt(y)})" for x, y in GUARD_KEEPOUT_POLY)
    rx0, ry0, rx1, ry1 = J1_FANOUT_RULE_BOX
    rule_pts = f"(xy {fmt(rx0)} {fmt(ry0)}) (xy {fmt(rx1)} {fmt(ry0)}) (xy {fmt(rx1)} {fmt(ry1)}) (xy {fmt(rx0)} {fmt(ry1)})"
    gnd_zone_outline = (
        f"(xy 2 2) (xy {fmt(BOARD_W - 2)} 2) (xy {fmt(BOARD_W - 2)} 10.4) "
        f"(xy 82.5 10.4) (xy 82.5 40.0) (xy 119.1 40.0) (xy 119.1 67.2) "
        f"(xy 119.5 73.6) (xy 122.2 73.6) (xy 122.2 76.5) (xy 126.4 76.5) "
        f"(xy 142.5 73.6) (xy 142.5 65.5) (xy 222.3 65.5) (xy 222.3 10.6) (xy {fmt(BOARD_W - 2)} 10.6) "
        f"(xy {fmt(BOARD_W - 2)} {fmt(BOARD_H - 2)}) (xy 2 {fmt(BOARD_H - 2)})"
    )

    mech_keepouts = []
    for href, hx, hy, _hfunc in CORNER_MOUNTING_HOLES:
        m3_pts = " ".join(f"(xy {fmt(px)} {fmt(py)})" for px, py in regular_ngon(hx, hy, M3_HEAD_KEEP_RAD, 16))
        mech_keepouts.append(
            f"\t(zone\n"
            f"\t\t(net 0)\n"
            f'\t\t(net_name "")\n'
            f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")\n'
            f'\t\t(uuid "{uid("zone:keepout:m3:" + href)}")\n'
            f'\t\t(name "m3_head_keepout_{href}")\n'
            f"\t\t(hatch edge 0.5)\n"
            f"\t\t(connect_pads (clearance 0))\n"
            f"\t\t(min_thickness 0.2)\n"
            f"\t\t(filled_areas_thickness no)\n"
            f"\t\t(keepout\n"
            f"\t\t\t(tracks not_allowed)\n"
            f"\t\t\t(vias not_allowed)\n"
            f"\t\t\t(pads allowed)\n"
            f"\t\t\t(copperpour not_allowed)\n"
            f"\t\t\t(footprints allowed)\n"
            f"\t\t)\n"
            f"\t\t(fill (thermal_gap 0.3) (thermal_bridge_width 0.3))\n"
            f"\t\t(polygon (pts {m3_pts}))\n"
            f"\t)\n"
        )
        foot_pts = " ".join(f"(xy {fmt(px)} {fmt(py)})" for px, py in regular_ngon(hx, hy, SUBBLE_FOOT_RAD, 24))
        mech_keepouts.append(
            f"\t(zone\n"
            f"\t\t(net 0)\n"
            f'\t\t(net_name "")\n'
            f'\t\t(layer "B.Cu")\n'
            f'\t\t(uuid "{uid("zone:keepout:foot:" + href)}")\n'
            f'\t\t(name "subble_foot_bottom_keepout_{href}")\n'
            f"\t\t(hatch edge 0.5)\n"
            f"\t\t(connect_pads (clearance 0))\n"
            f"\t\t(min_thickness 0.2)\n"
            f"\t\t(filled_areas_thickness no)\n"
            f"\t\t(keepout\n"
            f"\t\t\t(tracks not_allowed)\n"
            f"\t\t\t(vias not_allowed)\n"
            f"\t\t\t(pads allowed)\n"
            f"\t\t\t(copperpour not_allowed)\n"
            f"\t\t\t(footprints allowed)\n"
            f"\t\t)\n"
            f"\t\t(fill (thermal_gap 0.3) (thermal_bridge_width 0.3))\n"
            f"\t\t(polygon (pts {foot_pts}))\n"
            f"\t)\n"
        )
    for fref, fx, fy, _ffunc in CORNER_FIDUCIALS:
        fid_pts = " ".join(f"(xy {fmt(px)} {fmt(py)})" for px, py in regular_ngon(fx, fy, FIDUCIAL_KEEP_RAD, 16))
        mech_keepouts.append(
            f"\t(zone\n"
            f"\t\t(net 0)\n"
            f'\t\t(net_name "")\n'
            f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")\n'
            f'\t\t(uuid "{uid("zone:keepout:fid:" + fref)}")\n'
            f'\t\t(name "fiducial_keepout_{fref}")\n'
            f"\t\t(hatch edge 0.5)\n"
            f"\t\t(connect_pads (clearance 0))\n"
            f"\t\t(min_thickness 0.2)\n"
            f"\t\t(filled_areas_thickness no)\n"
            f"\t\t(keepout\n"
            f"\t\t\t(tracks not_allowed)\n"
            f"\t\t\t(vias not_allowed)\n"
            f"\t\t\t(pads allowed)\n"
            f"\t\t\t(copperpour not_allowed)\n"
            f"\t\t\t(footprints allowed)\n"
            f"\t\t)\n"
            f"\t\t(fill (thermal_gap 0.3) (thermal_bridge_width 0.3))\n"
            f"\t\t(polygon (pts {fid_pts}))\n"
            f"\t)\n"
        )

    cal_cob_ko_pts = " ".join(f"(xy {fmt(px)} {fmt(py)})" for px, py in CAL_COB_MATING_KEEPOUT_POLY)
    mech_keepouts.append(
        f"\t(zone\n"
        f"\t\t(net 0)\n"
        f'\t\t(net_name "")\n'
        f'\t\t(layer "F.Cu")\n'
        f'\t\t(uuid "{uid("zone:keepout:cal_cob_mating")}")\n'
        f'\t\t(name "cal_cob_mating_keepout")\n'
        f"\t\t(hatch edge 0.5)\n"
        f"\t\t(connect_pads (clearance 0))\n"
        f"\t\t(min_thickness 0.2)\n"
        f"\t\t(filled_areas_thickness no)\n"
        f"\t\t(keepout\n"
        f"\t\t\t(tracks allowed)\n"
        f"\t\t\t(vias allowed)\n"
        f"\t\t\t(pads allowed)\n"
        f"\t\t\t(copperpour allowed)\n"
        f"\t\t\t(footprints not_allowed)\n"
        f"\t\t)\n"
        f"\t\t(fill (thermal_gap 0.3) (thermal_bridge_width 0.3))\n"
        f"\t\t(polygon (pts {cal_cob_ko_pts}))\n"
        f"\t)\n"
    )

    return (
        "".join(mech_keepouts)
        + f"\t(zone\n"
        f"\t\t(net 0)\n"
        f'\t\t(net_name "")\n'
        f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")\n'
        f'\t\t(uuid "{ko_uid}")\n'
        f'\t\t(name "guarded_bus_plane_keepout")\n'
        f"\t\t(hatch edge 0.5)\n"
        f"\t\t(connect_pads (clearance 0))\n"
        f"\t\t(min_thickness 0.2)\n"
        f"\t\t(filled_areas_thickness no)\n"
        f"\t\t(keepout\n"
        f"\t\t\t(tracks allowed)\n"
        f"\t\t\t(vias allowed)\n"
        f"\t\t\t(pads allowed)\n"
        f"\t\t\t(copperpour not_allowed)\n"
        f"\t\t\t(footprints allowed)\n"
        f"\t\t)\n"
        f"\t\t(fill (thermal_gap 0.3) (thermal_bridge_width 0.3))\n"
        f"\t\t(polygon (pts {ko_pts}))\n"
        f"\t)\n"
        f"\t(zone\n"
        f"\t\t(net 0)\n"
        f'\t\t(net_name "")\n'
        f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")\n'
        f'\t\t(uuid "{rule_uid}")\n'
        f'\t\t(name "J1_fanout")\n'
        f"\t\t(hatch edge 0.5)\n"
        f"\t\t(connect_pads (clearance 0))\n"
        f"\t\t(min_thickness 0.2)\n"
        f"\t\t(filled_areas_thickness no)\n"
        f"\t\t(keepout\n"
        f"\t\t\t(tracks allowed)\n"
        f"\t\t\t(vias allowed)\n"
        f"\t\t\t(pads allowed)\n"
        f"\t\t\t(copperpour allowed)\n"
        f"\t\t\t(footprints allowed)\n"
        f"\t\t)\n"
        f"\t\t(fill (thermal_gap 0.3) (thermal_bridge_width 0.3))\n"
        f"\t\t(polygon (pts {rule_pts}))\n"
        f"\t)\n"
        f"\t(zone\n"
        f"\t\t(net {gnd_net_id})\n"
        f'\t\t(net_name "GND")\n'
        f'\t\t(layer "In1.Cu")\n'
        f'\t\t(uuid "{z_uid}")\n'
        f"\t\t(hatch edge 0.5)\n"
        f"\t\t(connect_pads yes (clearance 0.3))\n"
        f"\t\t(min_thickness 0.2)\n"
        f"\t\t(filled_areas_thickness no)\n"
        f"\t\t(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3))\n"
        f"\t\t(polygon (pts {gnd_zone_outline}))\n"
        f"\t\t(filled_polygon\n"
        f'\t\t\t(layer "In1.Cu")\n'
        f"\t\t\t(pts\n"
        + "\n".join(pts_lines)
        + "\n\t\t\t)\n"
        f"\t\t)\n"
        f"\t)"
    )


def format_placed_footprint(pc: PlacedComp, net_ids: dict[str, int]) -> str:
    m = pc.meta
    raw = pc.template.raw
    tree = parse_sexp(raw, m.fp_id)[0]

    # Compute safe Reference silk offset outside footprint graphics & pads, Hide Value on SilkS
    ys = [-1.0, 1.0]
    for item in tree:
        if isinstance(item, list) and item:
            if item[0].startswith("fp_"):
                for tag in ("start", "end", "center", "xy"):
                    for pt in find_all(item, tag):
                        if len(pt) >= 3:
                            ys.append(float(pt[2]))
                if item[0] == "fp_circle":
                    c = values(item, "center")
                    e = values(item, "end")
                    r = math.hypot(float(e[0]) - float(c[0]), float(e[1]) - float(c[1]))
                    ys.extend([float(c[1]) - r, float(c[1]) + r])
            elif item[0] == "pad":
                at = values(item, "at")
                sz = values(item, "size")
                ys.extend([float(at[1]) - float(sz[1]) / 2, float(at[1]) + float(sz[1]) / 2])
    # Put references outside the clustered capacitor and switch footprints.
    ref_lx, ref_ly = {
        "D15": (0, 3.0),
        "U2": (-4.2, 0),
        "Y1": (4.0, 0),
        "C17": (4.05, 0),
        "C4": (1.6, 3.1),
        "C6": (0, 2.5),
        "C5": (4.5, -2.55),
        "Q1": (0, 3.2),
        "Q2": (-4.0, 0),
    }.get(m.ref, (0, min(ys) - 1.25))

    raw = re.sub(r'^\(footprint\s+"[^"]+"', f'(footprint "{m.fp_id}"', raw, count=1)
    raw = re.sub(r"\n\t+\(version\s+[^\)]+\)", "", raw, count=1)
    raw = re.sub(r"\n\t+\(generator\s+[^\)]+\)", "", raw, count=1)
    raw = re.sub(r"\n\t+\(generator_version\s+[^\)]+\)", "", raw, count=1)

    at_str = f"(at {fmt(pc.x)} {fmt(pc.y)})" if pc.rot == 0 else f"(at {fmt(pc.x)} {fmt(pc.y)} {fmt(pc.rot)})"
    fp_uid = uid(f"fp:{m.ref}")
    meta = (
        '\n\t(layer "F.Cu")'
        f'\n\t(uuid "{fp_uid}")'
        f"\n\t{at_str}"
        f'\n\t(path "{m.full_path}")'
        f'\n\t(sheetname "{m.sheetname}")'
        f'\n\t(sheetfile "{m.sheetfile}")'
    )
    raw = re.sub(r'\n\t+\(layer\s+"F\.Cu"\)', meta, raw, count=1)

    # Update Reference property: hide Reference on F.SilkS only if super dense? No, keep Reference visible on F.Fab or
    # place Reference cleanly outside silk/copper! Note: moving Reference onto F.Fab or keeping on F.SilkS?
    # Wait: in dense resistor arrays, neighboring Reference labels on F.SilkS could touch an adjacent component's pad/silk;
    # let's check: placing Reference on F.SilkS with size 0.8x0.8 mm (or hiding on dense 0603s? No, KiCad allows Reference on F.SilkS;
    # we'll check DRC silk_overlap/silk_over_copper!). Let's use crisp 0.8x0.8 mm text at ref_ly, and hide for tiny 0603/SOD-323 if needed,
    # while keeping full F.Fab ${REFERENCE} visible on assembly drawings!
    rm = re.search(r'\(property\s+"Reference"', raw)
    if rm:
        rblk = block(raw, rm.start())
        rblk_new = re.sub(r'(\(property\s+"Reference"\s+)"[^"]*"', f'\\1"{m.ref}"', rblk, count=1)
        rblk_new = re.sub(
            r"\(at\s+[-\d.]+\s+[-\d.]+(?:\s+[-\d.]+)?\)",
            f"(at {fmt(ref_lx)} {fmt(ref_ly)} {fmt(pc.rot)})",
            rblk_new,
            count=1,
        )
        if m.fp_id in (
            "Resistor_SMD:R_0603_1608Metric",
            "Diode_SMD:D_SOD-323",
            "LED_SMD:LED_0603_1608Metric",
            "Capacitor_SMD:C_0603_1608Metric",
            "MountingHole:MountingHole_3.2mm_M3",
            "MountingHole:MountingHole_2.2mm_M2",
            "Fiducial:Fiducial_1mm_Mask3mm",
        ):
            if "(hide yes)" not in rblk_new:
                rblk_new = rblk_new.replace('(layer "F.SilkS")', '(layer "F.SilkS")\n\t\t(hide yes)', 1)
        if "(uuid " not in rblk_new:
            ruid = uid(f"fp:{m.ref}:ref")
            rblk_new = rblk_new.replace('(layer "F.SilkS")', f'(layer "F.SilkS")\n\t\t(uuid "{ruid}")', 1)
        else:
            ruid = uid(f"fp:{m.ref}:ref")
            rblk_new = re.sub(r'\(uuid\s+"[^"]+"\)', f'(uuid "{ruid}")', rblk_new, count=1)
        raw = raw[: rm.start()] + rblk_new + raw[rm.start() + len(rblk) :]

    vm = re.search(r'\(property\s+"Value"', raw)
    if vm:
        vblk = block(raw, vm.start())
        esc_val = m.value.replace('"', '\\"')
        vblk_new = re.sub(r'(\(property\s+"Value"\s+)"[^"]*"', lambda _m: _m.group(1) + f'"{esc_val}"', vblk, count=1)
        vuid = uid(f"fp:{m.ref}:val")
        if "(uuid " in vblk_new:
            vblk_new = re.sub(r'\(uuid\s+"[^"]+"\)', f'(uuid "{vuid}")', vblk_new, count=1)
        else:
            vblk_new = vblk_new[:-1] + f'\n\t\t(uuid "{vuid}")\n\t)'
        raw = raw[: vm.start()] + vblk_new + raw[vm.start() + len(vblk) :]

    extra_props = ""
    if '"Datasheet"' in raw:
        dm = re.search(r'\(property\s+"Datasheet"', raw)
        dblk = block(raw, dm.start())
        dblk_new = re.sub(r'(\(property\s+"Datasheet"\s+)"[^"]*"', lambda _m: _m.group(1) + f'"{m.datasheet}"', dblk, count=1)
        raw = raw[: dm.start()] + dblk_new + raw[dm.start() + len(dblk) :]
    elif m.datasheet:
        ds_uid = uid(f"fp:{m.ref}:ds")
        extra_props += (
            f'\n\t(property "Datasheet" "{m.datasheet}"'
            "\n\t\t(at 0 0 0)"
            '\n\t\t(layer "F.Fab")'
            "\n\t\t(hide yes)"
            f'\n\t\t(uuid "{ds_uid}")'
            "\n\t\t(effects (font (size 1 1) (thickness 0.15)))"
            "\n\t)"
        )

    esc_desc = m.description.replace('"', '\\"')
    if '"Description"' in raw:
        pm = re.search(r'\(property\s+"Description"', raw)
        pblk = block(raw, pm.start())
        pblk_new = re.sub(r'(\(property\s+"Description"\s+)"[^"]*"', lambda _m: _m.group(1) + f'"{esc_desc}"', pblk, count=1)
        raw = raw[: pm.start()] + pblk_new + raw[pm.start() + len(pblk) :]
    elif m.description:
        desc_uid = uid(f"fp:{m.ref}:desc")
        extra_props += (
            f'\n\t(property "Description" "{esc_desc}"'
            "\n\t\t(at 0 0 0)"
            '\n\t\t(layer "F.Fab")'
            "\n\t\t(hide yes)"
            f'\n\t\t(uuid "{desc_uid}")'
            "\n\t\t(effects (font (size 1 1) (thickness 0.15)))"
            "\n\t)"
        )

    if m.function:
        esc_func = m.function.replace('"', '\\"')
        func_uid = uid(f"fp:{m.ref}:func")
        extra_props += (
            f'\n\t(property "Function" "{esc_func}"'
            "\n\t\t(at 0 0 0)"
            '\n\t\t(layer "F.Fab")'
            "\n\t\t(hide yes)"
            f'\n\t\t(uuid "{func_uid}")'
            "\n\t\t(effects (font (size 1 1) (thickness 0.15)))"
            "\n\t)"
        )

    if m.lcsc:
        esc_lcsc = m.lcsc.replace('"', '\\"')
        lcsc_uid = uid(f"fp:{m.ref}:lcsc")
        extra_props += (
            f'\n\t(property "LCSC" "{esc_lcsc}"'
            "\n\t\t(at 0 0 0)"
            '\n\t\t(layer "F.Fab")'
            "\n\t\t(hide yes)"
            f'\n\t\t(uuid "{lcsc_uid}")'
            "\n\t\t(effects (font (size 1 1) (thickness 0.15)))"
            "\n\t)"
        )

    if extra_props:
        raw = raw.replace(meta, meta + extra_props, 1)

    def sync_attr(am):
        tokens = [t for t in am.group(1).split() if t not in ("exclude_from_bom", "dnp")]
        if m.excl_bom:
            tokens.append("exclude_from_bom")
        if m.is_dnp:
            tokens.append("dnp")
        return "(attr " + " ".join(tokens) + ")" if tokens else "(attr)"

    raw = re.sub(r"\(attr\s+([^\)]+)\)", sync_attr, raw, count=1)

    # Map pad net lookup
    pad_net_by_num: dict[str, str] = {}
    for p in pc.pads:
        if p.num and p.net:
            pad_net_by_num[p.num] = p.net

    out = []
    pos = 0
    pad_idx = 0
    for pm in re.finditer(r'\(pad\s+"([^"]*)"', raw):
        if pm.start() < pos:
            continue
        out.append(raw[pos : pm.start()])
        pblk = block(raw, pm.start())
        pos = pm.start() + len(pblk)
        pnum = pm.group(1)
        pad_idx += 1

        def fix_at(am):
            px, py = am.group(1), am.group(2)
            pa = float(am.group(3)) if am.group(3) else 0.0
            na = (pa + pc.rot) % 360
            return f"(at {px} {py})" if na == 0 else f"(at {px} {py} {fmt(na)})"

        pblk = re.sub(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)", fix_at, pblk, count=1)
        pblk = re.sub(r'\s*\(uuid\s+"[^"]+"\)', "", pblk)
        ins = ""
        if pnum and ".Cu" in pblk and pnum in pad_net_by_num:
            nname = pad_net_by_num[pnum]
            nid = net_ids[nname]
            esc_n = nname.replace('"', '\\"')
            ins += f'\n\t\t(net {nid} "{esc_n}")'
        puid = uid(f"pad:{m.ref}:{pnum}:{pad_idx}")
        ins += f'\n\t\t(uuid "{puid}")'
        pblk = pblk[:-1] + ins + "\n\t)"
        out.append(pblk)
    out.append(raw[pos:])
    raw = "".join(out)
    if m.part == "Jumper_2_Open" and ("Bench-drive" in m.function or "USB VBUS" in m.function):
        raw = raw.replace(
            "PinHeader_1x02_P2.54mm_Vertical.wrl",
            "PinHeader_1x02_P2.54mm_Vertical_Shunted_12.wrl",
        )
    elif m.part == "Jumper_3_Open":
        raw = raw.replace(
            "PinHeader_1x03_P2.54mm_Vertical.wrl",
            "PinHeader_1x03_P2.54mm_Vertical_Shunted_12.wrl",
        )
    elif m.fp_id == "LED_SMD:LED_0603_1608Metric" and m.value == "RED":
        raw = raw.replace(
            "LED_0603_1608Metric.wrl",
            "LED_0603_1608Metric_Red.wrl",
        )
    elif m.fp_id == "LED_SMD:LED_0603_1608Metric" and m.value == "YELLOW":
        raw = raw.replace(
            "LED_0603_1608Metric.wrl",
            "LED_0603_1608Metric_Yellow.wrl",
        )
    if m.is_dnp:
        raw = re.sub(r'(\(model\s+"[^"]+")', r"\1\n\t\t(hide yes)", raw)
    return "\n".join("\t" + line for line in raw.strip().splitlines())


def render_dru() -> str:
    hv_cond = " || ".join(f"A.NetName == '{n}'" for n in sorted(HV_ALL_NETS))
    guard_cond = " || ".join(f"A.NetName == '{n}'" for n in GUARDED_ORDER)
    return (
        "(version 1)\n\n"
        '# IPC-2221B >= 20 V provisional maximum clearance (0.50 mm > 2x A6 0.25 mm)\n'
        '# Applied everywhere outside the fixed 0.40 mm pitch J1 mezzanine connector land pattern.\n'
        '(rule "hv_20v_ipc2221_clearance"\n'
        f'\t(condition "({hv_cond}) && !(A.insideArea(\'J1_fanout\') && B.insideArea(\'J1_fanout\'))")\n'
        "\t(constraint clearance (min 0.50mm))\n"
        ")\n\n"
        '# Guarded low-current bus traces stay on F.Cu with >= 0.20 mm clearance to their driven shields.\n'
        '(rule "guarded_bus_f_cu_clearance"\n'
        f'\t(condition "({guard_cond}) && !(A.insideArea(\'J1_fanout\') && B.insideArea(\'J1_fanout\'))")\n'
        "\t(constraint clearance (min 0.20mm))\n"
        ")\n\n"
        '# Reserve the metal standoff and nut landing faces on both sides of the PCB.\n'
        '(rule "riser_standoff_hole_clearance"\n'
        '\t(layer outer)\n'
        "\t(condition \"A.memberOfFootprint('H5') || A.memberOfFootprint('H6')\")\n"
        f"\t(constraint hole_clearance (min {RISER_STANDOFF_RAD - RISER_DRILL_DIAM / 2:.2f}mm))\n"
        ")\n"
    )


def render_pcb(
    placed: dict[str, PlacedComp],
    net_ids: dict[str, int],
    segments: list[Segment],
    vias: list[Via],
    zones_sexp: str,
) -> str:
    nets_sexp = "\n".join(
        f'\t(net {nid} "{nname.replace(chr(34), chr(92) + chr(34))}")'
        for nname, nid in sorted(net_ids.items(), key=lambda kv: kv[1])
    )
    fps_sexp = "\n".join(
        format_placed_footprint(placed[ref], net_ids)
        for ref in sorted(placed, key=ref_sort_key)
    )

    # Local F.Mask and B.Mask solder-mask openings ONLY over the bare-ENIG driven-guard entry collars
    # (Y = 65.2 .. 67.5 near J1 entry vias and Y = 13.8 .. 19.4 around CBJ70 Pad 1/Pad 2), leaving the
    # buried 3-layer coaxial tunnels sealed beneath solder mask along their entire trunk!
    mask_graphics = []
    for idx, seg in enumerate(segments):
        if seg.net in SHIELD_NETS and seg.layer in ("F.Cu", "B.Cu"):
            ylo, yhi = min(seg.y1, seg.y2), max(seg.y1, seg.y2)
            in_cbj_collar = ylo >= 13.5 and yhi <= 19.5
            in_j1_collar = ylo >= 65.1 and yhi <= 67.6
            if min(seg.x1, seg.x2) >= 84.0 and (in_cbj_collar or in_j1_collar):
                mlyr = "F.Mask" if seg.layer == "F.Cu" else "B.Mask"
                muid = uid(f"gr:mask:{idx}:{mlyr}")
                mask_graphics.append(
                    f"\t(gr_line (start {fmt(seg.x1)} {fmt(seg.y1)}) (end {fmt(seg.x2)} {fmt(seg.y2)}) "
                    f'(stroke (width {fmt(seg.width + 0.14)}) (type solid)) (layer "{mlyr}") (uuid "{muid}"))'
                )

    foot_silk_guides = [
        f"\t(gr_circle (center {fmt(hx)} {fmt(hy)}) (end {fmt(hx + SUBBLE_FOOT_RAD)} {fmt(hy)}) "
        f'(stroke (width 0.15) (type solid)) (fill no) (layer "B.SilkS") (uuid "{uid("gr:foot:" + href)}"))'
        for href, hx, hy, _hfunc in CORNER_MOUNTING_HOLES
    ]

    graphics = [
        f'\t(gr_rect (start 0 0) (end {fmt(BOARD_W)} {fmt(BOARD_H)}) '
        f'(stroke (width 0.15) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{uid("gr:edge")}"))',
        *mask_graphics,
        *foot_silk_guides,
        f'\t(gr_text "VIN 6-12V" (at 225 78 0) (layer "F.SilkS") '
        f'(uuid "{uid("gr:j6:vin")}") (effects (font (size 1 1) (thickness 0.15))))',
        *[
            f'\t(gr_text "-    +" (at 224.73 {y} 0) (layer "F.SilkS") '
            f'(uuid "{uid(f"gr:polarity:{y}")}") (effects (font (size 1 1) (thickness 0.18))))'
            for y in (75, 93)
        ],
        f'\t(gr_text "1-2 3V3     2-3 J7" (at 183.54 109 0) (layer "F.SilkS") '
        f'(uuid "{uid("gr:jp4:source")}") (effects (font (size 1 1) (thickness 0.15))))',
        f'\t(gr_text "DIE 3V3 / 3V6 MAX" (at 224 96 0) (layer "F.SilkS") '
        f'(uuid "{uid("gr:j7:die")}") (effects (font (size 1 1) (thickness 0.15))))',
        f'\t(gr_text "GF180MCU Run 3 COB Test Board — 4-Layer Guarded fA/HV Fixture" '
        f'(at 120 177.2 0) (layer "F.SilkS") (uuid "{uid("gr:title")}") '
        f'(effects (font (size 1.4 1.4) (thickness 0.2))))',
        f'\t(gr_text "J20-J28: CBJ70 3-LUG PTFE TRIAX (CENTER=BURIED IN1 SIG, INNER=3-LAYER COAX GUARD, OUTER=GND)" '
        f'(at 153 5.5 0) (layer "F.SilkS") (uuid "{uid("gr:silk:guard_sma")}") '
        f'(effects (font (size 1.0 1.0) (thickness 0.15))))',
        f'\t(gr_text "3-LAYER BURIED COAXIAL GUARDED LOW-CURRENT BUS (NO GND/PWR PLANES)" '
        f'(at 162.5 8.2 0) (layer "F.Fab") (uuid "{uid("gr:note:guard")}") '
        f'(effects (font (size 1.0 1.0) (thickness 0.15))))',
        f'\t(gr_text "HV PROGRAM PATHS (20V PROVISIONAL MAX — OPPOSITE EDGE)" '
        f'(at 116 174.5 0) (layer "F.Fab") (uuid "{uid("gr:note:hv")}") '
        f'(effects (font (size 1.1 1.1) (thickness 0.15))))',
        # Explicit Pin-1 orientation marker at J1 pad 1 (-6.8, +1.54 -> 109.2, 75.54) on F.SilkS & F.Fab
        f'\t(gr_circle (center 107.6 76.2) (end 108.0 76.2) (stroke (width 0.2) (type solid)) '
        f'(fill yes) (layer "F.SilkS") (uuid "{uid("gr:j1:pin1")}"))',
        # Silicon COB outline corners and "1" mark. J1 is not keyed, so a COB also fits turned 180 degrees,
        # which puts high-voltage pins on the wrong die pads. The mark follows the Run 2 reference layout.
        # The north-east corner is left open: it falls on the bare-gold guard collars.
        f'\t(gr_circle (center {fmt(COB_ONE_MARK[0])} {fmt(COB_ONE_MARK[1])}) '
        f'(end {fmt(COB_ONE_MARK[0] + 0.4)} {fmt(COB_ONE_MARK[1])}) (stroke (width 0.2) (type solid)) '
        f'(fill yes) (layer "F.SilkS") (uuid "{uid("gr:silk:cob_one")}"))',
        f'\t(gr_text "COB 1" (at 103.4 65.4 0) (layer "F.SilkS") (uuid "{uid("gr:silk:cob_one_lbl")}") '
        f'(effects (font (size 1.0 1.0) (thickness 0.15))))',
        *[
            f'\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) '
            f'(stroke (width 0.18) (type solid)) (layer "F.SilkS") (uuid "{uid("gr:silk:cob_brk:" + str(bi))}"))'
            for bi, (ax, ay, bx, by) in enumerate(
                (
                    (107.8, 67.8, 107.8, 66.3),
                    (107.8, 66.3, 109.3, 66.3),
                    (107.8, 80.2, 107.8, 81.7),
                    (107.8, 81.7, 109.3, 81.7),
                    (122.7, 81.7, 124.2, 81.7),
                    (124.2, 81.7, 124.2, 80.2),
                )
            )
        ],
        # Poka-Yoke corner alignment brackets & F.Fab keepout frame for upside-down 66.0x57.0mm cal_cob (4.0mm J1 stack)
        f'\t(gr_rect (start {fmt(CAL_COB_MATING_BOX[0])} {fmt(CAL_COB_MATING_BOX[1])}) '
        f'(end {fmt(CAL_COB_MATING_BOX[2])} {fmt(CAL_COB_MATING_BOX[3])}) '
        f'(stroke (width 0.12) (type dash)) (fill no) (layer "F.Fab") (uuid "{uid("gr:fab:cal_cob_box")}"))',
        f'\t(gr_text "CAL-COB 66x57mm UPSIDE-DOWN MATING KEEPOUT (4.0mm J1 STACK, 0 PARTS)" '
        f'(at 117.5 25.2 0) (layer "F.Fab") (uuid "{uid("gr:fab:cal_cob_lbl")}") '
        f'(effects (font (size 0.85 0.85) (thickness 0.13))))',
        *[
            f'\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) '
            f'(stroke (width 0.18) (type solid)) (layer "F.SilkS") (uuid "{uid("gr:silk:cal_cob_brk:" + str(bi))}"))'
            for bi, (ax, ay, bx, by) in enumerate(
                (
                    (84.5, 26.0, 84.5, 23.5),
                    (84.5, 23.5, 87.0, 23.5),
                    (148.0, 23.5, 150.5, 23.5),
                    (150.5, 23.5, 150.5, 26.0),
                    (150.5, 78.0, 150.5, 80.5),
                    (150.5, 80.5, 148.0, 80.5),
                    (87.0, 80.5, 84.5, 80.5),
                    (84.5, 80.5, 84.5, 78.0),
                )
            )
        ],
        # Framed 11-LED Webcam Bring-Up Status Bar (SW corner, all 11 extinguished by LED OFF / QUIET)
        f'\t(gr_rect (start 3.2 121.8) (end 32.8 160.4) (stroke (width 0.15) (type solid)) '
        f'(fill no) (layer "F.SilkS") (uuid "{uid("gr:silk:led_box")}"))',
        f'\t(gr_text "STATUS LEDS (OFF=DARK)" (at 13.0 123.5 0) (layer "F.SilkS") '
        f'(uuid "{uid("gr:silk:led_hdr")}") (effects (font (size 0.85 0.85) (thickness 0.14))))',
        *[
            f'\t(gr_text "{lbl}" (at 6.6 {fmt(ly)} 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:silk:led:" + lbl)}") (effects (font (size 0.85 0.85) (thickness 0.14))))'
            for lbl, ly in (
                ("5V", 128.0),
                ("3V3", 131.0),
                ("VDIE", 134.0),
                ("PWR", 137.0),
                ("LID", 140.0),
                ("CLK", 143.0),
                ("SPI", 146.0),
                ("PUMP", 149.0),
                ("VPP", 152.0),
                ("VPRG", 155.0),
                ("FLT", 158.0),
            )
        ],
    ]

    segs_sexp = []
    for idx, seg in enumerate(segments):
        if abs(seg.x1 - seg.x2) < 1e-6 and abs(seg.y1 - seg.y2) < 1e-6:
            continue
        nid = net_ids[seg.net]
        suid = uid(f"seg:{idx}:{seg.net}:{fmt(seg.x1)}:{fmt(seg.y1)}:{fmt(seg.x2)}:{fmt(seg.y2)}:{seg.layer}")
        segs_sexp.append(
            f"\t(segment (start {fmt(seg.x1)} {fmt(seg.y1)}) (end {fmt(seg.x2)} {fmt(seg.y2)}) "
            f'(width {fmt(seg.width)}) (layer "{seg.layer}") (net {nid}) (uuid "{suid}"))'
        )

    vias_sexp = []
    for idx, v in enumerate(vias):
        nid = net_ids[v.net]
        vuid = uid(f"via:{idx}:{v.net}:{fmt(v.x)}:{fmt(v.y)}")
        vias_sexp.append(
            f"\t(via (at {fmt(v.x)} {fmt(v.y)}) (size {fmt(v.size)}) (drill {fmt(v.drill)}) "
            f'(layers "F.Cu" "B.Cu") (net {nid}) (uuid "{vuid}"))'
        )

    return f"""(kicad_pcb
\t(version 20260206)
\t(generator "pcbnew")
\t(generator_version "10.0")
\t(general
\t\t(thickness 1.6)
\t\t(legacy_teardrops no)
\t)
\t(paper "A2")
\t(title_block
\t\t(title "Test board: 4-layer guarded COB characterization & HV program PCB")
\t\t(date "2026-12-07")
\t\t(rev "A")
\t\t(company "wafer.space GF180MCU Run 3 shuttle")
\t\t(comment 1 "Generated by scripts/board_pcb.py from board/build/board.net; do not edit by hand")
\t)
\t(layers
\t\t(0 "F.Cu" signal)
\t\t(1 "In1.Cu" power)
\t\t(2 "In2.Cu" signal)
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
\t\t(pcbplotparams
\t\t\t(layerselection 0x00010fc_ffffffff)
\t\t\t(plot_on_all_layers_selection 0x0000000_00000000)
\t\t\t(disableapertmacros no)
\t\t\t(usegerberextensions no)
\t\t\t(usegerberattributes yes)
\t\t\t(usegerberadvancedattributes yes)
\t\t\t(creategerberjobfile yes)
\t\t\t(dashed_line_dash_ratio 12.000000)
\t\t\t(dashed_line_gap_ratio 3.000000)
\t\t\t(svgprecision 4)
\t\t\t(plotframeref no)
\t\t\t(mode 1)
\t\t\t(useauxorigin no)
\t\t\t(hpglpennumber 1)
\t\t\t(hpglpenspeed 20)
\t\t\t(hpglpendiameter 15.000000)
\t\t\t(pdf_front_fp_property_popups yes)
\t\t\t(pdf_back_fp_property_popups yes)
\t\t\t(pdf_metadata yes)
\t\t\t(pdf_single_document no)
\t\t\t(dxfpolygonmode yes)
\t\t\t(dxfimperialunits yes)
\t\t\t(dxfusepcbnewfont yes)
\t\t\t(psnegative no)
\t\t\t(psa4output no)
\t\t\t(plot_black_and_white yes)
\t\t\t(sketchpadsonfab no)
\t\t\t(plotpadnumbers no)
\t\t\t(hidednponfab no)
\t\t\t(sketchdnponfab yes)
\t\t\t(crossoutdnponfab yes)
\t\t\t(subtractmaskfromsilk yes)
\t\t\t(outputformat 1)
\t\t\t(mirror no)
\t\t\t(drillshape 1)
\t\t\t(scaleselection 1)
\t\t\t(outputdirectory "fab/gerbers/")
\t\t)
\t)
{nets_sexp}
{fps_sexp}
{chr(10).join(graphics)}
{chr(10).join(segs_sexp)}
{chr(10).join(vias_sexp)}
{zones_sexp}
\t(embedded_fonts no)
)
"""


def generate(netlist_path: Path = NETLIST_FILE, lib_dir: Path | None = None) -> dict[str, str]:
    if lib_dir is None:
        lib_dir = BOARD_DIR / "lib"
    nl, metas, net_ids = load_netlist_metadata(netlist_path)
    placed = place_components(nl, metas, lib_dir)
    segments: list[Segment] = []
    vias: list[Via] = []

    # 1. Analytic guarded low-current bus & 4-layer guard rings + shield leads
    route_guarded_bus(nl, placed, segments, vias)

    # 2. J1 0.4 mm pitch fanout + SMD GND escape vias
    anchors = fanout_mezzanine_and_gnd(nl, placed, segments, vias)

    # 3. Multi-layer A* routing for all remaining nets (HV first, Power second, Signal third)
    router = GridRouter(placed, segments, vias)
    router.initialize_obstacles()

    pre_routed = GUARDED_SET | SHIELD_NETS | {"GND", "VPP", "PUMP_OUT", "USB_DM", "USB_DP"}
    to_route = [
        n
        for n in sorted(nl.nets.keys())
        if n not in pre_routed and not n.startswith("unconnected-(")
    ]

    def net_priority(n: str) -> tuple[int, int, str]:
        # Reserve both sides of the antifuse header resistors before power and general signals.
        cat = 0 if n in HV_ALL_NETS else (1 if n.removesuffix("_H") in ANTIFUSE_NETS else (2 if n in POWER_NETS else 3))
        return (cat, len(nl.nets[n]), n)

    to_route.sort(key=net_priority)

    # Pre-acquire escape grid terminals and vertical via shafts for ALL nets up front so no pad gets boxed in!
    prepared_nets: list[tuple[str, list[tuple[float, float, bool]], list[tuple[int, int, int]]]] = []
    for net in to_route:
        terms: list[tuple[float, float, bool]] = []
        for ref, pin in sorted(nl.nets[net]):
            if (ref, pin) in anchors:
                anchor = anchors[(ref, pin)]
                if anchor is not None:
                    terms.append((*anchor, True))
                continue
            if ref not in placed:
                continue
            matching = [p for p in placed[ref].pads if p.num == pin]
            if not matching:
                continue
            p0 = matching[0]
            terms.append((p0.wx, p0.wy, p0.is_tht))

        uniq_terms: list[tuple[float, float, bool]] = []
        for wx, wy, tht in terms:
            if not any(math.hypot(wx - ux, wy - uy) < 0.02 for ux, uy, _ in uniq_terms):
                uniq_terms.append((wx, wy, tht))
        if len(uniq_terms) < 2:
            continue

        is_hv = net in HV_ALL_NETS
        is_pwr = net in POWER_NETS
        width = 0.38 if is_hv else (0.25 if is_pwr else 0.20)
        gnodes: list[tuple[int, int, int]] = []
        for wx, wy, tht in uniq_terms:
            node = router.acquire_grid_terminal(wx, wy, tht, net, width)
            if node not in gnodes:
                gnodes.append(node)
        prepared_nets.append((net, uniq_terms, gnodes))

    for net, uniq_terms, gnodes in prepared_nets:
        router.route_net_nodes(net, uniq_terms, gnodes)

    # Prune any pre-dropped fanout via on non-GND nets that touches ZERO non-F.Cu segments anywhere along a segment!
    non_fcu_by_net: dict[str, list[Segment]] = collections.defaultdict(list)
    for seg in segments:
        if seg.layer != "F.Cu":
            non_fcu_by_net[seg.net].append(seg)
    vias[:] = [
        v
        for v in vias
        if v.net == "GND"
        or v.net in SHIELD_NETS
        or v.net in GUARDED_SET
        or any(
            seg_dist_sq(seg.x1, seg.y1, seg.x2, seg.y2, v.x, v.y) < 1e-4
            for seg in non_fcu_by_net.get(v.net, ())
        )
    ]

    # 4. Pure-Python keyhole-connected In1.Cu GND reference plane
    zones_sexp = build_in1_gnd_zone(placed, segments, vias, net_ids["GND"])

    return {
        "board.kicad_pcb": render_pcb(placed, net_ids, segments, vias, zones_sexp),
        "board.kicad_dru": render_dru(),
    }


def export_jlcpcb_assembly_files(netlist_path: Path, lib_dir: Path, fab_dir: Path) -> None:
    """Emit turnkey JLCPCB SMT assembly BOM (board-jlcpcb-bom.csv) and CPL (board-jlcpcb-cpl.csv)."""
    nl, metas, _net_ids = load_netlist_metadata(netlist_path)
    placed = place_components(nl, metas, lib_dir)

    smt_items: list[PlacedComp] = []
    for ref in sorted(placed, key=ref_sort_key):
        pc = placed[ref]
        m = pc.meta
        if m.is_dnp or m.excl_bom or not m.lcsc:
            continue
        if all(p.is_tht for p in pc.pads) or not pc.pads:
            continue
        smt_items.append(pc)

    # Group BOM rows by (Package, LCSC Part #) so duplicate-LCSC lines never go unticked on JLCPCB
    groups: dict[tuple[str, str], list[PlacedComp]] = collections.defaultdict(list)
    for pc in smt_items:
        pkg = pc.meta.fp_id.split(":", 1)[-1]
        groups[(pkg, pc.meta.lcsc)].append(pc)

    bom_buf = io.StringIO()
    bom_writer = csv.writer(bom_buf, lineterminator="\n")
    bom_writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    bom_rows = []
    for (pkg, lcsc), pcs in groups.items():
        vals = "; ".join(sorted({p.meta.value for p in pcs if p.meta.value.strip()}))
        refs = ",".join(p.meta.ref for p in sorted(pcs, key=lambda p: ref_sort_key(p.meta.ref)))
        bom_rows.append((vals, pkg, lcsc, refs))
    bom_rows.sort()
    for vals, pkg, lcsc, refs in bom_rows:
        bom_writer.writerow([vals, refs, pkg, lcsc])
    (fab_dir / "board-jlcpcb-bom.csv").write_text(bom_buf.getvalue(), encoding="utf-8", newline="\n")

    cpl_buf = io.StringIO()
    cpl_writer = csv.writer(cpl_buf, lineterminator="\n")
    cpl_writer.writerow(["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"])
    for pc in sorted(smt_items, key=lambda p: ref_sort_key(p.meta.ref)):
        pkg = pc.meta.fp_id.split(":", 1)[-1]
        rot = jlcpcb_rotation(pkg, pc.rot, pc.meta.lcsc)
        cpl_writer.writerow(
            [
                pc.meta.ref,
                pc.meta.value,
                pkg,
                f"{pc.x:.4f}mm",
                f"{-pc.y:.4f}mm",
                f"{rot:.1f}",
                "Top",
            ]
        )
    (fab_dir / "board-jlcpcb-cpl.csv").write_text(cpl_buf.getvalue(), encoding="utf-8", newline="\n")


def export_fabrication_outputs(board_dir: Path, fab_dir: Path, quiet: bool = False) -> None:
    sch_path = board_dir / "board.kicad_sch"

    def bill_of_materials(cli: KicadCliRunner) -> None:
        # 5. Bill of Materials (BOM) from schematic (includes verified LCSC column)
        cli.run(
            "sch",
            "export",
            "bom",
            "--exclude-dnp",
            "--fields",
            "Reference,Value,Footprint,${QUANTITY},${DNP},LCSC,Datasheet,Description",
            "--labels",
            "Refs,Value,Footprint,Qty,DNP,LCSC,Datasheet,Description",
            "--group-by",
            "Value,Footprint",
            "-o",
            str(fab_dir / "board-bom.csv"),
            str(sch_path),
        )

        # 5b. Turnkey JLCPCB SMT BOM + CPL (matched 1:1 SMT designators with JLCPCB rotation offsets)
        export_jlcpcb_assembly_files(board_dir / "build/board.net", board_dir / "lib", fab_dir)

    export_pcb_fabrication(
        KicadCliRunner(board_dir, quiet=quiet, error_type=PcbError),
        fab_dir,
        stem="board",
        pdf_layers="F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,F.Mask,B.Mask,F.Fab,Edge.Cuts",
        date="2026-12-07",
        assembly_step=bill_of_materials,
    )

    # Strip any machine-local absolute directory prefix from board/build/board.net (source ...)
    net_path = board_dir / "build/board.net"
    if net_path.is_file():
        ntxt = net_path.read_text(encoding="utf-8")
        ntxt_norm = re.sub(
            r'\(source\s+"[^"]*board/board\.kicad_sch"\)',
            '(source "board/board.kicad_sch")',
            ntxt,
            count=1,
        )
        if ntxt_norm != ntxt:
            net_path.write_text(ntxt_norm, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate board/board.kicad_pcb from board/build/board.net, or check it is current."
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="write board/board.kicad_pcb and board/board.kicad_dru; by default only check",
    )
    parser.add_argument(
        "--fab",
        action="store_true",
        help="with --write, run kicad-cli to verify DRC and emit fabrication outputs under board/fab/",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=BOARD_DIR,
        help="output directory for board.kicad_pcb and board.kicad_dru",
    )
    parser.add_argument("--netlist", type=Path, default=NETLIST_FILE)
    parser.add_argument("--fab-dir", type=Path, default=FAB_DIR)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    try:
        files = generate(netlist_path=args.netlist)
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
                print(f"wrote {len(files)} PCB files to {args.output}")
            if args.fab:
                export_fabrication_outputs(args.output, args.fab_dir, quiet=args.quiet)
            return 0

        if stale:
            print(
                f"stale or missing: {', '.join(stale)}; run python3 scripts/board_pcb.py --write",
                file=sys.stderr,
            )
            return 1

        if not args.quiet:
            print(f"{len(files)} PCB files are current")
        return 0
    except (PcbError, SexpError, bnc.NetlistError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
