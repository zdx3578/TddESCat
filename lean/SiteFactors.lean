/- A prediction proposes b in place of a. A fixed set of sites could
   explain earlier arrivals of b. We ask whether such a set can also
   contain today's query. No finiteness assumption on sites is needed. -/
namespace SiteFactors

variable {α : Type} (pos neg : α → Prop) (q : α)

def Opposes (model : α → Prop) : Prop :=
  model q ∧ (∀ x, pos x → model x) ∧ (∀ x, model x → ¬neg x)

def Least (x : α) : Prop := pos x ∨ x = q

theorem required (model : α → Prop) (h : Opposes pos neg q model) :
    ∀ x, Least pos q x → model x := by
  intro x hx
  rcases hx with p | rfl
  · exact h.2.1 x p
  · exact h.1

theorem obstruction :
    (∃ model, Opposes pos neg q model) ↔
      (∀ x, pos x → ¬neg x) ∧ ¬neg q := by
  constructor
  · rintro ⟨s, atq, yes, no⟩
    exact ⟨fun x hx => no x (yes x hx), no q atq⟩
  · rintro ⟨all, here⟩
    refine ⟨Least pos q, Or.inr rfl, fun _ hx => Or.inl hx, ?_⟩
    intro x hx
    rcases hx with p | rfl
    · exact all x p
    · exact here

theorem leastWorks (existsModel : ∃ model, Opposes pos neg q model) :
    Opposes pos neg q (Least pos q) := by
  obtain ⟨s, h⟩ := existsModel
  exact ⟨Or.inr rfl, fun _ hx => Or.inl hx,
    fun x hx => h.2.2 x (required pos neg q s h x hx)⟩

theorem leastUnique (model : α → Prop) (h : Opposes pos neg q model)
    (minimal : ∀ t, Opposes pos neg q t → (∀ x, t x → model x) → (∀ x, model x → t x)) :
    ∀ x, model x ↔ Least pos q x := by
  have sub := required pos neg q model h
  have rev := minimal _ (leastWorks pos neg q ⟨model, h⟩) sub
  exact fun x => ⟨rev x, sub x⟩

theorem singleton :
    Opposes pos neg q (fun x => x = q) ↔ (∀ x, pos x → x = q) ∧ ¬neg q := by
  constructor
  · intro h
    exact ⟨h.2.1, h.2.2 q rfl⟩
  · rintro ⟨one, here⟩
    exact ⟨rfl, one, fun x e => e.symm ▸ here⟩

/-- A separation in one fibre refutes every rule which factors through
    a coarser representation of the site. -/
theorem refuteCoarser {β : Type} (project : α → β)
    (x : α) (p : pos x) (n : neg x) :
    ¬ ∃ classify : β → Prop, Opposes pos neg q (fun i => classify (project i)) := by
  rintro ⟨f, _, yes, no⟩
  exact no x (yes x p) n

end SiteFactors
