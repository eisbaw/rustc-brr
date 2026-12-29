//! A front end for the C compiler, for build scripts. Our Cargo names it to them in CC_<host> and CXX_<host>.
//!
//! In a build for development, the C code of dependencies is compiled once and hardly ever debugged. So this
//! * writes no more debug information than the profile asks for Rust (BRR_CC_DEBUG, a level for -g),
//! * compiles C code that forces inlining with -Og instead of -O0, which then writes out each copy in full. For
//!   jemalloc, that halves the work. Other code stays with -O0, which is the fastest for it,
//! * gives out an object again if the same compilation comes twice. libtool and others compile a file once for a static
//!   and once for a shared library. If -fPIC is there anyway, only -DPIC differs, and hardly any file looks at that.
//!
//! Our Cargo empties the store of objects before it runs a build script, so an object never comes from an earlier run.
//!
//! If a compilation with other flags fails or prints anything, the original command runs. So the build script only sees a
//! difference if a file asks for `__OPTIMIZE__`, or warns only without optimization. Whatever is not a plain compilation
//! of one file, and all checks of configure, goes to the compiler as it is.

use std::collections::{HashSet, hash_map::DefaultHasher};
use std::ffi::{OsStr, OsString};
use std::fs::{self, File};
use std::hash::{Hash, Hasher};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::MetadataExt;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio, exit};
use std::{env, io};

/// What a command compiles, if this front end understands it.
struct Compilation {
    output: PathBuf,
    /// Flags to add at the end, where they win.
    add: Vec<&'static str>,
    /// All that the object depends on, besides the files: the arguments without the output and without `-DPIC`.
    same: Vec<OsString>,
    defines_pic: bool,
    /// Whether every flag is known to change nothing but the object, wherever it stands.
    plain: bool,
}

fn main() {
    let mut args = env::args_os();
    let cxx = args.next().is_some_and(|name| {
        Path::new(&name)
            .file_name()
            .is_some_and(|n| n.as_bytes().ends_with(b"++"))
    });
    let args: Vec<OsString> = args.collect();
    let compiler =
        env::var_os(if cxx { "BRR_CXX" } else { "BRR_CC" }).unwrap_or_else(|| if cxx { "c++" } else { "cc" }.into());
    let file = |path: &Path| path.canonicalize().ok();
    if env::current_exe().is_ok_and(|me| file(&me).is_some() && file(&me) == file(Path::new(&compiler))) {
        eprintln!("{}: this is the front end, not a compiler", compiler.display());
        exit(1);
    }
    let level = env::var("BRR_CC_DEBUG")
        .ok()
        .and_then(|level| level.parse().ok())
        .unwrap_or(2);

    if let Some(compilation) = understand(&args, level, cxx) {
        let store = env::var_os("OUT_DIR").map(|dir| Path::new(&dir).join(".brr-cc"));
        let done = match store.filter(|_| compilation.plain) {
            Some(store) => once(&compiler, &args, &compilation, &store).unwrap_or(false),
            None => !compilation.add.is_empty() && compile(&compiler, &args, &compilation.add, None),
        };
        if done {
            return;
        }
    }
    let error = Command::new(&compiler).args(&args).exec();
    eprintln!("{}: {error}", compiler.display());
    exit(127);
}

