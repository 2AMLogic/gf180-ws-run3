#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Record and validate versioned shippable dies (`A.0`, `A.1`, ..., `B.0`, ...).

Each recorded version pairs:
  1. a passing Spot build record (`layout/build/records/<id>/`) and its GDS sha256,
  2. a passing COB Spot precheck record (`layout/precheck/records/<id>/`) of that
     same GDS sha256 (`options.cob == True` and `KLayout.CheckPadMask` passing),
  3. a top-level PNG render at `docs/renders/<version>.png` (copied from Spot's
     pre-filler `build/out/chip_top.png` via `--png`, or rendered on demand from
     `chip_top.gds` via `--gds` using `scripts/render_die.py`),
and updates `docs/versions.json` plus the delimited `Shippable versions` gallery
section in `README.md`.

Run without arguments (or with `check`) to validate the committed manifest,
renders, records, and `README.md` section.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from layout import records as layout_records  # noqa: E402
from layout import spot_record  # noqa: E402

SCHEMA_VERSIONS = "gf180-ws-run3.versions/1"
VERSION_RE = re.compile(r"([AB])\.([0-9]+)\Z")
SHA40_RE = re.compile(r"[0-9a-f]{40}\Z")
SHA64_RE = re.compile(r"[0-9a-f]{64}\Z")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

BEGIN_MARKER = "<!-- BEGIN SHIPPABLE VERSIONS -->"
END_MARKER = "<!-- END SHIPPABLE VERSIONS -->"

DEFAULT_MANIFEST = REPO_ROOT / "docs" / "versions.json"
DEFAULT_README = REPO_ROOT / "README.md"
DEFAULT_RENDERS_DIR = REPO_ROOT / "docs" / "renders"
DEFAULT_LAYOUT_DIR = REPO_ROOT / "layout"
RENDER_SCRIPT = REPO_ROOT / "scripts" / "render_die.py"


class VersionError(RuntimeError):
    """Raised when a version record or manifest fails validation."""


def version_sort_key(version: str) -> tuple[str, int]:
    match = VERSION_RE.fullmatch(version)
    if not match:
        raise VersionError(
            f"invalid version {version!r}: expected 'A.<N>' or 'B.<N>' (e.g. 'A.0')"
        )
    return match.group(1), int(match.group(2))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_png_dimensions(png_bytes: bytes) -> tuple[int, int]:
    """Validate PNG header + IHDR chunk and return `(width, height)` in pixels."""
    if len(png_bytes) < 24 or png_bytes[:8] != PNG_SIGNATURE:
        raise VersionError("render file is not a valid PNG (bad signature)")
    ihdr_len, ihdr_type = struct.unpack(">I4s", png_bytes[8:16])
    if ihdr_type != b"IHDR" or ihdr_len < 8:
        raise VersionError("render file has a malformed PNG IHDR chunk")
    width, height = struct.unpack(">II", png_bytes[16:24])
    if width <= 0 or height <= 0:
        raise VersionError(f"invalid PNG dimensions: {width}x{height}")
    return width, height


def find_klayout_python() -> str:
    """Locate a Python interpreter with `klayout.lay` installed for `--gds` rendering."""
    candidates = [
        sys.executable,
        str(Path.home() / ".local/share/uv/tools/klayout-tools/bin/python"),
        shutil.which("python3") or "",
    ]
    for candidate in candidates:
        if not candidate or not Path(candidate).is_file():
            continue
        probe = subprocess.run(
            [candidate, "-c", "import klayout.lay"],
            capture_output=True,
            check=False,
        )
        if probe.returncode == 0:
            return candidate
    raise VersionError(
        "no Python interpreter with `klayout.lay` found; pass `--png` (e.g. Spot's "
        "`build/out/chip_top.png`) or `--klayout-python`"
    )


