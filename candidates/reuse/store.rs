//! A `RUSTC_WRAPPER` that answers rustc calls from a store of earlier results. A result counts if everything it was made
//! from is the same: compiler, options, sources, variables, and the crates it uses. Directories of builds do not matter
//! unless a result depends on one.
mod files;
mod hash;
mod options;
mod places;
use files::{changed, compiler, compressed, file_clock, get, inside, link_all, name, open_files, put, stamp, used};
use hash::hash;
use options::{Outside, codegen};
use places::{LONG, Place, Places, contains};
use std::collections::HashMap;
use std::ffi::{OsStr, OsString};
use std::io::{self, BufRead, Read, Write};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio, exit};
use std::time::{Instant, UNIX_EPOCH};
use std::{env, fs};

/// Stands for the hash of a file that must not exist.
const ABSENT: &str = "absent";
/// How many earlier states of a crate to keep for `seed`.
const CACHES: usize = 6;
/// How many results with the same key to look at. They differ in the contents of their sources.
const ENTRIES: usize = 100;

fn log(t: &str) {
    if let Some(l) = env::var_os("REUSE_LOG")
        && let Ok(mut f) = fs::File::options().append(true).create(true).open(l)
    {
        let _ = f.write_all(format!("{t}\n").as_bytes());
    }
}
fn fail(what: &str) -> ! {
    eprintln!("reuse: {what}");
    exit(1)
}

