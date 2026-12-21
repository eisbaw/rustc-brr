fn main() {
    for x in (0..4096u32).map(|i| i.wrapping_mul(2654435761)).chain([0, 1, u32::MAX]) {
        let n = x as u64 % 23;
        let mut v = 5u64;
        for i in (1..=n).rev() {
            v = (v * 17 + x as u64 + i) ^ i;
        }
        assert_eq!(subject::escaped(x as u64, n), v);
        let y = (x ^ 0xabcd) | 1;
        assert_eq!(subject::div(x, y), x / 65521 + x % 37 + x / y);
        let a = 0xfedcba989999eeee1111122223333444u128 ^ x as u128;
        assert_eq!(subject::wide(x), ((a << (x & 127)) != 0) as u64);
    }
    assert!(std::panic::catch_unwind(|| subject::div(1, 0)).is_err());
    println!("4099 cases");
}
