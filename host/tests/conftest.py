"""Shared fixtures: the firmware's protocol core, built natively, behind a simulated board."""

from __future__ import annotations

import subprocess
from collections import deque
from pathlib import Path

import pytest
from wsboard import client, transport
from wsboard import (
    Board,
    DieInterfaceModel,
    FirmwareSimTransport,
    RtlAuxSpine,
    RtlSelectRegister,
    SerialBusBlock,
    compile_aux_sim,
    compile_sel_reg_sim,
    iverilog_available,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIRMWARE = REPO_ROOT / "firmware"


@pytest.fixture(scope="session", autouse=True)
def firmware_library():
    """Build the firmware's protocol core when the committed sources are newer than the library."""
    subprocess.run(["make", "-C", str(FIRMWARE), "native"], check=True)


@pytest.fixture
def link():
    with FirmwareSimTransport() as transport:
        yield transport


@pytest.fixture
def board(link):
    return Board(link)


@pytest.fixture(scope="session")
def sel_reg_sim():
    if not iverilog_available():
        pytest.skip("Icarus Verilog (iverilog, vvp) is not installed")
    return compile_sel_reg_sim()


@pytest.fixture
def rtl_link(sel_reg_sim):
    """A controller whose select register is ``src/sel_reg.sv`` in Icarus Verilog; the other
    selects keep the stand-in."""
    die = DieInterfaceModel(
        blocks={
            "AF": SerialBusBlock(),
            "EF": SerialBusBlock(),
            "AUX": SerialBusBlock(),
            "SEL": RtlSelectRegister(sel_reg_sim),
        }
    )
    with FirmwareSimTransport(die) as transport:
        yield transport


@pytest.fixture
def rtl_board(rtl_link):
    return Board(rtl_link)


@pytest.fixture(scope="session")
def aux_spine_sim():
    if not iverilog_available():
        pytest.skip("Icarus Verilog (iverilog, vvp) is not installed")
    return compile_aux_sim()


@pytest.fixture
def aux_rtl_link(aux_spine_sim):
    """A controller whose AUX and SEL selects both route into ``src/chip_core.sv`` in Icarus Verilog."""
    spine = RtlAuxSpine(aux_spine_sim)
    die = DieInterfaceModel(
        blocks={
            "AF": SerialBusBlock(),
            "EF": SerialBusBlock(),
            "AUX": spine,
            "SEL": spine.sel_block(),
        }
    )
    with FirmwareSimTransport(die) as transport:
        yield transport


@pytest.fixture
def aux_rtl_board(aux_rtl_link):
    return Board(aux_rtl_link)


@pytest.fixture
def scripted_serial(monkeypatch):
    """A serial port with scheduled reply fragments and a deterministic clock."""
    class Clock:
        now = 0.0

        def monotonic(self):
            return self.now

        def sleep(self, seconds):
            self.now += seconds

    clock = Clock()
    monkeypatch.setattr(client, "time", clock)
    monkeypatch.setattr(transport, "time", clock)

    class Port:
        class SerialTimeoutException(OSError):
            pass

        def __init__(self, reply, write_delay):
            self.reply = reply
            self.write_delay = write_delay
            self.pending = deque()

        def Serial(self, *, timeout, write_timeout, **kwargs):
            self.timeout = timeout
            self.write_timeout = write_timeout
            return self

        def reset_input_buffer(self):
            self.pending.clear()

        def write(self, data):
            if self.write_delay > self.write_timeout:
                clock.sleep(self.write_timeout)
                raise self.SerialTimeoutException("write timed out")
            clock.sleep(self.write_delay)
            line = data.decode("ascii").rstrip("\n")
            self.pending.extend(
                (clock.now + delay, byte)
                for delay, fragment in self.reply(line)
                for byte in fragment
            )
            return len(data)

        def read(self, size):
            assert size == 1
            if self.pending and self.pending[0][0] <= clock.now + self.timeout:
                arrival, byte = self.pending.popleft()
                clock.now = max(clock.now, arrival)
                return bytes([byte])
            clock.sleep(self.timeout)
            return b""

        def readline(self):
            reply = bytearray()
            while (byte := self.read(1)):
                reply.extend(byte)
                if byte == b"\n":
                    break
            return bytes(reply)

        def close(self):
            pass

    def create(reply, *, write_delay=0.0):
        return Port(reply, write_delay), clock

    return create
