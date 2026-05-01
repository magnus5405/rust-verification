pub fn array_scale_mul<const N: usize>(mut xs: [u8; N], k: u8) -> [u8; N] {
    let mut i = 0;
    while i < N {
        xs[i] = xs[i] * k; // panic: overflow
        i += 1;
    }
    xs
}