/// One compilation that Cargo asks for.
struct Call {
    rustc: String,
    args: Vec<String>,
    /// The name of the crate with Cargo's hash, as in its files.
    name: String,
    /// Where the outputs go.
    dir: PathBuf,
    /// The build directory, such as `target/debug`.
    top: String,
    /// Whether the outputs contain code of other crates.
    link: bool,
    store: PathBuf,
    places: Places,
    /// The compiler that does not write its directory, and rustc's own directory for it.
    driver: Option<(PathBuf, String)>,
}
/// Everything that is known before rustc runs.
struct Key {
    hash: String,
    /// The libraries that this crate names, without directories.
    uses: Vec<String>,
    /// Files outside of the crate that the hash is about.
    files: Vec<PathBuf>,
}
/// Lies next to a target directory and says what a library in it is.
struct Note {
    /// The stamps of all files of the library. The note is about these files and no others.
    stamps: String,
    /// The directories that it was made in. The files may contain them.
    top: String,
    cwd: String,
    /// Names what the library was made from.
    id: String,
    metadata_stamp: String,
    metadata_hash: String,
    uses: Vec<String>,
}
/// Lies in the store under a key, and says when a result counts.
struct Entry {
    result: String,
    id: String,
    metadata_hash: String,
    /// What has to be the same about the directories, see `Call::conditions`.
    bound: Vec<String>,
    /// The width of the messages, if there are any.
    width: String,
    /// Names without directories, with the hash of the contents or `ABSENT`.
    files: Vec<(String, String)>,
    /// `NAME=value`, or `NAME` for a variable that was not set.
    vars: Vec<String>,
}
/// What is being put together for the store. It goes away if that fails.
struct Part(PathBuf);
impl Drop for Part {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
impl std::ops::Deref for Part {
    type Target = Path;
    fn deref(&self) -> &Path {
        &self.0
    }
}
/// Lies in the store with the files of a result, which have numbers there.
struct Contents {
    messages: String,
    files: Vec<Stored>,
}
struct Stored {
    name: String,
    len: u64,
    marks: Vec<(usize, usize)>,
}

impl Note {
    fn read(p: &Path) -> Option<Note> {
        let mut i = get(p)?.into_iter();
        Some(Note { stamps: i.next()?, top: i.next()?, cwd: i.next()?, id: i.next()?, metadata_stamp: i.next()?, metadata_hash: i.next()?, uses: i.collect() })
    }
    fn write(self, p: &Path) -> io::Result<()> {
        let mut i = vec![self.stamps, self.top, self.cwd, self.id, self.metadata_stamp, self.metadata_hash];
        i.extend(self.uses);
        put(p, &i)
    }
}
impl Entry {
    fn read(p: &Path) -> Option<Entry> {
        let mut i = get(p)?.into_iter();
        let mut next = || i.next();
        let (result, id, metadata_hash, bound, width) = (next()?, next()?, next()?, next()?, next()?);
        let n: usize = next()?.parse().ok()?;
        let files = (0..n).map(|_| Some((next()?, next()?))).collect::<Option<_>>()?;
        let bound = bound.lines().map(String::from).collect();
        Some(Entry { result, id, metadata_hash, bound, width, files, vars: i.collect() })
    }
    fn write(self, p: &Path) -> io::Result<()> {
        let mut i = vec![self.result, self.id, self.metadata_hash, self.bound.join("\n"), self.width, self.files.len().to_string()];
        i.extend(self.files.into_iter().flat_map(|(f, h)| [f, h]));
        i.extend(self.vars);
        put(p, &i)
    }
}
impl Contents {
    /// Whether a result has all its files. The machine may have stopped while they were written.
    fn whole(d: &Path) -> bool {
        let right = |(i, f): (usize, &Stored)| fs::metadata(d.join(i.to_string())).is_ok_and(|m| m.len() == f.len);
        Contents::read(&d.join("contents")).is_some_and(|c| c.files.iter().enumerate().all(right))
    }
    fn read(p: &Path) -> Option<Contents> {
        let mut i = get(p)?.into_iter();
        let messages = i.next()?;
        let mut files = vec![];
        while let Some(name) = i.next() {
            let len = i.next()?.parse().ok()?;
            let marks = marks_from(&i.next()?)?;
            files.push(Stored { name, len, marks });
        }
        Some(Contents { messages, files })
    }
    fn write(self, p: &Path) -> io::Result<()> {
        let mut i = vec![self.messages];
        for f in self.files {
            i.extend([f.name, f.len.to_string(), marks_text(&f.marks)]);
        }
        put(p, &i)
    }
}

impl Call {
    /// Nothing if this is not a call that the store can answer. Then rustc runs as if there was no wrapper.
    fn new(rustc: String, args: Vec<String>) -> Option<Call> {
        if options::unknown(&args) {
            return None;
        }
        let after = |k: &str| args.iter().position(|x| x == k).and_then(|i| args.get(i + 1));
        let emit = args.iter().find_map(|x| x.strip_prefix("--emit="))?;
        let types: Vec<&str> = options::values(&args, "--crate-type", "--crate-type").into_iter().flat_map(|t| t.split(',')).collect();
        let options = codegen(&args);
        let extra = options.iter().rfind(|(n, _)| n == "extra-filename").map_or("", |(_, v)| v);
        let name = format!("{}{extra}", after("--crate-name")?.replace('-', "_"));
        let dir = PathBuf::from(after("--out-dir")?);
        let up = dir.parent()?;
        let top = if dir.ends_with("deps") || dir.ends_with("examples") {
            up
        } else if up.ends_with("build") {
            up.parent()?
        } else {
            return None;
        };
        let top = top.to_str()?.to_string();
        // Cargo names the sources of a workspace from its root, and those of other crates in full.
        let mut places = vec![Place::new(&top, "TOP")];
        if args.iter().any(|x| x.ends_with(".rs") && !x.starts_with('/')) {
            places.push(Place::new(env::current_dir().ok()?.to_str()?, "CWD"));
        }
        if places.iter().any(|p| p.raw.contains(['"', '\\']) || p.raw.contains(char::is_control)) {
            return None; // looks different in messages
        }
        let link = emit.split(',').any(|e| e == "link") && (types.is_empty() || args.iter().any(|x| x == "--test") || types.iter().any(|t| !matches!(*t, "lib" | "rlib")));
        let store = PathBuf::from(env::var_os("REUSE_STORE")?);
        let mut c = Call { rustc, name, dir, top, link, store, places: Places(places), driver: None, args };
        c.driver = c.find_driver();
        Some(c)
    }
    /// The driver, for crates that rustc keeps a cache for. It has to be the same rustc, started in the same way.
    fn find_driver(&self) -> Option<(PathBuf, String)> {
        self.incremental()?;
        if !self.places.0.get(1)?.fits() || env::var_os("NIX_RUSTFLAGS").is_some_and(|f| !f.is_empty()) {
            return None;
        }
        if open_files().is_some_and(|n| n <= 200) {
            return None; // it needs file 200
        }
        // Another linker could be a script that closes the file that the driver leaves open for it.
        let usual = |v: &str| matches!(name(Path::new(v)), "cc" | "gcc" | "clang" | "ld" | "ld.lld" | "mold" | "lld" | "wild");
        if self.link && codegen(&self.args).iter().any(|(n, v)| n == "linker" && !usual(v)) {
            return None;
        }
        let me = env::current_exe().ok()?;
        let known = get(&me.with_file_name("compiler"))?;
        let [known, root] = &known[..] else { return None };
        (*known == compiler(&self.rustc)?).then(|| (me.with_file_name("reuse-rustc"), root.clone()))
    }
    /// Where rustc's cache for this crate goes, if Cargo wants one. Cached code from libraries has directories in it, and
    /// rustc does not know that it depends on them. So each crate has a cache for each set of directories, instead of the
    /// one that Cargo names.
    fn incremental(&self) -> Option<PathBuf> {
        codegen(&self.args).iter().find(|(n, _)| n == "incremental")?;
        let here = self.places.0.iter().map(|p| &p.raw[..]).collect::<Vec<_>>().join("\0");
        Some(Path::new(&self.top).join("reuse/caches").join(&self.name).join(&hash(here.as_bytes())[..16]))
    }
    fn width(&self) -> String {
        self.args.iter().find(|x| x.starts_with("--diagnostic-width")).cloned().unwrap_or_default()
    }

