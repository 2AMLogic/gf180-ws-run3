"""Command line for quick checks of a test board."""

from __future__ import annotations

import argparse
import shlex
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from .client import Board
from .firmware_sim import FirmwareSimTransport
from .protocol import HV_PATHS, SELECTS, ProtocolError, ProtocolViolation
from .fixture import (
    FIXED_CABLING, FIXED_SMU_CHANNELS, J7_POWER_CABLING, NMOS_STEP, POWERED_CABLING,
    FixtureStep, bridge_step, fixture_power_step, fixture_sequencer, park_smus_for_hand_setup,
    require_paired_bench, set_up_step, single_ended_step,
)
from .qualification import qualify_fixture
from .safety import (
    CAL_COB_CABLE_ALLOWANCE_OHMS,
    CAL_COB_KELVIN_STAR_OHMS,
    CAL_COB_MB_FORCE_LOOP_OHMS,
    CAL_COB_SHUNT_OHMS,
    CAL_COB_V2_SLOT_ID,
    DEFAULT_ABORT_CURRENT_A,
    DEFAULT_COLD_COMPLIANCE_A,
    DEFAULT_COLD_PROBE_VOLTAGE_V,
    DEFAULT_MIN_SHUNT_OHMS,
    BenchInstrumentSuite,
    ColdCobSafetySequencer,
    SafetyError,
    ScpiTspBenchAdapter,
    SimulatedCalCobBench,
)
from .sweeps import (
    DutDescriptor,
    GuardedDutSweepRunner,
    default_silicon_dut_models,
)
from .transport import SerialTransport, TransportError


