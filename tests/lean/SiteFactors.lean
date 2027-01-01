import SiteFactors
open SiteFactors

example : Opposes (fun x : Nat => x = 5) (fun x => x = 2) 5 (fun x => x = 5) := by
  apply (singleton _ _ _).2
  exact ⟨fun _ h => h, by decide⟩

example : ¬ ∃ model, Opposes (fun x : Nat => x = 5) (fun x => x = 2) 2 model := by
  intro h
  exact ((obstruction _ _ _).1 h).2 rfl

example : ¬ Opposes (fun x : Nat => x = 5) (fun x => x = 2) 4 (fun x => x = 4) := by
  intro h
  exact absurd (((singleton _ _ _).1 h).1 5 rfl) (by decide)

example : ∃ model, Opposes (fun x : Nat => x = 5) (fun x => x = 2) 4 model := by
  apply (obstruction _ _ _).2
  exact ⟨by intro x h; subst x; decide, by decide⟩

#print axioms SiteFactors.required
#print axioms SiteFactors.obstruction
#print axioms SiteFactors.leastWorks
#print axioms SiteFactors.leastUnique
#print axioms SiteFactors.singleton
#print axioms SiteFactors.refuteCoarser