    /// The note about a library, if its files are still those that the note is about.
    fn known(&self, lib: &Path) -> Option<Note> {
        Note::read(&note_path(lib)?).filter(|n| Some(&n.stamps) == stamps(lib).as_ref() && self.made_here(n))
    }
    /// Somebody may have moved the directories since then. The library still has the old names in it.
    fn made_here(&self, n: &Note) -> bool {
        n.top == self.top && (n.cwd.is_empty() || Some(&n.cwd) == self.places.0.get(1).map(|p| &p.raw))
    }
    /// What must be the same, except the contents of sources and the variables that the crate reads. rustc only tells these
    /// two afterwards.
    fn key(&self) -> Option<Key> {
        let cwd = env::current_dir().ok()?;
        let mut k = vec![stamp(&env::current_exe().ok()?)?, compiler(&self.rustc)?, self.places.free(cwd.to_str()?)];
        let mut out = Outside { text: vec![], files: vec![], places: self.places.0.iter().map(|p| &p.raw[..]).collect() };
        let (mut uses, mut others, mut macros) = (vec![], vec![], false);
        let mut a = self.args.iter();
        while let Some(x) = a.next() {
            if x.starts_with("--diagnostic-width") {
                continue;
            }
            k.push(self.places.free(x));
            if x != "--extern" {
                others.push(x.clone());
                continue;
            }
            let x = a.next()?;
            let Some((name, lib)) = x.split_once('=') else {
                k.push(x.clone()); // a crate of rustc itself
                continue;
            };
            let lib = Path::new(lib);
            let is_macro = lib.extension() == Some(OsStr::new("so"));
            macros |= is_macro;
            // Only the wrapper knows what is in the program of a macro. Anybody else's is known by its contents.
            // A library is compiled against the metadata of others. Whoever wrote that file, its stamp tells what is in it.
            // Its note may be incomplete here, because Cargo goes on as soon as the metadata exists.
            let contents = |p: &Path| {
                let mut b = fs::read(p).ok()?;
                self.places.mark(&mut b);
                Some(hash(&b))
            };
            let what = if is_macro {
                self.known(lib).map(|n| n.id).or_else(|| contents(lib))?
            } else {
                let m = lib.with_extension("rmeta");
                let now = stamp(&m)?;
                let note = note_path(lib).and_then(|p| Note::read(&p)).filter(|n| n.metadata_stamp == now);
                if note.as_ref().is_some_and(|n| !self.made_here(n)) {
                    return None;
                }
                uses.push(self.places.free(lib.with_extension("").to_str()?));
                note.map(|n| n.metadata_hash).or_else(|| contents(&m))?
            };
            k.push(format!("{name} {what}"));
        }
        out.options(&others)?;
        if codegen(&self.args).iter().any(|(n, _)| n == "rpath") {
            k.push(self.top.clone()); // the way from here to rustc's libraries
        }
        if macros {
            // Macros are known to read these two, to find out how a crate is called here.
            for d in [env::var_os("CARGO_MANIFEST_DIR").map(PathBuf::from), Some(cwd)].into_iter().flatten() {
                let p = d.join("Cargo.toml");
                if let Ok(b) = fs::read(&p) {
                    k.push(hash(&b));
                    out.files.push(p);
                }
            }
        }
        if self.link {
            out.linker(&others)?;
            // A program contains the code of all libraries, and of those that they use. Cargo has finished these by now. It
            // starts a library earlier, so only here can the whole graph be known.
            let mut all = uses.clone();
            let mut i = 0;
            while i < all.len() {
                let note = self.known(Path::new(&self.places.here(&all[i])))?;
                k.push(format!("{} {}", all[i], note.id));
                let more: Vec<String> = note.uses.into_iter().filter(|u| !all.contains(u)).collect();
                all.extend(more);
                i += 1;
            }
        }
        let mut vars = vec![];
        for (name, value) in env::vars_os() {
            let Some(name) = name.to_str() else { continue };
            let about_cargo = matches!(name, "CARGO_MAKEFLAGS" | "CARGO_PRIMARY_PACKAGE" | "CARGO_TARGET_DIR" | "CARGO_BUILD_JOBS" | "CARGO_INCREMENTAL")
                || ["CARGO_TERM_", "CARGO_NET_", "CARGO_HTTP_"].iter().any(|p| name.starts_with(p));
            if name.starts_with("CARGO_") && !about_cargo || matches!(name, "OUT_DIR" | "RUSTC_BOOTSTRAP" | "NIX_RUSTFLAGS" | "LD_LIBRARY_PATH") {
                vars.push(format!("{name}={}", self.places.free(value.to_str()?)));
            }
        }
        vars.sort();
        k.extend(vars);
        k.extend(out.text.iter().map(|t| self.places.free(t)));
        Some(Key { hash: hash(k.join("\0").as_bytes()), uses, files: out.files })
    }
    /// Records which result the files of a library are, for the crates that use it.
    fn settle(&self, id: &str, metadata_hash: &str, uses: &[String]) -> Option<()> {
        let lib = self.dir.join(format!("lib{}", self.name));
        let (Some(stamps), Some(to)) = (stamps(&lib), note_path(&lib)) else { return Some(()) }; // nobody uses it
        let metadata_stamp = stamp(&lib.with_extension("rmeta")).unwrap_or_default();
        fs::create_dir_all(to.parent()?).ok()?;
        let (top, cwd) = (self.top.clone(), self.places.0.get(1).map_or(String::new(), |p| p.raw.clone()));
        Note { stamps, top, cwd, id: id.into(), metadata_stamp, metadata_hash: metadata_hash.into(), uses: uses.into() }.write(&to).ok()
    }

