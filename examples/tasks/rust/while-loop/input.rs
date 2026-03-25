pub fn while_loop() -> u8{
    let mut b = 1;
    let mut a = 2;
    while a > b{
        a -= b
    }
    a
}