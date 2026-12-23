//! What rustc knows about function bodies and about what a build read, recorded by the full build for later edits.
//!
//! A body is plain if no code outside can notice that it changes. Such a body is compiled exactly once, its function has no
//! types or constants that depend on it, and nothing in it has a name that other code could use.
use crate::*;
use rustc_hir::attrs::InlineAttr;

#[derive(Default)]
pub struct Facts { pub plain: Vec<(PathBuf, usize, usize, usize)>, pub closures: Vec<String>, pub crates: Vec<String>, pub env: Vec<String>, pub files: Vec<PathBuf>, pub own: HashSet<PathBuf> }
/// Filled in when a full build has checked the crate.
pub static FACTS: Mutex<Option<Facts>> = Mutex::new(None);

/// Everything that contains an item, at any depth. A closure or an import is no item.
pub fn holders(tcx: TyCtxt<'_>) -> HashSet<LocalDefId> {
    let mut out = HashSet::new(); let d = tcx.definitions_untracked();
    for i in definitions(tcx, |d| matches!(d, DefPathData::TypeNs(_) | DefPathData::ValueNs(_) | DefPathData::MacroNs(_) | DefPathData::Impl | DefPathData::ForeignMod | DefPathData::GlobalAsm | DefPathData::OpaqueTy | DefPathData::Ctor)) {
        let mut p = d.def_key(i).parent; while let Some(x) = p { let x = LocalDefId { local_def_index: x }; if !out.insert(x) { break; } p = d.def_key(x).parent; }
    }
    out
}
/// `#[expect]` asks for a warning, and an edit can take away the last one. rustc only knows after it has checked everything
/// that the attribute covers.
fn expects(tcx: TyCtxt<'_>, d: LocalDefId) -> bool {
    let id = tcx.local_def_id_to_hir_id(d); std::iter::once(id).chain(tcx.hir_parent_id_iter(id)).any(|p| tcx.hir_attrs(p).iter().any(|a| a.has_name(rustc_span::sym::expect)))
}
fn at(map: &SourceMap, p: rustc_span::BytePos) -> Option<(PathBuf, usize)> { let p = map.lookup_byte_offset(p); Some((local(&p.sf)?, p.pos.0 as usize)) }

pub fn record(tcx: TyCtxt<'_>) {
    let (map, holders) = (tcx.sess.source_map(), holders(tcx)); let mut all: HashMap<(PathBuf, usize), Option<(usize, usize)>> = HashMap::new();
    for d in definitions(tcx, |d| matches!(d, DefPathData::ValueNs(_))) {
        if !matches!(tcx.def_kind(d), DefKind::Fn | DefKind::AssocFn) { continue; }
        let (Some(body), Some(name)) = (tcx.hir_maybe_body_owned_by(d), tcx.def_ident_span(d)) else { continue }; let body = body.value.span; let Some(key) = at(map, name.lo()) else { continue };
        let a = tcx.codegen_fn_attrs(d); let (Some(from), Some(to)) = (at(map, body.lo()), at(map, body.hi())) else { continue };
        let plain = !holders.contains(&d) && !name.from_expansion() && !body.from_expansion() && from.0 == key.0 && to.0 == key.0 && !tcx.generics_of(d).requires_monomorphization(tcx) && !tcx.is_const_fn(d.to_def_id()) && !tcx.asyncness(d).is_async()
            && matches!(a.inline, InlineAttr::None | InlineAttr::Never) && !a.contains_extern_indicator() && !expects(tcx, d);
        // A file that is loaded as two modules has two functions for one body.
        all.entry(key).and_modify(|x| *x = None).or_insert(plain.then_some((from.1 + 1, to.1 - 1)));
    }
    let closures = definitions(tcx, |d| matches!(d, DefPathData::Closure)).into_iter().filter(|d| !tcx.generics_of(tcx.typeck_root_def_id(d.to_def_id())).requires_monomorphization(tcx)).filter_map(|d| closure(tcx, d.to_def_id())).flat_map(|c| [c.0, c.1]).collect();
    *FACTS.lock().unwrap() = Some(Facts { plain: all.into_iter().filter_map(|((p, at), b)| b.map(|b| (p, at, b.0, b.1))).collect(), closures, crates: crates(tcx), env: env(tcx.sess), files: files(tcx.sess), own: own(tcx.sess) });
}
/// rustc loads a crate when something first names it. Only then does it count for linking, and for users of a library.
fn crates(tcx: TyCtxt<'_>) -> Vec<String> { tcx.crates(()).iter().map(|c| format!("{} {:x}", tcx.crate_name(*c), tcx.stable_crate_id(*c).as_u64())).collect() }
pub fn more_crates(tcx: TyCtxt<'_>, state: &Path) -> Option<bool> { let known = get(state.join("crates"))?; Some(crates(tcx).iter().any(|c| !known.contains(c))) }
fn env(s: &Session) -> Vec<String> { s.env_depinfo.borrow().iter().map(|(k, v)| v.map_or(k.to_string(), |v| format!("{k}={v}"))).collect() }
/// Files that the crate consists of, as rustc also lists them for Cargo.
fn own(s: &Session) -> HashSet<PathBuf> { s.source_map().files().iter().filter(|f| f.cnum == rustc_hir::def_id::LOCAL_CRATE).filter_map(|f| local(f)).chain(files(s)).collect() }
fn files(s: &Session) -> Vec<PathBuf> { s.file_depinfo.borrow().iter().filter_map(|p| std::path::absolute(p.as_str()).ok()).collect() }
/// Has the edit read anything the full build did not? Then Cargo would not know that the crate depends on it.
pub fn reads_more(s: &Session, state: &Path) -> Option<bool> {
    let (known, inputs) = (get(state.join("env"))?, inputs(state)?); if env(s).iter().any(|e| !known.contains(e)) { return Some(true); }
    if files(s).iter().any(|f| !inputs.iter().any(|i| i.path == *f)) { return Some(true); }
    let own = own(s); Some(READ.lock().unwrap().iter().filter(|r| own.contains(&r.0)).any(|(p, b, _)| !inputs.iter().any(|i| i.path == *p && fs::read(&i.copy).is_ok_and(|x| x == *b))))
}
/// Options that would let one function's code depend on another's body, or that count what runs.
pub fn debug(o: &rustc_session::config::Options) -> bool {
    use rustc_session::config::{InstrumentCoverage, LinkerPluginLto, LtoCli, OptLevel, SwitchWithOptPath};
    o.optimize == OptLevel::No && matches!(o.cg.lto, LtoCli::No | LtoCli::Unspecified) && matches!(o.cg.linker_plugin_lto, LinkerPluginLto::Disabled) && o.cg.instrument_coverage == InstrumentCoverage::No && matches!(o.cg.profile_generate, SwitchWithOptPath::Disabled)
        && o.unstable_opts.mir_opt_level.is_none_or(|l| l <= 1) && o.unstable_opts.inline_mir != Some(true)
}
