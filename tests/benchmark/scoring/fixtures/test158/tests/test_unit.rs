// Generated and fixed by the Rust Test Writer subagent.

use test158::*;

#[test]
fn test_double_basic_values() {
    // Basic correctness for small numbers
    assert_eq!(double(0), 0, "double(0) should be 0");
    assert_eq!(double(1), 2, "double(1) should be 2");
    assert_eq!(double(5), 10, "double(5) should be 10");
    assert_eq!(double(10), 20, "double(10) should be 20");
    assert_eq!(double(50), 100, "double(50) should be 100");
    assert_eq!(double(64), 128, "double(64) should be 128");
}

#[test]
fn test_double_boundary_safe() {
    // Largest safe input: 2 * 127 = 254, still in u8 range
    assert_eq!(double(127), 254, "double(127) should be 254");
}

#[test]
#[should_panic(expected = "attempt to multiply with overflow")]
fn test_double_overflow_128() {
    double(128);
}

#[test]
#[should_panic(expected = "attempt to multiply with overflow")]
fn test_double_overflow_129() {
    double(129);
}

#[test]
#[should_panic(expected = "attempt to multiply with overflow")]
fn test_double_overflow_255() {
    double(255);
}

#[test]
fn test_double_matches_shl() {
    // double is equivalent to left-shift by 1 for safe values (x <= 127)
    for x in 0u8..=127 {
        assert_eq!(double(x), x.wrapping_shl(1), "double({}) should equal wrapping_shl(1)", x);
    }
}

#[test]
fn test_double_twice_equals_quadruple() {
    // double(double(x)) = 4*x for values where neither call overflows
    // Need x <= 63 so that double(x) <= 126, and then double(126) = 252 fits.
    for x in 0u8..=63 {
        assert_eq!(
            double(double(x)),
            x.wrapping_mul(4),
            "double(double({})) should equal 4*{}", x, x
        );
    }
}
