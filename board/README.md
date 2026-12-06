# Test board: KiCad project and schematic

The chip-on-board (COB) test board for the wafer.space GF180MCU Run 3 shuttle.
This directory holds the schematic and the project libraries. The pin map in
`docs/board/pinmap.csv` and the requirements in `docs/board/requirements.md`
are its inputs; the PCB layout, DRC and fabrication outputs are issue #20.

**The schematic is generated; do not edit the `.kicad_sch` files by hand.**
`scripts/board_schematic.py` writes every sheet from the pin map, so a change to
the pin map cannot leave the schematic on a stale pad list. Edit the generator,
or the library files under `lib/`, and regenerate.

## Contents

| Path | What |
|---|---|
| `board.kicad_pro`, `board.kicad_sch` | Project and root sheet: the mezzanine and the sheet instances |
| `controller.kicad_sch` | Teensy 4.1 in its socket, the host UART link, the unused controller lines |
| `control.kicad_sch` | The 11 control lines: translator footprints with bridges, safe defaults, series resistors and ESD parts |
| `headers.kicad_sch` | Bench headers and test points |
| `power.kicad_sch` | Board input, die supply, enable switch, current monitor, supply links |
| `program.kicad_sch` | The three high-voltage program paths and their monitors |
| `guarded_bus.kicad_sch` | The nine triaxial connectors and the shield strap block |
| `monitor.kicad_sch` | The I²C monitor bus and the temperature-sensor position |
| `lib/board.kicad_sym` | Project symbols: the mezzanine, the Teensy 4.1, the triaxial connector, the translator, and the KiCad standard symbols the board uses |
| `lib/Connector_Mezzanine.pretty/` | The `70DS` receptacle footprint |
| `lib/board.pretty/` | The Teensy 4.1 socket and the triaxial footprints |
| `build/board.net` | Netlist exported from the schematic with `kicad-cli` |
| `build/board-erc.rpt` | The ERC report |
| `build/board-sch.pdf` | The schematic as PDF |

The netlist has 153 components on 160 nets. It is a label-per-pin schematic:
every symbol pin carries a short wire to one global label, and nets join by
label name across sheets. That is deliberate. It makes the generated result
exactly checkable against the pin map, which a hand-drawn schematic is not.

## Pinned sources

| Source | Commit or version | What was taken |
|---|---|---|
| wafer.space COB repository, `run-1/motherboards/motherboards.kicad_sch` | `8572b309f1fe` | The board-side symbol `70pin_ws_default_mezzanine_motherboard`; the six shared `GND` pins. The verbatim copy is `docs/board/upstream/motherboards.kicad_sch` |
| Same repository, `run-1/motherboards/motherboards.kicad_pcb` | `8572b309f1fe` | The `70DS` receptacle footprint, embedded in that board file |
| HCTL data sheet for the receptacle family, `HC-PBB40C-NDS-0.4V-XX-02` (LCSC C19089262) | read 2026-12-06 | The recommended PCB layout, as a cross-check on the footprint |
| KiCad standard symbol libraries | 10.0.8 | The resistor, capacitor, diode, connector, jumper, regulator, relay, transistor and monitor symbols the board uses |
| Teensy 4.1 pinout cards and the FreqCount library page, PJRC | read 2026-12-06 | Board pad numbering, the pads with a specific function, the frequency-count input pad |
| INA228 data sheet, Texas Instruments | read 2026-12-06 | The VSSOP-10 pinout |
| Antifuse block record | `c233ea42c477` | `VPP` series resistor, program levels, pad protection |
| Charge-pump block README | `6edfe05a43ca` | `PUMP_OUT` voltage and load |
| eFuse block measurements README | `00571531f1aa` | `VPROG` supply and current |

The three block records are proposals or simulations. They were re-read on
2026-12-06 at the commits above, which are the ones `requirements.md` names.

## The mezzanine

- **Footprint.** `requirements.md` names the `70DS` receptacle. It is not in
  the upstream `WaferSpace.pretty` library, which holds only the `70DP` plug
  the COB carries; the example motherboards attach that plug to the board-side
  symbol. The example **motherboard PCB** embeds the receptacle footprint, so
  it was taken from there, at the same commit, and cross-checked against the
  HCTL data sheet: 70 pads of 0.2 × 0.70 mm at 0.4 mm pitch, 35 to a row, the
  rows 2.38 mm apart edge to edge (3.78 mm outside to outside), first-to-last
  pad 13.60 mm. All agree.
