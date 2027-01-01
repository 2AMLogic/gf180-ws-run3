# SPDX-License-Identifier: Apache-2.0
"""Staged layouts over the per-file limit (`ip/stored_layout.py`).

No layout has moved to the artifact store yet, so every new path is exercised with
fixtures: a scratch repository root, tiny layouts with the limit lowered to match,
and `FakeStore`, a stand-in for `klt artifact` and the broker behind it. A stand-in
shows that a retrieval or verification failure stops each consumer. It is never
evidence of custody: only the real broker's verify of a real stored layout is.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

The stage-script tests need the KLayout Python bindings and are skipped without them.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "ip"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_strict  # noqa: E402
import staged_layouts  # noqa: E402
import stored_layout  # noqa: E402
from layout import spot  # noqa: E402

try:
    import klayout.db as db  # type: ignore[import-not-found]

    HAS_KLAYOUT_DB = True
except ImportError:
    db = None
    HAS_KLAYOUT_DB = False

MACROS = ("antifuse_macro", "cryo_char_block", "rf_char_block")
ASSET_URL = "https://github.com/2AMLogic/gf180-ws-run3/releases/download/macros-fixture/{macro}.gds.gz"
FIXTURE_LIMIT = 64  # bytes: every fixture layout is "over the limit"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def gds_rel(macro: str) -> str:
    return f"ip/{macro}/gds/{macro}.gds"


def layout_bytes(macro: str, revision: int = 1) -> bytes:
    return f"fixture layout of {macro}, revision {revision}\n".encode() * 8


def manifest_entry(name: str, data: bytes, repo: str = "2AMLogic/gf180-ws-run3") -> dict:
    digest = sha256(data)
    return {
        "sha256": digest,
        "size": len(data),
        "kind": "evidence",
        "producer": {"tool": "klayout", "version": "0.30.12", "loom.repo": repo, "commit": None},
        "uri": f"artifact:evidence/{repo.replace('/', '__')}/{digest[:2]}/{digest}",
        "name": name,
        "media_type": stored_layout.GDS_MEDIA_TYPE,
    }


def write_manifest(path: Path, entries: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 1, "entries": entries}, indent=2) + "\n", encoding="utf-8")
    return path


def done(code: int, payload=None, stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(["klt"], code, json.dumps(payload) if payload is not None else "", stderr)


def still_in_git(root: Path) -> dict[str, str]:
    """The layouts `IN_GIT_BEFORE_RULE` lists that have not moved to the store since.

    The list says what was in Git when the rule took effect and is not edited when a
    layout moves: `provenance.json` selecting a stored revision is what ends the exception."""
    held = stored_layout.selected(root)
    return {rel: digest for rel, digest in stored_layout.IN_GIT_BEFORE_RULE.items() if rel not in held}


class FakeStore:
    """Stands in for `klt artifact put|get|verify` and the broker behind them."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.calls: list[list[str]] = []
        self.refuse = False  # the broker refuses every request
        self.refuse_get = False  # the broker refuses `get` alone: custody is shown, retrieval fails
        self.status: dict[str, str] = {}  # sha256 -> the status verify reports for it
        self.unreported: set[str] = set()  # sha256 the verify report leaves out
        self.lying_get = False  # `get` exits 0 having written other bytes
        self.drops_puts = False  # `put` exits 0 and writes the entry, and the store keeps nothing

    def __call__(self, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
        args = [str(arg) for arg in args]
        self.calls.append(args)
        if "--local" in args:
            raise AssertionError("a local verify never contacts the store and must not be asked for")
        if self.refuse or (self.refuse_get and args[1] == "get"):
            return done(1, stderr="error: broker refused the request: 503 fleet_unavailable")
        return getattr(self, f"_{args[1]}")(args[2:])

    def verbs(self) -> list[str]:
        return [call[1] for call in self.calls]

    def _put(self, args: list[str]) -> subprocess.CompletedProcess:
        options = {args[i]: args[i + 1] for i in range(1, len(args) - 1, 2)}
        data = Path(args[0]).read_bytes()
        if not self.drops_puts:
            self.objects[sha256(data)] = data
        manifest = Path(options["--manifest"])
        entries = json.loads(manifest.read_text())["entries"] if manifest.exists() else []
        entry = manifest_entry(options["--name"], data)
        entry["media_type"] = options["--media-type"]
        write_manifest(manifest, [*entries, entry])
        return done(0, {"status": "stored"})

    def _get(self, args: list[str]) -> subprocess.CompletedProcess:
        digest = args[0].rsplit("#", 1)[1]
        out = Path(args[args.index("-o") + 1])
        if digest not in self.objects:
            return done(1, stderr="error: not_found")
        if out.exists():
            return done(1, stderr="error: output exists (pass --force)")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"bytes of some other object" if self.lying_get else self.objects[digest])
        return done(0, {"status": "verified"})

    def _verify(self, args: list[str]) -> subprocess.CompletedProcess:
        results = []
        for entry in json.loads(Path(args[0]).read_text())["entries"]:
            if entry["sha256"] in self.unreported:
                continue
            status = self.status.get(entry["sha256"], "ok" if entry["sha256"] in self.objects else "missing")
            results.append({"sha256": entry["sha256"], "name": entry["name"], "size": entry["size"], "status": status})
        failed = [result for result in results if result["status"] != "ok"]
        report = {
            "schema_version": 1,
            "status": "failed" if failed else "ok",
            "entry_count": len(results),
            "failed_count": len(failed),
            "entries": results,
        }
        return done(3 if failed else 0, report)


class OfflineStore(FakeStore):
    """No store at all: any attempt to reach one fails the test."""

    def __call__(self, args, cwd=None):
        raise AssertionError(f"this check needs no store access, yet ran klt {' '.join(map(str, args))}")


