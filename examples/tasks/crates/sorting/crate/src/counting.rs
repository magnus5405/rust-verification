pub fn counting_sort(arr: &mut Vec<u8>, get_key: fn(&u8) -> i32) {
    let max: usize = get_key(arr.iter().max_by_key(|a| get_key(a)).unwrap()) as usize;
    let min: usize = get_key(arr.iter().min_by_key(|a| get_key(a)).unwrap()) as usize;

    let mut prefix_sums = {
        let len = (max - min) + 1;
        let mut count_arr = Vec::with_capacity(len);
        count_arr.resize(len, 0);

        for value in arr.iter() {
            count_arr[get_key(value) as usize] += 1;
        }

        count_arr
            .into_iter()
            .scan(0, |state, x| {
                *state += x;
                Some(*state - x)
            })
            .collect::<Vec<usize>>()
    };

    for value in arr.clone() {
        let index = get_key(&value) as usize;
        arr[prefix_sums[index]] = value;
        prefix_sums[index] += 1;
    }
}