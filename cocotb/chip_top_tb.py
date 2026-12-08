# SPDX-FileCopyrightText: © 2025 Project Template Contributors
# SPDX-License-Identifier: Apache-2.0
"""Full-padring cocotb integration testbench for Release A.0 `chip_top`.

Exercises the 74-pad frame (`gf180mcu_fd_io` behavioral pad cells + bare HV pad
models) and the shared on-die digital spine (`sel_reg`, `spi_reg_bridge`,
`cbcm_drive`, and `freq_counter` counting `cbcm_drive.phi1`) over 16-bit Mode-0
SPI transactions at the 25 MHz die clock (`CLOCK_PERIOD = 40 ns`).
"""

import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer
from cocotb_tools.runner import get_runner

sim = os.getenv("SIM", "icarus")
gl = os.getenv("GL", False)
pdk_root = os.getenv("PDK_ROOT", Path(__file__).resolve().parent / "../gf180mcu")
pdk = os.getenv("PDK", "gf180mcuD")
scl = os.getenv("SCL", "gf180mcu_fd_sc_mcu7t5v0")
pad = os.getenv("PAD", "gf180mcu_fd_io")
sram = os.getenv("SRAM", "gf180mcu_fd_ip_sram")
slot = os.getenv("SLOT", "1x1")

hdl_toplevel = "chip_top_tb_wrap"

CLK_PERIOD_NS = 40   # 25 MHz die clock
SCLK_CYCLES = 8      # SPI_SCLK = CLK / 8 (3.125 MHz)

# South/North digital pad indices in `bidir_PAD[14:0]`
PAD_RO_OUT = 0
PAD_READY = 1
PAD_SPI_SCLK = 2
PAD_SPI_MOSI = 3
PAD_SPI_MISO = 4
PAD_CS_N_AF = 5
PAD_CS_N_EF = 6
PAD_CS_N_AUX = 7
PAD_CS_N_SEL = 8
PAD_CS_N_RF = 9
PAD_BUSY_AF = 10

HOST_SPI_OE_MASK = (
    (1 << PAD_SPI_SCLK)
    | (1 << PAD_SPI_MOSI)
    | (1 << PAD_CS_N_AF)
    | (1 << PAD_CS_N_EF)
    | (1 << PAD_CS_N_AUX)
    | (1 << PAD_CS_N_SEL)
    | (1 << PAD_CS_N_RF)
)
HOST_IDLE_DRV = (
    (1 << PAD_CS_N_AF)
    | (1 << PAD_CS_N_EF)
    | (1 << PAD_CS_N_AUX)
    | (1 << PAD_CS_N_SEL)
    | (1 << PAD_CS_N_RF)
)


def pad_bit_char(vec_val, bit_idx: int) -> str:
    """Return lowercase 4-state char ('0', '1', 'z', 'x') for `vec[bit_idx]`."""
    s = str(vec_val).lower()
    return s[len(s) - 1 - bit_idx]


async def drive_bus(
    dut,
    sclk: int,
    mosi: int,
    cs_n_sel: int = 1,
    cs_n_aux: int = 1,
    cs_n_ef: int = 1,
    cs_n_af: int = 1,
    cs_n_rf: int = 1,
):
    drv = 0
    if sclk:
        drv |= 1 << PAD_SPI_SCLK
    if mosi:
        drv |= 1 << PAD_SPI_MOSI
    if cs_n_af:
        drv |= 1 << PAD_CS_N_AF
    if cs_n_ef:
        drv |= 1 << PAD_CS_N_EF
    if cs_n_aux:
        drv |= 1 << PAD_CS_N_AUX
    if cs_n_sel:
        drv |= 1 << PAD_CS_N_SEL
    if cs_n_rf:
        drv |= 1 << PAD_CS_N_RF
    dut.bidir_PAD_drv.value = drv


