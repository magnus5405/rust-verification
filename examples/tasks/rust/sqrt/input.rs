pub fn sqrt(x: u8) -> u8 {
    let mut low: u8 = 0;
    let mut high: u8 = x;
    while low <= high {
        let mid = (low + high) / 2; // panic
        let sq = mid * mid; // panic: overflow
        if sq == x {
            return mid;
        } else if sq < x {
            low = mid + 1; // panic
        } else {
            if mid == 0 {
                break;
            }
            high = mid - 1;
        }
    }
    high
}
