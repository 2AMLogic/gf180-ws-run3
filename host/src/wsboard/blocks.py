"""The die's blocks, one class each, on its shared serial bus."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

from .protocol import BoardTimeout, ProtocolViolation, decode_frame, encode_frame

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


@dataclass(frozen=True)
class Selection:
    """The select register's 13 committed outputs."""

    addr: int
    meas_en: bool
    ro_en: bool
    ro_read: bool

    def __post_init__(self) -> None:
        if not 0 <= self.addr <= 0x3FF:
            raise ValueError(f"ADDR {self.addr} outside 0x000..0x3FF")

    @property
    def all_branches_open(self) -> bool:
        """The reset code, ``0x00`` in both registers: no path through the structures is selected."""
        return self.addr == 0 and not (self.meas_en or self.ro_en or self.ro_read)

    def to_bytes(self) -> tuple[int, int]:
        """Encode ``(sel0, sel1)`` matching ``src/sel_reg.sv``."""
        sel0 = self.addr & 0xFF
        sel1 = (
            ((self.addr >> 8) & SelectRegisterBlock.SEL1_ADDR_HI_MASK)
            | (SelectRegisterBlock.SEL1_MEAS_EN if self.meas_en else 0)
            | (SelectRegisterBlock.SEL1_RO_EN if self.ro_en else 0)
            | (SelectRegisterBlock.SEL1_RO_READ if self.ro_read else 0)
        )
        return sel0, sel1

    @classmethod
    def from_bytes(cls, sel0: int, sel1: int) -> Selection:
        """Decode ``(sel0, sel1)`` register bytes into a :class:`Selection`."""
        return cls(
            addr=((sel1 & SelectRegisterBlock.SEL1_ADDR_HI_MASK) << 8) | (sel0 & 0xFF),
            meas_en=bool(sel1 & SelectRegisterBlock.SEL1_MEAS_EN),
            ro_en=bool(sel1 & SelectRegisterBlock.SEL1_RO_EN),
            ro_read=bool(sel1 & SelectRegisterBlock.SEL1_RO_READ),
        )


class SelectRegisterBlock(Block):
    """The die-level select register (``CS_N_SEL``), named as ``src/sel_reg.sv`` names it.

    ``SEL0`` holds ADDR[7:0] in a shadow; ``SEL1`` bit 4 is RO_READ, bit 3 RO_EN, bit 2
    MEAS_EN and bits 1:0 ADDR[9:8]. A ``SEL1`` write commits the shadow and its own bits to
    the outputs together; a ``SEL0`` write alone moves nothing.
    """

    select = "SEL"

    SEL0: ClassVar[int] = 0x00
    SEL1: ClassVar[int] = 0x01
    SEL1_ADDR_HI_MASK: ClassVar[int] = 0x03
    SEL1_MEAS_EN: ClassVar[int] = 1 << 2
    SEL1_RO_EN: ClassVar[int] = 1 << 3
    SEL1_RO_READ: ClassVar[int] = 1 << 4

    registers: ClassVar[Mapping[str, int]] = {"SEL0": SEL0, "SEL1": SEL1}

    @classmethod
    def encode(
        cls,
        *,
        addr: int = 0,
        meas_en: bool = False,
        ro_en: bool = False,
        ro_read: bool = False,
    ) -> tuple[int, int]:
        """Return the ``(sel0, sel1)`` register pair for the requested 13-bit selection."""
        return Selection(
            addr=addr,
            meas_en=bool(meas_en),
            ro_en=bool(ro_en),
            ro_read=bool(ro_read),
        ).to_bytes()

    def commit(
        self,
        *,
        addr: int = 0,
        meas_en: bool = False,
        ro_en: bool = False,
        ro_read: bool = False,
    ) -> None:
        """Move every selection input at once: the SEL0 write, then the SEL1 write that commits it."""
        sel0, sel1 = self.encode(
            addr=addr, meas_en=meas_en, ro_en=ro_en, ro_read=ro_read
        )
        self.write("SEL0", sel0)
        self.write("SEL1", sel1)

    def clear(self) -> None:
        """Open every branch by committing ``0x00`` to both ``SEL0`` and ``SEL1``."""
        self.commit()

    def selection(self) -> Selection:
        """Read the committed outputs back."""
        return Selection.from_bytes(self.read("SEL0"), self.read("SEL1"))

    def set_ro_read(
        self,
        ro_read: bool,
        *,
        addr: int | None = None,
        meas_en: bool | None = None,
        ro_en: bool | None = None,
    ) -> Selection:
        """Toggle or set ``SEL1`` bit 4 (``RO_READ``) while preserving unspecified committed bits."""
        current = (
            self.selection()
            if (addr is None or meas_en is None or ro_en is None)
            else None
        )
        next_sel = Selection(
            addr=current.addr if addr is None else addr,
            meas_en=current.meas_en if meas_en is None else bool(meas_en),
            ro_en=current.ro_en if ro_en is None else bool(ro_en),
            ro_read=bool(ro_read),
        )
        self.commit(
            addr=next_sel.addr,
            meas_en=next_sel.meas_en,
            ro_en=next_sel.ro_en,
            ro_read=next_sel.ro_read,
        )
        return next_sel


