pub mod formula {
    use crate::ops::calculator;
    pub fn double(a: i8) -> i8 {
        calculator::multiply(a, 2)
    }

    pub fn half(a: i8) -> i8 {
        calculator::divide(a, 2)
    }

    pub fn average(a: i8, b: i8) -> i8 {
        let sum = calculator::add(a, b);
        calculator::divide(sum, 2)
    }

    pub fn difference_times_two(a: i8, b: i8) -> i8 {
        let difference = calculator::subtract(a, b);
        calculator::multiply(difference, 2)
    }
}
