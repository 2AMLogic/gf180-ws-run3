# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/board_pinmap.py, the generated board pin map.

Run from the repository root with:

    python3 -m unittest discover -s tests -p "test_*.py" -v

Only the standard library is used.

The unit tests read tests/fixtures/board_pinmap/pads.csv, a frozen copy of the
pad table at commit ac735c0abae9887f859a9ab894510255091df899 of the floorplan
proposal with the voltage_class column the real table carries, so they do not
change with each pad reassignment. It is not a stand-in for
floorplan/pads.csv, the real table, which has diverged from it. The tests of
the committed pin map read the real table. The fixture's SHA-256 is pinned
below so a silent edit fails.
"""

import csv
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "board_pinmap.py"

_spec = importlib.util.spec_from_file_location("board_pinmap", SCRIPT)
board_pinmap = importlib.util.module_from_spec(_spec)
sys.modules["board_pinmap"] = board_pinmap
_spec.loader.exec_module(board_pinmap)

FIXTURE = REPO_ROOT / "tests" / "fixtures" / "board_pinmap" / "pads.csv"
FIXTURE_SHA256 = "a07f64ef22e124fbb976cac6d1a224c06d4c56d187aecf0efd2295746d1b297f"
UPSTREAM_DIR = REPO_ROOT / board_pinmap.UPSTREAM_DIR
NETLIST = UPSTREAM_DIR / "netlist.ipc"
MOTHERBOARDS = UPSTREAM_DIR / "motherboards.kicad_sch"
SLOT = REPO_ROOT / board_pinmap.SLOT_FILE
COMMITTED = REPO_ROOT / board_pinmap.PINMAP_FILE
PAD_TABLE = REPO_ROOT / board_pinmap.PAD_TABLE_FILE

COLUMNS = [
    "die_pad",
    "side",
    "order",
    "template_instance",
    "template_type",
    "bond_pad",
    "cob_net",
    "cob_mezzanine_pin",
    "board_mezzanine_pin",
    "net",
    "owner",
    "direction",
    "voltage_class",
    "flags",
    "note",
]

# Bond pads of the template's ground pads in the default COB bond map.
GROUND_BOND_PADS = [9, 19, 27, 34, 36, 46, 57, 63, 71, 73]
# Mezzanine pins carrying GND on the COB connector and on the board connector.
COB_GND_PINS = [10, 18, 25, 45, 53, 61]
BOARD_GND_PINS = [10, 18, 26, 46, 53, 61]

SCRATCH = Path(tempfile.mkdtemp(prefix="board-pinmap-test-"))


def tearDownModule():
    shutil.rmtree(SCRATCH, ignore_errors=True)


def read_text(path):
    return Path(path).read_text(encoding="utf-8")


def replace_line(text, prefix, new_line):
    """Replace the one line starting with ``prefix``; fail loudly if not unique."""
    lines = text.splitlines(keepends=True)
    hits = [i for i, line in enumerate(lines) if line.startswith(prefix)]
    if len(hits) != 1:
        raise AssertionError(f"{len(hits)} lines start with {prefix!r}")
    lines[hits[0]] = new_line
    return "".join(lines)


def write_csv(rows):
    """Write rows (lists of fields) to a CSV and return its path."""
    path = SCRATCH / f"table-{len(list(SCRATCH.iterdir()))}.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, lineterminator="\n").writerows(rows)
    return path


def write_table(rows):
    """Write pad-table rows (lists of fields) to a CSV and read it back."""
    return board_pinmap.read_pad_table(write_csv(rows))


def fixture_rows():
    """The fixture's header and rows, as lists of fields."""
    with FIXTURE.open(newline="", encoding="utf-8") as handle:
        header, *rows = [row for row in csv.reader(handle) if row]
    return header, rows


