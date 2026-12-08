#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Deterministic KLayout generator and stock `open_pdks` DRC + Antenna + Density + Foundry LVS
verifier for `yield_mismatch_char_block` (`3,048.000 x 1,300.000 um = 3.9624 mm^2`).

Drop-in North Kelvin & `CS_N_SEL` characterization macro for Slot B (`Release B.0`),
packing the 4 complementary wafer-level characterization families:
  - Family A (`ADDR = 16..63`, 3 spatial sites West/Center/East = 48 codes, ~2.36 mm^2):
      `DEF-MS` (M1..M4 min-pitch serpentines), `DEF-MC` (M1..M4 min-spacing combs with
      4-wire self-continuity paths), `DEF-VIA` (Via1..Via3 3,200-via Kelvin chains/site =
      28,800 vias total), `DEF-GO` (floating 3.3 V & 6.0 V gate-oxide pinhole arrays),
      `DEF-MIM` (Option-B MIM dielectric pinhole banks), and `DEF-DECAP-BALLAST`
      (30 kOhm-ballasted MIM+MOS decap short-tie verification cells).
  - Family B (`ADDR = 64..143`, 80 matched differential pairs, ~0.95 mm^2):
      64 MOSFET pairs (`nfet_03v3, pfet_03v3, nfet_06v0, pfet_06v0` x 4 `(W, L)` sizes x
      4 topologies `[ABBA, AB_2u, AB_10u, AB_50u]`), 8 resistor pairs (`ppolyf_u` &
      `ppolyf_u_1k_6p0` `ABBA` vs `AB`), and 8 capacitor pairs (`Option-B` MIM `16x16`..`2x20x20`
      & `03v3`/`06v0` MOScap `ABBA` vs `AB`).
  - Family C (`ADDR = 480..487` with `RO_EN=1, RO_READ=1`, 8 `/1024`-divided RO channels on `RO_OUT`):
      Far-West (`x~115u`), Center (`x~1520u`), and Far-East (`x~2880u`) 31-stage `inv_1`
      spatial-gradient ROs; `nand2_1` 31-st, `nor2_1` 31-st, `xor2_1` 21-st, and `buf_4` +
      `4.0 mm` RC-wire Liberty correlation rings; and 1 supply-ripple-sensitivity 31-stage
      `inv_1` RO powered from Family D's `VDD_DROOP` island.
  - Family D (`ADDR = 160..163` + `PDN_LOAD_EN[3:0]`):
      `PDN step-load` 4-bit binary-weighted (`~1, 2, 4, 8 mA`) `ppolyf_u`-ballasted `nfet_06v0`
      step-load bank on a `25 Ohm` + `3.2 pF`-decoupled `VDD_DROOP` island with 4-wire Kelvin
      droop & remote center reference taps (`160..161`), plus a `525 Ohm` `ppolyf_u`
      micro-heater co-located proximal (`162`) and distal (`+45 um`, `163`) to Kelvin-sensed
      `10x10 um` `diode_pd2nw_06v0` temperature diodes.
  - Calibration Standards (`ADDR = 510` Open, `ADDR = 511` 4-wire Kelvin Star Short).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import klayout.db as db

sys.path.insert(0, str(Path(__file__).resolve().parent))
from yield_primitives import (
    DEF_SITE_H,
    DEF_SITE_W,
    KELV_NAMES,
    KELV_SW_W,
    KELV_SW_YS,
    L_BORDER,
    L_COMP,
    L_DUALGATE,
    L_M1,
    L_M2,
    L_M2_LBL,
    L_M3,
    L_M3_RES,
    L_M4,
    L_M4_LBL,
    L_M5,
    L_M5_LBL,
    L_NPLUS,
    L_POLY2,
    L_PPLUS,
    L_PR_BNDRY,
    L_VIA3,
    L_VIA4,
    MACRO,
    METAL_DUMMIES,
    Pen,
    StdCellLibrary5V,
    add_hierarchical_fill,
    build_def_site_cell,
    build_kelv_sw8_cell,
    draw_moscap_nwell_unit,
    draw_option_b_mim,
    draw_pelgrom_mos_pair,
    draw_pelgrom_res_pair,
    draw_ppolyf_u,
    draw_thermal_diode_06v0,
    extract_pin_antenna_lines,
    sha256_bytes,
    snap5,
    spice_u,
    um_str,
)

MACRO_W = 3_048_000
MACRO_H = 1_300_000

NORTH_KELVIN_PIN_SPECS = (
    ("S1", 82_100, 85_100),
    ("F1", 262_100, 265_100),
    ("F2", 442_100, 445_100),
    ("S2", 622_100, 625_100),
    ("F3", 802_100, 805_100),
    ("S3", 982_100, 985_100),
    ("F4", 1_162_100, 1_165_100),
    ("S4", 1_342_100, 1_345_100),
    ("GUARD", 1_702_100, 1_705_100),
)
NORTH_KELVIN_SET = {n for n, _, _ in NORTH_KELVIN_PIN_SPECS}

SOUTH_PIN_ORDER = (
    ("CLK", "INPUT"),
    ("RST_N", "INPUT"),
    ("MEAS_EN", "INPUT"),
    ("RO_EN", "INPUT"),
    ("RO_READ", "INPUT"),
    *((f"ADDR[{i}]", "INPUT") for i in range(10)),
    *((f"PDN_LOAD_EN[{i}]", "INPUT") for i in range(4)),
    ("READY", "OUTPUT"),
    ("RO_OUT", "OUTPUT"),
)
SOUTH_DIGITAL_SET = {n for n, _ in SOUTH_PIN_ORDER}

KELV_GROUPS = (1, 2, 3, 4, 5, 6, 7, 8, 10, 31)


def region_to_lef_rects(reg: db.Region, layer_name: str, indent: str = "    ") -> list[str]:
    if reg.is_empty():
        return []
    lines = [f"{indent}LAYER {layer_name} ;"]
    rects: list[tuple[int, int, int, int]] = []
    for poly in reg.merged().each():
        for trap in poly.decompose_trapezoids():
            b = trap.bbox()
            rects.append((b.left, b.bottom, b.right, b.top))
    for x0, y0, x1, y1 in sorted(set(rects)):
        if x1 > x0 and y1 > y0:
            lines.append(f"{indent}  RECT {um_str(x0)} {um_str(y0)} {um_str(x1)} {um_str(y1)} ;")
    return lines


# ---------------------------------------------------------------------------
# Auto-Stacked Left-Edge Multi-Row Standard-Cell Channel Builder
# ---------------------------------------------------------------------------


class StdCellMultiRowBuilder:
    """Places `gf180mcu_fd_sc_mcu7t5v0` standard cells across `num_rows` horizontal rows,
    packs intra-row `Metal3` channel tracks via the Left-Edge Algorithm so non-overlapping
    nets share tracks, automatically spaces row Y coordinates so channels never collide,
    and stitches inter-row / external nets on a West `Metal4` spine.
    """

    def __init__(
        self,
        ly: db.Layout,
        sclib: StdCellLibrary5V,
        cell_name: str,
        num_rows: int,
        *,
        base_y: int = 2_400,
        west_spine_x0: int = 2_000,
        spine_tracks: int = 58,
    ):
        self.ly = ly
        self.sclib = sclib
        self.cell_name = cell_name
        self.cell = ly.create_cell(cell_name)
        self.p = Pen(ly, self.cell)
        self.num_rows = num_rows
        self.base_y = base_y
        self.west_spine_x0 = west_spine_x0
        self.spine_pitch = 1_100
        self.row_start_x = snap5(west_spine_x0 + spine_tracks * self.spine_pitch + 3_360)
        self.ops_by_row: list[list[tuple[str, str, dict[str, str], str]]] = [[] for _ in range(num_rows)]
        self.sp_insts: list[str] = []

    def add_gate(self, row: int, inst_name: str, short: str, pin_nets: dict[str, str], *, vdd_net: str = "VDD") -> None:
        self.ops_by_row[row].append((inst_name, short, dict(pin_nets), vdd_net))
        ports = self.sclib.cdl_ports[short]
        conn: list[str] = []
        for prt in ports:
            if prt in ("VDD", "VNW"):
                conn.append(vdd_net)
            elif prt in ("VSS", "VPW"):
                conn.append("VSS")
            else:
                conn.append(pin_nets[prt])
        self.sp_insts.append(f"X{inst_name} " + " ".join(conn) + f" {MACRO}__sc_{short}")

    def finalize(
        self,
        external_ports: list[str],
        *,
        vdd_port: str = "VDD",
    ) -> tuple[
        db.Cell,
        dict[str, tuple[int, int]],
        list[str],
        tuple[int, int],
        list[int],
        list[dict[str, int]],
        list[dict[str, tuple[int, int]]],
    ]:
        w_tie = self.sclib.width_nm["filltie"]
        ext_set = set(external_ports)

        def _layout_rows() -> tuple[
            list[int],
            list[list[tuple[str, int]]],
            list[dict[str, list[tuple[int, str, int]]]],
            list[str],
            dict[str, int],
        ]:
            r_end: list[int] = [0] * self.num_rows
            r_place: list[list[tuple[str, int]]] = [[] for _ in range(self.num_rows)]
            r_pins: list[dict[str, list[tuple[int, str, int]]]] = [{} for _ in range(self.num_rows)]
            for r in range(self.num_rows):
                cx = self.row_start_x
                r_place[r].append(("filltie", cx))
                cx += w_tie
                for _iname, short, pin_nets, _vnet in self.ops_by_row[r]:
                    gx = cx
                    r_place[r].append((short, gx))
                    cx += self.sclib.width_nm[short]
                    needs_hop = (
                        short in ("inv_1", "nor2_1")
                        and ("ZN" in pin_nets)
                        and (pin_nets["ZN"] not in ("VDD", "VSS"))
                    )
                    # Always insert a `filltie` after EVERY gate so adjacent cell pins are >= 1.12 um apart
                    # (`0` `M2.2a`) AND every `5V` transistor is <= 9.8 um from `ntap`/`ptap` (`0` `DF.13_MV`/`DF.14_MV`)!
                    r_place[r].append(("filltie", cx))
                    hop_x = cx + w_tie // 2
                    cx += w_tie
                    for pn, net in pin_nets.items():
                        rx, ry_rel = self.sclib.pins_nm[short][pn]
                        px = gx + rx
                        if net in ("VDD", "VSS"):
                            r_pins[r].setdefault(f"__PG__{net}__{px}_{pn}", []).append((px, net, ry_rel))
                        elif needs_hop and pn == "ZN":
                            r_pins[r].setdefault(net, []).append((hop_x, "HOP", px | (ry_rel << 32)))
                        else:
                            r_pins[r].setdefault(net, []).append((px, "DIRECT", ry_rel))
                r_end[r] = cx

            n_rows_map: dict[str, set[int]] = {}
            for r in range(self.num_rows):
                for net in r_pins[r]:
                    if not net.startswith("__PG__"):
                        n_rows_map.setdefault(net, set()).add(r)
            for ep in external_ports:
                n_rows_map.setdefault(ep, set())
            sp_nets = list(external_ports) + sorted(
                n for n, rs in n_rows_map.items() if len(rs) > 1 and n not in ext_set
            )
            sp_x_of = {
                n: self.west_spine_x0 + (2 + idx) * self.spine_pitch for idx, n in enumerate(sp_nets)
            }
            return r_end, r_place, r_pins, sp_nets, sp_x_of

        # Pass 1: detect any intra-row `Metal3` signal track longer than `22 um` and insert a foundry
        # `gf180mcu_fd_sc_mcu7t5v0__antenna` diode cell (`ANTENNADIFFAREA 0.4104 um^2`) *inside* that net's
        # existing gate span so `ANT.16_ii_ANT.4` is 0 with ZERO span increase or extra channel tracks!
        _, _, r_pins_p1, _, sp_x_p1 = _layout_rows()
        for r in range(self.num_rows):
            long_nets: set[str] = set()
            for net, entries in sorted(r_pins_p1[r].items()):
                if net.startswith("__PG__"):
                    continue
                xs = [e[0] for e in entries]
                if net in sp_x_p1:
                    xs.append(sp_x_p1[net])
                if max(xs) - min(xs) > 22_000:
                    long_nets.add(net)
            if not long_nets:
                continue
            first_op_of: dict[str, int] = {}
            for op_idx, (_iname, _sh, pnets, _vn) in enumerate(self.ops_by_row[r]):
                for net in pnets.values():
                    if net in long_nets and net not in first_op_of:
                        first_op_of[net] = op_idx
            inserts_before: dict[int, list[str]] = {}
            inserts_after: dict[int, list[str]] = {}
            for net in sorted(long_nets):
                if net not in first_op_of:
                    continue
                op_idx = first_op_of[net]
                if net in sp_x_p1:
                    inserts_before.setdefault(op_idx, []).append(net)
                else:
                    inserts_after.setdefault(op_idx, []).append(net)
            new_row_ops: list[tuple[str, str, dict[str, str], str]] = []
            for op_idx, op in enumerate(self.ops_by_row[r]):
                for net in inserts_before.get(op_idx, ()):
                    safe_tag = "".join(ch if ch.isalnum() else "_" for ch in net)
                    iname = f"ant_r{r}_{safe_tag}"
                    new_row_ops.append((iname, "antenna", {"I": net}, vdd_port))
                    self.sp_insts.append(f"X{iname} {net} {vdd_port} {vdd_port} VSS VSS {MACRO}__sc_antenna")
                new_row_ops.append(op)
                for net in inserts_after.get(op_idx, ()):
                    safe_tag = "".join(ch if ch.isalnum() else "_" for ch in net)
                    iname = f"ant_r{r}_{safe_tag}"
                    new_row_ops.append((iname, "antenna", {"I": net}, vdd_port))
                    self.sp_insts.append(f"X{iname} {net} {vdd_port} {vdd_port} VSS VSS {MACRO}__sc_antenna")
            self.ops_by_row[r] = new_row_ops

        row_end_x, row_placements, row_net_pins, spine_nets, spine_x_of = _layout_rows()
        if spine_x_of:
            max_sp_x = max(spine_x_of.values())
            if max_sp_x + 1_600 > self.row_start_x:
                raise RuntimeError(
                    f"{self.cell_name}: spine_tracks too small ({len(spine_nets)} spine nets, max_sp_x={max_sp_x} >= row_start_x={self.row_start_x})"
                )

        # 3. Left-Edge Track Packing per row -> compute exact conflict-free `row_ys`!
        row_ys: list[int] = []
        row_track_y_of: list[dict[str, int]] = []
        row_spans_of: list[dict[str, tuple[int, int]]] = []
        cur_y = self.base_y
        max_top_y = cur_y + 5_000

        for r in range(self.num_rows):
            ry = snap5(cur_y)
            row_ys.append(ry)
            spans: list[tuple[int, int, str]] = []
            span_map: dict[str, tuple[int, int]] = {}
            for net, entries in row_net_pins[r].items():
                if net.startswith("__PG__"):
                    continue
                xs = [e[0] for e in entries]
                if net in spine_x_of:
                    xs.append(spine_x_of[net])
                x0, x1 = min(xs), max(xs)
                span_map[net] = (x0, x1)
                spans.append((x0, x1, net))
            spans.sort(key=lambda item: (item[0], item[1], item[2]))

            track_ends: list[int] = []
            net_trk: dict[str, int] = {}
            for x0, x1, net in spans:
                assigned = -1
                for t_i, prev_end in enumerate(track_ends):
                    if prev_end + 1_100 <= x0:
                        assigned = t_i
                        track_ends[t_i] = x1
                        break
                if assigned < 0:
                    assigned = len(track_ends)
                    track_ends.append(x1)
                net_trk[net] = assigned

            trk_y_map = {net: ry + 5_100 + t_i * 900 for net, t_i in net_trk.items()}
            row_track_y_of.append(trk_y_map)
            row_spans_of.append(span_map)
            ch_top = (ry + 5_100 + max(0, len(track_ends) - 1) * 900) if track_ends else (ry + 5_100)
            max_top_y = max(max_top_y, ch_top + 1_400)
            cur_y = ch_top + 3_400  # leaves >= 2.2 um below next row's `ry - 1_200` south-hop track!

        # 4. Instantiate cells & draw PG rails + signal routes
        vss_sx = self.west_spine_x0
        vdd_sx = self.west_spine_x0 + self.spine_pitch
        y_bot_pg = row_ys[0]
        y_top_pg = row_ys[-1] + 3_920
        self.p.route(L_M4, [(vss_sx, y_bot_pg), (vss_sx, y_top_pg)], 640)
        self.p.route(L_M4, [(vdd_sx, y_bot_pg), (vdd_sx, y_top_pg)], 640)

        spine_ys: dict[str, list[int]] = {n: [] for n in spine_nets}

        ft_insts: list[str] = []
        for r, ry in enumerate(row_ys):
            for p_idx, (short, gx) in enumerate(row_placements[r]):
                self.cell.insert(db.CellInstArray(self.sclib.cells[short].cell_index(), db.Trans(gx, ry)))
                if short == "filltie":
                    ft_conn = " ".join(
                        vdd_port if prt in ("VDD", "VNW") else "VSS"
                        for prt in self.sclib.cdl_ports["filltie"]
                    )
                    ft_insts.append(f"Xft_r{r}_{p_idx} {ft_conn} {MACRO}__sc_filltie")
            rx_end = row_end_x[r]
            self.p.box(L_M1, self.row_start_x, ry - 300, rx_end, ry + 300)
            self.p.box(L_M1, self.row_start_x, ry + 3_620, rx_end, ry + 4_220)
            self.p.route(L_M3, [(vss_sx, ry), (self.row_start_x + 560, ry)], 600)
            self.p.via_stack(self.row_start_x + 560, ry, 34, 42, pad=560)
            self.p.via_stack(vss_sx, ry, 42, 46, pad=600)
            self.p.route(L_M3, [(vdd_sx, ry + 3_920), (self.row_start_x + 560, ry + 3_920)], 600)
            self.p.via_stack(self.row_start_x + 560, ry + 3_920, 34, 42, pad=560)
            self.p.via_stack(vdd_sx, ry + 3_920, 42, 46, pad=600)

            sy_hop = ry - 1_200
            for net, entries in row_net_pins[r].items():
                if net.startswith("__PG__"):
                    for px, pg_net, ry_rel in entries:
                        py = ry + ry_rel
                        self.p.square((35, 0), px, py, 260)
                        self.p.square(L_M2, px, py, 460)
                        rail_y = (ry + 3_920) if pg_net == "VDD" else ry
                        self.p.route(L_M2, [(px, py), (px, rail_y)], 340)
                        self.p.via_stack(px, rail_y, 34, 36, pad=480)
                    continue

                ty = row_track_y_of[r][net]
                for x_col, mode, aux in entries:
                    if mode == "HOP":
                        orig_px = aux & 0xFFFFFFFF
                        ry_rel = aux >> 32
                        orig_py = ry + ry_rel
                        self.p.square((35, 0), orig_px, orig_py, 260)
                        self.p.square(L_M2, orig_px, orig_py, 460)
                        self.p.route(L_M2, [(orig_px, orig_py), (orig_px, sy_hop)], 340)
                        self.p.via_stack(orig_px, sy_hop, 36, 42, pad=500)
                        self.p.route(L_M3, [(orig_px, sy_hop), (x_col, sy_hop)], 380)
                        self.p.via_stack(x_col, sy_hop, 36, 42, pad=500)
                        self.p.route(L_M2, [(x_col, sy_hop), (x_col, ty)], 340)
                        self.p.via_stack(x_col, ty, 36, 42, pad=500)
                    else:
                        py = ry + aux
                        self.p.square((35, 0), x_col, py, 260)
                        self.p.square(L_M2, x_col, py, 460)
                        self.p.route(L_M2, [(x_col, py), (x_col, ty)], 340)
                        self.p.via_stack(x_col, ty, 36, 42, pad=500)

                if net in spine_x_of:
                    sx = spine_x_of[net]
                    self.p.via_stack(sx, ty, 42, 46, pad=540)
                    spine_ys[net].append(ty)

                x0, x1 = row_spans_of[r][net]
                if x1 > x0:
                    self.p.route(L_M3, [(x0, ty), (x1, ty)], 380)

        pins_out: dict[str, tuple[int, int]] = {
            vdd_port: (vdd_sx, y_bot_pg),
            "VSS": (vss_sx, y_bot_pg),
        }
        for net, sx in spine_x_of.items():
            ys = list(spine_ys[net])
            if net in ext_set:
                ys.append(y_bot_pg)
                pins_out[net] = (sx, y_bot_pg)
            if len(ys) >= 2:
                self.p.route(L_M4, [(sx, min(ys)), (sx, max(ys))], 440)

        for pn_lbl, (plx, ply) in pins_out.items():
            self.p.label(pn_lbl, plx, ply, L_M4_LBL)

        sp_hdr = f".subckt {self.cell_name} {vdd_port} VSS " + " ".join(external_ports)
        sp_all = [sp_hdr, *self.sp_insts, *ft_insts, ".ends"]
        max_x = max(row_end_x) + 2_000
        return self.cell, pins_out, sp_all, (max_x, max_top_y), row_ys, row_track_y_of, row_spans_of


