# SPDX-License-Identifier: Apache-2.0
"""Run the KiCad PCB fabrication export the board scripts share, standard library only.

``board_pcb.py``, ``cal_cob_pcb.py`` and ``smu_triax_pcb.py`` all export through this
one module, so the DRC exit policy, the Gerber layer set, the drill units and the
timestamp normalization are each defined once instead of once per generator.

``KicadCliRunner`` runs ``kicad-cli`` from the board directory and raises the
generator's own error type when the tool is missing or a command fails, so each
``main()`` reports the error it always did. ``export_pcb_fabrication`` runs the six
PCB commands in a fixed order: the DRC report (``--severity-all
--exit-code-violations``, so any violation fails the export), Gerbers with the Gerber
job file, Excellon drill files with PDF drill maps, the CSV pick-and-place file, the
multi-page layer PDF and the IPC-D-356A netlist. The caller's ``assembly_step`` runs
between the placement and PDF commands with the same runner, where each generator
writes its own BOM and assembly files. ``normalize_timestamps`` then rewrites the
wall-clock timestamps in the text outputs to a fixed date, so re-running ``--fab`` is
git-clean.

Board-specific work stays in the generators: the schematic BOM, the JLCPCB assembly
exports, the enclosure STLs, path resolution and netlist cleanup.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

GERBER_LAYERS = (
    "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
)


class KicadCliRunner:
    """Run one board's ``kicad-cli`` commands from ``board_dir``.

    Raises ``error_type`` when ``kicad-cli`` is not on PATH or a command exits
    non-zero; a successful command's stdout is printed unless ``quiet``.
    """

    def __init__(
        self, board_dir: Path, *, quiet: bool = False, error_type: type[Exception]
    ) -> None:
        self.board_dir = board_dir
        self.quiet = quiet
        self.error_type = error_type
        self.path = shutil.which("kicad-cli")
        if not self.path:
            raise error_type("kicad-cli not found on PATH; cannot run --fab")

    def run(self, *args: str) -> None:
        cmd = [self.path, *args]
        res = subprocess.run(
            cmd, cwd=self.board_dir, capture_output=True, text=True, check=False
        )
        if res.returncode != 0:
            raise self.error_type(
                f"command failed (exit {res.returncode}): {' '.join(cmd)}\n"
                f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
            )
        if not self.quiet and res.stdout.strip():
            print(res.stdout.strip())


def normalize_timestamps(text: str, date: str) -> str:
    """Rewrite every wall-clock timestamp in one text fabrication output to ``date``.

    ``date`` is the board's fixed day as ``YYYY-MM-DD``. The KiCad version strings are
    pinned as well, so an upgrade changes the committed bytes only through a deliberate
    edit here.
    """
    text = re.sub(
        r"\*\* Created on [0-9T:\-+.]+\s*\*\*", f"** Created on {date}T00:00:00Z **", text
    )
    text = re.sub(
        r'"CreationDate":\s*"[^"]+"', f'"CreationDate": "{date}T00:00:00+00:00"', text
    )
    text = re.sub(
        r"%TF\.CreationDate,[^*]+\*%", f"%TF.CreationDate,{date}T00:00:00+00:00*%", text
    )
    text = re.sub(r"G04 Created by KiCad[^*]*\*", "G04 Created by KiCad 10.0 * ", text)
    text = re.sub(
        r"; DRILL file [^\n]+", f"; DRILL file KiCad 10.0 date {date}T00:00:00Z", text
    )
    text = re.sub(
        r"; #@! TF\.CreationDate,[^\n]+",
        f"; #@! TF.CreationDate,{date}T00:00:00+00:00",
        text,
    )
    return text


def normalize_file(path: Path, date: str) -> None:
    """Normalize ``path`` in place when it exists and carries a wall-clock timestamp."""
    if not path.is_file():
        return
    txt = path.read_text(encoding="utf-8")
    txt_norm = normalize_timestamps(txt, date)
    if txt_norm != txt:
        path.write_text(txt_norm, encoding="utf-8", newline="\n")


def export_pcb_fabrication(
    cli: KicadCliRunner,
    fab_dir: Path,
    *,
    stem: str,
    pdf_layers: str,
    date: str,
    assembly_step: Callable[[KicadCliRunner], None],
) -> None:
    """Export the fabrication outputs of ``<stem>.kicad_pcb`` under ``fab_dir``.

    ``assembly_step`` runs between the placement and PDF commands with ``cli``, so a
    generator's BOM and assembly files are written in the order they always were.
    """
    board_dir = cli.board_dir
    pcb_path = board_dir / f"{stem}.kicad_pcb"
    gerber_dir = fab_dir / "gerbers"
    fab_dir.mkdir(parents=True, exist_ok=True)
    gerber_dir.mkdir(parents=True, exist_ok=True)

    # 1. DRC report (--severity-all --exit-code-violations ensures 0 errors and 0 warnings!)
    drc_rpt = fab_dir / f"{stem}-drc.rpt"
    cli.run(
        "pcb",
        "drc",
        "--format",
        "report",
        "--severity-all",
        "--exit-code-violations",
        "-o",
        str(drc_rpt),
        str(pcb_path),
    )

    # 2. Gerbers + Gerber job file
    cli.run(
        "pcb",
        "export",
        "gerbers",
        "--layers",
        GERBER_LAYERS,
        "--subtract-soldermask",
        "-o",
        str(gerber_dir) + "/",
        str(pcb_path),
    )

    # 3. Excellon drill + drill map PDF
    cli.run(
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
        str(pcb_path),
    )

    # 4. Pick-and-place component placement (CPL / POS)
    cli.run(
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
        str(pcb_path),
    )

    # 5. Board-specific BOM and assembly files
    assembly_step(cli)

    # 6. Multi-page PCB layers PDF
    cli.run(
        "pcb",
        "export",
        "pdf",
        "--layers",
        pdf_layers,
        "--mode-multipage",
        "--include-border-title",
        "-o",
        str(fab_dir / f"{stem}-pcb.pdf"),
        str(pcb_path),
    )

    # 7. Re-exported PCB netlist (IPC-D-356A) for schematic-to-PCB connectivity parity verification
    cli.run(
        "pcb",
        "export",
        "ipcd356",
        "-o",
        str(fab_dir / f"{stem}.d356"),
        str(pcb_path),
    )

    # Normalize wall-clock timestamps in text fabrication outputs so re-running --fab is git-clean!
    for rpt in [drc_rpt, gerber_dir / f"{stem}-job.gbrjob"] + sorted(gerber_dir.glob("*.g*")) + sorted(
        fab_dir.glob("*.drl")
    ):
        normalize_file(rpt, date)
