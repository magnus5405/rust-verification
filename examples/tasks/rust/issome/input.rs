pub fn issome<T>(opt: &Option<T>) -> bool {
    match opt {
        Some(_) => true,
        None => false,
    }
}
