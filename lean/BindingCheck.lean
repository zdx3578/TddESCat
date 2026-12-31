import Binding

/- Data-only runner. The program is a typed DAG, never evaluated as Lean source. -/
open Binding Binding.Kind Binding.Expr

inductive Value where
  | m : Expr member → Value
  | s : Expr scalar → Value
open Value

def operation : String → Nat → List Value → Option Value
  | "input//1/0", 1, [] => some (m (input false))
  | "input//1/0", 2, [] => some (m (input true))
  | "complement/1/1/0", 0, [m a] => some (m (compl a))
  | "complement/0/0/0", 0, [s a] => some (s (compl a))
  | "image/1/0/1", 0, [m a] => some (s (image a))
  | "meet/0.0/0/0", 0, [s a, s b] => some (s (meet a b))
  | "meet/0.1/1/0", 0, [s a, m b] => some (m (gate a b))
  | "meet/1.1/1/0", 0, [m a, m b] => some (m (meet a b))
  | "union/1.1/1/0", 0, [m a, m b] => some (m (union a b))
  | "union/0.0/0/0", 0, [s a, s b] => some (s (union a b))
  | "difference/1.1/1/0", 0, [m a, m b] => some (m (diff a b))
  | "difference/0.0/0/0", 0, [s a, s b] => some (s (diff a b))
  | _, _, _ => none

def decode (wire : String) : Option (Expr member) := do
  let mut values : Array Value := #[]
  let mut order : Array (List Nat) := #[]
  for term in wire.splitOn ";" do
    let symbol :: p :: args := term.splitOn "," | none
    let port ← p.toNat?
    let refs ← args.mapM String.toNat?
    guard (refs.all (fun i => 0 < i && i ≤ values.size))
    let children ← refs.mapM (fun i => values[i - 1]?)
    let next ← operation symbol port children
    let mut ids : List Nat := []
    for j in refs do
      let predecessors ← order[j - 1]?
      for i in predecessors do
        unless ids.contains i do ids := i :: ids
    values := values.push next
    order := order.push (ids.reverse ++ [values.size])
  let some (m root) := values.back? | none
  guard (order.back? == some ((List.range values.size).map (· + 1)))
  return root

def bits (xs : List Bool) := String.mk (xs.map (fun b => if b then '1' else '0'))

def check (line : String) : String := Id.run do
  let [lang, phase, complete, second, headers, roles, out, a, b, wire] :=
      line.splitOn "|" | return "shape"
  if lang != "before/member-1/bool-pair/lexicographic/v1" then return "version"
  if phase != "before" || complete != "1" || second != "1" || headers != "11" ||
      roles != "12" || out != "1" then return "shape"
  if a.isEmpty || a.length != b.length ||
      !(a ++ b).toList.all (fun c => c == '0' || c == '1') then return "domain"
  let some e := decode wire | return "graph"
  let xs := List.zipWith (fun l r => row (l == '1') (r == '1')) a.toList b.toList
  let answers := xs.map (eval e xs)
  if answers != xs.map (finite e (support xs)) then return "inconsistent"
  return "ok|" ++ bits answers ++ "|" ++ bits (signature e)

def main : IO Unit := do
  let stdin ← IO.getStdin
  repeat
    let line ← stdin.getLine
    if line.isEmpty then break
    IO.println (check line.trim)
