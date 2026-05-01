pub enum Expr {
    Val(i32),
    Add(Box<Expr>, Box<Expr>),
    Sub(Box<Expr>, Box<Expr>),
    Mul(Box<Expr>, Box<Expr>),
    Div(Box<Expr>, Box<Expr>),
}

pub fn eval(expression: &Expr) -> i32 {
    match expression {
        Expr::Val(x) => *x,

        Expr::Add(a, b) => eval(a) + eval(b),
        Expr::Sub(a, b) => eval(a) - eval(b),
        Expr::Mul(a, b) => eval(a) * eval(b),

        Expr::Div(a, b) => {
            let numer = eval(a);
            let denom = eval(b);
            numer / denom
        }
    }
}