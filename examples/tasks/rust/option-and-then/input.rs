pub fn option_and_then<T, U, F>(opt: Option<T>, f: F) -> Option<U>
where
    F: FnOnce(T) -> Option<U>,
{
    match opt {
        Some(v) => f(v),
        None => None,
    }
}
