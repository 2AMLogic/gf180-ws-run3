#!/usr/bin/env python3
"""Choose the experiments for the shared die: maximize expected learning
under the area and ring-pad budgets. Exhaustive over the candidate set
(small); prerequisites are enforced. Scores are inputs in experiments.csv,
proposed and meant to be argued over; this script only does the arithmetic.

value = (decides + novel + power) * ready
  decides: 0-3, how directly the result changes a design decision someone
           guesses today
  novel:   0-3, how unavailable the data is from foundry models or public
           measurements (cryogenic, high-voltage RF and defect density score high)
  power:   0-3, whether this die's replication can answer the question
  ready:   0-1, probability the block is clean at the freeze
"""
import csv, sys, pathlib

CORE_MM2 = 12.917       # 3048 x 4238 um, librelane/slots/slot_1x1.yaml CORE_AREA
FILL = 0.85
SIGNAL_PADS = 56
SHARED_PADS = 5         # CLK, RST_N, SPI_SCLK, SPI_MOSI, SPI_MISO: always present

# Advisory only. CLAUDE.md owns the priority order (a lower item is cut before
# a higher one is shrunk) and this script does not encode it; see
# floorplan/README.md, "Choosing experiments by learning per area and pad".

def load(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["area"] = float(r["area_mm2"]); r["pads"] = int(r["ring_pads"])
        r["value"] = (int(r["decides"]) + int(r["novel"]) + int(r["power"])) * float(r["ready"])
        r["req"] = [x for x in r["requires"].split(";") if x]
    return rows

def solve(rows, area_cap, pad_cap):
    """Best (value, selected ids, area, pads); ties go to the smaller area.
    Depth-first over include/exclude with the area and pad caps pruning early;
    prerequisites are checked on each complete selection."""
    by = {r["id"]: r for r in rows}
    best = (-1, set(), 0.0, 0)
    def walk(i, sel, a, p, v):
        nonlocal best
        if i == len(rows):
            if any(q not in sel for s in sel for q in by[s]["req"]): return
            if v > best[0] or (v == best[0] and a < best[2]): best = (v, set(sel), a, p)
            return
        walk(i + 1, sel, a, p, v)
        r = rows[i]
        if a + r["area"] <= area_cap and p + r["pads"] <= pad_cap:
            sel.add(r["id"])
            walk(i + 1, sel, a + r["area"], p + r["pads"], v + r["value"])
            sel.discard(r["id"])
    walk(0, set(), 0.0, 0, 0.0)
    return best

if __name__ == "__main__":
    here = pathlib.Path(__file__).parent
    rows = load(here / "experiments.csv")
    cap = float(sys.argv[1]) if len(sys.argv) > 1 else CORE_MM2 * FILL
    v, sel, a, p = solve(rows, cap, SIGNAL_PADS - SHARED_PADS)
    print(f"area budget {cap:.2f} mm2, pads {SIGNAL_PADS - SHARED_PADS} (of {SIGNAL_PADS}, {SHARED_PADS} shared always present): value {v:.2f}, area {a:.2f}, pads {p}")
    for r in sorted(rows, key=lambda r: -r["value"] / r["area"]):
        mark = "IN " if r["id"] in sel else "out"
        print(f"  {mark} {r['id']:10} {r['area']:5.2f} mm2  value {r['value']:4.1f}  per mm2 {r['value']/r['area']:6.1f}")
