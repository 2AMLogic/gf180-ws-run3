#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Whole-Die Physical Silicon ERC, High-Current EM, 4-Wire Kelvin & Well-Tap Auditor (Track 3).

Runs directly on certified whole-die GDSII (`chip_top.gds` for Slot A and Slot B)
or synthetic micro-GDSII regression fixtures using KLayout's `klayout.db` engine
(targeted layer filtering + top-level macro blackboxing, ~15-20 s per 180 MB die):

  1. High-Current Pulse & Power Path Bottleneck Audit (`VPROG`, `VPP`, `VDDH_I..III`,
     `PUMP_OUT`, `BLG_I_MON`, `BLG_II`, `BLG_III`, plus `efuse_otp_array.VSS` return):
     - Measures minimum physical metal strap width (`um` + `(x, y)` coordinates)
       and minimum parallel via-cut count per transition cluster across `Metal1..5`
       and `Via1..4`.
     - Computes end-to-end series resistance (`Ohm`), IR drop (`V`), and peak
       current density (`mA/um` and `mA/via`) against GF180MCU 5LM (11 kA Metal5)
       DC and short-pulse electromigration limits.
  2. Top-Level 4-Wire Kelvin Separation & Crosstalk Audit (`F1..F4`, `S1..S4`, `GUARD`):
     - Extracts top-level BEOL nets (outside macro interiors) to prove zero
       `F_k <-> S_k` shorts in die/padring routing and independent 1-to-1 arrival
       at every placed 4-wire Kelvin macro boundary.
     - Quantifies minimum Euclidean separation (`um`) and parallel coupling run
       length (`< 5 um` same-layer / `< 10 um` cross-layer) between digital/HV
       aggressors (`CLK`, `RO_OUT`, `SPI_*`, `VPP`, `VPROG`, `PUMP_OUT`, `BLG_*`)
       and `< 20 fA` `S1..S4` sense trunks.
  3. Full-Die `NWELL` / `DNWELL` / Isolated-`LVPWELL` Well-Tap Audit:
     - Verifies zero `NWELL (21/0)`, `DNWELL (12/0)`, or isolated `LVPWELL (204/0)`
       pockets lack an active `NTAP` / `PTAP` contact across `chip_top.gds`.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PAD_CSV = REPO_ROOT / "floorplan" / "pads.csv"

METAL_LAYERS: dict[tuple[int, int], str] = {
    (34, 0): "Metal1",
    (36, 0): "Metal2",
    (42, 0): "Metal3",
    (46, 0): "Metal4",
    (81, 0): "Metal5",
}
LEF_TO_GDS: dict[str, tuple[int, int]] = {v: k for k, v in METAL_LAYERS.items()}

VIA_STACK: tuple[tuple[tuple[int, int], tuple[int, int], tuple[int, int], str], ...] = (
    ((34, 0), (35, 0), (36, 0), "Via1"),
    ((36, 0), (38, 0), (42, 0), "Via2"),
    ((42, 0), (40, 0), (46, 0), "Via3"),
    ((46, 0), (41, 0), (81, 0), "Via4"),
)

# GF180MCU 5LM (11 kA Metal5) nominal sheet/via resistances and 110 C EM limits
GF180_SHEET_R_OHM_PER_SQ: dict[str, float] = {
    "Metal1": 0.090,
    "Metal2": 0.090,
    "Metal3": 0.090,
    "Metal4": 0.090,
    "Metal5": 0.040,
}
GF180_VIA_R_OHM: dict[str, float] = {
    "Via1": 4.5,
    "Via2": 4.5,
    "Via3": 4.5,
    "Via4": 4.5,
}
GF180_METAL_DC_EM_MA_PER_UM: dict[str, float] = {
    "Metal1": 1.0,
    "Metal2": 1.0,
    "Metal3": 1.0,
    "Metal4": 1.0,
    "Metal5": 2.4,
}
GF180_VIA_DC_EM_MA_PER_CUT: dict[str, float] = {
    "Via1": 0.40,
    "Via2": 0.40,
    "Via3": 0.40,
    "Via4": 0.60,
}

