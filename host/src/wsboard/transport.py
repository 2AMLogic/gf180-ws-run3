"""Transports that carry one protocol line to the board controller and back."""

from __future__ import annotations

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
        self._caps = 0

    @property
    def capped(self) -> bool:
        """Whether a ``bounded()`` block, an explicit caller deadline, is active."""
        return self._caps > 0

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
        self._caps += 1
        try:
            yield
        finally:
            self._caps -= 1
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
        self._serial = serial.Serial(
            port=port, baudrate=baudrate, timeout=timeout, write_timeout=timeout
        )

    @contextmanager
    def bounded(self, seconds: float) -> Iterator[None]:
        saved = self._serial.timeout, self._serial.write_timeout
        seconds = max(seconds, 0.001)
        self._serial.timeout = self._serial.write_timeout = seconds
        try:
            with super().bounded(seconds):
                yield
        finally:
            self._serial.timeout, self._serial.write_timeout = saved

    def query(self, line: str) -> str:
        self._serial.reset_input_buffer()
        self._serial.write((line + "\n").encode("ascii"))
        raw = self._serial.readline()
        if not raw:
            raise TransportTimeout(f"no reply to {line!r} on {self.port}")
        text = raw.decode("ascii", errors="replace").rstrip("\r\n")
        if not text.startswith(("OK", "ERR")):
            raise TransportError(f"malformed reply to {line!r}: {text!r}")
        return text

    def close(self) -> None:
        self._serial.close()
