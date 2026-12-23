#!/usr/bin/env python3
"""The benchmark suite: real projects, fixed scenarios, setups that take turns.

    bench.py run PROJECTS SETUPS [-s SCENARIOS] [-n ROUNDS] [-o FILE]     lists are separated by commas
    bench.py show FILE...

Scenarios: clean   cargo build with nothing built
           check   cargo check with nothing built
           body    cargo build after a change in a function body of a library that others use, on the same line
           lines   the same, but the body also gets one more line each time, so everything below it moves
           iface   cargo build after a new public function in that library, which the same body calls
           top     cargo build after a change in a function body of the topmost crate
Every edit is new, puts a text into the program, and the harness looks for that text in the result. Times are wall-clock.
"""
import argparse, collections, json, os, pathlib, re, shutil, statistics, subprocess, sys, time
B = pathlib.Path(os.environ.get('RUSTBENCH', pathlib.Path.home()/'topics/rustbench')); SRC, WORK, TARGETS = B/'src', B/'work', B/'targets'
PROJECTS = {  # package, program, (library file, function), (top file, function)
    'ripgrep': ('ripgrep', 'rg', ('crates/ignore/src/walk.rs', 'pub fn build(&self) -> Walk {'), ('crates/core/main.rs', 'fn run(result: crate::flags::ParseResult<HiArgs>) -> anyhow::Result<ExitCode> {')),
    'rust-analyzer': ('rust-analyzer', 'rust-analyzer', ('crates/hir-ty/src/infer.rs', 'pub fn has_type_mismatches(&self) -> bool {'), ('crates/rust-analyzer/src/main_loop.rs', 'pub fn main_loop(config: Config, connection: Connection) -> anyhow::Result<()> {')),
    'ruff': ('ruff', 'ruff', ('crates/ruff_linter/src/message/mod.rs', 'pub fn create_panic_diagnostic(error: &PanicError, path: Option<&Path>) -> Diagnostic {'), ('crates/ruff/src/lib.rs', 'pub fn run(args: Args) -> Result<ExitStatus> {')),
    'uv': ('uv', 'uv', ('crates/uv-resolver/src/python_requirement.rs', 'pub fn from_interpreter(interpreter: &Interpreter) -> Self {'), ('crates/uv/src/bin/uv.rs', 'fn main() -> ExitCode {'))}
