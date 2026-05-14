pub trait AverageArray {
    fn average(&self) -> u32;
}

pub trait DoubleOrNothingArray {
    fn double_or_nothing(&self) -> Self;
}

pub trait DivideByNumArray {
    fn divide_by_num(&self, num: u32) -> Self;
}

impl<const N: usize> AverageArray for [u32; N] {
    fn average(&self) -> u32 {
        let mut sum = 0;
        let mut index = 0;

        while index < N {
            sum += self[index];
            index += 1;
        }

        sum / N as u32
    }
}

impl<const N: usize> DoubleOrNothingArray for [u32; N] {
    fn double_or_nothing(&self) -> Self {
        let mut result = [0; N];
        let mut index = 0;

        while index < N {
            let value = self[index];
            if value % 2 == 0 {
                result[index] = value * 2;
            } else {
                result[index] = 0;
            }
            index += 1;
        }

        result
    }
}

impl<const N: usize> DivideByNumArray for [u32; N] {
    fn divide_by_num(&self, num: u32) -> Self {
        let mut result = [0; N];
        let mut index = 0;

        while index < N {
            result[index] = self[index] / num;
            index += 1;
        }

        result
    }
}
