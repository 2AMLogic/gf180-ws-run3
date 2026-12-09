#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage Release A.3 tight-cropped, bevel-safe SE `2AM` owl (`166 x 122 um`, +55% drawn metal)
and NW `wafer.space` (`171 x 142 um`, +24% drawn metal) padring corner artwork macros.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[3]


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def tight_crop_recipes(recipes: np.ndarray) -> np.ndarray:
    mask = np.frompyfunc(lambda x: x is not None, 1, 1)(recipes).astype(bool)
    ys, xs = np.nonzero(mask)
    return recipes[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]


def build_se_staircase(w_um: float, h_um: float, max_y_minus_x: float, step_um: float = 2.0):
    boxes = []
    x = 0.0
    while x < w_um - 1e-9:
        y_cap = min(h_um, round(x + max_y_minus_x, 3))
        if y_cap >= h_um - 1e-9:
            boxes.append((round(x, 3), 0.0, round(w_um, 3), round(h_um, 3)))
            break
        x_next = min(w_um, round(x + step_um, 3))
        if y_cap > 0:
            boxes.append((round(x, 3), 0.0, round(x_next, 3), round(y_cap, 3)))
        x = x_next
    return boxes


def build_nw_staircase(w_um: float, h_um: float, max_x_minus_y: float, step_um: float = 2.0):
    boxes = []
    x = 0.0
    while x < w_um - 1e-9:
        if x < max_x_minus_y - 1e-9:
            x_next = min(w_um, round(max_x_minus_y, 3))
            boxes.append((round(x, 3), 0.0, round(x_next, 3), round(h_um, 3)))
            x = x_next
        else:
            x_next = min(w_um, round(x + step_um, 3))
            y_floor_right = max(0.0, round(x_next - max_x_minus_y, 3))
            if y_floor_right < h_um:
                boxes.append((round(x, 3), round(y_floor_right, 3), round(x_next, 3), round(h_um, 3)))
            x = x_next
    return boxes


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chip-art-repo", type=Path, required=True, help="Path to gf180-chip-art checkout")
    args = ap.parse_args()

    sys.path.insert(0, str(args.chip_art_repo / "src"))
    from gf180_chip_art import optics
    from gf180_chip_art.build import build
    from gf180_chip_art.compose import ArtSpec, compose

    upstream_sha = (
        subprocess.check_output(["git", "-C", str(args.chip_art_repo), "rev-parse", "HEAD"]).decode().strip()
    )

    with tempfile.TemporaryDirectory() as tmp:
        tdir = Path(tmp)
        owl_spec = ArtSpec.load_all(args.chip_art_repo / "art/owl/owl.yaml")[1]
        owl_spec.pixel_um = 0.5
        owl_spec.size_um = (216.0, 216.0)
        owl_spec.margin_um = 2.0
        owl_rec = tight_crop_recipes(compose(owl_spec)[0])
        owl_w, owl_h = 166.0, 122.0
        ox_se, oy_se = 3903.0 - owl_w, 29.0
        se_boxes = build_se_staircase(owl_w, owl_h, round((ox_se - oy_se) - 3595.0, 3), step_um=2.0)
        build(
            owl_rec,
            "gf180_chip_art__owl_166",
            0.5,
            2.0,
            owl_spec.views,
            optics.Stack(passivation=owl_spec.passivation),
            tdir / "owl",
            size_um=(owl_w, owl_h),
            keepout_boxes_um=se_boxes,
        )

        ws_spec = ArtSpec.load_all(args.chip_art_repo / "art/wafer_space/wafer_space.yaml")[0]
        ws_spec.pixel_um = 0.5
        ws_spec.size_um = (172.0, 172.0)
        ws_spec.margin_um = 2.0
        ws_rec = tight_crop_recipes(compose(ws_spec)[0])
        ws_w, ws_h = 171.0, 142.0
        ox_nw, oy_nw = 28.0, 5094.0 - ws_h
        nw_boxes = build_nw_staircase(ws_w, ws_h, round((oy_nw - ox_nw) - 4784.0, 3), step_um=2.0)
        build(
            ws_rec,
            "gf180_chip_art__wafer_space_171",
            0.5,
            2.0,
            ws_spec.views,
            optics.Stack(passivation=ws_spec.passivation),
            tdir / "ws",
            size_um=(ws_w, ws_h),
            keepout_boxes_um=nw_boxes,
        )

        for cell_name, src_dir, notice_src, size_list, drawn_um, placement_str in (
            (
                "gf180_chip_art__owl_166",
                tdir / "owl",
                args.chip_art_repo / "art/owl/NOTICE",
                [owl_w, owl_h],
                [159.65, 115.77],
                "SE padring corner [DIE_AREA[2]-195, 29]",
            ),
            (
                "gf180_chip_art__wafer_space_171",
                tdir / "ws",
                args.chip_art_repo / "art/wafer_space/NOTICE",
                [ws_w, ws_h],
                [164.83, 137.50],
                "NW padring corner [28, DIE_AREA[3]-170]",
            ),
        ):
            dst = REPO_ROOT / "ip" / cell_name
            for sub in ("gds", "lef", "lib", "vh"):
                (dst / sub).mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_dir / f"{cell_name}.gds", dst / "gds" / f"{cell_name}.gds")
            shutil.copy2(src_dir / f"{cell_name}.lef", dst / "lef" / f"{cell_name}.lef")
            shutil.copy2(src_dir / f"{cell_name}.lib", dst / "lib" / f"{cell_name}.lib")
            shutil.copy2(src_dir / f"{cell_name}.v", dst / "vh" / f"{cell_name}.v")
            shutil.copy2(notice_src, dst / "NOTICE")
            outputs = {
                f"gds/{cell_name}.gds": sha256_bytes((dst / "gds" / f"{cell_name}.gds").read_bytes()),
                f"lef/{cell_name}.lef": sha256_bytes((dst / "lef" / f"{cell_name}.lef").read_bytes()),
                f"lib/{cell_name}.lib": sha256_bytes((dst / "lib" / f"{cell_name}.lib").read_bytes()),
                f"vh/{cell_name}.v": sha256_bytes((dst / "vh" / f"{cell_name}.v").read_bytes()),
                "NOTICE": sha256_bytes((dst / "NOTICE").read_bytes()),
            }
            prov = {
                "macro": cell_name,
                "upstream_repo": "https://github.com/2AMLogic/gf180-chip-art",
                "upstream_commit": upstream_sha,
                "size_um": size_list,
                "drawn_metal_size_um": drawn_um,
                "core_area_consumed_mm2": 0.0,
                "placement": placement_str,
                "generated_outputs_sha256": outputs,
            }
            (dst / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
