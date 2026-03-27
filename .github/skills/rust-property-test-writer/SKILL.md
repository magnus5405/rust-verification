# Rust Property Test Writer

## Purpose
Generate meaningful Rust property-based tests for benchmark crates using `proptest`.

## Required Behavior
- Read `src/lib.rs` and target crate APIs.
- Write compile-safe tests to `tests/test_prop.rs`.
- Prefer concrete invariants with `prop_assert!` and `prop_assert_eq!`.
- Avoid smoke-only suites and avoid editing files outside the requested test path.

## Quality Gates
- Tests compile and run with `cargo test --test test_prop`.
- Deterministic behavior for identical input values in generated checks.
- At least one meaningful invariant per discovered public function when practical.

## Forbidden
- Do not use `#[path = "../src/lib.rs"] mod ...` or `include!("../src/lib.rs")` in integration tests: that duplicates the library and makes `cargo llvm-cov` report 0% on `src/lib.rs`. Import the crate with `use <crate_name>::*;` (after `use proptest::prelude::*;`).
