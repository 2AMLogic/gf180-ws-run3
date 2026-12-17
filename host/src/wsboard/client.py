"""High-level control of one test board."""

from __future__ import annotations

import time
from dataclasses import dataclass

from .blocks import AntifuseBlock, AuxBlock, Block, EfuseBlock, SelectRegisterBlock
from .hooks import InstrumentHooks
from .protocol import (
    HV_PATHS,
    NotReady,
    PROTO_VERSION,
    SELECTS,
    ProtocolVersionError,
    ProtocolViolation,
    build_line,
    check_frame,
    decode_frame,
    encode_frame,
    from_hex,
    parse_pairs,
    parse_reply,
    to_hex,
)
from .transport import Transport, TransportTimeout

_WINDOW_REPLY_MARGIN_S = 1.0
# kMaxGateMs and kMaxQuietMs in firmware/src/protocol.h
_MAX_WINDOW_MS = 60_000


@dataclass(frozen=True)
class Identification:
    vendor: str
    model: str
    serial: str
    firmware_version: str
    protocol_version: int


@dataclass(frozen=True)
class BoardStatus:
    power_on: bool
    clock_on: bool
    clock_khz: int
    selects_high: dict[str, bool]
    hv_armed: dict[str, bool]
    pump_measuring: bool
    sel_zero: bool
    lid_closed: bool | None = None
    leds_on: bool | None = None


@dataclass(frozen=True)
class ClockState:
    on: bool
    khz: int


@dataclass(frozen=True)
class Monitor:
    """A voltage monitor: the board net's voltage in millivolts, after its divider."""

    name: str
    millivolts: int


@dataclass(frozen=True)
class Supplies:
    """The die supply: its voltage in millivolts and its current in nanoamps."""

    vdie_millivolts: int
    current_nanoamps: int


@dataclass(frozen=True)
class RingOscillatorReading:
    count: int
    gate_ms: int
    frequency_hz: int


def _after_verb(payload: str, verb: str) -> str:
    if payload == verb:
        return ""
    if payload.startswith(verb + " "):
        return payload[len(verb) + 1 :]
    raise ProtocolViolation(f"expected a reply to {verb}, got {payload!r}")


def _flag(pairs: dict[str, str], key: str, yes: str, no: str) -> bool:
    value = _pair(pairs, key)
    if value == yes:
        return True
    if value == no:
        return False
    raise ProtocolViolation(f"{key}={value!r} is neither {yes!r} nor {no!r}")


def _int(text: str, what: str) -> int:
    digits = text[1:] if text.startswith("-") else text
    if not digits.isdigit():
        raise ProtocolViolation(f"malformed {what} {text!r}")
    return int(text)


def _pair(pairs: dict[str, str], key: str) -> str:
    try:
        return pairs[key]
    except KeyError:
        raise ProtocolViolation(f"reply lacks {key!r}") from None


def _named_value(field: str, what: str) -> tuple[str, int]:
    name, sep, value = field.partition("=")
    if not sep:
        raise ProtocolViolation(f"expected a {what} as name=value, got {field!r}")
    return name, _int(value, what)


