use rustc_lexer::unescape::{unescape_str, EscapeError};
use std::hint::black_box;
use std::ops::Range;
use unicode_xid::UnicodeXID;

type Callback = fn(Range<usize>, Result<char, EscapeError>);

fn emit(span: Range<usize>, result: Result<char, EscapeError>) {
    println!("{span:?} {result:?}");
}

fn main() {
    let token = rustc_lexer::first_token(black_box("Ω0 foo"));
    println!("{:?} {}", token.kind, token.len);
    println!("{} {}", black_box('Ω').is_xid_start(), black_box('\u{301}').is_xid_continue());

    // Force a concrete downstream function address even with inlining enabled.
    let decode: fn(&str, &mut Callback) = unescape_str::<Callback>;
    let mut callback: Callback = emit;
    black_box(decode)(black_box(r"Ω\x41\u{1f980}\q"), &mut callback);
}
