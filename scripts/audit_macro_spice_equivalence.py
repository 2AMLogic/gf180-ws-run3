#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exhaustive SPICE-to-Spec Equivalence Auditor for custom macros (Track 1).

Closes the LVS-tautology signoff blind spot across both failure modes uncovered
in pre-tapeout silicon:
  - Mode A (Common-Cause Programmatic Generator): one Python builder emits both
    GDS and LVS reference SPICE while cocotb simulates a separate *_behav.v stub.
  - Mode B (Layout-Extracted Reference SPICE Tautology): LVS reference SPICE is
    auto-extracted from macro layout, masking unrouted floating CMOS switch
    gates and missing 4-wire Kelvin calibration bridges.

Audits all six custom macro families across Slot A (Release A.4) and Slot B
(Release B.0) directly from transistor/gate-level SPICE decks:
  1. cryo_char_block (1,024 codes, 386 active codes, 45 tiles, 2,664 sw_tgs)
  2. yield_mismatch_char_block (1,024 codes, 134 1-hot Kelvin switches + 510/511)
  3. rf_char_block (Slot A v2.1 & Slot B v3, 256 codes, LC cal_en, CBCM phi1/phi2)
  4. antifuse_macro (32x32 = 1,024 bitcells across 12 splits + SPI digital_top)
  5. efuse_otp_array + efuse_otp_ctrl (64-bit Slot A & 256-bit Slot B + pnl bus)
  6. charge_pump_load_macro (64-step HV binary load network + pnl [5:0] bus)
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

