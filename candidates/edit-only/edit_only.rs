//! `RUSTC_WRAPPER` that recompiles only the edited functions of an executable.
//!
//! The first build is a normal one that also keeps its objects. When later only plain function bodies differ, rustc gets
//! the same crate with every other plain body blanked. It checks the edit against the real crate, compiles the edited
//! functions, and the result is linked over the kept objects. Anything else is a normal build.
#![feature(rustc_private)]
extern crate rustc_driver; extern crate rustc_errors; extern crate rustc_hir; extern crate rustc_interface; extern crate rustc_lexer;
extern crate rustc_middle; extern crate rustc_session; extern crate rustc_span;
mod source;
use rustc_driver::Compilation;
use rustc_errors::{DiagInner, emitter::Emitter, json::JsonEmitter};
use rustc_hir::{attrs::Linkage, def::DefKind, def_id::{DefId, DefIdSet, LocalDefId}};
use rustc_interface::interface::{Compiler, Config};
use rustc_middle::{mono::{CodegenUnit, CollectionMode, MonoItem, MonoItemData, MonoItemPartitions, Visibility}, ty::{self, TyCtxt}, util::Providers};
use rustc_session::{Session, config::ErrorOutputType};
use rustc_span::source_map::{FileLoader, RealFileLoader, SourceMap};
use std::{collections::{HashMap, HashSet}, fs, io::{self, Write}, path::{Path, PathBuf}, process::{Command, exit}, sync::{Arc, Mutex, OnceLock, atomic::{AtomicBool, Ordering::Relaxed}}, time::{Instant, UNIX_EPOCH}};

struct Edited { file: PathBuf, name: String, at: usize, all: (usize, usize) }
static EDITED: OnceLock<Vec<Edited>> = OnceLock::new();
static BASE: OnceLock<HashSet<String>> = OnceLock::new();
static FOUND: Mutex<Vec<LocalDefId>> = Mutex::new(Vec::new());
/// Set when the fast path cannot give the right answer. The caller then does a normal build.
static GIVE_UP: Mutex<Option<String>> = Mutex::new(None);
static MESSAGES: Mutex<Vec<u8>> = Mutex::new(Vec::new());
static NOISY: AtomicBool = AtomicBool::new(false);
static READ: Mutex<Vec<(PathBuf, Vec<u8>)>> = Mutex::new(Vec::new());
static LAPS: Mutex<Vec<(&str, Instant)>> = Mutex::new(Vec::new());