# Target operating currents & budgets for high-current / HV nets
# (pulse_factor=3.0 reflects single-shot <= 10 us pulse EM allowance vs continuous DC)
HIGH_CURRENT_SPECS: dict[str, dict[str, Any]] = {
    "VPROG": {
        "target_current_ma": 30.0,
        "max_ir_drop_v": 0.50,
        "pulse_em_factor": 3.0,
        "role": "eFuse 30 mA 10 us silicide blow pulse supply",
    },
    "VPP": {
        "target_current_ma": 1.13,
        "unballasted_pulse_ma": 10.0,
        "max_ir_drop_v": 0.50,
        "pulse_em_factor": 3.0,
        "role": "Antifuse VPP (1.13 mA via internal 7.5 kOhm RRB ballast; 10 mA if unballasted)",
    },
    "PUMP_OUT": {
        "target_current_ma": 0.66,
        "max_ir_drop_v": 0.25,
        "pulse_em_factor": 1.0,
        "role": "5 V charge-pump output & 64-step DC load monitor (0.66 mA @ code 63)",
    },
    "VDDH_I": {
        "target_current_ma": 1.13,
        "max_ir_drop_v": 0.50,
        "pulse_em_factor": 3.0,
        "role": "Antifuse Region I HV rail",
    },
    "VDDH_II": {
        "target_current_ma": 1.13,
        "max_ir_drop_v": 0.50,
        "pulse_em_factor": 3.0,
        "role": "Antifuse Region II HV rail",
    },
    "VDDH_III": {
        "target_current_ma": 1.13,
        "max_ir_drop_v": 0.50,
        "pulse_em_factor": 3.0,
        "role": "Antifuse Region III HV rail",
    },
    "BLG_I_MON": {
        "target_current_ma": 1.13,
        "unballasted_pulse_ma": 10.0,
        "max_ir_drop_v": 0.50,
        "pulse_em_factor": 3.0,
        "role": "Antifuse Region I bitline monitor / external SMU port",
    },
    "BLG_II": {
        "target_current_ma": 1.13,
        "unballasted_pulse_ma": 10.0,
        "max_ir_drop_v": 0.50,
        "pulse_em_factor": 3.0,
        "role": "Antifuse Region II bitline external SMU port",
    },
    "BLG_III": {
        "target_current_ma": 1.13,
        "unballasted_pulse_ma": 10.0,
        "max_ir_drop_v": 0.50,
        "pulse_em_factor": 3.0,
        "role": "Antifuse Region III bitline external SMU port",
    },
}

CORE_MACROS = frozenset(
    {
        "cryo_char_block",
        "yield_mismatch_char_block",
        "rf_char_block",
        "antifuse_macro",
        "efuse_otp_array",
        "efuse_otp_ctrl",
        "charge_pump_5v_compact_macro",
        "charge_pump_load_macro",
        "current_adc_macro",
        "trng_entropy_macro",
    }
)
DUMMY_FILL_CELLS = frozenset(
    {
        "COMP_FILL",
        "POLY2_FILL",
        "METAL1_FILL",
        "METAL2_FILL",
        "METAL3_FILL",
        "METAL4_FILL",
        "METAL5_FILL",
    }
)
ARTWORK_CELLS = frozenset(
    {
        "sealring",
        "gf180mcu_ws_ip__qrcode_id",
        "gf180mcu_ws_ip__shuttle_id",
        "gf180mcu_ws_ip__project_id",
        "gf180mcu_ws_ip__marker",
        "gf180mcu_ws_ip__logo",
        "gf180_chip_art__wafer_space_140",
        "gf180_chip_art__wafer_space_171",
        "gf180_chip_art__corner_swatch",
        "gf180_chip_art__owl_140",
        "gf180_chip_art__owl_166",
    }
)


