import TransportReversal
open FiniteTransport
#print axioms TransportReversal.roundTrip
#print axioms TransportReversal.otherOrder
#print axioms TransportReversal.supports
#print axioms TransportReversal.uniqueUndo

example : apply 5 2 3 (apply 5 2 2 6) = 6 := by decide
example : apply 5 2 2 (apply 5 2 3 2) = 2 := by decide
example : apply 5 2 2 (apply 5 2 3 1) ≠ 1 := by decide
-- The intermediate value 3 is legal in both intervals, but 1 is not.
example : inside 5 2 (apply 5 1 2 1) ∧ apply 5 2 3 (apply 5 1 2 1) ≠ 1 := by
  unfold inside
  decide
