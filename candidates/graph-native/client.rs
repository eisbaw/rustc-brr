//! Compiled Cargo wrapper for the four-unit research graph. Only discovery
//! commands exec stock. Compilation products stay private until validated.
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::net::UnixStream;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::{env, io, time::Duration};

#[path = "../lexer-session/exchange.rs"]
mod exchange;

const XID: &str = "unicode_xid";
const LEX: &str = "rustc_lexer";
const BIAS: &str = "bench_input";
const BIN: &str = "compiler";

fn clock() -> u64 {
    let mut t = libc::timespec {
        tv_sec: 0,
        tv_nsec: 0,
    };
    assert_eq!(
        unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC, &mut t) },
        0
    );
    t.tv_sec as u64 * 1_000_000_000 + t.tv_nsec as u64
}
fn var(k: &str) -> String {
    env::var(k).unwrap()
}
fn text(x: &Value) -> &str {
    x.as_str().unwrap()
}
fn path(p: &Path) -> &str {
    p.to_str().unwrap()
}
fn load(p: &Path) -> Value {
    serde_json::from_slice(&fs::read(p).unwrap()).unwrap()
}
fn sha(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}
fn hash(p: &Path) -> String {
    sha(&fs::read(p).unwrap())
}
fn checksum(data: &[u8]) -> String {
    format!(
        "{:016x}",
        data.iter()
            .fold(0xcbf29ce484222325u64, |h, &b| (h ^ b as u64)
                .wrapping_mul(0x100000001b3))
    )
}
fn option<'a>(args: &'a [String], key: &str) -> &'a str {
    let mut found = args.windows(2).filter(|p| p[0] == key);
    let value = &found.next().unwrap()[1];
    assert!(found.next().is_none());
    value
}
fn field(log: &str, prefix: &str, key: &str) -> String {
    let mut lines = log.lines().filter(|s| s.starts_with(prefix));
    let line = lines.next().expect("missing compiler receipt");
    assert!(lines.next().is_none());
    line.split_whitespace()
        .find_map(|s| s.strip_prefix(key))
        .unwrap()
        .to_owned()
}

fn connect(path: &str, pid: u32) -> UnixStream {
    let s = UnixStream::connect(path).unwrap();
    verify_peer(&s, pid);
    s
}

fn verify_peer(s: &UnixStream, pid: u32) {
    s.set_read_timeout(Some(Duration::from_secs(90))).unwrap();
    s.set_write_timeout(Some(Duration::from_secs(30))).unwrap();
    let mut cred: libc::ucred = unsafe { std::mem::zeroed() };
    let mut size = std::mem::size_of_val(&cred) as libc::socklen_t;
    unsafe {
        assert_eq!(
            libc::getsockopt(
                s.as_raw_fd(),
                libc::SOL_SOCKET,
                libc::SO_PEERCRED,
                (&mut cred as *mut libc::ucred).cast(),
                &mut size
            ),
            0
        );
        assert_eq!(cred.uid, libc::geteuid());
    }
    assert_eq!(cred.pid as u32, pid, "replaced server");
}

// Pass file descriptions, not descriptor numbers from another process.
fn send_files(s: &UnixStream, out: &File, err: &File) {
    let mut files = vec![out.as_raw_fd(), err.as_raw_fd()];
    if let Ok(value) = env::var("CARGO_MAKEFLAGS") {
        if let Some(auth) = value.split_whitespace().find_map(|s| {
            s.strip_prefix("--jobserver-auth=")
                .or_else(|| s.strip_prefix("--jobserver-fds="))
        }) {
            if !auth.starts_with("fifo:") {
                let (r, w) = auth.split_once(',').unwrap();
                files.extend([r.parse::<i32>().unwrap(), w.parse().unwrap()]);
            }
        }
    }
    let mut byte = 1u8;
    let mut iov = libc::iovec {
        iov_base: (&mut byte as *mut u8).cast(),
        iov_len: 1,
    };
    let mut control = [0usize; 16];
    let len = std::mem::size_of_val(&files[..]) as u32;
    unsafe {
        let mut msg: libc::msghdr = std::mem::zeroed();
        msg.msg_iov = &mut iov;
        msg.msg_iovlen = 1;
        msg.msg_control = control.as_mut_ptr().cast();
        msg.msg_controllen = libc::CMSG_SPACE(len) as _;
        assert!(msg.msg_controllen <= std::mem::size_of_val(&control));
        let c = libc::CMSG_FIRSTHDR(&msg);
        (*c).cmsg_level = libc::SOL_SOCKET;
        (*c).cmsg_type = libc::SCM_RIGHTS;
        (*c).cmsg_len = libc::CMSG_LEN(len) as _;
        std::ptr::copy_nonoverlapping(
            files.as_ptr().cast::<u8>(),
            libc::CMSG_DATA(c),
            len as usize,
        );
        assert_eq!(
            libc::sendmsg(s.as_raw_fd(), &msg, libc::MSG_NOSIGNAL),
            1,
            "{}",
            io::Error::last_os_error()
        );
    }
}

