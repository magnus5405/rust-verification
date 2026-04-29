pub fn my_array_scale<const N: usize>(mut xs: [u8; N]) -> [u8; N] {
    for i in 0..xs.len() {
        xs[i] = xs[i] * xs[i]; // panic: overflow
    }
    xs
}
