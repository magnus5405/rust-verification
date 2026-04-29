pub fn option_expect<T>(opt: Option<T>, _msg: &str) -> T {
    match opt {
        Some(v) => v,
        None => {
            // panic: value is None
            unreachable!()
        }
    }
}
