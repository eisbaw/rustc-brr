// Feed a mutable callback through the private ABI and compare the entire
// ordered event stream to the unmodified Rust implementation.
type Event = [u64; 4];
type Entry = unsafe extern "C" fn(*const u64, usize, *mut u64);
extern "C" {
    #[link_name = "SYMBOL_0"]
    fn native_str(input: *const u64, unused: usize, out: *mut u64);
    #[link_name = "SYMBOL_1"]
    fn native_bytes(input: *const u64, unused: usize, out: *mut u64);
    #[link_name = "SYMBOL_2"]
    fn native_raw(input: *const u64, unused: usize, out: *mut u64);
    #[link_name = "SYMBOL_3"]
    fn native_raw_bytes(input: *const u64, unused: usize, out: *mut u64);
}

unsafe extern "C" fn collect(input: *const u64, _: usize, _: *mut u64) {
    let args = unsafe { std::slice::from_raw_parts(input, 5) };
    let events = unsafe { &mut *(args[0] as *mut Vec<Event>) };
    events.push([args[1], args[2], args[3], args[4]]);
}

fn check_strings() {
    let mut report = String::new();
    let entries: [Entry; 4] = [native_str, native_bytes, native_raw, native_raw_bytes];
    for (n, entry) in entries.iter().enumerate() {
        let mut calls = 0;
        let mut events = 0;
        let mut errors = 0;
        let mut after_space = 0;
        let mut carriage = 0;
        for s in [
            "",
            "a",
            "aßλ多🦀Z",
            "\0\n\t",
            "\r",
            "\r\n",
            "a\r\nb",
            "'\"",
            "\\",
            "\\\n",
            "\\\n X",
            "\\\n\t \r\nabc",
            "ab\\\n\tλ\\\n X",
            "a\\\n    ",
            "a\\\n\\\n🐟",
            "\\\n\u{a0}β",
            "\\\r\n",
            "λ\\n🦀",
            r"\0\n\r\t\'\\",
            r#"a\"b"#,
            r"\u{1F980}\x00",
            r"\u{0_0ff}",
            r"\u{D800}!",
            r"\u{110000}",
            r"\u{0000000}",
            r"\u{d7ff}a",
            r"\u{E000}",
            r"\u{}",
            r"\u{β}",
            r"\u",
            r"\x",
            r"\x0",
            r"\x7f\x80\xFF",
            r"\xAF\q\x1G",
            r"\xλ1",
            "\u{7f}\u{80}\u{7ff}\u{800}\u{ffff}\u{10000}\u{10ffff}",
        ] {
            let mut reference = Vec::<Event>::new();
            let mut append = |r: Range<usize>, v: Result<u64, EscapeError>| {
                let (tag, payload) = match v {
                    Ok(c) => (0, c),
                    Err(e) => (1, e as u64),
                };
                reference.push([r.start as u64, r.end as u64, tag, payload]);
            };
            match n {
                0 => unescape_str(s, &mut |r, v| append(r, v.map(|c| c as u64))),
                1 => unescape_byte_str(s, &mut |r, v| append(r, v.map(|c| c as u64))),
                2 => unescape_raw_str(s, &mut |r, v| append(r, v.map(|c| c as u64))),
                _ => unescape_raw_byte_str(s, &mut |r, v| append(r, v.map(|c| c as u64))),
            }
            let mut actual = Vec::<Event>::new();
            let mut input = [
                s.as_ptr() as u64,
                s.len() as u64,
                (&mut actual as *mut Vec<Event>) as u64,
                collect as *const () as u64,
            ];
            let before = input;
            let mut output = [u64::MAX; 4];
            unsafe { entry(input.as_mut_ptr(), 0, output.as_mut_ptr()) };
            assert_eq!(input, before);
            assert_eq!(output, [0, 0, 0, u64::MAX]);
            assert_eq!(actual, reference, "entry {} input {:?}", n, s);
            if n < 2 && s == "\\\n X" {
                after_space = actual[0][0];
            }
            if n >= 2 && s == "\r" {
                carriage = actual[0][3];
            }
            calls += 1;
            events += actual.len();
            errors += actual.iter().filter(|e| e[2] != 0).count();
        }
        report += &format!(
            "{} {} {} {} {} {}\n",
            n, calls, events, errors, after_space, carriage
        );
    }
    std::fs::write("strings.report", report).unwrap();
}
