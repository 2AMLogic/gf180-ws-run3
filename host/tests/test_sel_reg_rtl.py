"""The select register as src/sel_reg.sv, in place of its stand-in, behind the real firmware."""

from __future__ import annotations

import random

import pytest
from wsboard import (
    RtlSelectRegister,
    Selection,
    SelectRegisterModel,
    iverilog_available,
)

pytestmark = pytest.mark.skipif(
    not iverilog_available(), reason="Icarus Verilog (iverilog, vvp) is not installed"
)

POWER_UP_FRAMES = 4
SELECTS = ("AF", "EF", "AUX", "SEL", "RF")


def test_the_rtl_shows_the_shadow_and_the_commit(rtl_link, rtl_board):
    select = rtl_board.select_register
    rtl_board.power_up()
    assert select.selection() == Selection(0, False, False, False)
    assert rtl_link.die.blocks["SEL"].frames[POWER_UP_FRAMES - 2 : POWER_UP_FRAMES] == [
        (b"\x00\x00", b"\x00\x00"),
        (b"\x01\x00", b"\x00\x00"),
    ]

    select.write("SEL0", 0xA5)
    assert select.selection() == Selection(0, False, False, False), (
        "a SEL0 write moves no output"
    )
    select.write("SEL1", 0x15)
    assert select.selection() == Selection(0x1A5, True, False, True)
    assert select.read_register(0x02) == 0
    select.commit(addr=0x3FF, meas_en=True, ro_en=True, ro_read=False)
    assert select.selection() == Selection(0x3FF, True, True, False)
    assert rtl_link.hardware.errors == [] and rtl_link.die.errors == []


def test_a_usb_disconnect_clears_the_real_select_register(rtl_link, rtl_board):
    rtl_board.power_up()
    rtl_board.select_register.commit(addr=0x2A5, ro_read=True, ro_en=True)
    assert not rtl_board.select_register.selection().all_branches_open
    rtl_link.set_link(False)
    assert rtl_link.hardware.hv_armed == {"VPP": False, "VPROG": False}
    assert all(rtl_link.hardware.level(f"CS_N_{name}") for name in SELECTS)
    assert [frame[0] for frame in rtl_link.die.blocks["SEL"].frames[-4:]] == [
        b"\x80\x00",
        b"\x81\x00",
        b"\x00\x00",
        b"\x01\x00",
    ]
    assert [frame[1] for frame in rtl_link.die.blocks["SEL"].frames[-2:]] == [
        b"\x00\x00",
        b"\x00\x00",
    ], "the RTL read back zero"
    rtl_link.set_link(True)
    assert rtl_board.status().sel_zero
    assert rtl_board.select_register.selection().all_branches_open
    assert rtl_link.hardware.errors == [] and rtl_link.die.errors == []


def test_the_rtl_follows_the_firmware_clock(rtl_link, rtl_board):
    rtl_board.power_up()
    for khz in (25000, 8000, 1000, 100):
        rtl_board.set_clock_khz(khz)
        rtl_board.select_register.commit(addr=khz % 0x400)
        assert rtl_board.select_register.selection().addr == khz % 0x400
        assert rtl_link.die.frames[-2].sclk_hz * 8 <= khz * 1000
    assert rtl_link.hardware.errors == []


def test_reset_through_the_firmware(rtl_link, rtl_board):
    rtl_board.power_up()
    rtl_board.select_register.commit(addr=7, meas_en=True)
    rtl_board.clock_off()
    rtl_board.reset()
    assert not rtl_board.clock().on
    assert [frame[0] for frame in rtl_link.die.blocks["SEL"].frames[-4:]] == [
        b"\x80\x00",
        b"\x81\x00",
        b"\x00\x00",
        b"\x01\x00",
    ]
    assert [frame[1] for frame in rtl_link.die.blocks["SEL"].frames[-2:]] == [
        b"\x00\x00",
        b"\x00\x00",
    ]
    rtl_board.clock_on()
    assert rtl_board.select_register.selection().all_branches_open


def test_the_other_blocks_are_unaffected(rtl_link, rtl_board):
    rtl_board.power_up()
    rtl_board.antifuse.write_register(0x05, 0x11)
    assert rtl_board.read_register("AF", 0x05) == 0x11
    assert [f.select for f in rtl_link.die.frames[POWER_UP_FRAMES:]] == ["AF", "AF"]
    with pytest.raises(ValueError):
        rtl_board.transfer("XX", b"\x00")


def test_the_stand_in_agrees_with_the_rtl_frame_for_frame(sel_reg_sim):
    rtl = RtlSelectRegister(sel_reg_sim)
    model = SelectRegisterModel()
    rng = random.Random(2026)
    for _ in range(2):
        for _ in range(200):
            mosi = bytes([rng.randrange(256), rng.randrange(256)])
            assert rtl.transfer(mosi, sclk_hz=1_000_000, cs_us=1) == model.transfer(
                mosi, sclk_hz=1_000_000, cs_us=1
            )
        rtl.reset()
        model.reset()
    assert rtl.read(0x00) == model.read(0x00) == 0
    rtl.write(0x00, 0x3C)
    rtl.write(0x01, 0x08)
    assert rtl.read(0x00) == 0x3C and rtl.read(0x01) == 0x08
    rtl.close()


def test_a_frame_the_rtl_is_not_ready_for_reads_back_wrong(sel_reg_sim):
    rtl = RtlSelectRegister(sel_reg_sim)
    rtl.write(0x00, 0xA5)
    rtl.write(0x01, 0x05)
    assert rtl.read(0x00) == 0xA5
    first = rtl.transfer(b"\x00\x00", sclk_hz=1_000_000, cs_us=0)
    second = rtl.transfer(b"\x00\x00", sclk_hz=1_000_000, cs_us=0)
    assert first == b"\x00\xa5"
    assert second != b"\x00\xa5", (
        "the select line stayed low since the frame before, so the RTL ignored this one"
    )
    assert rtl.read(0x00) == 0xA5
    rtl.close()


def test_a_dead_simulator_is_an_error(sel_reg_sim):
    rtl = RtlSelectRegister(sel_reg_sim)
    rtl.close()
    with pytest.raises(RuntimeError):
        rtl.transfer(b"\x00\x00", sclk_hz=1_000_000, cs_us=1)
    assert rtl.close() is None


def test_a_simulator_image_that_does_not_exist_is_an_error(tmp_path):
    with pytest.raises(RuntimeError):
        RtlSelectRegister(tmp_path / "missing.vvp")
