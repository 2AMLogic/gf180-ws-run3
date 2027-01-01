#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Staged layouts over the per-file limit: held by artifact-store manifest, not in Git.

A generated file larger than `LIMIT_BYTES` as produced is held in the fleet artifact
store. For a staged macro view this module is the one place that knows how:

  * Git keeps one manifest and one summary per revision under `ip/<macro>/stored/`,
    written once and never edited, and `ip/<macro>/provenance.json` selects a pair
    under `stored_outputs` (`hold_output`, `selected`).
  * A stage script takes a sibling's store-held GDS from its published release asset,
    and only when the uncompressed bytes hash to the pin in the script and to the
    sibling's own manifest entry (`sibling_gds`).
  * A consumer that reads the bytes fetches them with `klt artifact get` first
    (`fetch`); a record or check that stands on them also needs custody (`custody`,
    `for_check`): broker-backed `klt artifact verify MANIFEST` reporting that exact
    entry `ok`. Schema validation, `verify --local`, a matching summary or a
    regenerated hash never show custody.
  * A regeneration check compares a regenerated file with the manifest entry of a
    stored output, which needs no store, or with the tracked file of one that stays
    in Git (`check_regenerated`).

The layouts in `IN_GIT_BEFORE_RULE` were already in Git when the rule took effect
and stay there; nothing here moves or rewrites them.

    python3 ip/stored_layout.py fetch     # every stored layout at its tree path
    python3 ip/stored_layout.py custody   # broker-backed verify of every selected entry

Only the standard library is used, so the Spot build job can run `fetch`.
"""

from __future__ import annotations

import argparse
import atexit
import gzip
import hashlib
import json
import os
import posixpath
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
# A generated file larger than this, as produced, is held in the store. Compressing or
# splitting a file to fit does not make it committable.
LIMIT_BYTES = 5_000_000
GDS_MEDIA_TYPE = "application/x-gdsii"
SUMMARY_SCHEMA = "gf180-ws-run3.stored-layout/1"
BROKER_ENV = "KLT_ARTIFACT_BROKER"
# Staged layouts over the limit that were in Git when the rule took effect
# (2027-01-01), by the sha256 committed then. They stay; any other output over the
# limit is held in the store. The list is history: it is not edited when one moves.
IN_GIT_BEFORE_RULE = {
    "ip/antifuse_macro/gds/antifuse_macro.gds": "3efe7d8c2815ddfde8a5901bf2b12f00cc48cb797fba8a6a53c5e0a93c624d93",
    "ip/cryo_char_block/gds/cryo_char_block.gds": "60ccf85a5afc89924df4b647fa2510fc0d8dfc0840cbb3f0ba37672e7dc4d570",
    "ip/rf_char_block/gds/rf_char_block.gds": "db5f5d6eaf9d7a26d867d0fd0bef7dc47580edc9b63049e8fec62afd4f44b59c",
}
GITIGNORE_HEADING = "# Staged layouts held in the artifact store (ip/stored_layout.py): fetched, never committed"

_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_ENTRY_REQUIRED = ("sha256", "size", "kind", "producer", "uri")
_ENTRY_OPTIONAL = ("name", "media_type")
_RELEASE_ASSET = re.compile(r"https://github\.com/[^/\s]+/[^/\s]+/releases/download/[^/\s]+/[^/\s]+\Z")


class StoredLayoutError(RuntimeError):
    """A stored layout cannot be staged, fetched or checked; the caller stops."""


class CustodyError(StoredLayoutError):
    """The broker did not report the selected entry `ok`."""


@dataclass(frozen=True)
class Stored:
    """One output `provenance.json` holds in the store. Paths are repository-relative."""

    path: str  # where the file would be in the tree; also the manifest entry's name
    sha256: str
    size: int
    manifest: str
    summary: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def run_klt(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Run `klt`. The one seam to the store: tests replace it, nothing else reaches a broker."""
    klt = shutil.which("klt")
    if klt is None:
        raise StoredLayoutError(f"klt is not on PATH, so `klt {shlex.join(args[:2])}` cannot run")
    return subprocess.run([klt, *args], cwd=cwd, capture_output=True, text=True, check=False)