- **What was changed in the copy.** The footprint was stripped of what the
  example board left in it: the placement, the board path and sheet name, the
  per-pad net names, a stale unit list naming an `MP` pad that the footprint
  does not have, and a do-not-populate flag the example had set. The geometry,
  the silkscreen and the 3D model reference are as upstream. The 3D model is
  not in this repository.
- **Symbol.** Pins typed `unspecified` upstream are `passive` here, and the
  symbol's footprint property names the `70DS` instead of the `70DP`. The
  mounting-pad pin (`MP`) of the symbol is on `GND`; the footprint has no such
  pad.
- **Pad numbering.** Pin 1 is the outermost pad of one row, pins 1–35 run along
  it and 36–70 back along the other. Board pin *n* is COB pin 71 − *n*, as the
  upstream symbol defines. **Pending for #20:** which corner is pin 1 on the
  mated pair. The data sheet's recommended layout carries no pin-1 mark, and
  the upstream symbol gives the numbering but not its orientation relative to
  the COB. Check it against the plug footprint on the COB board before the
  layout is frozen.
- **Stack height, pending.** `requirements.md` cites LCSC C19089262 with the
  part name `HC-PBB40C-70DS-0.4V-3.0-02`. The LCSC listing for C19089262 (read
  2026-12-06) names `HC-PBB40C-70DS-0.4V-2.0-02`, the 2.0 mm variant; the
  footprint wafer.space ships is named for the 3.0 mm one. Both share the land
  pattern, so the schematic and layout do not depend on it, but the gap between
  the COB board and this board does. Confirm which variant mates with the COB's
  plug before ordering.

## Regenerate and check

From the repository root:

```
python3 scripts/board_schematic.py --write          # rewrite board/*.kicad_sch from the pin map
python3 scripts/board_schematic.py                  # fail if the committed sheets are stale
python3 scripts/board_netlist_check.py              # check build/board.net against the pin map
python3 -m unittest discover -s tests -p "test_*.py" -v
```

The tests need only the Python standard library, so CI runs them without KiCad.
They check the committed netlist and that the committed sheets are what the
generator produces.

Where KiCad 10 is installed, the three outputs under `build/` are refreshed
with, from this directory:

```
kicad-cli sch export netlist --format kicadsexpr -o build/board.net board.kicad_sch
kicad-cli sch erc --format report --severity-all --exit-code-violations -o build/board-erc.rpt board.kicad_sch
kicad-cli sch export pdf -o build/board-sch.pdf board.kicad_sch
```

`kicad-cli` reads the global library tables from the KiCad configuration
directory; on a host that has never run the KiCad editor, copy the two tables
from KiCad's `template` directory into `$KICAD_CONFIG_HOME/10.0/` first.
Without them ERC reports every standard footprint library as missing. KiCad
writes a machine-local `board.kicad_prl` next to the project; it is gitignored.
Delete it before exporting if the editor has saved a different annotation.

## What the netlist check verifies

`scripts/board_netlist_check.py` finds parts by their library symbol, footprint
and connections, never by reference designator. On the committed netlist it
passes 148 assertions:

- All 64 pads the pin map puts on a mezzanine pin are on that pin's net; an
  unassigned pad is on `SPARE_P<n>`, *n* its mezzanine pin number.
- The six shared ground pins, 10, 18, 26, 46, 53 and 61, taken from the
  board-side symbol, are on `GND`.
- All 70 pins are accounted for, none missing and none on two nets.
- The mezzanine carries the `70DS` footprint, in the netlist and on the project
  library symbol.
- `F1`–`F4`, `S1`–`S4` and `GUARD` have exactly two pins each: the mezzanine
  pin and the centre conductor of one triaxial connector.
- Each program path passes through a changeover relay whose normally-closed
  contact is ground, with its coil off when the controller is unpowered;
  `VPP` and `PUMP_OUT` carry a TVS diode and each has a series resistor at the
  mezzanine connector: its die net holds only the mezzanine pin and that
  resistor, with the switch, the TVS, the test point and the monitor behind
  it. `VPROG` has a series resistor from its own source connector.
- Each control line has its translator footprint with a 0 Ω bridge, its series
  resistor and ESD part to a header pin with ground opposite, its safe-default
  pull resistor, and, where the controller drives it, a bench-drive jumper.
