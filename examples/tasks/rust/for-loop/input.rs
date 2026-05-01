pub fn division_for_loop(x: u64, y: u64) -> u64 {
    let x0 = x;
    let mut x = x;
    for i in 0usize..5usize {
        x = x / y; // panic if division by zero
    }
    x
}