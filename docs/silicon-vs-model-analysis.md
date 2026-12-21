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
  `.subckt` wrappers around the `nfet_06v0` and `pfet_06v0` `.model` cards that differ only in
  the mismatch parameter, so one comparison covers both names. Upstream compares `05v0`; the Run 3
  specimens are `06v0` PCells. The mismatch coefficients are `par_vth = 0.01155` V·µm (n) and
  `0.01051` V·µm (p); errors are also reported divided by
  $\sigma_{\Delta V_T} = A_{V_T}/\sqrt{W L}$ with $W_{\text{eff}} = W + 0.5\;\mu\text{m}$ and
  $L_{\text{eff}} = L - 0.4\;\mu\text{m}$, as the card draws them.
* **Bins.** `nfet_06v0.0` covers $L \in [0.70, 50.001]\;\mu\text{m}$ and $W \in [0.30, 100.001]\;\mu\text{m}$;
  `nfet_06v0.1` covers $L \in [0.60, 0.70]\;\mu\text{m}$. `pfet_06v0.0` is a single bin from
  $L = 0.50\;\mu\text{m}$. The n-channel bin edge at $L = 0.70\;\mu\text{m}$ is sampled by the die (§5) and is
  pre-tagged `spice-fit` (§7).
* **Corners.** Five card sections: `typical`, `ff`, `ss`, `fs`, `sf`. `nfet_06v0_nvt` carries
  the same five.
* **Instance parameters.** The primary reference is the card with the PDK default instance
  parameters at the specimen's drawn `W`, `L`, `nf` and `m`, which is upstream's only reference
  and the condition the committed macro netlists use. An optional secondary reference with
  source/drain areas and perimeters taken from the PCell layout may be added; its difference from
  the primary is attributed to `stress` or `rsd` and is never a verdict on its own.
* **Revision check.** The bin limits and wrapper lines above were read from the `gf180mcuD`
  card at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, the revision the macro
  repository pins for its replay, because that is the copy cached on the analysis host. Upstream
  compared two open_pdks revisions and found all transistor sections byte-identical (only the
  resistor section `res` differs). Before any verdict, the `05v0`, `06v0` and `06v0_nvt` sections
  of the card at `90e033ba` are hashed and diffed against this copy, and any difference is
  recorded as a deviation.

## 2. Measurement Side (Frozen)

* **Envelope.** Every Kelvin pair is held within $0$–$3.3$ V ($\le V_{DD} + 0.30$ V) with
  $V_{DD} = D_{VDD} = 3.3$ V nominal. No terminal goes negative. The thin-oxide native codes
  `368–373, 387–393` are clamped by `wsboard` regardless of the caller.
* **Terminals.** Array FET: pair 1 drain, 2 gate, 3 source. An n-channel array body is the
  p-substrate at VSS and has no pin; a p-channel array body is its own N-well on pair 4.
  Isolated FETs (`401–416`): pairs 1–4 with an independent body. The body is never forced
  against the substrate; array body bias is applied as a source offset.
