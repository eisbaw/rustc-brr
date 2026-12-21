pub fn overlap(mut x: u64, y: u64) -> u64 {
    let a = &mut x;
    let b = &mut x;
    *a = *a + y;
    *b = *b ^ y;
    x
}