class FixtureCase(unittest.TestCase):
    """A scratch repository root, a fake store, and the limit lowered to fixture size."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "repo"
        (self.root / "layout").mkdir(parents=True)
        shutil.copy(REPO_ROOT / "layout" / "toolchain.json", self.root / "layout" / "toolchain.json")
        self.store = FakeStore()
        self.use_store(self.store)
        self.enterContext(mock.patch.object(stored_layout, "LIMIT_BYTES", FIXTURE_LIMIT))
        self.enterContext(mock.patch("builtins.print"))  # the stage scripts and the CLI narrate

    def use_store(self, store: FakeStore) -> FakeStore:
        self.enterContext(mock.patch.object(stored_layout, "run_klt", store))
        return store

    def hold(self, macro: str, data: bytes, release_asset: str | None = "") -> stored_layout.Stored:
        """Stage `data` as the macro's GDS, hold it in the store and select it in provenance.json."""
        gds = self.root / gds_rel(macro)
        gds.parent.mkdir(parents=True, exist_ok=True)
        gds.write_bytes(data)
        ref = stored_layout.hold_output(
            self.root,
            self.root,
            gds_rel(macro),
            klayout_version="0.30.12",
            design_revision={"repo": f"https://github.com/2AMLogic/{macro}", "commit": "0" * 40},
            inputs={f"layout/{macro}.gds": "1" * 64},
            command=f"stage_{macro}.py --raw-dir sibling",
            checks={"upstream_input_sha256_pins": "pass"},
            release_asset=ASSET_URL.format(macro=macro) if release_asset == "" else release_asset,
        )
        prov = {"generated_outputs_sha256": {f"gds/{macro}.gds": sha256(data)}, "stored_outputs": {f"gds/{macro}.gds": ref}}
        (self.root / "ip" / macro / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
        return stored_layout.selected(self.root)[gds_rel(macro)]

    def hold_all(self) -> dict[str, stored_layout.Stored]:
        return {macro: self.hold(macro, layout_bytes(macro)) for macro in MACROS}


class SiblingAssetTest(FixtureCase):
    """Staging input: the sibling's published release asset, held to the pin and to its manifest entry."""

    NAME = "layout/block/v2/cryo_char_block.gds"

    def setUp(self) -> None:
        super().setUp()
        self.data = layout_bytes("sibling")
        self.pin = sha256(self.data)
        self.manifest = write_manifest(self.tmp / "sibling.manifest.json", [manifest_entry(self.NAME, self.data, "2AMLogic/sibling")])

    def asset(self, name: str, data: bytes) -> Path:
        path = self.tmp / name
        path.write_bytes(data)
        return path

    def test_a_matching_plain_or_gzipped_asset_is_accepted(self) -> None:
        for name, data in (("block.gds", self.data), ("block.gds.gz", gzip.compress(self.data)), ("block.bin", gzip.compress(self.data))):
            with self.subTest(asset=name):
                copy = stored_layout.pinned_asset(self.asset(name, data), self.manifest, self.NAME, self.pin)
                self.assertEqual(copy.read_bytes(), self.data)
                self.assertEqual(copy.name, "cryo_char_block.gds")
        self.assertEqual(self.store.calls, [], "accepting an asset needs no store")

    def test_a_corrupt_asset_is_rejected(self) -> None:
        corrupt = {
            "one flipped byte": bytes([self.data[0] ^ 1]) + self.data[1:],
            "truncated gzip": gzip.compress(self.data)[:-9],
            "gzip of other bytes": gzip.compress(self.data + b"x"),
            "empty": b"",
        }
        for label, data in corrupt.items():
            with self.subTest(asset=label), self.assertRaises(stored_layout.StoredLayoutError):
                stored_layout.pinned_asset(self.asset("block.gds.gz", data), self.manifest, self.NAME, self.pin)

    def test_a_missing_or_conflicting_sibling_entry_is_rejected(self) -> None:
        good = self.asset("block.gds", self.data)
        other = manifest_entry(self.NAME, self.data + b"x", "2AMLogic/sibling")
        elsewhere = manifest_entry("layout/other.gds", self.data, "2AMLogic/sibling")
        cases = {
            "no entry at all": [],
            "the digest under another name": [elsewhere],
            "another digest under the name": [other],
            "two digests under the name": [manifest_entry(self.NAME, self.data, "2AMLogic/sibling"), other],
        }
        for label, entries in cases.items():
            with self.subTest(manifest=label), self.assertRaises(stored_layout.StoredLayoutError):
                manifest = write_manifest(self.tmp / "case.manifest.json", entries)
                stored_layout.pinned_asset(good, manifest, self.NAME, self.pin)
        with self.assertRaises(stored_layout.StoredLayoutError):
            stored_layout.pinned_asset(good, self.tmp / "absent.manifest.json", self.NAME, self.pin)
        malformed = dict(manifest_entry(self.NAME, self.data), uri="s3://bucket/key")
        with self.assertRaises(stored_layout.StoredLayoutError):
            stored_layout.pinned_asset(good, write_manifest(self.tmp / "bad.json", [malformed]), self.NAME, self.pin)


class HoldOutputTest(FixtureCase):
    """Staged output: over the limit it is recorded by manifest and summary, once per revision."""

    def test_an_output_under_the_limit_stays_in_git(self) -> None:
        gds = self.root / gds_rel("antifuse_macro")
        gds.parent.mkdir(parents=True)
        gds.write_bytes(b"x" * FIXTURE_LIMIT)
        kept = stored_layout.hold_output(
            self.root, self.root, gds_rel("antifuse_macro"), klayout_version="0", design_revision={}, inputs={}, command="", checks={}, release_asset=None
        )
        self.assertIsNone(kept)
        self.assertEqual(self.store.calls, [])
        self.assertFalse((gds.parents[1] / "stored").exists())

    def test_the_layouts_already_in_git_stay_there(self) -> None:
        """Restaging a tracked revision records nothing: the real files, the real limit."""
        self.use_store(OfflineStore())
        with mock.patch.object(stored_layout, "LIMIT_BYTES", 5_000_000):
            for rel in still_in_git(REPO_ROOT):
                with self.subTest(layout=rel):
                    self.assertGreater((REPO_ROOT / rel).stat().st_size, stored_layout.LIMIT_BYTES)
                    kept = stored_layout.hold_output(
                        REPO_ROOT, REPO_ROOT, rel, klayout_version="0", design_revision={}, inputs={}, command="", checks={}, release_asset=None
                    )
                    self.assertIsNone(kept)

    def test_manifest_entry_summary_and_provenance_identify_the_staged_bytes(self) -> None:
        for macro in MACROS:
            with self.subTest(macro=macro):
                data = layout_bytes(macro)
                held = self.hold(macro, data)
                entry = stored_layout.entry_named(self.root / held.manifest, gds_rel(macro))
                self.assertEqual((entry["name"], entry["sha256"], entry["size"]), (gds_rel(macro), sha256(data), len(data)))
                self.assertEqual(entry["media_type"], stored_layout.GDS_MEDIA_TYPE)
                summary = json.loads((self.root / held.summary).read_text())
                self.assertEqual(summary["output"], {"name": gds_rel(macro), "sha256": sha256(data), "size": len(data), "media_type": stored_layout.GDS_MEDIA_TYPE})
                self.assertEqual(summary["release_asset"], {"url": ASSET_URL.format(macro=macro), "sha256_uncompressed": sha256(data)})
                self.assertEqual(summary["design_revision"]["commit"], "0" * 40)
                pins = json.loads((REPO_ROOT / "layout" / "toolchain.json").read_text())
                self.assertEqual(summary["pins"], {"klayout": "0.30.12", "klt_install": pins["klt_install"], "pdk": pins["wafer_space"]["pdk"]})
                self.assertEqual(summary["command"], f"stage_{macro}.py --raw-dir sibling")
                self.assertEqual(summary["checks"], {"upstream_input_sha256_pins": "pass"})
                self.assertEqual(held.sha256, sha256(data))
                self.assertIn(f"/{gds_rel(macro)}", (self.root / ".gitignore").read_text().splitlines())
        # Stored, then shown to be in custody, before the record selects the entry.
        self.assertEqual(self.store.verbs(), ["put", "verify"] * 3)

    def test_a_second_revision_at_the_same_path_preserves_the_first_record(self) -> None:
        macro = "rf_char_block"
        first = self.hold(macro, layout_bytes(macro, 1))
        kept = {path: (self.root / path).read_bytes() for path in (first.manifest, first.summary)}
        second = self.hold(macro, layout_bytes(macro, 2))
        self.assertNotEqual((first.manifest, first.summary), (second.manifest, second.summary))
        for path, before in kept.items():
            self.assertEqual((self.root / path).read_bytes(), before, f"{path} was rewritten")
        self.assertEqual(second.sha256, sha256(layout_bytes(macro, 2)))
        # Recording a revision again leaves its record alone and stores nothing twice.
        again = self.hold(macro, layout_bytes(macro, 1))
        self.assertEqual(again, first)
        self.assertEqual({path: (self.root / path).read_bytes() for path in kept}, kept)
        self.assertEqual(self.store.verbs(), ["put", "verify", "put", "verify", "verify"])
        self.assertEqual((self.root / ".gitignore").read_text().count(f"/{gds_rel(macro)}\n"), 1)

    def test_a_layout_is_not_moved_to_the_store_without_its_release_asset(self) -> None:
        public = ASSET_URL.format(macro="cryo_char_block")
        for url in (
            None,
            "https://example.invalid/cryo_char_block.gds",
            "ip/cryo_char_block/gds/cryo_char_block.gds",
            f"{public}?token=private",
            f"{public}#private",
            public.replace("https://", "https://user:private@"),
        ):
            with self.subTest(release_asset=url), self.assertRaises(stored_layout.StoredLayoutError) as refused:
                self.hold("cryo_char_block", layout_bytes("cryo_char_block"), release_asset=url)
            self.assertNotIn("private", str(refused.exception))
        self.assertEqual(self.store.calls, [], "nothing is stored before the publication is named")
        self.assertFalse((self.root / "ip" / "cryo_char_block" / "stored").exists())

    def test_a_refused_put_records_nothing(self) -> None:
        self.store.refuse = True
        with self.assertRaises(stored_layout.StoredLayoutError):
            self.hold("antifuse_macro", layout_bytes("antifuse_macro"))
        self.assertEqual(list((self.root / "ip" / "antifuse_macro" / "stored").iterdir()), [])

    def test_a_record_does_not_select_an_entry_the_broker_does_not_report_ok(self) -> None:
        """`put` exits 0 and the manifest entry is written, yet the store does not hold the bytes."""
        self.store.drops_puts = True
        with self.assertRaises(stored_layout.CustodyError):
            self.hold("antifuse_macro", layout_bytes("antifuse_macro"))
        self.assertEqual(self.store.verbs(), ["put", "verify"])
        macro_dir = self.root / "ip" / "antifuse_macro"
        self.assertEqual(list(macro_dir.glob("stored/*.summary.json")), [])
        self.assertFalse((macro_dir / "provenance.json").exists())
        # Once the store does hold them, the same revision is recorded without a second put.
        self.store.drops_puts = False
        self.store.objects[sha256(layout_bytes("antifuse_macro"))] = layout_bytes("antifuse_macro")
        held = self.hold("antifuse_macro", layout_bytes("antifuse_macro"))
        self.assertEqual(self.store.verbs(), ["put", "verify", "verify"])
        self.assertTrue((self.root / held.summary).is_file())

    def test_a_manifest_that_disagrees_with_the_staged_file_is_not_selected(self) -> None:
        macro = "rf_char_block"
        held = self.hold(macro, layout_bytes(macro))
        manifest = self.root / held.manifest
        entry = json.loads(manifest.read_text())["entries"][0]
        write_manifest(manifest, [dict(entry, size=entry["size"] + 1)])
        with self.assertRaisesRegex(stored_layout.StoredLayoutError, "does not hold the staged"):
            self.hold(macro, layout_bytes(macro))

    def test_provenance_manifest_and_summary_must_name_the_same_bytes(self) -> None:
        held = self.hold("antifuse_macro", layout_bytes("antifuse_macro"))
        prov_path = self.root / "ip" / "antifuse_macro" / "provenance.json"
        prov = json.loads(prov_path.read_text())
        prov["generated_outputs_sha256"]["gds/antifuse_macro.gds"] = "f" * 64
        prov_path.write_text(json.dumps(prov))
        with self.assertRaisesRegex(stored_layout.StoredLayoutError, "do not name the same bytes"):
            stored_layout.selected(self.root)
        # A record that cannot be read stops every consumer the same way.
        for missing in (held.summary, held.manifest):
            (self.root / missing).unlink()
            with self.subTest(missing=missing), self.assertRaises(stored_layout.StoredLayoutError):
                stored_layout.selected(self.root)
        self.assertEqual(stored_layout.main(["fetch", "--root", str(self.root)]), 1)

    def test_a_stored_output_outside_its_macros_gds_directory_is_refused_and_nothing_is_removed(self) -> None:
        """The record is consistent throughout, so only the boundary stands between `fetch` and the file."""
        macro = "antifuse_macro"
        held = self.hold(macro, layout_bytes(macro))
        prov_path = self.root / "ip" / macro / "provenance.json"
        files = {path: (self.root / path).read_text() for path in (held.manifest, held.summary)}
        names = ("../../src/keep.gds", "gds/../lef/keep.gds", "gds/../../cryo_char_block/gds/keep.gds", "lef/keep.gds", "gds/sub/keep.gds", "gds/keep.lef", "gds/..", str(self.tmp / "keep.gds"))
        for name in names:
            target = self.root / "ip" / macro / name
            path = os.path.normpath(f"ip/{macro}/{name}")
            if target.suffix:
                (self.root / "ip" / macro / "gds").mkdir(exist_ok=True)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"not a stored layout")
            for record, text in files.items():
                (self.root / record).write_text(text.replace(gds_rel(macro), path))
            ref = {"manifest": held.manifest, "summary": held.summary}
            prov_path.write_text(json.dumps({"generated_outputs_sha256": {name: held.sha256}, "stored_outputs": {name: ref}}))
            self.store.calls.clear()
            with self.subTest(name=name):
                with self.assertRaisesRegex(stored_layout.StoredLayoutError, "not a file in the macro's gds directory"):
                    stored_layout.selected(self.root)
                self.assertEqual(stored_layout.main(["fetch", "--root", str(self.root)]), 1)
                self.assertEqual(self.store.calls, [])
                if target.suffix:
                    self.assertEqual(target.read_bytes(), b"not a stored layout")

    def test_a_record_outside_the_macros_stored_directory_is_refused(self) -> None:
        macro = "antifuse_macro"
        held = self.hold(macro, layout_bytes(macro))
        prov_path = self.root / "ip" / macro / "provenance.json"
        prov = json.loads(prov_path.read_text())
        for field in ("manifest", "summary"):
            good = getattr(held, field)
            elsewhere = self.tmp / Path(good).name
            shutil.copy(self.root / good, elsewhere)
            for name in (str(elsewhere), f"../{elsewhere.name}", good.replace("/stored/", "/stored/../stored/")):
                changed = json.loads(json.dumps(prov))
                changed["stored_outputs"][f"gds/{macro}.gds"][field] = name
                prov_path.write_text(json.dumps(changed))
                with self.subTest(field=field, name=name), self.assertRaisesRegex(stored_layout.StoredLayoutError, "names the record"):
                    stored_layout.selected(self.root)


