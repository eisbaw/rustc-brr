//! Puts new functions into free space of an already linked AArch64 program instead of linking it again.
//!
//! `room()` is an object that only reserves space. A program linked with it once is the template. Each edit is written into
//! a fresh copy of the template, and the old function gets a jump to the new one. Anything unusual returns None, and the
//! caller links as before.
use crate::elf::{Section, n, sections, symbols, text};
use std::{collections::{HashMap, HashSet}, fs::File, os::unix::fs::FileExt};

const AARCH64: Option<usize> = Some(183);

const MARK: &[u8; 16] = b"edit-only room\x01\x02";
const TEXT: usize = 1 << 20; const DATA: usize = 256 << 10; const RELRO: usize = 64 << 10; const POINTERS: usize = RELRO / 8 - 2;
const NAMES: usize = 512; const NAME_BYTES: usize = 128 << 10;
const FRAMES: usize = 1024; const FRAME: usize = 96;
/// Name and size of the reserved part of each debug section.
const DEBUG: [(&str, usize); 8] = [(".debug_info", 1 << 20), (".debug_abbrev", 32 << 10), (".debug_line", 256 << 10), (".debug_str", 1 << 20), (".debug_ranges", 256 << 10), (".debug_loc", 64 << 10), (".debug_aranges", 32 << 10), (".debug_rnglists", 0)];
/// An abbreviation table with one entry: a compile unit without children or attributes.
const ABBREV: [u8; 6] = [1, 0x11, 0, 0, 0, 0];

fn up(x: usize, a: usize) -> usize { x.next_multiple_of(a.max(1)) }