    /// Puts a stored result in place, if there is one that counts.
    fn answer(&self, key: &Key) -> Option<()> {
        let mut entries = inside(&self.store.join("keys").join(&key.hash));
        entries.sort();
        let mut seen = HashMap::new();
        entries.iter().rev().take(ENTRIES).find_map(|p| {
            let e = Entry::read(p)?;
            self.counts(&e, &mut seen).then_some(())?;
            self.place(&e, key)?;
            used(p);
            Some(())
        })
    }
    /// `seen` has the hashes of files that were read already, or nothing for a file that does not exist.
    fn counts(&self, e: &Entry, seen: &mut HashMap<String, Option<String>>) -> bool {
        // A name without a value was not set.
        let var = |v: &String| {
            let name = v.split_once('=').map_or(&v[..], |(name, _)| name);
            match env::var_os(name) {
                Some(now) => now.to_str().is_some_and(|now| format!("{name}={}", self.places.free(now)) == *v),
                None => name == v,
            }
        };
        let mut file = |(f, h): &(String, String)| {
            let p = self.places.here(f);
            let now = seen.entry(p.clone()).or_insert_with(|| fs::read(p).ok().map(|b| hash(&b)));
            if h == ABSENT { now.is_none() } else { now.as_ref() == Some(h) }
        };
        let here = self.conditions();
        e.bound.iter().all(|b| here.contains(b)) && (e.width == "-" || e.width == self.width()) && e.vars.iter().all(var) && e.files.iter().all(&mut file)
    }
    fn place(&self, e: &Entry, key: &Key) -> Option<()> {
        let from = self.store.join("results").join(&e.result);
        let c = Contents::read(&from.join("contents"))?;
        for (i, f) in c.files.iter().enumerate() {
            let (from, to) = (from.join(i.to_string()), self.dir.join(&f.name));
            let _ = fs::remove_file(&to); // it may have a second name
            if f.marks.is_empty() && !f.name.ends_with(".d") {
                (fs::copy(from, &to).ok()? == f.len).then_some(())?;
                continue;
            }
            let mut b = fs::read(&from).ok().filter(|b| b.len() as u64 == f.len)?;
            if f.name.ends_with(".d") {
                b = self.places.here(std::str::from_utf8(&b).ok()?).into_bytes();
            }
            self.places.fill(&mut b, &f.marks)?;
            fs::write(&to, b).ok()?;
            fs::set_permissions(&to, fs::metadata(&from).ok()?.permissions()).ok()?;
        }
        self.settle(&e.id, &e.metadata_hash, &key.uses)?;
        used(&from);
        let _ = io::stderr().write_all(self.places.here(&c.messages).as_bytes());
        Some(())
    }
    /// What a result can depend on about directories: the name of each one, and where the build directory is in the
    /// workspace. There is a condition for each place, and then the last one.
    fn conditions(&self) -> Vec<String> {
        let mut c: Vec<String> = self.places.0.iter().enumerate().map(|(i, p)| format!("{i} is {}", p.raw)).collect();
        c.push(format!("0 in 1 is {}", self.top_in_workspace().unwrap_or_default()));
        c
    }
    fn top_in_workspace(&self) -> Option<&str> {
        self.top.strip_prefix(&self.places.0.get(1)?.raw).filter(|t| t.starts_with('/'))
    }

    /// Puts marks into a file for the store. Also gives the conditions for its use, as positions in `conditions`. Nothing
    /// if there is a directory of somebody else in it, however it got there.
    fn scan(&self, b: &mut [u8]) -> Option<(Vec<(usize, usize)>, Vec<usize>)> {
        let found = self.places.mark(b);
        if places::has_tail(b) {
            return None;
        }
        let mut bound: Vec<usize> = (0..found.raw.len()).filter(|i| found.raw[*i]).collect();
        // The driver only knows the workspace, and code from a build script can be in there.
        let in_top = |(at, i): &(usize, usize)| *i == 1 && self.top_in_workspace().is_some_and(|t| b[at + LONG..].starts_with(t.as_bytes()));
        if found.new.iter().chain(&found.old).any(in_top) {
            bound.push(self.places.0.len());
        }
        Some((found.new, bound))
    }

