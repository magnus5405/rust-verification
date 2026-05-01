pub fn ecludian_distance((x1, y1): (u8, u8), (x2, y2): (u8, u8)) -> u8 {
    let dx = x2 - x1; // underflow
    let dy = y2 - y1; // underflow
    dx * dx + dy * dy // overflow
}