/// The object that reserves space.
pub fn room() -> Vec<u8> {
    let marked = |size: usize| { let mut v = MARK.to_vec(); v.resize(size, 0); v };
    let mut parts: Vec<(&str, usize, usize, Vec<u8>, usize)> = vec![("", 0, 0, vec![], 0), (".text.edit_room", 1, 6 | 0x200000, marked(TEXT), 64), (".rodata.edit_room", 1, 2 | 0x200000, marked(DATA), 64), (".data.rel.ro.edit_room", 1, 3 | 0x200000, marked(RELRO), 64)];
    let mut rela = HashMap::<usize, Vec<u8>>::new(); let mut add = |to: usize, at: usize, sym: usize, kind: usize, plus: usize| { let r = rela.entry(to).or_default(); for x in [at, sym << 32 | kind, plus] { r.extend((x as u64).to_le_bytes()); } };
    for i in 0..POINTERS { add(3, 16 + i * 8, 3, 257, 0); }
    // One record per four bytes of the reserved code, so that the lookup table gets as many entries.
    let mut eh = cie(); let first = eh.len();
    for i in 0..FRAMES { let at = first + i * FRAME; eh.extend(((FRAME - 4) as u32).to_le_bytes()); eh.extend(((at + 4) as u32).to_le_bytes()); eh.extend([0; 4]); eh.extend(4u32.to_le_bytes()); eh.resize(at + FRAME, 0); add(4, at + 8, 1, 261, 4 * i); }
    parts.push((".eh_frame", 1, 2, eh, 8));
    for (name, size) in DEBUG.into_iter().filter(|d| d.1 > 0) { let mut v = marked(size); match name {
        ".debug_info" => v = unit(size, 16), ".debug_abbrev" => v[16..22].copy_from_slice(&ABBREV), ".debug_aranges" => v = ranges(size), ".debug_str" => { v = vec![b'x'; size]; v[..16].copy_from_slice(MARK); v[size - 1] = 0; } _ => {} }
        if name == ".debug_info" { add(parts.len(), 6, 6, 258, 16); }
        parts.push((name, 1, if name == ".debug_str" { 0x30 } else { 0 }, v, 1)); }
    let real = parts.len(); let mut syms = vec![0; 24]; for i in 1..real { syms.extend(0u32.to_le_bytes()); syms.extend([3, 0]); syms.extend((i as u16).to_le_bytes()); syms.extend([0; 16]); }
    let mut names = vec![0u8]; names.extend(MARK); names.resize(NAME_BYTES, b'x'); names.push(0); let slot = names.len(); names.extend(b"edit_only_free\0");
    for i in 0..=NAMES { syms.extend((if i == 0 { 1 } else { slot } as u32).to_le_bytes()); syms.extend([2, 0, 1, 0]); syms.extend([0; 16]); } let locals = real + NAMES + 1;
    parts.push((".note.GNU-stack", 1, 0, vec![], 1)); let table = parts.len(); parts.push((".symtab", 2, 0, syms, 8)); parts.push((".strtab", 3, 0, names, 1));
    let names: Vec<(usize, String)> = (1..real).filter(|i| rela.contains_key(i)).map(|i| (i, format!(".rela{}", parts[i].0))).collect();
    let mut all: Vec<(String, usize, usize, Vec<u8>, usize, usize, usize, usize)> = parts.into_iter().map(|p| (p.0.to_string(), p.1, p.2, p.3, p.4, 0, 0, if p.0 == ".debug_str" { 1 } else { 0 })).collect();
    all[table].5 = table + 1; all[table].6 = locals; all[table].7 = 24;
    for (i, name) in names { all.push((name, 4, 0x40, rela.remove(&i).unwrap(), 8, table, i, 24)); }
    all.push((".shstrtab".into(), 3, 0, vec![], 1, 0, 0, 0)); let mut strings = vec![]; let at: Vec<usize> = all.iter().map(|s| { let a = strings.len(); strings.extend(s.0.as_bytes()); strings.push(0); a }).collect(); all.last_mut().unwrap().3 = strings;
    let mut out = vec![0; 64]; let mut heads: Vec<u8> = vec![];
    for (s, name) in all.iter().zip(at) { out.resize(up(out.len(), s.4.max(8)), 0); let off = if s.1 == 0 { 0 } else { out.len() }; out.extend(&s.3);
        for (x, w) in [(name, 4), (s.1, 4), (s.2, 8), (0, 8), (off, 8), (s.3.len(), 8), (s.5, 4), (s.6, 4), (s.4, 8), (s.7, 8)] { heads.extend(&(x as u64).to_le_bytes()[..w]); } }
    out.resize(up(out.len(), 8), 0); let shoff = out.len(); out.extend(heads); out[..7].copy_from_slice(b"\x7fELF\x02\x01\x01");
    for (at, x, w) in [(16, 1, 2), (18, 183, 2), (20, 1, 4), (40, shoff, 8), (52, 64, 2), (58, 64, 2), (60, all.len(), 2), (62, all.len() - 1, 2)] { out[at..at + w].copy_from_slice(&(x as u64).to_le_bytes()[..w]); }
    out
}
fn cie() -> Vec<u8> { let mut v = vec![20, 0, 0, 0, 0, 0, 0, 0, 1, b'z', b'R', 0, 1, 0x78, 30, 1, 0x1b, 0x0c, 31, 0]; v.resize(24, 0); v }
/// A compile unit of exactly this size that says nothing.
fn unit(size: usize, abbrev: usize) -> Vec<u8> { let mut v = ((size - 4) as u32).to_le_bytes().to_vec(); v.extend([4, 0]); v.extend((abbrev as u32).to_le_bytes()); v.extend([8, 1]); v.resize(size, 0); v }
/// An address table of exactly this size without entries.
fn ranges(size: usize) -> Vec<u8> { let mut v = ((size - 4) as u32).to_le_bytes().to_vec(); v.extend([2, 0, 0, 0, 0, 0, 8, 0]); v.resize(size, 0); v }

