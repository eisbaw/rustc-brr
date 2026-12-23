#![feature(rustc_private)]
extern crate rustc_driver;
extern crate rustc_interface;
extern crate rustc_metadata;
extern crate rustc_middle;
extern crate rustc_session;
extern crate rustc_span;
extern crate rustc_hir;
extern crate rustc_data_structures;
use rustc_driver::{Callbacks, Compilation};
use rustc_interface::{interface, passes};
use rustc_middle::ty::TyCtxt;
use rustc_middle::util::Providers;
use rustc_session::Session;
use rustc_span::def_id::{LocalDefId, LOCAL_CRATE};
use std::sync::atomic::{AtomicUsize, AtomicU64, Ordering::Relaxed};
use std::time::{SystemTime, UNIX_EPOCH, Instant};
// modes: stock | nomono (stock order, no mono collection before metadata)
//        reorder (metadata first, then analysis+codegen) | iface (metadata without optimized MIR, stop)
static MODE: std::sync::OnceLock<String> = std::sync::OnceLock::new();
fn mode() -> &'static str { MODE.get_or_init(|| std::env::var("EARLY").unwrap_or("stock".into())) }
fn stamp(what: &str) {
    if std::env::var_os("T0").is_none() { return; }
    let t0: f64 = std::env::var("T0").ok().and_then(|s| s.parse().ok()).unwrap_or(0.0);
    let now = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs_f64();
    eprintln!("STAMP {what} {:.4} typeck={} borrowck={} optmir={}", now - t0, TYPECK.load(Relaxed), BCK.load(Relaxed), OPT.load(Relaxed));
}
static TYPECK: AtomicUsize = AtomicUsize::new(0);
static BCK: AtomicUsize = AtomicUsize::new(0);
static OPT: AtomicUsize = AtomicUsize::new(0);
static _X: AtomicU64 = AtomicU64::new(0);
fn over(s: &Session, p: &mut Providers) {
    p.queries.typeck_root = |tcx, d| { let n = TYPECK.fetch_add(1, Relaxed); if let Ok(v) = std::env::var("BT") && v.parse::<usize>().unwrap() == n { eprintln!("BT {:?}\n{}", tcx.def_path_str(d), std::backtrace::Backtrace::force_capture()); } (passes::DEFAULT_QUERY_PROVIDERS.queries.typeck_root)(tcx, d) };
    p.queries.mir_borrowck = |tcx, d| { BCK.fetch_add(1, Relaxed); (passes::DEFAULT_QUERY_PROVIDERS.queries.mir_borrowck)(tcx, d) };
    p.queries.optimized_mir = |tcx, d| { OPT.fetch_add(1, Relaxed); (passes::DEFAULT_QUERY_PROVIDERS.queries.optimized_mir)(tcx, d) };
    if mode() != "stock" {
        p.queries.exported_generic_symbols = |_, _| &[];
    }
    if early(s) {
        p.queries.analysis = |_, _| ();
        p.queries.required_panic_strategy = |_, _| None;
    }
    if mode() == "iface" {
        p.queries.reachable_set = |_, _| Default::default();
        p.queries.exported_non_generic_symbols = |_, _| &[];
    }
}
fn early(s: &Session) -> bool {
    (mode() == "reorder" || mode() == "iface") && s.opts.crate_types == [rustc_session::config::CrateType::Rlib] && s.opts.incremental.is_none() && s.opts.test == false
}
struct Cb;
impl Callbacks for Cb {
    fn config(&mut self, c: &mut interface::Config) { stamp("config"); c.override_queries = Some(over); }
    fn after_crate_root_parsing(&mut self, _c: &interface::Compiler, _k: &mut rustc_driver_ast::Crate) -> Compilation { stamp("rootparsed"); Compilation::Continue }
    fn after_expansion<'tcx>(&mut self, _c: &interface::Compiler, tcx: TyCtxt<'tcx>) -> Compilation {
        stamp("expanded");
        if early(tcx.sess) {
            let i = Instant::now();
            let _ = tcx.hir_crate_items(());
            let _ = tcx.crate_hash(LOCAL_CRATE);
            // type_of an AnonConst inside a body is fed by the typeck of that body
            for d in tcx.hir_body_owners() {
                if tcx.def_kind(d) == rustc_hir::def::DefKind::AnonConst {
                    let mut q = d;
                    while let Some(u) = tcx.opt_local_parent(q) { q = u;
                        if matches!(tcx.def_kind(q), DefKind::Fn | DefKind::AssocFn | DefKind::Closure | DefKind::Const { .. } | DefKind::AssocConst { .. } | DefKind::Static { .. }) {
                            if tcx.hir_maybe_body_owned_by(q).is_some() { let r = tcx.typeck_root_def_id_local(q); let _ = tcx.typeck(r); }
                            break; } }
                }
            }
            // evaluating a static creates DefIds for its nested allocations
            for d in tcx.hir_body_owners() { if let DefKind::Static { .. } = tcx.def_kind(d) { let _ = tcx.eval_static_initializer(d); } }
            // queries that still create DefIds; the encoder freezes the definitions table
            for o in tcx.hir_crate_items(()).owners() { let _ = tcx.resolve_bound_vars(o); }
            for o in tcx.hir_crate_items(()).owners() {
                if matches!(tcx.def_kind(o.def_id), DefKind::Trait | DefKind::Impl { .. }) { let _ = tcx.associated_item_def_ids(o.to_def_id()); }
            }
            if std::env::var_os("T0").is_some() { eprintln!("STAMP lowered+hash took {:.4}", i.elapsed().as_secs_f64()); }
            let m = rustc_metadata::fs::encode_and_write_metadata(tcx);
            stamp("METADATA");
            if let Some(d) = std::env::var_os("KEEP") { std::fs::copy(m.path().unwrap(), d).unwrap(); }
            drop(m);
            if mode() == "iface" { return Compilation::Stop; }
            (passes::DEFAULT_QUERY_PROVIDERS.queries.analysis)(tcx, ());
            stamp("analysis-done");
        }
        Compilation::Continue
    }
    fn after_analysis<'tcx>(&mut self, _c: &interface::Compiler, _t: TyCtxt<'tcx>) -> Compilation { stamp("analysis"); Compilation::Continue }
}
#[allow(unused)] fn _k(_: LocalDefId) {}
unsafe extern "C" { fn pipe(p: *mut i32) -> i32; fn dup(a: i32) -> i32; fn dup2(a: i32, b: i32) -> i32; fn close(a: i32) -> i32; }
fn main() {
    let a: Vec<String> = std::env::args().collect();
    // Cargo panics on a second "metadata" notification, so forward only the first one.
    use std::io::{BufRead, Write}; use std::os::fd::FromRawFd;
    let begin = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs_f64();
    let name = a.iter().position(|x| x == "--crate-name").map(|i| a[i + 1].clone()).unwrap_or_default();
    static META: std::sync::Mutex<f64> = std::sync::Mutex::new(0.0);
    let mut p = [0i32; 2];
    let real = unsafe { pipe(p.as_mut_ptr()); let r = dup(2); dup2(p[1], 2); close(p[1]); r };
    let h = std::thread::spawn(move || {
        let r = std::io::BufReader::new(unsafe { std::fs::File::from_raw_fd(p[0]) });
        let mut o = unsafe { std::fs::File::from_raw_fd(real) };
        let mut seen = false;
        for l in r.split(b'\n') { let mut l = l.unwrap();
            if l.starts_with(b"{\"$message_type\":\"artifact\"") && l.ends_with(b"\"emit\":\"metadata\"}") { if seen { continue } seen = true; *META.lock().unwrap() = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs_f64(); }
            l.push(b'\n'); let _ = o.write_all(&l); }
    });
    let code = rustc_driver::catch_with_exit_code(|| rustc_driver::run_compiler(&a, &mut Cb));
    stamp("end");
    unsafe { close(2); } let _ = h.join(); 
    if let Some(f) = std::env::var_os("LOGF") && !name.is_empty() && name != "___" {
        let end = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs_f64(); let m = *META.lock().unwrap();
        let mut o = std::fs::OpenOptions::new().append(true).create(true).open(f).unwrap();
        let _ = o.write_all(format!("{} {name} {begin:.4} {:.4} {:.4} {} {} {}\n", mode(), if m > 0.0 { m - begin } else { 0.0 }, end - begin, TYPECK.load(Relaxed), BCK.load(Relaxed), OPT.load(Relaxed)).as_bytes());
    }
    if format!("{code:?}") != format!("{:?}", std::process::ExitCode::SUCCESS) { std::process::exit(1); }
    std::process::exit(0);
}
use rustc_hir::def::DefKind;
extern crate rustc_ast as rustc_driver_ast;
