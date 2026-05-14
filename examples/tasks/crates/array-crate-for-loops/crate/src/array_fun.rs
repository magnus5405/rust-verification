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

        for i in 0..N {
            sum += self[i];
        }

        sum / N as u32
    }
}

impl<const N: usize> DoubleOrNothingArray for [u32; N] {
    fn double_or_nothing(&self) -> Self {
        let mut result = [0; N];

        for i in 0..N {
            if self[i] % 2 == 0 {
                result[i] = self[i] * 2;
            } else {
                result[i] = 0;
            }
        }

        result
    }
}

impl<const N: usize> DivideByNumArray for [u32; N] {
    fn divide_by_num(&self, num: u32) -> Self {
        let mut result = [0; N];

        for i in 0..N {
            result[i] = self[i] / num;
        }

        result
    }
}
