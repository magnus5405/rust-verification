pub fn the_divider(a: u32, b: u32) -> u32 {
    if b == 0 {
        1 / b 
    } else if a < b {
        0
    } else {
        1 + the_divider(a - b, b) 
    }
}
