//! What the client and the compiler side must agree on: which command this is, where its kept build lives, and whether
//! that build still counts.
use std::{fs, io, os::unix::fs::MetadataExt, path::{Path, PathBuf}, time::{SystemTime, UNIX_EPOCH}};

pub fn put(p: PathBuf, items: &[String]) -> io::Result<()> { fs::write(p, items.iter().map(|x| format!("{x}\0")).collect::<String>()) }
pub fn get(p: PathBuf) -> Option<Vec<String>> { Some(fs::read_to_string(p).ok()?.split_terminator('\0').map(String::from).collect()) }
pub fn find(tool: &str) -> Option<PathBuf> { if tool.contains('/') { return Some(tool.into()); } std::env::split_paths(&std::env::var_os("PATH")?).map(|d| d.join(tool)).find(|p| p.is_file()) }
/// The compiler side sits next to the client.
pub fn compiler() -> Option<PathBuf> { Some(std::env::current_exe().ok()?.with_file_name("edit-only-rustc")) }
pub fn stamp(p: &Path) -> Option<String> { fs::metadata(p).ok().and_then(|m| Some(format!("{} {} {}", p.display(), m.len(), m.modified().ok()?.duration_since(UNIX_EPOCH).ok()?.as_nanos()))) }

#[derive(Clone)]
pub struct Plan {
    /// Everything about this crate, and the directory of one build of it.
    pub home: PathBuf, pub state: PathBuf,
    /// What has to be the same for a kept build to count.
    pub key: Vec<String>,
    pub rustc: String, pub args: Vec<String>, pub lib: bool, pub out: PathBuf, pub dep: PathBuf,
    /// Objects with edited functions of libraries, direct or not.
    pub edits: Vec<String>,
}
/// Both `-C name=value` and `-Cname=value`, and the same for -L and -l.
fn options(args: &[String], k: &str) -> Vec<String> { args.iter().enumerate().filter_map(|(i, x)| if x == k { args.get(i + 1).cloned() } else { x.strip_prefix(k).filter(|_| !x.starts_with("--")).map(String::from) }).collect() }
fn value(codegen: &[String], k: &str) -> Option<String> { codegen.iter().rev().find_map(|x| x.strip_prefix(k)?.strip_prefix('=')).map(String::from) }
fn after(args: &[String], k: &str) -> Option<String> { args.iter().position(|x| x == k).and_then(|i| args.get(i + 1)).cloned() }
/// Where a command writes, the name it writes, and the directory for its kept build.
fn place(args: &[String]) -> Option<(PathBuf, String, PathBuf)> {
    let dir = PathBuf::from(after(args, "--out-dir")?); let name = format!("{}{}", after(args, "--crate-name")?.replace('-', "_"), value(&options(args, "-C"), "extra-filename").unwrap_or_default());
    let home = dir.parent()?.join("edit-only").join(&name); Some((dir, name, home))
}
/// Plain rustc is about to run this command, and what is known about a library it wrote earlier will no longer hold.
pub fn forget(args: &[String]) { if let Some((_, _, home)) = place(args) { let _ = fs::remove_file(home.join("outputs")); } }
/// None for commands this tool leaves alone.
pub fn plan(a: &[String]) -> Option<Plan> {
    let (rustc, args) = (a[0].clone(), a[1..].to_vec());
    let after = |k: &str| after(&args, k); let options = |k: &str| options(&args, k); let codegen = options("-C"); let value = |k: &str| value(&codegen, k);
    let kind = after("--crate-type")?; let lib = kind == "lib";
    if !lib && kind != "bin" || args.iter().filter(|x| x.starts_with("--crate-type")).count() != 1 || !args.iter().any(|x| *x == if lib { "--emit=dep-info,metadata,link" } else { "--emit=dep-info,link" }) || after("--crate-name")?.starts_with("build_script_")
        || !args.iter().any(|x| x == "--error-format=json") || args.iter().any(|x| x == "--test" || x.starts_with("--target") || x.contains("linker=") || x.contains("fuse-ld") && !x.contains("fuse-ld=mold")) { return None; }
    // Optimized builds are left alone. The full build looks again, at what rustc made of the options.
    if args.iter().any(|x| x == "-O") || value("opt-level").is_some_and(|x| x != "0") || codegen.iter().any(|x| x == "lto") || value("lto").is_some_and(|x| !matches!(&*x, "off" | "no" | "n" | "false")) { return None; }
    value("incremental")?; find("mold")?; let (dir, name, home) = place(&args)?;
    let mut key = vec![std::env::current_dir().ok()?.to_str()?.to_string(), stamp(&compiler()?)?, stamp(&fs::canonicalize(find(&rustc)?).ok()?)?]; key.extend(args.iter().cloned());
    let mut edits: Vec<String> = vec![];
    for x in args.iter().filter_map(|x| x.split_once('=')).filter(|(_, p)| p.ends_with(".rlib") || p.ends_with(".so") || p.ends_with(".rmeta")) {
        match built(Path::new(x.1)) { Some((state, more)) => { key.push(state.to_str()?.into()); for e in more { if !edits.contains(&e) { edits.push(e); } } } None => key.push(stamp(Path::new(x.1))?) }
    }
    // Native libraries, and files that linker arguments name.
    for l in options("-L").iter().filter(|l| !l.starts_with("dependency=") && !l.starts_with("crate=")) {
        let mut found: Vec<String> = fs::read_dir(l.split_once('=').map_or(&l[..], |x| x.1)).into_iter().flatten().flatten().map(|f| f.path()).filter(|p| p.extension().is_some_and(|e| e == "a" || e == "so" || e == "o")).filter_map(|p| stamp(&p)).collect(); found.sort(); key.extend(found);
    }
    for l in codegen.iter().filter_map(|x| x.strip_prefix("link-arg")) { key.extend(l.split([' ', ',', '=']).map(|w| w.strip_prefix("-T").unwrap_or(w)).filter(|w| !w.is_empty() && Path::new(w).is_file()).filter_map(|w| stamp(Path::new(w)))); }
    // rustc records variables read by env!, but procedural macros can read any of these unrecorded.
    let mut vars: Vec<String> = std::env::vars().filter(|(k, _)| (k.starts_with("CARGO_") || k == "OUT_DIR" || k == "RUSTC_BOOTSTRAP") && !matches!(&**k, "CARGO_MAKEFLAGS" | "CARGO_PRIMARY_PACKAGE")).map(|(k, v)| format!("{k}={v}")).collect(); vars.sort(); key.extend(vars);
    Some(Plan { state: home.clone(), home, out: if lib { dir.join(format!("lib{name}.rlib")) } else { dir.join(&name) }, dep: dir.join(format!("{name}.d")), lib, key, rustc, args, edits })
}

