pub fn pow(x: i8, n: u8) -> i8 {
    if n == 0 {
        1
    } else {
        x * pow(x, n - 1) // panic: overflow
    }
}
