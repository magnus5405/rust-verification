"""Shared prompt examples and snippet helpers for benchmark instructions."""

from __future__ import annotations


def double_curly_braces(s: str) -> str:
    """Escape braces for safe embedding inside f-strings."""
    return s.replace("{", "{{").replace("}", "}}")


CODE_ARRAY = """\
pub fn access_function<const N: usize>(arr: &[u8; N], i: usize) -> u8 {
    arr[i]
}
"""

CODE_SQUARE = """\
pub fn square(x: u8) -> u8 {
    x * x
}
"""

CODE_INVARIANT = """\
pub fn division_for_loop(x: u8, y: u8, n: u8) -> u8 {
    let x0 = x;
    let mut x = x;

    for i in 0..n {
        x = x / y;
    }

    x
}
"""

CODE_INVARIANT_AENEAS = """\
fn divisor_while_loop(x: u64, y: u64) -> u64 {
    let mut x1 = x;

    while x1 >= y {
        x1 = x1 / y;
    }

    x1
}
"""

CODE_TERMINATION = """\
    pub fn countdown(mut n: u8) -> u8 {
    let start_n = n;
    while n > 0 {
        n = n - 1;
    }
    n
}
"""

HAX_ANNOTATIONS_ARRAY = """\
#[hax_lib::requires(i < N)]
#[hax_lib::lean::proof_method::grind]
#[hax_lib::ensures(|_| true)]
pub fn access_function<const N: usize>(arr: &[u8; N], i: usize) -> u8 {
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
pub fn division_for_loop(x: u8, y: u8, n: u8) -> u8 {
    let x0 = x;
    let mut x = x;

    for i in 0..n {
        hax_lib::loop_invariant!(|i: usize| x <= x0);
        x = x / y;
    }

    x
}
"""

HAX_ANNOTAIONS_TERMINATION = """\
#[hax_lib::requires(true)]
#[hax_lib::ensures(|res| res == 0)]
#[hax_lib::lean::proof_method::grind]
pub fn countdown(mut n: u8) -> u8 {
    let start_n = n;
    while n > 0 {
        hax_lib::loop_decreases!(n);
        n = n - 1;
    }
    n
}
    """

IDEA_OF_HAX_ANNOTATIONS_ARRAY = """\
Proof idea of access_function:
- The only proof obligation comes from the indexing operation `arr[i]`.
- In Rust, indexing is safe only when the index is within bounds.
- Since `arr` has length `N`, the required fact is exactly `i < N`.
- Therefore, we express `i < N` as a precondition with `#[hax_lib::requires(i < N)]`. This is to prevent index out of bounds and thus, proving if this is helt the function is safe and acheves panic freedom
- No nontrivial postcondition about the returned value is needed here; the goal is just to guarantee absence of panic, so `#[hax_lib::ensures(|_| true)]` is sufficient.
- `#[hax_lib::lean::proof_method::grind]` should work because this is straightforward arithmetic/bounds reasoning with no loop invariant or induction required.
"""
IDEA_OF_HAX_ANNOTATIONS_SQUARE = """\
Proof idea of square:
- The expression `x * x` is performed in type `u8`, so it must be proven that it does not overflow.
- The maximum value of `u8` is 255, so it requires that `x * x ≤ 255`.   
- This holds for all `x < 16`, since 15 * 15 = 225 ≤ 255, so the use `#[hax_lib::requires(x < 16)]` is sufficient.
- The proof can be enriched with a functional property the result is at least as large as the input. For all natural numbers of `x * x ≥ x` when `x ≥ 1`, and it also holds for `x = 0`, so the postcondition `res ≥ x` is valid.
- The proof only involves basic arithmetic reasoning (no loops or invariants), so `grind` or default automation is sufficient.
"""
IDEA_IF_HAX_ANNOTATIONS_INVARIANT = """\
    Proof idea of division_for_loop:
    -The operation `x / y` is only defined when `y != 0`, so we require `#[hax_lib::requires(y != 0)]`.
    -The goal is want to prove that the final result never exceeds the initial input `x`. To do this, the approch is to store the initial value in `x0` and use the loop invariant that the current value of `x` always satisfies `x <= x0`.
     Initialization:
    - Before the loop starts, `x = x0`, so the invariant holds immediately.
    - Preservation:
  - Assume the invariant holds at the start of an iteration, so `x <= x0`.
  - Since `y != 0`, integer division is well-defined.
  - For unsigned integers, dividing by a positive value does not increase the result, so `x / y <= x`.
  - Therefore `x / y <= x <= x0`, so after the assignment `x = x / y`, the invariant is preserved.

- Termination:
  - The `for` loop runs a finite number of times (`0..n`), so no separate termination argument is needed.

- Postcondition:
  - When the loop finishes, the invariant still holds, so the returned value satisfies `res <= x0`.
  - Since `x0` is the original input `x`, this proves `#[hax_lib::ensures(|res| res <= x)]`.
"""
IDEA_OF_HAX_COUNTDOWN = """\
Proof idea of countdown:
- The loop condition is `n > 0`.
- On every iteration, the body updates `n` to `n - 1`.
- Therefore, as long as the loop continues, `n` strictly decreases.

- To prover termincation use `hax_lib::loop_decreases!(n)` to give `n` as the termination measure. This is required as we dont know if while loops termincate, and thus this as to be proven to be the cas.
- Since `n` has type `u8`, it is always non-negative and cannot decrease forever.
- So the loop must eventually terminate.

- For correctness, observe that the loop stops exactly when `n > 0` is false.
- Because `n` is unsigned, this means `n == 0` at loop exit.
- Therefore the returned result satisfies `res == 0`.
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
  simp [*]; agrind
  split_conj
  grind
  intros k hk hk1 hk2
  grind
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

IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY= """\
Proof idea of swap_spec:
The function swaps the elements at indices `i` and `j` in the array.
The hypothesis ``h1 : i.val < N ∧ j.val < N`` guarantees that both accessed positions are in bounds.
- The proof goal has three parts:
  1. after the swap, position `i` contains the old value from position `j`,
  2. after the swap, position `j` contains the old value from position `i`,
  3. every other index `k` is unchanged.
