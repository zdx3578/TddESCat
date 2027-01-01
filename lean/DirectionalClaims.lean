/- Predicates on a specified domain, including the carrier of physically
   comparable observations. No claim here infers coverage of an open world. -/
namespace DirectionalClaims

def ContainsOn {X : Type} (D P Q : X → Prop) : Prop :=
  ∀ x, D x → P x → Q x

theorem no_counterexample {X : Type} (D P Q : X → Prop) :
    ContainsOn D P Q ↔ ¬ ∃ x, D x ∧ P x ∧ ¬ Q x := by
  constructor
  · rintro h ⟨x, hx, hp, hq⟩
    exact hq (h x hx hp)
  · intro h x hx hp
    exact Classical.byContradiction (fun hq => h ⟨x, hx, hp, hq⟩)

theorem both_directions {X : Type} (D C E : X → Prop) :
    (ContainsOn D E C ∧ ContainsOn D C E) ↔
    (¬ ∃ x, D x ∧ E x ∧ ¬ C x) ∧ (¬ ∃ x, D x ∧ C x ∧ ¬ E x) := by
  rw [no_counterexample, no_counterexample]

-- Partial operation semantics include the domain obligations of both arrows.
def pre {X Y : Type} (f : X → Option Y) (Q : Y → Prop) (x : X) : Prop :=
  ∃ y, f x = some y ∧ Q y

theorem pre_comp {X Y Z : Type} (f : X → Option Y) (g : Y → Option Z) (Q : Z → Prop) :
    pre (fun x => (f x).bind g) Q = pre f (pre g Q) := by
  funext x
  apply propext
  cases h : f x <;> simp [pre, h]

theorem joint_writes {X I Y : Type} (put : I → X → Option Y) (legal : I → Y → Prop) (x : X) :
    (∀ i, pre (put i) (legal i) x) ↔
    (∀ i, ∃ y, put i x = some y ∧ legal i y) := by rfl

structure World (S A O : Type) where
  visible : S → O
  legal : S → A → Prop
  step : S → A → S → Prop
  protectedStep : S → A → S → Prop
  goal : S → Prop

variable {S B A O : Type}

-- The same public history always selects the same command. Different
-- hidden states have no separate branch in this policy.
def wins (m : World S A O) (policy : List O → Option A) :
    Nat → List O → S → Prop
  | 0, _, s => m.goal s
  | n+1, h, s =>
    match policy h with
    | none => m.goal s
    | some a =>
      m.legal s a ∧ (∃ t, m.step s a t) ∧
        ∀ t, m.step s a t →
          m.protectedStep s a t ∧ wins m policy n (m.visible t :: h) t

structure Covers (real : World S A O) (model : World B A O) (π : S → B) : Prop where
  observe : ∀ s, model.visible (π s) = real.visible s
  legal : ∀ s a, model.legal (π s) a → real.legal s a
  live : ∀ s a, real.legal s a → ∃ t, real.step s a t
  complete : ∀ s a t, real.step s a t → model.step (π s) a (π t)
  safe : ∀ s a t, real.step s a t → model.protectedStep (π s) a (π t) → real.protectedStep s a t
  goal : ∀ s, model.goal (π s) → real.goal s

theorem lift_common_policy {real : World S A O} {model : World B A O}
    {π : S → B} (cert : Covers real model π) (policy : List O → Option A)
    (n : Nat) (h : List O) (s : S) :
    wins model policy n h (π s) → wins real policy n h s := by
  induction n generalizing h s with
  | zero => exact cert.goal s
  | succ n ih =>
    rw [wins, wins]
    cases policy h with
    | none => exact cert.goal s
    | some a =>
      rintro ⟨permitted, _, every⟩
      have legal := cert.legal s a permitted
      refine ⟨legal, cert.live s a legal, ?_⟩
      intro t st
      obtain ⟨kept, next⟩ := every (π t) (cert.complete s a t st)
      rw [cert.observe t] at next
      exact ⟨cert.safe s a t st kept, ih _ t next⟩

end DirectionalClaims
