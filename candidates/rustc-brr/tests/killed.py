#!/usr/bin/env python3
"""Does the wrapper keep a result that no longer fits? killed.py WRAPPER
Only Cargo is killed while rustc compiles b, so rustc lives on. The next Cargo compiles a changed a, which b had read before that. When the first rustc
is done with b, that must not count as made from the new a. The same for a program: a newer rustc has to wait until the older one is done, or that would change what
is linked again later. And a source that is saved while rustc runs, or replaced as by cp -p: the result is not made from what is in it now. A small script stands in for rustc, so that the order is always the same."""
import os, pathlib, subprocess, sys, tempfile, time
WRAPPER = os.path.abspath(sys.argv[1])
RUSTC = '''#!/usr/bin/env python3
import os, pathlib, struct, sys, time, zlib
a = sys.argv[1:]; name = a[a.index('--crate-name') + 1]; out = pathlib.Path('out'); base = out/f'lib{name}.x'
deps = [x.split('=')[1] for x in a if x.startswith(('a=', 'b='))]; text = pathlib.Path(f'{name}.rs').read_text(); made = '|'.join([text, *(pathlib.Path(d).with_suffix('.rlib').read_text() for d in deps)])
if os.path.exists('slow'):
    os.remove('slow'); pathlib.Path('has-read').touch()
    while not os.path.exists('go-on'): time.sleep(.01)
    if os.path.exists('talk'): print('a message', file=sys.stderr, flush=True); time.sleep(.3)
if text == 'crash': os.kill(os.getpid(), 11)
if 'bin' in a:  # a program uses nothing of its libraries that can change, and its linker is a script that is found in PATH
    link = pathlib.Path(next(x for x in a if x.startswith('-Zkeep-link=')).split('=')[1]); link.mkdir(parents=True, exist_ok=True); (link/'x.o').write_text(text); (out/name).write_text(made)
    command = ['linker', str(link/'x.o'), str(pathlib.Path(deps[0]).with_suffix('.rlib')), str(out/name)]; (link/'command').write_text(''.join(w + '\\0' for w in command))
put = lambda kind, b: base.with_suffix(kind).write_bytes(b)
put('.items', struct.pack('<QQQQ', zlib.crc32(made.encode()), 1, 0, zlib.crc32(made.encode()))); put('.rmeta', b'rust\\0\\0\\0\\x0b' + b'\\0' * 16 + name.encode().ljust(16, b'\\0')); put('.rlib', made.encode()); [os.link(base.with_suffix('.rlib'), x.split('=')[1]) for x in a if x.startswith('-Zkeep-library=')]; put('.symbols', b'')
put('.used', ''.join(f'{i:016x} 1 {d}\\n' for i, d in enumerate(deps)).encode() + (b'' if deps else b'0 0 out/none.rlib\\n') + b'\\n' + struct.pack('<Q', 0) * len(deps)); (out/f'{name}.d').write_text(f'{base}: {name}.rs\\n\\n{name}.rs:\\n')
if 'bin' in a: base.with_suffix('.used').write_bytes(f'{0:016x} 0 {deps[0]}\\n\\n'.encode())
'''
CARGO = 'import subprocess, sys; p = subprocess.Popen(sys.argv[1:], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE); print(p.pid, flush=True); e = p.stderr.read(); sys.stderr.buffer.write(e); sys.exit(p.wait() != 0)'
def until(what):
    end = time.time() + 20
    while not what(): assert time.time() < end, 'the test hangs'; time.sleep(.01)
bad = 0
def expect(what, got, want):
    global bad
    if got != want: bad += 1; print(f'WRONG {what}: {got!r} instead of {want!r}')