def fixture_table(*cells, drop=(), add_column=None):
    """Read the complete fixture with some cells changed.

    Each cell is (template instance, column, value); ``drop`` names the rows
    to leave out and ``add_column`` appends an empty column.
    """
    header, rows = fixture_rows()
    header = header + ([add_column] if add_column else [])
    instance_at = header.index("template_instance")
    kept = []
    for row in rows:
        if row[instance_at] in drop:
            continue
        row = row + [""] * (len(header) - len(row))
        for instance, column, value in cells:
            if row[instance_at] == instance:
                row[header.index(column)] = value
        kept.append(row)
    return write_table([header, *kept])


def compose(table=None, netlist=None, sch=None):
    return board_pinmap.compose(
        read_text(SLOT),
        read_text(NETLIST) if netlist is None else netlist,
        read_text(MOTHERBOARDS) if sch is None else sch,
        board_pinmap.read_pad_table(FIXTURE) if table is None else table,
    )


def by_net(pinmap):
    return {row["net"]: row for row in pinmap.rows if row["net"]}


def by_instance(pinmap):
    return {row["template_instance"]: row for row in pinmap.rows}


class UpstreamFilesTest(unittest.TestCase):
    def test_vendored_upstream_files_match_pinned_hashes(self):
        for name, (_upstream_path, sha256) in board_pinmap.UPSTREAM_FILES.items():
            with self.subTest(file=name):
                self.assertEqual(board_pinmap.sha256_file(UPSTREAM_DIR / name), sha256)

    def test_upstream_pin_is_a_full_commit_sha(self):
        self.assertRegex(board_pinmap.UPSTREAM_COMMIT, r"^[0-9a-f]{40}$")

    def test_fixture_is_the_pinned_unit_test_input(self):
        self.assertEqual(board_pinmap.sha256_file(FIXTURE), FIXTURE_SHA256)

    def test_corrupt_upstream_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(MOTHERBOARDS, Path(tmp) / "motherboards.kicad_sch")
            (Path(tmp) / "netlist.ipc").write_text(
                read_text(NETLIST) + "extra\n", encoding="utf-8"
            )
            with self.assertRaisesRegex(board_pinmap.PinmapError, "sha256 mismatch"):
                board_pinmap.generate(FIXTURE, upstream_dir=Path(tmp))


class TemplateRingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ring = board_pinmap.template_ring(read_text(SLOT))

    def test_ring_has_74_positions(self):
        per_side = {}
        for pad in self.ring:
            per_side[pad.side] = per_side.get(pad.side, 0) + 1
        self.assertEqual(len(self.ring), 74)
        self.assertEqual(per_side, {"south": 17, "east": 20, "north": 17, "west": 20})

    def test_ring_instances_are_unique_and_have_families(self):
        instances = [pad.instance for pad in self.ring]
        self.assertEqual(len(set(instances)), 74)
        self.assertEqual(
            (self.ring[0].instance, self.ring[0].family), ("clk_pad", "clock")
        )
        for instance in ("bidir[13]", "inputs[0]", "dvss_pads[7]", "analog[1]"):
            self.assertIn(instance, instances)

    def test_side_order_is_one_based_within_each_side(self):
        for side in ("south", "east", "north", "west"):
            orders = [pad.order for pad in self.ring if pad.side == side]
            self.assertEqual(orders, list(range(1, len(orders) + 1)), side)

    def test_unparseable_slot_file_fails(self):
        with self.assertRaises(board_pinmap.PinmapError):
            board_pinmap.template_ring("DIE_AREA: [0, 0, 1, 1]\n")