@dataclass(frozen=True)
class CbcmConfig:
    """Configuration of ``src/cbcm_drive.sv`` behind ``CS_N_AUX`` (``0x10..0x13``)."""

    enabled: bool
    div: int
    dead: int

    @property
    def effective_dead(self) -> int:
        """Clamped non-overlap dead time in ``CLK`` cycles (at least 1)."""
        return 1 if self.dead == 0 else self.dead

    @property
    def effective_div(self) -> int:
        """Clamped half-period in ``CLK`` cycles (at least ``effective_dead + 1``)."""
        dead = self.effective_dead
        return dead + 1 if self.div <= dead else self.div

    @property
    def effective_high(self) -> int:
        """Active high phase width in ``CLK`` cycles for each of ``phi1`` and ``phi2``."""
        return self.effective_div - self.effective_dead

    def frequency_hz(self, clock_hz: int = 25_000_000) -> float:
        """Output frequency of ``phi1`` / ``phi2`` in Hz at ``clock_hz`` (0.0 when disabled)."""
        if not self.enabled or clock_hz <= 0:
            return 0.0
        return clock_hz / (2.0 * self.effective_div)


@dataclass(frozen=True)
class FreqCounterStatus:
    """Status flags of ``src/freq_counter.sv`` (``FREQ_STATUS``, ``0x01``)."""

    done: bool
    busy: bool
    overflow: bool


@dataclass(frozen=True)
class FreqCounterMeasurement:
    """Completed gated edge-count measurement from ``src/freq_counter.sv``."""

    channel: int
    gate_cycles: int
    count: int
    overflow: bool
    clock_hz: int

    @property
    def frequency_hz(self) -> float:
        """Measured input frequency in Hz for the given ``clock_hz`` and ``gate_cycles``."""
        if self.gate_cycles <= 0 or self.clock_hz <= 0:
            return 0.0
        return (self.count * self.clock_hz) / float(self.gate_cycles)


@dataclass(frozen=True)
class SpineStatus:
    """Live spine status byte at ``OBS_STAT`` (``0x22``)."""

    freq_done: bool
    cbcm_phi1: bool
    cbcm_phi2: bool