fn give_up<T>(why: impl Into<String>) -> Option<T> { GIVE_UP.lock().unwrap().get_or_insert(why.into()); None }
fn lap(what: &'static str) { LAPS.lock().unwrap().push((what, Instant::now())); }
fn log(s: &str) {
    let Some(p) = std::env::var_os("EDIT_ONLY_LOG") else { return };
    let l = LAPS.lock().unwrap(); let t: String = l.windows(2).map(|w| format!(" {} {:.1}", w[1].0, (w[1].1 - w[0].1).as_secs_f64() * 1e3)).collect();
    if let Ok(mut f) = fs::OpenOptions::new().append(true).create(true).open(p) { let _ = writeln!(f, "{s} |{t}"); }
}
fn defaults() -> &'static Providers { &rustc_interface::DEFAULT_QUERY_PROVIDERS }
fn put(p: PathBuf, items: &[String]) -> io::Result<()> { fs::write(p, items.iter().map(|x| format!("{x}\0")).collect::<String>()) }
fn get(p: PathBuf) -> Option<Vec<String>> { Some(fs::read_to_string(p).ok()?.split_terminator('\0').map(String::from).collect()) }

// ---- What rustc reads

/// Hands out the prepared text of source files and remembers what was read.
struct Loader(HashMap<PathBuf, String>);
impl FileLoader for Loader {
    fn file_exists(&self, p: &Path) -> bool { RealFileLoader.file_exists(p) }
    fn current_directory(&self) -> io::Result<PathBuf> { RealFileLoader.current_directory() }
    fn read_binary_file(&self, p: &Path) -> io::Result<Arc<[u8]>> { let b = RealFileLoader.read_binary_file(p)?; READ.lock().unwrap().push((std::path::absolute(p)?, b.to_vec())); Ok(b) }
    fn read_file(&self, p: &Path) -> io::Result<String> {
        let q = std::path::absolute(p)?; if let Some(s) = self.0.get(&q) { return Ok(s.clone()); }
        let s = RealFileLoader.read_file(p)?; READ.lock().unwrap().push((q, s.clone().into_bytes())); Ok(s)
    }
}

// ---- What rustc reports

struct Buffer;
impl Write for Buffer { fn write(&mut self, b: &[u8]) -> io::Result<usize> { MESSAGES.lock().unwrap().extend(b); Ok(b.len()) } fn flush(&mut self) -> io::Result<()> { Ok(()) } }
/// Keeps messages about the edited functions. Blanked bodies cause false warnings elsewhere, and errors elsewhere need a full build.
struct Filter { inner: JsonEmitter, map: Arc<SourceMap>, edit: bool }
impl Emitter for Filter {
    fn source_map(&self) -> Option<&SourceMap> { Some(&self.map) }
    fn emit_diagnostic(&mut self, d: DiagInner) {
        NOISY.store(true, Relaxed); if !self.edit { return self.inner.emit_diagnostic(d); }
        let Some(span) = d.span.primary_span() else { if d.is_error() { self.inner.emit_diagnostic(d); } return };
        let p = self.map.lookup_byte_offset(span.source_callsite().lo()); let at = p.pos.0 as usize; let file = local(&p.sf);
        if EDITED.get().unwrap().iter().any(|e| Some(&e.file) == file.as_ref() && (e.all.0..=e.all.1).contains(&at)) { self.inner.emit_diagnostic(d); }
        else if d.is_error() { let _: Option<()> = give_up("error outside the edited functions"); }
    }
    fn emit_artifact_notification(&mut self, p: &Path, t: &str) { if !self.edit { self.inner.emit_artifact_notification(p, t); } }
    fn emit_future_breakage_report(&mut self, d: Vec<DiagInner>) { NOISY.store(true, Relaxed); if !self.edit { self.inner.emit_future_breakage_report(d); } }
}
fn local(f: &rustc_span::SourceFile) -> Option<PathBuf> { std::path::absolute(f.name.clone().into_local_path()?).ok() }

// ---- What rustc compiles

fn is_edited(tcx: TyCtxt<'_>, id: DefId) -> bool {
    if !id.is_local() { return false; }
    let root = tcx.typeck_root_def_id(id); let Some(name) = tcx.opt_item_name(root) else { return false }; let e = EDITED.get().unwrap();
    if !e.iter().any(|e| e.name == name.as_str()) { return false; }
    let Some(span) = tcx.def_ident_span(root) else { return false };
    let p = tcx.sess.source_map().lookup_byte_offset(span.lo()); let file = local(&p.sf);
    e.iter().any(|e| e.at == p.pos.0 as usize && Some(&e.file) == file.as_ref())
}
/// Full build: nothing is private to one object, so a later edit can refer to it.
fn shared<'tcx>(tcx: TyCtxt<'tcx>, _: ()) -> MonoItemPartitions<'tcx> {
    let all = (defaults().queries.collect_and_partition_mono_items)(tcx, ());
    let units: Vec<CodegenUnit<'tcx>> = all.codegen_units.iter().map(|old| {
        let mut u = CodegenUnit::new(old.name()); if old.is_primary() { u.make_primary(); }
        for (i, d) in old.items() { let mut d = *d; if !d.inlined && d.linkage == Linkage::Internal { d.linkage = Linkage::External; d.visibility = Visibility::Hidden; } u.items_mut().insert(*i, d); }
        u.compute_size_estimate(); u
    }).collect();
    MonoItemPartitions { codegen_units: Box::leak(units.into_boxed_slice()), all_mono_items: all.all_mono_items }
}
/// Must this be compiled again? A symbol name does not reveal changed closure captures, so anything built from an edited
/// closure must. Everything else comes from the kept objects if they have it.
fn stale<'tcx>(tcx: TyCtxt<'tcx>, f: ty::Instance<'tcx>) -> bool {
    let own = |t: ty::Ty<'tcx>| t.walk().any(|a| match a.kind() { ty::GenericArgKind::Type(t) => match t.kind() {
        ty::Closure(d, _) | ty::Coroutine(d, _) | ty::CoroutineClosure(d, _) | ty::CoroutineWitness(d, _) | ty::FnDef(d, _) => is_edited(tcx, *d), _ => false }, _ => false });
    is_edited(tcx, f.def_id()) || f.args.types().any(own) || !BASE.get().unwrap().contains(tcx.symbol_name(f).name)
}
/// The edited functions and what they need, found with the same queries as rustc's own collector.
fn patch<'tcx>(tcx: TyCtxt<'tcx>, _: ()) -> MonoItemPartitions<'tcx> {
    let fail = |why: String| -> ! { let _: Option<()> = give_up(why.clone()); tcx.dcx().fatal(why) };
    let mut unit = CodegenUnit::new(rustc_span::Symbol::intern("edit")); unit.make_primary();
    let (mut seen, mut noted, mut ids) = (HashSet::new(), HashSet::new(), DefIdSet::default());
    let mut todo: Vec<(MonoItem<'tcx>, CollectionMode)> = vec![];
    for d in FOUND.lock().unwrap().iter().filter(|d| !tcx.is_typeck_child(d.to_def_id())) {
        if tcx.generics_of(*d).requires_monomorphization(tcx) { fail("edited function is generic".into()); }
        todo.push((MonoItem::Fn(ty::Instance::mono(tcx, d.to_def_id())), CollectionMode::UsedItems));
    }
    while let Some((item, mode)) = todo.pop() {
        let used = mode == CollectionMode::UsedItems;
        if seen.contains(&item) || !(if used { seen.insert(item) } else { noted.insert(item) }) { continue; }
        let f = match item {
            MonoItem::Fn(f) => f,
            _ if BASE.get().unwrap().contains(item.symbol_name(tcx).name) => continue,
            _ => fail(format!("static {} is not in the kept objects", item.symbol_name(tcx).name)),
        };
        if !stale(tcx, f) { continue; }
        tcx.ensure_ok().check_mono_item(f);
        let Ok((uses, mentions)) = tcx.items_of_instance((f, mode)) else { fail("instantiation failed".into()) };
        todo.extend(mentions.iter().map(|i| (i.node, CollectionMode::MentionedItems))); todo.extend(uses.iter().map(|i| (i.node, CollectionMode::UsedItems)));
        if !used { continue; }
        if let Some(l) = tcx.typeck_root_def_id(f.def_id()).as_local() && let Some(b) = tcx.hir_maybe_body_owned_by(l)
            && tcx.sess.source_map().span_to_snippet(b.value.span).is_ok_and(|s| s.len() > 1 && s[1..s.len() - 1].trim() == source::STUB) { fail(format!("{} is needed but blanked", tcx.def_path_str(f.def_id()))); }
        ids.insert(f.def_id());
        // Only the edited functions replace something. Everything else stays private to this object.
        let root = is_edited(tcx, f.def_id()) && !tcx.is_typeck_child(f.def_id());
        let (linkage, visibility) = if root { (Linkage::External, Visibility::Hidden) } else { (Linkage::Internal, Visibility::Default) };
        unit.items_mut().insert(item, MonoItemData { inlined: !root, linkage, visibility, size_estimate: item.size_estimate(tcx) });
    }
    tcx.dcx().abort_if_errors(); unit.compute_size_estimate(); lap("collect");
    MonoItemPartitions { codegen_units: Box::leak(vec![unit].into_boxed_slice()), all_mono_items: Box::leak(Box::new(ids)) }
}
struct Driver { edit: bool, files: HashMap<PathBuf, String> }
impl rustc_driver::Callbacks for Driver {
    fn config(&mut self, c: &mut Config) {
        let edit = self.edit; c.file_loader = Some(Box::new(Loader(std::mem::take(&mut self.files)))); c.opts.trimmed_def_paths = true;
        let ErrorOutputType::Json { pretty, json_rendered, color_config } = c.opts.error_format else { unreachable!("checked by plan()") };
        c.psess_created = Some(Box::new(move |s| {
            let map = s.clone_source_map(); let out: Box<dyn Write + Send> = if edit { Box::new(Buffer) } else { Box::new(io::stderr()) };
            s.dcx().set_emitter(Box::new(Filter { inner: JsonEmitter::new(out, Some(map.clone()), pretty, json_rendered, color_config), map, edit }));
        }));
        c.override_queries = Some(if !edit { |_: &Session, p: &mut Providers| p.queries.collect_and_partition_mono_items = shared } else { |_: &Session, p: &mut Providers| {
            p.queries.collect_and_partition_mono_items = patch;
            p.hooks.should_codegen_locally = |tcx, f| (defaults().hooks.should_codegen_locally)(tcx, f) && stale(tcx, f);
            p.queries.entry_fn = |_, _| None;
            p.queries.is_reachable_non_generic = |tcx: TyCtxt<'_>, d: LocalDefId| is_edited(tcx, d.to_def_id()) && !tcx.is_typeck_child(d.to_def_id());
        } });
    }
    fn after_expansion<'tcx>(&mut self, c: &Compiler, tcx: TyCtxt<'tcx>) -> Compilation {
        if !self.edit { return Compilation::Continue; }
        lap("expand"); let n = tcx.definitions_untracked().num_definitions();
        let all: Vec<LocalDefId> = (0..n).map(|i| LocalDefId { local_def_index: rustc_hir::def_id::DefIndex::from_usize(i) })
            .filter(|d| (matches!(tcx.def_kind(*d), DefKind::Fn | DefKind::AssocFn) || tcx.is_typeck_child(d.to_def_id())) && is_edited(tcx, d.to_def_id())).collect();
        if all.iter().filter(|d| !tcx.is_typeck_child(d.to_def_id())).count() != EDITED.get().unwrap().len() { let _: Option<()> = give_up("edited function not found, perhaps not compiled in this configuration"); return Compilation::Stop; }
        *FOUND.lock().unwrap() = all.clone(); let mut modules = vec![]; lap("find");
        for d in all {
            if !tcx.is_typeck_child(d.to_def_id()) {
                tcx.ensure_ok().check_unsafety(d); tcx.ensure_ok().mir_borrowck(d); tcx.ensure_ok().check_transmutes(d);
                let m = tcx.parent_module_from_def_id(d); if !modules.contains(&m) { modules.push(m); }
            }
            tcx.ensure_ok().has_ffi_unwind_calls(d); tcx.ensure_ok().check_liveness(d); tcx.ensure_ok().mir_drops_elaborated_and_const_checked(d);
        }
        lap("check");
        // As in a normal build, errors so far suppress lints.
        if tcx.dcx().has_errors_excluding_lint_errors().is_none() { for m in modules { tcx.ensure_ok().check_mod_attrs(m); tcx.ensure_ok().check_mod_unstable_api_usage(m); tcx.ensure_ok().check_mod_privacy(m); tcx.ensure_ok().lint_mod(m); } }
        tcx.dcx().abort_if_errors(); lap("module rules"); let b = &*c.codegen_backend;
        rustc_interface::Linker::codegen_and_build_linker(tcx, b).link(&c.sess, None, b); lap("compile"); Compilation::Stop
    }
}

