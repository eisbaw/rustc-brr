"""ui.py NAME COMPILER SUITE [--backend B] [FLAGS...]: rustc's own tests with a compiler. Writes NAME.SUITE.failed; stops when a timed series starts."""
import os, re, shlex, subprocess, sys, time
U = os.path.expanduser('~/topics/brr/ui'); name, comp, suite, *flags = sys.argv[1:]; backend = None
if flags[:1] == ['--backend']: backend = flags[1]; flags = flags[2:]
line = [l for l in open(f'{U}/first.log') if '--src-test-suite-root' in l and l.startswith('running: ')][-1]
words = shlex.split(re.sub(r' \(failure_mode=.*', '', line[9:].strip())); i = next(n for n, w in enumerate(words) if w.endswith('/compiletest'))
env = {**os.environ, **dict(w.split('=', 1) for w in words[1:i] if '=' in w and not w.startswith('-')), 'RUSTC': f'{comp}/bin/rustc'}; env.pop('CARGO', None)
args = []; it = iter(words[i:])
lib = f'{comp}/lib/rustlib/aarch64-unknown-linux-gnu/lib'
new = {'--compile-lib-path': f'{comp}/lib', '--run-lib-path': lib, '--rustc-path': f'{comp}/bin/rustc', '--sysroot-base': comp, '--suite': suite, '--mode': suite, '--src-test-suite-root': f'{U}/rustc/tests/{suite}', '--build-test-suite-root': f'{U}/build/out/{name}/{suite}'}
for w in it:
    if w in new: args += [w, new[w]]; next(it)
    elif w in ('borrowck', '--verbose', '--verbose-run-make-subprocess-output'): pass
    else: args.append(w)
for f in flags: args += ['--target-rustcflags', f, '--host-rustcflags', f]
if backend: args += ['--override-codegen-backend', backend]
os.makedirs(f'{U}/build/out/{name}/{suite}', exist_ok=True); log = f'{U}/{name}.{suite}.log'
with open(log, 'w') as f: p = subprocess.Popen(['nice', '-n', '19', *args], cwd=f'{U}/rustc', env=env, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
t = time.time()
while p.poll() is None:
    time.sleep(1)
    if subprocess.run(['pgrep', '-f', '^python3 bench.py run'], stdout=subprocess.DEVNULL).returncode == 0: os.killpg(p.pid, 9); sys.exit('stopped: a timed series runs')
    if time.time() - t > 1500: os.killpg(p.pid, 9); sys.exit('stopped: too long')
import json
ev = [json.loads(l) for l in open(log, errors='replace') if l.startswith('{"')]; bad = {e['name']: e.get('stdout', '') for e in ev if e['type'] == 'test' and e['event'] == 'failed'}
json.dump(bad, open(f'{U}/{name}.{suite}.json', 'w')); end = [e for e in ev if e['type'] == 'suite' and 'passed' in e]
print(name, suite, f'{time.time() - t:.0f} s', *[f"{e['passed']} passed, {e['failed']} failed" for e in end] or [open(log, errors='replace').read()[-1500:]])
