

pub trait DoubleOrNothingArray {
    fn double_or_nothing(&self) -> Vec<u32>;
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
