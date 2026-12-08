# wsboard: host library and command line for the test board

`wsboard` drives the test board's controller ([protocol](../docs/board/protocol.md)) from
Python or the command line over one USB cable: power, clock, reset, a raw frame to any block
through its select line, the readouts, the monitors and the program-path enables.

## Install

```
python3 -m pip install -e "host[serial,dev]"
```

`serial` adds `pyserial`, which a real board needs; `dev` adds `pytest`.

## Command line, with no hardware

Without `--port`, every command runs against the firmware model: the controller firmware's
protocol core, compiled for the host (`make -C firmware native`), wired to a model of the
die's serial interface. Build that first:

```
make -C firmware native
wsboard identify
wsboard -c "power up" -c "supplies" -c "reg-write SEL SEL0 0x5A" -c "reg-read SEL SEL0"
wsboard -c "power up" -c "xfer AF 8001"
```

Commands: `identify`, `status`, `safe`, `power up|down`, `reset`, `clock on|off|freq KHZ`,
`ready`, `ro [GATE_MS]`, `monitors`, `supplies`, `temp`, `hv arm|disarm [VPP|VPROG]`,
`pump measure|short`, `xfer SEL HEX`, `reg-write SEL NAME|ADDR VALUE`,
`reg-read SEL NAME|ADDR`, `cold-check`, `qualify-fixture`. `--port` names the controller's
USB serial port for a real board; `--scpi-supply HOST[:PORT]` and `--tsp-smu HOST[:PORT]`
connect `cold-check` / `qualify-fixture` to a live Keysight `E36312A` and Keithley
`2602B`/`2636B` over raw TCP socket `:5025`.

## Step-0 Cold-COB Safety Screen & `cal_cob.kicad_pcb` Qualification

Before applying `3.3 V` to a newly delivered wafer.space COB, or on Day-1 bench bring-up with
the `14.0 × 16.0 mm` Surrogate Calibration COB (`board/cal_cob.kicad_pcb`), run:

```
wsboard cold-check --format markdown
wsboard qualify-fixture --smu-mode 2636b --format markdown
wsboard qualify-fixture --smu-mode 2602b --format json
```

- **`wsboard.safety` (`ColdCobSafetySequencer`, `SafetyInstrumentHooks`, `ScpiTspBenchAdapter`)**
  probes `DVDD`, `VDD`, `VPP`, `VDDH_I`–`VDDH_III`, `VPROG`, and `PUMP_OUT` at `≤ 20 mV` with
  `≤ 1.0 mA` hard compliance (`R_shunt ≥ 500 Ω`, `|I| < 0.9 mA`) before ramping `DVDD` and
  `VDD` to `3.3 V`, and enforces strict `HV SMUs → F1–F4 SMUs → controller GPIOs → VDD/DVDD`
  power-down ordering so `gf180mcu_fd_io` upper `diode_pd2nw_06v0` clamps never back-power
  `DVDD`.
- **`wsboard.qualification` (`qualify_fixture`)** verifies `R1 = 100 GΩ` (`10.0 pA @ 1.0 V` and
  `100 fA @ 10 mV`), the `R2 + R3 + R4` (`22 Ω + 1.000 kΩ + 22 Ω`) 4-wire Kelvin bridge,
  `R5 = 1 GΩ`, the `< 20 fA` open-circuit guarded floor on `S4`, `K1`/`K2`/`K3` relays (`R6 =
  100 kΩ`, `R7 = 220 Ω`, `R8 = 100 kΩ`), `R9 = 3.3 kΩ` (`1.000 mA` `INA228` signature), and
  `R10`/`R11`/`R12` digital loopbacks (`CLK→RO_OUT`, `SPI_MOSI→SPI_MISO`, `CS_N_AF→READY`).

## Library

```python
from wsboard import Board, FirmwareSimTransport

with FirmwareSimTransport() as link, Board(link) as board:
    board.power_up()
    board.select_register.commit(addr=0x2A5, meas_en=True)
    assert board.select_register.selection().addr == 0x2A5
    board.antifuse.write_register(0x02, 0x11)
    print(board.read_register("AF", 0x02))
    board.power_down()
```

`Board` takes any `Transport`: `SerialTransport(port)` for a board, or
`FirmwareSimTransport` for the model. Each block is one class with the register names of its
own specification as far as that specification is pinned in this repository, plus
`read_register`, `write_register` and raw `transfer`:

- `SelectRegisterBlock` (`CS_N_SEL`, `src/sel_reg.sv`): `SEL0`, `SEL1`, `SEL1_RO_READ`,
  `SEL1_RO_EN`, `SEL1_MEAS_EN`, `encode()`, `commit()`, `clear()`, `selection()`,
  `set_ro_read()`.
- `AuxBlock` (`CS_N_AUX`, Release `A.0` digital spine in `src/chip_core.sv`):
  `FREQ_CTRL..FREQ_COUNT3` (`0x00..0x0A`), `CBCM_CTRL..CBCM_DEAD` (`0x10..0x13`),
  `OBS_SEL0..DIE_ID` (`0x20..0x23`), plus `die_signature()`, `verify_signature()`,
  `observe_selection()`, `observe_status()`, `configure_cbcm()`, `cbcm_config()`,
  and `measure_frequency()`.

`InstrumentHooks` is the seam for bench instruments: subclass it and pass `hooks=` to
`Board` to step an SMU or a bench supply before and after `power_up`, `power_down`, `safe`
and each `hv_arm` / `hv_disarm`.

## The die model

`FirmwareSimTransport(die=...)` takes any `DieInterface`. The default, `DieInterfaceModel`,
is a documented stand-in: a byte-addressed register file behind each select, with the select
register's commit-on-SEL1 behaviour. It also checks what the die would require of the
controller (one select low at a time, the die powered and clocked, SCLK at most CLK/8) and
records violations in `die.errors`.

`RtlSelectRegister` replaces the stand-in for a block whose RTL is in this repository: it
runs `src/sel_reg.sv` in Icarus Verilog (`firmware/test/sel_reg_sim_tb.v`) and hands every
frame to the real logic at the clock and timing the firmware used:

```python
from wsboard import Board, DieInterfaceModel, FirmwareSimTransport, RtlSelectRegister, compile_sel_reg_sim

compile_sel_reg_sim()
die = DieInterfaceModel(blocks={"SEL": RtlSelectRegister()})
with FirmwareSimTransport(die) as link, Board(link) as board:
    board.power_up()
    board.select_register.commit(addr=0x1A5, meas_en=True)
    assert board.select_register.selection().addr == 0x1A5
```

To switch another block to its RTL once it lands, give it the same `SerialBusBlock`
interface (`reset`, `set_clock`, `transfer(mosi, sclk_hz=, cs_us=)`, `close`) and pass it in
`blocks=`; nothing else changes.

## Tests

```
make -C firmware native
python3 -m pytest host
```

`host/tests/test_sel_reg_rtl.py` needs Icarus Verilog (`iverilog`, `vvp`) and is skipped
without it.
