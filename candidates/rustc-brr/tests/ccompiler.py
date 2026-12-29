#!/usr/bin/env python3
"""ccompiler.py OUT: the front end for C compilers (cc.rs), as a build script sees it through brr. A cc in PATH that writes down each call shows which commands really run.
Its flags must be used and equal compilations done once; and whatever could go wrong with that has to run as the build script wrote it."""
import os, pathlib, shutil, subprocess, sys, tempfile
OUT = pathlib.Path(sys.argv[1]).resolve(); REAL = shutil.which('cc'); bad = checks = 0
SCRIPT = '''use std::{env, fs, process::{Command, exit}, thread};
fn main() {
    let (out, dir) = (env::var("OUT_DIR").unwrap(), env::var("CARGO_MANIFEST_DIR").unwrap());
    let cc = ["CC_".to_string() + &env::var("TARGET").unwrap(), "CC".into()].iter().find_map(|n| env::var(n).ok()).unwrap_or("cc".into());
    let run = |line: &str| Command::new(cc.split(' ').next().unwrap()).args(cc.split(' ').skip(1)).args(line.split(' ')).current_dir(&out).output().unwrap();
    for line in fs::read_to_string(dir.clone() + "/steps").unwrap().lines() {
        let (what, rest) = line.split_once(' ').unwrap();
        match what {
            "write" => { let (file, text) = rest.split_once(' ').unwrap(); let f = format!("{out}/{file}"); fs::create_dir_all(std::path::Path::new(&f).parent().unwrap()).unwrap(); fs::write(f, text.replace("\\\\n", "\\n")).unwrap() }
            "cc" => { let o = run(rest); println!("result {} {} | {rest}", o.status.code().unwrap(), o.stderr.len()) }
            "together" => thread::scope(|s| for i in 0..4 { let line = rest.replace('%', &i.to_string()); s.spawn(move || if !run(&line).status.success() { exit(3) }); }),
            // another build with the same Cargo
            "cargo" => { let o = Command::new(env::var("CARGO").unwrap()).args(["build", "--offline", "--manifest-path", &format!("{dir}/inner/Cargo.toml"), "--target-dir", &format!("{out}/inner")]).args(rest.split_whitespace()).output().unwrap(); assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr)) }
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
        try: said, errors = c.communicate(timeout=60)
        except subprocess.TimeoutExpired: os.killpg(c.pid, 9); c.wait(); said, errors = '', 'it hangs'
        if c.returncode: check('a build', False, errors[-600:]); return [], [], None
        out = [f.parent for f in p.glob('target/**/out/*.c')]; return [l for l in log.read_text().splitlines() if '.c' in l and ' -c ' in l], [l.split('result ', 1)[1] for l in (said + errors).splitlines() if 'result ' in l], out[0] if out else None
    def check(name, good, *seen):
        global bad, checks; checks += 1
        if not good: bad += 1; print(f'WRONG {name}:', *seen, sep='\n    ')
    same = lambda o, a, b: o and (o/a).read_bytes() == (o/b).read_bytes()
    plain, one = 'write a.c int f(int x) { return x + 1; }', 'cc -O0 -g3 -fPIC -c -o a.o a.c'; two = one.replace('-c -o a.o', '-DPIC -c -o b.o')
    calls, seen, o = build([plain, one, two]); check('an equal compilation runs once, with better flags', len(calls) == 1 and '-g1' in calls[0] and '-Og' not in calls[0] and same(o, 'a.o', 'b.o') and all(s.startswith('0 0') for s in seen), calls, seen)
    def inlined(n): return ['write i/a.h ' + ''.join(f'static inline __attribute__((always_inline)) int g{i}(int x) {{ return x + {i}; }}\\n' for i in range(n)), 'write a.c #include "a.h"\\nint f(int x) { return x; }', one.replace('-c', '-Ii -c')]
    calls, _, _ = again(d/'p'); check('nothing to do', not calls, calls)
    os.utime(d/'p/steps', (2e9, 2e9)); calls, _, _ = again(d/'p'); check('another run of the script uses no old object', len(calls) == 1, calls)
    calls, _, o = build(['write a.c #ifdef PIC\\nint x = 1;\\n#else\\nint x = 2;\\n#endif\\n', one, two]); check('a file that asks for PIC', len(calls) == 2 and not same(o, 'a.o', 'b.o'), calls)
    calls, _, o = build(['write h.h #ifdef PIC\\n#define X 1\\n#else\\n#define X 2\\n#endif\\n', 'write a.c #include "h.h"\\nint x = X;', one, two]); check('a header that asks for PIC', len(calls) == 2 and not same(o, 'a.o', 'b.o'), calls)
    calls, _, o = build(['write h.h int x = 1;', 'write a.c #include "h.h"\\n', one, 'write h.h int x = 23;', two]); check('a header that has changed', len(calls) == 2 and not same(o, 'a.o', 'b.o'), calls)
    calls, _, o = build([plain, one, one.replace('-c -o a.o', '-DOTHER -c -o b.o')]); check('another macro', len(calls) == 2, calls)
    calls, _, _ = build([plain, one.replace(' -fPIC', ''), two.replace(' -fPIC', '')]); check('without -fPIC', len(calls) == 2, calls)
    for f in ('-fPIE', '-fno-PIC'): calls, _, o = build(['write a.c extern int v; int *f(void) { return &v; }', one.replace('-fPIC', f'-fPIC {f}'), two.replace('-fPIC', f'-fPIC {f}').replace('-DPIC', '-fPIC -DPIC')]); check(f'{f} between two -fPIC', len(calls) == 2, calls)
    calls, _, o = build([plain, one.replace('-c', '-fstack-usage -c'), two.replace('-c', '-fstack-usage -c')]); check('a flag that writes another file', len(calls) == 2 and o and (o/'a.su').exists() and (o/'b.su').exists(), calls)
    calls, _, o = build([plain, 'together -O0 -fPIC -c -o %.o a.c']); check('four at once', len(calls) == 1 and all(same(o, '0.o', f'{i}.o') for i in range(4)), calls)
    for n in (12, 3): calls, _, _ = build(inlined(n)); check(f'{n} functions with forced inlining', len(calls) == 1 and ('-Og' in calls[0]) == (n == 12), calls)
    s = inlined(12); s[1] += '\\n#ifdef __OPTIMIZE__\\n#error no\\n#endif'; calls, seen, _ = build(s); check('a file that must not be optimized', len(calls) == 2 and '-Og' not in calls[1] and seen[0].startswith('0 0'), calls, seen)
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
    def nested(args, env={}):
        """The script builds another package, whose script compiles the file."""
        build([plain], env); shutil.copytree(d/'p', d/'q', ignore=lambda *_: ['target']); (d/'q/steps').write_text('\n'.join([plain, one, two]) + '\n')
        p = d/'p'; shutil.rmtree(p/'target'); shutil.move(d/'q', inner); (p/'steps').write_text(f'cargo {args}\n'); return again(p, env)[0]
    calls = nested(''); check('a build script that calls Cargo', len(calls) == 1 and calls[0].startswith('cc ') and '-g1' in calls[0], calls)
    calls = nested('', {'CC': mine}); check('a build script that calls Cargo, with CC', len(calls) == 1 and calls[0].startswith('mycc') and '-g1' in calls[0], calls)
    calls = nested('--release', {'CC': mine}); check('a build script that calls Cargo for a release build', len(calls) == 2 and all(c.startswith('mycc') and '-g3' in c and '-g1' not in c for c in calls), calls)
    calls, _, _ = build([plain, one, two], {'BRR_CC_DIR': ''}); check('switched off', len(calls) == 2 and '-g1' not in calls[0], calls)
    calls, _, _ = build([plain, one, two], args=['--release']); check('a release build', len(calls) == 2 and '-g1' not in calls[0], calls)
print(f'C compilers of build scripts: {checks} checks, {bad} wrong'); sys.exit(bool(bad))
