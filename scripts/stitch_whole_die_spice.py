#!/usr/bin/env python3
"""Stitch a collision-free, Foundry-KLayout-gf180mcu.lvs-compatible whole-die SPICE netlist.

Builds the Stage-2 transistor-level whole-die reference SPICE netlist (`chip_top.spice`)
from either:
  1. OpenROAD's powered gate-level Verilog netlist (`--pnl final/pnl/chip_top.pnl.v`), OR
  2. OpenROAD's routed DEF (`--def chip_top.routed.def`, optionally emitting `--pnl-out`),

combined with:
  - Authoritative PDK standard-cell CDL (`gf180mcu_fd_sc_mcu7t5v0.cdl`),
  - Authoritative PDK I/O padring CDL (`gf180mcu_fd_io.cdl`), and
  - Every integrated IP block's transistor/gate SPICE netlist (`ip/*/spice/*.spice`).

Handles the four GF180MCU whole-die SPICE stitching hazards cleanly and deterministically:
  (a) Deduplicates stdcell/IO `.SUBCKT` definitions embedded inside macro `.spice` files
      (e.g. `antifuse_macro.spice`'s 67 embedded `gf180mcu_fd_sc_mcu7t5v0__*` cells)
      against the authoritative PDK CDL definitions after verifying exact pin-order parity.
  (b) Namespaces block-local helper `.SUBCKT`s (`<helper>` -> `<macro>__<helper>`) so two
      macros defining local helpers (`inv_1`, `ls_hv06`, `ro21_*`, `efuse_ls`, ...) never
      collide and KLayout `align` flattens block-internal helpers cleanly into each macro.
  (c) Translates xschem/Calibre/curated-deck device cards (`XM*`, `XR*`, `XC*`, `XXf ... efuse`,
      `$[ppolyf_u] $SUB=... $W=... $L=...`, `$[cap_nmos_06v0]`, `cap_mim_2f0_m4m5_noshield`,
      `AREA=/PJ=`) into the exact native SPICE primitive cards (`M`, `R`, `C`, `D`, `Q`)
      expected by Foundry KLayout `gf180mcu.lvs` (`SubcircuitModelsReader`).
  (d) Prunes 0-device physical-only filler/tap/artwork instances (`fill_1..64`, `endcap`,
      `filltie`, `gf180mcu_fd_io__fill1`, `fillnc`, `brk2`, `brk5`, `bare_hv_pad`,
      `qrcode_id`, `shuttle_id`, `project_id`, `logo`, `marker`) while keeping decap-bearing
      and active cells (`fillcap_*`, `gf180mcu_fd_io__fill5`, `fill10`, `cor`, `tieh`, `tiel`,
      `vpp_hv_pad_dw2ps`), pairing `DVDD -> VDD` / `DVSS -> VSS`, and matching `chip_top`'s
      top-level port list to `--gds` labels when supplied.
"""

from __future__ import annotations

import argparse
import dataclasses
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

TOP_MODULE_DEFAULT = "chip_top"
SCL_DEFAULT = "gf180mcu_fd_sc_mcu7t5v0"
PAD_DEFAULT = "gf180mcu_fd_io"

# Foundry shuttle padring supply pairing (src/chip_top.sv: assign VDD = DVDD; assign VSS = DVSS)
SUPPLY_PAIRS: dict[str, str] = {
    "DVDD": "VDD",
    "VNW": "VDD",
    "DVSS": "VSS",
    "VPW": "VSS",
}

# Conductive pin-label layers read by gf180mcu.lvs (`layers_definitions.lvs`)
GDS_LABEL_LAYERS: tuple[tuple[int, int], ...] = (
    (30, 10),  # poly2_label
    (34, 10),  # metal1_label
    (36, 10),  # metal2_label
    (42, 10),  # metal3_label
    (46, 10),  # metal4_label
    (81, 10),  # metal5_label
)

# 0-pin physical artwork macros (floating metal + NDMY/PMNDMY only, 0 FEOL layers)
ARTWORK_ONLY_MASTERS: frozenset[str] = frozenset(
    {
        "gf180mcu_ws_ip__logo",
        "gf180mcu_ws_ip__marker",
        "gf180mcu_ws_ip__project_id",
        "gf180mcu_ws_ip__qrcode_id",
        "gf180mcu_ws_ip__shuttle_id",
        "gf180_chip_art__wafer_space_140",
        "gf180_chip_art__wafer_space_171",
        "gf180_chip_art__corner_swatch",
        "gf180_chip_art__owl_140",
        "gf180_chip_art__owl_166",
    }
)


def is_artwork_only_master(name: str) -> bool:
    return name in ARTWORK_ONLY_MASTERS or name.startswith("gf180_chip_art__")

# CMP planarization dummy-fill `(layer, 4)` -> corresponding drawn `(layer, 0)` pairs
CMP_DUMMY_TO_DRAWN_LAYERS: tuple[tuple[tuple[int, int], tuple[int, int]], ...] = (
    ((22, 4), (22, 0)),  # COMP_dummy vs COMP
    ((30, 4), (30, 0)),  # Poly2_dummy vs Poly2
    ((34, 4), (34, 0)),  # Metal1_dummy vs Metal1
    ((36, 4), (36, 0)),  # Metal2_dummy vs Metal2
    ((42, 4), (42, 0)),  # Metal3_dummy vs Metal3
    ((46, 4), (46, 0)),  # Metal4_dummy vs Metal4
    ((81, 4), (81, 0)),  # Metal5_dummy vs Metal5
)

CMP_DUMMY_CONTAINER_PREFIXES: tuple[str, ...] = (
    "COMP_FILL",
    "POLY2_FILL",
    "METAL1_FILL",
    "METAL2_FILL",
    "METAL3_FILL",
    "METAL4_FILL",
    "METAL5_FILL",
    "COMP_fill_cell",
    "Poly2_fill_cell",
    "Metal1_fill_cell",
    "Metal2_fill_cell",
    "Metal3_fill_cell",
    "Metal4_fill_cell",
    "Metal5_fill_cell",
)

# Layers retained inside pin-only macro abstract subcells (e.g. `cryo_char_block__*`):
# BEOL Metal1..Metal5 + Via1..Via4 + Option-B MIM FuseTop (so Via4 over FuseTop does not short
# Metal5 to Metal4) + Metal1..Metal5 pin text labels. Erasing FEOL/well/tap/marker layers inside
# verified macro abstract subcells prevents unnamed substrate/well pin leakage and skips redundant
# FEOL boolean extraction inside sub-blocks already abstracted as pin-only `.subckt ... .ends`.
ABSTRACT_CELL_KEEP_LAYERS: frozenset[tuple[int, int]] = frozenset(
    {
        (34, 0),
        (35, 0),
        (36, 0),
        (38, 0),
        (42, 0),
        (40, 0),
        (46, 0),
        (41, 0),
        (81, 0),
        (75, 0),
        (34, 10),
        (36, 10),
        (42, 10),
        (46, 10),
        (81, 10),
    }
)

# GF180D primitive device models recognized by Foundry KLayout `gf180mcu.lvs`
MOS_MODELS: frozenset[str] = frozenset(
    {
        "nfet_03v3",
        "pfet_03v3",
        "nfet_03v3_dn",
        "pfet_03v3_dn",
        "nfet_05v0",
        "pfet_05v0",
        "nfet_05v0_dn",
        "pfet_05v0_dn",
        "nfet_06v0",
        "pfet_06v0",
        "nfet_06v0_dn",
        "pfet_06v0_dn",
        "nfet_06v0_nvt",
        "nfet_06v0_dss",
        "pfet_06v0_dss",
        "nfet_03v3_dss",
        "pfet_03v3_dss",
        "nfet_05v0_dss",
        "pfet_05v0_dss",
        "nfet_10v0_asym",
        "pfet_10v0_asym",
    }
)

RES_3TERM_MODELS: frozenset[str] = frozenset(
    {
        "nplus_u",
        "nplus_u_dw",
        "pplus_u",
        "pplus_u_dw",
        "nplus_s",
        "nplus_s_dw",
        "pplus_s",
        "pplus_s_dw",
        "nwell",
        "pwell",
        "npolyf_u",
        "npolyf_u_dw",
        "ppolyf_u",
        "ppolyf_u_dw",
        "npolyf_s",
        "npolyf_s_dw",
        "ppolyf_s",
        "ppolyf_s_dw",
        "ppolyf_u_1k",
        "ppolyf_u_1k_dw",
        "ppolyf_u_1k_6p0",
        "ppolyf_u_1k_6p0_dw",
        "ppolyf_u_2k",
        "ppolyf_u_2k_dw",
        "ppolyf_u_2k_6p0",
        "ppolyf_u_2k_6p0_dw",
        "ppolyf_u_3k",
        "ppolyf_u_3k_dw",
        "ppolyf_u_3k_6p0",
        "ppolyf_u_3k_6p0_dw",
    }
)

RES_2TERM_MODELS: frozenset[str] = frozenset(
    {
        "rm1",
        "rm2",
        "rm3",
        "rm4",
        "rm5",
        "tm6k",
        "tm9k",
        "tm11k",
        "tm30k",
        "efuse",
    }
)

# Map curated-deck MIM model aliases to Foundry gf180mcu.lvs `mimcap_extraction.lvs` names
CAP_MODEL_ALIASES: dict[str, str] = {
    "cap_mim_2f0fF": "cap_mim_2f0fF",
    "cap_mim_2f0ff": "cap_mim_2f0fF",
    "cap_mim_2f0_m4m5_noshield": "cap_mim_2f0fF",
    "cap_mim_2f0_m2m3_noshield": "cap_mim_2f0fF",
    "cap_mim_1f5fF": "cap_mim_1f5fF",
    "cap_mim_1f5ff": "cap_mim_1f5fF",
    "cap_mim_1f5_m4m5_noshield": "cap_mim_1f5fF",
    "cap_mim_1f5_m2m3_noshield": "cap_mim_1f5fF",
    "cap_mim_1f0fF": "cap_mim_1f0fF",
    "cap_mim_1f0ff": "cap_mim_1f0fF",
    "cap_mim_1f0_m4m5_noshield": "cap_mim_1f0fF",
    "cap_mim_1f0_m2m3_noshield": "cap_mim_1f0fF",
    "cap_nmos_03v3": "cap_nmos_03v3",
    "cap_nmos_03v3_dn": "cap_nmos_03v3_dn",
    "cap_pmos_03v3": "cap_pmos_03v3",
    "cap_pmos_03v3_dn": "cap_pmos_03v3_dn",
    "cap_nmos_06v0": "cap_nmos_06v0",
    "cap_nmos_06v0_dn": "cap_nmos_06v0_dn",
    "cap_pmos_06v0": "cap_pmos_06v0",
    "cap_pmos_06v0_dn": "cap_pmos_06v0_dn",
    "cap_nmos_03v3_b": "cap_nmos_03v3_b",
    "cap_pmos_03v3_b": "cap_pmos_03v3_b",
    "cap_nmos_06v0_b": "cap_nmos_06v0_b",
    "cap_pmos_06v0_b": "cap_pmos_06v0_b",
}

DIODE_MODELS: frozenset[str] = frozenset(
    {
        "diode_nd2ps_03v3",
        "diode_nd2ps_03v3_dn",
        "diode_nd2ps_06v0",
        "diode_nd2ps_06v0_dn",
        "diode_pd2nw_03v3",
        "diode_pd2nw_03v3_dn",
        "diode_pd2nw_06v0",
        "diode_pd2nw_06v0_dn",
        "diode_nw2ps_03v3",
        "diode_nw2ps_06v0",
        "diode_pw2dw_03v3",
        "diode_pw2dw_06v0",
        "diode_dw2ps_03v3",
        "diode_dw2ps_06v0",
        "sc_diode",
    }
)

BJT_3TERM_MODELS: frozenset[str] = frozenset(
    {
        "pnp_10p00x10p00",
        "pnp_05p00x05p00",
        "pnp_10p00x00p42",
        "pnp_05p00x00p42",
    }
)

BJT_4TERM_MODELS: frozenset[str] = frozenset(
    {
        "npn_10p00x10p00",
        "npn_05p00x05p00",
        "npn_00p54x16p00",
        "npn_00p54x08p00",
        "npn_00p54x04p00",
        "npn_00p54x02p00",
    }
)

_MODEL_CANONICAL: dict[str, tuple[str, str]] = {}
for _m in MOS_MODELS:
    _MODEL_CANONICAL[_m.lower()] = ("M", _m)
for _m in RES_3TERM_MODELS:
    _MODEL_CANONICAL[_m.lower()] = ("R3", _m)
for _m in RES_2TERM_MODELS:
    _MODEL_CANONICAL[_m.lower()] = ("R2", _m)
for _k, _v in CAP_MODEL_ALIASES.items():
    _MODEL_CANONICAL[_k.lower()] = ("C", _v)
for _m in DIODE_MODELS:
    _MODEL_CANONICAL[_m.lower()] = ("D", _m)
for _m in BJT_3TERM_MODELS:
    _MODEL_CANONICAL[_m.lower()] = ("Q3", _m)
for _m in BJT_4TERM_MODELS:
    _MODEL_CANONICAL[_m.lower()] = ("Q4", _m)


class StitchError(RuntimeError):
    """Raised when SPICE/Verilog/DEF stitching encounters an inconsistent netlist."""


_SI_SUFFIXES: dict[str, float] = {
    "f": 1e-15,
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "m": 1e-3,
    "k": 1e3,
    "meg": 1e6,
    "g": 1e9,
    "t": 1e12,
}

_NUM_RE = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)([a-zA-Z]*)$")


def parse_spice_float(raw: str) -> float:
    """Parse a SPICE numeric literal (`10u`, `40e-12`, `0.55U`, `29.999e3`)."""
    s = raw.strip().strip("'\"")
    m = _NUM_RE.match(s)
    if not m:
        raise StitchError(f"Cannot parse SPICE number {raw!r}")
    val = float(m.group(1))
    suf = m.group(2).lower()
    if not suf:
        return val
    if suf in _SI_SUFFIXES:
        return val * _SI_SUFFIXES[suf]
    for key in ("meg", "f", "p", "n", "u", "m", "k", "g", "t"):
        if suf.startswith(key):
            return val * _SI_SUFFIXES[key]
    raise StitchError(f"Unknown SPICE unit suffix in {raw!r}")


def format_spice_num(val: float) -> str:
    return f"{val:.12g}"


@dataclasses.dataclass
class SubcktDef:
    name: str
    ports: list[str]
    body_lines: list[str]  # Normalized SPICE body lines (primitives & X-calls)
    source: str
    subckt_calls: list[tuple[str, list[str], str]] = dataclasses.field(default_factory=list)
    primitive_count: int = 0
    is_abstract_blackbox: bool = False
    abstract_parent_macro: str | None = None


_QUOTED_PARAM_RE = re.compile(r"([A-Za-z_]\w*)\s*=\s*'[^']*'")
_BARE_EQ_SPACE_RE = re.compile(r"([A-Za-z_$][\w$]*)\s*=\s*([^\s]+)")


def flatten_spice_continuations(text: str) -> list[str]:
    """Join `+` continuation lines while stripping pure comment / blank lines."""
    logical: list[str] = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("*"):
            continue
        if s.startswith("+"):
            payload = s[1:].strip()
            if logical:
                logical[-1] = f"{logical[-1]} {payload}"
            elif payload:
                logical.append(payload)
        else:
            logical.append(s)
    return logical


def _tokenize_card(line: str) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """Split a single flattened SPICE card into positional tokens, normal params, and `$` params.

    Single-quoted ngspice expressions (e.g. `ad='int((nf+1)/2) * W/nf * 0.18u'`)
    are stripped before whitespace splitting because KLayout's LVS reader only
    compares geometric W/L/A/P parameters.
    """
    cleaned = _QUOTED_PARAM_RE.sub("", line)
    # Collapse `foo = bar` around `=`
    cleaned = _BARE_EQ_SPACE_RE.sub(r"\1=\2", cleaned)
    positional: list[str] = []
    params: dict[str, str] = {}
    dollar_params: dict[str, str] = {}
    for tok in cleaned.split():
        if tok == "$":
            continue
        if tok.startswith("$[") and tok.endswith("]"):
            dollar_params["MODEL"] = tok[2:-1]
            continue
        if "=" in tok:
            k, v = tok.split("=", 1)
            if k.startswith("$"):
                dollar_params[k[1:].upper()] = v
            else:
                params[k.upper()] = v
        else:
            positional.append(tok)
    return positional, params, dollar_params


def pdk_has_io_nd2ps_lvpwell_quirk(pdk_variant_dir: Path | None) -> bool:
    """Detect upstream open_pdks `diode_extraction.lvs` `'P' => lvpwell_con` quirk on `diode_nd2ps_06v0`.

    In open_pdks gf180mcuD (`90e033b` / `f6eeac7`), `diode_extraction.lvs` extracts
    `diode_nd2ps_06v0` (outside DNWELL) with `'P' => lvpwell_con` (drawn layer 204/0),
    whereas foundry `gf180mcu_fd_io.gds` draws `diode_nd2ps_06v0` directly in bare
    p-substrate without layer 204/0 (`with_lvpwell = 0.00 um^2`).
    """
    if pdk_variant_dir is None:
        return False
    deck = pdk_variant_dir / "libs.tech" / "klayout" / "tech" / "lvs" / "rule_decks" / "diode_extraction.lvs"
    if not deck.is_file():
        return False
    text = deck.read_text(encoding="utf-8", errors="replace")
    return bool(
        re.search(
            r"diode\(\s*['\"]diode_nd2ps_06v0['\"]\s*\)\s*,\s*\{[^}]*['\"]P['\"]\s*=>\s*lvpwell_con\b",
            text,
        )
    )