fn understand(args: &[OsString], level: u8, cxx: bool) -> Option<Compilation> {
    let (mut source, mut output, mut compiles) = (None, None, false);
    let (mut optimizes, mut debug) = (false, 0);
    let (mut same, mut defines_pic, mut position_independent, mut plain) = (Vec::new(), false, false, true);
    let mut it = args.iter();
    while let Some(arg) = it.next() {
        match arg.as_bytes() {
            b"-c" => compiles = true,
            b"-o" => {
                output = Some(PathBuf::from(it.next()?));
                continue;
            }
            b"-E" | b"-S" | b"-M" | b"-MM" | b"-" | b"-x" => return None,
            b"-DPIC" => {
                defines_pic = true;
                continue;
            }
            b"-fPIC" => {
                if position_independent {
                    continue;
                }
                position_independent = true;
            }
            // These have their value in the next argument, which is no source file then.
            b"-I" | b"-D" | b"-U" | b"-include" | b"-isystem" | b"-iquote" | b"-idirafter" | b"-imacros"
            | b"-Xclang" | b"-arch" | b"-target" | b"--param" | b"-isysroot" | b"--sysroot" | b"-Xassembler"
            | b"-Xpreprocessor" => {
                plain &= is_harmless(arg.as_bytes());
                same.push(arg.clone());
                same.push(it.next()?.clone());
                continue;
            }
            [b'-', b'O', rest @ ..] => optimizes = rest != b"0",
            [b'-', b'g', rest @ ..] => {
                // -g, -g3, -ggdb3, -gdwarf-4. Others, such as -gsplit-dwarf, change something else.
                let rest = rest.strip_prefix(b"gdb").unwrap_or(rest);
                match rest {
                    [] => debug = 2,
                    [digit @ b'0'..=b'9'] => debug = digit - b'0',
                    _ if rest.starts_with(b"dwarf") => debug = debug.max(2),
                    _ => plain = false,
                }
            }
            [b'@', ..] => plain = false,
            flag @ [b'-', ..] => plain &= is_harmless(flag),
            _ => {
                let path = Path::new(arg);
                let is_source = matches!(path.extension()?.as_bytes(), b"c" | b"cc" | b"cpp" | b"cxx" | b"C");
                if source.is_some() || !is_source || is_check(path) {
                    return None;
                }
                source = Some(path);
            }
        }
        same.push(arg.clone());
    }
    let source = source?;
    let mut add = Vec::new();
    if !optimizes && !cxx && forces_inlining(source, args) {
        add.push("-Og");
    }
    if debug > level {
        add.push(["-g0", "-g1", "-g2"][usize::from(level.min(2))]);
    }
    // Without -fPIC in all of them, the two objects differ.
    let plain = plain && position_independent;
    compiles.then_some(Compilation {
        output: output?,
        add,
        same,
        defines_pic,
        plain,
    })
}

/// Whether a flag only changes the object, and does so in the same way before and after `-fPIC` and `-DPIC`. Others can
/// write more files (`-fstack-usage`, `-Wa,-a=FILE`), or take back one of these two (`-fPIE`, `-UPIC`).
fn is_harmless(flag: &[u8]) -> bool {
    const FLAGS: [&[u8]; 9] = [
        b"-c",
        b"-w",
        b"-pipe",
        b"-pthread",
        b"-fPIC",
        b"-ffunction-sections",
        b"-fdata-sections",
        b"-fno-omit-frame-pointer",
        b"-funroll-loops",
    ];
    const STARTS: [&[u8]; 5] = [b"-I", b"-W", b"-std=", b"-fvisibility=", b"-isystem"];
    // A comma is fine in a macro, but -Wa, -Wl, and -Wp, pass on other flags.
    FLAGS.contains(&flag)
        || flag.starts_with(b"-D")
        || !flag.contains(&b',') && STARTS.iter().any(|start| flag.starts_with(start))
}

/// Whether a file and the headers next to it force inlining in more than a few places. zstd, jemalloc and blake3 do.
fn forces_inlining(source: &Path, args: &[OsString]) -> bool {
    const MANY: usize = 10;
    let folders = args
        .iter()
        .zip(args.iter().skip(1).map(Some).chain([None]))
        .filter_map(|(arg, next)| {
            if arg == "-I" {
                next.map(PathBuf::from)
            } else {
                arg.as_bytes()
                    .strip_prefix(b"-I")
                    .map(|dir| OsStr::from_bytes(dir).into())
            }
        });
    let folders: Vec<PathBuf> = folders.collect();
    let (mut seen, mut open, mut found) = (HashSet::from([source.to_owned()]), vec![source.to_owned()], 0);
    while let Some(file) = open.pop() {
        let Ok(text) = fs::read(&file) else { continue };
        let text = String::from_utf8_lossy(&text);
        for line in text.lines() {
            found += ["always_inline", "ALWAYS_INLINE", "FORCE_INLINE"]
                .iter()
                .map(|word| line.matches(word).count())
                .sum::<usize>();
            // Whether an #if leaves out the header does not matter here.
            let header = line
                .trim_start()
                .strip_prefix('#')
                .and_then(|l| l.trim_start().strip_prefix("include"));
            let Some(name) = header.and_then(|l| l.trim_start().strip_prefix('"')?.split('"').next()) else {
                continue;
            };
            let beside = file.parent().unwrap_or(Path::new("")).join(name);
            let header = [beside]
                .into_iter()
                .chain(folders.iter().map(|dir| dir.join(name)))
                .find(|path| path.is_file());
            open.extend(header.filter(|path| seen.insert(path.clone())));
        }
        if found >= MANY {
            return true;
        }
    }
    false
}