#[derive(Clone, Copy, Default)]
struct Part { addr: usize, off: usize, size: usize }
#[derive(Clone, Copy)]
struct Place { addr: usize, size: usize, entry: usize, sure: bool, alone: bool }
/// What the objects so far put into each reserved part, and what else has to be written.
struct Work { used: [usize; 4], region: Vec<Vec<u8>>, pointers: Vec<(usize, i64)>, targets: HashMap<usize, usize>, writes: Vec<(usize, Vec<u8>)>, names: Vec<u8>, slot: usize }
/// A program with free space, and where things are in it.
pub struct Template { text: Part, data: Part, relro: Part, rela: usize, eh: Part, table: usize, hdr: usize, debug: HashMap<&'static str, Part>, symbols: HashMap<String, Place>, slots: Vec<usize>, names: Part, calls: HashMap<String, usize> }
impl Template {
    pub fn new(b: &[u8]) -> Option<Template> {
        if n(b, 18, 2) != AARCH64 { return None; } let s = sections(b)?; let get = |name: &str| s.iter().find(|s| s.name == name);
        let mark = |name: &str| -> Option<Part> { s.iter().filter(|s| s.name == name && s.kind == 1).find_map(|s| { let at = find(b.get(s.off..s.off + s.size)?, MARK)?; Some(Part { addr: s.addr + at, off: s.off + at, size: s.size - at }) }) };
        let (text_, data, relro) = (Part { size: TEXT, ..mark(".text")? }, Part { size: DATA, ..mark(".rodata")? }, Part { size: RELRO, ..mark(".data.rel.ro")? });
        // Entries that make the loader fill in pointers, all in a row and all in the reserved part.
        let r = get(".rela.dyn")?; let rel = |i: usize| n(b, r.off + i * 24, 8); let count = r.size / 24; let first = (0..count).find(|&i| rel(i) == Some(relro.addr + 16))?;
        if first + POINTERS > count || !(0..POINTERS).all(|i| rel(first + i) == Some(relro.addr + 16 + i * 8) && n(b, r.off + (first + i) * 24 + 8, 8) == Some(1027)) { return None; }
        let h = get(".eh_frame_hdr")?; if b.get(h.off..h.off + 4)? != [1, 0x1b, 3, 0x3b] { return None; }
        let loc = |i: usize| Some((h.addr as i64 + n(b, h.off + 12 + i * 8, 4)? as u32 as i32 as i64) as usize); let frames = n(b, h.off + 8, 4)?; let k = (0..frames).find(|&i| loc(i) == Some(text_.addr))?;
        let record = |i: usize| Some((h.addr as i64 + n(b, h.off + 12 + i * 8 + 4, 4)? as u32 as i32 as i64) as usize); let at = record(k)?; let e = get(".eh_frame")?;
        if !(0..FRAMES).all(|i| loc(k + i) == Some(text_.addr + 4 * i) && record(k + i) == Some(at + i * FRAME)) { return None; } let eh = Part { addr: at, off: e.off + at - e.addr, size: FRAMES * FRAME };
        let mut debug = HashMap::new(); for (name, size) in DEBUG.into_iter().filter(|d| d.1 > 0) {
            let p = if name == ".debug_info" || name == ".debug_aranges" { let s = get(name)?; let v = if name == ".debug_info" { unit(size, 0)[..4].to_vec() } else { ranges(size)[..12].to_vec() }; let mut at = 0; // walk the units
                    loop { if b.get(s.off + at..s.off + at + v.len())? == v { break; } at += n(b, s.off + at, 4)? + 4; } Part { addr: at, off: s.off + at, size }
                } else { Part { size, ..mark(name)? } }; debug.insert(name, p); }
        let mut places = HashMap::<String, Place>::new(); let (mut slots, mut free, mut at) = (vec![], None, HashMap::new());
        for y in symbols(b, &s)? { if !y.defined() || y.section >= 0xff00 || matches!(y.kind & 15, 3 | 4 | 6) { continue; } let name = y.name;
            let x = Place { addr: y.value, size: y.size, entry: y.at, sure: !y.local() || y.other & 3 != 0, alone: true }; if y.function() { at.entry(y.value).or_insert(HashSet::new()).insert(name); }
            if name == "edit_only_free" { slots.push(y.at); continue; } if name.as_bytes().starts_with(MARK) { let from = n(b, y.at, 4)?; free = Some(Part { addr: from, off: name.as_ptr() as usize - b.as_ptr() as usize, size: name.len() }); continue; }
            // Private copies in several objects share a name. The one that was visible to others is the right one.
            if x.sure || !places.contains_key(name) { places.insert(name.to_string(), x); } }
        for p in places.values_mut() { p.alone = at.get(&p.addr).is_none_or(|n| n.len() == 1); }
        let mut calls = HashMap::new(); let (p, r, d) = (get(".plt")?, get(".rela.plt")?, get(".dynsym")?); let names = s.get(d.link)?.off;
        for i in 0..r.size / 24 { let sym = n(b, r.off + i * 24 + 12, 4)?; calls.insert(text(b, names + n(b, d.off + sym * 24, 4)?)?.to_string(), p.addr + 32 + i * 16); }
        if p.size != 32 + r.size / 24 * 16 { return None; }
        Some(Template { text: text_, data, relro, rela: r_off(&s, first)?, eh, table: h.off + 12 + k * 8, hdr: h.addr, debug, symbols: places, slots, names: free?, calls })
    }

