# SPDX-License-Identifier: Apache-2.0
"""Tests for `scripts/record_version.py`, `docs/versions.json`, and the `README.md` gallery.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from layout import records as layout_records  # noqa: E402
from layout import spot_record  # noqa: E402

SCRIPT_PATH = REPO_ROOT / "scripts" / "record_version.py"
_spec = importlib.util.spec_from_file_location("record_version_under_test", SCRIPT_PATH)
record_version = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = record_version
_spec.loader.exec_module(record_version)


def make_minimal_png(width: int = 64, height: int = 80, rgb: tuple[int, int, int] = (20, 90, 160)) -> bytes:
    """Construct a valid minimal 8-bit RGB PNG image using only stdlib `struct` + `zlib`."""

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFF_FFFF
        return struct.pack(">I4s", len(payload), tag) + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    idat = zlib.compress(row * height)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def write_valid_build_and_precheck(
    layout_dir: Path,
    *,
    label: str,
    repo_commit: str,
    gds_bytes: bytes,
    cob: bool = True,
) -> tuple[str, str, str]:
    """Create intact `build` and `precheck` record bundles under `layout_dir` and return `(build_id, precheck_id, gds_sha)`."""
    gds_sha = hashlib.sha256(gds_bytes).hexdigest()
    short = repo_commit[:7]
    build_id = f"20261208-010000-{short}-build-{label}"
    precheck_id = f"20261208-020000-{short}-precheck-{label}"

    b_bundle = layout_records.reserve(layout_dir / "build" / "records", build_id)
    (b_bundle / "console.log").write_text("build ok\n", encoding="utf-8")
    b_rec = {
        "schema": layout_records.SCHEMA_BUILD,
        "record_id": build_id,
        "status": "pass",
        "repo_commit": repo_commit,
        "gds": {"bytes": len(gds_bytes), "name": "chip_top.gds", "sha256": gds_sha},
        "checks": {"die_matches_pin": True},
        "evidence": layout_records.evidence(b_bundle),
    }
    layout_records.write_record(b_bundle, b_rec)

    p_bundle = layout_records.reserve(layout_dir / "precheck" / "records", precheck_id)
    step_rel = "02-klayout-checkpadmask"
    if cob:
        step_dir = p_bundle / "flow" / step_rel
        step_dir.mkdir(parents=True, exist_ok=True)
        (step_dir / spot_record.PAD_MASK_LOG).write_text(
            f"{spot_record.PAD_MASK_SUCCESS}\n", encoding="utf-8"
        )
    (p_bundle / "console.log").write_text("precheck ok\n", encoding="utf-8")
    p_rec = {
        "schema": layout_records.SCHEMA_PRECHECK,
        "record_id": precheck_id,
        "status": "pass",
        "repo_commit": repo_commit,
        "input": {"bytes": len(gds_bytes), "name": "chip_top.gds", "sha256": gds_sha},
        "options": {"cob": cob, "slot": "1x1"},
        "pad_mask": {"status": "pass" if cob else "skipped", "step_dir": step_rel if cob else None},
        "metrics": {"klayout__feol_error__count": 0, "klayout__beol_error__count": 0},
        "evidence": layout_records.evidence(p_bundle),
    }
    layout_records.write_record(p_bundle, p_rec)
    return build_id, precheck_id, gds_sha


def write_die_json(layout_dir: Path, build_id: str, precheck_id: str, gds_sha: str, size: int = 1234) -> None:
    (layout_dir / "die.json").write_text(
        json.dumps(
            {
                "schema": "gf180-ws-run3.layout.die/1",
                "gds": {"bytes": size, "name": "chip_top.gds", "sha256": gds_sha},
                "build_record": build_id,
                "precheck_record": precheck_id,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


class CommittedVersionsTest(unittest.TestCase):
    def test_committed_manifest_and_readme_section_validate(self):
        record_version.check_all()
        res = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "check"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("are current", res.stdout)


class VersionLifecycleTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.layout = self.root / "layout"
        self.layout.mkdir(parents=True)
        self.manifest = self.root / "docs" / "versions.json"
        self.renders = self.root / "docs" / "renders"
        self.readme = self.root / "README.md"
        self.readme.write_text(
            "# Demo\n\n## Shippable versions\n\n"
            f"{record_version.BEGIN_MARKER}\n{record_version.END_MARKER}\n",
            encoding="utf-8",
        )
        record_version.save_manifest(
            self.manifest,
            {"schema": record_version.SCHEMA_VERSIONS, "current_version": None, "versions": []},
        )
        record_version.sync_readme(manifest_path=self.manifest, readme_path=self.readme)

    def tearDown(self):
        self._tmp.cleanup()

    def test_record_a0_then_a1_and_b0_updates_hero_and_sorted_table(self):
        c0 = "a" * 40
        b0, p0, sha0 = write_valid_build_and_precheck(
            self.layout, label="a0", repo_commit=c0, gds_bytes=b"gds-a0"
        )
        write_die_json(self.layout, b0, p0, sha0, len(b"gds-a0"))
        png0 = self.root / "spot_a0.png"
        png0.write_bytes(make_minimal_png(120, 160, (10, 20, 30)))

        entry0 = record_version.record_version(
            version="A.0",
            blocks="74-pad frame (6 bare HV, 11 analog), sel_reg, spi_reg_bridge, freq_counter, cbcm_drive",
            png_path=png0,
            repo_root=self.root,
            manifest_path=self.manifest,
            readme_path=self.readme,
            renders_dir=self.renders,
            layout_dir=self.layout,
        )
        self.assertEqual(entry0["version"], "A.0")
        self.assertEqual((entry0["render_width"], entry0["render_height"]), (120, 160))
        self.assertTrue((self.renders / "A.0.png").is_file())
        self.assertIn("### Current shippable die: `A.0`", self.readme.read_text(encoding="utf-8"))
        self.assertIn("![gf180-ws-run3 A.0 top-level layout](docs/renders/A.0.png)", self.readme.read_text(encoding="utf-8"))

        # Advance die.json to A.1 and record A.1 as new current_version
        c1 = "b" * 40
        b1, p1, sha1 = write_valid_build_and_precheck(
            self.layout, label="a1", repo_commit=c1, gds_bytes=b"gds-a1"
        )
        write_die_json(self.layout, b1, p1, sha1, len(b"gds-a1"))
        png1 = self.root / "spot_a1.png"
        png1.write_bytes(make_minimal_png(240, 320, (40, 80, 120)))

        record_version.record_version(
            version="A.1",
            blocks="A.0 spine + antifuse array",
            png_path=png1,
            repo_root=self.root,
            manifest_path=self.manifest,
            readme_path=self.readme,
            renders_dir=self.renders,
            layout_dir=self.layout,
        )

        # Record a Slot-2 candidate B.0 with set_current=False (so A.1 remains current in die.json)
        c2 = "c" * 40
        b2, p2, sha2 = write_valid_build_and_precheck(
            self.layout, label="b0", repo_commit=c2, gds_bytes=b"gds-b0"
        )
        png2 = self.root / "spot_b0.png"
        png2.write_bytes(make_minimal_png(100, 120, (90, 50, 10)))

        record_version.record_version(
            version="B.0",
            blocks="Slot 2 backup configuration",
            png_path=png2,
            build_record_id=b2,
            precheck_record_id=p2,
            set_current=False,
            repo_root=self.root,
            manifest_path=self.manifest,
            readme_path=self.readme,
            renders_dir=self.renders,
            layout_dir=self.layout,
        )

        saved = record_version.load_manifest(self.manifest)
        self.assertEqual([v["version"] for v in saved["versions"]], ["A.0", "A.1", "B.0"])
        self.assertEqual(saved["current_version"], "A.1")
        readme_txt = self.readme.read_text(encoding="utf-8")
        self.assertIn("### Current shippable die: `A.1`", readme_txt)
        self.assertIn("| `A.0` |", readme_txt)
        self.assertIn("| **`A.1`** |", readme_txt)
        self.assertIn("| `B.0` |", readme_txt)

    def test_gds_mode_verifies_sha256_and_renders_via_stub_klayout_python(self):
        c0 = "d" * 40
        gds_bytes = b"real-gds-stream-bytes"
        b0, p0, sha0 = write_valid_build_and_precheck(
            self.layout, label="gds", repo_commit=c0, gds_bytes=gds_bytes
        )
        write_die_json(self.layout, b0, p0, sha0, len(gds_bytes))

        bad_gds = self.root / "wrong.gds"
        bad_gds.write_bytes(b"tampered-gds")
        with self.assertRaisesRegex(record_version.VersionError, "does not match build record"):
            record_version.record_version(
                version="A.0",
                blocks="A.0 spine",
                gds_path=bad_gds,
                repo_root=self.root,
                manifest_path=self.manifest,
                readme_path=self.readme,
                renders_dir=self.renders,
                layout_dir=self.layout,
            )

        # Stub klayout-python wrapper that writes a valid PNG to `-o <out>`
        stub_py = self.root / "stub_kpy.py"
        stub_py.write_text(
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "from pathlib import Path\n"
            "out = Path(sys.argv[sys.argv.index('-o') + 1])\n"
            f"out.write_bytes({make_minimal_png(80, 100)!r})\n",
            encoding="utf-8",
        )
        stub_py.chmod(0o755)

        good_gds = self.root / "chip_top.gds"
        good_gds.write_bytes(gds_bytes)
        entry = record_version.record_version(
            version="A.0",
            blocks="A.0 spine",
            gds_path=good_gds,
            klayout_python=str(stub_py),
            repo_root=self.root,
            manifest_path=self.manifest,
            readme_path=self.readme,
            renders_dir=self.renders,
            layout_dir=self.layout,
        )
        self.assertEqual(entry["gds_sha256"], sha0)
        self.assertTrue((self.renders / "A.0.png").is_file())

    def test_refuses_invalid_version_non_cob_precheck_and_tampered_render(self):
        c0 = "e" * 40
        b_nocob, p_nocob, sha_nocob = write_valid_build_and_precheck(
            self.layout, label="nocob", repo_commit=c0, gds_bytes=b"nocob", cob=False
        )
        write_die_json(self.layout, b_nocob, p_nocob, sha_nocob, 5)
        png = self.root / "p.png"
        png.write_bytes(make_minimal_png())

        with self.assertRaisesRegex(record_version.VersionError, "invalid version"):
            record_version.record_version(
                version="C.0",
                blocks="bad series",
                png_path=png,
                repo_root=self.root,
                manifest_path=self.manifest,
                readme_path=self.readme,
                renders_dir=self.renders,
                layout_dir=self.layout,
            )

        with self.assertRaisesRegex(record_version.VersionError, "failed COB gate"):
            record_version.record_version(
                version="A.0",
                blocks="non-cob attempt",
                png_path=png,
                repo_root=self.root,
                manifest_path=self.manifest,
                readme_path=self.readme,
                renders_dir=self.renders,
                layout_dir=self.layout,
            )

        # Valid record, then tamper with render or README and confirm check_all catches both
        b_ok, p_ok, sha_ok = write_valid_build_and_precheck(
            self.layout, label="ok", repo_commit=c0, gds_bytes=b"ok-gds", cob=True
        )
        write_die_json(self.layout, b_ok, p_ok, sha_ok, 6)
        record_version.record_version(
            version="A.0",
            blocks="A.0 spine",
            png_path=png,
            repo_root=self.root,
            manifest_path=self.manifest,
            readme_path=self.readme,
            renders_dir=self.renders,
            layout_dir=self.layout,
        )

        # Tamper with README section
        orig_readme = self.readme.read_text(encoding="utf-8")
        self.readme.write_text(orig_readme.replace("A.0 spine", "drifted text"), encoding="utf-8")
        with self.assertRaisesRegex(record_version.VersionError, "out of date"):
            record_version.check_all(
                repo_root=self.root,
                manifest_path=self.manifest,
                readme_path=self.readme,
                layout_dir=self.layout,
            )
        self.readme.write_text(orig_readme, encoding="utf-8")

        # Tamper with PNG render bytes
        render_file = self.renders / "A.0.png"
        render_file.write_bytes(make_minimal_png(64, 80, (99, 99, 99)))
        with self.assertRaisesRegex(record_version.VersionError, "render_sha256 differs"):
            record_version.check_all(
                repo_root=self.root,
                manifest_path=self.manifest,
                readme_path=self.readme,
                layout_dir=self.layout,
            )


if __name__ == "__main__":
    unittest.main()
