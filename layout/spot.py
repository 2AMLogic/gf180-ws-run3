"""Submit, collect and record the layout/ Spot jobs (issue #2).

Two heavy runs live here. Both run on the Spot batch fleet as ``repo-script``
jobs on the heavy image, never on the submitting host:

  build      this repository's committed die -> chip_top.gds  (layout/build.sh)
  precheck   the pinned wafer.space precheck on one GDS       (layout/precheck/run.sh)

Each is driven in separate steps so no single command outlives a shell:

  <runner> --check             validate the pins and the pinned klt commands
  <runner> submit [...]        stage one tarball and launch it
  <runner> collect <group>     wait for the group and pull its outputs back
  <runner> record <shard dir>  verify what came back, write one append-only record
  <runner> is-die <record id>  point layout/die.json at a record committed earlier

Both launch on the fleet's heavy image under the ``heavy`` profile's 7200 s
per-job cap. ``submit --image-profile heavylong`` asks for the same image
under a 28800 s cap: an integration precheck, on a die with blocks in it,
asks for it. ``heavylong`` runs on Spot capacity only, so ``submit`` refuses
it together with ``--on-demand`` before staging anything.

The precheck runs in COB mode (``--cob``, the default, issue #13): the die
ships chip-on-board, so ``precheck.py`` adds ``KLayout.CheckPadMask``, which
needs a pad opening on 37/0 at every position of the slot's golden mask, and
checks that the ID cells sit where the template places them. ``--no-cob`` opts
out for a run that is never the die's: ``record --is-die`` and ``is-die``
refuse a precheck record whose pad mask check did not pass.

The tarball is ``git archive`` of the stage's committed inputs at HEAD
(``BUILD_PATHS`` for a build; ``layout/`` plus ``layout/vendor/precheck`` and
the GDS under test under ``layout/precheck/in/`` for a precheck), less the
committed record trees (``RECORD_EXCLUDES``): no job reads an earlier record,
so the tarball does not grow with the evidence. Scratch never enters git: it
all lives under ``layout/_work/``.

A staged layout over the per-file limit is held in the artifact store, not in
git (``ip/stored_layout.py``), so ``git archive`` cannot carry it. ``submit``
asks the broker for custody of each one under the stage's paths, fetches it with
``klt artifact get`` and adds it to the tarball at its tree path, in place of
anything committed there. The job itself has no broker: its ``make
stored-layouts STORED_LAYOUTS=rehash`` re-hashes what it was given.

A group may be submitted from one checkout and collected and recorded from
another: the submit record ``record`` reads is then rebuilt from the collected
shard's own ``run.json``, ``status.json`` and job summary, with the pins read
from the pin file as committed at the commit the job ran.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from layout import records, toolchain_pin

LAYOUT_DIR = Path(__file__).resolve().parent
REPO_ROOT = LAYOUT_DIR.parent
sys.path.insert(0, str(REPO_ROOT / "ip"))
import stored_layout  # noqa: E402
WORK_DIR = LAYOUT_DIR / "_work"
RUNS_DIR = WORK_DIR / "runs"
REPO_SLUG = "2AMLogic/gf180-ws-run3"
ISSUE = "2"
CAPACITY_WAIT = "600"
IMAGE_PROFILES = ("heavy", "heavylong")
DEFAULT_IMAGE_PROFILE = "heavy"
SUBMITTER = Path(
    os.environ.get("REPO_SCRIPT_SUBMIT")
    or Path.home() / "GitHub/2am/infra/aws/repo-script-submit.py"
)
VENDOR = "layout/vendor"
BUILD_PATHS = (
    "Makefile",
    "flake.lock",
    "flake.nix",
    "ip",
    "layout",
    "librelane",
    "shell.nix",
    "src",
)
LVS_PATHS = (
    "floorplan",
    "ip",
    "layout",
    "librelane/config.yaml",
    "scripts",
    "src",
)
STAGES = {
    "build": {
        "script": "layout/jobs/build.sh",
        "output": "build/out",
        "records": LAYOUT_DIR / "build" / "records",
        "schema": records.SCHEMA_BUILD,
        "upstream": None,
        "label": "die",
        "paths": BUILD_PATHS,
        "clean": BUILD_PATHS,
        "evidence": (
            "console.log",
            "build.json",
            "tools.json",
            "phases.txt",
            "metrics.json",
        ),
        "die": "as_die",
    },
    "precheck": {
        "script": "layout/jobs/precheck.sh",
        "output": "precheck/out",
        "records": LAYOUT_DIR / "precheck" / "records",
        "schema": records.SCHEMA_PRECHECK,
        "upstream": "precheck",
        "evidence": (
            "console.log",
            "precheck.json",
            "tools.json",
            "phases.txt",
            "flow",
            "flow-files.txt",
        ),
        "die": "is_die",
    },
    "lvs": {
        "script": "layout/jobs/lvs.sh",
        "output": "lvs/out",
        "records": LAYOUT_DIR / "lvs/records",
        "schema": records.SCHEMA_LVS,
        "label": "lvs",
        "upstream": "precheck",
        "paths": LVS_PATHS,
        "clean": LVS_PATHS,
        "evidence": (
            "console.log",
            "tools.json",
            "phases.txt",
            "whole_die_physical.json",
            "stitch_manifest.json",
            "runset_manifest.json",
            "dummy_fill_isolation.json",
            "rtl_unbound_macro_pins.json",
            "lvs_summary.json",
            "lvs_findings.txt",
            "lvs_open_control_summary.json",
        ),
        "die": "is_die",
    },
}

# The stages whose record ``record --is-die`` points the die at.
IS_DIE_STAGES = tuple(stage for stage, spec in STAGES.items() if spec["die"] == "is_die")
# The stages whose record names the die, so that ``is-die`` can name it for a
# record committed without ``--as-die`` / ``--is-die``.
DIE_STAGES = tuple(stage for stage, spec in STAGES.items() if spec["die"])
ARCHIVE_PATHS = ("layout",)
CLEAN_PATHS = ("layout",)
RECORD_EXCLUDES = tuple(
    f":(exclude){spec['records'].relative_to(REPO_ROOT).as_posix()}"
    for spec in STAGES.values()
    if spec.get("records") is not None
)


class DriverError(RuntimeError):
    """The driver refuses to proceed; nothing was submitted or written."""


def say(message: str) -> None:
    print(f"[layout] {message}", flush=True)


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


def git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd or REPO_ROOT, capture_output=True, text=True
    )
    if result.returncode != 0:
        raise DriverError(
            f"git {' '.join(args)} in {cwd or REPO_ROOT} failed: {result.stderr.strip()}"
        )
    return result.stdout.strip()


def git_bytes(*args: str, cwd: Path | None = None) -> bytes:
    """``git``'s raw stdout, for a blob that text mode would alter."""
    result = subprocess.run(["git", *args], cwd=cwd or REPO_ROOT, capture_output=True)
    if result.returncode != 0:
        raise DriverError(f"git {' '.join(args)} in {cwd or REPO_ROOT} failed: {result.stderr.decode().strip()}")
    return result.stdout


