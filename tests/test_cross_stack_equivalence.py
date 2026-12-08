# SPDX-License-Identifier: Apache-2.0
"""End-to-end 7-layer cross-stack equivalence & post-PnR formal audit suite.

Cross-checks physical bond-pad openings (`chip_top.gds` layer `37/0`), gate-level
powered netlists (`chip_top.pnl.v`), `src/chip_top.sv`, `docs/board/pinmap.csv`,
`71 - n` `70DP`/`70DS` mezzanine connector mirroring, `board/fab/board.d356`
IPC-D-356A copper netlist, Teensy controller `firmware/src/generated/board_pins.h`,
and `host/src/wsboard` Python SPI frame encoding across both Slot A (`Release A.4`)
and Slot B (`Release B.0`).
"""

from __future__ import annotations

import csv
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "formal"))
sys.path.insert(0, str(REPO_ROOT / "host" / "src"))

import verify_spine  # noqa: E402
from wsboard.blocks import SelectRegisterBlock, Selection  # noqa: E402
from wsboard.protocol import decode_frame, encode_frame  # noqa: E402

EXPECTED_SHARED_GND_BOND_PADS: tuple[int, ...] = (
    9,
    19,
    27,
    34,
    36,
    46,
    57,
    63,
    71,
    73,
)
EXPECTED_J1_EXTRA_GND_PINS: tuple[int, ...] = (10, 18, 26, 46, 53, 61)

PG_PINS: frozenset[str] = frozenset({"VDD", "VSS", "VNW", "VPW", "DVDD", "DVSS"})

MACRO_DIGITAL_OUT_PINS: dict[str, frozenset[str]] = {
    "antifuse_macro": frozenset({"miso", "miso_oe", "busy"}),
    "charge_pump_5v_compact_macro": frozenset({"pgood"}),
    "charge_pump_load_macro": frozenset(),
    "cryo_char_block": frozenset({"RO_OUT", "READY"}),
    "yield_mismatch_char_block": frozenset({"RO_OUT", "READY"}),
    "current_adc_macro": frozenset({"comp_out", "comp_outb"}),
    "efuse_otp_array": frozenset({"sense_out"}),
    "efuse_otp_ctrl": frozenset(
        {"prog_strobe", "row_sel", "col_sel", "sense_en", "dout", "busy"}
    ),
    "rf_char_block": frozenset({"ro6v0_out", "ro3v3_out", "rf_osc_out"}),
    "trng_entropy_macro": frozenset({"raw_bit", "ring1_osc_o", "ring2_osc_o"}),
}

MACRO_ANALOG_OR_OPEN_PROBE_PINS: dict[str, frozenset[str]] = {
    "antifuse_macro": frozenset(
        {
            "VPP",
            "VDDH_I",
            "VDDH_II",
            "VDDH_III",
            "VCLAMP",
            "IREF",
            "LEG_VDD",
            "VDDL",
            "VSS_ANALOG",
            "PLG_I",
            "BLG_I_MON",
            "PLG_II",
            "BLG_II",
            "PLG_III",
            "BLG_III",
        }
    ),
    "charge_pump_5v_compact_macro": frozenset({"vout"}),
    "charge_pump_load_macro": frozenset({"vout"}),
    "cryo_char_block": frozenset(
        {"S1", "F1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD"}
    ),
    "yield_mismatch_char_block": frozenset(
        {"S1", "F1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD"}
    ),
    "current_adc_macro": frozenset({"i_in", "vbias"}),
    "efuse_otp_array": frozenset({"VPROG"}),
    "efuse_otp_ctrl": frozenset(),
    "rf_char_block": frozenset(
        {
            "F1",
            "S1",
            "S2",
            "F2",
            "F3",
            "S3",
            "S4",
            "F4",
            "GUARD",
            "GUARD_SENSE",
            "ms_m2_fp",
            "ms_m2_sp",
            "ms_m2_fn",
            "ms_m2_sn",
            "ms_m3_fp",
            "ms_m3_sp",
            "ms_m3_fn",
            "ms_m3_sn",
            "ms_m4_fp",
            "ms_m4_sp",
            "ms_m4_fn",
            "ms_m4_sn",
            "ms_m5_fp",
            "ms_m5_sp",
            "ms_m5_fn",
            "ms_m5_sn",
            "mc_m2_af",
            "mc_m2_as",
            "mc_m2_bs",
            "mc_m2_bf",
            "mc_m3_af",
            "mc_m3_as",
            "mc_m3_bs",
            "mc_m3_bf",
            "mc_m4_af",
            "mc_m4_as",
            "mc_m4_bs",
            "mc_m4_bf",
            "mc_m5_af",
            "mc_m5_as",
            "mc_m5_bs",
            "mc_m5_bf",
            "mim10_top",
            "mim25_top",
            "def_mim_bot",
            "def_mim_top",
            "def_go3_top",
            "def_go6_top",
            "v_bias_s",
            "v_cbcm_dut",
            "v_cbcm_ref",
            "r_ppoly_a",
            "r_ppoly_b",
            "r_1k_a",
            "r_1k_b",
            "t3v_gm_d",
            "t3v_gm_g",
            "t6v_gm_d",
            "t6v_gm_g",
            "v_sub_bias",
            "sub_det_out",
            "v_ctrl",
            "gm_rep_d",
            "gm_rep_g",
        }
    ),
    "trng_entropy_macro": frozenset(),
}


def load_pinmap_rows() -> list[dict[str, str]]:
    pinmap_path = REPO_ROOT / "docs" / "board" / "pinmap.csv"
    with pinmap_path.open(encoding="utf-8") as fp:
        clean_lines = [line for line in fp if not line.startswith("#")]
    return list(csv.DictReader(clean_lines))


def load_d356_j1_nets() -> dict[int, str]:
    d356_path = REPO_ROOT / "board" / "fab" / "board.d356"
    alias_map: dict[str, str] = {}
    j1_nets: dict[int, str] = {}
    with d356_path.open(encoding="utf-8") as fp:
        for line in fp:
            if line.startswith("P  NNAME"):
                parts = line[8:].strip().split(None, 1)
                if len(parts) == 2:
                    alias_map[parts[0]] = parts[1]
            elif line.startswith(("317", "327")):
                raw_net = line[3:17].strip()
                net_name = alias_map.get(raw_net, raw_net)
                ref_des = line[20:26].strip()
                pin_str = line[26:32].strip()
                if ref_des == "J1" and pin_str.startswith("-"):
                    j1_nets[int(pin_str[1:])] = net_name
    return j1_nets


def load_firmware_board_pins() -> list[tuple[str, str, int, int]]:
    hdr_text = (REPO_ROOT / "firmware" / "src" / "generated" / "board_pins.h").read_text(
        encoding="utf-8"
    )
    names = re.findall(
        r'"([A-Z0-9_]+)"',
        re.search(r"WS_SIG_NAMES\[\]\s*=\s*\{([^}]+)\}", hdr_text, re.S).group(1),
    )
    kinds = re.findall(
        r"SigKind::([A-Za-z0-9_]+)",
        re.search(r"WS_SIG_KINDS\[\]\s*=\s*\{([^}]+)\}", hdr_text, re.S).group(1),
    )
    teensy_pins = [
        int(x)
        for x in re.findall(
            r"-?\d+",
            re.search(r"WS_PINS\[\]\s*=\s*\{([^}]+)\}", hdr_text, re.S).group(1),
        )
    ]
    mezz_pins = [
        int(x)
        for x in re.findall(
            r"-?\d+",
            re.search(r"WS_MEZZ_PINS\[\]\s*=\s*\{([^}]+)\}", hdr_text, re.S).group(1),
        )
    ]
    if not (len(names) == len(kinds) == len(teensy_pins) == len(mezz_pins)):
        raise AssertionError("Mismatched array lengths in board_pins.h")
    return list(zip(names, kinds, teensy_pins, mezz_pins))


