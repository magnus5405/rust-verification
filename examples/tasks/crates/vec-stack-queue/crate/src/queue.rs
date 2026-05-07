pub struct VecQueue {
    items: Vec<i32>,
}

impl VecQueue {
    pub fn new() -> Self {
        Self {
            items: Vec::new(),
        }
    }

    pub fn enqueue(&mut self, value: i32) {
        self.items.push(value);
    }

    pub fn dequeue(&mut self) -> i32 {
        self.items.remove(0)
    }

    pub fn front(&self) -> i32 {
        self.items[0]
    }

    pub fn len(&self) -> usize {
        self.items.len()
    }

    pub fn is_empty(&self) -> bool {
        self.items.is_empty()
    }
}

