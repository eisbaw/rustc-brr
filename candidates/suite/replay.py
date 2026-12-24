#!/usr/bin/env python3
"""Replays real commits: replay.py PROJECT SETUPS N [build|check] [-o FILE]
Takes the newest N commits of the project's main line that change Rust code of libraries in the program and neither a manifest nor the
lock file. For each one, every setup builds the parent and then the commit itself; the second build is timed. The setups
take turns, in another order for each commit, and in the same state of the GPU (see bench.py). Needs the history in hist/PROJECT."""
import argparse, collections, itertools, json, os, pathlib, random, re, subprocess, time
import bench
B = bench.B
def git(project, *a): return subprocess.run(['git', '-C', str(B/'hist'/project), *a], check=True, capture_output=True, text=True).stdout
def go(t, c):  # like an edit: only files that differ get a new time
    subprocess.run(['git', '-C', str(t.dir), 'checkout', '-q', '-f', c], check=True)
def prepare(project, setups, n, what='build'):
    """The commits, oldest first, and a tree for each setup."""
    tree = subprocess.run(['cargo', 'tree', '--offline', '-p', bench.PROJECTS[project][0], '-e', 'normal,build', '--prefix', 'none', '--format', '{lib} {p}'], cwd=bench.SRC/project, env=bench.Tree(project, setups[0]).env, capture_output=True, text=True, check=True).stdout
    parts = {m[1] for m in re.finditer(r'\(\S*/(?:crates|lib)/([^/)]+)\)', tree)}  # directories of the crates that are in the program
    def usable(c):
        files = git(project, 'diff', '--name-only', f'{c}^1', c).split('\n')[:-1]
        code = [f for f in files if f.endswith('.rs') and re.match(r'(crates|lib)/[^/]+/src/', f) and not re.search(r'(^|/)tests?(/|\.rs$)', f)]
        return any(f.split('/')[1] in parts for f in code) and not any(f.endswith(('Cargo.toml', 'Cargo.lock', 'rust-toolchain.toml')) for f in files)
    # The oldest commit of a shallow clone has no parent to compare with.
    commits = list(itertools.islice(filter(usable, git(project, 'log', '--first-parent', '--format=%H').split()[:-1]), n))[::-1]; assert len(commits) == n, f'only {len(commits)} commits'
    trees = {}
    for s in setups:
        t = trees[s] = bench.Tree(project, s); name = 'replay-' + re.sub(r'\W+', '-', s); t.dir = B/'work'/name/project; t.target = B/'targets'/(name + what)/project
        t.log = B/f'tmp/replay-{os.getpid()}-{len(trees)}'; t.env['CUTOFF_LOG'] = str(t.log); t.dir.parent.mkdir(parents=True, exist_ok=True)
        if not t.dir.exists(): subprocess.run(['git', 'clone', '-q', '--shared', '--no-checkout', str(B/'hist'/project), str(t.dir)], check=True)
    for c in commits:  # the network only here, not in the timed part
        t = trees[setups[0]]; go(t, c); subprocess.run(['cargo', 'fetch', '-q', '--locked'], cwd=t.dir, env=t.env, check=True)
    return commits, trees
def log(t):
    """The lines of the wrapper: which libraries were left out, and which were compiled."""
    l = t.log.read_text().split('\n') if t.log.exists() else []; return [x for x in l if x.startswith('same')], [x for x in l if x.startswith('compiled')]
if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('project'); a.add_argument('setups'); a.add_argument('n', type=int); a.add_argument('what', nargs='?', default='build', choices=['build', 'check']); a.add_argument('-o'); o = a.parse_args()
    setups = o.setups.split(','); commits, trees = prepare(o.project, setups, o.n, o.what); gpu = bench.Gpu()
    for i, c in enumerate(commits):
        stat = git(o.project, 'diff', '--shortstat', f'{c}^1', c).strip(); title = git(o.project, 'log', '-1', '--format=%s', c).strip()[:60]; want = gpu.wait(most=5400)
        for s in random.Random(c).sample(setups, len(setups)):
            t = trees[s]
            def run(): go(t, c + '^1'); t.cargo(o.what, t.target); time.sleep(1.1); go(t, c); t.log.unlink(missing_ok=True); os.sync(); return t.cargo(o.what, t.target)
            w, state, load, slow, again = gpu.measured(run, want); same, did = log(t); state = state if state == want else 'between'
            if o.o: open(o.o, 'a').write(json.dumps(dict(project=o.project, scenario=f'commits, {o.what}', setup=s, round=c[:10], seconds=round(w, 3), state=state, gpu=load, latency=slow, commit=c[:10], compiled=len(did), same=len(same), stat=stat, title=title)) + '\n')
            why = collections.Counter(re.sub(r'/\S*/|-[0-9a-f]{16}\.\w+', '', x.split(' because of ')[1]) for x in did)
            print(f'{c[:9]} {s:12} {w:6.2f} s  GPU {state}  compiled {len(did):2} same {len(same):2}  {stat[:60]}  {title}' + ''.join(f'\n      {n} x {k}' for k, n in why.most_common()), flush=True)
    gpu.p.kill()
