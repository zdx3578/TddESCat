import GuardChoices
open GuardChoices
#print axioms GuardChoices.unknown_survives
#print axioms GuardChoices.cut_iff_opposite
#print axioms GuardChoices.common_iff
#print axioms GuardChoices.one_step
#print axioms GuardChoices.duplicate_free

private def a : Row Bool := fun _ => some true
private def b : Row Bool := fun x => if x then none else some false
example : b ∈ branch [a,b] true true := unknown_survives (by simp) rfl _
example : b ∈ branch [a,b] true false := unknown_survives (by simp) rfl _
example : ¬ (∀ v, common (branch [a,b] true v)) := by
  intro h
  have hyp := (one_step _ _).mp h a (by simp) b (by simp) ⟨false, Or.inl ⟨rfl,rfl⟩⟩
  simp [opposite, a, b] at hyp
