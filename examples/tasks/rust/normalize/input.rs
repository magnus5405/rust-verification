pub fn normalize(pair: (i32, i32)) -> (i32, i32) {
    let (a, b) = pair;
    match b {
        v if v < 0 => (-a, -b),
        _ => (a, b),
    }
}
