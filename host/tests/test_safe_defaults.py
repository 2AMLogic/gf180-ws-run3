"""Safe defaults: at power-up, after a USB disconnect, and after SAFE and PWR DOWN."""

from __future__ import annotations

import pytest
from wsboard import SELECTS, NotReady, TransportError

ALL_HIGH = dict.fromkeys(SELECTS, True)
DISARMED = {"VPP": False, "VPROG": False}


def select_levels(link):
    return {name: link.hardware.level(f"CS_N_{name}") for name in SELECTS}


def assert_safe(link):
    hardware = link.hardware
    assert select_levels(link) == ALL_HIGH
    assert hardware.hv_armed == DISARMED
    assert hardware.pump_shorted
    assert hardware.level("SPI_SCLK") is False
    assert hardware.level("SPI_MOSI") is False


def assert_select_register_zero(link):
    select = link.die.blocks["SEL"]
    assert select.all_branches_open
    assert (select.read(select.SEL0), select.read(select.SEL1)) == (0, 0)


def test_safe_at_power_up(link, board):
    assert_safe(link)
    assert_select_register_zero(link)
    hardware = link.hardware
    assert hardware.level("DIE_EN") is False
    assert hardware.level("RST_N") is False
    assert hardware.clock_on is False
    status = board.status()
    assert not status.power_on and not status.clock_on and not status.sel_zero
    assert status.selects_high == ALL_HIGH and status.hv_armed == DISARMED


def arm_everything(board):
    board.hv_arm("VPP")
    board.hv_arm("VPROG")
    board.pump_measure()


def select_something(board):
    board.select_register.commit(addr=0x155, meas_en=True, ro_en=True, ro_read=True)


@pytest.mark.parametrize("clock_on", [True, False])
def test_usb_disconnect_returns_to_the_safe_state(link, board, clock_on):
    board.power_up()
    select_something(board)
    board.clock_on() if clock_on else board.clock_off()
    arm_everything(board)
    assert link.hardware.hv_armed == {"VPP": True, "VPROG": True}
    assert not link.hardware.pump_shorted
    assert not link.die.blocks["SEL"].all_branches_open

    link.set_link(False)

    assert_safe(link)
    assert_select_register_zero(link)
    assert link.hardware.clock_on is clock_on
    assert link.hardware.level("DIE_EN") is True
    with pytest.raises(TransportError):
        board.status()
    with pytest.raises(TransportError):
        link.feed("*IDN?\n")

    link.set_link(True)

    status = board.status()
    assert status.power_on and status.clock_on is clock_on and status.sel_zero
    assert status.selects_high == ALL_HIGH
    assert status.hv_armed == DISARMED and not status.pump_measuring
    assert board.hv_state() == DISARMED and board.pump_measuring() is False
    board.clock_on()
    assert board.select_register.selection().all_branches_open
    assert link.die.errors == [] and link.hardware.errors == []


def test_a_partial_line_is_dropped_at_reconnect(link, board):
    board.power_up()
    assert link.feed("PWR") == []
    link.set_link(False)
    link.set_link(True)
    assert link.feed("\n") == ["ERR 1 UNKNOWN COMMAND"]
    assert board.power_on()


def test_disconnect_while_unpowered_keeps_the_die_off(link, board):
    link.set_link(False)
    assert_safe(link)
    assert link.hardware.level("DIE_EN") is False
    link.set_link(True)
    assert not board.power_on()


def test_arming_needs_the_die_powered(link, board):
    with pytest.raises(NotReady):
        board.hv_arm("VPP")
    assert board.hv_state() == DISARMED


def test_safe_command(link, board):
    board.power_up()
    select_something(board)
    arm_everything(board)
    board.query("SAFE")
    assert_safe(link)
    assert_select_register_zero(link)
    assert board.status().power_on
    assert link.die.errors == [] and link.hardware.errors == []


def test_power_down_is_safe(link, board):
    board.power_up()
    arm_everything(board)
    board.power_down()
    assert_safe(link)
    hardware = link.hardware
    assert hardware.level("DIE_EN") is False
    assert hardware.level("RST_N") is False
    assert hardware.clock_on is False
    assert not board.power_on()


def test_disarming_one_path_leaves_the_other(link, board):
    board.power_up()
    board.hv_arm("VPP")
    board.hv_disarm("VPROG")
    assert board.hv_state() == {"VPP": True, "VPROG": False}
    assert link.hardware.hv_armed == {"VPP": True, "VPROG": False}
    board.hv_disarm("VPP")
    assert board.hv_state() == DISARMED
    board.hv_arm("VPROG")
    board.pump_short()
    assert board.pump_measuring() is False and link.hardware.pump_shorted
    assert board.hv_state() == {"VPP": False, "VPROG": True}


