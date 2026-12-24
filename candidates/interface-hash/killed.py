#!/usr/bin/env python3
"""Does the wrapper keep a result that no longer fits? killed.py CUTOFF
Only Cargo is killed while rustc compiles b, so rustc lives on. The next Cargo compiles a changed a, which b had read before that. When the first rustc
is done with b, that must not count as made from the new a. A small script stands in for rustc, so that the order is always the same."""
import os, pathlib, subprocess, sys, tempfile, time
CUTOFF = os.path.abspath(sys.argv[1])
RUSTC = '''#!/usr/bin/env python3
import os, pathlib, struct, sys, time, zlib
a = sys.argv[1:]; name = a[a.index('--crate-name') + 1]; out = pathlib.Path('out'); base = out/f'lib{name}.x'
deps = [x.split('=')[1] for x in a if x.startswith(('a=', 'b='))]; text = pathlib.Path(f'{name}.rs').read_text(); made = '|'.join([text, *(pathlib.Path(d).with_suffix('.rlib').read_text() for d in deps)])
if os.path.exists('slow'):
    os.remove('slow'); pathlib.Path('has-read').touch()
    while not os.path.exists('go-on'): time.sleep(.01)
    if os.path.exists('talk'): print('a message', file=sys.stderr, flush=True); time.sleep(.3)
if text == 'crash': os.kill(os.getpid(), 11)
put = lambda kind, b: base.with_suffix(kind).write_bytes(b)
put('.items', struct.pack('<QQQQ', zlib.crc32(made.encode()), 1, 0, zlib.crc32(made.encode()))); put('.rmeta', b'rust\\0\\0\\0\\x0b' + b'\\0' * 16 + name.encode().ljust(16, b'\\0')); put('.rlib', made.encode()); put('.symbols', b'')
put('.used', ''.join(f'{i:016x} 1 {d}\\n' for i, d in enumerate(deps)).encode() + (b'' if deps else b'0 0 out/none.rlib\\n') + b'\\n' + struct.pack('<Q', 0) * len(deps)); (out/f'{name}.d').write_text(f'{base}: {name}.rs\\n\\n{name}.rs:\\n')
'''
CARGO = 'import subprocess, sys; p = subprocess.Popen(sys.argv[1:], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE); print(p.pid, flush=True); e = p.stderr.read(); sys.stderr.buffer.write(e); sys.exit(p.wait() != 0)'
def until(what):
    end = time.time() + 20
    while not what(): assert time.time() < end, 'the test hangs'; time.sleep(.01)
bad = 0
def expect(what, got, want):
    global bad
    if got != want: bad += 1; print(f'WRONG {what}: {got!r} instead of {want!r}')
cases = ('nobody is killed', 'killed, rustc says nothing more', 'killed, rustc has a message')
for case in cases:
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        d = pathlib.Path(d); [(d/x).mkdir() for x in ('out', 'bin', 'lib')]; (d/'lib/librustc_driver-x.so').touch(); (d/'out/none.rlib').touch(); r = d/'bin/rustc'; r.write_text(RUSTC); r.chmod(0o755)
        def start(name, *deps):
            (d/f'out/lib{name}.rlib').unlink(missing_ok=True); time.sleep(.02)
            return subprocess.Popen([sys.executable, '-c', CARGO, CUTOFF, str(r), '--crate-name', name, f'{name}.rs', '--crate-type', 'lib', '--error-format=json', '--emit=dep-info,metadata,link', '--out-dir', 'out', *(x for n in deps for x in ('--extern', f'{n}=out/lib{n}.rmeta'))],
                cwd=d, env={**os.environ, 'CUTOFF_LOG': str(d/'log')}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def run(name, *deps): p = start(name, *deps); e = p.communicate()[1]; return p.returncode, e, (d/'log').read_text().split('\n')[-2].split()[0]
        (d/'a.rs').write_text('a1'); (d/'b.rs').write_text('b'); expect(case, run('a')[0], 0); (d/'slow').touch(); p = start('b', 'a'); until((d/'has-read').exists)
        if case == cases[0]: (d/'go-on').touch(); p.communicate(); expect(case, run('b', 'a')[2], 'same')
        else:
            wrapper = int(p.stdout.readline()); p.kill(); p.communicate(); (d/'a.rs').write_text('a2'); expect(case, run('a')[0], 0)
            if case == cases[2]: (d/'talk').touch()
            alive = lambda: os.path.exists(f'/proc/{wrapper}') and open(f'/proc/{wrapper}/stat').read().rsplit(')', 1)[1].split()[0] != 'Z'
            (d/'go-on').touch(); until(lambda: not alive()); expect(case + ', library of the first rustc', (d/'out/libb.rlib').exists(), case == cases[1]); expect(case, run('b', 'a')[2], 'compiled'); expect(case, (d/'out/libb.rlib').read_text(), 'b|a2')
            expect(case + ', once more', run('b', 'a')[2], 'same')
        (d/'b.rs').write_text('crash'); code, e, _ = run('b', 'a'); expect('rustc crashes', (code, 'signal 11' in e), (1, True))
print(f'{len(cases)} cases, {bad} wrong'); sys.exit(bad > 0)
