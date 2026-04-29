pub fn my_abs(x: i8) -> i8 {
    if x < 0 {
        -x // panic: overflow if x == i8::MIN
    } else {
        x
    }
}
