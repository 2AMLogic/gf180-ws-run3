"""Power-up, reset, clock, the readouts and the monitors."""

from __future__ import annotations

import pytest
from wsboard import (
    Board,
    BoardTimeout,
    ClockState,
    Ina228Model,
    Lm75bModel,
    NotFitted,
    NotReady,
    RingOscillatorReading,
    Supplies,
)


def script_monitors(link, *, current_a=1e-3, temperature_c=23.5):
    link.hardware.adc_millivolts = {
        "VDIE_MON": 1650,
        "VPP_MON": 500,
        "VPROG_MON": 1500,
        "PUMP_MON": 800,
    }
    link.hardware.i2c_devices = {
        Ina228Model.address: Ina228Model(current_a),
        Lm75bModel.address: Lm75bModel(temperature_c),
    }
    link.hardware.inputs["READY"] = True
    link.hardware.edge_counts["RO_OUT"] = 1234567


def names(link, kinds=("write", "clock")):
    return [
        f"{event[2]}={event[3]}" for event in link.hardware.events if event[1] in kinds
    ]


def time_of(link, kind, name, value):
    return next(
        e[0]
        for e in link.hardware.events
        if e[1] == kind and e[2] == name and e[3] == value
    )


def test_power_up_sequences_supply_clock_reset_select(link, board):
    assert link.query("PWR UP") == "OK PWR UP"
    order = names(link)
    assert (
        order.index("DIE_EN=True")
        < order.index("CLK=(True, 25000000)")
        < order.index("RST_N=True")
    )
    shifts = [e for e in link.hardware.events if e[1] == "shift"]
    assert time_of(link, "write", "RST_N", True) < shifts[0][0]
    assert [shift[2] for shift in shifts] == ["SEL"] * 4
    assert [shift[3][0] for shift in shifts] == [
        b"\x80\x00",
        b"\x81\x00",
        b"\x00\x00",
        b"\x01\x00",
    ]
    reset_low = time_of(link, "write", "RST_N", False)
    assert time_of(link, "write", "RST_N", True) - reset_low >= 1000
    status = board.status()
    assert status.power_on and status.clock_on and status.sel_zero
    assert status.clock_khz == 25000 and board.clock() == ClockState(True, 25000)
    assert board.power_on()
    assert link.die.errors == [] and link.hardware.errors == []


def test_power_up_waits_for_power_good(link):
    link.hardware.power_good = False
    assert link.query("PWR UP") == "ERR 8 TIMEOUT"
    assert link.hardware.level("DIE_EN") is False
    assert link.hardware.time_us >= 1_000_000
    with pytest.raises(BoardTimeout):
        Board(link).power_up()
    link.hardware.power_good = True
    assert link.query("PWR UP") == "OK PWR UP"
    board = Board(link)
    board.power_up()
    assert board.power_on()


def test_a_die_that_does_not_answer_is_not_ready(link, board):
    def dead(mosi, *, sclk_hz, cs_us):
        return b"\xff\xff"

    link.die.blocks["SEL"].transfer = dead
    with pytest.raises(NotReady):
        board.power_up()
    assert link.hardware.level("DIE_EN") is False
    assert not board.power_on()


def test_reset_pulses_reset_and_clears_the_select_register(link, board):
    board.power_up()
    board.select_register.commit(addr=0x3FF, ro_en=True)
    link.hardware.events.clear()
    link.die.frames.clear()
    assert link.query("RST") == "OK RST"
    order = names(link)
    assert order.index("RST_N=False") < order.index("RST_N=True")
    assert (
        time_of(link, "write", "RST_N", True) - time_of(link, "write", "RST_N", False)
        >= 1000
    )
    shifts = [e for e in link.hardware.events if e[1] == "shift"]
    assert time_of(link, "write", "RST_N", True) < shifts[0][0]
    assert [f.select for f in link.die.frames] == ["SEL"] * 4
    assert [shift[3][0] for shift in shifts] == [
        b"\x80\x00",
        b"\x81\x00",
        b"\x00\x00",
        b"\x01\x00",
    ]
    assert board.select_register.selection().all_branches_open
    assert board.status().sel_zero


def test_reset_runs_the_clock_when_it_was_off_and_stops_it_after(link, board):
    board.power_up()
    board.clock_off()
    link.hardware.events.clear()
    board.reset()
    clocks = [event[3] for event in link.hardware.events if event[1] == "clock"]
    assert clocks == [(True, 25000000), (False, 25000000)]
    assert not board.clock().on


def test_clock_frequency_and_state(link, board):
    with pytest.raises(NotReady):
        board.clock_on()
    board.power_up()
    assert board.set_clock_khz(100) == 100
    assert board.clock() == ClockState(True, 100)
    assert link.hardware.clock_hz == 100_000
    board.clock_off()
    # 150 MHz / round(150_000 / 12_345) = 150 MHz / 12 = 12_500 kHz.
    assert board.set_clock_khz(12345) == 12500
    assert board.clock() == ClockState(False, 12500)
    assert link.hardware.clock_on is False
    board.clock_on()
    assert link.hardware.clock_hz == 12_500_000
    board.set_clock_khz(25000)
    assert board.status().clock_khz == 25000


