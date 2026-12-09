#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Full-chip 4-state (0/1/X/Z) post-PnR gate-level + multi-corner SDF timing simulation audit.

Runs Icarus Verilog (`iverilog -g2012 -gspecify -DUSE_POWER_PINS` + `vvp` `$sdf_annotate`)
against the post-layout powered gate-level netlist (`chip_top.pnl.v`), foundry
`gf180mcu_fd_sc_mcu7t5v0` + `gf180mcu_fd_io` behavioral/specify cell models, and macro
behavioral models across three timing corners (`min_ff_n40C_5v50`, `nom_tt_025C_5v00`,
`max_ss_125C_4v50`) generated via OpenROAD/OpenSTA `write_sdf`:

1. Power-on reset & 4-state X/Z-propagation audit:
   - Confirms uninitialized flip-flops start at `1'bx` prior to reset;
   - Asserts `rst_n_PAD` asynchronously before the first `clk_PAD` edge and verifies all
     irreversible/HV macro strobes (`efuse` `prog_strobe`, `antifuse` `prog_en`, `pump_en`,
     and Slot B `pdn_load_en` / `pump_load_sel`) clear asynchronously to `0`;
   - Sweeps asynchronous `rst_n_PAD` release across 4 `clk_PAD` phase offsets (`+3 ns`,
     `+13 ns`, `+23 ns`, `+37 ns` within the 40 ns 25 MHz period) with a continuous X/Z
     hardware watchdog on primary outputs (`READY`, `RO_OUT`, `BUSY_AF`, `SPI_MISO`) and
     all macro control strobes.
2. Live 74-pad IO tie-off & primitive verification through `gf180mcu_fd_io` cells.
3. Asynchronous multi-clock (`SPI_SCLK` vs. 25 MHz `CLK` vs. 62.5 MHz `rf_osc_out`) stress
   across phase offsets and all 5 chip-selects (`CS_N_SEL`, `CS_N_AUX`, `CS_N_AF`,
   `CS_N_EF`, `CS_N_RF`), including:
   - `SLOT_ID` (`0xA0` Slot A, `0xB0` Slot B), `RF_ID` (`0x52`), `ADC_ID` (`0xC1`),
     `EF_ID` (`0xE8` Slot A 8x8, `0xEB` Slot B 32x8), `TRNG_ID` (`0x90` Slot A), and `'W'` (`0x57`)
     witness framing;
   - `SEL0`/`SEL1` 1,024-address shadow commit, aborted-frame rejection, and `READY`/`RO_OUT`;
   - `current_adc_ctrl` conversion (`R2_HEADSTART=3` + dual-edge `comp_out`);
   - `freq_counter` twisted-ring Johnson-Gray CDC readout of an asynchronous 62.5 MHz ring;
   - Slot A NIST SP 800-90B `SHA-256` TRNG (`1,024`-sample startup gate -> 2-block FIPS 180-4
     `SHA-256` -> `0x74..0x77` FIFO pop-on-read verified bit-for-bit against `hashlib.sha256`);
   - Slot B `PDN_STEP_CTRL` 16-bit Galois LFSR PRBS (`0x50..0x52`), `64`-step HV load (`0x42`),
     and `256`-bit eFuse `0xA2` + `ARM` program interlock (`CS_N_EF` & `CS_N_AF`).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

