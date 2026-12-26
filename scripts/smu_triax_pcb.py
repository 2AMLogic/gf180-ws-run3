#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the Keithley 2600/2600B Rear SMU-to-3-Lug-Triax 4-Layer Adapter PCB.

Emits ``board/smu_triax.kicad_pcb``, ``board/smu_triax.kicad_dru``, and
``board/smu_triax.kicad_pro`` deterministically using the Python standard library
only, and (with ``--fab``) runs ``kicad-cli`` to verify 0-violation DRC and export
Gerbers, Excellon drills, BOM, CPL, IPC-D-356A netlist, and PCB PDF into
``board/fab/smu_triax/``.

Electro-mechanical architecture (verified against Keithley 2600BS-901-01 Rev. F Figure 86,
PA-916 2600-TRIAX Connector Pathway Specification, Phoenix Contact 1758076 / 1786462
dimensioned drawings, and 2602B rear-panel photogrammetry across both channels):
  * 60.0 x 21.5 x 1.6 mm 4-layer ENIG through-hole-only PCB (0 SMT components —
    bare-PCB fab + hand-soldered THT assembly only).
  * One build mates both channels of a dual-channel Keithley 2602B/2612B with the
    rear bumper frame and AC mains cord installed:
      - Channel A (0 deg upright): -Y_pcb (17.30 mm from pins; 17.84 mm to 14.48 mm
        triax plug collar) faces up under the ~20.3..22.4 mm top bezel overhang;
        +Y_pcb (4.20 mm from pins) stops an estimated
        7.3..11.3 mm (photo-derived, +/-1.5 mm) above the IEC mains cord;
        +X_pcb (+24.00 mm from J1 center) clears the right bezel wall; -X_pcb
        (-36.00 mm from J1 center) extends inward over the open center vent grille.
      - Channel B (180 deg rotated in-plane): +Y_pcb (4.20 mm from pins, 0.40 mm
        beyond J1's 3.80 mm flat wall) faces up under Channel B's ~5.6..7.3 mm
        cutout/bezel ceiling; -Y_pcb (17.30 / 17.84 mm) hangs down clear of
        DIGITAL I/O DB-25; +X_pcb (+24.00 mm) clears the left bezel wall; -X_pcb
        (-36.00 mm) extends inward over the open center vent grille.
  * J1: Phoenix Contact 1758076 (MSTBV 2,5/ 8-G-5,08), single-row 8-position
    vertical pin header on B.Cu (-Z) at (36.00, 17.30) plugging into the 2602B
    rear socket, with its 4.80 mm latch-lip wall facing -Y_pcb (toward J2-J4) and
    its 3.80 mm flat wall facing +Y_pcb (0.40 mm inside the Y = 21.50 mm edge,
    providing a mechanical poka-yoke against reversed insertion):
      - Pin 1 = FORCE_LO  -> J2 (SENSE LO) Pad 2 inner shield + J5 Pin 1 (LO screw terminal)
      - Pin 2 = SENSE_LO  -> J2 (SENSE LO) Pad 1 center (F.Cu only, 0 vias, bare-ENIG mask opening)
      - Pin 3 = GUARD     -> 4-layer stitched GUARD manifold feeding J3 (HI) & J4 (SENSE HI) Pad 2
      - Pin 4 = FORCE_HI  -> J3 (HI) Pad 1 center (F.Cu only, 0 vias, bare-ENIG mask opening)
      - Pins 5, 6, 7 = GUARD -> tied to 4-layer stitched GUARD manifold
      - Pin 8 = SENSE_HI  -> J4 (SENSE HI) Pad 1 center (F.Cu only, 0 vias, bare-ENIG mask opening)
  * J2 (SENSE LO), J3 (HI), J4 (SENSE HI): 3 x ``board:Triax_Trompeter_CBJ70``
    3-lug TRB vertical THT Virgin-PTFE triaxial jacks at 16.00 mm pitch centered
    over J1 at X = (20.00, 36.00, 52.00) mm, Y = 6.70 mm.
  * J5 (``TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal``,
    Phoenix Contact ``MKDS 1,5/ 2`` ``1729018`` / LCSC ``C8465``): 2-pole 5.00 mm
    rising-cage screw terminal block on the Pin-1 (LO) inward wing at (5.60, 8.50),
    rot = 270 deg so its wire-entry mouths and ``EBP 2-5`` (``1733169``) comb bridge
    face -X_pcb (inward toward the 2602B's center Low-Noise Chassis Ground banana
    jack on both Channel A and Channel B). ``2.40 mm`` pad-to-pad clearance satisfies
    the ``>= 1.50 mm`` ``42 Vpk`` isolation moat unconditionally across 100% of
    ``smu_triax.kicad_pcb`` with zero DRC rule-area waivers.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kicad_fab_export import KicadCliRunner, export_pcb_fabrication  # noqa: E402
from kicad_footprint import resolve_footprint_path  # noqa: E402
from kicad_sexp import SexpError, block  # noqa: E402

BOARD_DIR = REPO_ROOT / "board"
LIB_DIR = BOARD_DIR / "lib"
FAB_DIR = BOARD_DIR / "fab" / "smu_triax"

SMU_ADAPTER_WIDTH_MM = 60.0
SMU_ADAPTER_HEIGHT_MM = 21.5
PCB_THICKNESS_MM = 1.6
MAX_FLOATING_VPK = 42.0
CHASSIS_ISOLATION_MIN_MM = 1.50

PHOENIX_X_MM = 36.00
PHOENIX_Y_MM = 17.30
PHOENIX_PITCH_MM = 5.08
J1_FOOTPRINT = "board:Phoenix_MSTBV_2.5_8-G-5.08_1758076"
J1_VALUE = "Phoenix_1758076"
J1_DATASHEET = "https://media.digikey.com/pdf/Data%20Sheets/Phoenix%20Contact%20PDFs/1758076.pdf"
J1_DESCRIPTION = (
    "Phoenix Contact 1758076 single-row vertical 8-position pin header, B.Cu (-Y 4.80mm latch wall "
    "toward triax jacks, +Y 3.80mm flat wall toward board edge); mates with the 2602B rear socket"
)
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

TRIAX_Y_MM = 6.70
TRIAX_SENSE_LO_X_MM = 20.00
TRIAX_HI_X_MM = 36.00
TRIAX_SENSE_HI_X_MM = 52.00

J5_FOOTPRINT = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal"
J5_VALUE = "LO_SHD_SCREW_2P"
J5_DATASHEET = "https://www.phoenixcontact.com/en-us/products/printed-circuit-terminal-block-mkds-15-2-1729018"
J5_PITCH_MM = 5.00
J5_X_MM = 5.60
J5_PIN1_Y_MM = 8.50
J5_PIN2_Y_MM = round(J5_PIN1_Y_MM + J5_PITCH_MM, 4)  # 13.50 mm (rot = 270 deg, wire mouths face -X_pcb)
J5_ROT_DEG = 270.0

ALL_CU_LAYERS = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")
UUID_NAMESPACE = uuid.UUID("a94e7c12-3d81-4b55-9e42-2600721a8001")


class SmuTriaxError(Exception):
    """Raised when SMU triax adapter PCB generation fails."""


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


def footprint_path(fp_id: str, lib_dir: Path = LIB_DIR) -> Path:
    try:
        return resolve_footprint_path(fp_id, lib_dir)
    except FileNotFoundError as error:
        raise SmuTriaxError(f"footprint not found: {fp_id}") from error


def format_footprint(part: PlacedPart, net_ids: dict[str, int], cache: dict[str, str]) -> str:
    if part.fp_id not in cache:
        cache[part.fp_id] = footprint_path(part.fp_id).read_text(encoding="utf-8")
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
            rblk_new = rblk_new.replace(silk_layer, f"{silk_layer}\n\t\t(hide yes)", 1)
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

    # 1. J1: single-row vertical pin header on B.Cu (-Y 4.80 mm latch wall toward J2-J4).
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

    # 2. J2 (SENSE LO), J3 (HI), J4 (SENSE HI): 3 x Trompeter CBJ70 3-lug TRB THT PCB triaxial jacks.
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
                description=(
                    f"3-lug TRB vertical THT Virgin-PTFE triaxial jack "
                    f"({lbl}; Centre={sig_net}, Guard={guard_net}, Shell=CHASSIS_GND)"
                ),
            )
        )

    # 3. J5: 2-pole 5.00 mm THT screw terminal block on Pin-1 (LO) inward wing (rot=270, mouths facing -X_pcb).
    parts.append(
        PlacedPart(
            ref="J5",
            value=J5_VALUE,
            fp_id=J5_FOOTPRINT,
            x=J5_X_MM,
            y=J5_PIN1_Y_MM,
            rot=J5_ROT_DEG,
            side="F.Cu",
            pad_nets={"1": "FORCE_LO", "2": "CHASSIS_GND"},
            datasheet=J5_DATASHEET,
            description=(
                "2-pole 5.00mm THT screw terminal block (Phoenix MKDS 1,5/ 2 1729018 / LCSC C8465): "
                "1=FORCE_LO, 2=CHASSIS_GND; wire mouths face -X (LO end) and bridged by default via EBP 2-5 (1733169)"
            ),
            bridged_model=True,
        )
    )

    j1_x = {pin: round(PHOENIX_X_MM + (pin - 4.5) * PHOENIX_PITCH_MM, 4) for pin in range(1, 9)}

    # 4. Guarded Center Signal Routes on F.Cu ONLY (0 vias, minimum leakage/capacitance).
    fcu_sig_paths = (
        ("SENSE_LO", [(j1_x[2], PHOENIX_Y_MM), (TRIAX_SENSE_LO_X_MM, 13.70), (TRIAX_SENSE_LO_X_MM, TRIAX_Y_MM)], 0.25),
        ("FORCE_HI", [(j1_x[4], PHOENIX_Y_MM), (TRIAX_HI_X_MM, 12.80), (TRIAX_HI_X_MM, TRIAX_Y_MM)], 0.30),
        ("SENSE_HI", [(j1_x[8], PHOENIX_Y_MM), (TRIAX_SENSE_HI_X_MM, 13.70), (TRIAX_SENSE_HI_X_MM, TRIAX_Y_MM)], 0.25),
    )
    fcu_sig_start = len(segments)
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

    # 5. 4-Layer Stitched GUARD Manifold Surrounding FORCE_HI (J3) and SENSE_HI (J4).
    j3_w, j3_e = add_cbj70_guard_octagon(TRIAX_HI_X_MM, TRIAX_Y_MM, "GUARD")
    j4_w, j4_e = add_cbj70_guard_octagon(TRIAX_SENSE_HI_X_MM, TRIAX_Y_MM, "GUARD")

    guard_chains = [
        [j3_w, (35.22, 12.30), (32.80, 14.00), (j1_x[3], PHOENIX_Y_MM),
         (29.80, 19.65), (37.20, 19.65), (j1_x[5], PHOENIX_Y_MM)],
        [j3_e, (36.78, 13.60), (j1_x[5], PHOENIX_Y_MM), (j1_x[6], PHOENIX_Y_MM), (j1_x[7], PHOENIX_Y_MM)],
        [j4_w, (51.22, 13.20), (j1_x[7], PHOENIX_Y_MM)],
        [j4_e, (52.78, 13.45), (56.20, 13.45), (56.20, 19.10),
         (54.90, 19.65), (49.90, 19.65), (j1_x[7], PHOENIX_Y_MM)],
    ]
    for lyr in ALL_CU_LAYERS:
        for chain in guard_chains:
            for (ax, ay), (bx, by) in zip(chain, chain[1:]):
                segments.append(Segment(ax, ay, bx, by, 0.20, lyr, "GUARD"))

    for vx, vy in (
        (31.10, 15.20),
        (36.90, 13.90),
        (33.50, 19.65),
        (41.08, PHOENIX_Y_MM),
        (46.16, PHOENIX_Y_MM),
        (51.10, 13.40),
        (56.20, 15.60),
        (52.20, 19.65),
    ):
        vias.append(Via(vx, vy, 0.60, 0.30, "GUARD"))

    # 6. 4-Layer Stitched FORCE_LO Guard Ring Surrounding SENSE_LO (J2) + Tie to J5 Pin 1 (LO Screw Terminal).
    j2_w, j2_e = add_cbj70_guard_octagon(TRIAX_SENSE_LO_X_MM, TRIAX_Y_MM, "FORCE_LO")
    flo_chains = [
        [j2_w, (19.22, 13.30), (j1_x[1], 14.70), (j1_x[1], PHOENIX_Y_MM)],
        [j2_e, (20.78, 13.45), (25.60, 13.45), (25.60, 19.10),
         (24.00, 19.65), (j1_x[1], 19.65), (j1_x[1], PHOENIX_Y_MM)],
    ]
    for lyr in ALL_CU_LAYERS:
        for chain in flo_chains:
            for (ax, ay), (bx, by) in zip(chain, chain[1:]):
                segments.append(Segment(ax, ay, bx, by, 0.20, lyr, "FORCE_LO"))
        segments.extend([
            Segment(j1_x[1], PHOENIX_Y_MM, 12.20, PHOENIX_Y_MM, 0.45, lyr, "FORCE_LO"),
            Segment(12.20, PHOENIX_Y_MM, 12.20, J5_PIN1_Y_MM, 0.45, lyr, "FORCE_LO"),
            Segment(12.20, J5_PIN1_Y_MM, J5_X_MM, J5_PIN1_Y_MM, 0.45, lyr, "FORCE_LO"),
        ])
    for vx, vy in ((19.22, 13.30), (25.60, 15.60), (21.40, 19.65), (12.20, 13.00)):
        vias.append(Via(vx, vy, 0.60, 0.30, "FORCE_LO"))

    # 7. 4-Layer Stitched CHASSIS_GND Shield Frame (all 12 CBJ70 Pad 3 legs + J5 Pin 2).
    #    Maintains >= 1.50 mm (42 Vpk CAT I) clearance unconditionally across 100% of the board (0 waivers).
    triax_xs = (TRIAX_SENSE_LO_X_MM, TRIAX_HI_X_MM, TRIAX_SENSE_HI_X_MM)
    y_p3_n = round(TRIAX_Y_MM - 3.81, 4)  # 2.89
    y_p3_s = round(TRIAX_Y_MM + 3.81, 4)  # 10.51

    chassis_chains: list[list[tuple[float, float]]] = [
        # West strap from J2 NW Pad 3 (16.19, 2.89) around X = 1.20 mm into J5 Pin 2 (5.60, 13.50)
        [(J5_X_MM, J5_PIN2_Y_MM), (1.20, J5_PIN2_Y_MM), (1.20, y_p3_n), (round(TRIAX_SENSE_LO_X_MM - 3.81, 4), y_p3_n)],
        # Inter-jack north shield links at Y = 2.89 mm
        [(round(TRIAX_SENSE_LO_X_MM + 3.81, 4), y_p3_n), (round(TRIAX_HI_X_MM - 3.81, 4), y_p3_n)],
        [(round(TRIAX_HI_X_MM + 3.81, 4), y_p3_n), (round(TRIAX_SENSE_HI_X_MM - 3.81, 4), y_p3_n)],
    ]
    for tx in triax_xs:
        xw, xw_out = round(tx - 3.81, 4), round(tx - 4.35, 4)
        xe, xe_out = round(tx + 3.81, 4), round(tx + 4.35, 4)
        # Bowed outer-shield columns & Y = 0.90 mm north arch keep >= 1.98 mm (> 1.50 mm 42 Vpk) from inner guards
        chassis_chains.append([
            (xw, y_p3_s), (xw_out, 8.50), (xw_out, 4.90), (xw, y_p3_n),
            (xw, 0.90), (xe, 0.90),
            (xe, y_p3_n), (xe_out, 4.90), (xe_out, 8.50), (xe, y_p3_s),
        ])

    for lyr in ALL_CU_LAYERS:
        for chain in chassis_chains:
            for (ax, ay), (bx, by) in zip(chain, chain[1:]):
                segments.append(Segment(ax, ay, bx, by, 0.35, lyr, "CHASSIS_GND"))

    for vx, vy in (
        (1.20, 5.60),
        (1.20, 11.20),
        (8.80, y_p3_n),
        (28.00, y_p3_n),
        (44.00, y_p3_n),
        (20.00, 0.90),
        (36.00, 0.90),
        (52.00, 0.90),
    ):
        vias.append(Via(vx, vy, 0.60, 0.30, "CHASSIS_GND"))

    # Bare-ENIG F.Mask openings over guarded center traces (clipped to Y >= 13.45 to clear CBJ70 F.SilkS arcs at Y <= 13.21)
    y_mask_min = 13.45
    for idx_s, s in enumerate(segments[fcu_sig_start:], start=fcu_sig_start):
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

    # Board outline + safety, keying & channel callouts (1.00 mm font height, 0.15 mm stroke, over masked regions)
    graphics.extend(
        [
            f'\t(gr_rect (start 0 0) (end {fmt(SMU_ADAPTER_WIDTH_MM)} {fmt(SMU_ADAPTER_HEIGHT_MM)}) '
            f'(stroke (width 0.15) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{uid("gr:edge")}"))',
            f'\t(gr_text "BRIDGE 1-2: LO=SHD" (at 10.6 19.9 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:brg")}") (effects (font (size 1 1) (thickness 0.15))))',
            f'\t(gr_text "SENSE LO" (at 24.8 19.9 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:slo")}") (effects (font (size 1 1) (thickness 0.15))))',
            f'\t(gr_text "HI" (at 36.0 19.9 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:hi")}") (effects (font (size 1 1) (thickness 0.15))))',
            f'\t(gr_text "SENSE HI" (at 49.5 19.9 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:shi")}") (effects (font (size 1 1) (thickness 0.15))))',
            f'\t(gr_text "1:LO 2:SHD" (at 6.4 1.9 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:lbl:lo")}") (effects (font (size 1 1) (thickness 0.15))))',
            f'\t(gr_text "MAX 42Vpk" (at 6.4 4.1 0) (layer "F.SilkS") '
            f'(uuid "{uid("gr:warn:F")}") (effects (font (size 1 1) (thickness 0.15))))',
            f'\t(gr_text "2600B SMU" (at 7.4 2.4 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:warn:B1")}") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))',
            f'\t(gr_text "MAX 42Vpk" (at 7.4 5.0 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:warn:B3")}") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))',
            f'\t(gr_text "J1: 1758076" (at 7.4 17.0 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:warn:B2a")}") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))',
            f'\t(gr_text "LATCH->TRIAX" (at 7.4 19.5 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:warn:B2b")}") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))',
            f'\t(gr_text "1:LO" (at 20.1 10.7 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:pin1:B")}") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))',
            f'\t(gr_text "8:SHI" (at 51.9 10.7 0) (layer "B.SilkS") '
            f'(uuid "{uid("gr:pin8:B")}") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))',
        ]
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
\t\t(date "2026-12-25")
\t\t(rev "B")
\t\t(company "wafer.space GF180MCU Run 3 shuttle")
\t\t(comment 1 "Generated by scripts/smu_triax_pcb.py; 60.0 x 21.5 mm THT-only bare-PCB fab")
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
\t(embedded_fonts no)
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
                "1=FORCE_LO, 2=CHASSIS_GND; wire mouths face -X (LO end) and bridged externally by default via Phoenix EBP 2-5 (1733169)"
            ),
        },
    ]


