#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P1b `gf180-current-adc` (`current_adc_macro`, 224 x 196 um) views.

Source repository: https://github.com/2AMLogic/gf180-current-adc
Pinned commit:     259803d4d1499b5e0a42b4628ae8e363137f7c7c (PR #19 merged to main)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all upstream `layout/build/current_adc_macro.*` views
     and `rtl/current_adc_ctrl.sv`.
  2. Prefixes all non-top GDS subcells (`current_adc_macro__*`) and ensures top cell
     `current_adc_macro` carries an explicit `(0, 0)` `PR_bndry` rectangle `(0, 0 .. 224.0, 196.0)`
     matching LEF `SIZE` (required by Magic `56-magic-streamout`).
  3. Strips conflicting `UNITS DATABASE MICRONS 1000` header from LEF so OpenROAD TechLEF
     (`DATABASE MICRONS 2000`) merges cleanly.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-current-adc"
UPSTREAM_COMMIT = "259803d4d1499b5e0a42b4628ae8e363137f7c7c"
MACRO_SIZE_UM = (224.000, 196.000)

UPSTREAM_SHA256 = {
    "current_adc_macro.gds": "c7b5199bd94098502a81e1a6684e611d9450be94d4396c53261d3cafd529b38a",
    "current_adc_macro.lef": "88b3225d9fdc5b6df14302de15e08228457f1ae1aa9136f4d479f961ba6ab75e",
    "current_adc_macro.lib": "923a6eb449d370fbcf38a42b80c89328a0191091fb67d1af1e78b3813a5021f1",
    "current_adc_macro.v": "de1f7c475c1c2225e3c2c0d517c8e06bf370643fceb45940498a241a875b6063",
    "current_adc_macro.spice": "fdc9559f45ad50e85e7e65faf22b0f951aa355a96e37a0e6df988623c22a9867",
    "current_adc_ctrl.sv": "9190a7b34bfea7705658ee678d6682087614399a2950ff5620a65891543197c7",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_input(raw_dir: Path, fname: str) -> Path:
    for c in (raw_dir / fname, raw_dir / "layout/build" / fname, raw_dir / "rtl" / fname):
        if c.is_file():
            return c
    raise FileNotFoundError(f"Missing {fname} under {raw_dir}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-dir", type=Path, required=True, help="Directory with pinned current_adc_macro artifacts")
    ap.add_argument("--upstream-commit", default=UPSTREAM_COMMIT)
    args = ap.parse_args()

    inputs: dict[str, Path] = {}
    for fname, expected in UPSTREAM_SHA256.items():
        p = resolve_input(args.raw_dir, fname)
        actual = sha256_bytes(p.read_bytes())
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch on {fname}: expected {expected}, got {actual}")
        inputs[fname] = p

    out_dir = REPO_ROOT / "ip" / "current_adc_macro"
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    shutil.copy2(inputs["current_adc_ctrl.sv"], REPO_ROOT / "src" / "current_adc_ctrl.sv")

    ly = db.Layout()
    ly.read(str(inputs["current_adc_macro.gds"]))
    top = ly.cell("current_adc_macro")
    if top is None:
        raise RuntimeError("Missing top cell current_adc_macro")

    for cell in list(ly.each_cell()):
        if cell.cell_index() != top.cell_index() and not cell.name.startswith("current_adc_macro__"):
            cell.name = f"current_adc_macro__{cell.name}"

    pr_box = db.Box(0, 0, round(MACRO_SIZE_UM[0] / ly.dbu), round(MACRO_SIZE_UM[1] / ly.dbu))
    pr_li = ly.layer(0, 0)
    top.shapes(pr_li).clear()
    top.shapes(pr_li).insert(pr_box)

    gds_out = out_dir / "gds" / "current_adc_macro.gds"
    sv_opts = db.SaveLayoutOptions()
    sv_opts.gds2_write_timestamps = False
    ly.write(str(gds_out), sv_opts)

    raw_lef_text = inputs["current_adc_macro.lef"].read_text(encoding="utf-8")
    idx = raw_lef_text.index("MACRO current_adc_macro")
    lef_header = 'VERSION 5.7 ;\n  NOWIREEXTENSIONATPIN ON ;\n  DIVIDERCHAR "/" ;\n  BUSBITCHARS "[]" ;\n'
    lef_out = out_dir / "lef" / "current_adc_macro.lef"
    lef_out.write_text(lef_header + raw_lef_text[idx:], encoding="utf-8")

    lib_out = out_dir / "lib" / "current_adc_macro.lib"
    vh_out = out_dir / "vh" / "current_adc_macro.v"
    spice_out = out_dir / "spice" / "current_adc_macro.spice"
    shutil.copy2(inputs["current_adc_macro.lib"], lib_out)
    shutil.copy2(inputs["current_adc_macro.v"], vh_out)
    shutil.copy2(inputs["current_adc_macro.spice"], spice_out)

    pp_out = out_dir / "vh" / "current_adc_macro__pp.v"
    behav_out = out_dir / "vh" / "current_adc_macro_behav.v"
    if not pp_out.is_file() or not behav_out.is_file():
        raise RuntimeError("Expected existing current_adc_macro__pp.v and current_adc_macro_behav.v")

    outputs = {
        p.relative_to(out_dir).as_posix(): sha256_bytes(p.read_bytes())
        for p in (gds_out, lef_out, lib_out, vh_out, pp_out, behav_out, spice_out)
    }
    prov = {
        "macro": "current_adc_macro",
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": args.upstream_commit,
        "upstream_pr": 19,
        "size_um": list(MACRO_SIZE_UM),
        "gds_subcell_prefix": "current_adc_macro__",
        "upstream_inputs": {
            "layout/build/current_adc_macro.gds": UPSTREAM_SHA256["current_adc_macro.gds"],
            "layout/build/current_adc_macro.lef": UPSTREAM_SHA256["current_adc_macro.lef"],
            "layout/build/current_adc_macro.lib": UPSTREAM_SHA256["current_adc_macro.lib"],
            "layout/build/current_adc_macro.v": UPSTREAM_SHA256["current_adc_macro.v"],
            "layout/build/current_adc_macro.spice": UPSTREAM_SHA256["current_adc_macro.spice"],
            "rtl/current_adc_ctrl.sv": UPSTREAM_SHA256["current_adc_ctrl.sv"],
        },
        "generated_outputs_sha256": outputs,
    }
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    print("Staged ip/current_adc_macro:", json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