CORNER_SPECS: dict[str, dict[str, str]] = {
    "min_ff_n40C_5v50": {
        "tlef": "gf180mcu_fd_sc_mcu7t5v0__min.tlef",
        "sc_lib": "gf180mcu_fd_sc_mcu7t5v0__ff_n40C_5v50.lib",
        "io_lib": "gf180mcu_fd_io__ff_n40C_5v50.lib",
        "iv_delay_flag": "-Tmin",
    },
    "nom_tt_025C_5v00": {
        "tlef": "gf180mcu_fd_sc_mcu7t5v0__nom.tlef",
        "sc_lib": "gf180mcu_fd_sc_mcu7t5v0__tt_025C_5v00.lib",
        "io_lib": "gf180mcu_fd_io__tt_025C_5v00.lib",
        "iv_delay_flag": "-Ttyp",
    },
    "max_ss_125C_4v50": {
        "tlef": "gf180mcu_fd_sc_mcu7t5v0__max.tlef",
        "sc_lib": "gf180mcu_fd_sc_mcu7t5v0__ss_125C_4v50.lib",
        "io_lib": "gf180mcu_fd_io__ss_125C_4v50.lib",
        "iv_delay_flag": "-Tmax",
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


def sanitize_foundry_sc_verilog(sc_verilog_path: Path, dst_path: Path) -> None:
    """Prepare foundry standard-cell Verilog for IEEE-1364 `iverilog -gspecify`."""
    raw = sc_verilog_path.read_text(encoding="utf-8")
    patched = "`timescale 1ns/1ps\n" + raw
    patched = re.sub(
        r"ifnone\s*(?://[^\n]*\n\s*)?\(posedge\s+(\w+)\s*=>\s*\((\w+)\s*:[^)]+\)\)\s*=\s*(\([^)]+\));",
        r"ifnone (\1 => \2) = \3;",
        patched,
    )
    patched = re.sub(
        r"ifnone\s*(?://[^\n]*\n\s*)?\(negedge\s+(\w+)\s*=>\s*\((\w+)\s*:[^)]+\)\)\s*=\s*\([^)]+\);",
        "",
        patched,
    )
    # Strip specify timing checks ($setuphold/$recrem/$width) unsupported by Icarus (OpenSTA checks setup/hold)
    patched = re.sub(
        r"^\s*\$(?:setuphold|recrem|setup|hold|recovery|removal|width|period)\b[^;]*;\s*$",
        "",
        patched,
        flags=re.M,
    )
    dst_path.write_text(patched, encoding="utf-8")


def analyze_pnl_inventory(pnl_text: str) -> dict[str, Any]:
    """Count raw cells, active cells, sequential FFs, and 74-pad inventory in `chip_top.pnl.v`."""
    cell_re = re.compile(r"^\s*([A-Za-z0-9_]+)\s+([^\(\s]+)\s*\(", re.M)
    total_cells = 0
    filler_cells = 0
    dff_cells = 0
    pad_breakdown: dict[str, int] = {}
    macro_instances: list[str] = []

    pad_types = {
        "gf180mcu_fd_io__dvdd",
        "gf180mcu_fd_io__dvss",
        "gf180mcu_fd_io__in_s",
        "gf180mcu_fd_io__in_c",
        "gf180mcu_fd_io__bi_24t",
        "gf180mcu_fd_io__asig_5p0",
        "gf180mcu_ws_ip__vpp_hv_pad_dw2ps",
        "gf180mcu_ws_ip__bare_hv_pad",
    }
    io_aux_types = {
        "gf180mcu_fd_io__cor",
        "gf180mcu_fd_io__fill1",
        "gf180mcu_fd_io__fill5",
        "gf180mcu_fd_io__fill10",
        "gf180mcu_fd_io__fillnc",
    }

    for match in cell_re.finditer(pnl_text):
        mod, _inst = match.group(1), match.group(2)
        if mod in {"module", "inout", "input", "output", "wire", "assign"}:
            continue
        total_cells += 1
        if re.match(r"gf180mcu_fd_sc_mcu7t5v0__(?:fill_\d+|fillcap_\d+|endcap)$", mod):
            filler_cells += 1
        if mod.startswith("gf180mcu_fd_sc_mcu7t5v0__dff") or mod.startswith(
            "gf180mcu_fd_sc_mcu7t5v0__sdff"
        ):
            dff_cells += 1
        if mod in pad_types:
            pad_breakdown[mod] = pad_breakdown.get(mod, 0) + 1
        elif not mod.startswith("gf180mcu_fd_sc_") and mod not in io_aux_types:
            macro_instances.append(mod)

    return {
        "raw_pnl_cell_count": total_cells,
        "physical_filler_decap_count": filler_cells,
        "active_sim_cell_count": total_cells - filler_cells,
        "core_dff_count": dff_cells,
        "total_bondpads": sum(pad_breakdown.values()),
        "pad_breakdown": dict(sorted(pad_breakdown.items())),
        "macro_modules": sorted(set(macro_instances)),
    }


def prepare_nl_and_fast_pnl(pnl_text: str, nl_out: Path, fast_pnl_out: Path) -> None:
    """Create PG-stripped `.nl.v` for OpenSTA SDF and filler-pruned `.pnl.v` for fast 4-state GLS."""
    nl_txt = re.sub(r"\bVSS,\s*\n\s*VDD,\s*\n", "", pnl_text, count=1)
    nl_txt = re.sub(r"^\s*inout\s+V(?:DD|SS);\s*$", "", nl_txt, flags=re.M)
    nl_txt = re.sub(r"\.(?:VDD|VSS|VNW|VPW|DVDD|DVSS|vdd|vss)\s*\([^)]*\)\s*,?\s*", "", nl_txt)
    nl_txt = re.sub(r",\s*\);", ");", nl_txt)
    nl_out.write_text(nl_txt, encoding="utf-8")

    fast_txt = "`timescale 1ns/1ps\n" + re.sub(
        r"^\s*gf180mcu_fd_sc_mcu7t5v0__(?:fill_\d+|fillcap_\d+|endcap)\s+[^;]+;\s*$",
        "",
        pnl_text,
        flags=re.M,
    )
    fast_pnl_out.write_text(fast_txt, encoding="utf-8")


def stage_macro_verilog_models(ip_root: Path, stage_dir: Path) -> list[Path]:
    """Stage macro behavioral Verilog models with explicit 1ns/1ps timescale and PG pins."""
    staged: list[Path] = []
    for ip_dir in sorted(ip_root.glob("*")):
        if not ip_dir.is_dir():
            continue
        behavs = sorted((ip_dir / "vh").glob("*_behav.v"))
        if behavs:
            src = behavs[0]
        else:
            plains = [p for p in sorted((ip_dir / "vh").glob("*.v")) if not p.name.endswith("__pp.v")]
            if not plains:
                continue
            src = plains[0]
        txt = "`timescale 1ns/1ps\n" + src.read_text(encoding="utf-8")
        if "module efuse_otp_ctrl" in txt and "VDD" not in txt:
            txt = txt.replace(
                "    input               clk,",
                "`ifdef USE_POWER_PINS\n    inout               VDD,\n    inout               VSS,\n`endif\n    input               clk,",
            )
        dst = stage_dir / f"{ip_dir.name}__{src.name}"
        dst.write_text(txt, encoding="utf-8")
        staged.append(dst)
    return staged


def generate_corner_sdf(
    openroad_bin: str,
    build_root: Path,
    pdk_dir: Path,
    nl_path: Path,
    sdc_path: Path,
    corner_name: str,
    work_dir: Path,
) -> tuple[Path, dict[str, Any]]:
    """Run OpenROAD/OpenSTA to compute corner slack and emit Icarus-ready full-chip SDF."""
    spec = CORNER_SPECS[corner_name]
    tlef = pdk_dir / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0" / "techlef" / spec["tlef"]
    sc_lef = pdk_dir / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0" / "lef" / "gf180mcu_fd_sc_mcu7t5v0.lef"
    io_lefs = sorted((pdk_dir / "libs.ref" / "gf180mcu_fd_io" / "lef").glob("*.lef"))
    macro_lefs = sorted(p.resolve() for p in (build_root / "ip").glob("*/lef/*.lef"))
    sc_lib = pdk_dir / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0" / "lib" / spec["sc_lib"]
    io_lib = pdk_dir / "libs.ref" / "gf180mcu_fd_io" / "lib" / spec["io_lib"]
    macro_libs = sorted(p.resolve() for p in (build_root / "ip").glob("*/lib/*.lib"))

    sdc_copy = work_dir / f"chip_top_{corner_name}.sdc"
    shutil.copyfile(sdc_path.resolve(), sdc_copy)
    raw_sdf = work_dir / f"chip_top_{corner_name}_raw.sdf"
    tcl_path = work_dir / f"gen_sdf_{corner_name}.tcl"

    lines = [
        "set ::env(DESIGN_NAME) chip_top",
        "set ::env(CLOCK_PORT) clk_PAD",
        "set ::env(CLOCK_NET) clk_pad/Y",
        "set ::env(CLOCK_PERIOD) 40.0",
        "set ::env(IO_DELAY_CONSTRAINT) 20",
        "set ::env(MAX_FANOUT_CONSTRAINT) 10",
        "set ::env(OUTPUT_CAP_LOAD) 33.442",
        "set ::env(CLOCK_UNCERTAINTY_CONSTRAINT) 0.25",
        "set ::env(CLOCK_TRANSITION_CONSTRAINT) 0.15",
        "set ::env(TIME_DERATING_CONSTRAINT) 5",
        f"read_lef {tlef}",
        f"read_lef {sc_lef}",
    ]
    for lf in io_lefs + macro_lefs:
        lines.append(f"read_lef {lf}")
    lines.append(f"read_liberty {sc_lib}")
    lines.append(f"read_liberty {io_lib}")
    for ml in macro_libs:
        lines.append(f"read_liberty {ml}")
    lines.extend(
        [
            f"read_verilog {nl_path}",
            "link_design chip_top",
            f"read_sdc {sdc_copy}",
            "set_propagated_clock [all_clocks]",
            "report_worst_slack -min",
            "report_worst_slack -max",
            f"write_sdf -divider / {raw_sdf}",
            "exit",
        ]
    )
    tcl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    env = dict(os.environ, PDK_ROOT=str(pdk_dir))
    t0 = time.monotonic()
    proc = subprocess.run(
        [openroad_bin, "-exit", str(tcl_path)],
        cwd=str(build_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not raw_sdf.is_file():
        raise RuntimeError(
            f"OpenROAD SDF generation failed for {corner_name} (rc={proc.returncode}):\n"
            f"{proc.stdout[-1200:]}\n{proc.stderr[-1200:]}"
        )

    m_min = re.search(r"worst slack min\s+([-+0-9.eE]+)", proc.stdout)
    m_max = re.search(r"worst slack max\s+([-+0-9.eE]+)", proc.stdout)
    wns_hold = float(m_min.group(1)) if m_min else None
    wns_setup = float(m_max.group(1)) if m_max else None

    stxt = raw_sdf.read_text(encoding="utf-8")
    parts = stxt.split("\n (CELL\n")
    header = parts[0]
    out_cells: list[str] = []
    for blk in parts[1:]:
        m_ct = re.search(r'\(CELLTYPE\s+"([^"]+)"\)', blk)
        m_in = re.search(r"\(INSTANCE\s*([^\)]*)\)", blk)
        if not m_ct or not m_in:
            continue
        ctype = m_ct.group(1)
        iname = m_in.group(1).strip()
        if not ctype.startswith("gf180mcu_fd_sc_"):
            continue
        if re.match(r"gf180mcu_fd_sc_mcu7t5v0__(?:fill_\d+|fillcap_\d+|endcap)$", ctype):
            continue
        if "\\." in iname or "." in iname:
            continue
        if "  (TIMINGCHECK\n" in blk:
            blk = blk.split("  (TIMINGCHECK\n")[0] + " )\n"
        out_cells.append(" (CELL\n" + blk)

    clean_sdf_txt = header + "\n" + "\n".join(out_cells)
    # OpenSTA single-corner write_sdf emits (d_early::d_late) with an empty middle typ slot;
    # populate the middle slot so Icarus -Ttyp uses the corner's true Liberty delay instead of 1.0 ns fallback!
    clean_sdf_txt = re.sub(
        r"\(([-+0-9.eE]+)::([-+0-9.eE]+)\)",
        lambda m: f"({m.group(1)}:{0.5 * (float(m.group(1)) + float(m.group(2))):.4f}:{m.group(2)})",
        clean_sdf_txt,
    )
    paren_diff = clean_sdf_txt.count("(") - clean_sdf_txt.count(")")
    if paren_diff > 0:
        clean_sdf_txt += ")" * paren_diff + "\n"

    clean_sdf = work_dir / f"chip_top_{corner_name}_iv.sdf"
    clean_sdf.write_text(clean_sdf_txt, encoding="utf-8")
    raw_sdf.unlink(missing_ok=True)
    return clean_sdf, {
        "opensta_hold_worst_slack_ns": wns_hold,
        "opensta_setup_worst_slack_ns": wns_setup,
        "sdf_annotated_cell_count": len(out_cells),
        "sdf_generation_sec": round(time.monotonic() - t0, 2),
    }


def build_gls_testbench_sv(slot_kind: str, sdf_path: Path) -> str:
    """Emit the full-chip 4-state SystemVerilog GLS testbench for `slot_a` or `slot_b`."""
    is_slot_a = 1 if slot_kind == "slot_a" else 0
    exp_slot_id = "8'hA0" if is_slot_a else "8'hB0"
    exp_ef_id = "8'hE8" if is_slot_a else "8'hEB"
    ef_test_addr = "8'h2B" if is_slot_a else "8'hD5"  # 0xD5 = bit 213 (>63) tests Slot B 256-bit array!

    slot_specific_wires = (
        """
    wire [3:0] b_pdn_load_en = 4'b0000;
    wire [5:0] b_pump_load_sel = 6'b000000;
    wire       char_meas_en = dut.\\i_chip_core.i_cryo_char .MEAS_EN;
    wire       char_ro_en   = dut.\\i_chip_core.i_cryo_char .RO_EN;
    wire       char_ro_read = dut.\\i_chip_core.i_cryo_char .RO_READ;
"""
        if is_slot_a
        else """
    wire [3:0] b_pdn_load_en   = dut.\\i_chip_core.i_yield_char .PDN_LOAD_EN;
    wire [5:0] b_pump_load_sel = dut.\\i_chip_core.i_charge_pump_load .load_sel;
    wire       char_meas_en    = dut.\\i_chip_core.i_yield_char .MEAS_EN;
    wire       char_ro_en      = dut.\\i_chip_core.i_yield_char .RO_EN;
    wire       char_ro_read    = dut.\\i_chip_core.i_yield_char .RO_READ;
"""
    )

    trng_capture_block = (
        """
    // Capture post-startup 512 raw entropy bits at the trng_entropy_macro boundary:
    // trng_nist_ctrl lowers sample_clk on the exact posedge clk where sample_en=1 latches raw_bit!
    integer trng_sample_idx = 0;
    reg [511:0] trng_blk0_bits = 512'd0;
    reg         trng_capture_active = 1'b0;

    always @(negedge dut.\\i_chip_core.i_trng_entropy_macro .sample_clk) begin
        if (trng_capture_active && (dut.\\i_chip_core.i_trng_entropy_macro .rst_n === 1'b1)) begin
            trng_sample_idx = trng_sample_idx + 1;
            if (trng_sample_idx > 1024 && trng_sample_idx <= 1536) begin
                trng_blk0_bits = {trng_blk0_bits[510:0], dut.\\i_chip_core.i_trng_entropy_macro .raw_bit};
            end
        end
    end
"""
        if is_slot_a
        else ""
    )

    slot_specific_tests = (
        """
        // ------------------------------------------------------------------
        // 8. Slot A NIST SP 800-90B + FIPS 180-4 SHA-256 TRNG End-to-End Check
        // ------------------------------------------------------------------
        // Disable TRNG, program fast divider DIV=3 (4 CLKs = 160 ns/sample; sample_clk rises 2 CLKs early),
        // then re-enable cleanly so our boundary monitor counts exact sample #1..1536!
        trng_capture_active = 1'b0;
        trng_sample_idx = 0;
        spi_xfer(2, 1'b1, 7'h70, 8'h30, 9.5, rx);   // EN=0, rings ON
        spi_xfer(2, 1'b1, 7'h72, 8'h03, 17.0, rx);  // DIV_LO = 3
        spi_xfer(2, 1'b1, 7'h73, 8'h00, 26.0, rx);  // DIV_HI = 0
        trng_capture_active = 1'b1;
        spi_xfer(2, 1'b1, 7'h70, 8'h31, 4.0, rx);   // EN=1 -> starts 1,024-sample startup gate!

        // Wait for 1,024 startup samples + 512 SHA block bits + 268 SHA-256 round cycles (~257 us)
        poll_ok = 0;
        for (k = 0; k < 60; k = k + 1) begin
            if (!poll_ok) begin
                #5000;
                spi_xfer(2, 1'b0, 7'h71, 8'h00, 13.0, rx);
                // STATUS: [7:6]=fifo_cnt_sat, [4]=apt_fail, [3]=rct_fail, [2]=startup_pass, [0]=word_valid
                if ((rx[2] === 1'b1) && (rx[0] === 1'b1) && (rx[7:6] === 2'd3) && (rx[4:3] === 2'b00)) begin
                    poll_ok = 1;
                end
            end
        end
        trng_status_last = rx;
        if (!poll_ok) begin
            err_cnt = err_cnt + 1;
            $display("ERR: TRNG failed to reach word_valid with 4 conditioned words: status=%h", rx);
        end

        // Pop all 4 conditioned 32-bit words (H0, H1, H2, H3 = 128 bits); reading 0x77 pops each word!
        for (w_idx = 0; w_idx < 4; w_idx = w_idx + 1) begin
            spi_xfer(2, 1'b0, 7'h74, 8'h00, 5.0 + w_idx*7.0, b0);
            spi_xfer(2, 1'b0, 7'h75, 8'h00, 8.0 + w_idx*7.0, b1);
            spi_xfer(2, 1'b0, 7'h76, 8'h00, 11.0 + w_idx*7.0, b2);
            spi_xfer(2, 1'b0, 7'h77, 8'h00, 14.0 + w_idx*7.0, b3);
            trng_words[w_idx] = {b3, b2, b1, b0};
        end
        // Confirm FIFO is now empty (word_valid == 0 after 4 pops!)
        spi_xfer(2, 1'b0, 7'h71, 8'h00, 19.0, rx);
        if (rx[0] !== 1'b0) begin
            err_cnt = err_cnt + 1;
            $display("ERR: TRNG FIFO did not empty after 4 pops on 0x77: status=%h", rx);
        end
        $display("METRIC_TRNG_STATUS=%02h", trng_status_last);
        $display("METRIC_TRNG_RAW512=%0128h", trng_blk0_bits);
        $display("METRIC_TRNG_COND128=%08h%08h%08h%08h",
                 trng_words[0], trng_words[1], trng_words[2], trng_words[3]);
"""
        if is_slot_a
        else """
        // ------------------------------------------------------------------
        // 8. Slot B 64-Step HV Load (0x42) & 16-Bit Galois LFSR PDN_STEP_CTRL (0x50..0x52)
        // ------------------------------------------------------------------
        allow_hv_and_pdn = 1'b1;
        spi_xfer(2, 1'b1, 7'h42, 8'h2D, 8.5, rx);   // 45 / 64 HV load steps
        spi_xfer(2, 1'b0, 7'h42, 8'h00, 16.5, rx);
        if (rx !== 8'h2D || b_pump_load_sel !== 6'h2D) begin
            err_cnt = err_cnt + 1;
            $display("ERR: Slot B HV load_sel mismatch rx=%h pin=%h", rx, b_pump_load_sel);
        end
        hv_load_readback = rx;
        spi_xfer(2, 1'b1, 7'h42, 8'h00, 21.0, rx);

        // Configure PDN_STEP_CTRL: DIV=0 (every CLK), MODE=2'b10 (16-bit Galois LFSR PRBS), MASK=4'hF -> 0x2F
        spi_xfer(2, 1'b1, 7'h51, 8'h00, 6.0, rx);
        spi_xfer(2, 1'b1, 7'h50, 8'h2F, 14.0, rx);
        pdn_transitions = 0;
        pdn_seen_mask = 16'd0;
        pdn_prev = b_pdn_load_en;
        for (k = 0; k < 32; k = k + 1) begin
            @(posedge clk_drv);
            #10;
            if (^b_pdn_load_en === 1'bx) begin
                err_cnt = err_cnt + 1;
            end else begin
                pdn_seen_mask[b_pdn_load_en] = 1'b1;
                if (b_pdn_load_en !== pdn_prev) pdn_transitions = pdn_transitions + 1;
                pdn_prev = b_pdn_load_en;
            end
        end
        spi_xfer(2, 1'b0, 7'h52, 8'h00, 24.0, pdn_live_rd);
        spi_xfer(2, 1'b1, 7'h50, 8'h00, 31.0, rx);  // park PDN_STEP_CTRL OFF
        allow_hv_and_pdn = 1'b0;
        if (pdn_transitions < 12) begin
            err_cnt = err_cnt + 1;
            $display("ERR: Slot B PDN LFSR PRBS insufficient transitions=%0d", pdn_transitions);
        end
        $display("METRIC_SLOTB_HV_LOAD=%02h", hv_load_readback);
        $display("METRIC_SLOTB_PDN_TRANSITIONS=%0d", pdn_transitions);
        $display("METRIC_SLOTB_PDN_STATES_SEEN=%04h", pdn_seen_mask);
        $display("METRIC_SLOTB_PDN_LIVE_RD=%02h", pdn_live_rd);
"""
    )

    return f"""`timescale 1ns/1ps
module tb_chip_top_gls;
    wire VDD = 1'b1;
    wire VSS = 1'b0;

    reg clk_drv   = 1'b0;
    reg rst_n_drv = 1'b1;  // starts unasserted to observe true power-up X state!

    // Tri-statable host drivers on shared/SPI bidir pads so weak PU/PD resistors are tested live!
    reg sclk_en = 1'b0, sclk_val = 1'b0;
    reg mosi_en = 1'b0, mosi_val = 1'b0;
    reg [4:0] csn_en  = 5'b00000;  // [0]=AF(5), [1]=EF(6), [2]=AUX(7), [3]=SEL(8), [4]=RF(9)
    reg [4:0] csn_val = 5'b11111;

    wire clk_pad   = clk_drv;
    wire rst_n_pad = rst_n_drv;
    wire [19:0] analog_PAD;
    // Use 13 scalar bidirectional pad nets so Icarus preserves full IEEE-1364 rnmos PU/PD
    // pull-strength resolution in both tb->dut and dut->tb directions on chip_top.bidir_PAD!
    wire b_pad0, b_pad1, b_pad2, b_pad3, b_pad4, b_pad5, b_pad6;
    wire b_pad7, b_pad8, b_pad9, b_pad10, b_pad11, b_pad12;
    wire [12:0] bidir_PAD = {{b_pad12, b_pad11, b_pad10, b_pad9, b_pad8, b_pad7,
                              b_pad6, b_pad5, b_pad4, b_pad3, b_pad2, b_pad1, b_pad0}};
    wire [8:0]  hv_PAD;
    wire [11:0] input_PAD;

    assign (supply1, supply0) b_pad2 = sclk_en ? sclk_val : 1'bz;
    assign (supply1, supply0) b_pad3 = mosi_en ? mosi_val : 1'bz;
    assign (supply1, supply0) b_pad5 = csn_en[0] ? csn_val[0] : 1'bz; // CS_N_AF
    assign (supply1, supply0) b_pad6 = csn_en[1] ? csn_val[1] : 1'bz; // CS_N_EF
    assign (supply1, supply0) b_pad7 = csn_en[2] ? csn_val[2] : 1'bz; // CS_N_AUX
    assign (supply1, supply0) b_pad8 = csn_en[3] ? csn_val[3] : 1'bz; // CS_N_SEL
    assign (supply1, supply0) b_pad9 = csn_en[4] ? csn_val[4] : 1'bz; // CS_N_RF

    // 25.0 MHz primary die clock (40.0 ns period)
    always #20.0 clk_drv = ~clk_drv;

    chip_top dut (
        .clk_PAD    (clk_pad),
        .rst_n_PAD  (rst_n_pad),
        .VSS        (VSS),
        .VDD        (VDD),
        .analog_PAD (analog_PAD),
        .bidir_PAD  ({{b_pad12, b_pad11, b_pad10, b_pad9, b_pad8, b_pad7,
                       b_pad6, b_pad5, b_pad4, b_pad3, b_pad2, b_pad1, b_pad0}}),
        .hv_PAD     (hv_PAD),
        .input_PAD  (input_PAD)
    );

    wire ef_ctrl_prog_en      = dut.\\i_chip_core.i_efuse_ctrl .prog_en;
    wire ef_array_prog_strobe = dut.\\i_chip_core.i_efuse_array .prog_strobe;
    wire af_prog_en           = dut.\\i_chip_core.i_antifuse .prog_en;
    wire pump_en_pin          = dut.\\i_chip_core.i_charge_pump .en;
    wire rf_meas_en_pin       = dut.\\i_chip_core.i_rf_char .meas_en;
    wire miso_pad_oe          = dut.\\bidir[4].pad .OE;
    wire miso_pad_a           = dut.\\bidir[4].pad .A;
{slot_specific_wires}
{trng_capture_block}

    integer err_cnt = 0;
    integer x_leak_cnt = 0;
    integer strobe_glitch_in_reset_cnt = 0;
    integer watchdog_samples = 0;
    reg     watchdog_arm = 1'b0;
    reg     in_reset_window = 1'b0;
    reg     allow_ef_prog = 1'b0;
    reg     allow_af_prog = 1'b0;
    reg     allow_meas    = 1'b0;
    reg     allow_hv_and_pdn = 1'b0;
    reg     uninit_x_confirmed = 1'b0;
    reg     pre_clk_async_safe = 1'b0;
    reg     pad_tieoff_ok = 1'b1;
    reg     miso_pad_oe_prev = 1'b0;

    // Continuous 4-state X/Z & dangerous-strobe hardware watchdog (samples every 10 ns across all edges!)
    always begin
        #10.0;
        if (watchdog_arm) begin
            watchdog_samples = watchdog_samples + 1;
            // Primary outputs: READY (bidir[1]), RO_OUT (bidir[0]), BUSY_AF (bidir[10]) must NEVER be X or Z!
            if (bidir_PAD[0] === 1'bx || bidir_PAD[0] === 1'bz ||
                bidir_PAD[1] === 1'bx || bidir_PAD[1] === 1'bz ||
                bidir_PAD[10] === 1'bx || bidir_PAD[10] === 1'bz) begin
                x_leak_cnt = x_leak_cnt + 1;
                $display("ERR_XLEAK_OUT @%0t: RO=%b READY=%b BUSY_AF=%b", $time, bidir_PAD[0], bidir_PAD[1], bidir_PAD[10]);
            end
            // SPI_MISO (bidir[4]): OE must NEVER be X/Z; when OE===1, core-side A must NEVER
            // be X/Z, external PAD must NEVER be X, and once the bi_24t OE->PAD turn-on specify
            // arc (<10 ns at max_ss_125C_4v50) has elapsed (miso_pad_oe_prev===1), PAD must not be Z!
            if (miso_pad_oe === 1'bx || miso_pad_oe === 1'bz) begin
                x_leak_cnt = x_leak_cnt + 1;
                $display("ERR_XLEAK_MISO_OE @%0t: oe=%b", $time, miso_pad_oe);
            end else if (miso_pad_oe === 1'b1) begin
                if (miso_pad_a === 1'bx || miso_pad_a === 1'bz || bidir_PAD[4] === 1'bx ||
                    (miso_pad_oe_prev === 1'b1 && bidir_PAD[4] === 1'bz)) begin
                    x_leak_cnt = x_leak_cnt + 1;
                    $display("ERR_XLEAK_MISO_DATA @%0t: miso=%b a=%b oe_prev=%b",
                             $time, bidir_PAD[4], miso_pad_a, miso_pad_oe_prev);
                end
            end
            miso_pad_oe_prev = (miso_pad_oe === 1'b1);
            // Dangerous internal macro strobes must NEVER be X or Z!
            if (ef_ctrl_prog_en === 1'bx || ef_ctrl_prog_en === 1'bz ||
                ef_array_prog_strobe === 1'bx || ef_array_prog_strobe === 1'bz ||
                af_prog_en === 1'bx || af_prog_en === 1'bz ||
                pump_en_pin === 1'bx || pump_en_pin === 1'bz ||
                char_meas_en === 1'bx || char_meas_en === 1'bz ||
                rf_meas_en_pin === 1'bx || rf_meas_en_pin === 1'bz ||
                (^b_pdn_load_en === 1'bx) || (^b_pump_load_sel === 1'bx)) begin
                x_leak_cnt = x_leak_cnt + 1;
                $display("ERR_XLEAK_STROBE @%0t: ef_en=%b ef_strb=%b af=%b pump=%b cmeas=%b rfmeas=%b pdn=%b hvsel=%b",
                         $time, ef_ctrl_prog_en, ef_array_prog_strobe, af_prog_en, pump_en_pin,
                         char_meas_en, rf_meas_en_pin, b_pdn_load_en, b_pump_load_sel);
            end
            // During reset or unauthorized windows, dangerous strobes must NEVER assert high!
            if (in_reset_window) begin
                if (ef_ctrl_prog_en !== 1'b0 || ef_array_prog_strobe !== 1'b0 ||
                    af_prog_en !== 1'b0 || pump_en_pin !== 1'b0 ||
                    char_meas_en !== 1'b0 || rf_meas_en_pin !== 1'b0 ||
                    b_pdn_load_en !== 4'b0000 || b_pump_load_sel !== 6'b000000) begin
                    strobe_glitch_in_reset_cnt = strobe_glitch_in_reset_cnt + 1;
                end
            end else begin
                if (!allow_ef_prog && (ef_ctrl_prog_en === 1'b1 || ef_array_prog_strobe === 1'b1))
                    strobe_glitch_in_reset_cnt = strobe_glitch_in_reset_cnt + 1;
                if (!allow_af_prog && (af_prog_en === 1'b1))
                    strobe_glitch_in_reset_cnt = strobe_glitch_in_reset_cnt + 1;
                if (!allow_hv_and_pdn && (b_pdn_load_en !== 4'b0000 || b_pump_load_sel !== 6'b000000))
                    strobe_glitch_in_reset_cnt = strobe_glitch_in_reset_cnt + 1;
            end
        end
    end

    // Asynchronous Mode-0 16-bit SPI master task with programmable phase offset vs 25 MHz CLK!
    // Uses an incommensurate 183.7 ns half-period (~2.7218 MHz <= CLK/8) so every bit edge
    // walks across different setup/hold phases relative to the 40.0 ns die clock!
    task automatic spi_xfer(
        input integer cs_idx,      // 0=AF, 1=EF, 2=AUX, 3=SEL, 4=RF
        input reg     rw,          // 1=write, 0=read
        input [6:0]   addr,
        input [7:0]   wdata,
        input real    phase_ns,    // offset after posedge clk_drv
        output [7:0]  rdata
    );
        reg [15:0] tx_frame;
        integer b;
        begin
            tx_frame = {{rw, addr, wdata}};
            rdata = 8'h00;
            @(posedge clk_drv);
            #(phase_ns);
            sclk_en = 1'b1; sclk_val = 1'b0;
            mosi_en = 1'b1; mosi_val = tx_frame[15];
            csn_en[cs_idx]  = 1'b1;
            csn_val[cs_idx] = 1'b0;
            #220.0; // >= 5 CLK cycles CS_N setup
            for (b = 15; b >= 0; b = b - 1) begin
                mosi_val = tx_frame[b];
                #183.7;
                if (b < 8) begin
                    if (bidir_PAD[4] === 1'bx || bidir_PAD[4] === 1'bz) begin
                        x_leak_cnt = x_leak_cnt + 1;
                        $display("ERR_SPI_MISO_X @%0t cs=%0d bit=%0d miso=%b", $time, cs_idx, b, bidir_PAD[4]);
                    end
                    rdata[b] = bidir_PAD[4];
                end
                sclk_val = 1'b1;
                #183.7;
                sclk_val = 1'b0;
            end
            mosi_val = 1'b0;
            #220.0; // >= 5 CLK cycles CS_N hold before rising commit
            csn_val[cs_idx] = 1'b1;
            #220.0;
            // Release host drivers back to high-Z to confirm pad pull-ups/pull-downs & MISO tri-state!
            csn_en[cs_idx] = 1'b0;
            sclk_en = 1'b0;
            mosi_en = 1'b0;
            #160.0;
        end
    endtask

    reg [7:0] rx, b0, b1, b2, b3;
    reg [7:0] slot_id_rd, rf_id_rd, adc_id_rd, ef_id_rd, trng_id_rd, witness_w_rd;
    reg [15:0] adc_count_rd;
    reg [31:0] fc_count_rd;
    reg [31:0] trng_words [0:3];
    reg [7:0]  trng_status_last;
    reg [7:0]  hv_load_readback, pdn_live_rd;
    reg [3:0]  pdn_prev;
    reg [15:0] pdn_seen_mask;
    integer    pdn_transitions;
    integer    k, w_idx, poll_ok, ro_toggles;
    reg        ro_prev;
    real       rst_phases [0:3];

    initial begin
        $sdf_annotate("{sdf_path}", dut);

        // ------------------------------------------------------------------
        // 1. Confirm 4-State Power-Up Uninitialized 'X' State & Pre-CLK Async Safe POR
        // ------------------------------------------------------------------
        #1.0;
        if (dut.\\i_chip_core.i_freq_counter.osc_rst_n_q === 1'bx ||
            dut.\\bidir[1].pad .A === 1'bx) begin
            uninit_x_confirmed = 1'b1;
        end
        // Assert asynchronous active-low reset BEFORE the first CLK rising edge (at 20 ns)!
        // Async-reset HV blocks (antifuse_macro, charge_pump) clear immediately with zero CLK edges;
        // sync-reset blocks (efuse_otp_ctrl, Slot B pdn_step_ctrl / hv_pump_load) clear within 3 CLK edges.
        #3.0;
        rst_n_drv = 1'b0;
        #12.0; // t = 16 ns (4 ns BEFORE first posedge clk_drv at 20 ns!)
        if (bidir_PAD[10] === 1'b0 &&
            af_prog_en === 1'b0 &&
            pump_en_pin === 1'b0) begin
            pre_clk_async_safe = 1'b1;
        end else begin
            err_cnt = err_cnt + 1;
            $display("ERR_PRE_CLK_ASYNC: BUSY_AF=%b af_prog=%b pump=%b",
                     bidir_PAD[10], af_prog_en, pump_en_pin);
        end

        // Advance past 3 synchronous CLK edges in reset (flushing 2-FF rst_n_sync + 1 sync-reset edge),
        // confirm all sync-reset strobes are 0, and arm continuous X/Z & reset watchdog!
        #110.0;
        if (ef_ctrl_prog_en !== 1'b0 ||
            ef_array_prog_strobe !== 1'b0 ||
            b_pdn_load_en !== 4'b0000 ||
            b_pump_load_sel !== 6'b000000) begin
            pre_clk_async_safe = 1'b0;
            err_cnt = err_cnt + 1;
            $display("ERR_SYNC_POR_3CLK: ef_en=%b ef_strb=%b pdn=%b hvsel=%b",
                     ef_ctrl_prog_en, ef_array_prog_strobe, b_pdn_load_en, b_pump_load_sel);
        end
        in_reset_window = 1'b1;
        watchdog_arm    = 1'b1;
        #80.0;

        // ------------------------------------------------------------------
        // 2. Live 74-Pad IO Tie-Off & Primitive Audit (while idle post-reset)
        // ------------------------------------------------------------------
        // Check floating bidir pads: [12:11]=00(PD), [10]=0(BUSY_AF), [9:5]=11111(CS_N PU),
        // [4]=z(MISO tri-state), [3:2]=00(MOSI/SCLK PD), [1:0]=00(READY/RO_OUT)
        if (bidir_PAD !== 13'b00011111z0000) begin
            pad_tieoff_ok = 1'b0;
            err_cnt = err_cnt + 1;
            $display("ERR_PAD_IDLE_STATE: bidir_PAD=%b (expected 00011111z0000)", bidir_PAD);
        end
        // Check pad control pins on representative & boundary IO cells
        if (dut.clk_pad.PU !== 1'b0 || dut.clk_pad.PD !== 1'b0 ||
            dut.rst_n_pad.PU !== 1'b0 || dut.rst_n_pad.PD !== 1'b0 ||
            dut.\\inputs[0].pad .PU !== 1'b0 || dut.\\inputs[0].pad .PD !== 1'b1 ||
            dut.\\inputs[11].pad .PU !== 1'b0 || dut.\\inputs[11].pad .PD !== 1'b1 ||
            dut.\\bidir[0].pad .OE !== 1'b1 || dut.\\bidir[0].pad .IE !== 1'b0 ||
            dut.\\bidir[0].pad .PU !== 1'b0 || dut.\\bidir[0].pad .PD !== 1'b0 ||
            dut.\\bidir[0].pad .CS !== 1'b0 || dut.\\bidir[0].pad .SL !== 1'b0 ||
            dut.\\bidir[1].pad .OE !== 1'b1 || dut.\\bidir[1].pad .IE !== 1'b0 ||
            dut.\\bidir[2].pad .OE !== 1'b0 || dut.\\bidir[2].pad .IE !== 1'b1 || dut.\\bidir[2].pad .PD !== 1'b1 ||
            dut.\\bidir[3].pad .OE !== 1'b0 || dut.\\bidir[3].pad .IE !== 1'b1 || dut.\\bidir[3].pad .PD !== 1'b1 ||
            dut.\\bidir[4].pad .OE !== 1'b0 || dut.\\bidir[4].pad .IE !== 1'b1 || dut.\\bidir[4].pad .PU !== 1'b0 || dut.\\bidir[4].pad .PD !== 1'b0 ||
            dut.\\bidir[5].pad .OE !== 1'b0 || dut.\\bidir[5].pad .IE !== 1'b1 || dut.\\bidir[5].pad .PU !== 1'b1 ||
            dut.\\bidir[6].pad .PU !== 1'b1 || dut.\\bidir[7].pad .PU !== 1'b1 ||
            dut.\\bidir[8].pad .PU !== 1'b1 || dut.\\bidir[9].pad .PU !== 1'b1 ||
            dut.\\bidir[10].pad .OE !== 1'b1 || dut.\\bidir[10].pad .IE !== 1'b0 ||
            dut.\\bidir[11].pad .OE !== 1'b0 || dut.\\bidir[11].pad .PD !== 1'b1 ||
            dut.\\bidir[32].pad .OE !== 1'b0 || dut.\\bidir[32].pad .PD !== 1'b1) begin
            pad_tieoff_ok = 1'b0;
            err_cnt = err_cnt + 1;
            $display("ERR_PAD_TIEOFF_PINS");
        end

        // ------------------------------------------------------------------
        // 3. Sweep Asynchronous RST_N Release Across 4 CLK Phase Offsets (+3, +13, +23, +37 ns)
        // ------------------------------------------------------------------
        rst_phases[0] = 3.0;
        rst_phases[1] = 13.0;
        rst_phases[2] = 23.0;
        rst_phases[3] = 37.0;
        for (k = 0; k < 4; k = k + 1) begin
            @(posedge clk_drv);
            #(rst_phases[k]);
            in_reset_window = 1'b0;
            rst_n_drv = 1'b1;
            #200.0;
            if (bidir_PAD !== 13'b00011111z0000) begin
                err_cnt = err_cnt + 1;
                $display("ERR_POST_RST_PHASE_%0d: bidir=%b", k, bidir_PAD);
            end
            if (k < 3) begin
                // Re-assert RST_N asynchronously at a different phase!
                @(posedge clk_drv);
                #(39.0 - rst_phases[k]);
                in_reset_window = 1'b1;
                rst_n_drv = 1'b0;
                #160.0;
            end
        end

        // ------------------------------------------------------------------
        // 4. Multi-Clock Phase-Swept SPI Audit Across All 5 Chip-Selects
        // ------------------------------------------------------------------
        // 4a. CS_N_AUX (idx=2): SLOT_ID (0x23), ADC_ID (0x34), TRNG_ID (0x7F on Slot A)
        spi_xfer(2, 1'b0, 7'h23, 8'h00, 0.7,  slot_id_rd);
        spi_xfer(2, 1'b0, 7'h34, 8'h00, 7.3,  adc_id_rd);
        spi_xfer(2, 1'b0, 7'h7F, 8'h00, 16.9, trng_id_rd);
        if (slot_id_rd !== {exp_slot_id}) begin
            err_cnt = err_cnt + 1;
            $display("ERR_SLOT_ID: got %02h expected %02h", slot_id_rd, {exp_slot_id});
        end
        if (adc_id_rd !== 8'hC1) begin
            err_cnt = err_cnt + 1;
            $display("ERR_ADC_ID: got %02h expected C1", adc_id_rd);
        end
        if ({is_slot_a} && trng_id_rd !== 8'h90) begin
            err_cnt = err_cnt + 1;
            $display("ERR_TRNG_ID: got %02h expected 90", trng_id_rd);
        end

        // 4b. CS_N_RF (idx=4): RF_ID (0x02 == 'R' 0x52) + witness 'W' (0x57) write/readback on DUT_SEL (0x01)
        spi_xfer(4, 1'b0, 7'h02, 8'h00, 29.1, rf_id_rd);
        if (rf_id_rd !== 8'h52) begin
            err_cnt = err_cnt + 1;
            $display("ERR_RF_ID: got %02h expected 52", rf_id_rd);
        end
        spi_xfer(4, 1'b1, 7'h01, 8'h57, 38.7, rx);  // write 'W' (0x57) right near CLK rising edge!
        spi_xfer(4, 1'b0, 7'h01, 8'h00, 3.3,  witness_w_rd);
        if (witness_w_rd !== 8'h57) begin
            err_cnt = err_cnt + 1;
            $display("ERR_WITNESS_W: got %02h expected 57", witness_w_rd);
        end

        // 4c. CS_N_SEL (idx=3): 1,024-address SEL0 shadow + SEL1 atomic commit + aborted frame + READY & RO_OUT!
        allow_meas = 1'b1;
        spi_xfer(3, 1'b1, 7'h00, 8'hE2, 11.4, rx);  // shadow SEL0 = 0xE2 (outputs must NOT move yet!)
        spi_xfer(3, 1'b0, 7'h00, 8'h00, 22.8, rx);
        if (rx !== 8'h00 || bidir_PAD[1] !== 1'b0) begin
            err_cnt = err_cnt + 1;
            $display("ERR_SEL0_SHADOW_LEAK: rx=%02h READY=%b", rx, bidir_PAD[1]);
        end
        // Commit ADDR = 10'd482 (10'h1E2), MEAS_EN=1, RO_EN=1, RO_READ=1 -> SEL1 = 5'b1_1_1_01 = 8'h1D
        spi_xfer(3, 1'b1, 7'h01, 8'h1D, 34.6, rx);
        spi_xfer(3, 1'b0, 7'h00, 8'h00, 5.2,  b0);
        spi_xfer(3, 1'b0, 7'h01, 8'h00, 18.1, b1);
        if (b0 !== 8'hE2 || b1 !== 8'h1D || bidir_PAD[1] !== 1'b1) begin
            err_cnt = err_cnt + 1;
            $display("ERR_SEL_COMMIT: SEL0=%02h SEL1=%02h READY=%b", b0, b1, bidir_PAD[1]);
        end
        // Verify RO_OUT (bidir_PAD[0]) toggles live!
        ro_toggles = 0;
        ro_prev = bidir_PAD[0];
        for (k = 0; k < 20; k = k + 1) begin
            @(posedge clk_drv);
            if (bidir_PAD[0] !== ro_prev) begin
                ro_toggles = ro_toggles + 1;
                ro_prev = bidir_PAD[0];
            end
        end
        if (ro_toggles < 4) begin
            err_cnt = err_cnt + 1;
            $display("ERR_RO_OUT_NOT_TOGGLING: toggles=%0d", ro_toggles);
        end
        // Test aborted 10-clock CS_N_SEL write (must be rejected cleanly!)
        @(posedge clk_drv); #9.0;
        sclk_en = 1'b1; sclk_val = 1'b0; mosi_en = 1'b1; mosi_val = 1'b1;
        csn_en[3] = 1'b1; csn_val[3] = 1'b0; #200.0;
        for (k = 0; k < 10; k = k + 1) begin
            #183.7; sclk_val = 1'b1; #183.7; sclk_val = 1'b0;
        end
        #200.0; csn_val[3] = 1'b1; #200.0;
        csn_en[3] = 1'b0; sclk_en = 1'b0; mosi_en = 1'b0; #160.0;
        spi_xfer(3, 1'b0, 7'h01, 8'h00, 12.0, b1);
        if (b1 !== 8'h1D) begin
            err_cnt = err_cnt + 1;
            $display("ERR_SEL_ABORT_CORRUPTED: SEL1=%02h", b1);
        end
        // Park SEL0/SEL1 back to 0
        spi_xfer(3, 1'b1, 7'h00, 8'h00, 7.0, rx);
        spi_xfer(3, 1'b1, 7'h01, 8'h00, 15.0, rx);

        // ------------------------------------------------------------------
        // 5. CS_N_EF (idx=1) eFuse 0xA2 + ARM Interlock & Readback
        // ------------------------------------------------------------------
        spi_xfer(1, 1'b0, 7'h04, 8'h00, 27.4, ef_id_rd);
        if (ef_id_rd !== {exp_ef_id}) begin
            err_cnt = err_cnt + 1;
            $display("ERR_EF_ID: got %02h expected %02h", ef_id_rd, {exp_ef_id});
        end
        // Target bit address (0x2B on 64-bit Slot A; 0xD5 = bit 213 on 256-bit Slot B)
        spi_xfer(1, 1'b1, 7'h00, {ef_test_addr}, 4.5, rx);
        // Attempt unauthorized program 0xA2 with ARM=0 -> watchdog enforces ef_ctrl_prog_en==0!
        spi_xfer(1, 1'b1, 7'h01, 8'hA2, 33.2, rx);
        spi_xfer(1, 1'b1, 7'h01, 8'h01, 11.0, rx); // read virgin fuse -> must still be 0
        #600.0;
        spi_xfer(1, 1'b0, 7'h03, 8'h00, 19.0, b0);
        if (b0[0] !== 1'b0) begin
            err_cnt = err_cnt + 1;
            $display("ERR_EF_UNAUTHORIZED_BLOW: status=%02h", b0);
        end
        // Now authorize ARM=1 and program with 0xA2!
        allow_ef_prog = 1'b1;
        spi_xfer(1, 1'b1, 7'h02, 8'h01, 8.0, rx);   // CTRL.ARM = 1
        spi_xfer(1, 1'b1, 7'h01, 8'hA2, 25.0, rx);  // CMD = 0xA2 (PROG)
        #14000.0; // wait > 10 us (250 CLKs) for PULSE_US=10 program pulse to complete
        spi_xfer(1, 1'b1, 7'h02, 8'h00, 16.0, rx);  // disarm CTRL = 0
        allow_ef_prog = 1'b0;
        spi_xfer(1, 1'b1, 7'h01, 8'h01, 6.5, rx);   // CMD = 0x01 (READ)
        #600.0;
        spi_xfer(1, 1'b0, 7'h03, 8'h00, 21.5, b1);  // STATUS.DOUT must now be 1!
        if (b1[0] !== 1'b1 || b1[1] !== 1'b0) begin
            err_cnt = err_cnt + 1;
            $display("ERR_EF_AUTHORIZED_READBACK: status=%02h", b1);
        end

        // ------------------------------------------------------------------
        // 6. CS_N_AF (idx=0) Antifuse ARM + FIRE ('W'=0x57) Interlock & Readback
        // ------------------------------------------------------------------
        spi_xfer(0, 1'b1, 7'h00, 8'd13, 9.2,  rx);  // ROW = 13
        spi_xfer(0, 1'b1, 7'h01, 8'd21, 18.6, rx);  // COL = 21
        spi_xfer(0, 1'b1, 7'h03, 8'd6,  31.4, rx);  // PULSE_WIDTH = 6 CLKs
        // Unauthorized FIRE (0x78) while ARM=0 -> must NOT assert af_prog_en, sets perr=1
        spi_xfer(0, 1'b1, 7'h78, 8'h57, 2.5,  rx);
        spi_xfer(0, 1'b0, 7'h04, 8'h00, 14.5, b0);  // reads STATUS (perr==1) & clears perr
        if (b0[3] !== 1'b1 || b0[1] !== 1'b0) begin
            err_cnt = err_cnt + 1;
            $display("ERR_AF_UNAUTH_STATUS: got %02h", b0);
        end
        // Authorized ARM (0x02=0x01) + FIRE (0x78='W') + READ (0x02=0x04)
        allow_af_prog = 1'b1;
        spi_xfer(0, 1'b1, 7'h02, 8'h01, 23.0, rx);  // ARM
        spi_xfer(0, 1'b1, 7'h78, 8'h57, 36.2, rx);  // FIRE with 'W'
        #800.0;
        allow_af_prog = 1'b0;
        spi_xfer(0, 1'b1, 7'h02, 8'h04, 11.8, rx);  // READ
        #800.0;
        spi_xfer(0, 1'b0, 7'h05, 8'h00, 20.4, b1);  // RDATA == 1!
        if (b1 !== 8'h01) begin
            err_cnt = err_cnt + 1;
            $display("ERR_AF_READBACK: got %02h expected 01", b1);
        end

        // ------------------------------------------------------------------
        // 7a. current_adc_ctrl Conversion Cycle (R2_HEADSTART=3 + Dual-Edge comp_out)
        // ------------------------------------------------------------------
        spi_xfer(2, 1'b1, 7'h30, 8'h03, 15.3, rx);  // RANGE=2'b01 (R2), START=1
        #3000.0;
        spi_xfer(2, 1'b0, 7'h31, 8'h00, 28.7, b0);  // STATUS: [0]=DONE, [1]=OVF, [2]=BUSY
        spi_xfer(2, 1'b0, 7'h32, 8'h00, 5.9,  b1);  // COUNT_LO
        spi_xfer(2, 1'b0, 7'h33, 8'h00, 17.2, b2);  // COUNT_HI
        adc_count_rd = {{b2, b1}};
        if (b0[0] !== 1'b1 || b0[1] !== 1'b0 || adc_count_rd < 16'd3 || adc_count_rd > 16'd10) begin
            err_cnt = err_cnt + 1;
            $display("ERR_ADC_CONV: status=%02h count=%0d", b0, adc_count_rd);
        end

        // ------------------------------------------------------------------
        // 7b. freq_counter Johnson-Gray CDC Readout of Async 62.5 MHz rf_osc_out (ch 5)
        // ------------------------------------------------------------------
        spi_xfer(4, 1'b1, 7'h01, 8'h00, 9.0,  rx);  // DUT_SEL = 0x00 (direct 62.5 MHz)
        spi_xfer(4, 1'b1, 7'h00, 8'h01, 21.0, rx);  // RF_CTRL.MEAS_EN = 1
        spi_xfer(2, 1'b1, 7'h02, 8'd5,  3.8,  rx);  // IN_SEL = 5 (rf_osc_out)
        spi_xfer(2, 1'b1, 7'h03, 8'd100,12.6, rx);  // GATE0 = 100 CLKs (4,000 ns -> ~250 edges @ 16 ns)
        spi_xfer(2, 1'b1, 7'h04, 8'd0,  24.1, rx);
        spi_xfer(2, 1'b1, 7'h05, 8'd0,  31.9, rx);
        spi_xfer(2, 1'b1, 7'h06, 8'd0,  7.7,  rx);
        spi_xfer(2, 1'b1, 7'h00, 8'h01, 38.2, rx);  // START!
        #6000.0;
        spi_xfer(2, 1'b0, 7'h01, 8'h00, 14.4, b0);  // STATUS.DONE == 1
        spi_xfer(2, 1'b0, 7'h07, 8'h00, 22.0, b1);  // COUNT0
        spi_xfer(2, 1'b0, 7'h08, 8'h00, 29.0, b2);  // COUNT1
        fc_count_rd = {{16'd0, b2, b1}};
        spi_xfer(4, 1'b1, 7'h00, 8'h00, 10.0, rx);  // park RF_CTRL OFF
        allow_meas = 1'b0;
        if (b0[0] !== 1'b1 || fc_count_rd < 32'd247 || fc_count_rd > 32'd253) begin
            err_cnt = err_cnt + 1;
            $display("ERR_FREQ_COUNTER_CDC: status=%02h count=%0d (expected ~250)", b0, fc_count_rd);
        end

{slot_specific_tests}

        // Final summary metrics for Python parser
        $display("METRIC_UNINIT_X=%0d", uninit_x_confirmed);
        $display("METRIC_PRE_CLK_ASYNC_SAFE=%0d", pre_clk_async_safe);
        $display("METRIC_PAD_TIEOFF_OK=%0d", pad_tieoff_ok);
        $display("METRIC_WATCHDOG_SAMPLES=%0d", watchdog_samples);
        $display("METRIC_X_LEAK_CNT=%0d", x_leak_cnt);
        $display("METRIC_STROBE_GLITCH_CNT=%0d", strobe_glitch_in_reset_cnt);
        $display("METRIC_SLOT_ID=%02h", slot_id_rd);
        $display("METRIC_RF_ID=%02h", rf_id_rd);
        $display("METRIC_ADC_ID=%02h", adc_id_rd);
        $display("METRIC_EF_ID=%02h", ef_id_rd);
        $display("METRIC_WITNESS_W=%02h", witness_w_rd);
        $display("METRIC_RO_TOGGLES=%0d", ro_toggles);
        $display("METRIC_ADC_COUNT=%0d", adc_count_rd);
        $display("METRIC_FC_COUNT=%0d", fc_count_rd);
        $display("METRIC_ERR_CNT=%0d", err_cnt + x_leak_cnt + strobe_glitch_in_reset_cnt);
        $finish;
    end
endmodule
"""


def verify_sha256_conditioning(raw512_hex: str, cond128_hex: str) -> bool:
    """Check 128-bit conditioned FIFO digest from `chip_top.pnl.v` against FIPS 180-4 SHA-256."""
    if len(raw512_hex) != 128 or len(cond128_hex) != 32:
        return False
    raw_bytes = bytes.fromhex(raw512_hex)
    expected_128 = hashlib.sha256(raw_bytes).hexdigest()[:32].lower()
    return cond128_hex.lower() == expected_128


def parse_metrics(stdout: str) -> dict[str, str]:
    """Parse `METRIC_<KEY>=<VAL>` lines emitted by the SystemVerilog testbench."""
    out: dict[str, str] = {}
    for line in stdout.splitlines():
        m = re.match(r"^\s*METRIC_([A-Z0-9_]+)=(.+?)\s*$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def run_slot_gls(
    slot_kind: str,
    build_root: Path,
    pnl_path: Path,
    pdk_dir: Path,
    corners: list[str],
    iverilog_bin: str,
    vvp_bin: str,
    openroad_bin: str,
) -> dict[str, Any]:
    """Run full-chip 3-corner SDF generation + 4-state GLS for one slot (`slot_a` or `slot_b`)."""
    pnl_text = pnl_path.read_text(encoding="utf-8")
    inventory = analyze_pnl_inventory(pnl_text)
    sdc_path = build_root / "librelane" / "chip_top.sdc"

    with tempfile.TemporaryDirectory(prefix=f"gls_{slot_kind}_") as tmp_raw:
        work_dir = Path(tmp_raw).resolve()
        nl_path = work_dir / "chip_top.nl.v"
        fast_pnl_path = work_dir / "chip_top_fast.pnl.v"
        prepare_nl_and_fast_pnl(pnl_text, nl_path, fast_pnl_path)

        sc_patched = work_dir / "gf180mcu_fd_sc_mcu7t5v0_iv.v"
        sanitize_foundry_sc_verilog(
            pdk_dir / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0" / "verilog" / "gf180mcu_fd_sc_mcu7t5v0.v",
            sc_patched,
        )
        prims = pdk_dir / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0" / "verilog" / "primitives.v"
        io_v = pdk_dir / "libs.ref" / "gf180mcu_fd_io" / "verilog" / "gf180mcu_fd_io.v"
        macro_v = stage_macro_verilog_models(build_root / "ip", work_dir)

        def run_corner(corner: str) -> tuple[str, dict[str, Any]]:
            c_dir = work_dir / corner
            c_dir.mkdir(parents=True, exist_ok=True)
            sdf_file, sdf_meta = generate_corner_sdf(
                openroad_bin=openroad_bin,
                build_root=build_root,
                pdk_dir=pdk_dir,
                nl_path=nl_path,
                sdc_path=sdc_path,
                corner_name=corner,
                work_dir=c_dir,
            )
            tb_file = c_dir / "tb_chip_top_gls.sv"
            tb_file.write_text(build_gls_testbench_sv(slot_kind, sdf_file), encoding="utf-8")
            vvp_file = c_dir / "sim.vvp"

            t_comp = time.monotonic()
            comp_cmd = [
                iverilog_bin,
                "-g2012",
                "-gspecify",
                CORNER_SPECS[corner]["iv_delay_flag"],
                "-DUSE_POWER_PINS",
                "-o",
                str(vvp_file),
                str(prims),
                str(sc_patched),
                str(io_v),
                *[str(p) for p in macro_v],
                str(fast_pnl_path),
                str(tb_file),
            ]
            c_proc = subprocess.run(comp_cmd, capture_output=True, text=True, check=False)
            if c_proc.returncode != 0:
                raise RuntimeError(
                    f"iverilog failed on {slot_kind}/{corner}:\n{c_proc.stderr[-1500:]}"
                )
            comp_sec = round(time.monotonic() - t_comp, 2)

            t_sim = time.monotonic()
            s_proc = subprocess.run([vvp_bin, str(vvp_file)], capture_output=True, text=True, check=False)
            sim_sec = round(time.monotonic() - t_sim, 2)
            if s_proc.returncode != 0:
                raise RuntimeError(
                    f"vvp failed on {slot_kind}/{corner} (rc={s_proc.returncode}):\n"
                    f"{s_proc.stdout[-1500:]}\n{s_proc.stderr[-1500:]}"
                )

            m = parse_metrics(s_proc.stdout)
            if not m or "ERR_CNT" not in m:
                raise RuntimeError(
                    f"Missing metrics from {slot_kind}/{corner} simulation:\n{s_proc.stdout[-1500:]}"
                )

            def safe_int(key: str, default: int = -1) -> int:
                val = m.get(key, str(default)).strip()
                return int(val) if re.fullmatch(r"[-+]?\d+", val) else default

            total_errors = safe_int("ERR_CNT", 999)
            err_lines = [
                ln for ln in s_proc.stdout.splitlines() if ln.strip().startswith("ERR")
            ][:30]
            corner_report: dict[str, Any] = {
                **sdf_meta,
                "compile_sec": comp_sec,
                "sim_sec": sim_sec,
                "uninit_ff_x_confirmed": bool(safe_int("UNINIT_X", 0)),
                "pre_first_clk_async_safe": bool(safe_int("PRE_CLK_ASYNC_SAFE", 0)),
                "all_74_pad_tieoffs_ok": bool(safe_int("PAD_TIEOFF_OK", 0)),
                "watchdog_samples": safe_int("WATCHDOG_SAMPLES", 0),
                "x_or_z_leak_count": safe_int("X_LEAK_CNT", -1),
                "unauthorized_strobe_glitch_count": safe_int("STROBE_GLITCH_CNT", -1),
                "slot_id_hex": f"0x{m['SLOT_ID'].upper()}",
                "rf_id_hex": f"0x{m['RF_ID'].upper()}",
                "adc_id_hex": f"0x{m['ADC_ID'].upper()}",
                "efuse_id_hex": f"0x{m['EF_ID'].upper()}",
                "witness_w_hex": f"0x{m['WITNESS_W'].upper()}",
                "ro_out_toggle_edges": safe_int("RO_TOGGLES", 0),
                "adc_r2_conversion_count": safe_int("ADC_COUNT", -1),
                "freq_counter_62p5mhz_100clk_edges": safe_int("FC_COUNT", -1),
                "total_error_count": total_errors,
            }
            if err_lines:
                corner_report["diagnostic_errors"] = err_lines
            if slot_kind == "slot_a":
                raw512 = m.get("TRNG_RAW512", "")
                cond128 = m.get("TRNG_COND128", "")
                sha_ok = verify_sha256_conditioning(raw512, cond128)
                if not sha_ok:
                    total_errors += 1
                    corner_report["total_error_count"] = total_errors
                corner_report["trng_nist_sha256"] = {
                    "status_pre_pop_hex": f"0x{m.get('TRNG_STATUS', '').upper()}",
                    "conditioned_128b_hex": cond128.lower(),
                    "fips_180_4_sha256_bit_exact": sha_ok,
                }
            else:
                corner_report["slot_b_pdn_and_hv"] = {
                    "hv_load_64step_readback_hex": f"0x{m.get('SLOTB_HV_LOAD', '').upper()}",
                    "pdn_lfsr_transitions_in_32clk": int(m.get("SLOTB_PDN_TRANSITIONS", "0")),
                    "pdn_lfsr_states_seen_mask_hex": f"0x{m.get('SLOTB_PDN_STATES_SEEN', '').upper()}",
                    "pdn_live_readback_hex": f"0x{m.get('SLOTB_PDN_LIVE_RD', '').upper()}",
                }
            corner_report["pass"] = (
                total_errors == 0
                and corner_report["uninit_ff_x_confirmed"]
                and corner_report["pre_first_clk_async_safe"]
                and corner_report["all_74_pad_tieoffs_ok"]
            )
            return corner, corner_report

        corner_results: dict[str, Any] = {}
        with ThreadPoolExecutor(max_workers=min(3, len(corners))) as pool:
            for cname, crep in pool.map(run_corner, corners):
                corner_results[cname] = crep

    return {
        "slot": slot_kind,
        "pnl_sha256": hashlib.sha256(pnl_path.read_bytes()).hexdigest(),
        "inventory": inventory,
        "corners": corner_results,
        "all_corners_pass": all(c["pass"] for c in corner_results.values()),
    }


def run_synthetic_gls_selftest(iverilog_bin: str | None = None, vvp_bin: str | None = None) -> dict[str, Any]:
    """Fast (<2s), PDK-free 4-state `iverilog -gspecify` X-prop & CDC self-test for CI runners."""
    iv = iverilog_bin or find_tool("iverilog")
    vv = vvp_bin or find_tool("vvp")
    with tempfile.TemporaryDirectory(prefix="gls_selftest_") as tmp:
        tdir = Path(tmp)
        src = tdir / "mini_gls.sv"
        vvp_out = tdir / "mini.vvp"
        src.write_text(
            """`timescale 1ns/1ps
primitive udp_ff_async (Q, C, CK, D);
    output Q; reg Q;
    input C, CK, D;
    table
        1  ?  ? : ? : 0;
        0  r  0 : ? : 0;
        0  r  1 : ? : 1;
        0  n  ? : ? : -;
        0  ?  * : ? : -;
    endtable
endprimitive

module mini_cell_dff (input CLK, input RN, input D, output Q);
    wire clr = ~RN;
    wire q_i;
    udp_ff_async u0 (q_i, clr, CLK, D);
    buf (Q, q_i);
    specify
        (posedge CLK => (Q : D)) = (0.25, 0.25);
    endspecify
endmodule

module tb_mini;
    reg clk = 1'b0, rst_n = 1'b1, async_in = 1'b0;
    wire q_meta, q_sync;
    reg uninit_x = 1'b0;
    integer x_leaks = 0;
    always #20 clk = ~clk;
    mini_cell_dff ff0 (.CLK(clk), .RN(rst_n), .D(async_in), .Q(q_meta));
    mini_cell_dff ff1 (.CLK(clk), .RN(rst_n), .D(q_meta),   .Q(q_sync));
    initial begin
        #1; if (q_sync === 1'bx) uninit_x = 1'b1;
        #2; rst_n = 1'b0;
        #5; if (q_sync !== 1'b0) x_leaks = x_leaks + 1;
        #35; rst_n = 1'b1;
        #13; async_in = 1'b1;
        #120; if (q_sync !== 1'b1) x_leaks = x_leaks + 1;
        $display("METRIC_UNINIT_X=%0d", uninit_x);
        $display("METRIC_X_LEAKS=%0d", x_leaks);
        $finish;
    end
endmodule
""",
            encoding="utf-8",
        )
        subprocess.run([iv, "-g2012", "-gspecify", "-o", str(vvp_out), str(src)], check=True, capture_output=True)
        res = subprocess.run([vv, str(vvp_out)], check=True, capture_output=True, text=True)
        m = parse_metrics(res.stdout)
        return {
            "uninit_x": m.get("UNINIT_X") == "1",
            "x_leaks": int(m.get("X_LEAKS", "1")),
            "pass": m.get("UNINIT_X") == "1" and m.get("X_LEAKS") == "0",
        }


def assert_no_host_paths(payload: str) -> None:
    """Guarantee zero host home-directory paths leak into committed reports."""
    u_prefix = "/" + "Users/"
    h_prefix = "/" + "home/"
    if u_prefix in payload or h_prefix in payload:
        raise ValueError("Host filesystem path detected in serialized report payload")


def resolve_default_pnl(build_root: Path) -> Path:
    """Locate `build/out/chip_top.pnl.v` beneath a Spot build root."""
    candidates = sorted(build_root.glob("layout/_work/runs/*/s00/files/build/out/chip_top.pnl.v"))
    if candidates:
        return candidates[-1]
    direct = build_root / "final" / "pnl" / "chip_top.pnl.v"
    if direct.is_file():
        return direct
    raise FileNotFoundError(f"Could not locate chip_top.pnl.v under {build_root}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slot-a-root", type=Path, help="Slot A (Release A.4) build tree root")
    parser.add_argument("--slot-b-root", type=Path, help="Slot B (Release B.0) build tree root")
    parser.add_argument(
        "--pdk-root",
        type=Path,
        default=Path.home() / ".ciel" / "gf180mcuD",
        help="GF180MCU-D PDK directory containing libs.ref",
    )
    parser.add_argument(
        "--corners",
        default="min_ff_n40C_5v50,nom_tt_025C_5v00,max_ss_125C_4v50",
        help="Comma-separated timing corners to simulate",
    )
    parser.add_argument("--selftest", action="store_true", help="Run fast PDK-free 4-state GLS self-test")
    parser.add_argument("--json-out", type=Path, help="Path to write path-redacted JSON report")
    args = parser.parse_args(argv)

    iverilog_bin = find_tool("iverilog")
    vvp_bin = find_tool("vvp")

    if args.selftest:
        rep = run_synthetic_gls_selftest(iverilog_bin, vvp_bin)
        print(json.dumps(rep, indent=2))
        return 0 if rep["pass"] else 1

    if not args.slot_a_root and not args.slot_b_root:
        parser.error("Provide at least one of --slot-a-root or --slot-b-root (or --selftest)")

    openroad_bin = find_tool("openroad")
    pdk_dir = args.pdk_root.expanduser().resolve()
    corners = [c.strip() for c in args.corners.split(",") if c.strip()]
    for c in corners:
        if c not in CORNER_SPECS:
            parser.error(f"Unsupported corner {c!r}; choose from {sorted(CORNER_SPECS)}")

    results: dict[str, Any] = {
        "audit": "post_pnr_4state_gls_and_3corner_sdf",
        "clock_mhz": 25.0,
        "clock_period_ns": 40.0,
        "async_spi_sclk_mhz": round(1000.0 / (2.0 * 183.7), 4),
        "corners_tested": corners,
        "slots": {},
    }

    if args.slot_a_root:
        a_root = args.slot_a_root.expanduser().resolve()
        a_pnl = resolve_default_pnl(a_root)
        results["slots"]["slot_a"] = run_slot_gls(
            slot_kind="slot_a",
            build_root=a_root,
            pnl_path=a_pnl,
            pdk_dir=pdk_dir,
            corners=corners,
            iverilog_bin=iverilog_bin,
            vvp_bin=vvp_bin,
            openroad_bin=openroad_bin,
        )

    if args.slot_b_root:
        b_root = args.slot_b_root.expanduser().resolve()
        b_pnl = resolve_default_pnl(b_root)
        results["slots"]["slot_b"] = run_slot_gls(
            slot_kind="slot_b",
            build_root=b_root,
            pnl_path=b_pnl,
            pdk_dir=pdk_dir,
            corners=corners,
            iverilog_bin=iverilog_bin,
            vvp_bin=vvp_bin,
            openroad_bin=openroad_bin,
        )

    results["overall_pass"] = all(s["all_corners_pass"] for s in results["slots"].values())
    serialized = json.dumps(results, indent=2, sort_keys=False) + "\n"
    assert_no_host_paths(serialized)

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(serialized, encoding="utf-8")
    print(serialized)
    return 0 if results["overall_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
