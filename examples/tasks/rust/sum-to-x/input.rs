pub fn sum_to_x(x: i8) -> i8 {
    let mut i = 0;
    let mut sum = 0;
    while i <= x {
        sum += i; 
        i += 1;
    }
    sum
}
