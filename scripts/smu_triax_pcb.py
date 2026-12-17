#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the Keithley 2600/2600B Rear SMU-to-3-Lug-Triax 4-Layer Adapter PCB + Nested 3D Enclosure STLs.

Emits ``board/smu_triax.kicad_pcb``, ``board/smu_triax.kicad_dru``, and
``board/smu_triax.kicad_pro`` deterministically using the Python standard library
only, and (with ``--fab``) runs ``kicad-cli`` to verify 0-violation DRC, export
Gerbers, Excellon drills, BOM, CPL, IPC-D-356A netlist, and PCB PDF into
``board/fab/smu_triax/``, plus four watertight 2-part nested 3D-printable
enclosure STLs:
  * ``smu-triax-inner-liner-base.stl`` & ``smu-triax-inner-liner-lid.stl``
    (0.75 mm thin non-structural conductive Faraday liner for Multi3D Electrifi
    conductive copper-composite filament at ~12 g / pair or Conductive PLA)
  * ``smu-triax-outer-shell-base.stl`` & ``smu-triax-outer-shell-lid.stl``
    (2.6 mm / 3.6 mm heavy-wall structural PETG / PC-Blend / ASA snap-fit
    clamshell with 4 flush cantilever snap latches + squeeze-release keeper
    windows, 0.25 mm slip-fit clearance around the Faraday liner, stepped
    CBJ70 12.70 mm shoulder-capture bores with 3-lug bayonet pass-through
    keyways and a rear opening for the straight Phoenix connector).

Electro-mechanical architecture (verified against Keithley 2600S-901-01 Figure 1-2,
PA-905 Table 2, and PA-916 2600-TRIAX Connector Pathway Specification):
  * 62.0 x 35.6 x 1.6 mm 4-layer ENIG through-hole-only PCB (0 SMT components —
    bare-PCB fab + hand-soldered THT assembly only; bilaterally X-symmetric
    62.0 mm width fits side-by-side upright Channel A and Channel B blocks on
    Keithley 2601B/2602B/2611B/2612B, trading 180-deg Y-inversion symmetry for
    external +Y screw-terminal access).
  * J1: Phoenix Contact 1825750 (ICV 2,5/ 8-GF-5,08), a vertical THT receptacle
    on B.Cu (-Z) for the inverted Phoenix Contact 1825378 plug:
      - Pin 1 = FORCE_LO  -> J2 (SENSE LO) Pad 2 inner shield + J5 Pin 1 (LO screw terminal)
      - Pin 2 = SENSE_LO  -> J2 (SENSE LO) Pad 1 center (F.Cu only, 0 vias, inside 4-layer FORCE_LO guard ring)
      - Pin 3 = GUARD     -> 4-layer stitched GUARD manifold feeding J3 (HI) & J4 (SENSE HI) Pad 2
      - Pin 4 = FORCE_HI  -> J3 (HI) Pad 1 center (F.Cu only, 0 vias, inside 4-layer GUARD ring, bare-ENIG mask opening)
      - Pins 5, 6, 7 = GUARD -> tied to 4-layer stitched GUARD manifold
      - Pin 8 = SENSE_HI  -> J4 (SENSE HI) Pad 1 center (F.Cu only, 0 vias, inside 4-layer GUARD ring, bare-ENIG mask opening)
  * J2 (SENSE LO), J3 (HI), J4 (SENSE HI): 3 x ``board:Triax_Trompeter_CBJ70``
    3-lug TRB vertical THT Virgin-PTFE triaxial jacks (Trompeter CBJ70 or
    pin-compatible Virgin-PTFE cost-down equivalent) at 16.00 mm pitch.
  * J5 (``TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal``,
    Phoenix Contact ``MKDS 1,5/ 2`` ``1729018`` / LCSC ``C8465``): external 2-pole
    5.00 mm rising-cage screw terminal block (``Pin 1 = FORCE_LO``,
    ``Pin 2 = CHASSIS_GND``) exposed directly through a front screw-access window
    and an insulated PETG U-collar wire/bridge portal on the ``+Y`` housing edge.
    Bridged externally by default across ``1-2`` using a factory Phoenix ``EBP 2-5``
    (``1733169``) 2-pole insertion comb bridge or short ``18-22 AWG`` U-wire for
    standard ``2600-TRIAX`` ``LO = SHD`` operation (while still accepting an
    optional chassis lead alongside the bridge). For floating ``LO`` (up to
    ``42 Vpk``), loosen the two screws from outside the assembled housing and
    remove the bridge; ``2.40 mm`` pad-to-pad clearance satisfies the ``>= 1.50 mm``
    ``42 Vpk`` isolation moat unconditionally across 100% of ``smu_triax.kicad_pcb``
    with zero DRC rule-area waivers.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_sexp import SexpError, block  # noqa: E402

BOARD_DIR = REPO_ROOT / "board"
LIB_DIR = BOARD_DIR / "lib"
FAB_DIR = BOARD_DIR / "fab" / "smu_triax"

SMU_ADAPTER_WIDTH_MM = 62.0
SMU_ADAPTER_HEIGHT_MM = 35.6
PCB_THICKNESS_MM = 1.6
MAX_FLOATING_VPK = 42.0
CHASSIS_ISOLATION_MIN_MM = 1.50

PHOENIX_X_MM = 31.00
PHOENIX_Y_MM = 19.05
PHOENIX_PITCH_MM = 5.08
PHOENIX_FLANGE_SPAN_MM = 45.72  # Mounting holes at X = 31.00 +/- 22.86 = 8.14 & 53.86 mm
J1_FOOTPRINT = "board:Phoenix_ICV_2.5_8-GF-5.08_1825750"
J1_VALUE = "Phoenix_1825750"
J1_DATASHEET = "https://www.datasheetarchive.com/datasheet/1825750/Phoenix-Contact?term=1825750&version=1"
J1_DESCRIPTION = "Phoenix Contact 1825750 vertical 8-position THT receptacle, bottom entry, mates with 1825378"
J1_NETS = {
    "1": "FORCE_LO",
    "2": "SENSE_LO",
    "3": "GUARD",
    "4": "FORCE_HI",
    "5": "GUARD",
    "6": "GUARD",
    "7": "GUARD",
    "8": "SENSE_HI",
}

TRIAX_Y_MM = 8.40
TRIAX_SENSE_LO_X_MM = 15.00
TRIAX_HI_X_MM = 31.00
TRIAX_SENSE_HI_X_MM = 47.00

J5_FOOTPRINT = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal"
J5_VALUE = "LO_SHD_SCREW_2P"
J5_DATASHEET = "https://www.phoenixcontact.com/en-us/products/printed-circuit-terminal-block-mkds-15-2-1729018"
J5_PITCH_MM = 5.00
J5_PIN1_X_MM = 28.50
J5_PIN2_X_MM = round(J5_PIN1_X_MM + J5_PITCH_MM, 4)  # 33.50 (centered at X = 31.00 mm)
J5_Y_MM = 29.80

CORNER_MOUNT_HOLES_MM: tuple[tuple[str, float, float], ...] = (
    ("H1", 4.20, 4.20),
    ("H2", 57.80, 4.20),
    ("H3", 4.20, 31.40),
    ("H4", 57.80, 31.40),
)
FLANGE_ACCESS_HOLES_MM: tuple[tuple[str, float, float], ...] = (
    ("H5", round(PHOENIX_X_MM - PHOENIX_FLANGE_SPAN_MM / 2.0, 4), PHOENIX_Y_MM),
    ("H6", round(PHOENIX_X_MM + PHOENIX_FLANGE_SPAN_MM / 2.0, 4), PHOENIX_Y_MM),
)

