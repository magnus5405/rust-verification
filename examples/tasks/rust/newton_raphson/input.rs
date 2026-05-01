// assumes polynomial is f(x)=x^2-2 with derrivitive f'(x) = 2 * x
pub fn newton_raphson_method(mut x_n: u8, number_of_iterations: u8) -> u8 {
    for i in 0..number_of_iterations {
        let derivative = 2 * x_n; 
        let poly_val = (x_n*x_n)-2; 
        let fraction = poly_val / derivative; 
        let x_n_next = x_n - fraction;
        x_n = x_n_next;
    }
    x_n
}