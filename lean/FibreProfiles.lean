/- Three ordered observations of one site. A shape is its equality
   relation on observations, independent of the names of visible values. -/
namespace FibreProfiles

abbrev Triple (α : Type) := α × α × α
abbrev Shape := Fin 5

def key {α : Type} [DecidableEq α] (t : Triple α) : Shape :=
  let (a,b,c) := t
  if a = b then (if a = c then 0 else 1)
  else (if a = c then 2 else if b = c then 3 else 4)

def comparisons {α : Type} [DecidableEq α] (t : Triple α) : Triple Bool :=
  (decide (t.1 = t.2.1), decide (t.1 = t.2.2), decide (t.2.1 = t.2.2))

def decode (k : Shape) : Triple Bool :=
  (decide (k.val < 2), decide (k.val = 0 ∨ k.val = 2),
    decide (k.val = 0 ∨ k.val = 3))

theorem restore {α : Type} [DecidableEq α] (t : Triple α) :
    decode (key t) = comparisons t := by
  obtain ⟨a,b,c⟩ := t
  by_cases h : a = b
  · subst b
    by_cases i : a = c
    · subst c
      simp [key, comparisons, decode]
    · simp [key, comparisons, decode, i]
  · by_cases i : a = c
    · subst c
      simp [key, comparisons, decode, h, Ne.symm h]
    · by_cases j : b = c
      · simp [key, comparisons, decode, h, i, j]
        decide
      · simp [key, comparisons, decode, h, i, j]
        decide

theorem sameKey {α β : Type} [DecidableEq α] [DecidableEq β]
    (s : Triple α) (t : Triple β) :
    key s = key t ↔ comparisons s = comparisons t := by
  have inj : ∀ i j : Shape, decode i = decode j → i = j := by decide
  rw [← restore s, ← restore t]
  exact ⟨congrArg decode, inj _ _⟩

def scan (mask : Nat) : List Shape → Nat
  | [] => mask
  | k :: rest => if mask = 31 then 31 else scan (mask ||| 2^k.val) rest

theorem full : ∀ k : Shape, (31 : Nat).testBit k.val = true := by decide

theorem membership (mask : Nat) (xs : List Shape) (k : Shape) :
    (scan mask xs).testBit k.val = true ↔ mask.testBit k.val = true ∨ k ∈ xs := by
  induction xs generalizing mask with
  | nil => simp [scan]
  | cons i rest ih =>
    by_cases h : mask = 31
    · subst mask
      simp [scan, full k]
    · rw [scan, if_neg h, ih, Nat.testBit_or, Nat.testBit_two_pow]
      rw [Bool.or_eq_true, decide_eq_true_eq, List.mem_cons, or_assoc, ← Fin.ext_iff, eq_comm (a := i)]

theorem exactSupport {α : Type} [DecidableEq α] (rows : List (Triple α)) (k : Shape) :
    (scan 0 (rows.map key)).testBit k.val = true ↔
      ∃ t ∈ rows, comparisons t = decode k := by
  have inj : ∀ i j : Shape, decode i = decode j → i = j := by decide
  rw [membership]
  simp only [Nat.zero_testBit, Bool.false_eq_true, false_or, List.mem_map]
  constructor
  · rintro ⟨t,h,rfl⟩
    exact ⟨t,h,(restore t).symm⟩
  · rintro ⟨t,h,ht⟩
    exact ⟨t,h,inj _ _ ((restore t).trans ht)⟩

end FibreProfiles
