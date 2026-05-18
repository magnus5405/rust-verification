"""Parts for the array access example."""

CODE_ARRAY = """\
pub fn access_function<const N: usize>(arr: &[u8; N], i: usize) -> u8 {
    arr[i]
}
"""

HAX_ANNOTATIONS_ARRAY = """\
#[hax_lib::requires(i < N)]
#[hax_lib::lean::proof_method::grind]
#[hax_lib::ensures(|_| true)]
pub fn access_function<const N: usize>(arr: &[u8; N], i: usize) -> u8 {
    arr[i]
}
"""

IDEA_OF_HAX_ANNOTATIONS_ARRAY = """\
Proof idea of access_function:
- The only proof obligation comes from the indexing operation `arr[i]`.
- In Rust, indexing is safe only when the index is within bounds.
- Since `arr` has length `N`, the required fact is exactly `i < N`.
- Therefore, we express `i < N` as a precondition with `#[hax_lib::requires(i < N)]`. This is to prevent index out of bounds and thus, proving if this is helt the function is safe and acheves panic freedom
- No nontrivial postcondition about the returned value is needed here; the goal is just to guarantee absence of panic, so `#[hax_lib::ensures(|_| true)]` is sufficient.
- `#[hax_lib::lean::proof_method::grind]` should work because this is straightforward arithmetic/bounds reasoning with no loop invariant or induction required.
"""

AENEAS_PROOF_ARRAY = """\
@[step]
theorem swap_spec (arr : Array Std.U8 N) (i j : Usize) (h1 : i.val < N ∧ j.val < N) :
 swap arr i j ⦃ c => c[i]!.val = arr[j]!.val
                ∧ c[j]!.val = arr[i]!.val
                ∧ ∀ k, k < N → k ≠ i.val → k ≠ j.val → c[k]!.val = arr[k]!.val ⦄ := by
  unfold swap
  step*
  split_conj
  simp [*]; agrind
  split_conj
  grind
  intros k hk hk1 hk2
  grind
"""

IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY = """\
In general, when proving functions that use arrays in Aeneas:

1. First inspect each array access in the generated Lean code and identify the bounds required for every index operation.

2. A central part of array proofs is showing that the relevant preconditions and postconditions hold for all required indices. Universal quantification is often useful for this:
   - the preconditions should ensure panic freedom byt for example ensuing all index accesses are in bounds
   - the postcondtions should describe functional correctness

3. If the function updates an array, the postcondition should usually describe:
   - the new values at the updated positions, for example the value at index `i` after the update and the value at index `j` after the update;
   - and, when relevant, that all other indices remain unchanged.

4. Array proofs often require:
   - proving bounds for indexing operations;
   - using `step*` to symbolically execute the array operations;
   - splitting conjunctions in the postcondition with `split_conj` so that each part can be proved separately.

5. More generally, when writing Aeneas proofs, first try to use the Aeneas-specific tactics from the tactic reference. It explains which tactics are preferred and which are banned. Prefer the allowed tactics whenever possible, since they are better suited to Aeneas-generated goals and usually make the proof clearer and more robust. Avoid banned tactics unless there is a very strong reason to use them.   
Proof idea of swap_spec:
The function swaps the elements at indices `i` and `j` in the array.
The hypothesis ``h1 : i.val < N ∧ j.val < N`` guarantees that both accessed positions are in bounds.
- The proof goal has three parts:
  1. after the swap, position `i` contains the old value from position `j`,
  2. after the swap, position `j` contains the old value from position `i`,
  3. every other index `k` is unchanged.
- Proof strategy:
  - `unfold swap` expands the definition of the function.
  - `step*` symbolically executes the array updates and simplifies the program state.
  - The postcondition is a conjunction, so `split_conj` is used to prove each part separately.
- First two conjuncts
    - the updated values at positions `i` and `j` follow directly from the semantics of the swap
    - simp [*]; agrind can prove the goals.
- final conjunct
   - introduce an arbitrary index `k` together with the assumptions that `k < N`, `k ≠ i.val`, and `k ≠ j.val`
   - show that the updates at `i` and `j` do not affect position `k`,
   - this is again solved by `grind`, as Agrind is less powerful and cannot prove the goal, so grind is used to guide the proof search.
- Therefore, the proof establishes that the swap exchanges exactly the two selected entries and leaves all others unchanged.
"""