BARE_HV_NETS: frozenset[str] = frozenset(
    {
        "VDDH_I",
        "VDDH_II",
        "VDDH_III",
        "VPROG",
        "PUMP_OUT",
        "BLG_I_MON",
        "BLG_II",
        "BLG_III",
    }
)


def expected_pad_cell_for_row(
    row: dict[str, str], *, has_vpp_dw2ps: bool = True
) -> str:
    t_inst = row["template_instance"]
    v_cls = row["voltage_class"]
    net = row["net"]
    if t_inst == "clk_pad":
        return "gf180mcu_fd_io__in_s"
    if t_inst == "rst_n_pad" or t_inst.startswith("inputs["):
        return "gf180mcu_fd_io__in_c"
    if t_inst.startswith(("dvdd_pads[", "vdd_pads[")):
        return "gf180mcu_fd_io__dvdd"
    if t_inst.startswith(("dvss_pads[", "vss_pads[")):
        return "gf180mcu_fd_io__dvss"
    if net == "VPP" and has_vpp_dw2ps:
        return "gf180mcu_ws_ip__vpp_hv_pad_dw2ps"
    if net in BARE_HV_NETS or v_cls == "high_voltage":
        return "gf180mcu_ws_ip__bare_hv_pad"
    if v_cls in ("analog", "low_current_sense"):
        return "gf180mcu_fd_io__asig_5p0"
    return "gf180mcu_fd_io__bi_24t"


def discover_pnr_out_dirs() -> dict[str, Path]:
    """Locate optional post-PnR `build/out` directories for Slot A (A.4) and Slot B (B.0)."""
    candidates: dict[str, list[Path]] = {"A4": [], "B0": []}
    if os.environ.get("WS3_A4_OUT_DIR"):
        candidates["A4"].append(Path(os.environ["WS3_A4_OUT_DIR"]))
    if os.environ.get("WS3_B0_OUT_DIR"):
        candidates["B0"].append(Path(os.environ["WS3_B0_OUT_DIR"]))

    # Standard in-repo run-directory discovery (prefer latest -r4+ over -r3)
    for rev in ("r5", "r4", "r3"):
        candidates["A4"].append(
            REPO_ROOT
            / "layout"
            / "_work"
            / "runs"
            / f"ws3-build-a4-{rev}"
            / "s00"
            / "files"
            / "build"
            / "out"
        )
        candidates["B0"].append(
            REPO_ROOT
            / "layout"
            / "_work"
            / "runs"
            / f"ws3-build-b0-{rev}"
            / "s00"
            / "files"
            / "build"
            / "out"
        )

    found: dict[str, Path] = {}
    for slot_key, paths in candidates.items():
        for p in paths:
            if (p / "chip_top.gds").is_file() and (p / "chip_top.pnl.v").is_file():
                found[slot_key] = p
                break
    return found


def discover_slot_b_yield_spice() -> tuple[Path | None, bool]:
    """Locate `yield_mismatch_char_block.spice` via `WS3_B0_YIELD_SPICE` or `ip/`."""
    if os.environ.get("WS3_B0_YIELD_SPICE"):
        p = Path(os.environ["WS3_B0_YIELD_SPICE"])
        if p.is_file():
            return p, os.environ.get("WS3_REQUIRE_B0_R4_FIX") == "1"
    in_repo = (
        REPO_ROOT
        / "ip"
        / "yield_mismatch_char_block"
        / "spice"
        / "yield_mismatch_char_block.spice"
    )
    if in_repo.is_file():
        return in_repo, True
    return None, False


def evaluate_yield_ctrl_div_spice(
    spice_path: Path,
) -> tuple[list[int], int]:
    """Extract `.subckt yield_mismatch_char_block__ctrl_div` gates and audit all 1,024 codes."""
    in_sub = False
    gates: list[tuple[str, list[str], str]] = []
    for raw_line in spice_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith(".subckt yield_mismatch_char_block__ctrl_div"):
            in_sub = True
            continue
        if in_sub and line.startswith(".ends"):
            break
        if not in_sub or not line.startswith("X"):
            continue
        toks = line.split()
        cell = toks[-1]
        if "__sc_" not in cell:
            continue
        fam = cell.split("__sc_", 1)[1].rsplit("_", 1)[0]
        if fam.startswith(("dff", "fill", "tie", "antenna", "endcap")):
            continue
        # Strip instance name + trailing 4 power/well pins `VDD VDD VSS VSS <cell>`
        sig_pins = toks[1:-5]
        if not sig_pins:
            continue
        gates.append((fam, sig_pins[:-1], sig_pins[-1]))

    kelv_groups = (1, 2, 3, 4, 5, 6, 7, 8, 10, 31)
    mismatches: list[int] = []
    multi_hot_violations = 0

    for code in range(1024):
        env: dict[str, int] = {"VDD": 1, "VSS": 0, "kelv_en_q": 1, "kelv_en_raw": 1, "rst_b": 1, "RO_EN": 0, "RO_READ": 0}
        for bit in range(10):
            v = (code >> bit) & 1
            env[f"aq_{bit}"] = v
            env[f"ADDR[{bit}]"] = v

        # Fixed-point / topological evaluation across the acyclic combinational DAG
        pending = list(gates)
        progressed = True
        while pending and progressed:
            progressed = False
            nxt: list[tuple[str, list[str], str]] = []
            for fam, ins, out in pending:
                if all(i in env for i in ins):
                    vals = [env[i] for i in ins]
                    if fam in ("inv", "clkinv"):
                        env[out] = 1 - vals[0]
                    elif fam in ("buf", "clkbuf"):
                        env[out] = vals[0]
                    elif fam == "and2":
                        env[out] = vals[0] & vals[1]
                    elif fam == "or2":
                        env[out] = vals[0] | vals[1]
                    elif fam == "nand2":
                        env[out] = 1 - (vals[0] & vals[1])
                    elif fam == "nor2":
                        env[out] = 1 - (vals[0] | vals[1])
                    elif fam == "xor2":
                        env[out] = vals[0] ^ vals[1]
                    elif fam == "xnor2":
                        env[out] = 1 - (vals[0] ^ vals[1])
                    else:
                        raise AssertionError(f"Unhandled SPICE gate family: {fam}")
                    progressed = True
                else:
                    nxt.append((fam, ins, out))
            pending = nxt

        valid_gate = bool(env["valid_kelv"])
        valid_behav = (
            (16 <= code <= 143)
            or (160 <= code <= 163)
            or (code in (510, 511))
        )
        if valid_gate != valid_behav:
            mismatches.append(code)

        # Count simultaneously active physical Kelvin switch selects across all 134 switches
        active_switches = 0
        if valid_gate:
            for g in kelv_groups:
                gs = env.get(f"grp_sel_{g}", 0)
                if gs:
                    idxs = (
                        range(16)
                        if 1 <= g <= 8
                        else (range(4) if g == 10 else (14, 15))
                    )
                    for idx in idxs:
                        active_switches += gs & env[f"idx_sel_{idx}"]
        if active_switches > 1:
            multi_hot_violations += 1

    return mismatches, multi_hot_violations


