//! A front end for the C compiler, for build scripts. Our Cargo names it to them in CC_<host> and CXX_<host>.
//!
//! In a build for development, the C code of dependencies is compiled once and hardly ever debugged. So this
//! * writes no more debug information than the profile asks for Rust (BRR_CC_DEBUG, a level for -g),
//! * compiles C code that forces inlining with -Og instead of -O0, which then writes out each copy in full. For
//!   jemalloc, that halves the work. Other code stays with -O0, which is the fastest for it,
//! * gives out an object again if the same compilation comes twice. libtool and others compile a file once for a static
//!   and once for a shared library. If -fPIC is there anyway, only -DPIC differs, and hardly any file looks at that.
//!
//! A build script can choose a compiler by itself and set CC, which comes after CC_<host>. Cargo tells what CC and the like
//! were (BRR_CC_SEEN), and if they are something else now, that command runs, with nothing changed. A script can also hand on
//! what it has found, this front end, to make or configure. Then a variable has the command that runs here, and this stands
//! for the compiler behind it. The script itself looks for CC and the like each time it compiles something (the crate cc).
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
    let me = args.next().unwrap_or_default();
    let cxx = me.as_bytes().ends_with(b"++");
    let mut args: Vec<OsString> = args.collect();
    let compiler =
        env::var_os(if cxx { "BRR_CXX" } else { "BRR_CC" }).unwrap_or_else(|| if cxx { "c++" } else { "cc" }.into());
    let file = |path: &Path| path.canonicalize().ok();
    let is_me = |path: &Path| env::current_exe().is_ok_and(|me| file(&me).is_some() && file(&me) == file(path));
    if let Some(command) = chosen_since(if cxx { "CXX" } else { "CC" }, &me, &args) {
        // As the crate cc does it: a program, or a program and its first arguments.
        let words: Vec<_> = command.as_bytes().split(u8::is_ascii_whitespace).filter(|w| !w.is_empty()).collect();
        let whole = Path::new(&command).is_file() || words.is_empty();
        let words = if whole { vec![command.as_bytes()] } else { words };
        let [program, first @ ..] = &words[..] else { unreachable!() };
        let program = OsStr::from_bytes(program);
        if !args.iter().take(first.len()).map(|arg| arg.as_bytes()).eq(first.iter().copied()) {
            args.splice(..0, first.iter().map(|word| OsStr::from_bytes(word).to_owned()));
        }
        if !is_me(Path::new(program)) {
            // The command can end up here again. It is not asked twice then.
            let error = Command::new(program).args(&args).env_remove("BRR_CC_SEEN").env_remove("BRR_CXX_SEEN").exec();
            eprintln!("{}: {error}", command.display());
            exit(127);
        }
    }
    if is_me(Path::new(&compiler)) {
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

/// The compiler that the build script has set since our Cargo named this front end to it.
fn chosen_since(tool: &str, me: &OsStr, args: &[OsString]) -> Option<OsString> {
    // The host, and what the names after CC_<host> were, as in `c_front_end` of our Cargo.
    let seen = env::var_os(format!("BRR_{tool}_SEEN"))?;
    let (host, seen) = seen.to_str()?.split_once('\n')?;
    // A shell puts the command into `_`.
    let ours = [format!("{tool}_{host}"), "_".to_string()];
    if !called_by_script() && env::vars_os().any(|(name, command)| !ours.iter().any(|our| name == our.as_str()) && is_call(&command, me, args)) {
        return None;
    }
    let now = [format!("{tool}_{}", host.replace('-', "_")), format!("HOST_{tool}"), tool.to_string()].map(env::var_os);
    let same = now.iter().map(|v| v.clone().unwrap_or_default()).collect::<Vec<_>>().join(OsStr::new("\n")) == seen;
    let default = || if tool == "CXX" { "c++" } else { "cc" }.into();
    let set = |command: &OsString| !command.as_bytes().trim_ascii().is_empty();
    (!same).then(|| now.into_iter().flatten().find(set).unwrap_or_else(default))
}

/// Whether the build script itself calls, not a program that it has started. Cargo gives its scripts such names.
fn called_by_script() -> bool {
    let caller = fs::read_link(format!("/proc/{}/exe", std::os::unix::process::parent_id()));
    caller.is_ok_and(|path| path.file_name().is_some_and(|name| [b"build-script-", b"build_script_"].iter().any(|start| name.as_bytes().starts_with(*start))))
}

/// Whether this call can come from a command in a variable: `me` and the first arguments.
fn is_call(command: &OsStr, me: &OsStr, args: &[OsString]) -> bool {
    let Some(rest) = command.as_bytes().trim_ascii_start().strip_prefix(me.as_bytes()) else {
        return false;
    };
    let words: Vec<_> = rest.split(u8::is_ascii_whitespace).filter(|w| !w.is_empty()).collect();
    // What a shell makes of quotes is not worked out here. The crate cc does not know them, so the command came from a shell.
    rest.first().is_none_or(u8::is_ascii_whitespace)
        && (rest.iter().any(|byte| b"\"'\\".contains(byte))
            || words.len() <= args.len() && words.iter().zip(args).all(|(word, arg)| *word == arg.as_bytes()))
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

/// The folders of `-I` and `-isystem`.
fn folders(args: &[OsString]) -> Vec<PathBuf> {
    let mut found = Vec::new();
    let mut it = args.iter();
    while let Some(arg) = it.next() {
        for flag in ["-I", "-isystem"] {
            match arg.as_bytes().strip_prefix(flag.as_bytes()) {
                Some([]) => found.extend(it.next().map(PathBuf::from)),
                Some(dir) => found.push(OsStr::from_bytes(dir).into()),
                None => {}
            }
        }
    }
    found
}

/// Whether a file and the headers next to it force inlining all over. In jemalloc it is 250 to 320 times for nearly every file, and that takes half as long with -Og.
/// Most files of zstd's compressor have 106 to 129. It takes a fifth longer to compile, but then compresses twice as fast, and build scripts wait for that, as one of uv does.
/// aws-lc has at most 25, and the file that all of it waits for takes 1.5 times as long with -Og.
fn forces_inlining(source: &Path, args: &[OsString]) -> bool {
    const MANY: usize = 50;
    let folders = folders(args);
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
            // Headers that include each other by way of `..` have a new name each time.
            open.extend(header.filter(|path| seen.insert(path.canonicalize().unwrap_or(path.clone()))));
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
    let start = changed(&lock.metadata()?);

    let (object, files, list) = (kept("o"), kept("d"), kept("files"));
    if let Ok(list) = fs::read_to_string(&list)
        && is_same(&list, compilation.defines_pic)
        && put(&object, &compilation.output).is_ok()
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
        for file in &read {
            // It may have changed after the compiler had read it.
            if changed(&fs::metadata(file)?) >= start {
                return Ok(());
            }
            text.push_str(&format!("{} {file}\n", stamp(file)?));
        }
        for line in looked_for(&read, folders(args))? {
            text.push_str(&format!("{line}\n"));
        }
        fs::copy(&compilation.output, &object)?;
        fs::write(&list, text)
    };
    let _ = keep();
    Ok(true)
}

/// Puts an object where it is wanted, as a new file, like the assembler: if the old one is a link, another file is behind it. `/dev/null` stays.
fn put(object: &Path, output: &Path) -> io::Result<()> {
    if fs::symlink_metadata(output).is_ok_and(|data| data.is_file() || data.is_symlink()) {
        fs::remove_file(output)?;
    }
    fs::copy(object, output).map(drop)
}

/// Whether the object that was kept with this list is the one that the compiler would write now.
fn is_same(list: &str, defines_pic: bool) -> bool {
    let mut lines = list.lines();
    let same_macros = lines.next() == Some(if defines_pic { "true" } else { "false" });
    lines.all(|line| {
        if let Some((there @ ("+" | "-"), path)) = line.split_once(' ') {
            return Path::new(path).exists() == (there == "+");
        }
        let Some((was, file)) = line.split_once(' ') else {
            return false;
        };
        stamp(file).is_ok_and(|now| now == was)
            && (same_macros || fs::read(file).is_ok_and(|text| !mentions_pic(&text)))
    })
}

/// Where the compiler has looked for a header in vain, or may have ("-"): if one appears there, the object is another one. And those that a file only
/// asks for with `__has_include` ("+"), if they go. An error if the object depends on files that the compiler does not tell.
fn looked_for(read: &[String], mut folders: Vec<PathBuf>) -> io::Result<Vec<String>> {
    for name in ["CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH"] {
        folders.extend(env::var_os(name).iter().flat_map(env::split_paths));
    }
    let (mut names, mut asked) = (HashSet::new(), HashSet::new());
    for file in read {
        let text = fs::read(file)?;
        let text = String::from_utf8_lossy(&text);
        if [".incbin", ".include", "__has_embed"].iter().any(|word| text.contains(word)) || asks_with_macro(&text) {
            return Err(io::ErrorKind::InvalidData.into());
        }
        asked.extend(asked_for(&text).map(str::to_owned));
        // Which part of the path the #include had is unknown, so each is possible.
        let path = Path::new(file);
        let parts = path.ancestors().skip(1).filter_map(|dir| path.strip_prefix(dir).ok()?.to_str());
        names.extend(parts.map(str::to_owned));
        // Only #include "name" and __has_include("name") look beside the file. A macro may stand for that, too.
        let mut includes = text.lines().filter_map(|line| line.trim_start().strip_prefix('#')?.trim_start().strip_prefix("include"));
        if text.contains("__has_include") || includes.any(|rest| !rest.trim_start_matches("_next").trim_start().starts_with('<')) {
            folders.push(path.parent().unwrap_or(Path::new("")).to_owned());
        }
    }
    names.extend(asked.iter().cloned());
    let (mut missing, mut there) = (HashSet::new(), Vec::new());
    for dir in folders.into_iter().collect::<HashSet<_>>() {
        for name in &names {
            // If a folder is missing, that says it for all in it.
            let mut path = dir.clone();
            for part in Path::new(name) {
                path.push(part);
                if missing.contains(&path) {
                    break;
                }
                if !path.exists() {
                    missing.insert(path.clone());
                    break;
                }
            }
            if asked.contains(name) && path.ends_with(name) && !missing.contains(&path) {
                there.push(path);
            }
        }
    }
    let lines = missing.iter().map(|path| ('-', path)).chain(there.iter().map(|path| ('+', path)));
    let line = |(mark, path): (char, &PathBuf)| Some(format!("{mark} {}", path.to_str().filter(|path| !path.contains('\n'))?));
    lines.map(|path| line(path).ok_or(io::ErrorKind::InvalidData.into())).collect()
}

/// The names in `__has_include("name")` and `__has_include(<name>)`.
fn asked_for(text: &str) -> impl Iterator<Item = &str> {
    text.split("__has_include").skip(1).filter_map(|rest| {
        let name = rest.trim_start_matches("_next").trim_start().strip_prefix('(')?.trim_start();
        let end = if name.starts_with('<') { '>' } else { '"' };
        Some(name.strip_prefix(['<', '"'])?.split_once(end)?.0)
    })
}

/// Whether a file has `__has_include(NAME)`. What stands for the name is unknown here.
fn asks_with_macro(text: &str) -> bool {
    text.split("__has_include").skip(1).any(|rest| {
        let name = rest.trim_start_matches("_next").trim_start().strip_prefix('(');
        name.is_some_and(|name| !name.trim_start().starts_with(['<', '"']))
    })
}

/// When anything about a file has changed. `cp -p` and archives set the time of the content, but not this one.
fn changed(data: &fs::Metadata) -> (i64, i64) {
    (data.ctime(), data.ctime_nsec())
}

/// Which file this is, and in which state. The time alone is not enough: a link can lead to another file of the same moment.
fn stamp(file: &str) -> io::Result<String> {
    let data = fs::metadata(file)?;
    let (seconds, nanos) = changed(&data);
    Ok(format!("{}/{}/{}/{seconds}.{nanos}", data.dev(), data.ino(), data.len()))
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
    fn calls() {
        let is = |command: &str, args: &str| is_call(OsStr::new(command), OsStr::new("/a b/cc"), &args.split(' ').map(OsString::from).collect::<Vec<_>>());
        assert!(is("/a b/cc", "-c a.c") && is(" /a b/cc  -DX -g ", "-DX -g -c a.c") && is("/a b/cc -DX='1 2'", "-DX=1 2 -c a.c"));
        assert!(!is("/a b/cc -DX", "-c a.c") && !is("/a b/cc -c a.c", "-c") && !is("/a b/cc2", "-c") && !is("cc", "-c") && !is("ccache /a b/cc", "-c"));
    }

    #[test]
    fn words() {
        assert!(mentions_pic(b"#ifdef PIC\n") && mentions_pic(b"PIC") && mentions_pic(b"!defined(PIC)"));
        assert!(!mentions_pic(b"EPIC PICTURE _PIC PIC_ __PIC__ pic"));
    }

    #[test]
    fn headers_in_other_places() {
        let args = ["-Ia", "-I", "b", "-isystem", "c", "-isystemd", "-O2", "-DI"].map(OsString::from);
        assert_eq!(folders(&args), ["a", "b", "c", "d"].map(PathBuf::from));
        let text = "#if __has_include(<a/b.h>) || __has_include_next ( \"c.h\" )\n#ifdef __has_include\n#if __has_include(X)";
        assert_eq!(asked_for(text).collect::<Vec<_>>(), ["a/b.h", "c.h"]);
        assert!(asks_with_macro(text) && !asks_with_macro("#if defined(__has_include) && __has_include(<a.h>)\n# if __has_include_next (\"b.h\")"));
    }

    #[test]
    fn rules() {
        assert_eq!(files_read("a.o: a.c b.h \\\n c.h\n").unwrap(), ["a.c", "b.h", "c.h"]);
        assert!(files_read("a.o: a\\ b.c\n").is_none());
    }
}
