# gf180-ws-run3 — agent instructions

Slot A is frozen at `Release A.5` for the wafer.space GF180MCU Run 3 shuttle.
[`layout/die.json`](layout/die.json) pins `chip_top.gds` as the die of record.

Focus current work on the [test fixture](board/README.md),
[controller firmware](firmware/README.md) and [`wsboard` host library](host/README.md).
Follow the [measurement plan](docs/scientific-goals.md) to qualify the fixture
on `cal_cob` before measuring returned `Release A.5` chip-on-board assemblies.

Slot B is archived as `Release B.0`. The [README](README.md) says it was
omitted from the Run 3 submission for lack of space. The
[ruling on #4](https://github.com/2AMLogic/gf180-ws-run3/issues/4#issuecomment-7900624126)
records both GDS uploads. Whether Slot B is being fabricated in Run 3 remains open.

**Content stays generic.** Describe each block by what it measures. No
application framing, no references to private repositories, and no person
named as a requester or user.

## Integration rules for future die changes only

Slots A and B are pin-compatible full `1x1` designs on the wafer.space template.
Each die measures 3932 × 5122 µm with a 3048 × 4238 µm core and the same
74-pad ring.

- **Assemble, don't design.** Blocks are designed in their own repositories
  and arrive here as pinned macros (GDS, LEF, netlist, and the commit they came
  from). A fix to a block goes to that block's repository, never into a copy
  here. The top level, pad assignment, routing and die checks are this
  repository's work.
- **Priority decides space and pads.** In order: (1) the antifuse experiment
  (`gf180-antifuse`, plus `gf180-current-adc` if ready), (2) `gf180-cryo-char`
  (Slot A), `gf180-rf-char` (both slots), and the yield/Pelgrom/PDN block
  (Slot B candidate), (3) `gf180-charge-pump` only if room remains, (4)
  `gf180-efuse-otp` (`64b` Slot A / `256b` Slot B, if room remains), (5) the
  NIST SP 800-90B `TRNG` (Slot A candidate, if room remains), plus zero-core-area
  padring-corner artworks (`gf180-chip-art`). A lower item is cut before a
  higher one is shrunk. Pads,
  not core area, are the likeliest limit: keep a pad table that assigns every
  one of the 74 and names its owner.
- **The ring has 74 pads: 56 signal and 18 power and ground.**
  `librelane/slots/slot_1x1.yaml` lists them, 17 south, 20 east, 17 north and
  20 west, and the chip-on-board bond map has the same 74. The `NUM_*_PADS`
  defines in `src/slot_defines.svh` sum to 72 only because they leave out the
  clock and reset pads, which `src/chip_top.sv` instantiates separately. Count
  the ring, not the defines.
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

### Harness bootstrap

`gf180-cryo-char` has already brought this template through precheck with a
populated full-slot die (`flow/shuttle-stream/`, `layout/build/records/`).
Start from its assembly and precheck flow rather than writing a new one, and
record what was taken and at which commit.

## Direction

Where this project is going, and what is next, is in [`ROADMAP.md`](ROADMAP.md).
Read it before proposing or planning work. `WORK_PLAN.md` is a generated
snapshot of the tracker, not direction.

<!-- BEGIN LOOM ORCHESTRATION -->
This repository uses [Loom](https://github.com/2AMLogic/loom) for AI-powered development orchestration — see the Loom repository for the full guide (roles, labels, worktrees, configuration). When installed, Loom also writes a locally-substituted copy of that guide to `.loom/CLAUDE.md`.

Work is coordinated through `loom:` labels on issues and pull requests, and the same roles run either under `loom-daemon` or by hand in an attended session — daemon mode is optional. Create the labels once with `.loom/scripts/sync-labels.sh` (an install ships `.github/labels.yml` but does not create the labels on the forge). A pull request ready for review carries `loom:review-requested`; Judge reviews it and applies `loom:pr` (approved) or `loom:changes-requested`; Doctor fixes a `loom:changes-requested` pull request and returns it to `loom:review-requested`. Only a `loom:pr` pull request gets merged, and always via this repo's merge script (`.loom/scripts/merge-pr.sh`) — never a raw forge merge command such as `gh pr merge`. Full state machine: `.loom/docs/label-state-machine.md`.
<!-- END LOOM ORCHESTRATION -->

<!-- BEGIN REPO-SKILLS -->
This repository has [Repo Skills](https://github.com/2AMLogic/repo) v0.29.20 installed —
general repository hygiene and environment commands invoked as `/repo:<command>`. Run
`/repo:help` for the command list, or see `.claude/skills/repo/SKILL.md` for the full
guide. Hygiene commands apply safe, reversible fixes by default and report each
change; run with `--ask` to review first, and `--prune` to allow irreversible
removals. Managed by `install.sh` — edit outside the markers only.
<!-- END REPO-SKILLS -->
