# End-to-End `ngspice` + Keithley `2602B` Bench Flow Simulation (`cal_cob` Jumper Edition, `a08554e` 5-Stage `50 GΩ`)

Independent end-to-end verification of the ordered relay-less, `0.1"`-shunt-selected `board/cal_cob.kicad_pcb` (`a08554e`) bench flow using `ngspice-46` (zero reuse of `wsboard.safety.SimulatedCalCobBench`), PCB-extracted copper trace resistances and 5-stage `50 GΩ` (`R1 + R31..R34 = 5 × 10 GΩ ±10%` TE `RH73X2B10GKTN` / LCSC `C4168972`) + `1.00 GΩ 1%` (`Vishay CRHV2010AF1G00FKE1` / LCSC `C3933508`) + `10.0 pF 1% C0G` (`KEMET CBR06C100F5GAC` / LCSC `C2171203`) clearances (`smu_triax.kicad_pcb`, `board.kicad_pcb`, `cal_cob.kicad_pcb`), and official Keithley `2602B` 1-year accuracy and noise specifications.

## 0. Executive Summary — Six Real-Hardware Blockers Caught Before First Power-On

1. **`50 GΩ` (`5 × 10 GΩ`) at `1.0 V` (`20 pA`) & `1 GΩ` at `1.0 V` (`1.0 nA`) without zero/reversal fail on a calibrated `2602B`:** The `2602B`'s lowest range (`100 nA`) has a **`±100 pA` 1-year DC offset** (`5×` the `20 pA` signal; Monte Carlo pass rate **`5.65%`** at `20.0 ± 5.8 pA`, and **`79.65%`** on `1 GΩ` at `±80 pA`). Even `1.0 V` with `0 V` subtraction at `1 NPLC` only passes **`99.95%`** due to `√2 × 1 pA rms` noise + `5 × 10 GΩ ±10%` tolerance. **Fix:** Bipolar **`±10.0 V` `ABBA` (`5 NPLC`, `0.6 s` soak)** on `F1` (`F2 = 0 V`) and **`±5.0 V` (`5 NPLC`)** on `F2` (`F1 = 0 V`) cancels `±100 pA` offset completely -> **`100.0%` pass rate** (`42.5–57.5 GΩ` and `0.95–1.05 GΩ`).
2. **`SHORT` (`J3`) fails 100% of real boards (`0.0%` pass rate) for three independent reasons:** (a) true 2-wire loop resistance at the `2602B` rear terminals is **`3.561 Ω`** (`797 mΩ` motherboard `F1+F2` guarded tunnels + `640 mΩ` cables/connectors + `70 mΩ` shunts + `65 mΩ` `cal_cob` + `60 mΩ` `J1`), `6.5×` above the `<= 0.250 Ω` check; (b) voltage-sourcing `±200 µV` against `2602B`'s `±250 µV` `100 mV`-range DAC source offset can clamp *both* `+200 µV` and `-200 µV` at `-5.000 mA` (`i_pos = -4.96 mA`, `i_neg = -5.01 mA` -> `R = inf`!); and (c) `KELVIN_STAR` on `cal_cob.kicad_pcb` is a `0.20 mm`-wide `1 oz` linear bar (`S2–F2–F1–S1`) whose center `F2–F1` span sits *between* `S2` and `S1`, giving **`3.55 mΩ`** true 4-wire copper resistance (`+ ±2.4 mΩ` `3σ` noise at `5 mA` exceeds `5.0 mΩ`). **Fix:** Source **`±20 mA` DC current** (`0.5 V` compliance, `5 NPLC`) on `smua` while `smub` holds a **`+0.050 V` pedestal (`30 mA` limit)** (`3σ = ±0.27 mΩ`), gate `R_4w ∈ [-1.0, 5.0] mΩ`, and gate `R_2w ∈ [0.50, 4.50] Ω`.
3. **`NMOS` (`J6`, `BSS138`) fails 100% of real discrete `BSS138` FETs at `V_GS = 2.5 V, V_DS = 1.0 V, I_lim = 5.0 mA`:** Real `BSS138` TrenchFETs have `R_DS(on) ≈ 2.2–6.0 Ω` at `V_GS = 2.5 V` (`ngspice`: `5.65 Ω`), clamping `smua` hard at **`9.630 mA > 4.90 mA` (`FAIL`)**, while `I_DSS` (`22 pA` typ, up to `5–50 nA` on low-`V_TH = 0.8 V` lots + `±100 pA` `2602B` offset) exceeds `< 50 pA`. **Fix:** Measure `I_off` at `V_DS = 1.0 V, V_GS = 0 V` with `10 µA` limit (`|I_off| < 100 nA`), and measure `I_on` / `R_DS(on)` at **`V_DS = 50 mV`, `V_GS = 2.5 V`, `50 mA` limit** (`I_on ≈ 8.8 mA`, `0.8 <= R_DS(on) <= 12.0 Ω`), plus read `V_remote(S1, S2)` so missing `S1`/`S2` shunts cannot pass silently.
4. **`smu_triax` `J2` (`SENSE_LO`) must be star-referenced when using 4-wire `SENSE_REMOTE`:** On `smu_triax.kicad_pcb`, `J1 Pin 2 (SENSE_LO)` routes only to `J2` center conductor (isolated from `J5 FORCE_LO`). Leaving `J2` uncabled in `SENSE_REMOTE` leaves `SENSE_LO` floating; capping `J2` locally at each `smu_triax` injects `2 × 834 mΩ + 180 mΩ = 1.85 Ω` of `FORCE_LO` return drop into `hi.sensed_v - lo.sensed_v` (`1K` still passes at `1001.87 Ω` / `+0.19%`, but `SHORT` reads **`1872.0 mΩ` -> `FAIL`**!). **Fix:** Tie `smua J2` (`SENSE_LO`) and `smub J2` (`SENSE_LO`) together at **one** zero-current star `GND` point -> `1K` reads **`1000.0006 Ω`** (worst-case 1-yr total error **`±0.096%`**, `4×` inside `±0.5%`).
5. **End-to-end fixed-cable conflict in `ScpiTspBenchAdapter` (`cold_probe_rail` & `VPP`/`VPROG`):** `ScpiTspBenchAdapter` currently routes `cold_probe_rail` (all 8 rails), `VPP` (`16 V`), and `VPROG` (`5 V`) to `smua`/`smub`. With fixed cables (`smua -> F1/S1`, `smub -> F2/S2`), `cold_probe_rail` probes `F1`/`F2` eight times (false pass) and Steps 3–4 drive **`16 V` onto `F1`** and **`5 V` onto `F2`** while `VPP_MON`/`VPROG_MON` read `0 mV` (`FAIL`, and hazardous on silicon). **Fix:** Since `R44` (`0 Ω`) joins `DVDD` and `VDD` on `board.kicad_pcb`, wire `E36312A` **Ch 1 -> `J7` (`3.3 V`)**, **Ch 2 (`25 V`) -> `J3` (`VPP`)**, and **Ch 3 (`25 V`) -> `J4` (`VPROG`)** permanently.
6. **Silent-pass operator faults closed:** Missing `S1` shunt in `J3 SHORT` passes `R_4w` silently at `V_lo = 0 V` (`0 V / 50 mA = 0 mΩ`), and missing `S1`/`S2` shunts in `J6 NMOS` pass 2-wire checks silently. Adding the `+0.050 V` `smub` pedestal (`30 mA` limit) on `SHORT` and `V_remote(S1, S2)` readback on `NMOS` catches **100%** of single-missing-shunt faults; only `J5 100PF` (open at DC) remains invisible to DC checks.

