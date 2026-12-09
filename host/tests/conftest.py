"""Shared fixtures: the firmware's protocol core, built natively, behind a simulated board."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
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
