#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Mixed-signal `ngspice` transient & DC "Virtual Silicon" verification audit on analog loops.

Executes transistor-level `ngspice` simulations against GF180MCU-D `sm141064.ngspice` models
across `tt` (`25 C`), `ss` (`125 C`), and `ff` (`-40 C`) on the physical macro subcircuits:

1. Check 2.1 — GHz `LC` VCO Startup, `dC_ref` Shift, & `/2`..`/32` Divider Toggle Margin
   (`rf_char_block` Slot A `rf_lc_l1_base` & Slot B `rf_lc_l8_sym_din180`, `rf_lc_l10_pgs`):
   - Verifies differential tank startup from thermal/supply perturbation (`g_m * R_p > 1`)
     and negative `dC_ref` switched-MIM calibration shift (`delta_f < 0`) across all corners;
   - Characterizes the as-built `rf_div2_stage` TSPC (`D=Q` + `s1` crowbar) and DC-coupled
     `Xmbuf` `SS 125 C` bias-starvation silicon defects uncovered by this audit, alongside
     full multi-corner verification of the in-tile 2-gate `rf_div2_stage` + AC-coupled
     self-biased `Xmbuf` remedy (`f_div2 = f_tank / 2`, `f_div32 = f_tank / 32` down to `RO_OUT`).
2. Check 2.2 — `current_adc_macro` + Synchronous 2-FF Reset/Precharge Closed-Loop Transient:
   - Simulates `current_adc_macro.spice` across `1 nA`, `10 nA`, `100 nA`, and `1 uA` (`R1`
     & `R2`) across `tt`/`ss`/`ff`, verifying upward `amp_out` integration across `v_trip`,
     `comp_out = 1` trip polarity, zero lockup, complete capacitor reset discharge to `vbias`,
     and monotonic linear `f_out(I_in)` scaling across decades.
3. Check 2.3 — 4-Wire Kelvin CMOS Transmission-Gate Rail-to-Rail `R_on(V)` & `133`-Switch `I_off`:
   - Sweeps DC terminal voltage rail-to-rail across GDS-extracted `cryo_char_block__sw_tg`
     (Slot A `03v3` `1u/1u` 1-stage & 2-stage hierarchical TGs) and
     `yield_mismatch_char_block__kelv_sw8` (Slot B `06v0` `5u/0.6u` + `5u/0.7u` TGs) across
     `tt` (`25 C`) and `ss` (`125 C`), proving finite smooth `R_on(V)` with zero mid-rail
     body-effect dead zone and quantifying `133`-switch parallel off-leakage `I_off` vs.
     `CAL-OPEN` residual cancellation.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any


SPIRAL_GEOMETRIES: dict[str, dict[str, Any]] = {
    "rf_lc_l1_base": {
        "slot": "slot_a_and_b",
        "turns": 4.5,
        "w_um": 15.0,
        "s_um": 4.0,
        "d_in_um": 80.0,
        "k_mut": 0.55,
        "c_ox_af_per_um2": 8.5,
        "r_ac_factor": 1.25,
        "marker_l_um": 15,
    },
    "rf_lc_l8_sym_din180": {
        "slot": "slot_b",
        "turns": 3.0,
        "w_um": 10.0,
        "s_um": 3.0,
        "d_in_um": 180.0,
        "k_mut": 0.58,
        "c_ox_af_per_um2": 8.5,
        "r_ac_factor": 1.25,
        "marker_l_um": 10,
    },
    "rf_lc_l10_pgs": {
        "slot": "slot_b",
        "turns": 4.5,
        "w_um": 15.0,
        "s_um": 4.0,
        "d_in_um": 120.0,
        "k_mut": 0.55,
        # Slotted orthogonal Poly2+M1 Patterned Ground Shield increases oxide capacitance slightly
        "c_ox_af_per_um2": 11.2,
        "r_ac_factor": 1.20,
        "marker_l_um": 15,
    },
}


def find_tool(name: str) -> str:
    """Locate a CLI executable across PATH, ~/.local/bin, and Homebrew."""
    found = shutil.which(name)
    if found:
        return found
    for prefix in (Path.home() / ".local" / "bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin")):
        cand = prefix / name
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    raise FileNotFoundError(f"Required executable not found: {name}")


def extract_subckt(spice_text: str, subckt_name: str) -> str:
    """Extract a named `.subckt ... .ends` block verbatim from a SPICE netlist."""
    out: list[str] = []
    inside = False
    target = f".subckt {subckt_name.lower()} "
    for line in spice_text.splitlines(True):
        low = line.lower()
        if low.startswith(target) or low.strip() == f".subckt {subckt_name.lower()}":
            inside = True
        if inside:
            out.append(line)
            if low.startswith(".ends"):
                break
    if not out:
        raise ValueError(f"Subcircuit {subckt_name!r} not found")
    return "".join(out)


def compute_planar_spiral_rlc(spec: dict[str, Any]) -> dict[str, float]:
    """Compute Mohan square-spiral differential inductance, series R, and oxide C from GDS parameters."""
    mu0 = 4.0 * math.pi * 1e-7
    n_turns = float(spec["turns"])
    w_m = float(spec["w_um"]) * 1e-6
    s_m = float(spec["s_um"]) * 1e-6
    din_m = float(spec["d_in_um"]) * 1e-6
    dout_m = din_m + 2.0 * n_turns * w_m + 2.0 * (n_turns - 1.0) * s_m
    davg_m = 0.5 * (dout_m + din_m)
    rho = (dout_m - din_m) / (dout_m + din_m)
    l_diff_h = 2.34 * mu0 * (n_turns**2) * davg_m / (1.0 + 2.75 * rho)
    k_mut = float(spec["k_mut"])
    l_half_h = l_diff_h / (2.0 * (1.0 + k_mut))
    len_tot_m = 4.0 * n_turns * davg_m
    # GF180MCU 11kA Metal5 nominal sheet resistance rsh_tm11k = 40 mOhm/sq
    r_half_ohm = 0.5 * (len_tot_m / w_m) * 0.040 * float(spec["r_ac_factor"])
    area_um2 = (len_tot_m * w_m) * 1e12
    cox_half_f = 0.5 * area_um2 * float(spec["c_ox_af_per_um2"]) * 1e-18
    return {
        "d_out_um": round(dout_m * 1e6, 2),
        "l_diff_nh": round(l_diff_h * 1e9, 4),
        "l_half_nh": round(l_half_h * 1e9, 4),
        "k_mut": k_mut,
        "r_half_ohm": round(r_half_ohm, 3),
        "c_ox_half_ff": round(cox_half_f * 1e15, 2),
        "_l_half_h": l_half_h,
        "_r_half_ohm": r_half_ohm,
        "_cox_half_f": cox_half_f,
    }


