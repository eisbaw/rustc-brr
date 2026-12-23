//! rustc, except that its incremental cache fits any worktree and any target directory. The cache depends on two directories:
//! * The current one. This writes $REUSE_CWD in its place. That is `-Zremap-cwd-prefix`, without the other effects of allowing
//!   unstable options.
//! * The one of this build, $REUSE_TOP, with the outputs in $REUSE_OUT below it. Code generation depends on the names of its
//!   output and of the libraries. Here they always begin with the name of an open file, which the linker inherits.
#![feature(rustc_private)]
extern crate rustc_crate_store;
extern crate rustc_driver; extern crate rustc_interface; extern crate rustc_session; extern crate rustc_span; extern crate rustc_middle;
use rustc_middle::{ty::TyCtxt, util::Providers};
use rustc_crate_store::CrateSource; use rustc_session::Session;
use rustc_span::def_id::CrateNum;
use std::{env, fs::{self, File}, os::fd::IntoRawFd, path::PathBuf, process::ExitCode, sync::{Arc, OnceLock}};
unsafe extern "C" { fn dup2(from: i32, to: i32) -> i32; }
const FD: i32 = 200; // the wrapper knows it too
struct Anywhere { cwd: PathBuf, out: PathBuf }
static TOP: OnceLock<PathBuf> = OnceLock::new();
static SOURCE: OnceLock<for<'t> fn(TyCtxt<'t>, CrateNum) -> Arc<CrateSource>> = OnceLock::new();
fn source(tcx: TyCtxt<'_>, c: CrateNum) -> Arc<CrateSource> {
    let mut s = (*SOURCE.get().unwrap()(tcx, c)).clone();
    for p in [&mut s.dylib, &mut s.rlib, &mut s.rmeta] { if let Some(p) = p && let Ok(rest) = p.strip_prefix(TOP.get().unwrap()) { *p = PathBuf::from(format!("/proc/self/fd/{FD}")).join(rest); } }
    Arc::new(s)
}
fn queries(_: &Session, p: &mut Providers) { let _ = SOURCE.set(p.extern_queries.used_crate_source); p.extern_queries.used_crate_source = source; }
impl rustc_driver::Callbacks for Anywhere {
    fn config(&mut self, c: &mut rustc_interface::Config) {
        c.opts.trimmed_def_paths = true; // as in rustc's own main function
        c.opts.unstable_opts.remap_cwd_prefix = Some(self.cwd.clone()); c.override_queries = Some(queries);
        c.output_dir = Some(PathBuf::from(format!("/proc/self/fd/{FD}")).join(&self.out));
        c.opts.working_dir = c.opts.file_path_mapping().to_real_filename(&rustc_span::RealFileName::empty(), env::current_dir().expect("current directory"));
    }
}
fn main() -> ExitCode {
    let early = rustc_session::EarlyDiagCtxt::new(rustc_session::config::ErrorOutputType::default()); rustc_driver::init_rustc_env_logger(&early); rustc_driver::install_ice_hook(rustc_driver::DEFAULT_BUG_REPORT_URL, |_| ()); rustc_driver::install_ctrlc_handler();
    let var = |k: &str| PathBuf::from(env::var_os(k).expect(k)); let (cwd, top) = (var("REUSE_CWD"), var("REUSE_TOP")); let out = var("REUSE_OUT").strip_prefix(&top).expect("outputs in the build directory").to_path_buf(); let mut args = rustc_driver::args::raw_args(&early); args[0] = "rustc".into();
    let dir = File::open(&top).expect("build directory").into_raw_fd(); let _ = TOP.set(fs::canonicalize(top).expect("build directory"));
    // SAFETY: no other thread runs yet, and nothing has opened this many files. A copy made by dup2 stays open in children.
    unsafe { assert_eq!(dup2(dir, FD), FD); for v in ["REUSE_CWD", "REUSE_TOP", "REUSE_OUT"] { env::remove_var(v); } }; rustc_driver::catch_with_exit_code(|| rustc_driver::run_compiler(&args, &mut Anywhere { cwd, out }))
}
