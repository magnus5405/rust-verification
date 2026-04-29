pub fn array_for_loop<const N: usize>(xs: [u8; N], k: u8) -> [u8; N] {
    let mut sum: u8 = 0;
    for i in 0..N {
        sum += xs[i]; // panic: overflow
    }
    xs
}
