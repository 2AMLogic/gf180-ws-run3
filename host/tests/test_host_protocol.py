"""The host library's own protocol handling, over a recording transport."""

from __future__ import annotations

import time
from typing import ClassVar

import pytest
from wsboard import (
    ERROR_CLASSES,
    PROTO_VERSION,
    SELECTS,
    Board,
    InstrumentHooks,
    ProtocolVersionError,
    ProtocolViolation,
    RingOscillatorReading,
    Selection,
    SelectRegisterBlock,
    SerialTransport,
    Transport,
    TransportError,
    TransportTimeout,
)

WELL_FORMED = {
    "CLK FREQ": "OK CLK 1000",
    "CLK?": "OK CLK ON 1000",
    "RO?": "OK RO count=4 gate_ms=250 freq_hz=16",
    "MON?": "OK MON VDIE_MON=0",
    "SUPPLIES?": "OK SUPPLIES VDIE_MON=0 i_nA=0",
    "TEMP?": "OK TEMP 23500",
    "LID?": "OK LID CLOSED",
    "HV ARM": "OK HV VPP ARMED",
    "HV DISARM": "OK HV DISARMED",
    "HV?": "OK HV VPP DISARMED VPROG DISARMED",
    "PUMP?": "OK PUMP SHORTED",
    "PWR?": "OK PWR OFF",
    "READY?": "OK READY 0",
    "QUIET": "OK QUIET 250",
}