async def spi_xfer(dut, *, target: str, rw_write: bool, addr: int, data: int = 0) -> int:
    """Execute one 16-bit SPI Mode-0 frame `{RW, addr[6:0], data[7:0]}` through pads."""
    assert target in ("sel", "aux", "ef", "af", "rf")
    cs_sel = 0 if target == "sel" else 1
    cs_aux = 0 if target == "aux" else 1
    cs_ef = 0 if target == "ef" else 1
    cs_af = 0 if target == "af" else 1
    cs_rf = 0 if target == "rf" else 1

    cmd = ((1 if rw_write else 0) << 7) | (addr & 0x7F)
    tx_word = (cmd << 8) | (data & 0xFF)
    half_ns = (SCLK_CYCLES * CLK_PERIOD_NS) // 2

    # Align to CLK + phase offset, assert CS_N with bit 15 already on MOSI
    await RisingEdge(dut.clk_PAD)
    await Timer(15, "ns")
    first_mosi = (tx_word >> 15) & 1
    await drive_bus(dut, sclk=0, mosi=first_mosi, cs_n_sel=cs_sel, cs_n_aux=cs_aux, cs_n_ef=cs_ef, cs_n_af=cs_af, cs_n_rf=cs_rf)
    await ClockCycles(dut.clk_PAD, 4)
    await Timer(15, "ns")

    # MISO must be actively driven (not high-Z) once CS_N is recognized low
    miso_c = pad_bit_char(dut.bidir_PAD_mon.value, PAD_SPI_MISO)
    assert miso_c in ("0", "1"), f"Expected MISO driven while CS_N low, got {miso_c!r}"

    rx_bits: list[int] = []
    for bit_pos in range(15, -1, -1):
        mosi_bit = (tx_word >> bit_pos) & 1
        await drive_bus(dut, sclk=0, mosi=mosi_bit, cs_n_sel=cs_sel, cs_n_aux=cs_aux, cs_n_ef=cs_ef, cs_n_af=cs_af, cs_n_rf=cs_rf)
        await Timer(half_ns, "ns")

        # Rising edge: sample MISO, slave samples MOSI
        await drive_bus(dut, sclk=1, mosi=mosi_bit, cs_n_sel=cs_sel, cs_n_aux=cs_aux, cs_n_ef=cs_ef, cs_n_af=cs_af, cs_n_rf=cs_rf)
        miso_sample = pad_bit_char(dut.bidir_PAD_mon.value, PAD_SPI_MISO)
        assert miso_sample in ("0", "1"), f"MISO not driven on SCLK rise {15 - bit_pos}: {miso_sample!r}"
        rx_bits.append(int(miso_sample))
        await Timer(half_ns, "ns")

    # Return SCLK low while holding CS_N low for >= 3 CLK cycles, then release CS_N
    await drive_bus(dut, sclk=0, mosi=0, cs_n_sel=cs_sel, cs_n_aux=cs_aux, cs_n_ef=cs_ef, cs_n_af=cs_af, cs_n_rf=cs_rf)
    await ClockCycles(dut.clk_PAD, 4)
    await drive_bus(dut, sclk=0, mosi=0, cs_n_sel=1, cs_n_aux=1, cs_n_ef=1, cs_n_af=1, cs_n_rf=1)
    await ClockCycles(dut.clk_PAD, 4)

    rx_byte = 0
    for b in rx_bits[8:16]:
        rx_byte = (rx_byte << 1) | b
    return rx_byte


async def start_up(dut):
    dut.input_PAD_oe.value = 0
    dut.input_PAD_drv.value = 0
    dut.bidir_PAD_oe.value = 0
    dut.bidir_PAD_drv.value = 0
    if gl:
        dut.VDD.value = 1
        dut.VSS.value = 0

    cocotb.start_soon(Clock(dut.clk_PAD, CLK_PERIOD_NS, "ns").start())
    dut.rst_n_PAD.value = 0
    await ClockCycles(dut.clk_PAD, 8)
    dut.rst_n_PAD.value = 1
    await ClockCycles(dut.clk_PAD, 6)


