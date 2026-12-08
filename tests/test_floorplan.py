# SPDX-License-Identifier: Apache-2.0
"""Tests for the floorplan tables and the two documents rendered from them.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used.
"""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "floorplan_docs.py"

_spec = importlib.util.spec_from_file_location("floorplan_docs", SCRIPT)
floorplan_docs = importlib.util.module_from_spec(_spec)
sys.modules["floorplan_docs"] = floorplan_docs
_spec.loader.exec_module(floorplan_docs)
board_pinmap = sys.modules["board_pinmap"]

DOCS = (REPO_ROOT / "docs" / "pad-table.md", REPO_ROOT / "docs" / "floorplan.md")
SLOT = REPO_ROOT / floorplan_docs.SLOT_FILE
CORE_UM = (3048, 4238)

# The template's pad ring at the commit this repository was seeded from
# (wafer-space/gf180mcu-project-template 64eb55c): the power and ground pads,
# which never move, by side and position.
TEMPLATE_POWER_PADS = [
    ("south", 9, "dvss_pads[0]"),
    ("east", 1, "dvdd_pads[0]"),
    ("east", 2, "dvss_pads[1]"),
    ("east", 9, "dvdd_pads[1]"),
    ("east", 10, "dvss_pads[2]"),
    ("east", 17, "vss_pads[0]"),
    ("east", 18, "vdd_pads[0]"),
    ("east", 19, "dvss_pads[3]"),
    ("east", 20, "dvdd_pads[2]"),
    ("north", 9, "dvss_pads[4]"),
    ("west", 1, "dvdd_pads[5]"),
    ("west", 2, "dvss_pads[7]"),
    ("west", 3, "vdd_pads[1]"),
    ("west", 4, "vss_pads[1]"),
    ("west", 11, "dvdd_pads[4]"),
    ("west", 12, "dvss_pads[6]"),
    ("west", 17, "dvdd_pads[3]"),
    ("west", 18, "dvss_pads[5]"),
]
SIGNAL_CLASSES = {"digital", "analog", "high_voltage", "low_current_sense"}
BLOCKS = ["antifuse", "current-adc", "cryo-char", "rf-char", "charge-pump", "efuse-otp"]
PRIORITIES = [1, 1, 2, 2, 3, 4]
OPERATOR_HV_NOTE = "bare HV pad at the template position (operator 2026-12-06)"


def read_text(path):
    return Path(path).read_text(encoding="utf-8")


def slot_text():
    return read_text(SLOT)


def generated():
    return floorplan_docs.generate()


class PadTableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ring = board_pinmap.template_ring(slot_text())
        cls.table = board_pinmap.read_pad_table(REPO_ROOT / floorplan_docs.PADS_FILE)
        cls.by_position = {(row["side"], row["order"]): row for row in cls.table.rows}

    def test_ring_is_the_templates(self):
        per_side = {}
        for pad in self.ring:
            per_side[pad.side] = per_side.get(pad.side, 0) + 1
        self.assertEqual(len(self.ring), 74)
        self.assertEqual(
            per_side, {"south": 17, "east": 20, "north": 17, "west": 20}
        )
        power = [
            (pad.side, pad.order, pad.instance)
            for pad in self.ring
            if pad.family in floorplan_docs.SUPPLY_CLASS
        ]
        self.assertEqual(sorted(power), sorted(TEMPLATE_POWER_PADS))

    def test_table_is_one_consistent_row_per_ring_position(self):
        floorplan_docs.check_pads(self.table, self.ring)
        self.assertEqual(len(self.table.rows), len(self.ring))

    def test_power_and_ground_pads_are_unchanged_and_fixed(self):
        for side, order, instance in TEMPLATE_POWER_PADS:
            with self.subTest(pad=instance):
                row = self.by_position[(side, order)]
                family = instance.split("[")[0]
                self.assertEqual(row["instance"], instance)
                self.assertEqual(row["owner"], "template")
                self.assertEqual(row["net"], floorplan_docs.SUPPLY_NET[family])
                self.assertEqual(row["note"], floorplan_docs.FIXED_NOTE)
                self.assertEqual(row["voltage_class"], floorplan_docs.SUPPLY_CLASS[family])
        fixed = [row for row in self.table.rows if row["owner"] == "template"]
        self.assertEqual(len(fixed), len(TEMPLATE_POWER_PADS))

    def test_every_signal_pad_has_an_owner_and_a_type(self):
        signal = [
            row
            for row in self.table.rows
            if row["instance"] not in {pad for _, _, pad in TEMPLATE_POWER_PADS}
        ]
        self.assertEqual(len(signal), 56)
        for row in signal:
            self.assertIn(row["voltage_class"], SIGNAL_CLASSES)
            self.assertTrue(row["owner"])
            self.assertEqual(row["owner"] == "spare", row["net"] == "")
        self.assertGreater(len({row["owner"] for row in signal}), 1)

    def test_two_pads_are_bare_high_voltage_pads_at_their_template_positions(self):
        high = {row["net"]: row for row in self.table.rows if row["voltage_class"] == "high_voltage"}
        self.assertEqual(sorted(high), ["PUMP_OUT", "VPP"])
        self.assertEqual(
            [(high["VPP"]["side"], high["VPP"]["order"], high["VPP"]["instance"], high["VPP"]["template_type"])],
            [("east", 3, "bidir[14]", "bidir")],
        )
        self.assertEqual(
            [(high["PUMP_OUT"]["side"], high["PUMP_OUT"]["order"], high["PUMP_OUT"]["instance"])],
            [("east", 12, "bidir[21]")],
        )
        for row in high.values():
            self.assertTrue(row["note"].endswith(OPERATOR_HV_NOTE), row["note"])

    def test_guarded_pads_are_the_north_measurement_bus(self):
        guarded = [row for row in self.table.rows if row["voltage_class"] == "low_current_sense"]
        self.assertEqual(sorted(row["net"] for row in guarded), ["F1", "F2", "F3", "F4", "GUARD", "S1", "S2", "S3", "S4"])
        self.assertEqual({row["side"] for row in guarded}, {"north"})

    def test_bad_pad_tables_fail(self):
        def changed(edit):
            rows = [dict(row) for row in self.table.rows]
            edit(rows)
            return type(self.table)(self.table.path, "", rows)

        def edit_row(rows, instance, **changes):
            next(row for row in rows if row["instance"] == instance).update(changes)

        cases = {
            "a power pad that moved or changed owner": lambda rows: edit_row(rows, "vdd_pads[0]", owner="shared"),
            "a power pad with another net": lambda rows: edit_row(rows, "dvss_pads[0]", net="VSS"),
            "a power pad no longer marked fixed": lambda rows: edit_row(rows, "dvdd_pads[1]", note=""),
            "an unknown class": lambda rows: edit_row(rows, "bidir[14]", voltage_class="hv"),
            "a pad without an owner": lambda rows: edit_row(rows, "bidir[32]", owner=""),
            "a spare with a net": lambda rows: edit_row(rows, "bidir[32]", owner="spare", net="CLK"),
            "a used pad without a net": lambda rows: edit_row(rows, "bidir[5]", net=""),
            "a missing pad": lambda rows: rows.pop(next(i for i, row in enumerate(rows) if row["instance"] == "analog[0]")),
        }
        for name, edit in cases.items():
            with self.subTest(case=name), self.assertRaises(floorplan_docs.FloorplanError):
                floorplan_docs.check_pads(changed(edit), self.ring)


class FloorplanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _header, rows = floorplan_docs.read_table(REPO_ROOT / floorplan_docs.REGIONS_FILE)
        header, block_rows = floorplan_docs.read_table(REPO_ROOT / floorplan_docs.BLOCKS_FILE)
        cls.core = floorplan_docs.rect(slot_text(), "CORE_AREA")
        cls.blocks = floorplan_docs.check_blocks(header, block_rows)
        cls.priorities = {block["block"]: block["priority"] for block in cls.blocks}
        cls.regions = floorplan_docs.check_regions(_header, rows, cls.blocks, cls.core)

    def test_core_is_the_slots_core_area(self):
        width, height = self.core[2] - self.core[0], self.core[3] - self.core[1]
        self.assertEqual((width, height), CORE_UM)

    def test_every_region_is_inside_the_core(self):
        self.assertTrue(self.regions)
        for region in self.regions:
            with self.subTest(region=region["region"]):
                self.assertGreaterEqual(region["x0"], 0)
                self.assertGreaterEqual(region["y0"], 0)
                self.assertLessEqual(region["x1"], CORE_UM[0])
                self.assertLessEqual(region["y1"], CORE_UM[1])
                self.assertLess(region["x0"], region["x1"])
                self.assertLess(region["y0"], region["y1"])

    def test_regions_do_not_overlap(self):
        for first in self.regions:
            for second in self.regions:
                if first is second:
                    continue
                apart = (
                    first["x1"] <= second["x0"]
                    or second["x1"] <= first["x0"]
                    or first["y1"] <= second["y0"]
                    or second["y1"] <= first["y0"]
                )
                self.assertTrue(apart, (first["region"], second["region"]))

    def test_blocks_are_in_priority_order_and_say_what_they_measure(self):
        self.assertEqual([block["priority"] for block in self.blocks], PRIORITIES)
        self.assertEqual([block["block"] for block in self.blocks], BLOCKS)
        for block in self.blocks:
            self.assertGreater(len(block["measures"]), 40)
            self.assertRegex(block["block"], r"[a-z0-9][a-z0-9-]*\Z")

    def test_every_region_names_a_known_block_or_none(self):
        known = {block["block"] for block in self.blocks}
        self.assertTrue({region["block"] for region in self.regions} - {None} <= known)
        self.assertEqual(len({region["region"] for region in self.regions}), len(self.regions))
        unowned = sorted(region["region"] for region in self.regions if region["block"] is None)
        self.assertEqual(unowned, ["reserve", "sel-reg", "shared-instruments"])
        for region in self.regions:
            if region["block"] is None:
                self.assertTrue(region["note"], region["region"])
            else:
                self.assertEqual(region["priority"], self.priorities[region["block"]])

    def test_regions_tile_the_core(self):
        covered = sum(region["width"] * region["height"] for region in self.regions)
        self.assertEqual(covered, CORE_UM[0] * CORE_UM[1])
        self.assertIn("reserved", {region["placement"] for region in self.regions})

    def test_bad_region_tables_fail(self):
        header, base_rows = floorplan_docs.read_table(REPO_ROOT / floorplan_docs.REGIONS_FILE)

        def table(region, **changes):
            rows = [dict(row) for row in base_rows]
            next(row for row in rows if row["region"] == region).update(changes)
            return floorplan_docs.check_regions(header, rows, self.blocks, self.core)

        cases = {
            "a region outside the core": ("antifuse", dict(x1="3100")),
            "a region with a negative edge": ("antifuse", dict(y0="-10")),
            "an empty region": ("antifuse", dict(x0="3048")),
            "an unknown block": ("antifuse", dict(block="other")),
            "an unknown placement": ("efuse-otp", dict(placement="maybe")),
            "an unknown status": ("efuse-otp", dict(status="draft")),
            "a malformed edge": ("rf-char", dict(y1="tall")),
            "a region whose note does not say what it is for": ("sel-reg", dict(note="")),
        }
        for name, (region, changes) in cases.items():
            with self.subTest(case=name), self.assertRaises(floorplan_docs.FloorplanError):
                table(region, **changes)
        with self.assertRaisesRegex(floorplan_docs.FloorplanError, "in no region"):
            table("rf-char", y1="2000")
        rows = base_rows
        overlapping = [dict(row) for row in rows]
        next(row for row in overlapping if row["region"] == "efuse-otp").update(x0="2200", x1="2600")
        with self.assertRaisesRegex(floorplan_docs.FloorplanError, "overlap"):
            floorplan_docs.check_regions(header, overlapping, self.blocks, self.core)
        block_header, block_rows = floorplan_docs.read_table(REPO_ROOT / floorplan_docs.BLOCKS_FILE)
        shuffled = [dict(block_rows[-1]), *block_rows[1:-1], dict(block_rows[0])]
        with self.assertRaisesRegex(floorplan_docs.FloorplanError, "priority order"):
            floorplan_docs.check_blocks(block_header, shuffled)

    def test_documents_describe_what_each_block_must_supply(self):
        text = generated()["docs/pad-table.md"]
        for name, _content in floorplan_docs.BLOCK_REQUEST:
            self.assertIn(f"| {name} |", text)
        self.assertIn("digital, analog, high voltage or guarded", text)
        for block in BLOCKS:
            self.assertIn(f"`{block}`", text)
        self.assertIn("**Provisional.**", generated()["docs/floorplan.md"])


class GeneratedDocumentsTest(unittest.TestCase):
    def test_committed_documents_are_current(self):
        for name, text in generated().items():
            with self.subTest(doc=name):
                self.assertEqual(read_text(REPO_ROOT / name), text, f"{name} is stale; run python3 scripts/floorplan_docs.py --write")

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
        )

    def test_cli_check_mode_passes_in_the_repository(self):
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_cli_check_mode_fails_on_a_stale_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            for doc in DOCS:
                (Path(tmp) / doc.name).write_text(read_text(doc) + "stale\n", encoding="utf-8")
            (Path(tmp) / "floorplan.md").write_text(read_text(DOCS[1]), encoding="utf-8")
            proc = self.run_cli("--output", tmp)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("pad-table.md", proc.stderr)
            self.assertNotIn("floorplan.md", proc.stderr)

    def test_cli_write_mode_reproduces_the_committed_documents(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = self.run_cli("--output", tmp, "--write")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            for doc in DOCS:
                self.assertEqual(read_text(Path(tmp) / doc.name), read_text(doc))

    def test_a_table_with_a_duplicate_column_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "blocks.csv"
            path.write_text("block,priority,block\nantifuse,1,x\n", encoding="utf-8")
            with self.assertRaisesRegex(floorplan_docs.FloorplanError, "named twice"):
                floorplan_docs.read_table(path)


if __name__ == "__main__":
    unittest.main()
