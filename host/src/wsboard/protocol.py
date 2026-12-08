"""Wire format of the test-board controller protocol, as docs/board/protocol.md specifies it."""

from __future__ import annotations

import re

PROTO_VERSION = 1
SELECTS = ("AF", "EF", "AUX", "SEL", "RF")
HV_PATHS = ("VPP", "VPROG")
MAX_FRAME_BYTES = 16
REG_WRITE = 0x80
REG_ADDRESS_MASK = 0x7F


class ProtocolError(Exception):
    """The controller answered with an error reply."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"ERR {code} {message}")
        self.code = code
        self.message = message


class UnknownCommand(ProtocolError):
    code = 1


class BadArgumentCount(ProtocolError):
    code = 2


class BadArgument(ProtocolError):
    code = 3


class OutOfRange(ProtocolError):
    code = 4


class NotReady(ProtocolError):
    code = 5


class NotFitted(ProtocolError):
    code = 6


class TooLong(ProtocolError):
    code = 7


class BoardTimeout(ProtocolError):
    code = 8


class InternalError(ProtocolError):
    code = 9


ERROR_CLASSES = {
    1: UnknownCommand,
    2: BadArgumentCount,
    3: BadArgument,
    4: OutOfRange,
    5: NotReady,
    6: NotFitted,
    7: TooLong,
    8: BoardTimeout,
    9: InternalError,
}


class ProtocolViolation(Exception):
    """A reply does not conform to the protocol."""


class ProtocolVersionError(ProtocolViolation):
    """The controller speaks a protocol version this library does not."""


_REPLY_RE = re.compile(r"^(OK|ERR)(?: ([^\r\n]*))?$")


def parse_reply(text: str) -> tuple[str, str]:
    """Split a reply into its status and payload; raise for error replies."""
    match = _REPLY_RE.match(text)
    if match is None:
        raise ProtocolViolation(f"malformed reply: {text!r}")
    status, payload = match.group(1), match.group(2) or ""
    if status == "ERR":
        code, _, message = payload.partition(" ")
        if not code.isdigit() or not message or int(code) not in ERROR_CLASSES:
            raise ProtocolViolation(f"malformed error reply: {text!r}")
        raise ERROR_CLASSES[int(code)](int(code), message) from None
    return status, payload


def encode_frame(address: int, data: int = 0, *, write: bool = True) -> bytes:
    """Build a two-byte register frame: ``{RW, ADDR[6:0]}`` then one data byte."""
    if not 0 <= address <= REG_ADDRESS_MASK:
        raise ValueError(f"register address {address} outside 0x00..0x7F")
    if not 0 <= data <= 0xFF:
        raise ValueError(f"register value {data} outside 0x00..0xFF")
    return bytes([(REG_WRITE if write else 0x00) | address, data])


def decode_frame(miso: bytes) -> int:
    """Return the data byte of a register read reply."""
    if len(miso) != 2:
        raise ProtocolViolation(f"register reply has {len(miso)} bytes, expected 2")
    return miso[1]


def to_hex(data: bytes) -> str:
    return data.hex().upper()


def from_hex(text: str) -> bytes:
    if len(text) % 2 or not re.fullmatch(r"[0-9A-Fa-f]*", text):
        raise ValueError(f"not a hex byte string: {text!r}")
    return bytes.fromhex(text)


def check_frame(data: bytes) -> bytes:
    if not 1 <= len(data) <= MAX_FRAME_BYTES:
        raise ValueError(f"a frame holds 1..{MAX_FRAME_BYTES} bytes, got {len(data)}")
    return data


def build_line(*tokens: str) -> str:
    return " ".join(tokens)


def parse_pairs(payload: str) -> dict[str, str]:
    """Split ``key=value`` fields."""
    pairs: dict[str, str] = {}
    for field in payload.split():
        key, sep, value = field.partition("=")
        if not sep:
            raise ProtocolViolation(f"expected key=value, got {field!r}")
        pairs[key] = value
    return pairs
