//! What a rustc command line refers to outside of rustc: files, directories to search, and the linker.
use crate::files::{inside, name, program, stamp, strict_stamp};
use crate::hash::hash;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::{env, fs};

/// The values of an option, in all the ways to write it: `-C a`, `-Ca`, `--codegen a`, `--codegen=a`.
pub fn values<'a>(args: &'a [String], short: &str, long: &str) -> Vec<&'a str> {
    let mut found = vec![];
    let mut a = args.iter();
    while let Some(x) = a.next() {
        if x == short || x == long {
            found.extend(a.next().map(|v| &v[..]));
        } else if let Some(v) = x.strip_prefix(long).and_then(|v| v.strip_prefix('=')) {
            found.push(v);
        } else if let Some(v) = x.strip_prefix(short).filter(|_| !x.starts_with("--")) {
            found.push(v);
        }
    }
    found
}
/// `-C` options with their values. rustc takes `_` for `-` in their names.
pub fn codegen(args: &[String]) -> Vec<(String, &str)> {
    let split = |x| str::split_once(x, '=').map_or((x.replace('_', "-"), ""), |(n, v)| (n.replace('_', "-"), v));
    values(args, "-C", "--codegen").into_iter().map(split).collect()
}

/// Whether a call is one that the store cannot answer. Then rustc runs as if there was no wrapper.
pub fn unknown(args: &[String]) -> bool {
    // Another compiler, such as Clippy's, gets the name of rustc as its first argument.
    let other = args.first().is_none_or(|x| !x.starts_with('-'));
    // Only Cargo asks for exactly this. The outputs are known from the messages.
    let cargo = args.iter().any(|x| x == "--error-format=json") && args.iter().any(|x| x.starts_with("--json=") && x.contains("artifacts"));
    let emits = args.iter().filter(|x| x.starts_with("--emit")).count() != 1 || args.iter().any(|x| x == "--emit" || x == "-o");
    // Options from a file, another standard library, and names of directories that the user wants instead of these.
    let elsewhere = args.iter().any(|x| x.starts_with('@') || x.starts_with("--sysroot") || x.starts_with("--print") || x.starts_with("--remap-path-prefix"));
    // A dylib stands for several libraries, and the notes cannot say that.
    let dylib = values(args, "--crate-type", "--crate-type").iter().any(|t| t.split(',').any(|t| t == "dylib"));
    // Directories in compressed debug information cannot be found. Split debug information names its files in another way.
    let unseen = |(n, v): &(String, &str)| n == "split-debuginfo" && *v != "off" || n.starts_with("link-arg") && v.contains("compress-debug");
    let debug = codegen(args).iter().any(unseen) || values(args, "-Z", "-Z").iter().any(|z| z.replace('_', "-").contains("debuginfo-compression"));
    other || !cargo || emits || elsewhere || dylib || debug || env::var_os("RUST_TARGET_PATH").is_some()
}

