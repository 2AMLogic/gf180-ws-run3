# SPDX-License-Identifier: Apache-2.0
"""Step-0 Cold-COB Power-Short Screen, Back-Powering Prevention & Safe Sequencer.

Addresses two critical wafer.space GF180MCU Run 1 / Run 2 COB bring-up hazards:

1. **Undetected COB power-to-GND shorts**: The factory COB wire-bond tester does
   not screen power-to-GND shorts (3 of 6 samples in one Run 1/2 batch arrived
   with rail-to-GND shorts, and applying an un-limited 6 V supply burned the COB
   glob-top epoxy). :meth:`ColdCobSafetySequencer.run_cold_check` probes every
   supply and HV pin (``DVDD``, ``VDD``, ``VPP``, ``VDDH_I``, ``VDDH_II``,
   ``VDDH_III``, ``VPROG``, ``PUMP_OUT``) at ``<= 20 mV`` with ``<= 1.0 mA``
   hard compliance (``<= 20 uW`` max dissipation, strictly below silicon PN
   junction turn-on) and aborts immediately if ``R_shunt < 500 ohm`` or
   ``|I| >= 0.9 mA``.
2. **``gf180mcu_fd_io`` upper clamp back-powering**: Driving ``3.3 V`` digital
   GPIOs or ``asig_5p0`` (``F1``-``F4``, ``S1``-``S4``, ``GUARD``) SMUs while
   ``DVDD`` is unpowered forward-biases the pad-cell upper ``diode_pd2nw_06v0``
   clamps into ``DVDD``. :class:`ColdCobSafetySequencer` enforces strict
   power-up and power-down ordering so ``DVDD`` is always energized before any
   controller GPIO or SMU is released, and every HV / analog SMU and digital IO
   is zeroed and parked before ``VDD`` / ``DVDD`` ramp down to ``0 V``.

Verification scope (``SimulatedCalCobBench`` vs. live hardware):
   Offline unit tests against :class:`SimulatedCalCobBench` validate the
   sequencer's state-machine ordering, threshold arithmetic (``20 mV`` probe,
   ``1.0 mA`` compliance, ``0.9 mA`` abort below compliance saturation,
   ``500 ohm`` minimum shunt), and SCPI/TSP command formatting — they are
   evidence about the software model, not physical instrument settling,
   range-change transients, or cable/triaxial leakage. Before applying power to
   a real silicon COB, run ``wsboard cold-check`` and ``wsboard qualify-fixture``
   against the live bench instruments (``Keysight E36312A`` + ``Keithley
   2602B/2636B``) mated to the passive ``board/cal_cob.kicad_pcb`` coupon to
   verify physical instrument behavior end-to-end.
"""

from __future__ import annotations

import json
import math
import socket
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .die_model import DieInterface
from .firmware_sim import FirmwareSimTransport, Ina228Model
from .hooks import InstrumentHooks
from .protocol import HV_PATHS, SELECTS

if TYPE_CHECKING:
    from .client import Board

COLD_SCREEN_RAILS: tuple[str, ...] = (
    "DVDD",
    "VDD",
    "VPP",
    "VDDH_I",
    "VDDH_II",
    "VDDH_III",
    "VPROG",
    "PUMP_OUT",
)
SUPPLY_RAILS: tuple[str, ...] = ("DVDD", "VDD")
HV_RAILS: tuple[str, ...] = (
    "VPP",
    "VDDH_I",
    "VDDH_II",
    "VDDH_III",
    "VPROG",
    "PUMP_OUT",
)
GUARDED_CHANNELS: tuple[str, ...] = (
    "F1",
    "F2",
    "F3",
    "F4",
    "S1",
    "S2",
    "S3",
    "S4",
    "GUARD",
)

MAX_COLD_PROBE_VOLTAGE_V: float = 0.020
MAX_COLD_COMPLIANCE_A: float = 1.0e-3
DEFAULT_COLD_PROBE_VOLTAGE_V: float = 0.020
DEFAULT_COLD_COMPLIANCE_A: float = 1.0e-3
DEFAULT_MIN_SHUNT_OHMS: float = 500.0
DEFAULT_ABORT_CURRENT_A: float = 0.9e-3

NOMINAL_DIE_SUPPLY_V: float = 3.300
DEFAULT_SUPPLY_CURRENT_LIMIT_A: float = 0.050
DEFAULT_MAX_QUIESCENT_CURRENT_A: float = 0.020
DVDD_MIN_POWERED_V: float = 2.700
DIODE_PD2NW_06V0_VF_V: float = 0.600

# Exact board/board.kicad_pcb & board/cal_cob.kicad_pcb passive circuit constants
BOARD_R_VPP_SERIES_OHMS: float = 10.0e3
BOARD_R_VPP_MON_DIV_OHMS: float = 1.84e6
BOARD_R_VPROG_SERIES_OHMS: float = 1.0
BOARD_R_VPROG_MON_DIV_OHMS: float = 22.0e3
BOARD_R_PUMP_SERIES_OHMS: float = 10.0e3
BOARD_R_PUMP_MON_DIV_OHMS: float = 2.00e6

CAL_COB_R1_100G_OHMS: float = 100.0e9
CAL_COB_R2_MUX_OHMS: float = 22.0
CAL_COB_R3_KELVIN_OHMS: float = 1000.0
CAL_COB_R4_MUX_OHMS: float = 22.0
CAL_COB_R5_1G_OHMS: float = 1.0e9
CAL_COB_R6_VPP_OHMS: float = 100.0e3
CAL_COB_R7_VPROG_OHMS: float = 220.0
CAL_COB_R8_PUMP_PULLUP_OHMS: float = 100.0e3
CAL_COB_R9_QUIESCENT_OHMS: float = 3.30e3
CAL_COB_R10_CLK_RO_OHMS: float = 100.0
CAL_COB_R11_SPI_OHMS: float = 100.0
CAL_COB_R12_CS_READY_OHMS: float = 1.00e3
CAL_COB_S4_BASELINE_LEAKAGE_A: float = 3.5e-15  # 3.5 fA Virgin-PTFE / bare-ENIG guarded floor


class SafetyError(RuntimeError):
    """Base exception raised when a COB or bench safety invariant fails."""


class ColdShortError(SafetyError):
    """Raised when Step-0 cold impedance screening detects a low-impedance short."""

    def __init__(self, message: str, report: ColdCheckReport) -> None:
        super().__init__(message)
        self.report = report


class BackPoweringError(SafetyError):
    """Raised when an IO or SMU action would back-power DVDD via diode_pd2nw_06v0."""


class QuiescentCurrentError(SafetyError):
    """Raised when post-ramp quiescent I_DD exceeds the configured safety limit."""


