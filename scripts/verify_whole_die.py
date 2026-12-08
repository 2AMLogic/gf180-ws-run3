#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Whole-die physical & transistor-level signoff checker for ``gf180-ws-run3``.

Closes the signoff gap between ``wafer-space/gf180mcu-precheck`` (which checks
DRC, Density, Antenna, MagicDRC, and COB PadMask, *not* LVS) and LibreLane's
``Magic.SpiceExtraction`` + ``Netgen.LVS`` (which blackboxes ``MACROS`` and any
0-device Magic extraction such as ``diode_dw2ps_06v0``).

Three signoff pillars:
1. **74-Pad COB ``37/0`` Golden Mask Exactness**:
   - ``0.000 nm^2`` symmetric XOR against ``mask_1x1.gds`` (74 ``60 x 60 um``
     outer bondpad openings + 1 sealring passivation trench, ``0`` spurious
     ``37/0`` openings inside ``CORE_AREA``).
2. **Pad-to-Core Pin Continuity, Isolation & Placed Core Macro Audit**:
   - Uses KLayout ``LayoutToNetlist`` BEOL connectivity (``Metal1..Metal5`` +
     ``Via1..Via4`` + ``Pad``) to verify:
     * All 18 power/ground pads connect to the core ``VDD``/``VSS`` rings with
       **0 ``VDD``-to-``VSS`` short**.
     * All bare/diode HV pads (``gf180mcu_ws_ip__bare_hv_pad`` and
       ``gf180mcu_ws_ip__vpp_hv_pad_dw2ps``) reach their core-facing boundary
       pins with **0 short to ``VDD``, ``VSS``, or any other pad**.
     * All 9 North guarded measurement-bus pads (``F1..S4, GUARD``) are
       mutually isolated from each other and from ``VDD``/``VSS``.
     * All 56 non-power bondpads are mutually isolated and all digital IO pad
       CMOS control inputs connect into ``CORE_AREA``.
     * Every placed core macro instance in ``chip_top`` sits strictly inside
       ``CORE_AREA`` ``[442, 442, 3490, 4680]`` um with **0 macro-to-macro
       bounding-box overlap** and **0 unrouted/disconnected boundary pins**.
3. **Whole-Die / Partition Transistor-Level KLayout LVS Hook + Negative Control**:
   - Assembles a complete transistor-level CDL/SPICE reference netlist from
     structural gate-level Verilog (``chip_top.pnl.v`` or padring +
     ``chip_core.pnl.v``) + PDK standard-cell/IO CDLs + custom HV pad SPICE +
     each integrated core macro's transistor-level ``.cdl``/``.spice``.
   - Supports ``--break-pin INST.PIN`` open-pin fault injection as a mandatory
     negative control (positive LVS must match; open-pin control must mismatch).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import stitch_whole_die_spice as swds  # noqa: E402
def load_default_core_area_um(
    repo_root: Path = REPO_ROOT,
    base_core_area: tuple[float, float, float, float] = (442.0, 442.0, 3490.0, 4680.0),
) -> tuple[float, float, float, float]:
    """Return the nominal `CORE_AREA` unioned with any site-snapped `CORE_AREA` in `librelane/config.yaml`."""
    cfg_path = repo_root / "librelane" / "config.yaml"
    if cfg_path.is_file():
        m = re.search(
            r"^\s*CORE_AREA\s*:\s*\[\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)\s*\]",
            cfg_path.read_text(encoding="utf-8", errors="replace"),
            re.MULTILINE,
        )
        if m:
            cx0, cy0, cx1, cy1 = (float(v) for v in m.groups())
            return (
                min(base_core_area[0], cx0),
                min(base_core_area[1], cy0),
                max(base_core_area[2], cx1),
                max(base_core_area[3], cy1),
            )
    return base_core_area


DEFAULT_CORE_AREA_UM = load_default_core_area_um()
DEFAULT_DIE_AREA_UM = (0.0, 0.0, 3932.0, 5122.0)
GOLDEN_MASK_1X1_SHA256 = "77bbb647e191291255943cf343ef3b4a8c52e1b70cf3e34e631bd6a8bb188c66"

# Layers in gf180mcuD
LAYER_PAD = (37, 0)
LAYER_DNWELL = (12, 0)
LAYER_WELL_DIODE_MK = (153, 51)
BEOL_METAL_LAYERS: tuple[tuple[int, int], ...] = (
    (34, 0),  # Metal1
    (36, 0),  # Metal2
    (42, 0),  # Metal3
    (46, 0),  # Metal4
    (81, 0),  # Metal5
)
BEOL_VIA_STACK: tuple[tuple[tuple[int, int], tuple[int, int], tuple[int, int]], ...] = (
    ((34, 0), (35, 0), (36, 0)),  # Metal1 - Via1 - Metal2
    ((36, 0), (38, 0), (42, 0)),  # Metal2 - Via2 - Metal3
    ((42, 0), (40, 0), (46, 0)),  # Metal3 - Via3 - Metal4
    ((46, 0), (41, 0), (81, 0)),  # Metal4 - Via4 - Metal5
)
PIN_LABEL_LAYERS: tuple[tuple[int, int], ...] = (
    (34, 10),  # Metal1.label
    (36, 10),  # Metal2.label
    (42, 10),  # Metal3.label
    (46, 10),  # Metal4.label
    (81, 10),  # Metal5.label
)
LEF_LAYER_TO_GDS: dict[str, tuple[int, int]] = {
    "Metal1": (34, 0),
    "Metal2": (36, 0),
    "Metal3": (42, 0),
    "Metal4": (46, 0),
    "Metal5": (81, 0),
}