def store_configured() -> bool:
    """Whether this host names an artifact broker and has `klt` to reach it."""
    return bool(os.environ.get(BROKER_ENV)) and shutil.which("klt") is not None


def _tail(proc: subprocess.CompletedProcess) -> str:
    lines = ((proc.stderr or "") + (proc.stdout or "")).strip().splitlines()
    return lines[-1] if lines else "no output"


# --------------------------------------------------------------------------
# Manifests
# --------------------------------------------------------------------------


def load_manifest(path: Path) -> dict:
    """Read a manifest and hold it to the entry shape `klt artifact` writes."""
    try:
        manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StoredLayoutError(f"cannot read manifest {path}: {exc}") from None
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != 1
        or not isinstance(manifest.get("entries"), list)
    ):
        raise StoredLayoutError(f"manifest {path} is not {{schema_version: 1, entries: [...]}}")
    for index, entry in enumerate(manifest["entries"]):
        problems = []
        if not isinstance(entry, dict):
            problems.append("not an object")
        else:
            sha256, uri, size = entry.get("sha256"), entry.get("uri"), entry.get("size")
            if any(field not in entry for field in _ENTRY_REQUIRED) or set(entry) - {*_ENTRY_REQUIRED, *_ENTRY_OPTIONAL}:
                problems.append("missing or unknown field")
            if not isinstance(sha256, str) or not _SHA256.match(sha256):
                problems.append("sha256 is not 64 lowercase hex digits")
            elif not isinstance(uri, str) or not uri.startswith("artifact:") or not uri.endswith(sha256):
                problems.append("uri is not artifact:<key ending in the sha256>")
            if isinstance(size, bool) or not isinstance(size, int) or size < 1:
                problems.append("size is not a positive integer")
        if problems:
            raise StoredLayoutError(f"manifest {path} entry {index}: {'; '.join(problems)}")
    return manifest


def entry_named(manifest: Path, name: str) -> dict:
    """The one entry `manifest` holds for `name`: none is missing, two digests conflict."""
    entries = [entry for entry in load_manifest(manifest)["entries"] if entry.get("name") == name]
    if not entries:
        raise StoredLayoutError(f"manifest {manifest} has no entry named {name}")
    if len({entry["sha256"] for entry in entries}) != 1:
        raise StoredLayoutError(f"manifest {manifest} holds conflicting entries named {name}")
    return entries[0]


# --------------------------------------------------------------------------
# Staging input: a sibling's store-held GDS, taken from its release asset
# --------------------------------------------------------------------------


def read_asset(path: Path) -> bytes:
    """A release asset's uncompressed bytes. Gzip is known by its magic, not its name."""
    data = Path(path).read_bytes()
    if data[:2] != b"\x1f\x8b":
        return data
    try:
        return gzip.decompress(data)
    except (OSError, EOFError, zlib.error) as exc:
        raise StoredLayoutError(f"release asset {path} is a corrupt gzip stream: {exc}") from None


def pinned_asset(asset: Path, sibling_manifest: Path, name: str, pin: str) -> Path:
    """A scratch copy of the uncompressed release asset, accepted only when its sha256
    equals `pin`, which equals the sibling's manifest entry for `name`."""
    entry = entry_named(sibling_manifest, name)
    if entry["sha256"] != pin:
        raise StoredLayoutError(
            f"sibling manifest {sibling_manifest} holds {name} as {entry['sha256']}, which conflicts with the pin {pin}"
        )
    data = read_asset(asset)
    actual = hashlib.sha256(data).hexdigest()
    if actual != pin:
        raise StoredLayoutError(f"SHA-256 mismatch on release asset {asset}: expected {pin}, got {actual}")
    scratch = Path(tempfile.mkdtemp(prefix="staged_asset_"))
    atexit.register(shutil.rmtree, scratch, True)
    copy = scratch / posixpath.basename(name)
    copy.write_bytes(data)
    return copy


