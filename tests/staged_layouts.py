# SPDX-License-Identifier: Apache-2.0
"""Where a test reads a staged layout from.

A layout that stays in Git is read from the tree, as it always was. A layout held in
the artifact store (`ip/stored_layout.py`) is read only after the broker reports its
manifest entry `ok` and `klt artifact get` has fetched it, so a test that opens one
runs where the store is reachable. Anywhere else that test skips and says why:
`tests/run_strict.py` fails on a skip `tests/ci_skips.txt` does not list, so hosted CI
cannot lose a byte-reading check unless the change that moves the layout names it.
A store that is configured and then refuses is an error, never a skip.
"""

from __future__ import annotations

import functools
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "ip"))
import stored_layout  # noqa: E402


def stored() -> dict[str, stored_layout.Stored]:
    """Every staged output the committed tree holds by manifest entry, by tree path."""
    return stored_layout.selected(REPO_ROOT)


def is_stored(path: Path) -> bool:
    return Path(path).resolve().relative_to(REPO_ROOT.resolve()).as_posix() in stored()


@functools.lru_cache(maxsize=None)
def _in_custody(rel: str, sha256: str) -> Path:
    return stored_layout.for_check(REPO_ROOT, REPO_ROOT / rel)


def staged_layout(rel: str) -> Path:
    """The file to open for the staged layout at the repository-relative `rel`."""
    held = stored().get(rel)
    if held is None:
        return REPO_ROOT / rel
    if not stored_layout.store_configured():
        raise unittest.SkipTest(f"{rel} is held in the artifact store; this check reads it where the store is reachable")
    return _in_custody(rel, held.sha256)
