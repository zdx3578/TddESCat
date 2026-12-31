/- Only the two observable motion outcomes. Nothing means an unknown fibre.
   A common extension is a possible joint decision, not a verified prediction. -/
namespace GuardChoices

abbrev Row (α : Type) := α → Option Bool

def compatible (a : Option Bool) (v : Bool) : Bool := a == none || a == some v

def branch (hs : List (Row α)) (q : α) (v : Bool) : List (Row α) :=
  hs.filter (fun h => compatible (h q) v)

def common (hs : List (Row α)) : Prop :=
  ∃ f : α → Bool, ∀ h ∈ hs, ∀ q b, h q = some b → f q = b

def opposite (a b : Option Bool) : Prop :=
  (a = some true ∧ b = some false) ∨ (a = some false ∧ b = some true)

def disagree (h k : Row α) : Prop := ∃ q, opposite (h q) (k q)

theorem unknown_survives {h : Row α} (mem : h ∈ hs) (missing : h q = none) (v : Bool) :
    h ∈ branch hs q v := by
  simp [branch, mem, compatible, missing]

theorem cut_iff_opposite (a b : Option Bool) :
    (∀ v, compatible a v = true → compatible b v = true → False) ↔ opposite a b := by
  unfold opposite
  cases a with
  | none =>
    cases b with
    | none => decide
    | some y => cases y <;> decide
  | some x =>
    cases b with
    | none => cases x <;> decide
    | some y => cases x <;> cases y <;> decide

theorem common_iff (hs : List (Row α)) :
    common hs ↔ ∀ h ∈ hs, ∀ k ∈ hs, ¬disagree h k := by
  constructor
  · rintro ⟨f, ok⟩ h hh k hk ⟨q, different⟩
    rcases different with ⟨a,b⟩ | ⟨a,b⟩
    · have := (ok h hh q _ a).symm.trans (ok k hk q _ b)
      contradiction
    · have := (ok h hh q _ a).symm.trans (ok k hk q _ b)
      contradiction
  · intro no
    refine ⟨fun q => hs.any (fun h => h q == some true), ?_⟩
    intro h hh q b e
    cases b with
    | false =>
      apply Bool.eq_false_iff.mpr
      intro yes
      obtain ⟨k,hk,ek⟩ := List.any_eq_true.mp yes
      exact no h hh k hk ⟨q, Or.inr ⟨e,eq_of_beq ek⟩⟩
    | true => exact List.any_eq_true.mpr ⟨h, hh, by simp [e]⟩

/-- The same pair can disagree in multiple columns. It is resolved exactly
    when there is no result branch in which both explanations survive. -/
theorem one_step (hs : List (Row α)) (q : α) :
    (∀ v, common (branch hs q v)) ↔
    (∀ h ∈ hs, ∀ k ∈ hs, disagree h k → opposite (h q) (k q)) := by
  constructor
  · intro all h hh k hk diff
    apply (cut_iff_opposite _ _).mp
    intro v a b
    exact (common_iff _).mp (all v) h (List.mem_filter.mpr ⟨hh,a⟩)
      k (List.mem_filter.mpr ⟨hk,b⟩) diff
  · intro separates v
    apply (common_iff _).mpr
    intro h hh k hk diff
    obtain ⟨m,a⟩ := List.mem_filter.mp hh
    obtain ⟨n,b⟩ := List.mem_filter.mp hk
    exact (cut_iff_opposite _ _).mpr (separates h m k n diff) v a b

theorem duplicate_free (xs ys : List (Row α)) (same : ∀ h, h ∈ xs ↔ h ∈ ys)
    (q : α) (v : Bool) : common (branch xs q v) ↔ common (branch ys q v) := by
  simp only [common, branch, List.mem_filter, same]

end GuardChoices
