# SPDX-License-Identifier: Apache-2.0
"""The frozen 0..3.3 V measurement envelope (``docs/silicon-vs-model-analysis.md`` section 2)."""

from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace

import pytest

from test_list_sweeps import _make_powered_silicon_session, _RecordingScpiSupply, _RecordingTspSmu
from wsboard import (
    DutDescriptor,
    GuardedDutSweepRunner,
    MosfetDutModel,
    OxideOverstressError,
    ScpiListSmuEndpoint,
    ScpiTspBenchAdapter,
    cli,
    slot_a_plan_fet,
)

# Plan pair assignment: drain 1, gate 2, source 3, p-channel N-well 4.
NFET = DutDescriptor(
    name="nfet_03v3", mux_addr=2, force_channel="F1", gate_channel="F2", source_channel="F3"
)
PFET = DutDescriptor(
    name="pfet_03v3",
    mux_addr=81,
    force_channel="F1",
    gate_channel="F2",
    source_channel="F3",
    body_channel="F4",
)


@pytest.fixture
def session():
    bench, board = _make_powered_silicon_session(slot_id=0xA0)
    yield bench, GuardedDutSweepRunner(board, bench)
    board.transport.close()


def test_plan_code_ranges():
    assert [slot_a_plan_fet(c).polarity for c in (1, 81, 249, 305, 361, 401, 405, 409, 413)] == [
        "nmos", "pmos", "nmos", "pmos", "nmos", "nmos", "pmos", "nmos", "pmos"
    ]
    assert all(slot_a_plan_fet(c) is None for c in (0, 153, 248, 417, 510, 511))


@pytest.mark.parametrize("bad", [-0.001, 3.301, 3.6, float("nan")])
@pytest.mark.parametrize(
    ("terminal", "dut"),
    [("drain", PFET), ("gate", PFET), ("source", PFET), ("body", PFET)],
)
def test_each_terminal_outside_envelope_is_refused_before_any_output(session, terminal, dut, bad):
    bench, runner = session
    request = dict(step_voltages_v=[1.8], sweep_voltages_v=[3.0], source_v=3.3, body_v=3.3)
    key = {"drain": "sweep_voltages_v", "gate": "step_voltages_v"}.get(terminal, f"{terminal}_v")
    request[key] = [bad] if key.endswith("voltages_v") else bad
    with pytest.raises(OxideOverstressError, match=rf"terminal {terminal} \(F\d\)"):
        runner.sweep_2d(dut, **request)
    assert not any(t.new_meas_en for t in bench.mux_transitions)
    assert bench.sweep_digital_states == []


@pytest.mark.parametrize("slot_id", [0xA0, 0x50])  # Slot A and an unrecognised die
@pytest.mark.parametrize("code", [0, 200, 425, 444])
def test_non_fet_codes_are_held_to_the_envelope(slot_id, code):
    bench, board = _make_powered_silicon_session(slot_id=slot_id)
    try:
        runner = GuardedDutSweepRunner(board, bench)
        dut = replace(NFET, mux_addr=code, voltage_domain="06v0", source_channel=None)
        with pytest.raises(OxideOverstressError, match="terminal force"):
            runner.sweep_1d(dut, [-2.0, 0.0])
        with pytest.raises(OxideOverstressError, match="terminal gate"):
            runner.sweep_2d(dut, step_voltages_v=[-0.1], sweep_voltages_v=[1.0])
        assert not any(t.new_meas_en for t in bench.mux_transitions)
        assert bench.sweep_digital_states == []
    finally:
        board.transport.close()


def test_06v0_array_is_held_to_plan_not_oxide_limit_and_1d_too(session):
    _, runner = session
    dut = replace(PFET, mux_addr=305, voltage_domain="06v0")
    with pytest.raises(OxideOverstressError, match="terminal drain"):
        runner.sweep_2d(dut, step_voltages_v=[0.0], sweep_voltages_v=[5.0], source_v=3.3, body_v=3.3)
    with pytest.raises(OxideOverstressError, match="terminal force"):
        runner.sweep_1d(replace(NFET, voltage_domain="06v0"), [-0.1, 0.0])


@pytest.mark.parametrize("offset", [1.0, 2.0])
def test_source_offset_is_applied_and_every_terminal_recorded(session, offset):
    bench, runner = session
    grid = dict(step_voltages_v=[3.3], sweep_voltages_v=[3.3])
    zero = runner.sweep_2d(NFET, **grid, source_v=0.0).points_2d[0]
    point = runner.sweep_2d(NFET, **grid, source_v=offset).points_2d[0]
    assert (point.step_forced_v, point.sweep_forced_v) == (3.3, 3.3)
    assert (point.source_forced_v, point.body_forced_v) == (offset, 0.0)
    assert point.v_ds_corr_v == pytest.approx(3.3 - offset)
    # Lower V_GS, V_DS and a reverse-biased body all reduce the current.
    assert 0.0 < point.i_raw_a < zero.i_raw_a
    assert bench.active_guarded_smus() == {}