def extract_gds_layer_37_0_bondpads(
    gds_path: Path,
) -> tuple[list[tuple[int, int, tuple[int, int, int, int], str]], int]:
    """Parse binary GDSII `chip_top` layer `37/0` and walk all `60 x 60 um` pads CCW."""
    data = gds_path.read_bytes()
    n = len(data)
    i = 0
    cells: dict[str, dict[str, list]] = {}
    cur_cell = ""
    cur_layer: int | None = None
    cur_dt: int | None = None
    cur_xy: list[tuple[int, int]] | None = None
    sname: str | None = None
    in_elem: str | None = None
    strans = 0
    angle = 0.0

    while i < n:
        rec_len, rec_type = struct.unpack_from(">HH", data, i)
        rtype = rec_type >> 8
        rec = data[i + 4 : i + rec_len]
        i += rec_len
        if rtype == 0x06:
            cur_cell = rec.rstrip(b"\x00").decode("ascii")
            cells[cur_cell] = {"polys": [], "srefs": []}
        elif rtype == 0x08:
            in_elem = "poly"
            cur_layer = cur_dt = None
            cur_xy = None
        elif rtype == 0x0A:
            in_elem = "sref"
            sname = None
            strans = 0
            angle = 0.0
            cur_xy = None
        elif rtype == 0x0B:
            in_elem = "aref"
        elif rtype == 0x0D:
            cur_layer = struct.unpack_from(">h", rec, 0)[0]
        elif rtype == 0x0E:
            cur_dt = struct.unpack_from(">h", rec, 0)[0]
        elif rtype == 0x12:
            sname = rec.rstrip(b"\x00").decode("ascii")
        elif rtype == 0x1A:
            strans = struct.unpack_from(">H", rec, 0)[0]
        elif rtype == 0x1C:
            b0 = rec[0]
            sign = -1.0 if (b0 & 0x80) else 1.0
            exp = (b0 & 0x7F) - 64
            mant = int.from_bytes(rec[1:8], "big") / float(1 << 56)
            angle = 0.0 if mant == 0 else sign * mant * (16.0**exp)
        elif rtype == 0x10:
            cur_xy = [
                struct.unpack_from(">ii", rec, j) for j in range(0, len(rec), 8)
            ]
        elif rtype == 0x11:
            if in_elem == "poly" and cur_layer == 37 and cur_dt == 0 and cur_xy:
                xs = [p[0] for p in cur_xy]
                ys = [p[1] for p in cur_xy]
                cells[cur_cell]["polys"].append((min(xs), min(ys), max(xs), max(ys)))
            elif in_elem == "sref" and sname and cur_xy:
                cells[cur_cell]["srefs"].append((sname, strans, round(angle), cur_xy[0]))
            in_elem = None

    def xform(
        x: int, y: int, st: int, ang: int, ox: int, oy: int
    ) -> tuple[int, int]:
        if st & 0x8000:
            y = -y
        a = ang % 360
        if a == 90:
            x, y = -y, x
        elif a == 180:
            x, y = -x, -y
        elif a == 270:
            x, y = y, -x
        return x + ox, y + oy

    def collect(
        cname: str, root_owner: str | None = None
    ) -> list[tuple[tuple[int, int, int, int], str]]:
        out = [(b, root_owner or cname) for b in cells[cname]["polys"]]
        for sn, st, ang, (ox, oy) in cells[cname]["srefs"]:
            if sn in cells:
                owner = sn if root_owner is None else root_owner
                for (x0, y0, x1, y1), ow in collect(sn, owner):
                    p0 = xform(x0, y0, st, ang, ox, oy)
                    p1 = xform(x1, y1, st, ang, ox, oy)
                    out.append(
                        (
                            (
                                min(p0[0], p1[0]),
                                min(p0[1], p1[1]),
                                max(p0[0], p1[0]),
                                max(p0[1], p1[1]),
                            ),
                            ow,
                        )
                    )
        return out

    all_shapes = collect("chip_top")
    pad_shapes = [
        (b, ow)
        for b, ow in all_shapes
        if (b[2] - b[0]) == 60000 and (b[3] - b[1]) == 60000
    ]

    south: list[tuple[int, int, tuple[int, int, int, int], str]] = []
    east: list[tuple[int, int, tuple[int, int, int, int], str]] = []
    north: list[tuple[int, int, tuple[int, int, int, int], str]] = []
    west: list[tuple[int, int, tuple[int, int, int, int], str]] = []
    for b, ow in pad_shapes:
        cx = (b[0] + b[2]) // 2
        cy = (b[1] + b[3]) // 2
        if cy < 200000:
            south.append((cx, cy, b, ow))
        elif cx > 3700000:
            east.append((cx, cy, b, ow))
        elif cy > 4900000:
            north.append((cx, cy, b, ow))
        elif cx < 200000:
            west.append((cx, cy, b, ow))
        else:
            raise AssertionError(f"Unexpected interior 37/0 opening in GDS: {b}")

    south.sort(key=lambda t: t[0])
    east.sort(key=lambda t: t[1])
    north.sort(key=lambda t: -t[0])
    west.sort(key=lambda t: -t[1])
    return south + east + north + west, len(all_shapes)


def is_sc_output_pin(cell: str, pin: str) -> bool:
    if pin in ("Z", "ZN", "Q", "QN", "CO"):
        return True
    if pin == "S" and ("__addf_" in cell or "__addh_" in cell):
        return True
    return False


def split_net_expr(expr: str) -> list[str]:
    expr = expr.strip()
    if not expr:
        return []
    if expr.startswith("{") and expr.endswith("}"):
        return [p.strip() for p in expr[1:-1].split(",") if p.strip()]
    return [expr]


