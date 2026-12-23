//! Directories in results. rustc writes the workspace and the build directory into metadata, debug information and code.
//! Here it writes them with a tail of `/.` that makes all of them equally long, which still names the same directory. So
//! the store can keep a mark in their place, and a result fits anywhere after its marks are overwritten.
pub const LONG: usize = 200;
const TAIL: usize = 24;
pub struct Place { pub raw: String, pub long: String, mark: String, short: String }
impl Place {
    /// A directory that is too long, or could be mistaken for a tail, stays as it is. Results with it only fit there.
    pub fn new(raw: &str, short: &str) -> Place {
        let mut long = raw.to_string(); if raw.len() + TAIL <= LONG && raw.starts_with('/') && !raw.contains("/./") && !raw.contains("//") && !raw.ends_with('/') {
            // All of them end in the same way, because what follows depends on that.
            if (LONG - long.len()) % 2 == 1 { long += "/"; } while long.len() < LONG { long += "/."; }
        }
        let mut mark = format!("/reuse-{short}-"); while mark.len() < LONG { mark.push('='); } Place { raw: raw.into(), long, mark, short: format!("\u{1}{short}\u{1}") }
    }
    /// What rustc is told to write.
    pub fn mark(&self) -> &str { &self.mark }
    pub fn fits(&self) -> bool { self.long != self.raw }
}
/// Where the marks in a file are: those just put there, those that rustc wrote, and which directories are still in it.
pub struct Found { pub new: Vec<(usize, usize)>, pub old: Vec<(usize, usize)>, pub raw: Vec<bool> }
/// The build directory can be inside the workspace, so it comes first.
pub struct Places(pub Vec<Place>);
impl Places {
    /// Text without directories, and back.
    pub fn free(&self, t: &str) -> String { self.0.iter().fold(t.to_string(), |t, p| { let t = if p.fits() { t.replace(&p.long, &p.raw).replace(&p.mark, &p.raw) } else { t }; replace_path(&t, &p.raw, &p.short) }) }
    pub fn here(&self, t: &str) -> String { self.0.iter().rev().fold(t.to_string(), |t, p| t.replace(&p.short, &p.raw)) }
    /// Messages as they would be without the tails and marks.
    pub fn plain(&self, t: &str) -> String { self.0.iter().filter(|p| p.fits()).fold(t.to_string(), |t, p| t.replace(&p.long, &p.raw).replace(&p.mark, &p.raw)) }
    /// Puts marks into a file.
    pub fn mark(&self, b: &mut [u8]) -> Found {
        let (a, z, m) = (*b"/./././.", *b"./././.\x2f", *b"========"); let mut found = Found { new: vec![], old: vec![], raw: vec![] }; let mut at = 0;
        // Any tail covers a whole aligned word.
        while at + 8 <= b.len() {
            let w: [u8; 8] = b[at..at + 8].try_into().unwrap(); if w != a && w != z && w != m { at += 8; continue; } let mut next = at + 8;
            'found: for s in (at + 8).saturating_sub(LONG)..=at { for (i, p) in self.0.iter().enumerate().filter(|(_, p)| p.fits()) {
                let list = if b[s..].starts_with(p.long.as_bytes()) { &mut found.new } else if b[s..].starts_with(p.mark.as_bytes()) { &mut found.old } else { continue };
                list.push((s, i)); b[s..s + LONG].copy_from_slice(p.mark.as_bytes()); next = next.max((s + LONG).next_multiple_of(8)); break 'found;
            } }
            at = next;
        }
        found.raw = self.0.iter().map(|p| contains(b, p.raw.as_bytes())).collect(); found
    }
    pub fn fill(&self, b: &mut [u8], marks: &[(usize, usize)]) -> Option<()> { for (at, i) in marks { let p = self.0.get(*i).filter(|p| p.fits())?; let to = b.get_mut(*at..*at + LONG)?; if to != p.mark.as_bytes() { return None; } to.copy_from_slice(p.long.as_bytes()); } Some(()) }
}
/// Whether a directory with a tail is in a file.
pub fn has_tail(b: &[u8]) -> bool { b.as_chunks().0.iter().any(|w| w == b"/./././." || w == b"./././.\x2f") }
/// Replaces a directory, but not where it is only the beginning or the end of another name.
fn replace_path(t: &str, dir: &str, by: &str) -> String {
    let part = |c: char| c.is_alphanumeric() || "-_.".contains(c); let mut out = String::new(); let mut done = 0;
    for (i, _) in t.match_indices(dir) { let end = i + dir.len(); if !t[..i].ends_with(part) && !t[end..].starts_with(part) { out += &t[done..i]; out += by; done = end; } }
    out + &t[done..]
}
pub fn contains(data: &[u8], what: &[u8]) -> bool { let (first, rest) = what.split_first().unwrap(); let mut at = 0; while let Some(i) = data[at..].iter().position(|b| b == first) { at += i + 1; if data[at..].starts_with(rest) { return true; } } false }
#[test]
fn round() {
    for (top, cwd) in [("/w/target/debug", "/w"), ("/t", "/home/a/tree"), ("/home/a/tree/target/debug", "/home/a/tree"), ("/tt", "/home/abc")] {
        let p = Places(vec![Place::new(top, "TOP"), Place::new(cwd, "CWD")]); assert!(p.0.iter().all(|p| p.long.len() == LONG && p.long.ends_with("/./.")));
        for shift in 0..17 { for gap in 0..9 {
            let mut b = vec![b'x'; shift]; for i in [0, 1, 1, 0, 0] { b.extend(p.0[i].long.as_bytes()); b.extend(b"/crates/a.rs"); b.extend(vec![0; gap]); } let was = b.clone();
            let f = p.mark(&mut b); let m = f.new; assert_eq!((m.len(), f.old.len(), f.raw), (5, 0, vec![false; 2]), "{top} {cwd} {shift} {gap}"); let c = b.clone(); let f = p.mark(&mut b); assert_eq!((f.old, f.new.len()), (m.clone(), 0)); assert_eq!(b, c); assert!(!contains(&b, b"/./") && !has_tail(&b)); let mut other = b"/v".to_vec(); while other.len() < LONG { other.extend(b"/."); } other.splice(0..0, vec![b'x'; shift]); assert!(has_tail(&other)); p.mark(&mut other); assert!(has_tail(&other)); p.fill(&mut b, &m).unwrap(); assert_eq!(b, was);
            b.extend(cwd.as_bytes()); assert!(p.mark(&mut b).raw[1]);
        } }
    }
    let p = Places(vec![Place::new(&format!("/{}", "a".repeat(180)), "TOP")]); assert!(!p.0[0].fits());
    let (a, b) = (Places(vec![Place::new("/w/a", "CWD")]), Places(vec![Place::new("/home/other", "CWD")]));
    for (t, there) in [("/w/a/x.rs", "/home/other/x.rs"), ("\"/w/a\"", "\"/home/other\""), ("/w/a-lib/x /w/a.d /v/w/a/x", "/w/a-lib/x /w/a.d /v/w/a/x"), ("{CWD} /w/a:/w/a", "{CWD} /home/other:/home/other")] { assert_eq!(a.here(&a.free(t)), t); assert_eq!(b.here(&a.free(t)), there); }
}
