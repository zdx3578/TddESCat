import DirectionalClaims
open DirectionalClaims
#print axioms DirectionalClaims.no_counterexample
#print axioms DirectionalClaims.both_directions
#print axioms DirectionalClaims.pre_comp
#print axioms DirectionalClaims.joint_writes
#print axioms DirectionalClaims.lift_common_policy

example : ¬ ContainsOn (fun _ : Bool => True) (fun x => x = true) (fun _ => False) :=
  fun h => h true trivial rfl
example : ContainsOn (fun _ : Bool => True) (fun _ => False) (fun x => x = true) :=
  fun _ _ h => h.elim
example : ¬pre (fun _ : Nat => none) (fun _ : Nat => True) 0 := by simp [pre]
