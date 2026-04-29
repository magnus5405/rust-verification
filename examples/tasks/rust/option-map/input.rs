pub fn option_map<T, U, F>(opt: Option<T>, f: F) -> Option<U>
where
    F: FnOnce(T) -> U,
{
    match opt {
        Some(v) => Some(f(v)),
        None => None,
    }
}
