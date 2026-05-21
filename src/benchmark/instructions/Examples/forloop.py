"""Parts for an Aeneas for-loop proof template example."""

CODE_FOR_LOOP = """\
pub fn array_add_const_for<const N: usize>(mut xs: [u8; N], k: u8) -> [u8; N] {
    let len = xs.len();
    for i in 0..len {
        xs[i] = xs[i] + k;
    }
    xs
}
"""

AENEAS_PROOF_FOR_LOOP_TEMPLATE = """\
@[step]
theorem arrays.array_operations.array_add_const_for_loop.spec
  {N : Std.Usize}
  (iter : core.ops.range.Range Std.Usize)
  (xs : Array Std.U8 N)
  (k : Std.U8)
  (hstart : iter.start.val ≤ iter.end.val)
  (hend : iter.end.val ≤ N.val)
  (hadd :
    ∀ i, iter.start.val ≤ i → i < iter.end.val →
      i < N.val ∧ xs[i]!.val + k.val ≤ U8.max) :
  arrays.array_operations.array_add_const_for_loop iter xs k
    ⦃ xs' =>
      ∀ i,
        iter.start.val ≤ i →
        i < iter.end.val →
        xs'[i]!.val = xs[i]!.val + k.val
    ⦄ := by
  unfold arrays.array_operations.array_add_const_for_loop
  apply loop.spec_decr_nat
    (measure := fun s : core.ops.range.Range Std.Usize × Array Std.U8 N =>
      s.1.end.val - s.1.start.val)
    (inv := fun s =>
      iter.start.val ≤ s.1.start.val ∧
      s.1.start.val ≤ s.1.end.val ∧
      s.1.end = iter.end ∧
      s.1.end.val ≤ N.val ∧
      (∀ i, iter.start.val ≤ i → i < s.1.start.val →
        s.2[i]!.val = xs[i]!.val + k.val) ∧
      (∀ i, s.1.start.val ≤ i → i < iter.end.val →
        s.2[i]! = xs[i]!))
  intro hstate
  unfold arrays.array_operations.array_add_const_for_loop.body
  simp [*] at *
  rcases hstate with ⟨s, hs⟩
  intro h1 h2 h3 h4 h5 h6
  simp [core.iter.range.IteratorRange.next,
        core.iter.range.StepUsize.forward_checked] at *
  split
  split
  simp [*] at *
  have hchecked := Usize.checked_add_bv_spec s.start 1#usize
  rename_i h6' h7 h8
  rw [h7] at hchecked
  simp [*] at *
  have hlt_start_end : s.start.val < iter.end.val := by
    simpa [core.cmp.impls.PartialOrdUsize.lt] using h8
  /-we have that the starst values has overflows, hcecked is soverflows, but then i proved it is leess then end, thus contrationd and it is false-/
  agrind
  step as ⟨ s1, hs1 ⟩
  simp [*] at *
  rename_i h9 h10 h11 h12
  have hlt_start_iter_end : s.start.val < iter.end.val := by
    simpa [core.cmp.impls.PartialOrdUsize.lt] using h12
  have hlt_start_end : s.start.val < s.end.val := by
    simpa [h3] using hlt_start_iter_end
  agrind
  step as ⟨ s2, hs2 ⟩
  rename_i h13 h14 h15 h16
  simp [*] at *
  /-prove the current iterator is inside the original range, then use the invariant to connect the current array hs back to the original array xs-/
  have hlt_start_iter_end : s.start.val < iter.end.val := by
    simpa [core.cmp.impls.PartialOrdUsize.lt] using h13
  have hhs_xs : hs[s.start.val]! = xs[s.start.val]! := by
    grind
  agrind
  step as ⟨ s3, hs3 ⟩
  simp [*] at *
  rename_i h17 h18 h19 h20
  have hlt_start_iter_end : s.start.val < iter.end.val := by
    simpa [core.cmp.impls.PartialOrdUsize.lt] using h20
  have hlt_start_end : s.start.val < s.end.val := by
    simpa [h3] using hlt_start_iter_end
  agrind
  rename_i h21 h22 h23 h24
  split_conjs
  simp [*] at *
  /-prove the new ittaor is inside the original range-/
  have hchecked := Usize.checked_add_bv_spec s.start 1#usize
  agrind
  simp [*] at *
  /-prove tat the new itterator is plus one does not exist the end-/
  have hchecked := Usize.checked_add_bv_spec s.start 1#usize
  rw [h24] at hchecked
  have hval : h23.val = s.start.val + 1 := by
    simpa using hchecked.2.1
  have hlt : s.start.val < iter.end.val := by
    simpa [core.cmp.impls.PartialOrdUsize.lt] using h21
  rw [hval]
  repeat agrind
  intros k hk1 hk2
  rename_i h25
  simp [*] at *
  have hchecked := Usize.checked_add_bv_spec s.start 1#usize
  rw [h24] at hchecked
  have hval : h23.val = s.start.val + 1 := by
    simpa using hchecked.2.1
  have hlt : s.start.val < iter.end.val := by
    simpa [core.cmp.impls.PartialOrdUsize.lt] using h21
  agrind
  intros k hk1 hk2
  simp [*] at *
  have hchecked := Usize.checked_add_bv_spec s.start 1#usize
  rw [h24] at hchecked
  have hval : h23.val = s.start.val + 1 := by
    simpa using hchecked.2.1
  have hlt : s.start.val < iter.end.val := by
    simpa [core.cmp.impls.PartialOrdUsize.lt] using h21
  agrind
  simp [*] at *
  have hchecked := Usize.checked_add_bv_spec s.start 1#usize
  rw [h24] at hchecked
  have hval : h23.val = s.start.val + 1 := by
    simpa using hchecked.2.1
  have hlt : s.start.val < iter.end.val := by
    simpa [core.cmp.impls.PartialOrdUsize.lt] using h21
  agrind
  simp [*] at *
  intros k hk1 hk2
  have hchecked := Usize.checked_add_bv_spec s.start 1#usize
  simp [*] at *
  rename_i h25
  have hnlt : ¬ s.start.val < iter.end.val := by
    simpa [core.cmp.impls.PartialOrdUsize.lt] using h25 -- loop finised
  agrind
  simp [*] at *
  repeat agrind

@[step]
theorem arrays.array_operations.array_add_const_for.spec
  {N : Std.Usize}
  (xs : Array Std.U8 N)
  (k : Std.U8)
  (h : ∀ i : Nat, i < N.val → xs[i]!.val + k.val ≤ U8.max) :
  arrays.array_operations.array_add_const_for xs k
    ⦃ xs' =>
      ∀ i : Nat,
        i < N.val →
        xs'[i]!.val = xs[i]!.val + k.val
    ⦄ := by
  unfold arrays.array_operations.array_add_const_for
  step as ⟨ iter, hit ⟩
  step as ⟨ xs', hxs' ⟩
  agrind
"""