* **Sweep.** 2D $(V_G \times V_D)$ hardware `LIST` sweeps at about `21 ms` per point, de-embedded
  against the on-die `510` Open and `511` Short brackets and the `cal_cob` Open, in the dark,
  LEDs off, `CLK` at `0 Hz`. So that every §3 metric is extractable, the grid must contain a
  $V_{DS} = 0.10$ V row and the $3.3$ V rail row (intermediate rows as the point budget allows),
  and must resolve $V_G$ to $50$ mV or better across $V_T \pm 0.3$ V, with linear interpolation
  between points (upstream's grid and extraction). Each point carries the corrected current, the
  corrected $V_{DS}$, the resolved flag $|I_{\text{corr}}| > F_{95}$, the expanded uncertainty
  $U_{95}$ and the `LM75B` temperature.
* **Temperature.** Upstream's reference is `25 °C`. Run 3 compares at the `LM75B` temperature
  recorded with each point: the card is evaluated at that temperature (its supported range is
  $-40$ to $+125$ °C), and the temperature uncertainty enters $U_{95}$.

## 3. Metric Definitions

Each metric is extracted from the measured surface and from the card simulated at the same
geometry, bias and temperature. "Upstream" marks a definition reused unchanged; "Run 3" marks a
definition changed because the upstream bias is outside the envelope. Units are as upstream:
volts, A, S, and per-micrometre currents for spec comparison.

| Metric | Definition | Bias | Tolerance | Upstream / Run 3 |
|---|---|---|---|---|
| `vt_lin_maxgm` | $V_{GS}$ at the extrapolated peak-$g_m$ intercept, $V_{DS} = 0.10$ V | $V_{SB} = 0$ | 10 mV (stretch 7) | Upstream |
| `vt_lin_cc` | $V_{GS}$ at $I_D = 100$ nA·$W/L$, $V_{DS} = 0.10$ V | $V_{SB} = 0$ | reported with `vt_lin_maxgm` | Upstream |
| `vt_sat_cc` | $V_{GS}$ at $I_D = 100$ nA·$W/L$, $V_{DS} = 3.3$ V | — | reported | Run 3 (upstream `5 V`) |
| `vt_rolloff` | $\text{vt\_lin\_maxgm}(L_{\min}) - \text{vt\_lin\_maxgm}(L \approx 10\;\mu\text{m}$) at one $W$ | $V_{DS} = 0.10$ V | 10 mV | Run 3 ($L_{\min}$ is `0.70/0.55`, §5) |
| `body_effect` | $\Delta V_T$ (`vt_lin_cc`, as upstream extracts it) under reverse body bias | $\|V_{SB}\| = 1.0$ V (primary) and $2.0$ V (upstream point, clipped §5) | 10 mV | Run 3 adds the `1.0 V` point |
| `id_lin` | $I_D/W$ at $V_{GS} = V_T + 0.5$ V, $V_{DS} = 0.10$ V | $V_{SB} = 0$ | 3 % | Upstream |
| `idsat` | $I_D/W$ at $\|V_{GS}\| = \|V_{DS}\| = 3.3$ V | $V_{SB} = 0$ | 5 % (stretch 3) | Run 3 (upstream `5 V`; the PDK `Idsat` spec does **not** bound it) |
| `gm_vt`, `gds_vt`, `gm_id` | $g_m$, $g_{ds}$, $g_m/I_D$ at $V_{GS} = V_T + 0.15$ V | $V_{DS} = 0.10$ V and $3.3$ V | 10 % | Upstream |
| `gm_peak` | peak $g_m$ on the linear $I_D$-$V_G$ curve | $V_{DS} = 0.10$ V | 10 % | Upstream (as extracted) |
| `gds_sat` | $g_{ds}$ at $\|V_{GS}\| = 3.3$ V | $\|V_{DS}\| = 3.3$ V | 10 % | Run 3 (upstream `5 V`) |
| `ioff` | $I_D/W$ at $V_{GS} = 0$ | $\|V_{DS}\| = 3.3$ V | 30 % | Run 3 (upstream `5.5 V`; the PDK `Ioff` spec does **not** bound it) |
| `ss` | subthreshold slope, minimum over the sub-threshold $V_G$ range | $V_{DS} = 0.10$ V and $3.3$ V | 5 % | Upstream (proposal) |
| `rms_log_id` | RMS error of $\log_{10} I_D$ for $I_D > 10$ pA/µm | $V_{DS} = 0.10$ V | 0.05 decade | Upstream (proposal) |
| `dibl` | $[\text{vt\_sat\_cc} - \text{vt\_lin\_cc}]/\Delta V_{DS}$ in mV/V | $0.10 \to 3.3$ V | reported | Run 3 (upstream normalises to `5 V`) |
| `rsd_eff` | intercept of $1/I_D$ versus $L$ at fixed $W$ | $V_{GS} = 3.3$ V, $V_{DS} = 0.10$ V | 10 % | Run 3 (upstream `5 V`) |
| `isub` | peak body current versus $V_G$ | $\|V_{DS}\| = 3.3$ V | factor 2 | Run 3 (upstream `5 V`); only where the body has a pin (§9) |
| C(V) metrics | §8 | — | §8 | Upstream |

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

**Which bounds apply.** The PDK publishes `VT0`, `Idsat`, `Ioff` only for the spec devices
(`NE2` n `10/0.6`, `PE2` p `10/0.5`) at $5$ V bias. Those windows bound a metric only at that
geometry and bias, which the die does not contain (§5), and at the Run 3 bias points they are not
applicable. Run 3 I-V metrics use the corner envelope generated from the five card sections at
each specimen's geometry and bias. C(V) plateaus also use the oxide-capacitance spec where it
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

Metric verdicts roll up to a **curve** verdict (one $I_D$-$V_G$ or C(V) curve: the worst of its
metrics), then to a **geometry** verdict (the worst of its curves). Metrics with an unavailable
reference (§9) do not vote but are counted and reported next to the verdict. A specimen with no
reference for any metric is reported as `No reference`, which is a reporting state and not a
verdict class.

### 4.4 Worked examples

Reference values are upstream's committed typical and five-corner results for the spec device
`nfet_05v0` `10/0.6` (`vt_lin_maxgm`, $V_{DS} = 0.10$ V), so the `VT0` spec window applies; the
spec is $0.58$–$0.82$ V, the typical is $0.7184$ V and the envelope is $0.5849$–$0.8446$ V, so
the combined range is $[0.58, 0.8446]$ V (the spec sets the lower side, the envelope the upper).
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
the $510$/$511$ brackets close within $U_{95}$; the de-embedded $I_D$-$V_{DS}$ curve is smooth
through $V_{DS} = 0$ (Gummel symmetry); the extracted $g_m/I_D$ is continuous in $V_{GS}$; and
the card simulation converged at every compared point.

## 8. C(V): Reference Curve per MOScap-Bank Code

### 8.1 Quasi-static versus high-frequency

The card's C(V) from a `cv` sweep (upstream: `1 MHz`, $V_{DS} = 0$) is the **quasi-static** curve
(`capMod = 2`). A MOS capacitor with only a body contact, measured with a small signal, gives
the **high-frequency** curve instead, which stays near its depletion minimum in inversion. A
structure whose source and drain supply the inversion charge follows the quasi-static curve;
upstream confirms this at `1 MHz` in 2D. Upstream's own conclusion is that a measured test
structure must be compared with the curve of its own contacts.

**Every active MOScap-bank code has source and drain.** None is body-only, so the quasi-static
card curve is the reference for all of them and the high-frequency reference is needed by none.
The card's quasi-static capacitance is frequency-independent, so the reference needs no
frequency conversion. A measured difference between `10 kHz` and `1 MHz` on these
source/drain-fed structures is reported as dispersion, never absorbed into the reference.

### 8.2 Measurement

The LCR meter connects `HCUR/HPOT` to pair 1 (gate) and `LCUR/LPOT` to pair 2 (return node), so
it measures only the current returning through pair 2. Primary frequency `10 kHz`, amplitude
`10 mV` RMS, with `100 kHz` and `1 MHz` dispersion captures where the meter allows. Each code is
captured over two DC sweeps of the gate (`0 → 3.3` V), because no terminal may go negative:

* **Capture A (inversion side):** return node at `0 V` (n-channel) or `3.3 V` (p-channel), so
  $V_{GS}$ runs `0 → +3.3` V (n) or `0 → −3.3` V (p).
* **Capture B (accumulation side):** return node at the opposite rail, so $V_{GS}$ runs the other
  way. The two captures share the $V_{GS} = 0$ point and are stitched there.

Where a body is on pair 3, it is held at the same DC potential as pair 2 ($V_{BS} = 0$) and is
AC-grounded through its supply.

### 8.3 Terminal table and reference

Geometry is per plate or per finger; MOS capacitors are five parallel `40 × 40` plates
(`nf = 1` each, `m = 5`), overlap cells one ten-finger device (`nf = 10`). "Reference" is the
card's quasi-static capacitance for the **measured terminal pair** at the code's own geometry:
`Cgg` where every non-gate terminal is on the return node, otherwise `Cgs + Cgd` with the body
AC-grounded at its DC bias.

| Code | Device | Physical contacts | Internal ties | Bank pins (pair) | Captures | Reference | Unavailable |
|---|---|---|---|---|---|---|---|
| `417` | `nfet_03v3` | G, S, D, B | S/D/B strapped at cell on the p-substrate | `s417_g` (1), `s417_sdb → sub` (2) | A only | `Cgg`, `nfet_03v3`, `m = 5` | accumulation side: the return node is the substrate at VSS and cannot be raised |
| `418` | `pfet_03v3` | G, S, D, B | S/D/B strapped at cell on its own N-well | `s418_g` (1), `s418_sdb` (2) | A + B | `Cgg`, `pfet_03v3`, `m = 5` | — |
| `421` | `nfet_06v0` | G, S, D, B | S/D/B strapped at cell on the p-substrate | `s421_g` (1), `s421_sdb → sub` (2) | A only | `Cgg`, `nfet_06v0`, `m = 5` | accumulation side, as `417` |
| `422` | `pfet_06v0` | G, S, D, B | S/D tied; body separate on its own N-well | `s422_g` (1), `s422_sd` (2), `s422_b` (3) | A + B | `Cgs + Cgd`, `pfet_06v0`, `m = 5`, body at pair-2 potential | full `Cgg` (the body is not on the return node) |
| `423` | `nfet_06v0_nvt` | G, S, D, B | S/D/B strapped at cell on the p-substrate | `s423_g` (1), `s423_sdb → sub` (2) | A only | `Cgg`, `nfet_06v0_nvt`, `m = 5` | accumulation side, as `417`; with $V_T \approx 0$ the depletion-side crossing is also expected below `0 V` (decided from the typical curve, §8.5) |
| `424` | `nfet_03v3` | G, S, D, B (guard ring) | S/D tied; body on the substrate | `s424_g` (1), `s424_sd` (2), `s424_b → sub` | A + B (S/D raised) | `Cgs + Cgd`, `nf = 10`, body at VSS | — |
| `425`, `426` | `nfet_03v3` | G, S, D, B | S/D tied; body on the substrate | `*_g` (1), `*_sd` (2), `*_b → sub` | A + B | `Cgs + Cgd`, `nf = 10` | — |
| `427–429` | `pfet_03v3` | G, S, D, B | S/D tied; body separate on its own N-well | `*_g` (1), `*_sd` (2), `*_b` (3) | A + B | `Cgs + Cgd`, `nf = 10`, body at pair-2 potential | full `Cgg` |
| `436–438` | `nfet_06v0` | G, S, D, B | S/D tied; body on the substrate | `*_g` (1), `*_sd` (2), `*_b → sub` | A + B | `Cgs + Cgd`, `nf = 10` | — |
| `439–441` | `pfet_06v0` | G, S, D, B | S/D tied; body separate on its own N-well | `*_g` (1), `*_sd` (2), `*_b` (3) | A + B | `Cgs + Cgd`, `nf = 10`, body at pair-2 potential | full `Cgg` |
| `442–444` | `nfet_06v0_nvt` | G, S, D, B | S/D tied; body on the substrate | `*_g` (1), `*_sd` (2), `*_b → sub` | A + B | `Cgs + Cgd`, `nf = 10` | — |

Codes `419`, `420` and `430–435` are dropped in the structure map (no matching threshold implant)
and are not on the die. The drawn finger geometries are in the pinned per-code table
(`424` `0.36 × 0.38`, `425` `30 × 0.38`, `426` `30 × 0.28`, `427` `0.42 × 0.38`, `428` `30 × 0.38`,
`429` `30 × 0.28`, `436` `0.42 × 1.08`, `437` `30 × 1.08`, `438` `30 × 0.78`, `439` `0.42 × 0.93`,
`440` `30 × 0.93`, `441` `30 × 0.63`, `442` `0.80 × 2.18`, `443` `30 × 2.18`, `444` `30 × 1.88`,
all µm).

### 8.4 C(V) metric and bounds

Upstream's metric is reused on the reference curve of each code, in $u = \text{polarity} \times V_{GS}$:

* $u_{fb}$ is where the card's $C$ falls to $0.9\,C_{acc}$, $C_{acc} = C(u = -5\,\text{V})$ on the card; $u_t$ is where it rises from its minimum to $(C_{\min} + C_{inv})/2$.
* **Accumulation plateau** $u \le u_{fb} - 1$ V and **inversion plateau** $u \ge u_t + 1$ V: maximum $|\Delta C|/C$ over the measured part of each plateau $\le 5$ %.
* **Mid-capacitance crossings**: each curve crosses its own $C_{mid} = (C_{\min} + C_{acc})/2$ on the depletion side ($u_{dep}$) and the inversion side ($u_{inv}$); $|\Delta u_{dep}|, |\Delta u_{inv}| \le 50$ mV (a proposal with no published standard).
* The depletion-region error is reported, not judged. A code's C(V) verdict is the worst of its four.

The *Same process* window of a plateau is the combined range of the five-corner envelope of the
terminal-specific capacitance at that bias and the published `COX (Poly) 6V` window
(`1.8/2.3/2.8` fF/µm²) mapped by the card's own bookkeeping (channel area plus the card's
overlap and fringe term for the measured pair). The Cox spec bounds the `06v0` codes
(`421`, `422`, `436–441`) only: the `3.3 V` Cox window is not in the upstream source and the
native device has none, so for `417`, `418`, `424–429` (until the `3.3 V` page is transcribed with
the same provenance) and `423`, `442–444` the window is the envelope alone. A crossing's window
is the five-corner min–max of that crossing voltage; no spec publishes one.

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

