#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare the MOSFET blocks of two revisions of the gf180mcu `sm141064` card.

`docs/silicon-vs-model-analysis.md` reads its bin limits and wrapper lines from
the card at one open_pdks commit (the reference) while the die was built against
another (the die). This script hashes the MOSFET model sections, the `fets_mm`
wrappers and the five corner blocks of both, checks the values the plan quotes
against the die's card, and writes a JSON record.

The card directories are `libs.tech/ngspice` of each PDK revision. Fetch them
into a scratch PDK root, not the shared one:

    ciel enable --pdk-family gf180mcu --pdk-root <scratch> <open_pdks commit>

    python3 scripts/compare_model_cards.py \\
        --reference-dir <ref>/gf180mcuD/libs.tech/ngspice \\
        --die-dir <die>/gf180mcuD/libs.tech/ngspice \\
        --output docs/verification/model_card_comparison.json

Corner blocks are read from `sm141064.ngspice`. They load every section from the
sibling `sm141064.spice`, so sections are compared in that file. If the two files
of one revision differ, every block is compared across both and reported.

Exit status: 0 when every compared block and quoted value matches, 1 when
something differs, 2 when the input is refused (wrong file hash, or a block,
model or wrapper that is missing or matched more than once).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

REFERENCE_COMMIT = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
DIE_COMMIT = "90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"

CORNER_FILE = "sm141064.ngspice"
SECTION_FILE = "sm141064.spice"
CARD_FILES = (CORNER_FILE, SECTION_FILE)

# SHA-256 of each card file at its pinned open_pdks commit (variant gf180mcuD).
PINNED_SHA256: dict[str, dict[str, str]] = {
    REFERENCE_COMMIT: dict.fromkeys(
        CARD_FILES, "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24"),
    DIE_COMMIT: dict.fromkeys(
        CARD_FILES, "69a7ab877344a6d477fdd11440457f64e7ad88a624504a737a161da463de8bc8"),
}

CORNER_BLOCKS = ("typical", "ff", "ss", "fs", "sf")
SECTION_BLOCKS = (
    "nfet_06v0_t", "pfet_06v0_t", "nfet_06v0_nvt_t",
    *(f"{p}fet_03v3_{c}" for p in "np" for c in ("t", "f", "s", "fs", "sf")),
    "fets_mm",
)


class CardError(Exception):
    """The input cannot give a verdict."""


def parse_blocks(data: bytes) -> dict[str, list[bytes]]:
    """Map each `.lib NAME` ... `.endl` block name to all its occurrences.

    A `.lib 'file' NAME` line is a load, not a block start.
    """
    blocks: dict[str, list[bytes]] = {}
    name: str | None = None
    body: list[bytes] = []
    for line in data.splitlines(keepends=True):
        tokens = line.split()
        keyword = tokens[0].lower() if tokens else b""
        if keyword == b".lib" and len(tokens) == 2:
            if name is not None:
                raise CardError(f".lib block {name!r} is not closed before the next one")
            name, body = tokens[1].decode().lower(), [line]
        elif keyword == b".endl":
            if name is None or (len(tokens) > 1 and tokens[1].decode().lower() != name):
                raise CardError(f"unmatched {line.decode().strip()!r}")
            body.append(line)
            blocks.setdefault(name, []).append(b"".join(body))
            name = None
        elif name is not None:
            body.append(line)
    if name is not None:
        raise CardError(f".lib block {name!r} has no .endl")
    return blocks