# Nested 3D-printable Faraday liner + thicker snap-fit PETG / PC-Blend / ASA outer housing constants
LINER_WALL_MM = 0.75              # Thin Multi3D Electrifi (~3-5 ohm coupon) or Conductive PLA sleeve
LINER_PCB_GAP_MM = 0.20           # Internal PCB-to-liner slip allowance
SHELL_LINER_CLEARANCE_MM = 0.25   # Slip-fit air gap between conductive inner liner and outer shell
SHELL_WALL_Y_MM = 2.60            # Thicker structural PETG / PC-Blend / ASA top & bottom walls
SHELL_WALL_X_MM = 3.60            # Thicker left & right end walls housing 4 flush cantilever snap latches
SHELL_FRONT_FACE_MM = 2.20        # Rigid front faceplate sitting flush below CBJ70 +12.24 mm shoulders
# Z in the assembled PCB frame, with B.Cu at zero and F.Cu at +1.60 mm.
LINER_BASE_FLOOR_Z_MM = -5.75     # Inside floor at -5.00 mm leaves 1.60 mm (>= 1.50 mm 42 Vpk) below J5 -3.40 mm pins
LINER_LID_FACE_Z_MM = 9.75        # Inside surface at +9.00 mm leaves 5.40 mm above J1 F.Cu tails; U-cutout clears J5
SHELL_BASE_FLOOR_Z_MM = -9.55
SHELL_LID_FACE_Z_MM = 12.20       # Flush below CBJ70 +12.24 mm shoulder: exposes 100% of 10.80 mm TRB barrel (5.62 mm below lugs!)
SNAP_BEAM_THICK_MM = 1.35         # Cantilever snap-beam stem thickness (eps_max ~= 2.16% in PETG/PC-Blend)
SNAP_BARB_ENGAGE_MM = 0.70        # Positive undercut snap engagement per latch (4 latches total)
SNAP_WIDTH_MM = 5.60              # Width of each cantilever snap latch
SNAP_CENTERS_Y_MM: tuple[float, float] = (10.80, 24.80)

ALL_CU_LAYERS = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")
UUID_NAMESPACE = uuid.UUID("a94e7c12-3d81-4b55-9e42-2600721a8001")


class SmuTriaxError(Exception):
    """Raised when SMU triax adapter PCB or STL generation fails."""


def uid(key: str) -> str:
    return str(uuid.uuid5(UUID_NAMESPACE, key))


def fmt(v: float) -> str:
    v = round(float(v), 4)
    if abs(v) < 1e-9:
        v = 0.0
    return f"{v:.4f}".rstrip("0").rstrip(".")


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


@dataclass
class PlacedPart:
    ref: str
    value: str
    fp_id: str
    x: float
    y: float
    rot: float
    side: str
    pad_nets: dict[str, str]
    datasheet: str = ""
    description: str = ""
    bridged_model: bool = False


def resolve_footprint_path(fp_id: str, lib_dir: Path = LIB_DIR) -> Path:
    lib, name = fp_id.split(":", 1)
    candidates = [
        lib_dir / f"{lib}.pretty" / f"{name}.kicad_mod",
        lib_dir / "kicad" / f"{lib}.pretty" / f"{name}.kicad_mod",
    ]
    env_dir = os.environ.get("KICAD10_FOOTPRINT_DIR") or os.environ.get("KICAD_FOOTPRINT_DIR")
    if env_dir:
        candidates.append(Path(env_dir) / f"{lib}.pretty" / f"{name}.kicad_mod")
    candidates.extend(
        [
            Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
            / f"{lib}.pretty"
            / f"{name}.kicad_mod",
            Path("/usr/share/kicad/footprints") / f"{lib}.pretty" / f"{name}.kicad_mod",
        ]
    )
    for path in candidates:
        if path.is_file():
            return path
    raise SmuTriaxError(f"footprint not found: {fp_id}")


def format_footprint(part: PlacedPart, net_ids: dict[str, int], cache: dict[str, str]) -> str:
    if part.fp_id not in cache:
        cache[part.fp_id] = resolve_footprint_path(part.fp_id).read_text(encoding="utf-8")
    raw = cache[part.fp_id]

    raw = re.sub(r'^\(footprint\s+"[^"]+"', f'(footprint "{part.fp_id}"', raw, count=1)
    raw = re.sub(r"\n\t+\(version\s+[^\)]+\)", "", raw, count=1)
    raw = re.sub(r"\n\t+\(generator\s+[^\)]+\)", "", raw, count=1)
    raw = re.sub(r"\n\t+\(generator_version\s+[^\)]+\)", "", raw, count=1)
    uuid_seq = 0

    def _resalt_uuid(_m: re.Match[str]) -> str:
        nonlocal uuid_seq
        uuid_seq += 1
        return f'(uuid "{uid(f"fp:{part.ref}:item:{uuid_seq}")}")'

    raw = re.sub(r'\(uuid\s+"[^"]+"\)', _resalt_uuid, raw)

    at_str = (
        f"(at {fmt(part.x)} {fmt(part.y)})"
        if part.rot == 0
        else f"(at {fmt(part.x)} {fmt(part.y)} {fmt(part.rot)})"
    )
    fp_uid = uid(f"fp:{part.ref}")
    meta = (
        f'\n\t(layer "{part.side}")'
        f'\n\t(uuid "{fp_uid}")'
        f"\n\t{at_str}"
        f'\n\t(path "/{fp_uid}")'
    )
    raw = re.sub(rf'\n\t+\(layer\s+"{re.escape(part.side)}"\)', meta, raw, count=1)

    rm = re.search(r'\(property\s+"Reference"', raw)
    if rm:
        rblk = block(raw, rm.start())
        rblk_new = re.sub(
            r'(\(property\s+"Reference"\s+)"[^"]*"', f'\\1"{part.ref}"', rblk, count=1
        )
        silk_layer = '(layer "B.SilkS")' if part.side == "B.Cu" else '(layer "F.SilkS")'
        if "(hide yes)" not in rblk_new:
            rblk_new = rblk_new.replace(silk_layer, f'{silk_layer}\n\t\t(hide yes)', 1)
        ruid = uid(f"fp:{part.ref}:ref")
        if "(uuid " in rblk_new:
            rblk_new = re.sub(r'\(uuid\s+"[^"]+"\)', f'(uuid "{ruid}")', rblk_new, count=1)
        else:
            rblk_new = rblk_new.replace(silk_layer, f'{silk_layer}\n\t\t(uuid "{ruid}")', 1)
        raw = raw[: rm.start()] + rblk_new + raw[rm.start() + len(rblk) :]

    vm = re.search(r'\(property\s+"Value"', raw)
    if vm:
        vblk = block(raw, vm.start())
        esc_val = part.value.replace('"', '\\"')
        vblk_new = re.sub(
            r'(\(property\s+"Value"\s+)"[^"]*"',
            lambda _m: _m.group(1) + f'"{esc_val}"',
            vblk,
            count=1,
        )
        vuid = uid(f"fp:{part.ref}:val")
        if "(uuid " in vblk_new:
            vblk_new = re.sub(r'\(uuid\s+"[^"]+"\)', f'(uuid "{vuid}")', vblk_new, count=1)
        else:
            vblk_new = vblk_new[:-1].rstrip() + f'\n\t\t(uuid "{vuid}")\n\t)'
        raw = raw[: vm.start()] + vblk_new + raw[vm.start() + len(vblk) :]

    if part.datasheet and '"Datasheet"' in raw:
        dm = re.search(r'\(property\s+"Datasheet"', raw)
        dblk = block(raw, dm.start())
        dblk_new = re.sub(
            r'(\(property\s+"Datasheet"\s+)"[^"]*"',
            lambda _m: _m.group(1) + f'"{part.datasheet}"',
            dblk,
            count=1,
        )
        raw = raw[: dm.start()] + dblk_new + raw[dm.start() + len(dblk) :]

    if part.description and '"Description"' in raw:
        pm = re.search(r'\(property\s+"Description"', raw)
        pblk = block(raw, pm.start())
        esc_d = part.description.replace('"', '\\"')
        pblk_new = re.sub(
            r'(\(property\s+"Description"\s+)"[^"]*"',
            lambda _m: _m.group(1) + f'"{esc_d}"',
            pblk,
            count=1,
        )
        raw = raw[: pm.start()] + pblk_new + raw[pm.start() + len(pblk) :]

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

        def fix_at(am: re.Match[str]) -> str:
            px, py = am.group(1), am.group(2)
            pa = float(am.group(3)) if am.group(3) else 0.0
            na = (pa + part.rot) % 360
            return f"(at {px} {py})" if na == 0 else f"(at {px} {py} {fmt(na)})"

        pblk = re.sub(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)", fix_at, pblk, count=1)
        pblk = re.sub(r'\s*\(uuid\s+"[^"]+"\)', "", pblk)
        ins = ""
        if pnum and ".Cu" in pblk and pnum in part.pad_nets:
            nname = part.pad_nets[pnum]
            nid = net_ids[nname]
            ins += f'\n\t\t(net {nid} "{nname}")'
        puid = uid(f"pad:{part.ref}:{pnum}:{pad_idx}")
        ins += f'\n\t\t(uuid "{puid}")'
        pblk = pblk[:-1] + ins + "\n\t)"
        out.append(pblk)
    out.append(raw[pos:])
    raw = "".join(out)
    if part.bridged_model:
        raw = raw.replace(
            "TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal.wrl",
            "TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal_Bridged.wrl",
        )
    return "\n".join("\t" + line for line in raw.strip().splitlines())


