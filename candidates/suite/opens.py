#!/usr/bin/env python3
"""opens.py PROJECT CRATE [ROUNDS]: when does rustc open the files of CRATE, its libraries and its procedural macros, in an edit inside a function? With strace, which makes each of these calls slower."""
import os, sys
if sys.argv[0].endswith('/bin/rustc'):
    here = os.path.dirname(sys.argv[0]); real, crate, out = open(here + '/real').read().split('\n')[:3]; a = sys.argv[1:]
    if '--crate-name' in a and a[a.index('--crate-name') + 1] == crate and 'bin' not in a: os.execvp('strace', ['strace', '-f', '--seccomp-bpf', '-ttt', '-e', 'trace=openat,execve', '-o', out, real, *a])
    os.execv(real, [real, *a])
import pathlib, re, shutil, bench
p, crate, *n = sys.argv[1:]; D = bench.B/'tmp/opens'; shutil.rmtree(D, ignore_errors=True); (D/'bin').mkdir(parents=True); env, args = bench.SETUPS['rustc-brr']; brr = pathlib.Path(env['BENCH_CARGO']).resolve().parent; real = brr/'rustc/bin/rustc'
shutil.copy(__file__, D/'bin/rustc'); (D/'bin/rustc').chmod(0o755); (D/'lib').symlink_to(real.parent.parent/'lib'); (D/'bin/real').write_text(f'{real}\n{crate}\n{D}/out\n'); (D/'rustc').symlink_to(D); shutil.copy(brr/'brr', D/'brr'); (D/'cargo').symlink_to(brr/'cargo'); shutil.copy(brr/'wrapper', D/'wrapper')
bench.SETUPS['opens'] = ({**env, 'BENCH_CARGO': str(D/'brr'), 'RUSTC': str(D/'bin/rustc')}, args); t = bench.Tree(p, 'opens'); t.do('clean'); t.do('first')
for i in range(int(n[0]) if n else 3):
    t.do('body'); L = [l.split(None, 2) for l in open(D/'out')]; ev = [(float(x[1]), x[2]) for x in L if len(x) == 3]; z = ev[0][0]
    ok = [(w - z, re.search(r'"([^"]+)"', c)[1]) for w, c in ev if 'openat' in c and '= -1' not in c and '"' in c]; r = [(w, f) for w, f in ok if f.endswith('.rs') and '/build/' not in f]; so = [(w, f) for w, f in ok if re.search(r'lib\w+-[0-9a-f]+\.so$', f)]; lib = [(w, f) for w, f in ok if f.endswith(('.rmeta', '.rlib'))]
    print(p, crate, 'round', i, *(f'| {k}: {len(x)} from {x[0][0]:.3f} to {x[-1][0]:.3f}' for k, x in (('files', r), ('macro libraries', so), ('libraries', lib)) if x), '| end', f'{ev[-1][0] - z:.3f}')
    for k, x in (('files', r), ('macro libraries', so), ('libraries', lib)):
        c = []
        for w, f in x:
            if c and w - c[-1][1] < 0.02: c[-1][1] = w; c[-1][2] += 1
            else: c.append([w, w, 1, os.path.basename(f)])
        print('  ', k + ':', *(f'{n}x {a:.3f}-{b:.3f} ({f[:28]})' for a, b, n, f in c[:7]))