- Proof strategy:
  - `unfold swap` expands the definition of the function.
  - `step*` symbolically executes the array updates and simplifies the program state.
  - The postcondition is a conjunction, so `split_conj` is used to prove each part separately.
- First two conjuncts
    - the updated values at positions `i` and `j` follow directly from the semantics of the swap
    - simp [*]; agrind can prove the goals.
- final conjunct
   - introduce an arbitrary index `k` together with the assumptions that `k < N`, `k ≠ i.val`, and `k ≠ j.val`
   - show that the updates at `i` and `j` do not affect position `k`,
   - this is again solved by `grind`, as Agrind is less powerful and cannot prove the goal, so grind is used to guide the proof search.
- Therefore, the proof establishes that the swap exchanges exactly the two selected entries and leaves all others unchanged.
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

IDEA_OF_AENEAS_PROOF_INVARIANT = """\
Proof idea of divisor_while_loop_loop_spec and divisor_while_loop_spec:
- The function repeatedly divides `x` by `y` until the current value becomes strictly smaller than `y`.
- The Hypothesis `h : y.val > 1` is essential.
- it implies `y` is nonzero, so division is defined,
- and it ensures division by `y` strictly decreases a positive value, which is needed for termination.
- Proof strategy 
    - Use `loop.spec_decr_nat` to prove the while loop correct. This is because the Loop is patteren B, because it uses the loop combinator. Using Use loop.spec_decr_nat or loop.spec allows for general well-founded measures
    - Choose the measure `x1.val`, since the loop updates `x1` by `x1 / y` and we want to show this decreases.
    - Choose the invariant `x.val >= x1.val`, meaning the current loop value never exceeds the original input.
- Initialization of the invariant:
  - At loop entry, the current value is the original value, so `x.val >= x1.val` holds immediately.

- Preservation of the invariant:
  - If the invariant holds before an iteration, then after updating to `x1 / y`,
    the new value is still at most the old one.
  - This uses the arithmetic fact `Nat.div_le_self x1.val y.val`.
  - Therefore `x1.val / y.val ≤ x1.val ≤ x.val`, so the invariant is preserved.
- Final wrapper theorem:
  - The outer theorem `divisor_while_loop_spec` just unfolds the wrapper function,
    executes one symbolic step, and then uses the loop theorem to conclude the result.
  - The idea of loops is  that Loops are translated to auxiliary _loop functions. And it is allwasy required to write separate theorem for each _loop function. 
- Tactic structure:
  - `unfold` exposes the loop definition,
  - `loop.spec_decr_nat` sets up invariant and termination proof obligations,
  - `simp_ifs` separates the continue/exit branches,
  - `Nat.div_le_self` proves invariant preservation,
  - `Nat.div_lt_self` proves strict decrease of the measure,
  - `grind` finishes the remaining arithmetic goals once the key lemmas are supplied.
"""

