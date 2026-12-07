# SPDX-License-Identifier: Apache-2.0
"""cocotb testbench for ``src/freq_counter.sv``, the shared frequency counter.

Run it from the repository root with ``make freq-counter-test``, or from this
directory with ``python3 freq_counter_tb.py``. ``SIM`` picks the simulator
(``icarus`` by default, ``verilator`` also works). The script exits non-zero
when a test fails, so the results file does not need to be checked afterwards.
"""

import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer
from cocotb_tools.runner import get_runner

hdl_toplevel = "freq_counter"
sim = os.getenv("SIM", "icarus")

CLK_PERIOD_NS = 40  # 25 MHz die clock, CLOCK_PERIOD in librelane/config.yaml
N_IN = 8

REG_CTRL = 0x00
REG_STATUS = 0x01
REG_IN_SEL = 0x02
REG_GATE0 = 0x03
REG_GATE1 = 0x04
REG_GATE2 = 0x05
REG_GATE3 = 0x06
REG_COUNT0 = 0x07
REG_COUNT1 = 0x08
REG_COUNT2 = 0x09
REG_COUNT3 = 0x0A

STATUS_DONE = 1 << 0
STATUS_BUSY = 1 << 1
STATUS_OVF = 1 << 2


async def reg_write(dut, addr, data):
    """Write one byte to the synchronous register port in the CLK domain."""
    dut.addr.value = addr & 0x7F
    dut.wdata.value = data & 0xFF
    dut.we.value = 1
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    dut.we.value = 0


async def reg_read(dut, addr):
    """Read one byte from the combinational readback port."""
    dut.we.value = 0
    dut.addr.value = addr & 0x7F
    await Timer(1, "ns")
    return int(dut.rdata.value)


async def write_gate(dut, gate_cycles):
    """Write a 32-bit gate length (in CLK cycles) one byte at a time."""
    await reg_write(dut, REG_GATE0, (gate_cycles >> 0) & 0xFF)
    await reg_write(dut, REG_GATE1, (gate_cycles >> 8) & 0xFF)
    await reg_write(dut, REG_GATE2, (gate_cycles >> 16) & 0xFF)
    await reg_write(dut, REG_GATE3, (gate_cycles >> 24) & 0xFF)


async def read_gate(dut):
    """Read back the 32-bit gate length one byte at a time."""
    b0 = await reg_read(dut, REG_GATE0)
    b1 = await reg_read(dut, REG_GATE1)
    b2 = await reg_read(dut, REG_GATE2)
    b3 = await reg_read(dut, REG_GATE3)
    return b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)


async def read_count(dut):
    """Read back the latched 32-bit edge count one byte at a time."""
    b0 = await reg_read(dut, REG_COUNT0)
    b1 = await reg_read(dut, REG_COUNT1)
    b2 = await reg_read(dut, REG_COUNT2)
    b3 = await reg_read(dut, REG_COUNT3)
    return b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)


async def reset(dut):
    """Assert RST_N low for four CLK cycles, then release it."""
    dut.addr.value = 0
    dut.wdata.value = 0
    dut.we.value = 0
    dut.osc_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 4)
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 3)


async def boot(dut):
    """Start the 25 MHz CLK and reset the frequency counter."""
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, "ns").start())
    await reset(dut)


async def drive_osc_bit(dut, idx, half_period_ps, state_box, phase_ps=0):
    """Toggle bit ``idx`` of ``dut.osc_in`` asynchronously with picosecond period.

    ``state_box`` is a shared one-element list ``[int]`` so multiple coroutines
    waking at the exact same simulation picosecond do not clobber each other's
    pending VPI writes when reading ``dut.osc_in.value``.
    """
    if phase_ps > 0:
        await Timer(phase_ps, "ps")
    mask = 1 << idx
    while True:
        state_box[0] |= mask
        dut.osc_in.value = state_box[0]
        await Timer(half_period_ps, "ps")
        state_box[0] &= ~mask
        dut.osc_in.value = state_box[0]
        await Timer(half_period_ps, "ps")