def load_json(path: Path, default=None):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text())
    except ValueError as exc:
        raise DriverError(f"{path} is not valid JSON: {exc}") from exc


def check_pins() -> dict:
    rc, pins = toolchain_pin.report()
    if rc != 0:
        raise DriverError(
            "toolchain check failed (see the errors above); nothing was submitted"
        )
    return pins


def head_and_clean(paths: tuple[str, ...] = CLEAN_PATHS) -> str:
    """HEAD's sha, after refusing a tree with uncommitted changes under the
    paths the job replays."""
    if git("status", "--porcelain", "--", *paths).strip():
        raise DriverError(
            f"{' or '.join(paths)} has uncommitted changes: the job runs the "
            "committed tree, so commit first"
        )
    return git("rev-parse", "HEAD")


def upstream(key: str, pins: dict) -> tuple[Path, str]:
    """A checkout holding the pinned commit of ``wafer_space.<key>``."""
    spec = pins["wafer_space"][key]
    clone = WORK_DIR / "upstream" / spec["repo"].rsplit("/", 1)[-1]
    if not (clone / ".git").exists():
        clone.mkdir(parents=True, exist_ok=True)
        git("init", "-q", cwd=clone)
        git("remote", "add", "origin", spec["repo"], cwd=clone)
    present = ["git", "cat-file", "-e", spec["commit"] + "^{commit}"]
    if subprocess.run(present, cwd=clone, capture_output=True).returncode != 0:
        say(f"fetching {spec['repo']} @ {spec['commit'][:7]}")
        shallow = ["git", "fetch", "-q", "--depth", "1", "origin", spec["commit"]]
        if subprocess.run(shallow, cwd=clone, capture_output=True).returncode != 0:
            git("fetch", "-q", "origin", cwd=clone)
    git("cat-file", "-e", spec["commit"] + "^{commit}", cwd=clone)
    return clone, spec["commit"]


