//! Small crate for fixed-size sliding-window statistics.

pub mod ring;
pub mod stats;

pub use ring::SlidingWindow;
pub use stats::{bounded_sum, mean_floor, min_max, weighted_score};

pub fn summarize(values: &[i32], weights: &[i32]) -> WindowSummary {
    let (min, max) = min_max(values).unwrap_or((0, 0));
    WindowSummary {
        count: values.len(),
        min,
        max,
        mean: mean_floor(values).unwrap_or(0),
        weighted_score: weighted_score(values, weights),
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct WindowSummary {
    pub count: usize,
    pub min: i32,
    pub max: i32,
    pub mean: i32,
    pub weighted_score: i32,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn summary_uses_shared_helpers() {
        let summary = summarize(&[3, 1, 8], &[2, 3, 4]);
        assert_eq!(summary.count, 3);
        assert_eq!(summary.min, 1);
        assert_eq!(summary.max, 8);
        assert_eq!(summary.mean, 4);
        assert_eq!(summary.weighted_score, 41);
    }
}
