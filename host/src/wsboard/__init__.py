"""Host library for the shared-die test board.

One :class:`Board` per controller, reached through a :class:`~wsboard.transport.Transport`: a
USB serial port, or :class:`~wsboard.firmware_sim.FirmwareSimTransport` to run the firmware's
protocol core against a model of the die with no hardware.
"""

from .blocks import (
    AntifuseBlock,
    AuxBlock,
    Block,
    EfuseBlock,
    Selection,
    SelectRegisterBlock,
)
from .client import (
    Board,
    BoardStatus,
    ClockState,
    Identification,
    Monitor,
    RingOscillatorReading,
    Supplies,
)
from .die_model import (
    DieInterface,
    DieInterfaceModel,
    Frame,
    SelectRegisterModel,
    SerialBusBlock,
)
from .firmware_sim import FirmwareSimTransport, Ina228Model, Lm75bModel, SimHardware
from .hooks import InstrumentHooks
from .protocol import (
    ERROR_CLASSES,
    HV_PATHS,
    PROTO_VERSION,
    SELECTS,
    BadArgument,
    BadArgumentCount,
    BoardTimeout,
    InternalError,
    NotFitted,
    NotReady,
    OutOfRange,
    ProtocolError,
    ProtocolVersionError,
    ProtocolViolation,
    TooLong,
    UnknownCommand,
    encode_frame,
)
from .rtl_model import RtlSelectRegister, compile_sel_reg_sim, iverilog_available
from .transport import SerialTransport, Transport, TransportError, TransportTimeout

__all__ = [
    "ERROR_CLASSES",
    "HV_PATHS",
    "PROTO_VERSION",
    "SELECTS",
    "AntifuseBlock",
    "AuxBlock",
    "BadArgument",
    "BadArgumentCount",
    "Block",
    "Board",
    "BoardStatus",
    "BoardTimeout",
    "ClockState",
    "DieInterface",
    "DieInterfaceModel",
    "EfuseBlock",
    "FirmwareSimTransport",
    "Frame",
    "Identification",
    "Ina228Model",
    "InstrumentHooks",
    "InternalError",
    "Lm75bModel",
    "Monitor",
    "NotFitted",
    "NotReady",
    "OutOfRange",
    "ProtocolError",
    "ProtocolVersionError",
    "ProtocolViolation",
    "RingOscillatorReading",
    "RtlSelectRegister",
    "SelectRegisterBlock",
    "SelectRegisterModel",
    "Selection",
    "SerialBusBlock",
    "SerialTransport",
    "SimHardware",
    "Supplies",
    "TooLong",
    "Transport",
    "TransportError",
    "TransportTimeout",
    "UnknownCommand",
    "compile_sel_reg_sim",
    "encode_frame",
    "iverilog_available",
]
