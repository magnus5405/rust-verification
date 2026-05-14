pub trait add_const_to_array_const {
    fn add_const_to_array(&self, constant: u32) -> Vec<u32>;
}

pub trait multiply_array_by_const_const {
    fn multiply_array_by_const(&self, constant: u32) -> Vec<u32>;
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

impl multiply_array_by_const_const for Vec<u32> {
    fn multiply_array_by_const(&self, constant: u32) -> Vec<u32> {
        let mut result = Vec::new();

        for num in self {
            result.push(num * constant);
        }

        result
    }
}
