//! One private rendezvous in the preloader's temporary directory. The
//! projection and metadata encoder run in the same rustc child. The wrapper
//! only submits the native request and authorizes continuation on success.
use super::*;

pub(super) struct Exchange {
    path: PathBuf,
    listener: std::os::unix::net::UnixListener,
}

impl Exchange {
    pub(super) fn open(env: &mut BTreeMap<String, String>) -> Self {
        let path = PathBuf::from(var("NATIVE_SOCKET"))
            .with_file_name(format!("lexer-{}", std::process::id()));
        let listener = std::os::unix::net::UnixListener::bind(&path).unwrap();
        env.insert("RUSTC_GPU_SESSION_SOCKET".into(), super::path(&path).into());
        Self { path, listener }
    }

    pub(super) fn resume(&self, status: &UnixStream, pid: u32, session: &mut Session) {
        // A compiler error before projection must propagate immediately.
        let mut fds = [self.listener.as_raw_fd(), status.as_raw_fd()].map(|fd| libc::pollfd {
            fd,
            events: libc::POLLIN,
            revents: 0,
        });
        loop {
            let n = unsafe { libc::poll(fds.as_mut_ptr(), 2, 90000) };
            if n < 0 && io::Error::last_os_error().kind() == io::ErrorKind::Interrupted {
                continue;
            }
            assert!(n > 0, "lexer projection timed out or poll failed");
            break;
        }
        if fds[1].revents != 0 {
            return;
        }
        let (mut child, _) = self.listener.accept().unwrap();
        verify_peer(&child, pid);
        let mut message = [0];
        child.read_exact(&mut message).unwrap();
        assert_eq!(message, *b"Q");
        session.row["projected_ns"] = json!(clock());
        session.native_lexer();
        if env::var("RUSTC_GPU_SESSION_PROBE").as_deref() == Ok("corrupt") {
            let object = session.folder.join("native.o");
            let mut data = fs::read(&object).unwrap();
            data[0] ^= 1;
            fs::write(object, data).unwrap();
        }
        session.row["resumed_ns"] = json!(clock());
        child.write_all(b"R").unwrap();
    }
}

impl Drop for Exchange {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.path);
    }
}
