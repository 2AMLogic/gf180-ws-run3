#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the `tests/` suite so that a silently skipped test cannot pass.

With `REQUIRE_SIM_TOOLS=1` (set by CI only):

1. every tool the suite needs must be present, or the run fails and names it;
2. the tests that skip must be exactly those listed in `tests/ci_skips.txt`.

Without it, this is a plain unittest discovery that also prints its skips.
`--check-tools` runs only the tool check.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SKIP_LIST = TESTS_DIR / "ci_skips.txt"
SWITCH = "REQUIRE_SIM_TOOLS"

sys.path[:0] = [str(REPO_ROOT / "scripts"), str(REPO_ROOT / "formal")]


def missing_tools() -> list[str]:
    """Name every unavailable tool, resolving each the way the tests do."""
    import run_post_pnr_gls as gls
    import stitch_whole_die_spice as swds
    import verify_spine
    import verify_whole_die as vwd

    missing = []
    # The tests use `shutil.which` for Icarus and the CLI for KLayout.
    for binary, label in (("iverilog", "Icarus Verilog"), ("vvp", "Icarus Verilog")):
        if shutil.which(binary) is None:
            missing.append(f"{label} ({binary})")
    for name, path in verify_spine.find_tools().items():
        if path is None:
            missing.append({"lean": "Lean 4 (lean)", "yosys": "Yosys (yosys)", "z3": "Z3 (z3)"}[name])
    try:
        import klayout.db  # noqa: F401
    except ImportError:
        missing.append("KLayout Python bindings (klayout.db in this interpreter)")
    klt_python = vwd.find_klt_python()
    if klt_python is None or subprocess.run(
        [str(klt_python), "-c", "import klayout.db"], capture_output=True
    ).returncode:
        missing.append("KLayout Python bindings (klayout.db via KLT_PYTHON)")
    if shutil.which("klayout") is None:
        missing.append("KLayout CLI (klayout)")
    try:
        swds.resolve_pdk_variant_dir(None, "gf180mcuD")
    except swds.StitchError:
        missing.append("gf180mcuD PDK (PDK_ROOT)")
    try:
        gls.find_tool("ngspice")
    except FileNotFoundError:
        missing.append("ngspice")
    return missing


def read_skip_list(path: Path) -> dict[str, str]:
    """Parse `<test id> # <reason>` lines; a reason is mandatory."""
    entries: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        test_id, _, reason = line.partition("#")
        if not reason.strip():
            raise ValueError(f"{path.name}: no reason given for {test_id.strip()}")
        entries[test_id.strip()] = reason.strip()
    return entries


def compare_skips(skipped: list[str], listed: dict[str, str]) -> list[str]:
    """Return one message per difference between the run and the committed list."""
    errors = [f"unlisted skip: {t}" for t in sorted(set(skipped) - set(listed))]
    errors += [f"listed but not skipped (remove it): {t}" for t in sorted(set(listed) - set(skipped))]
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check-tools", action="store_true")
    args = parser.parse_args()
    strict = os.environ.get(SWITCH) == "1"

    if strict or args.check_tools:
        missing = missing_tools()
        if missing:
            for name in missing:
                print(f"MISSING TOOL: {name}", file=sys.stderr)
            return 1
        print("All required tools found.")
    if args.check_tools:
        return 0

    suite = unittest.defaultTestLoader.discover(str(TESTS_DIR), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)

    print(f"\nSkipped ({len(result.skipped)}):")
    for test, reason in result.skipped:
        print(f"  {test.id()}: {reason}")
    status = 0 if result.wasSuccessful() else 1
    if strict:
        errors = compare_skips([t.id() for t, _ in result.skipped], read_skip_list(SKIP_LIST))
        for error in errors:
            print(f"SKIP LIST: {error}", file=sys.stderr)
        if errors:
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
