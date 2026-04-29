pub fn cbrt(x: u8) -> u8 {
    let mut low: u8 = 0;
    let mut high: u8 = x;
    while low <= high {
        let mid = (low + high) / 2;
        let cube = mid * mid * mid; // panic: overflow
        if cube == x {
            return mid;
        } else if cube < x {
            low = mid + 1;
        } else {
            if mid == 0 {
                break;
            }
            high = mid - 1;
        }
    }
    high
}
