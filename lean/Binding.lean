import Std

/- Two ordered, total Boolean columns on a finite carrier.
   No row number, multiplicity, side effects or permissions are visible. -/
namespace Binding

inductive Row where
  | ff | ft | tf | tt
  deriving DecidableEq, Repr
open Row

def left : Row → Bool
  | ff | ft => false
  | tf | tt => true

def right : Row → Bool
  | ff | tf => false
  | ft | tt => true

def row : Bool → Bool → Row
  | false, false => ff
  | false, true => ft
  | true, false => tf
  | true, true => tt

abbrev Table := List Row
abbrev Support := Bool × Bool × Bool × Bool
def support (xs : Table) : Support :=
  (xs.contains ff, xs.contains ft, xs.contains tf, xs.contains tt)

def members (s : Support) : Table :=
  (if s.1 then [ff] else []) ++ (if s.2.1 then [ft] else []) ++
  (if s.2.2.1 then [tf] else []) ++ (if s.2.2.2 then [tt] else [])

theorem mem_iff (xs : Table) (r : Row) : r ∈ members (support xs) ↔ r ∈ xs := by
  cases r <;> simp [members, support, List.contains_iff_mem]

theorem canonical (s : Support) : support (members s) = s := by
  obtain ⟨a,b,c,d⟩ := s
  cases a <;> cases b <;> cases c <;> cases d <;> decide

def tables : List Table :=
  [[tt], [tf], [tf,tt], [ft], [ft,tt], [ft,tf], [ft,tf,tt], [ff],
   [ff,tt], [ff,tf], [ff,tf,tt], [ff,ft], [ff,ft,tt], [ff,ft,tf], [ff,ft,tf,tt]]

def contexts : List (Table × Row) := tables.flatMap (fun t => t.map (t, ·))

theorem sizes : tables.length = 15 ∧ contexts.length = 32 ∧ contexts.Nodup := by decide

theorem covers (xs : Table) (r : Row) (h : r ∈ xs) :
    (members (support xs), r) ∈ contexts := by
  have m := (mem_iff xs r).mpr h
  have sub (s : Support) : members s = [] ∨ members s ∈ tables := by
    obtain ⟨a,b,c,d⟩ := s
    cases a <;> cases b <;> cases c <;> cases d <;> decide
  rcases sub (support xs) with e | e
  · rw [e] at m
    contradiction
  · exact List.mem_flatMap.mpr ⟨_, e, List.mem_map.mpr ⟨_, m, rfl⟩⟩

inductive Kind | scalar | member
open Kind

/-- Only the scalar/member meet may broadcast. -/
inductive Expr : Kind → Type where
  | input (second : Bool) : Expr member
  | compl {k : Kind} : Expr k → Expr k
  | image : Expr member → Expr scalar
  | meet {k : Kind} : Expr k → Expr k → Expr k
  | gate : Expr scalar → Expr member → Expr member
  | union {k : Kind} : Expr k → Expr k → Expr k
  | diff {k : Kind} : Expr k → Expr k → Expr k
open Expr

def eval {k} (e : Expr k) (xs : Table) (r : Row) : Bool :=
  match e with
  | .input second => if second then right r else left r
  | .compl a => !(eval a xs r)
  | .image a => xs.any (fun y => eval a xs y)
  | .meet a b | .gate a b => eval a xs r && eval b xs r
  | .union a b => eval a xs r || eval b xs r
  | .diff a b => eval a xs r && !(eval b xs r)

/-- Independent finite semantics. The projection examines only the four available labels. -/
def finite {k} (e : Expr k) (s : Support) (r : Row) : Bool :=
  match e with
  | .input second => if second then right r else left r
  | .compl a => !(finite a s r)
  | .image a => (members s).any (fun y => finite a s y)
  | .meet a b | .gate a b => finite a s r && finite b s r
  | .union a b => finite a s r || finite b s r
  | .diff a b => finite a s r && !(finite b s r)

theorem factors {k} (e : Expr k) (xs : Table) (r : Row) :
    eval e xs r = finite e (support xs) r := by
  induction e generalizing r with
  | image a ih =>
    apply Bool.eq_iff_iff.mpr
    simp only [eval, finite, List.any_eq_true, mem_iff, ih]
  | _ => simp_all [eval, finite]

def signature (e : Expr member) : List Bool :=
  contexts.map (fun p => eval e p.1 p.2)

theorem complete (a b : Expr member) : signature a = signature b ↔
    ∀ (xs : Table) (r : Row), r ∈ xs → eval a xs r = eval b xs r := by
  constructor
  · intro h xs r hr
    have hc : eval a (members (support xs)) r = eval b (members (support xs)) r :=
      List.map_inj_left.mp h _ (covers xs r hr)
    simpa only [factors, canonical] using hc
  · intro h
    apply List.map_inj_left.mpr
    intro p hp
    obtain ⟨t, _, hr⟩ := List.mem_flatMap.mp hp
    obtain ⟨r, hm, rfl⟩ := List.mem_map.mp hr
    exact h _ _ hm

private def add (r : Row) (s : Support) : Support :=
  (ff == r || s.1, ft == r || s.2.1, tf == r || s.2.2.1, tt == r || s.2.2.2)

