pub fn while_loop(mut a: u8, b: u8) -> u8 {
    while a > 0 {
        a -= b; 
    }
    a
}
