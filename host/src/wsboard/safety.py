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

import ctypes
import json
import math
import os
import socket
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from .die_model import (
    DieInterface,
    DieInterfaceModel,
    SelectRegisterModel,
    SerialBusBlock,
)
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
BOARD_R_PUMP_MON_DIV_OHMS: float = 2.002e6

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

# cal_cob v2 ("Surrogate Silicon Metrology Mezzanine") active & coaxial reed-relay constants
CAL_COB_V2_SLOT_ID: int = 0xC2
CAL_COB_R13_VDD_OHMS: float = 10.0e3
CAL_COB_R14_VDDH1_OHMS: float = 10.0e3
CAL_COB_R15_VDDH2_OHMS: float = 20.0e3
CAL_COB_R16_VDDH3_OHMS: float = 49.9e3
CAL_COB_R17_IREF_OHMS: float = 100.0e3
CAL_COB_R18_VCLAMP_OHMS: float = 10.0e3
CAL_COB_R19_SWD_NRST_OHMS: float = 10.0e3
CAL_COB_C3_4TP_10PF: float = 10.0e-12
CAL_COB_C4_4TP_100PF: float = 100.0e-12
CAL_COB_C5_F4_10PF: float = 10.0e-12
CAL_COB_C5_DC_IR_OHMS: float = 1.0e15
CAL_COB_REED_RON_OHMS: float = 0.035
CAL_COB_KELVIN_STAR_OHMS: float = 0.0002
CAL_COB_CRF03_MIN_PULLIN_V: float = 2.25

CAL_COB_DRV1: int = 1 << 0
CAL_COB_DRV2: int = 1 << 1
CAL_COB_DRV3: int = 1 << 2
CAL_COB_DRV4: int = 1 << 3
CAL_COB_DRV5: int = 1 << 4
CAL_COB_DRV6: int = 1 << 5
CAL_COB_DRV7: int = 1 << 6
CAL_COB_DRV8: int = 1 << 7
CAL_COB_DRV9: int = 1 << 8

_CAL_COB_LIB_CACHE: dict[Path, ctypes.CDLL] = {}


def cal_cob_firmware_library_path() -> Path:
    """Path to ``libcal_cob_fw.so`` built by ``make -C firmware/cal_cob native``."""
    if "WSBOARD_CAL_COB_FW_LIB" in os.environ:
        return Path(os.environ["WSBOARD_CAL_COB_FW_LIB"])
    return (
        Path(__file__).resolve().parents[3]
        / "firmware"
        / "cal_cob"
        / "build"
        / "native"
        / "libcal_cob_fw.so"
    )


def load_cal_cob_library(path: str | os.PathLike[str] | None = None) -> ctypes.CDLL:
    """Load and bind the native C++17 ``cal_cob`` v2 firmware shared library."""
    resolved = (Path(path) if path is not None else cal_cob_firmware_library_path()).resolve()
    cached = _CAL_COB_LIB_CACHE.get(resolved)
    if cached is not None:
        return cached
    if not resolved.is_file():
        fw_dir = Path(__file__).resolve().parents[3] / "firmware" / "cal_cob"
        if path is None and (fw_dir / "Makefile").is_file():
            subprocess.run(
                ["make", "-C", str(fw_dir), "native"],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        if not resolved.is_file():
            raise RuntimeError(
                f"cal_cob firmware library not found at {resolved}; "
                "build it with: make -C firmware native"
            )
    lib = ctypes.CDLL(str(resolved))
    u8p = ctypes.POINTER(ctypes.c_uint8)
    lib.cal_cob_create.argtypes = []
    lib.cal_cob_create.restype = ctypes.c_void_p
    lib.cal_cob_destroy.argtypes = [ctypes.c_void_p]
    lib.cal_cob_destroy.restype = None
    lib.cal_cob_reset.argtypes = [ctypes.c_void_p]
    lib.cal_cob_reset.restype = None
    lib.cal_cob_set_clock_hz.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.cal_cob_set_clock_hz.restype = None
    lib.cal_cob_clock_hz.argtypes = [ctypes.c_void_p]
    lib.cal_cob_clock_hz.restype = ctypes.c_uint32
    lib.cal_cob_advance_us.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.cal_cob_advance_us.restype = None
    lib.cal_cob_spi_transfer.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint8,
        u8p,
        u8p,
        ctypes.c_size_t,
    ]
    lib.cal_cob_spi_transfer.restype = None
    lib.cal_cob_ready.argtypes = [ctypes.c_void_p]
    lib.cal_cob_ready.restype = ctypes.c_uint8
    lib.cal_cob_led_act_level.argtypes = [ctypes.c_void_p]
    lib.cal_cob_led_act_level.restype = ctypes.c_uint8
    lib.cal_cob_active_relay_mask.argtypes = [ctypes.c_void_p]
    lib.cal_cob_active_relay_mask.restype = ctypes.c_uint16
    lib.cal_cob_target_relay_mask.argtypes = [ctypes.c_void_p]
    lib.cal_cob_target_relay_mask.restype = ctypes.c_uint16
    lib.cal_cob_ro_out_hz.argtypes = [ctypes.c_void_p]
    lib.cal_cob_ro_out_hz.restype = ctypes.c_uint32
    lib.cal_cob_sel_outputs.argtypes = [ctypes.c_void_p]
    lib.cal_cob_sel_outputs.restype = ctypes.c_uint16
    lib.cal_cob_bbm_count.argtypes = [ctypes.c_void_p]
    lib.cal_cob_bbm_count.restype = ctypes.c_uint32
    lib.cal_cob_peek_aux.argtypes = [ctypes.c_void_p, ctypes.c_uint8]
    lib.cal_cob_peek_aux.restype = ctypes.c_uint8
    _CAL_COB_LIB_CACHE[resolved] = lib
    return lib


class SafetyError(RuntimeError):
    """Base exception raised when a COB or bench safety invariant fails."""

    propagate_across_transport: bool = True


class ColdShortError(SafetyError):
    """Raised when Step-0 cold impedance screening detects a low-impedance short."""

    def __init__(self, message: str, report: ColdCheckReport) -> None:
        super().__init__(message)
        self.report = report


class BackPoweringError(SafetyError):
    """Raised when an IO or SMU action would back-power DVDD via diode_pd2nw_06v0."""


class MuxNotReadyError(SafetyError):
    """The selected mux did not assert READY before the settling deadline."""


class QuiescentCurrentError(SafetyError):
    """Raised when post-ramp quiescent I_DD exceeds the configured safety limit."""


class HotSwitchError(SafetyError):
    """Raised when a mux selection transitions while a guarded SMU channel is active."""


class OxideOverstressError(SafetyError):
    """Raised when a requested voltage list exceeds the DUT's gate/drain oxide rating."""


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
class TwoChannelSmuSample:
    """One point from a nested 2-channel ``(step_channel x sweep_channel)`` list sweep."""

    step_channel: str
    step_forced_v: float
    step_sensed_v: float
    step_current_a: float
    sweep_channel: str
    sweep_forced_v: float
    sweep_sensed_v: float
    sweep_current_a: float
    guard_enabled: bool
    four_wire_sense: bool


@dataclass(frozen=True)
class MuxTransitionEvent:
    """Snapshot of bench SMU and clock state at the instant ``CS_N_SEL`` commits."""

    prev_addr: int
    prev_meas_en: bool
    new_addr: int
    new_meas_en: bool
    active_smus: tuple[tuple[str, float, bool], ...]
    clock_hz: int


@dataclass(frozen=True)
class HotSwitchEvent:
    """Recorded violation when ``CS_N_SEL`` transitions with an active guarded SMU."""

    prev_addr: int
    new_addr: int
    active_smus: tuple[tuple[str, float, bool], ...]
    detail: str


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

    def park_guarded_smus(self) -> None:
        """Zero (``0.000 V``) and disable (``OUTPUT_OFF``) all guarded SMU channels."""
        for ch in GUARDED_CHANNELS:
            self.set_guarded_smu(ch, 0.0, 1.0e-3, False)

    def active_guarded_smus(self) -> dict[str, tuple[float, bool]]:
        """Return ``{channel: (voltage_v, enabled)}`` for any guarded SMU not parked at 0 V / OFF."""
        return {}

    def verify_guarded_smus_parked(self) -> None:
        """Raise :class:`HotSwitchError` if any guarded SMU channel is still enabled or non-zero."""
        active = self.active_guarded_smus()
        if active:
            summary = ", ".join(
                f"{ch}({v:.4f} V, enabled={en})" for ch, (v, en) in sorted(active.items())
            )
            raise HotSwitchError(
                f"Break-before-make interlock refused mux transition while guarded SMU(s) active: {summary}"
            )

    @abstractmethod
    def list_sweep_guarded_smu(
        self,
        channel: str,
        voltages_v: Sequence[float],
        *,
        current_limit_a: float = 1.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
        sense_hi_channel: str | None = None,
        sense_lo_channel: str | None = None,
    ) -> tuple[GuardedSmuSample, ...]:
        """Execute a hardware-timed 1D voltage-list sweep on ``channel`` and park at ``0 V / OFF``."""

    @abstractmethod
    def list_sweep_2d_guarded_smu(
        self,
        step_channel: str,
        step_voltages_v: Sequence[float],
        sweep_channel: str,
        sweep_voltages_v: Sequence[float],
        *,
        step_current_limit_a: float = 1.0e-4,
        sweep_current_limit_a: float = 5.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
        source_bias: tuple[str, float] | None = None,
        body_bias: tuple[str, float] | None = None,
    ) -> tuple[TwoChannelSmuSample, ...]:
        """Execute a hardware-timed nested 2D ``(step_channel x sweep_channel)`` list sweep.

        ``source_bias`` / ``body_bias`` are ``(channel, volts)`` held for the whole sweep, and
        ``return_channel`` is held at 0 V. A backend that cannot apply any of them must raise.
        """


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