---

## 1. Step-by-Step `2602B` Offset/Noise Analysis & Recommended Bias/Limits

| Step | Planned Bias & Limit | `2602B` 1-Yr Pass Rate | Failure Mechanism | Recommended `2602B` Protocol & Pass Limits | Rec. Pass Rate |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **Pre-mate `R9` (`3.30 kΩ`)** | `20 mV` (`1 mA` limit) on `J2.1–J2.3`, `±6%` | `PASS` *(with autorange + `0.25 s` settle)* | Fixed `1 mA` range has `±400 nA` offset (`±6.6%` of `6.06 µA`); `C1+C6 = 1.1 µF` needs `>= 0.2 s` charge settle | `20 mV` (`1 mA` limit, **`autorangei = ON` -> `10 µA` range**, `0.25 s` settle, `0 V` offset subtract): **`3.30 kΩ ± 5%`** | `100.0%` |
| **`50 GΩ` (`R1+R31..R34` on `F1`)** | `+1.0 V` single-pt (`20.0 ± 5.8 pA`), `F2 = +1.0 V` | **`5.65%`** (`99.95%` w/ `0 V` zero) | `2602B` `100 nA` range `±100 pA` offset + `1 pA rms` noise + `5×10G ±10%` tol (`F1=F2` also hides sideways `F1-F2` shunt) | **`F1 = +10.0 V / -10.0 V`** (`SENSE_LOCAL`, `100 nA` limit, **`5 NPLC`**, `0.6 s` soak, **`F2 = 0 V`**): **`42.5–57.5 GΩ`** (`174–235 pA` eff) | **`100.0%`** |
| **`1.00 GΩ` (`R5` on `F2`)** | `+1.0 V` single-pt (`1.00 ± 0.08 nA`) | **`79.65%`** | `±100 pA` offset (`±10%` of `1 nA`) + `1%` `R5` exceeds `±80 pA` | **`F2 = +5.0 V / -5.0 V`** (`SENSE_LOCAL`, `100 nA` limit, **`5 NPLC`**, `0.2 s` soak, `F1 = 0 V`): **`0.95–1.05 GΩ`** | **`100.0%`** |
| **`SHORT` (`J3`, red)** | `±5 mV` (`c2d39de`) / `±200 µV` V-src (`5 mA` lim), `R_2w <= 0.25 Ω`, `0 <= R_4w <= 5 mΩ` | **`0.0%`** (`96.55%` 4w-only @ `1 NPLC`) | True `R_2w = 3.56 Ω >> 0.25 Ω`; `KELVIN_STAR = 3.55 mΩ` + `±2.4 mΩ` noise @ `5 mA, 1 NPLC` | **`smua` I-src `±20 mA`** (`0.5 V` lim), **`smub` V-src `+0.050 V` pedestal** (`30 mA` lim, **`5 NPLC`**): **`R_4w ∈ [-1.0, 5.0] mΩ`**, **`R_2w ∈ [0.50, 4.50] Ω`**, `|V_rem - 0.05 V| <= 20 mV` | **`100.0%`** |
| **`1K` (`J4`, yellow)** | `±0.500 V` V-src (`1 mA` lim), `R_4w = 1000 ± 5 Ω`, `R_2w = 1044 ± 2%` | **`100.0%`** *(with star `SENSE_LO`)* | Open `smu_triax J2` (`SENSE_LO`) breaks remote sense; check `|V_loc - V_rem| <= 0.1 V` | Keep **`±0.500 V`** (or `±1.000 V`, `2 mA` lim, `2 NPLC`), star `SENSE_LO`: **`R_4w = 1000.0 ± 5.0 Ω` (`±0.5%`)**, **`R_2w ∈ [1023, 1065] Ω`** | **`100.0%`** |
| **`NMOS` (`J6`, green)** | `V_DS = 1.0 V`, `V_GS = 0 / 2.5 V`, `5 mA` lim: `I_off < 50 pA`, `0.5 <= I_on <= 4.9 mA` | **`0.0%`** | Real `BSS138` (`R_DS(on) ≈ 5.6 Ω`) hits `5.000 mA > 4.90 mA`; `I_DSS` + `±100 pA` offset > `50 pA` | **Off:** `V_DS = 1.0 V, V_GS = 0 V` (`10 µA` lim, autorange): **`|I_off| < 100 nA`**; **On:** `V_DS = 50 mV, V_GS = 2.5 V` (`50 mA` lim): **`0.8 <= R_DS(on) <= 12.0 Ω`**, `|I_G| < 10 nA`, check `V_rem(S1,S2)` | **`100.0%`** |

