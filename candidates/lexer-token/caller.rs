use std::hint::black_box;

// The private entry returns declaration ordinals and payloads in seven slots.
// TokenKind, nested tag or flag, three literal fields, suffix_start, byte length.
type Fields = [u64; 7];

#[cfg(pristine)]
fn token(s: &str) -> Fields {
    fields(rustc_lexer::first_token(s))
}

#[cfg(pristine)]
pub fn fields(t: rustc_lexer::Token) -> Fields {
    use rustc_lexer::{LiteralKind as L, TokenKind::*};
    let mut row = [0; 7];
    row[6] = t.len as u64;
    row[0] = match t.kind {
        LineComment => 0,
        BlockComment { terminated } => {
            row[1] = terminated as u64;
            1
        }
        Whitespace => 2,
        Ident => 3,
        RawIdent => 4,
        Literal { kind, suffix_start } => {
            row[5] = suffix_start as u64;
            row[1] = match kind {
                L::Int { base, empty_int } => {
                    row[2] = base as u64;
                    row[3] = empty_int as u64;
                    0
                }
                L::Float {
                    base,
                    empty_exponent,
                } => {
                    row[2] = base as u64;
                    row[3] = empty_exponent as u64;
                    1
                }
                L::Char { terminated } => {
                    row[2] = terminated as u64;
                    2
                }
                L::Byte { terminated } => {
                    row[2] = terminated as u64;
                    3
                }
                L::Str { terminated } => {
                    row[2] = terminated as u64;
                    4
                }
                L::ByteStr { terminated } => {
                    row[2] = terminated as u64;
                    5
                }
                L::RawStr {
                    n_hashes,
                    started,
                    terminated,
                } => {
                    row[2] = n_hashes as u64;
                    row[3] = started as u64;
                    row[4] = terminated as u64;
                    6
                }
                L::RawByteStr {
                    n_hashes,
                    started,
                    terminated,
                } => {
                    row[2] = n_hashes as u64;
                    row[3] = started as u64;
                    row[4] = terminated as u64;
                    7
                }
            };
            5
        }
        Lifetime { starts_with_number } => {
            row[1] = starts_with_number as u64;
            6
        }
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
    };
    row
}

#[cfg(not(pristine))]
extern "C" {
    fn gpu_first_token(ptr: *const u8, len: usize, out: *mut u64);
}

#[cfg(not(pristine))]
#[no_mangle]
extern "C" fn gpu_xid_start(c: u32) -> u64 {
    unicode_xid::UnicodeXID::is_xid_start(char::from_u32(c).unwrap()) as u64
}

#[cfg(not(pristine))]
#[no_mangle]
extern "C" fn gpu_xid_continue(c: u32) -> u64 {
    unicode_xid::UnicodeXID::is_xid_continue(char::from_u32(c).unwrap()) as u64
}

#[cfg(not(pristine))]
fn token(s: &str) -> Fields {
    let mut row = [0; 7];
    unsafe { gpu_first_token(s.as_ptr(), s.len(), row.as_mut_ptr()) };
    row
}

fn main() {
    let inputs = [
        "/",
        "//abc",
        "//\0x\n",
        "/* /* */x*/",
        "/* open",
        " \n\t\u{2028}",
        "Ω0 foo",
        "x\u{301}=",
        "r#raw ",
        "r#Ω0+",
        "r",
        "b",
        "foo42()",
        "a_b",
        "🦀",
        "\0",
        "123u32",
        "0b010_1",
        "0o77",
        "0xff",
        "0x",
        "0..2",
        "8.foo",
        "1.25e+2f32",
        "1e-",
        "0.",
        "1e20",
        "2.0e",
        "'x'",
        "'ω",
        "'9x",
        "'\\n'",
        "'\\\\",
        "b'x'u8",
        "\"中\\\"x\"",
        "\"a\0b",
        "b\"\\n\"s",
        "r##\"x\"##tag",
        "br#\"A\"#",
        "r#\"missing",
        "r###",
        "b'unterminated",
        "''",
        "'/",
        "br##",
        ";",
        ",",
        ".",
        "(",
        ")",
        "{",
        "}",
        "[",
        "]",
        "@",
        "#",
        "~",
        "?",
        ":",
        "$",
        "=",
        "!",
        "<",
        ">",
        "-",
        "&",
        "|",
        "+",
        "*",
        "^",
        "%",
    ];
    // Isolate corrupt sentinel cases so a failed EOF comparison cannot
    // prevent inspection of ordinary lookahead.
    if let Some(value) = std::env::args().nth(2) {
        println!("{:?}", token(black_box(&value)));
        return;
    }
    let n: u32 = std::env::args()
        .nth(1)
        .map(|s| s.parse().unwrap())
        .unwrap_or(1);
    let mut sum = 0u64;
    for _ in 0..n {
        for s in inputs {
            let row = token(black_box(s));
            if n == 1 {
                println!("{row:?}");
            }
            for field in row {
                sum = sum.wrapping_mul(257).wrapping_add(field);
            }
        }
    }
    if n > 1 {
        println!("{sum}");
    }
}