    /// Names this crate with these options, whatever its sources and the crates it uses.
    fn line(&self) -> String {
        let mut k = vec![compiler(&self.rustc).unwrap_or_default(), env::var("NIX_RUSTFLAGS").unwrap_or_default()];
        if self.driver.is_none() {
            k.extend(self.places.0.iter().map(|p| p.raw.clone())); // the cache is only good there
        }
        k.extend(self.args.iter().filter(|x| !x.starts_with("--diagnostic-width")).map(|x| self.places.free(x)));
        hash(k.join("\0").as_bytes())
    }
    /// Gives rustc the cache of the earlier build that had the most sources in common, unless there is one here already.
    /// rustc decides by itself what in it still holds. It adds files to such a cache and removes them, but changes none.
    fn seed(&self) -> Option<String> {
        let to = self.incremental()?;
        for d in inside(to.parent()?).iter().filter(|d| **d != to) {
            let _ = fs::remove_dir_all(d); // of another worktree, or of this one with its old name
        }
        if !inside(&to).is_empty() {
            return None;
        }
        let mut seen: HashMap<String, String> = HashMap::new();
        let mut same = |f: &[String]| {
            let p = self.places.here(&f[0]);
            f[1] != ABSENT && *seen.entry(p.clone()).or_insert_with(|| fs::read(p).map_or(String::new(), |b| hash(&b))) == f[1]
        };
        let mut all = inside(&self.store.join("caches").join(self.line()));
        all.sort(); // the newest of equally good ones wins
        let here = self.conditions();
        all.retain(|c| get(&c.join("bound")).is_some_and(|b| b.iter().all(|b| here.contains(b))));
        let count = |c: PathBuf| get(&c.join("sources")).map(|f| (f.chunks_exact(2).filter(|f| same(f)).count(), f.len() / 2, c));
        let (n, of, from) = all.into_iter().filter_map(count).max_by_key(|(n, ..)| *n)?;
        used(&from);
        // First next to its place, so that rustc never sees half of one.
        let parts = Path::new(&self.top).join("reuse");
        files::tidy(&parts);
        let part = parts.join(format!("part-{}", std::process::id()));
        let _ = fs::remove_dir_all(&part); // an old process may have had this number
        let filled = |f: &Path, marks: &str| {
            let mut b = fs::read(from.join("cache").join(f))?;
            self.places.fill(&mut b, &marks_from(marks).unwrap_or_default()).ok_or_else(|| io::Error::other("damaged"))?;
            fs::remove_file(part.join(f))?;
            fs::write(part.join(f), b)
        };
        let placed = link_all(&from.join("cache"), &part).and_then(|()| {
            let marks = get(&from.join("marks")).ok_or_else(|| io::Error::other("damaged"))?;
            marks.chunks_exact(2).try_for_each(|m| filled(Path::new(&m[0]), &m[1]))?;
            fs::create_dir_all(&to)?;
            inside(&part).iter().try_for_each(|c| fs::rename(c, to.join(name(c))))
        });
        let _ = fs::remove_dir_all(part);
        placed.ok().map(|()| format!("{n} of {of} names"))
    }
    fn arguments(&self) -> Vec<String> {
        let mut a = self.args.clone();
        a.extend(self.incremental().map(|d| format!("-Cincremental={}", d.display()))); // the last one counts
        a
    }
    fn compile(&self) -> Command {
        if let Some((driver, root)) = &self.driver {
            let mut c = Command::new(driver);
            c.args(self.arguments()).arg("--sysroot").arg(root);
            c.env("REUSE_CWD", self.places.0[1].mark()).env("REUSE_TOP", &self.top).env("REUSE_OUT", &self.dir);
            return c;
        }
        let mut c = Command::new(&self.rustc);
        c.args(self.arguments());
        c.args(self.places.0.iter().rev().filter(|p| p.fits()).map(|p| format!("--remap-path-prefix={}={}", p.raw, p.long)));
        c
    }
    /// Text from rustc as stock would write it.
    fn plain(&self, t: &str) -> String {
        let t = self.places.plain(t);
        if self.driver.is_some() { t.replace("/proc/self/fd/200", &self.top) } else { t }
    }
    /// Puts directories where the driver wrote marks. The file may be shared with rustc's cache, so it becomes a new one.
    /// The answer is no if there may be marks that nobody can see.
    fn finish(&self, p: &Path) -> io::Result<bool> {
        if self.driver.is_none() {
            return Ok(true);
        }
        let mut b = fs::read(p)?;
        if name(p).ends_with(".d") {
            b = self.plain(std::str::from_utf8(&b).map_err(io::Error::other)?).into_bytes();
        } else {
            if self.link && compressed(&b) {
                return Ok(false);
            }
            let found = self.places.mark(&mut b);
            if found.old.is_empty() {
                return Ok(true);
            }
            let marks = [found.old, found.new].concat();
            self.places.fill(&mut b, &marks).ok_or_else(|| io::Error::other("a mark moved"))?;
        }
        let part = p.with_extension(format!("part{}", std::process::id()));
        fs::write(&part, b)?;
        fs::set_permissions(&part, fs::metadata(p)?.permissions())?;
        fs::rename(part, p)?;
        Ok(true)
    }
    /// Runs rustc and passes its messages on. Returns them with the outputs, or the code of a failure.
    fn run(&self) -> Result<(String, Vec<PathBuf>), i32> {
        let mut p = self.compile().stderr(Stdio::piped()).spawn().unwrap_or_else(|e| fail(&format!("cannot start rustc: {e}")));
        let (mut messages, mut outputs) = (String::new(), vec![]);
        let mut from = io::BufReader::new(p.stderr.take().unwrap());
        let mut line = vec![];
        while from.read_until(b'\n', &mut line).is_ok_and(|n| n > 0) {
            let l = self.plain(&String::from_utf8_lossy(&line));
            if let Some(o) = artifact(&l) {
                // Cargo starts the users of a library on the message about its metadata.
                if name(&o).ends_with(".rmeta")
                    && let Err(e) = self.finish(&o)
                {
                    let _ = p.kill();
                    fail(&format!("cannot write {}: {e}", o.display()));
                }
                outputs.push(o);
            }
            let _ = match std::str::from_utf8(&line) {
                Ok(_) => io::stderr().write_all(l.as_bytes()),
                Err(_) => io::stderr().write_all(&line), // a macro can write anything
            };
            line.clear();
            messages += &l;
        }
        let code = p.wait().ok().and_then(|s| s.code()).unwrap_or(1);
        let mut visible = true;
        for o in outputs.iter().filter(|o| !name(o).ends_with(".rmeta") && o.exists()) {
            visible &= self.finish(o).unwrap_or_else(|e| fail(&format!("cannot write {}: {e}", o.display())));
        }
        if code == 0 && !visible {
            // The linker compresses without being asked to. Then this has to be done without the driver. The messages are
            // the same, and Cargo has them.
            let again = Command::new(&self.rustc).args(&self.args).stderr(Stdio::null()).status();
            return Err(again.ok().and_then(|s| s.code()).unwrap_or(1));
        }
        if code == 0 { Ok((messages, outputs)) } else { Err(code) }
    }

