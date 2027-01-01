/- Each pair specifies the output on false and true. A partial observation
   fixes only one of them. A class chosen by a position is stable over time.
   No finite bound on the number of observations or colors is needed. -/
namespace ResponseCover
variable {α β : Type}

def covers (required : List (α × β)) (left : List α) (right : List β)
    (choices : List (α × β)) : Prop :=
  required ⊆ choices ∧ left ⊆ choices.map Prod.fst ∧ right ⊆ choices.map Prod.snd

def size (required : List (α × β)) (left : List α) (right : List β) : Nat :=
  required.length + max left.length right.length

def pair (x : α) (y : β) : List α → List β → List (α × β)
  | [], rs => rs.map (fun b => (x,b))
  | a :: as, [] => (a,y) :: as.map (fun u => (u,y))
  | a :: as, b :: bs => (a,b) :: pair x y as bs

theorem pair_length (x : α) (y : β) (l : List α) (r : List β) :
    (pair x y l r).length = max l.length r.length := by
  induction l generalizing r with
  | nil => simp [pair]
  | cons a l ih =>
    cases r with
    | nil => simp [pair]
    | cons b r =>
      simp only [pair, List.length_cons, ih]
      omega

theorem pair_covers (x : α) (y : β) (l : List α) (r : List β) :
    l ⊆ (pair x y l r).map Prod.fst ∧ r ⊆ (pair x y l r).map Prod.snd := by
  induction l generalizing r with
  | nil => simp [pair, Function.comp_def]
  | cons a l ih =>
    cases r with
    | nil => simp [pair, Function.comp_def]
    | cons b r =>
      simp only [pair, List.map_cons]
      exact ⟨List.cons_subset_cons a (ih r).1, List.cons_subset_cons b (ih r).2⟩

theorem attain (x : α) (y : β) (e : List (α × β)) (l : List α) (r : List β) :
    covers e l r (e ++ pair x y l r) ∧
    (e ++ pair x y l r).length = size e l r := by
  have h := pair_covers x y l r
  refine ⟨⟨?_, ?_, ?_⟩, by simp [size, pair_length]⟩
  · intro a ha
    exact List.mem_append_left _ ha
  · intro a ha
    rw [List.map_append]
    exact List.mem_append_right _ (h.1 ha)
  · intro b hb
    rw [List.map_append]
    exact List.mem_append_right _ (h.2 hb)

variable [DecidableEq α] [DecidableEq β]

theorem shorter {l r : List α} (nd : l.Nodup) (sub : l ⊆ r) : l.length ≤ r.length := by
  induction l generalizing r with
  | nil => simp
  | cons a l ih =>
    obtain ⟨h, nl⟩ := List.nodup_cons.mp nd
    have m : a ∈ r := sub (by simp)
    have le := ih (r := r.erase a) nl (by
      intro b hb
      have ne : b ≠ a := by rintro rfl; exact h hb
      exact (List.mem_erase_of_ne ne).mpr (sub (by simp [hb])))
    rw [List.length_erase_of_mem m] at le
    have pos := List.length_pos_of_mem m
    simp only [List.length_cons]
    omega

theorem lower {e : List (α × β)} {l : List α} {r : List β} {q : List (α × β)}
    (ne : e.Nodup) (nl : l.Nodup) (nr : r.Nodup)
    (dl : ∀ p ∈ e, p.1 ∉ l) (dr : ∀ p ∈ e, p.2 ∉ r) (h : covers e l r q) :
    size e l r ≤ q.length := by
  induction e generalizing q with
  | nil =>
    have hy := shorter nl h.2.1
    have hz := shorter nr h.2.2
    simp only [size, List.length_nil, List.length_map] at *
    omega
  | cons p e ih =>
    have m : p ∈ q := h.1 (by simp)
    have g : covers e l r (q.erase p) := by
      refine ⟨?_, ?_, ?_⟩
      · intro z hz
        have neq : z ≠ p := by rintro rfl; exact (List.nodup_cons.mp ne).1 hz
        exact (List.mem_erase_of_ne neq).mpr (h.1 (by simp [hz]))
      · intro t ht
        obtain ⟨z,hz,rfl⟩ := List.mem_map.mp (h.2.1 ht)
        have neq : z ≠ p := by rintro rfl; exact dl z (by simp) ht
        exact List.mem_map.mpr ⟨z,(List.mem_erase_of_ne neq).mpr hz,rfl⟩
      · intro t ht
        obtain ⟨z,hz,rfl⟩ := List.mem_map.mp (h.2.2 ht)
        have neq : z ≠ p := by rintro rfl; exact dr z (by simp) ht
        exact List.mem_map.mpr ⟨z,(List.mem_erase_of_ne neq).mpr hz,rfl⟩
    have le := ih (List.nodup_cons.mp ne).2 (fun z hz => dl z (by simp [hz]))
      (fun z hz => dr z (by simp [hz])) g
    rw [List.length_erase_of_mem m] at le
    have pos := List.length_pos_of_mem m
    simp only [size, List.length_cons] at *
    omega

