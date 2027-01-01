# SPDX-License-Identifier: Apache-2.0
"""Tests for layout/: the pins, the flow's provenance, its records and the die.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used. ``klt`` is not run: the command lookup is
tested on canned help text, and a collector runs the real check itself
(``layout/build.sh check``) before it does anything.
"""

import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from layout import records, toolchain_pin  # noqa: E402

LAYOUT = REPO_ROOT / "layout"
PIN_FILE = json.loads((LAYOUT / toolchain_pin.PINS_FILENAME).read_text())
FLOW_SOURCE = json.loads((LAYOUT / "flow-source.json").read_text())
# Written by the repository, not copied with the flow.
NOT_FLOW = {
    "toolchain.json",
    "artifacts.json",
    "die.json",
    "README.md",
    "flow-source.json",
}
RECORD_TREES = (
    "layout/build/records",
    "layout/precheck/records",
    "layout/lvs/records",
)
SHA40 = re.compile(r"[0-9a-f]{40}\Z")
SHA64 = re.compile(r"[0-9a-f]{64}\Z")
SCHEMA_PREFIX = "gf180-ws-run3.layout."
KLT_HELP = """
usage: klt [-h] [--version] <command> ...

positional arguments:
  <command>
    stats               report area, density, and polygon/vertex counts
    cells               report the cell hierarchy
    artifact            put/get/verify evidence bytes
    drc                 run a headless DRC deck

options:
  -h, --help
"""


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_text(path):
    return Path(path).read_text(encoding="utf-8")


def record_bundles():
    """Every committed record directory, as (stage name, path)."""
    found = []
    for records_dir in sorted(LAYOUT.glob("*/records")):
        for bundle in sorted(records_dir.iterdir()):
            if bundle.is_dir():
                found.append((records_dir.parent.name, bundle))
    return found


def precheck_records():
    return [records.load_record(bundle) for _stage, bundle in record_bundles() if _stage == "precheck"]


class PinFileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins = toolchain_pin.load()

    def test_pin_file_validates(self):
        self.assertEqual(
            sorted(self.pins),
            [
                "die",
                "klayout_package_min",
                "klt_install",
                "klt_last_verified_commit",
                "klt_required_commands",
                "nix",
                "wafer_space",
            ],
        )

    def test_template_and_precheck_commits_are_pinned_in_full(self):
        wafer_space = self.pins["wafer_space"]
        for commit in (
            wafer_space["template"]["commit"],
            wafer_space["precheck"]["commit"],
            wafer_space["pdk"]["open_pdks_commit"],
        ):
            self.assertRegex(commit, SHA40)
        self.assertEqual(wafer_space["template"]["slot"], self.pins["die"]["slot"])
        self.assertEqual(wafer_space["template"]["target"], "librelane-condensed")

    def test_the_same_template_commit_is_recorded_in_the_readme(self):
        template = self.pins["wafer_space"]["template"]["commit"]
        self.assertIn(template[:12], read_text(REPO_ROOT / "README.md"))
        self.assertIn(template, read_text(LAYOUT / "README.md"))

    def test_the_pdk_pin_is_the_templates_own(self):
        makefile = read_text(REPO_ROOT / "Makefile")
        pinned = re.search(r"^PDK_COMMIT \?= (\w+)", makefile, re.MULTILINE)
        self.assertIsNotNone(pinned, "the template's Makefile no longer pins PDK_COMMIT")
        self.assertEqual(pinned.group(1), self.pins["wafer_space"]["pdk"]["open_pdks_commit"])

    def test_the_die_pin_is_the_slot_file(self):
        slot = read_text(REPO_ROOT / "librelane" / "slots" / "slot_1x1.yaml")
        die_area = re.search(r"^DIE_AREA:\s*\[\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\]", slot, re.MULTILINE)
        self.assertIsNotNone(die_area)
        x0, y0, x1, y1 = (float(value) for value in die_area.groups())
        self.assertEqual((x0, y0), (0.0, 0.0))
        self.assertEqual((x1 - x0, y1 - y0), (self.pins["die"]["width_um"], self.pins["die"]["height_um"]))

    def test_the_makefile_offers_only_the_pinned_slot(self):
        makefile = read_text(REPO_ROOT / "Makefile")
        offered = re.search(r"^AVAILABLE_SLOTS = (.+)$", makefile, re.MULTILINE)
        self.assertIsNotNone(offered, "the template's Makefile no longer lists AVAILABLE_SLOTS")
        self.assertEqual(offered.group(1).split(), [self.pins["die"]["slot"]])

    def test_make_refuses_every_other_kept_slot_before_it_runs_anything(self):
        """The smaller slot files stay, but the die's macros and pads do not
        fit them: ``make`` must refuse each one, and build the pinned slot
        whether ``SLOT`` is unset, ``default`` or named (#183)."""
        import os
        import subprocess

        slot = self.pins["die"]["slot"]
        inherited = ("MAKEFLAGS", "MFLAGS", "MAKEFILES", "MAKEOVERRIDES", "SLOT")
        env = {key: value for key, value in os.environ.items() if key not in inherited}

        def dry_run(wanted):
            run_env = dict(env, SLOT=wanted) if wanted else env
            return subprocess.run(
                ["make", "-n", "librelane"], cwd=REPO_ROOT, env=run_env, capture_output=True, check=False
            )

        for wanted in (None, slot, "default"):
            with self.subTest(slot=wanted):
                run = dry_run(wanted)
                self.assertEqual(run.returncode, 0, run.stderr.decode())
                self.assertIn(f"librelane/slots/slot_{slot}.yaml", run.stdout.decode())
        kept = sorted(
            path.stem.removeprefix("slot_")
            for path in (REPO_ROOT / "librelane" / "slots").glob("slot_*.yaml")
            if path.stem != f"slot_{slot}"
        )
        for refused in kept:
            with self.subTest(slot=refused):
                run = dry_run(refused)
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(run.stdout, b"")
                self.assertIn(f"{refused} does not exist in AVAILABLE_SLOTS: {slot}", run.stderr.decode())

    def test_every_pinned_klt_command_is_looked_up(self):
        wanted = self.pins["klt_required_commands"]
        self.assertEqual(toolchain_pin.missing_klt_commands(self.pins, KLT_HELP), [])
        without_artifact = "\n".join(line for line in KLT_HELP.splitlines() if "artifact" not in line)
        self.assertEqual(toolchain_pin.missing_klt_commands(self.pins, without_artifact), ["artifact"])
        self.assertEqual(sorted(wanted), ["artifact", "cells", "stats"])

    def test_an_unknown_pin_key_is_refused(self):
        pins = {**self.pins, "reroute": {}}
        with self.assertRaisesRegex(toolchain_pin.PinError, "unknown pin key 'reroute'"):
            toolchain_pin.validate(pins)
        pins = json.loads(json.dumps(self.pins))
        del pins["nix"]["sha256"]
        with self.assertRaisesRegex(toolchain_pin.PinError, "missing required key 'sha256'"):
            toolchain_pin.validate(pins)


