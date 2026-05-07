#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct VecStack {
    items: Vec<i32>,
}

impl VecStack {
    pub fn new() -> Self {
        Self { items: Vec::new() }
    }

    pub fn with_values(values: &[i32]) -> Self {
        let mut stack = Self::new();
        for value in values {
            stack.push(*value);
        }
        stack
    }

    pub fn push(&mut self, value: i32) {
        self.items.push(value);
    }

    pub fn pop(&mut self) -> Option<i32> {
        self.items.pop()
    }

    pub fn peek(&self) -> Option<i32> {
        self.items.last().copied()
    }

    pub fn len(&self) -> usize {
        self.items.len()
    }

    pub fn is_empty(&self) -> bool {
        self.items.is_empty()
    }

    pub fn clear_negative_values(&mut self) -> usize {
        let before = self.items.len();
        self.items.retain(|value| *value >= 0);
        before - self.items.len()
    }

    pub fn to_vec(&self) -> Vec<i32> {
        self.items.clone()
    }
}
