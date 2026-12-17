# Test board for the chip-on-board assemblies: requirements and architecture

> [!NOTE]
> **Initial Requirements Baseline (`2026-12-06`) vs. As-Built v3 Low-Noise Fixture:** This document records the initial `2026-12-06` architecture baseline (updated selectively where triaxial connector decisions changed). For the final as-built v3 schematic and layout — replacing the socketed Teensy 4.1 (`600 MHz` internal core buck switcher + `480 Mbps` USB-HS microframe bursts), Phoenix `MKDS` screw terminals, and standalone `TP1`–`TP12` test points with an on-board low-noise **`STM32G431RBT6` (`LQFP-64`)** (pure linear regulator, dedicated `AP2112K-3.3` LDO `U7`, RC-filtered `VDDA_MCU`, `25.000 MHz` crystal `Y1` direct zero-PLL-jitter `MCO` die clock, `12 Mbps` vertical THT USB Type-A `J18` with a zero-via `F.Cu` flow-through differential pair (nominal `90 Ω` in the coupled sections) through `USBLC6-2SC6` `U8` + `JP_USB` VBUS isolation jumper, `QUIET <ms>` zero-clock dark sleep, 11-LED dark-gated webcam + agent bring-up bar where `LED OFF` extinguishes every rail/MCU/relay LED to `0.0 µA`, PCB ESD + series protection across all 9 bare above-`3.3 V` silicon pads, and matching `0.1"` `1×05` through-hole SWD headers `J12` on `board` and `J2` on `cal_cob`) plus convenient `0.1"` `1×02` through-hole headers (`J3`–`J7`) alongside the `50 Ω` coaxial SMAs (`J30`–`J36`), 3-layer buried `In1.Cu` coaxial guard tunnels, bare-metal `BJ78` bulkhead plate, and `smu_triax` adapter — see **[`board/README.md`](../../board/README.md)**, **[`docs/board/jlcpcb-ordering.md`](jlcpcb-ordering.md)**, and **[`docs/board/protocol.md`](protocol.md)**.