theorem force {e : List (α × β)} {l : List α} {r : List β}
    {q : List (α × β)} {p : α × β} :
    covers e l r q ∧ p ∈ q ↔ covers (p::e) (l.erase p.1) (r.erase p.2) q := by
  constructor
  · rintro ⟨⟨he,hl,hr⟩,hp⟩
    exact ⟨List.cons_subset.mpr ⟨hp,he⟩, fun _ h => hl (List.mem_of_mem_erase h),
      fun _ h => hr (List.mem_of_mem_erase h)⟩
  · rintro ⟨he,hl,hr⟩
    obtain ⟨hp,sub⟩ := List.cons_subset.mp he
    refine ⟨⟨sub,?_,?_⟩,hp⟩
    · intro a ha
      by_cases h : a = p.1
      · exact List.mem_map.mpr ⟨p,hp,h.symm⟩
      · exact hl ((List.mem_erase_of_ne h).mpr ha)
    · intro b hb
      by_cases h : b = p.2
      · exact List.mem_map.mpr ⟨p,hp,h.symm⟩
      · exact hr ((List.mem_erase_of_ne h).mpr hb)

/-- Adding one proposed pair is an exact test of membership in some optimal
    completion. A tie with another endpoint is evidence against uniqueness. -/
theorem permits {e : List (α × β)} {l : List α} {r : List β}
    (ne : e.Nodup) (nl : l.Nodup) (nr : r.Nodup)
    (dl : ∀ z ∈ e, z.1 ∉ l) (dr : ∀ z ∈ e, z.2 ∉ r) (p : α × β) :
    (∃ q, covers e l r q ∧ p ∈ q ∧ q.length = size e l r) ↔
    p ∈ e ∨ size (p::e) (l.erase p.1) (r.erase p.2) = size e l r := by
  have complete := attain p.1 p.2 (p::e) (l.erase p.1) (r.erase p.2)
  constructor
  · rintro ⟨q,cv,hp,hq⟩
    by_cases he : p ∈ e
    · exact Or.inl he
    right
    have left : ∀ z ∈ p::e, z.1 ∉ l.erase p.1 := by
      intro z hz
      rcases List.mem_cons.mp hz with rfl|hz
      · exact nl.not_mem_erase
      · exact fun h => dl z hz (List.mem_of_mem_erase h)
    have right : ∀ z ∈ p::e, z.2 ∉ r.erase p.2 := by
      intro z hz
      rcases List.mem_cons.mp hz with rfl|hz
      · exact nr.not_mem_erase
      · exact fun h => dr z hz (List.mem_of_mem_erase h)
    have up := lower (List.nodup_cons.mpr ⟨he,ne⟩) (nl.erase _) (nr.erase _) left right
      (force.mp ⟨cv,hp⟩)
    have down := lower ne nl nr dl dr (force.mpr complete.1).1
    rw [hq] at up
    rw [complete.2] at down
    exact Nat.le_antisymm up down
  · rintro (he|hs)
    · have base := attain p.1 p.2 e l r
      exact ⟨_,base.1,base.1.1 he,base.2⟩
    · obtain ⟨cv,hp⟩ := force.mpr complete.1
      exact ⟨_,cv,hp,complete.2.trans hs⟩

end ResponseCover
