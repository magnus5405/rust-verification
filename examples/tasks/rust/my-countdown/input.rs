pub fn my_countdown(n: i32) -> i32 {
    if n == 0 {
        0
    } else {
        my_countdown(n - 1)
    }
}