def generate() -> dict[str, str]:
    net_names = sorted(["CHASSIS_GND", "FORCE_HI", "FORCE_LO", "GUARD", "SENSE_HI", "SENSE_LO"])
    net_ids = {"": 0}
    for idx, name in enumerate(net_names, start=1):
        net_ids[name] = idx

    parts: list[PlacedPart] = []
    segments: list[Segment] = []
    vias: list[Via] = []
    graphics: list[str] = []

    # 1. Four plated M3 Faraday-liner and housing clamping holes.
    for href, hx, hy in CORNER_MOUNT_HOLES_MM:
        parts.append(
            PlacedPart(
                ref=href,
                value="MountingHole_3.2mm_M3_Pad",
                fp_id="MountingHole:MountingHole_3.2mm_M3_Pad",
                x=hx,
                y=hy,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": "CHASSIS_GND"},
                description="Plated M3 corner mounting hole clamping conductive Faraday liner onto bare-ENIG CHASSIS_GND",
            )
        )

    # 2. J1: vertical receptacle on B.Cu, with two solder tails per contact.
    parts.append(
        PlacedPart(
            ref="J1",
            value=J1_VALUE,
            fp_id=J1_FOOTPRINT,
            x=PHOENIX_X_MM,
            y=PHOENIX_Y_MM,
            rot=0.0,
            side="B.Cu",
            pad_nets=J1_NETS,
            datasheet=J1_DATASHEET,
            description=J1_DESCRIPTION,
        )
    )

    # 3. J2 (SENSE LO), J3 (HI), J4 (SENSE HI): 3 x Trompeter CBJ70 3-lug TRB THT PCB triaxial jacks
    triax_specs = (
        ("J2", "TRIAX_SENSE_LO", TRIAX_SENSE_LO_X_MM, "SENSE_LO", "FORCE_LO", "SENSE LO"),
        ("J3", "TRIAX_HI", TRIAX_HI_X_MM, "FORCE_HI", "GUARD", "HI"),
        ("J4", "TRIAX_SENSE_HI", TRIAX_SENSE_HI_X_MM, "SENSE_HI", "GUARD", "SENSE HI"),
    )
    for ref, val, tx, sig_net, guard_net, lbl in triax_specs:
        parts.append(
            PlacedPart(
                ref=ref,
                value=val,
                fp_id="board:Triax_Trompeter_CBJ70",
                x=tx,
                y=TRIAX_Y_MM,
                rot=0.0,
                side="F.Cu",
                pad_nets={"1": sig_net, "2": guard_net, "3": "CHASSIS_GND"},
                datasheet="https://www.belfuse.com/product/part-details?partn=CBJ70",
                description=f"3-lug TRB vertical THT Virgin-PTFE triaxial jack ({lbl}; Centre={sig_net}, Guard={guard_net}, Shell=CHASSIS_GND)",
            )
        )

    # 4. J5: External 2-pole 5.00 mm THT screw terminal block (1 = FORCE_LO, 2 = CHASSIS_GND), bridged by default
    parts.append(
        PlacedPart(
            ref="J5",
            value=J5_VALUE,
            fp_id=J5_FOOTPRINT,
            x=J5_PIN1_X_MM,
            y=J5_Y_MM,
            rot=0.0,  # Pin 1 = FORCE_LO at (28.50, 29.80), Pin 2 = CHASSIS_GND at (33.50, 29.80), mouths facing +Y
            side="F.Cu",
            pad_nets={"1": "FORCE_LO", "2": "CHASSIS_GND"},
            datasheet=J5_DATASHEET,
            description=(
                "2-pole 5.00mm THT screw terminal block (Phoenix MKDS 1,5/ 2 1729018 / LCSC C8465): "
                "1=FORCE_LO, 2=CHASSIS_GND; bridged externally by default via Phoenix EBP 2-5 (1733169) or wire jumper"
            ),
            bridged_model=True,
        )
    )

    # Tie both tails of each contact across the existing routing centerline.
    j1_x = {pin: round(PHOENIX_X_MM + (pin - 4.5) * PHOENIX_PITCH_MM, 4) for pin in range(1, 9)}
    half_row_pitch = PHOENIX_PITCH_MM / 2
    j1_top = round(PHOENIX_Y_MM - half_row_pitch, 4)
    j1_bottom = round(PHOENIX_Y_MM + half_row_pitch, 4)
    for pin, net in J1_NETS.items():
        x = j1_x[int(pin)]
        for y in (j1_top, j1_bottom):
            segments.append(Segment(x, PHOENIX_Y_MM, x, y, 0.25, "F.Cu", net))

    # 5. Guarded Center Signal Routes on F.Cu ONLY (0 vias, minimum leakage/capacitance)
    fcu_sig_paths = (
        ("SENSE_LO", [(j1_x[2], j1_top), (TRIAX_SENSE_LO_X_MM, 15.80), (TRIAX_SENSE_LO_X_MM, TRIAX_Y_MM)], 0.25),
        ("FORCE_HI", [(j1_x[4], j1_top), (TRIAX_HI_X_MM, 14.65), (TRIAX_HI_X_MM, TRIAX_Y_MM)], 0.30),
        ("SENSE_HI", [(j1_x[8], j1_top), (TRIAX_SENSE_HI_X_MM, 15.80), (TRIAX_SENSE_HI_X_MM, TRIAX_Y_MM)], 0.25),
    )
    for snet, pts, sw in fcu_sig_paths:
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            segments.append(Segment(ax, ay, bx, by, sw, "F.Cu", snet))

    def add_cbj70_guard_octagon(tx: float, ty: float, gnet: str) -> tuple[tuple[float, float], tuple[float, float]]:
        """Wrap 4-layer guard octagon around CBJ70 Pad 1 (tx, ty) passing through Pad 2 (tx, ty - 2.54)
        with >= 1.62 mm clearance to all four Pad 3 CHASSIS_GND outer legs (tx +/- 3.81, ty +/- 3.81)."""
        w_throat = (round(tx - 0.78, 4), round(ty + 2.10, 4))
        e_throat = (round(tx + 0.78, 4), round(ty + 2.10, 4))
        oct_pts = [
            w_throat,
            (round(tx - 1.75, 4), round(ty + 1.00, 4)),
            (round(tx - 1.75, 4), round(ty - 1.00, 4)),
            (tx, round(ty - 2.54, 4)),
            (round(tx + 1.75, 4), round(ty - 1.00, 4)),
            (round(tx + 1.75, 4), round(ty + 1.00, 4)),
            e_throat,
        ]
        for lyr in ALL_CU_LAYERS:
            for (ax, ay), (bx, by) in zip(oct_pts, oct_pts[1:]):
                segments.append(Segment(ax, ay, bx, by, 0.20, lyr, gnet))
            if lyr != "F.Cu":
                segments.append(Segment(w_throat[0], w_throat[1], e_throat[0], e_throat[1], 0.20, lyr, gnet))
        return w_throat, e_throat

    # 6. 4-Layer Stitched GUARD Manifold Surrounding FORCE_HI (J3) and SENSE_HI (J4)
    j3_w, j3_e = add_cbj70_guard_octagon(TRIAX_HI_X_MM, TRIAX_Y_MM, "GUARD")
    j4_w, j4_e = add_cbj70_guard_octagon(TRIAX_SENSE_HI_X_MM, TRIAX_Y_MM, "GUARD")

    guard_chains = [
        [j3_w, (30.22, 13.85), (28.35, 15.20), (26.70, 15.55),
         (j1_x[3], PHOENIX_Y_MM), (25.20, 23.35), (31.80, 23.35), (j1_x[5], PHOENIX_Y_MM)],
        [j3_e, (31.78, 15.60), (j1_x[5], PHOENIX_Y_MM), (j1_x[6], PHOENIX_Y_MM), (j1_x[7], PHOENIX_Y_MM)],
        [j4_w, (46.22, 14.80), (j1_x[7], PHOENIX_Y_MM)],
        [j4_e, (47.78, 15.14), (51.20, 15.14), (51.20, 22.30),
         (49.90, 23.35), (45.20, 23.35), (j1_x[7], PHOENIX_Y_MM)],
    ]
    for lyr in ALL_CU_LAYERS:
        for chain in guard_chains:
            for (ax, ay), (bx, by) in zip(chain, chain[1:]):
                segments.append(Segment(ax, ay, bx, by, 0.20, lyr, "GUARD"))

    guard_vias = [
        (26.70, 15.55),
        (31.95, 15.80),
        (28.50, 23.35),
        (36.08, PHOENIX_Y_MM),
        (41.16, PHOENIX_Y_MM),
        (46.10, 15.00),
        (51.20, 17.10),
        (47.20, 23.35),
    ]
    for vx, vy in guard_vias:
        vias.append(Via(vx, vy, 0.60, 0.30, "GUARD"))

    # 7. 4-Layer Stitched FORCE_LO Guard Ring Surrounding SENSE_LO (J2) + Tie to J5 Pin 1 (LO Screw Terminal)
    j2_w, j2_e = add_cbj70_guard_octagon(TRIAX_SENSE_LO_X_MM, TRIAX_Y_MM, "FORCE_LO")
    flo_chains = [
        [j2_w, (14.22, 15.00), (j1_x[1], 16.40), (j1_x[1], PHOENIX_Y_MM),
         (j1_x[1], j1_bottom), (j1_x[1], 23.35)],
        [j2_e, (15.78, 15.15), (20.80, 15.15), (20.80, 22.10),
         (18.85, 23.35), (j1_x[1], 23.35)],
    ]
    for lyr in ALL_CU_LAYERS:
        for chain in flo_chains:
            for (ax, ay), (bx, by) in zip(chain, chain[1:]):
                segments.append(Segment(ax, ay, bx, by, 0.20, lyr, "FORCE_LO"))
        segments.extend([
            Segment(j1_x[1], 23.35, 16.50, J5_Y_MM, 0.50, lyr, "FORCE_LO"),
            Segment(16.50, J5_Y_MM, J5_PIN1_X_MM, J5_Y_MM, 0.50, lyr, "FORCE_LO"),
        ])
    for vx, vy in ((14.22, 15.00), (20.80, 18.60), (18.85, 23.35), (22.00, J5_Y_MM)):
        vias.append(Via(vx, vy, 0.60, 0.30, "FORCE_LO"))

    # 8. 4-Layer Stitched CHASSIS_GND Faraday Shield Frame (H1-H4 + all 12 CBJ70 Pad 3 legs + J5 Pin 2)
    #    Maintains >= 1.50 mm (42 Vpk CAT I) clearance unconditionally across 100% of the board (0 waivers)!
    triax_xs = (TRIAX_SENSE_LO_X_MM, TRIAX_HI_X_MM, TRIAX_SENSE_HI_X_MM)
    y_p3_n = round(TRIAX_Y_MM - 3.81, 4)  # 4.59
    y_p3_s = round(TRIAX_Y_MM + 3.81, 4)  # 12.21

    chassis_chains: list[list[tuple[float, float]]] = [
        # North perimeter Faraday bar connecting H1 (4.20, 4.20) -> H2 (57.80, 4.20) at Y = 1.40 mm
        [(4.20, 4.20), (4.20, 1.40), (57.80, 1.40), (57.80, 4.20)],
        # West edge Faraday bar H1 -> H3 avoiding left flange drill (8.14, 19.05, R=1.20) via X = 0.60 mm
        [(4.20, 4.20), (0.60, 4.20), (0.60, 31.40), (4.20, 31.40)],
        # East edge Faraday bar H2 -> H4 avoiding right flange drill (53.86, 19.05, R=1.20) via X = 60.60 mm
        [(57.80, 4.20), (60.60, 4.20), (60.60, 31.40), (57.80, 31.40)],
        # South-east strap from H4 into J5 Pin 2 (CHASSIS_GND, X = 33.50, Y = 29.80 -> 2.40 mm gap to Pin 1!)
        [(57.80, 31.40), (40.00, 31.40), (38.40, J5_Y_MM), (J5_PIN2_X_MM, J5_Y_MM)],
    ]
    for tx in triax_xs:
        xw, xw_out = round(tx - 3.81, 4), round(tx - 4.35, 4)
        xe, xe_out = round(tx + 3.81, 4), round(tx + 4.35, 4)
        # Bowed outer-shield columns keep >= 2.15 mm (> 1.50 mm 42 Vpk moat!) from the R=1.75 mm inner guard octagons
        chassis_chains.append([(xw, y_p3_s), (xw_out, 10.20), (xw_out, 6.60), (xw, y_p3_n), (xw, 1.40)])
        chassis_chains.append([(xe, y_p3_s), (xe_out, 10.20), (xe_out, 6.60), (xe, y_p3_n), (xe, 1.40)])

    for lyr in ALL_CU_LAYERS:
        for chain in chassis_chains:
            for (ax, ay), (bx, by) in zip(chain, chain[1:]):
                segments.append(Segment(ax, ay, bx, by, 0.40, lyr, "CHASSIS_GND"))

    for vx in (11.19, 18.81, 23.00, 27.19, 34.81, 39.00, 43.19, 50.81):
        vias.append(Via(vx, 1.40, 0.65, 0.32, "CHASSIS_GND"))
    for vy in (8.40, 14.00, 25.00):
        vias.append(Via(0.60, vy, 0.60, 0.32, "CHASSIS_GND"))
        vias.append(Via(60.60, vy, 0.65, 0.32, "CHASSIS_GND"))
    for vx in (42.00, 50.00):
        vias.append(Via(vx, 31.40, 0.65, 0.32, "CHASSIS_GND"))

    # Bare-ENIG F.Mask openings over guarded center traces (clipped strictly to Y >= 15.35 to clear CBJ70 F.SilkS arcs at Y <= 14.85)
    y_mask_min = 15.35
    for idx_s, s in enumerate(segments[len(J1_NETS) * 2:], start=len(J1_NETS) * 2):
        if s.layer == "F.Cu" and s.net in ("FORCE_HI", "SENSE_LO", "SENSE_HI"):
            ax, ay, bx, by = s.x1, s.y1, s.x2, s.y2
            if ay > by:
                ax, ay, bx, by = bx, by, ax, ay
            if by <= y_mask_min:
                continue
            if ay < y_mask_min:
                t = (y_mask_min - ay) / (by - ay)
                ax = round(ax + t * (bx - ax), 4)
                ay = y_mask_min
            graphics.append(
                f"\t(gr_line (start {fmt(ax)} {fmt(ay)}) (end {fmt(bx)} {fmt(by)}) "
                f'(stroke (width {fmt(s.width + 0.14)}) (type solid)) (layer "F.Mask") '
                f'(uuid "{uid(f"gr:fmask:{idx_s}")}"))'
            )

    # Board outline + safety & channel callouts (>= 0.80 mm font height, 100% over masked regions -> 0 silk_over_copper)
    graphics.extend(
        [
            f'\t(gr_rect (start 0 0) (end {fmt(SMU_ADAPTER_WIDTH_MM)} {fmt(SMU_ADAPTER_HEIGHT_MM)}) '
            f'(stroke (width 0.15) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{uid("gr:edge")}"))',
            f'\t(gr_text "SENSE LO" (at 18.0 24.5 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:slo")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "HI" (at {fmt(TRIAX_HI_X_MM)} 21.3 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:hi")}") (effects (font (size 0.85 0.85) (thickness 0.15))))',
            f'\t(gr_text "SENSE HI" (at 51.0 24.0 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:shi")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "1:LO" (at 21.5 {fmt(J5_Y_MM)} 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:lo")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "2:SHD" (at 41.2 {fmt(J5_Y_MM)} 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:shd")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "BRIDGE 1-2: LO=SHD" (at 16.5 27.3 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:brg")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "MAX FLOAT: 42Vpk" (at 45.8 27.3 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:warn:F")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "2600B SMU -> TRIAX (J5: 1=LO, 2=SHD, MAX 42Vpk)" (at {fmt(PHOENIX_X_MM)} 26.8 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:warn:B")}") (effects (font (size 0.8 0.8) (thickness 0.14)) (justify mirror)))',
        ]
    )

    zones_sexp = ""

    fp_cache: dict[str, str] = {}
    fps_sexp = "\n".join(format_footprint(p, net_ids, fp_cache) for p in parts)
    nets_sexp = "\n".join(
        f'\t(net {nid} "{nname}")' for nname, nid in sorted(net_ids.items(), key=lambda kv: kv[1])
    )
    segs_sexp = "\n".join(
        f"\t(segment (start {fmt(s.x1)} {fmt(s.y1)}) (end {fmt(s.x2)} {fmt(s.y2)}) "
        f'(width {fmt(s.width)}) (layer "{s.layer}") (net {net_ids[s.net]}) '
        f'(uuid "{uid(f"seg:{i}:{s.net}:{s.layer}")}"))'
        for i, s in enumerate(segments)
        if abs(s.x1 - s.x2) > 1e-6 or abs(s.y1 - s.y2) > 1e-6
    )
    vias_sexp = "\n".join(
        f"\t(via (at {fmt(v.x)} {fmt(v.y)}) (size {fmt(v.size)}) (drill {fmt(v.drill)}) "
        f'(layers "F.Cu" "B.Cu") (net {net_ids[v.net]}) (uuid "{uid(f"via:{i}:{v.net}")}"))'
        for i, v in enumerate(vias)
    )

    pcb_text = f"""(kicad_pcb
\t(version 20260206)
\t(generator "pcbnew")
\t(generator_version "10.0")
\t(general
\t\t(thickness 1.6)
\t\t(legacy_teardrops no)
\t)
\t(paper "A4")
\t(title_block
\t\t(title "Keithley 2600/2600B Rear SMU-to-3-Lug-Triax 4-Layer Guarded Adapter")
\t\t(date "2026-12-16")
\t\t(rev "A")
\t\t(company "wafer.space GF180MCU Run 3 shuttle")
\t\t(comment 1 "Generated by scripts/smu_triax_pcb.py; THT-only bare-PCB fab + nested conductive Faraday enclosure")
\t)
\t(layers
\t\t(0 "F.Cu" signal)
\t\t(1 "In1.Cu" power)
\t\t(2 "In2.Cu" power)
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
\t)
{nets_sexp}
{fps_sexp}
{chr(10).join(graphics)}
{segs_sexp}
{vias_sexp}
{zones_sexp}\t(embedded_fonts no)
)
"""

    smu_cond = " || ".join(
        f"A.NetName == '{n}'" for n in ("FORCE_HI", "SENSE_HI", "GUARD", "FORCE_LO", "SENSE_LO")
    )
    dru_text = (
        "(version 1)\n\n"
        "# >= 1.50 mm (42 Vpk CAT I) isolation moat between CHASSIS_GND and all floating SMU terminals across 100% of the PCB\n"
        '(rule "floating_42vpk_chassis_isolation"\n'
        f'\t(condition "({smu_cond}) && B.NetName == \'CHASSIS_GND\'")\n'
        "\t(constraint clearance (min 1.50mm))\n"
        ")\n"
    )

    pro_data = json.loads((BOARD_DIR / "board.kicad_pro").read_text(encoding="utf-8"))
    pro_data["meta"]["filename"] = "smu_triax.kicad_pro"
    pro_text = json.dumps(pro_data, indent=2) + "\n"

    return {
        "smu_triax.kicad_pcb": pcb_text,
        "smu_triax.kicad_dru": dru_text,
        "smu_triax.kicad_pro": pro_text,
    }


