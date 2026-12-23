//! Files of the store, and what can be asked about other files.
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};
use std::{env, fs, io};

/// Writes a list. The last item is a word that `get` looks for, so that a file cut short never counts.
pub fn put(p: &Path, items: &[String]) -> io::Result<()> {
    let part = p.with_extension(format!("part{}", std::process::id()));
    fs::write(&part, items.iter().map(String::as_str).chain(["end"]).map(|x| format!("{x}\0")).collect::<String>())?;
    fs::rename(part, p)
}
pub fn get(p: &Path) -> Option<Vec<String>> {
    let text = fs::read_to_string(p).ok()?;
    let mut items: Vec<String> = text.strip_suffix('\0')?.split('\0').map(String::from).collect();
    (items.pop()? == "end").then_some(items)
}
/// Changes whenever a file is written again or replaced by another one.
pub fn stamp(p: &Path) -> Option<String> {
    let m = fs::metadata(p).ok()?;
    Some(format!("{} {} {} {}", m.dev(), m.ino(), m.len(), m.modified().ok()?.duration_since(UNIX_EPOCH).ok()?.as_nanos()))
}
/// Also changes when somebody sets the time of a file back. A new hard link changes it too, so it is not for files in a
/// target directory.
pub fn strict_stamp(p: &Path) -> Option<String> {
    let m = fs::metadata(p).ok()?;
    Some(format!("{} {}.{}", stamp(p)?, m.ctime(), m.ctime_nsec()))
}
pub fn inside(d: &Path) -> Vec<PathBuf> {
    fs::read_dir(d).into_iter().flatten().flatten().map(|f| f.path()).collect()
}
pub fn name(p: &Path) -> &str {
    p.file_name().and_then(|n| n.to_str()).unwrap_or_default()
}
/// A program on PATH, or named by its path.
pub fn program(name: &str) -> Option<PathBuf> {
    if name.contains('/') {
        return fs::canonicalize(name).ok();
    }
    let found = env::split_paths(&env::var_os("PATH")?).map(|d| d.join(name)).find(|p| p.is_file())?;
    fs::canonicalize(found).ok()
}
/// Identifies a compiler. With rustup, the program of that name only starts another one.
pub fn compiler(name: &str) -> Option<String> {
    let p = program(name)?;
    let mut t = format!("{p:?} {}", stamp(&p)?);
    if let Ok(chain) = env::var("RUSTUP_TOOLCHAIN") {
        let home = match env::var_os("RUSTUP_HOME") {
            Some(h) => PathBuf::from(h),
            None => PathBuf::from(env::var_os("HOME")?).join(".rustup"),
        };
        t += &format!(" {chain} {}", stamp(&home.join("toolchains").join(&chain).join("bin/rustc")).unwrap_or_default());
    }
    Some(t)
}

#[repr(C)]
struct Timespec {
    seconds: i64,
    nanoseconds: i64,
}
unsafe extern "C" {
    fn clock_gettime(clock: i32, to: *mut Timespec) -> i32;
}
/// The time as the kernel writes it into files, which is a little behind the exact one.
pub fn file_clock() -> (i64, i64) {
    const REALTIME_COARSE: i32 = 5;
    let mut t = Timespec { seconds: 0, nanoseconds: 0 };
    // SAFETY: the pointer is to a value of the type that the function fills, on every 64-bit Linux.
    assert_eq!(unsafe { clock_gettime(REALTIME_COARSE, &mut t) }, 0);
    (t.seconds, t.nanoseconds)
}
/// Whether a file was written or renamed at that time or later. Nobody can set the time that this looks at.
pub fn changed(p: &Path, since: (i64, i64)) -> bool {
    let late = |m: &fs::Metadata| (m.ctime(), m.ctime_nsec()) >= since;
    // A directory on the way there can be another one now. Those of a full path belong to others too, so there only links count.
    let way = |d: &Path| fs::symlink_metadata(d).is_ok_and(|m| (m.is_symlink() || p.is_relative()) && late(&m));
    [fs::metadata(p), fs::symlink_metadata(p)].iter().any(|m| m.as_ref().map_or(true, late)) || p.ancestors().skip(1).any(way)
}

