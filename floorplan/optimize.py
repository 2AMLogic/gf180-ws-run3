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
import csv, itertools, sys, pathlib

CORE_MM2 = 12.917
FILL = 0.85
SIGNAL_PADS = 56

def load(path):
    rows = list(csv.DictReader(open(path)))
    for r in rows:
        r["area"] = float(r["area_mm2"]); r["pads"] = int(r["ring_pads"])
        r["value"] = (int(r["decides"]) + int(r["novel"]) + int(r["power"])) * float(r["ready"])
        r["req"] = [x for x in r["requires"].split(";") if x]
    return rows

def solve(rows, area_cap, pad_cap):
    best = (-1, None)
    ids = [r["id"] for r in rows]; by = {r["id"]: r for r in rows}
    for mask in range(1 << len(rows)):
        sel = {ids[i] for i in range(len(rows)) if mask >> i & 1}
        if any(q not in sel for s in sel for q in by[s]["req"]): continue
        a = sum(by[s]["area"] for s in sel); p = sum(by[s]["pads"] for s in sel)
        if a > area_cap or p > pad_cap: continue
        v = sum(by[s]["value"] for s in sel)
        if v > best[0] or (v == best[0] and a < best[2]): best = (v, sel, a, p)
    return best

if __name__ == "__main__":
    here = pathlib.Path(__file__).parent
    rows = load(here / "experiments.csv")
    cap = float(sys.argv[1]) if len(sys.argv) > 1 else CORE_MM2 * FILL
    v, sel, a, p = solve(rows, cap, SIGNAL_PADS)
    print(f"area budget {cap:.2f} mm2, pads {SIGNAL_PADS}: value {v:.2f}, area {a:.2f}, pads {p}")
    for r in sorted(rows, key=lambda r: -r["value"] / r["area"]):
        mark = "IN " if r["id"] in sel else "out"
        print(f"  {mark} {r['id']:10} {r['area']:5.2f} mm2  value {r['value']:4.1f}  per mm2 {r['value']/r['area']:6.1f}")