// LPB1 uses the same graph handle and transport as both dependency producers.
fn submit(cfg: &Value, folder: &Path, row: &mut Value) {
    let name = folder.file_name().unwrap().as_encoded_bytes();
    let mut data = Vec::new();
    for x in [0x3142504cu32, 0, name.len() as u32] {
        data.extend(x.to_le_bytes());
    }
    data.extend(name);
    data.resize(data.len().next_multiple_of(4), 0);
    assert!((24..=140).contains(&data.len()));
    let mut header = [0u8; 96];
    header[..64].copy_from_slice(text(&cfg["server"]["version"]).as_bytes());
    header[68..72].copy_from_slice(&(data.len() as u32).to_le_bytes());
    File::open("/dev/urandom")
        .unwrap()
        .read_exact(&mut header[72..80])
        .unwrap();
    let nonce = u64::from_le_bytes(header[72..80].try_into().unwrap());
    assert_ne!(nonce, 0);
    row["library_nonce"] = json!(nonce);
    header[80..88].copy_from_slice(&(clock() / 1000).to_le_bytes());
    header[92..].copy_from_slice(&(cfg["graph_id"].as_u64().unwrap() as u32).to_le_bytes());
    let mut s = connect(
        text(&cfg["socket"]),
        cfg["server"]["pid"].as_u64().unwrap() as u32,
    );
    s.write_all(&header).unwrap();
    s.write_all(&data).unwrap();
    s.shutdown(std::net::Shutdown::Write).unwrap();
    let mut reply = [0; 96];
    s.read_exact(&mut reply).unwrap();
    let len = u32::from_le_bytes(reply[68..72].try_into().unwrap());
    assert!((1..4096).contains(&len));
    header[68..72].copy_from_slice(&len.to_le_bytes());
    assert_eq!(reply, header);
    let mut result = Vec::new();
    s.take(4097).read_to_end(&mut result).unwrap();
    assert_eq!(result.len(), len as usize);
    fs::write(folder.join("worker.out"), &result).unwrap();
    let info: Value = serde_json::from_slice(&result).unwrap();
    assert_eq!(info["error"], 0);
    assert_eq!(info["bodies"].as_array().unwrap().len(), 71);
    assert_eq!(
        info["output_bytes"],
        folder.join("native.o").metadata().unwrap().len()
    );
    row["worker"] = info;
}

fn sources(source: &Path, name: &str) -> Value {
    let mut files = vec![source.to_owned()];
    if name == LEX {
        files.extend(["cursor.rs", "unescape.rs"].map(|s| source.with_file_name(s)));
    }
    if name == XID {
        files.extend(["tests.rs", "tables.rs"].map(|s| source.with_file_name(s)));
    }
    json!(files
        .into_iter()
        .map(|f| (f.clone(), hash(&f)))
        .collect::<BTreeMap<_, _>>())
}

// Attempts retain their receipts as evidence. Only the generation committed
// beside the Cargo output may authorize an import, even for identical bytes.
fn generation(product: &Path) -> PathBuf {
    let name = product.file_name().unwrap().to_str().unwrap();
    product.with_file_name(format!(".{name}.native-generation"))
}

