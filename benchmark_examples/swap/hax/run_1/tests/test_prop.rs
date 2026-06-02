use run_1::*;
use proptest::prelude::*;

proptest! {
    /// Property: swapping twice with the same indices returns the original array.
    #[test]
    fn prop_swap_twice_returns_original(
        arr in prop::array::uniform32(0u8..=255u8),
        i in 0usize..32,
        j in 0usize..32,
    ) {
        let result = swap(arr, i, j);
        let back = swap(result, i, j);
        prop_assert_eq!(back, arr);
    }

    /// Property: after swap, element at i equals old element at j, and element at j equals old element at i.
    #[test]
    fn prop_swap_correct_indices(
        arr in prop::array::uniform32(0u8..=255u8),
        i in 0usize..32,
        j in 0usize..32,
    ) {
        let result = swap(arr, i, j);
        prop_assert_eq!(result[i], arr[j]);
        prop_assert_eq!(result[j], arr[i]);
    }

    /// Property: all other elements remain unchanged.
    #[test]
    fn prop_swap_other_elements_unchanged(
        arr in prop::array::uniform32(0u8..=255u8),
        i in 0usize..32,
        j in 0usize..32,
        k in 0usize..32,
    ) {
        prop_assume!(k != i && k != j);
        let result = swap(arr, i, j);
        prop_assert_eq!(result[k], arr[k]);
    }

    /// Property: array length is preserved after swap.
    #[test]
    fn prop_swap_length_preserved(
        arr in prop::array::uniform32(0u8..=255u8),
        i in 0usize..32,
        j in 0usize..32,
    ) {
        let result = swap(arr, i, j);
        prop_assert_eq!(result.len(), arr.len());
    }
}
