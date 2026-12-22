include!("src/lib.rs");

// BRIDGE
mod native {
    extern "C" {
        // DECLARATIONS
    }
}
type Slot = [u64; 3];
type Operation = unsafe extern "C" fn(*mut u64, usize, *mut u64);

fn check(name: &str, operation: Operation, oracle: fn(&mut Cursor<'_>) -> Slot) {
    for s in [
        "",
        "/",
        "/head\nrest",
        "/a\0b\n",
        "**/tail",
        "*a/*中*/b*/!",
        "*unterminated",
        "*/*/",
        " a",
        "\n\t \r!",
        "\u{200e}ß",
        "9",
        "01234_56789...",
        "__",
        "___π",
        "abc",
        "#λ_2!",
        "ßα!",
        "_abcdef_ABCDEF_",
        "+",
        "-4!",
        "+_1.",
        "🦀",
        "λ'",
        "''",
        "'/",
        "\\'a'",
        "'x",
        "a/b",
        "\n!",
        "\n'",
        "\\\"",
        "\\\"rest\"!",
        "abc\0\n",
        "π\0λ\"tail",
        "\\\\\"a",
        "123_9",
        "789",
        "45_!",
    ] {
        let mut cursor = Cursor::new(s);
        let expected = oracle(&mut cursor);
        let consumed = cursor.len_consumed();
        let mut input = [s.as_ptr() as u64, s.len() as u64, s.len() as u64];
        let mut output = [u64::MAX; 3];
        unsafe {
            operation(input.as_mut_ptr(), 0, output.as_mut_ptr());
        }
        let tail = &s[consumed..];
        assert_eq!(
            input,
            [tail.as_ptr() as u64, tail.len() as u64, s.len() as u64],
            "{} {:?}",
            name,
            s
        );
        assert_eq!(output, expected, "{} {:?}", name, s);
        println!("{} {:?} {} {:?}", name, s, consumed, output);
    }
}
fn kind(k: TokenKind) -> Slot {
    match k {
        LineComment => [0, 0, 0],
        BlockComment { terminated } => [1, terminated as u64, 0],
        Whitespace => [2, 0, 0],
        Ident => [3, 0, 0],
        RawIdent => [4, 0, 0],
        other => panic!("unexpected {:?}", other),
    }
}
fn main() {
    // CHECKS
}