class CommandLineTest(unittest.TestCase):
    """The command a public summary records."""

    def test_no_host_path_is_recorded_however_an_argument_is_spelled(self) -> None:
        parser = argparse.ArgumentParser()
        parser.add_argument("--raw-dir", type=Path)
        stored_layout.add_stage_arguments(parser)
        url = ASSET_URL.format(macro="rf_char_block")
        script = REPO_ROOT / "ip" / "rf_char_block" / "script" / "stage_rf_char_block.py"
        # None of these paths exists here: what is recorded does not depend on the file system.
        for argv in (
            ["--raw-dir", "/private/host/sibling", "--gds-asset", "/private/host/rf.gds.gz", "--release-asset", url],
            ["--raw-dir=/private/host/sibling", "--gds-asset=/private/host/rf.gds.gz", f"--release-asset={url}"],
            ["--release-asset", url, "--raw=/private/host/x/../sibling/", "--gds=/private/host/rf.gds.gz"],
        ):
            with self.subTest(argv=argv):
                self.assertEqual(
                    stored_layout.command_line(str(script), parser.parse_args(argv)),
                    f"ip/rf_char_block/script/stage_rf_char_block.py --raw-dir sibling --gds-asset rf.gds.gz --release-asset {url}",
                )


class CustodyTest(FixtureCase):
    """Custody is the broker reporting the selected entry `ok`, and nothing less."""

    def setUp(self) -> None:
        super().setUp()
        self.held = self.hold("cryo_char_block", layout_bytes("cryo_char_block"))
        # A second entry in the same manifest: another object, which the store holds and reports ok.
        manifest = self.root / self.held.manifest
        other = b"another object in the same manifest" * 4
        self.store.objects[sha256(other)] = other
        entries = json.loads(manifest.read_text())["entries"]
        write_manifest(manifest, [*entries, manifest_entry("ip/cryo_char_block/lef/other.lef", other)])
        self.store.calls.clear()

    def test_the_broker_reporting_the_selected_entry_ok_is_custody(self) -> None:
        stored_layout.custody(self.root, self.held)
        self.assertEqual(self.store.calls, [["artifact", "verify", str(self.root / self.held.manifest), "--format", "json"]])

    def test_a_failed_result_for_the_selected_entry_denies_custody_though_another_entry_is_ok(self) -> None:
        for status in ("missing", "hash_mismatch", "size_mismatch", "key_mismatch"):
            with self.subTest(status=status):
                self.store.status = {self.held.sha256: status}
                with self.assertRaisesRegex(stored_layout.CustodyError, status):
                    stored_layout.custody(self.root, self.held)

    def test_a_missing_result_for_the_selected_entry_denies_custody_though_another_entry_is_ok(self) -> None:
        self.store.unreported = {self.held.sha256}
        report = json.loads(self.store(["artifact", "verify", str(self.root / self.held.manifest)]).stdout)
        self.assertEqual((report["status"], report["entry_count"]), ("ok", 1))
        with self.assertRaisesRegex(stored_layout.CustodyError, "no result"):
            stored_layout.custody(self.root, self.held)

    def test_an_ok_result_under_another_name_or_digest_is_not_the_selected_output(self) -> None:
        for other in (
            stored_layout.Stored("ip/cryo_char_block/gds/renamed.gds", self.held.sha256, self.held.size, self.held.manifest, self.held.summary),
            stored_layout.Stored(self.held.path, "e" * 64, self.held.size, self.held.manifest, self.held.summary),
        ):
            with self.subTest(selected=other.path), self.assertRaises(stored_layout.CustodyError):
                stored_layout.custody(self.root, other)

    def test_a_broker_refusal_denies_custody_whatever_is_in_the_checkout(self) -> None:
        """The layout is in place and hashes to its entry, the summary matches and the
        manifest is valid: none of that is custody."""
        self.assertEqual(stored_layout.sha256_file(self.root / self.held.path), self.held.sha256)
        self.assertEqual(stored_layout.selected(self.root)[self.held.path], self.held)
        self.store.refuse = True
        with self.assertRaisesRegex(stored_layout.CustodyError, "503"):
            stored_layout.custody(self.root, self.held)

    def test_a_local_verify_report_is_not_custody(self) -> None:
        entry = {"sha256": self.held.sha256, "name": self.held.path, "size": self.held.size, "status": "ok"}
        local = done(0, {"schema_version": 1, "mode": "local", "status": "ok", "entries": [entry]})
        self.use_store(mock.Mock(return_value=local))
        with self.assertRaisesRegex(stored_layout.CustodyError, "local"):
            stored_layout.custody(self.root, self.held)

    def test_no_report_is_not_custody(self) -> None:
        entry = {"sha256": self.held.sha256, "name": self.held.path, "size": self.held.size, "status": "ok"}
        ok_report = {"schema_version": 1, "status": "ok", "entries": [entry]}
        # `klt artifact verify` exits 0, or 3 when an entry failed. Any other exit is not a verify report.
        for answer in (done(0), done(0, {"status": "ok"}), done(0, ["ok"]), done(1, ok_report), done(2, ok_report)):
            with self.subTest(exit=answer.returncode, stdout=answer.stdout):
                self.use_store(mock.Mock(return_value=answer))
                with self.assertRaises(stored_layout.CustodyError):
                    stored_layout.custody(self.root, self.held)


