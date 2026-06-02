use run_1::*;

/// Test swapping two distinct elements in a 3-element array.
#[test]
fn test_swap_basic_3() {
    let arr: [u8; 3] = [1, 2, 3];
    let result = swap(arr, 0, 2);
    assert_eq!(result, [3, 2, 1]);
}

/// Test swapping two distinct elements in a 5-element array.
#[test]
fn test_swap_basic_5() {
    let arr: [u8; 5] = [10, 20, 30, 40, 50];
    let result = swap(arr, 1, 3);
    assert_eq!(result, [10, 40, 30, 20, 50]);
}

/// Test swapping when i and j are the same (no-op swap).
#[test]
fn test_swap_same_index() {
    let arr: [u8; 4] = [5, 6, 7, 8];
    let result = swap(arr, 2, 2);
    assert_eq!(result, [5, 6, 7, 8]);
}

/// Test swapping adjacent elements.
#[test]
fn test_swap_adjacent() {
    let arr: [u8; 3] = [100, 200, 255];
    let result = swap(arr, 0, 1);
    assert_eq!(result, [200, 100, 255]);
}

/// Test swapping first and last elements.
#[test]
fn test_swap_first_last() {
    let arr: [u8; 2] = [0, 255];
    let result = swap(arr, 0, 1);
    assert_eq!(result, [255, 0]);
}

/// Test swapping with N=1 (single element array, i == j == 0).
#[test]
fn test_swap_single_element() {
    let arr: [u8; 1] = [42];
    let result = swap(arr, 0, 0);
    assert_eq!(result, [42]);
}

/// Test swapping elements including zero values.
#[test]
fn test_swap_with_zeros() {
    let arr: [u8; 4] = [0, 1, 0, 2];
    let result = swap(arr, 0, 3);
    assert_eq!(result, [2, 1, 0, 0]);
}

/// Test swapping in a larger array.
#[test]
fn test_swap_larger_array() {
    let arr: [u8; 10] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9];
    let result = swap(arr, 4, 7);
    assert_eq!(result, [0, 1, 2, 3, 7, 5, 6, 4, 8, 9]);
}

/// Test swapping with max u8 values.
#[test]
fn test_swap_max_values() {
    let arr: [u8; 3] = [255, 128, 0];
    let result = swap(arr, 0, 2);
    assert_eq!(result, [0, 128, 255]);
}

/// Test that swap panics on out-of-bounds index i.
#[test]
#[should_panic(expected = "index out of bounds")]
fn test_swap_out_of_bounds_i() {
    let arr: [u8; 3] = [1, 2, 3];
    swap(arr, 3, 0);
}

/// Test that swap panics on out-of-bounds index j.
#[test]
#[should_panic(expected = "index out of bounds")]
fn test_swap_out_of_bounds_j() {
    let arr: [u8; 3] = [1, 2, 3];
    swap(arr, 0, 3);
}

/// Test that swap panics when both indices are out of bounds.
#[test]
#[should_panic(expected = "index out of bounds")]
fn test_swap_out_of_bounds_both() {
    let arr: [u8; 2] = [1, 2];
    swap(arr, 5, 6);
}
