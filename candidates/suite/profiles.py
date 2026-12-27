#!/usr/bin/env python3
"""profiles.py PROJECT,... SETUP SCENARIO ROUNDS OUT: a self-profile of each rustc of one build after an edit, after ROUNDS edits without one. For timeline.py. The files go to OUT/PROJECT.
Works like phases.py: called as "rustc" (it copies itself to tmp/phases/bin), it runs the real one, with a profile if the folder "out" exists."""
import os, sys
if sys.argv[0].endswith('/bin/rustc'):
    real, out = open(os.path.join(os.path.dirname(sys.argv[0]), 'real')).read().split('\n')[:2]; a = sys.argv[1:]
    os.execv(real, [real, *a, *([f'-Zself-profile={out}', '-Zself-profile-events=default'] if '--crate-name' in a and '___' not in a and os.path.exists(out) else [])])
import collections, pathlib, shutil, statistics as st
import bench
projects, setup, scenario, rounds, keep = sys.argv[1:]; D = bench.B/'tmp/phases'; shutil.rmtree(D, ignore_errors=True); (D/'bin').mkdir(parents=True)
env, args = bench.SETUPS[setup]; real = pathlib.Path(env['RUSTC']).resolve(); shutil.copy(__file__, D/'bin/rustc'); (D/'bin/rustc').chmod(0o755)
(D/'lib').symlink_to(real.parent.parent/'lib'); (D/'bin/real').write_text(f'{real}\n{D}/out\n'); env = {**env, 'RUSTC': str(D/'bin/rustc')}
if 'brr' in setup:  # brr takes the compiler next to it
    brr = pathlib.Path(env['BENCH_CARGO']).resolve().parent; log = bench.B/'tmp/phases.log'; log.unlink(missing_ok=True); env |= {'BENCH_CARGO': str(D/'brr'), 'BRR_LOG': str(log)}
    (D/'rustc').symlink_to(D); shutil.copy(brr/'brr', D/'brr'); (D/'cargo').symlink_to(brr/'cargo'); shutil.copy(os.environ.get('WRAPPER', brr/'wrapper'), D/'wrapper')
bench.SETUPS['phases'] = (env, args)
for p in projects.split(','):
    t = bench.Tree(p, 'phases'); t.do('clean'); t.do('first'); walls = [t.do(scenario) for _ in range(int(rounds))]
    (D/'out').mkdir(); last = t.do(scenario); o = pathlib.Path(keep, p); shutil.rmtree(o, ignore_errors=True); o.parent.mkdir(parents=True, exist_ok=True); shutil.move(D/'out', o)
    print(f'{p}, {setup}, {scenario}: {", ".join(f"{w:.2f}" for w in walls)} s, with the profile {last:.2f} s; {len(list(o.iterdir()))} files')
shutil.rmtree(bench.TARGETS/'phases', ignore_errors=True); shutil.rmtree(bench.WORK/'phases', ignore_errors=True)
