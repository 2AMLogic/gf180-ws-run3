"""Shard recording, ``klt`` wrappers and ``layout/die.json`` pointer updates
for ``layout.spot`` (issue #2).

Sibling to ``layout/spot.py`` (staging, submission and collection): this module
verifies collected Spot shards, writes append-only evidence records via
``layout.records``, recovers submit records for groups submitted from another
checkout, and updates ``layout/die.json`` on ``--as-die`` / ``--is-die`` and
by ``is-die``. A precheck record becomes the die's only if it ran in COB mode
and passed the pad-opening check (:func:`cob_problems`, issue #13).

A record carries numbered placeholders, not the cloud identifiers its shard
brings back (issue gf180-cryo-char#321): see :class:`Redaction`.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from layout import records, spot, toolchain_pin

ARTIFACTS = spot.LAYOUT_DIR / "artifacts.json"
DIE = spot.LAYOUT_DIR / "die.json"
SHARD_EVIDENCE = ("run.json", "status.json", "harness.log")

_ID = r"[0-9a-f]{8,17}"
_BUCKET_NAME = r"[A-Za-z0-9._-]{0,61}?(?<!\d)"
_IDENTIFIER = re.compile(rf"(?P<instance>\bi-{_ID}\b)|(?P<image>\bami-{_ID}\b)")
_ACCOUNT_CONTEXT = re.compile(
    rf"""(?x)
        arn:aws[a-z-]*:[a-z0-9-]*:[a-z0-9-]*:(?P<arn>\d{{12}})(?=:)
      | (?:s3://|arn:[a-z-]*:s3:::|(?i:bucket)\W{{1,6}}){_BUCKET_NAME}(?P<bucket>\d{{12}})(?!\d)
      | (?i:account(?:[_-]?id)?)\W{{0,6}}(?P<keyed>\d{{12}})(?!\d)
    """
)
_DIGEST = re.compile(r"([0-9A-Fa-f]{32,})")
_PLACEHOLDER = {"instance": "EC2_INSTANCE", "image": "EC2_IMAGE"}


class Redaction:
    """Replaces the cloud identifiers in a record with numbered placeholders.

    One instance numbers one record: each distinct value takes the next number
    of its kind the first time it is replaced, so one instance id is one
    placeholder in ``record.json`` and in every copied file. An instance or an
    AMI id is recognised by its shape. The account number is learned first,
    with :meth:`learn`, and only where a text names it as one: the account
    field of an ARN, an S3 bucket name, or after the word ``account``. Once
    learned it is replaced wherever it stands as a whole number, and no other
    twelve-digit number is: a cell name's timestamp suffix or a bare count is
    evidence and stays. A run of 32 or more hexadecimal characters is never
    altered, whatever it holds. Which value a placeholder stood for is
    written nowhere in the repository (issue gf180-cryo-char#321, option (a)).
    """

    def __init__(self) -> None:
        self._numbers: dict[str, dict[str, int]] = {}
        self._accounts: set[str] = set()

    def learn(self, value) -> None:
        """Note every account number that ``value`` names as one."""
        if isinstance(value, str):
            for match in _ACCOUNT_CONTEXT.finditer(value):
                self._accounts.add(match.group(match.lastgroup))
        elif isinstance(value, dict):
            for key, item in value.items():
                self.learn(key)
                self.learn(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                self.learn(item)

    def text(self, text: str) -> str:
        text = _IDENTIFIER.sub(self._replace, text)
        if not self._accounts:
            return text
        known = "|".join(sorted(self._accounts))
        account = re.compile(rf"(?<!\d)(?:{known})(?!\d)")
        parts = _DIGEST.split(text)
        return "".join(
            part if index % 2 else account.sub(self._account, part)
            for index, part in enumerate(parts)
        )

    def value(self, value):
        """``value`` with every string in it redacted, its structure kept."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {self.value(key): self.value(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return type(value)(self.value(item) for item in value)
        return value

    def _numbered(self, kind: str, value: str) -> str:
        numbers = self._numbers.setdefault(kind, {})
        return f"{kind}_{numbers.setdefault(value, len(numbers) + 1)}"

    def _account(self, match: re.Match) -> str:
        return self._numbered("AWS_ACCOUNT", match.group(0))

    def _replace(self, match: re.Match) -> str:
        return self._numbered(_PLACEHOLDER[match.lastgroup], match.group(0))


def _text(path: Path) -> str | None:
    """A file's bytes as text, or ``None`` when the file is not text."""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return None
    return None if "\x00" in text else text


def shard_result(shard: Path) -> dict:
    run = spot.load_json(shard / "run.json", {}) or {}
    status = spot.load_json(shard / "status.json", {}) or {}
    outputs = run.get("outputs") or {}
    found = outputs.get("found") or []
    present = bool(found) and all((shard / "files" / name).exists() for name in found)
    state = status.get("state") or "unknown"
    return {
        "state": state,
        "ok": state == "done"
        and run.get("exit_code") == 0
        and not outputs.get("missing")
        and present,
        "exit_code": run.get("exit_code"),
        "failure_reason": status.get("failure_reason"),
        "wall_seconds": run.get("wall_seconds"),
        "instance_type": run.get("instance_type"),
        "image_id": run.get("image_id"),
        "retry_count": run.get("retry_count"),
        "started_at": run.get("started_at"),
        "outputs": outputs,
    }


def copy_evidence(
    bundle: Path, sources: dict, redaction: Redaction | None = None
) -> None:
    """Copy each source into ``bundle``, in ``sources`` order. With
    ``redaction``, the cloud identifiers come out of every text file copied:
    the account number is learned from all of them before any is rewritten."""
    copied: list[Path] = []
    for name, path in sources.items():
        if path is None or not path.exists():
            continue
        target = bundle / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.is_dir():
            shutil.copytree(path, target)
            copied += sorted(p for p in target.rglob("*") if p.is_file())
        else:
            shutil.copy2(path, target)
            copied.append(target)
    if redaction is None:
        return
    for path in copied:
        redaction.learn(_text(path))
    for path in copied:
        text = _text(path)
        if text is None:
            continue
        redacted = redaction.text(text)
        if redacted != text:
            path.write_bytes(redacted.encode("utf-8"))


def klt(*args: str) -> dict:
    result = subprocess.run(["klt", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise spot.DriverError(
            f"klt {' '.join(args)} exited {result.returncode}: {result.stderr.strip()}"
        )
    return json.loads(result.stdout)


def die_check(gds: Path, pins: dict) -> dict:
    """Read the built die back with klt and compare it to the pinned slot."""
    die = pins["die"]
    cells = klt("cells", "--format", "json", str(gds))
    stats = klt("stats", "--format", "json", "--geometry-digest", str(gds))
    box = stats["bbox_um"]
    checks = {
        "single_top_cell": cells["top_cell_count"] == 1,
        "top_cell_is_pinned": stats["top_cell"] == die["top"],
        "origin_at_zero": box["left"] == 0 and box["bottom"] == 0,
        "size_matches_slot": box["width"] == die["width_um"]
        and box["height"] == die["height_um"],
        "dbu_matches": stats["dbu_um"] == die["dbu_um"],
    }
    return {
        **checks,
        "die_matches_pin": all(checks.values()),
        "top_cell": stats["top_cell"],
        "dbu_um": stats["dbu_um"],
        "bbox_um": box,
        "geometry_digest": stats["geometry_digest"],
    }


def artifact_put(gds: Path, name: str, tool: str) -> dict:
    """Store ``gds`` in the artifact manifest under ``name``; its entry."""
    return klt(
        "artifact",
        "put",
        "--format",
        "json",
        "--manifest",
        str(ARTIFACTS),
        "--name",
        name,
        "--producer-tool",
        tool,
        str(gds),
    )["entries"][0]


def _build_fields(out: Path, staged: dict, result: dict, bundle: Path, args) -> dict:
    """The build record beyond the shared header, ``status`` included."""
    job = spot.load_json(out / "build.json", {}) or {}
    gds = out / "chip_top.gds"
    fields = {key: job.get(key) for key in ("make", "target", "tools", "metrics")}
    if not (result["ok"] and gds.is_file()):
        fields["status"] = "fail" if result["state"] == "done" else "error"
        return fields
    fields["gds"] = {
        "name": "chip_top.gds",
        "sha256": records.sha256_file(gds),
        "bytes": gds.stat().st_size,
    }
    fields["checks"] = die_check(gds, staged["pins"])
    passed = fields["checks"]["die_matches_pin"]
    fields["status"] = "pass" if passed else "fail"
    if passed and not args.no_artifact:
        fields["artifact"] = artifact_put(
            gds, f"build/{bundle.name}/chip_top.gds", "librelane"
        )
    return fields


def _precheck_fields(out: Path, staged: dict, result: dict, bundle: Path, args) -> dict:
    """The precheck record beyond the shared header, ``status`` included."""
    job = spot.load_json(out / "precheck.json")
    if job is None:
        return {"status": "error"}
    if job["input"]["sha256"] != staged["input"]["sha256"]:
        raise spot.DriverError("the job prechecked a different GDS than the one staged")
    fields = {"status": "pass" if result["ok"] and job.get("pass") is True else "fail"}
    for key in (
        "input",
        "options",
        "tools",
        "pdk_open_pdks_observed",
        "metrics",
        "wall_seconds",
        "image",
        "run_tag",
        "golden_mask",
        "pad_mask",
    ):
        fields[key] = job.get(key)
    return fields


def _lvs_fields(out: Path, staged: dict, result: dict, bundle: Path, args) -> dict:
    """The Stage-2 whole-die physical & Foundry KLayout LVS record beyond the shared header."""
    summary = spot.load_json(out / "lvs_summary.json")
    physical = spot.load_json(out / "whole_die_physical.json")
    open_ctrl = spot.load_json(out / "lvs_open_control_summary.json")
    tools = spot.load_json(out / "tools.json")
    runset = spot.load_json(out / "runset_manifest.json")
    if summary is None or physical is None:
        return {"status": "error"}
    lvs_ok = summary.get("matched") is True
    phys_ok = physical.get("passed") is True
    neg_ok = open_ctrl is None or open_ctrl.get("fault_detected") is True
    passed = bool(result["ok"] and lvs_ok and phys_ok and neg_ok)
    fields: dict = {
        "status": "pass" if passed else "fail",
        "input": staged.get("input"),
        "tools": tools,
        "whole_die_physical_passed": phys_ok,
        "lvs_summary": summary,
    }
    if open_ctrl is not None:
        fields["open_control"] = open_ctrl
    if runset is not None:
        fields["runset"] = {
            k: runset.get(k)
            for k in ("pdk_variant_dir", "pdk_sources", "patched_files")
            if k in runset
        }
    return fields


_FIELDS = {
    "build": _build_fields,
    "precheck": _precheck_fields,
    "lvs": _lvs_fields,
}


def _die_from_build(record: dict) -> None:
    """``--as-die``: ``die.json`` names the GDS this record built."""
    if record["status"] != "pass":
        return
    if "artifact" not in record:
        raise spot.DriverError(
            "--as-die needs the GDS in the artifact store: drop --no-artifact"
        )
    previous = spot.load_json(DIE, {}) or {}
    same = previous.get("gds", {}).get("sha256") == record["gds"]["sha256"]
    die_doc = {
        "schema": "gf180-ws-run3.layout.die/1",
        "gds": record["gds"],
        "artifact": {
            "manifest": "layout/artifacts.json",
            "name": record["artifact"]["name"],
        },
        "build_record": record["record_id"],
        "precheck_record": previous.get("precheck_record") if same else None,
    }
    if same and previous.get("lvs_record"):
        die_doc["lvs_record"] = previous["lvs_record"]
    DIE.write_text(
        json.dumps(
            die_doc,
            indent=2,
        )
        + "\n"
    )
    spot.say(
        f"layout/die.json names build {record['record_id']}"
        + (
            " and its precheck record"
            if same and previous.get("precheck_record")
            else "; it has no precheck record yet"
        )
    )


PAD_MASK_LOG = "klayout-checkpadmask.log"
PAD_MASK_SUCCESS = "Success: Pad mask matches!"


def cob_bundle_problems(
    record: dict, bundle: Path | Callable[[], Path], read_log: Callable[[Path], str]
) -> list[str]:
    """Why a precheck record cannot be the die's, read from its bundle
    ``bundle``. The die ships chip-on-board, so its precheck ran in COB mode and
    passed the pad-opening check; a record without that is evidence of another
    kind of run, not of this die (issue #13). The pass is read back from the
    step's own log, not taken from the summary alone: a log that is missing, or
    that does not carry the success line, is no pass. ``read_log`` turns the
    log into text, so each caller keeps its own reading of the bytes. A caller
    can defer resolving the bundle until the summary calls for a log check."""
    problems = []
    if (record.get("options") or {}).get("cob") is not True:
        problems.append("it did not run in COB mode (options.cob is not true)")
    pad_mask = record.get("pad_mask") or {}
    status = pad_mask.get("status")
    if status != "pass":
        problems.append(f"its pad mask check did not pass (status {status!r})")
        return problems
    if callable(bundle):
        bundle = bundle()
    log = bundle / "flow" / str(pad_mask.get("step_dir")) / PAD_MASK_LOG
    text = read_log(log) if log.is_file() else ""
    if PAD_MASK_SUCCESS not in text:
        problems.append(f"{log.name} does not report a matching pad mask")
    return problems


def _log_text(log: Path) -> str:
    """A step log as text; ``""`` when it is not UTF-8 or holds a NUL byte."""
    return _text(log) or ""


def cob_problems(record: dict) -> list[str]:
    """Why a precheck record cannot be the die's, from its bundle under
    ``layout/precheck/records``. The log is read as text only: one that is not
    UTF-8 or holds a NUL byte does not report a pass."""

    def precheck_bundle() -> Path:
        return spot.STAGES["precheck"]["records"] / record["record_id"]

    return cob_bundle_problems(record, precheck_bundle, _log_text)


def _die_prechecked_by(record: dict) -> None:
    """``--is-die``: ``die.json`` names this record as the die's precheck."""
    if record["status"] != "pass":
        return
    if problems := cob_problems(record):
        raise spot.DriverError(
            "the die ships chip-on-board, so its precheck record must have passed "
            "the COB checks, and this one did not: " + "; ".join(problems)
        )
    die = spot.load_json(DIE)
    if not die:
        raise spot.DriverError("there is no layout/die.json to point at this record")
    if die["gds"]["sha256"] != record["input"]["sha256"]:
        raise spot.DriverError(
            "the die in layout/die.json is not the GDS this record prechecked"
        )
    die["precheck_record"] = record["record_id"]
    DIE.write_text(json.dumps(die, indent=2) + "\n")
    spot.say(f"layout/die.json names precheck {record['record_id']}")


def _die_lvs_by(record: dict) -> None:
    """``--is-die`` on ``lvs``: ``die.json`` names this record as the die's Foundry LVS."""
    if record["status"] != "pass":
        return
    die = spot.load_json(DIE)
    if not die:
        raise spot.DriverError("there is no layout/die.json to point at this record")
    if die["gds"]["sha256"] != (record.get("input") or {}).get("sha256"):
        raise spot.DriverError(
            "the die in layout/die.json is not the GDS this record verified in LVS"
        )
    die["lvs_record"] = record["record_id"]
    DIE.write_text(json.dumps(die, indent=2) + "\n")
    spot.say(f"layout/die.json names lvs {record['record_id']}")


_POINT_DIE = {
    "build": _die_from_build,
    "precheck": _die_prechecked_by,
    "lvs": _die_lvs_by,
}

RECORD_ID_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{7}-[a-z0-9][a-z0-9-]*\Z")


def cmd_is_die(args: argparse.Namespace) -> int:
    """``<stage> is-die RECORD_ID``: ``die.json`` names a record committed
    earlier, as ``record --is-die`` pointed at it when it was written (a die
    promoted after the records behind it were committed).
    The record is read back and checked intact first."""
    if not RECORD_ID_RE.fullmatch(args.record_id):
        raise spot.DriverError(f"{args.record_id!r} is not a record id")
    spec = spot.STAGES[args.stage]
    bundle = spec["records"] / args.record_id
    if not (bundle / records.RECORD_JSON).is_file():
        raise spot.DriverError(
            f"no {args.stage} record {args.record_id} under {spec['records']}"
        )
    if problems := records.check_intact(bundle):
        raise spot.DriverError(f"{bundle} is not intact: " + "; ".join(problems))
    record = records.load_record(bundle)
    if record["status"] != "pass":
        raise spot.DriverError(
            f"is-die needs a passing {args.stage} record, and {args.record_id} is "
            f"status {record['status']}: a failing record is evidence, not the die"
        )
    _POINT_DIE[args.stage](record)
    return 0


def pins_at(commit: str) -> dict:
    """Read the job's pin blob and validate it with the collector's schema."""
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise spot.DriverError("the collected job must name a full commit SHA")
    source = f"{commit}:layout/{toolchain_pin.PINS_FILENAME}"
    return toolchain_pin.parse(spot.git_bytes("cat-file", "blob", source), source)


def recovered_submit_record(group: str, stage: str, shard: Path) -> dict:
    """A group's submit record, rebuilt from what its collected shard says
    about itself: for a group submitted from another checkout, whose
    ``<group>.submit.json`` never existed here.

    ``collect`` on an existing group id brings back ``run.json`` (the commit
    and source tarball the job ran), ``status.json`` (how it was launched)
    and the job's own summary (the GDS it prechecked). The pins are read
    from the pin file as committed at that commit, as ``submit`` read them
    from HEAD. Nothing is re-staged: the record describes the job that ran,
    not the tree on this host.
    """
    run = spot.load_json(shard / "run.json", {}) or {}
    status = spot.load_json(shard / "status.json", {}) or {}
    commit = run.get("commit")
    tarball = (run.get("input_sha256") or {}).get("source_tarball")
    if not commit or not tarball:
        raise spot.DriverError(
            f"{shard / 'run.json'} names neither the commit nor the source "
            f"tarball the job ran: nothing to recover a submit record for "
            f"group {group} from"
        )
    staged = {
        "stage": stage,
        "group": group,
        "commit": commit,
        "capacity": "on-demand" if status.get("lifecycle") == "on-demand" else "spot",
        "tarball_sha256": tarball,
        "pins": pins_at(commit),
        "recovered_from": {
            "shard": shard.name,
            "job_id": status.get("job_id"),
            "started_at": status.get("started_at"),
        },
    }
    if stage == "precheck":
        job = spot.load_json(
            shard / "files" / spot.STAGES[stage]["output"] / "precheck.json"
        )
        if job:
            staged["input"] = {
                "label": Path(job["input"]["name"]).stem,
                "sha256": job["input"]["sha256"],
                "bytes": job["input"]["bytes"],
            }
    return staged


def staged_group(group: str, stage: str, shard: Path | None = None) -> dict:
    path = spot.RUNS_DIR / f"{group}.submit.json"
    staged = spot.load_json(path)
    if not staged and shard is not None:
        staged = recovered_submit_record(group, stage, shard)
        spot.RUNS_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(staged, indent=2, sort_keys=True) + "\n")
        spot.say(
            f"recovered {path.name} from {shard.name}: group {group} was "
            "submitted from another checkout"
        )
        return staged
    if not staged or staged.get("group") != group or staged.get("stage") != stage:
        raise spot.DriverError(
            f"no {stage} submit record for group {group} under {spot.RUNS_DIR}"
        )
    return staged


def cmd_record(args: argparse.Namespace) -> int:
    """Verify one collected shard and write its record once, driven by
    ``STAGES[stage]``. A record that fails leaves no half-record behind."""
    stage = args.stage
    spec = spot.STAGES[stage]
    shard = Path(args.shard).resolve()
    group = args.group or shard.parent.name
    staged = staged_group(group, stage, shard)
    result = shard_result(shard)
    out = shard / "files" / spec["output"]
    redaction = Redaction()

    def describe(bundle: Path) -> dict:
        record = {
            "schema": spec["schema"],
            "record_id": bundle.name,
            "created_utc": spot.now().isoformat(),
            "repo_commit": staged["commit"],
            "pins": staged["pins"],
            "source_tarball_sha256": staged["tarball_sha256"],
            "job": {"group": group, "shard": shard.name, **result},
            **_FIELDS[stage](out, staged, result, bundle, args),
        }
        copy_evidence(
            bundle,
            {name: shard / name for name in SHARD_EVIDENCE}
            | {name: out / name for name in spec["evidence"]},
            redaction,
        )
        redaction.learn(record)
        return redaction.value(record)

    if stage == "build":
        label = getattr(args, "label", "") or spec.get("label", "die")
    else:
        label = getattr(args, "label", "") or staged.get("input", {}).get(
            "label", spec.get("label", "precheck")
        )
    rid = records.record_id(spot.now(), staged["commit"][:7], label)
    bundle = records.reserve(spec["records"], rid)
    try:
        record = describe(bundle)
        record["evidence"] = records.evidence(bundle)
        path = records.write_record(bundle, record)
    except BaseException:
        shutil.rmtree(bundle)
        raise
    spot.say(f"wrote {path}: status {record['status']}")
    if spec["die"] and getattr(args, spec["die"]):
        _POINT_DIE[stage](record)
    return 0 if record["status"] == "pass" else 1
