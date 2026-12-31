import MemberQuotient

open MemberQuotient

#print axioms MemberQuotient.Path.equal
#print axioms kernel
#print axioms universal
#print axioms union_of_fibres
#print axioms select_classes
#print axioms one_fibre
#print axioms all_minimal
#print axioms forest_sound
#print axioms checked
#print axioms forced
#print axioms reject_split
#print axioms accept_one
#print axioms exact_exclusion
#print axioms checked_minimal
#print axioms minimal_iff_same
#print axioms free_iff_separate
#print axioms distinct_roles
#print axioms deletion_impossible
#print axioms paired_deletions

-- Even if all the supplied pairs commute, gratuitous identifications fail.
example : check (n := 3) [(0, 1)] [(0, 1)] (fun _ => (0 : Fin 1)) (fun _ => 0)
    = false := by decide

-- A fabricated link, an incomplete forest and a non-surjective projection fail independently.
example : check (n := 3) [(0, 1)] [(0, 1), (1, 2)]
    (fun _ => (0 : Fin 1)) (fun _ => 0) = false := by decide
example : check exampleEdges [(0, 3), (1, 2)] (fun _ => (0 : Fin 1))
    (fun _ => 0) = false := by decide
example : check exampleEdges exampleEdges (fun _ => (0 : Fin 2))
    (fun _ => 0) = false := by decide