def gen_sc_functional_sv(cell: str) -> str:
    short = cell.replace("gf180mcu_fd_sc_mcu7t5v0__", "")
    if short == "tieh":
        return f"module {cell} (output wire Z); assign Z = 1'b1; endmodule"
    if short == "tiel":
        return f"module {cell} (output wire ZN); assign ZN = 1'b0; endmodule"
    fam = short.rsplit("_", 1)[0]
    table = {
        "buf": ("input wire I, output wire Z", "assign Z = I;"),
        "clkbuf": ("input wire I, output wire Z", "assign Z = I;"),
        "inv": ("input wire I, output wire ZN", "assign ZN = ~I;"),
        "clkinv": ("input wire I, output wire ZN", "assign ZN = ~I;"),
        "and2": ("input wire A1, A2, output wire Z", "assign Z = A1 & A2;"),
        "and3": ("input wire A1, A2, A3, output wire Z", "assign Z = A1 & A2 & A3;"),
        "and4": (
            "input wire A1, A2, A3, A4, output wire Z",
            "assign Z = A1 & A2 & A3 & A4;",
        ),
        "nand2": ("input wire A1, A2, output wire ZN", "assign ZN = ~(A1 & A2);"),
        "nand3": (
            "input wire A1, A2, A3, output wire ZN",
            "assign ZN = ~(A1 & A2 & A3);",
        ),
        "nand4": (
            "input wire A1, A2, A3, A4, output wire ZN",
            "assign ZN = ~(A1 & A2 & A3 & A4);",
        ),
        "or2": ("input wire A1, A2, output wire Z", "assign Z = A1 | A2;"),
        "or3": ("input wire A1, A2, A3, output wire Z", "assign Z = A1 | A2 | A3;"),
        "or4": (
            "input wire A1, A2, A3, A4, output wire Z",
            "assign Z = A1 | A2 | A3 | A4;",
        ),
        "nor2": ("input wire A1, A2, output wire ZN", "assign ZN = ~(A1 | A2);"),
        "nor3": (
            "input wire A1, A2, A3, output wire ZN",
            "assign ZN = ~(A1 | A2 | A3);",
        ),
        "nor4": (
            "input wire A1, A2, A3, A4, output wire ZN",
            "assign ZN = ~(A1 | A2 | A3 | A4);",
        ),
        "xor2": ("input wire A1, A2, output wire Z", "assign Z = A1 ^ A2;"),
        "xor3": ("input wire A1, A2, A3, output wire Z", "assign Z = A1 ^ A2 ^ A3;"),
        "xnor2": ("input wire A1, A2, output wire ZN", "assign ZN = ~(A1 ^ A2);"),
        "xnor3": (
            "input wire A1, A2, A3, output wire ZN",
            "assign ZN = ~(A1 ^ A2 ^ A3);",
        ),
        "mux2": ("input wire I0, I1, S, output wire Z", "assign Z = S ? I1 : I0;"),
        "mux4": (
            "input wire I0, I1, I2, I3, S0, S1, output wire Z",
            "assign Z = S1 ? (S0 ? I3 : I2) : (S0 ? I1 : I0);",
        ),
        "aoi21": (
            "input wire A1, A2, B, output wire ZN",
            "assign ZN = ~((A1 & A2) | B);",
        ),
        "aoi211": (
            "input wire A1, A2, B, C, output wire ZN",
            "assign ZN = ~((A1 & A2) | B | C);",
        ),
        "aoi22": (
            "input wire A1, A2, B1, B2, output wire ZN",
            "assign ZN = ~((A1 & A2) | (B1 & B2));",
        ),
        "aoi221": (
            "input wire A1, A2, B1, B2, C, output wire ZN",
            "assign ZN = ~((A1 & A2) | (B1 & B2) | C);",
        ),
        "aoi222": (
            "input wire A1, A2, B1, B2, C1, C2, output wire ZN",
            "assign ZN = ~((A1 & A2) | (B1 & B2) | (C1 & C2));",
        ),
        "oai21": (
            "input wire A1, A2, B, output wire ZN",
            "assign ZN = ~((A1 | A2) & B);",
        ),
        "oai211": (
            "input wire A1, A2, B, C, output wire ZN",
            "assign ZN = ~((A1 | A2) & B & C);",
        ),
        "oai22": (
            "input wire A1, A2, B1, B2, output wire ZN",
            "assign ZN = ~((A1 | A2) & (B1 | B2));",
        ),
        "oai221": (
            "input wire A1, A2, B1, B2, C, output wire ZN",
            "assign ZN = ~((A1 | A2) & (B1 | B2) & C);",
        ),
        "oai222": (
            "input wire A1, A2, B1, B2, C1, C2, output wire ZN",
            "assign ZN = ~((A1 | A2) & (B1 | B2) & (C1 | C2));",
        ),
        "oai31": (
            "input wire A1, A2, A3, B, output wire ZN",
            "assign ZN = ~((A1 | A2 | A3) & B);",
        ),
        "oai32": (
            "input wire A1, A2, A3, B1, B2, output wire ZN",
            "assign ZN = ~((A1 | A2 | A3) & (B1 | B2));",
        ),
        "oai33": (
            "input wire A1, A2, A3, B1, B2, B3, output wire ZN",
            "assign ZN = ~((A1 | A2 | A3) & (B1 | B2 | B3));",
        ),
        "dffq": ("input wire CLK, D, output reg Q", "always @(posedge CLK) Q <= D;"),
        "dffrnq": (
            "input wire CLK, D, RN, output reg Q",
            "always @(posedge CLK or negedge RN) if (!RN) Q <= 1'b0; else Q <= D;",
        ),
        "dffsnq": (
            "input wire CLK, D, SETN, output reg Q",
            "always @(posedge CLK or negedge SETN) if (!SETN) Q <= 1'b1; else Q <= D;",
        ),
        "dffnrnq": (
            "input wire CLKN, D, RN, output reg Q",
            "always @(negedge CLKN or negedge RN) if (!RN) Q <= 1'b0; else Q <= D;",
        ),
    }
    ports, body = table[fam]
    return f"module {cell} ({ports}); {body} endmodule"