def _number(text: str) -> int:
    return int(text, 0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wsboard",
        description="Quick checks of a test board. Without --port the command runs "
        "against the firmware model, with no hardware.",
    )
    parser.add_argument("--port", help="USB serial port of the board controller")
    parser.add_argument(
        "--timeout", type=float, default=5.0, help="seconds to wait for a reply"
    )
    parser.add_argument(
        "--command",
        "-c",
        dest="command_lines",
        action="append",
        metavar="COMMAND",
        help='run this command in the same session; repeat for a sequence, as in -c "power up" -c "reg-read SEL 0"',
    )
    commands = parser.add_subparsers(dest="command", required=False, metavar="COMMAND")

    commands.add_parser("identify", help="identify the board")
    commands.add_parser("status", help="show the board state")
    commands.add_parser("safe", help="put the board into its safe state")

    power = commands.add_parser(
        "power", help="power the die up or down, or show its state"
    )
    power.add_argument("action", nargs="?", choices=("up", "down"))

    commands.add_parser("reset", help="pulse the die reset")

    clock = commands.add_parser(
        "clock", help="start, stop or set the die clock, or show it"
    )
    clock.add_argument("action", nargs="?", choices=("on", "off", "freq"))
    clock.add_argument(
        "khz", nargs="?", type=_number, help="frequency for 'freq', in kHz"
    )

    commands.add_parser("ready", help="read the die's READY line")
    ro = commands.add_parser("ro", help="measure the RO_OUT frequency")
    ro.add_argument(
        "gate_ms", nargs="?", type=_number, default=1000, help="gate time in ms"
    )
    commands.add_parser("monitors", help="read the voltage monitors")
    commands.add_parser("supplies", help="read the die supply voltage and current")
    commands.add_parser("temp", help="read the temperature sensor")

    hv = commands.add_parser(
        "hv", help="arm or disarm a program path's enable, or show their state"
    )
    hv.add_argument("action", nargs="?", choices=("arm", "disarm"))
    hv.add_argument("path", nargs="?", choices=HV_PATHS)

    pump = commands.add_parser(
        "pump", help="release or close the PUMP_OUT short, or show it"
    )
    pump.add_argument("action", nargs="?", choices=("measure", "short"))

    xfer = commands.add_parser("xfer", help="shift one raw frame, hex bytes in and out")
    xfer.add_argument("select", choices=SELECTS)
    xfer.add_argument("hex")

    reg_write = commands.add_parser("reg-write", help="write one register of one block")
    reg_write.add_argument("select", choices=SELECTS)
    reg_write.add_argument(
        "register", metavar="NAME|ADDR", help="a register name or an address like 0x12"
    )
    reg_write.add_argument("value", type=_number)

    reg_read = commands.add_parser("reg-read", help="read one register of one block")
    reg_read.add_argument("select", choices=SELECTS)
    reg_read.add_argument("register", metavar="NAME|ADDR")

    cold_check = commands.add_parser(
        "cold-check",
        help="run Step-0 <=20 mV / <=1 mA Cold-COB power-short safety screen",
    )
    cold_check.add_argument(
        "--cal-cob", action="store_true",
        help="screen the jumper coupon at its specified probe points and resistance windows",
    )
    cold_check.add_argument(
        "--format",
        choices=("text", "markdown", "json"),
        default="text",
        help="output format (default: text)",
    )
    cold_check.add_argument(
        "--probe-mv",
        type=float,
        default=DEFAULT_COLD_PROBE_VOLTAGE_V * 1000.0,
        help="cold probe voltage in mV (max 20.0 mV)",
    )
    cold_check.add_argument(
        "--compliance-ma",
        type=float,
        default=DEFAULT_COLD_COMPLIANCE_A * 1000.0,
        help="hard current compliance in mA (max 1.0 mA)",
    )
    cold_check.add_argument(
        "--min-shunt-ohms",
        type=float,
        default=DEFAULT_MIN_SHUNT_OHMS,
        help="silicon minimum cold shunt resistance in ohms (default: 500); the coupon uses per-rail windows",
    )
    cold_check.add_argument(
        "--scpi-supply",
        metavar="HOST[:PORT]",
        help="Keysight E36312A SCPI raw-socket address (default port 5025)",
    )
    cold_check.add_argument(
        "--tsp-smu",
        metavar="HOST[:PORT]",
        help="Keithley 2602B/2636B TSP raw-socket address (default port 5025)",
    )

    qualify = commands.add_parser(
        "qualify-fixture",
        help="run automated Day-1 cal_cob.kicad_pcb fixture qualification scorecard",
    )
    qualify.add_argument(
        "--smu-mode",
        choices=("2636b", "2602b"),
        default="2636b",
        help="bench SMU mode: 2636b full fA mode or 2602b pre-silicon mode",
    )
    qualify.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="scorecard output format (default: markdown)",
    )
    qualify.add_argument(
        "--output",
        type=Path,
        help="optional file path to write the scorecard report",
    )
    qualify.add_argument(
        "--r9-cold-ohms",
        type=float,
        help="measured cold DVDD-to-GND resistance of the unmated coupon (required for live qualification)",
    )
    qualify.add_argument(
        "--two-wire-kelvin",
        action="store_true",
        help="use 2-wire local sense instead of 4-wire remote sense on F2/S2/S3/F3",
    )
    qualify.add_argument(
        "--scpi-supply",
        metavar="HOST[:PORT]",
        help="Keysight E36312A SCPI raw-socket address (default port 5025)",
    )
    qualify.add_argument(
        "--tsp-smu",
        metavar="HOST[:PORT]",
        help="Keithley 2602B/2636B TSP raw-socket address (default port 5025)",
    )

    sweep_list = commands.add_parser(
        "sweep-list",
        help="run hardware-timed 1D Kelvin or 2D MOSFET SMU list sweep with break-before-make safety",
    )
    sweep_list.add_argument(
        "--simulate",
        action="store_true",
        help="run offline against deterministic simulated silicon / cal_cob models",
    )
    sweep_list.add_argument(
        "--sim-slot",
        choices=("slot_a", "slot_b", "cal_cob"),
        default="slot_a",
        help="simulated CS_N_AUX 0x23 slot signature in --simulate mode (default: slot_a)",
    )
    sweep_list.add_argument(
        "--cal-cob", action="store_true",
        help="use the jumper coupon cold probe and J7 supply setup on a live bench; verify SLOT_ID 0xC2",
    )
    sweep_list.add_argument(
        "--supply-addr",
        "--scpi-supply",
        dest="supply_addr",
        metavar="HOST[:PORT]",
        help="Keysight E36312A SCPI raw-socket address (default port 5025)",
    )
    sweep_list.add_argument(
        "--smu-addr",
        "--tsp-smu",
        dest="smu_addr",
        metavar="HOST[:PORT]",
        help="Keithley 2602B/2636B or SCPI SMU raw-socket address (default port 5025)",
    )
    sweep_list.add_argument(
        "--smu-dialect",
        choices=("tsp", "scpi"),
        default="tsp",
        help="SMU wire dialect for live sweeps: 'tsp' (Keithley 2600B) or 'scpi' (SOUR:LIST:VOLT)",
    )
    sweep_list.add_argument("--dut-name", default="dut", help="DUT identifier in output metadata")
    sweep_list.add_argument(
        "--mux-addr",
        type=_number,
        default=1,
        help="10-bit CS_N_SEL DUT mux address (0..1023, default: 1)",
    )
    sweep_list.add_argument(
        "--voltage-domain",
        choices=("03v3", "06v0", "hv"),
        default="03v3",
        help="DUT oxide voltage domain limit (03v3 <= 3.60 V, 06v0 <= 5.50 V)",
    )
    sweep_list.add_argument(
        "--channel",
        help="guarded sweep/force SMU channel (F1..F4, S1..S4; default: F1)",
    )
    sweep_list.add_argument(
        "--gate-channel",
        help="guarded gate step channel for 2D MOSFET sweeps (Slot A: F2)",
    )
    sweep_list.add_argument(
        "--return-channel",
        help="optional guarded 0 V return channel (e.g. F3 for 4-wire Kelvin)",
    )
    sweep_list.add_argument(
        "--source-channel",
        help="guarded channel driving the FET source in a 2D sweep (default: --return-channel)",
    )
    sweep_list.add_argument("--source-voltage", type=float, help="fixed source voltage in V (2D sweeps)")
    sweep_list.add_argument(
        "--body-channel", help="guarded channel driving the FET body / N-well in a 2D sweep"
    )
    sweep_list.add_argument("--body-voltage", type=float, help="fixed body voltage in V (2D sweeps)")
    sweep_list.add_argument(
        "--four-wire",
        action="store_true",
        help="enable 4-wire remote Kelvin sense on the sweep channel",
    )
    sweep_list.add_argument(
        "--voltages",
        help="comma-separated sweep voltages in V (overrides --v-start/--v-stop/--v-points)",
    )
    sweep_list.add_argument("--v-start", type=float, default=0.0, help="linear sweep start V")
    sweep_list.add_argument("--v-stop", type=float, default=1.0, help="linear sweep stop V")
    sweep_list.add_argument("--v-points", type=int, default=11, help="linear sweep point count")
    sweep_list.add_argument(
        "--gate-voltages",
        help="comma-separated gate step voltages in V for 2D MOSFET sweeps",
    )
    sweep_list.add_argument(
        "--current-limit-ma",
        type=float,
        default=5.0,
        help="sweep channel current compliance in mA (default: 5.0)",
    )
    sweep_list.add_argument(
        "--gate-limit-ua",
        type=float,
        default=100.0,
        help="gate step channel current compliance in uA for 2D sweeps (default: 100.0)",
    )
    sweep_list.add_argument("--nplc", type=float, default=1.0, help="aperture integration NPLC")
    sweep_list.add_argument(
        "--settling-ms",
        type=float,
        default=1.0,
        help="per-step hardware settling delay in ms (default: 1.0)",
    )
    sweep_list.add_argument(
        "--deembed",
        action="store_true",
        help="capture code 510 (Open + F95) and code 511 (Short) before sweeping DUT",
    )
    sweep_list.add_argument(
        "--no-quiet-digital",
        action="store_true",
        help="leave die CLK running during sweep instead of quiet-substrate 0 Hz freeze",
    )
    sweep_list.add_argument(
        "--format",
        choices=("json", "csv"),
        default="json",
        help="dataset output format (default: json)",
    )
    sweep_list.add_argument(
        "--output",
        type=Path,
        help="optional file path to write the JSON/CSV sweep dataset",
    )
    return parser


