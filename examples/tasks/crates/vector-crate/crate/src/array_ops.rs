pub trait add_const_to_array_const {
    fn add_const_to_array(&self, constant: u32) -> Vec<u32>;
}


impl add_const_to_array_const for Vec<u32> {
    fn add_const_to_array(&self, constant: u32) -> Vec<u32> {
        let mut result = Vec::new();

        for num in self {
            result.push(num + constant);
        }

        result
    }
}