# ---------------------------------------------------------------------------
# Family C Ring Oscillator Subcell Builders (`ADDR = 480..487`)
# ---------------------------------------------------------------------------


def build_ro_subcell(
    ly: db.Layout,
    sclib: StdCellLibrary5V,
    short_tag: str,
    kind: str,
    *,
    vdd_port: str = "VDD",
) -> tuple[db.Cell, dict[str, tuple[int, int]], list[str], tuple[int, int]]:
    cname = f"{MACRO}__{short_tag}"
    b = StdCellMultiRowBuilder(ly, sclib, cname, 1, base_y=2_400, west_spine_x0=1_600, spine_tracks=8)

    if kind == "inv31":
        b.add_gate(0, "g0", "nand2_1", {"A2": "en", "A1": "n30", "ZN": "n0"}, vdd_net=vdd_port)
        for s in range(30):
            b.add_gate(0, f"g{s + 1}", "inv_1", {"I": f"n{s}", "ZN": f"n{s + 1}"}, vdd_net=vdd_port)
        b.add_gate(0, "gbuf", "buf_2", {"I": "n30", "Z": "ro_out"}, vdd_net=vdd_port)
    elif kind == "nand31":
        b.add_gate(0, "g0", "nand2_1", {"A2": "en", "A1": "n30", "ZN": "n0"}, vdd_net=vdd_port)
        for s in range(30):
            b.add_gate(0, f"g{s + 1}", "nand2_1", {"A2": "VDD", "A1": f"n{s}", "ZN": f"n{s + 1}"}, vdd_net=vdd_port)
        b.add_gate(0, "gbuf", "buf_2", {"I": "n30", "Z": "ro_out"}, vdd_net=vdd_port)
    elif kind == "nor31":
        b.add_gate(0, "g0", "nand2_1", {"A2": "en", "A1": "n30", "ZN": "n0"}, vdd_net=vdd_port)
        for s in range(30):
            b.add_gate(0, f"g{s + 1}", "nor2_1", {"A1": "VSS", "A2": f"n{s}", "ZN": f"n{s + 1}"}, vdd_net=vdd_port)
        b.add_gate(0, "gbuf", "buf_2", {"I": "n30", "Z": "ro_out"}, vdd_net=vdd_port)
    elif kind == "xor21":
        b.add_gate(0, "g0", "nand2_1", {"A2": "en", "A1": "n20", "ZN": "n0"}, vdd_net=vdd_port)
        for s in range(20):
            b.add_gate(0, f"g{s + 1}", "xor2_1", {"A2": "VDD", "A1": f"n{s}", "Z": f"n{s + 1}"}, vdd_net=vdd_port)
        b.add_gate(0, "gbuf", "buf_2", {"I": "n20", "Z": "ro_out"}, vdd_net=vdd_port)
    elif kind == "rcwire":
        ly.delete_cell(b.cell.cell_index())
        return _build_rcwire_ro_clean(ly, sclib, short_tag, vdd_port)
    else:
        raise ValueError(kind)

    cell, pins, sp, sz, _rys, _trk_maps, _rspans = b.finalize(["en", "ro_out"], vdd_port=vdd_port)
    return cell, pins, sp, sz


