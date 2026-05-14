pub trait AddConstToArray {
    fn add_const_to_array(&self, constant: u32) -> Vec<u32>;
}

impl AddConstToArray for Vec<u32> {
    fn add_const_to_array(&self, constant: u32) -> Vec<u32> {
        let mut result = Vec::new();

        for num in self {
            result.push(num + constant);
        }

        result
    }
}
