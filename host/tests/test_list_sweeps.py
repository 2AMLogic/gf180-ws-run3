# SPDX-License-Identifier: Apache-2.0
"""Tests for Hardware TSP/SCPI LIST sweeps & Zero-Hot-Switching DUT Orchestrator.

Covers:
  * O(1) bulk query count (1 query for 101-point 1D and 1 query for 5x41=205-point
    2D MOSFET sweeps) across BOTH Keithley TSP (`nvbuffer` / `printbuffer`) and
    standard SCPI (`SOUR:LIST:VOLT` / `:FETCh:ARR:...`) dialects
  * Byte-exact per-channel list-setup transcripts shared by the 1D and 2D paths in
    each dialect (unnumbered SCPI commands in 1D, numbered in 2D; the gate channel
    always local sense), including 1D return-channel setup and query-failure cleanup
  * Stale `:INST:NSEL` routing on the SCPI SMU: after a channel-2 sweep, a channel-1
    1D sweep selects channel 1 itself and the single-channel helpers (`set_channel`,
    `measure_channel`, `cold_probe`) and `park_all` address channel 1 by explicit
    number, including cleanup on query failure
  * Zero-hot-switching break-before-make ordering (`CS_N_SEL` never switches while
    any guarded SMU is active) and `try ... finally:` `0 V / OUTPUT_OFF` unwind
    on mid-sweep socket exceptions
  * Thin-oxide overvoltage protection (`OxideOverstressError` when a 5.0 V list
    targets a `"03v3"` DUT; allowed up to 5.50 V on `"06v0"`)
  * Back-powering protection (`BackPoweringError` when `DVDD` is cold or drooped
    below `V_sweep - 0.30 V` on `"03v3"` pads)
  * Quiet-substrate digital freeze (`CS_N_AUX` `RO_CTRL`/`CBCM_CTRL` disabled and
    `CLK` stopped at `0 Hz` DC throughout the SMU sweep, then restored after park)
  * Open (`code 510`, baseline + F95 95th-percentile floor) and Short (`code 511`,
    series mux resistance) de-embedding + `resolved = abs(i_corr_a) > f95_a` tagging
  * Slot A (`0xA0` / `0x90`) vs Slot B (`0xB0`) vs `cal_cob` (`0x00`) `CS_N_AUX`
    `0x23` auto-identification in JSON/CSV outputs and `wsboard sweep-list` CLI
  * One firmware monitor wiring shared by the `cal_cob` coupon and silicon paths:
    `attach_firmware_transport` die selection by slot or model table, live adapters
    on both attachment routes, and die identity across reattachment
"""

from __future__ import annotations

import csv
import io
import json
import re
import socket
import threading
from contextlib import redirect_stdout
from pathlib import Path

import pytest
from wsboard import (
    AUX_CBCM_CTRL_ADDR,
    AUX_RO_CTRL_ADDR,
    AUX_SLOT_ID_ADDR,
    COLD_SCREEN_RAILS,
    MUX_CODE_OPEN,
    MUX_CODE_SHORT,
    BackPoweringError,
    Board,
    CalCobCouponDieInterface,
    ColdCobSafetySequencer,
    DutDescriptor,
    DutSweepResult,
    FirmwareSimTransport,
    GuardedDutSweepRunner,
    HotSwitchError,
    Ina228Model,
    MosfetDutModel,
    MuxNotReadyError,
    MuxReadbackError,
    OxideOverstressError,
    ResistorDutModel,
    ScpiListSmuEndpoint,
    ScpiTspBenchAdapter,
    SimulatedCalCobBench,
    SiliconBenchDieInterface,
    SweepPoint1D,
    SweepPoint2D,
    cli,
    default_silicon_dut_models,
)
from wsboard.fixture import COLD_PROBES, FixtureSetupError, SHORT_STEP, set_up_step
from wsboard.sweeps import classify_slot_id


