#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P2a `gf180-cryo-char` (`cryo_char_block` v1, 3048 x 1000 um) views.

Source repository: https://github.com/2AMLogic/gf180-cryo-char
Pinned commit:     f922db2b06949c8dde3056275f583c9ae49aa8c7 (PR #426 merged to main)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all 5 upstream `layout/block/v1/cryo_char_block.*` views.
  2. Prefixes all non-top GDS subcells (`cryo_char_block__*`) so subcell definitions never
     collide during `chip_top` KLayout/Magic stream-out.
  3. Ensures top cell `cryo_char_block` carries an explicit `(0, 0)` `PR_bndry` rectangle
     `(0, 0 .. 3048.0, 1000.0)` matching LEF `SIZE` (required by Magic `56-magic-streamout`).
  4. Strips conflicting `UNITS DATABASE MICRONS 1000` header from LEF so OpenROAD TechLEF
     (`DATABASE MICRONS 2000`) merges cleanly.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-cryo-char"
UPSTREAM_COMMIT = "f922db2b06949c8dde3056275f583c9ae49aa8c7"
MACRO_SIZE_UM = (3048.000, 1000.000)

UPSTREAM_SHA256 = {
    "cryo_char_block.gds": "f1709825e65f17763143af12c5466fc277c29f416ef2626bbf073dbb9820043a",
    "cryo_char_block.lef": "3e640bafbd63d5392d57de29a3ed98bf56f92e31fa2dbefeda4ef2c46e088e9e",
    "cryo_char_block.lib": "abfd3b7cd729ee4035bcd8eb67cf249f836d91c338484e3cfecdbb74df5e929b",
    "cryo_char_block.v": "36a9d9b8ac7094b8d2448506d53cb56ef846b9b46ee99c7c65b79a34c0ff946b",
    "cryo_char_block.spice": "19420861c309b773395730ad9b472ed804f31c8d203abc1c08ba9931a41fb94d",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_raw_bytes(raw_dir: Path, fname: str) -> bytes:
    for candidate in (raw_dir / fname, raw_dir / "layout/block/v1" / fname):
        if candidate.is_file():
            return candidate.read_bytes()
        gz = candidate.with_name(candidate.name + ".gz")
        if gz.is_file():
            return gzip.decompress(gz.read_bytes())
    raise FileNotFoundError(f"Missing {fname} (or .gz) under {raw_dir}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-dir", type=Path, required=True, help="Directory with pinned cryo_char_block v1 artifacts")
    ap.add_argument("--upstream-commit", default=UPSTREAM_COMMIT)
    args = ap.parse_args()

    raw_bytes: dict[str, bytes] = {}
    for fname, expected in UPSTREAM_SHA256.items():
        data = load_raw_bytes(args.raw_dir, fname)
        actual = sha256_bytes(data)
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch on {fname}: expected {expected}, got {actual}")
        raw_bytes[fname] = data

    out_dir = REPO_ROOT / "ip" / "cryo_char_block"
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    gds_tmp = out_dir / "gds" / "_raw_cryo.gds"
    gds_tmp.write_bytes(raw_bytes["cryo_char_block.gds"])
    try:
        ly = db.Layout()
        ly.read(str(gds_tmp))
    finally:
        gds_tmp.unlink(missing_ok=True)

    top = ly.cell("cryo_char_block")
    if top is None:
        raise RuntimeError("Missing top cell cryo_char_block")

    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith("cryo_char_block__"):
            cell.name = f"cryo_char_block__{cell.name}"

    pr_box = db.Box(0, 0, round(MACRO_SIZE_UM[0] / ly.dbu), round(MACRO_SIZE_UM[1] / ly.dbu))
    pr_li = ly.layer(0, 0)
    top.shapes(pr_li).clear()
    top.shapes(pr_li).insert(pr_box)

    gds_out = out_dir / "gds" / "cryo_char_block.gds"
    sv_opts = db.SaveLayoutOptions()
    sv_opts.gds2_write_timestamps = False
    ly.write(str(gds_out), sv_opts)

    raw_lef_text = raw_bytes["cryo_char_block.lef"].decode("utf-8")
    idx = raw_lef_text.index("MACRO cryo_char_block")
    lef_header = 'VERSION 5.7 ;\n  NOWIREEXTENSIONATPIN ON ;\n  DIVIDERCHAR "/" ;\n  BUSBITCHARS "[]" ;\n'
    lef_out = out_dir / "lef" / "cryo_char_block.lef"
    lef_out.write_text(lef_header + raw_lef_text[idx:], encoding="utf-8")

    lib_out = out_dir / "lib" / "cryo_char_block.lib"
    vh_out = out_dir / "vh" / "cryo_char_block.v"
    spice_out = out_dir / "spice" / "cryo_char_block.spice"
    lib_out.write_bytes(raw_bytes["cryo_char_block.lib"])
    vh_out.write_bytes(raw_bytes["cryo_char_block.v"])
    spice_out.write_bytes(raw_bytes["cryo_char_block.spice"])

    pp_out = out_dir / "vh" / "cryo_char_block__pp.v"
    behav_out = out_dir / "vh" / "cryo_char_block_behav.v"
    if not pp_out.is_file() or not behav_out.is_file():
        raise RuntimeError("Expected existing cryo_char_block__pp.v and cryo_char_block_behav.v")

    outputs = {
        p.relative_to(out_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (gds_out, lef_out, lib_out, vh_out, pp_out, behav_out, spice_out)
    }
    prov = {
        "macro": "cryo_char_block",
        "variant": "v1",
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": args.upstream_commit,
        "upstream_pr": 426,
        "size_um": list(MACRO_SIZE_UM),
        "gds_subcell_prefix": "cryo_char_block__",
        "upstream_inputs": {
            "layout/block/v1/cryo_char_block.gds": UPSTREAM_SHA256["cryo_char_block.gds"],
            "layout/block/v1/cryo_char_block.lef": UPSTREAM_SHA256["cryo_char_block.lef"],
            "layout/block/v1/cryo_char_block.lib": UPSTREAM_SHA256["cryo_char_block.lib"],
            "layout/block/v1/cryo_char_block.v": UPSTREAM_SHA256["cryo_char_block.v"],
            "layout/block/v1/cryo_char_block.spice": UPSTREAM_SHA256["cryo_char_block.spice"],
        },
        "generated_outputs_sha256": outputs,
    }
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    print("Staged ip/cryo_char_block:", json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