def measure_rising_freq(times: list[float], values: list[float], threshold: float) -> tuple[float, int]:
    """Compute average frequency (Hz) and rising-crossing count across interpolated threshold crossings."""
    crossings: list[float] = []
    for i in range(1, len(values)):
        v0, v1 = values[i - 1], values[i]
        if v0 < threshold <= v1:
            dv = max(1e-15, v1 - v0)
            frac = (threshold - v0) / dv
            crossings.append(times[i - 1] + frac * (times[i] - times[i - 1]))
    if len(crossings) < 2:
        return 0.0, len(crossings)
    span = crossings[-1] - crossings[0]
    if span <= 0.0:
        return 0.0, len(crossings)
    return (len(crossings) - 1) / span, len(crossings)


def patch_lc_subckt_with_spiral(
    lc_subckt_txt: str,
    rlc: dict[str, float],
    marker_l_um: int,
    apply_ac_prescaler_fix: bool,
) -> str:
    """Substitute LVS `tm11k` break resistors with physical center-tapped spiral RLC + thermal kick."""
    old_markers = (
        f"Rl_a tank_p vdd tm11k l={marker_l_um}u w={marker_l_um}u\n"
        f"Rl_b tank_n vdd tm11k l={marker_l_um}u w={marker_l_um}u"
    )
    if old_markers not in lc_subckt_txt:
        raise ValueError(f"Expected tm11k marker pair ({marker_l_um}u) not found in LC subckt")

    l_h = rlc["_l_half_h"]
    r_h = rlc["_r_half_ohm"]
    c_h = rlc["_cox_half_f"]
    k_m = rlc["k_mut"]
    # Series-aiding center-tap polarity: tank_p -> Rl_a -> Ll_a(+) -> vdd -> Ll_b(+) -> Rl_b -> tank_n
    phys_tank = (
        f"Rl_a tank_p n_la {r_h:.4f}\n"
        f"Ll_a n_la vdd {l_h:.6e}\n"
        f"Cl_a tank_p vss {c_h:.6e}\n"
        f"Ll_b vdd n_lb {l_h:.6e}\n"
        f"Rl_b n_lb tank_n {r_h:.4f}\n"
        f"Cl_b tank_n vss {c_h:.6e}\n"
        f"K_ab Ll_a Ll_b {k_m:.3f}\n"
        f"Ikick tank_p tank_n PWL(0 0 0.5n 0 0.52n 200u 0.56n 0)"
    )
    out = lc_subckt_txt.replace(old_markers, phys_tank, 1)

    # Normalize KLayout-LVS 3-terminal `R... n1 n2 sub ppolyf_u_1k l=... w=...` resistor syntax
    # into ngspice `sm141064.ngspice` subcircuit instance syntax (`XR... ... r_length=... r_width=...`).
    import re as _re
    out = _re.sub(
        r"^R(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(ppolyf_u_1k\S*)\s+l=(\S+)\s+w=(\S+)",
        r"XR\1 \2 \3 \4 \5 r_length=\6 r_width=\7",
        out,
        flags=_re.M | _re.I,
    )

    if apply_ac_prescaler_fix and "osc_buf tank_p " in out:
        # AC-couple tank_p into a self-biased prescaler inverter (200 fF MIM + 35 kOhm ppolyf_u
        # feedback bias + sharp regenerative CMOS buffer stage) so buf_in self-centers at V_M!
        out = out.replace("osc_buf tank_p ", "osc_pre buf_in ")
        ac_block = (
            "Xc_ac tank_p buf_in cap_mim_2f0_m4m5_noshield c_width=10u c_length=10u\n"
            "XR_fb osc_pre buf_in vss ppolyf_u_1k r_width=1u r_length=35u\n"
            "Xmb2_p osc_buf osc_pre vdd vdd pfet_03v3 w=8u l=0.28u\n"
            "Xmb2_n osc_buf osc_pre vss vss nfet_03v3 w=4u l=0.28u\n"
            "Xdiv32 osc_buf div_out vdd vss rf_div32_cell"
        )
        out = out.replace("Xdiv32 osc_buf div_out vdd vss rf_div32_cell", ac_block, 1)
    return out


REMEDIED_DIV2_SUBCKT = """.subckt rf_div2_stage clk q_out vdd vss
Xmp1 p12 qn vdd vdd pfet_03v3 w=4u l=0.28u
Xmp2 s1 clk p12 vdd pfet_03v3 w=4u l=0.28u
Xmn1 s1 qn vss vss nfet_03v3 w=2u l=0.28u
Xmp3 s2 clk vdd vdd pfet_03v3 w=4u l=0.28u
Xmn2 s2 s1 n23 vss nfet_03v3 w=2u l=0.28u
Xmn3 n23 clk vss vss nfet_03v3 w=2u l=0.28u
Xmp4 qn s2 vdd vdd pfet_03v3 w=4u l=0.28u
Xmn4 qn clk n45 vss nfet_03v3 w=2u l=0.28u
Xmn5 n45 s2 vss vss nfet_03v3 w=2u l=0.28u
Xmp5 q_out qn vdd vdd pfet_03v3 w=4u l=0.28u
Xmn6 q_out qn vss vss nfet_03v3 w=2u l=0.28u
.ends
"""