def test_readouts(link, board):
    with pytest.raises(NotReady):
        board.ready()
    with pytest.raises(NotReady):
        board.ring_oscillator()
    board.power_up()
    script_monitors(link)
    assert board.ready() is True
    assert board.ring_oscillator() == RingOscillatorReading(1234567, 1000, 1234567)
    assert board.ring_oscillator(100).frequency_hz == 12345670
    assert board.query("RO? GATE 500") == "RO count=1234567 gate_ms=500 freq_hz=2469134"
    link.hardware.inputs["READY"] = False
    assert board.ready() is False


def test_monitors_are_scaled_by_their_dividers(link, board):
    # begin() already configured the fitted INA228 to ADCRANGE=1 (CONFIG=0x0010).
    assert any(
        event[1:3] == ("i2c_write", "0x40") and event[3] == (0x00, b"\x00\x10", True)
        for event in link.hardware.events
    )
    link.hardware.events.clear()
    script_monitors(link)
    assert board.monitors() == {
        "VDIE_MON": 3300,
        "VPP_MON": 3833,
        "VPROG_MON": 2750,
        "PUMP_MON": 3984,  # 800 mV * 2.002 M / 402 k
    }
    assert board.supplies() == Supplies(3300, 1_000_381)
    assert board.temperature_mc() == 23_500
    link.hardware.i2c_devices[Lm75bModel.address].temperature_c = -10.0
    assert board.temperature_mc() == -10_000
    link.hardware.i2c_devices[Ina228Model.address].current_a = -0.25
    assert board.supplies() == Supplies(3300, -250_000_000)
    reads = [event for event in link.hardware.events if event[1] == "i2c"]
    assert [(event[2], event[3]) for event in reads] == [
        ("0x40", (0x00, 2, True)),
        ("0x40", (0x04, 3, True)),
        ("0x48", (0x00, 2, True)),
        ("0x48", (0x00, 2, True)),
        ("0x40", (0x00, 2, True)),
        ("0x40", (0x04, 3, True)),
    ]
    # Fresh power-on INA228 from script_monitors() had ADCRANGE=0, so the first
    # SUPPLIES? wrote CONFIG=0x0010 once; the second did not need to rewrite it.
    writes = [event for event in link.hardware.events if event[1] == "i2c_write"]
    assert [(event[2], event[3]) for event in writes] == [
        ("0x40", (0x00, b"\x00\x10", True)),
    ]


def test_monitor_conversions_match_datasheet_register_words(link, board):
    class RawTemp:
        def __init__(self, word: bytes) -> None:
            self.word = word

        def read(self, reg: int, count: int) -> bytes | None:
            return self.word if (reg, count) == (0x00, 2) else None

    class RawShunt:
        def __init__(self, word: bytes) -> None:
            self.word = word
            self.config = b"\x00\x00"
            self.writes: list[tuple[int, bytes]] = []

        def write(self, reg: int, data: bytes) -> bool:
            self.writes.append((reg, data))
            if reg == 0x00 and len(data) == 2:
                self.config = data
                return True
            return False

        def read(self, reg: int, count: int) -> bytes | None:
            if (reg, count) == (0x00, 2):
                return self.config
            if (reg, count) == (0x04, 3):
                return self.word
            return None

    # LM75/LM75B datasheet values: 256 counts/°C left-justified in 16 bits.
    for raw_word, expected_mc in (
        (b"\x19\x00", 25_000),  # +25.0 °C
        (b"\x17\x80", 23_500),  # +23.5 °C
        (b"\xf6\x00", -10_000),  # -10.0 °C
        (b"\xff\x80", -500),  # -0.5 °C
        (b"\x00\x20", 125),  # +0.125 °C (LM75B 11-bit LSB)
    ):
        link.hardware.i2c_devices[Lm75bModel.address] = RawTemp(raw_word)
        assert board.temperature_mc() == expected_mc

    # INA228 datasheet VSHUNT (0x04, 20-bit signed left-justified) at ADCRANGE=1
    # (78.125 nV/LSB) across the 0.082 Ω shunt:
    # +1050 LSB -> 1050 * 625 * 1000 // (8 * 82) = 1_000_381 nA
    # -262400 LSB -> -262400 * 625 * 1000 // (8 * 82) = -250_000_000 nA
    raw_shunt = RawShunt(b"\x00\x41\xa0")
    link.hardware.i2c_devices[Ina228Model.address] = raw_shunt
    assert board.supplies().current_nanoamps == 1_000_381
    assert raw_shunt.writes == [(0x00, b"\x00\x10")]
    raw_shunt.word = b"\xbf\xf0\x00"
    assert board.supplies().current_nanoamps == -250_000_000
    assert raw_shunt.writes == [(0x00, b"\x00\x10")]


def test_a_monitor_that_does_not_answer_is_not_fitted(link, board):
    del link.hardware.i2c_devices[Ina228Model.address]
    assert link.query("SUPPLIES?") == "ERR 6 NOT FITTED"
    with pytest.raises(NotFitted):
        board.supplies()
    assert board.temperature_mc() == 23_500
    del link.hardware.i2c_devices[Lm75bModel.address]
    assert link.query("TEMP?") == "ERR 6 NOT FITTED"
    with pytest.raises(NotFitted):
        board.temperature_mc()
    link.hardware.i2c_devices[Ina228Model.address] = Ina228Model(1e-3)
    assert board.supplies().current_nanoamps == 1_000_381
