#![no_std]
pub fn decide(x: u64, n: u64) -> u64 {
    let factor = 13u64;
    let k = factor * 15;
    if k < 100 { return x; }
    let mut a = x;
    let mut b = n;
    while b > 0 {
        let saved = a;
        a = (a + k) ^ (saved >> 1);
        b -= 1;
    }
    let one = 1u128 << (x & 127);
    if one & 0x8000000000000001_8000000000000001u128 != 0 { a + 1 } else { a }
}
