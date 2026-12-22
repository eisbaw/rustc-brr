#![feature(rustc_private)]
extern crate live_borrowck;
#[cfg(live_hir)]
extern crate live_hir;
extern crate rustc_driver;
extern crate rustc_interface;
#[cfg(live_proofs)]
extern crate rustc_middle;
use std::io::Write;
use std::time::Instant;

struct Live;
impl rustc_driver::Callbacks for Live {
    #[cfg(live_proofs)]
    fn after_analysis<'tcx>(
        &mut self,
        _: &rustc_interface::interface::Compiler,
        _: rustc_middle::ty::TyCtxt<'tcx>,
    ) -> rustc_driver::Compilation {
        live_borrowck::prove_crate(false);
        rustc_driver::Compilation::Continue
    }
    fn config(&mut self, config: &mut rustc_interface::Config) {
        // Preserve the tracked options of rustc_driver::main, including
        // trimmed_def_paths, which participates in the crate hash.
        rustc_driver::Callbacks::config(&mut rustc_driver::TimePassesCallbacks::default(), config);
        assert!(config.override_queries.is_none());
        config.override_queries = Some(|_, providers| {
            live_borrowck::provide(&mut providers.queries);
            #[cfg(live_hir)]
            live_hir::provide(&mut providers.queries);
        });
    }
}
fn main() -> std::process::ExitCode {
    let mut args: Vec<_> = std::env::args().collect();
    if let Some(sysroot) = std::env::var_os("LIVE_CARGO_SYSROOT") {
        // Cargo supplies the pristine rustc path as argv[1] for RUSTC_WRAPPER.
        assert_eq!(
            std::path::Path::new(&args[1]),
            std::path::Path::new(&sysroot).join("bin/rustc")
        );
        args.remove(0);
        args.extend(["--sysroot".into(), sysroot.into_string().unwrap()]);
    }
    let mode = std::env::var("LIVE_MODE").unwrap();
    let repeat = std::env::var("LIVE_REPEAT")
        .unwrap_or("1".into())
        .parse::<u32>()
        .unwrap();
    assert!((1..=16).contains(&repeat));
    let path = std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{}.log", std::process::id()));
    let mut log = std::fs::File::create_new(path).unwrap();
    let start = Instant::now();
    live_borrowck::begin(&mode);
    #[cfg(live_hir)]
    live_hir::adjust::begin(&mode);
    let name = args
        .windows(2)
        .find(|a| a[0] == "--crate-name")
        .map_or("probe", |a| &a[1]);
    writeln!(log, "{} {} {}", mode, start.elapsed().as_nanos(), name).unwrap();
    let mut status = std::process::ExitCode::FAILURE;
    for _ in 0..repeat {
        let now = Instant::now();
        status = rustc_driver::catch_with_exit_code(|| {
            rustc_driver::compiler_entrypoint(&args, &mut Live);
        });
        // Fatal analysis diagnostics can terminate rustc before after_analysis.
        // Drain only failed invocations here. A success must have passed the
        // barrier before code generation.
        #[cfg(live_proofs)]
        if status != std::process::ExitCode::SUCCESS {
            live_borrowck::prove_crate(true);
        }
        writeln!(
            log,
            "{} {:?}",
            now.elapsed().as_nanos(),
            live_borrowck::snapshot()
        )
        .unwrap();
        if status != std::process::ExitCode::SUCCESS {
            break;
        }
    }
    live_borrowck::finish();
    writeln!(log, "done").unwrap();
    status
}
