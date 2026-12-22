// The wrapper prepends the locked crate's declarations and substitutes the
// checked entry and visibility. Only ABI conversion belongs on this side.
extern "C" {
    #[link_name = "GPU_ENTRY"]
    fn native_token(ptr: *const u8, len: usize, out: *mut u64);
}

#[no_mangle]
extern "C" fn gpu_xid_start(c: u32) -> u64 {
    unicode_xid::UnicodeXID::is_xid_start(char::from_u32(c).unwrap()) as u64
}

#[no_mangle]
extern "C" fn gpu_xid_continue(c: u32) -> u64 {
    unicode_xid::UnicodeXID::is_xid_continue(char::from_u32(c).unwrap()) as u64
}

fn decode_base(tag: u64) -> Base {
    match tag {
        0 => Base::Binary,
        1 => Base::Octal,
        2 => Base::Hexadecimal,
        3 => Base::Decimal,
        _ => panic!("invalid Base tag {}", tag),
    }
}

fn decode_literal(tag: u64, a: u64, b: u64, c: u64) -> LiteralKind {
    match tag {
        0 => Int { base: decode_base(a), empty_int: b != 0 },
        1 => Float { base: decode_base(a), empty_exponent: b != 0 },
        2 => Char { terminated: a != 0 },
        3 => Byte { terminated: a != 0 },
        4 => Str { terminated: a != 0 },
        5 => ByteStr { terminated: a != 0 },
        6 => RawStr { n_hashes: a as usize, started: b != 0, terminated: c != 0 },
        7 => RawByteStr { n_hashes: a as usize, started: b != 0, terminated: c != 0 },
        _ => panic!("invalid LiteralKind tag {}", tag),
    }
}

VISIBILITY fn first_token(input: &str) -> Token {
    assert!(!input.is_empty(), "native first_token needs nonempty input");
    let mut row = [0; 7];
    // The pinned AArch64 entry reads this UTF-8 slice and returns seven
    // aligned u64 slots. Neither pointer escapes the call.
    unsafe { native_token(input.as_ptr(), input.len(), row.as_mut_ptr()) };
    let [tag, payload, a, b, c, suffix, len] = row;
    let kind = match tag {
        0 => LineComment,
        1 => BlockComment { terminated: payload != 0 },
        2 => Whitespace,
        3 => Ident,
        4 => RawIdent,
        5 => Literal { kind: decode_literal(payload, a, b, c), suffix_start: suffix as usize },
        6 => Lifetime { starts_with_number: payload != 0 },
        7 => Semi,
        8 => Comma,
        9 => Dot,
        10 => OpenParen,
        11 => CloseParen,
        12 => OpenBrace,
        13 => CloseBrace,
        14 => OpenBracket,
        15 => CloseBracket,
        16 => At,
        17 => Pound,
        18 => Tilde,
        19 => Question,
        20 => Colon,
        21 => Dollar,
        22 => Eq,
        23 => Not,
        24 => Lt,
        25 => Gt,
        26 => Minus,
        27 => And,
        28 => Or,
        29 => Plus,
        30 => Star,
        31 => Slash,
        32 => Caret,
        33 => Percent,
        34 => Unknown,
        _ => panic!("invalid TokenKind tag {}", tag),
    };
    Token { kind, len: len as usize }
}