def evaluate_em_and_ir_budget(
    *,
    net_name: str,
    metal_segments: dict[str, dict[str, Any]],
    via_transitions: dict[str, dict[str, Any]],
    target_current_ma: float,
    max_ir_drop_v: float,
    pulse_em_factor: float = 1.0,
    unballasted_pulse_ma: float | None = None,
) -> dict[str, Any]:
    """Pure-Python analytical EM + series-resistance IR-drop evaluator for a traced BEOL net."""
    findings: list[str] = []
    warnings: list[str] = []

    total_r_ohm = 0.0
    worst_metal_ratio = 0.0
    worst_metal_detail: dict[str, Any] = {}

    for mname, seg in sorted(metal_segments.items()):
        min_w = float(seg["min_width_um"])
        area = float(seg["area_um2"])
        est_len = area / max(min_w, 1e-3)
        squares = est_len / max(min_w, 1e-3)
        r_seg = squares * GF180_SHEET_R_OHM_PER_SQ[mname]
        total_r_ohm += r_seg

        j_ma_per_um = target_current_ma / max(min_w, 1e-3)
        dc_lim = GF180_METAL_DC_EM_MA_PER_UM[mname]
        eff_lim = dc_lim * pulse_em_factor
        ratio_dc = j_ma_per_um / dc_lim
        if ratio_dc > worst_metal_ratio:
            worst_metal_ratio = ratio_dc
            worst_metal_detail = {
                "layer": mname,
                "min_width_um": round(min_w, 3),
                "location_um": seg.get("min_width_loc_um"),
                "current_density_ma_per_um": round(j_ma_per_um, 3),
                "dc_limit_ma_per_um": dc_lim,
                "dc_ratio": round(ratio_dc, 2),
            }
        if j_ma_per_um > eff_lim:
            findings.append(
                f"{net_name} {mname} minW={min_w:.3f} um @ {seg.get('min_width_loc_um')} "
                f"carries {j_ma_per_um:.2f} mA/um ({ratio_dc:.1f}x DC EM limit, "
                f">{eff_lim:.2f} mA/um allowed)"
            )

    worst_via_ratio = 0.0
    worst_via_detail: dict[str, Any] = {}
    for vname, vinfo in sorted(via_transitions.items()):
        min_cuts = int(vinfo["min_cluster_cuts"])
        n_clusters = int(vinfo.get("cluster_count", 1))
        # Series transition clusters add R_via / cuts
        r_via = n_clusters * (GF180_VIA_R_OHM[vname] / max(min_cuts, 1))
        total_r_ohm += r_via

        i_per_via = target_current_ma / max(min_cuts, 1)
        dc_lim = GF180_VIA_DC_EM_MA_PER_CUT[vname]
        eff_lim = dc_lim * pulse_em_factor
        ratio_dc = i_per_via / dc_lim
        if ratio_dc > worst_via_ratio:
            worst_via_ratio = ratio_dc
            worst_via_detail = {
                "via_layer": vname,
                "min_cluster_cuts": min_cuts,
                "location_um": vinfo.get("min_cluster_loc_um"),
                "current_ma_per_via": round(i_per_via, 3),
                "dc_limit_ma_per_via": dc_lim,
                "dc_ratio": round(ratio_dc, 2),
            }
        if i_per_via > eff_lim:
            findings.append(
                f"{net_name} {vname} bottleneck has {min_cuts} cut(s) @ "
                f"{vinfo.get('min_cluster_loc_um')}: {i_per_via:.2f} mA/via "
                f"({ratio_dc:.1f}x DC via EM limit, >{eff_lim:.2f} mA/via allowed)"
            )
        elif i_per_via > dc_lim:
            warnings.append(
                f"{net_name} {vname} ({min_cuts} cut @ {vinfo.get('min_cluster_loc_um')}) "
                f"carries {i_per_via:.2f} mA/via ({ratio_dc:.2f}x DC limit; within "
                f"{pulse_em_factor:.1f}x short-pulse allowance)"
            )

    ir_drop_v = (target_current_ma * 1e-3) * total_r_ohm
    if ir_drop_v > max_ir_drop_v:
        findings.append(
            f"{net_name} estimated series resistance {total_r_ohm:.1f} Ohm drops "
            f"{ir_drop_v:.2f} V at {target_current_ma:.2f} mA (exceeds {max_ir_drop_v:.2f} V budget)"
        )

    if unballasted_pulse_ma is not None and via_transitions:
        min_any_cuts = min(int(v["min_cluster_cuts"]) for v in via_transitions.values())
        unbal_via_ma = unballasted_pulse_ma / max(min_any_cuts, 1)
        if unbal_via_ma > 1.80:
            warnings.append(
                f"{net_name} requires external SMU current compliance <= 1.2-1.5 mA: "
                f"unballasted {unballasted_pulse_ma:.1f} mA pulse would stress {min_any_cuts}-cut "
                f"via at {unbal_via_ma:.1f} mA/via and drop "
                f"{(unballasted_pulse_ma * 1e-3) * total_r_ohm:.2f} V across {total_r_ohm:.1f} Ohm"
            )

    return {
        "net": net_name,
        "ok": len(findings) == 0,
        "target_current_ma": target_current_ma,
        "estimated_series_r_ohm": round(total_r_ohm, 2),
        "estimated_ir_drop_v": round(ir_drop_v, 3),
        "max_ir_drop_budget_v": max_ir_drop_v,
        "worst_metal_em": worst_metal_detail,
        "worst_via_em": worst_via_detail,
        "metal_segments": metal_segments,
        "via_transitions": via_transitions,
        "warnings": warnings,
        "findings": findings,
    }


def load_pad_contract(pad_csv: Path = DEFAULT_PAD_CSV) -> dict[tuple[str, int], dict[str, str]]:
    contract: dict[tuple[str, int], dict[str, str]] = {}
    if not pad_csv.is_file():
        return contract
    with pad_csv.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            contract[(row["side"].strip(), int(row["order"]))] = row
    return contract


def parse_lef_macro_pins(ip_dir: Path | None) -> dict[str, dict[str, list[tuple[str, tuple[float, float, float, float]]]]]:
    pins_by_macro: dict[str, dict[str, list[tuple[str, tuple[float, float, float, float]]]]] = {}
    if ip_dir is None or not ip_dir.is_dir():
        return pins_by_macro
    for lef_path in sorted(ip_dir.glob("*/lef/*.lef")):
        txt = lef_path.read_text(encoding="utf-8", errors="replace")
        for mm in re.finditer(r"MACRO\s+(\S+)(.*?)END\s+\1", txt, re.S):
            mname, mbody = mm.group(1), mm.group(2)
            mpins: dict[str, list[tuple[str, tuple[float, float, float, float]]]] = defaultdict(list)
            for pm in re.finditer(r"PIN\s+(\S+)(.*?)END\s+\1", mbody, re.S):
                pname, pbody = pm.group(1), pm.group(2)
                cur_layer: str | None = None
                for tok in re.finditer(
                    r"LAYER\s+(\S+)\s*;|RECT\s+([0-9.+-]+)\s+([0-9.+-]+)\s+([0-9.+-]+)\s+([0-9.+-]+)\s*;",
                    pbody,
                ):
                    if tok.group(1):
                        cur_layer = tok.group(1)
                    elif cur_layer in LEF_TO_GDS:
                        rect = (
                            float(tok.group(2)),
                            float(tok.group(3)),
                            float(tok.group(4)),
                            float(tok.group(5)),
                        )
                        mpins[pname].append((cur_layer, rect))
            pins_by_macro[mname] = dict(mpins)
    return pins_by_macro


