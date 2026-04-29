pub fn point_add(p1: (i32, i32), p2: (i32, i32)) -> (i32, i32) {
    (
        p1.0 + p2.0, // panic: overflow
        p1.1 + p2.1, // panic: overflow
    )
}