private theorem size_le (xs : Table) : (members (support xs)).length ≤ xs.length := by
  have grow (r : Row) (s : Support) : (members (add r s)).length ≤ (members s).length + 1 := by
    obtain ⟨a,b,c,d⟩ := s
    cases r <;> cases a <;> cases b <;> cases c <;> cases d <;> decide
  induction xs with
  | nil => decide
  | cons x tail ih =>
    have h : support (x :: tail) = add x (support tail) := by
      simp only [support, add, List.contains_cons]
    rw [h, List.length_cons]
    exact Nat.le_trans (grow _ _) (Nat.add_le_add_right ih 1)

/-- A smaller concrete witness would have a no larger canonical witness. -/
theorem minimum_size (a b : Expr member) (n : Nat)
    (checked : ∀ p ∈ contexts, p.1.length < n → eval a p.1 p.2 = eval b p.1 p.2)
    (xs : Table) (r : Row) (hr : r ∈ xs) (h : eval a xs r ≠ eval b xs r) :
    n ≤ xs.length := by
  have small := size_le xs
  apply Nat.le_of_not_gt
  intro e
  have lt : (members (support xs)).length < n := Nat.lt_of_le_of_lt small e
  have eq := checked _ (covers xs r hr) lt
  exact h (by simpa only [factors, canonical] using eq)

/-- A fixed pair of pure, total, deterministic parents can be inlined. -/
theorem substitution {α : Type} (l r : α → Bool) (xs : List α)
    (a b : Expr member) (h : signature a = signature b) :
    let t := xs.map (fun x => row (l x) (r x))
    t.map (eval a t) = t.map (eval b t) := by
  intro t
  exact List.map_inj_left.mpr ((complete a b).mp h t)

theorem obstruction (e : Expr member) (xs ys : Table) (r : Row)
    (h : support xs = support ys) : eval e xs r = eval e ys r := by
  simp only [factors, h]

-- Constructive converse. Every subset of the 32 cases is expressible.
def requireBit {k} (v : Bool) (e : Expr k) := if v then e else compl e

def label (r : Row) : Expr member :=
  meet (requireBit (left r) (input false)) (requireBit (right r) (input true))

theorem test_label (r y : Row) (xs : Table) : eval (label r) xs y = true ↔ y = r := by
  cases r <;> cases y <;> simp [label, requireBit, eval, left, right]

def present (r : Row) (b : Bool) := requireBit b (image (label r))

theorem test_present (r y : Row) (b : Bool) (xs : Table) :
    eval (present r b) xs y = true ↔ xs.contains r = b := by
  have h : eval (image (label r)) xs y = xs.contains r := by
    apply Bool.eq_iff_iff.mpr
    simp [eval, List.any_eq_true, test_label, List.contains_iff_mem]
  cases b <;> simp only [present, requireBit, Bool.false_eq_true, if_false, if_true] <;>
    simp only [eval] at h ⊢ <;> simp [h]

def atom (s : Support) (r : Row) : Expr member :=
  gate (meet (meet (present ff s.1) (present ft s.2.1))
    (meet (present tf s.2.2.1) (present tt s.2.2.2))) (label r)

theorem test_atom (s : Support) (r y : Row) (xs : Table) :
    eval (atom s r) xs y = true ↔ (support xs, y) = (s, r) := by
  obtain ⟨a,b,c,d⟩ := s
  simp only [atom, eval, Bool.and_eq_true, test_present, test_label, support, Prod.mk.injEq]
  simp [and_assoc]

def synth : List (Support × Row) → Expr member
  | [] => diff (input false) (input false)
  | (s,r) :: tail => union (atom s r) (synth tail)

theorem realization (targets : List (Support × Row)) (xs : Table) (y : Row) :
    eval (synth targets) xs y = true ↔ (support xs, y) ∈ targets := by
  induction targets with
  | nil => simp [synth, eval]
  | cons p t ih => simp only [synth, eval, Bool.or_eq_true, test_atom, ih, List.mem_cons]

-- Check order changes work, never which original image slots are licensed.
theorem verify_all {ι α : Type} [DecidableEq α] (order : List ι)
    (covers : ∀ i, i ∈ order) (a b : ι → α) :
    order.all (fun i => decide (a i = b i)) = true ↔ a = b := by
  simp only [List.all_eq_true, decide_eq_true_eq]
  exact ⟨fun h => funext (fun i => h i (covers i)), fun h i _ => congrFun h i⟩

theorem permission {ι α : Type} [DecidableEq α] [DecidableEq (ι → α)] (order : List ι)
    (covers : ∀ i, i ∈ order) (images : List (ι → α)) (actual : ι → α)
    (cache : (ι → α) → Bool)
    (ok : ∀ v ∈ images, cache v = order.all (fun i => decide (v i = actual i))) :
    images.filter cache = images.filter (fun v => decide (v = actual)) := by
  apply List.filter_congr
  intro v hv
  rw [ok v hv]
  exact Bool.eq_iff_iff.mpr (by simp only [verify_all order covers, decide_eq_true_eq])

end Binding
