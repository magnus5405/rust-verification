#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Vec4 {
    pub x1: i32,
    pub x2: i32,
    pub x3: i32,
    pub x4: i32,
}

impl Vec4 {
    pub fn new(x1: i32, x2: i32, x3: i32, x4: i32) -> Self {
        Self { x1, x2, x3, x4 }
    }
}
