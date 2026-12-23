//! Finds function bodies in Rust source text and blanks them without moving anything.
use rustc_lexer::TokenKind as T;

pub const STUB: &str = "loop{}";
/// Stands for a body that is filled in later. As long as STUB.
pub const OPEN: &str = "e_!{} ";
/// Free positions after each open body, so that a longer body moves nothing behind it.
pub const ROOM: usize = 8192;

pub struct Func {
    /// Byte offset and text of the name.
    pub at: usize,
    pub name: String,
    /// From the `fn` keyword to the closing brace.
    pub all: (usize, usize),
    /// Between the braces.
    pub body: (usize, usize),
    /// Nothing outside the body can observe it. From the text alone this only says that no attribute stands in the way.
    pub plain: bool,
    /// Start of the line after the closing brace, if nothing else follows on the same line.
    pub next: Option<usize>,
}

/// Outermost functions with a body, in source order. Functions inside macro calls are not listed.
pub fn functions(text: &str) -> Vec<Func> {
    let (mut t, mut at) = (vec![], 0);
    for k in rustc_lexer::tokenize(text, rustc_lexer::FrontmatterAllowed::No) {
        let end = at + k.len as usize;
        if !matches!(k.kind, T::Whitespace | T::LineComment { .. } | T::BlockComment { .. }) { t.push((k.kind, at, end)); }
        at = end;
    }
    let (mut close, mut open) = (vec![0; t.len()], vec![]);
    for (i, k) in t.iter().enumerate() {
        match k.0 {
            T::OpenBrace | T::OpenParen | T::OpenBracket => open.push(i),
            T::CloseBrace | T::CloseParen | T::CloseBracket => if let Some(o) = open.pop() { close[o] = i },
            _ => {}
        }
    }
    let word = |i: usize| t.get(i).map_or("", |k| if matches!(k.0, T::Ident) { &text[k.1..k.2] } else { "" });
    let is = |i: usize, k: T| t.get(i).is_some_and(|x| x.0 == k);
    let group = |i: usize| t.get(i).is_some_and(|k| matches!(k.0, T::OpenBrace | T::OpenParen | T::OpenBracket)) && close[i] > i;
    // An attribute macro could look at any body in the item it stands on. These attributes are known not to.
    let mut odd = vec![];
    for i in (0..t.len()).filter(|&i| is(i, T::Pound) && group(i + 1) && is(i + 1, T::OpenBracket)) {
        if matches!(word(i + 2), "allow" | "warn" | "deny" | "forbid" | "cfg" | "doc" | "must_use" | "cold" | "deprecated" | "track_caller" | "inline" | "rustfmt" | "clippy" | "automatically_derived" | "non_exhaustive") { continue; }
        let mut j = close[i + 1] + 1; while is(j, T::Pound) && group(j + 1) { j = close[j + 1] + 1; }
        // Braces after these are constant arguments of a type.
        let argument = |j: usize| is(j - 1, T::Lt) || is(j - 1, T::Comma);
        while j < t.len() && !matches!(t[j].0, T::Semi | T::CloseBrace) && (!is(j, T::OpenBrace) || argument(j)) { if group(j) { j = close[j]; } j += 1; }
        odd.push((i, if group(j) { close[j] } else { j }));
    }
    let (mut out, mut i) = (vec![], 0);
    while i < t.len() {
        if word(i) != "" && is(i + 1, T::Bang) {
            let g = if group(i + 2) { i + 2 } else { i + 3 };
            if group(g) { i = close[g] + 1; continue; }
        }
        if word(i) != "fn" || word(i + 1) == "" { i += 1; continue; }
        let mut j = i + 2;
        while j < t.len() && (!is(j, T::OpenBrace) || is(j - 1, T::Lt)) && !is(j, T::Semi) { if group(j) { j = close[j]; } j += 1; }
        if !group(j) || !is(j, T::OpenBrace) { i = j + 1; continue; }
        let e = close[j];
        // Attributes inside a body can belong to the function, or expect a warning.
        let plain = !odd.iter().any(|o| (o.0..=o.1).contains(&i)) && !(is(j + 1, T::Pound) && is(j + 2, T::Bang)) && !(j..e).any(|x| is(x, T::Pound) && word(x + 2) == "expect");
        let body = (t[j].2, t[e].1);
        let next = text[t[e].2..].find('\n').filter(|n| text[t[e].2..][..*n].trim().is_empty()).map(|n| t[e].2 + n + 1);
        out.push(Func { at: t[i + 1].1, name: word(i + 1).into(), all: (t[i].1, t[e].2), body, plain, next });
        i = e + 1;
    }
    out
}

