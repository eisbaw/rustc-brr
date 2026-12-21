pub fn branch(mut x: u64, y: u64) -> u64 {
    let a = &mut x;
    if y > 0 {
        *a + y
    } else {
        let b = &mut x;
        *b
    }
}
