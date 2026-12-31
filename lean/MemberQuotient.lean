import Std

namespace MemberQuotient

variable {X C Y : Type} {E : List (X × X)} {q : X → C} {r : C → X}

def Respects (edges : List (X × X)) (f : X → Y) : Prop :=
  ∀ e ∈ edges, f e.1 = f e.2

inductive Path (edges : List (X × X)) : X → X → Prop where
  | refl (x : X) : Path edges x x
  | step (e : X × X) (h : e ∈ edges) : Path edges e.1 e.2
  | symm {x y} : Path edges x y → Path edges y x
  | trans {x y z} : Path edges x y → Path edges y z → Path edges x z

theorem Path.equal {x y : X} {f : X → Y} (p : Path E x y) (h : Respects E f) : f x = f y := by
  induction p with
  | refl => rfl
  | step e he => exact h e he
  | symm _ ih => exact ih.symm
  | trans _ _ hi hj => exact hi.trans hj

/-- A section rejects missing classes. Paths reject unsupported identifications. -/
structure Certificate (edges : List (X × X)) (label : X → C) (rep : C → X) : Prop where
  commute : Respects edges label
  sectionEq : ∀ j, label (rep j) = j
  witness : ∀ x, Path edges x (rep (label x))

theorem kernel (h : Certificate E q r) (x y : X) : q x = q y ↔ Path E x y := by
  constructor
  · intro eq
    apply (h.witness x).trans
    rw [eq]
    exact (h.witness y).symm
  · exact fun p => p.equal h.commute

