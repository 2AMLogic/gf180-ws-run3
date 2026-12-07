# SPDX-License-Identifier: Apache-2.0
"""cocotb testbench for ``src/cbcm_drive.sv``, the shared CBCM clock generator.

Run it from the repository root with ``make cbcm-drive-test``, or from this
directory with ``python3 cbcm_drive_tb.py``. ``SIM`` picks the simulator
(``icarus`` by default, ``verilator`` also works). The script exits non-zero
when a test fails, so the results file does not need to be checked afterwards.
"""

import os
import random
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer
from cocotb_tools.runner import get_runner

hdl_toplevel = "cbcm_drive"
sim = os.getenv("SIM", "icarus")

CLK_PERIOD_NS = 40  # 25 MHz die clock, CLOCK_PERIOD in librelane/config.yaml

REG_CTRL = 0x00
REG_DIV0 = 0x01
REG_DIV1 = 0x02
REG_DEAD = 0x03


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


async def write_div(dut, div):
    await reg_write(dut, REG_DIV0, div & 0xFF)
    await reg_write(dut, REG_DIV1, (div >> 8) & 0xFF)


async def reset(dut):
    """Hold RST_N low for four CLK cycles, then release it."""
    dut.addr.value = 0
    dut.wdata.value = 0
    dut.we.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 4)
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)


async def boot(dut):
    """Start the 25 MHz CLK and reset cbcm_drive."""
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, "ns").start())
    await reset(dut)


