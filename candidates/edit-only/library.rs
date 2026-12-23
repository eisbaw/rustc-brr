//! Puts new functions into a copy of a library archive (`.rlib`) instead of building it again.
//!
//! The old function's symbol becomes undefined in the object that held it, and the archive gets the new object as one more
//! member. Every linker then takes the new function. Anything unusual returns None, and the caller does a full build.
use crate::elf::{exported, text};
use std::{collections::HashMap, fs::File, os::unix::fs::FileExt};

fn big(b: &[u8], at: usize) -> Option<usize> { Some(b.get(at..at + 4)?.iter().fold(0, |a, &x| a << 8 | x as usize)) }
/// Name field, offset and size of each member.
fn members(b: &[u8]) -> Option<Vec<(&str, usize, usize)>> {
    if b.get(..8)? != b"!<arch>\n" { return None; } let (mut at, mut out) = (8usize, vec![]);
    while at + 60 <= b.len() { let field = |a: usize, l: usize| std::str::from_utf8(&b[at + a..at + a + l]).ok().map(str::trim_end); let size: usize = field(48, 10)?.parse().ok()?; out.push((field(0, 16)?, at + 60, size)); at = (at + 60 + size).next_multiple_of(2); }
    Some(out)
}

/// Where an archive defines each symbol.
pub struct Library { symbols: HashMap<String, Vec<usize>>, index: HashMap<String, usize>, size: usize }
impl Library {
    pub fn new(b: &[u8]) -> Option<Library> {
        let (mut symbols, mut index) = (HashMap::<String, Vec<usize>>::new(), HashMap::new());
        for (name, at, size) in members(b)? {
            let m = b.get(at..at + size)?;
            if name == "/" { let count = big(m, 0)?; let mut s = 4 + count * 4; for i in 0..count { let t = text(m, s)?; index.insert(t.to_string(), at + 4 + i * 4); s += t.len() + 1; } }
            else if name.starts_with("/SYM") { return None; }
            else if m.starts_with(b"\x7fELF") { for y in exported(m)? { symbols.entry(y.name.to_string()).or_default().push(at + y.at); } }
        }
        Some(Library { symbols, index, size: b.len() })
    }
    pub fn symbols(&self) -> Vec<String> { let mut v: Vec<String> = self.symbols.keys().cloned().collect(); v.sort(); v }
    /// Adds the object to a copy of the archive.
    pub fn apply(&self, o: &[u8], out: &File) -> Option<()> {
        let at = self.size.next_multiple_of(2); if at > u32::MAX as usize { return None; }
        // Anything but functions is the unwinder's personality pointer, which any object may hold.
        for y in exported(o)?.iter().filter(|y| y.function()) {
            for &old in self.symbols.get(y.name).into_iter().flatten() { out.write_all_at(&[0; 18], old as u64 + 6).ok()?; }
            if let Some(&i) = self.index.get(y.name) { out.write_all_at(&(at as u32).to_be_bytes(), i as u64).ok()?; }
        }
        let mut m = format!("{:<16}{:<12}{:<6}{:<6}{:<8}{:<10}`\n", "edit.o/", 0, 0, 0, 644, o.len()).into_bytes(); m.extend(o); if m.len() % 2 == 1 { m.push(b'\n'); }
        if at > self.size { out.write_all_at(b"\n", self.size as u64).ok()?; } out.write_all_at(&m, at as u64).ok()
    }
}
