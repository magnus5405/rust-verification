"""Parts for the countdown / termination example."""

CODE_TERMINATION = """\
    pub fn countdown(mut n: u8) -> u8 {
    while n > 0 {
        n = n - 1;
    }
    n
}
"""

HAX_ANNOTAIONS_TERMINATION = """\
#[hax_lib::requires(n > 0)]
#[hax_lib::ensures(|res| res == 0)]
#[hax_lib::lean::proof_method::grind]
pub fn countdown(mut n: u8) -> u8 {
    while n != 0 {
        hax_lib::loop_decreases!(n);
        n = n - 1;
    }

    n
}
    """

IDEA_OF_HAX_COUNTDOWN = """\
Proof idea of countdown:
- The loop condition is `n > 0`. proves function cannot underflow
- On every iteration, the body updates `n` to `n - 1`.
- Therefore, as long as the loop continues, `n` strictly decreases.

- To prover termincation use `hax_lib::loop_decreases!(n)` to give `n` as the termination measure. This is required as we dont know if while loops termincate, and thus this as to be proven to be the cas.
- Since `n` has type `u8`, it is always non-negative and cannot decrease forever.
- So the loop must eventually terminate.

- For correctness, observe that the loop stops exactly when `n > 0` is false.
- Because `n` is unsigned, this means `n == 0` at loop exit.
- Therefore the returned result satisfies `res == 0`.
"""

UNIT_TESTS_COUNTDOWN = """\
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

PROP_TESTS_COUNTDOWN = """\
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

__all__ = [
    "CODE_TERMINATION",
    "HAX_ANNOTAIONS_TERMINATION",
    "IDEA_OF_HAX_COUNTDOWN",
    "UNIT_TESTS_COUNTDOWN",
    "PROP_TESTS_COUNTDOWN",
]
