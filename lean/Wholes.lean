/- Independent mathematical obligations of the pure whole interface.
   In particular, this file does not assume the implementation of a pushout
   or that a physical intervention has occurred. -/
namespace Wholes

structure Graph where
  V : Type
  E : Type
  ends : E → Bool → V

structure Map (G H : Graph) where
  v : G.V → H.V
  e : G.E → H.E
  incidence : ∀ x k, v (G.ends x k) = H.ends (e x) k

section Glue
variable {U V W X : Type}

/-- Only the declared span generates identifications. -/
inductive Attach (l : U → V) (r : U → W) : V ⊕ W → V ⊕ W → Prop
  | shared (x : U) : Attach l r (.inl (l x)) (.inr (r x))

def lift {l : U → V} {r : U → W} (a : V → X) (b : W → X)
    (ok : ∀ s, a (l s) = b (r s)) : Quot (Attach l r) → X :=
  Quot.lift (Sum.elim a b) (by
    intro _ _ h
    cases h with
    | shared s => exact ok s)

variable {S L R H : Graph} (l : Map S L) (r : Map S R)

def pushout : Graph where
  V := Quot (Attach l.v r.v)
  E := Quot (Attach l.e r.e)
  ends := lift
    (fun e k => Quot.mk (Attach l.v r.v) (.inl (L.ends e k)))
    (fun e k => Quot.mk (Attach l.v r.v) (.inr (R.ends e k)))
    (by
      intro s
      funext k
      dsimp
      rw [← l.incidence, ← r.incidence]
      exact Quot.sound (.shared _))

def inl : Map L (pushout l r) where
  v x := Quot.mk _ (.inl x)
  e x := Quot.mk _ (.inl x)
  incidence _ _ := rfl

def inr : Map R (pushout l r) where
  v x := Quot.mk _ (.inr x)
  e x := Quot.mk _ (.inr x)
  incidence _ _ := rfl

structure Extends (a : Map L H) (b : Map R H) (t : Map (pushout l r) H) : Prop where
  vl : ∀ x, t.v ((inl l r).v x) = a.v x
  vr : ∀ x, t.v ((inr l r).v x) = b.v x
  el : ∀ x, t.e ((inl l r).e x) = a.e x
  er : ∀ x, t.e ((inr l r).e x) = b.e x

theorem glue_unique (a : Map L H) (b : Map R H)
    (hv : ∀ x, a.v (l.v x) = b.v (r.v x))
    (he : ∀ x, a.e (l.e x) = b.e (r.e x)) :
    ∃ t, Extends l r a b t ∧ ∀ u, Extends l r a b u → u = t := by
  let t : Map (pushout l r) H := {
    v := lift a.v b.v hv
    e := lift a.e b.e he
    incidence := by
      intro x k
      induction x using Quot.ind with
      | _ x =>
        cases x with
        | inl s => exact a.incidence s k
        | inr s => exact b.incidence s k }
  refine ⟨t, ⟨fun _ => rfl, fun _ => rfl, fun _ => rfl, fun _ => rfl⟩, ?_⟩
  intro u h
  have v : u.v = t.v := by
    funext x
    induction x using Quot.ind with
    | _ x =>
      cases x with
      | inl z => exact h.vl z
      | inr z => exact h.vr z
  have e : u.e = t.e := by
    funext x
    induction x using Quot.ind with
    | _ x =>
      cases x with
      | inl z => exact h.el z
      | inr z => exact h.er z
  cases u
  cases v
  cases e
  rfl

end Glue

/- Pure, single-output, sorted binary wirings. A consumer sees rejection,
   unknown and known answers separately. A total slot may be changed on its
   own. A partial operation also requires the two-endpoint check whenever
   the intermediate mixed binding is not legal. -/
inductive Answer (α : Type)
  | rejected
  | unknown
  | defined (value : α)

structure Signature where
  Ty : Type
  Value : Ty → Type
  Output : Ty → Type
  obs : ∀ t, Value t → Answer (Output t)
  op : Ty → Ty → Ty → Type
  run : ∀ {x y z}, op x y z → Value x → Value y → Value z
  legal : ∀ {x y z}, op x y z → Value x → Value y → Prop
  check : ∀ {x y z} (f : op x y z) a b, Decidable (legal f a b)