def load_manifest(path: Path) -> dict:
    if not path.is_file():
        raise VersionError(f"versions manifest missing: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA_VERSIONS:
        raise VersionError(
            f"unexpected schema {data.get('schema')!r} in {path} (expected {SCHEMA_VERSIONS!r})"
        )
    if not isinstance(data.get("versions"), list):
        raise VersionError(f"{path}: 'versions' must be a list")
    return data


def save_manifest(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _escape_cell(text: str) -> str:
    return text.replace("|", "\\|").strip()


def render_markdown_section(manifest: dict) -> str:
    versions: list[dict] = sorted(
        manifest.get("versions") or [],
        key=lambda item: version_sort_key(item["version"]),
    )
    current = manifest.get("current_version")

    lines = [BEGIN_MARKER]
    if not versions:
        lines.append(
            "No versioned shippable GDS has been recorded yet (`A.0` Spot build "
            "and COB precheck are recorded via `python3 scripts/record_version.py record --version A.0 ...`)."
        )
        lines.append(END_MARKER)
        return "\n".join(lines)

    current_entry = next(
        (item for item in versions if item["version"] == current), versions[-1]
    )
    ver = current_entry["version"]
    render_rel = current_entry["render_path"]
    lines.extend(
        [
            f"### Current shippable die: `{ver}`",
            "",
            f"![gf180-ws-run3 {ver} top-level layout]({render_rel})",
            "",
            "| Version | Slot | Commit | GDS SHA-256 | Build Record | COB Precheck Record | Included Blocks | Render |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )

    for entry in versions:
        v = entry["version"]
        v_cell = f"**`{v}`**" if v == current else f"`{v}`"
        slot = entry["slot"]
        commit_short = entry["repo_commit"][:7]
        gds_short = entry["gds_sha256"][:12]
        b_rec = entry["build_record"]
        p_rec = entry["precheck_record"]
        blocks = _escape_cell(entry["blocks"])
        r_path = entry["render_path"]
        r_name = Path(r_path).name
        lines.append(
            f"| {v_cell} | `{slot}` | `{commit_short}` | `{gds_short}` | "
            f"[`{b_rec}`](layout/build/records/{b_rec}/record.md) | "
            f"[`{p_rec}`](layout/precheck/records/{p_rec}/record.md) | "
            f"{blocks} | [`{r_name}`]({r_path}) |"
        )

    lines.append(END_MARKER)
    return "\n".join(lines)


def splice_readme(readme_text: str, section_text: str) -> str:
    begin = readme_text.find(BEGIN_MARKER)
    end = readme_text.find(END_MARKER)
    if begin < 0 or end < 0 or end < begin:
        raise VersionError(
            f"README is missing {BEGIN_MARKER} ... {END_MARKER} markers"
        )
    end_after = end + len(END_MARKER)
    return readme_text[:begin] + section_text + readme_text[end_after:]


def cob_bundle_problems(record: dict, precheck_bundle: Path) -> list[str]:
    """Verify COB mode and the step log's pad-mask verdict inside `precheck_bundle`."""
    problems: list[str] = []
    if (record.get("options") or {}).get("cob") is not True:
        problems.append("it did not run in COB mode (options.cob is not true)")
    pad_mask = record.get("pad_mask") or {}
    status = pad_mask.get("status")
    if status != "pass":
        problems.append(f"its pad mask check did not pass (status {status!r})")
        return problems
    log = precheck_bundle / "flow" / str(pad_mask.get("step_dir")) / spot_record.PAD_MASK_LOG
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    if spot_record.PAD_MASK_SUCCESS not in text:
        problems.append(f"{log.name} does not report a matching pad mask")
    return problems


def validate_records_pair(
    layout_dir: Path,
    build_record_id: str,
    precheck_record_id: str,
) -> tuple[dict, dict]:
    build_bundle = layout_dir / "build" / "records" / build_record_id
    precheck_bundle = layout_dir / "precheck" / "records" / precheck_record_id

    if not build_bundle.is_dir():
        raise VersionError(f"build record directory not found: {build_bundle}")
    if not precheck_bundle.is_dir():
        raise VersionError(f"precheck record directory not found: {precheck_bundle}")

    build_problems = layout_records.check_intact(build_bundle)
    if build_problems:
        raise VersionError(
            f"build record {build_record_id} is not intact: {'; '.join(build_problems)}"
        )
    precheck_problems = layout_records.check_intact(precheck_bundle)
    if precheck_problems:
        raise VersionError(
            f"precheck record {precheck_record_id} is not intact: {'; '.join(precheck_problems)}"
        )

    build = layout_records.load_record(build_bundle)
    precheck = layout_records.load_record(precheck_bundle)

    if build.get("status") != "pass":
        raise VersionError(
            f"build record {build_record_id} did not pass (status={build.get('status')!r})"
        )
    if not (build.get("checks") or {}).get("die_matches_pin"):
        raise VersionError(
            f"build record {build_record_id} failed die_matches_pin"
        )
    if precheck.get("status") != "pass":
        raise VersionError(
            f"precheck record {precheck_record_id} did not pass (status={precheck.get('status')!r})"
        )
    cob_issues = cob_bundle_problems(precheck, precheck_bundle)
    if cob_issues:
        raise VersionError(
            f"precheck record {precheck_record_id} failed COB gate: {'; '.join(cob_issues)}"
        )

    build_sha = (build.get("gds") or {}).get("sha256")
    precheck_sha = (precheck.get("input") or {}).get("sha256")
    if not build_sha or not SHA64_RE.fullmatch(build_sha):
        raise VersionError(f"build record {build_record_id} lacks a valid GDS sha256")
    if precheck_sha != build_sha:
        raise VersionError(
            f"GDS sha256 mismatch between build {build_record_id} ({build_sha}) "
            f"and precheck {precheck_record_id} ({precheck_sha})"
        )
    return build, precheck


def check_all(
    *,
    repo_root: Path = REPO_ROOT,
    manifest_path: Path = DEFAULT_MANIFEST,
    readme_path: Path = DEFAULT_README,
    layout_dir: Path = DEFAULT_LAYOUT_DIR,
) -> None:
    manifest = load_manifest(manifest_path)
    entries = manifest["versions"]
    current = manifest.get("current_version")

    seen: set[str] = set()
    keys: list[tuple[str, int]] = []
    for entry in entries:
        ver = entry.get("version", "")
        key = version_sort_key(ver)
        if ver in seen:
            raise VersionError(f"duplicate version {ver!r} in {manifest_path}")
        seen.add(ver)
        keys.append(key)

        if not SHA40_RE.fullmatch(entry.get("repo_commit", "")):
            raise VersionError(f"{ver}: invalid repo_commit {entry.get('repo_commit')!r}")
        if not SHA64_RE.fullmatch(entry.get("gds_sha256", "")):
            raise VersionError(f"{ver}: invalid gds_sha256 {entry.get('gds_sha256')!r}")
        if not entry.get("blocks", "").strip():
            raise VersionError(f"{ver}: 'blocks' description must not be empty")

        build, precheck = validate_records_pair(
            layout_dir, entry["build_record"], entry["precheck_record"]
        )
        if build["gds"]["sha256"] != entry["gds_sha256"]:
            raise VersionError(f"{ver}: gds_sha256 does not match build record")
        if build["repo_commit"] != entry["repo_commit"]:
            raise VersionError(f"{ver}: repo_commit does not match build record")
        if (precheck.get("options") or {}).get("slot") != entry.get("slot"):
            raise VersionError(f"{ver}: slot does not match precheck record")

        render_rel = entry.get("render_path", "")
        expected_rel = f"docs/renders/{ver}.png"
        if render_rel != expected_rel:
            raise VersionError(
                f"{ver}: render_path {render_rel!r} must be {expected_rel!r}"
            )
        render_file = repo_root / render_rel
        if not render_file.is_file():
            raise VersionError(f"{ver}: render PNG missing at {render_file}")
        png_bytes = render_file.read_bytes()
        width, height = parse_png_dimensions(png_bytes)
        if (width, height) != (entry.get("render_width"), entry.get("render_height")):
            raise VersionError(
                f"{ver}: render dimensions {width}x{height} differ from manifest "
                f"{entry.get('render_width')}x{entry.get('render_height')}"
            )
        actual_render_sha = hashlib.sha256(png_bytes).hexdigest()
        if actual_render_sha != entry.get("render_sha256"):
            raise VersionError(f"{ver}: render_sha256 differs from {render_file}")

    if keys != sorted(keys):
        raise VersionError(f"{manifest_path}: versions list is not in canonical version order")

    if not entries:
        if current is not None:
            raise VersionError("current_version must be null when no versions are recorded")
    else:
        if current not in seen:
            raise VersionError(
                f"current_version {current!r} is not in recorded versions {sorted(seen)}"
            )
        die_path = layout_dir / "die.json"
        if not die_path.is_file():
            raise VersionError(f"layout/die.json missing while current_version={current!r}")
        die = json.loads(die_path.read_text(encoding="utf-8"))
        cur_entry = next(item for item in entries if item["version"] == current)
        if (
            (die.get("gds") or {}).get("sha256") != cur_entry["gds_sha256"]
            or die.get("build_record") != cur_entry["build_record"]
            or die.get("precheck_record") != cur_entry["precheck_record"]
        ):
            raise VersionError(
                f"current_version {current!r} does not match layout/die.json "
                f"(die.json names build={die.get('build_record')!r}, "
                f"precheck={die.get('precheck_record')!r})"
            )

    readme_text = readme_path.read_text(encoding="utf-8")
    expected_readme = splice_readme(readme_text, render_markdown_section(manifest))
    if readme_text != expected_readme:
        raise VersionError(
            f"{readme_path} shippable-versions section is out of date; "
            "run `python3 scripts/record_version.py sync`"
        )


def record_version(
    *,
    version: str,
    blocks: str,
    gds_path: Path | None = None,
    png_path: Path | None = None,
    build_record_id: str | None = None,
    precheck_record_id: str | None = None,
    notes: str = "",
    set_current: bool = True,
    klayout_python: str | None = None,
    repo_root: Path = REPO_ROOT,
    manifest_path: Path = DEFAULT_MANIFEST,
    readme_path: Path = DEFAULT_README,
    renders_dir: Path = DEFAULT_RENDERS_DIR,
    layout_dir: Path = DEFAULT_LAYOUT_DIR,
) -> dict:
    version_sort_key(version)
    if not blocks.strip():
        raise VersionError("--blocks must not be empty")

    die_path = layout_dir / "die.json"
    die = json.loads(die_path.read_text(encoding="utf-8")) if die_path.is_file() else None
    if build_record_id is None or precheck_record_id is None:
        if die is None:
            raise VersionError(
                "layout/die.json is missing; pass --build-record and --precheck-record"
            )
        build_record_id = build_record_id or die["build_record"]
        precheck_record_id = precheck_record_id or die["precheck_record"]

    build, precheck = validate_records_pair(layout_dir, build_record_id, precheck_record_id)
    gds_sha = build["gds"]["sha256"]

    if set_current:
        if die is None:
            raise VersionError("cannot set current_version without layout/die.json")
        if (
            (die.get("gds") or {}).get("sha256") != gds_sha
            or die.get("build_record") != build_record_id
            or die.get("precheck_record") != precheck_record_id
        ):
            raise VersionError(
                "recorded build/precheck pair does not match layout/die.json; "
                "update die.json first (`layout/build.sh is-die` + `layout/precheck/run.sh is-die`) "
                "or pass `--no-current`"
            )

    dest_png = renders_dir / f"{version}.png"
    renders_dir.mkdir(parents=True, exist_ok=True)

    if gds_path is not None:
        if not gds_path.is_file():
            raise VersionError(f"GDS file not found: {gds_path}")
        actual_gds_sha = sha256_file(gds_path)
        if actual_gds_sha != gds_sha:
            raise VersionError(
                f"--gds sha256 ({actual_gds_sha}) does not match build record "
                f"{build_record_id} ({gds_sha})"
            )

    if png_path is not None:
        if not png_path.is_file():
            raise VersionError(f"PNG file not found: {png_path}")
        raw_png = png_path.read_bytes()
        parse_png_dimensions(raw_png)
        if png_path.resolve() != dest_png.resolve():
            dest_png.write_bytes(raw_png)
    elif gds_path is not None:
        kpy = klayout_python or find_klayout_python()
        subprocess.run(
            [kpy, str(RENDER_SCRIPT), str(gds_path), "-o", str(dest_png)],
            check=True,
        )
    elif not dest_png.is_file():
        raise VersionError(
            f"provide `--png` (e.g. Spot's `build/out/chip_top.png`) or `--gds` to create {dest_png}"
        )

    png_bytes = dest_png.read_bytes()
    width, height = parse_png_dimensions(png_bytes)
    render_rel = dest_png.relative_to(repo_root).as_posix()

    entry = {
        "blocks": blocks.strip(),
        "build_record": build_record_id,
        "gds_bytes": build["gds"]["bytes"],
        "gds_sha256": gds_sha,
        "precheck_record": precheck_record_id,
        "render_height": height,
        "render_path": render_rel,
        "render_sha256": hashlib.sha256(png_bytes).hexdigest(),
        "render_width": width,
        "repo_commit": build["repo_commit"],
        "slot": precheck["options"]["slot"],
        "version": version,
    }
    if notes.strip():
        entry["notes"] = notes.strip()

    manifest = (
        load_manifest(manifest_path)
        if manifest_path.is_file()
        else {"schema": SCHEMA_VERSIONS, "current_version": None, "versions": []}
    )
    others = [item for item in manifest["versions"] if item["version"] != version]
    others.append(entry)
    others.sort(key=lambda item: version_sort_key(item["version"]))
    manifest["versions"] = others
    if set_current or manifest.get("current_version") is None:
        manifest["current_version"] = version

    save_manifest(manifest_path, manifest)
    readme_text = readme_path.read_text(encoding="utf-8")
    readme_path.write_text(
        splice_readme(readme_text, render_markdown_section(manifest)),
        encoding="utf-8",
    )
    check_all(
        repo_root=repo_root,
        manifest_path=manifest_path,
        readme_path=readme_path,
        layout_dir=layout_dir,
    )
    return entry


def sync_readme(
    *,
    manifest_path: Path = DEFAULT_MANIFEST,
    readme_path: Path = DEFAULT_README,
) -> None:
    manifest = load_manifest(manifest_path)
    readme_text = readme_path.read_text(encoding="utf-8")
    readme_path.write_text(
        splice_readme(readme_text, render_markdown_section(manifest)),
        encoding="utf-8",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=False)

    sub.add_parser("check", help="validate docs/versions.json, renders, records, and README.md")
    sub.add_parser("sync", help="re-render README.md shippable-versions block from docs/versions.json")

    rec = sub.add_parser("record", help="record a shippable version (e.g. A.0, A.1, B.0)")
    rec.add_argument("--version", required=True, help="Version tag: A.<N> or B.<N> (e.g. A.0)")
    rec.add_argument("--blocks", required=True, help="Concise list of included on-die blocks")
    rec.add_argument("--png", type=Path, help="Pre-rendered PNG (e.g. Spot build/out/chip_top.png)")
    rec.add_argument("--gds", type=Path, help="Built chip_top.gds (sha256-verified, rendered via render_die.py)")
    rec.add_argument("--build-record", help="Override build record ID (defaults to layout/die.json)")
    rec.add_argument("--precheck-record", help="Override COB precheck record ID (defaults to layout/die.json)")
    rec.add_argument("--notes", default="", help="Optional release notes")
    rec.add_argument("--no-current", action="store_true", help="Do not set as current_version")
    rec.add_argument("--klayout-python", help="Python interpreter with klayout.lay for --gds rendering")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    action = args.action or "check"
    try:
        if action == "check":
            check_all()
            print(f"record_version.py: {DEFAULT_MANIFEST.relative_to(REPO_ROOT)} and README.md are current")
        elif action == "sync":
            sync_readme()
            check_all()
            print("record_version.py: synced README.md")
        elif action == "record":
            entry = record_version(
                version=args.version,
                blocks=args.blocks,
                gds_path=args.gds,
                png_path=args.png,
                build_record_id=args.build_record,
                precheck_record_id=args.precheck_record,
                notes=args.notes,
                set_current=not args.no_current,
                klayout_python=args.klayout_python,
            )
            print(
                f"record_version.py: recorded {entry['version']} "
                f"(gds {entry['gds_sha256'][:12]}, render {entry['render_path']})"
            )
    except VersionError as exc:
        print(f"record_version.py: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