IDEA_OF_AENEAS_PROOF_FOR_LOOP_TEMPLATE = """\
- For loops are harder to reason about than while loops.
- A Rust for loop is desugared into a while loop that repeatedly calls `Iterator::next()`
  on an iterator created by `IntoIterator::into_iter()`.
- Two theorems need to be written for each loop auxiliary.
- Both share one common precondition, which captures that for all elements in the array
  where a constant is added, the operation can never overflow. This is the key to
  proving that the loop is panic-free.
- The postcondition of the theorems ensures functional correctness by capturing the fact
  that after running the function, each element in the array has had the constant added.
- Even though the for loop will terminate, it still requires a measure to reason about it.
- The idea of the invariant is that the current loop state is valid, and the iterator has
  not gone past the array end.
- The array has two parts:
  1. The part which has not been processed and updated, meaning the elements that have
     not yet had the constant added.
  2. The part which has been processed and updated, meaning the elements that have
     had the constant added.
- The proof always starts by unfolding the loop and applying `loop.spec_decr_nat`.
- Often, as the first simplification step for for loops, `step` cannot be applied directly.
- So it is useful to try:

    simp [core.iter.range.IteratorRange.next,
          core.iter.range.StepUsize.forward_checked] at *

- This can expose the needed splits.
- After this has been done, one of the goals is usually to show that an impossible branch
  is false.
- In that branch, incrementing `s.start` overflows. But the loop condition proves
  `s.start < iter.end`, and `iter.end` is within the array bounds, so `s.start + 1`
  cannot overflow. Therefore this branch is impossible.
- Once this contradiction is established, `agrind` can often close the goal.
- It is often useful to establish that the current iterator start is less than the original
  iterator end.
- The invariant says that the current range end is the same as the original range end.
- This proves that the current index is still inside the active range.
- This idea can be applied many times to reduce the goals.
- Finally, all parts of the invariant have to be proven again to show that they still hold.
- Hypotheses of the form
    `core.cmp.impls.PartialOrdUsize.lt a b = true`
  often come from splitting the iterator condition. They can be converted into the
  arithmetic fact
    `a.val < b.val`
  by simplifying with `[core.cmp.impls.PartialOrdUsize.lt]`.
  This fact is often enough to prove that the current iterator is inside the range,
  discharge bounds goals, or derive contradictions in impossible branches.
"""

__all__ = [
    "CODE_FOR_LOOP",
    "AENEAS_PROOF_FOR_LOOP_TEMPLATE",
    "IDEA_OF_AENEAS_PROOF_FOR_LOOP_TEMPLATE",
]