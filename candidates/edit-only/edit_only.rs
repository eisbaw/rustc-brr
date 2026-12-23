//! `RUSTC_WRAPPER` that recompiles only the edited functions of an executable.
//!
//! This is the compiler side. `client.rs` is the wrapper Cargo runs. The first build is a normal one that also keeps its objects. When later only plain function bodies differ, rustc gets
//! the same crate with every other plain body blanked. It checks the edit against the real crate, compiles the edited
//! functions, and the result is linked over the kept objects. Anything else is a normal build.
#![feature(rustc_private, thread_local)]
extern crate rustc_ast; extern crate rustc_ast_passes; extern crate rustc_builtin_macros; extern crate rustc_codegen_ssa; extern crate rustc_data_structures; extern crate rustc_driver; extern crate rustc_errors; extern crate rustc_expand; extern crate rustc_feature; extern crate rustc_hir; extern crate rustc_interface; extern crate rustc_lexer; extern crate rustc_lint;
extern crate rustc_metadata; extern crate rustc_middle; extern crate rustc_parse; extern crate rustc_resolve; extern crate rustc_session; extern crate rustc_span; extern crate serde_json; extern crate smallvec;
mod elf; mod library; mod memory; mod patch; mod plain; mod plan; mod snapshot; mod source; mod warnings;
use plan::{Plan, get, inputs, plan, put};
use rustc_data_structures::steal::Steal;
use rustc_driver::Compilation;
use rustc_errors::{DiagInner, emitter::Emitter, json::JsonEmitter};
use rustc_hir::{attrs::Linkage, def::DefKind, def_id::{DefId, DefIdSet, LocalDefId}, definitions::DefPathData};
use rustc_interface::interface::{Compiler, Config};
use rustc_middle::{mono::{CodegenUnit, CollectionMode, MonoItem, MonoItemData, MonoItemPartitions, Visibility}, ty::{self, TyCtxt, TypeVisitableExt}, util::Providers};
use source::Kept;
use rustc_session::{Session, config::ErrorOutputType};
use rustc_span::source_map::{FileLoader, RealFileLoader, SourceMap};
use plain::FACTS;
use std::{collections::{HashMap, HashSet}, fs, io::{self, Write}, path::{Path, PathBuf}, process::{Stdio, Command, exit}, sync::{Arc, Mutex, OnceLock, atomic::{AtomicBool, Ordering::Relaxed}}, time::{Instant, UNIX_EPOCH}};

struct Edited { file: PathBuf, name: String, at: usize, all: (usize, usize) }
static EDITED: OnceLock<Vec<Edited>> = OnceLock::new();
static BASE: OnceLock<HashSet<String>> = OnceLock::new();
/// Closures of the full build: path, and an encoding of what the closure captures, its kind and its signature.
static OLD_CLOSURES: OnceLock<HashMap<String, String>> = OnceLock::new();
/// Names of all plain functions. The compiler does not see their bodies, unless they are edited.
static BLANK: OnceLock<HashSet<(PathBuf, usize)>> = OnceLock::new();
/// State of the kept build that an edit starts from.
static KEPT: OnceLock<PathBuf> = OnceLock::new();
static FOUND: Mutex<Vec<LocalDefId>> = Mutex::new(Vec::new());
/// Set when the fast path cannot give the right answer. The caller then does a normal build.
static GIVE_UP: Mutex<Option<String>> = Mutex::new(None);
static MESSAGES: Mutex<Vec<u8>> = Mutex::new(Vec::new());
static NOISY: AtomicBool = AtomicBool::new(false);
/// Files that were read, their content, and whether they can only be compared as a whole.
static READ: Mutex<Vec<(PathBuf, Vec<u8>, bool)>> = Mutex::new(Vec::new());
/// The library that gets a full build.
static FULL: Mutex<Option<Plan>> = Mutex::new(None);
static LAPS: Mutex<Vec<(&str, Instant)>> = Mutex::new(Vec::new());