class TestCrossStackRepoLayers(unittest.TestCase):
    """Repo-contained 7-layer pin, PCB copper, firmware, host endianness & MISO checks."""

    def test_pinmap_74_bondpads_and_71_minus_n_mezzanine_mirroring(self) -> None:
        rows = load_pinmap_rows()
        self.assertEqual(len(rows), 74)

        expected_die_pads = (
            [f"south {i}" for i in range(1, 18)]
            + [f"east {i}" for i in range(1, 21)]
            + [f"north {i}" for i in range(17, 0, -1)]
            + [f"west {i}" for i in range(20, 0, -1)]
        )
        self.assertEqual([r["die_pad"] for r in rows], expected_die_pads)
        self.assertEqual([int(r["bond_pad"]) for r in rows], list(range(1, 75)))

        gnd_pads: list[int] = []
        seen_cob_pins: set[int] = set()
        seen_board_pins: set[int] = set()
        for r in rows:
            bp = int(r["bond_pad"])
            if not r["cob_mezzanine_pin"]:
                self.assertEqual(r["board_mezzanine_pin"], "")
                self.assertEqual(r["cob_net"], "GND")
                gnd_pads.append(bp)
            else:
                cob_p = int(r["cob_mezzanine_pin"])
                brd_p = int(r["board_mezzanine_pin"])
                self.assertEqual(
                    brd_p,
                    71 - cob_p,
                    f"70DP/70DS 71-n mirroring violated on bond_pad {bp}",
                )
                self.assertNotIn(cob_p, seen_cob_pins)
                self.assertNotIn(brd_p, seen_board_pins)
                seen_cob_pins.add(cob_p)
                seen_board_pins.add(brd_p)

        self.assertEqual(tuple(gnd_pads), EXPECTED_SHARED_GND_BOND_PADS)
        self.assertEqual(len(seen_board_pins), 64)

    def test_pinmap_matches_chip_top_rtl_board_d356_copper_and_teensy_firmware(
        self,
    ) -> None:
        rows = load_pinmap_rows()
        j1_nets = load_d356_j1_nets()
        self.assertEqual(len(j1_nets), 70)

        chip_top_sv = (REPO_ROOT / "src" / "chip_top.sv").read_text(encoding="utf-8")
        if (
            any(r["net"] == "CS_N_RF" for r in rows)
            and "INST_VPP_HV_PAD_DW2PS" not in chip_top_sv
        ):
            # When main carries the two-slot 64-signal pinmap ahead of A.4/B.0 RTL promotion,
            # cross-check all 74 pad cells against the pinned two-slot padring RTL (formal/rtl_a4/chip_top_a4.sv).
            chip_top_sv = (
                REPO_ROOT / "formal" / "rtl_a4" / "chip_top_a4.sv"
            ).read_text(encoding="utf-8")
        has_vpp_dw2ps = "INST_VPP_HV_PAD_DW2PS" in chip_top_sv
        macro_to_cell = {
            "INST_BIDIR_PAD": "gf180mcu_fd_io__bi_24t",
            "INST_ANALOG_PAD": "gf180mcu_fd_io__asig_5p0",
            "INST_BARE_HV_PAD": "gf180mcu_ws_ip__bare_hv_pad",
            "INST_VPP_HV_PAD_DW2PS": "gf180mcu_ws_ip__vpp_hv_pad_dw2ps",
        }
        rtl_slot_pads: dict[str, str] = {}
        for m in re.finditer(
            r"`(INST_(?:BIDIR_PAD|ANALOG_PAD|BARE_HV_PAD|VPP_HV_PAD_DW2PS))\s*\(\s*\\([^\s,]+)\.pad\s*,\s*\d+\s*\)",
            chip_top_sv,
        ):
            rtl_slot_pads[m.group(2)] = macro_to_cell[m.group(1)]

        routed_board_pins: dict[str, int] = {}
        expected_digital_die_nets: set[str] = set()
        for r in rows:
            exp_cell = expected_pad_cell_for_row(r, has_vpp_dw2ps=has_vpp_dw2ps)
            t_inst = r["template_instance"]
            if t_inst in rtl_slot_pads:
                self.assertEqual(
                    rtl_slot_pads[t_inst],
                    exp_cell,
                    f"chip_top.sv pad cell mismatch on {r['die_pad']} ({t_inst})",
                )
            if r["board_mezzanine_pin"]:
                bmp = int(r["board_mezzanine_pin"])
                self.assertIn(bmp, j1_nets)
                if r["net"]:
                    self.assertEqual(
                        j1_nets[bmp],
                        r["net"],
                        f"IPC-D-356A J1-{bmp} net mismatch for {r['die_pad']}",
                    )
                    if r["net"] not in ("DVDD", "VDD", "DVSS", "VSS"):
                        routed_board_pins[r["net"]] = bmp
                        if r["voltage_class"] == "digital":
                            expected_digital_die_nets.add(r["net"])
                else:
                    self.assertEqual(j1_nets[bmp], f"SPARE_P{bmp}")

        extra_gnd = tuple(
            sorted(
                p
                for p in j1_nets
                if p
                not in {
                    int(r["board_mezzanine_pin"])
                    for r in rows
                    if r["board_mezzanine_pin"]
                }
            )
        )
        self.assertEqual(extra_gnd, EXPECTED_J1_EXTRA_GND_PINS)
        for p in extra_gnd:
            self.assertEqual(j1_nets[p], "GND")

        fw_entries = load_firmware_board_pins()
        seen_teensy_pins: set[int] = set()
        mezz_backed_signals: list[str] = []
        expected_fw_kinds = {
            "CLK": "Out",
            "RST_N": "Out",
            "SPI_SCLK": "Out",
            "SPI_MOSI": "Out",
            "SPI_MISO": "In",
            "CS_N_AF": "Out",
            "CS_N_EF": "Out",
            "CS_N_AUX": "Out",
            "CS_N_SEL": "Out",
            "RO_OUT": "In",
            "READY": "In",
            "CS_N_RF": "Out",
            "BUSY_AF": "In",
        }
        for sig_name, sig_kind, teensy_pin, mezz_pin in fw_entries:
            self.assertNotIn(teensy_pin, seen_teensy_pins)
            seen_teensy_pins.add(teensy_pin)
            if mezz_pin != 0:
                mezz_backed_signals.append(sig_name)
                self.assertEqual(
                    mezz_pin,
                    routed_board_pins[sig_name],
                    f"board_pins.h mezzanine pin mismatch on {sig_name}",
                )
                self.assertEqual(sig_kind, expected_fw_kinds[sig_name])

        self.assertEqual(set(mezz_backed_signals), expected_digital_die_nets)

    def test_wsboard_host_to_sel_reg_rtl_addr_9_0_lsb_msb_endianness(self) -> None:
        class _CaptureBoard:
            def __init__(self) -> None:
                self.tx_frames: list[tuple[str, bytes]] = []
                self.regs: dict[int, int] = {0x00: 0, 0x01: 0}

            def transfer(self, select: str, data: bytes) -> bytes:
                self.tx_frames.append((select, bytes(data)))
                if data[0] & 0x80:
                    self.regs[data[0] & 0x7F] = data[1]
                    return bytes([0x00, 0x00])
                return bytes([0x00, self.regs[data[0] & 0x7F]])

        def shift_16bit_msb_first(frame: bytes) -> tuple[int, int]:
            bits = [(frame[b >> 3] >> (7 - (b & 7))) & 1 for b in range(16)]
            rx_shift = 0
            cmd_q = 0
            rx_byte = 0
            for bit_cnt, mosi in enumerate(bits):
                rx_byte = ((rx_shift & 0x7F) << 1) | mosi
                rx_shift = rx_byte & 0x7F
                if bit_cnt == 7:
                    cmd_q = rx_byte
            return cmd_q, rx_byte

        for addr in range(1024):
            meas_en = bool(addr & 1)
            ro_en = bool(addr & 2)
            ro_read = bool(addr & 4)

            board = _CaptureBoard()
            blk = SelectRegisterBlock(board)  # type: ignore[arg-type]
            blk.commit(addr=addr, meas_en=meas_en, ro_en=ro_en, ro_read=ro_read)
            self.assertEqual(len(board.tx_frames), 2)
            sel_tag0, f0 = board.tx_frames[0]
            sel_tag1, f1 = board.tx_frames[1]
            self.assertEqual(sel_tag0, "SEL")
            self.assertEqual(sel_tag1, "SEL")

            sel0 = addr & 0xFF
            sel1 = (
                ((addr >> 8) & 0x03)
                | (int(meas_en) << 2)
                | (int(ro_en) << 3)
                | (int(ro_read) << 4)
            )
            self.assertEqual(f0, encode_frame(0x00, sel0))
            self.assertEqual(f1, encode_frame(0x01, sel1))
            self.assertEqual(f0, bytes([0x80, sel0]))
            self.assertEqual(f1, bytes([0x81, sel1]))
            self.assertEqual(decode_frame(bytes([0x00, sel0])), sel0)

            readback = blk.selection()
            self.assertEqual(
                readback,
                Selection(addr=addr, meas_en=meas_en, ro_en=ro_en, ro_read=ro_read),
            )

            # Bit-accurate MSB-first shift model of `src/sel_reg.sv`:
            cmd0, byte0 = shift_16bit_msb_first(f0)
            cmd1, byte1 = shift_16bit_msb_first(f1)
            self.assertEqual(cmd0, 0x80)
            self.assertEqual(cmd1, 0x81)
            shadow_sel0 = byte0
            sel_q = ((byte1 & 0x1F) << 8) | shadow_sel0
            addr_o = sel_q & 0x3FF
            self.assertEqual(addr_o, addr)
            for bit_k in range(10):
                self.assertEqual((addr_o >> bit_k) & 1, (addr >> bit_k) & 1)

    def test_chip_top_yosys_z3_spi_miso_contention_tristate_and_cbcm_non_overlap(
        self,
    ) -> None:
        tools = verify_spine.find_tools()
        if not tools["yosys"] or not tools["z3"]:
            self.skipTest("Yosys/Z3 not installed on this runner")
        verdicts, _ = verify_spine.run_smt_suite(
            verify_spine.SUITE_BY_NAME["chip_top_miso"],
            yosys_bin=tools["yosys"],
            z3_bin=tools["z3"],
        )
        for chk, v in verdicts.items():
            self.assertEqual(v, "unsat", f"chip_top_miso check {chk} returned {v}")