@cocotb.test()
async def test_release_a0_padring_and_digital_spine(dut):
    """Verify pad pulls, MISO tri-state, sel_reg, cbcm_drive, and freq_counter over SPI."""
    await start_up(dut)

    # 1. With host completely off the bus (`bidir_PAD_oe = 0`), verify on-die pad pulls & outputs:
    #    - CS_N_AF/EF/AUX/SEL/RF (`bidir[5..9]`) pull high ('1') via internal rnmos PU
    #    - SPI_MISO (`bidir[4]`) is pure high-Z ('z') when all chip selects are high
    #    - RO_OUT (`bidir[0]`), READY (`bidir[1]`), BUSY_AF (`bidir[10]`) drive '0'
    #    - Spares (`bidir[11..14]` and `input_PAD[0..11]`) pull low ('0') via internal rnmos PD
    await Timer(20, "ns")
    mon = dut.bidir_PAD_mon.value
    for out_pad in (PAD_RO_OUT, PAD_READY, PAD_BUSY_AF):
        assert pad_bit_char(mon, out_pad) == "0", f"Expected '0' output on bidir[{out_pad}]"
    assert pad_bit_char(mon, PAD_SPI_MISO) == "z", f"Expected SPI_MISO high-Z at idle, got {pad_bit_char(mon, PAD_SPI_MISO)!r}"
    for cs_pad in (PAD_CS_N_AF, PAD_CS_N_EF, PAD_CS_N_AUX, PAD_CS_N_SEL, PAD_CS_N_RF):
        assert pad_bit_char(mon, cs_pad) == "1", f"Expected pull-up on bidir[{cs_pad}]"
    for spare_pad in range(11, 13):
        assert pad_bit_char(mon, spare_pad) == "0", f"Expected pull-down on spare bidir[{spare_pad}]"

    # Tie west spare `input_PAD` pins low from the board side (`in_c` behavioral model has `input PAD`)
    dut.input_PAD_oe.value = 0xFFF
    dut.input_PAD_drv.value = 0x000

    # Enable host SPI master pins (`SCLK`, `MOSI`, `CS_N_*`), keeping `MISO`, `RO_OUT`, `READY`, spares floating
    dut.bidir_PAD_oe.value = HOST_SPI_OE_MASK
    dut.bidir_PAD_drv.value = HOST_IDLE_DRV
    await ClockCycles(dut.clk_PAD, 4)
    assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_SPI_MISO) == "z"

    # 2. Read Slot B Release B.0 die signature (`0x23` -> `0xB0`) over `CS_N_AUX`
    sig = await spi_xfer(dut, target="aux", rw_write=False, addr=0x23)
    assert sig == 0xB0, f"Expected Release B.0 signature 0xB0, got 0x{sig:02x}"
    assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_SPI_MISO) == "z"

    # 3. Exercise `sel_reg` over `CS_N_SEL` (shadow `SEL0` -> atomic commit on `SEL1`)
    #    and verify `yield_mismatch_char_block` break-before-make `READY` + `/1024` `RO_OUT`:
    await spi_xfer(dut, target="sel", rw_write=True, addr=0x00, data=0x10)  # ADDR = 16 (Family A DEF-MS-M1 West)
    # Shadow write alone must not move committed outputs yet
    assert (await spi_xfer(dut, target="sel", rw_write=False, addr=0x00)) == 0x00
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x20)) == 0x00

    # Commit SEL1 = 0x04 (`MEAS_EN=1, ADDR[9:8]=2'b00` -> `ADDR = 16`)
    await spi_xfer(dut, target="sel", rw_write=True, addr=0x01, data=0x04)
    assert (await spi_xfer(dut, target="sel", rw_write=False, addr=0x00)) == 0x10
    assert (await spi_xfer(dut, target="sel", rw_write=False, addr=0x01)) == 0x04
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x20)) == 0x10
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x21)) == 0x04
    assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_READY) == "1", "Expected yield_mismatch_char_block READY=='1' on ADDR=16"
    assert ((await spi_xfer(dut, target="aux", rw_write=False, addr=0x26)) & 0x01) == 0x01

    # Switch to `ADDR = 510` (`CAL-OPEN`: `SEL0 = 0xFE, SEL1 = 0x05`) and `ADDR = 511` (`CAL-SHORT`: `SEL0 = 0xFF, SEL1 = 0x05`)
    # and verify `READY == '1'`, while unpopulated `ADDR = 254 / 255` (`SEL1 = 0x04`) keep `READY == '0'`!
    await spi_xfer(dut, target="sel", rw_write=True, addr=0x00, data=0xFE)
    await spi_xfer(dut, target="sel", rw_write=True, addr=0x01, data=0x05)
    assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_READY) == "1", "Expected yield_mismatch_char_block READY=='1' on ADDR=510"
    assert ((await spi_xfer(dut, target="aux", rw_write=False, addr=0x26)) & 0x01) == 0x01

    await spi_xfer(dut, target="sel", rw_write=True, addr=0x00, data=0xFF)
    await spi_xfer(dut, target="sel", rw_write=True, addr=0x01, data=0x05)
    assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_READY) == "1", "Expected yield_mismatch_char_block READY=='1' on ADDR=511"
    assert ((await spi_xfer(dut, target="aux", rw_write=False, addr=0x26)) & 0x01) == 0x01

    for unpop_low in (0xFE, 0xFF):
        await spi_xfer(dut, target="sel", rw_write=True, addr=0x00, data=unpop_low)
        await spi_xfer(dut, target="sel", rw_write=True, addr=0x01, data=0x04)
        assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_READY) == "0", f"Expected READY=='0' on unpopulated ADDR={unpop_low}"
        assert ((await spi_xfer(dut, target="aux", rw_write=False, addr=0x26)) & 0x01) == 0x00

    # Switch to `ADDR = 480` (`Family C RO_CH0 West`: `SEL0 = 0xE0, SEL1 = 0x19` `RO_READ=1, RO_EN=1, ADDR[9:8]=2'b01`)
    # and count `yield_mismatch_char_block.RO_OUT` on `freq_counter` channel 4 (`IN_SEL = 4`)!
    await spi_xfer(dut, target="sel", rw_write=True, addr=0x00, data=0xE0)
    await spi_xfer(dut, target="sel", rw_write=True, addr=0x01, data=0x19)
    assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_READY) == "1", "Expected yield_mismatch_char_block READY=='1' on RO ADDR=480"
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x02, data=0x04)  # IN_SEL = 4 (yield_mismatch RO_OUT)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x03, data=100)   # GATE_LEN = 100
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x00, data=0x01)  # START
    await ClockCycles(dut.clk_PAD, 120)
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x01)) == 0x01
    ym_ro_cnt = await spi_xfer(dut, target="aux", rw_write=False, addr=0x07)
    assert 23 <= ym_ro_cnt <= 27, f"Expected ~25 yield_mismatch RO_OUT edges in 100 CLK cycles, got {ym_ro_cnt}"

    # 4. Exercise `cbcm_drive` (`0x10..0x13`) + `freq_counter` (`0x00..0x0A`) self-test loop:
    #    Default `cbcm_drive` reset config is `DIV = 2`, `DEAD = 1` -> `f_phi1 = f_CLK / (2 * 2) = f_CLK / 4`.
    #    Over a gate of `GATE_LEN = 200` CLK cycles, `freq_counter` channel 0 (`cbcm_phi1`) must
    #    accumulate `200 / 4 = 50` (+/- 1) rising edges!
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x11)) == 0x02  # DIV0 default
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x13)) == 0x01  # DEAD default
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x10, data=0x01)         # CBCM CTRL.EN = 1
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x10)) == 0x01

    # Configure `freq_counter`: `IN_SEL = 0`, `GATE_LEN = 200` (`0x0000_00C8`), then `CTRL.START = 1`
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x02, data=0x00)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x03, data=200)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x04, data=0x00)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x05, data=0x00)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x06, data=0x00)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x00, data=0x01)

    # Wait past 3-cycle prime + 200-cycle gate window and verify `STATUS.DONE == 1`, `BUSY == 0`, `OVF == 0`
    await ClockCycles(dut.clk_PAD, 220)
    status = await spi_xfer(dut, target="aux", rw_write=False, addr=0x01)
    assert status == 0x01, f"Expected freq_counter STATUS=0x01 (DONE), got 0x{status:02x}"

    c0 = await spi_xfer(dut, target="aux", rw_write=False, addr=0x07)
    c1 = await spi_xfer(dut, target="aux", rw_write=False, addr=0x08)
    c2 = await spi_xfer(dut, target="aux", rw_write=False, addr=0x09)
    c3 = await spi_xfer(dut, target="aux", rw_write=False, addr=0x0A)
    count = c0 | (c1 << 8) | (c2 << 16) | (c3 << 24)
    assert 49 <= count <= 51, f"Expected ~50 phi1 edges in 200 CLK cycles (DIV=2), got {count}"

    # Reprogram `cbcm_drive` to `DIV = 5` (`f_phi1 = f_CLK / 10`) -> `200 / 10 = 20` (+/- 1) edges
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x11, data=0x05)
    await ClockCycles(dut.clk_PAD, 12)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x00, data=0x01)
    await ClockCycles(dut.clk_PAD, 220)
    status2 = await spi_xfer(dut, target="aux", rw_write=False, addr=0x01)
    assert status2 == 0x01
    count2 = await spi_xfer(dut, target="aux", rw_write=False, addr=0x07)
    assert 19 <= count2 <= 21, f"Expected ~20 phi1 edges in 200 CLK cycles (DIV=5), got {count2}"

    # 5. Exercise P4 `efuse_otp` (32x8 = 256-bit statistical array) over `CS_N_EF` (`bidir[6]`):
    #    - Read ID (`0x04` -> `0xEB`), read unblown high-row fuse 217 (`row 27, col 1`, `0xD9` -> `0`),
    #      arm + blow fuse 217, verify fuse 217 reads `1` (and `CS_N_AUX` `0x22` bit [3] mirrors
    #      `ef_ctrl_dout == 1`), and verify fuse 57 and fuse 0 remain `0`.
    ef_id = await spi_xfer(dut, target="ef", rw_write=False, addr=0x04)
    assert ef_id == 0xEB, f"Expected eFuse 32x8 256-bit bridge ID 0xEB, got 0x{ef_id:02x}"

    await spi_xfer(dut, target="ef", rw_write=True, addr=0x00, data=0xD9)  # ADDR = 217 (row 27, col 1)
    assert (await spi_xfer(dut, target="ef", rw_write=False, addr=0x00)) == 0xD9
    await spi_xfer(dut, target="ef", rw_write=True, addr=0x01, data=0x01)  # RD_REQ (bit 0)
    await ClockCycles(dut.clk_PAD, 12)
    ef_st = await spi_xfer(dut, target="ef", rw_write=False, addr=0x03)
    assert (ef_st & 0x03) == 0x00, f"Expected unblown fuse 217 BUSY=0, DOUT=0, got 0x{ef_st:02x}"

    # Arm (`0x02 = 0x01`) + keyed `PROG_REQ` (`0x01 = 0xA2`), wait past blow pulse
    await spi_xfer(dut, target="ef", rw_write=True, addr=0x02, data=0x01)
    await spi_xfer(dut, target="ef", rw_write=True, addr=0x01, data=0xA2)
    await ClockCycles(dut.clk_PAD, 280)
    await spi_xfer(dut, target="ef", rw_write=True, addr=0x01, data=0x01)  # RD_REQ (bit 0)
    await ClockCycles(dut.clk_PAD, 12)
    ef_st_blown = await spi_xfer(dut, target="ef", rw_write=False, addr=0x03)
    assert (ef_st_blown & 0x03) == 0x01, f"Expected blown fuse 217 BUSY=0, DOUT=1, got 0x{ef_st_blown:02x}"

    obs_stat = await spi_xfer(dut, target="aux", rw_write=False, addr=0x22)
    assert (obs_stat & 0x08) == 0x08, f"Expected AUX 0x22 bit[3] (ef_ctrl_dout) == 1, got 0x{obs_stat:02x}"

    for unblown_addr in (0x39, 0x00):
        await spi_xfer(dut, target="ef", rw_write=True, addr=0x00, data=unblown_addr)
        await spi_xfer(dut, target="ef", rw_write=True, addr=0x01, data=0x01)  # RD_REQ (bit 0)
        await ClockCycles(dut.clk_PAD, 12)
        ef_st_zero = await spi_xfer(dut, target="ef", rw_write=False, addr=0x03)
        assert (ef_st_zero & 0x03) == 0x00, f"Expected unblown fuse {unblown_addr} BUSY=0, DOUT=0, got 0x{ef_st_zero:02x}"

    # 6. Exercise P1a `antifuse_macro` (1,024-cell `array_32x32`) over `CS_N_AF` (`bidir[5]`) + `BUSY_AF` (`bidir[10]`):
    await spi_xfer(dut, target="af", rw_write=True, addr=0x00, data=5)     # ROW = 5
    await spi_xfer(dut, target="af", rw_write=True, addr=0x01, data=3)     # COL = 3 (Region-I col 3)
    await spi_xfer(dut, target="af", rw_write=True, addr=0x03, data=24)    # PULSE_WIDTH = 24 CLK cycles
    assert (await spi_xfer(dut, target="af", rw_write=False, addr=0x00)) == 5
    assert (await spi_xfer(dut, target="af", rw_write=False, addr=0x01)) == 3

    await spi_xfer(dut, target="af", rw_write=True, addr=0x02, data=0x04)  # CTRL.READ_STROBE
    await ClockCycles(dut.clk_PAD, 16)
    af_st0 = await spi_xfer(dut, target="af", rw_write=False, addr=0x04)
    assert af_st0 == 0x04, f"Expected antifuse STATUS=0x04 (READ_VALID), got 0x{af_st0:02x}"
    assert (await spi_xfer(dut, target="af", rw_write=False, addr=0x05)) == 0x00

    # Arm (`CTRL = 0x01`) + `FIRE` (`0x78 = 0x01`), observe live `BUSY_AF` pad (`bidir[10]`) high!
    await spi_xfer(dut, target="af", rw_write=True, addr=0x02, data=0x01)
    await spi_xfer(dut, target="af", rw_write=True, addr=0x78, data=0x01)
    assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_BUSY_AF) == "1", "Expected BUSY_AF pad high during program pulse"
    await ClockCycles(dut.clk_PAD, 32)
    assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_BUSY_AF) == "0", "Expected BUSY_AF pad low after program pulse"
    af_st1 = await spi_xfer(dut, target="af", rw_write=False, addr=0x04)
    assert af_st1 == 0x06, f"Expected antifuse STATUS=0x06 (READ_VALID|PROG_DONE, BUSY=0, PERR=0), got 0x{af_st1:02x}"

    await spi_xfer(dut, target="af", rw_write=True, addr=0x02, data=0x04)  # CTRL.READ_STROBE
    await ClockCycles(dut.clk_PAD, 16)
    assert (await spi_xfer(dut, target="af", rw_write=False, addr=0x05)) == 0x01

    # Also exercise Region-III (`ROW=29, COL=27`) in the full 32x32 1,024-cell array!
    await spi_xfer(dut, target="af", rw_write=True, addr=0x00, data=29)
    await spi_xfer(dut, target="af", rw_write=True, addr=0x01, data=27)
    await spi_xfer(dut, target="af", rw_write=True, addr=0x02, data=0x04)
    await ClockCycles(dut.clk_PAD, 16)
    assert (await spi_xfer(dut, target="af", rw_write=False, addr=0x05)) == 0x00
    await spi_xfer(dut, target="af", rw_write=True, addr=0x02, data=0x01)
    await spi_xfer(dut, target="af", rw_write=True, addr=0x78, data=0x01)
    await ClockCycles(dut.clk_PAD, 32)
    await spi_xfer(dut, target="af", rw_write=True, addr=0x02, data=0x04)
    await ClockCycles(dut.clk_PAD, 16)
    assert (await spi_xfer(dut, target="af", rw_write=False, addr=0x05)) == 0x01

    # Verify unblown `(ROW=0, COL=0)` still reads `0`
    await spi_xfer(dut, target="af", rw_write=True, addr=0x00, data=0)
    await spi_xfer(dut, target="af", rw_write=True, addr=0x01, data=0)
    await spi_xfer(dut, target="af", rw_write=True, addr=0x02, data=0x04)
    await ClockCycles(dut.clk_PAD, 16)
    assert (await spi_xfer(dut, target="af", rw_write=False, addr=0x05)) == 0x00

    # 7. Exercise P3 `charge_pump_5v_compact_macro` over `CS_N_AUX` (`0x40..0x41`) + `PUMP_PGOOD` (`analog_PAD[11]`):
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x40)) == 0x00
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x41)) == 0x00
    assert pad_bit_char(dut.analog_PAD_net.value, 11) == "0", "Expected PUMP_PGOOD pad low while disabled"

    await spi_xfer(dut, target="aux", rw_write=True, addr=0x40, data=0x01)  # PUMP_CTRL.EN = 1
    await ClockCycles(dut.clk_PAD, 16)
    assert pad_bit_char(dut.analog_PAD_net.value, 11) == "1", "Expected PUMP_PGOOD pad high once settled"
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x40)) == 0x01
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x41)) == 0x03
    obs_cp = await spi_xfer(dut, target="aux", rw_write=False, addr=0x22)
    assert (obs_cp & 0xC0) == 0xC0, f"Expected AUX 0x22[7:6] == 2'b11 (pump_en, pump_pgood), got 0x{obs_cp:02x}"

    await spi_xfer(dut, target="aux", rw_write=True, addr=0x40, data=0x00)  # PUMP_CTRL.EN = 0
    await ClockCycles(dut.clk_PAD, 6)
    assert pad_bit_char(dut.analog_PAD_net.value, 11) == "0", "Expected PUMP_PGOOD pad low after disable"
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x41)) == 0x00

    # 7b. Exercise `charge_pump_load_macro` 6-bit HV resistor load register (`CS_N_AUX` `0x42`)
    #     and `PDN step-load` step-load controller (`CS_N_AUX` `0x50..0x52`):
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x42)) == 0x00
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x42, data=0x3F)
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x42)) == 0x3F
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x42, data=0x15)
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x42)) == 0x15
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x42, data=0x00)
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x42)) == 0x00

    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x50)) == 0x00
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x51)) == 0x00
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x52)) == 0x00
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x50, data=0x0A)  # static 4'hA load
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x50)) == 0x0A
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x52)) == 0x0A
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x51, data=0x09)  # half-period = 512 CLK (> SPI xfer!)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x50, data=0x1F)  # mod_en=1, mask=4'hF
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x51)) == 0x09
    seen_phases = set()
    for _ in range(4):
        seen_phases.add(await spi_xfer(dut, target="aux", rw_write=False, addr=0x52))
        await ClockCycles(dut.clk_PAD, 300)
    assert seen_phases == {0x00, 0x0F}, f"Expected PDN step-load square-wave modulation between 0x00 and 0x0F, saw {seen_phases}"

    # Exercise 16-bit maximal-length Galois LFSR PRBS mode (`0x50` `[5:4] == 2'b10`, `mask = 4'hA` -> `0x2A`):
    # Seed `16'hACE1` starts with `lfsr_q[0] == 1` (`0x0A`), followed by `0xE270, 0x7138, 0x389C, 0x1C4E` (`0x00`)
    # and `0x0E27, 0xB313, 0xED89` (`0x0A`), stepping every `2^9 = 512` `CLK` cycles!
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x50, data=0x2A)
    seen_prbs = []
    for _ in range(10):
        seen_prbs.append(await spi_xfer(dut, target="aux", rw_write=False, addr=0x52))
        await ClockCycles(dut.clk_PAD, 350)
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x50)) == 0x2A
    assert set(seen_prbs) == {0x00, 0x0A}, f"Expected PDN PRBS modulation between 0x00 and 0x0A, saw {seen_prbs}"
    assert seen_prbs[0] == 0x0A, f"Expected initial PRBS seed 16'hACE1 bit[0]==1 (0x0A), got 0x{seen_prbs[0]:02x}"

    await spi_xfer(dut, target="aux", rw_write=True, addr=0x50, data=0x00)
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x52)) == 0x00

    # 8. Exercise P2b `rf_char_block` + `rf_sel_reg` over `CS_N_RF` (`south 13`, `bidir[9]`)
    #    and count `ro3v3_out` (`IN_SEL=1`, 50 MHz) & `ro6v0_out` (`IN_SEL=2`, 25 MHz) via `freq_counter`:
    rf_id = await spi_xfer(dut, target="rf", rw_write=False, addr=0x02)
    assert rf_id == 0x52, f"Expected RF_ID 0x52 ('R'), got 0x{rf_id:02x}"

    await spi_xfer(dut, target="rf", rw_write=True, addr=0x01, data=0x3C)   # DUT_SEL = 0x3C
    await spi_xfer(dut, target="rf", rw_write=True, addr=0x00, data=0x07)   # MEAS_EN|RO3V3_EN|RO6V0_EN
    assert (await spi_xfer(dut, target="rf", rw_write=False, addr=0x01)) == 0x3C
    assert (await spi_xfer(dut, target="rf", rw_write=False, addr=0x00)) == 0x07
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x24)) == 0x07
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x25)) == 0x3C

    # Count `ro3v3_out` (`IN_SEL = 1`, 50 MHz -> ~200 edges over `GATE_LEN = 100` 25 MHz CLK cycles)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x02, data=0x01)  # IN_SEL = 1
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x03, data=100)   # GATE_LEN = 100
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x00, data=0x01)  # START
    await ClockCycles(dut.clk_PAD, 120)
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x01)) == 0x01
    cnt_ro3 = await spi_xfer(dut, target="aux", rw_write=False, addr=0x07)
    assert 198 <= cnt_ro3 <= 202, f"Expected ~200 ro3v3_out edges in 100 CLK cycles, got {cnt_ro3}"

    # Count `ro6v0_out` (`IN_SEL = 2`, 25 MHz -> ~100 edges over `GATE_LEN = 100` 25 MHz CLK cycles)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x02, data=0x02)  # IN_SEL = 2
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x00, data=0x01)  # START
    await ClockCycles(dut.clk_PAD, 120)
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x01)) == 0x01
    cnt_ro6 = await spi_xfer(dut, target="aux", rw_write=False, addr=0x07)
    assert 98 <= cnt_ro6 <= 102, f"Expected ~100 ro6v0_out edges in 100 CLK cycles, got {cnt_ro6}"

    # Count `rf_osc_out` (`IN_SEL = 5`): `/4` prescaled (`DUT_SEL = 0x3C`, 15.625 MHz -> ~62 edges in 100 CLK cycles)
    # and direct (`DUT_SEL = 0x1C`, 62.5 MHz -> ~250 edges in 100 CLK cycles)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x02, data=0x05)  # IN_SEL = 5 (rf_osc_out)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x00, data=0x01)  # START
    await ClockCycles(dut.clk_PAD, 120)
    assert (await spi_xfer(dut, target="aux", rw_write=False, addr=0x01)) == 0x01
    cnt_rf_div4 = await spi_xfer(dut, target="aux", rw_write=False, addr=0x07)
    assert 60 <= cnt_rf_div4 <= 65, f"Expected ~62 /4-prescaled rf_osc_out edges, got {cnt_rf_div4}"

    await spi_xfer(dut, target="rf", rw_write=True, addr=0x01, data=0x1C)   # DUT_SEL = 0x1C (DIV4_EN=0)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x00, data=0x01)  # START
    await ClockCycles(dut.clk_PAD, 120)
    cnt_rf_dir = await spi_xfer(dut, target="aux", rw_write=False, addr=0x07)
    assert 247 <= cnt_rf_dir <= 253, f"Expected ~250 direct rf_osc_out edges, got {cnt_rf_dir}"

    # 9. Exercise P1b `current_adc_macro` + `current_adc_aux_regs` over `CS_N_AUX` (`0x30..0x34`)
    #    and verify `f_out -> freq_counter.osc_in[3]` (`IN_SEL = 3`) pulse-to-count agreement:
    adc_id = await spi_xfer(dut, target="aux", rw_write=False, addr=0x34)
    assert adc_id == 0xC1, f"Expected current_adc ID 0xC1, got 0x{adc_id:02x}"

    # Arm `freq_counter` on `IN_SEL = 3` (`adc_fout`) with a 200-CLK gate before kicking R2 conversion
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x02, data=0x03)  # IN_SEL = 3 (adc_fout)
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x03, data=200)   # GATE_LEN = 200
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x00, data=0x01)  # freq_counter START
    await spi_xfer(dut, target="aux", rw_write=True, addr=0x30, data=0x03)  # ADC CTRL: RANGE=2'b01 (R2), START=1
    await ClockCycles(dut.clk_PAD, 210)

    adc_stat = await spi_xfer(dut, target="aux", rw_write=False, addr=0x31)
    assert (adc_stat & 0x07) == 0x01, f"Expected ADC DONE=1, OVF=0, BUSY=0, got STATUS=0x{adc_stat:02x}"
    adc_cnt_lo = await spi_xfer(dut, target="aux", rw_write=False, addr=0x32)
    adc_cnt_hi = await spi_xfer(dut, target="aux", rw_write=False, addr=0x33)
    adc_cnt = adc_cnt_lo | ((adc_cnt_hi & 0x7F) << 8)
    fc_adc_cnt = await spi_xfer(dut, target="aux", rw_write=False, addr=0x07)
    assert adc_cnt > 0 and fc_adc_cnt == adc_cnt, (
        f"Expected freq_counter ch3 ({fc_adc_cnt}) == current_adc count ({adc_cnt})"
    )

    # Verify MISO returns to pure high-Z after transactions finish
    assert pad_bit_char(dut.bidir_PAD_mon.value, PAD_SPI_MISO) == "z"


