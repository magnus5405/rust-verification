// Generated and fixed by the Rust Property Test Writer subagent

mod tests {
    use proptest::prelude::*;
    use test158::*;

    proptest! {
        #[test]
        fn double_matches_wrapping_add(x in 0u8..=127u8) {
            // For safe inputs, double(x) = x + x (no overflow)
            prop_assert_eq!(double(x), x.wrapping_add(x));
        }

        #[test]
        fn double_addition_property(
            x in 0u8..=127u8,
            y in 0u8..=127u8,
        ) {
            // Restrict so that x + y <= 127 (no overflow in double)
            // If x + y overflows beyond 127, double panics.
            // We use wrapping_add on the RHS but guard with a precondition.
            let sum = x.wrapping_add(y);
            prop_assume!(sum <= 127);
            prop_assert_eq!(
                double(x).wrapping_add(double(y)),
                double(sum)
            );
        }

        #[test]
        fn double_produces_even_results(x in 0u8..=127u8) {
            // For safe inputs, 2*x is always even
            prop_assert_eq!(double(x) % 2, 0);
        }

        #[test]
        fn double_is_monotonic(
            x in 0u8..=126u8,
            y in 0u8..=126u8,
        ) {
            prop_assume!(x < y);
            // For safe inputs (both <= 127), double should be strictly increasing
            prop_assert!(double(x) < double(y));
        }
    }
}