def _classify_pad_side(
    bbox_um: tuple[float, float, float, float],
    die_bbox_um: tuple[float, float, float, float],
) -> tuple[str, float]:
    cx = 0.5 * (bbox_um[0] + bbox_um[2])
    cy = 0.5 * (bbox_um[1] + bbox_um[3])
    dx0, dy0, dx1, dy1 = die_bbox_um
    dists = {
        "south": cy - dy0,
        "north": dy1 - cy,
        "west": cx - dx0,
        "east": dx1 - cx,
    }
    side = min(dists, key=dists.__getitem__)
    sort_coord = cx if side in ("south", "north") else cy
    return side, sort_coord


def _binary_search_min_width_um(region: Any, dbu: float) -> tuple[float, tuple[float, float] | None]:
    lo_w, hi_w = 50, 25000
    while lo_w < hi_w:
        mid = (lo_w + hi_w + 1) // 2
        if region.width_check(mid).is_empty():
            lo_w = mid
        else:
            hi_w = mid - 1
    loc = None
    ep = region.width_check(lo_w + 15)
    for edge_pair in ep.each():
        b = edge_pair.bbox()
        loc = (round(b.center().x * dbu, 2), round(b.center().y * dbu, 2))
        break
    if loc is None:
        b = region.bbox()
        loc = (round(b.center().x * dbu, 2), round(b.center().y * dbu, 2))
    return round(lo_w * dbu, 3), loc


