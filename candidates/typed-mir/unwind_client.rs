use std::cell::Cell;
use std::panic::{catch_unwind, AssertUnwindSafe};

struct Witness<'a>(&'a Cell<u32>);

impl Drop for Witness<'_> {
    fn drop(&mut self) {
        assert!(std::thread::panicking());
        self.0.set(self.0.get() + 1);
    }
}

fn main() {
    let count = Cell::new(0);
    let mut words = [3u16, 5, 6];
    for case in 0..2 {
        let panic = catch_unwind(AssertUnwindSafe(|| {
            let _drop = Witness(&count);
            if case == 0 {
                std::hint::black_box(subject::replace(&mut words, 4, 9));
            } else {
                std::hint::black_box(subject::split_len(&[1, 2], 3));
            }
        }));
        assert!(panic.is_err());
        assert_eq!(count.get(), case + 1);
        assert_eq!(words, [3, 5, 6]);
    }
    assert_eq!(subject::replace(&mut words, 1, 9), 5);
    assert_eq!(words, [3, 9, 6]);
    println!("caught bounds and split, {} drops", count.get());
}
