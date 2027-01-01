import ResponseCover
open ResponseCover
#print axioms ResponseCover.attain
#print axioms ResponseCover.lower
example : size [(1,2), (1,3)] [2,3,4] [1] = 5 := by decide
example : pair 0 0 [2,3,4] [1] = [(2,1),(3,0),(4,0)] := by decide
#print axioms ResponseCover.permits
example : size [(1,2)] [3] [4] = size [(3,4),(1,2)] [] [] := by decide
example : size [(1,2)] [3] [4] < size [(3,5),(1,2)] [] [4] := by decide
