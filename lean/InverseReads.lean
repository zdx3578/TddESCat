/- Finite relative readings for a fixed command, prior value and proposed
   replacement. Every occurrence is a separate row. Rejection means only
   failure of this visible predicate family on those rows. -/
namespace InverseReads

def packed (stride x y : Nat) := x + stride * y

theorem noCarry {w x y u v i j k l : Nat}
    (hx : x < w) (hu : u < w) (hi : i < w) (hk : k < w) :
    packed (2*w-1) x y + packed (2*w-1) u v =
    packed (2*w-1) i j + packed (2*w-1) k l ↔
    x + u = i + k ∧ y + v = j + l := by
  let s := 2*w-1
  have h : 0 < s := by dsimp [s]; omega
  have left : x+u < s := by dsimp [s]; omega
  have right : i+k < s := by dsimp [s]; omega
  have plus (a b c d : Nat) :
      packed s a b + packed s c d = (a+c) + s*(b+d) := by
    unfold packed
    rw [Nat.mul_add]
    omega
  change packed s x y + packed s u v = packed s i j + packed s k l ↔ _
  rw [plus, plus]
  constructor
  · intro eq
    have low := congrArg (fun n => n % s) eq
    have high := congrArg (fun n => n / s) eq
    simp only [Nat.add_mul_mod_self_left, Nat.mod_eq_of_lt left, Nat.mod_eq_of_lt right] at low
    simp only [Nat.add_mul_div_left _ _ h, Nat.div_eq_of_lt left, Nat.div_eq_of_lt right,
      Nat.zero_add] at high
    exact ⟨low, high⟩
  · rintro ⟨a,b⟩
    rw [a,b]

structure Row (D : Type) where
  sees : D → Bool
  hit : Bool

variable {D : Type}

def Fits (rows : List (Row D)) (d : D) : Prop :=
  ∀ r ∈ rows, r.sees d = r.hit

def solve (domain : List D) : List (Row D) → List D
  | [] => domain
  | r :: tail => solve (domain.filter (fun d => r.sees d == r.hit)) tail

theorem exactDomain (ds : List D) (rs : List (Row D)) (d : D) :
    d ∈ solve ds rs ↔ d ∈ ds ∧ Fits rs d := by
  induction rs generalizing ds with
  | nil => simp [solve, Fits]
  | cons r tail ih =>
    rw [solve, ih, List.mem_filter]
    simp [Fits, and_assoc]

theorem appendDomain (ds : List D) (xs ys : List (Row D)) :
    solve ds (xs ++ ys) = solve (solve ds xs) ys := by
  induction xs generalizing ds with
  | nil => rfl
  | cons r tail ih => simp only [List.cons_append, solve, ih]

/-- Use a witnessed positive to enumerate the finite domain. All earlier
    negative-only rows must be checked against it too. -/
theorem positiveSeed (rs : List (Row D)) (pos : Row D) (hp : pos ∈ rs)
    (hit : pos.hit = true) (seed : List D) (cover : ∀ d, pos.sees d = true → d ∈ seed)
    (d : D) : d ∈ solve seed rs ↔ Fits rs d := by
  rw [exactDomain]
  exact ⟨And.right, fun ok => ⟨cover d ((ok pos hp).trans hit), ok⟩⟩

theorem removeEvidence (ds : List D) (rs fewer : List (Row D))
    (kept : ∀ r ∈ fewer, r ∈ rs) (d : D) (h : d ∈ solve ds rs) :
    d ∈ solve ds fewer := by
  obtain ⟨hd,fit⟩ := (exactDomain ds rs d).mp h
  exact (exactDomain ds fewer d).mpr ⟨hd, fun r hr => fit r (kept r hr)⟩

def Split (rs : List (Row D)) : Prop :=
  (∃ p ∈ rs, p.hit = true) ∧ (∃ n ∈ rs, n.hit = false)

theorem insufficient (rs : List (Row D)) (split : Split rs) (answer : Bool) :
    ¬ ∀ r ∈ rs, answer = r.hit := by
  rintro allSame
  obtain ⟨⟨p,hp,hit⟩,⟨n,hn,miss⟩⟩ := split
  have eq : true = false := hit.symm.trans ((allSame p hp).symm.trans ((allSame n hn).trans miss))
  cases eq

theorem uniqueFactor (rs : List (Row D)) (d : D) (split : Split rs)
    (fits : Fits rs d) (f : Bool → Bool) (hf : ∀ r ∈ rs, f (r.sees d) = r.hit) :
    ∀ x, f x = x := by
  obtain ⟨⟨p,hp,hit⟩,⟨n,hn,miss⟩⟩ := split
  have point (r : Row D) (hr : r ∈ rs) : f r.hit = r.hit := by
    have h := hf r hr
    rw [fits r hr] at h
    exact h
  intro x
  cases x
  · rw [← miss]; exact point n hn
  · rw [← hit]; exact point p hp

/-- Unknown out-of-bounds queries are distinct from a visible negative. -/
def unanimous (ds : List D) (read : D → Option Bool) : Bool :=
  !ds.isEmpty && ds.all fun d => read d == some false

theorem safeToDeny (ds : List D) (read : D → Option Bool) :
    unanimous ds read = true ↔ ds ≠ [] ∧ ∀ d ∈ ds, read d = some false := by
  cases ds <;> simp [unanimous]

theorem competitorBlocks (ds : List D) (read : D → Option Bool) (d : D)
    (hd : d ∈ ds) (different : read d ≠ some false) : unanimous ds read = false := by
  apply Bool.eq_false_iff.mpr
  intro yes
  exact different (((safeToDeny ds read).mp yes).2 d hd)

/-- The negative branch can return the prior colour only under an additional
    two-valued outcome assumption, not from the binary predicate alone. -/
theorem priorOnly {C : Type} (old target actual : C)
    (two : actual = old ∨ actual = target) (denied : actual ≠ target) :
    actual = old := two.resolve_right denied

/-- Dropping teaching rows can introduce additional fits. The finite
    solution sets coincide precisely when every offset surviving the
    restricted training still satisfies the full ledger. -/
theorem fullVeto (ds : List D) (allRows roots : List (Row D))
    (kept : ∀ r ∈ roots, r ∈ allRows) :
    (∀ d, d ∈ solve ds roots ↔ d ∈ solve ds allRows) ↔
      (∀ d ∈ solve ds roots, Fits allRows d) := by
  constructor
  · intro same d ok
    exact ((exactDomain ds allRows d).mp ((same d).mp ok)).2
  · intro check d
    constructor
    · intro ok
      exact (exactDomain ds allRows d).mpr
        ⟨((exactDomain ds roots d).mp ok).1, check d ok⟩
    · exact removeEvidence ds allRows roots kept d

/-- Equality of the non-ordered domains preserves abstentions at the edge
    as well as agreement. This does not license a causal interpretation. -/
theorem transferDenial (a b : List D) (read : D → Option Bool)
    (same : ∀ d, d ∈ a ↔ d ∈ b) (deny : unanimous a read = true) :
    unanimous b read = true := by
  obtain ⟨nonempty, allFalse⟩ := (safeToDeny a read).mp deny
  apply (safeToDeny b read).mpr
  constructor
  · intro empty
    cases a with
    | nil => exact nonempty rfl
    | cons x xs =>
      have mem := (same x).mp (by simp)
      simp [empty] at mem
  · intro d mem
    exact allFalse d ((same d).mpr mem)

end InverseReads
