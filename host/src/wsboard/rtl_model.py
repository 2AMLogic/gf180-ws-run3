"""The select register as ``src/sel_reg.sv``, simulated by Icarus Verilog.

:class:`RtlSelectRegister` has the interface of :class:`~wsboard.die_model.SerialBusBlock`, so it
drops into :class:`~wsboard.die_model.DieInterfaceModel` in place of the stand-in. Each frame is
bit-banged onto the RTL's pins by ``firmware/test/sel_reg_sim_tb.v`` at the die clock, the SCLK
and the select-line timing the controller firmware used, so the read-back carries the RTL's
timing rules: a frame that is too fast, or one whose select line did not stay high long enough
before it, reads back wrong.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .die_model import SerialBusBlock
from .protocol import decode_frame, encode_frame

REPO_ROOT = Path(__file__).resolve().parents[3]
SEL_REG_SOURCE = REPO_ROOT / "src" / "sel_reg.sv"
SIM_TESTBENCH = REPO_ROOT / "firmware" / "test" / "sel_reg_sim_tb.v"
DEFAULT_SIM = REPO_ROOT / "firmware" / "build" / "rtl" / "sel_reg_sim.vvp"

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


class RtlSelectRegister(SerialBusBlock):
    """``src/sel_reg.sv`` in a simulator process, answering one frame per request.

    ``clock_hz`` is the die clock the RTL runs at until :meth:`set_clock` changes it.
    """

    def __init__(self, sim: Path = DEFAULT_SIM, *, clock_hz: int = 25_000_000) -> None:
        super().__init__()
        if not sim.is_file():
            raise RuntimeError(f"select register simulator image not found at {sim}")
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
            raise RuntimeError("the select register simulator has ended")
        self._process.stdin.write(line + "\n")
        self._process.stdin.flush()
        reply = self._process.stdout.readline()
        if not reply:
            raise RuntimeError("the select register simulator closed its output")
        return reply.rstrip("\n")

    def set_clock(self, hz: int) -> None:
        self._clock_hz = hz

    def reset(self) -> None:
        super().reset()
        reply = self._request("R")
        if reply != "OK":
            raise RuntimeError(f"select register simulator: {reply!r}")

    def transfer(self, mosi: bytes, *, sclk_hz: int, cs_us: int) -> bytes:
        reply = self._request(
            f"F {self._clock_hz} {sclk_hz} {cs_us * NS_PER_US} {mosi.hex()}"
        )
        if not reply.startswith("OK "):
            raise RuntimeError(f"select register simulator: {reply!r}")
        miso = bytes.fromhex(reply[3:])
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