// ---- Kept objects

/// Symbols other objects can refer to, from the symbol table of a 64-bit little-endian ELF object.
fn exported(b: &[u8], out: &mut Vec<String>) -> Option<()> {
    let n = |at: usize, len: usize| -> Option<usize> { Some(b.get(at..at + len)?.iter().rev().fold(0, |a, &x| a << 8 | x as usize)) };
    if b.get(..6)? != b"\x7fELF\x02\x01" { return None; }
    let (shoff, count) = (n(40, 8)?, n(60, 2)?);
    for i in 0..count {
        let h = shoff + i * 64; if n(h + 4, 4)? != 2 { continue; }
        let (off, size, strings) = (n(h + 24, 8)?, n(h + 32, 8)?, n(shoff + n(h + 40, 4)? * 64 + 24, 8)?);
        for s in (off..off + size).step_by(24) {
            if n(s + 4, 1)? >> 4 == 0 || n(s + 6, 2)? == 0 { continue; }
            let a = strings + n(s, 4)?; out.push(String::from_utf8(b[a..a + b[a..].iter().position(|&c| c == 0)?].to_vec()).ok()?);
        }
    }
    Some(())
}
/// Library search path of a linked ELF file. Linker wrappers such as the Nix one add entries of their own.
fn runpath(b: &[u8]) -> Option<String> {
    let n = |at: usize, len: usize| -> Option<usize> { Some(b.get(at..at + len)?.iter().rev().fold(0, |a, &x| a << 8 | x as usize)) }; let shoff = n(40, 8)?;
    let h = (0..n(60, 2)?).map(|i| shoff + i * 64).find(|h| n(h + 4, 4) == Some(6))?; let (off, size, strings) = (n(h + 24, 8)?, n(h + 32, 8)?, n(shoff + n(h + 40, 4)? * 64 + 24, 8)?);
    let d = (off..off + size).step_by(16).find(|d| n(*d, 8) == Some(29))?; let a = strings + n(d + 8, 8)?; String::from_utf8(b[a..a + b[a..].iter().position(|&c| c == 0)?].to_vec()).ok()
}
fn find(tool: &str) -> Option<PathBuf> { std::env::split_paths(&std::env::var_os("PATH")?).map(|d| d.join(tool)).filter(|p| p.is_file()).filter(|p| fs::read(p).is_ok_and(|b| b.starts_with(b"\x7fELF"))).next() }
/// rustc runs this as the linker of a full build: link as usual with mold, then keep the inputs and the direct command.
fn as_linker(state: &Path, args: Vec<String>) -> ! {
    let r = Command::new("cc").args(&args).args(["-fuse-ld=mold", "-v"]).output().expect("cc"); let err = String::from_utf8_lossy(&r.stderr);
    if !r.status.success() { eprint!("{err}"); exit(r.status.code().unwrap_or(1)); }
    let keep = || -> Option<()> {
        let mold = find("mold")?; let obj = state.join("obj"); fs::create_dir_all(&obj).ok()?; let mut names = HashMap::new(); let mut symbols = vec![];
        for (i, a) in args.iter().enumerate().filter(|(_, a)| Path::new(a).is_file()) {
            let p = Path::new(a); let temporary = a.ends_with(".rcgu.o") || p.parent()?.file_name()?.to_str()?.starts_with("rustc"); if !temporary { continue; }
            let k = obj.join(format!("{i}-{}", p.file_name()?.to_str()?)); if fs::hard_link(p, &k).is_err() { fs::copy(p, &k).ok()?; }
            if a.ends_with(".rcgu.o") { exported(&fs::read(&k).ok()?, &mut symbols)?; } names.insert(a.clone(), k.to_str()?.to_string());
        }
        let line = err.lines().filter(|l| l.starts_with(' ') && l.contains("collect2")).last()?; let mut words = line.split_whitespace().skip(1); let mut l = vec![mold.to_str()?.to_string()];
        while let Some(w) = words.next() { if w == "-plugin" { words.next(); } else if !w.starts_with("-plugin-opt") && !w.starts_with("-fuse-ld") { l.push(names.get(w).cloned().unwrap_or(w.into())); } }
        while let Some(i) = l.iter().position(|x| x == "-rpath") { l.drain(i..i + 2); }
        let o = l.iter().position(|x| x == "-o")? + 1; let real = l[o].clone(); let whole = fs::read(&real).ok()?; if let Some(r) = runpath(&whole) { l.extend(["-rpath".into(), r]); } let trial = state.join("trial"); l[o] = trial.to_str()?.into();
        // The direct command must reproduce the binary exactly before anything relies on it.
        if !Command::new(&l[0]).args(&l[1..]).status().ok()?.success() || fs::read(&trial).ok()? != whole { return None; }
        fs::remove_file(&trial).ok()?; let first = l.iter().position(|x| names.values().any(|n| n == x))?; l[o] = real;
        l.insert(first, state.join("edit.o").to_str()?.into()); l.push("--allow-multiple-definition".into());
        symbols.sort(); put(state.join("symbols"), &symbols).ok()?; put(state.join("link"), &l).ok()
    };
    keep(); exit(0)
}

