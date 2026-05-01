pub fn while_loop(mut a: u8, b: u8) -> u8 {
    let old_a = a;
    while a > b {
        a -= b; 
    }
    a
}
