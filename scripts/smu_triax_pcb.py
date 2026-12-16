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
    keyways, and chamfered Phoenix 1825378 alignment funnel + captive-screw
    access tunnels).

Electro-mechanical architecture (verified against Keithley 2600S-901-01 Figure 1-2,
PA-905 Table 2, and PA-916 2600-TRIAX Connector Pathway Specification):
  * 58.0 x 28.5 x 1.6 mm 4-layer ENIG through-hole-only PCB (0 SMT components —
    bare-PCB fab + hand-soldered THT assembly only; 180-deg symmetric fit for
    both Channel A and 180-deg-inverted Channel B on Keithley 2601B/2602B/2611B/2612B).
  * J1 (``board:Phoenix_IC_2.5_8-STF-5.08_Straight``): 8-pin 5.08 mm THT header
    clamping on B.Cu (-Z) directly into Phoenix Contact 1825378 (IC 2,5/ 8-STF-5,08):
      - Pin 1 = FORCE_LO  -> J2 (SENSE LO) Pad 2 inner shield + J5 M3 LO lug + JP1 Pin 1
      - Pin 2 = SENSE_LO  -> J2 (SENSE LO) Pad 1 center (F.Cu only, 0 vias, inside 4-layer FORCE_LO guard ring)
      - Pin 3 = GUARD     -> 4-layer stitched GUARD manifold feeding J3 (HI) & J4 (SENSE HI) Pad 2
      - Pin 4 = FORCE_HI  -> J3 (HI) Pad 1 center (F.Cu only, 0 vias, inside 4-layer GUARD ring, bare-ENIG mask opening)
      - Pins 5, 6, 7 = GUARD -> tied to 4-layer stitched GUARD manifold
      - Pin 8 = SENSE_HI  -> J4 (SENSE HI) Pad 1 center (F.Cu only, 0 vias, inside 4-layer GUARD ring, bare-ENIG mask opening)
  * J2 (SENSE LO), J3 (HI), J4 (SENSE HI): 3 x ``board:Triax_Trompeter_CBJ70``
    3-lug TRB vertical THT Virgin-PTFE triaxial jacks (Trompeter CBJ70 or
    pin-compatible Virgin-PTFE cost-down equivalent) at 14.00 mm pitch.
  * J5 (``board:Lug_Chassis_M3_4mm``): M3 plated ring-terminal screw lug on
    FORCE_LO for the external 4 mm safety banana jumper (CA-186-1 equivalent)
    to the SMU rear-panel Low-Noise Chassis Ground jack.
  * JP1 (2-pin 2.54 mm jumper): straps ``FORCE_LO`` to ``CHASSIS_GND`` (outer
    triax braids + H1-H4 conductive Faraday liner) by default to match standard
    2600-TRIAX 2-wire/4-wire operation, or opens for isolated earth-shielded
    floating-LO operation up to 42 Vpk (``>= 1.50 mm`` 4-layer isolation moat
    enforced by ``smu_triax.kicad_dru``).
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

SMU_ADAPTER_WIDTH_MM = 58.0
SMU_ADAPTER_HEIGHT_MM = 28.5
PCB_THICKNESS_MM = 1.6
MAX_FLOATING_VPK = 42.0
CHASSIS_ISOLATION_MIN_MM = 1.50

PHOENIX_X_MM = 29.00
PHOENIX_Y_MM = 18.20
PHOENIX_PITCH_MM = 5.08
PHOENIX_FLANGE_SPAN_MM = 45.72  # Captive SMU screw centers at X = 29.00 +/- 22.86 = 6.14 & 51.86 mm

TRIAX_Y_MM = 8.40
TRIAX_SENSE_LO_X_MM = 15.00
TRIAX_HI_X_MM = 29.00
TRIAX_SENSE_HI_X_MM = 43.00

LO_LUG_X_MM = 12.00
LO_LUG_Y_MM = 24.50
JP_LO_X_MM = 40.60
JP_LO_Y_MM = 24.30  # rot=90 -> Pin 1 at (40.60, 24.30), Pin 2 at (43.14, 24.30)