OFFICIAL = B/'1.100.0/bin'; J = '-Zunstable-options --jobs-frontend=8'
SETUPS = {  # environment, extra arguments for Cargo
    'stock': ({}, []),
    'mold': ({'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}, []),
    'tuned': ({'RUSTFLAGS': f'-Clink-arg=-fuse-ld=mold {J}', 'RUSTC_BOOTSTRAP': '1', 'MALLOC_CONF': 'thp:always,metadata_thp:always', 'CARGO_PROFILE_DEV_DEBUG': 'line-tables-only'}, []),
}
SETUPS['tuned, no incremental'] = ({**SETUPS['tuned'][0], 'CARGO_INCREMENTAL': '0'}, [])
extra = B/'setups.py'
if extra.exists(): exec(extra.read_text())
count = int(time.time()) % 10**8 * 10
class Tree:
    """A copy of the project for one setup, so that edits and caches of setups never meet."""
    def __init__(s, project, setup):
        s.p, s.setup = project, setup; s.package, s.program, s.lib, s.top = PROJECTS[project]; slug = re.sub(r'\W+', '-', setup); s.dir = WORK/slug/project; s.target = TARGETS/slug/project
        s.dir.parent.mkdir(parents=True, exist_ok=True); subprocess.run(['rsync', '-a', '--delete', '--exclude=/target', f'{SRC/project}/', f'{s.dir}/'], check=True)
        e, s.args = SETUPS[setup]; s.env = {**{k: v for k, v in os.environ.items() if not k.startswith(('CARGO', 'RUST', 'MALLOC_CONF', 'LD_'))}, 'CARGO_HOME': str(B/'cargo-home'), 'PATH': f'{OFFICIAL}:{B/"mold/bin"}:' + os.environ['PATH'], **{k: v.format(target=s.target) for k, v in e.items()}}
    def cargo(s, what, target):
        a = s.env.get('BENCH_CARGO', 'cargo'); e = {**s.env, 'CARGO_TARGET_DIR': str(target)}; t = time.time(); r = subprocess.run([a, what, '--offline', '-q', '-p', s.package, '--bin', s.program, *s.args], cwd=s.dir, env=e, capture_output=True, text=True, errors='replace'); w = time.time() - t
        assert r.returncode == 0, f'{s.p}, {s.setup}, {what}: ' + r.stderr[-3000:]; return w
    def edit(s, where, public, lines=False):
        global count
        count += 1; f, fn = where; p = s.dir/f; t = (SRC/s.p/f).read_text(); assert t.count(fn) == 1, (s.p, f, t.count(fn)); mark = f'bench-probe-{count}'
        body = f'std::hint::black_box(bench_probe_{count}(1));' if public else f'std::hint::black_box("{mark}");'
        t = t.replace(fn, f'{fn}\n {body}' + '\n' * (count % 1000 if lines else 0)); t += f'\n/// Added by the benchmark.\npub fn bench_probe_{count}(x: usize) -> usize {{ x + std::hint::black_box("{mark}").len() }}\n' if public else ''
        p.write_text(t); return mark
    def restore(s):
        for f, _ in (s.lib, s.top): (s.dir/f).write_text((SRC/s.p/f).read_text())
    def proven(s, mark=None):
        x = s.target/'debug'/s.program; r = subprocess.run([x, '--version'], capture_output=True, text=True, timeout=60); assert r.returncode == 0 and r.stdout, (s.p, s.setup, r)
        if mark: assert mark.encode() in x.read_bytes(), f'{s.p}, {s.setup}: the edit {mark} is not in the program'
    def do(s, scenario):
        if scenario in ('clean', 'check'):
            s.restore(); d = s.target if scenario == 'clean' else s.target.with_name(s.target.name + '-check'); shutil.rmtree(d, ignore_errors=True); w = s.cargo('build' if scenario == 'clean' else 'check', d)
            if scenario == 'clean': s.proven()
            else: shutil.rmtree(d, ignore_errors=True)
            return w
        if not (s.target/'debug'/s.program).exists(): s.restore(); s.cargo('build', s.target)
        mark = s.edit(s.top if scenario == 'top' else s.lib, scenario == 'iface', scenario == 'lines'); w = s.cargo('build', s.target); s.proven(mark); return w
def show(files):
    r = collections.defaultdict(list); setups = []
    for f in files:
        for l in open(f): x = json.loads(l); r[x['project'], x['scenario'], x['setup']].append(x['seconds']); setups += [x['setup']] if x['setup'] not in setups else []
    print(f'{"project":15}{"scenario":10}' + ''.join(f'{s[:24]:>28}' for s in setups))
    for p, c in dict.fromkeys(k[:2] for k in r):
        b = r.get((p, c, setups[0])); print(f'{p:15}{c:10}' + ''.join(f'{f"{statistics.median(v):.2f} ({min(v):.2f}-{max(v):.2f})" + (f" {statistics.median(b) / statistics.median(v):4.2f}x" if b else ""):>28}' if (v := r.get((p, c, s))) else ' ' * 28 for s in setups))
if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('what', choices=['run', 'show']); a.add_argument('names', nargs='+'); a.add_argument('-s', default='clean,check,body,lines,iface,top'); a.add_argument('-n', type=int, default=3); a.add_argument('-o'); o = a.parse_args()
    if o.what == 'show': show(o.names); sys.exit()
    P, S = o.names[0].split(','), o.names[1].split(','); out = pathlib.Path(o.o or B/'results'/time.strftime('%m%d-%H%M%S.jsonl')); out.parent.mkdir(exist_ok=True); trees = {(p, s): Tree(p, s) for p in P for s in S}
    for i in range(o.n):
        for p in P:
            for c in o.s.split(','):
                for s in S[i % len(S):] + S[:i % len(S)]:
                    w = trees[p, s].do(c); open(out, 'a').write(json.dumps({'project': p, 'scenario': c, 'setup': s, 'seconds': round(w, 4), 'load': os.getloadavg()[0], 'at': time.strftime('%F %T')}) + '\n'); print(f'{p} {c} {s}: {w:.2f} s', flush=True)
    for t in trees.values(): t.restore()
    show([out])