class AuxBlock(Block):
    """The Release A.0 shared digital spine behind ``CS_N_AUX`` (``src/chip_core.sv``).

    Address map:
      - ``0x00..0x0A``: ``src/freq_counter.sv`` (250 MHz 8-channel gated frequency counter;
        channel 0 loops back ``cbcm_drive.phi1`` in Release A.0)
      - ``0x10..0x13``: ``src/cbcm_drive.sv`` (shared non-overlapping two-phase CBCM clock)
      - ``0x20..0x23``: read-only spine observation & Release A.0 signature (``0xA0``)
    """

    select = "AUX"

    # Frequency counter registers (0x00..0x0A)
    FREQ_CTRL: ClassVar[int] = 0x00
    FREQ_STATUS: ClassVar[int] = 0x01
    FREQ_IN_SEL: ClassVar[int] = 0x02
    FREQ_GATE0: ClassVar[int] = 0x03
    FREQ_GATE1: ClassVar[int] = 0x04
    FREQ_GATE2: ClassVar[int] = 0x05
    FREQ_GATE3: ClassVar[int] = 0x06
    FREQ_COUNT0: ClassVar[int] = 0x07
    FREQ_COUNT1: ClassVar[int] = 0x08
    FREQ_COUNT2: ClassVar[int] = 0x09
    FREQ_COUNT3: ClassVar[int] = 0x0A

    FREQ_CTRL_START: ClassVar[int] = 1 << 0
    FREQ_STATUS_DONE: ClassVar[int] = 1 << 0
    FREQ_STATUS_BUSY: ClassVar[int] = 1 << 1
    FREQ_STATUS_OVF: ClassVar[int] = 1 << 2
    FREQ_NUM_INPUTS: ClassVar[int] = 8
    FREQ_INPUT_CBCM_PHI1: ClassVar[int] = 0

    # CBCM non-overlapping clock generator registers (0x10..0x13)
    CBCM_CTRL: ClassVar[int] = 0x10
    CBCM_DIV0: ClassVar[int] = 0x11
    CBCM_DIV1: ClassVar[int] = 0x12
    CBCM_DEAD: ClassVar[int] = 0x13
    CBCM_CTRL_EN: ClassVar[int] = 1 << 0

    # Read-only spine observation & die signature registers (0x20..0x23)
    OBS_SEL0: ClassVar[int] = 0x20
    OBS_SEL1: ClassVar[int] = 0x21
    OBS_STAT: ClassVar[int] = 0x22
    DIE_ID: ClassVar[int] = 0x23

    OBS_STAT_FREQ_DONE: ClassVar[int] = 1 << 0
    OBS_STAT_CBCM_PHI1: ClassVar[int] = 1 << 1
    OBS_STAT_CBCM_PHI2: ClassVar[int] = 1 << 2
    DIE_SIGNATURE_A0: ClassVar[int] = 0xA0

    registers: ClassVar[Mapping[str, int]] = {
        "FREQ_CTRL": FREQ_CTRL,
        "FREQ_STATUS": FREQ_STATUS,
        "FREQ_IN_SEL": FREQ_IN_SEL,
        "FREQ_GATE0": FREQ_GATE0,
        "FREQ_GATE1": FREQ_GATE1,
        "FREQ_GATE2": FREQ_GATE2,
        "FREQ_GATE3": FREQ_GATE3,
        "FREQ_COUNT0": FREQ_COUNT0,
        "FREQ_COUNT1": FREQ_COUNT1,
        "FREQ_COUNT2": FREQ_COUNT2,
        "FREQ_COUNT3": FREQ_COUNT3,
        "CBCM_CTRL": CBCM_CTRL,
        "CBCM_DIV0": CBCM_DIV0,
        "CBCM_DIV1": CBCM_DIV1,
        "CBCM_DEAD": CBCM_DEAD,
        "OBS_SEL0": OBS_SEL0,
        "OBS_SEL1": OBS_SEL1,
        "OBS_STAT": OBS_STAT,
        "DIE_ID": DIE_ID,
    }

    def die_signature(self) -> int:
        """Read ``DIE_ID`` (``0x23``; ``0xA0`` on Release A.0)."""
        return self.read("DIE_ID")

    def verify_signature(self, expected: int = DIE_SIGNATURE_A0) -> int:
        """Read ``DIE_ID`` and raise :class:`ProtocolViolation` if it differs from ``expected``."""
        sig = self.die_signature()
        if sig != expected:
            raise ProtocolViolation(
                f"expected AUX DIE_ID 0x{expected:02X}, got 0x{sig:02X}"
            )
        return sig

    def observe_selection(self) -> Selection:
        """Read ``sel_reg``'s 13 committed outputs via ``OBS_SEL0``/``OBS_SEL1`` (``0x20..0x21``)."""
        return Selection.from_bytes(self.read("OBS_SEL0"), self.read("OBS_SEL1"))

    def observe_status(self) -> SpineStatus:
        """Read ``OBS_STAT`` (``0x22``)."""
        raw = self.read("OBS_STAT")
        return SpineStatus(
            freq_done=bool(raw & self.OBS_STAT_FREQ_DONE),
            cbcm_phi1=bool(raw & self.OBS_STAT_CBCM_PHI1),
            cbcm_phi2=bool(raw & self.OBS_STAT_CBCM_PHI2),
        )

    def configure_cbcm(
        self,
        *,
        div: int = 2,
        dead: int = 1,
        enable: bool = True,
    ) -> None:
        """Configure ``cbcm_drive``'s 16-bit half-period ``div``, 8-bit ``dead`` time, and enable."""
        if not 0 <= div <= 0xFFFF:
            raise ValueError(f"CBCM div {div} outside 0x0000..0xFFFF")
        if not 0 <= dead <= 0xFF:
            raise ValueError(f"CBCM dead {dead} outside 0x00..0xFF")
        self.write("CBCM_DIV0", div & 0xFF)
        self.write("CBCM_DIV1", (div >> 8) & 0xFF)
        self.write("CBCM_DEAD", dead)
        self.write("CBCM_CTRL", self.CBCM_CTRL_EN if enable else 0x00)

    def enable_cbcm(self) -> None:
        """Assert ``CBCM_CTRL.EN = 1`` without altering ``DIV`` or ``DEAD``."""
        self.write("CBCM_CTRL", self.CBCM_CTRL_EN)

    def disable_cbcm(self) -> None:
        """Deassert ``CBCM_CTRL.EN = 0``, driving both ``phi1`` and ``phi2`` low."""
        self.write("CBCM_CTRL", 0x00)

    def cbcm_config(self) -> CbcmConfig:
        """Read back ``cbcm_drive``'s enable, 16-bit ``div``, and 8-bit ``dead`` registers."""
        ctrl = self.read("CBCM_CTRL")
        div0 = self.read("CBCM_DIV0")
        div1 = self.read("CBCM_DIV1")
        dead = self.read("CBCM_DEAD")
        return CbcmConfig(
            enabled=bool(ctrl & self.CBCM_CTRL_EN),
            div=div0 | (div1 << 8),
            dead=dead,
        )

    def select_freq_input(self, channel: int) -> None:
        """Select ``freq_counter`` oscillator input ``0 .. FREQ_NUM_INPUTS - 1``."""
        if not 0 <= channel < self.FREQ_NUM_INPUTS:
            raise ValueError(
                f"freq_counter channel {channel} outside 0..{self.FREQ_NUM_INPUTS - 1}"
            )
        self.write("FREQ_IN_SEL", channel)

    def write_freq_gate(self, gate_cycles: int) -> None:
        """Write the 32-bit measurement gate window in ``CLK`` cycles (``FREQ_GATE0..3``)."""
        if not 0 <= gate_cycles <= 0xFFFF_FFFF:
            raise ValueError(
                f"freq_counter gate_cycles {gate_cycles} outside 0..0xFFFFFFFF"
            )
        self.write("FREQ_GATE0", (gate_cycles >> 0) & 0xFF)
        self.write("FREQ_GATE1", (gate_cycles >> 8) & 0xFF)
        self.write("FREQ_GATE2", (gate_cycles >> 16) & 0xFF)
        self.write("FREQ_GATE3", (gate_cycles >> 24) & 0xFF)

    def read_freq_gate(self) -> int:
        """Read back the 32-bit ``FREQ_GATE0..3`` value in ``CLK`` cycles."""
        b0 = self.read("FREQ_GATE0")
        b1 = self.read("FREQ_GATE1")
        b2 = self.read("FREQ_GATE2")
        b3 = self.read("FREQ_GATE3")
        return b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)

    def start_freq_counter(self) -> None:
        """Pulse ``FREQ_CTRL.START = 1`` to begin a gated frequency measurement."""
        self.write("FREQ_CTRL", self.FREQ_CTRL_START)

    def freq_status(self) -> FreqCounterStatus:
        """Read ``FREQ_STATUS`` (``0x01``)."""
        raw = self.read("FREQ_STATUS")
        return FreqCounterStatus(
            done=bool(raw & self.FREQ_STATUS_DONE),
            busy=bool(raw & self.FREQ_STATUS_BUSY),
            overflow=bool(raw & self.FREQ_STATUS_OVF),
        )

    def read_freq_count(self) -> int:
        """Read back the latched 32-bit ``FREQ_COUNT0..3`` edge count."""
        b0 = self.read("FREQ_COUNT0")
        b1 = self.read("FREQ_COUNT1")
        b2 = self.read("FREQ_COUNT2")
        b3 = self.read("FREQ_COUNT3")
        return b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)

    def measure_frequency(
        self,
        *,
        channel: int = FREQ_INPUT_CBCM_PHI1,
        gate_cycles: int = 2500,
        clock_hz: int | None = None,
        max_polls: int = 256,
    ) -> FreqCounterMeasurement:
        """Program ``channel`` and ``gate_cycles``, start ``freq_counter``, poll until ``DONE``, and read ``COUNT``."""
        if max_polls < 1:
            raise ValueError(f"max_polls {max_polls} must be >= 1")
        if clock_hz is not None and clock_hz <= 0:
            raise ValueError(f"clock_hz {clock_hz} must be > 0")

        resolved_clock_hz = (
            clock_hz if clock_hz is not None else self.board.clock().khz * 1000
        )
        self.select_freq_input(channel)
        self.write_freq_gate(gate_cycles)
        self.start_freq_counter()

        for _ in range(max_polls):
            status = self.freq_status()
            if status.done and not status.busy:
                count = self.read_freq_count()
                return FreqCounterMeasurement(
                    channel=channel,
                    gate_cycles=gate_cycles,
                    count=count,
                    overflow=status.overflow,
                    clock_hz=resolved_clock_hz,
                )
        raise BoardTimeout(
            BoardTimeout.code,
            f"freq_counter did not finish within {max_polls} status polls "
            f"(channel={channel}, gate_cycles={gate_cycles})",
        )