class ScpiListSmuEndpoint:
    """Standard SCPI ``SOUR:LIST:VOLT`` SMU driver (Keysight B2902B / Keithley 2450 SCPI mode).

    Wraps any endpoint exposing ``write(cmd)`` and ``query(cmd)`` (such as
    :class:`RawSocketEndpoint`) and executes 1D and synchronized 2D list sweeps with
    a single bulk ``:FETCh:ARR:...`` query per sweep and guaranteed ``0 V / OUTP OFF``
    hardware park on completion or unwind.
    """

    CHANNEL_INDEX: Mapping[str, int] = {"smua": 1, "ch1": 1, "1": 1, "smub": 2, "ch2": 2, "2": 2}

    def __init__(self, endpoint: RawSocketEndpoint | object) -> None:
        self.endpoint = endpoint

    def write(self, command: str) -> None:
        self.endpoint.write(command)

    def query(self, command: str) -> str:
        return self.endpoint.query(command)

    def close(self) -> None:
        closer = getattr(self.endpoint, "close", None)
        if callable(closer):
            closer()

    @classmethod
    def _ch_num(cls, smu: str) -> int:
        return cls.CHANNEL_INDEX.get(smu.lower(), 1)

    @staticmethod
    def _parse_float_csv(text: str) -> list[float]:
        return [float(tok.strip()) for tok in text.replace("\t", ",").split(",") if tok.strip()]

    def cold_probe(
        self, smu: str, rail: str, voltage_v: float, compliance_a: float
    ) -> tuple[float, float, bool]:
        ch = self._ch_num(smu)
        tag = str(ch)
        try:
            self.write(f":OUTP{tag} OFF")
            self.write(f":SOUR{tag}:FUNC VOLT")
            self.write(f":SOUR{tag}:VOLT:MODE FIX")
            self.write(f":SENS{tag}:REM OFF")
            self.write(f":SENS{tag}:CURR:PROT {compliance_a:.6e}")
            self.write(f":SOUR{tag}:VOLT {voltage_v:.6f}")
            self.write(f":OUTP{tag} ON")
            reply = self.query(f":MEAS:VOLT? (@{ch}); :MEAS:CURR? (@{ch}); :SENS{tag}:CURR:PROT:TRIP?")
            parts = [p.strip() for p in reply.replace(";", ",").split(",") if p.strip()]
            if len(parts) < 3:
                raise ValueError(f"expected 'V;I;TRIP' from SCPI cold_probe on {rail}, got {reply!r}")
            meas_v = float(parts[0])
            meas_i = float(parts[1])
            tripped = parts[2].lower() in ("1", "true", "on")
            return meas_v, meas_i, tripped
        finally:
            self.write(f":SOUR{tag}:VOLT 0; :OUTP{tag} OFF")

    def set_channel(
        self,
        smu: str,
        voltage_v: float,
        current_limit_a: float,
        enabled: bool,
        *,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
    ) -> None:
        ch = self._ch_num(smu)
        tag = str(ch)
        self.write(f":SOUR{tag}:FUNC VOLT")
        self.write(f":SOUR{tag}:VOLT:MODE FIX")
        self.write(f":SENS{tag}:REM {'ON' if four_wire_sense else 'OFF'}")
        self.write(f":OUTP{tag}:OFF:MODE {'HIMP' if guard_enabled else 'NORM'}")
        self.write(f":SENS{tag}:CURR:PROT {current_limit_a:.6e}")
        self.write(f":SOUR{tag}:VOLT {voltage_v:.6f}")
        self.write(f":OUTP{tag} {'ON' if enabled else 'OFF'}")

    def measure_channel(self, smu: str, *, four_wire_sense: bool = False) -> tuple[float, float]:
        ch = self._ch_num(smu)
        tag = str(ch)
        self.write(f":SENS{tag}:REM {'ON' if four_wire_sense else 'OFF'}")
        reply = self.query(f":MEAS:VOLT? (@{ch}); :MEAS:CURR? (@{ch})")
        parts = [p.strip() for p in reply.replace(";", ",").split(",") if p.strip()]
        if len(parts) < 2:
            raise ValueError(f"expected 'V;I' from SCPI measure, got {reply!r}")
        return float(parts[0]), float(parts[1])

    def park_all(self) -> None:
        self.write(":SOUR1:VOLT:MODE FIX")
        self.write(":SOUR1:VOLT 0; :OUTP1 OFF")
        self.write(":SOUR2:VOLT:MODE FIX")
        self.write(":SOUR2:VOLT 0; :OUTP2 OFF")

    def _configure_list_channel(
        self,
        *,
        tag: str,
        csv_volts: str,
        four_wire_sense: bool,
        guard_enabled: bool,
        current_limit_a: float,
        nplc: float,
        settling_delay_s: float,
        n_points: int,
    ) -> None:
        self.write(f":SOUR{tag}:FUNC VOLT")
        self.write(f":SOUR{tag}:VOLT:MODE LIST")
        self.write(f":SOUR{tag}:LIST:VOLT {csv_volts}")
        self.write(f":SENS{tag}:REM {'ON' if four_wire_sense else 'OFF'}")
        self.write(f":OUTP{tag}:OFF:MODE {'HIMP' if guard_enabled else 'NORM'}")
        self.write(f":SENS{tag}:CURR:PROT {current_limit_a:.6e}")
        self.write(f":SENS{tag}:CURR:NPLC {nplc:.4f}")
        self.write(f":TRIG{tag}:DEL {settling_delay_s:.6f}")
        self.write(f":TRIG{tag}:COUN {n_points}")
        self.write(f":OUTP{tag} ON")

    def list_sweep_1d(
        self,
        *,
        channel_label: str,
        smu: str,
        voltages_v: Sequence[float],
        current_limit_a: float,
        nplc: float,
        settling_delay_s: float,
        guard_enabled: bool,
        four_wire_sense: bool,
        return_smu: str | None = None,
    ) -> tuple[GuardedSmuSample, ...]:
        n_pts = len(voltages_v)
        if n_pts == 0:
            raise ValueError("voltages_v must contain at least one sweep point")
        ch = self._ch_num(smu)
        ret_ch = self._ch_num(return_smu) if return_smu is not None else None
        csv_volts = ",".join(f"{float(v):.6f}" for v in voltages_v)
        try:
            self.write(f":INST:NSEL {ch}")
            if ret_ch is not None and ret_ch != ch:
                rtag = str(ret_ch)
                self.write(f":SOUR{rtag}:FUNC VOLT")
                self.write(f":SOUR{rtag}:VOLT:MODE FIX")
                self.write(f":SENS{rtag}:CURR:PROT {current_limit_a:.6e}")
                self.write(f":SOUR{rtag}:VOLT 0.000000")
                self.write(f":OUTP{rtag} ON")
            self._configure_list_channel(
                tag="",
                csv_volts=csv_volts,
                four_wire_sense=four_wire_sense,
                guard_enabled=guard_enabled,
                current_limit_a=current_limit_a,
                nplc=nplc,
                settling_delay_s=settling_delay_s,
                n_points=n_pts,
            )
            self.write(":INIT")
            raw = self.query(":FETCh:ARR:VOLT?; :FETCh:ARR:CURR?")
        finally:
            try:
                self.write(":SOUR:VOLT:MODE FIX")
                self.write(":SOUR:VOLT 0; :OUTP OFF")
            finally:
                if ret_ch is not None and ret_ch != ch:
                    rtag = str(ret_ch)
                    self.write(f":SOUR{rtag}:VOLT 0; :OUTP{rtag} OFF")

        if ";" in raw:
            segments = [seg.strip() for seg in raw.split(";") if seg.strip()]
            if len(segments) != 2:
                raise ValueError(f"expected 2 arrays 'VOLT;CURR' from SCPI fetch, got {raw!r}")
            sensed_vs = self._parse_float_csv(segments[0])
            currents = self._parse_float_csv(segments[1])
        else:
            vals = self._parse_float_csv(raw)
            if len(vals) == 2 * n_pts:
                sensed_vs = vals[:n_pts]
                currents = vals[n_pts:]
            elif len(vals) == n_pts:
                sensed_vs = [float(v) for v in voltages_v]
                currents = vals
            else:
                raise ValueError(
                    f"expected {2 * n_pts} (or {n_pts}) values from SCPI list sweep, got {len(vals)}"
                )

        if len(sensed_vs) != n_pts or len(currents) != n_pts:
            raise ValueError(
                f"SCPI array length mismatch: expected {n_pts} points, got V={len(sensed_vs)}, I={len(currents)}"
            )
        return tuple(
            GuardedSmuSample(
                channel=channel_label,
                forced_v=float(voltages_v[i]),
                sensed_v=sensed_vs[i],
                current_a=currents[i],
                guard_enabled=guard_enabled,
                four_wire_sense=four_wire_sense,
            )
            for i in range(n_pts)
        )

    def list_sweep_2d(
        self,
        *,
        step_label: str,
        step_smu: str,
        step_voltages_v: Sequence[float],
        sweep_label: str,
        sweep_smu: str,
        sweep_voltages_v: Sequence[float],
        step_current_limit_a: float,
        sweep_current_limit_a: float,
        nplc: float,
        settling_delay_s: float,
        guard_enabled: bool,
        four_wire_sense: bool,
    ) -> tuple[TwoChannelSmuSample, ...]:
        if not step_voltages_v or not sweep_voltages_v:
            raise ValueError("step_voltages_v and sweep_voltages_v must both be non-empty")
        sweep_ch = self._ch_num(sweep_smu)
        step_ch = self._ch_num(step_smu)
        if sweep_ch == step_ch:
            raise ValueError(
                f"2D SCPI list sweep requires distinct SMU channels, got {step_smu!r} and {sweep_smu!r}"
            )
        expanded_step: list[float] = []
        expanded_sweep: list[float] = []
        for vg in step_voltages_v:
            f_vg = float(vg)
            for vd in sweep_voltages_v:
                expanded_step.append(f_vg)
                expanded_sweep.append(float(vd))
        n_total = len(expanded_sweep)
        sweep_csv = ",".join(f"{v:.6f}" for v in expanded_sweep)
        step_csv = ",".join(f"{v:.6f}" for v in expanded_step)

        try:
            for ch_idx, csv_vals, ilim, rem in (
                (sweep_ch, sweep_csv, sweep_current_limit_a, four_wire_sense),
                (step_ch, step_csv, step_current_limit_a, False),
            ):
                self._configure_list_channel(
                    tag=str(ch_idx),
                    csv_volts=csv_vals,
                    four_wire_sense=rem,
                    guard_enabled=guard_enabled,
                    current_limit_a=ilim,
                    nplc=nplc,
                    settling_delay_s=settling_delay_s,
                    n_points=n_total,
                )
            self.write(f":INIT (@{sweep_ch},{step_ch})")
            raw = self.query(
                f":FETCh:ARR:VOLT? (@{sweep_ch}); :FETCh:ARR:CURR? (@{sweep_ch}); "
                f":FETCh:ARR:VOLT? (@{step_ch}); :FETCh:ARR:CURR? (@{step_ch})"
            )
        finally:
            self.write(f":SOUR{sweep_ch}:VOLT:MODE FIX; :SOUR{step_ch}:VOLT:MODE FIX")
            self.write(
                f":SOUR{sweep_ch}:VOLT 0; :OUTP{sweep_ch} OFF; "
                f":SOUR{step_ch}:VOLT 0; :OUTP{step_ch} OFF"
            )

        if ";" in raw:
            segs = [s.strip() for s in raw.split(";") if s.strip()]
            if len(segs) != 4:
                raise ValueError(f"expected 4 arrays 'Vd;Id;Vg;Ig' from 2D SCPI fetch, got {raw!r}")
            vd_s, id_s, vg_s, ig_s = (self._parse_float_csv(seg) for seg in segs)
        else:
            vals = self._parse_float_csv(raw)
            if len(vals) != 4 * n_total:
                raise ValueError(f"expected {4 * n_total} values from 2D SCPI fetch, got {len(vals)}")
            vd_s = vals[0:n_total]
            id_s = vals[n_total : 2 * n_total]
            vg_s = vals[2 * n_total : 3 * n_total]
            ig_s = vals[3 * n_total : 4 * n_total]

        if not (len(vd_s) == len(id_s) == len(vg_s) == len(ig_s) == n_total):
            raise ValueError(f"2D SCPI array length mismatch for {n_total} total points")
        return tuple(
            TwoChannelSmuSample(
                step_channel=step_label,
                step_forced_v=expanded_step[i],
                step_sensed_v=vg_s[i],
                step_current_a=ig_s[i],
                sweep_channel=sweep_label,
                sweep_forced_v=expanded_sweep[i],
                sweep_sensed_v=vd_s[i],
                sweep_current_a=id_s[i],
                guard_enabled=guard_enabled,
                four_wire_sense=four_wire_sense,
            )
            for i in range(n_total)
        )


