pub fn divisor_while_loop(x: u64, y: u64) -> u64 {
    let mut x1 = x;
    while x1 >= y {
        x1 = x1 / y; // panic: division by zero if y == 0
    }
    x1
}
