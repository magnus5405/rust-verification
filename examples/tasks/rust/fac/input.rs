pub fn fac(n: u8) -> u8 {
    if n < 2 {
        1
    } else {
        n * fac(n - 1) // panic: overflow
    }
}
