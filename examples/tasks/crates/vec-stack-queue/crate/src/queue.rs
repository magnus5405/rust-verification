#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct VecQueue {
    items: Vec<i32>,
}

impl VecQueue {
    pub fn new() -> Self {
        Self { items: Vec::new() }
    }

    pub fn with_values(values: &[i32]) -> Self {
        let mut queue = Self::new();
        for value in values {
            queue.enqueue(*value);
        }
        queue
    }

    pub fn enqueue(&mut self, value: i32) {
        self.items.push(value);
    }

    pub fn dequeue(&mut self) -> Option<i32> {
        if self.items.is_empty() {
            None
        } else {
            Some(self.items.remove(0))
        }
    }

    pub fn front(&self) -> Option<i32> {
        self.items.first().copied()
    }

    pub fn len(&self) -> usize {
        self.items.len()
    }

    pub fn is_empty(&self) -> bool {
        self.items.is_empty()
    }

    pub fn retain_even_values(&mut self) -> usize {
        let before = self.items.len();
        self.items.retain(|value| value % 2 == 0);
        before - self.items.len()
    }

    pub fn append_many(&mut self, values: &[i32]) {
        for value in values {
            self.enqueue(*value);
        }
    }

    pub fn to_vec(&self) -> Vec<i32> {
        self.items.clone()
    }
}

