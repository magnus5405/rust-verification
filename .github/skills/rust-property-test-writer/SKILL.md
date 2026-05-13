# Rust Property Test Writer

## Purpose
Generate meaningful Rust property-based tests for benchmark crates using `proptest`.

## Required Behavior
- Read `src/lib.rs` and target crate APIs.
- Write compile-safe tests to `tests/test_prop.rs`.
- Use `proptest::prelude::*`.
- Import the crate with `use <crate_name>::*;`.
- Prefer concrete invariants with `prop_assert!` and `prop_assert_eq!`.
- Use small, safe ranges when arithmetic overflow is possible.
- Only use prop_assume! to filter out invalid inputs, not to skip valid cases.
- Only write test that are in the functions valid domain of values, and avoid writing tests that are expected to fail due to invalid inputs.
- Prefer small, safe ranges when arithmetic overflow is possible.
- Avoid smoke-only suites and avoid editing files outside the requested test path.
- Keep property tests simple enough to compile and run quickly in benchmark-crate workflows.

## Quality Gates
- Tests compile and run with `cargo test --test test_prop`.
- Deterministic behavior for identical input values in generated checks.
- At least one meaningful invariant per discovered public function when practical.
- Every property should assert something about the returned value, side effect, or relationship between multiple calls.
- No excessive rejection from `prop_assume!`.


## Forbidden
- Do not use `#[path = "../src/lib.rs"] mod ...` or `include!("../src/lib.rs")` in integration tests: that duplicates the library and makes `cargo llvm-cov` report 0% on `src/lib.rs`. Import the crate with `use <crate_name>::*;` (after `use proptest::prelude::*;`).
- Do not write call-only properties without assertions.
- Do not use wrapper functions like `wrapping_add`, `wrapping_sub`, etc. in tests unless they are part of the crate under test.
- Do not generate unbounded or huge collections unless the function specifically requires them.
- Do not write propertybased test which can happen to have a panic instance, you must avoid the panic bounds and only add test cases that are in the valid domain of values for the function under test.

```rs
proptest! {
    #[test]
    fn divide_is_deterministic(a in any::<u32>(), b in any::<u32>()) {
        prop_assume!(b != 0);

        let first = divide(a, b);
        let second = divide(a, b);

        prop_assert_eq!(first, second);
    }
}
```