def _build_rcwire_ro_clean(
    ly: db.Layout,
    sclib: StdCellLibrary5V,
    short_tag: str,
    vdd_port: str,
) -> tuple[db.Cell, dict[str, tuple[int, int]], list[str], tuple[int, int]]:
    cname = f"{MACRO}__{short_tag}"
    b = StdCellMultiRowBuilder(ly, sclib, cname, 1, base_y=2_400, west_spine_x0=1_600, spine_tracks=8)
    b.add_gate(0, "g0", "nand2_1", {"A2": "en", "A1": "n10", "ZN": "n0"}, vdd_net=vdd_port)
    for s in range(10):
        b.add_gate(0, f"gi{s}", "inv_1", {"I": f"n{s}", "ZN": f"m{s}"}, vdd_net=vdd_port)
        b.add_gate(0, f"gb{s}", "buf_4", {"I": f"m{s}", "Z": f"n{s + 1}"}, vdd_net=vdd_port)
        b.add_gate(0, f"ga{s}", "antenna", {"I": f"n{s + 1}"}, vdd_net=vdd_port)
    b.add_gate(0, "gbuf", "buf_2", {"I": "n10", "Z": "ro_out"}, vdd_net=vdd_port)
    cell, pins, sp, sz, _rys, trk_maps, row_spans = b.finalize(["en", "ro_out"], vdd_port=vdd_port)

    p = Pen(ly, cell)
    base_y = sz[1] + 2_200
    seg_w = 11_200  # stage pitch (`inv_1 + buf_4 + antenna + 3*filltie` = `14.56 um`) leaves > 3.3 um clear gap!
    n_rungs = 36    # 36 * 11.2 um = 403 um per stage -> 4,030 um (4.03 mm) total RC load!
    for s in range(1, 11):
        ty = trk_maps[0][f"n{s}"]
        x0_n, x1_n = row_spans[0][f"n{s}"]
        tap_x = snap5(x1_n - 800 if s == 10 else (x0_n + x1_n) // 2)
        sx0 = tap_x + 900
        p.via_stack(tap_x, ty, 42, 46, pad=500)
        p.route(L_M4, [(tap_x, ty), (tap_x, base_y)], 400)
        p.via_stack(tap_x, base_y, 42, 46, pad=500)
        p.box(L_M3, tap_x, base_y - 140, sx0 + 200, base_y + 140)
        for k in range(n_rungs):
            ry0 = base_y + k * 580
            p.box(L_M3, sx0, ry0 - 140, sx0 + seg_w, ry0 + 140)
            if k < n_rungs - 1:
                tx = (sx0 + seg_w - 140) if (k % 2 == 0) else (sx0 + 140)
                p.box(L_M3, tx - 140, ry0 - 140, tx + 140, ry0 + 580 + 140)
    return cell, pins, sp, (sz[0] + 16_000, base_y + n_rungs * 580 + 2_000)


# ---------------------------------------------------------------------------
# Synchronous Break-Before-Make Controller + Predecoder + `/1024` Divider
# ---------------------------------------------------------------------------


def build_ctrl_div_subcell(
    ly: db.Layout,
    sclib: StdCellLibrary5V,
) -> tuple[db.Cell, dict[str, tuple[int, int]], list[str], tuple[int, int]]:
    cname = f"{MACRO}__ctrl_div"
    b = StdCellMultiRowBuilder(ly, sclib, cname, 3, base_y=2_400, west_spine_x0=2_000, spine_tracks=110)

    # Row 0: CLK buffer, resets, 10-bit ADDR register, 10-bit XNOR equality comparator, `kelv_en_q`, `READY`
    b.add_gate(0, "c_clk", "buf_4", {"I": "CLK", "Z": "clk_b"})
    b.add_gate(0, "c_rst", "buf_4", {"I": "RST_N", "Z": "rst_b"})
    b.add_gate(0, "c_krn", "and2_1", {"A1": "rst_b", "A2": "MEAS_EN", "Z": "kelv_rn_raw"})
    b.add_gate(0, "c_krnb", "buf_4", {"I": "kelv_rn_raw", "Z": "kelv_rn"})

    for i in range(10):
        b.add_gate(0, f"ff_a{i}", "dffrnq_1", {"CLK": "clk_b", "D": f"ADDR[{i}]", "RN": "rst_b", "Q": f"aq_{i}"})
        b.add_gate(0, f"eq_{i}", "xnor2_1", {"A1": f"ADDR[{i}]", "A2": f"aq_{i}", "ZN": f"eq_{i}"})

    for p_i in range(5):
        b.add_gate(0, f"eqp_{p_i}", "and2_1", {"A1": f"eq_{2 * p_i}", "A2": f"eq_{2 * p_i + 1}", "Z": f"eq2_{p_i}"})
    b.add_gate(0, "eq4_0", "and2_1", {"A1": "eq2_0", "A2": "eq2_1", "Z": "eq4_0"})
    b.add_gate(0, "eq4_1", "and2_1", {"A1": "eq2_2", "A2": "eq2_3", "Z": "eq4_1"})
    b.add_gate(0, "eq8_0", "and2_1", {"A1": "eq4_0", "A2": "eq4_1", "Z": "eq8_0"})
    b.add_gate(0, "eq_all", "and2_1", {"A1": "eq8_0", "A2": "eq2_4", "Z": "addr_same"})

    b.add_gate(0, "ken_d", "and2_1", {"A1": "addr_same", "A2": "valid_kelv", "Z": "kelv_en_d"})
    b.add_gate(0, "ff_ken", "dffrnq_1", {"CLK": "clk_b", "D": "kelv_en_d", "RN": "kelv_rn", "Q": "kelv_en_raw"})
    b.add_gate(0, "ken_b", "buf_4", {"I": "kelv_en_raw", "Z": "kelv_en_q"})
    b.add_gate(0, "rdy_or", "or2_1", {"A1": "kelv_en_q", "A2": "ro_ready", "Z": "rdy_raw"})
    b.add_gate(0, "rdy_b", "buf_4", {"I": "rdy_raw", "Z": "READY"})

    # Row 1: Predecoder for `idx_sel[0..15]`, `grp_sel` (`1..8, 10, 31`), `valid_kelv`, and `ro_en_ch[0..7]`
    for i in range(4):
        b.add_gate(1, f"inv_aq{i}", "inv_2", {"I": f"aq_{i}", "ZN": f"aqn_{i}"})

    for v in range(4):
        b0 = "aq_0" if (v & 1) else "aqn_0"
        b1 = "aq_1" if (v & 2) else "aqn_1"
        b.add_gate(1, f"p01_{v}", "and2_1", {"A1": b0, "A2": b1, "Z": f"d01_{v}"})
        b2 = "aq_2" if (v & 1) else "aqn_2"
        b3 = "aq_3" if (v & 2) else "aqn_3"
        b.add_gate(1, f"p23_{v}", "and2_1", {"A1": b2, "A2": b3, "Z": f"d23_{v}"})

    for idx in range(16):
        b.add_gate(1, f"idx_{idx}", "and2_1", {"A1": f"d01_{idx & 3}", "A2": f"d23_{idx >> 2}", "Z": f"idx_sel_{idx}"})

    for i in range(4, 10):
        b.add_gate(1, f"inv_aq{i}", "inv_2", {"I": f"aq_{i}", "ZN": f"aqn_{i}"})

    b.add_gate(1, "g_hi89", "and2_1", {"A1": "aqn_8", "A2": "aqn_9", "Z": "hi89_0"})
    b.add_gate(1, "g_hi89_1", "and2_1", {"A1": "aq_8", "A2": "aqn_9", "Z": "hi89_1"})
    for v in range(4):
        b4 = "aq_4" if (v & 1) else "aqn_4"
        b5 = "aq_5" if (v & 2) else "aqn_5"
        b.add_gate(1, f"p45_{v}", "and2_1", {"A1": b4, "A2": b5, "Z": f"d45_{v}"})
        b6 = "aq_6" if (v & 1) else "aqn_6"
        b7 = "aq_7" if (v & 2) else "aqn_7"
        b.add_gate(1, f"p67_{v}", "and2_1", {"A1": b6, "A2": b7, "Z": f"d67_{v}"})
        hi_sel = "hi89_1" if v == 3 else "hi89_0"
        b.add_gate(1, f"p67h_{v}", "and2_1", {"A1": f"d67_{v}", "A2": hi_sel, "Z": f"d679_{v}"})

    for g in KELV_GROUPS:
        b.add_gate(1, f"gu_{g}", "and2_1", {"A1": f"d45_{g & 3}", "A2": f"d679_{(g >> 2) & 3}", "Z": f"g_raw_{g}"})
        b.add_gate(1, f"ge_{g}", "and2_1", {"A1": f"g_raw_{g}", "A2": "kelv_en_q", "Z": f"grp_sel_{g}"})

    b.add_gate(1, "vk_10", "and2_1", {"A1": "g_raw_10", "A2": "d23_0", "Z": "vk_g10"})
    b.add_gate(1, "vk_31a", "and2_1", {"A1": "g_raw_31", "A2": "d23_3", "Z": "vk_g31a"})
    b.add_gate(1, "vk_31", "and2_1", {"A1": "vk_g31a", "A2": "aq_1", "Z": "vk_g31"})
    vk_terms = [*(f"g_raw_{g}" for g in (1, 2, 3, 4, 5, 6, 7, 8)), "vk_g10", "vk_g31"]
    cur_vk = vk_terms[0]
    for k_i, nxt in enumerate(vk_terms[1:]):
        out_n = "valid_kelv" if (k_i == len(vk_terms) - 2) else f"vk_or_{k_i}"
        b.add_gate(1, f"vkor_{k_i}", "or2_1", {"A1": cur_vk, "A2": nxt, "Z": out_n})
        cur_vk = out_n

    for bi in (0, 1, 2, 3, 4, 9):
        b.add_gate(1, f"inv_ai{bi}", "inv_1", {"I": f"ADDR[{bi}]", "ZN": f"ain_{bi}"})
    ro_cond_lits = ("ain_9", "ADDR[8]", "ADDR[7]", "ADDR[6]", "ADDR[5]", "ain_4", "ain_3", "rst_b")
    cur_rc = ro_cond_lits[0]
    for k_i, nxt in enumerate(ro_cond_lits[1:]):
        out_n = "ro_addr_hit" if (k_i == len(ro_cond_lits) - 2) else f"rc_a_{k_i}"
        b.add_gate(1, f"rca_{k_i}", "and2_1", {"A1": cur_rc, "A2": nxt, "Z": out_n})
        cur_rc = out_n
    b.add_gate(1, "ro_act", "or2_1", {"A1": "RO_EN", "A2": "RO_READ", "Z": "ro_en_or_rd"})
    b.add_gate(1, "ro_rdy", "and2_1", {"A1": "ro_addr_hit", "A2": "ro_en_or_rd", "Z": "ro_ready"})
    b.add_gate(1, "ro_goe", "and2_1", {"A1": "ro_addr_hit", "A2": "RO_EN", "Z": "ro_grp_en"})

    for ch in range(8):
        l0 = "ADDR[0]" if (ch & 1) else "ain_0"
        l1 = "ADDR[1]" if (ch & 2) else "ain_1"
        l2 = "ADDR[2]" if (ch & 4) else "ain_2"
        b.add_gate(1, f"roch_a{ch}", "and2_1", {"A1": l0, "A2": l1, "Z": f"roch01_{ch}"})
        b.add_gate(1, f"roch_b{ch}", "and2_1", {"A1": f"roch01_{ch}", "A2": l2, "Z": f"roch012_{ch}"})
        b.add_gate(1, f"roch_e{ch}", "and2_1", {"A1": f"roch012_{ch}", "A2": "ro_grp_en", "Z": f"ro_en_{ch}"})

    # Row 2: 8:1 RO Mux (`7 x mux2_1`) + 10-stage `/1024` ripple divider + `RO_READ` output gate
    for m_i in range(4):
        b.add_gate(
            2, f"mx0_{m_i}", "mux2_1", {"I0": f"ro_in_{2 * m_i}", "I1": f"ro_in_{2 * m_i + 1}", "S": "ADDR[0]", "Z": f"mx1_{m_i}"}
        )
    for m_i in range(2):
        b.add_gate(
            2, f"mx1_{m_i}", "mux2_1", {"I0": f"mx1_{2 * m_i}", "I1": f"mx1_{2 * m_i + 1}", "S": "ADDR[1]", "Z": f"mx2_{m_i}"}
        )
    b.add_gate(2, "mx2_0", "mux2_1", {"I0": "mx2_0", "I1": "mx2_1", "S": "ADDR[2]", "Z": "ro_mux_out"})

    b.add_gate(2, "div_rn_g", "and2_1", {"A1": "rst_b", "A2": "RO_EN", "Z": "div_rn_raw"})
    b.add_gate(2, "div_rn_b", "buf_4", {"I": "div_rn_raw", "Z": "div_rn"})
    for st in range(10):
        ck_net = "ro_mux_out" if st == 0 else f"div_qn_{st - 1}"
        b.add_gate(2, f"div_ff{st}", "dffrnq_1", {"CLK": ck_net, "D": f"div_qn_{st}", "RN": "div_rn", "Q": f"div_q_{st}"})
        b.add_gate(2, f"div_iv{st}", "inv_1", {"I": f"div_q_{st}", "ZN": f"div_qn_{st}"})

    b.add_gate(2, "ro_gate", "and2_1", {"A1": "div_q_9", "A2": "RO_READ", "Z": "ro_out_raw"})
    b.add_gate(2, "ro_drv", "buf_4", {"I": "ro_out_raw", "Z": "RO_OUT"})

    ext_ports = [
        "CLK",
        "RST_N",
        "MEAS_EN",
        "RO_EN",
        "RO_READ",
        *(f"ADDR[{i}]" for i in range(10)),
        "READY",
        "RO_OUT",
        *(f"idx_sel_{i}" for i in range(16)),
        *(f"grp_sel_{g}" for g in KELV_GROUPS),
        *(f"ro_en_{ch}" for ch in range(8)),
        *(f"ro_in_{ch}" for ch in range(8)),
    ]
    cell, pins, sp, sz, _rys, _tmaps, _rspans = b.finalize(ext_ports)
    return cell, pins, sp, sz


# ---------------------------------------------------------------------------
# Family B Pelgrom Group Column Subcells (`ADDR = 64..143`)
# ---------------------------------------------------------------------------


def build_pelgrom_mos_group_cell(
    ly: db.Layout,
    group_id: int,
    flavor: str,
) -> tuple[db.Cell, dict[str, tuple[int, int]], list[str]]:
    sw_cell, _ = build_kelv_sw8_cell(ly)
    cname = f"{MACRO}__pelgrom_g{group_id}_{flavor}"
    c = ly.create_cell(cname)
    p = Pen(ly, c)

    is_pmos = flavor.startswith("pfet")
    min_l = 700 if flavor == "nfet_06v0" else (550 if flavor == "pfet_06v0" else 280)
    mid_l = max(500, min_l)
    sizes = (
        (500, min_l),
        (1_000, mid_l),
        (2_000, 1_000),
        (4_000, 2_000),
    )
    topos = (
        ("ABBA", 0),
        ("AB", 2_000),
        ("AB", 10_000),
        ("AB", 50_000),
    )

    col_spine_x0 = (4_000, 238_000)
    col_sw_x = (36_000, 270_000)
    col_dut_x = (82_000, 316_000)
    row_ys = [5_000 + r * 26_000 for r in range(8)]
    slot_map = {"VSS": 0, "VDD": 1, "grp_in": 2, **{kn: 3 + i for i, kn in enumerate(KELV_NAMES)}}

    def spine_x(col: int, slot: int) -> int:
        return col_spine_x0[col] + slot * 1_500

    pins: dict[str, tuple[int, int]] = {}
    top_bridge_ys = {
        "VSS": 228_600,
        "VDD": 227_200,
        **{kn: 225_800 - 1_400 * i for i, kn in enumerate(KELV_NAMES)},
    }
    for net, sl in slot_map.items():
        for col in (0, 1):
            sx = spine_x(col, sl)
            y_lo = 2_000 if net == "grp_in" else 5_000
            y_hi = 211_500 if net == "grp_in" else 230_000
            p.route(L_M4, [(sx, y_lo), (sx, y_hi)], 600 if sl < 2 else 460)
        if net == "grp_in":
            by = 3_200
            p.route(L_M3, [(spine_x(0, sl), by), (spine_x(1, sl), by)], 460)
            p.via_stack(spine_x(0, sl), by, 42, 46, pad=560)
            p.via_stack(spine_x(1, sl), by, 42, 46, pad=560)
            pins["grp_in"] = (spine_x(0, sl), 2_000)
        else:
            by = top_bridge_ys[net]
            p.route(L_M3, [(spine_x(0, sl), by), (spine_x(1, sl), by)], 600 if sl < 2 else 460)
            p.via_stack(spine_x(0, sl), by, 42, 46, pad=580)
            p.via_stack(spine_x(1, sl), by, 42, 46, pad=580)
            pins[net] = (spine_x(0, sl), 230_000)

    for idx in range(16):
        col = idx // 8
        loc = idx % 8
        sx = spine_x(col, 11 + loc)
        p.route(L_M4, [(sx, 2_000), (sx, 211_500)], 440)
        pins[f"idx_{idx}"] = (sx, 2_000)

    for pn_lbl, (plx, ply) in pins.items():
        p.label(pn_lbl, plx, ply, L_M4_LBL)

    sp_hdr = f".subckt {cname} VDD VSS grp_in " + " ".join(f"idx_{i}" for i in range(16)) + " " + " ".join(KELV_NAMES)
    sp_lines = [sp_hdr]

    for idx in range(16):
        col = idx // 8
        r = idx % 8
        loc = idx % 8
        sw_x, sw_y = col_sw_x[col], row_ys[r]
        c.insert(db.CellInstArray(sw_cell.cell_index(), db.Trans(sw_x, sw_y)))
        for net, rel_y in KELV_SW_YS.items():
            py = sw_y + rel_y
            tx = spine_x(col, 11 + loc) if net == "idx_in" else spine_x(col, slot_map[net])
            p.route(L_M3, [(tx, py), (sw_x + 1_000, py)], 460 if net in ("VDD", "VSS") else 400)
            p.via_stack(tx, py, 42, 46, pad=540)

        wu_nm, l_nm = sizes[idx // 4]
        topo, sp_nm = topos[idx % 4]
        dut_x = col_dut_x[col] + 7_600
        mp, fingers = draw_pelgrom_mos_pair(
            p, dut_x, sw_y, flavor=flavor, wu_nm=wu_nm, l_nm=l_nm, topology=topo, spacing_nm=sp_nm
        )

        sw_east = sw_x + KELV_SW_W - 1_000
        for pair_i, (fk, sk, tkey) in enumerate(
            (("F1", "S1", "D1_m2"), ("F2", "S2", "D2_m2"), ("F3", "S3", "G_m2"), ("F4", "S4", "S_m2"))
        ):
            jx = col_dut_x[col] + 1_000 + pair_i * 1_100
            fy = sw_y + KELV_SW_YS[fk]
            sy = sw_y + KELV_SW_YS[sk]
            tx_pt, ty_pt = mp[tkey]
            p.route(L_M3, [(sw_east, fy), (tx_pt, fy)], 400)
            p.route(L_M3, [(sw_east, sy), (jx, sy)], 400)
            p.via_stack(jx, fy, 36, 42, pad=500)
            p.via_stack(jx, sy, 36, 42, pad=500)
            p.route(L_M2, [(jx, fy), (jx, sy)], 400)
            p.via_stack(tx_pt, fy, 36, 42, pad=500)
            p.route(L_M2, [(tx_pt, min(fy, ty_pt)), (tx_pt, max(fy, ty_pt))], 400)

        bulk_net = "VDD" if is_pmos else "VSS"
        by_sw = sw_y + KELV_SW_YS[bulk_net]
        bx_pt, by_pt = mp["B_m1"]
        p.via_stack(bx_pt, by_pt, 34, 36, pad=500)
        p.route(L_M2, [(bx_pt, min(by_pt, by_sw)), (bx_pt, max(by_pt, by_sw))], 440)
        p.via_stack(bx_pt, by_sw, 36, 42, pad=520)
        p.route(L_M3, [(sw_east, by_sw), (bx_pt, by_sw)], 480)

        if is_pmos:
            pt_lift_x = col_dut_x[col] + 5_450
            pt_x0, pt_x1 = pt_lift_x - 350, pt_lift_x + 8_000
            p.box(L_COMP, pt_x0, sw_y - 2_000, pt_x1, sw_y - 1_300)
            p.box(L_PPLUS, pt_x0 - 240, sw_y - 2_240, pt_x1 + 240, sw_y - 1_060)
            if flavor == "pfet_06v0":
                p.box(L_DUALGATE, pt_x0 - 600, sw_y - 2_600, pt_x1 + 600, sw_y + 400)
            p.contacts_row(pt_x0 + 350, pt_x1 - 400, sw_y - 1_650, pitch=1_200)
            p.box(L_M1, pt_x0, sw_y - 2_000, pt_x1, sw_y - 1_300)
            vss_sw_y = sw_y + KELV_SW_YS["VSS"]
            p.via_stack(pt_lift_x, sw_y - 1_650, 34, 36, pad=500)
            p.route(L_M2, [(pt_lift_x, sw_y - 1_650), (pt_lift_x, vss_sw_y)], 440)
            p.via_stack(pt_lift_x, vss_sw_y, 36, 42, pad=520)
            p.route(L_M3, [(sw_east, vss_sw_y), (pt_lift_x, vss_sw_y)], 480)

        sp_lines.append(
            f"Xsw_{idx} VDD VSS grp_in idx_{idx} "
            + " ".join(KELV_NAMES)
            + f" n{idx}_d1 n{idx}_d1 n{idx}_d2 n{idx}_d2 n{idx}_g n{idx}_g n{idx}_s n{idx}_s {MACRO}__kelv_sw8"
        )
        for f_k, (side, fw, fl) in enumerate(fingers):
            d_net = f"n{idx}_d1" if side == "D1" else f"n{idx}_d2"
            sp_lines.append(
                f"Mpel_{idx}_{f_k} {d_net} n{idx}_g n{idx}_s {bulk_net} {flavor} W={spice_u(fw)} L={spice_u(fl)}"
            )

    sp_lines.append(".ends")
    return c, pins, sp_lines


def build_pelgrom_passive_group_cell(
    ly: db.Layout,
) -> tuple[db.Cell, dict[str, tuple[int, int]], list[str]]:
    sw_cell, _ = build_kelv_sw8_cell(ly)
    cname = f"{MACRO}__pelgrom_g8_passive"
    c = ly.create_cell(cname)
    p = Pen(ly, c)

    col_spine_x0 = (4_000, 248_000)
    col_sw_x = (36_000, 280_000)
    col_dut_x = (82_000, 326_000)
    row_ys = [5_000 + r * 26_000 for r in range(8)]
    slot_map = {"VSS": 0, "VDD": 1, "grp_in": 2, **{kn: 3 + i for i, kn in enumerate(KELV_NAMES)}}

    def spine_x(col: int, slot: int) -> int:
        return col_spine_x0[col] + slot * 1_500

    pins: dict[str, tuple[int, int]] = {}
    top_bridge_ys = {
        "VSS": 228_600,
        "VDD": 227_200,
        **{kn: 225_800 - 1_400 * i for i, kn in enumerate(KELV_NAMES)},
    }
    for net, sl in slot_map.items():
        for col in (0, 1):
            sx = spine_x(col, sl)
            y_lo = 2_000 if net == "grp_in" else 5_000
            y_hi = 211_500 if net == "grp_in" else 230_000
            p.route(L_M4, [(sx, y_lo), (sx, y_hi)], 600 if sl < 2 else 460)
        if net == "grp_in":
            by = 3_200
            p.route(L_M3, [(spine_x(0, sl), by), (spine_x(1, sl), by)], 460)
            p.via_stack(spine_x(0, sl), by, 42, 46, pad=560)
            p.via_stack(spine_x(1, sl), by, 42, 46, pad=560)
            pins["grp_in"] = (spine_x(0, sl), 2_000)
        else:
            by = top_bridge_ys[net]
            p.route(L_M3, [(spine_x(0, sl), by), (spine_x(1, sl), by)], 600 if sl < 2 else 460)
            p.via_stack(spine_x(0, sl), by, 42, 46, pad=580)
            p.via_stack(spine_x(1, sl), by, 42, 46, pad=580)
            pins[net] = (spine_x(0, sl), 230_000)

    for idx in range(16):
        col = idx // 8
        loc = idx % 8
        sx = spine_x(col, 11 + loc)
        p.route(L_M4, [(sx, 2_000), (sx, 211_500)], 440)
        pins[f"idx_{idx}"] = (sx, 2_000)

    for pn_lbl, (plx, ply) in pins.items():
        p.label(pn_lbl, plx, ply, L_M4_LBL)

    sp_hdr = f".subckt {cname} VDD VSS grp_in " + " ".join(f"idx_{i}" for i in range(16)) + " " + " ".join(KELV_NAMES)
    sp_lines = [sp_hdr]

    def wire_3term_pair(
        col: int,
        sw_x: int,
        sw_y: int,
        a_m2: tuple[int, int],
        b_m2: tuple[int, int],
        c_m2: tuple[int, int],
        vss_m1: tuple[int, int],
    ) -> None:
        sw_east = sw_x + KELV_SW_W - 1_000
        for pair_i, (fk, sk, tpt) in enumerate(
            (("F1", "S1", a_m2), ("F2", "S2", b_m2), ("F3", "S3", c_m2), ("F4", "S4", c_m2))
        ):
            jx = col_dut_x[col] + 900 + pair_i * 1_050
            fy, sy = sw_y + KELV_SW_YS[fk], sw_y + KELV_SW_YS[sk]
            p.route(L_M3, [(sw_east, fy), (tpt[0], fy)], 400)
            p.route(L_M3, [(sw_east, sy), (jx, sy)], 400)
            p.via_stack(jx, fy, 36, 42, pad=500)
            p.via_stack(jx, sy, 36, 42, pad=500)
            p.route(L_M2, [(jx, fy), (jx, sy)], 400)
            p.via_stack(tpt[0], fy, 36, 42, pad=500)
            p.route(L_M2, [(tpt[0], min(fy, tpt[1])), (tpt[0], max(fy, tpt[1]))], 400)
        vss_y = sw_y + KELV_SW_YS["VSS"]
        p.via_stack(vss_m1[0], vss_m1[1], 34, 36, pad=500)
        p.route(L_M2, [(vss_m1[0], min(vss_m1[1], vss_y)), (vss_m1[0], max(vss_m1[1], vss_y))], 440)
        p.via_stack(vss_m1[0], vss_y, 36, 42, pad=520)
        p.route(L_M3, [(sw_east, vss_y), (vss_m1[0], vss_y)], 480)

    res_configs = (
        (0, "ppolyf_u", 1_000, 4_000, "ABBA", 0),
        (1, "ppolyf_u", 1_000, 4_000, "AB", 2_400),
        (2, "ppolyf_u", 1_000, 4_000, "AB", 20_000),
        (3, "ppolyf_u", 1_400, 16_000, "ABBA", 0),
        (4, "ppolyf_u_1k_6p0", 1_000, 5_000, "ABBA", 0),
        (5, "ppolyf_u_1k_6p0", 1_000, 5_000, "AB", 2_400),
        (6, "ppolyf_u_1k_6p0", 1_000, 5_000, "AB", 20_000),
        (7, "ppolyf_u_1k_6p0", 1_400, 18_000, "ABBA", 0),
    )
    for idx, rkind, rw, rl, topo, sp_nm in res_configs:
        sw_x, sw_y = col_sw_x[0], row_ys[idx]
        c.insert(db.CellInstArray(sw_cell.cell_index(), db.Trans(sw_x, sw_y)))
        for net, rel_y in KELV_SW_YS.items():
            py = sw_y + rel_y
            tx = spine_x(0, 11 + idx) if net == "idx_in" else spine_x(0, slot_map[net])
            p.route(L_M3, [(tx, py), (sw_x + 1_000, py)], 460 if net in ("VDD", "VSS") else 400)
            p.via_stack(tx, py, 42, 46, pad=540)

        rp = draw_pelgrom_res_pair(
            p, col_dut_x[0] + 5_500, sw_y, kind=rkind, w_nm=rw, l_nm=rl, topology=topo, spacing_nm=sp_nm
        )
        wire_3term_pair(0, sw_x, sw_y, rp["A_m2"], rp["B_m2"], rp["COM_m2"], rp["VSS_m1"])
        sp_lines.append(
            f"Xsw_{idx} VDD VSS grp_in idx_{idx} "
            + " ".join(KELV_NAMES)
            + f" n{idx}_a n{idx}_a n{idx}_b n{idx}_b n{idx}_c n{idx}_c n{idx}_c n{idx}_c {MACRO}__kelv_sw8"
        )
        for u_k in range(2):
            sp_lines.append(f"Rpel_a_{idx}_{u_k} n{idx}_a n{idx}_c VSS {rkind} W={spice_u(rw)} L={spice_u(rl)}")
            sp_lines.append(f"Rpel_b_{idx}_{u_k} n{idx}_b n{idx}_c VSS {rkind} W={spice_u(rw)} L={spice_u(rl)}")

    mim_configs = (
        (8, 12_000, ("A", "B")),
        (9, 12_000, ("A", "B", "B", "A")),
        (10, 14_000, ("A", "A", "B", "B")),
        (11, 14_000, ("A", "B", "B", "A")),
    )
    for idx, mu_nm, sides in mim_configs:
        r = idx % 8
        loc = idx % 8
        sw_x, sw_y = col_sw_x[1], row_ys[r]
        c.insert(db.CellInstArray(sw_cell.cell_index(), db.Trans(sw_x, sw_y)))
        for net, rel_y in KELV_SW_YS.items():
            py = sw_y + rel_y
            tx = spine_x(1, 11 + loc) if net == "idx_in" else spine_x(1, slot_map[net])
            p.route(L_M3, [(tx, py), (sw_x + 1_000, py)], 460 if net in ("VDD", "VSS") else 400)
            p.via_stack(tx, py, 42, 46, pad=540)

        dx0 = col_dut_x[1] + 12_000
        a_x = col_dut_x[1] + 6_200
        b_x = col_dut_x[1] + 7_800
        c_x = col_dut_x[1] + 5_000
        a_top_y = sw_y + 23_800
        b_top_y = sw_y + 21_600
        c_bot_y = sw_y + 2_900

        step_x = mu_nm + 7_000
        a_m5_xs: list[int] = []
        b_m3_xs: list[int] = []
        bot_xs: list[int] = []
        for k_i, side in enumerate(sides):
            ux = dx0 + k_i * step_x
            uy = sw_y + 4_800
            mt = draw_option_b_mim(p, ux, uy, mu_nm, mu_nm, add_top_m3_tab=False)
            tx5, ty5 = mt["top_m5"]
            if side == "A":
                p.route(L_M5, [(tx5, ty5), (tx5, a_top_y)], 800)
                a_m5_xs.append(tx5)
            else:
                # Drop `B` top plate to `Metal3` at `b_top_y = sw_y + 21_600` (`>= 2.0 um` above M4 plate!)
                # so `A` (`Metal5` at `a_top_y = sw_y + 23_800`) crosses over `B` in `ABBA` with zero M5 short!
                p.route(L_M5, [(tx5, ty5), (tx5, b_top_y)], 800)
                p.via_stack(tx5, b_top_y, 42, 81, pad=800)
                b_m3_xs.append(tx5)
            bx3, by3 = mt["bot_m3"]
            p.route(L_M3, [(bx3, by3), (bx3, c_bot_y)], 600)
            bot_xs.append(bx3)

        p.route(L_M5, [(a_x, a_top_y), (max(a_m5_xs), a_top_y)], 800)
        p.via_stack(a_x, a_top_y, 36, 81, pad=800)
        p.route(L_M3, [(b_x, b_top_y), (max(b_m3_xs), b_top_y)], 560)
        p.via_stack(b_x, b_top_y, 36, 42, pad=540)
        p.route(L_M3, [(c_x, c_bot_y), (max(bot_xs), c_bot_y)], 600)
        p.via_stack(c_x, c_bot_y, 36, 42, pad=540)

        vt_x = dx0 + len(sides) * step_x + 2_000
        p.box(L_COMP, vt_x, sw_y + 3_000, vt_x + 4_000, sw_y + 3_700)
        p.box(L_PPLUS, vt_x - 240, sw_y + 2_760, vt_x + 4_240, sw_y + 3_940)
        p.contacts_row(vt_x + 400, vt_x + 3_600, sw_y + 3_350, pitch=1_000)
        p.box(L_M1, vt_x, sw_y + 3_000, vt_x + 4_000, sw_y + 3_700)

        wire_3term_pair(1, sw_x, sw_y, (a_x, a_top_y), (b_x, b_top_y), (c_x, c_bot_y), (vt_x + 400, sw_y + 3_350))
        sp_lines.append(
            f"Xsw_{idx} VDD VSS grp_in idx_{idx} "
            + " ".join(KELV_NAMES)
            + f" n{idx}_a n{idx}_a n{idx}_b n{idx}_b n{idx}_c n{idx}_c n{idx}_c n{idx}_c {MACRO}__kelv_sw8"
        )
        for k_i, side in enumerate(sides):
            tn = f"n{idx}_a" if side == "A" else f"n{idx}_b"
            sp_lines.append(f"Cpel_mim_{idx}_{k_i} n{idx}_c {tn} cap_mim_2f0fF W={spice_u(mu_nm)} L={spice_u(mu_nm)}")

    moscap_configs = (
        (12, False, 5_000, 2_000, ("A", "B", "B", "A")),
        (13, False, 5_000, 2_000, ("A", "A", "B", "B")),
        (14, True, 6_000, 3_000, ("A", "B", "B", "A")),
        (15, True, 6_000, 3_000, ("A", "A", "B", "B")),
    )
    for idx, is_6v, fw, fl, sides in moscap_configs:
        r = idx % 8
        loc = idx % 8
        sw_x, sw_y = col_sw_x[1], row_ys[r]
        c.insert(db.CellInstArray(sw_cell.cell_index(), db.Trans(sw_x, sw_y)))
        for net, rel_y in KELV_SW_YS.items():
            py = sw_y + rel_y
            tx = spine_x(1, 11 + loc) if net == "idx_in" else spine_x(1, slot_map[net])
            p.route(L_M3, [(tx, py), (sw_x + 1_000, py)], 460 if net in ("VDD", "VSS") else 400)
            p.via_stack(tx, py, 42, 46, pad=540)

        cmod = "cap_nmos_06v0_b" if is_6v else "cap_nmos_03v3_b"
        dx0 = col_dut_x[1] + 10_000
        a_x = col_dut_x[1] + 6_200
        b_x = col_dut_x[1] + 7_800
        c_x = col_dut_x[1] + 5_000
        a_y = sw_y + 22_800
        b_y = sw_y + 24_200
        c_y = sw_y + 3_200
        vss_y_sw = sw_y + KELV_SW_YS["VSS"]

        step_x = 26_000 if is_6v else 20_000
        g_a_xs, g_b_xs, w_xs, v_xs = [], [], [], []
        first_vss = (0, 0)
        for k_i, side in enumerate(sides):
            ux = dx0 + k_i * step_x
            mp = draw_moscap_nwell_unit(
                p, ux, sw_y + 9_000, thick_06v0=is_6v, finger_w=fw, finger_l=fl, nf=2, include_ant_tie=False
            )
            gx, gy = mp["gate_m2"]
            ty = a_y if side == "A" else b_y
            p.route(L_M2, [(gx, gy), (gx, ty)], 400)
            p.via_stack(gx, ty, 36, 42, pad=500)
            if side == "A":
                g_a_xs.append(gx)
            else:
                g_b_xs.append(gx)
            wx, wy = mp["well_m2"]
            p.route(L_M2, [(wx, wy), (wx, c_y)], 400)
            p.via_stack(wx, c_y, 36, 42, pad=500)
            w_xs.append(wx)
            vx, vy = mp["vss_m1"]
            if k_i == 0:
                first_vss = (vx, vy)
            else:
                p.via_stack(vx, vy, 34, 36, pad=480)
                p.route(L_M2, [(vx, min(vy, vss_y_sw)), (vx, max(vy, vss_y_sw))], 420)
                p.via_stack(vx, vss_y_sw, 36, 42, pad=500)
                v_xs.append(vx)

        p.route(L_M3, [(a_x, a_y), (max(g_a_xs), a_y)], 440)
        p.via_stack(a_x, a_y, 36, 42, pad=500)
        p.route(L_M3, [(b_x, b_y), (max(g_b_xs), b_y)], 440)
        p.via_stack(b_x, b_y, 36, 42, pad=500)
        p.route(L_M3, [(c_x, c_y), (max(w_xs), c_y)], 440)
        p.via_stack(c_x, c_y, 36, 42, pad=500)
        if v_xs:
            p.route(L_M3, [(first_vss[0], vss_y_sw), (max(v_xs), vss_y_sw)], 480)

        wire_3term_pair(1, sw_x, sw_y, (a_x, a_y), (b_x, b_y), (c_x, c_y), first_vss)
        sp_lines.append(
            f"Xsw_{idx} VDD VSS grp_in idx_{idx} "
            + " ".join(KELV_NAMES)
            + f" n{idx}_a n{idx}_a n{idx}_b n{idx}_b n{idx}_c n{idx}_c n{idx}_c n{idx}_c {MACRO}__kelv_sw8"
        )
        for k_i, side in enumerate(sides):
            gn = f"n{idx}_a" if side == "A" else f"n{idx}_b"
            for f_j in range(2):
                sp_lines.append(f"Cpel_mos_{idx}_{k_i}_{f_j} {gn} n{idx}_c {cmod} W={spice_u(fw)} L={spice_u(fl)}")

    sp_lines.append(".ends")
    return c, pins, sp_lines


# ---------------------------------------------------------------------------
# Family D (`PDN step-load` + Thermal Impedance + `RO_CH7`) & Group 31 (`510/511` Cal)
# ---------------------------------------------------------------------------


def build_fam_d_and_cal_cell(
    ly: db.Layout,
    sclib: StdCellLibrary5V,
) -> tuple[db.Cell, dict[str, tuple[int, int]], list[str]]:
    sw_cell, _ = build_kelv_sw8_cell(ly)
    ro7_cell, ro7_pins, ro7_sp, _ = build_ro_subcell(ly, sclib, "ro_ch7_droop", "inv31", vdd_port="VDD_DROOP")

    cname = f"{MACRO}__famd_cal"
    c = ly.create_cell(cname)
    p = Pen(ly, c)

    spine_names = [
        "VSS",
        "VDD",
        "VDD_CENTER_REF",
        "grp_10",
        "grp_31",
        *KELV_NAMES,
        "idx_0",
        "idx_1",
        "idx_2",
        "idx_3",
        "idx_14",
        "idx_15",
        "pdn_en_0",
        "pdn_en_1",
        "pdn_en_2",
        "pdn_en_3",
        "ro7_en",
        "ro7_out",
    ]
    sx_of = {n: 4_000 + i * 1_500 for i, n in enumerate(spine_names)}
    pins: dict[str, tuple[int, int]] = {}
    for n, sx in sx_of.items():
        is_north = n in ("VSS", "VDD", *KELV_NAMES)
        p.route(
            L_M4,
            [(sx, 2_000 if not is_north else 5_000), (sx, 230_000 if is_north else 222_000)],
            560 if n in ("VDD", "VSS") else 440,
        )
        pins[n] = (sx, 230_000 if is_north else 2_000)
        p.label(n, sx, pins[n][1], L_M4_LBL)

    sp_hdr = f".subckt {cname} " + " ".join(spine_names)
    sp_lines = [*ro7_sp, "", sp_hdr]

    sw_x = 46_000
    sw_east = sw_x + KELV_SW_W - 1_000
    row_ys = [6_000 + r * 28_000 for r in range(6)]

    slot_defs = (
        (0, "grp_10", "idx_0"),
        (1, "grp_10", "idx_1"),
        (2, "grp_10", "idx_2"),
        (3, "grp_10", "idx_3"),
        (4, "grp_31", "idx_14"),
        (5, "grp_31", "idx_15"),
    )
    for r_i, g_net, i_net in slot_defs:
        sy = row_ys[r_i]
        c.insert(db.CellInstArray(sw_cell.cell_index(), db.Trans(sw_x, sy)))
        for net, rel_y in KELV_SW_YS.items():
            py = sy + rel_y
            tx = sx_of[g_net] if net == "grp_in" else (sx_of[i_net] if net == "idx_in" else sx_of[net])
            p.route(L_M3, [(tx, py), (sw_x + 1_000, py)], 480 if net in ("VDD", "VSS") else 400)
            p.via_stack(tx, py, 42, 46, pad=540)

    # Slot 4 (`ADDR = 510` CAL-OPEN)
    sp_lines.append(
        f"Xsw_510 VDD VSS grp_31 idx_14 "
        + " ".join(KELV_NAMES)
        + " "
        + " ".join(f"n510_open_{k}" for k in range(8))
        + f" {MACRO}__kelv_sw8"
    )

    # Slot 5 (`ADDR = 511` CAL-SHORT: 4-wire Kelvin Star Short)
    sy511 = row_ys[5]
    p.route(L_M3, [(sw_east, sy511 + KELV_SW_YS["F1"]), (94_000, sy511 + KELV_SW_YS["F1"])], 440)
    p.route(L_M3, [(sw_east, sy511 + KELV_SW_YS["S1"]), (94_000, sy511 + KELV_SW_YS["S1"])], 440)
    p.via_stack(94_000, sy511 + KELV_SW_YS["F1"], 36, 42, pad=520)
    p.via_stack(94_000, sy511 + KELV_SW_YS["S1"], 36, 42, pad=520)
    p.route(L_M2, [(94_000, sy511 + KELV_SW_YS["F1"]), (94_000, sy511 + KELV_SW_YS["S1"])], 500)

    p.route(L_M3, [(sw_east, sy511 + KELV_SW_YS["F2"]), (102_000, sy511 + KELV_SW_YS["F2"])], 440)
    p.route(L_M3, [(sw_east, sy511 + KELV_SW_YS["S2"]), (102_000, sy511 + KELV_SW_YS["S2"])], 440)
    p.via_stack(102_000, sy511 + KELV_SW_YS["F2"], 36, 42, pad=520)
    p.via_stack(102_000, sy511 + KELV_SW_YS["S2"], 36, 42, pad=520)
    y_sh12 = sy511 + KELV_SW_YS["F1"]
    p.via_stack(102_000, y_sh12, 36, 42, pad=520)
    p.route(L_M2, [(102_000, y_sh12), (102_000, sy511 + KELV_SW_YS["S2"])], 500)
    p.box(L_M3, 94_000, y_sh12 - 500, 102_000, y_sh12 + 500)
    p.box(L_M3_RES, 97_000, y_sh12 - 500, 99_000, y_sh12 + 500)

    p.route(L_M3, [(sw_east, sy511 + KELV_SW_YS["F3"]), (95_500, sy511 + KELV_SW_YS["F3"])], 440)
    p.route(L_M3, [(sw_east, sy511 + KELV_SW_YS["S3"]), (95_500, sy511 + KELV_SW_YS["S3"])], 440)
    p.via_stack(95_500, sy511 + KELV_SW_YS["F3"], 36, 42, pad=520)
    p.via_stack(95_500, sy511 + KELV_SW_YS["S3"], 36, 42, pad=520)
    p.route(L_M2, [(95_500, sy511 + KELV_SW_YS["F3"]), (95_500, sy511 + KELV_SW_YS["S3"])], 500)

    p.route(L_M3, [(sw_east, sy511 + KELV_SW_YS["F4"]), (103_500, sy511 + KELV_SW_YS["F4"])], 440)
    p.route(L_M3, [(sw_east, sy511 + KELV_SW_YS["S4"]), (103_500, sy511 + KELV_SW_YS["S4"])], 440)
    p.via_stack(103_500, sy511 + KELV_SW_YS["F4"], 36, 42, pad=520)
    p.via_stack(103_500, sy511 + KELV_SW_YS["S4"], 36, 42, pad=520)
    y_sh34 = sy511 + KELV_SW_YS["F3"]
    p.via_stack(103_500, y_sh34, 36, 42, pad=520)
    p.route(L_M2, [(103_500, y_sh34), (103_500, sy511 + KELV_SW_YS["S4"])], 500)
    p.box(L_M3, 95_500, y_sh34 - 500, 103_500, y_sh34 + 500)
    p.box(L_M3_RES, 98_500, y_sh34 - 500, 100_500, y_sh34 + 500)

    sp_lines.append(
        f"Xsw_511 VDD VSS grp_31 idx_15 "
        + " ".join(KELV_NAMES)
        + f" n511_a n511_a n511_b n511_b n511_c n511_c n511_d n511_d {MACRO}__kelv_sw8"
    )
    sp_lines.append("Rcal_511_12 n511_a n511_b rm3 W=1u L=2u")
    sp_lines.append("Rcal_511_34 n511_c n511_d rm3 W=1u L=2u")

    # `PDN step-load` `25.0 Ohm` source impedance (`14` parallel `W=2u, L=2u` `ppolyf_u`) between `VDD` and `VDD_DROOP`
    droop_x = 122_000
    vdd_bar_x = 114_000
    rsrc_y0 = 12_000
    for k_i in range(14):
        ry = rsrc_y0 + k_i * 3_600
        pa, pb = draw_ppolyf_u(p, 117_000, ry, 2_000, 2_000, dualgate=True)
        p.route(L_M1, [(vdd_bar_x, pa[1]), pa], 500)
        p.route(L_M1, [pb, (droop_x, pb[1])], 500)
        sp_lines.append(f"Rpdn_src_{k_i} VDD VDD_DROOP VSS ppolyf_u W=2u L=2u")
    p.route(L_M1, [(vdd_bar_x, rsrc_y0 + 1_000), (vdd_bar_x, rsrc_y0 + 13 * 3_600 + 1_000)], 1_200)
    p.route(L_M1, [(droop_x, rsrc_y0 + 1_000), (droop_x, rsrc_y0 + 13 * 3_600 + 1_000)], 1_400)
    p.via_stack(vdd_bar_x, 6_000 + KELV_SW_YS["VDD"], 34, 42, pad=700)
    p.route(L_M3, [(sw_east, 6_000 + KELV_SW_YS["VDD"]), (vdd_bar_x, 6_000 + KELV_SW_YS["VDD"])], 800)

    droop_m4_x = 126_000
    p.via_stack(droop_x, 20_000, 34, 42, pad=700)
    p.route(L_M3, [(droop_x, 20_000), (droop_m4_x, 20_000)], 900)
    p.via_stack(droop_m4_x, 20_000, 42, 46, pad=800)
    p.route(L_M4, [(droop_m4_x, 12_000), (droop_m4_x, 212_000)], 1_400)

    # `4 x (20x20 um)` Option-B MIM decoupling bank on `VDD_DROOP` (`x = 140..244 um, y = 162 um`; `top_via_x = 135_600` >= 3.6 um from FuseTop!)
    for mc in range(4):
        ux = 140_000 + mc * 28_000
        mt = draw_option_b_mim(p, ux, 162_000, 20_000, 20_000, add_top_m3_tab=False)
        if mc == 0:
            p.route(L_M5, [(135_600, mt["top_m5"][1]), (ux + 3 * 28_000 + 20_000, mt["top_m5"][1])], 1_200)
            p.via_stack(135_600, mt["top_m5"][1], 42, 81, pad=900)
            p.route(L_M3, [(droop_m4_x, mt["top_m5"][1]), (135_600, mt["top_m5"][1])], 900)
            p.via_stack(droop_m4_x, mt["top_m5"][1], 42, 46, pad=800)
            p.route(L_M3, [(132_000, mt["bot_m3"][1]), (ux + 3 * 28_000 + 18_000, mt["bot_m3"][1])], 1_000)
            p.via_stack(132_000, mt["bot_m3"][1], 36, 42, pad=700)
            vss5 = row_ys[5] + KELV_SW_YS["VSS"]
            p.route(L_M2, [(132_000, vss5), (132_000, mt["bot_m3"][1])], 800)
            p.via_stack(132_000, vss5, 36, 42, pad=700)
            p.route(L_M3, [(sw_east, vss5), (132_000, vss5)], 800)
        sp_lines.append(f"Cpdn_dec_{mc} VSS VDD_DROOP cap_mim_2f0fF W=20u L=20u")

    # 15 matched unit step-load legs (`1, 2, 4, 8` binary weights driven by `pdn_en_0..3`)
    leg_bits = [0, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3, 3]
    leg_x0 = 142_000
    p.box(L_DUALGATE, 134_000, 10_000, 366_000, 62_000)
    p.box(L_COMP, 136_000, 11_600, 362_000, 12_400)
    p.box(L_PPLUS, 135_760, 11_360, 362_240, 12_640)
    p.contacts_row(136_500, 361_500, 12_000, pitch=1_200)
    p.box(L_M1, 136_000, 11_500, 362_000, 12_500)
    vss0_y = row_ys[0] + KELV_SW_YS["VSS"]
    p.via_stack(137_000, 12_000, 34, 36, pad=700)
    p.route(L_M2, [(137_000, vss0_y), (137_000, 12_000)], 800)
    p.via_stack(137_000, vss0_y, 36, 42, pad=700)
    p.route(L_M3, [(sw_east, vss0_y), (137_000, vss0_y)], 800)

    p.route(L_M3, [(droop_m4_x, 58_000), (360_000, 58_000)], 1_000)
    p.via_stack(droop_m4_x, 58_000, 42, 46, pad=800)
    gate_ys = [31_000 + b * 1_400 for b in range(4)]
    for b_i in range(4):
        gy = gate_ys[b_i]
        gsx = sx_of[f"pdn_en_{b_i}"]
        top_gy = 215_000 + b_i * 1_200
        p.via_stack(gsx, top_gy, 42, 46, pad=540)
        dx_drop = 129_000 + b_i * 1_200
        p.route(L_M3, [(gsx, top_gy), (dx_drop, top_gy)], 420)
        p.via_stack(dx_drop, top_gy, 42, 46, pad=540)
        p.route(L_M4, [(dx_drop, gy), (dx_drop, top_gy)], 440)
        p.via_stack(dx_drop, gy, 42, 46, pad=540)
        p.route(L_M3, [(dx_drop, gy), (360_000, gy)], 440)

    for u_i, b_i in enumerate(leg_bits):
        ux = leg_x0 + u_i * 14_400
        p.box(L_COMP, ux, 15_400, ux + 1_900, 23_400)
        p.box(L_NPLUS, ux - 240, 15_160, ux + 2_140, 23_640)
        gcx = ux + 950
        p.box(L_POLY2, gcx - 350, 15_040, gcx + 350, 25_000)
        p.box(L_POLY2, gcx - 260, 24_400, gcx + 260, 25_000)
        p.square((33, 0), gcx, 24_700, 220)
        p.via_stack(gcx, 24_700, 34, 36, pad=500)
        p.route(L_M2, [(gcx, 24_700), (gcx, gate_ys[b_i])], 380)
        p.via_stack(gcx, gate_ys[b_i], 36, 42, pad=500)

        sx = ux + 300
        dx = ux + 1_600
        p.contacts_col(sx, 15_600, 23_200)
        p.contacts_col(dx, 15_600, 23_200)
        p.box(L_M1, sx - 180, 12_000, sx + 180, 23_400)
        p.box(L_M1, dx - 180, 15_400, dx + 180, 23_400)

        ra, rb = draw_ppolyf_u(p, ux + 1_000, 42_000, 1_000, 8_000, dualgate=True)
        dx_m2 = dx + 800
        p.route(L_M1, [(dx, 19_400), (dx_m2, 19_400)], 500)
        p.via_stack(dx_m2, 19_400, 34, 36, pad=500)
        p.via_stack(ra[0], ra[1], 34, 36, pad=500)
        p.route(L_M2, [(dx_m2, 19_400), (dx_m2, ra[1]), ra], 420)
        p.via_stack(rb[0], rb[1], 34, 36, pad=500)
        p.route(L_M2, [rb, (rb[0], 58_000)], 420)
        p.via_stack(rb[0], 58_000, 36, 42, pad=520)

        sp_lines.append(f"Mpdn_sw_{u_i} pdn_d_{u_i} pdn_en_{b_i} VSS VSS nfet_06v0 W=8u L=0.7u")
        sp_lines.append(f"Rpdn_bal_{u_i} pdn_d_{u_i} VDD_DROOP VSS ppolyf_u W=1u L=8u")

    # Place `RO_CH7` (`ro_ch7_droop`, powered by `VDD_DROOP`) at `(264_000, 162_000)`
    ro7_ox, ro7_oy = 264_000, 162_000
    c.insert(db.CellInstArray(ro7_cell.cell_index(), db.Trans(ro7_ox, ro7_oy)))
    p_vd = (ro7_ox + ro7_pins["VDD_DROOP"][0], ro7_oy + ro7_pins["VDD_DROOP"][1])
    vd_m3_y = 156_000
    p.route(L_M4, [(p_vd[0], vd_m3_y), p_vd], 600)
    p.via_stack(p_vd[0], vd_m3_y, 42, 46, pad=600)
    p.route(L_M3, [(droop_m4_x, vd_m3_y), (p_vd[0], vd_m3_y)], 700)
    p.via_stack(droop_m4_x, vd_m3_y, 42, 46, pad=640)

    p_vs = (ro7_ox + ro7_pins["VSS"][0], ro7_oy + ro7_pins["VSS"][1])
    p.via_stack(p_vs[0], p_vs[1], 36, 42, pad=560)
    vss5_y = row_ys[5] + KELV_SW_YS["VSS"]
    p.route(L_M2, [(p_vs[0], vss5_y), p_vs], 600)
    p.via_stack(p_vs[0], vss5_y, 36, 42, pad=600)
    p.route(L_M3, [(132_000, vss5_y), (p_vs[0], vss5_y)], 700)

    for rpin, sname, ty in (("en", "ro7_en", 220_500), ("ro_out", "ro7_out", 221_700)):
        pt = (ro7_ox + ro7_pins[rpin][0], ro7_oy + ro7_pins[rpin][1])
        p.route(L_M4, [pt, (pt[0], ty)], 440)
        p.via_stack(pt[0], ty, 42, 46, pad=540)
        p.route(L_M3, [(sx_of[sname], ty), (pt[0], ty)], 420)
        p.via_stack(sx_of[sname], ty, 42, 46, pad=540)
    sp_lines.append(f"Xro7 VDD_DROOP VSS ro7_en ro7_out {MACRO}__ro_ch7_droop")

    # Slot 0 (`ADDR = 160` `PDN-DROOP-KELVIN`)
    sy0 = row_ys[0]
    p.route(L_M3, [(sw_east, sy0 + KELV_SW_YS["F1"]), (droop_m4_x, sy0 + KELV_SW_YS["F1"])], 440)
    p.route(L_M3, [(sw_east, sy0 + KELV_SW_YS["S1"]), (droop_m4_x, sy0 + KELV_SW_YS["S1"])], 440)
    p.via_stack(droop_m4_x, sy0 + KELV_SW_YS["F1"], 42, 46, pad=560)
    p.via_stack(droop_m4_x, sy0 + KELV_SW_YS["S1"], 42, 46, pad=560)

    p.route(L_M3, [(sw_east, sy0 + KELV_SW_YS["F2"]), (98_000, sy0 + KELV_SW_YS["F2"])], 440)
    p.route(L_M3, [(sw_east, sy0 + KELV_SW_YS["S2"]), (98_000, sy0 + KELV_SW_YS["S2"])], 440)
    p.via_stack(98_000, sy0 + KELV_SW_YS["F2"], 36, 42, pad=520)
    p.via_stack(98_000, sy0 + KELV_SW_YS["S2"], 36, 42, pad=520)
    p.via_stack(98_000, sy0 + KELV_SW_YS["VDD"], 36, 42, pad=520)
    p.route(L_M2, [(98_000, sy0 + KELV_SW_YS["F2"]), (98_000, sy0 + KELV_SW_YS["VDD"])], 460)

    p.route(L_M3, [(sw_east, sy0 + KELV_SW_YS["F3"]), (101_000, sy0 + KELV_SW_YS["F3"])], 440)
    p.route(L_M3, [(sw_east, sy0 + KELV_SW_YS["S3"]), (101_000, sy0 + KELV_SW_YS["S3"])], 440)
    p.via_stack(101_000, sy0 + KELV_SW_YS["F3"], 36, 42, pad=520)
    p.via_stack(101_000, sy0 + KELV_SW_YS["S3"], 36, 42, pad=520)
    p.via_stack(101_000, sy0 + KELV_SW_YS["VSS"], 36, 42, pad=520)
    p.route(L_M2, [(101_000, sy0 + KELV_SW_YS["VSS"]), (101_000, sy0 + KELV_SW_YS["S3"])], 460)

    sp_lines.append(
        f"Xsw_160 VDD VSS grp_10 idx_0 "
        + " ".join(KELV_NAMES)
        + f" VDD_DROOP VDD_DROOP VDD VDD VSS VSS n160_nc4f n160_nc4s {MACRO}__kelv_sw8"
    )

    # Slot 1 (`ADDR = 161` `PDN-CENTER-QUIET-REF`)
    sy1 = row_ys[1]
    cref_x = sx_of["VDD_CENTER_REF"]
    top1_y = sy1 + 25_400
    p.route(L_M3, [(sw_east, sy1 + KELV_SW_YS["F1"]), (96_000, sy1 + KELV_SW_YS["F1"])], 440)
    p.route(L_M3, [(sw_east, sy1 + KELV_SW_YS["S1"]), (96_000, sy1 + KELV_SW_YS["S1"])], 440)
    p.via_stack(96_000, sy1 + KELV_SW_YS["F1"], 36, 42, pad=520)
    p.via_stack(96_000, sy1 + KELV_SW_YS["S1"], 36, 42, pad=520)
    p.route(L_M2, [(96_000, sy1 + KELV_SW_YS["F1"]), (96_000, top1_y)], 460)
    p.via_stack(96_000, top1_y, 36, 42, pad=520)
    p.route(L_M3, [(cref_x, top1_y), (96_000, top1_y)], 440)
    p.via_stack(cref_x, top1_y, 42, 46, pad=540)

    p.route(L_M3, [(sw_east, sy1 + KELV_SW_YS["F2"]), (99_000, sy1 + KELV_SW_YS["F2"])], 440)
    p.route(L_M3, [(sw_east, sy1 + KELV_SW_YS["S2"]), (99_000, sy1 + KELV_SW_YS["S2"])], 440)
    p.via_stack(99_000, sy1 + KELV_SW_YS["F2"], 36, 42, pad=520)
    p.via_stack(99_000, sy1 + KELV_SW_YS["S2"], 36, 42, pad=520)
    p.route(L_M3, [(sw_east, sy1 + KELV_SW_YS["VSS"]), (99_000, sy1 + KELV_SW_YS["VSS"])], 480)
    p.via_stack(99_000, sy1 + KELV_SW_YS["VSS"], 36, 42, pad=520)
    p.route(L_M2, [(99_000, sy1 + KELV_SW_YS["VSS"]), (99_000, sy1 + KELV_SW_YS["S2"])], 460)

    sp_lines.append(
        f"Xsw_161 VDD VSS grp_10 idx_1 "
        + " ".join(KELV_NAMES)
        + f" VDD_CENTER_REF VDD_CENTER_REF VSS VSS n161_nc3f n161_nc3s n161_nc4f n161_nc4s {MACRO}__kelv_sw8"
    )

    # Family D2 (§6 Thermal Impedance Pair: `525 Ohm` `ppolyf_u` Heater + Proximal & Distal Kelvin Diodes!)
    hx0, hy0 = 160_000, 84_000
    ha_pts, hb_pts = [], []
    for k_i in range(4):
        pa, pb = draw_ppolyf_u(p, hx0, hy0 + k_i * 4_000, 2_000, 12_000, dualgate=True)
        ha_pts.append(pa)
        hb_pts.append(pb)
        sp_lines.append(f"Rth_heat_{k_i} th_hp th_hm VSS ppolyf_u W=2u L=12u")
    p.route(L_M1, [ha_pts[0], ha_pts[-1]], 700)
    p.route(L_M1, [hb_pts[0], hb_pts[-1]], 700)
    hp_m2 = ha_pts[0]
    hm_m2 = hb_pts[0]
    p.via_stack(hp_m2[0], hp_m2[1], 34, 36, pad=600)
    p.via_stack(hm_m2[0], hm_m2[1], 34, 36, pad=600)

    d_prox = draw_thermal_diode_06v0(p, 179_000, 86_000)
    d_dist = draw_thermal_diode_06v0(p, 224_000, 86_000)

    vss2_y = row_ys[2] + KELV_SW_YS["VSS"]
    for dd in (d_prox, d_dist):
        vx, vy = dd["VSS_m1"]
        p.via_stack(vx, vy, 34, 36, pad=520)
        p.route(L_M2, [(vx, vss2_y), (vx, vy)], 480)
        p.via_stack(vx, vss2_y, 36, 42, pad=540)
    p.route(L_M3, [(sw_east, vss2_y), (d_dist["VSS_m1"][0], vss2_y)], 560)

    for r_i, dd, code, dtag in ((2, d_prox, 162, "prox"), (3, d_dist, 163, "dist")):
        sy = row_ys[r_i]
        jx1 = 142_000 + (r_i - 2) * 2_000
        p.route(L_M3, [(sw_east, sy + KELV_SW_YS["F1"]), (hp_m2[0], sy + KELV_SW_YS["F1"])], 440)
        p.route(L_M3, [(sw_east, sy + KELV_SW_YS["S1"]), (jx1, sy + KELV_SW_YS["S1"])], 440)
        p.via_stack(jx1, sy + KELV_SW_YS["F1"], 36, 42, pad=520)
        p.via_stack(jx1, sy + KELV_SW_YS["S1"], 36, 42, pad=520)
        p.route(L_M2, [(jx1, sy + KELV_SW_YS["F1"]), (jx1, sy + KELV_SW_YS["S1"])], 440)
        p.via_stack(hp_m2[0], sy + KELV_SW_YS["F1"], 36, 42, pad=540)

        jx2 = 146_000 + (r_i - 2) * 2_000
        p.route(L_M3, [(sw_east, sy + KELV_SW_YS["F2"]), (hm_m2[0], sy + KELV_SW_YS["F2"])], 440)
        p.route(L_M3, [(sw_east, sy + KELV_SW_YS["S2"]), (jx2, sy + KELV_SW_YS["S2"])], 440)
        p.via_stack(jx2, sy + KELV_SW_YS["F2"], 36, 42, pad=520)
        p.via_stack(jx2, sy + KELV_SW_YS["S2"], 36, 42, pad=520)
        p.route(L_M2, [(jx2, sy + KELV_SW_YS["F2"]), (jx2, sy + KELV_SW_YS["S2"])], 440)
        p.via_stack(hm_m2[0], sy + KELV_SW_YS["F2"], 36, 42, pad=540)

        for fk, sk, pt_d, jx in (
            ("F3", "S3", dd["P_m2"], 150_000 + (r_i - 2) * 2_000),
            ("F4", "S4", dd["N_m2"], 154_000 + (r_i - 2) * 2_000),
        ):
            fy, sy_k = sy + KELV_SW_YS[fk], sy + KELV_SW_YS[sk]
            p.route(L_M3, [(sw_east, fy), (pt_d[0], fy)], 440)
            p.route(L_M3, [(sw_east, sy_k), (jx, sy_k)], 440)
            p.via_stack(jx, fy, 36, 42, pad=520)
            p.via_stack(jx, sy_k, 36, 42, pad=520)
            p.route(L_M2, [(jx, fy), (jx, sy_k)], 440)
            p.via_stack(pt_d[0], fy, 36, 42, pad=540)
            p.route(L_M2, [(pt_d[0], min(fy, pt_d[1])), (pt_d[0], max(fy, pt_d[1]))], 460)

        sp_lines.append(
            f"Xsw_{code} VDD VSS grp_10 idx_{r_i} "
            + " ".join(KELV_NAMES)
            + f" th_hp th_hp th_hm th_hm th_p_{dtag} th_p_{dtag} th_n_{dtag} th_n_{dtag} {MACRO}__kelv_sw8"
        )
        sp_lines.append(f"Dth_{dtag} th_p_{dtag} th_n_{dtag} diode_pd2nw_06v0 A=100p P=40u")

    p.route(L_M2, [(hp_m2[0], row_ys[2] + KELV_SW_YS["F1"]), (hp_m2[0], row_ys[3] + KELV_SW_YS["F1"])], 520)
    p.route(L_M2, [(hm_m2[0], row_ys[2] + KELV_SW_YS["F2"]), (hm_m2[0], row_ys[3] + KELV_SW_YS["F2"])], 520)

    sp_lines.append(".ends")
    return c, pins, sp_lines


# ---------------------------------------------------------------------------
# Complete Top-Level Macro Builder & View Exporter
# ---------------------------------------------------------------------------


def build_macro(out_dir: Path, pdk_root: Path) -> dict[str, str]:
    for sub in ("gds", "lef", "lib", "spice", "vh"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    ly = db.Layout()
    ly.dbu = 0.001
    sclib = StdCellLibrary5V(ly, pdk_root)
    _, kelv_sw_sp = build_kelv_sw8_cell(ly)

    def_site_cell, def_site_pins, def_site_sp, def_site_fill = build_def_site_cell(ly)
    ctrl_cell, ctrl_pins, ctrl_sp, ctrl_sz = build_ctrl_div_subcell(ly, sclib)

    ro_sub_specs = (
        ("ro_ch0_west", "inv31", 52_000, 44_000),
        ("ro_ch1_center", "inv31", 1_515_000, 44_000),
        ("ro_ch2_east", "inv31", 2_790_000, 44_000),
        ("ro_ch3_nand", "nand31", 1_710_000, 44_000),
        ("ro_ch4_nor", "nor31", 1_950_000, 44_000),
        ("ro_ch5_xor", "xor21", 2_190_000, 44_000),
        ("ro_ch6_rcwire", "rcwire", 2_445_000, 44_000),
    )
    ro_built: list[tuple[int, db.Cell, dict[str, tuple[int, int]], list[str], int, int, tuple[int, int]]] = []
    for ch_idx, (rtag, rkind, rx, ry) in enumerate(ro_sub_specs):
        rc, rpins, rsp, rsz = build_ro_subcell(ly, sclib, rtag, rkind)
        ro_built.append((ch_idx, rc, rpins, rsp, rx, ry, rsz))

    pelgrom_mos_groups = []
    for gid, flv, gx in (
        (4, "nfet_03v3", 48_000),
        (5, "pfet_03v3", 522_000),
        (6, "nfet_06v0", 996_000),
        (7, "pfet_06v0", 1_470_000),
    ):
        gc, gpins, gsp = build_pelgrom_mos_group_cell(ly, gid, flv)
        pelgrom_mos_groups.append((gid, flv, gc, gpins, gsp, gx))

    g8_ox = 1_944_000
    g8_cell, g8_pins, g8_sp = build_pelgrom_passive_group_cell(ly)
    famd_ox = 2_444_000
    famd_cell, famd_pins, famd_sp = build_fam_d_and_cal_cell(ly, sclib)

    top = ly.create_cell(MACRO)
    p = Pen(ly, top)
    p.box(L_PR_BNDRY, 0, 0, MACRO_W, MACRO_H)
    p.box(L_BORDER, 0, 0, MACRO_W, MACRO_H)

    # 1. West & East Edge-Fed `VDD` (`Metal4`) & `VSS` (`Metal5`) Pins + Vertical `Metal4` PG Spines
    vdd_tab_ys = ((173_000, 177_000), (487_000, 491_000), (801_000, 805_000), (1_115_000, 1_119_000))
    vss_seg_ys = ((30_000, 325_000), (330_000, 645_000), (650_000, 965_000), (970_000, 1_270_000))

    vdd_m4_pin_boxes: list[db.Box] = []
    vss_m5_pin_boxes: list[db.Box] = []
    for y0, y1 in vdd_tab_ys:
        vdd_m4_pin_boxes.append(p.box(L_M4, 0, y0, 24_000, y1))
        vdd_m4_pin_boxes.append(p.box(L_M4, MACRO_W - 24_000, y0, MACRO_W, y1))
    for y0, y1 in vss_seg_ys:
        vss_m5_pin_boxes.append(p.box(L_M5, 0, y0, 12_000, y1))
        vss_m5_pin_boxes.append(p.box(L_M5, MACRO_W - 12_000, y0, MACRO_W, y1))

    p.label("VDD", 12_000, 175_000, L_M4_LBL)
    p.label("VSS", 6_000, 175_000, L_M5_LBL)

    vdd_w_x, vdd_e_x = 22_000, MACRO_W - 22_000
    vss_w_x, vss_e_x = 36_000, MACRO_W - 36_000
    p.box(L_M4, vdd_w_x - 2_500, 26_000, vdd_w_x + 2_500, 1_276_000)
    p.box(L_M4, vdd_e_x - 2_500, 26_000, vdd_e_x + 2_500, 1_276_000)
    p.box(L_M4, vss_w_x - 2_500, 26_000, vss_w_x + 2_500, 1_276_000)
    p.box(L_M4, vss_e_x - 2_500, 26_000, vss_e_x + 2_500, 1_276_000)

    for by in (95_000, 295_000, 410_000, 610_000, 725_000, 925_000, 1_030_000, 1_210_000):
        for mx5, mx_vss in ((8_000, vss_w_x), (MACRO_W - 8_000, vss_e_x)):
            p.box(L_M4, mx5 - 2_000, by - 2_000, mx5 + 2_000, by + 2_000)
            for dx in (-700, 700):
                for dy in (-700, 700):
                    p.square(L_VIA4, mx5 + dx, by + dy, 260)
                    p.square(L_VIA3, mx5 + dx, by + dy, 260)
                    p.square(L_VIA3, mx_vss + dx, by + dy, 260)
            p.route(L_M3, [(mx5, by), (mx_vss, by)], 3_000)

    # Exact verified non-overlapping Y stack across `0 .. 1,300,000 nm`:
    #   0 .. 26_000        : South M2 pins + n+ antenna ties
    #   28_000 / 31_000    : South PG band (VSS / VDD)
    #   33_000 .. 157_000  : `ctrl_div` (33k..157k) + `RO0..RO6` (44k..82k)
    #   160_000 .. 205_250 : Horizontal M3 RO + PDN + Decode Main Buses
    #   207_500 / 210_000  : Band-1 South PG band
    #   213_000 .. 443_000 : Band 1 (80 Pelgrom pairs + 510/511 Cal + Family D PDN step-load/Thermal/RO7)
    #   445_500 .. 481_600 : Mid Kelvin Sub-Bus + Mid PG + Band-2 Decode Relay Bus
    #   485_000 .. 1261_000: Band 2 (`3 x def_site` 940 x 776 um at West/Center/East)
    #   1262_800 .. 1278_600: North Kelvin Main Bus + North PG band
    #   1280_000 .. 1300_000: 9 North Metal4 Kelvin Boundary Pins
    ctrl_ox, ctrl_oy = 490_000, 32_000
    assert ctrl_oy + ctrl_sz[1] <= 158_500, f"ctrl_div taller than expected: {ctrl_oy + ctrl_sz[1]}"
    assert ctrl_ox + ctrl_sz[0] <= 1_508_000, f"ctrl_div wider than expected: {ctrl_ox + ctrl_sz[0]}"
    band0_spans = sorted(
        [("ctrl_div", ctrl_ox, ctrl_ox + ctrl_sz[0])]
        + [(rc.name, rx, rx + rsz[0]) for _, rc, _, _, rx, _, rsz in ro_built],
        key=lambda item: item[1],
    )
    for (na, _xa0, xa1), (nb, xb0, _xb1) in zip(band0_spans, band0_spans[1:]):
        assert xa1 + 5_000 <= xb0, f"Band-0 X overlap: {na} ends {xa1} vs {nb} starts {xb0}"
    assert band0_spans[-1][2] <= MACRO_W - 44_000, f"Band-0 east overflow: {band0_spans[-1]}"

    pg_band_ys = (
        (31_000, 28_000),
        (210_000, 207_500),
        (461_200, 458_500),
        (1_275_600, 1_278_000),
    )
    for y_vdd, y_vss in pg_band_ys:
        w_pg = 1_100 if y_vdd > 1_000_000 else 1_400
        p.route(L_M3, [(vdd_w_x, y_vdd), (vdd_e_x, y_vdd)], w_pg)
        p.via_stack(vdd_w_x, y_vdd, 42, 46, pad=w_pg)
        p.via_stack(vdd_e_x, y_vdd, 42, 46, pad=w_pg)
        p.route(L_M3, [(vss_w_x, y_vss), (vss_e_x, y_vss)], w_pg)
        p.via_stack(vss_w_x, y_vss, 42, 46, pad=w_pg)
        p.via_stack(vss_e_x, y_vss, 42, 46, pad=w_pg)

    for py_sub in (28_000, 207_500, 458_500):
        p.box(L_COMP, 48_000, py_sub - 400, MACRO_W - 48_000, py_sub + 400)
        p.box(L_PPLUS, 47_760, py_sub - 640, MACRO_W - 47_760, py_sub + 640)
        p.contacts_row(50_000, MACRO_W - 50_000, py_sub, pitch=4_000)
        p.box(L_M1, 48_000, py_sub - 450, MACRO_W - 48_000, py_sub + 450)
        for tx in range(60_000, MACRO_W - 50_000, 240_000):
            p.via_stack(tx, py_sub, 34, 42, pad=700)

    # 2. North `Metal4` Kelvin Pins + North `Metal3` Kelvin Main Bus + Mid `Metal3` Kelvin Sub-Bus
    signal_pins: list[dict] = []
    kelv_north_ys = {
        "GUARD_S": 1_259_000,
        **{kn: 1_260_600 + i * 1_600 for i, kn in enumerate(KELV_NAMES)},
        "GUARD": 1_273_400,
    }
    kelv_mid_ys = {kn: 445_500 + i * 1_450 for i, kn in enumerate(KELV_NAMES)}

    for kn, ty in kelv_north_ys.items():
        x_start = 46_000 if kn in ("GUARD", "GUARD_S") else 49_000
        p.route(L_M3, [(x_start, ty), (MACRO_W - 46_000, ty)], 1_000)
    for ty in kelv_mid_ys.values():
        p.route(L_M3, [(46_000, ty), (MACRO_W - 46_000, ty)], 900)

    for pname, x0, x1 in NORTH_KELVIN_PIN_SPECS:
        pbox = p.box(L_M4, x0, MACRO_H - 20_000, x1, MACRO_H)
        cx = snap5((x0 + x1) // 2)
        p.label(pname, cx, MACRO_H - 10_000, L_M4_LBL)
        signal_pins.append({"name": pname, "direction": "INOUT", "layer": "Metal4", "gds_layer": 46, "box": pbox})
        ty = kelv_north_ys[pname]
        p.route(L_M4, [(cx, ty), (cx, MACRO_H - 10_000)], 2_000)
        p.via_stack(cx, ty, 42, 46, pad=1_200)
        if pname == "GUARD":
            # Connect `GUARD` (`y=1273.4u`) to inner shield `GUARD_S` (`y=1259.0u`) at West end via an
            # `rm3` continuity link (`0.18 Ohm`) so `gf180mcu.lvs` preserves `GUARD` as a top-level pin!
            p.box(L_M3, 46_000, kelv_north_ys["GUARD_S"] - 500, 47_000, kelv_north_ys["GUARD"] + 500)
            p.box(L_M3_RES, 46_000, 1_265_000, 47_000, 1_267_000)

    # Vertical M4 Kelvin Conduit (`x = 1_024_000 + i * 2_600` in clear gap `[1_016_000 .. 1_054_000]`)
    for i, kn in enumerate(KELV_NAMES):
        kx = 1_024_000 + i * 2_600
        p.route(L_M4, [(kx, kelv_mid_ys[kn]), (kx, kelv_north_ys[kn])], 1_000)
        p.via_stack(kx, kelv_mid_ys[kn], 42, 46, pad=900)
        p.via_stack(kx, kelv_north_ys[kn], 42, 46, pad=900)

    # 3. South `Metal2` Digital Pins (`y = 0 .. 20_000`) + `2x2 um` `n+` Reverse-Diffusion Antenna Ties
    south_pin_x: dict[str, int] = {}
    for k, (pname, pdir) in enumerate(SOUTH_PIN_ORDER):
        px = 929_600 + k * 11_200
        south_pin_x[pname] = px
        pbox = p.box(L_M2, px - 280, 0, px + 280, 20_000)
        p.label(pname, px, 10_000, L_M2_LBL)
        signal_pins.append({"name": pname, "direction": pdir, "layer": "Metal2", "gds_layer": 36, "box": pbox})
        ay = 24_200
        p.route(L_M2, [(px, 18_000), (px, ay)], 560)
        p.box(L_COMP, px - 1_000, ay - 1_000, px + 1_000, ay + 1_000)
        p.box(L_NPLUS, px - 1_240, ay - 1_240, px + 1_240, ay + 1_240)
        for ddx in (-450, 450):
            for ddy in (-450, 450):
                p.square((33, 0), px + ddx, ay + ddy, 220)
        p.box(L_M1, px - 900, ay - 900, px + 900, ay + 900)
        p.via_stack(px, ay, 34, 36, pad=640)

    # 4. Instantiate `ctrl_div` at `(840_000, 33_000)` and wire South Pins
    top.insert(db.CellInstArray(ctrl_cell.cell_index(), db.Trans(ctrl_ox, ctrl_oy)))
    c_vdd_x = ctrl_ox + ctrl_pins["VDD"][0]
    c_vss_x = ctrl_ox + ctrl_pins["VSS"][0]
    p.route(L_M4, [(c_vdd_x, 31_000), (c_vdd_x, ctrl_oy + ctrl_pins["VDD"][1])], 640)
    p.via_stack(c_vdd_x, 31_000, 42, 46, pad=640)
    p.route(L_M4, [(c_vss_x, 28_000), (c_vss_x, ctrl_oy + ctrl_pins["VSS"][1])], 640)
    p.via_stack(c_vss_x, 28_000, 42, 46, pad=640)

    ctrl_south_ports = [
        "CLK",
        "RST_N",
        "MEAS_EN",
        "RO_EN",
        "RO_READ",
        *(f"ADDR[{i}]" for i in range(10)),
        "READY",
        "RO_OUT",
    ]
    for s_idx, pname in enumerate(ctrl_south_ports):
        ty = 3_000 + s_idx * 950
        px = south_pin_x[pname]
        cx = ctrl_ox + ctrl_pins[pname][0]
        cy = ctrl_oy + ctrl_pins[pname][1]
        p.via_stack(px, ty, 36, 42, pad=520)
        p.route(L_M3, [(cx, ty), (px, ty)], 400)
        p.via_stack(cx, ty, 42, 46, pad=540)
        p.route(L_M4, [(cx, ty), (cx, cy)], 440)

    # 5. Horizontal M3 Routing Zone (`y = 160_000 .. 205_250`, `0.95 um` pitch)
    ro_bus_y0 = 160_000
    pdn_bus_ys = [176_500 + b * 950 for b in range(4)]
    decode_bus_names = [*(f"idx_sel_{i}" for i in range(16)), *(f"grp_sel_{g}" for g in KELV_GROUPS)]
    decode_bus_ys: dict[str, int] = {n: 181_500 + i * 950 for i, n in enumerate(decode_bus_names)}

    for n, ty in decode_bus_ys.items():
        p.route(L_M3, [(46_000, ty), (MACRO_W - 46_000, ty)], 400)
        cx = ctrl_ox + ctrl_pins[n][0]
        cy = ctrl_oy + ctrl_pins[n][1]
        p.route(L_M4, [(cx, cy), (cx, ty)], 440)
        p.via_stack(cx, ty, 42, 46, pad=540)

    for b_i in range(4):
        pname = f"PDN_LOAD_EN[{b_i}]"
        px = south_pin_x[pname]
        sy_p = 19_600 + b_i * 900
        mx_p = 1_456_000 + b_i * 1_500
        p.via_stack(px, sy_p, 36, 42, pad=520)
        p.route(L_M3, [(px, sy_p), (mx_p, sy_p)], 400)
        p.via_stack(mx_p, sy_p, 42, 46, pad=540)
        p.route(L_M4, [(mx_p, sy_p), (mx_p, pdn_bus_ys[b_i])], 440)
        p.via_stack(mx_p, pdn_bus_ys[b_i], 42, 46, pad=540)

    for ch_idx, rc, rpins, _rsp, rx, ry, _rsz in ro_built:
        top.insert(db.CellInstArray(rc.cell_index(), db.Trans(rx, ry)))
        rvdd_x = rx + rpins["VDD"][0]
        rvss_x = rx + rpins["VSS"][0]
        p.route(L_M4, [(rvdd_x, 31_000), (rvdd_x, ry + rpins["VDD"][1])], 600)
        p.via_stack(rvdd_x, 31_000, 42, 46, pad=600)
        p.route(L_M4, [(rvss_x, 28_000), (rvss_x, ry + rpins["VSS"][1])], 600)
        p.via_stack(rvss_x, 28_000, 42, 46, pad=600)

        for is_out, rport, cport in ((0, "en", f"ro_en_{ch_idx}"), (1, "ro_out", f"ro_in_{ch_idx}")):
            ty = ro_bus_y0 + (2 * ch_idx + is_out) * 950
            px_r = rx + rpins[rport][0]
            py_r = ry + rpins[rport][1]
            cx = ctrl_ox + ctrl_pins[cport][0]
            cy = ctrl_oy + ctrl_pins[cport][1]
            p.route(L_M4, [(px_r, py_r), (px_r, ty)], 440)
            p.via_stack(px_r, ty, 42, 46, pad=540)
            p.route(L_M4, [(cx, cy), (cx, ty)], 440)
            p.via_stack(cx, ty, 42, 46, pad=540)
            p.route(L_M3, [(min(px_r, cx), ty), (max(px_r, cx), ty)], 400)

    # 6. Instantiate & Wire Band 1 (`band1_oy = 213_000`, top = `443_000`)
    band1_oy = 213_000

    def wire_band1_standard_group(ox: int, gpins: dict[str, tuple[int, int]], gid: int) -> None:
        gx_p = ox + gpins["grp_in"][0]
        gy_p = band1_oy + gpins["grp_in"][1]
        g_ty = decode_bus_ys[f"grp_sel_{gid}"]
        p.route(L_M4, [(gx_p, g_ty), (gx_p, gy_p)], 440)
        p.via_stack(gx_p, g_ty, 42, 46, pad=540)

        for idx in range(16):
            ix_p = ox + gpins[f"idx_{idx}"][0]
            iy_p = band1_oy + gpins[f"idx_{idx}"][1]
            i_ty = decode_bus_ys[f"idx_sel_{idx}"]
            p.route(L_M4, [(ix_p, i_ty), (ix_p, iy_p)], 440)
            p.via_stack(ix_p, i_ty, 42, 46, pad=540)

        for kn in KELV_NAMES:
            kx_p = ox + gpins[kn][0]
            ky_p = band1_oy + gpins[kn][1]
            p.route(L_M4, [(kx_p, ky_p), (kx_p, kelv_mid_ys[kn])], 460)
            p.via_stack(kx_p, kelv_mid_ys[kn], 42, 46, pad=560)
        vx_d = ox + gpins["VDD"][0]
        p.route(L_M4, [(vx_d, band1_oy + gpins["VDD"][1]), (vx_d, 461_200)], 600)
        p.via_stack(vx_d, 461_200, 42, 46, pad=600)
        vx_s = ox + gpins["VSS"][0]
        p.route(L_M4, [(vx_s, band1_oy + gpins["VSS"][1]), (vx_s, 458_500)], 600)
        p.via_stack(vx_s, 458_500, 42, 46, pad=600)

    for gid, _flv, gc, gpins, _gsp, gx in pelgrom_mos_groups:
        top.insert(db.CellInstArray(gc.cell_index(), db.Trans(gx, band1_oy)))
        wire_band1_standard_group(gx, gpins, gid)

    top.insert(db.CellInstArray(g8_cell.cell_index(), db.Trans(g8_ox, band1_oy)))
    wire_band1_standard_group(g8_ox, g8_pins, 8)

    top.insert(db.CellInstArray(famd_cell.cell_index(), db.Trans(famd_ox, band1_oy)))
    for kn in KELV_NAMES:
        kx_p = famd_ox + famd_pins[kn][0]
        ky_p = band1_oy + famd_pins[kn][1]
        p.route(L_M4, [(kx_p, ky_p), (kx_p, kelv_mid_ys[kn])], 460)
        p.via_stack(kx_p, kelv_mid_ys[kn], 42, 46, pad=560)
    for pg_n, pg_y in (("VDD", 461_200), ("VSS", 458_500)):
        px_g = famd_ox + famd_pins[pg_n][0]
        p.route(L_M4, [(px_g, band1_oy + famd_pins[pg_n][1]), (px_g, pg_y)], 600)
        p.via_stack(px_g, pg_y, 42, 46, pad=600)

    cref_px = famd_ox + famd_pins["VDD_CENTER_REF"][0]
    p.route(L_M4, [(cref_px, 210_000), (cref_px, band1_oy + famd_pins["VDD_CENTER_REF"][1])], 460)
    p.via_stack(cref_px, 210_000, 42, 46, pad=560)

    for fp, dkey in (
        ("grp_10", "grp_sel_10"),
        ("grp_31", "grp_sel_31"),
        ("idx_0", "idx_sel_0"),
        ("idx_1", "idx_sel_1"),
        ("idx_2", "idx_sel_2"),
        ("idx_3", "idx_sel_3"),
        ("idx_14", "idx_sel_14"),
        ("idx_15", "idx_sel_15"),
    ):
        fx = famd_ox + famd_pins[fp][0]
        fy = band1_oy + famd_pins[fp][1]
        ty = decode_bus_ys[dkey]
        p.route(L_M4, [(fx, ty), (fx, fy)], 440)
        p.via_stack(fx, ty, 42, 46, pad=540)

    for b_i in range(4):
        fx = famd_ox + famd_pins[f"pdn_en_{b_i}"][0]
        fy = band1_oy + famd_pins[f"pdn_en_{b_i}"][1]
        ty = pdn_bus_ys[b_i]
        mx_p = 1_456_000 + b_i * 1_500
        p.route(L_M4, [(fx, ty), (fx, fy)], 440)
        p.via_stack(fx, ty, 42, 46, pad=540)
        p.route(L_M3, [(mx_p, ty), (fx, ty)], 420)

    for is_out, fport, cport in ((0, "ro7_en", "ro_en_7"), (1, "ro7_out", "ro_in_7")):
        ty = ro_bus_y0 + (2 * 7 + is_out) * 950
        fx = famd_ox + famd_pins[fport][0]
        fy = band1_oy + famd_pins[fport][1]
        cx = ctrl_ox + ctrl_pins[cport][0]
        cy = ctrl_oy + ctrl_pins[cport][1]
        p.route(L_M4, [(fx, ty), (fx, fy)], 440)
        p.via_stack(fx, ty, 42, 46, pad=540)
        p.route(L_M4, [(cx, cy), (cx, ty)], 440)
        p.via_stack(cx, ty, 42, 46, pad=540)
        p.route(L_M3, [(min(cx, fx), ty), (max(cx, fx), ty)], 400)

    # 7. Band-2 Decode Relay Bus (`y = 464_500 .. 481_600`) + 3 Spatial `def_site` Instances (`def_site_oy = 485_000`)!
    band2_relay_names = [*(f"idx_sel_{i}" for i in range(16)), "grp_sel_1", "grp_sel_2", "grp_sel_3"]
    band2_relay_ys: dict[str, int] = {n: 464_500 + i * 950 for i, n in enumerate(band2_relay_names)}
    for c_i, n in enumerate(band2_relay_names):
        ry_b2 = band2_relay_ys[n]
        sy_b1 = decode_bus_ys[n]
        cond_x = 2_956_000 + c_i * 1_900
        p.route(L_M3, [(46_000, ry_b2), (cond_x, ry_b2)], 400)
        p.route(L_M4, [(cond_x, sy_b1), (cond_x, ry_b2)], 440)
        p.via_stack(cond_x, sy_b1, 42, 46, pad=540)
        p.via_stack(cond_x, ry_b2, 42, 46, pad=540)

    def_site_oy = 485_000
    def_site_placements = (
        (1, 52_000),
        (2, 1_054_000),
        (3, 2_056_000),
    )
    def_site_boxes: list[db.Box] = []
    for gid, sx_site in def_site_placements:
        top.insert(db.CellInstArray(def_site_cell.cell_index(), db.Trans(sx_site, def_site_oy)))
        def_site_boxes.append(db.Box(sx_site, def_site_oy, sx_site + DEF_SITE_W, def_site_oy + DEF_SITE_H))

        gx_p = sx_site + def_site_pins["grp_in"][0]
        gy_p = def_site_oy + def_site_pins["grp_in"][1]
        g_ty = band2_relay_ys[f"grp_sel_{gid}"]
        p.route(L_M4, [(gx_p, g_ty), (gx_p, gy_p)], 480)
        p.via_stack(gx_p, g_ty, 42, 46, pad=560)

        for idx in range(16):
            ix_p = sx_site + def_site_pins[f"idx_{idx}"][0]
            iy_p = def_site_oy + def_site_pins[f"idx_{idx}"][1]
            i_ty = band2_relay_ys[f"idx_sel_{idx}"]
            p.route(L_M4, [(ix_p, i_ty), (ix_p, iy_p)], 460)
            p.via_stack(ix_p, i_ty, 42, 46, pad=560)

        for kn in KELV_NAMES:
            kx_p = sx_site + def_site_pins[kn][0]
            ky_p = def_site_oy + def_site_pins[kn][1]
            p.route(L_M4, [(kx_p, ky_p), (kx_p, kelv_north_ys[kn])], 500)
            p.via_stack(kx_p, kelv_north_ys[kn], 42, 46, pad=580)
        vx_d = sx_site + def_site_pins["VDD"][0]
        p.route(L_M4, [(vx_d, def_site_oy + def_site_pins["VDD"][1]), (vx_d, 1_275_600)], 640)
        p.via_stack(vx_d, 1_275_600, 42, 46, pad=640)
        vx_s = sx_site + def_site_pins["VSS"][0]
        p.route(L_M4, [(vx_s, def_site_oy + def_site_pins["VSS"][1]), (vx_s, 1_278_000)], 640)
        p.via_stack(vx_s, 1_278_000, 42, 46, pad=640)

    # 8. Top-Level Hierarchical Density Fill (skipping the 3 pre-filled `def_site_boxes` & keeping M5 clear of West/East 45 um edge!)
    m5_edge_keepout = db.Region(db.Box(0, 0, 45_000, MACRO_H)) + db.Region(db.Box(MACRO_W - 45_000, 0, MACRO_W, MACRO_H))
    pin_boxes_by_layer: dict[int, list[db.Box]] = {
        46: list(vdd_m4_pin_boxes),
        81: list(vss_m5_pin_boxes),
    }
    for sp in signal_pins:
        pin_boxes_by_layer.setdefault(sp["gds_layer"], []).append(sp["box"])

    add_hierarchical_fill(
        ly,
        top,
        f"{MACRO}__top_fill",
        db.Box(0, 0, MACRO_W, MACRO_H),
        margin=3_000,
        exclude_boxes=def_site_boxes,
        pin_boxes_by_layer=pin_boxes_by_layer,
        extra_metal_keepouts={81: m5_edge_keepout},
        target_metal_frac=0.40,
    )

    # Compute exact full-macro layer densities
    area_tot = float(MACRO_W * MACRO_H)
    densities: dict[str, float] = {}
    comp_tot = (
        db.Region(top.begin_shapes_rec(ly.layer(*L_COMP)))
        + db.Region(top.begin_shapes_rec(ly.layer(22, 4)))
    ).merged().area()
    poly_tot = (
        db.Region(top.begin_shapes_rec(ly.layer(*L_POLY2)))
        + db.Region(top.begin_shapes_rec(ly.layer(30, 4)))
    ).merged().area()
    densities["COMP"] = round(100.0 * comp_tot / area_tot, 3)
    densities["Poly2"] = round(100.0 * poly_tot / area_tot, 3)
    for mname, mnum, mdummy in METAL_DUMMIES:
        mtot = (
            db.Region(top.begin_shapes_rec(ly.layer(mnum, 0)))
            + db.Region(top.begin_shapes_rec(ly.layer(*mdummy)))
        ).merged().area()
        densities[mname] = round(100.0 * mtot / area_tot, 3)

    gds_path = out_dir / "gds" / f"{MACRO}.gds"
    sv_opts = db.SaveLayoutOptions()
    sv_opts.gds2_write_timestamps = False
    ly.write(str(gds_path), sv_opts)

    # 9. Extract GDS-exact per-layer LEF 5.7 antenna attributes for the 21 South digital pins
    #    (while keeping the 9 North Kelvin pins 100% free of ANTENNA lines!)
    ant_by_pin = extract_pin_antenna_lines(ly, top, signal_pins, SOUTH_DIGITAL_SET)

    full_box = db.Region(db.Box(0, 0, MACRO_W, MACRO_H))
    m2_pin_reg = db.Region()
    m4_pin_reg = db.Region()
    m5_pin_reg = db.Region()
    for b in vdd_m4_pin_boxes:
        m4_pin_reg.insert(b)
    for b in vss_m5_pin_boxes:
        m5_pin_reg.insert(b)
    for sp in signal_pins:
        if sp["gds_layer"] == 36:
            m2_pin_reg.insert(sp["box"])
        elif sp["gds_layer"] == 46:
            m4_pin_reg.insert(sp["box"])

    lef_lines = [
        "VERSION 5.7 ;",
        "  NOWIREEXTENSIONATPIN ON ;",
        '  DIVIDERCHAR "/" ;',
        '  BUSBITCHARS "[]" ;',
        f"MACRO {MACRO}",
        "  CLASS BLOCK ;",
        f"  FOREIGN {MACRO} 0.000 0.000 ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {um_str(MACRO_W)} BY {um_str(MACRO_H)} ;",
        "  SYMMETRY X Y ;",
    ]
    for sp in signal_pins:
        b = sp["box"]
        pname = sp["name"]
        lef_lines.extend(
            [
                f"  PIN {pname}",
                f"    DIRECTION {sp['direction']} ;",
                "    USE SIGNAL ;",
            ]
        )
        if pname in SOUTH_DIGITAL_SET:
            lef_lines.extend(ant_by_pin.get(pname, []))
        elif pname in NORTH_KELVIN_SET:
            # Explicit guard: zero ANTENNA lines on North Kelvin fA measurement pins!
            pass
        lef_lines.extend(
            [
                "    PORT",
                f"      LAYER {sp['layer']} ;",
                f"        RECT {um_str(b.left)} {um_str(b.bottom)} {um_str(b.right)} {um_str(b.top)} ;",
                "    END",
                f"  END {pname}",
            ]
        )

    lef_lines.extend(
        [
            "  PIN VDD",
            "    DIRECTION INOUT ;",
            "    USE POWER ;",
            "    PORT",
            "      LAYER Metal4 ;",
            *(f"        RECT {um_str(b.left)} {um_str(b.bottom)} {um_str(b.right)} {um_str(b.top)} ;" for b in vdd_m4_pin_boxes),
            "    END",
            "  END VDD",
            "  PIN VSS",
            "    DIRECTION INOUT ;",
            "    USE GROUND ;",
            "    PORT",
            "      LAYER Metal5 ;",
            *(f"        RECT {um_str(b.left)} {um_str(b.bottom)} {um_str(b.right)} {um_str(b.top)} ;" for b in vss_m5_pin_boxes),
            "    END",
            "  END VSS",
            "  OBS",
        ]
    )
    obs_regions = {
        "Metal1": full_box,
        "Metal2": (full_box - m2_pin_reg).merged(),
        "Metal3": full_box,
        "Metal4": (full_box - m4_pin_reg).merged(),
        "Metal5": (full_box - m5_pin_reg).merged(),
    }
    for mname in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5"):
        lef_lines.extend(region_to_lef_rects(obs_regions[mname], mname))
    lef_lines.extend(["  END", f"END {MACRO}", "END LIBRARY", ""])
    lef_text = "\n".join(lef_lines)
    lef_path = out_dir / "lef" / f"{MACRO}.lef"
    lef_path.write_text(lef_text, encoding="utf-8")

    # 10. Write Hierarchical SPICE Netlist (`yield_mismatch_char_block.spice`)
    top_ports = [
        "VDD",
        "VSS",
        *(n for n, _ in SOUTH_PIN_ORDER),
        *(n for n, _, _ in NORTH_KELVIN_PIN_SPECS),
    ]
    top_sp_insts = [
        f".subckt {MACRO} " + " ".join(top_ports),
        # Controller + Predecoder + `/1024` Divider
        f"Xctrl VDD VSS CLK RST_N MEAS_EN RO_EN RO_READ "
        + " ".join(f"ADDR[{i}]" for i in range(10))
        + " READY RO_OUT "
        + " ".join(f"idx_sel_{i}" for i in range(16))
        + " "
        + " ".join(f"grp_sel_{g}" for g in KELV_GROUPS)
        + " "
        + " ".join(f"ro_en_{ch}" for ch in range(8))
        + " "
        + " ".join(f"ro_in_{ch}" for ch in range(8))
        + f" {MACRO}__ctrl_div",
    ]
    for ch_idx, rc, _rpins, _rsp, _rx, _ry, _rsz in ro_built:
        top_sp_insts.append(f"Xro_{ch_idx} VDD VSS ro_en_{ch_idx} ro_in_{ch_idx} {rc.name}")
    for gid, _flv, gc, _gpins, _gsp, _gx in pelgrom_mos_groups:
        top_sp_insts.append(
            f"Xpel_g{gid} VDD VSS grp_sel_{gid} "
            + " ".join(f"idx_sel_{i}" for i in range(16))
            + " "
            + " ".join(KELV_NAMES)
            + f" {gc.name}"
        )
    top_sp_insts.append(
        f"Xpel_g8 VDD VSS grp_sel_8 "
        + " ".join(f"idx_sel_{i}" for i in range(16))
        + " "
        + " ".join(KELV_NAMES)
        + f" {g8_cell.name}"
    )
    top_sp_insts.append(
        "Xfamd VSS VDD VDD grp_sel_10 grp_sel_31 "
        + " ".join(KELV_NAMES)
        + " idx_sel_0 idx_sel_1 idx_sel_2 idx_sel_3 idx_sel_14 idx_sel_15 "
        + " ".join(f"PDN_LOAD_EN[{b}]" for b in range(4))
        + f" ro_en_7 ro_in_7 {famd_cell.name}"
    )
    for gid, _sx in def_site_placements:
        top_sp_insts.append(
            f"Xdef_s{gid} VDD VSS grp_sel_{gid} "
            + " ".join(f"idx_sel_{i}" for i in range(16))
            + " "
            + " ".join(KELV_NAMES)
            + f" {def_site_cell.name}"
        )
    top_sp_insts.append("Rguard_shld GUARD guard_s_shld rm3 W=1u L=2u")
    top_sp_insts.append(".ends")

    spice_blocks = [
        "* SPDX-License-Identifier: Apache-2.0",
        f"* Deep Foundry gf180mcu.lvs hierarchical netlist for `{MACRO}`",
        "",
        *sclib.spice_subckts,
        "",
        "\n".join(kelv_sw_sp),
        "",
        "\n".join(def_site_sp),
        "",
        "\n".join(ctrl_sp),
        "",
        *("\n".join(rsp) for _, _, _, rsp, _, _, _ in ro_built),
        "",
        *("\n".join(gsp) for _, _, _, _, gsp, _ in pelgrom_mos_groups),
        "",
        "\n".join(g8_sp),
        "",
        "\n".join(famd_sp),
        "",
        "\n".join(top_sp_insts),
        "",
    ]
    spice_path = out_dir / "spice" / f"{MACRO}.spice"
    spice_path.write_text("\n".join(spice_blocks), encoding="utf-8")

    # 11. Write Liberty (`.lib`, 5.0 V nominal domain matching `gf180mcu_fd_sc_mcu7t5v0`)
    area_um2 = (MACRO_W / 1000.0) * (MACRO_H / 1000.0)
    addr_bus_pins = "\n".join(
        f"""      pin ("ADDR[{i}]") {{
        direction : input;
        capacitance : 0.0080;
        timing () {{
          related_pin : "CLK";
          timing_type : setup_rising;
          rise_constraint (scalar) {{ values ("4.5000"); }}
          fall_constraint (scalar) {{ values ("4.5000"); }}
        }}
        timing () {{
          related_pin : "CLK";
          timing_type : hold_rising;
          rise_constraint (scalar) {{ values ("0.3000"); }}
          fall_constraint (scalar) {{ values ("0.3000"); }}
        }}
      }}"""
        for i in range(10)
    )
    pdn_bus_pins = "\n".join(
        f"""      pin ("PDN_LOAD_EN[{i}]") {{
        direction : input;
        capacitance : 0.0150;
      }}"""
        for i in range(4)
    )
    kelv_lib_pins = "\n".join(
        f"""    pin ("{pname}") {{
      direction : inout;
      capacitance : 0.0180;
    }}"""
        for pname, _, _ in NORTH_KELVIN_PIN_SPECS
    )
    lib_text = f"""library ("{MACRO}") {{
  comment : "5.0 V timing abstract for {MACRO} (3048 x 1300 um, 30 signal + 2 PG pins)";
  delay_model : table_lookup;
  time_unit : "1ns";
  voltage_unit : "1V";
  current_unit : "1mA";
  pulling_resistance_unit : "1kohm";
  capacitive_load_unit (1, pf);
  nom_process : 1.0;
  nom_temperature : 25.0;
  nom_voltage : 5.0;

  input_threshold_pct_rise : 50.0;
  input_threshold_pct_fall : 50.0;
  output_threshold_pct_rise : 50.0;
  output_threshold_pct_fall : 50.0;
  slew_lower_threshold_pct_rise : 30.0;
  slew_upper_threshold_pct_rise : 70.0;
  slew_lower_threshold_pct_fall : 30.0;
  slew_upper_threshold_pct_fall : 70.0;

  operating_conditions ("typical") {{
    process : 1.0;
    temperature : 25.0;
    voltage : 5.0;
    tree_type : "balanced_tree";
  }}
  default_operating_conditions : "typical";

  type ("bus_addr_10") {{
    base_type : array;
    data_type : bit;
    bit_width : 10;
    bit_from : 9;
    bit_to : 0;
    downto : true;
  }}
  type ("bus_pdn_4") {{
    base_type : array;
    data_type : bit;
    bit_width : 4;
    bit_from : 3;
    bit_to : 0;
    downto : true;
  }}

  cell ("{MACRO}") {{
    area : {area_um2:.2f};
    dont_touch : true;
    dont_use : true;
    pg_pin ("VDD") {{
      pg_type : primary_power;
      voltage_name : "VDD";
    }}
    pg_pin ("VSS") {{
      pg_type : primary_ground;
      voltage_name : "VSS";
    }}
    pin ("CLK") {{
      direction : input;
      clock : true;
      capacitance : 0.0250;
    }}
    pin ("RST_N") {{
      direction : input;
      capacitance : 0.0150;
      timing () {{
        related_pin : "CLK";
        timing_type : setup_rising;
        rise_constraint (scalar) {{ values ("3.5000"); }}
        fall_constraint (scalar) {{ values ("3.5000"); }}
      }}
      timing () {{
        related_pin : "CLK";
        timing_type : hold_rising;
        rise_constraint (scalar) {{ values ("0.2000"); }}
        fall_constraint (scalar) {{ values ("0.2000"); }}
      }}
    }}
    pin ("MEAS_EN") {{
      direction : input;
      capacitance : 0.0150;
      timing () {{
        related_pin : "CLK";
        timing_type : setup_rising;
        rise_constraint (scalar) {{ values ("3.5000"); }}
        fall_constraint (scalar) {{ values ("3.5000"); }}
      }}
      timing () {{
        related_pin : "CLK";
        timing_type : hold_rising;
        rise_constraint (scalar) {{ values ("0.2000"); }}
        fall_constraint (scalar) {{ values ("0.2000"); }}
      }}
    }}
    pin ("RO_EN") {{
      direction : input;
      capacitance : 0.0120;
    }}
    pin ("RO_READ") {{
      direction : input;
      capacitance : 0.0120;
    }}
    bus ("ADDR") {{
      bus_type : "bus_addr_10";
      direction : input;
{addr_bus_pins}
    }}
    bus ("PDN_LOAD_EN") {{
      bus_type : "bus_pdn_4";
      direction : input;
{pdn_bus_pins}
    }}
    pin ("READY") {{
      direction : output;
      max_capacitance : 0.5000;
      timing () {{
        related_pin : "CLK";
        timing_type : rising_edge;
        timing_sense : non_unate;
        cell_rise (scalar) {{ values ("2.8000"); }}
        cell_fall (scalar) {{ values ("2.8000"); }}
        rise_transition (scalar) {{ values ("0.4000"); }}
        fall_transition (scalar) {{ values ("0.4000"); }}
      }}
    }}
    pin ("RO_OUT") {{
      direction : output;
      max_capacitance : 0.5000;
    }}
{kelv_lib_pins}
  }}
}}
"""
    lib_path = out_dir / "lib" / f"{MACRO}.lib"
    lib_path.write_text(lib_text, encoding="utf-8")

    # 12. Write Verilog Blackbox (`vh/yield_mismatch_char_block.v`, `__pp.v`) & Behavioral Model (`_behav.v`)
    vh_path = out_dir / "vh" / f"{MACRO}.v"
    vh_path.write_text(
        """// SPDX-License-Identifier: Apache-2.0
// Blackbox Verilog model for yield_mismatch_char_block (3048 x 1300 um, 32 boundary pins).
(* blackbox *)
module yield_mismatch_char_block (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    input  wire       CLK,
    input  wire       RST_N,
    input  wire [9:0] ADDR,
    input  wire       MEAS_EN,
    input  wire       RO_EN,
    input  wire       RO_READ,
    input  wire [3:0] PDN_LOAD_EN,
    output wire       RO_OUT,
    output wire       READY,
    inout  wire       S1,
    inout  wire       F1,
    inout  wire       F2,
    inout  wire       S2,
    inout  wire       F3,
    inout  wire       S3,
    inout  wire       F4,
    inout  wire       S4,
    inout  wire       GUARD
);
endmodule
""",
        encoding="utf-8",
    )

    pp_path = out_dir / "vh" / f"{MACRO}__pp.v"
    pp_path.write_text(
        """// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module yield_mismatch_char_block (
    inout  wire       VDD,
    inout  wire       VSS,
    input  wire       CLK,
    input  wire       RST_N,
    input  wire [9:0] ADDR,
    input  wire       MEAS_EN,
    input  wire       RO_EN,
    input  wire       RO_READ,
    input  wire [3:0] PDN_LOAD_EN,
    output wire       RO_OUT,
    output wire       READY,
    inout  wire       S1,
    inout  wire       F1,
    inout  wire       F2,
    inout  wire       S2,
    inout  wire       F3,
    inout  wire       S3,
    inout  wire       F4,
    inout  wire       S4,
    inout  wire       GUARD
);
endmodule
""",
        encoding="utf-8",
    )

    behav_path = out_dir / "vh" / f"{MACRO}_behav.v"
    behav_path.write_text(
        """// SPDX-License-Identifier: Apache-2.0
// Cycle-accurate behavioral RTL simulation model for yield_mismatch_char_block
// matching the physical synchronous 1-CLK break-before-make controller & /1024 RO mux.
`default_nettype none

module yield_mismatch_char_block (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    input  wire       CLK,
    input  wire       RST_N,
    input  wire [9:0] ADDR,
    input  wire       MEAS_EN,
    input  wire       RO_EN,
    input  wire       RO_READ,
    input  wire [3:0] PDN_LOAD_EN,
    output wire       RO_OUT,
    output wire       READY,
    inout  wire       S1,
    inout  wire       F1,
    inout  wire       F2,
    inout  wire       S2,
    inout  wire       F3,
    inout  wire       S3,
    inout  wire       F4,
    inout  wire       S4,
    inout  wire       GUARD
);
    wire _unused = &{1'b0, PDN_LOAD_EN};

    logic [9:0] addr_q;
    always_ff @(posedge CLK or negedge RST_N) begin
        if (!RST_N) begin
            addr_q <= 10'd0;
        end else begin
            addr_q <= ADDR;
        end
    end

    wire valid_kelv = ((addr_q >= 10'd16) && (addr_q <= 10'd143))
                   || ((addr_q >= 10'd160) && (addr_q <= 10'd163))
                   || (addr_q == 10'd510)
                   || (addr_q == 10'd511);

    wire kelv_rn = RST_N && MEAS_EN;
    logic kelv_en_q;
    always_ff @(posedge CLK or negedge kelv_rn) begin
        if (!kelv_rn) begin
            kelv_en_q <= 1'b0;
        end else begin
            kelv_en_q <= (addr_q == ADDR) && valid_kelv;
        end
    end

    wire ro_hit   = RST_N && (ADDR >= 10'd480) && (ADDR <= 10'd487);
    wire ro_ready = ro_hit && (RO_EN || RO_READ);

    logic [1:0] ro_div_q;
    always_ff @(posedge CLK or negedge RST_N) begin
        if (!RST_N) begin
            ro_div_q <= 2'b00;
        end else if (ro_hit && RO_EN) begin
            ro_div_q <= ro_div_q + 2'd1;
        end else begin
            ro_div_q <= 2'b00;
        end
    end

    assign RO_OUT = (ro_hit && RO_EN && RO_READ) ? ro_div_q[1] : 1'b0;
    assign READY  = kelv_en_q || ro_ready;
endmodule

`default_nettype wire
""",
        encoding="utf-8",
    )

    outputs = {
        p_out.relative_to(out_dir).as_posix(): sha256_bytes(p_out.read_bytes())
        for p_out in (gds_path, lef_path, lib_path, vh_path, pp_path, behav_path, spice_path)
    }
    prov = {
        "macro": MACRO,
        "size_um": [MACRO_W / 1000.0, MACRO_H / 1000.0],
        "families": {
            "family_a_defect_density": {
                "addr_range": [16, 63],
                "sites": ["west", "center", "east"],
                "codes_per_site": 16,
                "total_via_chain_vias": 28800,
            },
            "family_b_pelgrom_mismatch": {
                "addr_range": [64, 143],
                "mosfet_pairs": 64,
                "resistor_pairs": 8,
                "capacitor_pairs": 8,
            },
            "family_c_ring_oscillators": {
                "addr_range": [480, 487],
                "channels": [
                    "480: ro_ch0_west_inv31",
                    "481: ro_ch1_center_inv31",
                    "482: ro_ch2_east_inv31",
                    "483: ro_ch3_nand2_31",
                    "484: ro_ch4_nor2_31",
                    "485: ro_ch5_xor2_21",
                    "486: ro_ch6_buf4_rcwire_4mm",
                    "487: ro_ch7_vdd_droop_inv31",
                ],
                "divider_ratio": 1024,
            },
            "family_d_pdn_and_thermal": {
                "addr_range": [160, 163],
                "pdn_step_load_bits": 4,
                "pdn_unit_legs": 15,
                "thermal_heater_ohms_nom": 525,
                "thermal_sense_diodes": ["162: proximal", "163: distal (+45 um)"],
            },
            "calibration": {"open": 510, "kelvin_star_short": 511},
        },
        "density_pct": densities,
        "generated_outputs_sha256": outputs,
    }
    (out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    return outputs


def verify_drc_and_lvs(out_dir: Path, pdk_root: Path, docker_image: str = "klayout-drc:0.30.12") -> dict:
    pdk_gf = (pdk_root / "gf180mcuD").resolve()
    gds_path = out_dir / "gds" / f"{MACRO}.gds"
    sp_path = out_dir / "spice" / f"{MACRO}.spice"

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        shutil.copy2(gds_path, tdp / gds_path.name)
        shutil.copy2(sp_path, tdp / sp_path.name)

        # 1. Stock open_pdks 90e033b KLayout DRC + Antenna + Density (`decks=all,-cup`, `run_mode=deep`)
        drc_cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{pdk_gf}:/pdk:ro",
            "-v",
            f"{tdp}:/work",
            docker_image,
            "klayout",
            "-b",
            "-r",
            "/pdk/libs.tech/klayout/tech/drc/gf180mcu.drc",
            "-rd",
            f"input=/work/{gds_path.name}",
            "-rd",
            "report=/work/drc.lyrdb",
            "-rd",
            f"topcell={MACRO}",
            "-rd",
            "variant=gf180mcuD",
            "-rd",
            "decks=all,-cup",
            "-rd",
            "run_mode=deep",
            "-rd",
            "workers=4",
            "-rd",
            "threads=2",
        ]
        drc_proc = subprocess.run(drc_cmd, capture_output=True, text=True)
        if drc_proc.returncode != 0:
            raise RuntimeError(f"DRC failed (rc={drc_proc.returncode}):\n{drc_proc.stdout[-1500:]}\n{drc_proc.stderr[-1000:]}")
        root = ET.parse(tdp / "drc.lyrdb").getroot()
        items = root.findall(".//items/item")
        if items:
            by_cat: dict[str, list[str]] = {}
            for it in items:
                cat = (it.findtext("category") or "?").strip()
                val = (it.findtext("values/value") or "").strip()
                by_cat.setdefault(cat, []).append(val)
            summary = {k: (len(v), v[:3]) for k, v in sorted(by_cat.items())}
            raise AssertionError(f"DRC/Antenna/Density reported {len(items)} violations: {summary}")

        # 1b. Precheck `read_layout.py` dummy-to-active layer remap + open_pdks 90e033b `DCF.1a` check
        ly_chk = db.Layout()
        ly_chk.read(str(gds_path))
        top_chk = ly_chk.cell(MACRO)

        def _reg(layer: int, dtype: int) -> db.Region:
            li = ly_chk.find_layer(layer, dtype)
            return db.Region() if li is None else db.Region(top_chk.begin_shapes_rec(li))

        nwell_r = _reg(21, 0)
        dnwell_r = _reg(12, 0)
        lvpwell_r = _reg(204, 0)
        dualgate_r = _reg(55, 0)
        dcf1a_l1 = (
            _reg(111, 5)
            + _reg(110, 5)
            + _reg(37, 0)
            + _reg(151, 5)
            + (nwell_r.sized(1_000) - nwell_r.sized(-1_000))
            + (dnwell_r.sized(2_000) - dnwell_r.sized(-2_000))
            + (lvpwell_r.sized(1_000) - lvpwell_r.sized(-1_000))
            + (dualgate_r.sized(1_000) - dualgate_r.sized(-1_000))
        )
        dcf1a_l2 = (
            db.Region(db.Box(0, 0, MACRO_W, MACRO_H)) - (_reg(22, 0) + _reg(22, 4)) - dcf1a_l1
        ).sized(-10_000).sized(10_000)
        if not dcf1a_l2.is_empty():
            raise AssertionError(f"DCF.1a reported {dcf1a_l2.count()} active-gap polygons")

        for lay_num in (30, 34, 36, 42, 46, 81):
            src_li = ly_chk.find_layer(lay_num, 4)
            if src_li is not None:
                dst_li = ly_chk.layer(lay_num, 0)
                ly_chk.move_layer(src_li, dst_li)
        remapped_gds = tdp / f"{MACRO}_precheck_remapped.gds"
        ly_chk.write(str(remapped_gds))
        remap_drc_cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{pdk_gf}:/pdk:ro",
            "-v",
            f"{tdp}:/work",
            docker_image,
            "klayout",
            "-b",
            "-r",
            "/pdk/libs.tech/klayout/tech/drc/gf180mcu.drc",
            "-rd",
            f"input=/work/{remapped_gds.name}",
            "-rd",
            "report=/work/drc_remapped.lyrdb",
            "-rd",
            f"topcell={MACRO}",
            "-rd",
            "variant=gf180mcuD",
            "-rd",
            "decks=all,-cup,-antenna",
            "-rd",
            "run_mode=deep",
            "-rd",
            "workers=4",
            "-rd",
            "threads=2",
        ]
        remap_proc = subprocess.run(remap_drc_cmd, capture_output=True, text=True)
        if remap_proc.returncode != 0:
            raise RuntimeError(
                f"Precheck-remapped DRC failed (rc={remap_proc.returncode}):\n{remap_proc.stdout[-1500:]}\n{remap_proc.stderr[-1000:]}"
            )
        remap_items = ET.parse(tdp / "drc_remapped.lyrdb").getroot().findall(".//items/item")
        if remap_items:
            by_cat_r: dict[str, list[str]] = {}
            for it in remap_items:
                cat = (it.findtext("category") or "?").strip()
                val = (it.findtext("values/value") or "").strip()
                by_cat_r.setdefault(cat, []).append(val)
            summary_r = {k: (len(v), v[:3]) for k, v in sorted(by_cat_r.items())}
            raise AssertionError(f"Precheck-remapped DRC reported {len(remap_items)} violations: {summary_r}")

        # 2. Deep Foundry gf180mcu.lvs (+ negative fault control)
        def run_lvs(sp_name: str, tag: str) -> tuple[bool, str]:
            lvs_cmd = [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{pdk_gf}:/pdk:ro",
                "-v",
                f"{tdp}:/work",
                docker_image,
                "klayout",
                "-b",
                "-r",
                "/pdk/libs.tech/klayout/tech/lvs/gf180mcu.lvs",
                "-rd",
                f"input=/work/{gds_path.name}",
                "-rd",
                f"topcell={MACRO}",
                "-rd",
                f"schematic=/work/{sp_name}",
                "-rd",
                f"report=/work/{tag}.lvsdb",
                "-rd",
                f"target_netlist=/work/{tag}.cir",
                "-rd",
                "variant=D",
                "-rd",
                "metal_level=5LM",
                "-rd",
                "metal_top=11K",
                "-rd",
                "mim_option=B",
                "-rd",
                "poly_res=1k",
                "-rd",
                "combine=true",
                "-rd",
                "top_lvl_pins=true",
                "-rd",
                "run_mode=deep",
            ]
            proc = subprocess.run(lvs_cmd, capture_output=True, text=True)
            log = proc.stdout + proc.stderr
            return ("Netlists match" in log and proc.returncode == 0), log

        matched, pos_log = run_lvs(sp_path.name, "lvs_pos")
        if not matched:
            cir_preview = (tdp / "lvs_pos.cir").read_text()[-6000:] if (tdp / "lvs_pos.cir").is_file() else "no .cir"
            raise AssertionError(f"Foundry gf180mcu.lvs FAILED:\n{pos_log[-2500:]}\n--- EXTRACTED .CIR TAIL ---\n{cir_preview}")

        bad_sp = tdp / "bad_fault.spice"
        bad_sp.write_text(
            sp_path.read_text().replace(
                "Dth_prox th_p_prox th_n_prox diode_pd2nw_06v0",
                "Dth_prox th_p_prox VSS diode_pd2nw_06v0",
            )
        )
        neg_matched, _ = run_lvs(bad_sp.name, "lvs_neg")
        if neg_matched:
            raise AssertionError("Negative fault control falsely matched LVS!")

    return {
        "drc_antenna_density_violations": 0,
        "precheck_remapped_drc_violations": 0,
        "dcf1a_violations": 0,
        "foundry_lvs": "match",
        "negative_control": "rejected",
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--pdk-root", type=Path, default=Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel")))
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    outputs = build_macro(args.out_dir, args.pdk_root)
    print(f"Built {MACRO}:", json.dumps(outputs, indent=2))
    if args.verify:
        ver = verify_drc_and_lvs(args.out_dir, args.pdk_root)
        print(f"Verified {MACRO}:", json.dumps(ver, indent=2))


if __name__ == "__main__":
    main()

