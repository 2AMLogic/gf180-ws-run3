# SPDX-License-Identifier: Apache-2.0
"""The skip-list gate of `tests/run_strict.py` (needs no external tools)."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_strict  # noqa: E402


class SkipListGateTest(unittest.TestCase):
    def test_unlisted_and_stale_skips_are_errors(self) -> None:
        listed = {"a": "reason", "b": "reason"}
        self.assertEqual(run_strict.compare_skips(["a", "b"], listed), [])
        self.assertEqual(run_strict.compare_skips(["a", "b", "c"], listed), ["unlisted skip: c"])
        self.assertEqual(
            run_strict.compare_skips(["a"], listed), ["listed but not skipped (remove it): b"]
        )

    def test_committed_list_parses_and_every_entry_has_a_reason(self) -> None:
        self.assertTrue(run_strict.read_skip_list(run_strict.SKIP_LIST))
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "skips.txt"
            bad.write_text("some.test.id\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                run_strict.read_skip_list(bad)


if __name__ == "__main__":
    unittest.main()
