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
   (`gf180-antifuse#781`), the eFuse read node, and a divided pump-output
   monitor. **Cost:** every branch added to the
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
3. **RF access without ring pads (deferred).** rf-char's RF structures would
   be probed on the wafer through ground-signal-ground pads inside the core,
   taking core area but no ring positions. rf-char is deferred to a later run
   (operator, 2026-12-06); its area goes to cryo-char.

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

| Region | x | y | Size | Area | Notes |
|---|---|---|---|---|---|
| cryo-char | 0–3048 | 1434–4234 | 3048 × 2800 | 8.53 mm² | Along the north edge, next to its measurement pads. Holds its current 2887 × 2760 µm block without compaction. |
| antifuse | 1748–3048 | 0–1434 | 1300 × 1434 | 1.86 mm² | South-east, beside its east supply pads and the south serial pads. Includes the reserved site for gf180-current-adc. |
| charge pump, if placed | 848–1748 | 0–1100 | 900 × 1100 | 0.99 mm² | Its routed high-voltage macro is 831 × 1014 µm. Beside the antifuse, which it could supply on die. |
| eFuse, if placed | 0–848 | 0–1100 | 848 × 1100 | 0.93 mm² | South-west corner. |
| select register and routing | 0–1748 | 1100–1434 | 1748 × 334 | 0.58 mm² | The die-level select register (#7), and the channel for the south blocks' measurement-bus taps to reach cryo-char's bus. |

The measurement bus runs from the north pads across the cryo-char region. The
south blocks that join it keep their bus taps on their north side, facing the
routing channel.

## Open, for the block repositories

- Each block: confirm its macro outline and pad needs, or say what it needs instead.
- cryo-char: whether its structures fit 3048 × 1800, and the bus-loading bounds with the other branches added.
- antifuse: Region I only or the full 32 × 32 (sets two pads); the bare high-voltage pad and its precheck status.
- rf-char: deferred to a later run (operator, 2026-12-06); not on this die.
