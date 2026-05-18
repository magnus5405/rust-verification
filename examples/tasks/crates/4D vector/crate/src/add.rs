use crate::vec4::Vec4;

pub fn add(a: Vec4, b: Vec4) -> Vec4 {
    Vec4 {
        x1: a.x1 + b.x1,
        x2: a.x2 + b.x2,
        x3: a.x3 + b.x3,
        x4: a.x4 + b.x4,
    }
}
