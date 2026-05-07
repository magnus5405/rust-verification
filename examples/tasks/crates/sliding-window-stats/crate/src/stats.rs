pub fn bounded_sum(values: &[i32], limit: i32) -> i32 {
    let mut total = 0;
    for value in values {
        let next = total + *value;
        if next > limit {
            return limit;
        }
        if next < -limit {
            return -limit;
        }
        total = next;
    }
    total
}

pub fn mean_floor(values: &[i32]) -> Option<i32> {
    if values.is_empty() {
        return None;
    }
    Some(bounded_sum(values, i32::MAX) / values.len() as i32)
}

pub fn min_max(values: &[i32]) -> Option<(i32, i32)> {
    if values.is_empty() {
        return None;
    }

    let mut min = values[0];
    let mut max = values[0];
    for value in &values[1..] {
        if *value < min {
            min = *value;
        }
        if *value > max {
            max = *value;
        }
    }
    Some((min, max))
}

pub fn weighted_score(values: &[i32], weights: &[i32]) -> i32 {
    let mut total = 0;
    let mut index = 0;
    while index < values.len() && index < weights.len() {
        total += values[index] * weights[index];
        index += 1;
    }
    total
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn stats_cover_empty_and_non_empty_inputs() {
        assert_eq!(mean_floor(&[]), None);
        assert_eq!(min_max(&[4, -2, 7, 1]), Some((-2, 7)));
        assert_eq!(weighted_score(&[2, 3, 5], &[7, 11]), 47);
    }
}
