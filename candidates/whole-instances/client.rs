use std::io::Write;
use subject::UnicodeXID;

fn main() {
    let mut out = Vec::new();
    for c in char::MIN..=char::MAX {
        out.push(UnicodeXID::is_xid_start(c) as u8 | (UnicodeXID::is_xid_continue(c) as u8) << 1);
    }
    std::io::stdout().write_all(&out).unwrap();
}
