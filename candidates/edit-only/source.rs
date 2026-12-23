//! Finds function bodies in Rust source text and blanks them without moving anything.
use rustc_lexer::TokenKind as T;

pub const STUB: &str = "loop{}";

pub struct Func {
    /// Byte offset and text of the name.
    pub at: usize,
    pub name: String,
    /// From the `fn` keyword to the closing brace.
    pub all: (usize, usize),
    /// Between the braces.
    pub body: (usize, usize),
    /// Nothing outside the body can observe it: not generic, const, async or `-> impl Trait`, and no items inside.
    pub plain: bool,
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
    // Does the parameter list opening at `at` have anything but lifetimes?
    let generic = |at: usize, end: usize| {
        let (mut depth, mut k, mut first) = (1, at + 1, true);
        while depth > 0 && k < end {
            if depth == 1 && first && !matches!(t[k].0, T::Lifetime { .. } | T::Gt) { return true; }
            first = is(k, T::Comma);
            if is(k, T::Lt) { depth += 1 } else if is(k, T::Gt) && !is(k - 1, T::Minus) { depth -= 1 } else if group(k) { k = close[k]; }
            k += 1;
        }
        false
    };
    let (mut out, mut i, mut generic_until) = (vec![], 0, 0);
    while i < t.len() {
        if word(i) != "" && is(i + 1, T::Bang) {
            let g = if group(i + 2) { i + 2 } else { i + 3 };
            if group(g) { i = close[g] + 1; continue; }
        }
        // Methods of generic impls and default methods of traits are compiled wherever they are used.
        if word(i) == "trait" || word(i) == "impl" && is(i + 1, T::Lt) && generic(i + 1, t.len()) {
            let mut j = i + 1;
            while j < t.len() && !is(j, T::OpenBrace) && !is(j, T::Semi) { if group(j) { j = close[j]; } j += 1; }
            if is(j, T::OpenBrace) { generic_until = generic_until.max(close[j]); i = j + 1; continue; }
        }
        if word(i) != "fn" || word(i + 1) == "" { i += 1; continue; }
        let (mut j, mut arrow, mut plain, mut q) = (i + 2, false, i > generic_until, i);
        while q > 0 && (matches!(word(q - 1), "const" | "async" | "gen" | "unsafe" | "extern" | "default" | "safe") || matches!(t[q - 1].0, T::Literal { .. })) {
            q -= 1; if matches!(word(q), "const" | "async" | "gen") { plain = false; }
        }
        while j < t.len() && !is(j, T::OpenBrace) && !is(j, T::Semi) {
            if is(j, T::Minus) && is(j + 1, T::Gt) { arrow = true; }
            if arrow && word(j) == "impl" { plain = false; }
            if group(j) { if (j..close[j]).any(|x| word(x) == "impl") { plain = false; } j = close[j]; }
            j += 1;
        }
        if !group(j) || !is(j, T::OpenBrace) { i = j + 1; continue; }
        if is(i + 2, T::Lt) && generic(i + 2, j) { plain = false; }
        // An attribute macro could look at the body. Only attributes known to ignore it are accepted.
        let mut a = q;
        if a > 0 && is(a - 1, T::CloseParen) { if let Some(o) = (0..a - 1).rev().find(|&o| close[o] == a - 1) { a = o; } }
        if a > 0 && word(a - 1) == "pub" { a -= 1; }
        while a > 0 && is(a - 1, T::CloseBracket) {
            let Some(o) = (0..a - 1).rev().find(|&o| close[o] == a - 1) else { break };
            if o == 0 || !is(o - 1, T::Pound) { break; }
            if !matches!(word(o + 1), "allow" | "expect" | "warn" | "deny" | "cfg" | "doc" | "must_use" | "cold" | "deprecated" | "track_caller") { plain = false; }
            a = o - 1;
        }
        let e = close[j];
        if (j..e).any(|x| matches!(word(x), "fn" | "struct" | "enum" | "union" | "impl" | "trait" | "static" | "mod" | "extern" | "macro_rules" | "type") || word(x) == "const" && word(x + 1) != "") { plain = false; }
        let body = (t[j].2, t[e].1);
        out.push(Func { at: t[i + 1].1, name: word(i + 1).into(), all: (t[i].1, t[e].2), body, plain: plain && place(&text[body.0..body.1]).is_some() });
        i = e + 1;
    }
    out
}

/// Where the stub fits without covering a line break.
fn place(body: &str) -> Option<usize> {
    let b = body.as_bytes();
    (0..(b.len() + 1).saturating_sub(STUB.len())).find(|&p| !b[p..p + STUB.len()].contains(&b'\n'))
}

/// The text with every plain body blanked, except those in `keep`. All offsets and lines stay the same.
pub fn blank(text: &str, f: &[Func], keep: &[usize]) -> String {
    let mut out = text.as_bytes().to_vec();
    for (_, f) in f.iter().enumerate().filter(|(i, f)| f.plain && !keep.contains(i)) {
        let p = f.body.0 + place(&text[f.body.0..f.body.1]).unwrap();
        for c in &mut out[f.body.0..f.body.1] { if *c != b'\n' { *c = b' '; } }
        out[p..p + STUB.len()].copy_from_slice(STUB.as_bytes());
    }
    String::from_utf8(out).unwrap()
}

/// Which plain bodies differ, or None if anything else does.
pub fn changed(old: &str, new: &str) -> Option<Vec<usize>> {
    let (a, b) = (functions(old), functions(new));
    if a.len() != b.len() { return None; }
    let (mut x, mut y, mut out) = (0, 0, vec![]);
    for (i, (f, g)) in a.iter().zip(&b).enumerate() {
        if f.plain != g.plain { return None; }
        if !f.plain { continue; }
        if old[x..f.body.0] != new[y..g.body.0] { return None; }
        if old[f.body.0..f.body.1] != new[g.body.0..g.body.1] { out.push(i); }
        (x, y) = (f.body.1, g.body.1);
    }
    (old[x..] == new[y..]).then_some(out)
}
