module

public import Mathlib.Analysis.Real.Sqrt
import Mathlib.Tactic.Linarith
import Mathlib.Tactic.Positivity
import Mathlib.Tactic.FieldSimp
import Mathlib.Tactic.Ring

public section

open scoped BigOperators
namespace SatWalk.SwarmDiagnostic

variable {ι : Type*} [Fintype ι]

def collisionProb (p : ι → ℝ) : ℝ := ∑ c, (p c)^2
def tvDeficit (p q : ι → ℝ) : ℝ := ∑ c, max (p c - q c) 0
def expectedProgress (p q : ι → ℝ) : ℝ := ∑ c, q c * p c
def expectedDistinct (p : ι → ℝ) (K : ℕ) : ℝ := ∑ c, (1 - (1-p c)^K)

lemma collisionProb_nonneg (p : ι → ℝ) : 0 ≤ collisionProb p :=
  Finset.sum_nonneg (fun c _ => sq_nonneg (p c))

lemma entry_le_sqrt_collision (p : ι → ℝ) (hp : ∀ c, 0 ≤ p c) (c : ι) :
    p c ≤ Real.sqrt (collisionProb p) := by
  have hs : (p c)^2 ≤ collisionProb p :=
    Finset.single_le_sum (fun i _ => sq_nonneg (p i)) (Finset.mem_univ c)
  simpa [Real.sqrt_sq (hp c)] using Real.sqrt_le_sqrt hs

/-- The one-step bound from the supplied theorem excerpt. -/
theorem noisy_drift_lower_bound (p q : ι → ℝ) (hp : ∀ c, 0 ≤ p c) :
    Real.sqrt (collisionProb p) * (Real.sqrt (collisionProb p) - tvDeficit p q)
      ≤ expectedProgress p q := by
  let s := Real.sqrt (collisionProb p)
  have hdiff : collisionProb p - expectedProgress p q ≤ s * tvDeficit p q := by
    calc
      collisionProb p - expectedProgress p q = ∑ i, (p i-q i)*p i := by
        unfold collisionProb expectedProgress
        rw [← Finset.sum_sub_distrib]
        apply Finset.sum_congr rfl
        intro i _
        ring
      _ ≤ ∑ i, max (p i-q i) 0 * s := by
        apply Finset.sum_le_sum
        intro i _
        exact (mul_le_mul_of_nonneg_right (le_max_left _ _) (hp i)).trans
          (mul_le_mul_of_nonneg_left (entry_le_sqrt_collision p hp i) (le_max_right _ _))
      _ = s * tvDeficit p q := by rw [← Finset.sum_mul, mul_comm]; rfl
  have hs : s*s = collisionProb p := Real.mul_self_sqrt (collisionProb_nonneg p)
  change s*(s-tvDeficit p q) ≤ expectedProgress p q
  nlinarith only [hs, hdiff]

theorem below_threshold_positive_drift
    (p q : ι → ℝ) (hp : ∀ c, 0 ≤ p c) {M_eff : ℝ} (hM : 0 < M_eff)
    (hcoll : 1 / (4 * M_eff) ≤ collisionProb p)
    (herr : tvDeficit p q ≤ 1 / (4 * Real.sqrt M_eff)) :
    1 / (8 * M_eff) ≤ expectedProgress p q := by
  have hm : 0 < Real.sqrt M_eff := Real.sqrt_pos.mpr hM
  have hs : 1 / (2 * Real.sqrt M_eff) ≤ Real.sqrt (collisionProb p) := by
    have h := Real.sqrt_le_sqrt hcoll
    rw [Real.sqrt_div (by norm_num : (0:ℝ) ≤ 1), Real.sqrt_one,
        Real.sqrt_mul (by norm_num : (0:ℝ) ≤ 4)] at h
    have h4 : Real.sqrt 4 = 2 := by
      rw [show (4:ℝ) = 2^2 by norm_num, Real.sqrt_sq (by norm_num : (0:ℝ) ≤ 2)]
    rwa [h4] at h
  have twice : 1/(2*Real.sqrt M_eff) = 1/(4*Real.sqrt M_eff) + 1/(4*Real.sqrt M_eff) := by
    field_simp
    ring
  have gap : 1/(4 * Real.sqrt M_eff) ≤ Real.sqrt (collisionProb p)-tvDeficit p q := by
    linarith
  have prod := mul_le_mul hs gap (by positivity : 0 ≤ 1/(4*Real.sqrt M_eff))
                              (Real.sqrt_nonneg (collisionProb p))
  have eq : (1/(2*Real.sqrt M_eff))*(1/(4*Real.sqrt M_eff)) = 1/(8*M_eff) := by
    have hsq := Real.sq_sqrt hM.le
    field_simp
    nlinarith
  rw [eq] at prod
  exact prod.trans (noisy_drift_lower_bound p q hp)

/-- Equal mass allows the range of the exact law to replace its maximum. -/
theorem equal_mass_range (p q : ι → ℝ) {lo hi : ℝ}
    (h : ∀ i, lo ≤ p i ∧ p i ≤ hi) (balance : ∑ i, p i = ∑ i, q i) :
    collisionProb p - (hi-lo)*tvDeficit p q ≤ expectedProgress p q := by
  have zero : ∑ i, (p i-q i) = 0 := by rw [Finset.sum_sub_distrib, balance, sub_self]
  have centered : ∑ i, (p i-q i)*(p i-lo) = collisionProb p - expectedProgress p q := by
    calc
      _ = ∑ i, ((p i)^2 - q i*p i - (p i-q i)*lo) := by
        apply Finset.sum_congr rfl
        intro i _
        ring
      _ = _ := by simp [Finset.sum_sub_distrib, ← Finset.sum_mul, zero,
                        collisionProb, expectedProgress]
  have bound : ∑ i, (p i-q i)*(p i-lo) ≤ ∑ i, max (p i-q i) 0 * (hi-lo) := by
    apply Finset.sum_le_sum
    intro i _
    exact (mul_le_mul_of_nonneg_right (le_max_left _ _) (sub_nonneg.mpr (h i).1)).trans
      (mul_le_mul_of_nonneg_left (sub_le_sub_right (h i).2 lo) (le_max_right _ _))
  rw [centered, ← Finset.sum_mul] at bound
  unfold tvDeficit
  linarith

/-- With a flat ideal law, every normalized proposal law has the same overlap. -/
theorem flat_progress (p q : ι → ℝ) {b : ℝ} (flat : ∀ i, p i = b)
    (normalized : ∑ i, q i = 1) : expectedProgress p q = b := by
  simp [expectedProgress, flat, ← Finset.sum_mul, normalized]

/-- For a flat tail, the proposal probability of the exceptional mode determines
the complete one-step overlap. No independence assumption is required. -/
theorem one_peak_progress (p q : ι → ℝ) (master : ι) {b : ℝ}
    (tail : ∀ i, i ≠ master → p i = b) (normalized : ∑ i, q i = 1) :
    expectedProgress p q = b + q master * (p master-b) := by
  classical
  calc
    _ = ∑ i, (q i*b + if i=master then q master*(p master-b) else 0) := by
      unfold expectedProgress
      apply Finset.sum_congr rfl
      intro i _
      by_cases hi : i=master
      · subst i
        simp
        ring
      · simp [hi,tail i hi]
    _ = _ := by simp [Finset.sum_add_distrib, ← Finset.sum_mul, normalized]

end SatWalk.SwarmDiagnostic