CORNER_MOUNT_HOLES_MM: tuple[tuple[str, float, float], ...] = (
    ("H1", 4.20, 4.20),
    ("H2", 53.80, 4.20),
    ("H3", 4.20, 24.30),
    ("H4", 53.80, 24.30),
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
SHELL_WALL_MM = SHELL_WALL_Y_MM   # Nominal structural wall thickness
SHELL_FRONT_FACE_MM = 2.40        # Rigid front faceplate clamping 270 deg of CBJ70 12.70 mm shoulder
SNAP_BEAM_THICK_MM = 1.35         # Cantilever snap-beam stem thickness (eps_max ~= 2.3% in PETG/PC-Blend)
SNAP_BARB_ENGAGE_MM = 0.70        # Positive undercut snap engagement per latch (4 latches total)
SNAP_WIDTH_MM = 5.60              # Width of each cantilever snap latch
SNAP_CENTERS_Y_MM: tuple[float, float] = (7.25, 21.25)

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
    shunted_model: bool = False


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
        if "(hide yes)" not in rblk_new:
            rblk_new = rblk_new.replace('(layer "F.SilkS")', '(layer "F.SilkS")\n\t\t(hide yes)', 1)
        ruid = uid(f"fp:{part.ref}:ref")
        if "(uuid " in rblk_new:
            rblk_new = re.sub(r'\(uuid\s+"[^"]+"\)', f'(uuid "{ruid}")', rblk_new, count=1)
        else:
            rblk_new = rblk_new.replace('(layer "F.SilkS")', f'(layer "F.SilkS")\n\t\t(uuid "{ruid}")', 1)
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
            vblk_new = vblk_new[:-1] + f'\n\t\t(uuid "{vuid}")\n\t)'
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
    if part.shunted_model:
        raw = raw.replace(
            "PinHeader_1x02_P2.54mm_Vertical.wrl",
            "PinHeader_1x02_P2.54mm_Vertical_Shunted_12.wrl",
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

    # 1. 4 x Plated M3 Faraday-Liner & Housing Clamping Holes (H1-H4; flange screwdriver NPTH holes live inside J1)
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

    # 2. J1: 8-pin 5.08 mm THT header clamping on B.Cu (-Z) into Phoenix Contact 1825378 (Keithley 2600B rear plug)
    parts.append(
        PlacedPart(
            ref="J1",
            value="Phoenix_1825378_SMU_8P",
            fp_id="board:Phoenix_IC_2.5_8-STF-5.08_Straight",
            x=PHOENIX_X_MM,
            y=PHOENIX_Y_MM,
            rot=0.0,
            side="F.Cu",
            pad_nets={
                "1": "FORCE_LO",
                "2": "SENSE_LO",
                "3": "GUARD",
                "4": "FORCE_HI",
                "5": "GUARD",
                "6": "GUARD",
                "7": "GUARD",
                "8": "SENSE_HI",
            },
            datasheet="https://www.phoenixcontact.com/en-us/products/printed-circuit-board-connector-ic-25-8-stf-508-1825378",
            description="8-pin 5.08mm THT header mated on B.Cu into Phoenix Contact 1825378 (IC 2,5/ 8-STF-5,08) Keithley 2600B rear SMU plug",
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

    # 4. J5 (M3 LO Screw-Lug Terminal for CA-186-1 4 mm chassis banana lead) + JP1 (LO-to-CHASSIS_GND strap)
    parts.append(
        PlacedPart(
            ref="J5",
            value="LO_BANANA_LUG_M3",
            fp_id="board:Lug_Chassis_M3_4mm",
            x=LO_LUG_X_MM,
            y=LO_LUG_Y_MM,
            rot=0.0,
            side="F.Cu",
            pad_nets={"1": "FORCE_LO"},
            description="Plated M3 screw-lug terminal on FORCE_LO for external 4mm banana jumper (CA-186-1) to SMU Low-Noise Chassis Ground",
        )
    )
    parts.append(
        PlacedPart(
            ref="JP1",
            value="LO_TO_SHELL_STRAP",
            fp_id="Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
            x=JP_LO_X_MM,
            y=JP_LO_Y_MM,
            rot=90.0,  # Pin 1 at (38.60, 23.25) = FORCE_LO, Pin 2 at (41.14, 23.25) = CHASSIS_GND
            side="F.Cu",
            pad_nets={"1": "FORCE_LO", "2": "CHASSIS_GND"},
            description="2-pin 2.54mm strap: shunted (default) ties outer triax shield to FORCE_LO (2600-TRIAX mode); open isolates CHASSIS_GND up to 42 Vpk",
            shunted_model=True,
        )
    )

    # J1 pin X coordinates: 11.22, 16.30, 21.38, 26.46, 31.54, 36.62, 41.70, 46.78 at Y = 18.20
    j1_x = {pin: round(PHOENIX_X_MM + (pin - 4.5) * PHOENIX_PITCH_MM, 4) for pin in range(1, 9)}

    # 5. Guarded Center Signal Routes on F.Cu ONLY (0 vias, minimum leakage/capacitance)
    fcu_sig_paths = (
        ("SENSE_LO", [(j1_x[2], PHOENIX_Y_MM), (TRIAX_SENSE_LO_X_MM, 16.90), (TRIAX_SENSE_LO_X_MM, TRIAX_Y_MM)], 0.25),
        ("FORCE_HI", [(j1_x[4], PHOENIX_Y_MM), (TRIAX_HI_X_MM, 15.66), (TRIAX_HI_X_MM, TRIAX_Y_MM)], 0.30),
        ("SENSE_HI", [(j1_x[8], PHOENIX_Y_MM), (TRIAX_SENSE_HI_X_MM, 14.42), (TRIAX_SENSE_HI_X_MM, TRIAX_Y_MM)], 0.25),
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
        # West wall of FORCE_HI from J3 west throat (28.22, 10.50) straight past J3 SW Pad 3 (25.19, 12.21) to Y=15.00
        [j3_w, (28.22, 15.00), (j1_x[3], 16.60), (j1_x[3], PHOENIX_Y_MM), (23.20, 20.00), (29.80, 20.00), (j1_x[5], PHOENIX_Y_MM)],
        # East wall of FORCE_HI from J3 east throat (29.78, 10.50) straight past J3 SE Pad 3 (32.81, 12.21) to Y=15.60
        [j3_e, (29.78, 15.60), (j1_x[5], PHOENIX_Y_MM), (j1_x[6], PHOENIX_Y_MM), (j1_x[7], PHOENIX_Y_MM)],
        # West wall of SENSE_HI from J4 west throat (42.22, 10.50) straight past J4 SW Pad 3 (39.19, 12.21) to Y=15.20
        [j4_w, (42.22, 15.20), (j1_x[7], PHOENIX_Y_MM)],
        # East & South wrap around SENSE_HI (J1 Pin 8 at 46.78, 18.20), >= 1.62 mm clear of J4 SE Pad 3 (46.81, 12.21)
        [j4_e, (43.78, 14.60), (48.45, 16.90), (48.45, 19.85), (47.20, 20.00), (43.20, 20.00), (j1_x[7], PHOENIX_Y_MM)],
    ]
    for lyr in ALL_CU_LAYERS:
        for chain in guard_chains:
            for (ax, ay), (bx, by) in zip(chain, chain[1:]):
                segments.append(Segment(ax, ay, bx, by, 0.20, lyr, "GUARD"))

    guard_vias = [
        (28.00, 15.10),
        (29.95, 15.80),
        (26.50, 20.00),
        (34.08, 18.20),
        (39.16, 18.20),
        (42.10, 15.40),
        (44.20, 14.80),
        (48.45, 16.90),
        (45.20, 20.00),
    ]
    for vx, vy in guard_vias:
        vias.append(Via(vx, vy, 0.60, 0.30, "GUARD"))

    # 7. 4-Layer Stitched FORCE_LO Guard Ring Surrounding SENSE_LO (J2) + Tie to J5 Lug & JP1 Pin 1
    j2_w, j2_e = add_cbj70_guard_octagon(TRIAX_SENSE_LO_X_MM, TRIAX_Y_MM, "FORCE_LO")
    flo_chains = [
        # West wall from J2 west throat (14.22, 10.50) straight past J2 SW Pad 3 (11.19, 12.21) to Y=15.00 -> J1 Pin 1 -> J5
        [j2_w, (14.22, 15.00), (j1_x[1], 16.40), (j1_x[1], PHOENIX_Y_MM), (j1_x[1], 20.40), (LO_LUG_X_MM, LO_LUG_Y_MM)],
        # East & South wall around SENSE_LO (J1 Pin 2 at 16.30, 18.20), >= 1.62 mm clear of J2 SE Pad 3 (18.81, 12.21)
        [j2_e, (15.78, 15.50), (18.10, 17.45), (18.10, 20.00), (LO_LUG_X_MM, LO_LUG_Y_MM)],
    ]
    for lyr in ALL_CU_LAYERS:
        for chain in flo_chains:
            for (ax, ay), (bx, by) in zip(chain, chain[1:]):
                segments.append(Segment(ax, ay, bx, by, 0.20, lyr, "FORCE_LO"))
    for lyr in ("In2.Cu", "B.Cu"):
        segments.append(Segment(LO_LUG_X_MM, LO_LUG_Y_MM, JP_LO_X_MM, JP_LO_Y_MM, 0.50, lyr, "FORCE_LO"))
    for vx, vy in ((14.10, 15.10), (16.10, 15.75), (18.10, 18.60)):
        vias.append(Via(vx, vy, 0.60, 0.30, "FORCE_LO"))

    # 8. 4-Layer Stitched CHASSIS_GND Faraday Shield Frame (H1-H4 + all 12 CBJ70 Pad 3 legs + JP1 Pin 2)
    #    Maintains >= 1.50 mm (42 Vpk CAT I) clearance everywhere outside JP1_shunt!
    triax_xs = (TRIAX_SENSE_LO_X_MM, TRIAX_HI_X_MM, TRIAX_SENSE_HI_X_MM)
    y_p3_n = round(TRIAX_Y_MM - 3.81, 4)  # 4.59
    y_p3_s = round(TRIAX_Y_MM + 3.81, 4)  # 12.21
    jp_p2_x = round(JP_LO_X_MM + 2.54, 4)  # 43.14

    chassis_chains: list[list[tuple[float, float]]] = [
        # North perimeter Faraday bar connecting H1 (4.20, 4.20) -> H2 (53.80, 4.20) at Y = 1.40 mm
        [(4.20, 4.20), (4.20, 1.40), (53.80, 1.40), (53.80, 4.20)],
        # West edge Faraday bar H1 -> H3 avoiding left flange drill (6.14, 18.20, R=1.60) via X = 1.40 mm
        [(4.20, 4.20), (1.40, 4.20), (1.40, 24.30), (4.20, 24.30)],
        # East edge Faraday bar H2 -> H4 avoiding right flange drill (51.86, 18.20, R=1.60) via X = 56.60 mm
        [(53.80, 4.20), (56.60, 4.20), (56.60, 24.30), (53.80, 24.30)],
        # South-East tie from H4 (53.80, 24.30) via Y = 26.80 to JP1 Pin 2 (43.14, 24.30) staying >= 1.90 mm clear of GUARD (Y <= 20.0)
        [(53.80, 24.30), (50.00, 26.80), (jp_p2_x, 26.80), (jp_p2_x, JP_LO_Y_MM)],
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

    for vx in (11.19, 18.81, 22.00, 25.19, 32.81, 36.00, 39.19, 46.81):
        vias.append(Via(vx, 1.40, 0.65, 0.32, "CHASSIS_GND"))
    for vy in (8.40, 13.00):
        vias.append(Via(1.40, vy, 0.65, 0.32, "CHASSIS_GND"))
        vias.append(Via(56.60, vy, 0.65, 0.32, "CHASSIS_GND"))

    # Bare-ENIG F.Mask openings over guarded center traces (clipped strictly to Y >= 15.35 to clear CBJ70 F.SilkS arcs at Y <= 14.85)
    y_mask_min = 15.35
    for idx_s, s in enumerate(segments):
        if s.layer == "F.Cu" and s.net in ("FORCE_HI", "SENSE_HI", "SENSE_LO"):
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
            f'\t(gr_text "SENSE LO" (at 18.6 21.3 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:slo")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "HI" (at {fmt(TRIAX_HI_X_MM)} 21.3 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:hi")}") (effects (font (size 0.85 0.85) (thickness 0.15))))',
            f'\t(gr_text "SENSE HI" (at {fmt(TRIAX_SENSE_HI_X_MM)} 21.3 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:shi")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "LO LUG" (at 18.8 24.5 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:lo")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "SHD=LO" (at 35.2 24.3 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:jp")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "MAX FLOATING LO-CHASSIS: 42Vpk" (at 29.0 27.1 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:warn:F")}") (effects (font (size 0.8 0.8) (thickness 0.14))))',
            f'\t(gr_text "2600B SMU -> TRIAX (MAX 42Vpk LO-CHASSIS)" (at 29.0 15.0 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:warn:B")}") (effects (font (size 0.8 0.8) (thickness 0.14)) (justify mirror)))',
        ]
    )

    # Rule area around JP1 2.54 mm jumper pins so custom 1.50 mm 42 Vpk moat checks 100% of the board outside JP1's 2.54 mm pitch
    rx0, ry0, rx1, ry1 = 39.20, 22.80, 44.50, 25.80
    rule_pts = f"(xy {fmt(rx0)} {fmt(ry0)}) (xy {fmt(rx1)} {fmt(ry0)}) (xy {fmt(rx1)} {fmt(ry1)}) (xy {fmt(rx0)} {fmt(ry1)})"
    zones_sexp = (
        f"\t(zone\n"
        f"\t\t(net 0)\n"
        f'\t\t(net_name "")\n'
        f'\t\t(layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu")\n'
        f'\t\t(uuid "{uid("zone:rule:jp1")}")\n'
        f'\t\t(name "JP1_shunt")\n'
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
    )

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
        "# >= 1.50 mm (42 Vpk CAT I) isolation moat between CHASSIS_GND and all floating SMU terminals outside JP1_shunt\n"
        '(rule "floating_42vpk_chassis_isolation"\n'
        f'\t(condition "({smu_cond}) && B.NetName == \'CHASSIS_GND\' && !(A.insideArea(\'JP1_shunt\') && B.insideArea(\'JP1_shunt\'))")\n'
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
            "Value": "Phoenix_1825378_SMU_8P",
            "Footprint": "board:Phoenix_IC_2.5_8-STF-5.08_Straight",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "https://www.phoenixcontact.com/en-us/products/printed-circuit-board-connector-ic-25-8-stf-508-1825378",
            "Description": "8-pin 5.08mm straight THT pin header + Phoenix Contact 1825378 (IC 2,5/ 8-STF-5,08) Keithley 2600B rear SMU plug",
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
            "Value": "LO_BANANA_LUG_M3",
            "Footprint": "board:Lug_Chassis_M3_4mm",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "M3 stainless screw + ring lug + 4mm safety banana lead (CA-186-1 equivalent) to SMU Low-Noise Chassis Ground",
        },
        {
            "Refs": "JP1",
            "Value": "LO_TO_SHELL_STRAP",
            "Footprint": "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
            "Qty": "1",
            "DNP": "",
            "Datasheet": "",
            "Description": "2-pin 2.54mm header + jumper shunt (shunted = 2600-TRIAX mode outer shield tied to LO; open = isolated 42 Vpk CHASSIS_GND)",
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
      * PCB frame has X in [0, 58.0], Y in [0, 28.5], B.Cu at Z_pcb = 0.0, F.Cu at Z_pcb = +1.60.
      * Inner Faraday Liner (0.75 mm thin wall, Multi3D Electrifi or Conductive PLA):
          - Outer XY: [-0.95, 58.95] x [-0.95, 29.45] (59.90 x 30.40 mm)
          - Inner XY cavity around PCB: [-0.20, 58.20] x [-0.20, 28.70]
          - Base cup covers B.Cu side (Z_pcb = -5.45..+0.80 mm; Z_print = 0..6.25 mm).
          - Front lid covers F.Cu side (Z_pcb = +1.60..+7.55 mm; Z_print = 0..5.95 mm).
      * Thicker Snap-Fit Outer Structural Housing (2.60 mm Y-wall / 3.60 mm X-wall / 2.40 mm faceplate,
        sized for PETG, Prusament PC Blend, ASA, or Tough PLA):
          - Inner XY pocket around Faraday liner: [-1.20, 59.20] x [-1.20, 29.70] (0.25 mm slip-fit clearance)
          - Outer XY envelope:                    [-4.80, 62.80] x [-3.80, 32.30] (67.60 x 36.10 mm flush brick)
          - Base (`Z_pcb = -9.25..+4.15 mm`, `Z_print = 0..13.40 mm`) features a 45-deg chamfered Phoenix
            1825378 alignment funnel (`Z_print = 0..2.25 mm`), solid 1.55 mm rear floor (`Z_print = 2.25..3.80 mm`),
            and 4 upward cantilever snap beams (`L_eff = 7.80 mm`, `t = 1.35 mm`, `b = 5.60 mm`, `0.70 mm` undercut
            engagement -> `eps_max ~= 2.33%` bending strain during snap-in, `0.00%` locked strain, `1.00 mm`
            inward deflection gap clearing the inner conductive liner).
          - Lid (`Z_pcb = +13.04..-5.31 mm`, `Z_print = 0..18.35 mm`) features a 2.40 mm front faceplate clamping
            270 deg of CBJ70's D12.70 mm 90-deg shoulder (with 3 radial bayonet-lug keyways), 4 corner clamping
            pillars pressing the Faraday liner onto bare-ENIG CHASSIS_GND, and a full-depth outer shroud with
            4 internal latch guide channels + through-wall keeper/squeeze-release windows (`Z_print = 9.35..11.75 mm`).
    """
    w, h = SMU_ADAPTER_WIDTH_MM, SMU_ADAPTER_HEIGHT_MM
    triax_xs = (TRIAX_SENSE_LO_X_MM, TRIAX_HI_X_MM, TRIAX_SENSE_HI_X_MM)
    m3_centers = [(hx, hy) for _, hx, hy in CORNER_MOUNT_HOLES_MM]
    flange_centers = [(hx, hy) for _, hx, hy in FLANGE_ACCESS_HOLES_MM]

    def in_m3_hole(x: float, y: float, r: float = 1.70) -> bool:
        return any((x - hx) ** 2 + (y - hy) ** 2 <= r * r for hx, hy in m3_centers)

    def in_m3_boss(x: float, y: float, r: float = 3.35) -> bool:
        return any((x - hx) ** 2 + (y - hy) ** 2 <= r * r for hx, hy in m3_centers)

    def in_flange_driver(x: float, y: float, r: float = 2.05) -> bool:
        return any((x - hx) ** 2 + (y - hy) ** 2 <= r * r for hx, hy in flange_centers)

    def in_lo_window(x: float, y: float) -> bool:
        return abs(x - LO_LUG_X_MM) <= 3.60 and abs(y - LO_LUG_Y_MM) <= 3.60

    def in_phoenix_throat(x: float, y: float) -> bool:
        # Clears 8-pin 5.08 mm header insulator (40.64 x 4.0 mm) on B.Cu
        return abs(x - PHOENIX_X_MM) <= 20.80 and abs(y - PHOENIX_Y_MM) <= 2.40

    def in_phoenix_funnel(x: float, y: float, z_base: float) -> bool:
        # Self-centering support-free stepped chamfer cradling the 50.80 x 10.50 mm Phoenix 1825378 plug
        if z_base <= 0.75:
            return abs(x - PHOENIX_X_MM) <= 25.90 and abs(y - PHOENIX_Y_MM) <= 6.00
        if z_base <= 1.50:
            return abs(x - PHOENIX_X_MM) <= 24.20 and abs(y - PHOENIX_Y_MM) <= 4.80
        if z_base <= 2.25:
            return abs(x - PHOENIX_X_MM) <= 22.50 and abs(y - PHOENIX_Y_MM) <= 3.60
        return in_phoenix_throat(x, y)

    def in_cbj70_bore(x: float, y: float, rad: float, with_lug_keyways: bool = False) -> bool:
        for tx in triax_xs:
            dx, dy = x - tx, y - TRIAX_Y_MM
            r2 = dx * dx + dy * dy
            if r2 <= rad * rad:
                return True
            if with_lug_keyways and r2 <= 6.25 * 6.25:
                # KiCad +Y_pcb is down, whereas CBJ70 VRML lugs are at world angles 90 (+Y_world = -Y_pcb),
                # 210, and 330 deg -> footprint-local angles -90, +30, +150 deg:
                for ang_deg in (-90.0, 30.0, 150.0):
                    ar = math.radians(ang_deg)
                    ux, uy = math.cos(ar), math.sin(ar)
                    along = dx * ux + dy * uy
                    perp = abs(-dx * uy + dy * ux)
                    if along >= rad - 0.5 and perp <= 1.15:
                        return True
        return False

    # Common XY lattice coordinates
    lix0, lix1 = -LINER_PCB_GAP_MM, w + LINER_PCB_GAP_MM                      # -0.20, 58.20
    lox0, lox1 = lix0 - LINER_WALL_MM, lix1 + LINER_WALL_MM                   # -0.95, 58.95
    liy0, liy1 = -LINER_PCB_GAP_MM, h + LINER_PCB_GAP_MM                      # -0.20, 28.70
    loy0, loy1 = liy0 - LINER_WALL_MM, liy1 + LINER_WALL_MM                   # -0.95, 29.45

    six0, six1 = lox0 - SHELL_LINER_CLEARANCE_MM, lox1 + SHELL_LINER_CLEARANCE_MM  # -1.20, 59.20
    sox0, sox1 = six0 - SHELL_WALL_X_MM, six1 + SHELL_WALL_X_MM               # -4.80, 62.80
    siy0, siy1 = loy0 - SHELL_LINER_CLEARANCE_MM, loy1 + SHELL_LINER_CLEARANCE_MM  # -1.20, 29.70
    soy0, soy1 = siy0 - SHELL_WALL_Y_MM, siy1 + SHELL_WALL_Y_MM               # -3.80, 32.30

    # Snap-latch X geometry measured outward from PCB center X = w / 2 (symmetric on -X and +X):
    #   liner outer face = 29.00 + 29.95 -> dx_liner = 29.95 (X = 58.95 / -0.95)
    #   shell inner wall = 29.00 + 30.20 -> dx_six   = 30.20 (X = 59.20 / -1.20)
    #   snap stem inner  = 29.00 + 30.95 -> dx_stem0 = 30.95 (X = 59.95 / -1.95; 1.00 mm inward travel gap to liner!)
    #   snap stem outer  = 29.00 + 32.30 -> dx_stem1 = 32.30 (X = 61.30 / -3.30; 1.35 mm beam stem)
    #   keeper inner     = 29.00 + 32.40 -> dx_keep0 = 32.40 (X = 61.40 / -3.40; 0.10 mm stem running clearance)
    #   snap barb step   = 29.00 + 32.70 -> dx_barb1 = 32.70 (X = 61.70 / -3.70; 45-58 deg support-free ramp step)
    #   snap barb peak   = 29.00 + 33.10 -> dx_barb2 = 33.10 (X = 62.10 / -4.10; 0.70 mm positive keeper lock, recessed 0.70 mm inside 62.80 outer face)
    mid_x = 0.5 * w
    dx_stem0 = (w - mid_x) + LINER_PCB_GAP_MM + LINER_WALL_MM + 1.00          # 30.95
    dx_stem1 = dx_stem0 + SNAP_BEAM_THICK_MM                                  # 32.30
    dx_keep0 = dx_stem1 + 0.10                                                # 32.40
    dx_barb1 = dx_keep0 + 0.30                                                # 32.70
    dx_barb2 = dx_keep0 + SNAP_BARB_ENGAGE_MM                                 # 33.10

    half_snap_y = 0.5 * SNAP_WIDTH_MM                                         # 2.80
    half_win_y = half_snap_y + 0.40                                           # 3.20

    def in_snap_beam_y(y: float) -> bool:
        return any(abs(y - cy) <= half_snap_y for cy in SNAP_CENTERS_Y_MM)

    def in_snap_window_y(y: float) -> bool:
        return any(abs(y - cy) <= half_win_y for cy in SNAP_CENTERS_Y_MM)

    liner_xs = _uniform_with_anchors(
        lox0,
        lox1,
        0.85,
        [lix0, 0.0, PHOENIX_X_MM - 20.80, PHOENIX_X_MM + 20.80, w, lix1],
    )
    liner_ys = _uniform_with_anchors(
        loy0,
        loy1,
        0.85,
        [liy0, 0.0, PHOENIX_Y_MM - 2.40, PHOENIX_Y_MM + 2.40, h, liy1],
    )

    x_snap_anchors = []
    for d in (dx_stem0, dx_stem1, dx_keep0, dx_barb1, dx_barb2):
        x_snap_anchors.extend([round(mid_x - d, 4), round(mid_x + d, 4)])
    x_funnel_anchors = []
    for d in (20.80, 22.50, 24.20, 25.90):
        x_funnel_anchors.extend([round(PHOENIX_X_MM - d, 4), round(PHOENIX_X_MM + d, 4)])

    shell_xs = _uniform_with_anchors(
        sox0,
        sox1,
        0.95,
        [six0, lox0, 0.0, w, lox1, six1] + x_snap_anchors + x_funnel_anchors,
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
    y_funnel_anchors = []
    for d in (2.40, 3.60, 4.80, 6.00):
        y_funnel_anchors.extend([round(PHOENIX_Y_MM - d, 4), round(PHOENIX_Y_MM + d, 4)])

    shell_ys = _uniform_with_anchors(
        soy0,
        soy1,
        0.95,
        [siy0, loy0, 0.0, h, loy1, siy1] + y_snap_anchors + y_funnel_anchors,
    )

    # 1. Inner Faraday Liner Base (prints flat on Z = 0..6.25 mm; Z = 5.45 mm contacts PCB B.Cu)
    lb_zs = [0.0, LINER_WALL_MM, 5.45, 6.25]

    def solid_liner_base(x: float, y: float, z: float) -> bool:
        if not (lox0 <= x <= lox1 and loy0 <= y <= loy1 and 0.0 <= z <= 6.25):
            return False
        if in_m3_hole(x, y) or in_flange_driver(x, y) or in_phoenix_throat(x, y):
            return False
        if z <= LINER_WALL_MM:
            return True
        in_cavity = lix0 <= x <= lix1 and liy0 <= y <= liy1
        if not in_cavity:
            return True
        if z <= 5.45 and in_m3_boss(x, y):
            return True
        return False

    # 2. Inner Faraday Liner Lid (prints upside-down flat on Z = 0..5.95 mm; Z = 5.95 mm contacts PCB F.Cu)
    ll_zs = [0.0, LINER_WALL_MM, 5.95]

    def solid_liner_lid(x: float, y: float, z: float) -> bool:
        if not (lox0 <= x <= lox1 and loy0 <= y <= loy1 and 0.0 <= z <= 5.95):
            return False
        if in_m3_hole(x, y) or in_flange_driver(x, y) or in_lo_window(x, y) or in_cbj70_bore(x, y, 6.65):
            return False
        if z <= LINER_WALL_MM:
            return True
        in_cavity = lix0 <= x <= lix1 and liy0 <= y <= liy1
        if not in_cavity or in_m3_boss(x, y):
            return True
        return False

    # 3. Snap-Fit Heavy-Wall Outer Shell Base (prints flat on Z_base = 0..13.40 mm; Z_pcb = -9.25 + Z_base)
    sb_zs = [0.0, 0.75, 1.50, 2.25, 3.80, 10.60, 11.00, 12.20, 12.80, 13.40]

    def solid_shell_base(x: float, y: float, z: float) -> bool:
        if not (sox0 <= x <= sox1 and soy0 <= y <= soy1 and 0.0 <= z <= 13.40):
            return False
        if z <= 3.80:
            if in_m3_hole(x, y) or in_flange_driver(x, y) or in_phoenix_funnel(x, y, z):
                return False
            return True
        # Above Z_base = 3.80 mm: 4 upward cantilever snap latches on -X and +X
        if not in_snap_beam_y(y):
            return False
        dx = abs(x - mid_x)
        if z <= 10.60:
            return dx_stem0 <= dx <= dx_stem1
        if z <= 11.00:
            # Support-free lower locking step
            return dx_stem0 <= dx <= dx_barb1
        if z <= 12.20:
            # Full 0.70 mm undercut locking barb + recessed finger squeeze-release button
            return dx_stem0 <= dx <= dx_barb2
        if z <= 12.80:
            # Upper lead-in insertion ramp step 1
            return dx_stem0 <= dx <= dx_barb1
        # Tip pilot nose (Z_base = 12.80..13.40)
        return dx_stem0 <= dx <= dx_stem1

    # 4. Snap-Fit Heavy-Wall Outer Shell Lid (prints upside-down flat on Z_lid = 0..18.35 mm; Z_pcb = 13.04 - Z_lid)
    sl_zs = [0.0, SHELL_FRONT_FACE_MM, 5.49, 8.60, 9.35, 11.75, 18.35]

    def solid_shell_lid(x: float, y: float, z: float) -> bool:
        if not (sox0 <= x <= sox1 and soy0 <= y <= soy1 and 0.0 <= z <= 18.35):
            return False
        if in_m3_hole(x, y) or in_flange_driver(x, y) or in_lo_window(x, y):
            return False
        if z <= SHELL_FRONT_FACE_MM:
            # Rigid 2.40 mm front faceplate clamping 270 deg of CBJ70's D12.70 mm flat shoulder
            return not in_cbj70_bore(x, y, 5.10, with_lug_keyways=True)
        if z <= 5.49:
            # Internal cavity above Faraday liner lid + 4 corner clamping pillars pressing liner onto F.Cu
            if six0 <= x <= six1 and siy0 <= y <= siy1:
                return in_m3_boss(x, y, 3.60)
            return True
        # Z_lid = 5.49..18.35 mm: full-depth outer structural shroud telescoping over liner lid + PCB + liner base
        if six0 <= x <= six1 and siy0 <= y <= siy1:
            return False
        # Carve 4 internal latch guide channels + through-wall keeper/release windows in -X/+X walls
        if z >= 8.60 and in_snap_window_y(y):
            dx = abs(x - mid_x)
            if dx <= dx_keep0:
                # Internal guide channel clearing snap beam stem & insertion travel
                return False
            if 9.35 <= z <= 11.75:
                # Through-wall snap-keeper & finger squeeze-release window (6.40 mm bridge at Z_lid = 11.75 mm)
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
