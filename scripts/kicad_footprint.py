# SPDX-License-Identifier: Apache-2.0
"""Locate a KiCad footprint file by ``lib:name`` id for the board scripts, standard library only.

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
from collections.abc import Iterator
from pathlib import Path

from kicad_sexp import parse_sexp, values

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
