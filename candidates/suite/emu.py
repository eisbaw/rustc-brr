"""emu.py PROJECT ROUNDS OUT: what do full builds gain if the build script of jemalloc is not held up? Emulated with programs in PATH, without a change in Cargo.
own-slots: its make has 20 job slots of its own, instead of those that it shares with all rustc. own-fast: also, configure runs on the fast cores only. free: jemalloc is there already (upper bound)."""
import os, pathlib, shutil, sys
B = pathlib.Path(os.path.expanduser('~/topics/rustbench')); sys.path.insert(0, str(B)); os.chdir(B); import bench
p, n, out = sys.argv[1:]; base = 'rustc-brr+next'; env, args = bench.SETUPS[base]; d = B/'tmp/emu'; lib = d/p/'libjemalloc_pic.a'
def shim(kind, name, text): f = d/kind/name; f.parent.mkdir(parents=True, exist_ok=True); f.write_text('#!/bin/sh\n' + text); f.chmod(0o755)
own = 'unset MAKEFLAGS MFLAGS CARGO_MAKEFLAGS\nexec /usr/bin/make -j20 "$@"\n'
shim('own-slots', 'make', own); shim('own-fast', 'make', own); shim('own-fast', 'sh', 'case "$1" in */configure) exec taskset -c 5-9,15-19 /bin/sh "$@";; esac\nexec /bin/sh "$@"\n')
if not lib.exists():
    t = bench.Tree(p, base); t.do('clean'); found = list((t.target/'debug/build').glob('tikv-jemalloc-sys*/**/lib/libjemalloc_pic.a')); lib.parent.mkdir(parents=True, exist_ok=True); shutil.copy(found[0], lib); t.leave()
path = lambda k: f'{d/k}:{bench.OFFICIAL}:{B/"mold/bin"}:' + os.environ['PATH']
S = {'own-slots': {'PATH': path('own-slots')}, 'own-fast': {'PATH': path('own-fast')}, 'free': {'JEMALLOC_OVERRIDE': str(lib)}}
new = {'emu-' + k: ({**env, **e}, args) for k, e in S.items()}
sys.argv = ['bench.py', 'run', '--idle', p, ','.join([base, *new]), '-s', 'clean', '-n', n, '-o', out]
main = "if __name__ == '__main__':"; text = (B/'bench.py').read_text(); assert text.count(main) == 1
exec(compile(text.replace(main, f'SETUPS.update({new!r})\n' + main), str(B/'bench.py'), 'exec'), {'__name__': '__main__', '__file__': str(B/'bench.py')})