TESTS_DIVISOR_WHILE_LOOP = """\
use crate::divisor_while_loop;

#[test]
fn test_zero_input_returns_zero() {
    assert_eq!(divisor_while_loop(0, 2), 0);
    assert_eq!(divisor_while_loop(0, 10), 0);
    assert_eq!(divisor_while_loop(0, u64::MAX), 0);
}

#[test]
fn test_x_less_than_y_returns_x() {
    assert_eq!(divisor_while_loop(3, 5), 3);
    assert_eq!(divisor_while_loop(7, 8), 7);
    assert_eq!(divisor_while_loop(1, 2), 1);
}

#[test]
fn test_x_equal_y_returns_one() {
    assert_eq!(divisor_while_loop(2, 2), 1);
    assert_eq!(divisor_while_loop(10, 10), 1);
    assert_eq!(divisor_while_loop(999, 999), 1);
}

#[test]
fn test_single_division_case() {
    assert_eq!(divisor_while_loop(10, 3), 1); // 10 / 3 = 3, 3 / 3 = 1
    assert_eq!(divisor_while_loop(15, 4), 3); // 15 / 4 = 3, then stop since 3 < 4
    assert_eq!(divisor_while_loop(8, 2), 1);  // 8 -> 4 -> 2 -> 1
}

#[test]
fn test_repeated_division_powers() {
    assert_eq!(divisor_while_loop(16, 2), 1);
    assert_eq!(divisor_while_loop(81, 3), 1);
    assert_eq!(divisor_while_loop(625, 5), 1);
}

#[test]
fn test_result_strictly_less_than_y_for_y_greater_than_one() {
    let cases = [
        (0, 2),
        (1, 2),
        (2, 2),
        (10, 2),
        (27, 3),
        (100, 10),
        (9999, 7),
        (u64::MAX, 2),
    ];

    for (x, y) in cases {
        let result = divisor_while_loop(x, y);
        assert!(result < y, "expected result < y, got result={} for x={}, y={}", result, x, y);
    }
}

#[test]
fn test_result_never_exceeds_input() {
    let cases = [
        (0, 2),
        (1, 2),
        (2, 2),
        (10, 2),
        (10, 3),
        (100, 10),
        (9999, 7),
        (u64::MAX, 2),
    ];

    for (x, y) in cases {
        let result = divisor_while_loop(x, y);
        assert!(result <= x, "expected result <= x, got result={} for x={}, y={}", result, x, y);
    }
}

#[test]
fn test_large_values() {
    assert_eq!(divisor_while_loop(u64::MAX, u64::MAX), 1);
    assert!(divisor_while_loop(u64::MAX, 2) < 2);
    assert!(divisor_while_loop(u64::MAX, 3) < 3);
}

#[test]
fn test_boundary_near_divisor() {
    assert_eq!(divisor_while_loop(9, 10), 9);
    assert_eq!(divisor_while_loop(10, 10), 1);
    assert_eq!(divisor_while_loop(11, 10), 1);
}
"""

PROP_TEST_DIVISOR_WHILE_LOOP = """\
mod tests {
    use proptest::prelude::*;
    use crate::divisor_while_loop;

    proptest! {
        #[test]
        fn zero_input_stays_zero(y in 2u64..) {
            prop_assert_eq!(divisor_while_loop(0, y), 0);
        }

        #[test]
        fn if_x_is_less_than_y_then_result_is_x(x in any::<u64>(), y in 2u64..) {
            prop_assume!(x < y);
            prop_assert_eq!(divisor_while_loop(x, y), x);
        }

        #[test]
        fn if_x_equals_y_then_result_is_one(y in 2u64..) {
            prop_assert_eq!(divisor_while_loop(y, y), 1);
        }

        #[test]
        fn result_is_always_strictly_less_than_y(x in any::<u64>(), y in 2u64..) {
            let result = divisor_while_loop(x, y);
            prop_assert!(result < y);
        }

        #[test]
        fn result_never_exceeds_input(x in any::<u64>(), y in 2u64..) {
            let result = divisor_while_loop(x, y);
            prop_assert!(result <= x);
        }

        #[test]
        fn result_is_zero_or_positive_and_well_defined(x in any::<u64>(), y in 2u64..) {
            let result = divisor_while_loop(x, y);
            prop_assert!(result <= x);
            prop_assert!(result < y);
        }

        #[test]
        fn dividing_by_two_eventually_reaches_zero_or_one(x in any::<u64>()) {
            let result = divisor_while_loop(x, 2);
            prop_assert!(result == 0 || result == 1);
        }

        #[test]
        fn result_is_fixed_point_of_loop_exit_condition(x in any::<u64>(), y in 2u64..) {
            let result = divisor_while_loop(x, y);
            prop_assert!(result < y);
        }
    }
}
"""