def add_stage_arguments(parser: argparse.ArgumentParser) -> None:
    """The options every stage script of a layout over the limit takes."""
    parser.add_argument(
        "--gds-asset",
        type=Path,
        help="the sibling's published release asset for its GDS, plain or gzip, when the sibling holds "
        "the layout in the artifact store and not in its tree (needs --sibling-manifest)",
    )
    parser.add_argument(
        "--sibling-manifest",
        type=Path,
        help="the sibling's manifest for that GDS at the pinned commit; its entry must equal the pin",
    )
    parser.add_argument(
        "--release-asset",
        help="URL of the GitHub release asset that publishes a staged output this run moves to the store",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="regeneration check: stage into a scratch tree and compare with what is recorded; write nothing",
    )


def sibling_gds(args: argparse.Namespace, name: str, pin: str) -> Path | None:
    """The verified GDS from `--gds-asset`, or None when the GDS is read from the sibling's tree."""
    if args.gds_asset is None and args.sibling_manifest is None:
        return None
    if args.gds_asset is None or args.sibling_manifest is None:
        raise StoredLayoutError("--gds-asset and --sibling-manifest are given together or not at all")
    return pinned_asset(args.gds_asset, args.sibling_manifest, name, pin)


# --------------------------------------------------------------------------
# Staged outputs held in the store
# --------------------------------------------------------------------------


def selected(root: Path = REPO_ROOT) -> dict[str, Stored]:
    """Every output a staged macro's `provenance.json` holds in the store, by tree path.

    Each is bound here, with no store access, to its committed manifest entry and
    summary: the three name the same bytes or the caller stops."""
    root = Path(root)
    found: dict[str, Stored] = {}
    for prov_path in sorted((root / "ip").glob("*/provenance.json")):
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        macro = prov_path.parent.relative_to(root).as_posix()
        for rel, ref in (prov.get("stored_outputs") or {}).items():
            path = posixpath.normpath(f"{macro}/{rel}")
            try:
                digest = prov["generated_outputs_sha256"][rel]
                entry = entry_named(root / ref["manifest"], path)
                output = json.loads((root / ref["summary"]).read_text(encoding="utf-8"))["output"]
                agree = entry["sha256"] == digest == output["sha256"] and output["name"] == path
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise StoredLayoutError(f"{prov_path.relative_to(root)} does not record {path} as stored: {exc!r}") from exc
            if not agree:
                raise StoredLayoutError(
                    f"{prov_path.relative_to(root)}, {ref['manifest']} and {ref['summary']} do not name the same bytes for {path}"
                )
            found[path] = Stored(path, digest, entry["size"], ref["manifest"], ref["summary"])
    return found


def custody(root: Path, stored: Stored) -> None:
    """Raise unless broker-backed `klt artifact verify MANIFEST` reports this exact output `ok`.

    The store is asked every time: the broker fetches the stored bytes and re-hashes
    them. A refusal, a report without the selected entry, any status but `ok` for it,
    or a `--local` report denies custody, whatever another entry's status is."""
    proc = run_klt(["artifact", "verify", str(Path(root) / stored.manifest), "--format", "json"], cwd=Path(root))
    try:
        report = json.loads(proc.stdout or "")
    except ValueError:
        report = None
    if proc.returncode not in (0, 3) or not isinstance(report, dict) or not isinstance(report.get("entries"), list):
        raise CustodyError(
            f"no custody of {stored.path}: broker-backed verify of {stored.manifest} gave no report "
            f"(exit {proc.returncode}: {_tail(proc)})"
        )
    if report.get("mode") == "local":
        raise CustodyError(f"no custody of {stored.path}: a local verify never contacts the store")
    hits = [
        entry
        for entry in report["entries"]
        if isinstance(entry, dict) and entry.get("sha256") == stored.sha256 and entry.get("name") == stored.path
    ]
    status = hits[0].get("status") if len(hits) == 1 else "no result"
    if status != "ok":
        raise CustodyError(f"no custody of {stored.path} ({stored.sha256}): the broker reports {status}, not ok")


