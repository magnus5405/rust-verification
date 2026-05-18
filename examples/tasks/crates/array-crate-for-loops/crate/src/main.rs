use array_crate_for_loops::{array_fun::AverageArray, array_ops::MultiplyArrayByConst};

fn main() {
    let values = [1, 2, 3];
    let _average = values.average();
    let _scaled = values.multiply_array_by_const(2);
}