async def monitor_non_overlap(dut, samples):
    """Sample (phi1, phi2) after every CLK edge and mid-cycle; fail immediately on overlap."""
    while True:
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        p1 = int(dut.phi1.value)
        p2 = int(dut.phi2.value)
        assert (p1 & p2) == 0, (
            f"non-overlap violation after CLK edge: phi1={p1}, phi2={p2}"
        )
        samples.append((p1, p2))
        await Timer(CLK_PERIOD_NS // 2, "ns")
        p1_mid = int(dut.phi1.value)
        p2_mid = int(dut.phi2.value)
        assert (p1_mid & p2_mid) == 0, (
            f"non-overlap violation mid-cycle: phi1={p1_mid}, phi2={p2_mid}"
        )


def analyze_waveform(samples):
    """Extract phi1/phi2 periods, high widths and dead-time gaps (in CLK cycles) from samples."""
    phi1_rises = [
        i
        for i in range(1, len(samples))
        if samples[i][0] == 1 and samples[i - 1][0] == 0
    ]
    phi2_rises = [
        i
        for i in range(1, len(samples))
        if samples[i][1] == 1 and samples[i - 1][1] == 0
    ]

    phi1_periods = [
        phi1_rises[j] - phi1_rises[j - 1] for j in range(1, len(phi1_rises))
    ]
    phi2_periods = [
        phi2_rises[j] - phi2_rises[j - 1] for j in range(1, len(phi2_rises))
    ]

    # Run-length encode contiguous states (0=dead, 1=phi1, 2=phi2)
    runs = []
    for p1, p2 in samples:
        state = 1 if p1 else (2 if p2 else 0)
        if runs and runs[-1][0] == state:
            runs[-1] = (state, runs[-1][1] + 1)
        else:
            runs.append((state, 1))

    # Drop leading and trailing partial runs
    interior = runs[1:-1] if len(runs) > 2 else []
    phi1_highs = [length for st, length in interior if st == 1]
    phi2_highs = [length for st, length in interior if st == 2]
    dead_gaps = [length for st, length in interior if st == 0]
    return phi1_periods, phi2_periods, phi1_highs, phi2_highs, dead_gaps


@cocotb.test()
async def test_reset_readback_and_disabled_low(dut):
    """Reset defaults read back, unknown addresses return 0x00, and disabled outputs stay low."""
    await boot(dut)

    assert int(dut.phi1.value) == 0
    assert int(dut.phi2.value) == 0
    assert await reg_read(dut, REG_CTRL) == 0x00
    assert await reg_read(dut, REG_DIV0) == 0x02
    assert await reg_read(dut, REG_DIV1) == 0x00
    assert await reg_read(dut, REG_DEAD) == 0x01

    # Upper bits of CTRL are ignored on write and read back 0
    await reg_write(dut, REG_CTRL, 0xFE)
    assert await reg_read(dut, REG_CTRL) == 0x00

    # Unknown addresses ignore writes and return 0x00
    for addr in (0x04, 0x1F, 0x7F):
        await reg_write(dut, addr, 0xFF)
        assert await reg_read(dut, addr) == 0x00

    # While disabled (EN = 0), outputs stay low across divider/dead-time writes
    samples = []
    mon = cocotb.start_soon(monitor_non_overlap(dut, samples))
    for div, dead in ((2, 1), (8, 3), (300, 12)):
        await write_div(dut, div)
        await reg_write(dut, REG_DEAD, dead)
        assert (await reg_read(dut, REG_DIV0)) == (div & 0xFF)
        assert (await reg_read(dut, REG_DIV1)) == ((div >> 8) & 0xFF)
        assert (await reg_read(dut, REG_DEAD)) == dead
        await ClockCycles(dut.clk, 20)
    mon.cancel()

    assert samples and all(p1 == 0 and p2 == 0 for p1, p2 in samples)


@cocotb.test()
async def test_periods_and_dead_times(dut):
    """Measured periods, pulse widths and dead-time gaps match programmed values with zero overlap."""
    await boot(dut)

    configs = [
        (2, 1),  # fastest: 4 CLK period (6.25 MHz), 1 CLK high, 1 CLK dead
        (4, 1),  # 8 CLK period (3.125 MHz), 3 CLK high, 1 CLK dead
        (5, 2),  # 10 CLK period (2.5 MHz), 3 CLK high, 2 CLK dead
        (8, 1),  # 16 CLK period (1.5625 MHz), 7 CLK high, 1 CLK dead
        (
            8,
            3,
        ),  # 16 CLK period (1.5625 MHz), 5 CLK high, 3 CLK dead (dead-time sweep at fixed f)
        (16, 4),  # 32 CLK period (781.25 kHz), 12 CLK high, 4 CLK dead
        (
            260,
            5,
        ),  # 16-bit divider (DIV1 = 0x01, DIV0 = 0x04): 520 CLK period, 255 high, 5 dead
    ]

    for div, dead in configs:
        await reg_write(dut, REG_CTRL, 0x00)
        await ClockCycles(dut.clk, 2)
        assert int(dut.phi1.value) == 0 and int(dut.phi2.value) == 0

        await write_div(dut, div)
        await reg_write(dut, REG_DEAD, dead)

        samples = []
        mon = cocotb.start_soon(monitor_non_overlap(dut, samples))
        await reg_write(dut, REG_CTRL, 0x01)
        assert await reg_read(dut, REG_CTRL) == 0x01

        expected_period = 2 * div
        expected_high = div - dead
        await ClockCycles(dut.clk, 4 * expected_period + dead + 4)
        mon.cancel()

        p1_per, p2_per, p1_hi, p2_hi, gaps = analyze_waveform(samples)
        assert len(p1_per) >= 3 and len(p2_per) >= 3, (
            f"too few cycles observed for div={div}"
        )
        assert all(p == expected_period for p in p1_per), (
            f"div={div}, dead={dead}: phi1 periods {p1_per} != {expected_period}"
        )
        assert all(p == expected_period for p in p2_per), (
            f"div={div}, dead={dead}: phi2 periods {p2_per} != {expected_period}"
        )
        assert all(h == expected_high for h in p1_hi), (
            f"div={div}, dead={dead}: phi1 highs {p1_hi} != {expected_high}"
        )
        assert all(h == expected_high for h in p2_hi), (
            f"div={div}, dead={dead}: phi2 highs {p2_hi} != {expected_high}"
        )
        assert all(g == dead for g in gaps), (
            f"div={div}, dead={dead}: dead gaps {gaps} != {dead}"
        )


@cocotb.test()
async def test_clamped_edge_configurations(dut):
    """DEAD=0 clamps to 1 CLK dead time, and DIV<=DEAD clamps to DEAD+1 without overlap."""
    await boot(dut)

    # (programmed_div, programmed_dead) -> (eff_div, eff_dead)
    cases = [
        (4, 0, 4, 1),  # DEAD = 0 -> eff_dead = 1, period = 8
        (0, 0, 2, 1),  # DIV = 0, DEAD = 0 -> eff_dead = 1, eff_div = 2, period = 4
        (
            3,
            5,
            6,
            5,
        ),  # DIV <= DEAD -> eff_dead = 5, eff_div = 6 (high = 1), period = 12
    ]

    for div, dead, eff_div, eff_dead in cases:
        await reg_write(dut, REG_CTRL, 0x00)
        await ClockCycles(dut.clk, 2)
        await write_div(dut, div)
        await reg_write(dut, REG_DEAD, dead)

        samples = []
        mon = cocotb.start_soon(monitor_non_overlap(dut, samples))
        await reg_write(dut, REG_CTRL, 0x01)
        await ClockCycles(dut.clk, 4 * (2 * eff_div) + eff_dead + 4)
        mon.cancel()

        p1_per, p2_per, p1_hi, p2_hi, gaps = analyze_waveform(samples)
        assert p1_per and all(p == 2 * eff_div for p in p1_per)
        assert p2_per and all(p == 2 * eff_div for p in p2_per)
        assert p1_hi and all(h == eff_div - eff_dead for h in p1_hi)
        assert p2_hi and all(h == eff_div - eff_dead for h in p2_hi)
        assert gaps and all(g == eff_dead for g in gaps)


@cocotb.test()
async def test_mid_run_divider_dead_and_enable_changes(dut):
    """Changing DIV, DEAD and EN mid-run never overlaps phi1 & phi2 and converges to new period."""
    await boot(dut)

    all_samples = []
    mon = cocotb.start_soon(monitor_non_overlap(dut, all_samples))

    # Start at DIV=8, DEAD=2 (period = 16 CLK)
    await write_div(dut, 8)
    await reg_write(dut, REG_DEAD, 2)
    await reg_write(dut, REG_CTRL, 0x01)
    await ClockCycles(dut.clk, 21)

    # Mutate DIV and DEAD mid-run across different phases of the cycle
    for new_div, new_dead, wait_cyc in ((3, 1, 7), (10, 4, 13), (5, 2, 11), (6, 1, 9)):
        await reg_write(dut, REG_DIV0, new_div & 0xFF)
        await ClockCycles(dut.clk, 1)
        await reg_write(dut, REG_DEAD, new_dead)
        await ClockCycles(dut.clk, wait_cyc)

    # Settle on DIV=6, DEAD=2 (period = 12 CLK, high = 4, dead = 2) and measure steady state
    await write_div(dut, 6)
    await reg_write(dut, REG_DEAD, 2)
    await ClockCycles(dut.clk, 20)  # let current cycle finish

    steady = []
    steady_mon = cocotb.start_soon(monitor_non_overlap(dut, steady))
    await ClockCycles(dut.clk, 60)
    steady_mon.cancel()

    p1_per, p2_per, p1_hi, p2_hi, gaps = analyze_waveform(steady)
    assert p1_per and all(p == 12 for p in p1_per)
    assert p2_per and all(p == 12 for p in p2_per)
    assert p1_hi and all(h == 4 for h in p1_hi)
    assert p2_hi and all(h == 4 for h in p2_hi)
    assert gaps and all(g == 2 for g in gaps)

    # Disable mid-PHI1: wait until phi1 == 1, then write EN = 0 and verify immediate low output
    for _ in range(30):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if int(dut.phi1.value) == 1:
            break
    assert int(dut.phi1.value) == 1
    await reg_write(dut, REG_CTRL, 0x00)
    assert int(dut.phi1.value) == 0 and int(dut.phi2.value) == 0
    for _ in range(16):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        assert int(dut.phi1.value) == 0 and int(dut.phi2.value) == 0

    # Re-enable, wait until phi2 == 1, then disable mid-PHI2
    await reg_write(dut, REG_CTRL, 0x01)
    for _ in range(30):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if int(dut.phi2.value) == 1:
            break
    assert int(dut.phi2.value) == 1
    await reg_write(dut, REG_CTRL, 0x00)
    assert int(dut.phi1.value) == 0 and int(dut.phi2.value) == 0

    # Random cycle-by-cycle fuzz of CTRL, DIV0, DIV1, DEAD: phi1 & phi2 must NEVER be 1
    rng = random.Random(17)
    for _ in range(300):
        addr = rng.choice((REG_CTRL, REG_DIV0, REG_DIV1, REG_DEAD))
        val = rng.randrange(256)
        await reg_write(dut, addr, val)

    # Final disable leaves both outputs strictly low
    await reg_write(dut, REG_CTRL, 0x00)
    await ClockCycles(dut.clk, 10)
    assert int(dut.phi1.value) == 0 and int(dut.phi2.value) == 0

    mon.cancel()


def cbcm_drive_runner():
    proj_path = Path(__file__).resolve().parent

    sources = [
        proj_path / "timescale.sv",
        proj_path / "../src/cbcm_drive.sv",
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
        test_module="cbcm_drive_tb",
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
    results_xml = cbcm_drive_runner()
    try:
        failed = failed_tests(results_xml)
    except FileNotFoundError:
        sys.exit(f"cbcm_drive tests wrote no results file at {results_xml}")
    if failed:
        sys.exit(
            f"cbcm_drive tests failed: {', '.join(failed)} (results in {results_xml})"
        )
    print(f"All cbcm_drive tests passed (results in {results_xml})")
