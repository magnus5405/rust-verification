pub fn average(x: u8, y: u8) -> u8 {
    (x+y)/2 // can panic for overflow when x+y > 255
}