def only_block(blocks: dict[str, list[bytes]], name: str, where: str) -> bytes:
    found = blocks.get(name, [])
    if len(found) != 1:
        raise CardError(f"{where}: .lib block {name!r} matched {len(found)} times, expected 1")
    return found[0]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_card(directory: Path, pins: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Read both card files of one revision, refusing any that fails its pin."""
    card = {}
    for filename in CARD_FILES:
        path = directory / filename
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise CardError(f"cannot read {path}: {exc.strerror}") from exc
        digest = sha256(data)
        if digest != pins[filename]:
            raise CardError(
                f"{path}: SHA-256 {digest} does not match the pinned {pins[filename]}")
        card[filename] = {"sha256": digest, "blocks": parse_blocks(data)}
    return card


def check_load_lines(block: bytes, where: str) -> None:
    loads = [t for t in (ln.split() for ln in block.decode().splitlines())
             if len(t) == 3 and t[0].lower() == ".lib"]
    if not loads:
        raise CardError(f"{where}: no .lib load lines")
    for _, target, section in loads:
        if target.strip("'\"") != SECTION_FILE:
            raise CardError(f"{where}: {section} is loaded from {target}, not {SECTION_FILE}")


def compare_blocks(cards: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Hash each compared block in both files of every revision."""
    results = []
    for name in (*CORNER_BLOCKS, *SECTION_BLOCKS):
        is_corner = name in CORNER_BLOCKS
        loaded = CORNER_FILE if is_corner else SECTION_FILE
        hashes: dict[str, dict[str, str]] = {}
        for revision, card in cards.items():
            hashes[revision] = {}
            for filename in CARD_FILES:
                where = f"{revision[:8]} {filename}"
                block = only_block(card[filename]["blocks"], name, where)
                if is_corner and filename == loaded:
                    check_load_lines(block, f"{where} .lib {name}")
                hashes[revision][filename] = sha256(block)
        distinct = {h for per_file in hashes.values() for h in per_file.values()}
        results.append({
            "block": name,
            "kind": "corner" if is_corner else "section",
            "loaded_from": loaded,
            "sha256": hashes,
            "verdict": "identical" if len(distinct) == 1 else "differs",
        })
    return results


def other_differences(cards: dict[str, dict[str, Any]]) -> list[str]:
    """Names of blocks outside the compared set that differ between revisions."""
    compared = set(CORNER_BLOCKS) | set(SECTION_BLOCKS)
    differing = set()
    for filename in CARD_FILES:
        first, second = (card[filename]["blocks"] for card in cards.values())
        differing |= {n for n in set(first) | set(second)
                      if n not in compared and first.get(n) != second.get(n)}
    return sorted(differing)


# --- Values quoted in the plan ----------------------------------------------

_ASSIGN = re.compile(r"(\w+)\s*=\s*('[^']*'|\S+)")


def models_in(block: bytes, prefix: str) -> dict[str, dict[str, str]]:
    """Parameters of every `.model <prefix>.<bin>` card in a block."""
    models: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    for line in block.decode().splitlines():
        tokens = line.split()
        if tokens and tokens[0].lower() == ".model":
            current = None
            if tokens[1].startswith(prefix + "."):
                if tokens[1] in models:
                    raise CardError(f".model {tokens[1]} matched more than once")
                current = models[tokens[1]] = {}
        elif line.startswith("+"):
            if current is not None:
                current.update((k.lower(), v) for k, v in _ASSIGN.findall(line[1:]))
        elif tokens and not tokens[0].startswith("*"):
            current = None
    if not models:
        raise CardError(f"no .model {prefix}.* card found")
    return models


def wrapper_in(block: bytes, name: str) -> tuple[dict[str, str], str]:
    """`.param` values and instantiated model of the single `.subckt <name>`."""
    found: list[list[list[str]]] = []
    inside = False
    for line in block.decode().splitlines():
        tokens = line.split()
        keyword = tokens[0].lower() if tokens else ""
        if keyword == ".subckt":
            inside = tokens[1] == name
            if inside:
                found.append([])
        elif keyword == ".ends":
            inside = False
        elif inside and tokens:
            found[-1].append(tokens)
    if len(found) != 1:
        raise CardError(f".subckt {name} matched {len(found)} times, expected 1")
    params: dict[str, str] = {}
    devices = []
    for tokens in found[0]:
        if tokens[0].lower() == ".param":
            params.update(_ASSIGN.findall(" ".join(tokens[1:])))
        elif tokens[0].lower().startswith("m"):
            devices.append(tokens[5])
    if len(devices) != 1:
        raise CardError(f".subckt {name}: expected one MOSFET, found {len(devices)}")
    return params, devices[0]


def _claim(claim: str, expected: Any, found: Any) -> dict[str, Any]:
    if isinstance(expected, float):
        ok = math.isclose(float(found), expected, rel_tol=1e-9, abs_tol=0.0)
    else:
        ok = found == expected
    return {"claim": claim, "expected": expected, "found": found, "confirmed": ok}


def check_plan_values(card: dict[str, Any]) -> list[dict[str, Any]]:
    """Check what the plan quotes from the card (§1.1, §3) against one revision."""
    blocks = card[SECTION_FILE]["blocks"]
    where = SECTION_FILE
    claims = []
    models = {
        prefix: models_in(only_block(blocks, f"{prefix}_t", where), prefix)
        for prefix in ("nfet_06v0", "pfet_06v0", "nfet_06v0_nvt")
    }
    claims.append(_claim("nfet_06v0 bins", ["nfet_06v0.0", "nfet_06v0.1"],
                         sorted(models["nfet_06v0"])))
    claims.append(_claim("pfet_06v0 bins", ["pfet_06v0.0"], sorted(models["pfet_06v0"])))
    limits = {
        "nfet_06v0.0": {"lmin": 0.70e-6, "lmax": 50.001e-6,
                        "wmin": 0.30e-6, "wmax": 100.001e-6},
        "nfet_06v0.1": {"lmin": 0.60e-6, "lmax": 0.70e-6},
        "pfet_06v0.0": {"lmin": 0.50e-6},
    }
    for model, expected in limits.items():
        params = models[model.rsplit(".", 1)[0]].get(model, {})
        for key, value in expected.items():
            if key not in params:
                raise CardError(f".model {model}: {key} not found")
            claims.append(_claim(f"{model} {key} (m)", value, float(params[key])))
    for prefix, bins in models.items():
        for model, params in sorted(bins.items()):
            for key, value in (("capmod", 2.0), ("igcmod", 0.0)):
                if key not in params:
                    raise CardError(f".model {model}: {key} not found")
                claims.append(_claim(f"{model} {key}", value, float(params[key])))

    fets_mm = only_block(blocks, "fets_mm", where)
    wrappers = {
        "n": ("nfet_06v0", {"par_vth": 0.01155, "par_l": 4e-7, "par_w": -5e-7}),
        "p": ("pfet_06v0", {"par_vth": 0.01051, "par_l": 3e-7, "par_w": -4e-7}),
    }
    for polarity, (model, expected) in wrappers.items():
        for voltage in ("05v0", "06v0"):
            name = f"{polarity}fet_{voltage}"
            params, device = wrapper_in(fets_mm, name)
            claims.append(_claim(f"{name} wraps model", model, device))
            for key, value in expected.items():
                if key not in params:
                    raise CardError(f".subckt {name}: {key} not found")
                claims.append(_claim(f"{name} {key}", value, float(params[key])))
            claims.append(_claim(
                f"{name} single-device sigma is 0.7071 x pair scale",
                "'0.7071*par_vth*1e-06/p_sqrtarea'", params.get("var_vth")))
    return claims


def compare(reference_dir: Path, die_dir: Path,
            pins: dict[str, dict[str, str]] = PINNED_SHA256) -> dict[str, Any]:
    """Build the comparison record."""
    dirs = {REFERENCE_COMMIT: reference_dir, DIE_COMMIT: die_dir}
    cards = {revision: load_card(d, pins[revision]) for revision, d in dirs.items()}
    blocks = compare_blocks(cards)
    claims = check_plan_values(cards[DIE_COMMIT])
    differing = [b["block"] for b in blocks if b["verdict"] != "identical"]
    unconfirmed = [c["claim"] for c in claims if not c["confirmed"]]
    return {
        "variant": "gf180mcuD",
        "card_directory": "libs.tech/ngspice",
        "revisions": {
            revision: {
                "role": "die" if revision == DIE_COMMIT else "reference",
                "files": {f: card[f]["sha256"] for f in CARD_FILES},
                "spice_identical_to_ngspice":
                    card[CORNER_FILE]["sha256"] == card[SECTION_FILE]["sha256"],
            }
            for revision, card in cards.items()
        },
        "blocks": blocks,
        "other_differing_blocks": other_differences(cards),
        "plan_values_at_die_revision": claims,
        "differing_blocks": differing,
        "unconfirmed_plan_values": unconfirmed,
        "verdict": "differs" if differing or unconfirmed else "identical",
    }


def main(argv: list[str] | None = None,
         pins: dict[str, dict[str, str]] = PINNED_SHA256) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reference-dir", type=Path, required=True,
                        help=f"libs.tech/ngspice at open_pdks {REFERENCE_COMMIT}")
    parser.add_argument("--die-dir", type=Path, required=True,
                        help=f"libs.tech/ngspice at open_pdks {DIE_COMMIT}")
    parser.add_argument("--output", type=Path, help="write the JSON record here")
    args = parser.parse_args(argv)
    try:
        record = compare(args.reference_dir, args.die_dir, pins)
    except CardError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    if args.output:
        args.output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"verdict: {record['verdict']}")
    for block in record["blocks"]:
        print(f"  {block['block']:<18} {block['verdict']}")
    print(f"other differing blocks: {', '.join(record['other_differing_blocks']) or 'none'}")
    for claim in record["unconfirmed_plan_values"]:
        print(f"  plan value not confirmed: {claim}")
    return 0 if record["verdict"] == "identical" else 1


if __name__ == "__main__":
    sys.exit(main())
