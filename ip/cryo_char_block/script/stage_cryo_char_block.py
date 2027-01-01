#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P2a `gf180-cryo-char` (`cryo_char_block` v2, 3048 x 1700 um, 45/45 macros) views.

Source repository: https://github.com/2AMLogic/gf180-cryo-char
Pinned commit:     e1da1b4cdc6bb19ebc96f4bbb734d8672e587768 (PR #440, Decision 0007: 13 thin-oxide native-VT NMOS cells 368-373, 387-393)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all 5 upstream `layout/block/v2/cryo_char_block.*` views.
  2. Prefixes all non-top GDS subcells (`cryo_char_block__*`) so subcell definitions never
     collide during `chip_top` KLayout/Magic stream-out.
  3. Ensures top cell `cryo_char_block` carries an explicit `(0, 0)` `PR_bndry` rectangle
     `(0, 0 .. 3048.0, 1700.0)` matching LEF `SIZE` (required by Magic `56-magic-streamout`).
  4. Strips conflicting `UNITS DATABASE MICRONS 1000` header from LEF so OpenROAD TechLEF
     (`DATABASE MICRONS 2000`) merges cleanly.

A layout over the 5 MB per-file limit is held in the artifact store, not in Git (`ip/stored_layout.py`):
  * When the sibling holds its GDS there, pass its published release asset with `--gds-asset`
    and its manifest at the pinned commit with `--sibling-manifest`. The asset is accepted only
    when its uncompressed SHA-256 equals the pin below, which equals the sibling's manifest entry.
  * A staged GDS over the limit that is not the revision already in Git is stored with
    `klt artifact put` and recorded by manifest and summary; `--release-asset` names its public copy.
  * Outputs are staged into a scratch tree and installed only once accepted, so a refused run leaves
    the tree's layout as it was. `--check` compares them with what is recorded, and installs nothing.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "ip"))
import stored_layout  # noqa: E402
from lef_antenna import extract_pin_antenna_lines  # noqa: E402

UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-cryo-char"
UPSTREAM_COMMIT = "e1da1b4cdc6bb19ebc96f4bbb734d8672e587768"
UPSTREAM_GDS = "layout/block/v2/cryo_char_block.gds"
MACRO_SIZE_UM = (3048.000, 1700.000)

NORTH_KELVIN_PINS = {"F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD"}
SOUTH_DIGITAL_PINS = {
    *(f"ADDR[{i}]" for i in range(10)),
    "CLK",
    "RST_N",
    "MEAS_EN",
    "RO_EN",
    "RO_READ",
    "RO_OUT",
    "READY",
}


UPSTREAM_SHA256 = {
    "cryo_char_block.gds": "20e91faf803ea60018e2e36d57a3f12ed6f6c6dec5edb2107081d39b5f974a86",
    "cryo_char_block.lef": "34ed578c4ca089970b64a0b02daadb88a01063bed98d0b0c64fbb210a8d9648c",
    "cryo_char_block.lib": "8ba7bcbf17a81dacd0ab63a27d455dadd225c258e4ecc7a936e43dfd44aa0fd6",
    "cryo_char_block.v": "081dea2fb0c93550bd798d59f63577d9ddc3d6e03a7adad625edec61f2fb4007",
    "cryo_char_block.spice": "abc1996c7e63162ef62fe5cb7a1ca4ef6efba46adbf274104c5304a37dddc045",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_raw_bytes(raw_dir: Path, fname: str) -> bytes:
    for candidate in (raw_dir / fname, raw_dir / "layout/block/v2" / fname):
        if candidate.is_file():
            return candidate.read_bytes()
        gz = candidate.with_name(candidate.name + ".gz")
        if gz.is_file():
            return gzip.decompress(gz.read_bytes())
    raise FileNotFoundError(f"Missing {fname} (or .gz) under {raw_dir}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-dir", type=Path, required=True, help="Directory with pinned cryo_char_block v1 artifacts")
    ap.add_argument("--upstream-commit", default=UPSTREAM_COMMIT)
    stored_layout.add_stage_arguments(ap)
    args = ap.parse_args(argv)

    gds_asset = stored_layout.sibling_gds(args, UPSTREAM_GDS, UPSTREAM_SHA256["cryo_char_block.gds"])
    raw_bytes: dict[str, bytes] = {}
    for fname, expected in UPSTREAM_SHA256.items():
        if fname == "cryo_char_block.gds" and gds_asset is not None:
            data = gds_asset.read_bytes()
        else:
            data = load_raw_bytes(args.raw_dir, fname)
        actual = sha256_bytes(data)
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch on {fname}: expected {expected}, got {actual}")
        raw_bytes[fname] = data

    # Everything is staged into a scratch tree and installed only once it is accepted.
    out_root = stored_layout.scratch_root(REPO_ROOT, "ip/cryo_char_block")
    out_dir = out_root / "ip" / "cryo_char_block"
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
    lef_body = raw_lef_text[idx:]
    pin_blocks = re.findall(r"(  PIN (\S+)\n.*?  END \2\n)", lef_body, flags=re.DOTALL)
    ant_by_pin = extract_pin_antenna_lines(ly, top, pin_blocks, SOUTH_DIGITAL_PINS)
    if set(ant_by_pin.keys()) != SOUTH_DIGITAL_PINS:
        raise RuntimeError(f"Expected antenna extraction for 17 South digital pins, got {sorted(ant_by_pin.keys())}")

    def inject_antenna(match: re.Match[str]) -> str:
        pname, pbody = match.group(1), match.group(2)
        if pname in NORTH_KELVIN_PINS:
            if "ANTENNA" in pbody:
                raise RuntimeError(f"Forbidden ANTENNA attribute on North Kelvin pin {pname}")
            return match.group(0)
        if pname not in ant_by_pin:
            return match.group(0)
        plines = [l for l in pbody.splitlines() if "ANTENNA" not in l]
        use_idx = next((i for i, l in enumerate(plines) if "USE SIGNAL" in l), 0)
        for offset, aline in enumerate(ant_by_pin[pname], 1):
            plines.insert(use_idx + offset, aline)
        return f"  PIN {pname}\n" + "\n".join(plines) + f"\n  END {pname}\n"

    patched_lef_body = re.sub(r"  PIN (\S+)\n(.*?)  END \1\n", inject_antenna, lef_body, flags=re.DOTALL)
    # Final safety guard: verify zero ANTENNA lines on the 9 North Kelvin fA measurement pins
    for kpin in NORTH_KELVIN_PINS:
        km = re.search(rf"  PIN {re.escape(kpin)}\n(.*?)  END {re.escape(kpin)}\n", patched_lef_body, flags=re.DOTALL)
        if km and "ANTENNA" in km.group(1):
            raise RuntimeError(f"Safety check failed: ANTENNA found on North Kelvin pin {kpin}")

    lef_header = 'VERSION 5.7 ;\n  NOWIREEXTENSIONATPIN ON ;\n  DIVIDERCHAR "/" ;\n  BUSBITCHARS "[]" ;\n'
    lef_out = out_dir / "lef" / "cryo_char_block.lef"
    lef_out.write_text(lef_header + patched_lef_body, encoding="utf-8")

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
    staged = [f"ip/cryo_char_block/{rel}" for rel in outputs]
    if args.check:
        stored_layout.check_regenerated(REPO_ROOT, out_root, staged, db.__version__)
        print("Regenerated ip/cryo_char_block matches what is recorded:", json.dumps(outputs, indent=2))
        return
    upstream_inputs = {f"layout/block/v2/{fname}": digest for fname, digest in UPSTREAM_SHA256.items()}
    stored_gds = stored_layout.hold_output(
        REPO_ROOT,
        out_root,
        "ip/cryo_char_block/gds/cryo_char_block.gds",
        klayout_version=db.__version__,
        design_revision={"repo": UPSTREAM_REPO, "commit": args.upstream_commit},
        inputs=upstream_inputs,
        checks={
            "upstream_input_sha256_pins": "pass",
            "gds_subcell_prefix": "cryo_char_block__",
            "top_pr_bndry_um": [0.0, 0.0, *MACRO_SIZE_UM],
            "north_kelvin_pins_carry_no_antenna": "pass",
        },
        command=stored_layout.command_line(__file__, args),
        release_asset=args.release_asset,
    )
    prov = {
        "macro": "cryo_char_block",
        "variant": "v2",
        "macro_count": 45,
        "active_code_count": 386,
        "cut_codes": [],
        "upstream_repo": UPSTREAM_REPO,
        "upstream_commit": args.upstream_commit,
        "upstream_pr": 432,
        "size_um": list(MACRO_SIZE_UM),
        "gds_subcell_prefix": "cryo_char_block__",
        "upstream_inputs": {
            "layout/block/v2/cryo_char_block.gds": UPSTREAM_SHA256["cryo_char_block.gds"],
            "layout/block/v2/cryo_char_block.lef": UPSTREAM_SHA256["cryo_char_block.lef"],
            "layout/block/v2/cryo_char_block.lib": UPSTREAM_SHA256["cryo_char_block.lib"],
            "layout/block/v2/cryo_char_block.v": UPSTREAM_SHA256["cryo_char_block.v"],
            "layout/block/v2/cryo_char_block.spice": UPSTREAM_SHA256["cryo_char_block.spice"],
        },
        "generated_outputs_sha256": outputs,
    }
    if stored_gds is not None:
        prov["stored_outputs"] = {"gds/cryo_char_block.gds": stored_gds}
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    stored_layout.install(REPO_ROOT, out_root, [*staged, "ip/cryo_char_block/provenance.json"])
    print("Staged ip/cryo_char_block:", json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