class CobBondMapTest(unittest.TestCase):
    def test_bond_ring_and_connector_are_found_by_pin_count(self):
        cob = board_pinmap.cob_bond_map(read_text(NETLIST))
        self.assertEqual(sorted(cob.bond_net), list(range(1, 75)))
        self.assertEqual(sorted(cob.connector_pins), list(range(1, 71)))
        self.assertEqual(cob.bond_net[1], "/PAD_0")
        self.assertEqual(cob.bond_net[9], "GND")
        self.assertEqual(cob.bond_net[18], "VDD_IO_0")
        self.assertEqual(cob.bond_net[26], "PWR_AUX_0")
        self.assertEqual(cob.bond_net[35], "VDD_CORE_0")
        self.assertEqual(cob.net_pins["GND"], COB_GND_PINS)
        self.assertEqual(cob.net_pins["/PAD_0"], [8])

    def test_motherboard_symbol_pins_alias_pads(self):
        pins = board_pinmap.motherboard_pins(read_text(MOTHERBOARDS))
        self.assertEqual(sorted(p for p in pins if p != "MP"), list(range(1, 71)))
        self.assertEqual(pins[63], "pad_0")
        self.assertEqual(pins[70], "pad_7")
        self.assertEqual(pins[1], "pad_9")
        self.assertEqual(pins[36], "pad_46")
        self.assertEqual(
            sorted(p for p, name in pins.items() if name == "GND"), BOARD_GND_PINS
        )

    def test_ground_pins_are_the_motherboard_symbol_pins_named_gnd(self):
        self.assertEqual(
            board_pinmap.ground_pins(read_text(MOTHERBOARDS)), set(BOARD_GND_PINS)
        )

    def test_ground_pins_refuse_a_schematic_without_the_70_pin_symbol(self):
        sch = read_text(MOTHERBOARDS).replace('(number "70"\n', '(number "700"\n', 1)
        self.assertNotEqual(sch, read_text(MOTHERBOARDS))
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, "expected one symbol with pins 1 to 70, found 0"
        ):
            board_pinmap.ground_pins(sch)


class RingNumberingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ring = board_pinmap.template_ring(read_text(SLOT))
        cls.cob = board_pinmap.cob_bond_map(read_text(NETLIST))
        cls.numbering = board_pinmap.ring_numbering(cls.ring, cls.cob.bond_net)

    def test_numbering_is_unique(self):
        self.assertEqual(self.numbering.candidates, 1)

    def test_numbering_runs_counter_clockwise_from_the_south_west_corner(self):
        expected = {
            "clk_pad": 1,
            "bidir[13]": 17,
            "dvdd_pads[0]": 18,
            "dvss_pads[1]": 19,
            "dvdd_pads[1]": 26,
            "vss_pads[0]": 34,
            "vdd_pads[0]": 35,
            "dvdd_pads[2]": 37,
            "bidir[26]": 38,
            "dvss_pads[4]": 46,
            "analog[0]": 53,
            "analog[1]": 54,
            "inputs[0]": 55,
            "dvdd_pads[3]": 58,
            "dvdd_pads[4]": 64,
            "vdd_pads[1]": 72,
            "dvss_pads[7]": 73,
            "dvdd_pads[5]": 74,
        }
        for instance, bond_pad in expected.items():
            with self.subTest(instance=instance):
                self.assertEqual(self.numbering.bond_pad[instance], bond_pad)

    def test_every_template_ground_pad_lands_on_a_gnd_bond_pad(self):
        grounds = sorted(
            self.numbering.bond_pad[pad.instance]
            for pad in self.ring
            if pad.family in ("dvss_pads", "vss_pads")
        )
        self.assertEqual(grounds, GROUND_BOND_PADS)

    def test_bond_map_that_fits_no_numbering_fails(self):
        bond_net = dict(self.cob.bond_net)
        bond_net[9], bond_net[10] = bond_net[10], bond_net[9]
        with self.assertRaisesRegex(board_pinmap.PinmapError, "no ring numbering"):
            board_pinmap.ring_numbering(self.ring, bond_net)


class PinmapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pinmap = compose()
        cls.by_net = by_net(cls.pinmap)
        cls.by_instance = by_instance(cls.pinmap)

    def test_rows_follow_the_declared_columns_in_bond_pad_order(self):
        self.assertEqual(list(self.pinmap.rows[0]), COLUMNS)
        self.assertEqual(
            [row["bond_pad"] for row in self.pinmap.rows], list(range(1, 75))
        )

    def test_signal_pad_joins_all_three_sources(self):
        row = self.by_net["CLK"]
        self.assertEqual(row["template_instance"], "clk_pad")
        self.assertEqual(row["die_pad"], "south 1")
        self.assertEqual(row["bond_pad"], 1)
        self.assertEqual(row["template_type"], "clock")
        self.assertEqual(row["cob_net"], "/PAD_0")
        self.assertEqual(row["cob_mezzanine_pin"], 8)
        self.assertEqual(row["board_mezzanine_pin"], 63)
        self.assertEqual(row["owner"], "shared")
        self.assertEqual(row["direction"], "input")
        self.assertEqual(row["note"], "one clock for every digital block")

    def test_supply_pad_keeps_its_individual_pin(self):
        row = self.by_instance["dvdd_pads[0]"]
        self.assertEqual(row["bond_pad"], 18)
        self.assertEqual(row["cob_net"], "VDD_IO_0")
        self.assertEqual(row["cob_mezzanine_pin"], 62)
        self.assertEqual(row["board_mezzanine_pin"], 9)
        self.assertEqual(row["net"], "DVDD")
        self.assertEqual(row["voltage_class"], "supply")
        self.assertEqual(row["flags"], "")

    def test_ground_pads_share_the_ground_pins(self):
        ground_rows = [row for row in self.pinmap.rows if row["cob_net"] == "GND"]
        self.assertEqual([row["bond_pad"] for row in ground_rows], GROUND_BOND_PADS)
        for row in ground_rows:
            self.assertEqual(row["cob_mezzanine_pin"], "")
            self.assertEqual(row["board_mezzanine_pin"], "")
            self.assertEqual(row["flags"], "shared_ground")
            self.assertEqual(row["template_type"], "power")
            self.assertEqual(row["voltage_class"], "ground")
            self.assertEqual(row["direction"], "ground")

    def test_unassigned_pads_come_through_with_an_empty_net(self):
        row = self.by_instance["bidir[9]"]
        self.assertEqual((row["net"], row["owner"]), ("", "spare"))
        self.assertEqual((row["bond_pad"], row["cob_mezzanine_pin"]), (13, 67))

    def test_board_pin_is_the_mirror_of_the_cob_pin(self):
        for row in self.pinmap.rows:
            if row["cob_mezzanine_pin"]:
                self.assertEqual(
                    row["cob_mezzanine_pin"] + row["board_mezzanine_pin"], 71, row
                )

    def test_classes_come_from_the_table_and_flag_the_retyped_pads(self):
        self.assertEqual(self.by_net["SPI_SCLK"]["voltage_class"], "digital")
        self.assertEqual(self.by_net["F1"]["voltage_class"], "low_current_sense")
        self.assertEqual(self.by_net["VPP"]["flags"], "high_voltage")
        self.assertEqual(self.by_net["F1"]["flags"], "low_current_sense")

    def test_report_names_the_shared_grounds_and_confirms_no_signal(self):
        report = self.pinmap.report
        self.assertIn("74 bond pads", report)
        self.assertIn("70 mezzanine pins", report)
        self.assertIn(", ".join(map(str, GROUND_BOND_PADS)), report)
        self.assertIn(", ".join(map(str, COB_GND_PINS)), report)
        self.assertIn("none carries a signal", report)


