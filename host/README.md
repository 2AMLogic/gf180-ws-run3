# wsboard: host library and command line for the test board

`wsboard` drives the test board's on-board low-noise `STM32G431RBT6` controller
([protocol](../docs/board/protocol.md)) from Python or the command line over one USB Type-A cable
(`J18`): power, clock, reset, dark/zero-clock `QUIET <ms>` integration windows, a raw frame to
any block through its select line, the readouts, the monitors and the program-path enables.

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
`ready`, `ro [GATE_MS]`, `monitors`, `supplies`, `temp`, `lid`, `led [on|off]`, `quiet MS`,
`hv arm|disarm [VPP|VPROG]`, `pump measure|short`, `xfer SEL HEX`,
`reg-write SEL NAME|ADDR VALUE`, `reg-read SEL NAME|ADDR`, `cold-check`, `qualify-fixture`,
`sweep-list`. `--port` names the controller's
USB serial port for a real board; `--scpi-supply HOST[:PORT]` and `--tsp-smu HOST[:PORT]`
connect `cold-check`, `qualify-fixture`, and `sweep-list` to a live Keysight `E36312A` and Keithley
`2602B`/`2636B` (or SCPI SourceMeter) over raw TCP socket `:5025`.

## Step-0 Cold-COB Safety Screen & `cal_cob.kicad_pcb` Qualification

Screen a newly delivered silicon COB on its isolated probe jig before applying `3.3 V`.
For the `66.0 × 57.0 mm` jumper coupon (`board/cal_cob.kicad_pcb`), rehearse the
cold screen and qualification scorecard with these commands.

```
wsboard cold-check --cal-cob --format markdown
wsboard qualify-fixture --smu-mode 2636b --format markdown
wsboard qualify-fixture --smu-mode 2602b --format json
```

For live qualification, first disconnect the coupon from J1, the SWD probe and all
instruments. With the coupon unpowered, use the SMU to apply 20 mV between J2
pin 1 (DVDD, positive) and pin 3 (GND), with 1 mA compliance. Leave the other
pins floating. Let the rail capacitors charge until the current settles, then
record the measured voltage divided by the current (about 6.06 µA for 3.3 kΩ).
Turn the output off and leave the coupon unmated for the first qualification prompt. Pass its measured
resistance to `qualify-fixture --r9-cold-ohms OHMS` along with the live board and
instrument addresses. The scorecard screens the cold value to ±6%. After
power-up, the INA228 reads the combined R9, MCU and other rail loads. The
power-up sequencer trips at 20 mA independently of the R9 result.

### `cal_cob` jumper test plan

Use `cold-check --cal-cob` for the standalone Phase 0 screen. A live `cold-check`
without the flag asks which assembly is present. Choose `SILICON` for the isolated
silicon probe jig.

A live run requires the serial controller (`--port`), supply (`--scpi-supply`) and SMU
(`--tsp-smu`). Omitting all three runs the model. Start with all jumper boxes empty.

**Cold screen.** The controller stays powered. The die supply and both SMUs are off between
probes. Remove the SWD programmer, external die-supply and guard leads. K1 and K2 are
disarmed and K3 is shorted. Connect only the indicated SMU, close the lid and confirm the
rail name. The SMU uses 20 mV with 1 mA compliance. Each resistance window applies at the
listed point. A reading outside it aborts before J7 is energized.

| Rail | HI probe point | LO | Expected resistance |
| --- | --- | --- | --- |
| VPROG | Unmated coupon R7 pad 1 (coupon J1 pin 52) | Coupon J2 pin 3 | 198–242 Ω around R7's 220 Ω |
| DVDD | Remove the R7 probe, mate the coupon at J1, probe coupon J2 pin 1 | Coupon J2 pin 3 | 0.5–4 kΩ |
| VDD | Motherboard R44 pad 2 | J7 pin 2 | Same common rail through populated R44 |
| VPP | Motherboard R45 pad 1 (die side, motherboard J1 pin 11) | J7 pin 2 | 8–10 kΩ (R6 in parallel with R45 through K1 NC) |
| VDDH I, II, III | Motherboard J11 pins 1, 3, 5 respectively | Opposite ground pins 2, 4, 6 | 9–11.2, 18–22.2, 44.8–55.2 kΩ respectively |
| PUMP_OUT | Motherboard R50 pad 1 (die side, motherboard J1 pin 20) | J7 pin 2 | 8–10 kΩ (R50 through K3 NC in parallel with the R8 branch) |