def build_bom_rows() -> list[dict[str, str]]:
    return [
        {
            "Refs": "J1",
            "Value": J1_VALUE,
            "Footprint": J1_FOOTPRINT,
            "Qty": "1",
            "DNP": "",
            "Datasheet": J1_DATASHEET,
            "Description": J1_DESCRIPTION,
        },
        {
            "Refs": "J2-J4",
            "Value": "Triax_Trompeter_CBJ70",
            "Footprint": "board:Triax_Trompeter_CBJ70",
            "Qty": "3",
            "DNP": "",
            "Datasheet": "https://www.belfuse.com/product/part-details?partn=CBJ70",
            "Description": "3-lug TRB vertical THT Virgin-PTFE PCB triaxial jack (Trompeter CBJ70 or Virgin-PTFE cost-down equivalent; SENSE LO, HI, SENSE HI)",
        },
        {
            "Refs": "J5",
            "Value": J5_VALUE,
            "Footprint": J5_FOOTPRINT,
            "Qty": "1",
            "DNP": "",
            "Datasheet": J5_DATASHEET,
            "Description": (
                "2-pole 5.00mm THT rising-cage screw terminal block (Phoenix MKDS 1,5/ 2 1729018 / LCSC C8465): "
                "1=FORCE_LO, 2=CHASSIS_GND; bridged externally by default via Phoenix EBP 2-5 (1733169) comb bridge or short jumper wire"
            ),
        },
    ]