class ScpiTspBenchAdapter(BenchInstrumentSuite):
    """SCPI / Keithley TSP `:5025` raw-socket adapter for E36312A + 2602B/2636B/B2902B + INA228.

    ``scpi_supply`` speaks SCPI to a Keysight ``E36312A`` 3-channel supply (Ch 1 = ``DVDD``,
    Ch 2 = ``VDD``, Ch 3 = ``VDDH_I..III``). ``tsp_smu`` speaks either Keithley TSP
    (``smu_dialect="tsp"``, default, for ``2602B`` / ``2636B``) or standard SCPI
    ``SOUR:LIST:VOLT`` (``smu_dialect="scpi"``, for ``B2902B`` / ``2450``). Both accept either
    a :class:`RawSocketEndpoint` or any object implementing ``write(cmd)`` and ``query(cmd)``.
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
        tsp_smu: RawSocketEndpoint | ScpiListSmuEndpoint | object,
        *,
        smu_dialect: Literal["tsp", "scpi"] | None = None,
        current_monitor: Callable[[str], float] | None = None,
        hv_smu_channels: Mapping[str, str] | None = None,
        guarded_smu_channels: Mapping[str, str] | None = None,
        lo_wired_returns: Mapping[str, str] | None = None,
    ) -> None:
        if smu_dialect is None:
            resolved_dialect: Literal["tsp", "scpi"] = (
                "scpi" if isinstance(tsp_smu, ScpiListSmuEndpoint) else "tsp"
            )
        else:
            if smu_dialect not in ("tsp", "scpi"):
                raise ValueError(f"smu_dialect must be 'tsp' or 'scpi', got {smu_dialect!r}")
            resolved_dialect = smu_dialect
        self.smu_dialect: Literal["tsp", "scpi"] = resolved_dialect
        self.scpi = scpi_supply
        self.tsp = tsp_smu
        self._scpi_smu: ScpiListSmuEndpoint | None = (
            tsp_smu
            if isinstance(tsp_smu, ScpiListSmuEndpoint)
            else (ScpiListSmuEndpoint(tsp_smu) if resolved_dialect == "scpi" else None)
        )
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
        # {force_channel: return_channel} pairs hard-wired to that force SMU's LO terminal,
        # so they sit at 0 V by cabling. Nothing else can return through the force SMU.
        self.lo_wired_returns = dict(lo_wired_returns or {})
        self._last_forced_v: dict[str, float] = {}
        self._last_guard_on: dict[str, bool] = {}
        self._active_guarded: dict[str, tuple[float, bool]] = {}

    @classmethod
    def from_addresses(
        cls,
        scpi_supply_addr: str,
        tsp_smu_addr: str,
        *,
        smu_dialect: Literal["tsp", "scpi"] = "tsp",
        timeout: float = 5.0,
        current_monitor: Callable[[str], float] | None = None,
    ) -> ScpiTspBenchAdapter:
        s_host, s_port = parse_host_port(scpi_supply_addr, 5025)
        t_host, t_port = parse_host_port(tsp_smu_addr, 5025)
        raw_smu = RawSocketEndpoint(t_host, t_port, timeout=timeout)
        smu_ep: RawSocketEndpoint | ScpiListSmuEndpoint = (
            ScpiListSmuEndpoint(raw_smu) if smu_dialect == "scpi" else raw_smu
        )
        return cls(
            RawSocketEndpoint(s_host, s_port, timeout=timeout),
            smu_ep,
            smu_dialect=smu_dialect,
            current_monitor=current_monitor,
        )

    @staticmethod
    def _parse_iv(reply: str) -> tuple[float, float]:
        parts = [p.strip() for p in reply.replace("\t", ",").split(",") if p.strip()]
        if len(parts) < 2:
            raise ValueError(f"expected 'I, V' from TSP measure.iv(), got {reply!r}")
        return float(parts[0]), float(parts[1])

    @staticmethod
    def _parse_float_list(reply: str) -> list[float]:
        return [float(p.strip()) for p in reply.replace("\t", ",").split(",") if p.strip()]

    def cold_probe_rail(
        self, rail: str, voltage_v: float, compliance_a: float
    ) -> tuple[float, float, bool]:
        smu = self.hv_smu_channels.get(rail, "smua")
        if self._scpi_smu is not None:
            return self._scpi_smu.cold_probe(smu, rail, voltage_v, compliance_a)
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
        if self._scpi_smu is not None:
            self._scpi_smu.set_channel(smu, voltage_v, current_limit_a, enabled)
            return
        self.tsp.write(f"{smu}.source.func = {smu}.OUTPUT_DCVOLTS")
        self.tsp.write(f"{smu}.sense = {smu}.SENSE_LOCAL")
        self.tsp.write(f"{smu}.source.limiti = {current_limit_a:.6e}")
        self.tsp.write(f"{smu}.source.levelv = {voltage_v:.6f}")
        self.tsp.write(f"{smu}.source.output = {smu}.{'OUTPUT_ON' if enabled else 'OUTPUT_OFF'}")

    def measure_hv_channel(self, rail: str) -> tuple[float, float]:
        if rail in self.SUPPLY_CHANNELS and rail not in ("VPP", "VPROG", "PUMP_OUT"):
            return self.read_supply_rail(rail)
        smu = self.hv_smu_channels.get(rail, "smua")
        if self._scpi_smu is not None:
            return self._scpi_smu.measure_channel(smu)
        meas_i, meas_v = self._parse_iv(self.tsp.query(f"print({smu}.measure.iv())"))
        return meas_v, meas_i

    def _require_applicable_return(self, channel: str, return_channel: str | None) -> None:
        if return_channel is None or self.lo_wired_returns.get(channel) == return_channel:
            return
        smu = self.guarded_smu_channels.get(channel, "smua")
        if self.guarded_smu_channels.get(return_channel, "smub") == smu:
            raise ValueError(
                f"cannot apply return_channel={return_channel!r}: it maps to the same SMU ({smu}) "
                f"as {channel!r} and is not declared in lo_wired_returns"
            )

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
        if enabled:
            self._require_applicable_return(channel, return_channel)
        smu = self.guarded_smu_channels.get(channel, "smua")
        if self._scpi_smu is not None:
            self._scpi_smu.set_channel(
                smu,
                voltage_v,
                current_limit_a,
                enabled,
                guard_enabled=guard_enabled,
                four_wire_sense=four_wire_sense,
            )
            if return_channel is not None:
                ret_smu = self.guarded_smu_channels.get(return_channel, "smub")
                if ret_smu != smu:
                    self._scpi_smu.set_channel(
                        ret_smu, 0.0, current_limit_a, enabled, guard_enabled=guard_enabled
                    )
        else:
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
        eff_v = float(voltage_v) if enabled else 0.0
        self._last_forced_v[channel] = eff_v
        self._last_guard_on[channel] = guard_enabled
        if enabled or abs(eff_v) > 0.0:
            self._active_guarded[channel] = (eff_v, bool(enabled))
        else:
            self._active_guarded.pop(channel, None)
        if return_channel is not None:
            if enabled:
                self._active_guarded[return_channel] = (0.0, True)
            else:
                self._active_guarded.pop(return_channel, None)

    def measure_guarded_smu(
        self,
        channel: str,
        *,
        four_wire_sense: bool = False,
        sense_hi_channel: str | None = None,
        sense_lo_channel: str | None = None,
    ) -> GuardedSmuSample:
        smu = self.guarded_smu_channels.get(channel, "smua")
        if self._scpi_smu is not None:
            meas_v, meas_i = self._scpi_smu.measure_channel(smu, four_wire_sense=four_wire_sense)
        else:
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

    def active_guarded_smus(self) -> dict[str, tuple[float, bool]]:
        return dict(self._active_guarded)

    def park_guarded_smus(self) -> None:
        if self._scpi_smu is not None:
            self._scpi_smu.park_all()
        else:
            for smu in ("smua", "smub"):
                self.tsp.write(f"{smu}.source.levelv = 0")
                self.tsp.write(f"{smu}.source.output = {smu}.OUTPUT_OFF")
        self._active_guarded.clear()
        for ch in list(self._last_forced_v):
            self._last_forced_v[ch] = 0.0

    def park_all_outputs(self) -> None:
        self.park_guarded_smus()
        for ch in (1, 2, 3):
            self.scpi.write(f"INST:NSEL {ch}")
            self.scpi.write("VOLT 0.000000")
            self.scpi.write("OUTP OFF")

    def _configure_list_channel(
        self,
        smu: str,
        *,
        four_wire_sense: bool,
        guard_enabled: bool,
        current_limit_a: float,
        nplc: float,
    ) -> None:
        sense_mode = f"{smu}.SENSE_REMOTE" if four_wire_sense else f"{smu}.SENSE_LOCAL"
        off_mode = f"{smu}.OUTPUT_HIGH_Z" if guard_enabled else f"{smu}.OUTPUT_NORMAL"
        self.tsp.write(f"{smu}.nvbuffer1.clear(); {smu}.nvbuffer1.appendmode = 1")
        self.tsp.write(f"{smu}.nvbuffer2.clear(); {smu}.nvbuffer2.appendmode = 1")
        self.tsp.write(f"{smu}.source.func = {smu}.OUTPUT_DCVOLTS")
        self.tsp.write(f"{smu}.sense = {sense_mode}")
        self.tsp.write(f"{smu}.source.offmode = {off_mode}")
        self.tsp.write(f"{smu}.source.limiti = {current_limit_a:.6e}")
        self.tsp.write(f"{smu}.measure.nplc = {nplc:.4f}")
        self.tsp.write(f"{smu}.source.levelv = 0.000000")

    def list_sweep_guarded_smu(
        self,
        channel: str,
        voltages_v: Sequence[float],
        *,
        current_limit_a: float = 1.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
        sense_hi_channel: str | None = None,
        sense_lo_channel: str | None = None,
    ) -> tuple[GuardedSmuSample, ...]:
        n_pts = len(voltages_v)
        if n_pts == 0:
            raise ValueError("voltages_v must contain at least one sweep point")
        if current_limit_a <= 0.0:
            raise ValueError(f"current_limit_a must be positive, got {current_limit_a}")
        if nplc <= 0.0:
            raise ValueError(f"nplc must be positive, got {nplc}")
        if settling_delay_s < 0.0:
            raise ValueError(f"settling_delay_s must be non-negative, got {settling_delay_s}")
        self._require_applicable_return(channel, return_channel)

        smu = self.guarded_smu_channels.get(channel, "smua")
        ret_smu = (
            self.guarded_smu_channels.get(return_channel, "smub")
            if return_channel is not None
            else None
        )
        if self._scpi_smu is not None:
            self._active_guarded[channel] = (float(voltages_v[0]), True)
            try:
                return self._scpi_smu.list_sweep_1d(
                    channel_label=channel,
                    smu=smu,
                    voltages_v=voltages_v,
                    current_limit_a=current_limit_a,
                    nplc=nplc,
                    settling_delay_s=settling_delay_s,
                    guard_enabled=guard_enabled,
                    four_wire_sense=four_wire_sense,
                    return_smu=ret_smu if ret_smu != smu else None,
                )
            finally:
                self._active_guarded.pop(channel, None)
                if return_channel is not None:
                    self._active_guarded.pop(return_channel, None)
                self._last_forced_v[channel] = 0.0

        lua_vlist = ", ".join(f"{float(v):.6f}" for v in voltages_v)
        self._active_guarded[channel] = (float(voltages_v[0]), True)
        try:
            self.tsp.write(f"-- list_sweep_1d {channel} ({n_pts} pts)")
            self._configure_list_channel(
                smu,
                four_wire_sense=four_wire_sense,
                guard_enabled=guard_enabled,
                current_limit_a=current_limit_a,
                nplc=nplc,
            )
            if ret_smu is not None and ret_smu != smu:
                self.tsp.write(f"{ret_smu}.source.func = {ret_smu}.OUTPUT_DCVOLTS")
                self.tsp.write(f"{ret_smu}.source.limiti = {current_limit_a:.6e}")
                self.tsp.write(f"{ret_smu}.source.levelv = 0.000000")
                self.tsp.write(f"{ret_smu}.source.output = {ret_smu}.OUTPUT_ON")
            ret_park = (
                f"; {ret_smu}.source.levelv = 0; {ret_smu}.source.output = {ret_smu}.OUTPUT_OFF"
                if (ret_smu is not None and ret_smu != smu)
                else ""
            )
            self.tsp.write(
                f"do local vlist = {{{lua_vlist}}}; "
                f"{smu}.source.output = {smu}.OUTPUT_ON; "
                f"for i = 1, #vlist do "
                f"{smu}.source.levelv = vlist[i]; "
                f"delay({settling_delay_s:.6f}); "
                f"{smu}.measure.iv({smu}.nvbuffer1, {smu}.nvbuffer2) "
                f"end; "
                f"{smu}.source.levelv = 0; {smu}.source.output = {smu}.OUTPUT_OFF{ret_park} end"
            )
            raw = self.tsp.query(
                f"printbuffer(1, {n_pts}, {smu}.nvbuffer2, {smu}.nvbuffer1)"
            )
        finally:
            self.tsp.write(f"{smu}.source.levelv = 0; {smu}.source.output = {smu}.OUTPUT_OFF")
            if ret_smu is not None and ret_smu != smu:
                self.tsp.write(
                    f"{ret_smu}.source.levelv = 0; {ret_smu}.source.output = {ret_smu}.OUTPUT_OFF"
                )
            self._active_guarded.pop(channel, None)
            if return_channel is not None:
                self._active_guarded.pop(return_channel, None)
            self._last_forced_v[channel] = 0.0

        vals = self._parse_float_list(raw)
        if len(vals) != 2 * n_pts:
            raise ValueError(
                f"expected {2 * n_pts} floats from TSP printbuffer(nvbuffer2, nvbuffer1), got {len(vals)}"
            )
        return tuple(
            GuardedSmuSample(
                channel=channel,
                forced_v=float(voltages_v[i]),
                sensed_v=vals[2 * i],
                current_a=vals[2 * i + 1],
                guard_enabled=guard_enabled,
                four_wire_sense=four_wire_sense,
            )
            for i in range(n_pts)
        )

    def list_sweep_2d_guarded_smu(
        self,
        step_channel: str,
        step_voltages_v: Sequence[float],
        sweep_channel: str,
        sweep_voltages_v: Sequence[float],
        *,
        step_current_limit_a: float = 1.0e-4,
        sweep_current_limit_a: float = 5.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
        source_bias: tuple[str, float] | None = None,
        body_bias: tuple[str, float] | None = None,
    ) -> tuple[TwoChannelSmuSample, ...]:
        if not step_voltages_v or not sweep_voltages_v:
            raise ValueError("step_voltages_v and sweep_voltages_v must both be non-empty")
        if step_current_limit_a <= 0.0 or sweep_current_limit_a <= 0.0:
            raise ValueError("current limits must be positive")
        if nplc <= 0.0 or settling_delay_s < 0.0:
            raise ValueError("nplc must be > 0 and settling_delay_s >= 0")

        step_smu = self.guarded_smu_channels.get(step_channel, "smub")
        sweep_smu = self.guarded_smu_channels.get(sweep_channel, "smua")
        if step_smu == sweep_smu:
            raise ValueError(
                f"2D list sweep requires distinct physical SMU channels, got {step_channel}->{step_smu} "
                f"and {sweep_channel}->{sweep_smu}"
            )
        # Both SMUs are taken by step and sweep, so any further terminal must already be at
        # 0 V by cabling.
        held = dict(b for b in (source_bias, body_bias) if b is not None)
        if return_channel is not None:
            held.setdefault(return_channel, 0.0)
        for channel, volts in held.items():
            if volts != 0.0 or self.lo_wired_returns.get(sweep_channel) != channel:
                raise ValueError(
                    f"cannot drive {channel!r} at {volts:.3f} V: both SMUs are in use by "
                    f"{step_channel!r} and {sweep_channel!r}, and {channel!r} is not a 0 V "
                    f"lo_wired_returns of {sweep_channel!r}"
                )
        if self._scpi_smu is not None:
            self._active_guarded[step_channel] = (float(step_voltages_v[0]), True)
            self._active_guarded[sweep_channel] = (float(sweep_voltages_v[0]), True)
            try:
                return self._scpi_smu.list_sweep_2d(
                    step_label=step_channel,
                    step_smu=step_smu,
                    step_voltages_v=step_voltages_v,
                    sweep_label=sweep_channel,
                    sweep_smu=sweep_smu,
                    sweep_voltages_v=sweep_voltages_v,
                    step_current_limit_a=step_current_limit_a,
                    sweep_current_limit_a=sweep_current_limit_a,
                    nplc=nplc,
                    settling_delay_s=settling_delay_s,
                    guard_enabled=guard_enabled,
                    four_wire_sense=four_wire_sense,
                )
            finally:
                self._active_guarded.pop(step_channel, None)
                self._active_guarded.pop(sweep_channel, None)
                self._last_forced_v[step_channel] = 0.0
                self._last_forced_v[sweep_channel] = 0.0

        n_total = len(step_voltages_v) * len(sweep_voltages_v)
        lua_vg = ", ".join(f"{float(v):.6f}" for v in step_voltages_v)
        lua_vd = ", ".join(f"{float(v):.6f}" for v in sweep_voltages_v)

        self._active_guarded[step_channel] = (float(step_voltages_v[0]), True)
        self._active_guarded[sweep_channel] = (float(sweep_voltages_v[0]), True)
        try:
            self.tsp.write(
                f"-- list_sweep_2d {step_channel}({len(step_voltages_v)}) x "
                f"{sweep_channel}({len(sweep_voltages_v)}) = {n_total} pts"
            )
            for smu, ilim, remote in (
                (sweep_smu, sweep_current_limit_a, four_wire_sense),
                (step_smu, step_current_limit_a, False),
            ):
                self._configure_list_channel(
                    smu,
                    four_wire_sense=remote,
                    guard_enabled=guard_enabled,
                    current_limit_a=ilim,
                    nplc=nplc,
                )
            self.tsp.write(
                f"do local vg_list = {{{lua_vg}}}; local vd_list = {{{lua_vd}}}; "
                f"{step_smu}.source.output = {step_smu}.OUTPUT_ON; "
                f"{sweep_smu}.source.output = {sweep_smu}.OUTPUT_ON; "
                f"for ig = 1, #vg_list do "
                f"{step_smu}.source.levelv = vg_list[ig]; "
                f"for id = 1, #vd_list do "
                f"{sweep_smu}.source.levelv = vd_list[id]; "
                f"delay({settling_delay_s:.6f}); "
                f"{sweep_smu}.measure.iv({sweep_smu}.nvbuffer1, {sweep_smu}.nvbuffer2); "
                f"{step_smu}.measure.iv({step_smu}.nvbuffer1, {step_smu}.nvbuffer2) "
                f"end end; "
                f"{sweep_smu}.source.levelv = 0; {step_smu}.source.levelv = 0; "
                f"{sweep_smu}.source.output = {sweep_smu}.OUTPUT_OFF; "
                f"{step_smu}.source.output = {step_smu}.OUTPUT_OFF end"
            )
            raw = self.tsp.query(
                f"printbuffer(1, {n_total}, "
                f"{sweep_smu}.nvbuffer2, {sweep_smu}.nvbuffer1, "
                f"{step_smu}.nvbuffer2, {step_smu}.nvbuffer1)"
            )
        finally:
            self.tsp.write(
                f"{sweep_smu}.source.levelv = 0; {sweep_smu}.source.output = {sweep_smu}.OUTPUT_OFF"
            )
            self.tsp.write(
                f"{step_smu}.source.levelv = 0; {step_smu}.source.output = {step_smu}.OUTPUT_OFF"
            )
            self._active_guarded.pop(step_channel, None)
            self._active_guarded.pop(sweep_channel, None)
            self._last_forced_v[step_channel] = 0.0
            self._last_forced_v[sweep_channel] = 0.0

        vals = self._parse_float_list(raw)
        if len(vals) != 4 * n_total:
            raise ValueError(
                f"expected {4 * n_total} floats from 2D TSP printbuffer, got {len(vals)}"
            )
        samples: list[TwoChannelSmuSample] = []
        idx = 0
        for vg in step_voltages_v:
            f_vg = float(vg)
            for vd in sweep_voltages_v:
                base = 4 * idx
                samples.append(
                    TwoChannelSmuSample(
                        step_channel=step_channel,
                        step_forced_v=f_vg,
                        step_sensed_v=vals[base + 2],
                        step_current_a=vals[base + 3],
                        sweep_channel=sweep_channel,
                        sweep_forced_v=float(vd),
                        sweep_sensed_v=vals[base],
                        sweep_current_a=vals[base + 1],
                        guard_enabled=guard_enabled,
                        four_wire_sense=four_wire_sense,
                    )
                )
                idx += 1
        return tuple(samples)


class CalCobCouponDieInterface(DieInterface):
    """DieInterface running the native C++17 ``firmware/cal_cob`` protocol core (``STM32G031G8U6``).

    Executes the exact C++17 4-CS SPI surrogate firmware (``CS_N_SEL``, ``CS_N_AUX``,
    ``CS_N_AF``, ``CS_N_EF``), ``500 us + 2000 us`` break-before-make ``CRF03-1A`` reed-relay
    sequencing + ``READY`` handshake, programmable ``CLK / 2^N`` ``RO_OUT`` divider, and
    FIPS 180-4 ``SHA-256("abc")`` KAT, while propagating ``reversed_pin_mating`` and
    ``diode_pd2nw_06v0`` back-powering checks to :class:`SimulatedCalCobBench`.
    """

    _SELECT_TO_IDX: Mapping[str, int] = {
        "SEL": 0,
        "AUX": 1,
        "AF": 2,
        "EF": 3,
    }

    def __init__(self, bench: SimulatedCalCobBench) -> None:
        self.bench = bench
        self.powered = False
        self.clock_on = False
        self.clock_hz = 0
        self.selects = dict.fromkeys(SELECTS, True)
        self.default_ro_gate_ms = 100
        self._lib = load_cal_cob_library()
        self._handle: int | None = int(self._lib.cal_cob_create())

    def close(self) -> None:
        if self._handle is not None:
            self._lib.cal_cob_destroy(self._handle)
            self._handle = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001
            pass

    @property
    def ready(self) -> bool:
        return bool(self._handle and self._lib.cal_cob_ready(self._handle))

    @property
    def led_act_level(self) -> bool:
        """PB8 is high when the calibration board's activity LED is dark."""
        return not self._handle or bool(self._lib.cal_cob_led_act_level(self._handle))

    @property
    def active_relay_mask(self) -> int:
        return int(self._lib.cal_cob_active_relay_mask(self._handle)) if self._handle else 0

    @property
    def target_relay_mask(self) -> int:
        return int(self._lib.cal_cob_target_relay_mask(self._handle)) if self._handle else 0

    @property
    def ro_out_hz(self) -> int:
        return int(self._lib.cal_cob_ro_out_hz(self._handle)) if self._handle else 0

    @property
    def sel_outputs(self) -> int:
        return int(self._lib.cal_cob_sel_outputs(self._handle)) if self._handle else 0

    @property
    def sel_addr(self) -> int:
        return self.sel_outputs & 0x03FF

    @property
    def sel_meas_en(self) -> bool:
        return bool((self.sel_outputs >> 10) & 1)

    @property
    def bbm_count(self) -> int:
        return int(self._lib.cal_cob_bbm_count(self._handle)) if self._handle else 0

    def peek_aux(self, addr: int) -> int:
        if not self._handle:
            return 0
        return int(self._lib.cal_cob_peek_aux(self._handle, addr & 0x7F))

    def advance_us(self, dt_us: int) -> None:
        if self._handle and dt_us > 0:
            self._lib.cal_cob_advance_us(self._handle, int(dt_us))
            self.bench.sync_firmware_monitors()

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
        if (
            self.bench.reversed_pin_mating
            or not self._handle
            or self.bench.effective_dvdd_v < DVDD_MIN_POWERED_V
        ):
            return bytes(len(mosi))
        sel_idx = self._SELECT_TO_IDX.get(select)
        if sel_idx is None or not mosi:
            return bytes(len(mosi))

        prev_sel = self.sel_outputs
        n = len(mosi)
        tx_buf = (ctypes.c_uint8 * n).from_buffer_copy(mosi)
        rx_buf = (ctypes.c_uint8 * n)()
        self._lib.cal_cob_spi_transfer(self._handle, sel_idx, tx_buf, rx_buf, n)
        new_sel = self.sel_outputs

        if select == "SEL" and n == 2 and (mosi[0] == 0x81 or prev_sel != new_sel):
            self.bench.on_mux_selection_commit(prev_sel, new_sel)
        if self.bench.auto_settle_relays and not self.ready:
            self._lib.cal_cob_advance_us(self._handle, 2600)
        self.bench.sync_firmware_monitors()

        if select == "SEL" and self.bench.sel_readback_corrupt and n == 2 and (mosi[0] & 0x80) == 0:
            return bytes((0x00, 0x00))
        return bytes(rx_buf)

    def set_select(self, select: str, level: bool) -> None:
        self.selects[select] = level
        self.bench.sync_firmware_monitors()

    def set_clock(self, on: bool, hz: int) -> None:
        self.clock_on = on
        self.clock_hz = hz if on else 0
        if self._handle:
            self._lib.cal_cob_set_clock_hz(self._handle, self.clock_hz)
        if on and hz > 0:
            self.bench.record_digital_activity("CLK", 3.3)
        self.bench.sync_firmware_monitors()

    def set_power(self, on: bool) -> None:
        self.powered = on
        if not on and self._handle:
            self._lib.cal_cob_reset(self._handle)
            self._lib.cal_cob_set_clock_hz(self._handle, 0)
        self.bench.on_board_die_enable(on)

    def reset(self) -> None:
        if self._handle:
            self._lib.cal_cob_reset(self._handle)
            self._lib.cal_cob_set_clock_hz(
                self._handle, self.clock_hz if self.clock_on else 0
            )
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