/// Where the stub fits without covering a line break.
fn place(body: &str) -> Option<usize> {
    let b = body.as_bytes();
    (0..(b.len() + 1).saturating_sub(STUB.len())).find(|&p| !b[p..p + STUB.len()].contains(&b'\n'))
}

/// The text with every plain body blanked, except those in `keep` and those too short for it. All offsets and lines stay the same.
pub fn blank(text: &str, f: &[Func], keep: &[usize]) -> String {
    let mut out = text.as_bytes().to_vec();
    for (_, f) in f.iter().enumerate().filter(|(i, f)| f.plain && !keep.contains(i)) { out.splice(f.body.0..f.body.1, fill(&text[f.body.0..f.body.1], STUB)); }
    String::from_utf8(out).unwrap()
}
/// The body with only the stub, of the same length, or the body itself if that is too short.
fn fill(body: &str, stub: &str) -> Vec<u8> {
    let mut out = body.as_bytes().to_vec(); let Some(p) = place(body) else { return out };
    for c in &mut out { if *c != b'\n' { *c = b' '; } }
    out[p..p + stub.len()].copy_from_slice(stub.as_bytes()); out
}

/// A file with every open body followed by free positions. An edit that fits moves nothing outside its own body.
pub struct Roomy {
    pub text: String,
    /// Start and length of the free positions.
    pub gaps: Vec<(usize, usize)>,
}
impl Roomy {
    /// `was` has the functions of the text the positions were laid out for. None if an edit does not fit.
    pub fn new(text: &str, f: &[Func], was: &[Func], open: bool) -> Option<Roomy> {
        let (mut out, mut gaps, mut at) = (String::with_capacity(text.len() + f.len() * (ROOM + 64)), vec![], 0);
        for (f, was) in f.iter().zip(was.iter().map(|f| f.body.1 - f.body.0)).filter(|(f, _)| f.plain) {
            let (a, b) = f.body; let mut body = text[a..b].to_string();
            if open { body = if f.next.is_some() && place(&body).is_none() { format!("{OPEN}{}", "\n".repeat(body.matches('\n').count())) } else { String::from_utf8(fill(&body, if f.next.is_some() { OPEN } else { STUB })).unwrap() }; }
            out.push_str(&text[at..a]); out.push_str(&body); at = b; let Some(n) = f.next else { continue };
            let gap = (ROOM + was).checked_sub(body.len()).filter(|g| *g > 0)?;
            out.push_str(&text[at..n]); gaps.push((out.len(), gap)); out.extend(std::iter::repeat_n(' ', gap)); at = n;
        }
        out.push_str(&text[at..]); Some(Roomy { text: out, gaps })
    }
    /// Where an offset of the plain text ends up.
    pub fn moved(&self, at: usize) -> usize { let mut x = at; for g in &self.gaps { if g.0 <= x { x += g.1; } else { break; } } x }
}
/// Offset of the stub in an open body.
pub fn stub(text: &str, f: &Func) -> usize { f.body.0 + place(&text[f.body.0..f.body.1]).unwrap_or(0) }

/// A source file as the full build read it.
pub struct Kept { pub path: std::path::PathBuf, pub text: String, pub f: Vec<Func> }
impl Kept {
    /// `plain` lists the bodies that rustc found to be plain, as the offsets of the name and of both ends of the body.
    pub fn new(path: std::path::PathBuf, text: String, plain: &[(usize, usize, usize)]) -> Kept {
        let mut f = functions(&text); for f in &mut f { f.plain &= plain.contains(&(f.at, f.body.0, f.body.1)); } Kept { path, text, f }
    }
    /// The functions of a later text and which of them differ, or None if anything but plain bodies does.
    pub fn changed(&self, new: &str) -> Option<(Vec<Func>, Vec<usize>)> {
        let (old, mut g) = (&self.text, functions(new)); if self.f.len() != g.len() { return None; }
        let (mut x, mut y, mut out) = (0, 0, vec![]);
        for (i, (f, g)) in self.f.iter().zip(&mut g).enumerate() {
            let fits = g.plain; g.plain = f.plain; if !f.plain { continue; }
            if !fits || old[x..f.body.0] != new[y..g.body.0] { return None; }
            if old[f.body.0..f.body.1] != new[g.body.0..g.body.1] { out.push(i); }
            (x, y) = (f.body.1, g.body.1);
        }
        (old[x..] == new[y..]).then_some((g, out))
    }
}