- The 24 controller lines are on their Teensy 4.1 pads, the 3.3 V output is
  on pads 15 and 46, ground on pads 1, 34 and 47, and the controller-driven
  translators have `DIR` on `3V3` (`VCCA`), the die-driven ones on ground.
- The pre-regulator has a Schottky catch diode on its switch node `SW`. The
  die supply regulator has `ILIM` tied to ground, `PGFB` on a divider from its
  output and a capacitor from `SET` to ground.
- USB power reaches the 5 V rail through one Schottky diode with its cathode
  on the rail, and nothing but the controller pad and that diode is on the
  USB net.
- Every net joins at least two pins: no label that connects to nothing.

## Controller lines against the Teensy 4.1 pinout

The board needs 24 controller lines. The Teensy 4.1 has 48 header pads, 24 down
each side, in PJRC's top view with the USB connector at the top and pad 1 at
the top left. Left row, pads 1–24 downward: `GND`, pins 0–12 (pads 2–14), the
3.3 V output (pad 15), pins 24–32 (pads 16–24). Right row, pads 25–48 from the
bottom upward: pins 33–41 (pads 25–33), `GND` (34), pins 13–23 (pads 35–45), the
3.3 V output (46), `GND` (47), `VIN` (48). `VUSB` is not on the header rows: it
is the interior pad 49, inset beside pads 47 and 48 (the footprint has it).
Teensy 4.1 has no analogue-ground pad. The footprint is the top view. Pin *n*
of 0–12 is pad *n* + 2, 13–23 is pad *n* + 22, and 24–41 is pad *n* − 8.

| Group | Line | Teensy pad | Why that pad |
|---|---|---|---|
| Die control (11) | `CLK` | 8 (pin 6) | generated by the controller; a PWM-capable pad for the 25 MHz clock |
| | `RST_N` | 10 (pin 8) | |
| | `SPI_SCLK` | 35 (pin 13) | hardware SPI0: SCK |
| | `SPI_MOSI` | 13 (pin 11) | hardware SPI0: MOSI |
| | `SPI_MISO` | 14 (pin 12) | hardware SPI0: MISO |
| | `CS_N_AF`, `CS_N_EF`, `CS_N_AUX`, `CS_N_SEL` | 12, 42, 43, 44 (pins 10, 20, 21, 22) | |
| | `RO_OUT` | 11 (pin 9) | the frequency-count input: the FreqCount library measures on pin 9 |
| | `READY` | 9 (pin 7) | |
| Program monitors (3) | `VPP_MON`, `VPROG_MON`, `PUMP_MON` | 36, 37, 38 (A0, A1, A2) | analogue inputs |
| Switch and enable outputs (4) | `VPP_EN`, `VPROG_EN`, `PUMP_SW`, `DIE_EN` | 4, 5, 6, 7 (pins 2–5) | |
| Supply control (2) | `VDIE_MON` | 39 (A3) | analogue input on the switched die supply |
| | `DIE_PG` | 45 (pin 23) | the regulator's power-good |
| Monitor bus (2) | `SDA0`, `SCL0` | 40, 41 (pins 18, 19) | hardware I²C0 |
| Host link (2) | `UART_TX1`, `UART_RX1` | 3, 2 (pins 1, 0) | hardware Serial1 |

The controller is 3.3 V and not 5 V tolerant. Pins 24–41 (pads 16–33) are on
`J12`, an 18-way two-row header with a ground pin opposite each, for #12.

Count as of the schematic at this commit: 24 lines on 24 pads, 18 pads spare (16–33).

## Part choices and the values used

Values are quoted as the block records state them at the commits above. Three
of the records are proposals or simulations and may change.

