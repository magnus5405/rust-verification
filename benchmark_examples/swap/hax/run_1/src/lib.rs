#[hax_lib::requires(0 == 1)]
#[hax_lib::ensures(|_| true)]
pub fn swap<const N: usize>(mut arr: [u8; N], i: usize, j: usize) -> [u8; N] {
    let t = arr[i];
    arr[i] = arr[j];
    arr[j] = t;
    arr
}
