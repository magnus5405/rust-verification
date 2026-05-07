#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SlidingWindow {
    values: [i32; 8],
    start: usize,
    len: usize,
}

impl SlidingWindow {
    pub fn new() -> Self {
        Self {
            values: [0; 8],
            start: 0,
            len: 0,
        }
    }

    pub fn capacity(&self) -> usize {
        self.values.len()
    }

    pub fn len(&self) -> usize {
        self.len
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    pub fn push(&mut self, value: i32) -> Option<i32> {
        if self.len < self.capacity() {
            let slot = (self.start + self.len) % self.capacity();
            self.values[slot] = value;
            self.len += 1;
            None
        } else {
            let evicted = self.values[self.start];
            self.values[self.start] = value;
            self.start = (self.start + 1) % self.capacity();
            Some(evicted)
        }
    }

    pub fn get(&self, index: usize) -> Option<i32> {
        if index >= self.len {
            return None;
        }
        let slot = (self.start + index) % self.capacity();
        Some(self.values[slot])
    }

    pub fn sum(&self) -> i32 {
        let mut total = 0;
        let mut index = 0;
        while index < self.len {
            total += self.get(index).unwrap_or(0);
            index += 1;
        }
        total
    }

    pub fn average_floor(&self) -> Option<i32> {
        if self.len == 0 {
            None
        } else {
            Some(self.sum() / self.len as i32)
        }
    }
}

impl Default for SlidingWindow {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::SlidingWindow;

    #[test]
    fn push_tracks_order_after_wraparound() {
        let mut window = SlidingWindow::new();
        for value in 0..10 {
            window.push(value);
        }
        assert_eq!(window.len(), 8);
        assert_eq!(window.get(0), Some(2));
        assert_eq!(window.get(7), Some(9));
        assert_eq!(window.sum(), 44);
    }
}
