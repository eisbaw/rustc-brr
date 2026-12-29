#!/usr/bin/env python3
"""mirlints.py RUSTC [OTHER]: the compiler leaves out lints on MIR where nobody would see them. Are they still there where somebody does? Each lint has code that triggers it. It has to
be reported in a crate of one's own, with --cap-lints warn, if an attribute asks for it, and with --force-warn in any crate; and never with --cap-lints allow. With OTHER, the messages of another rustc have to be the same."""
import json, os, pathlib, subprocess, sys, tempfile
RUSTC, *OTHER = map(os.path.abspath, sys.argv[1:]); FLAGS = [f for f in os.environ.get('FLAGS', '').split() if not f.startswith('-Clink-arg')]
CODE = {'unconditional_recursion': 'pub fn f(x: u32) -> u32 { f(x + 1) }', 'const_item_mutation': 'const A: [u32; 2] = [1, 2]; pub fn f() { A[0] = 3; }',
    'function_item_references': 'fn g() {} pub fn f() { println!("{:p}", &g); }', 'arithmetic_overflow': 'pub fn f() -> u8 { let x = 255u8; x + 1 }', 'unconditional_panic': 'pub fn f() -> u8 { let a = [1u8, 2]; a[5] }',
    'unused_assignments': 'pub fn f() -> u32 { let mut x = 1; x = 2; x }', 'unused_variables': 'pub fn f() { let x = 1; }'}
MODES = {'own': ([], True), 'cap warn': (['--cap-lints', 'warn'], True), 'cap allow': (['--cap-lints', 'allow'], False), 'forced': (['--cap-lints', 'allow', '--force-warn', '?'], True), 'allowed': (['-A', '?'], False), 'denied': (['-D', '?'], True),
    'allowed, but not in the code': (['-A', '?'], True), 'cap allow, denied in the code': (['--cap-lints', 'allow'], False)}
bad = n = 0
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    def lints(rustc, args, flags):
        p = subprocess.run([rustc, 'm.rs', '--crate-type=lib', '--edition=2024', '--emit=metadata,link', '--error-format=json', *args, *flags], cwd=d, env={**os.environ, 'RUSTC_BOOTSTRAP': '1'}, capture_output=True, text=True)
        m = [json.loads(l) for l in p.stderr.splitlines() if l.startswith('{')]; return sorted((x['code']['code'], x['level'], x['rendered']) for x in m if x.get('code')), p.returncode
    for lint, code in CODE.items():
        for name, (args, seen) in MODES.items():
            (pathlib.Path(d)/'m.rs').write_text((f'#![deny({lint})]\n' if 'in the code' in name else '') + code + '\n')
            args = [lint if a == '?' else a for a in args]; got, exit = lints(RUSTC, args, FLAGS); n += 1; there = any(c == lint for c, _, _ in got)
            if there != seen: bad += 1; print(f'WRONG {lint}, {name}: reported {there}, exit code {exit}, all: {[c for c, _, _ in got]}')
            for other in OTHER:
                want = lints(other, args, [])
                if want != (got, exit): bad += 1; print(f'WRONG {lint}, {name}: {(got, exit)}, the other compiler says {want}')
print(f'lints on MIR: {n} compilations, {bad} wrong'); sys.exit(bool(bad))
