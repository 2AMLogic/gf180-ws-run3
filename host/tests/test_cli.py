"""The command line against the firmware model, with no hardware."""

from __future__ import annotations

import io
import re
from contextlib import redirect_stdout

import pytest
import wsboard
from wsboard import PROTO_VERSION, Ina228Model, cli


def run(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out):
        code = wsboard.cli.main(list(argv))
    return code, out.getvalue()


def test_identify():
    code, out = run("identify")
    assert code == 0
    assert out == (
        "vendor    2AMLogic\nmodel     gf180-run3-testboard\nserial    SIM\n"
        f"firmware  0.1.0\nprotocol  {PROTO_VERSION}\n"
    )


def test_power_up_read_supplies_and_a_register():
    code, out = run(
        "-c",
        "power up",
        "-c",
        "supplies",
        "-c",
        "reg-write SEL SEL0 0x5A",
        "-c",
        "reg-write SEL SEL1 0x08",
        "-c",
        "reg-read SEL SEL0",
        "-c",
        "reg-read SEL 1",
        "-c",
        "xfer AF 8001",
        "-c",
        "status",
    )
    assert code == 0
    assert out == (
        "$ power up\npower up done\n"
        "$ supplies\nVDIE_MON 0 mV\ncurrent 0 nA\n"
        "$ reg-write SEL SEL0 0x5A\nSEL[SEL0] = 0x5A\n"
        "$ reg-write SEL SEL1 0x08\nSEL[SEL1] = 0x08\n"
        "$ reg-read SEL SEL0\nSEL[SEL0] = 0x5A\n"
        "$ reg-read SEL 1\nSEL[0x01] = 0x08\n"
        "$ xfer AF 8001\n0000\n"
        "$ status\n"
        "power     on\nclock     on 25000 kHz\nselects   AF=H EF=H AUX=H SEL=H RF=H\n"
        "hv        vpp=disarmed vprog=disarmed\npump      shorted\nsel_zero  0\n"
    )


def test_supplies_with_monitors_scripted():
    lsb = round(12.5e-3 * 0.082 / Ina228Model.shunt_lsb_volts)
    nanoamps = lsb * 625_000 // (8 * 82)
    out = io.StringIO()
    with wsboard.FirmwareSimTransport() as transport, redirect_stdout(out):
        transport.hardware.i2c_devices[Ina228Model.address] = Ina228Model(12.5e-3)
        board = wsboard.Board(transport)
        print(cli._supplies(board, None))
        print(cli._temp(board, None))
    assert (
        out.getvalue()
        == f"VDIE_MON 0 mV\ncurrent {nanoamps} nA\ntemperature 23.500 C\n"
    )
    assert nanoamps == 12_500_000


def test_state_commands():
    code, out = run(
        "-c",
        "power",
        "-c",
        "power up",
        "-c",
        "hv arm VPP",
        "-c",
        "hv",
        "-c",
        "pump measure",
        "-c",
        "pump",
        "-c",
        "clock freq 1000",
        "-c",
        "clock",
        "-c",
        "clock off",
        "-c",
        "clock",
        "-c",
        "ready",
        "-c",
        "ro 100",
        "-c",
        "reset",
        "-c",
        "safe",
        "-c",
        "hv disarm",
        "-c",
        "pump short",
        "-c",
        "power down",
        "-c",
        "power",
    )
    assert code == 0
    assert out.splitlines() == [
        "$ power",
        "power off",
        "$ power up",
        "power up done",
        "$ hv arm VPP",
        "vpp=armed vprog=disarmed",
        "$ hv",
        "vpp=armed vprog=disarmed",
        "$ pump measure",
        "pump measuring",
        "$ pump",
        "pump measuring",
        "$ clock freq 1000",
        "clock on 1000 kHz",
        "$ clock",
        "clock on 1000 kHz",
        "$ clock off",
        "clock off 1000 kHz",
        "$ clock",
        "clock off 1000 kHz",
        "$ ready",
        "0",
        "$ ro 100",
        "count 0 gate 100 ms frequency 0 Hz",
        "$ reset",
        "reset done",
        "$ safe",
        "safe",
        "$ hv disarm",
        "vpp=disarmed vprog=disarmed",
        "$ pump short",
        "pump shorted",
        "$ power down",
        "power down done",
        "$ power",
        "power off",
    ]


def test_a_board_error_stops_the_sequence_with_exit_code_1(capsys):
    code = cli.main(["-c", "hv arm VPP", "-c", "status"])
    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == "$ hv arm VPP\n"
    assert captured.err == "ERR 5 NOT READY\n"
    code = cli.main(["reg-read", "SEL", "0x80"])
    assert code == 1
    assert "outside 0x00..0x7F" in capsys.readouterr().err
    code = cli.main(["hv", "arm"])
    assert code == 1
    assert "hv arm needs a path" in capsys.readouterr().err
    for argv, message in (
        (["clock", "freq"], "needs a frequency"),
        (["clock", "on", "5"], "takes no frequency"),
    ):
        assert cli.main(argv) == 1
        assert message in capsys.readouterr().err


def test_argument_errors_exit_code_2(capsys):
    for argv, message in (
        ([], "required"),
        (["-c", "status", "identify"], "not both"),
        (["clock", "freq", "abc"], "invalid _number value"),
    ):
        with pytest.raises(SystemExit) as exited:
            cli.main(argv)
        assert exited.value.code == 2
        assert message in capsys.readouterr().err


def test_help_lists_the_commands():
    out = io.StringIO()
    with redirect_stdout(out), pytest.raises(SystemExit) as exited:
        wsboard.cli.main(["--help"])
    assert exited.value.code == 0
    for command in (
        "identify",
        "status",
        "safe",
        "power",
        "reset",
        "clock",
        "ready",
        "ro",
        "monitors",
        "supplies",
        "temp",
        "hv",
        "pump",
        "xfer",
        "reg-write",
        "reg-read",
    ):
        assert re.search(rf"\b{command}\b", out.getvalue()), command


def test_cli_against_the_rtl_select_register(sel_reg_sim, monkeypatch):
    die = wsboard.DieInterfaceModel(
        blocks={"SEL": wsboard.RtlSelectRegister(sel_reg_sim)}
    )
    transport = wsboard.FirmwareSimTransport(die)
    monkeypatch.setattr(cli, "FirmwareSimTransport", lambda: transport)
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main(
            [
                "-c",
                "power up",
                "-c",
                "reg-write SEL SEL0 0xA5",
                "-c",
                "reg-write SEL SEL1 0x15",
                "-c",
                "reg-read SEL SEL1",
            ]
        )
    assert code == 0
    assert out.getvalue().endswith("$ reg-read SEL SEL1\nSEL[SEL1] = 0x15\n")
    assert transport._sim is None


def test_bad_serial_port_exits_cleanly_without_traceback(monkeypatch, capsys):
    def fail_open(port, *, timeout=5.0):
        raise OSError(f"could not open port {port}")

    monkeypatch.setattr(cli, "SerialTransport", fail_open)
    assert cli.main(["--port", "/dev/nonexistent", "identify"]) == 2
    assert "wsboard: could not open port /dev/nonexistent" in capsys.readouterr().err
