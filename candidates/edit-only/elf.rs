//! Reads 64-bit little-endian ELF files.
pub fn n(b: &[u8], at: usize, len: usize) -> Option<usize> { Some(b.get(at..at.checked_add(len)?)?.iter().rev().fold(0, |a, &x| a << 8 | x as usize)) }
pub fn text(b: &[u8], at: usize) -> Option<&str> { let s = b.get(at..)?; std::str::from_utf8(&s[..s.iter().position(|&c| c == 0)?]).ok() }
#[derive(Clone, Debug)]
pub struct Section { pub name: String, pub kind: usize, pub flags: usize, pub addr: usize, pub off: usize, pub size: usize, pub link: usize, pub info: usize, pub align: usize }
pub fn sections(b: &[u8]) -> Option<Vec<Section>> {
    if b.get(..6)? != b"\x7fELF\x02\x01" { return None; }
    let (at, count, names) = (n(b, 40, 8)?, n(b, 60, 2)?, n(b, 62, 2)?); let strings = n(b, at + names * 64 + 24, 8)?;
    (0..count).map(|i| { let h = at + i * 64; Some(Section { name: text(b, strings + n(b, h, 4)?)?.into(), kind: n(b, h + 4, 4)?, flags: n(b, h + 8, 8)?, addr: n(b, h + 16, 8)?, off: n(b, h + 24, 8)?, size: n(b, h + 32, 8)?, link: n(b, h + 40, 4)?, info: n(b, h + 44, 4)?, align: n(b, h + 48, 8)? }) }).collect()
}
/// An entry of the symbol table. `at` is where the entry is in the file.
pub struct Symbol<'a> { pub name: &'a str, pub at: usize, pub kind: usize, pub other: usize, pub section: usize, pub value: usize, pub size: usize }
impl Symbol<'_> {
    pub fn local(&self) -> bool { self.kind >> 4 == 0 }
    pub fn function(&self) -> bool { self.kind & 15 == 2 }
    pub fn defined(&self) -> bool { self.section != 0 }
}
pub fn symbols<'a>(b: &'a [u8], s: &[Section]) -> Option<Vec<Symbol<'a>>> {
    let t = s.iter().find(|s| s.kind == 2)?; let names = s.get(t.link)?.off;
    (t.off..t.off + t.size).step_by(24).map(|at| Some(Symbol { name: text(b, names + n(b, at, 4)?)?, at, kind: n(b, at + 4, 1)?, other: n(b, at + 5, 1)?, section: n(b, at + 6, 2)?, value: n(b, at + 8, 8)?, size: n(b, at + 16, 8)? })).collect()
}
/// Symbols other objects can refer to.
pub fn exported(b: &[u8]) -> Option<Vec<Symbol<'_>>> { Some(symbols(b, &sections(b)?)?.into_iter().filter(|y| !y.local() && y.defined()).collect()) }
/// Library search path of a linked file. Linker wrappers such as the Nix one add entries of their own.
pub fn runpath(b: &[u8]) -> Option<String> {
    let s = sections(b)?; let d = s.iter().find(|s| s.kind == 6)?; let entry = (d.off..d.off + d.size).step_by(16).find(|e| n(b, *e, 8) == Some(29))?; text(b, s.get(d.link)?.off + n(b, entry + 8, 8)?).map(String::from)
}