class TestCrossStackPostPnrEquivalence(unittest.TestCase):
    """Post-PnR GDSII `37/0` & `chip_top.pnl.v` structural and Yosys+Z3 gate-cone audit."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.pnr_dirs = discover_pnr_out_dirs()
        if not cls.pnr_dirs:
            raise unittest.SkipTest(
                "No post-PnR `chip_top.{gds,pnl.v}` directories found "
                "(set WS3_A4_OUT_DIR / WS3_B0_OUT_DIR to enable)"
            )

    def test_gds_74_bondpad_openings_counterclockwise_match_pinmap_and_pad_cells(
        self,
    ) -> None:
        rows = load_pinmap_rows()
        pinmap_is_populated = any(r["net"] == "CS_N_RF" for r in rows)
        walks: dict[str, list[tuple[int, int, tuple[int, int, int, int], str]]] = {}
        for slot_tag, out_dir in self.pnr_dirs.items():
            with self.subTest(slot=slot_tag):
                walk, total_37_0 = extract_gds_layer_37_0_bondpads(
                    out_dir / "chip_top.gds"
                )
                self.assertEqual(len(walk), 74)
                # 74 bondpads + 8 outer sealring trench shapes = 82 total layer 37/0 polygons
                self.assertEqual(total_37_0, 82)
                # Pad 1 (south 1 = CLK) sits at SW corner (526.0 um, 58.0 um)
                self.assertEqual((walk[0][0], walk[0][1]), (526000, 58000))
                if pinmap_is_populated:
                    for idx, (row, (_, _, _, gds_cell)) in enumerate(
                        zip(rows, walk), 1
                    ):
                        self.assertEqual(int(row["bond_pad"]), idx)
                        self.assertEqual(
                            gds_cell,
                            expected_pad_cell_for_row(row, has_vpp_dw2ps=True),
                            f"{slot_tag} GDS pad cell mismatch at bond_pad {idx} ({row['die_pad']})",
                        )
                else:
                    counts: dict[str, int] = {}
                    for _, _, _, gds_cell in walk:
                        counts[gds_cell] = counts.get(gds_cell, 0) + 1
                    self.assertEqual(
                        counts,
                        {
                            "gf180mcu_fd_io__in_s": 1,
                            "gf180mcu_fd_io__in_c": 13,
                            "gf180mcu_fd_io__bi_24t": 13,
                            "gf180mcu_fd_io__asig_5p0": 20,
                            "gf180mcu_ws_ip__vpp_hv_pad_dw2ps": 1,
                            "gf180mcu_ws_ip__bare_hv_pad": 8,
                            "gf180mcu_fd_io__dvdd": 8,
                            "gf180mcu_fd_io__dvss": 10,
                        },
                    )
                walks[slot_tag] = walk

        if "A4" in walks and "B0" in walks:
            self.assertEqual(
                walks["A4"],
                walks["B0"],
                "Slot A (A.4) and Slot B (B.0) GDS 74-pad coordinates/cells diverged!",
            )

    def test_post_pnr_pnl_zero_03v3_cells_zero_floating_inputs_and_zero_multidrivers(
        self,
    ) -> None:
        rows = load_pinmap_rows()
        for slot_tag, out_dir in self.pnr_dirs.items():
            with self.subTest(slot=slot_tag):
                pnl_text = (out_dir / "chip_top.pnl.v").read_text(encoding="utf-8")
                self.assertEqual(
                    len(re.findall(r"03v3", pnl_text)),
                    0,
                    f"Forbidden 03v3 cell found in 5.0 V core of {slot_tag}",
                )

                drivers: set[str] = {
                    "VDD",
                    "VSS",
                    "1'b0",
                    "1'b1",
                    "clk_PAD",
                    "rst_n_PAD",
                }
                for k in range(20):
                    drivers.update(
                        {
                            f"analog_PAD[{k}]",
                            f"bidir_PAD[{k}]",
                            f"hv_PAD[{k}]",
                            f"input_PAD[{k}]",
                        }
                    )

                insts = re.findall(
                    r"^\s*([A-Za-z_][A-Za-z0-9_$]*)\s+([\\A-Za-z_]\S*|\S+)\s*\(([^;]*?)\);",
                    pnl_text,
                    re.M | re.S,
                )
                driver_map: dict[str, str] = {}
                multi_drivers: list[tuple[str, str, str]] = []
                pad_cells_by_inst: dict[str, str] = {}
                sc_count = 0

                for cell, inst, body in insts:
                    if cell == "module":
                        continue
                    clean_inst = inst.lstrip("\\")
                    if clean_inst == "clk_pad" or clean_inst == "rst_n_pad":
                        pad_cells_by_inst[clean_inst] = cell
                    elif clean_inst.endswith(".pad"):
                        pad_cells_by_inst[clean_inst[:-4]] = cell
                    if cell.startswith("gf180mcu_fd_sc_mcu7t5v0__"):
                        sc_count += 1

                    for pm in re.finditer(r"\.(\w+)\(([^()]*)\)", body):
                        pin, expr = pm.group(1), pm.group(2).strip()
                        if pin in PG_PINS:
                            continue
                        self.assertNotEqual(
                            expr,
                            "",
                            f"Empty port `.{pin}()` on {cell} {inst} in {slot_tag}",
                        )
                        is_out = False
                        if cell.startswith("gf180mcu_fd_sc_mcu7t5v0__"):
                            is_out = is_sc_output_pin(cell, pin)
                        elif cell.startswith(("gf180mcu_fd_io__", "gf180mcu_ws_ip__")):
                            is_out = pin == "Y"
                        elif cell in MACRO_DIGITAL_OUT_PINS:
                            is_out = pin in MACRO_DIGITAL_OUT_PINS[cell]
                        if is_out:
                            for net in split_net_expr(expr):
                                if net in driver_map:
                                    multi_drivers.append(
                                        (net, driver_map[net], f"{cell}:{inst}.{pin}")
                                    )
                                driver_map[net] = f"{cell}:{inst}.{pin}"
                                drivers.add(net)

                self.assertGreater(sc_count, 50000)
                self.assertEqual(
                    multi_drivers,
                    [],
                    f"Multi-driver digital nets in {slot_tag}: {multi_drivers[:5]}",
                )

                # Verify all 74 template pad instances exist with matching pad cell type
                self.assertEqual(len(pad_cells_by_inst), 74)
                if any(r["net"] == "CS_N_RF" for r in rows):
                    for r in rows:
                        self.assertEqual(
                            pad_cells_by_inst.get(r["template_instance"]),
                            expected_pad_cell_for_row(r, has_vpp_dw2ps=True),
                        )

                # Pass 2: verify zero undriven/floating digital input pins
                undriven: list[tuple[str, str, str, str]] = []
                for cell, inst, body in insts:
                    if cell == "module":
                        continue
                    for pm in re.finditer(r"\.(\w+)\(([^()]*)\)", body):
                        pin, expr = pm.group(1), pm.group(2).strip()
                        if pin in PG_PINS:
                            continue
                        is_in = False
                        if cell.startswith("gf180mcu_fd_sc_mcu7t5v0__"):
                            is_in = not is_sc_output_pin(cell, pin)
                        elif cell in (
                            "gf180mcu_fd_io__bi_24t",
                            "gf180mcu_fd_io__in_c",
                            "gf180mcu_fd_io__in_s",
                        ):
                            is_in = pin not in ("Y", "PAD", "ASIG5V")
                        elif cell in MACRO_DIGITAL_OUT_PINS:
                            is_in = (
                                pin not in MACRO_DIGITAL_OUT_PINS[cell]
                                and pin not in MACRO_ANALOG_OR_OPEN_PROBE_PINS[cell]
                            )
                        if is_in:
                            for net in split_net_expr(expr):
                                if net not in drivers:
                                    undriven.append((cell, inst, pin, net))

                self.assertEqual(
                    undriven,
                    [],
                    f"Floating/undriven input pins in {slot_tag}: {undriven[:10]}",
                )

    def test_post_pnr_pnl_yosys_z3_addr_endianness_miso_tristate_and_cbcm_non_overlap(
        self,
    ) -> None:
        tools = verify_spine.find_tools()
        yosys_bin, z3_bin = tools["yosys"], tools["z3"]
        if not yosys_bin or not z3_bin:
            self.skipTest("Yosys/Z3 not installed on this runner")

        cell_header = """
