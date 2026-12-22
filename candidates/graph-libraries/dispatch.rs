//! Cargo gives independent dependency invocations separate processes.
//! Preserve that concurrency through exec and the shared worker's two slots.
use std::env;
use std::fs::OpenOptions;
use std::io::Write;
use std::os::unix::process::CommandExt;
use std::path::PathBuf;
use std::process::Command;

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    let stock = &args[0];
    assert_eq!(*stock, env::var("RUSTC").unwrap());
    let mut compiler = stock.clone();
    let mut flags = args[1..].to_vec();
    if flags.iter().any(|a| a == "--out-dir") {
        let name = args.windows(2).find(|a| a[0] == "--crate-name").unwrap()[1].as_str();
        match name {
            "unicode_xid" | "bench_input" => {
                compiler = env::var("GRAPH_FORK").unwrap();
                flags.extend(["--sysroot".into(), env::var("GRAPH_SYSROOT").unwrap()]);
            }
            "rustc_lexer" | "compiler" => {}
            _ => panic!("unexpected crate {name}"),
        }
        let dir = PathBuf::from(env::var_os("GRAPH_LOG").unwrap());
        let mut log = OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(dir.join(format!("{name}.command")))
            .unwrap();
        let cwd = env::current_dir().unwrap();
        write!(log, "{}\0{}\0{}", cwd.display(), compiler, flags.join("\0")).unwrap();
    }
    panic!(
        "cannot execute {compiler}: {}",
        Command::new(&compiler).args(flags).exec()
    );
}
