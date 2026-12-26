# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/kicad_fab_export.py, the KiCad fabrication export the board scripts share.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the Python standard library is used. No KiCad installation is needed:
``shutil.which`` and ``subprocess.run`` are replaced, and the fake ``kicad-cli``
writes text in the exact forms KiCad 10 writes, so the six-command transcript,
the board-specific stage between placement and PDF, the error at every stage, the
quiet switch, the relative-path handling and the timestamp normalization are all
exercised through the ``--fab`` entry points of the three generators.
"""

from __future__ import annotations

import contextlib
import csv
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from kicad_fab_export import (  # noqa: E402
    KicadCliRunner,
    export_pcb_fabrication,
    normalize_file,
    normalize_timestamps,
)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bp = _load("board_pcb")
cc = _load("cal_cob_pcb")
st = _load("smu_triax_pcb")

FAKE_CLI = "/fake/bin/kicad-cli"
GERBER_LAYERS = (
    "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
)
FULL_PDF_LAYERS = (
    "F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,F.Fab,B.Fab,Edge.Cuts"
)
BOARD_PDF_LAYERS = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,F.Mask,B.Mask,F.Fab,Edge.Cuts"
GENERATORS = (
    ("board_pcb", bp, bp.PcbError, "board", "2026-12-07", BOARD_PDF_LAYERS),
    ("cal_cob_pcb", cc, cc.CalCobError, "cal_cob", "2026-12-25", FULL_PDF_LAYERS),
    ("smu_triax_pcb", st, st.SmuTriaxError, "smu_triax", "2026-12-07", FULL_PDF_LAYERS),
)
EXPECTED_EVENTS = {
    "board_pcb": [
        "cli:drc",
        "cli:gerbers",
        "cli:drill",
        "cli:pos",
        "cli:bom",
        "jlcpcb",
        "cli:pdf",
        "cli:ipcd356",
    ],
    "cal_cob_pcb": [
        "cli:drc",
        "cli:gerbers",
        "cli:drill",
        "cli:pos",
        "jlcpcb",
        "cli:pdf",
        "cli:ipcd356",
    ],
    "smu_triax_pcb": [
        "stls",
        "cli:drc",
        "cli:gerbers",
        "cli:drill",
        "cli:pos",
        "cli:pdf",
        "cli:ipcd356",
    ],
}
MISSING_CLI = "kicad-cli not found on PATH; cannot run --fab"
RUN_KWARGS = {"capture_output": True, "text": True, "check": False}
BOM_HEADER = '"Refs","Value","Footprint","Qty","DNP","Datasheet","Description"\n'

# Text as KiCad 10.0 writes it on a fresh export, with the wall-clock date of that run.
RAW_DRC = (
    "** Drc report for {stem}.kicad_pcb **\n"
    "** Created on 2026-12-21T04:33:28 **\n"
    "** Report includes: Errors, Warnings, Exclusions **\n"
    "\n"
    "** Found 0 DRC violations **\n"
)
RAW_GBRJOB = (
    "{\n"
    '  "Header": {\n'
    '    "GenerationSoftware": {\n'
    '      "Vendor": "KiCad",\n'
    '      "Application": "Pcbnew",\n'
    '      "Version": "10.0.8-10.0.8~ubuntu24.04.1"\n'
    "    },\n"
    '    "CreationDate": "2026-12-21T04:33:29+00:00"\n'
    "  },\n"
    '  "GeneralSpecs": {\n'
    "  }\n"
    "}\n"
)
RAW_GERBER = (
    "%TF.GenerationSoftware,KiCad,Pcbnew,10.0.8-10.0.8~ubuntu24.04.1*%\n"
    "%TF.CreationDate,2026-12-21T04:33:29+00:00*%\n"
    "%TF.ProjectId,{stem},736d755f-7472-4696-9178-2e6b69636164,A*%\n"
    "%FSLAX46Y46*%\n"
    "G04 Gerber Fmt 4.6, Leading zero omitted, Abs format (unit mm)*\n"
    "G04 Created by KiCad (PCBNEW 10.0.8-10.0.8~ubuntu24.04.1) date 2026-12-21 04:33:29*\n"
    "%MOMM*%\n"
    "%LPD*%\n"
    "G01*\n"
    "X0Y0D02*\n"
    "M02*\n"
)
RAW_DRILL = (
    "M48\n"
    "; DRILL file KiCad 10.0.8-10.0.8~ubuntu24.04.1 date 2026-12-21T04:33:29\n"
    "; FORMAT={-:-/ absolute / metric / decimal}\n"
    "; #@! TF.CreationDate,2026-12-21T04:33:29+00:00\n"
    "; #@! TF.GenerationSoftware,Kicad,Pcbnew,10.0.8-10.0.8~ubuntu24.04.1\n"
    "; #@! TF.FileFunction,Plated,1,4,PTH\n"
    "FMAT,2\n"
    "METRIC\n"
    "T1C0.300\n"
    "%\n"
    "G90\n"
    "G05\n"
    "T1\n"
    "X9.5Y-9.5\n"
    "M30\n"
)


def _raw(raw: str, stem: str) -> str:
    """A fresh KiCad output for ``stem``."""
    return raw.replace("{stem}", stem)


def _normalized(raw: str, stem: str, date: str) -> str:
    """What ``normalize_timestamps`` must turn ``raw`` into for ``stem`` and ``date``."""
    return (
        raw.replace("{stem}", stem)
        .replace("2026-12-21T04:33:28", f"{date}T00:00:00Z")
        .replace("2026-12-21T04:33:29+00:00", f"{date}T00:00:00+00:00")
        .replace(
            "G04 Created by KiCad (PCBNEW 10.0.8-10.0.8~ubuntu24.04.1) date 2026-12-21 04:33:29*",
            "G04 Created by KiCad 10.0 * ",
        )
        .replace(
            "; DRILL file KiCad 10.0.8-10.0.8~ubuntu24.04.1 date 2026-12-21T04:33:29",
            f"; DRILL file KiCad 10.0 date {date}T00:00:00Z",
        )
    )


class _FakeKiCad:
    """Stand-in for ``subprocess.run``: records each command and writes what KiCad would."""

    def __init__(
        self, stem: str, events: list[str], fab_dir: Path, fail_at: int | None = None
    ) -> None:
        self.stem = stem
        self.events = events
        self.fab_dir = fab_dir
        self.fail_at = fail_at
        self.commands: list[list[str]] = []
        self.kwargs: list[dict] = []
        self.fab_listing_at_pdf: list[str] | None = None

    @property
    def kinds(self) -> list[str]:
        return [cmd[2] if cmd[2] != "export" else cmd[3] for cmd in self.commands]

    @staticmethod
    def _write(path: Path, data: str | bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(data, encoding="utf-8", newline="\n")

    def __call__(self, cmd, **kwargs):
        kind = cmd[2] if cmd[2] != "export" else cmd[3]
        self.events.append(f"cli:{kind}")
        self.commands.append(cmd)
        self.kwargs.append(kwargs)
        stage = len(self.commands)
        if stage == self.fail_at:
            return subprocess.CompletedProcess(cmd, 5, f"out {stage}", f"err {stage}")
        out = Path(cmd[cmd.index("-o") + 1])
        if not out.is_absolute():
            out = Path(kwargs["cwd"]) / out
        stem = self.stem
        if kind == "drc":
            self._write(out, _raw(RAW_DRC, stem))
        elif kind == "gerbers":
            self._write(out / f"{stem}-F_Cu.gtl", _raw(RAW_GERBER, stem))
            self._write(out / f"{stem}-B_Cu.gbl", _raw(RAW_GERBER, stem))
            self._write(out / f"{stem}-job.gbrjob", _raw(RAW_GBRJOB, stem))
        elif kind == "drill":
            self._write(out / f"{stem}-PTH.drl", RAW_DRILL)
            self._write(out / f"{stem}-NPTH.drl", RAW_DRILL)
            self._write(out / f"{stem}-PTH-drl_map.pdf", b"%PDF-1.7 drill map\n%%EOF\n")
        elif kind == "pos":
            self._write(out, "Ref,Val,Package,PosX,PosY,Rot,Side\nJ1,X,Y,1,2,0,top\n")
        elif kind == "pdf":
            self.fab_listing_at_pdf = sorted(p.name for p in self.fab_dir.iterdir())
            self._write(out, b"%PDF-1.7 pcb layers\n%%EOF\n")
        elif kind == "ipcd356":
            self._write(out, "C011  X+000000Y+000000D00\nM00\n")
        elif kind == "bom":
            self._write(
                out, "Refs,Value,Footprint,Qty,DNP,LCSC,Datasheet,Description\n"
            )
        else:
            raise AssertionError(f"unexpected kicad-cli command {cmd}")
        return subprocess.CompletedProcess(cmd, 0, f"stdout from {kind}", "")


class RunnerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.board_dir = Path(tmp.name)

    def test_missing_kicad_cli_raises_each_generators_own_error_before_any_command(
        self,
    ):
        for name, module, error_type, stem, _, _ in GENERATORS:
            with (
                self.subTest(generator=name),
                patch("shutil.which", return_value=None),
                patch("subprocess.run") as run,
            ):
                fab_dir = self.board_dir / name / "fab"
                with self.assertRaises(error_type) as caught:
                    module.export_fabrication_outputs(self.board_dir / name, fab_dir)
                self.assertEqual(str(caught.exception), MISSING_CLI)
                run.assert_not_called()
                self.assertFalse(fab_dir.exists())

    def test_run_passes_the_command_from_the_board_directory_and_prints_unless_quiet(
        self,
    ):
        with (
            patch("shutil.which", return_value=FAKE_CLI),
            patch("subprocess.run") as run,
            contextlib.redirect_stdout(io.StringIO()) as verbose,
        ):
            run.return_value = subprocess.CompletedProcess([], 0, "  plotted  \n", "")
            KicadCliRunner(self.board_dir, error_type=RuntimeError).run(
                "pcb", "export", "gerbers", "-o", "x/"
            )
        run.assert_called_once_with(
            [FAKE_CLI, "pcb", "export", "gerbers", "-o", "x/"],
            cwd=self.board_dir,
            **RUN_KWARGS,
        )
        self.assertEqual(verbose.getvalue(), "plotted\n")
        with (
            patch("shutil.which", return_value=FAKE_CLI),
            patch(
                "subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, "plotted\n", ""),
            ),
            contextlib.redirect_stdout(io.StringIO()) as quiet,
        ):
            KicadCliRunner(self.board_dir, quiet=True, error_type=RuntimeError).run(
                "pcb", "export", "gerbers", "-o", "x/"
            )
        self.assertEqual(quiet.getvalue(), "")

    def test_failed_command_raises_the_error_type_with_exit_code_and_output(self):
        with (
            patch("shutil.which", return_value=FAKE_CLI),
            patch("subprocess.run") as run,
        ):
            run.return_value = subprocess.CompletedProcess(
                [], 5, "partial output", "boom"
            )
            with self.assertRaises(RuntimeError) as caught:
                KicadCliRunner(self.board_dir, error_type=RuntimeError).run(
                    "pcb", "drc", "x.kicad_pcb"
                )
        self.assertEqual(
            str(caught.exception),
            f"command failed (exit 5): {FAKE_CLI} pcb drc x.kicad_pcb\nstdout:\npartial output\nstderr:\nboom",
        )


class NormalizeTimestampsTest(unittest.TestCase):
    FORMS = (RAW_DRC, RAW_GBRJOB, RAW_GERBER, RAW_DRILL)

    def test_every_kicad_timestamp_form_is_pinned_to_the_boards_date(self):
        for _, _, _, stem, date, _ in GENERATORS:
            for raw in self.FORMS:
                with self.subTest(stem=stem, form=raw.splitlines()[0]):
                    self.assertEqual(
                        normalize_timestamps(_raw(raw, stem), date),
                        _normalized(raw, stem, date),
                    )

    def test_the_kicad_version_strings_are_pinned_and_the_generation_software_is_kept(
        self,
    ):
        gerber = normalize_timestamps(_raw(RAW_GERBER, "board"), "2026-12-07")
        self.assertIn("G04 Created by KiCad 10.0 * \n%MOMM*%\n", gerber)
        self.assertIn(
            "%TF.GenerationSoftware,KiCad,Pcbnew,10.0.8-10.0.8~ubuntu24.04.1*%\n",
            gerber,
        )
        drill = normalize_timestamps(RAW_DRILL, "2026-12-07")
        self.assertIn("; DRILL file KiCad 10.0 date 2026-12-07T00:00:00Z\n", drill)
        self.assertIn(
            "; #@! TF.GenerationSoftware,Kicad,Pcbnew,10.0.8-10.0.8~ubuntu24.04.1\n",
            drill,
        )

    def test_committed_outputs_carry_only_the_fixed_timestamps(self):
        wall_clock = re.compile(r"\d{4}-\d{2}-\d{2}T(?!00:00:00)")
        for fab_dir in ("board/fab", "board/fab/cal_cob", "board/fab/smu_triax"):
            paths = [
                *REPO_ROOT.joinpath(fab_dir).glob("*-drc.rpt"),
                *REPO_ROOT.joinpath(fab_dir).glob("*.drl"),
                *REPO_ROOT.joinpath(fab_dir, "gerbers").glob("*"),
            ]
            self.assertTrue(paths, fab_dir)
            for path in paths:
                with self.subTest(path=path.relative_to(REPO_ROOT)):
                    self.assertIsNone(
                        wall_clock.search(path.read_text(encoding="utf-8"))
                    )

    def test_normalize_file_rewrites_only_a_changed_file_and_skips_a_missing_one(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            raw = Path(temp_dir) / "board-drc.rpt"
            raw.write_text(_raw(RAW_DRC, "board"), encoding="utf-8")
            normalize_file(raw, "2026-12-07")
            self.assertEqual(
                raw.read_text(encoding="utf-8"),
                _normalized(RAW_DRC, "board", "2026-12-07"),
            )

            settled = Path(temp_dir) / "board-PTH.drl"
            settled.write_text(
                _normalized(RAW_DRILL, "board", "2026-12-07"), encoding="utf-8"
            )
            os.utime(settled, (0, 0))
            normalize_file(settled, "2026-12-07")
            self.assertEqual(settled.stat().st_mtime, 0)

            missing = Path(temp_dir) / "board-NPTH.drl"
            normalize_file(missing, "2026-12-07")
            self.assertFalse(missing.exists())


class ExportThroughGeneratorsTest(unittest.TestCase):
    """Drive ``export_fabrication_outputs`` of each generator with a fake ``kicad-cli``."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()

    def _board(self, board_dir: Path, stem: str) -> Path:
        (board_dir / "build").mkdir(parents=True, exist_ok=True)
        (board_dir / f"{stem}.kicad_pcb").write_text("(kicad_pcb)\n", encoding="utf-8")
        (board_dir / "build" / "board.net").write_text(
            '(export (version "E")\n  (source "/home/someone/repo/board/board.kicad_sch")\n'
            '  (sheet (source "/home/someone/repo/board/board.kicad_sch"))\n)\n',
            encoding="utf-8",
        )
        return board_dir

    def _export(
        self,
        module,
        stem: str,
        board_dir: Path,
        fab_dir: Path,
        *,
        quiet=False,
        fail_at=None,
    ):
        """Run one generator's export; return the fake, the stdout, the error and the JLCPCB calls."""
        events: list[str] = []
        fake = _FakeKiCad(stem, events, fab_dir, fail_at)
        jlcpcb_calls: list[list[str]] = []

        def jlcpcb(*args):
            events.append("jlcpcb")
            jlcpcb_calls.append([str(a) for a in args])
            fab_dir.mkdir(parents=True, exist_ok=True)
            (fab_dir / f"{stem}-jlcpcb-bom.csv").write_text(
                "Designator,LCSC\n", encoding="utf-8"
            )

        def stls():
            events.append("stls")
            return {"enc-b.stl": b"STL-B", "enc-a.stl": b"STL-A"}

        stdout = io.StringIO()
        error = None
        with (
            patch("shutil.which", return_value=FAKE_CLI),
            patch("subprocess.run", side_effect=fake),
            patch.object(
                module, "export_jlcpcb_assembly_files", side_effect=jlcpcb, create=True
            ),
            patch.object(module, "build_enclosure_stls", side_effect=stls, create=True),
            contextlib.redirect_stdout(stdout),
        ):
            try:
                module.export_fabrication_outputs(board_dir, fab_dir, quiet=quiet)
            except Exception as exc:  # noqa: BLE001
                error = exc
        return fake, stdout.getvalue(), error, jlcpcb_calls

    def test_six_pcb_commands_in_order_with_the_board_stage_between_placement_and_pdf(
        self,
    ):
        for name, module, _, stem, _, pdf_layers in GENERATORS:
            with self.subTest(generator=name):
                board_dir = self._board(self.project / name / "board", stem)
                fab_dir = self.project / name / "fab"
                pcb = str(board_dir / f"{stem}.kicad_pcb")
                fake, _, error, jlcpcb_calls = self._export(
                    module, stem, board_dir, fab_dir
                )

                self.assertIsNone(error)
                expected = [
                    [
                        FAKE_CLI,
                        "pcb",
                        "drc",
                        "--format",
                        "report",
                        "--severity-all",
                        "--exit-code-violations",
                        "-o",
                        str(fab_dir / f"{stem}-drc.rpt"),
                        pcb,
                    ],
                    [
                        FAKE_CLI,
                        "pcb",
                        "export",
                        "gerbers",
                        "--layers",
                        GERBER_LAYERS,
                        "--subtract-soldermask",
                        "-o",
                        str(fab_dir / "gerbers") + "/",
                        pcb,
                    ],
                    [
                        FAKE_CLI,
                        "pcb",
                        "export",
                        "drill",
                        "--format",
                        "excellon",
                        "--excellon-units",
                        "mm",
                        "--excellon-separate-th",
                        "--generate-map",
                        "--map-format",
                        "pdf",
                        "-o",
                        str(fab_dir) + "/",
                        pcb,
                    ],
                    [
                        FAKE_CLI,
                        "pcb",
                        "export",
                        "pos",
                        "--format",
                        "csv",
                        "--units",
                        "mm",
                        "--side",
                        "both",
                        "--exclude-dnp",
                        "-o",
                        str(fab_dir / f"{stem}-pos.csv"),
                        pcb,
                    ],
                ]
                if name == "board_pcb":
                    expected.append(
                        [
                            FAKE_CLI,
                            "sch",
                            "export",
                            "bom",
                            "--exclude-dnp",
                            "--fields",
                            "Reference,Value,Footprint,${QUANTITY},${DNP},LCSC,Datasheet,Description",
                            "--labels",
                            "Refs,Value,Footprint,Qty,DNP,LCSC,Datasheet,Description",
                            "--group-by",
                            "Value,Footprint",
                            "-o",
                            str(fab_dir / "board-bom.csv"),
                            str(board_dir / "board.kicad_sch"),
                        ]
                    )
                expected += [
                    [
                        FAKE_CLI,
                        "pcb",
                        "export",
                        "pdf",
                        "--layers",
                        pdf_layers,
                        "--mode-multipage",
                        "--include-border-title",
                        "-o",
                        str(fab_dir / f"{stem}-pcb.pdf"),
                        pcb,
                    ],
                    [
                        FAKE_CLI,
                        "pcb",
                        "export",
                        "ipcd356",
                        "-o",
                        str(fab_dir / f"{stem}.d356"),
                        pcb,
                    ],
                ]
                self.assertEqual(fake.commands, expected)
                for kwargs in fake.kwargs:
                    self.assertEqual(kwargs, {"cwd": board_dir, **RUN_KWARGS})

                self.assertEqual(fake.events, EXPECTED_EVENTS[name])
                self.assertIn(f"{stem}-bom.csv", fake.fab_listing_at_pdf)
                self.assertNotIn(f"{stem}-pcb.pdf", fake.fab_listing_at_pdf)

                if name == "board_pcb":
                    self.assertEqual(
                        jlcpcb_calls,
                        [
                            [
                                str(board_dir / "build/board.net"),
                                str(board_dir / "lib"),
                                str(fab_dir),
                            ]
                        ],
                    )
                    self.assertIn("board-jlcpcb-bom.csv", fake.fab_listing_at_pdf)
                elif name == "cal_cob_pcb":
                    self.assertEqual(
                        jlcpcb_calls,
                        [[str(board_dir / "cal_cob.kicad_pcb"), str(fab_dir)]],
                    )
                    self.assertIn("cal_cob-jlcpcb-bom.csv", fake.fab_listing_at_pdf)
                else:
                    self.assertEqual(jlcpcb_calls, [])
                    self.assertEqual(
                        {p.name: p.read_bytes() for p in fab_dir.glob("*.stl")},
                        {"enc-a.stl": b"STL-A", "enc-b.stl": b"STL-B"},
                    )
                if name != "board_pcb":
                    with (fab_dir / f"{stem}-bom.csv").open(
                        encoding="utf-8", newline=""
                    ) as f:
                        bom_text = f.read()
                        f.seek(0)
                        bom_rows = list(csv.DictReader(f))
                    self.assertTrue(bom_text.startswith(BOM_HEADER), bom_text[:80])
                    self.assertEqual(len(bom_rows), len(module.build_bom_rows()))

    def test_failure_at_each_stage_raises_the_generators_error_and_stops_the_sequence(
        self,
    ):
        for name, module, error_type, stem, _, _ in GENERATORS:
            stage_count = 7 if name == "board_pcb" else 6
            for fail_at in range(1, stage_count + 1):
                with self.subTest(generator=name, fail_at=fail_at):
                    board_dir = self._board(
                        self.project / f"{name}-fail{fail_at}" / "board", stem
                    )
                    fab_dir = self.project / f"{name}-fail{fail_at}" / "fab"
                    fake, _, error, jlcpcb_calls = self._export(
                        module, stem, board_dir, fab_dir, fail_at=fail_at
                    )

                    self.assertIsInstance(error, error_type)
                    self.assertEqual(
                        str(error),
                        f"command failed (exit 5): {' '.join(fake.commands[-1])}\nstdout:\nout {fail_at}\nstderr:\nerr {fail_at}",
                    )
                    self.assertEqual(len(fake.commands), fail_at)
                    pdf_stage = 6 if name == "board_pcb" else 5
                    self.assertEqual(
                        fake.fab_listing_at_pdf is not None, fail_at > pdf_stage
                    )
                    if fail_at > 1:
                        self.assertEqual(
                            (fab_dir / f"{stem}-drc.rpt").read_text(encoding="utf-8"),
                            _raw(RAW_DRC, stem),
                            "a failed export must not normalize the outputs of earlier stages",
                        )
                    board_stage_reached = fail_at > (5 if name == "board_pcb" else 4)
                    self.assertEqual(
                        len(jlcpcb_calls) == 1,
                        board_stage_reached and name != "smu_triax_pcb",
                    )
                    self.assertEqual(
                        (fab_dir / f"{stem}-bom.csv").exists(), board_stage_reached
                    )
                    if name == "board_pcb":
                        net = (board_dir / "build/board.net").read_text(
                            encoding="utf-8"
                        )
                        self.assertIn(
                            '(source "/home/someone/repo/board/board.kicad_sch")', net
                        )

    def test_quiet_suppresses_the_command_output(self):
        for name, module, _, stem, _, _ in GENERATORS:
            with self.subTest(generator=name):
                board_dir = self._board(self.project / name / "board", stem)
                fake, verbose, error, _ = self._export(
                    module, stem, board_dir, self.project / name / "verbose"
                )
                self.assertIsNone(error)
                self.assertEqual(
                    verbose, "".join(f"stdout from {kind}\n" for kind in fake.kinds)
                )
                _, quiet, error, _ = self._export(
                    module, stem, board_dir, self.project / name / "quiet", quiet=True
                )
                self.assertIsNone(error)
                self.assertEqual(quiet, "")

    def test_text_outputs_are_normalized_to_the_boards_fixed_date(self):
        for name, module, _, stem, date, _ in GENERATORS:
            with self.subTest(generator=name):
                board_dir = self._board(self.project / name / "board", stem)
                fab_dir = self.project / name / "fab"
                self._export(module, stem, board_dir, fab_dir)

                self.assertEqual(
                    (fab_dir / f"{stem}-drc.rpt").read_text(encoding="utf-8"),
                    _normalized(RAW_DRC, stem, date),
                )
                self.assertEqual(
                    (fab_dir / f"{stem}-PTH.drl").read_text(encoding="utf-8"),
                    _normalized(RAW_DRILL, stem, date),
                )
                self.assertEqual(
                    (fab_dir / f"{stem}-NPTH.drl").read_text(encoding="utf-8"),
                    _normalized(RAW_DRILL, stem, date),
                )
                for gerber in ("F_Cu.gtl", "B_Cu.gbl"):
                    self.assertEqual(
                        (fab_dir / "gerbers" / f"{stem}-{gerber}").read_text(
                            encoding="utf-8"
                        ),
                        _normalized(RAW_GERBER, stem, date),
                    )
                self.assertEqual(
                    (fab_dir / "gerbers" / f"{stem}-job.gbrjob").read_text(
                        encoding="utf-8"
                    ),
                    _normalized(RAW_GBRJOB, stem, date),
                )
                self.assertEqual(
                    sorted(p.name for p in (fab_dir / "gerbers").iterdir()),
                    [f"{stem}-B_Cu.gbl", f"{stem}-F_Cu.gtl", f"{stem}-job.gbrjob"],
                )
                self.assertEqual(
                    (fab_dir / f"{stem}-pos.csv").read_text(encoding="utf-8"),
                    "Ref,Val,Package,PosX,PosY,Rot,Side\nJ1,X,Y,1,2,0,top\n",
                )
                self.assertEqual(
                    (fab_dir / f"{stem}-pcb.pdf").read_bytes(),
                    b"%PDF-1.7 pcb layers\n%%EOF\n",
                )
                self.assertEqual(
                    (fab_dir / f"{stem}.d356").read_text(encoding="utf-8"),
                    "C011  X+000000Y+000000D00\nM00\n",
                )
                self.assertEqual(
                    (board_dir / f"{stem}.kicad_pcb").read_text(encoding="utf-8"),
                    "(kicad_pcb)\n",
                )

    def test_only_the_smu_adapter_resolves_relative_paths_before_kicad_runs(self):
        for name, module, _, stem, _, _ in GENERATORS:
            with self.subTest(generator=name):
                self._board(self.project / "board", stem)
                cwd = Path.cwd()
                try:
                    os.chdir(self.project)
                    fake, _, error, _ = self._export(
                        module, stem, Path("board"), Path("fab")
                    )
                finally:
                    os.chdir(cwd)
                self.assertIsNone(error)
                resolved = name == "smu_triax_pcb"
                inputs = set()
                for cmd, kwargs in zip(fake.commands, fake.kwargs, strict=True):
                    self.assertEqual(
                        kwargs["cwd"],
                        self.project / "board" if resolved else Path("board"),
                    )
                    out = Path(cmd[cmd.index("-o") + 1])
                    self.assertEqual(out.is_absolute(), resolved)
                    inputs.add(Path(cmd[-1]))
                    if resolved:
                        self.assertTrue(out.is_relative_to(self.project / "fab"), out)
                    else:
                        self.assertTrue(str(out).startswith("fab"), out)
                board = self.project / "board" if resolved else Path("board")
                expected_inputs = {board / f"{stem}.kicad_pcb"}
                if name == "board_pcb":
                    expected_inputs.add(board / "board.kicad_sch")
                self.assertEqual(inputs, expected_inputs)

    def test_motherboard_rewrites_only_the_netlist_source_after_the_sequence(self):
        board_dir = self._board(self.project / "board_pcb" / "board", "board")
        _, _, error, _ = self._export(
            bp, "board", board_dir, self.project / "board_pcb" / "fab"
        )
        self.assertIsNone(error)
        self.assertEqual(
            (board_dir / "build/board.net").read_text(encoding="utf-8"),
            '(export (version "E")\n  (source "board/board.kicad_sch")\n'
            '  (sheet (source "/home/someone/repo/board/board.kicad_sch"))\n)\n',
        )


