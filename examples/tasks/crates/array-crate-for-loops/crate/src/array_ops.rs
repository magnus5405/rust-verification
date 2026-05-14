pub trait AddConstToArray {
    fn add_const_to_array(&self, constant: u32) -> Self;
}

pub trait MultiplyArrayByConst {
    fn multiply_array_by_const(&self, constant: u32) -> Self;
}

impl<const N: usize> AddConstToArray for [u32; N] {
    fn add_const_to_array(&self, constant: u32) -> Self {
        let mut result = [0; N];

        for i in 0..N {
            result[i] = self[i] + constant;
        }

        result
    }
}

impl<const N: usize> MultiplyArrayByConst for [u32; N] {
    fn multiply_array_by_const(&self, constant: u32) -> Self {
        let mut result = [0; N];

        for i in 0..N {
            result[i] = self[i] * constant;
        }

        result
    }
}