fn give_up<T>(why: impl Into<String>) -> Option<T> { GIVE_UP.lock().unwrap().get_or_insert(why.into()); None }
fn lap(what: &'static str) { LAPS.lock().unwrap().push((what, Instant::now())); }
fn log(s: &str) {
    let Some(p) = std::env::var_os("EDIT_ONLY_LOG") else { return };
    let l = LAPS.lock().unwrap(); let t: String = l.windows(2).map(|w| format!(" {} {:.1}", w[1].0, (w[1].1 - w[0].1).as_secs_f64() * 1e3)).collect();
    if let Ok(mut f) = fs::OpenOptions::new().append(true).create(true).open(p) { let _ = writeln!(f, "{s} |{t}"); }
}
fn defaults() -> &'static Providers { &rustc_interface::DEFAULT_QUERY_PROVIDERS }

// ---- What rustc reads

/// Hands out the prepared text of source files and remembers what else was read.
struct Loader(HashMap<PathBuf, String>);
impl FileLoader for Loader {
    fn file_exists(&self, p: &Path) -> bool { RealFileLoader.file_exists(p) }
    fn current_directory(&self) -> io::Result<PathBuf> { RealFileLoader.current_directory() }
    fn read_binary_file(&self, p: &Path) -> io::Result<Arc<[u8]>> { let b = RealFileLoader.read_binary_file(p)?; READ.lock().unwrap().push((std::path::absolute(p)?, b.to_vec(), true)); Ok(b) }
    fn read_file(&self, p: &Path) -> io::Result<String> {
        let q = std::path::absolute(p)?; if let Some(s) = self.0.get(&q) { return Ok(s.clone()); }
        let s = RealFileLoader.read_file(p)?; let exact = q.extension().is_none_or(|e| e != "rs"); READ.lock().unwrap().push((q, s.clone().into_bytes(), exact)); Ok(s)
    }
}

// ---- What rustc reports

struct Buffer;
impl Write for Buffer { fn write(&mut self, b: &[u8]) -> io::Result<usize> { MESSAGES.lock().unwrap().extend(b); Ok(b.len()) } fn flush(&mut self) -> io::Result<()> { Ok(()) } }
/// Keeps messages about the edited functions. Blanked bodies cause false warnings elsewhere, and errors elsewhere need a full build.
struct Filter { inner: JsonEmitter, map: Arc<SourceMap>, edit: bool }
impl Filter {
    fn edited(&self, d: &DiagInner) -> bool {
        let Some(span) = d.span.primary_span() else { return false }; let p = self.map.lookup_byte_offset(span.source_callsite().lo()); let (at, file) = (p.pos.0 as usize, local(&p.sf));
        EDITED.get().is_some_and(|e| e.iter().any(|e| Some(&e.file) == file.as_ref() && (e.all.0..=e.all.1).contains(&at)))
    }
}
impl Emitter for Filter {
    fn source_map(&self) -> Option<&SourceMap> { Some(&self.map) }
    fn emit_diagnostic(&mut self, d: DiagInner) {
        if !self.edit { return self.inner.emit_diagnostic(d); }
        let Some(span) = d.span.primary_span() else { if d.is_error() || d.level() == rustc_errors::Level::FailureNote { self.inner.emit_diagnostic(d); } return };
        let p = self.map.lookup_byte_offset(span.source_callsite().lo());
        if self.edited(&d) { self.inner.emit_diagnostic(d); }
        else if !d.is_error() { warnings::saw(&self.map, &d); }
        else { let _: Option<()> = give_up(format!("error outside the edited functions, on line {} of {}: {}", p.sf.lookup_line(p.sf.relative_position(d.span.primary_span().unwrap().lo())).map_or(0, |l| l + 1), p.sf.name.prefer_local_unconditionally(), d.messages.first().map_or(String::new(), |m| format!("{:?}", m.0)))); }
    }
    fn emit_artifact_notification(&mut self, p: &Path, t: &str) {
        // Cargo starts the users of a library on this message.
        if t == "metadata" && let Some(p) = FULL.lock().unwrap().as_ref() { let _ = p.record(false, false); }
        if !self.edit { self.inner.emit_artifact_notification(p, t); } }
    fn emit_future_breakage_report(&mut self, d: Vec<DiagInner>) { NOISY.store(true, Relaxed); if !self.edit { return self.inner.emit_future_breakage_report(d); }
        if d.iter().any(|d| self.edited(d)) { let _: Option<()> = give_up("a report for later compilers"); }
    }
}
fn local(f: &rustc_span::SourceFile) -> Option<PathBuf> { std::path::absolute(f.name.clone().into_local_path()?).ok() }

// ---- What rustc compiles

fn is_edited(tcx: TyCtxt<'_>, id: DefId) -> bool {
    if !id.is_local() { return false; }
    // Closures, constants and imports in a body belong to its function.
    let mut root = id; while !matches!(tcx.def_kind(root), DefKind::Fn | DefKind::AssocFn) { let Some(p) = tcx.opt_parent(root) else { return false }; root = p; }
    let Some(name) = tcx.opt_item_name(root) else { return false }; let e = EDITED.get().unwrap();
    if !e.iter().any(|e| e.name == name.as_str()) { return false; }
    let Some(span) = tcx.def_ident_span(root) else { return false };
    let p = tcx.sess.source_map().lookup_byte_offset(span.lo()); let file = local(&p.sf);
    e.iter().any(|e| e.at == p.pos.0 as usize && Some(&e.file) == file.as_ref())
}
/// Everything about a closure that code built from it depends on, apart from the closure's own body.
fn closure<'tcx>(tcx: TyCtxt<'tcx>, d: DefId) -> Option<(String, String)> {
    let t = tcx.type_of(d).instantiate_identity().skip_norm_wip(); let ty::Closure(_, a) = t.kind() else { return None }; let c = a.as_closure();
    let all = tcx.erase_and_anonymize_regions(ty::Ty::new_tup(tcx, &[c.kind_ty(), c.sig_as_fn_ptr_ty(), c.tupled_upvars_ty()])); if all.has_param() || all.has_infer() { return None; }
    Some((tcx.def_path(d).to_string_no_crate_verbose(), tcx.symbol_name(ty::Instance::resolve_drop_glue(tcx, all)).name.to_string()))
}
/// Can code built from this closure be kept? Then the closure's new body takes the place of the old one.
fn same<'tcx>(tcx: TyCtxt<'tcx>, d: DefId, a: ty::GenericArgsRef<'tcx>) -> bool {
    closure(tcx, d).is_some_and(|(p, c)| OLD_CLOSURES.get().unwrap().get(&p) == Some(&c)) && BASE.get().unwrap().contains(tcx.symbol_name(ty::Instance::new_raw(d, tcx.erase_and_anonymize_regions(a))).name)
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
/// closure must, unless they are the same as before. Everything else comes from the kept objects if they have it.
fn stale<'tcx>(tcx: TyCtxt<'tcx>, f: ty::Instance<'tcx>) -> bool {
    let own = |t: ty::Ty<'tcx>| t.walk().any(|a| match a.kind() { ty::GenericArgKind::Type(t) => match t.kind() {
        ty::Closure(d, a) => is_edited(tcx, *d) && !same(tcx, *d, a), ty::Coroutine(d, _) | ty::CoroutineClosure(d, _) | ty::CoroutineWitness(d, _) | ty::FnDef(d, _) => is_edited(tcx, *d), _ => false }, _ => false });
    is_edited(tcx, f.def_id()) || f.args.types().any(own) || !BASE.get().unwrap().contains(tcx.symbol_name(f).name)
}
/// The edited functions and what they need, found with the same queries as rustc's own collector.
fn patch<'tcx>(tcx: TyCtxt<'tcx>, _: ()) -> MonoItemPartitions<'tcx> {
    let fail = |why: String| -> ! { let _: Option<()> = give_up(why.clone()); tcx.dcx().fatal(why) };
    let mut unit = CodegenUnit::new(rustc_span::Symbol::intern("edit")); unit.make_primary();
    let (mut seen, mut noted, mut ids) = (HashSet::new(), HashSet::new(), DefIdSet::default());
    let mut todo: Vec<(MonoItem<'tcx>, CollectionMode, usize)> = vec![];
    // Which function asked for each one, to notice types that grow without end.
    let mut asked: Vec<(DefId, usize)> = vec![];
    for d in FOUND.lock().unwrap().iter().filter(|d| matches!(tcx.def_kind(**d), DefKind::Fn | DefKind::AssocFn)) {
        if tcx.generics_of(*d).requires_monomorphization(tcx) { fail("edited function is generic".into()); }
        todo.push((MonoItem::Fn(ty::Instance::mono(tcx, d.to_def_id())), CollectionMode::UsedItems, usize::MAX));
    }
    // Kept code may be all that leads to a closure, so a closure whose new body replaces the old one is a starting point too.
    for d in FOUND.lock().unwrap().iter().filter(|d| tcx.is_closure_like(d.to_def_id())) {
        let t = tcx.erase_and_anonymize_regions(tcx.type_of(*d).instantiate_identity().skip_norm_wip());
        if let ty::Closure(d, a) = t.kind() && same(tcx, *d, a) { todo.push((MonoItem::Fn(ty::Instance::new_raw(*d, a)), CollectionMode::UsedItems, usize::MAX)); }
    }
    while let Some((item, mode, by)) = todo.pop() {
        let used = mode == CollectionMode::UsedItems;
        if seen.contains(&item) || !(if used { seen.insert(item) } else { noted.insert(item) }) { continue; }
        let f = match item {
            MonoItem::Fn(f) => f,
            _ if BASE.get().unwrap().contains(item.symbol_name(tcx).name) => continue,
            _ => fail(format!("static {} is not in the kept objects", item.symbol_name(tcx).name)),
        };
        if !stale(tcx, f) { continue; }
        let (mut depth, mut x) = (0, by); while let Some(a) = asked.get(x) { depth += (a.0 == f.def_id()) as usize; x = a.1; }
        if !tcx.recursion_limit().value_within_limit(depth) { fail("instantiation without end".into()); } let me = asked.len(); asked.push((f.def_id(), by));
        tcx.ensure_ok().check_mono_item(f);
        let Ok((uses, mentions)) = tcx.items_of_instance((f, mode)) else { fail("instantiation failed".into()) };
        todo.extend(mentions.iter().map(|i| (i.node, CollectionMode::MentionedItems, me))); todo.extend(uses.iter().map(|i| (i.node, CollectionMode::UsedItems, me)));
        if !used { continue; }
        let root = tcx.typeck_root_def_id(f.def_id()); if root.is_local() && let Some(name) = tcx.def_ident_span(root) { let p = tcx.sess.source_map().lookup_byte_offset(name.lo());
            if !is_edited(tcx, root) && local(&p.sf).is_some_and(|file| BLANK.get().unwrap().contains(&(file, p.pos.0 as usize))) { fail(format!("{} is needed but blanked", tcx.def_path_str(f.def_id()))); } }
        ids.insert(f.def_id());
        // Only the edited functions replace something. Everything else stays private to this object.
        let root = is_edited(tcx, f.def_id()) && (!tcx.is_typeck_child(f.def_id()) || matches!(f.def, ty::InstanceKind::Item(_)) && tcx.is_closure_like(f.def_id()) && same(tcx, f.def_id(), f.args));
        let (linkage, visibility) = if root { (Linkage::External, Visibility::Hidden) } else { (Linkage::Internal, Visibility::Default) };
        unit.items_mut().insert(item, MonoItemData { inlined: !root, linkage, visibility, size_estimate: item.size_estimate(tcx) });
    }
    tcx.dcx().abort_if_errors(); unit.compute_size_estimate(); lap("collect");
    MonoItemPartitions { codegen_units: Box::leak(vec![unit].into_boxed_slice()), all_mono_items: Box::leak(Box::new(ids)) }
}
#[derive(Clone, Copy, PartialEq)]
enum Mode { Full, Edit, Snapshot }
/// `files` has the text of source files that the compiler gets, and the real one.
struct Driver { mode: Mode, files: HashMap<PathBuf, (String, String)> }
impl rustc_driver::Callbacks for Driver {
    fn config(&mut self, c: &mut Config) {
        let (mode, edit) = (self.mode, self.mode != Mode::Full); c.file_loader = Some(Box::new(Loader(self.files.iter_mut().map(|(p, t)| (p.clone(), std::mem::take(&mut t.0))).collect()))); c.opts.trimmed_def_paths = true;
        let ErrorOutputType::Json { pretty, json_rendered, color_config } = c.opts.error_format else { unreachable!("checked by plan()") };
        c.psess_created = Some(Box::new(move |s| {
            let map = s.clone_source_map(); let out: Box<dyn Write + Send> = if edit { Box::new(Buffer) } else { Box::new(warnings::Tee) };
            s.dcx().set_emitter(Box::new(Filter { inner: JsonEmitter::new(out, Some(map.clone()), pretty, json_rendered, color_config), map, edit }));
        }));
        if !plain::debug(&c.opts) { let _: Option<()> = give_up("not a plain debug build"); if !edit { return; } }
        c.override_queries = Some(match mode { Mode::Full => |_: &Session, p: &mut Providers| p.queries.collect_and_partition_mono_items = shared, Mode::Edit => |_: &Session, p: &mut Providers| edit_queries(p),
            Mode::Snapshot => |_: &Session, p: &mut Providers| { edit_queries(p); p.queries.resolver_for_lowering_raw = snapshot::resolver_for_lowering; } });
    }
    fn after_expansion<'tcx>(&mut self, c: &Compiler, tcx: TyCtxt<'tcx>) -> Compilation {
        if self.mode == Mode::Full { return Compilation::Continue; }
        // Messages show the real text.
        for (p, t) in self.files.drain().filter(|_| self.mode == Mode::Edit) { let text = t.1; snapshot::install(&snapshot::file(tcx.sess.source_map(), &p), &text, source::Roomy { text: text.clone(), gaps: vec![] }); }
        if plain::reads_more(tcx.sess, KEPT.get().unwrap()) != Some(false) { let _: Option<()> = give_up("the edit reads another variable or file"); return Compilation::Stop; }
        lap("expand"); let names: Vec<_> = EDITED.get().unwrap().iter().map(|e| rustc_span::Symbol::intern(&e.name)).collect();
        let all: Vec<LocalDefId> = definitions(tcx, |d| match d { DefPathData::ValueNs(n) => names.contains(&n), DefPathData::Closure | DefPathData::AnonConst => true, _ => false }).into_iter()
            .filter(|d| is_edited(tcx, d.to_def_id()) && tcx.hir_maybe_body_owned_by(*d).is_some()).collect();
        let roots: Vec<_> = all.iter().copied().filter(|d| matches!(tcx.def_kind(*d), DefKind::Fn | DefKind::AssocFn)).collect();
        if roots.len() != EDITED.get().unwrap().len() { let _: Option<()> = give_up("edited function not found, perhaps not compiled in this configuration"); return Compilation::Stop; }
        let holders = plain::holders(tcx); if all.iter().any(|d| holders.contains(d)) { let _: Option<()> = give_up("an edited body contains an item"); return Compilation::Stop; }
        *FOUND.lock().unwrap() = all.clone(); let mut modules = vec![]; if plain::more_crates(tcx, KEPT.get().unwrap()) != Some(false) { let _: Option<()> = give_up("the edit is the first use of another crate"); return Compilation::Stop; } warnings::names(tcx, &roots); lap("find");
        delayed_lints(tcx, &roots);
        for d in all {
            if !tcx.is_typeck_child(d.to_def_id()) {
                tcx.ensure_ok().check_unsafety(d); if tcx.is_trivial_const(d) { continue; } tcx.ensure_ok().mir_borrowck(d); tcx.ensure_ok().check_transmutes(d);
                let m = tcx.parent_module_from_def_id(d); if !modules.contains(&m) { modules.push(m); }
            }
            tcx.ensure_ok().has_ffi_unwind_calls(d); tcx.ensure_ok().check_liveness(d); tcx.ensure_ok().mir_drops_elaborated_and_const_checked(d);
            if tcx.is_coroutine(d.to_def_id()) { tcx.ensure_ok().layout_of(ty::TypingEnv::codegen(tcx, d.to_def_id()).as_query_input(tcx.type_of(d).instantiate_identity().skip_norm_wip())); }
        }
        // rustc looks for unneeded imports of traits when it has checked all bodies.
        if tcx.dcx().has_errors().is_none() && tcx.resolutions(()).maybe_unused_trait_imports.iter().any(|i| is_edited(tcx, i.to_def_id()) && !roots.iter().any(|d| tcx.typeck(*d).used_trait_imports.contains(i))) { let _: Option<()> = give_up("an edited body may import a trait it does not need"); return Compilation::Stop; }
        lap("check");
        // As in a normal build, errors so far suppress lints.
        let rules = || if tcx.dcx().has_errors_excluding_lint_errors().is_none() { typed_constants(tcx, &modules); for &m in &modules { tcx.ensure_ok().check_mod_attrs(m); tcx.ensure_ok().check_mod_unstable_api_usage(m); tcx.ensure_ok().check_mod_privacy(m); tcx.ensure_ok().lint_mod(m); } tcx.dcx().emit_future_breakage_report(); };
        // They need nothing from code generation, so a copy of this process can work on them at the same time.
        if tcx.dcx().has_errors().is_some() || !snapshot::answering() || !snapshot::beside(|| { rules(); tcx.dcx().has_errors_or_delayed_bugs().is_none() }) { rules(); }
        tcx.dcx().abort_if_errors(); lap("module rules"); let b = &*c.codegen_backend;
        // As rustc's own driver does, but without metadata. That of the full build remains valid.
        let work = b.codegen_crate(tcx); let info = rustc_codegen_ssa::CrateInfo::new(tcx, b.target_cpu(tcx.sess)); b.join_codegen(work, tcx.sess, None, tcx.output_filenames(()), &info);
        tcx.dcx().abort_if_errors(); if tcx.dcx().has_errors_or_delayed_bugs().is_some() { let _: Option<()> = give_up("the compiler expected an error"); return Compilation::Stop; } lap("compile");
        if snapshot::answering() {
            // The copy found an error. Finding it again here reports it as usual.
            if !snapshot::joined() { rules(); tcx.dcx().abort_if_errors(); let _: Option<()> = give_up("module rules did not finish"); return Compilation::Stop; }
            lap("wait"); snapshot::done();
        }
        Compilation::Stop
    }
    fn after_analysis<'tcx>(&mut self, _: &Compiler, tcx: TyCtxt<'tcx>) -> Compilation { if self.mode == Mode::Full { plain::record(tcx); } Compilation::Continue }
}
/// Local definitions of some kind, without lowering the whole crate as the compiler's own lists do.
fn definitions(tcx: TyCtxt<'_>, want: impl Fn(DefPathData) -> bool) -> Vec<LocalDefId> {
    let d = tcx.definitions_untracked(); (0..d.num_definitions()).map(|i| LocalDefId { local_def_index: rustc_hir::def_id::DefIndex::from_usize(i) }).filter(|i| want(d.def_key(*i).disambiguated_data.data)).collect()
}
/// Lints that rustc found while it lowered the edited functions. It reports them for all functions together.
fn delayed_lints(tcx: TyCtxt<'_>, functions: &[LocalDefId]) {
    struct Callback<'t>(rustc_hir::lints::DelayedLint, TyCtxt<'t>);
    impl<'a> rustc_errors::Diagnostic<'a, ()> for Callback<'_> { fn into_diag(self, d: rustc_errors::DiagCtxtHandle<'a>, l: rustc_errors::Level) -> rustc_errors::Diag<'a, ()> { (self.0.callback)(d, l, self.1.sess) } }
    for f in functions { for l in tcx.opt_ast_lowering_delayed_lints(rustc_hir::OwnerId { def_id: *f }).into_iter().flat_map(|l| l.steal()) { tcx.emit_node_span_lint(l.lint_id.lint, l.id, l.span.clone(), Callback(l, tcx)); } }
}
/// A constant argument in a signature has a type only after its item is checked, and the checks of a module need the type.
fn typed_constants(tcx: TyCtxt<'_>, modules: &[rustc_span::def_id::LocalModId]) {
    let mut seen = HashSet::new();
    for d in definitions(tcx, |d| matches!(d, DefPathData::AnonConst)) { if modules.contains(&tcx.parent_module_from_def_id(d)) { let i = tcx.hir_get_parent_item(tcx.local_def_id_to_hir_id(d)).def_id; if seen.insert(i) { tcx.ensure_ok().check_well_formed(i); } } }
}
/// `impl` blocks of local types. The full build has checked that there are no others.
fn inherent_impls<'tcx>(tcx: TyCtxt<'tcx>, _: ()) -> (&'tcx ty::CrateInherentImpls, Result<(), rustc_errors::ErrorGuaranteed>) {
    let mut all = ty::CrateInherentImpls::default();
    for i in definitions(tcx, |d| matches!(d, DefPathData::Impl)).into_iter().filter(|i| tcx.def_kind(*i) == DefKind::Impl { of_trait: false }) {
        let t = tcx.peel_off_free_alias_tys(tcx.type_of(i).instantiate_identity().skip_norm_wip());
        let of = match t.kind() { ty::Adt(d, _) => d.did().as_local(), ty::Dynamic(d, ..) => d.principal_def_id().and_then(|d| d.as_local()), ty::Foreign(d) => d.as_local(), _ => None };
        match of { Some(of) => all.inherent_impls.entry(of).or_default().push(i.to_def_id()), None => { let _: Option<()> = give_up("impl of a foreign type"); } }
    }
    (Box::leak(Box::new(all)), Ok(()))
}
fn edit_queries(p: &mut Providers) {
    p.queries.crate_inherent_impls = inherent_impls;
    // What a function signature or type exposes was checked by the full build and cannot change with a body.
    p.queries.effective_visibilities = |tcx, _| &tcx.resolutions(()).effective_visibilities;
    p.queries.collect_and_partition_mono_items = patch;
    p.hooks.should_codegen_locally = |tcx, f| (defaults().hooks.should_codegen_locally)(tcx, f) && stale(tcx, f);
    p.queries.entry_fn = |_, _| None;
    p.queries.is_reachable_non_generic = |tcx: TyCtxt<'_>, d: LocalDefId| is_edited(tcx, d.to_def_id()) && !tcx.is_typeck_child(d.to_def_id());
}