def fetch(root: Path, stored: Stored, dest: Path | None = None) -> Path:
    """The stored output at `dest` (default: its tree path), holding the selected bytes.

    A file that already hashes to the selected digest is left alone, as `klt artifact
    get --all` leaves it. Anything else at the path is a stale revision and is removed
    before `klt artifact get` runs, so a failed retrieval leaves no bytes to read."""
    path = Path(dest) if dest is not None else Path(root) / stored.path
    if path.is_file():
        if sha256_file(path) == stored.sha256:
            return path
        path.unlink()
    proc = run_klt(["artifact", "get", f"{Path(root) / stored.manifest}#{stored.sha256}", "-o", str(path)], cwd=Path(root))
    if proc.returncode != 0:
        raise StoredLayoutError(f"klt artifact get of {stored.path} failed (exit {proc.returncode}: {_tail(proc)})")
    if not path.is_file() or sha256_file(path) != stored.sha256:
        path.unlink(missing_ok=True)
        raise StoredLayoutError(f"{stored.path} as fetched does not hash to the selected {stored.sha256}")
    return path


def for_check(root: Path, path: Path) -> Path:
    """The file a check that reads layout bytes opens. A tracked file is returned as
    it is; a stored one only after custody and `klt artifact get`."""
    path = Path(path)
    try:
        rel = path.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return path
    stored = selected(root).get(rel)
    if stored is None:
        return path
    custody(root, stored)
    return fetch(root, stored)


def command_line(script: str, argv: list[str] | None) -> str:
    """A stage script's command for a summary, with host paths cut to their last component."""
    args = sys.argv[1:] if argv is None else argv
    words = ["/".join(Path(script).resolve().parts[-4:]), *(Path(arg).name if os.path.exists(arg) else arg for arg in args)]
    return shlex.join(words)


def hold_output(
    root: Path,
    staged_root: Path,
    rel: str,
    *,
    klayout_version: str,
    design_revision: dict,
    inputs: dict,
    command: str,
    checks: dict,
    release_asset: str | None,
) -> dict | None:
    """Hold the freshly staged output `staged_root/rel` in the store when it is over the limit.

    The record is written under `root`; the output itself is not, so a refusal leaves
    the layout the tree already has (`install` puts the new one in place afterwards).
    Returns the `stored_outputs` value for `provenance.json`, or None for a file that
    stays in Git. The value is returned only once the broker reports the entry `ok`, so
    a record never selects an entry without custody. A revision is recorded once: its
    manifest and summary are never rewritten, and another revision at the same path
    gets its own pair."""
    root, path = Path(root), Path(staged_root) / rel
    digest, size = sha256_file(path), path.stat().st_size
    if size <= LIMIT_BYTES or IN_GIT_BEFORE_RULE.get(rel) == digest:
        return None
    base = f"{posixpath.dirname(posixpath.dirname(rel))}/stored/{path.name}.{digest[:12]}"
    ref = {"manifest": f"{base}.manifest.json", "summary": f"{base}.summary.json"}
    manifest, summary = root / ref["manifest"], root / ref["summary"]
    recorded = summary.exists()
    if not recorded and not (release_asset and _RELEASE_ASSET.match(release_asset)):
        raise StoredLayoutError(
            f"{rel} is {size} bytes, over the {LIMIT_BYTES}-byte limit: it moves to the artifact store, "
            "and the same change publishes it. Pass --release-asset with the GitHub release download URL"
        )
    if not manifest.exists():
        manifest.parent.mkdir(parents=True, exist_ok=True)
        put = ["artifact", "put", str(path), "--manifest", str(manifest), "--name", rel, "--media-type", GDS_MEDIA_TYPE]
        proc = run_klt([*put, "--producer-tool", "klayout", "--producer-version", klayout_version], cwd=root)
        if proc.returncode != 0:
            raise StoredLayoutError(f"klt artifact put of {rel} failed (exit {proc.returncode}: {_tail(proc)})")
    entry = entry_named(manifest, rel)
    if (entry["sha256"], entry["size"]) != (digest, size):
        raise StoredLayoutError(f"{ref['manifest']} does not hold the staged {rel} ({digest}, {size} bytes)")
    custody(root, Stored(rel, digest, size, ref["manifest"], ref["summary"]))
    if not recorded:
        pins = json.loads((root / "layout" / "toolchain.json").read_text(encoding="utf-8"))
        record = {
            "schema": SUMMARY_SCHEMA,
            "output": {"name": rel, "sha256": digest, "size": size, "media_type": GDS_MEDIA_TYPE},
            "manifest": manifest.name,
            "release_asset": {"url": release_asset, "sha256_uncompressed": digest},
            "design_revision": design_revision,
            "inputs": inputs,
            "pins": {
                "klayout": klayout_version,
                "klt_install": pins["klt_install"],
                "pdk": pins["wafer_space"]["pdk"],
            },
            "command": command,
            "checks": checks,
        }
        with open(summary, "x", encoding="utf-8") as handle:
            handle.write(json.dumps(record, indent=2) + "\n")
        ignore = root / ".gitignore"
        lines = ignore.read_text(encoding="utf-8").splitlines() if ignore.is_file() else []
        if f"/{rel}" not in lines:
            lines += [] if GITIGNORE_HEADING in lines else ["", GITIGNORE_HEADING]
            ignore.write_text("\n".join([*lines, f"/{rel}"]) + "\n", encoding="utf-8")
        print(f"{rel} is held in the artifact store as {ref['manifest']}; it is not committed (`git rm --cached {rel}` if tracked)")
    return ref