def _run_cli(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main(list(argv))
    return code, out.getvalue()


class _RecordingScpiSupply:
    """In-memory SCPI 3-channel supply mock (Keysight E36312A)."""

    def __init__(self, dvdd_v: float = 3.30, vdd_v: float = 3.30) -> None:
        self.active_ch = 1
        self.volts = {1: dvdd_v, 2: vdd_v, 3: 0.0}
        self.currents = {1: 0.001, 2: 0.0002, 3: 0.0}
        self.enabled = {1: True, 2: True, 3: False}
        self.writes: list[str] = []
        self.queries: list[str] = []

    def write(self, cmd: str) -> None:
        self.writes.append(cmd)
        if cmd.startswith("INST:NSEL"):
            self.active_ch = int(cmd.split()[-1])
        elif cmd.startswith("VOLT "):
            self.volts[self.active_ch] = float(cmd.split()[-1])
        elif cmd.startswith("OUTP "):
            self.enabled[self.active_ch] = cmd.split()[-1].upper() == "ON"

    def query(self, cmd: str) -> str:
        self.queries.append(cmd)
        if cmd == "OUTP?":
            return str(int(self.enabled[self.active_ch]))
        if cmd == "MEAS:VOLT?":
            v = self.volts[self.active_ch] if self.enabled[self.active_ch] else 0.0
            return f"{v:.6f}"
        if cmd == "MEAS:CURR?":
            i = self.currents[self.active_ch] if self.enabled[self.active_ch] else 0.0
            return f"{i:.9e}"
        raise AssertionError(f"unexpected supply query {cmd!r}")


class _RecordingTspSmu:
    """In-memory Keithley 2602B/2636B TSP Lua engine mock tracking bulk query count."""

    def __init__(self, *, fail_on_query: bool = False) -> None:
        self.fail_on_query = fail_on_query
        self.writes: list[str] = []
        self.queries: list[str] = []
        self.nvbuffer: dict[str, list[float]] = {
            "smua.nvbuffer1": [],
            "smua.nvbuffer2": [],
            "smub.nvbuffer1": [],
            "smub.nvbuffer2": [],
        }
        self.output_on: dict[str, bool] = {"smua": False, "smub": False}
        self.levelv: dict[str, float] = {"smua": 0.0, "smub": 0.0}

    def write(self, cmd: str) -> None:
        self.writes.append(cmd)
        for smu in ("smua", "smub"):
            if f"{smu}.nvbuffer1.clear()" in cmd:
                self.nvbuffer[f"{smu}.nvbuffer1"].clear()
            if f"{smu}.nvbuffer2.clear()" in cmd:
                self.nvbuffer[f"{smu}.nvbuffer2"].clear()
            if f"{smu}.source.output = {smu}.OUTPUT_OFF" in cmd:
                self.output_on[smu] = False
            elif f"{smu}.source.output = {smu}.OUTPUT_ON" in cmd:
                self.output_on[smu] = True
            m_lvl = re.search(rf"{smu}\.source\.levelv\s*=\s*([-+0-9.eE]+)", cmd)
            if m_lvl:
                self.levelv[smu] = float(m_lvl.group(1))

        # Parse 2D Lua loop: do local vg_list = {...}; local vd_list = {...}; ...
        m_2d = re.search(
            r"local vg_list = \{([^}]*)\};\s*local vd_list = \{([^}]*)\}.*?"
            r"(smu[ab])\.measure\.iv\(\3\.nvbuffer1,\s*\3\.nvbuffer2\);\s*"
            r"(smu[ab])\.measure\.iv\(\4\.nvbuffer1,\s*\4\.nvbuffer2\)",
            cmd,
        )
        if m_2d:
            vg_vals = [float(x) for x in m_2d.group(1).split(",") if x.strip()]
            vd_vals = [float(x) for x in m_2d.group(2).split(",") if x.strip()]
            sweep_smu, step_smu = m_2d.group(3), m_2d.group(4)
            for vg in vg_vals:
                for vd in vd_vals:
                    id_sim = max(0.0, 1.0e-3 * max(vg - 0.6, 0.0) * vd)
                    ig_sim = 2.0e-15 * vg
                    self.nvbuffer[f"{sweep_smu}.nvbuffer1"].append(id_sim)
                    self.nvbuffer[f"{sweep_smu}.nvbuffer2"].append(vd)
                    self.nvbuffer[f"{step_smu}.nvbuffer1"].append(ig_sim)
                    self.nvbuffer[f"{step_smu}.nvbuffer2"].append(vg)
            self.output_on[sweep_smu] = False
            self.output_on[step_smu] = False
            self.levelv[sweep_smu] = 0.0
            self.levelv[step_smu] = 0.0
            return

        # Parse 1D Lua loop: do local vlist = {...}; ...
        m_1d = re.search(
            r"local vlist = \{([^}]*)\}.*?(smu[ab])\.measure\.iv\(\2\.nvbuffer1,\s*\2\.nvbuffer2\)",
            cmd,
        )
        if m_1d:
            v_vals = [float(x) for x in m_1d.group(1).split(",") if x.strip()]
            smu = m_1d.group(2)
            for v in v_vals:
                self.nvbuffer[f"{smu}.nvbuffer1"].append(v / 1000.0)
                self.nvbuffer[f"{smu}.nvbuffer2"].append(v * 0.96)
            self.output_on[smu] = False
            self.levelv[smu] = 0.0

    def query(self, cmd: str) -> str:
        self.queries.append(cmd)
        state = re.fullmatch(r"print\((smu[ab])\.source\.(output|levelv)\)", cmd)
        if state:
            smu, attr = state.groups()
            return str(int(self.output_on[smu]) if attr == "output" else self.levelv[smu])
        if self.fail_on_query:
            raise OSError("simulated TSP socket timeout during printbuffer")
        measure = re.fullmatch(r"print\((smu[ab])\.measure\.iv\(\)\)", cmd)
        if measure:
            v = self.levelv[measure[1]]
            return f"{v / 100_000:.9e}, {v:.6f}"
        if ".source.compliance)" in cmd:
            return "false"
        m_pb = re.match(r"printbuffer\(1,\s*(\d+),\s*(.+)\)", cmd)
        if m_pb:
            n_pts = int(m_pb.group(1))
            buf_names = [b.strip() for b in m_pb.group(2).split(",")]
            out: list[str] = []
            for idx in range(n_pts):
                for bname in buf_names:
                    out.append(f"{self.nvbuffer[bname][idx]:.9e}")
            return ", ".join(out)
        raise AssertionError(f"unexpected TSP query {cmd!r}")


class _RecordingScpiSmu:
    """In-memory standard SCPI `SOUR:LIST:VOLT` SMU mock (Keysight B2902B / Keithley 2450)."""

    def __init__(self, *, fail_on_query: bool = False) -> None:
        self.fail_on_query = fail_on_query
        self.writes: list[str] = []
        self.queries: list[str] = []
        self.list_volts: dict[int, list[float]] = {1: [], 2: []}
        self.trig_count: dict[int, int] = {1: 0, 2: 0}
        self.output_on: dict[int, bool] = {1: False, 2: False}
        self.levelv: dict[int, float] = {1: 0.0, 2: 0.0}
        self.volt_mode: dict[int, str] = {1: "FIX", 2: "FIX"}
        self.remote_sense: dict[int, bool] = {1: False, 2: False}
        self.compliance_a: dict[int, float] = {1: 0.0, 2: 0.0}
        self.off_mode: dict[int, str] = {1: "NORM", 2: "NORM"}
        self.trip: dict[int, bool] = {1: False, 2: False}
        self.active_ch: int = 1
        self.state_at_query: list[dict] = []

    def write(self, cmd: str) -> None:
        self.writes.append(cmd)
        for sub in [s.strip() for s in cmd.split(";") if s.strip()]:
            if sub.startswith(":INST:NSEL"):
                self.active_ch = int(sub.split()[-1])
            m_mode = re.match(r":SOUR([12]?):VOLT:MODE\s+(FIX|LIST)$", sub)
            if m_mode:
                ch = int(m_mode.group(1)) if m_mode.group(1) else self.active_ch
                self.volt_mode[ch] = m_mode.group(2)
            m_list = re.match(r":SOUR([12]?):LIST:VOLT\s+(.+)$", sub)
            if m_list:
                ch = int(m_list.group(1)) if m_list.group(1) else self.active_ch
                self.list_volts[ch] = [float(x) for x in m_list.group(2).split(",")]
            m_trig = re.match(r":TRIG([12]?):COUN\s+(\d+)$", sub)
            if m_trig:
                ch = int(m_trig.group(1)) if m_trig.group(1) else self.active_ch
                self.trig_count[ch] = int(m_trig.group(2))
            m_out = re.match(r":OUTP([12]?)\s+(ON|OFF)$", sub)
            if m_out:
                ch = int(m_out.group(1)) if m_out.group(1) else self.active_ch
                self.output_on[ch] = m_out.group(2) == "ON"
            m_volt = re.match(r":SOUR([12]?):VOLT\s+([-+0-9.eE]+)$", sub)
            if m_volt:
                ch = int(m_volt.group(1)) if m_volt.group(1) else self.active_ch
                self.levelv[ch] = float(m_volt.group(2))
            m_rem = re.match(r":SENS([12]?):REM\s+(ON|OFF)$", sub)
            if m_rem:
                ch = int(m_rem.group(1)) if m_rem.group(1) else self.active_ch
                self.remote_sense[ch] = m_rem.group(2) == "ON"
            m_prot = re.match(r":SENS([12]?):CURR:PROT\s+([-+0-9.eE]+)$", sub)
            if m_prot:
                ch = int(m_prot.group(1)) if m_prot.group(1) else self.active_ch
                self.compliance_a[ch] = float(m_prot.group(2))
            m_off = re.match(r":OUTP([12]?):OFF:MODE\s+(HIMP|NORM)$", sub)
            if m_off:
                ch = int(m_off.group(1)) if m_off.group(1) else self.active_ch
                self.off_mode[ch] = m_off.group(2)

    def query(self, cmd: str) -> str:
        self.queries.append(cmd)
        self.state_at_query.append(
            {
                "active_ch": self.active_ch,
                "output_on": dict(self.output_on),
                "volt_mode": dict(self.volt_mode),
            }
        )
        output = re.fullmatch(r":OUTP([12])\?", cmd)
        if output:
            return str(int(self.output_on[int(output[1])]))
        level = re.fullmatch(r":SOUR([12]):VOLT\?", cmd)
        if level:
            return str(self.levelv[int(level[1])])
        if self.fail_on_query:
            raise OSError("simulated SCPI socket timeout during :FETCh:ARR")
        if cmd == ":FETCh:ARR:VOLT?; :FETCh:ARR:CURR?":
            vs = self.list_volts[self.active_ch]
            v_csv = ",".join(f"{v * 0.98:.6f}" for v in vs)
            i_csv = ",".join(f"{v / 500.0:.9e}" for v in vs)
            return f"{v_csv};{i_csv}"
        if "(@1)" in cmd and "(@2)" in cmd:
            # 2D compound fetch across sweep channel and step channel
            parts = [p.strip() for p in cmd.split(";")]
            arrays: list[str] = []
            vd_list = self.list_volts[1]
            vg_list = self.list_volts[2]
            for part in parts:
                ch = 1 if "(@1)" in part else 2
                if ":VOLT?" in part:
                    src = vd_list if ch == 1 else vg_list
                    arrays.append(",".join(f"{v:.6f}" for v in src))
                else:
                    if ch == 1:
                        arrays.append(
                            ",".join(
                                f"{max(0.0, 1.2e-3 * max(vg - 0.7, 0.0) * vd):.9e}"
                                for vg, vd in zip(vg_list, vd_list)
                            )
                        )
                    else:
                        arrays.append(",".join(f"{1.0e-15 * vg:.9e}" for vg in vg_list))
            return ";".join(arrays)
        m_meas = re.match(
            r":MEAS:VOLT\? \(@([12])\); :MEAS:CURR\? \(@\1\)(; :SENS([12]?):CURR:PROT:TRIP\?)?$",
            cmd,
        )
        if m_meas:
            ch = int(m_meas.group(1))
            v = self.levelv[ch] if self.output_on[ch] else 0.0
            reply = f"{v:.6f};{v / 500.0:.9e}"
            if m_meas.group(2):
                trip_ch = int(m_meas.group(3)) if m_meas.group(3) else self.active_ch
                reply += f";{int(self.trip[trip_ch])}"
            return reply
        raise AssertionError(f"unexpected SCPI SMU query {cmd!r}")


def _make_powered_silicon_session(
    *,
    slot_id: int = 0xA0,
    enforce_break_before_make: bool = True,
) -> tuple[SimulatedCalCobBench, Board]:
    bench = SimulatedCalCobBench(
        silicon_slot_id=slot_id,
        dut_models=default_silicon_dut_models(),
        enforce_break_before_make=enforce_break_before_make,
    )
    transport = bench.create_silicon_transport(
        slot_id=slot_id,
        dut_models=default_silicon_dut_models(),
    )
    board = Board(transport)
    ColdCobSafetySequencer(bench).safe_power_up(board)
    return bench, board


def test_tsp_list_sweep_o1_single_bulk_query_for_101pt_1d_and_205pt_2d():
    """Verify TSP 101-pt 1D and 5x41=205-pt 2D sweeps issue exactly 1 bulk query each."""
    supply = _RecordingScpiSupply()
    tsp = _RecordingTspSmu()
    adapter = ScpiTspBenchAdapter(supply, tsp, smu_dialect="tsp")

    v_101 = [round(i * 0.01, 4) for i in range(101)]
    samples_1d = adapter.list_sweep_guarded_smu(
        "F2",
        v_101,
        current_limit_a=2.0e-3,
        nplc=0.2,
        settling_delay_s=0.001,
        four_wire_sense=True,
        return_channel="F3",
    )
    assert len(samples_1d) == 101
    assert len(tsp.queries) == 1
    assert tsp.queries[0] == "printbuffer(1, 101, smua.nvbuffer2, smua.nvbuffer1)"
    assert any("SENSE_REMOTE" in w for w in tsp.writes)
    assert any("OUTPUT_HIGH_Z" in w for w in tsp.writes)
    assert tsp.output_on == {"smua": False, "smub": False}
    assert tsp.levelv == {"smua": 0.0, "smub": 0.0}
    assert adapter.active_guarded_smus() == {}
    assert samples_1d[50].forced_v == pytest.approx(0.50)
    assert samples_1d[50].sensed_v == pytest.approx(0.50 * 0.96)
    assert samples_1d[50].current_a == pytest.approx(0.50 / 1000.0)

    # Now run a 5 x 41 = 205-point nested 2D MOSFET sweep: still 1 bulk query!
    tsp.queries.clear()
    tsp.writes.clear()
    vg_5 = [0.0, 0.8, 1.6, 2.4, 3.2]
    vd_41 = [round(i * 0.08, 4) for i in range(41)]
    samples_2d = adapter.list_sweep_2d_guarded_smu(
        "F3",
        vg_5,
        "F1",
        vd_41,
        step_current_limit_a=1.0e-4,
        sweep_current_limit_a=1.0e-2,
        nplc=0.2,
        settling_delay_s=0.0005,
    )
    assert len(samples_2d) == 205
    assert len(tsp.queries) == 1
    assert (
        tsp.queries[0]
        == "printbuffer(1, 205, smua.nvbuffer2, smua.nvbuffer1, smub.nvbuffer2, smub.nvbuffer1)"
    )
    assert tsp.output_on == {"smua": False, "smub": False}
    assert tsp.levelv == {"smua": 0.0, "smub": 0.0}
    assert adapter.active_guarded_smus() == {}
    assert samples_2d[-1].step_forced_v == pytest.approx(3.2)
    assert samples_2d[-1].sweep_forced_v == pytest.approx(3.2)
    assert samples_2d[-1].sweep_current_a > 1.0e-3


def test_scpi_list_sweep_o1_single_bulk_query_for_101pt_1d_and_205pt_2d():
    """Verify SCPI SOUR:LIST:VOLT 101-pt 1D and 5x41=205-pt 2D issue 1 bulk query each."""
    supply = _RecordingScpiSupply()
    scpi_raw = _RecordingScpiSmu()
    adapter = ScpiTspBenchAdapter(
        supply, ScpiListSmuEndpoint(scpi_raw), smu_dialect="scpi"
    )

    v_101 = [round(i * 0.01, 4) for i in range(101)]
    samples_1d = adapter.list_sweep_guarded_smu(
        "F1",
        v_101,
        current_limit_a=2.5e-3,
        nplc=0.5,
        settling_delay_s=0.001,
        four_wire_sense=True,
    )
    assert len(samples_1d) == 101
    assert len(scpi_raw.queries) == 1
    assert scpi_raw.queries[0] == ":FETCh:ARR:VOLT?; :FETCh:ARR:CURR?"
    joined_writes = "\n".join(scpi_raw.writes)
    for token in (
        ":SOUR:FUNC VOLT",
        ":SOUR:VOLT:MODE LIST",
        ":SOUR:LIST:VOLT ",
        ":SENS:CURR:PROT ",
        ":SENS:CURR:NPLC 0.5000",
        ":TRIG:COUN 101",
        ":OUTP ON",
        ":INIT",
        ":SOUR:VOLT 0; :OUTP OFF",
    ):
        assert token in joined_writes
    assert scpi_raw.output_on[1] is False
    assert scpi_raw.levelv[1] == 0.0
    assert samples_1d[100].sensed_v == pytest.approx(0.98)
    assert samples_1d[100].current_a == pytest.approx(1.0 / 500.0)

    # 5 x 41 = 205-point 2D MOSFET sweep in SCPI mode -> 1 bulk query!
    scpi_raw.queries.clear()
    scpi_raw.writes.clear()
    vg_5 = [0.0, 0.8, 1.6, 2.4, 3.2]
    vd_41 = [round(i * 0.08, 4) for i in range(41)]
    samples_2d = adapter.list_sweep_2d_guarded_smu(
        "F3",
        vg_5,
        "F1",
        vd_41,
        step_current_limit_a=1.0e-4,
        sweep_current_limit_a=1.0e-2,
        nplc=0.5,
        settling_delay_s=0.001,
    )
    assert len(samples_2d) == 205
    assert len(scpi_raw.queries) == 1
    assert ":FETCh:ARR:VOLT? (@1)" in scpi_raw.queries[0]
    assert ":FETCh:ARR:CURR? (@1)" in scpi_raw.queries[0]
    assert ":FETCh:ARR:VOLT? (@2)" in scpi_raw.queries[0]
    assert ":FETCh:ARR:CURR? (@2)" in scpi_raw.queries[0]
    assert scpi_raw.output_on == {1: False, 2: False}
    assert scpi_raw.levelv == {1: 0.0, 2: 0.0}
    assert adapter.active_guarded_smus() == {}


def _scpi_list_setup_writes(tag, csv_volts, *, remote, guard, ilim, nplc, delay, count):
    return [
        f":SOUR{tag}:FUNC VOLT",
        f":SOUR{tag}:VOLT:MODE LIST",
        f":SOUR{tag}:LIST:VOLT {csv_volts}",
        f":SENS{tag}:REM {'ON' if remote else 'OFF'}",
        f":OUTP{tag}:OFF:MODE {'HIMP' if guard else 'NORM'}",
        f":SENS{tag}:CURR:PROT {ilim:.6e}",
        f":SENS{tag}:CURR:NPLC {nplc:.4f}",
        f":TRIG{tag}:DEL {delay:.6f}",
        f":TRIG{tag}:COUN {count}",
        f":OUTP{tag} ON",
    ]


def _tsp_list_setup_writes(smu, *, remote, guard, ilim, nplc):
    return [
        f"{smu}.nvbuffer1.clear(); {smu}.nvbuffer1.appendmode = 1",
        f"{smu}.nvbuffer2.clear(); {smu}.nvbuffer2.appendmode = 1",
        f"{smu}.source.func = {smu}.OUTPUT_DCVOLTS",
        f"{smu}.sense = {smu}.{'SENSE_REMOTE' if remote else 'SENSE_LOCAL'}",
        f"{smu}.source.offmode = {smu}.{'OUTPUT_HIGH_Z' if guard else 'OUTPUT_NORMAL'}",
        f"{smu}.source.limiti = {ilim:.6e}",
        f"{smu}.measure.nplc = {nplc:.4f}",
        f"{smu}.source.levelv = 0.000000",
    ]


_SETUP_SENSE_GUARD = pytest.mark.parametrize(
    ("remote", "guard"), [(True, False), (False, True)], ids=["remote-nonguard", "local-guard"]
)
_SETUP_QUERY = pytest.mark.parametrize("fail_on_query", [False, True], ids=["ok", "query-fails"])


@_SETUP_QUERY
@_SETUP_SENSE_GUARD
@pytest.mark.parametrize(
    ("channel", "return_channel", "select", "ret_tag", "state_at_fetch"),
    [
        (
            "F2",
            "F3",
            [":INST:NSEL 1"],
            "2",
            {"active_ch": 1, "output_on": {1: True, 2: True}, "volt_mode": {1: "LIST", 2: "FIX"}},
        ),
        (
            "F3",
            "F1",
            [":INST:NSEL 2"],
            "1",
            {"active_ch": 2, "output_on": {1: True, 2: True}, "volt_mode": {1: "FIX", 2: "LIST"}},
        ),
        (
            "F3",
            "S3",
            [":INST:NSEL 2"],
            None,
            {"active_ch": 2, "output_on": {1: False, 2: True}, "volt_mode": {1: "FIX", 2: "LIST"}},
        ),
        (
            "F3",
            None,
            [":INST:NSEL 2"],
            None,
            {"active_ch": 2, "output_on": {1: False, 2: True}, "volt_mode": {1: "FIX", 2: "LIST"}},
        ),
    ],
    ids=[
        "sweep-smua-return-smub",
        "sweep-smub-return-smua",
        "sweep-smub-return-same-smu",
        "sweep-smub-no-return",
    ],
)
def test_scpi_list_sweep_1d_setup_transcript(
    channel, return_channel, select, ret_tag, state_at_fetch, remote, guard, fail_on_query
):
    """SCPI 1D: the sweep channel is selected explicitly, then configured by the shared block
    with unnumbered commands.

    Unnumbered commands follow ``:INST:NSEL``, so a return channel that is channel 1 must be
    addressed by its explicit number; the fetch-time snapshot shows it on in FIX mode while
    the selected sweep channel runs its LIST (#117).
    """
    scpi_raw = _RecordingScpiSmu(fail_on_query=fail_on_query)
    adapter = ScpiTspBenchAdapter(
        _RecordingScpiSupply(), ScpiListSmuEndpoint(scpi_raw), smu_dialect="scpi", lo_wired_returns={"F3": "S3"})
    volts = [0.0, 0.25, 0.5, 0.75, 1.0]
    sweep = dict(
        current_limit_a=2.5e-3,
        nplc=0.5,
        settling_delay_s=0.001,
        guard_enabled=guard,
        four_wire_sense=remote,
        return_channel=return_channel,
    )
    if fail_on_query:
        with pytest.raises(OSError, match="socket timeout"):
            adapter.list_sweep_guarded_smu(channel, volts, **sweep)
    else:
        samples = adapter.list_sweep_guarded_smu(channel, volts, **sweep)
        assert [s.forced_v for s in samples] == volts
        assert samples[4].sensed_v == pytest.approx(0.98)
        assert samples[4].current_a == pytest.approx(1.0 / 500.0)
        assert samples[4].guard_enabled is guard
        assert samples[4].four_wire_sense is remote

    expected = list(select)
    if ret_tag is not None:
        expected += [
            f":SOUR{ret_tag}:FUNC VOLT",
            f":SOUR{ret_tag}:VOLT:MODE FIX",
            f":SENS{ret_tag}:CURR:PROT 2.500000e-03",
            f":SOUR{ret_tag}:VOLT 0.000000",
            f":OUTP{ret_tag} ON",
        ]
    expected += _scpi_list_setup_writes(
        "",
        "0.000000,0.250000,0.500000,0.750000,1.000000",
        remote=remote,
        guard=guard,
        ilim=2.5e-3,
        nplc=0.5,
        delay=0.001,
        count=5,
    )
    expected += [":INIT", ":SOUR:VOLT:MODE FIX", ":SOUR:VOLT 0; :OUTP OFF"]
    if ret_tag is not None:
        expected.append(f":SOUR{ret_tag}:VOLT 0; :OUTP{ret_tag} OFF")
    assert scpi_raw.writes == expected
    assert scpi_raw.queries == [":FETCh:ARR:VOLT?; :FETCh:ARR:CURR?"]
    assert scpi_raw.state_at_query == [state_at_fetch]
    assert scpi_raw.output_on == {1: False, 2: False}
    assert scpi_raw.levelv == {1: 0.0, 2: 0.0}
    assert scpi_raw.volt_mode == {1: "FIX", 2: "FIX"}
    assert adapter.active_guarded_smus() == {}
    assert adapter._last_forced_v == {channel: 0.0}


@_SETUP_QUERY
@_SETUP_SENSE_GUARD
@pytest.mark.parametrize(
    ("step_channel", "sweep_channel", "step_ch", "sweep_ch"),
    [("F3", "F1", 2, 1), ("F1", "F3", 1, 2)],
    ids=["step-smub-sweep-smua", "step-smua-sweep-smub"],
)
def test_scpi_list_sweep_2d_setup_transcript(
    step_channel, sweep_channel, step_ch, sweep_ch, remote, guard, fail_on_query
):
    """SCPI 2D: the sweep channel is configured first, then the gate channel, both numbered."""
    scpi_raw = _RecordingScpiSmu(fail_on_query=fail_on_query)
    adapter = ScpiTspBenchAdapter(
        _RecordingScpiSupply(), ScpiListSmuEndpoint(scpi_raw), smu_dialect="scpi"
    )
    vg = [0.0, 0.8, 1.6]
    vd = [0.0, 0.3, 0.6, 0.9]
    sweep = dict(
        step_current_limit_a=1.0e-4,
        sweep_current_limit_a=5.0e-3,
        nplc=0.5,
        settling_delay_s=0.001,
        guard_enabled=guard,
        four_wire_sense=remote,
    )
    if fail_on_query:
        with pytest.raises(OSError, match="socket timeout"):
            adapter.list_sweep_2d_guarded_smu(step_channel, vg, sweep_channel, vd, **sweep)
    else:
        samples = adapter.list_sweep_2d_guarded_smu(step_channel, vg, sweep_channel, vd, **sweep)
        assert len(samples) == 12
        assert samples[-1].step_forced_v == pytest.approx(1.6)
        assert samples[-1].sweep_forced_v == pytest.approx(0.9)
        assert samples[-1].guard_enabled is guard
        assert samples[-1].four_wire_sense is remote

    vd_csv = (
        "0.000000,0.300000,0.600000,0.900000,"
        "0.000000,0.300000,0.600000,0.900000,"
        "0.000000,0.300000,0.600000,0.900000"
    )
    vg_csv = (
        "0.000000,0.000000,0.000000,0.000000,"
        "0.800000,0.800000,0.800000,0.800000,"
        "1.600000,1.600000,1.600000,1.600000"
    )
    expected = _scpi_list_setup_writes(
        str(sweep_ch),
        vd_csv,
        remote=remote,
        guard=guard,
        ilim=5.0e-3,
        nplc=0.5,
        delay=0.001,
        count=12,
    )
    expected += _scpi_list_setup_writes(
        str(step_ch),
        vg_csv,
        remote=False,
        guard=guard,
        ilim=1.0e-4,
        nplc=0.5,
        delay=0.001,
        count=12,
    )
    expected.append(f":INIT (@{sweep_ch},{step_ch})")
    expected.append(f":SOUR{sweep_ch}:VOLT:MODE FIX; :SOUR{step_ch}:VOLT:MODE FIX")
    expected.append(
        f":SOUR{sweep_ch}:VOLT 0; :OUTP{sweep_ch} OFF; :SOUR{step_ch}:VOLT 0; :OUTP{step_ch} OFF"
    )
    assert scpi_raw.writes == expected
    assert scpi_raw.queries == [
        f":FETCh:ARR:VOLT? (@{sweep_ch}); :FETCh:ARR:CURR? (@{sweep_ch}); "
        f":FETCh:ARR:VOLT? (@{step_ch}); :FETCh:ARR:CURR? (@{step_ch})"
    ]
    assert scpi_raw.output_on == {1: False, 2: False}
    assert scpi_raw.levelv == {1: 0.0, 2: 0.0}
    assert adapter.active_guarded_smus() == {}
    assert adapter._last_forced_v == {step_channel: 0.0, sweep_channel: 0.0}


def _scpi_adapter_after_channel2_sweep(smu: _RecordingScpiSmu) -> ScpiTspBenchAdapter:
    """SCPI adapter whose last SMU operation was a channel-2 sweep (``:INST:NSEL 2`` in effect)."""
    adapter = ScpiTspBenchAdapter(
        _RecordingScpiSupply(), ScpiListSmuEndpoint(smu), smu_dialect="scpi"
    )
    adapter.list_sweep_guarded_smu(
        "F3", [0.0, 0.25], current_limit_a=2.5e-3, nplc=0.5, settling_delay_s=0.001
    )
    assert smu.active_ch == 2
    smu.writes.clear()
    smu.queries.clear()
    smu.state_at_query.clear()
    return adapter


@pytest.mark.parametrize("fail_on_query", [False, True], ids=["ok", "query-fails"])
def test_scpi_1d_sweep_selects_channel1_after_channel2_sweep(fail_on_query):
    """A channel-1 1D sweep selects channel 1 itself; the channel-2 list is left intact (#119)."""
    smu = _RecordingScpiSmu()
    adapter = _scpi_adapter_after_channel2_sweep(smu)
    smu.fail_on_query = fail_on_query
    volts = [0.0, 0.5, 1.0]
    if fail_on_query:
        with pytest.raises(OSError, match="socket timeout"):
            adapter.list_sweep_guarded_smu(
                "F1", volts, current_limit_a=2.5e-3, nplc=0.5, settling_delay_s=0.001
            )
    else:
        samples = adapter.list_sweep_guarded_smu(
            "F1", volts, current_limit_a=2.5e-3, nplc=0.5, settling_delay_s=0.001
        )
        assert [s.sensed_v for s in samples] == pytest.approx([0.0, 0.49, 0.98])
        assert smu.state_at_query == [
            {"active_ch": 1, "output_on": {1: True, 2: False}, "volt_mode": {1: "LIST", 2: "FIX"}}
        ]
    assert smu.writes[0] == ":INST:NSEL 1"
    assert smu.queries == [":FETCh:ARR:VOLT?; :FETCh:ARR:CURR?"]
    assert smu.active_ch == 1
    assert smu.list_volts == {1: [0.0, 0.5, 1.0], 2: [0.0, 0.25]}
    assert smu.trig_count == {1: 3, 2: 2}
    assert smu.volt_mode == {1: "FIX", 2: "FIX"}
    assert smu.output_on == {1: False, 2: False}
    assert smu.levelv == {1: 0.0, 2: 0.0}
    assert adapter.active_guarded_smus() == {}


@pytest.mark.parametrize("four_wire_sense", [False, True], ids=["local-sense", "remote-sense"])
def test_scpi_set_and_measure_channel1_after_channel2_sweep(four_wire_sense):
    """Channel-1 set, sense configuration, measurement and disable reach channel 1 only (#119)."""
    smu = _RecordingScpiSmu()
    adapter = _scpi_adapter_after_channel2_sweep(smu)
    rem = "ON" if four_wire_sense else "OFF"
    adapter.set_guarded_smu(
        "F1", 1.5, 1.0e-3, True, guard_enabled=False, four_wire_sense=four_wire_sense
    )
    assert smu.writes == [
        ":SOUR1:FUNC VOLT",
        ":SOUR1:VOLT:MODE FIX",
        f":SENS1:REM {rem}",
        ":OUTP1:OFF:MODE NORM",
        ":SENS1:CURR:PROT 1.000000e-03",
        ":SOUR1:VOLT 1.500000",
        ":OUTP1 ON",
    ]
    assert smu.levelv == {1: 1.5, 2: 0.0}
    assert smu.output_on == {1: True, 2: False}
    assert smu.remote_sense == {1: four_wire_sense, 2: False}
    assert smu.compliance_a == {1: 1.0e-3, 2: 2.5e-3}
    assert smu.off_mode == {1: "NORM", 2: "HIMP"}

    smu.writes.clear()
    sample = adapter.measure_guarded_smu("F1", four_wire_sense=four_wire_sense)
    assert (sample.sensed_v, sample.current_a) == pytest.approx((1.5, 1.5 / 500.0))
    assert smu.writes == [f":SENS1:REM {rem}"]
    assert smu.queries == [":MEAS:VOLT? (@1); :MEAS:CURR? (@1)"]
    assert smu.levelv == {1: 1.5, 2: 0.0}
    assert smu.output_on == {1: True, 2: False}
    assert smu.remote_sense == {1: four_wire_sense, 2: False}

    adapter.set_hv_channel("VPP", 0.0, 1.0e-3, False)
    assert smu.writes[-2:] == [":SOUR1:VOLT 0.000000", ":OUTP1 OFF"]
    assert smu.levelv == {1: 0.0, 2: 0.0}
    assert smu.output_on == {1: False, 2: False}
    assert smu.compliance_a == {1: 1.0e-3, 2: 2.5e-3}
    assert smu.list_volts[2] == [0.0, 0.25]
    assert smu.active_ch == 2


@pytest.mark.parametrize("fail_on_query", [False, True], ids=["ok", "query-fails"])
@pytest.mark.parametrize(
    ("tripped_channel", "expect_tripped"),
    [(2, False), (1, True)],
    ids=["channel2-tripped", "channel1-tripped"],
)
def test_scpi_cold_probe_channel1_after_channel2_sweep(
    fail_on_query, tripped_channel, expect_tripped
):
    """A channel-1 cold probe configures, measures, reads its trip flag and parks on channel 1
    (#119)."""
    smu = _RecordingScpiSmu()
    adapter = _scpi_adapter_after_channel2_sweep(smu)
    smu.trip[tripped_channel] = True
    smu.fail_on_query = fail_on_query
    if fail_on_query:
        with pytest.raises(OSError, match="socket timeout"):
            adapter.cold_probe_rail("VPP", 0.02, 1.0e-3)
    else:
        meas_v, meas_i, tripped = adapter.cold_probe_rail("VPP", 0.02, 1.0e-3)
        assert (meas_v, meas_i) == pytest.approx((0.02, 0.02 / 500.0))
        assert tripped is expect_tripped
    assert smu.writes == [
        ":OUTP1 OFF",
        ":SOUR1:FUNC VOLT",
        ":SOUR1:VOLT:MODE FIX",
        ":SENS1:REM OFF",
        ":SENS1:CURR:PROT 1.000000e-03",
        ":SOUR1:VOLT 0.020000",
        ":OUTP1 ON",
        ":SOUR1:VOLT 0; :OUTP1 OFF",
    ]
    assert smu.queries == [":MEAS:VOLT? (@1); :MEAS:CURR? (@1); :SENS1:CURR:PROT:TRIP?"]
    assert smu.remote_sense == {1: False, 2: False}
    assert smu.compliance_a == {1: 1.0e-3, 2: 2.5e-3}
    assert smu.levelv == {1: 0.0, 2: 0.0}
    assert smu.output_on == {1: False, 2: False}
    assert smu.list_volts[2] == [0.0, 0.25]
    assert smu.active_ch == 2


def test_scpi_park_all_reaches_channel1_with_channel2_selected():
    """`park_all` fixes, zeroes and disables both channels while channel 2 is selected (#119)."""
    smu = _RecordingScpiSmu()
    adapter = _scpi_adapter_after_channel2_sweep(smu)
    smu.levelv = {1: 2.0, 2: 3.3}
    smu.output_on = {1: True, 2: True}
    smu.volt_mode[1] = "LIST"
    adapter.park_guarded_smus()
    assert smu.writes == [
        ":SOUR1:VOLT:MODE FIX",
        ":SOUR1:VOLT 0; :OUTP1 OFF",
        ":SOUR2:VOLT:MODE FIX",
        ":SOUR2:VOLT 0; :OUTP2 OFF",
    ]
    assert smu.volt_mode == {1: "FIX", 2: "FIX"}
    assert smu.levelv == {1: 0.0, 2: 0.0}
    assert smu.output_on == {1: False, 2: False}
    assert smu.active_ch == 2


@_SETUP_QUERY
@_SETUP_SENSE_GUARD
@pytest.mark.parametrize(
    ("channel", "return_channel", "smu", "ret_smu"),
    [
        ("F2", "F3", "smua", "smub"),
        ("F3", "F1", "smub", "smua"),
        ("F3", None, "smub", None),
    ],
    ids=["sweep-smua-return-smub", "sweep-smub-return-smua", "sweep-smub-no-return"],
)
def test_tsp_list_sweep_1d_setup_transcript(
    channel, return_channel, smu, ret_smu, remote, guard, fail_on_query
):
    """TSP 1D: the sweep channel is configured by the shared block before the return channel."""
    tsp = _RecordingTspSmu(fail_on_query=fail_on_query)
    adapter = ScpiTspBenchAdapter(_RecordingScpiSupply(), tsp, smu_dialect="tsp")
    volts = [0.0, 0.25, 0.5, 0.75, 1.0]
    sweep = dict(
        current_limit_a=2.5e-3,
        nplc=0.5,
        settling_delay_s=0.001,
        guard_enabled=guard,
        four_wire_sense=remote,
        return_channel=return_channel,
    )
    if fail_on_query:
        with pytest.raises(OSError, match="socket timeout"):
            adapter.list_sweep_guarded_smu(channel, volts, **sweep)
    else:
        samples = adapter.list_sweep_guarded_smu(channel, volts, **sweep)
        assert [s.forced_v for s in samples] == volts
        assert samples[4].sensed_v == pytest.approx(0.96)
        assert samples[4].current_a == pytest.approx(1.0e-3)
        assert samples[4].guard_enabled is guard
        assert samples[4].four_wire_sense is remote

    expected = [f"-- list_sweep_1d {channel} (5 pts)"]
    expected += _tsp_list_setup_writes(smu, remote=remote, guard=guard, ilim=2.5e-3, nplc=0.5)
    if ret_smu is not None:
        expected += [
            f"{ret_smu}.source.func = {ret_smu}.OUTPUT_DCVOLTS",
            f"{ret_smu}.source.limiti = 2.500000e-03",
            f"{ret_smu}.source.levelv = 0.000000",
            f"{ret_smu}.source.output = {ret_smu}.OUTPUT_ON",
        ]
    ret_park = (
        f"; {ret_smu}.source.levelv = 0; {ret_smu}.source.output = {ret_smu}.OUTPUT_OFF"
        if ret_smu is not None
        else ""
    )
    expected.append(
        f"do local vlist = {{0.000000, 0.250000, 0.500000, 0.750000, 1.000000}}; "
        f"{smu}.source.output = {smu}.OUTPUT_ON; "
        f"for i = 1, #vlist do "
        f"{smu}.source.levelv = vlist[i]; "
        f"delay(0.001000); "
        f"{smu}.measure.iv({smu}.nvbuffer1, {smu}.nvbuffer2) "
        f"end; "
        f"{smu}.source.levelv = 0; {smu}.source.output = {smu}.OUTPUT_OFF{ret_park} end"
    )
    expected.append(f"{smu}.source.levelv = 0; {smu}.source.output = {smu}.OUTPUT_OFF")
    if ret_smu is not None:
        expected.append(
            f"{ret_smu}.source.levelv = 0; {ret_smu}.source.output = {ret_smu}.OUTPUT_OFF"
        )
    assert tsp.writes == expected
    assert tsp.queries == [f"printbuffer(1, 5, {smu}.nvbuffer2, {smu}.nvbuffer1)"]
    assert tsp.output_on == {"smua": False, "smub": False}
    assert tsp.levelv == {"smua": 0.0, "smub": 0.0}
    assert adapter.active_guarded_smus() == {}
    assert adapter._last_forced_v == {channel: 0.0}


@_SETUP_QUERY
@_SETUP_SENSE_GUARD
@pytest.mark.parametrize(
    ("step_channel", "sweep_channel", "step_smu", "sweep_smu"),
    [("F3", "F1", "smub", "smua"), ("F1", "F3", "smua", "smub")],
    ids=["step-smub-sweep-smua", "step-smua-sweep-smub"],
)
def test_tsp_list_sweep_2d_setup_transcript(
    step_channel, sweep_channel, step_smu, sweep_smu, remote, guard, fail_on_query
):
    """TSP 2D: the sweep channel is configured first, the gate channel always with local sense."""
    tsp = _RecordingTspSmu(fail_on_query=fail_on_query)
    adapter = ScpiTspBenchAdapter(_RecordingScpiSupply(), tsp, smu_dialect="tsp")
    vg = [0.0, 0.8, 1.6]
    vd = [0.0, 0.3, 0.6, 0.9]
    sweep = dict(
        step_current_limit_a=1.0e-4,
        sweep_current_limit_a=5.0e-3,
        nplc=0.5,
        settling_delay_s=0.001,
        guard_enabled=guard,
        four_wire_sense=remote,
    )
    if fail_on_query:
        with pytest.raises(OSError, match="socket timeout"):
            adapter.list_sweep_2d_guarded_smu(step_channel, vg, sweep_channel, vd, **sweep)
    else:
        samples = adapter.list_sweep_2d_guarded_smu(step_channel, vg, sweep_channel, vd, **sweep)
        assert len(samples) == 12
        assert samples[-1].step_forced_v == pytest.approx(1.6)
        assert samples[-1].sweep_forced_v == pytest.approx(0.9)
        assert samples[-1].guard_enabled is guard
        assert samples[-1].four_wire_sense is remote

    expected = [f"-- list_sweep_2d {step_channel}(3) x {sweep_channel}(4) = 12 pts"]
    expected += _tsp_list_setup_writes(sweep_smu, remote=remote, guard=guard, ilim=5.0e-3, nplc=0.5)
    expected += _tsp_list_setup_writes(step_smu, remote=False, guard=guard, ilim=1.0e-4, nplc=0.5)
    expected.append(
        f"do local vg_list = {{0.000000, 0.800000, 1.600000}}; "
        f"local vd_list = {{0.000000, 0.300000, 0.600000, 0.900000}}; "
        f"{step_smu}.source.output = {step_smu}.OUTPUT_ON; "
        f"{sweep_smu}.source.output = {sweep_smu}.OUTPUT_ON; "
        f"for ig = 1, #vg_list do "
        f"{step_smu}.source.levelv = vg_list[ig]; "
        f"for id = 1, #vd_list do "
        f"{sweep_smu}.source.levelv = vd_list[id]; "
        f"delay(0.001000); "
        f"{sweep_smu}.measure.iv({sweep_smu}.nvbuffer1, {sweep_smu}.nvbuffer2); "
        f"{step_smu}.measure.iv({step_smu}.nvbuffer1, {step_smu}.nvbuffer2) "
        f"end end; "
        f"{sweep_smu}.source.levelv = 0; {step_smu}.source.levelv = 0; "
        f"{sweep_smu}.source.output = {sweep_smu}.OUTPUT_OFF; "
        f"{step_smu}.source.output = {step_smu}.OUTPUT_OFF end"
    )
    expected.append(
        f"{sweep_smu}.source.levelv = 0; {sweep_smu}.source.output = {sweep_smu}.OUTPUT_OFF"
    )
    expected.append(
        f"{step_smu}.source.levelv = 0; {step_smu}.source.output = {step_smu}.OUTPUT_OFF"
    )
    assert tsp.writes == expected
    assert tsp.queries == [
        f"printbuffer(1, 12, {sweep_smu}.nvbuffer2, {sweep_smu}.nvbuffer1, "
        f"{step_smu}.nvbuffer2, {step_smu}.nvbuffer1)"
    ]
    assert tsp.output_on == {"smua": False, "smub": False}
    assert tsp.levelv == {"smua": 0.0, "smub": 0.0}
    assert adapter.active_guarded_smus() == {}
    assert adapter._last_forced_v == {step_channel: 0.0, sweep_channel: 0.0}


def test_break_before_make_prevents_hot_switching_and_unwinds_on_mid_sweep_exception():
    """Verify SMUs are parked 0 V / OFF before CS_N_SEL changes and on mid-sweep error."""
    bench, board = _make_powered_silicon_session(slot_id=0xA0, enforce_break_before_make=True)
    try:
        # 1. Pre-energize F1 and F3 before calling GuardedDutSweepRunner:
        #    runner MUST break-before-make (park to 0 V / OFF) before touching CS_N_SEL!
        bench.set_guarded_smu("F1", 1.80, 1.0e-3, True)
        bench.set_guarded_smu("F3", 1.20, 1.0e-4, True)
        assert len(bench.active_guarded_smus()) == 2

        runner = GuardedDutSweepRunner(board, bench)
        dut = DutDescriptor(name="r1k_dut", mux_addr=1, voltage_domain="03v3", force_channel="F1")
        res = runner.sweep_1d(dut, [0.0, 0.5, 1.0])

        assert len(res.points_1d) == 3
        assert bench.hot_switch_events == []
        assert bench.hot_switch_violations == []
        assert len(bench.mux_transitions) >= 2
        # At EVERY CS_N_SEL transition (both latch to addr=1 and post-sweep park to addr=0),
        # active_smus must be completely empty!
        for trans in bench.mux_transitions:
            assert trans.active_smus == ()
        assert bench.active_guarded_smus() == {}

        # 2. Verify direct unsafe CS_N_SEL commit while SMU is active triggers HotSwitchError!
        bench.set_guarded_smu("F1", 1.50, 1.0e-3, True)
        with pytest.raises(HotSwitchError, match="Hot-switched CS_N_SEL"):
            board.select_register.commit(addr=2, meas_en=True)
        assert len(bench.hot_switch_events) == 1
        bench.park_guarded_smus()

        # 3. Verify mid-sweep TSP & SCPI socket failure unwinds all guarded SMUs to 0 V / OFF
        #    and restores CLK!
        for dialect, failing_smu in (
            ("tsp", _RecordingTspSmu(fail_on_query=True)),
            ("scpi", _RecordingScpiSmu(fail_on_query=True)),
        ):
            supply = _RecordingScpiSupply()
            live_adapter = ScpiTspBenchAdapter(supply, failing_smu, smu_dialect=dialect)
            live_runner = GuardedDutSweepRunner(board, live_adapter)
            assert board.clock().on is True
            with pytest.raises(OSError, match="socket timeout"):
                live_runner.sweep_1d(dut, [0.0, 0.5, 1.0])
            assert live_adapter.active_guarded_smus() == {}
            if dialect == "tsp":
                assert failing_smu.output_on == {"smua": False, "smub": False}
                assert failing_smu.levelv == {"smua": 0.0, "smub": 0.0}
            else:
                assert failing_smu.output_on == {1: False, 2: False}
                assert failing_smu.levelv == {1: 0.0, 2: 0.0}
            # CLK restored to ON even after mid-sweep exception!
            assert board.clock().on is True
    finally:
        board.transport.close()


@pytest.mark.parametrize("phase", ["entry", "cleanup"])
@pytest.mark.parametrize("dialect", ["tsp", "scpi"])
def test_live_smu_refusing_off_blocks_mux_transition(monkeypatch, recording_port, dialect, phase):
    silicon, board = _make_powered_silicon_session(slot_id=0xA0)
    with board.transport:
        recording_port(board.transport)
        smu = _RecordingTspSmu() if dialect == "tsp" else _RecordingScpiSmu()
        adapter = ScpiTspBenchAdapter(_RecordingScpiSupply(), smu, smu_dialect=dialect)
        monkeypatch.setattr(ScpiTspBenchAdapter, "from_addresses", lambda *a, **kw: adapter)
        query = smu.query
        stuck = phase == "entry"
        state_query = "print(smua.source.output)" if dialect == "tsp" else ":OUTP1?"

        def read(cmd):
            nonlocal stuck
            reply = query(cmd)
            if cmd.startswith(("printbuffer", ":FETCh")):
                stuck = True
            return "1" if stuck and cmd == state_query else reply

        monkeypatch.setattr(smu, "query", read)
        silicon.mux_transitions.clear()
        code, out = _run_cli("--port", "recording", "sweep-list", "--supply-addr", "supply",
                             "--smu-addr", "smu", "--smu-dialect", dialect, "--voltages", "0,1")
        assert code == 1 and not out
        assert state_query in smu.queries
        assert [(event.new_addr, event.new_meas_en) for event in silicon.mux_transitions] == (
            [] if phase == "entry" else [(1, True)]
        )


def test_stuck_hot_smu_aborts_with_hot_switch_error_before_cs_n_sel_write():
    """If a faulty bench refuses to disable an SMU, abort with HotSwitchError before mux write."""

    class _StuckHotBench(SimulatedCalCobBench):
        def park_guarded_smus(self) -> None:
            # Simulate a welded relay / unresponsive SMU channel remaining at 2.0 V
            pass

    bench = _StuckHotBench(silicon_slot_id=0xA0, dut_models=default_silicon_dut_models())
    transport = bench.create_silicon_transport(slot_id=0xA0, dut_models=default_silicon_dut_models())
    board = Board(transport)
    try:
        ColdCobSafetySequencer(bench).safe_power_up(board)
        bench.set_guarded_smu("F1", 2.0, 1.0e-3, True)
        transitions_before = len(bench.mux_transitions)

        runner = GuardedDutSweepRunner(board, bench)
        dut = DutDescriptor(name="nmos_03v3", mux_addr=2, voltage_domain="03v3", force_channel="F1")
        with pytest.raises(HotSwitchError, match="refused mux transition"):
            runner.sweep_1d(dut, [0.0, 1.0])

        # CS_N_SEL was NEVER written!
        assert len(bench.mux_transitions) == transitions_before
    finally:
        transport.close()


def test_oxide_overstress_guard_blocks_5v_on_03v3_and_allows_5v_on_06v0():
    """Verify OxideOverstressError aborts 5.0 V on '03v3' before arming SMU, allows 5.0 V on '06v0'."""
    bench, board = _make_powered_silicon_session(slot_id=0xB0)
    try:
        runner = GuardedDutSweepRunner(board, bench)
        thin_ox = DutDescriptor(
            name="nmos_03v3",
            mux_addr=2,
            voltage_domain="03v3",
            force_channel="F1",
            gate_channel="F3",
        )
        transitions_before = len(bench.mux_transitions)
        with pytest.raises(OxideOverstressError, match="exceeds \\|V\\| <= 3.60 V"):
            runner.sweep_1d(thin_ox, [0.0, 1.8, 3.3, 5.0])
        with pytest.raises(OxideOverstressError, match="exceeds \\|V\\| <= 3.60 V"):
            runner.sweep_2d(
                thin_ox,
                step_voltages_v=[0.0, 1.8, 5.0],
                sweep_voltages_v=[0.0, 1.0, 1.8],
            )
        # Aborted BEFORE arming SMU or writing CS_N_SEL!
        assert len(bench.mux_transitions) == transitions_before
        assert bench.active_guarded_smus() == {}

        # Thick-oxide 06v0 DUT permits 5.0 V (<= 5.50 V) and blocks 5.8 V (> 5.50 V)
        thick_ox = DutDescriptor(
            name="nmos_06v0",
            mux_addr=3,
            voltage_domain="06v0",
            force_channel="F1",
            gate_channel="F3",
        )
        ok_res = runner.sweep_2d(
            thick_ox,
            step_voltages_v=[0.0, 2.5, 5.0],
            sweep_voltages_v=[0.0, 2.5, 5.0],
        )
        assert len(ok_res.points_2d) == 9
        with pytest.raises(OxideOverstressError, match="exceeds \\|V\\| <= 5.50 V"):
            runner.sweep_1d(thick_ox, [0.0, 3.3, 5.8])
    finally:
        board.transport.close()


def test_back_powering_guard_rejects_cold_or_drooped_dvdd():
    """Verify BackPoweringError when DVDD is unpowered or drooped below V_sweep - 0.30 V."""
    bench = SimulatedCalCobBench(silicon_slot_id=0xA0, dut_models=default_silicon_dut_models())
    transport = bench.create_silicon_transport(slot_id=0xA0, dut_models=default_silicon_dut_models())
    board = Board(transport)
    try:
        runner = GuardedDutSweepRunner(board, bench)
        dut = DutDescriptor(name="r1k_03v3", mux_addr=1, voltage_domain="03v3", force_channel="F1")

        # 1. Cold DVDD (0.0 V, board power off) -> BackPoweringError
        with pytest.raises(BackPoweringError, match="DVDD=0.000 V"):
            runner.sweep_1d(dut, [0.0, 1.0])
        assert bench.mux_transitions == []
        assert bench.backpower_violations == []

        # 2. Powered but drooped DVDD = 2.80 V (>= 2.70 V minimum, so powered, but 3.30 V > 2.80 + 0.30 V!)
        ColdCobSafetySequencer(bench).safe_power_up(board)
        # Simulate brownout droop on DVDD (both external supply and board LDO drooped via shunt/supply)
        bench.on_board_die_enable(False)
        bench.set_supply_rail("DVDD", 2.80, 0.05, True)
        assert bench.read_supply_rail("DVDD")[0] == pytest.approx(2.80)
        with pytest.raises(BackPoweringError, match="exceeds DVDD \\+ 0.30 V"):
            runner.sweep_1d(dut, [0.0, 1.5, 3.30])
    finally:
        transport.close()


def test_quiet_substrate_freezes_ro_cbcm_and_clk_during_sweep_and_restores_afterward():
    """Verify RO_CTRL/CBCM_CTRL are zeroed and CLK is 0 Hz DC during sweep, then restored."""
    bench, board = _make_powered_silicon_session(slot_id=0xA0)
    try:
        # Enable on-die RO_CTRL (0x30) and CBCM_CTRL (0x10) while 25 MHz CLK is running
        board.aux.write_register(AUX_RO_CTRL_ADDR, 0x05)
        board.aux.write_register(AUX_CBCM_CTRL_ADDR, 0x01)
        assert board.aux.read_register(AUX_RO_CTRL_ADDR) == 0x05
        assert board.aux.read_register(AUX_CBCM_CTRL_ADDR) == 0x01
        assert board.clock().on is True
        assert board.clock().khz == 25000

        bench.sweep_digital_states.clear()
        runner = GuardedDutSweepRunner(board, bench, quiet_digital=True)
        dut = DutDescriptor(
            name="nmos_quiet",
            mux_addr=2,
            voltage_domain="03v3",
            force_channel="F1",
            gate_channel="F2",
        )
        res = runner.sweep_2d(
            dut,
            step_voltages_v=[0.0, 1.0, 2.0],
            sweep_voltages_v=[0.0, 0.5, 1.0, 1.5],
        )

        assert res.quiet_digital is True
        assert res.clock_stopped_during_sweep is True
        assert res.ro_disabled_during_sweep is True
        assert len(bench.sweep_digital_states) == 12
        # Every single analog measurement point occurred at 0 Hz DC with oscillators off!
        for snap in bench.sweep_digital_states:
            assert snap["clock_on"] is False
            assert snap["clock_hz"] == 0
            assert snap["ro_ctrl"] == 0x00
            assert snap["cbcm_ctrl"] == 0x00

        # Immediately after SMU park, CLK and auxiliary oscillator registers are restored!
        assert board.clock().on is True
        assert board.clock().khz == 25000
        assert board.aux.read_register(AUX_RO_CTRL_ADDR) == 0x05
        assert board.aux.read_register(AUX_CBCM_CTRL_ADDR) == 0x01
    finally:
        board.transport.close()


def test_open_510_short_511_deembedding_and_f95_resolution_tagging():
    """Verify code 510 Open + F95 floor and code 511 Short series resistance subtraction."""
    bench, board = _make_powered_silicon_session(slot_id=0xB0)
    try:
        runner = GuardedDutSweepRunner(board, bench)

        # 1. 1D Resistor de-embedding (1000.0 ohm behind 2x22 + 0.15 = 44.15 ohm mux path)
        v_res = [-0.5, -0.25, 0.0, 0.25, 0.5, 1.0]
        open_1d = runner.capture_open_calibration(v_res, channel="F2")
        short_2w = runner.capture_short_calibration(channel="F2", four_wire_sense=False)
        short_4w = runner.capture_short_calibration(channel="F2", four_wire_sense=True)

        assert open_1d.mux_addr == MUX_CODE_OPEN
        assert short_2w.mux_addr == MUX_CODE_SHORT
        assert 5.0e-15 <= open_1d.f95_a <= 30.0e-15
        assert short_2w.r_short_2wire_ohms == pytest.approx(44.15, rel=1e-4)
        assert short_4w.r_short_4wire_ohms == pytest.approx(0.15, rel=1e-4)

        dut_2w = DutDescriptor(
            name="poly_r1k_2w", mux_addr=1, voltage_domain="03v3", force_channel="F2", four_wire_sense=False
        )
        raw_res_2w = runner.sweep_1d(dut_2w, v_res)
        corr_res_2w = runner.sweep_1d(dut_2w, v_res, open_cal=open_1d, short_cal=short_2w)

        # Raw 2-wire @ 1.0 V includes 44.15 ohm series mux error (~1044.15 ohm)
        assert raw_res_2w.points_1d[-1].r_corr_ohms == pytest.approx(1044.15, abs=0.05)
        # De-embedded 2-wire recovers intrinsic 1000.000 ohm!
        assert corr_res_2w.points_1d[-1].r_corr_ohms == pytest.approx(1000.0, abs=1e-3)
        # 0.0 V bias point has |i_corr_a| == 0 <= F95 -> resolved is False!
        zero_pt = corr_res_2w.points_1d[2]
        assert zero_pt.forced_v == 0.0
        assert zero_pt.resolved is False
        assert corr_res_2w.points_1d[-1].resolved is True

        # 4-wire Kelvin + 511 bridge subtraction also recovers 1000.000 ohm!
        dut_4w = DutDescriptor(
            name="poly_r1k_4w",
            mux_addr=1,
            voltage_domain="03v3",
            force_channel="F2",
            return_channel="F3",
            sense_hi_channel="S2",
            sense_lo_channel="S3",
            four_wire_sense=True,
        )
        corr_res_4w = runner.sweep_1d(dut_4w, v_res, open_cal=open_1d, short_cal=short_4w)
        assert corr_res_4w.points_1d[-1].r_corr_ohms == pytest.approx(1000.0, abs=1e-4)

        # 2. 2D MOSFET de-embedding + F95 cutoff vs subthreshold/inversion tagging
        vg_steps = [0.0, 0.45, 0.90, 1.80]
        vd_steps = [0.0, 0.1, 0.5, 1.2, 1.8]
        open_2d = runner.capture_open_calibration(
            vd_steps,
            channel="F1",
            gate_channel="F3",
            step_voltages_v=vg_steps,
        )
        fet_dut = DutDescriptor(
            name="nmos_w10_l0p28",
            mux_addr=2,
            voltage_domain="03v3",
            force_channel="F1",
            gate_channel="F3",
        )
        fet_res = runner.sweep_2d(
            fet_dut,
            step_voltages_v=vg_steps,
            sweep_voltages_v=vd_steps,
            open_cal=open_2d,
            short_cal=short_2w,
        )
        assert len(fet_res.points_2d) == 20
        # Deep cutoff (V_G = 0.0 V, V_D = 0.5 V): channel current < 1 fA < F95 -> resolved=False!
        cutoff_pts = [
            p for p in fet_res.points_2d if p.step_forced_v == 0.0 and p.sweep_forced_v == 0.5
        ]
        assert len(cutoff_pts) == 1
        assert abs(cutoff_pts[0].i_corr_a) < fet_res.f95_a
        assert cutoff_pts[0].resolved is False

        # Subthreshold (V_G = 0.45 V, V_D = 0.5 V) and saturation (V_G = 1.80 V, V_D = 1.8 V) -> resolved=True!
        sub_pt = next(
            p for p in fet_res.points_2d if p.step_forced_v == 0.45 and p.sweep_forced_v == 0.5
        )
        sat_pt = next(
            p for p in fet_res.points_2d if p.step_forced_v == 1.80 and p.sweep_forced_v == 1.8
        )
        assert sub_pt.resolved is True
        assert sat_pt.resolved is True
        assert sat_pt.i_corr_a > sub_pt.i_corr_a * 100.0
        # Series mux IR drop subtracted from V_DS:
        assert sat_pt.v_ds_corr_v == pytest.approx(
            sat_pt.sweep_sensed_v - sat_pt.i_corr_a * short_2w.r_short_2wire_ohms
        )
    finally:
        board.transport.close()


@pytest.mark.parametrize(
    ("raw_id", "expected_slot"),
    [
        (0xA0, "slot_a"),
        (0x90, "slot_a"),
        (0xB0, "slot_b"),
    ],
)
def test_slot_auto_identification_tags_json_and_csv_exports(raw_id: int, expected_slot: str):
    """Verify CS_N_AUX 0x23 auto-identifies Slot A (0xA0/0x90) and Slot B (0xB0) in JSON & CSV."""
    bench, board = _make_powered_silicon_session(slot_id=raw_id)
    try:
        assert board.aux.read_register(AUX_SLOT_ID_ADDR) == raw_id
        runner = GuardedDutSweepRunner(board, bench)
        dut = DutDescriptor(name="id_check_r", mux_addr=1, voltage_domain="03v3", force_channel="F1")
        res = runner.sweep_1d(dut, [0.0, 0.5, 1.0])

        assert res.slot == expected_slot
        assert res.slot_id_raw == raw_id

        payload = json.loads(res.to_json())
        assert payload["slot"] == expected_slot
        assert payload["slot_id_hex"] == f"0x{raw_id:02X}"
        assert payload["point_count"] == 3

        rows = list(csv.DictReader(io.StringIO(res.to_csv())))
        assert len(rows) == 3
        assert all(r["slot"] == expected_slot for r in rows)
        assert all(r["slot_id_hex"] == f"0x{raw_id:02X}" for r in rows)
    finally:
        board.transport.close()


_CSV_1D_GOLDEN = (
    "slot,slot_id_hex,dut_name,mux_addr,voltage_domain,index,forced_v,sensed_v,v_corr_v,"
    "i_raw_a,i_open_a,i_corr_a,r_corr_ohms,f95_a,resolved\n"
    'slot_a,0xA0,"dut ""a,b""",7,03v3,0,-0.500000,-0.499500,-0.499512,'
    "-1.234567890e-03,-1.000000000e-12,-1.233567890e-03,,2.000000000e-09,false\n"
    'slot_a,0xA0,"dut ""a,b""",7,03v3,1,1.000000,0.999000,0.999000,'
    "1.234567890e-03,1.000000000e-12,1.233567890e-03,809.585015,2.000000000e-09,true\n"
)
_CSV_2D_GOLDEN = (
    "slot,slot_id_hex,dut_name,mux_addr,voltage_domain,index,step_forced_v,step_sensed_v,"
    "step_i_raw_a,step_i_corr_a,sweep_forced_v,sweep_sensed_v,v_ds_corr_v,source_forced_v,"
    "body_forced_v,i_raw_a,i_open_a,i_corr_a,f95_a,resolved\n"
    'slot_a,0xA0,"dut ""a,b""",7,03v3,0,0.000000,-0.000000,1.000000000e-13,'
    "5.000000000e-14,-0.600000,-0.599000,-0.599012,0.000000,,-1.500000000e-12,-1.000000000e-13,"
    "-1.400000000e-12,2.000000000e-09,false\n"
    'slot_a,0xA0,"dut ""a,b""",7,03v3,1,1.800000,1.799000,3.000000000e-09,'
    "2.500000000e-09,1.200000,1.199000,1.199000,0.000000,,1.234567890e-03,1.000000000e-12,"
    "1.233567890e-03,2.000000000e-09,true\n"
)


def _csv_export_result(mode: str, points: tuple = ()) -> DutSweepResult:
    return DutSweepResult(
        dut=DutDescriptor(name='dut "a,b"', mux_addr=7, voltage_domain="03v3", gate_channel="F3"),
        mode=mode,
        slot="slot_a",
        slot_id_raw=0xA0,
        smu_dialect="tsp",
        dvdd_v=3.3,
        quiet_digital=True,
        clock_stopped_during_sweep=True,
        ro_disabled_during_sweep=True,
        f95_a=2e-9,
        r_short_ohms=12.3,
        deembedded_open=True,
        deembedded_short=True,
        **{f"points_{mode}": points},
    )


@pytest.mark.parametrize(("mode", "golden"), [("1d", _CSV_1D_GOLDEN), ("2d", _CSV_2D_GOLDEN)])
def test_sweep_result_csv_header_only_layout(mode: str, golden: str):
    """Verify an empty 1D or 2D result exports as the bare LF-terminated header line."""
    header, _, _ = golden.partition("\n")
    assert _csv_export_result(mode).to_csv() == header + "\n"


def test_sweep_result_csv_1d_and_2d_byte_layout():
    """Verify the 1D/2D CSV byte layout: quoted DUT, negative bias, 6dp volts, sci amps, bools, blank R."""
    res_1d = _csv_export_result(
        "1d",
        (
            SweepPoint1D(
                index=0,
                forced_v=-0.5,
                sensed_v=-0.4995,
                v_corr_v=-0.4995123456,
                i_raw_a=-1.23456789e-3,
                i_open_a=-1e-12,
                i_corr_a=-1.23356789e-3,
                r_corr_ohms=None,
                f95_a=2e-9,
                resolved=False,
            ),
            SweepPoint1D(
                index=1,
                forced_v=1.0000004999,
                sensed_v=0.999,
                v_corr_v=0.9990005,
                i_raw_a=1.23456789e-3,
                i_open_a=1e-12,
                i_corr_a=1.23356789e-3,
                r_corr_ohms=809.5850148012345,
                f95_a=2e-9,
                resolved=True,
            ),
        ),
    )
    res_2d = _csv_export_result(
        "2d",
        (
            SweepPoint2D(
                index=0,
                step_forced_v=0.0,
                step_sensed_v=-0.0000004,
                step_i_raw_a=1e-13,
                step_i_corr_a=0.5e-13,
                sweep_forced_v=-0.6,
                sweep_sensed_v=-0.599,
                v_ds_corr_v=-0.5990123,
                i_raw_a=-1.5e-12,
                i_open_a=-1e-13,
                i_corr_a=-1.4e-12,
                f95_a=2e-9,
                resolved=False,
            ),
            SweepPoint2D(
                index=1,
                step_forced_v=1.8,
                step_sensed_v=1.799,
                step_i_raw_a=3e-9,
                step_i_corr_a=2.5e-9,
                sweep_forced_v=1.2,
                sweep_sensed_v=1.199,
                v_ds_corr_v=1.199,
                i_raw_a=1.23456789e-3,
                i_open_a=1e-12,
                i_corr_a=1.23356789e-3,
                f95_a=2e-9,
                resolved=True,
            ),
        ),
    )
    assert res_1d.to_csv() == _CSV_1D_GOLDEN
    assert res_2d.to_csv() == _CSV_2D_GOLDEN


def test_mux_readback_mismatch_and_not_ready_abort_before_smu_sweep():
    """Verify CS_N_SEL readback mismatch or stuck-low READY aborts safely before arming SMUs."""
    # 1. Corrupted SEL readback -> MuxReadbackError when verify_mux_readback=True
    cal_bench = SimulatedCalCobBench(sel_readback_corrupt=True)
    cal_transport = cal_bench.create_firmware_transport()
    cal_board = Board(cal_transport)
    try:
        ColdCobSafetySequencer(cal_bench).safe_power_up(cal_board)
        runner = GuardedDutSweepRunner(cal_board, cal_bench, verify_mux_readback=True)
        dut = DutDescriptor(name="dut1", mux_addr=7, voltage_domain="03v3")
        with pytest.raises(MuxReadbackError, match="CS_N_SEL readback mismatch"):
            runner.sweep_1d(dut, [0.0, 0.5])
    finally:
        cal_transport.close()

    # 2. Silicon die with READY stuck low -> MuxNotReadyError
    nr_bench = SimulatedCalCobBench(
        silicon_slot_id=0xA0,
        dut_models=default_silicon_dut_models(),
        ready_stuck_low=True,
    )
    nr_transport = nr_bench.create_silicon_transport(
        slot_id=0xA0, dut_models=default_silicon_dut_models()
    )
    nr_board = Board(nr_transport)
    try:
        ColdCobSafetySequencer(nr_bench).safe_power_up(nr_board)
        runner = GuardedDutSweepRunner(nr_board, nr_bench)
        dut = DutDescriptor(name="dut1", mux_addr=1, voltage_domain="03v3")
        with pytest.raises(MuxNotReadyError, match="READY remained 0"):
            runner.sweep_1d(dut, [0.0, 0.5])
    finally:
        nr_transport.close()


def test_cli_sweep_list_simulate_1d_2d_csv_and_live_tcp_scpi_server(tmp_path: Path, recording_port, link):
    """Verify `wsboard sweep-list` CLI across --simulate (Slot A/B, JSON/CSV) and live SCPI TCP."""
    # 1. Offline 1D Slot A JSON
    code, out = _run_cli(
        "sweep-list",
        "--simulate",
        "--sim-slot",
        "slot_a",
        "--mux-addr",
        "1",
        "--voltages",
        "0.0,0.25,0.5,1.0",
        "--deembed",
    )
    assert code == 0, out
    data = json.loads(out)
    assert data["slot"] == "slot_a"
    assert data["slot_id_hex"] == "0xA0"
    assert data["deembedded_open"] is True
    assert data["deembedded_short"] is True
    assert data["point_count"] == 4
    assert data["points"][-1]["r_corr_ohms"] == pytest.approx(1000.0, abs=1e-2)

    # 2. Offline 2D MOSFET Slot B CSV + --output file
    csv_file = tmp_path / "slot_b_mosfet.csv"
    code_2d, out_2d = _run_cli(
        "sweep-list",
        "--simulate",
        "--sim-slot",
        "slot_b",
        "--mux-addr",
        "2",
        "--dut-name",
        "nmos_b0",
        "--channel",
        "F1",
        "--gate-channel",
        "F3",
        "--gate-voltages",
        "0.0,0.9,1.8",
        "--voltages",
        "0.0,0.6,1.2",
        "--deembed",
        "--format",
        "csv",
        "--output",
        str(csv_file),
    )
    assert code_2d == 0, out_2d
    assert csv_file.is_file()
    rows = list(csv.DictReader(io.StringIO(csv_file.read_text(encoding="utf-8"))))
    assert len(rows) == 9
    assert all(r["slot"] == "slot_b" and r["slot_id_hex"] == "0xB0" for r in rows)
    assert rows[1]["resolved"] == "false"  # V_G=0.0 V cutoff below F95
    assert rows[-1]["resolved"] == "true"  # V_G=1.8 V, V_D=1.2 V saturation above F95

    # 3. Oxide overstress via CLI returns non-zero exit code 1 cleanly
    err_buf = io.StringIO()
    with redirect_stdout(io.StringIO()):
        # Capture stderr where CLI prints SafetyError
        old_err = cli.sys.stderr
        cli.sys.stderr = err_buf
        try:
            bad_code = cli.main(
                [
                    "sweep-list",
                    "--simulate",
                    "--sim-slot",
                    "slot_b",
                    "--voltage-domain",
                    "03v3",
                    "--voltages",
                    "0.0,3.3,5.0",
                ]
            )
        finally:
            cli.sys.stderr = old_err
    assert bad_code == 1
    assert "exceeds |V| <= 3.60 V" in err_buf.getvalue()

    # 4. Live raw-socket TCP server test for `--supply-addr` + `--smu-addr` + `--smu-dialect scpi`
    supply_mock = _RecordingScpiSupply()
    smu_mock = _RecordingScpiSmu()

    def _serve_endpoint(handler_obj) -> tuple[socket.socket, int, threading.Thread]:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(2)
        port = srv.getsockname()[1]

        def _worker() -> None:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn, conn.makefile("r", encoding="ascii", newline="\n") as rdr:
                for raw_line in rdr:
                    line = raw_line.strip()
                    if not line:
                        continue
                    if "?" in line:
                        # Cold-probe queries during auto safe_power_up vs list-sweep fetch
                        if line.startswith(":MEAS:VOLT?"):
                            reply = "0.020000;1.0e-8;0"
                        else:
                            reply = handler_obj.query(line)
                        conn.sendall((reply + "\n").encode("ascii"))
                    else:
                        handler_obj.write(line)

        th = threading.Thread(target=_worker, daemon=True)
        th.start()
        return srv, port, th

    sup_srv, sup_port, sup_th = _serve_endpoint(supply_mock)
    smu_srv, smu_port, smu_th = _serve_endpoint(smu_mock)
    try:
        # The serial endpoint represents an already powered board with a separate
        # SCPI supply and SMU, so the test only needs one list buffer fetch.
        recording_port(link)
        Board(link).power_up()
        link.hardware.inputs["READY"] = True
        link.hardware.adc_millivolts["VDIE_MON"] = 1650
        live_code, live_out = _run_cli(
            "--port", "recording", "sweep-list",
            "--supply-addr",
            f"127.0.0.1:{sup_port}",
            "--smu-addr",
            f"127.0.0.1:{smu_port}",
            "--smu-dialect",
            "scpi",
            "--voltages",
            "0.0,0.5,1.0",
        )
        assert live_code == 0, live_out
        live_json = json.loads(live_out)
        assert live_json["smu_dialect"] == "scpi"
        assert live_json["point_count"] == 3
        assert smu_mock.queries.count(":FETCh:ARR:VOLT?; :FETCh:ARR:CURR?") == 1
        assert ":OUTP1?" in smu_mock.queries and ":OUTP2?" in smu_mock.queries
    finally:
        sup_srv.close()
        smu_srv.close()
        sup_th.join(timeout=1.0)
        smu_th.join(timeout=1.0)


def test_passive_cal_cob_list_sweeps_and_cal_cob_slot_tag():
    """Verify SimulatedCalCobBench active cal_cob v2 1D Kelvin sweeps and cal_cob (0xC2 / 0x00) slot tag."""
    assert classify_slot_id(0x00) == "cal_cob"
    assert classify_slot_id(0xC2) == "cal_cob"

    bench = SimulatedCalCobBench()
    transport = bench.create_firmware_transport()
    board = Board(transport)
    try:
        ColdCobSafetySequencer(bench).safe_power_up(board)
        # Shunts in box 1K (4-wire Kelvin bridge, R3 = 1000.0 ohm behind 2x22R + 2 shunts)
        bench.jumper_box = "1K"
        board.select_register.commit(addr=1, meas_en=True, ro_en=False, ro_read=False)
        kelvin_pts = bench.list_sweep_guarded_smu(
            "F1",
            [0.1, 0.5, 1.0],
            four_wire_sense=True,
            return_channel="F2",
            sense_hi_channel="S1",
            sense_lo_channel="S2",
        )
        assert len(kelvin_pts) == 3
        assert kelvin_pts[-1].sensed_v / kelvin_pts[-1].current_a == pytest.approx(1000.0, rel=1e-6)
        assert bench.active_guarded_smus() == {}

        code, out = _run_cli(
            "sweep-list",
            "--simulate",
            "--sim-slot",
            "cal_cob",
            "--mux-addr",
            "1",
            "--channel",
            "F1",
            "--return-channel",
            "F2",
            "--four-wire",
            "--voltages",
            "0.2,0.5,1.0",
        )
        assert code == 0, out
        payload = json.loads(out)
        assert payload["slot"] == "cal_cob"
        assert payload["slot_id_hex"] == "0xC2"
    finally:
        transport.close()


def _monitor_wiring(
    bench: SimulatedCalCobBench, transport: FirmwareSimTransport
) -> dict[str, object]:
    """The monitor adapters a transport carries and the first reading each was installed with."""
    hw = transport.hardware
    ina = hw.i2c_devices[Ina228Model.address]
    adapters = (hw.edge_counts, hw.adc_millivolts, hw.inputs, ina)
    return {
        "adapters": tuple(type(adapter) for adapter in adapters),
        "bound_to_bench": all(getattr(adapter, "_bench", None) is bench for adapter in adapters),
        "adc_millivolts": dict(hw.adc_millivolts),
        "inputs": dict(hw.inputs),
        "ina_current_a": ina.current_a,
    }


@pytest.mark.parametrize(
    ("slot_id", "models", "is_silicon", "die_slot"),
    [
        (None, "absent", False, None),
        (None, "empty", False, None),
        (None, "default", True, 0xA0),
        (0, "absent", True, 0x00),
        (0xA0, "absent", True, 0xA0),
        (0xB0, "absent", True, 0xB0),
        (0xB0, "default", True, 0xB0),
        (0x1B1, "absent", True, 0xB1),
    ],
)
def test_attach_firmware_transport_selects_die_from_slot_or_models(
    slot_id: int | None, models: str, is_silicon: bool, die_slot: int | None
):
    """Verify one attachment entry point picks silicon or the coupon and wires both routes alike."""
    dut_models = {"absent": None, "empty": {}, "default": default_silicon_dut_models()}[models]
    wired: list[tuple[SimulatedCalCobBench, FirmwareSimTransport]] = []
    for route in ("create", "attach"):
        bench = SimulatedCalCobBench(silicon_slot_id=slot_id, dut_models=dut_models)
        if route == "create":
            transport = bench.create_firmware_transport()
        else:
            transport = FirmwareSimTransport()
            bench.attach_firmware_transport(transport)
        wired.append((bench, transport))
    try:
        wiring = _monitor_wiring(*wired[0])
        assert wiring == _monitor_wiring(*wired[1])
        assert wiring["bound_to_bench"] is True
        assert wiring["adc_millivolts"] == {
            "VDIE_MON": 0,
            "VPP_MON": 0,
            "VPROG_MON": 0,
            "PUMP_MON": 0,
        }
        assert wiring["inputs"] == {"READY": False}
        assert wiring["ina_current_a"] == 0.0
        for bench, transport in wired:
            die = transport.die
            assert die is transport.hardware.die
            assert die.bench is bench
            assert isinstance(die, SiliconBenchDieInterface) is is_silicon
            assert isinstance(die, CalCobCouponDieInterface) is not is_silicon
            assert (bench.silicon_die is die) is is_silicon
            assert (bench.cal_cob_die is die) is not is_silicon
            if is_silicon:
                assert die.aux_model.slot_id == die_slot
    finally:
        for _bench, transport in wired:
            transport.close()


@pytest.mark.parametrize("silicon", [True, False])
def test_attached_monitors_track_the_bench_live(silicon: bool):
    """Verify installed adapters read the bench when accessed, not a snapshot from attachment."""
    bench = SimulatedCalCobBench(silicon_slot_id=0xA0 if silicon else None)
    transport = FirmwareSimTransport()
    bench.attach_firmware_transport(transport)
    try:
        hw = transport.hardware
        ina = hw.i2c_devices[Ina228Model.address]
        assert hw.adc_millivolts.get("VDIE_MON") == 0
        assert hw.inputs.get("READY") is False
        assert ina.current_a == 0.0

        bench.supplies["DVDD"].enabled = True
        bench.supplies["DVDD"].voltage_v = 3.3
        assert hw.adc_millivolts.get("VDIE_MON") == 1650
        assert hw.inputs.get("READY") is True
        expected_current = bench.read_supply_rail("DVDD")[1]
        assert expected_current > 0.0
        assert ina.current_a == expected_current

        hw.clock_on = True
        hw.clock_hz = 1_000_000
        if silicon:
            assert hw.edge_counts.get("RO_OUT") == 100_000
    finally:
        transport.close()


def test_reattaching_a_transport_keeps_its_die_and_an_explicit_silicon_rebind_moves_it():
    """Verify reattachment keeps the die; an explicit rebind moves its slot and adds models."""
    bench = SimulatedCalCobBench(silicon_slot_id=0xA0, dut_models=default_silicon_dut_models())
    transport = FirmwareSimTransport()
    bench.attach_firmware_transport(transport)
    try:
        die = transport.die

        bench.attach_firmware_transport(transport)
        assert transport.die is die
        assert die.aux_model.slot_id == 0xA0

        custom = MosfetDutModel(polarity="pmos", voltage_domain="03v3", vth_v=0.75)
        bench.attach_silicon_transport(transport, slot_id=0x1B1, dut_models={777: custom})
        assert transport.die is die
        assert die.aux_model.slot_id == 0xB1
        assert bench.silicon_slot_id == 0x1B1
        assert bench.dut_models[777] is custom
        assert set(bench.dut_models) == set(default_silicon_dut_models()) | {777}

        bench.attach_firmware_transport(transport)
        assert transport.die is die
        assert die.aux_model.slot_id == 0xB1
    finally:
        transport.close()


def test_create_silicon_transport_applies_its_slot_and_models():
    """Verify the factory installs the die behind its own slot and model table."""
    preset = default_silicon_dut_models()
    bench = SimulatedCalCobBench(silicon_slot_id=0xA0, dut_models=preset)
    transport = bench.create_silicon_transport(slot_id=0xB0)
    try:
        assert bench.silicon_slot_id == 0xB0
        assert bench.dut_models == preset
        assert bench.silicon_die is transport.die
        assert transport.die.aux_model.slot_id == 0xB0
    finally:
        transport.close()

    custom = {777: MosfetDutModel(polarity="pmos", voltage_domain="03v3", vth_v=0.75)}
    bench = SimulatedCalCobBench()
    transport = bench.create_silicon_transport(slot_id=0xA0, dut_models=custom)
    try:
        assert bench.dut_models == custom
        assert bench.silicon_die is transport.die
        assert transport.die.aux_model.slot_id == 0xA0
    finally:
        transport.close()


def test_pmos_negative_sweep_and_pre_stopped_clock_preservation():
    """Verify PMOS negative biases honor |V| <= 3.60 V and pre-stopped CLK stays off after sweep."""
    duts = default_silicon_dut_models()
    duts[4] = MosfetDutModel(polarity="pmos", voltage_domain="03v3", vth_v=0.75)
    bench = SimulatedCalCobBench(silicon_slot_id=0xB0, dut_models=duts)
    transport = bench.create_silicon_transport(slot_id=0xB0, dut_models=duts)
    board = Board(transport)
    try:
        ColdCobSafetySequencer(bench).safe_power_up(board)
        # Caller had CLK stopped before sweep -> runner must restore CLK to stopped afterward!
        board.set_clock(False)
        assert board.clock().on is False

        runner = GuardedDutSweepRunner(board, bench)
        pmos = DutDescriptor(
            name="pmos_03v3",
            mux_addr=4,
            voltage_domain="03v3",
            force_channel="F1",
            gate_channel="F3",
        )
        with pytest.raises(OxideOverstressError, match="exceeds \\|V\\| <= 3.60 V"):
            runner.sweep_2d(
                pmos,
                step_voltages_v=[0.0, -1.8, -4.0],
                sweep_voltages_v=[0.0, -1.8],
            )
        res = runner.sweep_2d(
            pmos,
            step_voltages_v=[0.0, -1.2, -2.5],
            sweep_voltages_v=[0.0, -0.6, -1.8],
        )
        assert res.slot == "slot_b"
        assert res.points_2d[-1].i_raw_a < -1.0e-4  # negative PMOS drain current
        assert board.clock().on is False
        assert bench.die_spi_errors() == [] if hasattr(bench, "die_spi_errors") else bench.silicon_die.errors == []
    finally:
        transport.close()


def test_slot_a_thin_oxide_nnative_13_codes_enforced_as_03v3_domain(capsys):
    """Verify the 13 thin-oxide native NMOS codes (368..373, 387..393) enforce '03v3' limits on Slot A."""
    from wsboard import (
        SLOT_A_NNATIVE_MUX_CODES,
        SLOT_A_THIN_OXIDE_NNATIVE_MUX_CODES,
        slot_a_nnative_voltage_domain,
    )

    expected_thin = {*range(368, 374), *range(387, 394)}
    assert len(expected_thin) == 13
    assert set(SLOT_A_THIN_OXIDE_NNATIVE_MUX_CODES) == expected_thin
    assert set(SLOT_A_NNATIVE_MUX_CODES) == set(range(361, 401))
    for code in range(361, 401):
        assert slot_a_nnative_voltage_domain(code) == ("03v3" if code in expected_thin else "06v0")

    bench, board = _make_powered_silicon_session(slot_id=0xA0)
    try:
        runner = GuardedDutSweepRunner(board, bench)
        for code in sorted(expected_thin):
            transitions_before = len(bench.mux_transitions)

            # 1. Misdeclaring a converted thin-oxide code as '06v0' or 'hv' on Slot A is blocked immediately
            for wrong_domain in ("06v0", "hv"):
                bad_domain_dut = DutDescriptor(
                    name=f"nnative_c{code}_wrong",
                    mux_addr=code,
                    voltage_domain=wrong_domain,  # type: ignore[arg-type]
                    force_channel="F1",
                    gate_channel="F2",
                )
                with pytest.raises(OxideOverstressError, match="368..373, 387..393"):
                    runner.sweep_2d(
                        bad_domain_dut,
                        step_voltages_v=[0.0, 1.0],
                        sweep_voltages_v=[0.0, 1.0],
                    )

            # 2. Declared as '03v3', 3.8 V is refused (by the Slot A 0..3.3 V envelope, ahead of the
            #    3.60 V oxide clamp) before arming SMU or writing CS_N_SEL
            thin_nvt = DutDescriptor(
                name=f"nnative_c{code}",
                mux_addr=code,
                voltage_domain="03v3",
                force_channel="F1",
                gate_channel="F2",
            )
            with pytest.raises(OxideOverstressError, match=r"terminal gate \(F2\) requested 3\.800 V"):
                runner.sweep_2d(
                    thin_nvt,
                    step_voltages_v=[0.0, 1.8, 3.8],
                    sweep_voltages_v=[0.0, 1.8],
                )
            assert len(bench.mux_transitions) == transitions_before
            assert bench.active_guarded_smus() == {}

            # 3. Legal 0..3.3 V '03v3' sweep succeeds cleanly on Slot A
            ok = runner.sweep_2d(
                thin_nvt,
                step_voltages_v=[0.0, 1.8, 3.3],
                sweep_voltages_v=[0.0, 1.8, 3.3],
            )
            assert ok.slot == "slot_a"
            assert ok.dut.voltage_domain == "03v3"
            assert len(ok.points_2d) == 9

        # 4. Neighbouring thick-oxide nfet_06v0_nvt codes (e.g. 367, 374, 386, 394) retain '06v0' classification
        for thick_code in (361, 367, 374, 386, 394, 400):
            thick_nvt = DutDescriptor(
                name=f"nnative_c{thick_code}",
                mux_addr=thick_code,
                voltage_domain=slot_a_nnative_voltage_domain(thick_code),
                force_channel="F1",
                gate_channel="F2",
            )
            assert thick_nvt.voltage_domain == "06v0"

        # 5. CLI rejects --voltage-domain 06v0 on mux 368 for slot_a and accepts 03v3
        capsys.readouterr()
        rc_bad, _ = _run_cli(
            "sweep-list",
            "--simulate",
            "--sim-slot",
            "slot_a",
            "--mux-addr",
            "368",
            "--voltage-domain",
            "06v0",
            "--channel",
            "F1",
            "--gate-channel",
            "F2",
            "--voltages",
            "0.0,1.0,2.0",
            "--gate-voltages",
            "0.0,1.0",
        )
        err_bad = capsys.readouterr().err
        assert rc_bad == 1
        assert "368..373, 387..393" in err_bad

        rc_ok, out_ok = _run_cli(
            "sweep-list",
            "--simulate",
            "--sim-slot",
            "slot_a",
            "--mux-addr",
            "387",
            "--voltage-domain",
            "03v3",
            "--channel",
            "F1",
            "--gate-channel",
            "F2",
            "--voltages",
            "0.0,1.8,3.3",
            "--gate-voltages",
            "0.0,1.8,3.3",
        )
        assert rc_ok == 0, out_ok
        parsed = json.loads(out_ok)
        assert parsed["slot"] == "slot_a"
        assert parsed["dut"]["mux_addr"] == 387
        assert parsed["dut"]["voltage_domain"] == "03v3"
    finally:
        board.transport.close()


def test_cal_cob_sweep_exports_deembedded_q1_curves_and_kelvin_resistance(tmp_path):
    q1 = tmp_path / "q1.csv"
    code, _ = _run_cli(
        "sweep-list", "--simulate", "--sim-slot", "cal_cob", "--mux-addr", "256",
        "--channel", "F1", "--gate-channel", "F2", "--gate-voltages", "0,0.625,1.25,1.875,2.5",
        "--v-points", "41", "--deembed", "--format", "csv", "--output", str(q1),
    )
    assert code == 0
    rows = list(csv.DictReader(q1.read_text().splitlines()))
    assert len(rows) == 205 and {r["slot_id_hex"] for r in rows} == {"0xC2"}
    at_1v = [r for r in rows if float(r["sweep_forced_v"]) == 1]
    assert len(at_1v) == 5
    ids = [float(r["i_corr_a"]) for r in at_1v]
    assert all(float(r["i_open_a"]) == pytest.approx(20e-12, rel=0.01, abs=1e-15) for r in at_1v)
    assert abs(ids[0]) < 50e-12 and ids[-1] > 0.5e-3
    assert ids == sorted(ids)

    code, out = _run_cli(
        "sweep-list", "--simulate", "--sim-slot", "cal_cob", "--mux-addr", "1",
        "--voltages", "0.25,0.5,1", "--four-wire", "--deembed",
    )
    assert code == 0
    data = json.loads(out)
    assert data["deembedded_open"] and data["deembedded_short"]
    assert 0 < data["r_short_ohms"] < 0.005
    assert all(p["r_corr_ohms"] == pytest.approx(1000, abs=0.01) for p in data["points"])


def test_live_coupon_sweep_confirms_cabling_and_rejects_resistor_as_open(monkeypatch, recording_port, capsys):
    coupon = SimulatedCalCobBench()
    with coupon.create_firmware_transport() as transport:
        Board(transport).power_up()
        recording_port(transport)
        smu = _RecordingTspSmu()
        adapter = ScpiTspBenchAdapter(_RecordingScpiSupply(), smu)
        monkeypatch.setattr(ScpiTspBenchAdapter, "from_addresses", lambda *a, **kw: adapter)
        steps = []

        def confirm(step):
            assert not any(smu.output_on.values())
            steps.append(step)
            return True

        monkeypatch.setattr(cli, "_confirm_fixture_step", confirm)
        base = ["--port", "recording", "sweep-list", "--supply-addr", "supply", "--smu-addr", "smu"]
        code, out = _run_cli(*base, "--mux-addr", "256", "--gate-channel", "F2",
                             "--gate-voltages", "0,2.5", "--voltages", "1")
        assert code == 0, out
        assert [s.box for s in steps] == ["NMOS"]
        assert adapter.guarded_smu_channels["F1"] == "smua"
        assert adapter.guarded_smu_channels["F2"] == "smub"
        points = json.loads(out)["points"]
        assert points[0]["i_corr_a"] == 0 and points[1]["i_corr_a"] > 0.5e-3

        # This endpoint keeps returning 1 kohm on F1 despite confirming no shunts.
        steps.clear()
        code, out = _run_cli(*base, "--mux-addr", "1", "--four-wire", "--voltages", "1", "--deembed")
        assert code == 1 and "open baseline" in capsys.readouterr().err
        assert not out and [s.box for s in steps] == [None]
        assert not any(smu.output_on.values())


@pytest.mark.parametrize("dialect", ["tsp", "scpi"])
@pytest.mark.parametrize("fault", ["a_enabled", "b_enabled", "nonzero_level", "unreadable"])
def test_hand_setup_refuses_unverified_physical_smu_outputs(board, monkeypatch, dialect, fault):
    if dialect == "tsp":
        smu = _RecordingTspSmu()
        a, b = "smua", "smub"
        disable_a, disable_b = f"{a}.OUTPUT_OFF", f"{b}.OUTPUT_OFF"
        zero_b = f"{b}.source.levelv = 0"
        state_queries = [f"print({ch}.source.{attr})" for ch in (a, b) for attr in ("output", "levelv")]
    else:
        smu = _RecordingScpiSmu()
        a, b = 1, 2
        disable_a, disable_b = ":OUTP1 OFF", ":OUTP2 OFF"
        zero_b = ":SOUR2:VOLT 0;"
        state_queries = [":OUTP1?", ":SOUR1:VOLT?", ":OUTP2?", ":SOUR2:VOLT?"]

    write, query = smu.write, smu.query
    smu.output_on[a] = smu.output_on[b] = True
    smu.levelv[b] = 1.0
    ignored = {"a_enabled": disable_a, "b_enabled": disable_b,
               "nonzero_level": zero_b, "unreadable": ""}[fault]

    def write_with_fault(cmd):
        if ignored and ignored in cmd:
            # A fault in one SCPI statement must not drop the other statement.
            if fault == "nonzero_level" and dialect == "scpi":
                write(disable_b)
            return
        write(cmd)

    def read_with_fault(cmd):
        response = query(cmd)
        return "unreadable" if fault == "unreadable" and cmd == state_queries[-1] else response

    monkeypatch.setattr(smu, "write", write_with_fault)
    monkeypatch.setattr(smu, "query", read_with_fault)
    adapter = ScpiTspBenchAdapter(_RecordingScpiSupply(), smu, smu_dialect=dialect)

    def confirm(_step):
        pytest.fail("asked the operator to touch cables or shunts before verifying the SMUs")

    with pytest.raises(FixtureSetupError, match="SMU outputs could not be verified parked"):
        set_up_step(board, adapter, SHORT_STEP, confirm)
    assert smu.queries == state_queries


@pytest.mark.parametrize("fixed_leads", [False, True])
def test_live_coupon_cold_check_uses_probe_locations_and_windows(
    monkeypatch, recording_port, link, fixed_leads,
):
    recording_port(link)
    smu = _RecordingTspSmu()
    supply = _RecordingScpiSupply()
    adapter = ScpiTspBenchAdapter(supply, smu)
    monkeypatch.setattr(ScpiTspBenchAdapter, "from_addresses", lambda *a, **kw: adapter)
    prompts = []
    resistance = {"VPROG": 220, "DVDD": 2300, "VDD": 2300, "VPP": 9100,
                  "VDDH_I": 10000, "VDDH_II": 20000, "VDDH_III": 50000, "PUMP_OUT": 9100}
    read = smu.query

    def confirm(step):
        assert not any(smu.output_on.values()) and not any(supply.enabled.values())
        assert COLD_PROBES[step.answer][0] in step.cabling
        prompts.append(step.answer)
        return True

    def probe(cmd):
        if ".measure.iv()" in cmd:
            channel = "smub" if "smub" in cmd else "smua"
            v = smu.levelv[channel]
            r = (1e9 if channel == "smub" else 50e9) if fixed_leads else resistance[prompts[-1]]
            return f"{v / r}, {v}"
        return read(cmd)

    monkeypatch.setattr(smu, "query", probe)
    monkeypatch.setattr(cli, "_confirm_fixture_step", confirm)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("CAL_COB\n"))
    args = [] if fixed_leads else ["--cal-cob"]
    code, out = _run_cli("--port", "recording", "cold-check", *args, "--scpi-supply", "supply",
                         "--tsp-smu", "smu", "--format", "json")
    report = json.loads(out)
    assert code == int(fixed_leads) and report["passed"] is not fixed_leads
    assert prompts == (["VPROG"] if fixed_leads else list(COLD_PROBES))
    assert "OUTP ON" not in supply.writes
    if fixed_leads:
        assert report["aborted_rail"] == "VPROG"
        assert [sample["passed"] for sample in report["samples"]] == [False]


