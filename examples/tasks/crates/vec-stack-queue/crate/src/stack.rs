pub struct VecStack {
    items: Vec<i32>,
}

impl VecStack {
    pub fn new() -> Self {
        Self { items: Vec::new() }
    }

    pub fn push(&mut self, value: i32) {
        self.items.push(value);
    }

    pub fn pop(&mut self) -> i32 {
        let last_index = self.items.len() - 1;
        self.items.remove(last_index)
    }

    pub fn peek(&self) -> i32 {
        let last_index = self.items.len() - 1;
        self.items[last_index]
    }

    pub fn len(&self) -> usize {
        self.items.len()
    }

    pub fn is_empty(&self) -> bool {
        self.items.is_empty()
    }
}