fn selected(folder: &Path, cfg: &Value, args: &[String], name: &str, import: bool) -> Value {
    let file = format!("{name}.json");
    let parent = &cfg["inherit"][name];
    let (origin, graph_id) = if parent.is_null() {
        (folder.to_owned(), &cfg["graph_id"])
    } else {
        assert!(!folder.join(&file).exists(), "unexpected recompile");
        let tag = text(&parent["tag"]);
        let origin = folder.parent().unwrap().join(tag);
        assert_eq!(origin.file_name().unwrap(), tag);
        let old = load(&origin.join("config.json"));
        assert_eq!(old["graph_id"], parent["parent"], "wrong parent graph");
        assert_ne!(old["graph_id"], cfg["graph_id"]);
        for key in ["server", "deps", "policy", "socket", "fork"] {
            assert_eq!(old[key], cfg[key], "wrong graph lineage: {key}");
        }
        (origin, &parent["parent"])
    };
    let raw = fs::read(origin.join(file)).expect("missing current graph receipt");
    let digest = sha(&raw);
    if !parent.is_null() {
        assert_eq!(parent["sha256"], digest, "changed parent receipt");
    }
    let rec: Value = serde_json::from_slice(&raw).unwrap();
    assert_eq!(&rec["graph_id"], graph_id, "crossed producer receipt");
    assert_eq!(rec["attempt"], path(&origin), "crossed attempt");
    assert_eq!(
        rec["native"]["server_pid"],
        var("NATIVE_PID").parse::<u32>().unwrap()
    );
    let lib = Path::new(text(&rec["path"]));
    assert_eq!(lib.parent().unwrap(), Path::new(text(&cfg["deps"])));
    let mut stamp = File::open(generation(lib)).expect("missing native generation");
    stamp
        .try_lock_shared()
        .expect("native publication in progress");
    let mut current = String::new();
    stamp.read_to_string(&mut current).unwrap();
    assert_eq!(
        digest, current,
        "incomplete or superseded native publication"
    );
    if import {
        let dep = if name == XID {
            lib.with_extension("rmeta")
        } else {
            lib.to_owned()
        };
        assert_eq!(
            args.iter()
                .filter(|s| s.starts_with(&format!("{name}=")))
                .collect::<Vec<_>>(),
            vec![&format!("{}={}", name, path(&dep))]
        );
    }
    assert_eq!(rec["archive"], hash(lib), "stale archive");
    assert_eq!(
        rec["metadata"],
        hash(&lib.with_extension("rmeta")),
        "stale metadata"
    );
    let src = sources(Path::new(text(&rec["source"])), name);
    assert_eq!(rec["sources"], src, "stale source");
    assert_eq!(
        rec["source_sha256"],
        sha(&serde_json::to_vec(&src).unwrap())
    );
    rec
}

struct Session {
    cfg: Value,
    folder: PathBuf,
    source: PathBuf,
    dest: PathBuf,
    stage: PathBuf,
    name: String,
    args: Vec<String>,
    row: Value,
}