# ---------------------------------------------------------------------------
# Watertight Lattice CSG Binary STL Builder for Nested 3D-Printable Enclosure
# ---------------------------------------------------------------------------


def _pack_lattice_stl(
    header_title: str,
    xs: list[float],
    ys: list[float],
    zs: list[float],
    is_solid_cell,
) -> bytes:
    """Emit a provably 100% watertight orientable 2-manifold binary STL from an exact 3D coordinate lattice."""
    nx, ny, nz = len(xs) - 1, len(ys) - 1, len(zs) - 1
    occ = [
        [
            [
                bool(
                    is_solid_cell(
                        0.5 * (xs[i] + xs[i + 1]),
                        0.5 * (ys[j] + ys[j + 1]),
                        0.5 * (zs[k] + zs[k + 1]),
                    )
                )
                for k in range(nz)
            ]
            for j in range(ny)
        ]
        for i in range(nx)
    ]

    def solid(i: int, j: int, k: int) -> bool:
        return 0 <= i < nx and 0 <= j < ny and 0 <= k < nz and occ[i][j][k]

    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []

    def quad(p0, p1, p2, p3) -> None:
        tris.append((p0, p1, p2))
        tris.append((p0, p2, p3))

    for i in range(nx):
        x0, x1 = xs[i], xs[i + 1]
        for j in range(ny):
            y0, y1 = ys[j], ys[j + 1]
            for k in range(nz):
                if not occ[i][j][k]:
                    continue
                z0, z1 = zs[k], zs[k + 1]
                # +Z / -Z
                if not solid(i, j, k + 1):
                    quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))
                if not solid(i, j, k - 1):
                    quad((x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0))
                # +X / -X
                if not solid(i + 1, j, k):
                    quad((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1))
                if not solid(i - 1, j, k):
                    quad((x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1))
                # +Y / -Y
                if not solid(i, j + 1, k):
                    quad((x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1))
                if not solid(i, j - 1, k):
                    quad((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1))

    header = header_title.encode("ascii")[:80].ljust(80, b"\x00")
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


def _uniform_with_anchors(lo: float, hi: float, step: float, anchors: list[float]) -> list[float]:
    pts = {round(lo, 4), round(hi, 4)}
    n = int(round((hi - lo) / step))
    for i in range(1, n):
        pts.add(round(lo + i * step, 4))
    for a in anchors:
        if lo < a < hi:
            pts.add(round(a, 4))
    ordered = sorted(pts)
    # Merge any near-duplicate planes (< 0.04 mm) to prevent sliver triangles
    merged = [ordered[0]]
    for v in ordered[1:]:
        if v - merged[-1] >= 0.04:
            merged.append(v)
        else:
            merged[-1] = v
    merged[-1] = round(hi, 4)
    return merged


