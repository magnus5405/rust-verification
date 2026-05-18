use crate::vec4::Vec4;

pub fn dot(a: Vec4, b: Vec4) -> i32 {
    a.x1 * b.x1 + a.x2 * b.x2 + a.x3 * b.x3 + a.x4 * b.x4
}