class FlowSourceTest(unittest.TestCase):
    def test_source_is_named_by_repository_and_full_commit(self):
        self.assertEqual(FLOW_SOURCE["source_repo"], "https://github.com/2AMLogic/gf180-cryo-char")
        self.assertRegex(FLOW_SOURCE["source_commit"], SHA40)
        self.assertIn(FLOW_SOURCE["source_commit"], read_text(LAYOUT / "README.md"))

    def test_every_flow_file_matches_its_recorded_hash(self):
        entries = FLOW_SOURCE["files"]
        self.assertTrue(entries)
        for entry in entries:
            with self.subTest(path=entry["path"]):
                path = REPO_ROOT / entry["path"]
                self.assertTrue(path.is_file(), f"{entry['path']} is missing")
                self.assertEqual(sha256_file(path), entry["sha256"], f"{entry['path']} differs from flow-source.json")
                if entry["kind"] == "added":
                    self.assertIsNone(entry["source_path"])
                    self.assertIsNone(entry["source_sha256"])
                else:
                    self.assertRegex(entry["source_sha256"], SHA64)
                self.assertIn(entry["kind"], FLOW_SOURCE["kinds"])
                self.assertTrue(entry["change"])

    def test_no_flow_file_is_unlisted(self):
        listed = {entry["path"] for entry in FLOW_SOURCE["files"]}
        present = {
            path.relative_to(REPO_ROOT).as_posix()
            for path in LAYOUT.rglob("*")
            if path.is_file()
            and "_work" not in path.parts
            and "records" not in path.parts
            and "__pycache__" not in path.parts
            and path.relative_to(LAYOUT).as_posix() not in NOT_FLOW
        }
        self.assertEqual(present, listed)

    def test_comment_only_files_differ_from_their_source_by_the_issue_prefix_only(self):
        prefixed = re.compile(rb"gf180-cryo-char#(\d+)")
        comments = [entry for entry in FLOW_SOURCE["files"] if entry["kind"] == "comments"]
        self.assertEqual(len(comments), 2)
        for entry in comments:
            data = (REPO_ROOT / entry["path"]).read_bytes()
            self.assertTrue(prefixed.search(data), f"{entry['path']} carries no prefixed issue reference")
            with self.subTest(path=entry["path"]):
                self.assertEqual(hashlib.sha256(prefixed.sub(rb"#\1", data)).hexdigest(), entry["source_sha256"])

    def test_edited_files_are_the_ones_the_record_names(self):
        edited = {entry["path"] for entry in FLOW_SOURCE["files"] if entry["kind"] == "edited"}
        self.assertEqual(
            edited,
            {
                "layout/__init__.py",
                "layout/jobs/build.sh",
                "layout/jobs/nix-env.sh",
                "layout/jobs/precheck.sh",
                "layout/jobs/summary.py",
                "layout/records.py",
                "layout/toolchain_pin.py",
                "layout/spot.py",
                "layout/spot_record.py",
            },
        )
        added = {entry["path"] for entry in FLOW_SOURCE["files"] if entry["kind"] == "added"}
        self.assertEqual(
            added,
            {
                "layout/lvs.sh",
                "layout/jobs/lvs.sh",
            },
        )
        self.assertEqual({entry["kind"] for entry in FLOW_SOURCE["files"]}, set(FLOW_SOURCE["kinds"]))

    def test_the_records_module_knows_only_this_repository_schemas(self):
        schemas = {
            name
            for name in dir(records)
            if name.startswith("SCHEMA_")
        }
        self.assertEqual(schemas, {"SCHEMA_BUILD", "SCHEMA_PRECHECK", "SCHEMA_LVS"})
        for name in schemas:
            self.assertTrue(getattr(records, name).startswith(SCHEMA_PREFIX))