def _safe_inst_suffix(raw_name: str, prefix_char: str) -> str:
    """Return `<prefix_char><suffix>` without losing uniqueness."""
    if raw_name and raw_name[0].upper() == prefix_char.upper():
        return prefix_char + raw_name[1:]
    return f"{prefix_char}_{raw_name}"


def normalize_device_or_call(
    line: str,
    *,
    in_foundry_io_cdl: bool = False,
    workaround_io_nd2ps: bool = False,
    stats: dict[str, int] | None = None,
) -> tuple[str | None, tuple[str, list[str], str] | None, bool]:
    """Normalize one SPICE body line for Foundry KLayout `gf180mcu.lvs`.

    Returns `(emitted_line_or_none, subckt_call_tuple_or_none, is_primitive)`.
    `subckt_call_tuple` is `(inst_token, net_tokens, target_subckt)` when the line
    is a hierarchical `X` subcircuit instantiation (not a primitive device model).
    """
    pos, params, dparams = _tokenize_card(line)
    if not pos:
        return None, None, False

    head = pos[0]
    lead = head[0].upper()

    # Check if an `X` card is actually a primitive device call (xschem / RF generator / .spice)
    if lead == "X":
        if len(pos) < 3:
            raise StitchError(f"Malformed X card: {line!r}")
        cand_model = pos[-1]
        canon = _MODEL_CANONICAL.get(cand_model.lower())
        if canon is None:
            # Genuine hierarchical subcircuit call!
            return None, (head, pos[1:-1], cand_model), False

        kind, model = canon
        nodes = pos[1:-1]
        if stats is not None:
            stats["x_primitive_cards_converted"] = stats.get("x_primitive_cards_converted", 0) + 1
        return _emit_primitive(
            kind=kind,
            raw_name=head,
            nodes=nodes,
            model=model,
            params=params,
            dparams=dparams,
            line=line,
            in_foundry_io_cdl=in_foundry_io_cdl,
            workaround_io_nd2ps=workaround_io_nd2ps,
            stats=stats,
        ), None, True

    if lead == "M":
        if len(pos) < 6:
            raise StitchError(f"Malformed M card: {line!r}")
        nodes = pos[1:5]
        raw_model = pos[5]
        _, model = _MODEL_CANONICAL.get(raw_model.lower(), ("M", raw_model))
        return _emit_primitive(
            kind="M",
            raw_name=head,
            nodes=nodes,
            model=model,
            params=params,
            dparams=dparams,
            line=line,
            in_foundry_io_cdl=in_foundry_io_cdl,
            workaround_io_nd2ps=workaround_io_nd2ps,
            stats=stats,
        ), None, True

    if lead == "R":
        # Calibre CDL form: `R0 n1 n2 $SUB=VDD $[ppolyf_u] $W=... $L=... r=...`
        # or native 3-term: `R0 n1 n2 vss ppolyf_u_1k L=10u W=1u R=10000`
        # or native 2-term: `Rlead_p fp sp rm2 l=2u w=0.4u`
        raw_model = dparams.get("MODEL")
        sub_node = dparams.get("SUB")
        rest = pos[1:]
        if raw_model is not None:
            # Remove optional numeric value if present after 2 nodes
            nodes = list(rest[:2])
            if len(rest) >= 3 and "R" not in params:
                try:
                    parse_spice_float(rest[2])
                    params.setdefault("R", rest[2])
                except StitchError:
                    nodes = list(rest[:3])
            if sub_node and len(nodes) == 2:
                nodes.append(sub_node)
        else:
            # Find model token among `rest`
            model_idx = None
            for idx in range(len(rest) - 1, 1, -1):
                if rest[idx].lower() in _MODEL_CANONICAL or re.match(r"^[A-Za-z_]", rest[idx]):
                    model_idx = idx
                    break
            if model_idx is None:
                raise StitchError(f"Cannot identify resistor model in {line!r}")
            raw_model = rest[model_idx]
            before = rest[:model_idx]
            # Handle extracted-style `R1 nA nB nW 98 ppolyf_u` where numeric R precedes model
            if len(before) in (3, 4):
                try:
                    parse_spice_float(before[-1])
                    params.setdefault("R", before[-1])
                    before = before[:-1]
                except StitchError:
                    pass
            nodes = list(before)

        canon_kind, model = _MODEL_CANONICAL.get(
            raw_model.lower(),
            ("R3" if len(nodes) == 3 else "R2", raw_model),
        )
        return _emit_primitive(
            kind=canon_kind,
            raw_name=head,
            nodes=nodes,
            model=model,
            params=params,
            dparams=dparams,
            line=line,
            in_foundry_io_cdl=in_foundry_io_cdl,
            workaround_io_nd2ps=workaround_io_nd2ps,
            stats=stats,
        ), None, True

    if lead == "C":
        raw_model = dparams.get("MODEL")
        rest = pos[1:]
        if raw_model is not None:
            nodes = list(rest[:2])
            if len(rest) >= 3 and "C" not in params:
                try:
                    parse_spice_float(rest[2])
                    params.setdefault("C", rest[2])
                except StitchError:
                    pass
        else:
            if len(rest) < 3:
                raise StitchError(f"Malformed C card: {line!r}")
            raw_model = rest[-1]
            before = rest[:-1]
            if len(before) == 3:
                params.setdefault("C", before[2])
                before = before[:2]
            nodes = list(before)
        _, model = _MODEL_CANONICAL.get(raw_model.lower(), ("C", raw_model))
        return _emit_primitive(
            kind="C",
            raw_name=head,
            nodes=nodes,
            model=model,
            params=params,
            dparams=dparams,
            line=line,
            in_foundry_io_cdl=in_foundry_io_cdl,
            workaround_io_nd2ps=workaround_io_nd2ps,
            stats=stats,
        ), None, True

    if lead == "D":
        if len(pos) < 4:
            raise StitchError(f"Malformed D card: {line!r}")
        nodes = pos[1:3]
        raw_model = pos[3]
        if len(pos) >= 5 and "A" not in params and "AREA" not in params:
            params["A"] = pos[4]
        if len(pos) >= 6 and "P" not in params and "PJ" not in params and "PERIM" not in params:
            params["P"] = pos[5]
        _, model = _MODEL_CANONICAL.get(raw_model.lower(), ("D", raw_model))
        return _emit_primitive(
            kind="D",
            raw_name=head,
            nodes=nodes,
            model=model,
            params=params,
            dparams=dparams,
            line=line,
            in_foundry_io_cdl=in_foundry_io_cdl,
            workaround_io_nd2ps=workaround_io_nd2ps,
            stats=stats,
        ), None, True

    if lead == "Q":
        if len(pos) < 5:
            raise StitchError(f"Malformed Q card: {line!r}")
        raw_model = pos[-1]
        nodes = pos[1:-1]
        canon_kind, model = _MODEL_CANONICAL.get(
            raw_model.lower(),
            ("Q4" if len(nodes) == 4 else "Q3", raw_model),
        )
        return _emit_primitive(
            kind=canon_kind,
            raw_name=head,
            nodes=nodes,
            model=model,
            params=params,
            dparams=dparams,
            line=line,
            in_foundry_io_cdl=in_foundry_io_cdl,
            workaround_io_nd2ps=workaround_io_nd2ps,
            stats=stats,
        ), None, True

    raise StitchError(f"Unsupported SPICE card {line!r}")


def _emit_primitive(
    *,
    kind: str,
    raw_name: str,
    nodes: list[str],
    model: str,
    params: dict[str, str],
    dparams: dict[str, str],
    line: str,
    in_foundry_io_cdl: bool,
    workaround_io_nd2ps: bool,
    stats: dict[str, int] | None,
) -> str | None:
    if kind == "M":
        if len(nodes) != 4:
            raise StitchError(f"MOSFET card expects 4 nodes (D G S B), got {nodes} in {line!r}")
        w = params.get("W") or dparams.get("W")
        l = params.get("L") or dparams.get("L")
        if not w or not l:
            raise StitchError(f"MOSFET card missing W/L in {line!r}")
        out = [f"{_safe_inst_suffix(raw_name, 'M')}", *nodes, model, f"W={w}", f"L={l}"]
        m_raw = params.get("M")
        if m_raw is not None and parse_spice_float(m_raw) != 1.0:
            out.append(f"M={m_raw}")
        return " ".join(out)

    if kind in ("R2", "R3"):
        expected = 3 if kind == "R3" else 2
        if len(nodes) != expected:
            raise StitchError(
                f"Resistor {model} expects {expected} nodes, got {nodes} in {line!r}"
            )
        name = _safe_inst_suffix(raw_name, "R")
        if model == "efuse":
            if stats is not None:
                stats["efuse_devices_converted"] = stats.get("efuse_devices_converted", 0) + 1
            return f"{name} {nodes[0]} {nodes[1]} efuse R=28.5714"
        w = params.get("W") or params.get("R_WIDTH") or dparams.get("W")
        l = params.get("L") or params.get("R_LENGTH") or dparams.get("L")
        if not w or not l:
            raise StitchError(f"Resistor {model} missing W/L in {line!r}")
        par_val = parse_spice_float(params.get("PAR", "1"))
        m_val = parse_spice_float(params.get("M", "1"))
        eff_par = par_val * m_val if ("PAR" not in params and m_val != 1.0) else par_val
        s_val = parse_spice_float(params.get("S", "1"))
        out = [name, *nodes, model, f"W={w}", f"L={l}"]
        if "R" in params:
            out.append(f"R={params['R']}")
        if eff_par != 1.0:
            out.append(f"PAR={format_spice_num(eff_par)}")
        if s_val != 1.0:
            out.append(f"S={format_spice_num(s_val)}")
        return " ".join(out)

    if kind == "C":
        if len(nodes) != 2:
            raise StitchError(f"Capacitor {model} expects 2 nodes, got {nodes} in {line!r}")
        name = _safe_inst_suffix(raw_name, "C")
        w = params.get("W") or params.get("C_WIDTH") or dparams.get("W")
        l = params.get("L") or params.get("C_LENGTH") or dparams.get("L")
        if not w or not l:
            raise StitchError(f"Capacitor {model} missing W/L in {line!r}")
        out = [name, *nodes, model, f"W={w}", f"L={l}"]
        if "M" in params and parse_spice_float(params["M"]) != 1.0:
            out.append(f"M={params['M']}")
        if "C" in params:
            out.append(f"C={params['C']}")
        return " ".join(out)

    if kind == "D":
        if len(nodes) != 2:
            raise StitchError(f"Diode {model} expects 2 nodes, got {nodes} in {line!r}")
        if in_foundry_io_cdl and workaround_io_nd2ps and model == "diode_nd2ps_06v0":
            if stats is not None:
                stats["foundry_io_nd2ps_omitted_for_open_pdks_quirk"] = (
                    stats.get("foundry_io_nd2ps_omitted_for_open_pdks_quirk", 0) + 1
                )
            return None
        name = _safe_inst_suffix(raw_name, "D")
        m_val = parse_spice_float(params.get("M", "1"))
        a_raw = params.get("A") or params.get("AREA")
        p_raw = params.get("P") or params.get("PJ") or params.get("PERIM")
        out = [name, *nodes, model]
        if a_raw is not None:
            out.append(f"A={format_spice_num(parse_spice_float(a_raw) * m_val)}")
        if p_raw is not None:
            out.append(f"P={format_spice_num(parse_spice_float(p_raw) * m_val)}")
        return " ".join(out)

    if kind in ("Q3", "Q4"):
        expected = 4 if kind == "Q4" else 3
        if len(nodes) != expected:
            raise StitchError(f"BJT {model} expects {expected} nodes, got {nodes} in {line!r}")
        name = _safe_inst_suffix(raw_name, "Q")
        out = [name, *nodes, model]
        ne = params.get("NE") or params.get("M")
        if ne is not None and parse_spice_float(ne) != 1.0:
            out.append(f"NE={ne}")
        return " ".join(out)

    raise StitchError(f"Internal error: unhandled primitive kind {kind!r}")


def parse_spice_subckts(
    text: str,
    *,
    source: str,
    in_foundry_io_cdl: bool = False,
    workaround_io_nd2ps: bool = False,
    stats: dict[str, int] | None = None,
) -> dict[str, SubcktDef]:
    """Parse all `.SUBCKT ... .ENDS` blocks in `text` into normalized `SubcktDef`s."""
    lines = flatten_spice_continuations(text)
    subckts: dict[str, SubcktDef] = {}
    cur_name: str | None = None
    cur_ports: list[str] = []
    cur_body: list[str] = []
    cur_calls: list[tuple[str, list[str], str]] = []
    cur_prims = 0

    for line in lines:
        low = line.lower()
        if low.startswith(".subckt "):
            if cur_name is not None:
                raise StitchError(f"Nested .SUBCKT inside {cur_name} in {source}")
            toks = line.split()
            if len(toks) < 2:
                raise StitchError(f"Malformed .SUBCKT header {line!r} in {source}")
            cur_name = toks[1]
            cur_ports = [t for t in toks[2:] if "=" not in t]
            cur_body = []
            cur_calls = []
            cur_prims = 0
            continue
        if low.startswith(".ends"):
            if cur_name is None:
                raise StitchError(f"Orphan .ENDS in {source}")
            if cur_name in subckts:
                raise StitchError(f"Duplicate .SUBCKT {cur_name} within single file {source}")
            subckts[cur_name] = SubcktDef(
                name=cur_name,
                ports=cur_ports,
                body_lines=cur_body,
                source=source,
                subckt_calls=cur_calls,
                primitive_count=cur_prims,
            )
            cur_name = None
            continue
        if low.startswith("."):
            # Ignore `.end`, `.global`, `.param`, `.option`, etc. outside/inside
            continue
        if cur_name is None:
            raise StitchError(
                f"Top-level SPICE statement outside .SUBCKT in {source}: {line!r}"
            )
        prim_line, call_tup, is_prim = normalize_device_or_call(
            line,
            in_foundry_io_cdl=in_foundry_io_cdl,
            workaround_io_nd2ps=workaround_io_nd2ps,
            stats=stats,
        )
        if is_prim:
            if prim_line is not None:
                cur_body.append(prim_line)
                cur_prims += 1
        elif call_tup is not None:
            cur_calls.append(call_tup)
            inst_tok, nets, target = call_tup
            cur_body.append(f"{_safe_inst_suffix(inst_tok, 'X')} {' '.join(nets)} {target}")

    if cur_name is not None:
        raise StitchError(f"Unterminated .SUBCKT {cur_name} in {source}")
    return subckts


def load_macro_spice_with_namespacing(
    spice_path: Path,
    *,
    root_macro: str | None,
    pdk_subckts: dict[str, SubcktDef],
    stats: dict[str, int],
) -> dict[str, SubcktDef]:
    """Load one macro `.spice` file, deduplicating PDK cells and prefixing local helpers.

    - Any `.SUBCKT` already in `pdk_subckts` (e.g. embedded `gf180mcu_fd_sc_mcu7t5v0__*`)
      is checked for exact port-order parity against `pdk_subckts` and dropped.
    - Any local helper `.SUBCKT <h>` (`<h> != <root_macro>`) is renamed to
      `<root_macro>__<h>` and all internal `X` calls targeting `<h>` are rewritten.
    """
    raw_subckts = parse_spice_subckts(
        spice_path.read_text(encoding="utf-8"),
        source=str(spice_path),
        in_foundry_io_cdl=False,
        workaround_io_nd2ps=False,
        stats=stats,
    )
    if not raw_subckts:
        raise StitchError(f"No .SUBCKT definitions found in {spice_path}")

    macro_name = root_macro or spice_path.stem
    if macro_name not in raw_subckts:
        if len(raw_subckts) == 1:
            macro_name = next(iter(raw_subckts))
        else:
            raise StitchError(
                f"Expected root .SUBCKT {macro_name!r} in {spice_path}, found {sorted(raw_subckts)}"
            )

    kept: dict[str, SubcktDef] = {}
    local_rename: dict[str, str] = {}
    for name, sdef in raw_subckts.items():
        if name in pdk_subckts:
            if sdef.ports != pdk_subckts[name].ports:
                raise StitchError(
                    f"Embedded PDK subckt {name} in {spice_path} has ports {sdef.ports}, "
                    f"differing from authoritative PDK CDL ports {pdk_subckts[name].ports}"
                )
            stats["deduplicated_embedded_pdk_subckts"] = (
                stats.get("deduplicated_embedded_pdk_subckts", 0) + 1
            )
            continue
        if name != macro_name:
            prefixed = (
                name if name.startswith(f"{macro_name}__") else f"{macro_name}__{name}"
            )
            local_rename[name] = prefixed
            if prefixed != name:
                stats["namespaced_helper_subckts"] = (
                    stats.get("namespaced_helper_subckts", 0) + 1
                )

    has_any_macro_primitives = any(
        s.primitive_count > 0 for k, s in raw_subckts.items() if k not in pdk_subckts
    )

    for name, sdef in raw_subckts.items():
        if name in pdk_subckts:
            continue
        new_name = local_rename.get(name, name)
        new_calls: list[tuple[str, list[str], str]] = []
        new_body: list[str] = []
        prim_idx = 0
        # Rebuild body preserving primitive lines and rewriting renamed helper calls
        for bline in sdef.body_lines:
            if bline[0].upper() == "X":
                toks = bline.split()
                target = toks[-1]
                new_target = local_rename.get(target, target)
                new_calls.append((toks[0], toks[1:-1], new_target))
                new_body.append(f"{toks[0]} {' '.join(toks[1:-1])} {new_target}")
            else:
                new_body.append(bline)
                prim_idx += 1
        # Pin-only abstract sub-blocks apply to abstract-stub macro decks (e.g. cryo_char_block,
        # where the macro SPICE has 0 primitives across all subcircuits), never to 0-device
        # well-tap/filler/markerless-antenna helper cells (e.g. sc_filltie, sc_antenna) inside
        # full transistor-level macros whose physical Nwell/LVPWELL taps must remain in GDS.
        is_tap_or_filler_helper = bool(
            re.search(
                r"__(?:sc_)?(?:fill(?:tie|_\d+)?|endcap|tap\w*|antenna)$",
                new_name,
                re.IGNORECASE,
            )
        )
        is_abs = (
            not has_any_macro_primitives
            and not is_tap_or_filler_helper
            and name != macro_name
            and sdef.primitive_count == 0
            and not new_calls
            and len(sdef.ports) > 0
        )
        if is_abs:
            stats["abstract_blackbox_subckts"] = (
                stats.get("abstract_blackbox_subckts", 0) + 1
            )
        kept[new_name] = SubcktDef(
            name=new_name,
            ports=list(sdef.ports),
            body_lines=new_body,
            source=sdef.source,
            subckt_calls=new_calls,
            primitive_count=sdef.primitive_count,
            is_abstract_blackbox=is_abs,
            abstract_parent_macro=macro_name if is_abs else None,
        )
    return kept


