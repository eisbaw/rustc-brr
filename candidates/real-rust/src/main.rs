use regex_syntax::{is_escapeable_character, is_meta_character, is_word_byte};
use rustc_lexer::is_whitespace;

fn check() {
    for ch in char::MIN..=char::MAX {
        let space = matches!(ch as u32, 9..=13 | 32 | 133 | 0x200e | 0x200f | 0x2028 | 0x2029);
        let escape = ch.is_ascii() && !ch.is_ascii_alphanumeric() && !matches!(ch, '<' | '>');
        assert_eq!(is_escapeable_character(ch), escape, "{ch:?}");
        assert_eq!(is_whitespace(ch), space, "{ch:?}");
        assert_eq!(is_meta_character(ch), r"\.+*?()|[]{}^$#&-~".contains(ch), "{ch:?}");
    }
    for byte in u8::MIN..=u8::MAX {
        assert_eq!(is_word_byte(byte), byte.is_ascii_alphanumeric() || byte == b'_', "{byte}");
    }
}

fn main() {
    let line = std::env::args().nth(1).expect("input text or --check");
    if line == "--check" {
        return check();
    }
    let spaces = line.chars().filter(|&ch| is_whitespace(ch)).count();
    let meta = line.chars().filter(|&ch| is_meta_character(ch)).count();
    let escape = line.chars().filter(|&ch| is_escapeable_character(ch)).count();
    let word = line.bytes().filter(|&b| is_word_byte(b)).count();
    println!("{spaces} {meta} {escape} {word}");
}
