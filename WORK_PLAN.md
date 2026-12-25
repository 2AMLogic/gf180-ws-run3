# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-25T11:15:35Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#124**: Verify numbered channel-1 SCPI SMU addressing on the instrument (follow-up to #117 / #119) *(held)*
- **#132**: Make the host sweep runner enforce and express the frozen 0 to 3.3 V measurement envelope

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#132**: Make the host sweep runner enforce and express the frozen 0 to 3.3 V measurement envelope
- **#133**: Run the simulation and equivalence tests that CI can silently skip
- **#134**: Record the MOSFET model-card comparison the silicon plan requires before any verdict

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#136**: Collapse the identical macros_3v3.yaml and macros_5v.yaml and delete the unused SRAM PDN scripts

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#138**: chore: collapse duplicate macro config and delete unused SRAM PDN scripts — closes #136

## Proposed

Issues carrying `loom:curated`.

- **#132**: Make the host sweep runner enforce and express the frozen 0 to 3.3 V measurement envelope *(curated)*
- **#133**: Run the simulation and equivalence tests that CI can silently skip *(curated)*
- **#134**: Record the MOSFET model-card comparison the silicon plan requires before any verdict *(curated)*

## Proposed (Architect / Hermit)

- **#140**: Share one copy of the PCB geometry helpers and JLCPCB rotation table, whose two copies have drifted *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 0 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 3 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 3 |
| Architect / Hermit proposals | 1 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
