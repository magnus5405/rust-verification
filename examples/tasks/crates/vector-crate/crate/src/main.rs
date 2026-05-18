use vector_crate::{array_fun::DoubleOrNothingArray, array_ops::AddConstToArray};

fn main() {
    let values = vec![1, 2, 3];
    let _adjusted = values.add_const_to_array(1);
    let _doubled = values.double_or_nothing();
}