# Cells placed directly in chip_top that are die infrastructure (NOT core macros)
FIXED_FRAME_ARTWORK_MASTERS = frozenset(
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
HV_PAD_MASTERS = frozenset(
    {
        "gf180mcu_ws_ip__bare_hv_pad",
        "gf180mcu_ws_ip__vpp_hv_pad_dw2ps",
    }
)
POWER_PAD_MASTERS = frozenset(
    {
        "gf180mcu_fd_io__dvdd",
        "gf180mcu_fd_io__dvss",
        "gf180mcu_ocd_io__dvdd",
        "gf180mcu_ocd_io__dvss",
        "gf180mcu_ocd_io__vdd",
        "gf180mcu_ocd_io__vss",
    }
)
DUMMY_FILL_MASTERS = frozenset(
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
PHYSICAL_ONLY_VERILOG_MASTERS = (
    FIXED_FRAME_ARTWORK_MASTERS
    | DUMMY_FILL_MASTERS
    | frozenset(
        {
            "gf180mcu_fd_io__cor",
            "gf180mcu_fd_io__fill1",
            "gf180mcu_fd_io__fill5",
            "gf180mcu_fd_io__fill10",
            "gf180mcu_fd_io__fillnc",
            "gf180mcu_fd_io__brk2",
            "gf180mcu_fd_io__brk5",
        }
    )
)

SUPPLY_VDD_NAMES = frozenset({"VDD", "VPWR", "DVDD", "VDD5V", "AVDD", "vdd", "vdd33"})
SUPPLY_VSS_NAMES = frozenset({"VSS", "VGND", "DVSS", "GND", "AVSS", "SUB", "vss"})

# Direct-probe / passive / local-Kelvin taps on `rf_char_block` intentionally left unconnected
# at `chip_top` so internal `rm2` `Rkelvin`/`Rguard_chk` shunts never short shared `F1..S4`/`GUARD` pads.
RUN3_RF_CHAR_UNCONNECTED_PROBE_PINS = frozenset(
    f"rf_char_block.{p}"
    for p in (
        "ms_m2_fp", "ms_m2_sp", "ms_m2_fn", "ms_m2_sn",
        "ms_m3_fp", "ms_m3_sp", "ms_m3_fn", "ms_m3_sn",
        "ms_m4_fp", "ms_m4_sp", "ms_m4_fn", "ms_m4_sn",
        "ms_m5_fp", "ms_m5_sp", "ms_m5_fn", "ms_m5_sn",
        "mc_m2_af", "mc_m2_as", "mc_m2_bs", "mc_m2_bf",
        "mc_m3_af", "mc_m3_as", "mc_m3_bs", "mc_m3_bf",
        "mc_m4_af", "mc_m4_as", "mc_m4_bs", "mc_m4_bf",
        "mc_m5_af", "mc_m5_as", "mc_m5_bs", "mc_m5_bf",
        "mim10_top", "mim25_top", "def_mim_bot", "def_mim_top",
        "def_go3_top", "def_go6_top",
        "v_bias_s", "v_cbcm_dut", "v_cbcm_ref",
        "r_ppoly_a", "r_ppoly_b", "r_1k_a", "r_1k_b",
        "t3v_gm_d", "t3v_gm_g", "t6v_gm_d", "t6v_gm_g",
        "v_sub_bias", "sub_det_out", "v_ctrl", "gm_rep_d", "gm_rep_g",
        "F1", "S1", "S2", "F2", "F3", "S3", "S4", "F4",
        "GUARD", "GUARD_SENSE",
    )
)


def load_expected_hv_pads_from_rtl(repo_root: Path = REPO_ROOT) -> int | None:
    """Read ``SLOT_1X1`` ``NUM_HV_PADS`` from ``src/slot_defines.svh`` (fallback: ``src/chip_core.sv``)."""
    slot_defines = repo_root / "src" / "slot_defines.svh"
    if slot_defines.is_file():
        m = re.search(
            r"`ifdef\s+SLOT_1X1\b.*?`define\s+NUM_HV_PADS\s+(\d+)",
            slot_defines.read_text(encoding="utf-8"),
            re.DOTALL,
        )
        if m:
            return int(m.group(1))
    chip_core_sv = repo_root / "src" / "chip_core.sv"
    if chip_core_sv.is_file():
        m = re.search(r"\bNUM_HV_PADS\s*=\s*(\d+)", chip_core_sv.read_text(encoding="utf-8"))
        if m:
            return int(m.group(1))
    return None


class SignoffError(RuntimeError):
    """Raised when an input file or tool invocation is invalid."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def is_infrastructure_master(name: str) -> bool:
    """Return True if ``name`` is a stdcell, IO ring cell, via, fill, or frame ID cell."""
    if name in FIXED_FRAME_ARTWORK_MASTERS or name in HV_PAD_MASTERS or name in DUMMY_FILL_MASTERS:
        return True
    if name.startswith(("gf180mcu_fd_sc_", "gf180mcu_as_sc_", "gf180mcu_osu_sc_")):
        return True
    if name.startswith(("gf180mcu_fd_io__", "gf180mcu_ocd_io__")):
        return True
    if name.startswith("VIA_") or name.endswith("_FILL"):
        return True
    return False


def find_klt_python() -> Path | None:
    """Locate a Python interpreter equipped with ``klayout.db``."""
    env_py = os.environ.get("KLT_PYTHON")
    candidates = []
    if env_py:
        candidates.append(Path(env_py))
    candidates.append(Path.home() / ".local/share/uv/tools/klayout-tools/bin/python")
    klt_bin = shutil.which("klt")
    if klt_bin:
        resolved = Path(klt_bin).resolve().parent / "python"
        candidates.append(resolved)
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def resolve_golden_mask_bytes(
    golden_mask: Path | None = None,
    slot: str = "1x1",
    repo_root: Path = REPO_ROOT,
) -> tuple[bytes, str]:
    """Load ``mask_<slot>.gds`` from explicit path or local precheck git cache."""
    if golden_mask is not None:
        if not golden_mask.is_file():
            raise SignoffError(f"Golden mask file not found: {golden_mask}")
        return golden_mask.read_bytes(), str(golden_mask)

    toolchain_file = repo_root / "layout" / "toolchain.json"
    precheck_commit = "2b68a0be44a27d319cd87eb17259a815968503af"
    if toolchain_file.is_file():
        tc = json.loads(toolchain_file.read_text(encoding="utf-8"))
        precheck_commit = (
            tc.get("wafer_space", {}).get("precheck", {}).get("commit", precheck_commit)
        )

    search_roots = [repo_root]
    git_common = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
    )
    if git_common.returncode == 0:
        common_path = Path(git_common.stdout.strip())
        if not common_path.is_absolute():
            common_path = (repo_root / common_path).resolve()
        search_roots.append(common_path.parent)

    rel_asset = f"assets/golden_masks/mask_{slot}.gds"
    for root in search_roots:
        direct = root / "layout" / "vendor" / "precheck" / rel_asset
        if direct.is_file():
            return direct.read_bytes(), str(direct)
        upstream_git = root / "layout" / "_work" / "upstream" / "gf180mcu-precheck"
        if (upstream_git / ".git").exists():
            proc = subprocess.run(
                ["git", "-C", str(upstream_git), "show", f"{precheck_commit}:{rel_asset}"],
                capture_output=True,
            )
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout, f"{upstream_git}@{precheck_commit[:12]}:{rel_asset}"

    raise SignoffError(
        f"Could not locate golden mask mask_{slot}.gds; pass --golden-mask PATH"
    )


def load_run3_pad_contract(repo_root: Path = REPO_ROOT) -> dict[tuple[str, int], dict[str, Any]]:
    """Read ``floorplan/pads.csv`` keyed by ``(side, order)``."""
    pads_csv = repo_root / "floorplan" / "pads.csv"
    if not pads_csv.is_file():
        return {}
    by_pos: dict[tuple[str, int], dict[str, Any]] = {}
    with pads_csv.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            side = row["side"].strip()
            order = int(row["order"].strip())
            by_pos[(side, order)] = {
                "side": side,
                "order": order,
                "template_instance": row["template_instance"].strip(),
                "template_type": row["template_type"].strip(),
                "owner": row["owner"].strip(),
                "net": row["net"].strip(),
                "voltage_class": row["voltage_class"].strip(),
            }
    return by_pos


# ---------------------------------------------------------------------------
# LEF MACRO / PIN parser (stdlib only)
# ---------------------------------------------------------------------------


@dataclass
class LefPinPort:
    layer: str
    rect_um: tuple[float, float, float, float]


@dataclass
class LefMacro:
    name: str
    size_um: tuple[float, float]
    pins: dict[str, list[LefPinPort]] = field(default_factory=dict)
    pin_use: dict[str, str] = field(default_factory=dict)


def parse_lef_macros(lef_text: str) -> dict[str, LefMacro]:
    """Parse ``MACRO ... END <macro>`` pin port rectangles from a LEF file."""
    macros: dict[str, LefMacro] = {}
    macro_re = re.compile(r"^\s*MACRO\s+(\S+)\s*$(.*?)^\s*END\s+\1\b", re.M | re.S)
    size_re = re.compile(r"\bSIZE\s+([\d.+-]+)\s+BY\s+([\d.+-]+)\s*;")
    pin_re = re.compile(r"^\s*PIN\s+(\S+)\s*$(.*?)^\s*END\s+\1\b", re.M | re.S)
    use_re = re.compile(r"\bUSE\s+(\S+)\s*;")
    port_re = re.compile(r"\bPORT\b(.*?)\bEND\b", re.S)

    for m in macro_re.finditer(lef_text):
        mname, mbody = m.group(1), m.group(2)
        sm = size_re.search(mbody)
        size = (float(sm.group(1)), float(sm.group(2))) if sm else (0.0, 0.0)
        macro = LefMacro(name=mname, size_um=size)
        for pm in pin_re.finditer(mbody):
            pname, pbody = pm.group(1), pm.group(2)
            um = use_re.search(pbody)
            if um:
                macro.pin_use[pname] = um.group(1).upper()
            ports: list[LefPinPort] = []
            for port_m in port_re.finditer(pbody):
                cur_layer: str | None = None
                for token_line in port_m.group(1).splitlines():
                    line = token_line.strip()
                    lm = re.match(r"^LAYER\s+(\S+)\s*;", line)
                    if lm:
                        cur_layer = lm.group(1)
                        continue
                    rm = re.match(
                        r"^RECT\s+([\d.+-]+)\s+([\d.+-]+)\s+([\d.+-]+)\s+([\d.+-]+)\s*;",
                        line,
                    )
                    if rm and cur_layer:
                        ports.append(
                            LefPinPort(
                                layer=cur_layer,
                                rect_um=(
                                    float(rm.group(1)),
                                    float(rm.group(2)),
                                    float(rm.group(3)),
                                    float(rm.group(4)),
                                ),
                            )
                        )
            macro.pins[pname] = ports
        macros[mname] = macro
    return macros


# ---------------------------------------------------------------------------
# Structural Verilog (.pnl.v) -> Transistor-Level CDL/SPICE Assembler & Faults
# ---------------------------------------------------------------------------


def parse_spice_subckt_headers(spice_text: str) -> dict[str, list[str]]:
    """Return ``{subckt_name: [pin1, pin2, ...]}`` from a SPICE/CDL file."""
    unfolded_lines: list[str] = []
    for raw_line in spice_text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("*"):
            continue
        if stripped.startswith("+") and unfolded_lines:
            unfolded_lines[-1] += " " + stripped[1:].strip()
        else:
            unfolded_lines.append(stripped)

    headers: dict[str, list[str]] = {}
    for line in unfolded_lines:
        if line.upper().startswith(".SUBCKT "):
            tokens = line.split()
            if len(tokens) >= 2:
                name = tokens[1]
                pins = [tok for tok in tokens[2:] if "=" not in tok]
                headers[name] = pins
    return headers


def _strip_verilog_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    return text


def _tokenize_verilog_expr(expr: str) -> list[str]:
    """Expand a structural Verilog net expression into individual scalar net names."""
    expr = expr.strip()
    if not expr:
        return []
    if expr.startswith("{") and expr.endswith("}"):
        inner = expr[1:-1]
        parts: list[str] = []
        depth = 0
        cur: list[str] = []
        for ch in inner:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            if ch == "," and depth == 0:
                parts.extend(_tokenize_verilog_expr("".join(cur)))
                cur = []
            else:
                cur.append(ch)
        if cur:
            parts.extend(_tokenize_verilog_expr("".join(cur)))
        return parts

    # Escaped identifier: \foo[0].bar  or \foo[0]
    if expr.startswith("\\"):
        parts_ws = expr.split(None, 1)
        ident = parts_ws[0][1:]
        rest = parts_ws[1].strip() if len(parts_ws) > 1 else ""
        if rest.startswith("[") and rest.endswith("]"):
            return [f"{ident}{rest}"]
        return [ident]

    # Vector part-select: bus[msb:lsb]
    m_range = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_$]*)\s*\[\s*(\d+)\s*:\s*(\d+)\s*\]", expr)
    if m_range:
        base, hi, lo = m_range.group(1), int(m_range.group(2)), int(m_range.group(3))
        step = -1 if hi >= lo else 1
        return [f"{base}[{idx}]" for idx in range(hi, lo + step, step)]

    # Scalar bit-select: bus[idx]
    m_bit = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_$]*)\s*\[\s*(\d+)\s*\]", expr)
    if m_bit:
        return [f"{m_bit.group(1)}[{m_bit.group(2)}]"]

    return [re.sub(r"\s+", "", expr)]


@dataclass
class VerilogInstance:
    master: str
    name: str
    conns: dict[str, list[str]]


@dataclass
class VerilogModule:
    name: str
    ports: list[str]
    vector_ranges: dict[str, tuple[int, int]]
    assigns: list[tuple[str, str]]
    instances: list[VerilogInstance]


def parse_structural_verilog(verilog_text: str) -> dict[str, VerilogModule]:
    """Parse structural gate-level Verilog (``.pnl.v`` / ``.nl.v``) modules."""
    cleaned = _strip_verilog_comments(verilog_text)
    cleaned = re.sub(r"\(\*.*?\*\)", " ", cleaned, flags=re.S)
    modules: dict[str, VerilogModule] = {}

    mod_re = re.compile(r"\bmodule\s+(\S+)\s*\((.*?)\)\s*;(.*?)\bendmodule\b", re.S)
    decl_kw = {
        "input",
        "output",
        "inout",
        "wire",
        "tri",
        "supply0",
        "supply1",
        "assign",
    }

    for mm in mod_re.finditer(cleaned):
        mname = mm.group(1).lstrip("\\")
        port_header = mm.group(2)
        body = mm.group(3)

        vector_ranges: dict[str, tuple[int, int]] = {}
        # Scan port header and body declarations for vector widths
        for decl_src in (port_header, body):
            for dm in re.finditer(
                r"\b(?:input|output|inout|wire)\s+(?:wire\s+)?(?:\[\s*(\d+)\s*:\s*(\d+)\s*\])?\s*([^;()]+)",
                decl_src,
            ):
                if dm.group(1) is not None:
                    msb, lsb = int(dm.group(1)), int(dm.group(2))
                    for raw_id in dm.group(3).split(","):
                        tok = raw_id.strip().split()[-1] if raw_id.strip() else ""
                        tok = tok.lstrip("\\")
                        if tok and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", tok):
                            vector_ranges[tok] = (msb, lsb)

        # Extract ordered ports from header
        ports: list[str] = []
        for raw_item in port_header.split(","):
            item = raw_item.strip()
            if not item:
                continue
            m_vec = re.search(r"\[\s*(\d+)\s*:\s*(\d+)\s*\]\s*(\S+)\s*$", item)
            if m_vec:
                msb, lsb, pname = int(m_vec.group(1)), int(m_vec.group(2)), m_vec.group(3).lstrip("\\")
                vector_ranges[pname] = (msb, lsb)
                step = -1 if msb >= lsb else 1
                ports.extend(f"{pname}[{i}]" for i in range(msb, lsb + step, step))
            else:
                pname = item.split()[-1].lstrip("\\")
                if pname in vector_ranges:
                    msb, lsb = vector_ranges[pname]
                    step = -1 if msb >= lsb else 1
                    ports.extend(f"{pname}[{i}]" for i in range(msb, lsb + step, step))
                else:
                    ports.append(pname)

        assigns: list[tuple[str, str]] = []
        instances: list[VerilogInstance] = []

        # Split body into `;`-terminated statements cleanly
        stmts: list[str] = []
        cur: list[str] = []
        paren_depth = 0
        for ch in body:
            if ch == "(":
                paren_depth += 1
            elif ch == ")":
                paren_depth = max(0, paren_depth - 1)
            if ch == ";" and paren_depth == 0:
                stmt = "".join(cur).strip()
                if stmt:
                    stmts.append(stmt)
                cur = []
            else:
                cur.append(ch)

        for stmt in stmts:
            first_word = stmt.split(None, 1)[0]
            if first_word in decl_kw:
                if first_word == "assign":
                    am = re.match(r"^assign\s+(.+?)\s*=\s*(.+)$", stmt, flags=re.S)
                    if am:
                        lhs_list = _tokenize_verilog_expr(am.group(1))
                        rhs_list = _tokenize_verilog_expr(am.group(2))
                        if len(lhs_list) == len(rhs_list):
                            assigns.extend(zip(lhs_list, rhs_list))
                continue

            # Module instantiation: <master> [#(...)] <inst_name> ( .PORT(EXPR), ... )
            s = stmt
            master_m = re.match(r"^(\\\S+\s+|[A-Za-z_][A-Za-z0-9_$]*)\s*", s)
            if not master_m:
                continue
            master = master_m.group(1).strip().lstrip("\\")
            s = s[master_m.end() :].lstrip()

            # Optional parameter override #( ... )
            if s.startswith("#"):
                s = s[1:].lstrip()
                if s.startswith("("):
                    d = 0
                    idx = 0
                    for idx, ch in enumerate(s):
                        if ch == "(":
                            d += 1
                        elif ch == ")":
                            d -= 1
                            if d == 0:
                                break
                    s = s[idx + 1 :].lstrip()

            inst_m = re.match(r"^(\\\S+\s+|[A-Za-z_][A-Za-z0-9_$]*)\s*\((.*)\)\s*$", s, flags=re.S)
            if not inst_m:
                continue
            inst_name = inst_m.group(1).strip().lstrip("\\")
            conn_body = inst_m.group(2)

            conns: dict[str, list[str]] = {}
            pos = 0
            n = len(conn_body)
            while pos < n:
                dot = conn_body.find(".", pos)
                if dot < 0:
                    break
                pm = re.match(r"\.\s*(\\\S+\s+|[A-Za-z_][A-Za-z0-9_$]*)\s*\(", conn_body[dot:])
                if not pm:
                    pos = dot + 1
                    continue
                pin_name = pm.group(1).strip().lstrip("\\")
                expr_start = dot + pm.end()
                d = 1
                i = expr_start
                while i < n and d > 0:
                    if conn_body[i] == "(":
                        d += 1
                    elif conn_body[i] == ")":
                        d -= 1
                    i += 1
                raw_expr = conn_body[expr_start : i - 1].strip()
                expanded: list[str] = []
                for tok in _tokenize_verilog_expr(raw_expr):
                    if tok in vector_ranges:
                        msb, lsb = vector_ranges[tok]
                        step = -1 if msb >= lsb else 1
                        expanded.extend(f"{tok}[{k}]" for k in range(msb, lsb + step, step))
                    else:
                        expanded.append(tok)
                conns[pin_name] = expanded
                pos = i

            instances.append(VerilogInstance(master=master, name=inst_name, conns=conns))

        modules[mname] = VerilogModule(
            name=mname,
            ports=ports,
            vector_ranges=vector_ranges,
            assigns=assigns,
            instances=instances,
        )
    return modules


def _sanitize_spice_token(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\[\].$]", "_", name)


def assemble_reference_spice(
    verilog_files: list[Path],
    spice_libraries: list[Path],
    macro_spice_files: list[Path] | None = None,
    *,
    top_module: str = "chip_top",
    inline_includes: bool = False,
    break_pin: tuple[str, str] | None = None,
    short_nets: tuple[str, str] | None = None,
) -> str:
    """Assemble a complete transistor-level SPICE/CDL netlist from gate-level Verilog + SPICE/CDL libraries.

    Supports ``break_pin=(inst_name, pin_name)`` open-pin fault injection and
    ``short_nets=(net_a, net_b)`` short-circuit fault injection for LVS negative
    controls.
    """
    macro_spice_files = list(macro_spice_files or [])
    all_spice_files = [*spice_libraries, *macro_spice_files]

    subckt_pins: dict[str, list[str]] = {}
    for sp_path in all_spice_files:
        if not sp_path.is_file():
            raise SignoffError(f"SPICE/CDL file not found: {sp_path}")
        subckt_pins.update(parse_spice_subckt_headers(sp_path.read_text(encoding="utf-8", errors="replace")))

    modules: dict[str, VerilogModule] = {}
    for vf in verilog_files:
        if not vf.is_file():
            raise SignoffError(f"Verilog netlist not found: {vf}")
        modules.update(parse_structural_verilog(vf.read_text(encoding="utf-8")))

    if top_module not in modules:
        raise SignoffError(f"Top module {top_module!r} not found in {[p.name for p in verilog_files]}")

    # Register Verilog module port lists in topological order so sub-modules
    # (e.g. chip_core inside chip_top) resolve cleanly.
    for mname, mod in modules.items():
        subckt_pins[mname] = list(mod.ports)

    lines: list[str] = [
        "* Whole-die transistor-level SPICE reference assembled by scripts/verify_whole_die.py",
        f"* top_module: {top_module}",
    ]
    if break_pin is not None:
        lines.append(f"* FAULT_INJECTION (OPEN): {break_pin[0]}.{break_pin[1]}")
    if short_nets is not None:
        lines.append(f"* FAULT_INJECTION (SHORT): {short_nets[0]} <-> {short_nets[1]}")
    lines.append("")

    for sp_path in all_spice_files:
        if inline_includes:
            lines.append(f"* --- BEGIN INLINE {sp_path.name} ---")
            lines.append(sp_path.read_text(encoding="utf-8", errors="replace").rstrip())
            lines.append(f"* --- END INLINE {sp_path.name} ---")
        else:
            lines.append(f'.INCLUDE "{sp_path.resolve()}"')
    lines.append("")

    # Emit non-top Verilog modules first, then top_module last
    ordered_mods = [m for n, m in modules.items() if n != top_module] + [modules[top_module]]
    broke_target = False

    for mod in ordered_mods:
        # Resolve assign aliases via union-find, preferring top-level port names
        port_rank = {p: idx for idx, p in enumerate(mod.ports)}
        parent: dict[str, str] = {}

        def find(x: str) -> str:
            while parent.get(x, x) != x:
                parent[x] = parent.get(parent[x], parent[x])
                x = parent[x]
            return x

        def union(a: str, b: str) -> None:
            ra, rb = find(a), find(b)
            if ra == rb:
                return
            # Prefer VDD/VSS or declared module ports as canonical net representative
            ka = (0 if ra in ("VDD", "VSS") else (1 if ra in port_rank else 2), port_rank.get(ra, 0), ra)
            kb = (0 if rb in ("VDD", "VSS") else (1 if rb in port_rank else 2), port_rank.get(rb, 0), rb)
            if ka <= kb:
                parent[rb] = ra
            else:
                parent[ra] = rb

        for lhs, rhs in mod.assigns:
            union(lhs, rhs)
        if mod.name == top_module and short_nets is not None:
            a, b = short_nets
            known_nets = set(mod.ports) | {
                n for inst in mod.instances for lst in inst.conns.values() for n in lst
            }
            if a not in known_nets or b not in known_nets:
                raise SignoffError(f"--short-nets {a},{b}: net not present in {top_module}")
            union(a, b)

        canon_ports: list[str] = []
        for p in mod.ports:
            cp = find(p)
            if cp not in canon_ports:
                canon_ports.append(cp)

        lines.append(f".SUBCKT {mod.name} {' '.join(canon_ports)}")
        unconn_counter = 0

        for inst in mod.instances:
            if inst.master in PHYSICAL_ONLY_VERILOG_MASTERS:
                continue
            if inst.master not in subckt_pins:
                raise SignoffError(
                    f"Instance {inst.name!r} in {mod.name} instantiates unknown cell {inst.master!r} "
                    "(missing --include-spice or --macro-spice)"
                )
            expected_pins = subckt_pins[inst.master]

            # Flatten vector ports on child Verilog modules (e.g. chip_core) or scalar pins on leaf cells
            pin_to_net: dict[str, str] = {}
            child_mod = modules.get(inst.master)
            if child_mod is not None:
                for raw_pin, expr_nets in inst.conns.items():
                    if raw_pin in child_mod.vector_ranges:
                        msb, lsb = child_mod.vector_ranges[raw_pin]
                        step = -1 if msb >= lsb else 1
                        bit_pins = [f"{raw_pin}[{i}]" for i in range(msb, lsb + step, step)]
                        if len(bit_pins) != len(expr_nets):
                            raise SignoffError(
                                f"Port width mismatch on {inst.name}.{raw_pin}: "
                                f"expected {len(bit_pins)} bits, got {len(expr_nets)}"
                            )
                        for bp, en in zip(bit_pins, expr_nets):
                            pin_to_net[bp] = find(en)
                    elif expr_nets:
                        pin_to_net[raw_pin] = find(expr_nets[0])
            else:
                for raw_pin, expr_nets in inst.conns.items():
                    if len(expr_nets) == 1:
                        pin_to_net[raw_pin] = find(expr_nets[0])
                    elif len(expr_nets) > 1:
                        for idx, en in enumerate(expr_nets):
                            pin_to_net[f"{raw_pin}[{idx}]"] = find(en)

            ordered_nets: list[str] = []
            for pin in expected_pins:
                if break_pin is not None and inst.name == break_pin[0] and pin == break_pin[1]:
                    if pin not in pin_to_net:
                        raise SignoffError(
                            f"--break-pin {break_pin[0]}.{break_pin[1]} targets an already unconnected pin"
                        )
                    broke_target = True
                    fault_net = f"__open_fault_{_sanitize_spice_token(inst.name)}_{_sanitize_spice_token(pin)}"
                    ordered_nets.append(fault_net)
                    continue

                net = pin_to_net.get(pin)
                if net is None:
                    # Implicit PG fallback ONLY for standard cells if omitted in non-powered netlist
                    if pin in ("VDD", "VPWR"):
                        net = find("VDD")
                    elif pin in ("VSS", "VGND", "VNB", "VPB"):
                        net = find("VDD" if pin == "VPB" else "VSS")
                    else:
                        unconn_counter += 1
                        net = f"__unconn_{_sanitize_spice_token(inst.name)}_{_sanitize_spice_token(pin)}_{unconn_counter}"
                ordered_nets.append(net)

            inst_tok = _sanitize_spice_token(inst.name)
            lines.append(f"X{inst_tok} {' '.join(ordered_nets)} {inst.master}")

        lines.append(f".ENDS {mod.name}")
        lines.append("")

    if break_pin is not None and not broke_target:
        raise SignoffError(f"--break-pin {break_pin[0]}.{break_pin[1]} matched no placed instance/pin")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# KLayout Physical & Transistor-Level Signoff Checks
# ---------------------------------------------------------------------------


def check_cob_pad_mask(
    ly: "db.Layout",
    top: "db.Cell",
    *,
    mask_bytes: bytes,
    mask_source: str,
    core_area_um: tuple[float, float, float, float] = DEFAULT_CORE_AREA_UM,
    expected_pad_count: int = 74,
) -> dict[str, Any]:
    """Verify 0.000 nm^2 symmetric XOR on layer 37/0 against golden ``mask_1x1.gds``."""
    import klayout.db as db

    with tempfile.NamedTemporaryFile(suffix=".gds") as tf:
        tf.write(mask_bytes)
        tf.flush()
        mly = db.Layout()
        mly.read(tf.name)

    mtop = mly.top_cell()
    die_li = ly.find_layer(*LAYER_PAD)
    mask_li = mly.find_layer(*LAYER_PAD)

    die_pad = db.Region(top.begin_shapes_rec(die_li)).merged() if die_li is not None and die_li >= 0 else db.Region()
    mask_pad = db.Region(mtop.begin_shapes_rec(mask_li)).merged() if mask_li is not None and mask_li >= 0 else db.Region()

    xor_reg = (die_pad ^ mask_pad).merged()
    scale_nm = round(ly.dbu * 1000.0, 6)
    core_box = db.Box(
        int(round(core_area_um[0] / ly.dbu)),
        int(round(core_area_um[1] / ly.dbu)),
        int(round(core_area_um[2] / ly.dbu)),
        int(round(core_area_um[3] / ly.dbu)),
    )
    core_spurious = (die_pad & db.Region(core_box)).merged()

    pad_60_dbu = int(round(60.0 / ly.dbu))
    outer_openings = 0
    non_bondpad_shapes = 0
    for poly in die_pad.each():
        b = poly.bbox()
        if b.width() == pad_60_dbu and b.height() == pad_60_dbu and poly.area() == pad_60_dbu * pad_60_dbu:
            outer_openings += 1
        else:
            non_bondpad_shapes += 1

    errors: list[str] = []
    if not xor_reg.is_empty():
        errors.append(
            f"37/0 symmetric XOR against {mask_source} is non-empty: "
            f"{xor_reg.count()} polygon(s), area={xor_reg.area() * (scale_nm ** 2):.3f} nm^2"
        )
    if outer_openings != expected_pad_count:
        errors.append(
            f"Expected {expected_pad_count} 60x60 um outer 37/0 COB openings, found {outer_openings}"
        )
    if not core_spurious.is_empty():
        errors.append(
            f"Found {core_spurious.count()} spurious 37/0 opening(s) inside CORE_AREA {core_area_um}"
        )

    return {
        "passed": len(errors) == 0,
        "golden_mask_source": mask_source,
        "golden_mask_sha256": sha256_bytes(mask_bytes),
        "die_37_0_polygons": die_pad.count(),
        "mask_37_0_polygons": mask_pad.count(),
        "outer_60x60_pad_openings": outer_openings,
        "sealring_37_0_shapes": non_bondpad_shapes,
        "core_spurious_37_0_openings": core_spurious.count(),
        "xor_polygons": xor_reg.count(),
        "xor_area_nm2": float(xor_reg.area() * (scale_nm ** 2)),
        "errors": errors,
    }


def _classify_pad_ring_side(
    bbox_um: tuple[float, float, float, float],
    die_area_um: tuple[float, float, float, float],
) -> tuple[str, float]:
    """Classify an IO pad cell instance into ``(side, sort_coord_um)`` matching ``pads.csv`` order."""
    x0, y0, x1, y1 = bbox_um
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    dx0, dy0, dx1, dy1 = die_area_um
    dists = {
        "south": cy - dy0,
        "north": dy1 - cy,
        "west": cx - dx0,
        "east": dx1 - cx,
    }
    side = min(dists, key=dists.__getitem__)
    # Verify sort direction against slot_1x1.yaml / pads.csv:
    # - south 1..17: left -> right (increasing cx: 526 -> 3406)
    # - east 1..20: bottom -> top (increasing cy: 556.5 -> 4565.5)
    # - north 1..17: left -> right (increasing cx: 526 -> 3406; note analog[1]=S1 is at x=526, north 1!)
    # - west 1..20: bottom -> top (increasing cy: 556.5 -> 4565.5; note dvdd_pads[5] is at y=556.5, west 1!)
    key = cx if side in ("south", "north") else cy
    return side, key


def check_beol_continuity_and_macros(
    ly: "db.Layout",
    top: "db.Cell",
    *,
    core_area_um: tuple[float, float, float, float] = DEFAULT_CORE_AREA_UM,
    die_area_um: tuple[float, float, float, float] = DEFAULT_DIE_AREA_UM,
    expected_pad_count: int = 74,
    expected_power_pad_count: int = 18,
    expected_hv_pad_count: int | None = None,
    use_run3_pad_contract: bool = True,
    require_vpp_dw2ps: bool = False,
    require_hv_in_core: bool = False,
    macro_lefs: list[Path] | None = None,
    explicit_macros: set[str] | None = None,
    allow_unconnected_pins: set[str] | None = None,
    threads: int = 8,
) -> dict[str, Any]:
    """Run KLayout ``LayoutToNetlist`` BEOL continuity, pad isolation, and core macro audit."""
    import klayout.db as db

    allow_unconnected_pins = set(allow_unconnected_pins or set())
    if use_run3_pad_contract:
        allow_unconnected_pins |= RUN3_RF_CHAR_UNCONNECTED_PROBE_PINS
    explicit_macros = set(explicit_macros or set())
    lef_macros: dict[str, LefMacro] = {}
    for lef_path in macro_lefs or []:
        lef_macros.update(parse_lef_macros(lef_path.read_text(encoding="utf-8")))

    exclude_indices = [
        ly.cell(name).cell_index()
        for name in DUMMY_FILL_MASTERS
        if ly.cell(name) is not None
    ]
    rsi = db.RecursiveShapeIterator(ly, top, [])
    if exclude_indices:
        rsi.unselect_cells(exclude_indices)

    l2n = db.LayoutToNetlist(rsi)
    l2n.threads = threads

    beol_all = (*BEOL_METAL_LAYERS, *(v for _, v, _ in BEOL_VIA_STACK), LAYER_PAD)
    raw_cl = {ld: l2n.make_layer(ly.layer(*ld), f"R{ld[0]}_{ld[1]}") for ld in beol_all}
    fusetop_reg = l2n.make_layer(ly.layer(75, 0), "L75_0_fusetop")
    res_mk_reg = l2n.make_layer(ly.layer(110, 5), "L110_5_res_mk")
    metal_res_mk_by_layer = {
        (34, 0): l2n.make_layer(ly.layer(110, 11), "L110_11_m1_res"),
        (36, 0): l2n.make_layer(ly.layer(110, 12), "L110_12_m2_res"),
        (42, 0): l2n.make_layer(ly.layer(110, 13), "L110_13_m3_res"),
        (46, 0): l2n.make_layer(ly.layer(110, 14), "L110_14_m4_res"),
        (81, 0): l2n.make_layer(ly.layer(110, 15), "L110_15_m5_res"),
    }
    top_m5_lbl = l2n.make_text_layer(ly.layer(81, 10), "L81_10")

    # Match GF180D LVS extraction: Via4 over FuseTop (75/0) lands on Option-B MIM top plate
    # (not Metal4 bottom plate), and RES_MK (110/5) + METAL1..5_RES (110/11..15) split metal resistors.
    cl = dict(raw_cl)
    cl[(41, 0)] = raw_cl[(41, 0)] - fusetop_reg
    l2n.register(cl[(41, 0)], "L41_0")
    for m_ld in BEOL_METAL_LAYERS:
        cl[m_ld] = (raw_cl[m_ld] - res_mk_reg) - metal_res_mk_by_layer[m_ld]
        l2n.register(cl[m_ld], f"L{m_ld[0]}_{m_ld[1]}")

    for reg in cl.values():
        l2n.connect(reg)
    for lo, via, hi in BEOL_VIA_STACK:
        l2n.connect(cl[lo], cl[via])
        l2n.connect(cl[via], cl[hi])
    l2n.connect(cl[(81, 0)], cl[LAYER_PAD])
    l2n.connect(cl[(81, 0)], top_m5_lbl)
    l2n.extract_netlist()

    dbu = ly.dbu
    core_box = db.Box(
        int(round(core_area_um[0] / dbu)),
        int(round(core_area_um[1] / dbu)),
        int(round(core_area_um[2] / dbu)),
        int(round(core_area_um[3] / dbu)),
    )
    core_reg = db.Region(core_box)

    errors: list[str] = []

    # 1. Discover all placed IO pad cells (those carrying a 60x60 um 37/0 opening) & core macros
    pad_li = ly.find_layer(*LAYER_PAD)
    pad_60_dbu = int(round(60.0 / dbu))
    pad_masters_with_opening: set[str] = set()
    for cell in ly.each_cell():
        if pad_li is not None and pad_li >= 0:
            reg = db.Region(cell.shapes(pad_li)).merged()
            for p in reg.each():
                b = p.bbox()
                if b.width() == pad_60_dbu and b.height() == pad_60_dbu:
                    pad_masters_with_opening.add(cell.name)

    # Map subcell -> pad master propagation (e.g. 5LM_METAL_RAIL_PAD_60 inside pad cell)
    io_pad_instances: list[dict[str, Any]] = []
    core_macro_instances: list[tuple["db.Instance", str, "db.Box"]] = []
    frame_artwork_found: list[str] = []

    for inst in top.each_inst():
        cname = inst.cell.name
        ibbox = inst.bbox()
        if cname in FIXED_FRAME_ARTWORK_MASTERS and cname not in explicit_macros:
            frame_artwork_found.append(cname)
            continue

        has_pad_37 = False
        if pad_li is not None and pad_li >= 0:
            c_pad = db.Region(inst.cell.begin_shapes_rec(pad_li)).merged()
            for p in c_pad.each():
                b = p.bbox()
                if b.width() == pad_60_dbu and b.height() == pad_60_dbu:
                    has_pad_37 = True
                    break

        if has_pad_37 and cname not in explicit_macros:
            # Find transformed 60x60 Pad center for M5 bondpad probing
            local_pad_box = db.Region(inst.cell.begin_shapes_rec(pad_li)).bbox()
            global_pad_box = inst.trans * local_pad_box
            pad_center_dpt = db.DPoint(
                global_pad_box.center().x * dbu,
                global_pad_box.center().y * dbu,
            )
            bbox_um = (
                ibbox.left * dbu,
                ibbox.bottom * dbu,
                ibbox.right * dbu,
                ibbox.top * dbu,
            )
            side, sort_coord = _classify_pad_ring_side(bbox_um, die_area_um)
            io_pad_instances.append(
                {
                    "inst": inst,
                    "master": cname,
                    "bbox_dbu": ibbox,
                    "bbox_um": bbox_um,
                    "pad_center_dpt": pad_center_dpt,
                    "side": side,
                    "sort_coord": sort_coord,
                }
            )
        elif cname in explicit_macros or not is_infrastructure_master(cname):
            core_macro_instances.append((inst, cname, ibbox))

    if len(io_pad_instances) != expected_pad_count:
        errors.append(
            f"Expected {expected_pad_count} placed COB pad instances on {top.name}, found {len(io_pad_instances)}"
        )

    # Number pads along each side (1-based order matching floorplan/pads.csv)
    by_side: dict[str, list[dict[str, Any]]] = {"south": [], "east": [], "north": [], "west": []}
    for entry in io_pad_instances:
        by_side[entry["side"]].append(entry)
    for side, items in by_side.items():
        items.sort(key=lambda e: e["sort_coord"])
        for idx, entry in enumerate(items, start=1):
            entry["order"] = idx

    # Match top-level (81, 10) labels to placed pads
    top_lbl_li = ly.find_layer(81, 10)
    top_labels: list[tuple[str, "db.Point"]] = []
    if top_lbl_li is not None and top_lbl_li >= 0:
        for s in top.shapes(top_lbl_li).each():
            if s.is_text():
                top_labels.append((s.text.string, db.Point(s.text.trans.disp.x, s.text.trans.disp.y)))

    pad_contract = load_run3_pad_contract(REPO_ROOT) if use_run3_pad_contract else {}

    # Cache cluster -> reaches_core_area
    cluster_in_core: dict[int, bool] = {}

    def net_reaches_core(net: "db.Net | None") -> bool:
        if net is None:
            return False
        net_cir = net.circuit()
        if net_cir is None or net_cir.name != top.name:
            return False
        cid = net.cluster_id
        if cid not in cluster_in_core:
            hit = False
            for ld in ((42, 0), (46, 0), (36, 0), (34, 0), (81, 0)):
                sh = l2n.shapes_of_net(net, cl[ld], True)
                if not (sh & core_reg).is_empty():
                    hit = True
                    break
            cluster_in_core[cid] = hit
        return cluster_in_core[cid]

    # Probe every pad's bondpad cluster + core-facing boundary pins
    vdd_pads: list[dict[str, Any]] = []
    vss_pads: list[dict[str, Any]] = []
    hv_pads: list[dict[str, Any]] = []
    north_guarded_pads: list[dict[str, Any]] = []
    non_pg_pads: list[dict[str, Any]] = []
    digital_control_checks = 0

    for entry in sorted(io_pad_instances, key=lambda e: (e["side"], e["order"])):
        inst = entry["inst"]
        master = entry["master"]
        ibbox = entry["bbox_dbu"]
        side, order = entry["side"], entry["order"]
        contract_row = pad_contract.get((side, order), {})

        matched_labels = [txt for txt, pt in top_labels if ibbox.contains(pt)]
        label = matched_labels[0] if matched_labels else contract_row.get("net", f"{side}_{order}")
        entry["label"] = label
        entry["logical_net"] = contract_row.get("net", "")
        entry["voltage_class"] = contract_row.get("voltage_class", "")

        pad_net = l2n.probe_net(cl[(81, 0)], entry["pad_center_dpt"])
        cid = pad_net.cluster_id if pad_net is not None else None
        entry["cluster_id"] = cid
        if cid is None:
            errors.append(f"Pad {side} {order} ({master}, {label}) has no Metal5 BEOL net under bondpad")
            continue

        # Classify power/ground vs non-PG
        is_vdd_pad = master.endswith(("__dvdd", "__vdd")) or label in SUPPLY_VDD_NAMES or contract_row.get("net") in ("VDD", "DVDD")
        is_vss_pad = master.endswith(("__dvss", "__vss")) or label in SUPPLY_VSS_NAMES or contract_row.get("net") in ("VSS", "DVSS")

        if is_vdd_pad:
            vdd_pads.append(entry)
        elif is_vss_pad:
            vss_pads.append(entry)
        else:
            non_pg_pads.append(entry)

        # Check HV pads (bare_hv_pad and vpp_hv_pad_dw2ps)
        if master in HV_PAD_MASTERS:
            # Verify core-facing Metal2 PAD trunk at local y = 349.5 um reaches same cluster as bondpad!
            core_exit_global = inst.trans * db.Point(27970, 349500)
            exit_net = l2n.probe_net(cl[(36, 0)], db.DPoint(core_exit_global.x * dbu, core_exit_global.y * dbu))
            exit_cid = exit_net.cluster_id if exit_net is not None else None
            entry["core_pin_continuous"] = exit_cid == cid
            entry["reaches_core_area"] = net_reaches_core(pad_net)
            if exit_cid != cid:
                errors.append(
                    f"HV pad {side} {order} ({master}, {label}) bondpad cluster {cid} "
                    f"is disconnected from its core-facing Metal2 PIN PAD ({exit_cid})"
                )
            if require_hv_in_core and not entry["reaches_core_area"]:
                errors.append(
                    f"HV pad {side} {order} ({master}, {label}) does not enter CORE_AREA"
                )
            hv_pads.append(entry)

        # Check North guarded bus pads (low_current_sense in pads.csv, or north asig_5p0 pads)
        is_guarded = (
            contract_row.get("voltage_class") == "low_current_sense"
            or (not pad_contract and side == "north" and master.endswith("asig_5p0"))
        )
        if is_guarded:
            core_exit_global = inst.trans * db.Point(27970, 349500)
            exit_net = l2n.probe_net(cl[(36, 0)], db.DPoint(core_exit_global.x * dbu, core_exit_global.y * dbu))
            exit_cid = exit_net.cluster_id if exit_net is not None else None
            entry["core_pin_continuous"] = exit_cid == cid
            if exit_cid != cid:
                errors.append(
                    f"North guarded pad {side} {order} ({entry['logical_net'] or label}) "
                    f"bondpad cluster {cid} is disconnected from core-facing Metal2 pin ({exit_cid})"
                )
            north_guarded_pads.append(entry)

        # Check digital IO buffer core-facing control/data pins on Metal2 (36/10)
        m2_lbl_li = ly.find_layer(36, 10)
        if m2_lbl_li is not None and m2_lbl_li >= 0 and master.endswith(("__in_s", "__in_c", "__bi_24t")):
            seen_pins: set[str] = set()
            for s in inst.cell.shapes(m2_lbl_li).each():
                if not s.is_text():
                    continue
                pname = s.text.string
                if pname in seen_pins or pname in ("PAD", "ASIG5V") or pname in SUPPLY_VDD_NAMES or pname in SUPPLY_VSS_NAMES:
                    continue
                seen_pins.add(pname)
                # Y is the pad's receiver output: required on active input/SPI receiver pads,
                # optional on unassigned spare pads or output-only bi_24t pads.
                if pname == "Y":
                    if contract_row.get("owner") == "spare":
                        continue
                    if master.endswith("__bi_24t") and contract_row.get("net") not in (
                        "SPI_SCLK",
                        "SPI_MOSI",
                        "CS_N_AUX",
                        "CS_N_SEL",
                        "CS_N_AF",
                        "CS_N_EF",
                        "CS_N_RF",
                    ):
                        continue
                g_pt = inst.trans * db.Point(s.text.trans.disp.x, s.text.trans.disp.y)
                p_net = l2n.probe_net(cl[(36, 0)], db.DPoint(g_pt.x * dbu, g_pt.y * dbu))
                digital_control_checks += 1
                if not net_reaches_core(p_net):
                    errors.append(
                        f"Digital pad {side} {order} ({master}, {entry['logical_net'] or label}) "
                        f"core-facing pin {pname} does not connect into CORE_AREA"
                    )

    # 2. Power/Ground Verification (18 pads, unified VDD & VSS core rings, 0 VDD-to-VSS short)
    total_pg = len(vdd_pads) + len(vss_pads)
    if total_pg != expected_power_pad_count:
        errors.append(
            f"Expected {expected_power_pad_count} power/ground pads, found {total_pg} "
            f"(VDD={len(vdd_pads)}, VSS={len(vss_pads)})"
        )

    vdd_clusters = {e["cluster_id"] for e in vdd_pads}
    vss_clusters = {e["cluster_id"] for e in vss_pads}
    if len(vdd_clusters) != 1:
        errors.append(f"VDD/DVDD pads split across {len(vdd_clusters)} disconnected clusters: {sorted(vdd_clusters)}")
    if len(vss_clusters) != 1:
        errors.append(f"VSS/DVSS pads split across {len(vss_clusters)} disconnected clusters: {sorted(vss_clusters)}")
    if vdd_clusters & vss_clusters:
        errors.append(f"CRITICAL SHORT: VDD and VSS share BEOL cluster(s) {sorted(vdd_clusters & vss_clusters)}!")

    vdd_cid = next(iter(vdd_clusters), None)
    vss_cid = next(iter(vss_clusters), None)
    if vdd_pads:
        vdd_net_obj = l2n.probe_net(cl[(81, 0)], vdd_pads[0]["pad_center_dpt"])
        if not net_reaches_core(vdd_net_obj):
            errors.append("VDD pad ring does not connect into CORE_AREA power grid")
    if vss_pads:
        vss_net_obj = l2n.probe_net(cl[(81, 0)], vss_pads[0]["pad_center_dpt"])
        if not net_reaches_core(vss_net_obj):
            errors.append("VSS pad ring does not connect into CORE_AREA ground grid")

    # 3. Signal / HV / Guarded Pad Isolation Verification
    cluster_to_pads: dict[int, list[str]] = {}
    for entry in non_pg_pads:
        cid = entry["cluster_id"]
        tag = f"{entry['side']} {entry['order']} ({entry['logical_net'] or entry['label']})"
        cluster_to_pads.setdefault(cid, []).append(tag)
        if cid == vdd_cid:
            errors.append(f"Non-power pad {tag} is SHORTED to VDD!")
        if cid == vss_cid:
            errors.append(f"Non-power pad {tag} is SHORTED to VSS!")

    for cid, tags in cluster_to_pads.items():
        if len(tags) > 1:
            errors.append(f"Pad-to-pad BEOL short on cluster {cid} between: {', '.join(tags)}")

    # Explicit HV pad & VPP dw2ps diode checks
    if expected_hv_pad_count is not None and len(hv_pads) != expected_hv_pad_count:
        errors.append(f"Expected {expected_hv_pad_count} bare/diode HV pads, found {len(hv_pads)}")
    elif not hv_pads and expected_pad_count == 74 and use_run3_pad_contract:
        errors.append("Expected >= 1 bare/diode HV pad on Run 3 74-pad frame, found 0")

    vpp_dw2ps_present = False
    dn_li = ly.find_layer(*LAYER_DNWELL)
    wdm_li = ly.find_layer(*LAYER_WELL_DIODE_MK)
    for entry in hv_pads:
        cell = entry["inst"].cell
        has_dn = dn_li is not None and dn_li >= 0 and not db.Region(cell.begin_shapes_rec(dn_li)).is_empty()
        has_wdm = wdm_li is not None and wdm_li >= 0 and not db.Region(cell.begin_shapes_rec(wdm_li)).is_empty()
        if entry["side"] == "east" and entry["order"] == 3:
            if entry["master"] == "gf180mcu_ws_ip__vpp_hv_pad_dw2ps":
                vpp_dw2ps_present = True
                if not (has_dn and has_wdm):
                    errors.append("east 3 (VPP) uses vpp_hv_pad_dw2ps but is missing DNWELL (12/0) or WELL_DIODE_MK (153/51)")
            elif require_vpp_dw2ps:
                errors.append(f"east 3 (VPP) uses {entry['master']}, expected gf180mcu_ws_ip__vpp_hv_pad_dw2ps")
        if entry["side"] == "east" and entry["order"] == 12:
            if entry["master"] != "gf180mcu_ws_ip__bare_hv_pad" or has_dn or has_wdm:
                errors.append(
                    f"east 12 (PUMP_OUT) must remain bare_hv_pad without dw2ps diode (gf180-charge-pump#293), found {entry['master']}"
                )

    if use_run3_pad_contract and expected_pad_count == 74 and len(north_guarded_pads) != 9:
        errors.append(f"Expected 9 North guarded bus pads (F1..S4, GUARD), found {len(north_guarded_pads)}")
    guarded_clusters = {e["cluster_id"] for e in north_guarded_pads}
    if len(guarded_clusters) != len(north_guarded_pads):
        errors.append(
            f"North guarded bus pads are not mutually isolated: "
            f"{len(guarded_clusters)} clusters across {len(north_guarded_pads)} pads"
        )

    # 4. Placed Core Macro Containment, Zero Overlap & Boundary Pin Continuity Audit
    macro_reports: list[dict[str, Any]] = []
    for idx_a, (inst_a, cname_a, box_a) in enumerate(core_macro_instances):
        inst_tag_a = f"{cname_a}@{box_a.left * dbu:.3f},{box_a.bottom * dbu:.3f}"
        inside_core = box_a.inside(core_box)
        if not inside_core:
            errors.append(
                f"Core macro {inst_tag_a} bbox ({box_a.left * dbu:.3f}, {box_a.bottom * dbu:.3f}, "
                f"{box_a.right * dbu:.3f}, {box_a.top * dbu:.3f}) violates CORE_AREA {core_area_um}"
            )

        for idx_b in range(idx_a + 1, len(core_macro_instances)):
            _, cname_b, box_b = core_macro_instances[idx_b]
            if box_a.overlaps(box_b):
                inter = box_a & box_b
                if inter.width() > 0 and inter.height() > 0:
                    errors.append(
                        f"Macro-to-macro overlap between {inst_tag_a} and "
                        f"{cname_b}@{box_b.left * dbu:.3f},{box_b.bottom * dbu:.3f}: "
                        f"area={inter.area() * (dbu ** 2):.3f} um^2"
                    )

        # Gather boundary pins from LEF (if provided) and in-cell GDS pin labels
        pin_probes: dict[str, list[tuple[tuple[int, int], "db.DPoint"]]] = {}
        if cname_a in lef_macros:
            for pname, ports in lef_macros[cname_a].pins.items():
                for port in ports:
                    ld = LEF_LAYER_TO_GDS.get(port.layer)
                    if ld is None:
                        continue
                    cx_dbu = int(round(0.5 * (port.rect_um[0] + port.rect_um[2]) / dbu))
                    cy_dbu = int(round(0.5 * (port.rect_um[1] + port.rect_um[3]) / dbu))
                    gpt = inst_a.trans * db.Point(cx_dbu, cy_dbu)
                    pin_probes.setdefault(pname, []).append((ld, db.DPoint(gpt.x * dbu, gpt.y * dbu)))

        for lbl_ld in PIN_LABEL_LAYERS:
            li = ly.find_layer(*lbl_ld)
            if li is None or li < 0:
                continue
            metal_ld = (lbl_ld[0], 0)
            for s in inst_a.cell.shapes(li).each():
                if s.is_text():
                    pname = s.text.string
                    gpt = inst_a.trans * db.Point(s.text.trans.disp.x, s.text.trans.disp.y)
                    pin_probes.setdefault(pname, []).append((metal_ld, db.DPoint(gpt.x * dbu, gpt.y * dbu)))

        if not pin_probes:
            errors.append(f"Placed core macro {inst_tag_a} exposes 0 pin labels and has no --macro-lef entry")

        macro_reg = db.Region(box_a)
        pin_statuses: dict[str, str] = {}
        for pname, probes in sorted(pin_probes.items()):
            waiver_keys = {f"{cname_a}.{pname}", f"*.{pname}", pname}
            if waiver_keys & allow_unconnected_pins:
                pin_statuses[pname] = "waived"
                continue

            probed_net = None
            probed_ld = None
            for m_ld, dpt in probes:
                probed_net = l2n.probe_net(cl[m_ld], dpt)
                if probed_net is not None:
                    probed_ld = m_ld
                    break

            if probed_net is None:
                errors.append(f"Core macro {inst_tag_a} pin {pname!r} sits on no BEOL metal")
                pin_statuses[pname] = "missing_metal"
                continue

            pcid = probed_net.cluster_id
            if pname in SUPPLY_VDD_NAMES:
                if pcid != vdd_cid:
                    errors.append(f"Core macro {inst_tag_a} power pin {pname!r} is NOT connected to chip VDD ring")
                    pin_statuses[pname] = "disconnected_vdd"
                else:
                    pin_statuses[pname] = "connected_vdd"
                continue
            if pname in SUPPLY_VSS_NAMES:
                if pcid != vss_cid:
                    errors.append(f"Core macro {inst_tag_a} ground pin {pname!r} is NOT connected to chip VSS ring")
                    pin_statuses[pname] = "disconnected_vss"
                else:
                    pin_statuses[pname] = "connected_vss"
                continue

            # Signal / analog / HV pin must promote to a top-level net in `top` AND
            # connect to routing extending OUTSIDE the macro's bounding box!
            routed_outside = False
            net_cir = probed_net.circuit()
            if net_cir is not None and net_cir.name == top.name:
                check_layers = [probed_ld] + [ld for ld in BEOL_METAL_LAYERS if ld != probed_ld]
                for ld in check_layers:
                    if ld is None:
                        continue
                    ext_shapes = l2n.shapes_of_net(probed_net, cl[ld], True) - macro_reg
                    if not ext_shapes.is_empty():
                        routed_outside = True
                        break
            if not routed_outside:
                errors.append(
                    f"Core macro {inst_tag_a} boundary pin {pname!r} is unrouted/disconnected outside macro bbox"
                )
                pin_statuses[pname] = "unrouted"
            else:
                pin_statuses[pname] = "routed"

        macro_reports.append(
            {
                "master": cname_a,
                "bbox_um": [
                    round(box_a.left * dbu, 3),
                    round(box_a.bottom * dbu, 3),
                    round(box_a.right * dbu, 3),
                    round(box_a.top * dbu, 3),
                ],
                "inside_core_area": inside_core,
                "pin_count": len(pin_probes),
                "pins": pin_statuses,
            }
        )

    return {
        "passed": len(errors) == 0,
        "total_beol_nets": sum(1 for _ in l2n.netlist().circuit_by_name(top.name).each_net()),
        "placed_pad_count": len(io_pad_instances),
        "power_pads": {
            "vdd_pad_count": len(vdd_pads),
            "vss_pad_count": len(vss_pads),
            "vdd_cluster_id": vdd_cid,
            "vss_cluster_id": vss_cid,
            "vdd_vss_short": bool(vdd_clusters & vss_clusters),
        },
        "hv_pads": {
            "count": len(hv_pads),
            "vpp_east3_dw2ps_present": vpp_dw2ps_present,
            "pads": [
                {
                    "side": e["side"],
                    "order": e["order"],
                    "master": e["master"],
                    "label": e["label"],
                    "logical_net": e["logical_net"],
                    "cluster_id": e["cluster_id"],
                    "core_pin_continuous": e.get("core_pin_continuous", False),
                    "reaches_core_area": e.get("reaches_core_area", False),
                }
                for e in hv_pads
            ],
        },
        "north_guarded_bus": {
            "count": len(north_guarded_pads),
            "distinct_clusters": len(guarded_clusters),
            "nets": [e["logical_net"] or e["label"] for e in north_guarded_pads],
        },
        "non_pg_pad_count": len(non_pg_pads),
        "distinct_non_pg_clusters": len(cluster_to_pads),
        "digital_core_control_pins_checked": digital_control_checks,
        "frame_artwork_instances": sorted(frame_artwork_found),
        "core_macros": {
            "count": len(core_macro_instances),
            "instances": macro_reports,
        },
        "errors": errors,
    }


def compare_spice_netlists_anchored(
    extracted_spice: Path,
    reference_spice: Path,
    *,
    top_cell: str,
) -> dict[str, Any]:
    """Compare an extracted SPICE netlist against a reference SPICE netlist using KLayout's ``NetlistComparer`` with top-level pin anchoring."""
    import klayout.db as db

    nl_ext = db.Netlist()
    nl_ref = db.Netlist()
    nl_ext.read(str(extracted_spice), db.NetlistSpiceReader())
    nl_ref.read(str(reference_spice), db.NetlistSpiceReader())

    nl_ext.make_top_level_pins()
    nl_ref.make_top_level_pins()

    cir_ext = nl_ext.circuit_by_name(top_cell) or nl_ext.circuit_by_name(top_cell.upper())
    cir_ref = nl_ref.circuit_by_name(top_cell) or nl_ref.circuit_by_name(top_cell.upper())
    if cir_ext is None:
        raise SignoffError(f"Top circuit {top_cell!r} not found in extracted netlist {extracted_spice}")
    if cir_ref is None:
        raise SignoffError(f"Top circuit {top_cell!r} not found in reference netlist {reference_spice}")

    comparer = db.NetlistComparer()
    ext_pins = {p.name().upper(): cir_ext.net_for_pin(p.id()) for p in cir_ext.each_pin()}
    ref_pins = {p.name().upper(): cir_ref.net_for_pin(p.id()) for p in cir_ref.each_pin()}
    anchored = 0
    for pname, net_e in sorted(ext_pins.items()):
        net_r = ref_pins.get(pname)
        if net_e is not None and net_r is not None:
            comparer.same_nets(cir_ext, cir_ref, net_e, net_r, True)
            anchored += 1

    matched = bool(comparer.compare(nl_ext, nl_ref))
    return {
        "matched": matched,
        "anchored_pins": anchored,
        "extracted_devices": sum(1 for _ in cir_ext.each_device()),
        "reference_devices": sum(1 for _ in cir_ref.each_device()),
    }


def run_klayout_gf180_lvs(
    gds_path: Path,
    reference_spice: Path,
    out_dir: Path,
    *,
    top_cell: str = "chip_top",
    pdk_root: Path = Path.home() / ".ciel",
    pdk: str = "gf180mcuD",
    klayout_bin: str | None = None,
    docker_image: str | None = None,
    extracted_netlist: Path | None = None,
    tag: str = "lvs",
    threads: int = 8,
) -> dict[str, Any]:
    """Run transistor-level GF180D KLayout LVS (or anchored ``NetlistComparer`` on pre-extracted ``.cir``)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if extracted_netlist is not None:
        res = compare_spice_netlists_anchored(extracted_netlist, reference_spice, top_cell=top_cell)
        return {"engine": "klayout-netlist-comparer", **res}

    try:
        pdk_variant_dir = swds.resolve_pdk_variant_dir(pdk_root, pdk)
    except swds.StitchError as exc:
        raise SignoffError(str(exc)) from exc

    runset_dir = out_dir / f"{tag}_runset"
    runset_manifest = swds.prepare_klayout_lvs_runset(pdk_variant_dir, runset_dir)
    lvs_deck = Path(runset_manifest["staged_lvs_deck"])

    report_path = out_dir / f"{tag}.lvsdb"
    ext_cir_path = out_dir / f"{tag}_extracted.cir"
    common_rd = [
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
    ]

    kl_exe = klayout_bin or shutil.which("klayout")
    if kl_exe:
        cmd = [
            kl_exe,
            "-b",
            "-r",
            str(lvs_deck),
            "-rd",
            f"input={gds_path.resolve()}",
            "-rd",
            f"topcell={top_cell}",
            "-rd",
            f"schematic={reference_spice.resolve()}",
            "-rd",
            f"report={report_path.resolve()}",
            "-rd",
            f"target_netlist={ext_cir_path.resolve()}",
            *common_rd,
        ]
    elif docker_image:
        cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{runset_dir.resolve()}:/lvs:ro",
            "-v",
            f"{gds_path.resolve().parent}:/gds_in:ro",
            "-v",
            f"{out_dir.resolve()}:/out",
            docker_image,
            "klayout",
            "-b",
            "-r",
            "/lvs/gf180mcu.lvs",
            "-rd",
            f"input=/gds_in/{gds_path.name}",
            "-rd",
            f"topcell={top_cell}",
            "-rd",
            f"schematic=/out/{reference_spice.name}",
            "-rd",
            f"report=/out/{report_path.name}",
            "-rd",
            f"target_netlist=/out/{ext_cir_path.name}",
            *common_rd,
        ]
    else:
        raise SignoffError(
            "No standalone klayout binary on PATH; pass --klayout-bin, --docker-klayout-image, or --extracted-netlist"
        )

    proc = subprocess.run(cmd, capture_output=True, text=True)
    runset_matched = proc.returncode == 0 and "Congratulations! Netlists match" in proc.stdout
    lvsdb_summary = (
        swds.summarize_klayout_lvsdb(report_path, klayout_bin=kl_exe)
        if report_path.is_file()
        else None
    )
    return {
        "engine": "gf180mcu.lvs",
        "returncode": proc.returncode,
        "runset_matched": runset_matched,
        "matched": bool(runset_matched and (lvsdb_summary is None or lvsdb_summary["matched"])),
        "extracted_netlist": str(ext_cir_path),
        "lvsdb": str(report_path),
        "runset_manifest": runset_manifest,
        "summary": lvsdb_summary,
    }


def default_pdk_spice_libraries(
    pdk_root: Path,
    pdk: str = "gf180mcuD",
    scl: str = "gf180mcu_fd_sc_mcu7t5v0",
    repo_root: Path = REPO_ROOT,
) -> list[Path]:
    """Return existing default GF180D standard-cell + IO + custom HV pad CDL/SPICE libraries."""
    variant = pdk_root / pdk
    candidates = [
        variant / "libs.ref" / scl / "cdl" / f"{scl}.cdl",
        variant / "libs.ref" / "gf180mcu_fd_io" / "cdl" / "gf180mcu_fd_io.cdl",
        repo_root / "ip" / "gf180mcu_ws_ip__bare_hv_pad" / "spice" / "gf180mcu_ws_ip__bare_hv_pad.spice",
        repo_root / "ip" / "gf180mcu_ws_ip__vpp_hv_pad_dw2ps" / "spice" / "gf180mcu_ws_ip__vpp_hv_pad_dw2ps.spice",
    ]
    return [p for p in candidates if p.is_file()]


# ---------------------------------------------------------------------------
# CLI Driver
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("gds", type=Path, nargs="?", help="Path to assembled chip_top.gds")
    p.add_argument("--top", default="chip_top", help="Top cell name (default: chip_top)")
    p.add_argument("--slot", default="1x1", help="wafer.space slot ID (default: 1x1)")
    p.add_argument("--golden-mask", type=Path, default=None, help="Explicit golden mask_<slot>.gds")
    p.add_argument(
        "--core-area",
        type=float,
        nargs=4,
        default=list(DEFAULT_CORE_AREA_UM),
        metavar=("X0", "Y0", "X1", "Y1"),
        help="CORE_AREA bounding box in um (default: 442 442 3490 4680)",
    )
    p.add_argument(
        "--die-area",
        type=float,
        nargs=4,
        default=list(DEFAULT_DIE_AREA_UM),
        metavar=("X0", "Y0", "X1", "Y1"),
        help="DIE_AREA bounding box in um (default: 0 0 3932 5122)",
    )
    p.add_argument("--expected-pads", type=int, default=74, help="Expected COB outer pad count (default: 74)")
    p.add_argument("--expected-power-pads", type=int, default=18, help="Expected VDD/VSS pad count (default: 18)")
    p.add_argument(
        "--expected-hv-pads",
        type=int,
        default=None,
        help="Optional exact HV pad count to enforce (omit to accept both 6-HV A.0 and 9-HV A.1)",
    )
    p.add_argument(
        "--no-run3-pad-contract",
        action="store_true",
        help="Skip cross-checking pad slots against floorplan/pads.csv (for synthetic unit-test dies)",
    )
    p.add_argument(
        "--require-vpp-dw2ps",
        action="store_true",
        help="Require east 3 (VPP) to instantiate gf180mcu_ws_ip__vpp_hv_pad_dw2ps (#14)",
    )
    p.add_argument(
        "--require-hv-in-core",
        action="store_true",
        help="Require every HV pad net to enter CORE_AREA (enable once analog/HV blocks land)",
    )
    p.add_argument("--macro", action="append", default=[], help="Explicit core macro cell name (repeatable)")
    p.add_argument("--macro-lef", type=Path, action="append", default=[], help="LEF file for placed core macro(s)")
    p.add_argument(
        "--allow-unconnected-pin",
        action="append",
        default=[],
        help="Explicitly waive an unconnected macro pin MASTER.PIN (repeatable)",
    )
    p.add_argument("--threads", type=int, default=8, help="KLayout LayoutToNetlist worker threads")

    # Pillar 3: Transistor-level SPICE assembly & KLayout LVS hook
    p.add_argument("--pnl", type=Path, action="append", default=[], help="Powered gate-level Verilog (.pnl.v)")
    p.add_argument("--def", dest="def_path", type=Path, default=None, help="OpenROAD routed DEF (chip_top.routed.def)")
    p.add_argument("--include-spice", type=Path, action="append", default=[], help="SPICE/CDL library to include")
    p.add_argument("--macro-spice", type=Path, action="append", default=[], help="Integrated macro .cdl/.spice")
    p.add_argument("--pdk-root", type=Path, default=Path.home() / ".ciel", help="PDK root directory")
    p.add_argument("--pdk", default="gf180mcuD", help="PDK variant (default: gf180mcuD)")
    p.add_argument("--scl", default="gf180mcu_fd_sc_mcu7t5v0", help="Standard-cell library")
    p.add_argument("--assemble-spice", type=Path, default=None, help="Output path for assembled transistor-level SPICE")
    p.add_argument("--lvs-top", default=None, help="Top subcircuit/cell for LVS (default: --top)")
    p.add_argument("--break-pin", default=None, metavar="INST.PIN", help="Open-pin fault injection negative control")
    p.add_argument("--short-nets", default=None, metavar="NET_A,NET_B", help="Short-net fault injection negative control")
    p.add_argument("--run-lvs", action="store_true", help="Execute transistor-level KLayout LVS (+ negative control)")
    p.add_argument("--extracted-netlist", type=Path, default=None, help="Pre-extracted SPICE/CIR for LVS compare")
    p.add_argument("--klayout-bin", default=None, help="Path to standalone klayout executable")
    p.add_argument("--docker-klayout-image", default=None, help="Docker image providing klayout (e.g. klayout-drc:0.30.12)")
    p.add_argument("--json-out", type=Path, default=None, help="Write structured JSON signoff report to PATH")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    # Re-exec under klt's Python venv when layout/LVS checks need klayout.db
    needs_klayout_db = args.gds is not None or args.run_lvs
    if needs_klayout_db:
        try:
            import klayout.db as db  # noqa: F401
        except ImportError:
            klt_py = find_klt_python()
            if klt_py is not None and Path(sys.executable).resolve() != klt_py.resolve():
                os.execv(str(klt_py), [str(klt_py), str(Path(__file__).resolve()), *(argv if argv is not None else sys.argv[1:])])
            print(
                "error: Python package 'klayout' is required; run via ~/.local/share/uv/tools/klayout-tools/bin/python or set KLT_PYTHON",
                file=sys.stderr,
            )
            return 2

    t_start = time.time()
    overall_passed = True
    report: dict[str, Any] = {
        "schema": "gf180-ws-run3.signoff.whole_die/1",
        "top": args.top,
    }

    try:
        # Optional Pillar 3 SPICE assembly (can run standalone or alongside GDS checks)
        assembled_spice_path: Path | None = None
        open_spice_path: Path | None = None
        lvs_top = args.lvs_top or args.top

        if args.pnl or args.def_path or args.assemble_spice:
            if not args.pnl and args.def_path is None:
                raise SignoffError("--assemble-spice requires --pnl or --def")
            assembled_spice_path = (
                args.assemble_spice
                or Path(tempfile.mkdtemp(prefix="whole_die_lvs_")) / f"{lvs_top}.spice"
            )
            assembled_spice_path.parent.mkdir(parents=True, exist_ok=True)

            # Use Foundry KLayout gf180mcu.lvs whole-die stitcher unless explicit synthetic --include-spice is supplied
            use_foundry_stitcher = args.def_path is not None or not args.include_spice
            if use_foundry_stitcher:
                if args.def_path is not None and args.pnl:
                    raise SignoffError("Pass either --pnl or --def, not both")
                try:
                    pdk_variant_dir = swds.resolve_pdk_variant_dir(args.pdk_root, args.pdk)
                    pnl_for_stitch: Path | None = None
                    tmp_concat_pnl: Path | None = None
                    if len(args.pnl) == 1:
                        pnl_for_stitch = args.pnl[0]
                    elif len(args.pnl) > 1:
                        tmp_concat_pnl = assembled_spice_path.with_suffix(".concat.pnl.v")
                        tmp_concat_pnl.write_text(
                            "\n\n".join(p.read_text(encoding="utf-8") for p in args.pnl),
                            encoding="utf-8",
                        )
                        pnl_for_stitch = tmp_concat_pnl

                    ip_spices = list(args.macro_spice) if args.macro_spice else None
                    ref_text, stitch_manifest = swds.stitch_whole_die_spice(
                        pdk_variant_dir=pdk_variant_dir,
                        pnl_path=pnl_for_stitch,
                        def_path=args.def_path,
                        ip_spice_paths=ip_spices,
                        gds_path=args.gds,
                        top_module=lvs_top,
                    )
                    assembled_spice_path.write_text(ref_text, encoding="utf-8")
                    lvs_prep = {
                        "engine": "stitch_whole_die_spice",
                        "reference_spice": str(assembled_spice_path),
                        "reference_sha256": sha256_file(assembled_spice_path),
                        "manifest": stitch_manifest,
                    }

                    if args.break_pin:
                        if "." not in args.break_pin:
                            raise SignoffError(f"--break-pin expects INST.PIN, got {args.break_pin!r}")
                        b_inst, b_pin = args.break_pin.rsplit(".", 1)
                        open_text, _ = swds.stitch_whole_die_spice(
                            pdk_variant_dir=pdk_variant_dir,
                            pnl_path=pnl_for_stitch,
                            def_path=args.def_path,
                            ip_spice_paths=ip_spices,
                            gds_path=args.gds,
                            top_module=lvs_top,
                            break_pin=(b_inst, b_pin),
                        )
                        open_spice_path = assembled_spice_path.with_suffix(".open.spice")
                        open_spice_path.write_text(open_text, encoding="utf-8")
                        lvs_prep["open_control_spice"] = str(open_spice_path)
                        lvs_prep["break_pin"] = args.break_pin

                    if args.short_nets:
                        parts = [x.strip() for x in args.short_nets.split(",") if x.strip()]
                        if len(parts) != 2:
                            raise SignoffError(f"--short-nets expects NET_A,NET_B, got {args.short_nets!r}")
                        short_text, _ = swds.stitch_whole_die_spice(
                            pdk_variant_dir=pdk_variant_dir,
                            pnl_path=pnl_for_stitch,
                            def_path=args.def_path,
                            ip_spice_paths=ip_spices,
                            gds_path=args.gds,
                            top_module=lvs_top,
                            short_nets=(parts[0], parts[1]),
                        )
                        short_path = assembled_spice_path.with_suffix(".short.spice")
                        short_path.write_text(short_text, encoding="utf-8")
                        lvs_prep["short_control_spice"] = str(short_path)

                    if tmp_concat_pnl is not None and tmp_concat_pnl.exists():
                        tmp_concat_pnl.unlink()
                except swds.StitchError as exc:
                    raise SignoffError(str(exc)) from exc
            else:
                spice_libs = list(args.include_spice)
                inline = bool(args.docker_klayout_image or args.extracted_netlist)
                ref_text = assemble_reference_spice(
                    args.pnl,
                    spice_libs,
                    args.macro_spice,
                    top_module=lvs_top,
                    inline_includes=inline,
                )
                assembled_spice_path.write_text(ref_text, encoding="utf-8")

                lvs_prep = {
                    "engine": "assemble_reference_spice",
                    "reference_spice": str(assembled_spice_path),
                    "reference_sha256": sha256_file(assembled_spice_path),
                }

                if args.break_pin:
                    if "." not in args.break_pin:
                        raise SignoffError(f"--break-pin expects INST.PIN, got {args.break_pin!r}")
                    b_inst, b_pin = args.break_pin.rsplit(".", 1)
                    open_text = assemble_reference_spice(
                        args.pnl,
                        spice_libs,
                        args.macro_spice,
                        top_module=lvs_top,
                        inline_includes=inline,
                        break_pin=(b_inst, b_pin),
                    )
                    open_spice_path = assembled_spice_path.with_suffix(".open.spice")
                    open_spice_path.write_text(open_text, encoding="utf-8")
                    lvs_prep["open_control_spice"] = str(open_spice_path)
                    lvs_prep["break_pin"] = args.break_pin

                if args.short_nets:
                    parts = args.short_nets.split(",")
                    if len(parts) != 2:
                        raise SignoffError(f"--short-nets expects NET_A,NET_B, got {args.short_nets!r}")
                    short_text = assemble_reference_spice(
                        args.pnl,
                        spice_libs,
                        args.macro_spice,
                        top_module=lvs_top,
                        inline_includes=inline,
                        short_nets=(parts[0].strip(), parts[1].strip()),
                    )
                    short_path = assembled_spice_path.with_suffix(".short.spice")
                    short_path.write_text(short_text, encoding="utf-8")
                    lvs_prep["short_control_spice"] = str(short_path)

            report["spice_assembly"] = lvs_prep

        # Pillars 1 & 2: Physical whole-die GDS verification
        if args.gds is not None:
            import klayout.db as db

            if not args.gds.is_file():
                raise SignoffError(f"GDS file not found: {args.gds}")

            report["gds"] = {
                "path": str(args.gds),
                "bytes": args.gds.stat().st_size,
                "sha256": sha256_file(args.gds),
            }

            ly = db.Layout()
            ly.read(str(args.gds))
            top = ly.cell(args.top)
            if top is None:
                raise SignoffError(f"Top cell {args.top!r} not found in {args.gds}")

            mask_bytes, mask_source = resolve_golden_mask_bytes(args.golden_mask, slot=args.slot)
            cob_res = check_cob_pad_mask(
                ly,
                top,
                mask_bytes=mask_bytes,
                mask_source=mask_source,
                core_area_um=tuple(args.core_area),
                expected_pad_count=args.expected_pads,
            )
            report["cob_pad_mask"] = cob_res
            overall_passed = overall_passed and cob_res["passed"]

            beol_res = check_beol_continuity_and_macros(
                ly,
                top,
                core_area_um=tuple(args.core_area),
                die_area_um=tuple(args.die_area),
                expected_pad_count=args.expected_pads,
                expected_power_pad_count=args.expected_power_pads,
                expected_hv_pad_count=args.expected_hv_pads,
                use_run3_pad_contract=not args.no_run3_pad_contract,
                require_vpp_dw2ps=args.require_vpp_dw2ps,
                require_hv_in_core=args.require_hv_in_core,
                macro_lefs=args.macro_lef,
                explicit_macros=set(args.macro),
                allow_unconnected_pins=set(args.allow_unconnected_pin),
                threads=args.threads,
            )
            report["beol_and_macros"] = beol_res
            overall_passed = overall_passed and beol_res["passed"]

        # Optional Pillar 3 execution (--run-lvs)
        if args.run_lvs:
            ref_for_lvs = assembled_spice_path
            if ref_for_lvs is None and len(args.include_spice) == 1:
                ref_for_lvs = args.include_spice[0]
            if ref_for_lvs is None:
                raise SignoffError("--run-lvs requires --pnl/--assemble-spice or a single --include-spice reference")
            if args.gds is None and args.extracted_netlist is None:
                raise SignoffError("--run-lvs requires either a GDS positional argument or --extracted-netlist")

            out_dir = ref_for_lvs.parent
            pos_lvs = run_klayout_gf180_lvs(
                args.gds or Path("."),
                ref_for_lvs,
                out_dir,
                top_cell=lvs_top,
                pdk_root=args.pdk_root,
                pdk=args.pdk,
                klayout_bin=args.klayout_bin,
                docker_image=args.docker_klayout_image,
                extracted_netlist=args.extracted_netlist,
                tag="lvs_positive",
                threads=args.threads,
            )
            lvs_errors: list[str] = []
            if not pos_lvs["matched"]:
                lvs_errors.append("Positive transistor-level LVS FAILED (netlists did not match)")

            neg_lvs: dict[str, Any] | None = None
            if open_spice_path is not None:
                ext_for_neg = (
                    args.extracted_netlist
                    if args.extracted_netlist is not None
                    else Path(pos_lvs.get("extracted_netlist", ""))
                )
                neg_lvs = run_klayout_gf180_lvs(
                    args.gds or Path("."),
                    open_spice_path,
                    out_dir,
                    top_cell=lvs_top,
                    pdk_root=args.pdk_root,
                    pdk=args.pdk,
                    klayout_bin=args.klayout_bin,
                    docker_image=args.docker_klayout_image,
                    extracted_netlist=ext_for_neg if ext_for_neg and ext_for_neg.is_file() else None,
                    tag="lvs_open_control",
                )
                if neg_lvs["matched"]:
                    lvs_errors.append(
                        f"NEGATIVE CONTROL FAILED: open-pin fault {args.break_pin} falsely matched LVS!"
                    )

            lvs_section = {
                "passed": len(lvs_errors) == 0,
                "top_cell": lvs_top,
                "positive": pos_lvs,
                "negative_open_control": neg_lvs,
                "errors": lvs_errors,
            }
            report["transistor_lvs"] = lvs_section
            overall_passed = overall_passed and lvs_section["passed"]

    except SignoffError as exc:
        print(f"[verify_whole_die] ERROR: {exc}", file=sys.stderr)
        return 2

    report["passed"] = overall_passed
    report["wall_seconds"] = round(time.time() - t_start, 3)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    status_word = "PASS" if overall_passed else "FAIL"
    print(f"[verify_whole_die] {status_word} ({report['wall_seconds']:.2f}s)")
    if "cob_pad_mask" in report:
        cm = report["cob_pad_mask"]
        print(
            f"  COB 37/0 PadMask : {'OK' if cm['passed'] else 'FAIL'} | "
            f"openings={cm['outer_60x60_pad_openings']} core_spurious={cm['core_spurious_37_0_openings']} "
            f"xor_area={cm['xor_area_nm2']:.3f} nm^2"
        )
    if "beol_and_macros" in report:
        bm = report["beol_and_macros"]
        pg = bm["power_pads"]
        hv = bm["hv_pads"]
        ng = bm["north_guarded_bus"]
        mc = bm["core_macros"]
        print(
            f"  BEOL Power/Ground: VDD_pads={pg['vdd_pad_count']} VSS_pads={pg['vss_pad_count']} "
            f"vdd_vss_short={pg['vdd_vss_short']}"
        )
        print(
            f"  BEOL HV & Bus    : hv_pads={hv['count']} (vpp_dw2ps={hv['vpp_east3_dw2ps_present']}) | "
            f"north_guarded={ng['distinct_clusters']}/{ng['count']} isolated | "
            f"non_pg_pads={bm['distinct_non_pg_clusters']}/{bm['non_pg_pad_count']} isolated"
        )
        print(
            f"  Core Macros      : placed={mc['count']} | "
            f"digital_pad_ctrl_pins={bm['digital_core_control_pins_checked']}"
        )
    if "transistor_lvs" in report:
        tl = report["transistor_lvs"]
        neg_str = (
            "not_run"
            if tl["negative_open_control"] is None
            else ("rejected_open_fault" if not tl["negative_open_control"]["matched"] else "FALSE_PASS")
        )
        print(
            f"  Transistor LVS   : {'OK' if tl['passed'] else 'FAIL'} | "
            f"positive_match={tl['positive']['matched']} negative_control={neg_str}"
        )

    for section_key in ("cob_pad_mask", "beol_and_macros", "transistor_lvs"):
        sec = report.get(section_key)
        if sec and sec.get("errors"):
            for err in sec["errors"]:
                print(f"  [FAIL:{section_key}] {err}", file=sys.stderr)

    return 0 if overall_passed else 1


if __name__ == "__main__":
    sys.exit(main())