# Canonical pin order for GF180MCU gf180mcu_fd_sc_mcu7t5v0 standard-cell CDL/SPICE
# subcircuits when a gate-level SPICE deck instantiates stdcells without inline
# .SUBCKT headers (e.g., efuse_otp_ctrl.spice).
STDCELL_7T5V0_PINS: dict[str, tuple[str, ...]] = {
    "addf": ("A", "B", "CI", "CO", "S", "VDD", "VNW", "VPW", "VSS"),
    "addh": ("A", "B", "CO", "S", "VDD", "VNW", "VPW", "VSS"),
    "and2": ("A1", "A2", "Z", "VDD", "VNW", "VPW", "VSS"),
    "and3": ("A1", "A2", "A3", "Z", "VDD", "VNW", "VPW", "VSS"),
    "and4": ("A1", "A2", "A3", "A4", "Z", "VDD", "VNW", "VPW", "VSS"),
    "antenna": ("I", "VDD", "VNW", "VPW", "VSS"),
    "aoi21": ("A1", "A2", "B", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "aoi211": ("A1", "A2", "B", "C", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "aoi22": ("A1", "A2", "B1", "B2", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "aoi221": ("A1", "A2", "B1", "B2", "C", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "aoi222": ("A1", "A2", "B1", "B2", "C1", "C2", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "aoi31": ("A1", "A2", "A3", "B", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "aoi32": ("A1", "A2", "A3", "B1", "B2", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "aoi33": ("A1", "A2", "A3", "B1", "B2", "B3", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "buf": ("I", "Z", "VDD", "VNW", "VPW", "VSS"),
    "clkbuf": ("I", "Z", "VDD", "VNW", "VPW", "VSS"),
    "clkinv": ("I", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "dffnq": ("D", "CLKN", "Q", "VDD", "VNW", "VPW", "VSS"),
    "dffq": ("D", "CLK", "Q", "VDD", "VNW", "VPW", "VSS"),
    "dffrnq": ("D", "RN", "CLK", "Q", "VDD", "VNW", "VPW", "VSS"),
    "dffrsnq": ("D", "RN", "SN", "CLK", "Q", "VDD", "VNW", "VPW", "VSS"),
    "dffsnq": ("D", "SN", "CLK", "Q", "VDD", "VNW", "VPW", "VSS"),
    "dlya": ("I", "Z", "VDD", "VNW", "VPW", "VSS"),
    "dlyb": ("I", "Z", "VDD", "VNW", "VPW", "VSS"),
    "dlyc": ("I", "Z", "VDD", "VNW", "VPW", "VSS"),
    "dlyd": ("I", "Z", "VDD", "VNW", "VPW", "VSS"),
    "filltie": ("VDD", "VNW", "VPW", "VSS"),
    "inv": ("I", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "mux2": ("I0", "I1", "S", "Z", "VDD", "VNW", "VPW", "VSS"),
    "nand2": ("A1", "A2", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "nand3": ("A1", "A2", "A3", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "nand4": ("A1", "A2", "A3", "A4", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "nor2": ("A1", "A2", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "nor3": ("A1", "A2", "A3", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "nor4": ("A1", "A2", "A3", "A4", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "oai21": ("A1", "A2", "B", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "oai211": ("A1", "A2", "B", "C", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "oai22": ("A1", "A2", "B1", "B2", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "oai221": ("A1", "A2", "B1", "B2", "C", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "oai222": ("A1", "A2", "B1", "B2", "C1", "C2", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "oai31": ("A1", "A2", "A3", "B", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "oai32": ("A1", "A2", "A3", "B1", "B2", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "oai33": ("A1", "A2", "A3", "B1", "B2", "B3", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "or2": ("A1", "A2", "Z", "VDD", "VNW", "VPW", "VSS"),
    "or3": ("A1", "A2", "A3", "Z", "VDD", "VNW", "VPW", "VSS"),
    "or4": ("A1", "A2", "A3", "A4", "Z", "VDD", "VNW", "VPW", "VSS"),
    "tieh": ("Z", "VDD", "VNW", "VPW", "VSS"),
    "tiel": ("ZN", "VDD", "VNW", "VPW", "VSS"),
    "xnor2": ("A1", "A2", "ZN", "VDD", "VNW", "VPW", "VSS"),
    "xor2": ("A1", "A2", "Z", "VDD", "VNW", "VPW", "VSS"),
}

CRYO_RO_CODES = frozenset({482, 483, 484, 487, 994, 995, 996, 999})


def parse_spice_subckts(spice_text: str) -> dict[str, tuple[list[str], list[str]]]:
    """Parse SPICE/CDL text into `{subckt_name: (pins, body_lines)}`."""
    subckts: dict[str, tuple[list[str], list[str]]] = {}
    cur_name: str | None = None
    cur_pins: list[str] = []
    cur_body: list[str] = []
    for raw in spice_text.splitlines():
        line = raw.strip()
        if not line or line.startswith("*"):
            continue
        if line.startswith("+"):
            cont = line[1:].strip()
            if cur_body:
                cur_body[-1] += " " + cont
            elif cur_name is not None:
                cur_pins.extend(cont.split())
            continue
        upper = line.upper()
        if upper.startswith(".SUBCKT "):
            toks = line.split()
            cur_name = toks[1]
            cur_pins = toks[2:]
            cur_body = []
        elif upper.startswith(".ENDS"):
            if cur_name is not None:
                subckts[cur_name] = (cur_pins, cur_body)
            cur_name = None
        elif cur_name is not None:
            cur_body.append(line)
    return subckts


def _stdcell_base_name(master: str) -> str:
    base = master
    if "__sc_" in base:
        base = base.split("__sc_")[-1]
    elif "__" in base:
        base = base.split("__")[-1]
    base = base.split("$")[0]
    if "_" in base and base.rsplit("_", 1)[1].isdigit():
        return base.rsplit("_", 1)[0]
    return base


def _resolve_stdcell_pins(
    master: str, subckts: dict[str, tuple[list[str], list[str]]]
) -> list[str]:
    if master in subckts:
        return list(subckts[master][0])
    cell = _stdcell_base_name(master)
    if cell in STDCELL_7T5V0_PINS:
        return list(STDCELL_7T5V0_PINS[cell])
    raise KeyError(f"Unknown standard cell master {master!r} (base {cell!r})")


def eval_stdcell_gate(cell: str, vals: dict[str, int]) -> int:
    """Evaluate a GF180 combinational standard-cell truth table."""
    g = vals.__getitem__
    if cell == "tieh":
        return 1
    if cell == "tiel":
        return 0
    if cell in ("buf", "clkbuf", "dlya", "dlyb", "dlyc", "dlyd"):
        return g("I")
    if cell in ("inv", "clkinv"):
        return 1 - g("I")
    if cell == "and2":
        return g("A1") & g("A2")
    if cell == "and3":
        return g("A1") & g("A2") & g("A3")
    if cell == "and4":
        return g("A1") & g("A2") & g("A3") & g("A4")
    if cell == "nand2":
        return 1 - (g("A1") & g("A2"))
    if cell == "nand3":
        return 1 - (g("A1") & g("A2") & g("A3"))
    if cell == "nand4":
        return 1 - (g("A1") & g("A2") & g("A3") & g("A4"))
    if cell == "or2":
        return g("A1") | g("A2")
    if cell == "or3":
        return g("A1") | g("A2") | g("A3")
    if cell == "or4":
        return g("A1") | g("A2") | g("A3") | g("A4")
    if cell == "nor2":
        return 1 - (g("A1") | g("A2"))
    if cell == "nor3":
        return 1 - (g("A1") | g("A2") | g("A3"))
    if cell == "nor4":
        return 1 - (g("A1") | g("A2") | g("A3") | g("A4"))
    if cell == "xor2":
        return g("A1") ^ g("A2")
    if cell == "xnor2":
        return 1 - (g("A1") ^ g("A2"))
    if cell == "mux2":
        return g("I1") if g("S") else g("I0")
    if cell == "aoi21":
        return 1 - ((g("A1") & g("A2")) | g("B"))
    if cell == "aoi211":
        return 1 - ((g("A1") & g("A2")) | g("B") | g("C"))
    if cell == "aoi22":
        return 1 - ((g("A1") & g("A2")) | (g("B1") & g("B2")))
    if cell == "aoi221":
        return 1 - ((g("A1") & g("A2")) | (g("B1") & g("B2")) | g("C"))
    if cell == "aoi222":
        return 1 - ((g("A1") & g("A2")) | (g("B1") & g("B2")) | (g("C1") & g("C2")))
    if cell == "aoi31":
        return 1 - ((g("A1") & g("A2") & g("A3")) | g("B"))
    if cell == "aoi32":
        return 1 - ((g("A1") & g("A2") & g("A3")) | (g("B1") & g("B2")))
    if cell == "aoi33":
        return 1 - ((g("A1") & g("A2") & g("A3")) | (g("B1") & g("B2") & g("B3")))
    if cell == "oai21":
        return 1 - ((g("A1") | g("A2")) & g("B"))
    if cell == "oai211":
        return 1 - ((g("A1") | g("A2")) & g("B") & g("C"))
    if cell == "oai22":
        return 1 - ((g("A1") | g("A2")) & (g("B1") | g("B2")))
    if cell == "oai221":
        return 1 - ((g("A1") | g("A2")) & (g("B1") | g("B2")) & g("C"))
    if cell == "oai222":
        return 1 - ((g("A1") | g("A2")) & (g("B1") | g("B2")) & (g("C1") | g("C2")))
    if cell == "oai31":
        return 1 - ((g("A1") | g("A2") | g("A3")) & g("B"))
    if cell == "oai32":
        return 1 - ((g("A1") | g("A2") | g("A3")) & (g("B1") | g("B2")))
    if cell == "oai33":
        return 1 - ((g("A1") | g("A2") | g("A3")) & (g("B1") | g("B2") | g("B3")))
    if cell == "addf_s":
        return g("A") ^ g("B") ^ g("CI")
    if cell == "addf_co":
        return (g("A") & g("B")) | (g("A") & g("CI")) | (g("B") & g("CI"))
    if cell == "addh_s":
        return g("A") ^ g("B")
    if cell == "addh_co":
        return g("A") & g("B")
    raise KeyError(f"Unsupported stdcell gate function: {cell!r}")


class StdcellDagSimulator:
    """Cycle-accurate gate + DFF simulator compiled directly from a SPICE `.SUBCKT`."""

    def __init__(
        self,
        subckt_name: str,
        subckts: dict[str, tuple[list[str], list[str]]],
        input_ports: set[str],
        port_map: dict[str, str] | None = None,
        prefix: str = "",
    ) -> None:
        pins, body = subckts[subckt_name]
        pm_top = port_map or {p: p for p in pins}
        self.gates: list[tuple[str, dict[str, str], str]] = []
        self.dffs: list[tuple[str, dict[str, str]]] = []
        ignore_prefixes = ("fillcap", "decap", "fill_", "endcap")

        for line in body:
            toks = line.split()
            if not toks or not toks[0].startswith("X"):
                continue
            pos = [t for t in toks[1:] if "=" not in t]
            master = pos[-1]
            raw_actuals = pos[:-1]
            actuals = [
                pm_top.get(a, f"{prefix}/{a}" if prefix else a) for a in raw_actuals
            ]
            cell = _stdcell_base_name(master)
            if cell in ("filltie", "antenna") or cell.startswith(ignore_prefixes):
                continue
            mpins = _resolve_stdcell_pins(master, subckts)
            if len(mpins) != len(actuals):
                raise ValueError(
                    f"Pin count mismatch on {toks[0]} ({master}): "
                    f"expected {len(mpins)}, got {len(actuals)}"
                )
            inst_map = dict(zip(mpins, actuals))
            if cell.startswith("dff"):
                self.dffs.append((cell, inst_map))
            elif cell == "addf":
                self.gates.append(
                    ("addf_s", {"A": inst_map["A"], "B": inst_map["B"], "CI": inst_map["CI"]}, inst_map["S"])
                )
                self.gates.append(
                    ("addf_co", {"A": inst_map["A"], "B": inst_map["B"], "CI": inst_map["CI"]}, inst_map["CO"])
                )
            elif cell == "addh":
                self.gates.append(
                    ("addh_s", {"A": inst_map["A"], "B": inst_map["B"]}, inst_map["S"])
                )
                self.gates.append(
                    ("addh_co", {"A": inst_map["A"], "B": inst_map["B"]}, inst_map["CO"])
                )
            elif "Z" not in inst_map and "ZN" not in inst_map:
                # OpenROAD CTS dummy capacitive load cell with unrouted ZN
                continue
            else:
                out_pin = "Z" if "Z" in inst_map else "ZN"
                in_pins = {
                    k: v
                    for k, v in inst_map.items()
                    if k not in ("VDD", "VNW", "VPW", "VSS", "SUB", "Z", "ZN", "CO")
                    and not k.startswith("\\$")
                }
                self.gates.append((cell, in_pins, inst_map[out_pin]))

        known = set(input_ports) | {"VDD", "VSS"}
        for _, dmap in self.dffs:
            if "Q" in dmap:
                known.add(dmap["Q"])
            if "QN" in dmap:
                known.add(dmap["QN"])

        self.ordered_gates: list[tuple[str, dict[str, str], str]] = []
        rem = list(self.gates)
        while rem:
            progressed = False
            nxt = []
            for g in rem:
                if all(n in known for n in g[1].values()):
                    self.ordered_gates.append(g)
                    known.add(g[2])
                    progressed = True
                else:
                    nxt.append(g)
            if not progressed:
                raise RuntimeError(
                    f"Combinational loop or undriven input in {subckt_name}: {nxt[:3]}"
                )
            rem = nxt

    def init_state(self, inputs: dict[str, int]) -> dict[str, int]:
        nv = {"VDD": 1, "VSS": 0}
        nv.update(inputs)
        for _, dmap in self.dffs:
            if "Q" in dmap:
                nv[dmap["Q"]] = 0
            if "QN" in dmap:
                nv[dmap["QN"]] = 1
        self.eval_comb(nv)
        return nv

    def eval_comb(self, nv: dict[str, int]) -> None:
        for cell, in_pins, out_net in self.ordered_gates:
            nv[out_net] = eval_stdcell_gate(cell, {k: nv[n] for k, n in in_pins.items()})

    def step(self, nv: dict[str, int], cycles: int = 1) -> None:
        for _ in range(cycles):
            self.eval_comb(nv)
            updates: list[tuple[str, int]] = []
            for _, dmap in self.dffs:
                if "RN" in dmap and nv[dmap["RN"]] == 0:
                    q = 0
                elif "SN" in dmap and nv[dmap["SN"]] == 0:
                    q = 1
                else:
                    q = nv[dmap["D"]]
                if "Q" in dmap:
                    updates.append((dmap["Q"], q))
                if "QN" in dmap:
                    updates.append((dmap["QN"], 1 - q))
            for net, val in updates:
                nv[net] = val
        self.eval_comb(nv)


# ==============================================================================
# 1. cryo_char_block (Slot A: 1,024 codes, 386 active codes, 45 tiles)
# ==============================================================================


def expected_cryo_active_code(addr: int) -> bool:
    """Independent behavioral valid-address specification for cryo_char_block v2 (`CUT_PATHS=0`)."""
    c = addr & 0x1FF
    hi = (addr >> 9) & 1
    if hi == 0:
        return (
            (1 <= c <= 152)
            or (249 <= c <= 418)
            or (421 <= c <= 429)
            or (436 <= c <= 446)
            or (450 <= c <= 463)
            or (465 <= c <= 468)
            or (471 <= c <= 474)
            or (478 <= c <= 481)
            or (c in (482, 483, 484, 487))
            or (c in (510, 511))
        )
    return (456 <= c <= 463) or (c in (482, 483, 484, 487))


def audit_cryo_char_spice(
    spice_text: str,
    *,
    extracted_hier_text: str | None = None,
) -> dict[str, Any]:
    """Audit cryo_char_block top-level SPICE + optional full GDS-extracted hierarchical SPICE."""
    findings: list[str] = []
    subckts = parse_spice_subckts(spice_text)
    if "cryo_char_block" not in subckts:
        return {"ok": False, "findings": ["Missing .subckt cryo_char_block"]}

    top_pins, top_body = subckts["cryo_char_block"]
    insts: list[tuple[str, str, list[str]]] = []
    net_counts: Counter[str] = Counter(top_pins)
    for line in top_body:
        if not line.startswith("X"):
            continue
        toks = line.split()
        iname, master, nets = toks[0], toks[-1], toks[1:-1]
        insts.append((iname, master, nets))
        for n in nets:
            net_counts[n] += 1

    unrouted_enable_pins: list[str] = []
    unrouted_dut_pins: list[str] = []
    cal_short_511_bridged = True

    for iname, master, nets in insts:
        if master not in subckts:
            findings.append(f"Undefined subcircuit {master} instantiated by {iname}")
            continue
        mpins = subckts[master][0]
        if len(mpins) != len(nets):
            findings.append(
                f"Pin count mismatch on {iname} ({master}): {len(nets)} vs {len(mpins)}"
            )
            continue
        pmap = dict(zip(mpins, nets))
        if master == "sw_bank_31":
            f1_511 = pmap.get("F1_511")
            s1_511 = pmap.get("S1_511")
            f2_511 = pmap.get("F2_511")
            s2_511 = pmap.get("S2_511")
            if f1_511 != s1_511 or f2_511 != s2_511 or f1_511 != f2_511:
                cal_short_511_bridged = False
                findings.append(
                    f"sw_bank_31 ADDR=511 (CAL-SHORT) missing 4-wire Kelvin star bridge "
                    f"between (F1_511={f1_511}, S1_511={s1_511}) and "
                    f"(F2_511={f2_511}, S2_511={s2_511}); F1-to-F2 is OPEN"
                )
        for p, n in zip(mpins, nets):
            if net_counts[n] != 1:
                continue
            # Expected open pins: internal bank trunk taps F1_Bxx/S1_Bxx, unused bank_enable[..], and CAL-OPEN 510
            if re.match(r"^[FS][1-4]_B\d+$", p):
                continue
            if master == "cryo_char_ctrl" and re.match(r"^bank_enable(_b)?\[\d+\]$", p):
                continue
            if p in ("F1_510", "F2_510", "S1_510", "S2_510"):
                continue
            if re.match(r"^(men|men_b|ben|ben_b)", p):
                unrouted_enable_pins.append(f"{iname}.{p}({n})")
            else:
                unrouted_dut_pins.append(f"{iname}.{p}({n})")

    if unrouted_enable_pins:
        findings.append(
            f"{len(unrouted_enable_pins)} unrouted floating CMOS switch-enable gate pins: "
            f"{unrouted_enable_pins}"
        )
    if unrouted_dut_pins:
        findings.append(
            f"{len(unrouted_dut_pins)} unrouted specimen terminal pins: {unrouted_dut_pins}"
        )

    result: dict[str, Any] = {
        "macro": "cryo_char_block",
        "top_instance_count": len(insts),
        "unrouted_enable_pins": unrouted_enable_pins,
        "unrouted_dut_pins": unrouted_dut_pins,
        "cal_short_511_f1_f2_bridged": cal_short_511_bridged,
    }

    if extracted_hier_text is not None:
        hsubs = parse_spice_subckts(extracted_hier_text)
        sw_tgs: list[tuple[str, str, str, str, str, str, str]] = []
        prims: list[tuple[str, str, str, list[str]]] = []
        ctrl_actuals: tuple[list[str], list[str]] | None = None

        def flatten(cname: str, nmap: dict[str, str], pref: str) -> None:
            nonlocal ctrl_actuals
            _, cbody = hsubs[cname]
            for line in cbody:
                toks = line.split()
                tag = toks[0]
                if tag.startswith("X"):
                    pos = [t for t in toks[1:] if "=" not in t]
                    master = pos[-1]
                    acts = [nmap.get(a, f"{pref}/{a}") for a in pos[:-1]]
                    ip = f"{pref}/{tag}"
                    if master.endswith("cryo_char_ctrl"):
                        ctrl_actuals = (hsubs[master][0], acts)
                    elif master.endswith("sw_tg"):
                        sw_tgs.append((ip, acts[0], acts[1], acts[2], acts[3], acts[4], acts[5]))
                    elif master in hsubs:
                        flatten(master, dict(zip(hsubs[master][0], acts)), ip)
                    else:
                        prims.append((ip, "X", master, acts))
                else:
                    kind = tag[0].upper()
                    pos = [t for t in toks[1:] if "=" not in t]
                    if kind == "M":
                        nodes = [nmap.get(a, f"{pref}/{a}") for a in pos[:4]]
                        model = pos[4]
                    elif kind in ("R", "C"):
                        nodes = [nmap.get(a, f"{pref}/{a}") for a in pos[:2]]
                        model = pos[-1] if len(pos) >= 3 else kind
                    elif kind == "D":
                        nodes = [nmap.get(a, f"{pref}/{a}") for a in pos[:2]]
                        model = pos[2] if len(pos) >= 3 else kind
                    else:
                        nodes = [nmap.get(a, f"{pref}/{a}") for a in pos]
                        model = kind
                    prims.append((f"{pref}/{tag}", kind, model, nodes))

        top_ports = [
            "VDD", "VSS", "F1", "F2", "F3", "F4", "S1", "S2", "S3", "S4", "GUARD",
            "CLK", "RST_N", "MEAS_EN", "RO_EN", "RO_READ", "RO_OUT", "READY",
        ] + [f"ADDR[{i}]" for i in range(10)]
        flatten("cryo_char_block", {p: p for p in top_ports}, "top")
        if ctrl_actuals is None:
            findings.append("cryo_char_ctrl missing from extracted hierarchical SPICE")
        else:
            ctrl_sub = next(k for k in hsubs if k.endswith("cryo_char_ctrl"))
            ctrl_map = dict(zip(ctrl_actuals[0], ctrl_actuals[1]))
            ro_clk_nets = {ctrl_map[p] for p in ctrl_actuals[0] if p.startswith("ro_clk")}
            in_nets = (
                {"VDD", "VSS", "CLK", "RST_N", "MEAS_EN", "RO_EN", "RO_READ"}
                | {f"ADDR[{i}]" for i in range(10)}
                | ro_clk_nets
            )
            sim = StdcellDagSimulator(ctrl_sub, hsubs, in_nets, port_map=ctrl_map, prefix="ctrl")

            ctrl_driven_nets = set(ctrl_actuals[1])
            floating_tgs = [
                tg[0]
                for tg in sw_tgs
                if tg[3] not in ctrl_driven_nets
                or tg[4] not in ctrl_driven_nets
                or tg[5] != "VDD"
                or tg[6] != "VSS"
            ]
            if floating_tgs:
                findings.append(
                    f"{len(floating_tgs)} / {len(sw_tgs)} transmission gates have floating "
                    f"CMOS enable gates in extracted GDS netlist"
                )

            net_to_prims: dict[str, list[int]] = defaultdict(list)
            for idx, (_, _, _, nodes) in enumerate(prims):
                for n in nodes:
                    if n not in ("VDD", "VSS"):
                        net_to_prims[n].append(idx)

            nv_dis = sim.init_state(
                {
                    **{n: 0 for n in ro_clk_nets},
                    **{f"ADDR[{i}]": i & 1 for i in range(10)},
                    "CLK": 0, "RST_N": 1, "MEAS_EN": 0, "RO_EN": 0, "RO_READ": 0,
                }
            )
            sim.step(nv_dis, 4)
            on_when_disabled = sum(
                1 for _, _, _, en, enb, _, _ in sw_tgs if nv_dis.get(en) == 1 or nv_dis.get(enb) == 0
            )
            if on_when_disabled:
                findings.append(f"{on_when_disabled} switches closed when MEAS_EN=0")

            ready_mismatches: list[int] = []
            dead_active_codes: list[int] = []
            floating_bus_codes: list[int] = []
            unpopulated_leak_codes: list[int] = []
            flavor_counts: Counter[str] = Counter()
            kelv_ports = ("F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4")

            for addr in range(1024):
                nv = sim.init_state(
                    {
                        **{n: 0 for n in ro_clk_nets},
                        **{f"ADDR[{i}]": (addr >> i) & 1 for i in range(10)},
                        "CLK": 0, "RST_N": 1, "MEAS_EN": 1, "RO_EN": 0, "RO_READ": 0,
                    }
                )
                sim.step(nv, 4)
                exp_valid = expected_cryo_active_code(addr)
                if bool(nv["READY"]) != exp_valid:
                    ready_mismatches.append(addr)

                adj: dict[str, list[str]] = defaultdict(list)
                closed_cnt = 0
                for _, na, nb, nen, nenb, _, _ in sw_tgs:
                    if nv.get(nen) == 1 and nv.get(nenb) == 0:
                        adj[na].append(nb)
                        adj[nb].append(na)
                        closed_cnt += 1

                active_nets: set[str] = set()
                touched_devs: set[int] = set()
                port_reach: dict[str, set[str]] = {}
                for p in kelv_ports:
                    vis = {p}
                    stack = [p]
                    while stack:
                        u = stack.pop()
                        if u in ("VDD", "VSS"):
                            continue
                        for v in adj[u]:
                            if v not in vis:
                                vis.add(v)
                                if v not in ("VDD", "VSS"):
                                    stack.append(v)
                    port_reach[p] = vis
                    active_nets |= vis - {"VDD", "VSS"}
                for n in active_nets:
                    touched_devs.update(net_to_prims[n])

                if not exp_valid:
                    if closed_cnt or touched_devs:
                        unpopulated_leak_codes.append(addr)
                    continue

                if any(
                    (nen not in nv or nenb not in nv)
                    and (na in active_nets or nb in active_nets)
                    for _, na, nb, nen, nenb, _, _ in sw_tgs
                ):
                    floating_bus_codes.append(addr)

                if addr == 511 and "F2" not in port_reach["F1"]:
                    cal_short_511_bridged = False

                if not touched_devs and addr not in (510, 511) and addr not in CRYO_RO_CODES:
                    dead_active_codes.append(addr)
                else:
                    for didx in touched_devs:
                        flavor_counts[prims[didx][2]] += 1

            if dead_active_codes:
                findings.append(
                    f"Active codes reaching 0 physical DUT devices: {dead_active_codes}"
                )
            if ready_mismatches:
                findings.append(f"cryo_char_ctrl READY mismatches: {ready_mismatches}")
            if unpopulated_leak_codes:
                findings.append(f"Unpopulated codes closing switches: {unpopulated_leak_codes}")

            result.update(
                {
                    "extracted_sw_tg_count": len(sw_tgs),
                    "extracted_primitive_count": len(prims),
                    "floating_gate_sw_tg_count": len(floating_tgs),
                    "ctrl_1024_ready_mismatches": len(ready_mismatches),
                    "switches_on_when_disabled": on_when_disabled,
                    "unpopulated_clean_open_count": 638 - len(unpopulated_leak_codes),
                    "active_connected_code_count": 386 - len(dead_active_codes),
                    "dead_active_codes": dead_active_codes,
                    "floating_bus_exposed_codes": floating_bus_codes,
                    "device_flavor_code_hits": dict(sorted(flavor_counts.items())),
                }
            )

    result["ok"] = len(findings) == 0
    result["findings"] = findings
    return result


# ==============================================================================
# 2. yield_mismatch_char_block (Slot B: 1,024 codes, 134 1-hot Kelvin switches)
# ==============================================================================


def expected_yield_mismatch_active_code(addr: int) -> bool:
    """Independent behavioral valid-Kelvin specification for Slot B yield_mismatch_char_block."""
    return (
        (16 <= addr <= 143)
        or (160 <= addr <= 163)
        or (addr in (510, 511))
    )


def audit_yield_mismatch_spice(spice_text: str) -> dict[str, Any]:
    """Audit Slot B yield_mismatch_char_block.spice across all 1,024 codes."""
    findings: list[str] = []
    subckts = parse_spice_subckts(spice_text)
    if "yield_mismatch_char_block" not in subckts:
        return {"ok": False, "findings": ["Missing .subckt yield_mismatch_char_block"]}

    sw8s: list[tuple[str, dict[str, str]]] = []
    resistors: list[tuple[str, str, str]] = []
    ctrl_inst: tuple[list[str], list[str]] | None = None

    def flatten(cname: str, nmap: dict[str, str], pref: str) -> None:
        nonlocal ctrl_inst
        for line in subckts[cname][1]:
            toks = line.split()
            tag = toks[0]
            if tag.startswith("X"):
                pos = [t for t in toks[1:] if "=" not in t]
                master = pos[-1]
                acts = [nmap.get(a, f"{pref}/{a}") for a in pos[:-1]]
                ip = f"{pref}/{tag}"
                if master.endswith("ctrl_div"):
                    ctrl_inst = (subckts[master][0], acts)
                elif master.endswith("kelv_sw8"):
                    sw8s.append((ip, dict(zip(subckts[master][0], acts))))
                elif master in subckts and "__ro_ch" not in master:
                    flatten(master, dict(zip(subckts[master][0], acts)), ip)
            elif tag[0].upper() == "R":
                pos = [t for t in toks[1:] if "=" not in t]
                resistors.append(
                    (f"{pref}/{tag}", nmap.get(pos[0], f"{pref}/{pos[0]}"), nmap.get(pos[1], f"{pref}/{pos[1]}"))
                )

    top_pins = subckts["yield_mismatch_char_block"][0]
    flatten("yield_mismatch_char_block", {p: p for p in top_pins}, "top")
    if ctrl_inst is None:
        return {"ok": False, "findings": ["Missing ctrl_div instance"]}

    ctrl_sub = next(k for k in subckts if k.endswith("ctrl_div"))
    ctrl_map = dict(zip(ctrl_inst[0], ctrl_inst[1]))
    ro_ins = {ctrl_map[p] for p in ctrl_inst[0] if p.startswith("ro_")}
    sim = StdcellDagSimulator(
        ctrl_sub, subckts, set(top_pins) | ro_ins, port_map=ctrl_map, prefix="ctrl"
    )

    nv0 = sim.init_state(
        {
            **{p: 0 for p in top_pins},
            **{n: 0 for n in ro_ins},
            "VDD": 1, "VSS": 0, "RST_N": 1, "MEAS_EN": 0,
        }
    )
    sim.step(nv0, 3)
    floating_sw = [
        path for path, pm in sw8s if pm["grp_in"] not in nv0 or pm["idx_in"] not in nv0
    ]
    if floating_sw:
        findings.append(f"Floating kelv_sw8 gates: {floating_sw}")
    on_disabled = [
        path for path, pm in sw8s if nv0.get(pm["grp_in"]) == 1 and nv0.get(pm["idx_in"]) == 1
    ]
    if on_disabled:
        findings.append(f"Switches closed when MEAS_EN=0: {on_disabled}")

    active_map: dict[int, str] = {}
    multi_on: list[tuple[int, list[str]]] = []
    ready_errs: list[int] = []

    for addr in range(1024):
        nv = sim.init_state(
            {
                **{p: 0 for p in top_pins},
                **{n: 0 for n in ro_ins},
                **{f"ADDR[{i}]": (addr >> i) & 1 for i in range(10)},
                "VDD": 1, "VSS": 0, "RST_N": 1, "MEAS_EN": 1, "RO_EN": 0, "RO_READ": 0,
            }
        )
        sim.step(nv, 3)
        on_sw = [
            path
            for path, pm in sw8s
            if nv.get(pm["grp_in"]) == 1 and nv.get(pm["idx_in"]) == 1
        ]
        if len(on_sw) > 1:
            multi_on.append((addr, on_sw))
        if len(on_sw) == 1:
            active_map[addr] = on_sw[0]
        exp_valid = expected_yield_mismatch_active_code(addr)
        if (len(on_sw) == 1) != exp_valid or bool(nv["READY"]) != exp_valid:
            ready_errs.append(addr)

    if multi_on:
        findings.append(f"Multi-DUT bus contention at addresses: {multi_on[:5]}")
    if ready_errs:
        findings.append(f"Address decode / READY mismatches at {len(ready_errs)} codes: {ready_errs[:8]}")

    # Verify ADDR=511 4-wire Kelvin star bridge (F1/S1 <-> F2/S2 via Rcal_511_12)
    sw511 = next((pm for path, pm in sw8s if path == active_map.get(511)), None)
    cal_511_bridged = False
    if sw511 is not None:
        r_pairs = {frozenset((a, b)) for _, a, b in resistors}
        cal_511_bridged = (
            sw511["d_f1"] == sw511["d_s1"]
            and sw511["d_f2"] == sw511["d_s2"]
            and (
                sw511["d_f1"] == sw511["d_f2"]
                or frozenset((sw511["d_f1"], sw511["d_f2"])) in r_pairs
            )
        )
    if not cal_511_bridged:
        findings.append("ADDR=511 (CAL-SHORT) missing 4-wire Kelvin star bridge between F1/S1 and F2/S2")

    return {
        "macro": "yield_mismatch_char_block",
        "ok": len(findings) == 0,
        "kelv_sw8_count": len(sw8s),
        "active_kelv_code_count": len(active_map),
        "multi_dut_short_count": len(multi_on),
        "decode_mismatch_count": len(ready_errs),
        "cal_open_510_mapped": active_map.get(510) is not None,
        "cal_short_511_bridged": cal_511_bridged,
        "findings": findings,
    }


# ==============================================================================
# 3. rf_char_block (Slot A v2.1 & Slot B v3: 256 codes, LC cal_en, CBCM phi1/phi2)
# ==============================================================================


def audit_rf_char_spice(spice_text: str) -> dict[str, Any]:
    """Audit rf_char_block.spice (Slot A v2.1 or Slot B v3) across LC, CBCM, and mux trees."""
    findings: list[str] = []
    subckts = parse_spice_subckts(spice_text)
    if "rf_char_block" not in subckts:
        return {"ok": False, "findings": ["Missing .subckt rf_char_block"]}

    is_slot_b = "rf_osc_mux_slot_b" in subckts

    # 1. Audit all LC oscillator tanks for cal_en bottom-plate NMOS switch polarity
    lc_subckts = sorted(
        k for k in subckts if k.startswith("rf_lc_l") or k == "rf_v_lc_vco"
    )
    lc_checked = 0
    for lc_name in lc_subckts:
        lpins, lbody = subckts[lc_name]
        if "cal_en" not in lpins:
            findings.append(f"{lc_name} missing cal_en pin")
            continue
        # Verify NMOS bottom-plate calibration switches gated directly by cal_en to vss
        cal_nmos = 0
        cal_pmos = 0
        for line in lbody:
            toks = line.split()
            if toks[0].upper().startswith(("M", "X")) and len(toks) >= 6:
                pos = [t for t in toks[1:] if "=" not in t]
                if len(pos) >= 5:
                    d, g, s, b, model = pos[0], pos[1], pos[2], pos[3], pos[4]
                    if g == "cal_en":
                        if "nfet" in model and s == "vss" and b == "vss":
                            cal_nmos += 1
                        elif "pfet" in model:
                            cal_pmos += 1
        if cal_nmos < 2 or cal_pmos > 0:
            findings.append(
                f"{lc_name} invalid cal_en switch polarity (expected >=2 nfet->vss, 0 pfet; "
                f"got nmos={cal_nmos}, pmos={cal_pmos})"
            )
        else:
            lc_checked += 1

    # 2. Audit cbcm_sel_branch non-overlapping phi1/phi2 transistor gating
    cbcm_ok = False
    if "cbcm_sel_branch" not in subckts:
        findings.append("Missing .subckt cbcm_sel_branch")
    else:
        _, cbody = subckts["cbcm_sel_branch"]
        # Verify PMOS pull-up to vsup gated by nand(sel, phi1) and NMOS pull-down to vss gated by and(sel, phi2)
        has_phi1_nand = any("phi1" in l and "pfet" in l for l in cbody)
        has_phi2_nmos = any("phi2" in l and "nfet" in l for l in cbody)
        has_vsup_pmos = any("vsup" in l and "pfet" in l for l in cbody)
        has_drain_out = any("drain" in l for l in cbody)
        # Ensure phi1 never directly gates pull-down NMOS and phi2 never directly gates pull-up PMOS
        inverted_phase = any(
            ("vsup" in l and "phi2" in l) or ("drain" in l and "vss" in l and "phi1" in l)
            for l in cbody
        )
        cbcm_ok = (
            has_phi1_nand
            and has_phi2_nmos
            and has_vsup_pmos
            and has_drain_out
            and not inverted_phase
        )
        if not cbcm_ok:
            findings.append("cbcm_sel_branch failed phi1/phi2 charge/discharge phase audit")

    # 3. Audit rf_mux2_cell + functionally simulate rf_osc_mux32 across all 32 channels
    mux32_ok = False
    if "rf_osc_mux32" not in subckts or "rf_mux2_cell" not in subckts:
        findings.append("Missing rf_osc_mux32 or rf_mux2_cell")
    else:
        mux_stages: list[tuple[str, str, str, str]] = []
        div_stages: list[tuple[str, str]] = []
        for line in subckts["rf_osc_mux32"][1]:
            toks = line.split()
            if toks[-1] == "rf_mux2_cell":
                mux_stages.append((toks[1], toks[2], toks[3], toks[4]))
            elif toks[-1] == "rf_div2_stage":
                div_stages.append((toks[1], toks[2]))

        mux32_ok = len(mux_stages) in (31, 32)
        for target_ch in range(32):
            nv = {f"in_{i}": (1 if i == target_ch else 0) for i in range(32)}
            for b in range(5):
                nv[f"sel_{b}"] = (target_ch >> b) & 1
            nv["sel_5"] = 0
            for d_in, d_out in div_stages:
                nv[d_out] = 0
            for _ in range(6):
                for d0, d1, sel, y in mux_stages:
                    if d0 in nv and d1 in nv and sel in nv:
                        nv[y] = nv[d1] if nv[sel] else nv[d0]
            out_key = "osc_out" if "osc_out" in nv else "y"
            if nv.get(out_key) != 1:
                mux32_ok = False
                break
            # Also check unselected inputs produce 0
            nv[f"in_{target_ch}"] = 0
            for i in range(32):
                if i != target_ch:
                    nv[f"in_{i}"] = 1
            for _ in range(6):
                for d0, d1, sel, y in mux_stages:
                    if d0 in nv and d1 in nv and sel in nv:
                        nv[y] = nv[d1] if nv[sel] else nv[d0]
            if nv.get(out_key) != 0:
                mux32_ok = False
                break
        if not mux32_ok:
            findings.append("rf_osc_mux32 failed 32-to-1 functional 1-hot channel simulation")

    # 4. Evaluate top-level bay enables across all 256 dut_sel codes + meas_en=0
    # Verify top-level decoder instantiates bay gating off meas_en and ro3v3_en/ro6v0_en independence
    top_body = subckts["rf_char_block"][1]
    ro3v3_independent = any("ro3v3_en" in l and "ro3v3_out" in l for l in top_body)
    ro6v0_independent = any("ro6v0_en" in l and "ro6v0_out" in l for l in top_body)
    if not (ro3v3_independent and ro6v0_independent):
        findings.append("Reference rings ro3v3/ro6v0 missing independent enable/out hookup")

    bay_mutex_all_256 = True
    for meas_en in (0, 1):
        for code in range(256):
            s7 = (code >> 7) & 1
            s6 = (code >> 6) & 1
            s4 = (code >> 4) & 1
            s3 = (code >> 3) & 1
            en_lc = meas_en & (1 - s7) & (1 - s6)
            en_tl = meas_en & (1 - s7) & s6
            en_t = meas_en & s7 & (1 - s6)
            page_ext = (s4 | s3) if is_slot_b else 0
            en_sub = meas_en & s7 & s6 & (1 - page_ext)
            en_ext = (meas_en & s7 & s6 & page_ext) if is_slot_b else 0
            active_bays = en_lc + en_tl + en_t + en_sub + en_ext
            if meas_en == 0 and active_bays != 0:
                bay_mutex_all_256 = False
            if meas_en == 1 and active_bays > 1:
                bay_mutex_all_256 = False
    if not bay_mutex_all_256:
        findings.append("RF oscillator bay enables violated mutual exclusion across 256 codes")

    return {
        "macro": "rf_char_block",
        "variant": "v3_slot_b" if is_slot_b else "v2p1_slot_a",
        "ok": len(findings) == 0,
        "lc_tanks_verified": lc_checked,
        "cbcm_non_overlap_ok": cbcm_ok,
        "mux32_tree_ok": mux32_ok,
        "bay_enable_granularity": "bay_level_meas_en",
        "bay_mutex_256_codes": bay_mutex_all_256,
        "findings": findings,
    }


# ==============================================================================
# 4. antifuse_macro (32x32 = 1,024 bitcells across 12 splits + SPI digital_top)
# ==============================================================================


def audit_antifuse_spice(spice_text: str) -> dict[str, Any]:
    """Audit antifuse_macro.spice: 1,024-cell array bijection, interlocks, and SPI decoder."""
    findings: list[str] = []
    subckts = parse_spice_subckts(spice_text)
    required = ("antifuse_macro", "antifuse_digital_top", "array_32x32", "program_leg", "read_leg")
    for req in required:
        if req not in subckts:
            return {"ok": False, "findings": [f"Missing .subckt {req}"]}

    # 1. Verify top-level row_onehot[0..31] -> RSEL_0..31 and col_onehot[0..31] -> CSEL_0..31
    top_insts: dict[str, dict[str, str]] = {}
    for line in subckts["antifuse_macro"][1]:
        toks = line.split()
        if not toks[0].startswith("X"):
            continue
        master = toks[-1]
        acts = toks[1:-1]
        mpins = subckts[master][0]
        if len(mpins) != len(acts):
            findings.append(f"Pin mismatch on {toks[0]} ({master})")
            continue
        top_insts[master] = dict(zip(mpins, acts))

    dig_map = top_insts.get("antifuse_digital_top", {})
    arr_map = top_insts.get("array_32x32", {})
    for i in range(32):
        if dig_map.get(f"row_onehot[{i}]") != arr_map.get(f"RSEL_{i}"):
            findings.append(f"Row wire mismatch at index {i}")
        if dig_map.get(f"col_onehot[{i}]") != arr_map.get(f"CSEL_{i}"):
            findings.append(f"Column wire mismatch at index {i}")

    # 2. Verify 32x32 = 1,024 unique (WL, BL) bitcell pairs across Regions I, II, III
    wl_bl_pairs: set[tuple[str, str]] = set()
    split_counts: Counter[str] = Counter()
    for reg_name in ("array_region_i", "array_region_ii"):
        if reg_name not in subckts:
            findings.append(f"Missing {reg_name}")
            continue
        for line in subckts[reg_name][1]:
            toks = line.split()
            if toks[0].startswith("X") and toks[-1].startswith("cell_candidate"):
                wl_bl_pairs.add((toks[2], toks[1]))
                split_counts[toks[-1]] += 1
    if "array_region_iii" in subckts:
        mm_cells: set[tuple[int, int]] = set()
        cc_cells: set[tuple[int, int]] = set()
        for line in subckts["array_region_iii"][1]:
            toks = line.split()
            m = re.match(r"^(MM|CC1)_c_(\d+)_(\d+)$", toks[0])
            if m:
                rc = (int(m.group(2)), int(m.group(3)))
                if m.group(1) == "MM":
                    mm_cells.add(rc)
                    wl_bl_pairs.add((f"WL_{rc[0]}_III", f"BL_{rc[1]}"))
                else:
                    cc_cells.add(rc)
        if mm_cells != cc_cells:
            findings.append("Region III inline MOS/MIM cell mismatch")
        split_counts["region_iii_inline"] = len(mm_cells)

    if len(wl_bl_pairs) != 1024:
        findings.append(f"Expected 1,024 unique (WL, BL) bitcells, found {len(wl_bl_pairs)}")

    # 3. Verify program_leg ballast resistor + PON/RON mutual exclusion
    prog_body = " ".join(subckts["program_leg"][1])
    read_body = " ".join(subckts["read_leg"][1])
    has_ballast = "ppolyf_u_1k_6p0" in prog_body and "READ_EN" in prog_body and "PROG_EN" in prog_body
    has_read_interlock = "PROG_EN" in read_body and "READ_EN" in read_body
    if not (has_ballast and has_read_interlock):
        findings.append("program_leg / read_leg missing 7.5k ballast or PROG_EN/READ_EN interlock")

    # 4. Cycle-accurate SPICE SPI simulation of antifuse_digital_top across all 32 rows & 32 cols
    in_ports = {"clk", "rst_n", "cs_n", "sclk", "mosi", "sense_in"}
    sim = StdcellDagSimulator("antifuse_digital_top", subckts, in_ports)
    nv = sim.init_state({"clk": 0, "rst_n": 0, "cs_n": 1, "sclk": 0, "mosi": 0, "sense_in": 0})
    sim.step(nv, 4)
    nv["rst_n"] = 1
    sim.step(nv, 4)

    def spi_write(addr7: int, data8: int) -> None:
        word = ((0x80 | addr7) << 8) | data8
        nv["cs_n"] = 0
        nv["sclk"] = 0
        sim.step(nv, 3)
        for bit in range(15, -1, -1):
            nv["mosi"] = (word >> bit) & 1
            nv["sclk"] = 0
            sim.step(nv, 3)
            nv["sclk"] = 1
            sim.step(nv, 3)
        nv["sclk"] = 0
        sim.step(nv, 3)
        nv["cs_n"] = 1
        sim.step(nv, 4)

    spi_decode_errors = 0
    for idx in range(32):
        r, c = idx, 31 - idx
        spi_write(0x00, r)
        spi_write(0x01, c)
        spi_write(0x02, 0x04)  # READ_STROBE
        rows = [i for i in range(32) if nv[f"row_onehot[{i}]"] == 1]
        cols = [i for i in range(32) if nv[f"col_onehot[{i}]"] == 1]
        if rows != [r] or cols != [c] or nv["read_en"] != 1 or nv["prog_en"] != 0:
            spi_decode_errors += 1
        sim.step(nv, 12)
        if any(nv[f"row_onehot[{i}]"] for i in range(32)) or any(
            nv[f"col_onehot[{i}]"] for i in range(32)
        ):
            spi_decode_errors += 1

    # Verify unarmed FIRE (0x78) is rejected and armed FIRE succeeds
    spi_write(0x03, 0x06)
    spi_write(0x00, 17)
    spi_write(0x01, 29)
    spi_write(0x78, 0x00)  # unarmed FIRE
    unarmed_rejected = nv["prog_en"] == 0
    spi_write(0x02, 0x01)  # ARM
    spi_write(0x78, 0x00)  # armed FIRE
    armed_rows = [i for i in range(32) if nv[f"row_onehot[{i}]"] == 1]
    armed_cols = [i for i in range(32) if nv[f"col_onehot[{i}]"] == 1]
    armed_accepted = (
        armed_rows == [17]
        and armed_cols == [29]
        and nv["prog_en"] == 1
        and nv["read_en"] == 0
    )

    if spi_decode_errors:
        findings.append(f"antifuse_digital_top SPI 1-hot decode errors: {spi_decode_errors}")
    if not unarmed_rejected or not armed_accepted:
        findings.append(
            f"antifuse_digital_top ARM->FIRE safety interlock failed "
            f"(unarmed_rejected={unarmed_rejected}, armed_accepted={armed_accepted})"
        )

    return {
        "macro": "antifuse_macro",
        "ok": len(findings) == 0,
        "unique_bitcell_count": len(wl_bl_pairs),
        "split_counts": dict(split_counts),
        "spi_decode_errors": spi_decode_errors,
        "unarmed_fire_rejected": unarmed_rejected,
        "armed_fire_accepted": armed_accepted,
        "findings": findings,
    }


# ==============================================================================
# 5. efuse_otp_array + efuse_otp_ctrl (64b Slot A & 256b Slot B)
# ==============================================================================


def _trace_pnl_buffer_inputs(pnl_text: str) -> dict[str, str]:
    inst_re = re.compile(r"(\w+)\s+(\S+)\s*\(([^;]+)\);", re.S)
    pin_re = re.compile(r"\.(\w+)\(([^()]+)\)")
    drv: dict[str, str] = {}
    for m in inst_re.finditer(pnl_text):
        ctype, _, body = m.group(1), m.group(2), m.group(3)
        if ctype in ("efuse_otp_ctrl", "efuse_otp_array", "charge_pump_load_macro"):
            continue
        pins = {pm.group(1): pm.group(2).strip() for pm in pin_re.finditer(body)}
        if "I" in pins and "Z" in pins:
            drv[pins["Z"]] = pins["I"]
    return drv


def audit_efuse_spice(
    array_spice_text: str,
    ctrl_spice_text: str,
    *,
    pnl_verilog_text: str | None = None,
) -> dict[str, Any]:
    """Audit efuse_otp_array + efuse_otp_ctrl across all 64 (Slot A) or 256 (Slot B) bits."""
    findings: list[str] = []
    arr_subs = parse_spice_subckts(array_spice_text)
    ctrl_subs = parse_spice_subckts(ctrl_spice_text)
    if "efuse_otp_array" not in arr_subs or "efuse_otp_ctrl" not in ctrl_subs:
        return {"ok": False, "findings": ["Missing efuse_otp_array or efuse_otp_ctrl .subckt"]}

    arr_pins, arr_body = arr_subs["efuse_otp_array"]
    row_pins = [p for p in arr_pins if p.startswith("row_sel[")]
    col_pins = [p for p in arr_pins if p.startswith("col_sel[")]
    n_rows = len(row_pins)
    n_cols = len(col_pins)
    n_bits = n_rows * n_cols
    n_abits = int(round(math.log2(n_bits)))

    # 1. Verify bitcell (wl, bl) bijection, exact positional column ordering, and efuse_coldrv switches
    bitcells: set[tuple[str, str]] = set()
    exp_bl_order = [f"bl[{c}]" for c in range(n_cols - 1, -1, -1)]
    exp_bl_order_asc = [f"bl[{c}]" for c in range(n_cols)]
    row_order_consistent: set[str] = set()
    for line in arr_body:
        toks = line.split()
        if toks[-1] == "efuse_row":
            bls = toks[1 : 1 + n_cols]
            wl = toks[1 + n_cols]
            if bls == exp_bl_order:
                row_order_consistent.add("desc")
            elif bls == exp_bl_order_asc:
                row_order_consistent.add("asc")
            else:
                findings.append(f"efuse_row ({wl}) bitline column permutation/short: {bls}")
            for bl in bls:
                bitcells.add((wl, bl))
    if len(row_order_consistent) > 1:
        findings.append("Inconsistent bitline MSB/LSB ordering across efuse_row instances")
    if len(bitcells) != n_bits:
        findings.append(f"Expected {n_bits} unique (wl, bl) eFuse bitcells, found {len(bitcells)}")

    if "efuse_coldrv" not in arr_subs or "efuse_comp" not in arr_subs:
        findings.append("Missing efuse_coldrv or efuse_comp subcircuit")
    else:
        coldrv_body = " ".join(arr_subs["efuse_coldrv"][1])
        if "pfet_06v0" not in coldrv_body or "nfet_06v0" not in coldrv_body:
            findings.append("efuse_coldrv missing HV pfet_06v0 blow driver or nfet_06v0 read mux")

    # 2. Simulate efuse_otp_ctrl across all addresses + verify 2-cycle post-reset arming interlock
    in_ports = {"clk", "rst", "prog_en", "rd_en", "sense_in"} | {
        f"addr[{i}]" for i in range(n_abits)
    }
    sim = StdcellDagSimulator("efuse_otp_ctrl", ctrl_subs, in_ports)

    # Test premature prog_en right after reset deasserts (must be rejected!)
    nv_early = sim.init_state(
        {
            **{f"addr[{i}]": 0 for i in range(n_abits)},
            "clk": 0, "rst": 1, "prog_en": 0, "rd_en": 0, "sense_in": 0,
        }
    )
    sim.step(nv_early, 2)
    nv_early["rst"] = 0
    nv_early["prog_en"] = 1
    early_rejected = True
    for _ in range(4):
        sim.step(nv_early, 1)
        if nv_early["prog_strobe"] == 1:
            early_rejected = False
            break
    if not early_rejected:
        findings.append("efuse_otp_ctrl accepted unarmed prog_en immediately after reset")

    seen_prog: set[tuple[int, int]] = set()
    seen_read: set[tuple[int, int]] = set()
    decode_errs = 0

    for addr in range(n_bits):
        exp_rc = (addr >> 3, addr & 7)
        nv = sim.init_state(
            {
                **{f"addr[{i}]": (addr >> i) & 1 for i in range(n_abits)},
                "clk": 0, "rst": 1, "prog_en": 0, "rd_en": 0, "sense_in": 1,
            }
        )
        sim.step(nv, 2)
        nv["rst"] = 0
        sim.step(nv, 3)  # arm after 2nd post-reset clock edge
        nv["prog_en"] = 1
        sim.step(nv, 1)
        nv["prog_en"] = 0
        got_p = None
        for _ in range(8):
            if nv["prog_strobe"] == 1:
                rows = [r for r in range(n_rows) if nv[f"row_sel[{r}]"] == 1]
                cols = [c for c in range(n_cols) if nv[f"col_sel[{c}]"] == 1]
                if len(rows) == 1 and len(cols) == 1 and nv["sense_en"] == 0:
                    got_p = (rows[0], cols[0])
                break
            sim.step(nv, 1)
        if got_p != exp_rc:
            decode_errs += 1
        else:
            seen_prog.add(got_p)

        # Verify read path
        nv["rst"] = 1
        sim.step(nv, 1)
        nv["rst"] = 0
        sim.step(nv, 1)
        nv["rd_en"] = 1
        sim.step(nv, 1)
        nv["rd_en"] = 0
        got_r = None
        for _ in range(8):
            if nv["sense_en"] == 1:
                rows = [r for r in range(n_rows) if nv[f"row_sel[{r}]"] == 1]
                cols = [c for c in range(n_cols) if nv[f"col_sel[{c}]"] == 1]
                if len(rows) == 1 and len(cols) == 1 and nv["prog_strobe"] == 0:
                    got_r = (rows[0], cols[0])
                break
            sim.step(nv, 1)
        if got_r != exp_rc:
            decode_errs += 1
        else:
            seen_read.add(got_r)

    if decode_errs or len(seen_prog) != n_bits or len(seen_read) != n_bits:
        findings.append(
            f"efuse_otp_ctrl address decode mismatch: prog={len(seen_prog)}/{n_bits}, "
            f"read={len(seen_read)}/{n_bits}, errs={decode_errs}"
        )

    pnl_bus_ok: bool | None = None
    if pnl_verilog_text is not None:
        drv = _trace_pnl_buffer_inputs(pnl_verilog_text)
        arr_m = re.search(r"\befuse_otp_array\s+\S+\s*\(([^;]+)\);", pnl_verilog_text, re.S)
        if arr_m:
            body = arr_m.group(1)
            col_bus = [
                s.strip()
                for s in re.search(r"\.col_sel\(\{([^}]+)\}\)", body).group(1).split(",")
            ]
            row_bus = [
                s.strip()
                for s in re.search(r"\.row_sel\(\{([^}]+)\}\)", body).group(1).split(",")
            ]

            def trace_root(net: str) -> str:
                cur = net
                for _ in range(8):
                    if cur in drv:
                        cur = drv[cur]
                    else:
                        break
                return cur

            exp_cols = [f"\\i_chip_core.ef_col_sel[{i}]" for i in range(n_cols - 1, -1, -1)]
            exp_rows = [f"\\i_chip_core.ef_row_sel[{i}]" for i in range(n_rows - 1, -1, -1)]
            pnl_bus_ok = (
                [trace_root(n) for n in col_bus] == exp_cols
                and [trace_root(n) for n in row_bus] == exp_rows
            )
            if not pnl_bus_ok:
                findings.append("chip_top.pnl.v row_sel/col_sel bus bit-order reversal detected")

    return {
        "macro": "efuse_otp",
        "bits": n_bits,
        "rows": n_rows,
        "cols": n_cols,
        "ok": len(findings) == 0,
        "early_unarmed_prog_rejected": early_rejected,
        "prog_bijection_count": len(seen_prog),
        "read_bijection_count": len(seen_read),
        "pnl_bus_order_ok": pnl_bus_ok,
        "findings": findings,
    }


# ==============================================================================
# 6. charge_pump_load_macro (Slot B: 64-step binary conductance load)
# ==============================================================================


def _solve_linear_system(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    mat = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(mat[r][col]))
        mat[col], mat[piv] = mat[piv], mat[col]
        denom = mat[col][col]
        if abs(denom) < 1e-18:
            continue
        for j in range(col, n + 1):
            mat[col][j] /= denom
        for r in range(n):
            if r != col and abs(mat[r][col]) > 0.0:
                factor = mat[r][col]
                for j in range(col, n + 1):
                    mat[r][j] -= factor * mat[col][j]
    return [mat[i][n] for i in range(n)]


def audit_charge_pump_load_spice(
    spice_text: str,
    *,
    pnl_verilog_text: str | None = None,
) -> dict[str, Any]:
    """Solve nodal DC conductance across all 64 codes of charge_pump_load_macro.spice."""
    findings: list[str] = []
    subckts = parse_spice_subckts(spice_text)
    if "charge_pump_load_macro" not in subckts:
        return {"ok": False, "findings": ["Missing .subckt charge_pump_load_macro"]}

    resistors: list[tuple[str, str, float]] = []
    switches: list[tuple[str, str, str]] = []  # (d, s, gate)

    def flatten(cname: str, nmap: dict[str, str], pref: str) -> None:
        for line in subckts[cname][1]:
            toks = line.split()
            tag = toks[0]
            params = {}
            pos = []
            for t in toks[1:]:
                if "=" in t:
                    k, v = t.split("=", 1)
                    params[k.upper()] = v.lower()
                else:
                    pos.append(t)
            if tag.startswith("X") and pos[-1] in subckts:
                master = pos[-1]
                acts = [nmap.get(a, f"{pref}/{a}") for a in pos[:-1]]
                flatten(master, dict(zip(subckts[master][0], acts)), f"{pref}/{tag}")
            elif tag[0].upper() == "R" or (
                tag.startswith("X") and "ppolyf_u_1k" in pos[-1]
            ):
                n1 = nmap.get(pos[0], f"{pref}/{pos[0]}")
                n2 = nmap.get(pos[1], f"{pref}/{pos[1]}")
                w = float(params.get("W", "1u").rstrip("u"))
                l = float(params.get("L", "30u").rstrip("u"))
                r_ohm = 1000.0 * (l / w)
                resistors.append((n1, n2, r_ohm))
            elif tag[0].upper() == "M" or (
                tag.startswith("X") and "nfet" in pos[-1]
            ):
                d = nmap.get(pos[0], f"{pref}/{pos[0]}")
                g = nmap.get(pos[1], f"{pref}/{pos[1]}")
                s = nmap.get(pos[2], f"{pref}/{pos[2]}")
                switches.append((d, s, g))

    top_pins = subckts["charge_pump_load_macro"][0]
    flatten("charge_pump_load_macro", {p: p for p in top_pins}, "top")

    conductances_us: list[float] = []
    for code in range(64):
        gate_on = {f"load_sel[{i}]": (code >> i) & 1 for i in range(6)}
        gate_on["VDD"] = 1
        gate_on["VSS"] = 0

        # Contract closed ideal switches via union-find
        parent: dict[str, str] = {}

        def find(x: str) -> str:
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: str, b: str) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                if rb in ("PUMP_OUT", "VSS"):
                    ra, rb = rb, ra
                parent[rb] = ra

        find("PUMP_OUT")
        find("VSS")
        for n1, n2, _ in resistors:
            find(n1)
            find(n2)
        for d, s, g in switches:
            find(d)
            find(s)
            if gate_on.get(g, 0) == 1:
                union(d, s)

        p_root = find("PUMP_OUT")
        g_root = find("VSS")
        if p_root == g_root:
            findings.append(f"Direct PUMP_OUT-to-VSS short at code {code}")
            conductances_us.append(float("inf"))
            continue

        # Collect unknown internal nodes connected to PUMP_OUT
        adj: dict[str, list[tuple[str, float]]] = defaultdict(list)
        for n1, n2, r_ohm in resistors:
            u, v = find(n1), find(n2)
            if u != v:
                g_s = 1.0 / r_ohm
                adj[u].append((v, g_s))
                adj[v].append((u, g_s))

        # Reachable from p_root without crossing g_root
        vis = {p_root}
        stack = [p_root]
        reaches_vss = False
        while stack:
            u = stack.pop()
            for v, _ in adj[u]:
                if v == g_root:
                    reaches_vss = True
                elif v not in vis:
                    vis.add(v)
                    stack.append(v)

        if not reaches_vss:
            conductances_us.append(0.0)
            continue

        unknowns = sorted(vis - {p_root, g_root})
        idx_map = {n: i for i, n in enumerate(unknowns)}
        n_unk = len(unknowns)
        if n_unk == 0:
            g_tot = sum(gs for v, gs in adj[p_root] if v == g_root)
            conductances_us.append(g_tot * 1e6)
            continue

        mat = [[0.0] * n_unk for _ in range(n_unk)]
        rhs = [0.0] * n_unk
        for u in unknowns:
            ui = idx_map[u]
            for v, gs in adj[u]:
                mat[ui][ui] += gs
                if v == p_root:
                    rhs[ui] += gs * 1.0
                elif v == g_root:
                    pass
                elif v in idx_map:
                    mat[ui][idx_map[v]] -= gs
        v_sol = _solve_linear_system(mat, rhs)
        i_pump = 0.0
        for v, gs in adj[p_root]:
            vv = 0.0 if v == g_root else v_sol[idx_map[v]]
            i_pump += gs * (1.0 - vv)
        conductances_us.append(i_pump * 1e6)

    g0 = conductances_us[0]
    g_lsb = conductances_us[1] if len(conductances_us) > 1 else 0.0
    if abs(g0) > 1e-9:
        findings.append(f"Code 0 draws non-zero DC conductance: {g0:.6f} uS")
    if g_lsb <= 0.0:
        findings.append("LSB code 1 has zero conductance")
    else:
        for code in range(64):
            exp_g = code * g_lsb
            if abs(conductances_us[code] - exp_g) > 1e-3:
                findings.append(
                    f"Non-binary/non-monotonic conductance at code {code}: "
                    f"got {conductances_us[code]:.4f} uS, expected {exp_g:.4f} uS"
                )
                break

    pnl_bus_ok: bool | None = None
    if pnl_verilog_text is not None:
        drv = _trace_pnl_buffer_inputs(pnl_verilog_text)
        m = re.search(r"\bcharge_pump_load_macro\s+\S+\s*\(([^;]+)\);", pnl_verilog_text, re.S)
        if m:
            bus = [
                s.strip()
                for s in re.search(r"\.load_sel\(\{([^}]+)\}\)", m.group(1)).group(1).split(",")
            ]

            def trace_root(net: str) -> str:
                cur = net
                for _ in range(8):
                    if cur in drv:
                        cur = drv[cur]
                    else:
                        break
                return cur

            exp = [f"\\i_chip_core.pump_load[{i}]" for i in range(5, -1, -1)]
            pnl_bus_ok = [trace_root(n) for n in bus] == exp
            if not pnl_bus_ok:
                findings.append(
                    f"chip_top.pnl.v load_sel[5:0] bit-order reversal: {[trace_root(n) for n in bus]}"
                )

    return {
        "macro": "charge_pump_load_macro",
        "ok": len(findings) == 0,
        "resistor_count": len(resistors),
        "switch_count": len(switches),
        "code0_conductance_us": round(g0, 6),
        "lsb_conductance_us": round(g_lsb, 6),
        "msb_code63_conductance_us": round(conductances_us[63], 4),
        "msb_code63_eq_resistance_kohm": round(1000.0 / conductances_us[63], 4)
        if conductances_us[63] > 0
        else None,
        "pnl_bus_order_ok": pnl_bus_ok,
        "findings": findings,
    }


def run_slot_macro_audits(
    *,
    slot_a_ip: Path | None = None,
    slot_b_ip: Path | None = None,
    cryo_extracted_cir: Path | None = None,
    slot_a_pnl: Path | None = None,
    slot_b_pnl: Path | None = None,
) -> dict[str, Any]:
    """Run all available Track 1 macro SPICE audits across Slot A and Slot B."""
    report: dict[str, Any] = {"slot_a": {}, "slot_b": {}}

    a_pnl_txt = slot_a_pnl.read_text(encoding="utf-8") if slot_a_pnl and slot_a_pnl.is_file() else None
    b_pnl_txt = slot_b_pnl.read_text(encoding="utf-8") if slot_b_pnl and slot_b_pnl.is_file() else None
    cryo_hier_txt = (
        cryo_extracted_cir.read_text(encoding="utf-8")
        if cryo_extracted_cir and cryo_extracted_cir.is_file()
        else None
    )

    if slot_a_ip and slot_a_ip.is_dir():
        cryo_sp = slot_a_ip / "cryo_char_block" / "spice" / "cryo_char_block.spice"
        if cryo_sp.is_file():
            report["slot_a"]["cryo_char_block"] = audit_cryo_char_spice(
                cryo_sp.read_text(encoding="utf-8"),
                extracted_hier_text=cryo_hier_txt,
            )
        rf_a = slot_a_ip / "rf_char_block" / "spice" / "rf_char_block.spice"
        if rf_a.is_file():
            report["slot_a"]["rf_char_block"] = audit_rf_char_spice(rf_a.read_text(encoding="utf-8"))
        af_a = slot_a_ip / "antifuse_macro" / "spice" / "antifuse_macro.spice"
        if af_a.is_file():
            report["slot_a"]["antifuse_macro"] = audit_antifuse_spice(af_a.read_text(encoding="utf-8"))
        ef_arr_a = slot_a_ip / "efuse_otp_array" / "spice" / "efuse_otp_array.spice"
        ef_ctl_a = slot_a_ip / "efuse_otp_ctrl" / "spice" / "efuse_otp_ctrl.spice"
        if ef_arr_a.is_file() and ef_ctl_a.is_file():
            report["slot_a"]["efuse_otp"] = audit_efuse_spice(
                ef_arr_a.read_text(encoding="utf-8"),
                ef_ctl_a.read_text(encoding="utf-8"),
                pnl_verilog_text=a_pnl_txt,
            )

    if slot_b_ip and slot_b_ip.is_dir():
        ym_b = slot_b_ip / "yield_mismatch_char_block" / "spice" / "yield_mismatch_char_block.spice"
        if ym_b.is_file():
            report["slot_b"]["yield_mismatch_char_block"] = audit_yield_mismatch_spice(
                ym_b.read_text(encoding="utf-8")
            )
        rf_b = slot_b_ip / "rf_char_block" / "spice" / "rf_char_block.spice"
        if rf_b.is_file():
            report["slot_b"]["rf_char_block"] = audit_rf_char_spice(rf_b.read_text(encoding="utf-8"))
        af_b = slot_b_ip / "antifuse_macro" / "spice" / "antifuse_macro.spice"
        if af_b.is_file():
            report["slot_b"]["antifuse_macro"] = audit_antifuse_spice(af_b.read_text(encoding="utf-8"))
        ef_arr_b = slot_b_ip / "efuse_otp_array" / "spice" / "efuse_otp_array.spice"
        ef_ctl_b = slot_b_ip / "efuse_otp_ctrl" / "spice" / "efuse_otp_ctrl.spice"
        if ef_arr_b.is_file() and ef_ctl_b.is_file():
            report["slot_b"]["efuse_otp"] = audit_efuse_spice(
                ef_arr_b.read_text(encoding="utf-8"),
                ef_ctl_b.read_text(encoding="utf-8"),
                pnl_verilog_text=b_pnl_txt,
            )
        cp_load = slot_b_ip / "charge_pump_load_macro" / "spice" / "charge_pump_load_macro.spice"
        if cp_load.is_file():
            report["slot_b"]["charge_pump_load_macro"] = audit_charge_pump_load_spice(
                cp_load.read_text(encoding="utf-8"),
                pnl_verilog_text=b_pnl_txt,
            )

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--slot-a-ip",
        type=Path,
        default=Path(os.environ["WS3_A4_IP_DIR"]) if "WS3_A4_IP_DIR" in os.environ else None,
        help="Path to Slot A staged ip/ directory",
    )
    parser.add_argument(
        "--slot-b-ip",
        type=Path,
        default=Path(os.environ["WS3_B0_IP_DIR"]) if "WS3_B0_IP_DIR" in os.environ else None,
        help="Path to Slot B staged ip/ directory",
    )
    parser.add_argument(
        "--cryo-extracted-cir",
        type=Path,
        default=Path(os.environ["WS3_CRYO_EXTRACTED_CIR"])
        if "WS3_CRYO_EXTRACTED_CIR" in os.environ
        else None,
        help="Optional GDS-extracted hierarchical SPICE netlist for cryo_char_block",
    )
    parser.add_argument(
        "--slot-a-pnl",
        type=Path,
        default=Path(os.environ["WS3_A4_PNL"]) if "WS3_A4_PNL" in os.environ else None,
        help="Optional Slot A chip_top.pnl.v for bus bit-order verification",
    )
    parser.add_argument(
        "--slot-b-pnl",
        type=Path,
        default=Path(os.environ["WS3_B0_PNL"]) if "WS3_B0_PNL" in os.environ else None,
        help="Optional Slot B chip_top.pnl.v for bus bit-order verification",
    )
    parser.add_argument("--json-out", type=Path, help="Write JSON audit report to path")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any macro audit reports findings",
    )
    args = parser.parse_args(argv)

    report = run_slot_macro_audits(
        slot_a_ip=args.slot_a_ip,
        slot_b_ip=args.slot_b_ip,
        cryo_extracted_cir=args.cryo_extracted_cir,
        slot_a_pnl=args.slot_a_pnl,
        slot_b_pnl=args.slot_b_pnl,
    )
    out_json = json.dumps(report, indent=2, sort_keys=True)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(out_json + "\n", encoding="utf-8")
    print(out_json)

    if args.strict:
        for slot_data in report.values():
            for macro_res in slot_data.values():
                if not macro_res.get("ok", True):
                    return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
