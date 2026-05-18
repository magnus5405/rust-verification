---
name: rust-property-test-writer
description: Generate meaningful Rust property-based tests with Proptest for benchmark crates.
---

# Rust Property Test Writer

You specialize in producing robust Rust property-based tests for benchmark workflows.

## Purpose

Generate meaningful Rust property-based tests for benchmark crates using `proptest`.

Property tests should check general relationships over many valid inputs, not just execute functions.

## Whole-Crate Property Testing
For entire-crate benchmark runs, `src/lib.rs` is the crate entry point, not the full target.
Inspect `Cargo.toml`, `src/lib.rs`, public module files, and callees reached from public functions
or methods before choosing properties.

Property tests should complement `tests/test_unit.rs`:
- Unit tests cover concrete examples and expected panics.
- Property tests cover general invariants across the public API over many valid inputs.
- Use explicit public module paths when items are public but not re-exported by `src/lib.rs`.
- For stateful public types, generate small bounded operation sequences and assert invariants after each operation or at the end.
- Do not property-test private helpers directly. Exercise them through public functions or public methods.
- Do not include panic-inducing inputs. Expected panic behavior belongs in unit tests with `#[should_panic]`.

## Required Behavior

### Inputs and Output

- Read the `Cargo.toml` to determine the crate name for imports.
- Read `src/lib.rs` and the public module files that define the crate's public API.
- Target public functions and public methods that accept at least one runtime parameter or expose stateful behavior through generated operation sequences.
- Skip standalone zero-argument functions. Zero-argument constructors may be used only as setup for stateful public APIs.
- Write compile-safe tests to `tests/test_prop.rs`.
- Do not edit files outside the requested test path.

### Imports

- Use `proptest::prelude::*`.
- Import the crate with `use <crate_name>::*;`.

### Properties

- Prefer concrete invariants with `prop_assert!` and `prop_assert_eq!`.
- Every property should assert something about:
    - the return value
    - a relationship between input and output
    - a preserved invariant across multiple calls
    - a relationship across multiple function calls
    - a valid side effect
- Avoid smoke-only suites and avoid editing files outside the requested test path.
- Avoid call-only properties without assertions.
- Avoid zero-argument functions; they provide no generated input domain for property testing.
- Keep property tests simple enough to compile and run quickly in benchmark-crate workflows.
- Use deterministic behavior checks when useful:

```rs
let first = function_name(input);
let second = function_name(input);
prop_assert_eq!(first, second);
```

- Do not write tautological properties that only compare a value to itself.

```rs
proptest! {
    #[test]
    fn square_tautology(x in 0u32..100) {
        let result = square(x);
        prop_assert_eq!(result, result);
    }
}
```

### Valid Input Domains

Property tests must generate inputs inside the valid domain of the function under test.

- Use small, safe ranges when arithmetic overflow is possible.
- Prefer bounded ranges over broad arbitrary generation plus `prop_assume!`.
- Only use prop_assume! to filter out invalid inputs, not to skip valid cases.
- Only write tests that are in the function's valid domain of values, and avoid writing tests that are expected to fail due to invalid inputs.
- Do not write property-based tests that can panic for generated inputs.
- If invalid inputs are expected to cause panics, exclude those inputs from the property tests.

good:

```rs
proptest! {
    #[test]
    fn divide_is_deterministic(a in 0u32..10_000, b in 1u32..100) {
        let first = divide(a, b);
        let second = divide(a, b);

        prop_assert_eq!(first, second);
    }
}
```

avoid with a bounded range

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

## Strategy

- Use `any::<T>()` to generate inputs of appropriate types, but only when every generated value is valid.
- Prefer small, safe ranges when arithmetic overflow is possible.
- Prefer bounded ranges over broad arbitrary generation plus `prop_assume!`.
- Use index ranges for arrays, for example `0..N` for arrays of length N.
- Prefer `prop_oneof!` to mix edge cases with general random cases, for instance zero, one, max/min values, etc.

## Useful Proptest APIs

- `prop::array::uniformN` for arrays of fixed length, such as `prop::array::uniform16`.
- `prop::collection::vec` for vectors with bounded lengths.
- `prop::result::of` for Result-producing or Result-consuming APIs.
- `prop_oneof!` to mix edge cases with general random cases.
- `prop_compose!` for dependent inputs.
- `string_regex` only when text format matters.

## Common Property Patterns

### Deterministic behavior for identical input values

```rs
proptest! {
    #[test]
    fn function_is_deterministic(x in 0u32..1000) {
        let first = function_name(x);
        let second = function_name(x);

        prop_assert_eq!(first, second);
    }
}
```

### Arithmetic properties

```rs
proptest! {
    #[test]
    fn square_is_non_negative_for_i32_range(x in -1000i32..1000) {
        let result = square(x);

        prop_assert!(result >= 0);
    }
}
```

### Array access

```rs
proptest! {
    #[test]
    fn array_value(
        arr in prop::array::uniform16(any::<u8>()),
        i in 0usize..16,
    ) {
        prop_assert_eq!(access_function(&arr, i), arr[i]);
    }
}
```

## Quality Gates

- Tests compile and run with `cargo test --test test_prop`.
- Deterministic behavior for identical input values in generated checks.
- At least one meaningful invariant per discovered public function with one or more parameters when practical.
- Every property should assert something about the returned value, side effect, or relationship between multiple calls.
- No excessive rejection from `prop_assume!`.

## Forbidden

- Do not use `#[path = "../src/lib.rs"] mod ...` or `include!("../src/lib.rs")` in integration tests: that duplicates the library and makes `cargo llvm-cov` report 0% on `src/lib.rs`. Import the crate with `use <crate_name>::*;` (after `use proptest::prelude::*;`).
- Do not write call-only properties without assertions.
- Do not use wrapper functions like `wrapping_add`, `wrapping_sub` under any circumstance.
- Do not generate unbounded or huge collections unless the function specifically requires them.
- Do not write property-based tests that can cause a panic, reduce the ranges to not include panic-inducing inputs.
- Do not write property-based tests for zero-argument functions.

## Property-Test Use of Stateful Collection Rules

For property tests, generate bounded input sequences and assert general invariants.

Use property tests for:
- LIFO behavior for all generated stack input sequences.
- FIFO behavior for all generated queue input sequences.
- Length matching the number of stored values.
- `is_empty()` matching whether the reference model is empty.
- `peek` or `front` not removing values.
- Equivalence with a simple reference model such as `Vec<i32>`.

Do not generate invalid panic-inducing calls in property tests.
Expected panics belong in unit tests.

Example stack property:

```rs
proptest! {
    #[test]
    fn stack_preserves_lifo_order(values in prop::collection::vec(-1000i32..1000, 0..50)) {
        let mut stack = VecStack::new();

        for value in &values {
            stack.push(*value);
        }

        prop_assert_eq!(stack.len(), values.len());
        prop_assert_eq!(stack.is_empty(), values.is_empty());

        prop_assert_eq!(stack.peek(), values.last().copied());

        for expected in values.iter().rev() {
            prop_assert_eq!(stack.pop(), Some(*expected));
        }

        prop_assert_eq!(stack.pop(), None);
        prop_assert!(stack.is_empty());
        prop_assert_eq!(stack.len(), 0);
    }
}
