// The stock side calls the original Rust API. The device side exposes
// an explicit pair of integer registers across a private C ABI.
#[cfg(not(pristine))]
#[repr(C)]
struct Pair {
    value: u64,
    error: u64,
}

#[cfg(not(pristine))]
extern "C" {
    fn gpu_unescape_char(ptr: *const u8, len: usize) -> Pair;
}

#[cfg(pristine)]
fn evaluate(text: &str) -> (u64, u64) {
    match rustc_lexer::unescape::unescape_char(text) {
        Ok(c) => (c as u64, 0),
        Err((offset, error)) => (offset as u64, 1 + error as u64),
    }
}

#[cfg(not(pristine))]
fn evaluate(text: &str) -> (u64, u64) {
    let pair = unsafe { gpu_unescape_char(text.as_ptr(), text.len()) };
    (pair.value, pair.error)
}

fn main() {
    let inputs = [
        "",
        "a",
        "Ω",
        "🦀",
        "\0",
        "é🦀",
        "\u{10ffff}",
        "'",
        "\"",
        "\t",
        "\r",
        "\n",
        "\\",
        "\\n",
        "\\r",
        "\\t",
        "\\0",
        "\\\\",
        "\\'",
        "\\\"",
        "\\q",
        "\\x",
        "\\x0",
        "\\x4a",
        "\\x7f",
        "\\x80",
        "\\x4z",
        "\\xΩ",
        "\\x00!",
        "\\u",
        "\\u{",
        "\\u{}",
        "\\u{_0}",
        "\\u{1_z}",
        "\\u{1f980}",
        "\\u{10_FFFF}",
        "\\u{d800}",
        "\\u{110000}",
        "\\u{0000000}",
        "\\u{0}Ω",
    ];
    let n: u32 = std::env::args()
        .nth(1)
        .map(|s| s.parse().unwrap())
        .unwrap_or(1);
    let mut checksum = 0u64;
    for _ in 0..n {
        for s in inputs {
            let (value, error) = evaluate(std::hint::black_box(s));
            if n == 1 {
                println!("{value} {error}");
            }
            checksum = checksum.rotate_left(7) ^ (value << 8 | error);
        }
    }
    if n > 1 {
        println!("{checksum}");
    }
}
