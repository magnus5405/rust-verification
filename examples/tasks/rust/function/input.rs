pub fn fx(x: u8) -> u8 {
    (x * x) - 2 // can panic for overflow when x > 15
}