/// Whether a file belongs to a check of configure, CMake or Meson. What they find out must not depend on our flags.
fn is_check(source: &Path) -> bool {
    let named = |path: &Path, names: &[&str]| {
        path.iter()
            .any(|part| names.iter().any(|name| part == OsStr::new(name)))
    };
    source
        .file_name()
        .is_some_and(|name| name.as_bytes().starts_with(b"conftest"))
        || [Some(source), env::current_dir().ok().as_deref()]
            .into_iter()
            .flatten()
            .any(|path| named(path, &["CMakeTmp", "CMakeScratch", "meson-private"]))
}

/// Compiles with other flags. `false`: the original command has to run.
fn compile(compiler: &OsStr, args: &[OsString], add: &[&str], files: Option<&Path>) -> bool {
    let mut command = Command::new(compiler);
    command.args(args).args(add).stdin(Stdio::null());
    if let Some(files) = files {
        command.arg("-MD").arg("-MF").arg(files);
    }
    command
        .output()
        .is_ok_and(|output| output.status.success() && output.stdout.is_empty() && output.stderr.is_empty())
}

/// Compiles, or takes the object of an equal compilation. `false`: the original command has to run.
fn once(compiler: &OsStr, args: &[OsString], compilation: &Compilation, store: &Path) -> io::Result<bool> {
    let mut key = DefaultHasher::new();
    (compiler, env::current_dir()?, &compilation.same, &compilation.add).hash(&mut key);
    for name in [
        "CPATH",
        "C_INCLUDE_PATH",
        "CPLUS_INCLUDE_PATH",
        "GCC_EXEC_PREFIX",
        "COMPILER_PATH",
        "PATH",
    ] {
        env::var_os(name).hash(&mut key);
    }
    fs::create_dir_all(store)?;
    let kept = |extension: &str| store.join(format!("{:016x}.{extension}", key.finish()));
    // Whoever comes second waits for the first.
    let lock = File::create(kept("lock"))?;
    lock.lock()?;

    let (object, files, list) = (kept("o"), kept("d"), kept("files"));
    if let Ok(list) = fs::read_to_string(&list)
        && is_same(&list, compilation.defines_pic)
        && fs::copy(&object, &compilation.output).is_ok()
    {
        return Ok(true);
    }
    let _ = fs::remove_file(&list);
    if !compile(compiler, args, &compilation.add, Some(&files)) {
        return Ok(false);
    }
    // From here on, the object is there, whether it can be kept or not.
    let keep = || -> io::Result<()> {
        let read = files_read(&fs::read_to_string(&files)?).ok_or(io::ErrorKind::InvalidData)?;
        let mut text = format!("{}\n", compilation.defines_pic);
        for file in read {
            text.push_str(&format!("{} {file}\n", stamp(&file)?));
        }
        fs::copy(&compilation.output, &object)?;
        fs::write(&list, text)
    };
    let _ = keep();
    Ok(true)
}

/// Whether the object that was kept with this list is the one that the compiler would write now.
fn is_same(list: &str, defines_pic: bool) -> bool {
    let mut lines = list.lines();
    let same_macros = lines.next() == Some(if defines_pic { "true" } else { "false" });
    lines.all(|line| {
        let mut parts = line.splitn(4, ' ');
        let (Some(size), Some(seconds), Some(nanos), Some(file)) =
            (parts.next(), parts.next(), parts.next(), parts.next())
        else {
            return false;
        };
        stamp(file).is_ok_and(|now| now == format!("{size} {seconds} {nanos}"))
            && (same_macros || fs::read(file).is_ok_and(|text| !mentions_pic(&text)))
    })
}

fn stamp(file: &str) -> io::Result<String> {
    let data = fs::metadata(file)?;
    Ok(format!("{} {} {}", data.len(), data.mtime(), data.mtime_nsec()))
}

