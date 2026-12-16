"""Transports that carry one protocol line to the board controller and back."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TypeVar

_TransportT = TypeVar("_TransportT", bound="Transport")


class TransportError(Exception):
    """The controller could not be reached or answered with something unusable."""


class TransportTimeout(TransportError):
    """No reply arrived in time."""


class Transport(ABC):
    def __init__(self, timeout: float = 5.0) -> None:
        self.timeout = timeout

    @abstractmethod
    def query(self, line: str) -> str:
        """Send one request line and return the reply line without its terminator."""

    def close(self) -> None:
        pass

    @contextmanager
    def bounded(self, seconds: float) -> Iterator[None]:
        """Cap the wait for a reply at ``seconds`` while the block runs."""
        saved = self.timeout
        self.timeout = max(seconds, 0.0)
        try:
            yield
        finally:
            self.timeout = saved

    def __enter__(self: _TransportT) -> _TransportT:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


class SerialTransport(Transport):
    """A board controller on a USB serial port.

    ``serial`` takes a stand-in for the ``pyserial`` module, so the framing
    can be tested without a port.
    """

    def __init__(
        self,
        port: str,
        *,
        baudrate: int = 115200,
        timeout: float = 5.0,
        serial: object | None = None,
    ) -> None:
        super().__init__(timeout)
        if serial is None:
            try:
                import serial as pyserial
            except ImportError as error:
                raise ImportError(
                    "install the serial extra: pip install wsboard[serial]"
                ) from error
            serial = pyserial
        self.port = port
        self._deadline: float | None = None
        self._serial_timeout_error = getattr(serial, "SerialTimeoutException", ())
        self._serial = serial.Serial(
            port=port, baudrate=baudrate, timeout=timeout, write_timeout=timeout
        )

    @contextmanager
    def bounded(self, seconds: float) -> Iterator[None]:
        saved_timeouts = self._serial.timeout, self._serial.write_timeout
        saved_deadline = self._deadline
        deadline = time.monotonic() + max(seconds, 0.0)
        self._deadline = deadline if saved_deadline is None else min(deadline, saved_deadline)
        try:
            with super().bounded(seconds):
                yield
        finally:
            self._deadline = saved_deadline
            self._serial.timeout, self._serial.write_timeout = saved_timeouts

    def _query_before(self, line: str, request: bytes, deadline: float) -> bytearray:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TransportTimeout(f"no time left to send {line!r} on {self.port}")
        self._serial.write_timeout = remaining
        try:
            written = self._serial.write(request)
        except self._serial_timeout_error as error:
            raise TransportTimeout(f"timed out writing {line!r} on {self.port}") from error
        if written != len(request):
            raise TransportTimeout(f"timed out writing {line!r} on {self.port}")

        # pySerial's readline() applies the port timeout anew to each byte.
        raw = bytearray()
        while (remaining := deadline - time.monotonic()) > 0:
            self._serial.timeout = remaining
            byte = self._serial.read(1)
            if not byte:
                break
            raw.extend(byte)
            if byte == b"\n" and time.monotonic() < deadline:
                return raw
        raise TransportTimeout(f"no complete reply to {line!r} on {self.port}")

    def query(self, line: str) -> str:
        self._serial.reset_input_buffer()
        request = (line + "\n").encode("ascii")
        if self._deadline is None:
            self._serial.write(request)
            raw = self._serial.readline()
        else:
            raw = self._query_before(line, request, self._deadline)
        if not raw:
            raise TransportTimeout(f"no reply to {line!r} on {self.port}")
        text = raw.decode("ascii", errors="replace").rstrip("\r\n")
        if not text.startswith(("OK", "ERR")):
            raise TransportError(f"malformed reply to {line!r}: {text!r}")
        return text

    def close(self) -> None:
        self._serial.close()
