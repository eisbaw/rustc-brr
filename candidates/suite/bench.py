#!/usr/bin/env python3
"""The benchmark suite: real projects, fixed scenarios, setups that take turns.

    bench.py run PROJECTS SETUPS [-s SCENARIOS] [-n ROUNDS] [-o FILE] [--idle]     lists are separated by commas
    bench.py show FILE...

Scenarios: clean   cargo build with nothing built
           check   cargo check with nothing built
           first   the first build after "clean" with an edit like "body". It also saves state that later ones use. Only right after "clean"
           body    cargo build after a change in a function body of a library that others use, on the same line
           lines   the same, but the body also gets one more line each time, so everything below it moves
           iface   cargo build after a new public function in that library, which the same body calls
           top     cargo build after a change in a function body of the topmost crate
           save    cargo check after the change of "body", as an editor does when a file is saved
           tests   cargo test --no-run --workspace after the change of "body": all test programs that contain the library
           branch  cargo build after "body" and a new time for every source file: all crates of the project are compiled again at once, as after changing to a branch that touches them all
           touched the same without the edit: as after changing to another branch and back without a build in between
Every edit is new, puts a text into the program, and the harness looks for that text in the result. Times are wall-clock.
Everything is in the directory RUSTBENCH (~/topics/rustbench): src/ has the projects, cargo-home/ their dependencies, 1.100.0/ the official toolchain, mold/
the linker (the program itself: the package mold of nixpkgs is a shell script around it, which takes 20 ms per link), hist/ clones with history for replay.py. setups.py next to this file has the other compilers. tmp/clock is clock.c: cc -O2 clock.c (64-bit Arm).
Edits start from the original file. So that no scenario also takes back what the one before it did, there is a build in between that does not count.
The setups take turns: in N rounds of N setups, each one takes each place once, and if N is even, also comes once after each other one. The rest is random for each project and scenario. Series up to again.jsonl had a random order in each round. The order also depends on the name of FILE, so that rounds added later do not repeat it.
With --idle, each build waits until the GPU is idle, however long that takes. Without it, the setups of a round are compared in the state that the GPU is in.
"""
import argparse, collections, ctypes, json, os, pathlib, random, re, resource, shutil, statistics, subprocess, sys, threading, time
B = pathlib.Path(os.environ.get('RUSTBENCH', pathlib.Path.home()/'topics/rustbench')); SRC, WORK, TARGETS = B/'src', B/'work', B/'targets'
PROJECTS = {  # package, program, (library file, function), (top file, function)
    'ripgrep': ('ripgrep', 'rg', ('crates/ignore/src/walk.rs', 'pub fn build(&self) -> Walk {'), ('crates/core/main.rs', 'fn run(result: crate::flags::ParseResult<HiArgs>) -> anyhow::Result<ExitCode> {')),
    'rust-analyzer': ('rust-analyzer', 'rust-analyzer', ('crates/hir-ty/src/infer.rs', 'pub fn has_type_mismatches(&self) -> bool {'), ('crates/rust-analyzer/src/main_loop.rs', 'pub fn main_loop(config: Config, connection: Connection) -> anyhow::Result<()> {')),
    'ruff': ('ruff', 'ruff', ('crates/ruff_linter/src/message/mod.rs', 'pub fn create_panic_diagnostic(error: &PanicError, path: Option<&Path>) -> Diagnostic {'), ('crates/ruff/src/lib.rs', 'pub fn run(args: Args) -> Result<ExitStatus> {')),
    'uv': ('uv', 'uv', ('crates/uv-resolver/src/python_requirement.rs', 'pub fn from_interpreter(interpreter: &Interpreter) -> Self {'), ('crates/uv/src/bin/uv.rs', 'fn main() -> ExitCode {'))}
