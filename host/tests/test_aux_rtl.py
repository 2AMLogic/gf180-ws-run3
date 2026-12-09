"""The Release A.0 digital spine (``src/chip_core.sv``) in Icarus Verilog behind the real firmware."""

from __future__ import annotations

import io
from contextlib import redirect_stdout

import pytest
import wsboard
from wsboard import (
    AuxBlock,
    CbcmConfig,
    ProtocolViolation,
    RtlAuxSpine,
    Selection,
    iverilog_available,
)

pytestmark = pytest.mark.skipif(
    not iverilog_available(), reason="Icarus Verilog (iverilog, vvp) is not installed"
)


def test_rtl_signature_and_cross_bus_select_observation(aux_rtl_link, aux_rtl_board):
    aux_rtl_board.power_up()
    aux = aux_rtl_board.aux
    select = aux_rtl_board.select_register

    assert aux.die_signature() == AuxBlock.DIE_SIGNATURE_A0 == 0xA0
    assert aux.verify_signature() == 0xA0
    with pytest.raises(ProtocolViolation):
        aux.verify_signature(expected=0x55)

    # At reset, both CS_N_SEL readback and CS_N_AUX spine observation report all open
    assert select.selection().all_branches_open
    assert aux.observe_selection().all_branches_open

    # Shadow SEL0 write alone must not move the live spine outputs observed on CS_N_AUX
    select.write("SEL0", 0xA5)
    assert aux.observe_selection() == Selection(0, False, False, False)

    # Atomic commit on SEL1 updates both CS_N_SEL readback and CS_N_AUX 0x20..0x21 observation
    select.commit(addr=0x2A5, meas_en=True, ro_en=True, ro_read=False)
    assert select.selection() == Selection(0x2A5, True, True, False)
    assert aux.observe_selection() == Selection(0x2A5, True, True, False)

    # set_ro_read flips SEL1 bit 4 (RO_READ) while preserving ADDR, MEAS_EN, RO_EN
    committed = select.set_ro_read(True)
    assert committed == Selection(0x2A5, True, True, True)
    assert aux.observe_selection() == Selection(0x2A5, True, True, True)

    select.clear()
    assert aux.observe_selection().all_branches_open
    assert aux_rtl_link.hardware.errors == [] and aux_rtl_link.die.errors == []


def test_rtl_cbcm_drive_and_freq_counter_self_test_loop(aux_rtl_link, aux_rtl_board):
    aux_rtl_board.power_up()
    aux = aux_rtl_board.aux

    # Reset configuration of cbcm_drive: disabled, DIV=2, DEAD=1
    assert aux.cbcm_config() == CbcmConfig(enabled=False, div=2, dead=1)

    # While cbcm_drive is disabled, channel 0 (cbcm_phi1) produces 0 rising edges
    idle_meas = aux.measure_frequency(channel=0, gate_cycles=120)
    assert idle_meas.count == 0
    assert idle_meas.frequency_hz == 0.0
    assert not idle_meas.overflow
    assert aux.observe_status().freq_done

    # Enable cbcm_drive at DIV=2, DEAD=1 -> f_phi1 = 25 MHz / (2 * 2) = 6.25 MHz (~50 edges / 200 CLK)
    aux.configure_cbcm(div=2, dead=1, enable=True)
    assert aux.cbcm_config() == CbcmConfig(enabled=True, div=2, dead=1)
    assert aux.read_freq_gate() == 120

    m_div2 = aux.measure_frequency(channel=0, gate_cycles=200)
    assert m_div2.channel == 0
    assert m_div2.gate_cycles == 200
    assert 49 <= m_div2.count <= 51
    assert 6_125_000.0 <= m_div2.frequency_hz <= 6_375_000.0
    assert not m_div2.overflow

    # Reprogram cbcm_drive to DIV=5, DEAD=2 -> f_phi1 = 25 MHz / (2 * 5) = 2.5 MHz (~20 edges / 200 CLK)
    aux.configure_cbcm(div=5, dead=2, enable=True)
    assert aux.cbcm_config() == CbcmConfig(enabled=True, div=5, dead=2)
    m_div5 = aux.measure_frequency(channel=0, gate_cycles=200)
    assert 19 <= m_div5.count <= 21
    assert 2_375_000.0 <= m_div5.frequency_hz <= 2_625_000.0

    # Unused oscillator channels (1..7) are tied low in A.0 and count 0 edges
    m_ch3 = aux.measure_frequency(channel=3, gate_cycles=120)
    assert m_ch3.count == 0

    # Disabling cbcm_drive stops phi1 immediately
    aux.disable_cbcm()
    assert not aux.cbcm_config().enabled
    assert aux.measure_frequency(channel=0, gate_cycles=120).count == 0

    # Board reset restores default registers (DIV=2, DEAD=1, GATE=0)
    aux_rtl_board.reset()
    assert aux.cbcm_config() == CbcmConfig(enabled=False, div=2, dead=1)
    assert aux.read_freq_gate() == 0
    assert aux_rtl_link.hardware.errors == [] and aux_rtl_link.die.errors == []


def test_cli_named_aux_registers_against_rtl(aux_spine_sim, monkeypatch):
    spine = RtlAuxSpine(aux_spine_sim)
    die = wsboard.DieInterfaceModel(
        blocks={"AUX": spine, "SEL": spine.sel_block()}
    )
    monkeypatch.setattr(
        wsboard.cli,
        "FirmwareSimTransport",
        lambda: wsboard.FirmwareSimTransport(die),
    )
    out = io.StringIO()
    with redirect_stdout(out):
        code = wsboard.cli.main(
            [
                "-c",
                "power up",
                "-c",
                "reg-read AUX DIE_ID",
                "-c",
                "reg-write AUX CBCM_DIV0 0x04",
                "-c",
                "reg-read AUX CBCM_DIV0",
            ]
        )
    assert code == 0
    assert out.getvalue() == (
        "$ power up\npower up done\n"
        "$ reg-read AUX DIE_ID\nAUX[DIE_ID] = 0xA0\n"
        "$ reg-write AUX CBCM_DIV0 0x04\nAUX[CBCM_DIV0] = 0x04\n"
        "$ reg-read AUX CBCM_DIV0\nAUX[CBCM_DIV0] = 0x04\n"
    )
