//! Warnings of the full build. An edit repeats them, as a normal build would, on the lines where the code is now.
use crate::{*, source::{Func, Kept}};
use rustc_hir::intravisit::{self, Visitor};
use serde_json::Value;

/// What the last full build reported, one JSON message on each line.
pub static REPORTED: Mutex<Vec<u8>> = Mutex::new(Vec::new());
pub struct Tee;
impl Write for Tee { fn write(&mut self, b: &[u8]) -> io::Result<usize> { let n = io::stderr().write(b)?; REPORTED.lock().unwrap().extend(&b[..n]); Ok(n) } fn flush(&mut self) -> io::Result<()> { io::stderr().flush() } }
pub fn keep(state: &Path) -> Option<()> {
    let all = String::from_utf8(std::mem::take(&mut *REPORTED.lock().unwrap())).ok()?; fs::write(state.join("warnings"), all.lines().filter(|l| l.contains(r#""$message_type":"diagnostic""#)).map(|l| format!("{l}\n")).collect::<String>()).ok()
}

/// An edited function in the text of the full build: its extent and last line, and how far it moves what follows.
struct Edit { file: PathBuf, all: (usize, usize), last: i64, bytes: i64, lines: i64 }
static EDITS: Mutex<Vec<Edit>> = Mutex::new(Vec::new());
/// The new text of files with edited functions.
static NEW: Mutex<Option<HashMap<PathBuf, String>>> = Mutex::new(None);
pub fn edited(k: &Kept, old: &Func, new: &str, f: &Func) {
    let (was, text) = (&k.text[old.all.0..old.all.1], &new[f.all.0..f.all.1]); let lines = |s: &str| s.matches('\n').count() as i64; NEW.lock().unwrap().get_or_insert_default().entry(k.path.clone()).or_insert_with(|| new.into());
    EDITS.lock().unwrap().push(Edit { file: k.path.clone(), all: old.all, last: lines(&k.text[..old.all.1]) + 1, bytes: text.len() as i64 - was.len() as i64, lines: lines(text) - lines(was) });
}
/// Places outside the edited functions that this compilation warns about. Without the other bodies, most of that is wrong.
/// But an import or macro that was unused remains so only if it is among them.
static SEEN: Mutex<Option<HashSet<(PathBuf, usize)>>> = Mutex::new(None);
pub fn saw(map: &SourceMap, d: &DiagInner) {
    for s in d.span.primary_spans() { let lo = s.source_callsite().lo(); let f = map.lookup_source_file(lo); if let Some(p) = local(&f) { SEEN.lock().unwrap().get_or_insert_default().insert((p, f.original_relative_byte_pos(lo).0 as usize)); } }
}
/// Every name in the edited bodies, also from macros and behind aliases. Something unused with such a name may be used now.
static USED: Mutex<Option<HashSet<String>>> = Mutex::new(None);
struct Names<'tcx>(TyCtxt<'tcx>, HashSet<String>);
impl<'tcx> Visitor<'tcx> for Names<'tcx> {
    type NestedFilter = rustc_middle::hir::nested_filter::OnlyBodies;
    fn maybe_tcx(&mut self) -> TyCtxt<'tcx> { self.0 }
    fn visit_ident(&mut self, i: rustc_span::Ident) { self.1.insert(i.name.to_string()); }
    fn visit_expr(&mut self, e: &'tcx rustc_hir::Expr<'tcx>) {
        if let rustc_hir::ExprKind::MethodCall(..) = e.kind && let Some(d) = self.0.typeck(e.hir_id.owner.def_id).type_dependent_def_id(e.hir_id) { self.1.extend(self.0.opt_parent(d).and_then(|t| self.0.opt_item_name(t)).map(|n| n.to_string())); } intravisit::walk_expr(self, e)
    }
    // Fields in such a pattern have no names.
    fn visit_pat(&mut self, p: &'tcx rustc_hir::Pat<'tcx>) { if let rustc_hir::PatKind::TupleStruct(..) = p.kind { self.1.extend((0..64).map(|i| i.to_string())); } intravisit::walk_pat(self, p) }
    fn visit_path(&mut self, p: &rustc_hir::Path<'tcx>, _: rustc_hir::HirId) { if let rustc_hir::def::Res::Def(_, d) = p.res && let Some(n) = self.0.opt_item_name(d) { self.1.insert(n.to_string()); } intravisit::walk_path(self, p) }
}
pub fn names(tcx: TyCtxt<'_>, functions: &[LocalDefId]) { let mut n = Names(tcx, HashSet::new()); for d in functions { if let Some(b) = tcx.hir_maybe_body_owned_by(*d) { n.visit_body(b); } } *USED.lock().unwrap() = Some(n.1); }

/// Lints about an item that depend on more than the item.
const WHOLE_CRATE: [&str; 5] = ["dead_code", "private_interfaces", "private_bounds", "unnameable_types", "exported_private_dependencies"];
/// None if an edit may have made one of the warnings untrue, or if one shows text that the edit changed.
pub fn repeated(state: &Path, base: &[Kept]) -> Option<Vec<u8>> {
    let stored = fs::read_to_string(state.join("warnings")).ok()?; let (edits, seen, used, new, mut out) = (EDITS.lock().unwrap(), SEEN.lock().unwrap(), USED.lock().unwrap(), NEW.lock().unwrap(), String::new()); if edits.is_empty() { return Some(stored.into_bytes()); }
    let e = Edits { edits: &edits, texts: base.iter().filter_map(|k| Some((&*k.path, (k.text.split('\n').collect(), new.as_ref()?.get(&k.path)?.split('\n').collect())))).collect() };
    'message: for l in stored.lines() {
        let mut v: Value = serde_json::from_str(l).ok()?; let code = v["code"]["code"].as_str().unwrap_or("");
        for s in v["spans"].as_array()?.iter().filter(|s| s["is_primary"] == true) {
            let p = place(s); let (file, at) = (file(p)?, p["byte_start"].as_u64()? as usize); let moved = (at as i64 + e.bytes(&file, at)) as usize;
            // This compilation has checked the edited functions, but did not run the checks of the whole crate.
            if !WHOLE_CRATE.contains(&code) && edits.iter().any(|e| e.file == file && (e.all.0..=e.all.1).contains(&at)) { continue 'message; }
            // This compilation saw no body but the edited ones.
            let hidden = || base.iter().any(|k| k.path == file && k.f.iter().any(|f| f.plain && (f.body.0..f.body.1).contains(&at)));
            if matches!(code, "unused_imports" | "unused_macros" | "unused_macro_rules") && !hidden() && !seen.as_ref().is_some_and(|s| s.contains(&(file, moved))) { return give_up("something unused may be used now"); }
            if code == "unfulfilled_lint_expectations" { return give_up("a lint expectation may be fulfilled now"); }
            if code == "dead_code" {
                let marked = s["text"].as_array()?.iter().filter_map(|t| Some(t["text"].as_str()?.chars().skip(t["highlight_start"].as_u64()? as usize - 1).take((t["highlight_end"].as_u64()? - t["highlight_start"].as_u64()?) as usize).collect::<String>())).collect::<Vec<_>>().join(" ");
                let quoted = v["message"].as_str()?.split('`').skip(1).step_by(2); let word = |c: char| !c.is_alphanumeric() && c != '_'; let used = used.as_ref()?;
                if let Some(n) = quoted.chain(marked.split(word)).find(|n| used.contains(*n)) { return give_up(format!("{n} may be used now")); }
            }
        }
        if let Some(r) = v["rendered"].as_str() { v["rendered"] = e.rendered(r)?.into(); } e.shift(&mut v)?; out += &v.to_string(); out.push('\n');
    }
    Some(out.into_bytes())
}
/// Where a macro was called, for a place inside what it made.
fn place(mut s: &Value) -> &Value { while s["expansion"]["span"].is_object() { s = &s["expansion"]["span"]; } s }
fn file(span: &Value) -> Option<PathBuf> { std::path::absolute(span["file_name"].as_str()?).ok() }
struct Edits<'a> { edits: &'a [Edit], texts: HashMap<&'a Path, (Vec<&'a str>, Vec<&'a str>)> }
impl Edits<'_> {
    fn bytes(&self, file: &Path, at: usize) -> i64 { self.edits.iter().filter(|e| e.file == file && e.all.1 <= at).map(|e| e.bytes).sum() }
    /// The new number of a line, if it still says the same.
    fn line(&self, file: &Path, n: i64) -> Option<i64> {
        let to = n + self.edits.iter().filter(|e| e.file == file && e.last < n).map(|e| e.lines).sum::<i64>(); let Some((old, new)) = self.texts.get(file) else { return Some(to) };
        if old.get(n as usize - 1) == new.get(to as usize - 1) { Some(to) } else { give_up("a warning shows text that was edited") }
    }
    fn shift(&self, v: &mut Value) -> Option<()> {
        if v["byte_start"].is_u64() && let Some(f) = file(v) {
            for k in ["line_start", "line_end"] { let to = self.line(&f, v[k].as_i64()?); v[k] = to?.into(); } for k in ["byte_start", "byte_end"] { let x = v[k].as_i64()?; v[k] = (x + self.bytes(&f, x as usize)).into(); }
        }
        match v { Value::Array(a) => for x in a { self.shift(x)?; }, Value::Object(o) => for (k, x) in o { if k != "text" { self.shift(x)?; } }, _ => {} } Some(())
    }
    /// The message as rustc shows it, with other line numbers. `file:line:column` says which file the numbers in the margin
    /// are from.
    fn rendered(&self, text: &str) -> Option<String> {
        let plain = |l: &str| { let mut out = String::new(); let mut c = l.chars(); while let Some(x) = c.next() { if x == '\x1b' { c.find(|x| *x == 'm'); } else { out.push(x); } } out };
        let mut file = PathBuf::new(); let mut all = vec![]; // line, its plain text, width of the margin and new number in it
        for l in text.split('\n') {
            let p = plain(l); let t = p.trim_start(); let mut l = l.to_string();
            let at = t.strip_prefix("--> ").or(t.strip_prefix("::: ")).or(if t.len() == p.len() { t.split_once(": ").map(|x| x.0) } else { None });
            if let Some(at) = at && let [column, line, name] = at.rsplitn(3, ':').collect::<Vec<_>>()[..] && let (Ok(n), Ok(_)) = (line.parse::<i64>(), column.parse::<i64>()) {
                file = std::path::absolute(name).unwrap_or_default(); l = l.replacen(&format!(":{line}:{column}"), &format!(":{}:{column}", self.line(&file, n)?), 1);
            }
            let from = p.len() - t.len(); let digits = t.find(|c: char| !c.is_ascii_digit()).unwrap_or(0); let after = &t[digits..]; let after = after.trim_start();
            let number = t[..digits].parse::<i64>().ok().filter(|_| after.starts_with(['|', '~', '+', '-'])); let number = match number { Some(n) => Some(self.line(&file, n)?), None => None }; all.push((l, p.clone(), from + digits, number));
        }
        let was = all.iter().filter(|x| x.3.is_some()).map(|x| x.2).max().unwrap_or(0); let now = all.iter().filter_map(|x| x.3).map(|n| n.to_string().len()).max().unwrap_or(0);
        Some(all.iter().map(|(l, p, _, n)| {
            let margin = match n { Some(n) => format!("{n:>now$}"), None if was != now && p.len() > was && p[..was].trim().is_empty() && [" |", "-->", ":::", " = "].iter().any(|x| p[was..].starts_with(x)) => " ".repeat(now), None => return l.clone() };
            let (mut out, mut i, mut c) = (String::new(), 0, l.chars());
            while let Some(x) = c.next() { if x == '\x1b' { out.push(x); for x in c.by_ref() { out.push(x); if x == 'm' { break; } } continue; } if i == 0 { out += &margin; } if i >= was { out.push(x); } i += 1; }
            out
        }).collect::<Vec<_>>().join("\n"))
    }
}
