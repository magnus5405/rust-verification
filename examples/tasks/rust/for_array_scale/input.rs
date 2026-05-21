pub fn array_scale_for<const N: usize>(mut xs: [u8; N], k: u8) -> [u8; N] {
    let mut i = 0;
    let len = xs.len();
    for i in 0..len {
        xs[i] = xs[i] * k;
    }
    xs
}