In the resting state K2 grounds the mated VPROG net and isolates J33. K3 grounds J34
on the far side of R50. The die-side component pads above allow a downstream short to
be observed. Use an insulated probe or clip that can stay in position with the lid closed.

**Power and program-source checks.** At `POWER`, remove both SMU probes. Connect supply
CH1 to motherboard J7 (pin 1 positive, pin 2 ground). Select JP4 pins 2–3, JP5 open.
Leave CH2 and CH3 disconnected. CH1 supplies 3.3 V upstream of Q1. The host
requires CH1 to report OFF and at most 20 mV in magnitude before each cold probe
move and the J7 hookup. With the rail LED dark, the sequencer compares the CH1
current increase when Q1 closes against the INA228 reading plus the calculated
currents through R39 (100 kΩ) and R42/R43 (20 kΩ total). The acceptance band is
±(0.5 mA + 2% of the expected increase). The measured increase must also exceed
that uncertainty, and VDIE_MON must read 3.2–3.4 V. The suite reads the coupon witness
(`0x57`) and slot ID (`0xC2`) before the program-source checks. **Controller power
and CH1 stay on during the following SMU cable and shunt moves.** Before each prompt
the suite reads back both SMUs' output states and zero-voltage setpoints.

For powered VPP, connect smua HI to J32 centre (pin 1), LO to its grounded shell.
K1 disarmed isolates the source. K1 armed gives about 154 µA at 16 V. For powered
VPROG use smub at J33 centre (pin 1), LO to its grounded shell. At 20 mV, the source
should be open with K2 disarmed and read about 219 Ω with K2 armed. Only after those
checks does the suite apply 5 V for the isolation and load checks (about 22.9 mA armed).

**Guarded standards.** Follow each prompt with the guarded sources off. For the fixed
F1/F2 setup, connect smua FORCE HI to F1 and SENSE HI to S1, smub FORCE HI to F2 and
SENSE HI to S2. Connect **both FORCE LO and both SENSE LO leads** to board ground.
On each 2602B adapter SENSE LO is J2 centre, separate from the FORCE LO/chassis bridge at J5.
Lead motherboard J28 centre to the driven inner shield of the F1 cable at J20 through
a triax breakout. For the 2636B witnesses use the S4 cable's driven inner shield.
At each move inspect and photograph the boxes, close the lid, then type the requested
token. The 2602B limits rely on visual confirmation of the guard lead.

| Step | Shunts | Type | What it checks |
| :--- | :--- | :--- | :--- |
| `S4` / `F4` leakage (`2636b` only) | none | `NONE` | needs `smua` HI on `S4` and `smub` HI on `F4`; move them back afterwards |
| `50 GΩ` and `1 GΩ` | none | `NONE` | `R1` chain on `F1` and `R5` on `F2` measured together at settled `±1 V`, with J28 at the same potential |
| Kelvin short | four **red** in `SHORT` | `SHORT` | `≤ 5 mΩ` four-wire; two-wire `≤ 1.86 Ω` (tracks and cables) |
| `1 kΩ` Kelvin | four **yellow** in `1K` | `1K` | `1000 ± 5 Ω` four-wire |
| Reference NMOS | four **green** in `NMOS` | `NMOS` | `Q1` off and on currents |

When a box is called for, fit exactly four matching shunts and leave every other box empty. The
board cannot sense the shunts, so this look and the photo are the only direct check. `J5` `100PF` (blue) is
for an LCR meter and is not part of `qualify-fixture`. Typing anything else stops the run with the sources off.

- **`wsboard.safety` (`ColdCobSafetySequencer`, `SafetyInstrumentHooks`, `ScpiTspBenchAdapter`)**
  supports separate-rail benches for `cold-check`. The jumper fixture uses the cold probe
  windows and common J7 supply above. At shutdown the sequencer parks the SMUs, disarms
  the relays, disables the controller's die outputs, then turns off CH1.