class WatchedSelectRegisterModel(SelectRegisterModel):
    """``SelectRegisterModel`` notifying ``SimulatedCalCobBench`` on every ``SEL1`` commit."""

    def __init__(self, bench: SimulatedCalCobBench) -> None:
        super().__init__()
        self._bench = bench

    def write(self, address: int, data: int) -> None:
        prev_outputs = self.outputs
        super().write(address, data)
        if address == self.SEL1:
            self._bench.on_mux_selection_commit(prev_outputs, self.outputs)


class AuxSpineRegisterModel(SerialBusBlock):
    """Auxiliary SPI register map (``CS_N_AUX``) matching ``src/chip_core.sv`` + ``RO_CTRL``.

    * ``0x10``: ``CBCM_CTRL`` (R/W, bit 0 enables two-phase CBCM clock)
    * ``0x20``: read-only ``SEL0`` observation (``ADDR[7:0]``)
    * ``0x21``: read-only ``SEL1`` observation (``{3'b000, RO_READ, RO_EN, MEAS_EN, ADDR[9:8]}``)
    * ``0x23``: read-only ``SLOT_ID`` signature (``0xA0``/``0x90`` Slot A, ``0xB0`` Slot B)
    * ``0x30``: ``RO_CTRL`` (R/W ring-oscillator enable register)
    """

    def __init__(self, sel_reg: SelectRegisterModel, slot_id: int = 0xA0) -> None:
        super().__init__()
        self._sel_reg = sel_reg
        self.slot_id = slot_id & 0xFF

    def reset(self) -> None:
        super().reset()

    def read(self, address: int) -> int:
        if address == 0x20:
            return self._sel_reg.addr & 0xFF
        if address == 0x21:
            return (self._sel_reg.outputs >> 8) & 0x1F
        if address == 0x23:
            return self.slot_id & 0xFF
        return super().read(address)

    def write(self, address: int, data: int) -> None:
        if 0x20 <= address <= 0x2F:
            # 0x20..0x2F is read-only spine observation in src/chip_core.sv
            return
        super().write(address, data)


