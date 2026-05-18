use crate::vec4::Vec4;

pub fn div_scalar(v: Vec4, k: i32) -> Vec4 {
    Vec4 {
        x1: v.x1 / k,
        x2: v.x2 / k,
        x3: v.x3 / k,
        x4: v.x4 / k,
    }
}
