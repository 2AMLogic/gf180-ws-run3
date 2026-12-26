# SPDX-License-Identifier: Apache-2.0
"""Hardware-timed SMU LIST sweeps & Zero-Hot-Switching Break-Before-Make Orchestrator.

Implements unattended ~21 ms/point hardware-timed 1D Kelvin and 2D MOSFET I-V
characterization sweeps across Keithley 2602B/2636B (TSP Lua ``nvbuffer``) and
standard SCPI ``SOUR:LIST:VOLT`` SMUs (Keysight B2902B / Keithley 2450), while
enforcing four electrical-safety and low-noise metrology invariants:

1. **Back-Powering Guard (``DVDD >= 2.7 V``)**: Raises :class:`BackPoweringError`
   before arming any SMU if ``DVDD`` is unpowered or if any requested voltage on
   a ``"03v3"`` structure exceeds ``DVDD + 0.30 V``.
2. **Thin-Oxide Overvoltage Guard (:class:`OxideOverstressError`)**: Enforces
   per-DUT ``voltage_domain`` ceilings (``|V| <= 3.60 V`` for ``"03v3"``,
   ``|V| <= 5.50 V`` for ``"06v0"``) before arming the SMU.
3. **Break-Before-Make (:class:`HotSwitchError`)**: Parks and verifies all
   guarded SMU channels at ``0.000 V`` / ``OUTPUT_OFF`` before any ``CS_N_SEL``
   transition, verifies ``CS_N_SEL`` readback and ``READY == 1``, and guarantees
   ``0.000 V`` / ``OUTPUT_OFF`` in a ``try ... finally:`` block even on mid-sweep
   socket or compliance exceptions.
4. **Quiet-Substrate Digital Freeze (``quiet_digital=True``)**: After latching
   ``CS_N_SEL`` and confirming ``READY``, disables active on-die ring oscillators
   / CBCM clocks on ``CS_N_AUX`` and stops ``CLK`` (``board.set_clock(False)``
   -> ``0 Hz`` DC) throughout the analog sweep, restoring prior clock and
   oscillator state after the SMUs park.

Also provides ``code 510`` (Open leakage baseline + :math:`F_{95}` 95th-percentile
resolution floor) and ``code 511`` (Short series mux resistance) de-embedding,
plus ``CS_N_AUX`` ``0x23`` (``SLOT_ID``) auto-identification (``"slot_a"``,
``"slot_b"``, or ``"cal_cob"``) tagged onto every exported JSON/CSV dataset.
"""

from __future__ import annotations

import csv
import io
import json
import math
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from .blocks import Selection
from .client import Board
from .safety import (
    DVDD_MIN_POWERED_V,
    BackPoweringError,
    BenchInstrumentSuite,
    GuardedSmuSample,
    HotSwitchError,
    MuxNotReadyError,
    OxideOverstressError,
    SafetyError,
    ScpiTspBenchAdapter,
    SimulatedCalCobBench,
    TwoChannelSmuSample,
)

VoltageDomain = Literal["03v3", "06v0", "hv"]
SmuDialect = Literal["tsp", "scpi"]
SlotTag = Literal["slot_a", "slot_b", "cal_cob", "unknown"]

MUX_CODE_OPEN: int = 510
MUX_CODE_SHORT: int = 511
MAX_SHORT_LOOP_OHMS = 1_000.0

SLOT_A_NNATIVE_MUX_CODES: frozenset[int] = frozenset(range(361, 401))
SLOT_A_THIN_OXIDE_NNATIVE_MUX_CODES: frozenset[int] = frozenset(
    (*range(368, 374), *range(387, 394))
)


def slot_a_nnative_voltage_domain(mux_addr: int) -> VoltageDomain:
    """Return the oxide voltage domain for a Slot A ``array_nnative`` code (361..400).

    Codes 368..373 (W = 0.9 um) and 387..393 (W = 5.3 um) have ``Dualgate`` (55/0)
    removed (thin 3.3 V gate oxide) and are strictly in the ``"03v3"`` domain; the
    remaining 27 ``array_nnative`` codes retain ``Dualgate`` (``nfet_06v0_nvt``, ``"06v0"``).
    """
    if mux_addr not in SLOT_A_NNATIVE_MUX_CODES:
        raise ValueError(f"mux_addr {mux_addr} is outside Slot A array_nnative (361..400)")
    return "03v3" if mux_addr in SLOT_A_THIN_OXIDE_NNATIVE_MUX_CODES else "06v0"

AUX_CBCM_CTRL_ADDR: int = 0x10
AUX_OBS_SEL0_ADDR: int = 0x20
AUX_OBS_SEL1_ADDR: int = 0x21
AUX_SLOT_ID_ADDR: int = 0x23
AUX_RO_CTRL_ADDR: int = 0x30

MAX_VOLTAGE_03V3_V: float = 3.60
MAX_VOLTAGE_06V0_V: float = 5.50
MAX_VOLTAGE_HV_DEFAULT_V: float = 12.00
DVDD_CLAMP_MARGIN_V: float = 0.30

# Frozen measurement envelope (docs/silicon-vs-model-analysis.md section 2): every Kelvin pair
# stays within 0..3.3 V and no terminal goes negative.
PLAN_MIN_VOLTAGE_V: float = 0.0
PLAN_MAX_VOLTAGE_V: float = 3.30

# Symmetry qualification sweep (same section), polarity-normalized coordinates.
SYMMETRY_VDS_V: tuple[float, ...] = (-0.20, -0.10, -0.05, 0.0, 0.05, 0.10, 0.20)
SYMMETRY_GATE_V: tuple[float, ...] = (1.5, 3.0)
SYMMETRY_COMMON_MODE_V: float = 0.25
SYMMETRY_REL_TOLERANCE: float = 0.02


@dataclass(frozen=True)
class PlanFet:
    """Polarity and body hookup of a Slot A FET code covered by the measurement plan."""

    polarity: Literal["nmos", "pmos"]
    body: Literal["substrate", "nwell", "isolated"]


# (first code, last code, device): plan section 6 code table; 401..416 are the isolated FETs.
_SLOT_A_PLAN_FET_RANGES: tuple[tuple[int, int, PlanFet], ...] = (
    (1, 80, PlanFet("nmos", "substrate")),
    (81, 152, PlanFet("pmos", "nwell")),
    (249, 304, PlanFet("nmos", "substrate")),
    (305, 360, PlanFet("pmos", "nwell")),
    (361, 400, PlanFet("nmos", "substrate")),
    (401, 404, PlanFet("nmos", "isolated")),
    (405, 408, PlanFet("pmos", "isolated")),
    (409, 412, PlanFet("nmos", "isolated")),
    (413, 416, PlanFet("pmos", "isolated")),
)


def slot_a_plan_fet(mux_addr: int) -> PlanFet | None:
    """Return the plan FET at Slot A ``mux_addr``, or ``None`` if the code is not a FET."""
    for first, last, device in _SLOT_A_PLAN_FET_RANGES:
        if first <= mux_addr <= last:
            return device
    return None


def _kelvin_pair(channel: str) -> str:
    """``F3`` and ``S3`` are the force and sense leads of the same die terminal."""
    return channel[1:] if channel[:1] in ("F", "S") else channel


@dataclass(frozen=True)
class _TerminalPlan:
    """Resolved source / body / return drive for one 2D sweep."""

    return_channel: str | None
    source_bias: tuple[str, float] | None
    body_bias: tuple[str, float] | None
    source_v: float
    body_v: float | None


DOMAIN_MAX_VOLTAGE_V: Mapping[VoltageDomain, float] = {
    "03v3": MAX_VOLTAGE_03V3_V,
    "06v0": MAX_VOLTAGE_06V0_V,
    "hv": MAX_VOLTAGE_HV_DEFAULT_V,
}


class MuxReadbackError(SafetyError):
    """Raised when ``CS_N_SEL`` readback does not match the committed mux word."""


