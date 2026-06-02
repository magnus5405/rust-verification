fn partion(arr: &mut Vec<u8>, start: usize, end: usize, compare: fn(u8, u8) -> bool) -> i64 {
    let pivot = arr[end];

    let mut index = start;

    let mut i = start;

    while i < end {
        if compare(arr[i], pivot) {
            arr.swap(i, index);
            index += 1;
        }
        i += 1;
    }
    arr.swap(index, end);
    index as i64
}

fn quick_sort_rec(arr: &mut Vec<u8>, start: usize, end: usize, compare: fn(u8, u8) -> bool) {
    if start >= end {
        return;
    }
    let p = partion(arr, start, end, compare);

    quick_sort_rec(arr, start, if p != 0 { p - 1 } else { p } as usize, compare);
    quick_sort_rec(arr, (p + 1) as usize, end, compare);
}

pub fn quick_sort(arr: &mut Vec<u8>, compare: fn(u8, u8) -> bool) {
    let start: usize = 0;
    let end = arr.len() - 1;

    quick_sort_rec(arr, start, end, compare);
}