inductive Wiring (s : Signature) : s.Ty → Type where
  | port {x} (i : Nat) : Wiring s x
  | node {x y z} (f : s.op x y z) (a : Wiring s x) (b : Wiring s y) : Wiring s z

variable {s : Signature}
def evaluate (env : ∀ x, Nat → s.Value x) : {t : s.Ty} → Wiring s t → s.Value t
  | _, .port i => env _ i
  | _, .node f a b => s.run f (evaluate env a) (evaluate env b)

structure Checked (s : Signature) : Prop where
  left : ∀ {x y z} (f : s.op x y z) a b c,
    s.obs x a = s.obs x c → s.legal f c b →
    s.obs z (s.run f a b) = s.obs z (s.run f c b)
  right : ∀ {x y z} (f : s.op x y z) c b d,
    s.obs y b = s.obs y d → s.legal f c b →
    s.obs z (s.run f c b) = s.obs z (s.run f c d)
  joint : ∀ {x y z} (f : s.op x y z) a b c d,
    s.obs x a = s.obs x c → s.obs y b = s.obs y d → ¬s.legal f c b →
    s.obs z (s.run f a b) = s.obs z (s.run f c d)

theorem substitution (ok : Checked s) {t} (program : Wiring s t)
    (input other : ∀ x, Nat → s.Value x)
    (same : ∀ x i, s.obs x (input x i) = s.obs x (other x i)) :
    s.obs t (evaluate input program) = s.obs t (evaluate other program) := by
  induction program with
  | port i => exact same _ i
  | node f l r a b =>
    cases s.check f (evaluate other l) (evaluate input r) with
    | isTrue h => exact Eq.trans (ok.left f _ _ _ a h) (ok.right f _ _ _ b h)
    | isFalse h => exact ok.joint f _ _ _ _ a b h

/- Every omitted witness is dominated by a retained witness on every
   generator. This is a premise about the specific event and consumer. -/
inductive Assembly (P : Type)
  | unit
  | member (p : P)
  | join (a b : Assembly P)

variable {P W : Type} (reads : P → W → Prop) (keep : W → Prop)
def expand : Assembly P → W → Prop
  | .unit, _ => True
  | .member p, w => reads p w
  | .join a b, w => expand a w ∧ expand b w

def compact : Assembly P → W → Prop
  | .unit, w => keep w
  | .member p, w => keep w ∧ reads p w
  | .join a b, w => compact a w ∧ compact b w

theorem projection (a : Assembly P) (w : W) :
    compact reads keep a w ↔ keep w ∧ expand reads a w := by
  induction a with
  | unit => exact ⟨fun h => ⟨h,trivial⟩, fun h => h.1⟩
  | member _ => rfl
  | join l r hl hr =>
    constructor
    · intro h
      exact ⟨(hl.mp h.1).1,(hl.mp h.1).2,(hr.mp h.2).2⟩
    · intro h
      exact ⟨hl.mpr ⟨h.1,h.2.1⟩,hr.mpr ⟨h.1,h.2.2⟩⟩

theorem fold_exact (covers : ∀ w, ∃ v, keep v ∧ ∀ p, reads p w → reads p v)
    (a : Assembly P) : (∃ w, compact reads keep a w) ↔ (∃ w, expand reads a w) := by
  constructor
  · rintro ⟨w,h⟩
    exact ⟨w, ((projection reads keep a w).mp h).2⟩
  · rintro ⟨w,h⟩
    obtain ⟨v,retained,dominates⟩ := covers w
    refine ⟨v, (projection reads keep a v).mpr ⟨retained, ?_⟩⟩
    induction a with
    | unit => trivial
    | member p => exact dominates p h
    | join l r hl hr => exact ⟨hl h.1,hr h.2⟩

/-- The maximal distinct supports are separated by the context made of
    all generators in the support. Under this checked isolation premise
    there is no further merge that preserves all continuations. -/
