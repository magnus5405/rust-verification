pub fn the_final_boss(mut x: u32, mut y: u32) -> u32 {
    let mut acc: u32 = 1;

    while y > 0 {
        if y % 2 == 1 {
            acc = acc * x; 
        }

        y = y / 2;

        if y > 0 {
            x = x * x; 
        }
    }

    acc
}