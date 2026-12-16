"""Select by select: a frame reaches one block, with one select low, and reads back."""

from __future__ import annotations

import pytest
from wsboard import SELECTS, Board, NotReady, ProtocolViolation, encode_frame

BLOCKS = {"AF": "antifuse", "EF": "efuse", "AUX": "aux", "SEL": "select_register"}
POWER_UP_FRAMES = 4


def shifts(link):
    return [event for event in link.hardware.events if event[1] == "shift"]


@pytest.mark.parametrize("select", ("AF", "EF", "AUX"))
def test_write_and_read_back_reach_the_block_behind_the_select(board, link, select):
    board.power_up()
    block = getattr(board, BLOCKS[select])
    block.write_register(0x12, 0x5A)
    assert block.read_register(0x12) == 0x5A

    frames = link.die.frames[POWER_UP_FRAMES:]
    assert [(f.select, f.mosi, f.miso) for f in frames] == [
        (select, bytes([0x92, 0x5A]), b"\x00\x00"),
        (select, bytes([0x12, 0x00]), b"\x00\x5a"),
    ]
    assert_select_writes(link, select, [False, True, False, True])
    assert all(link.hardware.level(f"CS_N_{name}") for name in SELECTS)
    assert link.die.errors == [] and link.hardware.errors == []


def test_select_register_frames_commit_and_read_back(board, link):
    board.power_up()
    board.select_register.commit(addr=0x2A5, meas_en=True)
    assert board.select_register.selection().addr == 0x2A5
    frames = link.die.frames[POWER_UP_FRAMES:]
    assert [(f.select, f.mosi, f.miso) for f in frames] == [
        ("SEL", bytes([0x80, 0xA5]), b"\x00\x00"),
        ("SEL", bytes([0x81, 0x06]), b"\x00\x00"),
        ("SEL", bytes([0x00, 0x00]), b"\x00\xa5"),
        ("SEL", bytes([0x01, 0x00]), b"\x00\x06"),
    ]
    assert_select_writes(link, "SEL", [False, True] * 4)
    assert link.die.errors == [] and link.hardware.errors == []


POWER_UP_TOGGLES = [False, True] * 4


def assert_select_writes(link, select, toggles):
    for name in SELECTS:
        written = link.hardware.writes(f"CS_N_{name}")
        expected = POWER_UP_TOGGLES if name == "SEL" else []
        assert written[:2] == [True, True], (
            "selects high at start-up and again at power-up"
        )
        assert written[2:] == expected + (toggles if name == select else [])


def test_the_other_blocks_see_nothing(board, link):
    board.power_up()
    board.efuse.write_register(0x01, 0x77)
    for name in ("AF", "AUX", "SEL"):
        assert link.die.blocks[name].registers[0x01] == 0
    assert board.antifuse.read_register(0x01) == 0
    assert board.efuse.read_register(0x01) == 0x77


def test_one_select_low_at_a_time_and_the_clock_limits_sclk(board, link):
    board.power_up()
    for khz in (25000, 8000, 1000, 100):
        board.set_clock_khz(khz)
        for select in SELECTS:
            board.transfer(select, b"\x00\x00")
    frames = link.die.frames[POWER_UP_FRAMES:]
    n = len(SELECTS)
    assert [f.sclk_hz for f in frames[:n]] == [1_000_000] * n
    # 8000 kHz quantises to 150 MHz / 19 = 7_894_736 Hz -> CLK/8 = 986_842 Hz.
    assert [f.sclk_hz for f in frames[n : 2 * n]] == [986_842] * n
    assert [f.sclk_hz for f in frames[2 * n : 3 * n]] == [125_000] * n
    assert [f.sclk_hz for f in frames[-n:]] == [12_500] * n
    assert [event[2] for event in shifts(link)[POWER_UP_FRAMES:]] == list(SELECTS) * 4
    assert link.die.errors == [] and link.hardware.errors == []


def test_select_is_held_low_around_the_frame(board, link):
    board.power_up()
    board.set_clock_khz(1000)
    board.transfer("AF", b"\x11\x22")
    board.transfer("AF", b"\x11\x22")
    events = link.hardware.events
    cs_low = [e for e in events if e[1:3] == ("write", "CS_N_AF") and e[3] is False][-1]
    shift = shifts(link)[-1]
    previous_cs_high, cs_high = [
        e for e in events if e[1:3] == ("write", "CS_N_AF") and e[3] is True
    ][-2:]
    settle = shift[3][3]
    half_period = 1_000_000 // (2 * shift[3][2])
    assert (settle, half_period) == (4, 4)
    # The STM32 gets time to observe both CS edges. After the shift, the die
    # still gets the original four-cycle hold before CS releases.
    assert cs_low[0] - previous_cs_high[0] == settle + 16
    assert shift[0] - cs_low[0] == 16
    frame_us = len(b"\x11\x22") * 16 * 2 * half_period
    assert cs_high[0] - shift[0] == settle + frame_us


def test_raw_frames(board, link):
    board.power_up()
    assert board.transfer("AUX", b"\x00") == b"\x00"
    assert board.transfer("AUX", bytes(range(16))) == bytes(16)
    assert board.transfer("SEL", encode_frame(0x00, 0x21)) == b"\x00\x00"
    with pytest.raises(ValueError):
        board.transfer("sel", encode_frame(0x00, 0x21))
    assert board.transfer("SEL", encode_frame(0x01, 0x00)) == b"\x00\x00"
    assert board.read_register("SEL", 0x00) == 0x21
    assert [len(f.mosi) for f in link.die.frames[POWER_UP_FRAMES:]] == [1, 16, 2, 2, 2]
    assert link.die.blocks["AUX"].errors == ["1-byte frame", "16-byte frame"]


def test_frames_need_the_die_powered_and_clocked(board, link):
    with pytest.raises(NotReady):
        board.transfer("AF", b"\x00\x00")
    board.power_up()
    board.clock_off()
    assert link.query("XFER AF 0000") == "ERR 5 NOT READY"
    board.power_down()
    with pytest.raises(NotReady):
        board.read_register("AF", 0)


def test_the_host_refuses_what_the_bus_cannot_carry(board):
    board.power_up()
    with pytest.raises(ValueError):
        board.transfer("XX", b"\x00")
    with pytest.raises(ValueError):
        board.transfer("AF", b"")
    with pytest.raises(ValueError):
        board.transfer("AF", bytes(17))
    with pytest.raises(ValueError):
        board.write_register("AF", 0x80, 0)
    with pytest.raises(ValueError):
        board.write_register("AF", 0, 256)


def test_a_reply_of_the_wrong_length_is_a_violation(link):
    class Truncated:
        def query(self, line):
            return "OK XFER 00" if line.startswith("XFER") else link.query(line)

    board = Board(Truncated(), check_version=False)
    link.query("PWR UP")
    with pytest.raises(ProtocolViolation):
        board.transfer("AF", b"\x00\x00")
