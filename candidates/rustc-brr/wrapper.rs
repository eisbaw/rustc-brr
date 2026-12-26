//! A RUSTC_WRAPPER that leaves out a compilation of a library if nothing that it read has changed: the same arguments,
//! environment and sources, the same crate hash of every crate below it, and the same hash of every item that it looked up
//! in them. A program is only linked again then. For rustc with `-Zinterface-hash`, which writes three files next to the metadata of a crate:
//!   libx.items    a hash of what the metadata says about each item
//!   libx.used     the crates it was compiled with, and which of their items it read
//!   libx.symbols  the symbols that its code needs from other crates
//! Without these files, everything goes to rustc. A crate that was compiled in this folder before gets huge pages, see `again`. BRR_LOG names a file for what was left out, and why the rest was not.
use std::collections::HashSet;
use std::ffi::{OsStr, OsString};
use std::hash::{DefaultHasher, Hash, Hasher};
use std::io::{BufRead, Read, Write};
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

fn stamp(p: &Path) -> Option<String> {
    let m = fs::metadata(p).ok()?;
    Some(format!("{}.{:09}/{}", m.mtime(), m.mtime_nsec(), m.len()))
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
/// The crate hash in the header of the metadata, if rustc wrote the hashes of the items too. Otherwise the time and size of
/// the file: for the standard library, and for macros, because their metadata does not say what they do.
fn identity(p: &Path) -> Option<String> {
    let mut b = [0; 40];
    let read = fs::File::open(p.with_extension("rmeta")).and_then(|mut f| f.read_exact(&mut b));
    if p.with_extension("items").exists() && read.is_ok() && b.starts_with(HEADER) {
        return Some(b[24..].iter().map(|x| format!("{x:02x}")).collect());
    }
    stamp(p)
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
/// Asks for huge pages if this crate has been compiled in this build folder before, in the words of the jemalloc in rustc. After an
/// edit, that saves 5 to 15% of the time. In a full build, many compilers at once look for free blocks of 2 MB, and if there are
/// few, that costs more than it saves. Whoever sets MALLOC_CONF decides instead.
fn again(rustc: &mut Command, args: &[String]) {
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
struct Unit {
    args: Vec<String>,
    dir: PathBuf,
    name: String,
    program: bool,
}
impl Unit {
    /// Libraries that Cargo builds with metadata and code, or with metadata alone, and programs, also tests, but no build scripts.
    fn new(args: Vec<String>) -> Option<Unit> {
        let after = |n: &str| args.iter().position(|a| a == n).and_then(|i| args.get(i + 1));
        let krate = after("--crate-name")?;
        let types: Vec<_> = args.windows(2).filter(|w| w[0] == "--crate-type").map(|w| &w[1]).collect();
        let emit = args.iter().find_map(|a| a.strip_prefix("--emit="))?;
        let json = args.iter().any(|a| a.starts_with("--error-format=json"));
        let test = args.iter().any(|a| a == "--test");
        let library = !test && types.iter().all(|t| *t == "lib" || *t == "rlib") && !types.is_empty() && emit.contains("metadata");
        let program = (types == ["bin"] || test && types.is_empty()) && emit.contains("link") && !krate.starts_with("build_script_") && args.iter().any(|a| a == "-Zinterface-hash");
        if !(library || program) || !emit.contains("dep-info") || !json || args.iter().any(|a| a.starts_with('@')) {
            return None;
        }
        let extra = args.iter().find_map(|a| a.strip_prefix("extra-filename=").or(a.strip_prefix("-Cextra-filename="))).unwrap_or("");
        let (dir, name) = (PathBuf::from(after("--out-dir")?), format!("{krate}{extra}"));
        Some(Unit { args, dir, name, program })
    }
    fn file(&self, kind: &str) -> PathBuf {
        match kind {
            "d" => self.dir.join(format!("{}.d", self.name)),
            "rmeta" | "rlib" | "items" | "used" | "symbols" => self.dir.join(format!("lib{}.{kind}", self.name)),
            _ => self.dir.join(format!(".{}.{kind}", self.name)),
        }
    }
    /// What is kept. A program is linked again instead.
    fn outputs(&self) -> &[&str] {
        if self.program {
            return &[];
        }
        let links = self.args.iter().any(|a| a.starts_with("--emit=") && a.contains("link"));
        if links { &["rmeta", "rlib"] } else { &["rmeta"] }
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
        all.map(|p| Some(format!("source {} {}", stamp(&p)?, p.display()))).collect()
    }
    fn sources(&self) -> Option<Vec<String>> {
        let text = fs::read_to_string(self.file("d")).ok()?;
        let files = text.lines().filter(|l| !l.starts_with('#')).filter_map(|l| l.strip_suffix(':')).map(|p| p.replace("\\ ", " "));
        let mut v: Vec<String> = files.map(|p| Some(format!("source {} {p}", stamp(Path::new(&p))?))).collect::<Option<_>>()?;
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
        Some(files.into_iter().filter_map(|p| Some(format!("source {} {p}", stamp(Path::new(p))?))).collect())
    }
    fn used(&self) -> Option<Used> {
        let b = fs::read(self.file("used")).ok()?;
        let end = b.windows(2).position(|w| w == b"\n\n")?;
        let line = |l: &str| l.split_once(' ')?.1.split_once(' ').and_then(|(n, p)| Some((PathBuf::from(p), n.parse().ok()?)));
        Some(Used { crates: std::str::from_utf8(&b[..end]).ok()?.lines().map(line).collect::<Option<_>>()?, keys: b[end + 2..].to_vec() })
    }
    /// What the last compilation was made from, one thing on each line; and for each crate the number of the items it read
    /// or linked to, and their keys and hashes. An item that was not there has no hash, but looking for it counts.
    fn record(&self) -> Option<(Vec<String>, Vec<u8>)> {
        // With other files than object code there are no symbols, and then it could have used any.
        let links = self.args.iter().any(|a| a.starts_with("--emit=") && a.contains("link"));
        let (used, symbols) = (self.used()?, if links { fs::read(self.file("symbols")).ok()? } else { vec![] });
        let (mut lines, mut needs, mut keys) = (vec![format!("call {}", self.call()?)], vec![], numbers(&used.keys));
        lines.extend(self.sources()?);
        lines.extend(self.scripts()?);
        for (p, n) in &used.crates {
            wait(p, "rmeta");
            let mine = keys.split_off(..*n)?;
            lines.push(format!("crate {} {}", identity(p)?, p.display()));
            // The crate hash alone does not say what is in the crate.
            if p.with_extension("items").exists() {
                let items = Items::read(p)?;
                lines.push(format!("items {} {}", Items::hash(p)?, p.display()));
                let keys = mine.iter().copied().collect();
                let mut pairs: Vec<Pair> = mine.iter().map(|&k| [k, items.value(k, &keys)]).collect();
                pairs.extend(numbers(&symbols).iter().filter_map(|&k| Some([k, items.get(k)?])));
                needs.extend((pairs.len() as u64).to_le_bytes());
                needs.extend(pairs.as_flattened().as_flattened());
            }
        }
        Some((lines, needs))
    }
    /// Whether the last result still holds. Then it is put in place again, and its messages are repeated.
    fn answer(&self) -> Result<(), String> {
        let old = fs::read_to_string(self.file("cutoff")).map_err(|_| "new")?;
        let (made_from, messages) = old.split_once("\n\n").ok_or("damaged")?;
        let needs = fs::read(self.file("needs")).map_err(|_| "no list of used items")?;
        let mut needs = numbers(&needs);
        let (mut now, mut link) = (String::new(), None);
        for l in made_from.lines() {
            let (kind, rest) = l.split_once(' ').ok_or("damaged")?;
            let (was, p) = rest.split_once(' ').unwrap_or((rest, ""));
            let path = Path::new(p);
            let same = match kind {
                "call" => self.call().as_deref() == Some(was),
                "crate" => {
                    wait(path, "rmeta");
                    identity(path).as_deref() == Some(was)
                }
                "link" => {
                    link = fs::read(self.file("link").join(p).join("command")).ok();
                    link.as_ref().is_some_and(|l| hash(l) == was)
                }
                "source" => stamp(path).as_deref() == Some(was),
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
        if self.program {
            Self::link(&link.ok_or("no linker command")?)?;
        }
        let time = SystemTime::now();
        for kind in self.outputs() {
            let (keep, p) = (self.file(&format!("{kind}-kept")), self.file(kind));
            if !p.exists() {
                fs::hard_link(&keep, &p).map_err(|_| "no kept output")?; // Cargo removes the library before it calls rustc
            }
            let node = |p: &Path| fs::metadata(p).map(|m| m.ino()).ok();
            if node(&keep).is_none() || node(&keep) != node(&p) {
                return Err("another output".into());
            }
            fs::File::open(&p).and_then(|f| f.set_modified(time)).map_err(|e| e.to_string())?;
        }
        fs::File::open(self.file("d")).and_then(|f| f.set_modified(time)).map_err(|e| e.to_string())?;
        if now.trim_end() != made_from {
            put(&self.file("cutoff"), format!("{now}\n{messages}").as_bytes()).map_err(|e| e.to_string())?;
        }
        std::io::stderr().write_all(messages.as_bytes()).map_err(|e| e.to_string())
    }
    /// Links a program again: its object files are those of the last compilation, the libraries can be new. If anything is unusual,
    /// rustc compiles it, and explains what is wrong.
    fn link(command: &[u8]) -> Result<(), String> {
        let mut words = command.strip_suffix(b"\0").ok_or("damaged")?.split(|b| *b == 0).map(OsStr::from_bytes);
        let mut linker = Command::new(words.next().ok_or("damaged")?);
        for a in words {
            if a.as_bytes().ends_with(b".rlib") {
                // rustc holds this lock until the library is written.
                wait(Path::new(a), "rlib");
                fs::metadata(a).map_err(|_| "a missing library")?;
            }
            linker.arg(a);
        }
        let done = linker.env("LC_ALL", "C").stdin(Stdio::null()).output().map_err(|e| e.to_string())?;
        if done.status.success() && done.stdout.is_empty() && done.stderr.is_empty() { Ok(()) } else { Err("the linker".into()) }
    }
    fn compile(&self, cargo: u32) -> i32 {
        // Whether dependents of a library that was compiled before have to be compiled is only known when all of it is.
        // They wait for that, so early metadata would be of no use.
        let early = self.args.iter().any(|a| a == "-Zearly-metadata") && self.file("cutoff").exists();
        for kind in ["cutoff", "needs", "used", "symbols", "items"] {
            let _ = fs::remove_file(self.file(kind));
        }
        let began = SystemTime::now();
        // Each compilation of a program has its own folder for the link. If Cargo was killed, an older rustc may still be writing one.
        let link = self.program.then(|| format!("{}", began.duration_since(SystemTime::UNIX_EPOCH).map_or(0, |t| t.as_nanos())));
        let _ = fs::remove_dir_all(self.file("link"));
        let keep_link = link.as_ref().map(|l| format!("-Zkeep-link={}", self.file("link").join(l).display()));
        let mut rustc = Command::new(&self.args[0]);
        again(&mut rustc, &self.args);
        let mut child = rustc.args(&self.args[1..]).args(early.then_some("-Zearly-metadata-skip")).args(keep_link).stderr(Stdio::piped()).spawn().unwrap();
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
        if status.success() {
            self.keep(began, &messages, link, cargo);
        }
        if let Some(n) = status.signal() {
            eprintln!("wrapper: rustc was ended by signal {n} in {}", self.name);
        }
        status.code().unwrap_or(1)
    }
    fn keep(&self, began: SystemTime, messages: &[u8], link: Option<String>, cargo: u32) -> Option<()> {
        let (mut record, needs) = self.record()?;
        record.extend(Self::quoted(messages)?);
        // A source that was saved while rustc ran may not be what it read.
        let files = record.iter().filter_map(|l| l.strip_prefix("source ")?.split_once(' ')).map(|s| s.1);
        files.map(|p| (fs::metadata(p).ok()?.modified().ok()? < began).then_some(())).collect::<Option<()>>()?;
        for kind in self.outputs() {
            let keep = self.file(&format!("{kind}-kept"));
            let _ = fs::remove_file(&keep);
            fs::hard_link(self.file(kind), keep).ok()?;
        }
        if let Some(l) = link {
            record.push(format!("link {} {l}", hash(&fs::read(self.file("link").join(&l).join("command")).ok()?)));
        }
        // The hashes in the record have to be of what rustc read. While Cargo lives, its lock keeps others from compiling a crate
        // below this one again. If it was killed, another Cargo may have done that before the hashes were read.
        if parent_id() != cargo {
            return None;
        }
        put(&self.file("needs"), &needs).ok()?;
        put(&self.file("cutoff"), &[record.join("\n").as_bytes(), b"\n\n", messages].concat()).ok()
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
        again(&mut rustc, args);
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
