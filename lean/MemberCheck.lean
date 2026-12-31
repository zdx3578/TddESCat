import MemberQuotient

open MemberQuotient

/-- Input and output labels on the wire start at 1. -/
def number (n : Nat) (s : String) : Option (Fin n) := do
  let some (i+1) := s.toNat? | none
  if h : i < n then some ⟨i, h⟩ else none

def pair (k n : Nat) (s : String) : Option (Fin k × Fin n) := do
  let [a, b] := s.splitOn "," | none
  return (← number k a, ← number n b)

def entries {α} (p : String → Option α) (s : String) : Option (List α) :=
  if s.isEmpty then some [] else (s.splitOn ";").mapM p

def index {α} (n : Nat) (xs : List α) : Option (Fin n → α) := do
  if h : xs.length = n then
    let v : Vector α n := ⟨xs.toArray, by simp [h]⟩
    return fun i => v[i.val]
  else none

/-- Replay the submitted row order. Reject redundant, out-of-order or missing links. -/
def links (E : List (Edge n)) : List (Fin E.length) := Id.run do
  let mut v : Labels n := Vector.ofFn id
  let mut ans := []
  for i in List.finRange E.length do
    let e := E.get i
    if v[e.1.val] != v[e.2.val] then
      ans := i :: ans
      v := link v e
  return ans.reverse

def classify (q : Fin n → Fin k) (B : List (Fin n)) (permit deny : String) : Option Bool := do
  let allowed ← entries (number k) permit
  let blocked ← entries (pair k n) deny
  let js := List.finRange k
  let bans := js.filterMap (fun j => (B.find? (fun x => q x == j)).map (fun x => (j,x)))
  return allowed == js.filter (permits q B) && blocked == bans

def certify (q : Fin n → Fin k) (E : List (Edge n)) (rows : String) : Option Bool := do
  let es ← entries (number E.length) rows
  guard (es == links E)
  let F := es.map E.get
  let reps ← (List.finRange k).mapM fun j => (List.finRange n).find? (fun x => q x == j)
  let r ← index k reps
  return check E F q r

def verifyLabels (n k : Nat) (image pairs rows excluded permit deny : String) : Option Bool := do
  let q ← index n (← entries (number k) image)
  let E ← entries (pair n n) pairs
  let B ← entries (number n) excluded
  let ok ← certify q E rows
  let clean ← classify q B permit deny
  return ok && clean

def validate (s : String) : Option Bool := do
  let [width, pairs, excluded, image, rows, permit, deny] := s.splitOn "|" | none
  let n ← width.toNat?
  guard (0 < n)
  let ids ← entries (number n) image
  let k := ids.eraseDups.length
  guard (ids.eraseDups.map Fin.val == List.range k)
  verifyLabels n k image pairs rows excluded permit deny

def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    IO.println (if validate line.trim == some true then "accepted" else "rejected")
