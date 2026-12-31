/- A pure necessary-condition proof for coordinate projections.
   A label can include a distinguished exterior carrying False.
   No motion, colour or action interpretation is assumed. -/
namespace FiniteSupports

variable {Event Label Fibre : Type}

def present (obs : Event → Label) (axis : Event → Fibre)
    (keep : Label → Prop) (i : Fibre) : Prop :=
  ∃ e, axis e = i ∧ keep (obs e)

theorem project (left right : Event → Label) (axis : Event → Fibre)
    (selected : Label → Prop) (full : ∀ e, selected (left e) ↔ selected (right e))
    (i : Fibre) :
    present left axis selected i ↔ present right axis selected i := by
  constructor
  · rintro ⟨e,h,v⟩
    exact ⟨e,h,(full e).mp v⟩
  · rintro ⟨e,h,v⟩
    exact ⟨e,h,(full e).mpr v⟩

def clip (left right : Event → Label) (axis : Event → Fibre)
    (i : Fibre) (keep : Label → Prop) (c : Label) : Prop :=
  keep c ∧
    (∀ e, axis e = i → left e = c → present right axis keep i) ∧
    (∀ e, axis e = i → right e = c → present left axis keep i)

theorem survives (left right : Event → Label) (axis : Event → Fibre)
    (selected keep : Label → Prop)
    (full : ∀ e, selected (left e) ↔ selected (right e))
    (bound : ∀ c, selected c → keep c) (i : Fibre) :
    ∀ c, selected c → clip left right axis i keep c := by
  intro c h
  refine ⟨bound c h, ?_, ?_⟩
  · intro e same hit
    exact ⟨e,same,bound _ ((full e).mp (hit.symm ▸ h))⟩
  · intro e same hit
    exact ⟨e,same,bound _ ((full e).mpr (hit.symm ▸ h))⟩

theorem repeated (left right : Event → Label) (axis : Event → Fibre)
    (selected keep : Label → Prop)
    (full : ∀ e, selected (left e) ↔ selected (right e))
    (bound : ∀ c, selected c → keep c) (rows : List Fibre) :
    ∀ c, selected c → rows.foldl (fun allowed i => clip left right axis i allowed) keep c := by
  induction rows generalizing keep with
  | nil => exact bound
  | cons i rows ih => exact ih _ (survives left right axis selected keep full bound i)

theorem joint (selected first second : Label → Prop)
    (x : ∀ c, selected c → first c)
    (y : ∀ c, selected c → second c) :
    ∀ c, selected c → first c ∧ second c :=
  fun c h => ⟨x c h,y c h⟩

end FiniteSupports
