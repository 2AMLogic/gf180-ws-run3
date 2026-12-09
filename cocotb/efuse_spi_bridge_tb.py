# SPDX-License-Identifier: Apache-2.0
"""End-to-end cocotb testbench for `efuse_spi_bridge` + `efuse_otp_ctrl` + `efuse_otp_array` (8x8, 64-bit).

Verifies:
  1. Active-high `ctrl_rst = (~rst_n) | soft_rst` conversion and `0xE8` ID readback.
  2. MISO high-Z (`miso_oe == 0`) whenever `CS_N_EF` is high.
  3. Accidental-program protection: unarmed writes, wrong unlock nibble, and simultaneous
     `RD_REQ | PROG_REQ` never assert `prog_strobe` or blow a fuse.
  4. Initial unblown readback (`DOUT == 0`) and `REG_ADDR` 6-bit masking across the
     64-bit (`0..63`) `8x8` row/column address space.
  5. Armed program sequence (`0xA2`) blowing fuse bits across multiple rows/columns
     (`1`, `2`, `27`, `63`; `100` CLK pulse), `STATUS.BUSY` completion, and persistent
     `DOUT == 1` readback while unprogrammed neighbor bits remain `0`.
  6. `CTRL.SOFT_RST` immediately aborting an in-flight program pulse before the
     `80`-CLK blow threshold (`prog_strobe -> 0`, target fuse remains unblown `0`).
"""

from __future__ import annotations

import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer
from cocotb_tools.runner import get_runner

CLK_PERIOD_NS = 40
SCLK_CYCLES = 8

REG_ADDR = 0x00
REG_CMD = 0x01
REG_CTRL = 0x02
REG_STATUS = 0x03
REG_ID = 0x04
EFUSE_ID_8X8 = 0xE8


async def spi_xfer(
    dut,
    *,
    write: bool,
    addr: int,
    data: int = 0,
    sclk_cycles: int = SCLK_CYCLES,
) -> int:
    cmd = ((1 if write else 0) << 7) | (addr & 0x7F)
    tx_word = (cmd << 8) | (data & 0xFF)
    half_ns = (sclk_cycles * CLK_PERIOD_NS) // 2

    await RisingEdge(dut.clk)
    await Timer(12, "ns")
    dut.spi_sclk.value = 0
    dut.spi_mosi.value = (tx_word >> 15) & 1
    dut.spi_cs_n.value = 0
    await ClockCycles(dut.clk, 3)
    await Timer(12, "ns")
    assert int(dut.miso_oe.value) == 1

    rx_bits: list[int] = []
    for bit_pos in range(15, -1, -1):
        dut.spi_sclk.value = 0
        dut.spi_mosi.value = (tx_word >> bit_pos) & 1
        await Timer(half_ns, "ns")

        dut.spi_sclk.value = 1
        assert int(dut.miso_oe.value) == 1
        rx_bits.append(int(dut.miso_o.value))
        await Timer(half_ns, "ns")

    dut.spi_sclk.value = 0
    dut.spi_mosi.value = 0
    await ClockCycles(dut.clk, 4)
    dut.spi_cs_n.value = 1
    await ClockCycles(dut.clk, 4)
    assert int(dut.miso_oe.value) == 0

    rx_byte = 0
    for bit in rx_bits[8:16]:
        rx_byte = (rx_byte << 1) | bit
    return rx_byte


async def efuse_read_bit(dut, bit_addr: int) -> int:
    await spi_xfer(dut, write=True, addr=REG_ADDR, data=bit_addr)
    addr_rb = await spi_xfer(dut, write=False, addr=REG_ADDR)
    assert addr_rb == (bit_addr & 0x3F), (
        f"Expected REG_ADDR=0x{bit_addr & 0x3F:02x}, got 0x{addr_rb:02x}"
    )
    await spi_xfer(dut, write=True, addr=REG_CMD, data=0x01)  # RD_REQ (4 CLK settle)
    await ClockCycles(dut.clk, 8)
    status = await spi_xfer(dut, write=False, addr=REG_STATUS)
    assert (status & 0x02) == 0, f"Expected BUSY=0 after read, got 0x{status:02x}"
    assert (status & 0xF0) == 0, f"Expected STATUS[7:4]=0, got 0x{status:02x}"
    return status & 0x01


