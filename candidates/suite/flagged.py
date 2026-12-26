#!/usr/bin/env python3
"""flagged.py RUSTC FLAG PROJECTS [SETUP]: are the programs built with and without FLAG identical, in full builds and after edits? Cargo does not see the flag, because it would give
other names to everything. (same.py compares metadata and libraries of one full build.) A script stands in for rustc, so the wrapper does not know the compiler and leaves out no
crate: more is compiled here than in normal use, and the times are not those of normal use.
FLAG can also be what the name of a setup gets, like +early or +quick+early. Then RUSTC is not used, and everything is as in normal use."""
import bench, hashlib, os, pathlib, sys
rustc, flag, projects, setup = (*sys.argv[1:], 'ours+all+meta+exit+complete+path')[:4]; shim = bench.B/'tmp/rustc-flag'
shim.write_text(f'#!/bin/sh\nexec {rustc} "$@" $BENCH_FLAG\n'); shim.chmod(0o755); env, args = bench.SETUPS[setup]; wrong = 0
assert flag.startswith('+') or 'brr' not in setup, 'brr sets its own compiler: use another setup'
def variant(f):
    if flag.startswith('+'): return bench.SETUPS[setup.removesuffix('+path') + f + '+path' * setup.endswith('+path')]
    return {**env, 'RUSTC': str(shim), 'BENCH_FLAG': f}, args
def digest(t): return hashlib.sha256((t.target/'debug'/t.program).read_bytes()).hexdigest()[:16]
for p in projects.split(','):
    r = {}
    for f in ('', flag):
        bench.SETUPS['same-flag'] = variant(f); t = bench.Tree(p, 'same-flag'); bench.count = 5000  # the same edits
        for s in ('clean', 'first', 'body', 'iface', 'branch'): w = t.do(s); r[f, s] = digest(t), round(w, 1), round(t.cpu, 1)
    for s in ('clean', 'first', 'body', 'iface', 'branch'):
        a, b = r['', s], r[flag, s]; wrong += a[0] != b[0]; print('equal    ' if a[0] == b[0] else 'DIFFERENT', p, s, 'without:', *a, ' with:', *b, flush=True)
print(wrong, 'different')
