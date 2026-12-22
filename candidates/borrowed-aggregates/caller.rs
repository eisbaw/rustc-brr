// Compiled twice by pristine Rust. Only the oracle imports the original module.
#[cfg(pristine)]
mod subject {
    include!("cursor.rs");
    pub fn exercise(s: &str) {
        let mut c = Cursor::new(s);
        println!("{}", EOF_CHAR as u32);
        for _ in 0..s.chars().count() + 3 {
            let it = c.chars();
            print!("{} {} {} {}", c.prev() as u32, c.is_eof() as u8,
                   c.len_consumed(), it.as_str().len());
            for n in [0, 1, 2, 4, 17] {
                print!(" {}", c.nth_char(n) as u32);
            }
            println!(" {}", c.bump().map_or(0x110000, u32::from));
        }
    }
}

#[cfg(not(pristine))]
mod subject {
    #[repr(C)]
    struct Iter { ptr: *const u8, end: *const u8 }
    #[repr(C)]
    struct State { len: usize, iter: Iter }
    extern "C" {
        fn agg_new(p: *const u8, len: usize) -> State;
        fn agg_EOF_CHAR() -> u32;
        fn agg_prev(c: *const State) -> u32;
        fn agg_chars(c: *const State) -> Iter;
        fn agg_nth_char(c: *const State, n: usize) -> u32;
        fn agg_is_eof(c: *const State) -> u8;
        fn agg_len_consumed(c: *const State) -> usize;
        fn agg_bump(c: *mut State) -> u32;
    }
    pub fn exercise(s: &str) {
        let start = s.as_ptr() as usize;
        let end = start + s.len();
        // Keep the str alive across the C ABI and never construct references
        // from the iterator pointers produced by the candidate.
        unsafe {
            let mut c = agg_new(s.as_ptr(), s.len());
            assert_eq!(c.len, s.len());
            println!("{}", agg_EOF_CHAR());
            for expected in s.char_indices().map(|(i, _)| i).chain([s.len(); 3]) {
                let it = agg_chars(&c);
                assert_eq!((it.ptr as usize, it.end as usize), (start + expected, end));
                assert_eq!((c.iter.ptr, c.iter.end), (it.ptr, it.end));
                print!("{} {} {} {}", agg_prev(&c), agg_is_eof(&c),
                       agg_len_consumed(&c), end - it.ptr as usize);
                for n in [0, 1, 2, 4, 17] {
                    print!(" {}", agg_nth_char(&c, n));
                    assert_eq!((c.iter.ptr, c.iter.end), (it.ptr, it.end));
                }
                println!(" {}", agg_bump(&mut c));
            }
        }
    }
}

fn main() {
    for s in ["", "abc", "\0a\0", "é🦀中\0Z", "0123456789abcdefgh", "\u{7f}\u{80}\u{7ff}\u{800}\u{ffff}\u{10000}\u{10ffff}"] {
        subject::exercise(s);
    }
}
