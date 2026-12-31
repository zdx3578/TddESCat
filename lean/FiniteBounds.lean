import Std
/- The program generator is allowed to contract bounded parameter cubes
only after deriving necessary inequalities. These lemmas establish the
individual rewrites and the validity of projecting a bound on one slot. -/
namespace FiniteBounds

theorem preimage (x y d : Nat) (positive : 0 < d) :
    x / d = y ↔ y * d ≤ x ∧ x < (y+1)*d := by
  rw [← Nat.le_div_iff_mul_le positive, ← Nat.div_lt_iff_lt_mul positive]
  omega

theorem plus (x a l u : Int) :
    l ≤ x+a ∧ x+a ≤ u ↔ l-a ≤ x ∧ x ≤ u-a := by omega

theorem increase (a x cap rest : Int)
    (pos : 0 < a) (fits : 0 ≤ a*x+rest) :
    cap-(a*cap+rest)/a ≤ x := by
  have h : (cap-x)*a ≤ a*cap+rest := by
    rw [Int.mul_comm (cap-x),Int.mul_sub]
    omega
  have enough := (Int.le_ediv_iff_mul_le pos).mpr h
  omega

theorem decrease (a x base rest : Int)
    (neg : a < 0) (fits : 0 ≤ a*x+rest) :
    x ≤ base+(a*base+rest)/(-a) := by
  have h : (x-base)*(-a) ≤ a*base+rest := by
    rw [Int.mul_comm (x-base), Int.neg_mul, Int.mul_sub]
    omega
  have pos : 0 < -a := by omega
  have enough := (Int.le_ediv_iff_mul_le pos).mpr h
  omega

theorem maximum_contribution (a x lo hi : Int) (lower : lo ≤ x) (upper : x ≤ hi) :
    a*x ≤ a*(if a ≥ 0 then hi else lo) := by
  split
  · exact Int.mul_le_mul_of_nonneg_left upper (by omega)
  · exact Int.mul_le_mul_of_nonpos_left (by omega) lower

theorem contract (a x lo hi value bound : Int) (lower : lo ≤ x) (upper : x ≤ hi)
    (rest : value ≤ bound) (fits : 0 ≤ a*x+value) :
    0 ≤ a*(if a ≥ 0 then hi else lo)+bound ∧
    (0 < a → hi-(a*hi+bound)/a ≤ x) ∧
    (a < 0 → x ≤ lo+(a*lo+bound)/(-a)) := by
  have limit := maximum_contribution a x lo hi lower upper
  refine ⟨?_,?_,?_⟩
  · omega
  · intro h
    exact increase a x hi bound h (by omega)
  · intro h
    exact decrease a x lo bound h (by omega)


theorem cancel (a b c d x r s : Int) (pos : 0 ≤ a) (other : 0 ≤ b)
    (opposite : a*c+b*d=0) (left : 0 ≤ c*x+r) (right : 0 ≤ d*x+s) :
    0 ≤ a*r+b*s := by
  have nonneg := Int.add_nonneg (Int.mul_nonneg pos left) (Int.mul_nonneg other right)
  have eq : a*(c*x+r) + b*(d*x+s) = (a*c+b*d)*x + (a*r+b*s) := by
    rw [Int.mul_add,Int.mul_add,Int.add_mul,Int.mul_assoc,Int.mul_assoc]
    omega
  rw [eq,opposite,Int.zero_mul,Int.zero_add] at nonneg
  exact nonneg

theorem radius (slope intercept r : Int) (h : 0 < slope)
    (large : 0 ≤ intercept + slope*r) : -(intercept / slope) ≤ r := by
  have needed : (-r)*slope ≤ intercept := by
    rw [Int.neg_mul,Int.mul_comm r slope]
    omega
  have enough := (Int.le_ediv_iff_mul_le h).mpr needed
  omega

theorem maximal (c x lo r a b s : Int) (lower : lo ≤ x) (upper : x ≤ r)
    (rest : s ≤ a+b*r) :
    s+c*x ≤ (a + if c < 0 then c*lo else 0) + (b + if c < 0 then 0 else c)*r := by
  split
  · have h := Int.mul_le_mul_of_nonpos_left (by omega : c ≤ 0) lower
    simp only [Int.add_zero]
    omega
  · have h := Int.mul_le_mul_of_nonneg_left upper (by omega : 0 ≤ c)
    rw [Int.add_mul]
    omega
theorem no_radius (intercept r : Int) (h : intercept < 0) :
    ¬ (0 ≤ intercept + 0*r) := by
  rw [Int.zero_mul]
  omega

end FiniteBounds
