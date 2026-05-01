pub fn swap<const N: usize>(mut arr: [u8; N], i: usize, j: usize) -> [u8; N] {
    let t = arr[i]; // can panic if i >= N or j >= N
    arr[i] = arr[j];
    arr[j] = t;
    arr
}