@dataclass(frozen=True)
class DutDescriptor:
    """Electrical envelope and guarded-bus terminal mapping for one muxed DUT."""

    name: str
    mux_addr: int
    voltage_domain: VoltageDomain = "03v3"
    force_channel: str = "F1"
    return_channel: str | None = None
    gate_channel: str | None = None
    sense_hi_channel: str | None = None
    sense_lo_channel: str | None = None
    source_channel: str | None = None
    body_channel: str | None = None
    four_wire_sense: bool = False
    guard_enabled: bool = True
    max_abs_voltage_override_v: float | None = None

    def __post_init__(self) -> None:
        if not (0 <= self.mux_addr <= 0x3FF):
            raise ValueError(f"mux_addr must be within 0..1023, got {self.mux_addr}")
        if self.voltage_domain not in DOMAIN_MAX_VOLTAGE_V:
            raise ValueError(
                f"voltage_domain must be one of {tuple(DOMAIN_MAX_VOLTAGE_V)}, got {self.voltage_domain!r}"
            )
        if self.max_abs_voltage_override_v is not None and self.max_abs_voltage_override_v <= 0.0:
            raise ValueError("max_abs_voltage_override_v must be positive when provided")

    @property
    def max_allowed_voltage_v(self) -> float:
        ceiling = DOMAIN_MAX_VOLTAGE_V[self.voltage_domain]
        if self.max_abs_voltage_override_v is None:
            return ceiling
        if self.voltage_domain in ("03v3", "06v0"):
            # Thin/thick CMOS oxide limits can only be tightened, never bypassed.
            return min(ceiling, float(self.max_abs_voltage_override_v))
        return float(self.max_abs_voltage_override_v)

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "mux_addr": self.mux_addr,
            "voltage_domain": self.voltage_domain,
            "max_allowed_voltage_v": self.max_allowed_voltage_v,
            "force_channel": self.force_channel,
            "return_channel": self.return_channel,
            "gate_channel": self.gate_channel,
            "sense_hi_channel": self.sense_hi_channel,
            "sense_lo_channel": self.sense_lo_channel,
            "source_channel": self.source_channel,
            "body_channel": self.body_channel,
            "four_wire_sense": self.four_wire_sense,
            "guard_enabled": self.guard_enabled,
        }


class SimulatedDutModel(ABC):
    """Pluggable deterministic DUT I-V curve for offline ``SimulatedCalCobBench`` testing."""

    @abstractmethod
    def measure_1d(
        self,
        v_force: float,
        *,
        four_wire_sense: bool = False,
        guard_ok: bool = True,
        point_index: int = 0,
    ) -> tuple[float, float]:
        """Return ``(sensed_v, current_a)`` for a 1D voltage point."""

    def measure_2d(
        self,
        v_step: float,
        v_sweep: float,
        *,
        four_wire_sense: bool = False,
        guard_ok: bool = True,
        point_index: int = 0,
    ) -> tuple[float, float, float, float]:
        """Return ``(step_sensed_v, step_current_a, sweep_sensed_v, sweep_current_a)``."""
        sensed_v, i_sweep = self.measure_1d(
            v_sweep,
            four_wire_sense=four_wire_sense,
            guard_ok=guard_ok,
            point_index=point_index,
        )
        return v_step, 0.0, sensed_v, i_sweep


@dataclass(frozen=True)
class OpenDutModel(SimulatedDutModel):
    """Deterministic ``code 510`` Open de-embedding model (fA leakage baseline + ripple)."""

    offset_leakage_a: float = 8.0e-15
    leakage_conductance_s: float = 4.0e-15
    ripple_amplitude_a: float = 2.5e-15
    gate_offset_leakage_a: float = 3.0e-15
    gate_conductance_s: float = 1.5e-15

    def leakage_at(self, voltage_v: float, point_index: int = 0) -> float:
        ripple = self.ripple_amplitude_a * math.sin(1.7 * point_index + 0.3)
        return self.offset_leakage_a + self.leakage_conductance_s * voltage_v + ripple

    def gate_leakage_at(self, voltage_v: float, point_index: int = 0) -> float:
        ripple = 0.5 * self.ripple_amplitude_a * math.cos(1.3 * point_index + 0.2)
        return self.gate_offset_leakage_a + self.gate_conductance_s * voltage_v + ripple

    def measure_1d(
        self,
        v_force: float,
        *,
        four_wire_sense: bool = False,
        guard_ok: bool = True,
        point_index: int = 0,
    ) -> tuple[float, float]:
        return v_force, self.leakage_at(v_force, point_index)

    def measure_2d(
        self,
        v_step: float,
        v_sweep: float,
        *,
        four_wire_sense: bool = False,
        guard_ok: bool = True,
        point_index: int = 0,
    ) -> tuple[float, float, float, float]:
        ig = self.gate_leakage_at(v_step, point_index)
        id_open = self.leakage_at(v_sweep, point_index)
        return v_step, ig, v_sweep, id_open


@dataclass(frozen=True)
class ShortDutModel(SimulatedDutModel):
    """Deterministic ``code 511`` Short de-embedding model (series mux + Kelvin link)."""

    r_mux_force_each_ohms: float = 22.0
    r_kelvin_bridge_ohms: float = 0.15

    @property
    def total_2wire_ohms(self) -> float:
        return 2.0 * self.r_mux_force_each_ohms + self.r_kelvin_bridge_ohms

    def measure_1d(
        self,
        v_force: float,
        *,
        four_wire_sense: bool = False,
        guard_ok: bool = True,
        point_index: int = 0,
    ) -> tuple[float, float]:
        r_tot = max(self.total_2wire_ohms, 1e-6)
        i_meas = v_force / r_tot
        v_sensed = i_meas * self.r_kelvin_bridge_ohms if four_wire_sense else v_force
        return v_sensed, i_meas


@dataclass(frozen=True)
class ResistorDutModel(SimulatedDutModel):
    """Precision resistor behind transmission-gate mux switches + pad open leakage."""

    resistance_ohms: float = 1000.0
    r_mux_force_each_ohms: float = 22.0
    r_kelvin_bridge_ohms: float = 0.15
    open_model: OpenDutModel = OpenDutModel()

    def measure_1d(
        self,
        v_force: float,
        *,
        four_wire_sense: bool = False,
        guard_ok: bool = True,
        point_index: int = 0,
    ) -> tuple[float, float]:
        r_intrinsic = max(self.resistance_ohms, 1e-6)
        r_sense_span = r_intrinsic + self.r_kelvin_bridge_ohms
        r_total = r_sense_span + 2.0 * self.r_mux_force_each_ohms
        i_branch = v_force / r_total
        i_total = i_branch + self.open_model.leakage_at(v_force, point_index)
        v_sensed = i_branch * r_sense_span if four_wire_sense else v_force
        return v_sensed, i_total


