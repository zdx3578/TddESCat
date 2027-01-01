import FiniteTransport

namespace TransportReversal
open FiniteTransport

/-- On a nonzero step, the complementary step acts on the very same interval. -/
theorem roundTrip {m start step x : Int}
    (s : 0 < step ∧ step < m) (h : inside m start x) :
    inside m start (apply m start step x) ∧
    apply m start (m - step) (apply m start step x) = x := by
  refine ⟨image (by omega) h, ?_⟩
  unfold inside at *
  unfold apply
  split <;> split <;> omega

theorem otherOrder {m start step x : Int}
    (s : 0 < step ∧ step < m) (h : inside m start x) :
    inside m start (apply m start (m - step) x) ∧
    apply m start step (apply m start (m - step) x) = x := by
  have rev := roundTrip (step := m - step) (by omega) h
  rw [show m - (m - step) = step by omega] at rev
  exact rev

/-- For any transverse coordinate type the inverse restores a whole
    support, without an ordering or a known pairing of its members. -/
def push {α : Type} (f : Int → Int) (S : Int → α → Prop) (y : Int) (j : α) :=
  ∃ x, S x j ∧ f x = y

theorem supports {α : Type} {m start step : Int} (S : Int → α → Prop)
    (s : 0 < step ∧ step < m)
    (h : ∀ x j, S x j → inside m start x) (x : Int) (j : α) :
    push (apply m start (m - step)) (push (apply m start step) S) x j ↔ S x j := by
  constructor
  · rintro ⟨y, ⟨a, ha, rfl⟩, eq⟩
    rw [(roundTrip s (h a j ha)).2] at eq
    exact eq ▸ ha
  · intro hx
    exact ⟨_, ⟨x, hx, rfl⟩, (roundTrip s (h x j hx)).2⟩

theorem uniqueUndo {m start step x y : Int} (s : 0 < step ∧ step < m)
    (h : inside m start x) (b : inside m start y) :
    apply m start step y = x ↔ y = apply m start (m - step) x := by
  constructor
  · intro e
    exact injective (step := step) b (otherOrder s h).1 (e.trans (otherOrder s h).2.symm)
  · rintro rfl
    exact (otherOrder s h).2

end TransportReversal