@cocotb.test()
async def test_efuse_spi_bridge_and_8x8_macro_flow(dut):
    dut.spi_cs_n.value = 1
    dut.spi_sclk.value = 0
    dut.spi_mosi.value = 0
    dut.rst_n.value = 0

    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, "ns").start())
    await ClockCycles(dut.clk, 6)
    assert int(dut.ctrl_rst.value) == 1
    assert int(dut.prog_strobe.value) == 0
    assert int(dut.miso_oe.value) == 0

    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 6)
    assert int(dut.ctrl_rst.value) == 0

    # 1. Verify 8x8 64-bit eFuse signature byte 0xE8 and 6-bit REG_ADDR masking
    assert (await spi_xfer(dut, write=False, addr=REG_ID)) == EFUSE_ID_8X8
    await spi_xfer(dut, write=True, addr=REG_ADDR, data=0xFF)
    assert (await spi_xfer(dut, write=False, addr=REG_ADDR)) == 0x3F

    # 2. Sampled fuse bits across the 64-bit 8x8 array (0..63) read back 0 initially
    probe_addrs = (0, 1, 2, 3, 7, 8, 27, 45, 56, 63)
    for idx in probe_addrs:
        assert (await efuse_read_bit(dut, idx)) == 0

    # 3. Verify accidental-program guards:
    #    - Unarmed 0xA2 write must not blow or assert busy
    for guard_addr in (1, 45):
        await spi_xfer(dut, write=True, addr=REG_ADDR, data=guard_addr)
        await spi_xfer(dut, write=True, addr=REG_CMD, data=0xA2)
        await ClockCycles(dut.clk, 120)
        assert (await efuse_read_bit(dut, guard_addr)) == 0

    #    - Armed but wrong key (0x02 or 0x52) or simultaneous RD_REQ (0xA3) must not blow
    await spi_xfer(dut, write=True, addr=REG_CTRL, data=0x01)  # ARM = 1
    for rejected_cmd in (0x02, 0x52, 0xA3):
        await spi_xfer(dut, write=True, addr=REG_ADDR, data=0x01)
        await spi_xfer(dut, write=True, addr=REG_CMD, data=rejected_cmd)
        await ClockCycles(dut.clk, 120)
        assert (await efuse_read_bit(dut, 1)) == 0

    # 4. Program fuse bits across multiple rows/cols (1, 2, 27, 63) with 0xA2 while armed
    blown_targets = (1, 2, 27, 63)
    for target in blown_targets:
        await spi_xfer(dut, write=True, addr=REG_ADDR, data=target)
        await spi_xfer(dut, write=True, addr=REG_CMD, data=0xA2)
        # Wait for the 100-CLK program pulse to finish
        await ClockCycles(dut.clk, 115)
        st = await spi_xfer(dut, write=False, addr=REG_STATUS)
        assert (st & 0x02) == 0, f"Expected BUSY=0 after programming bit {target}"
        assert (st & 0x04) == 0x04, f"Expected ARM=1 in STATUS=0x{st:02x}"

    # 5. Test SOFT_RST aborting an in-flight program pulse on bit 45 before 80 CLK cycles
    await spi_xfer(dut, write=True, addr=REG_ADDR, data=45)
    # Use sclk_cycles=3 (~55 CLK total frame time < 80 CLK blow threshold) to abort mid-pulse
    await spi_xfer(dut, write=True, addr=REG_CMD, data=0xA2, sclk_cycles=3)
    assert int(dut.prog_strobe.value) == 1, "Expected prog_strobe=1 right after 0xA2 commit"
    await spi_xfer(dut, write=True, addr=REG_CTRL, data=0x02, sclk_cycles=3)  # SOFT_RST=1, ARM=0
    assert int(dut.ctrl_rst.value) == 1
    assert int(dut.prog_strobe.value) == 0, "Expected SOFT_RST to drop prog_strobe immediately"
    await spi_xfer(dut, write=True, addr=REG_CTRL, data=0x00)  # release SOFT_RST
    await ClockCycles(dut.clk, 4)
    assert int(dut.ctrl_rst.value) == 0

    # 6. Verify bit map across all probed 6-bit addresses:
    #    blown_targets (1, 2, 27, 63) == 1; all others (including aborted bit 45) == 0
    for idx in probe_addrs:
        exp = 1 if idx in blown_targets else 0
        got = await efuse_read_bit(dut, idx)
        assert got == exp, f"Fuse bit {idx}: expected {exp}, got {got}"


