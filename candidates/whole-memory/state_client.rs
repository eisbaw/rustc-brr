use subject::{replace, split_len, swap_at, update, State};

fn main() {
    let mut state = State {
        count: 11,
        total: 65536,
        tag: 0,
    };
    match std::env::args().nth(1).as_deref() {
        Some("bounds") => {
            replace(&mut [3, 5, 6], 4, 9);
        }
        Some("split") => {
            std::hint::black_box(split_len(&[1, 2], 3));
        }
        _ => {
            let mut data = [1u32, 5, 11, 42, 97];
            let mut expected = data;
            let mut total = 65536;
            for k in 0..100 {
                for (i, n) in expected.iter_mut().enumerate() {
                    *n += i as u32;
                    total += u64::from(*n);
                }
                let index = k % data.len();
                let result = update(&mut state, &mut data, index);
                assert_eq!(state.tag, 49);
                assert_eq!(state.count, 11 + (k as u16 + 1) * 5);
                assert_eq!(state.total, total);
                assert_eq!(result, (total as u32, expected[index] + 1));
                assert_eq!(data, expected);
                unsafe { swap_at(data.as_mut_ptr(), index) };
                expected.swap(0, index);
                assert_eq!(data, expected);
            }
            let mut half = [0, 1, 2, 3, 4];
            assert_eq!(replace(&mut half, 2, 0xabcdefu32 as u16), 2);
            assert_eq!(half, [0, 1, 0xcdef, 3, 4]);
            assert_eq!(split_len(&[0, 1, 2], 2), 1);
            println!("{data:?} {total}");
        }
    }
}