class FailureTest(unittest.TestCase):
    def test_signal_pad_without_a_mezzanine_pin_fails(self):
        netlist = replace_line(
            read_text(NETLIST),
            "327/PAD_0           U101  -8",
            "327/OPEN            U101  -8          A04X+067002Y-031953X0079Y0260R090S1\n",
        )
        with self.assertRaisesRegex(
            board_pinmap.PinmapError,
            r"bond pad 1 \(clk_pad, /PAD_0\) has no mezzanine pin",
        ):
            compose(netlist=netlist)

    def test_net_on_two_mezzanine_pins_fails(self):
        netlist = replace_line(
            read_text(NETLIST),
            "327/PAD_1           U101  -7",
            "327/PAD_0           U101  -7          A04X+067002Y-031795X0079Y0260R090S1\n",
        )
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, r"/PAD_0\) is on 2 mezzanine pins"
        ):
            compose(netlist=netlist)

    def test_two_pads_on_one_pin_fails(self):
        netlist = replace_line(
            read_text(NETLIST),
            "327/PAD_1           U102  -2",
            "327/PAD_0           U102  -2          A01X+067567Y-031689X0394Y0098R090S3\n",
        )
        with self.assertRaisesRegex(
            board_pinmap.PinmapError,
            r"mezzanine pin 8 carries 2 bond pads: 1 \(/PAD_0\), 2 \(/PAD_0\)",
        ):
            compose(netlist=netlist)

    def test_pad_table_net_missing_from_the_output_fails(self):
        table = board_pinmap.read_pad_table(FIXTURE)
        truncated = [row for row in compose().rows if row["net"] != "READY"]
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, r"missing from the pin map: READY"
        ):
            board_pinmap.check_nets_covered(table.rows, truncated)

    def test_unknown_pad_table_instance_fails(self):
        table = fixture_table(("rst_n_pad", "template_instance", "rst_pad"))
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, "unknown template pad instance"
        ):
            compose(table=table)

    def test_duplicate_pad_table_instance_fails(self):
        table = fixture_table(("rst_n_pad", "template_instance", "clk_pad"))
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, "duplicate template pad instance"
        ):
            compose(table=table)

    def test_side_or_order_that_contradicts_the_ring_fails(self):
        table = fixture_table(("clk_pad", "side", "north"))
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, "contradicts the template ring"
        ):
            compose(table=table)

    def test_template_type_that_contradicts_the_ring_fails(self):
        table = fixture_table(("clk_pad", "template_type", "analog"))
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, "contradicts the template ring"
        ):
            compose(table=table)

    def test_signal_net_on_a_shared_ground_pad_fails(self):
        table = fixture_table(("dvss_pads[0]", "net", "SPI_SCLK"))
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, "shared ground bond pad .* carries a signal"
        ):
            compose(table=table)

    def test_signal_net_on_a_supply_bond_pad_fails(self):
        table = fixture_table(("dvdd_pads[0]", "net", "SPI_SCLK"))
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, "supply bond pad .* carries a signal"
        ):
            compose(table=table)

    def test_escaped_instance_names_are_accepted(self):
        table = fixture_table(("bidir[14]", "template_instance", r"bidir\[14\].pad"))
        self.assertEqual(by_net(compose(table=table))["VPP"]["bond_pad"], 20)

    def test_motherboard_symbol_that_disagrees_with_the_cob_fails(self):
        sch = read_text(MOTHERBOARDS).replace('(name "pad_0"', '(name "pad_99"')
        self.assertNotEqual(sch, read_text(MOTHERBOARDS))
        with self.assertRaisesRegex(board_pinmap.PinmapError, "motherboard symbol"):
            compose(sch=sch)

    def test_pad_table_missing_a_required_column_fails(self):
        path = write_csv([["template_instance", "owner"], ["clk_pad", "shared"]])
        with self.assertRaisesRegex(board_pinmap.PinmapError, "no net column"):
            board_pinmap.read_pad_table(path)


class PadTableGateTest(unittest.TestCase):
    """The reader requires what scripts/floorplan_docs.py requires of the same
    file: one typed row per ring position, each column under its one name."""

    def test_table_without_a_voltage_class_column_fails(self):
        header, rows = fixture_rows()
        at = header.index("voltage_class")
        header = header[:at] + header[at + 1 :]
        rows = [row[:at] + row[at + 1 :] for row in rows]
        with self.assertRaisesRegex(board_pinmap.PinmapError, "no voltage_class column"):
            compose(table=write_table([header, *rows]))

    def test_ring_position_without_a_row_fails(self):
        with self.assertRaisesRegex(
            board_pinmap.PinmapError, r"no row for template pad\(s\) bidir\[14\]"
        ):
            compose(table=fixture_table(drop=("bidir[14]",)))

    def test_class_spelled_another_way_fails(self):
        with self.assertRaisesRegex(
            board_pinmap.PinmapError,
            r"voltage_class 'hv' is not one of \['analog', 'digital', 'ground', "
            r"'high_voltage', 'low_current_sense', 'supply'\]",
        ):
            compose(table=fixture_table(("bidir[14]", "voltage_class", "hv")))

    def test_a_column_under_another_name_is_refused(self):
        header, rows = fixture_rows()
        for name, alias in (("template_instance", "pad"), ("voltage_class", "class")):
            with self.subTest(column=name):
                renamed = [alias if column == name else column for column in header]
                with self.assertRaisesRegex(
                    board_pinmap.PinmapError, f"no {name} column"
                ):
                    board_pinmap.read_pad_table(write_csv([renamed, *rows]))