// ---- Deciding

#[derive(Clone)]
struct Plan { state: PathBuf, key: Vec<String>, rustc: String, args: Vec<String>, out: PathBuf }
fn plan(a: &[String]) -> Option<Plan> {
    let (rustc, args) = (a[0].clone(), a[1..].to_vec());
    let after = |k: &str| args.iter().position(|x| x == k).and_then(|i| args.get(i + 1)).cloned();
    let codegen = |k: &str| args.iter().find_map(|x| x.strip_prefix(k).map(String::from));
    if after("--crate-type")? != "bin" || !args.iter().any(|x| x == "--error-format=json") || !args.iter().any(|x| x.starts_with("--emit=") && x.contains("link")) || args.iter().any(|x| x == "--test" || x.contains("linker=") || x.contains("fuse-ld") && !x.contains("fuse-ld=mold") || x == "--target") { return None; }
    codegen("incremental=")?; let name = format!("{}{}", after("--crate-name")?.replace('-', "_"), codegen("extra-filename=").unwrap_or_default()); let dir = PathBuf::from(after("--out-dir")?); find("mold")?;
    let stamp = |p: &Path| fs::metadata(p).ok().and_then(|m| Some(format!("{} {} {}", p.display(), m.len(), m.modified().ok()?.duration_since(UNIX_EPOCH).ok()?.as_nanos())));
    let mut key = vec![std::env::current_dir().ok()?.to_str()?.to_string(), stamp(&std::env::current_exe().ok()?)?, stamp(&fs::canonicalize(find_any(&rustc)?).ok()?)?]; key.extend(args.iter().cloned());
    for x in args.iter().filter_map(|x| x.split_once('=')).filter(|(_, p)| p.ends_with(".rlib") || p.ends_with(".so") || p.ends_with(".rmeta")) { key.push(stamp(Path::new(x.1))?); }
    // rustc records variables read by env!, but procedural macros can read any of these unrecorded.
    let mut vars: Vec<String> = std::env::vars().filter(|(k, _)| (k.starts_with("CARGO_") || k == "OUT_DIR" || k == "RUSTC_BOOTSTRAP") && k != "CARGO_MAKEFLAGS").map(|(k, v)| format!("{k}={v}")).collect(); vars.sort(); key.extend(vars);
    Some(Plan { state: dir.parent()?.join("edit-only").join(&name), out: dir.join(&name), key, rustc, args })
}
fn find_any(tool: &str) -> Option<PathBuf> { if tool.contains('/') { return Some(tool.into()); } std::env::split_paths(&std::env::var_os("PATH")?).map(|d| d.join(tool)).find(|p| p.is_file()) }