@pytest.mark.parametrize(("state", "voltage", "after_screen"), [
    ("1", "0", False), ("0", "3.3", False), ("unknown", "0", False), ("1", "3.3", True),
])
def test_qualification_refuses_unverified_ch1_before_cold_cabling(
    monkeypatch, recording_port, link, state, voltage, after_screen,
):
    recording_port(link)
    supply = _RecordingScpiSupply()
    adapter = ScpiTspBenchAdapter(supply, _RecordingTspSmu())
    monkeypatch.setattr(ScpiTspBenchAdapter, "from_addresses", lambda *a, **kw: adapter)
    prompts = []
    read = supply.query

    def query(cmd):
        if not after_screen or len(prompts) == len(COLD_PROBES):
            if cmd == "OUTP?":
                return state
            if cmd == "MEAS:VOLT?":
                return voltage
        return read(cmd)

    def probe(rail, v, _compliance):
        _, low, high = COLD_PROBES[rail]
        return v, v / ((low + high) / 2), False

    monkeypatch.setattr(adapter, "cold_probe_rail", probe)
    monkeypatch.setattr(supply, "query", query)
    monkeypatch.setattr(cli, "_confirm_fixture_step", lambda step: prompts.append(step.answer) or True)
    code, out = _run_cli("--port", "recording", "qualify-fixture", "--r9-cold-ohms", "3300",
                         "--scpi-supply", "supply", "--tsp-smu", "smu", "--format", "json")
    assert code == 1 and json.loads(out)["aborted"]
    assert prompts == (list(COLD_PROBES) if after_screen else [])
    assert "OUTP ON" not in supply.writes


