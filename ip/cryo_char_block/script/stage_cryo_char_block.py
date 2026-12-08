#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage pinned P2a `gf180-cryo-char` (`cryo_char_block` v2, 3048 x 1700 um, 45/45 macros) views.

Source repository: https://github.com/2AMLogic/gf180-cryo-char
Pinned commit:     f3d0bee070de6f9f9bcf402341814cbbe6b83272 (PR #432 merged to main: sw_bank_26 MOScap routing + ADDR=511 4-wire Kelvin cal short)

Safety & physical signoff invariants:
  1. Verifies exact SHA-256 digests of all 5 upstream `layout/block/v2/cryo_char_block.*` views.
  2. Prefixes all non-top GDS subcells (`cryo_char_block__*`) so subcell definitions never
     collide during `chip_top` KLayout/Magic stream-out.
  3. Ensures top cell `cryo_char_block` carries an explicit `(0, 0)` `PR_bndry` rectangle
     `(0, 0 .. 3048.0, 1700.0)` matching LEF `SIZE` (required by Magic `56-magic-streamout`).
  4. Strips conflicting `UNITS DATABASE MICRONS 1000` header from LEF so OpenROAD TechLEF
     (`DATABASE MICRONS 2000`) merges cleanly.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import shutil
from pathlib import Path

import klayout.db as db

REPO_ROOT = Path(__file__).resolve().parents[3]
UPSTREAM_REPO = "https://github.com/2AMLogic/gf180-cryo-char"
UPSTREAM_COMMIT = "f3d0bee070de6f9f9bcf402341814cbbe6b83272"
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


def extract_pin_antenna_lines(ly: db.Layout, top: db.Cell, raw_lef_body: str, active_pins: set[str]) -> dict[str, list[str]]:
    """Extract foundry-rule-exact per-layer LEF 5.7 antenna attributes from GDS for digital pins."""
    dbu = ly.dbu

    def reg(layer: int, dt: int) -> db.Region:
        li = ly.find_layer(layer, dt)
        return db.Region() if (li is None or li < 0) else db.Region(top.begin_shapes_rec(li)).merged()

    comp, nwell = reg(22, 0), reg(21, 0)
    poly2, nplus, pplus, res_mk, contact = reg(30, 0), reg(32, 0), reg(31, 0), reg(110, 5), reg(33, 0)
    metals = {1: reg(34, 0), 2: reg(36, 0), 3: reg(42, 0), 4: reg(46, 0), 5: reg(81, 0)}
    vias = {1: reg(35, 0), 2: reg(38, 0), 3: reg(40, 0), 4: reg(41, 0)}

    tgate = (poly2 & comp) - res_mk
    n_diode = ((comp & nplus) - poly2) - nwell
    p_diode = ((comp & pplus) - poly2) & nwell

    def trace_level(seed_reg: db.Region, seed_lvl: int, max_lvl: int) -> tuple[float, float, float, float]:
        cur_m = {lvl: db.Region() for lvl in range(1, 6)}
        cur_v = {lvl: db.Region() for lvl in range(1, 5)}
        cur_con = db.Region()
        cur_poly = db.Region()
        cur_m[seed_lvl] = metals[seed_lvl].interacting(seed_reg)
        changed = True
        while changed:
            changed = False
            for lo in range(1, max_lvl):
                hi = lo + 1
                if not cur_m[lo].is_empty():
                    vh = vias[lo].interacting(cur_m[lo])
                    if vh.count() > cur_v[lo].count():
                        cur_v[lo] = vh
                        changed = True
                    mh = metals[hi].interacting(cur_v[lo])
                    if mh.count() > cur_m[hi].count():
                        cur_m[hi] = (cur_m[hi] + mh).merged()
                        changed = True
                if not cur_m[hi].is_empty():
                    vh = vias[lo].interacting(cur_m[hi])
                    if vh.count() > cur_v[lo].count():
                        cur_v[lo] = vh
                        changed = True
                    ml = metals[lo].interacting(cur_v[lo])
                    if ml.count() > cur_m[lo].count():
                        cur_m[lo] = (cur_m[lo] + ml).merged()
                        changed = True
            if not cur_m[1].is_empty():
                ch = contact.interacting(cur_m[1])
                if ch.count() > cur_con.count():
                    cur_con = ch
                    changed = True
                ph = poly2.interacting(cur_con)
                if ph.count() > cur_poly.count():
                    cur_poly = (cur_poly + ph).merged()
                    changed = True
                ch2 = contact.interacting(cur_poly)
                if ch2.count() > cur_con.count():
                    cur_con = ch2
                    m1h = metals[1].interacting(cur_con)
                    if m1h.count() > cur_m[1].count():
                        cur_m[1] = (cur_m[1] + m1h).merged()
                    changed = True
        g_area = tgate.interacting(cur_poly).area() * (dbu ** 2)
        d_area = (n_diode.interacting(cur_con).area() + p_diode.interacting(cur_con).area()) * (dbu ** 2)
        thick = 1.19 if max_lvl == 5 else 0.54
        m_side = sum(p.perimeter() for p in cur_m[max_lvl].each()) * dbu * thick
        v_cut = (vias[max_lvl].interacting(cur_m[max_lvl]).area() * (dbu ** 2)) if max_lvl in vias else 0.0
        return g_area, d_area, m_side, v_cut

    out: dict[str, list[str]] = {}
    for m in re.finditer(r"  PIN (\S+)\n(.*?)  END \1\n", raw_lef_body, flags=re.DOTALL):
        pname, body = m.group(1), m.group(2)
        if pname not in active_pins:
            continue
        lm = re.search(r"LAYER\s+Metal(\d)", body)
        rm = re.search(r"RECT\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", body)
        if not lm or not rm:
            raise RuntimeError(f"Could not parse Metal layer/RECT for pin {pname}")
        p_lvl = int(lm.group(1))
        x0, y0, x1, y1 = (round(float(v) / dbu) for v in rm.groups())
        seed = db.Region(db.Box(x0, y0, x1, y1))

        lines: list[str] = []
        prev_g = 0.0
        prev_d = 0.0
        for lvl in range(p_lvl, 6):
            ga, da, m_side, v_cut = trace_level(seed, p_lvl, lvl)
            if m_side > 1e-6:
                lines.append(f"    ANTENNAPARTIALMETALSIDEAREA {m_side:.6f} LAYER Metal{lvl} ;")
            if v_cut > 1e-6:
                lines.append(f"    ANTENNAPARTIALCUTAREA {v_cut:.6f} LAYER Via{lvl} ;")
            if ga > 1e-6 and abs(ga - prev_g) > 1e-6:
                lines.append(f"    ANTENNAGATEAREA {ga:.6f} LAYER Metal{lvl} ;")
                prev_g = ga
            if da > 1e-6 and abs(da - prev_d) > 1e-6:
                lines.append(f"    ANTENNADIFFAREA {da:.6f} LAYER Metal{lvl} ;")
                prev_d = da
        out[pname] = lines
    return out

UPSTREAM_SHA256 = {
    "cryo_char_block.gds": "9601b6db90c2c8dc896867b2029e8ad247b8854deeb2870ea178b0f9183d6ea9",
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
    lef_body = raw_lef_text[idx:]
    ant_by_pin = extract_pin_antenna_lines(ly, top, lef_body, SOUTH_DIGITAL_PINS)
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
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    print("Staged ip/cryo_char_block:", json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
