pub enum Expr {
    Val(i32),
    Add(Box<Expr>, Box<Expr>),
    Sub(Box<Expr>, Box<Expr>),
    Mul(Box<Expr>, Box<Expr>),
    Div(Box<Expr>, Box<Expr>),
    Neg(Box<Expr>),
}

pub fn eval(expression: &Expr) -> i32 {
    match expression {
        Expr::Val(x) => *x,

        Expr::Add(a, b) => eval(a) + eval(b), // overflow
        Expr::Sub(a, b) => eval(a) - eval(b), // overflow
        Expr::Mul(a, b) => eval(a) * eval(b), // overflow

        Expr::Div(a, b) => {
            let denom = eval(b);
            let numer = eval(a);
            numer / denom // panic: denom == 0 OR i32::MIN / -1
        }

        Expr::Neg(a) => -eval(a), // overflow if i32::MIN
    }
}