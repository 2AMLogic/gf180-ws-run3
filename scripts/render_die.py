#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render a crisp top-level wafer.space showcase PNG of a `chip_top.gds` die layout.

Defaults to the community-shareable `librelane/wafer_space_showcase.lyp` palette
on a pure `#ffffff` background (2048 px short-edge resolution, 3x supersampled
antialiasing, 1.5% frame margin) and performs in-memory showcase decluttering
without modifying the input GDS on disk:
  1. strips dummy density-fill datatypes (`*/4`) and standalone fill cells
     (`*_fill_cell*`, `METAL*_FILL*`, `POLY*_FILL*`, `COMP_FILL*`),
  2. strips `Dualgate` (`55/0`) on core standard cells (`gf180mcu_*_sc_*__*`) so
     terracotta `#bc6a57` highlights only the 5 V padring active bays and HV
     peripherals while the core floor shows soft lavender `COMP` (`#d3b5d0`),
  3. strips `Metal1` (`34/0`) on empty standard-cell filler/decap/endcap cells
     (`gf180mcu_*_sc_*__fill*`, `gf180mcu_*_sc_*__endcap*`) so active logic and
     signal routing (`Metal1` `#4b79c8`, `Metal2` `#68c83c`, `Metal3` `#4898c8`,
     `Metal4` `#883c8c`, `Metal5` `#cdc16b`) pop crisply.

