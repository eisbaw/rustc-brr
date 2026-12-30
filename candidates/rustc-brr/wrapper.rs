//! A RUSTC_WRAPPER that leaves out a compilation if nothing that it read has changed: the same arguments, environment and sources, the same
//! crate hash of every crate below it, and the same hash of every item that it looked up in them. A program is then only linked again,
//! and not even that if none of these crates was written since. The results of the last two compilations are kept, see `results`.
//! For rustc with `-Zinterface-hash`, which writes three files next to the metadata of a crate:
//!   libx.items    a hash of what the metadata says about each item
//!   libx.used     the crates it was compiled with, and which of their items it read
//!   libx.symbols  the symbols that its code needs from other crates
//! Without these files, everything goes to rustc. A crate that was compiled in this folder before gets huge pages, see `huge_pages`.
//! BRR_LOG names a file for what was left out, and why the rest was not.
use std::collections::HashSet;
use std::ffi::{OsStr, OsString};
use std::hash::{DefaultHasher, Hash, Hasher};
use std::io::{BufRead, Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::MetadataExt;
use std::os::unix::process::{CommandExt, ExitStatusExt, parent_id};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio, exit};
use std::time::SystemTime;
use std::{env, fs};

const HEADER: &[u8] = b"rust\0\0\0\x0b";
// In the order of `Part` in rustc_metadata. The first: or anything else.
const KINDS: [&str; 7] = ["items, names", "bodies", "futures", "lines of futures", "modules", "types with impls", "traits with impls"];
const NONE: [u8; 8] = [0xff; 8]; // the hash of an item that is not there
/// What the compiler, Cargo and this wrapper were built from (build.sh). rustc says the same version after a change of the patches, so Cargo would take crates from before
/// it as fresh. It asks for the version through the wrapper. As a part of the crate hash, it also keeps the state for later edits apart.
const ID: Option<&str> = option_env!("BRR_ID");

/// How many results of a crate are kept: the last one, and the one before it, for an edit that is undone, or a branch that was built before.
const RESULTS: usize = 2;