    /// Hands the result to a process of its own that files it, because Cargo waits for this one.
    fn remember(&self, key: &Key, messages: &str, outputs: &[PathBuf], began: (i64, i64)) -> Option<()> {
        // What was saved while rustc ran may be newer than what rustc read.
        if outputs.iter().any(|o| o.parent() != Some(&self.dir)) || key.files.iter().any(|f| changed(f, began)) {
            return None;
        }
        let names: Vec<String> = outputs.iter().map(|o| name(o).to_string()).collect();
        let info = fs::read_to_string(outputs.iter().find(|o| name(o).ends_with(".d"))?).ok()?;
        let line = info.lines().find(|l| l.contains(": "))?.split_once(": ")?.1.replace("\\ ", "\0");
        let (mut files, mut texts) = (vec![], vec![]);
        for f in line.split(' ').filter(|f| !f.is_empty()) {
            let f = f.replace('\0', " ");
            let p = Path::new(&f);
            let text = fs::read(p).ok()?;
            files.push((self.places.free(&f), hash(&text)));
            texts.push(text);
            // A module can be in two places, and rustc refuses to choose.
            let other = if p.ends_with("mod.rs") {
                p.parent()?.with_extension("rs")
            } else if p.extension() == Some(OsStr::new("rs")) {
                p.with_extension("").join("mod.rs")
            } else {
                p.into()
            };
            if changed(p, began) || other.exists() && changed(&other, began) {
                return None;
            }
            if !other.exists() {
                files.push((self.places.free(other.to_str()?), ABSENT.into()));
            }
        }
        let vars: Vec<String> = info.lines().filter_map(|l| l.strip_prefix("# env-dep:")).map(unescape).collect();
        // A result can depend on a directory without containing it, for example on the length of its name.
        let used_in = |p: &Place| {
            let holds = |v: &&String| v.split_once('=').is_some_and(|(_, v)| self.places.free(v) != *v && v.contains(&p.raw));
            // Messages quote the sources, and there this directory has to stay as it is.
            let quoted = messages.contains("\"rendered\"") && texts.iter().any(|t| contains(t, p.raw.as_bytes()));
            quoted || !p.fits() || vars.iter().filter(holds).any(|v| !v.starts_with("OUT_DIR=") || !only_finds_files("OUT_DIR", &texts))
        };
        let bound: Vec<String> = self.places.0.iter().zip(self.conditions()).filter(|(p, _)| used_in(p)).map(|(_, c)| c).collect();
        let vars: Vec<String> = vars.iter().map(|v| self.places.free(v)).collect();
        let text = |f: &[(String, String)]| f.iter().map(|(f, h)| format!("{f}\0{h}\0")).collect::<String>();
        let id = hash([&key.hash, &text(&files), &vars.join("\0"), &bound.join("\0")].map(|x| &x[..]).join("\0\0").as_bytes());
        let mut metadata_hash = String::new();
        if let Some(m) = outputs.iter().find(|o| o.extension() == Some(OsStr::new("rmeta"))) {
            let mut b = fs::read(m).ok()?;
            self.places.mark(&mut b);
            metadata_hash = hash(&b);
        }
        let now = UNIX_EPOCH.elapsed().ok()?.as_nanos();
        let part = self.store.join(format!("part-{now}-{}", std::process::id()));
        fs::create_dir_all(&part).ok()?;
        let part = Part(part);
        for (i, o) in outputs.iter().enumerate() {
            let to = part.join(i.to_string());
            if name(o).ends_with(".d") {
                fs::write(to, self.places.free(&info)).ok()?; // rustc writes into this file the next time
            } else if fs::hard_link(o, &to).is_err() {
                fs::copy(o, &to).ok()?;
            }
        }
        if self.incremental().is_some() {
            put(&part.join("sources"), &files.iter().flat_map(|(f, h)| [f.clone(), h.clone()]).collect::<Vec<_>>()).ok()?;
        }
        let stamped = |(i, n): (usize, String)| Some([n, stamp(&part.join(i.to_string()))?]);
        put(&part.join("outputs"), &names.into_iter().enumerate().map(stamped).collect::<Option<Vec<_>>>()?.concat()).ok()?;
        fs::write(part.join("messages"), self.places.free(messages)).ok()?;
        let width = if messages.contains("\"rendered\"") { self.width() } else { "-".into() };
        self.settle(&id, &metadata_hash, &key.uses)?;
        Entry { result: String::new(), id, metadata_hash, bound, width, files, vars }.write(&part.join("entry")).ok()?;
        let mut c = Command::new(env::current_exe().ok()?);
        c.arg("--file").arg(&*part).args([&key.hash, &format!("{now:0>20}"), &self.rustc]).args(&self.args);
        c.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).process_group(0).spawn().ok()?;
        std::mem::forget(part); // now it belongs to that process
        Some(())
    }
    fn file(&self, part: &Path, key: &str, now: &str) -> Option<()> {
        if part.join("sources").exists() {
            self.file_cache(part, now); // before anything else, because the next build here replaces it
            let _ = fs::remove_dir_all(part.join("whole"));
            let _ = fs::remove_file(part.join("sources"));
        }
        let mut e = Entry::read(&part.join("entry"))?;
        let conditions = self.conditions();
        let mut bind = |i: usize| {
            if !e.bound.contains(&conditions[i]) {
                e.bound.push(conditions[i].clone());
            }
        };
        let mut contents = Contents { messages: fs::read_to_string(part.join("messages")).ok()?, files: vec![] };
        for (i, o) in get(&part.join("outputs"))?.chunks_exact(2).enumerate() {
            let (name, at) = (o[0].clone(), part.join(i.to_string()));
            let mut b = fs::read(&at).ok()?;
            if stamp(&at)? != o[1] {
                return None; // somebody used `strip` on the program, for example
            }
            let mut marks = vec![];
            if !name.ends_with(".d") {
                if self.link && compressed(&b) {
                    return None;
                }
                let (found, bound) = self.scan(&mut b)?;
                marks = found;
                bound.into_iter().for_each(&mut bind);
                // Until here the file was the one in the target directory.
                let mode = fs::metadata(&at).ok()?.permissions();
                fs::remove_file(&at).ok()?;
                fs::write(&at, &b).ok()?;
                fs::set_permissions(&at, mode).ok()?;
            }
            contents.files.push(Stored { name, len: b.len() as u64, marks });
        }
        contents.write(&part.join("contents")).ok()?;
        inside(part).iter().try_for_each(|p| files::sync(p))?;
        for f in ["entry", "outputs", "messages"] {
            fs::remove_file(part.join(f)).ok()?;
        }
        // A result with a directory in it is one of several for the same input.
        e.bound.sort();
        e.result = hash(format!("{}\0{}", e.id, e.bound.join("\0")).as_bytes());
        let to = self.store.join("results").join(&e.result);
        fs::create_dir_all(to.parent()?).ok()?;
        if fs::rename(part, &to).is_err() && !Contents::whole(&to) {
            let _ = fs::remove_dir_all(&to);
            fs::rename(part, &to).ok()?;
        }
        let dir = self.store.join("keys").join(key);
        fs::create_dir_all(&dir).ok()?;
        let to = dir.join(format!("{now}-{}", e.result));
        e.write(&to).ok()?;
        files::sync(&to)
    }
    /// Keeps rustc's cache. The driver writes only marks into it, but code from libraries has their directories.
    fn file_cache(&self, part: &Path, now: &str) -> Option<()> {
        let whole = part.join("whole");
        let mut good = false;
        for c in inside(&self.incremental()?) {
            // rustc uses the newest session. Older ones stay for a while. Their names begin with the time.
            let finished = |d: &PathBuf| d.is_dir() && !name(d).ends_with("-working");
            let Some(s) = inside(&c).into_iter().filter(finished).max() else { continue };
            let to = whole.join("cache").join(name(&c));
            let list = |d: &Path| {
                let mut l: Vec<_> = inside(d).iter().map(|f| (f.file_name().map(OsString::from), f.metadata().map_or(0, |m| m.len()))).collect();
                l.sort();
                l
            };
            link_all(&s, &to.join(name(&s))).ok()?;
            fs::File::create(to.join(format!("{}.lock", name(&s).rsplit_once('-')?.0))).ok()?;
            good = list(&s) == list(&to.join(name(&s))); // rustc may be at work there again
            if !good {
                break;
            }
        }
        if good {
            let (mut marks, mut bound) = (vec![], vec![]);
            let mut dirs = vec![whole.join("cache")];
            while let Some(d) = dirs.pop() {
                for p in inside(&d) {
                    if p.is_dir() {
                        dirs.push(p);
                        continue;
                    }
                    let mut b = fs::read(&p).ok()?;
                    let (new, conditions) = self.scan(&mut b)?;
                    bound.extend(conditions);
                    if !new.is_empty() {
                        fs::remove_file(&p).ok()?; // rustc's own file has this name too
                        fs::write(&p, b).ok()?;
                        marks.extend([p.strip_prefix(whole.join("cache")).ok()?.to_str()?.to_string(), marks_text(&new)]);
                    }
                }
            }
            bound.sort();
            bound.dedup();
            let conditions = self.conditions();
            put(&whole.join("marks"), &marks).ok()?;
            put(&whole.join("bound"), &bound.into_iter().map(|i| conditions[i].clone()).collect::<Vec<_>>()).ok()?;
            fs::rename(part.join("sources"), whole.join("sources")).ok()?;
            let line = self.store.join("caches").join(self.line());
            fs::create_dir_all(&line).ok()?;
            fs::rename(&whole, line.join(now)).ok()?;
            let mut old = inside(&line);
            old.sort();
            for o in old.iter().rev().skip(CACHES) {
                let _ = fs::remove_dir_all(o);
            }
        }
        Some(())
    }
}
fn marks_text(m: &[(usize, usize)]) -> String {
    m.iter().map(|(at, i)| format!("{at} {i}\n")).collect()
}
fn marks_from(t: &str) -> Option<Vec<(usize, usize)>> {
    t.lines().map(|m| m.split_once(' ').and_then(|(at, i)| Some((at.parse().ok()?, i.parse().ok()?)))).collect()
}
/// The stamps of all files of a library, named without the ending.
fn stamps(lib: &Path) -> Option<String> {
    let all: Vec<String> = ["rmeta", "rlib", "so"].iter().filter_map(|e| stamp(&lib.with_extension(e))).collect();
    (!all.is_empty()).then(|| all.join(" "))
}
fn note_path(lib: &Path) -> Option<PathBuf> {
    let deps = lib.parent().filter(|d| d.ends_with("deps"))?;
    Some(deps.parent()?.join("reuse").join(lib.file_stem()?))
}
/// The file that a message of rustc is about.
fn artifact(line: &str) -> Option<PathBuf> {
    let rest = line.strip_prefix("{\"$message_type\":\"artifact\",\"artifact\":\"")?;
    let path = rest.split_once('"')?.0;
    (!path.contains('\\')).then(|| PathBuf::from(path))
}
/// Undoes what rustc does to variables in its list of dependencies.
fn unescape(t: &str) -> String {
    let mut out = String::new();
    let mut c = t.chars();
    while let Some(x) = c.next() {
        out.push(if x != '\\' { x } else { match c.next() { Some('n') => '\n', Some('r') => '\r', Some(x) => x, None => '\\' } });
    }
    out
}
/// Whether sources use a variable for nothing but `include!(concat!(env!("NAME"), "..."))`. Then the result depends on the
/// contents of the file, and not on where it is.
fn only_finds_files(var: &str, sources: &[Vec<u8>]) -> bool {
    let quoted = format!("\"{var}\"");
    let mut found = false;
    for s in sources.iter().filter(|s| contains(s, quoted.as_bytes())) {
        let Ok(s) = std::str::from_utf8(s) else { return false };
        let s: String = s.split_whitespace().collect();
        for (i, _) in s.match_indices(&quoted) {
            let before = ["include!", "include_str!", "include_bytes!"].iter().any(|m| s[..i].ends_with(&format!("{m}(concat!(env!(")));
            if !before || !s[i + quoted.len()..].starts_with("),\"") {
                return false;
            }
            found = true;
        }
    }
    found
}
#[test]
fn text() {
    assert_eq!(unescape(r"A=a\\nb\nc\\\\d"), "A=a\\nb\nc\\\\d");
    let only = |s: &str| only_finds_files("OUT_DIR", &[s.into()]);
    assert!(only("include!(concat!(env!(\"OUT_DIR\"), \"/a.rs\"));\nconst A: &str = include_str!( concat!(\n env!(\"OUT_DIR\"), \"/b\"));"));
    for s in ["", "env!(\"OUT_DIR\").len()", "include!(concat!(env!(\"OUT_DIR\"), \"/a.rs\")); const N: usize = env!(\"OUT_DIR\").len();", "include!(env!(\"OUT_DIR\"))"] {
        assert!(!only(s), "{s}");
    }
    let a = "{\"$message_type\":\"artifact\",\"artifact\":\"/w/a b/liba.rmeta\",\"emit\":\"metadata\"}";
    assert_eq!(artifact(a), Some("/w/a b/liba.rmeta".into()));
}