@dataclass(frozen=True)
class MosfetDutModel(SimulatedDutModel):
    """Compact ``03v3`` / ``06v0`` MOSFET model with subthreshold, triode, and saturation."""

    polarity: Literal["nmos", "pmos"] = "nmos"
    voltage_domain: VoltageDomain = "03v3"
    vth_v: float = 0.72
    beta_a_per_v2: float = 1.2e-3
    subthreshold_slope_v_per_dec: float = 0.085
    i_sub_at_vth_a: float = 1.0e-7
    lambda_per_v: float = 0.04
    r_mux_force_each_ohms: float = 22.0
    r_kelvin_bridge_ohms: float = 0.15
    gate_tunnel_a_per_v: float = 1.0e-15
    open_model: OpenDutModel = OpenDutModel()
    body_gamma_sqrt_v: float = 0.45
    surface_potential_v: float = 0.8
    # Fault injection: current scale for V_DS < 0 (1.0 is a physically symmetric device).
    reverse_scale: float = 1.0

    @property
    def r_series_2wire_ohms(self) -> float:
        return 2.0 * self.r_mux_force_each_ohms + self.r_kelvin_bridge_ohms

    def _channel_current(self, vgs_eff: float, vds_eff: float) -> float:
        if vds_eff <= 0.0:
            return 0.0
        n_vt = self.subthreshold_slope_v_per_dec / math.log(10.0)
        # Subthreshold component (1 - exp(-Vds / Vt)) roll-off near Vds = 0
        vds_factor = 1.0 - math.exp(-vds_eff / max(n_vt, 1e-3))
        x = (vgs_eff - self.vth_v) / max(n_vt, 1e-3)
        if x < 0.0:
            i_sub = self.i_sub_at_vth_a * math.exp(x) * vds_factor
            return i_sub * (1.0 + self.lambda_per_v * vds_eff)

        # Smooth overdrive blending subthreshold knee into quadratic triode/saturation
        v_ov = n_vt * math.log1p(math.exp(min(x, 60.0)))
        if vds_eff < v_ov:
            i_strong = self.beta_a_per_v2 * (v_ov * vds_eff - 0.5 * vds_eff * vds_eff)
        else:
            i_strong = 0.5 * self.beta_a_per_v2 * v_ov * v_ov
        return (self.i_sub_at_vth_a * vds_factor + i_strong) * (
            1.0 + self.lambda_per_v * vds_eff
        )

    def measure_1d(
        self,
        v_force: float,
        *,
        four_wire_sense: bool = False,
        guard_ok: bool = True,
        point_index: int = 0,
    ) -> tuple[float, float]:
        # Diode-connected V_G = V_D 1D check
        _, _, vd_sensed, id_tot = self.measure_2d(
            v_force,
            v_force,
            four_wire_sense=four_wire_sense,
            guard_ok=guard_ok,
            point_index=point_index,
        )
        return vd_sensed, id_tot

    def measure_2d(
        self,
        v_step: float,
        v_sweep: float,
        *,
        four_wire_sense: bool = False,
        guard_ok: bool = True,
        point_index: int = 0,
    ) -> tuple[float, float, float, float]:
        return self.measure_terminals(
            v_step,
            v_sweep,
            four_wire_sense=four_wire_sense,
            guard_ok=guard_ok,
            point_index=point_index,
        )

    def measure_terminals(
        self,
        v_gate: float,
        v_drain: float,
        v_source: float = 0.0,
        v_body: float = 0.0,
        *,
        four_wire_sense: bool = False,
        guard_ok: bool = True,
        point_index: int = 0,
    ) -> tuple[float, float, float, float]:
        """As :meth:`measure_2d`, with all four terminal voltages referenced to ground.

        The channel is symmetric: whichever diffusion is at the lower polarity-normalized
        potential acts as the source, so ``V_DS < 0`` conducts in reverse.
        """
        sign = -1.0 if self.polarity == "pmos" else 1.0
        drain, source = sign * v_drain, sign * v_source
        low = min(drain, source)
        direction = 1.0 if drain >= source else -self.reverse_scale
        vds_ext = abs(drain - source)

        phi = self.surface_potential_v
        vsb = low - sign * v_body
        vth_shift = self.body_gamma_sqrt_v * (math.sqrt(max(phi + vsb, 0.0)) - math.sqrt(phi))
        vgs = sign * v_gate - low - vth_shift
        r_ser = self.r_series_2wire_ohms

        # Fixed-point damped iteration for series mux IR drop Vds_int = Vds_ext - Id * R_ser
        vds_int = vds_ext
        for _ in range(6):
            i_est = self._channel_current(vgs, max(vds_int, 0.0))
            vds_next = max(vds_ext - i_est * r_ser, 0.0)
            vds_int = 0.5 * vds_int + 0.5 * vds_next
        i_ch = sign * direction * self._channel_current(vgs, max(vds_int, 0.0))

        id_total = i_ch + self.open_model.leakage_at(v_drain, point_index)
        v_gs = v_gate - v_source
        ig_total = (
            self.gate_tunnel_a_per_v * v_gs
            + self.open_model.gate_leakage_at(v_gate, point_index)
        )
        vd_sensed = (
            v_drain - i_ch * (2.0 * self.r_mux_force_each_ohms)
            if four_wire_sense
            else v_drain
        )
        return v_gate, ig_total, vd_sensed, id_total


def default_silicon_dut_models() -> dict[int, SimulatedDutModel]:
    """Standard offline DUT table including ``510`` Open, ``511`` Short, resistor, and FETs."""
    open_m = OpenDutModel()
    models: dict[int, SimulatedDutModel] = {
        1: ResistorDutModel(resistance_ohms=1000.0, open_model=open_m),
        2: MosfetDutModel(polarity="nmos", voltage_domain="03v3", vth_v=0.72, open_model=open_m),
        3: MosfetDutModel(
            polarity="nmos",
            voltage_domain="06v0",
            vth_v=0.90,
            beta_a_per_v2=8.0e-4,
            open_model=open_m,
        ),
        MUX_CODE_OPEN: open_m,
        81: MosfetDutModel(polarity="pmos", voltage_domain="03v3", vth_v=0.75, open_model=open_m),
        305: MosfetDutModel(
            polarity="pmos",
            voltage_domain="06v0",
            vth_v=0.90,
            beta_a_per_v2=4.0e-4,
            open_model=open_m,
        ),
        MUX_CODE_SHORT: ShortDutModel(),
    }
    for code in sorted(SLOT_A_NNATIVE_MUX_CODES):
        domain = slot_a_nnative_voltage_domain(code)
        models[code] = MosfetDutModel(
            polarity="nmos",
            voltage_domain=domain,
            vth_v=0.05 if domain == "03v3" else 0.12,
            beta_a_per_v2=9.5e-4 if domain == "03v3" else 6.0e-4,
            open_model=open_m,
        )
    return models


def compute_f95_floor(currents_a: Sequence[float]) -> float:
    """Compute the 95th-percentile magnitude floor :math:`F_{95}` from Open (``code 510``) data."""
    if not currents_a:
        raise ValueError("currents_a must contain at least one sample to compute F95")
    mags = sorted(abs(float(i)) for i in currents_a)
    if len(mags) == 1:
        return mags[0]
    pos = 0.95 * (len(mags) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    frac = pos - lo
    return mags[lo] * (1.0 - frac) + mags[hi] * frac


@dataclass(frozen=True)
class OpenCalibration:
    """Captured ``code 510`` Open baseline leakage curve and :math:`F_{95}` floor."""

    mux_addr: int
    voltages_v: tuple[float, ...]
    currents_a: tuple[float, ...]
    f95_a: float
    gate_voltages_v: tuple[float, ...] = ()
    gate_currents_a: tuple[float, ...] = ()

    def estimate_open_current(self, voltage_v: float, index: int | None = None) -> float:
        """Estimate open fixture leakage at ``voltage_v`` (exact index/point match or linear interp)."""
        if (
            index is not None
            and 0 <= index < len(self.voltages_v)
            and abs(self.voltages_v[index] - voltage_v) <= 1e-9
        ):
            return self.currents_a[index]
        for v_cal, i_cal in zip(self.voltages_v, self.currents_a):
            if abs(v_cal - voltage_v) <= 1e-9:
                return i_cal
        if len(self.voltages_v) == 1:
            return self.currents_a[0]
        pairs = sorted(zip(self.voltages_v, self.currents_a), key=lambda p: p[0])
        if voltage_v <= pairs[0][0]:
            return pairs[0][1]
        if voltage_v >= pairs[-1][0]:
            return pairs[-1][1]
        for (v0, i0), (v1, i1) in zip(pairs, pairs[1:]):
            if v0 <= voltage_v <= v1:
                span = v1 - v0
                if abs(span) <= 1e-15:
                    return 0.5 * (i0 + i1)
                t = (voltage_v - v0) / span
                return i0 + t * (i1 - i0)
        return pairs[-1][1]

    def estimate_gate_open_current(self, gate_voltage_v: float, index: int | None = None) -> float:
        if not self.gate_currents_a:
            return 0.0
        if (
            index is not None
            and 0 <= index < len(self.gate_voltages_v)
            and abs(self.gate_voltages_v[index] - gate_voltage_v) <= 1e-9
        ):
            return self.gate_currents_a[index]
        for v_cal, i_cal in zip(self.gate_voltages_v, self.gate_currents_a):
            if abs(v_cal - gate_voltage_v) <= 1e-9:
                return i_cal
        return sum(self.gate_currents_a) / len(self.gate_currents_a)


@dataclass(frozen=True)
class ShortCalibration:
    """Captured ``code 511`` Short series mux path resistance (2-wire and 4-wire)."""

    mux_addr: int
    r_short_2wire_ohms: float
    r_short_4wire_ohms: float
    samples: tuple[GuardedSmuSample, ...]

    def series_resistance_ohms(self, *, four_wire_sense: bool) -> float:
        return self.r_short_4wire_ohms if four_wire_sense else self.r_short_2wire_ohms


@dataclass(frozen=True)
class SweepPoint1D:
    """One de-embedded 1D voltage-list sweep point with :math:`F_{95}` resolution tag."""

    index: int
    forced_v: float
    sensed_v: float
    v_corr_v: float
    i_raw_a: float
    i_open_a: float
    i_corr_a: float
    r_corr_ohms: float | None
    f95_a: float
    resolved: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "forced_v": self.forced_v,
            "sensed_v": self.sensed_v,
            "v_corr_v": self.v_corr_v,
            "i_raw_a": self.i_raw_a,
            "i_open_a": self.i_open_a,
            "i_corr_a": self.i_corr_a,
            "r_corr_ohms": self.r_corr_ohms,
            "f95_a": self.f95_a,
            "resolved": self.resolved,
        }