/// The same tree of files at another place. The files are shared, or copied if that is not possible. Each tree has its own
/// lock files, because rustc in one place must not wait for rustc in another.
pub fn link_all(from: &Path, to: &Path) -> io::Result<()> {
    fs::create_dir_all(to)?;
    for f in fs::read_dir(from)? {
        let f = f?;
        let to = to.join(f.file_name());
        if f.file_type()?.is_dir() {
            link_all(&f.path(), &to)?;
        } else if name(&to).ends_with(".lock") {
            fs::File::create(to)?;
        } else if fs::hard_link(f.path(), &to).is_err() {
            fs::copy(f.path(), to)?;
        }
    }
    Ok(())
}
/// Waits until a file and its contents are on the disk. Otherwise a power failure can leave a whole file of zeros.
pub fn sync(p: &Path) -> Option<()> {
    fs::File::open(p).ok()?.sync_all().ok()
}
/// Marks something in the store as used.
pub fn used(p: &Path) {
    if let Ok(f) = fs::File::open(p) {
        let _ = f.set_modified(SystemTime::now());
    }
}
fn age(p: &Path) -> u64 {
    fs::metadata(p).and_then(|m| m.modified()).ok().and_then(|t| t.elapsed().ok()).map_or(0, |e| e.as_secs())
}
/// Removes what interrupted builds left half written.
pub fn tidy(d: &Path) {
    for p in inside(d).into_iter().filter(|p| name(p).starts_with("part-") && age(p) > 600) {
        let _ = fs::remove_dir_all(p);
    }
}
/// Once an hour, removes what was not used for the longest time, until the store is small enough again. A build that loses
/// something this way compiles.
pub fn sweep(store: &Path) {
    let last = store.join("swept");
    if last.exists() && age(&last) < 3600 {
        return;
    }
    let _ = fs::write(last, "");
    let limit = env::var("REUSE_LIMIT").ok().and_then(|l| l.trim_end_matches(['G', 'B', ' ']).parse().ok()).filter(|l: &f64| l.is_finite()).unwrap_or(20.0) * 1e9;
    let mut all: Vec<PathBuf> = inside(&store.join("results"));
    all.extend(inside(&store.join("caches")).iter().flat_map(|line| inside(line)));
    all.sort_by_key(|p| age(p));
    let mut total = 0;
    for p in all {
        total += size(&p);
        if total as f64 > limit {
            let _ = fs::remove_dir_all(p);
        }
    }
    for key in inside(&store.join("keys")) {
        for e in inside(&key) {
            if !name(&e).rsplit_once('-').is_some_and(|(_, id)| store.join("results").join(id).exists()) {
                let _ = fs::remove_file(e);
            }
        }
        let _ = fs::remove_dir(key); // only works when it is empty
    }
    for line in inside(&store.join("caches")) {
        let _ = fs::remove_dir(line);
    }
}
fn size(p: &Path) -> u64 {
    let m = fs::symlink_metadata(p);
    if m.as_ref().is_ok_and(|m| m.is_dir()) { inside(p).iter().map(|p| size(p)).sum() } else { m.map_or(0, |m| m.len()) }
}

/// Whether a linked file has compressed sections. Directories in them cannot be found or replaced.
pub fn compressed(b: &[u8]) -> bool {
    let word = |at: usize, n: usize| b.get(at..at + n).map(|w| w.iter().rev().fold(0u64, |v, b| v << 8 | u64::from(*b)));
    let read = || {
        if !b.starts_with(b"\x7fELF\x02\x01") {
            return None;
        }
        let (at, each, n) = (word(0x28, 8)? as usize, word(0x3a, 2)? as usize, word(0x3c, 2)? as usize);
        if n == 0 {
            return None; // more sections than this field can count
        }
        (0..n).map(|i| Some(word(at + i * each + 8, 8)? & 0x800 != 0)).try_fold(false, |a, c| Some(a | c?))
    };
    b.starts_with(b"\x7fELF") && read().unwrap_or(true)
}
/// How many files a process may have open.
pub fn open_files() -> Option<u64> {
    let t = fs::read_to_string("/proc/self/limits").ok()?;
    t.lines().find_map(|l| l.strip_prefix("Max open files"))?.split_whitespace().next()?.parse().ok()
}
#[test]
fn files() {
    let d = env::temp_dir().join(format!("reuse-files-{}", std::process::id()));
    fs::create_dir_all(&d).unwrap();
    let p = d.join("list");
    for items in [vec![], vec![String::new()], vec!["a".to_string(), String::new(), "b\nc".to_string()]] {
        put(&p, &items).unwrap();
        assert_eq!(get(&p), Some(items));
        let whole = fs::read(&p).unwrap();
        for n in 0..whole.len() {
            fs::write(&p, &whole[..n]).unwrap();
            assert_eq!(get(&p), None);
        }
    }
    let before = file_clock();
    assert!(!changed(&env::current_exe().unwrap(), before));
    fs::write(&p, "x").unwrap();
    assert!(changed(&p, before));
    std::thread::sleep(std::time::Duration::from_millis(30));
    let later = file_clock();
    assert!(!changed(&p, later));
    fs::File::open(&p).unwrap().set_modified(UNIX_EPOCH).unwrap();
    assert!(changed(&p, later) && changed(&d.join("none"), later));
    assert!(!compressed(&fs::read("/proc/self/exe").unwrap()) && !compressed(b"text") && compressed(b"\x7fELF\x02\x01"));
    fs::remove_dir_all(d).unwrap();
}