def stored_layouts(paths: tuple[str, ...], scratch: Path) -> dict[str, Path]:
    """Every staged layout under ``paths`` that the tree holds by artifact-store
    manifest, put in ``scratch`` by ``stored_layout.fetch`` and verified by
    sha256 (archive name -> file). No custody, for a copy already in scratch
    too, or a failed retrieval refuses the submit."""
    fetched: dict[str, Path] = {}
    try:
        for name, stored in stored_layout.selected(REPO_ROOT).items():
            if any(name == path or name.startswith(f"{path}/") for path in paths):
                fetched[name] = stored_layout.fetch(REPO_ROOT, stored, scratch)
    except stored_layout.StoredLayoutError as exc:
        raise DriverError(f"{exc}; nothing was submitted") from exc
    return fetched


def stage_tarball(
    commit: str,
    vendors: dict,
    extra: dict,
    dest: Path,
    paths: tuple[str, ...] = ARCHIVE_PATHS,
    exclude: tuple[str, ...] = (),
) -> str:
    """HEAD's ``paths`` less ``RECORD_EXCLUDES`` and ``exclude``, plus
    ``vendors`` (prefix -> (clone, sha)) and ``extra`` (archive name -> path),
    gzipped to ``dest``; returns its sha256. ``exclude`` names the paths
    ``extra`` replaces, so a committed copy never travels beside them."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        bare = Path(tmp) / "source.tar"
        excludes = (*RECORD_EXCLUDES, *(f":(exclude){path}" for path in exclude))
        git("archive", "--format=tar", "-o", str(bare), commit, *paths, *excludes)
        if vendors or extra:
            with tarfile.open(bare, "a") as tar:
                for prefix, (clone, sha) in vendors.items():
                    data = subprocess.run(
                        ["git", "-C", str(clone), "archive", "--format=tar", sha],
                        check=True,
                        stdout=subprocess.PIPE,
                    ).stdout
                    with tarfile.open(fileobj=io.BytesIO(data)) as source:
                        for member in source.getmembers():
                            member.name = f"{prefix}/{member.name}"
                            stream = source.extractfile(member) if member.isfile() else None
                            tar.addfile(member, stream)
                for name, path in extra.items():
                    tar.add(path, arcname=name)
        with (
            open(bare, "rb") as source,
            open(dest, "wb") as raw,
            gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6, mtime=0) as out,
        ):
            shutil.copyfileobj(source, out, 1 << 20)
    return records.sha256_file(dest)


def submitter_command(*args: str) -> list[str]:
    if not SUBMITTER.is_file():
        raise DriverError(
            f"repo-script-submit.py not found at {SUBMITTER}; set REPO_SCRIPT_SUBMIT"
        )
    return [sys.executable, str(SUBMITTER), *args]


def _stage_precheck(args, extra: dict, staged: dict) -> list[str]:
    gds = Path(args.gds).resolve()
    if not gds.is_file():
        raise DriverError(f"no GDS at {gds}")
    if len(args.id) != 8 or any(c not in "0123456789ABCDEF" for c in args.id):
        raise DriverError(
            "--id must be exactly 8 upper-case hex characters (precheck.py's rule)"
        )
    name = f"layout/precheck/in/{args.label}{gds.suffix}"
    extra[name] = gds
    staged["input"] = {
        "label": args.label,
        "sha256": records.sha256_file(gds),
        "bytes": gds.stat().st_size,
    }
    return precheck_job_args(
        name, STAGES["precheck"]["output"], args.id, args.cob, args.threads, args.workers
    )


def precheck_job_args(gds, outdir, chip_id, cob, threads, workers) -> list[str]:
    """The argument list of layout/jobs/precheck.sh: GDS and OUTDIR come first."""
    args = [gds, outdir, "--id", chip_id]
    if cob:
        args.append("--cob")
    for flag, value in (("threads", threads), ("workers", workers)):
        if value:
            args += [f"--{flag}", value]
    return args


def _stage_lvs(args, extra: dict, staged: dict) -> list[str]:
    gds = Path(args.gds).resolve()
    if not gds.is_file():
        raise DriverError(f"no GDS at {gds}")
    gds_arc = f"layout/lvs/in/{args.label}{gds.suffix}"
    extra[gds_arc] = gds

    pnl_arc = ""
    def_arc = ""
    if getattr(args, "pnl", ""):
        pnl = Path(args.pnl).resolve()
        if not pnl.is_file():
            raise DriverError(f"no PNL Verilog at {pnl}")
        pnl_arc = f"layout/lvs/in/{args.label}.pnl.v"
        extra[pnl_arc] = pnl
        net_info = {
            "kind": "pnl",
            "sha256": records.sha256_file(pnl),
            "bytes": pnl.stat().st_size,
        }
    else:
        def_path = Path(args.def_file).resolve()
        if not def_path.is_file():
            raise DriverError(f"no DEF at {def_path}")
        def_arc = f"layout/lvs/in/{args.label}.def"
        extra[def_arc] = def_path
        net_info = {
            "kind": "def",
            "sha256": records.sha256_file(def_path),
            "bytes": def_path.stat().st_size,
        }

    ip_root_str = getattr(args, "ip_root", "") or ""
    ip_override_count = 0
    if ip_root_str:
        ip_root = Path(ip_root_str).resolve()
        if not ip_root.is_dir():
            raise DriverError(f"no IP root directory at {ip_root}")
        for pattern in ("*/spice/*.spice", "*/lef/*.lef"):
            for src_file in sorted(ip_root.glob(pattern)):
                if src_file.is_file():
                    rel_arc = f"ip/{src_file.relative_to(ip_root).as_posix()}"
                    extra[rel_arc] = src_file
                    ip_override_count += 1
        if ip_override_count == 0:
            raise DriverError(f"no */spice/*.spice or */lef/*.lef found under {ip_root}")

    staged["input"] = {
        "label": args.label,
        "sha256": records.sha256_file(gds),
        "bytes": gds.stat().st_size,
        "netlist": net_info,
    }
    if ip_root_str:
        staged["input"]["ip_root"] = str(Path(ip_root_str).resolve())
        staged["input"]["ip_staged_files"] = ip_override_count
    return lvs_job_args(
        gds_arc,
        STAGES["lvs"]["output"],
        pnl=pnl_arc,
        def_file=def_arc,
        threads=args.threads,
        break_pin=args.break_pin,
        require_vpp_dw2ps=args.require_vpp_dw2ps,
    )


def lvs_job_args(
    gds: str,
    outdir: str,
    *,
    pnl: str = "",
    def_file: str = "",
    threads: str = "",
    break_pin: str = "",
    require_vpp_dw2ps: bool = True,
) -> list[str]:
    """The argument list of layout/jobs/lvs.sh: GDS and OUTDIR come first."""
    args = [gds, outdir]
    if pnl:
        args += ["--pnl", pnl]
    elif def_file:
        args += ["--def", def_file]
    if not require_vpp_dw2ps:
        args.append("--no-require-vpp-dw2ps")
    for flag, value in (("threads", threads), ("break-pin", break_pin)):
        if value:
            args += [f"--{flag}", value]
    return args


def check_image_profile(profile: str, on_demand: bool) -> None:
    """Refuse, before the tarball is staged, the one profile and capacity
    combination the submitter refuses later: ``heavylong`` has no
    on-demand capacity."""
    if profile == "heavylong" and on_demand:
        raise DriverError(
            "heavylong runs on Spot capacity only: drop --on-demand, or ask "
            "for --image-profile heavy"
        )


def cmd_submit(stage: str, args: argparse.Namespace) -> int:
    check_image_profile(args.image_profile, args.on_demand)
    pins = check_pins()
    spec = STAGES[stage]
    commit = head_and_clean(spec.get("clean", CLEAN_PATHS))
    group = args.group or f"ws3-{stage}-{now():%Y%m%dT%H%M%SZ}"
    extra: dict = {}
    job_args: list[str] = []
    staged = {
        "stage": stage,
        "group": group,
        "commit": commit,
        "submitted_utc": now().isoformat(),
        "capacity": "on-demand" if args.on_demand else "spot",
    }
    if stage == "precheck":
        job_args = _stage_precheck(args, extra, staged)
    elif stage == "lvs":
        job_args = _stage_lvs(args, extra, staged)
    vendors = (
        {f"{VENDOR}/{spec['upstream']}": upstream(spec["upstream"], pins)}
        if spec.get("upstream")
        else {}
    )
    archive_paths = spec.get("paths", ARCHIVE_PATHS)
    if stage == "lvs" and getattr(args, "ip_root", ""):
        archive_paths = tuple(p for p in archive_paths if p != "ip")
    stored = stored_layouts(archive_paths, WORK_DIR / "stored" / group)
    extra.update(stored)
    if stored:
        staged["stored_layouts"] = {
            name: records.sha256_file(path) for name, path in stored.items()
        }
    tarball = WORK_DIR / "tarballs" / f"{group}.tar.gz"
    staged["tarball_sha256"] = stage_tarball(
        commit, vendors, extra, tarball, paths=archive_paths, exclude=tuple(stored)
    )
    staged["tarball_bytes"] = tarball.stat().st_size
    staged["pins"] = pins
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (RUNS_DIR / f"{group}.submit.json").write_text(
        json.dumps(staged, indent=2, sort_keys=True) + "\n"
    )
    say(
        f"staged {tarball} ({staged['tarball_bytes']} bytes, sha256 {staged['tarball_sha256'][:12]})"
    )
    command = submitter_command(
        *submitter_args(
            tarball=tarball,
            commit=commit,
            group=group,
            script=spec["script"],
            output=spec["output"],
            job_args=job_args,
            timeout=args.timeout,
            dry_run=args.dry_run,
            wait=args.wait,
            on_demand=args.on_demand,
            image_profile=args.image_profile,
            issue=spec.get("issue", ISSUE),
        )
    )
    return subprocess.run(command, cwd=REPO_ROOT).returncode


def submitter_args(
    *,
    tarball: Path,
    commit: str,
    group: str,
    script: str,
    output: str,
    job_args: list[str],
    timeout: int,
    dry_run: bool,
    wait: int,
    on_demand: bool = False,
    image_profile: str = DEFAULT_IMAGE_PROFILE,
    issue: str = ISSUE,
) -> list[str]:
    """The submitter's argv. A shard's argument list is one option value
    (``--shard=...``): a list that starts with ``--`` would otherwise be read
    as the submitter's own flag."""
    argv = [
        "--tarball",
        str(tarball),
        "--commit",
        commit,
        "--repo",
        REPO_SLUG,
        "--issue",
        issue,
        "--script",
        script,
        "--output",
        output,
        "--wait-for-capacity",
        CAPACITY_WAIT,
        "--out",
        str(RUNS_DIR / group),
        "--group",
        group,
        "--requirements",
        "",
        "--image-profile",
        image_profile,
    ]
    if on_demand:
        argv += ["--capacity", "on-demand"]
    if job_args:
        argv.append(f"--shard={shlex.join(job_args)}")
    if timeout:
        argv += ["--timeout", str(timeout)]
    argv += ["--dry-run"] if dry_run else []
    argv += ["--wait", str(wait)] if wait else ["--no-wait"]
    return argv