@dataclass(frozen=True)
class SweepPoint2D:
    """One de-embedded 2D ``(V_G x V_D)`` MOSFET sweep point with :math:`F_{95}` tag."""

    index: int
    step_forced_v: float
    step_sensed_v: float
    step_i_raw_a: float
    step_i_corr_a: float
    sweep_forced_v: float
    sweep_sensed_v: float
    v_ds_corr_v: float
    i_raw_a: float
    i_open_a: float
    i_corr_a: float
    f95_a: float
    resolved: bool
    source_forced_v: float = 0.0
    body_forced_v: float | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "source_forced_v": self.source_forced_v,
            "body_forced_v": self.body_forced_v,
            "step_forced_v": self.step_forced_v,
            "step_sensed_v": self.step_sensed_v,
            "step_i_raw_a": self.step_i_raw_a,
            "step_i_corr_a": self.step_i_corr_a,
            "sweep_forced_v": self.sweep_forced_v,
            "sweep_sensed_v": self.sweep_sensed_v,
            "v_ds_corr_v": self.v_ds_corr_v,
            "i_raw_a": self.i_raw_a,
            "i_open_a": self.i_open_a,
            "i_corr_a": self.i_corr_a,
            "f95_a": self.f95_a,
            "resolved": self.resolved,
        }


_CsvColumn = tuple[str, str | None]

_CSV_FIXED_6 = ".6f"
_CSV_SCI_9 = ".9e"

_CSV_PROVENANCE_COLUMNS: tuple[_CsvColumn, ...] = (
    ("slot", None),
    ("slot_id_hex", None),
    ("dut_name", None),
    ("mux_addr", None),
    ("voltage_domain", None),
)
_CSV_INDEX_COLUMN: _CsvColumn = ("index", None)
_CSV_DUT_CURRENT_COLUMNS: tuple[_CsvColumn, ...] = (
    ("i_raw_a", _CSV_SCI_9),
    ("i_open_a", _CSV_SCI_9),
    ("i_corr_a", _CSV_SCI_9),
)
_CSV_RESOLUTION_COLUMNS: tuple[_CsvColumn, ...] = (
    ("f95_a", _CSV_SCI_9),
    ("resolved", None),
)
_CSV_COLUMNS_1D: tuple[_CsvColumn, ...] = (
    *_CSV_PROVENANCE_COLUMNS,
    _CSV_INDEX_COLUMN,
    ("forced_v", _CSV_FIXED_6),
    ("sensed_v", _CSV_FIXED_6),
    ("v_corr_v", _CSV_FIXED_6),
    *_CSV_DUT_CURRENT_COLUMNS,
    ("r_corr_ohms", _CSV_FIXED_6),
    *_CSV_RESOLUTION_COLUMNS,
)
_CSV_COLUMNS_2D: tuple[_CsvColumn, ...] = (
    *_CSV_PROVENANCE_COLUMNS,
    _CSV_INDEX_COLUMN,
    ("step_forced_v", _CSV_FIXED_6),
    ("step_sensed_v", _CSV_FIXED_6),
    ("step_i_raw_a", _CSV_SCI_9),
    ("step_i_corr_a", _CSV_SCI_9),
    ("sweep_forced_v", _CSV_FIXED_6),
    ("sweep_sensed_v", _CSV_FIXED_6),
    ("v_ds_corr_v", _CSV_FIXED_6),
    ("source_forced_v", _CSV_FIXED_6),
    ("body_forced_v", _CSV_FIXED_6),
    *_CSV_DUT_CURRENT_COLUMNS,
    *_CSV_RESOLUTION_COLUMNS,
)


