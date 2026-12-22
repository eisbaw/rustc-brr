// Exercise the frozen archive's public generic API without per-token I/O.
use rustc_lexer::{
    first_token, tokenize,
    unescape::{unescape_byte_str, unescape_str},
};
use std::{hint::black_box, time::Instant};

#[inline(never)]
fn exercise(input: &str, escaped: &str, seed: usize) -> usize {
    let mut state = seed;
    let mut last = first_token(input).kind;
    for token in tokenize(input) {
        let k = black_box(token.kind);
        let ord = k.cmp(&last) as i8 as usize;
        state = state
            .rotate_left(5)
            .wrapping_mul(65537)
            .wrapping_add(token.len)
            ^ ord.rotate_left(8)
            ^ usize::from(k == last);
        last = k;
    }
    unescape_str(escaped, &mut |range, value| {
        state =
            state.rotate_left(7).wrapping_add(range.start) ^ value.map_or(0x110000, |v| v as usize);
    });
    unescape_byte_str(escaped, &mut |range, value| {
        state = state.rotate_left(3).wrapping_add(range.end) ^ value.map_or(256, usize::from);
    });
    state
}

fn main() {
    let input = "0x1 0o2 12.0e4 2e+ 3.14 0b0 0b1 0x 0xff b'a' 'a' let α = 0; /* hi */\u{2029}\u{202a} br##\"a\"## br#\"b\"#";
    let mut state = usize::from(rustc_lexer::is_whitespace(black_box('\u{2029}')));
    let start = Instant::now();
    for i in 0..8192 {
        state = exercise(
            black_box(input),
            black_box("a\\nΩ\\xzf\\'"),
            state.wrapping_mul(257).wrapping_add(i),
        );
    }
    let ns = start.elapsed().as_nanos();
    println!("{state} {ns}");
}