async def wait_done(dut, max_cycles):
    """Poll until STATUS.DONE and dut.done both assert, bounded by max_cycles."""
    for _ in range(max_cycles):
        status = await reg_read(dut, REG_STATUS)
        if (status & STATUS_DONE) and int(dut.done.value) == 1:
            assert (status & STATUS_BUSY) == 0, "BUSY must clear when DONE asserts"
            return status
        await RisingEdge(dut.clk)
    raise AssertionError(
        f"freq_counter did not assert DONE within {max_cycles} CLK cycles"
    )


@cocotb.test()
async def test_reset_and_idle_no_count(dut):
    """Reset clears registers and outputs; no counting occurs while idle or on a stopped input."""
    await boot(dut)

    assert int(dut.done.value) == 0
    for addr in range(0x00, 0x0B):
        assert await reg_read(dut, addr) == 0x00, (
            f"addr 0x{addr:02x} non-zero after reset"
        )

    # Toggle inputs vigorously while idle (never issuing START): count must stay 0
    osc_box = [0]
    tasks = [
        cocotb.start_soon(
            drive_osc_bit(dut, i, 3500 + 700 * i, osc_box, phase_ps=310 * i)
        )
        for i in range(N_IN)
    ]
    await ClockCycles(dut.clk, 120)
    assert int(dut.done.value) == 0
    assert await reg_read(dut, REG_STATUS) == 0x00
    assert await read_count(dut) == 0

    for task in tasks:
        task.cancel()
    dut.osc_in.value = 0
    await ClockCycles(dut.clk, 4)

    # Gate window on a completely stopped (0 Hz) input: completes cleanly with count == 0
    await reg_write(dut, REG_IN_SEL, 3)
    await write_gate(dut, 64)
    await reg_write(dut, REG_CTRL, 0x01)
    await wait_done(dut, 100)
    assert await read_count(dut) == 0


@cocotb.test()
async def test_register_readback_and_unknown_addr(dut):
    """IN_SEL and GATE0..GATE3 read back; out-of-range IN_SEL and unknown addresses are ignored."""
    await boot(dut)

    await write_gate(dut, 0x1234_5678)
    assert await read_gate(dut) == 0x1234_5678

    for idx in range(N_IN):
        await reg_write(dut, REG_IN_SEL, idx)
        assert await reg_read(dut, REG_IN_SEL) == idx

    # Out-of-range channel writes (>= N_IN) leave the standing selection untouched
    await reg_write(dut, REG_IN_SEL, 5)
    for bad in (N_IN, N_IN + 1, 0x7F, 0xFF):
        await reg_write(dut, REG_IN_SEL, bad)
        assert await reg_read(dut, REG_IN_SEL) == 5

    # Read-only and unknown addresses ignore writes and read 0x00 (or standing status)
    for addr in (0x0B, 0x20, 0x7F):
        await reg_write(dut, addr, 0xFF)
        assert await reg_read(dut, addr) == 0x00

    # CTRL bit 0 is self-clearing and always reads 0x00
    assert await reg_read(dut, REG_CTRL) == 0x00


