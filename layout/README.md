# layout

The repository's die and its precheck: build, precheck, and the records that
hold the evidence. Nothing here runs a heavy job on the host you type on:
`build.sh` and `precheck/run.sh` submit the work to the Spot batch fleet and
bring the evidence back.

| Path | What it is |
|---|---|
| `flow-source.json` | Where the flow came from: the repository and commit it was copied from, and the sha256 of every file here and of its source. |
| `toolchain.json` | The pins: the wafer.space template, precheck and PDK commits, the Nix installer, the slot's die, and the `klt` commands the collectors call. |
| `build.sh` | This repository's committed die to `chip_top.gds`, on Spot. |
| `precheck/run.sh` | One GDS through the wafer.space precheck, in COB mode, on Spot. |
| `jobs/` | What the Spot instance runs. `nix-env.sh` is the bootstrap every job shares. |
| `spot.py`, `spot_record.py`, `records.py`, `toolchain_pin.py` | The submit, collect and record driver; the record format; the one pin check every runner shares. |
| `build/records/`, `precheck/records/` | Evidence records, append-only. |
| `die.json` | The die `main` holds: its GDS by sha256 and the records behind it. Written by a build's `record --as-die` or `is-die`; the precheck's `record --is-die` or `is-die` adds its precheck record. |
| `artifacts.json` | Every die GDS this repository has stored, by sha256. A staged macro layout over 5 MB has its own manifest under `ip/<macro>/stored/` (see [Staged layouts over 5 MB](#staged-layouts-over-5-mb)). |
| `_work/` | Scratch, never committed: staged tarballs and collected job outputs. |

## Where the flow came from

The flow is the one `gf180-cryo-char` proved for the same template, copied at
commit `27d645433bd93fdac887f85fba709f882ed0adee` (its default-branch HEAD on
2026-12-06). No new flow is written. [`flow-source.json`](flow-source.json)
lists every file, its kind (`comments` or `edited`) and both hashes; `tests/test_layout_flow.py` holds the files to those hashes. Issue
numbers in the copied files' comments, written `gf180-cryo-char#N`, are that
repository's.

Only the build and precheck stages are brought over. The source's die check,
fill and re-route stages read inputs that exist only there; they come with the
integration work that needs them.

## Pins

| Pin | Value | Why |
|---|---|---|
| Template | wafer-space/gf180mcu-project-template `64eb55cdb1455d970d25f417206f8b1a102a71e8` | The commit this repository was seeded from (README). |
| PDK | gf180mcuD, open_pdks `90e033ba34bd5ee3091c8ea0d61c04c5f038fd74` | What that template's Makefile pins. |
| Precheck | wafer-space/gf180mcu-precheck `2b68a0be44a27d319cd87eb17259a815968503af` | Its Makefile pins the same open_pdks, so one PDK pin serves both jobs. |
| Nix | 2.28.4, sha256-pinned installer | The job's bootstrap. |
| klt | klayout-tools `7ccd868794371c038f08a74a40a7c06de809e774` | Carried from the source; `stats`, `cells` and `artifact` are what the collectors call. |

Change a pin only on purpose, as a new paragraph in `toolchain.json`. A moved
precheck or PDK pin needs a new precheck record: a verdict belongs to the
precheck tree and the PDK it ran.

## Run a job

```
layout/build.sh check
layout/build.sh submit [--group ID] [--timeout SECONDS] [--on-demand] [--image-profile PROFILE] [--dry-run]
layout/build.sh collect GROUP [--wait SECONDS]
layout/build.sh record layout/_work/runs/GROUP/s00 [--as-die]
```

`precheck/run.sh` takes the same four steps, with
`submit --gds FILE --label NAME [--no-cob] [--id HEX8] [--threads N] [--workers N]
[--image-profile PROFILE]` and `record SHARD_DIR --is-die`. Both also take
`is-die RECORD_ID`, which points `layout/die.json` at a record committed
earlier.

- `check` validates `toolchain.json` and looks every pinned `klt` command up
  in `klt --help`.
- `submit` refuses a tree with uncommitted changes under the stage's inputs,
  because the job runs the committed tree. `build.sh submit` archives
  `Makefile`, `flake.nix`, `flake.lock`, `shell.nix`, `ip/`, `layout/`,
  `librelane/` and `src/` at HEAD; `precheck/run.sh submit` archives `layout/`
  at HEAD, adds the pinned precheck repository under `layout/vendor/precheck`
  (`git archive`, so git verifies it and the job clones nothing), and stages
  the GDS under test. `--dry-run` stages the tarball and touches no AWS.
- No stage's tarball carries `layout/build/records/`,
  `layout/precheck/records/` or `layout/lvs/records/` (#90): a job reads no
  earlier record, and the trees grow with every one. The records stay
  append-only in git; `record`, `is-die` and the release validator read them
  from the checkout, and `submit` still refuses uncommitted changes under
  them.
- `collect` pulls the shard's outputs into `layout/_work/runs/GROUP/s00/`.
- `record` verifies what came back and writes one record, or refuses to.

`submit` always passes `--wait-for-capacity 600`: a full Spot budget is waited
out, not failed. A shard Spot reclaims is relaunched by the fleet's reconcile
pass; `collect` keeps polling through it. The build takes about 1 h 50 min and
the precheck about 1 h 30 min on the fleet's heavy instances.

**After two reclaims, submit on-demand.** `--on-demand` needs a submit identity
allowed `ec2:RunInstances`, which a loom-worker is refused; hand that submit to
an attended session.

**Every precheck asks for `--image-profile heavylong`.** Both jobs launch on
the fleet's heavy image, under the `heavy` profile's 7200 s cap. The empty
template die's precheck used 7149 s of it on an `m6i.4xlarge` (record
`20261206-183426-58091b7-template`) and 9082 s in COB mode on an `r5.4xlarge`
(record `20261207-175132-9400ba6-template-cob`), where `heavy` would have killed
it with no verdict: the fleet's instance types differ in clock speed, so no die
can count on finishing under `heavy`. `heavylong` is the same image under a
28800 s cap. It runs on Spot capacity only, so `submit` refuses
`--image-profile heavylong --on-demand` before anything is staged.

## What the job does

Each job runs as a `repo-script` shard on the batch fleet's heavy image:

1. installs Nix at the sha256-pinned release in `toolchain.json`;
2. runs `make clone-pdk` in the job's tree (the repository root for a build,
   `layout/vendor/precheck` for a precheck), so Ciel delivers gf180mcuD at the
   open_pdks commit that tree's Makefile pins;
3. refuses to continue unless `$PDK_ROOT/gf180mcuD/SOURCES` names that commit;
4. records the tool versions of that tree's flake dev shell (`tools.json`);
5. runs the flow.

The build runs this repository's `librelane-fast` target at the source root
with the slot and foundry-library variables pinned in `toolchain.json` (full
PnR, STA, sealring, filler, stream-out, XOR and Netgen LVS, deferring the
authoritative DRC, density and antenna decks to `precheck/run.sh`). The precheck runs
`precheck.py --top chip_top --slot 1x1 --cob` from the pinned precheck tree; its exit
code is the verdict.

## COB mode

The die ships as a chip-on-board assembly, so every precheck runs in COB mode
(`--cob`, the default; #13). In that mode the pinned precheck inserts
`KLayout.CheckPadMask` after `KLayout.CheckSize`, which still runs: the die
needs a pad opening (layer 37/0) at every position of the slot's golden mask,
`assets/golden_masks/mask_<slot>.gds` in the precheck tree. Extra openings,
such as in-core probe pads, are allowed. `GenerateID` also checks that the four
ID cells sit where the template places them. A bare `VPP` or `PUMP_OUT` pad
keeps its template opening, so the COB check passes with it in place.

The job summary names the mask it ran against (`golden_mask`: its path, sha256
and the precheck commit it was shipped at) and reads the pad mask step's
verdict from that step's own log (`pad_mask`); both are in the record. To
check a record's mask against the pin:

```
git -C <clone of wafer-space/gf180mcu-precheck> show <golden_mask.commit>:<golden_mask.path> | sha256sum
```

`--no-cob` is for a run that is never the die's: `record --is-die` and
`is-die` refuse a precheck record that did not run in COB mode or whose pad
mask step did not pass, and `tests/test_layout_flow.py` holds
`layout/die.json` to the same rule.

## Records

A record is a directory `layout/<stage>/records/<UTC stamp>-<commit>-<label>/`
holding `record.json`, the same record rendered as `record.md`, and the
evidence files it names, each by sha256. It is written once, has one of three
statuses (`pass`, `fail`, `error`) and is never edited: a later run is a new
record. Cloud identifiers come back as numbered placeholders (`AWS_ACCOUNT_n`,
`EC2_INSTANCE_n`, `EC2_IMAGE_n`). `tests/test_layout_flow.py` re-hashes every
committed record's evidence.

The GDS itself (about 178 MB) goes to the fleet artifact store; git keeps its
name in `artifacts.json`:

```
klt artifact get layout/artifacts.json#<entry name> -o chip_top.gds
```

## Staged layouts over 5 MB

A generated file larger than 5,000,000 bytes as produced is held in the fleet
artifact store instead of git. Compressing or splitting it does not change
that, and git LFS is not used. The three staged macro layouts over the limit
that were committed before the rule took effect on 2027-01-01
(`cryo_char_block`, `rf_char_block`, `antifuse_macro`) stay in git with their
checks unchanged. The rule applies to the next revision, and
[`ip/stored_layout.py`](../ip/stored_layout.py) is the one module that
implements it. `tests/test_stored_layout.py` fails if any other file over the
limit is committed under `ip/`.

**Staging from a sibling that holds its layout in the store.** The sibling's
tree then has no GDS. Download its published release asset and pass it, with
the sibling's manifest at the pinned commit:

```
python3 ip/cryo_char_block/script/stage_cryo_char_block.py --raw-dir SIBLING_CHECKOUT \
    --gds-asset cryo_char_block.gds.gz --sibling-manifest SIBLING_MANIFEST.json \
    --release-asset https://github.com/2AMLogic/gf180-ws-run3/releases/download/TAG/cryo_char_block.gds.gz
```

`--release-asset` takes the public download URL only. One with a query string is
refused, because the summary records it. The summary's command is rebuilt from
the parsed arguments, with each host path cut to its last component.

The asset may be plain or gzipped. It is accepted only when the SHA-256 of the
uncompressed file equals the pin in the stage script, and that pin equals the
sibling's manifest entry for the layout's path. The pinned commit still names
the design revision, and the other views are held to their pins as before.

**What git keeps for a staged output over the limit.** The stage script stores
the staged GDS with `klt artifact put` and writes, under `ip/<macro>/stored/`,
one manifest and one summary named by the output's digest. The manifest entry
carries the tree path as `name`, the `sha256` and the `media_type`. The summary
carries the design revision, the input digests, the tool and PDK pins, the
command and its checks, and the release asset that publishes the layout.
`provenance.json` selects the pair under `stored_outputs`. A record is written
once: another revision at the same path gets its own manifest and summary. The
GDS path is added to `.gitignore`. The staged digest differs from the sibling's,
because staging prefixes the subcells and sets the top boundary.

The script stages into a scratch tree and installs the outputs only after the
store holds the layout. A refused run (no `--release-asset`, a refused `put`, no
custody) leaves the staged views and `provenance.json` as they were. When `put`
succeeded and custody did not, the new manifest stays under `stored/`, so
repeating the command does not store the layout twice.

**Reading a stored layout.** Nothing reads a stored layout from the tree
without fetching it first:

| Consumer | How it gets the bytes |
|---|---|
| `make librelane*` | `make stored-layouts` runs first. For each stored layout it asks for custody, runs `klt artifact get` if the file is not in place, and re-hashes it against the manifest entry. |
| `layout/build.sh submit`, `--dry-run` included | The submitting host does the same into scratch and puts the file in the tarball at its tree path, in place of anything committed there. The job has no broker. `layout/jobs/build.sh` runs make with `STORED_LAYOUTS=rehash`, which re-hashes what the job was given and stops on a mismatch. |
| Tests, `scripts/verify_thin_oxide_native_lvs.py` | Through `stored_layout.for_check`, which does the same each time a layout is opened. |

A copy already in place is not accepted without custody, so each of these needs
the broker every time. A stale copy at the path is removed. A symbolic link at
the path, or at a directory above it in the tree, is refused and left alone.
`provenance.json` can only store a file directly in its macro's `gds/`.

**Custody.** A manifest entry stands in for a committed file only when
broker-backed `klt artifact verify MANIFEST` reports that exact entry `ok`
(`python3 ip/stored_layout.py custody`). Schema validation,
`klt artifact verify --local`, a matching summary and a regenerated hash do
not contact the store and do not show custody.

**Where each check runs.** Hosted CI has no broker. It keeps the checks that
need only the manifest: the entry, summary and provenance name the same bytes,
the path is ignored and not committed, and the README links the release asset.
A test that opens a stored layout skips there and says why, and
`tests/run_strict.py` fails on a skip that `tests/ci_skips.txt` does not list.
Those tests, and any DRC or LVS replay, run on a host that reaches the store. A
store that is configured and refuses is a failure, not a skip.

**Regeneration.** `--check` on a stage script regenerates into a scratch tree
and writes nothing. An output held in the store is compared by SHA-256 with its
manifest entry, which needs no store access. A file that stays in git is
compared with the tracked file.

Run `--check` under the KLayout version the summary records in `pins.klayout`.
The bytes KLayout writes can depend on its version: from the same inputs, the RF
layout is one file under 0.29.12, 0.30.2 and 0.30.12, and another under 0.30.13
and 0.30.14. A mismatch names both versions. When they differ, repeat the check
under the recorded one before calling it drift. The layouts still in git record
no version.

**The change that first moves a layout to the store** also publishes the GDS
as a GitHub release asset, states the SHA-256 of the uncompressed file,
points the README's link at that asset, removes the old revision from the
index (`git rm --cached`; history keeps it), and lists in `tests/ci_skips.txt`
the tests that now need the store. List each id as `tests/run_strict.py` prints
it: a skip inside a `subTest` carries its parameters, as in
`test_lef_antenna.LefAntennaExtractorTest.test_committed_lef_antenna_lines_equal_extractor_output_from_committed_gds (macro='rf_char_block')`.
A new revision of `cryo_char_block` also needs the thin-oxide LVS summary replayed
(`scripts/verify_thin_oxide_native_lvs.py`), because it names the layout's digest.
No guard test and no entry of `IN_GIT_BEFORE_RULE` changes: that list says what
was in git when the rule took effect, and `stored_outputs` in `provenance.json`
ends the exception for a layout. `tests/test_stored_layout.py` rehearses these
steps on a copy of the repository, without a store and with a simulated one.

## Keeping `main` precheck-clean

The die `die.json` names must have a passing precheck record of the same
sha256, run in COB mode, under the precheck and PDK commits `toolchain.json`
pins now, and be in `artifacts.json`. CI fails when it does not. So a build
and its precheck land together:

```
layout/build.sh submit && layout/build.sh collect GROUP
layout/build.sh record layout/_work/runs/GROUP/s00 --as-die
layout/precheck/run.sh submit --gds layout/_work/runs/GROUP/s00/files/build/out/chip_top.gds \
    --label die --image-profile heavylong
layout/precheck/run.sh collect GROUP && layout/precheck/run.sh record layout/_work/runs/GROUP/s00 --is-die
```

A die that fails its precheck is recorded, not pointed at: `record --is-die`
refuses a record that did not pass or did not run in COB mode, and no finding
is waived.
