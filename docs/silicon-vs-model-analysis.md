# Silicon-vs-Model Analysis Plan (Fixed Before Measurement)

This is the pre-measurement plan for comparing Run 3 `Slot A` (`Release A.5`) silicon against the
`gf180mcuD` typical SPICE model (`sm141064.ngspice`) for research question `Q2` of
[`docs/scientific-goals.md`](scientific-goals.md): the MOSFET I-V surfaces of `cryo_char_block` and the LCR C(V)
of the `MOScap` bank. It is **pre-registered**: every definition, tolerance, bound, geometry
mapping, calibration split and reference curve below is fixed now, before any Run 3 measurement
is reviewed. After the first reviewed measurement, a change to this file is a dated amendment
appended at the end, never an in-place edit, so the analysis cannot be tuned to the answer.

The method is transferred from the public `mithro/gf180-tcad` project (Apache-2.0), read at
commit `22ca66f`, which compares TCAD against the same SPICE cards. Upstream metric definitions
are reused wherever the bias and terminal conditions match; every departure is listed.

Out of scope here: TCAD runs, silicon acquisition, analysis code, and any change to the frozen die.

## 1. Sources and Revisions

| Source | Revision | What is taken from it |
|---|---|---|
| Run 3 repository | `7104a4e` (2026-12-19) | `Q2` scope, sweep envelope, embedded macro pin ([`ip/cryo_char_block/provenance.json`](../ip/cryo_char_block/provenance.json)) |
| `gf180-cryo-char` macro repository | `e1da1b4cdc6bb19ebc96f4bbb734d8672e587768` (v2 block, `45` macros, `386` active codes, `cut_codes: []`) | [structure map](https://github.com/2AMLogic/gf180-cryo-char/blob/e1da1b4cdc6bb19ebc96f4bbb734d8672e587768/spec/structure-map.md) (drawn W/L), [v2 manifest](https://github.com/2AMLogic/gf180-cryo-char/blob/e1da1b4cdc6bb19ebc96f4bbb734d8672e587768/layout/block/v2/manifest.json) (what is integrated), [MOScap bank terminal table](https://github.com/2AMLogic/gf180-cryo-char/blob/e1da1b4cdc6bb19ebc96f4bbb734d8672e587768/design/moscap/README.md#per-code-table), [selection readout](https://github.com/2AMLogic/gf180-cryo-char/blob/e1da1b4cdc6bb19ebc96f4bbb734d8672e587768/spec/selection-readout.md) (terminal pairs) |
| `mithro/gf180-tcad` | `22ca66f` | [agreement definition](https://github.com/mithro/gf180-tcad/blob/22ca66f/docs/comparison/agreement.md) (verdicts, tolerances, calibration split, mismatch tags), [PDK spec check](https://github.com/mithro/gf180-tcad/blob/22ca66f/docs/comparison/pdk-spec-check.md) (spec windows, combined range), [C-V agreement](https://github.com/mithro/gf180-tcad/blob/22ca66f/docs/comparison/cv-agreement.md) (C(V) metric), [limitations](https://github.com/mithro/gf180-tcad/blob/22ca66f/docs/limitations/index.md) (quasi-static versus high-frequency C(V)), [silicon validation](https://github.com/mithro/gf180-tcad/blob/22ca66f/docs/limitations/silicon-validation.md) |
| PDK | open_pdks `90e033ba34bd5ee3091c8ea0d61c04c5f038fd74`, variant `gf180mcuD` ([`layout/toolchain.json`](../layout/toolchain.json)); template `64eb55cdb1455d970d25f417206f8b1a102a71e8` | the model the die was built against |

### 1.1 Reference model

* **Card.** `libs.tech/ngspice/sm141064.ngspice` (BSIM4). `nfet_05v0` and `pfet_05v0` are
  `.subckt` wrappers around the n- and p-channel `06v0` model cards, respectively. The upstream
  `05v0` and Run 3 `06v0` wrappers therefore use the same underlying model for each polarity
  at matched geometry with mismatch disabled.
* **Threshold mismatch.** For single-finger `06v0` specimens (`par = 1`), also report the
  threshold error divided by the pair-mismatch scale
  $\sigma_{\Delta V_T}=A_{V_T}/\sqrt{W_{\rm eff} L_{\rm eff}}$. With drawn $W,L$ in µm,
  the n-channel wrapper uses $A_{V_T}=0.01155$ V·µm and $(W_{\rm eff},L_{\rm eff})=(W+0.5,L-0.4)$.
  The p-channel wrapper uses $0.01051$ V·µm and $(W+0.4,L-0.3)$. For p-channel code
  `305` ($0.5 \times 0.55$ µm), the scale is $0.01051/\sqrt{0.90 \times 0.25}=0.02216$ V.
  The wrapper's single-device standard deviation is $0.7071$ times the pair scale. The
  normalized error is a diagnostic. The voting tolerance in §3 stays in mV.
* **Bins.** `nfet_06v0.0` covers $L \in [0.70, 50.001]\;\mu\text{m}$ and $W \in [0.30, 100.001]\;\mu\text{m}$;
  `nfet_06v0.1` covers $L \in [0.60, 0.70]\;\mu\text{m}$. `pfet_06v0.0` is a single bin from
  $L = 0.50\;\mu\text{m}$. The n-channel bin edge at $L = 0.70\;\mu\text{m}$ is sampled by the die (§5) and is
  pre-tagged `spice-fit` (§7).
* **Corners.** Five card sections: `typical`, `ff`, `ss`, `fs`, `sf`. `nfet_06v0_nvt` carries
  the same five.
* **Instance parameters.** The primary reference is the card with the PDK default instance
  parameters and the drawn width, length and parallel instance count in the frozen netlist.
  For the MOScap bank, §8.3 gives the width supplied to each model instance. An optional
  secondary reference uses source/drain areas and perimeters from the PCell layout. Attribute
  its difference from the primary reference to `stress` or `rsd`. Only the primary reference votes.
* **Revision check.** The bin limits and wrapper lines above were read from the `gf180mcuD`
  card at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, the revision the macro
  repository pins for its replay, because that is the copy cached on the analysis host. Upstream
  compared two open_pdks revisions and found all transistor sections byte-identical (only the
  resistor section `res` differs). Before any verdict, the `05v0`, `06v0` and `06v0_nvt` sections
  of the card at `90e033ba` are hashed and diffed against this copy, and any difference is
  recorded as a deviation.
  **Result (recorded before any measurement):**
  [`model_card_comparison.json`](verification/model_card_comparison.json), written by
  [`scripts/compare_model_cards.py`](../scripts/compare_model_cards.py). The `05v0` and `06v0`
  wrappers (in `fets_mm`), the three `06v0` and `06v0_nvt` model sections, the ten `03v3` corner
  sections and the five corner blocks are byte-identical at the two revisions, and the bin limits
  and wrapper values quoted here hold at `90e033ba`. **No deviation.** The two card files differ
  as a whole only in the resistor section `res`. At each revision `sm141064.spice`, the file the
  corner blocks load, is byte-identical to `sm141064.ngspice`.

## 2. Measurement Side (Frozen)

* **Envelope.** Every Kelvin pair is held within $0$–$3.3$ V ($\le V_{DD} + 0.30$ V) with
  $V_{DD} = D_{VDD} = 3.3$ V nominal. No terminal goes negative. The limits bound the *instantaneous* terminal voltage, so an
  AC excitation is added to a DC setpoint that leaves room for its peak (§8.2). The thin-oxide native codes
  `368–373, 387–393` are clamped by `wsboard` regardless of the caller.
* **Terminals.** Array FET: pair 1 drain, 2 gate, 3 source. An n-channel array body is the
  p-substrate at VSS and has no pin; a p-channel array body is its own N-well on pair 4.
  Isolated FETs (`401–416`): pairs 1–4 with an independent body. The body is never forced
  against the substrate; array body bias is applied as a source offset.
* **Sweep.** 2D $(V_G \times V_D)$ hardware `LIST` sweeps at about `21 ms` per point, de-embedded
  against the on-die `510` Open and `511` Short brackets and the `cal_cob` Open, in the dark,
  LEDs off, `CLK` at `0 Hz`. So that every §3 metric is extractable, the grid must contain a
  $|V_{DS}| = 0.10$ V row and the $3.3$ V rail row at zero body bias, and must resolve $V_G$
  to $50$ mV or better across $V_T \pm 0.3$ V. For local drain derivatives, include a row
  within $50$ mV on each side of the $0.10$ V target and two successive rows below the
  $3.3$ V target, each spaced by at most $50$ mV (e.g. $0.05, 0.10, 0.15$ and
  $3.20, 3.25, 3.30$ V in polarity-normalized coordinates). Derivative stencils use corrected
  voltages at fixed gate and body bias. If any required neighbor is missing or unresolved,
  the derivative is unavailable (§3). Each point carries the corrected current, the
  corrected $V_{DS}$, the resolved flag $|I_{\text{corr}}| > F_{95}$, the expanded uncertainty
  $U_{95}$ and the `LM75B` temperature.
* **Symmetry qualification sweep.** The main grid is forward-only in polarity-normalized
  coordinates ($v\ge 0$), so it cannot test behavior through $V_{DS}=0$. Each FET code gets a
  separate in-rail sweep with signed $V_{DS}$: raise the common mode of drain and source to
  $V_{cm}=0.25$ V (n-channel; $3.3-0.25$ V for p-channel, so the polarity-normalized
  coordinates are identical), with drain $=V_{cm}+V_{DS}/2$ and source $=V_{cm}-V_{DS}/2$ in
  n-channel coordinates, so both stay within $[0.15, 0.35]$ V. $V_{DS}$ takes the
  values $-0.20,-0.10,-0.05,0,+0.05,+0.10,+0.20$ V at two gate settings, $V_G=1.5$ V and $3.0$ V
  (polarity-normalized), with the body at its usual supply (substrate VSS, or the N-well at
  $3.3$ V; independent body pins at the same values). The source offset is the only
  body-bias departure, and the same rail limits apply. Pass criterion (a proposal): for every
  $\pm v$ pair at both gates, $|I(+v)+I(-v)|\le\max(U_{95,\text{pair}},\,0.02\,|I(+v)|)$,
  and the $V_{DS}=0$ current is within $U_{95}$ of zero. Use the same de-embedded,
  corrected currents as the main grid.
* **Temperature.** Upstream's reference is `25 °C`. Run 3 compares at the `LM75B` temperature
  recorded with each point: the card is evaluated at that temperature (its supported range is
  $-40$ to $+125$ °C), and the temperature uncertainty enters $U_{95}$.

## 3. Metric Definitions

Extract each metric from silicon and the card at matching geometry, bias and temperature.
For `vt_rolloff` and `rsd_eff`, combine the specimens selected in §6 within each dataset.
Definitions follow the [pinned upstream extractor](https://github.com/mithro/gf180-tcad/blob/22ca66f/src/gf180tcad/metrics.py)
where implemented. Upstream proposals absent from that extractor and Run 3 changes are identified.

Let $p = +1$ for n-channel and $-1$ for p-channel, $u = p V_{GS}$, $v = p V_{DS}$ and
$j = p I_D$ (drain current positive into the drain in the n-channel convention). Extract on
increasing normalized voltage axes using corrected, resolved current samples. Threshold
voltages are reported with their device sign, $V_T = p u_T$. Body effect and DIBL use
$u_T = p V_T$ (magnitudes for enhancement devices, retaining negative normalized thresholds
for native devices). Current densities use drawn $W$ in µm and are converted from A/µm
to the listed units. Both data sources use the same
definitions and sampled grid. Threshold-relative biases use each curve's own linear max-$g_m$
threshold at zero body bias.

| Metric | Definition | Bias | Tolerance | Upstream / Run 3 |
|---|---|---|---|---|
| `vt_lin_maxgm` | $p(u_* - j_*/g_{m,*} - v/2)$ in V at the first maximum of $g_m = dj/du$ | $v = 0.10$ V, $V_{BS} = 0$ | 10 mV (stretch 7) | Upstream |
| `vt_lin_cc` | signed threshold at the first rising crossing of $j = 100$ nA·$W/L$, log-linear interpolation in current | $v = 0.10$ V, $V_{BS} = 0$ | report only | Upstream |
| `vt_sat_cc` | same signed constant-current threshold as `vt_lin_cc` | $v = 3.3$ V, $V_{BS} = 0$ | report only | Run 3 (upstream `5 V`) |
| `vt_rolloff` | $\text{vt\_lin\_maxgm}(L_{\min}) - \text{vt\_lin\_maxgm}(L \approx 10\;\mu\text{m})$ at one $W$ (V) | $v = 0.10$ V, $V_{BS} = 0$ | 10 mV | Run 3 width ladder (§6) |
| `body_effect` | $u_T(\text{reverse bias}) - u_T(0)$ in V, from `vt_lin_cc` | $v = 0.10$ V, $\|V_{BS}\| = 1.0$ V (primary) and $2.0$ V (upstream point, clipped §5) | 10 mV | Run 3 adds the `1.0 V` point |
| `id_lin` | $j/W$ (µA/µm) at $u = u_T + 0.5$ V, linearly interpolated | $v = 0.10$ V, $V_{BS} = 0$ | 3 % | Run 3 divides upstream total `id_lin_a` (A) by drawn $W$ and converts to µA for both datasets |
| `idsat` | $j/W$ (µA/µm) at $u = v = 3.3$ V | $V_{BS} = 0$ | 5 % (stretch 3) | Run 3 (upstream `5 V`; the PDK `Idsat` spec does **not** bound it) |
| `gm_vt`, `gds_vt`, `gm_id` | $dj/du$ (S), $dj/dv$ (S), $(dj/du)/j$ (1/V) at $u = u_T + 0.15$ V | $v = 0.10$ V and $3.3$ V, $V_{BS} = 0$ | 10 % | Upstream proposal, absent from extractor; Run 3 fixes drain biases |
| `gm_peak` | peak $dj/du$ (S) on the linear $I_D$-$V_G$ curve | $v = 0.10$ V, $V_{BS} = 0$ | 10 % | Upstream (as extracted; tolerance from its $g_m$ proposal) |
| `gds_sat` | $dj/dv$ (S) at $u = v = 3.3$ V | $V_{BS} = 0$ | 10 % | Run 3 (upstream `5 V`) |
| `ioff` | $j/W$ (pA/µm) at $u = 0$ | $v = 3.3$ V, $V_{BS} = 0$ | 30 % | Run 3 (upstream `5.5 V`; the PDK `Ioff` spec does **not** bound it) |
| `ss` | inverse least-squares slope of $\log_{10}(j/\mathrm{A})$ versus $u$ (mV/dec), using $10^{-11} \le j/W \le 10^{-8}$ A/µm | $v = 0.10$ V and $3.3$ V, $V_{BS} = 0$ | 5 % | Upstream estimator (proposal); Run 3 adds high-drain row |
| `rms_log_id` | RMS log-current difference (decade) on common gate grid where silicon and all five corner current densities exceed $10$ pA/µm | $v = 0.10$ V, $V_{BS} = 0$ | 0.05 decade | Upstream proposal, absent from extractor |
| `dibl` | $1000(p\,\text{vt\_lin\_cc} - p\,\text{vt\_sat\_cc})/(3.3 - 0.10)$ in mV/V | $V_{BS} = 0$ | report only | Run 3 (upstream denominator $5.0 - 0.10$ V; same sign convention) |
| `rsd_eff` | least-squares intercept of $1/j$ (1/A) versus drawn $L$ (µm) at fixed $W$ | $u = 3.3$ V, $v = 0.10$ V, $V_{BS} = 0$ | 10 % | Upstream proposal, absent from extractor. Run 3 fixes bias and width-ladder membership (§6) |
| `isub` | peak magnitude of body current (A) versus gate voltage | $v = 3.3$ V, $V_{BS} = 0$ | factor 2 | Run 3 (upstream proposal at `5 V`); only where body has a pin (§9) |
| C(V) metrics | §8 | — | §8 | Run 3 (reachable domains and terminal pairs) |

Use the upstream second-order, three-sample derivative (central inside the grid, one-sided
at an endpoint) for $g_m$ and $g_{ds}$. Interpolate linearly between computed $g_m$ samples
at threshold-relative bias, and interpolate current at the specified gate bias on each
of the three local drain rows before computing $g_{ds}$ (§2). Constant-current thresholds
require two positive, resolved currents bracketing the criterion. Subthreshold fits require
at least three resolved samples in the stated window and a positive fitted slope.
Missing, unresolved or out-of-domain inputs make the affected metric unavailable.
Extrapolation and sign reversal of erroneous drain current are excluded.

Gate leakage is not compared (the card has `IGCMOD = 0`).

## 4. Verdicts

### 4.1 Three classes, evaluated in order

For each metric, with the measured value $x$ and the typical-card value $x_{TT}$:

1. **Agree** — $\|x - x_{TT}\|$ within the tolerance of §3.
2. **Same process** — outside the tolerance, but inside the **combined range**: the lowest lower
   bound and the highest upper bound of (a) the published electrical-spec window and (b) the
   five-corner envelope of the card (`typical`, `ff`, `ss`, `fs`, `sf`) at the same geometry and
   bias. The record says which one sets each side (`spec`, `envelope`, `hull`).
3. **Disagree** — outside the combined range.

A metric whose combined range lies entirely inside its tolerance band has an empty *Same process*
class: a value outside tolerance is *Disagree*.

**Which bounds apply.** The PDK publishes `VT0`, `Idsat`, `Ioff` for the spec devices
(`NE2` n `10/0.6`, `PE2` p `10/0.5`). `Idsat` is specified at $|V_{GS}| = |V_{DS}| = 5$ V and
`Ioff` at $V_{GS} = 0$, $|V_{DS}| = 5.5$ V and $25$ °C. The published `VT0` definition has no
bias or current criterion; upstream uses `vt_lin_maxgm` at $|V_{DS}| = 0.10$ V as a proxy.
The die contains neither spec geometry (§5), and the Run 3 `Idsat` and `Ioff` biases differ.
Run 3 I-V metrics use the corner envelope generated from the five card sections at each
specimen's geometry and bias. C(V) plateaus also use the oxide-capacitance spec where it
applies (§8.4). The analysis publishes the bounds used for each metric.
The spec windows are kept as a reference column: `VT0` $0.58/0.70/0.82$ V (n),
$-0.96/-0.83/-0.70$ V (p); `Idsat` $400/500/600$ µA/µm (n), $-280/-240/-200$ (p); `Ioff`
$\le 10$ pA/µm; `COX (Poly) 6V` $1.8/2.3/2.8$ fF/µm².

### 4.2 Measurement uncertainty

The verdict is evaluated on the measured $95$ % interval. If the interval lies inside a class,
that is the verdict. If it straddles a class boundary, the verdict is the **worse** class and the
record carries a `boundary` flag; flagged counts are reported with the verdicts so that no
agreement is over-claimed.

### 4.3 Roll-up

Metrics with numerical tolerances vote at the level where they are extracted. Each
`vt_rolloff` or `rsd_eff` result gets one verdict on its width ladder (§6). Count each such
result once in the ladder summary and exclude it from all curve and geometry verdicts.

`vt_lin_cc`, `vt_sat_cc` and `dibl` are
report-only diagnostics with no pass/fail tolerance. Their values and available corner bounds
are reported. The constant-current thresholds remain inputs to the voting `body_effect` metric.

For relative tolerances use $|x_{TT}|$ as the denominator (zero reference implies zero-width
tolerance); for `isub` the tolerance band is $[x_{TT}/2, 2x_{TT}]$. For `rms_log_id`, $x$ is
the RMS log difference from TT, $x_{TT} = 0$, and the corner range is the min–max of the
five curves' RMS log differences from TT on the identical resolved gate samples selected
for the measured comparison. If none qualify, this metric is unavailable.

Single-specimen metric verdicts roll up to a **curve** verdict (one $I_D$-$V_G$ or C(V) curve: the worst of its
eligible voting metrics), then to a **geometry** verdict (the worst of its curves).
Unavailable metrics and report-only diagnostics (§9) are counted and reported beside the
verdict, without votes. A partial curve can vote on fully defined metrics in its reachable
domain (§8.5). If no voting metric has a usable comparison, report `No reference` with
the reason recorded. This reporting state has no rank among the three verdict classes.

### 4.4 Worked examples

Reference values are upstream's committed typical and five-corner results for the spec device
`nfet_05v0` `10/0.6` (`vt_lin_maxgm`, $V_{DS} = 0.10$ V, $25$ °C), using upstream's
`VT0` proxy convention in §4.1. The spec is $0.58$–$0.82$ V, the typical is $0.7184$ V and
the envelope is $0.5849$–$0.8446$ V, so the combined range is $[0.58, 0.8446]$ V (the spec sets the lower side, the envelope the upper).
Measured values are hypothetical.

| Case | Measured `vt_lin_maxgm` | From typical | In combined range | Verdict |
|---|---|---|---|---|
| Agree | $0.725$ V | $6.6$ mV $\le 10$ mV | yes | **Agree** |
| Same process | $0.835$ V | $117$ mV $> 10$ mV | yes ($\le 0.8446$) | **Same process** (envelope-set side) |
| Disagree | $0.860$ V | $142$ mV $> 10$ mV | no ($> 0.8446$) | **Disagree** |
| No reference | code `368` (`0.9 × 1.80`, thin-oxide native) | — | — | **No reference**: no card, no envelope |

A Run 3 specimen such as code `294` (`8 × 0.70`) uses the same rule with the envelope generated
at its own geometry and no spec window.

## 5. Geometry Overlap with the Upstream Comparison Set

Upstream compares `W = 10 µm` at $L = 10, 2, 1, 0.7$ and $L_{\min}$ (`0.6` n, `0.5` p), plus
`1.6/0.7`, with calibration on $L = 10, 2, L_{\min}$ and holdouts at $L = 0.7$, $1$ and `1.6/0.7`.
The die is frozen, so this section only fixes how directly the two datasets can be laid side by
side.

### 5.1 Frozen `nfet_06v0` and `pfet_06v0` specimens (drawn $W \times L$, µm, `nf = 1`)

| $W$ | `nfet_06v0` codes | $L$ | `pfet_06v0` codes | $L$ |
|---|---|---|---|---|
| 0.5 | `249–258` | 0.70, 1.03, 1.28, 1.78, 3.28, 5.28, 7.28, 10.28, 15.28, 20.28 | `305–314` | 0.55, 0.88, 1.13, 1.63, 3.13, 5.13, 7.13, 10.13, 15.13, 20.13 |
| 0.6 | `259–265` | 0.70, 0.98, 1.28, 3.28, 5.28, 15.28, 20.28 | `315–321` | 0.55, 0.83, 1.13, 3.13, 5.13, 15.13, 20.13 |
| 0.8 | `266–270` | 0.70, 1.03, 1.28, 1.78, 5.28 | `322–326` | 0.55, 0.88, 1.13, 5.13, 7.13 |
| 1 | `271–279` | 0.70, 1.03, 1.28, 1.78, 3.28, 5.28, 7.28, 10.28, 20.28 | `327–335` | 0.55, 0.88, 1.13, 1.63, 3.13, 5.13, 7.13, 10.13, 20.13 |
| 2 | `280–286` | 0.70, 1.03, 1.28, 1.78, 3.28, 5.28, 7.28 | `336–342` | 0.55, 0.88, 1.13, 1.63, 3.13, 5.13, 7.13 |
| 4 | `287–293` | 0.70, 1.03, 1.28, 1.78, 3.28, 5.28, 7.28 | `343–348` | 0.55, 0.88, 1.63, 3.13, 5.13, 7.13 |
| 8 | `294–300` | 0.70, 1.28, 3.28, 5.28, 7.28, 10.28, 20.28 | `349–355` | 0.55, 1.13, 3.13, 5.13, 7.13, 10.13, 20.13 |
| 20 | `301–304` | 0.70, 1.78, 10.28, 20.28 | `356–360` | 0.55, 1.13, 5.13, 10.13, 20.13 |
| isolated | `409` `0.5 × 1.28`, `410` `1 × 1.28`, `411` `0.5 × 0.70`, `412` `1 × 0.70` | | `413` `0.5 × 1.13`, `414` `1 × 1.13`, `415` `0.5 × 0.55`, `416` `1 × 0.55` | |

### 5.2 Mapping of each upstream target

Status: **exact** (same drawn $W$ and $L$), **bracketed** (the target lies strictly between two
frozen specimens; both are named), **unavailable** (no frozen specimen on one side). The die has
no $W = 10$ or $W = 1.6$ device, so **no upstream target is exact**; $W = 10$ is bracketed by
$W = 8$ and $W = 20$ and currents are compared per micrometre.

| Upstream target | `nfet_06v0` | Status | `pfet_06v0` | Status |
|---|---|---|---|---|
| `10/` $L_{\min}$ (`0.6` n, `0.5` p) | none: shortest drawn $L$ is `0.70` (`249`, `259`, `266`, `271`, `280`, `287`, `294`, `301`); bin `.1` ($0.60$–$0.70$) is unsampled | **unavailable** | none: shortest drawn $L$ is `0.55` (`305` … `356`) | **unavailable** |
| `10/0.7` | `294` (`8 × 0.70`), `301` (`20 × 0.70`): $L$ exact | **bracketed** ($W$ 8/20) | `349` (`8 × 0.55`) – `350` (`8 × 1.13`); `356` – `357` | **bracketed** |
| `10/1` | `294` (`8 × 0.70`) – `295` (`8 × 1.28`); `301` (`20 × 0.70`) – `302` (`20 × 1.78`) | **bracketed** | `349` (`8 × 0.55`) – `350` (`8 × 1.13`); `356` – `357` | **bracketed** |
| `10/2` | `295` (`8 × 1.28`) – `296` (`8 × 3.28`); `302` – `303` | **bracketed** | `350` (`8 × 1.13`) – `351` (`8 × 3.13`); `357` – `358` | **bracketed** |
| `10/10` | `298` (`8 × 7.28`) – `299` (`8 × 10.28`, nearest, `2.8 %` long); `303` (`20 × 10.28`) | **bracketed** | `353` (`8 × 7.13`) – `354` (`8 × 10.13`, nearest, `1.3 %` long); `359` | **bracketed** |
| `1.6/0.7` | `271` (`1 × 0.70`) – `280` (`2 × 0.70`): $L$ exact | **bracketed** ($W$ 1/2) | $W$: `327`/`328` (`1 × 0.55`/`0.88`) – `336`/`337` (`2 × 0.55`/`0.88`) | **bracketed** ($W$ and $L$) |

The isolated codes `411`/`412` duplicate array `249`/`271` at the same drawn $W \times L$ in a
different layout (deep N-well, guard ring, `0.52 µm` diffusion length), as do `415`/`416` with
`305`/`327`. They are the built-in layout control for the `stress` tag (§7).

### 5.3 Shared bias domain for side-by-side plots

| $\|V_{SB}\|$ | Upstream | Run 3 (source offset $1.0$ / $2.0$ V keeps every terminal $\le 3.3$ V) | Shared |
|---|---|---|---|
| `0` | $\|V_{GS}\|, \|V_{DS}\| \in [0, 5]$ V | $[0, 3.3]$ V | $[0, 3.3]$ V |
| `1.0 V` | $[0, 5]$ V | $[0, 2.3]$ V | $[0, 2.3]$ V |
| `2.0 V` | $[0, 5]$ V | $[0, 1.3]$ V (threshold extraction only) | $[0, 1.3]$ V, partial |

Mirrored for p-channel. Upstream curves are truncated to the shared domain. Upstream metrics at
`5 V` and `5.5 V` are not plotted; their Run 3 substitutes (§3) are compared by name only and
are flagged noncomparable in value (§9). Temperatures are not forced to match: upstream is
`25 °C`, Run 3 uses its recorded temperature, and the card is evaluated at each.

## 6. Calibration and Validation Sets

**Rule.** Any quantity fitted to silicon (a $V_T$ offset, a mobility scale, a corner blend, the
blended thin-oxide native model) is fitted on the **calibration** set only. The **validation**
set is every other specimen of the device; it is not looked at until the fit and any model
selection are frozen, and it is the evidence. The two sets are disjoint and named by code here.

For each modeled flavor, the two calibration specimens share a width and cover the mid- and
long-channel lengths listed below. For both `06v0` flavors, the `8 µm` ladder is the widest
with lengths near both `3 µm` and `10 µm` (§5.1). Every specimen
with $L \le 1.3\;\mu\text{m}$ is validation for all devices, which holds the bin edge and the short-channel
roll-off out of every fit.

| Device | Calibration (fit) | Validation (evidence), including the upstream holdout substitutes |
|---|---|---|
| `nfet_06v0` | `296` (`8 × 3.28`), `299` (`8 × 10.28`) | all others of `249–304`, `409–412`. Holdout substitutes: `W10/L0.7` → `294` (`8 × 0.70`); `W10/L1` → `295` (`8 × 1.28`, bracket `294`–`295`); `W1.6/0.7` → `271` (`1 × 0.70`) and `280` (`2 × 0.70`) |
| `pfet_06v0` | `351` (`8 × 3.13`), `354` (`8 × 10.13`) | all others of `305–360`, `413–416`. Holdout substitutes: `W10/L0.7` → `349` (`8 × 0.55`) – `350` (`8 × 1.13`); `W10/L1` → `350`; `W1.6/0.7` → `327`, `328`, `336`, `337` |
| `nfet_03v3` | `77` (`7 × 2.13`), `79` (`7 × 8.13`) | all others of `1–80`, `401–404` |
| `pfet_03v3` | `149` (`7 × 2.13`), `151` (`7 × 8.13`) | all others of `81–152`, `405–408` |
| `nfet_06v0_nvt` | `398` (`7.3 × 3.38`), `399` (`7.3 × 9.38`) | all others of `361–367`, `374–386`, `394–397`, `400` |
| thin-oxide native (no card; blended model fit) | `391` (`5.3 × 3.38`), `393` (`5.3 × 9.38`) | `387–390`, `392`, and the whole `W = 0.9` ladder `368–373` |

**Substitutions for the upstream holdouts.** The upstream calibration geometry $L_{\min}$ has
no Run 3 counterpart because the die's shortest $L$ is the n-channel bin edge (`0.70`), which
is held out here as it is upstream. The upstream mid calibration length (`2 µm`) is represented
by `3.28`/`3.13` µm. The upstream long calibration length (`10 µm`) is `10.28`/`10.13` µm drawn.

### Width-ladder metrics after the fit is frozen

On each die, group the active **array** codes in §6 by device flavor and exact drawn $W$
in the pinned structure map. Isolated FETs have a different layout (§5.2). Use the
following membership for silicon, TT and each of the other four corners. Evaluate each
corner across the whole ladder at the contributing specimens' recorded temperatures,
then take the min–max of the five resulting metric values (§4.1).

* For `vt_rolloff`, use the two codes at the flavor's shortest length and its available
  length nearest 10 µm, in that order. The drawn length pairs in µm are 0.28 and 8.13
  for both `03v3` enhancement flavors, 0.70 and 10.28 for `nfet_06v0`, 0.55 and 10.13
  for `pfet_06v0`, and 1.80 and 9.38 for the two native flavors. Both lengths must
  exist at the selected width and yield a resolved threshold.
* For `rsd_eff`, fit one unweighted straight line to $1/j$ versus $L$ using **every**
  code in the ladder at the §3 bias. Require at least three distinct lengths and a
  positive, resolved current at every selected length.
* If any required input is absent, report the ladder metric as unavailable. Propagate
  the contributing measurements' uncertainties through the difference or intercept
  for §4.2, retaining shared calibration uncertainties. The thin-oxide native ladder
  has no foundry reference (§9).

For the 8 µm `nfet_06v0` ladder, `vt_rolloff` uses codes `294` and `299`, and
`rsd_eff` uses `294–300`. Both results mix calibration and held-out specimens.
Compute all ladder results only after fitting and model selection are frozen. Record
the split of each contributing code. Only results whose inputs are all held out count
as independent validation evidence.

## 7. Mismatch Tags

Every *Same process* or *Disagree* metric carries one or more cause tags with the evidence.
Tags are upstream's, with the silicon-vs-model reading, plus two Run 3 tags. A metric may be
tagged `unresolved` when the evidence is inconclusive; the record then lists the candidate tags
and the measurement that would discriminate them.

| Tag | Meaning here | Expected signature (metrics) |
|---|---|---|
| `doping` | the card's channel, LDD, S/D or well doping differs from this lot | a $V_T$ offset common to all $L$ and $W$ at long channel; `body_effect`; `rsd_eff` |
| `oxide-qm` | the card's effective oxide (electrical versus physical, poly depletion, dark space) differs | C(V) plateaus offset with a correlated $\Delta V_T$; `gm_id` in moderate inversion |
| `mobility` | the card's mobility and its degradation differ | `id_lin`, `gm_peak`, `idsat` scaled together at fixed $V_T$; `gm_id` peak |
| `velsat` | the card's velocity saturation differs | `idsat` low relative to `id_lin`; `gds_sat` |
| `rsd` | the card's S/D resistance differs, or a de-embedding residual remains | high-$V_{GS}$ `id_lin` low; $1/I_D$ versus $L$ intercept; `gm` roll-off at high $V_{GS}$; stronger at narrow $W$ |
| `geometry-2d` | STI narrow-width and corner effects | narrow-$W$ $V_T$ shift; $I_D/W$ versus $W$ (`W1`/`W2` against `W8`/`W20`) |
| `stress` | STI/length-of-diffusion stress differs between the card's defaults and the layout | `id_lin`/`gm_peak` dependent on S/D length: isolated `411`/`412`/`415`/`416` against array `249`/`271`/`305`/`327` at equal $W \times L$ |
| `spice-fit` | the binned, empirically fitted card is non-physical between bins | a kink in $V_T(L)$, $I_D(L)$ or `ss` at $L = 0.70\;\mu\text{m}$; `gm_id` shape in moderate inversion. Pre-tagged on every $L = 0.70$ n-channel code |
| `ii` | impact ionisation at high $V_{DS}$ | `isub` peak; `gds_sat` rise. Only where the body has a pin |
| `thermal` | self-heating during the sweep | `idsat` deficit scaling with power ($W = 20$, `W = 8` at $3.3$ V pre-tagged); negative `gds_sat`; dependence on dwell time |
| `numerics` | a failure of an acceptance check on either side | card evaluation flags; extraction noise where $I_D$ is near $F_{95}$; engine cross-check (`ngspice` against `Xyce`, `0.5 %`) |
| `fixture` (Run 3) | series switch resistance and its voltage dependence, de-embedding residual, cable and guard admittance, lead resistance | high-current metrics (`id_lin`, `idsat`, `rsd_eff`) biased low by a common factor across codes; `511` Short residual above $U_{95}$; current-range dependence |
| `leakage` (Run 3) | mux off-state leakage, pad and ESD background, Open-subtraction residual, switch GIDL | `ioff`; sub-threshold points; any point near $F_{95}$; `ss` steeper than the physical limit; floor at $V_{GS} = 0$; asymmetry between neighbours in a bank |
| `unresolved` | evidence inconclusive | candidate tags listed with the discriminating measurement |

Acceptance checks that must pass before a comparison counts (upstream's prerequisites, adapted):
the $510$/$511$ brackets close within $U_{95}$; the code passes the §2 symmetry
qualification sweep (Gummel symmetry, evidence on signed $V_{DS}$ taken from that sweep,
not from the forward-only main grid; a code that fails or lacks it has its voting I-V
metrics reported as `unqualified` and excluded from the verdict); the extracted $g_m/I_D$ is continuous in $V_{GS}$; and
the card simulation converged at every compared point.

## 8. C(V): Reference Curve per MOScap-Bank Code

### 8.1 Quasi-static versus high-frequency

The card's C(V) from a `cv` sweep (upstream: `1 MHz`, $V_{DS} = 0$) is the **quasi-static** curve
(`capMod = 2`). A MOS capacitor with only a body contact, measured with a small signal, gives
the **high-frequency** curve instead, which stays near its depletion minimum in inversion. A
structure whose source and drain supply the inversion charge follows the quasi-static curve;
upstream confirms this at `1 MHz` in 2D. Upstream's own conclusion is that a measured test
structure must be compared with the curve of its own contacts.

**Every active MOScap-bank code has source and drain.** Their physical model reference is
the quasi-static card curve; none requires the body-only high-frequency reference. The card's
quasi-static capacitance is frequency-independent. A measured difference between `10 kHz` and
`1 MHz` is reported as dispersion. The available measurement return determines which of those
model capacitances can actually be compared (§8.2–§8.3).

### 8.2 Measurement

The LCR meter drives the gate on pair 1 (`HCUR/HPOT`) and senses the return current at AC
ground on pair 2 (`LCUR/LPOT`). The primary capture uses `10 kHz` and `10 mV` RMS, with
`100 kHz` and `1 MHz` dispersion captures where the meter allows. A `10 mV` RMS sinusoid
peaks at $0.01\sqrt{2}=14.14$ mV, so gate DC setpoints are limited to $[0.02, 3.28]$ V,
which keeps the instantaneous gate voltage inside $[0.006, 3.294]$ V and within the §2
envelope. Pair 2 and body supplies carry no excitation and stay at $0$ or $3.3$ V.
The [pinned socket](https://github.com/2AMLogic/gf180-cryo-char/blob/e1da1b4cdc6bb19ebc96f4bbb734d8672e587768/design/moscap/moscap_bank.socket.json)
and the integrated [netlist](../ip/cryo_char_block/spice/cryo_char_block.spice) expose 20 gates
but only 17 pair-2 returns. On `417`, `421` and `423`, S/D/B are strapped to the shared VSS node,
which bypasses pair 2. Both captures are unavailable with the specified hookup. Their physical
model would be `Cgg` with S/D/B at VSS; a DUT measurement requires a separately qualified
VSS-return hookup.

For each of the 17 codes with a pair-2 return, capture two DC gate sweeps (`0.02 → 3.28` V);
$V_{DS}=0$. With $u=p V_{GS}$ as in §3, the trajectories are:

| Capture | Pair 2 (n / p) | $u$ domain | Body following pair 2 | Body fixed at VSS (n overlap) |
|---|---|---|---|---|
| A (inversion side) | 0 / 3.3 V | $+0.02$ to $+3.28$ V | $V_{BS}=0$ | $V_{BS}=0$ |
| B (accumulation side) | 3.3 / 0 V | $-3.28$ to $-0.02$ V | $V_{BS}=0$ | $V_{BS}=-3.3$ V |

Where a body is on pair 3, it is held at the same DC potential as pair 2 and is
AC-grounded through its supply. Code `418` has all non-gate terminals tied to pair 2.
These eight p-channel codes can be stitched across the $0.04$ V gap between
$u=-0.02$ V (Capture B) and $u=+0.02$ V (Capture A), at equal frequency and temperature.
No sample exists at $u=0$. Closure requires the measured step
$C_A(+0.02)-C_B(-0.02)$ to agree with the TT step between the same two points within the
combined $U_{95}$ of the two measurements. The stitched curve joins the two captures by
linear interpolation across the gap. If the closure check fails, the stitched metrics
are unavailable and the two raw captures are reported.

For `424–426`, `436–438` and `442–444`, the shared substrate fixes the body at VSS.
At $u=\pm 0.02$ V the two captures have different $V_{BS}$, so retain two curves at the two stated
body biases, each compared with its matching five-corner reference. Capture A can vote
on the inversion-side plateau and Capture B on the accumulation-side plateau, when
defined on its own trajectory (§8.4). Neither votes on a two-sided midpoint crossing.

### 8.3 Terminal table and reference

Model the five `40 × 40` µm MOS plates in parallel (one `nf = 1, m = 5` instance).
For every overlap code (`424–429`, `436–444`), instantiate ten parallel devices, each
with `nf = 1, m = 1` and the per-instance drawn $W,L$ listed below. For example,
`425` uses ten instances each of width 30 µm and length 0.38 µm, for 300 µm total
width. [Frozen bank netlist](https://github.com/2AMLogic/gf180-cryo-char/blob/e1da1b4cdc6bb19ebc96f4bbb734d8672e587768/design/moscap/moscap_bank.spice)

At each DC bias, apply the gate AC drive on pair 1. Set all other bias sources to AC
zero. Connect the positive terminal of the pair-2 sense voltage source to the DUT
return and its negative terminal to ground (`V2 return 0 DC <pair-2 bias> AC 0`).
Then $I_2=I(\mathrm{V2})$ is positive from the DUT into the sense source.
For the complex gate-to-return drive $v_{12}$ at frequency $f$, the reference in
farads is $C_{2\leftarrow1}=\operatorname{Im}(I_2/v_{12})/(2\pi f)$.
This sign gives positive capacitance for a capacitor between gate and return.

On `422` and all 15 overlap cells, pair 2 senses S/D only. Body current returns
through its own AC ground. On `418`, pair 2 senses S/D/B together, so the measured
capacitance is the full `Cgg`. The table gives the physical reference for the three
substrate-tied plates whose return bypasses pair 2.

| Code | Device | Physical contacts | Internal ties | Bank pins (pair) | Captures | Reference | Unavailable |
|---|---|---|---|---|---|---|---|
| `417` | `nfet_03v3` | G, S, D, B | S/D/B strapped at cell on the p-substrate | `s417_g` (1), `s417_sdb → sub` (VSS) | neither | physical `Cgg`, `nfet_03v3`, `m = 5`, S/D/B at VSS | both captures: no pair-2 return |
| `418` | `pfet_03v3` | G, S, D, B | S/D/B strapped at cell on its own N-well | `s418_g` (1), `s418_sdb` (2) | A + B | `Cgg`, `pfet_03v3`, `m = 5` | — |
| `421` | `nfet_06v0` | G, S, D, B | S/D/B strapped at cell on the p-substrate | `s421_g` (1), `s421_sdb → sub` (VSS) | neither | physical `Cgg`, `nfet_06v0`, `m = 5`, S/D/B at VSS | both captures: no pair-2 return |
| `422` | `pfet_06v0` | G, S, D, B | S/D tied; body separate on its own N-well | `s422_g` (1), `s422_sd` (2), `s422_b` (3) | A + B | $C_{2\leftarrow1}$, `pfet_06v0`, `m = 5`, body at pair-2 potential | full `Cgg` (the body is not on the return node) |
| `423` | `nfet_06v0_nvt` | G, S, D, B | S/D/B strapped at cell on the p-substrate | `s423_g` (1), `s423_sdb → sub` (VSS) | neither | physical `Cgg`, `nfet_06v0_nvt`, `m = 5`, S/D/B at VSS | both captures: no pair-2 return |
| `424` | `nfet_03v3` | G, S, D, B (guard ring) | S/D tied; body on the substrate | `s424_g` (1), `s424_sd` (2), `s424_b → sub` | A and B separately | $C_{2\leftarrow1}$, body at VSS; A: $V_{BS}=0$, B: $V_{BS}=-3.3$ V | full `Cgg`, stitched curve and two-sided midpoint crossings |
| `425`, `426` | `nfet_03v3` | G, S, D, B | S/D tied; body on the substrate | `*_g` (1), `*_sd` (2), `*_b → sub` | A and B separately | $C_{2\leftarrow1}$, body at VSS; A: $V_{BS}=0$, B: $V_{BS}=-3.3$ V | full `Cgg`, stitched curve and two-sided midpoint crossings |
| `427–429` | `pfet_03v3` | G, S, D, B | S/D tied; body separate on its own N-well | `*_g` (1), `*_sd` (2), `*_b` (3) | A + B | $C_{2\leftarrow1}$, body at pair-2 potential | full `Cgg` |
| `436–438` | `nfet_06v0` | G, S, D, B | S/D tied; body on the substrate | `*_g` (1), `*_sd` (2), `*_b → sub` | A and B separately | $C_{2\leftarrow1}$, body at VSS; A: $V_{BS}=0$, B: $V_{BS}=-3.3$ V | full `Cgg`, stitched curve and two-sided midpoint crossings |
| `439–441` | `pfet_06v0` | G, S, D, B | S/D tied; body separate on its own N-well | `*_g` (1), `*_sd` (2), `*_b` (3) | A + B | $C_{2\leftarrow1}$, body at pair-2 potential | full `Cgg` |
| `442–444` | `nfet_06v0_nvt` | G, S, D, B | S/D tied; body on the substrate | `*_g` (1), `*_sd` (2), `*_b → sub` | A and B separately | $C_{2\leftarrow1}$, body at VSS; A: $V_{BS}=0$, B: $V_{BS}=-3.3$ V | full `Cgg`, stitched curve and two-sided midpoint crossings |

Codes `419`, `420` and `430–435` are dropped in the structure map (no matching threshold implant)
and are not on the die. The ten devices in each overlap cell have the following per-instance
model inputs ($W \times L$, µm), listed by code.

`424` `0.36 × 0.38`, `425` `30 × 0.38`, `426` `30 × 0.28`, `427` `0.42 × 0.38`, `428` `30 × 0.38`,
`429` `30 × 0.28`, `436` `0.42 × 1.08`, `437` `30 × 1.08`, `438` `30 × 0.78`, `439` `0.42 × 0.93`,
`440` `30 × 0.93`, `441` `30 × 0.63`, `442` `0.80 × 2.18`, `443` `30 × 2.18`, `444` `30 × 1.88`.

Two TT model checks reproduce the hookup as small-signal AC analyses (the 10 mV is the
analysis amplitude, not an applied waveform, so the DC points are model evaluations and not
measurement setpoints; the gate point $3.30$ V is outside the §8.2 measurement range) at 25 °C, 10 kHz on the
`f6eeac7d` replay card. With $(V_G,V_2,V_B)$ denoting the gate, tied S/D node and
body potentials relative to ground, code `425` at $(3.30,0,0)$ V gives 576.38 fF.
Code `422` at $(2.80,3.30,3.30)$ V gives 81.37 fF with its body supply AC-grounded.

### 8.4 C(V) metric and bounds

Use capacitance in fF against $u=p V_{GS}$ in V, at the recorded temperature and frequency
(§2, §8.1–§8.3). The following adaptation of upstream's C(V) regions uses reachable
endpoints at $\pm 3.28$ V in place of its $\pm 5$ V endpoints. Use a gate step of at
most $50$ mV (66 equal intervals of $49.39$ mV per capture between $0.02$ and $3.28$ V in magnitude),
including both capture endpoints and evaluate the references on the same voltage
grid as the measurements. Crossings are linearly interpolated between adjacent samples.

* For a stitched curve, let $C_{acc}=C(-3.28\,\mathrm{V})$, $C_{inv}=C(+3.28\,\mathrm{V})$
  and $C_{min}$ be the minimum on that curve. The TT reference sets $u_{fb}$ at the fall
  to $0.9 C_{acc}$ before its minimum and $u_t$ at the rise to $(C_{min}+C_{inv})/2$
  after its minimum. If there are multiple crossings on one branch, use the one nearest
  the minimum.
* **Accumulation plateau** $u \le u_{fb}-1$ V and **inversion plateau**
  $u \ge u_t+1$ V: at every measured bias in each TT-defined plateau, compare the measured
  capacitance with TT (relative tolerance 5 %). For the nine fixed-body overlap codes,
  define only $u_t$ from TT Capture A using its own minimum on $[0.02,3.28]$ V and
  $C_{inv}=C_A(+3.28\,\mathrm{V})$, and only $u_{fb}$ from TT Capture B using its own
  minimum on $[-3.28,-0.02]$ V and $C_{acc}=C_B(-3.28\,\mathrm{V})$. Each eligible plateau
  is compared against the five corners at that capture's $V_{BS}$. A plateau requires
  the defining endpoint and crossing, plus at least one measured sample in the
  resulting plateau region.
* **Mid-capacitance crossings** use only the stitched curves. Each measured curve and
  each corner reference uses its own $C_{mid}=(C_{min}+C_{acc})/2$, with both endpoints
  present and the minimum inside the reachable interval. Find the crossing nearest the
  minimum on the depletion side ($u_{dep}$) and inversion side ($u_{inv}$).
  The tolerance on each is 50 mV (a proposal with no published standard). The endpoint,
  minimum and bracketing samples must exist for each compared curve and all five
  corners; otherwise the affected crossing is unavailable. This definition does not
  infer a measured $C_{acc}$ at $-5$ V from the model.
* Report the maximum relative error over the depletion region
  ($u_{fb}-1 < u < u_t+1$ V) as a diagnostic, where both limits exist. For a split
  trajectory, use the sampled region on the transition side of that capture's
  plateau boundary if defined. Diagnostics carry no voting tolerance.

The *Same process* window of a plateau is the combined range of the five-corner envelope
of terminal-specific capacitance at that bias and the published `COX (Poly) 6V` window
(`1.8/2.3/2.8` fF/µm²), mapped by the card's own bookkeeping (channel area plus overlap
and fringe for the measured pair). Apply the mapped spec only to measurable `06v0`
plateaus (`422`, `436–441`) where that terminal-specific mapping is defined. Where it
cannot be made, record the reason and use the envelope. The `3.3 V` Cox window is absent
from the pinned upstream source and the native device has none, so `418`, `424–429`
and `442–444` use the envelope alone. A crossing's window is the five-corner min–max
of that crossing voltage with the same reachable endpoint rule; no spec publishes one.

**Worked example.** At the upstream inversion endpoint ($V_{GS}=+5$ V, $V_{DS}=V_{BS}=0$ V,
`1 MHz`, `25 °C`), the `nfet_05v0` from §4.4 (drawn $W=10$ µm, $L=0.6$ µm) has typical
`cgg_inv_ff` of `16.70` fF. The 5 % tolerance band is `15.87–17.54` fF and the five-corner
envelope is `16.04–17.88` fF. Upstream's 1D mapping uses an effective C(V) area of
$0.492 \times 10 = 4.92$ µm² and a parasitic capacitance of `6.4542` fF at this bias.
Multiplying the Cox limits (`1.8` and `2.8` fF/µm²) by that area and adding the parasitic
capacitance gives `15.31–20.23` fF. The spec therefore sets both ends of the combined range.

| Hypothetical $C_{gg}$ at this bias | Verdict | Bound that decides it |
|---|---|---|
| 17.30 fF | **Agree** | Within 5 % of typical |
| 17.60 fF | **Same process** | Above tolerance, inside the corner envelope |
| 18.00 fF or 15.50 fF | **Same process** | Outside tolerance and the envelope, inside the mapped spec |
| 20.50 fF | **Disagree** | Above the combined upper bound of 20.23 fF |

These point examples assume negligible measurement uncertainty. Run 3 applies §4.2 at each
reachable bias and takes the worst point on each plateau.

For illustration of the endpoint change, truncating the same upstream typical `10/0.6`
`cv.csv` to $[-3.3,3.3]$ V (the nominal rail range; the in-rail Run 3 endpoints are $\pm 3.28$ V) gives $C_{acc}=14.30293$ fF and crossings at
$-0.75789$ and $+0.69495$ V, using the curve's own reachable minimum and midpoint.
The original $-5$ V endpoint gives $14.33169$ fF and crossings at $-0.75981$ and
$+0.69561$ V. The first calculation illustrates the Run 3 extraction rule on a
committed reference curve; actual silicon and each of the five reference corners
will supply their own reachable endpoints.

### 8.5 Partial references

Before measurement, compute the TT and five-corner reference curves on each code's
reachable trajectory and locate the eligible metric regions using §8.4. When a required
endpoint, minimum, crossing, measurement connection or local sample is absent, record
the affected metric as `unavailable` with its reason. A curve with some available voting
metrics and others unavailable is `partial`; the verdict covers only the fully defined
metrics. A plateau's verdict is the worst of its eligible points. Keep separate verdicts
for the two fixed-body trajectories, then take the worst available verdict for that
code (§4.3). Report the missing full Cgg and two-sided crossings without votes.
For `417`, `421` and `423`, all DUT C(V) metrics are unavailable with this hookup.

## 9. Unavailable and Noncomparable References

Every metric record carries a `reference_status`, its scope (specimen or width ladder)
and a voting or report-only designation:

| Status | Meaning | Run 3 cases |
|---|---|---|
| `available` | typical value and bounds exist at the compared bias, all needed inputs are present; voting metrics also have a tolerance | eligible §3 and §8 metrics; report-only diagnostic values with usable references |
| `partial` | some metrics of a curve or bias sweep are available but part of the comparison is unreachable | clipped `body_effect` sweep at $2.0$ V; nine split fixed-body overlap cells, with separate matched plateau comparisons where defined |
| `noncomparable` | an upstream metric exists but its definition differs at Run 3 bias or domain | `idsat` (upstream `5 V`), `ioff` (`5.5 V`), `gds_sat`, `gm` at `5 V`, `Cgd` at `5 V`, `isub` at `5 V`; PDK `Idsat` and `Ioff` windows; C(V) crossings using upstream's ±5 V endpoints |
| `unavailable` | no usable measurement/reference pair or required extraction inputs | thin-oxide native codes `368–373`, `387–393` (no card, no envelope); `isub` on n-channel array codes (no body pin); upstream $L_{\min}$ geometries and roll-off; all C(V) metrics on `417`, `421`, `423` (no pair-2 return); full Cgg with a separate body return; two-sided crossings on split trajectories; missing derivative neighbors or missing crossing/fit inputs |
| `not_applicable` | the metric is not defined for the structure | gate leakage (`IGCMOD = 0`); `BVDSS` (not swept) |

**Thin-oxide native NMOS (`368–373`, `387–393`).** `nfet_03v3_nvt_unofficial` is not a PDK
device and has no foundry model, so every I-V metric on these `13` codes is `No reference`
(§4.3). Their comparison is the blended `nfet_03v3` + `nfet_06v0_nvt` model of `Q2`, which is a
fit on the §6 calibration codes and is judged by cross-validation on the §6 validation codes.
Its errors are reported against the §3 tolerances for information; they are never a verdict
against a foundry model.

**Spec windows at other geometries.** The I-V windows for the spec devices appear as a
reference column at other geometries (§4.1). The per-area Cox window applies to the C(V)
plateaus identified in §8.4.

**Reporting.** For single-specimen metrics, publish one row per code, metric, bias trajectory,
temperature and frequency where applicable. Include value, $U_{95}$, typical, tolerance,
window with its setting side, verdict (if voting and defined), tags, voting/report-only
designation, `reference_status` and reason.
Use a separate table for `vt_rolloff` and `rsd_eff`, keyed by die, flavor, drawn width and
metric. Record the contributing codes, their calibration/validation assignments, temperatures
and the same value, uncertainty, bounds and verdict fields. Unavailable metrics, diagnostics,
`No reference` and `partial` rows are counted alongside votes within their own scope.

## 10. Reproduction of the Source Tables

```sh
# Frozen geometries and terminal table (macro repository at the pinned revision)
git show e1da1b4cdc6bb19ebc96f4bbb734d8672e587768:spec/structure-map.md
git show e1da1b4cdc6bb19ebc96f4bbb734d8672e587768:design/moscap/README.md
git show e1da1b4cdc6bb19ebc96f4bbb734d8672e587768:design/moscap/moscap_bank.spice
git show e1da1b4cdc6bb19ebc96f4bbb734d8672e587768:design/moscap/moscap_bank.socket.json
git show e1da1b4cdc6bb19ebc96f4bbb734d8672e587768:layout/block/v2/manifest.json   # 386 active codes, cut_codes []
# Upstream method, tolerances, windows and committed reference values
git show 22ca66f:docs/comparison/agreement.md
git show 22ca66f:docs/comparison/cv-agreement.md
git show 22ca66f:src/gf180tcad/metrics.py
git show 22ca66f:docs/comparison/pdk-spec-check.md
git show 22ca66f:results/spice/envelope.json
# Inversion endpoint and inputs to the Cox mapping in §8.4
git show 22ca66f:results/spice/ngspice/typical/nfet_05v0/w10p0_l0p60/metrics.json
git show 22ca66f:results/spice/ngspice/typical/nfet_05v0/w10p0_l0p60/cv.csv
git show 22ca66f:data/process/nfet_05v0.toml
git show 22ca66f:src/gf180tcad/tcad/moscap1d.py  # cv_geometry_um and parasitic_ff
# Card bins and corners at the die's PDK revision (record the hash before any verdict)
grep -n '^\.model nfet_06v0\|^\.model pfet_06v0\|^\.lib ' "$PDK_ROOT/gf180mcuD/libs.tech/ngspice/sm141064.ngspice"
```
