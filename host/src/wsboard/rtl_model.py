"""The on-die RTL blocks (``src/sel_reg.sv`` and the Release A.0 ``chip_core.sv`` spine), simulated by Icarus Verilog.

:class:`RtlSelectRegister` and :class:`RtlAuxSpine` implement the interface of
:class:`~wsboard.die_model.SerialBusBlock`, so they drop into
:class:`~wsboard.die_model.DieInterfaceModel` in place of the stand-ins. Each frame is bit-banged
onto the RTL's pins by ``firmware/test/sel_reg_sim_tb.v`` or ``firmware/test/aux_spine_sim_tb.v``
at the die clock, the SCLK and the select-line timing the controller firmware used.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

from .die_model import SerialBusBlock
from .protocol import decode_frame, encode_frame

REPO_ROOT = Path(__file__).resolve().parents[3]
SEL_REG_SOURCE = REPO_ROOT / "src" / "sel_reg.sv"
SIM_TESTBENCH = REPO_ROOT / "firmware" / "test" / "sel_reg_sim_tb.v"
DEFAULT_SIM = REPO_ROOT / "firmware" / "build" / "rtl" / "sel_reg_sim.vvp"

AUX_SPINE_SOURCES: tuple[Path, ...] = (
    REPO_ROOT / "src" / "sel_reg.sv",
    REPO_ROOT / "src" / "spi_reg_bridge.sv",
    REPO_ROOT / "src" / "freq_counter.sv",
    REPO_ROOT / "src" / "cbcm_drive.sv",
    REPO_ROOT / "src" / "efuse_spi_bridge.sv",
    REPO_ROOT / "src" / "rf_sel_reg.sv",
    REPO_ROOT / "src" / "current_adc_ctrl.sv",
    REPO_ROOT / "src" / "current_adc_aux_regs.sv",
    REPO_ROOT / "src" / "trng_nist_ctrl.sv",
    REPO_ROOT / "formal" / "rtl_a1" / "a1_macro_models.sv",
    REPO_ROOT / "src" / "chip_core.sv",
)
AUX_SIM_TESTBENCH = REPO_ROOT / "firmware" / "test" / "aux_spine_sim_tb.v"
DEFAULT_AUX_SIM = REPO_ROOT / "firmware" / "build" / "rtl" / "aux_spine_sim.vvp"

NS_PER_US = 1000


def iverilog_available() -> bool:
    return shutil.which("iverilog") is not None and shutil.which("vvp") is not None


def compile_sel_reg_sim(
    output: Path = DEFAULT_SIM,
    source: Path = SEL_REG_SOURCE,
    testbench: Path = SIM_TESTBENCH,
) -> Path:
    """Compile the testbench and the select register into a simulator image."""
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["iverilog", "-g2012", "-o", str(output), str(testbench), str(source)],
        check=True,
        capture_output=True,
        text=True,
    )
    return output


def compile_aux_sim(
    output: Path = DEFAULT_AUX_SIM,
    sources: Sequence[Path] = AUX_SPINE_SOURCES,
    testbench: Path = AUX_SIM_TESTBENCH,
) -> Path:
    """Compile ``aux_spine_sim_tb.v`` and the Release A.0 ``chip_core.sv`` digital spine."""
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "iverilog",
            "-g2012",
            "-DSLOT_1X1",
            "-o",
            str(output),
            str(testbench),
            *(str(src) for src in sources),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return output


class RtlSelectRegister(SerialBusBlock):
    """``src/sel_reg.sv`` in a simulator process, answering one frame per request.

    ``clock_hz`` is the die clock the RTL runs at until :meth:`set_clock` changes it.
    """

    _sim_label = "select register"
    _frame_verb = "F"

    def __init__(self, sim: Path = DEFAULT_SIM, *, clock_hz: int = 25_000_000) -> None:
        super().__init__()
        if not sim.is_file():
            raise RuntimeError(f"{self._sim_label} simulator image not found at {sim}")
        self._clock_hz = clock_hz
        self._process = subprocess.Popen(
            ["vvp", str(sim)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="ascii",
        )
        self.reset()

    def _request(self, line: str) -> str:
        if self._process is None or self._process.poll() is not None:
            raise RuntimeError(f"the {self._sim_label} simulator has ended")
        self._process.stdin.write(line + "\n")
        self._process.stdin.flush()
        reply = self._process.stdout.readline()
        if not reply:
            raise RuntimeError(f"the {self._sim_label} simulator closed its output")
        return reply.rstrip("\n")

    def set_clock(self, hz: int) -> None:
        self._clock_hz = hz

    def reset(self) -> None:
        super().reset()
        reply = self._request("R")
        if reply != "OK":
            raise RuntimeError(f"{self._sim_label} simulator: {reply!r}")

    def _shift_verb(
        self, verb: str, mosi: bytes, *, sclk_hz: int, cs_us: int
    ) -> bytes:
        reply = self._request(
            f"{verb} {self._clock_hz} {sclk_hz} {cs_us * NS_PER_US} {mosi.hex()}"
        )
        if not reply.startswith("OK "):
            raise RuntimeError(f"{self._sim_label} simulator: {reply!r}")
        return bytes.fromhex(reply[3:])

    def transfer(self, mosi: bytes, *, sclk_hz: int, cs_us: int) -> bytes:
        miso = self._shift_verb(self._frame_verb, mosi, sclk_hz=sclk_hz, cs_us=cs_us)
        self.frames.append((bytes(mosi), miso))
        return miso

    def _timing(self) -> tuple[int, int]:
        """SCLK at an eighth of the clock and a select-line wait of four clocks: the fastest
        frame the RTL's header allows."""
        return self._clock_hz // 8, max(
            (4 * NS_PER_US * 1000 + self._clock_hz - 1) // self._clock_hz, 1
        )

    def read(self, address: int) -> int:
        sclk_hz, cs_us = self._timing()
        return decode_frame(
            self.transfer(
                encode_frame(address, write=False), sclk_hz=sclk_hz, cs_us=cs_us
            )
        )

    def write(self, address: int, data: int) -> None:
        sclk_hz, cs_us = self._timing()
        self.transfer(encode_frame(address, data), sclk_hz=sclk_hz, cs_us=cs_us)

    def close(self) -> None:
        process, self._process = self._process, None
        if process is None or process.poll() is not None:
            return
        try:
            process.stdin.write("Q\n")
            process.stdin.flush()
            process.stdin.close()
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
            process.wait()