| Part | Choice | Where the value comes from |
|---|---|---|
| Mezzanine `J1` | `70DS` receptacle, LCSC C19089262 | upstream footprint; see "Stack height" above |
| Controller `U1` | Teensy 4.1, socketed, 2 × 24 socket at 0.1" | `requirements.md` "Host interface" |
| Level translators `U10`–`U20` | `SN74LVC1T45` footprint, SOT-23-6, **not fitted** | rated to 5.5 V on both ports; at 3.3 V a 0 Ω 0603 bridge across it is fitted instead; `DIR` is on `3V3` (`VCCA`) for the eight controller-driven lines and on ground for the three die-driven ones |
| Bench-drive jumpers `JP1`–`JP8` | 2-way 0.1" header and shunt | one per controller-driven line |
| ESD on header branches `D1`–`D11` | `PESD5V0S1BA`, SOD-323 | generic low-capacitance 5 V part; series resistor 100 Ω |
| Safe defaults | 10 kΩ: four selects to `DVDD`, `RST_N` to ground | `requirements.md` "Safe defaults without firmware" |
| Pre-regulator `U2` | `LMR16006YQ5`, 5 V, SOT-23-6, 22 µH | "a switcher in front when the input is above 5 V"; 4 V to 40 V input (65 V transient) covers 6–12 V. Non-synchronous: `D13`, `SS34` is its catch diode on `SW` |
| USB input diode `D14` | `SS34`, SMA | USB power into the 5 V rail with its cathode on the rail; see "Die supply" |
| Die supply `U3` | `LT3045`, DFN-10 | low-noise linear, 500 mA; 3.3 V with a 33 kΩ SET resistor, 5 V with 50 kΩ, by link `JP10`; `ILIM` tied to ground, `PGFB` on a 270 kΩ / 30 kΩ divider (300 mV threshold, about 91 % of 3.3 V), 4.7 µF on `SET` |
| Enable switch `Q1`, `Q2` | `AO3401A` P-FET and `2N7002` | after the source select, so the controller still sequences a bench source; gate pull-up holds it off unpowered |
| Current monitor `U4` | `INA228`, VSSOP-10, shunt 0.082 Ω | 20-bit: in the ±40.96 mV range one LSB is 78 nV, so 0.95 µA per LSB and ±499 mA full scale, against the 1 µA target and the 500 mA provisional rating. Address 0x40 |
| Monitor buffers `U5` | `TLV9062`, SOIC-8 | unity-gain followers for the two high-impedance dividers; pA input bias |
| Temperature sensor `U6` | `LM75B`, SOIC-8, position next to the mezzanine | I²C, address 0x48; **pending open item 5** |
| Program relays `K1`–`K3` | 1 Form C plug-in relay, 5 V coil, driven by a `2N7002` | the shorting switch and the source enable in one changeover contact |
| TVS on `VPP` and `PUMP_OUT` | `SMAJ18A`, SMA | 18 V standoff, just above the 16 V maximum program voltage; the exact part is to be confirmed from its data sheet (see the leakage budget) |
| `VPP` series resistor `R40` | 10 kΩ, 0805 | same requirement; on the die side of the relay, the TVS, the test point and the divider, and also the program-path resistor |
| `PUMP_OUT` series resistor `R45` | 10 kΩ, 0603 | `requirements.md` "ESD protection", item 2: at the connector, on the die side of the switch and the TVS (see "Program paths") |

### Program paths

```
VPP:    mezz pin 11 ── VPP ── 10 kΩ ── VPP_PROT ── K1 common (11)    J3 ── K1 NO (14)
                                                          K1 NC (12) ── GND
                        VPP_PROT ├── D18 TVS to GND, TP16
                                 └── 1.6 MΩ / 240 kΩ ── U5A ── VPP_MON
VPROG:  J4 ── 1 Ω ── K2 NO               K2 common ── VPROG ── mezz pin 19, TP15
                        K2 NC ── GND               └── 10 kΩ / 12 kΩ ── VPROG_MON
PUMP_OUT:  mezz pin 20 ── 10 kΩ ── PUMP_PROT ── K3 common (11)    K3 NC (12) ── GND
                                                      K3 NO (14) ── 1.6 MΩ / 400 kΩ ── U5B ── PUMP_MON
                        PUMP_PROT ├── D19 TVS to GND, TP17, J5 (monitor connector)
```

- **Unpowered state.** Each relay coil hangs from the 5 V rail through a
  `2N7002` whose gate has a 100 kΩ pull-down. With the board off, the
  controller in reset or unpowered, or its output tri-stated, the coil is off,
  the common contact rests on the normally-closed one, and `VPP`, `VPROG` and
  `PUMP_OUT` are shorted to ground while each source input is open. This is the
  netlist check's "shorting relay" assertion, run in CI.
