/- A semantic upper bound for the frozen, one-result-per-row language.
   The row evaluator may use the whole source, rank, or arbitrary parameters.
   It may fail. Any accepted branch must keep every row and reject duplicates.
   These assumptions do not hold for general finite relations. -/
namespace RoleCardinality

variable {α : Type}

-- A successful run of a partial row program has no skipped rows.
inductive Traversal (f : Nat → α → Option α) : Nat → List α → List α → Prop
  | empty (i) : Traversal f i [] []
  | next {i a b xs ys} : f i a = some b → Traversal f (i+1) xs ys →
      Traversal f i (a::xs) (b::ys)

theorem rows_equal {f : Nat → α → Option α} {i : Nat} {xs ys : List α}
    (h : Traversal f i xs ys) : xs.length = ys.length := by
  induction h with
  | empty => rfl
  | next _ _ ih => exact congrArg Nat.succ ih

-- Sorting may permute the rows. The readout does not collapse collisions.
-- Choosing any successful implementation, and composing accepted versions,
-- preserves the same invariant even when the implementation changes.
inductive Accepted : List α → List α → Prop
  | initial {xs : List α} : Accepted xs xs
  | run {f : Nat → α → Option α} {xs out ys : List α} :
      Traversal f 0 xs out → out.Nodup → out.Perm ys → Accepted xs ys
  | compose {xs ys zs : List α} : Accepted xs ys → Accepted ys zs → Accepted xs zs

theorem preserves {xs ys : List α} (h : Accepted xs ys) :
    xs.length = ys.length := by
  induction h with
  | initial => rfl
  | run step _ perm => exact (rows_equal step).trans perm.length_eq
  | compose _ _ first second => exact first.trans second

theorem no_exact_program {xs target : List α} (h : xs.length ≠ target.length) :
    ¬ ∃ out, Accepted xs out ∧ out.Perm target := by
  rintro ⟨out, step, reorder⟩
  exact h ((preserves step).trans reorder.length_eq)

-- Every role explicitly present has a pointwise answer. An absent role
-- contributes the empty list on both sides of the forecast.
theorem no_exact_frame {L : Type} {xs target : L → List α}
    (h : ∃ k, (xs k).length ≠ (target k).length) :
    ¬ ∃ pred : L → List α, ∀ k, Accepted (xs k) (pred k) ∧ (pred k).Perm (target k) := by
  rintro ⟨pred, hw⟩
  obtain ⟨k, hk⟩ := h
  exact no_exact_program hk ⟨pred k, hw k⟩

-- k is the intersection size. At least the positive deficit is missing.
theorem deficit_bound {xs out target : List α} {k fp fn : Nat}
    (ok : Accepted xs out) (predicted : out.length = k + fp)
    (observed : target.length = k + fn) :
    target.length - xs.length ≤ fn ∧ xs.length - target.length ≤ fp := by
  rw [preserves ok, predicted, observed]
  omega

-- Adding role deficits gives a lower bound on missed cell labels. For two
-- partitions of the same carrier, each wrong cell misses exactly one label.
theorem total_deficit_bound {L : Type} {xs pred target : L → List α}
    {k fp fn : L → Nat} (labels : List L) (valid : ∀ j, Accepted (xs j) (pred j))
    (size₁ : ∀ j, (pred j).length = k j + fp j)
    (size₂ : ∀ j, (target j).length = k j + fn j) :
    (labels.map (fun j => (target j).length - (xs j).length)).sum ≤ (labels.map fn).sum := by
  induction labels with
  | nil => exact Nat.le_refl _
  | cons head _ ih =>
    exact Nat.add_le_add (deficit_bound (valid head) (size₁ head) (size₂ head)).1 ih

end RoleCardinality