class SiliconBenchDieInterface(DieInterfaceModel):
    """Active silicon die model wired to :class:`SimulatedCalCobBench` for DUT sweep testing."""

    def __init__(self, bench: SimulatedCalCobBench, *, slot_id: int = 0xA0) -> None:
        sel = WatchedSelectRegisterModel(bench)
        aux = AuxSpineRegisterModel(sel, slot_id=slot_id)
        blocks: dict[str, SerialBusBlock] = {
            sel_name: SerialBusBlock() for sel_name in SELECTS if sel_name not in ("AUX", "SEL")
        }
        blocks["AUX"] = aux
        blocks["SEL"] = sel
        super().__init__(blocks=blocks)
        self.bench = bench
        self.sel_model = sel
        self.aux_model = aux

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
            return bytes(len(mosi))
        return super().transfer(
            select,
            mosi,
            sclk_hz=sclk_hz,
            cs_us=cs_us,
            time_us=time_us,
        )

    def set_select(self, select: str, level: bool) -> None:
        super().set_select(select, level)
        self.bench.sync_firmware_monitors()

    def set_clock(self, on: bool, hz: int) -> None:
        super().set_clock(on, hz)
        if on and hz > 0:
            self.bench.record_digital_activity("CLK", 3.3)
        self.bench.sync_firmware_monitors()

    def set_power(self, on: bool) -> None:
        super().set_power(on)
        self.bench.on_board_die_enable(on)

    def reset(self) -> None:
        super().reset()
        self.bench.sync_firmware_monitors()