- **`VPP` series resistor: 10 kΩ.** The antifuse record's bench-side value. It
  is a placeholder there (its OPEN-B1), so it is one here. One part serves as
  the program-path resistor and the connector resistor, as `requirements.md`
  allows; it is an 0805 for the voltage. It sits at the mezzanine connector, on
  the die side of the relay, the TVS, the test point and the divider, as
  `requirements.md` "ESD protection", item 2 requires: the die net `VPP` holds
  only the mezzanine pin and this resistor, which the netlist check enforces.
  The source connector `J3` goes straight to the relay's normally-open contact,
  so every path current into the pad still passes through the 10 kΩ. The
  divider, the TVS and the test point sit on `VPP_PROT`, behind the resistor:
  with the relay at rest they are grounded, and while programming the source
  reaches them directly and the die only through the 10 kΩ. The monitor
  therefore reads the source side of the resistor, not the pad; at the divider's
  11 µA that is 0.11 V at 20 V. The test point is the one conductor there that a
  bench lead can touch, and it too is behind the resistor.
- **`PUMP_OUT` series resistor: 10 kΩ.** `requirements.md` "ESD protection",
  item 2 asks for a series resistor at the connector on each of the two bare
  pads, on the die side of the protection. `PUMP_OUT` has no source, so the
  only way current can reach the die from outside is through what is connected
  to it: the monitor connector `J5`, the test point, the switch and the TVS.
  The 10 kΩ part puts all of them behind it. The die net holds only the
  mezzanine pin and the resistor, which the netlist check enforces. The
  divider's 5 µA at 10 V drops 50 mV across it, a 0.5 % gain factor on the
  monitor (2 MΩ against 10 kΩ) that #12 can divide out; with the relay at rest
  the pin sits at ground through the resistor with no current flowing. The
  value is the `VPP` resistor's, so both bare pads see the same order of
  current limit: 0.9 mA into a junction breaking down at 11 V with 20 V on
  the connector.
- **`VPP` levels.** About 8–16 V today, 17.6 V (16 V plus 10 % bench
  overshoot) in the record's worst corner, under the 20 V provisional maximum.
  The record's third program candidate drives the plate **negative**, to about
  −8 V and −17.6 V in its corners. This board's `VPP` path is single-sided with
  a TVS to ground and does not support a negative program voltage.
- **`VPROG`: 1 Ω.** The eFuse record simulates 10.9 mA to 26.2 mA through the
  full path at 4.5 to 5.5 V, so the resistor is small: 26 mV at the top of the
  range. The source's current limit belongs above 30 mA. The record notes that
  these currents are assumptions, not a documented PDK condition.
- **`PUMP_OUT` divider: 1.6 MΩ and 400 kΩ, 5 µA at 10 V.** The pump record
  rates its output at 250 µA, at 7.97–8.49 V over five routed simulations. The
  divider is 2 % of that. The record also notes that with 10 V applied to the
  pump's output while the pump is disabled, the pump sinks about 35 mA; that is
  one more reason `PUMP_OUT` is never driven from this board.
- **`VPP` divider: 1.6 MΩ and 240 kΩ.** 2.61 V at 20 V at the buffer, within the
  3.3 V analogue range. Its 8.7 µA at 16 V drops 87 mV across the 10 kΩ series
  resistor, 0.5 %; firmware can allow for it. The buffer keeps the ADC's source
  impedance low on both dividers.
- **TVS diodes.** `SMAJ18A` is the part named in the schematic for the two bare
  pads. It has not been bought or measured; #20 should confirm the part from
  its data sheet before the BOM is released.

### Die supply

```
J6 bench 6–12 V ── JP9 ── SS34 ── VIN ── U2 buck ──┐
Teensy VUSB (USB, about 4.6 V) ── SS34 ─────────────┴── 5V_RAIL ── U3 LT3045 ── VDIE_REG
                                                                 │
        J7 bench die supply ── VDIE_BENCH ── JP11 ── VDIE_SRC ── Q1 load switch ── VDIE_DIE ── 0.082 Ω ── DVDD ── 0 Ω ── VDD
                                   (regulator or bench)          (DIE_EN)
```

- `DVDD` is the six I/O and auxiliary supply pins of the mezzanine, `VDD` the
  two core pins, each named as the pin map names them. With the template's
  default pad library the die shorts the two domains inside each pad, so the
  board joins them at the regulator through one 0 Ω link, `R39`. If the die is
  built with separate domains, that link opens and `VDD` gets its own
  regulator; nothing else in the schematic changes.