class RecordTest(unittest.TestCase):
    def test_every_committed_record_is_intact_and_names_this_repository(self):
        bundles = record_bundles()
        if not bundles:
            self.skipTest("no record is committed yet")
        for stage, bundle in bundles:
            with self.subTest(record=bundle.name):
                self.assertEqual(records.check_intact(bundle), [])
                record = records.load_record(bundle)
                self.assertTrue(record["schema"].startswith(SCHEMA_PREFIX), record["schema"])
                self.assertEqual(record["status"], "pass")
                self.assertRegex(record["repo_commit"], SHA40)
                self.assertRegex(record["record_id"], r"\d{8}-\d{6}-[0-9a-f]{7}-[a-z0-9][a-z0-9-]*\Z")
                self.assertEqual(record["repo_commit"][:7], record["record_id"].split("-")[2])
                self.assertEqual(stage, record["schema"].split(".")[2].split("/")[0].removesuffix("-record"))

    def test_every_record_ran_under_the_pinned_commits(self):
        bundles = record_bundles()
        if not bundles:
            self.skipTest("no record is committed yet")
        pins = toolchain_pin.load()
        for _stage, bundle in bundles:
            record = records.load_record(bundle)
            with self.subTest(record=bundle.name):
                recorded = record["pins"]["wafer_space"]
                self.assertEqual(recorded["template"], pins["wafer_space"]["template"])
                self.assertEqual(recorded["pdk"], pins["wafer_space"]["pdk"])
                self.assertEqual(recorded["precheck"], pins["wafer_space"]["precheck"])
                self.assertEqual(record["pins"]["klt_required_commands"], pins["klt_required_commands"])

    def test_a_passing_build_record_stores_its_gds(self):
        for stage, bundle in record_bundles():
            if stage != "build":
                continue
            record = records.load_record(bundle)
            with self.subTest(record=bundle.name):
                self.assertRegex(record["gds"]["sha256"], SHA64)
                if record["status"] != "pass":
                    continue
                self.assertTrue(record["checks"]["die_matches_pin"])
                manifest = json.loads((LAYOUT / "artifacts.json").read_text())
                if "artifact" in record:
                    entry = next(item for item in manifest["entries"] if item["sha256"] == record["gds"]["sha256"])
                    self.assertEqual(entry["size"], record["gds"]["bytes"])
                    self.assertEqual(entry["name"], record["artifact"]["name"])

    def test_every_evidence_file_is_tracked_by_git(self):
        """An evidence file that .gitignore drops is on disk for the collector
        and missing from every clone: the record reads intact here and fails
        in CI. Fail here instead."""
        import subprocess

        bundles = record_bundles()
        if not bundles:
            self.skipTest("no record is committed yet")
        root = REPO_ROOT.resolve()
        for _stage, bundle in bundles:
            relative = bundle.resolve().relative_to(root).as_posix()
            listed = subprocess.run(
                ["git", "-C", str(root), "ls-files", "-z", "--", relative],
                capture_output=True,
                check=False,
            )
            if listed.returncode != 0:
                self.skipTest("not a git checkout")
            tracked = set(listed.stdout.decode().split("\0"))
            for entry in records.load_record(bundle)["evidence"]:
                with self.subTest(record=bundle.name, path=entry["path"]):
                    self.assertIn(
                        f"{relative}/{entry['path']}",
                        tracked,
                        f"{entry['path']} is on disk but not tracked by git",
                    )

    def test_a_tampered_record_is_reported(self):
        import shutil
        import tempfile

        bundles = record_bundles()
        if not bundles:
            self.skipTest("no record is committed yet")
        _stage, bundle = bundles[0]
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / bundle.name
            shutil.copytree(bundle, copy)
            evidence = (copy / records.RECORD_JSON).parent
            target = next(path for path in evidence.rglob("*") if path.is_file() and path.name not in {records.RECORD_JSON, records.RECORD_MD})
            target.write_bytes(target.read_bytes() + b" ")
            problems = records.check_intact(copy)
            self.assertTrue(any("changed after the record was written" in problem for problem in problems), problems)
            (copy / "extra.txt").write_text("extra", encoding="utf-8")
            self.assertTrue(any("not named by the record" in problem for problem in records.check_intact(copy)))


class CommandLineTest(unittest.TestCase):
    """Both runners take ``is-die``: a build recorded without ``--as-die``
    names the die once its precheck has passed."""

    def test_both_runners_take_is_die_for_a_record_committed_earlier(self):
        from layout import spot

        for stage in ("build", "precheck"):
            with self.subTest(stage=stage):
                args = spot.build_parser().parse_args([stage, "is-die", "20261206-142341-eaf967b-template"])
                self.assertEqual((args.stage, args.action), (stage, "is-die"))


