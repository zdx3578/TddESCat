import FiniteTransport
open FiniteTransport
#print axioms FiniteTransport.range_exact
#print axioms FiniteTransport.from_mismatch
#print axioms FiniteTransport.exact_shift
#print axioms FiniteTransport.injective
#print axioms FiniteTransport.onto
#print axioms FiniteTransport.all_origins
example : apply 6 1 4 6 = 4 := by decide
example : apply 6 2 4 6 = 4 := by decide
example : apply 6 1 4 3 ≠ apply 6 2 4 3 := by decide
example : residue 6 (-2) = residue 6 4 := by decide
