"""critical.py record PROJECT,... SETUP DIR: builds from nothing with cargo --timings, and keeps the times of all units as DIR/PROJECT.json.
critical.py show FILE...: which chain of units decided when the build ended? From the last unit back to the one whose end let it start, and so on."""
import json, pathlib, re, sys

def record(projects, setup, out):
    import bench
    for p in projects.split(','):
        t = bench.Tree(p, setup); t.args = [*t.args, '--timings']; w = t.do('clean'); h = max((t.target/'cargo-timings').glob('*.html'), key=lambda f: f.stat().st_mtime).read_text()
        units = json.loads(re.search(r'const UNIT_DATA = (\[.*?\]);\n', h, re.S)[1]); d = pathlib.Path(out); d.mkdir(parents=True, exist_ok=True)
        (d/f'{p}.json').write_text(json.dumps({'project': p, 'setup': setup, 'seconds': w, 'cpu': t.cpu, 'units': units})); t.leave(); print(p, f'{w:.2f} s, {len(units)} units', flush=True)

def show(file):
    r = json.loads(pathlib.Path(file).read_text()); u = {x['i']: x for x in r['units']}; by = {}
    for x in r['units']:
        for k in ('unblocked_rmeta_units', 'unblocked_units'):
            for i in x.get(k) or []: by.setdefault(i, []).append((x['i'], k == 'unblocked_rmeta_units'))
    end = lambda x: x['start'] + x['duration']; x = max(r['units'], key=end); chain = []
    while x:
        w = by.get(x['i'], []); chain.append((x, w[-1] if w else None)); x = u[w[-1][0]] if w else None
    print(f"\n{r['project']}, {r['setup']}: {r['seconds']:.1f} s, {r['cpu']:.0f} s of processor time")
    print('  start  waited for a job   until the next could start   whole   unit'); after = 0
    for k, (x, _) in reversed(list(enumerate(chain))):
        n = chain[k - 1][0]['start'] if k else end(x); print(f"{x['start']:7.2f} {x['start'] - after:12.2f} {n - x['start']:22.2f} {x['duration']:16.2f}   {x['name']} {x['version']} {x['target'] or ''}"); after = n
    print('  longest units:', ', '.join(f"{x['name']}{x['target'] or ''} {x['duration']:.1f}" for x in sorted(r['units'], key=lambda x: -x['duration'])[:12]))

if __name__ == '__main__':
    if sys.argv[1] == 'record': record(*sys.argv[2:5])
    else: [show(f) for f in sys.argv[2:]]
