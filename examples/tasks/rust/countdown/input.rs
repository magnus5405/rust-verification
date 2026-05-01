pub fn countdown(mut n: u8) -> u8 {
    while n >= 0 {
        n -= 1; // underflow
    }

    n
}