ROOM = 25  # GB that have to be free before each build: a full disk stops everybody on the machine. The tests of one project need up to 18 for each setup
OFFICIAL = B/'1.100.0/bin'; J = '-Zunstable-options --jobs-frontend=8'
SETUPS = {  # environment, extra arguments for Cargo
    'stock': ({}, []),
    'mold': ({'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}, []),
    'tuned': ({'RUSTFLAGS': f'-Clink-arg=-fuse-ld=mold {J}', 'RUSTC_BOOTSTRAP': '1', 'CARGO_PROFILE_DEV_DEBUG': 'line-tables-only'}, []),
}
SETUPS['tuned, no incremental'] = ({**SETUPS['tuned'][0], 'CARGO_INCREMENTAL': '0'}, [])
extra = pathlib.Path(__file__).with_name('setups.py')
assert not (m := B/'mold/bin/ld.mold').exists() or m.open('rb').read(2) != b'#!', f'{m} is a script around the linker'
if extra.exists(): exec(extra.read_text())
count = int(time.time()) % 10**8 * 10
ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)  # PR_SET_CHILD_SUBREAPER: mold works in a child that nobody waits for. Such orphans come to this process, see Tree.cargo
def cpu():
    """Seconds of processor time of all processes that have ended below this one."""
    r = resource.getrusage(resource.RUSAGE_CHILDREN); return r.ru_utime + r.ru_stime
def stalled():
    """Seconds in which at least one process waited for the disk, or for memory, since the start of the machine."""
    return [int(re.search(r'some.*total=(\d+)', pathlib.Path('/proc/pressure', w).read_text())[1]) / 1e6 for w in ('io', 'memory')]
VM = 'pgfault pgmajfault thp_fault_alloc thp_fault_fallback compact_stall compact_fail pgscan_direct pgscan_kswapd pgsteal_direct pgsteal_kswapd pgpgin pgpgout'.split()
def kernel():
    """What the kernel has done for memory since the start of the machine: pages, but pgpgin and pgpgout in kB."""
    v = dict(l.split() for l in open('/proc/vmstat')); return [int(v.get(k, 0)) for k in VM]
def files(*paths): return (f for d in paths for f in ([d] if d.is_file() else d.rglob('*')) if f.is_file() and not f.is_symlink())
def warm(*paths):
    """Reads all files below PATHS, so that they are in memory, as for somebody who works with one setup. Without this, a build after those of other setups would measure the disk."""
    for f in files(*paths):
        with open(f, 'rb', buffering=0) as x:
            while x.read(1 << 22): pass
def forget(*paths):
    """Takes all files below PATHS out of memory. If the files of many setups stay there, little memory is free, and compilers that ask for huge pages wait for it."""
    os.sync()  # only what is on the disk can go
    for f in files(*paths):
        try: x = os.open(f, os.O_RDONLY)
        except FileNotFoundError: continue
        os.posix_fadvise(x, 0, 0, os.POSIX_FADV_DONTNEED); os.close(x)
class Tree:
    """A copy of the project for one setup, so that edits and caches of setups never meet."""
    def __init__(s, project, setup):
        s.p, s.setup = project, setup; s.package, s.program, s.lib, s.top = PROJECTS[project]; slug = re.sub(r'\W+', '-', setup); s.dir = WORK/slug/project; s.target = TARGETS/slug/project
        s.dir.parent.mkdir(parents=True, exist_ok=True); subprocess.run(['rsync', '-a', '--delete', '--exclude=/target', f'{SRC/project}/', f'{s.dir}/'], check=True)
        s.state = None  # which edit the library has in s.target: unknown
        e, s.args = SETUPS[setup]; s.env = {**{k: v for k, v in os.environ.items() if not k.startswith(('CARGO', 'RUST', 'BRR_', 'MALLOC_CONF', 'LD_'))}, 'CARGO_HOME': str(B/'cargo-home'), 'PATH': f'{OFFICIAL}:{B/"mold/bin"}:' + os.environ['PATH'], **{k: v.format(target=s.target) for k, v in e.items()}}
        # Asked only here, before `forget`: after it, only `warm` should bring the compiler into memory. One that comes back as it is used takes 10% longer for each start until it is
        # evicted again (place.jsonl). `brr` takes the rustc next to it, whatever RUSTC says. In series up to shorter-ends.jsonl (2026-12-28), setups with "+next", "+prev", "+lto" and so on
        # prepared the rustc of "rustc-brr" instead of their own, which stayed in memory: do not compare those with "rustc-brr".
        own = pathlib.Path(s.env.get('BENCH_CARGO', '')).parent/'rustc/bin/rustc'; rustc = own if 'BENCH_CARGO' in s.env and own.exists() else s.env.get('RUSTC', f'{OFFICIAL}/rustc')
        s.compiler = pathlib.Path(subprocess.run([rustc, '--print', 'sysroot'], capture_output=True, text=True, check=True).stdout.strip(), 'lib').resolve()
        a = pathlib.Path(s.env.get('BENCH_CARGO', f'{OFFICIAL}/cargo')); s.programs = [f.resolve() for f in ([a, a.parent/'cargo', a.parent/'wrapper'] if a.name == 'brr' else [a]) if f.exists()]  # Cargo too starts slower if a linker has just written it
    def cargo(s, what, target):
        if 'BENCH_FORGET' in s.env: pathlib.Path(s.env['CARGO_HOME'], '.unit-times').unlink(missing_ok=True)
        a = s.env.get('BENCH_CARGO', 'cargo'); e = {**s.env, 'CARGO_TARGET_DIR': str(target)}; s.blocks = blocks(); c = cpu(); p = stalled(); m = kernel(); t = time.time(); r = subprocess.Popen([a, what, '--offline', '-q', *(['--no-run', '--workspace'] if what == 'test' else ['-p', s.package, '--bin', s.program]), *s.args], cwd=s.dir, env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace', process_group=0); err = s.end_of(r); w = time.time() - t; s.window = t, t + w; s.stalls = [round(y - x, 2) for x, y in zip(p, stalled())]; s.vm = {k: y - x for k, x, y in zip(VM, m, kernel()) if y > x}
        try:
            while True: os.waitpid(-r.pid, 0)  # without this, the time of the linker is missing, as in all results before 2026-12-26 06:00
        except ChildProcessError: s.cpu = cpu() - c
        assert r.returncode == 0, f'{s.p}, {s.setup}, {what}: ' + err[-3000:]; return w
    def end_of(s, build):
        """What it has written to stderr. A build that hangs is an error, and not a reason to wait all night."""
        try: return build.communicate(timeout=900)[1]
        except subprocess.TimeoutExpired: os.killpg(build.pid, 9); build.wait(); raise SystemExit(f'{s.p}, {s.setup}: hangs, ended after 900 s')
    def inputs(s):
        """What every build from nothing reads: the compiler with its libraries, the project, and the sources of its packages."""
        names = set(re.findall(r'name = "([^"]+)"\nversion = "([^"]+)"\nsource = "registry', (s.dir/'Cargo.lock').read_text()))
        return [s.compiler, s.dir, *(d for r in (B/'cargo-home/registry/src').iterdir() for n, v in names if (d := r/f'{n}-{v}').is_dir()), *s.programs]
    def elsewhere(s, begin=True):
        """BENCH_STATE is a folder that gets the state for later edits instead of target/debug/incremental. Only for the scenario "clean": it is gone after the build."""
        if (m := s.env.get('BENCH_STATE')) is None: return
        shutil.rmtree(m, ignore_errors=True)
        if begin: pathlib.Path(m).mkdir(parents=True); (s.target/'debug').mkdir(parents=True); (s.target/'debug/incremental').symlink_to(m)
    def leave(s): s.elsewhere(False); forget(s.compiler, *s.programs, *(d for d in s.target.parent.glob(s.target.name + '*')))
    def edit(s, where, public, lines=False):
        global count
        count += 1; f, fn = where; p = s.dir/f; t = (SRC/s.p/f).read_text(); assert t.count(fn) == 1, (s.p, f, t.count(fn)); mark = f'bench-probe-{count}'
        body = f'std::hint::black_box(bench_probe_{count}(1));' if public else f'std::hint::black_box("{mark}");'
        t = t.replace(fn, f'{fn}\n {body}' + '\n' * (count % 1000 if lines else 0)); t += f'\n/// Added by the benchmark.\npub fn bench_probe_{count}(x: usize) -> usize {{ x + std::hint::black_box("{mark}").len() }}\n' if public else ''
        p.write_text(t); return mark
    def restore(s):
        for f, _ in (s.lib, s.top):
            if (s.dir/f).read_bytes() != (SRC/s.p/f).read_bytes(): (s.dir/f).write_bytes((SRC/s.p/f).read_bytes())  # the same text with a new time would count as a change
    def proven(s, mark=None):
        x = s.target/'debug'/s.program; r = subprocess.run([x, '--version'], capture_output=True, text=True, timeout=60); assert r.returncode == 0 and r.stdout, (s.p, s.setup, r)
        if mark and not s.setup.endswith('+no-link'): assert mark.encode() in x.read_bytes(), f'{s.p}, {s.setup}: the edit {mark} is not in the program'
    def do(s, scenario):
        assert scenario == 'clean' or 'BENCH_STATE' not in s.env, 'BENCH_STATE is only for "clean"'
        if scenario in ('clean', 'check'):
            s.restore(); d = s.target if scenario == 'clean' else s.target.with_name(s.target.name + '-check'); shutil.rmtree(d, ignore_errors=True); s.elsewhere(); warm(*s.inputs()); os.sync(); w = s.cargo('build' if scenario == 'clean' else 'check', d)
            if scenario == 'clean': s.proven(); s.state = 'clean'
            else: shutil.rmtree(d, ignore_errors=True)
            return w
        if scenario == 'save':
            d = s.target.with_name(s.target.name + '-save')
            if not d.exists(): s.restore(); s.cargo('check', d); s.edit(s.lib, False); s.cargo('check', d); os.sync()  # the first edit also saves state for later ones
            warm(*s.inputs(), d); s.edit(s.lib, False); a = time.time(); w = s.cargo('check', d); crate = s.lib[0].split('/')[1].replace('-', '_')
            assert any(f.stat().st_mtime >= a for f in (d/'debug/incremental').glob(f'{crate}-*/s-*')), f'{s.p}, {s.setup}: {crate} was not checked'; return w
        if scenario == 'tests':
            f = s.top[0]; assert not (s.dir/f).exists() or s.state is None or (s.dir/f).read_bytes() == (SRC/s.p/f).read_bytes(), '"tests" needs a series of its own: "top" leaves an edit that the test programs would have, too'
            d = s.target.with_name(s.target.name + '-tests')
            if not d.exists(): s.restore(); s.cargo('test', d); s.edit(s.lib, False); s.cargo('test', d); os.sync()  # the first edit also saves state for later ones
            warm(*s.inputs(), d); mark = s.edit(s.lib, False).encode(); w = s.cargo('test', d)
            texts = [f.read_bytes() for f in files(d/'debug') if os.access(f, os.X_OK) and not f.suffix]; new = sum(x.count(mark) for x in texts)
            assert new and new == sum(x.count(b'bench-probe-') for x in texts), f'{s.p}, {s.setup}: the edit {mark} is in no test program, or one still has an older edit'; return w
        if not (s.target/'debug'/s.program).exists(): s.restore(); s.cargo('build', s.target); s.state = 'clean'
        assert scenario != 'first' or s.state == 'clean', '"first" has to come after "clean"'
        if s.state is None or scenario != 'top' and s.state in {'lines': ('iface',)}.get(scenario, ('iface', 'lines')): s.edit(s.lib, False); s.cargo('build', s.target); os.sync()
        if scenario != 'top': s.state = scenario
        warm(*s.inputs(), s.target)  # whoever edits has just built
        if scenario in ('branch', 'touched'): [os.utime(f) for f in s.dir.rglob('*.rs')]
        if scenario == 'touched': w = s.cargo('build', s.target); s.proven(); return w
        mark = s.edit(s.top if scenario == 'top' else s.lib, scenario == 'iface', scenario == 'lines'); w = s.cargo('build', s.target); s.proven(mark); return w
def blocks():
    """Free blocks of 2 MB. With none of them, a compiler that asks for huge pages is slower, not faster (H-feb392c8)."""
    return sum(int(n) << (i - 9) for l in open('/proc/buddyinfo') for i, n in enumerate(l.split()[4:]) if i >= 9)
def turns(setups, i, seed):
    """The order of SETUPS in round I. N rounds of N setups make a block, a Latin square (of Williams): each setup takes each place once, and if N is even, also comes once after each other one, whose files may still be on their way to the disk. Which setup is which in the square is random."""
    n = len(setups); block, k = divmod(i, n); o = random.Random(f'{seed} {block}').sample(setups, n); return [o[((j + 1) // 2 * (1 if j % 2 else -1) + k) % n] for j in range(n)]
class Gpu:
    """The load of the GPU and the latency of the memory. They share the memory: while the GPU works, a compiler takes about 1.5 times as long."""
    # latency() needs clock.c, compiled to tmp/clock.
    IDLE, SLOW, BUSY = 10, 150, 60  # percent, mean during a measurement; ns after it (idle: about 120); percent
    def __init__(s):
        s.seen = collections.deque(maxlen=20000); s.p = subprocess.Popen(['nvidia-smi', '--query-gpu=utilization.gpu', '--format=csv,noheader,nounits', '-lms', '250'], stdout=subprocess.PIPE, text=True)
        threading.Thread(target=lambda: [s.seen.append((time.time(), float(l))) for l in s.p.stdout], daemon=True).start()
    def latency(s): return int(subprocess.run([B/'tmp/clock', '0', '15', '96'], capture_output=True, text=True).stdout.split()[-2])
    def mean(s, a, b):
        """The mean of the readings from A to the first one after B. A reading describes the time before it, so a run that is shorter than the time between two readings has one, too."""
        while not s.seen or s.seen[-1][0] < b: assert s.p.poll() is None, 'nvidia-smi has ended'; time.sleep(.01)
        x = list(s.seen); end = next(t for t, _ in x if t >= b); return statistics.mean(u for t, u in x if a <= t <= end)
    @staticmethod
    def state(load, slow): return 'idle' if load < Gpu.IDLE and slow <= Gpu.SLOW else 'busy' if load >= Gpu.BUSY else 'between'
    def wait(s, want=None, most=90, span=4):
        """Waits until the machine is in the state WANT, or in any clear state; returns the state."""
        end = time.time() + most
        while True:
            now = s.state(s.mean(time.time() - span, time.time()), s.latency())
            if now == want or (want is None and now != 'between') or time.time() > end: return now
            time.sleep(.25)
    def measured(s, tree, scenario, want, times=6, most=90):
        """Runs until the machine was in the state WANT the whole time, and writes the output of earlier runs to the disk before, not during a run; returns the seconds, the state, the load, the latency after it, and how many runs before did not count."""
        for i in range(times):
            assert (free := shutil.disk_usage(B).free / 1e9) > ROOM, f'only {free:.0f} GB are free'
            os.sync(); s.wait(want, most); w = tree.do(scenario); load = s.mean(*tree.window); slow = s.latency()
            if s.state(load, slow) == want: break
        return w, s.state(load, slow), round(load, 1), slow, i
def show(files):
    """One table for each state of the GPU. x = how many times as fast as the first setup: the median of the ratios within a round."""
    r = collections.defaultdict(dict); setups = []; states = collections.Counter()
    for n, f in enumerate(files):
        for i, l in enumerate(open(f)):
            x = json.loads(l); state = x.get('state') or Gpu.state(x.get('gpu', 0), x.get('latency', 0)); states[state] += 1
            r[state, x['project'], x['scenario'], x['setup']][n, x.get('round', i)] = x['seconds']; setups += [x['setup']] if x['setup'] not in setups else []
    for state in ('idle', 'busy'):
        if not states[state]: continue
        print(f'GPU {state}, {states[state]} measurements\n{"project":15}{"scenario":9}' + ''.join(f'{s[:26]:>30}' for s in setups))
        for p, c in dict.fromkeys(k[1:3] for k in r if k[0] == state):
            b = r.get((state, p, c, setups[0]), {}); line = f'{p:15}{c:9}'
            for s in setups:
                v = r.get((state, p, c, s), {}); both = [b[k] / v[k] for k in v if k in b]
                line += f'{(f"{statistics.median(v.values()):.2f} ({min(v.values()):.2f}-{max(v.values()):.2f})" + (f" {statistics.median(both):4.2f}x{len(both)}" if both else "")) if v else "":>30}'
            print(line)
    if states['between']: print(f'{states["between"]} measurements left out: the GPU was neither idle nor busy')
if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('what', choices=['run', 'show']); a.add_argument('names', nargs='+'); a.add_argument('-s', default='clean,check,first,body,lines,iface,top,save'); a.add_argument('-n', type=int, default=3); a.add_argument('-o'); a.add_argument('--idle', action='store_true', help='wait until the GPU is idle, however long that takes'); o = a.parse_args()
    if o.what == 'show': show(o.names); sys.exit()
    P, S = o.names[0].split(','), o.names[1].split(','); assert o.s == 'clean' or not any('BENCH_STATE' in SETUPS[s][0] for s in S), 'BENCH_STATE is only for "clean"'
    if o.n % len(S): print(f'{o.n} rounds of {len(S)} setups: not all take each place equally often')
    out = pathlib.Path(o.o or B/'results'/time.strftime('%m%d-%H%M%S.jsonl')); out.parent.mkdir(exist_ok=True); trees = {(p, s): Tree(p, s) for p in P for s in S}; forget(TARGETS, *{f for t in trees.values() for f in (t.compiler, *t.programs)})
    gpu = Gpu(); most = float('inf') if o.idle else 90
    for i in range(o.n):
        for p in P:
            for c in o.s.split(','):
                want = gpu.wait('idle', most) if o.idle else gpu.wait(most=5400)  # all setups are compared in the same state
                for s in turns(S, i, f'{out.name} {p} {c}'):
                    w, state, load, slow, again = gpu.measured(trees[p, s], c, want, 1 if c == 'first' else 6, most)  # the first edit after a clean build also saves state for later ones, so it cannot be repeated
                    open(out, 'a').write(json.dumps({'project': p, 'scenario': c, 'setup': s, 'round': i, 'seconds': round(w, 4), 'cpu': round(trees[p, s].cpu, 2), 'stalls': trees[p, s].stalls, 'load': os.getloadavg()[0], 'state': state if state == want else 'between', 'gpu': load, 'latency': slow, 'blocks': trees[p, s].blocks, 'vm': trees[p, s].vm, 'repeated': again, 'at': time.strftime('%F %T')}) + '\n'); print(f'{p} {c} {s}: {w:.2f} s, GPU {state} ({load} %, {slow} ns)' + (f', {again} runs before' if again else ''), flush=True); trees[p, s].leave()
    for t in trees.values(): t.restore()
    gpu.p.kill()
    show([out])