class MixedCheckoutTest(FixtureCase):
    """A checkout where the selected GDS is absent, or a stale copy sits at its path."""

    def setUp(self) -> None:
        super().setUp()
        self.held = self.hold_all()
        self.store.calls.clear()

    def checkout(self, state: str) -> None:
        for macro in MACROS:
            path = self.root / gds_rel(macro)
            path.unlink(missing_ok=True)
            if state != "absent":
                path.write_bytes(layout_bytes(macro, 0 if state == "stale" else 1))

    def without_custody(self):
        """One store after another that holds every layout and serves it on `get`, and
        for which verify does not report the selected entries `ok`."""
        digests = {held.sha256 for held in self.held.values()}
        for failure in ("size_mismatch", "hash_mismatch", "missing", "unreported"):
            store = self.use_store(FakeStore())
            store.objects = dict(self.store.objects)
            if failure == "unreported":
                store.unreported = digests
            else:
                store.status = dict.fromkeys(digests, failure)
            yield failure, store
        self.use_store(self.store)

    def test_the_fixture_paths_are_the_ones_hardening_reads(self) -> None:
        macros = (REPO_ROOT / "librelane" / "macros" / "macros.yaml").read_text(encoding="utf-8")
        for macro in MACROS:
            self.assertIn(f"- dir::../{gds_rel(macro)}\n", macros)

    def test_a_byte_reading_check_sees_the_selected_digest_after_custody_and_retrieval(self) -> None:
        for state in ("absent", "stale"):
            self.checkout(state)
            self.store.calls.clear()
            for macro in MACROS:
                with self.subTest(checkout=state, macro=macro):
                    path = stored_layout.for_check(self.root, self.root / gds_rel(macro))
                    self.assertEqual(path, self.root / gds_rel(macro))
                    self.assertEqual(sha256(path.read_bytes()), self.held[macro].sha256)
            self.assertEqual(self.store.verbs(), ["verify", "get"] * 3, "custody first, then klt artifact get")

    def test_a_retrieval_failure_stops_the_check_and_leaves_no_stale_bytes(self) -> None:
        for state in ("absent", "stale"):
            for failure, verbs in {"refused": ["verify"], "not stored": ["verify"], "get refused": ["verify", "get"], "other bytes": ["verify", "get"]}.items():
                self.checkout(state)
                store = self.use_store(FakeStore())
                store.objects = {} if failure == "not stored" else dict(self.store.objects)
                store.refuse = failure == "refused"
                store.refuse_get = failure == "get refused"
                store.lying_get = failure == "other bytes"
                for macro in MACROS:
                    with self.subTest(checkout=state, failure=failure, macro=macro):
                        with self.assertRaises(stored_layout.StoredLayoutError):
                            stored_layout.for_check(self.root, self.root / gds_rel(macro))
                        self.assertFalse((self.root / gds_rel(macro)).exists(), "bytes of another revision were left to read")
                self.assertEqual(store.verbs(), verbs * 3)

    def test_without_custody_no_consumer_gets_a_layout_even_one_already_in_place(self) -> None:
        """Retrieval would succeed in every case here: only the verify result is wrong."""
        for state in ("absent", "stale", "current"):
            for failure, store in self.without_custody():
                self.checkout(state)
                with self.subTest(checkout=state, failure=failure):
                    for macro in MACROS:
                        with self.assertRaises(stored_layout.CustodyError):
                            stored_layout.for_check(self.root, self.root / gds_rel(macro))
                    self.assertEqual(stored_layout.main(["fetch", "--root", str(self.root)]), 1, "make stored-layouts passed")
                    self.assertEqual(stored_layout.main(["custody", "--root", str(self.root)]), 1)
                    self.assertEqual(set(store.verbs()), {"verify"}, "a layout was fetched without custody")

    def test_a_link_at_the_selected_path_is_refused_and_what_it_names_is_left_alone(self) -> None:
        rel = gds_rel("cryo_char_block")
        path, elsewhere = self.root / rel, self.tmp / "elsewhere"
        elsewhere.mkdir()
        for label, data in (("other bytes", b"another layout"), ("the selected bytes", layout_bytes("cryo_char_block"))):
            (elsewhere / path.name).write_bytes(data)
            for link, target in ((path, elsewhere / path.name), (path.parent, elsewhere)):
                shutil.rmtree(path.parent)
                if link == path:
                    path.parent.mkdir()
                link.symlink_to(target)
                for refuse in (True, False):
                    self.store.refuse = refuse
                    with self.subTest(target=label, link=link.name, broker="refuses" if refuse else "ok"):
                        with self.assertRaisesRegex(stored_layout.StoredLayoutError, "symbolic link"):
                            stored_layout.for_check(self.root, path)
                        with self.assertRaisesRegex(stored_layout.StoredLayoutError, "symbolic link"):
                            stored_layout.rehash(self.root, self.held["cryo_char_block"])
                        with self.assertRaisesRegex(stored_layout.StoredLayoutError, "symbolic link"):
                            stored_layout.install(self.root, elsewhere, [rel])
                        self.assertEqual((elsewhere / path.name).read_bytes(), data)
                link.unlink()
                path.parent.mkdir(exist_ok=True)

    def test_another_name_for_a_stored_path_is_held_to_the_same_rule(self) -> None:
        rel = gds_rel("cryo_char_block")
        self.checkout("stale")
        alias, link = self.tmp / "alias", self.tmp / "link.gds"
        alias.symlink_to(self.root)
        link.symlink_to(self.root / rel)
        for name in (alias / rel, link, self.root / "ip" / "antifuse_macro" / ".." / "cryo_char_block" / "gds" / "cryo_char_block.gds"):
            with self.subTest(name=str(name.relative_to(self.tmp))):
                self.checkout("stale")
                self.assertEqual(stored_layout.for_check(self.root, name), self.root / rel)
                self.assertEqual(stored_layout.sha256_file(self.root / rel), self.held["cryo_char_block"].sha256)
        # A link at the tree path, reached through the alias, still names the stored output.
        (self.root / rel).unlink()
        (self.root / rel).symlink_to(self.tmp / "other.gds")
        with self.assertRaisesRegex(stored_layout.StoredLayoutError, "symbolic link"):
            stored_layout.for_check(self.root, alias / rel)

    def test_a_layout_that_stays_in_git_is_read_from_the_tree_with_no_store(self) -> None:
        self.use_store(OfflineStore())
        tracked = self.root / "ip" / "efuse_otp_ctrl" / "gds" / "efuse_otp_ctrl.gds"
        tracked.parent.mkdir(parents=True)
        tracked.write_bytes(b"tracked")
        self.assertEqual(stored_layout.for_check(self.root, tracked), tracked)
        outside = self.tmp / "elsewhere.gds"
        self.assertEqual(stored_layout.for_check(self.root, outside), outside)
        for rel in still_in_git(REPO_ROOT):
            self.assertEqual(stored_layout.for_check(REPO_ROOT, REPO_ROOT / rel), REPO_ROOT / rel)

    def test_local_hardening_fetches_the_selected_digest_or_stops(self) -> None:
        """`make stored-layouts`, the prerequisite of every flow that loads macros.yaml."""
        for state in ("absent", "stale"):
            with self.subTest(checkout=state):
                self.checkout(state)
                self.store.calls.clear()
                self.assertEqual(stored_layout.main(["fetch", "--root", str(self.root)]), 0)
                for macro in MACROS:
                    self.assertEqual(stored_layout.sha256_file(self.root / gds_rel(macro)), self.held[macro].sha256)
                self.assertEqual(self.store.verbs(), ["verify", "get"] * 3)
                # Already in place: nothing is fetched again, and custody is still asked for.
                self.store.calls.clear()
                self.assertEqual(stored_layout.main(["fetch", "--root", str(self.root)]), 0)
                self.assertEqual(self.store.verbs(), ["verify"] * 3)
                for refusal in ("refuse", "refuse_get"):
                    self.checkout(state)
                    with mock.patch.object(self.store, refusal, True):
                        self.assertEqual(stored_layout.main(["fetch", "--root", str(self.root)]), 1)
                    self.assertFalse((self.root / gds_rel(MACROS[0])).exists())

    def test_every_flow_that_loads_the_macros_runs_the_fetch_first(self) -> None:
        rules: dict[str, list[str]] = {}
        rule = None
        for line in (REPO_ROOT / "Makefile").read_text(encoding="utf-8").splitlines():
            if line[:1].isalpha() and ":" in line and "=" not in line.split(":")[0]:
                rule = line
            elif line.startswith("\t") and "${LIBRELANE_CONFIGS}" in line and rule:
                rules[rule.split(":")[0]] = rule.split(":", 1)[1].split("##")[0].split()
        self.assertGreaterEqual(len(rules), 9, sorted(rules))
        for target, prerequisites in rules.items():
            self.assertIn("stored-layouts", prerequisites, f"make {target} loads the macros without fetching the stored layouts")
        inherited = ("MAKEFLAGS", "MFLAGS", "MAKEFILES", "MAKEOVERRIDES", "SLOT")
        env = {key: value for key, value in os.environ.items() if key not in inherited}
        env["STORED_LAYOUTS"] = "rehash"  # a variable left in the environment does not drop custody
        # The Spot job has no broker, and says so on the command line: it re-hashes what it unpacked.
        self.assertIn('make "$target" "${make_vars[@]}" STORED_LAYOUTS=rehash ', (REPO_ROOT / "layout" / "jobs" / "build.sh").read_text(encoding="utf-8"))
        for arguments, action in (([], "fetch"), (["STORED_LAYOUTS=rehash"], "rehash")):
            run = subprocess.run(["make", "-n", "librelane-fast", *arguments], cwd=REPO_ROOT, env=env, capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stderr)
            steps = run.stdout.splitlines()
            fetch = steps.index(f"python3 ip/stored_layout.py {action}")
            flow = next(i for i, step in enumerate(steps) if " librelane --condensed " in step)
            self.assertLess(fetch, flow, "the flow starts before the stored layouts are in place")

    def commit(self) -> None:
        """Make the fixture root a git repository holding what a real one would commit."""
        shutil.copy(REPO_ROOT / "ip" / "stored_layout.py", self.root / "ip" / "stored_layout.py")
        (self.root / "README.md").write_text("\n".join(ASSET_URL.format(macro=macro) for macro in MACROS) + "\n")
        git = ["git", "-C", str(self.root), "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false"]
        for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "fixture"]):
            subprocess.run([*git, *command], check=True, capture_output=True)

    def test_spot_hardening_carries_the_selected_digest_in_place_of_anything_committed(self) -> None:
        # One layout absent (ignored, as hold_output leaves it), one stale and committed, one stale and untracked.
        absent, committed, untracked = MACROS
        (self.root / gds_rel(absent)).unlink()
        (self.root / gds_rel(committed)).write_bytes(layout_bytes(committed, 0))
        ignore = self.root / ".gitignore"
        ignore.write_text(ignore.read_text().replace(f"/{gds_rel(committed)}\n", ""))
        self.commit()
        (self.root / gds_rel(untracked)).write_bytes(layout_bytes(untracked, 0))
        tracked = subprocess.run(["git", "-C", str(self.root), "ls-files", "ip"], capture_output=True, text=True, check=True).stdout.split()
        self.assertIn(gds_rel(committed), tracked)
        self.assertNotIn(gds_rel(absent), tracked)

        tarball = self.tmp / "build.tar.gz"
        with mock.patch.object(spot, "REPO_ROOT", self.root):
            fetched = spot.stored_layouts(("Makefile", "ip", "layout"), self.tmp / "scratch")
            self.assertEqual(sorted(fetched), sorted(gds_rel(macro) for macro in MACROS))
            self.assertEqual(spot.stored_layouts(("layout",), self.tmp / "scratch"), {}, "a precheck tarball carries no macro")
            spot.stage_tarball("HEAD", {}, dict(fetched), tarball, paths=("ip", "layout"), exclude=tuple(fetched))
        self.assertEqual(self.store.verbs(), ["verify", "get"] * 3)
        with tarfile.open(tarball, "r:gz") as tar:
            names = tar.getnames()
            job = self.tmp / "job"
            tar.extractall(job, filter="data")
        for macro in MACROS:
            self.assertEqual(names.count(gds_rel(macro)), 1, f"{macro}: a committed copy travelled beside the fetched one")
            self.assertEqual(stored_layout.sha256_file(job / gds_rel(macro)), self.held[macro].sha256)

        # What the job's `make stored-layouts STORED_LAYOUTS=rehash` runs: no klt, no broker, the committed manifests only.
        (self.tmp / "no-klt").mkdir()
        env = {key: value for key, value in os.environ.items() if key != stored_layout.BROKER_ENV}
        env["PATH"] = str(self.tmp / "no-klt")

        def job_check() -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, str(job / "ip" / "stored_layout.py"), "rehash"], env=env, capture_output=True, text=True, check=False)

        ok = job_check()
        self.assertEqual(ok.returncode, 0, ok.stderr)
        for macro in MACROS:
            self.assertIn(f"{gds_rel(macro)} sha256 {self.held[macro].sha256}", ok.stdout)
        (job / gds_rel(committed)).write_bytes(layout_bytes(committed, 0))
        stale = job_check()
        self.assertEqual(stale.returncode, 1, "the job hardened a stale layout")
        self.assertIn(f"{gds_rel(committed)} is absent or does not hash", stale.stderr)
        (job / gds_rel(committed)).unlink()
        self.assertEqual(job_check().returncode, 1, "the job hardened without the layout")

    def test_a_spot_submit_stops_when_a_stored_layout_cannot_be_retrieved(self) -> None:
        self.commit()
        pins = json.loads((REPO_ROOT / "layout" / "toolchain.json").read_text())
        submit = ["build", "submit", "--group", "ws3-build-fixture", "--dry-run"]
        scratch = self.tmp / "work" / "stored" / "ws3-build-fixture"
        with (
            mock.patch.object(spot, "REPO_ROOT", self.root),
            mock.patch.object(spot, "WORK_DIR", self.tmp / "work"),
            mock.patch.object(spot, "RUNS_DIR", self.tmp / "work" / "runs"),
            mock.patch.object(spot, "check_pins", return_value=pins),
            mock.patch.object(spot, "submitter_command", side_effect=AssertionError("a job was launched")),
            mock.patch.object(spot, "stage_tarball", side_effect=AssertionError("a tarball was staged")),
        ):
            for refusal in ("refuse", "refuse_get"):
                with self.subTest(refusal=refusal), mock.patch.object(self.store, refusal, True):
                    self.assertEqual(spot.main(submit), 1)
            # Custody is the submitting host's to show: a copy an earlier submit left in scratch
            # does not stand in for it, and neither does the one in the checkout.
            for state in ("absent", "stale", "current"):
                for failure, store in self.without_custody():
                    for macro in MACROS:
                        copy = scratch / gds_rel(macro)
                        copy.parent.mkdir(parents=True, exist_ok=True)
                        copy.unlink(missing_ok=True)
                        if state != "absent":
                            copy.write_bytes(layout_bytes(macro, 0 if state == "stale" else 1))
                    with self.subTest(scratch=state, failure=failure):
                        self.assertEqual(spot.main(submit), 1)
                        self.assertEqual(store.verbs(), ["verify"])
        self.assertFalse((self.tmp / "work" / "tarballs").exists())
        self.assertFalse((self.tmp / "work" / "runs").exists())

    def test_a_spot_submit_records_the_stored_layouts_it_staged(self) -> None:
        self.commit()
        pins = json.loads((REPO_ROOT / "layout" / "toolchain.json").read_text())
        with (
            mock.patch.object(spot, "REPO_ROOT", self.root),
            mock.patch.object(spot, "WORK_DIR", self.tmp / "work"),
            mock.patch.object(spot, "RUNS_DIR", self.tmp / "work" / "runs"),
            mock.patch.object(spot, "check_pins", return_value=pins),
            mock.patch.dict(spot.STAGES["build"], {"paths": ("ip", "layout"), "clean": ("ip", "layout")}),
            mock.patch.object(spot, "submitter_command", return_value=[sys.executable, "-c", "pass"]),
        ):
            self.assertEqual(spot.main(["build", "submit", "--group", "ws3-build-fixture", "--dry-run"]), 0)
        staged = json.loads((self.tmp / "work" / "runs" / "ws3-build-fixture.submit.json").read_text())
        self.assertEqual(staged["stored_layouts"], {gds_rel(macro): self.held[macro].sha256 for macro in MACROS})
        with tarfile.open(self.tmp / "work" / "tarballs" / "ws3-build-fixture.tar.gz", "r:gz") as tar:
            for macro in MACROS:
                self.assertEqual(sha256(tar.extractfile(gds_rel(macro)).read()), self.held[macro].sha256)