class HandlingFlagsTest(unittest.TestCase):
    def test_voltage_class_from_the_pad_table_sets_handling_flags(self):
        table = fixture_table(
            ("bidir[14]", "direction", "power"),
            ("analog[0]", "direction", "passive"),
            ("bidir[2]", "direction", "bidirectional"),
            add_column="direction",
        )
        pinmap = compose(table=table)
        rows = by_net(pinmap)
        self.assertEqual(
            (rows["VPP"]["flags"], rows["VPP"]["direction"]), ("high_voltage", "power")
        )
        self.assertEqual(
            (rows["F1"]["flags"], rows["F1"]["direction"]),
            ("low_current_sense", "passive"),
        )
        self.assertEqual(
            (rows["SPI_SCLK"]["flags"], rows["SPI_SCLK"]["voltage_class"]),
            ("", "digital"),
        )

    def test_ground_flags_combine_with_a_class_flag(self):
        table = fixture_table(("dvss_pads[0]", "voltage_class", "high_voltage"))
        row = by_instance(compose(table=table))["dvss_pads[0]"]
        self.assertEqual(row["flags"], "shared_ground;high_voltage")


class GeneratedFilesTest(unittest.TestCase):
    def test_committed_csv_is_current_for_the_pad_table(self):
        pinmap = board_pinmap.generate(PAD_TABLE)
        self.assertEqual(
            board_pinmap.render_csv(pinmap),
            read_text(COMMITTED),
            "docs/board/pinmap.csv is stale; run python3 scripts/board_pinmap.py --write",
        )

    def test_csv_note_records_the_pins_before_the_header(self):
        text = board_pinmap.render_csv(board_pinmap.generate(FIXTURE))
        lines = text.splitlines()
        self.assertIn(board_pinmap.UPSTREAM_COMMIT, text)
        first_row = next(i for i, line in enumerate(lines) if not line.startswith("#"))
        self.assertEqual(lines[first_row].split(","), COLUMNS)
        self.assertTrue(all(line.startswith("# ") for line in lines[:first_row]))

    def test_read_pinmap_returns_the_rows_on_a_board_mezzanine_pin(self):
        rows = board_pinmap.read_pinmap(COMMITTED)
        pins = [row["board_mezzanine_pin"] for row in rows]
        self.assertEqual(len(rows), 64)
        self.assertEqual(sorted(pins), sorted(set(range(1, 71)) - set(BOARD_GND_PINS)))
        self.assertTrue(all(isinstance(pin, int) for pin in pins))
        self.assertTrue(all(row["cob_net"] != "GND" for row in rows))

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--pads", str(PAD_TABLE), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_cli_check_mode_passes_on_the_committed_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pinmap.csv"
            shutil.copy(COMMITTED, out)
            proc = self.run_cli("--output", str(out))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("none carries a signal", proc.stdout)

    def test_cli_check_mode_fails_on_a_stale_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pinmap.csv"
            out.write_text(read_text(COMMITTED) + "stale\n", encoding="utf-8")
            proc = self.run_cli("--output", str(out))
            self.assertEqual(proc.returncode, 1)
            self.assertIn("stale", proc.stdout + proc.stderr)

    def test_cli_write_mode_reproduces_the_committed_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pinmap.csv"
            proc = self.run_cli("--output", str(out), "--write")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(read_text(out), read_text(COMMITTED))


if __name__ == "__main__":
    unittest.main()