def test_p_channel_array_runs_positive_rail_with_nwell_at_3v3(session):
    bench, runner = session
    res = runner.sweep_2d(
        PFET, step_voltages_v=[3.3, 0.0], sweep_voltages_v=[3.3, 0.0], source_v=3.3, body_v=3.3
    )
    assert all(
        0.0 <= v <= 3.3
        for p in res.points_2d
        for v in (p.step_forced_v, p.sweep_forced_v, p.source_forced_v, p.body_forced_v)
    )
    assert {p.body_forced_v for p in res.points_2d} == {3.3}
    assert res.points_2d[-1].i_raw_a < -1.0e-4
    assert bench.active_guarded_smus() == {}


@pytest.mark.parametrize(
    ("dut", "kwargs", "match"),
    [
        (replace(PFET, body_channel=None), dict(source_v=3.3), "terminal body has its own pin"),
        (PFET, dict(source_v=3.3), "no body_v"),
        (replace(PFET, source_channel=None), dict(body_v=3.3), "terminal source"),
        (replace(NFET, source_channel=None), dict(source_v=1.0), "terminal source"),
        (NFET, dict(body_v=1.0), "p-substrate"),
        (replace(NFET, mux_addr=401), dict(), "terminal body has its own pin"),
        (replace(NFET, source_channel="S2"), dict(source_v=1.0), "source return must use F3"),
    ],
)
def test_undrivable_terminal_requests_are_refused(session, dut, kwargs, match):
    bench, runner = session
    with pytest.raises(ValueError, match=match):
        runner.sweep_2d(dut, step_voltages_v=[1.0], sweep_voltages_v=[1.0], **kwargs)
    assert not any(t.new_meas_en for t in bench.mux_transitions)


def test_1d_sweep_refuses_a_device_whose_body_it_cannot_drive(session):
    bench, runner = session
    with pytest.raises(ValueError, match="terminal body"):
        runner.sweep_1d(PFET, [0.0, 1.0])
    assert not any(t.new_meas_en for t in bench.mux_transitions)


def test_slot_a_short_calibration_is_non_negative(session):
    _, runner = session
    cal = runner.capture_short_calibration()
    assert min(s.forced_v for s in cal.samples) > 0.0
    assert cal.r_short_2wire_ohms == pytest.approx(44.15, rel=1e-4)
    with pytest.raises(OxideOverstressError, match="terminal force"):
        runner.capture_short_calibration((-0.02, 0.02))


def test_other_dies_keep_current_reversal():
    bench, board = _make_powered_silicon_session(slot_id=0xB0)
    try:
        cal = GuardedDutSweepRunner(board, bench).capture_short_calibration()
        assert min(s.forced_v for s in cal.samples) < 0.0
    finally:
        board.transport.close()


def _symmetry(runner, dut, **kwargs):
    mid = 3.05 if dut is PFET else 0.25
    drains = [round(mid + half, 9) for half in (-0.1, -0.05, -0.025, 0.0, 0.025, 0.05, 0.1)]
    open_cal = runner.capture_open_calibration(drains, channel="F1")
    return runner.symmetry_sweep(dut, u95_a=2.0e-14, open_cal=open_cal, **kwargs)


@pytest.mark.parametrize(
    ("dut", "gates", "drain_minus_source", "body"),
    [(NFET, {1.5, 3.0}, 1.0, 0.0), (PFET, {1.8, 0.3}, -1.0, 3.3)],
)
def test_symmetry_sweep_passes_for_symmetric_device(session, dut, gates, drain_minus_source, body):
    bench, runner = session
    result = _symmetry(runner, dut)
    assert result.passed, [c for c in result.checks if not c.passed]
    assert len(result.checks) == 8  # two gates x (0, 0.05, 0.10, 0.20 V)
    signed = []
    for sweep in result.sweeps:
        assert {p.step_forced_v for p in sweep.points_2d} == gates
        for p in sweep.points_2d:
            assert 0.15 - 1e-9 <= min(p.sweep_forced_v, 3.3 - p.sweep_forced_v) <= 0.35 + 1e-9
            assert p.body_forced_v == body
        p = sweep.points_2d[0]
        signed.append((p.sweep_forced_v - p.source_forced_v) * drain_minus_source)
    assert signed == pytest.approx([-0.2, -0.1, -0.05, 0.0, 0.05, 0.1, 0.2])
    # Reverse conduction is real current of the opposite sign, not open leakage.
    reverse, forward = result.sweeps[0].points_2d[0], result.sweeps[-1].points_2d[0]
    assert abs(forward.i_corr_a) > 1.0e-6
    assert reverse.i_corr_a == pytest.approx(-forward.i_corr_a, rel=1e-3)
    assert bench.active_guarded_smus() == {}