@pytest.mark.parametrize("scenario", ["acquire", "deembed", "open_short", "wrong_gate", "partial_j7", "interrupt"])
def test_live_silicon_cold_start_recables_or_shuts_down(
    monkeypatch, recording_port, capsys, scenario,
):
    silicon = SimulatedCalCobBench(silicon_slot_id=0xA0)
    silicon.j7_selected = True
    with silicon.create_firmware_transport() as transport:
        requests = recording_port(transport)
        supply = _RecordingScpiSupply()
        smu = _RecordingTspSmu()
        adapter = ScpiTspBenchAdapter(supply, smu)
        monkeypatch.setattr(ScpiTspBenchAdapter, "from_addresses", lambda *a, **kw: adapter)
        supply_write, controller_query, smu_write = supply.write, transport.query, smu.write
        cabling = None
        lists = []

        def write_supply(cmd):
            supply_write(cmd)
            silicon.set_supply_rail("VDIE_BENCH", supply.volts[1], 0.020, supply.enabled[1])

        supply_query = supply.query

        def read_supply(cmd):
            if cmd == "MEAS:CURR?" and supply.active_ch == 1:
                current = silicon.read_supply_rail("VDIE_BENCH")[1]
                return str(current * 0.5 if scenario == "partial_j7" else current)
            return supply_query(cmd)

        def query_controller(cmd):
            reply = controller_query(cmd)
            if scenario == "interrupt" and cmd == "PWR UP":
                assert reply == "OK PWR UP" and supply.enabled[1]
                raise KeyboardInterrupt
            return reply

        class OperatorInput(io.StringIO):
            def readline(self, *args):
                nonlocal cabling
                answer = super().readline(*args).strip()
                assert not any(smu.output_on.values())
                if answer in ("DUT", "SHORT"):
                    assert supply.enabled[1]
                    assert smu.queries[-4:] == [
                        "print(smua.source.output)", "print(smua.source.levelv)",
                        "print(smub.source.output)", "print(smub.source.levelv)",
                    ]
                    cabling = answer
                return answer + "\n"

        def write_smu(cmd):
            smu_write(cmd)
            if "local vg_list" in cmd:
                assert cabling == "DUT"
                assert adapter.guarded_smu_channels["F1"] == "smua"
                assert adapter.guarded_smu_channels["F2"] == "smub"
                assert adapter.lo_wired_returns == {"F1": "F3"}
                assert "smua.source.levelv = vd_list" in cmd and "smub.source.levelv = vg_list" in cmd
                lists.append("DUT")
            if "local vlist" in cmd:
                assert cabling == "SHORT"
                assert adapter.lo_wired_returns == {"F1": "F2"}
                assert "smub.OUTPUT_ON" not in cmd
                lists.append("SHORT")
                # Sense can read zero across a floating pair. Check force continuity too.
                r = 100e6 if scenario == "open_short" else 44.0
                volts = smu.nvbuffer["smua.nvbuffer2"]
                smu.nvbuffer["smua.nvbuffer1"] = [v / r for v in volts]
                smu.nvbuffer["smua.nvbuffer2"] = [0.0 for v in volts]

        monkeypatch.setattr(supply, "write", write_supply)
        monkeypatch.setattr(supply, "query", read_supply)
        monkeypatch.setattr(transport, "query", query_controller)
        monkeypatch.setattr(smu, "write", write_smu)
        tokens = ("SILICON", *COLD_SCREEN_RAILS, "POWER", "DUT", "SHORT", "DUT")
        monkeypatch.setattr(cli.sys, "stdin", OperatorInput("\n".join(tokens) + "\n"))
        args = ["--port", "recording", "sweep-list", "--supply-addr", "supply",
                "--smu-addr", "smu", "--mux-addr", "368",
                "--gate-channel", "F3" if scenario == "wrong_gate" else "F2",
                "--gate-voltages", "0,2.5", "--voltages", "0,1", "--four-wire"]
        if scenario == "interrupt":
            with pytest.raises(KeyboardInterrupt):
                _run_cli(*args)
            assert cabling is None
        else:
            if scenario in ("deembed", "open_short"):
                args.append("--deembed")
            code, out = _run_cli(*args)
            messages = capsys.readouterr().err
            errors = {"open_short": "failed continuity", "wrong_gate": "gate must use F2",
                      "partial_j7": "load step after PWR UP"}
            if scenario in errors:
                assert code == 1 and not out
                assert errors[scenario] in messages
                assert lists == (["DUT", "SHORT"] if scenario == "open_short" else [])
            else:
                assert code == 0, messages
                assert "smua FORCE HI to F1 (drain), FORCE LO to F3 and board GND" in messages
                assert "smub FORCE HI to F2 (gate), FORCE LO to board GND" in messages
                assert "smua SENSE HI to S1, SENSE LO to S3" in messages
                assert lists == (["DUT", "SHORT", "DUT"] if scenario == "deembed" else ["DUT"])
                if scenario == "deembed":
                    assert "FORCE LO to F2 and board GND" in messages and "SENSE LO to S2" in messages
                result = json.loads(out)
                assert result["slot_id_hex"] == "0xA0"
                assert result["deembedded_open"] == (scenario == "deembed")
                assert result["points"][-1]["i_raw_a"] > 0.0
        assert requests.index("PWR DOWN") > requests.index("PWR UP")
        assert not any(supply.enabled.values())
        assert not any(smu.output_on.values())
        assert not Board(transport).power_on()


