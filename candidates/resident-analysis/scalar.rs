pub fn select<T>(flag: bool, a: T, b: T) -> T {
    if flag {
        a
    } else {
        b
    }
}

pub fn mix(x: u32, y: u32) -> u32 {
    let v = move |z| z ^ y;
    select(x < y, v(x), x * 7 + y)
}

pub fn adjust(mut x: u64, y: u64) -> u64 {
    let a = &mut x;
    *a = *a + y;
    let b = &mut x;
    *b = *b ^ y;
    select(x > y, x, y)
}

pub fn window(x: u32) -> bool {
    (20 <= x && x < 42) || x == 50
}

pub fn bias(x: u64) -> u64 {
    let extra: u64 = 0x1234_5678_fedc_ba98;
    (x - 3) ^ extra
}