def _csv_cell(value: object, fmt: str | None) -> object:
    """Render one CSV cell: blank for ``None``, lowercase booleans, ``format(value, fmt)``, else raw."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if fmt is None:
        return value
    return format(value, fmt)


@dataclass(frozen=True)
class DutSweepResult:
    """Complete dataset + provenance metadata from one guarded 1D or 2D DUT sweep."""

    dut: DutDescriptor
    mode: Literal["1d", "2d"]
    slot: SlotTag
    slot_id_raw: int
    smu_dialect: str
    dvdd_v: float
    quiet_digital: bool
    clock_stopped_during_sweep: bool
    ro_disabled_during_sweep: bool
    f95_a: float
    r_short_ohms: float
    deembedded_open: bool
    deembedded_short: bool
    points_1d: tuple[SweepPoint1D, ...] = ()
    points_2d: tuple[SweepPoint2D, ...] = ()
    audit_events: tuple[str, ...] = ()

    @property
    def slot_id_hex(self) -> str:
        return f"0x{self.slot_id_raw & 0xFF:02X}"

    def to_dict(self) -> dict[str, object]:
        pts = (
            [p.to_dict() for p in self.points_1d]
            if self.mode == "1d"
            else [p.to_dict() for p in self.points_2d]
        )
        return {
            "slot": self.slot,
            "slot_id_hex": self.slot_id_hex,
            "slot_id_raw": self.slot_id_raw,
            "mode": self.mode,
            "smu_dialect": self.smu_dialect,
            "dvdd_v": round(self.dvdd_v, 4),
            "quiet_digital": self.quiet_digital,
            "clock_stopped_during_sweep": self.clock_stopped_during_sweep,
            "ro_disabled_during_sweep": self.ro_disabled_during_sweep,
            "f95_a": self.f95_a,
            "r_short_ohms": self.r_short_ohms,
            "deembedded_open": self.deembedded_open,
            "deembedded_short": self.deembedded_short,
            "dut": self.dut.to_dict(),
            "point_count": len(pts),
            "points": pts,
            "audit_events": list(self.audit_events),
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    def to_csv(self) -> str:
        columns, points = (
            (_CSV_COLUMNS_1D, self.points_1d) if self.mode == "1d" else (_CSV_COLUMNS_2D, self.points_2d)
        )
        provenance = {
            "slot": self.slot,
            "slot_id_hex": self.slot_id_hex,
            "dut_name": self.dut.name,
            "mux_addr": self.dut.mux_addr,
            "voltage_domain": self.dut.voltage_domain,
        }
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=[name for name, _ in columns], lineterminator="\n")
        writer.writeheader()
        for p in points:
            values = {**p.to_dict(), **provenance}
            writer.writerow({name: _csv_cell(values[name], fmt) for name, fmt in columns})
        return buf.getvalue()


@dataclass(frozen=True)
class SymmetryCheck:
    """One plan pass-criterion term: a ``+/-v`` pair, or the ``V_DS = 0`` point (``vds_v == 0``).

    ``gate_v`` and ``vds_v`` are polarity-normalized. ``residual_a`` is ``|I(+v) + I(-v)|``
    (``|I(0)|`` at zero) and passes when it does not exceed ``limit_a``.
    """

    gate_v: float
    vds_v: float
    residual_a: float
    limit_a: float
    in_compliance: bool

    @property
    def passed(self) -> bool:
        return not self.in_compliance and self.residual_a <= self.limit_a


@dataclass(frozen=True)
class SymmetrySweepResult:
    """Verdict plus the per-``V_DS`` datasets of one symmetry qualification sweep."""

    dut: DutDescriptor
    checks: tuple[SymmetryCheck, ...]
    sweeps: tuple[DutSweepResult, ...]

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(c.passed for c in self.checks)


def classify_slot_id(raw_slot_id: int) -> SlotTag:
    """Map ``CS_N_AUX`` ``0x23`` (``SLOT_ID``) byte to ``slot_a``, ``slot_b``, or ``cal_cob``."""
    val = raw_slot_id & 0xFF
    if val in (0x00, 0xC2):
        return "cal_cob"
    if (val & 0xF0) in (0xA0, 0x90):
        return "slot_a"
    if (val & 0xF0) == 0xB0:
        return "slot_b"
    return "unknown"


def identify_die_slot(board: Board, *, slot_id_addr: int = AUX_SLOT_ID_ADDR) -> tuple[SlotTag, int]:
    """Read ``CS_N_AUX`` ``0x23`` (``SLOT_ID``) and return ``(slot_tag, raw_byte)``."""
    prev_clk = board.clock()
    if not prev_clk.on:
        board.set_clock(True)
    try:
        raw = board.aux.read_register(slot_id_addr) & 0xFF
    finally:
        if not prev_clk.on:
            board.set_clock(False)
    return classify_slot_id(raw), raw


class GuardedDutSweepRunner:
    """Zero-hot-switching, quiet-substrate, oxide-safe DUT list-sweep orchestrator."""

    def __init__(
        self,
        board: Board,
        bench: BenchInstrumentSuite,
        *,
        quiet_digital: bool = True,
        park_mux_after_sweep: bool = True,
        verify_mux_readback: bool = True,
        aux_ro_ctrl_addr: int | None = AUX_RO_CTRL_ADDR,
        aux_cbcm_ctrl_addr: int | None = AUX_CBCM_CTRL_ADDR,
    ) -> None:
        self.board = board
        self.bench = bench
        self.quiet_digital = quiet_digital
        self.park_mux_after_sweep = park_mux_after_sweep
        self.verify_mux_readback = verify_mux_readback
        self.aux_ro_ctrl_addr = aux_ro_ctrl_addr
        self.aux_cbcm_ctrl_addr = aux_cbcm_ctrl_addr

    @property
    def smu_dialect(self) -> str:
        if isinstance(self.bench, ScpiTspBenchAdapter):
            return self.bench.smu_dialect
        if isinstance(self.bench, SimulatedCalCobBench):
            return "simulated"
        return "custom"

    def detect_slot(self) -> tuple[SlotTag, int]:
        """Read the slot ID with the switched rail present before starting the clock."""
        if isinstance(self.bench, ScpiTspBenchAdapter):
            if self.board.monitors()["VDIE_MON"] < DVDD_MIN_POWERED_V * 1000:
                raise BackPoweringError("switched die supply is too low to clock the slot ID")
        return identify_die_slot(self.board)

    def validate_voltage_envelope(
        self,
        dut: DutDescriptor,
        voltages_v: Sequence[float],
        *,
        slot: SlotTag | None = None,
        terminals: Mapping[str, Sequence[float]] | None = None,
    ) -> float:
        """Enforce ``DVDD >= 2.7 V``, oxide limits, the plan envelope, and the ``DVDD`` clamp.

        ``terminals`` maps a terminal name to the voltages requested on it, so a refusal can
        name the terminal; without it ``voltages_v`` is the force terminal. Every code on Slot A
        is held within ``0..3.3 V``. An unidentified die is treated as Slot A.
        """
        if not voltages_v:
            raise ValueError("voltage list must contain at least one voltage")
        if terminals is None:
            terminals = {f"force ({dut.force_channel})": voltages_v}

        if isinstance(self.bench, ScpiTspBenchAdapter):
            dvdd_v = self.board.monitors()["VDIE_MON"] * 1e-3
        else:
            dvdd_v, _ = self.bench.read_supply_rail("DVDD")
        if not self.board.power_on() or dvdd_v < DVDD_MIN_POWERED_V:
            raise BackPoweringError(
                f"Refusing DUT sweep on {dut.name!r} (mux {dut.mux_addr}): "
                f"board power_on={self.board.power_on()}, DVDD={dvdd_v:.3f} V "
                f"(< {DVDD_MIN_POWERED_V:.1f} V); would back-power DVDD through pad clamps"
            )

        # The envelope belongs to the pad ring and mux switch, not to the device under the mux,
        # so it covers every code: there is no code list to fall out of date.
        if slot is None:
            slot = self.detect_slot()[0]
        if slot in ("slot_a", "unknown"):
            for terminal, values in terminals.items():
                for v in values:
                    # Written as a negated range test so that NaN is refused too.
                    if not PLAN_MIN_VOLTAGE_V - 1e-12 <= float(v) <= PLAN_MAX_VOLTAGE_V + 1e-12:
                        raise OxideOverstressError(
                            f"Refusing DUT sweep on {dut.name!r} (mux {dut.mux_addr}, slot={slot!r}): "
                            f"terminal {terminal} requested {float(v):.3f} V, outside the "
                            f"{PLAN_MIN_VOLTAGE_V:.1f}..{PLAN_MAX_VOLTAGE_V:.1f} V measurement envelope"
                        )

        effective_domain: VoltageDomain = dut.voltage_domain
        if dut.mux_addr in SLOT_A_THIN_OXIDE_NNATIVE_MUX_CODES:
            if slot == "slot_a":
                effective_domain = "03v3"
                if dut.voltage_domain != "03v3":
                    raise OxideOverstressError(
                        f"Refusing DUT sweep on {dut.name!r} (mux {dut.mux_addr}, slot='slot_a'): "
                        f"thin-oxide native NMOS codes (368..373, 387..393) are in the '03v3' "
                        f"(<= {MAX_VOLTAGE_03V3_V:.2f} V) domain, got domain={dut.voltage_domain!r}"
                    )

        max_allowed = min(dut.max_allowed_voltage_v, DOMAIN_MAX_VOLTAGE_V[effective_domain])
        worst_v = max((v for vs in terminals.values() for v in vs), key=lambda x: abs(float(x)))
        if abs(float(worst_v)) > max_allowed + 1e-12:
            raise OxideOverstressError(
                f"Refusing DUT sweep on {dut.name!r} (mux {dut.mux_addr}, domain={effective_domain!r}): "
                f"terminal {next(t for t, vs in terminals.items() if worst_v in vs)} "
                f"requested {float(worst_v):.3f} V exceeds |V| <= {max_allowed:.2f} V oxide rating"
            )

        if effective_domain == "03v3":
            clamp_ceiling = dvdd_v + DVDD_CLAMP_MARGIN_V
            max_pos_v = max(float(v) for vs in terminals.values() for v in vs)
            if max_pos_v > clamp_ceiling + 1e-12:
                raise BackPoweringError(
                    f"Refusing DUT sweep on {dut.name!r} (domain='03v3'): "
                    f"requested {max_pos_v:.3f} V exceeds DVDD + 0.30 V ({clamp_ceiling:.3f} V) "
                    f"at DVDD={dvdd_v:.3f} V"
                )
        return dvdd_v

    def validate_2d_request(
        self,
        dut: DutDescriptor,
        *,
        step_voltages_v: Sequence[float],
        sweep_voltages_v: Sequence[float],
        source_v: float | None = None,
        body_v: float | None = None,
    ) -> tuple[float, _TerminalPlan]:
        """Check every terminal of a 2D sweep without enabling any output.

        Returns ``(dvdd_v, terminal_plan)``; raises if a terminal is out of envelope or the
        request needs a terminal that has no channel to drive it.
        """
        if dut.gate_channel is None:
            raise ValueError(f"2D MOSFET sweep on {dut.name!r} requires dut.gate_channel")
        if not step_voltages_v or not sweep_voltages_v:
            raise ValueError("step_voltages_v and sweep_voltages_v must both be non-empty")

        def refuse(why: str) -> ValueError:
            return ValueError(f"Refusing 2D sweep on {dut.name!r} (mux {dut.mux_addr}): {why}")

        slot: SlotTag | None = None
        device: PlanFet | None = None
        if slot_a_plan_fet(dut.mux_addr) is not None:
            slot = self.detect_slot()[0]
            if slot in ("slot_a", "unknown"):
                device = slot_a_plan_fet(dut.mux_addr)

        source_channel = dut.source_channel
        return_channel = dut.return_channel
        if source_channel is None and source_v is not None:
            source_channel = return_channel
        if source_channel is not None and source_channel == return_channel:
            return_channel = None
        if source_channel is None and source_v not in (None, 0.0):
            raise refuse("terminal source needs dut.source_channel to be driven")

        body_channel = dut.body_channel
        if device is not None and device.body == "substrate":
            if body_channel is not None or body_v not in (None, 0.0):
                raise refuse("terminal body is the p-substrate at VSS and cannot be driven")
            body_v = None
        if body_channel is None and body_v is not None:
            raise refuse("terminal body needs dut.body_channel to be driven")
        if body_channel is not None and body_v is None:
            raise refuse(f"terminal body ({body_channel}) has a channel but no body_v")
        if device is not None and device.body != "substrate" and body_channel is None:
            raise refuse("terminal body has its own pin and needs dut.body_channel and body_v")
        if device is not None and device.polarity == "pmos" and (source_channel is None or source_v is None):
            raise refuse("terminal source of a p-channel device needs dut.source_channel and source_v")

        if device is not None:
            if (dut.force_channel, dut.gate_channel) != ("F1", "F2"):
                raise refuse("Slot A drain must use F1 and gate must use F2")
            if source_channel not in (None, "F3") or return_channel not in (None, "F3"):
                raise refuse("Slot A source return must use F3")
            if body_channel not in (None, "F4"):
                raise refuse("Slot A body must use F4")
            if source_channel is None:
                return_channel = "F3"

        channels = [dut.force_channel, dut.gate_channel, source_channel, body_channel, return_channel]
        pairs = [_kelvin_pair(c) for c in channels if c is not None]
        if len(set(pairs)) != len(pairs):
            raise refuse(f"terminals cannot be driven independently from channels {channels}")

        terminals: dict[str, Sequence[float]] = {
            f"drain ({dut.force_channel})": sweep_voltages_v,
            f"gate ({dut.gate_channel})": step_voltages_v,
        }
        source_bias = body_bias = None
        if source_channel is not None:
            source_bias = (source_channel, float(source_v or 0.0))
            terminals[f"source ({source_channel})"] = (source_bias[1],)
        if body_channel is not None:
            body_bias = (body_channel, float(body_v))
            terminals[f"body ({body_channel})"] = (body_bias[1],)

        dvdd_v = self.validate_voltage_envelope(
            dut, [v for vs in terminals.values() for v in vs], slot=slot, terminals=terminals
        )
        recorded_body_v = None if body_v is None else float(body_v)
        if device is not None and device.body == "substrate":
            recorded_body_v = 0.0
        return dvdd_v, _TerminalPlan(
            return_channel, source_bias, body_bias, float(source_v or 0.0), recorded_body_v
        )

    def _park_and_verify_guarded_smus(self, audit: list[str], phase: str) -> None:
        self.bench.park_guarded_smus()
        self.bench.verify_guarded_smus_parked()
        audit.append(f"{phase}: all guarded SMUs parked (0.000 V, OUTPUT_OFF) and verified")

    def _commit_and_verify_mux(
        self, addr: int, *, meas_en: bool, audit: list[str], slot: SlotTag
    ) -> None:
        self._park_and_verify_guarded_smus(audit, f"pre_mux_commit(addr={addr},meas_en={int(meas_en)})")
        self.board.select_register.commit(
            addr=addr, meas_en=meas_en, ro_en=False, ro_read=False
        )
        expected = Selection(addr=addr, meas_en=meas_en, ro_en=False, ro_read=False)
        if self.verify_mux_readback or slot == "cal_cob":
            committed = self.board.select_register.selection()
            if committed != expected:
                raise MuxReadbackError(
                    f"CS_N_SEL readback mismatch: wrote {expected}, read back {committed}"
                )
        if meas_en and not self.board.wait_ready():
            raise MuxNotReadyError(
                f"Die READY remained 0 after latching CS_N_SEL addr={addr} (meas_en=1)"
            )
        audit.append(
            f"mux_latched: CS_N_SEL addr={addr} meas_en={int(meas_en)} verified, READY=1"
        )

    def _run_guarded_protocol(
        self,
        *,
        mux_addr: int,
        use_quiet: bool,
        sweep_call,
        audit: list[str],
    ):
        """Execute break-before-make mux latch + quiet-substrate digital freeze + try/finally SMU park."""
        # Park SMUs BEFORE any SPI / clock actions
        self._park_and_verify_guarded_smus(audit, "entry_break_before_make")
        self.board.enter_dark_mode()

        initial_clk = self.board.clock()
        if not initial_clk.on:
            # Synchronous SPI registers (sel_reg, spi_reg_bridge) require CLK edges during latch
            self.board.set_clock(True)
            audit.append("temp_clock_on_for_spi_latch")

        slot, slot_raw = self.detect_slot()
        saved_aux_regs: list[tuple[int, int]] = []
        ro_was_disabled = False
        clk_was_stopped = False

        try:
            self._commit_and_verify_mux(mux_addr, meas_en=True, audit=audit, slot=slot)

            if use_quiet:
                for reg_addr, label in (
                    (self.aux_ro_ctrl_addr, "RO_CTRL"),
                    (self.aux_cbcm_ctrl_addr, "CBCM_CTRL"),
                ):
                    if reg_addr is not None:
                        prev_val = self.board.aux.read_register(reg_addr) & 0xFF
                        if prev_val != 0:
                            self.board.aux.write_register(reg_addr, 0x00)
                            saved_aux_regs.append((reg_addr, prev_val))
                            ro_was_disabled = True
                            audit.append(
                                f"quiet_digital: disabled CS_N_AUX {label} (0x{reg_addr:02X}: 0x{prev_val:02X}->0x00)"
                            )
                self.board.set_clock(False)
                clk_was_stopped = not self.board.clock().on
                audit.append("quiet_digital: CLK stopped (0 Hz DC) during SMU sweep")

            result_samples = sweep_call()
            return result_samples, slot, slot_raw, clk_was_stopped, ro_was_disabled
        finally:
            # 1. ALWAYS return all guarded SMUs to 0.000 V / OUTPUT_OFF first!
            park_exc: BaseException | None = None
            try:
                self._park_and_verify_guarded_smus(audit, "finally_smu_park")
            except BaseException as exc:  # noqa: BLE001
                park_exc = exc

            # 2. Restore CLK so SPI bus is synchronous again, restore AUX oscillators, and park mux
            try:
                need_clk_for_cleanup = bool(saved_aux_regs) or self.park_mux_after_sweep
                if initial_clk.on or need_clk_for_cleanup:
                    self.board.set_clock(True)
                for reg_addr, prev_val in saved_aux_regs:
                    self.board.aux.write_register(reg_addr, prev_val)
                    audit.append(
                        f"quiet_digital_restore: CS_N_AUX 0x{reg_addr:02X} restored to 0x{prev_val:02X}"
                    )
                if self.park_mux_after_sweep and park_exc is None:
                    self.bench.verify_guarded_smus_parked()
                    self.board.select_register.commit(
                        addr=0, meas_en=False, ro_en=False, ro_read=False
                    )
                    audit.append("post_sweep_mux_park: CS_N_SEL parked at address 0 with MEAS_EN clear")
                if not initial_clk.on:
                    self.board.set_clock(False)
                else:
                    audit.append(f"clock_restored: CLK ON ({initial_clk.khz} kHz)")
            finally:
                if park_exc is not None:
                    raise park_exc

    def capture_open_calibration(
        self,
        voltages_v: Sequence[float],
        *,
        channel: str = "F1",
        gate_channel: str | None = None,
        step_voltages_v: Sequence[float] | None = None,
        current_limit_a: float = 1.0e-4,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
        quiet_digital: bool | None = None,
        voltage_domain: VoltageDomain = "06v0",
    ) -> OpenCalibration:
        """Capture ``code 510`` Open leakage baseline and :math:`F_{95}` 95th-percentile floor."""
        open_dut = DutDescriptor(
            name="cal_open_510",
            mux_addr=MUX_CODE_OPEN,
            voltage_domain=voltage_domain,
            force_channel=channel,
            gate_channel=gate_channel,
            return_channel=return_channel,
            four_wire_sense=four_wire_sense,
            guard_enabled=guard_enabled,
        )
        all_v = list(voltages_v) + (list(step_voltages_v) if step_voltages_v else [])
        self.validate_voltage_envelope(open_dut, all_v)
        use_quiet = self.quiet_digital if quiet_digital is None else quiet_digital
        audit: list[str] = []

        if gate_channel is not None and step_voltages_v:
            samples_2d, *_ = self._run_guarded_protocol(
                mux_addr=MUX_CODE_OPEN,
                use_quiet=use_quiet,
                audit=audit,
                sweep_call=lambda: self.bench.list_sweep_2d_guarded_smu(
                    gate_channel,
                    step_voltages_v,
                    channel,
                    voltages_v,
                    step_current_limit_a=current_limit_a,
                    sweep_current_limit_a=current_limit_a,
                    nplc=nplc,
                    settling_delay_s=settling_delay_s,
                    guard_enabled=guard_enabled,
                    four_wire_sense=four_wire_sense,
                    return_channel=return_channel,
                ),
            )
            drain_currents = tuple(s.sweep_current_a for s in samples_2d)
            drain_voltages = tuple(s.sweep_forced_v for s in samples_2d)
            gate_voltages = tuple(s.step_forced_v for s in samples_2d)
            gate_currents = tuple(s.step_current_a for s in samples_2d)
            return OpenCalibration(
                mux_addr=MUX_CODE_OPEN,
                voltages_v=drain_voltages,
                currents_a=drain_currents,
                f95_a=compute_f95_floor(drain_currents),
                gate_voltages_v=gate_voltages,
                gate_currents_a=gate_currents,
            )

        samples_1d, *_ = self._run_guarded_protocol(
            mux_addr=MUX_CODE_OPEN,
            use_quiet=use_quiet,
            audit=audit,
            sweep_call=lambda: self.bench.list_sweep_guarded_smu(
                channel,
                voltages_v,
                current_limit_a=current_limit_a,
                nplc=nplc,
                settling_delay_s=settling_delay_s,
                guard_enabled=guard_enabled,
                four_wire_sense=four_wire_sense,
                return_channel=return_channel,
            ),
        )
        currents = tuple(s.current_a for s in samples_1d)
        return OpenCalibration(
            mux_addr=MUX_CODE_OPEN,
            voltages_v=tuple(s.forced_v for s in samples_1d),
            currents_a=currents,
            f95_a=compute_f95_floor(currents),
        )

    def capture_short_calibration(
        self,
        voltages_v: Sequence[float] | None = None,
        *,
        channel: str = "F1",
        current_limit_a: float = 5.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        guard_enabled: bool = True,
        four_wire_sense: bool = False,
        return_channel: str | None = None,
        sense_hi_channel: str | None = None,
        sense_lo_channel: str | None = None,
        quiet_digital: bool | None = None,
    ) -> ShortCalibration:
        """Capture ``code 511`` Short series mux + interconnect resistance.

        With ``voltages_v=None`` the probe points are positive-only on Slot A (the plan forbids
        a negative terminal) and use current reversal (``+/-``) on other dies.
        """
        slot, _ = self.detect_slot()
        if voltages_v is None:
            if slot in ("slot_a", "unknown"):
                voltages_v = (0.01, 0.02, 0.03, 0.04)
            else:
                voltages_v = (-0.04, -0.02, 0.02, 0.04)
        short_dut = DutDescriptor(
            name="cal_short_511",
            mux_addr=MUX_CODE_SHORT,
            voltage_domain="03v3",
            force_channel=channel,
            return_channel=return_channel,
            sense_hi_channel=sense_hi_channel,
            sense_lo_channel=sense_lo_channel,
            four_wire_sense=four_wire_sense,
            guard_enabled=guard_enabled,
        )
        self.validate_voltage_envelope(short_dut, voltages_v, slot=slot)
        use_quiet = self.quiet_digital if quiet_digital is None else quiet_digital
        audit: list[str] = []

        samples_1d, *_ = self._run_guarded_protocol(
            mux_addr=MUX_CODE_SHORT,
            use_quiet=use_quiet,
            audit=audit,
            sweep_call=lambda: self.bench.list_sweep_guarded_smu(
                channel,
                voltages_v,
                current_limit_a=current_limit_a,
                nplc=nplc,
                settling_delay_s=settling_delay_s,
                guard_enabled=guard_enabled,
                four_wire_sense=four_wire_sense,
                return_channel=return_channel,
                sense_hi_channel=sense_hi_channel,
                sense_lo_channel=sense_lo_channel,
            ),
        )
        r_2w_pts = []
        r_4w_pts = []
        for sample in samples_1d:
            if abs(sample.forced_v) <= 1e-9:
                continue
            if not math.isfinite(sample.current_a) or abs(sample.current_a) <= 1e-12:
                raise SafetyError("Short calibration (code 511) has no measurable return current")
            r_force = sample.forced_v / sample.current_a
            r_sense = sample.sensed_v / sample.current_a
            # Continuity screen for the two series mux switches (44 ohm nominal
            # in the model). A floating sense pair can read near zero on an open loop.
            if not (0 < r_force <= MAX_SHORT_LOOP_OHMS) or (
                four_wire_sense and not abs(r_sense) <= MAX_SHORT_LOOP_OHMS
            ):
                raise SafetyError(
                    f"SHORT (code 511) failed continuity: force={r_force:g} ohm, "
                    f"sense={r_sense:g} ohm (limit {MAX_SHORT_LOOP_OHMS:g} ohm). Check F1/F2 and the sense leads."
                )
            r_2w_pts.append(r_force)
            r_4w_pts.append(r_sense)
        if not r_2w_pts:
            raise SafetyError("Short calibration (code 511) measured zero current across all probe points")
        r_2w = sum(r_2w_pts) / len(r_2w_pts)
        r_4w = (sum(r_4w_pts) / len(r_4w_pts)) if four_wire_sense else 0.0
        return ShortCalibration(
            mux_addr=MUX_CODE_SHORT,
            r_short_2wire_ohms=r_2w,
            r_short_4wire_ohms=r_4w,
            samples=samples_1d,
        )

    def sweep_1d(
        self,
        dut: DutDescriptor,
        voltages_v: Sequence[float],
        *,
        current_limit_a: float = 1.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        quiet_digital: bool | None = None,
        open_cal: OpenCalibration | None = None,
        short_cal: ShortCalibration | None = None,
    ) -> DutSweepResult:
        """Run a guarded, oxide-checked, break-before-make 1D voltage-list sweep on ``dut``."""
        device = slot_a_plan_fet(dut.mux_addr)
        if device is not None and device.body != "substrate" and self.detect_slot()[0] in ("slot_a", "unknown"):
            raise ValueError(
                f"Refusing 1D sweep on {dut.name!r} (mux {dut.mux_addr}): terminal body has its own "
                f"pin, which a 1D sweep cannot drive; use sweep_2d with body_v"
            )
        dvdd_v = self.validate_voltage_envelope(dut, voltages_v)
        use_quiet = self.quiet_digital if quiet_digital is None else quiet_digital
        audit: list[str] = []

        raw_samples, slot, slot_raw, clk_stopped, ro_disabled = self._run_guarded_protocol(
            mux_addr=dut.mux_addr,
            use_quiet=use_quiet,
            audit=audit,
            sweep_call=lambda: self.bench.list_sweep_guarded_smu(
                dut.force_channel,
                voltages_v,
                current_limit_a=current_limit_a,
                nplc=nplc,
                settling_delay_s=settling_delay_s,
                guard_enabled=dut.guard_enabled,
                four_wire_sense=dut.four_wire_sense,
                return_channel=dut.return_channel,
                sense_hi_channel=dut.sense_hi_channel,
                sense_lo_channel=dut.sense_lo_channel,
            ),
        )

        f95_a = open_cal.f95_a if open_cal is not None else 0.0
        r_short = (
            short_cal.series_resistance_ohms(four_wire_sense=dut.four_wire_sense)
            if short_cal is not None
            else 0.0
        )

        points: list[SweepPoint1D] = []
        for idx, s in enumerate(raw_samples):
            i_open = (
                open_cal.estimate_open_current(s.forced_v, index=idx)
                if open_cal is not None
                else 0.0
            )
            i_corr = s.current_a - i_open
            v_corr = s.sensed_v - i_corr * r_short
            resolved = abs(i_corr) > f95_a
            r_corr = (
                (v_corr / i_corr)
                if (resolved and abs(i_corr) > 1e-18 and abs(v_corr) > 0.0)
                else None
            )
            points.append(
                SweepPoint1D(
                    index=idx,
                    forced_v=s.forced_v,
                    sensed_v=s.sensed_v,
                    v_corr_v=v_corr,
                    i_raw_a=s.current_a,
                    i_open_a=i_open,
                    i_corr_a=i_corr,
                    r_corr_ohms=r_corr,
                    f95_a=f95_a,
                    resolved=resolved,
                )
            )

        return DutSweepResult(
            dut=dut,
            mode="1d",
            slot=slot,
            slot_id_raw=slot_raw,
            smu_dialect=self.smu_dialect,
            dvdd_v=dvdd_v,
            quiet_digital=use_quiet,
            clock_stopped_during_sweep=clk_stopped,
            ro_disabled_during_sweep=ro_disabled,
            f95_a=f95_a,
            r_short_ohms=r_short,
            deembedded_open=(open_cal is not None),
            deembedded_short=(short_cal is not None),
            points_1d=tuple(points),
            audit_events=tuple(audit),
        )

    def sweep_2d(
        self,
        dut: DutDescriptor,
        *,
        step_voltages_v: Sequence[float],
        sweep_voltages_v: Sequence[float],
        source_v: float | None = None,
        body_v: float | None = None,
        step_current_limit_a: float = 1.0e-4,
        sweep_current_limit_a: float = 5.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        quiet_digital: bool | None = None,
        open_cal: OpenCalibration | None = None,
        short_cal: ShortCalibration | None = None,
    ) -> DutSweepResult:
        """Run a guarded, oxide-checked, break-before-make 2D ``(V_G x V_D)`` MOSFET sweep.

        ``v_ds_corr_v`` subtracts the whole two-lead ``511`` series drop on the drain side,
        source-forced points included, so extraction must not correct the source lead again.
        """
        dvdd_v, plan = self.validate_2d_request(
            dut,
            step_voltages_v=step_voltages_v,
            sweep_voltages_v=sweep_voltages_v,
            source_v=source_v,
            body_v=body_v,
        )
        use_quiet = self.quiet_digital if quiet_digital is None else quiet_digital
        audit: list[str] = []

        raw_samples, slot, slot_raw, clk_stopped, ro_disabled = self._run_guarded_protocol(
            mux_addr=dut.mux_addr,
            use_quiet=use_quiet,
            audit=audit,
            sweep_call=lambda: self.bench.list_sweep_2d_guarded_smu(
                dut.gate_channel,
                step_voltages_v,
                dut.force_channel,
                sweep_voltages_v,
                step_current_limit_a=step_current_limit_a,
                sweep_current_limit_a=sweep_current_limit_a,
                nplc=nplc,
                settling_delay_s=settling_delay_s,
                guard_enabled=dut.guard_enabled,
                four_wire_sense=dut.four_wire_sense,
                return_channel=plan.return_channel,
                source_bias=plan.source_bias,
                body_bias=plan.body_bias,
            ),
        )

        f95_a = open_cal.f95_a if open_cal is not None else 0.0
        r_short = (
            short_cal.series_resistance_ohms(four_wire_sense=dut.four_wire_sense)
            if short_cal is not None
            else 0.0
        )

        points: list[SweepPoint2D] = []
        for idx, s in enumerate(raw_samples):
            i_open = (
                open_cal.estimate_open_current(s.sweep_forced_v, index=idx)
                if open_cal is not None
                else 0.0
            )
            ig_open = (
                open_cal.estimate_gate_open_current(s.step_forced_v, index=idx)
                if open_cal is not None
                else 0.0
            )
            i_corr = s.sweep_current_a - i_open
            ig_corr = s.step_current_a - ig_open
            v_ds_corr = s.sweep_sensed_v - plan.source_v - i_corr * r_short
            resolved = abs(i_corr) > f95_a
            points.append(
                SweepPoint2D(
                    index=idx,
                    step_forced_v=s.step_forced_v,
                    step_sensed_v=s.step_sensed_v,
                    step_i_raw_a=s.step_current_a,
                    step_i_corr_a=ig_corr,
                    sweep_forced_v=s.sweep_forced_v,
                    sweep_sensed_v=s.sweep_sensed_v,
                    v_ds_corr_v=v_ds_corr,
                    i_raw_a=s.sweep_current_a,
                    i_open_a=i_open,
                    i_corr_a=i_corr,
                    f95_a=f95_a,
                    resolved=resolved,
                    source_forced_v=plan.source_v,
                    body_forced_v=plan.body_v,
                )
            )

        return DutSweepResult(
            dut=dut,
            mode="2d",
            slot=slot,
            slot_id_raw=slot_raw,
            smu_dialect=self.smu_dialect,
            dvdd_v=dvdd_v,
            quiet_digital=use_quiet,
            clock_stopped_during_sweep=clk_stopped,
            ro_disabled_during_sweep=ro_disabled,
            f95_a=f95_a,
            r_short_ohms=r_short,
            deembedded_open=(open_cal is not None),
            deembedded_short=(short_cal is not None),
            points_2d=tuple(points),
            audit_events=tuple(audit),
        )

    def symmetry_sweep(
        self,
        dut: DutDescriptor,
        *,
        u95_a: float | Callable[[float, float], float],
        current_limit_a: float = 5.0e-3,
        nplc: float = 1.0,
        settling_delay_s: float = 0.001,
        quiet_digital: bool | None = None,
        open_cal: OpenCalibration | None = None,
        short_cal: ShortCalibration | None = None,
    ) -> SymmetrySweepResult:
        """Run the plan's signed-``V_DS`` symmetry qualification sweep on a Slot A FET code.

        Drain and source move about a common mode of 0.25 V (``3.3 - 0.25 V`` p-channel) at
        polarity-normalized gate voltages of 1.5 and 3.0 V, all terminals in-rail. ``u95_a`` is
        the expanded uncertainty of the compared quantity: a constant, or
        ``f(gate_v, abs_vds_v)`` (the pair uncertainty, and that of the point at ``0.0``).
        """
        device = slot_a_plan_fet(dut.mux_addr)
        slot = self.detect_slot()[0]
        if device is None or slot != "slot_a":
            raise ValueError(
                f"symmetry sweep needs a Slot A FET code, got mux {dut.mux_addr} on slot={slot!r}"
            )
        pmos = device.polarity == "pmos"

        def rail(v: float) -> float:
            return round(PLAN_MAX_VOLTAGE_V - v if pmos else v, 9)

        body_v = None if device.body == "substrate" else rail(0.0)
        gates = [rail(v) for v in SYMMETRY_GATE_V]
        requests = [
            dict(
                step_voltages_v=gates,
                sweep_voltages_v=[rail(SYMMETRY_COMMON_MODE_V + vds / 2.0)],
                source_v=rail(SYMMETRY_COMMON_MODE_V - vds / 2.0),
                body_v=body_v,
            )
            for vds in SYMMETRY_VDS_V
        ]
        # Check the whole sweep before the first output is enabled.
        for request in requests:
            self.validate_2d_request(dut, **request)
        sweeps = tuple(
            self.sweep_2d(
                dut,
                **request,
                sweep_current_limit_a=current_limit_a,
                nplc=nplc,
                settling_delay_s=settling_delay_s,
                quiet_digital=quiet_digital,
                open_cal=open_cal,
                short_cal=short_cal,
            )
            for request in requests
        )

        by_vds = dict(zip(SYMMETRY_VDS_V, sweeps))

        def uncertainty(gate_v: float, vds_v: float) -> float:
            return float(u95_a(gate_v, vds_v) if callable(u95_a) else u95_a)

        checks: list[SymmetryCheck] = []
        for idx, gate_v in enumerate(SYMMETRY_GATE_V):
            for vds in (v for v in SYMMETRY_VDS_V if v >= 0.0):
                points = [by_vds[v].points_2d[idx] for v in ((vds, -vds) if vds else (0.0,))]
                residual = abs(sum(p.i_corr_a for p in points))
                limit = uncertainty(gate_v, vds)
                if vds:
                    limit = max(limit, SYMMETRY_REL_TOLERANCE * abs(points[0].i_corr_a))
                checks.append(
                    SymmetryCheck(
                        gate_v=gate_v,
                        vds_v=vds,
                        residual_a=residual,
                        limit_a=limit,
                        in_compliance=any(abs(p.i_raw_a) >= current_limit_a for p in points),
                    )
                )
        return SymmetrySweepResult(dut=dut, checks=tuple(checks), sweeps=sweeps)
