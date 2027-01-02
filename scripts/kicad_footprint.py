# SPDX-License-Identifier: Apache-2.0
"""Locate KiCad footprints and format their pads for the board generators.

``board_pcb.py``, ``cal_cob_pcb.py`` and ``smu_triax_pcb.py`` all resolve through
this one module, so every generator finds a footprint on the same hosts. The
project library under ``lib_dir`` wins over every KiCad installation. The
candidates, in order:

1. ``lib_dir/Lib.pretty/Name.kicad_mod``, then ``lib_dir/kicad/Lib.pretty/Name.kicad_mod``
2. ``$KICAD10_FOOTPRINT_DIR`` (or the older ``$KICAD_FOOTPRINT_DIR``) when set
3. ``SYSTEM_FOOTPRINT_DIRS``: the KiCad application bundle on macOS, the Linux
   ``/usr/share`` install, and a Homebrew-only install, in that order

A miss raises ``FileNotFoundError``; each generator raises its own error type
from that, so its callers and ``main()`` see the exception they always saw.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from kicad_sexp import block, parse_sexp, values

SYSTEM_FOOTPRINT_DIRS: tuple[Path, ...] = (
    Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"),
    Path("/usr/share/kicad/footprints"),
    Path("/opt/homebrew/share/kicad/footprints"),
)


def resolve_footprint_path(fp_id: str, lib_dir: Path) -> Path:
    """Return the first existing ``.kicad_mod`` for ``fp_id``.

    Raises ``FileNotFoundError`` when no candidate exists.
    """
    lib, name = fp_id.split(":", 1)
    relative = Path(f"{lib}.pretty") / f"{name}.kicad_mod"
    candidates = [
        lib_dir / relative,
        lib_dir / "kicad" / relative,
    ]
    env_dir = os.environ.get("KICAD10_FOOTPRINT_DIR") or os.environ.get(
        "KICAD_FOOTPRINT_DIR"
    )
    if env_dir:
        candidates.append(Path(env_dir) / relative)
    candidates.extend(root / relative for root in SYSTEM_FOOTPRINT_DIRS)
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        f"footprint not found in project or KiCad libraries: {fp_id}"
    )


def footprint_pad_layers(fp_id: str, lib_dir: Path) -> Iterator[list[str]]:
    """Yield each pad's layers for a netlist component with a footprint."""
    if fp_id:
        path = resolve_footprint_path(fp_id, lib_dir)
        footprint = parse_sexp(path.read_text(encoding="utf-8"), path)[0]
        for pad in footprint:
            if isinstance(pad, list) and pad and pad[0] == "pad":
                yield [layer for layer in values(pad, "layers") if isinstance(layer, str)]


def fmt(v: float) -> str:
    """Format a KiCad coordinate or angle without trailing zeros or negative zero."""
    v = round(float(v), 4)
    if abs(v) < 1e-9:
        v = 0.0
    return f"{v:.4f}".rstrip("0").rstrip(".")


def format_footprint_pads(
    raw: str,
    *,
    ref: str,
    rot: float,
    pad_nets: Mapping[str, str],
    net_ids: Mapping[str, int],
    uid: Callable[[str], str],
    escape_net_quotes: bool = False,
) -> str:
    """Set pad angles, copper nets and board-specific UUIDs in a footprint."""

    def rotate_at(match: re.Match[str]) -> str:
        # KiCad stores local pad coordinates but an absolute angle.
        x, y, angle = match.groups()
        rotated = (float(angle or 0) + rot) % 360
        return f"(at {x} {y})" if rotated == 0 else f"(at {x} {y} {fmt(rotated)})"

    out = []
    pos = 0
    pad_index = 0
    for match in re.finditer(r'\(pad\s+"([^"]*)"', raw):
        if match.start() < pos:
            continue
        out.append(raw[pos : match.start()])
        pad = block(raw, match.start())
        pos = match.start() + len(pad)
        number = match.group(1)
        # Several physical pads can share a number. Count even unnumbered and non-copper pads.
        pad_index += 1

        pad = re.sub(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)", rotate_at, pad, count=1)
        pad = re.sub(r'\s*\(uuid\s+"[^"]+"\)', "", pad)
        out.append(pad[:-1])
        if number and ".Cu" in pad and number in pad_nets:
            name = pad_nets[number]
            net_id = net_ids[name]
            if escape_net_quotes:
                name = name.replace('"', '\\"')
            out.append(f'\n\t\t(net {net_id} "{name}")')
        pad_uid = uid(f"pad:{ref}:{number}:{pad_index}")
        out.append(f'\n\t\t(uuid "{pad_uid}")\n\t)')
    out.append(raw[pos:])
    return "".join(out)