class ImageProfileTest(unittest.TestCase):
    """``submit`` names the image profile the job launches on, so a precheck
    on a populated die can ask for ``heavylong``'s 28800 s cap: the empty
    template die's precheck finished 51 s under ``heavy``'s 7200 s."""

    SUBMIT = {
        "tarball": LAYOUT / "_work" / "tarballs" / "g.tar.gz",
        "commit": "0" * 40,
        "group": "g",
        "script": "layout/jobs/precheck.sh",
        "output": "precheck/out",
        "job_args": [],
        "timeout": 0,
        "dry_run": True,
        "wait": 0,
    }
    SUBMIT_STAGES = (
        ("build", []),
        ("precheck", ["--gds", "die.gds", "--label", "die"]),
        ("lvs", ["--gds", "die.gds", "--pnl", "die.pnl.v", "--label", "die"]),
    )

    def test_the_image_profile_is_forwarded_heavy_by_default(self):
        from layout import spot

        argv = spot.submitter_args(**self.SUBMIT)
        self.assertEqual(argv[argv.index("--image-profile") + 1], "heavy")
        self.assertNotIn("--capacity", argv)

    def test_heavylong_is_forwarded_on_spot_capacity(self):
        from layout import spot

        argv = spot.submitter_args(**self.SUBMIT, image_profile="heavylong")
        self.assertEqual(argv[argv.index("--image-profile") + 1], "heavylong")
        self.assertNotIn("--capacity", argv)

    def test_both_runners_take_the_flag_and_offer_the_two_profiles_only(self):
        import contextlib
        import io

        from layout import spot

        for stage, required in self.SUBMIT_STAGES:
            with self.subTest(stage=stage):
                parser = spot.build_parser()
                default = parser.parse_args([stage, "submit", *required]).image_profile
                self.assertEqual(default, "heavy")
                asked = parser.parse_args(
                    [stage, "submit", *required, "--image-profile", "heavylong"]
                )
                self.assertEqual(asked.image_profile, "heavylong")
                with (
                    contextlib.redirect_stderr(io.StringIO()),
                    self.assertRaises(SystemExit),
                ):
                    parser.parse_args(
                        [stage, "submit", *required, "--image-profile", "lean"]
                    )

    def test_heavylong_on_demand_is_refused_before_anything_is_staged(self):
        from unittest import mock

        from layout import spot

        for stage, required in self.SUBMIT_STAGES:
            with self.subTest(stage=stage):
                flags = [stage, "submit", *required, "--image-profile", "heavylong"]
                args = spot.build_parser().parse_args([*flags, "--on-demand"])
                gate = mock.patch.object(
                    spot, "check_pins", side_effect=AssertionError("pins ran first")
                )
                with gate, self.assertRaisesRegex(
                    spot.DriverError, "heavylong runs on Spot capacity only"
                ):
                    spot.cmd_submit(stage, args)

    def test_the_readme_sends_every_precheck_to_heavylong(self):
        readme = read_text(LAYOUT / "README.md")
        self.assertIn("[--image-profile PROFILE]", readme)
        self.assertIn("--label die --image-profile heavylong", readme)
        self.assertIn("Every precheck asks for `--image-profile heavylong`", readme)
        self.assertIn("20261207-175132-9400ba6-template-cob", readme)


