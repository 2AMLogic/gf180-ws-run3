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

## Choosing experiments by learning per area and pad

Operator direction, 2026-12-06: cryo-char and rf-char are both collections of
experiments, so the die is filled by the learning each experiment returns for
the area and pads it takes, not by block. The run's purpose is silicon data on
device-physics questions that block practical designs; reproducing an earlier
tile is not itself a goal.

[`experiments.csv`](experiments.csv) lists every candidate across the blocks,
with its area, ring pads, prerequisites (dummies travel with their structure;
specimens need the selection bus) and four **proposed** scores:

- `decides` (0–3): how directly the result changes a design decision that is
  guessed today.
- `novel` (0–3): how unavailable the data is from foundry models or public
  measurements. Cryogenic, high-voltage RF and defect-density data score high.
- `power` (0–3): whether this die's replication can answer the question.
- `ready` (0–1): probability the experiment is clean at the 2026-12-13 freeze.

[`optimize.py`](optimize.py) picks the set with the most `(decides + novel +
power) × ready` within 85% of the core and the 56 signal pads. It does
arithmetic only; the scores are where the argument belongs, and each block
owns its rows.

What the first pass shows, with proposed scores and estimated areas:

- **cryo-char's specimens are cheap.** All eleven banks together are
  0.53 mm²; they top the learning-per-area ranking and are always chosen.
  What costs area is the infrastructure around them, entered as an estimated
  2.0 mm² until cryo-char breaks it down. Sizing that infrastructure to the
  specimens is the largest saving on that side.
- **rf-char's cost is probe pads.** Each frame carries six probe pads at the
  proposed 100 µm pitch, so area scales with frames, not devices. The levers
  are a finer probe pitch if the probe card allows it, de-embedding dummies
  shared per frame type rather than per device, and the frame count.
- **Pads no longer bind** once the shared buses are in place (about 21 of 56
  used in the chosen set). Area does.
- The chosen set at the full budget (10.98 mm²): every cryo-char experiment, its
  infrastructure, the antifuse core, the select register, rf-char's cut-10
  base set plus two small add-ons, and the charge pump. It leaves rf-char's
  6 V RF transistors (`rf-hv`) out by a small margin; that row's scores and
  the pump's deserve a second look before anything is cut on this basis.

Re-run after any row changes: `python3 floorplan/optimize.py [area_mm2]`.

## Open, for the block repositories

- Each block: confirm its macro outline and pad needs, or say what it needs instead.
- cryo-char: whether its structures fit 3048 × 1800, and the bus-loading bounds with the other branches added.
- antifuse: Region I only or the full 32 × 32 (sets two pads); the bare high-voltage pad and its precheck status.
- rf-char: own its rows in `experiments.csv`: finer groups than the cut table, real frame areas from #3, and the probe-pitch and shared-dummy options.
- cryo-char: own its rows: break `cc-infra` down, and say how small it can be for the specimens kept.