/// Questions to rustc that compile nothing, such as its version.
fn question(rustc: &str, args: &[String]) -> Option<i32> {
    let compiles = args.iter().any(|x| x.starts_with("--emit") || x == "--out-dir" || x == "-o");
    let asks = args.iter().any(|x| x.starts_with("--print") || x == "-vV" || x == "--version");
    if compiles || !asks || args.iter().any(|x| x.contains(".json")) {
        return None;
    }
    let store = PathBuf::from(env::var_os("REUSE_STORE")?).join("questions");
    let compiler = compiler(rustc)?;
    let mut input = vec![];
    if args.iter().any(|x| x == "-") {
        let _ = io::stdin().read_to_end(&mut input);
    }
    let mut k = vec![compiler, hash(&input)];
    k.extend(["RUSTC_BOOTSTRAP", "NIX_RUSTFLAGS", "RUST_TARGET_PATH"].map(|v| format!("{:?}", env::var_os(v))));
    k.extend(args.iter().cloned());
    let p = store.join(hash(k.join("\0").as_bytes()));
    if let Some([out, err]) = get(&p).as_deref() {
        print!("{out}");
        eprint!("{err}");
        return Some(0);
    }
    let mut c = Command::new(rustc);
    let mut c = c.args(args).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().unwrap_or_else(|e| fail(&format!("cannot start rustc: {e}")));
    let _ = c.stdin.take().unwrap().write_all(&input);
    let o = c.wait_with_output().unwrap_or_else(|e| fail(&e.to_string()));
    let _ = io::stdout().write_all(&o.stdout);
    let _ = io::stderr().write_all(&o.stderr);
    if o.status.success()
        && let (Ok(out), Ok(err)) = (String::from_utf8(o.stdout), String::from_utf8(o.stderr))
    {
        let _ = fs::create_dir_all(store);
        let _ = put(&p, &[out, err]);
    }
    Some(o.status.code().unwrap_or(1))
}
fn main() {
    let start = Instant::now();
    let given: Vec<OsString> = env::args_os().skip(1).collect();
    let plain = || -> ! {
        let Some((rustc, args)) = given.split_first() else { fail("this is a RUSTC_WRAPPER") };
        let e = Command::new(rustc).args(args).exec();
        fail(&format!("cannot start rustc: {e}"))
    };
    let Ok(mut args) = given.iter().cloned().map(OsString::into_string).collect::<Result<Vec<_>, _>>() else { plain() };
    match &args.iter().map(|x| &x[..]).collect::<Vec<_>>()[..] {
        ["--file", part, key, now, rustc, args @ ..] => {
            let part = Path::new(part);
            if Call::new(rustc.to_string(), args.iter().map(|x| x.to_string()).collect()).and_then(|c| c.file(part, key, now)).is_none() {
                log("could not file a result");
            }
            let _ = fs::remove_dir_all(part);
            let store = part.parent().unwrap();
            files::tidy(store);
            return files::sweep(store);
        }
        ["--compiler", rustc, root, to] => return put(Path::new(to), &[compiler(rustc).expect("rustc"), root.to_string()]).unwrap(),
        [] => plain(),
        _ => {}
    }
    let rustc = args.remove(0);
    if let Some(code) = question(&rustc, &args) {
        exit(code);
    }
    let Some(c) = Call::new(rustc, args) else { plain() };
    let ms = || start.elapsed().as_secs_f64() * 1e3;
    let began = file_clock();
    let key = c.key();
    if key.as_ref().is_some_and(|k| c.answer(k).is_some()) {
        return log(&format!("hit {} | {:.1} ms", c.name, ms()));
    }
    // From here on, nobody may take the files for those of the last build.
    if let Some(n) = note_path(&c.dir.join(format!("lib{}", c.name))) {
        let _ = fs::remove_file(n);
    }
    let seed = c.seed();
    let asked = ms();
    let done = c.run();
    let built = ms();
    let kept = done.as_ref().is_ok_and(|(messages, outputs)| key.is_some_and(|k| c.remember(&k, messages, outputs, began).is_some()));
    let seed = seed.map_or(String::new(), |s| format!(", cache with {s}"));
    let kept = if kept { "" } else { ", not kept" };
    log(&format!("miss {}{kept}{seed} | ask {asked:.1} rustc {:.1} store {:.1} ms", c.name, built - asked, ms() - built));
    exit(done.err().unwrap_or(0))
}