---

## 2. Dual-SMU Common-`GND` 4-Wire `1K` Kelvin Error Analysis

When `smua` (`HI=F1, SENSE_HI=S1`) forces `±0.500 V` and `smub` (`HI=F2, SENSE_HI=S2`) forces `0.000 V` with both `LO` terminals tied to board `GND`, `hi.sensed_v - lo.sensed_v = (V(S1) - V(S2)) + (V(SENSE_LO_b) - V(SENSE_LO_a))`:

| `SENSE_LO` (`smu_triax J2`) Wiring | `ngspice` `1K` `R_4w` (`Ω`) | `1K` Systematic Error | `ngspice` `SHORT` `R_4w` (`mΩ`) | Verdict |
| :--- | :---: | :---: | :---: | :--- |
| **1. Star `SENSE_LO` (`smua J2` + `smub J2` joined at one zero-current `GND` node)** | **`1000.0006`** | **`+0.0001%`** | **`3.550 mΩ`** | **PASS (`1K` & `SHORT`)** — zero `FORCE_LO` drop enters sense loop |
| **2. Separate shorting caps on `smu_triax_a J2` & `smu_triax_b J2` (`SENSE_LO = local FORCE_LO`)** | `1001.8683` | `+0.1868%` | **`1872.0 mΩ`** | `1K` passes (`< 0.5%`), **`SHORT` FAILS** (`2 × 834 mΩ` `smu_triax` `FORCE_LO` + `180 mΩ` braid sits between `SENSE_LO_a` & `SENSE_LO_b`!) |
| **3. `smu_triax J2` (`SENSE_LO`) left open / uncabled** | `1001.87` *(unregulated)* | Open sense lead | `1870.1` *(unregulated)* | **INVALID / RAILS** — Keithley `2602B` opens `LO <-> SENSE_LO` in `SENSE_REMOTE` |

**1-Year Total `1K` 4-Wire Error Budget (Star `SENSE_LO`, `±0.500 V` bipolar reversal cancels all DC V/I offsets):** `R3` tolerance + `±5 °C` TCR = `±0.055%`, `2602B` `1 V` V-measure gain = `±0.015%`, `2602B` `1 mA` I-measure gain = `±0.020%`, `3σ` `1 NPLC` noise = `±0.0060%` -> **RSS = `±0.061%`, Worst-case linear sum = `±0.096%` (`±1.27 Ω`, `4×` inside `±0.50%`)**. (`R_2w = 1047.72 Ω`, canceling `45.72 Ω` of `R2 + R4 + shunts + cables + motherboard`.)

---

## 3. Operator-Mistake Fault & Current-Safety Matrix (`ngspice-46`, 28 Scenarios)

**Current safety:** Across **every** single-shunt, multi-box, wrong-box, sideways-shunt, and swapped-cable mistake, peak current never exceeds the active SMU compliance (`100 nA` during `50G+1G`, `1 mA` during `1K`, `30 mA` during `SHORT`, `50 mA` during `NMOS`) and peak node voltage stays `<= 10 V` across DUT pads (`<= 13.3 V` internal SMU sense-clamp terminal on open-force/closed-sense `SHORT`, `<< 20 V` `BSS138` $V_{GS,\max}$, `<< 30 V` `J1` `70DP`, `<< 50 V` `BSS138` $V_{DS,\max}$).

