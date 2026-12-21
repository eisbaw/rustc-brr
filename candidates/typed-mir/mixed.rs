#![no_std]

#[inline(never)]
fn bump(x: &mut u64, y: u64) {
    *x = *x * 17 + y;
}

pub fn escaped(x: u64, mut n: u64) -> u64 {
    let mut value = 5;
    let valid = 8u32 / 2 == 4;
    while n > 0 {
        bump(&mut value, x + n);
        if valid {
            value ^= n;
        } else {
            value = 0;
        }
        n -= 1;
    }
    value
}

pub fn wide(x: u32) -> u64 {
    let a = 0xfedcba989999eeee1111122223333444u128 ^ (x as u128);
    ((a << (x & 127)) != 0) as u64
}

pub fn div(x: u32, y: u32) -> u32 {
    x / 65521 + x % 37 + x / y
}