@pytest.mark.parametrize(("dut", "polarity"), [(NFET, "nmos"), (PFET, "pmos")])
def test_symmetry_sweep_fails_for_asymmetric_device(session, dut, polarity):
    bench, runner = session
    bench.dut_models[dut.mux_addr] = MosfetDutModel(polarity=polarity, reverse_scale=0.9)
    result = _symmetry(runner, dut)
    assert not result.passed
    assert all(c.passed == (c.vds_v == 0.0) for c in result.checks)


def test_symmetry_sweep_in_compliance_does_not_pass(session):
    _, runner = session
    assert not _symmetry(runner, NFET, current_limit_a=1.0e-9).passed


@pytest.mark.parametrize("dialect", ["tsp", "scpi"])
@pytest.mark.parametrize(
    "kwargs",
    [
        dict(source_bias=("F3", 1.0)),
        dict(source_bias=("F3", 0.0)),
        dict(body_bias=("F4", 3.3)),
        dict(return_channel="F3"),
    ],
)
def test_live_adapter_refuses_terminals_it_cannot_drive(dialect, kwargs):
    smu = _RecordingTspSmu()
    endpoint = ScpiListSmuEndpoint(smu) if dialect == "scpi" else smu
    adapter = ScpiTspBenchAdapter(
        _RecordingScpiSupply(),
        endpoint,
        smu_dialect=dialect,
        guarded_smu_channels={"F1": "smua", "F2": "smub", "F3": "smub", "F4": "smua"},
    )
    with pytest.raises(ValueError, match="cannot drive"):
        adapter.list_sweep_2d_guarded_smu("F2", [1.0], "F1", [1.0], **kwargs)
    assert smu.writes == []


def test_live_adapter_accepts_a_declared_hard_wired_source():
    smu = _RecordingTspSmu()
    adapter = ScpiTspBenchAdapter(
        _RecordingScpiSupply(),
        smu,
        smu_dialect="tsp",
        guarded_smu_channels={"F1": "smua", "F2": "smub", "F3": "smua"},
        lo_wired_returns={"F1": "F3"},
    )
    assert adapter.list_sweep_2d_guarded_smu(
        "F2", [1.0], "F1", [1.0], source_bias=("F3", 0.0)
    )
    with pytest.raises(ValueError, match="cannot drive"):
        adapter.list_sweep_2d_guarded_smu("F2", [1.0], "F1", [1.0], source_bias=("F3", 1.0))


@pytest.mark.parametrize("dialect", ["tsp", "scpi"])
@pytest.mark.parametrize("method", ["set_guarded_smu", "list_sweep_guarded_smu"])
def test_live_adapter_never_ignores_a_same_smu_return(dialect, method):
    smu = _RecordingTspSmu()
    endpoint = ScpiListSmuEndpoint(smu) if dialect == "scpi" else smu
    adapter = ScpiTspBenchAdapter(_RecordingScpiSupply(), endpoint, smu_dialect=dialect)
    args = ("F1", 0.5, 1e-3, True) if method == "set_guarded_smu" else ("F1", [0.5])
    with pytest.raises(ValueError, match="return_channel='F2'"):
        getattr(adapter, method)(*args, return_channel="F2")
    assert smu.writes == []


def test_simulated_backend_refuses_a_bias_its_model_cannot_apply(session):
    bench, runner = session
    resistor = replace(NFET, mux_addr=1)  # the simulated code 1 has no source terminal
    with pytest.raises(ValueError, match="cannot apply a source or body bias"):
        runner.sweep_2d(resistor, step_voltages_v=[1.0], sweep_voltages_v=[1.0], source_v=1.0)
    assert bench.active_guarded_smus() == {}


def test_cli_refuses_source_out_of_envelope_before_calibrating():
    err = io.StringIO()
    with redirect_stderr(err), redirect_stdout(io.StringIO()):
        code = cli.main(
            "sweep-list --simulate --mux-addr 2 --gate-channel F2 --source-channel F3 "
            "--source-voltage -0.5 --gate-voltages 1.0 --voltages 1.0 --deembed".split()
        )
    assert code == 1
    assert "terminal source (F3)" in err.getvalue()
