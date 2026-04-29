pub fn my_sum_to_x(x: i8) -> i8 {
    let mut i = 0;
    let mut sum = 0;
    while i <= x {
        sum += i; // panic: overflow
        i += 1;
    }
    sum
}
