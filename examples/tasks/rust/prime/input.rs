//wil panic on large primes, overflow etc 4294967291
pub fn prime(n: u32) -> bool {
    if n < 2 {
        return false;
    }
    if n == 2 {
        return true;
    }
    if n % 2 == 0 {
        return false;
    }

    let mut d: u32 = 3;

    while d * d <= n {
        if n % d == 0 {
            return false;
        }

        d += 2;
    }

    true
}