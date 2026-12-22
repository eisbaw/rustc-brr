use rustc_lexer::{tokenize, unescape::unescape_str};

fn main() {
    // All eight source revisions have distinct observable stopping points.
    for n in 1..=12 {
        let input = "a ".repeat(6);
        let tokens: Vec<_> = tokenize(&input[..n]).map(|t| (t.kind, t.len)).collect();
        println!("{tokens:?}");
    }
    unescape_str("a\\nΩ", &mut |range, value| println!("{range:?} {value:?}"));
}