class RegenerationCheckTest(FixtureCase):
    """A regenerated file is compared with the manifest entry (stored) or the tracked file (in Git)."""

    def regenerate(self, macro: str, data: bytes) -> Path:
        fresh = self.tmp / "regenerated"
        (fresh / gds_rel(macro)).parent.mkdir(parents=True, exist_ok=True)
        (fresh / gds_rel(macro)).write_bytes(data)
        return fresh

    def test_a_stored_output_is_compared_with_its_manifest_entry_and_needs_no_store(self) -> None:
        held = self.hold_all()
        self.use_store(OfflineStore())
        for macro in MACROS:
            with self.subTest(macro=macro):
                data = layout_bytes(macro)
                (self.root / gds_rel(macro)).unlink()  # the layout is not in the checkout at all
                stored_layout.check_regenerated(self.root, self.regenerate(macro, data), [gds_rel(macro)], "0.30.12")
                changed = data[:-1] + bytes([data[-1] ^ 1])
                with self.assertRaisesRegex(stored_layout.StoredLayoutError, held[macro].sha256):
                    stored_layout.check_regenerated(self.root, self.regenerate(macro, changed), [gds_rel(macro)], "0.30.12")

    def test_a_mismatch_names_the_recorded_and_the_running_klayout_version(self) -> None:
        """The same script writes other bytes under another KLayout: that must not read as drift."""
        macro = "rf_char_block"
        self.hold(macro, layout_bytes(macro))  # recorded under 0.30.12
        fresh = self.regenerate(macro, layout_bytes(macro, 2))
        for running, comparable in (("0.30.12", True), ("0.30.13", False)):
            with self.subTest(running=running), self.assertRaises(stored_layout.StoredLayoutError) as caught:
                stored_layout.check_regenerated(self.root, fresh, [gds_rel(macro)], running)
            message = str(caught.exception)
            self.assertIn(f"under KLayout {running}, manifest entry", message)
            self.assertIn("recorded under KLayout 0.30.12", message)
            self.assertEqual("repeat under KLayout 0.30.12" not in message, comparable, message)
        # A tracked file has no recorded version, and the message says so.
        tracked = self.root / gds_rel("antifuse_macro")
        tracked.parent.mkdir(parents=True)
        tracked.write_bytes(layout_bytes("antifuse_macro"))
        fresh = self.regenerate("antifuse_macro", layout_bytes("antifuse_macro", 2))
        with self.assertRaisesRegex(stored_layout.StoredLayoutError, "under KLayout 0.30.13 differ from the tracked file, which does not record"):
            stored_layout.check_regenerated(self.root, fresh, [gds_rel("antifuse_macro")], "0.30.13")

    def test_the_manifest_entry_decides_not_a_copy_in_the_checkout(self) -> None:
        macro = "cryo_char_block"
        self.hold(macro, layout_bytes(macro))
        self.use_store(OfflineStore())
        drifted = layout_bytes(macro, 2)
        (self.root / gds_rel(macro)).write_bytes(drifted)  # a stale copy that happens to match the drift
        with self.assertRaises(stored_layout.StoredLayoutError):
            stored_layout.check_regenerated(self.root, self.regenerate(macro, drifted), [gds_rel(macro)], "0.30.12")

    def test_a_file_that_stays_in_git_keeps_the_tracked_file_comparison(self) -> None:
        self.use_store(OfflineStore())
        macro = "antifuse_macro"
        data = layout_bytes(macro)
        (self.root / gds_rel(macro)).parent.mkdir(parents=True)
        (self.root / gds_rel(macro)).write_bytes(data)
        stored_layout.check_regenerated(self.root, self.regenerate(macro, data), [gds_rel(macro)], "0.30.12")
        with self.assertRaisesRegex(stored_layout.StoredLayoutError, "tracked file"):
            stored_layout.check_regenerated(self.root, self.regenerate(macro, data + b"\0"), [gds_rel(macro)], "0.30.12")
        (self.root / gds_rel(macro)).unlink()
        with self.assertRaisesRegex(stored_layout.StoredLayoutError, "tracked file"):
            stored_layout.check_regenerated(self.root, self.regenerate(macro, data), [gds_rel(macro)], "0.30.12")


def record_problems(root: Path, held: dict[str, stored_layout.Stored]) -> list[str]:
    """What the committed tree must hold for every layout it keeps in the store.

    Needs the manifest, the summary and Git only, so hosted CI runs it. It says
    nothing about custody."""
    readme = (root / "README.md").read_text(encoding="utf-8")
    git = ["git", "-C", str(root)]
    tracked = set(subprocess.run([*git, "ls-files", "ip"], capture_output=True, text=True, check=True).stdout.split("\n"))
    problems = []
    for rel, stored in sorted(held.items()):
        summary = json.loads((root / stored.summary).read_text(encoding="utf-8"))
        if rel in tracked:
            problems.append(f"{rel} is held in the artifact store and still committed")
        if stored.sha256 == stored_layout.IN_GIT_BEFORE_RULE.get(rel):
            problems.append(f"{rel} is held in the artifact store at the revision that stays in Git")
        if subprocess.run([*git, "check-ignore", "-q", rel], check=False).returncode != 0:
            problems.append(f"{rel} is not ignored, so a fetched copy could be committed")
        for held_file in (stored.manifest, stored.summary):
            if held_file not in tracked:
                problems.append(f"{held_file} is not committed")
        if summary.get("schema") != stored_layout.SUMMARY_SCHEMA:
            problems.append(f"{stored.summary} is not a {stored_layout.SUMMARY_SCHEMA} summary")
        for field in ("design_revision", "inputs", "pins", "command", "checks"):
            if not summary.get(field):
                problems.append(f"{stored.summary} has no {field}")
        asset = summary.get("release_asset") or {}
        if asset.get("sha256_uncompressed") != stored.sha256:
            problems.append(f"{stored.summary} does not state the uncompressed SHA-256 of the published GDS")
        if not asset.get("url") or asset["url"] not in readme:
            problems.append(f"README.md does not link the release asset that publishes {rel}")
    return problems


