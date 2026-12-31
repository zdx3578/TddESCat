import FinitePrograms

open FinitePrograms

/- Only the complete one-table, first-axis fragment is admitted here.
   Material is a data-only stream. A caller cannot supply Lean code. -/
def decodeGraph (wire : String) (agreement : Bool) : Option Query := do
  let "input//3/0,1" :: nodes := wire.splitOn ";" | none
  let mut inner := false
  let mut outer := false
  let mut projected := false
  let mut previous := 1
  for node in nodes do
    let [name,"0",arg] := node.splitOn "," | none
    guard (arg == toString previous)
    previous := previous + 1
    if projected then
      guard (name == "complement/2/2/0")
      outer := !outer
    else if name == "image/3/2/1" then
      projected := true
    else
      guard (name == "complement/3/3/0")
      inner := !inner
  guard projected
  return ⟨inner,outer,agreement⟩

def readState : String → Option State
  | "00" => some (false,false)
  | "01" => some (false,true)
  | "10" => some (true,false)
  | "11" => some (true,true)
  | _ => none

def check (text : String) : Bool := Id.run do
  let "typed/visible-pure/1" :: "receipt" :: "complete" :: consumer :: wire :: table :: rest :=
      text.splitOn "|" | return false
  if consumer != "agreement" && consumer != "changed" then return false
  let some m := decodeGraph wire (consumer == "agreement") | return false
  let some rows := (table.splitOn ",").mapM readState | return false
  let a := step m initial false
  let b := step m initial true
  let reach := [a,b,step m a true]
  if rows.eraseDups != rows || !rows.all reach.contains || !reach.all rows.contains then return false
  match rest with
  | [] => return closed m rows
  | ["one"] => return singleton m
  | _ => return false

def main : IO Unit := do
  let stdin ← IO.getStdin
  repeat
    let line ← stdin.getLine
    if line.isEmpty then break
    IO.println (if check line.trim then "closed" else "rejected")