- **3.3 V by default.** The linear regulator runs from the 5 V rail and is
  enabled by `DIE_EN`; its power-good comes back on `DIE_PG`. `ILIM` is tied to ground (no current-limit programming), `PGFB` is divided down from the output so power-good asserts at about 91 % of 3.3 V (it is not meaningful in the 5 V setting, where the regulator is bypassed), and `SET` has a 4.7 µF bypass.
- **5 V by link, with a limit.** The linear regulator cannot make 5 V from a
  5 V rail. The 5 V setting therefore takes the rail directly, through `JP12`
  with `JP11` open. It is not low-noise and it needs the bench input, since
  USB alone gives about 4.3 V on the rail. `requirements.md` says "3.3 V by
  default, 5 V by link, low noise and linear"; the 5 V setting as drawn is
  linear only in the sense that the rail is the switcher's output. **If a
  low-noise 5 V die supply is needed, replace the fixed-5 V `LMR16006YQ5` with
  the adjustable `LMR16006YQ` and a feedback divider for 5.5 V, and use the
  `JP10` SET link instead.** The fixed-5 V part has no feedback resistor to change. That is left for
  #20 and for the die's I/O decision, open item 2.
- **Bench source.** `JP11` selects the regulator or `J7`. The bench source
  enters before the enable switch, so the controller still sequences the die,
  and a bench meter goes in series with it outside the board. `VDIE_MON` reads
  the switched supply in that mode, where the regulator's power-good says
  nothing about the die.
- **USB alone** runs the controller and the 3.3 V setting: the Teensy's `VUSB`
  feeds the 5 V rail through `D14`, a Schottky, and the linear regulator drops
  from the rail, about 4.3 V after the cable and the diode.