impl Session {
    fn invoke(&mut self, tag: &str, extra: Value) -> String {
        let start = clock();
        let outpath = self.folder.join(format!("{tag}.out"));
        let errpath = self.folder.join(format!("{tag}.err"));
        let output = File::create_new(&outpath).unwrap();
        let errors = File::create_new(&errpath).unwrap();
        let mut flags = self.args.clone();
        let index = flags.iter().position(|v| v == "--out-dir").unwrap() + 1;
        flags[index] = path(&self.stage).to_owned();
        if tag == "program" {
            for flag in &mut flags {
                if flag.starts_with("dependency=")
                    || flag.starts_with("rustc_lexer=")
                    || flag.starts_with("bench_input=")
                {
                    *flag = flag.replace(path(&self.dest), path(&self.stage));
                }
            }
        }
        if tag == "project" {
            let emit = flags.iter_mut().find(|f| f.starts_with("--emit=")).unwrap();
            assert_eq!(emit, "--emit=dep-info,metadata,link");
            *emit = "--emit=metadata".into();
        }
        if tag == "encode" {
            flags.push("-Zmetadata-crate-hash".into());
        }
        flags.insert(0, text(&self.cfg["fork"]).to_string());
        flags.extend(["--sysroot".into(), text(&self.cfg["sysroot"]).to_string()]);
        let mut environment: BTreeMap<_, _> = env::vars().collect();
        for key in self.cfg["selectors"].as_object().unwrap().keys() {
            if !key.starts_with("GPU_WHOLE_") {
                environment.remove(key);
            }
        }
        for (k, v) in extra.as_object().unwrap() {
            environment.insert(k.clone(), text(v).to_string());
        }
        let session = extra
            .get("RUSTC_GPU_LEXER_SESSION")
            .is_some()
            .then(|| exchange::Exchange::open(&mut environment));
        let mut request = vec![path(&env::current_dir().unwrap()).to_owned()];
        request.extend(environment.iter().map(|(k, v)| format!("{k}={v}")));
        request.push(String::new());
        request.extend(flags.clone());
        let mut channel = connect(&var("NATIVE_SOCKET"), var("NATIVE_PID").parse().unwrap());
        send_files(&channel, &output, &errors);
        channel.write_all(request.join("\0").as_bytes()).unwrap();
        channel.shutdown(std::net::Shutdown::Write).unwrap();
        let mut id = [0; 4];
        channel.read_exact(&mut id).unwrap();
        let pid = u32::from_le_bytes(id);
        if env::var("NATIVE_CANCEL").as_deref() == Ok(tag) {
            // Expose an active client PID to the cancellation test. This
            // invocation must never progress from staging to publication.
            fs::write(
                self.folder.join("active"),
                format!("{} {}", std::process::id(), pid),
            )
            .unwrap();
            std::thread::sleep(Duration::from_secs(30));
            panic!("cancellation not delivered");
        }
        if let Some(exchange) = &session {
            exchange.resume(&channel, pid, self);
        }
        let mut status = Vec::new();
        channel.take(2).read_to_end(&mut status).unwrap();
        let elapsed = clock() - start;
        let err = fs::read_to_string(errpath)
            .unwrap()
            .replace(path(&self.stage), path(&self.dest));
        if status != [0] {
            drop(session);
            eprint!("{err}");
            eprintln!("native {tag} failed {status:?}");
            std::process::exit(1)
        }
        if session.is_some() {
            assert!(self.row["resumed_ns"].is_u64(), "missing session exchange");
            self.row["session_start_ns"] = json!(start);
            self.row["session_end_ns"] = json!(start + elapsed);
        }
        assert!(fs::read(outpath).unwrap().is_empty());
        self.row[tag] = json!({"pid":pid,"elapsed_ns":elapsed,"command":flags,"code":0});
        self.row["native"]["starts"]
            .as_array_mut()
            .unwrap()
            .push(json!({
                "pid":pid,"tag":if session.is_some() {"session"} else {tag},"elapsed_ns":elapsed,"start_ns":start,"end_ns":start+elapsed
            }));
        err
    }

    fn lexer(&mut self) -> String {
        let rec = selected(&self.folder, &self.cfg, &self.args, XID, true);
        self.row["xid"] = rec["metadata"].clone();
        assert_eq!(
            self.source,
            Path::new(text(&self.cfg["lib"])).canonicalize().unwrap()
        );
        let stamp = self.folder.join("stamp");
        let qin = self.folder.join("input.qin");
        let object = self.folder.join("native.o");
        let key: String = ["lib.rs", "cursor.rs", "unescape.rs"]
            .iter()
            .map(|s| checksum(&fs::read(self.source.with_file_name(s)).unwrap()))
            .collect();
        fs::write(&stamp, &key).unwrap();
        let mut encode = json!({
            "RUSTC_GPU_LIBRARY":"resolved","RUSTC_GPU_SOURCE_RLIB":LEX,
            "RUSTC_GPU_REQUIRE_SOURCE_RLIB":"1","RUSTC_GPU_SOURCE_ABI":self.cfg["pin"],
            "RUSTC_GPU_BACKEND":object,"RUSTC_GPU_ITERATOR_INPUT":qin,
            "RUSTC_GPU_ITERATOR":stamp,"RUSTC_GPU_INTERN":"1","RUSTC_GPU_EXPORT":"1",
            "RUSTC_GPU_GRAPH_XID":"1"
        });
        let mut project = json!({
            "RUSTC_GPU_QUERY_IMPORT":XID,"RUSTC_GPU_QUERY_DECLS":"1",
            "RUSTC_GPU_QUERY_CANONICAL":"1"
        });
        match env::var("NATIVE_LEXER_SESSION").as_deref() {
            Ok("1") => {
                encode
                    .as_object_mut()
                    .unwrap()
                    .append(project.as_object_mut().unwrap());
                encode["RUSTC_GPU_LEXER_SESSION"] = json!("1");
            }
            Err(env::VarError::NotPresent) => {
                project["RUSTC_GPU_SOURCE_ABI"] = self.cfg["pin"].clone();
                project["RUSTC_GPU_QUERY_INPUT"] = json!(qin);
                project["RUSTC_GPU_GRAPH_XID"] = json!("1");
                self.invoke("project", project);
                self.native_lexer();
            }
            _ => panic!("unsupported native session selector"),
        }
        let err = self.invoke("encode", encode);
        assert_eq!(fs::read_to_string(stamp).unwrap(), key);
        assert_eq!(hash(&qin), self.row["packet"]);
        assert!(
            err.contains("GPU LRM1 admitted=35 scalar=9 allocations=53 ")
                && err.contains("phases=Initial,PostCleanup,Optimized required=0 promotions=0 ")
                && err.contains("GPU LRM1 native_only=[22, 26, 40, 45, 49, 61, 62, 67, 68]")
        );
        err
    }