- **`wsboard.qualification` (`qualify_fixture`)** verifies the `R1` chain `= 50 GΩ` (`20 pA @ 1.0 V` and
  `1 pA @ 50 mV`), the `R2 + R3 + R4` (`22 Ω + 1.000 kΩ + 22 Ω`) 4-wire Kelvin bridge,
  `R5 = 1 GΩ`, the `< 20 fA` open-circuit guarded floor on `S4`, `K1`/`K2`/`K3` relays (`R6 =
  100 kΩ`, `R7 = 220 Ω`, `R8 = 100 kΩ`), `R9 = 3.3 kΩ` (unpowered DVDD signature), and
  the STM32 clock divider and `READY` handshake, plus `cal_cob` v2's `F4` `10.0 pF` witness, the
  jumper-selected Kelvin short, `1.000 kΩ` and `BSS138` NMOS standards, and 4-CS
  SPI + FIPS 180-4 `SHA-256` KAT.

## Hardware `LIST`-Sweep Engine & Per-Domain Oxide Protection (`wsboard sweep-list`)

`wsboard.sweeps` (`GuardedDutSweepRunner`, `KeithleyTspListSweepDriver`, `ScpiListSweepDriver`,
`SLOT_A_THIN_OXIDE_NATIVE_CODES`, `resolve_slot_voltage_domain`) executes 1D Kelvin and 2D
`(V_G × V_D)` MOSFET sweeps inside the SourceMeter's hardware trigger engine (`~21 ms/point`,
one O(1) bulk buffer read per curve):

```
# Simulate a 2D MOSFET sweep on Slot A thin-oxide native-VT NMOS code 368 (W=0.9 um, L=1.80 um)
wsboard sweep-list --simulate --sim-slot slot_a --mux-addr 368 --channel F1 --gate-channel F2 \
  --voltages 0.0,0.5,1.0,1.8,3.3 --gate-voltages 0.0,0.6,1.2,1.8,3.3 --voltage-domain 03v3

# p-channel array code 81: positive rails only, source and N-well at 3.3 V
wsboard sweep-list --simulate --sim-slot slot_a --mux-addr 81 --channel F1 --gate-channel F2 \
  --source-channel F3 --source-voltage 3.3 --body-channel F4 --body-voltage 3.3 \
  --voltages 3.3,3.2,0.0 --gate-voltages 3.3,1.8,0.0
```

On the jumper coupon (`SLOT_ID=0xC2`), `sweep-list` prompts for the physical standard
and checks the lid after confirmation. Use `--cal-cob` on a cold live bench to select the
same cold screen and J7 startup as `qualify-fixture`. A powered coupon is identified by
readback. For a cold silicon COB, choose `SILICON` and route each named rail through an
isolated probe jig before mating it and connecting J7. After power-up, the `DUT` prompt
lists the measurement leads to reconnect before calibration or acquisition. For a Slot A
array NMOS, channel A drives drain F1, channel B drives gate F2, and F3 returns to
channel A LO and board ground. Remote drain sensing uses S1 and S3.

For silicon `--deembed`, capture OPEN with the DUT cabling. At `SHORT`, move A HI to
F1 and A LO to F2 and ground, and disconnect B. Remote sense uses S1 and S2 for this
step. Each nonzero probe point must show a conducting force loop of at most 1 kΩ.
This continuity limit allows margin over the model's 44 Ω switch path. Confirm
`DUT` again to restore the measurement wiring before acquisition.

Both SMUs must report zero-voltage setpoints and output off before hand setups and
automatic mux transitions. Use `--simulate --sim-slot cal_cob` to rehearse the coupon sweep.

| Sweep address | Coupon setup |
| --- | --- |
| 1, 511, 454 | Four shunts in 1K, SHORT, or 100PF respectively. Channel A drives F1 with FORCE LO on F2 and board ground. For remote sense it reads S1 against S2. |
| 2, 3, 452, 510 | Empty boxes. Single-ended local-sense DC measurement on F1 (50 GΩ), F2 (1 GΩ), F4 (10 pF insulation), or S4 (open) respectively. |
| 256 | Four green NMOS shunts. Channel A drives the drain at F1, channel B steps the gate at F2. Both LO returns go to board ground. |

