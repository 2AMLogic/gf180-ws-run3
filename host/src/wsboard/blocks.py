"""The die's blocks, one class each, on its shared serial bus."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

from .protocol import decode_frame, encode_frame

if TYPE_CHECKING:
    from .client import Board


class Block:
    """One block of the die, reached through its own select line.

    Register frames follow the bus convention shared by the blocks: a command byte
    ``{RW, ADDR[6:0]}`` then one data byte. ``registers`` maps a register's name, as its
    block's own register specification spells it, to its address; it stays empty until
    that specification is pinned in this repository with the block's integration. Until
    then use :meth:`read_register` and :meth:`write_register`, or :meth:`transfer` for a
    raw frame.
    """

    select: ClassVar[str]
    registers: ClassVar[Mapping[str, int]] = {}

    def __init__(self, board: Board) -> None:
        self.board = board

    def transfer(self, data: bytes) -> bytes:
        """Shift one frame with this block selected; return the bytes on MISO."""
        return self.board.transfer(self.select, data)

    def read_register(self, address: int) -> int:
        return decode_frame(self.transfer(encode_frame(address, write=False)))

    def write_register(self, address: int, value: int) -> None:
        self.transfer(encode_frame(address, value))

    def read(self, name: str) -> int:
        return self.read_register(self._address(name))

    def write(self, name: str, value: int) -> None:
        self.write_register(self._address(name), value)

    def _address(self, name: str) -> int:
        try:
            return self.registers[name]
        except KeyError:
            raise KeyError(
                f"{type(self).__name__} has no register named {name!r}; its register "
                "specification is not pinned in this repository yet"
            ) from None


class AntifuseBlock(Block):
    """The antifuse characterization array's controller (``CS_N_AF``)."""

    select = "AF"


class EfuseBlock(Block):
    """The eFuse array's controller (``CS_N_EF``)."""

    select = "EF"


class AuxBlock(Block):
    """The auxiliary block: pump enable and converter control (``CS_N_AUX``)."""

    select = "AUX"


@dataclass(frozen=True)
class Selection:
    """The select register's 13 committed outputs."""

    addr: int
    meas_en: bool
    ro_en: bool
    ro_read: bool

    @property
    def all_branches_open(self) -> bool:
        """The reset code, ``0x00`` in both registers: no path through the structures is selected."""
        return self.addr == 0 and not (self.meas_en or self.ro_en or self.ro_read)


class SelectRegisterBlock(Block):
    """The die-level select register (``CS_N_SEL``), named as ``src/sel_reg.sv`` names it.

    ``SEL0`` holds ADDR[7:0] in a shadow; ``SEL1`` bit 4 is RO_READ, bit 3 RO_EN, bit 2
    MEAS_EN and bits 1:0 ADDR[9:8]. A ``SEL1`` write commits the shadow and its own bits to
    the outputs together; a ``SEL0`` write alone moves nothing.
    """

    select = "SEL"
    registers: ClassVar[Mapping[str, int]] = {"SEL0": 0x00, "SEL1": 0x01}

    def commit(
        self,
        *,
        addr: int = 0,
        meas_en: bool = False,
        ro_en: bool = False,
        ro_read: bool = False,
    ) -> None:
        """Move every selection input at once: the SEL0 write, then the SEL1 write that commits it."""
        if not 0 <= addr <= 0x3FF:
            raise ValueError(f"ADDR {addr} outside 0x000..0x3FF")
        self.write("SEL0", addr & 0xFF)
        self.write(
            "SEL1", ((addr >> 8) & 0x3) | (meas_en << 2) | (ro_en << 3) | (ro_read << 4)
        )

    def selection(self) -> Selection:
        """Read the committed outputs back."""
        sel0, sel1 = self.read("SEL0"), self.read("SEL1")
        return Selection(
            ((sel1 & 0x3) << 8) | sel0,
            bool(sel1 & 0x4),
            bool(sel1 & 0x8),
            bool(sel1 & 0x10),
        )
