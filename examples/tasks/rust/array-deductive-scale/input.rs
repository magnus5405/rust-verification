pub fn array_deductive_scale<const N: usize>(mut xs: [u8; N], decution_factor: u8) -> [u8; N] {
    let mut i = 0;
    while i < N {
        xs[i] = xs[i] / decution_factor; // panic: division by zero if decution_factor == 0
        i += 1;
    }
    xs
}