/// A file that the full build read. If it is exact, no change to it can be handled.
pub struct Input { pub path: PathBuf, pub exact: bool, pub copy: PathBuf }
pub fn inputs(state: &Path) -> Option<Vec<Input>> {
    Some(get(state.join("sources"))?.iter().enumerate().map(|(i, s)| { let (exact, p) = s.strip_prefix('=').map_or((false, &s[..]), |p| (true, p)); Input { path: p.into(), exact, copy: state.join(format!("source-{i}")) } }).collect())
}
/// Do the variables that the crate reads have the values they had for the full build?
pub fn same_environment(state: &Path) -> bool {
    get(state.join("env")).is_some_and(|e| e.iter().all(|e| match e.split_once('=') { Some((k, v)) => std::env::var(k).is_ok_and(|x| x == v), None => std::env::var_os(e).is_none() }))
}
impl Plan {
    /// Builds that overlap, for example after an interrupted one, take turns.
    pub fn lock(&self) -> Option<fs::File> { fs::create_dir_all(&self.home).ok()?; let f = fs::File::create(self.home.join("lock")).ok()?; f.lock().ok()?; Some(f) }
    /// This command with the state of its kept build, if there is one that still counts.
    pub fn kept(&self) -> Option<Plan> {
        let p = Plan { state: self.home.join(fs::read_to_string(self.home.join("current")).ok()?), ..self.clone() }; (get(p.state.join("key"))? == p.key && p.intact() && same_environment(&p.state)).then_some(p)
    }
}

// ---- Libraries
//
// A library is known to its users by the build it comes from, because edits to plain bodies change nothing for them. The
// file `outputs` holds that, the stamps of the files this tool wrote last, and the objects with edited functions.
//
// Both files must match. rustc puts the same .rmeta back, with its old time, when a change does not affect it, so that file
// alone does not tell who wrote the library. Users start before the .rlib is there: until then its stamp is empty, and the
// record counts for as long as its writer holds the lock.

/// Build and edits of a library, if this tool wrote the file last.
pub fn built(file: &Path) -> Option<(PathBuf, Vec<String>)> {
    let unit = file.file_stem()?.to_str()?.strip_prefix("lib")?; let home = file.parent()?.parent()?.join("edit-only").join(unit);
    // The writer may finish between the look at the record and the look at the lock, so look twice.
    for _ in 0..2 {
        let o = get(home.join("outputs"))?; let [id, a, b, edits @ ..] = &o[..] else { return None }; if *a != stamp(&file.with_extension("rmeta"))? { return None; }
        if if b.is_empty() { busy(&home) } else { *b == stamp(&file.with_extension("rlib"))? } { return Some((home.join(id), edits.to_vec())); } if !b.is_empty() { return None; }
    } None
}
/// Is a build of this crate running? Shared, so that two that ask at the same time do not see each other.
fn busy(home: &Path) -> bool { fs::File::open(home.join("lock")).is_ok_and(|f| matches!(f.try_lock_shared(), Err(fs::TryLockError::WouldBlock))) }
impl Plan {
    pub fn meta(&self) -> PathBuf { self.out.with_extension("rmeta") }
    /// Are the files next to a library still those of the kept build? Another full build replaces them, and users of the
    /// library must never see parts of two builds.
    fn intact(&self) -> bool { let file = |p: PathBuf| fs::metadata(p).map(|m| (m.dev(), m.ino())).ok(); !self.lib || file(self.meta()).is_some_and(|f| Some(f) == file(self.state.join("rmeta"))) }
    /// Tells users of this library which build it is. `done`: the .rlib is written too.
    pub fn record(&self, own: bool, done: bool) -> Option<()> {
        let mut o = vec![self.state.file_name()?.to_str()?.to_string(), stamp(&self.meta())?, if done { stamp(&self.out)? } else { String::new() }]; if own { o.push(self.state.join("done.o").to_str()?.into()); } o.extend(self.edits.iter().cloned());
        let part = self.home.join("outputs-part"); put(part.clone(), &o).ok()?; fs::rename(part, self.home.join("outputs")).ok()
    }
    /// The library is up to date without a full build. Cargo compares the times of files.
    pub fn publish(&self, own: bool) -> Option<()> {
        fs::File::options().write(true).open(self.meta()).ok()?.set_modified(SystemTime::now()).ok()?; fs::copy(self.state.join("dep-info"), &self.dep).ok()?; self.record(own, true)
    }
    pub fn announce(&self) { if self.lib { for (p, kind) in [(self.meta(), "metadata"), (self.out.clone(), "link")] { eprintln!(r#"{{"$message_type":"artifact","artifact":{:?},"emit":"{kind}"}}"#, p.display().to_string()); } } }
}
