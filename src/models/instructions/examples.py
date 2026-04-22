"""Shared prompt examples and snippet helpers for benchmark instructions."""

from __future__ import annotations


def double_curly_braces(s: str) -> str:
    """Escape braces for safe embedding inside f-strings."""
    return s.replace("{", "{{").replace("}", "}}")


CODE_ARRAY = """\
pub fn my_array_access_function<const N: usize>(arr: &[u8; N], i: usize) -> u8 {
    arr[i]
}
"""

CODE_SQUARE = """\
pub fn square(x: u8) -> u8 {
    x * x
}
"""

CODE_INVARIANT = """\
pub fn division_for_loop(x: u64, y: u64) -> u64 {
    let x0 = x;
    let mut x = x;

    for i in 0usize..5usize {
        x = x / y;
    }

    x
}
"""

CODE_INVARIANT_aneas = """\
fn divisor_while_loop(x: u64, y: u64) -> u64 {
    let mut x1 = x;

    while x1 >= y {
        x1 = x1 / y;
    }

    x1
}
"""

HAX_ANNOTATIONS_ARRAY = """\
#[hax_lib::requires(i < N)]
#[hax_lib::lean::proof_method::grind]
#[hax_lib::ensures(|_| true)]
pub fn my_array_access_function<const N: usize>(arr: &[u8; N], i: usize) -> u8 {
    arr[i]
}
"""

HAX_ANNOTATIONS_SQUARE = """\
#[hax_lib::requires(x < 16)]
#[hax_lib::ensures(|res| res >= x)]
pub fn square(x: u8) -> u8 {
    x * x
}
"""

HAX_ANNOTATIONS_INVARIANT = """\
#[hax_lib::requires(y != 0)]
#[hax_lib::ensures(|res| res <= x)]
pub fn division_for_loop(x: u64, y: u64) -> u64 {
    let x0 = x;
    let mut x = x;

    for i in 0usize..5usize {
        hax_lib::loop_invariant!(|i: usize| i <= 5 && x <= x0);
        x = x / y;
    }

    x
}
"""

AENEAS_PROOF_ARRAY = """\
@[step]
theorem swap_spec (arr : Array Std.U8 N) (i j : Usize) (h1 : i.val < N ∧ j.val < N) :
  swap arr i j ⦃ c => c[i]!.val = arr[j]!.val
                ∧ c[j]!.val = arr[i]!.val
                ∧ ∀ k, k < N → k ≠ i.val → k ≠ j.val → c[k]!.val = arr[k]!.val ⦄ := by
  unfold swap
  step*
  split_conj
  grind
  split_conj
  grind
  intros k hk hk1 hk2
  grind
"""
AENEAS_PROOF_SQUARE = """\
@[step]
theorem my_square_spec (x : I8) (h2 :x.val * x.val ≤ 127) :
  my_square x ⦃ c => c.val = x.val * x.val ⦄ := by
  unfold my_square
  step
  have h1 : x.val * x.val ≥ 0 := mul_self_nonneg x.val
  grind
  grind
"""
AENEAS_PROOF_INVARIANT = """\
@[step]
theorem divisor_while_loop_loop_spec (x y : U64) (h : y.val > 1) :
  divisor_while_loop_loop y x ⦃ c => c.val < y.val ⦄ := by
  unfold divisor_while_loop_loop
  apply loop.spec_decr_nat (measure := fun x1 : U64 => x1.val)  (inv := fun x1 : U64 => x.val >= x1.val)
  intro x1 hx
  unfold divisor_while_loop_loop.body
  simp_ifs
  split
  step
  split_conj
  simp [*] at *
  have h1 : x1.val / y.val ≤  x1.val := by exact Nat.div_le_self x1.val y.val
  grind
  simp [*] at *
  have h3 : 0 < x1.val := by scalar_tac
  rename_i h4
  have h2 : x1.val / y.val < x1.val := by exact Nat.div_lt_self h3 h
  grind
  simp [*] at *
  grind
  grind
  
@[step]
theorem divisor_while_loop_spec (x y : U64) (h : y.val >  1) :
  divisor_while_loop x y ⦃ c => c.val < y.val ⦄ := by
  unfold divisor_while_loop
  step
  grind

"""

