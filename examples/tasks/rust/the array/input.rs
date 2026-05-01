pub fn array_hard_function(arr: &mut [i32]) -> i32{
    let mut a: usize = 0;
    let mut acc: i32 = 0;

    while a < arr.len() {
        let x = arr[a];

        if x < 0 {
            let b = (-x) as usize; 

            if b < arr.len() {
                acc = acc + arr[b]; 
                arr[b] = arr[b] + x; 
            }
        } else {
            let j = x as usize;

            if j < arr.len() {
                acc = acc + arr[j]; w
                arr[a] = arr[a] - arr[j]; 
            }
        }

        a = a + 1; 
    }

    acc
}