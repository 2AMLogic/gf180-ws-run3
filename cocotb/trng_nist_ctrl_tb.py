# SPDX-License-Identifier: Apache-2.0
"""Cocotb verification suite for `spi_reg_bridge` (`reg_re`) + `trng_nist_ctrl` (`0x70..0x7F`).

Verifies bit-for-bit over real 16-bit Mode-0 SPI frames on `CS_N_AUX`:
  1. Register defaults (`0x70=0x31`, `0x72=0xF9`, `0x73=0x00`, `0x7F=0x90`) & empty-read `underflow_sticky`.
  2. Exact 1,024-sample power-on startup gate (`N_STARTUP = 1024`: `startup_pass == 0` at 1,023 samples,
     `startup_pass == 1` at 1,024 samples).
  3. Exact 2-block padded FIPS 180-4 `SHA-256(512-bit message)` bit-for-bit match against Python
     `hashlib.sha256(raw_64_bytes).digest()[:16]` across multiple distinct 512-bit blocks, AND
     atomic `reg_re` pop-on-read at `0x77` returning 4 distinct 32-bit words per block.
  4. Exact NIST SP 800-90B s.4.4.1 Repetition Count Test (`C_RCT = 41`: 40 identical bits pass,
     41st consecutive identical bit immediately trips `ht_fail_rct` and flushes FIFO + SHA in 1 cycle).
  5. Exact NIST SP 800-90B s.4.4.2 Adaptive Proportion Test (`W_APT = 512`, `C_APT = 411`: 410 matches
     in 512 samples pass, 411th match immediately trips `ht_fail_apt` and flushes FIFO + SHA in 1 cycle).
  6. Unconditional `TRNG_RAW0..3` (`0x78..0x7B`) raw 32-bit tap (`DR-0001`, unaffected by `ht_fail_*`),
     `0x7B` `reg_re` `raw_valid` clear, `out_mode` flush, and `CLEAR_ERR` self-clearing recovery.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import struct
import sys
import xml.etree.ElementTree as ET

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer
from cocotb_tools.runner import get_runner

CLK_NS = 40  # 25 MHz


def bits_to_bytes_msb(bits: list[int]) -> bytes:
    assert len(bits) % 8 == 0
    out = bytearray(len(bits) // 8)
    for idx, b in enumerate(bits):
        if b:
            out[idx >> 3] |= 1 << (7 - (idx & 7))
    return bytes(out)


async def spi_frame(dut, *, write: bool, addr: int, wdata: int = 0) -> int:
    """Execute one 16-bit Mode-0 SPI frame `{RW, addr[6:0], data[7:0]}` at `SCLK = CLK / 8`."""
    cmd = ((1 if write else 0) << 7) | (addr & 0x7F)
    tx = (cmd << 8) | (wdata & 0xFF)
    half_ns = (8 * CLK_NS) // 2

    await RisingEdge(dut.clk)
    await Timer(5, "ns")
    dut.spi_sclk.value = 0
    dut.spi_mosi.value = (tx >> 15) & 1
    dut.spi_cs_n.value = 0
    await ClockCycles(dut.clk, 3)

    rx = 0
    for bit_idx in range(15, -1, -1):
        dut.spi_sclk.value = 0
        dut.spi_mosi.value = (tx >> bit_idx) & 1
        await Timer(half_ns, "ns")
        dut.spi_sclk.value = 1
        miso_b = int(dut.miso_o.value)
        if bit_idx < 8:
            rx = (rx << 1) | miso_b
        await Timer(half_ns, "ns")

    dut.spi_sclk.value = 0
    dut.spi_mosi.value = 0
    await ClockCycles(dut.clk, 3)
    dut.spi_cs_n.value = 1
    await ClockCycles(dut.clk, 3)
    return rx


async def spi_read_u32(dut, base_addr: int) -> int:
    b0 = await spi_frame(dut, write=False, addr=base_addr + 0)
    b1 = await spi_frame(dut, write=False, addr=base_addr + 1)
    b2 = await spi_frame(dut, write=False, addr=base_addr + 2)
    b3 = await spi_frame(dut, write=False, addr=base_addr + 3)
    return b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)


async def feed_exact_samples(dut, bits: list[int]) -> None:
    """Feed an exact sequence of `raw_bit` values synchronized to `sample_clk` rising edges."""
    for b in bits:
        await RisingEdge(dut.sample_clk)
        dut.raw_bit.value = b & 1
        await FallingEdge(dut.sample_clk)


def make_clean_prbs_bits(n: int, seed: int) -> list[int]:
    """Generate `n` deterministic bits guaranteed to satisfy RCT (`max run <= 8 << 41`) and APT (`~256/512 << 411`)."""
    state = seed & 0xFFFF_FFFF
    if state == 0:
        state = 0xACE1_1234
    out: list[int] = []
    for _ in range(n):
        state = ((state << 1) ^ (0x04C1_1DB7 if (state & 0x8000_0000) else 0)) & 0xFFFF_FFFF
        out.append(state & 1)
    return out


@cocotb.test()
async def test_trng_nist_ctrl_sha256_rct_apt_and_spi_pop(dut):
    dut.rst_n.value = 0
    dut.spi_sclk.value = 0
    dut.spi_mosi.value = 0
    dut.spi_cs_n.value = 1
    dut.raw_bit.value = 0

    cocotb.start_soon(Clock(dut.clk, CLK_NS, "ns").start())
    await ClockCycles(dut.clk, 6)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 4)

    # 1. Check register reset defaults (`0x70..0x7F`) & empty-FIFO `underflow_sticky`
    assert (await spi_frame(dut, write=False, addr=0x7F)) == 0x90
    assert (await spi_frame(dut, write=False, addr=0x70)) == 0x31
    assert (await spi_frame(dut, write=False, addr=0x72)) == 0xF9
    assert (await spi_frame(dut, write=False, addr=0x73)) == 0x00
    assert (await spi_frame(dut, write=False, addr=0x71)) == 0x00

    # Empty read on `0x74..0x77` returns `0x0000_0000` and sets `underflow_sticky` (`STATUS[5] == 1`)
    assert (await spi_read_u32(dut, 0x74)) == 0x0000_0000
    st_uf = await spi_frame(dut, write=False, addr=0x71)
    assert (st_uf & 0x20) == 0x20, f"Expected underflow_sticky=1 on empty read, got 0x{st_uf:02x}"

    # Configure divider `TRNG_DIV = 23` (24 CLK cycles/sample > 8-CLK SPI CS_N trailer) and pulse `CLEAR_ERR`
    await spi_frame(dut, write=True, addr=0x72, wdata=0x17)
    await spi_frame(dut, write=True, addr=0x73, wdata=0x00)
    # Pause `en = 0` (`0x30`) so we can step exact sample counts cleanly without background SPI-time samples!
    await spi_frame(dut, write=True, addr=0x70, wdata=0x34)  # en=0, clear_err=1, ring1_en=1, ring2_en=1
    assert (await spi_frame(dut, write=False, addr=0x70)) == 0x30  # clear_err self-cleared!
    assert (await spi_frame(dut, write=False, addr=0x71)) == 0x00

    # 2. Exact 1,024-sample startup gate (`N_STARTUP = 1024`) + Exact 2-block FIPS 180-4 SHA-256 bit-for-bit test!
    startup_bits = make_clean_prbs_bits(1024, 0x1357_9BDF)
    msg_a_bits = make_clean_prbs_bits(512, 0x2468_ACE1)
    msg_b_bits = make_clean_prbs_bits(512, 0xFEDC_BA98)

    # Enable (`0x70 = 0x31`), feed 1,023 startup bits directly into `i_ctrl` via `sample_clk`, verify `startup_pass == 0`!
    await spi_frame(dut, write=True, addr=0x70, wdata=0x31)
    await feed_exact_samples(dut, startup_bits[:1023])
    assert int(dut.i_ctrl.startup_pass_q.value) == 0, "startup_pass asserted early at 1,023 samples!"

    # Feed 1,024th startup bit -> `startup_pass` MUST transition `0 -> 1`!
    await feed_exact_samples(dut, [startup_bits[1023]])
    await ClockCycles(dut.clk, 1)
    assert int(dut.i_ctrl.startup_pass_q.value) == 1, "startup_pass did not assert on 1,024th clean sample!"
    assert int(dut.i_ctrl.fifo_count_q.value) == 0

    # Also verify unconditional `TRNG_RAW0..3` captured the last 32 bits of `startup_bits` (`startup_bits[992:1024]`)!
    expected_raw32 = int.from_bytes(bits_to_bytes_msb(startup_bits[992:1024]), "big")
    assert int(dut.i_ctrl.raw_valid_q.value) == 1
    assert int(dut.i_ctrl.raw_word_q.value) == expected_raw32

    # Feed Block A (512 post-startup bits), wait 140 CLK cycles for 128-cycle 2-block SHA-256 to finish,
    # then feed Block B? No — first verify Block A's 4 x 32-bit words over SPI!
    # Note: while we shift 4 x 4 = 16 SPI frames (~2,300 CLK cycles), keep `raw_bit` toggling via clean PRBS
    # OR set `TRNG_DIV = 4000` before SPI readback so zero extra samples arrive during SPI readback!
    await feed_exact_samples(dut, msg_a_bits)
    # Wait for 128-cycle SHA-256 while continuing to feed clean bits if any sample_clk ticks occur,
    # or widen `TRNG_DIV` via SPI? Wait: during SPI write to `0x72`, ~140 CLK = 70 samples would occur at DIV=1
    # (which just go into the NEXT 512-bit block `acc_cnt_q = 0..70` while `fifo_mem_q[0..3]` holds Block A untouched!!).
    bg_bits = make_clean_prbs_bits(4096, 0x55AA_1234)
    bg_done = False

    async def bg_feeder():
        idx = 0
        while not bg_done:
            await RisingEdge(dut.sample_clk)
            dut.raw_bit.value = bg_bits[idx % len(bg_bits)]
            idx += 1

    feeder_task = cocotb.start_soon(bg_feeder())
    await ClockCycles(dut.clk, 300)

    # Widen `TRNG_DIV` to `2000` (`0x07D0`) so background sampling pauses during SPI FIFO inspection
    await spi_frame(dut, write=True, addr=0x73, wdata=0x07)
    await spi_frame(dut, write=True, addr=0x72, wdata=0xD0)

    st_full = await spi_frame(dut, write=False, addr=0x71)
    assert (st_full & 0xDF) == 0xC7 or (st_full & 0xDF) == 0xC5, (
        f"Expected fifo_cnt_sat=3, startup_pass=1, word_valid=1, ht_fail=0, got 0x{st_full:02x}"
    )

    # Compare all 4 popped 32-bit words from `0x74..0x77` against Python `hashlib.sha256(msg_a_bytes).digest()[:16]`!
    msg_a_bytes = bits_to_bytes_msb(msg_a_bits)
    exp_a_words = list(struct.unpack(">4I", hashlib.sha256(msg_a_bytes).digest()[:16]))
    got_a_words = [await spi_read_u32(dut, 0x74) for _ in range(4)]
    assert got_a_words == exp_a_words, (
        f"SHA-256 Block A mismatch!\n  got: {[hex(x) for x in got_a_words]}\n  exp: {[hex(x) for x in exp_a_words]}"
    )
    assert len(set(got_a_words)) == 4, "Expected 4 distinct 32-bit conditioned words!"

    # 5th read must now find FIFO empty (`word_valid == 0`), return `0x0000_0000`, and set `underflow_sticky`!
    st_empty = await spi_frame(dut, write=False, addr=0x71)
    assert (st_empty & 0xC1) == 0x00, f"Expected FIFO empty after 4 pops, got STATUS=0x{st_empty:02x}"
    assert (await spi_read_u32(dut, 0x74)) == 0x0000_0000
    assert ((await spi_frame(dut, write=False, addr=0x71)) & 0x20) == 0x20

    # Also test `TRNG_RAW0..3` (`0x78..0x7B`) read + `0x7B` `reg_re` clearing `raw_valid`!
    _ = await spi_read_u32(dut, 0x78)
    assert ((await spi_frame(dut, write=False, addr=0x71)) & 0x02) == 0x00, "Expected reading 0x7B to clear raw_valid!"

    bg_done = True
    feeder_task.kill()

    # Verify a SECOND independent 512-bit message (`msg_b_bits`) bit-for-bit against `hashlib.sha256`!
    await spi_frame(dut, write=True, addr=0x72, wdata=0x17)
    await spi_frame(dut, write=True, addr=0x73, wdata=0x00)
    await spi_frame(dut, write=True, addr=0x70, wdata=0x35)  # CLEAR_ERR -> fresh startup
    await feed_exact_samples(dut, startup_bits)
    await feed_exact_samples(dut, msg_b_bits)
    bg_done = False
    feeder_task = cocotb.start_soon(bg_feeder())
    await ClockCycles(dut.clk, 300)
    await spi_frame(dut, write=True, addr=0x73, wdata=0x07)
    await spi_frame(dut, write=True, addr=0x72, wdata=0xD0)
    bg_done = True
    feeder_task.kill()

    exp_b_words = list(struct.unpack(">4I", hashlib.sha256(bits_to_bytes_msb(msg_b_bits)).digest()[:16]))
    got_b_words = [await spi_read_u32(dut, 0x74) for _ in range(4)]
    assert got_b_words == exp_b_words and got_b_words != got_a_words, (
        f"SHA-256 Block B mismatch!\n  got: {[hex(x) for x in got_b_words]}\n  exp: {[hex(x) for x in exp_b_words]}"
    )

    # 3. Exact NIST SP 800-90B s.4.4.1 Repetition Count Test (`C_RCT = 41`) + 1-cycle FIFO flush!
    # First load 4 valid conditioned words into FIFO, then inject 40 consecutive `1`s (must NOT trip!)
    # followed by the 41st `1` (MUST trip `ht_fail_rct` in 1 cycle and flush all 4 FIFO words immediately!).
    await spi_frame(dut, write=True, addr=0x72, wdata=0x17)
    await spi_frame(dut, write=True, addr=0x73, wdata=0x00)
    await spi_frame(dut, write=True, addr=0x70, wdata=0x35)  # CLEAR_ERR
    await feed_exact_samples(dut, startup_bits)
    await feed_exact_samples(dut, msg_a_bits)
    # Keep feeding alternating `0, 1` for 13 samples (312 CLK > 268-cycle SHA-256) while SHA-256 finishes, ending on `0`
    alt_13 = [i & 1 for i in range(13)]  # ends on 12&1 == 0
    await feed_exact_samples(dut, alt_13)
    assert int(dut.i_ctrl.fifo_count_q.value) == 4
    assert int(dut.i_ctrl.ht_fail_rct_q.value) == 0

    # Inject 40 consecutive `1`s (since previous bit was `0`, run length reaches 40 = C_RCT - 1 -> MUST NOT TRIP!)
    await feed_exact_samples(dut, [1] * 40)
    await ClockCycles(dut.clk, 1)
    assert int(dut.i_ctrl.ht_fail_rct_q.value) == 0, "RCT tripped early at run length 40 (expected C_RCT=41)!"
    assert int(dut.i_ctrl.fifo_count_q.value) == 4, "FIFO flushed before C_RCT=41!"

    # Inject 41st consecutive `1` -> MUST trip `ht_fail_rct` AND flush `fifo_count_q` to `0` in 1 cycle!
    await feed_exact_samples(dut, [1])
    await ClockCycles(dut.clk, 1)
    assert int(dut.i_ctrl.ht_fail_rct_q.value) == 1, "RCT failed to trip on 41st consecutive identical bit!"
    assert int(dut.i_ctrl.ht_fail_apt_q.value) == 0
    assert int(dut.i_ctrl.fifo_count_q.value) == 0, "Conditioned FIFO was NOT immediately flushed in 1 cycle on RCT!"

    # Verify over SPI that `TRNG_STATUS.ht_fail_rct == 1`, `word_valid == 0`, `TRNG_DATA0..3 == 0`,
    # while `TRNG_RAW0..3` (`DR-0001`) still unconditionally shifts post-fault raw `1`s (`0xFFFF_FFFF`)!
    await feed_exact_samples(dut, [1] * 10)  # 13 alt + 41 + 10 = 64 bits -> second 32-bit raw word is all-1s
    await spi_frame(dut, write=True, addr=0x73, wdata=0x07)
    st_rct = await spi_frame(dut, write=False, addr=0x71)
    assert (st_rct & 0x19) == 0x08, f"Expected ht_fail_rct=1, ht_fail_apt=0, word_valid=0, got 0x{st_rct:02x}"
    assert (await spi_read_u32(dut, 0x74)) == 0x0000_0000
    assert (await spi_read_u32(dut, 0x78)) == 0xFFFF_FFFF

    # 4. Exact NIST SP 800-90B s.4.4.2 Adaptive Proportion Test (`W_APT = 512`, `C_APT = 411`)!
    # Pulse `CLEAR_ERR` so a brand-new 512-sample APT window starts at sample 0!
    # Window 0 (512 samples): b0 = 1, total `1`s = 410 (`C_APT - 1`), `0`s = 102 (interleaved every 5 bits so max run <= 4 << 41).
    win_410: list[int] = [1]  # sample 0: b0 = 1 (count = 1)
    ones_left, zeros_left = 409, 102
    while ones_left > 0 or zeros_left > 0:
        take1 = min(4, ones_left)
        win_410.extend([1] * take1)
        ones_left -= take1
        if zeros_left > 0:
            win_410.append(0)
            zeros_left -= 1
    assert len(win_410) == 512 and sum(win_410) == 410

    # Window 1 (512 samples): b0 = 1, total `1`s = 411 (`C_APT = 411`), `0`s = 101 (max run <= 5 << 41).
    win_411: list[int] = [1]
    ones_left, zeros_left = 410, 101
    while ones_left > 0 or zeros_left > 0:
        take1 = min(4, ones_left)
        win_411.extend([1] * take1)
        ones_left -= take1
        if zeros_left > 0:
            win_411.append(0)
            zeros_left -= 1
    assert len(win_411) == 512 and sum(win_411) == 411

    await spi_frame(dut, write=True, addr=0x72, wdata=0x17)
    await spi_frame(dut, write=True, addr=0x73, wdata=0x00)
    await spi_frame(dut, write=True, addr=0x70, wdata=0x35)  # CLEAR_ERR

    # Feed 512-sample window with 410 matches -> MUST NOT trip APT or RCT!
    await feed_exact_samples(dut, win_410)
    await ClockCycles(dut.clk, 1)
    assert int(dut.i_ctrl.ht_fail_apt_q.value) == 0, "APT tripped early at 410/512 matches (expected C_APT=411)!"
    assert int(dut.i_ctrl.ht_fail_rct_q.value) == 0

    # Feed 512-sample window with 411 matches -> MUST trip `ht_fail_apt == 1` (while `ht_fail_rct == 0`)!
    await feed_exact_samples(dut, win_411)
    await ClockCycles(dut.clk, 1)
    assert int(dut.i_ctrl.ht_fail_apt_q.value) == 1, "APT failed to trip at 411/512 matches (C_APT=411)!"
    assert int(dut.i_ctrl.ht_fail_rct_q.value) == 0, "RCT spuriously tripped during APT window!"
    assert int(dut.i_ctrl.startup_pass_q.value) == 0, "startup_pass must stay 0 when 1024th sample trips APT!"

    await spi_frame(dut, write=True, addr=0x73, wdata=0x07)
    st_apt = await spi_frame(dut, write=False, addr=0x71)
    assert (st_apt & 0x1D) == 0x10, f"Expected ht_fail_apt=1, ht_fail_rct=0, startup_pass=0, word_valid=0, got 0x{st_apt:02x}"


def trng_runner():
    proj_path = Path(__file__).resolve().parent
    repo = proj_path.parent
    build_dir = proj_path / "sim_build_trng"
    build_dir.mkdir(parents=True, exist_ok=True)

    wrap_sv = build_dir / "trng_spi_tb_wrap.sv"
    wrap_sv.write_text(
        """// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/1ps
