"""Every malformed command gets the error reply the protocol tables name."""

from __future__ import annotations

import pytest
from wsboard import ERROR_CLASSES, PROTO_VERSION, Board, OutOfRange, ProtocolError

LONGEST_XFER = "XFER SEL " + "00" * 16

MALFORMED = [
    ("", 1),
    ("   ", 1),
    (" \t ", 1),
    ("FOO", 1),
    ("IDN", 1),
    ("*IDN", 1),
    ("RST?", 1),
    ("STATUS", 1),
    ("SAFE?", 1),
    ("PWR UPX", 3),
    ("\x01\x02", 1),
    ("*IDN? 1", 2),
    ("*idn? x", 2),
    ("STATUS? x", 2),
    ("SAFE now", 2),
    ("RST now", 2),
    ("PWR? x", 2),
    ("CLK? x", 2),
    ("READY? x", 2),
    ("MON? x", 2),
    ("SUPPLIES? x", 2),
    ("TEMP? x", 2),
    ("HV? x", 2),
    ("PUMP? x", 2),
    ("PWR", 2),
    ("PWR UP DOWN", 2),
    ("PWR NOW", 3),
    ("CLK", 2),
    ("CLK UP", 3),
    ("CLK ON 5", 2),
    ("CLK FREQ", 2),
    ("CLK FREQ abc", 3),
    ("CLK FREQ -5", 3),
    ("CLK FREQ 1.5", 3),
    ("CLK FREQ 0x10", 3),
    ("CLK FREQ 0", 4),
    ("CLK FREQ 99", 4),
    ("CLK FREQ 25001", 4),
    ("CLK FREQ 99999999999", 4),
    ("CLK FREQ 12 34", 2),
    ("XFER", 2),
    ("XFER SEL", 2),
    ("XFER SEL 00 11", 2),
    ("XFER XX 00", 3),
    ("XFER SEL 0", 3),
    ("XFER SEL zz", 3),
    ("XFER SEL 0g", 3),
    ("XFER SEL " + "00" * 17, 4),
    ("RO? 5", 3),
    ("RO? GATE", 2),
    ("RO? GATE abc", 3),
    ("RO? GATE 0", 4),
    ("RO? GATE 60001", 4),
    ("RO? GATE 5 6", 2),
    ("RO? FOO 5", 3),
    ("HV", 2),
    ("HV UP", 3),
    ("HV ARM", 2),
    ("HV ARM VPP X", 2),
    ("HV ARM XX", 3),
    ("HV ARM VPP VPROG", 2),
    ("HV FOO BAR", 3),
    ("HV DISARM X Y", 2),
    ("HV DISARM XX", 3),
    ("PUMP", 2),
    ("PUMP ON", 3),
    ("PUMP MEASURE X", 2),
    ("PUMP MEASURE SHORT", 2),
    ("QUIET", 2),
    ("QUIET 10 20", 2),
    ("QUIET abc", 3),
    ("QUIET -5", 3),
    ("QUIET 0", 4),
    ("QUIET 60001", 4),
]

MESSAGES = {
    1: "ERR 1 UNKNOWN COMMAND",
    2: "ERR 2 BAD ARGUMENT COUNT",
    3: "ERR 3 BAD ARGUMENT",
    4: "ERR 4 OUT OF RANGE",
    5: "ERR 5 NOT READY",
    6: "ERR 6 NOT FITTED",
    7: "ERR 7 TOO LONG",
    8: "ERR 8 TIMEOUT",
    9: "ERR 9 INTERNAL",
}


@pytest.mark.parametrize(
    ("line", "code"), MALFORMED, ids=[repr(line) for line, _ in MALFORMED]
)
def test_malformed_command_gets_its_error(link, line, code):
    assert link.query(line) == MESSAGES[code]


def test_malformed_command_raises_the_matching_exception(link):
    with pytest.raises(OutOfRange):
        Board(link).set_clock_khz(99)
    with pytest.raises(ProtocolError) as raised:
        Board(link).query("XFER", "SEL", "zz")
    assert (raised.value.code, raised.value.message) == (3, "BAD ARGUMENT")
    assert set(MESSAGES) == set(ERROR_CLASSES) == set(range(1, 10))


def test_the_board_recovers_after_errors(link):
    link.query("FOO")
    link.query("PWR UP")
    assert link.query("PWR?") == "OK PWR ON"


def test_lowercase_and_extra_whitespace_are_accepted(link):
    assert link.query("  pwr\tup  ") == "OK PWR UP"
    assert link.query("*idn?").startswith("OK IDN ")


def test_every_well_formed_command_answers_ok(link):
    board = Board(link)
    board.power_up()
    for line in (
        "*IDN?",
        "STATUS?",
        "PWR?",
        "CLK ON",
        "CLK OFF",
        "CLK ON",
        "CLK FREQ 25000",
        "CLK?",
        "XFER SEL 8000",
        "XFER SEL 0000",
        LONGEST_XFER,
        "RO?",
        "RO? GATE 1",
        "RO? GATE 60000",
        "READY?",
        "MON?",
        "SUPPLIES?",
        "TEMP?",
        "HV ARM VPP",
        "HV DISARM VPP",
        "HV ARM VPROG",
        "HV?",
        "HV DISARM",
        "PUMP MEASURE",
        "PUMP?",
        "PUMP SHORT",
        "QUIET 1",
        "QUIET 60000",
        "RST",
        "SAFE",
        "PWR DOWN",
    ):
        assert link.query(line).startswith("OK "), line
    assert len(LONGEST_XFER) <= 128


def test_identification_names_the_protocol_version(link):
    reply = link.query("*IDN?")
    vendor, model, serial, firmware, version = reply[len("OK IDN ") :].split(",")
    assert (vendor, model, serial, int(version)) == (
        "2AMLogic",
        "gf180-run3-testboard",
        "SIM",
        PROTO_VERSION,
    )
    assert firmware


def test_line_framing(link):
    assert link.feed("*IDN?\r\n") == [link.query("*IDN?")]
    assert link.feed("*IDN?\r") == [link.query("*IDN?")]
    assert link.feed("*IDN?\n") == [link.query("*IDN?")]
    assert link.feed("*IDN?\n\n") == [link.query("*IDN?"), MESSAGES[1]]
    assert link.feed("*I") == []
    assert link.feed("DN? PWR?\n") == [MESSAGES[2]]
    two = link.feed("PWR UP\nPWR?\n")
    assert two == ["OK PWR UP", "OK PWR ON"]


def test_a_line_longer_than_the_limit_is_rejected_once(link):
    assert link.feed("A" * 128 + "\n") == [MESSAGES[1]]
    assert link.feed("A" * 129 + "\n") == [MESSAGES[7]]
    assert link.feed("A" * 400 + "\n" + "PWR?\n") == [MESSAGES[7], "OK PWR OFF"]
    assert link.feed("PWR " + " " * 200 + "UP\n") == [MESSAGES[7]]
