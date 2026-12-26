# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-26T16:26:08Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#124**: Verify numbered channel-1 SCPI SMU addressing on the instrument (follow-up to #117 / #119) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#174**: Use the shared KiCad parser in the 3D hardware browser
- **#175**: Share the In1.Cu ground-plane contour tracer between the motherboard and cal_cob
- **#176**: Remove ten unused imports and the unused SmuDialect alias
- **#177**: Share the simulated DVDD and VDD voltage calculation

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#178**: refactor: remove unused imports and the unused SmuDialect alias
- **#179**: refactor(board): read 3D browser boards through the shared KiCad parser
- **#180**: refactor(safety): share the simulated DVDD and VDD voltage calculation

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#166**: fix(board): make the motherboard 3.3 V only and move its power capacitors to the pins

## Proposed

Issues carrying `loom:curated`.

_None._

## Proposed (Architect / Hermit)

- **#144**: Remove the unused Teensy compatibility aliases left by the STM32 port: teensy_io.h, the teensy make target and TEENSY_PART *(hermit)*
- **#152**: Remove the three half-size slot variants inherited from the template, which the current macros cannot fit *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 0 |
| Important | 1 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 1 |
| PRs awaiting review | 3 |
| Approved PRs awaiting merge | 1 |
| Curated | 0 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
