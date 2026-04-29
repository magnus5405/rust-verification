pub fn countdown(n: i32) -> i32 {
    if n == 0 {
        0
    } else {
        countdown(n - 1)
    }
}
