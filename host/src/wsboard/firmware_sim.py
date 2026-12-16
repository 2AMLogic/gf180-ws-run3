"""The controller firmware's protocol core, compiled natively, run against a simulated board.

This is the same C++ the Teensy runs. Only its hardware interface is replaced:
:class:`SimHardware` holds the pins, clock, delays, monitors and time the firmware sees, and
serial-bus frames are handed to a :class:`wsboard.die_model.DieInterface`. Build the library
with ``make -C firmware native``.
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

from .die_model import DieInterface, DieInterfaceModel
from .protocol import SELECTS
from .transport import Transport, TransportError

SELECT_SIGNALS = ("CS_N_AF", "CS_N_EF", "CS_N_AUX", "CS_N_SEL", "CS_N_RF")
HV_OUTPUTS = {"VPP": "VPP_EN", "VPROG": "VPROG_EN"}
PUMP_OUTPUT = "PUMP_SW"

KIND_OUT, KIND_IN, KIND_ADC, KIND_I2C = 0, 1, 2, 3
_KIND_NAMES = {KIND_OUT: "out", KIND_IN: "in", KIND_ADC: "adc", KIND_I2C: "i2c"}

_U8P = ctypes.POINTER(ctypes.c_ubyte)
WRITE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int, ctypes.c_int)
READ = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
CLOCK = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint)
SHIFT = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, _U8P, _U8P, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint
)
ADC = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
I2C_READ = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, _U8P, ctypes.c_uint
)
I2C_WRITE = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, _U8P, ctypes.c_uint
)
COUNT_EDGES = ctypes.CFUNCTYPE(
    ctypes.c_ulong, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint
)
DELAY = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint)


class _Callbacks(ctypes.Structure):
    _fields_ = [
        ("ctx", ctypes.c_void_p),
        ("write", WRITE),
        ("read", READ),
        ("clock", CLOCK),
        ("shift", SHIFT),
        ("adc", ADC),
        ("i2c_read", I2C_READ),
        ("i2c_write", I2C_WRITE),
        ("count_edges", COUNT_EDGES),
        ("delay_ms", DELAY),
        ("delay_us", DELAY),
    ]


def firmware_library_path() -> Path:
    """Where ``make -C firmware native`` put the library; ``WSBOARD_FW_LIB`` overrides it."""
    if "WSBOARD_FW_LIB" in os.environ:
        return Path(os.environ["WSBOARD_FW_LIB"])
    return (
        Path(__file__).resolve().parents[3]
        / "firmware"
        / "build"
        / "native"
        / "libwsboard_fw.so"
    )


def load_library(path: str | os.PathLike[str] | None = None) -> ctypes.CDLL:
    path = Path(path) if path is not None else firmware_library_path()
    if not path.is_file():
        raise RuntimeError(
            f"firmware model library not found at {path}; build it with: make -C firmware native"
        )
    lib = ctypes.CDLL(str(path))
    for name in (
        "ws_sig_count",
        "ws_sig_kind",
        "ws_sig_pin",
        "ws_sig_mezz_pin",
        "ws_protocol_version",
    ):
        getattr(lib, name).restype = ctypes.c_int
    for name in ("ws_sig_name", "ws_sig_kind", "ws_sig_pin", "ws_sig_mezz_pin"):
        getattr(lib, name).argtypes = [ctypes.c_int]
    lib.ws_sig_name.restype = ctypes.c_char_p
    lib.ws_sim_new.argtypes = [ctypes.POINTER(_Callbacks), ctypes.c_int]
    lib.ws_sim_new.restype = ctypes.c_void_p
    lib.ws_sim_free.argtypes = [ctypes.c_void_p]
    lib.ws_sim_free.restype = None
    lib.ws_sim_link.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.ws_sim_link.restype = None
    lib.ws_sim_poll.argtypes = [ctypes.c_void_p]
    lib.ws_sim_poll.restype = None
    lib.ws_sim_feed.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.ws_sim_feed.restype = ctypes.c_char_p
    lib.ws_sim_putc.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.ws_sim_putc.restype = ctypes.c_char_p
    return lib


class Signals:
    """The controller signals the firmware was built with."""

    def __init__(self, lib: ctypes.CDLL) -> None:
        self._lib = lib
        self.names = tuple(
            lib.ws_sig_name(i).decode("ascii") for i in range(lib.ws_sig_count())
        )

    def kind(self, name: str) -> str:
        return _KIND_NAMES[self._lib.ws_sig_kind(self.names.index(name))]

    def pin(self, name: str) -> int:
        return self._lib.ws_sig_pin(self.names.index(name))

    def mezzanine_pin(self, name: str) -> int:
        return self._lib.ws_sig_mezz_pin(self.names.index(name))


class Ina228Model:
    """The board's high-side current monitor: the INA228 at 0x40.

    Starts at its power-on configuration (``CONFIG`` 0x00 = 0x0000, ``ADCRANGE`` 0,
    ±163.84 mV, 312.5 nV/LSB). Writing ``CONFIG`` with bit 4 set (0x0010) selects
    ``ADCRANGE`` 1 (±40.96 mV, 78.125 nV/LSB) for ``VSHUNT`` (0x04, 24 bits,
    20-bit two's-complement left-justified).
    """

    address = 0x40
    config_register = 0x00
    adcrange_bit = 0x0010
    shunt_voltage_register = 0x04
    adcrange0_lsb_volts = 312.5e-9
    adcrange1_lsb_volts = 78.125e-9
    shunt_lsb_volts = adcrange1_lsb_volts

    def __init__(self, current_a: float = 0.0, shunt_ohms: float = 0.082) -> None:
        self.current_a = current_a
        self.shunt_ohms = shunt_ohms
        self.config = 0x0000

    @property
    def active_lsb_volts(self) -> float:
        return (
            self.adcrange1_lsb_volts
            if (self.config & self.adcrange_bit)
            else self.adcrange0_lsb_volts
        )

    def write(self, reg: int, data: bytes) -> bool:
        if reg != self.config_register or len(data) != 2:
            return False
        self.config = int.from_bytes(data, "big")
        return True

    def read(self, reg: int, count: int) -> bytes | None:
        if (reg, count) == (self.config_register, 2):
            return self.config.to_bytes(2, "big")
        if (reg, count) != (self.shunt_voltage_register, 3):
            return None
        lsb = round(self.current_a * self.shunt_ohms / self.active_lsb_volts)
        raw = (lsb & 0xFFFFF) << 4
        return raw.to_bytes(3, "big")


class Lm75bModel:
    """The board's temperature sensor: the LM75B at 0x48, temperature register (0x00, 16 bits),
    two's-complement left-justified at 256 counts per °C (nine bits of 0.5 °C at the top)."""

    address = 0x48
    temperature_register = 0x00

    def __init__(self, temperature_c: float = 23.5) -> None:
        self.temperature_c = temperature_c

    def read(self, reg: int, count: int) -> bytes | None:
        if (reg, count) != (self.temperature_register, 2):
            return None
        return (round(self.temperature_c * 256) & 0xFFFF).to_bytes(2, "big")


class SimHardware:
    """The controller's pins, clock, delays, monitors and time as the firmware sees them.

    ``levels`` is the last level written to each output and ``events`` the ordered log of
    everything the firmware did. A test scripts the rest: ``power_good`` left as ``None``
    follows the supply enable after ``power_good_delay_ms``, ``adc_millivolts`` and ``inputs``
    are what the firmware reads back (``0`` and ``False`` when not scripted), ``edge_counts``
    is the count a gate of ``count_edges`` returns, and ``i2c_devices`` maps a 7-bit address to
    an object whose ``read(reg, count)`` returns the bytes or ``None`` for no answer: the
    current monitor and the temperature sensor are fitted unless a test removes them.
    """

    def __init__(self, signals: Signals, die: DieInterface) -> None:
        self.signals = signals
        self.die = die
        self.levels: dict[str, bool] = {}
        self.events: list[tuple[int, str, str, object]] = []
        self.errors: list[str] = []
        self.clock_on = False
        self.clock_hz = 0
        self.power_good: bool | None = None
        self.power_good_delay_ms = 5
        self.adc_millivolts: dict[str, int] = {}
        self.inputs: dict[str, bool] = {}
        self.lid_coil_contact_closed = True
        self.edge_counts: dict[str, int] = {}
        self.i2c_devices: dict[int, object] = {
            Ina228Model.address: Ina228Model(),
            Lm75bModel.address: Lm75bModel(),
        }
        self.time_us = 0
        self._supply_enabled_at: int | None = None
        self._pending_exception: Exception | None = None
        self._bound = (
            WRITE(self._on_write),
            READ(self._on_read),
            CLOCK(self._on_clock),
            SHIFT(self._on_shift),
            ADC(self._on_adc),
            I2C_READ(self._on_i2c_read),
            I2C_WRITE(self._on_i2c_write),
            COUNT_EDGES(self._on_count),
            DELAY(self._on_delay_ms),
            DELAY(self._on_delay_us),
        )
        self.callbacks = _Callbacks(None, *self._bound)

    def level(self, name: str) -> bool | None:
        return self.levels.get(name)

    @property
    def hv_armed(self) -> dict[str, bool]:
        """The program path enables driven by the controller."""
        return {
            path: bool(self.levels.get(output)) for path, output in HV_OUTPUTS.items()
        }

    @property
    def hv_relays_energized(self) -> dict[str, bool]:
        """The physical source relays also need 5 V through the J19 lid coil cutoff contact."""
        return {
            path: enabled and self.lid_coil_contact_closed
            for path, enabled in self.hv_armed.items()
        }

    @property
    def pump_shorted(self) -> bool:
        """Whether the PUMP_OUT shorting relay is at rest, grounding the monitor."""
        return not self.levels.get(PUMP_OUTPUT, False)

    def writes(self, name: str) -> list[bool]:
        """The levels written to ``name``, in order."""
        return [event[3] for event in self.events if event[1:3] == ("write", name)]

    def _guard(self, name: str, action) -> object:
        try:
            return action()
        except Exception as error:  # noqa: BLE001 -- a ctypes callback must not raise through
            if getattr(error, "propagate_across_transport", False):
                if self._pending_exception is None:
                    self._pending_exception = error
                return None
            self.errors.append(f"{name}: {error!r}")
            return None

    def _on_write(self, _ctx, sig, level) -> None:
        name = self.signals.names[sig]
        high = bool(level)
        self.levels[name] = high
        self.events.append((self.time_us, "write", name, high))
        if name in SELECT_SIGNALS:
            self._guard(
                name,
                lambda: self.die.set_select(SELECTS[SELECT_SIGNALS.index(name)], high),
            )
        elif name == "RST_N" and not high:
            self._guard(name, self.die.reset)
        elif name == "DIE_EN":
            self._supply_enabled_at = self.time_us if high else None
            self._guard(name, lambda: self.die.set_power(high))

    def _on_read(self, _ctx, sig) -> int:
        name = self.signals.names[sig]
        if name == "DIE_PG":
            return int(self._power_good())
        return int(self.inputs.get(name, False))

    def _power_good(self) -> bool:
        if self.power_good is not None:
            return self.power_good
        settled = self.power_good_delay_ms * 1000
        return (
            self._supply_enabled_at is not None
            and self.time_us - self._supply_enabled_at >= settled
        )

    def _on_clock(self, _ctx, on, hz) -> None:
        self.clock_on = bool(on)
        self.clock_hz = hz if on else 0
        self.events.append((self.time_us, "clock", "CLK", (self.clock_on, hz)))
        self._guard("CLK", lambda: self.die.set_clock(self.clock_on, hz))

    def _on_shift(self, _ctx, mosi, miso, n, sclk_hz, cs_us) -> None:
        data = ctypes.string_at(mosi, n)
        low = [
            SELECTS[i]
            for i, name in enumerate(SELECT_SIGNALS)
            if self.levels.get(name) is False
        ]
        start = self.time_us
        reply = None
        select = low[0] if len(low) == 1 else None
        if select is None:
            self.errors.append(f"shift with {len(low)} select lines low")
        else:
            reply = self._guard(
                select,
                lambda: self.die.transfer(
                    select, data, sclk_hz=sclk_hz, cs_us=cs_us, time_us=start
                ),
            )
        self.time_us += n * 16 * 1_000_000 // max(sclk_hz, 1)
        reply = bytes(reply if reply is not None else bytes(n))[:n]
        for index, byte in enumerate(reply):
            miso[index] = byte
        self.events.append((start, "shift", select, (data, reply, sclk_hz, cs_us)))

    def _on_adc(self, _ctx, sig) -> int:
        return int(self.adc_millivolts.get(self.signals.names[sig], 0))

    def _on_i2c_read(self, _ctx, address, reg, data, n) -> int:
        device = self.i2c_devices.get(address)
        payload = (
            None
            if device is None
            else self._guard(f"I2C 0x{address:02X}", lambda: device.read(reg, n))
        )
        self.events.append(
            (self.time_us, "i2c", f"0x{address:02X}", (reg, n, payload is not None))
        )
        if payload is None:
            return 0
        payload = bytes(payload)[:n]
        for index, byte in enumerate(payload):
            data[index] = byte
        return 1

    def _on_i2c_write(self, _ctx, address, reg, data, n) -> int:
        payload = ctypes.string_at(data, n)
        device = self.i2c_devices.get(address)
        writer = getattr(device, "write", None)
        ok = (
            False
            if writer is None
            else bool(self._guard(f"I2C 0x{address:02X}", lambda: writer(reg, payload)))
        )
        self.events.append(
            (self.time_us, "i2c_write", f"0x{address:02X}", (reg, payload, ok))
        )
        return int(ok)

    def _on_count(self, _ctx, sig, gate_ms) -> int:
        self.time_us += gate_ms * 1000
        return int(self.edge_counts.get(self.signals.names[sig], 0))

    def _on_delay_ms(self, _ctx, ms) -> None:
        self.time_us += ms * 1000

    def _on_delay_us(self, _ctx, us) -> None:
        self.time_us += us


class FirmwareSimTransport(Transport):
    """The firmware model: one board controller, with no hardware.

    ``die`` is what the controller's serial bus connects to. Pass any
    :class:`~wsboard.die_model.DieInterface` to swap the default model for another adapter.
    ``set_link(False)`` is a USB disconnect: the firmware goes to its safe state and the
    transport stops answering until ``set_link(True)``.
    """

    def __init__(
        self,
        die: DieInterface | None = None,
        *,
        library: str | os.PathLike[str] | None = None,
        link_up: bool = True,
    ) -> None:
        super().__init__()
        self._lib = load_library(library)
        self.signals = Signals(self._lib)
        self.die = die if die is not None else DieInterfaceModel()
        self.hardware = SimHardware(self.signals, self.die)
        self._sim = self._lib.ws_sim_new(ctypes.byref(self.hardware.callbacks), 0)
        if not self._sim:
            raise RuntimeError("the firmware model refused its callbacks")
        self._link_up = False
        self.set_link(link_up)

    def query(self, line: str) -> str:
        if not self._link_up:
            raise TransportError("the USB link is down: no board is answering")
        self.hardware._pending_exception = None
        reply = self._lib.ws_sim_feed(self._sim, line.encode("ascii"))
        if self.hardware._pending_exception is not None:
            exc = self.hardware._pending_exception
            self.hardware._pending_exception = None
            raise exc
        if not reply:
            raise TransportError(f"no reply to {line!r}")
        return reply.decode("ascii")

    def feed(self, text: str) -> list[str]:
        """Push raw characters through the firmware's line reader; return each reply."""
        if not self._link_up:
            raise TransportError("the USB link is down: no board is answering")
        replies = []
        for byte in text.encode("ascii"):
            reply = self._lib.ws_sim_putc(self._sim, byte)
            if reply:
                replies.append(reply.decode("ascii"))
        return replies

    def poll(self) -> None:
        """Run the firmware's main-loop poll, which runs whether or not the host is connected."""
        self._lib.ws_sim_poll(self._sim)

    def set_link(self, up: bool) -> None:
        if up == self._link_up:
            return
        self._link_up = up
        self._lib.ws_sim_link(self._sim, int(up))

    @property
    def link_up(self) -> bool:
        return self._link_up

    def close(self) -> None:
        if self._sim:
            self._lib.ws_sim_free(self._sim)
            self._sim = None
        self.die.close()