TESTS_ARRAY = """\
use array_access_5::*;

#[test]
fn test_single_element_array() {
    let arr: [u8; 1] = [42];
    assert_eq!(my_array_access_function(&arr, 0), 42);
}

#[test]
fn test_access_first_element() {
    let arr: [u8; 5] = [10, 20, 30, 40, 50];
    assert_eq!(my_array_access_function(&arr, 0), 10);
}

#[test]
fn test_access_middle_element() {
    let arr: [u8; 5] = [10, 20, 30, 40, 50];
    assert_eq!(my_array_access_function(&arr, 2), 30);
}

#[test]
fn test_access_last_element() {
    let arr: [u8; 5] = [10, 20, 30, 40, 50];
    assert_eq!(my_array_access_function(&arr, 4), 50);
}

#[test]
fn test_large_array() {
    let arr: [u8; 256] = [u8::MAX; 256];
    assert_eq!(my_array_access_function(&arr, 0), u8::MAX);
    assert_eq!(my_array_access_function(&arr, 128), u8::MAX);
    assert_eq!(my_array_access_function(&arr, 255), u8::MAX);
}

#[test]
fn test_zero_values() {
    let arr: [u8; 3] = [0, 0, 0];
    assert_eq!(my_array_access_function(&arr, 0), 0);
    assert_eq!(my_array_access_function(&arr, 1), 0);
    assert_eq!(my_array_access_function(&arr, 2), 0);
}

#[test]
fn test_boundary_condition_near_end() {
    let arr: [u8; 10] = [1, 2, 3, 4, 5, 6, 7, 8, 9, 255];
    assert_eq!(my_array_access_function(&arr, 9), 255);
}
"""

PROP_TEST_INVARIANT = """\
mod tests{
    use proptest::prelude::*;
    use crate::division_for_loop;
    proptest! {
        #[test]
        fn divide_by_one_keeps_x(x in any::<u64>()) {
            prop_assert_eq!(division_for_loop(x, 1), x);
        }

        #[test]
        fn divide_by_zero_in_numerator_gives_zero(x in any::<u64>()) {
            prop_assert_eq!(division_for_loop(0, x), 0);
        }
        #[test]
        fn zero_numerator_stays_zero(y in 1u64..) {
            prop_assert_eq!(division_for_loop(0, y), 0);
        }

        #[test]
        fn result_never_exceeds_input(x in any::<u64>(), y in 1u64..) {
            prop_assert!(division_for_loop(x, y) <= x);
        }
    }
}
"""

TESTS_SQUARE = """\
use square_1::*;

// Comprehensive test suite with edge cases.

mod comprehensive_tests {
    #![allow(clippy::all)]
    include!("../src/lib.rs");

    // Test 1: Basic functionality with small values
    #[test]
    fn test_square_small_values() {
        assert_eq!(square(0), 0, "square(0) should be 0");
        assert_eq!(square(1), 1, "square(1) should be 1");
        assert_eq!(square(2), 4, "square(2) should be 4");
        assert_eq!(square(3), 9, "square(3) should be 9");
        assert_eq!(square(5), 25, "square(5) should be 25");
    }

    // Test 2: Edge case - maximum valid value (15, since precondition is x < 16)
    #[test]
    fn test_square_maximum_valid_input() {
        let result = square(15);
        assert_eq!(result, 225, "square(15) should be 225");
        // Verify postcondition: result >= input
        assert!(result >= 15, "Result must be >= input");
    }

    // Test 3: Determinism - same input always gives same output
    #[test]
    fn test_square_deterministic() {
        let input = 7;
        let first = square(input);
        let second = square(input);
        let third = square(input);
        assert_eq!(first, second);
        assert_eq!(second, third);
        assert_eq!(first, 49);
    }

    // Test 4: Postcondition verification - result >= input for all valid inputs
    #[test]
    fn test_square_postcondition_result_gte_input() {
        for x in 0..16 {
            let result = square(x as u8);
            assert!(result >= x as u8, "square({}) = {} should be >= {}", x, result, x);
        }
    }

    // Test 5: Boundary testing - values near upper limit
    #[test]
    fn test_square_near_maximum_boundary() {
        assert_eq!(square(12), 144);
        assert_eq!(square(13), 169);
        assert_eq!(square(14), 196);
    }

    // Test 6: Overflow behavior - verify u8 wrapping semantics
    #[test]
    fn test_square_boundary_overflow() {
        // When x=16, x*x = 256, which wraps to 0 in u8
        // But precondition x < 16 prevents this in valid usage
        // We test the boundary cases that don't violate preconditions
        let result_14 = square(14);
        let result_15 = square(15);

        assert_eq!(result_14, 196);
        assert_eq!(result_15, 225);

        // 15^2 = 225, which is representable in u8 (0-255)
        // Next value would overflow
    }

    // Test 7: Monotonicity - if x1 < x2, then square(x1) < square(x2)
    #[test]
    fn test_square_monotonic_increasing() {
        let values = vec![0, 1, 2, 3, 5, 8, 10, 12, 15];
        for i in 0..values.len() - 1 {
            let x1 = values[i];
            let x2 = values[i + 1];
            let sq1 = square(x1 as u8);
            let sq2 = square(x2 as u8);
            assert!(sq1 < sq2, "square({}) = {} should be < square({}) = {}",
                    x1, sq1, x2, sq2);
        }
    }

    // Test 8: Identity and symmetry properties
    #[test]
    fn test_square_properties() {
        // square(0) is the identity element for multiplication
        assert_eq!(square(0), 0);

        // Even numbers produce even squares
        for x in (0..16).step_by(2) {
            let result = square(x as u8);
            assert_eq!(result % 2, 0, "square({}) = {} should be even", x, result);
        }

        // Odd numbers produce odd squares
        for x in (1..16).step_by(2) {
            let result = square(x as u8);
            assert_eq!(result % 2, 1, "square({}) = {} should be odd", x, result);
        }
    }
}
"""