class SharedSequenceTest(unittest.TestCase):
    """The module's own contract, independent of any generator."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.board_dir = self.root / "board"
        self.board_dir.mkdir()
        self.fab_dir = self.root / "fab"
        self.events: list[str] = []
        self.fake = _FakeKiCad("board", self.events, self.fab_dir)

    def _export(self, **overrides):
        kwargs = {
            "stem": "board",
            "pdf_layers": FULL_PDF_LAYERS,
            "date": "2026-12-07",
            "assembly_step": lambda cli: None,
            **overrides,
        }
        with (
            patch("shutil.which", return_value=FAKE_CLI),
            patch("subprocess.run", side_effect=self.fake),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            export_pcb_fabrication(
                KicadCliRunner(self.board_dir, error_type=ValueError),
                self.fab_dir,
                **kwargs,
            )

    def test_every_output_is_named_after_the_stem_and_the_text_is_normalized(self):
        self._export()
        self.assertEqual(
            self.fake.kinds, ["drc", "gerbers", "drill", "pos", "pdf", "ipcd356"]
        )
        self.assertEqual(
            [cmd[cmd.index("-o") + 1] for cmd in self.fake.commands],
            [
                str(self.fab_dir / "board-drc.rpt"),
                str(self.fab_dir / "gerbers") + "/",
                str(self.fab_dir) + "/",
                str(self.fab_dir / "board-pos.csv"),
                str(self.fab_dir / "board-pcb.pdf"),
                str(self.fab_dir / "board.d356"),
            ],
        )
        self.assertEqual(
            self.fake.commands[1][self.fake.commands[1].index("--layers") + 1],
            GERBER_LAYERS,
        )
        self.assertEqual(
            self.fake.commands[4][self.fake.commands[4].index("--layers") + 1],
            FULL_PDF_LAYERS,
        )
        self.assertEqual(
            (self.fab_dir / "board-drc.rpt").read_text(encoding="utf-8"),
            _normalized(RAW_DRC, "board", "2026-12-07"),
        )
        self.assertEqual(
            (self.fab_dir / "board-PTH.drl").read_text(encoding="utf-8"),
            _normalized(RAW_DRILL, "board", "2026-12-07"),
        )

    def test_assembly_step_receives_the_runner_and_its_failure_skips_the_rest(self):
        seen = []

        def boom(cli):
            seen.append((cli.board_dir, cli.path, cli.error_type))
            raise KeyError("bom")

        with self.assertRaises(KeyError):
            self._export(assembly_step=boom)
        self.assertEqual(seen, [(self.board_dir, FAKE_CLI, ValueError)])
        self.assertEqual(self.fake.kinds, ["drc", "gerbers", "drill", "pos"])
        self.assertFalse((self.fab_dir / "board-pcb.pdf").exists())


if __name__ == "__main__":
    unittest.main()
