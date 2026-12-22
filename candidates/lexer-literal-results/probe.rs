// The compiler stores the Rust Result in three private ABI words.
// The oracle below calls the original Rust APIs through stock rustc.
extern "C" {
    #[link_name = "SYMBOL_char"]
    fn native_char(input: *const u64, unused: usize, out: *mut u64);
    #[link_name = "SYMBOL_byte"]
    fn native_byte(input: *const u64, unused: usize, out: *mut u64);
}

fn check_literals() {
    let mut calls = 0;
    let mut offsets = [u64::MAX; 2];
    for s in [
        "",
        "a",
        "ab",
        "abc",
        "\0",
        "é",
        "πЖ",
        "🦀",
        "🦀!",
        "a🦀",
        "\r",
        "\n",
        "'",
        "\"",
        "\\",
        r"\\",
        r"\n",
        r"\t",
        r"\x",
        r"\x0",
        r"\x7F",
        r"\xAB1",
        r"\xFF",
        r"\x80",
        r"\x0G",
        r"\xη4",
        r"\u",
        r"\u{}",
        r"\u{41}",
        r"\u{_}",
        r"\u{D800}",
        r"\u{110000}",
        r"\u{1f980}",
        r"\u{1F980}!",
        r"\u{0000041}",
        r"\q",
        r"\0",
    ] {
        for (i, f) in [native_char, native_byte].iter().enumerate() {
            let expected = if i == 0 {
                unescape_char(s).map(|c| c as u64)
            } else {
                unescape_byte(s).map(|b| b as u64)
            };
            let expected = match expected {
                Ok(value) => [0, value, 0],
                Err((pos, err)) => [1, pos as u64, err as u64],
            };
            let mut input = [s.as_ptr() as u64, s.len() as u64];
            let before = input;
            let mut result = [u64::MAX; 4];
            unsafe { f(input.as_mut_ptr(), 0, result.as_mut_ptr()) };
            assert_eq!(input, before);
            assert_eq!(result[3], u64::MAX);
            assert_eq!(&result[..3], &expected, "input {:?}, entry {}", s, i);
            if s.is_empty() {
                assert_eq!(result[0], 1);
                offsets[i] = result[1];
            }
            calls += 1;
        }
    }
    std::fs::write(
        "literal.report",
        format!("{} {} {}", calls, offsets[0], offsets[1]),
    )
    .unwrap();
}