class Recorder:
    """A transport that answers from a script and records every line it was asked.

    A line nobody scripted gets ``OK``, or the well-formed reply of its verb when
    the method reads the reply.
    """

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.lines: list[str] = []

    def query(self, line: str) -> str:
        self.lines.append(line)
        if self.replies:
            return self.replies.pop(0)
        words = line.split()
        if words[:2] in (["HV", "ARM"], ["HV", "DISARM"]) and len(words) == 3:
            return f"OK HV {words[2]} {'ARMED' if words[1] == 'ARM' else 'DISARMED'}"
        if words[0] == "XFER":
            return "OK XFER " + "00" * (len(words[2]) // 2)
        for prefix, reply in WELL_FORMED.items():
            if line.startswith(prefix):
                return reply
        return "OK"


def board_with(*replies: str, **kwargs) -> tuple[Board, Recorder]:
    transport = Recorder(*replies)
    return Board(transport, check_version=False, **kwargs), transport


def test_the_board_identifies_itself_and_checks_the_version():
    board, transport = board_with(f"OK IDN v,m,s,1.0,{PROTO_VERSION}")
    assert board.identify().protocol_version == PROTO_VERSION
    assert transport.lines == ["*IDN?"]
    board, _ = board_with("OK IDN v,m,s,1.0,2")
    assert board.identify().protocol_version == 2, (
        "identify() reports; the constructor checks"
    )


def test_construction_checks_the_version():
    with pytest.raises(ProtocolVersionError):
        Board(Recorder("OK IDN v,m,s,1.0,7"))
    Board(Recorder("OK IDN v,m,s,1.0,7"), check_version=False)


def test_errors_and_violations():
    board, _ = board_with("ERR 5 NOT READY")
    with pytest.raises(ERROR_CLASSES[5]):
        board.power_up()
    for reply in (
        "ok",
        "FINE",
        "OK",
        "ERR x y",
        "ERR 12 NOPE",
        "ERR 1",
        "READY 1",
        "OK  extra",
    ):
        board, _ = board_with(reply)
        with pytest.raises(ProtocolViolation):
            board.identify()


def test_status_parsing():
    reply = "OK STATUS pwr=on clk=off clk_khz=25000 cs=HLLHH hv_vpp=armed hv_vprog=disarmed pump=measuring sel_zero=1 lid=open leds=on"
    board, _ = board_with(reply)
    status = board.status()
    assert status.power_on and not status.clock_on and status.clock_khz == 25000
    assert status.selects_high == dict(zip(SELECTS, (True, False, False, True, True)))
    assert status.hv_armed == {"VPP": True, "VPROG": False}
    assert status.pump_measuring and status.sel_zero
    assert not status.lid_closed and status.leds_on
    for broken in (
        "OK STATUS pwr=on clk=off clk_khz=25000 cs=HL hv_vpp=armed hv_vprog=disarmed pump=measuring sel_zero=1",
        "OK STATUS pwr=on clk=off clk_khz=x cs=HHHHH hv_vpp=armed hv_vprog=disarmed pump=measuring sel_zero=1",
        "OK STATUS pwr=on clk=off clk_khz=1 cs=HHHHH hv_vpp=armed hv_vprog=disarmed pump=maybe sel_zero=1",
        "OK STATUS pwr=on clk=off clk_khz=1 cs=HHHHH hv_vpp=armed pump=shorted sel_zero=1",
        "OK STATUS pwr=on clk=off clk_khz=1 cs=HHHHH hv_vpp=armed hv_vprog=disarmed pump=shorted sel_zero=1 lid=ajar leds=on",
        "OK STATUS pwr on",
        "OK STATE pwr=on",
    ):
        board, _ = board_with(broken)
        with pytest.raises(ProtocolViolation):
            board.status()


def test_legacy_status_remains_readable_without_lid_or_led_capabilities():
    transport = Recorder(
        "OK IDN 2AMLogic,gf180-run3-testboard,SIM,0.1.0,1",
        "OK STATUS pwr=off clk=off clk_khz=25000 cs=HHHHH hv_vpp=disarmed hv_vprog=disarmed pump=shorted sel_zero=0",
        "ERR 1 UNKNOWN COMMAND",
        "ERR 1 UNKNOWN COMMAND",
    )
    board = Board(transport)
    status = board.status()
    assert not status.power_on and not status.clock_on and status.clock_khz == 25000
    assert all(status.selects_high.values())
    assert status.hv_armed == {"VPP": False, "VPROG": False}
    assert not status.pump_measuring and not status.sel_zero
    assert status.lid_closed is None and status.leds_on is None
    with pytest.raises(ERROR_CLASSES[1]):
        board.hv_arm("VPP")
    with pytest.raises(ERROR_CLASSES[1]):
        board.enter_dark_mode()
    assert transport.lines == ["*IDN?", "STATUS?", "LID?", "LED OFF"]


def test_reply_grammar():
    board, _ = board_with("OK IDN v,m,s,1.0,1 extra")
    with pytest.raises(ProtocolViolation):
        board.identify()
    board, _ = board_with("OK IDN v,m,s,1.0")
    with pytest.raises(ProtocolViolation):
        board.identify()
    board, _ = board_with("OK READY maybe")
    with pytest.raises(ProtocolViolation):
        board.ready()
    board, _ = board_with("OK RO count=1 gate_ms=10")
    with pytest.raises(ProtocolViolation):
        board.ring_oscillator(10)
    board, _ = board_with("OK RO count=1 gate_ms=5 freq_hz=1")
    with pytest.raises(ProtocolViolation):
        board.ring_oscillator(10)
    board, _ = board_with("OK CLK sideways 25000")
    with pytest.raises(ProtocolViolation):
        board.clock()
    board, _ = board_with("OK HV VPP ARMED")
    with pytest.raises(ProtocolViolation):
        board.hv_state()
    board, _ = board_with("OK HV VPP ARMED VPROG MAYBE")
    with pytest.raises(ProtocolViolation):
        board.hv_state()
    board, _ = board_with("OK PUMP sideways")
    with pytest.raises(ProtocolViolation):
        board.pump_measuring()
    board, _ = board_with("OK SUPPLIES VDIE_MON=1")
    with pytest.raises(ProtocolViolation):
        board.supplies()
    board, _ = board_with("OK MON VDIE_MON")
    with pytest.raises(ProtocolViolation):
        board.monitors()
    board, _ = board_with("OK LID CLOSED", "OK HV VPROG ARMED")
    with pytest.raises(ProtocolViolation):
        board.hv_arm("VPP")
    board, _ = board_with("OK LID CLOSED", "OK HV VPP ARMED")
    board.hv_arm("VPP")
    board, _ = board_with("OK HV VPROG DISARMED")
    with pytest.raises(ProtocolViolation):
        board.hv_disarm("VPP")
    board, _ = board_with("OK HV VPP DISARMED")
    with pytest.raises(ProtocolViolation):
        board.hv_disarm()
    board, _ = board_with("OK TEMP warm")
    with pytest.raises(ProtocolViolation):
        board.temperature_mc()
    board, _ = board_with("OK TEMP --5")
    with pytest.raises(ProtocolViolation):
        board.temperature_mc()


def test_commands_are_built_as_the_spec_writes_them():
    board, transport = board_with()
    board.query("*IDN?")
    board.safe()
    board.power_up()
    board.power_down()
    board.reset()
    board.clock_on()
    board.clock_off()
    board.set_clock_khz(1000)
    board.ring_oscillator(250)
    board.monitors()
    board.supplies()
    board.temperature_mc()
    board.hv_arm("VPROG")
    board.hv_disarm("VPP")
    board.hv_disarm()
    board.hv_state()
    board.pump_measure()
    board.pump_short()
    board.pump_measuring()
    board.quiet(250)
    board.transfer("SEL", b"\x80\x01\x5a")
    assert transport.lines == [
        "*IDN?",
        "SAFE",
        "PWR UP",
        "PWR DOWN",
        "RST",
        "CLK ON",
        "CLK OFF",
        "CLK FREQ 1000",
        "RO? GATE 250",
        "MON?",
        "SUPPLIES?",
        "TEMP?",
        "LID?",
        "HV ARM VPROG",
        "HV DISARM VPP",
        "HV DISARM",
        "HV?",
        "PUMP MEASURE",
        "PUMP SHORT",
        "PUMP?",
        "QUIET 250",
        "XFER SEL 80015A",
    ]


def test_argument_validation():
    board, _ = board_with()
    with pytest.raises(ValueError):
        board.set_clock_khz(0)
    with pytest.raises(ValueError):
        board.ring_oscillator(0)
    with pytest.raises(ValueError):
        board.quiet(0)
    with pytest.raises(ValueError):
        board.quiet(60_001)
    with pytest.raises(ValueError):
        board.quiet(True)
    board_mismatch, _ = board_with("OK QUIET 100")
    with pytest.raises(ProtocolViolation):
        board_mismatch.quiet(250)
    with pytest.raises(ValueError):
        board.hv_arm("XX")
    with pytest.raises(ValueError):
        board.hv_disarm("XX")


def test_select_register_block_encodes_the_rtl_register_map():
    board, transport = board_with(*["OK XFER 0000"] * 12)
    select = board.select_register
    assert select.registers == {"SEL0": 0x00, "SEL1": 0x01}
    assert (SelectRegisterBlock.SEL0, SelectRegisterBlock.SEL1) == (0x00, 0x01)
    assert (
        SelectRegisterBlock.SEL1_ADDR_HI_MASK,
        SelectRegisterBlock.SEL1_MEAS_EN,
        SelectRegisterBlock.SEL1_RO_EN,
        SelectRegisterBlock.SEL1_RO_READ,
    ) == (0x03, 0x04, 0x08, 0x10)
    assert isinstance(select, SelectRegisterBlock)
    assert SelectRegisterBlock.encode(
        addr=0x2A5, meas_en=True, ro_en=False, ro_read=True
    ) == (0xA5, 0x16)
    select.commit(addr=0x2A5, meas_en=True, ro_en=False, ro_read=True)
    assert transport.lines[-2:] == ["XFER SEL 80A5", "XFER SEL 8116"]
    with pytest.raises(ValueError):
        select.commit(addr=0x400)
    with pytest.raises(ValueError):
        Selection(-1, False, False, False)
    with pytest.raises(KeyError):
        select.read("SEL2")
    transport.replies = ["OK XFER 00A5", "OK XFER 0016"]
    assert select.selection() == Selection(0x2A5, True, False, True)
    # set_ro_read reads committed state when addr/meas_en/ro_en are omitted and toggles bit 4
    transport.replies = ["OK XFER 00A5", "OK XFER 000E", "OK XFER 0000", "OK XFER 0000"]
    updated = select.set_ro_read(True)
    assert updated == Selection(0x2A5, True, True, True)
    assert transport.lines[-2:] == ["XFER SEL 80A5", "XFER SEL 811E"]
    transport.replies = ["OK XFER 0000", "OK XFER 0000"]
    select.clear()
    assert transport.lines[-2:] == ["XFER SEL 8000", "XFER SEL 8100"]
    assert Selection(0, False, False, False).all_branches_open
    assert not Selection(0, True, False, False).all_branches_open
    assert not Selection(1, False, False, False).all_branches_open
    assert not Selection(0, False, True, False).all_branches_open
    assert not Selection(0, False, False, True).all_branches_open


def test_aux_block_encodes_the_a0_digital_spine_register_map_and_helpers():
    from wsboard import (
        AuxBlock,
        BoardTimeout,
        CbcmConfig,
        FreqCounterMeasurement,
        FreqCounterStatus,
        SpineStatus,
    )

    board, transport = board_with()
    aux = board.aux
    assert isinstance(aux, AuxBlock)
    assert aux.registers["FREQ_CTRL"] == 0x00
    assert aux.registers["FREQ_COUNT3"] == 0x0A
    assert aux.registers["CBCM_CTRL"] == 0x10
    assert aux.registers["CBCM_DEAD"] == 0x13
    assert aux.registers["OBS_SEL0"] == 0x20
    assert aux.registers["DIE_ID"] == 0x23

    # Signature check and mismatch detection
    transport.replies = ["OK XFER 00A0", "OK XFER 00FF"]
    assert aux.verify_signature() == 0xA0
    with pytest.raises(ProtocolViolation, match="expected AUX DIE_ID 0xA0, got 0xFF"):
        aux.verify_signature()

    # Observation helpers (0x20..0x22)
    transport.replies = ["OK XFER 005A", "OK XFER 001D", "OK XFER 0003"]
    assert aux.observe_selection() == Selection(0x15A, True, True, True)
    assert aux.observe_status() == SpineStatus(
        freq_done=True, cbcm_phi1=True, cbcm_phi2=False
    )

    # CBCM configuration, clamping math, and validation
    transport.replies = ["OK XFER 0000"] * 4
    aux.configure_cbcm(div=0x0104, dead=0x03, enable=True)
    assert transport.lines[-4:] == [
        "XFER AUX 9104",
        "XFER AUX 9201",
        "XFER AUX 9303",
        "XFER AUX 9001",
    ]
    transport.replies = [
        "OK XFER 0001",
        "OK XFER 0004",
        "OK XFER 0001",
        "OK XFER 0003",
    ]
    cfg = aux.cbcm_config()
    assert cfg == CbcmConfig(enabled=True, div=0x0104, dead=3)
    assert (cfg.effective_dead, cfg.effective_div, cfg.effective_high) == (3, 260, 257)
    assert cfg.frequency_hz(26_000_000) == 50_000.0
    clamped = CbcmConfig(enabled=False, div=0, dead=0)
    assert (clamped.effective_dead, clamped.effective_div, clamped.effective_high) == (
        1,
        2,
        1,
    )
    assert clamped.frequency_hz(25_000_000) == 0.0
    with pytest.raises(ValueError):
        aux.configure_cbcm(div=0x1_0000)
    with pytest.raises(ValueError):
        aux.configure_cbcm(dead=0x100)

    # Frequency counter gate/status/measurement and timeout handling
    with pytest.raises(ValueError):
        aux.select_freq_input(8)
    with pytest.raises(ValueError):
        aux.write_freq_gate(0x1_0000_0000)
    with pytest.raises(ValueError):
        aux.measure_frequency(max_polls=0)
    with pytest.raises(ValueError):
        aux.measure_frequency(clock_hz=0)

    # Scripted measurement: 1st status poll BUSY (0x02), 2nd status poll DONE (0x01), COUNT = 50
    transport.replies = [
        *["OK XFER 0000"] * 6,  # IN_SEL, GATE0..3, CTRL.START
        "OK XFER 0002",         # FREQ_STATUS = BUSY
        "OK XFER 0001",         # FREQ_STATUS = DONE
        "OK XFER 0032",         # COUNT0 = 50
        "OK XFER 0000",
        "OK XFER 0000",
        "OK XFER 0000",
    ]
    meas = aux.measure_frequency(
        channel=0, gate_cycles=200, clock_hz=25_000_000, max_polls=4
    )
    assert meas == FreqCounterMeasurement(
        channel=0, gate_cycles=200, count=50, overflow=False, clock_hz=25_000_000
    )
    assert meas.frequency_hz == 6_250_000.0
    assert FreqCounterStatus(done=True, busy=False, overflow=False).done

    transport.replies = [*["OK XFER 0000"] * 6, "OK XFER 0002", "OK XFER 0002"]
    with pytest.raises(BoardTimeout):
        aux.measure_frequency(
            channel=0, gate_cycles=200, clock_hz=25_000_000, max_polls=2
        )


def test_blocks_without_a_pinned_spec_take_raw_access_only():
    board, transport = board_with()
    for block in (board.antifuse, board.efuse):
        assert block.registers == {}
        with pytest.raises(KeyError):
            block.read("ANY")
    board.antifuse.write_register(0x7F, 0xFF)
    assert board.read_register("AF", 0x7F) == 0
    assert transport.lines == ["XFER AF FFFF", "XFER AF 7F00"]
    assert board.blocks == {
        block.select: block
        for block in (board.antifuse, board.efuse, board.aux, board.select_register)
    }


def test_instrument_hooks_follow_the_board():
    calls = []

    class Hooks(InstrumentHooks):
        def before_power_up(self, board):
            calls.append("before_power_up")

        def after_power_up(self, board):
            calls.append("after_power_up")

        def before_hv_arm(self, board, path):
            calls.append(f"before_hv_arm {path}")

        def after_hv_disarm(self, board, path):
            calls.append(f"after_hv_disarm {path}")

    board, _transport = board_with(hooks=Hooks())
    board.power_up()
    board.hv_arm("VPP")
    board.hv_disarm()
    assert calls == [
        "before_power_up",
        "after_power_up",
        "before_hv_arm VPP",
        "after_hv_disarm VPP",
        "after_hv_disarm VPROG",
    ]
    board.power_down()
    board.safe()
    board.hv_state()


def test_hv_after_hooks_do_not_run_on_malformed_reply():
    calls = []

    class Hooks(InstrumentHooks):
        def after_hv_arm(self, board, path):
            calls.append(f"after_hv_arm {path}")

        def after_hv_disarm(self, board, path):
            calls.append(f"after_hv_disarm {path}")

    board, _ = board_with("OK LID CLOSED", "OK HV VPROG ARMED", hooks=Hooks())
    with pytest.raises(ProtocolViolation):
        board.hv_arm("VPP")
    board, _ = board_with("OK HV VPROG DISARMED", hooks=Hooks())
    with pytest.raises(ProtocolViolation):
        board.hv_disarm("VPP")
    assert calls == []


def test_default_hooks_do_nothing():
    board, _ = board_with()
    board.power_up()
    board.safe()
    board.power_down()
    board.hv_arm("VPP")
    board.hv_disarm("VPP")


class FakeSerial:
    """A stand-in for the pyserial module: one scripted reply per port."""

    opened: ClassVar[list] = []

    class Port:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.written = b""
            self.reply = b"OK IDN v,m,s,1,1\r\n"

        def reset_input_buffer(self):
            pass

        def write(self, data):
            self.written += data

        def readline(self):
            reply, self.reply = self.reply, b""
            return reply

        def close(self):
            pass

    @classmethod
    def Serial(cls, **kwargs):
        port = cls.Port(**kwargs)
        cls.opened.append(port)
        return port


def test_serial_transport_frames_a_line_per_request():
    port = SerialTransport("/dev/ttyUSB0", serial=FakeSerial)
    assert FakeSerial.opened[-1].kwargs["baudrate"] == 115200
    assert port.query("*IDN?") == "OK IDN v,m,s,1,1"
    assert FakeSerial.opened[-1].written == b"*IDN?\n"
    with pytest.raises(TransportTimeout):
        port.query("PWR?")
    with SerialTransport("/dev/ttyUSB0", serial=FakeSerial) as port:
        FakeSerial.opened[-1].reply = b"garbage\r\n"
        with pytest.raises(TransportError):
            port.query("PWR?")
    assert issubclass(TransportTimeout, TransportError)


class _SlowSerial:
    """A serial stand-in whose controller answers after ``delay`` s, within the port timeout."""

    def __init__(self, delay, reply=b"OK READY 1\r\n"):
        self.delay, self.reply = delay, reply
        self.timeout = self.write_timeout = 5.0

    def Serial(self, **kwargs):
        self.timeout = self.write_timeout = kwargs["timeout"]
        return self

    def reset_input_buffer(self):
        pass

    def write(self, data):
        pass

    def readline(self):
        if self.delay is None or self.delay > self.timeout:
            time.sleep(self.timeout)
            return b""
        time.sleep(self.delay)
        return self.reply

    def close(self):
        pass


@pytest.mark.parametrize("delay", [0.25, None])
def test_wait_ready_enforces_its_deadline_through_the_serial_read(delay):
    fake = _SlowSerial(delay)
    board = Board(SerialTransport("p", timeout=5.0, serial=fake), check_version=False)
    start = time.monotonic()
    assert board.wait_ready() is False
    assert time.monotonic() - start < 0.2
    assert fake.timeout == 5.0, "the port timeout is restored"


def test_wait_ready_accepts_a_prompt_high_reply_and_rejects_a_late_one_on_any_transport():
    board = Board(SerialTransport("p", serial=_SlowSerial(0.0)), check_version=False)
    assert board.wait_ready() is True

    class Late(Recorder):
        def query(self, line):
            time.sleep(0.12)
            return "OK READY 1"

    assert Board(Late(), check_version=False).wait_ready() is False


class _WindowedSerial:
    """A serial stand-in for the firmware behind ``QUIET <ms>`` and ``RO? GATE <ms>``.

    Like the firmware, the controller answers only once the window has elapsed: a read
    sleeps ``pause`` s of real time, and a window that outlasts the port timeout gets no
    reply. ``waits`` keeps the port timeout of every read.
    """

    def __init__(self, pause=0.0):
        self.pause = pause
        self.timeout = self.write_timeout = 5.0
        self.waits: list[float] = []
        self.line = ""

    def Serial(self, **kwargs):
        self.timeout = self.write_timeout = kwargs["timeout"]
        return self

    def reset_input_buffer(self):
        pass

    def write(self, data):
        self.line = data.decode("ascii").rstrip("\n")

    def readline(self):
        self.waits.append(self.timeout)
        time.sleep(min(self.pause, self.timeout))
        verb, *args = self.line.split()
        if verb not in ("QUIET", "RO?") or int(args[-1]) > 1000 * self.timeout:
            return b""
        if verb == "QUIET":
            return f"OK QUIET {args[0]}\r\n".encode()
        return f"OK RO count=4 gate_ms={args[1]} freq_hz=16\r\n".encode()

    def close(self):
        pass


@pytest.mark.parametrize(
    "timeout, window_ms, wait",
    [(5.0, 5_001, 6.001), (5.0, 60_000, 61.0), (30.0, 250, 30.0)],
)
def test_quiet_and_ro_wait_out_a_window_the_port_timeout_does_not_cover(
    timeout, window_ms, wait
):
    fake = _WindowedSerial()
    board = Board(
        SerialTransport("p", timeout=timeout, serial=fake), check_version=False
    )
    assert board.quiet(window_ms) == window_ms
    assert board.ring_oscillator(window_ms) == RingOscillatorReading(4, window_ms, 16)
    assert fake.waits == pytest.approx([wait, wait])
    assert fake.timeout == timeout, "the port timeout is restored"


def test_quiet_and_ro_accept_a_reply_that_arrives_after_the_port_timeout():
    fake = _WindowedSerial(pause=0.25)
    board = Board(SerialTransport("p", timeout=0.05, serial=fake), check_version=False)
    assert board.quiet(250) == 250
    assert board.ring_oscillator(250) == RingOscillatorReading(4, 250, 16)
    assert fake.waits == [1.25, 1.25]
    assert fake.timeout == 0.05, "the port timeout is restored"


def test_an_explicit_caller_deadline_is_not_widened():
    fake = _WindowedSerial(pause=0.25)
    link = SerialTransport("p", timeout=5.0, serial=fake)
    board = Board(link, check_version=False)
    with link.bounded(0.05):
        with pytest.raises(TransportTimeout):
            board.quiet(250)
        with pytest.raises(TransportTimeout):
            board.ring_oscillator(250)
    assert fake.waits == [0.05, 0.05]
    assert fake.timeout == 5.0


def test_a_gate_above_the_firmware_limit_keeps_the_configured_timeout():
    fake = _WindowedSerial()
    board = Board(SerialTransport("p", timeout=0.05, serial=fake), check_version=False)
    with pytest.raises(TransportTimeout):
        board.ring_oscillator(3_600_000)
    assert fake.waits == [0.05]
    assert fake.timeout == 0.05


def test_a_link_that_drops_in_the_window_leaves_the_timeout_as_configured():
    class Silent(Transport):
        def query(self, line):
            raise TransportTimeout(line)

    transport = Silent()
    with pytest.raises(TransportTimeout):
        Board(transport, check_version=False).quiet(60_000)
    assert transport.timeout == 5.0