def runner() -> None:
    proj = Path(__file__).resolve().parent
    repo = proj.parent
    build_dir = proj / "sim_build_efuse"
    build_dir.mkdir(parents=True, exist_ok=True)

    tb_wrap = build_dir / "efuse_subsys_tb_wrap.sv"
    tb_wrap.write_text(
        """// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module efuse_subsys_tb_wrap (
    input  wire clk,
    input  wire rst_n,
    input  wire spi_sclk,
    input  wire spi_mosi,
    input  wire spi_cs_n,
    output wire miso_o,
    output wire miso_oe,
    output wire ctrl_rst,
    output wire prog_strobe
);
    wire [5:0] ctrl_addr;
    wire       ctrl_prog_en;
    wire       ctrl_rd_en;
    wire       ctrl_dout;
    wire       ctrl_busy;
    wire [7:0] row_sel;
    wire [7:0] col_sel;
    wire       sense_en;
    wire       sense_out;
    wire       vprog_net;

    efuse_spi_bridge i_bridge (
        .clk          (clk),
        .rst_n        (rst_n),
        .spi_sclk     (spi_sclk),
        .spi_mosi     (spi_mosi),
        .spi_cs_n     (spi_cs_n),
        .miso_o       (miso_o),
        .miso_oe      (miso_oe),
        .ctrl_rst     (ctrl_rst),
        .ctrl_addr    (ctrl_addr),
        .ctrl_prog_en (ctrl_prog_en),
        .ctrl_rd_en   (ctrl_rd_en),
        .ctrl_dout    (ctrl_dout),
        .ctrl_busy    (ctrl_busy)
    );

    efuse_otp_ctrl i_ctrl (
        .clk         (clk),
        .rst         (ctrl_rst),
        .addr        (ctrl_addr),
        .prog_en     (ctrl_prog_en),
        .rd_en       (ctrl_rd_en),
        .sense_in    (sense_out),
        .prog_strobe (prog_strobe),
        .row_sel     (row_sel),
        .col_sel     (col_sel),
        .sense_en    (sense_en),
        .dout        (ctrl_dout),
        .busy        (ctrl_busy)
    );

    efuse_otp_array i_array (
        .VPROG       (vprog_net),
        .clk         (clk),
        .sense_en    (sense_en),
        .prog_strobe (prog_strobe),
        .row_sel     (row_sel),
        .col_sel     (col_sel),
        .sense_out   (sense_out)
    );
endmodule
`default_nettype wire
""",
        encoding="utf-8",
    )

    sim = os.getenv("SIM", "icarus")
    r = get_runner(sim)
    r.build(
        sources=[
            proj / "timescale.sv",
            repo / "src" / "spi_reg_bridge.sv",
            repo / "src" / "efuse_spi_bridge.sv",
            repo / "ip" / "efuse_otp_ctrl" / "vh" / "efuse_otp_ctrl_behav.v",
            repo / "ip" / "efuse_otp_array" / "vh" / "efuse_otp_array_behav.v",
            tb_wrap,
        ],
        hdl_toplevel="efuse_subsys_tb_wrap",
        build_dir=build_dir,
        always=True,
    )
    results_xml = r.test(
        hdl_toplevel="efuse_subsys_tb_wrap",
        test_module="efuse_spi_bridge_tb",
        build_dir=build_dir,
    )
    tree = ET.parse(results_xml)
    if list(tree.iter("failure")):
        sys.exit(1)


if __name__ == "__main__":
    runner()
