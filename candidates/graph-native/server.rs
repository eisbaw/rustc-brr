//! Linux, private single-user socket. Keep rustc_driver mapped but never
//! construct a compiler session in the parent. Cargo's parallel clients each
//! own a fresh address space, cwd, diagnostics and jobserver descriptors.
#![feature(rustc_private, unix_socket_ancillary_data)]
extern crate libc;
extern crate rustc_driver;

use std::io::{self, IoSliceMut, Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::net::{AncillaryData, SocketAncillary, UnixListener, UnixStream};
use std::{env, fs, process::ExitCode};

fn compile(mut s: UnixStream) -> io::Result<()> {
    let mut buffer = [0; 128];
    let mut ancillary = SocketAncillary::new(&mut buffer);
    let mut byte = [0];
    let n = s.recv_vectored_with_ancillary(&mut [IoSliceMut::new(&mut byte)], &mut ancillary)?;
    assert_eq!(n, 1);
    let mut fds = Vec::new();
    for msg in ancillary.messages() {
        if let AncillaryData::ScmRights(files) = msg.unwrap() {
            fds.extend(files);
        }
    }
    assert!(matches!(fds.len(), 2 | 4));
    for (i, &fd) in fds[..2].iter().enumerate() {
        unsafe {
            assert!(libc::dup2(fd, i as i32 + 1) >= 0);
            libc::close(fd);
        }
    }
    let mut request = String::new();
    (&mut s).take(1 << 20).read_to_string(&mut request)?;
    assert!(request.len() < 1 << 20);
    let mut fields = request.split('\0');
    env::set_current_dir(fields.next().unwrap())?;
    // SAFETY: the parent is single threaded and has never run rustc. This
    // private child never services a second invocation.
    for (key, _) in env::vars_os() {
        unsafe { env::remove_var(key) };
    }
    for pair in fields.by_ref().take_while(|v| !v.is_empty()) {
        let (key, value) = pair.split_once('=').unwrap();
        let mut value = value.to_owned();
        if key == "CARGO_MAKEFLAGS" && fds.len() == 4 {
            // Cargo supplies both the current and legacy jobserver flags.
            value = value
                .split_whitespace()
                .map(|f| {
                    if f.starts_with("--jobserver-auth=") || f.starts_with("--jobserver-fds=") {
                        format!("{}={},{}", f.split_once('=').unwrap().0, fds[2], fds[3])
                    } else {
                        f.to_owned()
                    }
                })
                .collect::<Vec<_>>()
                .join(" ");
        }
        unsafe { env::set_var(key, value) };
    }
    let args: Vec<_> = fields.map(str::to_owned).collect();
    assert!(args.len() > 2 && args[0] == env::var("LPB_FORK").unwrap());
    assert!(args.iter().any(|a| a == "--out-dir"));
    let pid = std::process::id();
    s.write_all(&pid.to_le_bytes())?;
    let status = rustc_driver::catch_with_exit_code(|| {
        rustc_driver::compiler_entrypoint(&args, &mut rustc_driver::TimePassesCallbacks::default())
    });
    io::stderr().flush()?;
    io::stdout().flush()?;
    s.write_all(&[u8::from(status != ExitCode::SUCCESS)])
}

fn main() -> io::Result<()> {
    let socket = UnixListener::bind(env::args_os().nth(1).unwrap())?;
    assert_eq!(fs::read_dir("/proc/self/task")?.count(), 1);
    // Reap the short-lived children in the kernel. Restore normal SIGCHLD
    // handling inside each child before any rustc subprocess is launched.
    unsafe {
        libc::signal(libc::SIGCHLD, libc::SIG_IGN);
    }
    println!("ready");
    io::stdout().flush()?;
    let owner = std::process::id();
    loop {
        let mut events = [
            libc::pollfd {
                fd: 0,
                events: libc::POLLIN,
                revents: 0,
            },
            libc::pollfd {
                fd: socket.as_raw_fd(),
                events: libc::POLLIN,
                revents: 0,
            },
        ];
        if unsafe { libc::poll(events.as_mut_ptr(), 2, -1) } < 0 {
            let err = io::Error::last_os_error();
            if err.kind() == io::ErrorKind::Interrupted {
                continue;
            }
            return Err(err);
        }
        if events[0].revents != 0 {
            return Ok(());
        }
        let (stream, _) = socket.accept()?;
        match unsafe { libc::fork() } {
            -1 => return Err(io::Error::last_os_error()),
            0 => {
                drop(socket);
                unsafe {
                    libc::signal(libc::SIGCHLD, libc::SIG_DFL);
                    assert_eq!(libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGKILL), 0);
                    assert_eq!(libc::getppid() as u32, owner);
                    let null = fs::File::open("/dev/null")?;
                    assert_eq!(libc::dup2(null.as_raw_fd(), 0), 0);
                }
                let code = if compile(stream).is_ok() { 0 } else { 1 };
                unsafe { libc::_exit(code) }
            }
            _ => {}
        }
    }
}