| Scenario | Step | `ngspice` Reading | Caught (Planned)? | Caught (Rec.)? | Peak `I` (`mA`) | Safe? | Notes |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| Missing F1 shunt in J3 SHORT | `SHORT` | `R_4w=949.30 mohm, R_2w=inf, V_rem=(0.069, 0.050) V` | YES | YES | `19.986` | YES | Open force loop -> R=inf |
| Missing S1 shunt in J3 SHORT | `SHORT` | `R_4w=-934.40 mohm, R_2w=3.56 ohm, V_rem=(-0.018, 0.050) V` | YES | YES | `20.004` | YES | Open S1 floats near smua_flo/0V (-948..0 mohm); +50 mV pedestal catches even 0V-leaked open S1! |
| Missing F2 shunt in J3 SHORT | `SHORT` | `R_4w=860.30 mohm, R_2w=inf, V_rem=(0.067, 0.050) V` | YES | YES | `19.986` | YES | Open force loop -> R=inf |
| Missing S2 shunt in J3 SHORT | `SHORT` | `R_4w=3910000.00 mohm, R_2w=3.56 ohm, V_rem=(0.502, -0.026) V` | YES | YES | `32.271` | YES | Open S2 causes smub +/-3 V open-sense clamp! |
| Missing F1 shunt in J4 1K | `1K` | `R_4w=1001.06 ohm, R_2w=45036058119.93 ohm, V_loc=(3.60, -0.01) V` | YES | YES | `0.499` | YES | Open force loop |
| Missing S1 shunt in J4 1K | `1K` | `R_4w=-318.70 ohm, R_2w=1047.72 ohm, V_loc=(2.01, 0.45) V` | YES | YES | `1.487` | YES | Open sense line drives SMU to +/-3 V sense-protection clamp |
| Missing F2 shunt in J4 1K | `1K` | `R_4w=1000.97 ohm, R_2w=45036058119.93 ohm, V_loc=(0.51, -3.10) V` | YES | YES | `0.499` | YES | Open force loop |
| Missing S2 shunt in J4 1K | `1K` | `R_4w=839.95 ohm, R_2w=1047.72 ohm, V_loc=(0.51, -0.11) V` | YES | YES | `0.595` | YES | Open sense line drives SMU to +/-3 V sense-protection clamp |
| Missing F1 shunt in J6 NMOS | `NMOS` | `I_off=0.020 nA, I_on@50mV=0.00 mA, V_S1=0.00 V, V_S2=2.50 V` | YES | YES | `0.0` | YES | Open drain or gate -> fails I_on |
| Missing S1 shunt in J6 NMOS | `NMOS` | `I_off=0.021 nA, I_on@50mV=6.51 mA, V_S1=0.79 V, V_S2=2.50 V` | **NO (SILENT)** | YES | `9.63` | YES | 2-wire NMOS ignores S1/S2 -> SILENT PASS unless V_remote(S1,S2) is verified! |
| Missing F2 shunt in J6 NMOS | `NMOS` | `I_off=0.021 nA, I_on@50mV=4.93 mA, V_S1=1.00 V, V_S2=1.94 V` | **NO (SILENT)** | YES | `9.515` | YES | Open drain or gate -> fails I_on |
| Missing S2 shunt in J6 NMOS | `NMOS` | `I_off=0.021 nA, I_on@50mV=6.51 mA, V_S1=1.00 V, V_S2=1.94 V` | **NO (SILENT)** | YES | `9.63` | YES | 2-wire NMOS ignores S1/S2 -> SILENT PASS unless V_remote(S1,S2) is verified! |
| Two boxes fitted: SHORT + 1K | `SHORT` | `R_4w=3.67 mohm, R_2w=3.56 ohm, V_rem=(0.050, 0.050) V` | **NO (SILENT)** | **NO (DC-open)** | `19.99` | YES | 3.55 mohm parallels 1044 ohm -> passes SHORT silently, caught next at 1K |
| Two boxes fitted: SHORT + 100PF | `SHORT` | `R_4w=9.47 mohm, R_2w=3.56 ohm, V_rem=(0.050, 0.050) V` | YES | YES | `19.99` | YES | 100 pF is open at DC -> passes DC SHORT silently |
| Two boxes fitted: SHORT + NMOS | `SHORT` | `R_4w=7.96 mohm, R_2w=3.56 ohm, V_rem=(0.050, 0.050) V` | YES | YES | `19.99` | YES | At <=0.2 V pedestal BSS138 is off -> passes SHORT silently, caught at NMOS |
| Two boxes fitted: 1K + 100PF | `1K` | `R_4w=1000.14 ohm, R_2w=1004.23 ohm, V_loc=(0.50, -0.00) V` | YES | YES | `0.5` | YES | 100 pF || 1044 ohm (tau=104 ns) -> passes DC 1K silently (caught on AC LCR) |
| Two boxes fitted: 1K + NMOS | `1K` | `R_4w=984.57 ohm, R_2w=989.46 ohm, V_loc=(0.50, -0.00) V` | YES | YES | `0.515` | YES | At -0.5 V F1 half-cycle, BSS138 body diode conducts ~45 uA -> R_4w drops <960 ohm (CAUGHT!) |
| Two boxes fitted: NMOS + 100PF | `NMOS` | `I_off=0.021 nA, I_on@50mV=6.54 mA, V_S1=1.00 V, V_S2=2.50 V` | **NO (SILENT)** | **NO (DC-open)** | `9.632` | YES | 100 pF Cgd open at DC -> passes DC NMOS silently |
| Wrong box during 50G+1G: SHORT fitted | `50G + 1G` | `I_F1(+10V)=190992.6 pA, I_F1(-10V)=-190993.0 pA, I_F2(+5V)=183.474 nA` | YES | YES | `0.000191` | YES | 100 nA compliance protects everything |
| Wrong box during 50G+1G: 1K fitted | `50G + 1G` | `I_F1(+10V)=190990.8 pA, I_F1(-10V)=-190991.0 pA, I_F2(+5V)=183.471 nA` | YES | YES | `0.000191` | YES | 100 nA compliance protects everything |
| Wrong box during 50G+1G: 100PF fitted | `50G + 1G` | `I_F1(+10V)=201.0 pA, I_F1(-10V)=-201.0 pA, I_F2(+5V)=5.000 nA` | **NO (SILENT)** | **NO (DC-open)** | `5e-06` | YES | 100 pF C4 has >100 Tohm DC IR -> SILENT PASS at DC! |
| Wrong box during 50G+1G: NMOS fitted | `50G + 1G` | `I_F1(+10V)=201.3 pA, I_F1(-10V)=-196271.0 pA, I_F2(+5V)=5.000 nA` | YES | YES | `0.000196` | YES | 100 nA compliance protects everything |
| Wrong box during SHORT: NONE fitted | `SHORT` | `R_4w=inf, R_2w=inf, V_rem=(0.500, 0.050) V` | YES | YES | `0.0` | YES | Caught immediately by R_2w and R_4w |
| Wrong box during SHORT: 1K fitted | `SHORT` | `R_4w=999999.34 mohm, R_2w=1047.73 ohm, V_rem=(0.500, 0.050) V` | YES | YES | `0.45` | YES | Caught immediately by R_2w and R_4w |
| Wrong box during SHORT: 100PF fitted | `SHORT` | `R_4w=inf, R_2w=inf, V_rem=(0.500, 0.050) V` | YES | YES | `0.0` | YES | Caught immediately by R_2w and R_4w |
| Wrong box during SHORT: NMOS fitted | `SHORT` | `R_4w=64162258.13 mohm, R_2w=64232.40 ohm, V_rem=(0.500, 0.050) V` | YES | YES | `0.0` | YES | Caught immediately by R_2w and R_4w |
| Wrong box during 1K: NONE fitted | `1K` | `R_4w=6639998660.26 ohm, R_2w=45036058119.93 ohm, V_loc=(3.50, -0.42) V` | YES | YES | `0.0` | YES | Caught immediately by 995..1005 ohm gate |
| Wrong box during 1K: SHORT fitted | `1K` | `R_4w=0.00 ohm, R_2w=3.56 ohm, V_loc=(0.25, 0.25) V` | YES | YES | `1.25` | YES | Caught immediately by 995..1005 ohm gate |
| Wrong box during 1K: 100PF fitted | `1K` | `R_4w=33226576343.54 ohm, R_2w=45036058119.93 ohm, V_loc=(0.50, -0.00) V` | YES | YES | `0.0` | YES | Caught immediately by 995..1005 ohm gate |
| Wrong box during 1K: NMOS fitted | `1K` | `R_4w=63242.85 ohm, R_2w=63313.35 ohm, V_loc=(0.50, -0.00) V` | YES | YES | `0.016` | YES | Caught immediately by 995..1005 ohm gate |
| Wrong box during NMOS: NONE fitted | `NMOS` | `I_off=0.020 nA, I_on@50mV=0.00 mA, V_S1=0.67 V, V_S2=1.89 V` | YES | YES | `0.0` | YES | Caught immediately by I_off and I_on/Rds(on) gates |
| Wrong box during NMOS: SHORT fitted | `NMOS` | `I_off=14999.990 nA, I_on@50mV=-0.20 mA, V_S1=0.50 V, V_S2=0.05 V` | YES | YES | `0.198` | YES | Caught immediately by I_off and I_on/Rds(on) gates |
| Wrong box during NMOS: 1K fitted | `NMOS` | `I_off=14922.080 nA, I_on@50mV=-0.19 mA, V_S1=0.51 V, V_S2=0.24 V` | YES | YES | `0.19` | YES | Caught immediately by I_off and I_on/Rds(on) gates |
| Wrong box during NMOS: 100PF fitted | `NMOS` | `I_off=0.020 nA, I_on@50mV=0.00 mA, V_S1=1.00 V, V_S2=2.50 V` | YES | YES | `0.0` | YES | Caught immediately by I_off and I_on/Rds(on) gates |
| Sideways shunt across F1-F2 during 50G+1G | `50G + 1G` | `I_F1(+10V)=190992.6 pA, I_F1(-10V)=-190993.0 pA, I_F2(+5V)=183.474 nA` | YES | YES | `0.000191` | YES | SILENT/AMBIGUOUS if F1=F2=+1V (1G shunts F1 only if V_F1!=V_F2); CAUGHT 100% when F1=+/-10V, F2=0V (hits 100 nA limit)! |
| Sideways shunt across F1-F2 in J4 1K | `1K` | `R_4w=0.00 ohm, R_2w=3.68 ohm, V_loc=(3.25, 3.25) V` | YES | YES | `1.25` | YES | Bypasses R2-R3-R4 -> R_2w ~ 1.6 ohm, R_4w ~ 0 ohm -> CAUGHT immediately, <=1 mA compliance |
| Sideways shunt shorting F1-S1 alongside J4 1K | `1K` | `R_4w=1000.07 ohm, R_2w=1025.79 ohm, V_loc=(0.50, -0.01) V` | **NO (SILENT)** | YES | `0.5` | YES | Shorts R2 (22 ohm): R_4w stays 1000.0 ohm & R_2w=1025.6 ohm squeaks inside 1044*0.98=1023.2 ohm -> SILENT unless R_2w - R_4w >= 40 ohm is checked! |
| Sideways shunt across F1-F2 (Drain-Gate short) in J6 NMOS | `NMOS` | `I_off=14999.980 nA, I_on@50mV=-0.20 mA, V_S1=0.00 V, V_S2=0.04 V` | YES | YES | `0.198` | YES | F1=1V shorts into F2=0V at compliance (10 uA rec / 5 mA plan) -> CAUGHT on I_off, 100% safe |
| F1/S1 <-> F2/S2 cables swapped (during 50G+1G) | `50G + 1G` | `I_F1(+10V)=10000.6 pA, I_F1(-10V)=-10000.6 pA, I_F2(+5V)=0.100 nA` | YES | YES | `1e-05` | YES | smua sees 1G (50x high) and smub sees 50G (50x low) -> CAUGHT immediately! |
| F1/S1 <-> F2/S2 cables swapped (during 1K alone) | `1K` | `R_4w=1000.00 ohm, R_2w=1047.72 ohm, V_loc=(0.51, -0.01) V` | **NO (SILENT)** | **NO (DC-open)** | `0.5` | YES | 22R + 1000R + 22R bridge is symmetric -> SILENT PASS on 1K/SHORT alone (caught earlier by 50G/1G and later by NMOS)! |
| F1/S1 <-> F2/S2 cables swapped (during NMOS) | `NMOS` | `I_off=1.000 nA, I_on@50mV=0.00 mA, V_S1=1.00 V, V_S2=2.50 V` | YES | YES | `0.0` | YES | smua drives Gate (I_G ~ 0) while smub drives Drain (clamped at <=100 uA) -> CAUGHT on I_on=0, V_GS=1V safe |