With `--deembed`, the empty-box baseline is taken in local sense because the jumper
sense terminals are open. For the permanent standards the SMU first moves to the S4
open witness. The next setup is the SHORT box with a defined F1–F2 return, followed
by the requested standard. The simulated CLI performs the same changes. Direct
`GuardedDutSweepRunner` callers provide these physical setups themselves.

- **Break-before-make & quiet-substrate interlocks:** Parks all SMUs at `0 V` / `OUTPUT_OFF`
  before changing `CS_N_SEL` `ADDR[9:0]`, verifies `SPI_MISO` readback, waits up to 100 ms
  for `READY=1` before enabling a source, clears
  `RO_EN=0`, and freezes `CLK` at `0 Hz` (`quiet_digital=True` default) during every analog sweep.
- **Per-domain oxide & ESD clamp protection (`"03v3"` vs. `"06v0"`):** Enforces `|V| ≤ 3.60 V` on
  `"03v3"` (`|V| ≤ 5.50 V` on `"06v0"`) and `V ≤ DVDD + 0.30 V` on `"03v3"`
  channels so `gf180mcu_fd_io__asig_5p0` upper `D3` clamps and `sw_tg.Xp` body diodes never
  forward-bias into the source-only `LT3045` LDO (`U3`).
- **Slot A measurement envelope (`0–3.3 V`):** on Slot A (and on a die whose `SLOT_ID` is not
  recognised), every mux code (FETs, capacitors, and the `510` / `511` calibration codes alike)
  refuses any terminal below `0 V` or above `3.3 V` before an output is enabled, per
  [`silicon-vs-model-analysis.md` §2](../docs/silicon-vs-model-analysis.md). The `511` Short is
  therefore probed with positive voltages only on Slot A (no current reversal, so thermal EMF
  is not cancelled); other dies keep `±` reversal.
- **Source and body:** `sweep_2d(..., source_v=, body_v=)` drives `DutDescriptor.source_channel`
  and `body_channel` (`--source-channel` / `--source-voltage`, `--body-channel` /
  `--body-voltage`). p-channel and isolated codes require the body. A 1D sweep cannot drive it.
- **Symmetry qualification:** `GuardedDutSweepRunner.symmetry_sweep(dut, u95_a=...)` runs the
  plan's signed-`V_DS` sweep on a Slot A FET code and returns the pass / fail terms.
- **Live SMU limits:** the `tsp` / `scpi` adapter has two SMUs, used by gate and drain in a 2D
  sweep. It refuses a driven source or body, including the symmetry sweep. A `0 V` terminal or
  return that is cabled to a force SMU's LO lead must be declared with
  `ScpiTspBenchAdapter(..., lo_wired_returns={force: return})`; an undeclared
  `return_channel` on the force channel's own SMU is an error. `qualify-fixture` needs no declaration: it
  puts `F2` on `smub`, as do the confirmed coupon and Slot A NMOS LIST setups.
  Direct library users set `guarded_smu_channels` and `lo_wired_returns` to match their cabling.
- **Slot A `Release A.5` thin-oxide native-VT NMOS guard (`codes 368–373, 387–393`):** On Slot A
  (`SLOT_ID = 0xA0`, `JP3 = 3.3 V`, `JP4` pins 1–2 to select the onboard regulator,
  and `JP5` open for `DVDD = VDD = 3.3 V`, with all `cryo_char_block` sweeps
  bounded to `0–3.3 V`), `SLOT_A_THIN_OXIDE_NATIVE_CODES` (`368–373` and `387–393`, `Dualgate`
  removed) are automatically overridden to `"03v3"` (`|V| ≤ 3.60 V`, `V ≤ DVDD + 0.30 V`) even if
  a caller requests `--voltage-domain 06v0` for the surrounding `array_nnative` bank (`361–400`),
  while Slot B (`0xB0`) codes `368–373` and `387–393` remain unaffected.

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
