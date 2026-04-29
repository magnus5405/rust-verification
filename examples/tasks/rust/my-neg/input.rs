pub fn my_neg(x: i8) -> i8 {
    -x // panic: overflow if x == i8::MIN
}