def compute_non_empty_subckts(all_subckts: dict[str, SubcktDef]) -> set[str]:
    """Return the set of subcircuit names that transitively contain >= 1 primitive or abstract sub-block."""
    memo: dict[str, bool] = {}

    def has_devices(name: str, stack: frozenset[str]) -> bool:
        if name in memo:
            return memo[name]
        if name in stack:
            raise StitchError(f"Recursive .SUBCKT cycle involving {name}")
        sdef = all_subckts.get(name)
        if sdef is None:
            return False
        if sdef.primitive_count > 0 or sdef.is_abstract_blackbox:
            memo[name] = True
            return True
        nxt = stack | {name}
        res = any(has_devices(target, nxt) for _, _, target in sdef.subckt_calls)
        memo[name] = res
        return res

    return {name for name in all_subckts if has_devices(name, frozenset())}


# ---------------------------------------------------------------------------
# LEF Pin Parser & Fast Streaming Routed-DEF -> Powered Gate-Level Verilog
# ---------------------------------------------------------------------------

_LEF_MACRO_RE = re.compile(r"^\s*MACRO\s+(\S+)\s*$")
_LEF_PIN_RE = re.compile(r"^\s*PIN\s+(\S+)\s*$")


def parse_lef_macro_pins(lef_path: Path) -> dict[str, list[str]]:
    """Parse `MACRO <name> -> [PIN <p>, ...]` from a LEF file."""
    macros: dict[str, list[str]] = {}
    cur_macro: str | None = None
    cur_pins: list[str] = []
    for raw in lef_path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = raw.strip()
        m_mac = _LEF_MACRO_RE.match(s)
        if m_mac:
            cur_macro = m_mac.group(1)
            cur_pins = []
            continue
        if cur_macro is not None:
            if s == f"END {cur_macro}":
                macros[cur_macro] = cur_pins
                cur_macro = None
                continue
            m_pin = _LEF_PIN_RE.match(s)
            if m_pin:
                p = m_pin.group(1)
                if p not in cur_pins:
                    cur_pins.append(p)
    return macros


def collect_all_lef_pins(pdk_variant_dir: Path, repo_root: Path) -> dict[str, list[str]]:
    """Load pin lists for all PDK stdcells, PDK IO cells, and `ip/*/lef/*.lef` macros."""
    pins: dict[str, list[str]] = {}
    candidates = [
        pdk_variant_dir / "libs.ref" / SCL_DEFAULT / "lef" / f"{SCL_DEFAULT}.lef",
        *sorted((pdk_variant_dir / "libs.ref" / PAD_DEFAULT / "lef").glob("*.lef")),
        *sorted((repo_root / "ip").glob("*/lef/*.lef")),
    ]
    for path in candidates:
        if path.is_file():
            pins.update(parse_lef_macro_pins(path))
    return pins


_DEF_COMP_RE = re.compile(r"^\s*-\s+(\S+)\s+(\S+)\b")
_DEF_PIN_CONN_RE = re.compile(r"\(\s*(\S+)\s+(\S+)\s*\)")


def _unescape_def_token(tok: str) -> str:
    """Convert DEF escaped identifier `bidir\\[14\\].pad` -> `bidir[14].pad`."""
    return tok.replace(r"\[", "[").replace(r"\]", "]").replace(r"\/", "/")


def _verilog_id(name: str) -> str:
    if re.match(r"^[A-Za-z_][A-Za-z0-9_$]*$", name):
        return name
    return f"\\{name} "


def _verilog_net_expr(name: str) -> str:
    """Format a net identifier for gate-level Verilog (keeping scalar/escaped nets clean)."""
    return _verilog_id(name)