theorem all_continuations
    (covers : ∀ w, ∃ v, keep v ∧ ∀ p, reads p w → reads p v)
    (isolate : ∀ w, keep w → ∃ c, ∀ v, compact reads keep c v ↔ v = w)
    (a b : Assembly P) :
    (∀ c, (∃ w, expand reads (.join a c) w) ↔ (∃ w, expand reads (.join b c) w)) ↔
      ∀ w, compact reads keep a w ↔ compact reads keep b w := by
  have resume (x c : Assembly P) :
      (∃ w, expand reads (.join x c) w) ↔
      (∃ w, compact reads keep x w ∧ compact reads keep c w) :=
    (fold_exact reads keep covers (.join x c)).symm
  have test {w : W} (k : keep w) :
      ∃ c, ∀ x, (∃ v, expand reads (.join x c) v) ↔ compact reads keep x w := by
    obtain ⟨c,single⟩ := isolate w k
    refine ⟨c, fun x => (resume x c).trans ?_⟩
    constructor
    · rintro ⟨v,h,hv⟩
      exact (single v).mp hv ▸ h
    · exact fun h => ⟨w,h,(single w).mpr rfl⟩
  constructor
  · intro same w
    constructor
    · intro h
      obtain ⟨c,t⟩ := test (((projection reads keep a w).mp h).1)
      exact (t b).mp ((same c).mp ((t a).mpr h))
    · intro h
      obtain ⟨c,t⟩ := test (((projection reads keep b w).mp h).1)
      exact (t a).mp ((same c).mpr ((t b).mpr h))
  · intro same c
    refine (resume a c).trans (Iff.trans ?_ (resume b c).symm)
    constructor
    · rintro ⟨w,h,t⟩
      exact ⟨w,(same w).mp h,t⟩
    · rintro ⟨w,h,t⟩
      exact ⟨w,(same w).mpr h,t⟩

/-- A binding chooses which members must agree at a common witness. -/
def intersection (members : P → Prop) (w : W) : Prop :=
  keep w ∧ ∀ p, members p → reads p w

/-- For a member that must be omitted, it suffices to try the family of
    all allowed generators whose supports include the target. A remaining
    extra witness rules out every subfamily at once. -/
theorem omit_member_iff (target : W → Prop) (forbidden : P) :
    (∃ members, ¬ members forbidden ∧
        ∀ w, intersection reads keep members w ↔ target w) ↔
      ∀ w, intersection reads keep
        (fun p => p ≠ forbidden ∧ ∀ x, target x → reads p x) w ↔ target w := by
  constructor
  · rintro ⟨members, absent, correct⟩ w
    constructor
    · intro h
      apply (correct w).mp
      refine ⟨h.1, fun p hp => h.2 p ⟨?_, ?_⟩⟩
      · intro eq
        exact absent (eq ▸ hp)
      · exact fun x hx => ((correct x).mpr hx).2 p hp
    · intro h
      exact ⟨((correct w).mpr h).1, fun _ hp => hp.2 w h⟩
  · intro h
    exact ⟨_, fun hp => hp.1 rfl, h⟩

/-- A retained key can certify that a particular check cannot be deleted
    from this binding. It makes no claim about all alternative bindings. -/
theorem local_deletion_iff (family : P → Prop) (p : P) (inside : family p) (w : W) :
    (intersection reads keep (fun q => family q ∧ q ≠ p) w ∧
      ¬ intersection reads keep family w) ↔
      (keep w ∧ (∀ q, family q → q ≠ p → reads q w) ∧ ¬ reads p w) := by
  constructor
  · rintro ⟨⟨hw,h⟩, bad⟩
    refine ⟨hw, fun q hq neq => h q ⟨hq,neq⟩, fun hp => bad ⟨hw, ?_⟩⟩
    intro q hq
    by_cases eq : q = p
    · exact eq.symm ▸ hp
    · exact h q ⟨hq,eq⟩
  · rintro ⟨hw,h,bad⟩
    exact ⟨⟨hw, fun q hq => h q hq.1 hq.2⟩, fun all => bad (all.2 p inside)⟩

end Wholes
