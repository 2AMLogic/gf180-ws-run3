# SPDX-License-Identifier: Apache-2.0
"""Unit tests for scripts/build_3d_viewer.py glTF 2.0 (.glb) & Three.js 3D browsers."""

from __future__ import annotations

import base64
import csv
import gzip
import json
from html import unescape
from itertools import combinations, product
import math
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_3d_viewer as b3d
from kicad_sexp import SexpError  # noqa: E402


def parse_glb_container(glb_bytes: bytes) -> tuple[dict, bytes]:
    """Validate binary glTF 2.0 header/chunks and return (gltf_json, bin_chunk)."""
    assert len(glb_bytes) >= 28
    magic, version, total_len = struct.unpack_from("<III", glb_bytes, 0)
    assert magic == 0x46546C67, f"Bad glTF magic: {magic:#x}"
    assert version == 2, f"Unexpected glTF version: {version}"
    assert total_len == len(glb_bytes), f"Length mismatch: {total_len} != {len(glb_bytes)}"

    j_len, j_type = struct.unpack_from("<II", glb_bytes, 12)
    assert j_type == 0x4E4F534A, f"Expected JSON chunk, got {j_type:#x}"
    assert j_len % 4 == 0
    gltf = json.loads(glb_bytes[20 : 20 + j_len].decode("utf-8"))

    b_off = 20 + j_len
    b_len, b_type = struct.unpack_from("<II", glb_bytes, b_off)
    assert b_type == 0x004E4942, f"Expected BIN chunk, got {b_type:#x}"
    assert b_len % 4 == 0
    assert b_off + 8 + b_len == total_len
    return gltf, glb_bytes[b_off + 8 : b_off + 8 + b_len]