/// Whether a file has the word `PIC` anywhere, also in a comment.
fn mentions_pic(text: &[u8]) -> bool {
    let is_part = |byte: Option<&u8>| byte.is_some_and(|b| b.is_ascii_alphanumeric() || *b == b'_');
    text.windows(3)
        .enumerate()
        .any(|(at, word)| word == b"PIC" && !is_part(at.checked_sub(1).map(|i| &text[i])) && !is_part(text.get(at + 3)))
}

/// The files in a rule for make, as gcc and clang write it. `None` if a name is not a simple one.
fn files_read(rule: &str) -> Option<Vec<String>> {
    let (_, files) = rule.split_once(": ")?;
    let files = files.replace("\\\n", " ");
    if files.contains(['\\', '$', '#']) {
        return None;
    }
    Some(files.split_whitespace().map(str::to_owned).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn of(command: &str) -> Option<Compilation> {
        understand(&command.split(' ').map(OsString::from).collect::<Vec<_>>(), 1, false)
    }

    #[test]
    fn flags() {
        assert_eq!(of("-g3 -O3 -O0 -c -o a.o a.c").unwrap().add, ["-g1"]);
        assert_eq!(of("-c -o a.o a.c").unwrap().add, [""; 0]);
        assert_eq!(of("-O2 -g -gdwarf-4 -c -o a.o a.c").unwrap().add, ["-g1"]);
        assert_eq!(of("-O2 -g1 -c -o a.o a.c").unwrap().add, [""; 0]);
        assert_eq!(of("-g -g0 -Os -c -o a.o a.c").unwrap().add, [""; 0]);
    }

    #[test]
    fn others_go_through() {
        for command in [
            "-o a a.c",
            "-c -o a.o a.c b.c",
            "-c -o a.o a.S",
            "-E a.c",
            "-MM a.c",
            "-c -o conftest.o conftest.c",
            "-c -o a.o /b/CMakeFiles/CMakeScratch/T-1/a.c",
            "--version",
            "-c a.c",
            "-c -o a.o -x c -",
        ] {
            assert!(of(command).is_none(), "{command}");
        }
    }

    #[test]
    fn equal_commands() {
        let (a, b) = (
            of("-O1 -fPIC -c -o a.o a.c").unwrap(),
            of("-O1 -fPIC -fPIC -DPIC -c -o a.pic.o a.c").unwrap(),
        );
        assert!(a.plain && b.plain && a.same == b.same && !a.defines_pic && b.defines_pic);
        assert!(!of("-O1 -c -o a.o a.c").unwrap().plain);
        let all = "-O3 -g3 -std=gnu11 -Wall -Wno-format-zero-length -pipe -fvisibility=hidden -funroll-loops -I. -D_A=b,c -D X -c";
        assert!(of(&format!("-fPIC {all} -o a.o a.c")).unwrap().plain);
        for flag in [
            "-MMD", "-gsplit-dwarf", "-fPIE", "-fpie", "-fno-PIC", "-fno-pic", "-fpic", "-UPIC", "-U PIC", "-fstack-usage", "-fdump-tree-all",
            "-ftest-coverage", "-fcallgraph-info", "-save-temps", "-Wa,-a=x", "-Wp,-UPIC", "-Xassembler -a=x", "-Xclang -a", "--coverage", "-da", "@x",
        ] {
            assert!(!of(&format!("-O1 -fPIC {flag} -c -o a.o a.c")).unwrap().plain, "{flag}");
        }
        assert_ne!(a.same, of("-O1 -fPIC -DX -c -o a.o a.c").unwrap().same);
        assert_ne!(a.same, of("-O1 -fPIC -D PIC -c -o a.o a.c").unwrap().same);
    }

    #[test]
    fn words() {
        assert!(mentions_pic(b"#ifdef PIC\n") && mentions_pic(b"PIC") && mentions_pic(b"!defined(PIC)"));
        assert!(!mentions_pic(b"EPIC PICTURE _PIC PIC_ __PIC__ pic"));
    }

    #[test]
    fn rules() {
        assert_eq!(files_read("a.o: a.c b.h \\\n c.h\n").unwrap(), ["a.c", "b.h", "c.h"]);
        assert!(files_read("a.o: a\\ b.c\n").is_none());
    }
}