    fn native_lexer(&mut self) {
        let qin = self.folder.join("input.qin");
        assert_eq!(fs::read_dir(&self.stage).unwrap().count(), 0);
        let mut data = fs::read(&qin).unwrap();
        assert!(data.starts_with(b"QIN4"));
        let hex = text(&self.cfg["trailer"]);
        let trailer: Vec<u8> = hex
            .as_bytes()
            .chunks_exact(2)
            .map(|x| u8::from_str_radix(std::str::from_utf8(x).unwrap(), 16).unwrap())
            .collect();
        assert!(trailer.len() == 144 && trailer.starts_with(b"LEX1"));
        data.extend(trailer);
        fs::write(&qin, &data).unwrap();
        self.row["packet"] = json!(sha(&data));
        self.row["accepted_ns"] = json!(clock());
        submit(&self.cfg, &self.folder, &mut self.row);
        self.row["finished_ns"] = json!(clock());
    }

    fn binary(&mut self) -> String {
        if env::var_os("NATIVE_GATE").is_some() {
            fs::write(self.folder.join("waiting"), b"").unwrap();
            for _ in 0..30000 {
                if self.folder.join("resume").exists() {
                    break;
                }
                std::thread::sleep(Duration::from_millis(1));
            }
            assert!(self.folder.join("resume").exists());
        }
        let mut imports = json!({});
        let mut members = vec![];
        let mut xid = None;
        for name in [LEX, XID, BIAS] {
            let rec = selected(&self.folder, &self.cfg, &self.args, name, name != XID);
            // PIE2 requires all three inputs beside the output. Use the
            // same validated inodes in our private link directory.
            let lib = Path::new(text(&rec["path"]));
            let staged = self.stage.join(lib.file_name().unwrap());
            fs::hard_link(lib, &staged).unwrap();
            assert_eq!(hash(&staged), rec["archive"]);
            if name == LEX {
                xid = Some(rec["xid"].clone());
            }
            if name == XID {
                assert_eq!(xid.as_ref().unwrap(), &rec["metadata"]);
            }
            imports[name] = rec["archive"].clone();
            members.push(text(&rec["product"]).to_owned());
        }
        self.row["imports"] = imports;
        let mut extra = self.cfg["program_env"].clone();
        extra["GPU_GRAPH_OWNER"] = json!(self.cfg["graph_id"].to_string());
        extra["GPU_GRAPH_MEMBERS"] = json!(members.join(","));
        let log = self.invoke("program", extra);
        for name in [LEX, XID, BIAS] {
            let rec = selected(&self.folder, &self.cfg, &self.args, name, name != XID);
            let lib = Path::new(text(&rec["path"]));
            let staged = self.stage.join(lib.file_name().unwrap());
            assert_eq!(hash(&staged), self.row["imports"][name]);
            fs::remove_file(staged).unwrap();
        }
        self.row["product"] = json!(field(&log, "GPU receipt crate=compiler ", "object="));
        log
    }