class RepositoryRuleTest(FixtureCase):
    """The committed tree, checked with the manifests alone: what hosted CI keeps."""

    def test_the_only_tracked_layouts_over_the_limit_are_the_ones_in_git_before_the_rule(self) -> None:
        listed = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "-z", "ip"], capture_output=True, check=True).stdout
        over = {
            rel: stored_layout.sha256_file(REPO_ROOT / rel)
            for rel in listed.decode().split("\0")
            if rel and (REPO_ROOT / rel).is_file() and (REPO_ROOT / rel).stat().st_size > 5_000_000
        }
        self.assertEqual(
            over,
            still_in_git(REPO_ROOT),
            "a staged file over 5 MB is held in the artifact store, not committed: see ip/stored_layout.py",
        )

    def test_the_layouts_in_git_before_the_rule_are_still_the_staged_revisions(self) -> None:
        for rel, digest in still_in_git(REPO_ROOT).items():
            macro_dir = REPO_ROOT / Path(rel).parents[1]
            prov = json.loads((macro_dir / "provenance.json").read_text(encoding="utf-8"))
            self.assertEqual(prov["generated_outputs_sha256"][Path(rel).relative_to(Path(rel).parents[1]).as_posix()], digest)

    def test_every_layout_the_tree_holds_in_the_store_is_recorded_and_published(self) -> None:
        self.assertEqual(record_problems(REPO_ROOT, stored_layout.selected(REPO_ROOT)), [])

    def test_the_record_check_reports_what_a_move_to_the_store_must_not_forget(self) -> None:
        self.hold_all()
        held = stored_layout.selected(self.root)
        MixedCheckoutTest.commit(self)
        self.assertEqual(record_problems(self.root, held), [])
        rel = gds_rel("cryo_char_block")
        (self.root / "README.md").write_text("no link\n")
        (self.root / ".gitignore").write_text("")
        subprocess.run(["git", "-C", str(self.root), "add", "-f", rel], check=True)
        with mock.patch.dict(stored_layout.IN_GIT_BEFORE_RULE, {rel: held[rel].sha256}):
            problems = record_problems(self.root, {rel: held[rel]})
        self.assertEqual(
            problems,
            [
                f"{rel} is held in the artifact store and still committed",
                f"{rel} is held in the artifact store at the revision that stays in Git",
                f"{rel} is not ignored, so a fetched copy could be committed",
                f"README.md does not link the release asset that publishes {rel}",
            ],
        )

    def test_a_test_that_opens_a_stored_layout_skips_visibly_where_no_store_is_reachable(self) -> None:
        held = self.hold("cryo_char_block", layout_bytes("cryo_char_block"))
        rel = gds_rel("cryo_char_block")
        self.store.calls.clear()
        with (
            mock.patch.object(staged_layouts, "REPO_ROOT", self.root),
            mock.patch.object(stored_layout, "store_configured", return_value=False),
        ):
            self.assertTrue(staged_layouts.is_stored(self.root / rel))
            with self.assertRaises(unittest.SkipTest):
                staged_layouts.staged_layout(rel)
            # A layout that stays in Git is read from the tree, store or no store.
            self.assertEqual(staged_layouts.staged_layout("ip/efuse_otp_ctrl/gds/efuse_otp_ctrl.gds"), self.root / "ip/efuse_otp_ctrl/gds/efuse_otp_ctrl.gds")
        self.assertEqual(self.store.calls, [])
        self.assertEqual(held.path, rel)

    def test_strict_mode_needs_the_id_a_skip_inside_a_subtest_reports(self) -> None:
        """`test_lef_antenna` opens each layout in a `subTest`, so the id to list carries its parameters."""
        rel = gds_rel("rf_char_block")
        self.hold("rf_char_block", layout_bytes("rf_char_block"))

        class Reader(unittest.TestCase):
            def test_reads(self) -> None:
                for macro in ("rf_char_block", "efuse_otp_ctrl"):
                    with self.subTest(macro=macro):
                        staged_layouts.staged_layout(gds_rel(macro))

        result = unittest.TestResult()
        with (
            mock.patch.object(staged_layouts, "REPO_ROOT", self.root),
            mock.patch.object(stored_layout, "store_configured", return_value=False),
        ):
            Reader("test_reads").run(result)
        self.assertTrue(result.wasSuccessful(), result.errors)
        skipped = [test.id() for test, _ in result.skipped]
        bare = Reader("test_reads").id()
        self.assertEqual(skipped, [f"{bare} (macro='rf_char_block')"])
        skip_list = self.tmp / "ci_skips.txt"
        for listed, errors in (
            (bare, [f"unlisted skip: {skipped[0]}", f"listed but not skipped (remove it): {bare}"]),
            (skipped[0], []),
        ):
            with self.subTest(listed=listed):
                skip_list.write_text(f"{listed}  # {rel} is held in the artifact store\n", encoding="utf-8")
                self.assertEqual(run_strict.compare_skips(skipped, run_strict.read_skip_list(skip_list)), errors)

    def test_a_test_that_opens_a_stored_layout_fails_when_the_store_refuses(self) -> None:
        held = self.hold("cryo_char_block", layout_bytes("cryo_char_block"))
        rel = gds_rel("cryo_char_block")
        (self.root / rel).unlink()
        with (
            mock.patch.object(staged_layouts, "REPO_ROOT", self.root),
            mock.patch.object(stored_layout, "store_configured", return_value=True),
        ):
            self.assertEqual(sha256(staged_layouts.staged_layout(rel).read_bytes()), held.sha256)
            # The file is checked each time it is opened: a copy replaced since the last read is not read.
            (self.root / rel).write_bytes(layout_bytes("cryo_char_block", 0))
            self.assertEqual(sha256(staged_layouts.staged_layout(rel).read_bytes()), held.sha256)
            # So is custody, though the right bytes are in place.
            self.store.refuse = True
            try:
                staged_layouts.staged_layout(rel)
            except unittest.SkipTest:  # would otherwise skip this very test, and pass
                self.fail("a store that refuses was reported as a skip")
            except stored_layout.StoredLayoutError:
                pass
            else:
                self.fail("a store that refuses still produced a layout to read")


