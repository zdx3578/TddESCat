/- Integer coordinates. A source and its destination must be in the same
   candidate carrier. Bounds are inclusive on the left, exclusive on the right. -/
namespace FiniteTransport

def admits (width lo hi m start : Int) : Prop :=
  0 ≤ start ∧ start + m ≤ width ∧ start ≤ lo ∧ hi < start + m

theorem range_exact (width lo hi m start : Int) :
    admits width lo hi m start ↔
      max 0 (hi - m + 1) ≤ start ∧ start ≤ min lo (width - m) := by
  unfold admits
  omega

def residue (m d : Int) := if d < 0 then d + m else d

theorem anchor_rule {a d m : Int} (ha : -m < a ∧ a < m) (hd : -m < d ∧ d < m) :
    residue m a = residue m d ↔ a = d ∨ a - d = m ∨ d - a = m := by
  unfold residue
  split <;> split <;> omega

theorem from_mismatch {a d m : Int} (ha : -m < a ∧ a < m) (hd : -m < d ∧ d < m)
    (h : residue m a = residue m d) (diff : a ≠ d) :
    m = max (a-d) (d-a) := by
  have z := (anchor_rule ha hd).mp h
  omega

def inside (m start x : Int) := start ≤ x ∧ x < start + m
def apply (m start step x : Int) :=
  if x + step < start + m then x + step else x + step - m

theorem image {m start step x : Int} (s : 0 ≤ step ∧ step < m) (h : inside m start x) :
    inside m start (apply m start step x) := by
  unfold inside at *
  unfold apply
  split <;> omega

theorem exact_shift {m start step x y : Int}
    (s : 0 ≤ step ∧ step < m) (b : inside m start y) :
    apply m start step x = y ↔ residue m (y - x) = step := by
  unfold inside at *
  unfold apply residue
  split <;> split <;> omega

theorem injective {m start step x y : Int}
    (a : inside m start x) (b : inside m start y)
    (e : apply m start step x = apply m start step y) : x = y := by
  unfold inside at *
  unfold apply at e
  split at e <;> split at e <;> omega

theorem onto {m start step y : Int} (s : 0 ≤ step ∧ step < m) (b : inside m start y) :
    ∃ x, inside m start x ∧ apply m start step x = y := by
  by_cases h : start ≤ y - step
  · refine ⟨y-step, ?_, ?_⟩
    · unfold inside at *
      omega
    · unfold inside at b
      unfold apply
      split <;> omega
  · refine ⟨y-step+m, ?_, ?_⟩
    · unfold inside at *
      omega
    · unfold inside at b
      unfold apply
      split <;> omega

/-- Source membership and the value of this observation survive every
    intervening origin when they agree at the two extremes. -/
theorem all_origins {m first last start step x y : Int}
    (a : first ≤ start) (b : start ≤ last) (lo : inside m first x) (hi : inside m last x)
    (u : apply m first step x = y) (v : apply m last step x = y) :
    inside m start x ∧ apply m start step x = y := by
  unfold inside at *
  unfold apply at *
  split at u <;> split at v <;> split <;> omega

end FiniteTransport