theorem universal (h : Certificate E q r) {f : X → Y} (hf : Respects E f) :
    ∃ g : C → Y, (∀ x, f x = g (q x)) ∧
      ∀ g' : C → Y, (∀ x, f x = g' (q x)) → ∀ j, g j = g' j := by
  refine ⟨fun j => f (r j), fun x => (h.witness x).equal hf, ?_⟩
  intro g' hg j
  exact (hg (r j)).trans (congrArg g' (h.sectionEq j))

variable {B : List X} {p : X → Prop}

def Solution (edges : List (X × X)) (ban : List X) (select : X → Prop) : Prop :=
  Respects edges select ∧ ∀ x ∈ ban, ¬select x

def Allowed (label : X → C) (ban : List X) (j : C) : Prop :=
  ∀ x ∈ ban, label x ≠ j

def Minimal (edges : List (X × X)) (ban : List X) (select : X → Prop) : Prop :=
  Solution edges ban select ∧ (∃ x, select x) ∧
  ∀ s : X → Prop, Solution edges ban s → (∃ x, s x) →
    (∀ x, s x → select x) → ∀ x, select x → s x

theorem union_of_fibres (h : Certificate E q r) (hp : Solution E B p) (x : X) :
    p x ↔ ∃ j, Allowed q B j ∧ p (r j) ∧ q x = j := by
  constructor
  · intro px
    refine ⟨q x, ?_, ((h.witness x).equal hp.1).mp px, rfl⟩
    intro y hy eq
    exact hp.2 y hy (((kernel h x y).mp eq.symm).equal hp.1 |>.mp px)
  · rintro ⟨j, _, hj, eq⟩
    subst j
    exact ((h.witness x).equal hp.1).mpr hj

theorem select_classes (h : Certificate E q r) {s : C → Prop}
    (hs : ∀ j, s j → Allowed q B j) : Solution E B (fun x => s (q x)) := by
  constructor
  · exact fun e he => congrArg s (h.commute e he)
  · exact fun x hx sx => hs (q x) sx x hx rfl

theorem one_fibre (h : Certificate E q r) {j : C} (a : Allowed q B j) :
    Minimal E B (fun x => q x = j) := by
  refine ⟨select_classes h (s := fun k => k = j) (fun k hk => hk.symm ▸ a),
    ⟨r j, h.sectionEq j⟩, ?_⟩
  rintro s hs ⟨y, sy⟩ sub x hx
  exact (((kernel h y x).mp ((sub y sy).trans hx.symm)).equal hs.1).mp sy

theorem all_minimal (h : Certificate E q r) (m : Minimal E B p) :
    ∃ j, Allowed q B j ∧ ∀ x, p x ↔ q x = j := by
  obtain ⟨y, py⟩ := m.2.1
  obtain ⟨j, a, _, eq⟩ := (union_of_fibres h m.1 y).mp py
  have sub : ∀ x, q x = j → p x := fun x hx =>
    (((kernel h y x).mp (eq.trans hx.symm)).equal m.1.1).mp py
  exact ⟨j, a, fun x => ⟨m.2.2 _ (one_fibre h a).1 ⟨y, eq⟩ sub x, sub x⟩⟩

end MemberQuotient

namespace MemberQuotient

variable {n k : Nat}

abbrev Edge (n : Nat) := Fin n × Fin n
abbrev Labels (n : Nat) := Vector (Fin n) n

def link (v : Labels n) (e : Edge n) : Labels n :=
  let a := v[e.1.val]
  let b := v[e.2.val]
  v.map (fun t => if t = b then a else t)

def Connected (E : List (Edge n)) (v : Labels n) : Prop :=
  ∀ i : Fin n, Path E i v[i.val]

theorem add_link {E : List (Edge n)} {v : Labels n} (h : Connected E v)
    {e : Edge n} (he : e ∈ E) : Connected E (link v e) := by
  intro i
  simp only [link, Vector.getElem_map]
  split
  · rename_i hi
    exact (h i).trans (hi.symm ▸ ((h e.2).symm.trans
      ((Path.step e he).symm.trans (h e.1))))
  · exact h i

theorem forest_sound {E F : List (Edge n)}
    (part : ∀ e ∈ F, e ∈ E) {v : Labels n} (h : Connected E v) :
    Connected E (F.foldl link v) := by
  induction F generalizing v with
  | nil => exact h
  | cons e es ih =>
    exact ih (fun a ha => part a (List.mem_cons_of_mem e ha))
      (add_link h (part e (List.mem_cons_self ..)))

def labels (F : List (Edge n)) : Labels n :=
  F.foldl link (Vector.ofFn id)

def check (E F : List (Edge n)) (q : Fin n → Fin k) (r : Fin k → Fin n) : Bool :=
  let v := labels F
  decide (∀ e ∈ F, e ∈ E) && decide (∀ e ∈ E, q e.1 = q e.2) &&
    decide (∀ j, q (r j) = j) && decide (∀ x, v[x.val] = v[(r (q x)).val])

theorem checked {E F : List (Edge n)} {q : Fin n → Fin k} {r : Fin k → Fin n}
    (ok : check E F q r = true) : Certificate E q r := by
  simp only [check, Bool.and_eq_true, decide_eq_true_eq] at ok
  obtain ⟨⟨⟨part, comm⟩, sectionEq⟩, same⟩ := ok
  have identity : Connected E (Vector.ofFn id) := by
    intro i
    simp only [Vector.getElem_ofFn, Fin.eta, id_eq]
    exact Path.refl _
  have h : Connected E (labels F) := forest_sound part identity
  refine ⟨comm, sectionEq, ?_⟩
  intro x
  apply (h x).trans
  rw [same x]
  exact (h (r (q x))).symm

def exampleEdges : List (Edge 4) := [(0, 3), (1, 2), (2, 3)]

theorem forced {Y : Type} {f : Fin 4 → Y} (h : Respects exampleEdges f) :
    ∀ x, f x = f 3 := by
  have a : f 0 = f 3 := h (0,3) (by decide)
  have b : f 1 = f 2 := h (1,2) (by decide)
  have c : f 2 = f 3 := h (2,3) (by decide)
  intro x
  have all : x = 0 ∨ x = 1 ∨ x = 2 ∨ x = 3 := by omega
  rcases all with hx | hx | hx | hx <;> subst x
  · exact a
  · exact b.trans c
  · exact c
  · rfl

theorem reject_split :
    check exampleEdges exampleEdges (fun i => if i = 0 ∨ i = 3 then 0 else (1 : Fin 2))
      (fun j => ⟨j.val, by omega⟩) = false := by decide

theorem accept_one :
    check exampleEdges exampleEdges (fun _ => (0 : Fin 1)) (fun _ => 0) = true := by decide

end MemberQuotient

namespace MemberQuotient

variable {n k : Nat}

def permits (q : Fin n → Fin k) (B : List (Fin n)) (j : Fin k) : Bool :=
  !(B.any (fun x => q x == j))

theorem exact_exclusion {q : Fin n → Fin k} {B : List (Fin n)} {j : Fin k} :
    permits q B j = true ↔ Allowed q B j := by
  simp [permits, Allowed]

theorem checked_minimal {E F : List (Edge n)} {q : Fin n → Fin k} {r : Fin k → Fin n}
    {B : List (Fin n)} {j : Fin k} (ok : check E F q r = true) :
    permits q B j = true ↔ Minimal E B (fun x => q x = j) := by
  rw [exact_exclusion]
  exact ⟨one_fibre (checked ok), fun m => m.1.2⟩

end MemberQuotient

namespace MemberQuotient

variable {X C : Type} {E : List (X × X)} {q : X → C} {r : C → X}
  {B : List X} {p : X → Prop}

/-- At least one element is required. An empty support is never an atom. -/
theorem minimal_iff_same (h : Certificate E q r) (hp : Solution E B p) (some : ∃ x, p x) :
    Minimal E B p ↔ ∀ x y, p x → p y → q x = q y := by
  constructor
  · intro m x y hx hy
    obtain ⟨_, _, single⟩ := all_minimal h m
    exact ((single x).mp hx).trans ((single y).mp hy).symm
  · intro same
    refine ⟨hp, some, ?_⟩
    rintro s hs ⟨x, hx⟩ sub y hy
    exact (((kernel h x y).mp (same x y (sub x hx) hy)).equal hs.1).mp hx

/-- Every subset of the selected members can be chosen independently.
    This statement is about one set of equations only. -/
def FreeSubsets (edges : List (X × X)) (ban : List X) (select : X → Prop) : Prop :=
  ∀ s : X → Prop, (∀ x, s x → select x) → Solution edges ban s

theorem free_iff_separate (h : Certificate E q r) (hp : Solution E B p) :
    FreeSubsets E B p ↔ ∀ x y, p x → p y → q x = q y → x = y := by
  constructor
  · intro free x y hx _ eq
    have one := free (fun z => x = z) (fun _ he => he ▸ hx)
    exact (((kernel h x y).mp eq).equal one.1).mp rfl
  · intro separate s sub
    refine ⟨?_, fun x hx sx => hp.2 x hx (sub x sx)⟩
    intro e he
    have pe := hp.1 e he
    apply propext
    constructor
    · intro sx
      have hx := sub _ sx
      exact (congrArg s (separate _ _ hx (pe.mp hx) (h.commute e he))).mp sx
    · intro sy
      have hy := sub _ sy
      exact (congrArg s (separate _ _ (pe.mpr hy) hy (h.commute e he))).mpr sy

theorem distinct_roles (h : Certificate E q r) (hp : Solution E B p)
    {x y : X} (hx : p x) (hy : p y) (ne : x ≠ y) :
    Minimal E B p → ¬ FreeSubsets E B p := by
  intro m free
  exact ne ((free_iff_separate h hp).mp free x y hx hy
    ((minimal_iff_same h hp ⟨x, hx⟩).mp m x y hx hy))

/-- Removing any one member of a multi-element atom destroys solvability. -/
theorem deletion_impossible (m : Minimal E B p) {x y : X} (hx : p x) (hy : p y) (ne : x ≠ y) :
    ¬ Solution E B (fun z => p z ∧ x ≠ z) := by
  intro drop
  exact (m.2.2 _ drop ⟨y, hy, ne⟩ (fun _ hz => hz.1) x hx).2 rfl

end MemberQuotient

namespace MemberQuotient

-- Two disjoint pairs. Every one-point deletion fails, although either
-- pair is an admissible nonempty proper subset of the full support.
theorem paired_deletions :
    let edges : List (Fin 4 × Fin 4) := [(0, 1), (2, 3)]
    Solution edges [] (fun _ => True) ∧
    (∀ x, ¬ Solution edges [] (fun z => x ≠ z)) ∧
    ¬ Minimal edges [] (fun _ => True) := by
  dsimp only
  refine ⟨by simp [Solution, Respects], ?_, ?_⟩
  · intro x h
    have a : x ≠ 0 ↔ x ≠ 1 := Iff.of_eq (h.1 (0, 1) (by simp))
    have b : x ≠ 2 ↔ x ≠ 3 := Iff.of_eq (h.1 (2, 3) (by simp))
    have cases : ∀ v : Fin 4, v = 0 ∨ v = 1 ∨ v = 2 ∨ v = 3 := by decide
    rcases cases x with rfl | rfl | rfl | rfl
    · exact (a.mpr (by decide)) rfl
    · exact (a.mp (by decide)) rfl
    · exact (b.mpr (by decide)) rfl
    · exact (b.mp (by decide)) rfl
  · intro m
    have partialPair : Solution ([(0, 1), (2, 3)] : List (Fin 4 × Fin 4)) []
        (fun z => z = 0 ∨ z = 1) := by simp [Solution, Respects]
    have bad := m.2.2 _ partialPair ⟨0, Or.inl rfl⟩ (fun _ _ => trivial) 2 trivial
    simp at bad

end MemberQuotient