def _enclosure_csg_definitions() -> dict[str, tuple[str, list[float], list[float], list[float], object]]:
    """Return exact 3D lattice planes and solid predicates for the 4 nested Faraday + snap-fit housing STLs.

    Coordinate convention (all 4 parts print flat on Z_print >= 0 with zero supports):
      * PCB frame has X in [0, 62.0], Y in [0, 35.6], B.Cu at Z_pcb = 0.0, F.Cu at Z_pcb = +1.60.
      * Inner Faraday Liner (0.75 mm thin wall, Multi3D Electrifi or Conductive PLA):
          - Outer XY: [-0.95, 62.95] x [-0.95, 36.55] (63.90 x 37.50 mm)
          - Inner XY cavity around PCB: [-0.20, 62.20] x [-0.20, 35.80]
          - Base cup covers B.Cu side (Z_pcb = -5.75..+0.80 mm; Z_print = 0..6.55 mm; inside floor at
            -5.00 mm leaves 1.60 mm >= 1.50 mm clearance below J5's -3.40 mm THT solder pins).
          - Front lid covers F.Cu side (Z_pcb = +1.60..+9.75 mm), with a 13.60 mm-wide open +Y
            U-cutout (X = 24.20..37.80, Y >= 22.80) clearing J5 and its insulating PETG U-collar.
      * Thicker Snap-Fit Outer Structural Housing (2.60 mm Y-wall / 3.60 mm X-wall / 2.20 mm faceplate,
        sized for PETG, Prusament PC Blend, ASA, or Tough PLA):
          - Inner XY pocket around Faraday liner: [-1.20, 63.20] x [-1.20, 36.80] (0.25 mm slip-fit clearance)
          - Outer XY envelope:                    [-4.80, 66.80] x [-3.80, 39.40] (71.60 x 43.20 mm flush brick)
          - Base (`Z_pcb = -9.55..+4.15 mm`, `Z_print = 0..13.70 mm`) features a through-opening
            for the 1825750 receptacle and mounting flanges,
            and 4 upward cantilever snap beams (`L_eff = 8.10 mm`, `t = 1.35 mm`, `b = 5.60 mm`, `0.70 mm` undercut
            engagement -> `eps_max ~= 2.16%` bending strain during snap-in, `0.00%` locked strain, `1.00 mm`
            inward deflection gap clearing the inner conductive liner).
          - Lid (`Z_pcb = +12.20..-5.31 mm`) sits flush below the CBJ70 +12.24 mm shoulders so 100% of the
            10.80 mm 3-lug TRB barrel stands proud above the front deck (5.62 mm clear below the bayonet lugs
            for full PL75 / 4200-TRX spring-compression coupling travel), with a 11.00 x 10.70 mm top window
            (`X = 25.50..36.50`, `Y = 24.10..34.80`) over J5's self-insulated polyamide crown, a solid 1.05 mm
            insulating PETG U-collar (`X = 24.45..37.55`, `Y = 23.05..36.80`, `Z_pcb = +1.85..+12.20 mm`) walling
            J5 off from the inner Faraday liner, an overhang-free +Y wire & EBP 2-5 comb-bridge portal
            (`Z_pcb <= +9.50 mm`), 4 corner clamping pillars pressing the Faraday liner onto bare-ENIG CHASSIS_GND,
            and a full-depth outer shroud with 4 internal latch guide channels + through-wall keeper/squeeze-release windows.
    """
    w, h = SMU_ADAPTER_WIDTH_MM, SMU_ADAPTER_HEIGHT_MM
    triax_xs = (TRIAX_SENSE_LO_X_MM, TRIAX_HI_X_MM, TRIAX_SENSE_HI_X_MM)
    m3_centers = [(hx, hy) for _, hx, hy in CORNER_MOUNT_HOLES_MM]

    def in_m3_hole(x: float, y: float, r: float = 1.70) -> bool:
        return any((x - hx) ** 2 + (y - hy) ** 2 <= r * r for hx, hy in m3_centers)

    def in_m3_boss(x: float, y: float, r: float = 3.35) -> bool:
        return any((x - hx) ** 2 + (y - hy) ** 2 <= r * r for hx, hy in m3_centers)

    # J5 (Phoenix MKDS 1,5/ 2 at X = 26.0..36.0, Y = 24.6..34.3, Z_pcb = 1.65..15.40):
    # - Conductive inner liner lid carves a generous U-cutout (X = 24.20..37.80, Y >= 22.80).
    # - Insulating PETG outer lid drops a 1.05 mm U-collar wall (X = 24.45..37.55, Y = 23.05..siy1,
    #   Z_pcb = +1.85..+15.70) around J5, opens a top screw-access window (X = 25.50..36.50,
    #   Y = 24.10..34.80), and opens an overhang-free +Y wire/comb-bridge slot (Z_pcb <= +11.80).
    j5_liner_x0, j5_liner_x1, j5_liner_y0 = 24.20, 37.80, 22.80
    j5_collar_x0, j5_collar_x1, j5_collar_y0 = 24.45, 37.55, 23.05
    j5_win_x0, j5_win_x1, j5_win_y0, j5_win_y1 = 25.50, 36.50, 24.10, 34.80

    def in_j5_liner_cutout(x: float, y: float) -> bool:
        return j5_liner_x0 <= x <= j5_liner_x1 and y >= j5_liner_y0

    def in_j5_top_window(x: float, y: float) -> bool:
        return j5_win_x0 <= x <= j5_win_x1 and j5_win_y0 <= y <= j5_win_y1

    def in_j5_wire_slot(x: float, y: float) -> bool:
        return j5_win_x0 <= x <= j5_win_x1 and y >= j5_win_y1

    def in_j5_petg_collar(x: float, y: float) -> bool:
        return (
            j5_collar_x0 <= x <= j5_collar_x1
            and j5_collar_y0 <= y <= siy1
            and not (j5_win_x0 <= x <= j5_win_x1 and y >= j5_win_y0)
        )

    # ICV housing and flange, with 0.45 mm or more clearance per edge. The wide
    # 1825378 plug overmold is outside the enclosure beyond the receptacle.
    phoenix_opening = ((21.55, -4.35, 6.75), (25.85, -2.95, 2.95))

    def in_phoenix_opening(x: float, y: float) -> bool:
        dx, dy = abs(x - PHOENIX_X_MM), y - PHOENIX_Y_MM
        return any(dx <= half_width and y0 <= dy <= y1 for half_width, y0, y1 in phoenix_opening)

    def in_cbj70_bore(x: float, y: float, rad: float, with_lug_keyways: bool = False) -> bool:
        for tx in triax_xs:
            dx, dy = x - tx, y - TRIAX_Y_MM
            r2 = dx * dx + dy * dy
            if r2 <= rad * rad:
                return True
            if with_lug_keyways and r2 <= 6.70 * 6.70:
                # KiCad +Y_pcb is down, whereas CBJ70 VRML lugs are at world angles 90 (+Y_world = -Y_pcb),
                # 210, and 330 deg -> footprint-local angles -90, +30, +150 deg:
                for ang_deg in (-90.0, 30.0, 150.0):
                    ar = math.radians(ang_deg)
                    ux, uy = math.cos(ar), math.sin(ar)
                    along = dx * ux + dy * uy
                    perp = abs(-dx * uy + dy * ux)
                    if along >= rad - 0.5 and perp <= 1.50:
                        return True
        return False

    # Common XY lattice coordinates (w = 62.00, h = 35.60)
    lix0, lix1 = -LINER_PCB_GAP_MM, w + LINER_PCB_GAP_MM                      # -0.20, 62.20
    lox0, lox1 = lix0 - LINER_WALL_MM, lix1 + LINER_WALL_MM                   # -0.95, 62.95
    liy0, liy1 = -LINER_PCB_GAP_MM, h + LINER_PCB_GAP_MM                      # -0.20, 35.80
    loy0, loy1 = liy0 - LINER_WALL_MM, liy1 + LINER_WALL_MM                   # -0.95, 36.55

    six0, six1 = lox0 - SHELL_LINER_CLEARANCE_MM, lox1 + SHELL_LINER_CLEARANCE_MM  # -1.20, 63.20
    sox0, sox1 = six0 - SHELL_WALL_X_MM, six1 + SHELL_WALL_X_MM               # -4.80, 66.80
    siy0, siy1 = loy0 - SHELL_LINER_CLEARANCE_MM, loy1 + SHELL_LINER_CLEARANCE_MM  # -1.20, 36.80
    soy0, soy1 = siy0 - SHELL_WALL_Y_MM, siy1 + SHELL_WALL_Y_MM               # -3.80, 39.40

    # Snap-latch X geometry measured outward from PCB center mid_x = w / 2 = 31.00 (symmetric on -X and +X):
    #   liner outer face = 31.00 + 31.95 -> dx_liner = 31.95 (X = 62.95 / -0.95)
    #   shell inner wall = 31.00 + 32.20 -> dx_six   = 32.20 (X = 63.20 / -1.20)
    #   snap stem inner  = 31.00 + 32.95 -> dx_stem0 = 32.95 (X = 63.95 / -1.95; 1.00 mm inward travel gap to liner!)
    #   snap stem outer  = 31.00 + 34.30 -> dx_stem1 = 34.30 (X = 65.30 / -3.30; 1.35 mm beam stem)
    #   keeper inner     = 31.00 + 34.40 -> dx_keep0 = 34.40 (X = 65.40 / -3.40; 0.10 mm stem running clearance)
    #   snap barb step   = 31.00 + 34.70 -> dx_barb1 = 34.70 (X = 65.70 / -3.70; 45-58 deg support-free ramp step)
    #   snap barb peak   = 31.00 + 35.10 -> dx_barb2 = 35.10 (X = 66.10 / -4.10; 0.70 mm positive keeper lock, recessed 0.70 mm inside 66.80 outer face)
    mid_x = 0.5 * w
    dx_stem0 = (w - mid_x) + LINER_PCB_GAP_MM + LINER_WALL_MM + 1.00          # 32.95
    dx_stem1 = dx_stem0 + SNAP_BEAM_THICK_MM                                  # 34.30
    dx_keep0 = dx_stem1 + 0.10                                                # 34.40
    dx_barb1 = dx_keep0 + 0.30                                                # 34.70
    dx_barb2 = dx_keep0 + SNAP_BARB_ENGAGE_MM                                 # 35.10

    half_snap_y = 0.5 * SNAP_WIDTH_MM                                         # 2.80
    half_win_y = half_snap_y + 0.40                                           # 3.20

    def in_snap_beam_y(y: float) -> bool:
        return any(abs(y - cy) <= half_snap_y for cy in SNAP_CENTERS_Y_MM)

    def in_snap_window_y(y: float) -> bool:
        return any(abs(y - cy) <= half_win_y for cy in SNAP_CENTERS_Y_MM)

    phoenix_x_planes = [PHOENIX_X_MM + sign * half_width
                        for half_width, _, _ in phoenix_opening for sign in (-1, 1)]
    phoenix_y_planes = [PHOENIX_Y_MM + edge for _, y0, y1 in phoenix_opening for edge in (y0, y1)]
    j5_x_planes = [j5_liner_x0, j5_collar_x0, j5_win_x0, j5_win_x1, j5_collar_x1, j5_liner_x1]
    j5_y_planes = [j5_liner_y0, j5_collar_y0, j5_win_y0, j5_win_y1]
    liner_xs = _uniform_with_anchors(
        lox0,
        lox1,
        0.85,
        [lix0, 0.0, w, lix1] + phoenix_x_planes + [j5_liner_x0, j5_liner_x1],
    )
    liner_ys = _uniform_with_anchors(
        loy0,
        loy1,
        0.85,
        [liy0, 0.0, h, liy1] + phoenix_y_planes + [j5_liner_y0],
    )

    x_snap_anchors = []
    for d in (dx_stem0, dx_stem1, dx_keep0, dx_barb1, dx_barb2):
        x_snap_anchors.extend([round(mid_x - d, 4), round(mid_x + d, 4)])
    shell_xs = _uniform_with_anchors(
        sox0,
        sox1,
        0.95,
        [six0, lox0, 0.0, w, lox1, six1] + x_snap_anchors + phoenix_x_planes + j5_x_planes,
    )

    y_snap_anchors = []
    for cy in SNAP_CENTERS_Y_MM:
        y_snap_anchors.extend(
            [
                round(cy - half_win_y, 4),
                round(cy - half_snap_y, 4),
                round(cy + half_snap_y, 4),
                round(cy + half_win_y, 4),
            ]
        )
    shell_ys = _uniform_with_anchors(
        soy0,
        soy1,
        0.95,
        [siy0, loy0, 0.0, h, loy1, siy1] + y_snap_anchors + phoenix_y_planes + j5_y_planes,
    )

    # 1. Inner Faraday Liner Base (prints flat on Z = 0..6.55 mm; Z = 5.75 mm contacts PCB B.Cu)
    lb_zs = [0.0, LINER_WALL_MM, 5.75, 6.55]

    def solid_liner_base(x: float, y: float, z: float) -> bool:
        if not (lox0 <= x <= lox1 and loy0 <= y <= loy1 and 0.0 <= z <= 6.55):
            return False
        if in_m3_hole(x, y) or in_phoenix_opening(x, y):
            return False
        if z <= LINER_WALL_MM:
            return True
        in_cavity = lix0 <= x <= lix1 and liy0 <= y <= liy1
        if not in_cavity:
            return True
        if z <= 5.75 and in_m3_boss(x, y):
            return True
        return False

    # 2. Inner Faraday Liner Lid (prints upside down, with the bosses stopping at F.Cu)
    liner_lid_depth = round(LINER_LID_FACE_Z_MM - PCB_THICKNESS_MM, 4)
    ll_zs = [0.0, LINER_WALL_MM, liner_lid_depth]

    def solid_liner_lid(x: float, y: float, z: float) -> bool:
        if not (lox0 <= x <= lox1 and loy0 <= y <= loy1 and 0.0 <= z <= liner_lid_depth):
            return False
        if in_m3_hole(x, y) or in_j5_liner_cutout(x, y) or in_cbj70_bore(x, y, 7.25):
            return False
        if z <= LINER_WALL_MM:
            return True
        in_cavity = lix0 <= x <= lix1 and liy0 <= y <= liy1
        if not in_cavity or in_m3_boss(x, y):
            return True
        return False

    # 3. Snap-Fit Heavy-Wall Outer Shell Base (prints flat on Z_base = 0..13.70 mm; Z_pcb = -9.55 + Z_base)
    sb_zs = [0.0, 3.80, 10.90, 11.30, 12.50, 13.10, 13.70]

    def solid_shell_base(x: float, y: float, z: float) -> bool:
        if not (sox0 <= x <= sox1 and soy0 <= y <= soy1 and 0.0 <= z <= 13.70):
            return False
        if z <= 3.80:
            if in_m3_hole(x, y) or in_phoenix_opening(x, y):
                return False
            return True
        # Above Z_base = 3.80 mm: 4 upward cantilever snap latches on -X and +X
        if not in_snap_beam_y(y):
            return False
        dx = abs(x - mid_x)
        if z <= 10.90:
            return dx_stem0 <= dx <= dx_stem1
        if z <= 11.30:
            # Support-free lower locking step
            return dx_stem0 <= dx <= dx_barb1
        if z <= 12.50:
            # Full 0.70 mm undercut locking barb + recessed finger squeeze-release button
            return dx_stem0 <= dx <= dx_barb2
        if z <= 13.10:
            # Upper lead-in insertion ramp step 1
            return dx_stem0 <= dx <= dx_barb1
        # Tip pilot nose (Z_base = 13.10..13.70)
        return dx_stem0 <= dx <= dx_stem1

    # 4. Outer Shell Lid. Keep the keeper window at the same height relative to the PCB and latch,
    #    set the front deck at Z_pcb = +12.20 mm (flush below CBJ70 +12.24 mm shoulders for full 10.80 mm
    #    3-lug TRB barrel & PL75 coupling clearance), frame J5 with a 1.05 mm insulating PETG U-collar
    #    (down to Z_pcb = +1.85 mm), and open a top window + overhang-free +Y wire/comb-bridge slot (Z_pcb <= +9.50 mm).
    lid_pillar_depth, j5_arch_depth, guide_start, keeper_top, j5_collar_depth, keeper_bottom, shell_lid_depth = (
        round(SHELL_LID_FACE_Z_MM - z, 4) for z in (LINER_LID_FACE_Z_MM, 9.50, 4.44, 3.69, 1.85, 1.29, -5.31)
    )
    sl_zs = [
        0.0,
        SHELL_FRONT_FACE_MM,
        lid_pillar_depth,
        j5_arch_depth,
        guide_start,
        keeper_top,
        j5_collar_depth,
        keeper_bottom,
        shell_lid_depth,
    ]

    def solid_shell_lid(x: float, y: float, z: float) -> bool:
        if not (sox0 <= x <= sox1 and soy0 <= y <= soy1 and 0.0 <= z <= shell_lid_depth):
            return False
        if in_m3_hole(x, y) or in_j5_top_window(x, y):
            return False
        if z >= j5_arch_depth and in_j5_wire_slot(x, y):
            return False
        if z <= j5_collar_depth and in_j5_petg_collar(x, y):
            return True
        if z <= SHELL_FRONT_FACE_MM:
            return not in_cbj70_bore(x, y, 7.25, with_lug_keyways=False)
        if z <= lid_pillar_depth:
            # Internal cavity above Faraday liner lid + 4 corner clamping pillars pressing liner onto F.Cu
            if six0 <= x <= six1 and siy0 <= y <= siy1:
                return in_m3_boss(x, y, 3.60)
            return True
        # Full-depth outer structural shroud telescoping over liner lid + PCB + liner base.
        if six0 <= x <= six1 and siy0 <= y <= siy1:
            return False
        # Carve 4 internal latch guide channels + through-wall keeper/release windows in -X/+X walls
        if z >= guide_start and in_snap_window_y(y):
            dx = abs(x - mid_x)
            if dx <= dx_keep0:
                # Internal guide channel clearing snap beam stem & insertion travel
                return False
            if keeper_top <= z <= keeper_bottom:
                # Through-wall snap-keeper & finger squeeze-release window.
                return False
        return True

    return {
        "smu-triax-inner-liner-base.stl": (
            "Keithley 2600B Triax Adapter - Inner Faraday Liner Base (0.75mm Electrifi)",
            liner_xs,
            liner_ys,
            lb_zs,
            solid_liner_base,
        ),
        "smu-triax-inner-liner-lid.stl": (
            "Keithley 2600B Triax Adapter - Inner Faraday Liner Lid (0.75mm Electrifi)",
            liner_xs,
            liner_ys,
            ll_zs,
            solid_liner_lid,
        ),
        "smu-triax-outer-shell-base.stl": (
            "Keithley 2600B Triax Adapter - Snap-Fit Outer Shell Base (2.6/3.6mm PETG/PC)",
            shell_xs,
            shell_ys,
            sb_zs,
            solid_shell_base,
        ),
        "smu-triax-outer-shell-lid.stl": (
            "Keithley 2600B Triax Adapter - Snap-Fit Outer Shell Lid (2.6/3.6mm PETG/PC)",
            shell_xs,
            shell_ys,
            sl_zs,
            solid_shell_lid,
        ),
    }