class _RtlAuxSelProxy(SerialBusBlock):
    """Routes ``CS_N_SEL`` frames into the same ``chip_core`` simulator process as :class:`RtlAuxSpine`."""

    def __init__(self, spine: RtlAuxSpine) -> None:
        super().__init__()
        self._spine = spine

    def set_clock(self, hz: int) -> None:
        self._spine.set_clock(hz)

    def reset(self) -> None:
        super().reset()
        # Reset is pulsed once on the shared spine by RtlAuxSpine.reset()

    def transfer(self, mosi: bytes, *, sclk_hz: int, cs_us: int) -> bytes:
        miso = self._spine._shift_verb("S", mosi, sclk_hz=sclk_hz, cs_us=cs_us)
        self.frames.append((bytes(mosi), miso))
        return miso


class RtlAuxSpine(RtlSelectRegister):
    """Release A.0 ``src/chip_core.sv`` digital spine in Icarus Verilog behind ``CS_N_AUX``.

    Use :meth:`sel_block` to attach ``CS_N_SEL`` to the same simulated ``chip_core`` instance so
    commits on ``CS_N_SEL`` are live on ``OBS_SEL0`` / ``OBS_SEL1`` (``0x20..0x21``).
    """

    _sim_label = "aux spine"
    _frame_verb = "F"

    def __init__(
        self, sim: Path = DEFAULT_AUX_SIM, *, clock_hz: int = 25_000_000
    ) -> None:
        super().__init__(sim=sim, clock_hz=clock_hz)

    def run_clocks(self, cycles: int) -> None:
        """Advance the simulated ``CLK`` by ``cycles`` rising edges between SPI frames."""
        if cycles < 0:
            raise ValueError(f"cycles {cycles} must be >= 0")
        if cycles == 0:
            return
        reply = self._request(f"C {self._clock_hz} {cycles}")
        if reply != "OK":
            raise RuntimeError(f"{self._sim_label} simulator: {reply!r}")

    def sel_block(self) -> SerialBusBlock:
        """Return a :class:`SerialBusBlock` adapter driving ``CS_N_SEL`` on this same ``chip_core``."""
        return _RtlAuxSelProxy(self)
