# SPDX-License-Identifier: Apache-2.0
"""CI unit tests for the thin-oxide native-VT NMOS unmodified + patched LVS evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_thin_oxide_native_lvs as vtnl  # noqa: E402
from staged_layouts import staged_layout, stored  # noqa: E402

SUMMARY_JSON = REPO_ROOT / "docs" / "verification" / "thin_oxide_native_lvs_summary.json"
CRYO_REL = "ip/cryo_char_block/gds/cryo_char_block.gds"
CRYO_GDS = REPO_ROOT / CRYO_REL


class ThinOxideNativeLvsSummaryTests(unittest.TestCase):
    """Verify committed unmodified + locally patched gf180mcu.lvs evidence on cryo_char_block.gds."""

    def test_committed_summary_binds_staged_cryo_char_block_and_passes_all_checks(self) -> None:
        self.assertTrue(SUMMARY_JSON.is_file(), f"Missing {SUMMARY_JSON}")
        raw = SUMMARY_JSON.read_text(encoding="utf-8")
        for forbidden in ("/" + "Users/", "/" + "home/", "/private/var/", "/var/folders/"):
            self.assertNotIn(forbidden, raw)

        data = json.loads(raw)
        self.assertEqual(data["schema"], "gf180-ws-run3.thin_oxide_native_lvs_evidence/1")
        self.assertTrue(data["pass"])

        # Verify unofficial device class declaration
        ucls = data["unofficial_device_class"]
        self.assertEqual(ucls["name"], "nfet_03v3_nvt_unofficial")
        self.assertFalse(ucls["is_pdk_device"])
        self.assertFalse(ucls["has_foundry_spice_model"])
        self.assertEqual(
            ucls["converted_codes"],
            [368, 369, 370, 371, 372, 373, 387, 388, 389, 390, 391, 392, 393],
        )
        self.assertEqual(ucls["converted_count"], 13)
        self.assertEqual(ucls["retained_thick_oxide_count"], 27)

        # Verify macro GDS digest matches staged ip/cryo_char_block/gds/cryo_char_block.gds.
        # A layout that stays in Git is hashed in the tree. One held in the artifact store is
        # named by its committed manifest entry, which needs no store; whether the store holds
        # those bytes is test_summary_macro_gds_is_the_staged_layout_in_custody.
        held = stored().get(CRYO_REL)
        actual_gds_sha = held.sha256 if held else hashlib.sha256(CRYO_GDS.read_bytes()).hexdigest()
        self.assertEqual(data["inputs"]["macro_gds_sha256"], actual_gds_sha)

        # 1. Unmodified Foundry gf180mcu.lvs (13 instances omitted)
        unmod = data["unmodified_foundry_lvs"]
        self.assertTrue(unmod["matched"])
        self.assertEqual(unmod["overall_xref_status"], "Match")
        self.assertEqual(unmod["circuit_pair_counts"]["non_matching"], 0)
        self.assertEqual(unmod["circuit_pair_counts"]["matched"], 475)
        self.assertEqual(unmod["circuit_pair_counts"]["total"], 475)
        self.assertEqual(unmod["extracted_primitive_count"], 8837)
        self.assertEqual(unmod["top_tree_device_counts"]["layout"]["nfet_06v0_nvt"], 62)
        self.assertNotIn("nfet_03v3_nvt_unofficial", unmod["top_tree_device_counts"]["layout"])
        self.assertEqual(unmod["unextracted_thin_native_codes"], ucls["converted_codes"])

        # 2. Locally patched Foundry gf180mcu.lvs (27 nfet_06v0_nvt + 13 nfet_03v3_nvt_unofficial)
        patched = data["patched_unofficial_lvs"]
        self.assertTrue(patched["matched"])
        self.assertEqual(patched["overall_xref_status"], "Match")
        self.assertEqual(patched["circuit_pair_counts"]["non_matching"], 0)
        self.assertEqual(patched["circuit_pair_counts"]["matched"], 488)
        self.assertEqual(patched["circuit_pair_counts"]["total"], 488)
        self.assertEqual(patched["extracted_primitive_count"], 8850)
        self.assertEqual(patched["extracted_sw_tg_count"], 2664)
        self.assertEqual(patched["active_connected_code_count"], 386)
        self.assertEqual(patched["dead_active_codes"], [])
        self.assertEqual(patched["geometry_mismatches"], [])
        self.assertEqual(patched["device_flavor_code_hits"]["nfet_03v3_nvt_unofficial"], 13)
        self.assertEqual(patched["device_flavor_code_hits"]["nfet_06v0_nvt"], 62)
        self.assertEqual(patched["top_tree_device_counts"]["layout"]["nfet_03v3_nvt_unofficial"], 13)
        self.assertEqual(patched["top_tree_device_counts"]["layout"]["nfet_06v0_nvt"], 62)

        # 3. Negative control (all 40 as nfet_06v0_nvt) must fail LVS
        neg = data["negative_control_all_40_as_nfet_06v0_nvt"]
        self.assertTrue(neg["fault_detected"])
        self.assertFalse(neg["matched"])
        self.assertGreater(neg["non_matching_circuit_count"], 0)

        # 4. Per-code 40-cell geometry table
        cells = data["array_nnative_40_cells"]
        self.assertEqual(len(cells), 40)
        by_code = {row["code"]: row for row in cells}
        self.assertEqual(sorted(by_code), list(range(361, 401)))
        for code, (exp_model, exp_w, exp_l) in vtnl.EXPECTED_ARRAY_NNATIVE.items():
            row = by_code[code]
            self.assertEqual(row["expected_model"], exp_model)
            self.assertEqual(row["patched_extracted_model"], exp_model)
            self.assertAlmostEqual(row["patched_w_um"], exp_w, places=3)
            self.assertAlmostEqual(row["patched_l_um"], exp_l, places=3)
            self.assertEqual(
                row["unmodified_extracted_count"],
                0 if exp_model == "nfet_03v3_nvt_unofficial" else 1,
            )

    def test_summary_macro_gds_is_the_staged_layout_in_custody(self) -> None:
        """The summary stands on bytes this repository can produce: the tracked file, or, for a
        layout held in the artifact store, the entry the broker reports `ok` and `klt artifact get`
        returns."""
        data = json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))
        staged = staged_layout(CRYO_REL)
        self.assertEqual(data["inputs"]["macro_gds_sha256"], hashlib.sha256(staged.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
