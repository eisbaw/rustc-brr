#!/usr/bin/env python3
"""memory.py RUSTC [RUNS]: compilers that hand their memory on to one another (BRR_MEMORY) write the same files and messages as without that. With FLAGS from the environment.
Many run at the same time, in pools that are large, full of rubbish, or much too small, and some of them are killed. Afterwards no piece of the pool may be locked. Compilers use only what is in huge pages, and whether the kernel has some is a matter of luck: so most pools here say that they are, whether true or not. Needs a compiler with jemalloc."""
import concurrent.futures, fcntl, hashlib, os, pathlib, random, secrets, signal, struct, subprocess, sys, tempfile, time
RUSTC = os.path.abspath(sys.argv[1]); RUNS = int((sys.argv[2:] or ['150'])[0]); FLAGS = os.environ.get('FLAGS', '').split(); FLAGS = [f for f in FLAGS if not f.startswith('--jobs-frontend')]
HUGE, PIECE, HEAD = 2 << 20, 8 << 20, 56; r = random.Random(1); bad = []
class Pool:
    def __init__(s, pieces, rubbish=False, huge=True):
        s.size = HUGE + pieces * PIECE; s.fd = os.memfd_create('memory'); os.ftruncate(s.fd, s.size); s.token = secrets.token_hex(8); os.pwrite(s.fd, s.token.encode(), 0)
        if huge: os.pwrite(s.fd, b'\1' * (s.size // HUGE), HEAD)
        if rubbish: [os.pwrite(s.fd, b'\xa5' * PIECE, HUGE + i * PIECE) for i in range(pieces)]
        s.path = f'/proc/{os.getpid()}/fd/{s.fd}'; s.env = {'BRR_MEMORY': f'{s.path}:{s.token}'}
    def numbers(s): return dict(zip(('failed', 'turned', 'served', 'other', 'top'), struct.unpack('<5Q', os.pread(s.fd, 40, 16))))
    def free(s):  # as another process sees it: a lock of the whole file must be possible
        return subprocess.run([sys.executable, '-c', f'import fcntl; fcntl.lockf(open("{s.path}", "r+b"), fcntl.LOCK_EX | fcntl.LOCK_NB)'], capture_output=True).returncode == 0
def source(n, errors):
    t = ''.join(f'#[derive(Clone, Debug, PartialEq, Hash)] pub struct S{i}<T> {{ a: Vec<T>, b: Option<Box<S{i}<T>>> }} pub fn f{i}(x: &[u64]) -> Vec<String> {{ let s = S{i} {{ a: x.to_vec(), b: None }}; s.a.iter().map(|v| format!("{{v}} {{s:?}}")).collect() }}\n' for i in range(n))
    return t + 'pub fn e() -> u32 { let unused = 1; "" }\npub fn w() { let x: Vec<Nothing> = vec![]; }\n' * errors
def compile(where, name, env, kill=0):
    o = where/secrets.token_hex(6); o.mkdir(); p = subprocess.Popen([RUSTC, f'{name}.rs', '--crate-type=lib', '--edition=2024', '-Zunstable-options', '--jobs-frontend=8', '--emit=metadata,link', '-Cdebuginfo=line-tables-only', *FLAGS, '--out-dir', str(o)], cwd=where, env={**os.environ, 'RUSTC_BOOTSTRAP': '1', **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if kill:
        time.sleep(kill); p.send_signal(r.choice([signal.SIGKILL, signal.SIGINT])); p.communicate(); return None
    e = p.communicate(timeout=300)[1]; return p.returncode, e, sorted((f.name, hashlib.sha256(f.read_bytes()).hexdigest()) for f in o.iterdir() if f.is_file())
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    d = pathlib.Path(d); names = []; os.environ.pop('BRR_MEMORY', None)
    for i, (n, errors) in enumerate([(1, 0), (20, 0), (20, 1), (150, 0), (150, 1), (600, 0)]): (d/f'c{i}.rs').write_text(source(n, errors)); names.append(f'c{i}')
    want = {n: compile(d, n, {}) for n in names}; again = {n: compile(d, n, {}) for n in names}
    steady = [n for n in names if want[n] == again[n]]; assert len(steady) >= 5, 'the compiler does not write the same twice without the pool either'
    for what, pieces, rubbish, huge in (('real', 512, False, False), ('large', 512, False, True), ('rubbish', 160, True, True), ('small', 20, True, True), ('one piece', 1, False, True)):
        p = Pool(pieces, rubbish, huge); killed = 0
        def one(i):
            n = steady[i % len(steady)]; k = r.random() * .5 + .02 if i % 4 == 3 else 0; got = compile(d, n, p.env, k)
            return k > 0, None if k or got == want[n] else f'{what}: {n} differs: {got[0]} instead of {want[n][0]}, {got[1][-300:]!r}'
        with concurrent.futures.ThreadPoolExecutor(min(12, os.cpu_count() or 4)) as t: res = list(t.map(one, range(RUNS)))
        bad += [x for _, x in res if x]; m = p.numbers()
        if not p.free(): bad.append(f'{what}: a piece is still locked')
        if not m['served'] and huge: bad.append(f'{what}: nobody has used the pool')
        if what in ('small', 'one piece') and m['other'] < 1 << 28: bad.append(f'{what}: the pool never was too small')
        if what == 'large' and m['served'] <= m['top']: bad.append('large: the memory was not used again')
        if m['turned'] and huge: bad.append(f'{what}: pages that are huge were made huge')
        print(f'{what}: {len(res)} compilations, {sum(k for k, _ in res)} killed, {m["served"] >> 20} MB from the pool, {m["other"] >> 20} MB from the kernel, used up to {m["top"] >> 20} of {p.size >> 20} MB, {m["turned"]} pages made huge, {m["failed"]} in vain', flush=True); os.close(p.fd)
    # No huge pages, and the kernel is not asked any more
    p = Pool(8, huge=False); os.pwrite(p.fd, struct.pack('<Q', 1 << 40), 16); got = compile(d, steady[-1], p.env)
    if got != want[steady[-1]] or p.numbers()['served'] or p.numbers()['turned']: bad.append(f'a pool of small pages was used: {p.numbers()}')
    # Something is wrong with the pool: it is left alone
    q = Pool(2); g = os.memfd_create('small'); os.ftruncate(g, 4096); os.mkfifo(d/'pipe'); (d/'text').write_text('no pool' * 9); (d/'short').write_bytes(os.pread(q.fd, 4096, 0)); (d/'locked').write_bytes(b''); os.chmod(d/'locked', 0)
    for v in ('', '7', 'x:y', f'{q.path}:' + '0' * 16, f'{q.path}:', f'{q.path}', f'/proc/{os.getpid()}/fd/{g}:{q.token}', f'/proc/{os.getpid()}/fd/999:{q.token}', *(f'{d}/{n}:{q.token}' for n in ('none', 'pipe', 'text', 'short', 'locked', '.'))):
        if compile(d, steady[1], {'BRR_MEMORY': v}) != want[steady[1]]: bad.append(f'BRR_MEMORY={v}: another result')
    if q.numbers()['served']: bad.append('a pool with another token was used')
print(*bad[:20], sep='\n'); print(f'{5 * RUNS} compilations with a pool, 14 with a wrong one, {len(bad)} wrong'); sys.exit(bool(bad))
