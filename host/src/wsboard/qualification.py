# SPDX-License-Identifier: Apache-2.0
"""Automated ``board/cal_cob.kicad_pcb`` Day-1 Bench Qualification Suite.

Exercises every passive precision reference and loopback on the ``14.0 x 16.0 mm``
Surrogate Calibration COB ("Golden Qualification Coupon") through the safe
Step-0 Cold-COB power sequencer and produces a structured JSON / Markdown
pass/fail scorecard (`wsboard qualify-fixture`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal

from .client import Board
from .safety import (
    BOARD_R_PUMP_MON_DIV_OHMS,
    BOARD_R_PUMP_SERIES_OHMS,
    BOARD_R_VPP_MON_DIV_OHMS,
    BOARD_R_VPP_SERIES_OHMS,
    BOARD_R_VPROG_MON_DIV_OHMS,
    BOARD_R_VPROG_SERIES_OHMS,
    CAL_COB_R1_100G_OHMS,
    CAL_COB_R2_MUX_OHMS,
    CAL_COB_R3_KELVIN_OHMS,
    CAL_COB_R4_MUX_OHMS,
    CAL_COB_R5_1G_OHMS,
    CAL_COB_R6_VPP_OHMS,
    CAL_COB_R7_VPROG_OHMS,
    CAL_COB_R8_PUMP_PULLUP_OHMS,
    CAL_COB_R9_QUIESCENT_OHMS,
    NOMINAL_DIE_SUPPLY_V,
    BenchInstrumentSuite,
    ColdCheckReport,
    ColdCobSafetySequencer,
    ColdShortError,
    SafetyError,
    SimulatedCalCobBench,
)

SmuMode = Literal["2636b", "2602b"]
CheckStatus = Literal["PASS", "FAIL", "SKIP"]

S4_MAX_OPEN_LEAKAGE_2636B_A: float = 20.0e-15
S4_MAX_OPEN_LEAKAGE_2602B_A: float = 2.0e-12


@dataclass(frozen=True)
class QualificationCheck:
    """Single item in the Day-1 Fixture Qualification Scorecard."""

    name: str
    category: str
    status: CheckStatus
    measured: str
    expected: str
    detail: str

    @property
    def passed_or_skipped(self) -> bool:
        return self.status in ("PASS", "SKIP")

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "category": self.category,
            "status": self.status,
            "measured": self.measured,
            "expected": self.expected,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class QualificationReport:
    """Complete Day-1 Fixture Qualification Scorecard for ``cal_cob.kicad_pcb``."""

    passed: bool
    smu_mode: SmuMode
    aborted: bool
    cold_check: ColdCheckReport | None
    checks: tuple[QualificationCheck, ...]

    @property
    def pass_count(self) -> int:
        return sum(1 for c in self.checks if c.status == "PASS")

    @property
    def fail_count(self) -> int:
        return sum(1 for c in self.checks if c.status == "FAIL")

    @property
    def skip_count(self) -> int:
        return sum(1 for c in self.checks if c.status == "SKIP")

    def to_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "smu_mode": self.smu_mode,
            "aborted": self.aborted,
            "summary": {
                "pass": self.pass_count,
                "fail": self.fail_count,
                "skip": self.skip_count,
                "total": len(self.checks),
            },
            "cold_check": None if self.cold_check is None else self.cold_check.to_dict(),
            "checks": [c.to_dict() for c in self.checks],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    def to_markdown(self) -> str:
        verdict = "PASS" if self.passed else ("ABORTED (SAFETY)" if self.aborted else "FAIL")
        mode_desc = (
            "Keithley 2636B Full fA Electrometer Mode"
            if self.smu_mode == "2636b"
            else "Keithley 2602B Pre-Silicon pA/nA Mode"
        )
        lines = [
            f"# Day-1 `cal_cob.kicad_pcb` Fixture Qualification Scorecard: **{verdict}**",
            "",
            f"- SMU Mode: `{self.smu_mode}` ({mode_desc})",
            f"- Checks: **{self.pass_count} PASS**, **{self.fail_count} FAIL**, **{self.skip_count} SKIP** ({len(self.checks)} total)",
            "",
            "| Check | Category | Status | Measured | Expected / Limits | Detail |",
            "|---|---|---|---|---|---|",
        ]
        for c in self.checks:
            lines.append(
                f"| `{c.name}` | {c.category} | **{c.status}** | `{c.measured}` | `{c.expected}` | {c.detail} |"
            )
        return "\n".join(lines)


def qualify_fixture(
    board: Board | None = None,
    bench: BenchInstrumentSuite | None = None,
    *,
    smu_mode: SmuMode = "2636b",
    kelvin_four_wire: bool = True,
    ro_gate_ms: int = 100,
) -> QualificationReport:
    """Run the full Day-1 ``cal_cob.kicad_pcb`` qualification suite.

    When both ``board`` and ``bench`` are omitted, creates an offline
    :class:`SimulatedCalCobBench` bound to :class:`FirmwareSimTransport` so the
    entire hardware + firmware protocol qualification runs deterministically in CI.
    """
    if smu_mode not in ("2636b", "2602b"):
        raise ValueError(f"smu_mode must be '2636b' or '2602b', got {smu_mode!r}")

    owned_transport = None
    if bench is None and board is None:
        sim_bench = SimulatedCalCobBench(ro_gate_ms=ro_gate_ms)
        owned_transport = sim_bench.create_firmware_transport()
        board = Board(owned_transport)
        bench = sim_bench
    elif bench is None:
        sim_bench = SimulatedCalCobBench(ro_gate_ms=ro_gate_ms)
        if isinstance(board.transport, FirmwareSimTransport):
            sim_bench.attach_firmware_transport(board.transport)
        bench = sim_bench
    elif board is None and isinstance(bench, SimulatedCalCobBench):
        owned_transport = bench.create_firmware_transport()
        board = Board(owned_transport)

    assert board is not None and bench is not None
    sequencer = ColdCobSafetySequencer(bench)
    checks: list[QualificationCheck] = []
    cold_report: ColdCheckReport | None = None
    aborted = False

    try:
        # 1. Step-0 Cold-COB Safety Screen + Safe 3.3 V Power-Up
        try:
            cold_report = sequencer.safe_power_up(board)
            checks.append(
                QualificationCheck(
                    name="step0_cold_screen",
                    category="Safety",
                    status="PASS",
                    measured=f"{len(cold_report.samples)}/{len(sequencer.rails)} rails >= {sequencer.min_shunt_ohms:.0f} ohm",
                    expected=f"<= 20 mV, <= 1.0 mA, R >= {sequencer.min_shunt_ohms:.0f} ohm",
                    detail="All supply & HV rails passed Step-0 cold short screen; DVDD/VDD ramped safely",
                )
            )
        except ColdShortError as err:
            cold_report = err.report
            aborted = True
            checks.append(
                QualificationCheck(
                    name="step0_cold_screen",
                    category="Safety",
                    status="FAIL",
                    measured=f"ABORT on {err.report.aborted_rail}",
                    expected=f"R >= {sequencer.min_shunt_ohms:.0f} ohm, |I| < {sequencer.abort_current_a * 1e3:.2f} mA",
                    detail=err.report.reason,
                )
            )
            return QualificationReport(
                passed=False,
                smu_mode=smu_mode,
                aborted=True,
                cold_check=cold_report,
                checks=tuple(checks),
            )
        except SafetyError as err:
            cold_report = sequencer.last_cold_report
            aborted = True
            checks.append(
                QualificationCheck(
                    name="step0_cold_screen",
                    category="Safety",
                    status="FAIL",
                    measured="ABORT during supply ramp",
                    expected=f"I_DD <= {sequencer.max_quiescent_current_a * 1e3:.1f} mA @ 3.3 V",
                    detail=str(err),
                )
            )
            return QualificationReport(
                passed=False,
                smu_mode=smu_mode,
                aborted=True,
                cold_check=cold_report,
                checks=tuple(checks),
            )

        # 2. Quiescent Supply Load R9 (3.300 kohm -> 1.000 mA @ 3.300 V) & PUMP_OUT K3 Relay + R8 (100 kohm)
        board.pump_short()
        sup_short = board.supplies()
        mon_short = board.monitors()
        board.pump_measure()
        sup_open = board.supplies()
        mon_open = board.monitors()
        board.pump_short()

        i_open_ma = sup_open.current_nanoamps * 1e-6
        vdie_mv = sup_open.vdie_millivolts
        q_ok = (3200 <= vdie_mv <= 3400) and (0.94 <= i_open_ma <= 1.06)
        checks.append(
            QualificationCheck(
                name="dvdd_quiescent_r9_3k3",
                category="Supply & INA228",
                status="PASS" if q_ok else "FAIL",
                measured=f"VDIE={vdie_mv} mV, I_INA228={i_open_ma:.4f} mA",
                expected="3300 +/- 100 mV, 1.0016 +/- 0.06 mA",
                detail="R9 = 3.3 kohm 0.1% quiescent die-supply signature via on-board INA228",
            )
        )

        expected_pump_mv = round(
            NOMINAL_DIE_SUPPLY_V
            * 1000.0
            * BOARD_R_PUMP_MON_DIV_OHMS
            / (
                CAL_COB_R8_PUMP_PULLUP_OHMS
                + BOARD_R_PUMP_SERIES_OHMS
                + BOARD_R_PUMP_MON_DIV_OHMS
            )
        )
        p_short_mv = mon_short.get("PUMP_MON", -1)
        p_open_mv = mon_open.get("PUMP_MON", -1)
        pump_ok = (0 <= p_short_mv <= 50) and (
            expected_pump_mv - 180 <= p_open_mv <= expected_pump_mv + 180
        )
        checks.append(
            QualificationCheck(
                name="pump_out_k3_r8_100k",
                category="HV & Relays",
                status="PASS" if pump_ok else "FAIL",
                measured=f"K3_short={p_short_mv} mV, K3_open={p_open_mv} mV",
                expected=f"<= 50 mV shorted, {expected_pump_mv} +/- 180 mV measuring",
                detail="R8 = 100 kohm DVDD->PUMP_OUT pull-up through 10 kohm series into 2.00 Mohm PUMP_MON divider",
            )
        )

        # 3. VPP Relay K1 + R6 (100 kohm: 16.0 V pulse -> ~154.15 uA SMU current & 16000 mV VPP_MON)
        vpp_test_v = 16.0
        sequencer.drive_hv_channel("VPP", vpp_test_v, 0.5e-3, True)
        _, i_vpp_disarmed = bench.measure_hv_channel("VPP")
        vpp_mon_disarmed = board.monitors().get("VPP_MON", -1)
        board.hv_arm("VPP")
        _, i_vpp_armed = bench.measure_hv_channel("VPP")
        vpp_mon_armed = board.monitors().get("VPP_MON", -1)
        sequencer.drive_hv_channel("VPP", 0.0, 0.5e-3, False)
        board.hv_disarm("VPP")

        i_vpp_exp_ua = (
            vpp_test_v / (BOARD_R_VPP_SERIES_OHMS + CAL_COB_R6_VPP_OHMS)
            + vpp_test_v / BOARD_R_VPP_MON_DIV_OHMS
        ) * 1e6
        i_vpp_ua = i_vpp_armed * 1e6
        vpp_ok = (
            abs(i_vpp_disarmed) < 5e-6
            and (0 <= vpp_mon_disarmed <= 50)
            and (15200 <= vpp_mon_armed <= 16800)
            and (i_vpp_exp_ua * 0.90 <= i_vpp_ua <= i_vpp_exp_ua * 1.10)
        )
        checks.append(
            QualificationCheck(
                name="vpp_k1_r6_100k",
                category="HV & Relays",
                status="PASS" if vpp_ok else "FAIL",
                measured=f"disarmed={vpp_mon_disarmed} mV/{i_vpp_disarmed * 1e6:.2f} uA, armed={vpp_mon_armed} mV/{i_vpp_ua:.1f} uA",
                expected=f"0 mV disarmed; 16000 +/- 800 mV & {i_vpp_exp_ua:.1f} uA +/- 10% armed",
                detail="K1 changeover isolation + R6 = 100 kohm antifuse HV load behind 10 kohm series resistor",
            )
        )

        # 4. VPROG Relay K2 + R7 (220 ohm 1206: 5.0 V pulse -> ~22.85 mA & ~4977 mV VPROG_MON)
        vprog_test_v = 5.0
        sequencer.drive_hv_channel("VPROG", vprog_test_v, 0.035, True)
        _, i_vp_disarmed = bench.measure_hv_channel("VPROG")
        vp_mon_disarmed = board.monitors().get("VPROG_MON", -1)
        board.hv_arm("VPROG")
        _, i_vp_armed = bench.measure_hv_channel("VPROG")
        vp_mon_armed = board.monitors().get("VPROG_MON", -1)
        sequencer.drive_hv_channel("VPROG", 0.0, 0.035, False)
        board.hv_disarm("VPROG")

        r_vp_par = 1.0 / (1.0 / CAL_COB_R7_VPROG_OHMS + 1.0 / BOARD_R_VPROG_MON_DIV_OHMS)
        i_vp_exp_ma = (vprog_test_v / (BOARD_R_VPROG_SERIES_OHMS + r_vp_par)) * 1e3
        i_vp_ma = i_vp_armed * 1e3
        vp_ok = (
            abs(i_vp_disarmed) < 10e-6
            and (0 <= vp_mon_disarmed <= 50)
            and (4750 <= vp_mon_armed <= 5150)
            and (i_vp_exp_ma * 0.90 <= i_vp_ma <= i_vp_exp_ma * 1.10)
        )
        checks.append(
            QualificationCheck(
                name="vprog_k2_r7_220r",
                category="HV & Relays",
                status="PASS" if vp_ok else "FAIL",
                measured=f"disarmed={vp_mon_disarmed} mV/{i_vp_disarmed * 1e6:.2f} uA, armed={vp_mon_armed} mV/{i_vp_ma:.2f} mA",
                expected=f"0 mV disarmed; ~4977 mV & {i_vp_exp_ma:.2f} mA +/- 10% armed",
                detail="K2 changeover isolation + R7 = 220 ohm 1206 eFuse current pulse load",
            )
        )

        # 5. True 4-Wire Kelvin Bridge: F2 -> R2 (22R) -> S2 -> R3 (1.000k 0.1%) -> S3 -> R4 (22R) -> F3
        v_kelvin = 0.500
        sequencer.drive_guarded_smu(
            "F2",
            v_kelvin,
            1.0e-3,
            True,
            guard_enabled=True,
            four_wire_sense=kelvin_four_wire,
            return_channel="F3",
        )
        sample_2w = bench.measure_guarded_smu("F2", four_wire_sense=False)
        sample_kelvin = bench.measure_guarded_smu(
            "F2",
            four_wire_sense=kelvin_four_wire,
            sense_hi_channel="S2" if kelvin_four_wire else None,
            sense_lo_channel="S3" if kelvin_four_wire else None,
        )
        sequencer.drive_guarded_smu("F2", 0.0, 1.0e-3, False, return_channel="F3")

        r_2w = (
            float("inf")
            if abs(sample_2w.current_a) < 1e-12
            else sample_2w.sensed_v / sample_2w.current_a
        )
        r_meas = (
            float("inf")
            if abs(sample_kelvin.current_a) < 1e-12
            else sample_kelvin.sensed_v / sample_kelvin.current_a
        )
        r_2w_exp = CAL_COB_R2_MUX_OHMS + CAL_COB_R3_KELVIN_OHMS + CAL_COB_R4_MUX_OHMS
        kelvin_ok = (995.0 <= r_meas <= 1005.0) and (
            r_2w_exp * 0.98 <= r_2w <= r_2w_exp * 1.02
        )
        checks.append(
            QualificationCheck(
                name="kelvin_4wire_r2_r3_r4",
                category="Guarded Kelvin",
                status="PASS" if kelvin_ok else "FAIL",
                measured=f"R_meas={r_meas:.2f} ohm (2-wire={r_2w:.2f} ohm)",
                expected="1000.00 +/- 5.00 ohm (canceling 44.0 ohm series mux Ron)",
                detail=(
                    "4-wire remote Kelvin sense on S2-S3 canceled R2+R4=44 ohm force-lead error"
                    if kelvin_four_wire
                    else "2-wire local sense failed with +44 ohm (+4.4%) series lead error"
                ),
            )
        )

        # 6. Programmed-Antifuse Signature R5 = 1 Gohm on F4 -> GND (1.00 nA @ 1.00 V)
        sequencer.drive_guarded_smu("F4", 1.000, 100.0e-9, True, guard_enabled=True)
        s_f4 = bench.measure_guarded_smu("F4")
        sequencer.drive_guarded_smu("F4", 0.0, 100.0e-9, False)
        i_f4_na = s_f4.current_a * 1e9
        f4_ok = 0.92 <= i_f4_na <= 1.08
        checks.append(
            QualificationCheck(
                name="antifuse_1g_r5_f4",
                category="Guarded nA",
                status="PASS" if f4_ok else "FAIL",
                measured=f"{i_f4_na:.4f} nA @ 1.000 V",
                expected="1.000 +/- 0.080 nA (1.00 Gohm)",
                detail="Ohmite HVC0805 1 Gohm programmed-antifuse read current signature on F4",
            )
        )

        # 7. Sub-pA / pA Standard R1 = 100 Gohm on F1/S1 -> GND at 1.000 V (10.00 pA)
        sequencer.drive_guarded_smu("F1", 1.000, 10.0e-9, True, guard_enabled=True)
        s_f1_1v = bench.measure_guarded_smu("F1")
        sequencer.drive_guarded_smu("F1", 0.0, 10.0e-9, False)
        i_f1_pa = s_f1_1v.current_a * 1e12
        tol_pa = 1.0 if smu_mode == "2636b" else 3.5
        f1_1v_ok = (10.0 - tol_pa) <= i_f1_pa <= (10.0 + tol_pa)
        checks.append(
            QualificationCheck(
                name="high_z_100g_r1_10pa_at_1v",
                category="Guarded pA",
                status="PASS" if f1_1v_ok else "FAIL",
                measured=f"{i_f1_pa:.3f} pA @ 1.000 V",
                expected=f"10.00 +/- {tol_pa:.2f} pA (100 Gohm)",
                detail="Ohmite HVC1206 100 Gohm precision standard on F1/S1 at 1.000 V",
            )
        )

        # 8. 100 fA @ 10 mV Sub-Threshold CBCM Calibration Point across R1 = 100 Gohm
        if smu_mode == "2636b":
            sequencer.drive_guarded_smu("F1", 0.010, 1.0e-9, True, guard_enabled=True)
            s_f1_10mv = bench.measure_guarded_smu("F1")
            sequencer.drive_guarded_smu("F1", 0.0, 1.0e-9, False)
            i_f1_fa = s_f1_10mv.current_a * 1e15
            f1_10mv_ok = 80.0 <= i_f1_fa <= 120.0
            checks.append(
                QualificationCheck(
                    name="femtoamp_100g_r1_100fa_at_10mv",
                    category="Guarded fA",
                    status="PASS" if f1_10mv_ok else "FAIL",
                    measured=f"{i_f1_fa:.2f} fA @ 10.0 mV",
                    expected="100.0 +/- 20.0 fA (100 Gohm)",
                    detail="Keithley 2636B 100 fA @ 10 mV direct electrometer calibration on F1/S1",
                )
            )
        else:
            checks.append(
                QualificationCheck(
                    name="femtoamp_100g_r1_100fa_at_10mv",
                    category="Guarded fA",
                    status="SKIP",
                    measured="SKIPPED (2602B mode)",
                    expected="100.0 +/- 20.0 fA (requires Keithley 2636B)",
                    detail="Keithley 2602B 100 pA range floor (~1 pA) cannot resolve 100 fA @ 10 mV",
                )
            )

        # 9. True Open-Circuit Guarded System Leakage Floor on S4 (< 20 fA on 2636B)
        sequencer.drive_guarded_smu("S4", 1.000, 1.0e-9, True, guard_enabled=True)
        s_s4 = bench.measure_guarded_smu("S4")
        sequencer.drive_guarded_smu("S4", 0.0, 1.0e-9, False)
        abs_s4_a = abs(s_s4.current_a)
        if smu_mode == "2636b":
            s4_ok = abs_s4_a < S4_MAX_OPEN_LEAKAGE_2636B_A
            checks.append(
                QualificationCheck(
                    name="guarded_open_s4_leakage_floor",
                    category="Guarded fA",
                    status="PASS" if s4_ok else "FAIL",
                    measured=f"{abs_s4_a * 1e15:.2f} fA @ 1.000 V",
                    expected=f"< {S4_MAX_OPEN_LEAKAGE_2636B_A * 1e15:.1f} fA",
                    detail="End-to-end mated open-circuit leakage floor (Bulkhead + PTFE SMA + PCB + Mezzanine + COB)",
                )
            )
        else:
            s4_ok = abs_s4_a < S4_MAX_OPEN_LEAKAGE_2602B_A
            checks.append(
                QualificationCheck(
                    name="guarded_open_s4_leakage_floor",
                    category="Guarded pA",
                    status="PASS" if s4_ok else "FAIL",
                    measured=f"{abs_s4_a * 1e12:.4f} pA @ 1.000 V",
                    expected=f"< {S4_MAX_OPEN_LEAKAGE_2602B_A * 1e12:.1f} pA (2602B coarse screen)",
                    detail="Coarse pre-silicon guard-short check on 2602B; re-run in 2636b mode for < 20 fA signoff",
                )
            )

        # 10. Digital Loopback R10 (100 ohm CLK -> RO_OUT) across 25 MHz and 10 MHz
        ro_25 = board.ring_oscillator(ro_gate_ms)
        board.set_clock_khz(10_000)
        ro_10 = board.ring_oscillator(ro_gate_ms)
        board.set_clock_khz(25_000)
        ro_ok = (24_875_000 <= ro_25.frequency_hz <= 25_125_000) and (
            9_950_000 <= ro_10.frequency_hz <= 10_050_000
        )
        checks.append(
            QualificationCheck(
                name="digital_clk_ro_loopback_r10",
                category="Digital Spine",
                status="PASS" if ro_ok else "FAIL",
                measured=f"25M->{ro_25.frequency_hz} Hz, 10M->{ro_10.frequency_hz} Hz",
                expected="25.000 MHz & 10.000 MHz +/- 0.5%",
                detail="R10 = 100 ohm CLK -> RO_OUT frequency-counter loopback across dynamic clock step",
            )
        )

        # 11. Digital SPI Full-Duplex Loopback R11 (100 ohm SPI_MOSI -> SPI_MISO)
        pattern_af = bytes.fromhex("A55A00FF3CC3")
        pattern_ef = bytes.fromhex("123456789ABC")
        rx_af = board.transfer("AF", pattern_af)
        rx_ef = board.transfer("EF", pattern_ef)
        spi_ok = (rx_af == pattern_af) and (rx_ef == pattern_ef)
        checks.append(
            QualificationCheck(
                name="digital_spi_loopback_r11",
                category="Digital Spine",
                status="PASS" if spi_ok else "FAIL",
                measured=f"AF:{rx_af.hex().upper()} EF:{rx_ef.hex().upper()}",
                expected=f"AF:{pattern_af.hex().upper()} EF:{pattern_ef.hex().upper()}",
                detail="R11 = 100 ohm SPI_MOSI -> SPI_MISO full-duplex loopback across select lines",
            )
        )

        # 12. Digital CS_N_AF -> READY Loopback R12 (1 kohm)
        st = board.status()
        rdy = board.ready()
        r12_ok = bool(st.selects_high.get("AF", False) and rdy)
        checks.append(
            QualificationCheck(
                name="digital_cs_ready_loopback_r12",
                category="Digital Spine",
                status="PASS" if r12_ok else "FAIL",
                measured=f"CS_N_AF={'H' if st.selects_high.get('AF') else 'L'}, READY={int(rdy)}",
                expected="CS_N_AF=H, READY=1",
                detail="R12 = 1 kohm CS_N_AF -> READY continuity and 71-n corner pin-1/pin-70 mirror check",
            )
        )
    finally:
        sequencer.safe_power_down(board)
        if owned_transport is not None:
            owned_transport.close()

    # 13. Post-Shutdown Back-Powering & Safe Zero-Volt Verification
    dvdd_end, _ = bench.read_supply_rail("DVDD")
    vdd_end, _ = bench.read_supply_rail("VDD")
    bp_list = (
        bench.backpower_violations
        if isinstance(bench, SimulatedCalCobBench)
        else []
    )
    shutdown_ok = (abs(dvdd_end) < 1e-4) and (abs(vdd_end) < 1e-4) and (len(bp_list) == 0)
    checks.append(
        QualificationCheck(
            name="safe_power_down_zero_backpower",
            category="Safety",
            status="PASS" if shutdown_ok else "FAIL",
            measured=f"DVDD={dvdd_end:.3f} V, VDD={vdd_end:.3f} V, backpower_events={len(bp_list)}",
            expected="DVDD=0.000 V, VDD=0.000 V, 0 diode_pd2nw_06v0 events",
            detail="HV SMUs -> F1-F4 SMUs -> RP2350/Teensy IOs -> VDD/DVDD powered down in strict safe order",
        )
    )

    overall_passed = (not aborted) and all(c.passed_or_skipped for c in checks)
    return QualificationReport(
        passed=overall_passed,
        smu_mode=smu_mode,
        aborted=aborted,
        cold_check=cold_report,
        checks=tuple(checks),
    )