cases = ('nobody is killed', 'killed, rustc says nothing more', 'killed, rustc has a message', 'killed, a program', 'saved while rustc runs', 'replaced by an old file while rustc runs')
for case in cases:
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        d = pathlib.Path(d); [(d/x).mkdir() for x in ('out', 'bin', 'lib', 'one', 'two')]; (d/'lib/librustc_driver-x.so').touch(); (d/'out/none.rlib').touch(); r = d/'bin/rustc'; r.write_text(RUSTC); r.chmod(0o755)
        for x in ('one', 'two'): (d/x/'linker').write_text(f'#!/bin/sh\n{{ cat "$1"; printf "|"; cat "$2"; printf "|{x}"; }} > "$3"\n'); (d/x/'linker').chmod(0o755)
        tools = 'one'
        def start(name, *deps):
            for f in (f'out/lib{name}.rlib', f'out/{name}'): (d/f).unlink(missing_ok=True)
            time.sleep(.02)
            return subprocess.Popen([sys.executable, '-c', CARGO, WRAPPER, str(r), '--crate-name', name, f'{name}.rs', *(('--crate-type', 'bin', '-Zinterface-hash') if name == 'app' else ('--crate-type', 'lib')), '--error-format=json', '--emit=dep-info,metadata,link', '--out-dir', 'out', *(x for n in deps for x in ('--extern', f'{n}=out/lib{n}.rmeta'))],
                cwd=d, env={**os.environ, 'PATH': f'{d/tools}:{os.environ["PATH"]}', 'BRR_LOG': str(d/'log')}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)  # without a terminal, where the wrapper would say that it waits
        def run(name, *deps): p = start(name, *deps); e = p.communicate()[1]; return p.returncode, e, (d/'log').read_text().split('\n')[-2].split()[0]
        def ended(pid):
            try: return open(f'/proc/{pid}/stat').read().rsplit(')', 1)[1].split()[0] == 'Z'
            except (FileNotFoundError, ProcessLookupError): return True
        def gone(pid): until(lambda: ended(pid))
        (d/'a.rs').write_text('a1'); (d/'b.rs').write_text('b'); expect(case, run('a')[0], 0)
        if case == cases[3]:
            app = lambda text: (d/'app.rs').write_text(text); made = lambda: (d/'out/app').read_text()
            app('v1'); expect(case, run('app', 'a')[2], 'compiled'); (d/'a.rs').write_text('a2'); run('a'); expect(case, (run('app', 'a')[2], made()), ('same', 'v1|a2|one'))
            tools = 'two'; (d/'a.rs').write_text('a2b'); run('a'); expect(case + ', another linker in PATH', (run('app', 'a')[2], made()), ('same', 'v1|a2b|two'))
            app('v2'); (d/'slow').touch(); p = start('app', 'a'); until((d/'has-read').exists); wrapper = int(p.stdout.readline()); p.kill(); p.communicate()
            app('v3'); p = start('app', 'a'); time.sleep(1.5); expect(case + ', the next one waits', p.poll(), None); expect(case + ', nothing is written yet', (d/'out/app').exists(), False); (d/'go-on').touch(); gone(wrapper)
            expect(case + ', and says so', p.communicate(timeout=20)[1].count('waits until an older compiler'), 1); expect(case, ((d/'log').read_text().split('\n')[-2].split()[0], made()), ('compiled', 'v3|a2b'))
            for a in ('a3', 'a4'): (d/'a.rs').write_text(a); run('a'); expect(case + ', after an edit in the library', (run('app', 'a')[2], made()), ('same', f'v3|{a}|two'))
            continue
        (d/'slow').touch(); p = start('b', 'a'); until((d/'has-read').exists)
        if case in cases[4:]:
            was = (d/'b.rs').stat().st_mtime_ns; time.sleep(.02); (d/'b.rs').write_text('B'); os.utime(d/'b.rs', ns=(was, was)) if case == cases[5] else None; (d/'go-on').touch(); p.communicate(); expect(case, run('b', 'a')[2], 'compiled'); expect(case, (d/'out/libb.rlib').read_text(), 'B|a1'); expect(case + ', once more', run('b', 'a')[2], 'same'); continue
        if case == cases[0]: (d/'go-on').touch(); p.communicate(); expect(case, run('b', 'a')[2], 'same')
        else:
            wrapper = int(p.stdout.readline()); p.kill(); p.communicate(); (d/'a.rs').write_text('a2'); expect(case, run('a')[0], 0)
            if case == cases[2]: (d/'talk').touch()
            (d/'go-on').touch(); gone(wrapper); expect(case + ', library of the first rustc', (d/'out/libb.rlib').exists(), case == cases[1]); expect(case, run('b', 'a')[2], 'compiled'); expect(case, (d/'out/libb.rlib').read_text(), 'b|a2')
            expect(case + ', once more', run('b', 'a')[2], 'same')
        (d/'b.rs').write_text('crash'); code, e, _ = run('b', 'a'); expect('rustc crashes', (code, 'signal 11' in e), (1, True))
print(f'{len(cases)} cases, {bad} wrong'); sys.exit(bad > 0)