// ---- Kept objects

/// The first real program of that name. Nix puts scripts of the same name before some.
fn program(tool: &str) -> Option<PathBuf> { std::env::split_paths(&std::env::var_os("PATH")?).map(|d| d.join(tool)).find(|p| fs::read(p).is_ok_and(|b| b.starts_with(b"\x7fELF"))) }
/// Takes apart a command that `cc -###` printed. It puts double quotes around some words, and backslashes in those.
fn words(line: &str) -> Vec<String> {
    let (mut out, mut word, mut quoted, mut c) = (vec![], None::<String>, false, line.chars());
    while let Some(x) = c.next() { match x {
        '"' => { quoted = !quoted; word.get_or_insert_default(); } '\\' if quoted => word.get_or_insert_default().extend(c.next()), ' ' if !quoted => out.extend(word.take()), x => word.get_or_insert_default().push(x),
    } }
    out.extend(word); out
}
/// rustc runs this as the linker of a full build: link as usual with mold, then keep the inputs and the direct command.
fn as_linker(state: &Path, args: Vec<String>) -> ! {
    // The second command only prints what it would run, quoted where needed.
    let cc = || { let mut c = Command::new("cc"); c.args(&args).arg("-fuse-ld=mold"); c }; let printed = cc().arg("-###").env("LC_ALL", "C").stdout(Stdio::null()).stderr(Stdio::piped()).spawn();
    let r = cc().status().expect("cc"); if !r.success() { exit(r.code().unwrap_or(1)); }
    let keep = || -> Option<()> {
        let mold = program("mold")?; let obj = state.join("obj"); fs::create_dir_all(&obj).ok()?; let mut names = HashMap::new(); let mut symbols = vec![];
        for (i, a) in args.iter().enumerate().filter(|(_, a)| Path::new(a).is_file()) {
            let p = Path::new(a); let temporary = a.ends_with(".rcgu.o") || p.parent()?.file_name()?.to_str()?.starts_with("rustc"); if !temporary { continue; }
            let k = obj.join(format!("{i}-{}", p.file_name()?.to_str()?)); if fs::hard_link(p, &k).is_err() { fs::copy(p, &k).ok()?; }
            if a.ends_with(".rcgu.o") { symbols.extend(elf::exported(&fs::read(&k).ok()?)?.iter().map(|y| y.name.to_string())); } names.insert(a.clone(), k.to_str()?.to_string());
        }
        let err = String::from_utf8(printed.ok()?.wait_with_output().ok()?.stderr).ok()?; let words = err.lines().filter(|l| l.starts_with(' ')).map(words).filter(|w| w.first().is_some_and(|w| w.ends_with("collect2"))).last()?;
        let mut words = words.into_iter().skip(1); let mut l = vec![mold.to_str()?.to_string()];
        while let Some(w) = words.next() { if w == "-plugin" { words.next(); } else if !w.starts_with("-plugin-opt") && !w.starts_with("-fuse-ld") { l.push(names.get(&w).cloned().unwrap_or(w)); } }
        while let Some(i) = l.iter().position(|x| x == "-rpath") { l.drain(i..i + 2); }
        let o = l.iter().position(|x| x == "-o")? + 1; let real = l[o].clone(); let whole = fs::read(&real).ok()?; if let Some(r) = elf::runpath(&whole) { l.extend(["-rpath".into(), r]); } let trial = state.join("trial"); l[o] = trial.to_str()?.into();
        // The direct command must reproduce the binary exactly before anything relies on it.
        if !Command::new(&l[0]).args(&l[1..]).status().ok()?.success() || fs::read(&trial).ok()? != whole { return None; }
        fs::remove_file(&trial).ok()?; let first = l.iter().position(|x| names.values().any(|n| n == x))?; l[o] = real;
        l.insert(first, state.join("edit.o").to_str()?.into()); l.push("--allow-multiple-definition".into());
        symbols.sort(); put(state.join("symbols"), &symbols).ok()?; put(state.join("link"), &l).ok()
    };
    keep(); exit(0)
}