def chip_top_runner():
    proj_path = Path(__file__).resolve().parent
    build_dir = proj_path / "sim_build"
    build_dir.mkdir(parents=True, exist_ok=True)

    sources = [proj_path / "timescale.sv"]
    defines = {f"SLOT_{slot.upper()}": True}
    includes = [proj_path / "../src/"]
    if not (proj_path / "../src/generated_defines.svh").is_file():
        (build_dir / "generated_defines.svh").write_text(
            "// Auto-generated fallback for standalone cocotb runs\n",
            encoding="utf-8",
        )
        includes.append(build_dir)

    defines[f"PDK_{pdk.replace('-', '_')}"] = True
    defines[f"SCL_{scl}"] = True
    defines[f"PAD_{pad}"] = True
    defines[f"SRAM_{sram}"] = True

    sources += [
        Path(pdk_root) / pdk / f"libs.ref/{pad}/verilog/{pad}.v",
        proj_path / "../ip/gf180mcu_ws_ip__bare_hv_pad/vh/gf180mcu_ws_ip__bare_hv_pad.v",
        proj_path / "../ip/gf180mcu_ws_ip__vpp_hv_pad_dw2ps/vh/gf180mcu_ws_ip__vpp_hv_pad_dw2ps.v",
        proj_path / "../ip/gf180mcu_ws_ip__logo/vh/gf180mcu_ws_ip__logo.v",
        proj_path / "../ip/gf180_chip_art__wafer_space_171/vh/gf180_chip_art__wafer_space_171.v",
        proj_path / "../ip/gf180_chip_art__corner_swatch/vh/gf180_chip_art__corner_swatch.v",
        proj_path / "../ip/gf180_chip_art__owl_166/vh/gf180_chip_art__owl_166.v",
        proj_path / "../ip/gf180mcu_ws_ip__marker/vh/gf180mcu_ws_ip__marker.v",
        proj_path / "../ip/gf180mcu_ws_ip__qrcode_id/vh/gf180mcu_ws_ip__qrcode_id.v",
        proj_path / "../ip/gf180mcu_ws_ip__shuttle_id/vh/gf180mcu_ws_ip__shuttle_id.v",
        proj_path / "../ip/gf180mcu_ws_ip__project_id/vh/gf180mcu_ws_ip__project_id.v",
    ]

    if gl:
        sources.append(Path(pdk_root) / pdk / "libs.ref" / scl / "verilog" / f"{scl}.v")
        if scl != "gf180mcu_as_sc_mcu7t3v3":
            sources.append(Path(pdk_root) / pdk / "libs.ref" / scl / "verilog" / "primitives.v")
        sources.append(proj_path / "../final/pnl/chip_top.pnl.v")
        defines.update({"FUNCTIONAL": True, "USE_POWER_PINS": True})
    else:
        sources += [
            proj_path / "../src/sel_reg.sv",
            proj_path / "../src/spi_reg_bridge.sv",
            proj_path / "../src/freq_counter.sv",
            proj_path / "../src/cbcm_drive.sv",
            proj_path / "../src/efuse_spi_bridge.sv",
            proj_path / "../src/rf_sel_reg.sv",
            proj_path / "../src/current_adc_ctrl.sv",
            proj_path / "../src/current_adc_aux_regs.sv",
            proj_path / "../ip/efuse_otp_ctrl/vh/efuse_otp_ctrl_behav.v",
            proj_path / "../ip/efuse_otp_array/vh/efuse_otp_array_behav.v",
            proj_path / "../ip/antifuse_macro/vh/antifuse_macro_behav.v",
            proj_path / "../ip/charge_pump_5v_compact_macro/vh/charge_pump_5v_compact_macro_behav.v",
            proj_path / "../ip/charge_pump_load_macro/vh/charge_pump_load_macro_behav.v",
            proj_path / "../ip/rf_char_block/vh/rf_char_block_behav.v",
            proj_path / "../ip/yield_mismatch_char_block/vh/yield_mismatch_char_block_behav.v",
            proj_path / "../ip/current_adc_macro/vh/current_adc_macro_behav.v",
            proj_path / "../src/chip_core.sv",
            proj_path / "../src/chip_top.sv",
        ]

    sources.append(proj_path / "chip_top_tb_wrap.sv")

    build_args = []
    if sim == "verilator":
        build_args = ["--timing", "--trace", "--trace-fst", "--trace-structs"]

    runner = get_runner(sim)
    runner.build(
        sources=sources,
        hdl_toplevel=hdl_toplevel,
        defines=defines,
        always=True,
        includes=includes,
        build_args=build_args,
        waves=True,
    )

    results_xml = runner.test(
        hdl_toplevel=hdl_toplevel,
        test_module="chip_top_tb,",
        plusargs=[],
        waves=True,
    )

    tree = ET.parse(results_xml)
    failures = list(tree.iter("failure"))
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    chip_top_runner()