UNIT_TESTS_ARRAY = """\
use array_access_5::*;

#[test]
fn test_single_element_array() {
    let arr: [u8; 1] = [42];
    assert_eq!(my_array_access_function(&arr, 0), 42);
}

#[test]
fn test_access_first_element() {
    let arr: [u8; 5] = [10, 20, 30, 40, 50];
    assert_eq!(my_array_access_function(&arr, 0), 10);
}

#[test]
fn test_access_middle_element() {
    let arr: [u8; 5] = [10, 20, 30, 40, 50];
    assert_eq!(my_array_access_function(&arr, 2), 30);
}

#[test]
fn test_access_last_element() {
    let arr: [u8; 5] = [10, 20, 30, 40, 50];
    assert_eq!(my_array_access_function(&arr, 4), 50);
}

#[test]
fn test_large_array() {
    let arr: [u8; 256] = [u8::MAX; 256];
    assert_eq!(my_array_access_function(&arr, 0), u8::MAX);
    assert_eq!(my_array_access_function(&arr, 128), u8::MAX);
    assert_eq!(my_array_access_function(&arr, 255), u8::MAX);
}

#[test]
fn test_zero_values() {
    let arr: [u8; 3] = [0, 0, 0];
    assert_eq!(my_array_access_function(&arr, 0), 0);
    assert_eq!(my_array_access_function(&arr, 1), 0);
    assert_eq!(my_array_access_function(&arr, 2), 0);
}

#[test]
fn test_boundary_condition_near_end() {
    let arr: [u8; 10] = [1, 2, 3, 4, 5, 6, 7, 8, 9, 255];
    assert_eq!(my_array_access_function(&arr, 9), 255);
}
"""

PROPERTY_TESTS_ARRAY = """\
mod tests {
    use proptest::prelude::*;
    use crate::access_function;

    proptest! {
        // Core specification: result is exactly the element stored at index i.
        #[test]
        fn result_equals_element_at_index(
            arr in prop::array::uniform16(any::<u8>()),
            i in 0usize..16,
        ) {
            prop_assert_eq!(access_function(&arr, i), arr[i]);
        }

        // Determinism: same array and same index always produce the same value.
        #[test]
        fn access_is_deterministic(
            arr in prop::array::uniform16(any::<u8>()),
            i in 0usize..16,
        ) {
            prop_assert_eq!(access_function(&arr, i), access_function(&arr, i));
        }

        // Element independence: result depends only on arr[i], not on other positions.
        // Two arrays that agree at position i must return the same value.
        #[test]
        fn result_depends_only_on_accessed_element(
            arr1 in prop::array::uniform16(any::<u8>()),
            arr2 in prop::array::uniform16(any::<u8>()),
            i in 0usize..16,
        ) {
            prop_assume!(arr1[i] == arr2[i]);
            prop_assert_eq!(access_function(&arr1, i), access_function(&arr2, i));
        }

        // Write-then-read: writing a value at i and then reading returns that value.
        #[test]
        fn write_then_read_returns_written_value(
            mut arr in prop::array::uniform16(any::<u8>()),
            i in 0usize..16,
            val in any::<u8>(),
        ) {
            arr[i] = val;
            prop_assert_eq!(access_function(&arr, i), val);
        }

        // Uniform array: if every element equals fill, result is always fill.
        #[test]
        fn uniform_array_always_returns_fill_value(
            fill in any::<u8>(),
            i in 0usize..16,
        ) {
            let arr = [fill; 16];
            prop_assert_eq!(access_function(&arr, i), fill);
        }

        // Boundary — first element: index 0 always returns the first element.
        #[test]
        fn access_index_zero_returns_first_element(
            arr in prop::array::uniform16(any::<u8>()),
        ) {
            prop_assert_eq!(access_function(&arr, 0), arr[0]);
        }

        // Boundary — last element: index N-1 always returns the last element.
        #[test]
        fn access_last_index_returns_last_element(
            arr in prop::array::uniform16(any::<u8>()),
        ) {
            prop_assert_eq!(access_function(&arr, 15), arr[15]);
        }

        // Non-interference: modifying a different index j does not change the value at i.
        #[test]
        fn modifying_other_index_does_not_affect_result(
            mut arr in prop::array::uniform16(any::<u8>()),
            i in 0usize..16,
            j in 0usize..16,
            new_val in any::<u8>(),
        ) {
            prop_assume!(i != j);
            let before = access_function(&arr, i);
            arr[j] = new_val;
            prop_assert_eq!(access_function(&arr, i), before);
        }
    }
}
"""

__all__ = [
    "CODE_ARRAY",
    "HAX_ANNOTATIONS_ARRAY",
    "IDEA_OF_HAX_ANNOTATIONS_ARRAY",
    "AENEAS_PROOF_ARRAY",
    "IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY",
    "UNIT_TESTS_ARRAY",
    "PROPERTY_TESTS_ARRAY",
]