def _identify(board: Board, args: argparse.Namespace) -> str:
    info = board.identify()
    return (
        f"vendor    {info.vendor}\nmodel     {info.model}\nserial    {info.serial}\n"
        f"firmware  {info.firmware_version}\nprotocol  {info.protocol_version}"
    )


def _status(board: Board, args: argparse.Namespace) -> str:
    status = board.status()
    selects = " ".join(
        f"{name}={'H' if high else 'L'}" for name, high in status.selects_high.items()
    )
    hv = " ".join(
        f"{name.lower()}={'armed' if armed else 'disarmed'}"
        for name, armed in status.hv_armed.items()
    )
    return "\n".join(
        (
            f"power     {'on' if status.power_on else 'off'}",
            f"clock     {'on' if status.clock_on else 'off'} {status.clock_khz} kHz",
            f"selects   {selects}",
            f"hv        {hv}",
            f"pump      {'measuring' if status.pump_measuring else 'shorted'}",
            f"sel_zero  {int(status.sel_zero)}",
        )
    )


def _power(board: Board, args: argparse.Namespace) -> str:
    if args.action is None:
        return f"power {'on' if board.power_on() else 'off'}"
    if args.action == "up":
        board.power_up()
    else:
        board.power_down()
    return f"power {args.action} done"


def _clock(board: Board, args: argparse.Namespace) -> str:
    if args.action is None:
        clock = board.clock()
    elif args.action == "freq":
        if args.khz is None:
            raise ValueError("clock freq needs a frequency in kHz")
        board.set_clock_khz(args.khz)
        clock = board.clock()
    else:
        if args.khz is not None:
            raise ValueError(f"clock {args.action} takes no frequency")
        if args.action == "on":
            board.clock_on()
        else:
            board.clock_off()
        clock = board.clock()
    return f"clock {'on' if clock.on else 'off'} {clock.khz} kHz"


