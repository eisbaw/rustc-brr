#!/usr/bin/env python3
"""ccompiler.py OUT: the front end for C compilers (cc.rs), as a build script sees it through brr. A cc in PATH that writes down each call shows which commands really run.
Its flags must be used and equal compilations done once; and whatever could go wrong with that has to run as the build script wrote it."""
import os, pathlib, shutil, subprocess, sys, tempfile
OUT = pathlib.Path(sys.argv[1]).resolve(); REAL = shutil.which('cc'); bad = checks = 0
SCRIPT = '''use std::{env, fs, process::{Command, exit}, thread};
fn main() {
    let (out, dir) = (env::var("OUT_DIR").unwrap(), env::var("CARGO_MANIFEST_DIR").unwrap());
    let target = env::var("TARGET").unwrap();
    // as the crate cc looks for it
    let find = || [format!("CC_{target}"), format!("CC_{}", target.replace('-', "_")), "HOST_CC".into(), "CC".into()].iter().find_map(|n| env::var(n).ok()).unwrap_or("cc".into());
    let mut cc = find();
    let run = |cc: &str, line: &str| Command::new(cc.split(' ').next().unwrap()).args(cc.split(' ').skip(1)).args(line.split(' ')).current_dir(&out).output().unwrap();
    let mut written = false;
    for line in fs::read_to_string(dir.clone() + "/steps").unwrap().lines() {
        let (what, rest) = line.split_once(' ').unwrap();
        // The kernel gives files their times in steps. A file that is as new as the compilation is not trusted, and compiled again.
        if what != "write" && written { thread::sleep(std::time::Duration::from_millis(20)); written = false }
        match what {
            "write" => { let (file, text) = rest.split_once(' ').unwrap(); let f = format!("{out}/{file}"); fs::create_dir_all(std::path::Path::new(&f).parent().unwrap()).unwrap(); fs::write(f, text.replace("\\\\n", "\\n")).unwrap(); written = true }
            "cc" => { let o = run(&cc, rest); println!("result {} {} | {rest}", o.status.code().unwrap(), o.stderr.len()) }
            "together" => thread::scope(|s| for i in 0..4 { let line = rest.replace('%', &i.to_string()); let cc = &cc; s.spawn(move || if !run(cc, &line).status.success() { exit(3) }); }),
            // another build with the same Cargo
            "cargo" => { let o = Command::new(env::var("CARGO").unwrap()).args(["build", "--offline", "--manifest-path", &format!("{dir}/inner/Cargo.toml"), "--target-dir", &format!("{out}/inner")]).args(rest.split_whitespace()).output().unwrap(); assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr)) }
            // chooses a compiler by itself
            "set" => { let (name, value) = rest.split_once(' ').unwrap(); let value = value.replace('@', &cc); unsafe { env::set_var(name.replace("-HOST", &format!("_{target}")).replace("_HOST", &format!("_{}", target.replace('-', "_"))), value) }; cc = find() }
            // as a shell does with a variable that has such a name
            "shell" => { unsafe { env::remove_var(rest.replace("HOST", &target)) }; cc = find() }
            // as make and configure do; $F stands for the command that was found, and is no variable
            "sh" => { let o = Command::new("sh").arg("-ec").arg(rest.replace("$F", &cc)).current_dir(&out).output().unwrap(); println!("result {} {} | {rest}", o.status.code().unwrap(), o.stderr.len()) }
            "asks" => println!("cargo::rerun-if-env-changed={}", rest.replace("HOST", &env::var("HOST").unwrap())),
            _ => exit(4),
        }
    }
}'''
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    d = pathlib.Path(tmp); (d/'bin').mkdir(); log = d/'log'
    for name in ('cc', 'mycc'): f = d/'bin'/name; f.write_text(f'#!/bin/sh\necho "{name} $*" >> {log}\nexec {REAL} "$@"\n'); f.chmod(0o755)
    def build(steps, env={}, args=()):
        """Builds a new package; gives the calls of the compiler for *.c files, what the script saw, and its folder."""
        p = d/'p'; shutil.rmtree(p, ignore_errors=True); (p/'src').mkdir(parents=True); (p/'src/lib.rs').write_text(''); (p/'build.rs').write_text(SCRIPT); (p/'steps').write_text('\n'.join(steps) + '\n')
        (p/'Cargo.toml').write_text('[package]\nname = "p"\nversion = "0.1.0"\nedition = "2024"\n[workspace]\n'); return again(p, env, args)
    def again(p, env={}, args=()):
        log.write_text(''); e = {k: v for k, v in os.environ.items() if not k.startswith(('CC', 'HOST_CC', 'TARGET_CC', 'BRR_', 'CARGO_PROFILE'))}
        c = subprocess.Popen([OUT/'brr', 'build', '--offline', '-vv', *args], cwd=p, env={**e, 'PATH': f'{d}/bin:' + e['PATH'], **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try: said, errors = c.communicate(timeout=20)
        except subprocess.TimeoutExpired: os.killpg(c.pid, 9); c.wait(); said, errors = '', 'it hangs'
        if c.returncode: check('a build', False, errors[-600:]); return [], [], None
        out = [f.parent for f in p.glob('target/**/out/*.c')]; return [l for l in log.read_text().splitlines() if '.c' in l and ' -c ' in l], [l.split('result ', 1)[1] for l in (said + errors).splitlines() if 'result ' in l], out[0] if out else None
    def check(name, good, *seen):
        global bad, checks; checks += 1
        if not good: bad += 1; print(f'WRONG {name}:', *seen, sep='\n    ')
    same = lambda o, a, b: o and (o/a).read_bytes() == (o/b).read_bytes()
    plain, one = 'write a.c int f(int x) { return x + 1; }', 'cc -O0 -g3 -fPIC -c -o a.o a.c'; two = one.replace('-c -o a.o', '-DPIC -c -o b.o')
    calls, seen, o = build([plain, one, two]); check('an equal compilation runs once, with better flags', len(calls) == 1 and '-g1' in calls[0] and '-Og' not in calls[0] and same(o, 'a.o', 'b.o') and all(s.startswith('0 0') for s in seen), calls, seen)
    def inlined(n, word='inline __attribute__((always_inline))'): return ['write i/a.h ' + ('' if ' ' in word else f'#define {word} inline __attribute__((always_inline))\\n') + ''.join(f'static {word} int g{i}(int x) {{ return x + {i}; }}\\n' for i in range(n)), 'write a.c #include "a.h"\\nint f(int x) { return x; }', one.replace('-c', '-Ii -c')]
    calls, _, _ = again(d/'p'); check('nothing to do', not calls, calls)
    os.utime(d/'p/steps', (2e9, 2e9)); calls, _, _ = again(d/'p'); check('another run of the script uses no old object', len(calls) == 1, calls)
    calls, _, o = build(['write a.c #ifdef PIC\\nint x = 1;\\n#else\\nint x = 2;\\n#endif\\n', one, two]); check('a file that asks for PIC', len(calls) == 2 and not same(o, 'a.o', 'b.o'), calls)
    calls, _, o = build(['write h.h #ifdef PIC\\n#define X 1\\n#else\\n#define X 2\\n#endif\\n', 'write a.c #include "h.h"\\nint x = X;', one, two]); check('a header that asks for PIC', len(calls) == 2 and not same(o, 'a.o', 'b.o'), calls)
    calls, _, o = build(['write h.h int x = 1;', 'write a.c #include "h.h"\\n', one, 'write h.h int x = 23;', two]); check('a header that has changed', len(calls) == 2 and not same(o, 'a.o', 'b.o'), calls)
    # Files from crates.io all have the same time, and cp -p keeps it.
    twins = ['write one.h int x = 1;', 'write two.h int x = 2;', "sh touch -d '2006-07-24 01:21:28Z' one.h two.h", 'write a.c #include "h.h"\\n']
    for how in ('cp -p', 'ln -sfn', 'ln -f', 'cp -p --remove-destination'): calls, _, o = build([*twins, f'sh {how} one.h h.h', one, f'sh {how} two.h h.h', two]); check(f'a header of the same size and time, with {how}', len(calls) == 2 and not same(o, 'a.o', 'b.o'), calls)
    first = [x.replace('-c', '-Ii -Ij -c') for x in (one, two)]; h = 'write a.c #include <s/h.h>\\nint y = 1;'
    for name, before, at, after in (('is found first', ['write j/s/h.h int x = 1;', h], 'i/s/h.h', 'int x = 23;'), ('is beside the file', ['write j/h.h int x = 1;', 'write a.c #include "h.h"\\n'], 'h.h', 'int x = 23;'),
                                    ('a file asks for', ['write a.c #if __has_include("h.h")\\nint x = 23;\\n#endif\\nint y;'], 'j/h.h', '\\n'), ('is not used', ['write j/s/h.h int x = 1;', h], 'j/other.h', 'int x = 23;')):
        calls, _, o = build([*before, 'write i/k.h \\n', first[0], f'write {at} {after}', first[1]]); used = name != 'is not used'; check(f'a new header that {name}', len(calls) == 1 + used and same(o, 'a.o', 'b.o') != used, calls)
    name = '#define N "h.h"\\n#if __has_include(N)\\nint x = 23;\\n#endif\\nint y;'; embed = '#ifdef __has_embed\\n#if __has_embed("h.h")\\nint x = 23;\\n#endif\\n#endif\\nint y;'
    for how, text in (('beside the file', name.replace('(N)', '("h.h")')), ('by a macro', name), ('with __has_embed', embed)): calls, _, o = build([f'write a.c {text}', one, 'write h.h \\n', two]); check(f'a new header that a file asks for {how}', len(calls) == 2 and ('embed' in how or not same(o, 'a.o', 'b.o')), calls)
    for link in ('ln', 'ln -s'): calls, _, o = build([plain, one, 'write k.o keep', f'sh {link} k.o b.o', two]); check(f'an object that replaces another file, made with {link}', len(calls) == 1 and same(o, 'a.o', 'b.o') and (o/'k.o').read_bytes() == b'keep', calls)
    deep = [f'write {a}/{a}.h #pragma once\\n#include "../{b}/{b}.h"\\n#include "../{c}/{c}.h"\\n' for a, b, c in ('xyz', 'yzx', 'zxy')]; calls, _, _ = build([*deep, 'write a.c #include "x/x.h"\\nint v;', one]); check('headers that include each other', len(calls) == 1, calls)
    calls, _, o = build(['write x.bin one', 'write a.c __asm__(".incbin \\"x.bin\\"");', one, 'write x.bin two', two]); check('.incbin', len(calls) == 2 and not same(o, 'a.o', 'b.o'), calls)
    calls, _, o = build([plain, one, one.replace('-c -o a.o', '-DOTHER -c -o b.o')]); check('another macro', len(calls) == 2, calls)
    calls, _, _ = build([plain, one.replace(' -fPIC', ''), two.replace(' -fPIC', '')]); check('without -fPIC', len(calls) == 2, calls)
    for f in ('-fPIE', '-fno-PIC'): calls, _, o = build(['write a.c extern int v; int *f(void) { return &v; }', one.replace('-fPIC', f'-fPIC {f}'), two.replace('-fPIC', f'-fPIC {f}').replace('-DPIC', '-fPIC -DPIC')]); check(f'{f} between two -fPIC', len(calls) == 2, calls)
    calls, _, o = build([plain, one.replace('-c', '-fstack-usage -c'), two.replace('-c', '-fstack-usage -c')]); check('a flag that writes another file', len(calls) == 2 and o and (o/'a.su').exists() and (o/'b.su').exists(), calls)
    calls, _, o = build([plain, 'together -O0 -fPIC -c -o %.o a.c']); check('four at once', len(calls) == 1 and all(same(o, '0.o', f'{i}.o') for i in range(4)), calls)
    for n in (60, 40):  # jemalloc writes ALWAYS_INLINE, and zstd FORCE_INLINE
        for word in (inlined.__defaults__[0], 'ALWAYS_INLINE', 'FORCE_INLINE'): calls, _, _ = build(inlined(n, word)); check(f'{n} functions with {word}', len(calls) == 1 and ('-Og' in calls[0]) == (n == 60), calls)
    s = inlined(60); s[1] += '\\n#ifdef __OPTIMIZE__\\n#error no\\n#endif'; calls, seen, _ = build(s); check('a file that must not be optimized', len(calls) == 2 and '-Og' not in calls[1] and seen[0].startswith('0 0'), calls, seen)
    calls, seen, _ = build(['write a.c #warning loud\\nint x;', one]); check('a warning is seen', '-g1' not in calls[-1] and seen[0].startswith('0 ') and not seen[0].startswith('0 0'), calls, seen)
    calls, seen, _ = build(['write a.c int x', one]); check('an error is seen', '-g1' not in calls[-1] and not seen[0].startswith('0'), calls, seen)
    for f in ('conftest.c', 'CMakeFiles/CMakeScratch/T/a.c'): calls, _, _ = build([f'write {f} int x;', 'write k.c int y;', f'cc -O0 -g3 -fPIC -c -o a.o {f}']); check(f'a check of a configure script: {f}', len(calls) == 1 and '-g1' not in calls[0], calls)
    calls, _, _ = build([plain, one.replace('-O0', '-O2').replace('-g3', '-g1')]); check('flags that are good already', len(calls) == 1 and '-Og' not in calls[0] and calls[0].count(' -g') == 1, calls)
    calls, _, _ = build([plain, one], {'CARGO_PROFILE_DEV_DEBUG': '2'}); check('full debug information, if the profile asks for it', calls[0].count('-g2') == 1, calls)
    host = subprocess.run([OUT/'rustc/bin/rustc', '--print', 'host-tuple'], capture_output=True, text=True).stdout.strip(); mine = str(d/'bin/mycc')
    for name in ('CC', 'HOST_CC', f'CC_{host}', f'CC_{host}'.replace('-', '_')): calls, _, _ = build([plain, one, two], {name: mine, **({'CC': 'cc'} if name != 'CC' else {})}); check(f'{name} from the user', len(calls) == 1 and calls[0].startswith('mycc') and '-g1' in calls[0], calls)
    calls, _, _ = build([plain, one, two], {'CC': 'mycc'}); check('CC without a path', len(calls) == 1 and calls[0].startswith('mycc'), calls)
    for cc in (f'{mine} -std=gnu17', 'mycc -std=gnu17'): calls, _, _ = build([plain, one, two], {'CC': cc}); check(f'CC with an argument: {cc.split("/")[-1]}', len(calls) == 2 and all(c.startswith('mycc -std=gnu17') and '-g1' not in c for c in calls), calls)
    calls, _, _ = build([plain, one, two], {'CC': 'cc'}, ['--config', f'env.CC.value="{mine}"', '--config', 'env.CC.force=true']); check('CC that the settings of Cargo force', len(calls) == 1 and calls[0].startswith('mycc'), calls)
    calls, _, _ = build([plain, one, two], {'CC': mine}, ['--config', 'env.CC="cc"']); check('CC from the user before the settings of Cargo', len(calls) == 1 and calls[0].startswith('mycc'), calls)
    calls, _, _ = build([plain, one, two], args=['--config', f'env.CC="{mine}"']); check('CC from the settings of Cargo', len(calls) == 1 and calls[0].startswith('mycc'), calls)
    asks = ['asks CC_HOST', plain, one]; calls, _, _ = build(asks, {'CC': 'cc'}); some, _, _ = again(d/'p', {'CC': 'cc'}); other, _, _ = again(d/'p', {'CC': mine}); off, _, _ = again(d/'p', {'CC': mine, 'BRR_CC_DIR': ''})
    check('a script that asks for the compiler runs again with another one', len(calls) == 1 and not some and len(other) == 1 and other[0].startswith('mycc') and '-g1' in other[0] and len(off) == 1 and '-g1' not in off[0], calls, some, other, off)
    inner = d/'p/inner'
    def nested(args, env={}, before=()):
        """The script builds another package, whose script compiles the file."""
        build([plain], env); shutil.copytree(d/'p', d/'q', ignore=lambda *_: ['target']); (d/'q/steps').write_text('\n'.join([plain, one, two]) + '\n')
        p = d/'p'; shutil.rmtree(p/'target'); shutil.move(d/'q', inner); (p/'steps').write_text('\n'.join([*before, f'cargo {args}\n'])); return again(p, env)[0]
    calls = nested(''); check('a build script that calls Cargo', len(calls) == 1 and calls[0].startswith('cc ') and '-g1' in calls[0], calls)
    calls = nested('', {'CC': mine}); check('a build script that calls Cargo, with CC', len(calls) == 1 and calls[0].startswith('mycc') and '-g1' in calls[0], calls)
    calls = nested('--release', {'CC': mine}); check('a build script that calls Cargo for a release build', len(calls) == 2 and all(c.startswith('mycc') and '-g3' in c and '-g1' not in c for c in calls), calls)
    # A script that sets another compiler, for itself or for the Cargo that it calls. What the user has set for this machine comes first, as always.
    for name in ('CC', 'HOST_CC', 'CC_HOST'):
        for value in (mine, 'mycc', 'mycc -std=gnu17'):
            calls, _, _ = build([f'set {name} {value}', plain, one, two]); check(f'a script sets {name} to {value.split("/")[-1]}', calls and all(c.startswith('mycc') and ('gnu17' in c) == ('gnu17' in value) for c in calls), calls)
            for args in ('', '--release'): calls = nested(args, {}, [f'set {name} {value}']); check(f'a script sets {name} to {value.split("/")[-1]} for Cargo {args}', calls and all(c.startswith('mycc') and ('gnu17' in c) == ('gnu17' in value) and ('-g1' in c) == (not args and 'gnu17' not in value) for c in calls), calls)
    calls, _, _ = build(['set CC mycc', plain, one, two], {f'CC_{host}': 'cc'}); check('a script sets CC, but the user has chosen one for this machine', calls and all(c.startswith('cc ') for c in calls), calls)
    calls = nested('', {f'CC_{host}': 'cc'}, ['set CC mycc']); check('the same for Cargo', calls and all(c.startswith('cc ') for c in calls), calls)
    calls = nested('', {}, [f'set CC-HOST {mine}', 'set CC cc']); check('a script sets both for Cargo', calls and all(c.startswith('mycc') for c in calls), calls)
    calls, _, _ = build([f'set CC {mine}', plain, one, 'set CC cc', two], {'CC': 'cc'}); check('a script sets CC and takes it back', len(calls) == 2 and calls[0].startswith('mycc') and calls[1].startswith('cc '), calls)
    # A script that found our front end and hands it on, as those for configure do. It stands for the compiler behind it.
    ring = d/'bin/ring'; ring.write_text(f'#!/bin/sh\nexec {OUT}/brr-cc "$@"\n'); ring.chmod(0o755)
    for user in ({}, {'CC': mine}, {f'CC_{host}': mine}):
        real, says = 'mycc' if user else 'cc', f'{list(user)[0]} from the user' if user else 'no CC'
        for lost in ([], ['shell CC_HOST']):
            for name in ('CC', 'HOST_CC'):
                case = f'a script sets {name} to our front end{", in a shell" if lost else ""}, {says}'
                calls, seen, _ = build([f'set {name} @', *lost, plain, one, two], user); check(case, len(calls) == 1 and calls[0].startswith(real + ' ') and '-g1' in calls[0], calls, seen)
                calls, seen, _ = build([f'set {name} @ -DX', *lost, plain, one, two], user); check(case + ' and an argument', len(calls) == 1 and calls[0].startswith(real + ' ') and '-g1' in calls[0] and ('-DX' in calls[0]) == (bool(lost) or 'CC' in user or not user), calls, seen)  # CC_<host> comes before CC, unless a shell has lost it
                for args in ('', '--release'): calls = nested(args, user, [f'set {name} @', *lost]); check(f'{case}, for Cargo {args}', calls and all(c.startswith(real + ' ') and ('-g1' in c) == (not args) for c in calls), calls)
            calls, seen, _ = build([f'set CC {ring}', *lost, plain, one], user); check(f'a script sets CC to a command that calls our front end{", in a shell" if lost else ""}, {says}', calls and all(c.startswith(real + ' ') for c in calls), calls, seen)
    # The same with make, which has a variable for each compiler. A call of one of them has nothing of the others. The ":" keeps the shell there as the one that calls, like make.
    def made(name, variables, call, want, user={}, words=None):
        calls, seen, _ = build([plain, f'sh {variables} sh -c \'{call} -O0 -g3 -fPIC -c -o a.o a.c && :\''], user)
        check(f'make: {name}', len(calls) == 1 and calls[0].startswith(want + ' ') and all(calls[0].split().count(w) == n for w, n in (words or {}).items()) and seen[0].startswith('0 0'), calls, seen)
    both = 'HOST_CC="$F -DHOST_TOOL" CC="$F"'; made('CC, with an argument in HOST_CC', both, '$CC', 'cc', words={'-DHOST_TOOL': 0}); made('HOST_CC, with an argument', both, '$HOST_CC', 'cc', words={'-DHOST_TOOL': 1})
    for user in ({}, {'CC': mine}): real = 'mycc' if user else 'cc'; made(f'an argument comes once, {user and "CC from the user" or "no CC"}', 'CC="$F -DX"', '$CC', real, user, {'-DX': 1})
    other = 'HOSTCC="$F" CC=mycc'; made('a compiler for this machine under another name', other, '$HOSTCC', 'cc'); made('and the one for the other machine', other, '$CC', 'mycc')
    made('an empty CC', 'CC=', '$F', 'cc', {'CC': mine}); made('another HOST', 'HOST=other', '$F', 'mycc', {f'CC_{host}'.replace('-', '_'): mine})
    calls, _, _ = build(['set CC_FOR_BUILD @', 'set CC mycc', plain, one, two]); check('a script keeps our front end for later and sets CC', calls and all(c.startswith('mycc') for c in calls), calls)
    calls, _, _ = build([plain, one, two], {'BRR_CC_DIR': ''}); check('switched off', len(calls) == 2 and '-g1' not in calls[0], calls)
    calls, _, _ = build([plain, one, two], args=['--release']); check('a release build', len(calls) == 2 and '-g1' not in calls[0], calls)
print(f'C compilers of build scripts: {checks} checks, {bad} wrong'); sys.exit(bool(bad))