def read_routed_def_streaming(def_path: Path) -> dict[str, Any]:
    """Stream-parse `PINS`, `COMPONENTS`, `SPECIALNETS`, and `NETS` from an OpenROAD DEF.

    Handles 700k+ component DEFs (~87 MB) in ~2 seconds with minimal memory by
    ignoring physical wire-segment coordinates (`+ ROUTED ...`, `+ FIXED ...`).
    """
    components: dict[str, str] = {}
    top_pins: list[str] = []
    nets: dict[str, list[tuple[str, str]]] = {}
    wildcards: dict[str, list[str]] = {}

    state = "HEADER"
    cur_net: str | None = None
    in_routing_geom = False

    with open(def_path, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            s = raw.strip()
            if not s:
                continue
            if state == "HEADER":
                if s.startswith("COMPONENTS "):
                    state = "COMPONENTS"
                elif s.startswith("PINS "):
                    state = "PINS"
                elif s.startswith("SPECIALNETS "):
                    state = "SPECIALNETS"
                    cur_net = None
                elif s.startswith("NETS "):
                    state = "NETS"
                    cur_net = None
                continue

            if state == "COMPONENTS":
                if s.startswith("END COMPONENTS"):
                    state = "HEADER"
                    continue
                if s.startswith("- "):
                    toks = s.split()
                    inst = _unescape_def_token(toks[1])
                    master = toks[2]
                    components[inst] = master
                continue

            if state == "PINS":
                if s.startswith("END PINS"):
                    state = "HEADER"
                    continue
                if s.startswith("- "):
                    toks = s.split()
                    top_pins.append(_unescape_def_token(toks[1]))
                continue

            if state in ("SPECIALNETS", "NETS"):
                if s.startswith(f"END {state}"):
                    state = "HEADER"
                    cur_net = None
                    in_routing_geom = False
                    continue
                if s.startswith("- "):
                    toks = s.split()
                    cur_net = _unescape_def_token(toks[1])
                    nets.setdefault(cur_net, [])
                    in_routing_geom = False
                    # Parse any `( inst pin )` pairs on the `- netname ...` header line itself
                    head_part = s.split(" + ", 1)[0]
                    for inst_raw, pin_raw in _DEF_PIN_CONN_RE.findall(head_part):
                        inst = _unescape_def_token(inst_raw)
                        pin = _unescape_def_token(pin_raw)
                        if inst == "PIN":
                            continue
                        if inst == "*":
                            wildcards.setdefault(cur_net, []).append(pin)
                        else:
                            nets[cur_net].append((inst, pin))
                    if " + ROUTED" in s or " + FIXED" in s or " + COVER" in s or " + SHIELD" in s:
                        in_routing_geom = True
                    if s.endswith(";"):
                        cur_net = None
                        in_routing_geom = False
                    continue

                if cur_net is not None:
                    if s.startswith("+ "):
                        kw = s.split(None, 2)[1] if len(s.split()) >= 2 else ""
                        if kw in ("ROUTED", "FIXED", "COVER", "NOSHIELD", "SHIELD", "RECT", "POLYGON", "VIA"):
                            in_routing_geom = True
                    elif not in_routing_geom and s.startswith("("):
                        head_part = s.split(" + ", 1)[0]
                        for inst_raw, pin_raw in _DEF_PIN_CONN_RE.findall(head_part):
                            inst = _unescape_def_token(inst_raw)
                            pin = _unescape_def_token(pin_raw)
                            if inst == "PIN":
                                continue
                            if inst == "*":
                                wildcards.setdefault(cur_net, []).append(pin)
                            else:
                                nets[cur_net].append((inst, pin))
                    if s.endswith(";"):
                        cur_net = None
                        in_routing_geom = False

    if not components:
        raise StitchError(f"DEF {def_path} contains 0 COMPONENTS")
    return {
        "components": components,
        "top_pins": top_pins,
        "nets": nets,
        "wildcards": wildcards,
    }


def def_to_powered_verilog(
    defn: dict[str, Any],
    master_pins: dict[str, list[str]],
    *,
    top_module: str = TOP_MODULE_DEFAULT,
    skip_masters: set[str] | None = None,
) -> str:
    """Convert parsed routed DEF into OpenROAD-equivalent powered gate-level Verilog (`pnl.v`)."""
    components: dict[str, str] = defn["components"]
    skip = skip_masters or set()

    # Build per-instance pin map for active/kept components only
    kept_insts = {
        inst: master for inst, master in components.items() if master not in skip
    }

    conn: dict[tuple[str, str], str] = {}
    for net_name, pairs in defn["nets"].items():
        for inst, pin in pairs:
            if inst not in kept_insts:
                continue
            prev = conn.setdefault((inst, pin), net_name)
            if prev != net_name:
                raise StitchError(
                    f"DEF assigns {inst}.{pin} to both {prev!r} and {net_name!r}"
                )

    # Expand `( * PIN )` SPECIALNETS wildcards across kept instances whose master exposes `PIN`
    by_pin_masters: dict[str, set[str]] = {}
    for master in set(kept_insts.values()):
        for p in master_pins.get(master, ()):
            by_pin_masters.setdefault(p, set()).add(master)

    for net_name, wpins in defn["wildcards"].items():
        for wpin in wpins:
            eligible_masters = by_pin_masters.get(wpin, set())
            if not eligible_masters:
                continue
            for inst, master in kept_insts.items():
                if master in eligible_masters:
                    conn.setdefault((inst, wpin), net_name)

    # Apply padring/stdcell implicit supply pairings (`DVDD -> VDD`, `DVSS -> VSS`, `VNW -> VDD`, `VPW -> VSS`)
    for paired_pin, supply_net in SUPPLY_PAIRS.items():
        eligible_masters = by_pin_masters.get(paired_pin, set())
        if not eligible_masters:
            continue
        for inst, master in kept_insts.items():
            if master in eligible_masters:
                conn.setdefault((inst, paired_pin), supply_net)

    ports: list[str] = []
    for p in ["VDD", "VSS", *sorted(defn["top_pins"])]:
        if p not in ports:
            ports.append(p)

    lines: list[str] = [
        f"module {_verilog_id(top_module)} ({', '.join(_verilog_net_expr(p) for p in ports)});",
    ]
    for p in ports:
        lines.append(f" inout {_verilog_net_expr(p)};")

    for inst in sorted(kept_insts):
        master = kept_insts[inst]
        mpins = master_pins.get(master)
        if mpins is None:
            if master in ARTWORK_ONLY_MASTERS:
                continue
            raise StitchError(
                f"Placed master {master!r} (instance {inst!r}) has no known CDL/LEF pin list"
            )
        bind_parts: list[str] = []
        for p in mpins:
            net = conn.get((inst, p))
            if net is not None:
                bind_parts.append(f".{_verilog_id(p)}({_verilog_net_expr(net)})")
        lines.append(
            f" {_verilog_id(master)} {_verilog_id(inst)} ({', '.join(bind_parts)});"
        )

    lines.append("endmodule")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Powered Gate-Level Verilog (`chip_top.pnl.v`) Parser
# ---------------------------------------------------------------------------

_V_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_V_LINE_COMMENT_RE = re.compile(r"//[^\n]*")
_V_ATTR_RE = re.compile(r"\(\*.*?\*\)", re.S)

_V_TOKEN_RE = re.compile(
    r"""
    \\[^\s]+(?=\s|$)             | # Escaped identifier (up to whitespace)
    \d+'[bBhHdDoO][0-9a-fA-FxXzZ_]+ | # Sized literal
    [A-Za-z_$][A-Za-z0-9_$.]*    | # Simple identifier
    \[\d+\s*:\s*\d+\]            | # Bus range [msb:lsb]
    \[\d+\]                      | # Single bit index [idx]
    [{},();=.]                     # Punctuation
    """,
    re.X,
)


def _clean_v_id(tok: str) -> str:
    return tok[1:] if tok.startswith("\\") else tok


@dataclasses.dataclass
class PnlInstance:
    master: str
    name: str
    conns: dict[str, list[str]]  # port_name -> list of scalar net tokens (MSB..LSB)


@dataclasses.dataclass
class PnlModule:
    name: str
    ports: list[str]
    instances: list[PnlInstance]
    assigns: list[tuple[str, str]]


def parse_powered_verilog(text: str, *, top_module: str = TOP_MODULE_DEFAULT) -> PnlModule:
    """Parse OpenROAD's powered gate-level Verilog (`chip_top.pnl.v`) into `PnlModule`."""
    cleaned = _V_BLOCK_COMMENT_RE.sub(" ", text)
    cleaned = _V_LINE_COMMENT_RE.sub(" ", cleaned)
    cleaned = _V_ATTR_RE.sub(" ", cleaned)
    tokens = _V_TOKEN_RE.findall(cleaned)

    n = len(tokens)
    i = 0
    modules: dict[str, PnlModule] = {}

    def parse_expr_nets(idx: int, bus_widths: dict[str, tuple[int, int]]) -> tuple[list[str], int]:
        if idx >= n or tokens[idx] == ")":
            return [], idx
        if tokens[idx] == "{":
            idx += 1
            out: list[str] = []
            while idx < n and tokens[idx] != "}":
                if tokens[idx] == ",":
                    idx += 1
                    continue
                sub, idx = parse_expr_nets(idx, bus_widths)
                out.extend(sub)
            if idx < n and tokens[idx] == "}":
                idx += 1
            return out, idx

        base_raw = tokens[idx]
        was_escaped = base_raw.startswith("\\")
        base = _clean_v_id(base_raw)
        idx += 1
        # Only attach `[idx]` or `[msb:lsb]` to non-escaped identifiers
        # (escaped `\bidir_PAD[0]` already carries its `[0]` inside `base`)
        if not was_escaped and idx < n and tokens[idx].startswith("["):
            br = tokens[idx][1:-1].replace(" ", "")
            idx += 1
            if ":" in br:
                msb_s, lsb_s = br.split(":", 1)
                msb, lsb = int(msb_s), int(lsb_s)
                step = -1 if msb >= lsb else 1
                return [f"{base}[{b}]" for b in range(msb, lsb + step, step)], idx
            return [f"{base}[{int(br)}]"], idx

        if not was_escaped and base in bus_widths:
            msb, lsb = bus_widths[base]
            step = -1 if msb >= lsb else 1
            return [f"{base}[{b}]" for b in range(msb, lsb + step, step)], idx
        return [base], idx

    while i < n:
        if tokens[i] != "module":
            i += 1
            continue
        i += 1
        mod_name = _clean_v_id(tokens[i])
        i += 1
        raw_header_ports: list[str] = []
        if i < n and tokens[i] == "(":
            i += 1
            while i < n and tokens[i] != ")":
                tok = tokens[i]
                if tok in (",", "input", "output", "inout", "wire"):
                    i += 1
                    continue
                if tok.startswith("["):
                    i += 1
                    continue
                raw_header_ports.append(_clean_v_id(tok))
                i += 1
            if i < n and tokens[i] == ")":
                i += 1
        if i < n and tokens[i] == ";":
            i += 1

        bus_widths: dict[str, tuple[int, int]] = {}
        port_buses: dict[str, tuple[int, int]] = {}
        instances: list[PnlInstance] = []
        assigns: list[tuple[str, str]] = []

        while i < n and tokens[i] != "endmodule":
            kw = tokens[i]
            if kw in ("input", "output", "inout", "wire", "tri", "supply0", "supply1"):
                is_port_decl = kw in ("input", "output", "inout")
                i += 1
                rng: tuple[int, int] | None = None
                if i < n and tokens[i].startswith("["):
                    br = tokens[i][1:-1].replace(" ", "")
                    if ":" in br:
                        a_s, b_s = br.split(":", 1)
                        rng = (int(a_s), int(b_s))
                    i += 1
                while i < n and tokens[i] != ";":
                    if tokens[i] != ",":
                        net_id = _clean_v_id(tokens[i])
                        if rng is not None:
                            bus_widths[net_id] = rng
                            if is_port_decl:
                                port_buses[net_id] = rng
                    i += 1
                i += 1
                continue

            if kw == "assign":
                i += 1
                lhs, i = parse_expr_nets(i, bus_widths)
                if i < n and tokens[i] == "=":
                    i += 1
                rhs, i = parse_expr_nets(i, bus_widths)
                while i < n and tokens[i] != ";":
                    i += 1
                i += 1
                for l_net, r_net in zip(lhs, rhs):
                    assigns.append((l_net, r_net))
                continue

            # Instance statement: `<master> <inst> ( .<port>(<expr>), ... );`
            master = _clean_v_id(tokens[i])
            i += 1
            if i >= n:
                break
            inst_name = _clean_v_id(tokens[i])
            i += 1
            conns: dict[str, list[str]] = {}
            if i < n and tokens[i] == "(":
                i += 1
                while i < n and tokens[i] != ")":
                    if tokens[i] == ",":
                        i += 1
                        continue
                    if tokens[i] == ".":
                        i += 1
                        pname = _clean_v_id(tokens[i])
                        i += 1
                        expr_nets: list[str] = []
                        if i < n and tokens[i] == "(":
                            i += 1
                            expr_nets, i = parse_expr_nets(i, bus_widths)
                            if i < n and tokens[i] == ")":
                                i += 1
                        conns[pname] = expr_nets
                    else:
                        i += 1
                if i < n and tokens[i] == ")":
                    i += 1
            while i < n and tokens[i] != ";":
                i += 1
            i += 1
            instances.append(PnlInstance(master=master, name=inst_name, conns=conns))

        if i < n and tokens[i] == "endmodule":
            i += 1

        expanded_ports: list[str] = []
        for p in raw_header_ports:
            if p in port_buses:
                msb, lsb = port_buses[p]
                step = -1 if msb >= lsb else 1
                for b in range(msb, lsb + step, step):
                    expanded_ports.append(f"{p}[{b}]")
            else:
                expanded_ports.append(p)

        modules[mod_name] = PnlModule(
            name=mod_name,
            ports=expanded_ports,
            instances=instances,
            assigns=assigns,
        )

    if top_module not in modules:
        raise StitchError(
            f"Top module {top_module!r} not found in Verilog (found {sorted(modules)})"
        )
    return _flatten_verilog_modules(modules, top_module)


def _flatten_verilog_modules(modules: dict[str, PnlModule], top_module: str) -> PnlModule:
    """Inline any non-top structural Verilog sub-modules (e.g. `chip_core`) into `top_module`."""
    top = modules[top_module]
    if len(modules) <= 1 or not any(inst.master in modules for inst in top.instances):
        return top

    flat_instances: list[PnlInstance] = []
    flat_assigns: list[tuple[str, str]] = list(top.assigns)

    def expand_mod(mod: PnlModule, prefix: str, net_map: dict[str, str], stack: frozenset[str]) -> None:
        if mod.name in stack:
            raise StitchError(f"Recursive Verilog module instantiation involving {mod.name!r}")

        def map_net(n_tok: str) -> str:
            if n_tok in ("1'b0", "1'h0", "0", "1'b1", "1'h1", "1"):
                return n_tok
            if n_tok in net_map:
                return net_map[n_tok]
            return f"{prefix}.{n_tok}" if prefix else n_tok

        for lhs, rhs in mod.assigns:
            if prefix:
                flat_assigns.append((map_net(lhs), map_net(rhs)))

        for inst in mod.instances:
            inst_full = f"{prefix}.{inst.name}" if prefix else inst.name
            mapped_conns = {
                pname: [map_net(en) for en in expr_nets]
                for pname, expr_nets in inst.conns.items()
            }
            child = modules.get(inst.master)
            if child is not None:
                child_bus = _group_subckt_ports_by_bus(child.ports)
                child_map: dict[str, str] = {}
                for pname, expr_nets in mapped_conns.items():
                    if pname in child.ports and len(expr_nets) == 1:
                        child_map[pname] = expr_nets[0]
                    elif pname in child_bus:
                        bports = child_bus[pname]
                        if len(expr_nets) != len(bports):
                            raise StitchError(
                                f"Verilog submodule port {child.name}.{pname} on {inst_full} "
                                f"expects {len(bports)} bits, got {len(expr_nets)}"
                            )
                        for bp, en in zip(bports, expr_nets):
                            child_map[bp] = en
                expand_mod(child, inst_full, child_map, stack | {mod.name})
            else:
                flat_instances.append(
                    PnlInstance(master=inst.master, name=inst_full, conns=mapped_conns)
                )

    expand_mod(top, "", {p: p for p in top.ports}, frozenset())
    return PnlModule(
        name=top.name,
        ports=list(top.ports),
        instances=flat_instances,
        assigns=flat_assigns,
    )


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _run_klayout_pya_json(script_body: str, rd_vars: dict[str, str], klayout_bin: str | None = None) -> Any:
    """Execute a small `import pya` helper inside `klayout -zz -b -r` when host Python lacks `klayout.db`."""
    kl_exe = klayout_bin or shutil.which("klayout")
    if not kl_exe:
        raise StitchError(
            "Neither Python module 'klayout.db' nor standalone 'klayout' binary is available"
        )
    with tempfile.TemporaryDirectory(prefix="klayout_pya_") as tmp:
        tdir = Path(tmp)
        script_path = tdir / "helper.py"
        out_json = tdir / "out.json"
        script_path.write_text(script_body, encoding="utf-8")
        cmd = [kl_exe, "-zz", "-b", "-r", str(script_path), "-rd", f"out_json={out_json}"]
        for k, v in rd_vars.items():
            cmd.extend(["-rd", f"{k}={v}"])
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0 or not out_json.is_file():
            raise StitchError(
                f"klayout batch helper failed (rc={proc.returncode}): "
                f"{(proc.stderr or proc.stdout).strip()[-400:]}"
            )
        return json.loads(out_json.read_text(encoding="utf-8"))


def read_gds_top_labels(gds_path: Path, top_cell: str, *, klayout_bin: str | None = None) -> list[str]:
    """Read unique top-level conductive pin-label strings on `top_cell` from `gds_path`."""
    try:
        import klayout.db as db
    except ImportError:
        helper = textwrap.dedent(
            """\
            import json
            import pya as db

            layers = [(30, 10), (34, 10), (36, 10), (42, 10), (46, 10), (81, 10)]
            ly = db.Layout()
            ly.read(gds_in)
            top = ly.cell(top_cell)
            if top is None:
                raise RuntimeError(f"Cell {top_cell!r} not found in {gds_in}")
            names = set()
            for ld in layers:
                li = ly.find_layer(*ld)
                if li is not None and li >= 0:
                    for s in top.shapes(li).each():
                        if s.is_text():
                            names.add(s.text.string)
            with open(out_json, "w", encoding="utf-8") as fh:
                json.dump(sorted(names), fh)
            """
        )
        return list(
            _run_klayout_pya_json(
                helper,
                {"gds_in": str(gds_path.resolve()), "top_cell": top_cell},
                klayout_bin=klayout_bin,
            )
        )

    ly = db.Layout()
    ly.read(str(gds_path))
    top = ly.cell(top_cell)
    if top is None:
        raise StitchError(f"Cell {top_cell!r} not found in {gds_path}")
    names: set[str] = set()
    for ld in GDS_LABEL_LAYERS:
        li = ly.find_layer(*ld)
        if li is None or li < 0:
            continue
        for s in top.shapes(li).each():
            if s.is_text():
                names.add(s.text.string)
    return sorted(names)


# ---------------------------------------------------------------------------
# Staged Foundry KLayout `gf180mcu.lvs` Runset Preparation & `.lvsdb` Parser
# ---------------------------------------------------------------------------

_OPEN_PDKS_GEN_CONN_OLD = """\
case METAL_LEVEL
when '3LM'
  connect(metal2_con, topmin1_metal)
  connect(metal3_con, top_metal_cap)
when '4LM'
  connect(metal3_con, topmin1_metal)
  connect(metal4_con, top_metal_cap)
when '5LM'
  connect(metal4_con, topmin1_metal)
  connect(metal5_con, top_metal_cap)
when '6LM'
  connect(metal5_con, topmin1_metal)
  connect(metaltop_con, top_metal_cap)
else"""

_OPEN_PDKS_GEN_CONN_NEW = """\
case METAL_LEVEL
when '3LM'
  connect(metal2_con, topmin1_metal)
  connect(metal3_con, top_metal_cap)
  connect(metal3_con, top_metal_con)
when '4LM'
  connect(metal3_con, topmin1_metal)
  connect(metal4_con, top_metal_cap)
  connect(metal4_con, top_metal_con)
when '5LM'
  connect(metal4_con, topmin1_metal)
  connect(metal5_con, top_metal_cap)
  connect(metal5_con, top_metal_con)
when '6LM'
  connect(metal5_con, topmin1_metal)
  connect(metaltop_con, top_metal_cap)
  connect(metaltop_con, top_metal_con)
else"""

_OPEN_PDKS_GEN_DERIV_OLD = """\
case METAL_LEVEL
when '3LM', '4LM', '5LM', '6LM'
  metal3_con = metal3.not(metal3_res)
  via2_n_cap = via2.not(fusetop)
  via2_cap = via2.and(fusetop)
end
case METAL_LEVEL
when '4LM', '5LM', '6LM'
  metal4_con = metal4.not(metal4_res)
  via3_n_cap = via3.not(fusetop)
  via3_cap = via3.and(fusetop)
end
case METAL_LEVEL
when '5LM', '6LM'
  metal5_con = metal5.not(metal5_res)
  via4_n_cap = via4.not(fusetop)
  via4_cap = via4.and(fusetop)
end
case METAL_LEVEL
when '6LM'
  metaltop_con = metaltop.not(metal6_res)
  via5_n_cap = via5.not(fusetop)
  via5_cap = via5.and(fusetop)
end"""

_OPEN_PDKS_GEN_DERIV_NEW = """\
case METAL_LEVEL
when '3LM', '4LM', '5LM', '6LM'
  metal3_con = metal3.not(metal3_res)
  if (MIM_OPTION == 'A') || (MIM_OPTION == 'B' && METAL_LEVEL == '3LM')
    via2_n_cap = via2.not(fusetop)
    via2_cap = via2.and(fusetop)
  else
    via2_n_cap = via2
    via2_cap = via2 - via2
  end
end
case METAL_LEVEL
when '4LM', '5LM', '6LM'
  metal4_con = metal4.not(metal4_res)
  if MIM_OPTION == 'B' && METAL_LEVEL == '4LM'
    via3_n_cap = via3.not(fusetop)
    via3_cap = via3.and(fusetop)
  else
    via3_n_cap = via3
    via3_cap = via3 - via3
  end
end
case METAL_LEVEL
when '5LM', '6LM'
  metal5_con = metal5.not(metal5_res)
  if MIM_OPTION == 'B' && METAL_LEVEL == '5LM'
    via4_n_cap = via4.not(fusetop)
    via4_cap = via4.and(fusetop)
  else
    via4_n_cap = via4
    via4_cap = via4 - via4
  end
end
case METAL_LEVEL
when '6LM'
  metaltop_con = metaltop.not(metal6_res)
  if MIM_OPTION == 'B' && METAL_LEVEL == '6LM'
    via5_n_cap = via5.not(fusetop)
    via5_cap = via5.and(fusetop)
  else
    via5_n_cap = via5
    via5_cap = via5 - via5
  end
end"""


_OPEN_PDKS_DIODE_DW2PS_RE = re.compile(
    r"^([ \t]*)ptap_extent[ \t]*=[ \t]*ptap\.extents\b[^\n]*",
    re.MULTILINE,
)

_OPEN_PDKS_SUB_CONN_ND2PS_RE = re.compile(
    r"^([ \t]*connect_global\([ \t]*ptap_regular,[ \t]*['\"]SUB['\"][ \t]*\)[^\n]*)",
    re.MULTILINE,
)

_OPEN_PDKS_SUB_CONN_ND2PS_APPEND = """\

# Bare-substrate diode_nd2ps_* outside LVPWELL (204/0) and ISOSUB (23/5)
diode_nd2ps_03v3_bare_sub_p = diode_nd2ps_03v3_terminal_n.not(lvpwell_con).not(isosub)
diode_nd2ps_06v0_bare_sub_p = diode_nd2ps_06v0_terminal_n.not(lvpwell_con).not(isosub)
extract_devices(diode('diode_nd2ps_03v3'), { 'N' => diode_nd2ps_03v3_terminal_n, 'P' => diode_nd2ps_03v3_bare_sub_p })
extract_devices(diode('diode_nd2ps_06v0'), { 'N' => diode_nd2ps_06v0_terminal_n, 'P' => diode_nd2ps_06v0_bare_sub_p })
connect_global(diode_nd2ps_03v3_bare_sub_p, 'SUB')
connect_global(diode_nd2ps_06v0_bare_sub_p, 'SUB')"""


_OPEN_PDKS_THREADS_OLD = """\
when 'deep'
  #=== HIER MODE ===
  deep
  logger.info('deep  mode is enabled.')"""

_OPEN_PDKS_THREADS_NEW = """\
when 'deep'
  #=== HIER MODE ===
  deep
  lvs_thr = [($thr || Etc.nprocessors).to_i, 1].max
  threads(lvs_thr)
  logger.info("deep  mode is enabled (threads=#{lvs_thr}).")"""

_OPEN_PDKS_PRE_ALIGN_OLD = """\
#=== FLATTEN CELLS ===
align"""

_OPEN_PDKS_PRE_ALIGN_NEW = """\
#=== MACRO ABSTRACT SUBCELL PIN PROMOTION & BLANKING ===
require 'json'
abs_cfg_path = ($abstract_cells_json && !$abstract_cells_json.to_s.empty?) ? $abstract_cells_json.to_s : File.join(File.dirname(__FILE__), 'abstract_cells.json')
if File.exist?(abs_cfg_path)
  abs_by_parent = JSON.parse(File.read(abs_cfg_path))
  unless abs_by_parent.empty?
    logger.info("Applying pin-preserving abstract subcell blanking from #{abs_cfg_path}")
    abs_by_parent.each do |parent_name, abs_map|
      parent_ckt = netlist.circuit_by_name(parent_name) || netlist.circuit_by_name(parent_name.upcase)
      next unless parent_ckt
      parent_ckt.dont_purge = true
      sch_parent = schematic.circuit_by_name(parent_name) || schematic.circuit_by_name(parent_name.upcase)
      sch_parent.dont_purge = true if sch_parent
      abs_map.each do |abs_name, expected_ports|
        ckt = netlist.circuit_by_name(abs_name) || netlist.circuit_by_name(abs_name.upcase)
        next unless ckt
        label_to_net = {}
        ckt.each_net do |net|
          n_str = net.name.to_s
          unless n_str.empty?
            n_str.split(',').each { |part| label_to_net[part] = net }
          end
        end
        existing_net_to_pins = Hash.new { |h, k| h[k] = [] }
        orig_pins = []
        ckt.each_pin { |pin| orig_pins << pin }
        orig_pins.each do |pin|
          pnet = ckt.net_for_pin(pin.id)
          existing_net_to_pins[pnet.expanded_name] << pin if pnet
        end
        cluster_parent_nets = {}
        parent_ckt.each_subcircuit do |subc|
          if subc.circuit_ref.name.downcase == abs_name.downcase
            existing_net_to_pins.each do |nkey, pins|
              cluster_parent_nets[[subc.id, nkey]] = subc.net_for_pin(pins[0].id)
            end
          end
        end
        expected_ports.each do |port|
          net = label_to_net[port]
          next unless net
          nkey = net.expanded_name
          avail = existing_net_to_pins[nkey]
          if avail && !avail.empty?
            existing_pin = avail.shift
            ckt.rename_pin(existing_pin.id, port)
          else
            new_pin = ckt.create_pin(port)
            parent_ckt.each_subcircuit do |subc|
              if subc.circuit_ref.name.downcase == abs_name.downcase
                p_net = cluster_parent_nets[[subc.id, nkey]]
                unless p_net
                  p_net = parent_ckt.create_net('')
                  cluster_parent_nets[[subc.id, nkey]] = p_net
                end
                subc.connect_pin(new_pin.id, p_net)
              end
            end
            ckt.connect_pin(new_pin.id, net)
          end
        end
        netlist.blank_circuit(ckt.name)
        sch_ckt = schematic.circuit_by_name(abs_name) || schematic.circuit_by_name(abs_name.upcase)
        schematic.blank_circuit(sch_ckt.name) if sch_ckt
      end
    end
  end
end

#=== PRE-ALIGN PURGE OF 0-DEVICE FILLERS ===
# Purge floating 0-device filler subcircuits in O(N) before `align` (including default
# `SIMPLIFY == true` runs where `PURGE`/`TOP_LVL_PINS` are false!) so `align` does not
# flatten 40k..80k+ empty filler instances one by one into `chip_top`.
netlist.make_top_level_pins if TOP_LVL_PINS || SIMPLIFY
schematic.make_top_level_pins if TOP_LVL_PINS || SIMPLIFY
netlist.purge if PURGE || SIMPLIFY
schematic.purge if PURGE || SIMPLIFY

#=== PROMOTE UNROUTED LABELED STDCELL PINS (OPENROAD CTS DUMMY LOADS) ===
# When every unflattened GDS instance of a PDK stdcell (e.g. clkinv_4, inv_3) is an OpenROAD CTS
# dummy capacitive load whose output pin (ZN) is left unrouted in parent cells, LayoutToNetlist
# keeps ZN as an internal labeled net without a Pin. Promote that labeled net to a Pin before align.
netlist.each_circuit do |c1|
  next unless c1.name.downcase.start_with?('gf180mcu_fd_sc_')
  c2 = schematic.circuit_by_name(c1.name) || schematic.circuit_by_name(c1.name.upcase)
  next unless c2 && c1.pin_count < c2.pin_count
  net_by_label = {}
  c1.each_net do |n|
    n_str = n.name.to_s
    n_str.split(',').each { |part| net_by_label[part.upcase] = n } unless n_str.empty?
  end
  pinned_nets = {}
  c1.each_pin do |p|
    pn = c1.net_for_pin(p.id)
    pinned_nets[pn.expanded_name] = true if pn
  end
  c2.each_pin do |p2|
    n2 = c2.net_for_pin(p2.id)
    pname = p2.name.to_s.empty? ? (n2 ? n2.name.to_s : '') : p2.name.to_s
    next if pname.empty?
    tnet = net_by_label[pname.upcase]
    next unless tnet && !pinned_nets[tnet.expanded_name]
    new_pin = c1.create_pin(pname)
    c1.connect_pin(new_pin.id, tnet)
    pinned_nets[tnet.expanded_name] = true
    netlist.each_circuit do |parent_ckt|
      parent_ckt.each_subcircuit do |subc|
        if subc.circuit_ref.name == c1.name
          subc.connect_pin(new_pin.id, parent_ckt.create_net(''))
        end
      end
    end
    logger.info("Promoted unrouted stdcell pin #{c1.name}.#{pname}")
  end
end

#=== FLATTEN CELLS ===
align

#=== PER-CIRCUIT LOCAL FLATTEN ALIGNMENT ===
# When a macro GDS (e.g. efuse_otp_ctrl, antifuse_digital_top) flattens PDK stdcells locally
# while top-level chip_top keeps those same PDK stdcells hierarchical, global `align` retains
# the stdcell subcircuits globally. Flatten only the locally-flattened subcircuit calls inside
# those specific schematic circuits before `simplify`/`combine_devices`.
netlist.each_circuit do |c1|
  c2 = schematic.circuit_by_name(c1.name) || schematic.circuit_by_name(c1.name.upcase)
  next unless c2
  c1_children = {}
  c1.each_subcircuit { |s| c1_children[s.circuit_ref.name.downcase] = true }
  loop do
    to_flat = []
    c2.each_subcircuit do |s|
      to_flat << s unless c1_children[s.circuit_ref.name.downcase]
    end
    break if to_flat.empty?
    logger.info("Local flatten alignment: flattening #{to_flat.size} subcircuit call(s) in #{c2.name}")
    to_flat.each { |s| c2.flatten_subcircuit(s) }
  end
end"""

_OPEN_PDKS_DOUBLE_COMPARE_OLD = """\
compare

exec_end_time = Time.now
run_time = exec_end_time - exec_start_time
logger.info(format('LVS Total Run time %f seconds', run_time))

if !compare"""

_OPEN_PDKS_DOUBLE_COMPARE_NEW = """\
lvs_matched = compare

exec_end_time = Time.now
run_time = exec_end_time - exec_start_time
logger.info(format('LVS Total Run time %f seconds', run_time))

if !lvs_matched"""


def _strip_dummy_fill_with_db_module(
    db: Any,
    gds_in: Path,
    gds_out: Path,
    *,
    top_cell: str = TOP_MODULE_DEFAULT,
    threads: int = 8,
    abstract_cells_by_parent: dict[str, dict[str, list[str]]] | None = None,
) -> dict[str, Any]:
    ly = db.Layout()
    ly.read(str(gds_in))
    top = ly.cell(top_cell)
    if top is None:
        raise StitchError(f"Top cell {top_cell!r} not found in {gds_in}")

    dss = db.DeepShapeStore()
    dss.threads = max(1, int(threads))

    layer_checks: list[dict[str, Any]] = []
    for dummy_ld, drawn_ld in CMP_DUMMY_TO_DRAWN_LAYERS:
        dummy_li = ly.find_layer(*dummy_ld)
        if dummy_li is None or dummy_li < 0:
            continue
        dummy_shape_defs = sum(c.shapes(dummy_li).size() for c in ly.each_cell())
        if dummy_shape_defs == 0:
            continue
        drawn_li = ly.find_layer(*drawn_ld)
        overlap_count = 0
        if drawn_li is not None and drawn_li >= 0:
            r_dummy = db.Region(top.begin_shapes_rec(dummy_li), dss)
            r_drawn = db.Region(top.begin_shapes_rec(drawn_li), dss)
            inter = r_dummy & r_drawn
            if not inter.is_empty():
                overlap_count = int(inter.count())
                raise StitchError(
                    f"CMP dummy fill {dummy_ld[0]}/{dummy_ld[1]} overlaps drawn "
                    f"{drawn_ld[0]}/{drawn_ld[1]} ({overlap_count} polygon(s)) in {gds_in}"
                )
        layer_checks.append(
            {
                "dummy_layer": f"{dummy_ld[0]}/{dummy_ld[1]}",
                "drawn_layer": f"{drawn_ld[0]}/{drawn_ld[1]}",
                "dummy_cell_shape_defs": dummy_shape_defs,
                "overlap_polygons": overlap_count,
            }
        )
        ly.clear_layer(dummy_li)

    removed_cells: list[str] = []
    for cname in [c.name for c in ly.each_cell()]:
        if cname.startswith(CMP_DUMMY_CONTAINER_PREFIXES) or cname.endswith(("__density_fill", "_fill")):
            cobj = ly.cell(cname)
            if cobj is not None:
                has_any_non_empty = any(
                    cobj.shapes(li).size() > 0 for li in ly.layer_indices()
                )
                if not has_any_non_empty:
                    ly.delete_cell_rec(cobj.cell_index())
                    removed_cells.append(cname)

    abstracted_cells_list: list[str] = []
    if abstract_cells_by_parent:
        abs_indices: list[int] = []
        all_abs_tree: set[int] = set()
        for parent_macro, abs_map in sorted(abstract_cells_by_parent.items()):
            if ly.cell(parent_macro) is None:
                continue
            for abs_name in sorted(abs_map):
                cobj = ly.cell(abs_name)
                if cobj is None:
                    raise StitchError(
                        f"Abstract subcell {abs_name!r} (parent {parent_macro!r}) missing in {gds_in}"
                    )
                abs_indices.append(cobj.cell_index())
                all_abs_tree.add(cobj.cell_index())
                for cidx in cobj.called_cells():
                    all_abs_tree.add(cidx)
                abstracted_cells_list.append(abs_name)
        if all_abs_tree:
            for li in ly.layer_indices():
                info = ly.get_info(li)
                if (info.layer, info.datatype) not in ABSTRACT_CELL_KEEP_LAYERS:
                    for cidx in all_abs_tree:
                        ly.cell(cidx).shapes(li).clear()
            for idx in abs_indices:
                ly.cell(idx).flatten(True)

    gds_out.parent.mkdir(parents=True, exist_ok=True)
    ly.write(str(gds_out))
    return {
        "input_gds": str(gds_in),
        "input_sha256": _sha256_file(gds_in),
        "input_bytes": gds_in.stat().st_size,
        "output_gds": str(gds_out),
        "output_sha256": _sha256_file(gds_out),
        "output_bytes": gds_out.stat().st_size,
        "top_cell": top_cell,
        "dummy_to_drawn_overlap_clean": True,
        "layer_checks": layer_checks,
        "removed_dummy_cells": sorted(removed_cells),
        "abstracted_macro_subcells": abstracted_cells_list,
    }


def strip_verified_dummy_fill_for_lvs(
    gds_in: Path,
    gds_out: Path,
    *,
    top_cell: str = TOP_MODULE_DEFAULT,
    threads: int = 8,
    abstract_cells_by_parent: dict[str, dict[str, list[str]]] | None = None,
    klayout_bin: str | None = None,
) -> dict[str, Any]:
    """Verify `0` overlap between `(L, 4)` CMP fill and `(L, 0)` drawn layers, then write active-only GDS."""
    if not gds_in.is_file():
        raise StitchError(f"GDS input not found: {gds_in}")
    abs_json_str = json.dumps(abstract_cells_by_parent or {})
    try:
        import klayout.db as db
    except ImportError:
        helper = textwrap.dedent(
            f"""\
            import json, sys
            from pathlib import Path
            sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
            import pya as db
            import stitch_whole_die_spice as swds

            res = swds._strip_dummy_fill_with_db_module(
                db,
                Path(gds_in_arg),
                Path(gds_out_arg),
                top_cell=top_cell_arg,
                threads=int(threads_arg),
                abstract_cells_by_parent=json.loads(abs_cells_arg),
            )
            with open(out_json, "w", encoding="utf-8") as fh:
                json.dump(res, fh)
            """
        )
        return dict(
            _run_klayout_pya_json(
                helper,
                {
                    "gds_in_arg": str(gds_in.resolve()),
                    "gds_out_arg": str(gds_out.resolve()),
                    "top_cell_arg": top_cell,
                    "threads_arg": str(threads),
                    "abs_cells_arg": abs_json_str,
                },
                klayout_bin=klayout_bin,
            )
        )
    return _strip_dummy_fill_with_db_module(
        db,
        gds_in,
        gds_out,
        top_cell=top_cell,
        threads=threads,
        abstract_cells_by_parent=abstract_cells_by_parent,
    )


def prepare_klayout_lvs_runset(
    pdk_variant_dir: Path,
    dest_dir: Path,
    *,
    apply_open_pdks_fixes: bool = True,
    abstract_cells_by_parent: dict[str, dict[str, list[str]]] | None = None,
) -> dict[str, Any]:
    """Stage `gf180mcuD/libs.tech/klayout/tech/lvs` to `dest_dir` with sha256-audited BEOL fixes.

    Fixes two verified upstream `open_pdks` (`90e033b`) KLayout LVS rule-deck bugs:
      1. `general_connections.lvs`: `top_metal_con` (`tm11k` terminal layer) was connected only to
         isolated `top_via`, never to `metal5_con` (leaving all `tm11k` resistors floating).
      2. `general_derivations.lvs`: `via2_n_cap` and `via3_n_cap` unconditionally subtracted
         `fusetop` (`75/0`) even under `MIM_OPTION == 'B'` (`5LM`, where `FuseTop` sits between
         `Metal4` and `Metal5`), severing legal `Via2`/`Via3` routing underneath MIM-B plates.
    """
    src_lvs = pdk_variant_dir / "libs.tech" / "klayout" / "tech" / "lvs"
    if not (src_lvs / "gf180mcu.lvs").is_file():
        raise StitchError(f"GF180MCU KLayout LVS directory not found at {src_lvs}")

    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src_lvs, dest_dir)

    sources_file = pdk_variant_dir / "SOURCES"
    pdk_sources = (
        sources_file.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        if sources_file.is_file()
        else []
    )

    patches_applied: list[dict[str, Any]] = []
    if apply_open_pdks_fixes:
        gc_path = dest_dir / "rule_decks" / "general_connections.lvs"
        if gc_path.is_file():
            gc_orig = gc_path.read_bytes()
            gc_text = gc_orig.decode("utf-8")
            if _OPEN_PDKS_GEN_CONN_OLD in gc_text:
                gc_patched = gc_text.replace(_OPEN_PDKS_GEN_CONN_OLD, _OPEN_PDKS_GEN_CONN_NEW, 1).encode("utf-8")
                gc_path.write_bytes(gc_patched)
                patches_applied.append(
                    {
                        "file": "rule_decks/general_connections.lvs",
                        "fix": "connect_top_metal_con_to_metal_con",
                        "reason": "Connect top_metal_con (tm11k terminal) to metal5_con in open_pdks gf180mcu.lvs",
                        "source_sha256": _sha256_bytes(gc_orig),
                        "patched_sha256": _sha256_bytes(gc_patched),
                    }
                )

        gd_path = dest_dir / "rule_decks" / "general_derivations.lvs"
        if gd_path.is_file():
            gd_orig = gd_path.read_bytes()
            gd_text = gd_orig.decode("utf-8")
            if _OPEN_PDKS_GEN_DERIV_OLD in gd_text:
                gd_patched = gd_text.replace(_OPEN_PDKS_GEN_DERIV_OLD, _OPEN_PDKS_GEN_DERIV_NEW, 1).encode("utf-8")
                gd_path.write_bytes(gd_patched)
                patches_applied.append(
                    {
                        "file": "rule_decks/general_derivations.lvs",
                        "fix": "scope_fusetop_via_cutout_to_mim_contact_via_only",
                        "reason": "Preserve legal Via2/Via3 routing under MIM-B (Metal4/FuseTop) capacitor plates",
                        "source_sha256": _sha256_bytes(gd_orig),
                        "patched_sha256": _sha256_bytes(gd_patched),
                    }
                )

        dw2ps_patched_total = 0
        for dd_rel in ("rule_decks/diode_derivations.lvs", "rule_decks/diode_extraction.lvs"):
            dd_path = dest_dir / dd_rel
            if not dd_path.is_file():
                continue
            dd_orig = dd_path.read_bytes()
            dd_text = dd_orig.decode("utf-8")
            dd_new_text, dd_n = _OPEN_PDKS_DIODE_DW2PS_RE.subn(
                r"\1ptap_extent = ptap.and(well_diode_mk.sized(10.um)).extents",
                dd_text,
                count=1,
            )
            if dd_n:
                dw2ps_patched_total += dd_n
                dd_patched = dd_new_text.encode("utf-8")
                dd_path.write_bytes(dd_patched)
                patches_applied.append(
                    {
                        "file": dd_rel,
                        "fix": "scope_diode_dw2ps_ptap_extent_to_well_diode_mk_halo",
                        "reason": "Prevent chip/IO-ring outer ptap.extents from merging diode_dw2ps_* into neighboring pads' lvpwell/poly2",
                        "source_sha256": _sha256_bytes(dd_orig),
                        "patched_sha256": _sha256_bytes(dd_patched),
                    }
                )
        if dw2ps_patched_total != 1:
            raise StitchError(
                f"Expected ptap_extent = ptap.extents once across diode_derivations.lvs / diode_extraction.lvs in {dest_dir}, matched {dw2ps_patched_total}"
            )

        sc_path = dest_dir / "rule_decks" / "substrate_connections.lvs"
        if sc_path.is_file():
            sc_orig = sc_path.read_bytes()
            sc_text = sc_orig.decode("utf-8")
            sc_new_text, sc_n = _OPEN_PDKS_SUB_CONN_ND2PS_RE.subn(
                r"\1" + _OPEN_PDKS_SUB_CONN_ND2PS_APPEND,
                sc_text,
                count=1,
            )
            if sc_n != 1:
                raise StitchError(
                    f"Expected connect_global(ptap_regular, 'SUB') in {sc_path}, matched {sc_n}"
                )
            sc_patched = sc_new_text.encode("utf-8")
            sc_path.write_bytes(sc_patched)
            patches_applied.append(
                {
                    "file": "rule_decks/substrate_connections.lvs",
                    "fix": "extract_and_connect_bare_substrate_diode_nd2ps_outside_lvpwell_and_isosub",
                    "reason": "Atomically derive, extract, and connect bare-substrate core diode_nd2ps_* outside LVPWELL (204/0) and ISOSUB (23/5)",
                    "source_sha256": _sha256_bytes(sc_orig),
                    "patched_sha256": _sha256_bytes(sc_patched),
                }
            )

        main_lvs_path = dest_dir / "gf180mcu.lvs"
        if main_lvs_path.is_file():
            ml_orig = main_lvs_path.read_bytes()
            ml_text = ml_orig.decode("utf-8")
            ml_changed = False
            if _OPEN_PDKS_THREADS_OLD in ml_text:
                ml_text = ml_text.replace(_OPEN_PDKS_THREADS_OLD, _OPEN_PDKS_THREADS_NEW, 1)
                ml_changed = True
                patches_applied.append(
                    {
                        "file": "gf180mcu.lvs",
                        "fix": "enable_multithreaded_deep_extraction",
                        "reason": "Wire -rd thr=N into KLayout threads(N) (open_pdks run_lvs.py passes $thr, gf180mcu.lvs ignored it)",
                        "source_sha256": _sha256_bytes(ml_orig),
                        "patched_sha256": _sha256_bytes(ml_text.encode("utf-8")),
                    }
                )
            if _OPEN_PDKS_PRE_ALIGN_OLD in ml_text:
                ml_text = ml_text.replace(_OPEN_PDKS_PRE_ALIGN_OLD, _OPEN_PDKS_PRE_ALIGN_NEW, 1)
                ml_changed = True
                patches_applied.append(
                    {
                        "file": "gf180mcu.lvs",
                        "fix": "pre_align_purge_floating_fillers_and_abstract_subcells",
                        "reason": "Blank pin-only macro abstract subcells and purge 0-device fillers in O(N) before align (including default SIMPLIFY=true runs)",
                        "source_sha256": _sha256_bytes(ml_orig),
                        "patched_sha256": _sha256_bytes(ml_text.encode("utf-8")),
                    }
                )
            if _OPEN_PDKS_DOUBLE_COMPARE_OLD in ml_text:
                ml_text = ml_text.replace(_OPEN_PDKS_DOUBLE_COMPARE_OLD, _OPEN_PDKS_DOUBLE_COMPARE_NEW, 1)
                ml_changed = True
                patches_applied.append(
                    {
                        "file": "gf180mcu.lvs",
                        "fix": "deduplicate_double_compare_call",
                        "reason": "Store boolean result of compare instead of running NetlistComparer twice",
                        "source_sha256": _sha256_bytes(ml_orig),
                        "patched_sha256": _sha256_bytes(ml_text.encode("utf-8")),
                    }
                )
            if ml_changed:
                main_lvs_path.write_bytes(ml_text.encode("utf-8"))

    abs_json_path = dest_dir / "abstract_cells.json"
    abs_payload = abstract_cells_by_parent or {}
    abs_json_path.write_text(json.dumps(abs_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    return {
        "source_lvs_dir": str(src_lvs),
        "staged_lvs_deck": str((dest_dir / "gf180mcu.lvs").resolve()),
        "abstract_cells_json": str(abs_json_path.resolve()),
        "abstract_macro_count": len(abs_payload),
        "gf180mcu_lvs_sha256": _sha256_file(dest_dir / "gf180mcu.lvs"),
        "pdk_sources": pdk_sources,
        "apply_open_pdks_fixes": apply_open_pdks_fixes,
        "patches_applied": patches_applied,
    }


def _summarize_lvsdb_with_db_module(db: Any, lvsdb_path: Path, max_items_per_circuit: int = 30) -> dict[str, Any]:
    lvs = db.LayoutVsSchematic()
    lvs.read(str(lvsdb_path))
    xref = lvs.xref()
    if xref is None:
        raise StitchError(f"LVS database {lvsdb_path} contains no cross-reference data")

    def count_tree_devices(cir: Any) -> dict[str, int]:
        memo: dict[str, dict[str, int]] = {}

        def rec(c: Any) -> dict[str, int]:
            if c.name in memo:
                return memo[c.name]
            totals: dict[str, int] = {}
            for d in c.each_device():
                k = d.device_class().name.lower()
                totals[k] = totals.get(k, 0) + 1
            for sub in c.each_subcircuit():
                child_counts = rec(sub.circuit_ref())
                for k, v in child_counts.items():
                    totals[k] = totals.get(k, 0) + v
            memo[c.name] = totals
            return totals

        return dict(sorted(rec(cir).items()))

    def describe_device(dev: Any) -> dict[str, Any] | None:
        if dev is None:
            return None
        dc = dev.device_class()
        params = {
            pd.name: round(float(dev.parameter(pd.name)), 6)
            for pd in dc.parameter_definitions()
        }
        terms = {
            td.name: (
                dev.net_for_terminal(td.name).expanded_name()
                if dev.net_for_terminal(td.name) is not None
                else None
            )
            for td in dc.terminal_definitions()
        }
        return {"model": dc.name, "params": params, "terminals": terms}

    circuit_summaries: list[dict[str, Any]] = []
    mismatched_circuits: list[dict[str, Any]] = []
    matched_count = 0
    warning_count = 0
    failed_count = 0
    top_ext_tree: dict[str, int] = {}
    top_ref_tree: dict[str, int] = {}

    for cp in xref.each_circuit_pair():
        c1 = cp.first()
        c2 = cp.second()
        st = str(cp.status())
        c1_name = c1.name if c1 is not None else None
        c2_name = c2.name if c2 is not None else None
        if st == "Match":
            matched_count += 1
        elif st == "MatchWithWarning":
            warning_count += 1
        else:
            failed_count += 1

        if c1 is not None and c1.name.lower() == "chip_top":
            top_ext_tree = count_tree_devices(c1)
        if c2 is not None and c2.name.lower() == "chip_top":
            top_ref_tree = count_tree_devices(c2)

        ext_local: dict[str, int] = {}
        if c1 is not None:
            for d in c1.each_device():
                k = d.device_class().name.lower()
                ext_local[k] = ext_local.get(k, 0) + 1
        ref_local: dict[str, int] = {}
        if c2 is not None:
            for d in c2.each_device():
                k = d.device_class().name.lower()
                ref_local[k] = ref_local.get(k, 0) + 1

        entry: dict[str, Any] = {
            "layout_circuit": c1_name,
            "schematic_circuit": c2_name,
            "status": st,
            "local_layout_devices": dict(sorted(ext_local.items())),
            "local_schematic_devices": dict(sorted(ref_local.items())),
        }
        circuit_summaries.append(entry)

        if st != "Match":
            bad_devs: list[dict[str, Any]] = []
            bad_dev_total = 0
            if c1 is not None and c2 is not None:
                for dp in xref.each_device_pair(cp):
                    dst = str(dp.status())
                    if dst != "Match":
                        bad_dev_total += 1
                        if len(bad_devs) < max_items_per_circuit:
                            bad_devs.append(
                                {
                                    "status": dst,
                                    "layout": describe_device(dp.first()),
                                    "schematic": describe_device(dp.second()),
                                }
                            )
            bad_nets: list[dict[str, Any]] = []
            bad_net_total = 0
            if c1 is not None and c2 is not None:
                for np in xref.each_net_pair(cp):
                    nst = str(np.status())
                    if nst != "Match":
                        bad_net_total += 1
                        if len(bad_nets) < max_items_per_circuit:
                            bad_nets.append(
                                {
                                    "status": nst,
                                    "layout_net": np.first().expanded_name() if np.first() is not None else None,
                                    "schematic_net": np.second().expanded_name() if np.second() is not None else None,
                                }
                            )
            bad_pins: list[dict[str, Any]] = []
            bad_pin_total = 0
            if c1 is not None and c2 is not None:
                for pp in xref.each_pin_pair(cp):
                    pst = str(pp.status())
                    if pst != "Match":
                        bad_pin_total += 1
                        if len(bad_pins) < max_items_per_circuit:
                            bad_pins.append(
                                {
                                    "status": pst,
                                    "layout_pin": pp.first().expanded_name() if pp.first() is not None else None,
                                    "schematic_pin": pp.second().expanded_name() if pp.second() is not None else None,
                                }
                            )
            mismatched_circuits.append(
                {
                    **entry,
                    "mismatched_device_pair_count": bad_dev_total,
                    "mismatched_device_pairs": bad_devs,
                    "mismatched_net_pair_count": bad_net_total,
                    "mismatched_net_pairs": bad_nets,
                    "mismatched_pin_pair_count": bad_pin_total,
                    "mismatched_pin_pairs": bad_pins,
                }
            )

    # If top cell wasn't named chip_top, capture first top-level circuit pair tree counts
    if not top_ext_tree and lvs.netlist() is not None:
        for tc in lvs.netlist().each_circuit_top_down():
            top_ext_tree = count_tree_devices(tc)
            break
    ref_nl = lvs.reference() if callable(lvs.reference) else lvs.reference
    if not top_ref_tree and ref_nl is not None:
        for tc in ref_nl.each_circuit_top_down():
            top_ref_tree = count_tree_devices(tc)
            break

    total_pairs = len(circuit_summaries)
    if total_pairs > 0 and failed_count == 0 and warning_count == 0:
        overall_status = "Match"
    elif total_pairs > 0 and failed_count == 0 and warning_count > 0:
        overall_status = "MatchWithWarning"
    else:
        overall_status = "NoMatch"

    return {
        "lvsdb_path": str(lvsdb_path),
        "lvsdb_sha256": _sha256_file(lvsdb_path),
        "overall_xref_status": overall_status,
        "matched": bool(total_pairs > 0 and failed_count == 0 and warning_count == 0),
        "circuit_pair_counts": {
            "total": len(circuit_summaries),
            "matched": matched_count,
            "match_with_warning": warning_count,
            "non_matching": failed_count,
        },
        "top_tree_device_counts": {
            "layout": top_ext_tree,
            "schematic": top_ref_tree,
            "layout_total": sum(top_ext_tree.values()),
            "schematic_total": sum(top_ref_tree.values()),
        },
        "non_matching_circuits": mismatched_circuits,
    }


def summarize_klayout_lvsdb(
    lvsdb_path: Path,
    *,
    max_items_per_circuit: int = 30,
    klayout_bin: str | None = None,
) -> dict[str, Any]:
    """Parse a KLayout `.lvsdb` report into a structured diagnostic dictionary."""
    if not lvsdb_path.is_file():
        raise StitchError(f"LVS database not found: {lvsdb_path}")
    try:
        import klayout.db as db
    except ImportError:
        helper = textwrap.dedent(
            f"""\
            import json, sys
            from pathlib import Path
            sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
            import pya as db
            import stitch_whole_die_spice as swds

            res = swds._summarize_lvsdb_with_db_module(
                db,
                Path(lvsdb_in),
                max_items_per_circuit=int(max_items),
            )
            with open(out_json, "w", encoding="utf-8") as fh:
                json.dump(res, fh)
            """
        )
        return dict(
            _run_klayout_pya_json(
                helper,
                {
                    "lvsdb_in": str(lvsdb_path.resolve()),
                    "max_items": str(max_items_per_circuit),
                },
                klayout_bin=klayout_bin,
            )
        )
    return _summarize_lvsdb_with_db_module(db, lvsdb_path, max_items_per_circuit=max_items_per_circuit)


def _make_gf180_spice_reader(db: Any) -> tuple[Any, Any]:
    """Create a KLayout `NetlistSpiceReader` matching `gf180mcu.lvs` `SubcircuitModelsReader` (`R`/`C` W/L cards)."""

    class _Gf180SpiceDelegate(db.NetlistSpiceReaderDelegate):  # type: ignore[misc]
        def parse_element(self, s: str, element: str) -> Any:
            try:
                return super().parse_element(s, element)
            except Exception:
                if element == "C":
                    return super().parse_element(f"{s} C=2e-16", element)
                if element == "R":
                    return super().parse_element(f"{s} R=0", element)
                raise

        def element(
            self,
            circuit: Any,
            ele: str,
            name: str,
            model: str,
            value: float,
            nets: list[Any],
            params: dict[str, Any],
        ) -> bool:
            if ele == "C":
                cls = circuit.netlist().device_class_by_name(model)
                if cls is None:
                    cls = db.DeviceClassCapacitor()
                    cls.name = model
                    cls.enable_parameter("C", False)
                    cls.enable_parameter("A", True)
                    cls.enable_parameter("P", True)
                    circuit.netlist().add(cls)
                dev = circuit.create_device(cls, name)
                dev.connect_terminal("A", nets[0])
                dev.connect_terminal("B", nets[1])
                w = float(params.get("W", 0.0))
                l = float(params.get("L", 0.0))
                m = float(params.get("M", 1.0))
                dev.set_parameter("A", (w * l * m) * 1e12)
                dev.set_parameter("P", (w + l) * m * 2e6)
                dev.set_parameter("C", float(params.get("C", 0.0)))
                return True
            if ele == "R":
                cls = circuit.netlist().device_class_by_name(model)
                if len(nets) == 3:
                    if cls is None:
                        cls = db.DeviceClassResistorWithBulk()
                        cls.name = model
                        cls.enable_parameter("R", False)
                        cls.enable_parameter("W", True)
                        cls.enable_parameter("L", True)
                        circuit.netlist().add(cls)
                    dev = circuit.create_device(cls, name)
                    for t, n in zip(("A", "B", "W"), nets):
                        dev.connect_terminal(t, n)
                else:
                    if cls is None:
                        cls = db.DeviceClassResistor()
                        cls.name = model
                        cls.enable_parameter("R", False)
                        cls.enable_parameter("W", True)
                        cls.enable_parameter("L", True)
                        circuit.netlist().add(cls)
                    dev = circuit.create_device(cls, name)
                    for t, n in zip(("A", "B"), nets):
                        dev.connect_terminal(t, n)
                w = float(params.get("W", 0.0))
                l = float(params.get("L", 0.0))
                par = float(params.get("PAR", 1.0))
                s = float(params.get("S", 1.0))
                r = float(params.get("R", 0.0))
                dev.set_parameter("W", (w * par) * 1e6)
                dev.set_parameter("L", (l * s) * 1e6)
                dev.set_parameter("R", (r * s / par) if par else 0.0)
                return True
            return bool(super().element(circuit, ele, name, model, value, nets, params))

    delegate = _Gf180SpiceDelegate()
    return db.NetlistSpiceReader(delegate), delegate


def _verify_open_control_with_db_module(
    db: Any,
    pos_lvsdb_path: Path,
    open_spice_path: Path,
    *,
    top_cell: str = TOP_MODULE_DEFAULT,
    break_pin: str = "",
) -> dict[str, Any]:
    """Verify open-pin negative control against already-extracted netlist inside `pos_lvsdb_path` (<1 s)."""
    lvs = db.LayoutVsSchematic()
    lvs.read(str(pos_lvsdb_path))
    ext_nl = lvs.netlist()
    ref_nl = lvs.reference() if callable(lvs.reference) else lvs.reference
    if ext_nl is None or ref_nl is None:
        raise StitchError(f"LVSDB {pos_lvsdb_path} is missing layout or reference netlist")

    open_nl = db.Netlist()
    reader, _delegate_keepalive = _make_gf180_spice_reader(db)
    open_nl.read(str(open_spice_path), reader)

    ext_by_lower = {c.name.lower(): c for c in ext_nl.each_circuit()}
    open_by_lower = {c.name.lower(): c for c in open_nl.each_circuit()}
    for lc, c in ext_by_lower.items():
        if c.dont_purge:
            oc = open_by_lower.get(lc)
            if oc is not None:
                if sum(1 for _ in c.each_device()) == 0 and sum(1 for _ in c.each_subcircuit()) == 0:
                    open_nl.blank_circuit(oc.name)
                else:
                    oc.dont_purge = True

    for c2 in list(open_nl.each_circuit()):
        if c2.name.lower() not in ext_by_lower:
            open_nl.flatten_circuit(c2)
    open_by_lower = {c.name.lower(): c for c in open_nl.each_circuit()}
    for lc, c1 in ext_by_lower.items():
        c2 = open_by_lower.get(lc)
        if c2 is None:
            continue
        c1_children = {s.circuit_ref().name.lower() for s in c1.each_subcircuit()}
        while True:
            to_flat = [s for s in c2.each_subcircuit() if s.circuit_ref().name.lower() not in c1_children]
            if not to_flat:
                break
            for s in to_flat:
                c2.flatten_subcircuit(s)

    open_nl.make_top_level_pins()
    open_nl.simplify()
    open_nl.combine_devices()
    open_nl.purge_nets()
    open_nl.purge()

    bjt_ignore_ae = {m.lower() for m in BJT_3TERM_MODELS | BJT_4TERM_MODELS}
    for nl in (ext_nl, open_nl):
        nl.case_sensitive = False
        for dc in nl.each_device_class():
            nm = dc.name.lower()
            if nm in bjt_ignore_ae:
                dc.enable_parameter("AE", False)
            elif nm == "efuse":
                dc.enable_parameter("R", False)
    ext_dc_by_lower = {dc.name.lower(): dc for dc in ext_nl.each_device_class()}
    for dc in open_nl.each_device_class():
        edc = ext_dc_by_lower.get(dc.name.lower())
        if edc is not None:
            for p in edc.parameter_definitions():
                dc.enable_parameter(p.name, p.is_primary)

    ext_top = next((c for c in ext_nl.each_circuit() if c.name.lower() == top_cell.lower()), None)
    ref_top = next((c for c in ref_nl.each_circuit() if c.name.lower() == top_cell.lower()), None)
    open_top = next((c for c in open_nl.each_circuit() if c.name.lower() == top_cell.lower()), None)
    if ext_top is None or ref_top is None or open_top is None:
        raise StitchError(f"Top circuit {top_cell!r} missing in negative-control netlists")

    ext_top_nets = sum(1 for _ in ext_top.each_net())
    ref_top_nets = sum(1 for _ in ref_top.each_net())
    open_top_nets = sum(1 for _ in open_top.each_net())
    fault_nets = [
        n.expanded_name()
        for n in open_top.each_net()
        if "__OPEN_" in (n.expanded_name() or "")
    ]

    xref = db.NetlistCrossReference()
    comparer = db.NetlistComparer()
    comparer.max_resistance = 1e7
    comparer.min_capacitance = 1e-16
    overall_matched = bool(comparer.compare(ext_nl, open_nl, xref))

    top_cp_status = "Unknown"
    top_unmatched_nets: list[dict[str, str | None]] = []
    for cp in xref.each_circuit_pair():
        c1, c2 = cp.first(), cp.second()
        if c1 is not None and c1.name.lower() == top_cell.lower():
            top_cp_status = str(cp.status())
            for np in xref.each_net_pair(cp):
                if str(np.status()) != "Match":
                    top_unmatched_nets.append(
                        {
                            "status": str(np.status()),
                            "layout_net": np.first().expanded_name() if np.first() is not None else None,
                            "open_schematic_net": np.second().expanded_name() if np.second() is not None else None,
                        }
                    )

    # Negative control passes iff overall compare is False AND the open fault altered chip_top topology
    fault_detected = (not overall_matched) and (
        open_top_nets != ext_top_nets or top_cp_status != "Match" or len(top_unmatched_nets) > 0
    )
    return {
        "break_pin": break_pin,
        "pos_lvsdb_path": str(pos_lvsdb_path),
        "open_spice_path": str(open_spice_path),
        "overall_matched": overall_matched,
        "fault_detected": fault_detected,
        "top_circuit_status": top_cp_status,
        "layout_top_net_count": ext_top_nets,
        "positive_schematic_top_net_count": ref_top_nets,
        "open_schematic_top_net_count": open_top_nets,
        "injected_fault_nets": fault_nets,
        "top_unmatched_nets_sample": top_unmatched_nets[:20],
    }


def verify_open_pin_negative_control(
    pos_lvsdb_path: Path,
    open_spice_path: Path,
    *,
    top_cell: str = TOP_MODULE_DEFAULT,
    break_pin: str = "",
    klayout_bin: str | None = None,
) -> dict[str, Any]:
    """Compare already-extracted LVSDB layout netlist against open-pin fault SPICE without re-extracting GDS."""
    try:
        import klayout.db as db
    except ImportError:
        helper = textwrap.dedent(
            f"""\
            import json, sys
            from pathlib import Path
            sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
            import pya as db
            import stitch_whole_die_spice as swds

            res = swds._verify_open_control_with_db_module(
                db,
                Path(pos_lvsdb_arg),
                Path(open_spice_arg),
                top_cell=top_cell_arg,
                break_pin=break_pin_arg,
            )
            with open(out_json, "w", encoding="utf-8") as fh:
                json.dump(res, fh)
            """
        )
        return dict(
            _run_klayout_pya_json(
                helper,
                {
                    "pos_lvsdb_arg": str(pos_lvsdb_path.resolve()),
                    "open_spice_arg": str(open_spice_path.resolve()),
                    "top_cell_arg": top_cell,
                    "break_pin_arg": break_pin,
                },
                klayout_bin=klayout_bin,
            )
        )
    return _verify_open_control_with_db_module(
        db,
        pos_lvsdb_path,
        open_spice_path,
        top_cell=top_cell,
        break_pin=break_pin,
    )


def format_lvs_findings_text(summary: dict[str, Any]) -> str:
    """Render a human-readable engineering report from `summarize_klayout_lvsdb`."""
    counts = summary["circuit_pair_counts"]
    devs = summary["top_tree_device_counts"]
    verdict = "MATCH" if summary["matched"] else "MISMATCH"
    lines = [
        f"Whole-Die Foundry KLayout gf180mcu.lvs Verdict: {verdict}",
        f"Overall XRef Status : {summary['overall_xref_status']}",
        f"LVSDB SHA256        : {summary['lvsdb_sha256']}",
        (
            f"Circuit Pairs       : total={counts['total']} matched={counts['matched']} "
            f"warnings={counts['match_with_warning']} non_matching={counts['non_matching']}"
        ),
        (
            f"Tree Device Totals  : layout={devs['layout_total']} "
            f"schematic={devs['schematic_total']}"
        ),
        "",
        "Top-Level Extracted vs Schematic Device Inventory (Post-Combine):",
    ]
    all_models = sorted(set(devs["layout"]) | set(devs["schematic"]))
    for m in all_models:
        l_cnt = devs["layout"].get(m, 0)
        s_cnt = devs["schematic"].get(m, 0)
        flag = "OK" if l_cnt == s_cnt else f"DELTA ({l_cnt - s_cnt:+d})"
        lines.append(f"  {m:<24s} layout={l_cnt:<8d} schematic={s_cnt:<8d} [{flag}]")

    non_matching = summary.get("non_matching_circuits", [])
    if not non_matching:
        lines.append("")
        lines.append("0 non-matching circuits.")
    else:
        lines.append("")
        lines.append(f"Non-Matching / Warning Circuits ({len(non_matching)}):")
        for item in non_matching:
            lines.append(
                f"  * {item['layout_circuit'] or '-'} <-> {item['schematic_circuit'] or '-'}: "
                f"status={item['status']}"
            )
            lines.append(f"      local layout devices   : {item['local_layout_devices']}")
            lines.append(f"      local schematic devices: {item['local_schematic_devices']}")
            lines.append(
                f"      mismatched counts      : devices={item['mismatched_device_pair_count']} "
                f"nets={item['mismatched_net_pair_count']} pins={item['mismatched_pin_pair_count']}"
            )
            for dp in item["mismatched_device_pairs"][:10]:
                lines.append(
                    f"        DEV [{dp['status']}]: layout={dp['layout']} <-> schematic={dp['schematic']}"
                )
            for np in item["mismatched_net_pairs"][:10]:
                lines.append(
                    f"        NET [{np['status']}]: layout={np['layout_net']} <-> schematic={np['schematic_net']}"
                )
            for pp in item["mismatched_pin_pairs"][:10]:
                lines.append(
                    f"        PIN [{pp['status']}]: layout={pp['layout_pin']} <-> schematic={pp['schematic_pin']}"
                )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Whole-Die Stitcher Entrypoint
# ---------------------------------------------------------------------------


def resolve_pdk_variant_dir(pdk_root: Path | None, pdk_name: str = "gf180mcuD") -> Path:
    """Resolve `<pdk_root>/gf180mcuD` across direct roots and `~/.ciel` installs."""
    candidates: list[Path] = []
    if pdk_root is not None:
        candidates.append(pdk_root / pdk_name)
        candidates.append(pdk_root)
    env_root = os.environ.get("PDK_ROOT")
    if env_root:
        candidates.append(Path(env_root) / pdk_name)
        candidates.append(Path(env_root))
    home = Path.home()
    candidates.append(home / ".ciel" / pdk_name)
    candidates.extend(
        sorted((home / ".ciel" / "ciel" / "gf180mcu" / "versions").glob(f"*/{pdk_name}"))
    )
    for c in candidates:
        if (c / "libs.ref" / SCL_DEFAULT / "cdl" / f"{SCL_DEFAULT}.cdl").is_file():
            return c.resolve()
    raise StitchError(
        f"Could not locate {pdk_name} CDL libraries; pass --pdk-root explicitly"
    )


def _group_subckt_ports_by_bus(ports: list[str]) -> dict[str, list[str]]:
    """Map bus base name (e.g. `row_sel`) -> scalar ports sorted MSB-to-LSB (`[N-1]..[0]`).

    Verilog bus concatenations `.port({msb, ..., lsb})` in OpenROAD `chip_top.pnl.v` are
    always ordered MSB-first (`[N-1:0]`), whereas upstream macro `.SUBCKT` headers may
    declare scalar bus ports MSB-first, LSB-first (`[0]..[N-1]`), or arbitrary bit order.
    """
    grouped: dict[str, list[tuple[int, str]]] = {}
    for p in ports:
        m = re.match(r"^([^\[\]]+)\[(\d+)\]$", p)
        if m:
            grouped.setdefault(m.group(1), []).append((int(m.group(2)), p))
    return {
        base: [p for _, p in sorted(items, key=lambda x: x[0], reverse=True)]
        for base, items in grouped.items()
    }


def _detect_feol_substrate_coupled_macro_ports_with_db_module(
    db: Any,
    gds_in: Path,
    candidate_macro_ports: dict[str, list[str]],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Detect BEOL-isolated macro Kelvin ground pins that physically tap un-isolated p-substrate (`ptap_regular`)."""
    if not candidate_macro_ports:
        return {}
    opts = db.LoadLayoutOptions()
    lm = db.LayerMap()
    active_lds = (
        (12, 0),
        (21, 0),
        (22, 0),
        (23, 5),
        (30, 0),
        (31, 0),
        (33, 0),
        (34, 0),
        (34, 10),
        (35, 0),
        (36, 0),
        (36, 10),
        (38, 0),
        (42, 0),
        (42, 10),
        (40, 0),
        (46, 0),
        (46, 10),
        (41, 0),
        (81, 0),
        (81, 10),
    )
    for idx, (lyr, dt) in enumerate(active_lds):
        lm.map(db.LayerInfo(lyr, dt), idx)
    opts.set_layer_map(lm, False)
    ly = db.Layout()
    ly.read(str(gds_in), opts)

    coupled: dict[str, dict[str, dict[str, Any]]] = {}
    for mname, uports in sorted(candidate_macro_ports.items()):
        cell = ly.cell(mname)
        if cell is None or not uports:
            continue
        l2n = db.LayoutToNetlist(db.RecursiveShapeIterator(ly, cell, []))
        comp = l2n.make_layer(ly.layer(22, 0), "comp")
        poly = l2n.make_layer(ly.layer(30, 0), "poly")
        pplus = l2n.make_layer(ly.layer(31, 0), "pplus")
        nwell = l2n.make_layer(ly.layer(21, 0), "nwell")
        dnwell = l2n.make_layer(ly.layer(12, 0), "dnwell")
        isosub = l2n.make_layer(ly.layer(23, 5), "isosub")
        cont = l2n.make_layer(ly.layer(33, 0), "cont")
        m1 = l2n.make_layer(ly.layer(34, 0), "m1")
        m1l = l2n.make_text_layer(ly.layer(34, 10), "m1l")
        v1 = l2n.make_layer(ly.layer(35, 0), "v1")
        m2 = l2n.make_layer(ly.layer(36, 0), "m2")
        m2l = l2n.make_text_layer(ly.layer(36, 10), "m2l")
        v2 = l2n.make_layer(ly.layer(38, 0), "v2")
        m3 = l2n.make_layer(ly.layer(42, 0), "m3")
        m3l = l2n.make_text_layer(ly.layer(42, 10), "m3l")
        v3 = l2n.make_layer(ly.layer(40, 0), "v3")
        m4 = l2n.make_layer(ly.layer(46, 0), "m4")
        m4l = l2n.make_text_layer(ly.layer(46, 10), "m4l")
        v4 = l2n.make_layer(ly.layer(41, 0), "v4")
        m5 = l2n.make_layer(ly.layer(81, 0), "m5")
        m5l = l2n.make_text_layer(ly.layer(81, 10), "m5l")

        # In GF180MCU, both bare ptap and non-DNWELL LVPWELL ptap outside ISOSUB (23/5) connect to global 'SUB'
        ptap_reg = ((comp & pplus) - poly) - nwell - dnwell - isosub
        for lyr in (ptap_reg, cont, m1, v1, m2, v2, m3, v3, m4, v4, m5):
            l2n.connect(lyr)
        l2n.connect(ptap_reg, cont)
        l2n.connect(cont, m1)
        l2n.connect(m1, m1l)
        l2n.connect(m1, v1)
        l2n.connect(v1, m2)
        l2n.connect(m2, m2l)
        l2n.connect(m2, v2)
        l2n.connect(v2, m3)
        l2n.connect(m3, m3l)
        l2n.connect(m3, v3)
        l2n.connect(v3, m4)
        l2n.connect(m4, m4l)
        l2n.connect(m4, v4)
        l2n.connect(v4, m5)
        l2n.connect(m5, m5l)
        l2n.extract_netlist()

        tc = l2n.netlist().circuit_by_name(mname)
        if tc is None:
            continue
        vss_ptap = 0
        for n in tc.each_net():
            names = {x.strip() for x in (n.name or "").split(",") if x.strip()}
            if "VSS" in names:
                vss_ptap += int(l2n.shapes_of_net(n, ptap_reg, True).size())
        if vss_ptap <= 0:
            continue

        for up in uports:
            for n in tc.each_net():
                names = {x.strip() for x in (n.name or "").split(",") if x.strip()}
                if up in names and "VSS" not in names:
                    up_ptap = int(l2n.shapes_of_net(n, ptap_reg, True).size())
                    if up_ptap > 0:
                        coupled.setdefault(mname, {})[up] = {
                            "coupled_to": "VSS",
                            "vss_ptap_polygons": vss_ptap,
                            "pin_ptap_polygons": up_ptap,
                        }
    return coupled


def detect_feol_substrate_coupled_macro_ports(
    gds_in: Path,
    candidate_macro_ports: dict[str, list[str]],
    *,
    klayout_bin: str | None = None,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Identify unused root-macro `.SUBCKT` ports that tap un-isolated FEOL p-substrate (`'SUB'`) in GDS."""
    if not candidate_macro_ports or not gds_in.is_file():
        return {}
    cand_json = json.dumps(candidate_macro_ports)
    try:
        import klayout.db as db
    except ImportError:
        helper = textwrap.dedent(
            f"""\
            import json, sys
            from pathlib import Path
            sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
            import pya as db
            import stitch_whole_die_spice as swds

            res = swds._detect_feol_substrate_coupled_macro_ports_with_db_module(
                db,
                Path(gds_in_arg),
                json.loads(cand_arg),
            )
            with open(out_json, "w", encoding="utf-8") as fh:
                json.dump(res, fh)
            """
        )
        return dict(
            _run_klayout_pya_json(
                helper,
                {
                    "gds_in_arg": str(gds_in.resolve()),
                    "cand_arg": cand_json,
                },
                klayout_bin=klayout_bin,
            )
        )
    return _detect_feol_substrate_coupled_macro_ports_with_db_module(
        db,
        gds_in,
        candidate_macro_ports,
    )


def stitch_whole_die_spice(
    *,
    pdk_variant_dir: Path,
    pnl_path: Path | None = None,
    def_path: Path | None = None,
    pnl_out_path: Path | None = None,
    ip_spice_paths: list[Path] | None = None,
    gds_path: Path | None = None,
    top_ports_override: list[str] | None = None,
    top_module: str = TOP_MODULE_DEFAULT,
    keep_empty_fillers: bool = False,
    keep_io_nd2ps: bool = False,
    break_pin: tuple[str, str] | None = None,
    short_nets: tuple[str, str] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Stitch the complete whole-die KLayout-LVS reference SPICE netlist and summary manifest."""
    if (pnl_path is None) == (def_path is None):
        raise StitchError("Provide exactly one of --pnl or --def")

    stats: dict[str, int] = {
        "x_primitive_cards_converted": 0,
        "efuse_devices_converted": 0,
        "deduplicated_embedded_pdk_subckts": 0,
        "namespaced_helper_subckts": 0,
        "abstract_blackbox_subckts": 0,
        "foundry_io_nd2ps_omitted_for_open_pdks_quirk": 0,
        "pruned_empty_filler_instances": 0,
        "pruned_artwork_instances": 0,
        "kept_top_instances": 0,
    }

    scl_cdl = pdk_variant_dir / "libs.ref" / SCL_DEFAULT / "cdl" / f"{SCL_DEFAULT}.cdl"
    pad_cdl = pdk_variant_dir / "libs.ref" / PAD_DEFAULT / "cdl" / f"{PAD_DEFAULT}.cdl"
    if not scl_cdl.is_file():
        raise StitchError(f"Missing stdcell CDL: {scl_cdl}")
    if not pad_cdl.is_file():
        raise StitchError(f"Missing IO pad CDL: {pad_cdl}")

    io_nd2ps_quirk = (not keep_io_nd2ps) and pdk_has_io_nd2ps_lvpwell_quirk(pdk_variant_dir)

    pdk_subckts: dict[str, SubcktDef] = {}
    pdk_subckts.update(
        parse_spice_subckts(
            scl_cdl.read_text(encoding="utf-8"),
            source=str(scl_cdl),
            in_foundry_io_cdl=False,
            workaround_io_nd2ps=False,
            stats=stats,
        )
    )
    pdk_subckts.update(
        parse_spice_subckts(
            pad_cdl.read_text(encoding="utf-8"),
            source=str(pad_cdl),
            in_foundry_io_cdl=True,
            workaround_io_nd2ps=io_nd2ps_quirk,
            stats=stats,
        )
    )

    spice_files = (
        list(ip_spice_paths)
        if ip_spice_paths is not None
        else [Path(p) for p in sorted(glob.glob(str(REPO_ROOT / "ip" / "*" / "spice" / "*.spice")))]
    )

    macro_subckts: dict[str, SubcktDef] = {}
    for sp in spice_files:
        loaded = load_macro_spice_with_namespacing(
            sp,
            root_macro=sp.stem,
            pdk_subckts=pdk_subckts,
            stats=stats,
        )
        for name, sdef in loaded.items():
            if name in macro_subckts or name in pdk_subckts:
                prev = (macro_subckts.get(name) or pdk_subckts[name]).source
                raise StitchError(
                    f"Subcircuit collision on {name!r} between {sp} and {prev}"
                )
            macro_subckts[name] = sdef

    all_subckts: dict[str, SubcktDef] = {**pdk_subckts, **macro_subckts}
    non_empty_subckts = compute_non_empty_subckts(all_subckts)

    # Convert `--def` -> powered gate-level Verilog if requested
    if def_path is not None:
        lef_pins = collect_all_lef_pins(pdk_variant_dir, REPO_ROOT)
        for name, sdef in all_subckts.items():
            lef_pins.setdefault(name, list(sdef.ports))
        defn = read_routed_def_streaming(def_path)
        skip_in_def: set[str] = {
            m for m in set(defn["components"].values()) if is_artwork_only_master(m)
        }
        if not keep_empty_fillers:
            for m_name in set(defn["components"].values()):
                if m_name in all_subckts and m_name not in non_empty_subckts:
                    skip_in_def.add(m_name)
                    stats["pruned_empty_filler_instances"] += sum(
                        1 for v in defn["components"].values() if v == m_name
                    )
        stats["pruned_artwork_instances"] += sum(
            1 for v in defn["components"].values() if is_artwork_only_master(v)
        )
        pnl_text = def_to_powered_verilog(
            defn,
            lef_pins,
            top_module=top_module,
            skip_masters=skip_in_def,
        )
        if pnl_out_path is not None:
            pnl_out_path.parent.mkdir(parents=True, exist_ok=True)
            pnl_out_path.write_text(pnl_text, encoding="utf-8")
    else:
        assert pnl_path is not None
        pnl_text = pnl_path.read_text(encoding="utf-8")

    pnl_mod = parse_powered_verilog(pnl_text, top_module=top_module)

    # Resolve net aliases from `assign a = b;` (plus constant 1'b0 / 1'b1 ties if any)
    alias_parent: dict[str, str] = {}

    def find_net(n_name: str) -> str:
        if n_name in ("1'b0", "1'h0", "0"):
            return "VSS"
        if n_name in ("1'b1", "1'h1", "1"):
            return "VDD"
        cur = n_name
        while cur in alias_parent and alias_parent[cur] != cur:
            cur = alias_parent[cur]
        return cur

    # Ensure VDD/VSS win as canonical roots over DVDD/DVSS
    for lhs, rhs in pnl_mod.assigns:
        rl, rr = find_net(lhs), find_net(rhs)
        if rl == rr:
            continue
        if rr in ("VDD", "VSS"):
            alias_parent[rl] = rr
        else:
            alias_parent[rr] = rl

    if short_nets is not None:
        sa, sb = find_net(short_nets[0]), find_net(short_nets[1])
        if sa == sb:
            raise StitchError(f"--short-nets {short_nets} already resolve to same net {sa!r}")
        if sb in ("VDD", "VSS") and sa not in ("VDD", "VSS"):
            alias_parent[sa] = sb
        else:
            alias_parent[sb] = sa

    # Detect FEOL p-substrate ('SUB') coupled Kelvin return pins on placed macros when `--gds` is provided.
    # BEOL isolation of every non-PG pad from VSS/VDD is independently enforced by `verify_whole_die.py`.
    feol_substrate_coupled_nets: list[dict[str, Any]] = []
    if gds_path is not None:
        candidate_unused_ports: dict[str, list[str]] = {}
        placed_masters = {inst.master for inst in pnl_mod.instances}
        for mname, sdef in sorted(macro_subckts.items()):
            if (
                mname not in placed_masters
                or mname not in non_empty_subckts
                or sdef.is_abstract_blackbox
                or "VSS" not in sdef.ports
            ):
                continue
            body_tokens: set[str] = set()
            for bln in sdef.body_lines:
                body_tokens.update(bln.split())
            uports = [p for p in sdef.ports if p != "VSS" and p not in body_tokens]
            if uports:
                candidate_unused_ports[mname] = uports
        if candidate_unused_ports:
            coupled_map = detect_feol_substrate_coupled_macro_ports(
                gds_path,
                candidate_unused_ports,
            )
            for inst in pnl_mod.instances:
                m_coupled = coupled_map.get(inst.master)
                if not m_coupled:
                    continue
                for up, cinfo in sorted(m_coupled.items()):
                    if break_pin is not None and (inst.name, up) == break_pin:
                        continue
                    expr_nets = inst.conns.get(up)
                    if expr_nets and len(expr_nets) == 1:
                        rnet = find_net(expr_nets[0])
                        if rnet != "VSS":
                            alias_parent[rnet] = "VSS"
                            feol_substrate_coupled_nets.append(
                                {
                                    "instance": inst.name,
                                    "macro": inst.master,
                                    "pin": up,
                                    "net": rnet,
                                    **cinfo,
                                }
                            )

    # Determine top-level ports of `.SUBCKT chip_top` (deduplicated through `find_net`)
    if top_ports_override is not None:
        raw_top_ports = list(top_ports_override)
    elif gds_path is not None:
        raw_top_ports = read_gds_top_labels(gds_path, top_module)
    else:
        raw_top_ports = list(pnl_mod.ports)
    seen_p: list[str] = []
    for p in raw_top_ports:
        rp = find_net(p)
        if rp not in seen_p:
            seen_p.append(rp)
    top_ports = seen_p

    # Build top-level X calls and track reachable subcircuits
    top_x_lines: list[str] = []
    used_direct_subckts: set[str] = set()
    floating_counter = 0
    break_hit = False

    for idx, inst in enumerate(pnl_mod.instances):
        master = inst.master
        if is_artwork_only_master(master):
            stats["pruned_artwork_instances"] += 1
            continue
        sdef = all_subckts.get(master)
        if sdef is None:
            raise StitchError(
                f"Top module {top_module} instantiates unknown master {master!r} (instance {inst.name!r})"
            )
        if not keep_empty_fillers and master not in non_empty_subckts:
            stats["pruned_empty_filler_instances"] += 1
            continue

        used_direct_subckts.add(master)
        stats["kept_top_instances"] += 1

        # Resolve instance port connections (supporting both scalar `.row_sel[1](n)` and bus `.row_sel({n1, n0})`)
        scalar_bind: dict[str, str] = {}
        bus_groups = _group_subckt_ports_by_bus(sdef.ports)
        for pname, expr_nets in inst.conns.items():
            if pname in sdef.ports:
                if len(expr_nets) > 1:
                    raise StitchError(
                        f"Scalar port {master}.{pname} on {inst.name} given {len(expr_nets)} nets"
                    )
                if len(expr_nets) == 1:
                    scalar_bind[pname] = find_net(expr_nets[0])
            elif pname in bus_groups:
                bports = bus_groups[pname]
                if len(expr_nets) != len(bports):
                    raise StitchError(
                        f"Bus port {master}.{pname} on {inst.name} expects {len(bports)} bits, got {len(expr_nets)}"
                    )
                for bp, en in zip(bports, expr_nets):
                    scalar_bind[bp] = find_net(en)
            elif not expr_nets:
                continue
            else:
                raise StitchError(
                    f"Instance {inst.name} ({master}) connects unknown port {pname!r} (subckt ports: {sdef.ports})"
                )

        # Apply implicit supply pairing (`DVDD -> VDD`, `DVSS -> VSS`, `VNW -> VDD`, `VPW -> VSS`)
        # when OpenROAD omitted implicit rail ports on filler/pad instances
        for sp_pin, sp_net in SUPPLY_PAIRS.items():
            if sp_pin in sdef.ports and sp_pin not in scalar_bind:
                scalar_bind[sp_pin] = find_net(sp_net)
        if "VDD" in sdef.ports and "VDD" not in scalar_bind:
            scalar_bind["VDD"] = find_net("VDD")
        if "VSS" in sdef.ports and "VSS" not in scalar_bind:
            scalar_bind["VSS"] = find_net("VSS")

        ordered_nets: list[str] = []
        for p in sdef.ports:
            if break_pin is not None and (inst.name, p) == break_pin:
                break_hit = True
                safe_inst = re.sub(r"[^A-Za-z0-9_]", "_", inst.name)
                safe_pin = re.sub(r"[^A-Za-z0-9_]", "_", p)
                ordered_nets.append(f"__OPEN_{safe_inst}_{safe_pin}")
                continue
            net = scalar_bind.get(p)
            if net is None:
                floating_counter += 1
                net = f"__nc_{idx}_{floating_counter}"
            ordered_nets.append(net)

        safe_xname = re.sub(r"\s+", "_", inst.name)
        top_x_lines.append(f"X{safe_xname} {' '.join(ordered_nets)} {master}")

    if break_pin is not None and not break_hit:
        raise StitchError(
            f"--break-pin {break_pin[0]}.{break_pin[1]} matched no kept instance/pin in {top_module}"
        )

    # Compute transitive closure of reachable subcircuit definitions so we emit only needed `.SUBCKT`s
    reachable: list[str] = []
    visited: set[str] = set()

    def visit(sname: str) -> None:
        if sname in visited:
            return
        visited.add(sname)
        sdef = all_subckts.get(sname)
        if sdef is None:
            raise StitchError(f"Referenced subcircuit {sname!r} has no .SUBCKT definition")
        for _, _, child in sdef.subckt_calls:
            visit(child)
        reachable.append(sname)

    for sname in sorted(used_direct_subckts):
        visit(sname)

    out_lines: list[str] = [
        f"* Whole-die KLayout gf180mcu.lvs reference SPICE netlist for {top_module}",
        "* Generated deterministically by scripts/stitch_whole_die_spice.py -- do not hand-edit.",
        f"* PDK variant dir: {pdk_variant_dir.name} | io_nd2ps_lvpwell_quirk={io_nd2ps_quirk}",
        f"* Reachable subckts: {len(reachable)} | Kept top instances: {stats['kept_top_instances']} | Top ports: {len(top_ports)}",
        "",
    ]

    for sname in reachable:
        sdef = all_subckts[sname]
        out_lines.append(f".SUBCKT {sdef.name} {' '.join(sdef.ports)}")
        out_lines.extend(sdef.body_lines)
        out_lines.append(f".ENDS {sdef.name}")
        out_lines.append("")

    out_lines.append(f".SUBCKT {top_module} {' '.join(top_ports)}")
    out_lines.extend(top_x_lines)
    out_lines.append(f".ENDS {top_module}")
    out_lines.append(".END")
    out_lines.append("")

    reachable_abstract_cells: dict[str, dict[str, list[str]]] = {}
    for sname in reachable:
        sdef = all_subckts[sname]
        if sdef.is_abstract_blackbox and sdef.abstract_parent_macro in visited:
            reachable_abstract_cells.setdefault(sdef.abstract_parent_macro, {})[
                sdef.name
            ] = list(sdef.ports)

    manifest = {
        "top_module": top_module,
        "top_ports": top_ports,
        "top_port_count": len(top_ports),
        "reachable_subckt_count": len(reachable),
        "abstract_blackbox_cells": reachable_abstract_cells,
        "feol_substrate_coupled_nets": feol_substrate_coupled_nets,
        "io_nd2ps_lvpwell_quirk": io_nd2ps_quirk,
        "ip_spice_files": [str(p) for p in spice_files],
        "stats": stats,
    }
    return "\n".join(out_lines), manifest


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = p.add_mutually_exclusive_group(required=False)
    src.add_argument("--pnl", type=Path, help="OpenROAD powered gate-level Verilog (`chip_top.pnl.v`)")
    src.add_argument("--def", dest="def_path", type=Path, help="OpenROAD routed DEF (`chip_top.routed.def`)")
    p.add_argument("--pnl-out", type=Path, default=None, help="With --def: also write reconstructed powered Verilog here")
    p.add_argument("--out", type=Path, default=None, help="Output stitched SPICE path (`chip_top.spice`)")
    p.add_argument("--manifest-out", type=Path, default=None, help="Optional JSON summary manifest path")
    p.add_argument("--pdk-root", type=Path, default=None, help="PDK root directory containing gf180mcuD/")
    p.add_argument("--pdk", default="gf180mcuD", help="PDK variant name (default: gf180mcuD)")
    p.add_argument("--gds", type=Path, default=None, help="Optional chip_top.gds to match exact top-level label ports")
    p.add_argument(
        "--ip-spice",
        type=Path,
        action="append",
        default=None,
        help="Explicit macro/IP SPICE file(s) (default: all ip/*/spice/*.spice)",
    )
    p.add_argument("--top", default=TOP_MODULE_DEFAULT, help="Top module/subcircuit name (default: chip_top)")
    p.add_argument("--keep-empty-fillers", action="store_true", help="Keep 0-device filler/tap cells in top netlist")
    p.add_argument("--keep-io-nd2ps", action="store_true", help="Do not omit foundry IO bare-substrate diode_nd2ps_06v0")
    p.add_argument("--break-pin", default="", metavar="INST.PIN", help="Fault-injection negative control: open INST.PIN")
    p.add_argument("--short-nets", default="", metavar="NETA,NETB", help="Fault-injection negative control: short NETA,NETB")
    p.add_argument("--prepare-runset", type=Path, default=None, help="Stage patched Foundry KLayout LVS runset to DIR")
    p.add_argument("--no-open-pdks-fixes", action="store_true", help="With --prepare-runset: stage unmodified open_pdks runset")
    p.add_argument("--runset-manifest-out", type=Path, default=None, help="Optional JSON manifest for --prepare-runset")
    p.add_argument("--summarize-lvsdb", type=Path, default=None, help="Parse a KLayout .lvsdb report into JSON/text summaries")
    p.add_argument("--summary-json", type=Path, default=None, help="Output JSON path for --summarize-lvsdb")
    p.add_argument("--findings-txt", type=Path, default=None, help="Output human-readable findings text for --summarize-lvsdb")
    p.add_argument(
        "--strip-dummy-fill-out",
        type=Path,
        default=None,
        help="Verify 0 overlap between (*,4) CMP fill and (*,0) drawn layers on --gds and write active-only GDS here",
    )
    p.add_argument("--dummy-fill-report", type=Path, default=None, help="Optional JSON report path for --strip-dummy-fill-out")
    p.add_argument("--abstract-cells-json", type=Path, default=None, help="Optional abstract_cells.json for standalone --prepare-runset / --strip-dummy-fill-out")
    p.add_argument("--threads", type=int, default=8, help="Worker thread count for KLayout DeepShapeStore operations")
    p.add_argument("--verify-open-control-spice", type=Path, default=None, help="Open-pin fault SPICE to compare against --pos-lvsdb")
    p.add_argument("--pos-lvsdb", type=Path, default=None, help="Positive .lvsdb holding extracted layout netlist")
    p.add_argument("--open-control-json", type=Path, default=None, help="Output JSON report for --verify-open-control-spice")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        did_action = False
        abstract_cells_by_parent: dict[str, dict[str, list[str]]] = {}
        if args.abstract_cells_json is not None:
            abstract_cells_by_parent = json.loads(
                args.abstract_cells_json.read_text(encoding="utf-8")
            )

        if args.pnl is not None or args.def_path is not None:
            if args.out is None:
                raise StitchError("--out is required when --pnl or --def is supplied")
            pdk_dir = resolve_pdk_variant_dir(args.pdk_root, args.pdk)
            bp: tuple[str, str] | None = None
            if args.break_pin:
                if "." not in args.break_pin:
                    raise StitchError(f"--break-pin expects INST.PIN, got {args.break_pin!r}")
                bp = tuple(args.break_pin.rsplit(".", 1))  # type: ignore[assignment]
            sn: tuple[str, str] | None = None
            if args.short_nets:
                parts = [x.strip() for x in args.short_nets.split(",") if x.strip()]
                if len(parts) != 2:
                    raise StitchError(f"--short-nets expects NETA,NETB, got {args.short_nets!r}")
                sn = (parts[0], parts[1])

            spice_text, manifest = stitch_whole_die_spice(
                pdk_variant_dir=pdk_dir,
                pnl_path=args.pnl,
                def_path=args.def_path,
                pnl_out_path=args.pnl_out,
                ip_spice_paths=args.ip_spice,
                gds_path=args.gds,
                top_module=args.top,
                keep_empty_fillers=args.keep_empty_fillers,
                keep_io_nd2ps=args.keep_io_nd2ps,
                break_pin=bp,
                short_nets=sn,
            )
            if not abstract_cells_by_parent:
                abstract_cells_by_parent = dict(manifest.get("abstract_blackbox_cells", {}))
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(spice_text, encoding="utf-8")
            if args.manifest_out is not None:
                args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
                args.manifest_out.write_text(
                    json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
            print(
                f"[stitch_whole_die_spice] wrote {args.out} "
                f"(subckts={manifest['reachable_subckt_count']}, "
                f"top_insts={manifest['stats']['kept_top_instances']}, "
                f"top_ports={manifest['top_port_count']}, "
                f"abstract_macros={len(abstract_cells_by_parent)})"
            )
            did_action = True

        if args.prepare_runset is not None:
            pdk_dir = resolve_pdk_variant_dir(args.pdk_root, args.pdk)
            rm = prepare_klayout_lvs_runset(
                pdk_dir,
                args.prepare_runset,
                apply_open_pdks_fixes=not args.no_open_pdks_fixes,
                abstract_cells_by_parent=abstract_cells_by_parent,
            )
            if args.runset_manifest_out is not None:
                args.runset_manifest_out.parent.mkdir(parents=True, exist_ok=True)
                args.runset_manifest_out.write_text(
                    json.dumps(rm, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
            print(
                f"[stitch_whole_die_spice] staged LVS runset at {rm['staged_lvs_deck']} "
                f"(patches={len(rm['patches_applied'])}, abstract_macros={rm['abstract_macro_count']})"
            )
            did_action = True

        if args.strip_dummy_fill_out is not None:
            if args.gds is None:
                raise StitchError("--strip-dummy-fill-out requires --gds")
            df_rep = strip_verified_dummy_fill_for_lvs(
                args.gds,
                args.strip_dummy_fill_out,
                top_cell=args.top,
                threads=args.threads,
                abstract_cells_by_parent=abstract_cells_by_parent,
            )
            if args.dummy_fill_report is not None:
                args.dummy_fill_report.parent.mkdir(parents=True, exist_ok=True)
                args.dummy_fill_report.write_text(
                    json.dumps(df_rep, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
            print(
                f"[stitch_whole_die_spice] verified 0 CMP dummy-to-drawn overlaps and wrote {args.strip_dummy_fill_out} "
                f"({df_rep['output_bytes']} bytes, removed_cells={len(df_rep['removed_dummy_cells'])}, "
                f"abstracted_subcells={len(df_rep['abstracted_macro_subcells'])})"
            )
            did_action = True

        if args.summarize_lvsdb is not None:
            summary = summarize_klayout_lvsdb(args.summarize_lvsdb)
            txt = format_lvs_findings_text(summary)
            if args.summary_json is not None:
                args.summary_json.parent.mkdir(parents=True, exist_ok=True)
                args.summary_json.write_text(
                    json.dumps(summary, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
            if args.findings_txt is not None:
                args.findings_txt.parent.mkdir(parents=True, exist_ok=True)
                args.findings_txt.write_text(txt, encoding="utf-8")
            print(txt, end="")
            did_action = True

        if args.verify_open_control_spice is not None:
            if args.pos_lvsdb is None:
                raise StitchError("--verify-open-control-spice requires --pos-lvsdb")
            oc = verify_open_pin_negative_control(
                args.pos_lvsdb,
                args.verify_open_control_spice,
                top_cell=args.top,
                break_pin=args.break_pin,
            )
            if args.open_control_json is not None:
                args.open_control_json.parent.mkdir(parents=True, exist_ok=True)
                args.open_control_json.write_text(
                    json.dumps(oc, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
            print(
                f"[stitch_whole_die_spice] open-pin negative control ({args.break_pin}): "
                f"fault_detected={oc['fault_detected']} overall_matched={oc['overall_matched']} "
                f"top_nets={oc['layout_top_net_count']}->{oc['open_schematic_top_net_count']}"
            )
            did_action = True

        if not did_action:
            raise StitchError("Specify (--pnl or --def with --out), --prepare-runset, and/or --summarize-lvsdb")
        return 0
    except StitchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
