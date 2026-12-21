# Roadmap

This repository assembles the full `1x1` die for the wafer.space GF180MCU Run 3
shuttle from blocks designed in their own repositories, and carries the
chip-on-board test fixture, controller firmware and `wsboard` host library that
will measure it. The die is frozen at
[`Release A.5`](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/A.5);
what the project now drives toward is the measurement campaign in
[`docs/scientific-goals.md`](docs/scientific-goals.md): qualify the fixture on
the `cal_cob` surrogate before silicon returns, then run the unattended sweeps
that answer research questions `Q1`, `Q2`, `Q5`, `Q6` and `Q7` on returned
`Release A.5` chip-on-board assemblies, and publish the measured tables and
model-correlation plots in this repository.

Status as of 2026-12-21, `main` @ `d6363eb`. This file orders the work. It is
not the evidence: the die of record is [`layout/die.json`](layout/die.json) and
the release tags, the experiment plan is
[`docs/scientific-goals.md`](docs/scientific-goals.md), the fixture record is
[`board/README.md`](board/README.md), and the sign-off records are
[`docs/silicon-assurance-audit.md`](docs/silicon-assurance-audit.md),
[`docs/analog-and-gls-signoff.md`](docs/analog-and-gls-signoff.md) and
[`docs/formal-verification.md`](docs/formal-verification.md).
`WORK_PLAN.md` is a generated snapshot of the tracker, not direction.

## Where it stands

Done and evidenced on `main`:

- **The die is frozen and released.** `layout/die.json` pins `chip_top.gds`
  (`sha256 f1d4f6b426e7…`) with its build, precheck and LVS records, published
  as `Release A.5`. The freeze and release issues are closed as completed (#4,
  #72), with the operator recording that the design was uploaded to the
  wafer.space platform before the 2026-12-16 deadline.
- **A second-slot design, `Release B.0`, is signed off and archived** on its
  tag. The [README](README.md) records it as omitted from Run 3 for shuttle
  space and retained for future shuttle reuse (but see the first open question).
- **The fixture design is committed with fabrication outputs**: the test
  motherboard, the bulkhead plate, the SMU triax adapter and the `cal_cob`
  surrogate, under [`board/`](board/README.md) and `board/fab/`, with the
  ordering guide in [`docs/board/jlcpcb-ordering.md`](docs/board/jlcpcb-ordering.md).
- **Firmware and host library are committed and tested in CI against firmware
  and RTL models** ([`firmware/`](firmware/README.md), [`host/`](host/README.md)).
- **The `Q2` analysis is pre-registered** in
  [`docs/silicon-vs-model-analysis.md`](docs/silicon-vs-model-analysis.md)
  (#105): metrics, tolerances, verdict classes and held-out geometries are
  fixed before any measurement is reviewed.

Not done, or not recorded here:

- No hardware has been measured. Every host and firmware result so far is
  against a model; #124 lists SMU addressing behaviour that has never been
  checked on an instrument.
- The repository does not record that the fixture boards have been ordered,
  built or received, nor when silicon is expected back.
- [`docs/versions.json`](docs/versions.json) records no version
  (`current_version: null`), although `A.5` and `B.0` are released.
- [`CLAUDE.md`](CLAUDE.md) still describes the pre-freeze state ("we intend to
  submit both dies").

## Now

The tracker is nearly empty: one open work item, and it is held for the
operator.

- **#124: verify numbered channel-1 SCPI SMU addressing on the instrument.**
  Two merged routing fixes (#117, #119) rest on instrument behaviour asserted
  only against the repository's model. It needs a bench and an SMU, so it is an
  operator action, not agent work.
- **Phase 0 of the experiment plan: pre-silicon bench qualification on
  `cal_cob`** ([`docs/scientific-goals.md` §6](docs/scientific-goals.md)).
  Cold-check and lid-interlock verification, then the full fixture scorecard
  (`wsboard qualify-fixture`). The plan places this before wafers return. No
  issue tracks it yet, and it depends on built hardware.
- **Keeping the model-tested stack correct while hardware is absent.** Recent
  merged work is of this kind: SCPI addressing fixes (#117, #119) and
  de-duplication across the board generators and sweep code (#107, #112, #113,
  #114). Proposals in this vein must stay inside the frozen die and the
  committed fixture.

## Next

When `Release A.5` chip-on-board assemblies return
([`docs/scientific-goals.md` §6](docs/scientific-goals.md)):

- **Phase 1: intake, lot partition and cold screen.** Serialize the assemblies,
  reserve the non-destructive reference dies, select and verify one die supply,
  run `wsboard cold-check`, and read `SLOT_ID`.
- **Phase 2: the unattended non-destructive sweep suite** on Slot A: RF
  channels (`Q1`), Kelvin resistors, diodes and C(V) (`Q2`), MOSFET list sweeps
  (`Q2`), ADC, unloaded pump and ring frequencies (`Q6`, `Q7`), and the
  qualified raw TRNG capture (`Q7`).

## Later

- **Phase 3: the destructive OTP campaign** on the dedicated OTP lot only:
  the antifuse Weibull matrix and the eFuse yield matrix (`Q5`). It runs only
  after a die has completed Phase 2.
- **Phase 4: de-embedding, uncertainty tagging, model fitting and open
  publication** of the Run 3 tables and `ngspice` correlation plots in this
  repository. The `Q2` verdicts follow
  [`docs/silicon-vs-model-analysis.md`](docs/silicon-vs-model-analysis.md);
  after the first reviewed measurement that file changes only by dated
  amendment appended at its end.
- **`Release B.0` reuse on a future shuttle** (`Q3`, `Q4`, `Q8` and the
  extended `Q1`/`Q5`/`Q6` structures). The README and the experiment plan mark
  it "prepared for future shuttle reuse"; no shuttle is named.

## Blocked and waiting

- **Everything from Phase 1 on waits for returned silicon.** No date is
  recorded in this repository.
- **Phase 0 and #124 wait for built hardware and a bench.**
  [`board/README.md`](board/README.md) lists items still pending before
  hardware release, including the `J1` pin-1 corner check against the physical
  COB plug "before ordering PCBs and BOM parts", and TVS reverse leakage to be
  measured on the purchased lot.
- **Questions Q1 to Q4 for wafer.space**
  ([`docs/board/requirements.md` §Questions for wafer.space](docs/board/requirements.md)):
  bonding of the bare `VPP` / `PUMP_OUT` pads, the mezzanine connector's
  voltage rating, COB trace spacing at program voltage, and the rated
  temperature range. The file records outreach as "not yet sent - operator
  action required" as of 2026-12-06. Whether program voltage may be applied
  through the mated connector is gated on Q2 and Q3.
- **Block records.** The antifuse supply levels and `VPP` polarity and maximum
  are pending the antifuse block's record
  ([`board/README.md`](board/README.md), pending item 4). Other open inputs
  from the blocks are listed in `docs/board/requirements.md` §Open items.

## Not planned

Only what this repository already rules out:

- **Any change to the die.** It is frozen;
  [`docs/silicon-vs-model-analysis.md`](docs/silicon-vs-model-analysis.md) and
  [`docs/board/requirements.md`](docs/board/requirements.md) both put it out of
  scope.
- **Designing or fixing a block here.** "Assemble, don't design": a fix to a
  block goes to that block's repository ([`CLAUDE.md`](CLAUDE.md)).
- **Waiving a precheck finding**, or changing the template's pad count or its
  power and ground pads ([`CLAUDE.md`](CLAUDE.md)).
- **`Q3`, `Q4` and `Q8` on Run 3 silicon.** They belong to the archived
  `Release B.0` design; some Slot A structures are reachable only on a
  separately prepared die ([README §2](README.md)).
- **Tuning the `Q2` analysis to the data**: no in-place edit of the
  pre-registered plan once measurement review begins.
- **Application framing, references to private repositories, or naming a
  person as requester or user** in this repository's content
  ([`CLAUDE.md`](CLAUDE.md)).

## Open direction questions

1. Is Slot B (`Release B.0`) being fabricated in Run 3? The README says it was
   omitted from the Run 3 submission for shuttle space, the operator ruling
   closing #4 says both slot GDS files were uploaded before the deadline, and
   `CLAUDE.md` still says "we intend to submit both dies". Which statement is
   the record, and should `CLAUDE.md` be brought in line?
2. Have the fixture boards (motherboard, `cal_cob`, SMU triax adapter) and the
   bulkhead plate been ordered, and are the pending pre-release items in
   `board/README.md` (the `J1` pin-1 check in particular) closed? The
   repository records neither.
3. Have questions Q1 to Q4 in `docs/board/requirements.md` been sent to
   wafer.space, and are there answers to record? Q1 was needed by the GDS
   submission, which has passed.
4. Should the Phase 4 analysis code (de-embedding, uncertainty tagging, `Q2`
   verdicts) be built in this repository now, against simulated data, before
   silicon returns? `docs/silicon-vs-model-analysis.md` puts analysis code out
   of its own scope and no issue tracks it.
5. Should `Q1`, `Q5`, `Q6` and `Q7` each get a pre-registered analysis plan
   like the one `Q2` has (#105) before data arrives, or is `Q2` the only one
   that needs it?
