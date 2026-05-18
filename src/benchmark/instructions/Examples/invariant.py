"""Parts for the loop invariant / divisor example."""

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

IDEA_OF_AENEAS_PROOF_INVARIANT = """\
Proving while-loop theorems in Aeneas usually follows this framework:

1. Start from the generated loop shape
First inspect the generated Lean function. 
If the Rust code contains a `while` loop, Aeneas often translates it using the `loop` combinator. In that case, 
the main proof entry point is `loop.spec_decr_nat`.

2. Split loop proof from wrapper proof
You usually need:
- one theorem for the auxiliary loop function (the loop behavior itself),
- one theorem for the main wrapper function.
In practice, the wrapper theorem unfolds the top-level definition and applies the loop theorem.

3. Choose the invariant and measure from the loop body
Read the loop update carefully and pick:
- an invariant: what must stay true before and after every iteration;
- a termination measure: a natural number that strictly decreases on every iteration.
These choices are the core of the proof. If they are too weak or misaligned with the loop update, the proof becomes difficult.
if you find that you cannot continue the proof, you should try and strengthen the invariant, by as little as possible.

4. Prove the loop obligations
For the auxiliary loop theorem, prove:
- initialization: the invariant holds at loop entry;
- preservation: one body step keeps the invariant true;
- decrease: in the continue branch, the measure strictly decreases.
This step typically uses arithmetic lemmas tied to the exact loop update.

In short: inspect generated loop shape, isolate loop theorem vs wrapper theorem, choose the correct post and pre condtions
choose a strong invariant and decreasing measure. If you are unsure on which tatic to apply check the aeneas skil quickref
if unsure on how to approch the proof, look at the proof patterens skill. 
      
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

UNIT_TESTS_DIVISOR_WHILE_LOOP_AENEAS = """\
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

PROP_TESTS_DIVISOR_WHILE_LOOP_AENEAS = """\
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

PROP_TESTS_INVARIANT_HAX = """\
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

UNIT_TESTS_INVARIANT_HAX = """\
use crate::division_for_loop;

#[test]
fn test_zero_iterations_returns_x() {
    assert_eq!(division_for_loop(42, 2, 0), 42);
    assert_eq!(division_for_loop(0, 5, 0), 0);
    assert_eq!(division_for_loop(255, 3, 0), 255);
}

#[test]
fn test_divide_by_one_is_identity() {
    assert_eq!(division_for_loop(0, 1, 5), 0);
    assert_eq!(division_for_loop(100, 1, 10), 100);
    assert_eq!(division_for_loop(255, 1, 255), 255);
}

#[test]
fn test_zero_input_stays_zero() {
    assert_eq!(division_for_loop(0, 2, 1), 0);
    assert_eq!(division_for_loop(0, 7, 10), 0);
    assert_eq!(division_for_loop(0, 255, 255), 0);
}

#[test]
fn test_single_division() {
    assert_eq!(division_for_loop(10, 2, 1), 5);
    assert_eq!(division_for_loop(10, 3, 1), 3);
    assert_eq!(division_for_loop(1, 2, 1), 0);
    assert_eq!(division_for_loop(255, 16, 1), 15);
}

#[test]
fn test_repeated_halving() {
    assert_eq!(division_for_loop(16, 2, 1), 8);
    assert_eq!(division_for_loop(16, 2, 2), 4);
    assert_eq!(division_for_loop(16, 2, 3), 2);
    assert_eq!(division_for_loop(16, 2, 4), 1);
    assert_eq!(division_for_loop(16, 2, 5), 0);
    assert_eq!(division_for_loop(16, 2, 10), 0);
}

#[test]
fn test_reaches_zero_and_stays() {
    assert_eq!(division_for_loop(1, 2, 1), 0);
    assert_eq!(division_for_loop(1, 2, 5), 0);
    assert_eq!(division_for_loop(3, 4, 1), 0);
    assert_eq!(division_for_loop(3, 4, 10), 0);
}

#[test]
fn test_exact_power_yields_one() {
    assert_eq!(division_for_loop(4, 2, 2), 1);
    assert_eq!(division_for_loop(8, 2, 3), 1);
    assert_eq!(division_for_loop(9, 3, 2), 1);
    assert_eq!(division_for_loop(27, 3, 3), 1);
}

#[test]
fn test_large_divisor_zeroes_small_input() {
    assert_eq!(division_for_loop(10, 255, 1), 0);
    assert_eq!(division_for_loop(100, 200, 1), 0);
    assert_eq!(division_for_loop(200, 255, 1), 0);
    assert_eq!(division_for_loop(10, 255, 5), 0);
}

#[test]
fn test_result_never_exceeds_input() {
    let cases: &[(u8, u8, u8)] = &[
        (100, 2, 3),
        (255, 3, 5),
        (50, 7, 2),
        (1, 1, 255),
        (0, 5, 5),
        (128, 2, 7),
    ];
    for &(x, y, n) in cases {
        let result = division_for_loop(x, y, n);
        assert!(
            result <= x,
            "expected result <= x={}, got {} for y={}, n={}",
            x, result, y, n
        );
    }
}

#[test]
fn test_max_input() {
    assert_eq!(division_for_loop(255, 255, 1), 1);
    assert_eq!(division_for_loop(255, 2, 1), 127);
    assert_eq!(division_for_loop(255, 2, 7), 1);
    assert_eq!(division_for_loop(255, 2, 8), 0);
}
"""
__all__ = [
    "CODE_INVARIANT",
    "CODE_INVARIANT_AENEAS",
    "HAX_ANNOTATIONS_INVARIANT",
    "IDEA_IF_HAX_ANNOTATIONS_INVARIANT",
    "AENEAS_PROOF_INVARIANT",
    "IDEA_OF_AENEAS_PROOF_INVARIANT",
    "UNIT_TESTS_DIVISOR_WHILE_LOOP_AENEAS",
    "PROP_TESTS_DIVISOR_WHILE_LOOP_AENEAS",
    "PROP_TESTS_INVARIANT_HAX",
    "UNIT_TESTS_INVARIANT_HAX",
]