// ---- Deciding

/// Loads what the full build recorded.
fn load(p: &Plan) -> Option<Vec<Kept>> {
    BASE.set(get(p.state.join("symbols"))?.into_iter().collect()).ok()?; OLD_CLOSURES.set(get(p.state.join("closures"))?.chunks_exact(2).map(|c| (c[0].clone(), c[1].clone())).collect()).ok()?;
    let mut plain = HashMap::<usize, Vec<(usize, usize, usize)>>::new(); for l in get(p.state.join("plain"))? { let v: Vec<usize> = l.split(' ').map(|x| x.parse().ok()).collect::<Option<_>>()?; plain.entry(v[0]).or_default().push((v[1], v[2], v[3])); }
    inputs(&p.state)?.into_iter().enumerate().filter(|(_, x)| !x.exact).map(|(i, x)| Some(Kept::new(x.path, fs::read_to_string(x.copy).ok()?, plain.get(&i).map_or(&[], |v| &v[..])))).collect()
}
/// The new text of a source file, its functions, and which of them are edited.
fn compare(k: &Kept) -> Option<(String, Vec<source::Func>, Vec<usize>)> {
    let new = String::from_utf8(fs::read(&k.path).ok()?).ok()?; if new != k.text && (new.contains('\r') || new.starts_with('\u{feff}')) { return give_up("source text that rustc normalizes"); }
    let Some((f, edited)) = k.changed(&new) else { return give_up(format!("{} changed outside plain function bodies", k.path.display())) }; for &i in &edited { warnings::edited(k, &k.f[i], &new, &f[i]); } Some((new, f, edited))
}
/// Files such as those of `include_str!` must be the same.
fn exact_inputs_same(p: &Plan) -> Option<()> {
    for x in inputs(&p.state)?.iter().filter(|x| x.exact) { if fs::read(&x.path).ok() != Some(fs::read(&x.copy).ok()?) { return give_up(format!("{} changed", x.path.display())); } } Some(())
}
/// The compiler command for an edit: one object, no incremental state and no other outputs.
fn edit_args(p: &Plan) -> Option<Vec<String>> {
    let root = get(p.state.join("sysroot"))?.pop()?; let mut args = vec!["rustc".to_string()]; let mut i = 0;
    while i < p.args.len() {
        let x = &p.args[i]; let next = p.args.get(i + 1).map_or("", |s| s);
        if x == "-C" && ["incremental=", "extra-filename=", "codegen-units="].iter().any(|k| next.starts_with(k)) || x == "--out-dir" { i += 2; continue; }
        if !x.starts_with("--emit") && !x.starts_with("-Clink-arg") { args.push(x.clone()); } i += 1;
    }
    args.extend(["--sysroot", &root, "--emit=obj", "-o", p.state.join("edit.o").to_str()?, "-Ccodegen-units=1"].map(String::from)); Some(args)
}
fn dep_info(p: &Plan) -> Option<()> { if fs::copy(p.state.join("dep-info"), &p.dep).is_err() { return give_up("cannot write dep-info"); } Some(()) }
/// Turns the new object into the library or program.
fn finish_library(p: &Plan) -> Option<()> { fs::rename(p.state.join("edit.o"), p.state.join("done.o")).ok()?; p.publish(true)?; lap("library"); Some(()) }
/// Without an edited function, a program may still need linking, because its libraries have new code.
fn link(p: &Plan, link: &[String]) -> Option<()> {
    let object = p.state.join("edit.o"); let link: Vec<&String> = link.iter().filter(|x| !EDITED.get().unwrap().is_empty() || Path::new(x) != object).collect();
    if p.lib {
        let (base, part) = (fs::read(p.state.join("rlib")).ok()?, p.state.join("part")); fs::write(&part, &base).ok()?;
        if library::Library::new(&base).and_then(|l| l.apply(&fs::read(p.state.join("edit.o")).ok()?, &fs::OpenOptions::new().write(true).open(&part).ok()?)).is_none() { return give_up("cannot change the library"); }
        fs::rename(part, &p.out).ok()?; return finish_library(p);
    }
    let r = Command::new(link[0]).args(&link[1..]).output().ok()?; if !r.status.success() { return give_up(format!("link failed: {}", String::from_utf8_lossy(&r.stderr))); }
    dep_info(p)?; lap("link"); Some(())
}
/// Compiles an edit. Should the compiler panic, a full build follows, so nobody needs to see it.
fn compile(args: &[String], d: &mut Driver) -> bool {
    std::panic::set_hook(Box::new(|i| { if !i.payload().is::<rustc_errors::FatalErrorMarker>() { let _: Option<()> = give_up(format!("compiler panic: {i}")); } }));
    let done = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| rustc_driver::run_compiler(args, d))).is_ok(); let _ = std::panic::take_hook(); done
}
/// Some(exit code) if the edit was handled.
fn fast(p: &Plan) -> Option<i32> {
    let Some(p) = &p.kept() else { return give_up("no kept build for this command") }; exact_inputs_same(p)?;
    let (mut files, mut edited, mut plain) = (HashMap::new(), vec![], HashSet::new());
    let base = load(p)?; for k in &base {
        let (new, f, keep) = compare(k)?;
        for (i, f) in f.iter().enumerate().filter(|(_, f)| f.plain) { plain.insert((k.path.clone(), f.at)); if keep.contains(&i) { edited.push(Edited { file: k.path.clone(), name: f.name.clone(), at: f.at, all: f.all }); } }
        files.insert(k.path.clone(), (source::blank(&new, &f, &keep), new));
    }
    if edited.is_empty() {
        if p.lib { return give_up("nothing changed"); } EDITED.set(vec![]).ok()?; lap("prepare"); let old = warnings::repeated(&p.state, &base)?; link(p, &get(p.state.join("link"))?)?; let _ = io::stderr().write_all(&old); log("edit []"); return Some(0);
    }
    BLANK.set(plain).ok()?; KEPT.set(p.state.clone()).ok()?;
    let names: Vec<String> = edited.iter().map(|e| e.name.clone()).collect(); EDITED.set(edited).ok()?;
    let (line, args) = (if p.lib { vec![] } else { get(p.state.join("link"))? }, edit_args(p)?); let _ = fs::remove_file(p.state.join("edit.o")); lap("prepare");
    let done = compile(&args, &mut Driver { mode: Mode::Edit, files });
    if GIVE_UP.lock().unwrap().is_some() { return None; }
    let m = MESSAGES.lock().unwrap().clone(); if !done { let _ = io::stderr().write_all(&m); log(&format!("edit failed {names:?}")); return Some(1); }
    lap("close"); let old = warnings::repeated(&p.state, &base)?; link(p, &line)?;
    let _ = io::stderr().write_all(&old); let _ = io::stderr().write_all(&m); if GIVE_UP.lock().unwrap().is_some() { return None; } p.announce(); log(&format!("edit {names:?}")); Some(0)
}
/// A normal build that keeps what later edits need. Its state replaces the previous one only after success.
fn full(p: &Plan) -> i32 {
    let (root, id) = (p.home.clone(), format!("{}", UNIX_EPOCH.elapsed().unwrap().as_nanos())); let p = &Plan { state: root.join(&id), ..p.clone() }; let _ = fs::create_dir_all(&p.state);
    let code = full_in(p, &root, &id); if fs::read_to_string(root.join("current")).ok().as_ref() != Some(&id) { let _ = fs::remove_dir_all(&p.state); } code
}
fn full_in(p: &Plan, home: &Path, id: &str) -> i32 {
    READ.lock().unwrap().clear(); warnings::REPORTED.lock().unwrap().clear(); NOISY.store(false, Relaxed); LAPS.lock().unwrap().clear(); lap("");
    let mine = || -> Option<String> {
        let v = Command::new(&p.rustc).arg("-vV").output().ok()?; if String::from_utf8(v.stdout).ok()?.trim() != env!("EDIT_ONLY_RUSTC").trim() { return give_up("built for another rustc"); }
        Some(String::from_utf8(Command::new(&p.rustc).args(["--print", "sysroot"]).output().ok()?.stdout).ok()?.trim().into())
    };
    let why = GIVE_UP.lock().unwrap().take().unwrap_or_default(); let Some(root) = mine() else { plan::forget(&p.args); return run(&p.rustc, &p.args) };
    let mut args = vec!["rustc".to_string()]; args.extend(p.args.iter().cloned()); args.extend(["--sysroot".into(), root.clone(), format!("-Clinker={}", std::env::current_exe().unwrap().display())]);
    if p.lib { *FULL.lock().unwrap() = Some(p.clone()); }
    // SAFETY: no other thread runs yet, or the earlier compilation has ended.
    unsafe { std::env::set_var("EDIT_ONLY_LINK", &p.state) };
    let done = rustc_driver::catch_fatal_errors(|| rustc_driver::run_compiler(&args, &mut Driver { mode: Mode::Full, files: HashMap::new() })).is_ok(); if !done { lap("full"); log(&format!("full failed: {}", GIVE_UP.lock().unwrap().clone().unwrap_or_default())); return 1; }
    let keep = || -> Option<()> {
        if GIVE_UP.lock().unwrap().is_some() { return None; } if NOISY.load(Relaxed) { return give_up("the full build had reports for later compilers, which would have to be repeated"); } warnings::keep(&p.state)?;
        if p.lib { fs::hard_link(&p.out, p.state.join("rlib")).ok()?; fs::hard_link(p.meta(), p.state.join("rmeta")).ok()?; let Some(l) = library::Library::new(&fs::read(&p.out).ok()?) else { return give_up("library of an unknown form") }; put(p.state.join("symbols"), &l.symbols()).ok()?; }
        else if !p.state.join("link").exists() { return give_up("direct link did not reproduce the binary"); }
        let mut read = READ.lock().unwrap(); let mut paths = vec![];
        let facts = FACTS.lock().unwrap().take()?; let mut bodies = vec![];
        for f in facts.files { if !read.iter().any(|r| r.0 == f) { let b = fs::read(&f).ok()?; read.push((f, b, true)); } }
        // rustc also reads sources of other crates, to show them.
        read.retain(|r| facts.own.contains(&r.0));
        for (i, (f, b, exact)) in read.iter().enumerate() {
            fs::write(p.state.join(format!("source-{i}")), b).ok()?; paths.push(format!("{}{}", if *exact { "=" } else { "" }, f.to_str()?)); if *exact { continue; }
            bodies.extend(facts.plain.iter().filter(|x| x.0 == *f).map(|x| format!("{i} {} {} {}", x.1, x.2, x.3)));
        }
        put(p.state.join("plain"), &bodies).ok()?; put(p.state.join("env"), &facts.env).ok()?;
        fs::copy(&p.dep, p.state.join("dep-info")).ok()?;
        put(p.state.join("sources"), &paths).ok()?; put(p.state.join("closures"), &facts.closures).ok()?; put(p.state.join("crates"), &facts.crates).ok()?; put(p.state.join("sysroot"), &[root]).ok()?; put(p.state.join("key"), &p.key).ok()?;
        fs::write(home.join("next"), id).ok()?; fs::rename(home.join("next"), home.join("current")).ok()?;
        // Those of earlier builds, finished or not. Their background processes leave when they notice, so tell them.
        for d in fs::read_dir(home).ok()?.flatten().filter(|d| d.path().is_dir() && d.file_name() != id) { snapshot::connect(&d.path()); }
        for d in fs::read_dir(home).ok()?.flatten().filter(|d| d.path().is_dir() && d.file_name() != id) { let _ = fs::remove_dir_all(d.path()); } Some(())
    };
    if p.lib { let _ = p.record(false, true); }
    let kept = keep().is_some(); lap("full");
    log(&format!("full: {why}{}", if kept { String::new() } else { format!("; not kept: {:?}", GIVE_UP.lock().unwrap()) })); 0
}
fn run(rustc: &str, args: &[String]) -> i32 { Command::new(rustc).args(args).status().expect("rustc").code().unwrap_or(1) }
fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect(); if let Some(s) = std::env::var_os("EDIT_ONLY_LINK") { as_linker(Path::new(&s), a); }
    if a.first().is_some_and(|x| x == "--serve") { if let Some(p) = plan(&a[2..]) { snapshot::serve(PathBuf::from(&a[1]), p); } exit(1); }
    let Some(p) = plan(&a) else { plan::forget(&a[1..]); exit(run(&a[0], &a[1..])) }; let turn = p.lock();
    lap(""); rustc_driver::install_ice_hook("https://github.com/rust-lang/rust/issues", |_| ());
    let code = fast(&p).unwrap_or_else(|| full(&p));
    // A library gets its background process with its first edit, because most are never edited.
    if (!p.lib || EDITED.get().is_some()) && std::env::var_os("EDIT_ONLY_NO_SERVER").is_none() && let Some(p) = p.kept() && !snapshot::running(&p) { snapshot::start(&p); }
    drop(turn); exit(code)
}