class TestBuild3DViewer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.out_dir = Path(cls._tmpdir.name)
        cls.written = b3d.build_all(cls.out_dir, include_offline=True, quiet=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_all_expected_outputs_exist(self) -> None:
        expected = {
            "mated.glb",
            "silicon_cob.glb",
            "board.glb",
            "cal_cob.glb",
            "smu_triax.glb",
            "bulkhead.glb",
            "three_viewer_deps.min.js",
            "LICENSE-three.txt",
            "index.html",
            "mated-3d-viewer.html",
            "silicon-cob-3d-viewer.html",
            "test-pcb-3d-viewer.html",
            "cal-cob-3d-viewer.html",
            "smu-triax-3d-viewer.html",
            "bulkhead-plate-3d-viewer.html",
        }
        self.assertEqual(set(self.written.keys()), expected)
        self.assertTrue((self.out_dir / ".nojekyll").is_file())
        for name, path in self.written.items():
            self.assertTrue(path.is_file(), f"Missing {name}")
            self.assertGreater(path.stat().st_size, 1024, f"Unexpectedly empty {name}")

    def test_gltf2_binary_schema_and_accessors(self) -> None:
        for glb_name in ("mated.glb", "silicon_cob.glb", "board.glb", "cal_cob.glb", "smu_triax.glb", "bulkhead.glb"):
            with self.subTest(glb=glb_name):
                raw = self.written[glb_name].read_bytes()
                gltf, bin_buf = parse_glb_container(raw)
                self.assertEqual(gltf["asset"]["version"], "2.0")
                self.assertEqual(gltf["buffers"][0]["byteLength"], len(bin_buf))
                self.assertGreater(len(gltf["meshes"]), 0)
                self.assertGreater(len(gltf["materials"]), 0)

                for bv in gltf["bufferViews"]:
                    self.assertEqual(bv["byteOffset"] % 4, 0)
                    self.assertLessEqual(bv["byteOffset"] + bv["byteLength"], len(bin_buf))

                for mesh in gltf["meshes"]:
                    for prim in mesh["primitives"]:
                        pos_acc = gltf["accessors"][prim["attributes"]["POSITION"]]
                        nrm_acc = gltf["accessors"][prim["attributes"]["NORMAL"]]
                        idx_acc = gltf["accessors"][prim["indices"]]
                        self.assertEqual(pos_acc["count"], nrm_acc["count"])
                        self.assertGreater(pos_acc["count"], 0)
                        self.assertEqual(len(pos_acc["min"]), 3)
                        self.assertEqual(len(pos_acc["max"]), 3)
                        for lo, hi in zip(pos_acc["min"], pos_acc["max"]):
                            self.assertLessEqual(lo, hi)
                        # Verify exact float32 POSITION bounds match packed buffer (Khronos gltf-validator invariant)
                        pos_bv = gltf["bufferViews"][pos_acc["bufferView"]]
                        off = pos_bv["byteOffset"]
                        f32_vals = struct.unpack_from(f"<{pos_acc['count'] * 3}f", bin_buf, off)
                        self.assertEqual(pos_acc["min"], [min(f32_vals[0::3]), min(f32_vals[1::3]), min(f32_vals[2::3])])
                        self.assertEqual(pos_acc["max"], [max(f32_vals[0::3]), max(f32_vals[1::3]), max(f32_vals[2::3])])
                        self.assertEqual(idx_acc["count"] % 3, 0)

    def test_mated_assembly_exact_4mm_j1_alignment(self) -> None:
        gltf, _ = parse_glb_container(self.written["mated.glb"].read_bytes())
        nodes = gltf["nodes"]

        board_j1 = next(
            n for n in nodes if n["name"] == "comp_J1" and n.get("extras", {}).get("board") == "board"
        )
        cal_j1 = next(
            n for n in nodes if n["name"] == "comp_J1" and n.get("extras", {}).get("board") == "cal_cob"
        )
        mated_grp = next(n for n in nodes if n["name"] == "mated_cal_cob")

        self.assertEqual(board_j1["extras"]["lcsc"], "C19089322")
        self.assertIn("4.0-02", board_j1["extras"]["pkg"])
        self.assertEqual(cal_j1["extras"]["lcsc"], "C19089236")
        self.assertEqual(cal_j1["extras"]["side"], "F.Cu")

        # Verify Khronos glTF 2.0 meter scale: 240 x 180 mm board substrate spans [-0.120..+0.120] x [-0.090..+0.090] m
        board_sub = next(
            n for n in nodes if n["name"] == "board_layer_substrate"
        )
        sub_mesh = gltf["meshes"][board_sub["mesh"]]
        sub_xs = [gltf["accessors"][p["attributes"]["POSITION"]]["max"][0] for p in sub_mesh["primitives"]]
        sub_zs = [gltf["accessors"][p["attributes"]["POSITION"]]["max"][2] for p in sub_mesh["primitives"]]
        self.assertAlmostEqual(max(sub_xs), 0.120, places=5)
        self.assertAlmostEqual(max(sub_zs), 0.090, places=5)

        # Verify Rz_gltf(180 deg) = [0, 0, 1, 0] maps cal_cob J1 directly onto board J1 + 0.0040 m (4.00 mm) Y
        self.assertEqual(mated_grp["rotation"], [0.0, 0.0, 1.0, 0.0])
        tx, ty, tz = mated_grp["translation"]
        cx, cy, cz = cal_j1["translation"]
        wx, wy, wz = tx - cx, ty - cy, tz + cz

        bx, by, bz = board_j1["translation"]
        self.assertAlmostEqual(wx, bx, places=6)
        self.assertAlmostEqual(wz, bz, places=6)
        self.assertAlmostEqual(wy - by, 0.0040, places=6)

        # Verify all 18 Non-BGA CRF03-1A relays K1..K18 sit on F.Cu (3.60 mm nominal height -> +0.40 mm nominal
        # downward air gap over board F.Cu at the 4.00 mm J1 stack), while all other downward-facing F.Cu parts
        # clear board F.Cu by >= 0.0028 m (2.80 mm)!
        for k_idx in range(1, 19):
            k_node = next(
                n for n in nodes if n["name"] == f"comp_K{k_idx}" and n.get("extras", {}).get("board") == "cal_cob"
            )
            self.assertEqual(k_node["extras"]["side"], "F.Cu")
            k_mesh = gltf["meshes"][k_node["mesh"]]
            max_local_y = max(gltf["accessors"][p["attributes"]["POSITION"]]["max"][1] for p in k_mesh["primitives"])
            self.assertAlmostEqual(max_local_y, 0.0036, places=6)
            min_world_y = ty - (k_node["translation"][1] + max_local_y)
            self.assertAlmostEqual(min_world_y - by, 0.0004, places=6)

        for comp_node in nodes:
            ex = comp_node.get("extras", {})
            if ex.get("board") != "cal_cob" or ex.get("kind") != "component" or ex.get("ref") == "J1":
                continue
            if ex.get("side") != "F.Cu":
                self.assertEqual(ex.get("ref"), "J2")
                continue
            c_mesh = gltf["meshes"][comp_node["mesh"]]
            max_local_y = max(gltf["accessors"][p["attributes"]["POSITION"]]["max"][1] for p in c_mesh["primitives"])
            min_world_y = ty - (comp_node["translation"][1] + max_local_y)
            req_gap_m = 0.0004 if ex.get("ref", "").startswith("K") else 0.0028
            self.assertGreaterEqual(
                min_world_y - by,
                req_gap_m - 1e-6,
                f"Downward-facing {ex.get('ref')} has insufficient Z gap {(min_world_y - by) * 1000.0:.2f} mm",
            )

        # Verify cal_cob J2 THT SWD header sits on upward-facing B.Cu (+0.0064 m = +6.40 mm)
        cal_j2 = next(
            n for n in nodes if n["name"] == "comp_J2" and n.get("extras", {}).get("board") == "cal_cob"
        )
        self.assertEqual(cal_j2["extras"]["side"], "B.Cu")
        qx, qy, qz, qw = cal_j2["rotation"]
        self.assertAlmostEqual(1 - 2 * (qx**2 + qz**2), -1.0)
        self.assertAlmostEqual(qy, 0.0)
        self.assertAlmostEqual(qw, 0.0)
        j2_seating_y = ty - cal_j2["translation"][1]
        self.assertAlmostEqual(j2_seating_y, 0.0064, places=6)
        j2_mesh = gltf["meshes"][cal_j2["mesh"]]
        pin_tip_local_y = min(
            gltf["accessors"][p["attributes"]["POSITION"]]["min"][1] for p in j2_mesh["primitives"]
        )
        nominal_gap = j2_seating_y + pin_tip_local_y - by
        self.assertAlmostEqual(nominal_gap, 0.00260, places=6)
        self.assertAlmostEqual(nominal_gap - 0.00015, 0.00245, places=6)

    def test_cal_cob_same_side_relay_body_clearance(self) -> None:
        gltf, _ = parse_glb_container(self.written["cal_cob.glb"].read_bytes())
        boxes = {}
        for node in gltf["nodes"]:
            extras = node.get("extras", {})
            ref = extras.get("ref", "")
            if not re.fullmatch(r"K\d+", ref):
                continue
            self.assertEqual(extras["side"], "F.Cu")
            qx, qy, qz, qw = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
            self.assertAlmostEqual(qx, 0.0)
            self.assertAlmostEqual(qz, 0.0)
            prims = gltf["meshes"][node["mesh"]]["primitives"]
            bounds = [gltf["accessors"][p["attributes"]["POSITION"]] for p in prims]
            tx, _, tz = node["translation"]
            # Pure Y-axis rotation (0, qy, 0, qw): x' = (1 - 2*qy^2)*x + 2*qw*qy*z, z' = -2*qw*qy*x + (1 - 2*qy^2)*z
            c_y = 1.0 - 2.0 * (qy ** 2)
            s_y = 2.0 * qw * qy
            corners = [
                (tx + c_y * x + s_y * z, tz - s_y * x + c_y * z)
                for b in bounds
                for x, z in product((b["min"][0], b["max"][0]), (b["min"][2], b["max"][2]))
            ]
            xs, zs = zip(*corners)
            boxes[ref] = (min(xs), max(xs), min(zs), max(zs))

        self.assertEqual(boxes.keys(), {f"K{i}" for i in range(1, 19)})
        for (left, a), (right, b) in combinations(boxes.items(), 2):
            clearance_m = max(a[0] - b[1], b[0] - a[1], a[2] - b[3], b[2] - a[3])
            self.assertGreaterEqual(clearance_m, 0.00160 - 1e-6, f"{left}/{right} body gap")

    def test_board_dnp_smu_enclosure_and_bulkhead_nodes(self) -> None:
        board_gltf, _ = parse_glb_container(self.written["board.glb"].read_bytes())
        dnp_grp = next(n for n in board_gltf["nodes"] if n["name"] == "layer_dnp")
        self.assertTrue(dnp_grp["extras"].get("defaultHidden"))
        self.assertEqual(len(dnp_grp["children"]), 14)
        j18 = next(n for n in board_gltf["nodes"] if n["name"] == "comp_J18")
        self.assertIn("USB_A", j18["extras"]["pkg"])

        smu_gltf, _ = parse_glb_container(self.written["smu_triax.glb"].read_bytes())
        enc_names = {n["name"] for n in smu_gltf["nodes"] if "enclosurePart" in n.get("extras", {})}
        self.assertEqual(enc_names, set())
        smu_comps = {
            n["name"]
            for n in smu_gltf["nodes"]
            if n.get("extras", {}).get("kind") == "component"
        }
        self.assertEqual(smu_comps, {"comp_J1", "comp_J2", "comp_J3", "comp_J4", "comp_J5"})

        bh_gltf, _ = parse_glb_container(self.written["bulkhead.glb"].read_bytes())
        bh_comps = [n for n in bh_gltf["nodes"] if n.get("extras", {}).get("kind") == "component"]
        self.assertEqual(len(bh_comps), 5)
        self.assertTrue(any(n["name"] == "fit_check_coupon" for n in bh_gltf["nodes"]))

    def assert_wirebond_pad_landings(self, gltf: dict, buf: bytes, wirebond_group: dict) -> None:
        pcb = b3d.load_pcb(b3d.UPSTREAM_COB_PCB)
        outline = next(
            rect for rect in b3d._find_children(pcb, "gr_rect")
            if b3d._find_child(rect, "layer") == ["layer", "Edge.Cuts"]
        )
        x0, y0 = map(float, b3d._find_child(outline, "start")[1:])
        x1, y1 = map(float, b3d._find_child(outline, "end")[1:])
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        footprint = next(
            fp for fp in b3d._find_children(pcb, "footprint")
            if any(prop[:3] == ["property", "Reference", "U102"] for prop in b3d._find_children(fp, "property"))
        )
        fx, fy, fp_angle = map(float, b3d._find_child(footprint, "at")[1:])
        fcos, fsin = math.cos(math.radians(fp_angle)), math.sin(math.radians(fp_angle))
        pads = {pad[1]: pad for pad in b3d._find_children(footprint, "pad")}
        with b3d.PINMAP_CSV.open(encoding="utf-8", newline="") as pinmap_file:
            rows = csv.DictReader(line for line in pinmap_file if not line.startswith("#"))
            pinmap = {int(row["bond_pad"]): row for row in rows}

        wires = [gltf["nodes"][idx] for idx in wirebond_group["children"]]
        self.assertEqual(len(wires), 74)
        self.assertEqual({wire["extras"]["ref"] for wire in wires}, {f"WB{i:02d}" for i in range(1, 75)})
        for wire in wires:
            ref = wire["extras"]["ref"]
            with self.subTest(group=wirebond_group["name"], wirebond=ref):
                number = int(ref[2:])
                pad = pads[str(number)]
                row = pinmap[number]
                self.assertEqual(b3d._find_child(pad, "net")[-1].casefold(), row["cob_net"].casefold())
                self.assertEqual(wire["extras"]["value"], f"{row['net'] or row['cob_net']} ({row['die_pad']})")

                primitive = gltf["meshes"][wire["mesh"]]["primitives"][0]
                accessor = gltf["accessors"][primitive["attributes"]["POSITION"]]
                view = gltf["bufferViews"][accessor["bufferView"]]
                offset = view["byteOffset"] + accessor.get("byteOffset", 0)
                vertices = struct.iter_unpack("<3f", buf[offset : offset + 12 * accessor["count"]])
                # The PCB-side wedge disk lies at Y = 0.833 mm in the local COB mesh.
                wedge = [
                    (x / b3d.MM_TO_M, z / b3d.MM_TO_M) for x, y, z in vertices
                    if math.isclose(y, 0.000833, abs_tol=1e-8)
                ]
                self.assertTrue(wedge, "Missing PCB-side wedge bond")
                wx = cx + sum(x for x, _ in wedge) / len(wedge)
                wy = cy + sum(z for _, z in wedge) / len(wedge)

                # Transform the wedge center into the numbered KiCad pad's local rectangle.
                pad_at = b3d._find_child(pad, "at")
                lx, ly = map(float, pad_at[1:3])
                dx = wx - (fx + lx * fcos + ly * fsin)
                dy = wy - (fy - lx * fsin + ly * fcos)
                angle = math.radians(float(pad_at[3]) if len(pad_at) > 3 else fp_angle)
                width, height = map(float, b3d._find_child(pad, "size")[1:])
                self.assertLessEqual(abs(dx * math.cos(angle) - dy * math.sin(angle)), width / 2)
                self.assertLessEqual(abs(dx * math.sin(angle) + dy * math.cos(angle)), height / 2)

    def test_silicon_cob_die_74_wirebonds_and_mated_j1_alignment(self) -> None:
        cob_gltf, cob_bin = parse_glb_container(self.written["silicon_cob.glb"].read_bytes())
        nodes = cob_gltf["nodes"]

        # 1. Embedded Release A.5 PNG texture + UV-mapped silicon die surface
        self.assertEqual(len(cob_gltf.get("images", [])), 1)
        self.assertEqual(cob_gltf["images"][0]["mimeType"], "image/png")
        img_bv = cob_gltf["bufferViews"][cob_gltf["images"][0]["bufferView"]]
        self.assertNotIn("target", img_bv)
        png_hdr = cob_bin[img_bv["byteOffset"] : img_bv["byteOffset"] + 8]
        self.assertEqual(png_hdr, b"\x89PNG\r\n\x1a\n")

        # 14.0 x 16.0 mm Run 2 1x1 COB substrate outline
        cob_sub = next(n for n in nodes if n["name"] == "layer_substrate")
        sub_mesh = cob_gltf["meshes"][cob_sub["mesh"]]
        self.assertAlmostEqual(
            max(cob_gltf["accessors"][p["attributes"]["POSITION"]]["max"][0] for p in sub_mesh["primitives"]),
            0.007,
            places=5,
        )
        self.assertAlmostEqual(
            max(cob_gltf["accessors"][p["attributes"]["POSITION"]]["max"][2] for p in sub_mesh["primitives"]),
            0.008,
            places=5,
        )

        # 74 gold Ø25 µm wirebonds (WB01..WB74), 8x 0201 1µF B.Cu decoupling caps, U101 70DP plug, and glob-top dome
        wb_grp = next(n for n in nodes if n["name"] == "layer_wirebonds")
        self.assert_wirebond_pad_landings(cob_gltf, cob_bin, wb_grp)
        cap_refs = {
            n["extras"]["ref"]
            for n in nodes
            if n.get("extras", {}).get("pkg") == "C_0201_0603Metric"
        }
        self.assertEqual(len(cap_refs), 8)
        u101 = next(n for n in nodes if n["name"] == "comp_U101")
        self.assertEqual(u101["extras"]["side"], "B.Cu")
        self.assertEqual(u101["extras"]["lcsc"], "C19089236")
        self.assertTrue(any(n["name"] == "globtop_dome" for n in nodes))

        # 2. Verify right-side-up Ry(270 deg) mating alignment of mated_silicon_cob U101 onto board J1 at 4.00 mm stack
        mated_gltf, mated_bin = parse_glb_container(self.written["mated.glb"].read_bytes())
        m_nodes = mated_gltf["nodes"]
        board_j1 = next(
            n for n in m_nodes if n["name"] == "comp_J1" and n.get("extras", {}).get("board") == "board"
        )
        m_cob_grp = next(n for n in m_nodes if n["name"] == "mated_silicon_cob")
        m_wb_grp = next(
            m_nodes[idx] for idx in m_cob_grp["children"]
            if m_nodes[idx].get("extras", {}).get("layerRole") == "layer_wirebonds"
        )
        self.assert_wirebond_pad_landings(mated_gltf, mated_bin, m_wb_grp)
        m_u101 = next(
            n for n in m_nodes if n["name"] == "comp_U101" and n.get("extras", {}).get("board") == "silicon_cob"
        )
        tx, ty, tz = m_cob_grp["translation"]
        ux, uy, uz = m_u101["translation"]
        # Ry(-90 deg) maps (ux, uy, uz) -> (-uz, +uy, +ux)
        wx, wy, wz = tx - uz, ty + uy, tz + ux
        bx, by, bz = board_j1["translation"]
        self.assertAlmostEqual(wx, bx, places=6)
        self.assertAlmostEqual(wz, bz, places=6)
        self.assertAlmostEqual(wy - by, 0.0040, places=6)

    def test_index_and_offline_html_airgapped_bundle_and_race_guard(self) -> None:
        index_html = self.written["index.html"].read_text(encoding="utf-8")
        self.assertIn('src="vendor/three_viewer_deps.min.js"', index_html)
        self.assertNotIn("cdn.jsdelivr.net", index_html)
        self.assertIn("logarithmicDepthBuffer: true", index_html)
        self.assertIn("const reqId = ++activeLoadSeq;", index_html)
        self.assertIn("if (reqId !== activeLoadSeq) return;", index_html)

        # Mobile layout: scrolling tab bar, collapsible control sheet, touch-safe picking
        self.assertIn("viewport-fit=cover", index_html)
        self.assertIn(f"@media {b3d.MOBILE_MEDIA_QUERY} {{", index_html)
        self.assertIn(f'window.matchMedia("{b3d.MOBILE_MEDIA_QUERY}")', index_html)
        for needle in ('id="sheet-handle"', 'id="panel-fab"', 'id="sel-toast"', "fitCamForAspect(", "multiTouchGesture"):
            self.assertIn(needle, index_html)

        vendored_js = self.written["three_viewer_deps.min.js"].read_bytes()
        self.assertIn(b"__THREE_VIEWER_DEPS__", vendored_js)
        page_license = self.out_dir / "vendor" / "LICENSE-three.txt"
        self.assertEqual(page_license.read_bytes(), b3d.VENDOR_THREE_LICENSE.read_bytes())
        self.assertIn("Permission is hereby granted", page_license.read_text(encoding="utf-8"))

        for model_meta in b3d.MODEL_CATALOG:
            self.assertIn(model_meta["glb"], index_html)
            slug = model_meta["offline_slug"]
            html_text = self.written[f"{slug}.html"].read_text(encoding="utf-8")
            # Zero external CDN script/importmap dependencies in offline HTML
            self.assertNotIn("cdn.jsdelivr.net", html_text)
            self.assertNotIn('type="importmap"', html_text)

            notice = re.search(r'<template id="three-license"><pre>(.*?)</pre></template>', html_text, re.S)
            self.assertIsNotNone(notice, f"Missing embedded Three.js license in {slug}.html")
            self.assertEqual(unescape(notice.group(1)), page_license.read_text(encoding="utf-8"))

            m_three = re.search(
                r'<script id="embedded-three-gz" type="application/gzip-base64">([A-Za-z0-9+/=]+)</script>',
                html_text,
            )
            self.assertIsNotNone(m_three, f"Missing embedded Three.js payload in {slug}.html")
            self.assertEqual(gzip.decompress(base64.b64decode(m_three.group(1))), vendored_js)

            m = re.search(
                r'<script id="embedded-glb-gz" type="application/gzip-base64">([A-Za-z0-9+/=]+)</script>',
                html_text,
            )
            self.assertIsNotNone(m, f"Missing embedded gzip base64 payload in {slug}.html")
            decompressed = gzip.decompress(base64.b64decode(m.group(1)))
            raw_glb = self.written[f"{model_meta['id']}.glb"].read_bytes()
            self.assertEqual(decompressed, raw_glb)


class LoadPcbTest(unittest.TestCase):
    """The browser reads each board through scripts/kicad_sexp.py at the file boundary."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "board.kicad_pcb"

    def test_returns_the_one_kicad_pcb_root(self) -> None:
        self.path.write_text(
            '(kicad_pcb (version "9.0") (gr_text "a \\\"b\\\" c" (at 1 2)))\n', encoding="utf-8"
        )
        self.assertEqual(
            b3d.load_pcb(self.path),
            ["kicad_pcb", ["version", "9.0"], ["gr_text", 'a "b" c', ["at", "1", "2"]]],
        )

    def test_truncated_board_fails_and_the_error_names_the_input_path(self) -> None:
        for text, reason in {
            '(kicad_pcb (footprint "X" (at 1 2': "unbalanced parentheses",
            '(kicad_pcb (footprint "X (at 1 2))': "not a valid s-expression file",
        }.items():
            with self.subTest(text=text):
                self.path.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(SexpError, f"^{re.escape(str(self.path))}: {reason}$"):
                    b3d.load_pcb(self.path)

    def test_second_root_or_non_board_root_fails_and_the_error_names_the_input_path(self) -> None:
        for text in ("(kicad_pcb) (kicad_pcb)", "", '(kicad_sch (version "9.0"))', "kicad_pcb"):
            with self.subTest(text=text):
                self.path.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(
                    SexpError, f"^{re.escape(str(self.path))}: not a KiCad s-expression board$"
                ):
                    b3d.load_pcb(self.path)


if __name__ == "__main__":
    unittest.main()
