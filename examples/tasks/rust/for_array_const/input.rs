pub fn array_add_const_for<const N: usize>(mut xs: [u8; N], k: u8) -> [u8; N] {
    let len = xs.len();
    for i in 0..len {
        xs[i] = xs[i] + k;
    }
    xs

}