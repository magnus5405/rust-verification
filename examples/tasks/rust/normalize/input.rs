pub fn normalize(pair: (i32, i32)) -> (i32, i32) {
    let (a, b) = pair;
    match b {
        v if v < 0 => (-a, -b),
        // panic: overflow if a == i32::MIN
        // panic: overflow if b == i32::MIN
        _ => (a, b),
    }
}
