pub fn dot(p1: (i32, i32), p2: (i32, i32)) -> i32 {
    let (a1, b1) = p1;
    let (a2, b2) = p2;
    a1 * a2 + b1 * b2
    // panic: overflow in a1 * a2
    // panic: overflow in b1 * b2
    // panic: overflow in addition
}
