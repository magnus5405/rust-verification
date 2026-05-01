pub fn access_function<const N: usize>(arr: [u8; N], i: usize) -> u8 {
    arr[i] // can panic if i >= N
}
