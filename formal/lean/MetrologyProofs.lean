/-
  SPDX-License-Identifier: Apache-2.0

  Machine-Checked Lean 4 Metrology De-Embedding, Estimator Uniqueness, and
  Offset-Cancellation Proofs (`formal/lean/MetrologyProofs.lean`).

  Formalizes over the exact rational field `QVal` (`num / den` with `den != 0`,
  zero external dependencies, `0 sorry`, `0` custom axioms) the core empirical
  parameter-extraction estimators from `docs/scientific-goals.md`:

    1. 2-Equation Switched-Capacitor `LC` Tank Estimator (`Q1` Blind-Spot #1):
       Closed-form recovery, positivity, existence, uniqueness, and complete
       independence from nominal PDK `C_MIM` of both `L` and `C_tot` from
       `w0^2 * L * C_tot = 1` and `w1^2 * L * (C_tot + dC_ref) = 1`.
    2. Areal-vs-Perimeter MIM Capacitance Decomposition (`Q2` `PeriMIMC1/2`):
       Exact `C_open` cancellation and unique Cramer closed-form recovery of
       `(C_A, C_P)` across two geometries `(A1, P1)` and `(A2, P2)` with
       `A1 * P2 - A2 * P1 != 0`.
    3. 4-Wire Kelvin Current-Reversal (`+-I`) Thermoelectric Offset Cancellation (`Q2`):
       Identical cancellation of arbitrary Seebeck / sense-amplifier offset `V_emf`
       via `(V_plus - V_minus) / (2 * I) = R_dut`, plus dual on-die Short-standard
       routing-resistance + dual-offset cancellation and `1:1` differential CBCM
       parasitic/leakage cancellation.
-/

namespace MetrologyProofs

/-- Exact formal rational number `num / den` (`den != 0`) for field-exact metrology proofs
    without external Mathlib dependencies. -/
structure QVal where
  num  : Int
  den  : Int
  hden : den ≠ 0

namespace QVal

/-- Field equality on `QVal`: `x.num / x.den = y.num / y.den <=> x.num * y.den = y.num * x.den`. -/
def Eqv (x y : QVal) : Prop :=
  x.num * y.den = y.num * x.den

/-- Strict positivity `x > 0` (`x.num / x.den > 0 <=> x.num * x.den > 0`). -/
def Pos (x : QVal) : Prop :=
  0 < x.num * x.den

/-- Strict ordering `x < y` (`y - x > 0`). -/
def Lt (x y : QVal) : Prop :=
  0 < (y.num * x.den - x.num * y.den) * (x.den * y.den)

def ofInt (n : Int) : QVal := ⟨n, 1, by decide⟩
def zero : QVal := ofInt 0
def one  : QVal := ofInt 1
def two  : QVal := ofInt 2

def neg (x : QVal) : QVal := ⟨-x.num, x.den, x.hden⟩

def add (x y : QVal) : QVal :=
  ⟨x.num * y.den + y.num * x.den, x.den * y.den,
   fun h => by
     rcases Int.mul_eq_zero.mp h with hx | hy
     · exact x.hden hx
     · exact y.hden hy⟩

def sub (x y : QVal) : QVal :=
  ⟨x.num * y.den - y.num * x.den, x.den * y.den,
   fun h => by
     rcases Int.mul_eq_zero.mp h with hx | hy
     · exact x.hden hx
     · exact y.hden hy⟩

def mul (x y : QVal) : QVal :=
  ⟨x.num * y.num, x.den * y.den,
   fun h => by
     rcases Int.mul_eq_zero.mp h with hx | hy
     · exact x.hden hx
     · exact y.hden hy⟩

def sq (x : QVal) : QVal := mul x x

def inv (x : QVal) (hne : x.num ≠ 0) : QVal :=
  ⟨x.den, x.num, hne⟩

def div (x y : QVal) (hne : y.num ≠ 0) : QVal :=
  ⟨x.num * y.den, x.den * y.num,
   fun h => by
     rcases Int.mul_eq_zero.mp h with hx | hy
     · exact x.hden hx
     · exact hne hy⟩

theorem eqv_refl (x : QVal) : Eqv x x := rfl

theorem eqv_symm {x y : QVal} (h : Eqv x y) : Eqv y x := h.symm

theorem eqv_trans {x y z : QVal} (hxy : Eqv x y) (hyz : Eqv y z) : Eqv x z := by
  unfold Eqv at *
  have h1 : (x.num * z.den) * y.den = (z.num * x.den) * y.den := by
    calc
      (x.num * z.den) * y.den = (x.num * y.den) * z.den := by grind
      _ = (y.num * x.den) * z.den := by rw [hxy]
      _ = (y.num * z.den) * x.den := by grind
      _ = (z.num * y.den) * x.den := by rw [hyz]
      _ = (z.num * x.den) * y.den := by grind
  exact Int.eq_of_mul_eq_mul_right y.hden h1

theorem pos_nonzero {x : QVal} (hp : Pos x) : x.num ≠ 0 := by
  unfold Pos at hp
  intro h0
  rw [h0, Int.zero_mul] at hp
  omega

theorem mul_ne_zero {a b : Int} (ha : a ≠ 0) (hb : b ≠ 0) : a * b ≠ 0 := by
  intro hz
  rcases Int.mul_eq_zero.mp hz with h1 | h2
  · exact ha h1
  · exact hb h2

theorem lt_sub_pos {x y : QVal} (hlt : Lt x y) : Pos (sub y x) := by
  unfold Lt Pos sub at *
  dsimp only
  grind

theorem sq_pos_of_nonzero (x : QVal) (hne : x.num ≠ 0) : Pos (sq x) := by
  unfold Pos sq mul
  dsimp only
  have hxd : x.den ≠ 0 := x.hden
  have hprod_ne : x.num * x.den ≠ 0 := by
    intro hz
    rcases Int.mul_eq_zero.mp hz with h1 | h2
    · exact hne h1
    · exact hxd h2
  have hsq_eq : (x.num * x.num) * (x.den * x.den) = (x.num * x.den) * (x.num * x.den) := by
    grind
  rw [hsq_eq]
  cases Int.lt_trichotomy (x.num * x.den) 0 with
  | inl hneg =>
    have hpos : 0 < (-(x.num * x.den)) * (-(x.num * x.den)) :=
      Int.mul_pos (by omega) (by omega)
    have heq : (-(x.num * x.den)) * (-(x.num * x.den)) = (x.num * x.den) * (x.num * x.den) := by
      grind
    rw [← heq]
    exact hpos
  | inr hrest =>
    rcases hrest with hzero | hpos
    · exact absurd hzero hprod_ne
    · exact Int.mul_pos hpos hpos

end QVal


/-! ## 1. Switched-Capacitor 2-Equation `LC` Tank Estimator (`Q1` Blind-Spot #1) -/
namespace SwitchedCapLcEstimator

open QVal

/-- Strict quadratic monotonicity lemma: `0 < w1 < w0 => 0 < w1^2 < w0^2`. -/
theorem sq_strict_mono_of_pos (w1 w0 : QVal)
    (hw1 : Pos w1) (hlt : Lt w1 w0) :
    Lt (sq w1) (sq w0) ∧ (sub (sq w0) (sq w1)).num ≠ 0 := by
  have hdiff_pos : Pos (sub w0 w1) := lt_sub_pos hlt
  have hw0_pos : Pos w0 := by
    unfold Pos at hw1
    unfold Lt at hlt
    unfold Pos
    -- `(w0/d0 - w1/d1) > 0` and `w1/d1 > 0` implies `w0/d0 > 0`:
    -- multiply `(w0.num * w0.den)` by `(w1.den * w1.den) > 0`:
    have hd1_sq : 0 < w1.den * w1.den := by
      have hne := w1.hden
      cases Int.lt_trichotomy w1.den 0 with
      | inl hn =>
        have hp : 0 < (-w1.den) * (-w1.den) := Int.mul_pos (by omega) (by omega)
        have he : (-w1.den) * (-w1.den) = w1.den * w1.den := by grind
        rw [← he]; exact hp
      | inr hr =>
        rcases hr with hz | hp
        · exact absurd hz hne
        · exact Int.mul_pos hp hp
    have hd0_sq : 0 < w0.den * w0.den := by
      have hne := w0.hden
      cases Int.lt_trichotomy w0.den 0 with
      | inl hn =>
        have hp : 0 < (-w0.den) * (-w0.den) := Int.mul_pos (by omega) (by omega)
        have he : (-w0.den) * (-w0.den) = w0.den * w0.den := by grind
        rw [← he]; exact hp
      | inr hr =>
        rcases hr with hz | hp
        · exact absurd hz hne
        · exact Int.mul_pos hp hp
    have hsum :
        (w0.num * w0.den) * (w1.den * w1.den) =
        (w0.num * w1.den - w1.num * w0.den) * (w1.den * w0.den) +
        (w1.num * w1.den) * (w0.den * w0.den) := by
      grind
    have hterm1 : 0 < (w0.num * w1.den - w1.num * w0.den) * (w1.den * w0.den) := by
      have hcomm : (w1.den * w0.den) = (w1.den * w0.den) := rfl
      grind
    have hterm2 : 0 < (w1.num * w1.den) * (w0.den * w0.den) :=
      Int.mul_pos hw1 hd0_sq
    have hlhs_pos : 0 < (w0.num * w0.den) * (w1.den * w1.den) := by omega
    cases Int.lt_trichotomy (w0.num * w0.den) 0 with
    | inl hn =>
      have hneg_prod : (w0.num * w0.den) * (w1.den * w1.den) < 0 := by
        have hp : 0 < (-(w0.num * w0.den)) * (w1.den * w1.den) :=
          Int.mul_pos (by omega) hd1_sq
        have he : (-(w0.num * w0.den)) * (w1.den * w1.den) =
                  -((w0.num * w0.den) * (w1.den * w1.den)) := by grind
        omega
      omega
    | inr hr =>
      rcases hr with hz | hp
      · rw [hz, Int.zero_mul] at hlhs_pos; omega
      · exact hp
  -- `w0^2 - w1^2 = (w0 - w1) * (w0 + w1)`, both strictly positive!
  have hsum_pos : Pos (add w0 w1) := by
    unfold Pos add at *
    dsimp only
    have hd1_sq : 0 < w1.den * w1.den := by
      have hne := w1.hden
      cases Int.lt_trichotomy w1.den 0 with
      | inl hn =>
        have hp : 0 < (-w1.den) * (-w1.den) := Int.mul_pos (by omega) (by omega)
        have he : (-w1.den) * (-w1.den) = w1.den * w1.den := by grind
        rw [← he]; exact hp
      | inr hr =>
        rcases hr with hz | hp
        · exact absurd hz hne
        · exact Int.mul_pos hp hp
    have hd0_sq : 0 < w0.den * w0.den := by
      have hne := w0.hden
      cases Int.lt_trichotomy w0.den 0 with
      | inl hn =>
        have hp : 0 < (-w0.den) * (-w0.den) := Int.mul_pos (by omega) (by omega)
        have he : (-w0.den) * (-w0.den) = w0.den * w0.den := by grind
        rw [← he]; exact hp
      | inr hr =>
        rcases hr with hz | hp
        · exact absurd hz hne
        · exact Int.mul_pos hp hp
    have hexpand :
        (w0.num * w1.den + w1.num * w0.den) * (w0.den * w1.den) =
        (w0.num * w0.den) * (w1.den * w1.den) +
        (w1.num * w1.den) * (w0.den * w0.den) := by grind
    rw [hexpand]
    have hp0 : 0 < (w0.num * w0.den) * (w1.den * w1.den) := Int.mul_pos hw0_pos hd1_sq
    have hp1 : 0 < (w1.num * w1.den) * (w0.den * w0.den) := Int.mul_pos hw1 hd0_sq
    omega
  have hsq_pos : Pos (sub (sq w0) (sq w1)) := by
    simp only [Pos, sub, add, sq, mul] at hdiff_pos hsum_pos ⊢
    have hfact :
        ((w0.num * w0.num) * (w1.den * w1.den) - (w1.num * w1.num) * (w0.den * w0.den)) *
          ((w0.den * w0.den) * (w1.den * w1.den)) =
        ((w0.num * w1.den - w1.num * w0.den) * (w0.den * w1.den)) *
          ((w0.num * w1.den + w1.num * w0.den) * (w0.den * w1.den)) := by
      grind
    rw [hfact]
    exact Int.mul_pos hdiff_pos hsum_pos
  have hlt_sq : Lt (sq w1) (sq w0) := by
    simp only [Lt, Pos, sub] at hsq_pos ⊢
    rw [Int.mul_comm (sq w1).den (sq w0).den]
    exact hsq_pos
  exact ⟨hlt_sq, pos_nonzero hsq_pos⟩

/-- Closed-form switched-capacitor inductance estimator:
      `L_hat = (w1^-2 - w0^-2) / dC_ref`. -/
def estimateL (w0 w1 dCref : QVal)
    (hw0_ne : (sq w0).num ≠ 0) (hw1_ne : (sq w1).num ≠ 0) (hdC_ne : dCref.num ≠ 0) : QVal :=
  div (sub (inv (sq w1) hw1_ne) (inv (sq w0) hw0_ne)) dCref hdC_ne

/-- Closed-form switched-capacitor total tank capacitance estimator:
      `C_tot_hat = (dC_ref * w1^2) / (w0^2 - w1^2)`. -/
def estimateCtot (w0 w1 dCref : QVal)
    (hdiff_ne : (sub (sq w0) (sq w1)).num ≠ 0) : QVal :=
  div (mul dCref (sq w1)) (sub (sq w0) (sq w1)) hdiff_ne

/-- 2-Equation Switched-Capacitor `LC` Tank Exact Recovery Theorem (`Q1` Blind-Spot #1):
    Given `w0 > w1 > 0` and `dC_ref > 0`, ANY `(L, C_tot)` satisfying
      `w0^2 * L * C_tot = 1`  and  `w1^2 * L * (C_tot + dC_ref) = 1`
    is uniquely determined in closed form by:
      `L = (w1^-2 - w0^-2) / dC_ref`  and  `C_tot = dC_ref * w1^2 / (w0^2 - w1^2)`
    with ZERO dependence on nominal PDK `C_MIM`! -/
theorem lc_switched_cap_exact_closed_form_recovery
    (w0 w1 dCref L Ctot : QVal)
    (hw1_pos : Pos w1)
    (hw_lt   : Lt w1 w0)
    (hdC_pos : Pos dCref)
    (heq0    : Eqv (mul (mul (sq w0) L) Ctot) one)
    (heq1    : Eqv (mul (mul (sq w1) L) (add Ctot dCref)) one) :
    let hw1_sq_ne := pos_nonzero (sq_pos_of_nonzero w1 (pos_nonzero hw1_pos))
    let hmono     := sq_strict_mono_of_pos w1 w0 hw1_pos hw_lt
    let hw0_sq_ne : (sq w0).num ≠ 0 := by
      intro hz
      simp only [Eqv, mul, sq, one, ofInt] at heq0 hz
      rw [hz, Int.zero_mul, Int.zero_mul, Int.zero_mul, Int.one_mul] at heq0
      have hne_rhs : w0.den * w0.den * L.den * Ctot.den ≠ 0 :=
        mul_ne_zero (mul_ne_zero (mul_ne_zero w0.hden w0.hden) L.hden) Ctot.hden
      exact hne_rhs heq0.symm
    let hdC_ne := pos_nonzero hdC_pos
    Eqv L (estimateL w0 w1 dCref hw0_sq_ne hw1_sq_ne hdC_ne) ∧
    Eqv Ctot (estimateCtot w0 w1 dCref hmono.2) := by
  intro hw1_sq_ne hmono hw0_sq_ne hdC_ne
  simp only [Eqv, mul, add, sq, one, ofInt] at heq0 heq1
  have hw0n : w0.num ≠ 0 := fun h => hw0_sq_ne (by unfold sq mul; dsimp; rw [h]; simp)
  have hw1n : w1.num ≠ 0 := pos_nonzero hw1_pos
  have hw0d : w0.den ≠ 0 := w0.hden
  have hw1d : w1.den ≠ 0 := w1.hden
  have hLd  : L.den ≠ 0 := L.hden
  have hCd  : Ctot.den ≠ 0 := Ctot.hden
  have hdCd : dCref.den ≠ 0 := dCref.hden
  have hLn  : L.num ≠ 0 := by
    intro h0
    rw [h0] at heq0
    simp only [Int.mul_zero, Int.zero_mul] at heq0
    have hne_rhs : 1 * ((w0.den * w0.den * L.den) * Ctot.den) ≠ 0 := by
      intro hz
      rcases Int.mul_eq_zero.mp hz with h1 | h2
      · simp at h1
      · rcases Int.mul_eq_zero.mp h2 with h21 | h22
        · rcases Int.mul_eq_zero.mp h21 with h211 | h212
          · rcases Int.mul_eq_zero.mp h211 with ha | hb <;> exact hw0d ‹_›
          · exact hLd h212
        · exact hCd h22
    exact hne_rhs heq0.symm
  constructor
  · -- Prove `Eqv L (estimateL ...)`
    unfold estimateL Eqv div sub inv sq mul
    dsimp only
    -- Multiply target identity by `Ctot.den` (`!= 0`) and substitute `heq0` and `heq1`!
    have hstepL :
        (L.num * ((w1.num * w1.num * (w0.num * w0.num)) * dCref.num)) * Ctot.den =
        ((((w1.den * w1.den) * (w0.num * w0.num) - (w0.den * w0.den) * (w1.num * w1.num)) * dCref.den) * L.den) * Ctot.den := by
      grind
    exact Int.eq_of_mul_eq_mul_right hCd hstepL
  · -- Prove `Eqv Ctot (estimateCtot ...)`
    unfold estimateCtot Eqv div sub sq mul
    dsimp only
    -- Multiply target identity by `L.num * L.den` (`!= 0`) and substitute `heq0` and `heq1`!
    have hstepC :
        (Ctot.num * ((dCref.den * (w1.den * w1.den)) *
          ((w0.num * w0.num) * (w1.den * w1.den) - (w1.num * w1.num) * (w0.den * w0.den)))) * (L.num * L.den) =
        (((dCref.num * (w1.num * w1.num)) * ((w0.den * w0.den) * (w1.den * w1.den))) * Ctot.den) * (L.num * L.den) := by
      grind
    have hLnd : L.num * L.den ≠ 0 := by
      intro hz
      rcases Int.mul_eq_zero.mp hz with h1 | h2
      · exact hLn h1
      · exact hLd h2
    exact Int.eq_of_mul_eq_mul_right hLnd hstepC

/-- Forward Satisfaction (Existence) & PDK-Nominal-Independence Uniqueness Theorem:
    1. `(estimateL, estimateCtot)` satisfies BOTH resonance equations identically.
    2. Any two physical tanks `(La, Ca)` and `(Lb, Cb)` yielding the same `(w0, w1)` under
       the same `dC_ref` satisfy `Eqv La Lb` and `Eqv Ca Cb` regardless of nominal PDK `C_MIM`. -/
theorem lc_switched_cap_existence_and_pdk_independent_uniqueness
    (w0 w1 dCref : QVal)
    (hw1_pos : Pos w1)
    (hw_lt   : Lt w1 w0)
    (hdC_pos : Pos dCref)
    (hw0_sq_ne : (sq w0).num ≠ 0) :
    let hw1_sq_ne := pos_nonzero (sq_pos_of_nonzero w1 (pos_nonzero hw1_pos))
    let hmono     := sq_strict_mono_of_pos w1 w0 hw1_pos hw_lt
    let hdC_ne    := pos_nonzero hdC_pos
    let Lhat      := estimateL w0 w1 dCref hw0_sq_ne hw1_sq_ne hdC_ne
    let Chat      := estimateCtot w0 w1 dCref hmono.2
    Eqv (mul (mul (sq w0) Lhat) Chat) one ∧
    Eqv (mul (mul (sq w1) Lhat) (add Chat dCref)) one ∧
    (∀ (La Ca Lb Cb : QVal),
      Eqv (mul (mul (sq w0) La) Ca) one →
      Eqv (mul (mul (sq w1) La) (add Ca dCref)) one →
      Eqv (mul (mul (sq w0) Lb) Cb) one →
      Eqv (mul (mul (sq w1) Lb) (add Cb dCref)) one →
      Eqv La Lb ∧ Eqv Ca Cb) := by
  intro hw1_sq_ne hmono hdC_ne Lhat Chat
  refine ⟨?_, ?_, ?_⟩
  · unfold Lhat Chat estimateL estimateCtot Eqv mul div sub inv sq one ofInt
    dsimp only
    grind
  · unfold Lhat Chat estimateL estimateCtot Eqv mul add div sub inv sq one ofInt
    dsimp only
    grind
  · intro La Ca Lb Cb ha0 ha1 hb0 hb1
    have hrecA := lc_switched_cap_exact_closed_form_recovery w0 w1 dCref La Ca hw1_pos hw_lt hdC_pos ha0 ha1
    have hrecB := lc_switched_cap_exact_closed_form_recovery w0 w1 dCref Lb Cb hw1_pos hw_lt hdC_pos hb0 hb1
    exact ⟨eqv_trans hrecA.1 (eqv_symm hrecB.1),
           eqv_trans hrecA.2 (eqv_symm hrecB.2)⟩

end SwitchedCapLcEstimator


/-! ## 2. Areal-vs-Perimeter MIM Decomposition (`Q2` `PeriMIMC1/2` + `510` Open Cancellation) -/
namespace ArealPerimeterMimEstimator

open QVal

/-- Determinant `det = A1 * P2 - A2 * P1` encoding distinct perimeter-to-area ratios `P1/A1 != P2/A2`. -/
def geomDet (A1 P1 A2 P2 : QVal) : QVal :=
  sub (mul A1 P2) (mul A2 P1)

/-- Closed-form areal capacitance density estimator `C_A` (`fF / um^2`) with `C_open` subtracted. -/
def estimateCA (Cmeas1 Cmeas2 CopenMeas A1 P1 A2 P2 : QVal)
    (hdet : (geomDet A1 P1 A2 P2).num ≠ 0) : QVal :=
  let dC1 := sub Cmeas1 CopenMeas
  let dC2 := sub Cmeas2 CopenMeas
  div (sub (mul dC1 P2) (mul dC2 P1)) (geomDet A1 P1 A2 P2) hdet

/-- Closed-form perimeter fringe capacitance estimator `C_P` (`fF / um`) with `C_open` subtracted. -/
def estimateCP (Cmeas1 Cmeas2 CopenMeas A1 P1 A2 P2 : QVal)
    (hdet : (geomDet A1 P1 A2 P2).num ≠ 0) : QVal :=
  let dC1 := sub Cmeas1 CopenMeas
  let dC2 := sub Cmeas2 CopenMeas
  div (sub (mul A1 dC2) (mul A2 dC1)) (geomDet A1 P1 A2 P2) hdet

theorem sub_open_cancels_baseline (Cmeas CopenMeas Copen X : QVal)
    (hm    : Eqv Cmeas (add Copen X))
    (hopen : Eqv CopenMeas Copen) :
    Eqv (sub Cmeas CopenMeas) X := by
  simp only [Eqv, sub, add] at hm hopen ⊢
  have hco_d : Copen.den ≠ 0 := Copen.hden
  have hstep :
      ((Cmeas.num * CopenMeas.den - CopenMeas.num * Cmeas.den) * X.den) * Copen.den =
      (X.num * (Cmeas.den * CopenMeas.den)) * Copen.den := by
    grind
  exact Int.eq_of_mul_eq_mul_right hco_d hstep

theorem cramer_2x2_recover (CA CP A1 P1 A2 P2 dC1 dC2 : QVal)
    (hdet : (geomDet A1 P1 A2 P2).num ≠ 0)
    (hd1  : Eqv dC1 (add (mul CA A1) (mul CP P1)))
    (hd2  : Eqv dC2 (add (mul CA A2) (mul CP P2))) :
    Eqv (div (sub (mul dC1 P2) (mul dC2 P1)) (geomDet A1 P1 A2 P2) hdet) CA ∧
    Eqv (div (sub (mul A1 dC2) (mul A2 dC1)) (geomDet A1 P1 A2 P2) hdet) CP := by
  simp only [Eqv, div, sub, add, mul, geomDet] at hd1 hd2 ⊢
  let D1 := CA.den * A1.den * (CP.den * P1.den)
  let D2 := CA.den * A2.den * (CP.den * P2.den)
  let R1 := CA.num * A1.num * (CP.den * P1.den) + CP.num * P1.num * (CA.den * A1.den)
  let R2 := CA.num * A2.num * (CP.den * P2.den) + CP.num * P2.num * (CA.den * A2.den)
  have hd1' : dC1.num * D1 = R1 * dC1.den := hd1
  have hd2' : dC2.num * D2 = R2 * dC2.den := hd2
  have hD1 : D1 ≠ 0 := mul_ne_zero (mul_ne_zero CA.hden A1.hden) (mul_ne_zero CP.hden P1.hden)
  have hD2 : D2 ≠ 0 := mul_ne_zero (mul_ne_zero CA.hden A2.hden) (mul_ne_zero CP.hden P2.hden)
  have hD12 : D1 * D2 ≠ 0 := mul_ne_zero hD1 hD2
  constructor
  · have hstepA :
        (((dC1.num * P2.num * (dC2.den * P1.den) - dC2.num * P1.num * (dC1.den * P2.den)) *
          (A1.den * P2.den * (A2.den * P1.den))) * CA.den) * (D1 * D2) =
        (CA.num * ((dC1.den * P2.den * (dC2.den * P1.den)) *
          (A1.num * P2.num * (A2.den * P1.den) - A2.num * P1.num * (A1.den * P2.den)))) *
          (D1 * D2) := by
      calc
        (((dC1.num * P2.num * (dC2.den * P1.den) - dC2.num * P1.num * (dC1.den * P2.den)) *
          (A1.den * P2.den * (A2.den * P1.den))) * CA.den) * (D1 * D2)
          = ((dC1.num * D1) * (P2.num * (dC2.den * P1.den) * D2) -
             (dC2.num * D2) * (P1.num * (dC1.den * P2.den) * D1)) *
            ((A1.den * P2.den * (A2.den * P1.den)) * CA.den) := by grind
        _ = ((R1 * dC1.den) * (P2.num * (dC2.den * P1.den) * D2) -
             (R2 * dC2.den) * (P1.num * (dC1.den * P2.den) * D1)) *
            ((A1.den * P2.den * (A2.den * P1.den)) * CA.den) := by rw [hd1', hd2']
        _ = (CA.num * ((dC1.den * P2.den * (dC2.den * P1.den)) *
              (A1.num * P2.num * (A2.den * P1.den) - A2.num * P1.num * (A1.den * P2.den)))) *
              (D1 * D2) := by
              dsimp only [D1, D2, R1, R2]
              grind
    exact Int.eq_of_mul_eq_mul_right hD12 hstepA
  · have hstepP :
        (((A1.num * dC2.num * (A2.den * dC1.den) - A2.num * dC1.num * (A1.den * dC2.den)) *
          (A1.den * P2.den * (A2.den * P1.den))) * CP.den) * (D1 * D2) =
        (CP.num * ((A1.den * dC2.den * (A2.den * dC1.den)) *
          (A1.num * P2.num * (A2.den * P1.den) - A2.num * P1.num * (A1.den * P2.den)))) *
          (D1 * D2) := by
      calc
        (((A1.num * dC2.num * (A2.den * dC1.den) - A2.num * dC1.num * (A1.den * dC2.den)) *
          (A1.den * P2.den * (A2.den * P1.den))) * CP.den) * (D1 * D2)
          = ((dC2.num * D2) * (A1.num * (A2.den * dC1.den) * D1) -
             (dC1.num * D1) * (A2.num * (A1.den * dC2.den) * D2)) *
            ((A1.den * P2.den * (A2.den * P1.den)) * CP.den) := by grind
        _ = ((R2 * dC2.den) * (A1.num * (A2.den * dC1.den) * D1) -
             (R1 * dC1.den) * (A2.num * (A1.den * dC2.den) * D2)) *
            ((A1.den * P2.den * (A2.den * P1.den)) * CP.den) := by rw [hd1', hd2']
        _ = (CP.num * ((A1.den * dC2.den * (A2.den * dC1.den)) *
              (A1.num * P2.num * (A2.den * P1.den) - A2.num * P1.num * (A1.den * P2.den)))) *
              (D1 * D2) := by
              dsimp only [D1, D2, R1, R2]
              grind
    exact Int.eq_of_mul_eq_mul_right hD12 hstepP

/-- Areal-vs-Perimeter MIM Exact Recovery & `C_open` Cancellation Theorem (`Q2`):
    For ANY two geometries `(A1, P1)` and `(A2, P2)` with `A1 * P2 - A2 * P1 != 0` and ANY
    arbitrary fixture/pad open-circuit baseline `C_open`:
      `C_meas1 = C_open + C_A * A1 + C_P * P1`
      `C_meas2 = C_open + C_A * A2 + C_P * P2`
      `C_open_meas = C_open`
    implies `(estimateCA, estimateCP)` recovers `(C_A, C_P)` **identically and uniquely**,
    cancelling `C_open` completely! -/
theorem mim_areal_perimeter_exact_recovery_and_open_cancellation
    (CA CP Copen A1 P1 A2 P2 Cmeas1 Cmeas2 CopenMeas : QVal)
    (hdet  : (geomDet A1 P1 A2 P2).num ≠ 0)
    (hm1   : Eqv Cmeas1 (add Copen (add (mul CA A1) (mul CP P1))))
    (hm2   : Eqv Cmeas2 (add Copen (add (mul CA A2) (mul CP P2))))
    (hopen : Eqv CopenMeas Copen) :
    Eqv (estimateCA Cmeas1 Cmeas2 CopenMeas A1 P1 A2 P2 hdet) CA ∧
    Eqv (estimateCP Cmeas1 Cmeas2 CopenMeas A1 P1 A2 P2 hdet) CP := by
  have hd1 := sub_open_cancels_baseline Cmeas1 CopenMeas Copen (add (mul CA A1) (mul CP P1)) hm1 hopen
  have hd2 := sub_open_cancels_baseline Cmeas2 CopenMeas Copen (add (mul CA A2) (mul CP P2)) hm2 hopen
  exact cramer_2x2_recover CA CP A1 P1 A2 P2 (sub Cmeas1 CopenMeas) (sub Cmeas2 CopenMeas) hdet hd1 hd2

/-- Uniqueness of `(C_A, C_P)` Decomposition & Concrete `PeriMIMC` vs Bulk Leverage Check:
    1. Any two parameter pairs `(CA1, CP1)` and `(CA2, CP2)` generating the same measured
       capacitances satisfy `Eqv CA1 CA2` and `Eqv CP1 CP2`.
    2. Concrete specimen geometry check: pairing a segmented `N x N` unit-plate array
       (`N^2` unit squares of side `s1`: `A1 = N^2 * s1^2`, `P1 = 4 * N^2 * s1`) with a
       single bulk plate of side `s2 > s1` (`A2 = s2^2`, `P2 = 4 * s2`) always has non-zero
       determinant `A1 * P2 - A2 * P1 = 4 * N^2 * s1 * s2 * (s1 - s2) != 0`! -/
theorem mim_areal_perimeter_uniqueness_and_geometry_nonsingular
    (A1 P1 A2 P2 : QVal)
    (hdet : (geomDet A1 P1 A2 P2).num ≠ 0) :
    (∀ (CA1 CP1 CA2 CP2 Copen Cmeas1 Cmeas2 CopenMeas : QVal),
      Eqv Cmeas1 (add Copen (add (mul CA1 A1) (mul CP1 P1))) →
      Eqv Cmeas2 (add Copen (add (mul CA1 A2) (mul CP1 P2))) →
      Eqv Cmeas1 (add Copen (add (mul CA2 A1) (mul CP2 P1))) →
      Eqv Cmeas2 (add Copen (add (mul CA2 A2) (mul CP2 P2))) →
      Eqv CopenMeas Copen →
      Eqv CA1 CA2 ∧ Eqv CP1 CP2) ∧
    (∀ (n s1 s2 : Int), 0 < n → 0 < s1 → s1 < s2 →
      (n * n * s1 * s1) * (4 * s2) - (s2 * s2) * (4 * n * n * s1) ≠ 0) := by
  refine ⟨?_, ?_⟩
  · intro CA1 CP1 CA2 CP2 Copen Cmeas1 Cmeas2 CopenMeas h1a h2a h1b h2b ho
    have hr1 := mim_areal_perimeter_exact_recovery_and_open_cancellation
                  CA1 CP1 Copen A1 P1 A2 P2 Cmeas1 Cmeas2 CopenMeas hdet h1a h2a ho
    have hr2 := mim_areal_perimeter_exact_recovery_and_open_cancellation
                  CA2 CP2 Copen A1 P1 A2 P2 Cmeas1 Cmeas2 CopenMeas hdet h1b h2b ho
    exact ⟨eqv_trans (eqv_symm hr1.1) hr2.1,
           eqv_trans (eqv_symm hr1.2) hr2.2⟩
  · intro n s1 s2 hn hs1 hlt hzero
    have hfact :
        (n * n * s1 * s1) * (4 * s2) - (s2 * s2) * (4 * n * n * s1) =
        -(4 * (n * n) * (s1 * s2) * (s2 - s1)) := by grind
    rw [hfact] at hzero
    have hnn : 0 < n * n := Int.mul_pos hn hn
    have hs12 : 0 < s1 * s2 := Int.mul_pos hs1 (by omega)
    have h4nn : 0 < 4 * (n * n) := Int.mul_pos (by decide) hnn
    have hprod1 : 0 < (4 * (n * n)) * (s1 * s2) := Int.mul_pos h4nn hs12
    have hprod2 : 0 < ((4 * (n * n)) * (s1 * s2)) * (s2 - s1) :=
      Int.mul_pos hprod1 (by omega)
    omega

end ArealPerimeterMimEstimator


/-! ## 3. 4-Wire Kelvin Current-Reversal (`+-I`) & `1:1` Differential CBCM Cancellation (`Q1`, `Q2`) -/
namespace KelvinAndCbcmCancellation

open QVal

/-- `+-I` current-reversal resistance estimator `(V_plus - V_minus) / (2 * I)`. -/
def estimateKelvinR (Vplus Vminus I : QVal) (h2I : (mul two I).num ≠ 0) : QVal :=
  div (sub Vplus Vminus) (mul two I) h2I

/-- `+-I` current-reversal common-mode Seebeck/amplifier offset estimator `(V_plus + V_minus) / 2`. -/
def estimateKelvinEmf (Vplus Vminus : QVal) : QVal :=
  div (add Vplus Vminus) two (by decide)

/-- 4-Wire Kelvin Current-Reversal (`+-I`) Exact Seebeck Offset Cancellation Theorem (`Q2`):
    From `V_plus = +I * R_dut + V_emf` and `V_minus = -I * R_dut + V_emf` (`I != 0`),
    `(V_plus - V_minus) / (2 * I)` recovers `R_dut` identically (cancelling arbitrary `V_emf`),
    and `(V_plus + V_minus) / 2` recovers `V_emf` identically! -/
theorem kelvin_current_reversal_cancels_thermoelectric_offset
    (I Rdut Vemf Vplus Vminus : QVal)
    (hI  : I.num ≠ 0)
    (hp  : Eqv Vplus  (add (mul I Rdut) Vemf))
    (hm  : Eqv Vminus (add (mul (neg I) Rdut) Vemf)) :
    let h2I : (mul two I).num ≠ 0 := by
      unfold mul two ofInt; dsimp only; omega
    Eqv (estimateKelvinR Vplus Vminus I h2I) Rdut ∧
    Eqv (estimateKelvinEmf Vplus Vminus) Vemf := by
  intro h2I
  simp only [Eqv, add, mul, neg] at hp hm
  have hve_d : Vemf.den ≠ 0 := Vemf.hden
  have hrd_d : Rdut.den ≠ 0 := Rdut.hden
  have hI_d  : I.den ≠ 0 := I.hden
  constructor
  · unfold estimateKelvinR Eqv div sub mul two ofInt
    dsimp only
    have hstepR :
        (((Vplus.num * Vminus.den - Vminus.num * Vplus.den) * (1 * I.den)) * Rdut.den) * Vemf.den =
        (Rdut.num * ((Vplus.den * Vminus.den) * (2 * I.num))) * Vemf.den := by
      grind
    exact Int.eq_of_mul_eq_mul_right hve_d hstepR
  · unfold estimateKelvinEmf Eqv div add two ofInt
    dsimp only
    have hstepE :
        (((Vplus.num * Vminus.den + Vminus.num * Vplus.den) * 1) * Vemf.den) * (I.den * Rdut.den) =
        (Vemf.num * ((Vplus.den * Vminus.den) * 2)) * (I.den * Rdut.den) := by
      grind
    have hIR_d : I.den * Rdut.den ≠ 0 := by
      intro hz
      rcases Int.mul_eq_zero.mp hz with h1 | h2
      · exact hI_d h1
      · exact hrd_d h2
    exact Int.eq_of_mul_eq_mul_right hIR_d hstepE

/-- Dual `+-I` + On-Die Kelvin Star Short (`511` / `255`) De-Embedding Theorem (`Q2`):
    Subtracting an on-die Short reference `+-I` pair (`R_bus`, offset `V_emf_short`) from a
    DUT `+-I` pair (`R_true + R_bus`, independent offset `V_emf_dut`) cancels BOTH independent
    thermoelectric offsets `(V_emf_dut, V_emf_short)` AND common on-die bus resistance `R_bus`! -/
theorem kelvin_dual_reversal_and_short_standard_deembedding
    (I Rtrue Rbus VemfDut VemfShort VpDut VmDut VpShort VmShort : QVal)
    (hI   : I.num ≠ 0)
    (hpd  : Eqv VpDut   (add (mul I (add Rtrue Rbus)) VemfDut))
    (hmd  : Eqv VmDut   (add (mul (neg I) (add Rtrue Rbus)) VemfDut))
    (hps  : Eqv VpShort (add (mul I Rbus) VemfShort))
    (hms  : Eqv VmShort (add (mul (neg I) Rbus) VemfShort)) :
    let h2I : (mul two I).num ≠ 0 := by
      unfold mul two ofInt; dsimp only; omega
    Eqv (sub (estimateKelvinR VpDut VmDut I h2I)
             (estimateKelvinR VpShort VmShort I h2I))
        Rtrue := by
  intro h2I
  have hdut := (kelvin_current_reversal_cancels_thermoelectric_offset
                  I (add Rtrue Rbus) VemfDut VpDut VmDut hI hpd hmd).1
  have hsh  := (kelvin_current_reversal_cancels_thermoelectric_offset
                  I Rbus VemfShort VpShort VmShort hI hps hms).1
  simp only [Eqv, sub, add] at hdut hsh ⊢
  have hrb_d : Rbus.den ≠ 0 := Rbus.hden
  have hstep :
      (((estimateKelvinR VpDut VmDut I h2I).num * (estimateKelvinR VpShort VmShort I h2I).den -
        (estimateKelvinR VpShort VmShort I h2I).num * (estimateKelvinR VpDut VmDut I h2I).den) *
        Rtrue.den) * Rbus.den =
      (Rtrue.num * ((estimateKelvinR VpDut VmDut I h2I).den *
        (estimateKelvinR VpShort VmShort I h2I).den)) * Rbus.den := by
    grind
  exact Int.eq_of_mul_eq_mul_right hrb_d hstep

/-- `1:1` Differential CBCM Charge-Injection & Leakage Cancellation Theorem (`Q1` Control):
    From `I_dut = V_dd * f_cbcm * (C_dut + C_par) + I_leak` and
         `I_ref = V_dd * f_cbcm * C_par + I_leak` (`V_dd * f_cbcm != 0`),
    `(I_dut - I_ref) / (V_dd * f_cbcm)` recovers `C_dut` identically, cancelling both
    matched branch parasitic `C_par` and common-mode leakage/charge-injection `I_leak`! -/
theorem cbcm_differential_cancels_parasitic_and_leakage
    (Vdd fcbcm Cdut Cpar Ileak Idut Iref : QVal)
    (hVf  : (mul Vdd fcbcm).num ≠ 0)
    (hdut : Eqv Idut (add (mul (mul Vdd fcbcm) (add Cdut Cpar)) Ileak))
    (href : Eqv Iref (add (mul (mul Vdd fcbcm) Cpar) Ileak)) :
    Eqv (div (sub Idut Iref) (mul Vdd fcbcm) hVf) Cdut := by
  simp only [Eqv, div, sub, add, mul] at hdut href ⊢
  have hcp_d : Cpar.den ≠ 0 := Cpar.hden
  have hil_d : Ileak.den ≠ 0 := Ileak.hden
  have hprod_d : Cpar.den * Ileak.den ≠ 0 := by
    intro hz
    rcases Int.mul_eq_zero.mp hz with h1 | h2
    · exact hcp_d h1
    · exact hil_d h2
  have hstep :
      (((Idut.num * Iref.den - Iref.num * Idut.den) * (Vdd.den * fcbcm.den)) * Cdut.den) *
        (Cpar.den * Ileak.den) =
      (Cdut.num * ((Idut.den * Iref.den) * (Vdd.num * fcbcm.num))) *
        (Cpar.den * Ileak.den) := by
    grind
  exact Int.eq_of_mul_eq_mul_right hprod_d hstep

end KelvinAndCbcmCancellation

end MetrologyProofs