/// Everything outside of the crate that the result depends on, as text for the key.
pub struct Outside<'a> {
    pub text: Vec<String>,
    /// The files that this is about, to see later whether one of them was changed during the compilation.
    pub files: Vec<PathBuf>,
    /// Directories that differ between builds. A file in one of these is known by its contents, any other by its stamp.
    pub places: Vec<&'a str>,
}
impl Outside<'_> {
    fn file(&mut self, p: &Path) -> Option<()> {
        let p = &env::current_dir().ok()?.join(p);
        let ours = self.places.iter().any(|d| p.starts_with(d));
        let what = if ours { hash(&fs::read(p).ok()?) } else { strict_stamp(p)? };
        self.text.push(format!("{:?} {what}", if ours { Path::new(name(p)) } else { p }));
        self.files.push(p.into());
        Some(())
    }
    fn dir(&mut self, d: &Path) -> Option<()> {
        if d.starts_with("/nix/store") {
            return Some(()); // nothing there ever changes
        }
        let mut f = inside(d);
        f.sort();
        for p in f.iter().filter(|p| p.is_file()) {
            if p.extension().is_some_and(|e| e == "a") && start_of(p)? == *b"!<thin>\n" {
                return None; // its contents are in other files
            }
            self.file(p)?;
        }
        Some(())
    }
    /// Files that options name, except sources and crates, and all directories where rustc looks for libraries. Cargo's own directory of libraries is
    /// not one of them, because each crate names what it uses from there.
    pub fn options(&mut self, args: &[String]) -> Option<()> {
        for v in values(args, "-L", "-L") {
            let (kind, d) = v.split_once('=').unwrap_or(("all", v));
            if kind != "dependency" {
                self.dir(Path::new(d))?;
            }
        }
        if codegen(args).iter().any(|(n, v)| n == "target-cpu" && *v == "native") {
            let about = |l: &&str| ["model", "flags", "Features", "CPU"].iter().any(|p| l.starts_with(p));
            let mut cpu: Vec<String> = fs::read_to_string("/proc/cpuinfo").ok()?.lines().filter(about).map(String::from).collect();
            cpu.sort();
            cpu.dedup();
            self.text.extend(cpu);
        }
        for x in args {
            let v = Path::new(x.rsplit_once('=').map_or(&x[..], |(_, v)| v));
            let known = v.extension().and_then(|e| e.to_str()).is_some_and(|e| matches!(e, "rs" | "rlib" | "rmeta"));
            if !known && v.is_file() {
                self.file(v)?;
            }
        }
        Some(())
    }
    /// Options for the linker. There is no answer for scripts and lists, because they can name other files.
    fn flags<'t>(&mut self, all: impl Iterator<Item = &'t str>) -> Option<()> {
        let mut before = "";
        for t in all {
            let p = Path::new(t.rsplit_once('=').map_or(t, |(_, v)| v));
            let dir = if before == "-L" { Some(t) } else { t.strip_prefix("-L").filter(|d| !d.is_empty()) };
            let text = matches!(before, "-rpath" | "--rpath" | "-soname" | "--soname" | "-h") || plain(t); // only for the program
            before = t;
            if let Some(d) = dir {
                self.dir(Path::new(d))?;
            } else if p.is_file() {
                let start = start_of(p)?;
                (start.starts_with(b"\x7fELF") || start == *b"!<arch>\n").then_some(())?;
                self.file(p)?;
            } else if !text && !p.starts_with("/nix/store") {
                return None;
            }
        }
        Some(())
    }
    /// The linker, its options, and the variables that it and the scripts around it read. There is no answer if an option
    /// could name a file in a way that is not known here.
    pub fn linker(&mut self, args: &[String]) -> Option<()> {
        let named = codegen(args).into_iter().filter(|(n, _)| n == "linker").map(|(_, v)| v.to_string());
        let usual = ["cc", "gcc", "clang", "ld", "ld.bfd", "ld.gold", "ld.lld", "ld.mold", "mold", "lld", "wild"];
        let chosen = args.iter().flat_map(|x| x.split([',', ' ', '='].as_slice()).skip_while(|t| !t.ends_with("-fuse-ld")).nth(1)).map(|n| format!("ld.{n}"));
        for p in usual.into_iter().map(String::from).chain(named).chain(chosen) {
            self.text.push(program(&p).and_then(|p| Some(format!("{p:?} {}", stamp(&p)?))).unwrap_or_default());
        }
        let given: Vec<&str> = codegen(args).into_iter().filter(|(n, _)| n == "link-arg" || n == "link-args").map(|(_, v)| v).collect();
        self.flags(given.iter().flat_map(|v| v.split([',', ' '])))?;
        let harmless = ["BUILD_CORES", "BUILD_TOP", "LOG_FD", "PATH", "PROFILES", "SSL_CERT_FILE", "STORE", "USER_PROFILE_DIR"];
        let mut vars = vec![];
        for (k, v) in env::vars_os() {
            let Some(k) = k.to_str() else { continue };
            let nix = k.strip_prefix("NIX_").is_some_and(|k| !harmless.contains(&k));
            let tools = ["LD_", "MOLD_", "GCC_", "COLLECT_"].iter().any(|p| k.starts_with(p));
            if nix || tools || matches!(k, "LIBRARY_PATH" | "COMPILER_PATH" | "LPATH" | "LDEMULATION") {
                let v = v.to_str()?;
                vars.push(format!("{k}={v}"));
                let paths = matches!(k, "LIBRARY_PATH" | "LPATH" | "LD_RUN_PATH").then(|| v.split(':'));
                paths.into_iter().flatten().filter(|d| !d.is_empty()).try_for_each(|d| self.dir(Path::new(d)))?;
                if k.starts_with("NIX_LDFLAGS") || k.starts_with("NIX_CFLAGS_LINK") {
                    self.flags(v.split_whitespace())?;
                }
            }
        }
        vars.sort();
        self.text.extend(vars);
        Some(())
    }
}
fn start_of(p: &Path) -> Option<[u8; 8]> {
    let mut b = [0; 8];
    fs::File::open(p).ok()?.read_exact(&mut b).ok()?;
    Some(b)
}
/// An option of a linker that does not name a file: words, numbers, and `-name=word`.
fn plain(t: &str) -> bool {
    // Scripts, and options that write something besides the program.
    let more = ["T", "script", "dT", "Map", "M", "print", "t", "trace", "cref", "dependency-file", "out-implib", "stats", "plugin"];
    let more = t.starts_with('-') && more.iter().any(|s| t.trim_start_matches('-').split('=').next() == Some(s)) || t.starts_with("-T");
    let rpath = t.trim_start_matches('-').starts_with("rpath=");
    !more && (rpath || t.chars().all(|c| c.is_ascii_alphanumeric() || "-_=+:".contains(c)))
}
#[test]
fn calls() {
    let cargo = "--crate-name x --error-format=json --json=artifacts --crate-type lib --emit=dep-info,link -C split-debuginfo=off";
    let is_unknown = |a: &str| unknown(&a.split(' ').map(String::from).collect::<Vec<_>>());
    assert!(!is_unknown(cargo));
    for more in ["@f", "--sysroot=/x", "--crate-type=dylib", "-Csplit-debuginfo=packed", "-C link-arg=-Wl,--compress-debug-sections=zlib", "-o x", "--emit=asm", "-Zdebuginfo_compression=zlib"] {
        assert!(is_unknown(&format!("{cargo} {more}")), "{more}");
    }
    assert!(is_unknown(&format!("rustc {cargo}")) && is_unknown("-vV") && is_unknown(""));
}
#[test]
fn options() {
    let args: Vec<String> = "-C a=1 -Cb_c=2 --codegen d=3 --codegen=e=4 --cfg x -Lnative=/n -L /m".split(' ').map(String::from).collect();
    let c = codegen(&args);
    assert_eq!(c.iter().map(|(n, v)| format!("{n}{v}")).collect::<Vec<_>>(), ["a1", "b-c2", "d3", "e4"]);
    assert_eq!(values(&args, "-L", "-L"), ["native=/n", "/m"]);
    let link = |a: &str| Outside { text: vec![], files: vec![], places: vec![] }.linker(&["-C".into(), format!("link-args={a}")]);
    for good in ["-fuse-ld=mold", "-Wl,-z,relro,-z,now", "-Wl,-rpath,$ORIGIN/../lib", "-Wl,--as-needed", "-rdynamic", "-nostartfiles -lm"] {
        assert!(link(good).is_some(), "{good}");
    }
    for bad in ["-Tlink.x", "-Wl,-T,memory.x", "/none/extra.o", "@list", "-Wl,--version-script=/x/map", "-B/opt/tools", "-Wl,-Tscript", "-Wl,-Map=m", "-Wl,-Map,m", "-Wl,--trace"] {
        assert!(link(bad).is_none(), "{bad}");
    }
}