class ProbeFlagTest(unittest.TestCase):
    """``build submit --probe`` was accepted and dropped (#35): it staged the
    full build while the README promised a check that takes minutes. The flag
    is removed, not wired."""

    def test_a_build_submit_refuses_probe(self):
        import contextlib
        import io

        from layout import spot

        with (
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            spot.build_parser().parse_args(["build", "submit", "--probe"])

    def test_the_readme_promises_no_probe(self):
        self.assertNotIn("--probe", read_text(LAYOUT / "README.md"))


class BuildStageTest(unittest.TestCase):
    """``layout/build.sh`` builds this repository's committed die at the source
    root, not a vendored copy of the untouched upstream template."""

    EXPECTED_PATHS = (
        "Makefile",
        "flake.lock",
        "flake.nix",
        "ip",
        "layout",
        "librelane",
        "shell.nix",
        "src",
    )

    def test_build_stage_archives_and_clean_checks_this_repository_die_inputs(self):
        from layout import spot

        build = spot.STAGES["build"]
        precheck = spot.STAGES["precheck"]
        self.assertEqual(spot.BUILD_PATHS, self.EXPECTED_PATHS)
        self.assertEqual(build["paths"], self.EXPECTED_PATHS)
        self.assertEqual(build["clean"], self.EXPECTED_PATHS)
        self.assertIsNone(build["upstream"])
        self.assertEqual(build["label"], "die")
        self.assertEqual(precheck.get("paths", spot.ARCHIVE_PATHS), ("layout",))
        self.assertEqual(precheck.get("clean", spot.CLEAN_PATHS), ("layout",))
        self.assertEqual(precheck["upstream"], "precheck")

    def test_staged_build_tarball_carries_repo_die_inputs_and_no_vendor_template(self):
        import tarfile
        import tempfile

        from layout import spot

        head = spot.git("rev-parse", "HEAD")
        with tempfile.TemporaryDirectory() as tmp:
            tarball = Path(tmp) / "build.tar.gz"
            digest = spot.stage_tarball(
                head, {}, {}, tarball, paths=spot.STAGES["build"]["paths"]
            )
            self.assertRegex(digest, SHA64)
            with tarfile.open(tarball, "r:gz") as tar:
                members = set(tar.getnames())
        for wanted in (
            "Makefile",
            "flake.nix",
            "flake.lock",
            "shell.nix",
            "src/chip_top.sv",
            "src/chip_core.sv",
            "src/slot_defines.svh",
            "librelane/config.yaml",
            "librelane/slots/slot_1x1.yaml",
            "librelane/macros/macros.yaml",
            "ip/gf180mcu_ws_ip__qrcode_id/gds/gf180mcu_ws_ip__qrcode_id.gds",
            "layout/jobs/build.sh",
            "layout/jobs/nix-env.sh",
            "layout/jobs/summary.py",
            "layout/toolchain.json",
        ):
            self.assertIn(wanted, members)
        for excluded in (
            "docs",
            "board",
            "floorplan",
            "tests",
            "layout/vendor",
            *RECORD_TREES,
        ):
            self.assertFalse(
                any(m == excluded or m.startswith(f"{excluded}/") for m in members),
                f"{excluded} should not enter the build tarball",
            )

    def test_build_submit_checks_all_build_paths_and_clones_no_upstream(self):
        import subprocess
        import tempfile
        from unittest import mock

        from layout import spot

        pins = toolchain_pin.load()
        head = spot.git("rev-parse", "HEAD")
        args = spot.build_parser().parse_args(
            ["build", "submit", "--group", "ws3-build-unit", "--dry-run"]
        )
        real_run = subprocess.run

        def run_except_submitter(cmd, *pos, **kw):
            if cmd and cmd[0] == "__submitter__":
                return subprocess.CompletedProcess(cmd, 0)
            return real_run(cmd, *pos, **kw)

        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(spot, "WORK_DIR", Path(tmp)),
            mock.patch.object(spot, "RUNS_DIR", Path(tmp) / "runs"),
            mock.patch.object(spot, "check_pins", return_value=pins),
            mock.patch.object(spot, "head_and_clean", return_value=head) as clean_mock,
            mock.patch.object(
                spot, "upstream", side_effect=AssertionError("build must not vendor upstream")
            ),
            # Retrieval of layouts held in the artifact store needs a broker. It is tested
            # with the archive that carries them in test_stored_layout.py; here only that
            # the submit asks for every one under the stage's paths.
            mock.patch.object(spot, "stored_layouts", return_value={}) as stored_mock,
            mock.patch.object(spot, "submitter_command", return_value=["__submitter__"]),
            mock.patch.object(subprocess, "run", side_effect=run_except_submitter),
        ):
            rc = spot.cmd_submit("build", args)
            self.assertEqual(rc, 0)
            stored_mock.assert_called_once_with(
                self.EXPECTED_PATHS, Path(tmp) / "stored" / "ws3-build-unit"
            )
            clean_mock.assert_called_once_with(self.EXPECTED_PATHS)
            staged = json.loads((Path(tmp) / "runs" / "ws3-build-unit.submit.json").read_text())
            self.assertEqual(staged["stage"], "build")
            self.assertEqual(staged["commit"], head)

    def test_build_job_script_and_summary_run_at_the_source_root(self):
        import tempfile

        script = read_text(LAYOUT / "jobs" / "build.sh")
        self.assertNotIn("layout/vendor/template", script)
        self.assertIn("target=librelane-fast", script)
        self.assertIn('ws_bootstrap . "${make_vars[@]}"', script)
        self.assertIn("gds=final/gds/chip_top.gds", script)
        self.assertIn("find librelane/runs ", script)

        makefile = read_text(REPO_ROOT / "Makefile")
        self.assertIn("librelane-fast:", makefile)
        for skipped in (
            "--skip KLayout.DRC",
            "--skip Checker.KLayoutDRC",
            "--skip KLayout.Density",
            "--skip Checker.KLayoutDensity",
            "--skip KLayout.Antenna",
            "--skip Checker.KLayoutAntenna",
            "--skip Magic.DRC",
            "--skip Checker.MagicDRC",
        ):
            self.assertIn(skipped, makefile)

        precheck_script = read_text(LAYOUT / "jobs" / "precheck.sh")
        self.assertIn("by_mem=$((mem_kib / 1024 / 1024 / 3))", precheck_script)
        self.assertIn('[ "$workers" -le 32 ] || workers=32', precheck_script)

        summary = job_summary()
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            sources = tree / "gf180mcu" / "gf180mcuD"
            sources.mkdir(parents=True)
            (sources / "SOURCES").write_text(
                "open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74\n", encoding="utf-8"
            )
            self.assertEqual(
                summary.observed_open_pdks(tree, "gf180mcuD"),
                ["open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"],
            )


