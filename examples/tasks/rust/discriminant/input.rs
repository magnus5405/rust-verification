pub fn discriminant(a: i32, b: i32, c: i32) -> i32 {
    b * b - 4 * a * c
    // panic: overflow in b * b
    // panic: overflow in 4 * a * c
    // panic: overflow in subtraction
}
