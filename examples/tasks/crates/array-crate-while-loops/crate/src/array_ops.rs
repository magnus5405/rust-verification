pub trait MultiplyArrayByConst {
    fn multiply_array_by_const(&self, constant: u32) -> Self;
}


impl<const N: usize> MultiplyArrayByConst for [u32; N] {
    fn multiply_array_by_const(&self, constant: u32) -> Self {
        let mut result = [0; N];
        let mut index = 0;

        while index < N {
            result[index] = self[index] * constant;
            index += 1;
        }

        result
    }
}