def _ro(board: Board, args: argparse.Namespace) -> str:
    reading = board.ring_oscillator(args.gate_ms)
    return f"count {reading.count} gate {reading.gate_ms} ms frequency {reading.frequency_hz} Hz"


def _monitors(board: Board, args: argparse.Namespace) -> str:
    monitors = board.monitors()
    return "\n".join(f"{name} {millivolts} mV" for name, millivolts in monitors.items())


def _supplies(board: Board, args: argparse.Namespace) -> str:
    supplies = board.supplies()
    return f"VDIE_MON {supplies.vdie_millivolts} mV\ncurrent {supplies.current_nanoamps} nA"


def _temp(board: Board, args: argparse.Namespace) -> str:
    return f"temperature {board.temperature_mc() / 1000:.3f} C"


def _hv(board: Board, args: argparse.Namespace) -> str:
    if args.action == "arm":
        if args.path is None:
            raise ValueError("hv arm needs a path: VPP or VPROG")
        board.hv_arm(args.path)
    elif args.action == "disarm":
        board.hv_disarm(args.path)
    state = board.hv_state()
    return " ".join(
        f"{name.lower()}={'armed' if armed else 'disarmed'}"
        for name, armed in state.items()
    )


def _pump(board: Board, args: argparse.Namespace) -> str:
    if args.action == "measure":
        board.pump_measure()
    elif args.action == "short":
        board.pump_short()
    return f"pump {'measuring' if board.pump_measuring() else 'shorted'}"


def _xfer(board: Board, args: argparse.Namespace) -> str:
    return board.transfer(args.select, bytes.fromhex(args.hex)).hex().upper()


def _register(block, text: str) -> str:
    name = text.upper()
    if name in block.registers:
        return name
    return f"0x{int(text, 0):02X}"


def _reg_write(board: Board, args: argparse.Namespace) -> str:
    block = board.blocks[args.select]
    name = _register(block, args.register)
    if name in block.registers:
        block.write(name, args.value)
    else:
        block.write_register(int(args.register, 0), args.value)
    return f"{args.select}[{name}] = 0x{args.value & 0xFF:02X}"


def _reg_read(board: Board, args: argparse.Namespace) -> str:
    block = board.blocks[args.select]
    name = _register(block, args.register)
    value = (
        block.read(name)
        if name in block.registers
        else block.read_register(int(args.register, 0))
    )
    return f"{args.select}[{name}] = 0x{value:02X}"


class _CheckFailedOutput(Exception):
    """Carries rendered report output when a safety or qualification check fails."""

    def __init__(self, rendered: str) -> None:
        super().__init__(rendered)
        self.rendered = rendered


def _make_bench(board: Board, args: argparse.Namespace) -> BenchInstrumentSuite:
    scpi_addr = getattr(args, "scpi_supply", None)
    tsp_addr = getattr(args, "tsp_smu", None)
    if bool(scpi_addr) != bool(tsp_addr):
        raise ValueError("give both --scpi-supply and --tsp-smu for live bench instruments, or neither for simulation")
    require_paired_bench(board, live=bool(scpi_addr))
    if scpi_addr and tsp_addr:
        return ScpiTspBenchAdapter.from_addresses(
            scpi_addr,
            tsp_addr,
            timeout=getattr(args, "timeout", 5.0),
            current_monitor=lambda _rail: board.supplies().current_nanoamps * 1e-9,
        )
    sim = SimulatedCalCobBench()
    if isinstance(board.transport, FirmwareSimTransport):
        sim.attach_firmware_transport(board.transport)
    return sim


def _close_bench(bench: BenchInstrumentSuite) -> None:
    if isinstance(bench, ScpiTspBenchAdapter):
        for ep in (bench.scpi, bench.tsp):
            closer = getattr(ep, "close", None)
            if callable(closer):
                closer()