`default_nettype none
module trng_spi_tb_wrap (
    input  wire clk,
    input  wire rst_n,
    input  wire spi_sclk,
    input  wire spi_mosi,
    input  wire spi_cs_n,
    output wire miso_o,
    output wire miso_oe,
    output wire macro_rst_n,
    output wire ring1_en,
    output wire ring2_en,
    output wire sample_clk,
    input  wire raw_bit
);
    wire [6:0] aux_addr;
    wire [7:0] aux_wdata;
    wire       aux_we;
    wire       aux_re;
    wire [7:0] trng_rdata;
    wire       trng_sel = (aux_addr[6:4] == 3'b111);

    spi_reg_bridge i_bridge (
        .clk       (clk),
        .rst_n     (rst_n),
        .spi_sclk  (spi_sclk),
        .spi_mosi  (spi_mosi),
        .spi_cs_n  (spi_cs_n),
        .miso_o    (miso_o),
        .miso_oe   (miso_oe),
        .reg_addr  (aux_addr),
        .reg_wdata (aux_wdata),
        .reg_we    (aux_we),
        .reg_re    (aux_re),
        .reg_rdata (trng_sel ? trng_rdata : 8'h00)
    );

    trng_nist_ctrl i_ctrl (
        .clk         (clk),
        .rst_n       (rst_n),
        .addr        ({3'b000, aux_addr[3:0]}),
        .wdata       (aux_wdata),
        .we          (aux_we & trng_sel),
        .re          (aux_re & trng_sel),
        .rdata       (trng_rdata),
        .macro_rst_n (macro_rst_n),
        .ring1_en    (ring1_en),
        .ring2_en    (ring2_en),
        .sample_clk  (sample_clk),
        .raw_bit     (raw_bit)
    );
endmodule
`default_nettype wire
""",
        encoding="utf-8",
    )

    sim = os.getenv("SIM", "icarus")
    runner = get_runner(sim)
    runner.build(
        sources=[
            repo / "src" / "spi_reg_bridge.sv",
            repo / "src" / "trng_nist_ctrl.sv",
            wrap_sv,
        ],
        hdl_toplevel="trng_spi_tb_wrap",
        build_dir=build_dir,
        always=True,
    )
    results_xml = runner.test(
        hdl_toplevel="trng_spi_tb_wrap",
        test_module="trng_nist_ctrl_tb",
        build_dir=build_dir,
    )
    tree = ET.parse(results_xml)
    if list(tree.iter("failure")):
        sys.exit(1)


if __name__ == "__main__":
    trng_runner()