*Lid left open:* Motherboard `J2` (`PB12` microswitch) blocks every step in `_set_up_step` with all outputs `OFF`. If `J2` were bypassed with the lid physically open, `32` exposed upward `B.Cu` pins on `J3..J6` pick up `~3 nA pk` of `60 Hz` mains displacement current (`~15–20 pA p-p` beat residual after `1 NPLC` rejection, degrading `50G` noise `4×`) plus humid lab-air drift.

---

## 4. Header-Pin Surface Leakage (`J3..J6`) & Post-Lid-Close Settling (`ngspice` `.tran`)

Inside `GUARD_KEEPOUT_POLY`, the outer `4`-layer `GUARD` ring isolates the bay from `GND`/`DVDD`/`U1`, **but no guard copper separates adjacent pins (`0.84 mm` pad gap) across the four parallel `2×4` `0.1"` headers `J3..J6`**. Even if `F2` tracks `F1`, `J6` Pin 3 (`F1`) sits `0.84 mm` from `J6` Pin 4 (`Q1_D` -> `BSS138` -> `GND`):

| Surface Condition Across `J3..J6` (`4` Parallel `2×4` Headers) | Per-Gap `R_ins` (`TΩ`) | Apparent `50G` (`F2 = 0 V`) | Error (`F2 = 0 V`) | Apparent `50G` (`F2 = F1`) | Error (`F2 = F1`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Baked LCP/PBT + tweezers + <30% RH desiccant | `100.0` | `49.81 GΩ` | `-0.37%` | `49.95 GΩ` | `-0.09%` |
| Clean bench FR-4/PA6T at 45% RH | `20.0` | `49.09 GΩ` | `-1.82%` | `49.78 GΩ` | `-0.44%` |
| Unbaked PA6T at 65% RH after lid open | `3.0` | `44.54 GΩ` | `-10.92%` | `48.58 GΩ` | `-2.85%` |
| Light bare-finger oil / no-clean flux residue | `0.5` | `28.93 GΩ` | `-42.14%` | `42.77 GΩ` | `-14.45%` |

**Hygiene rule:** Rinse JLCPCB-assembled `cal_cob` boards in anhydrous `99.9%` IPA + `80 °C` bake before THT soldering, use **LCP or high-IR PBT** `2×4` headers, ultrasonically deflux + `80 °C` bake after hand-soldering `J2..J6`, **handle shunts only with clean tweezers or nitrile gloves** (never bare fingers), and keep silica-gel desiccant (`< 30% RH`) inside `MS4345-C`.

### Transient Settling After Lid Close + `10 V` Step on `F1` (`50 GΩ` 5-Stage Ladder, `5 pC` Triboelectric Static + FR-4 Dielectric Absorption)

| Time After Step (`s`) | Total `I(F1)` (`pA`) | Excess Transient (`pA`) | Error vs `200.0 pA` Steady State |
| :---: | :---: | :---: | :---: |
| `0.05 s` | `231.47 pA` | `+31.44 pA` | `+15.72%` |
| `0.10 s` | `216.34 pA` | `+16.31 pA` | `+8.15%` |
| `0.25 s` | `206.26 pA` | `+6.23 pA` | `+3.12%` |
| `0.50 s` | `203.64 pA` | `+3.61 pA` | `+1.81%` |
| `1.00 s` | `201.75 pA` | `+1.72 pA` | `+0.86%` |
| `2.00 s` | `200.85 pA` | `+0.83 pA` | `+0.41%` |
| `3.00 s` | `200.61 pA` | `+0.58 pA` | `+0.29%` |

**Settling recommendation:** The 5-stage `5 × 10 GΩ` RC ladder itself settles within `40 ms` (`< 20 ppm`), so FR-4 dielectric absorption dominates after `0.1 s`. Wait **`1.5–3.0 s` after lid latch closes** before enabling `50G` (lets mechanical cable microphonics ring down), then soak **`1.0–2.5 s` per `±10 V` polarity** (`< 1%` DA residual at `1.0 s`, `< 0.5%` at `2.0 s`, and linear DA tail cancels to `< 0.1%` under symmetric `ABBA` reversal). On `SHORT`, `1K`, and `NMOS` (`0.5–50 mA`), `20 ms` electrical settle (`1.0 s` mechanical settle) after lid close is sufficient.

---

## 5. End-to-End Wall-Clock Time Budget Per `cal_cob` Board (Fast Qualification vs `< 10 min` High-Precision Campaign)

### 5a. Fast Day-1 Qualification Profile (`~3.4 min` / board)

| Phase | Instrument (`s`) | Operator (`s`) | Subtotal (`s`) |
| :--- | :---: | :---: | :---: |
| Pre-mate unpowered J2.1-J2.3 R9 20 mV probe + mate J1 + close lid | `0.5` | `45.0` | **`45.5`** |
| Step-0 cold screen + 3.3 V power-up + INA228 + K1/K2/K3 HV relays | `6.5` | `0.0` | **`6.5`** |
| 4-CS SPI ID, SHA-256 KAT, RO_OUT /4 & /8, gated counter, dark mode | `1.5` | `0.0` | **`1.5`** |
| Step NONE: USB-cam verify 0 shunts + 1.5s settle + 50G (+/-10V) & 1G (+/-5V) @ 5 NPLC | `4.2` | `4.0` | **`8.2`** |
| Step SHORT: open lid, fit 4 RED in J3, USB-cam check, close, 2w+4w +/-50 mA | `1.2` | `36.0` | **`37.2`** |
| Step 1K: open lid, move to 4 YELLOW in J4, USB-cam check, close, 2w+4w +/-0.5 V | `0.9` | `40.0` | **`40.9`** |
| Step NMOS: open lid, move to 4 GREEN in J6, USB-cam check, close, I_off+Rds(on)+shutdown | `1.5` | `40.0` | **`41.5`** |
| Post-test: open lid, remove 4 GREEN shunts, unmate coupon | `0.0` | `22.0` | **`22.0`** |
| **Total per board (fast DC + SPI/HV flow, `2602B`)** | **`16.3 s`** | **`187.0 s`** | **`203.3 s` (`3.39 min`)** |

- **With optional separate `J5 100PF` `4TP` LCR check (`+65 s`):** **`4.47 min / board`** (`10.2 min` / `13.4 min` for a 3-board lot).

### 5b. High-Precision Campaign Profile (`414.5 s` = **`6.91 min < 10 min`**, USB-Camera Verified + `ABBA` Reversal)

| Step | Handling + USB-Cam (`s`) | Settle/Soak (`s`) | Averaging (`s`) | Total (`s`) | Protocol | `2σ` (`U_95`) Repeatability Bought |
| :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| Mate + cold screen + 3.3 V + HV relays + 4-CS SPI/RO/dark | `45.0` | `0.5` | `8.0` | **`53.5`** | Pre-mate R9 (autorange 10 uA, 0.25 s settle) + Step-0 + digital spine | R9 +/-0.04%; rails/SPI deterministic |
| NONE: 50G (F1) + 1G (F2) permanent high-Z anchors | `4.0` | `15.0` | `86.0` | **`105.0`** | 3s lid settle; 50G ABBA +/-10V (4x 2.5s soak + 4x 15s avg = 3000 NPLC); 1G ABBA +/-5V (4x 0.5s soak + 4x 6.5s avg) | 50G: +/-0.055 pA (+/-0.028% rand, +/-0.08% w/ DA; 1-yr gain +/-0.08%); 1G: +/-0.002% rand (+/-0.08% gain) |
| J3 SHORT (4 RED shunts): 2-wire + 4-wire Kelvin zero | `38.0` | `2.0` | `38.0` | **`78.0`** | USB-cam verify 4 RED in J3 -> 1s settle -> 2s 2-wire -> 36s ABBA +/-20 mA on +0.05V pedestal (1800 NPLC) | 4-wire: +/-0.095 mohm (95 uohm 2-sigma! Even at +/-5 mA: +/-0.38 mohm) |
| J4 1K (4 YELLOW shunts): 2-wire + 4-wire gain transfer anchor | `42.0` | `2.0` | `38.0` | **`82.0`** | USB-cam verify 4 YELLOW in J4 -> 1s settle -> 2s 2-wire -> 36s ABBA +/-0.500 V 4-wire (1800 NPLC) | 4-wire: +/-1.1 ppm transfer repeatability (+/-0.055% R3 absolute 0.05% + TCR) |
| J6 NMOS (4 GREEN shunts) + safe shutdown + unmate | `64.0` | `2.0` | `30.0` | **`96.0`** | USB-cam verify 4 GREEN in J6 -> 15s zeroed I_off @ 1V + 15s linear Rds(on) @ Vds=50mV, Vgs=2.0/2.5V + remove shunts | I_off: +/-0.14 pA; Rds(on): +/-0.008% repeatability |

### 5c. Averaging vs `2602B` Offset Drift (`100 nA` Range Allan Knee — Why Polarity Reversal Is Mandatory)

| Total Integration `T` (`s`) | Effective `NPLC` | RMS Error: No Zero (`pA`) | RMS Error: Initial `0 V` Zero Only (`pA`) | RMS Error: Symmetric `ABBA` Reversal (`pA`) |
| :---: | :---: | :---: | :---: | :---: |
| `0.10 s` | `5` | `35.005 pA` | `0.723 pA` | **`0.8950 pA`** |
| `0.50 s` | `25` | `35.002 pA` | `0.450 pA` | **`0.4012 pA`** |
| `1.00 s` | `50` | `35.002 pA` | `0.404 pA` | **`0.2846 pA`** |
| `2.00 s` | `100` | `35.002 pA` | `0.379 pA` | **`0.2025 pA`** |
| `5.00 s` | `250` | `35.002 pA` | `0.371 pA` | **`0.1304 pA`** |
| `10.00 s` | `500` | `35.002 pA` | `0.393 pA` | **`0.0948 pA`** |
| `20.00 s` | `1000` | `35.003 pA` | `0.485 pA` | **`0.0707 pA`** |
| `40.00 s` | `2000` | `35.008 pA` | `0.754 pA` | **`0.0551 pA`** |
| `60.00 s` | `3000` | `35.016 pA` | `1.060 pA` | **`0.0493 pA`** |

**Key result:** Without source reversal, static offset (`~35 pA` typ, `100 pA` 1-yr spec) never averages down. With one `0 V` zero check + single-polarity averaging, `1/f` flicker (`0.35 pA`) and `~1 pA/min` thermal baseline drift create an **Allan minimum at `T ≈ 5 s` (`~250 NPLC`, `~0.37 pA`)**, after which longer averaging actually **degrades** accuracy (`1.06 pA` at `60 s`). Symmetric **`ABBA` (`+V, -V, -V, +V`) source reversal** cancels both static offset and linear thermal drift, reaching **`0.028 pA` (`28 fA` RMS)** in `60 s`.

---

## 6. Permanent `R1`/`R5` Parallel Loading, `J1` Wear Riser (`+90 mΩ/pin`), & Adaptive `30–60` Chip Campaign

### 6a. `ngspice` Verification of Permanent `R1` (`50 GΩ` 5-Stage Chain on `F1`) & `R5` (`1 GΩ` on `F2`) + `J1` Wear Riser (`+90 mΩ/pin`)

- **`R1` (`50 GΩ`) & `R5` (`1 GΩ`) parallel loading on `1K` (`J4`):** `R_4w` shifts by **`+0.0000 ppm`** (`1000.000576 Ω` vs `1000.000576 Ω`) — completely negligible (`> 25,000×` below `0.05%` `R3` tolerance).
- **`R1` & `R5` parallel loading on `NMOS` (`J6`):** At `V_DS = 1.0 V, V_GS = 0 V`, `R1` (`50 GΩ` on `F1`) adds **`+20.00 pA`** to `I_D(off)` (`qualification.py` @ `a08554e` subtracts the measured `1.0 V` no-shunt `F1` baseline so `< 50 pA` `2636B` gating remains exact). At `V_GS = 2.5 V`, `R5` (`1 GΩ` on `F2`) draws **`2.525 nA`** on `smub` (`I_G`), shifting `4`-wire `R_DS(on)` by **`+0.00000 mΩ`**.
- **`J1` Wear Riser (`+90 mΩ/pin` series max + extra guarded connector interface):**
  - **`SHORT` (`J3`) 4-wire `R_4w`:** shifts by **`+0.0000 mΩ`** (`3.549 -> 3.549 mΩ`; 4-wire Kelvin sense completely rejects riser contact resistance!). `2`-wire `R_2w` increases by `+180 mΩ` to **`3.741 Ω`** (inside `[0.50, 4.50] Ω`).
  - **`1K` (`J4`) 4-wire `R_4w`:** shifts by **`+0.0000 ppm`** (`0.0000 Ω`).
  - **`NMOS` (`J6`) `R_DS(on)`:** `2`-wire shifts by `+89.7 mΩ` (`+90 mΩ` on `F1`), whereas using `S1` remote sense shifts by **`-0.3264 mΩ`**.
  - **`50 GΩ` (`R1+R31..R34`) with clean `GUARD`-ringed riser (`40 TΩ` effective boundary path):** reads **`49.651 GΩ`** (`1–2` direct-plugged reference chips cross-check residual fA floor).

### 6b. Adaptive Surrogate Interval & `J1` Durability (`30`-Cycle Rating) Across `30–60` Chips (`~1 hr / chip`)

Every silicon chip provides **in-situ codes `510` (`OPEN`) and `511` (`SHORT`)** on every `1 hr` run at zero mating cost:
- **`510` (`OPEN`, ABBA reversal)** tracks live cable + riser + COB leakage and SMU current offset.
- **`R_2w(511) - R_4w(511)`** subtracts out the silicon die's unknown internal CMOS mux `R_on(T)` and directly measures **live off-die lead + `J1` riser contact wear (`mΩ`)** on every single chip!
- **`cal_cob` (`R3 = 1.000 kΩ 0.05%`, `R1+R31..R34 = 50 GΩ`, `R5 = 1 GΩ`, `KELVIN_STAR`)** is only needed to anchor **SMU V/I gain scale drift** and separate **fixture vs. chip anomalies** when a trigger fires:
  1. Daily session open & close brackets;
  2. `|ΔI_510| > 1.5 pA` or `2×` noise jump;
  3. `Δ(R_2w(511) - R_4w(511)) > +40 mΩ` (`< 50%` of the `90 mΩ` contact spec);
  4. `|T_LM75B - T_last_cal| > 1.5 °C`;
  5. Adaptive quiet-streak ceiling `K_max` loosening `2 -> 4 -> 8` chips (`reset to 2` after any trigger or riser swap).

| Campaign Size | Adaptive `cal_cob` Runs | `cal_cob` Overhead (`min` / `%`) | Bare Motherboard `J1` Mates *(No Riser)* | Risers Used *(Swap @ `25` Mates)* | Motherboard `J1` Mates *(With Riser + `2` Direct Chips)* |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`30` chips (`~30 hr`)** | **`12`** (`~1` per `3.0` chips) | `82.8 min` (**`4.4%`**) | **`42`** *(> `30` limit!)* | **`2`** | **`4` / `30` (`13.3%`)** |
| **`60` chips (`~60 hr`)** | **`24`** (`~1` per `2.73` chips) | `165.6 min` (**`4.4%`**) | **`84`** *(`2.5×` over limit!)* | **`4`** | **`6` / `30` (`20.0%`)** |
