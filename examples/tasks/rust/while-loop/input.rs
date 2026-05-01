pub fn while_loop(mut a: u8, b: u8) -> u8 {
    while a > b {
        a -= b; // panic if b == 0
    }
    a
}
