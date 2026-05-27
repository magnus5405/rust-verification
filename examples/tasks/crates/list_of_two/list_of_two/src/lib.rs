pub trait ListOfTwo {
    fn get_first(&self) -> u32;
    fn get_second(&self) -> u32;
    fn add_to_first(&mut self, value: u32);
}

pub struct TwoNumbers {
    pub first: u32,
    pub second: u32,
}

impl ListOfTwo for TwoNumbers {
    fn get_first(&self) -> u32 {
        self.first
    }

    fn get_second(&self) -> u32 {
        self.second
    }

    fn add_to_first(&mut self, value: u32) {
        self.first += value;
    }
}