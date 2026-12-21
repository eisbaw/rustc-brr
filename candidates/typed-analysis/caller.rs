#[cfg(stock)]
mod cursor {
    include!(env!("CURSOR_RS"));

    pub(super) fn check(text: &str) -> (usize, bool, char, usize) {
        let cur = Cursor::new(text);
        (
            cur.len_consumed(),
            cur.is_eof(),
            cur.prev(),
            cur.chars().as_str().len(),
        )
    }
}

#[cfg(device)]
mod cursor {
    extern "C" {
        fn new(out: *mut usize, text: *const u8, len: usize);
        fn is_eof(view: *const usize) -> bool;
        fn len_consumed(view: *const usize) -> usize;
        fn prev(view: *const usize) -> u32;
        fn chars(out: *mut usize, view: *const usize);
    }

    pub(super) fn check(text: &str) -> (usize, bool, char, usize) {
        let mut cur = [usize::MAX; 3];
        let mut copy = [usize::MAX; 2];
        unsafe {
            new(cur.as_mut_ptr(), text.as_ptr(), text.len());
            assert_eq!(cur, [text.len(), text.as_ptr() as usize, text.len()]);
            chars(copy.as_mut_ptr(), cur.as_ptr());
            assert_eq!(copy, cur[1..]);
            let result = (
                len_consumed(cur.as_ptr()),
                is_eof(cur.as_ptr()),
                char::from_u32(prev(cur.as_ptr())).unwrap(),
                copy[1],
            );
            for offset in 0..=text.len() {
                if text.is_char_boundary(offset) {
                    cur[1] = text[offset..].as_ptr() as usize;
                    cur[2] = text.len() - offset;
                    assert_eq!(len_consumed(cur.as_ptr()), offset);
                    assert_eq!(is_eof(cur.as_ptr()), offset == text.len());
                    chars(copy.as_mut_ptr(), cur.as_ptr());
                    assert_eq!(copy, cur[1..]);
                }
            }
            result
        }
    }
}

#[cfg(stock)]
mod branch;
#[cfg(device)]
extern "C" {
    fn branch(x: u64, y: u64) -> u64;
}

fn main() {
    for x in [0, 1, u64::MAX] {
        for y in [0, 1, 123, u64::MAX] {
            #[cfg(stock)]
            let value = branch::branch(x, y);
            #[cfg(device)]
            let value = unsafe { branch(x, y) };
            assert_eq!(value, x.wrapping_add(y));
            println!("{value}");
        }
    }
    for s in ["", "abc", "\0ø文𐀀", "abc\t\n", &"Δ!".repeat(200)] {
        println!("{:?}", cursor::check(s));
    }
}