def test_power_up_disarms_what_was_armed(link, board):
    board.power_up()
    select_something(board)
    arm_everything(board)
    board.power_down()
    board.power_up()
    assert_safe(link)
    assert_select_register_zero(link)


ALL_LED_SIGNALS = ("LED_EN", "STATUS_LED", "LID_LED", "CLK_LED", "SPI_LED", "FAULT_LED")


def test_lid_interlock_and_software_darkenable_bringup_leds(link, board):
    assert board.lid_closed() is True
    assert link.hardware.level("LID_LED") is True
    link.hardware.inputs["LID_CLOSED_N"] = True
    assert board.lid_closed() is False
    assert link.hardware.level("LID_LED") is False
    link.hardware.inputs["LID_CLOSED_N"] = False
    assert board.lid_closed() is True
    assert link.hardware.level("LID_LED") is True

    assert board.leds_enabled() is True
    assert link.hardware.level("LED_EN") is True
    assert link.hardware.level("STATUS_LED") is False
    assert link.hardware.level("CLK_LED") is False
    assert link.hardware.level("FAULT_LED") is False
    board.power_up()
    assert link.hardware.level("STATUS_LED") is True
    assert link.hardware.level("CLK_LED") is True
    assert link.hardware.level("SPI_LED") is True  # 50 ms stretched pulse from clearSelectRegister()

    # After >= 50 ms of elapsed time, poll() clears the stretched SPI_LED pulse
    link.hardware.callbacks.delay_ms(None, 0)
    board.ring_oscillator(55)
    link.poll()
    assert link.hardware.level("SPI_LED") is False

    # Turning LEDs OFF immediately quenches every single LED pin — and keeps them dark
    # even during active SPI XFER, CLK toggling, PUMP MEASURE, HV ARM, or faults!
    board.transfer("SEL", b"\x00\x00")
    assert link.hardware.level("SPI_LED") is True
    board.set_leds(False)
    assert board.leds_enabled() is False
    for sig in ALL_LED_SIGNALS:
        assert link.hardware.level(sig) is False, sig

    board.transfer("SEL", b"\x00\x00")
    board.pump_measure()
    board.hv_arm("VPP")
    board.hv_arm("VPROG")
    for sig in ALL_LED_SIGNALS:
        assert link.hardware.level(sig) is False, f"{sig} must stay dark during testing with LED OFF"
    board.hv_disarm()
    board.pump_short()

    board.set_leds(True)
    assert board.leds_enabled() is True
    assert link.hardware.level("LED_EN") is True
    assert link.hardware.level("STATUS_LED") is True
    assert link.hardware.level("LID_LED") is True
    assert link.hardware.level("CLK_LED") is True
    assert link.hardware.level("SPI_LED") is False

    # Refusing HV ARM with open lid (and/or opening lid while armed) latches FAULT_LED on webcam;
    # PWR DOWN / SAFE clears fault and forces every LED dark
    link.hardware.inputs["LID_CLOSED_N"] = True
    with pytest.raises(NotReady):
        board.query("HV", "ARM", "VPP")
    assert link.hardware.level("FAULT_LED") is True
    link.hardware.inputs["LID_CLOSED_N"] = False
    board.power_down()
    for sig in ALL_LED_SIGNALS:
        assert link.hardware.level(sig) is False, sig
    board.set_leds(True)
    assert link.hardware.level("FAULT_LED") is False


@pytest.mark.parametrize("command", [("PWR", "UP"), ("RST",)], ids=["power-up", "reset"])
def test_lid_trip_stays_latched_through_bringup(link, board, command):
    board.power_up()
    board.hv_arm("VPP")
    link.hardware.inputs["LID_CLOSED_N"] = True
    link.poll()
    assert link.hardware.hv_armed == DISARMED
    assert link.hardware.level("FAULT_LED") is True

    link.hardware.inputs["LID_CLOSED_N"] = False
    board.query(*command)
    assert link.hardware.level("FAULT_LED") is True


def test_status_reports_lid_and_leds(link, board):
    assert board.status().lid_closed and board.status().leds_on
    link.hardware.inputs["LID_CLOSED_N"] = True
    assert not board.status().lid_closed
    board.set_leds(False)
    assert not board.status().leds_on
    link.hardware.inputs["LID_CLOSED_N"] = False
    board.set_leds(True)
    status = board.status()
    assert status.lid_closed and status.leds_on