@pytest.mark.parametrize("short_ohms", [44, 100e6])
def test_single_ended_silicon_short_has_its_own_return(
    monkeypatch, recording_port, capsys, short_ohms, tmp_path,
):
    silicon, board = _make_powered_silicon_session(slot_id=0xA0)
    with board.transport:
        recording_port(board.transport)
        smu = _RecordingTspSmu()
        adapter = ScpiTspBenchAdapter(_RecordingScpiSupply(), smu)
        monkeypatch.setattr(ScpiTspBenchAdapter, "from_addresses", lambda *a, **kw: adapter)
        write = smu.write
        phases = []

        def record_list(cmd):
            write(cmd)
            if "local vlist" in cmd:
                address = silicon.mux_transitions[-1].new_addr
                phases.append(address)
                assert adapter.lo_wired_returns == ({"F1": "F2"} if address == 511 else {})
                resistance = {510: 1e15, 511: short_ohms, 1: 1044}[address]
                forced = smu.nvbuffer["smua.nvbuffer2"]
                for i, v in enumerate(forced):
                    forced[i] = v / 0.96  # remove the recording endpoint's default voltage loss
                    smu.nvbuffer["smua.nvbuffer1"][i] = forced[i] / resistance

        monkeypatch.setattr(smu, "write", record_list)
        monkeypatch.setattr(cli.sys, "stdin", io.StringIO("DUT\nSHORT\nDUT\n"))
        output = tmp_path / "result.json"
        code, _ = _run_cli("--port", "recording", "sweep-list", "--supply-addr", "supply",
                           "--smu-addr", "smu", "--deembed", "--voltages", "0.5,1",
                           "--output", str(output))
        prompts = capsys.readouterr().err
        assert "For SHORT" in prompts and "FORCE LO to F2 and board GND" in prompts
        if short_ohms == 44:
            assert code == 0, prompts
            assert phases == [510, 511, 1]
            assert prompts.count("For DUT") == 2
            result = json.loads(output.read_text())
            assert result["r_short_ohms"] == pytest.approx(44)
            assert result["points"][-1]["r_corr_ohms"] == pytest.approx(1000)
        else:
            assert code == 1 and "failed continuity" in prompts
            assert phases == [510, 511] and not output.exists()