RUST_CODE_EXAMPLE_ARRAY_HAX = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_ARRAY)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(TESTS_ARRAY)}
```
Add hax annotations to ensure this function is safe and does not panic:
```rs
{double_curly_braces(HAX_ANNOTATIONS_ARRAY)}
```
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

RUST_CODE_EXAMPLE_SQUARE_HAX = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_SQUARE)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(TESTS_SQUARE)}
```
Add hax annotations:
```rs
{double_curly_braces(HAX_ANNOTATIONS_SQUARE)}
```
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX = f"""\
Natural Language Example:
"Generate a function that takes an array of u8 and an index, and returns the element at that index."
Generate Rust Code:
```rs
{double_curly_braces(CODE_ARRAY)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(TESTS_ARRAY)}
```
Add hax annotations:
```rs
{double_curly_braces(HAX_ANNOTATIONS_ARRAY)}
```
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX = f"""\
Natural Language Example:
"Generate a function that takes a u8 and returns its square."
Generate Rust Code:
```
{double_curly_braces(CODE_SQUARE)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```
{double_curly_braces(TESTS_SQUARE)}
```
Add hax annotations:
```
{double_curly_braces(HAX_ANNOTATIONS_SQUARE)}
```
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

RUST_CODE_EXAMPLE_ARRAY_AENEAS = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_ARRAY)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(TESTS_ARRAY)}
```
Add Aeneas Lean proof to ensure this function is safe and does not panic:
```rs
{double_curly_braces(AENEAS_PROOF_ARRAY)}
```
Then run `lake_build` to verify the proof.
"""

RUST_CODE_EXAMPLE_SQUARE_AENEAS = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_SQUARE)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(TESTS_SQUARE)}
```
Add Aeneas Lean proof to ensure this function is safe and does not panic:
```rs
{double_curly_braces(AENEAS_PROOF_SQUARE)}
```
Then run `lake_build` to verify the proof.
"""

NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS = f"""\
Natural Language Example:
"Generate a function that takes an array of u8 and an index, and returns the element at that index."
Generate Rust Code:
```rs
{double_curly_braces(CODE_ARRAY)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(TESTS_ARRAY)}
```
Add Aeneas Lean proof to ensure this function is safe and does not panic:
```rs
{double_curly_braces(AENEAS_PROOF_ARRAY)}
```
Then run `lake_build` to verify the proof.
"""

NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS = f"""\
Natural Language Example:
"Generate a function that takes a u8 and returns its square."
Generate Rust Code:
```
{double_curly_braces(CODE_SQUARE)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```
{double_curly_braces(TESTS_SQUARE)}
```
Add Aeneas Lean proof to ensure this function is safe and does not panic:
```
{double_curly_braces(AENEAS_PROOF_SQUARE)}
```
Then run `lake_build` to verify the proof.
"""

__all__ = [
    "double_curly_braces",
    "CODE_ARRAY",
    "CODE_SQUARE",
    "CODE_INVARIANT",
    "HAX_ANNOTATIONS_ARRAY",
    "HAX_ANNOTATIONS_SQUARE",
    "HAX_ANNOTATIONS_INVARIANT",
    "AENEAS_PROOF_ARRAY",
    "AENEAS_PROOF_SQUARE",
    "AENEAS_PROOF_INVARIANT",
    "NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX",
    "NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX",
    "RUST_CODE_EXAMPLE_ARRAY_HAX",
    "RUST_CODE_EXAMPLE_SQUARE_HAX",
    "NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS",
    "NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS",
    "RUST_CODE_EXAMPLE_ARRAY_AENEAS",
    "RUST_CODE_EXAMPLE_SQUARE_AENEAS",
    "TESTS_ARRAY",
    "TESTS_SQUARE",
    "PROP_TEST_INVARIANT",
]