/// Some(exit code) if the edit was handled.
fn fast(p: &Plan) -> Option<i32> {
    let Ok(current) = fs::read_to_string(p.state.join("current")) else { return give_up("no kept build for this command") }; let p = &Plan { state: p.state.join(current), ..p.clone() };
    if get(p.state.join("key")).as_ref() != Some(&p.key) { return give_up("no kept build for this command"); }
    let paths = get(p.state.join("sources"))?; let (mut files, mut edited) = (HashMap::new(), vec![]);
    for (i, path) in paths.iter().enumerate() {
        let (old, new) = (fs::read(p.state.join(format!("source-{i}"))).ok()?, fs::read(path).ok()?); let path = PathBuf::from(path);
        if path.extension().is_none_or(|e| e != "rs") { if old != new { return give_up(format!("{} changed", path.display())); } continue; }
        let (old, new) = (String::from_utf8(old).ok()?, String::from_utf8(new).ok()?);
        if new.contains('\r') || new.starts_with('\u{feff}') { return give_up("source text that rustc normalizes"); }
        let keep = if old == new { vec![] } else { let Some(c) = source::changed(&old, &new) else { return give_up(format!("{} changed outside plain function bodies", path.display())) }; c };
        let f = source::functions(&new); for &k in &keep { edited.push(Edited { file: path.clone(), name: f[k].name.clone(), at: f[k].at, all: f[k].all }); }
        files.insert(path, source::blank(&new, &f, &keep));
    }
    if edited.is_empty() { return give_up("nothing changed"); }
    let names: Vec<String> = edited.iter().map(|e| e.name.clone()).collect(); EDITED.set(edited).ok()?; BASE.set(get(p.state.join("symbols"))?.into_iter().collect()).ok()?;
    let (link, root, object) = (get(p.state.join("link"))?, get(p.state.join("sysroot"))?.pop()?, p.state.join("edit.o")); lap("prepare");
    let mut args = vec!["rustc".to_string()]; let mut i = 0;
    while i < p.args.len() { // one object, no incremental state and no other outputs
        let x = &p.args[i]; let next = p.args.get(i + 1).map_or("", |s| s);
        if x == "-C" && ["incremental=", "extra-filename=", "codegen-units="].iter().any(|k| next.starts_with(k)) || x == "--out-dir" { i += 2; continue; }
        if !x.starts_with("--emit") && !x.starts_with("-Clink-arg") { args.push(x.clone()); } i += 1;
    }
    args.extend(["--sysroot", &root, "--emit=obj", "-o", object.to_str()?, "-Ccodegen-units=1"].map(String::from)); let _ = fs::remove_file(&object);
    let done = rustc_driver::catch_fatal_errors(|| rustc_driver::run_compiler(&args, &mut Driver { edit: true, files })).is_ok();
    if GIVE_UP.lock().unwrap().is_some() { return None; }
    let m = MESSAGES.lock().unwrap().clone(); if !done { let _ = io::stderr().write_all(&m); log(&format!("edit failed {names:?}")); return Some(1); }
    lap("close"); let r = Command::new(&link[0]).args(&link[1..]).output().ok()?; if !r.status.success() { return give_up(format!("link failed: {}", String::from_utf8_lossy(&r.stderr))); }
    fs::copy(p.state.join("dep-info"), p.out.with_file_name(format!("{}.d", p.out.file_name()?.to_str()?))).ok()?;
    let _ = io::stderr().write_all(&m); lap("link"); log(&format!("edit {names:?}")); Some(0)
}
/// A normal build that keeps what later edits need. Its state replaces the previous one only after success.
fn full(p: &Plan) -> i32 {
    let (root, id) = (p.state.clone(), format!("{}", UNIX_EPOCH.elapsed().unwrap().as_nanos())); let p = &Plan { state: root.join(&id), ..p.clone() }; let _ = fs::create_dir_all(&p.state);
    let code = full_in(p, &root, &id); if fs::read_to_string(root.join("current")).ok().as_ref() != Some(&id) { let _ = fs::remove_dir_all(&p.state); } code
}
fn full_in(p: &Plan, home: &Path, id: &str) -> i32 {
    READ.lock().unwrap().clear(); NOISY.store(false, Relaxed); LAPS.lock().unwrap().clear(); lap("");
    let mine = || -> Option<String> {
        let v = Command::new(&p.rustc).arg("-vV").output().ok()?; if String::from_utf8(v.stdout).ok()?.trim() != env!("EDIT_ONLY_RUSTC").trim() { return give_up("built for another rustc"); }
        Some(String::from_utf8(Command::new(&p.rustc).args(["--print", "sysroot"]).output().ok()?.stdout).ok()?.trim().into())
    };
    let Some(root) = mine() else { return plain(&p.rustc, &p.args) };
    let mut args = vec!["rustc".to_string()]; args.extend(p.args.iter().cloned()); args.extend(["--sysroot".into(), root.clone(), format!("-Clinker={}", std::env::current_exe().unwrap().display())]);
    // SAFETY: no other thread runs yet, or the earlier compilation has ended.
    unsafe { std::env::set_var("EDIT_ONLY_LINK", &p.state) };
    let done = rustc_driver::catch_fatal_errors(|| rustc_driver::run_compiler(&args, &mut Driver { edit: false, files: HashMap::new() })).is_ok(); if !done { lap("full"); log(&format!("full failed: {}", GIVE_UP.lock().unwrap().clone().unwrap_or_default())); return 1; }
    let keep = || -> Option<()> {
        if NOISY.load(Relaxed) { return give_up("the full build had warnings, which would have to be repeated"); }
        if !p.state.join("link").exists() { return give_up("direct link did not reproduce the binary"); }
        let read = READ.lock().unwrap(); let mut paths = vec![];
        for (i, (f, b)) in read.iter().enumerate() { fs::write(p.state.join(format!("source-{i}")), b).ok()?; paths.push(f.to_str()?.to_string()); }
        fs::copy(p.out.with_file_name(format!("{}.d", p.out.file_name()?.to_str()?)), p.state.join("dep-info")).ok()?;
        put(p.state.join("sources"), &paths).ok()?; put(p.state.join("sysroot"), &[root]).ok()?; put(p.state.join("key"), &p.key).ok()?;
        let old = fs::read_to_string(home.join("current")).ok(); fs::write(home.join("next"), id).ok()?; fs::rename(home.join("next"), home.join("current")).ok()?;
        if let Some(o) = old { let _ = fs::remove_dir_all(home.join(o)); } Some(())
    };
    let why = GIVE_UP.lock().unwrap().take().unwrap_or_default(); let kept = keep().is_some(); lap("full");
    log(&format!("full: {why}{}", if kept { String::new() } else { format!("; not kept: {:?}", GIVE_UP.lock().unwrap()) })); 0
}
fn plain(rustc: &str, args: &[String]) -> i32 { Command::new(rustc).args(args).status().expect("rustc").code().unwrap_or(1) }
fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect(); if let Some(s) = std::env::var_os("EDIT_ONLY_LINK") { as_linker(Path::new(&s), a); }
    let Some(p) = plan(&a) else { exit(plain(&a[0], &a[1..])) };
    lap(""); rustc_driver::install_ice_hook("https://github.com/rust-lang/rust/issues", |_| ());
    if let Some(code) = fast(&p) { exit(code); } exit(full(&p))
}
