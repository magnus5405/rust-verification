pub trait Average {
    fn average(&self) -> u32;
}

pub trait DoubleOrNothingArray {
    fn double_or_nothing(&self) -> Vec<u32>;
}

pub trait DivideByNumArray {
    fn divide_by_num(&self, num: u32) -> Vec<u32>;
}

impl Average for Vec<u32> {
    fn average(&self) -> u32 {
        let mut sum = 0;

        for num in self {
            sum += num;
        }

        sum / self.len() as u32
    }
}

impl DoubleOrNothingArray for Vec<u32> {
    fn double_or_nothing(&self) -> Vec<u32> {
        let mut result = Vec::new();

        for num in self {
            if num % 2 == 0 {
                result.push(num * 2);
            } else {
                result.push(0);
            }
        }

        result
    }
}

impl DivideByNumArray for Vec<u32> {
    fn divide_by_num(&self, num: u32) -> Vec<u32> {
        let mut result = Vec::new();

        for value in self {
            result.push(value / num);
        }

        result
    }
}
