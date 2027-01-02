# SPDX-License-Identifier: Apache-2.0
"""Tests for the board generators' shared footprint lookup and pad formatting.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the Python standard library is used. No KiCad installation is needed: the
project library, the ``KICAD*_FOOTPRINT_DIR`` variables and the system library
roots are all replaced with temporary directories, so the search order and the
Homebrew-only fallback are exercised the same way on every host.
"""

from __future__ import annotations

import contextlib
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import kicad_footprint  # noqa: E402
from kicad_sexp import find_all, parse_sexp, value, values  # noqa: E402


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bp = _load("board_pcb")
cc = _load("cal_cob_pcb")
st = _load("smu_triax_pcb")
NOT_FOUND = "footprint not found:"
NOT_FOUND_IN_LIBRARIES = "footprint not found in project or KiCad libraries:"
GENERATORS = (
    ("board_pcb", bp, bp.PcbError, NOT_FOUND_IN_LIBRARIES),
    ("cal_cob_pcb", cc, cc.CalCobError, NOT_FOUND),
    ("smu_triax_pcb", st, st.SmuTriaxError, NOT_FOUND),
)

FP_ID = "Package_SMD:Test"
FP_FILE = Path("Package_SMD.pretty") / "Test.kicad_mod"
LOCATIONS = ("project", "project-kicad", "env", "macos", "linux", "homebrew")


class _Host:
    """Temporary stand-ins for every place the lookup searches on a development host."""

    def __init__(self, root: Path) -> None:
        self.lib_dir = root / "lib"
        self.env_dir = root / "env"
        self.system_dirs = {
            "macos": root / "KiCad.app/Contents/SharedSupport/footprints",
            "linux": root / "usr/share/kicad/footprints",
            "homebrew": root / "opt/homebrew/share/kicad/footprints",
        }
        self._paths = {
            "project": self.lib_dir / FP_FILE,
            "project-kicad": self.lib_dir / "kicad" / FP_FILE,
            "env": self.env_dir / FP_FILE,
            **{name: root_dir / FP_FILE for name, root_dir in self.system_dirs.items()},
        }

    def place(self, *names: str) -> None:
        for name in names:
            path = self._paths[name]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name, encoding="utf-8")

    def remove(self, name: str) -> None:
        self._paths[name].unlink()

    def path(self, name: str) -> Path:
        return self._paths[name]

    @contextlib.contextmanager
    def installed(self, **variables):
        """Make this host's KiCad installation the one the lookup sees.

        ``variables`` are the ``KICAD*_FOOTPRINT_DIR`` settings; every other such
        variable is unset for the duration.
        """
        env = {k: v for k, v in os.environ.items() if "FOOTPRINT_DIR" not in k}
        env.update({name: str(value) for name, value in variables.items()})
        with (
            patch.object(
                kicad_footprint,
                "SYSTEM_FOOTPRINT_DIRS",
                tuple(self.system_dirs.values()),
            ),
            patch.dict(os.environ, env, clear=True),
        ):
            yield


class SharedLookupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.host = _Host(Path(tmp.name))

    def test_first_existing_candidate_wins_in_the_shared_order(self):
        self.host.place(*LOCATIONS)
        for winner in LOCATIONS:
            with (
                self.subTest(winner=winner),
                self.host.installed(KICAD10_FOOTPRINT_DIR=self.host.env_dir),
            ):
                found = kicad_footprint.resolve_footprint_path(FP_ID, self.host.lib_dir)
            self.assertEqual(found.read_text(encoding="utf-8"), winner)
            self.host.remove(winner)

    def test_env_dir_is_skipped_when_no_variable_is_set(self):
        self.host.place("env", "linux", "homebrew")
        with self.host.installed():
            self.assertEqual(
                kicad_footprint.resolve_footprint_path(FP_ID, self.host.lib_dir),
                self.host.path("linux"),
            )

    def test_kicad10_dir_beats_the_older_variable_and_an_empty_value_falls_back(self):
        self.host.place("env", "linux", "homebrew")
        env_dir = self.host.env_dir
        for variables in (
            {"KICAD10_FOOTPRINT_DIR": env_dir, "KICAD_FOOTPRINT_DIR": "nowhere"},
            {"KICAD10_FOOTPRINT_DIR": "", "KICAD_FOOTPRINT_DIR": env_dir},
        ):
            with self.subTest(variables=variables), self.host.installed(**variables):
                self.assertEqual(
                    kicad_footprint.resolve_footprint_path(FP_ID, self.host.lib_dir),
                    self.host.path("env"),
                )

    def test_system_roots_end_with_the_homebrew_fallback(self):
        self.assertEqual(
            kicad_footprint.SYSTEM_FOOTPRINT_DIRS,
            (
                Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"),
                Path("/usr/share/kicad/footprints"),
                Path("/opt/homebrew/share/kicad/footprints"),
            ),
        )

    def test_a_miss_raises_file_not_found_naming_the_footprint(self):
        message = (
            f"^footprint not found in project or KiCad libraries: {re.escape(FP_ID)}$"
        )
        with (
            self.host.installed(KICAD10_FOOTPRINT_DIR=self.host.env_dir),
            self.assertRaisesRegex(FileNotFoundError, message),
        ):
            kicad_footprint.resolve_footprint_path(FP_ID, self.host.lib_dir)


class GeneratorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.host = _Host(Path(tmp.name))

    def test_a_homebrew_only_install_resolves_in_every_generator(self):
        self.host.place("homebrew")
        for name, module, _error, _message in GENERATORS:
            with self.subTest(generator=name), self.host.installed():
                self.assertEqual(
                    module.footprint_path(FP_ID, self.host.lib_dir),
                    self.host.path("homebrew"),
                )

    def test_every_generator_keeps_its_own_error_and_message_on_a_miss(self):
        for name, module, error, message in GENERATORS:
            with (
                self.subTest(generator=name),
                self.host.installed(KICAD10_FOOTPRINT_DIR=self.host.env_dir),
                self.assertRaisesRegex(
                    error, f"^{re.escape(message)} {re.escape(FP_ID)}$"
                ),
            ):
                module.footprint_path(FP_ID, self.host.lib_dir)


class FootprintPadsTest(unittest.TestCase):
    def test_rotation_and_uuid_index_include_unnumbered_and_non_copper_pads(self):
        raw = """(footprint "Test"
            (pad "" np_thru_hole circle (at -1 2 270) (layers "*.Cu"))
            (pad "1" smd rect (at 3 4 -120) (layers "F.Paste"))
            (pad "2" smd rect (at 5 6) (layers "F.Cu") (uuid "library-id")))"""
        placed = kicad_footprint.format_footprint_pads(
            raw,
            ref="U1",
            rot=90,
            pad_nets={"": "unused", "1": "unused", "2": 'A"B'},
            net_ids={'A"B': 7},
            uid=str,
            escape_net_quotes=True,
        )
        pads = find_all(parse_sexp(placed, FP_ID), "pad")
        self.assertEqual(
            [values(p, "at") for p in pads],
            [["-1", "2"], ["3", "4", "330"], ["5", "6", "90"]],
        )
        self.assertEqual([values(p, "net") for p in pads], [[], [], ["7", 'A"B']])
        self.assertEqual(
            [value(p, "uuid") for p in pads],
            ["pad:U1::1", "pad:U1:1:2", "pad:U1:2:3"],
        )

    def test_only_adapter_looks_up_explicit_empty_net_name(self):
        raw = '(footprint "Test" (pad "1" smd rect (at 0 0) (layers "F.Cu")))'
        args = ("J1", "Test", FP_ID, 0, 0, 0, "F.Cu", {"1": ""})
        coupon = cc.format_footprint(cc.PlacedPart(*args), {}, {FP_ID: raw})
        self.assertNotIn("(net ", coupon)
        adapter = st.format_footprint(st.PlacedPart(*args), {"": 0}, {FP_ID: raw})
        self.assertIn('(net 0 "")', adapter)
        with self.assertRaises(KeyError):
            st.format_footprint(st.PlacedPart(*args), {}, {FP_ID: raw})


if __name__ == "__main__":
    unittest.main()
