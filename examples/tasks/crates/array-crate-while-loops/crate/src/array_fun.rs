
pub trait DivideByNumArray {
    fn divide_by_num(&self, num: u32) -> Self;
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