# Enclosure STLs written for the superseded 62.0 x 35.6 mm board.
RETIRED_FAB_OUTPUTS = tuple(
    f"smu-triax-{shell}-{part}.stl" for shell in ("inner-liner", "outer-shell") for part in ("base", "lid")
)


def export_fabrication_outputs(board_dir: Path, fab_dir: Path, quiet: bool = False) -> None:
    # Resolve paths against the caller's cwd before KiCad runs from board_dir.
    board_dir = board_dir.resolve()
    fab_dir = fab_dir.resolve()
    runner = KicadCliRunner(board_dir, quiet=quiet, error_type=SmuTriaxError)
    fab_dir.mkdir(parents=True, exist_ok=True)
    # A reused directory must not pair this board with the old board's enclosure.
    for name in RETIRED_FAB_OUTPUTS:
        stale = fab_dir / name
        if stale.exists() or stale.is_symlink():
            stale.unlink()
            print(f"removed superseded enclosure output {stale}", file=sys.stderr)

    def bill_of_materials(cli: KicadCliRunner) -> None:
        bom_path = fab_dir / "smu_triax-bom.csv"
        fieldnames = ["Refs", "Value", "Footprint", "Qty", "DNP", "Datasheet", "Description"]
        with bom_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, quoting=csv.QUOTE_ALL, lineterminator="\n")
            writer.writeheader()
            writer.writerows(build_bom_rows())

    export_pcb_fabrication(
        runner,
        fab_dir,
        stem="smu_triax",
        pdf_layers="F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,F.Fab,B.Fab,Edge.Cuts",
        date="2026-12-07",
        assembly_step=bill_of_materials,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate board/smu_triax.kicad_pcb or check that committed SMU triax adapter files are current."
    )
    parser.add_argument("--write", action="store_true", help="write board/smu_triax.kicad_{pcb,dru,pro}")
    parser.add_argument(
        "--fab",
        action="store_true",
        help="with --write, run kicad-cli DRC and emit fabrication outputs under board/fab/smu_triax/",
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