class Board:
    """One test board controller, through any :class:`~wsboard.transport.Transport`.

    Construction identifies the board and checks its protocol version unless
    ``check_version`` is false. ``hooks`` is told of each board state change at
    which a bench instrument has to follow.
    """

    def __init__(
        self,
        transport: Transport,
        *,
        hooks: InstrumentHooks | None = None,
        check_version: bool = True,
    ) -> None:
        self.transport = transport
        self.hooks = hooks if hooks is not None else InstrumentHooks()
        self.antifuse = AntifuseBlock(self)
        self.efuse = EfuseBlock(self)
        self.aux = AuxBlock(self)
        self.select_register = SelectRegisterBlock(self)
        self.blocks: dict[str, Block] = {
            block.select: block
            for block in (self.antifuse, self.efuse, self.aux, self.select_register)
        }
        if check_version:
            version = self.identify().protocol_version
            if version != PROTO_VERSION:
                raise ProtocolVersionError(
                    f"the board speaks protocol version {version}, "
                    f"this library speaks {PROTO_VERSION}"
                )

    def query(self, *tokens: str) -> str:
        """Send one command; return the reply's payload after ``OK``."""
        _, payload = parse_reply(self.transport.query(build_line(*tokens)))
        return payload

    def identify(self) -> Identification:
        fields = _after_verb(self.query("*IDN?"), "IDN").split(",")
        if len(fields) != 5 or not fields[4].isdigit():
            raise ProtocolViolation("malformed identification reply")
        vendor, model, serial, firmware_version, version = fields
        return Identification(vendor, model, serial, firmware_version, int(version))

    def status(self) -> BoardStatus:
        pairs = parse_pairs(_after_verb(self.query("STATUS?"), "STATUS"))
        levels = _pair(pairs, "cs")
        if len(levels) != len(SELECTS) or set(levels) - {"H", "L"}:
            raise ProtocolViolation(f"cs={levels!r} is not one H or L per select")
        return BoardStatus(
            power_on=_flag(pairs, "pwr", "on", "off"),
            clock_on=_flag(pairs, "clk", "on", "off"),
            clock_khz=_int(_pair(pairs, "clk_khz"), "clock frequency"),
            selects_high={name: level == "H" for name, level in zip(SELECTS, levels)},
            hv_armed={
                path: _flag(pairs, f"hv_{path.lower()}", "armed", "disarmed")
                for path in HV_PATHS
            },
            pump_measuring=_flag(pairs, "pump", "measuring", "shorted"),
            sel_zero=_flag(pairs, "sel_zero", "1", "0"),
            lid_closed=_flag(pairs, "lid", "closed", "open") if "lid" in pairs else None,
            leds_on=_flag(pairs, "leds", "on", "off") if "leds" in pairs else None,
        )

    def safe(self) -> None:
        """Put the board into its safe state: selects high, outputs idle, high voltage disarmed."""
        self.hooks.before_safe(self)
        self.query("SAFE")
        self.hooks.after_safe(self)

    def power_up(self) -> None:
        """Run the power-up sequence: die supply, clock, reset release, select register cleared."""
        self.hooks.before_power_up(self)
        self.query("PWR", "UP")
        self.hooks.after_power_up(self)

    def power_down(self) -> None:
        self.hooks.before_power_down(self)
        self.query("PWR", "DOWN")
        self.hooks.after_power_down(self)

    def power_on(self) -> bool:
        reply = _after_verb(self.query("PWR?"), "PWR")
        if reply not in ("ON", "OFF"):
            raise ProtocolViolation(f"malformed PWR reply {reply!r}")
        return reply == "ON"

    def reset(self) -> None:
        """Pulse the die reset and clear the select register."""
        self.query("RST")

    def clock_on(self) -> None:
        self.query("CLK", "ON")

    def clock_off(self) -> None:
        self.query("CLK", "OFF")

    def set_clock(self, enabled: bool, khz: int | None = None) -> None:
        """Enable or disable the die clock (``False`` parks ``CLK`` at ``0 Hz`` DC)."""
        if khz is not None:
            self.set_clock_khz(khz)
        if enabled:
            self.clock_on()
        else:
            self.clock_off()

    def set_clock_khz(self, khz: int) -> int:
        """Set the die clock; return the frequency the controller could generate, in kHz."""
        if not isinstance(khz, int) or khz <= 0:
            raise ValueError(
                f"clock frequency must be a positive number of kHz, got {khz!r}"
            )
        reply = _after_verb(self.query("CLK", "FREQ", str(khz)), "CLK")
        if not reply.isdigit():
            raise ProtocolViolation(f"malformed clock frequency reply {reply!r}")
        return int(reply)

    def clock(self) -> ClockState:
        words = _after_verb(self.query("CLK?"), "CLK").split()
        if len(words) != 2 or words[0] not in ("ON", "OFF"):
            raise ProtocolViolation(f"malformed CLK reply {words!r}")
        on, khz = words
        return ClockState(on == "ON", _int(khz, "clock frequency"))

    def ready(self) -> bool:
        value = _after_verb(self.query("READY?"), "READY")
        if value not in ("0", "1"):
            raise ProtocolViolation(f"malformed READY reply {value!r}")
        return value == "1"

    def wait_ready(self) -> bool:
        """Poll READY for up to 100 ms after a mux commit (2.5 ms nominal relay settling).

        Each request is bounded by the time left, and a reply that arrives after
        the deadline counts as not ready, even if it says ``1``.
        """
        deadline = time.monotonic() + 0.100
        bounded = getattr(self.transport, "bounded", None)
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                if bounded is None:
                    ready = self.ready()
                else:
                    with bounded(remaining):
                        ready = self.ready()
            except TransportTimeout:
                return False
            if time.monotonic() > deadline:
                return False
            if ready:
                return True
            time.sleep(0.001)
        return False

    def _query_after_window(self, window_ms: int, *tokens: str) -> str:
        """Query a command the controller answers only once ``window_ms`` has elapsed.

        The wait for the reply is widened to the window plus a margin, and never
        shortened below the transport's configured timeout. A transport that cannot
        be bounded has no timeout to widen. An active ``bounded()`` block is the
        caller's explicit deadline and is respected, and a window the firmware
        rejects (above ``_MAX_WINDOW_MS``) keeps the ordinary timeout so its prompt
        error reply is not waited out.
        """
        bounded = getattr(self.transport, "bounded", None)
        if (
            bounded is None
            or getattr(self.transport, "capped", False)
            or window_ms > _MAX_WINDOW_MS
        ):
            return self.query(*tokens)
        wait = max(
            getattr(self.transport, "timeout", 0.0),
            window_ms / 1000 + _WINDOW_REPLY_MARGIN_S,
        )
        with bounded(wait):
            return self.query(*tokens)

    def ring_oscillator(self, gate_ms: int = 1000) -> RingOscillatorReading:
        """Count ``RO_OUT`` rising edges for ``gate_ms`` and return the frequency.

        The controller answers once the gate has elapsed, so the wait for the reply
        is widened to cover it on a transport with a shorter timeout.
        """
        if not isinstance(gate_ms, int) or gate_ms <= 0:
            raise ValueError(
                f"gate time must be a positive number of ms, got {gate_ms!r}"
            )
        pairs = parse_pairs(
            _after_verb(
                self._query_after_window(gate_ms, "RO?", "GATE", str(gate_ms)), "RO"
            )
        )
        try:
            reading = RingOscillatorReading(
                _int(pairs["count"], "count"),
                _int(pairs["gate_ms"], "gate time"),
                _int(pairs["freq_hz"], "frequency"),
            )
        except KeyError as error:
            raise ProtocolViolation(
                f"ring-oscillator reply lacks {error.args[0]!r}"
            ) from None
        if reading.gate_ms != gate_ms:
            raise ProtocolViolation(
                f"gate time {reading.gate_ms} ms is not the requested {gate_ms} ms"
            )
        return reading

    def monitors(self) -> dict[str, int]:
        """Every voltage monitor in millivolts, by the board net it watches."""
        rest = _after_verb(self.query("MON?"), "MON")
        return dict(_named_value(field, "monitor") for field in rest.split())

    def supplies(self) -> Supplies:
        pairs = parse_pairs(_after_verb(self.query("SUPPLIES?"), "SUPPLIES"))
        return Supplies(
            _int(_pair(pairs, "VDIE_MON"), "voltage"),
            _int(_pair(pairs, "i_nA"), "current"),
        )

    def temperature_mc(self) -> int:
        """The temperature sensor next to the COB connector, in millidegrees Celsius."""
        return _int(_after_verb(self.query("TEMP?"), "TEMP"), "temperature")

    def hv_arm(self, path: str) -> None:
        """Arm one program path with the die supply on and the enclosure closed."""
        path = self._path(path)
        if not self.lid_closed():
            raise NotReady(NotReady.code, "NOT READY")
        self.hooks.before_hv_arm(self, path)
        reply = _after_verb(self.query("HV", "ARM", path), "HV")
        if reply != f"{path} ARMED":
            raise ProtocolViolation(f"malformed HV reply {reply!r}")
        self.hooks.after_hv_arm(self, path)

    def hv_disarm(self, path: str | None = None) -> None:
        """Disarm one program path, or both when ``path`` is ``None``."""
        paths = HV_PATHS if path is None else (self._path(path),)
        expected = "DISARMED" if path is None else f"{paths[0]} DISARMED"
        for name in paths:
            self.hooks.before_hv_disarm(self, name)
        reply = _after_verb(
            self.query("HV", "DISARM", *(paths if path is not None else ())), "HV"
        )
        if reply != expected:
            raise ProtocolViolation(f"malformed HV reply {reply!r}")
        for name in paths:
            self.hooks.after_hv_disarm(self, name)

    def hv_state(self) -> dict[str, bool]:
        reply = _after_verb(self.query("HV?"), "HV").split()
        state = dict.fromkeys(HV_PATHS, False)
        if len(reply) != 2 * len(HV_PATHS):
            raise ProtocolViolation(f"malformed HV reply {reply!r}")
        for name, word in zip(reply[::2], reply[1::2]):
            if name not in state or word not in ("ARMED", "DISARMED"):
                raise ProtocolViolation(f"malformed HV reply {reply!r}")
            state[name] = word == "ARMED"
        return state

    def pump_measure(self) -> None:
        """Release the PUMP_OUT short so its monitor can read the charge pump's output."""
        self.query("PUMP", "MEASURE")

    def pump_short(self) -> None:
        """Short PUMP_OUT to ground: the state the board is in whenever nothing measures it."""
        self.query("PUMP", "SHORT")

    def pump_measuring(self) -> bool:
        value = _after_verb(self.query("PUMP?"), "PUMP")
        if value not in ("MEASURING", "SHORTED"):
            raise ProtocolViolation(f"malformed PUMP reply {value!r}")
        return value == "MEASURING"

    def lid_closed(self) -> bool:
        """Return ``True`` when the Faraday enclosure lid switch is closed to ground."""
        value = _after_verb(self.query("LID?"), "LID")
        if value not in ("CLOSED", "OPEN"):
            raise ProtocolViolation(f"malformed LID reply {value!r}")
        return value == "CLOSED"

    def set_leds(self, enabled: bool) -> None:
        """Set the motherboard's three software-controlled bring-up LEDs."""
        word = "ON" if enabled else "OFF"
        reply = _after_verb(self.query("LED", word), "LED")
        if reply != word:
            raise ProtocolViolation(f"malformed LED reply {reply!r}")

    def enter_dark_mode(self) -> None:
        """Require LED control and confirm the motherboard LEDs are off before acquisition."""
        self.set_leds(False)
        status = self.status()
        if status.leds_on is not False:
            raise ProtocolViolation("the board did not enter dark mode before acquisition")
        if any(status.hv_armed.values()):
            raise ProtocolViolation("disarm both program paths before acquisition; the HV warning LED is active")

    def leds_enabled(self) -> bool:
        value = _after_verb(self.query("LED?"), "LED")
        if value not in ("ON", "OFF"):
            raise ProtocolViolation(f"malformed LED reply {value!r}")
        return value == "ON"

    def quiet(self, duration_ms: int) -> int:
        """Hold dark, zero-clock-edge low-noise sleep for ``duration_ms`` (1..60000 ms).

        The controller answers only once the window has elapsed, so the wait for the
        reply is widened to cover it on a transport with a shorter timeout.
        """
        if (
            isinstance(duration_ms, bool)
            or not isinstance(duration_ms, int)
            or not (1 <= duration_ms <= 60_000)
        ):
            raise ValueError(
                f"quiet duration must be an integer in 1..60000 ms, got {duration_ms!r}"
            )
        reply = _after_verb(
            self._query_after_window(duration_ms, "QUIET", str(duration_ms)), "QUIET"
        )
        actual = _int(reply, "quiet duration")
        if actual != duration_ms:
            raise ProtocolViolation(
                f"quiet duration {actual} ms is not the requested {duration_ms} ms"
            )
        return actual

    def transfer(self, select: str, data: bytes) -> bytes:
        """Shift one raw frame to the block behind ``select``; return the bytes on MISO."""
        if select not in SELECTS:
            raise ValueError(
                f"select must be one of {', '.join(SELECTS)}, got {select!r}"
            )
        check_frame(data)
        reply = from_hex(_after_verb(self.query("XFER", select, to_hex(data)), "XFER"))
        if len(reply) != len(data):
            raise ProtocolViolation(
                f"{len(reply)} bytes read back from a {len(data)}-byte frame"
            )
        return reply

    def write_register(self, select: str, address: int, value: int) -> None:
        self.transfer(select, encode_frame(address, value))

    def read_register(self, select: str, address: int) -> int:
        return decode_frame(self.transfer(select, encode_frame(address, write=False)))

    @staticmethod
    def _path(path: str) -> str:
        if path not in HV_PATHS:
            raise ValueError(
                f"program path must be one of {', '.join(HV_PATHS)}, got {path!r}"
            )
        return path