class FirstMoveTest(unittest.TestCase):
    """The documented first move, rehearsed on a copy of this repository.

    `layout/README.md` gives the steps. Following them must leave every other test in
    this module, the Spot build tests and every test that opens a staged layout passing
    with no edit to a test or to `IN_GIT_BEFORE_RULE`: without a store, where the readers
    skip, and with one (`FakeStore` behind a `klt` on PATH), where they read."""

    PATHS = (".", ":(exclude)layout/*/records")
    SPOT_SUBMIT = "test_layout_flow.BuildStageTest.test_build_submit_checks_all_build_paths_and_clones_no_upstream"
    READERS = ("test_lef_antenna", "test_padring", "test_thin_oxide_native_lvs")
    RUN = (
        "import sys, unittest, test_stored_layout as module; del module.FirstMoveTest; "
        "suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:]); "
        "result = unittest.TextTestRunner().run(suite); "
        "print(*(f'{test.id()}: {reason}' for test, reason in result.skipped), sep='\\n'); "
        "sys.exit(not result.wasSuccessful())"
    )
    KLT = """#!{python}
import sys
from pathlib import Path
sys.path.insert(0, {tests!r})
from test_stored_layout import FakeStore
store = FakeStore()
store.objects = {{path.name: path.read_bytes() for path in Path({objects!r}).iterdir()}}
answer = store(sys.argv[1:])
sys.stdout.write(answer.stdout)
sys.stderr.write(answer.stderr)
sys.exit(answer.returncode)
"""

    def setUp(self) -> None:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root, self.objects, self.bin = tmp / "repo", tmp / "objects", tmp / "bin"
        self.objects.mkdir()
        self.bin.mkdir()
        klt = self.bin / "klt"
        klt.write_text(self.KLT.format(python=sys.executable, tests=str(self.root / "tests"), objects=str(self.objects)), encoding="utf-8")
        klt.chmod(0o755)
        listed = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "-z", *self.PATHS], capture_output=True, text=True, check=True).stdout
        for rel in filter(None, listed.split("\0")):
            if (REPO_ROOT / rel).is_file():
                (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(REPO_ROOT / rel, self.root / rel)
        self.git("init", "-q")
        self.commit("-f")

    def git(self, *args: str) -> str:
        identity = ["-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.looseCompression=0", "-c", "core.fsync=none"]
        return subprocess.run(["git", "-C", str(self.root), *identity, *args], capture_output=True, text=True, check=True).stdout

    def commit(self, *add: str) -> None:
        self.git("add", "-A", *add)
        self.git("commit", "-q", "-m", "fixture")

    def move(self, rel: str) -> None:
        """What the change that moves `rel` does: stage a new revision, then the documented steps."""
        macro = Path(rel).stem
        before = (self.root / rel).read_bytes()
        libname = b"\x00\x08\x02\x06LIB\x00"
        self.assertEqual(before.count(libname), 1)
        # Another library name of the same length: another revision, still a valid stream over the real limit.
        (self.root / rel).write_bytes(before.replace(libname, b"\x00\x08\x02\x06NEW\x00"))
        url = ASSET_URL.format(macro=macro)
        store = FakeStore()
        with mock.patch.object(stored_layout, "run_klt", store), mock.patch("builtins.print"):
            ref = stored_layout.hold_output(
                self.root,
                self.root,
                rel,
                klayout_version="0.30.12",
                design_revision={"repo": f"https://github.com/2AMLogic/{macro}", "commit": "0" * 40},
                inputs={rel: "1" * 64},
                command=f"stage_{macro}.py --raw-dir sibling",
                checks={"upstream_input_sha256_pins": "pass"},
                release_asset=url,
            )
        prov_path = self.root / "ip" / macro / "provenance.json"
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        prov["generated_outputs_sha256"][f"gds/{macro}.gds"] = stored_layout.sha256_file(self.root / rel)
        prov["stored_outputs"] = {f"gds/{macro}.gds": ref}
        prov_path.write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
        for digest, data in store.objects.items():
            (self.objects / digest).write_bytes(data)
        # The thin-oxide LVS summary stands on the cryo layout's bytes: another revision is replayed.
        lvs = self.root / "docs" / "verification" / "thin_oxide_native_lvs_summary.json"
        lvs.write_text(lvs.read_text(encoding="utf-8").replace(sha256(before), stored_layout.sha256_file(self.root / rel)), encoding="utf-8")
        with open(self.root / "README.md", "a", encoding="utf-8") as handle:
            handle.write(f"\n[{macro}]({url})\n")
        self.git("rm", "-q", "--cached", rel)
        self.commit()
        (self.root / rel).unlink()  # a fresh checkout has no file there

    def run_tests(self, *names: str, store: bool) -> list[str]:
        """Run tests of the copy; they must pass. Returns the skips that name the artifact store."""
        env = {key: value for key, value in os.environ.items() if key != stored_layout.BROKER_ENV}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        if store:
            env.update({stored_layout.BROKER_ENV: "fixture", "PATH": f"{self.bin}{os.pathsep}{env['PATH']}"})
        run = subprocess.run([sys.executable, "-c", self.RUN, *names], cwd=self.root / "tests", env=env, capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 0, run.stderr[-4000:])
        return [line for line in run.stdout.splitlines() if "held in the artifact store" in line]

    def test_the_documented_first_move_needs_no_edit_to_a_test(self) -> None:
        remaining = list(still_in_git(REPO_ROOT))
        for moved, rel in enumerate(remaining, 1):
            self.move(rel)
            with self.subTest(moved=remaining[:moved]):
                self.assertIn(rel, stored_layout.selected(self.root))
                self.assertEqual(list(still_in_git(self.root)), remaining[moved:])
                self.assertNotIn(rel, self.git("ls-files", "ip").splitlines())
                self.run_tests("test_stored_layout", self.SPOT_SUBMIT, store=False)
        skips = self.run_tests(*self.READERS, store=False)
        for rel in remaining:
            self.assertTrue(any(rel in skip for skip in skips), f"no reader of {rel} skipped, so none opens it")
        if stored_layout.selected(REPO_ROOT):
            return  # a layout has really moved: the simulated store does not hold its bytes
        self.assertEqual(self.run_tests(*self.READERS, store=True), [], "a reader skipped where the store is reachable")
        for rel in remaining:
            self.assertTrue((self.root / rel).is_file(), f"no test read {rel} through the store")


def load_stage(macro: str):
    script = next((REPO_ROOT / "ip" / macro / "script").glob("stage_*.py"))
    spec = importlib.util.spec_from_file_location(f"stored_layout_test_{macro}", script)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(HAS_KLAYOUT_DB, "klayout.db Python bindings not installed in active interpreter")
class StageScriptTest(FixtureCase):
    """Each of the three stage scripts, run end to end on a fixture sibling whose GDS is
    not in its tree: the input comes from a release asset, the output goes to the store."""

    def sibling(self, macro: str):
        """Write the macro's fixture sibling; return (stage module, argv, companion view to corrupt)."""
        stage = load_stage(macro)
        sibling = self.tmp / f"sibling-{macro}"
        files: dict[Path, bytes] = {}
        if macro == "antifuse_macro":
            views = {name: f"fixture {name}\n".encode() for name in ("antifuse_macro.lef", "antifuse_macro.v", "antifuse_macro.lib", "antifuse_macro.cdl")}
            rtl = {name: f"module {name[:-2]}; endmodule\n".encode() for name in stage.UPSTREAM_RTL_SHA256}
            files = {sibling / "layout" / "antifuse_macro" / name: data for name, data in views.items()}
            files.update({sibling / "rtl" / name: data for name, data in rtl.items()})
            pins = {"UPSTREAM_MACRO_SHA256": views, "UPSTREAM_RTL_SHA256": rtl}
            argv = ["--macro-dir", str(sibling / "layout" / "antifuse_macro"), "--rtl-dir", str(sibling / "rtl")]
            existing, child = ["vh/antifuse_macro__pp.v"], "leaf"
            corrupt = sibling / "layout" / "antifuse_macro" / "antifuse_macro.lef"
        elif macro == "cryo_char_block":
            views = {name: f"fixture {name}\n".encode() for name in ("cryo_char_block.lib", "cryo_char_block.v", "cryo_char_block.spice")}
            views["cryo_char_block.lef"] = b"VERSION 5.7 ;\nMACRO cryo_char_block\n  SIZE 3048.000 BY 1700.000 ;\nEND cryo_char_block\n"
            files = {sibling / "layout" / "block" / "v2" / name: data for name, data in views.items()}
            pins = {"UPSTREAM_SHA256": views}
            argv = ["--raw-dir", str(sibling)]
            existing, child = ["vh/cryo_char_block__pp.v", "vh/cryo_char_block_behav.v"], "leaf"
            corrupt = sibling / "layout" / "block" / "v2" / "cryo_char_block.spice"
        else:
            names = sorted(stage.ACTIVE_SIGNAL_PINS) + [f"analog_{i}" for i in range(83 - len(stage.ACTIVE_SIGNAL_PINS))]
            lef = "".join(f"  PIN {name}\n    DIRECTION INOUT ;\n    USE SIGNAL ;\n  END {name}\n" for name in names)
            views = {name: f"fixture {name}\n".encode() for name in ("rf_char_block.lib", "rf_char_block.spice", "rf_char_block.v", "rf_char_block.pnl.v", "rf_char_block.socket.json")}
            views["rf_char_block.lef"] = lef.encode()
            files = {sibling / "layout" / "rf_char_mvp" / "build" / name: data for name, data in views.items()}
            files[sibling / "rtl" / "rf_sel_reg.sv"] = b"module rf_sel_reg; endmodule\n"
            pins = {"UPSTREAM_SHA256": {**views, "rf_sel_reg.sv": files[sibling / "rtl" / "rf_sel_reg.sv"]}}
            argv = ["--raw-dir", str(sibling)]
            existing, child = [], "density_fill"
            corrupt = sibling / "layout" / "rf_char_mvp" / "build" / "rf_char_block.lib"
            (self.root / "src").mkdir(exist_ok=True)
        for path, data in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        for rel in existing:
            path = self.root / "ip" / macro / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"// fixture {rel}\n", encoding="utf-8")

        # The sibling's layout: a top cell and one subcell. It is never written into the sibling's tree.
        layout = db.Layout()
        layout.dbu = 0.001
        top, leaf = layout.create_cell(macro), layout.create_cell(child)
        leaf.shapes(layout.layer(34, 0)).insert(db.Box(0, 0, 1000, 1000))
        top.insert(db.CellInstArray(leaf.cell_index(), db.Trans(db.Point(50000, 50000))))
        options = db.SaveLayoutOptions()
        options.gds2_write_timestamps = False
        self.asset = self.tmp / f"{macro}.asset.gds"
        layout.write(str(self.asset), options)
        gds_name = f"{macro}.gds"
        gds_pins = "UPSTREAM_MACRO_SHA256" if macro == "antifuse_macro" else "UPSTREAM_SHA256"
        self.pin = sha256(self.asset.read_bytes())
        for table, entries in pins.items():
            digests = {name: sha256(data) for name, data in entries.items()}
            if table == gds_pins:
                digests[gds_name] = self.pin
            self.enterContext(mock.patch.dict(getattr(stage, table), digests, clear=True))
        self.sibling_manifest = write_manifest(self.tmp / f"{macro}.sibling.manifest.json", [manifest_entry(stage.UPSTREAM_GDS, self.asset.read_bytes(), "2AMLogic/sibling")])
        self.enterContext(mock.patch.object(stage, "REPO_ROOT", self.root))
        if hasattr(stage, "extract_pin_antenna_lines"):
            lines = lambda ly, top, blocks, active: {pin: [] for pin in active}  # noqa: E731
            self.enterContext(mock.patch.object(stage, "extract_pin_antenna_lines", lines))
        return stage, argv, corrupt

    def stage_from_asset(self, stage, argv: list[str], macro: str, asset: Path | None = None, *extra: str) -> None:
        stage.main([*argv, "--gds-asset", str(asset or self.asset), "--sibling-manifest", str(self.sibling_manifest), "--release-asset", ASSET_URL.format(macro=macro), *extra])

    def staged_nothing(self, macro: str) -> bool:
        macro_dir = self.root / "ip" / macro
        return not (macro_dir / "provenance.json").exists() and not list(macro_dir.glob("gds/*")) and not (macro_dir / "stored").exists()

    def test_a_matching_asset_is_staged_and_the_staged_bytes_are_held_by_manifest(self) -> None:
        for macro in MACROS:
            with self.subTest(macro=macro):
                stage, argv, _ = self.sibling(macro)
                self.stage_from_asset(stage, [f"{option}={value}" for option, value in zip(argv[::2], argv[1::2])], macro)
                prov = json.loads((self.root / "ip" / macro / "provenance.json").read_text())
                held = stored_layout.selected(self.root)[gds_rel(macro)]
                staged = sha256((self.root / gds_rel(macro)).read_bytes())
                self.assertNotEqual(staged, self.pin, "staging rewrites the stream: the output is not the input")
                self.assertEqual(held.sha256, staged)
                self.assertEqual(prov["generated_outputs_sha256"][f"gds/{macro}.gds"], staged)
                self.assertEqual(self.store.objects[staged], (self.root / gds_rel(macro)).read_bytes())
                self.assertEqual(stored_layout.entry_named(self.root / held.manifest, gds_rel(macro))["sha256"], staged)
                summary = json.loads((self.root / held.summary).read_text())
                self.assertEqual(summary["output"]["sha256"], staged)
                # The pinned commit still names the design revision, and the input keeps its own digest.
                self.assertEqual(prov["upstream_commit"], stage.UPSTREAM_COMMIT)
                self.assertEqual(summary["design_revision"], {"repo": stage.UPSTREAM_REPO, "commit": stage.UPSTREAM_COMMIT})
                self.assertEqual(prov["upstream_inputs"][stage.UPSTREAM_GDS], self.pin)
                self.assertEqual(summary["inputs"][stage.UPSTREAM_GDS], self.pin)
                self.assertEqual(summary["pins"]["klayout"], db.__version__)
                self.assertEqual(summary["checks"]["gds_subcell_prefix"], f"{macro}__")
                script = next((REPO_ROOT / "ip" / macro / "script").glob("stage_*.py")).relative_to(REPO_ROOT).as_posix()
                self.assertTrue(summary["command"].startswith(f"{script} --"), summary["command"])
                self.assertIn(f"--gds-asset {self.asset.name} --sibling-manifest {self.sibling_manifest.name}", summary["command"])
                self.assertNotIn(str(self.tmp), json.dumps(summary), "a host path leaked into the summary")
                # A gzipped asset of the same layout stages the same bytes.
                gz = self.tmp / f"{macro}.asset.gds.gz"
                gz.write_bytes(gzip.compress(self.asset.read_bytes()))
                self.stage_from_asset(stage, argv, macro, gz)
                self.assertEqual(sha256((self.root / gds_rel(macro)).read_bytes()), staged)
                self.assertEqual(self.store.verbs().count("put"), MACROS.index(macro) + 1, "one revision, stored once")

    def test_a_corrupt_asset_or_a_bad_sibling_entry_is_rejected_before_staging(self) -> None:
        for macro in MACROS:
            stage, argv, _ = self.sibling(macro)
            good = self.asset.read_bytes()
            name = stage.UPSTREAM_GDS
            bad_assets = {"one flipped byte": bytes([good[0] ^ 1]) + good[1:], "truncated gzip": gzip.compress(good)[:-9]}
            bad_manifests = {
                "missing entry": [manifest_entry("layout/other.gds", good)],
                "conflicting entry": [manifest_entry(name, good + b"x")],
                "two entries": [manifest_entry(name, good), manifest_entry(name, good + b"x")],
            }
            for label, data in bad_assets.items():
                with self.subTest(macro=macro, asset=label):
                    asset = self.tmp / "bad.asset"
                    asset.write_bytes(data)
                    with self.assertRaises(stored_layout.StoredLayoutError):
                        self.stage_from_asset(stage, argv, macro, asset)
                    self.assertTrue(self.staged_nothing(macro))
            for label, entries in bad_manifests.items():
                with self.subTest(macro=macro, manifest=label):
                    keep = self.sibling_manifest.read_text()
                    write_manifest(self.sibling_manifest, entries)
                    with self.assertRaises(stored_layout.StoredLayoutError):
                        self.stage_from_asset(stage, argv, macro)
                    self.sibling_manifest.write_text(keep)
                    self.assertTrue(self.staged_nothing(macro))
            with self.subTest(macro=macro, options="asset without the sibling manifest"), self.assertRaises(stored_layout.StoredLayoutError):
                stage.main([*argv, "--gds-asset", str(self.asset)])
            with self.subTest(macro=macro, options="neither: the GDS is not in the sibling's tree"), self.assertRaises(FileNotFoundError):
                stage.main(argv)
            self.assertTrue(self.staged_nothing(macro))
        self.assertEqual(self.store.calls, [])

    def test_the_companion_view_checks_are_kept(self) -> None:
        for macro in MACROS:
            with self.subTest(macro=macro):
                stage, argv, companion = self.sibling(macro)
                companion.write_bytes(companion.read_bytes() + b"drift")
                with self.assertRaisesRegex(ValueError, f"SHA-256 mismatch on {companion.name}"):
                    self.stage_from_asset(stage, argv, macro)
                self.assertTrue(self.staged_nothing(macro))

    def test_a_second_revision_at_the_same_path_preserves_the_first_record(self) -> None:
        for macro in MACROS:
            with self.subTest(macro=macro):
                stage, argv, _ = self.sibling(macro)
                self.stage_from_asset(stage, argv, macro)
                first = stored_layout.selected(self.root)[gds_rel(macro)]
                kept = {path: (self.root / path).read_bytes() for path in (first.manifest, first.summary)}
                with mock.patch.object(stage, "MACRO_SIZE_UM", (stage.MACRO_SIZE_UM[0], stage.MACRO_SIZE_UM[1] + 1.0)):
                    self.stage_from_asset(stage, argv, macro)
                second = stored_layout.selected(self.root)[gds_rel(macro)]
                self.assertNotEqual(second.sha256, first.sha256)
                self.assertNotEqual(second.manifest, first.manifest)
                self.assertEqual({path: (self.root / path).read_bytes() for path in kept}, kept)
                self.assertEqual(stored_layout.sha256_file(self.root / gds_rel(macro)), second.sha256)

    def test_a_refused_restage_leaves_the_tree_as_it_was(self) -> None:
        """A tracked layout, then a revision the store or the missing release asset refuses."""
        def files() -> dict[str, bytes]:
            return {path.relative_to(self.root).as_posix(): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

        for macro in MACROS:
            stage, argv, _ = self.sibling(macro)
            with mock.patch.object(stored_layout, "LIMIT_BYTES", 5_000_000):
                self.stage_from_asset(stage, argv, macro)
            before = files()
            self.assertIn(gds_rel(macro), before)
            inputs = ["--gds-asset", str(self.asset), "--sibling-manifest", str(self.sibling_manifest)]
            url = ["--release-asset", ASSET_URL.format(macro=macro)]
            new_size = (stage.MACRO_SIZE_UM[0], stage.MACRO_SIZE_UM[1] + 1.0)
            for refusal, options in (("no release asset", []), ("broker refuses", url), ("no custody", url)):
                store = self.use_store(FakeStore())
                store.refuse, store.drops_puts = refusal == "broker refuses", refusal == "no custody"
                with self.subTest(macro=macro, refusal=refusal):
                    with mock.patch.object(stage, "MACRO_SIZE_UM", new_size), self.assertRaises(stored_layout.StoredLayoutError):
                        stage.main([*argv, *inputs, *options])
                    after = files()
                    self.assertEqual({path: after.get(path) for path in before}, before)
                    # `put` ran and custody was refused: its manifest stays, so a repeated run does not store twice.
                    added = [path for path in after if path not in before]
                    self.assertEqual(len(added), int(refusal == "no custody"), added)
                    self.assertTrue(all(path.endswith(".manifest.json") for path in added), added)
            # Accepted, the same revision is installed.
            self.use_store(self.store)
            with mock.patch.object(stage, "MACRO_SIZE_UM", new_size):
                with mock.patch.object(stored_layout, "LIMIT_BYTES", 5_000_000):
                    self.stage_from_asset(stage, argv, macro)
            self.assertNotEqual((self.root / gds_rel(macro)).read_bytes(), before[gds_rel(macro)])

    def test_a_changed_regenerated_byte_fails_offline(self) -> None:
        for macro in MACROS:
            with self.subTest(macro=macro):
                stage, argv, _ = self.sibling(macro)
                self.stage_from_asset(stage, argv, macro)
                (self.root / gds_rel(macro)).unlink()  # held by manifest entry: not in this checkout
                before = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
                self.use_store(OfflineStore())
                self.stage_from_asset(stage, argv, macro, None, "--check")
                with mock.patch.object(stage, "MACRO_SIZE_UM", (stage.MACRO_SIZE_UM[0] + 0.001, stage.MACRO_SIZE_UM[1])):
                    with self.assertRaisesRegex(stored_layout.StoredLayoutError, "regeneration check failed.*manifest entry"):
                        self.stage_from_asset(stage, argv, macro, None, "--check")
                self.assertEqual({path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}, before, "--check wrote into the tree")
                self.use_store(self.store)

    def test_a_file_that_stays_in_git_keeps_the_tracked_file_comparison(self) -> None:
        for macro in MACROS:
            with self.subTest(macro=macro), mock.patch.object(stored_layout, "LIMIT_BYTES", 5_000_000):
                stage, argv, _ = self.sibling(macro)
                self.use_store(OfflineStore())
                self.stage_from_asset(stage, argv, macro)
                prov = json.loads((self.root / "ip" / macro / "provenance.json").read_text())
                self.assertNotIn("stored_outputs", prov)
                self.assertFalse((self.root / "ip" / macro / "stored").exists())
                self.stage_from_asset(stage, argv, macro, None, "--check")
                tracked = self.root / gds_rel(macro)
                data = tracked.read_bytes()
                tracked.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
                with self.assertRaisesRegex(stored_layout.StoredLayoutError, "tracked file"):
                    self.stage_from_asset(stage, argv, macro, None, "--check")
                self.use_store(self.store)


if __name__ == "__main__":
    unittest.main()
