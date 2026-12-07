"""Models of the die's serial interface, for running the firmware and the host library without hardware.

:class:`DieInterface` is the one adapter the simulated controller talks to.
:class:`DieInterfaceModel` is the stand-in: a byte-addressed register file behind each select,
with the select register's commit-on-SEL1 behaviour. A block whose RTL is in this repository
is simulated instead: :mod:`wsboard.rtl_model` runs ``src/sel_reg.sv`` in Icarus Verilog behind
the same interface.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass

from .protocol import REG_ADDRESS_MASK, REG_WRITE, SELECTS

FLOATING_MISO = 0xFF


@dataclass(frozen=True)
class Frame:
    """One chip-select-low transaction the controller sent to a block."""

    select: str
    mosi: bytes
    miso: bytes
    sclk_hz: int
    time_us: int


class SerialBusBlock:
    """Protocol-level stand-in for one block behind a select line.

    A byte-addressed register file. A frame is a command byte ``{RW, ADDR[6:0]}`` followed by
    one data byte; a read returns ``0x00`` for the command byte and the register in the second
    byte, a write returns zeros. ``frames`` logs every frame as ``(mosi, miso)``.
    """

    reset_value = 0x00

    def __init__(self) -> None:
        self.registers = [self.reset_value] * (REG_ADDRESS_MASK + 1)
        self.frames: list[tuple[bytes, bytes]] = []
        self.errors: list[str] = []

    def reset(self) -> None:
        self.registers = [self.reset_value] * (REG_ADDRESS_MASK + 1)

    def set_clock(self, hz: int) -> None:
        """The die clock changed; a stand-in keeps no time."""

    def transfer(self, mosi: bytes, *, sclk_hz: int, cs_us: int) -> bytes:
        miso = self._transfer(mosi)
        self.frames.append((bytes(mosi), miso))
        return miso

    def _transfer(self, mosi: bytes) -> bytes:
        if len(mosi) != 2:
            self.errors.append(f"{len(mosi)}-byte frame")
            return bytes(len(mosi))
        command, data = mosi
        address = command & REG_ADDRESS_MASK
        if command & REG_WRITE:
            self.write(address, data)
            return bytes(2)
        return bytes([0x00, self.read(address)])

    def read(self, address: int) -> int:
        return self.registers[address]

    def write(self, address: int, data: int) -> None:
        self.registers[address] = data

    def close(self) -> None:
        """Release whatever the block holds; a stand-in holds nothing."""


class SelectRegisterModel(SerialBusBlock):
    """The die-level select register behind ``CS_N_SEL``, as ``src/sel_reg.sv`` describes it.

    ``SEL0`` (``0x00``) holds ADDR[7:0] in a shadow; a write to ``SEL1`` (``0x01``) moves the
    shadow and its own low five bits, RO_READ, RO_EN, MEAS_EN and ADDR[9:8], to the 13 outputs
    in one step. Reads return the committed outputs; an unknown address reads as zero and
    ignores writes.
    """

    SEL0 = 0x00
    SEL1 = 0x01
    OUTPUT_BITS = 13

    def __init__(self) -> None:
        super().__init__()
        self.shadow = self.reset_value
        self.outputs = 0

    def reset(self) -> None:
        super().reset()
        self.shadow = self.reset_value
        self.outputs = 0

    @property
    def addr(self) -> int:
        return self.outputs & 0x3FF

    @property
    def meas_en(self) -> int:
        return (self.outputs >> 10) & 1

    @property
    def ro_en(self) -> int:
        return (self.outputs >> 11) & 1

    @property
    def ro_read(self) -> int:
        return (self.outputs >> 12) & 1

    @property
    def all_branches_open(self) -> bool:
        return self.outputs == 0

    def read(self, address: int) -> int:
        if address == self.SEL0:
            return self.outputs & 0xFF
        if address == self.SEL1:
            return (self.outputs >> 8) & 0x1F
        return 0x00

    def write(self, address: int, data: int) -> None:
        if address == self.SEL0:
            self.shadow = data
        elif address == self.SEL1:
            self.outputs = ((data & 0x1F) << 8) | self.shadow


class DieInterface(ABC):
    """What the controller's serial bus and control lines are connected to."""

    @abstractmethod
    def transfer(
        self,
        select: str,
        mosi: bytes,
        *,
        sclk_hz: int,
        cs_us: int = 0,
        time_us: int = 0,
    ) -> bytes:
        """Shift one frame with ``select`` low and return the bytes on MISO."""

    def set_select(self, select: str, level: bool) -> None:
        """The controller changed one select line (``True`` is high)."""

    def set_clock(self, on: bool, hz: int) -> None:
        """The controller started or stopped the die clock."""

    def set_power(self, on: bool) -> None:
        """The controller enabled or disabled the die supply."""

    def reset(self) -> None:
        """The controller asserted the die reset."""

    def close(self) -> None:
        """Release what the interface holds."""