### 8.5 Partial references

Before measurement, the typical card curve of each code is computed over the full $-5$ to $+5$ V
axis and the metric regions located on it. Any region or crossing that falls outside the
captures reachable for that code is reported `partial` (§9) with the unreachable part named;
it is not moved, redefined or extrapolated to fit the window.

## 9. Unavailable and Noncomparable References

Every metric record carries a `reference_status`:

| Status | Meaning | Run 3 cases |
|---|---|---|
| `available` | typical value, tolerance and window all exist at the compared bias | all §3 metrics at Run 3 bias on modeled devices; §8 where the region is reachable |
| `partial` | a reference exists but part of the definition is unreachable | `body_effect` at $2.0$ V (clipped domain); C(V) accumulation side of `417`, `421`, `423`; the native depletion side of `423` |
| `noncomparable` | an upstream metric exists but its bias is outside the envelope; the Run 3 substitute is a different point | `idsat` (upstream `5 V`), `ioff` (`5.5 V`), `gds_sat`, `gm` at `5 V`, `Cgd` at `5 V`, `isub` at `5 V`; the PDK `Idsat` and `Ioff` windows |
| `unavailable` | no reference of any kind | thin-oxide native codes `368–373`, `387–393` (no card, no envelope); `isub` on n-channel array codes (body is the substrate, no pin); `vt_rolloff` at upstream $L_{\min}$ (bin `.1` unsampled); upstream $L_{\min}$ geometries |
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

