import Std

namespace FinitePrograms

def Need (f : α → Option β) (q : β → Prop) (x : α) : Prop :=
  ∃ y, f x = some y ∧ q y

theorem port (f : α → Option β) (g : β → Option γ) (q : γ → Prop) (x : α) :
    Need (fun s => (f s).bind g) q x ↔ Need f (Need g q) x := by
  cases h : f x <;> simp [Need, h]

theorem shared (f : α → Option β) (p q : β → Prop) (x : α) :
    Need f (fun y => p y ∧ q y) x ↔ Need f p x ∧ Need f q x := by
  cases h : f x <;> simp [Need, h]

def Same (a : Member → A) (b : Member → B) : Prop :=
  ∀ x y, a x = a y ↔ b x = b y

theorem refinement (a : Member → A) (b : Member → B) (extra : Member → C)
    (same : Same a b) :
    Same (fun i => (a i,extra i)) (fun i => (b i,extra i)) := by
  intro x y
  simp [same x y]

structure Query where
  inner : Bool
  outer : Bool
  agreement : Bool
  deriving DecidableEq, Repr

abbrev State := Bool × Bool
def initial : State := (false,false)
def step (m : Query) (s : State) (x : Bool) : State :=
  (s.1 || xor x m.inner, s.2 || !x)

def accepts (m : Query) (s : State) : Bool :=
  xor s.1 m.outer == xor s.2 m.agreement

def closed (m : Query) (rows : List State) : Bool :=
  rows.contains (step m initial false) && rows.contains (step m initial true) &&
  rows.all (fun s => accepts m s && rows.contains (step m s false) && rows.contains (step m s true))

theorem invariant (m : Query) (rows : List State) (h : closed m rows = true)
    (s : State) (hs : s ∈ rows) (tail : List Bool) :
    accepts m (tail.foldl (step m) s) = true := by
  simp only [closed, Bool.and_eq_true, List.all_eq_true, List.contains_iff_mem] at h
  induction tail generalizing s with
  | nil => exact (h.2 s hs).1.1
  | cons x xs ih =>
    apply ih (step m s x)
    cases x
    · exact (h.2 s hs).1.2
    · exact (h.2 s hs).2

theorem observed (m : Query) (word : List Bool) (s : State) :
    word.foldl (step m) s =
      (s.1 || word.any (fun x => xor x m.inner),s.2 || word.any Bool.not) := by
  induction word generalizing s with
  | nil => simp
  | cons bit tail ih => simp [ih, step, Bool.or_assoc]

theorem complete (m : Query) (rows : List State) (h : closed m rows = true)
    (word : List Bool) (valid : word ≠ []) :
    xor (word.any (fun x => xor x m.inner)) m.outer =
    xor (word.any Bool.not) m.agreement := by
  have ok : accepts m (word.foldl (step m) initial) = true := by
    cases word with
    | nil => contradiction
    | cons bit tail =>
      apply invariant m rows h (step m initial bit) _ tail
      simp only [closed, Bool.and_eq_true, List.contains_iff_mem] at h
      cases bit
      · exact h.1.1
      · exact h.1.2
  rw [observed] at ok
  simpa [accepts, initial] using ok

def singleton (m : Query) : Bool :=
  accepts m (step m initial false) && accepts m (step m initial true)

theorem one (m : Query) :
    singleton m = true ↔ ∀ x : Bool,
      xor (xor x m.inner) m.outer = xor (!x) m.agreement := by
  simp [singleton, accepts, step, initial, Bool.forall_bool]

theorem restriction (m : Query) (rows : List State) (h : closed m rows = true) :
    singleton m = true := by
  apply (one m).mpr
  intro x
  simpa using complete m rows h [x] (by simp)

end FinitePrograms
