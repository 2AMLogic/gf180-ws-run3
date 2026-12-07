#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render a crisp top-level PNG of a `chip_top.gds` die layout via KLayout.

Matches LibreLane's `KLayout.Render` settings (`librelane/gf180mcu_render.lyp`,
2048 px base resolution, 3x oversampling) and hides dummy fill datatypes (`*/4`)
by default so active macros, standard cells, routing, and the 74-pad frame stay
legible even when rendering a post-filler GDS.
"""

from __future__ import annotations

import argparse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LYP = REPO_ROOT / "librelane" / "gf180mcu_render.lyp"

# GF180MCU dummy fill layers (datatype 4) moved or added for density compliance
DUMMY_LAYERS = {
    (22, 4),  # Dummy_COMP
    (30, 4),  # Dummy_Poly2
    (34, 4),  # Metal1_Dummy
    (36, 4),  # Metal2_Dummy
    (42, 4),  # Metal3_Dummy
    (46, 4),  # Metal4_Dummy
    (81, 4),  # Metal5_Dummy
}


def render_gds(
    gds_path: Path,
    out_png: Path,
    *,
    lyp_path: Path = DEFAULT_LYP,
    top_cell: str = "chip_top",
    resolution: int = 2048,
    oversampling: int = 3,
    hide_dummy: bool = True,
) -> None:
    import klayout.lay as lay

    view = lay.LayoutView()
    handle = view.load_layout(str(gds_path), True)
    layout = view.cellview(handle).layout()
    cell = layout.cell(top_cell) or layout.top_cell()
    if cell is None:
        raise SystemExit(f"No top cell found in {gds_path}")
    view.cellview(handle).cell = cell
    view.load_layer_props(str(lyp_path))
    view.max_hier()

    if hide_dummy:
        it = view.begin_layers()
        while not it.at_end():
            lp = it.current()
            if (lp.source_layer, lp.source_datatype) in DUMMY_LAYERS:
                lp.visible = False
            it.next()

    bbox = cell.dbbox()
    aspect = bbox.height() / bbox.width() if bbox.width() > 0 else 1.0
    if aspect >= 1.0:
        height = resolution
        width = max(1, round(resolution / aspect))
    else:
        width = resolution
        height = max(1, round(resolution * aspect))

    view.zoom_box(bbox)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    view.save_image_with_options(
        str(out_png),
        width,
        height,
        0,
        oversampling,
        0.0,
        bbox,
        False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path, help="Input chip_top.gds path")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Output PNG path (e.g. layout/renders/A.0.png)",
    )
    parser.add_argument("--lyp", type=Path, default=DEFAULT_LYP, help="KLayout .lyp file")
    parser.add_argument("--top", default="chip_top", help="Top cell name")
    parser.add_argument("--resolution", type=int, default=2048, help="Long-edge pixels")
    parser.add_argument("--oversampling", type=int, default=3, help="Antialiasing factor")
    parser.add_argument(
        "--show-dummy",
        action="store_true",
        help="Keep dummy fill layers (* / 4) visible",
    )
    args = parser.parse_args()
    render_gds(
        args.gds,
        args.output,
        lyp_path=args.lyp,
        top_cell=args.top,
        resolution=args.resolution,
        oversampling=args.oversampling,
        hide_dummy=not args.show_dummy,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
