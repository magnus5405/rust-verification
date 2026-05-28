pub trait AverageArray {
    fn average(&self) -> u32;
}

impl<const N: usize> AverageArray for [u32; N] {
    fn average(&self) -> u32 {
        let mut sum = 0;

        for i in 0..N {
            sum += self[i];
        }

        sum / (N as u32)
    }
}