def test_prepowered_coupon_list_sweep_identifies_std_and_keeps_die_on():
    code, out = _run_cli("-c", "power up", "-c",
                         "sweep-list --simulate --sim-slot cal_cob --mux-addr 3 --voltages 1",
                         "-c", "power")
    assert code == 0
    first = out.index("{")
    data, _ = json.JSONDecoder().raw_decode(out[first:])
    assert data["slot_id_hex"] == "0xC2"
    assert data["points"][0]["i_raw_a"] == pytest.approx(1e-9, rel=0.01, abs=1e-14)
    assert out.strip().endswith("on")


def test_live_low_die_voltage_refuses_slot_identification_before_clock(monkeypatch, recording_port, link, capsys):
    Board(link).power_up()
    link.hardware.adc_millivolts["VDIE_MON"] = 25
    requests = recording_port(link)
    smu = _RecordingTspSmu()
    adapter = ScpiTspBenchAdapter(_RecordingScpiSupply(), smu)
    monkeypatch.setattr(ScpiTspBenchAdapter, "from_addresses", lambda *a, **kw: adapter)
    code, _ = _run_cli("--port", "recording", "sweep-list", "--supply-addr", "supply",
                       "--smu-addr", "smu", "--voltages", "1")
    assert code == 1 and "too low to clock" in capsys.readouterr().err
    assert "MON?" in requests
    assert not any(command.startswith(("CLK ", "XFER ")) for command in requests)
    assert not any(smu.output_on.values())
