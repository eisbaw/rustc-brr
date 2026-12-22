//! Single-purpose, serial worker for one compiler revision. Each request gets
//! a fresh compiler session. Configuration and sysroot are fixed at launch.
#![feature(rustc_private)]
extern crate rustc_driver;

use std::io::{self, BufRead, Write};

fn main() -> io::Result<()> {
    let (mut input, mut output) = (io::stdin().lock(), io::stdout());
    writeln!(output, "ready")?;
    output.flush()?;
    let mut line = String::new();
    while input.read_line(&mut line)? > 0 {
        let (ticket, args) = line.strip_suffix('\n').unwrap().split_once('\0').unwrap();
        // No invocations overlap inside either helper. Preserve Cargo's cwd
        // separately for registry and path builds.
        let (cwd, args) = args.split_once('\0').unwrap();
        std::env::set_current_dir(cwd)?;
        let args: Vec<_> = args.split('\0').map(String::from).collect();
        let result = rustc_driver::catch_with_exit_code(|| {
            // This is rustc main's configuration, including trimmed_def_paths,
            // which affects the encoded crate hash.
            rustc_driver::compiler_entrypoint(
                &args,
                &mut rustc_driver::TimePassesCallbacks::default(),
            )
        });
        let success = result == std::process::ExitCode::SUCCESS;
        io::stderr().flush()?;
        writeln!(output, "{ticket} {success}")?;
        output.flush()?;
        line.clear();
    }
    Ok(())
}
