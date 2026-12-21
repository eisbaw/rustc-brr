use std::io::{self, Read, Write};
use subject::unescape::*;

fn main() {
    if std::env::args().nth(1).as_deref() == Some("panic") {
        struct Guard;
        impl Drop for Guard {
            fn drop(&mut self) {
                println!("dropped");
            }
        }
        std::panic::set_hook(Box::new(|p| {
            let at = p.location().unwrap();
            println!(
                "{}:{}:{} {:?}",
                at.file(),
                at.line(),
                at.column(),
                p.payload().downcast_ref::<&str>()
            );
        }));
        let err = std::panic::catch_unwind(|| {
            let _guard = Guard;
            subject::first_token(std::hint::black_box(""))
        });
        assert!(err.is_err());
        println!("caught");
        return;
    }
    let mut data = Vec::new();
    io::stdin().read_to_end(&mut data).unwrap();
    let mut out = io::BufWriter::new(io::stdout().lock());
    let mut bytes = &data[..];
    while !bytes.is_empty() {
        let n = u32::from_le_bytes(bytes[..4].try_into().unwrap()) as usize;
        let s = std::str::from_utf8(&bytes[4..4 + n]).unwrap();
        bytes = &bytes[4 + n..];
        write!(out, "{s:?} {:?}", subject::strip_shebang(s)).unwrap();
        let mut length = 0;
        for token in subject::tokenize(s) {
            assert!(token.len > 0);
            length += token.len;
            assert!(s.is_char_boundary(length));
            write!(out, " {:?}/{}", token.kind, token.len).unwrap();
        }
        assert_eq!(length, s.len());
        write!(out, " | {:?} {:?} |", unescape_char(s), unescape_byte(s)).unwrap();
        unescape_str(s, &mut |r, c| write!(out, " {r:?}:{c:?}").unwrap());
        unescape_byte_str(s, &mut |r, c| write!(out, " {r:?}:{c:?}").unwrap());
        writeln!(out).unwrap();
    }
}
