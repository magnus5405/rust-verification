pub fn merge_sort(arr: &mut Vec<u8>, compare: fn(u8, u8) -> bool) {
    let begin: usize = 0;
    let end: usize = arr.len() - 1;
    mergesort(arr, begin, end, compare);
}

fn mergesort(arr: &mut Vec<u8>, begin: usize, end: usize, compare: fn(u8, u8) -> bool) {
    if begin < end {
        let middle: usize = (end + begin) / 2;

        mergesort(arr, begin, middle, compare);
        mergesort(arr, middle + 1, end, compare);
        merge(arr, begin, middle, end, compare);
    }
}

fn merge(arr: &mut Vec<u8>, begin: usize, middle: usize, end: usize, compare: fn(u8, u8) -> bool) {
    let mut init1 = begin;
    let mut init2 = middle + 1;

    let mut aux_arr = Vec::<u8>::new();

    while init1 <= middle && init2 <= end {
        if compare(arr[init1], arr[init2]) {
            aux_arr.push(arr[init1]);
            init1 += 1;
        } else {
            aux_arr.push(arr[init2]);
            init2 += 1;
        }
    }

    while init1 <= middle {
        aux_arr.push(arr[init1]);
        init1 += 1;
    }

    while init2 <= end {
        aux_arr.push(arr[init2]);
        init2 += 1;
    }

    for pos in begin..=end {
        arr[pos] = aux_arr[pos - begin];
    }
}