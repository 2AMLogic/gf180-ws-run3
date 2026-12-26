# SPDX-License-Identifier: Apache-2.0
"""LEF 5.7 antenna-attribute extractor shared by the macro staging scripts.

`extract_pin_antenna_lines` computes the per-layer antenna attributes (gate area, diffusion area,
metal side area, via cut area) of a macro's digital pins from its GDS. It is used by
`ip/cryo_char_block/script/stage_cryo_char_block.py` and
`ip/rf_char_block/script/stage_rf_char_block.py`.
"""

from __future__ import annotations

import re

import klayout.db as db


def extract_pin_antenna_lines(
    ly: db.Layout, top: db.Cell, pin_blocks: list[tuple[str, str]], active_pins: set[str]
) -> dict[str, list[str]]:
    """Extract foundry-rule-exact per-layer LEF 5.7 antenna attributes from GDS for active digital pins."""
    dbu = ly.dbu

    def reg(layer: int, dt: int) -> db.Region:
        li = ly.find_layer(layer, dt)
        return db.Region() if (li is None or li < 0) else db.Region(top.begin_shapes_rec(li)).merged()

    comp, nwell = reg(22, 0), reg(21, 0)
    poly2, nplus, pplus, res_mk, contact = reg(30, 0), reg(32, 0), reg(31, 0), reg(110, 5), reg(33, 0)
    metals = {1: reg(34, 0), 2: reg(36, 0), 3: reg(42, 0), 4: reg(46, 0), 5: reg(81, 0)}
    vias = {1: reg(35, 0), 2: reg(38, 0), 3: reg(40, 0), 4: reg(41, 0)}

    tgate = (poly2 & comp) - res_mk
    n_diode = ((comp & nplus) - poly2) - nwell
    p_diode = ((comp & pplus) - poly2) & nwell

    def trace_level(seed_reg: db.Region, seed_lvl: int, max_lvl: int) -> tuple[float, float, float, float]:
        cur_m = {lvl: db.Region() for lvl in range(1, 6)}
        cur_v = {lvl: db.Region() for lvl in range(1, 5)}
        cur_con = db.Region()
        cur_poly = db.Region()
        cur_m[seed_lvl] = metals[seed_lvl].interacting(seed_reg)
        changed = True
        while changed:
            changed = False
            for lo in range(1, max_lvl):
                hi = lo + 1
                if not cur_m[lo].is_empty():
                    vh = vias[lo].interacting(cur_m[lo])
                    if vh.count() > cur_v[lo].count():
                        cur_v[lo] = vh
                        changed = True
                    mh = metals[hi].interacting(cur_v[lo])
                    if mh.count() > cur_m[hi].count():
                        cur_m[hi] = (cur_m[hi] + mh).merged()
                        changed = True
                if not cur_m[hi].is_empty():
                    vh = vias[lo].interacting(cur_m[hi])
                    if vh.count() > cur_v[lo].count():
                        cur_v[lo] = vh
                        changed = True
                    ml = metals[lo].interacting(cur_v[lo])
                    if ml.count() > cur_m[lo].count():
                        cur_m[lo] = (cur_m[lo] + ml).merged()
                        changed = True
            if not cur_m[1].is_empty():
                ch = contact.interacting(cur_m[1])
                if ch.count() > cur_con.count():
                    cur_con = ch
                    changed = True
                ph = poly2.interacting(cur_con)
                if ph.count() > cur_poly.count():
                    cur_poly = (cur_poly + ph).merged()
                    changed = True
                ch2 = contact.interacting(cur_poly)
                if ch2.count() > cur_con.count():
                    cur_con = ch2
                    m1h = metals[1].interacting(cur_con)
                    if m1h.count() > cur_m[1].count():
                        cur_m[1] = (cur_m[1] + m1h).merged()
                    changed = True
        g_area = tgate.interacting(cur_poly).area() * (dbu ** 2)
        d_area = (n_diode.interacting(cur_con).area() + p_diode.interacting(cur_con).area()) * (dbu ** 2)
        thick = 1.19 if max_lvl == 5 else 0.54
        m_side = sum(p.perimeter() for p in cur_m[max_lvl].each()) * dbu * thick
        v_cut = (vias[max_lvl].interacting(cur_m[max_lvl]).area() * (dbu ** 2)) if max_lvl in vias else 0.0
        return g_area, d_area, m_side, v_cut

    out: dict[str, list[str]] = {}
    for block_text, pname in pin_blocks:
        if pname not in active_pins:
            continue
        lm = re.search(r"LAYER\s+Metal(\d)", block_text)
        rm = re.search(r"RECT\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", block_text)
        if not lm or not rm:
            raise RuntimeError(f"Could not parse Metal layer/RECT for pin {pname}")
        p_lvl = int(lm.group(1))
        x0, y0, x1, y1 = (round(float(v) / dbu) for v in rm.groups())
        seed = db.Region(db.Box(x0, y0, x1, y1))

        lines: list[str] = []
        prev_g = 0.0
        prev_d = 0.0
        for lvl in range(p_lvl, 6):
            ga, da, m_side, v_cut = trace_level(seed, p_lvl, lvl)
            if m_side > 1e-6:
                lines.append(f"    ANTENNAPARTIALMETALSIDEAREA {m_side:.6f} LAYER Metal{lvl} ;")
            if v_cut > 1e-6:
                lines.append(f"    ANTENNAPARTIALCUTAREA {v_cut:.6f} LAYER Via{lvl} ;")
            if ga > 1e-6 and abs(ga - prev_g) > 1e-6:
                lines.append(f"    ANTENNAGATEAREA {ga:.6f} LAYER Metal{lvl} ;")
                prev_g = ga
            if da > 1e-6 and abs(da - prev_d) > 1e-6:
                lines.append(f"    ANTENNADIFFAREA {da:.6f} LAYER Metal{lvl} ;")
                prev_d = da
        out[pname] = lines
    return out
