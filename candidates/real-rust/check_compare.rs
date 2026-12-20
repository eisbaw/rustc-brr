fn main() {
    for x in 0..=255 {
        assert_eq!(compare::eq(x), x == 3);
        assert_eq!(compare::ne(x), x != 255);
        assert_eq!(compare::ge(x), x >= 127);
    }
    let inputs = [0, 1, (1 << 63) - 1, 1 << 63, u64::MAX];
    for x in inputs {
        for y in inputs {
            assert_eq!(compare::classify(x, y), match x.cmp(&y) {
                std::cmp::Ordering::Equal => 11,
                std::cmp::Ordering::Greater => 13,
                std::cmp::Ordering::Less if x > 0 => 17,
                std::cmp::Ordering::Less => 23,
            });
        }
    }
}
