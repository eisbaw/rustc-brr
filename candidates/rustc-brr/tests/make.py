#!/usr/bin/env python3
"""make.py OUT: brr as a part of a build with make, which tells it about its job slots through a pipe, or since make 4.4 through a file with a name.
Two builds run at once. In each, a build script starts another make. No more jobs may run than make has slots, besides one for each script, also if Cargo knows from the build before that the scripts take long. Afterwards, make has to have all of its slots, also after builds that fail."""
import os, pathlib, shutil, subprocess, sys, tempfile
OUT = pathlib.Path(sys.argv[1]).resolve(); bad = checks = 0
SCRIPT = '''use std::{env, path::Path, process::{Command, exit}};
fn main() { let mut make = Command::new("make"); make.args(["-f", "jobs.mk"]).env("MAKEFLAGS", env::var("CARGO_MAKEFLAGS").unwrap()); assert!(make.status().unwrap().success()); if Path::new("../fails").exists() { exit(1) } }'''
# Each job says when it starts and ends.
JOBS = 'all: {names}\n{names}:\n\t@echo + >> {log}; sleep {rest}; echo - >> {log}\n'
CODE = ''.join(f'pub fn s{i}(x: u32) -> String {{ let v: Vec<u32> = (0..x).map(|y| y * {i}).collect(); format!("{{v:?}} {{x}}") }}\n' for i in range(500))
def most(log):
    """how many jobs ran at once, and how many in all"""
    now = top = count = 0
    for sign in log.read_text().split(): now += 1 if sign == '+' else -1; top = max(top, now); count += sign == '+'
    return top, count
styles = ['pipe', 'fifo'] if '--jobserver-style' in subprocess.run(['make', '--help'], capture_output=True, text=True).stdout else ['']
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    d = pathlib.Path(tmp); jobs = ' '.join(f'j{i}' for i in range(12))
    for p in ('p0', 'p1'):
        (d/p/'src').mkdir(parents=True); (d/p/'src/lib.rs').write_text(CODE); (d/p/'build.rs').write_text(SCRIPT)
        (d/p/'Cargo.toml').write_text(f'[package]\nname = "{p}"\nversion = "0.1.0"\nedition = "2021"\n[workspace]\n')
    (d/'Makefile').write_text(f'last: p0 p1\n\t+@$(MAKE) -f last.mk\np0 p1:\n\t+@cd $@ && {OUT}/brr build --offline || [ -e ../fails ]\n.PHONY: last p0 p1\n'); (d/'last.mk').write_text(JOBS.format(names=jobs, log=d/'last', rest=.1))
    env = {k: v for k, v in os.environ.items() if k not in ('MAKEFLAGS', 'CARGO_MAKEFLAGS')}
    def build(slots, style):
        [(d/f).write_text('') for f in ('scripts', 'last')]; [shutil.rmtree(d/p/'target', ignore_errors=True) for p in ('p0', 'p1')]
        c = subprocess.run(['make', f'-j{slots}', *([f'--jobserver-style={style}'] if style else [])], cwd=d, env=env | {'CARGO_HOME': str(d/'home')}, capture_output=True, text=True, timeout=120)
        return c.returncode, c.stdout + c.stderr
    for style in styles:
        for slots in 2, 4, 6:
            for case in 'new', 'fails', 'long':
                (d/'fails').touch() if case == 'fails' else (d/'fails').unlink(missing_ok=True); shutil.rmtree(d/'home', ignore_errors=True)
                for p in 'p0', 'p1': (d/p/'jobs.mk').write_text(JOBS.format(names=jobs, log=d/'scripts', rest=.5 if case == 'long' else .1))
                if case == 'long': build(slots, style)  # Cargo gives a script that took a second its slots at once, but not below make
                code, said = build(slots, style); a, b = most(d/'scripts'), most(d/'last'); checks += 1
                if not (code == 0 and a[1] == 24 and 2 <= a[0] <= slots + 2 and b == (slots, 12) and 'jobserver' not in said and 'INTERNAL' not in said and said.count('custom build command') == 2 * (case == 'fails')):
                    bad += 1; print(f'WRONG make -j{slots} {style}, scripts: {case}: {a} in the scripts, {b} afterwards\n{said[-1500:]}')
print(f'job slots of make ({" and ".join(styles) or "pipe"}): {checks} checks, {bad} wrong'); sys.exit(bad > 0)