def audit_die_gds(
    gds_path: Path,
    *,
    ip_dir: Path | None = None,
    pad_csv: Path = DEFAULT_PAD_CSV,
    pad_size_um: float = 60.0,
    max_kelvin_coupling_5um_um: float = 5.0,
    min_kelvin_aggressor_sep_um: float = 2.0,
    threads: int = 8,
) -> dict[str, Any]:
    """Run all three Track 3 physical-silicon ERC pillars on a whole-die or synthetic GDSII."""
    import klayout.db as db

    t0 = time.time()
    pad_contract = load_pad_contract(pad_csv)
    lef_pins = parse_lef_macro_pins(ip_dir)

    # Phase 1 & 2: Load BEOL layers only for ultra-fast top-level LayoutToNetlist
    opt_beol = db.LoadLayoutOptions()
    lm_beol = db.LayerMap()
    beol_layers = [
        (34, 0), (35, 0), (36, 0), (38, 0), (42, 0),
        (40, 0), (46, 0), (41, 0), (81, 0), (37, 0),
        (36, 10), (81, 10),
    ]
    for idx, (ln, dt) in enumerate(beol_layers):
        lm_beol.map(db.LayerInfo(ln, dt), idx, db.LayerInfo(ln, dt))
    opt_beol.set_layer_map(lm_beol, False)

    ly = db.Layout()
    ly.read(str(gds_path), opt_beol)
    top = ly.top_cell()
    dbu = ly.dbu
    tb = top.bbox()
    die_bbox_um = (tb.left * dbu, tb.bottom * dbu, tb.right * dbu, tb.top * dbu)

    unselect_beol = [
        ly.cell(name).cell_index()
        for name in (DUMMY_FILL_CELLS | CORE_MACROS | ARTWORK_CELLS)
        if ly.cell(name) is not None
    ]
    rsi = db.RecursiveShapeIterator(ly, top, [])
    if unselect_beol:
        rsi.unselect_cells(unselect_beol)

    l2n = db.LayoutToNetlist(rsi)
    l2n.threads = threads
    connect_lds = [
        (34, 0), (36, 0), (42, 0), (46, 0), (81, 0),
        (35, 0), (38, 0), (40, 0), (41, 0), (37, 0),
    ]
    cl = {ld: l2n.make_layer(ly.layer(*ld), f"L{ld[0]}_{ld[1]}") for ld in connect_lds}
    for reg in cl.values():
        l2n.connect(reg)
    for lo, via, hi, _ in VIA_STACK:
        l2n.connect(cl[lo], cl[via])
        l2n.connect(cl[via], cl[hi])
    l2n.connect(cl[(81, 0)], cl[(37, 0)])
    l2n.extract_netlist()

    # Map placed pads (60x60 um 37/0 opening or top-level 81/10 labels for synthetic micro-dies)
    pad_li = ly.layer(37, 0)
    m2_lbl_li = ly.layer(36, 10)
    m5_lbl_li = ly.layer(81, 10)
    pad_target_dbu = int(round(pad_size_um / dbu))

    top_m5_labels: list[tuple[str, Any]] = []
    for sh in top.shapes(m5_lbl_li).each():
        if sh.is_text():
            top_m5_labels.append((sh.text_string, sh.text.trans.disp))

    pads: list[dict[str, Any]] = []
    macros: dict[str, Any] = {}
    all_pads_reg = db.Region()

    for inst in top.each_inst():
        cname = inst.cell.name
        if cname in CORE_MACROS:
            macros[cname] = inst
            continue
        if (
            cname in ARTWORK_CELLS
            or cname.startswith(("gf180mcu_fd_sc_", "VIA_"))
            or any(w in cname.lower() for w in ("fill", "brk", "cor"))
        ):
            continue
        reg = db.Region(inst.cell.begin_shapes_rec(pad_li)).merged()
        has_pad = any(
            abs(p.bbox().width() - pad_target_dbu) <= 5
            and abs(p.bbox().height() - pad_target_dbu) <= 5
            for p in reg.each()
        )
        if has_pad:
            gbox = inst.trans * reg.bbox()
            ib = inst.bbox()
            all_pads_reg.insert(ib)
            side, sc = _classify_pad_side(
                (ib.left * dbu, ib.bottom * dbu, ib.right * dbu, ib.top * dbu),
                die_bbox_um,
            )
            matched_lbl = next(
                (txt for txt, pt in top_m5_labels if ib.contains(pt) or gbox.contains(pt)),
                "",
            )
            pads.append(
                {
                    "inst": inst,
                    "master": cname,
                    "side": side,
                    "sc": sc,
                    "pad_dpt": db.DPoint(gbox.center().x * dbu, gbox.center().y * dbu),
                    "inst_box": ib,
                    "top_label": matched_lbl,
                }
            )

    # Support synthetic micro-dies where pads are direct 37/0 boxes + 81/10 text labels on top cell
    if not pads:
        for poly in db.Region(top.shapes(pad_li)).merged().each():
            pb = poly.bbox()
            all_pads_reg.insert(pb)
            lbl = next((txt for txt, pt in top_m5_labels if pb.contains(pt)), "")
            side, sc = _classify_pad_side(
                (pb.left * dbu, pb.bottom * dbu, pb.right * dbu, pb.top * dbu),
                die_bbox_um,
            )
            pads.append(
                {
                    "inst": None,
                    "master": "synthetic_pad",
                    "side": side,
                    "sc": sc,
                    "pad_dpt": db.DPoint(pb.center().x * dbu, pb.center().y * dbu),
                    "inst_box": pb,
                    "top_label": lbl,
                }
            )

    all_pads_reg.merge()
    by_side: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in pads:
        by_side[p["side"]].append(p)

    pad_by_net: dict[str, list[dict[str, Any]]] = {}
    use_contract = len(pads) == 74 and bool(pad_contract)
    for side, items in by_side.items():
        items.sort(key=lambda e: e["sc"])
        for idx, entry in enumerate(items, 1):
            entry["order"] = idx
            net_name = (
                pad_contract.get((side, idx), {}).get("net", "")
                if use_contract
                else entry["top_label"]
            ) or entry["top_label"]
            entry["net_name"] = net_name
            net_obj = l2n.probe_net(cl[(81, 0)], entry["pad_dpt"])
            entry["net_obj"] = net_obj
            entry["cid"] = net_obj.cluster_id if net_obj is not None else None
            if net_name and net_obj is not None:
                pad_by_net.setdefault(net_name, []).append(entry)

    # --------------------------------------------------------------------------
    # Pillar 1: High-Current Pulse & Power Path Bottleneck Audit
    # --------------------------------------------------------------------------
    hc_reports: dict[str, Any] = {}
    hc_findings: list[str] = []
    for net_name, spec in HIGH_CURRENT_SPECS.items():
        if net_name not in pad_by_net:
            continue
        pe = pad_by_net[net_name][0]
        net_obj = pe["net_obj"]
        pad_reg = db.Region(pe["inst_box"])

        metal_segments: dict[str, dict[str, Any]] = {}
        for m_ld, mname in METAL_LAYERS.items():
            sh = (l2n.shapes_of_net(net_obj, cl[m_ld], True) - pad_reg).merged()
            if sh.is_empty():
                continue
            min_w, loc = _binary_search_min_width_um(sh, dbu)
            metal_segments[mname] = {
                "min_width_um": min_w,
                "min_width_loc_um": list(loc) if loc else None,
                "area_um2": round(sh.area() * (dbu**2), 2),
            }

        via_transitions: dict[str, dict[str, Any]] = {}
        for _, v_ld, _, vname in VIA_STACK:
            vsh = (l2n.shapes_of_net(net_obj, cl[v_ld], True) - pad_reg).merged()
            if vsh.is_empty():
                continue
            vpad = (l2n.shapes_of_net(net_obj, cl[v_ld], True) & pad_reg).merged()
            clusters = vsh.sized(int(round(2.0 / dbu))).merged()
            cluster_list: list[tuple[int, list[float]]] = []
            for cpoly in clusters.each():
                cuts = (vsh & db.Region(cpoly)).count()
                cb = cpoly.bbox()
                cluster_list.append(
                    (cuts, [round(cb.center().x * dbu, 2), round(cb.center().y * dbu, 2)])
                )
            cluster_list.sort(key=lambda x: x[0])
            via_transitions[vname] = {
                "total_cuts_outside_pad": vsh.count(),
                "pad_internal_cuts": vpad.count(),
                "cluster_count": len(cluster_list),
                "min_cluster_cuts": cluster_list[0][0],
                "min_cluster_loc_um": cluster_list[0][1],
            }

        eval_res = evaluate_em_and_ir_budget(
            net_name=net_name,
            metal_segments=metal_segments,
            via_transitions=via_transitions,
            target_current_ma=spec["target_current_ma"],
            max_ir_drop_v=spec["max_ir_drop_v"],
            pulse_em_factor=spec["pulse_em_factor"],
            unballasted_pulse_ma=spec.get("unballasted_pulse_ma"),
        )
        hc_reports[net_name] = eval_res
        hc_findings.extend(eval_res["findings"])

    # Check efuse_otp_array VSS return PDN via count without flattening whole-die VSS
    efuse_vss_report: dict[str, Any] = {}
    if "efuse_otp_array" in macros and "VSS" in pad_by_net:
        ef_inst = macros["efuse_otp_array"]
        ef_box = ef_inst.bbox().enlarged(int(round(2.0 / dbu)), int(round(2.0 / dbu)))
        # Count Via4 cuts on chip_top overlapping efuse_otp_array VSS LEF pins
        v4_cuts = 0
        vss_rects = lef_pins.get("efuse_otp_array", {}).get("VSS", [])
        if vss_rects:
            pin_reg = db.Region()
            for _, (x0, y0, x1, y1) in vss_rects:
                pin_reg.insert(
                    ef_inst.trans
                    * db.Box(
                        int(round(x0 / dbu)),
                        int(round(y0 / dbu)),
                        int(round(x1 / dbu)),
                        int(round(y1 / dbu)),
                    )
                )
            pin_reg = pin_reg.sized(int(round(0.5 / dbu))).merged()
            rsi_v4 = db.RecursiveShapeIterator(ly, top, [ly.layer(41, 0)], ef_box)
            if unselect_beol:
                rsi_v4.unselect_cells(unselect_beol)
            v4_cuts = (db.Region(rsi_v4) & pin_reg).merged().count()
            efuse_vss_report = {"pdn_via4_cuts": v4_cuts, "ok": v4_cuts >= 30}
            if v4_cuts < 30:
                hc_findings.append(
                    f"efuse_otp_array VSS PDN return has only {v4_cuts} Via4 cuts (<30 required for 30 mA)"
                )

    # --------------------------------------------------------------------------
    # Pillar 2: Top-Level 4-Wire Kelvin Separation & Crosstalk Coupling Audit
    # --------------------------------------------------------------------------
    kelv_candidates = ["F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD"]
    present_kelv = [k for k in kelv_candidates if k in pad_by_net]
    kelv_findings: list[str] = []
    kelv_clusters: dict[str, int] = {}
    cid_to_kelv: dict[int, list[str]] = defaultdict(list)

    for k in present_kelv:
        cid = pad_by_net[k][0]["cid"]
        kelv_clusters[k] = cid
        cid_to_kelv[cid].append(k)

    shorted_kelv_groups = [names for names in cid_to_kelv.values() if len(names) > 1]
    if shorted_kelv_groups:
        kelv_findings.append(
            f"CRITICAL TOP-LEVEL KELVIN SHORT(S) outside macros: {shorted_kelv_groups}"
        )

    # Verify independent arrival at placed 4-wire Kelvin macros
    macro_kelv_arrivals: dict[str, dict[str, list[str]]] = {}
    for mname in ("cryo_char_block", "yield_mismatch_char_block"):
        if mname not in macros or mname not in lef_pins:
            continue
        minst = macros[mname]
        mp = lef_pins[mname]
        arrived: dict[str, list[str]] = {}
        for pname in present_kelv:
            if pname not in mp:
                continue
            hits: set[str] = set()
            for lname, (x0, y0, x1, y1) in mp[pname]:
                ld = LEF_TO_GDS[lname]
                gbox = minst.trans * db.Box(
                    int(round(x0 / dbu)),
                    int(round(y0 / dbu)),
                    int(round(x1 / dbu)),
                    int(round(y1 / dbu)),
                )
                greg = db.Region(gbox)
                for k in present_kelv:
                    sh = l2n.shapes_of_net(pad_by_net[k][0]["net_obj"], cl[ld], True)
                    if not (sh & greg).is_empty():
                        hits.add(k)
            arrived[pname] = sorted(hits)
            if arrived[pname] != [pname]:
                kelv_findings.append(
                    f"Macro {mname} pin {pname} expected exclusive [{pname}], got {arrived[pname]}"
                )
        macro_kelv_arrivals[mname] = arrived

    # Collect aggressor nets (HV + digital core exits)
    vdd_cid = pad_by_net["VDD"][0]["cid"] if "VDD" in pad_by_net else -1
    vss_cid = pad_by_net["VSS"][0]["cid"] if "VSS" in pad_by_net else -2
    aggressors: dict[str, Any] = {}
    for hv_name in ("VPP", "VPROG", "PUMP_OUT", "BLG_I_MON", "BLG_II", "BLG_III"):
        if hv_name in pad_by_net:
            aggressors[hv_name] = pad_by_net[hv_name][0]["net_obj"]
    for dig_name in ("CLK", "RO_OUT", "SPI_SCLK", "SPI_MOSI", "SPI_MISO"):
        if dig_name not in pad_by_net:
            continue
        pe = pad_by_net[dig_name][0]
        if pe["inst"] is not None:
            for sh in pe["inst"].cell.shapes(m2_lbl_li).each():
                if sh.is_text() and sh.text_string in ("Y", "A"):
                    gpt = pe["inst"].trans * sh.text.trans.disp
                    dnet = l2n.probe_net(cl[(36, 0)], db.DPoint(gpt.x * dbu, gpt.y * dbu))
                    if dnet is not None and dnet.cluster_id not in (vdd_cid, vss_cid):
                        aggressors[f"{dig_name}.{sh.text_string}"] = dnet
        else:
            aggressors[dig_name] = pe["net_obj"]

    sense_crosstalk: dict[str, Any] = {}
    for sname in [k for k in ("S1", "S2", "S3", "S4") if k in pad_by_net]:
        snet = pad_by_net[sname][0]["net_obj"]
        s_by_m = {
            m_ld: (l2n.shapes_of_net(snet, cl[m_ld], True) - all_pads_reg).merged()
            for m_ld in METAL_LAYERS
        }
        s_all = db.Region()
        trunk_lens: dict[str, float] = {}
        for m_ld, r in s_by_m.items():
            s_all |= r
            if not r.is_empty():
                w_nom = 0.44 if m_ld == (81, 0) else 0.28
                trunk_lens[METAL_NAMES_MAP(m_ld)] = round(r.area() * (dbu**2) / w_nom, 1)
        s_all.merge()

        min_dist_um: float | None = None
        nearest_aggr: str | None = None
        same_layer_5um_len = 0.0

        if not s_all.is_empty():
            sb = s_all.bbox()
            for aname, anet in sorted(aggressors.items()):
                if anet.cluster_id == snet.cluster_id:
                    kelv_findings.append(f"Sense trunk {sname} shorted to aggressor {aname}")
                    min_dist_um = 0.0
                    nearest_aggr = aname
                    continue
                a_all = db.Region()
                for m_ld in METAL_LAYERS:
                    ar = (l2n.shapes_of_net(anet, cl[m_ld], True) - all_pads_reg).merged()
                    a_all |= ar
                    sr = s_by_m[m_ld]
                    if not ar.is_empty() and not sr.is_empty():
                        ep5 = sr.separation_check(ar, int(round(5.0 / dbu)))
                        for e in ep5.each():
                            same_layer_5um_len += 0.5 * (e.first.length() + e.second.length()) * dbu
                a_all.merge()
                if a_all.is_empty():
                    continue
                ab = a_all.bbox()
                dx = max(0, max(ab.left - sb.right, sb.left - ab.right)) * dbu
                dy = max(0, max(ab.bottom - sb.top, sb.bottom - ab.top)) * dbu
                d_lb = math.hypot(dx, dy)
                if d_lb < 250.0:
                    lo_s, hi_s = 10, 250000
                    while lo_s < hi_s:
                        mid = (lo_s + hi_s + 1) // 2
                        if s_all.separation_check(a_all, mid).is_empty():
                            lo_s = mid
                        else:
                            hi_s = mid - 1
                    dist = round(lo_s * dbu, 3)
                else:
                    dist = round(d_lb, 1)
                if min_dist_um is None or dist < min_dist_um:
                    min_dist_um = dist
                    nearest_aggr = aname

        if min_dist_um is not None and min_dist_um < min_kelvin_aggressor_sep_um:
            kelv_findings.append(
                f"Sense trunk {sname} within {min_dist_um:.3f} um of aggressor {nearest_aggr} "
                f"(< {min_kelvin_aggressor_sep_um:.2f} um minimum)"
            )
        if same_layer_5um_len > max_kelvin_coupling_5um_um:
            kelv_findings.append(
                f"Sense trunk {sname} has {same_layer_5um_len:.2f} um same-layer parallel run "
                f"within 5 um of aggressors (> {max_kelvin_coupling_5um_um:.1f} um budget)"
            )
        sense_crosstalk[sname] = {
            "trunk_length_by_layer_um": trunk_lens,
            "min_aggressor_distance_um": min_dist_um,
            "nearest_aggressor": nearest_aggr,
            "same_layer_coupling_within_5um_um": round(same_layer_5um_len, 3),
        }

    # --------------------------------------------------------------------------
    # Pillar 3: Full-Die NWELL / DNWELL / Isolated-LVPWELL Well-Tap Audit
    # --------------------------------------------------------------------------
    opt_feol = db.LoadLayoutOptions()
    lm_feol = db.LayerMap()
    feol_layers = [(12, 0), (21, 0), (22, 0), (31, 0), (32, 0), (33, 0), (204, 0)]
    for idx, (ln, dt) in enumerate(feol_layers):
        lm_feol.map(db.LayerInfo(ln, dt), idx, db.LayerInfo(ln, dt))
    opt_feol.set_layer_map(lm_feol, False)

    ly_feol = db.Layout()
    ly_feol.read(str(gds_path), opt_feol)
    top_feol = ly_feol.top_cell()
    dbu_f = ly_feol.dbu

    dss = db.DeepShapeStore()
    dss.threads = threads
    unselect_feol = [
        ly_feol.cell(name).cell_index()
        for name in ({"COMP_FILL"} | ARTWORK_CELLS)
        if ly_feol.cell(name) is not None
    ]

    def feol_reg(ln: int, dt: int) -> Any:
        it = db.RecursiveShapeIterator(ly_feol, top_feol, [ly_feol.layer(ln, dt)])
        if unselect_feol:
            it.unselect_cells(unselect_feol)
        return db.Region(it, dss)

    dnwell = feol_reg(12, 0).merged()
    nwell = feol_reg(21, 0).merged()
    lvpwell = feol_reg(204, 0).merged()
    comp = feol_reg(22, 0)
    pplus = feol_reg(31, 0)
    nplus = feol_reg(32, 0)
    cont = feol_reg(33, 0)

    n_tubs = (nwell | dnwell).merged()
    ntap = ((comp & nplus) & n_tubs).interacting(cont)
    ptap = (comp & pplus).interacting(cont)

    untapped_ntubs_reg = n_tubs.not_interacting(ntap)
    iso_lvpwell = (lvpwell & dnwell).merged()
    untapped_iso_lvp_reg = iso_lvpwell.not_interacting(ptap)

    well_findings: list[str] = []
    untapped_ntub_boxes: list[list[float]] = []
    for i, poly in enumerate(untapped_ntubs_reg.each()):
        if i >= 25:
            break
        b = poly.bbox()
        box_um = [
            round(b.left * dbu_f, 2),
            round(b.bottom * dbu_f, 2),
            round(b.right * dbu_f, 2),
            round(b.top * dbu_f, 2),
        ]
        untapped_ntub_boxes.append(box_um)
    if untapped_ntubs_reg.count() > 0:
        well_findings.append(
            f"{untapped_ntubs_reg.count()} floating/untapped NWELL|DNWELL tub(s) detected: "
            f"{untapped_ntub_boxes[:5]}"
        )

    untapped_lvp_boxes: list[list[float]] = []
    for i, poly in enumerate(untapped_iso_lvp_reg.each()):
        if i >= 25:
            break
        b = poly.bbox()
        untapped_lvp_boxes.append(
            [
                round(b.left * dbu_f, 2),
                round(b.bottom * dbu_f, 2),
                round(b.right * dbu_f, 2),
                round(b.top * dbu_f, 2),
            ]
        )
    if untapped_iso_lvp_reg.count() > 0:
        well_findings.append(
            f"{untapped_iso_lvp_reg.count()} floating/untapped isolated LVPWELL-in-DNWELL pocket(s): "
            f"{untapped_lvp_boxes[:5]}"
        )

    all_findings = hc_findings + kelv_findings + well_findings
    return {
        "ok": len(all_findings) == 0,
        "elapsed_sec": round(time.time() - t0, 2),
        "pad_count": len(pads),
        "placed_core_macros": sorted(macros),
        "high_current_em": {
            "ok": len(hc_findings) == 0,
            "nets": hc_reports,
            "efuse_vss_return": efuse_vss_report,
            "findings": hc_findings,
        },
        "kelvin_4wire_purity": {
            "ok": len(kelv_findings) == 0,
            "guarded_pad_count": len(present_kelv),
            "distinct_top_cluster_count": len(set(kelv_clusters.values())),
            "shorted_groups": shorted_kelv_groups,
            "macro_boundary_arrivals": macro_kelv_arrivals,
            "sense_crosstalk": sense_crosstalk,
            "findings": kelv_findings,
        },
        "well_tap_audit": {
            "ok": len(well_findings) == 0,
            "nwell_polygon_count": nwell.count(),
            "dnwell_polygon_count": dnwell.count(),
            "merged_ntub_count": n_tubs.count(),
            "isolated_lvpwell_count": iso_lvpwell.count(),
            "untapped_ntub_count": untapped_ntubs_reg.count(),
            "untapped_isolated_lvpwell_count": untapped_iso_lvp_reg.count(),
            "untapped_ntub_bboxes_um": untapped_ntub_boxes,
            "untapped_lvpwell_bboxes_um": untapped_lvp_boxes,
            "findings": well_findings,
        },
        "findings": all_findings,
    }


