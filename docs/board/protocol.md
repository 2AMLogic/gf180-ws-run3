# Test board controller protocol

Protocol version 1, as `firmware/` implements it and `host/` speaks it. The
controller is the on-board low-noise `STM32G431RBT6` (`U1`, `LQFP-64`) on the
test board ([requirements](requirements.md), [board](../../board/README.md));
it is the only master of the die's serial bus, and a host reaches every block
through it over one USB Type-A cable (`J18`, mating the `TOJOIN MS4345-C` `79PS` USB-A feedthrough).

## Link

- USB CDC serial, the controller's `Serial` port. The baud rate a host sets is
  not used; USB carries the bytes at its own speed. One host at a time.
- The controller reads commands only while USB is configured and the host has
  the port open (DTR asserted). When that stops, the cable is pulled or the
  host closes the port, the controller goes to the [safe state](#safe-state)
  at once, and a line it had only partly received is discarded.

## Framing

- A request is one line of ASCII text, at most 128 characters, ended by LF, CR
  or CRLF. Tokens are separated by spaces or tabs. Verbs and keywords are
  case-insensitive, and so are the hex digits of a frame.
- Every request line gets exactly one reply line, in order: `OK <payload>` or
  `ERR <code> <NAME>`, ended by CRLF. A reply carries no other terminator.
- A line longer than 128 characters is not executed; it gets `ERR 7 TOO LONG`
  once, at its end. Input that is not a request line, such as a port's boot
  message, answers `ERR 1 UNKNOWN COMMAND` at its next line end.
- The controller finishes a command before it reads the next; nothing arrives
  unsolicited.

## Versioning

`*IDN?` ends with the protocol version, `1`. A later version that only adds
commands, or adds `key=value` fields to a reply, keeps the number: hosts take
the fields they know by name and ignore the rest. A version that changes or
removes a command, an argument or a field bumps the number, and the host
library refuses a board whose number differs from its own.

## Safe state

The state the board is in whenever no host is driving it:

- all five selects high, `SPI_SCLK` and `SPI_MOSI` low, the die clock stopped;
- `VPP_EN`, `VPROG_EN` and `PUMP_SW` low: each program source open, and `VPP`
  and `PUMP_OUT` shorted to ground by their relays, the unpowered state;
- `LED_EN`, `STATUS_LED`, `LID_LED`, `CLK_LED`, `SPI_LED` and `FAULT_LED` low:
  all 11 webcam bring-up indicator LEDs inside the Faraday enclosure — including
  the 3 rail LEDs (`5V`, `3V3`, `VDIE`) and the 3 high-side P-FET-gated relay
  coil LEDs (`PUMP`, `VPP`, `VPRG` via `Q9`/`Q11`) — completely dark (`0.0 µA`)
  so no stray photons reach the bare COB die during `< 20 fA` sweeps;
- with the die powered, the select register written to its all-zero code
  (`SEL0` then `SEL1`, both `0x00`, all branches open) and read back to confirm
  it.

The controller enters it at start-up, when the USB link drops, on `SAFE`, and
as the first step of `PWR DOWN`, which then also removes the die supply. A
link drop leaves the die powered and restores the clock to its previous state,
on or off, after the select register is cleared. `STATUS?` reports the outcome
of the last clearing in `sel_zero`.

## Commands

"Needs" names what must hold first; otherwise the reply is `ERR 5 NOT READY`.
`SEL` is one of `AF`, `EF`, `AUX`, `SEL`, `RF`, the select lines `CS_N_AF`,
`CS_N_EF`, `CS_N_AUX`, `CS_N_SEL`, `CS_N_RF`. `HEX` is 1 to 16 bytes as hex digits.

| Command | Reply | Needs |
|---|---|---|
| `*IDN?` | `OK IDN <vendor>,<model>,<serial>,<firmware>,<protocol>` | |
| `STATUS?` | `OK STATUS pwr=<on\|off> clk=<on\|off> clk_khz=<n> cs=<HHHHH> hv_vpp=<armed\|disarmed> hv_vprog=<armed\|disarmed> pump=<measuring\|shorted> sel_zero=<0\|1> lid=<closed\|open> leds=<on\|off>` | |
| `SAFE` | `OK SAFE` | |
| `PWR UP` | `OK PWR UP` | power-good within 1 s, then the select register reads zero |
| `PWR DOWN` | `OK PWR DOWN` | |
| `PWR?` | `OK PWR ON` or `OK PWR OFF` | |
| `RST` | `OK RST` | die powered; the select register reads zero after the pulse |
| `CLK ON` | `OK CLK ON` | die powered |
| `CLK OFF` | `OK CLK OFF` | |
| `CLK FREQ <khz>` | `OK CLK <khz>` | `khz` 100 to 25000 |
| `CLK?` | `OK CLK ON|OFF <khz>` | |
| `XFER <SEL> <HEX>` | `OK XFER <HEX>` | die powered and clocked |
| `RO? [GATE <ms>]` | `OK RO count=<n> gate_ms=<ms> freq_hz=<hz>` | die powered; `ms` 1 to 60000, 1000 by default |
| `READY?` | `OK READY 0` or `OK READY 1` | die powered |
| `MON?` | `OK MON VDIE_MON=<mV> VPP_MON=<mV> VPROG_MON=<mV> PUMP_MON=<mV>` | |
| `SUPPLIES?` | `OK SUPPLIES VDIE_MON=<mV> i_nA=<nA>` | the current monitor answers |
| `TEMP?` | `OK TEMP <m°C>` | the temperature sensor answers |
| `HV ARM <VPP\|VPROG>` | `OK HV VPP ARMED` or `OK HV VPROG ARMED` | die powered and lid closed |
| `HV DISARM [VPP\|VPROG]` | `OK HV DISARMED`, or `OK HV VPP DISARMED` or `OK HV VPROG DISARMED` | |
| `HV?` | `OK HV VPP <ARMED\|DISARMED> VPROG <ARMED\|DISARMED>` | |
| `PUMP MEASURE` | `OK PUMP MEASURING` | |
| `PUMP SHORT` | `OK PUMP SHORTED` | |
| `PUMP?` | `OK PUMP MEASURING` or `OK PUMP SHORTED` | |
| `LID?` | `OK LID CLOSED` or `OK LID OPEN` | |
| `LED ON` | `OK LED ON` | |
| `LED OFF` | `OK LED OFF` | |
| `LED?` | `OK LED ON` or `OK LED OFF` | |
| `QUIET <ms>` | `OK QUIET <ms>` | `VPP` and `VPROG` both disarmed; `ms` 1 to 60000 |

What the commands do:

- **`PWR UP`** enables the die supply, waits up to 1 s for the regulator's
  power-good, starts the clock, holds `RST_N` low for 1 ms with the clock
  running, releases it, waits four clock cycles, then clears the select
  register. Without power-good it disables the supply again and answers
  `ERR 8 TIMEOUT`; if the select register does not read back zero it powers the
  die down and answers `ERR 5 NOT READY`.
- **`RST`** pulses `RST_N` low for 1 ms and clears the select register. It runs
  the clock for the pulse when the clock was off, and stops it again after.
- **`CLK FREQ`** sets the clock the controller generates on `CLK`. The
  controller rounds it to the nearest frequency it can make, 150 MHz divided by
  an integer, and reports that value in kHz, here and in `CLK?` and `STATUS?`.
  Setting it while the clock runs restarts the clock at the new frequency.
- **`XFER`** leaves all selects high for 16 µs before asserting one select.
  It waits at least four CLK cycles and 16 µs before shifting the frame on
  the serial bus (SPI mode 0, MSB first), then waits at least four CLK cycles
  before and after releasing the select. `SPI_SCLK` is the slower of 1 MHz
  and CLK/8. The master
  leaves a 16 µs gap between bytes with CS held low so the calibration
  mezzanine can load its read reply. A write frame
  to `SEL` (command byte `0x80` or `0x81`) clears `sel_zero`, since it may have
  moved the select register.
- **`RO?`** counts rising edges on `RO_OUT` for the gate time, with the
  controller's hardware counter, and returns the count, the gate and the
  frequency `count / gate`. During the gate the controller samples the switched
  die supply at millisecond intervals. Rail loss ends the gate, disarms the
  program paths, clamps the pins and returns `ERR 5 NOT READY`. A link drop
  ends the gate and puts the controller in its USB-disconnect safe state.
- **`MON?`** returns each monitor's board-net voltage in millivolts: the
  controller's ADC reading times the ratio of its divider, with the dividers
  of the board ([board](../../board/README.md), "Program paths" and "Die
  supply"). `VPP_MON` reads the source side of the 10 kΩ series resistor, not
  the pad.
- **`SUPPLIES?`** returns the die supply voltage, as `MON?` does, and the die
  supply current in nanoamps from the board's high-side shunt monitor (INA228,
  configured to `ADCRANGE = 1` (±40.96 mV) in `CONFIG` register `0x00` and read
  from `VSHUNT` register `0x04`, 78.125 nV per bit over the 0.082 Ω shunt, so
  0.95 µA per bit).
- **`TEMP?`** returns the temperature sensor next to the COB connector in
  millidegrees Celsius, in steps of 0.5 °C.
- **`HV ARM`** energises the source-enable relay of one program path, `VPP` or
  `VPROG`, connecting its bench source. `HV DISARM` releases one path, or both
  without an argument.
- **`PUMP MEASURE`** releases the relay that shorts `PUMP_OUT` to ground and
  connects its monitor divider; `PUMP SHORT` puts it back. Nothing on the board
  ever drives `PUMP_OUT`.
- **`LID?`** reads the active-low Faraday enclosure lid interlock header (`J2`,
  `LID_CLOSED_N` on `STM32G431RBT6` `PB12` / pin `34`, with `10 kΩ` pull-up
  `R71` to `3V3`, `100 Ω` series `R70` from `LID_SW_H`, and `PESD5V0S1BA`
  `D22`). It answers `OK LID CLOSED` when `J2` is shorted to `GND` or
  `OK LID OPEN` when open. `HV ARM` answers
  `ERR 5 NOT READY` while the sense contact is open. A main-loop poll that
  observes the contact open clears both controller enables. The separate
  `J19` dry contact removes `HV_COIL_5V` relay coil power even if the controller
  is busy or halted. `HV?` and `STATUS?` report commanded enables. See the
  [enclosure wiring](../../board/README.md#enclosure-lid-interlock-wiring)
  for the independent instrument circuit and bench checks.
- **`LED ON`** and **`LED OFF`** control the entire 11-LED webcam + agent
  bring-up status bar (`STATUS_LED` `D23` `PWR` on `PC6` / pin `38`, `LID_LED`
  `D24` `LID` on `PC10` / pin `52`, `CLK_LED` `D25` `CLK` on `PC11` / pin `53`,
  `50 ms`-stretched `SPI_LED` `D26` `SPI` on `PC12` / pin `54`, `FAULT_LED`
  `D27` `FLT` on `PD2` / pin `55`, and `LED_EN` on `PC7` / pin `39` driving
  low-side N-FETs `Q6`–`Q8` for `D28` `5V`, `D29` `3V3`, `D30` `VDIE` plus
  high-side P-FET dark switches `Q9`/`Q10` on `HV_COIL_5V` for `D31` `VPP` &
  `D33` `VPRG` and `Q11`/`Q12` on `5V_RAIL` for `D35` `PUMP`). `LED ON` enables
  live hardware/firmware visual telemetry for open-lid bench and webcam
  bring-up; **`LED OFF` immediately extinguishes all 11 LEDs to `0.0 µA` (`0`
  photons) — even while `VPP`, `VPROG`, `PUMP MEASURE`, `CLK`, or `SPI` are
  active during testing**. A latched fault persists through `PWR UP` and `RST`.
  `SAFE`, `PWR DOWN` and a USB link drop always force
  `LED OFF` and clear any latched `FAULT_LED`, and nothing turns the LEDs back
  on except `LED ON`, so a power-up after any of them starts dark. `STATUS?`
  reports the state as `leds=on|off`, and the lid as `lid=closed|open`. Earlier
  protocol-v1 controllers omit these two fields. The host exposes each missing
  field as `None` and checks lid capability before requesting an HV arm. Guarded
  qualification, open and short calibration, and list sweeps command and confirm
  `LED OFF` (and also verify both HV paths are disarmed during non-OTP analog
  sweeps). The calibration board's single SPI activity LED `D1` stays dark while
  `MEAS_EN` is set. Qualification selects open address 510 with `MEAS_EN=1` for
  the unswitched S4 and F4 witnesses.
- **`QUIET <ms>`** temporarily extinguishes all 11 indicator LEDs (`LED_EN = 0`
  and `STATUS_LED = LID_LED = CLK_LED = SPI_LED = FAULT_LED = 0`), parks `CLK`
  at `0 Hz` DC, and puts the `STM32G431RBT6` CPU into `__WFI()` sleep for `<ms>`
  (`1` to `60000 ms`) during an external SMU `< 20 fA` integration window,
  restoring the prior clock and LED states before answering `OK QUIET <ms>`. The
  switched-rail ADC stays available during sleep. Each SysTick wake checks
  die power. Rail loss aborts with the same clamp and error as `RO?`.
  A successful reply arrives once the window has elapsed, so a host's reply timeout must
  outlast `<ms>`; the host library widens its wait for the replies to `QUIET` and
  to `RO? GATE <ms>`, whose gate blocks the same way, to the window plus `1 s`,
  and never shortens a longer configured timeout. If either `VPP` or `VPROG` is
  armed, `QUIET` is refused with `ERR 5 NOT READY` so the Faraday-lid HV safety
  poll loop is never suspended while high voltage is live.

## Error replies

| Code | Name | When |
|---|---|---|
| 1 | `UNKNOWN COMMAND` | the verb is not one of the commands, or the line is blank |
| 2 | `BAD ARGUMENT COUNT` | too few or too many tokens |
| 3 | `BAD ARGUMENT` | a token has the wrong form: not a decimal number, not a whole number of hex digits, not one of the keywords |
| 4 | `OUT OF RANGE` | a well-formed number is outside its limits |
| 5 | `NOT READY` | the die is not powered or not clocked, or did not answer at power-up; `HV ARM` with the lid open; or `QUIET` while `VPP` or `VPROG` is armed |
| 6 | `NOT FITTED` | the current monitor or the temperature sensor gives no answer on the I²C bus |
| 7 | `TOO LONG` | the line was longer than 128 characters |
| 8 | `TIMEOUT` | power-good did not come within 1 s |
| 9 | `INTERNAL` | the controller could not complete a well-formed command |

Every malformed command gets one of them. By command, with the reply's code:

| Command | Blank, or an unknown verb | Tokens | Form | Range |
|---|---|---|---|---|
| `*IDN?`, `STATUS?`, `SAFE`, `RST`, `PWR?`, `CLK?`, `READY?`, `MON?`, `SUPPLIES?`, `TEMP?`, `HV?`, `PUMP?`, `LID?`, `LED?` | 1 | any argument: 2 | | |
| `PWR UP\|DOWN` | | no argument, or more than one: 2 | a keyword other than `UP`, `DOWN`: 3 | |
| `CLK ON\|OFF` | | no argument: 2 | a keyword other than `ON`, `OFF`: 3 | |
| `CLK FREQ <khz>` | | `FREQ` without a number, or with more tokens: 2 | not a decimal number: 3 | below 100, above 25000, or above 2³² − 1: 4 |
| `XFER <SEL> <HEX>` | | fewer or more than two arguments: 2 | not a select name; an odd number of hex digits; a non-hex character: 3 | more than 16 bytes: 4 |
| `RO? [GATE <ms>]` | | `GATE` without a number, or with more tokens: 2 | an argument other than `GATE`; not a decimal number: 3 | 0 or above 60000: 4 |
| `HV ARM <path>` | | `ARM` without a path, or with more tokens: 2 | a path other than `VPP`, `VPROG`: 3 | |
| `HV DISARM [path]` | | more than one path: 2 | a keyword other than `ARM`, `DISARM`, or a path other than `VPP`, `VPROG`: 3 | |
| `PUMP MEASURE\|SHORT` | | no argument, or more than one: 2 | a keyword other than `MEASURE`, `SHORT`: 3 | |
| `LED ON\|OFF` | | no argument, or more than one: 2 | a keyword other than `ON`, `OFF`: 3 | |
| `QUIET <ms>` | | no argument, or more than one: 2 | not a decimal number: 3 | 0 or above 60000: 4 |

`CLK` alone, `HV` alone, `PUMP` alone and `LED` alone are `BAD ARGUMENT COUNT` (2). A verb
that is a command without its question mark, such as `STATUS`, is an unknown
command (1). `host/tests/test_protocol_errors.py` sends one line per cell.
