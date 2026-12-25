"""activities.py DIR PROJECT: adds up the self time of all activities of rustc over all crates of a build (JSON files of measureme's "summarize --json"), and how much of it is
hashing of results, which only later edits need. "own" is the time in crates of the project itself. Times are those of threads, with waiting."""
import collections, json, pathlib, sys
import bench
own = {p.name.replace('-', '_') for p in (bench.WORK/'profiled'/sys.argv[2]).rglob('*') if (p/'Cargo.toml').exists() and '/target/' not in str(p)}
T, H, O, N, crates = (collections.Counter() for _ in range(5))
def seconds(x): return x['secs'] + x['nanos'] / 1e9 if isinstance(x, dict) else x / 1e9
for f in pathlib.Path(sys.argv[1]).glob('*.json'):
    c = f.name.rsplit('-', 1)[0]
    for q in json.load(open(f))['query_data']:
        k = q['label']; t = seconds(q['self_time']); T[k] += t; H[k] += seconds(q['incremental_hashing_time']); N[k] += q['invocation_count']; crates[c] += t; O[k] += t * (c in own)
assert crates and own & crates.keys(), 'no profiles, or none of a crate of the project'
s = sum(T.values()); print(f'{sys.argv[2]}: {len(crates)} crates, {s:.0f} s of threads, {sum(O.values()):.0f} s of it in {len(own & crates.keys())} own crates; hashing {sum(H.values()):.1f} s')
for k, v in T.most_common(80): print(f'{v:8.2f} s {v/s:6.1%}  hashing {H[k]:6.2f}  own {O[k]:7.2f}  {N[k]:9} x  {k}')
print('most hashing:', ', '.join(f'{k} {v:.2f}' for k, v in H.most_common(25)))
print('crates:', ', '.join(f'{k} {v:.1f}' for k, v in crates.most_common(25)))