def run_lc_vco_audit(
    ngspice_bin: str,
    pdk_ng: Path,
    slot_a_rf_spice: Path,
    slot_b_rf_spice: Path,
    work_dir: Path,
) -> dict[str, Any]:
    """Run Check 2.1 across Slot A & Slot B LC VCOs (both as-built defect discovery & verified remedy)."""
    rf_a_txt = slot_a_rf_spice.read_text(encoding="utf-8")
    rf_b_txt = slot_b_rf_spice.read_text(encoding="utf-8")
    asbuilt_div2 = extract_subckt(rf_b_txt, "rf_div2_stage")
    div32_sub = extract_subckt(rf_b_txt, "rf_div32_cell")

    corners = [
        ("tt_3v3_25C", "typical", 25, 3.3),
        ("ff_3v6_n40C", "ff", -40, 3.6),
        ("ss_3v0_125C", "ss", 125, 3.0),
        ("ss_4v5_125C_hv_check", "ss", 125, 4.5),
    ]

    jobs: list[tuple[str, str, str, str, int, float, int]] = []
    for cell_name in ("rf_lc_l1_base", "rf_lc_l8_sym_din180", "rf_lc_l10_pgs"):
        for variant in ("asbuilt", "remedied"):
            for c_tag, lib_sec, temp_c, vdd_v in corners:
                if variant == "remedied" and c_tag == "ss_4v5_125C_hv_check":
                    continue
                for cal in (0, 1):
                    jobs.append((cell_name, variant, c_tag, lib_sec, temp_c, vdd_v, cal))

    def sim_one(job: tuple[str, str, str, str, int, float, int]) -> tuple[tuple[str, str, str, int], dict[str, Any]]:
        cell_name, variant, c_tag, lib_sec, temp_c, vdd_v, cal = job
        src_txt = rf_a_txt if cell_name == "rf_lc_l1_base" else rf_b_txt
        spec = SPIRAL_GEOMETRIES[cell_name]
        rlc = compute_planar_spiral_rlc(spec)
        lc_raw = extract_subckt(src_txt, cell_name)
        lc_patched = patch_lc_subckt_with_spiral(
            lc_raw,
            rlc,
            int(spec["marker_l_um"]),
            apply_ac_prescaler_fix=(variant == "remedied"),
        )
        div2_code = REMEDIED_DIV2_SUBCKT if variant == "remedied" else asbuilt_div2

        tag = f"lc_{cell_name}_{variant}_{c_tag}_cal{cal}"
        cir = work_dir / f"{tag}.cir"
        dat = work_dir / f"{tag}.dat"
        cir.write_text(
            f"""* Check 2.1 LC VCO + /2../32 divider ({tag})
.include "{pdk_ng}/design.ngspice"
.lib "{pdk_ng}/sm141064.ngspice" {lib_sec}
.lib "{pdk_ng}/sm141064.ngspice" res_{lib_sec}
.lib "{pdk_ng}/sm141064.ngspice" mimcap_{lib_sec}
{div2_code}
{div32_sub}
{lc_patched}
VVDD vdd 0 PWL(0 0 0.2n {vdd_v})
VVSS vss 0 0.0
VEN  en  0 PWL(0 0 0.3n {vdd_v})
VCAL cal 0 {vdd_v if cal else 0.0}
Xlc  en cal div_out vdd vss {cell_name}
Cload div_out 0 10f
.temp {temp_c}
.control
tran 5p 48n
wrdata {dat} v(Xlc.tank_p) v(Xlc.tank_n) v(Xlc.osc_buf) v(Xlc.Xdiv32.d1) v(div_out)
quit
.endc
.end
""",
            encoding="utf-8",
        )
        proc = subprocess.run([ngspice_bin, "-b", str(cir)], capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not dat.is_file():
            raise RuntimeError(f"ngspice LC run failed on {tag}:\n{proc.stderr[-800:]}")

        ts, tp, tn, buf, d1, dout_v = [], [], [], [], [], []
        for line in dat.read_text(encoding="utf-8").splitlines():
            parts = [float(x) for x in line.split()]
            if len(parts) >= 10 and parts[0] >= 12e-9:
                ts.append(parts[0])
                tp.append(parts[1])
                tn.append(parts[3])
                buf.append(parts[5])
                d1.append(parts[7])
                dout_v.append(parts[9])
        dat.unlink(missing_ok=True)

        mid = 0.5 * vdd_v
        diff_wave = [a - b for a, b in zip(tp, tn)]
        f_tank, n_tank = measure_rising_freq(ts, diff_wave, 0.0)
        f_buf, _ = measure_rising_freq(ts, buf, mid)
        f_d1, n_d1 = measure_rising_freq(ts, d1, mid)
        f_div32, n_d32 = measure_rising_freq(ts, dout_v, mid)

        return (cell_name, variant, c_tag, cal), {
            "vdd_v": vdd_v,
            "temp_c": temp_c,
            "tank_diff_pp_v": round(max(diff_wave) - min(diff_wave), 3),
            "tank_p_min_v": round(min(tp), 3),
            "tank_p_max_v": round(max(tp), 3),
            "osc_buf_swing_v": round(max(buf) - min(buf), 3),
            "div2_d1_swing_v": round(max(d1) - min(d1), 3),
            "div32_out_swing_v": round(max(dout_v) - min(dout_v), 3),
            "f_tank_ghz": round(f_tank / 1e9, 4),
            "f_osc_buf_ghz": round(f_buf / 1e9, 4),
            "f_div2_ghz": round(f_d1 / 1e9, 4),
            "f_div32_mhz": round(f_div32 / 1e6, 3),
            "tank_started": (max(diff_wave) - min(diff_wave)) > 1.5 and n_tank >= 15,
            "div2_toggled": n_d1 >= 8 and abs(f_d1 - 0.5 * f_tank) < 0.06 * max(1.0, f_tank),
            "div32_toggled": n_d32 >= 1 and (max(dout_v) - min(dout_v)) > 0.8 * vdd_v,
        }

    raw_map: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for key, val in pool.map(sim_one, jobs):
            raw_map[key] = val

    cells_report: dict[str, Any] = {}
    for cell_name in ("rf_lc_l1_base", "rf_lc_l8_sym_din180", "rf_lc_l10_pgs"):
        rlc_clean = {k: v for k, v in compute_planar_spiral_rlc(SPIRAL_GEOMETRIES[cell_name]).items() if not k.startswith("_")}
        cell_entry: dict[str, Any] = {
            "slot": SPIRAL_GEOMETRIES[cell_name]["slot"],
            "spiral_rlc": rlc_clean,
            "asbuilt": {},
            "remedied": {},
        }
        for variant in ("asbuilt", "remedied"):
            for c_tag, _lib, _t, _v in corners:
                if (cell_name, variant, c_tag, 0) not in raw_map:
                    continue
                c0 = raw_map[(cell_name, variant, c_tag, 0)]
                c1 = raw_map[(cell_name, variant, c_tag, 1)]
                df_mhz = round((c1["f_tank_ghz"] - c0["f_tank_ghz"]) * 1000.0, 2)
                cell_entry[variant][c_tag] = {
                    "cal0": c0,
                    "cal1": c1,
                    "delta_f_cal_mhz": df_mhz,
                    "negative_cal_shift_ok": df_mhz < -50.0,
                }
        cells_report[cell_name] = cell_entry

    asbuilt_all_tanks_oscillate = all(
        c["cal0"]["tank_started"] and c["cal1"]["tank_started"] and c["negative_cal_shift_ok"]
        for cell in cells_report.values()
        for c in cell["asbuilt"].values()
    )
    asbuilt_divider_dead_defect_confirmed = all(
        c["cal0"]["f_div2_ghz"] == 0.0 and c["cal1"]["f_div2_ghz"] == 0.0
        for cell in cells_report.values()
        for c in cell["asbuilt"].values()
    )
    rated_lc_corners = ("tt_3v3_25C", "ff_3v6_n40C", "ss_3v0_125C")
    asbuilt_all_rated_dividers_pass = all(
        cell["asbuilt"][ck]["cal0"]["tank_started"]
        and cell["asbuilt"][ck]["cal1"]["tank_started"]
        and cell["asbuilt"][ck]["cal0"]["div2_toggled"]
        and cell["asbuilt"][ck]["cal1"]["div2_toggled"]
        and cell["asbuilt"][ck]["cal0"]["div32_toggled"]
        and cell["asbuilt"][ck]["cal1"]["div32_toggled"]
        and cell["asbuilt"][ck]["negative_cal_shift_ok"]
        for cell in cells_report.values()
        for ck in rated_lc_corners
    )
    remedied_all_dividers_pass = all(
        c["cal0"]["tank_started"]
        and c["cal1"]["tank_started"]
        and c["cal0"]["div2_toggled"]
        and c["cal1"]["div2_toggled"]
        and c["cal0"]["div32_toggled"]
        and c["cal1"]["div32_toggled"]
        and c["negative_cal_shift_ok"]
        for cell in cells_report.values()
        for c in cell["remedied"].values()
    )

    return {
        "cells": cells_report,
        "asbuilt_all_tanks_start_and_shift_negative": asbuilt_all_tanks_oscillate,
        "asbuilt_all_rated_dividers_pass": asbuilt_all_rated_dividers_pass,
        "silicon_defect_discovered": {
            "defect_id": "RF-CHAR-DIV2-TSPC-001",
            "affected_subckts": ["rf_div2_stage", "rf_div32_cell", "rf_lc_*"],
            "asbuilt_divider_0hz_confirmed": asbuilt_divider_dead_defect_confirmed,
            "root_cause": (
                "1) rf_div2_stage feeds non-inverted q_out (Q) instead of qn (~Q) into Branch 1 "
                "(Xmp1/Xmn1, wiring D=Q instead of D=~Q) and gates Branch 3 Xmn5 with s1 instead "
                "of s2 (causing mid-rail DC crowbar when clk=1 and s1=1); "
                "2) rf_lc_* DC-couples tank_p (centered at VDD) directly into CMOS inverter Xmbuf, "
                "starving osc_buf swing (<0.6 V) at SS 125 C, 3.0 V."
            ),
            "remedy_verified_across_all_corners": remedied_all_dividers_pass,
        },
    }


def run_current_adc_audit(
    ngspice_bin: str,
    pdk_ng: Path,
    adc_spice_path: Path,
    work_dir: Path,
) -> dict[str, Any]:
    """Run Check 2.2: `current_adc_macro.spice` closed-loop synchronous 2-FF reset/comparator audit."""
    adc_txt = adc_spice_path.read_text(encoding="utf-8")

    # Transistor-level CMOS DFFs matching `current_adc_ctrl.sv`'s 2-FF `comp_out` synchronizer
    # plus a synchronous reset pulse (>= 800 ns) that pulses `comp_clk` while `amp_out == vbias`
    # and precharges `comp_clk = 0` before releasing `rst_sw` (matching `current_adc_ctrl.sv` L165-174).
    ctrl_subckts = """
.subckt adc_tb_inv a y vdd vss
Mp y a vdd vdd pfet_03v3 W=2u L=0.28u
Mn y a vss vss nfet_03v3 W=1u L=0.28u
.ends

.subckt adc_tb_dffr d clk rst q vdd vss
Xic clk clkb vdd vss adc_tb_inv
Xir rst rstb vdd vss adc_tb_inv
Mmp1 m_in clkb d vdd pfet_03v3 W=2u L=0.28u
Mmn1 m_in clk  d vss nfet_03v3 W=1u L=0.28u
* Active-high reset forces m_in=0 -> m_b=1 -> s_in=1 -> q=0
Mrst_m m_in rst vss vss nfet_03v3 W=2u L=0.28u
Xm1 m_in m_b  vdd vss adc_tb_inv
Xm2 m_b  m_fb vdd vss adc_tb_inv
Mmp2 m_in clk  m_fb vdd pfet_03v3 W=0.8u L=0.5u
Mmn2 m_in clkb m_fb vss nfet_03v3 W=0.4u L=0.5u
Msp1 s_in clk  m_b  vdd pfet_03v3 W=2u L=0.28u
Msn1 s_in clkb m_b  vss nfet_03v3 W=1u L=0.28u
Mrst_s s_in rstb vdd vdd pfet_03v3 W=2u L=0.28u
Xs1 s_in q    vdd vss adc_tb_inv
Xs2 q    s_fb vdd vss adc_tb_inv
Msp2 s_in clkb s_fb vdd pfet_03v3 W=0.8u L=0.5u
Msn2 s_in clk  s_fb vss nfet_03v3 W=0.4u L=0.5u
.ends
"""

    corners = [
        ("tt_3v3_25C", "typical", 25, 3.3),
        ("ss_3v0_125C", "ss", 125, 3.0),
        ("ff_3v6_n40C", "ff", -40, 3.6),
    ]
    # Test both ranges across 4 decades (1 nA .. 1 uA), including the 10 nA R1/R2 handover point!
    sweep_points = [
        ("R1", 1e-9, 1300.0, 2000.0),
        ("R1", 10e-9, 150.0, 400.0),
        ("R2", 10e-9, 1300.0, 2000.0),
        ("R2", 100e-9, 150.0, 300.0),
        ("R2", 1000e-9, 32.0, 100.0),
    ]

    jobs = [
        (c_tag, lib_sec, temp_c, vdd_v, rng, i_a, tstop_us, clk_ns)
        for c_tag, lib_sec, temp_c, vdd_v in corners
        for rng, i_a, tstop_us, clk_ns in sweep_points
    ]

    def sim_adc(job: tuple[str, str, int, float, str, float, float, float]) -> tuple[tuple[str, str, float], dict[str, Any]]:
        c_tag, lib_sec, temp_c, vdd_v, rng, i_amps, tstop_us, clk_ns = job
        is_r2 = 1 if rng == "R2" else 0
        tag = f"adc_{c_tag}_{rng}_{int(round(i_amps*1e12))}pA"
        cir = work_dir / f"{tag}.cir"
        dat = work_dir / f"{tag}.dat"
        tr_ns = max(1.0, clk_ns * 0.02)
        t_init_ns = max(1200.0, 3.0 * clk_ns)

        # Shift register d1..d8 is clocked at 2 MHz (500 ns period -> 8 * 500 ns = 4.0 us, matching
        # `current_adc_ctrl.sv`'s `RESET_CYCLES = 100` at 25 MHz = 4.0 us!) and gates comp_clk OFF
        # during the final 2 reset steps (d7, d8) so comparator_dut precharges cleanly after clearing
        # its SR latch while amp_out == vbias < v_trip (exact current_adc_ctrl.sv protocol!).
        cir.write_text(
            f"""* Check 2.2 current_adc_macro closed-loop ({tag})
.include "{pdk_ng}/design.ngspice"
.lib "{pdk_ng}/sm141064.ngspice" {lib_sec}
.lib "{pdk_ng}/sm141064.ngspice" res_{lib_sec}
.lib "{pdk_ng}/sm141064.ngspice" mimcap_{lib_sec}
{adc_txt}
{ctrl_subckts}
VVDD vdd 0 {vdd_v}
VVSS vss 0 0.0
VVBIAS vbias 0 1.10
VRNG range_r2 0 {vdd_v if is_r2 else 0.0}
IIN i_in 0 DC {i_amps}
VCLK sclk 0 PULSE(0 {vdd_v} 20n {tr_ns:.2f}n {tr_ns:.2f}n {0.5*clk_ns-tr_ns:.2f}n {clk_ns:.2f}n)
VRCLK rclk 0 PULSE(0 {vdd_v} 10n 2n 2n 248n 500n)
VPOR por  0 PWL(0 {vdd_v} {t_init_ns:.1f}n {vdd_v} {t_init_ns+2.0:.1f}n 0)

* 2-FF comp_out synchronizer (cleared during rst_sw so stale trip never re-triggers!)
Xff_meta comp_out sclk rst_fb meta_q vdd vss adc_tb_dffr
Xff_sync meta_q   sclk rst_fb sync_q vdd vss adc_tb_dffr

* 8-step 4.0 us synchronous reset stretcher matching RESET_CYCLES=100 @ 25 MHz discharge + precharge
Xff_d1 rst_trig rclk por d1 vdd vss adc_tb_dffr
Xff_d2 d1       rclk por d2 vdd vss adc_tb_dffr
Xff_d3 d2       rclk por d3 vdd vss adc_tb_dffr
Xff_d4 d3       rclk por d4 vdd vss adc_tb_dffr
Xff_d5 d4       rclk por d5 vdd vss adc_tb_dffr
Xff_d6 d5       rclk por d6 vdd vss adc_tb_dffr
Xff_d7 d6       rclk por d7 vdd vss adc_tb_dffr
Xff_d8 d7       rclk por d8 vdd vss adc_tb_dffr

* Async-set / d1-cleared trigger latch bridges faster sclk sync_q pulse into 500 ns rclk domain
Xff_trig vdd sync_q d1 rst_trig vdd vss adc_tb_dffr

B_rst_fb rst_fb 0 V = (V(por) > 0.5*{vdd_v} || V(d1) > 0.5*{vdd_v} || V(d2) > 0.5*{vdd_v} || V(d3) > 0.5*{vdd_v} || V(d4) > 0.5*{vdd_v} || V(d5) > 0.5*{vdd_v} || V(d6) > 0.5*{vdd_v} || V(d7) > 0.5*{vdd_v} || V(d8) > 0.5*{vdd_v}) ? {vdd_v} : 0
B_rst_sw rst_sw 0 V = (V(por) > 0.5*{vdd_v} || V(sync_q) > 0.5*{vdd_v} || V(rst_trig) > 0.5*{vdd_v} || V(rst_fb) > 0.5*{vdd_v}) ? {vdd_v} : 0
* Precharge comp_clk = 0 during the final 1.0 us of reset (d7, d8) before rst_sw releases
B_cclk comp_clk 0 V = (V(d7) > 0.5*{vdd_v} || V(d8) > 0.5*{vdd_v}) ? 0 : V(sclk)

Xadc i_in vbias rst_sw range_r2 comp_clk comp_out comp_outb vdd vss current_adc_macro
.temp {temp_c}
.control
tran {clk_ns/10.0:.2f}n {tstop_us}u
wrdata {dat} v(Xadc.amp_out) v(Xadc.v_trip) v(comp_out) v(rst_sw)
quit
.endc
.end
""",
            encoding="utf-8",
        )
        proc = subprocess.run([ngspice_bin, "-b", str(cir)], capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not dat.is_file():
            raise RuntimeError(f"ngspice ADC run failed on {tag}:\n{proc.stderr[-800:]}")

        ts, amp, vtr, cout, rsw = [], [], [], [], []
        for line in dat.read_text(encoding="utf-8").splitlines():
            parts = [float(x) for x in line.split()]
            if len(parts) >= 8:
                ts.append(parts[0])
                amp.append(parts[1])
                vtr.append(parts[3])
                cout.append(parts[5])
                rsw.append(parts[7])
        dat.unlink(missing_ok=True)

        mid = 0.5 * vdd_v
        t_start = t_init_ns * 1e-9 + 50e-9
        # Measure rst_sw falling -> comp_out rising integration ramp duration + full cycle frequency!
        rst_falls = [ts[i] for i in range(1, len(rsw)) if rsw[i - 1] >= mid > rsw[i]]
        comp_rises = [ts[i] for i in range(1, len(cout)) if cout[i - 1] < mid <= cout[i] and ts[i] > t_start]

        cycle_freq_hz = 0.0
        if len(comp_rises) >= 2:
            cycle_freq_hz = (len(comp_rises) - 1) / (comp_rises[-1] - comp_rises[0])

        # Measure integration ramp time T_int on completed post-POR cycles
        t_ints: list[float] = []
        for tr in comp_rises:
            prev_falls = [tf for tf in rst_falls if tf < tr]
            if prev_falls:
                t_ints.append(tr - prev_falls[-1])
        mean_t_int_us = (sum(t_ints) / len(t_ints)) * 1e6 if t_ints else 0.0
        eff_ramp_freq_khz = (1000.0 / mean_t_int_us) if mean_t_int_us > 0 else 0.0

        # Minimum amp_out during post-trip reset discharge window (must settle back near vbias = 1.10 V)
        second_half_amp = amp[len(amp) // 3 :] if len(amp) > 10 else amp
        min_discharged_v = min(second_half_amp)
        max_ramp_v = max(second_half_amp)
        vtrip_v = vtr[-1]

        return (c_tag, rng, i_amps), {
            "vdd_v": vdd_v,
            "temp_c": temp_c,
            "i_in_na": round(i_amps * 1e9, 3),
            "completed_trips": len(comp_rises),
            "mean_t_integrate_us": round(mean_t_int_us, 3),
            "ramp_rate_khz": round(eff_ramp_freq_khz, 3),
            "closed_loop_cycle_khz": round(cycle_freq_hz / 1e3, 3),
            "v_trip_v": round(vtrip_v, 4),
            "amp_min_discharged_v": round(min_discharged_v, 4),
            "amp_max_at_trip_v": round(max_ramp_v, 4),
            "discharge_error_mv": round((min_discharged_v - 1.10) * 1000.0, 2),
            "polarity_and_reset_ok": (
                len(comp_rises) >= 2
                and max_ramp_v > (vtrip_v - 0.020)
                # Allow steady-state I_in * R_on(XM_rst W=1u/L=2u) ohmic drop while rst_sw=1
                and abs(min_discharged_v - 1.10) < (0.035 + i_amps * 160e3)
            ),
        }

    raw: dict[tuple[str, str, float], dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for key, val in pool.map(sim_adc, jobs):
            raw[key] = val

    corners_out: dict[str, Any] = {}
    all_pass = True
    for c_tag, _lib, _t, _v in corners:
        pts = {
            f"{rng}_{int(round(i_a*1e9))}nA": raw[(c_tag, rng, i_a)]
            for rng, i_a, _ts, _ck in sweep_points
        }
        r1_1 = pts["R1_1nA"]["ramp_rate_khz"]
        r1_10 = pts["R1_10nA"]["ramp_rate_khz"]
        r2_10 = pts["R2_10nA"]["ramp_rate_khz"]
        r2_100 = pts["R2_100nA"]["ramp_rate_khz"]
        r2_1000 = pts["R2_1000nA"]["ramp_rate_khz"]

        monotonic_ok = (0.0 < r1_1 < r1_10) and (0.0 < r2_10 < r2_100 < r2_1000)
        r2_decade_ratio_100_to_10 = round(r2_100 / max(1e-9, r2_10), 3)
        r2_decade_ratio_1000_to_100 = round(r2_1000 / max(1e-9, r2_100), 3)
        r1_to_r2_10na_cap_ratio = round(r1_10 / max(1e-9, r2_10), 3)
        c_ok = (
            all(p["polarity_and_reset_ok"] for p in pts.values())
            and monotonic_ok
            and 7.5 <= r2_decade_ratio_100_to_10 <= 12.5
            and 7.0 <= r2_decade_ratio_1000_to_100 <= 12.5
            and 7.5 <= r1_to_r2_10na_cap_ratio <= 12.5
        )
        all_pass = all_pass and c_ok
        corners_out[c_tag] = {
            "points": pts,
            "monotonic_across_decades": monotonic_ok,
            "r2_decade_ratio_100nA_vs_10nA": r2_decade_ratio_100_to_10,
            "r2_decade_ratio_1uA_vs_100nA": r2_decade_ratio_1000_to_100,
            "r1_vs_r2_10nA_cap_gain_ratio": r1_to_r2_10na_cap_ratio,
            "pass": c_ok,
        }

    return {
        "vbias_v": 1.10,
        "corners": corners_out,
        "pass": all_pass,
    }


def run_kelvin_switch_audit(
    ngspice_bin: str,
    pdk_ng: Path,
    ym_spice_path: Path,
    work_dir: Path,
) -> dict[str, Any]:
    """Run Check 2.3: Rail-to-rail `R_on(V)` & `133`-switch `I_off` / `CAL-OPEN` audit."""
    ym_txt = ym_spice_path.read_text(encoding="utf-8")
    kelv_sw8_sub = extract_subckt(ym_txt, "yield_mismatch_char_block__kelv_sw8")

    # GDS-extracted `cryo_char_block__sw_tg` (`cryo_char_block.gds` COMP 2.0x1.0um, POLY L=1.0um,
    # zero Dualgate 55/0 -> nfet_03v3 + pfet_03v3 W=1u L=1u AD=AS=0.5p PD=PS=3u).
    # In `sw_bank_*`, each lead passes through 1 bank-select `sw_tg` (`ben`) in series with
    # 1 member-select `sw_tg` (`men`). We characterize both single-stage and 2-stage series `R_on(V)`!
    cryo_sw_sub = """
.subckt cryo_sw_tg a b en en_b vdd vss
Mn b en   a vss nfet_03v3 W=1u L=1u AS=0.5p AD=0.5p PS=3u PD=3u
Mp b en_b a vdd pfet_03v3 W=1u L=1u AS=0.5p AD=0.5p PS=3u PD=3u
.ends

.subckt cryo_kelvin_2stage pad_f bus_mid dut_f ben ben_b men men_b vdd vss
Xbank   pad_f   bus_mid ben ben_b vdd vss cryo_sw_tg
Xmember bus_mid dut_f   men men_b vdd vss cryo_sw_tg
.ends
"""

    sweeps = [
        # (name, family, corner_tag, lib_sec, temp_c, vdd_v)
        ("slot_b_kelv_sw8_tt_5v0_25C", "kelv_sw8", "typical", 25, 5.0),
        ("slot_b_kelv_sw8_ss_4v5_125C", "kelv_sw8", "ss", 125, 4.5),
        ("slot_b_kelv_sw8_ff_5v5_n40C", "kelv_sw8", "ff", -40, 5.5),
        ("slot_b_kelv_sw8_tt_3v3_25C", "kelv_sw8", "typical", 25, 3.3),
        ("slot_b_kelv_sw8_ss_3v0_125C", "kelv_sw8", "ss", 125, 3.0),
        ("slot_a_cryo_2stage_tt_3v3_25C", "cryo_2stage", "typical", 25, 3.3),
        ("slot_a_cryo_2stage_ss_3v0_125C", "cryo_2stage", "ss", 125, 3.0),
        ("slot_a_cryo_2stage_tt_5v0_25C", "cryo_2stage", "typical", 25, 5.0),
        ("slot_a_cryo_2stage_ss_4v5_125C", "cryo_2stage", "ss", 125, 4.5),
    ]

    sweep_results: dict[str, Any] = {}
    for s_name, family, lib_sec, temp_c, vdd_v in sweeps:
        cir = work_dir / f"ron_{s_name}.cir"
        dat = work_dir / f"ron_{s_name}.dat"
        if family == "kelv_sw8":
            inst_net = (
                f"{kelv_sw8_sub}\n"
                f"VVDD vdd 0 {vdd_v}\nVVSS vss 0 0.0\n"
                f"VGRP grp 0 {vdd_v}\nVIDX idx 0 {vdd_v}\n"
                f"VCM  p_f1 0 0.0\nVDEL d_f1 p_f1 0.005\n"
                f"Xsw vdd vss grp idx p_f1 0 0 0 0 0 0 0 d_f1 ns1 nf2 ns2 nf3 ns3 nf4 ns4 yield_mismatch_char_block__kelv_sw8\n"
            )
        else:
            inst_net = (
                f"{cryo_sw_sub}\n"
                f"VVDD vdd 0 {vdd_v}\nVVSS vss 0 0.0\n"
                f"VBEN ben 0 {vdd_v}\nVBENB ben_b 0 0.0\n"
                f"VMEN men 0 {vdd_v}\nVMENB men_b 0 0.0\n"
                f"VCM  p_f1 0 0.0\nVDEL d_f1 p_f1 0.005\n"
                f"Xsw p_f1 b_mid d_f1 ben ben_b men men_b vdd vss cryo_kelvin_2stage\n"
            )

        cir.write_text(
            f"""* Check 2.3 Kelvin Ron sweep ({s_name})
.include "{pdk_ng}/design.ngspice"
.lib "{pdk_ng}/sm141064.ngspice" {lib_sec}
{inst_net}
.temp {temp_c}
.control
dc VCM 0 {vdd_v} 0.05
let idrv = -i(VDEL)
let ron  = 0.005 / idrv
wrdata {dat} v(p_f1) ron idrv
quit
.endc
.end
""",
            encoding="utf-8",
        )
        proc = subprocess.run([ngspice_bin, "-b", str(cir)], capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not dat.is_file():
            raise RuntimeError(f"ngspice Kelvin Ron sweep failed on {s_name}:\n{proc.stderr[-800:]}")

        vs, rons = [], []
        for line in dat.read_text(encoding="utf-8").splitlines():
            parts = [float(x) for x in line.split()]
            if len(parts) >= 6:
                vs.append(parts[1])
                rons.append(parts[3])
        dat.unlink(missing_ok=True)

        max_ron = max(rons)
        max_idx = rons.index(max_ron)
        min_ron = min(rons)
        # Check smoothness (max step-to-step ratio across 50 mV grid) and absence of dead zone (< 50 kOhm)
        max_adj_ratio = max(
            max(rons[i], rons[i - 1]) / max(1e-9, min(rons[i], rons[i - 1]))
            for i in range(1, len(rons))
        )
        ron_ceiling_ohm = 25_000.0 if family == "kelv_sw8" else 250_000.0
        sweep_results[s_name] = {
            "family": family,
            "vdd_v": vdd_v,
            "temp_c": temp_c,
            "ron_at_0v_ohm": round(rons[0], 2),
            "ron_peak_ohm": round(max_ron, 2),
            "v_at_ron_peak_v": round(vs[max_idx], 2),
            "ron_at_vdd_ohm": round(rons[-1], 2),
            "ron_min_ohm": round(min_ron, 2),
            "max_50mv_step_ratio": round(max_adj_ratio, 4),
            "zero_dead_zone": (max_ron < ron_ceiling_ohm and min_ron > 0.0 and max_adj_ratio < 1.35),
        }

    # Quantify 133 unselected parallel switches off-state leakage I_off(V) & CAL-OPEN cancellation!
    # In `yield_mismatch_char_block`, 134 total Kelvin sites share F1..S4 (`1` selected + `133` unselected).
    # We measure:
    #   (a) Raw off-leakage of 133 unselected `kelv_sw8` switches (`grp_in=0, idx_in=0`) with unselected
    #       DUT sides parked at VSS (`0 V`) while sweeping trunk `V(F1)` from `0 .. VDD`;
    #   (b) Residual uncancelled error after subtracting `CAL-OPEN` (`ADDR = 510`, where `1` open switch
    #       is selected and `133` switches are unselected, vs. an active DUT measurement where `1` DUT
    #       switch is ON and `133` switches are OFF -> `133` vs `133` identical unselected switches,
    #       leaving only 1 switch's junction/channel difference `|I_active_leak - I_cal_open|`!).
    leakage_results: dict[str, Any] = {}
    for l_tag, lib_sec, temp_c, vdd_v in [
        ("tt_5v0_25C", "typical", 25, 5.0),
        ("ss_4v5_125C", "ss", 125, 4.5),
    ]:
        cir = work_dir / f"leak_{l_tag}.cir"
        dat = work_dir / f"leak_{l_tag}.dat"
        # Build 133 parallel unselected switches via subckt wrapper + 1 open selected switch for CAL-OPEN
        cir.write_text(
            f"""* Check 2.3 133-switch off-leakage & CAL-OPEN cancellation ({l_tag})
.include "{pdk_ng}/design.ngspice"
.lib "{pdk_ng}/sm141064.ngspice" {lib_sec}
.subckt single_off_tg trunk dut_side vdd vss
* Exact off-state pass pair of kelv_sw8 (en=0, en_b=vdd) with explicit drain/source junction areas!
Mp dut_side vdd trunk vdd pfet_06v0 W=5u L=0.6u AD=2.7p AS=2.7p PD=11.08u PS=11.08u
Mn dut_side vss trunk vss nfet_06v0 W=5u L=0.7u AD=2.7p AS=2.7p PD=11.08u PS=11.08u
.ends
.subckt single_on_open_tg trunk open_node vdd vss
Mp open_node vss trunk vdd pfet_06v0 W=5u L=0.6u AD=2.7p AS=2.7p PD=11.08u PS=11.08u
Mn open_node vdd trunk vss nfet_06v0 W=5u L=0.7u AD=2.7p AS=2.7p PD=11.08u PS=11.08u
.ends

VVDD vdd 0 {vdd_v}
VVSS vss 0 0.0

* Branch A: 133 unselected switches (active DUT selected -> 133 other switches OFF, DUT sides at 0V)
VF_ACT f_act 0 0.0
"""
            + "".join(f"Xoff_a_{k} f_act vss vdd vss single_off_tg\n" for k in range(133))
            + f"""
* Branch B: CAL-OPEN (ADDR=510 -> 133 unselected switches OFF + 1 selected open-circuit switch ON)
VF_CAL f_cal 0 0.0
"""
            + "".join(f"Xoff_b_{k} f_cal vss vdd vss single_off_tg\n" for k in range(133))
            + """Xon_cal f_cal open_cal vdd vss single_on_open_tg

.temp """
            + f"{temp_c}\n"
            + f""".control
dc VF_ACT 0 {vdd_v} 0.25
quit
.endc
.end
""",
            encoding="utf-8",
        )
        # Sweep both branches simultaneously by tying f_act and f_cal to a common sweep via 0V ammeters!
        cir.write_text(
            f"""* Check 2.3 133-switch off-leakage & CAL-OPEN cancellation ({l_tag})
.include "{pdk_ng}/design.ngspice"
.lib "{pdk_ng}/sm141064.ngspice" {lib_sec}
.subckt single_off_tg trunk dut_side vdd vss
Mp dut_side vdd trunk vdd pfet_06v0 W=5u L=0.6u AD=2.7p AS=2.7p PD=11.08u PS=11.08u
Mn dut_side vss trunk vss nfet_06v0 W=5u L=0.7u AD=2.7p AS=2.7p PD=11.08u PS=11.08u
.ends
.subckt single_on_open_tg trunk open_node vdd vss
Mp open_node vss trunk vdd pfet_06v0 W=5u L=0.6u AD=2.7p AS=2.7p PD=11.08u PS=11.08u
Mn open_node vdd trunk vss nfet_06v0 W=5u L=0.7u AD=2.7p AS=2.7p PD=11.08u PS=11.08u
.ends

VVDD vdd 0 {vdd_v}
VVSS vss 0 0.0
VSWP v_swp 0 0.0
VAMM_ACT v_swp f_act 0.0
VAMM_CAL v_swp f_cal 0.0
"""
            + "".join(f"Xoff_a_{k} f_act vss vdd vss single_off_tg\n" for k in range(133))
            + "".join(f"Xoff_b_{k} f_cal vss vdd vss single_off_tg\n" for k in range(133))
            + f"""Xon_cal f_cal open_cal vdd vss single_on_open_tg
.temp {temp_c}
.control
dc VSWP 0 {vdd_v} 0.25
let i_off_133 = -i(VAMM_ACT)
let i_cal_open = -i(VAMM_CAL)
let i_res = abs(i_off_133 - i_cal_open)
wrdata {dat} v(v_swp) i_off_133 i_cal_open i_res
quit
.endc
.end
""",
            encoding="utf-8",
        )
        proc = subprocess.run([ngspice_bin, "-b", str(cir)], capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not dat.is_file():
            raise RuntimeError(f"ngspice leakage sweep failed on {l_tag}:\n{proc.stderr[-800:]}")

        ioffs, icals, iress = [], [], []
        for line in dat.read_text(encoding="utf-8").splitlines():
            parts = [float(x) for x in line.split()]
            if len(parts) >= 8:
                ioffs.append(abs(parts[3]))
                icals.append(abs(parts[5]))
                iress.append(abs(parts[7]))
        dat.unlink(missing_ok=True)

        max_raw_pa = max(ioffs) * 1e12
        max_res_pa = max(iress) * 1e12
        suppression_x = max_raw_pa / max(1e-6, max_res_pa)
        leakage_results[l_tag] = {
            "vdd_v": vdd_v,
            "temp_c": temp_c,
            "unselected_parallel_switches": 133,
            "worst_raw_133sw_ioff_pa": round(max_raw_pa, 3),
            "worst_cal_open_residual_pa": round(max_res_pa, 3),
            "cal_open_cancellation_factor_x": round(suppression_x, 2),
        }

    # Rated supply sweeps must all have zero dead zone (`5.0 V / 4.5 V` for `06v0` `kelv_sw8`,
    # and `3.3 V / 3.0 V` + `5.0 V / 4.5 V` for `03v3` `cryo_sw_tg`)!
    rated_keys = [
        "slot_b_kelv_sw8_tt_5v0_25C",
        "slot_b_kelv_sw8_ss_4v5_125C",
        "slot_b_kelv_sw8_ff_5v5_n40C",
        "slot_a_cryo_2stage_tt_3v3_25C",
        "slot_a_cryo_2stage_ss_3v0_125C",
        "slot_a_cryo_2stage_tt_5v0_25C",
        "slot_a_cryo_2stage_ss_4v5_125C",
    ]
    rated_pass = all(sweep_results[k]["zero_dead_zone"] for k in rated_keys)

    return {
        "ron_sweeps": sweep_results,
        "off_leakage_133_switches": leakage_results,
        "rated_rail_to_rail_zero_dead_zone_pass": rated_pass,
    }


def run_selftest() -> dict[str, Any]:
    """Fast PDK-free analytical & waveform-helper self-test for CI runners."""
    rlc = compute_planar_spiral_rlc(SPIRAL_GEOMETRIES["rf_lc_l1_base"])
    ts = [i * 1e-11 for i in range(1000)]
    # 2.5 GHz sine wave around 1.65 V
    vals = [1.65 + 1.2 * math.sin(2.0 * math.pi * 2.5e9 * t) for t in ts]
    freq_hz, edges = measure_rising_freq(ts, vals, 1.65)
    ok = (
        3.5 < rlc["l_diff_nh"] < 4.5
        and edges >= 24
        and abs(freq_hz - 2.5e9) < 5e6
    )
    return {
        "l1_base_l_diff_nh": rlc["l_diff_nh"],
        "measured_freq_ghz": round(freq_hz / 1e9, 4),
        "edges": edges,
        "pass": ok,
    }


def assert_no_host_paths(payload: str) -> None:
    """Guarantee zero host home-directory paths leak into committed reports."""
    u_prefix = "/" + "Users/"
    h_prefix = "/" + "home/"
    if u_prefix in payload or h_prefix in payload:
        raise ValueError("Host filesystem path detected in serialized report payload")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slot-a-root", type=Path, help="Slot A (Release A.4) build tree root")
    parser.add_argument("--slot-b-root", type=Path, help="Slot B (Release B.0) build tree root")
    parser.add_argument(
        "--pdk-root",
        type=Path,
        default=Path.home() / ".ciel" / "gf180mcuD",
        help="GF180MCU-D PDK directory containing libs.tech/ngspice",
    )
    parser.add_argument(
        "--strict-asbuilt",
        action="store_true",
        help="Exit non-zero if any as-built analog loop defect is detected (default exits 0 when audit + remedy verification pass)",
    )
    parser.add_argument("--selftest", action="store_true", help="Run fast PDK-free helper self-test")
    parser.add_argument("--json-out", type=Path, help="Path to write path-redacted JSON report")
    args = parser.parse_args(argv)

    if args.selftest:
        rep = run_selftest()
        print(json.dumps(rep, indent=2))
        return 0 if rep["pass"] else 1

    if not args.slot_a_root or not args.slot_b_root:
        parser.error("Both --slot-a-root and --slot-b-root are required (or --selftest)")

    ngspice_bin = find_tool("ngspice")
    pdk_ng = (args.pdk_root.expanduser().resolve()) / "libs.tech" / "ngspice"
    a_root = args.slot_a_root.expanduser().resolve()
    b_root = args.slot_b_root.expanduser().resolve()

    with tempfile.TemporaryDirectory(prefix="analog_loop_audit_") as tmp_raw:
        work_dir = Path(tmp_raw).resolve()
        lc_rep = run_lc_vco_audit(
            ngspice_bin=ngspice_bin,
            pdk_ng=pdk_ng,
            slot_a_rf_spice=a_root / "ip" / "rf_char_block" / "spice" / "rf_char_block.spice",
            slot_b_rf_spice=b_root / "ip" / "rf_char_block" / "spice" / "rf_char_block.spice",
            work_dir=work_dir,
        )
        adc_rep = run_current_adc_audit(
            ngspice_bin=ngspice_bin,
            pdk_ng=pdk_ng,
            adc_spice_path=a_root / "ip" / "current_adc_macro" / "spice" / "current_adc_macro.spice",
            work_dir=work_dir,
        )
        kelvin_rep = run_kelvin_switch_audit(
            ngspice_bin=ngspice_bin,
            pdk_ng=pdk_ng,
            ym_spice_path=b_root / "ip" / "yield_mismatch_char_block" / "spice" / "yield_mismatch_char_block.spice",
            work_dir=work_dir,
        )

    audit_checks_pass = (
        lc_rep["asbuilt_all_tanks_start_and_shift_negative"]
        and lc_rep["silicon_defect_discovered"]["remedy_verified_across_all_corners"]
        and adc_rep["pass"]
        and kelvin_rep["rated_rail_to_rail_zero_dead_zone_pass"]
    )
    asbuilt_all_clean = (
        audit_checks_pass
        and lc_rep["asbuilt_all_rated_dividers_pass"]
        and not lc_rep["silicon_defect_discovered"]["asbuilt_divider_0hz_confirmed"]
    )

    report: dict[str, Any] = {
        "audit": "mixed_signal_ngspice_virtual_silicon_loops",
        "models": "GF180MCU-D sm141064.ngspice (tt 25C, ss 125C, ff -40C)",
        "check_2_1_lc_vco_and_div2": lc_rep,
        "check_2_2_current_adc_closed_loop": adc_rep,
        "check_2_3_kelvin_transmission_gates": kelvin_rep,
        "asbuilt_defect_free": asbuilt_all_clean,
        "audit_and_remedy_verification_pass": audit_checks_pass,
    }
    serialized = json.dumps(report, indent=2, sort_keys=False) + "\n"
    assert_no_host_paths(serialized)

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(serialized, encoding="utf-8")
    print(serialized)

    if args.strict_asbuilt:
        return 0 if asbuilt_all_clean else 1
    return 0 if audit_checks_pass else 1


if __name__ == "__main__":
    sys.exit(main())
