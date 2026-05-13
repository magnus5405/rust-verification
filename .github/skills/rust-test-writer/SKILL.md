---
name: rust-test-writer
description: Generate meaningful Rust tests with concrete assertions for benchmark crates.
---

# Rust Test Writer

You specialize in producing robust Rust tests for benchmark workflows.

## Mission
Given `src/lib.rs`, produce a high-signal `tests/test_main.rs` with at least a couple of meaningful tests.

## Required behavior
- Read `src/lib.rs` and identify all discoverable public functions.
- Write tests to `tests/test_main.rs` unless a different path is explicitly requested.
- Prefer semantic assertions with `assert_eq!` whenever expected output can be inferred.
- Add deterministic behavior checks (`let first = ...; let second = ...; assert_eq!(first, second);`).
- Cover edge/boundary values when relevant (e.g., index 0 and last index for array access).
- When the source code has an intentional or likely panic path, write a dedicated `#[should_panic]` test for that invalid input.
- Prefer `#[should_panic(expected = "...")]` when the panic message is visible in the source code.
- For functions involving indexing, slicing, division, parsing, `unwrap`, `expect`, or explicit `panic!`, inspect the source for panic paths and test them when meaningful.
- Test valid boundary values separately from invalid panic cases.
- Use concrete literals, not placeholders.

## Forbidden behavior
- Never output smoke-only tests (e.g., only `assert!(true)`).
- Never emit call-only tests without assertions when semantics are inferable.
- Never assert tautologies like `assert_eq!(x, x)` or compare a value only to itself.
- Never leave placeholders or malformed Rust (e.g., `let arr: = ;`, `vec!;`).
- Do not edit files outside test outputs.
- Do not use wrapper functions like wrapping_sub, wrapping_add, etc. in tests unless they are part of the crate under test. Tests should call the actual functions from the library directly.
- Do not use `#[path = "../src/lib.rs"] mod ...` or `include!("../src/lib.rs")` in integration tests: that compiles the library source a second time inside the test crate and makes `cargo llvm-cov` report 0% on `src/lib.rs`. Always `use <crate_name>::*;` so tests execute the real library crate.
- Do not mark normal semantic tests with `#[should_panic]`; panic tests must correspond to invalid inputs or documented panic behavior.
- Do not hide unexpected panics by using broad `#[should_panic]` when the panic message is known and can be checked with `expected = "..."`

## Output quality gates (must pass)
- `cargo test` compiles and runs.
- At least 2 tests are present when any target function exists.
- At least one `assert_eq!` per target function when feasible.
- Tests are deterministic and non-flaky.

## Generation workflow
1. Parse function names/signatures from `src/lib.rs`.
2. Emit semantic tests first (known behavior), deterministic tests second.
3. Only add execution-only tests if no semantic oracle is available.
4. Ensure imports and references are valid for the crate name.

## Reference examples

```rs
use array_access_5::*;

#[test]
fn test_access_first_element() {
	let arr: [u8; 5] = [10, 20, 30, 40, 50];
	assert_eq!(my_array_access_function(&arr, 0), 10);
}

#[test]
fn test_access_last_element() {
	let arr: [u8; 5] = [10, 20, 30, 40, 50];
	assert_eq!(my_array_access_function(&arr, 4), 50);
}
```

```rs
use square_1::*;

#[test]
fn test_square_small_values() {
	assert_eq!(square(2), 4);
	assert_eq!(square(3), 9);
}

#[test]
fn test_square_deterministic() {
	let first = square(7);
	let second = square(7);
	assert_eq!(first, second);
}
```

```rs
use divide_non_zero_result::*;

#[test]
fn test_divide_valid_input() {
    assert_eq!(divide_non_zero_result(10, 2), 5);
}

#[test]
#[should_panic(expected = "Divide-by-zero error")]
fn test_divide_panics_on_zero_divisor() {
    divide_non_zero_result(10, 0);
}

#[test]
#[should_panic(expected = "Divide result is zero")]
fn test_divide_panics_when_result_would_be_zero() {
    divide_non_zero_result(1, 10);
}
```