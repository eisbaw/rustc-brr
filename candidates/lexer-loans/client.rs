use rustc_lexer::unescape::unescape_char;

fn main() {
    for s in ["a", "\u{10437}", "aß", "ab中", "xyzq", "\\x61", "\\t", "ß\\t", "aa\\u{AF}", "\\n\\"] {
        println!("{:?}", unescape_char(s));
    }
}