Pass `--lyp librelane/gf180mcu_render.lyp` and/or `--no-showcase-clean` to render
with an alternate layer-properties file or unstripped cell geometry.
"""

from __future__ import annotations

import argparse
from fnmatch import fnmatch
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LYP = REPO_ROOT / "librelane" / "wafer_space_showcase.lyp"

DUMMY_FILL_DATATYPE = 4
LAYER_METAL1 = (34, 0)
LAYER_DUALGATE = (55, 0)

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

DUMMY_FILL_CELL_PATTERNS = (
    "*_fill_cell*",
    "METAL*_FILL*",
    "POLY*_FILL*",
    "COMP_FILL*",
)
CORE_STDCELL_PATTERN = "gf180mcu_*_sc_*__*"
CORE_EMPTY_STDCELL_PATTERNS = (
    "gf180mcu_*_sc_*__fill*",
    "gf180mcu_*_sc_*__endcap*",
)


def is_dummy_fill_cell(cell_name: str) -> bool:
    """Return True if `cell_name` is a standalone density/poly dummy fill cell."""
    return any(fnmatch(cell_name, pat) for pat in DUMMY_FILL_CELL_PATTERNS)


def is_core_stdcell(cell_name: str) -> bool:
    """Return True if `cell_name` belongs to a GF180MCU core standard-cell library."""
    return fnmatch(cell_name, CORE_STDCELL_PATTERN)


def is_empty_core_stdcell(cell_name: str) -> bool:
    """Return True if `cell_name` is a non-logic core filler, decap, tie-fill, or endcap cell."""
    return any(fnmatch(cell_name, pat) for pat in CORE_EMPTY_STDCELL_PATTERNS)


def clean_layout_for_showcase(layout, *, strip_dummy: bool = True) -> None:
    """Declutter `layout` in memory for showcase rendering (never touches disk)."""
    if strip_dummy:
        for idx in list(layout.layer_indexes()):
            info = layout.get_info(idx)
            if info.datatype == DUMMY_FILL_DATATYPE or (info.layer, info.datatype) in DUMMY_LAYERS:
                layout.clear_layer(idx)

    m1_idx = layout.find_layer(*LAYER_METAL1)
    dualgate_idx = layout.find_layer(*LAYER_DUALGATE)

    for cell in layout.each_cell():
        name = cell.name
        if strip_dummy and is_dummy_fill_cell(name):
            cell.clear()
            continue
        if is_core_stdcell(name):
            if dualgate_idx is not None:
                cell.shapes(dualgate_idx).clear()
            if m1_idx is not None and is_empty_core_stdcell(name):
                cell.shapes(m1_idx).clear()


def compute_image_dimensions(
    bbox_width: float,
    bbox_height: float,
    resolution: int,
) -> tuple[int, int]:
    """Scale `(width, height)` so the shorter die edge equals `resolution` pixels."""
    if bbox_width <= 0 or bbox_height <= 0:
        return resolution, resolution
    aspect = bbox_height / bbox_width
    if aspect >= 1.0:
        width = resolution
        height = max(1, round(resolution * aspect))
    else:
        height = resolution
        width = max(1, round(resolution / aspect))
    return width, height


def render_gds(
    gds_path: Path,
    out_png: Path,
    *,
    lyp_path: Path = DEFAULT_LYP,
    top_cell: str = "chip_top",
    resolution: int = 2048,
    oversampling: int = 3,
    margin_ratio: float = 0.015,
    background: str = "#ffffff",
    hide_dummy: bool = True,
    showcase_clean: bool = True,
) -> None:
    import klayout.lay as lay

    view = lay.LayoutView()
    try:
        view.set_config("background-color", background)
        view.set_config("grid-visible", "false")
        view.set_config("text-visible", "false")

        handle = view.load_layout(str(gds_path), True)
        layout = view.cellview(handle).layout()
        cell = layout.cell(top_cell) or layout.top_cell()
        if cell is None:
            raise SystemExit(f"No top cell found in {gds_path}")

        bbox = cell.dbbox()
        if showcase_clean:
            clean_layout_for_showcase(layout, strip_dummy=hide_dummy)

        view.cellview(handle).cell = cell
        view.load_layer_props(str(lyp_path))
        view.max_hier()

        if hide_dummy:
            it = view.begin_layers()
            while not it.at_end():
                lp = it.current()
                if (
                    lp.source_datatype == DUMMY_FILL_DATATYPE
                    or (lp.source_layer, lp.source_datatype) in DUMMY_LAYERS
                ):
                    lp.visible = False
                it.next()

        width, height = compute_image_dimensions(bbox.width(), bbox.height(), resolution)
        if margin_ratio > 0.0:
            render_box = bbox.enlarged(
                bbox.width() * margin_ratio,
                bbox.height() * margin_ratio,
            )
        else:
            render_box = bbox

        view.zoom_box(render_box)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        view.save_image_with_options(
            str(out_png),
            width,
            height,
            0,
            oversampling,
            0.0,
            render_box,
            False,
        )
    finally:
        view.destroy()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path, help="Input chip_top.gds / .oas path")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Output PNG path (e.g. docs/renders/A.0.png)",
    )
    parser.add_argument(
        "--lyp",
        type=Path,
        default=DEFAULT_LYP,
        help="KLayout .lyp file (defaults to librelane/wafer_space_showcase.lyp)",
    )
    parser.add_argument("--top", default="chip_top", help="Top cell name")
    parser.add_argument(
        "--resolution",
        type=int,
        default=2048,
        help="Short-edge resolution in pixels (2048 -> 2048x2668 for 1x1 slot)",
    )
    parser.add_argument("--oversampling", type=int, default=3, help="Antialiasing factor")
    parser.add_argument(
        "--margin-ratio",
        type=float,
        default=0.015,
        help="Proportional border margin around die bbox (0 for edge-to-edge)",
    )
    parser.add_argument(
        "--background",
        default="#ffffff",
        help="Background hex color (default: #ffffff)",
    )
    parser.add_argument(
        "--show-dummy",
        action="store_true",
        help="Keep dummy fill layers (* / 4) and dummy fill cells visible",
    )
    parser.add_argument(
        "--no-showcase-clean",
        action="store_true",
        help="Do not strip core standard-cell Dualgate (55/0) or empty-filler Metal1 (34/0)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    render_gds(
        args.gds,
        args.output,
        lyp_path=args.lyp,
        top_cell=args.top,
        resolution=args.resolution,
        oversampling=args.oversampling,
        margin_ratio=args.margin_ratio,
        background=args.background,
        hide_dummy=not args.show_dummy,
        showcase_clean=not args.no_showcase_clean,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