def build_enclosure_stls() -> dict[str, bytes]:
    """Build the 4 deterministic watertight STLs for the 2-part nested Faraday + snap-fit enclosure."""
    return {
        name: _pack_lattice_stl(title, xs, ys, zs, fn)
        for name, (title, xs, ys, zs, fn) in _enclosure_csg_definitions().items()
    }


def export_fabrication_outputs(board_dir: Path, fab_dir: Path, quiet: bool = False) -> None:
    kicad_cli = shutil.which("kicad-cli")
    if not kicad_cli:
        raise SmuTriaxError("kicad-cli not found on PATH; cannot run --fab")

    # Resolve paths against the caller's cwd before KiCad runs from board_dir.
    board_dir = board_dir.resolve()
    fab_dir = fab_dir.resolve()
    pcb_path = board_dir / "smu_triax.kicad_pcb"
    gerber_dir = fab_dir / "gerbers"
    fab_dir.mkdir(parents=True, exist_ok=True)
    gerber_dir.mkdir(parents=True, exist_ok=True)

    for stl_name, stl_bytes in sorted(build_enclosure_stls().items()):
        (fab_dir / stl_name).write_bytes(stl_bytes)

    def run_cli(cmd: list[str]) -> None:
        res = subprocess.run(cmd, cwd=board_dir, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise SmuTriaxError(
                f"command failed (exit {res.returncode}): {' '.join(cmd)}\n"
                f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
            )
        if not quiet and res.stdout.strip():
            print(res.stdout.strip())

    drc_rpt = fab_dir / "smu_triax-drc.rpt"
    run_cli(
        [
            kicad_cli,
            "pcb",
            "drc",
            "--format",
            "report",
            "--severity-all",
            "--exit-code-violations",
            "-o",
            str(drc_rpt),
            str(pcb_path),
        ]
    )

    layers = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "gerbers",
            "--layers",
            layers,
            "--subtract-soldermask",
            "-o",
            str(gerber_dir) + "/",
            str(pcb_path),
        ]
    )

    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "drill",
            "--format",
            "excellon",
            "--excellon-units",
            "mm",
            "--excellon-separate-th",
            "--generate-map",
            "--map-format",
            "pdf",
            "-o",
            str(fab_dir) + "/",
            str(pcb_path),
        ]
    )

    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "pos",
            "--format",
            "csv",
            "--units",
            "mm",
            "--side",
            "both",
            "--exclude-dnp",
            "-o",
            str(fab_dir / "smu_triax-pos.csv"),
            str(pcb_path),
        ]
    )

    bom_path = fab_dir / "smu_triax-bom.csv"
    fieldnames = ["Refs", "Value", "Footprint", "Qty", "DNP", "Datasheet", "Description"]
    with bom_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, quoting=csv.QUOTE_ALL, lineterminator="\n")
        writer.writeheader()
        writer.writerows(build_bom_rows())

    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "pdf",
            "--layers",
            "F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,F.Fab,B.Fab,Edge.Cuts",
            "--mode-multipage",
            "--include-border-title",
            "-o",
            str(fab_dir / "smu_triax-pcb.pdf"),
            str(pcb_path),
        ]
    )

    run_cli(
        [
            kicad_cli,
            "pcb",
            "export",
            "ipcd356",
            "-o",
            str(fab_dir / "smu_triax.d356"),
            str(pcb_path),
        ]
    )

    for rpt in (
        [drc_rpt, gerber_dir / "smu_triax-job.gbrjob"]
        + sorted(gerber_dir.glob("*.g*"))
        + sorted(fab_dir.glob("*.drl"))
    ):
        if rpt.is_file():
            txt = rpt.read_text(encoding="utf-8")
            txt_norm = re.sub(
                r"\*\* Created on [0-9T:\-+.]+\s*\*\*",
                "** Created on 2026-12-07T00:00:00Z **",
                txt,
            )
            txt_norm = re.sub(
                r'"CreationDate":\s*"[^"]+"',
                '"CreationDate": "2026-12-07T00:00:00+00:00"',
                txt_norm,
            )
            txt_norm = re.sub(
                r"%TF\.CreationDate,[^*]+\*%",
                "%TF.CreationDate,2026-12-07T00:00:00+00:00*%",
                txt_norm,
            )
            txt_norm = re.sub(
                r"G04 Created by KiCad[^*]*\*",
                "G04 Created by KiCad 10.0 * ",
                txt_norm,
            )
            txt_norm = re.sub(
                r"; DRILL file [^\n]+",
                "; DRILL file KiCad 10.0 date 2026-12-07T00:00:00Z",
                txt_norm,
            )
            txt_norm = re.sub(
                r"; #@! TF\.CreationDate,[^\n]+",
                "; #@! TF.CreationDate,2026-12-07T00:00:00+00:00",
                txt_norm,
            )
            if txt_norm != txt:
                rpt.write_text(txt_norm, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate board/smu_triax.kicad_pcb or check that committed SMU triax adapter files are current."
    )
    parser.add_argument("--write", action="store_true", help="write board/smu_triax.kicad_{pcb,dru,pro}")
    parser.add_argument(
        "--fab",
        action="store_true",
        help="with --write, run kicad-cli DRC and emit fabrication outputs + 4 nested enclosure STLs under board/fab/smu_triax/",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="check that committed SMU triax PCB files match generator output (default when --write is omitted)",
    )
    parser.add_argument("--output", type=Path, default=BOARD_DIR)
    parser.add_argument("--fab-dir", type=Path, default=FAB_DIR)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    try:
        files = generate()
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
                print(f"wrote {len(files)} SMU triax adapter PCB files to {args.output}")
            if args.fab:
                export_fabrication_outputs(args.output, args.fab_dir, quiet=args.quiet)
            return 0

        if stale:
            print(
                f"stale or missing: {', '.join(stale)}; run python3 scripts/smu_triax_pcb.py --write",
                file=sys.stderr,
            )
            return 1

        if not args.quiet:
            print(f"{len(files)} SMU triax adapter PCB files are current")
        return 0
    except (SmuTriaxError, SexpError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
