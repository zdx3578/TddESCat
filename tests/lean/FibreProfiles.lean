import FibreProfiles
open FibreProfiles

#print axioms FibreProfiles.restore
#print axioms FibreProfiles.sameKey
#print axioms FibreProfiles.membership
#print axioms FibreProfiles.exactSupport

example : key (1, 2, 1) = key (false, true, false) := by decide
example : key (1, 2, 1) ≠ key (1, 2, 2) := by decide
example : scan 0 [2,2,1] = 6 := by decide
example : scan 0 [4,1,0,3,2,2,2,1] = 31 := by decide
example : scan 0 [] = 0 := by decide
