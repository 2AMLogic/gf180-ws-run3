# SPDX-License-Identifier: Apache-2.0
"""Pin the shared LEF antenna-attribute extractor (`ip/lef_antenna.py`) to the committed macro views.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

The GDS-based checks need the KLayout Python bindings and are skipped without them.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
IP_DIR = REPO_ROOT / "ip"
PIN_BLOCK_RE = r"(  PIN (\S+)\n.*?  END \2\n)"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from staged_layouts import staged_layout  # noqa: E402

try:
    import klayout.db as db  # type: ignore[import-not-found]

    HAS_KLAYOUT_DB = True
except ImportError:
    db = None
    HAS_KLAYOUT_DB = False

STAGED_MACROS = (
    ("cryo_char_block", "stage_cryo_char_block.py", "SOUTH_DIGITAL_PINS"),
    ("rf_char_block", "stage_rf_char_block.py", "ACTIVE_SIGNAL_PINS"),
)


def load_script(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def antenna_lines_by_pin(lef_text: str) -> dict[str, list[str]]:
    """Collect the ANTENNA lines of every pin that carries any, in file order."""
    out: dict[str, list[str]] = {}
    for m in re.finditer(r"  PIN (\S+)\n(.*?)  END \1\n", lef_text, flags=re.DOTALL):
        lines = [line for line in m.group(2).splitlines() if "ANTENNA" in line]
        if lines:
            out[m.group(1)] = lines
    return out


class LefAntennaExtractorTest(unittest.TestCase):
    @unittest.skipUnless(HAS_KLAYOUT_DB, "klayout.db Python bindings not installed in active interpreter")
    def test_both_staging_scripts_call_the_one_shared_extractor(self) -> None:
        lef_antenna = load_script("lef_antenna", IP_DIR / "lef_antenna.py")
        for macro, script, _pins_attr in STAGED_MACROS:
            with self.subTest(macro=macro):
                stage = load_script(f"lef_antenna_test_{macro}", IP_DIR / macro / "script" / script)
                self.assertIs(stage.extract_pin_antenna_lines, lef_antenna.extract_pin_antenna_lines)

    @unittest.skipUnless(HAS_KLAYOUT_DB, "klayout.db Python bindings not installed in active interpreter")
    def test_committed_lef_antenna_lines_equal_extractor_output_from_committed_gds(self) -> None:
        lef_antenna = load_script("lef_antenna", IP_DIR / "lef_antenna.py")
        for macro, script, pins_attr in STAGED_MACROS:
            with self.subTest(macro=macro):
                stage = load_script(f"lef_antenna_test_{macro}", IP_DIR / macro / "script" / script)
                active_pins = getattr(stage, pins_attr)
                lef_text = (IP_DIR / macro / "lef" / f"{macro}.lef").read_text(encoding="utf-8")
                unpatched_text = "\n".join(line for line in lef_text.splitlines() if "ANTENNA" not in line)
                pin_blocks = re.findall(PIN_BLOCK_RE, unpatched_text, flags=re.DOTALL)
                ly = db.Layout()
                ly.read(str(staged_layout(f"ip/{macro}/gds/{macro}.gds")))
                derived = lef_antenna.extract_pin_antenna_lines(ly, ly.cell(macro), pin_blocks, active_pins)
                self.assertEqual(set(derived), active_pins)
                self.assertEqual(derived, antenna_lines_by_pin(lef_text))
