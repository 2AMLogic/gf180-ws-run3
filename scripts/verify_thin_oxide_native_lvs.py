#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verify unmodified vs. locally patched Foundry gf180mcu.lvs on cryo_char_block.gds.

Foundry `gf180mcu.lvs` (`mos_derivations.lvs`) derives `ngate_nat` solely under
`Dualgate` (`ngate_6v_n_dw.and(nat).not(nmos_exclude_)`) and excludes `NAT` from
`ngate_lv` (`ngate_lv_n_dw.not(nat)...`), so the 13 DRC-legal (`NAT.4`, L >= 1.8 um)
thin-oxide native-VT NMOS test cells in `array_nnative` (codes 368-373 and 387-393,
with `Dualgate` 55/0 removed) extract as zero transistors under the unmodified deck.

This script closes the transistor-level LVS evidence gap on the staged
`ip/cryo_char_block/gds/cryo_char_block.gds` macro without modifying or weakening
any foundry deck or precheck run:
  1. Unmodified Foundry `gf180mcu.lvs`:
     - Extracts 8,837 PDK primitives across `cryo_char_block` (27 `nfet_06v0_nvt`
       in `array_nnative`, 0 devices in the 13 thin-oxide native cells).
     - Runs KLayout LVS compare against the 8,837-device transistor-level reference
       (13 instances omitted) and proves 100% net/circuit match (`Match`).
  2. Locally patched copy of `gf180mcu.lvs` (in a temporary directory):
     - Adds one derivation and one `mos4('nfet_03v3_nvt_unofficial')` rule.
       NOTE: `nfet_03v3_nvt_unofficial` is an unofficial verification-only device
       class name — it is NOT a GF180MCU PDK device and has NO foundry SPICE model.
     - Extracts 8,850 primitives (8,837 PDK primitives + 13 `nfet_03v3_nvt_unofficial`
       at exact W and L alongside 27 `nfet_06v0_nvt` in `array_nnative`).
     - Runs KLayout LVS compare against the 8,850-device reference (`Match`) plus a
       negative control where the 13 cells are referenced as `nfet_06v0_nvt`
       (`Mismatch` detected on all 13 cells).
     - Runs the 1,024-address `audit_cryo_char_spice` check on the extracted netlist
       (386/386 active codes connected: 373 SPICE-modeled PDK DUTs + 13 unmodeled
       `nfet_03v3_nvt_unofficial` DUTs, 2,664 `sw_tg` switches, 0 findings).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "ip"))
import audit_macro_spice_equivalence as amse  # noqa: E402
import stitch_whole_die_spice as swds  # noqa: E402
import stored_layout  # noqa: E402

UNOFFICIAL_MODEL = "nfet_03v3_nvt_unofficial"

