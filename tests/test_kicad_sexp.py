# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/kicad_sexp.py, the s-expression reader the board scripts share.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used.
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import kicad_sexp  # noqa: E402

MALFORMED = {
    "(a (b)": "unbalanced parentheses",
    "(a (b)) )": "unbalanced parentheses",
    '(a "x)': "not a valid s-expression file",
    '(a) b"': "not a valid s-expression file",
}


class ParseTest(unittest.TestCase):
    def test_nests_and_unescapes_strings(self):
        tree = kicad_sexp.parse_sexp(
            r'(kicad_sch (version "10.0") (note "say \"hi\" \\ tab\ttab"))' + "\n",
            "x",
        )
        self.assertEqual(
            tree,
            [
                [
                    "kicad_sch",
                    ["version", "10.0"],
                    ["note", 'say "hi" \\ tab\\ttab'],
                ]
            ],
        )

    def test_whitespace_only_text_is_an_empty_root(self):
        self.assertEqual(kicad_sexp.parse_sexp("", "x"), [])
        self.assertEqual(kicad_sexp.parse_sexp("\n\t \n", "x"), [])

    def test_malformed_text_is_refused_and_the_error_names_the_file(self):
        for text, reason in MALFORMED.items():
            with self.subTest(text=text):
                with self.assertRaisesRegex(
                    kicad_sexp.SexpError, f"^motherboards.kicad_sch: {reason}$"
                ):
                    kicad_sexp.parse_sexp(text, "motherboards.kicad_sch")

    def test_sexp_error_is_a_value_error(self):
        self.assertTrue(issubclass(kicad_sexp.SexpError, ValueError))


class QueryTest(unittest.TestCase):
    def test_find_all_returns_every_node_with_that_head_at_any_depth(self):
        tree = ["a", ["b", "1"], ["b"], ["c", ["b", "2"]]]
        self.assertEqual(
            kicad_sexp.find_all(tree, "b"), [["b", "1"], ["b"], ["b", "2"]]
        )
        self.assertEqual(kicad_sexp.find_all(tree, "zzz"), [])
        self.assertEqual(kicad_sexp.find_all("b", "b"), [])

    def test_value_returns_the_first_match_s_first_argument(self):
        tree = ["a", ["b", "1"], ["b", "2"], ["c"]]
        self.assertEqual(kicad_sexp.value(tree, "b"), "1")
        self.assertIsNone(kicad_sexp.value(tree, "c"))
        self.assertIsNone(kicad_sexp.value(tree, "zzz"))

    def test_values_returns_every_argument_of_the_first_match(self):
        tree = ["pin", ["at", "1", "2", "90"], ["at", "3"]]
        self.assertEqual(kicad_sexp.values(tree, "at"), ["1", "2", "90"])
        self.assertEqual(kicad_sexp.values(tree, "zzz"), [])

    def test_block_returns_the_balanced_text_and_refuses_a_stray_close(self):
        text = "(a (b x) tail) (c)"
        self.assertEqual(kicad_sexp.block(text, 0), "(a (b x) tail)")
        self.assertEqual(kicad_sexp.block(text, text.index("(c)")), "(c)")
        with self.assertRaises(kicad_sexp.SexpError):
            kicad_sexp.block(") )", 0)


if __name__ == "__main__":
    unittest.main()
