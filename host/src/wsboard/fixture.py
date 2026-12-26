# SPDX-License-Identifier: Apache-2.0
"""Physical probe points, power input and hand-fitted standards on the cal_cob fixture."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .client import Board
from .firmware_sim import FirmwareSimTransport
from .safety import (
    CAL_COB_JUMPER_BOXES,
    BenchInstrumentSuite,
    ColdCobSafetySequencer,
    HotSwitchError,
    ScpiTspBenchAdapter,
    SimulatedCalCobBench,
)


@dataclass(frozen=True)
class FixtureStep:
    """One hand setup: which shunt box is filled and which line each SMU channel drives.

    Nothing on the calibration board senses the shunts, so the operator confirms them by eye.
    """

    name: str
    box: str | None
    cabling: str
    smu_channels: tuple[tuple[str, str], ...]
    token: str | None = None
    lo_wired_returns: tuple[tuple[str, str], ...] = ()

    @property
    def answer(self) -> str:
        """What the operator types to confirm this setup."""
        return self.token or self.box or "NONE"

    @property
    def instruction(self) -> str:
        shunts = (
            "none in any box"
            if self.box is None
            else f"four {CAL_COB_JUMPER_BOXES[self.box]} in box {self.box}, none in any other box"
        )
        return f"[{self.name}] Shunts: {shunts}. Cables: {self.cabling}. Lid closed."


POWERED_CABLING = (
    "Leave controller and die supplies connected. In the J7 setup CH1 stays at 3.3 V, CH2 and CH3 off. "
)
FIXED_CABLING = (
    POWERED_CABLING + "smua HI to F1 and SENSE HI to S1; smub HI to F2 and SENSE HI to S2; "
    "each FORCE LO and each SENSE LO to board GND (2602B SENSE LO is adapter J2 centre); "
    "motherboard guard jack J28 centre to the inner shield (driven guard) of the F1 cable at J20"
)
FIXED_SMU_CHANNELS = (("F1", "smua"), ("S1", "smua"), ("F2", "smub"), ("S2", "smub"))
# Every step but the 2636B-only witness step shares one cabling, so only shunts move.
WITNESS_STEP = FixtureStep(
    "witnesses",
    None,
    POWERED_CABLING + "smua HI to S4; smub HI to F4; both LO to board GND; "
    "motherboard guard jack J28 centre to the inner shield (driven guard) of the S4 cable",
    (("S4", "smua"), ("F4", "smub")),
)
HIGH_Z_STEP = FixtureStep("50G + 1G", None, FIXED_CABLING, FIXED_SMU_CHANNELS)
SHORT_STEP = FixtureStep("short", "SHORT", FIXED_CABLING, FIXED_SMU_CHANNELS)
KELVIN_STEP = FixtureStep("1k Kelvin", "1K", FIXED_CABLING, FIXED_SMU_CHANNELS)
NMOS_STEP = FixtureStep("NMOS", "NMOS", FIXED_CABLING, FIXED_SMU_CHANNELS)
MAX_SETUP_PROMPTS = 3


class FixtureSetupError(ValueError):
    """A hand setup could not be started safely or confirmed."""


def park_smus_for_hand_setup(bench: BenchInstrumentSuite) -> None:
    bench.park_guarded_smus()
    try:
        if isinstance(bench, ScpiTspBenchAdapter):
            bench.verify_physical_smus_parked()
        else:
            bench.verify_guarded_smus_parked()
    except HotSwitchError as err:
        raise FixtureSetupError(f"SMU outputs could not be verified parked: {err}") from err


def set_up_step(
    board: Board,
    bench: BenchInstrumentSuite,
    step: FixtureStep,
    confirm_step: Callable[[FixtureStep], bool] | None,
) -> None:
    """Have the shunts and cables moved with every guarded source off, then check the lid."""
    park_smus_for_hand_setup(bench)
    if isinstance(bench, SimulatedCalCobBench):
        bench.jumper_box = step.box
    if isinstance(bench, ScpiTspBenchAdapter):
        bench.guarded_smu_channels = {**bench.guarded_smu_channels, **dict(step.smu_channels)}
        bench.lo_wired_returns = dict(step.lo_wired_returns)
    if confirm_step is None:
        return
    for _ in range(MAX_SETUP_PROMPTS):
        if not confirm_step(step):
            raise FixtureSetupError(f"operator did not confirm: {step.instruction}")
        if board.lid_closed():
            return
    raise FixtureSetupError(f"lid still open after {MAX_SETUP_PROMPTS} prompts: {step.name}")


# VPROG has no accessible, isolated die-side node when mated: K2 NC grounds it.
# Measure R7 first, then mate once and probe the remaining rails on the assembly.
# Each entry gives a physical probe point and the allowed cold signature in ohms.
COLD_PROBES = {
    "VPROG": ("unmated coupon R7 pad 1 (coupon J1 pin 52), LO to coupon J2 pin 3", 198, 242),
    "DVDD": ("mate the coupon; HI to coupon J2 pin 1, LO to J2 pin 3", 500, 4000),
    "VDD": ("motherboard R44 pad 2, LO to J7 pin 2 (joined to DVDD by R44)", 500, 4000),
    "VPP": ("motherboard R45 pad 1 (J1 pin 11, die side), LO to J7 pin 2", 8000, 10000),
    "VDDH_I": ("motherboard J11 pin 1, LO to J11 pin 2", 9000, 11200),
    "VDDH_II": ("motherboard J11 pin 3, LO to J11 pin 4", 18000, 22200),
    "VDDH_III": ("motherboard J11 pin 5, LO to J11 pin 6", 44800, 55200),
    "PUMP_OUT": ("motherboard R50 pad 1 (J1 pin 20, die side), LO to J7 pin 2", 8000, 10000),
}


def require_paired_bench(board: Board, *, live: bool) -> None:
    if live and isinstance(board.transport, FirmwareSimTransport):
        raise ValueError("live instruments require a physical controller (--port)")
    if not live and not isinstance(board.transport, FirmwareSimTransport):
        raise ValueError("a physical controller requires both live instrument addresses (supply and SMU)")


def fixture_sequencer(board: Board, bench: BenchInstrumentSuite) -> ColdCobSafetySequencer:
    if isinstance(bench, SimulatedCalCobBench):
        bench.j7_selected = True
    return ColdCobSafetySequencer(
        bench, rails=tuple(COLD_PROBES), switched_die_board=board,
        cold_resistance_windows={rail: (low, high) for rail, (_, low, high) in COLD_PROBES.items()},
    )


J7_POWER_CABLING = (
    "remove the probe leads. With CH1 off connect CH1 + to motherboard J7 pin 1, "
    "CH1 - to J7 pin 2. Select JP4 pins 2-3, JP5 open, R44 fitted. Leave CH2 and CH3 "
    "disconnected. CH1 feeds Q1 and R41; PWR UP switches the common 3.3 V rail"
)


def fixture_power_step(bench: BenchInstrumentSuite, rail: str | None) -> FixtureStep:
    if rail is None:
        return FixtureStep("power-up", None, J7_POWER_CABLING, (), "POWER")
    point, low, high = COLD_PROBES[rail]
    smu = _probe_smu(bench, rail)
    return FixtureStep(f"cold {rail}", None, (
        f"all supply and guard leads disconnected; K1/K2 disarmed, K3 shorted. "
        f"{smu} probe {point}. Expect {low} to {high} ohm at 20 mV"
    ), (), rail)


def _probe_smu(bench: BenchInstrumentSuite, rail: str) -> str:
    if isinstance(bench, ScpiTspBenchAdapter):
        return bench.hv_smu_channels.get(rail, "smua")
    return "smub" if rail == "VPROG" else "smua"


def hv_step(bench: BenchInstrumentSuite, rail: str) -> FixtureStep:
    jack, relay, response = (
        ("J32", "K1", "about 154 uA at 16 V") if rail == "VPP"
        else ("J33", "K2", "about 22.9 mA at 5 V")
    )
    return FixtureStep(f"powered {rail}", None, POWERED_CABLING + (
        f"disconnect the other SMU and guard leads. {_probe_smu(bench, rail)} HI to motherboard "
        f"{jack} centre (pin 1), LO to grounded shell. {relay} disarmed: open source input; "
        f"{relay} armed: {response}"
    ), (), rail)


# A LIST sweep records V and I on a single SMU. Across a floating four-terminal
# standard, that SMU must sense S1 minus S2 and carry its own return through F2.
_BRIDGE_CABLING = (
    POWERED_CABLING + "smua FORCE HI to F1, FORCE LO to F2 and board GND; SENSE HI to S1, "
    "SENSE LO (2602B adapter J2 centre) to S2. Disconnect smub. "
    "Connect J28 centre to the driven inner shield of the F1 cable"
)


def bridge_step(box: str | None) -> FixtureStep:
    return FixtureStep("sweep F1-F2", box, _BRIDGE_CABLING,
                       (("F1", "smua"), ("F2", "smua")), lo_wired_returns=(("F1", "F2"),))


def single_ended_step(line: str) -> FixtureStep:
    return FixtureStep(f"sweep {line}", None, (
        POWERED_CABLING + f"smua FORCE HI to {line}, FORCE LO to board GND; local sense. Disconnect smub. "
        f"Connect J28 centre to the driven inner shield of the {line} cable"
    ), ((line, "smua"),))