    fn dependency(&mut self) -> String {
        let name = self.name.clone();
        let log = self.invoke(&name, self.cfg["selectors"].clone());
        self.row["nonce"] = json!(field(&log, "GPU resident ", "nonce=")
            .parse::<u64>()
            .unwrap());
        if name == XID {
            self.row["scope"] = json!(field(&log, "GPU library ", "scope="));
            self.row["request"] = json!(field(&log, "GPU receipt crate=unicode_xid ", "request="));
            self.row["product"] = json!(field(&log, "GPU receipt crate=unicode_xid ", "object="));
        } else {
            self.row["request"] = json!(field(&log, "GPU constant crate=bench_input ", "request="));
            self.row["product"] =
                json!(field(&log, "GPU constant crate=bench_input ", "interface="));
            self.row["type"] = json!(field(&log, "GPU scalar name=BIAS ", "type="));
            self.row["value"] = json!(field(&log, "GPU scalar name=BIAS ", "value="));
        }
        log
    }

    fn verify_member(&mut self, lib: &Path) {
        // The fork emits GNU archives. Inspect the checked member directly
        // without spawning two external archive tools on each library.
        let archive = fs::read(lib).unwrap();
        let mut data = archive.strip_prefix(b"!<arch>\n").unwrap();
        let mut names = vec![];
        let mut table = "";
        let mut object = None;
        while !data.is_empty() {
            let (header, rest) = data.split_at(60);
            assert_eq!(&header[58..], b"\x60\n");
            let length = std::str::from_utf8(&header[48..58])
                .unwrap()
                .trim()
                .parse::<usize>()
                .unwrap();
            let (contents, next) = rest.split_at(length);
            data = &next[length % 2..];
            let short = std::str::from_utf8(&header[..16]).unwrap().trim_end();
            let name = match short {
                "/" => continue,
                "//" => {
                    table = std::str::from_utf8(contents).unwrap();
                    continue;
                }
                long if long.starts_with('/') => {
                    let offset = long[1..].parse::<usize>().unwrap();
                    table[offset..].split_once("/\n").unwrap().0
                }
                other => other.strip_suffix('/').unwrap(),
            };
            names.push(name);
            if name.ends_with(".resident_gpu.rcgu.o") {
                assert!(object.replace(contents).is_none());
            }
        }
        let body = object.unwrap();
        assert!(body.starts_with(b"\x7fELF"));
        self.row["members"] = json!(names);
        if self.name == LEX {
            let packet = fs::read(self.folder.join("native.o")).unwrap();
            let end = packet.len() - 8;
            assert_eq!(&packet[end + 4..], b"LRM1");
            assert_eq!(
                body.len(),
                u32::from_le_bytes(packet[end..end + 4].try_into().unwrap()) as usize
            );
            assert!(body.len() + 136 < packet.len() && packet.starts_with(body));
            self.row["elf_bytes"] = json!(body.len());
            self.row["elf"] = json!(sha(body));
            self.row["object"] = json!(sha(&packet));
            self.row["product"] = json!(checksum(body));
        } else {
            assert_eq!(self.row["product"], checksum(body));
        }
    }

