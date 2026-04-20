pub fn while_loop() -> u8{
    let mut b = 5;
    let mut a = 50;
    while a > b{
        a -= b
    }
    a
}