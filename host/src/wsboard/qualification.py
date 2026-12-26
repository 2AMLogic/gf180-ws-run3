# SPDX-License-Identifier: Apache-2.0
"""Automated ``board/cal_cob.kicad_pcb`` v2 Day-1 Bench Qualification Suite.

Exercises the ``43.0 x 46.75 mm`` Active SPI + Coaxial-Guarded Reed-Relay
Surrogate Silicon Metrology Mezzanine (``cal_cob`` v2: ``STM32G031G8U6`` 4-CS SPI
surrogate, ``2 x ULN2003LVPWR`` drivers, ``18 x CRF03-1A`` 10-Tohm coaxial reed
relays, permanent ``S4`` Open and ``F4`` ``10.0 pF`` witnesses, switched
``ADDR`` ``510``/``511``/``1``/``2``/``3``/``452``/``454``/``256`` standards)
through the safe Step-0 Cold-COB power sequencer and produces a structured JSON /
Markdown pass/fail scorecard (``wsboard qualify-fixture``).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from .blocks import Selection
from .client import Board
from .firmware_sim import FirmwareSimTransport
from .protocol import ProtocolViolation
from .safety import (
    BOARD_R_PUMP_MON_DIV_OHMS,
    BOARD_R_PUMP_SERIES_OHMS,
    BOARD_R_VPP_MON_DIV_OHMS,
    BOARD_R_VPP_SERIES_OHMS,
    BOARD_R_VPROG_MON_DIV_OHMS,
    BOARD_R_VPROG_SERIES_OHMS,
    CAL_COB_KELVIN_STAR_OHMS,
    CAL_COB_R2_MUX_OHMS,
    CAL_COB_R3_KELVIN_OHMS,
    CAL_COB_R4_MUX_OHMS,
    CAL_COB_R6_VPP_OHMS,
    CAL_COB_R7_VPROG_OHMS,
    CAL_COB_R8_PUMP_PULLUP_OHMS,
    CAL_COB_R9_QUIESCENT_OHMS,
    CAL_COB_REED_RON_OHMS,
    CAL_COB_V2_SLOT_ID,
    NOMINAL_DIE_SUPPLY_V,
    BenchInstrumentSuite,
    ColdCheckReport,
    ColdCobSafetySequencer,
    ColdShortError,
    MuxNotReadyError,
    SafetyError,
    SimulatedCalCobBench,
)

SmuMode = Literal["2636b", "2602b"]
CheckStatus = Literal["PASS", "FAIL", "SKIP"]

S4_MAX_OPEN_LEAKAGE_2636B_A: float = 20.0e-15
S4_MAX_OPEN_LEAKAGE_2602B_A: float = 2.0e-12
SHA256_ABC_DIGEST: bytes = hashlib.sha256(b"abc").digest()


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
            f"# Day-1 `cal_cob.kicad_pcb` v2 Fixture Qualification Scorecard: **{verdict}**",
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


class _DarkSelectionError(ProtocolViolation):
    """The calibration board did not confirm its open, dark measurement selection."""


def _select_cal_cob_dut(board: Board, addr: int, *, meas_en: bool, ro_en: bool = False) -> None:
    """Commit ``CS_N_SEL`` on ``cal_cob`` v2 while all SMUs are parked and check ``READY``."""
    board.select_register.commit(addr=addr, meas_en=meas_en, ro_en=ro_en, ro_read=False)
    if meas_en:
        expected = Selection(addr=addr, meas_en=True, ro_en=ro_en, ro_read=False)
        if board.select_register.selection() != expected:
            raise _DarkSelectionError(f"calibration board did not confirm ADDR={addr} with MEAS_EN=1")
        if not board.wait_ready():
            raise MuxNotReadyError(f"READY remained 0 after selecting ADDR={addr}")


def qualify_fixture(
    board: Board | None = None,
    bench: BenchInstrumentSuite | None = None,
    *,
    smu_mode: SmuMode = "2636b",
    kelvin_four_wire: bool = True,
    ro_gate_ms: int = 100,
    r9_cold_ohms: float | None = None,
) -> QualificationReport:
    """Run the full Day-1 ``cal_cob.kicad_pcb`` v2 qualification suite.

    When both ``board`` and ``bench`` are omitted, creates an offline
    :class:`SimulatedCalCobBench` bound to :class:`FirmwareSimTransport`
    (backed by ``firmware/cal_cob/build/native/libcal_cob_fw.so``) so the entire
    hardware + C++17 firmware protocol qualification runs deterministically in CI.
    For a physical coupon, supply its unmated, unpowered J2 pin 1-to-3
    resistance in ``r9_cold_ohms`` (see the measurement procedure in host/README.md).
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
    r9_source = "supplied"
    if r9_cold_ohms is None:
        if not isinstance(bench, SimulatedCalCobBench) or not isinstance(board.transport, FirmwareSimTransport):
            raise ValueError("live qualification requires --r9-cold-ohms from the unpowered, unmated coupon")
        r9_cold_ohms = CAL_COB_R9_QUIESCENT_OHMS
        r9_source = "simulated"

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
                    detail="All 8 supply & HV rails (incl. VDD 10k, VDDH_I..III 10k/20k/49.9k) passed Step-0 cold screen",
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
        mon_short = board.monitors()
        board.pump_measure()
        sup_open = board.supplies()
        mon_open = board.monitors()
        board.pump_short()
        _, vdd_i_a = bench.read_supply_rail("VDD")

        i_open_ma = sup_open.current_nanoamps * 1e-6
        vdie_mv = sup_open.vdie_millivolts
        # The cold coupon isolates R9. Once powered, INA228 also sees the running MCU.
        r9_ok = abs(r9_cold_ohms - CAL_COB_R9_QUIESCENT_OHMS) <= 0.06 * CAL_COB_R9_QUIESCENT_OHMS
        min_load_ma = 0.94 * vdie_mv / CAL_COB_R9_QUIESCENT_OHMS
        max_load_ma = sequencer.max_quiescent_current_a * 1e3
        q_ok = r9_ok and 3200 <= vdie_mv <= 3400 and min_load_ma <= i_open_ma <= max_load_ma
        checks.append(
            QualificationCheck(
                name="dvdd_quiescent_r9_3k3",
                category="Supply & INA228",
                status="PASS" if q_ok else "FAIL",
                measured=(
                    f"Cold R9={r9_cold_ohms:.1f} ohm ({r9_source}), VDIE={vdie_mv} mV, "
                    f"I_INA228={i_open_ma:.4f} mA, I_VDD={vdd_i_a * 1e3:.3f} mA"
                ),
                expected=(
                    f"Cold R9={CAL_COB_R9_QUIESCENT_OHMS:.0f} ohm +/-6%, VDIE=3300 +/-100 mV, "
                    f"total DVDD {min_load_ma:.2f} to {max_load_ma:.2f} mA"
                ),
                detail="R9 measured on the unpowered coupon. Powered DVDD includes R9, U1 and the pump divider.",
            )
        )

        if abs(i_open_ma) > max_load_ma:
            return QualificationReport(
                passed=False, smu_mode=smu_mode, aborted=True, cold_check=cold_report, checks=tuple(checks)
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
                detail="R8 = 100 kohm DVDD->PUMP_OUT pull-up through 10 kohm series into 2.002 Mohm PUMP_MON divider",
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

        # 4. VPROG Relay K2 + R7 (220 ohm 1206: 5.0 V pulse -> ~22.54 mA & ~4977 mV VPROG_MON)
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

        # 5. Exercise the four selects wired to U1, keeping the relay matrix open.
        board.select_register.commit(addr=510)
        sel = board.select_register.selection()
        witness_w = board.aux.read_register(0x22)
        slot_id = board.aux.read_register(0x23)
        af_id = board.antifuse.read_register(0x00)
        ef_id = board.efuse.read_register(0x00)
        board.antifuse.write_register(0x12, 0x5A)
        board.efuse.write_register(0x12, 0xA5)
        af_rw = board.antifuse.read_register(0x12)
        ef_rw = board.efuse.read_register(0x12)
        board.aux.write_register(0x6F, 0x00)
        kat_lo = bytes(board.aux.read_register(0x70 + i) for i in range(16))
        board.aux.write_register(0x6F, 0x01)
        kat_hi = bytes(board.aux.read_register(0x70 + i) for i in range(16))
        kat_digest = kat_lo + kat_hi
        st = board.status()
        rdy_idle = board.wait_ready()
        spi_ok = (
            sel == Selection(addr=510, meas_en=False, ro_en=False, ro_read=False)
            and witness_w == 0x57
            and slot_id == CAL_COB_V2_SLOT_ID
            and af_id == 0xAF
            and ef_id == 0xEF
            and af_rw == 0x5A
            and ef_rw == 0xA5
            and kat_digest == SHA256_ABC_DIGEST
            and all(st.selects_high.get(cs, False) for cs in ("SEL", "AUX", "AF", "EF"))
            and rdy_idle
        )
        checks.append(
            QualificationCheck(
                name="spi_4cs_id_and_sha256_kat",
                category="Digital Spine",
                status="PASS" if spi_ok else "FAIL",
                measured=(
                    f"SEL={sel.addr}, W=0x{witness_w:02X}, SLOT=0x{slot_id:02X}, AF=0x{af_id:02X}/0x{af_rw:02X}, "
                    f"EF=0x{ef_id:02X}/0x{ef_rw:02X}, "
                    f"KAT={kat_digest[:4].hex()}..{kat_digest[-2:].hex()}, READY={int(rdy_idle)}"
                ),
                expected="SEL=510 (all open), W=0x57, SLOT=0xC2, AF=0xAF/0x5A, EF=0xEF/0xA5, SHA256('abc')=ba7816bf..15ad, READY=1",
                detail="STM32G031G8U6 4-CS SPI isolation (CS_N_SEL/AUX/AF/EF), 71-n corner pin parity, and FIPS 180-4 SHA-256 KAT",
            )
        )

        # 6. Programmable CLK / 2^N RO_OUT Divider + Gated CS_N_AUX Frequency Counter
        board.set_clock_khz(25_000)
        board.aux.write_register(0x30, 0x00)
        _select_cal_cob_dut(board, 510, meas_en=False, ro_en=True)
        ro_div4 = board.ring_oscillator(ro_gate_ms)
        board.aux.write_register(0x30, 0x31)  # N=3 -> CLK / 8 = 3.125 MHz
        ro_div8 = board.ring_oscillator(ro_gate_ms)
        board.aux.write_register(0x30, 0x00)
        _select_cal_cob_dut(board, 510, meas_en=False, ro_en=False)

        board.aux.write_register(0x01, 0x01)  # sel=1 -> CLK / 4
        board.aux.write_register(0x02, 4000 & 0xFF)
        board.aux.write_register(0x03, (4000 >> 8) & 0xFF)
        board.aux.write_register(0x00, 0x01)
        fc_status = board.aux.read_register(0x08)
        fc_count = (
            board.aux.read_register(0x04)
            | (board.aux.read_register(0x05) << 8)
            | (board.aux.read_register(0x06) << 16)
            | (board.aux.read_register(0x07) << 24)
        )
        ro_ok = (
            (6_200_000 <= ro_div4.frequency_hz <= 6_300_000)
            and (3_100_000 <= ro_div8.frequency_hz <= 3_150_000)
            and ((fc_status & 0x02) != 0)
            and (fc_count == 1000)
        )
        checks.append(
            QualificationCheck(
                name="digital_ro_divider_and_freq_counter",
                category="Digital Spine",
                status="PASS" if ro_ok else "FAIL",
                measured=f"RO(/4)={ro_div4.frequency_hz} Hz, RO(/8)={ro_div8.frequency_hz} Hz, FC={fc_count} (st=0x{fc_status:02X})",
                expected="6.250 MHz & 3.125 MHz +/- 0.8%, FC=1000 (DONE=1)",
                detail="STM32G031 CLK->RO_OUT programmable 2^N divider and CS_N_AUX gated frequency counter",
            )
        )

        board.enter_dark_mode()
        # MEAS_EN holds D1 dark even after SPI traffic. The open selection
        # leaves all reed relays open for the permanent S4 and F4 witnesses.
        _select_cal_cob_dut(board, 510, meas_en=True)

        # 7. Permanent Unswitched Open-Circuit Guarded System Leakage Floor on S4 (< 20 fA on 2636B)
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
                    detail="Permanent unswitched S4 witness inside bare-ENIG 4-layer driven GUARD ring",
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

        # 8. Permanent Unswitched C5 = 10.0 pF +/-0.05 pF High-Q C0G Witness on F4 (DC IR >= 1 Tohm)
        sequencer.drive_guarded_smu("F4", 1.000, 10.0e-9, True, guard_enabled=True)
        s_f4 = bench.measure_guarded_smu("F4")
        sequencer.drive_guarded_smu("F4", 0.0, 10.0e-9, False)
        abs_f4_a = abs(s_f4.current_a)
        max_f4_dc_a = S4_MAX_OPEN_LEAKAGE_2636B_A if smu_mode == "2636b" else S4_MAX_OPEN_LEAKAGE_2602B_A
        f4_c5_ok = abs_f4_a < max_f4_dc_a
        checks.append(
            QualificationCheck(
                name="guarded_c5_10pf_f4_dc_insulation",
                category="Guarded fA" if smu_mode == "2636b" else "Guarded pA",
                status="PASS" if f4_c5_ok else "FAIL",
                measured=(
                    f"{abs_f4_a * 1e15:.2f} fA @ 1.000 V"
                    if smu_mode == "2636b"
                    else f"{abs_f4_a * 1e12:.4f} pA @ 1.000 V"
                ),
                expected=(
                    f"< {S4_MAX_OPEN_LEAKAGE_2636B_A * 1e15:.1f} fA"
                    if smu_mode == "2636b"
                    else f"< {S4_MAX_OPEN_LEAKAGE_2602B_A * 1e12:.1f} pA"
                ),
                detail="Permanent Murata GJM1885C 10.0 pF +/-0.05 pF C0G capacitance & DC insulation witness on F4",
            )
        )

        # 9. Switched ADDR=511 True 4-Wire Kelvin Short (K1..K4 CRF03-1A -> solid-copper KELVIN_STAR)
        _select_cal_cob_dut(board, 511, meas_en=True)
        sequencer.drive_guarded_smu(
            "F1",
            0.0002,
            5.0e-3,
            True,
            guard_enabled=True,
            four_wire_sense=kelvin_four_wire,
            return_channel="F2",
        )
        s511_2w = bench.measure_guarded_smu("F1", four_wire_sense=False)
        s511_4w = bench.measure_guarded_smu(
            "F1",
            four_wire_sense=kelvin_four_wire,
            sense_hi_channel="S1" if kelvin_four_wire else None,
            sense_lo_channel="S2" if kelvin_four_wire else None,
        )
        sequencer.drive_guarded_smu("F1", 0.0, 5.0e-3, False, return_channel="F2")
        r511_2w = float("inf") if abs(s511_2w.current_a) < 1e-9 else s511_2w.sensed_v / s511_2w.current_a
        r511_4w = float("inf") if abs(s511_4w.current_a) < 1e-9 else s511_4w.sensed_v / s511_4w.current_a
        r511_exp_2w = 2.0 * CAL_COB_REED_RON_OHMS + CAL_COB_KELVIN_STAR_OHMS
        short_511_ok = (
            (0.010 <= r511_2w <= 0.250)
            and ((0.0 <= r511_4w <= 0.005) if kelvin_four_wire else (0.010 <= r511_4w <= 0.250))
        )
        checks.append(
            QualificationCheck(
                name="switched_kelvin_short_addr511",
                category="Guarded Kelvin",
                status="PASS" if short_511_ok else "FAIL",
                measured=f"R_4w={r511_4w * 1e3:.2f} mohm (2-wire={r511_2w * 1e3:.1f} mohm), READY=1",
                expected=f"R_4w <= 5.0 mohm, 2-wire ~{r511_exp_2w * 1e3:.1f} mohm, READY=1",
                detail="ADDR=511 K1..K4 CRF03-1A coaxial reed 4-wire Kelvin short standard across F1/S1/S2/F2",
            )
        )

        # 10. Switched ADDR=1 True 4-Wire Kelvin Bridge: F1 -> K7 -> R2(22R) -> S1/R3(1.000k 0.05%) -> S2/R4(22R) -> K10 -> F2
        _select_cal_cob_dut(board, 1, meas_en=True)
        v_kelvin = 0.500
        sequencer.drive_guarded_smu(
            "F1",
            v_kelvin,
            1.0e-3,
            True,
            guard_enabled=True,
            four_wire_sense=kelvin_four_wire,
            return_channel="F2",
        )
        sample_2w = bench.measure_guarded_smu("F1", four_wire_sense=False)
        sample_kelvin = bench.measure_guarded_smu(
            "F1",
            four_wire_sense=kelvin_four_wire,
            sense_hi_channel="S1" if kelvin_four_wire else None,
            sense_lo_channel="S2" if kelvin_four_wire else None,
        )
        sequencer.drive_guarded_smu("F1", 0.0, 1.0e-3, False, return_channel="F2")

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
        r_2w_exp = (
            CAL_COB_R2_MUX_OHMS
            + CAL_COB_R3_KELVIN_OHMS
            + CAL_COB_R4_MUX_OHMS
            + 2.0 * CAL_COB_REED_RON_OHMS
        )
        kelvin_ok = (
            (995.0 <= r_meas <= 1005.0)
            and (r_2w_exp * 0.98 <= r_2w <= r_2w_exp * 1.02)
        )
        checks.append(
            QualificationCheck(
                name="kelvin_4wire_r2_r3_r4",
                category="Guarded Kelvin",
                status="PASS" if kelvin_ok else "FAIL",
                measured=f"R_meas={r_meas:.2f} ohm (2-wire={r_2w:.2f} ohm), READY=1",
                expected="1000.00 +/- 5.00 ohm (canceling 44.07 ohm force-lead + reed Ron)",
                detail=(
                    "ADDR=1 K7..K10 4-wire remote Kelvin sense on S1-S2 canceled R2+R4+2*Ron=44.07 ohm error"
                    if kelvin_four_wire
                    else "2-wire local sense failed with +44.07 ohm (+4.4%) series lead error"
                ),
            )
        )

        # 11. Switched ADDR=3 Programmed-Antifuse Signature R5 = 1 Gohm on F1/S1 -> GND (1.00 nA @ 1.00 V)
        _select_cal_cob_dut(board, 3, meas_en=True)
        sequencer.drive_guarded_smu("F1", 1.000, 100.0e-9, True, guard_enabled=True)
        s_r5 = bench.measure_guarded_smu("F1")
        sequencer.drive_guarded_smu("F1", 0.0, 100.0e-9, False)
        i_r5_na = s_r5.current_a * 1e9
        r5_ok = 0.92 <= i_r5_na <= 1.08
        checks.append(
            QualificationCheck(
                name="antifuse_1g_r5_addr3",
                category="Guarded nA",
                status="PASS" if r5_ok else "FAIL",
                measured=f"{i_r5_na:.4f} nA @ 1.000 V, READY=1",
                expected="1.000 +/- 0.080 nA (1.00 Gohm), READY=1",
                detail="ADDR=3 K1/K2/K12 Ohmite HVC0805 1.00 Gohm 1% high-Z standard on F1/S1",
            )
        )

        # 12. Switched ADDR=2 Sub-pA / pA Standard R1 = 100 Gohm on F1/S1 -> GND at 1.000 V (10.00 pA)
        _select_cal_cob_dut(board, 2, meas_en=True)
        sequencer.drive_guarded_smu("F1", 1.000, 10.0e-9, True, guard_enabled=True)
        s_f1_1v = bench.measure_guarded_smu("F1")
        sequencer.drive_guarded_smu("F1", 0.0, 10.0e-9, False)
        i_f1_pa = s_f1_1v.current_a * 1e12
        tol_pa = 1.0 if smu_mode == "2636b" else 3.5
        f1_1v_ok = 10.0 - tol_pa <= i_f1_pa <= 10.0 + tol_pa
        checks.append(
            QualificationCheck(
                name="high_z_100g_r1_10pa_at_1v",
                category="Guarded pA",
                status="PASS" if f1_1v_ok else "FAIL",
                measured=f"{i_f1_pa:.3f} pA @ 1.000 V, READY=1",
                expected=f"10.00 +/- {tol_pa:.2f} pA (100 Gohm), READY=1",
                detail="ADDR=2 K1/K2/K11 Ohmite HVC1206 100 Gohm precision standard on F1/S1 at 1.000 V",
            )
        )

        # 13. 100 fA @ 10 mV Sub-Threshold CBCM Calibration Point across R1 = 100 Gohm (ADDR=2)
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
                    detail="Keithley 2636B 100 fA @ 10 mV direct electrometer calibration on ADDR=2 F1/S1",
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

        # 14. Switched ADDR=256 Discrete Reference NMOS Q1 (BSS138: D=F1/S1, G=F2/S2, S=F3/S3)
        _select_cal_cob_dut(board, 256, meas_en=True)
        sequencer.drive_guarded_smu("F3", 0.000, 5.0e-3, True, guard_enabled=True)
        sequencer.drive_guarded_smu("F2", 0.000, 100.0e-6, True, guard_enabled=True)
        sequencer.drive_guarded_smu("F1", 1.000, 5.0e-3, True, guard_enabled=True, return_channel="F3")
        s_q1_off = bench.measure_guarded_smu("F1")
        sequencer.drive_guarded_smu("F2", 2.500, 100.0e-6, True, guard_enabled=True)
        s_q1_on = bench.measure_guarded_smu("F1")
        sequencer.drive_guarded_smu("F1", 0.0, 5.0e-3, False, return_channel="F3")
        sequencer.drive_guarded_smu("F2", 0.0, 100.0e-6, False)
        sequencer.drive_guarded_smu("F3", 0.0, 5.0e-3, False)

        id_off_pa = abs(s_q1_off.current_a) * 1e12
        id_on_ma = s_q1_on.current_a * 1e3
        q1_ok = (id_off_pa < 50.0) and (0.50 <= id_on_ma <= 4.90)
        checks.append(
            QualificationCheck(
                name="reference_nmos_q1_addr256",
                category="Guarded MOSFET",
                status="PASS" if q1_ok else "FAIL",
                measured=f"I_off={id_off_pa:.3f} pA (Vg=0V), I_on={id_on_ma:.3f} mA (Vg=2.5V), READY=1",
                expected="I_off < 50 pA, 0.50 <= I_on <= 4.90 mA @ Vds=1.0 V, READY=1",
                detail="ADDR=256 K1/K2/K5/K6/K15..K18 BSS138 reference 3-terminal Kelvin NMOS check",
            )
        )

        # Return coaxial reed-relay matrix to all-open (ADDR=510, MEAS_EN=0) before power-down
        _select_cal_cob_dut(board, 510, meas_en=False, ro_en=False)
    except MuxNotReadyError as err:
        aborted = True
        checks.append(
            QualificationCheck(
                name="guarded_relay_ready",
                category="Guarded acquisition",
                status="FAIL",
                measured=str(err),
                expected="READY=1 before enabling a guarded source",
                detail="Relay settling timed out with guarded outputs parked",
            )
        )
    except _DarkSelectionError as err:
        aborted = True
        checks.append(
            QualificationCheck(
                name="guarded_dark_mode",
                category="Guarded acquisition",
                status="FAIL",
                measured=str(err),
                expected="Requested calibration selection with MEAS_EN=1",
                detail="Guarded samples skipped because the calibration-board LED inhibit was unverified",
            )
        )
    finally:
        sequencer.safe_power_down(board)
        if owned_transport is not None:
            owned_transport.close()

    # 15. Post-Shutdown Back-Powering, Zero-Hot-Switching & Safe Zero-Volt Verification
    dvdd_end, _ = bench.read_supply_rail("DVDD")
    vdd_end, _ = bench.read_supply_rail("VDD")
    bp_list = (
        bench.backpower_violations
        if isinstance(bench, SimulatedCalCobBench)
        else []
    )
    hs_list = (
        bench.hot_switch_violations
        if isinstance(bench, SimulatedCalCobBench)
        else []
    )
    shutdown_ok = (
        (abs(dvdd_end) < 1e-4)
        and (abs(vdd_end) < 1e-4)
        and (len(bp_list) == 0)
        and (len(hs_list) == 0)
    )
    checks.append(
        QualificationCheck(
            name="safe_power_down_zero_backpower",
            category="Safety",
            status="PASS" if shutdown_ok else "FAIL",
            measured=(
                f"DVDD={dvdd_end:.3f} V, VDD={vdd_end:.3f} V, "
                f"backpower_events={len(bp_list)}, hotswitch_events={len(hs_list)}"
            ),
            expected="DVDD=0.000 V, VDD=0.000 V, 0 backpower & 0 hot-switch events",
            detail="All reed relays parked open -> SMUs -> controller IOs -> VDD/DVDD powered down safely",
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
