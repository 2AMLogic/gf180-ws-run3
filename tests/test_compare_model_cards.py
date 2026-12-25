# SPDX-License-Identifier: Apache-2.0
"""Offline tests of scripts/compare_model_cards.py on small synthetic cards."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import compare_model_cards as cmc  # noqa: E402

RECORD = REPO_ROOT / "docs" / "verification" / "model_card_comparison.json"


def _model(name, **params):
    lines = [f".model {name} nmos", "+ capmod=2 igcmod=0"]
    lines += [f"+ {k}={v}" for k, v in params.items()]
    return "\n".join(lines) + "\n"


def _wrapper(name, model, vth, par_l, par_w):
    return (f".subckt {name} d g s b w=1e-5 l=7e-7\n"
            f".param par_vth={vth}\n.param par_l={par_l}\n.param par_w={par_w}\n"
            ".param var_vth='0.7071*par_vth*1e-06/p_sqrtarea'\n"
            f"m0 d g s b {model} w=w l=l\n.ends {name}\n")


def fixture_card():
    """A minimal card with every compared block and every quoted value."""
    parts = []
    for corner in cmc.CORNER_BLOCKS:
        parts.append(f".lib {corner}\n.param nfet_06v0_vth0_{corner}=0\n"
                     ".lib 'sm141064.spice' nfet_06v0_t\n"
                     f".endl {corner}\n")
    bodies = {
        "nfet_06v0_t": _model("nfet_06v0.0", lmin="7e-007", lmax="5.0001e-005",
                              wmin="3e-007", wmax="0.000100001")
        + _model("nfet_06v0.1", lmin="6e-007", lmax="7e-007"),
        "pfet_06v0_t": _model("pfet_06v0.0", lmin="0.5e-6", u0="0.01"),
        "nfet_06v0_nvt_t": _model("nfet_06v0_nvt.0", lmin="1.8e-6"),
        "fets_mm": "".join(
            _wrapper(f"nfet_{v}", "nfet_06v0", "0.01155", "4e-7", "-5e-7")
            + _wrapper(f"pfet_{v}", "pfet_06v0", "0.01051", "3e-7", "-4e-7")
            for v in ("05v0", "06v0")),
    }
    for name in cmc.SECTION_BLOCKS:
        body = bodies.get(name, f".param marker_{name}=1\n")
        parts.append(f".lib {name}\n{body}.endl {name}\n")
    parts.append(".lib res\n.param rsh=1\n.endl res\n")
    return "".join(parts)


class CompareModelCardsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pins = {}
        self.card = fixture_card()

    def write(self, label, revision, ngspice, spice=None):
        """Write one revision's two files and pin them as they are."""
        directory = self.root / label
        directory.mkdir(exist_ok=True)
        self.pins[revision] = {}
        for filename, text in ((cmc.CORNER_FILE, ngspice),
                               (cmc.SECTION_FILE, ngspice if spice is None else spice)):
            (directory / filename).write_text(text, encoding="utf-8")
            self.pins[revision][filename] = cmc.sha256(text.encode())
        return directory

    def run_compare(self, die, die_spice=None):
        reference = self.write("ref", cmc.REFERENCE_COMMIT, self.card)
        die_dir = self.write("die", cmc.DIE_COMMIT, die, die_spice)
        return cmc.compare(reference, die_dir, self.pins)

    def changed(self, old, new, text=None):
        text = self.card if text is None else text
        self.assertIn(old, text)
        return text.replace(old, new, 1)

    def test_equal_cards_are_identical(self):
        record = self.run_compare(self.card)
        self.assertEqual(record["verdict"], "identical")
        self.assertEqual(record["differing_blocks"], [])
        self.assertEqual(record["unconfirmed_plan_values"], [])
        self.assertEqual(len(record["blocks"]), 19)
        for revision in record["revisions"].values():
            self.assertTrue(revision["spice_identical_to_ngspice"])

    def test_changed_model_parameter_reports_that_section(self):
        record = self.run_compare(self.changed("u0=0.01", "u0=0.02"))
        self.assertEqual(record["differing_blocks"], ["pfet_06v0_t"])
        self.assertEqual(record["verdict"], "differs")

    def test_changed_corner_param_reports_that_corner(self):
        record = self.run_compare(self.changed("vth0_ss=0", "vth0_ss=0.1"))
        self.assertEqual(record["differing_blocks"], ["ss"])

    def test_change_outside_compared_blocks_is_listed_separately(self):
        record = self.run_compare(self.changed("rsh=1", "rsh=2"))
        self.assertEqual(record["verdict"], "identical")
        self.assertEqual(record["other_differing_blocks"], ["res"])

    def test_sibling_difference_is_compared_and_reported(self):
        spice = self.changed("marker_nfet_03v3_s=1", "marker_nfet_03v3_s=2")
        record = self.run_compare(self.card, spice)
        self.assertFalse(
            record["revisions"][cmc.DIE_COMMIT]["spice_identical_to_ngspice"])
        self.assertEqual(record["differing_blocks"], ["nfet_03v3_s"])

    def test_changed_plan_value_is_listed(self):
        record = self.run_compare(self.changed("lmin=0.5e-6", "lmin=0.55e-6"))
        self.assertEqual(record["unconfirmed_plan_values"], ["pfet_06v0.0 lmin (m)"])

    def test_wrong_file_hash_is_refused(self):
        reference = self.write("ref", cmc.REFERENCE_COMMIT, self.card)
        die = self.write("die", cmc.DIE_COMMIT, self.card)
        for filename in cmc.CARD_FILES:
            with self.subTest(filename=filename):
                path = die / filename
                path.write_text(self.card + "* edited\n", encoding="utf-8")
                with self.assertRaisesRegex(cmc.CardError, "does not match the pinned"):
                    cmc.compare(reference, die, self.pins)
                path.write_text(self.card, encoding="utf-8")

    def test_real_pins_refuse_another_card_with_exit_2(self):
        directory = self.write("other", cmc.DIE_COMMIT, self.card)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = cmc.main(["--reference-dir", str(directory),
                             "--die-dir", str(directory)])
        self.assertEqual(code, 2)
        self.assertIn("REFUSED", err.getvalue())

    def test_missing_or_repeated_block_is_an_error(self):
        block = ".lib nfet_03v3_f\n.param marker_nfet_03v3_f=1\n.endl nfet_03v3_f\n"
        for label, die in (("missing", self.changed(block, "")),
                           ("repeated", self.changed(block, block * 2))):
            with self.subTest(label):
                with self.assertRaisesRegex(cmc.CardError, "nfet_03v3_f"):
                    self.run_compare(die)

    def test_missing_or_repeated_model_and_wrapper_are_errors(self):
        model = _model("pfet_06v0.0", lmin="0.5e-6", u0="0.01")
        wrapper = _wrapper("pfet_05v0", "pfet_06v0", "0.01051", "3e-7", "-4e-7")
        for label, die in (("no model", self.changed(model, "")),
                           ("two models", self.changed(model, model * 2)),
                           ("no wrapper", self.changed(wrapper, "")),
                           ("two wrappers", self.changed(wrapper, wrapper * 2))):
            with self.subTest(label):
                with self.assertRaises(cmc.CardError):
                    self.run_compare(die)

    def test_corner_loading_from_another_file_is_an_error(self):
        die = self.changed("'sm141064.spice' nfet_06v0_t", "'other.spice' nfet_06v0_t")
        with self.assertRaisesRegex(cmc.CardError, "other.spice"):
            self.run_compare(die)

    def test_cli_writes_record_and_exit_status_follows_verdict(self):
        reference = self.write("ref", cmc.REFERENCE_COMMIT, self.card)
        for die_text, expected in ((self.card, 0),
                                   (self.changed("u0=0.01", "u0=0.02"), 1)):
            die = self.write("die", cmc.DIE_COMMIT, die_text)
            out = self.root / "record.json"
            with contextlib.redirect_stdout(io.StringIO()):
                code = cmc.main(["--reference-dir", str(reference), "--die-dir", str(die),
                                 "--output", str(out)], self.pins)
            self.assertEqual(code, expected)
            self.assertTrue(json.loads(out.read_text(encoding="utf-8"))["blocks"])


class CommittedRecordTest(unittest.TestCase):
    def test_record_covers_the_pinned_cards_and_every_block(self):
        record = json.loads(RECORD.read_text(encoding="utf-8"))
        for revision, files in cmc.PINNED_SHA256.items():
            self.assertEqual(record["revisions"][revision]["files"], files)
        self.assertEqual([b["block"] for b in record["blocks"]],
                         [*cmc.CORNER_BLOCKS, *cmc.SECTION_BLOCKS])
        self.assertEqual(record["verdict"], "identical")


if __name__ == "__main__":
    unittest.main()