TESTS_COUNTDOWN = """\
use crate::countdown;

#[test]
fn test_zero_input_returns_zero() {
    assert_eq!(countdown(0), 0);
}

#[test]
fn test_small_positive_inputs_return_zero() {
    assert_eq!(countdown(1), 0);
    assert_eq!(countdown(2), 0);
    assert_eq!(countdown(5), 0);
}

#[test]
fn test_medium_inputs_return_zero() {
    assert_eq!(countdown(10), 0);
    assert_eq!(countdown(42), 0);
    assert_eq!(countdown(100), 0);
}

#[test]
fn test_max_input_returns_zero() {
    assert_eq!(countdown(u8::MAX), 0);
}

#[test]
fn test_result_never_exceeds_input() {
    let cases = [0, 1, 2, 3, 10, 42, 100, 200, u8::MAX];

    for n in cases {
        let result = countdown(n);
        assert!(
            result <= n,
            "expected result <= input, got result={} for n={}",
            result,
            n
        );
    }
}

#[test]
fn test_result_is_always_zero() {
    let cases = [0, 1, 2, 3, 10, 42, 100, 200, u8::MAX];

    for n in cases {
        assert_eq!(countdown(n), 0, "expected 0 for n={}", n);
    }
}

#[test]
fn test_boundary_values() {
    assert_eq!(countdown(0), 0);
    assert_eq!(countdown(1), 0);
    assert_eq!(countdown(u8::MAX - 1), 0);
    assert_eq!(countdown(u8::MAX), 0);
}
"""
PROP_TEST_COUNTDOWN = """\
    mod tests {
    use proptest::prelude::*;
    use crate::countdown;

    proptest! {
        #[test]
        fn zero_input_stays_zero() {
            prop_assert_eq!(countdown(0), 0);
        }

        #[test]
        fn all_inputs_eventually_reach_zero(n in any::<u8>()) {
            prop_assert_eq!(countdown(n), 0);
        }

        #[test]
        fn result_never_exceeds_input(n in any::<u8>()) {
            let result = countdown(n);
            prop_assert!(result <= n);
        }

        #[test]
        fn result_is_always_a_valid_u8(n in any::<u8>()) {
            let result = countdown(n);
            prop_assert!(result <= u8::MAX);
        }

        #[test]
        fn positive_inputs_strictly_decrease_to_zero(n in 1u8..) {
            let result = countdown(n);
            prop_assert!(result < n);
            prop_assert_eq!(result, 0);
        }

        #[test]
        fn applying_countdown_twice_is_same_as_once(n in any::<u8>()) {
            let once = countdown(n);
            let twice = countdown(once);
            prop_assert_eq!(once, twice);
        }

        #[test]
        fn result_is_fixed_point_of_loop_exit_condition(n in any::<u8>()) {
            let result = countdown(n);
            prop_assert_eq!(result, 0);
        }
    }
}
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
	"CODE_INVARIANT_AENEAS",
	"CODE_TERMINATION",
    "HAX_ANNOTATIONS_ARRAY",
    "HAX_ANNOTATIONS_SQUARE",
    "HAX_ANNOTATIONS_INVARIANT",
	"IDEA_OF_HAX_ANNOTATIONS_ARRAY",
	"IDEA_OF_HAX_ANNOTATIONS_SQUARE",
	"IDEA_IF_HAX_ANNOTATIONS_INVARIANT",
	"IDEA_OF_HAX_COUNTDOWN",
    "AENEAS_PROOF_ARRAY",
    "AENEAS_PROOF_SQUARE",
    "AENEAS_PROOF_INVARIANT",
	"IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY",
	"IDEA_OF_AENEAS_PROOF_SQUARE",
	"IDEA_OF_AENEAS_PROOF_INVARIANT",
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
	"TESTS_DIVISOR_WHILE_LOOP",  
    "PROP_TEST_INVARIANT",
	"TESTS_COUNTDOWN",  
	"PROP_TEST_COUNTDOWN"
]