class DieInterfaceModel(DieInterface):
    """The default stand-in: one :class:`SerialBusBlock` per select.

    Every frame is logged in :attr:`frames`. Anything a block would reject, such as a frame with
    the die unpowered or its clock stopped, or two selects low at once, is recorded in
    :attr:`errors` instead of raised, because the controller firmware calls back into this model.
    """

    CLK_CYCLES_PER_SCLK = 8

    def __init__(self, blocks: Mapping[str, SerialBusBlock] | None = None) -> None:
        if blocks is None:
            blocks = {
                name: SelectRegisterModel() if name == "SEL" else SerialBusBlock()
                for name in SELECTS
            }
        unknown = sorted(set(blocks) - set(SELECTS))
        if unknown:
            raise ValueError(f"no select line for block(s): {', '.join(unknown)}")
        self.blocks = dict(blocks)
        self.selects = dict.fromkeys(SELECTS, True)
        self.frames: list[Frame] = []
        self.errors: list[str] = []
        self.powered = False
        self.clock_hz = 0

    def transfer(
        self,
        select: str,
        mosi: bytes,
        *,
        sclk_hz: int,
        cs_us: int = 0,
        time_us: int = 0,
    ) -> bytes:
        block = self.blocks.get(select)
        if block is None:
            self.errors.append(f"frame on {select}: no block behind that select")
            return bytes([FLOATING_MISO]) * len(mosi)
        if self.selects[select]:
            self.errors.append(f"frame on {select} while its select is high")
        others = [
            name for name, high in self.selects.items() if name != select and not high
        ]
        if others:
            self.errors.append(
                f"frame on {select} while {', '.join(others)} also selected"
            )
        if not self.powered:
            self.errors.append(f"frame on {select} with the die unpowered")
        elif not self.clock_hz:
            self.errors.append(f"frame on {select} with the die clock stopped")
        elif sclk_hz * self.CLK_CYCLES_PER_SCLK > self.clock_hz:
            self.errors.append(
                f"frame on {select}: SCLK {sclk_hz} Hz above clock/{self.CLK_CYCLES_PER_SCLK}"
            )
        miso = bytes(block.transfer(mosi, sclk_hz=sclk_hz, cs_us=cs_us))
        self.frames.append(
            Frame(
                select,
                bytes(mosi),
                miso[: len(mosi)].ljust(len(mosi), b"\x00"),
                sclk_hz,
                time_us,
            )
        )
        return miso

    def set_select(self, select: str, level: bool) -> None:
        self.selects[select] = level

    def set_clock(self, on: bool, hz: int) -> None:
        self.clock_hz = hz if on else 0
        for block in self.blocks.values():
            block.set_clock(self.clock_hz)

    def set_power(self, on: bool) -> None:
        if on == self.powered:
            return
        self.powered = on
        if not on:
            self.reset()

    def reset(self) -> None:
        for block in self.blocks.values():
            block.reset()

    def close(self) -> None:
        for block in self.blocks.values():
            block.close()
