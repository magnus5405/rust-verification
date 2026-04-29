pub enum Roots {
    Two(i32, i32),
    One(i32),
    None,
}

pub fn discriminant(a: i32, b: i32, c: i32) -> i32 {
    b * b - 4 * a * c
    // panic: overflow in b * b
    // panic: overflow in 4 * a * c
    // panic: overflow in subtraction
}

pub fn classifyroots(a: i32, b: i32, c: i32) -> Roots {
    let d = discriminant(a, b, c);
    match d {
        v if v > 0 => Roots::Two(-b, d),
        0 => Roots::One(-b),
        _ => Roots::None,
    }
}
