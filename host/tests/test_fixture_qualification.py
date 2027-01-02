# SPDX-License-Identifier: Apache-2.0
"""Tests for Step-0 Cold-COB Safety Screen and Day-1 cal_cob Fixture Qualification.

Covers:
  * Step-0 <= 20 mV / <= 1.0 mA cold impedance screening and immediate short abort
  * gf180mcu_fd_io upper diode_pd2nw_06v0 back-powering prevention and power ordering
  * Full Day-1 cal_cob.kicad_pcb qualification in Keithley 2636B (fA) and 2602B modes
  * Parity between cal_cob_pcb.py BOM resistor values and wsboard.safety constants
  * Fault injection:
      - COB VDD->GND & DVDD->GND shorts (wafer.space Run 1/2 power-short hazard)
      - Open GUARD / > 20 fA triaxial leakage on S4
      - 2-wire vs 4-wire 22 ohm Kelvin series mux Ron error
      - Reversed 71 - n mezzanine pin mating
  * Raw-socket :5025 SCPI (Keysight E36312A) + TSP (Keithley 2602B/2636B) wire adapter
  * CLI subcommands: `wsboard cold-check` and `wsboard qualify-fixture`
"""

from __future__ import annotations

import dataclasses
import importlib.util
import io
import json
import math
import re
import socket
import sys
import threading
from contextlib import redirect_stdout
from pathlib import Path

import pytest
from wsboard import (
    COLD_SCREEN_RAILS,
    BackPoweringError,
    Board,
    ColdCobSafetySequencer,
    ColdShortError,
    QuiescentCurrentError,
    SafetyInstrumentHooks,
    ScpiTspBenchAdapter,
    SimulatedCalCobBench,
    cli,
    parse_host_port,
    qualify_fixture,
)
from wsboard.safety import (
    CAL_COB_C4_4TP_100PF,
    CAL_COB_C5_F4_10PF,
    CAL_COB_JUMPER_BOXES,
    CAL_COB_MB_FORCE_LOOP_OHMS,
    CAL_COB_R1_50G_OHMS,
    CAL_COB_R2_MUX_OHMS,
    CAL_COB_R3_KELVIN_OHMS,
    CAL_COB_R4_MUX_OHMS,
    CAL_COB_R5_1G_OHMS,
    CAL_COB_R6_VPP_OHMS,
    CAL_COB_R7_VPROG_OHMS,
    CAL_COB_R8_PUMP_PULLUP_OHMS,
    CAL_COB_R9_QUIESCENT_OHMS,
    CAL_COB_R13_VDD_OHMS,
    CAL_COB_R14_VDDH1_OHMS,
    CAL_COB_R15_VDDH2_OHMS,
    CAL_COB_R16_VDDH3_OHMS,
    CAL_COB_R17_IREF_OHMS,
    CAL_COB_R18_VCLAMP_OHMS,
    CAL_COB_R19_SWD_NRST_OHMS,
    CAL_COB_S4_BASELINE_LEAKAGE_A,
    CAL_COB_V2_SLOT_ID,
)
from wsboard.sweeps import DutDescriptor, GuardedDutSweepRunner, MuxNotReadyError
from wsboard.transport import TransportTimeout

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main(list(argv))
    return code, out.getvalue()


