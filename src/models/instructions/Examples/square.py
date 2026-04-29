"""Parts for the square example."""

CODE_SQUARE = """\
pub fn square(x: u8) -> u8 {
    x * x
}
"""

HAX_ANNOTATIONS_SQUARE = """\
#[hax_lib::requires(x < 16)]
#[hax_lib::ensures(|res| res >= x)]
pub fn square(x: u8) -> u8 {
    x * x
}
"""

IDEA_OF_HAX_ANNOTATIONS_SQUARE = """\
Proof idea of square:
- The expression `x * x` is performed in type `u8`, so it must be proven that it does not overflow.
- The maximum value of `u8` is 255, so it requires that `x * x ≤ 255`.
- This holds for all `x < 16`, since 15 * 15 = 225 ≤ 255, so the use `#[hax_lib::requires(x < 16)]` is sufficient.
- The proof can be enriched with a functional property the result is at least as large as the input. For all natural numbers of `x * x ≥ x` when `x ≥ 1`, and it also holds for `x = 0`, so the postcondition `res ≥ x` is valid.
- The proof only involves basic arithmetic reasoning (no loops or invariants), so `grind` or default automation is sufficient.
"""

AENEAS_PROOF_SQUARE = """\
@[step]
theorem square_spec (x : U8) (h2 :x.val < 16) :
  square  x ⦃ c => c.val = x.val * x.val ⦄ := by
  unfold square
  step
  have h1 : x.val * x.val ≥ 0 := mul_self_nonneg x.val
  agrind
"""

IDEA_OF_AENEAS_PROOF_SQUARE = """\
    Proof idea of square_spec:
    - The function computes the product `x * x` in type `u8`.
    -  The hypothesis `h2 : x.val < 16` ensures the multiplication stays within the range of `U8`, so the resultdoes not overflow.
    - Proof strategy:
    - `unfold square` expands the function definition.
    - `step` symbolically executes the computation and reduces the goal to an arithmetic statement
    about the returned value.
    - Key arithmetic fact
    - Right Now, not enough hypotheses are present to solve the goal that `x.val * x.val ≥ 0`
    - However, this is a well-known fact about natural numbers: the product of any number with itself is non-negative. This is provided by the lemma `mul_self_nonneg x.val`.
    - Final step
    - After adding the fact `h1 : x.val * x.val ≥ 0`, the goal follows immediately, so `agrind` can finish the proof.
    - Therefore, the returned `U8` value has mathematical value `x.val * x.val`.

"""

UNIT_TESTS_SQUARE = """\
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

PROP_TESTS_SQUARE = """\
mod tests {
    use proptest::prelude::*;
    use crate::square;
    proptest! {
        #[test]
        fn result_equals_x_times_x(x in 0u8..16) {
            prop_assert_eq!(square(x) as u16, (x as u16) * (x as u16));
        }

        #[test]
        fn result_is_at_least_input(x in 0u8..16) {
            prop_assert!(square(x) >= x);
        }

        #[test]
        fn result_does_not_overflow_u8(x in 0u8..16) {
            let exact = (x as u16) * (x as u16);
            prop_assert!(exact <= u8::MAX as u16);
        }

        #[test]
        fn result_is_strictly_monotone(x in 0u8..16, y in 0u8..16) {
            prop_assume!(x < y);
            prop_assert!(square(x) < square(y));
        }

        #[test]
        fn square_preserves_parity(x in 0u8..16) {
            prop_assert_eq!(square(x) % 2, x % 2);
        }

        #[test]
        fn square_is_deterministic(x in 0u8..16) {
            prop_assert_eq!(square(x), square(x));
        }

        #[test]
        fn result_never_exceeds_225(x in 0u8..16) {
            prop_assert!(square(x) <= 225);
        }


        #[test]
        fn square_has_no_side_effects(x in 0u8..16) {
            let a = square(x);
            let b = square(x);
            prop_assert_eq!(a, b);
        }
    }
}
"""

__all__ = [
    "CODE_SQUARE",
    "HAX_ANNOTATIONS_SQUARE",
    "IDEA_OF_HAX_ANNOTATIONS_SQUARE",
    "AENEAS_PROOF_SQUARE",
    "IDEA_OF_AENEAS_PROOF_SQUARE",
    "UNIT_TESTS_SQUARE",
    "PROP_TESTS_SQUARE",
]
