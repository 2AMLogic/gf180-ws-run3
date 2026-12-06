# Initial floorplan and pad table (proposed, 2026-12-06)

A first block-out of the shared Run 3 die, to be corrected by each block as its
macro and pad needs firm up. Nothing here is drawn yet. Template slot `1x1`:
die 3932 × 5122 µm, core 3048 × 4238 µm (`CORE_AREA` in
`librelane/slots/slot_1x1.yaml`), 74 pad positions of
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
3. **RF measured on die, not probed** (operator, 2026-12-06). There is no
   probe station: rf-char's experiments are instrumented on the die
   (capacitance by charge-based measurement, transistor fT from DC gm and
   measured Cgg, inductors and lines in oscillators, coupling with on-die
   aggressors and detectors). They read out as counts over the serial bus and
   DC through the measurement bus, so they need no ring pads and no probe pads,
   and every packaged die can be measured, including cold.

What cannot share: the antifuse **high-voltage** supplies (`VPP`, about
8–16 V with a design maximum of 20 V, provisional, and the `VDDH` rails; the
pump's 10 V-device output sits at about 8.0–8.5 V, see
[`docs/board/requirements.md`](../docs/board/requirements.md)). The template's analog pad clamps to `DVDD`,
which a program voltage would forward-bias, so `VPP` and the pump output need
a bare pad. Operator decision (2026-12-06): keep all 74 template pad positions
and their pad openings (layer 37/0), and the power and ground pads, exactly as
the template places them, so the chip-on-board check still passes (precheck in
COB mode, #13). Only `VPP` (east 3) and `PUMP_OUT` (east 12) change: their
template cells are replaced by bare high-voltage bond pads with the same
footprint and opening, no clamp or ESD devices, routed straight to the
antifuse program node and the pump output. The bare pads have no ESD
protection; the test board (#9) handles that at the bench. If Region I only is
built, `VDDH_II` and `VDDH_III` are freed.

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
The regions below are placeholders; rf-char's instrumented structure list sets them.

| Region | x | y | Size | Area | Notes |
|---|---|---|---|---|---|
| cryo-char | 0–3048 | 3238–4238 | 3048 × 1000 | 3.05 mm² | Along the north edge, next to its measurement pads. Sized to the optimizer's 2.53 mm² (specimens 0.53 plus estimated infrastructure 2.0) with margin. Its current block uses a 2887 × 2760 µm region about half open; this asks it to compact or shed structures. |
| rf-char | 0–1748 | 0–2100 | 1748 × 2100 | 3.67 mm² | West and south-west. Holds the cut-10 base set (3.58 mm²). |
| antifuse | 1748–3048 | 0–1400 | 1300 × 1400 | 1.82 mm² | South-east, beside its east supply pads and the south serial pads. Includes the reserved site for gf180-current-adc. |
| charge pump, if placed | 2198–3048 | 1400–2434 | 850 × 1034 | 0.88 mm² | Its routed high-voltage macro is 831 × 1014 µm. Next to the antifuse, which it could supply on die. Returned to rf-char or cryo-char if not placed. |
| eFuse, if placed | 1748–2198 | 1400–2434 | 450 × 1034 | 0.47 mm² | Returned to rf-char if not placed. |
| select register (#7) | 1748–2398 | 2434–3238 | 650 × 804 | 0.52 mm² | Its own block, sized from `sel-reg` (0.50 mm²) with its routing channel. |
| shared instruments (#17) | 2398–3048 | 2434–3238 | 650 × 804 | 0.52 mm² | Placeholder for the frequency counter, charge-based capacitance drive and current measurement; #17 sizes it. |
| **Reserve** | 0–1748 | 2100–3238 | 1748 × 1138 | 1.99 mm² | Left unassigned: the measurement bus, power straps and routing between blocks. |

The assigned regions total 10.93 mm² of the 12.92 mm² core (84.6%). The
reserve is 15.4%, matching the 15% that `optimize.py` holds back (`FILL`).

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
power) × ready` within 85% of the core and the 51 signal pads that are not already taken by
the five always-present shared pads (`CLK`, `RST_N`, `SPI_SCLK`, `SPI_MOSI`,
`SPI_MISO`). It does
arithmetic only; the scores are where the argument belongs, and each block
owns its rows.

What the first pass shows, with proposed scores and estimated areas:

- **cryo-char's specimens are cheap.** All seven banks together are
  0.53 mm²; they top the learning-per-area ranking and are always chosen.
  What costs area is the infrastructure around them, entered as an estimated
  2.0 mm² until cryo-char breaks it down. Sizing that infrastructure to the
  specimens is the largest saving on that side.
- **rf-char's rows are out of date.** They come from a probe-frame plan
  where six probe pads per frame dominated the area. With on-die
  instrumentation those pads go, so rf-char's area should fall well below
  these numbers; its rows are replaced once its revised spec lands.
- **Pads no longer bind** once the shared buses are in place (21 of 51 used in
  the chosen set, 26 of 56 with the shared pads). Area does.
- The unconstrained chosen set at the full budget (10.98 mm²): every
  cryo-char experiment, its infrastructure, the antifuse core, the select
  register, rf-char's cut-10 base set plus two small add-ons, and the charge
  pump. It leaves seven rf-char rows out, including the 6 V RF transistors
  (`rf-hv`).
- **The optimizer is advisory; `CLAUDE.md` owns the priority order.** The
  script encodes area, pads and prerequisites only. `CLAUDE.md` says the charge
  pump (priority 3) is placed only if room remains after rf-char (priority 2),
  and that a lower item is cut before a higher one is shrunk. Measured with
  `cp-hv` removed, as that rule would have it: the same value (75.3), 10.77
  mm², and `rf-sub` recovered (six rf-char rows cut instead of seven). So the
  pump's place in the chosen set is not a recommendation to place it. The
  scores of `rf-hv` and the pump deserve a second look before anything is cut
  on this basis; any change to the priority order is made in `CLAUDE.md`, not
  here.

Re-run after any row changes: `python3 floorplan/optimize.py [area_mm2]`.

### Every block is instrumented experiments, and the die will be full

Operator, 2026-12-06: the antifuse follows the same pattern as cryo-char and
rf-char, so the question is not what fits but how to spend all of the area.
Two consequences:

- **Shared instruments, designed once.** A frequency counter, the
  charge-based capacitance drive and current measurement serve every block
  (#17), alongside the select register (#7) and the measurement bus. Blocks
  keep their structures and their on-die references; they do not each build
  an instrument.
- **Scalable experiments fill the remainder.** Some experiments gain from
  replication: breakdown-time and resistance distributions in the antifuse,
  device mismatch, defect density. Each block marks those, and at the freeze
  they grow or shrink to absorb whatever area is left, so the final cut
  changes replica counts rather than removing experiments.

## Open, for the block repositories

- Each block: confirm its macro outline and pad needs, or say what it needs instead.
- cryo-char: whether its structures fit 3048 × 1800, and the bus-loading bounds with the other branches added.
- antifuse: replace `af-core` with its experiments (gf180-antifuse#779), marking which scale; Region I only or the full 32 × 32 (sets two pads).
- rf-char: own its rows in `experiments.csv` for the instrumented design: each structure with its method, on-die reference, readout path and area.
- cryo-char: own its rows: break `cc-infra` down, and say how small it can be for the specimens kept.