module gf180mcu_fd_io__in_s (input wire PAD, PU, PD, output wire Y); assign Y = PAD; endmodule
module gf180mcu_fd_io__in_c (input wire PAD, PU, PD, output wire Y); assign Y = PAD; endmodule
module gf180mcu_fd_io__bi_24t (input wire A, OE, PAD, CS, SL, IE, PU, PD, output wire Y); assign Y = PAD; endmodule
module antifuse_macro (
    input wire clk, rst_n, sclk, mosi, cs_n,
    output wire miso, miso_oe, busy
);
    reg rs1, rst_s, cs_1, cs_2;
    always @(posedge clk or negedge rst_n) if (!rst_n) {rs1, rst_s} <= 2'b00; else {rs1, rst_s} <= {1'b1, rs1};
    always @(posedge clk or negedge rst_s) if (!rst_s) {cs_1, cs_2} <= 2'b11; else {cs_1, cs_2} <= {cs_n, cs_1};
    assign miso_oe = ~cs_2;
    assign miso = mosi & ~cs_2;
    assign busy = sclk & ~cs_2;
endmodule
"""
        af_keep = {"clk", "rst_n", "sclk", "mosi", "cs_n", "miso", "miso_oe", "busy"}

        for slot_tag, out_dir in self.pnr_dirs.items():
            with self.subTest(slot=slot_tag):
                pnl_text = (out_dir / "chip_top.pnl.v").read_text(encoding="utf-8")
                insts = re.findall(
                    r"^\s*([A-Za-z_][A-Za-z0-9_$]*)\s+([\\A-Za-z_]\S*|\S+)\s*\(([^;]*?)\);",
                    pnl_text,
                    re.M | re.S,
                )
                net_driver: dict[str, int] = {}
                inst_info: dict[int, tuple[str, str, dict[str, str]]] = {}
                miso_pins: dict[str, str] = {}
                rf_phi = ("", "")
                char_addr: list[str] = []
                char_ctrl = ("", "", "")

                for idx, (cell, inst, body) in enumerate(insts):
                    if cell == "module":
                        continue
                    pins = {
                        k: v.strip()
                        for k, v in re.findall(r"\.(\w+)\(([^()]*)\)", body)
                        if k not in PG_PINS
                    }
                    inst_info[idx] = (cell, inst, pins)
                    if inst == "\\bidir[4].pad":
                        miso_pins = pins
                    elif cell == "rf_char_block":
                        rf_phi = (pins["cbcm_phi1"], pins["cbcm_phi2"])
                    elif cell in ("cryo_char_block", "yield_mismatch_char_block"):
                        # Verilog port `.ADDR({bit9, bit8, ..., bit0})` -> LSB index 0..9
                        char_addr = [
                            x.strip() for x in pins["ADDR"].strip("{}").split(",")
                        ][::-1]
                        char_ctrl = (
                            pins["MEAS_EN"],
                            pins["RO_EN"],
                            pins["RO_READ"],
                        )

                    if cell.startswith("gf180mcu_fd_sc_mcu7t5v0__"):
                        for p, e in pins.items():
                            if is_sc_output_pin(cell, p):
                                net_driver[e] = idx
                    elif cell in (
                        "gf180mcu_fd_io__bi_24t",
                        "gf180mcu_fd_io__in_c",
                        "gf180mcu_fd_io__in_s",
                    ):
                        if "Y" in pins:
                            net_driver[pins["Y"]] = idx
                    elif cell == "antifuse_macro":
                        for p in ("miso", "miso_oe", "busy"):
                            if p in pins:
                                net_driver[pins[p]] = idx

                roots = (
                    [
                        miso_pins["OE"],
                        miso_pins["IE"],
                        miso_pins["PU"],
                        miso_pins["PD"],
                        rf_phi[0],
                        rf_phi[1],
                        *char_ctrl,
                    ]
                    + char_addr
                )
                seen: set[str] = set()
                cone: set[int] = set()
                queue = list(roots)
                while queue:
                    net = queue.pop()
                    if net in seen or not net:
                        continue
                    seen.add(net)
                    drv_idx = net_driver.get(net)
                    if drv_idx is not None and drv_idx not in cone:
                        cone.add(drv_idx)
                        cell, _, pins = inst_info[drv_idx]
                        if cell.startswith("gf180mcu_fd_sc_mcu7t5v0__"):
                            for p, e in pins.items():
                                if not is_sc_output_pin(cell, p):
                                    queue.append(e)
                        elif cell.startswith("gf180mcu_fd_io__"):
                            queue.append(pins["PAD"])
                        elif cell == "antifuse_macro":
                            for p in ("clk", "rst_n", "sclk", "mosi", "cs_n"):
                                queue.append(pins[p])

                phi1_d = inst_info[net_driver["\\i_chip_core.cbcm_phi1"]][2]["D"]
                phi2_d = inst_info[net_driver["\\i_chip_core.cbcm_phi2"]][2]["D"]

                used_sc = sorted(
                    {
                        inst_info[i][0]
                        for i in cone
                        if inst_info[i][0].startswith("gf180mcu_fd_sc_mcu7t5v0__")
                    }
                )
                sv_lines = [cell_header, *(gen_sc_functional_sv(c) for c in used_sc)]
                sv_lines.append(
                    "module pnl_cone ("
                    "input wire clk_PAD, rst_n_PAD, input wire [12:0] bidir_PAD, "
                    "output wire miso_oe, miso_ie, miso_pu, miso_pd, "
                    "output wire rf_phi1, rf_phi2, phi1_d, phi2_d, "
                    "output wire [9:0] sel_addr_ff, output wire [9:0] char_addr_pin, "
                    "output wire [2:0] sel_ctrl_ff, output wire [2:0] char_ctrl_pin);"
                )
                all_nets: set[str] = set()
                for i in cone:
                    cell, _, pins = inst_info[i]
                    if cell == "antifuse_macro":
                        pins = {k: v for k, v in pins.items() if k in af_keep}
                    for e in pins.values():
                        if e not in ("clk_PAD", "rst_n_PAD") and not e.startswith(
                            "bidir_PAD["
                        ):
                            all_nets.add(e)
                for net in sorted(all_nets):
                    sv_lines.append(f"  wire {net} ;")
                for i in sorted(cone):
                    cell, inst, pins = inst_info[i]
                    if cell == "antifuse_macro":
                        pins = {k: v for k, v in pins.items() if k in af_keep}
                    pstr = ", ".join(f".{k}({v} )" for k, v in pins.items())
                    sv_lines.append(f"  {cell} {inst} ({pstr});")

                sv_lines.append(f"  assign miso_oe = {miso_pins['OE']} ;")
                sv_lines.append(f"  assign miso_ie = {miso_pins['IE']} ;")
                sv_lines.append(f"  assign miso_pu = {miso_pins['PU']} ;")
                sv_lines.append(f"  assign miso_pd = {miso_pins['PD']} ;")
                sv_lines.append(f"  assign rf_phi1 = {rf_phi[0]} ;")
                sv_lines.append(f"  assign rf_phi2 = {rf_phi[1]} ;")
                sv_lines.append(f"  assign phi1_d  = {phi1_d} ;")
                sv_lines.append(f"  assign phi2_d  = {phi2_d} ;")
                for k in range(10):
                    sv_lines.append(
                        f"  assign sel_addr_ff[{k}]   = \\i_chip_core.i_sel_reg.addr_o[{k}] ;"
                    )
                    sv_lines.append(
                        f"  assign char_addr_pin[{k}] = {char_addr[k]} ;"
                    )
                sv_lines.append(
                    "  assign sel_ctrl_ff[0]   = \\i_chip_core.i_sel_reg.meas_en_o ;"
                )
                sv_lines.append(
                    "  assign sel_ctrl_ff[1]   = \\i_chip_core.i_sel_reg.ro_en_o ;"
                )
                sv_lines.append(
                    "  assign sel_ctrl_ff[2]   = \\i_chip_core.i_sel_reg.ro_read_o ;"
                )
                sv_lines.append(f"  assign char_ctrl_pin[0] = {char_ctrl[0]} ;")
                sv_lines.append(f"  assign char_ctrl_pin[1] = {char_ctrl[1]} ;")
                sv_lines.append(f"  assign char_ctrl_pin[2] = {char_ctrl[2]} ;")
                sv_lines.append("endmodule")

                smt_queries = """