def job_summary():
    """``layout/jobs/summary.py``, which runs standalone in the Spot job."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "layout_jobs_summary", LAYOUT / "jobs" / "summary.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RecordExclusionTest(unittest.TestCase):
    """A submission's tarball leaves the committed record trees behind (#90):
    no job reads an earlier record, and the trees grow with every one. The
    records stay append-only in git; ``record``, ``is-die`` and the release
    validator read them from the checkout."""

    VENDOR = "layout/vendor/precheck"
    SHARED_JOB_INPUTS = (
        "layout/jobs/nix-env.sh",
        "layout/jobs/summary.py",
        "layout/toolchain.json",
    )
    STAGE_JOB_INPUTS = {
        "build": (
            "Makefile",
            "flake.nix",
            "flake.lock",
            "shell.nix",
            "src/chip_top.sv",
            "librelane/config.yaml",
            "ip/gf180mcu_ws_ip__qrcode_id/gds/gf180mcu_ws_ip__qrcode_id.gds",
            "layout/jobs/build.sh",
        ),
        "precheck": ("layout/jobs/precheck.sh",),
        "lvs": (
            "layout/jobs/lvs.sh",
            "scripts/stitch_whole_die_spice.py",
            "scripts/verify_whole_die.py",
            "ip/antifuse_macro/lef/antifuse_macro.lef",
        ),
    }
    STAGED_INPUTS = {
        "build": {},
        "precheck": {"layout/precheck/in/die.gds": b"gds"},
        "lvs": {"layout/lvs/in/die.gds": b"gds", "layout/lvs/in/die.pnl.v": b"pnl"},
    }

    def staged_names(self, stage: str) -> set[str]:
        """The member names of ``stage``'s tarball, staged from HEAD with a
        mock pinned tree and mock input files."""
        import tarfile
        import tempfile

        from layout import spot

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            extra = {}
            for name, content in self.STAGED_INPUTS[stage].items():
                path = root / "in" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
                extra[name] = path
            vendors = (
                {self.VENDOR: mock_vendor(root / "vendor")}
                if spot.STAGES[stage].get("upstream")
                else {}
            )
            tarball = root / "stage.tar.gz"
            spot.stage_tarball(
                spot.git("rev-parse", "HEAD"), vendors, extra, tarball, paths=stage_paths(stage)
            )
            with tarfile.open(tarball, "r:gz") as tar:
                return set(tar.getnames())

    def test_every_stage_record_tree_is_excluded_by_pathspec(self):
        from layout import spot

        self.assertEqual(
            spot.RECORD_EXCLUDES,
            tuple(f":(exclude){tree}" for tree in RECORD_TREES),
        )

    def test_no_stage_tarball_carries_a_record_tree_and_each_keeps_its_job_inputs(self):
        from layout import spot

        for tree in RECORD_TREES:
            self.assertTrue(spot.git("ls-tree", "-r", "--name-only", "HEAD", "--", tree))
        for stage in spot.STAGES:
            with self.subTest(stage=stage):
                self.assertIn("layout", stage_paths(stage))
                members = self.staged_names(stage)
                for tree in RECORD_TREES:
                    self.assertFalse(
                        any(m == tree or m.startswith(f"{tree}/") for m in members),
                        f"{tree} entered the {stage} tarball",
                    )
                for wanted in (*self.SHARED_JOB_INPUTS, *self.STAGE_JOB_INPUTS[stage], *self.STAGED_INPUTS[stage]):
                    self.assertIn(wanted, members)
                if spot.STAGES[stage].get("upstream"):
                    self.assertIn(f"{self.VENDOR}/Makefile", members)

    def test_the_readme_names_the_record_trees_a_tarball_leaves_behind(self):
        readme = read_text(LAYOUT / "README.md")
        for tree in RECORD_TREES:
            self.assertTrue(f"`{tree}/`" in readme, f"the README does not name {tree}/")


def stage_paths(stage: str) -> tuple[str, ...]:
    """The repository paths ``submit`` archives for ``stage``."""
    from layout import spot

    return spot.STAGES[stage].get("paths", spot.ARCHIVE_PATHS)


def mock_vendor(clone: Path) -> tuple[Path, str]:
    """A one-commit clone standing in for the pinned precheck repository."""
    import subprocess

    clone.mkdir()
    (clone / "Makefile").write_text("clone-pdk:\n", encoding="utf-8")
    identity = (
        "-c",
        "user.name=layout-test",
        "-c",
        "user.email=layout-test@example.com",
        "-c",
        "commit.gpgsign=false",
    )
    for command in (("init", "-q"), ("add", "Makefile"), ("commit", "-q", "-m", "vendor")):
        subprocess.run(["git", *identity, *command], cwd=clone, check=True, capture_output=True)
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=clone, check=True, capture_output=True, text=True
    ).stdout.strip()
    return clone, sha


class CobDefaultTest(unittest.TestCase):
    """The die ships chip-on-board (#13): every precheck runs the COB checks
    unless a run is explicitly marked as never becoming the die's."""

    PRECHECK_SUBMIT = ("precheck", "submit", "--gds", "die.gds", "--label", "die")

    def test_submit_passes_cob_unless_told_not_to(self):
        from layout import spot

        parser = spot.build_parser()
        self.assertIs(parser.parse_args(self.PRECHECK_SUBMIT).cob, True)
        self.assertIs(parser.parse_args([*self.PRECHECK_SUBMIT, "--cob"]).cob, True)
        self.assertIs(parser.parse_args([*self.PRECHECK_SUBMIT, "--no-cob"]).cob, False)
        self.assertIn("--cob", spot.precheck_job_args("die.gds", "out", "FFFFFFFF", True, None, None))
        self.assertNotIn("--cob", spot.precheck_job_args("die.gds", "out", "FFFFFFFF", False, None, None))

    def test_the_job_summary_reads_the_pad_mask_step_from_its_log(self):
        import tempfile

        from layout import spot_record

        summary = job_summary()
        pad_mask = summary.pad_mask
        not_run = {"step": "KLayout.CheckPadMask", "status": "not_run", "step_dir": None}
        self.assertEqual(summary.PAD_MASK_SUCCESS, spot_record.PAD_MASK_SUCCESS)
        self.assertEqual(summary.PAD_MASK_LOG, spot_record.PAD_MASK_LOG)
        self.assertEqual(pad_mask(None), not_run)
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            self.assertEqual(pad_mask(run), not_run)
            step = run / "04-klayout-checkpadmask"
            step.mkdir()
            log = step / summary.PAD_MASK_LOG
            verdict = {"step": "KLayout.CheckPadMask", "step_dir": step.name}
            log.write_text("Error: Pad mask does not match!\n", encoding="utf-8")
            self.assertEqual(pad_mask(run), {**verdict, "status": "fail"})
            log.write_text("Success: Pad mask matches!\n", encoding="utf-8")
            self.assertEqual(pad_mask(run), {**verdict, "status": "pass"})
            later = run / "05-klayout-generateid"
            later.mkdir()
            (later / "klayout-generateid.log").write_text("Inserted ID: FFFFFFFF\n", encoding="utf-8")
            self.assertEqual(pad_mask(run), {**verdict, "status": "pass"})

    def test_the_job_summary_names_the_golden_mask_by_content_and_commit(self):
        import tempfile

        pins = toolchain_pin.load()
        with tempfile.TemporaryDirectory() as tmp:
            masks = Path(tmp) / "assets" / "golden_masks"
            masks.mkdir(parents=True)
            (masks / "mask_1x1.gds").write_bytes(b"mask")
            (masks / "mask_0p5x1.gds").write_bytes(b"other slot")
            mask = job_summary().golden_mask(pins, Path(tmp))
        self.assertEqual(mask["path"], "assets/golden_masks/mask_1x1.gds")
        self.assertEqual(mask["sha256"], hashlib.sha256(b"mask").hexdigest())
        self.assertEqual(mask["bytes"], 4)
        self.assertEqual(mask["commit"], pins["wafer_space"]["precheck"]["commit"])
        self.assertEqual(mask["repo"], pins["wafer_space"]["precheck"]["repo"])

    def test_the_readme_sends_every_precheck_through_cob(self):
        readme = read_text(LAYOUT / "README.md")
        self.assertIn("`KLayout.CheckPadMask`", readme)
        self.assertIn("[--no-cob]", readme)
        self.assertNotIn("submit --gds FILE --label NAME [--cob]", readme)


class CobGateTest(unittest.TestCase):
    """``is-die`` refuses a precheck record that did not pass the COB checks."""

    RECORD = LAYOUT / "precheck" / "records" / "20261206-183426-58091b7-template"

    def setUp(self):
        if not self.RECORD.is_dir():
            self.skipTest("the non-COB template precheck record is not committed")

    def test_the_non_cob_record_is_refused_and_says_why(self):
        from layout import spot_record

        problems = spot_record.cob_problems(records.load_record(self.RECORD))
        self.assertEqual(
            problems,
            [
                "it did not run in COB mode (options.cob is not true)",
                "its pad mask check did not pass (status None)",
            ],
        )

    def test_a_pass_that_the_log_does_not_back_is_refused(self):
        from layout import spot_record

        record = {
            "record_id": self.RECORD.name,
            "options": {"cob": True},
            "pad_mask": {"status": "pass", "step_dir": "03-klayout-checksize"},
        }
        unbacked = ["klayout-checkpadmask.log does not report a matching pad mask"]
        self.assertEqual(spot_record.cob_problems(record), unbacked)
        record["pad_mask"]["step_dir"] = None
        self.assertEqual(spot_record.cob_problems(record), unbacked)

    def test_is_die_refuses_the_non_cob_record_before_touching_die_json(self):
        import argparse
        from unittest import mock

        from layout import spot, spot_record

        die = self.RECORD / "die.json"
        with (
            mock.patch.object(spot_record, "DIE", die),
            self.assertRaisesRegex(spot.DriverError, "COB checks.*did not run in COB mode"),
        ):
            spot_record.cmd_is_die(argparse.Namespace(stage="precheck", record_id=self.RECORD.name))
        self.assertFalse(die.exists())


class CobValidatorTest(unittest.TestCase):
    """Die promotion and version recording share one COB precheck validator:
    each hands it its own bundle and its own reading of the pad-mask step's
    log, and keeps that reading of the bytes."""

    STEP_DIR = "04-klayout-checkpadmask"
    FAILING = b"Error: Pad mask does not match!\n"

    def setUp(self):
        import tempfile

        from layout import spot_record

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.records = Path(self._tmp.name)
        self.bundle = self.records / "20261217-000000-abcdef1-die-cob"
        self.log = self.bundle / "flow" / self.STEP_DIR / spot_record.PAD_MASK_LOG
        self.log.parent.mkdir(parents=True)
        self.success = f"{spot_record.PAD_MASK_SUCCESS}\n".encode()
        self.unbacked = [f"{spot_record.PAD_MASK_LOG} does not report a matching pad mask"]
        self.record = {
            "record_id": self.bundle.name,
            "options": {"cob": True},
            "pad_mask": {"status": "pass", "step_dir": self.STEP_DIR},
        }

    def promoted_problems(self, log):
        """What die promotion says of this record once its step log holds
        ``log``, or nothing when ``log`` is ``None``."""
        from unittest import mock

        from layout import spot, spot_record

        if log is None:
            self.log.unlink(missing_ok=True)
        else:
            self.log.write_bytes(log)
        with mock.patch.dict(spot.STAGES["precheck"], {"records": self.records}):
            return spot_record.cob_problems(self.record)

    def test_die_promotion_takes_the_pass_from_the_step_log(self):
        self.assertEqual(self.promoted_problems(self.success), [])
        self.assertEqual(self.promoted_problems(None), self.unbacked)
        self.assertEqual(self.promoted_problems(self.FAILING), self.unbacked)

    def test_is_die_reports_failed_cob_checks_even_without_a_record_id(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest import mock

        from layout import spot

        record = {"status": "pass", "options": {"cob": False}, "pad_mask": {"status": "skip"}}
        (self.bundle / records.RECORD_JSON).write_text(json.dumps(record))
        with (
            mock.patch.dict(spot.STAGES["precheck"], {"records": self.records}),
            redirect_stderr(StringIO()) as errors,
        ):
            result = spot.main(["precheck", "is-die", self.bundle.name])
        self.assertEqual(result, 1)
        self.assertIn("it did not run in COB mode (options.cob is not true)", errors.getvalue())
        self.assertIn("its pad mask check did not pass (status 'skip')", errors.getvalue())

    def test_die_promotion_refuses_a_log_that_is_not_text(self):
        """A NUL byte or an undecodable one before the success line leaves the
        log no evidence of a pass."""
        self.assertEqual(self.promoted_problems(b"\x00" + self.success), self.unbacked)
        self.assertEqual(self.promoted_problems(b"\xff" + self.success), self.unbacked)

    def test_the_shared_validator_takes_its_bundle_and_log_reader_from_the_caller(self):
        from layout import spot_record

        def lenient(log):
            return log.read_text(encoding="utf-8", errors="replace")

        def unread(log):
            return ""

        def problems(read_log):
            return spot_record.cob_bundle_problems(self.record, self.bundle, read_log)

        self.log.write_bytes(self.success)
        self.assertEqual(problems(lenient), [])
        self.assertEqual(problems(unread), self.unbacked)
        self.log.write_bytes(b"\x00" + self.success)
        self.assertEqual(problems(lenient), [])
        self.assertEqual(problems(unread), self.unbacked)
        self.log.write_bytes(self.FAILING)
        self.assertEqual(problems(lenient), self.unbacked)
        self.log.unlink()
        self.assertEqual(problems(lenient), self.unbacked)


class DieGateTest(unittest.TestCase):
    """``layout/die.json`` only ever names a precheck-clean GDS."""

    def setUp(self):
        self.die_path = LAYOUT / "die.json"
        if not self.die_path.is_file():
            self.skipTest("no die is named yet: main holds no die until the first passing precheck")
        self.die = json.loads(self.die_path.read_text())
        self.pins = toolchain_pin.load()

    def test_die_names_a_passing_precheck_record_of_the_same_gds(self):
        sha = self.die["gds"]["sha256"]
        self.assertRegex(sha, SHA64)
        passing = [
            record
            for record in precheck_records()
            if record["status"] == "pass" and record["input"]["sha256"] == sha
        ]
        self.assertTrue(passing, f"no passing precheck record for {sha}")
        self.assertIn(self.die["precheck_record"], {record["record_id"] for record in passing})

    def test_that_precheck_record_ran_under_the_pinned_precheck_and_pdk(self):
        record = records.load_record(LAYOUT / "precheck" / "records" / self.die["precheck_record"])
        self.assertEqual(toolchain_pin.moved_precheck_pins(record["pins"], self.pins), [])
        for key, value in record["metrics"].items():
            self.assertEqual(value, 0, f"{key} is not zero")

    def precheck_record(self):
        return records.load_record(LAYOUT / "precheck" / "records" / self.die["precheck_record"])

    def test_the_die_precheck_ran_in_cob_mode_and_its_log_shows_the_pad_mask_passing(self):
        from layout import spot_record

        record = self.precheck_record()
        self.assertEqual(spot_record.cob_problems(record), [])
        self.assertIs(record["options"]["cob"], True)
        self.assertEqual(record["options"]["slot"], self.pins["die"]["slot"])
        self.assertEqual(record["pad_mask"]["status"], "pass")
        bundle = LAYOUT / "precheck" / "records" / record["record_id"]
        self.assertIn(
            f"flow/{record['pad_mask']['step_dir']}/{spot_record.PAD_MASK_LOG}",
            {entry["path"] for entry in record["evidence"]},
        )
        log = read_text(bundle / "flow" / record["pad_mask"]["step_dir"] / spot_record.PAD_MASK_LOG)
        self.assertIn(spot_record.PAD_MASK_SUCCESS, log)
        self.assertIn("Running 'KLayout.CheckPadMask' at", read_text(bundle / "console.log"))
        self.assertIn("Running 'KLayout.CheckSize' at", read_text(bundle / "console.log"))

    def test_the_die_precheck_records_the_golden_mask_and_the_commit_it_came_at(self):
        record = self.precheck_record()
        mask = record["golden_mask"]
        slot = record["options"]["slot"]
        self.assertEqual(mask["path"], f"assets/golden_masks/mask_{slot}.gds")
        self.assertRegex(mask["sha256"], SHA64)
        self.assertGreater(mask["bytes"], 0)
        self.assertEqual(mask["commit"], record["pins"]["wafer_space"]["precheck"]["commit"])
        self.assertEqual(mask["commit"], self.pins["wafer_space"]["precheck"]["commit"])
        self.assertEqual(mask["repo"], self.pins["wafer_space"]["precheck"]["repo"])

    def test_no_committed_precheck_record_passes_the_cob_gate_on_a_summary_alone(self):
        """Every record that claims the pad mask passed names a step log in
        its evidence that says so."""
        from layout import spot_record

        for record in precheck_records():
            if (record.get("pad_mask") or {}).get("status") != "pass":
                continue
            with self.subTest(record=record["record_id"]):
                self.assertEqual(spot_record.cob_problems(record), [])

    def test_die_gds_is_stored_and_names_its_build(self):
        manifest = json.loads((LAYOUT / "artifacts.json").read_text())
        entry = next(item for item in manifest["entries"] if item["sha256"] == self.die["gds"]["sha256"])
        self.assertEqual(entry["name"], self.die["artifact"]["name"])
        build = records.load_record(LAYOUT / "build" / "records" / self.die["build_record"])
        self.assertEqual(build["gds"], self.die["gds"])
        self.assertEqual(build["status"], "pass")
        self.assertTrue(self.die["schema"].startswith(SCHEMA_PREFIX))


if __name__ == "__main__":
    unittest.main()
