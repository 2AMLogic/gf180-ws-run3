# SPDX-License-Identifier: Apache-2.0
"""cocotb testbench for ``src/sel_reg.sv``, the select register.

Run it from the repository root with ``make sel-reg-test``, or from this
directory with ``python3 sel_reg_tb.py``. ``SIM`` picks the simulator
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
from cocotb.utils import get_sim_time
from cocotb_tools.runner import get_runner

hdl_toplevel = "sel_reg"
sim = os.getenv("SIM", "icarus")

CLK_PERIOD_NS = 40  # the 25 MHz die clock, CLOCK_PERIOD in librelane/config.yaml
FASTEST_SCLK = 8  # SPI_SCLK period in CLK cycles, the fastest the RTL header allows
SETTLE_CYCLES = 3  # CLK cycles after which an edge at a pad has been recognized

SEL0 = 0x00
SEL1 = 0x01


def write_cmd(addr):
    return 0x80 | addr


def read_cmd(addr):
    return addr


def byte_bits(*bytes_):
    """The bits of ``bytes_`` as the host sends them, MSB first."""
    return [(byte >> i) & 1 for byte in bytes_ for i in range(7, -1, -1)]


def to_byte(bits):
    assert None not in bits, "MISO was high-Z where the host samples it"
    return int("".join(str(bit) for bit in bits), 2)


def outputs(dut):
    """The 13 committed outputs as (RO_READ, RO_EN, MEAS_EN, ADDR[9:0])."""
    return (
        int(dut.ro_read_o.value),
        int(dut.ro_en_o.value),
        int(dut.meas_en_o.value),
        int(dut.addr_o.value),
    )


def miso_pad(dut):
    """The MISO pad: None while it is high-Z."""
    return int(dut.miso_o.value) if str(dut.miso_oe.value) == "1" else None


def selected(sel0, sel1):
    """The outputs that a SEL0 = ``sel0`` write followed by a SEL1 = ``sel1`` write commits.

    SEL1 bit 4 is RO_READ, bit 3 is RO_EN, bit 2 is MEAS_EN and bits 1:0 are
    ADDR[9:8].
    """
    return (
        (sel1 >> 4) & 1,
        (sel1 >> 3) & 1,
        (sel1 >> 2) & 1,
        ((sel1 & 0x3) << 8) | sel0,
    )


class Frame:
    """What the bus carried during one CS_N_SEL-low frame."""

    def __init__(self):
        self.rise_times = []  # sim time in ns of each SPI_SCLK rising edge
        self.miso = []  # MISO at each rising edge
        self.miso_early = []  # MISO 3 CLK cycles after each falling edge from the 8th on
        self.miso_after_cs_fall = None  # MISO 3 CLK cycles after CS_N_SEL fell
        self.miso_after_cs_rise = None  # MISO 3 CLK cycles after CS_N_SEL rose

    def data_byte(self):
        return to_byte(self.miso[8:16])


class SerialHost:
    """Mode-0 (CPOL = 0, CPHA = 0) host for the serial bus.

    Every SPI_SCLK edge of a frame sits ``phase`` nanoseconds after a CLK
    rising edge. With a period of a whole number of CLK cycles the edges keep
    that one offset to the clock through the whole frame.
    """

    def __init__(self, dut, sclk_cycles=FASTEST_SCLK, phase_ns=17):
        assert sclk_cycles >= FASTEST_SCLK, (
            "the RTL header allows SPI_SCLK up to CLK / 8"
        )
        assert 0 < phase_ns < CLK_PERIOD_NS
        self.dut = dut
        self.half_period = sclk_cycles * CLK_PERIOD_NS // 2
        self.phase = phase_ns

    async def xfer(
        self, cmd, data, rising_edges=16, cs_in_high_phase=False, extra_mosi=()
    ):
        """Clock one frame and return it.

        ``rising_edges`` below 16 cuts the frame short: CS_N_SEL rises after
        that many rising edges, right after the last one with
        ``cs_in_high_phase`` and after the following falling edge otherwise.
        ``extra_mosi`` are MOSI bits clocked out after the 16th rising edge.
        """
        dut = self.dut
        settle = SETTLE_CYCLES * CLK_PERIOD_NS + 1
        bits = byte_bits(cmd, data) + list(extra_mosi)
        count = len(bits) if extra_mosi else rising_edges
        assert 0 <= count <= len(bits)

        frame = Frame()
        await RisingEdge(dut.clk)
        await Timer(self.phase, "ns")
        dut.spi_cs_n.value = 0
        await Timer(settle, "ns")
        frame.miso_after_cs_fall = miso_pad(dut)
        await Timer(self.half_period - settle, "ns")
        dut.spi_mosi.value = bits[0]
        for i in range(count):
            dut.spi_sclk.value = 1
            frame.rise_times.append(get_sim_time("ns"))
            await Timer(1, "ns")
            frame.miso.append(miso_pad(dut))
            await Timer(self.half_period - 1, "ns")
            if i == count - 1 and cs_in_high_phase:
                break
            dut.spi_sclk.value = 0
            if i >= 7:
                await Timer(settle, "ns")
                frame.miso_early.append(miso_pad(dut))
                await Timer(self.half_period - settle, "ns")
            else:
                await Timer(self.half_period, "ns")
            if i + 1 < len(bits):
                dut.spi_mosi.value = bits[i + 1]
        dut.spi_sclk.value = 0
        dut.spi_cs_n.value = 1
        await Timer(settle, "ns")
        frame.miso_after_cs_rise = miso_pad(dut)
        await Timer(self.half_period - settle, "ns")
        return frame


async def reset(dut):
    """Hold RST_N low for a few CLK cycles with the bus idle, then release it."""
    dut.spi_cs_n.value = 1
    dut.spi_sclk.value = 0
    dut.spi_mosi.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 4)
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, SETTLE_CYCLES + 1)


async def boot(dut, sclk_cycles=FASTEST_SCLK, phase_ns=17):
    """Start the clock, then reset the block and hand back a host."""
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, "ns").start())
    return await rearm(dut, sclk_cycles, phase_ns)


async def rearm(dut, sclk_cycles=FASTEST_SCLK, phase_ns=17):
    """Reset the block and hand back a host."""
    await reset(dut)
    return SerialHost(dut, sclk_cycles, phase_ns)


def check_output_enable(frame):
    """MISO is driven within 3 CLK cycles of CS_N_SEL falling and released
    within 3 of it rising."""
    assert frame.miso_after_cs_fall == 0
    assert frame.miso_after_cs_rise is None


def check_read(frame, value):
    """A read frame: MISO is 0 during the command byte, then shifts ``value`` out."""
    check_output_enable(frame)
    assert frame.miso[:8] == [0] * 8
    assert frame.data_byte() == value
    bits = byte_bits(value)
    expected = bits + [bits[-1]]
    assert frame.miso_early == expected, (
        "MISO was not valid 3 CLK after the falling edge"
    )


def check_write(frame):
    """A write frame: MISO stays 0."""
    check_output_enable(frame)
    assert frame.miso == [0] * 16


async def write_both(host, sel0, sel1):
    await host.xfer(write_cmd(SEL0), sel0)
    await host.xfer(write_cmd(SEL1), sel1)
    assert outputs(host.dut) == selected(sel0, sel1)


async def sample_outputs(dut, samples):
    """Record (time, outputs) after every CLK rising edge until killed."""
    while True:
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        samples.append((get_sim_time("ns"), outputs(dut)))


@cocotb.test()
async def test_reset(dut):
    """After RST_N the outputs are zero and MISO is high-Z while CS_N_SEL is high."""
    host = await boot(dut)
    assert outputs(dut) == (0, 0, 0, 0)
    assert miso_pad(dut) is None
    assert dut.miso_o.value == 0

    for _ in range(40):
        dut.spi_sclk.value = 1
        await Timer(100, "ns")
        dut.spi_sclk.value = 0
        await Timer(100, "ns")
    assert outputs(dut) == (0, 0, 0, 0)
    assert miso_pad(dut) is None

    check_read(await host.xfer(read_cmd(SEL0), 0x00), 0x00)
    check_read(await host.xfer(read_cmd(SEL1), 0x00), 0x00)


@cocotb.test()
async def test_write_and_readback(dut):
    """SEL0 is a shadow, a SEL1 write commits both, readback shows the commit."""
    host = await boot(dut)

    # A SEL0 write loads the shadow only; readback shows the commit, not the shadow
    check_write(await host.xfer(write_cmd(SEL0), 0xA5))
    assert outputs(dut) == (0, 0, 0, 0)
    check_read(await host.xfer(read_cmd(SEL0), 0x00), 0x00)
    check_read(await host.xfer(read_cmd(SEL1), 0x00), 0x00)

    # A SEL1 write commits the shadow and the upper bits together:
    # 0x05 = RO_READ 0, RO_EN 0, MEAS_EN 1, ADDR[9:8] 01
    check_write(await host.xfer(write_cmd(SEL1), 0x05))
    assert outputs(dut) == (0, 0, 1, 0x1A5)
    check_read(await host.xfer(read_cmd(SEL0), 0x00), 0xA5)
    check_read(await host.xfer(read_cmd(SEL1), 0x00), 0x05)

    # SEL1 bits 7:5 are ignored on write and read as 0
    check_write(await host.xfer(write_cmd(SEL1), 0xE5))
    assert outputs(dut) == (0, 0, 1, 0x1A5)
    check_read(await host.xfer(read_cmd(SEL1), 0x00), 0x05)
    check_write(await host.xfer(write_cmd(SEL1), 0xE2))
    assert outputs(dut) == (0, 0, 0, 0x2A5)
    check_read(await host.xfer(read_cmd(SEL1), 0x00), 0x02)
    check_read(await host.xfer(read_cmd(SEL0), 0x00), 0xA5)

    # A SEL0 write after a commit moves nothing until the next SEL1 write
    check_write(await host.xfer(write_cmd(SEL0), 0x3C))
    assert outputs(dut) == (0, 0, 0, 0x2A5)
    check_read(await host.xfer(read_cmd(SEL0), 0x00), 0xA5)
    check_write(await host.xfer(write_cmd(SEL1), 0x08))
    assert outputs(dut) == (0, 1, 0, 0x03C)

    # A SEL1 write alone commits the shadow that is still standing
    check_write(await host.xfer(write_cmd(SEL1), 0x00))
    assert outputs(dut) == (0, 0, 0, 0x03C)

    rng = random.Random(0)
    for _ in range(16):
        sel0, sel1 = rng.randrange(256), rng.randrange(256)
        await write_both(host, sel0, sel1)
        check_read(await host.xfer(read_cmd(SEL0), 0x00), sel0)
        check_read(await host.xfer(read_cmd(SEL1), 0x00), sel1 & 0x1F)


@cocotb.test()
async def test_receiver_mode(dut):
    """RO_READ is SEL1 bit 4: 0 after reset, and independent of RO_EN."""
    host = await boot(dut)
    assert dut.ro_read_o.value == 0

    # Every value of SEL1 bits 4:0 commits and reads back bit for bit
    for sel1 in range(32):
        await write_both(host, 0x5A, sel1)
        assert outputs(dut) == selected(0x5A, sel1)
        check_read(await host.xfer(read_cmd(SEL1), 0x00), sel1)

    # RO_EN starts the oscillator in either mode: each of the two bits moves
    # while the other keeps its value
    for sel1 in (0x00, 0x10, 0x18, 0x08, 0x00):
        check_write(await host.xfer(write_cmd(SEL1), sel1))
        assert outputs(dut) == selected(0x5A, sel1)


@cocotb.test()
async def test_atomic_update(dut):
    """The 13 outputs move together, once, on the CLK edge that commits the SEL1 write."""
    host = await boot(dut)
    await write_both(host, 0x11, 0x05)
    old = outputs(dut)
    assert old == (0, 0, 1, 0x111)

    samples = []
    monitor = cocotb.start_soon(sample_outputs(dut, samples))
    sel0_frame = await host.xfer(write_cmd(SEL0), 0x2A)
    sel1_frame = await host.xfer(write_cmd(SEL1), 0x1C)
    await ClockCycles(dut.clk, 4)
    monitor.kill()
    new = selected(0x2A, 0x1C)
    assert new == (1, 1, 1, 0x02A)

    values = [sample[1] for sample in samples]
    assert values and set(values) <= {old, new}, (
        "a sample shows a mix of old and new bits"
    )
    changes = [i for i in range(1, len(values)) if values[i] != values[i - 1]]
    assert len(changes) == 1, f"the outputs moved {len(changes)} times, expected once"
    assert values[0] == old and values[-1] == new

    # The one move is the CLK edge that recognizes the 16th rising edge of the SEL1 frame
    t_commit = samples[changes[0]][0]
    t_16th = sel1_frame.rise_times[15]
    assert sel0_frame.rise_times[15] < t_commit
    assert t_16th < t_commit <= t_16th + SETTLE_CYCLES * CLK_PERIOD_NS + 1


@cocotb.test()
async def test_aborted_frame(dut):
    """CS_N_SEL rising before the 16th rising edge changes neither shadow nor outputs."""
    host = await boot(dut)
    await write_both(host, 0x5A, 0x00)
    standing = outputs(dut)
    assert standing == (0, 0, 0, 0x05A)

    for rising_edges in range(0, 16):
        for cs_in_high_phase in (False, True):
            # Either frame would move every output bit, or the shadow
            await host.xfer(write_cmd(SEL1), 0x1F, rising_edges, cs_in_high_phase)
            assert outputs(dut) == standing
            await host.xfer(write_cmd(SEL0), 0xA5, rising_edges, cs_in_high_phase)
            assert outputs(dut) == standing

    # The shadow came through untouched
    check_read(await host.xfer(read_cmd(SEL0), 0x00), 0x5A)
    check_write(await host.xfer(write_cmd(SEL1), 0x1F))
    assert outputs(dut) == (1, 1, 1, 0x35A)

    # Two frames in one CS_N_SEL-low period: the first commits once, the rest is ignored
    await host.xfer(write_cmd(SEL0), 0x77, extra_mosi=byte_bits(write_cmd(SEL1), 0x02))
    assert outputs(dut) == (1, 1, 1, 0x35A)
    check_read(await host.xfer(read_cmd(SEL0), 0x00), 0x5A)
    check_write(await host.xfer(write_cmd(SEL1), 0x02))
    assert outputs(dut) == (0, 0, 0, 0x277)


@cocotb.test()
async def test_unknown_address(dut):
    """An unknown address: the write is ignored and a read returns 0x00."""
    host = await boot(dut)
    await write_both(host, 0xA5, 0x0A)
    standing = outputs(dut)
    assert standing == (0, 1, 0, 0x2A5)

    for addr in (0x02, 0x3F, 0x7F):
        check_write(await host.xfer(write_cmd(addr), 0xFF))
        assert outputs(dut) == standing
        check_read(await host.xfer(read_cmd(addr), 0x00), 0x00)

    # The shadow came through untouched
    check_write(await host.xfer(write_cmd(SEL1), 0x05))
    assert outputs(dut) == (0, 0, 1, 0x1A5)


@cocotb.test()
async def test_frames_while_unselected(dut):
    """A frame that arrives with CS_N_SEL high changes nothing and MISO stays high-Z."""
    host = await boot(dut)
    await write_both(host, 0x5A, 0x03)
    standing = outputs(dut)
    assert standing == (0, 0, 0, 0x35A)

    for value in byte_bits(write_cmd(SEL1), 0x1C):
        dut.spi_mosi.value = value
        dut.spi_sclk.value = 1
        await Timer(host.half_period, "ns")
        assert miso_pad(dut) is None
        dut.spi_sclk.value = 0
        await Timer(host.half_period, "ns")
    await ClockCycles(dut.clk, SETTLE_CYCLES + 1)
    assert outputs(dut) == standing
    assert dut.miso_o.value == 0

    # Nor did the shadow
    check_write(await host.xfer(write_cmd(SEL1), 0x1C))
    assert outputs(dut) == (1, 1, 1, 0x05A)


@cocotb.test()
async def test_fastest_sclk_across_clock_phases(dut):
    """Writes and reads work at CLK / 8 for every offset of SPI_SCLK to CLK."""
    rng = random.Random(1)
    await boot(dut)
    for phase_ns in range(1, CLK_PERIOD_NS, 2):
        host = await rearm(dut, phase_ns=phase_ns)
        sel0, sel1 = rng.randrange(256), rng.randrange(256)
        await write_both(host, sel0, sel1)
        check_read(await host.xfer(read_cmd(SEL0), 0x00), sel0)
        check_read(await host.xfer(read_cmd(SEL1), 0x00), sel1 & 0x1F)


@cocotb.test()
async def test_slower_sclk(dut):
    """A slower SPI_SCLK works as well."""
    host = await boot(dut, sclk_cycles=40, phase_ns=3)
    await write_both(host, 0xC7, 0x1E)
    check_read(await host.xfer(read_cmd(SEL0), 0x00), 0xC7)
    check_read(await host.xfer(read_cmd(SEL1), 0x00), 0x1E)


def sel_reg_runner():
    proj_path = Path(__file__).resolve().parent

    # The timescale file comes first: its directive covers the modules after it
    sources = [
        proj_path / "timescale.sv",
        proj_path / "../src/sel_reg.sv",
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
        test_module="sel_reg_tb",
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
    results_xml = sel_reg_runner()
    try:
        failed = failed_tests(results_xml)
    except FileNotFoundError:
        sys.exit(f"sel_reg tests wrote no results file at {results_xml}")
    if failed:
        sys.exit(
            f"sel_reg tests failed: {', '.join(failed)} (results in {results_xml})"
        )
    print(f"All sel_reg tests passed (results in {results_xml})")
