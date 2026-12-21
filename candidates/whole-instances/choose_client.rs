use std::io::Write;

fn main() {
    let mut out = Vec::new();
    for a in 0..=u16::MAX {
        let x = u64::from(a) * 0x1000100010001;
        let y = !x;
        for second in [false, true] {
            out.push(match subject::tagged(second, x as u8) {
                subject::Tagged::Empty => 7,
                subject::Tagged::Data(n) => n,
            });
            let v = if second { subject::Signed::Neg } else { subject::Signed::Zero };
            out.push(subject::sign(v) as u8);
            out.push(subject::byte(x as u8, y as u8, second));
            out.extend_from_slice(&subject::half(x as u16, y as u16, second).to_le_bytes());
            out.extend_from_slice(&subject::word(x, y, second).to_le_bytes());
        }
    }
    std::io::stdout().write_all(&out).unwrap();
}
