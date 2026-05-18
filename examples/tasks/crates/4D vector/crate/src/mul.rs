use crate::vec4::Vec4;

pub fn mul_scalar(v: Vec4, k: i32) -> Vec4 {
    Vec4 {
        x1: v.x1 * k,
        x2: v.x2 * k,
        x3: v.x3 * k,
        x4: v.x4 * k,
    }
}

pub fn mul_components(a: Vec4, b: Vec4) -> Vec4 {
    Vec4 {
        x1: a.x1 * b.x1,
        x2: a.x2 * b.x2,
        x3: a.x3 * b.x3,
        x4: a.x4 * b.x4,
    }
}
