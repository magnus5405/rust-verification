pub fn option_unwrap<T>(opt: Option<T>) -> T {
    match opt {
        Some(v) => v,
        None => {
            // panic: value is None
            unreachable!()
        }
    }
}
