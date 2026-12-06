# gf180-ws-run3 — agent instructions

The shared die for the wafer.space GF180MCU Run 3 shuttle: one full `1x1` slot
(die 3932 × 5122 µm, core 3048 × 4238 µm, 72 pads) on the wafer.space project
template. GDS is due **2026-12-16**; we submit it.

- **Assemble, don't design.** Blocks are designed in their own repositories
  and arrive here as pinned macros (GDS, LEF, netlist, and the commit they came
  from). A fix to a block goes to that block's repository, never into a copy
  here. The top level, pad assignment, routing and die checks are this
  repository's work.
- **Priority decides space and pads.** In order: (1) the antifuse experiment
  (`gf180-antifuse`, plus `gf180-current-adc` if ready), (2) `gf180-cryo-char`
  and `gf180-rf-char`, (3) `gf180-charge-pump` only if room remains, (4)
  `gf180-efuse-otp`. A lower item is cut before a higher one is shrunk. Pads,
  not core area, are the likeliest limit: keep a pad table that assigns every
  one of the 72 and names its owner.
- **`main` always holds a precheck-clean die.** Every integration PR re-runs
  the wafer.space precheck on the whole die and commits the log. A block that
  is not clean at its pinned commit is not integrated. Do not waive a
  precheck finding; cut the block or fix it upstream.
- **Keep the template's frame.** Do not change the pad count or the power and
  ground pads (default bonding and breakout PCB); signal pads may be retyped,
  as the template allows. Record the template commit and PDK commit you build
  against, and change them only on purpose.
- **Heavy runs go to the Spot pool**, not operator Macs: precheck, full-die
  DRC and LVS.
- **Content stays generic.** Describe each block by what it measures. No
  application framing, no references to private repositories, and no person
  named as a requester or user.

## Harness bootstrap

`gf180-cryo-char` has already brought this template through precheck with a
populated full-slot die (`flow/shuttle-stream/`, `layout/build/records/`).
Start from its assembly and precheck flow rather than writing a new one, and
record what was taken and at which commit.