**Reporting.** A table row per code and metric: value, $U_{95}$, typical, tolerance, window with
its setting side, verdict, tags, `reference_status`, reason. `No reference` and `partial` rows are
counted in every summary so that an absent reference is never read as agreement.

## 10. Reproduction of the Source Tables

```sh
# Frozen geometries and terminal table (macro repository at the pinned revision)
git show e1da1b4cdc6bb19ebc96f4bbb734d8672e587768:spec/structure-map.md
git show e1da1b4cdc6bb19ebc96f4bbb734d8672e587768:design/moscap/README.md
git show e1da1b4cdc6bb19ebc96f4bbb734d8672e587768:layout/block/v2/manifest.json   # 386 active codes, cut_codes []
# Upstream method, tolerances, windows and committed reference values
git show 22ca66f:docs/comparison/agreement.md
git show 22ca66f:docs/comparison/pdk-spec-check.md
git show 22ca66f:results/spice/envelope.json
# Inversion endpoint and inputs to the Cox mapping in §8.4
git show 22ca66f:results/spice/ngspice/typical/nfet_05v0/w10p0_l0p60/metrics.json
git show 22ca66f:data/process/nfet_05v0.toml
git show 22ca66f:src/gf180tcad/tcad/moscap1d.py  # cv_geometry_um and parasitic_ff
# Card bins and corners at the die's PDK revision (record the hash before any verdict)
grep -n '^\.model nfet_06v0\|^\.model pfet_06v0\|^\.lib ' "$PDK_ROOT/gf180mcuD/libs.tech/ngspice/sm141064.ngspice"
```
