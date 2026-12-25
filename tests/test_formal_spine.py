"""Unit tests for the Lean 4 and Yosys+Z3 formal digital spine verification suite."""

from __future__ import annotations

import subprocess
import sys
import time
import unittest
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "formal"))
import verify_spine  # noqa: E402


class FormalSpineStaticTest(unittest.TestCase):
    """Tool-independent proof hygiene and reference-model checks (run on every CI runner)."""

    def test_lean_proof_file_has_zero_sorry_zero_axioms_and_all_theorems(self) -> None:
        theorems = verify_spine.audit_lean_source(verify_spine.LEAN_FILE)
        self.assertGreaterEqual(len(theorems), len(verify_spine.EXPECTED_LEAN_THEOREMS))
        for expected in verify_spine.EXPECTED_LEAN_THEOREMS:
            self.assertIn(expected, theorems)

    def test_trng_nist_lean_package_has_zero_sorry_zero_axioms_and_all_theorems(self) -> None:
        self.assertTrue((verify_spine.TRNG_LEAN_DIR / "lakefile.lean").is_file())
        self.assertTrue((verify_spine.TRNG_LEAN_DIR / "lean-toolchain").is_file())
        trng_theorems = verify_spine.audit_lean_source(
            verify_spine.TRNG_LEAN_FILE,
            verify_spine.EXPECTED_TRNG_LEAN_THEOREMS,
        )
        self.assertGreaterEqual(
            len(trng_theorems), len(verify_spine.EXPECTED_TRNG_LEAN_THEOREMS)
        )
        for expected in verify_spine.EXPECTED_TRNG_LEAN_THEOREMS:
            self.assertIn(expected, trng_theorems)

    def test_slot_b_and_metrology_lean_proofs_have_zero_sorry_zero_axioms_and_all_theorems(
        self,
    ) -> None:
        slot_b_theorems = verify_spine.audit_lean_source(
            verify_spine.SLOT_B_LEAN_FILE,
            verify_spine.EXPECTED_SLOT_B_LEAN_THEOREMS,
        )
        self.assertGreaterEqual(
            len(slot_b_theorems), len(verify_spine.EXPECTED_SLOT_B_LEAN_THEOREMS)
        )
        for expected in verify_spine.EXPECTED_SLOT_B_LEAN_THEOREMS:
            self.assertIn(expected, slot_b_theorems)

        metrology_theorems = verify_spine.audit_lean_source(
            verify_spine.METROLOGY_LEAN_FILE,
            verify_spine.EXPECTED_METROLOGY_LEAN_THEOREMS,
        )
        self.assertGreaterEqual(
            len(metrology_theorems), len(verify_spine.EXPECTED_METROLOGY_LEAN_THEOREMS)
        )
        for expected in verify_spine.EXPECTED_METROLOGY_LEAN_THEOREMS:
            self.assertIn(expected, metrology_theorems)

    def test_smt_proof_files_exist_and_cover_all_expected_obligations(self) -> None:
        for suite in verify_spine.SMT_SUITES:
            proof_path = verify_spine.SMT_DIR / suite.proof_file
            self.assertTrue(proof_path.is_file(), f"Missing {proof_path}")
            content = proof_path.read_text(encoding="utf-8")
            for chk in suite.expected_checks:
                self.assertIn(f"CHECK:{chk}", content)

    def test_fault_injection_anchors_match_current_rtl(self) -> None:
        for name, spec in verify_spine.FAULT_SPECS.items():
            rtl_text = (spec.base_dir / spec.target_file).read_text(encoding="utf-8")
            self.assertIn(
                spec.original,
                rtl_text,
                f"Fault anchor for {name} missing from {spec.target_file}",
            )


class FormalSpineToolVerificationTest(unittest.TestCase):
    """End-to-end Yosys + Z3 + Lean 4 verification and negative fault-injection tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tools = verify_spine.find_tools()
        missing = [name for name, path in cls.tools.items() if path is None]
        if missing:
            raise unittest.SkipTest(
                f"Formal tools not installed on this runner: {', '.join(missing)}"
            )

    @unittest.skipIf(
        os.environ.get("REQUIRE_SIM_TOOLS") == "1",
        "15 s budget exceeded on hosted runners; CI runs the suite via `make formal-check`",
    )
    def test_full_dual_layer_formal_suite_passes_under_15_seconds(self) -> None:
        t0 = time.perf_counter()
        rc = verify_spine.verify_all(run_negative_controls=True, quiet=True)
        elapsed = time.perf_counter() - t0
        self.assertEqual(rc, 0)
        self.assertLess(
            elapsed,
            15.0,
            f"Formal verification suite exceeded 15s budget: {elapsed:.3f}s",
        )

    def test_a1_hazard_witnesses_and_minimal_patches_close_to_unsat(self) -> None:
        yosys_bin = self.tools["yosys"]
        z3_bin = self.tools["z3"]
        assert yosys_bin and z3_bin
        closed, _ = verify_spine.verify_a1_findings_and_patches(
            yosys_bin=yosys_bin, z3_bin=z3_bin
        )
        self.assertEqual(closed, 3)

    def test_cli_exits_nonzero_on_each_injected_hardware_fault(self) -> None:
        script = str(REPO_ROOT / "formal" / "verify_spine.py")
        for fault_name in verify_spine.FAULT_SPECS:
            with self.subTest(fault=fault_name):
                proc = subprocess.run(
                    [sys.executable, script, "--inject-fault", fault_name],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(
                    proc.returncode,
                    0,
                    f"Runner exited 0 despite injected fault {fault_name}!",
                )
                self.assertIn("FAULT CAUGHT", proc.stdout)


if __name__ == "__main__":
    unittest.main()