fn modified(p: &Path) -> Option<SystemTime> {
    fs::metadata(p).and_then(|m| m.modified()).ok()
}
/// When anything about a file has changed. `cp -p` and archives set the time of the content to an old one, but not this one.
fn changed(p: &Path) -> Option<SystemTime> {
    let m = fs::metadata(p).ok()?;
    Some(SystemTime::UNIX_EPOCH + std::time::Duration::new(m.ctime().try_into().ok()?, m.ctime_nsec() as u32))
}
/// Gives a file the present time of the file system. That can be a few milliseconds behind the clock, and Cargo takes from it when it starts a crate. With the time
/// of the clock, a library would be newer than a crate that is started right after it, and Cargo would build that crate again the next time.
fn touch(p: &Path) -> std::io::Result<()> {
    unsafe extern "C" {
        fn futimens(file: i32, times: *const std::ffi::c_void) -> i32;
    }
    let f = fs::File::open(p)?;
    // SAFETY: The file is open, and without times the function reads no memory.
    if unsafe { futimens(f.as_raw_fd(), std::ptr::null()) } == 0 { Ok(()) } else { Err(std::io::Error::last_os_error()) }
}
fn stamp(p: &Path) -> Option<String> {
    let m = fs::metadata(p).ok()?;
    Some(format!("{}.{:09}/{}", m.mtime(), m.mtime_nsec(), m.len()))
}
/// Which file this is, whatever time it has now: when it was made, its number and size. Compilers replace their results by new files, so nothing else is in it later.
/// The number alone could belong to another file after this one is deleted. Nothing if the file system does not say when.
fn birth(p: &Path) -> Option<String> {
    let m = fs::metadata(p).ok()?;
    let at = m.created().ok()?.duration_since(SystemTime::UNIX_EPOCH).ok()?;
    Some(format!("{}/{}/{}", at.as_nanos(), m.ino(), m.len()))
}
/// A result of a compiler that says nothing about its content: a macro, or the standard library. See `same_file`.
fn file_mark(p: &Path) -> Option<String> {
    Some(format!("{}+{}", stamp(p)?, birth(p).unwrap_or_default()))
}
/// It is the same if it has the same time, as in a copy of the build folder, or if it is the same file.
fn same_file(p: &Path, was: &str) -> bool {
    let now = file_mark(p);
    let parts = now.as_ref().and_then(|n| n.split_once('+')).zip(was.split_once('+'));
    parts.is_some_and(|(now, was)| now.0 == was.0 || now.1 == was.1 && !was.1.is_empty())
}
/// Which file this is, when anything about it has changed, and its size. `cp -p` and archives set the time of the content, so another file of the same size can
/// have the same one.
fn state(p: &Path) -> Option<String> {
    let m = fs::metadata(p).ok()?;
    Some(format!("{}.{:09}-{}-{}/{}", m.ctime(), m.ctime_nsec(), m.dev(), m.ino(), m.len()))
}
/// A line about a file that a compilation has read: its state, and a hash of what is in it, in case only the time changes, as when a branch is
/// checked out and left again. The state is taken first: if the file is saved in between, it has another one afterwards.
fn source(p: &Path) -> Option<String> {
    let at = state(p)?;
    Some(format!("source {at} {} {}", fs::read(p).map_or("-".into(), |b| hash(&b)), p.display()))
}
fn hash(bytes: &[u8]) -> String {
    // FNV with 128 bits, eight bytes at a time.
    let mut h: u128 = 0x6c62272e07bb014262b821756295c58d;
    for c in bytes.chunks(8) {
        let mut b = [0; 8];
        b[..c.len()].copy_from_slice(c);
        h = (h ^ u64::from_le_bytes(b) as u128 ^ (c.len() as u128) << 64).wrapping_mul(0x0000000001000000000000000000013b);
        h ^= h >> 67;
    }
    format!("{h:032x}")
}
/// The crate hash in the header of the metadata, if rustc wrote the hashes of the items too. Not for the standard library, and not
/// for macros, because their metadata does not say what they do.
fn crate_hash(p: &Path) -> Option<String> {
    let mut b = [0; 40];
    let read = fs::File::open(p.with_extension("rmeta")).and_then(|mut f| f.read_exact(&mut b));
    if p.with_extension("items").exists() && read.is_ok() {
        // Without this, everything would still work, but nothing would be left out.
        assert!(b.starts_with(HEADER), "{} has a format that this wrapper does not know", p.display());
        return Some(b[24..].iter().map(|x| format!("{x:02x}")).collect());
    }
    None
}
/// Waits until a library that is being compiled has all its metadata ("rmeta"), or is written ("rlib"). With early metadata (Headstart), dependents start before
/// that; rustc then holds a lock until the full metadata and the list of items are written. Meanwhile, as when rustc itself waits, Cargo
/// may give the job slot to others.
fn wait(p: &Path, kind: &str) {
    let lock = format!("{}.lock", p.with_extension(kind).display());
    if let Ok(f) = fs::File::open(lock)
        && f.try_lock_shared().is_err()
    {
        let tell = |what: &str| eprintln!("{{\"$message_type\":\"artifact\",\"artifact\":\"\",\"emit\":\"{what}\"}}");
        tell("wait-metadata");
        let _ = f.lock_shared();
        tell("resume");
    }
}
/// Writes all of a file or nothing, also if the disk is full or the process is killed.
fn put(p: &Path, bytes: &[u8]) -> std::io::Result<()> {
    let new = p.with_added_extension("new");
    fs::write(&new, bytes)?;
    fs::rename(new, p)
}
/// Asks for huge pages if this crate has been compiled in this build folder before, in the words of the jemalloc in rustc. rustc stops using them when the
/// kernel has no free ones left, see `huge_pages.rs` in the patch. In a full build, where many compilers share what is free, they save nothing. Whoever sets
/// MALLOC_CONF decides instead.
fn huge_pages(rustc: &mut Command, args: &[String]) {
    let after = |n: &str| args.iter().position(|a| a == n).and_then(|i| args.get(i + 1));
    let extra = args.iter().find_map(|a| a.strip_prefix("extra-filename=").or(a.strip_prefix("-Cextra-filename="))).unwrap_or("");
    let (Some(name), Some(dir)) = (after("--crate-name"), after("--out-dir")) else { return };
    if env::var_os("MALLOC_CONF").is_none() && Path::new(dir).join(format!("{name}{extra}.d")).exists() {
        rustc.env("MALLOC_CONF", "thp:always,metadata_thp:always");
    }
}
type Pair = [[u8; 8]; 2]; // a key and a hash
fn numbers(bytes: &[u8]) -> &[[u8; 8]] {
    bytes.as_chunks().0
}
/// The rest of a sorted list after everything that is `before`. Looks near the start first, in steps that double.
fn skip<T>(list: &[T], before: impl Fn(&T) -> bool) -> &[T] {
    let mut end = 1;
    while list.get(end - 1).is_some_and(&before) {
        end *= 2;
    }
    let near = &list[end / 2..list.len().min(end)];
    &list[end / 2 + near.partition_point(before)..]
}
/// An .items file: a hash of the rest, the number of pairs, the pairs, and three numbers for the impls that belong to a type
/// and a trait: the keys of both, and a hash. All sorted.
struct Items(Vec<u8>);
impl Items {
    fn read(p: &Path) -> Option<Items> {
        fs::read(p.with_extension("items")).ok().map(Items).filter(|i| i.0.len() >= 16 && i.0.len() / 8 >= 2 + 2 * i.len())
    }
    /// The hash of the rest, without reading it.
    fn hash(p: &Path) -> Option<String> {
        let mut b = [0; 8];
        fs::File::open(p.with_extension("items")).ok()?.read_exact(&mut b).ok()?;
        Some(format!("{:016x}", u64::from_le_bytes(b)))
    }
    fn len(&self) -> usize {
        u64::from_le_bytes(numbers(&self.0)[1]) as usize
    }
    fn pairs(&self) -> &[Pair] {
        numbers(&self.0)[2..2 + 2 * self.len()].as_chunks().0
    }
    /// The hash of an item for someone who depends on these keys. For a type, it includes its impls of the traits in there.
    fn value(&self, key: [u8; 8], keys: &HashSet<[u8; 8]>) -> [u8; 8] {
        let own = self.get(key).unwrap_or(NONE);
        let number = u64::from_le_bytes;
        let impls: &[[[u8; 8]; 3]] = numbers(&self.0)[2 + 2 * self.len()..].as_chunks().0;
        let impls = impls[impls.partition_point(|i| number(i[0]) < number(key))..].iter().take_while(|i| i[0] == key);
        let mut impls = impls.filter(|i| keys.contains(&i[1])).peekable();
        if impls.peek().is_none() {
            return own;
        }
        let mut h = DefaultHasher::new();
        own.hash(&mut h);
        impls.for_each(|i| i.hash(&mut h));
        h.finish().to_le_bytes()
    }
    /// What a key stands for, for the log. See `item_key` in rustc: an item has a key for each kind of entry.
    fn kind(&self, key: [u8; 8]) -> &'static str {
        let as_kind = |n: usize| (n as u64 + 1).wrapping_mul(0x9e37_79b9_7f4a_7c15);
        let row = |n| (u64::from_le_bytes(key) ^ as_kind(n) ^ as_kind(0)).to_le_bytes();
        (1..KINDS.len()).find(|&n| self.get(row(n)).is_some()).map_or(KINDS[0], |n| KINDS[n])
    }
    fn get(&self, key: [u8; 8]) -> Option<[u8; 8]> {
        let number = u64::from_le_bytes;
        self.pairs().binary_search_by_key(&number(key), |p| number(p[0])).ok().map(|i| self.pairs()[i][1])
    }
    /// The pairs of those keys that are in here. The keys have to be sorted. Each list skips what is before the next one of
    /// the other, so the time depends on the shorter one.
    fn get_sorted(&self, mut keys: &[[u8; 8]]) -> Vec<Pair> {
        let (mut pairs, mut found) = (self.pairs(), vec![]);
        while let Some(&key) = keys.first() {
            pairs = skip(pairs, |p| u64::from_le_bytes(p[0]) < u64::from_le_bytes(key));
            let Some(&next) = pairs.first() else { break };
            if next[0] == key {
                found.push(next);
                keys = &keys[1..];
            } else {
                keys = skip(keys, |&k| u64::from_le_bytes(k) < u64::from_le_bytes(next[0]));
            }
        }
        found
    }
}
/// The crates that a library was compiled with, and the keys of the items that it read in each.
struct Used {
    crates: Vec<(PathBuf, usize)>,
    keys: Vec<u8>,
}
/// The time and size of rustc and of the library with everything in it. Nothing is kept if they are not found.
fn compiler(rustc: &str) -> Option<String> {
    let in_path = || env::split_paths(&env::var_os("PATH")?).map(|d| d.join(rustc)).find(|p| p.is_file());
    let rustc = if rustc.contains('/') { PathBuf::from(rustc) } else { in_path()? };
    let real = fs::canonicalize(&rustc).ok()?;
    let mut all = vec![stamp(&real)?];
    let libraries = fs::read_dir(real.parent()?.parent()?.join("lib")).into_iter().flatten().flatten().map(|f| f.path());
    all.extend(libraries.filter(|p| p.file_name().is_some_and(|n| n.to_string_lossy().starts_with("librustc_driver"))).filter_map(|p| stamp(&p)));
    all.sort();
    (all.len() > 1).then(|| all.join(" "))
}
#[derive(PartialEq)]
enum Kind {
    /// Its result is kept. Also a program that is only checked.
    Library,
    /// Is linked again.
    Program,
    /// Is kept, but contains the code of all crates below it, too, so all of them have to be the same.
    Macro,
}
struct Unit {
    args: Vec<String>,
    dir: PathBuf,
    name: String,
    kind: Kind,
    lock: Option<fs::File>,
}
impl Unit {
    /// All that Cargo builds or checks, except for build scripts.
    fn new(args: Vec<String>) -> Option<Unit> {
        let after = |n: &str| args.iter().position(|a| a == n).and_then(|i| args.get(i + 1));
        let krate = after("--crate-name")?;
        let types: Vec<_> = args.windows(2).filter(|w| w[0] == "--crate-type").map(|w| &w[1]).collect();
        let emit = args.iter().find_map(|a| a.strip_prefix("--emit="))?;
        let json = args.iter().any(|a| a.starts_with("--error-format=json"));
        let test = args.iter().any(|a| a == "--test");
        let library = !test && types.iter().all(|t| *t == "lib" || *t == "rlib") && !types.is_empty();
        let program = (types == ["bin"] || test && types.is_empty()) && !krate.starts_with("build_script_");
        let hashes = args.iter().any(|a| a == "-Zinterface-hash");
        let kind = match (emit.contains("metadata"), emit.contains("link")) {
            (true, _) if library => Kind::Library,
            (true, false) if program && hashes => Kind::Library,
            (_, true) if program && hashes => Kind::Program,
            (_, true) if types == ["proc-macro"] && !test && hashes => Kind::Macro,
            _ => return None,
        };
        // `cargo expand` only prints the program: none of the files are written.
        let prints = args.iter().any(|a| a.contains("unpretty="));
        if !emit.contains("dep-info") || !json || prints || args.iter().any(|a| a.starts_with('@')) {
            return None;
        }
        let extra = args.iter().find_map(|a| a.strip_prefix("extra-filename=").or(a.strip_prefix("-Cextra-filename="))).unwrap_or("");
        let (dir, name) = (PathBuf::from(after("--out-dir")?), format!("{krate}{extra}"));
        let mut unit = Unit { args, dir, name, kind, lock: None };
        unit.lock = unit.lock();
        Some(unit)
    }
    /// Waits until nobody else compiles or links this crate. Cargo has a lock for that, but it ends with Cargo. If only Cargo is killed, its rustc goes on, and
    /// writes the same files as the next one. So rustc and linkers inherit this lock, as their input: an empty file, so they read nothing, as from Cargo.
    /// Without a lock, as on some file systems, everything goes on as with Cargo alone.
    fn lock(&self) -> Option<fs::File> {
        let f = fs::OpenOptions::new().read(true).write(true).create(true).truncate(false).open(self.file("lock")).ok()?;
        // Linkers may leave a process behind that cleans up. That is no reason for a message.
        for _ in 0..1000 {
            match f.try_lock() {
                Ok(()) => return Some(f),
                Err(fs::TryLockError::WouldBlock) => std::thread::sleep(std::time::Duration::from_millis(1)),
                Err(_) => return None,
            }
        }
        // Cargo keeps what a compiler says, and says it again in each later build. So this goes to the terminal, if there is one.
        let why = format!("wrapper: waits until an older compiler of {} has ended, whose Cargo was killed\n", self.name);
        if fs::OpenOptions::new().write(true).open("/dev/tty").and_then(|mut t| t.write_all(why.as_bytes())).is_err() {
            eprint!("{why}");
        }
        f.lock().ok()?;
        Some(f)
    }
    fn input(&self) -> Stdio {
        self.lock.as_ref().and_then(|f| f.try_clone().ok()).map_or(Stdio::null(), Stdio::from)
    }
    fn file(&self, kind: &str) -> PathBuf {
        match kind {
            "d" => self.dir.join(format!("{}.d", self.name)),
            "program" => self.dir.join(&self.name),
            "rmeta" | "rlib" | "so" | "items" | "used" | "symbols" => self.dir.join(format!("lib{}.{kind}", self.name)),
            _ => self.dir.join(format!(".{}.{kind}", self.name)),
        }
    }
    /// What is kept.
    fn outputs(&self) -> &[&str] {
        let links = self.args.iter().any(|a| a.starts_with("--emit=") && a.contains("link"));
        match self.kind {
            Kind::Library if links => &["rmeta", "rlib"],
            Kind::Library => &["rmeta"],
            Kind::Macro => &["so"],
            Kind::Program => &[],
        }
    }
    /// Whether the finished program is kept, too: Cargo removes it before it calls the compiler. It does not do that with tests, which are many and large.
    /// What is kept is the same file by another name. mold would write into it, so both names go away before the linker runs.
    fn keeps_program(&self) -> bool {
        self.kind == Kind::Program && !self.args.iter().any(|a| a == "--test")
    }
    /// The hashes of the items, which belong to the metadata. A program that is only checked has none.
    fn list(&self) -> &[&str] {
        let library = self.kind == Kind::Library && self.args.windows(2).any(|w| w[0] == "--crate-type" && w[1] != "bin");
        if library && self.args.iter().any(|a| a == "-Zinterface-hash") { &["items"] } else { &[] }
    }
    fn call(&self) -> Option<String> {
        let ours = |v: &String| ["\"CARGO", "\"RUST", "\"OUT_DIR"].iter().any(|p| v.starts_with(p)) && !v.contains("MAKEFLAGS");
        let mut vars: Vec<_> = env::vars_os().map(|(k, v)| format!("{k:?}={v:?}")).filter(ours).collect();
        vars.sort();
        let compiler = compiler(&self.args[0]);
        Some(hash(format!("{} {:?} {:?} {vars:?}", compiler?, self.args, env::current_dir().ok()).as_bytes()))
    }
    /// When build scripts ran whose files or variables this crate can see. Cargo compiles it again after that, and rustc
    /// does not say what it takes from there: C libraries, and what macros read.
    fn scripts(&self) -> Option<Vec<String>> {
        let ran = |dir: &Path| dir.ancestors().take(8).flat_map(|d| [d.join("run/invoked.timestamp"), d.join("invoked.timestamp")]).find(|p| p.exists());
        let own = env::var_os("OUT_DIR").map(|d| ran(Path::new(&d)).ok_or(()));
        let others = self.args.iter().filter_map(|a| a.strip_prefix("native=").or(a.strip_prefix("-Lnative="))).filter_map(|d| ran(Path::new(d)));
        let all = own.transpose().ok()?.into_iter().chain(others);
        all.map(|p| Some(format!("script {} {}", stamp(&p)?, p.display()))).collect()
    }
    fn sources(&self) -> Option<Vec<String>> {
        let text = fs::read_to_string(self.file("d")).ok()?;
        let files = text.lines().filter(|l| !l.starts_with('#')).filter_map(|l| l.strip_suffix(':')).map(|p| p.replace("\\ ", " "));
        let mut v: Vec<String> = files.map(|p| source(Path::new(&p))).collect::<Option<_>>()?;
        v.extend(text.lines().filter_map(|l| l.strip_prefix("# env-dep:")).map(|l| format!("variable {l}")));
        Some(v)
    }
    /// Files that messages quote. Some are sources of other crates, with lines that nothing else depends on.
    fn quoted(messages: &[u8]) -> Option<Vec<String>> {
        let text = std::str::from_utf8(messages).ok()?;
        let files: HashSet<&str> = text.split("\"file_name\":\"").skip(1).filter_map(|t| t.split_once('"')).map(|t| t.0).collect();
        if files.iter().any(|f| f.contains('\\')) {
            return None;
        }
        // Those of the standard library are not there.
        Some(files.into_iter().filter_map(|p| source(Path::new(p))).collect())
    }
    fn used(&self) -> Option<Used> {
        let b = fs::read(self.file("used")).ok()?;
        let end = b.windows(2).position(|w| w == b"\n\n")?;
        let line = |l: &str| l.split_once(' ')?.1.split_once(' ').and_then(|(n, p)| Some((PathBuf::from(p), n.parse().ok()?)));
        Some(Used { crates: std::str::from_utf8(&b[..end]).ok()?.lines().map(line).collect::<Option<_>>()?, keys: b[end + 2..].to_vec() })
    }
    /// The folders with results of this crate, the last used one first. One that is not finished has no record, and comes last.
    /// What is in them: record, needs, a copy of the list of sources, what is kept (see `outputs`), and for a program its object files and the linker's command.
    fn results(&self) -> Vec<(Option<SystemTime>, PathBuf)> {
        let folders = fs::read_dir(self.file("results")).into_iter().flatten().flatten().map(|d| d.path());
        let mut all: Vec<_> = folders.map(|d| (modified(&d.join("record")), d)).collect();
        all.sort_by(|a, b| b.cmp(a));
        all
    }
    /// Each compilation has its own folder. The object files of a program are linked from there. A linker that patches its last output takes it for the same command if only the end of `rustcXXXXXX` differs, as in the folders for temporary files
    /// that rustc makes itself.
    fn new_result(&self, began: SystemTime) -> PathBuf {
        let all = self.file("results");
        let _ = fs::create_dir_all(&all);
        let time = began.duration_since(SystemTime::UNIX_EPOCH).map_or(0, |t| t.as_micros() as u64);
        let name = |n: u64| (0..6).map(|i| char::from_digit((n / 36u64.pow(i) % 36) as u32, 36).unwrap()).collect::<String>();
        let mut folders = (time..time + 1000).map(|n| all.join(format!("rustc{}", name(n))));
        folders.find(|f| fs::create_dir(f).is_ok()).unwrap_or(all.join(time.to_string()))
    }
    /// What the last compilation was made from, one thing on each line; and for each crate the number of the items it read
    /// or linked to, and their keys and hashes. An item that was not there has no hash, but looking for it counts.
    fn record(&self) -> Option<(Vec<String>, Vec<u8>)> {
        // With other files than object code there are no symbols, and then it could have used any.
        let links = self.kind != Kind::Macro && self.args.iter().any(|a| a.starts_with("--emit=") && a.contains("link"));
        let (used, symbols) = (self.used()?, if links { fs::read(self.file("symbols")).ok()? } else { vec![] });
        let (mut lines, mut needs, mut keys) = (vec![format!("call {}", self.call()?)], vec![], numbers(&used.keys));
        lines.extend(self.sources()?);
        lines.extend(self.scripts()?);
        if self.kind == Kind::Macro {
            let code = |p: &PathBuf| Some(p.with_extension("rlib")).filter(|p| p.exists()).unwrap_or(p.clone());
            for p in used.crates.iter().map(|c| code(&c.0)) {
                wait(&p, "rlib");
                lines.push(format!("file {} {}", file_mark(&p)?, p.display()));
            }
            return Some((lines, vec![]));
        }
        for (p, n) in &used.crates {
            wait(p, "rmeta");
            let mine = keys.split_off(..*n)?;
            lines.push(match crate_hash(p) {
                Some(hash) => format!("crate {hash} {}", p.display()),
                None => format!("file {} {}", file_mark(p)?, p.display()),
            });
            // The crate hash alone does not say what is in the crate.
            if p.with_extension("items").exists() {
                let items = Items::read(p)?;
                lines.push(format!("items {} {}", Items::hash(p)?, p.display()));
                let keys = mine.iter().copied().collect();
                let mut pairs: Vec<Pair> = mine.iter().map(|&k| [k, items.value(k, &keys)]).collect();
                pairs.extend(items.get_sorted(numbers(&symbols)));
                needs.extend((pairs.len() as u64).to_le_bytes());
                needs.extend(pairs.as_flattened().as_flattened());
            }
        }
        Some((lines, needs))
    }
    /// Whether one of the kept results holds. If not, why the last one does not.
    fn answer(&self) -> Result<(), String> {
        let mut why = None;
        for (i, (_, result)) in self.results().iter().filter(|r| r.0.is_some()).enumerate() {
            match self.holds(result, i == 0) {
                Ok(()) => return Ok(()),
                Err(e) => _ = why.get_or_insert(e),
            }
        }
        Err(why.unwrap_or("new".into()))
    }
    /// Whether a result still holds. Then it is put in place again, and its messages are repeated.
    fn holds(&self, result: &Path, last: bool) -> Result<(), String> {
        let old = fs::read_to_string(result.join("record")).map_err(|e| e.to_string())?;
        let (made_from, messages) = old.split_once("\n\n").ok_or("damaged")?;
        let needs = fs::read(result.join("needs")).map_err(|_| "no list of used items")?;
        let mut needs = numbers(&needs);
        let (mut now, mut link, mut made) = (String::new(), None, "");
        for l in made_from.lines() {
            let (kind, rest) = l.split_once(' ').ok_or("damaged")?;
            let (was, p) = rest.split_once(' ').unwrap_or((rest, ""));
            let path = Path::new(p);
            let same = match kind {
                "call" => self.call().as_deref() == Some(was),
                "crate" => {
                    wait(path, "rmeta");
                    crate_hash(path).as_deref() == Some(was)
                }
                "link" => {
                    link = fs::read(result.join("command")).ok();
                    link.as_ref().is_some_and(|l| hash(l) == was)
                }
                "source" => {
                    let (content, file) = p.split_once(' ').ok_or("damaged")?;
                    let at = state(Path::new(file)).unwrap_or_default();
                    let size = |s: &str| s.split_once('/').map(|s| s.1.to_owned());
                    if at != was {
                        if size(&at) != size(was) || !fs::read(file).is_ok_and(|b| hash(&b) == content) {
                            return Err(format!("source {file}"));
                        }
                        now.push_str(&format!("source {at} {content} {file}\n"));
                        continue;
                    }
                    true
                }
                "script" => stamp(path).as_deref() == Some(was),
                "file" => {
                    wait(path, if self.kind == Kind::Macro { "rlib" } else { "rmeta" });
                    same_file(path, was)
                }
                "made" => {
                    made = rest;
                    continue;
                }
                "variable" => rest.split_once('=').map_or(env::var_os(rest).is_none(), |(k, v)| env::var(k).as_deref() == Ok(v)),
                "items" => {
                    let n = u64::from_le_bytes(*needs.split_off_first().ok_or("damaged")?) as usize;
                    let pairs: &[Pair] = needs.split_off(..2 * n).ok_or("damaged")?.as_chunks().0;
                    let hash = Items::hash(path).ok_or("no items")?;
                    if hash != was {
                        let new = Items::read(path).ok_or("no items")?;
                        let keys = pairs.iter().map(|p| p[0]).collect();
                        let changed: Vec<_> = pairs.iter().filter(|p| new.value(p[0], &keys) != p[1]).map(|p| new.kind(p[0])).collect();
                        if !changed.is_empty() {
                            let count = |k: &&str| changed.iter().filter(|c| *c == k).count();
                            let kinds = KINDS.iter().filter(|k| count(k) > 0).map(|k| format!("{} {k}", count(k)));
                            return Err(format!("{} of {}", kinds.collect::<Vec<_>>().join(", "), path.display()));
                        }
                        now.push_str(&format!("items {hash} {p}\n"));
                        continue;
                    }
                    true
                }
                _ => false,
            };
            if !same {
                return Err(format!("{kind} {p}"));
            }
            now.push_str(l);
            now.push('\n');
        }
        if self.kind == Kind::Program {
            let link = link.ok_or("no linker command")?;
            let (program, kept, libraries) = (self.file("program"), result.join("program"), Self::linked(&link));
            let start = SystemTime::now();
            let (was, at) = made.split_once(' ').ok_or("damaged")?;
            // Cargo removes a program before it calls the compiler, but not a test. Someone may have changed it since, and then the kept one, too.
            let there = || stamp(&program).as_deref() == Some(at) || stamp(&kept).as_deref() == Some(at) && fs::hard_link(&kept, &program).is_ok();
            if libraries != was || !there() {
                if self.keeps_program() {
                    let _ = (fs::remove_file(&program), fs::remove_file(&kept));
                }
                self.link(&link)?;
                if self.keeps_program() {
                    fs::hard_link(&program, &kept).map_err(|e| e.to_string())?;
                }
            }
            // Tests are built after the programs that they run. One that was just linked is new enough, and Bald only patches a program that has the time
            // that it left.
            if modified(&program).is_none_or(|t| t < start) {
                touch(&program).map_err(|e| e.to_string())?;
            }
            now.push_str(&format!("made {libraries} {}\n", stamp(&program).ok_or("no program")?));
        }
        let node = |p: &Path| fs::metadata(p).map(|m| m.ino()).ok();
        let same = |kind: &str| node(&result.join(kind)).is_some() && node(&result.join(kind)) == node(&self.file(kind));
        for kind in self.outputs().iter().chain(self.list()) {
            let (keep, p) = (result.join(kind), self.file(kind));
            if !same(kind) {
                let _ = fs::remove_file(&p);
                fs::hard_link(&keep, &p).map_err(|_| "no kept output")?;
            }
            // Cargo compiles a crate again if one below it is newer. Not earlier than here: with early metadata, those may just have been written.
            touch(&p).map_err(|e| e.to_string())?;
        }
        // rustc writes this one in place, so it is a copy.
        fs::copy(result.join("d"), self.file("d")).map_err(|e| e.to_string())?;
        if now.trim_end() != made_from || !last {
            put(&result.join("record"), format!("{now}\n{messages}").as_bytes()).map_err(|e| e.to_string())?;
        }
        std::io::stderr().write_all(messages.as_bytes()).map_err(|e| e.to_string())
    }
    fn words(command: &[u8]) -> impl Iterator<Item = &OsStr> {
        command.split(|b| *b == 0).map(OsStr::from_bytes)
    }
    /// The files that the command of a linker names: which libraries, and the times and sizes of the others. Also those that it finds by their name (`-l`)
    /// in the folders of the command (`-L`). It says nothing about the folders that a linker knows itself.
    fn linked(command: &[u8]) -> String {
        let words: Vec<_> = Self::words(command).collect();
        let after = |i: usize, option: &str| i > 0 && words[i - 1] == option;
        let begins = |w: &&OsStr, option: &str| w.as_bytes().strip_prefix(option.as_bytes()).filter(|r| !r.is_empty()).map(|r| OsStr::from_bytes(r).to_owned());
        let folders: Vec<_> = words.iter().enumerate().filter_map(|(i, w)| if after(i, "-L") { Some(w.into()) } else { begins(w, "-L") }).collect();
        let names = words.iter().filter_map(|w| begins(w, "-l")).flat_map(|n| ["a", "so"].map(|e| format!("lib{}.{e}", n.display())));
        let found = names.flat_map(|n| folders.iter().map(move |f| Path::new(f).join(&n)));
        // Folders get a new time with each file in them, and the word after "-o" is the program.
        let named = words.iter().enumerate().skip(1).filter(|(i, _)| !after(*i, "-o")).map(|(_, w)| PathBuf::from(w)).filter(|p| !p.is_dir());
        let stamps = named.chain(found).map(|p| {
            if p.extension().is_some_and(|e| e == "rlib") {
                wait(&p, "rlib"); // rustc holds this lock until the library is written
                birth(&p).or_else(|| stamp(&p)).unwrap_or_default()
            } else {
                stamp(&p).unwrap_or_default()
            }
        });
        hash(stamps.collect::<Vec<_>>().join(" ").as_bytes())
    }
    /// Links a program again: its object files are those of the last compilation, the libraries can be new. If anything is unusual,
    /// rustc compiles it, and explains what is wrong.
    fn link(&self, command: &[u8]) -> Result<(), String> {
        let mut words = command.strip_suffix(b"\0").ok_or("damaged")?.split(|b| *b == 0).map(OsStr::from_bytes);
        let mut linker = Command::new(words.next().ok_or("damaged")?);
        for a in words {
            if a.as_bytes().ends_with(b".rlib") {
                fs::metadata(a).map_err(|_| "a missing library")?;
            }
            linker.arg(a);
        }
        let done = linker.env("LC_ALL", "C").stdin(self.input()).output().map_err(|e| e.to_string())?;
        if done.status.success() && done.stdout.is_empty() && done.stderr.is_empty() { Ok(()) } else { Err("the linker".into()) }
    }
    fn compile(&self, cargo: u32) -> i32 {
        // Whether dependents of a library that was compiled before have to be compiled is only known when all of it is.
        // They wait for that, so early metadata would be of no use.
        let results = self.results();
        let early = self.args.iter().any(|a| a == "-Zearly-metadata") && results.iter().any(|r| r.0.is_some());
        for kind in ["used", "symbols", "items"] {
            let _ = fs::remove_file(self.file(kind));
        }
        if self.kind == Kind::Macro {
            let _ = fs::remove_file(self.file("so")); // see `keeps_program`
        } else if self.keeps_program() {
            let _ = fs::remove_file(self.file("program"));
        }
        for (_, old) in results.iter().filter(|r| r.0.is_some()).skip(RESULTS - 1).chain(results.iter().filter(|r| r.0.is_none())) {
            let _ = fs::remove_dir_all(old);
        }
        let began = SystemTime::now();
        let result = self.new_result(began);
        // rustc makes the link to the library itself, before the linker of a program reads it. Bald looks at the times of its inputs again after
        // linking, and a new link changes one of them. Then it links in full the next time.
        let keep_link = match self.kind {
            Kind::Program => Some(format!("-Zkeep-link={}", result.display())),
            _ if self.outputs().contains(&"rlib") => Some(format!("-Zkeep-library={}", result.join("rlib").display())),
            _ => None,
        };
        let mut rustc = Command::new(&self.args[0]);
        huge_pages(&mut rustc, &self.args);
        let mut child = rustc.args(&self.args[1..]).args(early.then_some("-Zearly-metadata-skip")).args(keep_link).stdin(self.input()).stderr(Stdio::piped()).spawn().unwrap();
        let mut messages = Vec::new();
        for l in std::io::BufReader::new(child.stderr.take().unwrap()).split(b'\n') {
            let mut l = l.unwrap();
            l.push(b'\n');
            if std::io::stderr().write_all(&l).is_err() {
                // Cargo is gone. rustc would end at this point if it had written to Cargo itself.
                let _ = child.kill();
                let _ = child.wait();
                return 1;
            }
            // That it waited does not belong to the result.
            if ![&b"\"emit\":\"wait-metadata\"}"[..], b"\"emit\":\"resume\"}"].iter().any(|e| l.trim_ascii_end().ends_with(e)) {
                messages.extend(l);
            }
        }
        let status = child.wait().unwrap();
        if !status.success() || self.keep(began, &messages, &result, cargo).is_none() {
            let _ = fs::remove_dir_all(&result);
        }
        if let Some(n) = status.signal() {
            eprintln!("wrapper: rustc was ended by signal {n} in {}", self.name);
        }
        status.code().unwrap_or(1)
    }
    fn keep(&self, began: SystemTime, messages: &[u8], result: &Path, cargo: u32) -> Option<()> {
        let (mut record, needs) = self.record()?;
        record.extend(Self::quoted(messages)?);
        // A source that was saved while rustc ran may not be what it read.
        let mut files = record.iter().filter_map(|l| l.strip_prefix("source ")?.splitn(3, ' ').nth(2));
        if !files.all(|p| changed(Path::new(p)).is_some_and(|t| t < began)) {
            return None;
        }
        for kind in self.outputs().iter().chain(self.list()).filter(|k| **k != "rlib") {
            fs::hard_link(self.file(kind), result.join(kind)).ok()?;
        }
        if self.outputs().contains(&"rlib") && !result.join("rlib").exists() {
            return None;
        }
        fs::copy(self.file("d"), result.join("d")).ok()?;
        if self.kind == Kind::Program {
            let command = fs::read(result.join("command")).ok()?;
            record.extend([format!("link {}", hash(&command)), format!("made {} {}", Self::linked(&command), stamp(&self.file("program"))?)]);
            if self.keeps_program() {
                fs::hard_link(self.file("program"), result.join("program")).ok()?;
            }
        }
        // The hashes in the record have to be of what rustc read. While Cargo lives, its lock keeps others from compiling a crate
        // below this one again. If it was killed, another Cargo may have done that before the hashes were read.
        if parent_id() != cargo {
            return None;
        }
        put(&result.join("needs"), &needs).ok()?;
        put(&result.join("record"), &[record.join("\n").as_bytes(), b"\n\n", messages].concat()).ok()
    }
}
fn main() {
    let cargo = parent_id();
    let mut all: Vec<OsString> = env::args_os().skip(1).collect();
    // Builds of tests run many linkers at once, and after an edit little else. mold asks for huge pages for all of its memory. Soon there are no
    // more free blocks of 2 MB, and the kernel takes files out of memory to make some. A single linker is a bit faster with huge pages. The linkers of
    // rustc and of this program inherit the variable, and no program that Cargo starts. Whoever sets it decides instead.
    if all.iter().any(|a| a == "--test") && env::var_os("MIMALLOC_ALLOW_THP").is_none() {
        // SAFETY: There is only this thread yet.
        unsafe { env::set_var("MIMALLOC_ALLOW_THP", "0") };
    }
    if let Some(id) = ID {
        if all[1..] == ["-vV"] {
            let status = Command::new(&all[0]).arg("-vV").status();
            println!("brr: {id}");
            exit(status.ok().and_then(|s| s.code()).unwrap_or(1));
        }
        if all.iter().any(|a| a == "--crate-name") {
            all.push(format!("-Cmetadata=brr-{id}").into());
        }
    }
    let text: Option<Vec<String>> = all.iter().map(|a| a.to_str().map(String::from)).collect();
    let mut rustc = Command::new(&all[0]);
    if let Some(args) = &text {
        huge_pages(&mut rustc, args);
    }
    if let Some(u) = text.and_then(Unit::new) {
        let same = u.answer();
        if let Some(mut f) = env::var_os("BRR_LOG").and_then(|p| fs::OpenOptions::new().append(true).create(true).open(p).ok()) {
            let _ = f.write_all(same.as_ref().map_or_else(|why| format!("compiled {} because of {why}\n", u.name), |_| format!("same {}\n", u.name)).as_bytes());
        }
        exit(if same.is_ok() { 0 } else { u.compile(cargo) });
    }
    let e = rustc.args(&all[1..]).exec();
    eprintln!("wrapper: {e}");
    exit(1);
}
