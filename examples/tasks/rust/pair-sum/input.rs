pub fn pair_sum(arr1: &[u8], arr2: &[u8], i: usize, j: usize) -> u8 {
    arr1[i] + arr2[j] // overflow or panic: index out of bounds
}