- **One source at a time, unless the Teensy is cut.** `D14` has its cathode on
  the rail, so nothing on this board can carry the bench input back into the
  USB cable. An unmodified Teensy 4.1 joins `VUSB` and `VIN` inside (PJRC: "VIN
  & VUSB are connected"), so with the bench input and USB both connected the
  rail reaches the USB cable through the Teensy whatever this board does. PJRC's
  remedy applies: cut the pair of pads apart on the Teensy before using the
  bench input with USB connected. With the pads cut, `D14` completes the
  separation. The netlist check verifies the diode's orientation and that
  nothing but the controller pad and the diode is on the USB net.
- **Monitor.** One high-side shunt after the enable switch sees the whole die,
  not one block. The blocks have not published supply currents; the 500 mA
  rating and the shunt value are provisional until they do. Above 499 mA the
  monitor's wider 163.84 mV range applies, at 3.8 µA per LSB.

### Digital control lines

For each line `X`, with `A` the controller side of the translator and `B` the
die side:

```
controller-driven:  Teensy pad ── T_X ── JP ── CTRL_X ── A ┃ B ── X ── mezzanine pin, and X ── 100 Ω ── X_H ── header pin
                                            └── 0 Ω bridge ──┘        └── 10 kΩ pull-up or pull-down
die-driven:         Teensy pad ── CTRL_X ── A ┃ B ── X ── mezzanine pin
                                    └── 0 Ω ──┘
```

- The four selects are pulled up to `DVDD`, the die's own I/O supply, and
  `RST_N` is pulled down, so the die sees every select high and reset asserted
  whenever the controller is unpowered or held in reset.
- At 3.3 V the translators are not fitted and the 0 Ω bridges are. At 5 V the
  bridges come out and the translators go in; their A port is on 3.3 V and
  their B port on `DVDD`, and their direction is strapped per line.
- A series jumper on each of the eight controller-driven lines lets the bench
  drive the die from the header instead. With the jumper out, the controller is
  disconnected. An external clock on the `CLK` header pin is the same
  mechanism.
- The die-driven lines have no jumper; the controller's pads are inputs.
- **Back-feed to note.** While the bridges are fitted and the die supply is
  up, a controller that is unpowered sees the four select pull-ups through its
  pins: about 1 mA in total into its 3.3 V rail through 10 kΩ. With
  the translators fitted this path is gone. If it matters at a bench, pull the
  jumpers.

### Guarded low-current bus

Nine triaxial connectors, `J20`–`J28`, one per line: centre conductor on the
line, guard on its own shield net, shell on ground. Between the mezzanine pin
and the centre conductor there is nothing else on the net: no ESD device, test
point or header, and no controller pin. The nine shields meet at `J13`, a
9-way terminal block, to be strapped together at the bench or left apart for
instruments at different guard potentials. Whether the die's `GUARD` pad takes
the instrument's guard or drives the shields is for the block that owns the
bus; the board does not choose.

The triaxial footprint is a placeholder: centre, guard and shell as three
through-hole pads. The connector part is not chosen. `requirements.md` decides
"triaxial, one per line, in PTFE" and leaves the part to this issue; without a
part there is no land pattern to draw, so **the part is pending** and the
footprint must be redrawn once it is chosen, before #20 routes around it.

### Antifuse bias and rail pads: pending antifuse block record

`VDDH_I`, `VDDH_II`, `VDDH_III`, `VCLAMP` and `IREF` are on mezzanine pins
12–16 in the pin map but absent from `requirements.md`. The rule applied, as
the issue directs, is the default: each is a bench-supplied net on its own
0.1" header pin with a ground pin opposite and a test point, with no regulator,
not on a program path and not on the guarded bus. They are `J11`, pins 1, 3, 5,
7 and 9, with `TP1`–`TP5`. All five are **pending the antifuse block record**.

The two antifuse records read for this issue do not give their levels. They
describe three program candidates: one near 8 V, one near 15–16 V, and one that
drives negative. The pin map's notes call `VDDH_I` to `VDDH_III` the Region I
to III high-side rails, so one of them may sit at the 15–16 V level and another
may be negative. Neither is above the 20 V provisional maximum, so the rule
above was not stopped, but a 15–16 V rail should not share a header with 3.3 V
bench wiring. **Before layout, the antifuse block should state the five
levels**, and the header assignment should be revisited if any is above 5 V or
negative.

### Headers

Two-row 0.1" headers with a ground pin opposite each signal pin.

| Header | Signals | Pins |
|---|---|---|
| `J8` | the 11 control lines, after their series resistors | 1 to 21 odd; 23 open |
| `J9` | spares, mezzanine pins 4–8, 21–24, 28–34 | 1 to 31 odd |
| `J10` | spares, mezzanine pins 44, 45, 48–51, 54–59 | 1 to 23 odd |
| `J11` | the five antifuse nets, pending | 1 to 9 odd |
| `J12` | the 18 unused controller lines | 1 to 35 odd |
| `J2` | host UART: transmit, receive, ground | 1 × 3 |

**Spares: 28, not 33.** `requirements.md` counts "44 today, the 11 control
lines and 33 spares". The pin map has 28 unassigned pads plus the five
antifuse nets, which it assigned after `requirements.md` was written; the
total is the same 44. A spare is labelled `SPARE_P<n>` by its mezzanine pin
number until the pad table names it. Spares carry no series resistor and no
ESD part: an unassigned pad may turn out to be analogue or high-voltage, and
a 5 V clamp on it would be the wrong protection.

Test points: `VIN`, `5V_RAIL`, `3V3`, `VDIE_REG`, `VDIE_SRC`, `VDIE_DIE`,
`DVDD`, `VDD`, `GND`, `VPP`, `VPROG`, `PUMP_OUT` and one per antifuse net.
The `PUMP_OUT` point sits behind its series resistor, on `PUMP_PROT`, so the
die net stays free of conductors.

## Leakage budget

The board path is the mezzanine receptacle, the board surface and the triaxial
connector. The COB's plug and PCB are in series with it and are not ours to
change.

| Contribution | Owner | Value |
|---|---|---|
| Board surface and triaxial connector | this board | **Not yet measured.** Target: at most a tenth of the smallest current to resolve, which the blocks have not published. Measure per line with the COB unplugged; a source-measure unit on each triaxial connector then reads the board's own floor |
| Mezzanine plug and receptacle | wafer.space parts | not characterised by us; part of the floor measured with the COB fitted |
| COB PCB | wafer.space | same |
| TVS diode on `VPP` and on `PUMP_OUT` | this board | **Not stated.** The data sheet of the bought part gives its leakage at 18 V; the part named (`SMAJ18A`) has not been confirmed. Constraint: it loads `VPP` through the 10 kΩ series resistor, and `PUMP_OUT`, whose pump is rated for 250 µA, through its own 10 kΩ series resistor; it must be small against both. Neither diode is on the guarded bus |

The die pads behind these nets have their own leakage, measured picoamps to
nanoamps in the antifuse record's unpowered simulation; that is the die, not
this budget.

## Open items and the assumption used

`requirements.md` open items 1, 2 and 5 and questions Q1–Q4 are unanswered; the
outreach is marked not sent. Nothing below states an answer wafer.space has not
given.

| Item | Assumption in this schematic | What depends on it |
|---|---|---|
| 1 / Q1: bonding of the bare `VPP` and `PUMP_OUT` pads | The pads are bonded like any other; the board protects them with the TVS, the shorting relays and the 10 kΩ resistor. If they are not bonded, `VPP` and `PUMP_OUT` are dead nets | die, before the GDS submission |
| 2: I/O voltage | **3.3 V.** The die supply is 3.3 V by default, the translators are bridged, the pull-ups go to `DVDD` | every control line; the SET link and the bridge or translator per line |
| 5 / Q4: temperature range | A temperature-sensor position only, `LM75B`, whose own range is −55 to 125 °C; connectors and board material are the standard ones | part choice for #20 once the range is known |
| Q2: connector voltage rating | 20 V provisional, set by the 16 V `VPP` maximum plus margin | the `VPP` path and the layout clearances |
| Q3: COB trace spacing at the program voltage | Not the board's to set; noted for the layout | program-pin neighbours, reported by the pin map |
| Maximum program voltage, series resistor, current limit for `VPP` | 16 V, 10 kΩ and the source's compliance: the antifuse record's placeholders | `VPP` path |
| Smallest current to resolve | Not published; the leakage target is therefore open | guarded bus floor |
| Supply currents | Not published; 500 mA and the 0.082 Ω shunt are provisional | die supply, current monitor |

## ERC

`kicad-cli sch erc` reports 0 errors and 0 warnings on the committed
schematic; `build/board-erc.rpt` is that report. KiCad lists five checks it is
configured not to run. One is this project's setting, in `board.kicad_pro`:

- **Label connected to only one pin** is set to ignore. By construction every
  label in a label-per-pin schematic sits on a wire with exactly one pin. The
  netlist check covers what the ERC check would have found: it fails if any net
  joins fewer than two pins.

The other four are KiCad 10's defaults and are not changed: a global label
that appears once, four wires meeting at a point, SPICE models, and footprint
filters. The first is again covered by the netlist check's no-dangling-net
rule.

## Handling: mating and unmating the COB

`requirements.md` "ESD protection", item 4. Once a die is on its COB assembly
the only exposed contacts are the mezzanine pins, and `VPP` and `PUMP_OUT` are
bare pads with no clamp on the die.

1. Disconnect every bench source from `J3`, `J4` and `J5` first. The relays
   open the source inputs when off, but a cable left plugged in carries its
   charge to the connector.
2. Mate and unmate the COB only with the board **unpowered**. Check that the
   5 V rail is down; with the board off the three relays are at rest, which
   shorts `VPP`, `VPROG` and `PUMP_OUT` to ground.
3. Work on a grounded mat with a wrist strap.
4. Power the board only after the COB is seated; power it down before
   unmating it.
5. The same discipline applies to bare dies on a probe station.

## Libraries

- `lib/Connector_Mezzanine.pretty` and the mezzanine symbol are wafer.space's,
  Apache-2.0, taken at `8572b309f1fe` with the changes listed under "The
  mezzanine".
- The standard symbols in `lib/board.kicad_sym` are copies from the KiCad 10.0.8
  libraries, CC BY-SA 4.0, so the project generates without a KiCad
  installation. `INA228`, `LM75B`, `LMR16006YQ5` and `TLV9062xD` are copies of
  the base symbols KiCad derives them from, renamed; the INA228 pinout was
  checked against its data sheet.
- `lib/board.pretty`: the Teensy 4.1 socket is drawn from the board's
  dimensions, 2 × 24 pads at 0.1", rows 0.6" apart; the triaxial is the
  placeholder described above.

## Carried to #20

The layout owns what a schematic cannot show: program connectors on a different
board edge from the triaxial ones; no program trace on a layer next to the
guarded bus, a ground trace between; a guard trace on every layer around each
bus line tied to that line's shield; no solder mask over the guarded area;
keep-outs for other signals and power planes there; clearances to IPC-2221 for
20 V; and the mezzanine pin-1 orientation and the triaxial footprint once the
parts are fixed.