    fn publish(&mut self) {
        let name = self.name.clone();
        let stem = format!(
            "{}{}",
            name,
            self.args
                .iter()
                .find_map(|s| s.strip_prefix("extra-filename="))
                .unwrap()
        );
        let dep = self.stage.join(format!("{stem}.d"));
        let depinfo = fs::read_to_string(&dep)
            .unwrap()
            .replace(path(&self.stage), path(&self.dest));
        assert!(depinfo.contains(path(&self.dest)) && !depinfo.contains(path(&self.stage)));
        fs::write(&dep, &depinfo).unwrap();
        let mut files = vec![dep];
        if name == BIN {
            let exe = self.stage.join(&stem);
            assert_eq!(checksum(&fs::read(&exe).unwrap()), self.row["product"]);
            self.row["binary"] = json!(hash(&exe));
            files.push(exe);
        } else {
            let lib = self.stage.join(format!("lib{stem}.rlib"));
            if name != BIAS {
                self.verify_member(&lib);
            }
            let meta = lib.with_extension("rmeta");
            self.row["archive"] = json!(hash(&lib));
            self.row["metadata"] = json!(hash(&meta));
            files.extend([meta, lib]);
        }
        assert_eq!(
            self.row["sources"],
            sources(&self.source, &name),
            "source changed during compile"
        );
        assert_eq!(fs::read_dir(&self.stage).unwrap().count(), files.len());
        let mut artifacts = json!({});
        let mut moves = vec![];
        for file in files {
            let dest = self.dest.join(file.file_name().unwrap());
            artifacts[path(&dest)] = json!(hash(&file));
            moves.push((file, dest));
        }
        self.row["path"] = json!(moves.last().unwrap().1);
        self.row["artifacts"] = artifacts;
        let file = self.folder.join(format!("{name}.json"));
        let pending = self.folder.join(format!("{name}.pending"));
        assert!(!file.exists());
        let marker = generation(&moves.last().unwrap().1);
        if !marker.exists() {
            assert!(
                moves.iter().all(|(_, p)| !p.exists()),
                "unowned Cargo outputs"
            );
        }
        let mut stamp = File::options()
            .write(true)
            .create(true)
            .truncate(false)
            .open(marker)
            .unwrap();
        stamp.try_lock().expect("concurrent native publication");
        // A killed writer releases the lock, leaving an invalid generation.
        // Withdraw old linker inputs before replacing dependency information.
        // A retry can replace these exact paths without cleaning its target.
        stamp.set_len(0).unwrap();
        for (_, dest) in moves.iter().rev() {
            if let Err(e) = fs::remove_file(dest) {
                assert_eq!(e.kind(), io::ErrorKind::NotFound, "withdraw {dest:?}: {e}");
            }
        }
        for (index, (file, dest)) in moves.iter().enumerate() {
            fs::rename(file, dest).unwrap();
            if index == 0 && env::var("NATIVE_INTERRUPT").as_deref() == Ok(name.as_str()) {
                fs::write(
                    self.folder.join("publishing"),
                    std::process::id().to_string(),
                )
                .unwrap();
                std::thread::sleep(Duration::from_secs(30));
                panic!("publication interruption not delivered");
            }
        }
        self.row["end_ns"] = json!(clock());
        let raw = serde_json::to_vec(&self.row).unwrap();
        fs::write(&pending, &raw).unwrap();
        stamp.write_all(sha(&raw).as_bytes()).unwrap();
        fs::rename(pending, file).unwrap();
    }
}

fn main() {
    let start = clock();
    let mut args = env::args().skip(1);
    let stock = args.next().unwrap();
    let args: Vec<_> = args.collect();
    assert_eq!(stock, var("RUSTC"));
    if !args.iter().any(|a| a == "--out-dir") {
        assert!(args.iter().any(|a| a == "-vV" || a.starts_with("--print=")));
        panic!("{}", Command::new(stock).args(args).exec());
    }
    let folder = PathBuf::from(var("GRAPH_ATTEMPT"));
    let cfg = load(&folder.join("config.json"));
    assert_eq!(stock, cfg["stock"]);
    assert_eq!(cfg["fork"], var("LPB_FORK"));
    assert_eq!(cfg["policy"], "resolved");
    assert_eq!(cfg["graph_id"].to_string(), var("GPU_GRAPH_ID"));
    let dest = PathBuf::from(option(&args, "--out-dir"));
    assert_eq!(cfg["deps"], path(&dest));
    let name = option(&args, "--crate-name").to_owned();
    assert!(matches!(name.as_str(), XID | LEX | BIAS | BIN));
    let mut rust = args.iter().filter(|s| s.ends_with(".rs"));
    let source = Path::new(rust.next().unwrap()).canonicalize().unwrap();
    assert!(rust.next().is_none());
    let inputs = sources(&source, &name);
    let row = json!({
        "attempt":folder,"graph_id":cfg["graph_id"],"args":args,
        "source":source,"source_sha256":sha(&serde_json::to_vec(&inputs).unwrap()),"sources":inputs,
        "cwd":env::current_dir().unwrap(),"begin_ns":start,
        "native":{"server_pid":var("NATIVE_PID").parse::<u32>().unwrap(),"starts":[]}
    });
    let stage = folder.join(format!("{name}.stage"));
    fs::create_dir(&stage).unwrap();
    let mut session = Session {
        cfg,
        folder,
        source,
        dest,
        stage,
        name,
        args,
        row,
    };
    let diagnostics = match session.name.as_str() {
        LEX => session.lexer(),
        BIN => session.binary(),
        _ => session.dependency(),
    };
    session.publish();
    eprint!("{diagnostics}");
}
