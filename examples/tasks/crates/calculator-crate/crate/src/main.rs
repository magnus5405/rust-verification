mod ops;
mod formula;
use crate::ops::calculator;
use crate::formula::formula as formulas;
fn main() {}


pub fn square_of_sum(a: i8, b: i8) -> i8 {
    let a_squared = calculator::multiply(a, a);
    let ab = calculator::multiply(a, b);
    let two_ab = calculator::multiply(2, ab);
    let b_squared = calculator::multiply(b, b);

    calculator::add(calculator::add(a_squared, two_ab), b_squared)
}

pub fn combined_average(a: i8, b: i8) -> i8 {
    let average = formulas::average(a, b);
    let double_average = formulas::double(average);

    double_average
}