def _cold_check(board: Board, args: argparse.Namespace) -> str:
    bench = _make_bench(board, args)
    try:
        live = isinstance(bench, ScpiTspBenchAdapter)
        coupon = args.cal_cob or (live and _choose_cold_assembly(bench))
        limits = dict(
            probe_voltage_v=args.probe_mv / 1000.0,
            compliance_a=args.compliance_ma / 1000.0,
            min_shunt_ohms=args.min_shunt_ohms,
            abort_current_a=min(DEFAULT_ABORT_CURRENT_A, args.compliance_ma * 0.9 / 1000.0),
        )
        if coupon:
            sequencer = fixture_sequencer(board, bench, **limits)
        else:
            sequencer = ColdCobSafetySequencer(bench, switched_die_board=board if live else None, **limits)

        def confirm_probe(rail: str | None) -> None:
            if coupon:
                set_up_step(board, bench, fixture_power_step(bench, rail), _confirm_fixture_step)
            else:
                _confirm_silicon_cabling(board, bench, rail)

        report = sequencer.run_cold_check(board, cabling_hook=confirm_probe if live else None)
    finally:
        _close_bench(bench)
    if args.format == "json":
        rendered = report.to_json()
    elif args.format == "markdown":
        rendered = report.to_markdown()
    else:
        rendered = report.to_text()
    if not report.passed:
        raise _CheckFailedOutput(rendered)
    return rendered