def cmd_collect(args: argparse.Namespace) -> int:
    command = submitter_command(
        "--collect",
        args.group,
        "--out",
        str(RUNS_DIR / args.group),
        "--wait",
        str(args.wait),
    )
    return subprocess.run(command, cwd=REPO_ROOT).returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="layout.spot", description=__doc__.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="stage", required=True)
    for stage in STAGES:
        stage_p = sub.add_parser(stage)
        stage_sub = stage_p.add_subparsers(dest="action", required=True)
        stage_sub.add_parser(
            "check", help="validate the pins and the pinned klt commands"
        )
        submit_p = stage_sub.add_parser(
            "submit", help="stage one tarball and launch it"
        )
        submit_p.add_argument("--group", default="")
        submit_p.add_argument(
            "--dry-run",
            action="store_true",
            help="stage the tarball only: touch no AWS, launch nothing",
        )
        submit_p.add_argument(
            "--timeout",
            type=int,
            default=0,
            help="per-job cap in seconds (default: the image profile's)",
        )
        submit_p.add_argument(
            "--on-demand",
            action="store_true",
            help="launch on on-demand capacity: for a job Spot reclaimed, or "
            "one that cannot be sharded to fit between reclaims",
        )
        submit_p.add_argument(
            "--image-profile",
            choices=IMAGE_PROFILES,
            default=DEFAULT_IMAGE_PROFILE,
            help="heavy (default: 7200 s per job) or heavylong (28800 s, Spot "
            "capacity only): a precheck on a populated die asks for heavylong",
        )
        submit_p.add_argument(
            "--wait",
            type=int,
            default=0,
            help="poll this many seconds after launch instead of returning",
        )
        if stage == "precheck":
            submit_p.add_argument("--gds", required=True)
            submit_p.add_argument("--label", required=True)
            submit_p.add_argument(
                "--cob",
                action=argparse.BooleanOptionalAction,
                default=True,
                help="run the COB checks (default): the die ships chip-on-board, "
                "so every precheck checks the pad openings against the slot's "
                "golden mask; --no-cob is for a run that is never the die's",
            )
            submit_p.add_argument("--id", default="FFFFFFFF")
            submit_p.add_argument("--threads", default="")
            submit_p.add_argument("--workers", default="")
        elif stage == "lvs":
            submit_p.add_argument("--gds", required=True)
            net_src = submit_p.add_mutually_exclusive_group(required=True)
            net_src.add_argument("--pnl", default="", help="powered gate-level Verilog (.pnl.v)")
            net_src.add_argument("--def", dest="def_file", default="", help="OpenROAD routed DEF (.def)")
            submit_p.add_argument("--label", required=True)
            submit_p.add_argument("--ip-root", default="", help="optional external ip/ directory supplying */spice/*.spice and */lef/*.lef")
            submit_p.add_argument("--threads", default="")
            submit_p.add_argument("--break-pin", default="", help="optional open-pin negative control INST.PIN")
            submit_p.add_argument(
                "--require-vpp-dw2ps",
                action=argparse.BooleanOptionalAction,
                default=True,
                help="require east 3 (VPP) to use gf180mcu_ws_ip__vpp_hv_pad_dw2ps (default: true)",
            )
        collect_p = stage_sub.add_parser(
            "collect", help="wait for the group and collect it"
        )
        collect_p.add_argument("group")
        collect_p.add_argument("--wait", type=int, default=540)
        if STAGES[stage].get("records") is not None:
            record_p = stage_sub.add_parser(
                "record", help="verify a collected shard, write one record"
            )
            record_p.add_argument("shard")
            record_p.add_argument("--group", default="")
            if stage == "build":
                record_p.add_argument("--label", help="defaults to die")
                record_p.add_argument("--no-artifact", action="store_true")
                record_p.add_argument("--as-die", action="store_true")
            elif stage in IS_DIE_STAGES:
                record_p.add_argument("--is-die", action="store_true")
        if stage in DIE_STAGES:
            is_die_p = stage_sub.add_parser(
                "is-die",
                help="point layout/die.json at a record committed earlier",
            )
            is_die_p.add_argument("record_id")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.action == "check":
            return toolchain_pin.main(["--check"])
        if args.action == "submit":
            return cmd_submit(args.stage, args)
        if args.action == "collect":
            return cmd_collect(args)
        if args.action == "record":
            from layout import spot_record

            return spot_record.cmd_record(args)
        if args.action == "is-die":
            from layout import spot_record

            return spot_record.cmd_is_die(args)
    except (
        DriverError,
        records.RecordExists,
        toolchain_pin.PinError,
        ValueError,
        OSError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 2


if __name__ == "__main__":
    # Register __main__ as layout.spot so lazy `from layout import spot_record`
    # shares DriverError and module globals when run via `python3 -m layout.spot`.
    sys.modules.setdefault("layout.spot", sys.modules[__name__])
    sys.exit(main())
