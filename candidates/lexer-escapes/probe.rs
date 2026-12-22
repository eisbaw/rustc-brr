// Appended to a separate copy of the exact source so stock rustc can
// exercise private functions. No exposure edits in either compiler input.
extern "C" {
    #[link_name = "SYMBOL_scan"]
    fn scan_native(chars: *mut u64, first: usize, out: *mut u64);
    #[link_name = "SYMBOL_single"]
    fn single_native(chars: *mut u64, unused: usize, out: *mut u64);
}

fn check(s: &str, mode: Mode, scan: bool) -> [u64; 3] {
    let mut chars = s.chars();
    let first = if scan { chars.next().unwrap() } else { '\0' };
    let tail = chars.as_str();
    let mut state = [tail.as_ptr() as u64, tail.len() as u64, mode as u64];
    let expected = if scan {
        scan_escape(first, &mut chars, mode)
    } else {
        unescape_char_or_byte(&mut chars, mode)
    };
    let expected = match expected {
        Ok(c) => [0, c as u64, 0],
        Err(e) => [1, e as u64, 0],
    };
    let mut result = [u64::MAX; 3];
    let f = if scan { scan_native } else { single_native };
    unsafe { f(state.as_mut_ptr(), first as usize, result.as_mut_ptr()) };
    assert_eq!(result, expected, "{:?} {:?} scan={}", s, mode, scan);
    let rest = chars.as_str();
    assert_eq!(
        state,
        [rest.as_ptr() as u64, rest.len() as u64, mode as u64],
        "{:?} {:?} scan={}",
        s,
        mode,
        scan
    );
    result
}
pub fn run() {
    let mut calls = 0;
    for s in [
        "",
        "a",
        "aλ",
        "π",
        "🦀!",
        "\n",
        "\t",
        "\r",
        "'",
        "\"",
        "\\",
        "\\x",
        "\\x0",
        "\\xFF",
        "\\x7f",
        "\\xfE!",
        "\\x0G",
        "\\xη4",
        r"\0",
        r"\n",
        r"\t",
        r"\r",
        r"\'",
        r"\\",
        r#"\""#,
        r"\e",
        r"\u",
        r"\u!",
        r"\u{}",
        r"\u{_}",
        r"\u{1",
        r"\u{1_2_3}",
        r"\u{aBcDe}",
        r"\u{0000000}",
        r"\u{10FFFF}",
        r"\u{110000}",
        r"\u{D7FF}",
        r"\u{D800}",
        r"\u{Dfff}",
        r"\u{e000}",
        r"\u{λ}",
        r"\u{0_0g}",
        r"\u{1f980}x",
        r"\u{FFFF_FF}",
        r"\u{0000}",
    ] {
        for mode in [Mode::Str, Mode::Char, Mode::Byte, Mode::ByteStr] {
            check(s, mode, false);
            calls += 1;
            if !s.is_empty() {
                check(s, mode, true);
                calls += 1;
            }
        }
    }
    let mapped = check(r"\n", Mode::Char, true);
    let surrogate = check(r"\u{D800}", Mode::Char, true);
    std::fs::write(
        "escape.report",
        format!("{} {} {}", calls + 2, mapped[1], surrogate[1]),
    )
    .unwrap();
}
