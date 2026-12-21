use std::io::Write;

fn main() {
    let mut out = Vec::new();
    for a in 0..=u16::MAX {
        let b = u32::from(a) * 65537 ^ 0x11223344;
        for rev in [false, true] {
            out.push(subject::small(a as u8, (b >> 8) as u8, rev));
            out.extend_from_slice(&subject::large(a, b, rev).to_le_bytes());
        }
    }
    std::io::stdout().write_all(&out).unwrap();
}
