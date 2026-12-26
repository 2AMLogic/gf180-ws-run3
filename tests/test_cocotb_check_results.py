# SPDX-License-Identifier: Apache-2.0
"""Tests for cocotb/check_results.py, the exit status of the cocotb testbenches.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used; no simulation is run. The tests write results
files of the shape cocotb writes and check which ones ``check_results`` lets
through: cocotb 2.0 records a test that raised as ``<failure>``, cocotb 2.1 on
as ``<error>``, and both must fail the run.
"""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
COCOTB_DIR = REPO_ROOT / "cocotb"
SCRIPT = COCOTB_DIR / "check_results.py"

_spec = importlib.util.spec_from_file_location("check_results", SCRIPT)
check_results = importlib.util.module_from_spec(_spec)
sys.modules["check_results"] = check_results
_spec.loader.exec_module(check_results)

FAILURE = '<failure error_type="AssertionError" error_msg="mismatch" />'
ERROR = '<error message="boom" type="TypeError" />'
CHECK = (
    "import sys; from check_results import check_results; "
    "check_results(sys.argv[1], 'x')"
)


def results_xml(*outcomes):
    """A results file with one testcase per outcome, in the shape cocotb writes.

    An outcome is the test name and the XML cocotb records under its testcase,
    empty for a passed test.
    """
    cases = "".join(
        f'<testcase name="{name}" classname="x_tb">{detail}</testcase>'
        if detail
        else f'<testcase name="{name}" classname="x_tb" />'
        for name, detail in outcomes
    )
    return (
        '<testsuites name="results">\n'
        '  <testsuite name="all" package="all">\n'
        '    <property name="random_seed" value="1" />\n'
        f"    {cases}"
        "  </testsuite>\n"
        "</testsuites>\n"
    )


class CheckResultsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="check-results-test-")
        self.addCleanup(tmp.cleanup)
        self.results = Path(tmp.name) / "results.xml"

    def run_check(self, xml):
        """check_results on a results file holding ``xml``, as make and CI run it.

        ``None`` leaves the results file unwritten.
        """
        if xml is not None:
            self.results.write_text(xml, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-c", CHECK, str(self.results)],
            cwd=COCOTB_DIR,
            capture_output=True,
            text=True,
            check=False,
        )

    def assert_rejected(self, xml, message):
        proc = self.run_check(xml)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn(f"x tests {message}", proc.stderr)
        return proc

    def test_passed_tests_exit_zero(self):
        proc = self.run_check(results_xml(("test_a", ""), ("test_b", "")))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("All x tests passed", proc.stdout)

    def test_failed_test_is_named_and_the_passed_one_is_not(self):
        proc = self.assert_rejected(
            results_xml(("test_ok", ""), ("test_bad", FAILURE)), "failed: test_bad"
        )
        self.assertNotIn("test_ok", proc.stderr)

    def test_errored_test_is_named(self):
        self.assert_rejected(results_xml(("test_err", ERROR)), "failed: test_err")

    def test_no_test_ran_is_rejected(self):
        self.assert_rejected(results_xml(), "failed: <no test ran>")

    def test_missing_results_file_is_rejected(self):
        self.assert_rejected(None, "wrote no results file")

    def test_failed_tests_lists_failures_and_errors_in_order(self):
        self.results.write_text(
            results_xml(("test_ok", ""), ("test_bad", FAILURE), ("test_err", ERROR)),
            encoding="utf-8",
        )
        self.assertEqual(
            check_results.failed_tests(self.results), ["test_bad", "test_err"]
        )


class TestbenchesUseTheSharedCheckTest(unittest.TestCase):
    def test_no_testbench_checks_results_on_its_own(self):
        testbenches = sorted(COCOTB_DIR.glob("*_tb.py"))
        self.assertTrue(testbenches)
        for path in testbenches:
            with self.subTest(testbench=path.name):
                source = path.read_text(encoding="utf-8")
                main = 'if __name__ == "__main__":'
                self.assertIn(main, source)
                self.assertIn("check_results(", source.split(main)[1])
                self.assertNotIn("import xml", source)
