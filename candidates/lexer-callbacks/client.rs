// Built separately against the pristine crate and against the native object.
type Event = [u64; 4]; // start, end, success value, one-based error or zero

#[cfg(pristine)]
pub mod library {
    use super::*;
    use rustc_lexer::unescape::*;
    use std::ops::Range;

    pub fn flags(i: u64) -> [u64; 3] {
        let m = [Mode::Char, Mode::Str, Mode::Byte, Mode::ByteStr][i as usize];
        [
            m.in_single_quotes() as u64,
            m.in_double_quotes() as u64,
            m.is_bytes() as u64,
        ]
    }

    pub fn shebang(s: &str) -> (u64, u64) {
        rustc_lexer::strip_shebang(s).map_or((0, 0), |i| (i as u64, 1))
    }

    pub fn scalar(s: &str, byte: bool) -> (u64, u64) {
        let v = if byte {
            unescape_byte(s).map(u32::from)
        } else {
            unescape_char(s).map(u32::from)
        };
        match v {
            Ok(x) => (u64::from(x), 0),
            Err((n, e)) => (n as u64, 1 + e as u64),
        }
    }

    fn event<T: Into<u32>>(r: Range<usize>, v: Result<T, EscapeError>) -> Event {
        let (value, error) = match v {
            Ok(x) => (u64::from(x.into()), 0),
            Err(e) => (0, 1 + e as u64),
        };
        [r.start as u64, r.end as u64, value, error]
    }

    pub fn stream<F: FnMut(Event)>(mode: usize, s: &str, f: &mut F) {
        match mode {
            0 => unescape_str(s, &mut |r, v| f(event(r, v))),
            1 => unescape_byte_str(s, &mut |r, v| f(event(r, v))),
            2 => unescape_raw_str(s, &mut |r, v| f(event(r, v))),
            3 => unescape_raw_byte_str(s, &mut |r, v| f(event(r, v))),
            _ => unreachable!(),
        }
    }
}

#[cfg(not(pristine))]
pub mod library {
    use super::*;
    use std::ffi::c_void;

    type Callback = unsafe extern "C-unwind" fn(*mut c_void, u64, u64, u64, u64);
    #[repr(C)]
    struct Pair(u64, u64);
    extern "C-unwind" {
        fn gpu_in_single_quotes(mode: u64, pad: u64) -> Pair;
        fn gpu_in_double_quotes(mode: u64, pad: u64) -> Pair;
        fn gpu_is_bytes(mode: u64, pad: u64) -> Pair;
        fn gpu_strip_shebang(p: *const u8, n: usize) -> Pair;
        fn gpu_unescape_char(p: *const u8, n: usize) -> Pair;
        fn gpu_unescape_byte(p: *const u8, n: usize) -> Pair;
        fn gpu_unescape_str(p: *const u8, n: usize, ctx: *mut c_void, cb: Callback);
        fn gpu_unescape_byte_str(p: *const u8, n: usize, ctx: *mut c_void, cb: Callback);
        fn gpu_unescape_raw_str(p: *const u8, n: usize, ctx: *mut c_void, cb: Callback);
        fn gpu_unescape_raw_byte_str(p: *const u8, n: usize, ctx: *mut c_void, cb: Callback);
    }

    pub fn flags(i: u64) -> [u64; 3] {
        unsafe {
            [
                gpu_in_single_quotes(i, 0).0,
                gpu_in_double_quotes(i, 0).0,
                gpu_is_bytes(i, 0).0,
            ]
        }
    }

    pub fn shebang(s: &str) -> (u64, u64) {
        let Pair(n, tag) = unsafe { gpu_strip_shebang(s.as_ptr(), s.len()) };
        assert!(tag <= 1);
        (if tag == 0 { 0 } else { n }, tag)
    }

    pub fn scalar(s: &str, byte: bool) -> (u64, u64) {
        let f = if byte {
            gpu_unescape_byte
        } else {
            gpu_unescape_char
        };
        let Pair(n, err) = unsafe { f(s.as_ptr(), s.len()) };
        (n, err)
    }

    unsafe extern "C-unwind" fn callback<F: FnMut(Event)>(
        ctx: *mut c_void,
        start: u64,
        end: u64,
        value: u64,
        error: u64,
    ) {
        // Only the active result field is defined by the private ABI.
        let f = &mut *ctx.cast::<F>();
        f([start, end, if error == 0 { value } else { 0 }, error]);
    }
    pub fn stream<F: FnMut(Event)>(mode: usize, s: &str, f: &mut F) {
        let run = [
            gpu_unescape_str,
            gpu_unescape_byte_str,
            gpu_unescape_raw_str,
            gpu_unescape_raw_byte_str,
        ][mode];
        // The worker borrows f synchronously and never retains its address.
        unsafe { run(s.as_ptr(), s.len(), (f as *mut F).cast(), callback::<F>) };
    }
}

pub fn main() {
    for mode in 0..4 {
        println!("[3,{mode},{:?}]", library::flags(mode));
    }
    let strings = [
        "",
        "a",
        "Ω",
        "𐐀",
        "éβ",
        "\0",
        "\u{10ffff}",
        "'",
        "\"",
        "\t",
        "\r",
        "\n",
        "\\",
        "\\n",
        "\\r",
        "\\t",
        "\\0",
        "\\\\",
        "\\'",
        "\\\"",
        "\\q",
        "\\x",
        "\\x0",
        "\\x4a",
        "\\x7f",
        "\\xff",
        "\\x4z",
        "\\xΩ",
        "\\x00!",
        "\\u",
        "\\u{",
        "\\u{}",
        "\\u{_0}",
        "\\u{1_z}",
        "\\u{1f980}",
        "\\u{10_FFFF}",
        "\\u{d800}",
        "\\u{110000}",
        "\\u{0000000}",
        "\\u{0}Ω",
        "a\\\n   \t\r\nΩ𐐀z",
        "a\\\n",
        "\\\n  \t",
        "\r\n",
        "a\\nb\\qα\\x41",
        "\\x00\\xffé\r\nz",
    ];
    for text in [
        "#!",
        "#!/",
        "#!/bin/sh\nmain",
        "#!𐐀\r\n!",
        "#![deny(warnings)]",
        "#",
        " #!",
        "x#!",
        "fn main() {}",
        "#! no newline",
    ] {
        let (len, present) = library::shebang(text);
        println!("[0,{len},{present}]");
    }
    for (i, s) in strings.iter().enumerate() {
        let (scalar, e) = library::scalar(s, false);
        let (byte, f) = library::scalar(s, true);
        println!("[1,{i},{scalar},{e},{byte},{f}]");
    }
    for mode in 0..4 {
        let mut events = Vec::new();
        let mut state = (0u64, 0u64);
        let mut ends = Vec::new();
        {
            let count = std::cell::Cell::new(0);
            // Different concrete callback types share neither captured state nor storage.
            let mut collect = |e| {
                events.push(e);
                count.set(events.len());
            };
            let mut fold = |e: Event| {
                state.0 += 1;
                for x in e {
                    state.1 = state.1.rotate_left(11).wrapping_add(x);
                }
            };
            for s in &strings {
                library::stream(mode, s, &mut collect);
                ends.push(count.get());
                library::stream(mode, s, &mut fold);
            }
        }
        assert_eq!(events.len() as u64, state.0);
        println!("[2,{mode},{},{},{events:?},{ends:?}]", state.0, state.1);
    }
}