def test_cal_cob_constants_stay_in_lockstep_with_pcb_generator():
    """Ensure wsboard qualification constants match scripts/cal_cob_pcb.py BOM."""
    scripts_dir = REPO_ROOT / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    spec = importlib.util.spec_from_file_location(
        "cal_cob_pcb_ref", scripts_dir / "cal_cob_pcb.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["cal_cob_pcb_ref"] = mod
    spec.loader.exec_module(mod)

    bom = {}
    for row in mod.build_bom_rows():
        for ref in row["Refs"].split(","):
            bom[ref.strip()] = row["Value"]

    chain = [row[0] for row in mod.R1_CHAIN]
    assert [bom[ref] for ref in chain] == ["10G"] * 5 and CAL_COB_R1_50G_OHMS == 5 * 10.0e9
    assert bom["R2"] == "22R" and CAL_COB_R2_MUX_OHMS == 22.0
    assert bom["R3"] == "1.000k_0.05%" and CAL_COB_R3_KELVIN_OHMS == 1000.0
    assert bom["R4"] == "22R" and CAL_COB_R4_MUX_OHMS == 22.0
    assert bom["R5"] == "1G" and CAL_COB_R5_1G_OHMS == 1.0e9
    assert bom["R6"] == "100k" and CAL_COB_R6_VPP_OHMS == 100.0e3
    assert bom["R7"] == "220R" and CAL_COB_R7_VPROG_OHMS == 220.0
    assert bom["R8"] == "100k" and CAL_COB_R8_PUMP_PULLUP_OHMS == 100.0e3
    assert bom["R9"] == "3.3k" and CAL_COB_R9_QUIESCENT_OHMS == 3.30e3
    assert bom["R13"] == "10.0k_0.1%" and CAL_COB_R13_VDD_OHMS == 10.0e3
    assert bom["R14"] == "10.0k_0.1%" and CAL_COB_R14_VDDH1_OHMS == 10.0e3
    assert bom["R15"] == "20.0k_0.1%" and CAL_COB_R15_VDDH2_OHMS == 20.0e3
    assert bom["R16"] == "49.9k_0.1%" and CAL_COB_R16_VDDH3_OHMS == 49.9e3
    assert bom["R17"] == "100.0k_0.1%" and CAL_COB_R17_IREF_OHMS == 100.0e3
    assert bom["R18"] == "10.00k_0.1%" and CAL_COB_R18_VCLAMP_OHMS == 10.0e3
    assert bom["R19"] == "10k" and CAL_COB_R19_SWD_NRST_OHMS == 10.0e3
    assert bom["C4"] == "100.0p_1%_C0G" and CAL_COB_C4_4TP_100PF == 100.0e-12
    assert bom["C5"] == "10.0p_1%_C0G" and CAL_COB_C5_F4_10PF == 10.0e-12
    assert bom["U1"] == "STM32G031G8U6"
    assert bom["Q1"] == "BSS138"
    assert bom["J1"] == "HC-PBB40C-70DP-0.4V-02"
    assert bom["J2"] == "SWD_1x05_THT"
    # D2/R21 (a relay-active LED on COIL_DRV1) were removed: it lit whenever the 100 Gohm standard was selected.
    assert bom["D1"] == "GREEN_SPI" and "D2" not in bom and "R21" not in bom
    boxes = {name: color.lower() for _ref, name, color, _y, _nets in mod.JUMPER_BOXES}
    assert boxes == dict(CAL_COB_JUMPER_BOXES)
    assert [bom[f"J{i}"] for i in range(3, 7)] == [
        f"{name}_{color.upper()}_2x04_THT" for name, color in boxes.items()
    ]
    assert not any(ref.startswith("K") for ref in bom)


def test_step0_cold_screen_envelope_validation_and_healthy_pass():
    bench = SimulatedCalCobBench()
    with pytest.raises(ValueError, match="exceeds 0.02 V"):
        ColdCobSafetySequencer(bench, probe_voltage_v=0.050)
    with pytest.raises(ValueError, match="exceeds 0.001 A"):
        ColdCobSafetySequencer(bench, compliance_a=5.0e-3)

    seq = ColdCobSafetySequencer(bench)
    report = seq.run_cold_check()
    assert report.passed is True
    assert report.aborted_rail is None
    assert tuple(s.rail for s in report.samples) == COLD_SCREEN_RAILS
    for sample in report.samples:
        assert sample.passed is True
        assert sample.forced_v <= 0.020
        assert abs(sample.measured_i_a) < 0.9e-3
        assert sample.r_shunt_ohms >= 500.0
        # Max power dissipated into any cold COB pin <= 20 mV * 1 mA = 20 uW
        assert abs(sample.measured_v * sample.measured_i_a) <= 20.0e-6


@pytest.mark.parametrize(
    ("shorted_rail", "short_ohms"),
    [("VDD", 12.0), ("DVDD", 0.8), ("VPP", 45.0)],
)
def test_fault_injection_cob_power_to_gnd_short_aborts_before_3v3_ramp(
    shorted_rail: str, short_ohms: float
):
    """Fault Injection: a Run 1/2 COB power-to-GND short aborts at <= 20 mV before 3.3 V."""
    bench = SimulatedCalCobBench(rail_shunt_ohms={shorted_rail: short_ohms})
    with bench.create_firmware_transport() as transport:
        board = Board(transport)
        seq = ColdCobSafetySequencer(bench)
        with pytest.raises(ColdShortError) as exc_info:
            seq.safe_power_up(board)

        err_report = exc_info.value.report
        assert err_report.passed is False
        assert err_report.aborted_rail == shorted_rail
        # Verify 3.3 V was NEVER applied and controller DIE_EN was never asserted high!
        assert bench.read_supply_rail("DVDD")[0] == 0.0
        assert bench.read_supply_rail("VDD")[0] == 0.0
        assert not board.power_on()
        assert True not in transport.hardware.writes("DIE_EN")
        assert seq.io_released is False

    # Also verify qualify_fixture produces a structured ABORTED scorecard without energizing 3.3 V
    q_report = qualify_fixture(
        bench=SimulatedCalCobBench(rail_shunt_ohms={shorted_rail: short_ohms})
    )
    assert q_report.passed is False
    assert q_report.aborted is True
    assert q_report.cold_check is not None
    # With R44 fitted, a VDD short appears at the first common-rail tap.
    assert q_report.cold_check.aborted_rail == ("DVDD" if shorted_rail == "VDD" else shorted_rail)
    assert q_report.checks[0].name == "step0_cold_screen"
    assert q_report.checks[0].status == "FAIL"


@pytest.mark.parametrize(
    ("shorted_rail", "short_ohms", "ext_enabled", "board_on", "limit_a", "expected_v"),
    [
        ("DVDD", 0.8, True, False, 0.020, 0.016),
        ("VDD", 0.8, True, False, 0.020, 0.016),
        ("DVDD", 0.8, False, True, 0.321, 0.040),
        ("VDD", 0.8, False, True, 0.321, 0.040),
        ("DVDD", 0.8, True, True, 0.020, 0.016),
        ("VDD", 0.8, True, True, 0.020, 0.016),
        ("DVDD", 0.0, True, False, 0.020, 2.0e-8),
        ("VDD", 0.0, True, False, 0.020, 2.0e-8),
        ("DVDD", 0.0, False, True, 0.321, 5.0e-8),
        ("VDD", 0.0, False, True, 0.321, 5.0e-8),
    ],
)
def test_fault_injection_one_rail_short_clamps_only_that_rail(
    shorted_rail: str,
    short_ohms: float,
    ext_enabled: bool,
    board_on: bool,
    limit_a: float,
    expected_v: float,
):
    """A shunt on one rail clamps only that rail, by its own shunt and by its external limit or
    the board default; the other rail stays at 3.3 V."""
    other = "VDD" if shorted_rail == "DVDD" else "DVDD"
    bench = SimulatedCalCobBench(rail_shunt_ohms={shorted_rail: short_ohms})
    bench.set_supply_rail(shorted_rail, 3.3, limit_a, ext_enabled)
    bench.set_supply_rail(other, 3.3, 0.123, ext_enabled)
    bench.on_board_die_enable(board_on)
    shorted_v, other_v = (
        (bench.effective_dvdd_v, bench.effective_vdd_v)
        if shorted_rail == "DVDD"
        else (bench.effective_vdd_v, bench.effective_dvdd_v)
    )
    assert shorted_v == pytest.approx(expected_v)
    assert bench.read_supply_rail(shorted_rail)[0] == pytest.approx(expected_v)
    assert other_v == pytest.approx(3.3)
    assert bench.read_supply_rail(other)[0] == pytest.approx(3.3)


def test_backpowering_prevention_and_strict_power_up_down_ordering():
    """Verify DVDD is energized first and powered down last, preventing diode_pd2nw_06v0 conduction."""
    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:
        board = Board(transport)
        seq = ColdCobSafetySequencer(bench)

        # Driving guarded SMUs or HV channels while cold MUST be refused by the sequencer
        with pytest.raises(BackPoweringError, match="diode_pd2nw_06v0"):
            seq.drive_guarded_smu("F1", 1.0, 1e-6, True)
        with pytest.raises(BackPoweringError, match="diode_pd2nw_06v0"):
            seq.drive_hv_channel("VPP", 16.0, 1e-3, True)
        assert bench.backpower_violations == []

        # Execute full safe power-up -> guarded & HV measurement -> safe power-down
        seq.safe_power_up(board)
        assert seq.io_released is True
        seq.drive_guarded_smu("F1", 1.0, 1e-6, True)
        seq.drive_hv_channel("VPP", 12.0, 0.5e-3, True)
        seq.safe_power_down(board)
        assert seq.io_released is False
        assert bench.backpower_violations == []

        # Audit exact chronological order of power-up and power-down transitions
        up_actions = [
            (e.action, e.target) for e in seq.sequence_log if e.phase == "power-up"
        ]
        assert up_actions == [
            ("ramp_supply", "DVDD"),
            ("ramp_supply", "VDD"),
            ("verify_quiescent", "DVDD+VDD"),
            ("release_controller_ios", "RP2350/Teensy"),
            ("unlock_smus", "F1..S4,HV"),
        ]

        down_actions = [
            (e.action, e.target) for e in seq.sequence_log if e.phase == "power-down"
        ]
        assert down_actions == [
            ("disable_hv_smus", "HV_RAILS"),
            ("disable_guarded_smus", "F1..S4,GUARD"),
            ("park_digital_ios", "CONTROLLER"),
            ("ramp_down_supply", "VDD"),
            ("ramp_down_supply", "DVDD"),
        ]

        # Confirm that bypassing the sequencer while cold IS caught by SimulatedCalCobBench's physics detector
        bench.set_guarded_smu("F2", 3.3, 1e-3, True)
        assert len(bench.backpower_violations) == 1
        assert "diode_pd2nw_06v0" in bench.backpower_violations[0]


def test_safety_instrument_hooks_and_quiescent_overcurrent_abort():
    # 1. SafetyInstrumentHooks blocks board.power_up() automatically on a shorted COB
    short_bench = SimulatedCalCobBench(rail_shunt_ohms={"VDD": 15.0})
    with short_bench.create_firmware_transport() as transport:
        seq = ColdCobSafetySequencer(short_bench)
        board = Board(transport, hooks=SafetyInstrumentHooks(seq))
        with pytest.raises(ColdShortError):
            board.power_up()
        assert not board.power_on()
        assert True not in transport.hardware.writes("DIE_EN")

    # 2. Quiescent I_DD limit abort shuts supplies straight back down to 0 V
    healthy_bench = SimulatedCalCobBench()
    with healthy_bench.create_firmware_transport() as transport:
        board = Board(transport)
        # R9 alone draws 1 mA at 3.3 V, above this deliberately tight cap.
        tight_seq = ColdCobSafetySequencer(
            healthy_bench, max_quiescent_current_a=0.50e-3
        )
        with pytest.raises(QuiescentCurrentError):
            tight_seq.safe_power_up(board)
        assert healthy_bench.read_supply_rail("DVDD")[0] == 0.0
        assert healthy_bench.read_supply_rail("VDD")[0] == 0.0
        assert not board.power_on()


@pytest.mark.parametrize("acquisition", ["qualification", "list"])
@pytest.mark.parametrize("settles", [True, False])
def test_sources_stay_parked_until_ready(monkeypatch, acquisition, settles):
    bench = SimulatedCalCobBench(auto_settle_relays=False, enforce_break_before_make=True)
    with bench.create_firmware_transport() as transport:
        board = Board(transport)
        die = bench.cal_cob_die
        assert die is not None
        read_ready = board.ready
        low_reads = []
        enabled_addresses = set()
        set_source = bench.set_guarded_smu

        def poll_ready():
            ready = read_ready()
            if not ready:
                low_reads.append(die.sel_addr)
                if settles:
                    die.advance_us(500)
            return ready

        def record_enable(channel, voltage_v, current_limit_a, enabled, **kwargs):
            if enabled:
                assert die.ready, f"enabled {channel} before ADDR={die.sel_addr} settled"
                enabled_addresses.add(die.sel_addr)
            return set_source(channel, voltage_v, current_limit_a, enabled, **kwargs)

        monkeypatch.setattr(board, "ready", poll_ready)
        monkeypatch.setattr(bench, "set_guarded_smu", record_enable)
        if acquisition == "qualification":
            report = qualify_fixture(board=board, bench=bench)
            assert report.passed is settles
            if settles:
                assert enabled_addresses == {510}
            else:
                assert report.aborted
                failure = next(c for c in report.checks if c.name == "guarded_select_ready")
                assert failure.status == "FAIL" and "510" in failure.measured and "READY" in failure.measured
                assert not enabled_addresses
                assert not board.power_on()
        else:
            seq = ColdCobSafetySequencer(bench)
            seq.safe_power_up(board)
            try:
                runner = GuardedDutSweepRunner(board, bench)
                dut = DutDescriptor(name="1k Kelvin", mux_addr=1)
                if settles:
                    runner.sweep_1d(dut, [0.0, 0.25])
                    assert enabled_addresses == {1}
                else:
                    with pytest.raises(MuxNotReadyError, match="READY"):
                        runner.sweep_1d(dut, [0.0, 0.25])
                    assert not enabled_addresses
            finally:
                seq.safe_power_down(board)
        assert len(low_reads) >= 2
        bench.verify_guarded_smus_parked()


@pytest.mark.parametrize("missing", [None, "SEL", "AUX", "AF", "EF"])
def test_qualification_exercises_each_wired_select_without_an_rf_responder(monkeypatch, missing):
    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:
        board = Board(transport)
        die = bench.cal_cob_die
        assert die is not None
        selects = []
        transfer = board.transfer

        def record_transfer(select, data):
            selects.append(select)
            return transfer(select, data)

        monkeypatch.setattr(board, "transfer", record_transfer)
        if missing:
            monkeypatch.delitem(die._SELECT_TO_IDX, missing)
        report = qualify_fixture(board=board, bench=bench)
        check_name = "cal_cob_identity" if missing == "AUX" else "spi_4cs_id_and_sha256_kat"
        check = next(c for c in report.checks if c.name == check_name)
        assert check.status == ("FAIL" if missing else "PASS")
        if not missing:
            assert report.passed
            assert set(selects) == {"SEL", "AUX", "AF", "EF"}


def test_r9_cold_signature_and_powered_mcu_current_are_checked_separately():
    for r9_ohms, expected in [(3299, "PASS"), (4700, "FAIL")]:
        report = qualify_fixture(r9_cold_ohms=r9_ohms)
        supply = next(c for c in report.checks if c.name == "dvdd_quiescent_r9_3k3")
        assert supply.status == expected
        assert f"{r9_ohms:.1f} ohm" in supply.measured
        # R44 also routes the 0.330 mA core signature through R41.
        assert "I_INA228=5.33" in supply.measured

    overloaded = SimulatedCalCobBench(mcu_run_current_a=0.025)
    report = qualify_fixture(bench=overloaded, r9_cold_ohms=3300)
    assert report.aborted and "exceeds 20.00 mA" in report.checks[0].detail
    assert overloaded.effective_dvdd_v == 0.0


def test_pump_open_overcurrent_aborts_before_program_sources(monkeypatch):
    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:
        board = Board(transport)
        current = bench._compute_dvdd_current_a

        def pump_current():
            return current() if transport.hardware.pump_shorted else 0.025

        monkeypatch.setattr(bench, "_compute_dvdd_current_a", pump_current)
        report = qualify_fixture(board=board, bench=bench)
        assert report.aborted and report.checks[-1].name == "dvdd_quiescent_r9_3k3"
        assert not board.power_on() and bench.effective_dvdd_v == 0.0


@pytest.mark.parametrize("identity", [(0x57, 0xA0), (0x00, CAL_COB_V2_SLOT_ID), None])
def test_coupon_identity_is_required_before_program_sources(monkeypatch, identity):
    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:
        board = Board(transport)

        def read_identity(address):
            if identity is None:
                raise TransportTimeout("coupon did not answer")
            return {0x22: identity[0], 0x23: identity[1]}[address]

        def forbid_write(*args):
            pytest.fail(f"wrote a coupon register before confirming identity: {args}")

        drive_hv = bench.set_hv_channel

        def record_hv(rail, voltage, limit, enabled):
            assert not enabled, f"enabled {rail} at {voltage} V before confirming identity"
            drive_hv(rail, voltage, limit, enabled)

        monkeypatch.setattr(board.aux, "read_register", read_identity)
        for block in (board.aux, board.antifuse, board.efuse):
            monkeypatch.setattr(block, "write_register", forbid_write)
        monkeypatch.setattr(bench, "set_hv_channel", record_hv)
        report = qualify_fixture(board=board, bench=bench)

        assert report.aborted and not report.passed
        assert report.cold_check.passed
        assert report.checks[-1].name == "cal_cob_identity"
        assert not board.power_on() and not bench.supplies["VDIE_BENCH"].enabled


def test_onboard_regulator_cannot_impersonate_j7_during_qualification():
    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:
        board = Board(transport)

        def confirm(step):
            if step.answer == "POWER":
                assert not board.leds_enabled()
                bench.j7_selected = False  # JP4 1-2: regulator powers Q1, J7 is open.
            return True

        report = qualify_fixture(board=board, bench=bench, confirm_step=confirm)
        assert report.cold_check.passed
        assert report.aborted and "J7 CH1 measured 0.000 mA" in report.checks[-1].detail
        assert not board.power_on() and not bench.supplies["VDIE_BENCH"].enabled
        assert not any(ch.enabled for ch in bench.hv_channels.values())


def test_live_qualification_requires_separate_cold_r9_evidence():
    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:
        board = Board(transport)
        with pytest.raises(ValueError, match="r9-cold-ohms"):
            qualify_fixture(board=board, bench=ScpiTspBenchAdapter(object(), object()))
        assert not board.power_on()


def test_guarded_samples_are_taken_with_leds_dark():
    bench = SimulatedCalCobBench()
    transport = bench.create_firmware_transport()
    board = Board(transport)
    samples = []
    cal_cob = bench.cal_cob_die
    assert cal_cob is not None
    original = bench.measure_guarded_smu

    def recording(channel, *args, **kwargs):
        all_board_leds_on = any(
            bool(transport.hardware.level(sig))
            for sig in ("LED_EN", "STATUS_LED", "LID_LED", "CLK_LED", "SPI_LED", "FAULT_LED")
        )
        samples.append(
            (
                channel,
                all_board_leds_on,
                cal_cob.led_act_level,
                bench.jumper_box,
            )
        )
        return original(channel, *args, **kwargs)

    bench.measure_guarded_smu = recording
    try:
        report = qualify_fixture(board=board, bench=bench, smu_mode="2636b")
    finally:
        transport.close()
    assert report.passed is True and report.pass_count == 16
    assert samples, "no guarded sample was taken"
    assert all(not any_led_on and pb8 for _, any_led_on, pb8, _ in samples), samples
    assert {channel for channel, _, _, box in samples if box is None} == {"S4", "F4", "F1", "F2"}


def test_coil_contact_cuts_both_program_sources_during_a_blocking_gate(monkeypatch):
    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:
        board = Board(transport)
        sequencer = ColdCobSafetySequencer(bench)
        sequencer.safe_power_up(board)
        try:
            for path in ("VPP", "VPROG"):
                sequencer.drive_hv_channel(path, 1.0, 0.01, True)
                board.hv_arm(path)
                assert bench.measure_hv_channel(path)[1] > 0

            def open_lid_during_gate():
                transport.hardware.inputs["LID_CLOSED_N"] = True
                transport.hardware.lid_coil_contact_closed = False
                for path in ("VPP", "VPROG"):
                    assert transport.hardware.hv_armed[path]
                    assert not transport.hardware.hv_relays_energized[path]
                    assert bench.measure_hv_channel(path)[1] == 0
                return 0

            monkeypatch.setattr(bench, "current_ro_edge_count", open_lid_during_gate)
            assert board.ring_oscillator(60_000).count == 0
            assert not any(board.hv_state().values())
        finally:
            sequencer.safe_power_down(board)


def test_healthy_cal_cob_qualification_passes_in_2636b_and_2602b_modes():
    # Full TRS-RenTelco Keithley 2636B fA qualification mode
    rep_2636 = qualify_fixture(smu_mode="2636b")
    assert rep_2636.passed is True
    assert rep_2636.aborted is False
    assert rep_2636.fail_count == 0
    assert rep_2636.skip_count == 0
    assert rep_2636.pass_count == 16

    by_name = {c.name: c for c in rep_2636.checks}
    assert "1.000 pA" in by_name["picoamp_50g_r1_1pa_at_50mv"].measured
    assert "3.50 fA" in by_name["guarded_open_s4_leakage_floor"].measured
    assert "4.50 fA" in by_name["guarded_c5_10pf_f4_dc_insulation"].measured
    assert "SLOT=0xC2" in by_name["spi_4cs_id_and_sha256_kat"].measured
    assert "R_meas=1000.00 ohm (2-wire=1044.07 ohm)" in by_name["kelvin_4wire_r2_r3_r4"].measured
    assert by_name["kelvin_short"].status == "PASS"
    assert by_name["reference_nmos_q1"].status == "PASS"

    # Markdown and JSON serialization round-trip cleanly
    md = rep_2636.to_markdown()
    assert "Fixture Qualification Scorecard: **PASS**" in md
    parsed = json.loads(rep_2636.to_json())
    assert parsed["passed"] is True
    assert parsed["summary"] == {"pass": 16, "fail": 0, "skip": 0, "total": 16}

    # Pre-silicon Keithley 2602B-only mode
    rep_2602 = qualify_fixture(smu_mode="2602b")
    assert rep_2602.passed is True
    assert rep_2602.fail_count == 0
    assert rep_2602.skip_count == 3
    assert rep_2602.pass_count == 13
    by_name_2602 = {c.name: c for c in rep_2602.checks}
    assert by_name_2602["picoamp_50g_r1_1pa_at_50mv"].status == "SKIP"


def test_fault_injection_open_guard_or_triaxial_leak_above_20fa_on_s4():
    """Fault Injection: floating GUARD ring or >20 fA triaxial leak fails S4 check."""
    for fault_bench in (
        SimulatedCalCobBench(open_guard=True),
        SimulatedCalCobBench(s4_extra_leakage_a=25.0e-15),
    ):
        report = qualify_fixture(bench=fault_bench, smu_mode="2636b")
        assert report.passed is False
        assert report.aborted is False
        by_name = {c.name: c for c in report.checks}
        assert by_name["guarded_open_s4_leakage_floor"].status == "FAIL"
        assert by_name["safe_power_down_zero_backpower"].status == "PASS"


def test_fault_injection_two_wire_vs_four_wire_22_ohm_kelvin_lead_error():
    """Fault Injection: 2-wire sense reads 1044.07 ohm (+4.4% mux+reed Ron error) and fails."""
    report = qualify_fixture(smu_mode="2636b", kelvin_four_wire=False)
    assert report.passed is False
    by_name = {c.name: c for c in report.checks}
    kelvin = by_name["kelvin_4wire_r2_r3_r4"]
    assert kelvin.status == "FAIL"
    assert "R_meas=1044.07 ohm" in kelvin.measured
    # Every other unrelated check on the healthy coupon still passes
    other_fails = [c.name for c in report.checks if c.status == "FAIL" and c.name != kelvin.name]
    assert other_fails == []


@pytest.mark.parametrize("channel", ["S1", "S2"])
@pytest.mark.parametrize(
    ("box", "expected_a"), [("SHORT", 1e-3), ("1K", CAL_COB_S4_BASELINE_LEAKAGE_A)]
)
def test_kelvin_sense_channels_only_draw_leakage_on_1k(channel, box, expected_a):
    bench = SimulatedCalCobBench(jumper_box=box)
    with bench.create_firmware_transport():
        bench.set_guarded_smu(channel, 0.1, 1e-3, True)
        assert bench.measure_guarded_smu(channel).current_a == expected_a


@pytest.mark.parametrize(
    ("box", "loop_ohms", "sense_ohms"),
    [("SHORT", 0.0702, 0.0002), ("1K", 1044.07, 1000.0)],
)
@pytest.mark.parametrize(
    ("hi", "lo", "four_wire"),
    [("S1", "S3", False), ("S1", "S2", True), ("S2", "S1", True)],
)
def test_kelvin_auto_sense_requires_the_s1_s2_pair(
    box, loop_ohms, sense_ohms, hi, lo, four_wire
):
    bench = SimulatedCalCobBench(jumper_box=box)
    with bench.create_firmware_transport():
        bench.set_guarded_smu("F2", 0.01, 1e-3, True)
        # Both loops reach compliance, so the voltage drop follows the limited current.
        bench.set_guarded_smu("F1", 0.1, 50e-6, True, return_channel="F2")
        sample = bench.measure_guarded_smu(
            "F1", sense_hi_channel=hi, sense_lo_channel=lo
        )
    assert sample.four_wire_sense is four_wire
    assert sample.current_a == 50e-6
    expected_ohms = sense_ohms if four_wire else loop_ohms
    assert sample.sensed_v == pytest.approx(0.01 + 50e-6 * expected_ohms, abs=1e-12)


def test_fault_injection_reversed_71_minus_n_mezzanine_pin_mating():
    """Un-mirrored mating opens the VDDH signature before the 3.3 V ramp."""
    bench = SimulatedCalCobBench(reversed_pin_mating=True)
    with bench.create_firmware_transport() as transport:
        report = qualify_fixture(board=Board(transport), bench=bench, smu_mode="2636b")
        assert not report.passed and report.aborted
        assert report.cold_check.aborted_rail == "VDDH_I"
        assert True not in transport.hardware.writes("DIE_EN")


def test_cal_cob_v2_native_ready_handshake_and_2d_nmos_sweep(monkeypatch):
    """Verify native C++17 READY timing and GuardedDutSweepRunner on the NMOS box."""
    # 1. READY stays low for the settle interval after a changed selection
    bbm_bench = SimulatedCalCobBench(auto_settle_relays=False, enforce_break_before_make=True)
    bbm_transport = bbm_bench.create_firmware_transport()
    bbm_board = Board(bbm_transport)
    try:
        ColdCobSafetySequencer(bbm_bench).safe_power_up(bbm_board)
        die = bbm_bench.cal_cob_die
        assert die is not None
        assert bbm_board.ready() is True
        for count, addr in enumerate((1, 511), start=1):
            bbm_board.select_register.commit(addr=addr, meas_en=True, ro_en=False, ro_read=False)
            assert bbm_board.ready() is False
            die.advance_us(2499)
            assert bbm_board.ready() is False
            die.advance_us(1)
            assert bbm_board.ready() is True
            assert die.select_change_count == count
        ColdCobSafetySequencer(bbm_bench).safe_power_down(bbm_board)
    finally:
        bbm_transport.close()

    # 2. Full GuardedDutSweepRunner 2D (V_G x V_D) sweep on box NMOS with no-shunt Open + box SHORT de-embedding
    sweep_bench = SimulatedCalCobBench(enforce_break_before_make=True)
    sweep_transport = sweep_bench.create_firmware_transport()
    sweep_board = Board(sweep_transport)
    try:
        ColdCobSafetySequencer(sweep_bench).safe_power_up(sweep_board)
        cal_cob = sweep_bench.cal_cob_die
        assert cal_cob is not None
        measure = sweep_bench.measure_guarded_smu
        sampled_addresses = set()

        def dark_sample(*args, **kwargs):
            for sig in ("LED_EN", "STATUS_LED", "LID_LED", "CLK_LED", "SPI_LED", "FAULT_LED"):
                assert not sweep_transport.hardware.level(sig), sig
            assert cal_cob.led_act_level
            sampled_addresses.add(cal_cob.sel_addr)
            return measure(*args, **kwargs)

        monkeypatch.setattr(sweep_bench, "measure_guarded_smu", dark_sample)
        sweep_board.aux.write_register(0x30, 0x31)  # enable RO_OUT before sweep to verify quiet_digital freeze
        runner = GuardedDutSweepRunner(sweep_board, sweep_bench, verify_mux_readback=True)
        vds_grid = [0.0, 0.25, 0.50, 1.00]
        vgs_grid = [0.0, 1.50, 2.50]

        sweep_board.set_leds(True)
        open_cal = runner.capture_open_calibration(
            vds_grid,
            channel="F1",
            gate_channel="F2",
            step_voltages_v=vgs_grid,
            four_wire_sense=True,
        )
        sweep_board.set_leds(True)
        sweep_bench.jumper_box = "SHORT"
        short_cal = runner.capture_short_calibration(
            [-0.0002, -0.0001, 0.0001, 0.0002],
            channel="F1",
            return_channel="F2",
            sense_hi_channel="S1",
            sense_lo_channel="S2",
            four_wire_sense=True,
        )
        assert short_cal.r_short_2wire_ohms == pytest.approx(0.0702, rel=1e-2)
        assert short_cal.r_short_4wire_ohms == pytest.approx(0.0002, abs=1e-4)

        sweep_board.set_leds(True)
        high_z = DutDescriptor(name="cal_cob_50g", mux_addr=2, voltage_domain="06v0", force_channel="F1")
        sweep_bench.jumper_box = None
        runner.sweep_1d(high_z, [0.0, 0.01])
        sweep_bench.jumper_box = "NMOS"

        q1_dut = DutDescriptor(
            name="cal_cob_q1_bss138",
            mux_addr=256,
            voltage_domain="06v0",
            force_channel="F1",
            gate_channel="F2",
            four_wire_sense=True,
        )
        sweep_board.set_leds(True)
        res = runner.sweep_2d(
            q1_dut,
            step_voltages_v=vgs_grid,
            sweep_voltages_v=vds_grid,
            open_cal=open_cal,
            short_cal=short_cal,
        )
        assert res.slot == "cal_cob"
        assert res.slot_id_raw == CAL_COB_V2_SLOT_ID
        assert res.slot_id_hex == "0xC2"
        assert res.clock_stopped_during_sweep is True
        assert res.ro_disabled_during_sweep is True
        assert len(res.points_2d) == 12
        assert {2, 256, 510, 511} <= sampled_addresses
        # At Vds=1.0 V: Id(Vgs=0) < 50 pA < Id(Vgs=1.5 V) < Id(Vgs=2.5 V)
        id_vg0 = res.points_2d[3].i_corr_a
        id_vg15 = res.points_2d[7].i_corr_a
        id_vg25 = res.points_2d[11].i_corr_a
        # The open calibration removes the 20 pA through the 50 Gohm standard, which is always across the drain.
        assert abs(id_vg0) < 50.0e-12
        assert 50.0e-6 < id_vg15 < id_vg25
        assert sweep_bench.hot_switch_violations == []
        assert sweep_bench.backpower_violations == []
        # Confirm quiet_digital restored RO_CTRL (0x30) after sweep
        assert sweep_board.aux.read_register(0x30) == 0x31
    finally:
        sweep_transport.close()


class _MockTcpInstrumentServer:
    """Ephemeral localhost TCP `:5025`-style server recording SCPI or TSP lines."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self.received: list[str] = []
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(4)
        self.port = self._srv.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    @property
    def address(self) -> str:
        return f"127.0.0.1:{self.port}"

    def __enter__(self) -> _MockTcpInstrumentServer:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        try:
            self._srv.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)

    def _serve(self) -> None:
        self._srv.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with conn:
                reader = conn.makefile("r", encoding="ascii", newline="\n")
                for raw in reader:
                    line = raw.strip()
                    if not line:
                        continue
                    self.received.append(line)
                    reply = self._handler(line)
                    if reply is not None:
                        conn.sendall((reply + "\n").encode("ascii"))


def test_scpi_tsp_raw_socket_5025_adapter_and_cli_commands(tmp_path: Path, capsys, monkeypatch, recording_port, link):
    assert parse_host_port("192.168.1.50") == ("192.168.1.50", 5025)
    assert parse_host_port("127.0.0.1:15025") == ("127.0.0.1", 15025)

    scpi_state = {"ch": 1, "volt": {1: 0.0, 2: 0.0, 3: 0.0}, "out": {1: False, 2: False, 3: False}}

    def scpi_handler(cmd: str) -> str | None:
        if cmd.startswith("INST:NSEL"):
            scpi_state["ch"] = int(cmd.split()[1])
            return None
        if cmd.startswith("VOLT "):
            scpi_state["volt"][scpi_state["ch"]] = float(cmd.split()[1])
            return None
        if cmd.startswith("OUTP "):
            scpi_state["out"][scpi_state["ch"]] = cmd.split()[1] == "ON"
            return None
        if cmd == "OUTP?":
            return str(int(scpi_state["out"][scpi_state["ch"]]))
        if cmd == "MEAS:VOLT?":
            ch = scpi_state["ch"]
            v = scpi_state["volt"][ch] if scpi_state["out"][ch] else 0.0
            return f"{v:.6f}"
        if cmd == "MEAS:CURR?":
            ch = scpi_state["ch"]
            return "0.001002" if (ch == 1 and scpi_state["out"][1]) else "0.000000"
        return None

    tsp_level = {"smua": 0.0, "smub": 0.0}

    tsp_on = {"smua": False, "smub": False}

    def tsp_handler(cmd: str) -> str | None:
        for smu in ("smua", "smub"):
            if cmd == f"print({smu}.source.output)":
                return str(int(tsp_on[smu]))
            if cmd == f"print({smu}.source.levelv)":
                return str(tsp_level[smu])
            if cmd.startswith(f"{smu}.source.output ="):
                tsp_on[smu] = cmd.endswith(".OUTPUT_ON")
            if cmd.startswith(f"{smu}.source.levelv ="):
                tsp_level[smu] = float(cmd.split("=")[1].strip())
                return None
        if "measure.iv()" in cmd:
            smu = "smua" if "smua" in cmd else "smub"
            v = tsp_level[smu]
            # Healthy 100 kohm cold / HV response (200 nA at 20 mV -> R = 100 kohm >= 500 ohm)
            return f"{v / 100.0e3:.9e}, {v:.6f}"
        if "source.compliance" in cmd:
            return "false"
        return None

    with _MockTcpInstrumentServer(scpi_handler) as scpi_srv, _MockTcpInstrumentServer(
        tsp_handler
    ) as tsp_srv:
        monkeypatch.setattr(cli.sys, "stdin", io.StringIO("\n".join(("SILICON", *COLD_SCREEN_RAILS)) + "\n"))
        recording_port(link)
        code, out = _run_cli(
            "--port", "recording", "cold-check",
            "--format",
            "json",
            "--scpi-supply",
            scpi_srv.address,
            "--tsp-smu",
            tsp_srv.address,
        )
        assert code == 0
        payload = json.loads(out)
        assert payload["passed"] is True
        assert len(payload["samples"]) == len(COLD_SCREEN_RAILS)
        assert any("smua.source.limiti = 1.000000e-03" in ln for ln in tsp_srv.received)
        assert any("smua.source.levelv = 0.020000" in ln for ln in tsp_srv.received)
        assert any("INST:NSEL 1" in ln for ln in scpi_srv.received)

        # Also test 4-wire Kelvin SENSE_REMOTE command emission via ScpiTspBenchAdapter
        adapter = ScpiTspBenchAdapter.from_addresses(scpi_srv.address, tsp_srv.address)
        adapter.set_guarded_smu(
            "F2", 0.5, 1e-3, True, four_wire_sense=True, return_channel="F3"
        )
        sample = adapter.measure_guarded_smu("F2", four_wire_sense=True)
        adapter.park_all_outputs()
        adapter.scpi.close()
        adapter.tsp.close()
        assert sample.four_wire_sense is True
        assert any("smua.sense = smua.SENSE_REMOTE" in ln for ln in tsp_srv.received)

    # Offline CLI subcommands: cold-check & qualify-fixture (2636b, 2602b, output file, failure exit code)
    code, txt = _run_cli("cold-check")
    assert code == 0 and "cold-check PASS" in txt

    scorecard_file = tmp_path / "cal_cob_scorecard.json"
    code, js = _run_cli(
        "qualify-fixture",
        "--smu-mode",
        "2636b",
        "--r9-cold-ohms",
        "3297",
        "--format",
        "json",
        "--output",
        str(scorecard_file),
    )
    assert code == 0
    assert scorecard_file.is_file()
    saved = json.loads(scorecard_file.read_text(encoding="utf-8"))
    assert saved["passed"] is True
    assert any("3297.0 ohm (supplied)" in c["measured"] for c in saved["checks"])

    # Two-wire Kelvin error via CLI exits with code 1 while still printing the scorecard
    code, fail_md = _run_cli("qualify-fixture", "--two-wire-kelvin")
    assert code == 1
    assert "Fixture Qualification Scorecard: **FAIL**" in fail_md
    assert "kelvin_4wire_r2_r3_r4" in fail_md

    # Mismatched single live-instrument flag returns clean error exit 1
    assert cli.main(["cold-check", "--scpi-supply", "127.0.0.1:5025"]) == 1
    assert "both --scpi-supply and --tsp-smu" in capsys.readouterr().err


def test_operator_prompts_cover_each_shunt_move_without_moving_cables():
    """2602B mode: three shunt moves, one cabling, sources off at every prompt."""
    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:
        board = Board(transport)
        steps = []

        def confirm(step):
            assert bench.active_guarded_smus() == {}
            steps.append(step)
            return True

        report = qualify_fixture(board=board, bench=bench, smu_mode="2602b", confirm_step=confirm)
    assert report.passed
    fixed = [step for step in steps if step.smu_channels]
    assert [step.box for step in fixed] == [None, "SHORT", "1K", "NMOS"]
    assert len({step.cabling for step in fixed}) == 1
    assert "four yellow in box 1K, none in any other box" in fixed[2].instruction


def test_declined_prompt_or_open_lid_stops_with_sources_off():
    for lid_open in (False, True):
        bench = SimulatedCalCobBench()
        with bench.create_firmware_transport() as transport:
            board = Board(transport)
            prompts = []

            def confirm(step):
                prompts.append(step.box)
                transport.hardware.inputs["LID_CLOSED_N"] = lid_open and step.box == "1K"
                return lid_open or step.box != "1K"

            report = qualify_fixture(board=board, bench=bench, smu_mode="2602b", confirm_step=confirm)
            assert report.aborted and not report.passed
            assert not board.power_on()
        shunt_prompts = prompts[prompts.index("SHORT") :]
        assert shunt_prompts == ["SHORT", *["1K"] * (3 if lid_open else 1)]
        failure = next(c for c in report.checks if c.name == "fixture_setup_confirmed")
        assert ("lid still open" if lid_open else "did not confirm") in failure.measured


@pytest.mark.parametrize(
    ("fitted", "failed"),
    [
        (None, {"kelvin_short", "kelvin_4wire_r2_r3_r4", "reference_nmos_q1"}),
        ("SHORT", {"high_z_50g_r1_20pa_at_1v", "kelvin_4wire_r2_r3_r4", "reference_nmos_q1"}),
        ("1K", {"kelvin_short", "reference_nmos_q1"}),
        ("100PF", {"kelvin_short", "kelvin_4wire_r2_r3_r4", "reference_nmos_q1"}),
        ("NMOS", {"kelvin_short", "kelvin_4wire_r2_r3_r4"}),
    ],
)
def test_shunts_left_in_one_box_fail_the_checks_for_the_others(fitted, failed):
    """The operator confirms every prompt but never moves the shunts."""
    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:

        def confirm(_step):
            bench.jumper_box = fitted
            return True

        report = qualify_fixture(
            board=Board(transport), bench=bench, smu_mode="2602b", confirm_step=confirm
        )
    assert not report.passed
    assert failed <= {c.name for c in report.checks if c.status == "FAIL"}


class _PatchPanelBench(SimulatedCalCobBench):
    """Tracks which physical line each SMU lead is on, as set by the confirmed prompts."""

    SMU_FOR_HV = {"VPP": "smua", "VPROG": "smub"}

    def __init__(self, *, guard_lead: bool = True, **kwargs) -> None:
        super().__init__(**kwargs)
        self.guard_lead = guard_lead
        self.leads: dict[str, str] = {}
        self.energized: list[tuple[str, str]] = []

    def patch(self, step) -> bool:
        assert self.active_guarded_smus() == {}
        assert not any(ch.enabled for ch in self.hv_channels.values())
        if step.smu_channels:
            # Force leads only: SENSE leads share their channel's SMU.
            self.leads = {}
            for line, smu in step.smu_channels:
                self.leads.setdefault(smu, line)
            self.open_guard = not (self.guard_lead and "guard jack J28" in step.cabling)
        elif step.answer == "POWER":
            self.leads = {}
        else:
            smu = self.SMU_FOR_HV.get(step.answer, "smua")
            self.leads = {smu: step.answer}
        return True

    def _require(self, smu: str, line: str) -> None:
        assert self.leads.get(smu) == line, f"{smu} drives {self.leads.get(smu)}, software expects {line}"
        self.energized.append((smu, line))

    def cold_probe_rail(self, rail, voltage_v, compliance_a):
        self._require(self.SMU_FOR_HV.get(rail, "smua"), rail)
        return super().cold_probe_rail(rail, voltage_v, compliance_a)

    def set_hv_channel(self, rail, voltage_v, current_limit_a, enabled):
        if enabled and rail in self.SMU_FOR_HV:
            self._require(self.SMU_FOR_HV[rail], rail)
        super().set_hv_channel(rail, voltage_v, current_limit_a, enabled)

    def set_guarded_smu(self, channel, voltage_v, current_limit_a, enabled, **kwargs):
        if enabled:
            smu = "smub" if channel in ("F2", "F4") else "smua"
            self._require(smu, channel)
        super().set_guarded_smu(channel, voltage_v, current_limit_a, enabled, **kwargs)


def _run_patched(bench, smu_mode):
    with bench.create_firmware_transport() as transport:
        return qualify_fixture(
            board=Board(transport), bench=bench, smu_mode=smu_mode, confirm_step=bench.patch
        )


@pytest.mark.parametrize("smu_mode", ["2602b", "2636b"])
def test_every_enabled_output_lands_on_the_physically_cabled_line(smu_mode):
    bench = _PatchPanelBench()
    report = _run_patched(bench, smu_mode)
    assert report.passed, report.to_markdown()
    assert {line for _, line in bench.energized} >= set(COLD_SCREEN_RAILS) | {"VPP", "VPROG", "F1", "F2"}


def test_floating_coupon_guard_ring_fails_the_witness_with_cable_shields_driven():
    report = _run_patched(_PatchPanelBench(guard_lead=False), "2636b")
    failed = {c.name for c in report.checks if c.status == "FAIL"}
    assert "guarded_open_s4_leakage_floor" in failed


def test_open_50g_chain_with_meter_offset_fails():
    class OffsetOpenChain(SimulatedCalCobBench):
        def measure_guarded_smu(self, channel, **kwargs):
            sample = super().measure_guarded_smu(channel, **kwargs)
            if channel == "F1" and self.jumper_box is None:
                return dataclasses.replace(sample, current_a=20.0e-12)
            return sample

    bench = OffsetOpenChain()
    with bench.create_firmware_transport() as transport:
        report = qualify_fixture(board=Board(transport), bench=bench, smu_mode="2602b")
    check = next(c for c in report.checks if c.name == "high_z_50g_r1_20pa_at_1v")
    assert check.status == "FAIL", check.measured


@pytest.mark.parametrize(("extra_ohms", "passes"), [(0.2, True), (2.0, False)])
def test_short_two_wire_limit_includes_the_motherboard_force_tracks(extra_ohms, passes):
    bench = SimulatedCalCobBench(force_loop_ohms=CAL_COB_MB_FORCE_LOOP_OHMS + extra_ohms)
    with bench.create_firmware_transport() as transport:
        report = qualify_fixture(board=Board(transport), bench=bench, smu_mode="2602b")
    check = next(c for c in report.checks if c.name == "kelvin_short")
    assert (check.status == "PASS") is passes, check.measured


def test_motherboard_force_loop_constant_matches_the_layout():
    text = (REPO_ROOT / "board" / "board.kicad_pcb").read_text(encoding="utf-8")
    nets = dict(re.findall(r'^\s*\(net (\d+) "([^"]*)"\)', text, re.M))
    ohms = 0.0
    for block in re.findall(r"\(segment\b(.*?\(net [^)]*\))", text, re.S):
        net = re.search(r'\(net "?([^")]*)"?\)', block).group(1)
        if nets.get(net, net).lstrip("/") not in ("F1", "F2"):
            continue
        x1, y1 = map(float, re.search(r"\(start ([-\d.]+) ([-\d.]+)\)", block).groups())
        x2, y2 = map(float, re.search(r"\(end ([-\d.]+) ([-\d.]+)\)", block).groups())
        width = float(re.search(r"\(width ([\d.]+)\)", block).group(1))
        layer = re.search(r'\(layer "([^"]+)"\)', block).group(1)
        thickness = float(re.search(rf'\(layer "{layer}"[^()]*(?:\([^()]*\)[^()]*)*?\(thickness ([\d.]+)\)', text).group(1))
        ohms += 1.724e-8 * math.hypot(x2 - x1, y2 - y1) * 1e-3 / (width * 1e-3 * thickness * 1e-3)
    assert ohms == pytest.approx(CAL_COB_MB_FORCE_LOOP_OHMS, abs=0.01)


def test_live_instruments_without_a_physical_controller_enable_no_output(capsys):
    with _MockTcpInstrumentServer(lambda _c: None) as scpi, _MockTcpInstrumentServer(lambda _c: None) as tsp:
        code, _ = _run_cli(
            "qualify-fixture", "--r9-cold-ohms", "3300",
            "--scpi-supply", scpi.address, "--tsp-smu", tsp.address,
        )
    assert code == 1
    assert "physical controller" in capsys.readouterr().err
    assert not [ln for ln in scpi.received + tsp.received if "OUTP ON" in ln or "OUTPUT_ON" in ln]


def test_serial_controller_requires_live_meters_before_actuation(recording_port, link, capsys):
    requests = recording_port(link)
    code, _ = _run_cli("--port", "recording", "qualify-fixture", "--r9-cold-ohms", "3300")
    assert code == 1 and "both live instrument addresses" in capsys.readouterr().err
    assert requests == ["*IDN?"]
    board = Board(cli.SerialTransport("recording"), check_version=False)
    with pytest.raises(ValueError, match="physical controller"):
        qualify_fixture(board=board)
    assert requests == ["*IDN?"]


def test_offset_cancels_on_b_with_guard_driven_at_both_polarities(monkeypatch):
    bench = SimulatedCalCobBench()
    measure = bench.measure_guarded_smu
    levels = []

    def with_offset(channel, **kwargs):
        sample = measure(channel, **kwargs)
        if channel == "F2" and bench.jumper_box is None:
            a = bench.guarded_smus["F1"]
            assert a.enabled and a.guard_enabled and a.voltage_v == sample.forced_v
            levels.append(a.voltage_v)
            return dataclasses.replace(sample, current_a=sample.current_a + 90e-12)
        return sample

    monkeypatch.setattr(bench, "measure_guarded_smu", with_offset)
    report = qualify_fixture(bench=bench, smu_mode="2602b")
    assert report.passed, report.to_markdown()
    assert levels == [1, -1]
    assert "1.0000 nA" in next(c.measured for c in report.checks if c.name == "antifuse_1g_r5")


def test_failed_power_interlock_blocks_reversal_and_parks_both_sources(monkeypatch):
    bench = SimulatedCalCobBench()
    measure = bench.measure_guarded_smu
    drive = bench.set_guarded_smu
    attempts = []

    def collapse_after_read(channel, **kwargs):
        sample = measure(channel, **kwargs)
        if channel == "F1" and sample.forced_v == 1:
            # J7 remains at 3.3 V while downstream DVDD falls to 50 mV.
            bench.rail_shunt_ohms["DVDD"] = 1
            assert bench.read_supply_rail("VDIE_BENCH")[0] == 3.3
        return sample

    def record(channel, voltage, limit, enabled, **kwargs):
        if enabled:
            attempts.append((channel, voltage))
        drive(channel, voltage, limit, enabled, **kwargs)

    monkeypatch.setattr(bench, "measure_guarded_smu", collapse_after_read)
    monkeypatch.setattr(bench, "set_guarded_smu", record)
    report = qualify_fixture(bench=bench, smu_mode="2602b")
    assert report.aborted and any(c.name == "die_power_interlock" for c in report.checks)
    assert attempts == [("F1", 1), ("F2", 1)]
    assert bench.active_guarded_smus() == {} and bench.read_supply_rail("VDIE_BENCH")[0] == 0


@pytest.mark.parametrize("fault", [None, "coupon_short", "mated_short", "J33_cold", "J34_cold"])
def test_relay_probe_points_distinguish_open_source_grounded_jack_and_coupon(fault):
    # Resolve the *instructed probe point*, independently of the rail requested by software.
    # K2 NC grounds its common, J33 is NO. K3 NC grounds J34 behind the 10k R50.
    class Contacts(_PatchPanelBench):
        def patch(self, step):
            self.cabling = step.cabling
            if step.name == "power-up":
                assert "J7 pin 1" in step.cabling and "JP4 pins 2-3" in step.cabling
                assert "CH2 and CH3 disconnected" in step.cabling
            if step.name.startswith("powered"):
                assert self.effective_dvdd_v == pytest.approx(3.3)
                assert ("J32 centre" if step.answer == "VPP" else "J33 centre") in step.cabling
            return super().patch(step)

        def set_supply_rail(self, rail, voltage_v, current_limit_a, enabled):
            if enabled:
                assert rail == "VDIE_BENCH"  # R44 already joins DVDD and VDD.
            super().set_supply_rail(rail, voltage_v, current_limit_a, enabled)
            if enabled:
                assert self.effective_dvdd_v == self.effective_vdd_v == 0  # Q1 off

        def cold_probe_rail(self, rail, voltage_v, compliance_a):
            if rail not in ("VPROG", "VPP", "PUMP_OUT"):
                return super().cold_probe_rail(rail, voltage_v, compliance_a)
            assert not any(self._transport.hardware.hv_relays_energized.values())
            assert self._transport.hardware.pump_shorted
            if rail == "VPROG":
                assert "unmated coupon R7 pad 1" in self.cabling and "J2 pin 3" in self.cabling
                resistance = {"coupon_short": 0.1, "J33_cold": math.inf}.get(fault, 220)
            elif rail == "PUMP_OUT":
                assert "R50 pad 1" in self.cabling and "J1 pin 20" in self.cabling
                resistance = 0.1 if fault == "J34_cold" else 1 / (1 / 10000.1 + 1 / 102000)
            else:
                assert "R45 pad 1" in self.cabling and "J1 pin 11" in self.cabling
                resistance = 1 / (1 / 10000.1 + 1 / 100000)
            if voltage_v / resistance >= compliance_a:
                return compliance_a * resistance, compliance_a, True
            return voltage_v, voltage_v / resistance, False

        def measure_hv_channel(self, rail):
            if fault == "mated_short" and rail == "VPROG" and self._transport.hardware.hv_relays_energized[rail]:
                # A solder bridge on K2 common behind the 1-ohm series resistor.
                return 0.0011, 0.001
            return super().measure_hv_channel(rail)

        def set_hv_channel(self, rail, voltage_v, current_limit_a, enabled):
            if fault and enabled and rail == "VPROG":
                assert abs(voltage_v) <= 0.020
            super().set_hv_channel(rail, voltage_v, current_limit_a, enabled)

    bench = Contacts()
    report = _run_patched(bench, "2602b")
    assert report.passed is (fault is None), report.to_markdown()
    if fault == "mated_short":
        assert report.aborted and report.checks[-1].name == "vprog_k2_r7_220r"
    elif fault:
        assert report.aborted and not report.cold_check.passed
        assert report.cold_check.aborted_rail == ("PUMP_OUT" if fault == "J34_cold" else "VPROG")
    assert not any(ch.enabled for ch in bench.supplies.values())


def test_failed_controller_readback_still_parks_sources_and_disconnects_j7(monkeypatch):
    from wsboard.fixture import fixture_sequencer

    bench = SimulatedCalCobBench()
    with bench.create_firmware_transport() as transport:
        board = Board(transport)
        seq = fixture_sequencer(board, bench)
        cold = seq.safe_power_up(board)
        assert cold.to_dict()["resistance_windows_ohms"]["VPROG"] == (198, 242)
        assert "198..242 ohm" in cold.to_markdown()
        seq.drive_guarded_smu("F1", 1.0, 1e-6)

        def lost_readback():
            raise OSError("monitor link unavailable")

        monkeypatch.setattr(board, "monitors", lost_readback)
        with pytest.raises(OSError, match="monitor link unavailable"):
            seq.safe_power_down(board)
        assert not board.power_on() and not seq.io_released
        assert not bench.active_guarded_smus()
        assert not any(src.enabled for src in bench.supplies.values())