def test_hv_arm_refused_with_lid_open(link, board):
    board.power_up()
    link.hardware.inputs["LID_CLOSED_N"] = True
    for path in ("VPP", "VPROG"):
        with pytest.raises(NotReady):
            board.hv_arm(path)
    assert link.hardware.level("VPP_EN") is False
    assert link.hardware.level("VPROG_EN") is False
    link.hardware.inputs["LID_CLOSED_N"] = False
    board.hv_arm("VPROG")
    assert link.hardware.level("VPROG_EN") is True


def test_lid_opening_while_armed_disarms_even_with_host_disconnected(link, board):
    board.power_up()
    board.hv_arm("VPP")
    board.hv_arm("VPROG")
    assert link.hardware.level("VPP_EN") and link.hardware.level("VPROG_EN")
    # The lid opens; the main-loop poll acts with no host command in flight.
    link.hardware.inputs["LID_CLOSED_N"] = True
    link.poll()
    assert link.hardware.level("VPP_EN") is False
    assert link.hardware.level("VPROG_EN") is False
    # Closing the lid again does not re-arm anything by itself.
    link.hardware.inputs["LID_CLOSED_N"] = False
    link.poll()
    assert link.hardware.level("VPP_EN") is False
    assert link.hardware.level("VPROG_EN") is False
    # With the host link down the poll still runs.
    board.hv_arm("VPP")
    link.set_link(False)
    assert link.hardware.level("VPP_EN") is False
    link.set_link(True)
    link.hardware.inputs["LID_CLOSED_N"] = True
    link.poll()
    assert link.hardware.level("VPP_EN") is False


def test_lid_opening_between_commands_disarms_before_the_next_reply(link, board):
    board.power_up()
    board.hv_arm("VPP")
    link.hardware.inputs["LID_CLOSED_N"] = True
    assert board.hv_state()["VPP"] is False
    assert link.hardware.level("VPP_EN") is False


@pytest.mark.parametrize("transition", ["safe", "power_down", "usb_drop"])
def test_leds_go_dark_on_safe_transitions(link, board, transition):
    board.power_up()
    board.set_leds(True)
    assert link.hardware.level("LED_EN") and link.hardware.level("STATUS_LED")
    if transition == "safe":
        board.safe()
    elif transition == "power_down":
        board.power_down()
    else:
        link.set_link(False)
        link.set_link(True)
    for sig in ALL_LED_SIGNALS:
        assert link.hardware.level(sig) is False, sig
    assert board.leds_enabled() is False
    assert board.status().leds_on is False
    # Power-up alone never turns them back on.
    if transition != "power_down":
        board.power_down()
    board.power_up()
    for sig in ALL_LED_SIGNALS:
        assert link.hardware.level(sig) is False, sig


def test_quiet_mode_dark_zero_clock_window_and_hv_interlock_guard(link, board):
    board.power_up()
    board.set_leds(True)
    assert board.clock().on is True
    assert link.hardware.level("LED_EN") is True
    assert link.hardware.level("STATUS_LED") is True

    # Never suspend Faraday-lid HV monitoring while VPP or VPROG is armed!
    board.hv_arm("VPP")
    with pytest.raises(NotReady):
        board.quiet(50)
    board.hv_disarm()
    board.hv_arm("VPROG")
    with pytest.raises(NotReady):
        board.quiet(50)
    board.hv_disarm()

    # With HV disarmed, QUIET extinguishes LEDs, parks CLK at 0 Hz during the sleep, and restores both.
    link.hardware.events.clear()
    t_before = link.hardware.time_us
    assert board.quiet(125) == 125
    assert link.hardware.time_us - t_before == 125_000
    events = link.hardware.events
    kinds_and_args = [(ev[1], ev[2], ev[3]) for ev in events]
    assert kinds_and_args == [
        ("write", "LED_EN", False),
        ("write", "STATUS_LED", False),
        ("write", "LID_LED", False),
        ("write", "CLK_LED", False),
        ("write", "SPI_LED", False),
        ("write", "FAULT_LED", False),
        ("clock", "CLK", (False, 0)),
        ("clock", "CLK", (True, 25_000_000)),
        ("write", "CLK_LED", True),
        ("write", "LED_EN", True),
        ("write", "STATUS_LED", True),
        ("write", "LID_LED", True),
        ("write", "CLK_LED", True),
        ("write", "SPI_LED", False),
        ("write", "FAULT_LED", False),
    ]
    assert events[7][0] - events[6][0] == 125_000
    # Restored after the sleep window
    assert link.hardware.clock_on is True
    assert link.hardware.clock_hz == 25_000_000
    assert link.hardware.level("LED_EN") is True
    assert link.hardware.level("STATUS_LED") is True
    assert link.hardware.level("LID_LED") is True
    assert link.hardware.level("CLK_LED") is True
    assert link.hardware.level("SPI_LED") is False
    assert link.hardware.level("FAULT_LED") is False