Status: requirements and architecture, 2026-12-06. Nothing is drawn here. The
pin map (#10), the schematic and layout (#11) and the firmware and host library
(#12) take their inputs from this document. No change to the die is in scope.

The board takes the die's wafer.space chip-on-board (COB) assembly and lets a
computer drive its bonded measurement interfaces over one USB cable. The
as-built RF macro's local analog terminals sit under passivation. Probing them
requires a separately prepared die with the Metal3 terminals exposed. Run 3
ships in Q2 2027.

## Sources

| Source | Commit | Date | What was taken |
|---|---|---|---|
| wafer.space COB repository, `wafer-space/chip-on-board-wire-bonded-pcbs` | `8572b309f1fed3c847581968b0dd383083680082` (`main`) | 2026-11-28 | `run-1/README.md` (padframe reference), `run-1/motherboards/` (schematics, symbols, example motherboards), `run-1/1x1-cob/` (COB reference), `run-1/wirebonding/README.md`, `lib/WaferSpace.pretty/` (connector footprint) |
| wafer.space precheck, `wafer-space/gf180mcu-precheck` | `2b68a0be44a27d319cd87eb17259a815968503af` (`main`) | 2026-12-04 | `precheck.py`, `scripts/klayout/check_mask.drc`, `assets/golden_masks/mask_1x1.gds` |
| Project template, as kept in this repository | `64eb55cdb145`, read at `8a9644e` | | `librelane/slots/slot_1x1.yaml`, `src/slot_defines.svh`, `librelane/config.yaml`, `src/chip_top.sv`, `docs/TEMPLATE-README.md` |
| Antifuse block | `c233ea42c477` | 2026-12-06 | `spec/hv-pad-protection-decision.md` and `spec/run3-bench-fixture-requirements.md`, both proposed |
| Charge-pump block | `6edfe05a43ca` | 2026-12-06 | `README.md`: output voltage and load |
| eFuse block | `00571531f1aa` | 2026-12-05 | `measurements/README.md`: program supply and current |

Block values are quoted as those records state them. Three of them are proposals
or simulations and may change; #11 re-reads them before choosing parts.

Die pad names are provisional until the pad table lands (#2): `CLK`, `RST_N`,
`SPI_SCLK`, `SPI_MOSI`, `SPI_MISO`, `CS_N_AF`, `CS_N_EF`, `CS_N_AUX`,
`CS_N_SEL`, `RO_OUT`, `READY`, `VPP`, `VPROG`, `PUMP_OUT`, `F1`–`F4`, `S1`–`S4`
and `GUARD`. This document names no others.

## What the board receives

Checked against the sources above.

- **COB assembly.** A 14 mm × 16 mm board carrying the die, wire-bonded to a
  74-position ring (Tiny Tapeout pad convention). All ground pads are tied
  together on it. It carries 1 µF on each of its eight supply pads.
- **Ring.** 74 positions: 56 signal and 18 power (10 ground, 4 `VDD_IO`,
  2 `VDD_CORE`, 2 `PWR_AUX`). The template's `1x1` slot lists the same 74
  positions, 17 south, 20 east, 17 north and 20 west, and the wafer.space golden
  COB mask holds 74 pad openings of 60 µm × 60 µm with the same counts per
  side. The repository overview says 72 pads, which is the sum of the
  `NUM_*_PADS` defines in `src/slot_defines.svh`: the clock and reset pads are
  instantiated separately in `src/chip_top.sv`, and the slot lists all 74. #2
  settles the count. The board is built for 74 either way, because the
  connector is fixed.
- **Mezzanine connector.** 70 pins at 0.4 mm pitch: LCSC `C19089236` (or `C55084521`) on the COB,
  mating `4.0 mm` receptacle `C19089322` (`HC-PBB40C-70DS-0.4V-4.0-02`; second-source `Hirose DF40HC(4.0)-70DS-0.4V(51)`; `C19089292` `3.0 mm` and `C19089262` `2.0 mm` share the identical 70-pad land pattern) on the board so both wafer.space COBs and the single-sided upside-down `cal_cob` (`66.0 × 57.0 mm`, `50/50` `F.Cu` SMD parts including `18 ×` 10-terminal Non-BGA `Standex CRF03-1A` `3.60 ± 0.10 mm` relays, `28/28` `Top` JLCPCB PCBA rows, `+0.40 mm` nominal / `+0.15 mm` clearance at minimum connector stack over the `0`-component motherboard keepout, and `0.1"` `1×05` THT `J2` SWD on upward-facing `B.Cu`) share the motherboard receptacle cleanly. See the [ordering guide](jlcpcb-ordering.md#3-key-component-verifications-from-live-lcsc-catalog-audit). 56 signal pins, one per signal pad, and
  14 power pins: 4 `VDD_IO`, 2 `VDD_CORE`, 2 `PWR_AUX` and 6 `GND`. The ten
  ground pads share the six `GND` pins. No signal pad shares a pin, and each
  supply pad keeps its own.
- **Two symbols, numbered from opposite ends.**
  `WaferSpace:70pin_ws_default_mezzanine_motherboard` is the board side, in
  `run-1/motherboards/motherboards.kicad_sch`.
  `WaferSpace:70pin_ws_default_mezzanine` is the COB side. Board pin n is COB
  pin 71 − n for all 70 pins. #10 reads the board-side symbol. The footprints
  are `Connector_Mezzanine:CONN-SMD_70P-P0.40_HC-PBB40C-70DS-0.4V-4.0-02`
  (board) and `Connector:CONN-SMD_70P-P0.40_HCTL_HC-PBB40C-70DP-0.4V-02`
  (COB).
- **Ring order.** The ring is numbered from the south-west corner, going
  counter-clockwise: south 0–16, east 17–36, north 37–53, west 54–73. Read
  with south and north from left to right and east and west from bottom to
  top, the template's per-side lists put their 18 power pads on the ring's 18
  power positions, type for type. `vdd_pads` are `VDD_CORE`, `dvdd_pads` are
  `VDD_IO` or `PWR_AUX`, and every ground pad is `GND`. #10 derives the full
  map from this.
- **The pinout is run-specific.** The repository says so, and treats each run's
  page as that run's only. Its `1x1` COB and connector symbols are identical in
  the Run 1 and Run 2 directories at `8572b30`, and no Run 3 directory is
  published yet. #10 re-reads them when Run 3 appears, before the layout is
  frozen (#11).
- **Example motherboards** break the 70 pins out to two 1 × 35 headers at
  2.54 mm. They are the starting point for the footprint and the pin aliasing.
  They are not a design to copy: this board adds control, program paths and
  guarded connectors.

## Host interface

One USB cable to the host. The controller is a Teensy 4.1 in a socket, and it
is the only master of the die's serial bus.

- **Teensy 4.1.** It provides USB, hardware SPI, timers and analogue inputs at
  3.3 V. The board needs 24 controller lines (11 die control, 3 program
  monitors, 4 switch and enable outputs, 2 supply control, 2 monitor bus, 2
  host link), several of them on pins with a specific function. The larger
  member of the family is the one that leaves room to spare. #11 checks the
  count against the manufacturer's pinout.
- **Socketed**, so a spare can be loaded off board and a damaged one replaced.
- **Raspberry Pi.** A Pi connects over USB like any host, or over a UART link
  on a 3-pin header (transmit, receive, ground). It never connects to the die's
  serial bus.
- **Not a HAT.** A 65 mm × 56 mm outline cannot hold the controller (61 mm
  long), the COB, nine triaxial connectors and the headers, and a Pi mounted
  on the board would cover them. There is no 40-pin header. A self-contained
  bench station is a Pi beside the board on a cable.
- **No direct host-to-die path.** A jumper-selectable path from a Pi to the
  serial bus is not fitted: two masters on one select bus is a fault source.
  It can be added in a later board revision if a use appears.

## Digital control

`CLK`, `RST_N`, the shared serial bus (`SPI_SCLK`, `SPI_MOSI`, `SPI_MISO`),
one select per block (`CS_N_AF`, `CS_N_EF`, `CS_N_AUX`, `CS_N_SEL`) and the
readouts `RO_OUT` and `READY`. Each goes to the controller and to a labelled
header pin.

- **Clock.** The controller generates `CLK`. The template's timing constraint
  is 25 MHz (`CLOCK_PERIOD` in `librelane/config.yaml`). A jumper takes `CLK`
  from a header pin or a parallel 50 Ω SMA coaxial jack instead, for a
  low-jitter external clock.
- **Safe defaults without firmware.** The four selects are pulled up to the
  die's I/O supply on the board and `RST_N` is pulled down, so the die sees
  every select high and reset asserted whenever the controller is unpowered,
  held in reset or faulted. #12's safe defaults then hold on the board too.
- **`RO_OUT`** goes to a timer input of the controller for frequency counting,
  and its buffered header branch also feeds a 50 Ω SMA coaxial jack for a
  bench frequency counter or oscilloscope.
- **`SPI_MISO`** is driven only by the selected block; the others release it.
- **Bench drive.** A series jumper on each controller-driven line lets the
  bench drive it instead of the controller. Each line has a series resistor and
  ESD protection where it leaves the board.
- **Spares.** Every signal pad the pad table has not assigned also gets a
  header pin, so a later assignment needs no new board.

## I/O voltage

Open item 2. The template does not fix its I/O supply. Its default pad library
and standard-cell library are rated "5 V or 3.3 V" (`docs/TEMPLATE-README.md`),
and the pads clamp to the I/O supply. The level is decided with the die (#2,
with each block's supply needs). The board is simplest at 3.3 V.

Board requirement, whichever level the die gets:

- The controller is 3.3 V and not 5 V tolerant. Every line between the
  controller and the die passes through a level-translator footprint rated for
  5 V, fitted with a bridge at 3.3 V.
- Direction: controller to die on `CLK`, `SPI_SCLK`, `SPI_MOSI` and the four
  selects; die to controller on `SPI_MISO`, `RO_OUT` and `READY`; `RST_N` from
  the controller, with the bench-drive jumper of the previous section.
- Headers sit at the die's I/O voltage and are labelled with it.

Who must answer: #2.

## Power

- **Die supply.** One on-board regulator makes the die supply: 3.3 V by
  default, 5 V by link, low noise and linear, with a switcher in front when the
  input is above 5 V. Provisional rating 500 mA, until the blocks publish their
  currents.
- **Supply pins.** The COB brings its eight supply pads out on separate pins
  and does not join them. With the template's default pad library the die
  shorts core and I/O supplies inside each pad (`src/chip_top.sv`), so the
  board joins `VDD_IO`, `PWR_AUX` and `VDD_CORE` pins at the regulator. If #2
  builds the die with separate domains, `VDD_CORE` gets its own regulator, and
  #10's pin map records the domain of each supply pin.
- **Board input.** 5 V from USB, or 6–12 V from a bench supply by link. USB
  alone runs the controller and the 3.3 V setting.
- **Bench supply for the die.** A jumper and a header swap the die supply to a
  bench source. It enters before the enable switch, so the controller still
  sequences the die. This is where a bench meter goes in series.
- **Current monitoring.** A high-side shunt monitor on each die supply net,
  read by the controller over I²C. #11 sets range and resolution from the
  blocks' supply currents; the target is 1 µA resolution. With one die supply
  net, the monitor sees the whole die and not one block.
- **Sequencing and reset.** The controller enables the die supply, waits for
  its power-good, then releases `RST_N`. The controller is always needed to
  power the die; unpowered, it leaves the die supply off and reset asserted.
- **Decoupling.** Bulk on the board; the COB already carries 1 µF per supply
  pad.
- **Test points** on each supply net and on ground.

## High-voltage program paths

Three paths. Each has its own screw-terminal connector and a parallel 50 Ω SMA
coaxial jack (rated ≥ 335 Vrms, well above the 20 V maximum) for shielded bench
SMU or scope cables, and none has a 0.1" header pin.

| Net | Role | Voltage and current today | Source |
|---|---|---|---|
| `VPP` | Antifuse program supply, driven by the board | about 8–16 V; maximum open | #9 thread, 2026-12-06; antifuse block bench-fixture note |
| `VPROG` | eFuse program supply (5 V island), driven by the board | 4.5–5.5 V at 11–26 mA | eFuse block simulation records |
| `PUMP_OUT` | Charge-pump output, monitored only | 7.97–8.49 V at 250 µA | charge-pump block README |

- **External source only.** Nothing on the board generates a program voltage.
  Each driven path has a series resistor, and the source sets a current limit.
  The values come from the blocks. The antifuse note's placeholder is 10 kΩ
  with the compliance open. The eFuse path needs about 30 mA, so its resistor
  is small.
- **Design maximum 20 V, provisional.** That is 16 V plus margin. Clearance and
  creepage on the board follow IPC-2221 for it, which gives well under a
  millimetre. The limit is the connector: its 0.4 mm pitch and its rating are
  Q2 below. #11 confirms the maximum with the blocks.
- **`PUMP_OUT` is never driven.** It goes to a monitor divider and a test
  point. The divider is sized for 5 µA at 10 V, well under the pump's 250 µA
  load rating; #11 confirms that load with the block.
- **Monitors.** Each path has a divided-down monitor into a controller analogue
  input and a test point for a bench meter.
- **Enable.** The driven paths are armed and disarmed by the controller (#12).
  Disarmed is the unpowered state.
- **Separation from the low-current paths.** Program connectors are on a
  different board edge from the triaxial connectors. No program trace runs on a
  layer next to the guarded bus, and a ground trace screens between. #10
  reports the mezzanine neighbours of each program pin and each bus line,
  because the COB's pitch is not ours to change.

### ESD protection for the bare high-voltage pads

Added 2026-12-06 in the #9 thread. `VPP` and `PUMP_OUT` are bare pads with no
on-die clamp. The open PDK has no characterised high-voltage ESD structure, and
an on-die junction that stays off at the program voltage clamps far above what
the die's 10.5–11 V junctions survive. The board provides the protection:

1. **Shorting switch.** A relay or low-leakage analogue switch holds `VPP` and
   `PUMP_OUT` at ground whenever the controller is not programming or
   measuring: at power-up, in reset, on a firmware fault and on USB
   disconnect. The shorted state is the unpowered state. In the same state the
   source input of each driven path is open, so a bench supply left connected
   cannot feed the short.
2. **Series resistor at the connector**, on the die side of the protection. It
   limits the current into the die's junctions when they break down near 11 V.
   Its value is chosen together with the program-path resistor above; one part
   may do both.
3. **Low-leakage TVS diode** from each of the two lines to ground at the board
   connector, with a standoff voltage just above the maximum program voltage.
   Its leakage at that voltage is stated in the leakage budget.
4. **Handling.** Once a die is on its COB assembly, the only exposed contacts
   are the mezzanine pins. Mate and unmate the COB only with the board
   unpowered and the shorting switch closed, on a grounded mat with a wrist
   strap. The board README (#11) carries this procedure. It applies equally to
   bare dies probed on the wafer.

On-die partial protection (a deep n-well diode on both pads) is tracked
separately and does not replace any of these.

## Low-current measurement bus

`F1`–`F4`, `S1`–`S4` and `GUARD` carry currents at the fA–pA scale.

- **Connector: 3-lug TRB vertical THT Virgin-PTFE triaxial PCB jack (`CBJ70`)
  mating over `0.3 m` 3-lug TRB cables to passive female-to-female `BJ78`
  3-lug PTFE triaxial bulkhead passthroughs (open item 4).** Each line needs its
  own driven guard conductor (`0 V` potential difference across the insulator)
  plus an outer grounded Faraday shield. On the test PCB (`board/board.kicad_pcb`),
  each of the nine lines (`F1`–`F4`, `S1`–`S4`, `GUARD`) terminates on a vertical
  through-hole **3-lug TRB Virgin-PTFE triaxial PCB jack**
  (`board:Triax_Trompeter_CBJ70`, `Cinch / Trompeter CBJ70` or pin-compatible
  equivalent, `J20`–`J28`) whose **center contact (pin 1)** carries the buried
  `In1.Cu` signal trace (`1` dogboned `J1` entry via, `0` via at `CBJ70`), whose
  **inner guard lug (pin 2)** is driven **strictly by that channel's isolated
  3-layer `SHIELD_<net>` rectangular coaxial guard tunnel** (`F.Cu` roof +
  `In1.Cu` sidewalls + `In2.Cu` floor + dual-wall stitching vias, never `GND`),
  and whose **outer bayonet shell (pin 3, 4 legs)** ties
  to `In1.Cu` `GND` outside the guarded keepout. Short `0.3 m` 3-lug TRB
  triaxial cables connect `J20`–`J28` inside the grounded Faraday dark box
  (TOJOIN `MS4345-C` or equivalent) directly to the passive female-to-female
  3-lug PTFE triaxial bulkhead passthroughs (`Trompeter BJ78` or pin-compatible
  equivalent in official `D3` `Ø12.85 +0.13/-0.05 mm` `+5.54 +0.10/-0.03 mm` flat anti-rotation cutouts)
  on the **Bare-Metal Modular Faraday Bulkhead Plate**
  (`board/fab/bulkhead/bulkhead-plate.{dxf,svg}`),
  preserving continuous 3-conductor triaxial shielding with zero bulkhead PCB
  dielectric in the fA signal path.
- **No controller pin on any of these nets.** Between the mezzanine pin and
  the `CBJ70` 3-lug triaxial PCB jack a line has only its buried `In1.Cu` trace, its
  3-layer coaxial guard tunnel and the connector center pad: no grounded bench SMA, no ESD
  device, no test point, no header.
- **Guarded routing.** Each guarded signal runs buried on `In1.Cu` inside a
  3-layer rectangular coaxial box (`F.Cu` solid top cover + `In1.Cu` sidewalls +
  `In2.Cu` solid bottom cover + dual-wall `SHIELD_<net>` stitching vias, `B.Cu`
  empty across the trunk), with bare-ENIG solder-mask openings around the `J1`
  entry via collar and `CBJ70` `Pad 1`/`Pad 2` collar. Keep-out for other
  signals and for power planes.
- **`GUARD`.** Whether the die's `GUARD` pad takes the instrument's guard or
  drives the shield itself is stated by the block that owns the bus. The board
  keeps all nine `SHIELD_<net>` driven guards isolated to their own `CBJ70`
  inner guard lug (`Pad 2`) so instruments at different guard potentials never
  cross-couple.
- **Risk.** The COB's plug and PCB carry every fA-scale current, and their
  leakage is unknown. If the floor with the COB fitted is not below the current
  to resolve, that measurement needs a bare die on a probe station.
- **Leakage budget.** The board path is the mezzanine receptacle, the board
  surface and the triaxial connector. The COB's plug and PCB are in series
  with it and are not ours to change. The smallest current to resolve comes
  from the blocks.

| Contribution | Owner | Value |
|---|---|---|
| Board surface and triaxial connector | this board | target: at most a tenth of the smallest current to resolve; measured, per line |
| Mezzanine plug and receptacle | wafer.space parts | not characterised by us; part of the floor measured with the COB fitted |
| COB PCB | wafer.space | same |
| TVS diodes on `VPP` and `PUMP_OUT` | this board | the chosen part's data-sheet leakage at its standoff voltage |

- **Floor with no die fitted.** With the COB unplugged the board path ends at
  the open receptacle. A source-measure unit on each triaxial connector then
  reads the board's own floor, line by line. The same reading with the COB
  fitted adds the COB path. Both are recorded before any die measurement.

## Bench headers

- Every die signal pad that is neither on the guarded bus nor on a program path
  has a pin on a 0.1" header: 44 today, the 11 control lines and 33 spares,
  and more if the pad table assigns further signals.
- Two-row headers put a ground pin opposite each signal pin.
- Silkscreen names are the pad table's net names. A spare is labelled with its
  mezzanine pin number until the pad table names it.
- Test points on each supply net, on ground and on each program path.
- Analog reference and bias lines on the antifuse/analog header (`IREF`,
  `VCLAMP`, and named external current/bias inputs when assigned) may carry a
  parallel 50 Ω SMA coaxial jack for shielded bench SMU drive.
- The guarded bus has no 0.1" header and no 2-conductor bench SMA connector
  (leakage; 3-lug TRB Virgin-PTFE triaxial PCB jacks `J20`–`J28` mating over
  3-lug TRB cables to passive `BJ78` 3-lug triaxial bulkhead passthroughs only).
  The program paths have no 0.1" header (voltage).

### Coaxial bench ports (50 Ω SMA)

Where bench instruments connect over shielded 50 Ω coaxial cable rather than
0.1" jumper leads or screw terminals, the board provides vertical 50 Ω SMA
coaxial jacks (`J30`–`J36`, outer shell on `GND`, rated ≥ 335 Vrms — well above
the 20 V provisional maximum) in parallel with the existing headers and program
terminals:

- **Clock and ring-oscillator readout (`J30` on `CLK_H`, `J31` on `RO_OUT_H`).**
  Placed on the header side of the 100 Ω series resistor and `PESD5V0S1BA` ESD
  diode so an external low-jitter clock source can drive `CLK_H` over 50 Ω coax
  and a bench frequency counter or oscilloscope can measure `RO_OUT_H` cleanly.
- **High-voltage program inputs and pump monitor (`J32` on `VPP_SRC`, `J33` on
  `VPROG_SRC`, `J34` on `PUMP_PROT`).** Placed in parallel with screw terminals
  `J3`–`J5`, behind the `K1`–`K3` changeover relays and die-side series
  resistors, for direct coaxial SMU and oscilloscope cabling without flying
  leads.
- **Analog reference and bias lines (`J35` on `IREF`, `J36` on `VCLAMP`).**
  Placed in parallel with the antifuse/analog header `J11` (and extended to any
  additional named external current/bias nets assigned in the pad table).
- **Never on the guarded bus.** Grounded 50 Ω bench SMA jacks are strictly
  excluded from `F1`–`F4`, `S1`–`S4`, and `GUARD`, which use only the 3-lug TRB
  Virgin-PTFE triaxial PCB jacks `J20`–`J28` (`CBJ70`: center = signal, inner
  lug = driven `SHIELD_<net>`, outer shell = `GND`).

## Environment

Open item 5. Whether the COB and the board must work over temperature is not
decided; the device-characterization structures want a measured temperature.

- **Question.** Over what range must a COB assembly on this board hold its
  ratings, and which measurements need points away from room temperature?
- **Who must answer.** The measurement plan for the device-characterization
  structures (the range wanted) and wafer.space (the range the assembly's
  board, wire bonds and connector are rated for).
- **Either way.** A position for a temperature sensor next to the COB
  connector, read by the controller. Sensor, connectors and board material are
  chosen in #11 once the range is known.

## Open item 1: bonding of the bare high-voltage pads

This bears on the die before the 2026-12-16 submission, so it is settled first.

- **Why the pads are bare.** The template's pad cells clamp to the I/O supply
  and are rated to 5.5 V; the clamp holds a pad near `DVDD` + 1 V. `VPP` needs
  about 8–16 V, and the 10 V-device pump's `PUMP_OUT` sits at about 8.0–8.5 V.
  Both need bare pads.
- **Finding of 2026-12-06** (die owner, #9 thread): COB compatibility is
  checked by pad openings only. Checked against the precheck source at
  `2b68a0be44a2`: with `--cob`, `KLayout.CheckPadMask` is inserted after
  `KLayout.CheckSize`, which still runs. The pad check requires pad openings
  on layer 37/0 (`Pad`) at every position of the slot's golden mask. It does
  not inspect what is under an opening, and its comment says "Additional pad
  openings, e.g. in the center of the die, are fine."
- **Conclusion so far.** A bare bond pad at the template's position for `VPP`
  or `PUMP_OUT`, with the same opening, should pass the COB check and be bonded
  like any other pad. The pinned COB repository publishes no rule on pad
  types: it says traces, signal types and net assignments are user-definable,
  and that bonding is matched pad for pad around the padframe.
- **Die side, not this board.** The full die is run through the precheck in
  COB mode with the bare pads in place (#2).
- **Board side.** Q2 and Q3 below.
- **Outreach status: not yet sent - operator action required.**

## Open items

| # | Item | Status | Decision or question | Who must answer |
|---|---|---|---|---|
| 1 | Bonding of bare high-voltage pads | Open | Q1 below; finding in the previous section | wafer.space |
| 2 | I/O voltage and level translation | Open | Which I/O supply the die is built for. Board: 3.3 V by default, 5 V capable | #2 with the blocks |
| 3 | Controller alone or Pi as well; which controller | Decided | Teensy 4.1 alone, socketed. Pi over USB or UART. No HAT outline, no 40-pin header | review of this document |
| 4 | Connector for the guarded low-current bus | Decided | 3-lug TRB vertical THT Virgin-PTFE triaxial PCB jacks on test PCB (`J20`–`J28`, `board:Triax_Trompeter_CBJ70`: `Pad 1 = <net>`, `Pad 2 = SHIELD_<net>`, `Pad 3 = GND`) connected via `0.3 m` 3-lug TRB cables to passive female-to-female `BJ78` 3-lug PTFE triaxial bulkhead passthroughs (`D3` cutouts) on the bare-metal bulkhead plate (`board/fab/bulkhead/bulkhead-plate.{dxf,svg}`) | architecture update |
| 5 | Operating temperature range | Open | Q4 below | measurement plan; wafer.space |

Other open inputs: the maximum program voltage, series resistor and current
limit for `VPP` (antifuse block); the monitor load on the pump (charge-pump
block); the supply currents (every block); the smallest current to resolve (the
blocks that own the bus and the bit-line sense).

## Questions for wafer.space

Outreach status for every question: **not yet sent - operator action required**.
No dated outreach record exists in this repository or in the #9 thread as of
2026-12-06. Sending the questions is an operator action; this document records
that none has been sent.

| # | Question | Why it matters | Needed by |
|---|---|---|---|
| Q1 | Are bare `VPP` / `PUMP_OUT` pads at the template positions bonded in the 74-pad COB bond ring? | The die with these pads is submitted on 2026-12-16 | the GDS submission |
| Q2 | What is the voltage rating of the 70-pin mezzanine connector, C19089236 with C19089262? | `VPP` at up to about 16 V passes through it at 0.4 mm pitch | the layout freeze (#11) |
| Q3 | What trace spacing does the COB board keep around a pad, at the maximum program voltage? | The program paths pass through the COB board | the layout freeze (#11) |
| Q4 | Over what temperature range is the COB assembly rated? | Open item 5 | part selection (#11) |

## Follow-on issues

- #10 pin map: die pad to mezzanine pin to board net.
- #11 schematic, layout, fabrication outputs and board README.
- #12 controller firmware and Python host library.

## Out of scope

Any change to the die.