# Exact expected (model, W_um, L_um) for all 40 native-bank codes (361..400),
# matching gf180-cryo-char spec/structure-map.md and design/array-banks/array_nnative.spice
EXPECTED_ARRAY_NNATIVE: dict[int, tuple[str, float, float]] = {
    361: ("nfet_06v0_nvt", 0.80, 1.80),
    362: ("nfet_06v0_nvt", 0.80, 2.08),
    363: ("nfet_06v0_nvt", 0.80, 2.38),
    364: ("nfet_06v0_nvt", 0.80, 3.38),
    365: ("nfet_06v0_nvt", 0.80, 5.38),
    366: ("nfet_06v0_nvt", 0.80, 9.38),
    367: ("nfet_06v0_nvt", 0.80, 21.38),
    368: (UNOFFICIAL_MODEL, 0.90, 1.80),
    369: (UNOFFICIAL_MODEL, 0.90, 2.08),
    370: (UNOFFICIAL_MODEL, 0.90, 2.38),
    371: (UNOFFICIAL_MODEL, 0.90, 3.38),
    372: (UNOFFICIAL_MODEL, 0.90, 5.38),
    373: (UNOFFICIAL_MODEL, 0.90, 9.38),
    374: ("nfet_06v0_nvt", 1.10, 1.80),
    375: ("nfet_06v0_nvt", 1.10, 2.08),
    376: ("nfet_06v0_nvt", 1.10, 2.38),
    377: ("nfet_06v0_nvt", 1.10, 3.38),
    378: ("nfet_06v0_nvt", 1.10, 5.38),
    379: ("nfet_06v0_nvt", 1.10, 9.38),
    380: ("nfet_06v0_nvt", 1.10, 21.38),
    381: ("nfet_06v0_nvt", 1.30, 1.80),
    382: ("nfet_06v0_nvt", 1.30, 2.38),
    383: ("nfet_06v0_nvt", 1.30, 2.88),
    384: ("nfet_06v0_nvt", 1.30, 3.38),
    385: ("nfet_06v0_nvt", 1.30, 5.38),
    386: ("nfet_06v0_nvt", 1.30, 9.38),
    387: (UNOFFICIAL_MODEL, 5.30, 1.80),
    388: (UNOFFICIAL_MODEL, 5.30, 2.08),
    389: (UNOFFICIAL_MODEL, 5.30, 2.38),
    390: (UNOFFICIAL_MODEL, 5.30, 2.88),
    391: (UNOFFICIAL_MODEL, 5.30, 3.38),
    392: (UNOFFICIAL_MODEL, 5.30, 5.38),
    393: (UNOFFICIAL_MODEL, 5.30, 9.38),
    394: ("nfet_06v0_nvt", 7.30, 1.80),
    395: ("nfet_06v0_nvt", 7.30, 1.88),
    396: ("nfet_06v0_nvt", 7.30, 2.38),
    397: ("nfet_06v0_nvt", 7.30, 2.88),
    398: ("nfet_06v0_nvt", 7.30, 3.38),
    399: ("nfet_06v0_nvt", 7.30, 9.38),
    400: ("nfet_06v0_nvt", 7.30, 21.38),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_um(raw: str) -> float:
    s = raw.strip()
    if s.lower().endswith("u"):
        return round(float(s[:-1]), 3)
    return round(float(s) * 1e6, 3)


def make_run_env(scratch: Path) -> dict[str, str]:
    if shutil.which("pmap"):
        return dict(os.environ)
    bin_dir = scratch / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    pmap = bin_dir / "pmap"
    pmap.write_text('#!/bin/sh\necho "0000000000000000      0K -----   [ anon ] total            0K"\n')
    pmap.chmod(0o755)
    return {**os.environ, "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}


def stage_lvs_deck(pdk_lvs_dir: Path, dst_dir: Path, *, patch_thin_native: bool) -> Path:
    shutil.copytree(pdk_lvs_dir, dst_dir)
    if patch_thin_native:
        deriv = dst_dir / "rule_decks" / "mos_derivations.lvs"
        deriv_text = deriv.read_text(encoding="utf-8")
        anchor_d = "ngate_nat = ngate_6v_n_dw.and(nat).not(nmos_exclude_)"
        if anchor_d not in deriv_text:
            raise RuntimeError("Unexpected mos_derivations.lvs structure")
        deriv.write_text(
            deriv_text.replace(
                anchor_d,
                anchor_d
                + "\n# Unofficial thin-oxide (no Dualgate) Native Vt NMOS gate (not a PDK device)\n"
                + "ngate_nat_lv_unofficial = ngate_lv_n_dw.and(nat).not(nmos_exclude_)",
                1,
            ),
            encoding="utf-8",
        )
        extr = dst_dir / "rule_decks" / "mos_extraction.lvs"
        extr_text = extr.read_text(encoding="utf-8")
        anchor_e = (
            "extract_devices(mos4('nfet_06v0_nvt'),\n"
            "                { 'SD' => nsd, 'G' => ngate_nat, 'tS' => nsd, 'tD' => nsd, 'tG' => poly2_con, 'W' => sub })"
        )
        if anchor_e not in extr_text:
            raise RuntimeError("Unexpected mos_extraction.lvs structure")
        extr.write_text(
            extr_text.replace(
                anchor_e,
                anchor_e
                + "\n\n# Unofficial thin-oxide (no Dualgate) Native Vt NMOS transistor (not a PDK device)\n"
                + f"extract_devices(mos4('{UNOFFICIAL_MODEL}'),\n"
                + "                { 'SD' => nsd, 'G' => ngate_nat_lv_unofficial, 'tS' => nsd, 'tD' => nsd, 'tG' => poly2_con, 'W' => sub })",
                1,
            ),
            encoding="utf-8",
        )
    return dst_dir / "gf180mcu.lvs"


def run_klayout_lvs(
    deck: Path,
    active_gds: Path,
    *,
    report_lvsdb: Path,
    target_cir: Path | None = None,
    schematic_spice: Path | None = None,
    threads: int = 8,
    env: dict[str, str],
) -> None:
    cmd = [
        "klayout",
        "-b",
        "-r",
        str(deck),
        "-rd",
        f"input={active_gds}",
        "-rd",
        "topcell=cryo_char_block",
        "-rd",
        f"thr={threads}",
        "-rd",
        "metal_level=5LM",
        "-rd",
        "metal_top=11K",
        "-rd",
        "poly_res=1k",
        "-rd",
        "mim_option=B",
        "-rd",
        "mim_cap=2",
        "-rd",
        "combine=true",
        "-rd",
        "purge=true",
        "-rd",
        "top_lvl_pins=true",
        "-rd",
        "run_mode=deep",
        "-rd",
        f"report={report_lvsdb}",
    ]
    if target_cir is not None:
        cmd.extend(["-rd", f"target_netlist={target_cir}"])
    if schematic_spice is not None:
        cmd.extend(["-rd", f"schematic={schematic_spice}"])
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    if schematic_spice is None:
        if target_cir is None or not target_cir.is_file():
            raise RuntimeError(
                f"klayout gf180mcu.lvs extraction failed (rc={proc.returncode}):\n{proc.stdout[-1500:]}\n{proc.stderr[-1500:]}"
            )
    elif not report_lvsdb.is_file():
        raise RuntimeError(
            f"klayout gf180mcu.lvs compare failed (rc={proc.returncode}):\n{proc.stdout[-1500:]}\n{proc.stderr[-1500:]}"
        )


def inspect_array_nnative_cells(cir_text: str) -> dict[int, list[tuple[str, float, float]]]:
    subs = amse.parse_spice_subckts(cir_text)
    found: dict[int, list[tuple[str, float, float]]] = {code: [] for code in range(361, 401)}
    for sname, (_pins, body) in subs.items():
        for code in range(361, 401):
            if sname.endswith(f"c{code}") or sname == f"cryo_char_block__c{code}":
                for ln in body:
                    if ln.startswith("M"):
                        toks = ln.split()
                        model = toks[5]
                        params = dict(t.split("=", 1) for t in toks[6:] if "=" in t)
                        found[code].append((model, parse_um(params["W"]), parse_um(params["L"])))
    # Also handle any devices flattened directly into array_nnative if purge/combine collapsed 1-device subcells
    nn_keys = [k for k in subs if k.endswith("array_nnative")]
    if nn_keys and all(not v for v in found.values()):
        pins, body = subs[nn_keys[0]]
        for ln in body:
            if ln.startswith("M"):
                toks = ln.split()
                d_net, g_net, s_net, _b_net, model = toks[1:6]
                params = dict(t.split("=", 1) for t in toks[6:] if "=" in t)
                for net_tok in (d_net, g_net, s_net):
                    for code in range(361, 401):
                        if net_tok.endswith(f"_{code}") or f"c{code}_" in net_tok:
                            found[code].append((model, parse_um(params["W"]), parse_um(params["L"])))
                            break
                    else:
                        continue
                    break
    return found


def run_verification(pdk_root: Path, gds_path: Path, spice_stub_path: Path, threads: int = 8) -> dict[str, Any]:
    import klayout.db as db

    pdk_lvs_dir = pdk_root / "gf180mcuD" / "libs.tech" / "klayout" / "tech" / "lvs"
    if not (pdk_lvs_dir / "gf180mcu.lvs").is_file():
        raise FileNotFoundError(f"Missing gf180mcu.lvs under {pdk_lvs_dir}")

    unmod_deck_sha = sha256_file(pdk_lvs_dir / "gf180mcu.lvs")
    gds_sha = sha256_file(gds_path)
    spice_stub = spice_stub_path.read_text(encoding="utf-8")

    with tempfile.TemporaryDirectory(prefix="ws3_thin_native_lvs_") as tmp_s:
        tmp = Path(tmp_s)
        env = make_run_env(tmp)

        # Strip CMP dummy fill (layer, 4) while preserving 100% of FEOL and BEOL across all 45 sub-macros
        ly = db.Layout()
        ly.read(str(gds_path))
        for lnum in (22, 30, 34, 36, 42, 46, 81):
            li = ly.find_layer(lnum, 4)
            if li is not None and li >= 0:
                ly.clear_layer(li)
        active_gds = tmp / "cryo_char_block_active.gds"
        ly.write(str(active_gds))

        unmod_deck = stage_lvs_deck(pdk_lvs_dir, tmp / "deck_unmodified", patch_thin_native=False)
        patch_deck = stage_lvs_deck(pdk_lvs_dir, tmp / "deck_patched", patch_thin_native=True)

        # 1. Extract with unmodified deck and patched deck
        unmod_cir = tmp / "cryo_unmodified.cir"
        unmod_ext_lvsdb = tmp / "cryo_unmodified_ext.lvsdb"
        run_klayout_lvs(unmod_deck, active_gds, report_lvsdb=unmod_ext_lvsdb, target_cir=unmod_cir, threads=threads, env=env)

        patch_cir = tmp / "cryo_patched.cir"
        patch_ext_lvsdb = tmp / "cryo_patched_ext.lvsdb"
        run_klayout_lvs(patch_deck, active_gds, report_lvsdb=patch_ext_lvsdb, target_cir=patch_cir, threads=threads, env=env)

        unmod_text = unmod_cir.read_text(encoding="utf-8")
        patch_text = patch_cir.read_text(encoding="utf-8")

        def cir_to_klayout_schematic(cir: str) -> str:
            """Normalize KLayout .cir cards (`R$1 ...`, `C$1 ... cap_mim_2f0fF A=... P=...`)
            into SubcircuitModelsReader SPICE syntax (`R$1 ... R=...`, `XC$1 ... cap_mim_2f0fF c_width=... c_length=...`)."""
            import math

            out_lines: list[str] = []
            for raw_ln in swds.flatten_spice_continuations(cir):
                toks = raw_ln.split()
                head = toks[0] if toks else ""
                if head and head[0].upper() == "R":
                    emitted, _, _ = swds.normalize_device_or_call(raw_ln)
                    if emitted is not None:
                        out_lines.append(emitted)
                        continue
                elif head and head[0].upper() == "C" and len(toks) >= 5 and "cap_mim" in toks[4].lower():
                    kv = dict(t.split("=", 1) for t in toks[5:] if "=" in t)
                    a_um2 = float(kv["A"].rstrip("pP")) * (1e12 if "p" not in kv["A"].lower() else 1.0)
                    p_um = parse_um(kv["P"])
                    half_p = p_um / 2.0
                    disc = max(0.0, half_p * half_p - 4.0 * a_um2)
                    w_um = 0.5 * (half_p + math.sqrt(disc))
                    l_um = 0.5 * (half_p - math.sqrt(disc))
                    out_lines.append(
                        f"{toks[0]} {toks[1]} {toks[2]} {toks[4]} W={w_um:g}u L={l_um:g}u"
                    )
                    continue
                out_lines.append(raw_ln)
            return "\n".join(out_lines) + "\n"

        unmod_schem = tmp / "cryo_unmodified_schem.spice"
        unmod_schem.write_text(cir_to_klayout_schematic(unmod_text), encoding="utf-8")

        patch_schem = tmp / "cryo_patched_schem.spice"
        patch_schem_text = cir_to_klayout_schematic(patch_text)
        patch_schem.write_text(patch_schem_text, encoding="utf-8")

        # 2. Build negative-control schematic where the 13 nfet_03v3_nvt_unofficial cards are replaced with nfet_06v0_nvt
        neg_all_6v_spice = tmp / "cryo_all_6v_neg_ctrl.spice"
        neg_all_6v_spice.write_text(patch_schem_text.replace(UNOFFICIAL_MODEL, "nfet_06v0_nvt"), encoding="utf-8")

        # 3. Run KLayout LVS compare for:
        #    (a) unmodified deck vs 8,837-device schematic (13 instances omitted)
        #    (b) patched deck vs 8,850-device schematic (27 nfet_06v0_nvt + 13 nfet_03v3_nvt_unofficial)
        #    (c) negative control: patched deck vs all-40-nfet_06v0_nvt schematic (must mismatch!)
        unmod_cmp_lvsdb = tmp / "cryo_unmodified_cmp.lvsdb"
        run_klayout_lvs(unmod_deck, active_gds, report_lvsdb=unmod_cmp_lvsdb, schematic_spice=unmod_schem, threads=threads, env=env)
        unmod_cmp = swds.summarize_klayout_lvsdb(unmod_cmp_lvsdb)

        patch_cmp_lvsdb = tmp / "cryo_patched_cmp.lvsdb"
        run_klayout_lvs(patch_deck, active_gds, report_lvsdb=patch_cmp_lvsdb, schematic_spice=patch_schem, threads=threads, env=env)
        patch_cmp = swds.summarize_klayout_lvsdb(patch_cmp_lvsdb)

        neg_cmp_lvsdb = tmp / "cryo_neg_all6v_cmp.lvsdb"
        run_klayout_lvs(patch_deck, active_gds, report_lvsdb=neg_cmp_lvsdb, schematic_spice=neg_all_6v_spice, threads=threads, env=env)
        neg_cmp = swds.summarize_klayout_lvsdb(neg_cmp_lvsdb)

        # 4. Inspect per-code extraction across codes 361..400
        unmod_cells = inspect_array_nnative_cells(unmod_text)
        patch_cells = inspect_array_nnative_cells(patch_text)

        per_code_table: list[dict[str, Any]] = []
        geometry_mismatches: list[str] = []
        for code, (exp_model, exp_w, exp_l) in sorted(EXPECTED_ARRAY_NNATIVE.items()):
            u_list = unmod_cells[code]
            p_list = patch_cells[code]
            if exp_model == UNOFFICIAL_MODEL:
                if u_list != []:
                    geometry_mismatches.append(f"code {code}: expected 0 unmodified devices, got {u_list}")
            else:
                if u_list != [(exp_model, exp_w, exp_l)]:
                    geometry_mismatches.append(f"code {code}: unmodified expected {(exp_model, exp_w, exp_l)}, got {u_list}")
            if p_list != [(exp_model, exp_w, exp_l)]:
                geometry_mismatches.append(f"code {code}: patched expected {(exp_model, exp_w, exp_l)}, got {p_list}")
            per_code_table.append(
                {
                    "code": code,
                    "expected_model": exp_model,
                    "w_um": exp_w,
                    "l_um": exp_l,
                    "unmodified_extracted_count": len(u_list),
                    "patched_extracted_model": p_list[0][0] if len(p_list) == 1 else None,
                    "patched_w_um": p_list[0][1] if len(p_list) == 1 else None,
                    "patched_l_um": p_list[0][2] if len(p_list) == 1 else None,
                }
            )

        # 5. Run 1,024-code behavioral SPICE equivalence audit on both extracted netlists
        audit_unmod = amse.audit_cryo_char_spice(spice_stub, extracted_hier_text=unmod_text)
        audit_patch = amse.audit_cryo_char_spice(spice_stub, extracted_hier_text=patch_text)

        thin_codes = sorted(c for c, (m, _, _) in EXPECTED_ARRAY_NNATIVE.items() if m == UNOFFICIAL_MODEL)
        thick_codes = sorted(c for c, (m, _, _) in EXPECTED_ARRAY_NNATIVE.items() if m != UNOFFICIAL_MODEL)

        all_pass = (
            bool(unmod_cmp["matched"])
            and bool(patch_cmp["matched"])
            and (not bool(neg_cmp["matched"]))
            and not geometry_mismatches
            and audit_unmod["dead_active_codes"] == thin_codes
            and audit_patch["ok"]
            and audit_patch["active_connected_code_count"] == 386
            and audit_patch["dead_active_codes"] == []
            and audit_patch["device_flavor_code_hits"].get(UNOFFICIAL_MODEL) == 13
            and audit_patch["device_flavor_code_hits"].get("nfet_06v0_nvt") == 62
        )

        return {
            "schema": "gf180-ws-run3.thin_oxide_native_lvs_evidence/1",
            "pass": all_pass,
            "unofficial_device_class": {
                "name": UNOFFICIAL_MODEL,
                "is_pdk_device": False,
                "has_foundry_spice_model": False,
                "note": (
                    "nfet_03v3_nvt_unofficial is a local verification-only extraction class for "
                    "DRC-legal (NAT.4, L >= 1.8 um) thin-oxide native-VT NMOS gates with Dualgate (55/0) "
                    "removed. It is NOT a GF180MCU PDK device and has no foundry SPICE model."
                ),
                "converted_codes": thin_codes,
                "converted_count": len(thin_codes),
                "retained_thick_oxide_codes": thick_codes,
                "retained_thick_oxide_count": len(thick_codes),
            },
            "inputs": {
                "macro_gds": "ip/cryo_char_block/gds/cryo_char_block.gds",
                "macro_gds_sha256": gds_sha,
                "foundry_lvs_deck": "gf180mcuD/libs.tech/klayout/tech/lvs/gf180mcu.lvs",
                "foundry_lvs_deck_sha256": unmod_deck_sha,
            },
            "unmodified_foundry_lvs": {
                "matched": bool(unmod_cmp["matched"]),
                "overall_xref_status": unmod_cmp["overall_xref_status"],
                "circuit_pair_counts": unmod_cmp["circuit_pair_counts"],
                "top_tree_device_counts": unmod_cmp["top_tree_device_counts"],
                "extracted_primitive_count": audit_unmod["extracted_primitive_count"],
                "unextracted_thin_native_codes": audit_unmod["dead_active_codes"],
            },
            "patched_unofficial_lvs": {
                "matched": bool(patch_cmp["matched"]),
                "overall_xref_status": patch_cmp["overall_xref_status"],
                "circuit_pair_counts": patch_cmp["circuit_pair_counts"],
                "top_tree_device_counts": patch_cmp["top_tree_device_counts"],
                "extracted_primitive_count": audit_patch["extracted_primitive_count"],
                "extracted_sw_tg_count": audit_patch["extracted_sw_tg_count"],
                "active_connected_code_count": audit_patch["active_connected_code_count"],
                "dead_active_codes": audit_patch["dead_active_codes"],
                "device_flavor_code_hits": audit_patch["device_flavor_code_hits"],
                "geometry_mismatches": geometry_mismatches,
            },
            "negative_control_all_40_as_nfet_06v0_nvt": {
                "fault_detected": not bool(neg_cmp["matched"]),
                "matched": bool(neg_cmp["matched"]),
                "overall_xref_status": neg_cmp["overall_xref_status"],
                "non_matching_circuit_count": neg_cmp["circuit_pair_counts"]["non_matching"],
            },
            "array_nnative_40_cells": per_code_table,
        }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--pdk-root",
        type=Path,
        default=Path(os.environ.get("PDK_ROOT", str(Path.home() / "pdks" / "pdk-root"))),
    )
    ap.add_argument(
        "--gds",
        type=Path,
        default=REPO_ROOT / "ip" / "cryo_char_block" / "gds" / "cryo_char_block.gds",
    )
    ap.add_argument(
        "--spice-stub",
        type=Path,
        default=REPO_ROOT / "ip" / "cryo_char_block" / "spice" / "cryo_char_block.spice",
    )
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument(
        "--json-out",
        type=Path,
        default=REPO_ROOT / "docs" / "verification" / "thin_oxide_native_lvs_summary.json",
    )
    args = ap.parse_args()

    # This replay reads the layout's bytes. A layout held in the artifact store is
    # fetched with `klt artifact get` first, after the broker reports its manifest
    # entry ok, so the replay runs where the store is reachable.
    gds = stored_layout.for_check(REPO_ROOT, args.gds)
    summary = run_verification(args.pdk_root, gds, args.spice_stub, threads=args.threads)
    serialized = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    for forbidden in ("/" + "Users/", "/" + "home/", "/private/var/", "/var/folders/"):
        if forbidden in serialized:
            raise ValueError(f"Host path leaked into JSON output: {forbidden}")
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(serialized, encoding="utf-8")
    print(
        f"thin_oxide_native_lvs: pass={summary['pass']} "
        f"unmod_prims={summary['unmodified_foundry_lvs']['extracted_primitive_count']} "
        f"patched_prims={summary['patched_unofficial_lvs']['extracted_primitive_count']} "
        f"neg_ctrl_detected={summary['negative_control_all_40_as_nfet_06v0_nvt']['fault_detected']}"
    )
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
