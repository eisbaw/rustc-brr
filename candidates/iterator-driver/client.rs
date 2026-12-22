//! The unselected units still run the pristine compiler by exec. Forward
//! only the selected invocation for compilation by the running service.
use std::env;
use std::io::{Read, Write};
use std::net::Shutdown;
use std::os::unix::net::UnixStream;
use std::os::unix::process::CommandExt;
use std::process::{self, Command};

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.iter().any(|a| a == "--crate-name") && args.iter().any(|a| a == "--out-dir") {
        let mut sock = UnixStream::connect(env::var("ITERATOR_SOCKET").unwrap()).unwrap();
        let prefix = [env::var("DELIVERY_ATTEMPT").unwrap(), env::current_dir().unwrap().to_str().unwrap().to_string()];
        write!(sock, "{}\0", prefix.join("\0")).unwrap();
        if args.windows(2).any(|p| p == ["--crate-name", "rustc_lexer"]) {
            if let Some(value) = env::var_os("RUSTC_GPU_INLINE_MIR") {
                assert_eq!(value, "1", "invalid LRM1 policy");
                write!(sock, "RUSTC_GPU_INLINE_MIR=1\0").unwrap();
            }
        }
        write!(sock, "{}", args.join("\0")).unwrap();
        sock.shutdown(Shutdown::Write).unwrap();
        let mut reply = Vec::new();
        sock.read_to_end(&mut reply).unwrap();
        let (&kind, log) = reply.split_first().expect("missing compiler response");
        std::io::stderr().write_all(log).unwrap();
        match kind {
            b'0' => process::exit(0),
            b'1' => process::exit(1),
            b'E' => {}
            _ => panic!("bad compiler response"),
        }
    }
    panic!("cannot execute compiler: {}", Command::new(&args[0]).args(&args[1..]).exec());
}
