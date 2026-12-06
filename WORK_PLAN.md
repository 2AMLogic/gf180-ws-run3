# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-06T17:08:23Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#2**: Assemble the shared Run 3 die: template precheck, floorplan and pad table, integrate blocks in priority order

## Important

`loom:important`; taken before unlabelled work.

- **#3**: Integrate the device characterization structures (cryo-char) into the shared die *(held)*
- **#17**: Shared on-die instruments: frequency counter, CBCM drive, current measurement
- **#19**: Reconcile the documented pad count (72) with the template ring (74) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#2**: Assemble the shared Run 3 die: template precheck, floorplan and pad table, integrate blocks in priority order
- **#12**: Test board: controller firmware and Python host library for USB control of the die

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#11**: Test board: KiCad project and schematic, wired from the pin map
- **#17**: Shared on-die instruments: frequency counter, CBCM drive, current measurement

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#2**: Assemble the shared Run 3 die: template precheck, floorplan and pad table, integrate blocks in priority order *(curated)*
- **#7**: Die-level select register: serial bus to cryo-char's parallel selection inputs *(curated)* *(held)*
- **#9**: Test board for the chip-on-board assemblies: requirements and architecture (USB control, bench headers) *(curated)* *(held)*
- **#10**: Test board: generated pin map from die pads to COB mezzanine pins to board nets *(curated)* *(held)*
- **#11**: Test board: KiCad project and schematic, wired from the pin map *(curated)*
- **#12**: Test board: controller firmware and Python host library for USB control of the die *(curated)*
- **#13**: Run the wafer.space precheck in COB mode (--cob) so the pad-opening check gates every die *(curated)* *(held)*
- **#14**: Optional: deep n-well diode on the bare VPP and PUMP_OUT pads (negative-strike protection) *(curated)* *(held)*
- **#17**: Shared on-die instruments: frequency counter, CBCM drive, current measurement *(curated)*
- **#19**: Reconcile the documented pad count (72) with the template ring (74) *(curated)* *(held)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 2 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 3 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 10 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
