pub fn array_hard_function(arr: &mut [i32]) -> i32{
    let mut a: usize = 0;
    let mut acc: i32 = 0;

    while a < arr.len() {
        let x = arr[a]; // index safety

        if x < 0 {
            let b = (-x) as usize; // overflow if x == i32 lower bound

            if b < arr.len() {
                acc = acc + arr[b]; // overflow
                arr[b] = arr[b] + x; // overflow
            }
        } else {
            let j = x as usize;

            if j < arr.len() {
                acc = acc + arr[j]; // overflow
                arr[a] = arr[a] - arr[j]; // overflow
            }
        }

        a = a + 1; // usize overflow think is possible
    }

    acc
}