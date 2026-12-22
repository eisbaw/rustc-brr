include!("src/lib.rs");
// BRIDGE
// ITERATOR
mod native {
    extern "C" {
        #[link_name = "SYMBOL_first_token"]
        pub fn first(input: *const u64, unused: usize, output: *mut u64);
        #[link_name = "SYMBOL_advance_token"]
        pub fn advance(input: *mut u64, unused: usize, output: *mut u64);
    }
}

// Encode stock Rust values independently of the compiler's type tables.
const WORDS: usize = if cfg!(source_iterator) { 8 } else { 7 };
fn packed(t: Token) -> [u64; WORDS] {
    let mut v = Vec::<u64>::new();
    match t.kind {
        BlockComment { terminated } => v.extend([1, terminated as u64]),
        Lifetime { starts_with_number } => v.extend([6, starts_with_number as u64]),
        Literal { kind, suffix_start } => {
            v.push(5);
            match kind {
                Int { base, empty_int } => v.extend([0, base as u64, empty_int as u64]),
                Float {
                    base,
                    empty_exponent,
                } => v.extend([1, base as u64, empty_exponent as u64]),
                Char { terminated } => v.extend([2, terminated as u64]),
                Byte { terminated } => v.extend([3, terminated as u64]),
                Str { terminated } => v.extend([4, terminated as u64]),
                ByteStr { terminated } => v.extend([5, terminated as u64]),
                RawStr {
                    n_hashes,
                    started,
                    terminated,
                } => v.extend([6, n_hashes as u64, started as u64, terminated as u64]),
                RawByteStr {
                    n_hashes,
                    started,
                    terminated,
                } => v.extend([7, n_hashes as u64, started as u64, terminated as u64]),
            }
            v.push(suffix_start as u64);
        }
        k => v.push(match k {
            LineComment => 0,
            Whitespace => 2,
            Ident => 3,
            RawIdent => 4,
            Semi => 7,
            Comma => 8,
            Dot => 9,
            OpenParen => 10,
            CloseParen => 11,
            OpenBrace => 12,
            CloseBrace => 13,
            OpenBracket => 14,
            CloseBracket => 15,
            At => 16,
            Pound => 17,
            Tilde => 18,
            Question => 19,
            Colon => 20,
            Dollar => 21,
            Eq => 22,
            Not => 23,
            Lt => 24,
            Gt => 25,
            Minus => 26,
            And => 27,
            Or => 28,
            Plus => 29,
            Star => 30,
            Slash => 31,
            Caret => 32,
            Percent => 33,
            Unknown => 34,
            _ => unreachable!(),
        }),
    }
    v.push(t.len as u64);
    let mut a = [0; WORDS];
    a[..v.len()].copy_from_slice(&v);
    #[cfg(source_iterator)]
    {
        a[7] = v.len() as u64;
    }
    a
}
fn check(name: &str, inputs: &[&str]) {
    let mut tokens = 0;
    let mut counts = [0usize; 35];
    for &mut_s in inputs {
        let mut s = mut_s;
        while !s.is_empty() {
            let stock = first_token(s);
            assert!(stock.len > 0);
            let tail = &s[stock.len..];
            let expected = packed(stock);
            let len = s.len() as u64;
            let input = [s.as_ptr() as u64, len];
            let mut cursor = [input[0], len, len];
            let mut first = [u64::MAX; WORDS];
            let mut advance = first;
            unsafe {
                native::first(input.as_ptr(), 0, first.as_mut_ptr());
                native::advance(cursor.as_mut_ptr(), 0, advance.as_mut_ptr());
            }
            assert_eq!(advance, expected, "advance {:.70?}", s);
            assert_eq!(first, expected, "first {:.70?}", s);
            assert_eq!(cursor, [tail.as_ptr() as u64, tail.len() as u64, len]);
            counts[first[0] as usize] += 1;
            tokens += 1;
            s = tail;
        }
    }
    println!("{} {} {:?}", name, tokens, counts);
}
fn main() {
    #[cfg(extra_probe)]
    extra_probe::run();
    #[cfg(source_iterator)]
    iter_check();
    check("punctuation", &[";,.(){}[]@#~?:$=!<>-&|+*/^%🦀"]);
    check(
        "numbers",
        &[
            "123456789 0xff 0x 0b10 0o7 3.14e-2f32 12.foo() 0..2 1e+ 0.1e 0b_",
            "1.789.0123 789_9 78e+90",
        ],
    );
    check(
        "literals",
        &[
            "r#δ br##\"中\"##suffix r#\"ab\"# b'x' 'π' 'life '9x b\"abc\" \"λ\"xx",
            r#"r##"oops"#,
            "'",
            "r##",
            "b'",
            "\"\\\"",
            "'\\n'",
        ],
    );
    check(
        "comments",
        &["//x\0y\n /* a /* β */ */ r#x /*", "\u{200e}ß\0λ"],
    );
    check(
        "source",
        &[
            include_str!("src/lib.rs"),
            include_str!("src/cursor.rs"),
            include_str!("src/unescape.rs"),
        ],
    );
}