def _confirm_fixture_step(step: FixtureStep) -> bool:
    """Show one hand setup on stderr and wait for the operator to type the box name."""
    print(step.instruction, file=sys.stderr)
    print("  All guarded sources are off. Check the shunts by eye and photograph them.", file=sys.stderr)
    want = step.answer
    print(f"  Type {want} when done, or anything else to stop: ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip().upper() == want


def _qualify_fixture(board: Board, args: argparse.Namespace) -> str:
    bench = _make_bench(board, args)
    live = isinstance(bench, ScpiTspBenchAdapter)
    try:
        report = qualify_fixture(
            board=board,
            bench=bench,
            smu_mode=args.smu_mode,
            kelvin_four_wire=not args.two_wire_kelvin,
            r9_cold_ohms=args.r9_cold_ohms,
            confirm_step=_confirm_fixture_step if live else None,
        )
    finally:
        _close_bench(bench)
    rendered = report.to_json() if args.format == "json" else report.to_markdown()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    if not report.passed:
        raise _CheckFailedOutput(rendered)
    return rendered


def _parse_voltage_list(
    csv_text: str | None, *, start: float = 0.0, stop: float = 1.0, points: int = 11
) -> list[float]:
    if csv_text is not None:
        vals = [float(tok.strip()) for tok in csv_text.split(",") if tok.strip()]
        if not vals:
            raise ValueError("voltage list cannot be empty")
        return vals
    if points <= 0:
        raise ValueError(f"--v-points must be >= 1, got {points}")
    if points == 1:
        return [float(start)]
    step = (stop - start) / (points - 1)
    return [round(start + i * step, 9) for i in range(points)]


def _coupon_sweep_setup(dut: DutDescriptor, channel: str | None) -> tuple[DutDescriptor, FixtureStep]:
    """Resolve the conventional coupon address to its actual terminals and shunt box."""
    permanent = {2: "F1", 3: "F2", 452: "F4", 510: "S4"}
    bridge = {1: "1K", 454: "100PF", 511: "SHORT"}
    if dut.mux_addr in permanent:
        line = permanent[dut.mux_addr]
        step = single_ended_step(line)
        if dut.four_wire_sense:
            raise ValueError(f"cal_cob {line} is a permanent single-ended witness; use local sense")
        result = replace(dut, force_channel=line)
    elif dut.mux_addr in bridge:
        line = "F1"
        step = bridge_step(bridge[dut.mux_addr])
        result = replace(dut, return_channel="F2")
    elif dut.mux_addr == 256:
        line = "F1"
        step = NMOS_STEP
        if dut.gate_channel != "F2":
            raise ValueError("cal_cob Q1 uses --gate-channel F2 and --gate-voltages")
        result = dut
    else:
        raise ValueError(f"no cal_cob standard assigned to address {dut.mux_addr}")
    if channel is not None and channel != line:
        raise ValueError(f"cal_cob address {dut.mux_addr} requires force channel {line}")
    if dut.return_channel is not None and (dut.mux_addr not in bridge or dut.return_channel != "F2"):
        raise ValueError("only the floating cal_cob standards take a return channel (F2)")
    if (dut.gate_channel and dut.mux_addr != 256) or dut.source_channel or dut.body_channel:
        raise ValueError("cal_cob only has a driven gate on Q1; the source and body are grounded")
    return result, step


def _choose_cold_assembly(bench: ScpiTspBenchAdapter) -> bool:
    park_smus_for_hand_setup(bench)
    print("Cold assembly: type CAL_COB for the jumper coupon, or SILICON for a prewired "
          "isolated silicon cold-screen jig: ", end="", file=sys.stderr, flush=True)
    assembly = sys.stdin.readline().strip().upper()
    if assembly not in ("CAL_COB", "SILICON"):
        raise ValueError("cold assembly was not confirmed")
    return assembly == "CAL_COB"


def _confirm_silicon_setup(
    board: Board, bench: ScpiTspBenchAdapter, instruction: str, token: str,
) -> None:
    park_smus_for_hand_setup(bench)
    print(f"{instruction} Close the lid and type {token}: ",
          end="", file=sys.stderr, flush=True)
    if sys.stdin.readline().strip().upper() != token or not board.lid_closed():
        raise ValueError(f"silicon setup for {token} was not confirmed with the lid closed")


def _confirm_silicon_cabling(board: Board, bench: ScpiTspBenchAdapter, rail: str | None) -> None:
    if rail is None:
        instruction = f"Mate the silicon COB with all outputs off, then {J7_POWER_CABLING}."
    else:
        smu = bench.hv_smu_channels.get(rail, "smua")
        instruction = (f"On the unmated silicon jig, route {smu} HI to {rail} "
                       "and LO to COB ground. All other probe and supply leads open.")
    _confirm_silicon_setup(board, bench, instruction, rail or "POWER")


def _confirm_silicon_sweep_cabling(
    board: Board, bench: ScpiTspBenchAdapter, dut: DutDescriptor, token: str = "DUT",
) -> None:
    """Use A for the force lead, B for a gate, and a grounded LO for the return."""
    force = dut.force_channel
    ret = dut.return_channel or dut.source_channel
    gate = dut.gate_channel
    if force == ret or (gate is not None and gate in (force, ret)):
        raise ValueError("force, gate and return must use distinct terminals")
    mapping = {force: "smua"}
    if ret:
        mapping[ret] = "smua"  # Passive LO, never enable a second source on it.
    lo = f"{ret} and board GND" if ret else "board GND"
    connections = [f"smua FORCE HI to {force} ({'drain' if gate else 'sweep'}), FORCE LO to {lo}"]
    if gate:
        mapping[gate] = "smub"
        connections.append(f"smub FORCE HI to {gate} (gate), FORCE LO to board GND, local sense")
    else:
        connections.append("disconnect smub")
    if dut.four_wire_sense:
        sense_hi = dut.sense_hi_channel or f"S{force[1:]}"
        sense_lo = dut.sense_lo_channel or (f"S{ret[1:]}" if ret else "board GND")
        connections.append(f"smua SENSE HI to {sense_hi}, SENSE LO to {sense_lo}")
        if bench.smu_dialect == "tsp":
            connections.append("on a 2602B, SENSE LO is adapter J2 centre")
    else:
        connections.append("smua uses local sense")
    instruction = POWERED_CABLING + f"For {token}, disconnect unused leads. " + ". ".join(connections) + "."
    _confirm_silicon_setup(board, bench, instruction, token)
    bench.guarded_smu_channels.update(mapping)
    bench.lo_wired_returns = {force: ret} if ret else {}


def _sweep_list(board: Board, args: argparse.Namespace) -> str:
    supply_addr = getattr(args, "supply_addr", None)
    smu_addr = getattr(args, "smu_addr", None)
    if args.simulate and (supply_addr or smu_addr):
        raise ValueError("do not combine --simulate with live --supply-addr / --smu-addr")
    if bool(supply_addr) != bool(smu_addr):
        raise ValueError(
            "give both --supply-addr and --smu-addr for live instruments, or --simulate for offline mode"
        )

    live = bool(supply_addr and smu_addr)
    require_paired_bench(board, live=live)
    if args.cal_cob and not live and args.sim_slot != "cal_cob":
        raise ValueError("use --simulate --sim-slot cal_cob for an offline jumper coupon sweep")

    voltages = _parse_voltage_list(
        args.voltages, start=args.v_start, stop=args.v_stop, points=args.v_points
    )
    gate_voltages = (
        _parse_voltage_list(args.gate_voltages)
        if args.gate_voltages is not None
        else None
    )
    if (args.gate_channel is not None) != (gate_voltages is not None):
        raise ValueError("give both --gate-channel and --gate-voltages for a 2D MOSFET sweep")

    dut = DutDescriptor(
        name=args.dut_name,
        mux_addr=args.mux_addr,
        voltage_domain=args.voltage_domain,
        force_channel=args.channel or "F1",
        gate_channel=args.gate_channel,
        return_channel=args.return_channel,
        source_channel=args.source_channel,
        body_channel=args.body_channel,
        four_wire_sense=args.four_wire,
    )

    bias = dict(source_v=args.source_voltage, body_v=args.body_voltage)
    if gate_voltages is None and any(
        v is not None for v in (args.source_channel, args.body_channel, *bias.values())
    ):
        raise ValueError("source and body options apply only to 2D sweeps (--gate-channel)")

    if live:
        bench: BenchInstrumentSuite = ScpiTspBenchAdapter.from_addresses(
            supply_addr,
            smu_addr,
            smu_dialect=args.smu_dialect,
            timeout=getattr(args, "timeout", 5.0),
            current_monitor=lambda _rail: board.supplies().current_nanoamps * 1e-9,
        )
    else:
        slot_map = {"slot_a": 0xA0, "slot_b": 0xB0, "cal_cob": None}
        sim_slot_id = slot_map[args.sim_slot]
        sim_duts = default_silicon_dut_models() if sim_slot_id is not None else None
        sim_bench = SimulatedCalCobBench(
            silicon_slot_id=sim_slot_id,
            dut_models=sim_duts,
        )
        if isinstance(board.transport, FirmwareSimTransport):
            sim_bench.attach_firmware_transport(board.transport)
        bench = sim_bench

    owns_power = False
    coupon_start = args.cal_cob or (not live and args.sim_slot == "cal_cob")
    sequencer = ColdCobSafetySequencer(bench, switched_die_board=board if live else None)
    confirm = _confirm_fixture_step if live else None

    def setup(step: FixtureStep) -> None:
        set_up_step(board, bench, step, confirm)

    try:
        powered = board.power_on()
        if powered and isinstance(bench, SimulatedCalCobBench):
            # A multi-command session may attach this model to a controller already on.
            board.transport.die.set_power(True)
        if live and not powered and not coupon_start:
            coupon_start = _choose_cold_assembly(bench)
        if not powered:
            owns_power = True
            if coupon_start:
                sequencer = fixture_sequencer(board, bench)
                sequencer.safe_power_up(board, cabling_hook=lambda rail: setup(fixture_power_step(bench, rail)))
            elif isinstance(bench, ScpiTspBenchAdapter):
                sequencer.safe_power_up(board, cabling_hook=lambda rail: _confirm_silicon_cabling(board, bench, rail))
            else:
                sequencer.safe_power_up(board)

        runner = GuardedDutSweepRunner(board, bench, quiet_digital=not args.no_quiet_digital)
        coupon = runner.detect_slot()[1] == CAL_COB_V2_SLOT_ID
        if coupon_start and not coupon:
            raise SafetyError("expected cal_cob SLOT_ID 0xC2 after power-up")
        if coupon:
            dut, dut_step = _coupon_sweep_setup(dut, args.channel)
            if powered:
                bench.park_guarded_smus()
                board.hv_disarm()
                board.pump_short()
        ilim_a = args.current_limit_ma / 1000.0
        ig_lim_a = args.gate_limit_ua * 1e-6
        settle_s = args.settling_ms / 1000.0

        live_silicon = isinstance(bench, ScpiTspBenchAdapter) and not coupon

        open_cal = None
        short_cal = None
        if gate_voltages is not None:
            # Refuse a bad DUT request before calibration enables any output.
            _, plan = runner.validate_2d_request(
                dut, step_voltages_v=gate_voltages, sweep_voltages_v=voltages, **bias
            )
            if plan.return_channel is not None:
                dut = replace(dut, return_channel=plan.return_channel)
        if live_silicon:
            if dut.body_channel or args.source_voltage not in (None, 0.0):
                raise ValueError("two SMUs cannot also drive an independent body or a nonzero source")
            if dut.source_channel and dut.return_channel and dut.source_channel != dut.return_channel:
                raise ValueError("two SMUs require the source and return to share the grounded LO")
            if owns_power or args.deembed or gate_voltages is not None:
                _confirm_silicon_sweep_cabling(board, bench, dut)
        if args.deembed:
            open_channel = dut.force_channel
            if coupon:
                if dut.gate_channel:
                    setup(FixtureStep("open calibration", None, FIXED_CABLING, FIXED_SMU_CHANNELS))
                elif dut_step.box is not None:
                    setup(bridge_step(None))
                else:
                    # The permanent standards cannot be removed from their lines.
                    open_channel = "S4"
                    setup(single_ended_step(open_channel))
            open_cal = runner.capture_open_calibration(
                voltages,
                channel=open_channel,
                gate_channel=dut.gate_channel,
                step_voltages_v=gate_voltages,
                current_limit_a=min(ilim_a, 1.0e-3),
                nplc=args.nplc,
                settling_delay_s=settle_s,
                four_wire_sense=dut.four_wire_sense and not coupon,
                return_channel=dut.return_channel,
                voltage_domain=dut.voltage_domain,
            )
            if coupon:
                # A resistor accidentally left in the open setup invalidates the baseline.
                if max(map(abs, open_cal.currents_a)) > 1e-9:
                    raise SafetyError("cal_cob open baseline exceeds 1 nA; check shunts and cabling")
                setup(bridge_step("SHORT"))
            elif live_silicon:
                short_dut = DutDescriptor(
                    name="code 511 SHORT", mux_addr=511, force_channel="F1", return_channel="F2",
                    four_wire_sense=dut.four_wire_sense,
                )
                _confirm_silicon_sweep_cabling(board, bench, short_dut, "SHORT")
            short_cal = runner.capture_short_calibration(
                (-0.0001, 0.0001) if coupon else None,
                channel="F1",
                current_limit_a=max(ilim_a, 2.0e-3),
                nplc=args.nplc,
                settling_delay_s=settle_s,
                four_wire_sense=dut.four_wire_sense,
                return_channel="F2",
            )

            if coupon:
                short_r = short_cal.series_resistance_ohms(four_wire_sense=dut.four_wire_sense)
                max_r = 0.005 if dut.four_wire_sense else (
                    2 * CAL_COB_SHUNT_OHMS + CAL_COB_KELVIN_STAR_OHMS
                    + CAL_COB_MB_FORCE_LOOP_OHMS + CAL_COB_CABLE_ALLOWANCE_OHMS
                )
                if not 0 <= short_r <= max_r:
                    raise SafetyError(f"cal_cob SHORT measured {short_r:g} ohm (limit {max_r:g} ohm)")

        if coupon:
            setup(dut_step)
        elif args.deembed and live_silicon:
            _confirm_silicon_sweep_cabling(board, bench, dut)
        if gate_voltages is not None:
            result = runner.sweep_2d(
                dut,
                step_voltages_v=gate_voltages,
                sweep_voltages_v=voltages,
                **bias,
                step_current_limit_a=ig_lim_a,
                sweep_current_limit_a=ilim_a,
                nplc=args.nplc,
                settling_delay_s=settle_s,
                open_cal=open_cal,
                short_cal=short_cal,
            )
        else:
            result = runner.sweep_1d(
                dut,
                voltages,
                current_limit_a=ilim_a,
                nplc=args.nplc,
                settling_delay_s=settle_s,
                open_cal=open_cal,
                short_cal=short_cal,
            )
    finally:
        try:
            if owns_power:
                sequencer.safe_power_down(board)
        finally:
            _close_bench(bench)

    rendered = result.to_csv().rstrip("\n") if args.format == "csv" else result.to_json()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return rendered


_RUN: dict[str, Callable[[Board, argparse.Namespace], str]] = {
    "identify": _identify,
    "status": _status,
    "safe": lambda board, args: board.safe() or "safe",
    "power": _power,
    "reset": lambda board, args: board.reset() or "reset done",
    "clock": _clock,
    "ready": lambda board, args: "1" if board.ready() else "0",
    "ro": _ro,
    "monitors": _monitors,
    "supplies": _supplies,
    "temp": _temp,
    "hv": _hv,
    "pump": _pump,
    "xfer": _xfer,
    "reg-write": _reg_write,
    "reg-read": _reg_read,
    "cold-check": _cold_check,
    "qualify-fixture": _qualify_fixture,
    "sweep-list": _sweep_list,
}


def run_command(board: Board, args: argparse.Namespace) -> str:
    """Run one parsed command; board errors surface as :class:`~wsboard.protocol.ProtocolError`."""
    if args.command is None:
        raise ValueError("no command given")
    return _RUN[args.command](board, args)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None and not args.command_lines:
        parser.error("a COMMAND, or one or more --command options, is required")
    if args.command is not None and args.command_lines:
        parser.error("give either a COMMAND or --command options, not both")
    try:
        transport = (
            FirmwareSimTransport()
            if args.port is None
            else SerialTransport(args.port, timeout=args.timeout)
        )
    except (ImportError, RuntimeError, OSError) as error:
        print(f"wsboard: {error}", file=sys.stderr)
        return 2
    commands = args.command_lines if args.command_lines else [None]
    with transport:
        try:
            board = Board(transport)
            for line in commands:
                if line is not None:
                    print(f"$ {line}", flush=True)
                    print(
                        run_command(board, parser.parse_args(shlex.split(line))),
                        flush=True,
                    )
                else:
                    print(run_command(board, args))
        except _CheckFailedOutput as failed:
            print(failed.rendered, flush=True)
            return 1
        except ProtocolError as error:
            print(str(error), file=sys.stderr)
            return 1
        except (ProtocolViolation, TransportError, SafetyError, ValueError, KeyError, OSError) as error:
            print(f"wsboard: {error}", file=sys.stderr)
            return 1
    return 0
