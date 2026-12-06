# Initial floorplan and pad table (proposed, 2026-12-06)

A first block-out of the shared Run 3 die, to be corrected by each block as its
macro and pad needs firm up. Nothing here is drawn yet. Template slot `1x1`:
die 3932 × 5122 µm, core 3048 × 4234 µm after grid snapping, 74 pad positions of
which 18 are fixed power and ground. [`pads.csv`](pads.csv) assigns every one.

## Pads are the limit, so the die shares three subsystems

Each block asking for its own pads would need more than the 56 signal
positions. Three shared subsystems bring the total to 28, leaving 28 spare.

1. **One measurement bus.** The guarded force/sense bus `gf180-cryo-char`
   already designs (F1–F4, S1–S4, GUARD on the north edge, selected by a
   10-bit code) is the die's only low-current DC access. Other blocks' DC test
   points join it as extra selection codes behind their own isolation switch:
   the antifuse bit-line test path and calibration resistors
   (`gf180-antifuse#781`), the rf-char defect-density arrays, the eFuse read
   node, and a divided pump-output monitor. **Cost:** every branch added to the
   bus adds switch leakage and capacitance to cryo-char's floor. Each joining
   branch must be off and guarded when not selected, and cryo-char's
   selection-readout bounds must be recomputed with every branch in place.
2. **One serial control bus.** `SPI_SCLK`, `SPI_MOSI` and `SPI_MISO` are
   shared, with one chip-select pad per block (antifuse, eFuse, and one for
   the pump and current converter). `CLK` and `RST_N` are the template's
   pads, shared by every digital block. A block tri-states `MISO` unless
   selected. Separate selects avoid a new die-level register file.

   **cryo-char's selection is driven on die** (operator suggestion,
   2026-12-06). A small select register on the serial bus, with its own
   select pad `CS_N_SEL`, drives cryo-char's existing parallel inputs
   (`ADDR[0:9]`, `MEAS_EN`, `RO_EN`) inside the die. cryo-char's selection
   logic is unchanged; its 12 input pads become spare. The register is its
   own block rather than part of the antifuse controller, so a fault in the
   antifuse logic cannot lock out cryo-char. Requirements: all 12 outputs
   update together when the frame commits, the reset value is all zeros
   (code 0 opens every branch), and the register can be read back on `MISO`.
   `RO_OUT` and `READY` stay on pads.
3. **RF access without ring pads.** rf-char's RF structures are probed on
   the wafer through ground-signal-ground pads inside the core, so they take
   core area but no ring positions.

What cannot share: the antifuse **high-voltage** supplies (`VPP`, about
9.5–10 V, and the `VDDH` rails). The template's analog pad clamps to `DVDD`,
which a program voltage would forward-bias, so `VPP` and the pump output need
a bare pad. Whether the wafer.space precheck accepts a pad type outside the
template's set is **open**. If Region I only is built, `VDDH_II` and `VDDH_III`
are freed.

## Pad budget

| Owner | Pads | Positions |
|---|---|---|
| Template power and ground | 18 | fixed |
| Shared clock, reset, serial bus, select register | 6 | south |
| Shared measurement bus | 9 | north (cryo-char's existing assignment) |
| cryo-char outputs | 2 | south (`RO_OUT`, `READY`) |
| antifuse | 7 | 1 select (south), 6 supplies and biases (east) |
| eFuse, if placed | 2 | 1 select, 1 program rail |
| charge pump and current converter, if placed | 2 | 1 select, 1 output monitor |
| Spare | 28 | south 5, east 4, north 7, west 12 |

The 12 west input positions freed from cryo-char are the reserve. Use them
for direct access that makes the die easier to debug (for example a bypass for
the select register), or give them to a block that needs more pads.

## Core regions

Core coordinates in µm, origin at the core's lower-left corner.

**Provisional until rf-char's structure list exists** (operator, 2026-12-06:
rf-char is prioritized, and the die is floorplanned once its needs are known).
The regions below are placeholders; rf-char's area, probe-pad count and any
ring-pad needs set them.

| Region | x | y | Size | Area | Notes |
|---|---|---|---|---|---|
| cryo-char | 0–3048 | 2434–4234 | 3048 × 1800 | 5.49 mm² | Along the north edge, next to its measurement pads. Its current block uses a 2887 × 2760 µm region about half open; this asks it to compact or shed structures. |
| rf-char | 0–1748 | 0–2434 | 1748 × 2434 | 4.25 mm² | West and south-west; on-wafer probe pads inside its region. |
| antifuse | 1748–3048 | 0–1400 | 1300 × 1400 | 1.82 mm² | South-east, beside its east supply pads and the south serial pads. Includes the reserved site for gf180-current-adc. |
| charge pump, if placed | 2198–3048 | 1400–2434 | 850 × 1034 | 0.88 mm² | Its routed high-voltage macro is 831 × 1014 µm. Next to the antifuse, which it could supply on die. Returned to rf-char or cryo-char if not placed. |
| eFuse, if placed | 1748–2198 | 1400–2434 | 450 × 1034 | 0.47 mm² | Returned to rf-char if not placed. |

The measurement bus runs from the north pads across the cryo-char region; the
blocks that join it should keep their bus taps on their north side.

## Trading area between rf-char and cryo-char

Operator direction, 2026-12-06: when the two characterization blocks compete
for area, **rf-char wins**. The run's purpose is as much silicon data as
possible on the device-physics questions that block practical designs, so a
structure earns its place by the design question it answers, not by
reproducing an earlier tile. cryo-char keeps the structures that answer such
questions and sheds the rest; it is a port of a published example, already
DRC- and LVS-clean, and is not bound to the original's layout or pins.

Budget, from rf-char's cut table (`gf180-rf-char` `spec/0003-die-plan.md`,
proposed estimates) with each region sized at 85% fill, after the antifuse
(1.86 mm² including the converter site) and the select register and routing
(about 0.5 mm²):

| rf-char cut | rf-char structures | rf-char region | Left for cryo-char | Charge pump (0.99 mm²) |
|---|---|---|---|---|
| 6 | 8.56 mm² | about 10.1 mm² | about 0.4 mm² | no |
| 7 | 7.04 mm² | about 8.3 mm² | about 2.2 mm² | no |
| 8 | 6.50 mm² | about 7.6 mm² | about 2.9 mm² | no, unless cryo-char compacts well |
| 9 | 4.62 mm² | about 5.4 mm² | about 5.1 mm² | yes |

**Proposed: rf-char at cut 8** (46 RF frames with their dummies, the defect
arrays at one site), leaving cryo-char about 2.9 mm². cryo-char's present
block holds about 4 mm² of content in a half-open 8 mm² region, so it keeps
most of its content only with compaction, and its least valuable structures
go first. The charge pump is in only if that leaves room. The eFuse is out of
this budget. rf-char's numbers are estimates until its harness (`gf180-rf-char#3`)
measures real frame areas, so this is re-checked when that lands, and set
by 2026-12-08 so both blocks can lay out before the 2026-12-13 freeze.

The shared measurement bus serves both blocks: rf-char's DC defect arrays are
read through it.

## Open, for the block repositories

- Each block: confirm its macro outline and pad needs, or say what it needs instead.
- cryo-char: whether its structures fit 3048 × 1800, and the bus-loading bounds with the other branches added.
- antifuse: Region I only or the full 32 × 32 (sets two pads); the bare high-voltage pad and its precheck status.
- rf-char: probe-pad pitch, and confirm cut 8 or name the cut it needs.
- cryo-char: a cut order ranked by the design question each structure answers, with areas, like rf-char's.