    /// Writes the functions of some objects into a copy of the template.
    pub fn apply(&self, objects: &[Vec<u8>], out: &File, missing: &mut Vec<String>) -> Option<()> {
        let mut w = Work { used: [16, 16, 16, 0], region: vec![vec![]; 4 + DEBUG.len()], pointers: vec![], targets: HashMap::new(), writes: vec![], names: vec![], slot: 0 };
        for o in objects { self.add(o, &mut w, missing)?; } self.write(w, out)
    }
    fn add(&self, o: &[u8], w: &mut Work, missing: &mut Vec<String>) -> Option<()> {
        let Work { used, region, pointers, targets, writes, names: labels, slot } = w;
        if n(o, 18, 2) != AARCH64 { return None; } let s = sections(o)?; let syms = symbols(o, &s)?;
        // Place each section in the reserved part of its kind.
        let mut place: Vec<Option<(usize, usize, usize)>> = vec![None; s.len()]; // region, offset in it, address
        let parts = [self.text, self.data, self.relro, self.eh];
        for (i, x) in s.iter().enumerate().filter(|(_, x)| x.kind == 1 || x.kind == 8 || x.kind >= 14) {
            if x.flags & 2 != 0 { if x.size == 0 || x.name == ".debug_gdb_scripts" { continue; }
                if x.flags & 0x200 != 0 && syms.iter().any(|y| y.section == i && y.kind & 15 != 3) && syms.iter().filter(|y| y.section == i && y.kind & 15 != 3).all(|y| self.symbols.contains_key(y.name)) { continue; } // the program has it
                let k = if x.kind != 1 || x.flags & 0x400 != 0 { return None } else if x.name == ".eh_frame" { 3 } else if x.flags & 4 != 0 { 0 } else if x.flags & 1 == 0 { 1 } else if x.name.starts_with(".data.rel.ro") { 2 } else { return None };
                let at = up(used[k], x.align.max(4)); used[k] = at + x.size; if used[k] + 64 > parts[k].size || region[k].len() > at { return None; }
                region[k].resize(at, 0); region[k].extend(o.get(x.off..x.off + x.size)?); place[i] = Some((k, at, parts[k].addr + at));
            } else if let Some(d) = DEBUG.iter().position(|d| d.0 == x.name) { if x.size == 0 { continue; } let p = self.debug.get(x.name.as_str())?; let start = match x.name.as_str() { ".debug_info" | ".debug_aranges" => 0, _ => 32 };
                let at = region[4 + d].len(); if start + at + x.size + 32 > p.size { return None; }
                region[4 + d].extend(o.get(x.off..x.off + x.size)?); place[i] = Some((4 + d, at, p.addr + start + at));
            } else if x.name.starts_with(".debug") { return None; }
        }
        let find = |y: &crate::elf::Symbol| -> Option<usize> {
            if y.section != 0 && y.section < 0xff00 { if let Some(p) = place[y.section] { return Some(p.2 + y.value); } }
            if y.section >= 0xff00 { return None; } // A private symbol of some other object is not what this one means.
            self.symbols.get(y.name).filter(|x| x.sure).map(|x| x.addr).or_else(|| self.calls.get(y.name).copied())
        };
        // The address of an edited function stays that of its first version, so that comparing addresses still works.
        let address = |y: &crate::elf::Symbol| if !y.local() && y.function() && y.defined() && let Some(old) = self.symbols.get(y.name) { Some(old.addr) } else { find(y) };
        // Functions the program did not need so far. The next template can include them.
        for y in syms.iter().filter(|y| y.section == 0 && !y.name.is_empty() && find(y).is_none()) { missing.push(y.name.into()); } if !missing.is_empty() { return None; }
        // Addresses that code loads from memory get a slot each.
        let mut slots: HashMap<usize, usize> = HashMap::new();
        for x in s.iter().filter(|x| x.kind == 4 && place[x.info].is_some_and(|p| p.0 == 0)) { for r in (x.off..x.off + x.size).step_by(24) { if !matches!(n(o, r + 8, 4)?, 311 | 312) { continue; }
            let sym = n(o, r + 12, 4)?; if slots.contains_key(&sym) { continue; } let at = up(used[2], 8); used[2] = at + 8; if used[2] + 64 > RELRO { return None; } region[2].resize(used[2], 0); pointers.push((at, address(&syms[sym])? as i64)); slots.insert(sym, self.relro.addr + at); } }
        for x in s.iter().filter(|x| x.kind == 4) { let Some((k, base, addr)) = place[x.info] else { continue };
            for r in (x.off..x.off + x.size).step_by(24) {
                let (at, kind, sym, plus) = (n(o, r, 8)?, n(o, r + 8, 4)?, n(o, r + 12, 4)?, n(o, r + 16, 8)? as i64); let pc = (addr + at) as i64; let v = match kind { 311 | 312 => slots[&sym], 282 | 283 => find(&syms[sym])?, _ if k < 3 => address(&syms[sym])?, _ => find(&syms[sym])? } as i64 + plus; let at = base + at; let b = &mut region[k];
                let set = |b: &mut Vec<u8>, w: usize, v: i64| -> Option<()> { b.get_mut(at..at + w)?.copy_from_slice(&v.to_le_bytes()[..w]); Some(()) };
                let word = n(b, at, 4)? as i64; let page = (v >> 12) - (pc >> 12); let low = v & 0xfff; let scaled = |b: &mut Vec<u8>, s: i64| if low & ((1 << s) - 1) == 0 { set(b, 4, word | (low >> s) << 10) } else { None };
                match kind {
                    257 => { if k == 2 { pointers.push((at, v)); } else if k < 4 { return None; } set(b, 8, v)?; }
                    258 if k >= 4 => set(b, 4, v)?,
                    260 => { if k == 3 { targets.insert(at, v as usize); } set(b, 8, v - pc)? }
                    261 => { if k == 3 { targets.insert(at, v as usize); } i32::try_from(v - pc).ok()?; set(b, 4, v - pc)? }
                    275 | 311 => { if !(-(1 << 20)..1 << 20).contains(&page) { return None; } set(b, 4, word | (page & 3) << 29 | (page >> 2 & 0x7ffff) << 5)? }
                    277 | 278 => scaled(b, 0)?, 284 => scaled(b, 1)?, 285 => scaled(b, 2)?, 286 | 312 => scaled(b, 3)?, 299 => scaled(b, 4)?,
                    282 | 283 => { let d = v - pc; if d & 3 != 0 || !(-(1 << 27)..1 << 27).contains(&d) { return None; } set(b, 4, word | d >> 2 & 0x3ffffff)? }
                    _ => return None,
                }
            }
        }
        // The old function jumps to the new one, and its symbol moves along.
        for y in syms.iter().filter(|y| !y.local() && y.function() && y.defined()) { let Some(old) = self.symbols.get(y.name) else { continue }; let new = place[y.section]?.2 + y.value; let d = new as i64 - old.addr as i64; if old.size < 4 || !old.sure || !old.alone || !(-(1 << 27)..1 << 27).contains(&d) { return None; }
            writes.push((old.addr.checked_sub(self.text.addr).map_or_else(|| self.text.off - (self.text.addr - old.addr), |x| self.text.off + x), ((0x14000000 | d >> 2 & 0x3ffffff) as u32).to_le_bytes().to_vec()));
            writes.push((old.entry + 8, [new as u64, y.size as u64].iter().flat_map(|x| x.to_le_bytes()).collect())); }
        // Code without debug information gets its name in backtraces from the symbol table.
        for y in syms.iter().filter(|y| y.local() && y.function()) { let Some(p) = place.get(y.section).copied().flatten() else { continue }; let (Some(at), true) = (self.slots.get(*slot), labels.len() + y.name.len() + 1 < self.names.size) else { break }; *slot += 1;
            writes.push((*at, ((self.names.addr + labels.len()) as u32).to_le_bytes().to_vec())); writes.push((at + 8, [(p.2 + y.value) as u64, y.size as u64].iter().flat_map(|x| x.to_le_bytes()).collect())); labels.extend(y.name.as_bytes()); labels.push(0); }
        Some(())
    }
    fn write(&self, w: Work, out: &File) -> Option<()> {
        let Work { used, mut region, mut pointers, targets, mut writes, names, .. } = w;
        // Unwind records: the new ones, then one that fills the rest. The lookup table must stay sorted by address.
        let mut eh = std::mem::take(&mut region[3]); if eh.len() % 8 != 0 { return None; }
        let (mut at, mut records) = (0, vec![]); while at < eh.len() { let len = n(&eh, at, 4)?; if len == 0 || len == 0xffff_ffff { return None; } if n(&eh, at + 4, 4)? != 0 { records.push((*targets.get(&(at + 8))?, self.eh.addr + at)); } at += len + 4; }
        records.sort(); if records.len() >= FRAMES || self.eh.size - eh.len() < 64 { return None; }
        let tail = up(self.text.addr + used[0], 4); let c = eh.len(); eh.extend(cie()); let f = eh.len(); eh.extend(((self.eh.size - f - 4) as u32).to_le_bytes()); eh.extend(((f + 4 - c) as u32).to_le_bytes());
        eh.extend(((tail as i64 - (self.eh.addr + f + 8) as i64) as i32).to_le_bytes()); eh.extend(((self.text.addr + self.text.size - tail) as u32).to_le_bytes()); eh.resize(self.eh.size, 0); writes.push((self.eh.off, eh));
        for i in records.len()..FRAMES { records.push((tail + 4 * (i - records.len()), self.eh.addr + f)); }
        if records.last()?.0 >= self.text.addr + self.text.size { return None; }
        writes.push((self.table, records.iter().flat_map(|r| [r.0, r.1]).flat_map(|x| ((x as i64 - self.hdr as i64) as i32).to_le_bytes()).collect()));
        // The loader fills in a fixed number of pointers. Spare ones point at the last slot, which nothing reads.
        if pointers.len() > POINTERS { return None; } let spare = self.relro.addr + RELRO - 16; pointers.resize(POINTERS, (RELRO - 16, 0));
        writes.push((self.rela, pointers.iter().flat_map(|p| [if p.1 == 0 { spare } else { self.relro.addr + p.0 }, 1027, p.1 as usize]).flat_map(|x| (x as u64).to_le_bytes()).collect()));
        for (k, p) in [(0, self.text), (1, self.data), (2, self.relro)] { if region[k].len() > 16 { writes.push((p.off + 16, region[k].split_off(16))); } }
        for (d, (name, size)) in DEBUG.iter().enumerate() { let v = std::mem::take(&mut region[4 + d]); if v.is_empty() { continue; } let p = self.debug[name]; let rest = size - v.len();
            match *name { ".debug_info" => { let mut w = v; w.extend(&unit(rest, self.debug[".debug_abbrev"].addr + 16)[..12]); writes.push((p.off, w)); } ".debug_aranges" => { let mut w = v; w.extend(&ranges(rest)[..12]); writes.push((p.off, w)); } _ => writes.push((p.off + 32, v)) } }
        writes.push((self.names.off, names));
        for (at, b) in writes { out.write_all_at(&b, at as u64).ok()?; } Some(())
    }
}
/// Printing functions of the standard library, because edits often add the first call to one.
pub fn printing(rlib: &[u8]) -> Vec<String> {
    let mut v: Vec<String> = [&b"3std2io5stdio6__print\0"[..], b"3std2io5stdio7__eprint\0"].iter().filter_map(|w| { let at = find(rlib, w)?; let from = rlib[..at].iter().rposition(|&c| c == 0)? + 1; String::from_utf8(rlib[from..at + w.len() - 1].to_vec()).ok() }).collect(); v.sort(); v
}
fn r_off(s: &[Section], first: usize) -> Option<usize> { Some(s.iter().find(|s| s.name == ".rela.dyn")?.off + first * 24) }
fn find(b: &[u8], what: &[u8]) -> Option<usize> { let mut at = 0; while let Some(i) = b.get(at..)?.iter().position(|&c| c == what[0]) { if b[at + i..].starts_with(what) { return Some(at + i); } at += i + 1; } None }