# --------------------------------------------------------------------------
# Staging into a scratch tree, and the regeneration check
# --------------------------------------------------------------------------


def scratch_root(root: Path, macro_dir: str) -> Path:
    """The scratch tree a stage script writes its outputs into: the macro's committed
    views without its layouts. The repository is written only by `install`, once the
    outputs are accepted, and never under `--check`."""
    scratch = Path(tempfile.mkdtemp(prefix="stage_"))
    atexit.register(shutil.rmtree, scratch, True)
    (scratch / macro_dir).mkdir(parents=True)
    if (Path(root) / macro_dir).is_dir():
        ignore = shutil.ignore_patterns("gds", "stored", "script")
        shutil.copytree(Path(root) / macro_dir, scratch / macro_dir, ignore=ignore, dirs_exist_ok=True)
    (scratch / "src").mkdir()
    return scratch


def install(root: Path, staged_root: Path, paths: list[str]) -> None:
    """Copy staged outputs from the scratch tree into the repository, in the order given."""
    for rel in paths:
        dest = Path(root) / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(staged_root) / rel, dest)


def check_regenerated(root: Path, regenerated_root: Path, paths: list[str], klayout_version: str) -> None:
    """Compare regenerated outputs with what is recorded, with no store access.

    An output held in the store is compared by sha256 with its manifest entry, a
    digest recorded when the revision was stored and not by the run under check. A
    file that stays in Git is compared with the tracked file. Any mismatch raises.

    The bytes KLayout writes can differ between its versions, so a mismatch names the
    version running and the one the summary records, when there is one."""
    stored = selected(root)
    drift = []
    for rel in paths:
        fresh = Path(regenerated_root) / rel
        if rel in stored:
            actual = sha256_file(fresh)
            if actual != stored[rel].sha256:
                summary = json.loads((Path(root) / stored[rel].summary).read_text(encoding="utf-8"))
                recorded = (summary.get("pins") or {}).get("klayout", "unknown")
                message = (
                    f"{rel}: regenerated {actual} under KLayout {klayout_version}, "
                    f"manifest entry {stored[rel].sha256} recorded under KLayout {recorded}"
                )
                if recorded != klayout_version:
                    message += f" (not comparable across versions: repeat under KLayout {recorded})"
                drift.append(message)
        elif not (Path(root) / rel).is_file() or (Path(root) / rel).read_bytes() != fresh.read_bytes():
            drift.append(
                f"{rel}: bytes regenerated under KLayout {klayout_version} differ from the tracked file, "
                "which does not record the version that wrote it"
            )
    if drift:
        raise StoredLayoutError("regeneration check failed: " + "; ".join(drift))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("fetch", "custody"))
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        layouts = selected(args.root)
        for stored in layouts.values():
            if args.action == "custody":
                custody(args.root, stored)
            else:
                fetch(args.root, stored)
            print(f"stored layout {stored.path} sha256 {stored.sha256}: {args.action} ok")
    except (StoredLayoutError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if not layouts:
        print("no staged layout is held in the artifact store")
    return 0


if __name__ == "__main__":
    sys.exit(main())
