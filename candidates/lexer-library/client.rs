// Compiled only after freezing the archive. Every call uses the public Rust API.
use rustc_lexer::unescape::{unescape_byte_str, unescape_str, Mode};
use rustc_lexer::{first_token, is_id_continue, is_id_start, is_whitespace, tokenize};
use std::hint::black_box;

#[inline(never)]
fn collect<const N: usize>(input: &str, seed: u64) -> [u64; N] {
    let mut slots = [seed; N];
    let mut i = 0;
    unescape_str(input, &mut |range, value| {
        let v = value.map_or_else(|e| 0x110000 + e as u64, |c| c as u64);
        slots[i % N] ^= v + (range.start as u64) * 65537;
        i += 1;
    });
    unescape_byte_str(input, &mut |range, value| {
        let v = value.map_or_else(|e| 256 + e as u64, u64::from);
        slots[i % N] ^= v + (range.end as u64) * 257;
        i += 1;
    });
    slots
}

fn main() {
    println!(
        "{:?}",
        collect::<11>(black_box("a\\nΩ\\xzf\\'"), black_box(772))
    );
    println!(
        "{:?}",
        collect::<7>(black_box("a\\nΩ\\xzf\\'"), black_box(125))
    );
    for c in ['a', 'Π', '0', '_', ' ', '\u{0301}'] {
        println!(
            "{:?}",
            (is_id_continue(c), is_id_start(c), is_whitespace(c))
        );
    }
    for m in [Mode::Str, Mode::Byte, Mode::Char, Mode::ByteStr] {
        println!("{m:?} {}", m.clone().is_bytes());
    }
    let input = black_box("let α = br###\"abc\"###; /* test */ 0x7f 1.0e3 'life \"xy\" 0o2");
    let first = first_token(input).kind;
    for t in tokenize(input) {
        let k = black_box(t.kind);
        println!(
            "{k:?} {k:#?} {k:x?} {k:X?} {:?} {:?} {}",
            black_box(&k).cmp(&first),
            k.partial_cmp(&first),
            first == k.clone()
        );
    }
}
