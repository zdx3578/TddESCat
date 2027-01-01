import InverseReads
open InverseReads
#print axioms InverseReads.noCarry
#print axioms InverseReads.exactDomain
#print axioms InverseReads.appendDomain
#print axioms InverseReads.positiveSeed
#print axioms InverseReads.removeEvidence
#print axioms InverseReads.insufficient
#print axioms InverseReads.uniqueFactor
#print axioms InverseReads.safeToDeny
#print axioms InverseReads.competitorBlocks
#print axioms InverseReads.priorOnly

private def hit : Row Nat := ⟨fun x => x == 0 || x == 1, true⟩
private def miss : Row Nat := ⟨fun x => x == 1, false⟩
example : solve [0,1,2] [miss,hit] = [0] := by decide
example : solve [0,1,2] [hit] = [0,1] := by decide
example : unanimous ([] : List Nat) (fun _ => some false) = false := by decide
example : unanimous [0,1] (fun x => some (x == 1)) = false := by decide
example : unanimous [0,1] (fun x => if x == 0 then some false else none) = false := by decide
example : unanimous [0,1] (fun _ => some false) = true := by decide
example : (2 : Nat) ≠ 1 ∧ (2 : Nat) ≠ 0 := by decide

#print axioms InverseReads.fullVeto
#print axioms InverseReads.transferDenial

-- Identical answers on one input can conceal an extra offset.
example : unanimous [1] (fun _ => some false) = unanimous [1, 2] (fun _ => some false) := by decide
example : unanimous [1] (fun d => if d == 1 then some false else none) ≠
    unanimous [1, 2] (fun d => if d == 1 then some false else none) := by decide
