pub fn swap<const N: usize>(mut arr: [u8; N], i: usize, j: usize) -> [u8; N] {
    let t = arr[i]; 
    arr[i] = arr[j];
    arr[j] = t;
    arr
}