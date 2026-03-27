pub fn array_access<const N: usize>(arr: &[u8; N], i: usize) -> u8 {
    arr[i]
}