@dataclass(frozen=True)
class RailColdSample:
    """One Step-0 cold-COB low-voltage impedance measurement on a single rail."""

    rail: str
    forced_v: float
    measured_v: float
    measured_i_a: float
    r_shunt_ohms: float
    compliance_tripped: bool
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, object]:
        r_val: float | str = (
            "inf" if math.isinf(self.r_shunt_ohms) else round(self.r_shunt_ohms, 3)
        )
        return {
            "rail": self.rail,
            "forced_v": round(self.forced_v, 6),
            "measured_v": round(self.measured_v, 6),
            "measured_i_a": round(self.measured_i_a, 12),
            "r_shunt_ohms": r_val,
            "compliance_tripped": self.compliance_tripped,
            "passed": self.passed,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class ColdCheckReport:
    """Structured result of the Step-0 Cold-COB power-short screen."""

    passed: bool
    probe_voltage_v: float
    compliance_a: float
    min_shunt_ohms: float
    abort_current_a: float
    samples: tuple[RailColdSample, ...]
    aborted_rail: str | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "probe_voltage_v": self.probe_voltage_v,
            "compliance_a": self.compliance_a,
            "min_shunt_ohms": self.min_shunt_ohms,
            "abort_current_a": self.abort_current_a,
            "aborted_rail": self.aborted_rail,
            "reason": self.reason,
            "samples": [s.to_dict() for s in self.samples],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    def to_markdown(self) -> str:
        verdict = "PASS" if self.passed else f"ABORT ({self.aborted_rail})"
        lines = [
            f"# Step-0 Cold-COB Safety Screen: **{verdict}**",
            "",
            f"- Probe envelope: `{self.probe_voltage_v * 1e3:.1f} mV`, "
            f"`<= {self.compliance_a * 1e3:.2f} mA` compliance "
            f"(`R_shunt >= {self.min_shunt_ohms:.0f} ohm`, `|I| < {self.abort_current_a * 1e3:.2f} mA`)",
        ]
        if self.reason:
            lines.append(f"- Reason: {self.reason}")
        lines.extend(
            [
                "",
                "| Rail | Forced (mV) | Measured (mV) | Current (uA) | R_shunt (ohm) | Status | Detail |",
                "|---|---:|---:|---:|---:|---|---|",
            ]
        )
        for s in self.samples:
            r_str = ">1e9" if s.r_shunt_ohms >= 1e9 else f"{s.r_shunt_ohms:.1f}"
            status = "PASS" if s.passed else "FAIL"
            lines.append(
                f"| `{s.rail}` | {s.forced_v * 1e3:.2f} | {s.measured_v * 1e3:.2f} | "
                f"{s.measured_i_a * 1e6:.3f} | {r_str} | **{status}** | {s.detail} |"
            )
        return "\n".join(lines)

    def to_text(self) -> str:
        verdict = "PASS" if self.passed else f"FAIL ({self.aborted_rail}: {self.reason})"
        rows = [f"cold-check {verdict}"]
        for s in self.samples:
            r_str = ">1e9" if s.r_shunt_ohms >= 1e9 else f"{s.r_shunt_ohms:.1f}"
            tag = "ok" if s.passed else "SHORT"
            rows.append(
                f"  {tag:5s} {s.rail:8s} V={s.measured_v * 1e3:6.2f} mV  "
                f"I={s.measured_i_a * 1e6:8.3f} uA  R={r_str} ohm"
            )
        return "\n".join(rows)


@dataclass(frozen=True)
class GuardedSmuSample:
    """One measurement from a guarded SMU channel (Keithley 2636B or 2602B)."""

    channel: str
    forced_v: float
    sensed_v: float
    current_a: float
    guard_enabled: bool
    four_wire_sense: bool


@dataclass(frozen=True)
class PowerSequenceEvent:
    """Ordered audit-trail entry recorded during safe power-up and power-down."""

    step: int
    phase: str
    action: str
    target: str
    dvdd_v: float
    vdd_v: float
    detail: str


class BenchInstrumentSuite(ABC):
    """Protocol-agnostic interface for external bench supplies and SMUs."""

    @abstractmethod
    def cold_probe_rail(
        self, rail: str, voltage_v: float, compliance_a: float
    ) -> tuple[float, float, bool]:
        """Apply ``voltage_v`` with ``compliance_a`` limit to ``rail`` while cold,
        measure ``(measured_v, measured_i_a, compliance_tripped)``, and return the
        probe channel to ``0 V`` / output-off."""

    @abstractmethod
    def set_supply_rail(
        self, rail: str, voltage_v: float, current_limit_a: float, enabled: bool
    ) -> None:
        """Configure ``DVDD`` or ``VDD`` supply level, current limit, and output enable."""

    @abstractmethod
    def read_supply_rail(self, rail: str) -> tuple[float, float]:
        """Return ``(voltage_v, current_a)`` on ``DVDD`` or ``VDD``."""

    @abstractmethod
    def set_hv_channel(
        self, rail: str, voltage_v: float, current_limit_a: float, enabled: bool
    ) -> None:
        """Configure one HV / analog bias SMU or supply channel (``VPP``, ``VPROG``, ``VDDH_*``)."""

    @abstractmethod
    def measure_hv_channel(self, rail: str) -> tuple[float, float]:
        """Return ``(voltage_v, current_a)`` measured by the HV source on ``rail``."""

    @abstractmethod
    def set_guarded_smu(
        self,
        channel: str,
        voltage_v: float,
        current_limit_a: float,
        enabled: bool,
        *,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
    ) -> None:
        """Configure a guarded triaxial/SMA SMU channel on ``F1``..``S4`` or ``GUARD``."""

    @abstractmethod
    def measure_guarded_smu(
        self,
        channel: str,
        *,
        four_wire_sense: bool = False,
        sense_hi_channel: str | None = None,
        sense_lo_channel: str | None = None,
    ) -> GuardedSmuSample:
        """Measure ``(forced_v, sensed_v, current_a)`` on a guarded SMU channel."""

    @abstractmethod
    def park_all_outputs(self) -> None:
        """Emergency-zero and disable every bench SMU and power supply output."""


def parse_host_port(endpoint: str, default_port: int = 5025) -> tuple[str, int]:
    """Parse ``HOST`` or ``HOST:PORT`` for raw-socket SCPI/TSP instruments (`:5025`)."""
    host, sep, port_str = endpoint.rpartition(":")
    if sep and host and port_str.isdigit():
        return host, int(port_str)
    return endpoint, default_port


class RawSocketEndpoint:
    """Minimal line-oriented TCP raw-socket `:5025` transport for SCPI and Keithley TSP."""

    def __init__(self, host: str, port: int = 5025, timeout: float = 5.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self._sock: socket.socket | None = None
        self._reader = None

    def connect(self) -> None:
        if self._sock is None:
            self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
            self._sock.settimeout(self.timeout)
            self._reader = self._sock.makefile("r", encoding="ascii", newline="\n")

    def write(self, command: str) -> None:
        self.connect()
        assert self._sock is not None
        line = command.rstrip("\r\n") + "\n"
        self._sock.sendall(line.encode("ascii"))

    def query(self, command: str) -> str:
        self.write(command)
        assert self._reader is not None
        reply = self._reader.readline()
        if not reply:
            raise OSError(f"SCPI/TSP socket {self.host}:{self.port} closed without reply to {command!r}")
        return reply.strip()

    def close(self) -> None:
        if self._reader is not None:
            try:
                self._reader.close()
            finally:
                self._reader = None
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None

    def __enter__(self) -> RawSocketEndpoint:
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class ScpiTspBenchAdapter(BenchInstrumentSuite):
    """SCPI / Keithley TSP `:5025` raw-socket adapter for E36312A + 2602B/2636B + INA228/JS220.

    ``scpi_supply`` speaks SCPI to a Keysight ``E36312A`` 3-channel supply (Ch 1 = ``DVDD``,
    Ch 2 = ``VDD``, Ch 3 = ``VDDH_I..III``). ``tsp_smu`` speaks Keithley TSP to a ``2602B``
    or ``2636B`` dual-channel System SourceMeter (`smua`, `smub`). Both accept either a
    :class:`RawSocketEndpoint` or any object implementing ``write(cmd)`` and ``query(cmd)``.
    """

    SUPPLY_CHANNELS: Mapping[str, int] = {
        "DVDD": 1,
        "VDD": 2,
        "VDDH_I": 3,
        "VDDH_II": 3,
        "VDDH_III": 3,
    }

    def __init__(
        self,
        scpi_supply: RawSocketEndpoint | object,
        tsp_smu: RawSocketEndpoint | object,
        *,
        current_monitor: Callable[[str], float] | None = None,
        hv_smu_channels: Mapping[str, str] | None = None,
        guarded_smu_channels: Mapping[str, str] | None = None,
    ) -> None:
        self.scpi = scpi_supply
        self.tsp = tsp_smu
        self.current_monitor = current_monitor
        self.hv_smu_channels = dict(
            hv_smu_channels or {"VPP": "smua", "VPROG": "smub", "PUMP_OUT": "smua"}
        )
        self.guarded_smu_channels = dict(
            guarded_smu_channels
            or {
                "F1": "smua",
                "S1": "smua",
                "F2": "smua",
                "S2": "smua",
                "F3": "smub",
                "S3": "smub",
                "F4": "smua",
                "S4": "smua",
                "GUARD": "smub",
            }
        )
        self._last_forced_v: dict[str, float] = {}
        self._last_guard_on: dict[str, bool] = {}

    @classmethod
    def from_addresses(
        cls,
        scpi_supply_addr: str,
        tsp_smu_addr: str,
        *,
        timeout: float = 5.0,
        current_monitor: Callable[[str], float] | None = None,
    ) -> ScpiTspBenchAdapter:
        s_host, s_port = parse_host_port(scpi_supply_addr, 5025)
        t_host, t_port = parse_host_port(tsp_smu_addr, 5025)
        return cls(
            RawSocketEndpoint(s_host, s_port, timeout=timeout),
            RawSocketEndpoint(t_host, t_port, timeout=timeout),
            current_monitor=current_monitor,
        )

    @staticmethod
    def _parse_iv(reply: str) -> tuple[float, float]:
        parts = [p.strip() for p in reply.replace("\t", ",").split(",") if p.strip()]
        if len(parts) < 2:
            raise ValueError(f"expected 'I, V' from TSP measure.iv(), got {reply!r}")
        return float(parts[0]), float(parts[1])

    def cold_probe_rail(
        self, rail: str, voltage_v: float, compliance_a: float
    ) -> tuple[float, float, bool]:
        smu = self.hv_smu_channels.get(rail, "smua")
        try:
            self.tsp.write(f"-- cold_probe {rail}")
            self.tsp.write(f"{smu}.source.output = {smu}.OUTPUT_OFF")
            self.tsp.write(f"{smu}.source.func = {smu}.OUTPUT_DCVOLTS")
            self.tsp.write(f"{smu}.sense = {smu}.SENSE_LOCAL")
            self.tsp.write(f"{smu}.source.limiti = {compliance_a:.6e}")
            self.tsp.write(f"{smu}.source.levelv = {voltage_v:.6f}")
            self.tsp.write(f"{smu}.source.output = {smu}.OUTPUT_ON")
            meas_i, meas_v = self._parse_iv(self.tsp.query(f"print({smu}.measure.iv())"))
            comp_raw = self.tsp.query(f"print(tostring({smu}.source.compliance))").strip().lower()
            tripped = comp_raw in ("true", "1")
            return meas_v, meas_i, tripped
        finally:
            self.tsp.write(f"{smu}.source.levelv = 0")
            self.tsp.write(f"{smu}.source.output = {smu}.OUTPUT_OFF")

    def set_supply_rail(
        self, rail: str, voltage_v: float, current_limit_a: float, enabled: bool
    ) -> None:
        ch = self.SUPPLY_CHANNELS[rail]
        self.scpi.write(f"INST:NSEL {ch}")
        self.scpi.write(f"CURR {current_limit_a:.6f}")
        self.scpi.write(f"VOLT {voltage_v:.6f}")
        self.scpi.write(f"OUTP {'ON' if enabled else 'OFF'}")

    def read_supply_rail(self, rail: str) -> tuple[float, float]:
        ch = self.SUPPLY_CHANNELS[rail]
        self.scpi.write(f"INST:NSEL {ch}")
        v = float(self.scpi.query("MEAS:VOLT?"))
        if self.current_monitor is not None and rail == "DVDD":
            i = float(self.current_monitor(rail))
        else:
            i = float(self.scpi.query("MEAS:CURR?"))
        return v, i

    def set_hv_channel(
        self, rail: str, voltage_v: float, current_limit_a: float, enabled: bool
    ) -> None:
        if rail in self.SUPPLY_CHANNELS and rail not in ("VPP", "VPROG", "PUMP_OUT"):
            self.set_supply_rail(rail, voltage_v, current_limit_a, enabled)
            return
        smu = self.hv_smu_channels.get(rail, "smua")
        self.tsp.write(f"{smu}.source.func = {smu}.OUTPUT_DCVOLTS")
        self.tsp.write(f"{smu}.sense = {smu}.SENSE_LOCAL")
        self.tsp.write(f"{smu}.source.limiti = {current_limit_a:.6e}")
        self.tsp.write(f"{smu}.source.levelv = {voltage_v:.6f}")
        self.tsp.write(f"{smu}.source.output = {smu}.{'OUTPUT_ON' if enabled else 'OUTPUT_OFF'}")

    def measure_hv_channel(self, rail: str) -> tuple[float, float]:
        if rail in self.SUPPLY_CHANNELS and rail not in ("VPP", "VPROG", "PUMP_OUT"):
            return self.read_supply_rail(rail)
        smu = self.hv_smu_channels.get(rail, "smua")
        meas_i, meas_v = self._parse_iv(self.tsp.query(f"print({smu}.measure.iv())"))
        return meas_v, meas_i

    def set_guarded_smu(
        self,
        channel: str,
        voltage_v: float,
        current_limit_a: float,
        enabled: bool,
        *,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
    ) -> None:
        smu = self.guarded_smu_channels.get(channel, "smua")
        sense_mode = f"{smu}.SENSE_REMOTE" if four_wire_sense else f"{smu}.SENSE_LOCAL"
        self.tsp.write(f"{smu}.source.func = {smu}.OUTPUT_DCVOLTS")
        self.tsp.write(f"{smu}.sense = {sense_mode}")
        self.tsp.write(
            f"{smu}.source.offmode = {smu}.{'OUTPUT_HIGH_Z' if guard_enabled else 'OUTPUT_NORMAL'}"
        )
        self.tsp.write(f"{smu}.source.limiti = {current_limit_a:.6e}")
        self.tsp.write(f"{smu}.source.levelv = {voltage_v:.6f}")
        self.tsp.write(f"{smu}.source.output = {smu}.{'OUTPUT_ON' if enabled else 'OUTPUT_OFF'}")
        if return_channel is not None:
            ret_smu = self.guarded_smu_channels.get(return_channel, "smub")
            if ret_smu != smu:
                self.tsp.write(f"{ret_smu}.source.func = {ret_smu}.OUTPUT_DCVOLTS")
                self.tsp.write(f"{ret_smu}.source.limiti = {current_limit_a:.6e}")
                self.tsp.write(f"{ret_smu}.source.levelv = 0.000000")
                self.tsp.write(
                    f"{ret_smu}.source.output = {ret_smu}.{'OUTPUT_ON' if enabled else 'OUTPUT_OFF'}"
                )
        self._last_forced_v[channel] = voltage_v if enabled else 0.0
        self._last_guard_on[channel] = guard_enabled

    def measure_guarded_smu(
        self,
        channel: str,
        *,
        four_wire_sense: bool = False,
        sense_hi_channel: str | None = None,
        sense_lo_channel: str | None = None,
    ) -> GuardedSmuSample:
        smu = self.guarded_smu_channels.get(channel, "smua")
        sense_mode = f"{smu}.SENSE_REMOTE" if four_wire_sense else f"{smu}.SENSE_LOCAL"
        self.tsp.write(f"{smu}.sense = {sense_mode}")
        meas_i, meas_v = self._parse_iv(self.tsp.query(f"print({smu}.measure.iv())"))
        return GuardedSmuSample(
            channel=channel,
            forced_v=self._last_forced_v.get(channel, meas_v),
            sensed_v=meas_v,
            current_a=meas_i,
            guard_enabled=self._last_guard_on.get(channel, True),
            four_wire_sense=four_wire_sense,
        )

    def park_all_outputs(self) -> None:
        for smu in ("smua", "smub"):
            self.tsp.write(f"{smu}.source.levelv = 0")
            self.tsp.write(f"{smu}.source.output = {smu}.OUTPUT_OFF")
        for ch in (1, 2, 3):
            self.scpi.write(f"INST:NSEL {ch}")
            self.scpi.write("VOLT 0.000000")
            self.scpi.write("OUTP OFF")


class CalCobCouponDieInterface(DieInterface):
    """DieInterface emulating the passive ``board/cal_cob.kicad_pcb`` qualification coupon.

    Wires ``R10`` (`CLK -> RO_OUT`), ``R11`` (`SPI_MOSI -> SPI_MISO`), and ``R12``
    (`CS_N_AF -> READY`) directly into :class:`~wsboard.firmware_sim.FirmwareSimTransport`,
    and propagates ``reversed_pin_mating`` (`cob_pin = mb_pin` instead of ``71 - mb_pin``)
    plus ``diode_pd2nw_06v0`` back-powering checks whenever ``bench`` is attached.
    """

    def __init__(self, bench: SimulatedCalCobBench) -> None:
        self.bench = bench
        self.powered = False
        self.clock_on = False
        self.clock_hz = 0
        self.selects = dict.fromkeys(SELECTS, True)
        self.default_ro_gate_ms = 100

    def transfer(
        self,
        select: str,
        mosi: bytes,
        *,
        sclk_hz: int,
        cs_us: int = 0,
        time_us: int = 0,
    ) -> bytes:
        self.bench.record_digital_activity(f"SPI_XFER_{select}", 3.3 if mosi else 0.0)
        if self.bench.reversed_pin_mating:
            # Under un-mirrored mating, MB pins 68/69 (SPI_MOSI/SPI_MISO) land on COB pins
            # 68/69 (CS_N_SEL / CS_N_AUX, open on cal_cob) instead of COB pins 3/2 (R11)!
            return bytes(len(mosi))
        # Healthy cal_cob R11 (100 ohm) echoes SPI_MOSI -> SPI_MISO byte-for-byte.
        return bytes(mosi)

    def set_select(self, select: str, level: bool) -> None:
        self.selects[select] = level
        self.bench.sync_firmware_monitors()

    def set_clock(self, on: bool, hz: int) -> None:
        self.clock_on = on
        self.clock_hz = hz if on else 0
        if on and hz > 0:
            self.bench.record_digital_activity("CLK", 3.3)
        self.bench.sync_firmware_monitors()

    def set_power(self, on: bool) -> None:
        self.powered = on
        self.bench.on_board_die_enable(on)

    def reset(self) -> None:
        self.bench.sync_firmware_monitors()


@dataclass
class _ChannelSetting:
    voltage_v: float = 0.0
    current_limit_a: float = 1.0e-3
    enabled: bool = False
    guard_enabled: bool = True
    four_wire_sense: bool = False
    return_channel: str | None = None


class _DynamicEdgeCounts(dict):
    """Mapping for SimHardware.edge_counts that computes CLK->RO_OUT edges per gate."""

    def __init__(self, bench: SimulatedCalCobBench) -> None:
        super().__init__()
        self._bench = bench

    def get(self, key: str, default: int = 0) -> int:
        if key == "RO_OUT":
            return self._bench.current_ro_edge_count()
        return super().get(key, default)


class _DynamicAdcMillivolts(dict):
    """Mapping for SimHardware.adc_millivolts that computes divider voltages live on read."""

    def __init__(self, bench: SimulatedCalCobBench) -> None:
        super().__init__()
        self._bench = bench

    def get(self, key: str, default: int = 0) -> int:
        self._bench.sync_firmware_monitors()
        return super().get(key, default)


class _DynamicInputs(dict):
    """Mapping for SimHardware.inputs that computes R12 CS_N_AF->READY live on read."""

    def __init__(self, bench: SimulatedCalCobBench) -> None:
        super().__init__()
        self._bench = bench

    def get(self, key: str, default: bool = False) -> bool:
        self._bench.sync_firmware_monitors()
        return super().get(key, default)


class _DynamicIna228Model(Ina228Model):
    """INA228 I2C model synchronized live with SimulatedCalCobBench currents."""

    def __init__(self, bench: SimulatedCalCobBench) -> None:
        super().__init__()
        self._bench = bench

    def read(self, reg: int, count: int) -> bytes | None:
        self._bench.sync_firmware_monitors()
        return super().read(reg, count)


class SimulatedCalCobBench(BenchInstrumentSuite):
    """Physics-accurate simulated bench + ``board/cal_cob.kicad_pcb`` coupon with fault injection.

    Fault-injection knobs for deterministic CI testing:
      * ``rail_shunt_ohms``: map any rail (e.g. ``{"VDD": 8.0}`` or ``{"DVDD": 1.5}``) to an
        anomalous shunt resistance to ``GND`` to emulate a factory COB wire-bond/epoxy short.
      * ``open_guard``: simulate a disconnected driven ``GUARD`` ring / unguarded cable on
        ``S4`` (injecting ``open_guard_leakage_a``, default ``450 fA`` > ``20 fA`` spec).
      * ``s4_extra_leakage_a``: arbitrary additional leakage current on ``S4``.
      * ``reversed_pin_mating``: simulate mating a COB with un-mirrored ``n`` instead of
        ``71 - n`` pin numbering across ``J1``.
      * ``enforce_die_clamp_model``: models ``gf180mcu_fd_io`` upper ``diode_pd2nw_06v0``
        clamps into ``DVDD`` when an active CMOS die is fitted (or checks fixture sequencing
        discipline so zero signal/SMU ever drives ``> 0.3 V`` while ``DVDD < 2.7 V``).
    """

    def __init__(
        self,
        *,
        rail_shunt_ohms: Mapping[str, float] | None = None,
        open_guard: bool = False,
        open_guard_leakage_a: float = 450.0e-15,
        s4_extra_leakage_a: float = 0.0,
        reversed_pin_mating: bool = False,
        ro_gate_ms: int = 100,
    ) -> None:
        self.rail_shunt_ohms: dict[str, float] = dict(rail_shunt_ohms or {})
        self.open_guard = open_guard
        self.open_guard_leakage_a = open_guard_leakage_a
        self.s4_extra_leakage_a = s4_extra_leakage_a
        self.reversed_pin_mating = reversed_pin_mating
        self.ro_gate_ms = ro_gate_ms

        self.supplies: dict[str, _ChannelSetting] = {
            r: _ChannelSetting() for r in SUPPLY_RAILS
        }
        self.hv_channels: dict[str, _ChannelSetting] = {
            r: _ChannelSetting() for r in HV_RAILS
        }
        self.guarded_smus: dict[str, _ChannelSetting] = {
            c: _ChannelSetting() for c in GUARDED_CHANNELS
        }
        self.backpower_violations: list[str] = []
        self._transport: FirmwareSimTransport | None = None
        self._board_die_en: bool = False

    def create_firmware_transport(self) -> FirmwareSimTransport:
        """Create and bind a :class:`FirmwareSimTransport` wired to this ``cal_cob`` coupon."""
        die = CalCobCouponDieInterface(self)
        transport = FirmwareSimTransport(die=die)
        self.attach_firmware_transport(transport)
        return transport

    def attach_firmware_transport(self, transport: FirmwareSimTransport) -> None:
        self._transport = transport
        if not isinstance(transport.die, CalCobCouponDieInterface) or transport.die.bench is not self:
            coupon_die = CalCobCouponDieInterface(self)
            transport.die = coupon_die
            transport.hardware.die = coupon_die
        transport.hardware.edge_counts = _DynamicEdgeCounts(self)
        transport.hardware.adc_millivolts = _DynamicAdcMillivolts(self)
        transport.hardware.inputs = _DynamicInputs(self)
        transport.hardware.i2c_devices[Ina228Model.address] = _DynamicIna228Model(self)
        self.sync_firmware_monitors()

    @property
    def effective_dvdd_v(self) -> float:
        sup = self.supplies["DVDD"]
        ext_v = sup.voltage_v if sup.enabled else 0.0
        board_v = NOMINAL_DIE_SUPPLY_V if self._board_die_en else 0.0
        raw_v = max(ext_v, board_v)
        if "DVDD" in self.rail_shunt_ohms:
            r_short = max(self.rail_shunt_ohms["DVDD"], 1e-6)
            ilim = sup.current_limit_a if sup.enabled else DEFAULT_SUPPLY_CURRENT_LIMIT_A
            return min(raw_v, ilim * r_short)
        return raw_v

    @property
    def effective_vdd_v(self) -> float:
        sup = self.supplies["VDD"]
        ext_v = sup.voltage_v if sup.enabled else 0.0
        board_v = NOMINAL_DIE_SUPPLY_V if self._board_die_en else 0.0
        raw_v = max(ext_v, board_v)
        if "VDD" in self.rail_shunt_ohms:
            r_short = max(self.rail_shunt_ohms["VDD"], 1e-6)
            ilim = sup.current_limit_a if sup.enabled else DEFAULT_SUPPLY_CURRENT_LIMIT_A
            return min(raw_v, ilim * r_short)
        return raw_v

    def _nominal_cold_resistance_ohms(self, rail: str) -> float:
        """True cold DC shunt resistance seen on ``rail`` for a healthy ``cal_cob`` coupon."""
        if rail in self.rail_shunt_ohms:
            return max(float(self.rail_shunt_ohms[rail]), 1e-6)
        if self.reversed_pin_mating:
            # Under un-mirrored pin 1..70 mating:
            # - DVDD still lands on symmetric DVDD pins on several positions -> R9 (3.3k)
            # - VPP (MB pin 11) lands on COB pin 11 (VDD C2 1uF cap, DC open > 10 Mohm)
            # - VPROG (MB pin 19) lands on COB pin 19 (DVDD -> R9 3.3k)
            if rail == "DVDD":
                return CAL_COB_R9_QUIESCENT_OHMS
            if rail == "VPROG":
                return CAL_COB_R9_QUIESCENT_OHMS
            return 1.0e9

        if rail == "DVDD":
            # R9 (3.3 kohm) || (R8 100k + R_PUMP_SERIES 10k when K3 shorted = 110k) = 3.204 kohm
            return 1.0 / (
                1.0 / CAL_COB_R9_QUIESCENT_OHMS
                + 1.0 / (CAL_COB_R8_PUMP_PULLUP_OHMS + BOARD_R_PUMP_SERIES_OHMS)
            )
        if rail == "VDD":
            # C2 = 1 uF MLCC decoupling capacitor only -> > 100 Mohm DC insulation
            return 1.0e9
        if rail == "VPP":
            # R6 = 100 kohm on cal_cob (+ 10 kohm series when probed from VPP_PROT)
            return CAL_COB_R6_VPP_OHMS
        if rail == "VPROG":
            # R7 = 220 ohm on cal_cob — note: wait! Look at R7 = 220 ohm vs 500 ohm cold screen!
            # When K2 relay is DISARMED (cold state!), VPROG_SRC is OPEN at K2 NO contact (>1e9 ohm),
            # while on a real silicon die VPROG pad itself is >10 Mohm cold! On cal_cob, R7 is 220 ohm
            # behind K2, so probing VPROG_SRC with K2 open sees >1e9 ohm; probing the COB rail via
            # E36312A/SMU on real silicon sees >10 Mohm. For cal_cob VPROG_SRC cold check (K2 disarmed),
            # K2 open-circuits VPROG_SRC (>1e9 ohm) unless a board/COB short exists in rail_shunt_ohms!
            return 1.0e9
        if rail == "PUMP_OUT":
            # Behind R8 (100 kohm) to unpowered DVDD
            return CAL_COB_R8_PUMP_PULLUP_OHMS
        if rail in ("VDDH_I", "VDDH_II", "VDDH_III"):
            return 1.0e9
        return 1.0e9

    def _check_backpower(self, source_name: str, driven_v: float) -> None:
        if abs(driven_v) > 0.30 and self.effective_dvdd_v < DVDD_MIN_POWERED_V:
            msg = (
                f"{source_name} driven to {driven_v:.3f} V while DVDD={self.effective_dvdd_v:.3f} V "
                f"(< {DVDD_MIN_POWERED_V:.1f} V): forward-biases gf180mcu_fd_io diode_pd2nw_06v0 clamp!"
            )
            self.backpower_violations.append(msg)

    def record_digital_activity(self, signal: str, voltage_v: float) -> None:
        self._check_backpower(signal, voltage_v)

    def on_board_die_enable(self, enabled: bool) -> None:
        self._board_die_en = enabled
        self.sync_firmware_monitors()

    def current_ro_edge_count(self) -> int:
        if self._transport is None:
            return 0
        hw = self._transport.hardware
        if not hw.clock_on or hw.clock_hz <= 0 or self.effective_dvdd_v < DVDD_MIN_POWERED_V:
            return 0
        if self.reversed_pin_mating:
            # MB pin 63 (CLK) lands on COB pin 63 (unassigned spare) -> 0 edges on RO_OUT!
            return 0
        return round(hw.clock_hz * self.ro_gate_ms / 1000.0)

    def _compute_dvdd_current_a(self) -> float:
        v_dvdd = self.effective_dvdd_v
        if v_dvdd <= 0.0:
            return 0.0
        if "DVDD" in self.rail_shunt_ohms:
            r_s = max(self.rail_shunt_ohms["DVDD"], 1e-6)
            ilim = (
                self.supplies["DVDD"].current_limit_a
                if self.supplies["DVDD"].enabled
                else DEFAULT_SUPPLY_CURRENT_LIMIT_A
            )
            return min(v_dvdd / r_s, ilim)

        # R9 = 3.300 kohm baseline signature: 3.300 V / 3300 ohm = 1.000000 mA
        i_r9 = v_dvdd / CAL_COB_R9_QUIESCENT_OHMS
        if self.reversed_pin_mating:
            return i_r9

        # R8 = 100 kohm pull-up to PUMP_OUT -> R_PUMP_SERIES (10 kohm) -> K3 (shorted to GND vs 2.00 Mohm divider)
        pump_measuring = False
        if self._transport is not None:
            pump_measuring = not self._transport.hardware.pump_shorted
        if pump_measuring:
            i_r8 = v_dvdd / (
                CAL_COB_R8_PUMP_PULLUP_OHMS + BOARD_R_PUMP_SERIES_OHMS + BOARD_R_PUMP_MON_DIV_OHMS
            )
        else:
            i_r8 = v_dvdd / (CAL_COB_R8_PUMP_PULLUP_OHMS + BOARD_R_PUMP_SERIES_OHMS)
        return i_r9 + i_r8

    def sync_firmware_monitors(self) -> None:
        """Synchronize INA228 current, ADC dividers, and READY input on SimHardware."""
        if self._transport is None:
            return
        hw = self._transport.hardware
        v_dvdd = self.effective_dvdd_v
        i_dvdd = self._compute_dvdd_current_a()
        i_vdd = 0.0
        if "VDD" in self.rail_shunt_ohms and self.effective_vdd_v > 0:
            i_vdd = self.effective_vdd_v / max(self.rail_shunt_ohms["VDD"], 1e-6)

        ina = hw.i2c_devices.get(Ina228Model.address)
        if isinstance(ina, Ina228Model):
            ina.current_a = i_dvdd + i_vdd

        # VDIE_MON: 10k / (10k + 10k) = 1/2
        hw.adc_millivolts["VDIE_MON"] = round(v_dvdd * 1000.0 * 10000.0 / 20000.0)

        # VPP_MON: K1 armed connects VPP_SRC to VPP_PROT; K1 disarmed shorts VPP_PROT to GND
        vpp_armed = hw.hv_armed.get("VPP", False)
        vpp_ch = self.hv_channels["VPP"]
        v_vpp_prot = vpp_ch.voltage_v if (vpp_armed and vpp_ch.enabled) else 0.0
        hw.adc_millivolts["VPP_MON"] = round(v_vpp_prot * 1000.0 * 240000.0 / 1840000.0)

        # VPROG_MON: K2 armed connects VPROG_SRC -> 1.0 ohm -> VPROG (loaded by R7=220R || 22k divider)
        vprog_armed = hw.hv_armed.get("VPROG", False)
        vprog_ch = self.hv_channels["VPROG"]
        if vprog_armed and vprog_ch.enabled:
            if self.reversed_pin_mating:
                r_load = 1.0 / (1.0 / CAL_COB_R9_QUIESCENT_OHMS + 1.0 / BOARD_R_VPROG_MON_DIV_OHMS)
            else:
                r_load = 1.0 / (1.0 / CAL_COB_R7_VPROG_OHMS + 1.0 / BOARD_R_VPROG_MON_DIV_OHMS)
            v_vprog = vprog_ch.voltage_v * (r_load / (BOARD_R_VPROG_SERIES_OHMS + r_load))
        else:
            v_vprog = 0.0
        hw.adc_millivolts["VPROG_MON"] = round(v_vprog * 1000.0 * 12000.0 / 22000.0)

        # PUMP_MON: K3 shorted -> 0 mV; K3 measuring -> DVDD * 2.00M / (100k + 10k + 2.00M)
        if hw.pump_shorted or v_dvdd <= 0.0 or self.reversed_pin_mating:
            v_pump_div_in = 0.0
        else:
            v_pump_div_in = v_dvdd * (
                BOARD_R_PUMP_MON_DIV_OHMS
                / (
                    CAL_COB_R8_PUMP_PULLUP_OHMS
                    + BOARD_R_PUMP_SERIES_OHMS
                    + BOARD_R_PUMP_MON_DIV_OHMS
                )
            )
        hw.adc_millivolts["PUMP_MON"] = round(v_pump_div_in * 1000.0 * 400000.0 / 2000000.0)

        # R12 (1 kohm CS_N_AF <-> READY): READY follows CS_N_AF when powered & properly mated
        cs_af_high = hw.levels.get("CS_N_AF", True)
        hw.inputs["READY"] = bool(
            v_dvdd >= DVDD_MIN_POWERED_V and not self.reversed_pin_mating and cs_af_high
        )

    def cold_probe_rail(
        self, rail: str, voltage_v: float, compliance_a: float
    ) -> tuple[float, float, bool]:
        r_ohms = self._nominal_cold_resistance_ohms(rail)
        ideal_i = voltage_v / r_ohms
        if abs(ideal_i) >= compliance_a:
            meas_i = math.copysign(compliance_a, voltage_v)
            meas_v = meas_i * r_ohms
            return meas_v, meas_i, True
        return voltage_v, ideal_i, False

    def set_supply_rail(
        self, rail: str, voltage_v: float, current_limit_a: float, enabled: bool
    ) -> None:
        if rail not in self.supplies:
            raise KeyError(f"unknown supply rail {rail!r}")
        self.supplies[rail] = _ChannelSetting(
            voltage_v=voltage_v if enabled else 0.0,
            current_limit_a=current_limit_a,
            enabled=enabled,
        )
        self.sync_firmware_monitors()

    def read_supply_rail(self, rail: str) -> tuple[float, float]:
        if rail == "DVDD":
            return self.effective_dvdd_v, self._compute_dvdd_current_a()
        if rail == "VDD":
            v = self.effective_vdd_v
            if "VDD" in self.rail_shunt_ohms and v > 0:
                r_s = max(self.rail_shunt_ohms["VDD"], 1e-6)
                ilim = (
                    self.supplies["VDD"].current_limit_a
                    if self.supplies["VDD"].enabled
                    else DEFAULT_SUPPLY_CURRENT_LIMIT_A
                )
                return v, min(v / r_s, ilim)
            return v, 0.0
        raise KeyError(f"unknown supply rail {rail!r}")

    def set_hv_channel(
        self, rail: str, voltage_v: float, current_limit_a: float, enabled: bool
    ) -> None:
        if rail not in self.hv_channels:
            raise KeyError(f"unknown HV rail {rail!r}")
        if enabled and abs(voltage_v) > 0.30:
            self._check_backpower(f"HV:{rail}", voltage_v)
        self.hv_channels[rail] = _ChannelSetting(
            voltage_v=voltage_v if enabled else 0.0,
            current_limit_a=current_limit_a,
            enabled=enabled,
        )
        self.sync_firmware_monitors()

    def measure_hv_channel(self, rail: str) -> tuple[float, float]:
        ch = self.hv_channels[rail]
        if not ch.enabled:
            return 0.0, 0.0
        v_src = ch.voltage_v
        hw = self._transport.hardware if self._transport is not None else None
        if rail == "VPP":
            armed = hw.hv_armed.get("VPP", False) if hw is not None else True
            if not armed:
                # K1 disarmed: VPP_SRC contact is open -> 0 A
                return v_src, 0.0
            if self.reversed_pin_mating:
                # Lands on COB pin 11 (VDD C2 1 uF cap, open DC); only on-board 1.84M divider conducts
                i_total = v_src / BOARD_R_VPP_MON_DIV_OHMS
            else:
                r_cob_branch = BOARD_R_VPP_SERIES_OHMS + CAL_COB_R6_VPP_OHMS
                i_total = v_src / r_cob_branch + v_src / BOARD_R_VPP_MON_DIV_OHMS
            return v_src, min(i_total, ch.current_limit_a)
        if rail == "VPROG":
            armed = hw.hv_armed.get("VPROG", False) if hw is not None else True
            if not armed:
                return v_src, 0.0
            if self.reversed_pin_mating:
                r_par = 1.0 / (
                    1.0 / CAL_COB_R9_QUIESCENT_OHMS + 1.0 / BOARD_R_VPROG_MON_DIV_OHMS
                )
            else:
                r_par = 1.0 / (
                    1.0 / CAL_COB_R7_VPROG_OHMS + 1.0 / BOARD_R_VPROG_MON_DIV_OHMS
                )
            i_total = v_src / (BOARD_R_VPROG_SERIES_OHMS + r_par)
            return v_src, min(i_total, ch.current_limit_a)
        return v_src, 0.0

    def set_guarded_smu(
        self,
        channel: str,
        voltage_v: float,
        current_limit_a: float,
        enabled: bool,
        *,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
    ) -> None:
        if channel not in self.guarded_smus:
            raise KeyError(f"unknown guarded channel {channel!r}")
        if enabled and abs(voltage_v) > 0.30:
            self._check_backpower(f"GUARDED_SMU:{channel}", voltage_v)
        self.guarded_smus[channel] = _ChannelSetting(
            voltage_v=voltage_v if enabled else 0.0,
            current_limit_a=current_limit_a,
            enabled=enabled,
            guard_enabled=guard_enabled,
            four_wire_sense=four_wire_sense,
            return_channel=return_channel,
        )

    def measure_guarded_smu(
        self,
        channel: str,
        *,
        four_wire_sense: bool = False,
        sense_hi_channel: str | None = None,
        sense_lo_channel: str | None = None,
    ) -> GuardedSmuSample:
        ch = self.guarded_smus[channel]
        if not ch.enabled:
            return GuardedSmuSample(channel, 0.0, 0.0, 0.0, ch.guard_enabled, four_wire_sense)

        v_force = ch.voltage_v
        guard_ok = ch.guard_enabled and not self.open_guard

        if self.reversed_pin_mating:
            # Under un-mirrored 1..70 mating:
            # - F1..F4, S1..S3 (MB pins 37..43) land on COB pins 37..43 (unassigned spares -> OPEN!)
            # - S4 (MB pin 36) lands on COB pin 36 (GUARD ring -> low-impedance tie to GUARD!)
            if channel == "S4":
                i_mismated = min(v_force / 10.0, ch.current_limit_a)
                return GuardedSmuSample(channel, v_force, v_force, i_mismated, guard_ok, four_wire_sense)
            return GuardedSmuSample(channel, v_force, v_force, 0.0, guard_ok, four_wire_sense)

        if channel in ("F1", "S1"):
            # R1 = 100 Gohm to GND (10.0 pA @ 1.0 V, 100.0 fA @ 10.0 mV)
            leak = 0.0 if guard_ok else self.open_guard_leakage_a
            i_meas = v_force / CAL_COB_R1_100G_OHMS + leak
            return GuardedSmuSample(
                channel, v_force, v_force, min(i_meas, ch.current_limit_a), guard_ok, four_wire_sense
            )

        if channel == "F2":
            # True 4-wire Kelvin bridge: F2 -> R2 (22 ohm) -> S2 -> R3 (1.000 kohm) -> S3 -> R4 (22 ohm) -> F3
            r_total = CAL_COB_R2_MUX_OHMS + CAL_COB_R3_KELVIN_OHMS + CAL_COB_R4_MUX_OHMS
            i_meas = min(v_force / r_total, ch.current_limit_a)
            use_4w = four_wire_sense or (
                sense_hi_channel == "S2" and sense_lo_channel == "S3"
            )
            v_sensed = i_meas * CAL_COB_R3_KELVIN_OHMS if use_4w else v_force
            return GuardedSmuSample(
                channel, v_force, v_sensed, i_meas, guard_ok, use_4w
            )

        if channel == "F4":
            # R5 = 1 Gohm to GND (1.00 nA @ 1.0 V)
            i_meas = min(v_force / CAL_COB_R5_1G_OHMS, ch.current_limit_a)
            return GuardedSmuSample(channel, v_force, v_force, i_meas, guard_ok, four_wire_sense)

        if channel == "S4":
            # Intentionally OPEN inside driven GUARD ring (< 20 fA system leakage floor)
            leak = CAL_COB_S4_BASELINE_LEAKAGE_A + self.s4_extra_leakage_a
            if not guard_ok:
                leak += self.open_guard_leakage_a
            i_meas = math.copysign(leak, v_force) if v_force != 0.0 else 0.0
            return GuardedSmuSample(channel, v_force, v_force, i_meas, guard_ok, four_wire_sense)

        return GuardedSmuSample(channel, v_force, v_force, 0.0, guard_ok, four_wire_sense)

    def park_all_outputs(self) -> None:
        for r in list(self.hv_channels):
            self.hv_channels[r] = _ChannelSetting()
        for c in list(self.guarded_smus):
            self.guarded_smus[c] = _ChannelSetting()
        for r in list(self.supplies):
            self.supplies[r] = _ChannelSetting()
        self.sync_firmware_monitors()


class ColdCobSafetySequencer:
    """Enforces Step-0 cold impedance screening and back-powering-free rail sequencing."""

    def __init__(
        self,
        bench: BenchInstrumentSuite,
        *,
        probe_voltage_v: float = DEFAULT_COLD_PROBE_VOLTAGE_V,
        compliance_a: float = DEFAULT_COLD_COMPLIANCE_A,
        min_shunt_ohms: float = DEFAULT_MIN_SHUNT_OHMS,
        abort_current_a: float = DEFAULT_ABORT_CURRENT_A,
        supply_voltage_v: float = NOMINAL_DIE_SUPPLY_V,
        supply_current_limit_a: float = DEFAULT_SUPPLY_CURRENT_LIMIT_A,
        max_quiescent_current_a: float = DEFAULT_MAX_QUIESCENT_CURRENT_A,
        rails: tuple[str, ...] = COLD_SCREEN_RAILS,
    ) -> None:
        if not (0.0 < probe_voltage_v <= MAX_COLD_PROBE_VOLTAGE_V):
            raise ValueError(
                f"Step-0 cold probe voltage {probe_voltage_v} V exceeds {MAX_COLD_PROBE_VOLTAGE_V} V limit"
            )
        if not (0.0 < compliance_a <= MAX_COLD_COMPLIANCE_A):
            raise ValueError(
                f"Step-0 cold compliance {compliance_a} A exceeds {MAX_COLD_COMPLIANCE_A} A limit"
            )
        self.bench = bench
        self.probe_voltage_v = probe_voltage_v
        self.compliance_a = compliance_a
        self.min_shunt_ohms = min_shunt_ohms
        self.abort_current_a = abort_current_a
        self.supply_voltage_v = supply_voltage_v
        self.supply_current_limit_a = supply_current_limit_a
        self.max_quiescent_current_a = max_quiescent_current_a
        self.rails = rails

        self.io_released: bool = False
        self.last_cold_report: ColdCheckReport | None = None
        self.sequence_log: list[PowerSequenceEvent] = []

    def _log(self, phase: str, action: str, target: str, detail: str) -> None:
        dvdd_v, _ = self.bench.read_supply_rail("DVDD")
        vdd_v, _ = self.bench.read_supply_rail("VDD")
        self.sequence_log.append(
            PowerSequenceEvent(
                step=len(self.sequence_log) + 1,
                phase=phase,
                action=action,
                target=target,
                dvdd_v=round(dvdd_v, 4),
                vdd_v=round(vdd_v, 4),
                detail=detail,
            )
        )

    def run_cold_check(
        self, board: Board | None = None, *, raise_on_short: bool = False
    ) -> ColdCheckReport:
        """Execute Step-0 cold impedance screen (`<= 20 mV`, `<= 1.0 mA`) across all rails.

        Ensures the board and all bench supplies/SMUs are parked at ``0 V`` first, then
        probes each rail in order and aborts immediately if ``R_shunt < min_shunt_ohms``
        or ``|I| >= abort_current_a``.
        """
        self.io_released = False
        if board is not None and board.power_on():
            self.safe_power_down(board)
        else:
            self.bench.park_all_outputs()

        self._log(
            "cold-check",
            "park_all",
            "ALL",
            f"All rails at 0 V before {self.probe_voltage_v * 1e3:.1f} mV / "
            f"{self.compliance_a * 1e3:.2f} mA cold impedance screen",
        )

        samples: list[RailColdSample] = []
        aborted_rail: str | None = None
        abort_reason = ""

        for rail in self.rails:
            meas_v, meas_i, tripped = self.bench.cold_probe_rail(
                rail, self.probe_voltage_v, self.compliance_a
            )
            abs_i = abs(meas_i)
            r_shunt = math.inf if abs_i < 1e-15 else abs(meas_v) / abs_i
            short_detected = (
                tripped
                or abs_i >= self.abort_current_a
                or r_shunt < self.min_shunt_ohms
            )
            if short_detected:
                detail = (
                    f"SHORT / LOW IMPEDANCE: R_shunt={r_shunt:.2f} ohm (< {self.min_shunt_ohms:.0f} ohm) "
                    f"or |I|={abs_i * 1e3:.3f} mA (>= {self.abort_current_a * 1e3:.2f} mA)"
                )
            else:
                r_txt = ">1 Gohm" if r_shunt >= 1e9 else f"{r_shunt:.1f} ohm"
                detail = f"Cold shunt {r_txt} within safe envelope"

            sample = RailColdSample(
                rail=rail,
                forced_v=self.probe_voltage_v,
                measured_v=meas_v,
                measured_i_a=meas_i,
                r_shunt_ohms=r_shunt,
                compliance_tripped=tripped,
                passed=not short_detected,
                detail=detail,
            )
            samples.append(sample)
            self._log("cold-check", "probe_rail", rail, detail)

            if short_detected:
                aborted_rail = rail
                abort_reason = f"Step-0 cold screen aborted on {rail}: {detail}"
                self.bench.park_all_outputs()
                break

        report = ColdCheckReport(
            passed=(aborted_rail is None),
            probe_voltage_v=self.probe_voltage_v,
            compliance_a=self.compliance_a,
            min_shunt_ohms=self.min_shunt_ohms,
            abort_current_a=self.abort_current_a,
            samples=tuple(samples),
            aborted_rail=aborted_rail,
            reason=abort_reason,
        )
        self.last_cold_report = report
        if not report.passed and raise_on_short:
            raise ColdShortError(abort_reason, report)
        return report

    def safe_power_up(self, board: Board | None = None) -> ColdCheckReport:
        """Execute full Step-0 cold check -> supply ramp -> quiescent check -> IO release."""
        # 1. Step-0 cold impedance screen across all 8 supply & HV rails (aborts on short)
        report = self.run_cold_check(board, raise_on_short=True)

        try:
            # 2. Ramp DVDD first (pad-ring ESD clamp reference!) then VDD to 3.3 V with current limit
            self.bench.set_supply_rail(
                "DVDD", self.supply_voltage_v, self.supply_current_limit_a, True
            )
            self._log(
                "power-up",
                "ramp_supply",
                "DVDD",
                f"DVDD ramped to {self.supply_voltage_v:.3f} V (limit {self.supply_current_limit_a * 1e3:.1f} mA)",
            )
            self.bench.set_supply_rail(
                "VDD", self.supply_voltage_v, self.supply_current_limit_a, True
            )
            self._log(
                "power-up",
                "ramp_supply",
                "VDD",
                f"VDD ramped to {self.supply_voltage_v:.3f} V (limit {self.supply_current_limit_a * 1e3:.1f} mA)",
            )

            # 3. Verify supply voltage & quiescent I_DD before releasing controller GPIOs or SMUs
            dvdd_v, dvdd_i = self.bench.read_supply_rail("DVDD")
            vdd_v, vdd_i = self.bench.read_supply_rail("VDD")
            total_idd = abs(dvdd_i) + abs(vdd_i)
            if dvdd_v < DVDD_MIN_POWERED_V:
                raise QuiescentCurrentError(
                    f"DVDD collapsed to {dvdd_v:.3f} V (< {DVDD_MIN_POWERED_V:.1f} V) during ramp"
                )
            if total_idd > self.max_quiescent_current_a:
                raise QuiescentCurrentError(
                    f"Quiescent I_DD={total_idd * 1e3:.3f} mA exceeds {self.max_quiescent_current_a * 1e3:.2f} mA limit"
                )
            self._log(
                "power-up",
                "verify_quiescent",
                "DVDD+VDD",
                f"Quiescent I_DD={total_idd * 1e3:.4f} mA <= {self.max_quiescent_current_a * 1e3:.2f} mA",
            )

            # 4. Now that DVDD is stable at 3.3 V, bring up board controller power/clock/reset & release SMU interlock
            if board is not None:
                board.power_up()
                sup = board.supplies()
                ina_i = abs(sup.current_nanoamps) * 1e-9
                if ina_i > self.max_quiescent_current_a:
                    raise QuiescentCurrentError(
                        f"INA228 quiescent current {ina_i * 1e3:.3f} mA exceeds "
                        f"{self.max_quiescent_current_a * 1e3:.2f} mA limit"
                    )
                self._log(
                    "power-up",
                    "release_controller_ios",
                    "RP2350/Teensy",
                    f"Controller PWR UP complete; INA228={ina_i * 1e3:.4f} mA, VDIE_MON={sup.vdie_millivolts} mV",
                )

            self.io_released = True
            self._log(
                "power-up",
                "unlock_smus",
                "F1..S4,HV",
                "SMU & GPIO back-powering interlock released (DVDD energized)",
            )
            return report
        except Exception:
            self.safe_power_down(board)
            raise

    def safe_power_down(self, board: Board | None = None) -> None:
        """Zero HV SMUs -> zero F1-F4 SMUs -> park digital IOs low (`RST_N=0`) -> ramp VDD/DVDD to 0 V."""
        self.io_released = False

        # 1. Zero & disable HV SMUs (VPP, VPROG, VDDH_I..III, PUMP_OUT) and disarm board HV relays
        for rail in HV_RAILS:
            self.bench.set_hv_channel(rail, 0.0, 1.0e-3, False)
        if board is not None:
            try:
                if board.power_on():
                    board.hv_disarm()
                    board.pump_short()
            except Exception:
                pass
        self._log("power-down", "disable_hv_smus", "HV_RAILS", "All HV SMUs 0 V / OFF, K1/K2 disarmed, K3 shorted")

        # 2. Zero & disable all guarded analog SMUs (F1..F4, S1..S4, GUARD)
        for ch in GUARDED_CHANNELS:
            self.bench.set_guarded_smu(ch, 0.0, 1.0e-3, False)
        self._log("power-down", "disable_guarded_smus", "F1..S4,GUARD", "All guarded SMUs 0 V / OFF")

        # 3. Park controller digital IOs low / Hi-Z (RST_N = 0, CLK = OFF, SPI = 0, DIE_EN = 0)
        if board is not None:
            try:
                board.power_down()
            except Exception:
                pass
        self._log("power-down", "park_digital_ios", "CONTROLLER", "RST_N=0, CLK=OFF, selects safe, DIE_EN=0")

        # 4. Ramp VDD to 0 V, then DVDD last so pad-ring ESD clamp rail never lags core/signals!
        self.bench.set_supply_rail("VDD", 0.0, self.supply_current_limit_a, False)
        self._log("power-down", "ramp_down_supply", "VDD", "VDD ramped to 0.000 V / OFF")
        self.bench.set_supply_rail("DVDD", 0.0, self.supply_current_limit_a, False)
        self._log("power-down", "ramp_down_supply", "DVDD", "DVDD ramped to 0.000 V / OFF (zero back-powering)")

    def _require_powered_for_signal_drive(self, target: str, voltage_v: float) -> None:
        dvdd_v, _ = self.bench.read_supply_rail("DVDD")
        if not self.io_released or dvdd_v < DVDD_MIN_POWERED_V:
            raise BackPoweringError(
                f"Refusing to drive {target} to {voltage_v:.3f} V while io_released={self.io_released} "
                f"and DVDD={dvdd_v:.3f} V (< {DVDD_MIN_POWERED_V:.1f} V): would back-power DVDD "
                f"through gf180mcu_fd_io diode_pd2nw_06v0 clamps!"
            )

    def drive_hv_channel(
        self, rail: str, voltage_v: float, current_limit_a: float, enabled: bool = True
    ) -> None:
        if enabled and abs(voltage_v) > 0.0:
            self._require_powered_for_signal_drive(rail, voltage_v)
        self.bench.set_hv_channel(rail, voltage_v, current_limit_a, enabled)

    def drive_guarded_smu(
        self,
        channel: str,
        voltage_v: float,
        current_limit_a: float,
        enabled: bool = True,
        *,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
    ) -> None:
        if enabled and abs(voltage_v) > 0.0:
            self._require_powered_for_signal_drive(channel, voltage_v)
        self.bench.set_guarded_smu(
            channel,
            voltage_v,
            current_limit_a,
            enabled,
            guard_enabled=guard_enabled,
            four_wire_sense=four_wire_sense,
            return_channel=return_channel,
        )


class SafetyInstrumentHooks(InstrumentHooks):
    """`:class:`InstrumentHooks` adapter binding :class:`ColdCobSafetySequencer` to :class:`Board`.

    Passing ``Board(transport, hooks=SafetyInstrumentHooks(sequencer))`` automatically:
      * runs the Step-0 ``20 mV / 1 mA`` cold impedance screen and ramps ``DVDD``/``VDD``
        in ``before_power_up`` (aborting ``board.power_up()`` before ``DIE_EN`` asserts if any
        short is detected!),
      * zeroes all HV and ``F1``-``F4`` SMUs in ``before_power_down`` / ``before_safe`` before
        the controller drops ``DIE_EN``, and ramps ``VDD`` then ``DVDD`` to ``0 V`` in
        ``after_power_down``,
      * zeroes the corresponding HV SMU before ``hv_disarm`` opens ``K1`` or ``K2``.
    """

    def __init__(self, sequencer: ColdCobSafetySequencer) -> None:
        self.sequencer = sequencer

    def before_power_up(self, board: Board) -> None:
        self.sequencer.run_cold_check(None, raise_on_short=True)
        self.sequencer.bench.set_supply_rail(
            "DVDD",
            self.sequencer.supply_voltage_v,
            self.sequencer.supply_current_limit_a,
            True,
        )
        self.sequencer.bench.set_supply_rail(
            "VDD",
            self.sequencer.supply_voltage_v,
            self.sequencer.supply_current_limit_a,
            True,
        )

    def after_power_up(self, board: Board) -> None:
        dvdd_v, dvdd_i = self.sequencer.bench.read_supply_rail("DVDD")
        _, vdd_i = self.sequencer.bench.read_supply_rail("VDD")
        if dvdd_v < DVDD_MIN_POWERED_V or (abs(dvdd_i) + abs(vdd_i)) > self.sequencer.max_quiescent_current_a:
            self.sequencer.safe_power_down(board)
            raise QuiescentCurrentError("Quiescent supply check failed in after_power_up")
        self.sequencer.io_released = True

    def before_power_down(self, board: Board) -> None:
        self.sequencer.io_released = False
        for rail in HV_RAILS:
            self.sequencer.bench.set_hv_channel(rail, 0.0, 1.0e-3, False)
        for ch in GUARDED_CHANNELS:
            self.sequencer.bench.set_guarded_smu(ch, 0.0, 1.0e-3, False)

    def after_power_down(self, board: Board) -> None:
        self.sequencer.bench.set_supply_rail(
            "VDD", 0.0, self.sequencer.supply_current_limit_a, False
        )
        self.sequencer.bench.set_supply_rail(
            "DVDD", 0.0, self.sequencer.supply_current_limit_a, False
        )

    def before_safe(self, board: Board) -> None:
        for rail in HV_RAILS:
            self.sequencer.bench.set_hv_channel(rail, 0.0, 1.0e-3, False)
        for ch in GUARDED_CHANNELS:
            self.sequencer.bench.set_guarded_smu(ch, 0.0, 1.0e-3, False)

    def before_hv_disarm(self, board: Board, path: str) -> None:
        if path in HV_PATHS:
            self.sequencer.bench.set_hv_channel(path, 0.0, 1.0e-3, False)