class SimulatedCalCobBench(BenchInstrumentSuite):
    """Physics-accurate simulated bench + ``cal_cob`` coupon or pluggable silicon DUT mux.

    Fault-injection & silicon-simulation knobs for deterministic CI testing:
      * ``rail_shunt_ohms``: map any rail (e.g. ``{"VDD": 8.0}`` or ``{"DVDD": 1.5}``) to an
        anomalous shunt resistance to ``GND`` to emulate a factory COB wire-bond/epoxy short.
      * ``open_guard``: simulate a disconnected driven ``GUARD`` ring / unguarded cable on
        ``S4`` (injecting ``open_guard_leakage_a``, default ``450 fA`` > ``20 fA`` spec).
      * ``s4_extra_leakage_a``: arbitrary additional leakage current on ``S4``.
      * ``reversed_pin_mating``: simulate mating a COB with un-mirrored ``n`` instead of
        ``71 - n`` pin numbering across ``J1``.
      * ``silicon_slot_id``: when set (e.g. ``0xA0`` for Slot A or ``0xB0`` for Slot B),
        wires :class:`SiliconBenchDieInterface` (`CS_N_SEL`, `CS_N_AUX` `0x23` `SLOT_ID`,
        `0x30` `RO_CTRL`, `READY=1`) instead of passive ``cal_cob`` ``R11`` loopback.
      * ``dut_models``: pluggable mapping of 10-bit ``CS_N_SEL`` ``addr`` -> DUT model
        implementing ``measure_1d(...)`` / ``measure_2d(...)`` (including ``510`` Open,
        ``511`` Short, precision resistors, and ``03v3``/``06v0`` MOSFET I-V models).
      * ``enforce_break_before_make``: when ``True``, raises :class:`HotSwitchError`
        immediately if ``CS_N_SEL`` transitions while any guarded SMU is active.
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
        silicon_slot_id: int | None = None,
        dut_models: Mapping[int, object] | None = None,
        enforce_break_before_make: bool = False,
        ready_stuck_low: bool = False,
        auto_settle_relays: bool = True,
        mcu_run_current_a: float = 4.0e-3,
        sel_readback_corrupt: bool = False,
    ) -> None:
        self.rail_shunt_ohms: dict[str, float] = dict(rail_shunt_ohms or {})
        self.open_guard = open_guard
        self.open_guard_leakage_a = open_guard_leakage_a
        self.s4_extra_leakage_a = s4_extra_leakage_a
        self.reversed_pin_mating = reversed_pin_mating
        self.ro_gate_ms = ro_gate_ms
        self.silicon_slot_id = silicon_slot_id
        self.dut_models: dict[int, object] = dict(dut_models or {})
        self.enforce_break_before_make = enforce_break_before_make
        self.ready_stuck_low = ready_stuck_low
        self.auto_settle_relays = auto_settle_relays
        self.mcu_run_current_a = mcu_run_current_a
        self.sel_readback_corrupt = sel_readback_corrupt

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
        self.mux_transitions: list[MuxTransitionEvent] = []
        self.hot_switch_events: list[HotSwitchEvent] = []
        self.hot_switch_violations: list[str] = []
        self.sweep_digital_states: list[dict[str, object]] = []
        self._transport: FirmwareSimTransport | None = None
        self._board_die_en: bool = False
        self._sweep_point_counter: int = 0

    @property
    def silicon_die(self) -> SiliconBenchDieInterface | None:
        if self._transport is not None and isinstance(self._transport.die, SiliconBenchDieInterface):
            return self._transport.die
        return None

    @property
    def cal_cob_die(self) -> CalCobCouponDieInterface | None:
        if self._transport is not None and isinstance(self._transport.die, CalCobCouponDieInterface):
            return self._transport.die
        return None

    def create_firmware_transport(self) -> FirmwareSimTransport:
        """Create and bind a :class:`FirmwareSimTransport` wired to this bench."""
        if self.silicon_slot_id is not None or self.dut_models:
            return self.create_silicon_transport(
                slot_id=0xA0 if self.silicon_slot_id is None else self.silicon_slot_id
            )
        die = CalCobCouponDieInterface(self)
        transport = FirmwareSimTransport(die=die)
        self.attach_firmware_transport(transport)
        return transport

    def create_silicon_transport(
        self,
        *,
        slot_id: int = 0xA0,
        dut_models: Mapping[int, object] | None = None,
    ) -> FirmwareSimTransport:
        """Create and bind a :class:`FirmwareSimTransport` backed by :class:`SiliconBenchDieInterface`."""
        self.silicon_slot_id = slot_id
        if dut_models is not None:
            self.dut_models.update(dut_models)
        die = SiliconBenchDieInterface(self, slot_id=slot_id)
        transport = FirmwareSimTransport(die=die)
        self.attach_silicon_transport(transport, slot_id=slot_id)
        return transport

    def attach_silicon_transport(
        self,
        transport: FirmwareSimTransport,
        *,
        slot_id: int = 0xA0,
        dut_models: Mapping[int, object] | None = None,
    ) -> None:
        """Attach :class:`SiliconBenchDieInterface` to an existing :class:`FirmwareSimTransport`."""
        self.silicon_slot_id = slot_id
        if dut_models is not None:
            self.dut_models.update(dut_models)
        if not isinstance(transport.die, SiliconBenchDieInterface) or transport.die.bench is not self:
            si_die = SiliconBenchDieInterface(self, slot_id=slot_id)
            transport.die = si_die
            transport.hardware.die = si_die
        else:
            transport.die.aux_model.slot_id = slot_id & 0xFF
        self._bind_firmware_transport(transport)

    def attach_firmware_transport(self, transport: FirmwareSimTransport) -> None:
        """Bind an existing :class:`FirmwareSimTransport` to the die this bench selects.

        An explicit ``silicon_slot_id`` (``0`` included) or a nonempty ``dut_models`` table
        selects :class:`SiliconBenchDieInterface`; with neither, the ``cal_cob`` coupon.
        """
        if self.silicon_slot_id is not None or self.dut_models:
            self.attach_silicon_transport(
                transport,
                slot_id=0xA0 if self.silicon_slot_id is None else self.silicon_slot_id,
            )
            return
        if not isinstance(transport.die, CalCobCouponDieInterface) or transport.die.bench is not self:
            coupon_die = CalCobCouponDieInterface(self)
            transport.die = coupon_die
            transport.hardware.die = coupon_die
        self._bind_firmware_transport(transport)

    def _bind_firmware_transport(self, transport: FirmwareSimTransport) -> None:
        """Bind ``transport`` to this bench, install its live monitors and take a first reading."""
        self._transport = transport
        transport.hardware.edge_counts = _DynamicEdgeCounts(self)
        transport.hardware.adc_millivolts = _DynamicAdcMillivolts(self)
        transport.hardware.inputs = _DynamicInputs(self)
        transport.hardware.i2c_devices[Ina228Model.address] = _DynamicIna228Model(self)
        self.sync_firmware_monitors()

    def active_guarded_smus(self) -> dict[str, tuple[float, bool]]:
        return {
            ch: (cfg.voltage_v, cfg.enabled)
            for ch, cfg in self.guarded_smus.items()
            if cfg.enabled or abs(cfg.voltage_v) > 0.0
        }

    def park_guarded_smus(self) -> None:
        for ch in list(self.guarded_smus):
            self.guarded_smus[ch] = _ChannelSetting()

    def on_mux_selection_commit(self, prev_outputs: int, new_outputs: int) -> None:
        """Record ``CS_N_SEL`` transition and detect any hot-switched SMU channels."""
        prev_addr = prev_outputs & 0x3FF
        prev_meas = bool((prev_outputs >> 10) & 1)
        new_addr = new_outputs & 0x3FF
        new_meas = bool((new_outputs >> 10) & 1)
        active = tuple(
            (ch, cfg.voltage_v, cfg.enabled)
            for ch, cfg in sorted(self.guarded_smus.items())
            if cfg.enabled or abs(cfg.voltage_v) > 0.0
        )
        clk_hz = (
            self._transport.hardware.clock_hz
            if (self._transport is not None and self._transport.hardware.clock_on)
            else 0
        )
        self.mux_transitions.append(
            MuxTransitionEvent(
                prev_addr=prev_addr,
                prev_meas_en=prev_meas,
                new_addr=new_addr,
                new_meas_en=new_meas,
                active_smus=active,
                clock_hz=clk_hz,
            )
        )
        if active and prev_outputs != new_outputs:
            summary = ", ".join(f"{c}={v:.4f}V(en={en})" for c, v, en in active)
            detail = (
                f"Hot-switched CS_N_SEL ({prev_addr}, meas_en={int(prev_meas)}) -> "
                f"({new_addr}, meas_en={int(new_meas)}) while SMU(s) active: {summary}"
            )
            self.hot_switch_events.append(
                HotSwitchEvent(
                    prev_addr=prev_addr,
                    new_addr=new_addr,
                    active_smus=active,
                    detail=detail,
                )
            )
            self.hot_switch_violations.append(detail)
            if self.enforce_break_before_make:
                raise HotSwitchError(detail)

    def _record_sweep_digital_snapshot(self) -> None:
        hw = self._transport.hardware if self._transport is not None else None
        si = self.silicon_die
        cc = self.cal_cob_die
        if si is not None:
            ro_ctrl = int(si.aux_model.read(0x30))
            cbcm_ctrl = int(si.aux_model.read(0x10))
        elif cc is not None:
            ro_ctrl = cc.peek_aux(0x30)
            cbcm_ctrl = cc.peek_aux(0x10)
        else:
            ro_ctrl = 0
            cbcm_ctrl = 0
        self.sweep_digital_states.append(
            {
                "clock_on": bool(hw.clock_on) if hw is not None else False,
                "clock_hz": int(hw.clock_hz if (hw is not None and hw.clock_on) else 0),
                "ro_ctrl": ro_ctrl,
                "cbcm_ctrl": cbcm_ctrl,
            }
        )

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
            # R13 = 10.00 kohm 0.1% quiescent VDD signature on cal_cob v2
            return CAL_COB_R13_VDD_OHMS
        if rail == "VPP":
            # R6 = 100 kohm on cal_cob (+ 10 kohm series when probed from VPP_PROT)
            return CAL_COB_R6_VPP_OHMS
        if rail == "VPROG":
            # K2 relay is DISARMED in the cold state -> VPROG_SRC contact is open (>1e9 ohm)
            return 1.0e9
        if rail == "PUMP_OUT":
            # Behind R8 (100 kohm) to unpowered DVDD
            return CAL_COB_R8_PUMP_PULLUP_OHMS
        if rail == "VDDH_I":
            return CAL_COB_R14_VDDH1_OHMS
        if rail == "VDDH_II":
            return CAL_COB_R15_VDDH2_OHMS
        if rail == "VDDH_III":
            return CAL_COB_R16_VDDH3_OHMS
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
        cc = self.cal_cob_die
        if cc is not None:
            cc.set_clock(hw.clock_on, hw.clock_hz)
            cc.advance_us(self.ro_gate_ms * 1000)
            return round(cc.ro_out_hz * self.ro_gate_ms / 1000.0)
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

        # R8 = 100 kohm pull-up to PUMP_OUT -> R_PUMP_SERIES (10 kohm) -> K3 (shorted to GND vs 2.002 Mohm divider)
        pump_measuring = False
        if self._transport is not None:
            pump_measuring = not self._transport.hardware.pump_shorted
        if pump_measuring:
            i_r8 = v_dvdd / (
                CAL_COB_R8_PUMP_PULLUP_OHMS + BOARD_R_PUMP_SERIES_OHMS + BOARD_R_PUMP_MON_DIV_OHMS
            )
        else:
            i_r8 = v_dvdd / (CAL_COB_R8_PUMP_PULLUP_OHMS + BOARD_R_PUMP_SERIES_OHMS)
        # U1 shares DVDD with R9. Its modeled run current is not a calibration value.
        i_mcu = self.mcu_run_current_a if self.cal_cob_die and v_dvdd >= DVDD_MIN_POWERED_V else 0.0
        return i_r9 + i_r8 + i_mcu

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
        vpp_armed = hw.hv_relays_energized["VPP"]
        vpp_ch = self.hv_channels["VPP"]
        v_vpp_prot = vpp_ch.voltage_v if (vpp_armed and vpp_ch.enabled) else 0.0
        hw.adc_millivolts["VPP_MON"] = round(v_vpp_prot * 1000.0 * 240000.0 / 1840000.0)

        # VPROG_MON: K2 armed connects VPROG_SRC -> 1.0 ohm -> VPROG (loaded by R7=220R || 22k divider)
        vprog_armed = hw.hv_relays_energized["VPROG"]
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

        # PUMP_MON: K3 shorted -> 0 mV; K3 measuring -> DVDD * 2.002M / (100k + 10k + 2.002M)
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
        hw.adc_millivolts["PUMP_MON"] = round(v_pump_div_in * 1000.0 * 402000.0 / 2002000.0)

        if self.ready_stuck_low:
            hw.inputs["READY"] = False
        elif self.silicon_die is not None:
            hw.inputs["READY"] = bool(v_dvdd >= DVDD_MIN_POWERED_V and not self.reversed_pin_mating)
        elif self.cal_cob_die is not None:
            hw.inputs["READY"] = bool(
                v_dvdd >= DVDD_MIN_POWERED_V
                and not self.reversed_pin_mating
                and self.cal_cob_die.ready
            )
        else:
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
            if v <= 0.0:
                return 0.0, 0.0
            ilim = (
                self.supplies["VDD"].current_limit_a
                if self.supplies["VDD"].enabled
                else DEFAULT_SUPPLY_CURRENT_LIMIT_A
            )
            if "VDD" in self.rail_shunt_ohms:
                r_s = max(self.rail_shunt_ohms["VDD"], 1e-6)
                return v, min(v / r_s, ilim)
            if self.reversed_pin_mating:
                return v, 0.0
            i_r13 = v / CAL_COB_R13_VDD_OHMS
            return v, min(i_r13, ilim)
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
            armed = hw.hv_relays_energized["VPP"] if hw is not None else True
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
            armed = hw.hv_relays_energized["VPROG"] if hw is not None else True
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

    def _active_silicon_dut(self) -> object | None:
        si = self.silicon_die
        if si is None or not si.sel_model.meas_en:
            return None
        return self.dut_models.get(si.sel_model.addr)

    @staticmethod
    def _clamp_compliance(i_val: float, limit_a: float) -> float:
        return max(-abs(limit_a), min(abs(limit_a), i_val))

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
        use_4w = four_wire_sense or (
            sense_hi_channel is not None and sense_lo_channel is not None
        )

        dut = self._active_silicon_dut()
        if dut is not None and hasattr(dut, "measure_1d"):
            pt_idx = self._sweep_point_counter
            self._sweep_point_counter += 1
            sensed_v, i_raw = dut.measure_1d(
                v_force,
                four_wire_sense=use_4w,
                guard_ok=guard_ok,
                point_index=pt_idx,
            )
            if not guard_ok:
                i_raw += math.copysign(self.open_guard_leakage_a, v_force) if v_force != 0.0 else 0.0
            i_clamped = self._clamp_compliance(i_raw, ch.current_limit_a)
            return GuardedSmuSample(channel, v_force, sensed_v, i_clamped, guard_ok, use_4w)

        if self.silicon_die is not None:
            # Silicon die fitted, either meas_en == 0 or unassigned mux code -> open guarded pad floor
            leak = CAL_COB_S4_BASELINE_LEAKAGE_A + self.s4_extra_leakage_a
            if not guard_ok:
                leak += self.open_guard_leakage_a
            i_meas = math.copysign(leak, v_force) if v_force != 0.0 else 0.0
            return GuardedSmuSample(channel, v_force, v_force, i_meas, guard_ok, use_4w)

        if self.reversed_pin_mating:
            # Under un-mirrored 1..70 mating:
            # - F1..F4, S1..S3 (MB pins 37..43) land on COB pins 37..43 (unassigned spares -> OPEN!)
            # - S4 (MB pin 36) lands on COB pin 36 (GUARD ring -> low-impedance tie to GUARD!)
            if channel == "S4":
                i_mismated = self._clamp_compliance(v_force / 10.0, ch.current_limit_a)
                return GuardedSmuSample(channel, v_force, v_force, i_mismated, guard_ok, four_wire_sense)
            return GuardedSmuSample(channel, v_force, v_force, 0.0, guard_ok, four_wire_sense)

        # Permanent unswitched guarded witnesses on cal_cob v2 (independent of relay matrix):
        if channel == "S4":
            # Intentionally OPEN inside bare-ENIG driven GUARD ring (< 20 fA system leakage floor)
            leak = CAL_COB_S4_BASELINE_LEAKAGE_A + self.s4_extra_leakage_a
            if not guard_ok:
                leak += self.open_guard_leakage_a
            i_meas = math.copysign(leak, v_force) if v_force != 0.0 else 0.0
            return GuardedSmuSample(channel, v_force, v_force, i_meas, guard_ok, four_wire_sense)

        if channel == "F4":
            # Permanent C5 = 10.0 pF +/-0.05 pF High-Q C0G/NP0 witness (F4 -> C5 -> GND, >= 5 Tohm DC IR)
            leak = CAL_COB_S4_BASELINE_LEAKAGE_A + (0.0 if guard_ok else self.open_guard_leakage_a)
            i_dc = v_force / CAL_COB_C5_DC_IR_OHMS + (math.copysign(leak, v_force) if v_force != 0.0 else 0.0)
            return GuardedSmuSample(
                channel,
                v_force,
                v_force,
                self._clamp_compliance(i_dc, ch.current_limit_a),
                guard_ok,
                four_wire_sense,
            )

        # Switched coaxial reed-relay matrix K1..K18 (CRF03-1A 3.0 V coils powered from VDD):
        cc = self.cal_cob_die
        active_mask = (
            cc.active_relay_mask
            if (cc is not None and self.effective_vdd_v >= CAL_COB_CRF03_MIN_PULLIN_V)
            else 0
        )
        open_leak = CAL_COB_S4_BASELINE_LEAKAGE_A + (0.0 if guard_ok else self.open_guard_leakage_a)

        # ADDR=511: True 4-wire Kelvin Short (K1..K4 -> solid-copper KELVIN_STAR across F1/S1/S2/F2)
        if active_mask == (CAL_COB_DRV1 | CAL_COB_DRV2) and channel in ("F1", "F2", "S1", "S2"):
            v_ret = (
                self.guarded_smus[ch.return_channel].voltage_v
                if (ch.return_channel and self.guarded_smus[ch.return_channel].enabled)
                else 0.0
            )
            v_diff = v_force - v_ret
            r_2w = 2.0 * CAL_COB_REED_RON_OHMS + CAL_COB_KELVIN_STAR_OHMS
            i_raw = v_diff / r_2w
            i_clamped = self._clamp_compliance(i_raw, ch.current_limit_a)
            use_4w_511 = four_wire_sense or (
                {sense_hi_channel, sense_lo_channel} == {"S1", "S2"}
            )
            v_sensed = (
                (v_ret + i_clamped * CAL_COB_KELVIN_STAR_OHMS)
                if use_4w_511
                else (v_ret + i_clamped * r_2w)
            )
            return GuardedSmuSample(channel, v_force, v_sensed, i_clamped, guard_ok, use_4w_511)

        # ADDR=1: True 4-wire Kelvin Bridge (F1 -> K7 -> R2 22R -> S1/R3 1.000k -> S2/R4 22R -> K10 -> F2)
        if active_mask == CAL_COB_DRV4 and channel in ("F1", "F2"):
            v_ret = (
                self.guarded_smus[ch.return_channel].voltage_v
                if (ch.return_channel and self.guarded_smus[ch.return_channel].enabled)
                else 0.0
            )
            v_diff = v_force - v_ret
            r_total = (
                CAL_COB_R2_MUX_OHMS
                + CAL_COB_R3_KELVIN_OHMS
                + CAL_COB_R4_MUX_OHMS
                + 2.0 * CAL_COB_REED_RON_OHMS
            )
            i_raw = v_diff / r_total
            i_clamped = self._clamp_compliance(i_raw, ch.current_limit_a)
            use_4w_k = four_wire_sense or (
                {sense_hi_channel, sense_lo_channel} == {"S1", "S2"}
            )
            v_sensed = (
                (v_ret + i_clamped * CAL_COB_R3_KELVIN_OHMS)
                if use_4w_k
                else (v_ret + i_clamped * r_total)
            )
            return GuardedSmuSample(channel, v_force, v_sensed, i_clamped, guard_ok, use_4w_k)

        # ADDR=2: R1 = 100 Gohm Ohmite HVC1206 electrometer standard (F1/S1 -> K1/K2 -> K11 -> R1 -> GND)
        if active_mask == (CAL_COB_DRV1 | CAL_COB_DRV5) and channel in ("F1", "S1"):
            leak = 0.0 if guard_ok else self.open_guard_leakage_a
            i_meas = v_force / CAL_COB_R1_100G_OHMS + (math.copysign(leak, v_force) if v_force != 0.0 else 0.0)
            return GuardedSmuSample(
                channel,
                v_force,
                v_force,
                self._clamp_compliance(i_meas, ch.current_limit_a),
                guard_ok,
                use_4w,
            )

        # ADDR=3: R5 = 1.00 Gohm Ohmite HVC0805 high-Z standard (F1/S1 -> K1/K2 -> K12 -> R5 -> GND)
        if active_mask == (CAL_COB_DRV1 | CAL_COB_DRV6) and channel in ("F1", "S1"):
            leak = 0.0 if guard_ok else self.open_guard_leakage_a
            i_meas = v_force / CAL_COB_R5_1G_OHMS + (math.copysign(leak, v_force) if v_force != 0.0 else 0.0)
            return GuardedSmuSample(
                channel,
                v_force,
                v_force,
                self._clamp_compliance(i_meas, ch.current_limit_a),
                guard_ok,
                use_4w,
            )

        # ADDR=452 (C3 = 10.0 pF 4TP) & ADDR=454 (C4 = 100.0 pF 4TP) floating C0G standards across F1/S1 <-> F2/S2
        if active_mask in (
            CAL_COB_DRV1 | CAL_COB_DRV3 | CAL_COB_DRV7,
            CAL_COB_DRV1 | CAL_COB_DRV3 | CAL_COB_DRV8,
        ) and channel in ("F1", "S1", "F2", "S2"):
            other_v = 0.0
            if channel in ("F1", "S1") and self.guarded_smus["F2"].enabled:
                other_v = self.guarded_smus["F2"].voltage_v
            elif channel in ("F2", "S2") and self.guarded_smus["F1"].enabled:
                other_v = self.guarded_smus["F1"].voltage_v
            v_diff = v_force - other_v
            i_dc = v_diff / CAL_COB_C5_DC_IR_OHMS + (
                math.copysign(open_leak, v_diff) if v_diff != 0.0 else 0.0
            )
            return GuardedSmuSample(
                channel,
                v_force,
                v_force,
                self._clamp_compliance(i_dc, ch.current_limit_a),
                guard_ok,
                use_4w,
            )

        # ADDR=256: Discrete reference NMOS Q1 (BSS138: Drain=F1/S1, Gate=F2/S2, Source=F3/S3)
        if active_mask == (CAL_COB_DRV1 | CAL_COB_DRV3 | CAL_COB_DRV9) and channel in (
            "F1",
            "S1",
            "F2",
            "S2",
            "F3",
            "S3",
        ):
            v_d = self.guarded_smus["F1"].voltage_v if self.guarded_smus["F1"].enabled else (
                v_force if channel in ("F1", "S1") else 0.0
            )
            v_g = self.guarded_smus["F2"].voltage_v if self.guarded_smus["F2"].enabled else (
                v_force if channel in ("F2", "S2") else 0.0
            )
            v_s = self.guarded_smus["F3"].voltage_v if self.guarded_smus["F3"].enabled else (
                v_force if channel in ("F3", "S3") else 0.0
            )
            vgs = v_g - v_s
            vds_ext = v_d - v_s
            r_ser = 2.0 * CAL_COB_REED_RON_OHMS + CAL_COB_KELVIN_STAR_OHMS
            vth_q1 = 1.15
            beta_q1 = 2.4e-3
            n_vt_q1 = 0.085 / math.log(10.0)
            i_sub0_q1 = 1.0e-7
            lam_q1 = 0.02

            def _bss138_id(vgs_val: float, vds_val: float) -> float:
                if vds_val <= 0.0:
                    return 0.0
                vds_f = 1.0 - math.exp(-vds_val / n_vt_q1)
                x_val = (vgs_val - vth_q1) / n_vt_q1
                if x_val < 0.0:
                    return i_sub0_q1 * math.exp(x_val) * vds_f * (1.0 + lam_q1 * vds_val)
                v_ov_val = n_vt_q1 * math.log1p(math.exp(min(x_val, 60.0)))
                if vds_val < v_ov_val:
                    i_str = beta_q1 * (v_ov_val * vds_val - 0.5 * vds_val * vds_val)
                else:
                    i_str = 0.5 * beta_q1 * v_ov_val * v_ov_val
                return (i_sub0_q1 * vds_f + i_str) * (1.0 + lam_q1 * vds_val)

            sign_d = 1.0 if vds_ext >= 0.0 else -1.0
            vds_abs = abs(vds_ext)
            vds_int = vds_abs
            for _ in range(6):
                i_est = _bss138_id(vgs, max(vds_int, 0.0))
                vds_int = 0.5 * vds_int + 0.5 * max(vds_abs - i_est * r_ser, 0.0)
            i_ch = sign_d * _bss138_id(vgs, max(vds_int, 0.0))

            if channel in ("F2", "S2"):
                i_gate = 1.0e-15 * vgs + (math.copysign(open_leak, v_force) if v_force != 0.0 else 0.0)
                return GuardedSmuSample(
                    channel,
                    v_force,
                    v_force,
                    self._clamp_compliance(i_gate, ch.current_limit_a),
                    guard_ok,
                    use_4w,
                )
            if channel in ("F1", "S1"):
                i_drain = i_ch + (math.copysign(open_leak, v_force) if v_force != 0.0 else 0.0)
                i_clamped = self._clamp_compliance(i_drain, ch.current_limit_a)
                vd_sensed = (
                    (v_force - i_clamped * 2.0 * CAL_COB_REED_RON_OHMS)
                    if use_4w
                    else v_force
                )
                return GuardedSmuSample(channel, v_force, vd_sensed, i_clamped, guard_ok, use_4w)
            # Source return channel F3 / S3
            i_src = -i_ch
            return GuardedSmuSample(
                channel,
                v_force,
                v_force,
                self._clamp_compliance(i_src, ch.current_limit_a),
                guard_ok,
                use_4w,
            )

        # Default (ADDR=510 Open, MEAS_EN=0, or unassigned ADDR): >= 10 Tohm coaxial reed open floor
        i_open = math.copysign(open_leak, v_force) if v_force != 0.0 else 0.0
        return GuardedSmuSample(channel, v_force, v_force, i_open, guard_ok, use_4w)

    def list_sweep_guarded_smu(
        self,
        channel: str,
        voltages_v: Sequence[float],
        *,
        current_limit_a: float = 1.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
        sense_hi_channel: str | None = None,
        sense_lo_channel: str | None = None,
    ) -> tuple[GuardedSmuSample, ...]:
        if not voltages_v:
            raise ValueError("voltages_v must contain at least one sweep point")
        if current_limit_a <= 0.0 or nplc <= 0.0 or settling_delay_s < 0.0:
            raise ValueError("invalid list_sweep_guarded_smu timing or compliance argument")
        if return_channel == channel:
            raise ValueError(f"cannot apply return_channel={return_channel!r} on the force channel")

        samples: list[GuardedSmuSample] = []
        try:
            if return_channel is not None:
                self.set_guarded_smu(
                    return_channel, 0.0, current_limit_a, True, guard_enabled=guard_enabled
                )
            for v in voltages_v:
                self.set_guarded_smu(
                    channel,
                    float(v),
                    current_limit_a,
                    True,
                    guard_enabled=guard_enabled,
                    four_wire_sense=four_wire_sense,
                    return_channel=return_channel,
                )
                self._record_sweep_digital_snapshot()
                samples.append(
                    self.measure_guarded_smu(
                        channel,
                        four_wire_sense=four_wire_sense,
                        sense_hi_channel=sense_hi_channel,
                        sense_lo_channel=sense_lo_channel,
                    )
                )
        finally:
            self.set_guarded_smu(channel, 0.0, current_limit_a, False, guard_enabled=guard_enabled)
            if return_channel is not None:
                self.set_guarded_smu(
                    return_channel, 0.0, current_limit_a, False, guard_enabled=guard_enabled
                )
        return tuple(samples)

    def list_sweep_2d_guarded_smu(
        self,
        step_channel: str,
        step_voltages_v: Sequence[float],
        sweep_channel: str,
        sweep_voltages_v: Sequence[float],
        *,
        step_current_limit_a: float = 1.0e-4,
        sweep_current_limit_a: float = 5.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
        source_bias: tuple[str, float] | None = None,
        body_bias: tuple[str, float] | None = None,
    ) -> tuple[TwoChannelSmuSample, ...]:
        if not step_voltages_v or not sweep_voltages_v:
            raise ValueError("step_voltages_v and sweep_voltages_v must both be non-empty")
        if step_channel == sweep_channel:
            raise ValueError("step_channel and sweep_channel must be distinct")
        if step_current_limit_a <= 0.0 or sweep_current_limit_a <= 0.0:
            raise ValueError("current limits must be positive")
        if nplc <= 0.0 or settling_delay_s < 0.0:
            raise ValueError("nplc must be > 0 and settling_delay_s >= 0")

        held = {b[0]: float(b[1]) for b in (source_bias, body_bias) if b is not None}
        if return_channel is not None:
            held.setdefault(return_channel, 0.0)
        for channel in held:
            if channel in (step_channel, sweep_channel) or channel not in self.guarded_smus:
                raise ValueError(f"cannot drive {channel!r} as an independent bias channel")
        source_v = 0.0 if source_bias is None else float(source_bias[1])
        body_v = 0.0 if body_bias is None else float(body_bias[1])
        biased = source_v != 0.0 or body_v != 0.0

        samples: list[TwoChannelSmuSample] = []
        guard_ok = guard_enabled and not self.open_guard
        try:
            for channel, volts in held.items():
                self.set_guarded_smu(
                    channel, volts, sweep_current_limit_a, True, guard_enabled=guard_enabled
                )
            for vg in step_voltages_v:
                f_vg = float(vg)
                self.set_guarded_smu(
                    step_channel,
                    f_vg,
                    step_current_limit_a,
                    True,
                    guard_enabled=guard_enabled,
                )
                for vd in sweep_voltages_v:
                    f_vd = float(vd)
                    self.set_guarded_smu(
                        sweep_channel,
                        f_vd,
                        sweep_current_limit_a,
                        True,
                        guard_enabled=guard_enabled,
                        four_wire_sense=four_wire_sense,
                        return_channel=return_channel,
                    )
                    self._record_sweep_digital_snapshot()
                    dut = self._active_silicon_dut()
                    if biased and not hasattr(dut, "measure_terminals"):
                        # Only the cal_cob Q1 (ADDR=256, source on F3/S3) references a source
                        # voltage without a terminal-aware model.
                        cc = self.cal_cob_die
                        q1 = CAL_COB_DRV1 | CAL_COB_DRV3 | CAL_COB_DRV9
                        if not (
                            dut is None
                            and cc is not None
                            and cc.active_relay_mask == q1
                            and body_v == 0.0
                            and source_bias is not None
                            and source_bias[0] in ("F3", "S3")
                        ):
                            raise ValueError(
                                "the simulated DUT cannot apply a source or body bias"
                            )
                    if dut is not None and hasattr(dut, "measure_2d"):
                        pt_idx = self._sweep_point_counter
                        self._sweep_point_counter += 1
                        terminal_aware = hasattr(dut, "measure_terminals")
                        measure = dut.measure_terminals if terminal_aware else dut.measure_2d
                        vg_sensed, ig_raw, vd_sensed, id_raw = measure(
                            f_vg,
                            f_vd,
                            *((source_v, body_v) if terminal_aware else ()),
                            four_wire_sense=four_wire_sense,
                            guard_ok=guard_ok,
                            point_index=pt_idx,
                        )
                        samples.append(
                            TwoChannelSmuSample(
                                step_channel=step_channel,
                                step_forced_v=f_vg,
                                step_sensed_v=vg_sensed,
                                step_current_a=self._clamp_compliance(ig_raw, step_current_limit_a),
                                sweep_channel=sweep_channel,
                                sweep_forced_v=f_vd,
                                sweep_sensed_v=vd_sensed,
                                sweep_current_a=self._clamp_compliance(id_raw, sweep_current_limit_a),
                                guard_enabled=guard_ok,
                                four_wire_sense=four_wire_sense,
                            )
                        )
                    else:
                        step_s = self.measure_guarded_smu(step_channel)
                        sweep_s = self.measure_guarded_smu(
                            sweep_channel, four_wire_sense=four_wire_sense
                        )
                        samples.append(
                            TwoChannelSmuSample(
                                step_channel=step_channel,
                                step_forced_v=f_vg,
                                step_sensed_v=step_s.sensed_v,
                                step_current_a=step_s.current_a,
                                sweep_channel=sweep_channel,
                                sweep_forced_v=f_vd,
                                sweep_sensed_v=sweep_s.sensed_v,
                                sweep_current_a=sweep_s.current_a,
                                guard_enabled=sweep_s.guard_enabled,
                                four_wire_sense=four_wire_sense,
                            )
                        )
        finally:
            self.set_guarded_smu(
                sweep_channel, 0.0, sweep_current_limit_a, False, guard_enabled=guard_enabled
            )
            self.set_guarded_smu(
                step_channel, 0.0, step_current_limit_a, False, guard_enabled=guard_enabled
            )
            for channel in held:
                self.set_guarded_smu(
                    channel, 0.0, sweep_current_limit_a, False, guard_enabled=guard_enabled
                )
        return tuple(samples)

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