@cocotb.test()
async def test_each_input_selected_in_turn(dut):
    """Each of the 8 inputs is selected in turn across slow, near-CLK, cryo-RO and >200 MHz rates."""
    await boot(dut)

    # Full periods in ps spanning 1.72 MHz up to 227.3 MHz (9.1x the 25 MHz CLK):
    #   ch 0: 580,000 ps (  1.724 MHz, slow divided RO)
    #   ch 1: 160,000 ps (  6.250 MHz, CLK / 4)
    #   ch 2:  70,840 ps ( 14.116 MHz, cryo-char 9t at 1.4 V)
    #   ch 3:  40,000 ps ( 25.000 MHz, equal to CLK)
    #   ch 4:  38,908 ps ( 25.702 MHz, cryo-char 12t at 1.4 V)
    #   ch 5:  17,430 ps ( 57.372 MHz, cryo-char 9t at 3.6 V)
    #   ch 6:  12,400 ps ( 80.645 MHz, cryo-char 12t fastest corner)
    #   ch 7:   4,400 ps (227.273 MHz, fast prescaled RF oscillator)
    periods_ps = [580_000, 160_000, 70_840, 40_000, 38_908, 17_430, 12_400, 4_400]
    osc_box = [0]
    tasks = [
        cocotb.start_soon(
            drive_osc_bit(dut, idx, period // 2, osc_box, phase_ps=230 * idx + 110)
        )
        for idx, period in enumerate(periods_ps)
    ]

    gate_cycles = 250  # 10,000 ns = 10,000,000 ps gate window
    gate_time_ps = gate_cycles * CLK_PERIOD_NS * 1000
    await write_gate(dut, gate_cycles)

    for idx, period_ps in enumerate(periods_ps):
        await reg_write(dut, REG_IN_SEL, idx)
        assert await reg_read(dut, REG_IN_SEL) == idx

        await reg_write(dut, REG_CTRL, 0x01)
        # Immediately after START, DONE clears and BUSY asserts
        status_mid = await reg_read(dut, REG_STATUS)
        assert (status_mid & STATUS_DONE) == 0
        assert (status_mid & STATUS_BUSY) == STATUS_BUSY
        assert int(dut.done.value) == 0

        status_end = await wait_done(dut, gate_cycles + 30)
        assert (status_end & STATUS_OVF) == 0

        measured = await read_count(dut)
        expected = gate_time_ps / period_ps
        assert abs(measured - expected) <= 1.0, (
            f"channel {idx} (period {period_ps} ps): measured {measured}, expected {expected:.2f}"
        )

        # Hold idle while all oscillators keep running: latched count must not drift
        await ClockCycles(dut.clk, 25)
        assert await read_count(dut) == measured
        assert int(dut.done.value) == 1

    for task in tasks:
        task.cancel()


@cocotb.test()
async def test_24bit_gate_value(dut):
    """Exercise a 24-bit gate length (GATE2 != 0) and multi-byte count readback."""
    await boot(dut)

    # 0x01_0037 = 65,591 CLK cycles (GATE2 = 0x01, GATE1 = 0x00, GATE0 = 0x37):
    # requires all three bytes of a 24-bit gate register and produces a >= 17-bit count
    gate_cycles = 0x01_0037
    period_ps = 37_000  # ~27.027 MHz asynchronous input (> 25 MHz CLK)
    osc_box = [0]
    osc_task = cocotb.start_soon(
        drive_osc_bit(dut, 2, period_ps // 2, osc_box, phase_ps=370)
    )

    await reg_write(dut, REG_IN_SEL, 2)
    await write_gate(dut, gate_cycles)
    assert await reg_read(dut, REG_GATE0) == 0x37
    assert await reg_read(dut, REG_GATE1) == 0x00
    assert await reg_read(dut, REG_GATE2) == 0x01
    assert await reg_read(dut, REG_GATE3) == 0x00

    await reg_write(dut, REG_CTRL, 0x01)
    await ClockCycles(dut.clk, gate_cycles)
    await wait_done(dut, 40)

    measured = await read_count(dut)
    expected = (gate_cycles * CLK_PERIOD_NS * 1000) / period_ps
    # Expected ~70,909 (0x01_14FD), exercising COUNT2, COUNT1 and COUNT0
    assert (measured >> 16) > 0, "expected a >= 17-bit count exercising COUNT2"
    assert abs(measured - expected) <= 1.0, (
        f"24-bit gate 0x{gate_cycles:06x}: measured {measured}, expected {expected:.2f}"
    )

    osc_task.cancel()


@cocotb.test()
async def test_zero_gate_busy_lockout_and_mid_gate_reset(dut):
    """A zero gate finishes with 0; config writes while BUSY are ignored; reset aborts cleanly."""
    await boot(dut)
    osc_box = [0]
    osc_task = cocotb.start_soon(drive_osc_bit(dut, 0, 5_000, osc_box, phase_ps=120))

    # Zero-length gate completes immediately with count == 0 and DONE == 1
    await reg_write(dut, REG_IN_SEL, 0)
    await write_gate(dut, 0)
    await reg_write(dut, REG_CTRL, 0x01)
    await wait_done(dut, 10)
    assert await read_count(dut) == 0

    # Launch a gate with bit 23 set (0x80_0010), verify BUSY lockout, then reset mid-gate
    await write_gate(dut, 0x80_0010)
    assert await read_gate(dut) == 0x80_0010
    await reg_write(dut, REG_CTRL, 0x01)
    await ClockCycles(dut.clk, 10)
    status = await reg_read(dut, REG_STATUS)
    assert (status & STATUS_BUSY) == STATUS_BUSY
    assert (status & STATUS_DONE) == 0

    # Attempted writes to IN_SEL and GATE0..3 while BUSY must be ignored
    await reg_write(dut, REG_IN_SEL, 4)
    await write_gate(dut, 0x00_0005)
    assert await reg_read(dut, REG_IN_SEL) == 0
    assert await read_gate(dut) == 0x80_0010

    # Synchronous/asynchronous RST_N mid-gate aborts and returns to clean reset state
    osc_task.cancel()
    await reset(dut)
    assert int(dut.done.value) == 0
    assert await reg_read(dut, REG_STATUS) == 0x00
    assert await read_gate(dut) == 0x0000_0000
    assert await read_count(dut) == 0


@cocotb.test()
async def test_burst_oscillator_stopping_mid_gate(dut):
    """An input that emits K pulses inside the gate and stops dead (0 Hz) before gate close counts K."""
    await boot(dut)

    await reg_write(dut, REG_IN_SEL, 6)
    await write_gate(dut, 80)  # 3,200 ns gate
    await reg_write(dut, REG_CTRL, 0x01)

    # Wait past the initial synchronizer prime window (5 CLK = 200 ns), emit 73 pulses, then stop
    await ClockCycles(dut.clk, 6)
    await Timer(7, "ns")
    exact_pulses = 73
    for _ in range(exact_pulses):
        dut.osc_in.value = 1 << 6
        await Timer(4, "ns")
        dut.osc_in.value = 0
        await Timer(4, "ns")

    # Input 6 is now completely stopped (0 Hz) well before the 80-CLK gate closes
    await wait_done(dut, 100)
    assert await read_count(dut) == exact_pulses


def freq_counter_runner():
    proj_path = Path(__file__).resolve().parent

    sources = [
        proj_path / "timescale.sv",
        proj_path / "../src/freq_counter.sv",
    ]

    build_args = []
    if sim == "verilator":
        build_args = ["--timing"]

    runner = get_runner(sim)
    runner.build(
        sources=sources,
        hdl_toplevel=hdl_toplevel,
        always=True,
        build_args=build_args,
        waves=True,
    )

    return runner.test(
        hdl_toplevel=hdl_toplevel,
        test_module="freq_counter_tb",
        waves=True,
    )


def failed_tests(results_xml):
    """The names of the failed tests, or a placeholder when none was recorded."""
    cases = ET.parse(results_xml).getroot().findall(".//testcase")
    if not cases:
        return ["<no test ran>"]
    return [
        case.get("name")
        for case in cases
        if case.find("failure") is not None or case.find("error") is not None
    ]


if __name__ == "__main__":
    results_xml = freq_counter_runner()
    try:
        failed = failed_tests(results_xml)
    except FileNotFoundError:
        sys.exit(f"freq_counter tests wrote no results file at {results_xml}")
    if failed:
        sys.exit(
            f"freq_counter tests failed: {', '.join(failed)} (results in {results_xml})"
        )
    print(f"All freq_counter tests passed (results in {results_xml})")
