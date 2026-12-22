fn main() {
    // All Unicode scalar values, reporting each accepted character.
    for c in (0..=0x10ffff).filter_map(char::from_u32) {
        if rustc_lexer::is_whitespace(c) {
            println!("{}", c as u32);
        }
    }
}
