# SPDX-License-Identifier: Apache-2.0
"""Turn a cocotb ``results.xml`` into an exit status, shared by every testbench.

Each ``cocotb/*_tb.py`` script ends with ``check_results(results_xml, "<block>")``,
which exits non-zero when a test failed, a test raised an error, no test ran, or
the results file is missing, so the results file never needs to be checked
afterwards. Only the standard library is used.
"""

import sys
import xml.etree.ElementTree as ET


def failed_tests(results_xml):
    """The names of the failed tests, or a placeholder when none was recorded."""
    cases = ET.parse(results_xml).getroot().findall(".//testcase")
    if not cases:
        return ["<no test ran>"]
    return [
        case.get("name")
        for case in cases
        if case.find("failure") is not None or case.find("error") is not None
    ]


def check_results(results_xml, block):
    """Exit non-zero unless ``results_xml`` records passed ``block`` tests only.

    The message names the block and each test that failed or raised an error, in
    the formats cocotb 2.0 (``<failure>`` for both) and 2.1 on (``<error>``)
    write them.
    """
    try:
        failed = failed_tests(results_xml)
    except FileNotFoundError:
        sys.exit(f"{block} tests wrote no results file at {results_xml}")
    if failed:
        sys.exit(
            f"{block} tests failed: {', '.join(failed)} (results in {results_xml})"
        )
    print(f"All {block} tests passed (results in {results_xml})")
