pub fn square(x: u8) -> u8 {
    x * x // can panic for overflow when x > 15
}