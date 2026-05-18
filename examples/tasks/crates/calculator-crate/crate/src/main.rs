mod formula;
mod ops;
use crate::formula::formula as formulas;
use crate::ops::calculator;
fn main() {
    let _sum = calculator::add(1, 2);
    let _difference = calculator::subtract(3, 1);
    let _product = calculator::multiply(2, 3);
    let _quotient = calculator::divide(6, 2);
    let _remainder = calculator::modulo(7, 3);
    let _double = formulas::double(4);
    let _half = formulas::half(8);
    let _average = formulas::average(4, 6);
    let _difference_times_two = formulas::difference_times_two(5, 2);
}