def METAL_NAMES_MAP(ld: tuple[int, int]) -> str:
    return METAL_LAYERS[ld]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--slot-a-gds",
        type=Path,
        default=Path(os.environ["WS3_A4_GDS"]) if "WS3_A4_GDS" in os.environ else None,
        help="Path to Slot A chip_top.gds",
    )
    parser.add_argument(
        "--slot-b-gds",
        type=Path,
        default=Path(os.environ["WS3_B0_GDS"]) if "WS3_B0_GDS" in os.environ else None,
        help="Path to Slot B chip_top.gds",
    )
    parser.add_argument(
        "--slot-a-ip",
        type=Path,
        default=Path(os.environ["WS3_A4_IP_DIR"]) if "WS3_A4_IP_DIR" in os.environ else None,
        help="Optional Slot A staged ip/ directory for LEF pin probing",
    )
    parser.add_argument(
        "--slot-b-ip",
        type=Path,
        default=Path(os.environ["WS3_B0_IP_DIR"]) if "WS3_B0_IP_DIR" in os.environ else None,
        help="Optional Slot B staged ip/ directory for LEF pin probing",
    )
    parser.add_argument("--json-out", type=Path, help="Write JSON report to path")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any physical ERC pillar reports findings",
    )
    args = parser.parse_args(argv)

    report: dict[str, Any] = {}
    if args.slot_a_gds and args.slot_a_gds.is_file():
        report["slot_a"] = audit_die_gds(args.slot_a_gds, ip_dir=args.slot_a_ip)
    if args.slot_b_gds and args.slot_b_gds.is_file():
        report["slot_b"] = audit_die_gds(args.slot_b_gds, ip_dir=args.slot_b_ip)

    out_json = json.dumps(report, indent=2, sort_keys=True)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(out_json + "\n", encoding="utf-8")
    print(out_json)

    if args.strict:
        for slot_res in report.values():
            if not slot_res.get("ok", True):
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