(declare-const s0 |pnl_cone_s|)
(declare-const s1 |pnl_cone_s|)
(declare-const s2 |pnl_cone_s|)
(declare-const s3 |pnl_cone_s|)
(declare-const s4 |pnl_cone_s|)
(assert (|pnl_cone_h| s0)) (assert (|pnl_cone_u| s0))
(assert (|pnl_cone_h| s1)) (assert (|pnl_cone_u| s1))
(assert (|pnl_cone_h| s2)) (assert (|pnl_cone_u| s2))
(assert (|pnl_cone_h| s3)) (assert (|pnl_cone_u| s3))
(assert (|pnl_cone_h| s4)) (assert (|pnl_cone_u| s4))

(push 1)
(assert (not (and
  (= (|pnl_cone_n char_addr_pin| s0) (|pnl_cone_n sel_addr_ff| s0))
  (= (|pnl_cone_n char_ctrl_pin| s0) (|pnl_cone_n sel_ctrl_ff| s0))
)))
(echo "CHECK:pnl_addr_9_0_and_ctrl_exact")
(check-sat)
(pop 1)

(push 1)
(assert (|pnl_cone_t| s0 s1))
(assert (|pnl_cone_t| s1 s2))
(assert (|pnl_cone_t| s2 s3))
(assert (|pnl_cone_t| s3 s4))
(assert (not (|pnl_cone_n clk_PAD| s0)))
(assert (|pnl_cone_n clk_PAD| s1))
(assert (not (|pnl_cone_n clk_PAD| s2)))
(assert (|pnl_cone_n clk_PAD| s3))
(assert (|pnl_cone_n clk_PAD| s4))
(assert (= ((_ extract 9 5) (|pnl_cone_n bidir_PAD| s0)) #b11111))
(assert (= ((_ extract 9 5) (|pnl_cone_n bidir_PAD| s1)) #b11111))
(assert (= ((_ extract 9 5) (|pnl_cone_n bidir_PAD| s2)) #b11111))
(assert (= ((_ extract 9 5) (|pnl_cone_n bidir_PAD| s3)) #b11111))
(assert (= ((_ extract 9 5) (|pnl_cone_n bidir_PAD| s4)) #b11111))
(assert (or
  (|pnl_cone_n miso_pu| s0)
  (|pnl_cone_n miso_pd| s0)
  (not (= (|pnl_cone_n miso_ie| s0) (not (|pnl_cone_n miso_oe| s0))))
  (|pnl_cone_n miso_oe| s4)
))
(echo "CHECK:pnl_miso_iddq_and_tristate")
(check-sat)
(pop 1)

(push 1)
(assert (|pnl_cone_t| s0 s1))
(assert (|pnl_cone_t| s1 s2))
(assert (not (|pnl_cone_n clk_PAD| s0)))
(assert (|pnl_cone_n clk_PAD| s1))
(assert (|pnl_cone_n clk_PAD| s2))
(assert (or
  (and (|pnl_cone_n phi1_d| s0) (|pnl_cone_n phi2_d| s0))
  (and (|pnl_cone_n rf_phi1| s2) (|pnl_cone_n rf_phi2| s2))
))
(echo "CHECK:pnl_cbcm_non_overlap")
(check-sat)
(pop 1)
"""
                with tempfile.TemporaryDirectory(prefix=f"pnl_{slot_tag}_") as td:
                    sv_path = Path(td) / "pnl_cone.sv"
                    smt_path = Path(td) / "pnl_cone.smt2"
                    sv_path.write_text("\n".join(sv_lines), encoding="utf-8")
                    y_res = subprocess.run(
                        [
                            yosys_bin,
                            "-q",
                            "-p",
                            (
                                f"read_verilog -sv {sv_path}; "
                                "hierarchy -top pnl_cone; flatten; "
                                "prep -top pnl_cone -nordff; clk2fflogic; "
                                f"write_smt2 -wires {smt_path}"
                            ),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(
                        y_res.returncode,
                        0,
                        f"Yosys failed on {slot_tag} post-PnR cone:\n{y_res.stderr}",
                    )
                    self.assertEqual(
                        y_res.stderr.strip(),
                        "",
                        f"Unexpected Yosys warning on {slot_tag} post-PnR cone:\n{y_res.stderr}",
                    )
                    with smt_path.open("a", encoding="utf-8") as fp:
                        fp.write(smt_queries)
                    z_res = subprocess.run(
                        [z3_bin, str(smt_path)],
                        capture_output=True,
                        text=True,
                        check=True,
                    )
                    verdicts = verify_spine.parse_z3_checks(z_res.stdout)
                    self.assertEqual(
                        verdicts,
                        {
                            "pnl_addr_9_0_and_ctrl_exact": "unsat",
                            "pnl_miso_iddq_and_tristate": "unsat",
                            "pnl_cbcm_non_overlap": "unsat",
                        },
                    )

    def test_slot_b_yield_mismatch_spice_gate_decoder_1024_audit(self) -> None:
        spice_path, in_repo = discover_slot_b_yield_spice()
        if spice_path is None:
            self.skipTest("Slot B yield_mismatch_char_block.spice not present")

        mismatches, multi_hot_violations = evaluate_yield_ctrl_div_spice(spice_path)
        self.assertEqual(
            multi_hot_violations,
            0,
            "SPICE Kelvin predecoder violated 1,024-address pairwise switch mutual exclusion!",
        )

        b0_out_str = str(self.pnr_dirs.get("B0", ""))
        require_1024_fix = (
            in_repo
            or os.environ.get("WS3_REQUIRE_B0_R4_FIX") == "1"
            or ("ws3-build-b0-r3" not in b0_out_str)
        )
        if require_1024_fix:
            self.assertEqual(
                mismatches,
                [],
                f"Post-fix B.0 SPICE decoder must match behavioral spec 1,024/1,024, got {mismatches}",
            )
        else:
            # Historical `ws3-build-b0-r3` staging snapshot before `B.0-r4` rebuild:
            # allow either already-patched `[]` or the exact Lean-characterized 4-code alias.
            self.assertIn(
                mismatches,
                ([], [254, 255, 510, 511]),
                f"Unexpected SPICE decoder mismatch set on B.0 staging tree: {mismatches}",
            )


if __name__ == "__main__":
    unittest.main()
